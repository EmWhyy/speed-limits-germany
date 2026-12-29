"""Shared data interface and validation rules for the speed-limits pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import pandas as pd

from speed_limits.paths import (
    DATA_DIR,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    SEGMENTS_PATH,
)

PROJECT_CRS = "EPSG:25832"
TARGET_YEARS: tuple[int, ...] = (2020, 2021, 2022, 2023, 2024, 2025)

CRASHES_PATH = PROCESSED_DATA_DIR / "crashes.parquet"

__all__ = [
    "CRASHES_PATH",
    "CRASHES_SCHEMA",
    "DATA_DIR",
    "PROCESSED_DATA_DIR",
    "PROJECT_CRS",
    "RAW_DATA_DIR",
    "SEGMENTS_PATH",
    "SEGMENTS_SCHEMA",
    "TARGET_YEARS",
    "ColumnSpec",
    "CrashSeverity",
    "DegurbaClass",
    "SchemaValidationError",
    "TableSchema",
    "empty_dataframe",
    "validate_dataframe",
]


class CrashSeverity(StrEnum):
    """Standardized Unfallatlas personal-injury crash severity levels."""

    FATAL = "fatal"
    SEVERE = "severe"
    SLIGHT = "slight"


class DegurbaClass(StrEnum):
    """Standardized Eurostat DEGURBA urbanization classes."""

    URBAN = "urban"
    SUBURBAN = "suburban"
    RURAL = "rural"


@dataclass(frozen=True)
class ColumnSpec:
    """Specification for a single column in a canonical project table."""

    name: str
    dtype: str
    nullable: bool
    description: str


@dataclass(frozen=True)
class TableSchema:
    """Schema contract for a canonical table shared across pipeline stages."""

    name: str
    path: Path
    primary_key: tuple[str, ...]
    crs: str | None
    columns: tuple[ColumnSpec, ...]

    @property
    def column_names(self) -> tuple[str, ...]:
        """Return ordered column names defined by this schema."""
        return tuple(column.name for column in self.columns)


CRASHES_SCHEMA = TableSchema(
    name="crashes",
    path=CRASHES_PATH,
    primary_key=("crash_id",),
    crs=PROJECT_CRS,
    columns=(
        ColumnSpec(
            name="crash_id",
            dtype="string",
            nullable=False,
            description='Unique crash ID across years (e.g., "{year}_{unfallatlas_id}").',
        ),
        ColumnSpec(
            name="year",
            dtype="int16",
            nullable=False,
            description="Calendar year (2020-2025).",
        ),
        ColumnSpec(
            name="month",
            dtype="int8",
            nullable=False,
            description="Calendar month (1-12).",
        ),
        ColumnSpec(
            name="weekday",
            dtype="int8",
            nullable=False,
            description=(
                "ISO day of week (1=Monday .. 7=Sunday); Unfallatlas raw 1=Sunday must be mapped."
            ),
        ),
        ColumnSpec(
            name="hour",
            dtype="int8",
            nullable=False,
            description="Hour of day (0-23).",
        ),
        ColumnSpec(
            name="severity",
            dtype="string",
            nullable=False,
            description="CrashSeverity value (fatal, severe, slight).",
        ),
        ColumnSpec(
            name="is_severe_or_fatal",
            dtype="bool",
            nullable=False,
            description="True if severity is fatal or severe.",
        ),
        ColumnSpec(
            name="involved_bicycle",
            dtype="bool",
            nullable=False,
            description="Unfallatlas IstRad indicator.",
        ),
        ColumnSpec(
            name="involved_pedestrian",
            dtype="bool",
            nullable=False,
            description="Unfallatlas IstFuss indicator.",
        ),
        ColumnSpec(
            name="involved_car",
            dtype="bool",
            nullable=False,
            description="Unfallatlas IstPKW indicator.",
        ),
        ColumnSpec(
            name="geometry",
            dtype="geometry:Point",
            nullable=False,
            description=f"Crash point geometry in {PROJECT_CRS}.",
        ),
    ),
)

SEGMENTS_SCHEMA = TableSchema(
    name="segments",
    path=SEGMENTS_PATH,
    primary_key=("segment_id",),
    crs=PROJECT_CRS,
    columns=(
        ColumnSpec(
            name="segment_id",
            dtype="string",
            nullable=False,
            description="Stable analysis segment ID across OSM way edits.",
        ),
        ColumnSpec(
            name="osm_way_id",
            dtype="int64",
            nullable=False,
            description="Reference OSM way ID.",
        ),
        ColumnSpec(
            name="highway",
            dtype="string",
            nullable=False,
            description="OSM highway road class.",
        ),
        ColumnSpec(
            name="degurba",
            dtype="string",
            nullable=False,
            description="DegurbaClass value (urban, suburban, rural).",
        ),
        ColumnSpec(
            name="length_m",
            dtype="float64",
            nullable=False,
            description=f"Segment length in meters ({PROJECT_CRS}).",
        ),
        ColumnSpec(
            name="is_treated",
            dtype="bool",
            nullable=False,
            description="True if speed limit was reduced; False for unchanged control candidates.",
        ),
        ColumnSpec(
            name="speed_before",
            dtype="int16",
            nullable=False,
            description="Numeric speed limit before change in km/h (constant limit for controls).",
        ),
        ColumnSpec(
            name="speed_after",
            dtype="int16",
            nullable=False,
            description="Numeric speed limit after change in km/h (equals speed_before for controls).",
        ),
        ColumnSpec(
            name="change_date",
            dtype="datetime64[ns]",
            nullable=True,
            description="OSM edit timestamp of the reduction (NaT/None for controls).",
        ),
        ColumnSpec(
            name="is_time_restricted",
            dtype="bool",
            nullable=False,
            description="True if tagged with maxspeed:conditional.",
        ),
        ColumnSpec(
            name="geometry",
            dtype="geometry:LineString",
            nullable=False,
            description=f"Segment line geometry in {PROJECT_CRS}.",
        ),
    ),
)

_VALID_SEVERITIES = frozenset(member.value for member in CrashSeverity)
_SEVERE_OR_FATAL_VALUES = frozenset((CrashSeverity.FATAL.value, CrashSeverity.SEVERE.value))
_VALID_DEGURBA = frozenset(member.value for member in DegurbaClass)


class SchemaValidationError(ValueError):
    """Raised when a DataFrame violates its canonical TableSchema contract."""


def empty_dataframe(schema: TableSchema) -> pd.DataFrame:
    """Create an empty DataFrame with the columns defined by *schema*."""
    return pd.DataFrame(columns=list(schema.column_names))


def _check_range(
    df: pd.DataFrame,
    column: str,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
    strict_min: bool = False,
    schema_name: str,
) -> None:
    if column not in df.columns:
        return
    series = df[column]
    if min_value is not None:
        invalid = series <= min_value if strict_min else series < min_value
        if invalid.any():
            op = ">" if strict_min else ">="
            raise SchemaValidationError(f"{schema_name}.{column} must be {op} {min_value}.")
    if max_value is not None and (series > max_value).any():
        raise SchemaValidationError(f"{schema_name}.{column} must be <= {max_value}.")


def validate_dataframe(
    df: pd.DataFrame,
    schema: TableSchema,
    *,
    require_geometry: bool = True,
) -> None:
    """Validate columns, nullability, primary key uniqueness, and value invariants."""
    required_columns = [col for col in schema.columns if require_geometry or col.name != "geometry"]
    missing = [col.name for col in required_columns if col.name not in df.columns]
    if missing:
        raise SchemaValidationError(
            f"{schema.name} is missing required columns: {', '.join(missing)}."
        )

    for col in required_columns:
        if not col.nullable and df[col.name].isna().any():
            raise SchemaValidationError(
                f"{schema.name}.{col.name} contains null values but is non-nullable."
            )

    if df.empty:
        return

    if schema.primary_key and df.duplicated(subset=list(schema.primary_key)).any():
        pk_label = ", ".join(schema.primary_key)
        raise SchemaValidationError(
            f"{schema.name} contains duplicate primary key values ({pk_label})."
        )

    if "severity" in df.columns:
        invalid_severities = set(df["severity"].dropna().unique()) - _VALID_SEVERITIES
        if invalid_severities:
            raise SchemaValidationError(
                f"{schema.name}.severity contains invalid values: {sorted(invalid_severities)}."
            )

    if "degurba" in df.columns:
        invalid_degurba = set(df["degurba"].dropna().unique()) - _VALID_DEGURBA
        if invalid_degurba:
            raise SchemaValidationError(
                f"{schema.name}.degurba contains invalid values: {sorted(invalid_degurba)}."
            )

    _check_range(df, "month", min_value=1, max_value=12, schema_name=schema.name)
    _check_range(df, "weekday", min_value=1, max_value=7, schema_name=schema.name)
    _check_range(df, "hour", min_value=0, max_value=23, schema_name=schema.name)
    _check_range(df, "length_m", min_value=0, strict_min=True, schema_name=schema.name)
    _check_range(df, "speed_before", min_value=0, strict_min=True, schema_name=schema.name)
    _check_range(df, "speed_after", min_value=0, strict_min=True, schema_name=schema.name)

    if schema == CRASHES_SCHEMA:
        expected_severe = df["severity"].isin(_SEVERE_OR_FATAL_VALUES)
        if (df["is_severe_or_fatal"].astype(bool) != expected_severe).any():
            raise SchemaValidationError(
                f"{schema.name}.is_severe_or_fatal does not match severity values."
            )

    if schema == SEGMENTS_SCHEMA:
        treated_mask = df["is_treated"].astype(bool)
        control_mask = ~treated_mask

        if df.loc[treated_mask, "change_date"].isna().any():
            raise SchemaValidationError(
                f"{schema.name}: treated segments must have a non-null change_date."
            )
        if (df.loc[treated_mask, "speed_after"] >= df.loc[treated_mask, "speed_before"]).any():
            raise SchemaValidationError(
                f"{schema.name}: treated segments must satisfy speed_after < speed_before."
            )
        if df.loc[control_mask, "change_date"].notna().any():
            raise SchemaValidationError(
                f"{schema.name}: control segments must have a null change_date."
            )
        if (df.loc[control_mask, "speed_after"] != df.loc[control_mask, "speed_before"]).any():
            raise SchemaValidationError(
                f"{schema.name}: control segments must satisfy speed_after == speed_before."
            )

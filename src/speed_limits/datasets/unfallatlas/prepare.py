"""Convert original Unfallatlas CSVs into standardized yearly GeoParquet."""

import argparse
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd

from speed_limits.datasets.unfallatlas.schema import (
    CATEGORY_VALUES,
    CRASH_COLUMNS,
    CRASH_DTYPES,
    PROJECT_CRS,
    SEVERITY_LABELS,
    TARGET_YEARS,
)
from speed_limits.paths import PROCESSED_CRASHES_DIR, RAW_UNFALLATLAS_DIR


def standardize_crashes(raw: pd.DataFrame, year: int) -> gpd.GeoDataFrame:
    """Give every year's CSV the same column names and data types.

    - Rename German columns to English, e.g. UJAHR becomes year. Handle the
      different road-condition column name in 2020; remove export row numbers.
    - Keep IDs and area codes as text so leading zeros survive. Read decimal
      commas as numbers, e.g. "578658,6" becomes 578658.6.
    - Change weekdays from Sunday=1 to Monday=1 through Sunday=7. Change
      severity 1/2/3 to fatal/severe/slight, and involvement flags 0/1 to False/True.
    - Leave location_validation_level empty for 2020-2022, which have no PLST.
    - Turn LINREFX and LINREFY into map points using their existing coordinate
      system (EPSG:25832). Also keep the original longitude and latitude.
    - Apply the types listed in CRASH_DTYPES. Stop on missing required values,
      unexpected category codes, or missing/nonfinite or out-of-range coordinates.

    Keep every accident row, even when source IDs repeat; report repeated IDs.
    """
    raw = raw.rename(columns={"STRZUSTAND": "IstStrassenzustand"}).copy()
    if year < 2023 and "PLST" not in raw:
        raw["PLST"] = pd.NA
    required = set(CRASH_COLUMNS) | {"LINREFX", "LINREFY"}
    missing = required - set(raw.columns)
    extra = set(raw.columns) - required - {"OBJECTID", "OID_"}
    if missing or extra or not raw.columns.is_unique:
        raise ValueError(f"Unexpected columns: missing={sorted(missing)}, extra={sorted(extra)}")
    frame = raw[list(CRASH_COLUMNS)].rename(columns=CRASH_COLUMNS)
    if frame.empty:
        raise ValueError("CSV contains no accident records")
    required_fields = frame.drop(columns="location_validation_level")
    if required_fields.isna().any().any() or required_fields.eq("").any().any():
        raise ValueError("Required accident fields contain missing values")
    duplicates = frame["crash_id"].duplicated().sum()
    if duplicates:
        warnings.warn(
            f"{year}: {duplicates} repeated source crash IDs; all records retained",
            stacklevel=2,
        )
    for column in frame:
        if column == "crash_id" or column.endswith("_code"):
            continue  # Already read as text; final output types are applied below.
        if column in ("longitude", "latitude"):
            frame[column] = pd.to_numeric(frame[column].str.replace(",", ".", regex=False))
        else:
            values = pd.to_numeric(frame[column])
            allowed = (0, 1) if column.startswith("involved_") else CATEGORY_VALUES.get(column)
            if column == "year":
                allowed = (year,)
            invalid = ~values.isin(allowed)
            if column == "location_validation_level" and year < 2023:
                invalid &= values.notna()
            if invalid.any():
                raise ValueError(f"{column}: unexpected values {values[invalid].unique()[:5]}")
            frame[column] = values
    frame["weekday"] = (frame["weekday"] + 5) % 7 + 1
    frame["severity"] = frame["severity"].map(SEVERITY_LABELS)
    frame = frame.astype(CRASH_DTYPES)
    xy = raw[["LINREFX", "LINREFY"]].apply(
        lambda column: pd.to_numeric(column.str.replace(",", ".", regex=False))
    )
    if not np.isfinite(xy.to_numpy(dtype=float)).all():
        raise ValueError("Projected coordinates must be finite and nonmissing")
    if not (frame["longitude"].between(-180, 180) & frame["latitude"].between(-90, 90)).all():
        raise ValueError("Invalid longitude or latitude")
    return gpd.GeoDataFrame(
        frame, geometry=gpd.points_from_xy(xy["LINREFX"], xy["LINREFY"]), crs=PROJECT_CRS
    )


def prepare_year(year: int, input_dir: Path, output_dir: Path) -> Path:
    """Preserve source identifiers and leading zeros by initially reading as text."""
    raw = pd.read_csv(
        input_dir / f"Unfallorte_{year}.csv", sep=";", dtype="string", encoding="utf-8-sig"
    )
    crashes = standardize_crashes(raw, year)
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"{year}.parquet"
    with TemporaryDirectory(dir=output_dir) as temporary:
        staged = Path(temporary) / destination.name
        crashes.to_parquet(staged, index=False, compression="zstd")
        staged.replace(destination)
    print(f"{year}: saved {len(crashes):,} records to {destination}", flush=True)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, choices=TARGET_YEARS, default=TARGET_YEARS)
    parser.add_argument("--input-dir", type=Path, default=RAW_UNFALLATLAS_DIR)
    parser.add_argument("--output-dir", type=Path, default=PROCESSED_CRASHES_DIR)
    args = parser.parse_args()
    for year in args.years:
        prepare_year(year, args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()

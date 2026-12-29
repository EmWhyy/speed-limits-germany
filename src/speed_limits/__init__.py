"""Speed limits and traffic accidents analysis package."""

from speed_limits.schemas import (
    CRASHES_PATH,
    CRASHES_SCHEMA,
    DATA_DIR,
    PROCESSED_DATA_DIR,
    PROJECT_CRS,
    RAW_DATA_DIR,
    SEGMENTS_PATH,
    SEGMENTS_SCHEMA,
    TARGET_YEARS,
    ColumnSpec,
    CrashSeverity,
    DegurbaClass,
    SchemaValidationError,
    TableSchema,
    empty_dataframe,
    validate_dataframe,
)

__all__ = [
    "CRASHES_PATH",
    "CRASHES_SCHEMA",
    "ColumnSpec",
    "CrashSeverity",
    "DATA_DIR",
    "DegurbaClass",
    "PROCESSED_DATA_DIR",
    "PROJECT_CRS",
    "RAW_DATA_DIR",
    "SEGMENTS_PATH",
    "SEGMENTS_SCHEMA",
    "SchemaValidationError",
    "TARGET_YEARS",
    "TableSchema",
    "empty_dataframe",
    "validate_dataframe",
]

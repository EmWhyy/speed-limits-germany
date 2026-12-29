"""Repository data paths, independent of the working directory."""

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"

RAW_UNFALLATLAS_DIR = RAW_DATA_DIR / "unfallatlas"
PROCESSED_CRASHES_DIR = PROCESSED_DATA_DIR / "crashes"

RAW_OSM_TILES_DIR = RAW_DATA_DIR / "osm_tiles"
RAW_OSM_HAMBURG_PATH = RAW_DATA_DIR / "osm_history_hamburg.parquet"
RAW_OSM_SMOKE_PATH = RAW_DATA_DIR / "osm_history_hamburg_smoke.parquet"
RAW_DEGURBA_GERMANY_PATH = RAW_DATA_DIR / "degurba_germany.parquet"
RAW_HAMBURG_OFFICIAL_SPEED_PATH = RAW_DATA_DIR / "hamburg_official_speed_limits.parquet"

SEGMENTS_PATH = PROCESSED_DATA_DIR / "segments.parquet"
HAMBURG_VALIDATION_PATH = PROCESSED_DATA_DIR / "hamburg_osm_validation.parquet"

"""Repository data paths, independent of the working directory."""

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RAW_UNFALLATLAS_DIR = DATA_DIR / "raw" / "unfallatlas"
PROCESSED_CRASHES_DIR = DATA_DIR / "processed" / "crashes"

# Unfallatlas (2020-2025)

Run from the repository root on Windows or Linux, after `uv sync --locked`.

**Download and convert to GeoParquet:**

```sh
uv run --locked python -m speed_limits.datasets.unfallatlas
```

Download only:

```sh
uv run --locked python -m speed_limits.datasets.unfallatlas.download
```

Convert only:

```sh
uv run --locked python -m speed_limits.datasets.unfallatlas.prepare
```

Append `--years 2025` to any command for one year. Existing valid CSVs are reused;
conversion replaces the yearly Parquet files.

| Files | Location |
|---|---|
| Original CSVs | `data/raw/unfallatlas/Unfallorte_<year>.csv` |
| GeoParquet | `data/processed/crashes/<year>.parquet` |

Folders are created automatically; data files are ignored by Git.
[Field definitions and data notes](../docs/unfallatlas.md).

[Notebook: load, filter, summarize, and map the data](../notebooks/unfallatlas_quickstart.ipynb).

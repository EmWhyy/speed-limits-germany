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

[Notebook: load, filter, summarize, and map the data](../notebooks/unfallatlas_quickstart.ipynb).

---

# OSM History & DEGURBA (Hamburg)

Requires a free ohsome API v2 key in `.env` (`OHSOME_API_KEY=...`, see `.env.example`). You can create an account to get an api key at [heigit.org](https://account.heigit.org/).

**Download raw OSM history (Hamburg, 2020–2025):**

```sh
uv run --locked python -m speed_limits.datasets.osm_degurba.osm_download --rows 3 --cols 3
```

Download Eurostat DEGURBA polygons (Germany):

```sh
uv run --locked python -m speed_limits.datasets.osm_degurba.degurba_download
```

Process into validated `SEGMENTS_SCHEMA` GeoParquet:

```sh
uv run --locked python -m speed_limits.osm_processing
```

Download official Hamburg speed limits (HH-SIB WFS, for validation):

```sh
uv run --locked python -m speed_limits.datasets.osm_degurba.hamburg_validation_download
```

Tiles and downloads are cached locally; pass `--force` to re-download.

| Files | Location |
|---|---|
| Raw OSM history (Hamburg) | `data/raw/osm_history_hamburg.parquet` |
| Cached OSM tiles | `data/raw/osm_tiles/` |
| Eurostat DEGURBA (Germany) | `data/raw/degurba_germany.parquet` |
| Official Hamburg speed limits | `data/raw/hamburg_official_speed_limits.parquet` |
| Processed segments | `data/processed/segments.parquet` |
| Validation output | `data/processed/hamburg_osm_validation.parquet` |

[Notebook: validate Hamburg OSM speed limits against official HH-SIB data](../notebooks/hamburg_osm_validation.ipynb).

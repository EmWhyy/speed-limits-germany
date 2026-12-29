"""Quota-safe downloader for raw historical OSM road data via ohsome API v2."""

from __future__ import annotations

import argparse
import os
import time
from collections.abc import Callable, Sequence
from io import BytesIO
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd

from speed_limits.schemas import PROJECT_CRS, RAW_DATA_DIR

OHSOME_V2_CONTRIBUTIONS_URL = (
    "https://api.heigit.org/ohsome-api/v2/extraction/contributions.parquet"
)
WGS84_CRS = "EPSG:4326"

HAMBURG_BBOX: tuple[float, float, float, float] = (9.73, 53.39, 10.33, 53.74)
HAMBURG_SMOKE_BBOX: tuple[float, float, float, float] = (9.98, 53.54, 10.01, 53.56)

DEFAULT_TIME_RANGE = "2020-01-01/2025-12-31"
DEFAULT_OSM_FILTER = "geometry:line and highway=* and maxspeed=*"

RAW_OSM_HAMBURG_PATH = RAW_DATA_DIR / "osm_history_hamburg.parquet"
RAW_OSM_SMOKE_PATH = RAW_DATA_DIR / "osm_history_hamburg_smoke.parquet"
RAW_OSM_TILES_DIR = RAW_DATA_DIR / "osm_tiles"

_TAG_COLUMNS: tuple[tuple[str, str], ...] = (
    ("highway", "highway"),
    ("maxspeed", "maxspeed"),
    ("maxspeed_conditional", "maxspeed:conditional"),
    ("source_maxspeed", "source:maxspeed"),
    ("name", "name"),
    ("oneway", "oneway"),
)

_RENAME_COLUMNS: dict[str, str] = {
    "osm_id": "osm_way_id",
    "edit_timestamp": "valid_from",
    "valid_to_timestamp": "valid_to",
}

_EXPECTED_COLUMNS: tuple[str, ...] = (
    "osm_way_id",
    "version",
    "minor_version",
    "changeset_id",
    "valid_from",
    "valid_to",
    "highway",
    "maxspeed",
    "maxspeed_conditional",
    "source_maxspeed",
    "name",
    "oneway",
    "clipped",
    "length_m",
    "geometry",
)

_DEDUP_KEY_CANDIDATES: tuple[str, ...] = (
    "osm_way_id",
    "version",
    "minor_version",
    "valid_from",
)

TileFetcher = Callable[[tuple[float, float, float, float]], tuple[gpd.GeoDataFrame, dict[str, str]]]


def load_api_key(env_path: Path = Path(".env")) -> str:
    """Load OHSOME_API_KEY from environment or a local .env file."""
    env_value = os.environ.get("OHSOME_API_KEY", "").strip()
    if env_value:
        return env_value

    if env_path.is_file():
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "OHSOME_API_KEY":
                cleaned = value.strip().strip('"').strip("'")
                if cleaned:
                    return cleaned

    raise RuntimeError(
        "Missing OHSOME_API_KEY. Set it as an environment variable or add "
        "OHSOME_API_KEY=... to .env (see .env.example)."
    )


def split_bbox(
    bbox: tuple[float, float, float, float],
    rows: int,
    cols: int,
) -> list[tuple[float, float, float, float]]:
    """Split a WGS84 bounding box (xmin, ymin, xmax, ymax) into rows x cols tiles."""
    xmin, ymin, xmax, ymax = bbox
    if rows < 1 or cols < 1:
        raise ValueError("rows and cols must both be >= 1.")
    if not (xmin < xmax and ymin < ymax):
        raise ValueError(f"Invalid bounding box: {bbox}. Expected xmin < xmax and ymin < ymax.")

    x_step = (xmax - xmin) / cols
    y_step = (ymax - ymin) / rows

    tiles: list[tuple[float, float, float, float]] = []
    for row in range(rows):
        tile_ymin = ymin + row * y_step
        tile_ymax = ymax if row == rows - 1 else ymin + (row + 1) * y_step
        for col in range(cols):
            tile_xmin = xmin + col * x_step
            tile_xmax = xmax if col == cols - 1 else xmin + (col + 1) * x_step
            tiles.append(
                (
                    round(tile_xmin, 7),
                    round(tile_ymin, 7),
                    round(tile_xmax, 7),
                    round(tile_ymax, 7),
                )
            )
    return tiles


def _parse_time_range(time_range: str) -> dict[str, str]:
    """Convert 'START/END' ISO string into ohsome v2 TimeRange object."""
    parts = time_range.split("/", 1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        raise ValueError(
            f"Invalid time range {time_range!r}. Expected 'START/END' (e.g. '2020-01-01/2025-12-31')."
        )
    start_raw, end_raw = parts[0].strip(), parts[1].strip()
    if start_raw != "earliest" and "T" not in start_raw:
        start_raw = f"{start_raw}T00:00:00Z"
    if end_raw != "latest" and "T" not in end_raw:
        end_raw = f"{end_raw}T23:59:59Z"
    return {"start": start_raw, "end": end_raw}


class TruncatedParquetError(RuntimeError):
    """Raised when ohsome API returns an incomplete/truncated Parquet payload."""

    def __init__(self, message: str, *, rate_headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.rate_headers: dict[str, str] = rate_headers or {}


def _check_parquet_payload(
    content: bytes,
    *,
    bbox: tuple[float, float, float, float],
    status_code: int,
    content_type: str,
    rate_headers: dict[str, str],
) -> None:
    if len(content) < 8 or content[:4] != b"PAR1" or content[-4:] != b"PAR1":
        head_preview = content[:160].decode("utf-8", errors="replace").replace("\n", " ")
        raise TruncatedParquetError(
            f"ohsome API returned invalid/truncated Parquet for bbox {bbox} "
            f"(status={status_code}, content_type={content_type}, bytes={len(content)}, "
            f"remaining={rate_headers.get('x-ratelimit-remaining')}): head={head_preview!r}",
            rate_headers=rate_headers,
        )


def fetch_ohsome_tile(
    bbox: tuple[float, float, float, float],
    *,
    api_key: str,
    time_range: str = DEFAULT_TIME_RANGE,
    osm_filter: str = DEFAULT_OSM_FILTER,
    timeout_s: float = 240.0,
    client: httpx.Client | None = None,
) -> tuple[gpd.GeoDataFrame, dict[str, str]]:
    """Fetch one bbox tile of OSM contributions in Parquet format from ohsome API v2."""
    payload = {
        "aoi": list(bbox),
        "filter": osm_filter,
        "time": _parse_time_range(time_range),
    }
    headers = {"authorization": api_key}

    if client is None:
        with httpx.Client(timeout=timeout_s) as owned_client:
            response = owned_client.post(OHSOME_V2_CONTRIBUTIONS_URL, json=payload, headers=headers)
    else:
        response = client.post(OHSOME_V2_CONTRIBUTIONS_URL, json=payload, headers=headers)

    rate_headers: dict[str, str] = {}
    for header_name in ("x-ratelimit-remaining", "x-ratelimit-reset"):
        value = response.headers.get(header_name)
        if value is not None:
            rate_headers[header_name] = value

    if response.status_code == 504:
        preview = response.text[:500].replace("\n", " ").strip()
        raise TruncatedParquetError(
            f"ohsome API timed out with HTTP 504 for bbox {bbox}: {preview}",
            rate_headers=rate_headers,
        )

    if response.status_code >= 400:
        preview = response.text[:500].replace("\n", " ").strip()
        raise RuntimeError(
            f"ohsome API request failed with HTTP {response.status_code} for bbox {bbox}: {preview}"
        )

    if not response.content:
        return _empty_raw_gdf(crs=WGS84_CRS), rate_headers

    _check_parquet_payload(
        response.content,
        bbox=bbox,
        status_code=response.status_code,
        content_type=response.headers.get("content-type", "unknown"),
        rate_headers=rate_headers,
    )

    gdf = gpd.read_parquet(
        BytesIO(response.content),
        to_pandas_kwargs={"maps_as_pydicts": "strict"},
    )
    return gdf, rate_headers


def _extract_tag(tags: object, key: str) -> str | None:
    """Safely read a single tag value from dict or PyArrow map tuple-list formats."""
    if tags is None:
        return None
    if isinstance(tags, dict):
        value = tags.get(key)
        return None if value is None else str(value)
    if isinstance(tags, (list, tuple)):
        for item in tags:
            if isinstance(item, (list, tuple)) and len(item) == 2 and item[0] == key:
                value = item[1]
                return None if value is None else str(value)
    return None


def _empty_raw_gdf(crs: str = PROJECT_CRS) -> gpd.GeoDataFrame:
    data = {col: pd.Series(dtype="object") for col in _EXPECTED_COLUMNS if col != "geometry"}
    return gpd.GeoDataFrame(data, geometry=gpd.GeoSeries([], crs=crs), crs=crs)


def _normalize_timestamps(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, utc=True, errors="coerce")


def normalize_raw_osm_gdf(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Normalize raw ohsome v2 Parquet output into unprocessed way-version rows in EPSG:25832."""
    if gdf.empty:
        return _empty_raw_gdf(crs=PROJECT_CRS)

    working = gdf.copy()
    if working.crs is None:
        working = working.set_crs(WGS84_CRS)
    working = working.to_crs(PROJECT_CRS)

    rename_map = {old: new for old, new in _RENAME_COLUMNS.items() if old in working.columns}
    if rename_map:
        working = working.rename(columns=rename_map)

    if "tags" in working.columns:
        tags_series = working["tags"]
        for out_col, tag_key in _TAG_COLUMNS:
            working[out_col] = tags_series.map(lambda tags, k=tag_key: _extract_tag(tags, k))
    else:
        for out_col, _ in _TAG_COLUMNS:
            if out_col not in working.columns:
                working[out_col] = None

    for ts_col in ("valid_from", "valid_to"):
        if ts_col in working.columns:
            working[ts_col] = _normalize_timestamps(working[ts_col])

    working["length_m"] = working.geometry.length

    geom_col = working.geometry.name
    if geom_col != "geometry":
        working = working.rename_geometry("geometry")

    dedup_subset = [col for col in _DEDUP_KEY_CANDIDATES if col in working.columns]
    if dedup_subset:
        if "clipped" in working.columns:
            # False < True so unclipped geometries are preserved on tile overlaps.
            working = working.sort_values(
                by=[*dedup_subset, "clipped"],
                ascending=[*([True] * len(dedup_subset)), True],
                na_position="last",
            )
        working = working.drop_duplicates(subset=dedup_subset, keep="first")

    preferred_cols = [
        col for col in _EXPECTED_COLUMNS if col in working.columns and col != "geometry"
    ]
    extra_cols = [
        col
        for col in working.columns
        if col not in preferred_cols and col not in {"geometry", "tags"}
    ]
    ordered_cols = [*preferred_cols, *extra_cols, "geometry"]
    result = gpd.GeoDataFrame(
        working[ordered_cols].reset_index(drop=True),
        geometry="geometry",
        crs=PROJECT_CRS,
    )
    return result


def _parse_remaining_quota(rate_headers: dict[str, str]) -> int | None:
    raw = rate_headers.get("x-ratelimit-remaining")
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _child_tile_items(
    label: str,
    bbox: tuple[float, float, float, float],
    depth: int,
) -> list[tuple[str, tuple[float, float, float, float], int]]:
    sub_bboxes = split_bbox(bbox, rows=2, cols=2)
    return [
        (f"{label}_{idx // 2}_{idx % 2}", sub_bbox, depth + 1)
        for idx, sub_bbox in enumerate(sub_bboxes)
    ]


def download_region_osm_history(
    bbox: tuple[float, float, float, float],
    output_path: Path,
    *,
    api_key: str,
    region_name: str = "hamburg",
    rows: int = 2,
    cols: int = 2,
    time_range: str = DEFAULT_TIME_RANGE,
    osm_filter: str = DEFAULT_OSM_FILTER,
    tile_cache_dir: Path | None = None,
    min_interval_s: float = 4.5,
    min_remaining_quota: int = 10,
    max_split_depth: int = 2,
    force: bool = False,
    fetcher: TileFetcher | None = None,
) -> tuple[gpd.GeoDataFrame, dict[str, int | str | None]]:
    """Download tiled raw OSM history with disk caching, adaptive splitting, and quota guards."""
    tiles = split_bbox(bbox, rows=rows, cols=cols)
    cache_dir = tile_cache_dir if tile_cache_dir is not None else RAW_OSM_TILES_DIR / region_name
    cache_dir.mkdir(parents=True, exist_ok=True)

    active_fetcher: TileFetcher
    if fetcher is None:

        def _default_fetch(
            tile_bbox: tuple[float, float, float, float],
        ) -> tuple[gpd.GeoDataFrame, dict[str, str]]:
            return fetch_ohsome_tile(
                tile_bbox,
                api_key=api_key,
                time_range=time_range,
                osm_filter=osm_filter,
            )

        active_fetcher = _default_fetch
    else:
        active_fetcher = fetcher

    queue: list[tuple[str, tuple[float, float, float, float], int]] = [
        (f"tile_{idx // cols}_{idx % cols}", tile_bbox, 0) for idx, tile_bbox in enumerate(tiles)
    ]
    tile_frames: list[gpd.GeoDataFrame] = []
    live_requests = 0
    cached_tiles = 0
    total_leaf_tiles = 0
    last_request_monotonic: float | None = None
    last_remaining: int | None = None
    last_reset: str | None = None

    while queue:
        label, tile_bbox, depth = queue.pop(0)
        tile_path = cache_dir / f"{label}.parquet"

        if tile_path.is_file() and not force:
            tile_frames.append(gpd.read_parquet(tile_path))
            cached_tiles += 1
            total_leaf_tiles += 1
            continue

        if not force and depth < max_split_depth:
            children = _child_tile_items(label, tile_bbox, depth)
            if any(
                (cache_dir / f"{child_label}.parquet").is_file() for child_label, _, _ in children
            ):
                queue = [*children, *queue]
                continue

        if last_remaining is not None and last_remaining < min_remaining_quota:
            raise RuntimeError(
                f"Stopping before {label} to preserve quota: "
                f"x-ratelimit-remaining={last_remaining} < {min_remaining_quota}. "
                f"Already-fetched tiles are cached in {cache_dir}."
            )

        if last_request_monotonic is not None and min_interval_s > 0:
            elapsed = time.monotonic() - last_request_monotonic
            wait_s = min_interval_s - elapsed
            if wait_s > 0:
                time.sleep(wait_s)

        try:
            tile_gdf, rate_headers = active_fetcher(tile_bbox)
        except TruncatedParquetError as exc:
            last_request_monotonic = time.monotonic()
            live_requests += 1
            remaining = _parse_remaining_quota(exc.rate_headers)
            if remaining is not None:
                last_remaining = remaining
            if "x-ratelimit-reset" in exc.rate_headers:
                last_reset = exc.rate_headers["x-ratelimit-reset"]

            if depth >= max_split_depth:
                raise
            if last_remaining is not None and last_remaining < min_remaining_quota:
                raise RuntimeError(
                    f"Stopped after truncated {label} to preserve quota: "
                    f"x-ratelimit-remaining={last_remaining} < {min_remaining_quota}. "
                    f"Cached tiles are saved in {cache_dir}."
                ) from exc
            print(f"{label} truncated/timed out ({exc}); splitting into 2x2 sub-tiles.")
            queue = [*_child_tile_items(label, tile_bbox, depth), *queue]
            continue

        last_request_monotonic = time.monotonic()
        live_requests += 1

        remaining = _parse_remaining_quota(rate_headers)
        if remaining is not None:
            last_remaining = remaining
        if "x-ratelimit-reset" in rate_headers:
            last_reset = rate_headers["x-ratelimit-reset"]

        normalized_tile = normalize_raw_osm_gdf(tile_gdf)
        normalized_tile.to_parquet(tile_path, index=False)
        tile_frames.append(normalized_tile)
        total_leaf_tiles += 1

        if queue and last_remaining is not None and last_remaining < min_remaining_quota:
            raise RuntimeError(
                f"Stopped after {label} to preserve quota: "
                f"x-ratelimit-remaining={last_remaining} < {min_remaining_quota}. "
                f"Cached tiles are saved in {cache_dir}."
            )

    if tile_frames:
        combined = gpd.GeoDataFrame(
            pd.concat(tile_frames, ignore_index=True),
            geometry="geometry",
            crs=PROJECT_CRS,
        )
        result = normalize_raw_osm_gdf(combined)
    else:
        result = _empty_raw_gdf(crs=PROJECT_CRS)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(output_path, index=False)

    stats: dict[str, int | str | None] = {
        "total_tiles": total_leaf_tiles,
        "cached_tiles": cached_tiles,
        "live_requests": live_requests,
        "remaining_quota": last_remaining,
        "quota_reset": last_reset,
        "rows": len(result),
        "unique_osm_ways": (
            int(result["osm_way_id"].nunique()) if "osm_way_id" in result.columns else 0
        ),
    }
    return result, stats


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download raw historical OSM road data via ohsome API v2."
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Fetch a tiny central Hamburg bbox in 1 request to verify the API contract.",
    )
    parser.add_argument("--rows", type=int, default=2, help="Number of tile rows (default: 2).")
    parser.add_argument("--cols", type=int, default=2, help="Number of tile columns (default: 2).")
    parser.add_argument(
        "--time",
        default=DEFAULT_TIME_RANGE,
        help=f"ISO time range (default: {DEFAULT_TIME_RANGE}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output Parquet path (defaults to data/raw/osm_history_hamburg[_smoke].parquet).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ignore cached tiles and re-download from ohsome API v2.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    api_key = load_api_key()

    if args.smoke_test:
        bbox = HAMBURG_SMOKE_BBOX
        rows, cols = 1, 1
        region_name = "hamburg_smoke"
        output_path = args.output or RAW_OSM_SMOKE_PATH
    else:
        bbox = HAMBURG_BBOX
        rows, cols = args.rows, args.cols
        region_name = "hamburg"
        output_path = args.output or RAW_OSM_HAMBURG_PATH

    result, stats = download_region_osm_history(
        bbox,
        output_path,
        api_key=api_key,
        region_name=region_name,
        rows=rows,
        cols=cols,
        time_range=args.time,
        force=args.force,
    )

    print(
        f"Saved {stats['rows']} rows ({stats['unique_osm_ways']} unique osm_way_id) "
        f"in CRS {result.crs} to {output_path}"
    )
    print(
        f"Tiles: {stats['total_tiles']} total, {stats['cached_tiles']} cached, "
        f"{stats['live_requests']} live request(s); "
        f"x-ratelimit-remaining={stats['remaining_quota']}"
    )
    print(f"Columns: {', '.join(result.columns)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

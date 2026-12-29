from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString

from speed_limits.datasets.osm_degurba.osm_download import (
    download_region_osm_history,
    normalize_raw_osm_gdf,
    split_bbox,
)
from speed_limits.schemas import PROJECT_CRS


def _sample_tile_gdf(osm_id: int = 1001, *, clipped: bool = False) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        [
            {
                "osm_id": osm_id,
                "version": 1,
                "minor_version": 0,
                "changeset_id": 500,
                "edit_timestamp": pd.Timestamp("2022-05-01T12:00:00Z"),
                "valid_to_timestamp": pd.Timestamp("2023-05-01T12:00:00Z"),
                "tags": {"highway": "secondary", "maxspeed": "50"},
                "clipped": clipped,
                "geometry": LineString([(9.99, 53.55), (10.00, 53.55)]),
            }
        ],
        crs="EPSG:4326",
    )


def test_split_bbox() -> None:
    tiles = split_bbox((9.0, 53.0, 10.0, 54.0), rows=2, cols=3)
    assert len(tiles) == 6
    assert min(t[0] for t in tiles) == 9.0
    assert max(t[2] for t in tiles) == 10.0
    assert min(t[1] for t in tiles) == 53.0
    assert max(t[3] for t in tiles) == 54.0


def test_normalize_raw_osm_gdf() -> None:
    raw = pd.concat(
        [_sample_tile_gdf(clipped=True), _sample_tile_gdf(clipped=False)],
        ignore_index=True,
    )
    result = normalize_raw_osm_gdf(raw)

    assert len(result) == 1
    assert str(result.crs) == PROJECT_CRS
    row = result.iloc[0]
    assert row["osm_way_id"] == 1001
    assert row["highway"] == "secondary"
    assert row["maxspeed"] == "50"
    assert row["length_m"] > 0
    assert not bool(row["clipped"])


def test_download_caches_tiles(tmp_path: Path) -> None:
    calls = 0

    def fake_fetcher(
        bbox: tuple[float, float, float, float],
    ) -> tuple[gpd.GeoDataFrame, dict[str, str]]:
        nonlocal calls
        calls += 1
        return _sample_tile_gdf(osm_id=calls), {"x-ratelimit-remaining": "200"}

    output_path = tmp_path / "hamburg.parquet"
    cache_dir = tmp_path / "tiles"

    _, stats1 = download_region_osm_history(
        (9.9, 53.5, 10.1, 53.6),
        output_path,
        api_key="test-key",
        rows=1,
        cols=2,
        tile_cache_dir=cache_dir,
        min_interval_s=0.0,
        fetcher=fake_fetcher,
    )
    assert stats1["live_requests"] == 2
    assert output_path.is_file()

    _, stats2 = download_region_osm_history(
        (9.9, 53.5, 10.1, 53.6),
        output_path,
        api_key="test-key",
        rows=1,
        cols=2,
        tile_cache_dir=cache_dir,
        min_interval_s=0.0,
        fetcher=fake_fetcher,
    )
    assert stats2["live_requests"] == 0
    assert stats2["cached_tiles"] == 2
    assert calls == 2

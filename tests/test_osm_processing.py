import geopandas as gpd
import pandas as pd
from shapely.geometry import LineString, Polygon

from speed_limits.osm_processing import (
    attach_degurba,
    extract_osm_segments,
    parse_numeric_speed,
)
from speed_limits.schemas import PROJECT_CRS, SEGMENTS_SCHEMA, validate_dataframe


def test_parse_numeric_speed() -> None:
    assert parse_numeric_speed("50") == 50
    assert parse_numeric_speed(" 30 ") == 30
    for bad in ("20 mph", "none", "walk", "signals", "3,6", None):
        assert parse_numeric_speed(bad) is None


def test_extract_osm_segments() -> None:
    line = LineString([(9.99, 53.55), (10.00, 53.55)])
    raw = gpd.GeoDataFrame(
        [
            # Treated: single persistent reduction 50 -> 30
            {
                "osm_way_id": 1,
                "version": 2,
                "minor_version": 0,
                "valid_from": pd.Timestamp("2022-05-01T00:00:00Z"),
                "valid_to": pd.Timestamp("2222-01-01T00:00:00Z"),
                "highway": "primary",
                "maxspeed": "30",
                "maxspeed_conditional": None,
                "tags_before": {"maxspeed": "50"},
                "contribution_type": "TAG",
                "geometry": line,
            },
            # Oscillating way: 50 -> 30 -> 50 (must be dropped)
            {
                "osm_way_id": 2,
                "version": 2,
                "minor_version": 0,
                "valid_from": pd.Timestamp("2022-01-01T00:00:00Z"),
                "valid_to": pd.Timestamp("2022-06-01T00:00:00Z"),
                "highway": "residential",
                "maxspeed": "30",
                "maxspeed_conditional": None,
                "tags_before": {"maxspeed": "50"},
                "contribution_type": "TAG",
                "geometry": line,
            },
            {
                "osm_way_id": 2,
                "version": 3,
                "minor_version": 0,
                "valid_from": pd.Timestamp("2022-06-01T00:00:00Z"),
                "valid_to": pd.Timestamp("2222-01-01T00:00:00Z"),
                "highway": "residential",
                "maxspeed": "50",
                "maxspeed_conditional": None,
                "tags_before": {"maxspeed": "30"},
                "contribution_type": "TAG",
                "geometry": line,
            },
            # Control: constant 50 km/h
            {
                "osm_way_id": 3,
                "version": 1,
                "minor_version": 0,
                "valid_from": pd.Timestamp("2021-01-01T00:00:00Z"),
                "valid_to": pd.Timestamp("2222-01-01T00:00:00Z"),
                "highway": "secondary",
                "maxspeed": "50",
                "maxspeed_conditional": None,
                "tags_before": {"maxspeed": "50"},
                "contribution_type": "GEOMETRY",
                "geometry": line,
            },
            # Disallowed road class (must be dropped)
            {
                "osm_way_id": 4,
                "version": 1,
                "minor_version": 0,
                "valid_from": pd.Timestamp("2021-01-01T00:00:00Z"),
                "valid_to": pd.Timestamp("2222-01-01T00:00:00Z"),
                "highway": "construction",
                "maxspeed": "30",
                "maxspeed_conditional": None,
                "tags_before": {"maxspeed": "50"},
                "contribution_type": "TAG",
                "geometry": line,
            },
        ],
        crs="EPSG:4326",
    )

    segs = extract_osm_segments(raw)
    assert set(segs["osm_way_id"]) == {1, 3}
    treated = segs[segs["osm_way_id"] == 1].iloc[0]
    control = segs[segs["osm_way_id"] == 3].iloc[0]
    assert treated["is_treated"] and treated["speed_before"] == 50 and treated["speed_after"] == 30
    assert (not control["is_treated"]) and control["speed_before"] == 50
    assert pd.isna(control["change_date"])

    degurba = gpd.GeoDataFrame(
        {
            "degurba": ["urban"],
            "geometry": [Polygon([(9.9, 53.5), (10.1, 53.5), (10.1, 53.6), (9.9, 53.6)])],
        },
        crs="EPSG:4326",
    ).to_crs(PROJECT_CRS)
    result = attach_degurba(segs, degurba)
    assert len(result) == 2
    assert set(result["degurba"]) == {"urban"}
    validate_dataframe(result, SEGMENTS_SCHEMA)

"""Process raw historical OSM data and join DEGURBA into validated SEGMENTS_SCHEMA output."""

from __future__ import annotations

import argparse
import re
from collections.abc import Sequence
from pathlib import Path

import geopandas as gpd
import pandas as pd

from speed_limits.datasets.osm_degurba.degurba_download import RAW_DEGURBA_GERMANY_PATH
from speed_limits.datasets.osm_degurba.osm_download import RAW_OSM_HAMBURG_PATH
from speed_limits.schemas import (
    PROJECT_CRS,
    SEGMENTS_PATH,
    SEGMENTS_SCHEMA,
    validate_dataframe,
)

ALLOWED_HIGHWAYS: frozenset[str] = frozenset(
    {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "unclassified",
        "residential",
    }
)
MIN_PERSISTENCE_DAYS = 30
_MIN_SPEED_KMH = 5
_MAX_SPEED_KMH = 150
_INT_SPEED_RE = re.compile(r"^\s*(\d+)\s*$")


def parse_numeric_speed(value: object) -> int | None:
    """Parse a pure integer km/h speed string within [5, 150], else return None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    match = _INT_SPEED_RE.match(str(value))
    if not match:
        return None
    speed = int(match.group(1))
    if _MIN_SPEED_KMH <= speed <= _MAX_SPEED_KMH:
        return speed
    return None


def _get_tag_value(tags: object, key: str) -> str | None:
    if tags is None:
        return None
    if isinstance(tags, dict):
        val = tags.get(key)
        return None if val is None else str(val)
    if isinstance(tags, (list, tuple)):
        for item in tags:
            if isinstance(item, (list, tuple)) and len(item) == 2 and item[0] == key:
                val = item[1]
                return None if val is None else str(val)
    return None


def _to_naive_utc_ns(series: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(series, utc=True, errors="coerce")
    return parsed.dt.tz_convert(None).astype("datetime64[ns]")


def extract_osm_segments(
    raw_gdf: gpd.GeoDataFrame,
    *,
    allowed_highways: frozenset[str] = ALLOWED_HIGHWAYS,
    min_persistence_days: int = MIN_PERSISTENCE_DAYS,
) -> gpd.GeoDataFrame:
    """Extract clean treated (single numeric reduction) and control (constant speed) segments."""
    columns = [col for col in SEGMENTS_SCHEMA.column_names if col != "degurba"]
    if raw_gdf.empty:
        return gpd.GeoDataFrame(
            {col: pd.Series(dtype="object") for col in columns if col != "geometry"},
            geometry=gpd.GeoSeries([], crs=PROJECT_CRS),
            crs=PROJECT_CRS,
        )

    df = raw_gdf.copy()
    if df.crs is None:
        df = df.set_crs("EPSG:4326")
    if str(df.crs) != PROJECT_CRS:
        df = df.to_crs(PROJECT_CRS)

    sort_cols = [c for c in ("osm_way_id", "valid_from", "version", "minor_version") if c in df]
    df = df.sort_values(sort_cols, kind="mergesort").reset_index(drop=True)

    df["speed_num"] = df["maxspeed"].map(parse_numeric_speed)
    if "tags_before" in df.columns:
        df["speed_before_num"] = df["tags_before"].map(
            lambda tags: parse_numeric_speed(_get_tag_value(tags, "maxspeed"))
        )
    else:
        df["speed_before_num"] = None

    # Exclude ways whose final chronological event is a deletion.
    last_rows = df.groupby("osm_way_id", sort=False).tail(1).copy()
    if "contribution_type" in last_rows.columns:
        deleted_ids = set(last_rows.loc[last_rows["contribution_type"] == "DELETION", "osm_way_id"])
        df = df[~df["osm_way_id"].isin(deleted_ids)].copy()
        last_rows = last_rows[~last_rows["osm_way_id"].isin(deleted_ids)].copy()

    # Keep only drivable allowed road classes with valid positive-length geometries.
    last_rows["length_m"] = last_rows.geometry.length
    valid_latest = last_rows[
        last_rows["highway"].isin(allowed_highways)
        & last_rows.geometry.notna()
        & ~last_rows.geometry.is_empty
        & (last_rows["length_m"] > 0)
    ].copy()

    valid_ids = set(valid_latest["osm_way_id"])
    df = df[df["osm_way_id"].isin(valid_ids)].copy()

    # Explicit numeric transitions where both before and after values are numeric and differ.
    is_transition = (
        df["speed_before_num"].notna()
        & df["speed_num"].notna()
        & (df["speed_num"] != df["speed_before_num"])
    )
    transitions = df[is_transition].copy()
    trans_counts = transitions.groupby("osm_way_id").size()

    single_trans_ids = set(trans_counts[trans_counts == 1].index)
    single_trans = transitions[transitions["osm_way_id"].isin(single_trans_ids)].copy()
    single_reductions = single_trans[single_trans["speed_num"] < single_trans["speed_before_num"]]

    if "valid_from" in single_reductions.columns and "valid_to" in single_reductions.columns:
        valid_from_dt = pd.to_datetime(single_reductions["valid_from"], utc=True, errors="coerce")
        valid_to_dt = pd.to_datetime(single_reductions["valid_to"], utc=True, errors="coerce")
        # Open-ended current versions have far-future valid_to (e.g. 2222-01-01).
        persisted = valid_to_dt.isna() | (
            (valid_to_dt - valid_from_dt) >= pd.Timedelta(days=min_persistence_days)
        )
        single_reductions = single_reductions[persisted].copy()

    reduction_info = single_reductions[
        ["osm_way_id", "speed_before_num", "speed_num", "valid_from"]
    ].rename(
        columns={
            "speed_before_num": "_speed_before",
            "speed_num": "_speed_after",
            "valid_from": "_change_ts",
        }
    )
    treated_latest = valid_latest.merge(reduction_info, on="osm_way_id", how="inner")
    if "maxspeed_conditional" in df.columns and not treated_latest.empty:
        cond_after = df.merge(
            treated_latest[["osm_way_id", "_change_ts"]],
            on="osm_way_id",
            how="inner",
        )
        cond_after = cond_after[cond_after["valid_from"] >= cond_after["_change_ts"]]
        restricted_ids = set(
            cond_after.loc[cond_after["maxspeed_conditional"].notna(), "osm_way_id"]
        )
        treated_latest["is_time_restricted"] = treated_latest["osm_way_id"].isin(restricted_ids)
    else:
        treated_latest["is_time_restricted"] = False

    treated_df = gpd.GeoDataFrame(
        {
            "segment_id": "osm_" + treated_latest["osm_way_id"].astype("int64").astype(str),
            "osm_way_id": treated_latest["osm_way_id"].astype("int64"),
            "highway": treated_latest["highway"].astype(str),
            "length_m": treated_latest["length_m"].astype("float64"),
            "is_treated": True,
            "speed_before": treated_latest["_speed_before"].astype("int16"),
            "speed_after": treated_latest["_speed_after"].astype("int16"),
            "change_date": _to_naive_utc_ns(treated_latest["_change_ts"]),
            "is_time_restricted": treated_latest["is_time_restricted"].astype(bool),
            "geometry": treated_latest["geometry"],
        },
        geometry="geometry",
        crs=PROJECT_CRS,
    )

    # Control candidates: 0 explicit transitions and exactly 1 constant numeric speed.
    changed_ids = set(transitions["osm_way_id"])
    unchanged_df = df[~df["osm_way_id"].isin(changed_ids)]
    speed_nunique = unchanged_df.groupby("osm_way_id")["speed_num"].nunique(dropna=True)
    stable_ids = set(speed_nunique[speed_nunique == 1].index)

    stable_speeds = (
        unchanged_df[
            unchanged_df["osm_way_id"].isin(stable_ids) & unchanged_df["speed_num"].notna()
        ]
        .groupby("osm_way_id", sort=False)["speed_num"]
        .last()
        .rename("const_speed")
        .reset_index()
    )
    control_latest = valid_latest.merge(stable_speeds, on="osm_way_id", how="inner")

    if "maxspeed_conditional" in control_latest.columns:
        control_restricted = control_latest["maxspeed_conditional"].notna()
    else:
        control_restricted = False

    control_df = gpd.GeoDataFrame(
        {
            "segment_id": "osm_" + control_latest["osm_way_id"].astype("int64").astype(str),
            "osm_way_id": control_latest["osm_way_id"].astype("int64"),
            "highway": control_latest["highway"].astype(str),
            "length_m": control_latest["length_m"].astype("float64"),
            "is_treated": False,
            "speed_before": control_latest["const_speed"].astype("int16"),
            "speed_after": control_latest["const_speed"].astype("int16"),
            "change_date": pd.Series(pd.NaT, index=control_latest.index, dtype="datetime64[ns]"),
            "is_time_restricted": pd.Series(
                control_restricted, index=control_latest.index, dtype=bool
            ),
            "geometry": control_latest["geometry"],
        },
        geometry="geometry",
        crs=PROJECT_CRS,
    )

    combined = pd.concat([treated_df, control_df], ignore_index=True)
    return gpd.GeoDataFrame(combined[columns], geometry="geometry", crs=PROJECT_CRS)


def attach_degurba(
    segments_gdf: gpd.GeoDataFrame,
    degurba_gdf: gpd.GeoDataFrame,
    *,
    max_nearest_distance_m: float = 5000.0,
) -> gpd.GeoDataFrame:
    """Spatially join DEGURBA urbanization class onto segments in EPSG:25832."""
    if segments_gdf.empty:
        out = segments_gdf.copy()
        out["degurba"] = pd.Series(dtype="object")
        return gpd.GeoDataFrame(
            out[list(SEGMENTS_SCHEMA.column_names)],
            geometry="geometry",
            crs=PROJECT_CRS,
        )

    segs = segments_gdf.copy()
    if str(segs.crs) != PROJECT_CRS:
        segs = segs.to_crs(PROJECT_CRS)
    polys = degurba_gdf[["degurba", "geometry"]].copy()
    if str(polys.crs) != PROJECT_CRS:
        polys = polys.to_crs(PROJECT_CRS)

    pts = gpd.GeoDataFrame(
        {"_seg_idx": segs.index},
        geometry=segs.geometry.representative_point(),
        crs=PROJECT_CRS,
    )
    joined = gpd.sjoin(pts, polys, how="left", predicate="within")
    joined = joined[~joined.index.duplicated(keep="first")]
    segs["degurba"] = joined["degurba"].reindex(segs.index)

    unmatched_mask = segs["degurba"].isna()
    if unmatched_mask.any():
        unmatched_pts = gpd.GeoDataFrame(
            {"_seg_idx": segs.index[unmatched_mask]},
            geometry=segs.loc[unmatched_mask].geometry.representative_point(),
            crs=PROJECT_CRS,
        )
        nearest = gpd.sjoin_nearest(
            unmatched_pts,
            polys,
            how="left",
            max_distance=max_nearest_distance_m,
        )
        nearest = nearest[~nearest.index.duplicated(keep="first")]
        segs.loc[unmatched_mask, "degurba"] = nearest["degurba"].reindex(segs.index[unmatched_mask])

    segs = segs[segs["degurba"].notna()].copy()
    return gpd.GeoDataFrame(
        segs[list(SEGMENTS_SCHEMA.column_names)].reset_index(drop=True),
        geometry="geometry",
        crs=PROJECT_CRS,
    )


def build_segments(
    raw_osm_path: Path = RAW_OSM_HAMBURG_PATH,
    degurba_path: Path = RAW_DEGURBA_GERMANY_PATH,
    output_path: Path = SEGMENTS_PATH,
) -> gpd.GeoDataFrame:
    """Build, validate, and write data/processed/segments.parquet."""
    raw_osm = gpd.read_parquet(raw_osm_path, to_pandas_kwargs={"maps_as_pydicts": "strict"})
    degurba = gpd.read_parquet(degurba_path)

    segments = extract_osm_segments(raw_osm)
    segments = attach_degurba(segments, degurba)
    validate_dataframe(segments, SEGMENTS_SCHEMA)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    segments.to_parquet(output_path, index=False)
    return segments


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Process raw OSM history and DEGURBA into validated segments.parquet."
    )
    parser.add_argument("--raw-osm", type=Path, default=RAW_OSM_HAMBURG_PATH)
    parser.add_argument("--degurba", type=Path, default=RAW_DEGURBA_GERMANY_PATH)
    parser.add_argument("--output", type=Path, default=SEGMENTS_PATH)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    segments = build_segments(args.raw_osm, args.degurba, args.output)
    treated = segments[segments["is_treated"]]
    controls = segments[~segments["is_treated"]]

    print(
        f"Saved {len(segments):,} validated segments "
        f"({len(treated):,} treated, {len(controls):,} control) to {args.output}"
    )
    print("\nTreated by highway:")
    print(treated["highway"].value_counts().to_string())
    print("\nTreated by change year:")
    print(treated["change_date"].dt.year.value_counts().sort_index().to_string())
    print("\nAll segments by DEGURBA:")
    print(segments["degurba"].value_counts().to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

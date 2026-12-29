"""Downloader for Hamburg official speed-limit data (HH-SIB WFS 2.0.0)."""

from __future__ import annotations

import argparse
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

import geopandas as gpd
import httpx
import pandas as pd

from speed_limits.schemas import PROJECT_CRS, RAW_DATA_DIR

HAMBURG_SPEED_WFS_URL = "https://geodienste.hamburg.de/HH_WFS_Zulaessige_Hoechstgeschwindigkeiten"
HAMBURG_SPEED_LAYER = "de.hh.up:zulaessige_hoechstgeschwindigkeiten"
RAW_HAMBURG_OFFICIAL_SPEED_PATH = RAW_DATA_DIR / "hamburg_official_speed_limits.parquet"

_SPEED_RE = re.compile(r"^\s*(\d+)\s*(?:km/h)?\s*$", re.IGNORECASE)
_NO_SPECIAL_RULE = "keine sonderregelung"


def parse_official_speed(value: object) -> int | None:
    """Parse an official Hamburg speed label like '30 km/h' or '50' to int km/h."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if not text:
        return None
    match = _SPEED_RE.match(text)
    if match:
        return int(match.group(1))
    return None


def _is_special_rule(value: object) -> bool:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return False
    text = str(value).strip().lower()
    return bool(text) and text != _NO_SPECIAL_RULE


def _detect_and_reproject(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if not gdf.empty:
        minx, miny, maxx, maxy = gdf.total_bounds
        looks_projected = max(abs(minx), abs(maxx)) > 180 or max(abs(miny), abs(maxy)) > 90
        if looks_projected:
            # Some WFS GeoJSON endpoints omit or mislabel CRS while emitting EPSG:25832 coords.
            return gdf.set_crs(PROJECT_CRS, allow_override=True)
    if gdf.crs is None:
        gdf = gdf.set_crs("EPSG:4326")
    if str(gdf.crs) != PROJECT_CRS:
        gdf = gdf.to_crs(PROJECT_CRS)
    return gdf


def normalize_official_hamburg_gdf(
    raw_gdf: gpd.GeoDataFrame,
    *,
    layer: str = HAMBURG_SPEED_LAYER,
) -> gpd.GeoDataFrame:
    """Standardize Hamburg WFS speed-limit features into EPSG:25832."""
    gdf = _detect_and_reproject(raw_gdf.copy())

    in_raw = gdf.get("geschwindigkeit_in", pd.Series(None, index=gdf.index))
    gegen_raw = gdf.get("geschwindigkeit_gegen", pd.Series(None, index=gdf.index))
    sr_in = gdf.get("sonderregelung_in", pd.Series(None, index=gdf.index))
    sr_gegen = gdf.get("sonderregelung_gegen", pd.Series(None, index=gdf.index))

    in_kmh = in_raw.map(parse_official_speed).astype("Int16")
    gegen_kmh = gegen_raw.map(parse_official_speed).astype("Int16")
    official_kmh = in_kmh.fillna(gegen_kmh).astype("Int16")

    has_diff = (in_kmh.notna() & gegen_kmh.notna() & (in_kmh != gegen_kmh)).fillna(False)
    is_cond = (sr_in.map(_is_special_rule) | sr_gegen.map(_is_special_rule)).fillna(False)

    if "id" in gdf.columns:
        official_id = gdf["id"].astype(str)
    else:
        official_id = pd.Series(
            [f"hh_{idx}" for idx in range(len(gdf))],
            index=gdf.index,
            dtype="string",
        )

    out = gpd.GeoDataFrame(
        {
            "official_id": official_id,
            "layer": layer,
            "official_speed_kmh": official_kmh,
            "official_speed_in_kmh": in_kmh,
            "official_speed_gegen_kmh": gegen_kmh,
            "official_speed_raw": in_raw.astype("string"),
            "has_direction_diff": has_diff.astype(bool),
            "is_conditional": is_cond.astype(bool),
            "sonderregelung_in": sr_in.astype("string"),
            "zone_bereich": gdf.get("zone_bereich", pd.Series("", index=gdf.index)).astype(
                "string"
            ),
            "strassenname": gdf.get("strassenname", pd.Series("", index=gdf.index)).astype(
                "string"
            ),
            "klasse": gdf.get("klasse", pd.Series("", index=gdf.index)).astype("string"),
            "wegeart": gdf.get("wegeart", pd.Series("", index=gdf.index)).astype("string"),
            "geometry": gdf["geometry"],
        },
        geometry="geometry",
        crs=PROJECT_CRS,
    )
    out = out[out.geometry.notna() & ~out.geometry.is_empty].reset_index(drop=True)
    return out


def download_hamburg_official_speed_limits(
    output_path: Path = RAW_HAMBURG_OFFICIAL_SPEED_PATH,
    *,
    layer: str = HAMBURG_SPEED_LAYER,
    page_size: int = 5000,
    force: bool = False,
    timeout_s: float = 120.0,
) -> gpd.GeoDataFrame:
    """Download all features from Hamburg's WFS speed-limit layer into EPSG:25832 Parquet."""
    if output_path.is_file() and not force:
        return gpd.read_parquet(output_path)

    frames: list[gpd.GeoDataFrame] = []
    start_index = 0

    with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
        while True:
            resp = client.get(
                HAMBURG_SPEED_WFS_URL,
                params={
                    "SERVICE": "WFS",
                    "VERSION": "2.0.0",
                    "REQUEST": "GetFeature",
                    "TYPENAMES": layer,
                    "COUNT": page_size,
                    "STARTINDEX": start_index,
                    "OUTPUTFORMAT": "application/geo+json",
                },
            )
            resp.raise_for_status()
            if not resp.content:
                break

            with tempfile.NamedTemporaryFile(suffix=".geojson") as tmp_file:
                tmp_file.write(resp.content)
                tmp_file.flush()
                page_gdf = gpd.read_file(tmp_file.name)

            if page_gdf.empty:
                break

            frames.append(page_gdf)
            print(f"Fetched {len(page_gdf):,} features at start_index={start_index:,}")
            if len(page_gdf) < page_size:
                break
            start_index += len(page_gdf)

    if not frames:
        raise RuntimeError(f"No features returned by {HAMBURG_SPEED_WFS_URL} for layer {layer}.")

    combined = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), geometry="geometry")
    result = normalize_official_hamburg_gdf(combined, layer=layer)
    result = result.drop_duplicates(subset=["official_id"], keep="first").reset_index(drop=True)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(output_path, index=False)
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download Hamburg official speed-limit data from HH-SIB WFS 2.0.0."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=RAW_HAMBURG_OFFICIAL_SPEED_PATH,
        help=f"Output Parquet path (default: {RAW_HAMBURG_OFFICIAL_SPEED_PATH}).",
    )
    parser.add_argument("--force", action="store_true", help="Re-download even if cached.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    gdf = download_hamburg_official_speed_limits(args.output, force=args.force)
    print(f"Saved {len(gdf):,} official Hamburg speed-limit segments in {gdf.crs} to {args.output}")
    print(f"Conditional rules: {int(gdf['is_conditional'].sum()):,}")
    print(f"Direction-asymmetric: {int(gdf['has_direction_diff'].sum()):,}")
    print("\nTop official_speed_kmh values:")
    print(gdf["official_speed_kmh"].value_counts(dropna=False).head(12).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

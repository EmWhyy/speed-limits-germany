"""Downloader for official Eurostat GISCO DEGURBA polygons for Germany."""

from __future__ import annotations

import argparse
import re
import tempfile
import zipfile
from collections.abc import Sequence
from pathlib import Path

import geopandas as gpd
import httpx

from speed_limits.schemas import PROJECT_CRS, RAW_DATA_DIR, DegurbaClass

EUROSTAT_BASE_URL = "https://ec.europa.eu"
EUROSTAT_DEGURBA_PAGE_URL = (
    f"{EUROSTAT_BASE_URL}/eurostat/web/gisco/geodata/population-distribution/degree-urbanisation"
)
DEFAULT_DGURBA_ZIP_URL = (
    f"{EUROSTAT_BASE_URL}/eurostat/documents/7116161/15125332/"
    "DGURBA_RG_01M_2021_4258.zip/09a07de6-f16e-af72-1178-123259fadefd"
)
RAW_DEGURBA_GERMANY_PATH = RAW_DATA_DIR / "degurba_germany.parquet"

DGURBA_CODE_MAP: dict[int, str] = {
    1: DegurbaClass.URBAN.value,
    2: DegurbaClass.SUBURBAN.value,
    3: DegurbaClass.RURAL.value,
}

_DGURBA_LINK_RE = re.compile(
    r'href=["\']([^"\']*DGURBA_RG_01M_(\d{4})_4258\.zip[^"\']*)["\']',
    re.IGNORECASE,
)


def _select_dgurba_zip_url(html: str, *, year: int | None = None) -> str:
    """Pick the latest (or requested year) DGURBA_RG_01M_*_4258.zip URL from Eurostat HTML."""
    matches: list[tuple[int, str]] = []
    for href, year_str in _DGURBA_LINK_RE.findall(html):
        ds_year = int(year_str)
        if year is not None and ds_year != year:
            continue
        url = href if href.startswith(("http://", "https://")) else f"{EUROSTAT_BASE_URL}{href}"
        matches.append((ds_year, url))

    if not matches:
        if year is None:
            return DEFAULT_DGURBA_ZIP_URL
        raise RuntimeError(f"No DGURBA_RG_01M_{year}_4258.zip link found on Eurostat DEGURBA page.")

    _, best_url = max(matches)
    return best_url


def _find_column(columns: Sequence[str], candidates: Sequence[str]) -> str | None:
    lower_map = {col.lower(): col for col in columns}
    for candidate in candidates:
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    return None


def _parse_dgurba_code(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return None


def download_degurba_germany(
    output_path: Path = RAW_DEGURBA_GERMANY_PATH,
    *,
    year: int | None = None,
    force: bool = False,
    timeout_s: float = 120.0,
) -> gpd.GeoDataFrame:
    """Download German Eurostat DEGURBA polygons (urban/suburban/rural) in EPSG:25832."""
    if output_path.is_file() and not force:
        return gpd.read_parquet(output_path)

    with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
        page_resp = client.get(EUROSTAT_DEGURBA_PAGE_URL)
        page_resp.raise_for_status()
        zip_url = _select_dgurba_zip_url(page_resp.text, year=year)

        data_resp = client.get(zip_url)
        data_resp.raise_for_status()
        zip_bytes = data_resp.content

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        zip_path = tmp_path / "dgurba.zip"
        zip_path.write_bytes(zip_bytes)

        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp_path)

        vector_files = [
            *tmp_path.rglob("*.gpkg"),
            *tmp_path.rglob("*.shp"),
            *tmp_path.rglob("*.geojson"),
        ]
        if not vector_files:
            raise RuntimeError(f"No vector file (.gpkg/.shp/.geojson) found inside {zip_url}.")
        raw_gdf = gpd.read_file(vector_files[0])

    cntr_col = _find_column(raw_gdf.columns, ("CNTR_CODE", "CNTR_ID", "COUNTRY"))
    if cntr_col is not None:
        de_gdf = raw_gdf[raw_gdf[cntr_col] == "DE"].copy()
    else:
        de_gdf = raw_gdf.copy()

    if de_gdf.empty:
        raise RuntimeError(
            f"No German features found in DEGURBA dataset (columns: {list(raw_gdf.columns)})."
        )

    degurba_col = _find_column(de_gdf.columns, ("DGURBA", "DEGURBA", "DGURBA_CLASS"))
    if degurba_col is None:
        raise RuntimeError(
            f"No DGURBA/DEGURBA column found in dataset; found: {list(de_gdf.columns)}"
        )

    id_col = _find_column(de_gdf.columns, ("LAU_ID", "GISCO_ID", "LAU_CODE", "ID"))
    name_col = _find_column(de_gdf.columns, ("LAU_NAME", "NAME_LATN", "NAME"))

    de_gdf["degurba"] = de_gdf[degurba_col].map(_parse_dgurba_code).map(DGURBA_CODE_MAP)
    de_gdf = de_gdf[de_gdf["degurba"].notna()].copy()
    de_gdf["lau_id"] = de_gdf[id_col].astype(str) if id_col else de_gdf.index.astype(str)
    de_gdf["lau_name"] = de_gdf[name_col].astype(str) if name_col else ""

    de_gdf = de_gdf.to_crs(PROJECT_CRS)
    result = gpd.GeoDataFrame(
        de_gdf[["lau_id", "lau_name", "degurba", "geometry"]].reset_index(drop=True),
        geometry="geometry",
        crs=PROJECT_CRS,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(output_path, index=False)
    print(f"Downloaded {zip_url}")
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download official Eurostat GISCO DEGURBA polygons for Germany."
    )
    parser.add_argument("--year", type=int, default=None, help="Reference year (default: latest).")
    parser.add_argument(
        "--output",
        type=Path,
        default=RAW_DEGURBA_GERMANY_PATH,
        help=f"Output Parquet path (default: {RAW_DEGURBA_GERMANY_PATH}).",
    )
    parser.add_argument("--force", action="store_true", help="Re-download even if cached.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    gdf = download_degurba_germany(args.output, year=args.year, force=args.force)
    print(f"Saved {len(gdf):,} German DEGURBA polygons in {gdf.crs} to {args.output}")
    print("DEGURBA counts:")
    for label, count in gdf["degurba"].value_counts().items():
        print(f"  {label}: {count:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import geopandas as gpd
import pandas as pd
import pytest

from speed_limits.datasets.unfallatlas.prepare import (
    prepare_year,
    standardize_crashes,
)
from speed_limits.datasets.unfallatlas.schema import CRASH_COLUMNS, CRASH_DTYPES


def source_row(year):
    row = dict.fromkeys(CRASH_COLUMNS, "1")
    row.update(
        UIDENTSTLAE="000123",
        ULAND="01",
        UJAHR=str(year),
        LINREFX="578658,6",
        LINREFY="5975441,5",
        XGCSWGS84="10,1977",
        YGCSWGS84="53,9214",
    )
    if year < 2023:
        row.pop("PLST")
    if year == 2020:
        row["STRZUSTAND"] = row.pop("IstStrassenzustand")
    return pd.DataFrame([row], dtype="string")


@pytest.mark.parametrize("year", [2020, 2025])
def test_yearly_conversion_roundtrip(tmp_path, year):
    raw = source_row(year)
    raw.to_csv(tmp_path / f"Unfallorte_{year}.csv", sep=";", index=False)
    path = prepare_year(year, tmp_path, tmp_path / "processed")
    result = gpd.read_parquet(path)
    assert list(result.columns) == [*CRASH_COLUMNS.values(), "geometry"]
    assert {column: str(result[column].dtype) for column in CRASH_DTYPES} == CRASH_DTYPES
    assert len(result) == len(raw)
    assert result.loc[0, "crash_id"] == "000123"
    assert result.loc[0, "state_code"] == "01"
    assert result.loc[0, "weekday"] == 7  # Source Sunday=1 becomes ISO Sunday=7.
    assert result.loc[0, "severity"] == "fatal"
    assert result["involved_bicycle"].dtype == bool
    assert result.crs.to_epsg() == 25832
    assert result.geometry.x.iloc[0] == pytest.approx(578658.6)
    assert result["location_validation_level"].isna().iloc[0] == (year < 2023)


def test_invalid_indicator_is_rejected():
    raw = source_row(2025)
    raw["IstRad"] = "2"
    with pytest.raises(ValueError, match="involved_bicycle"):
        standardize_crashes(raw, 2025)

"""Download original Unfallatlas CSVs: python -m speed_limits.datasets.unfallatlas.download."""

import argparse
import csv
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

from speed_limits.datasets.unfallatlas.schema import TARGET_YEARS
from speed_limits.paths import RAW_UNFALLATLAS_DIR

BASE_URL = "https://www.opengeodata.nrw.de/produkte/transport_verkehr/unfallatlas"


def validate_csv(path: Path, year: int) -> int:
    """Check basic CSV structure and year; return the number of saved records."""
    # These source field names are ASCII, including in older Windows-encoded files.
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        required = {"UJAHR", "UMONAT", "UKATEGORIE", "LINREFX", "LINREFY"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name}: missing expected Unfallatlas columns")
        count = 0
        for row in reader:
            if row["UJAHR"] != str(year) or None in row or None in row.values():
                raise ValueError(f"{path.name}: unexpected year or malformed row {count + 2}")
            count += 1
    if not count:
        raise ValueError(f"{path.name}: CSV has no accident records")
    return count


def download_year(year: int, output_dir: Path = RAW_UNFALLATLAS_DIR) -> Path:
    """Save one year's CSV unchanged; reuse an existing file after validation."""
    if year not in TARGET_YEARS:
        raise ValueError(f"Unsupported year: {year}; choose from {TARGET_YEARS}")
    output_dir.mkdir(parents=True, exist_ok=True)
    destination = output_dir / f"Unfallorte_{year}.csv"
    if destination.exists():
        count = validate_csv(destination, year)
        print(f"{year}: reused {destination} ({count:,} records)")
        return destination

    url = f"{BASE_URL}/Unfallorte{year}_EPSG25832_CSV.zip"
    # Stage on the same filesystem for an atomic move, including on Windows.
    with TemporaryDirectory(dir=output_dir) as temporary:
        staging = Path(temporary)
        archive_path = staging / "download.zip"
        print(f"{year}: downloading {url}", flush=True)
        with urlopen(url, timeout=120) as response, archive_path.open("wb") as handle:
            shutil.copyfileobj(response, handle)
        with ZipFile(archive_path) as archive:
            members = [
                name for name in archive.namelist() if name.lower().endswith((".csv", ".txt"))
            ]
            if len(members) != 1:
                raise ValueError(f"{year}: expected one CSV in archive, found {len(members)}")
            csv_path = staging / "accidents.csv"
            with archive.open(members[0]) as source, csv_path.open("wb") as handle:
                shutil.copyfileobj(source, handle)
        count = validate_csv(csv_path, year)
        csv_path.replace(destination)
    print(f"{year}: saved {destination} ({count:,} records)")
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, choices=TARGET_YEARS, default=TARGET_YEARS)
    parser.add_argument("--output-dir", type=Path, default=RAW_UNFALLATLAS_DIR)
    args = parser.parse_args()
    for year in args.years:
        download_year(year, args.output_dir)


if __name__ == "__main__":
    main()

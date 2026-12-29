"""Download and prepare Unfallatlas data in one command."""

import argparse

from speed_limits.datasets.unfallatlas.download import download_year
from speed_limits.datasets.unfallatlas.prepare import prepare_year
from speed_limits.datasets.unfallatlas.schema import TARGET_YEARS
from speed_limits.paths import PROCESSED_CRASHES_DIR, RAW_UNFALLATLAS_DIR


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", nargs="+", type=int, choices=TARGET_YEARS, default=TARGET_YEARS)
    args = parser.parse_args()
    for year in args.years:
        download_year(year)
        prepare_year(year, RAW_UNFALLATLAS_DIR, PROCESSED_CRASHES_DIR)


if __name__ == "__main__":
    main()

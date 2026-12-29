# Unfallatlas data reference

Names and category domains are defined in `src/speed_limits/datasets/unfallatlas/schema.py`, based
on the official field documentation referenced below. IDs and administrative code
components remain strings. Severity becomes `fatal`, `severe`, or `slight`;
weekday becomes Monday=1 through Sunday=7. Other category codes remain numeric.
Involvement indicators become booleans. Geometry uses the original projected
coordinates in EPSG:25832; original WGS84 longitude and latitude are retained.
Export row numbers are dropped. Road-condition aliases are normalized, and
location validation level is missing for years before 2023.

All records are retained. The 2021 source has 866 repeated `UIDENTSTLAE` values:
`crash_id` preserves this source field and is **not a guaranteed unique key**.
The converter reports duplicates instead of deleting records or inventing IDs.
Unexpected columns, invalid category codes, missing required values, and invalid
coordinates stop conversion before the affected output file is replaced.

Read a prepared file with:

```python
import geopandas as gpd

crashes = gpd.read_parquet("data/processed/crashes/2025.parquet")
```

## Severity definitions

`severity` describes the most serious outcome in the whole crash. Counting rows
counts crashes, not individual casualties.

| Source `UKATEGORIE` | Label | Definition |
|---|---|---|
| 1 | `fatal` | At least one person died from crash injuries within 30 days. |
| 2 | `severe` | No fatalities; at least one person was immediately admitted for inpatient hospital treatment lasting at least 24 hours. |
| 3 | `slight` | At least one injured person, but no fatalities or severe injuries under the definitions above. |

Official references:

- [Unfallatlas category definitions, page 1](https://www.opengeodata.nrw.de/produkte/transport_verkehr/unfallatlas/DSB_Unfallatlas.pdf#page=1)
- [Destatis: fatalities](https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Verkehrsunfaelle/Glossar/getoetete.html)
- [Destatis: serious injuries](https://www.destatis.de/DE/Themen/Gesellschaft-Umwelt/Verkehrsunfaelle/Glossar/schwerverletzte.html)


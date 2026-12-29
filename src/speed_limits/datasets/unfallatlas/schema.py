"""Unfallatlas column names, output types, and valid source codes.

Detailed definitions and official references: docs/unfallatlas.md.
Only severity labels and weekday numbering are transformed.
"""

PROJECT_CRS = "EPSG:25832"
TARGET_YEARS = tuple(range(2020, 2026))

CRASH_COLUMNS = {
    # Identifiers (administrative codes are components, stored as strings).
    "UIDENTSTLAE": "crash_id",
    "ULAND": "state_code",
    "UREGBEZ": "administrative_region_code",
    "UKREIS": "district_code",
    "UGEMEINDE": "municipality_code",
    # Time (output weekday: Monday=1, Sunday=7).
    "UJAHR": "year",
    "UMONAT": "month",
    "USTUNDE": "hour",
    "UWOCHENTAG": "weekday",
    # Crash characteristics.
    "UKATEGORIE": "severity",
    "UART": "collision_type",
    "UTYP1": "accident_type",
    "ULICHTVERH": "light_condition",
    "IstStrassenzustand": "road_condition",
    # Road-user involvement (output booleans).
    "IstRad": "involved_bicycle",
    "IstPKW": "involved_car",
    "IstFuss": "involved_pedestrian",
    "IstKrad": "involved_motorcycle",
    "IstGkfz": "involved_goods_vehicle",
    "IstSonstige": "involved_other",
    # Location (projected coordinates become the geometry column).
    "XGCSWGS84": "longitude",
    "YGCSWGS84": "latitude",
    "PLST": "location_validation_level",
}

# Output pandas types, also preserved when reading the GeoParquet files.
# Int8 (capital I) supports missing values; other fields are non-nullable.
# Geometry is a Point in PROJECT_CRS, stored with GeoParquet CRS metadata.
CRASH_DTYPES = {
    "crash_id": "string",
    "state_code": "string",
    "administrative_region_code": "string",
    "district_code": "string",
    "municipality_code": "string",
    "year": "int16",
    "month": "int8",
    "hour": "int8",
    "weekday": "int8",
    "severity": "string",
    "collision_type": "int8",
    "accident_type": "int8",
    "light_condition": "int8",
    "road_condition": "int8",
    "involved_bicycle": "bool",
    "involved_car": "bool",
    "involved_pedestrian": "bool",
    "involved_motorcycle": "bool",
    "involved_goods_vehicle": "bool",
    "involved_other": "bool",
    "longitude": "float64",
    "latitude": "float64",
    "location_validation_level": "Int8",
}

# Most serious outcome per crash, not a count of individual casualties.
SEVERITY_LABELS = {
    1: "fatal",  # At least one death within 30 days.
    2: "severe",  # No deaths; immediate inpatient treatment for at least 24 hours.
    3: "slight",  # Injuries, with no deaths or severe injuries.
}

CATEGORY_VALUES = {
    "month": range(1, 13),
    "hour": range(24),
    "weekday": range(1, 8),
    "severity": SEVERITY_LABELS,
    "collision_type": range(10),
    "accident_type": range(1, 8),
    "light_condition": range(3),  # 0: daylight, 1: twilight, 2: darkness.
    "road_condition": range(3),  # 0: dry, 1: wet/damp/slippery, 2: winter slippery.
    "location_validation_level": (1, 2),  # Regular or extended bicycle location check.
}

"""BIS India daily overnight policy repo, preserving only published values."""
from datetime import date
from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, csv_records, iso_date, number

URL = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN"


def transform(rows: list[dict[str, str]]) -> Series:
    observations = []
    seen = set()
    for row in rows:
        period = iso_date(row.get("TIME_PERIOD"))
        if period in seen:
            raise DataError("BIS response contains duplicate dates")
        seen.add(period)
        if row.get("FREQ") != "D" or row.get("REF_AREA") != "IN" or row.get("UNIT_MEASURE") != "368" or row.get("UNIT_MULT") != "0":
            raise DataError("BIS response contains unexpected dimensions or units")
        value = row.get("OBS_VALUE")
        if value in ("NaN", "NA", "") and row.get("OBS_STATUS") in ("M", "H", "L"):
            continue  # Source-labelled missing/holiday observation, never zero-filled.
        observations.append(Observation(period, number(value, "OBS_VALUE")))
    return Series("rbi_repo_rate", "RBI overnight repo rate (BIS)", "daily", "percent", "BIS/RBI", "WS_CBPOL/D.IN",
                  "Official overnight repo rate since 2001; daily end-of-period values; labelled missing observations omitted, no fill.",
                  tuple(observations), date(2012, 1, 2))


def extract(client: HttpClient, as_of: date) -> list[Series]:
    response = client.get(URL, {"startPeriod": "2012-01-01", "format": "csvfile"})
    return [transform(csv_records(response, {"TIME_PERIOD", "OBS_VALUE", "FREQ", "REF_AREA", "UNIT_MEASURE", "UNIT_MULT", "OBS_STATUS"}))]

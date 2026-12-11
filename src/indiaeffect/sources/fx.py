"""FRED H.10 INR per USD daily observations."""
from datetime import date
from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, iso_date, number
from indiaeffect.sources.fred import fetch_records



def transform(rows: list[dict[str, str]]) -> Series:
    observations = []
    seen = set()
    for row in rows:
        period = iso_date(row.get("observation_date"))
        if period in seen:
            raise DataError("FRED USD/INR response contains duplicate dates")
        seen.add(period)
        if row.get("DEXINUS") in ("", "."):
            continue  # FRED's documented missing observations; do not impute.
        observations.append(Observation(period, number(row.get("DEXINUS"), "DEXINUS")))
    return Series("usd_inr", "USD/INR (Federal Reserve H.10)", "daily", "INR per USD", "FRED/Federal Reserve", "DEXINUS",
                  "New York noon buying rate, INR for one USD; published business observations only, no fill.",
                  tuple(observations), date(2012, 1, 3))


def extract(client: HttpClient, as_of: date) -> list[Series]:
    return [transform(fetch_records(client, "DEXINUS", "2012-01-01"))]

"""Official FRED/OECD monthly India ten-year government bond yield."""
from __future__ import annotations

from datetime import date
from indiaeffect.models import Observation, Series
from indiaeffect.sources.common import HttpClient, iso_date, number
from indiaeffect.sources.fred import fetch_records

SERIES_ID = "INDIRLTLT01STM"


def transform(rows: list[dict[str, str]]) -> Series:
    observations = []
    for row in rows:
        period = iso_date(row.get("observation_date"))
        # Missing monthly yields are errors, rather than silently dropping months.
        observations.append(Observation(period, number(row.get(SERIES_ID), SERIES_ID)))
    return Series("india_bond_10y", "India 10-year government bond yield (OECD)",
                  "monthly", "percent", "FRED/OECD", SERIES_ID,
                  "Published monthly ten-year benchmark government bond yield, percent, not seasonally adjusted. Not a month-end quote.",
                  tuple(observations), date(2012, 1, 1))


def extract(client: HttpClient, as_of: date) -> list[Series]:
    return [transform(fetch_records(client, SERIES_ID, "2012-01-01", require_api_key=True))]

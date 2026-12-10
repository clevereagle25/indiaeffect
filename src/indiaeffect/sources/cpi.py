"""Monthly headline inflation; preserve the two MoSPI bases as separate series."""
import calendar
from datetime import date
from typing import Any

from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, mospi_records, number

URL = "https://api.mospi.gov.in/api/cpi/getCPIData"
MONTHS = {name: index for index, name in enumerate(calendar.month_name) if name}


def transform(rows: list[dict[str, Any]], base: str, as_of: date, segment: str = "current") -> Series:
    observations = []
    for row in rows:
        if str(row.get("baseyear" if base == "2012" else "base_year")) != base:
            raise DataError("CPI response contains an unexpected base year")
        headline = row.get("group") == "General" and row.get("subgroup") == "General-Overall" if base == "2012" else row.get("division") == "CPI (General)"
        if row.get("state") != "All India" or row.get("sector") != "Combined" or not headline:
            raise DataError("CPI response contains an unexpected geographic/sector/headline selection")
        if base == "2012" and row.get("status") not in ("F", "P", "F*"):
            raise DataError("CPI response has an unknown release status")
        try:
            period = date(int(row["year"]), MONTHS[row["month"]], 1)
        except (KeyError, TypeError, ValueError):
            raise DataError("CPI observation has a missing or malformed date") from None
        if base == "2012" and period in (date(2020, 4, 1), date(2020, 5, 1)) and row.get("status") == "F*" and row.get("inflation") is None:
            continue  # Explicit source-marked unavailable inflation; not an inferred value.
        observations.append(Observation(period, number(row.get("inflation"), "inflation")))
    return Series(
        code=f"cpi_inflation_yoy_base_{base}_{segment}", name=f"CPI inflation YoY (base {base}, {segment})",
        frequency="monthly", unit="percent", source="MoSPI",
        source_series_code=f"CPI/All India/Combined/General/base={base}/segment={segment}/inflation",
        definition=f"Published headline CPI YoY inflation; base {base}, {segment}; P/F accepted; F* null inflation in Apr/May 2020 omitted. Latest snapshot only; no cross-base linking.",
        observations=tuple(observations),
        expected_start=(date(2012, 1, 1) if segment == "back" else date(2014, 1, 1)) if base == "2012" else date(2026, 1, 1),
        expected_end=(date(2013, 5, 1) if segment == "back" else date(2025, 12, 1)) if base == "2012" else None,
        known_missing_periods=(date(2020, 4, 1), date(2020, 5, 1)) if base == "2012" and segment == "current" else (),
        notes=("CPI published inflation unavailable June-December 2013 in the verified API; back/current segments are separate and not interpolated.",) if segment == "back" else (),
    )


def extract(client: HttpClient, as_of: date) -> list[Series]:
    back = mospi_records(client, URL, {
        "base_year": "2012", "level": "Group", "series": "Back", "year": "2012,2013",
        "state_code": 99, "sector_code": 3, "group_code": "0", "subgroup_code": "0.99", "limit": 100,
    })
    current = mospi_records(client, URL, {
        "base_year": "2012", "level": "Group", "series": "Current",
        "year": ",".join(str(y) for y in range(2014, min(as_of.year, 2025) + 1)),
        "state_code": 99, "sector_code": 3, "group_code": "0", "subgroup_code": "0.99", "limit": 100,
    })
    result = [transform(back, "2012", as_of, "back"), transform(current, "2012", as_of)]
    if as_of.year >= 2026:
        current = mospi_records(client, URL, {
            "base_year": "2024", "year": ",".join(str(y) for y in range(2026, as_of.year + 1)),
            "state_code": 1, "sector_code": 3, "division_code": "0", "limit": 100,
        })
        result.append(transform(current, "2024", as_of))
    return result

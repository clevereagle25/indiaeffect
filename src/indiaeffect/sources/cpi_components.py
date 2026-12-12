"""Verified published CPI component YoY inflation, without synthetic core weights."""
from __future__ import annotations

from datetime import date
from typing import Any
from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, mospi_records, number
from indiaeffect.sources.cpi import MONTHS, URL

# Codes and labels verified from live metadata AND actual data responses.
OLD_COMPONENTS = {"food": "Food and Beverages", "fuel": "Fuel and Light",
                  "housing": "Housing", "misc": "Miscellaneous"}
NEW_COMPONENTS = {"food": ("Food and beverages", None),
                  "fuel": ("Housing, water, electricity, gas and other fuels", "Electricity, gas and other fuels"),
                  "housing": ("Housing, water, electricity, gas and other fuels", None),
                  "misc": ("Personal care, social protection and miscellaneous goods and services", None)}
MISSING_2020 = (date(2020, 4, 1), date(2020, 5, 1))


def transform(rows: list[dict[str, Any]], base: str, segment: str) -> list[Series]:
    if base not in {"2012", "2024"} or segment not in {"back", "current"} or (base == "2024" and segment != "current"):
        raise DataError("Unsupported CPI component base/segment")
    grouped: dict[str, list[Observation]] = {key: [] for key in OLD_COMPONENTS}
    for row in rows:
        if str(row.get("baseyear" if base == "2012" else "base_year")) != base or row.get("state") != "All India" or row.get("sector") != "Combined":
            raise DataError("Unexpected CPI component geography/base/sector")
        if base == "2012":
            component = next((key for key, label in OLD_COMPONENTS.items() if row.get("group") == label and row.get("subgroup") == label + "-Overall"), None)
            if component is None or row.get("status") not in {"F", "F*", "P"}:
                raise DataError("Unexpected CPI group or release status")
        else:
            if row.get("series") != "Current":
                raise DataError("Unexpected CPI component segment")
            # The API returns child rows as well as aggregates. Select only the
            # verified aggregate level; never sum/average its children.
            if any(row.get(key) is not None for key in ("class", "sub_class", "item")):
                continue
            component = next((key for key, identity in NEW_COMPONENTS.items() if (row.get("division"), row.get("group")) == identity), None)
            if component is None:
                continue  # Other documented groups beneath the selected divisions.
        try:
            period = date(int(row["year"]), MONTHS[row["month"]], 1)
        except (KeyError, TypeError, ValueError):
            raise DataError("Malformed CPI component date") from None
        if base == "2012" and segment == "current" and period in MISSING_2020 and row.get("inflation") is None:
            continue  # Live-verified nulls include F as well as F* releases.
        grouped[component].append(Observation(period, number(row.get("inflation"), "inflation")))
    result = []
    for component, observations in grouped.items():
        label = OLD_COMPONENTS[component] if base == "2012" else (NEW_COMPONENTS[component][1] or NEW_COMPONENTS[component][0])
        start = date(2012, 1, 1) if segment == "back" else date(2014 if base == "2012" else 2026, 1, 1)
        end = (date(2013, 5, 1) if component == "housing" else date(2012, 12, 1)) if segment == "back" else (date(2025, 12, 1) if base == "2012" else None)
        result.append(Series(f"cpi_component_{component}_inflation_yoy_base_{base}_{segment}",
            f"{label} · CPI {base} · {segment.title()}", "monthly", "percent", "MoSPI",
            f"CPI/All India/Combined/{label}/base={base}/segment={segment}/inflation",
            "Published component YoY inflation only; classifications/base/segments are independent. No synthetic core or custom weights.",
            tuple(observations), start, end,
            MISSING_2020 if base == "2012" and segment == "current" else (),
            ("Component Back histories end in Dec 2012 (Housing May 2013); no bridging to Current Jan 2014. Base-2024 classifications differ from base 2012.",)))
    return result


def extract(client: HttpClient, as_of: date) -> list[Series]:
    result = []
    for segment, years in (("back", "2012,2013"), ("current", ",".join(str(year) for year in range(2014, min(as_of.year, 2025) + 1)))):
        rows = mospi_records(client, URL, dict(base_year="2012", level="Group", series=segment.title(), year=years,
            state_code=99, sector_code=3, group_code="1,4,5,6", subgroup_code="1.99,4.99,5.99,6.99", limit=100))
        result.extend(transform(rows, "2012", segment))
    if as_of.year >= 2026:
        params = dict(base_year="2024", level="Group", series="Current", year=",".join(str(year) for year in range(2026, as_of.year+1)), state_code=1, sector_code=3, limit=100)
        divisions = mospi_records(client, URL, {**params, "division_code": "1,4,12"})
        # Division 4 already includes the published fuel-group aggregate.
        result.extend(transform(divisions, "2024", "current"))
    return result

"""MoSPI published monthly General and sectoral IIP YoY growth by base."""
from __future__ import annotations

from datetime import date
from typing import Any
from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, mospi_records, number
from indiaeffect.sources.cpi import MONTHS

URL = "https://api.mospi.gov.in/api/iip/getIIPData"
CATEGORIES = {
    "2011-12": {"general": "General", "mining": "Mining", "manufacturing": "Manufacturing", "electricity": "Electricity"},
    "2022-23": {"general": "General", "mining": "Mining & Quarrying", "manufacturing": "Manufacturing", "electricity_gas": "Electricity & Gas Supply"},
}


def transform(rows: list[dict[str, Any]], base: str, as_of: date) -> list[Series]:
    if base not in CATEGORIES:
        raise DataError("Unsupported IIP base year")
    grouped: dict[str, list[Observation]] = {key: [] for key in CATEGORIES[base]}
    for row in rows:
        if row.get("base_year") != base:
            raise DataError("Unexpected IIP base year")
        if row.get("sub_category") != "":
            continue  # Official aggregate rows only; no aggregation of NIC children.
        if base == "2022-23" and row.get("category") == "Water Supply, Sewerage & Waste Management":
            continue  # Published additional sector outside the requested scope.
        category = next((key for key, label in CATEGORIES[base].items() if row.get("category") == label), None)
        if category is None or row.get("type") != ("General" if category == "general" else "Sectoral"):
            raise DataError("Unexpected IIP aggregate classification")
        try:
            period = date(int(row["year"]), MONTHS[row["month"]], 1)
        except (KeyError, ValueError, TypeError):
            raise DataError("Malformed IIP observation date") from None
        if base == "2011-12" and period == date(2021, 4, 1) and row.get("growth_rate") is None:
            continue  # Exact live-verified unavailable published growth; never derive/fill.
        grouped[category].append(Observation(period, number(row.get("growth_rate"), "growth_rate")))
    return [Series(f"iip_growth_yoy_{key}_base_{base.replace('-', '_')}",
        f"IIP {CATEGORIES[base][key]} YoY · base {base}", "monthly", "percent", "MoSPI",
        f"IIP/Monthly/{CATEGORIES[base][key]}/base={base}/growth_rate",
        "Published monthly YoY growth_rate (not index or cumulative growth). Independent base histories; no bridging or custom weights.",
        tuple(observations), date(2012 if base == "2011-12" else 2023, 4, 1),
        date(2026, 3, 1) if base == "2011-12" and as_of >= date(2026, 3, 1) else None,
        known_missing_periods=(date(2021, 4, 1),) if base == "2011-12" else (),
        notes=("Base 2011-12 starts Apr 2012 and ends Mar 2026. Base 2022-23 starts Apr 2023; Mining & Quarrying and Electricity & Gas Supply are separately labelled classifications.",))
        for key, observations in grouped.items()]


def extract(client: HttpClient, as_of: date) -> list[Series]:
    result = []
    for base, start in (("2011-12", 2012), ("2022-23", 2023)):
        rows = mospi_records(client, URL, dict(frequency="Monthly", base_year=base,
            year=",".join(str(year) for year in range(start, (min(as_of.year, 2026) if base == "2011-12" else as_of.year) + 1)),
            category_code="1,2,3,4,12,13,14", limit=200))
        result.extend(transform(rows, base, as_of))
    return result

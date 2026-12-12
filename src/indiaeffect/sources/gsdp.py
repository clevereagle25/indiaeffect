"""Verified official NAS state GSDP levels and conservative national comparison."""
from __future__ import annotations

from datetime import date
from typing import Any
from indiaeffect.models import DataError
from indiaeffect.sources.common import HttpClient, mospi_records, number
from indiaeffect.state_models import NationalLevel, StateGSDPBatch, StateLevel

URL = "https://api.mospi.gov.in/api/nas/getNASData"
# Native NAS state codes verified by individual documented state_code API calls.
# These are NOT inferred ISO/Census codes. Unknown mappings require verification.
STATES: dict[int, str] = {1: 'Andhra Pradesh', 2: 'Arunachal Pradesh', 4: 'Bihar', 5: 'Chhattisgarh', 6: 'Delhi', 7: 'Goa', 8: 'Gujarat', 10: 'Himachal Pradesh', 11: 'Jharkhand', 12: 'Karnataka', 13: 'Kerala', 14: 'Madhya Pradesh', 15: 'Maharashtra', 16: 'Manipur', 17: 'Meghalaya', 18: 'Mizoram', 20: 'Odisha', 21: 'Punjab', 22: 'Rajasthan', 23: 'Sikkim', 24: 'Tamil Nadu', 25: 'Telangana', 26: 'Tripura', 27: 'Uttar Pradesh', 28: 'Uttarakhand', 29: 'West Bengal', 30: 'Andaman & Nicobar Islands', 31: 'Chandigarh', 33: 'Jammu & Kashmir', 36: 'Puducherry'}


def fiscal_year_start(value: Any) -> int:
    if not isinstance(value, str):
        raise DataError("GSDP fiscal year is missing or malformed")
    try:
        first, last = value.split("-")
        year = int(first)
        if len(first) != 4 or len(last) != 2 or int(last) != (year+1) % 100:
            raise ValueError
        return year
    except (ValueError, TypeError):
        raise DataError("GSDP fiscal year is missing or malformed") from None


def _identity(row: dict[str, Any], indicator: str) -> int:
    if (row.get("base_year") != "2011-12" or row.get("series") != "Current"
            or row.get("indicator") != indicator or row.get("frequency") != "Annual"
            or row.get("unit") != "₹ Crore"):
        raise DataError("Unexpected GSDP/NAS base, segment, indicator, frequency or unit")
    if "constant_price" not in row:
        raise DataError("GSDP/NAS constant-price field is missing")
    return fiscal_year_start(row.get("year"))


def transform(levels: list[dict[str, Any]], national: list[dict[str, Any]]) -> StateGSDPBatch:
    by_name = {name: code for code, name in STATES.items()}
    states = []
    for row in levels:
        year = _identity(row, "Gross State Domestic Product")
        name = row.get("state")
        if name not in by_name:
            raise DataError("Unverified NAS state name/code; verify updated official state mapping")
        status = row.get("revision")
        if status is not None and not isinstance(status, str):
            raise DataError("Malformed GSDP estimate status")
        states.append(StateLevel(by_name[name], name, year,
            None if row.get("constant_price") is None else number(row.get("constant_price"), "constant_price"),
            estimate_status=status))
    benchmarks = []
    seen = set()
    for row in national:
        year = _identity(row, "Gross Domestic Product")
        # Multiple release stages have no release date in the record contract.
        # Never choose arbitrarily or substitute newer-base national GDP.
        if row.get("revision") != "Final Estimates":
            continue
        if year in seen:
            raise DataError("Ambiguous duplicate national Final Estimates")
        seen.add(year)
        benchmarks.append(NationalLevel(year, number(row.get("constant_price"), "constant_price"), "Final Estimates"))
    return StateGSDPBatch(tuple(states), tuple(benchmarks))


def extract(client: HttpClient, as_of: date) -> StateGSDPBatch:
    params = dict(base_year="2011-12", series="Current", frequency_code="Annually", limit=200)
    # Fetch complete published history; do not insert unavailable future years.
    levels = mospi_records(client, URL, {**params, "indicator_code": 23})
    national = mospi_records(client, URL, {**params, "indicator_code": 5})
    return transform(levels, national)

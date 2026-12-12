"""Pre-load gates for independently identified annual regional accounts."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from indiaeffect.models import DataError
from indiaeffect.sources.gsdp import STATES
from indiaeffect.state_models import StateGSDPBatch, StateLevel


def validate_gsdp(batch: StateGSDPBatch, as_of: date) -> tuple[str, ...]:
    if not batch.states:
        raise DataError("GSDP dataset contains no state observations")
    groups: dict[int, list[StateLevel]] = defaultdict(list)
    seen = set()
    latest_closed = as_of.year - (1 if as_of.month >= 4 else 2)
    for row in batch.states:
        if type(row.state_code) is not int or STATES.get(row.state_code) != row.state_name:
            raise DataError("GSDP state name/code identity mismatch")
        if (row.base_year, row.series_segment, row.unit) != ("2011-12", "Current", "₹ Crore"):
            raise DataError("Unverified GSDP base/segment/unit")
        if type(row.fiscal_year_start) is not int or not 2011 <= row.fiscal_year_start <= latest_closed:
            raise DataError("GSDP fiscal year is missing, future or outside verified coverage")
        key = (row.state_code, row.base_year, row.series_segment, row.unit, row.fiscal_year_start)
        if key in seen:
            raise DataError("Duplicate GSDP state/base/fiscal-year key")
        seen.add(key)
        if row.constant_price is not None and (not isinstance(row.constant_price, Decimal)
                or not row.constant_price.is_finite() or not 0 < row.constant_price <= Decimal("100000000")):
            raise DataError("GSDP constant-price level outside positive finite plausible bounds")
        if row.estimate_status is not None and (not isinstance(row.estimate_status, str) or not row.estimate_status.strip()):
            raise DataError("GSDP estimate status is malformed")
        groups[row.state_code].append(row)
    if set(groups) != set(STATES):
        raise DataError("GSDP response is missing one or more verified States/UTs")
    warnings = ["GSDP covers 30 verified States/UTs, not all Indian jurisdictions. Source estimate/provisional status is not supplied; geographic definitions can change.",
                "GSDP All-India shares use only unambiguous same-base/unit/fiscal-year national Final Estimates; other denominators are unavailable. State totals are never substituted for national GDP."]
    global_latest = max(row.fiscal_year_start for row in batch.states)
    missing = []
    for code, rows in groups.items():
        rows = sorted(rows, key=lambda row: row.fiscal_year_start)
        years = [row.fiscal_year_start for row in rows]
        if years != list(range(2011, global_latest+1)):
            raise DataError("GSDP history has missing fiscal-year keys or truncated state coverage")
        numeric = [row for row in rows if row.constant_price is not None]
        if not numeric:
            raise DataError("GSDP state has no published constant-price levels")
        for row in rows:
            if row.constant_price is None:
                # Explicit source nulls are permitted only at the latest fiscal
                # year. Preserve those placeholders, not zeros or carried values.
                if row.fiscal_year_start != global_latest:
                    raise DataError("Unexpected historical null GSDP level")
                missing.append(code)
        for previous, current in zip(numeric, numeric[1:]):
            growth = Decimal(100) * (current.constant_price / previous.constant_price - 1)
            if not Decimal("-50") <= growth <= Decimal("100"):
                raise DataError("GSDP implied real YoY growth outside plausible bounds")
    if missing:
        warnings.append(f"GSDP: {len(missing)} States/UTs have explicit unavailable constant-price levels in FY {global_latest}-{(global_latest+1)%100:02d}; excluded from eligible ranks, never filled.")
    if global_latest < latest_closed-1:
        warnings.append("GSDP annual history is stale: latest fiscal year is over one completed fiscal year behind")
    national_keys = set()
    for row in batch.national:
        key = (row.base_year, row.series_segment, row.unit, row.fiscal_year_start)
        if key in national_keys:
            raise DataError("Duplicate national GDP comparator key")
        national_keys.add(key)
        if (row.base_year, row.series_segment, row.unit, row.revision) != ("2011-12", "Current", "₹ Crore", "Final Estimates"):
            raise DataError("Incompatible national GDP comparison identity/release")
        if type(row.fiscal_year_start) is not int or not 2011 <= row.fiscal_year_start <= latest_closed:
            raise DataError("Invalid national GDP fiscal year")
        if not isinstance(row.constant_price, Decimal) or not row.constant_price.is_finite() or not 0 < row.constant_price <= Decimal("1000000000"):
            raise DataError("Invalid national GDP constant-price level")
    return tuple(warnings)

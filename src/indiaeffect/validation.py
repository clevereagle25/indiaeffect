"""Hard validation gates plus persisted gap/freshness warnings."""
from __future__ import annotations
from datetime import date, timedelta
from decimal import Decimal

from indiaeffect.models import DataError, Series

# Broad engineering sanity bounds, not statistical outlier estimates.
BOUNDS = {"cpi": (Decimal("-20"), Decimal("50")), "gdp": (Decimal("-50"), Decimal("60")),
          "repo": (Decimal("0"), Decimal("30")), "fx": (Decimal("1"), Decimal("200")),
          "bond": (Decimal("0"), Decimal("30")), "cpi_components": (Decimal("-50"), Decimal("100")),
          "iip": (Decimal("-100"), Decimal("500"))}
MAX_AGE_DAYS = {"cpi": 75, "gdp": 200, "repo": 75, "fx": 14, "bond": 100, "cpi_components": 75, "iip": 100}


def validate(dataset: str, series: list[Series], as_of: date) -> tuple[str, ...]:
    if not series:
        raise DataError("Dataset contains no series")
    if len({item.code for item in series}) != len(series):
        raise DataError("Dataset contains duplicate series codes")
    if len({(item.source, item.source_series_code) for item in series}) != len(series):
        raise DataError("Dataset contains duplicate source-series keys")
    warnings = []
    lower, upper = BOUNDS[dataset]
    for item in series:
        if not item.observations:
            raise DataError(f"{item.code}: no observations")
        if item.frequency not in ("daily", "monthly", "quarterly"):
            raise DataError(f"{item.code}: unsupported frequency")
        seen = set()
        for observation in item.observations:
            period, value = observation.period_start, observation.value
            if type(period) is not date:
                raise DataError(f"{item.code}: missing or invalid observation date")
            if period > as_of or period < item.expected_start:
                raise DataError(f"{item.code}: date is outside the requested coverage")
            if item.expected_end and period > item.expected_end:
                raise DataError(f"{item.code}: date exceeds the series coverage end")
            if period in seen:
                raise DataError(f"{item.code}: duplicate observation key at {period}")
            seen.add(period)
            if not isinstance(value, Decimal) or not value.is_finite():
                raise DataError(f"{item.code}: missing/nonfinite numeric value at {period}")
            if not lower <= value <= upper:
                raise DataError(f"{item.code}: value outside plausible bounds [{lower}, {upper}] at {period}")
            if item.frequency != "daily" and (period.day != 1 or (item.frequency == "quarterly" and period.month not in (1, 4, 7, 10))):
                raise DataError(f"{item.code}: date is not aligned to frequency")
        warnings.extend(item.notes)
        periods = sorted(seen)
        known_missing = set(item.known_missing_periods)
        omitted = sorted(p for p in known_missing if periods[0] <= p <= periods[-1] and p not in seen)
        if omitted:
            warnings.append(f"{item.code}: source-labelled unavailable {'IIP growth' if dataset == 'iip' else 'inflation'} omitted at " + ", ".join(map(str, omitted)))
        if periods[0] != item.expected_start:
            raise DataError(f"{item.code}: missing expected beginning of coverage {item.expected_start}")
        if item.expected_end and periods[-1] != item.expected_end:
            raise DataError(f"{item.code}: incomplete historical series end")
        gap_count = 0
        for previous, current in zip(periods, periods[1:]):
            if item.frequency == "daily":
                if (current - previous).days > 7:
                    gap_count += 1
            else:
                step = 1 if item.frequency == "monthly" else 3
                expected = date(previous.year + (previous.month + step - 1) // 12, (previous.month + step - 1) % 12 + 1, 1)
                while expected in known_missing and expected not in seen:
                    expected = date(expected.year + (expected.month + step - 1) // 12, (expected.month + step - 1) % 12 + 1, 1)
                if current != expected:
                    raise DataError(f"{item.code}: unexpected {item.frequency} gap after {previous}")
        if gap_count:
            warnings.append(f"{item.code}: {gap_count} daily gaps exceed 7 calendar days; holidays are not imputed")
        if not item.expected_end and as_of - periods[-1] > timedelta(days=MAX_AGE_DAYS[dataset]):
            warnings.append(f"{item.code}: stale, latest {periods[-1]}, age {(as_of-periods[-1]).days} days exceeds {MAX_AGE_DAYS[dataset]}")
    return tuple(dict.fromkeys(warnings))

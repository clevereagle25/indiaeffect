"""Real GDP YoY, computed independently for each MoSPI base and FRED series."""
from datetime import date
from decimal import Decimal
from typing import Any

from indiaeffect.models import DataError, Observation, Series
from indiaeffect.sources.common import HttpClient, csv_records, iso_date, mospi_records, number

MOSPI_URL = "https://api.mospi.gov.in/api/nas/getNASData"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_SERIES = "NGDPRNSAXDCINQ"


def fiscal_date(year: Any, quarter: Any) -> date:
    try:
        start, end = str(year).split("-")
        first = int(start)
        if len(start) != 4 or len(end) != 2 or int(end) != (first + 1) % 100:
            raise ValueError
        offsets = {"Q1": (0, 4), "Q2": (0, 7), "Q3": (0, 10), "Q4": (1, 1)}
        offset, month = offsets[quarter]
        return date(first + offset, month, 1)
    except (KeyError, TypeError, ValueError):
        raise DataError("GDP record has a malformed fiscal year or quarter") from None


def yoy(levels: list[Observation]) -> tuple[Observation, ...]:
    if len(levels) < 5:
        raise DataError("GDP has insufficient quarterly levels for YoY growth")
    by_date: dict[date, Decimal] = {}
    for observation in levels:
        period, value = observation.period_start, observation.value
        if period in by_date:
            raise DataError("GDP contains duplicate quarter keys; revision selection is ambiguous")
        if period.day != 1 or period.month not in (1, 4, 7, 10):
            raise DataError("GDP level date is not a calendar-quarter start")
        if not value.is_finite() or value <= 0:
            raise DataError("GDP constant-price levels must be finite and positive")
        by_date[period] = value
    periods = sorted(by_date)
    for previous, current in zip(periods, periods[1:]):
        expected = date(previous.year + (previous.month == 10), (previous.month + 2) % 12 + 1, 1)
        if current != expected:
            raise DataError("GDP input levels have a missing quarter")
    # Calendar matching avoids positional pct_change across missing quarters.
    result = []
    for period in periods[4:]:
        previous_year = date(period.year - 1, period.month, 1)
        if previous_year not in by_date:
            raise DataError("GDP YoY comparison quarter is missing")
        if period >= date(2012, 1, 1):
            result.append(Observation(period, Decimal(100) * (by_date[period] / by_date[previous_year] - 1)))
    return tuple(result)


def transform_mospi(rows: list[dict[str, Any]], base: str) -> Series:
    levels = []
    for row in rows:
        if row.get("base_year") != base or row.get("indicator") != "Gross Domestic Product" or row.get("frequency") != "Quarterly":
            raise DataError("GDP response contains unexpected base/indicator/frequency")
        if row.get("unit") != "₹ Crore":
            raise DataError("MoSPI GDP response has an unexpected unit")
        levels.append(Observation(fiscal_date(row.get("year"), row.get("quarter")), number(row.get("constant_price"), "constant_price")))
    observations = yoy(levels)
    start = date(2012, 4, 1) if base == "2011-12" else date(2023, 4, 1)
    return Series(f"gdp_growth_yoy_mospi_base_{base.replace('-', '_')}", f"Real GDP YoY (MoSPI base {base})",
                  "quarterly", "percent", "MoSPI", f"NAS/5/Quarterly/base={base}/constant_price/yoy",
                  f"100*(same-base constant_price[t]/constant_price[t-4]-1); fiscal quarters mapped to calendar dates; base {base}. Ambiguous duplicate releases rejected.",
                  observations, start)


def transform_fred(rows: list[dict[str, str]]) -> Series:
    levels = [Observation(iso_date(row.get("observation_date")), number(row.get(FRED_SERIES), FRED_SERIES)) for row in rows]
    return Series("gdp_growth_yoy_fred", "Real GDP YoY (FRED IMF reference series)", "quarterly", "percent", "FRED/IMF",
                  FRED_SERIES + "/yoy", "YoY derived solely from FRED NGDPRNSAXDCINQ real GDP levels, NSA. Independent reference/fallback; never spliced with MoSPI. Provider rebasing remains a source caveat.",
                  yoy(levels), date(2012, 1, 1))


def extract(client: HttpClient, as_of: date) -> list[Series]:
    result = []
    for base, first, last in (("2011-12", 2011, min(as_of.year, 2025)), ("2022-23", 2022, as_of.year)):
        if as_of.year < first + 1:
            continue
        rows = mospi_records(client, MOSPI_URL, {
            "indicator_code": 5, "base_year": base, "frequency_code": "Quarterly",
            "year": ",".join(f"{y}-{(y+1)%100:02d}" for y in range(first, last + 1)), "limit": 200,
        })
        result.append(transform_mospi(rows, base))
    response = client.get(FRED_URL, {"id": FRED_SERIES, "cosd": "2011-01-01"})
    result.append(transform_fred(csv_records(response, {"observation_date", FRED_SERIES})))
    return result

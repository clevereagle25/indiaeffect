"""Typed contracts shared by extraction, validation, and loading."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


class DataError(ValueError):
    """A safe, actionable data-quality error; never include response bodies/secrets."""


@dataclass(frozen=True)
class Observation:
    period_start: date
    value: Decimal


@dataclass(frozen=True)
class Series:
    code: str
    name: str
    frequency: str
    unit: str
    source: str
    source_series_code: str
    definition: str
    observations: tuple[Observation, ...]
    expected_start: date
    expected_end: date | None = None
    known_missing_periods: tuple[date, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunResult:
    dataset: str
    run_id: int
    status: str
    rows_processed: int
    rows_loaded: int
    warnings: tuple[str, ...] = ()
    error: str | None = None

"""Annual regional account contracts; never reinterpret annual data as monthly."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class StateLevel:
    state_code: int
    state_name: str
    fiscal_year_start: int
    constant_price: Decimal | None
    base_year: str = "2011-12"
    series_segment: str = "Current"
    unit: str = "₹ Crore"
    estimate_status: str | None = None


@dataclass(frozen=True)
class NationalLevel:
    fiscal_year_start: int
    constant_price: Decimal
    revision: str
    base_year: str = "2011-12"
    series_segment: str = "Current"
    unit: str = "₹ Crore"


@dataclass(frozen=True)
class StateGSDPBatch:
    states: tuple[StateLevel, ...]
    national: tuple[NationalLevel, ...] = ()

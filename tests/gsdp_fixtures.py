"""Synthetic full-coverage state batches, distinct from verified API samples."""
from __future__ import annotations

from decimal import Decimal
from indiaeffect.sources.gsdp import STATES
from indiaeffect.state_models import NationalLevel, StateGSDPBatch, StateLevel


def sample_batch() -> StateGSDPBatch:
    rows = tuple(StateLevel(code,name,year,None if code==36 and year==2013 else Decimal(value))
                 for code,name in STATES.items() for year,value in ((2011,'100'),(2012,'110'),(2013,'121')))
    return StateGSDPBatch(rows,(NationalLevel(2012,Decimal('10000'),'Final Estimates'),))

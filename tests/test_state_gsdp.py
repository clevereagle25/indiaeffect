"""Verified NAS field contracts and annual validation blocking."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
import pytest
from indiaeffect.models import DataError
from indiaeffect.pipeline import run_dataset
from indiaeffect.sources import gsdp
from indiaeffect.state_models import StateGSDPBatch
from indiaeffect.state_validation import validate_gsdp
from gsdp_fixtures import sample_batch

AS_OF=date(2026,12,12)
SAMPLES=json.loads((Path(__file__).parent/'fixtures/official_gsdp_samples.json').read_text())


def test_verified_levels_state_codes_and_conservative_comparator():
    batch=gsdp.transform(SAMPLES['levels'],SAMPLES['national'])
    assert {row.state_code for row in batch.states}=={1,13,24}
    assert any(row.constant_price is None and row.state_name=='Kerala' for row in batch.states)
    assert len(batch.national)==1 and batch.national[0].fiscal_year_start==2022
    assert batch.national[0].constant_price==Decimal('16164913')
    assert all(row.estimate_status is None for row in batch.states)
    assert {int(code):name for code,name in SAMPLES['states'].items()}==gsdp.STATES
    with pytest.raises(DataError,match='duplicate'):
        gsdp.transform(SAMPLES['levels'],SAMPLES['national']*2)


@pytest.mark.parametrize('field,value',[('base_year','2022-23'),('series','Back'),('frequency','Quarterly'),('unit','%'),('indicator','Net State Domestic Product'),('state','Unknown'),('year','2024-26'),('constant_price','NaN')])
def test_unverified_contract_is_rejected(field,value):
    with pytest.raises(DataError):gsdp.transform([{**SAMPLES['levels'][0],field:value}],[])


@pytest.mark.parametrize('value',[None,'2012','2012-14','2012/13','12-13',2012])
def test_invalid_fiscal_year(value):
    with pytest.raises(DataError):gsdp.fiscal_year_start(value)


def test_valid_batch_keeps_explicit_latest_null_and_notes():
    batch=sample_batch()
    warnings=validate_gsdp(batch,AS_OF)
    assert any('1 States/UTs' in note for note in warnings)
    assert any('stale' in note for note in warnings)
    assert any('not all Indian jurisdictions' in note for note in warnings)


@pytest.mark.parametrize('problem',['duplicate','null_year','future','bounds','nonfinite','zero','historical_null','state_code','state_name','base','unit','segment','gap','missing_state','growth'])
def test_validation_blocks_loading_and_logs_failure(problem):
    batch=sample_batch();first=batch.states[0]
    bad={'null_year':replace(first,fiscal_year_start=None),'future':replace(first,fiscal_year_start=2099),
         'bounds':replace(first,constant_price=Decimal('100000001')),'nonfinite':replace(first,constant_price=Decimal('NaN')),
         'zero':replace(first,constant_price=Decimal('0')),'historical_null':replace(first,constant_price=None),
         'state_code':replace(first,state_code=999),'state_name':replace(first,state_name='Wrong'),
         'base':replace(first,base_year='2022-23'),'unit':replace(first,unit='rupees'),
         'segment':replace(first,series_segment='Back'),'growth':replace(first,constant_price=Decimal('1'))}
    rows=batch.states+(first,) if problem=='duplicate' else tuple(row for row in batch.states if not (row.state_code==first.state_code and row.fiscal_year_start==2012)) if problem=='gap' else tuple(row for row in batch.states if row.state_code!=first.state_code) if problem=='missing_state' else (bad[problem],*batch.states[1:])
    store=MagicMock();store.start_run.return_value=1
    result=run_dataset('gsdp',store,MagicMock(),AS_OF,lambda *_:replace(batch,states=rows))
    assert result.status=='failed' and result.rows_loaded==0
    store.load.assert_not_called();store.load_gsdp.assert_not_called();store.fail_run.assert_called_once()
    assert store.fail_run.call_args.args[1]


def test_success_dispatches_to_annual_loader_and_preserves_warnings():
    store=MagicMock();store.start_run.return_value=1;store.load_gsdp.return_value=(91,91)
    result=run_dataset('gsdp',store,MagicMock(),AS_OF,lambda *_:sample_batch())
    assert result.status=='success' and result.rows_processed==91
    store.load_gsdp.assert_called_once();store.load.assert_not_called()
    assert store.load_gsdp.call_args.args[2]==result.warnings


def test_national_identity_and_duplicate_validation():
    batch=sample_batch();first=batch.national[0]
    for national in ((first,first),(replace(first,revision='Provisional Estimates'),),(replace(first,base_year='2022-23'),),(replace(first,constant_price=Decimal('0')),)):
        with pytest.raises(DataError):validate_gsdp(replace(batch,national=national),AS_OF)
    with pytest.raises(DataError):validate_gsdp(StateGSDPBatch(()),AS_OF)

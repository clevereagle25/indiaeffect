"""Contracts verified from official API sample records (no network in unit tests)."""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
import pytest
from indiaeffect.models import DataError, Observation
from indiaeffect.pipeline import EXTRACTORS, run_dataset
from indiaeffect.sources import bond, cpi_components, iip
from indiaeffect.validation import validate

AS_OF = date(2026,12,12)
SAMPLES = json.loads((Path(__file__).parent/'fixtures/official_macro_samples.json').read_text())


def test_bond_requires_json_key_and_preserves_monthly_percent(monkeypatch):
    monkeypatch.delenv('FRED_API_KEY',raising=False)
    with pytest.raises(DataError,match='FRED_API_KEY'):
        bond.extract(MagicMock(),AS_OF)
    item=bond.transform([{'observation_date':'2012-01-01',bond.SERIES_ID:'8.235'}])
    assert item.observations==(Observation(date(2012,1,1),Decimal('8.235')),)
    assert item.frequency=='monthly' and item.source_series_code=='INDIRLTLT01STM'
    for value in ('.',None,'NaN'):
        with pytest.raises(DataError):bond.transform([{'observation_date':'2012-01-01',bond.SERIES_ID:value}])


def test_components_preserve_official_levels_and_distinct_identity():
    old=cpi_components.transform(SAMPLES['cpi2012_Current'],'2012','current')
    new=cpi_components.transform(SAMPLES['cpi_sub_2024'],'2024','current')
    back=cpi_components.transform(SAMPLES['cpi2012_Back'],'2012','back')
    assert len(old)==len(new)==len(back)==4
    assert len({item.code for item in old+new+back})==12
    assert all(len(item.observations)==1 for item in old+new+back)
    fuel=next(item for item in new if '_fuel_' in item.code)
    assert fuel.observations[0].value==Decimal('3.71')
    assert 'Electricity, gas and other fuels' in fuel.name
    assert all('core' not in item.code for item in old+new+back)
    assert back[0].expected_end==date(2012,12,1)
    assert back[2].expected_end==date(2013,5,1)


def test_components_only_known_null_dates_are_omitted():
    row={**SAMPLES['cpi2012_Current'][0],'year':2020,'month':'April','inflation':None}
    assert not any(item.observations for item in cpi_components.transform([row],'2012','current'))
    with pytest.raises(DataError):cpi_components.transform([{**row,'month':'June'}],'2012','current')
    with pytest.raises(DataError):cpi_components.transform([{**row,'baseyear':'2024'}],'2012','current')


@pytest.mark.parametrize('base',['2011-12','2022-23'])
def test_iip_published_growth_not_index_and_aggregate_only(base):
    rows=SAMPLES['iip_'+base]
    items=iip.transform(rows,base,AS_OF)
    assert len(items)==4
    assert all(len(item.observations)==1 for item in items)
    general=next(item for item in items if '_general_' in item.code)
    row=next(row for row in rows if row['category']=='General')
    assert general.observations[0].value==Decimal(row['growth_rate'])
    assert general.observations[0].value!=Decimal(row['index'])
    with pytest.raises(DataError):iip.transform([{**rows[0],'base_year':'bad'}],base,AS_OF)
    with pytest.raises(DataError):iip.transform([{**rows[0],'growth_rate':None}],base,AS_OF)


@pytest.mark.parametrize('dataset',['bond','cpi_components','iip'])
@pytest.mark.parametrize('problem',['bounds','duplicate','gap','null_date','null_value'])
def test_new_dataset_validation_blocks_load_and_logs_reason(dataset,problem):
    assert dataset in EXTRACTORS
    item=bond.transform([{'observation_date':'2012-01-01',bond.SERIES_ID:'8.235'}])
    obs=item.observations[0]
    rows={'bounds':(replace(obs,value=Decimal('999')),),'duplicate':(obs,obs),'gap':(obs,replace(obs,period_start=date(2012,3,1))),
          'null_date':(replace(obs,period_start=None),),'null_value':(replace(obs,value=None),)}[problem]
    store=MagicMock();store.start_run.return_value=1
    result=run_dataset(dataset,store,MagicMock(),AS_OF,lambda *_:[replace(item,observations=rows)])
    assert result.status=='failed' and result.rows_loaded==0
    store.load.assert_not_called();store.fail_run.assert_called_once()
    assert store.fail_run.call_args.args[1]


def test_duplicate_components_and_missing_aggregate_fail_validation():
    items=cpi_components.transform(SAMPLES['cpi2012_Current']*2,'2012','current')
    first=replace(items[0],expected_start=date(2025,12,1))
    with pytest.raises(DataError,match='duplicate'):validate('cpi_components',[first],AS_OF)
    empty=cpi_components.transform([],'2024','current')
    with pytest.raises(DataError,match='no observations'):validate('cpi_components',empty,AS_OF)


def test_iip_only_live_verified_null_april_2021_is_omitted():
    row={**SAMPLES['iip_2011-12'][0],'year':2021,'month':'April','growth_rate':None}
    items=iip.transform([row],'2011-12',AS_OF)
    assert not any(item.observations for item in items)
    assert all(item.known_missing_periods==(date(2021,4,1),) for item in items)
    with pytest.raises(DataError):iip.transform([{**row,'month':'May'}],'2011-12',AS_OF)
    general=next(item for item in items if '_general_' in item.code)
    general=replace(general,expected_start=date(2021,3,1),expected_end=None,observations=(Observation(date(2021,3,1),Decimal('1')),Observation(date(2021,5,1),Decimal('2'))))
    assert any('unavailable IIP growth' in warning for warning in validate('iip',[general],AS_OF))

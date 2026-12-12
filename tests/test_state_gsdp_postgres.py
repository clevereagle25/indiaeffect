"""Transactional GSDP storage, math, nulls, ranks and fiscal/base isolation."""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock
import os
import pytest
from sqlalchemy import text
from indiaeffect.config import Settings
from indiaeffect.db import build_engine
from indiaeffect.pipeline import run_dataset
from indiaeffect.schema import DEFAULT_SCHEMA_PATH, execute_schema
from gsdp_fixtures import sample_batch
from test_pipeline_postgres import pipeline_engine, store, observation_count, run_row

__all__=['pipeline_engine','store']  # Reuse the isolated, audited database fixtures.
pytestmark=pytest.mark.postgres
AS_OF=date(2026,12,12)
COLUMNS='gsdp_series_id state_code state_name base_year series_segment unit source source_indicator_code fiscal_year_start fiscal_year fiscal_year_date gsdp_constant_price previous_year_constant_price gsdp_yoy_growth_pct level_rank growth_rank states_with_level states_with_growth states_in_dataset all_india_gdp_constant_price share_of_all_india_gdp_pct all_india_revision all_india_source source_status estimate_status last_updated_at'.split()


def load(store,batch=None):
    return run_dataset('gsdp',store,MagicMock(),AS_OF,lambda *_:batch or sample_batch())


def test_annual_upserts_idempotent_revisions_and_run_logging(store):
    batch=sample_batch();first=load(store,batch)
    with store.engine.connect() as c:
        before=c.exec_driver_sql('SELECT * FROM gsdp_observations ORDER BY 1,2').all()
    second=load(store,batch)
    assert first.status==second.status=='success'
    assert first.rows_loaded==91 and second.rows_loaded==0 and second.rows_processed==91
    with store.engine.connect() as c:
        assert c.exec_driver_sql('SELECT * FROM gsdp_observations ORDER BY 1,2').all()==before
    changed=replace(batch,states=(replace(batch.states[0],constant_price=Decimal('101')),*batch.states[1:]))
    assert load(store,changed).rows_loaded==1
    row=run_row(store,second.run_id)
    assert row['dataset']=='gsdp' and row['duration_seconds']>=0 and row['warnings']
    assert observation_count(store)==0  # Never put annual state data into monthly tables.


def test_view_exact_columns_math_ranks_nulls_and_shares(store):
    load(store)
    with store.engine.connect() as c:
        result=c.exec_driver_sql('SELECT * FROM vw_state_gsdp_analytics')
        assert list(result.keys())==COLUMNS
        rows=result.mappings().all();assert len(rows)==90
        row=next(row for row in rows if row['state_code']==1 and row['fiscal_year_start']==2012)
        assert row['fiscal_year']=='2012-13' and row['fiscal_year_date']==date(2012,4,1)
        assert row['gsdp_constant_price']==110 and row['previous_year_constant_price']==100
        assert row['gsdp_yoy_growth_pct']==10 and row['growth_rank']==row['level_rank']==1
        assert row['share_of_all_india_gdp_pct']==Decimal('1.1')
        missing=next(row for row in rows if row['state_code']==36 and row['fiscal_year_start']==2013)
        assert missing['gsdp_constant_price'] is None and missing['level_rank'] is None and missing['growth_rank'] is None
        assert missing['states_with_growth']==29 and missing['states_in_dataset']==30
        assert all(row['gsdp_yoy_growth_pct'] is None for row in rows if row['fiscal_year_start']==2011)
        assert all(row['share_of_all_india_gdp_pct'] is None for row in rows if row['fiscal_year_start']!=2012)


def test_windows_never_bridge_missing_year_or_other_base(store):
    load(store)
    with store.engine.begin() as c:
        id=c.execute(text("SELECT gsdp_series_id FROM gsdp_series WHERE state_code=1")).scalar_one()
        c.execute(text('DELETE FROM gsdp_observations WHERE gsdp_series_id=:id AND fiscal_year_start=2012'),{'id':id})
        other=c.execute(text("INSERT INTO gsdp_series (state_code,base_year,series_segment,unit) VALUES (1,'2022-23','Current','₹ Crore') RETURNING gsdp_series_id")).scalar_one()
        c.execute(text("INSERT INTO gsdp_observations (gsdp_series_id,fiscal_year_start,constant_price,source_status) VALUES (:id,2012,1000,'published')"),{'id':other})
        row=c.execute(text("SELECT * FROM vw_state_gsdp_analytics WHERE state_code=1 AND base_year='2011-12' AND fiscal_year_start=2013")).mappings().one()
        assert row['previous_year_constant_price'] is None and row['gsdp_yoy_growth_pct'] is None
        row=c.execute(text("SELECT * FROM vw_state_gsdp_analytics WHERE base_year='2022-23'")).mappings().one()
        assert row['gsdp_yoy_growth_pct'] is None and row['share_of_all_india_gdp_pct'] is None
        assert row['states_in_dataset']==1


def test_view_replace_is_safe_and_preserves_rows(store):
    load(store)
    with store.engine.begin() as c:
        before=c.exec_driver_sql('SELECT * FROM vw_state_gsdp_analytics ORDER BY 1,9').all()
        for _ in range(2):execute_schema(c,(DEFAULT_SCHEMA_PATH.parent/'05_state_gsdp.sql').read_text())
        assert c.exec_driver_sql('SELECT * FROM vw_state_gsdp_analytics ORDER BY 1,9').all()==before


@pytest.mark.parametrize('problem',['duplicate','bounds','historical_null'])
def test_invalid_annual_batch_is_logged_without_partial_loading(store,problem):
    batch=sample_batch();first=batch.states[0]
    rows=batch.states+(first,) if problem=='duplicate' else (replace(first,constant_price=None if problem=='historical_null' else Decimal('-1')),*batch.states[1:])
    result=load(store,replace(batch,states=rows));row=run_row(store,result.run_id)
    assert result.status==row['status']=='failed' and row['duration_seconds']>=0
    assert row['rows_loaded']==0 and row['error_message']
    with store.engine.connect() as c:assert c.exec_driver_sql('SELECT count(*) FROM gsdp_observations').scalar_one()==0


def test_loader_identity_error_rolls_back_all_state_writes(store):
    batch=sample_batch();load(store,batch)
    with store.engine.begin() as c:c.exec_driver_sql("UPDATE gsdp_states SET state_name='Synthetic conflict' WHERE state_code=1")
    changed=replace(batch,states=(replace(batch.states[0],constant_price=Decimal('101')),*batch.states[1:]))
    result=load(store,changed)
    assert result.status=='failed'
    with store.engine.connect() as c:
        assert c.exec_driver_sql('SELECT min(constant_price) FROM gsdp_observations').scalar_one()==100
    assert 'identity' in run_row(store,result.run_id)['error_message']


def test_missing_previously_accepted_national_snapshot_rolls_back(store):
    load(store)
    result=load(store,replace(sample_batch(),national=()))
    assert result.status=='failed' and 'missing' in result.error


def test_state_view_nonempty_on_live_database():
    url=os.getenv('ANALYTICS_LIVE_DATABASE_URL')
    if not url:pytest.skip('ANALYTICS_LIVE_DATABASE_URL not configured')
    engine=build_engine(Settings(url))
    try:
        with engine.connect() as c:
            result=c.exec_driver_sql('SELECT * FROM vw_state_gsdp_analytics')
            assert list(result.keys())==COLUMNS and result.first() is not None
    finally:engine.dispose()

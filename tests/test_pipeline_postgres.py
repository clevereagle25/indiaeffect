"""Committed run logging and atomic dataset loading against real PostgreSQL."""
from __future__ import annotations
import os
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, event, text

from indiaeffect.loader import PostgresStore
from indiaeffect.models import Observation, Series
from indiaeffect.pipeline import run_dataset
from indiaeffect.schema import DEFAULT_SCHEMA_PATH, execute_schema, schema_paths

pytestmark = pytest.mark.postgres
AS_OF = date(2026, 12, 11)


@pytest.fixture(scope="module")
def pipeline_engine():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    admin = create_engine(url, connect_args={"connect_timeout": 5})
    schema_name = "pipeline_test_" + uuid4().hex
    name = admin.dialect.identifier_preparer.quote(schema_name)
    def public_snapshot():
        result = {}
        with admin.connect() as connection:
            for table in ("indicators", "indicator_observations", "pipeline_runs", "gsdp_states", "gsdp_series", "gsdp_observations", "gsdp_national_comparators"):
                exists = connection.execute(text("SELECT to_regclass(:table)"), {"table": "public." + table}).scalar_one()
                result[table] = connection.exec_driver_sql(f"SELECT * FROM public.{table} ORDER BY 1,2").all() if exists else None
        return result
    baseline = public_snapshot()
    with admin.begin() as connection:
        connection.exec_driver_sql(f"CREATE SCHEMA {name}")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    @event.listens_for(engine, "begin")
    def set_search_path(connection):
        # Transaction-local settings are essential with Neon/PgBouncer pooling.
        connection.exec_driver_sql(f"SET LOCAL search_path TO {name}")
    try:
        with engine.begin() as connection:
            for path in schema_paths(DEFAULT_SCHEMA_PATH):
                execute_schema(connection, path.read_text())
        yield engine, schema_name
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.exec_driver_sql(f"DROP SCHEMA {name} CASCADE")
        try:
            assert public_snapshot() == baseline, "Integration tests modified application tables"
        finally:
            admin.dispose()


@pytest.fixture
def store(pipeline_engine):
    engine, schema_name = pipeline_engine
    with engine.begin() as connection:
        current_schema = connection.execute(text("SELECT current_schema()")).scalar_one()
        assert current_schema == schema_name, "Refusing to clear a non-test schema"
        quoted = engine.dialect.identifier_preparer.quote(schema_name)
        connection.exec_driver_sql(f"TRUNCATE {quoted}.gsdp_observations, {quoted}.gsdp_series, {quoted}.gsdp_states, {quoted}.gsdp_national_comparators, {quoted}.indicator_observations, {quoted}.indicators, {quoted}.pipeline_runs RESTART IDENTITY")
    return PostgresStore(engine)


def sample():
    return Series("synthetic", "Synthetic CPI", "monthly", "percent", "test", "synthetic", "Synthetic only",
                  (Observation(date(2012, 1, 1), Decimal("5")),), date(2012, 1, 1))


def run_row(store, run_id):
    with store.engine.connect() as connection:
        return dict(connection.execute(text("SELECT * FROM pipeline_runs WHERE run_id=:id"), {"id": run_id}).mappings().one())


def observation_count(store):
    with store.engine.connect() as connection:
        return connection.execute(text("SELECT count(*) FROM indicator_observations")).scalar_one()


@pytest.mark.parametrize("problem", ["bounds", "null_date", "null_value", "duplicate", "gap"])
def test_validation_failure_is_durable_and_load_is_blocked(store, problem):
    item = sample(); first = item.observations[0]
    rows = {"bounds": (replace(first, value=Decimal("999")),),
            "null_date": (replace(first, period_start=None),),
            "null_value": (replace(first, value=None),), "duplicate": (first, first),
            "gap": (first, replace(first, period_start=date(2012, 3, 1)))}[problem]
    result = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [replace(item, observations=rows)])
    row = run_row(store, result.run_id)
    assert result.status == row["status"] == "failed"
    assert row["error_message"] and row["rows_loaded"] == 0
    assert row["finished_at"] and row["duration_seconds"] >= 0
    assert observation_count(store) == 0
    with store.engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM indicators")).scalar_one() == 0


def test_changed_values_update_but_unchanged_rerun_is_noop(store):
    item = sample()
    first = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [item])
    with store.engine.connect() as connection:
        timestamp = connection.execute(text("SELECT last_updated_at FROM indicator_observations")).scalar_one()
    second = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [item])
    assert first.rows_loaded == 1 and second.rows_loaded == 0 and second.rows_processed == 1
    assert observation_count(store) == 1
    with store.engine.connect() as connection:
        assert connection.execute(text("SELECT last_updated_at FROM indicator_observations")).scalar_one() == timestamp
    changed = replace(item, observations=(replace(item.observations[0], value=Decimal("6")),))
    third = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [changed])
    assert third.rows_loaded == 1 and observation_count(store) == 1
    row = run_row(store, second.run_id)
    assert row["status"] == "success" and row["warnings"] and row["duration_seconds"] >= 0


def test_dataset_transaction_rolls_back_even_after_first_series_was_written(store, monkeypatch):
    first = sample()
    run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [first])
    changed = replace(first, observations=(replace(first.observations[0], value=Decimal("6")),))
    second = replace(first, code="other", source_series_code="other")
    original = store._load_series
    def fail_second(connection, item):
        if item.code == "other":
            raise RuntimeError("private-password")
        return original(connection, item)
    monkeypatch.setattr(store, "_load_series", fail_second)
    result = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [changed, second])
    assert result.status == "failed"
    row = run_row(store, result.run_id)
    assert row["rows_loaded"] == 0 and "private-password" not in row["error_message"]
    with store.engine.connect() as connection:
        assert connection.execute(text("SELECT value FROM indicator_observations")).scalar_one() == Decimal("5")
        assert connection.execute(text("SELECT count(*) FROM indicators")).scalar_one() == 1


def test_additive_logging_migration_can_run_twice(store):
    sql = (DEFAULT_SCHEMA_PATH.parent / "02_pipeline_logging.sql").read_text()
    with store.engine.begin() as connection:
        execute_schema(connection, sql)
        execute_schema(connection, sql)
    result = run_dataset("cpi", store, MagicMock(), AS_OF, lambda *_: [sample()])
    assert run_row(store, result.run_id)["duration_seconds"] >= 0


@pytest.mark.parametrize('dataset',['bond','cpi_components','iip'])
def test_new_dataset_failure_is_durable_without_partial_load(store,dataset):
    item=sample()
    bad=replace(item,observations=(replace(item.observations[0],value=Decimal('999')),))
    result=run_dataset(dataset,store,MagicMock(),AS_OF,lambda *_:[bad])
    row=run_row(store,result.run_id)
    assert row['dataset']==dataset and row['status']=='failed'
    assert 'bounds' in row['error_message'] and row['duration_seconds']>=0
    assert observation_count(store)==0

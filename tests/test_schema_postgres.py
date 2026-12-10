"""Real PostgreSQL tests, isolated in a temporary schema; never use public data.

Set TEST_DATABASE_URL explicitly to opt in. CI supplies a disposable PostgreSQL
service. A configured-but-unreachable test database fails rather than skips.
"""
import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from psycopg import Error as PsycopgError

from indiaeffect.schema import DEFAULT_SCHEMA_PATH, execute_schema

pytestmark = pytest.mark.postgres


@pytest.fixture
def connection():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            transaction = conn.begin()
            try:
                name = engine.dialect.identifier_preparer.quote("test_" + uuid4().hex)
                conn.exec_driver_sql(f"CREATE SCHEMA {name}")
                conn.exec_driver_sql(f"SET LOCAL search_path TO {name}")
                execute_schema(conn, DEFAULT_SCHEMA_PATH.read_text())
                yield conn
            finally:
                transaction.rollback()  # DDL and all test data disappear together.
    finally:
        engine.dispose()


def add_indicator(connection, frequency="monthly"):
    return connection.execute(text("""
        INSERT INTO indicators
            (code, name, frequency, unit, source, source_series_code, definition)
        VALUES (:code, :name, :frequency, :unit, :source, :series, :definition)
        RETURNING indicator_id
    """), {"code": "test_" + uuid4().hex, "name": "Test series",
            "frequency": frequency, "unit": "percent", "source": "test",
            "series": uuid4().hex, "definition": "Synthetic test data"}).scalar_one()


def test_bootstrap_can_run_twice(connection):
    indicator_id = add_indicator(connection)
    execute_schema(connection, DEFAULT_SCHEMA_PATH.read_text())
    assert connection.execute(text("SELECT count(*) FROM indicators WHERE indicator_id=:id"),
                              {"id": indicator_id}).scalar_one() == 1


def test_upsert_replaces_current_value_and_updates_timestamp(connection):
    indicator_id = add_indicator(connection)
    statement = text("""
        INSERT INTO indicator_observations (indicator_id, period_start, value)
        VALUES (:id, :period, :value)
        ON CONFLICT (indicator_id, period_start) DO UPDATE SET value=EXCLUDED.value
        RETURNING last_updated_at
    """)
    params = {"id": indicator_id, "period": date(2012, 1, 1), "value": Decimal("7.5")}
    first = connection.execute(statement, params).scalar_one()
    params["value"] = Decimal("7.6")
    second = connection.execute(statement, params).scalar_one()
    rows = connection.execute(text("SELECT value FROM indicator_observations")).scalars().all()
    assert rows == [Decimal("7.6")]
    assert second > first


@pytest.mark.parametrize("frequency,period", [
    ("daily", date(2012, 1, 3)), ("monthly", date(2012, 2, 1)),
    ("quarterly", date(2012, 4, 1)),
])
def test_supported_periods(connection, frequency, period):
    indicator_id = add_indicator(connection, frequency)
    connection.execute(text("INSERT INTO indicator_observations VALUES (:id, :period, :value, DEFAULT)"),
                       {"id": indicator_id, "period": period, "value": Decimal("0")})


@pytest.mark.parametrize("frequency,period", [
    ("monthly", date(2012, 1, 2)), ("quarterly", date(2012, 2, 1)),
])
def test_invalid_period_alignment_rejected(connection, frequency, period):
    indicator_id = add_indicator(connection, frequency)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("INSERT INTO indicator_observations (indicator_id,period_start,value) VALUES (:id,:period,1)"),
                           {"id": indicator_id, "period": period})


def test_foreign_key_rejects_unknown_indicator(connection):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("INSERT INTO indicator_observations (indicator_id,period_start,value) VALUES (:id,:period,1)"),
                           {"id": -1, "period": date(2012, 1, 1)})


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_values_rejected(connection, value):
    indicator_id = add_indicator(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("INSERT INTO indicator_observations (indicator_id,period_start,value) VALUES (:id,:period,:value)"),
                           {"id": indicator_id, "period": date(2012, 1, 1), "value": Decimal(value)})


def test_frequency_cannot_be_reinterpreted(connection):
    indicator_id = add_indicator(connection)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("UPDATE indicators SET frequency=:frequency WHERE indicator_id=:id"),
                           {"frequency": "daily", "id": indicator_id})


def test_run_lifecycle(connection):
    run_id = connection.execute(text("INSERT INTO pipeline_runs (dataset) VALUES (:dataset) RETURNING run_id"),
                                {"dataset": "test"}).scalar_one()
    connection.execute(text("UPDATE pipeline_runs SET status='success', finished_at=clock_timestamp(), rows_loaded=:rows WHERE run_id=:id"),
                       {"rows": 12, "id": run_id})
    assert connection.execute(text("SELECT rows_loaded FROM pipeline_runs WHERE run_id=:id"),
                              {"id": run_id}).scalar_one() == 12


@pytest.mark.parametrize("status,rows,error", [
    ("success", 0, None), ("failed", 0, None), ("running", -1, None),
])
def test_invalid_run_states_rejected(connection, status, rows, error):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(text("INSERT INTO pipeline_runs (dataset,status,rows_loaded,error_message) VALUES (:dataset,:status,:rows,:error)"),
                           {"dataset": "test", "status": status, "rows": rows, "error": error})


def test_bad_ddl_rolls_back_to_savepoint(connection):
    with pytest.raises(PsycopgError), connection.begin_nested():
        execute_schema(connection, "CREATE TABLE rollback_probe (id integer); SELECT missing_column;")
    assert connection.execute(text("SELECT to_regclass(:name)"),
                              {"name": "rollback_probe"}).scalar_one() is None

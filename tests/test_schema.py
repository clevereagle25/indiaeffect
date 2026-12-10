"""Schema runner contracts; PostgreSQL semantics are tested separately."""
from unittest.mock import MagicMock

import pytest
from psycopg import OperationalError

from indiaeffect import schema
from indiaeffect.config import Settings


def test_execute_schema_keeps_function_body_intact():
    connection = MagicMock()
    connection.dialect.name = "postgresql"
    connection.dialect.driver = "psycopg"
    sql = "CREATE FUNCTION example() RETURNS void AS $$ BEGIN RETURN; END; $$ LANGUAGE plpgsql;"
    schema.execute_schema(connection, sql)
    cursor = connection.connection.driver_connection.cursor.return_value.__enter__.return_value
    cursor.execute.assert_called_once_with(sql, prepare=False)


@pytest.mark.parametrize("driver", ["sqlite", "psycopg2"])
def test_rejects_unsupported_backend(driver):
    connection = MagicMock()
    connection.dialect.name = "sqlite" if driver == "sqlite" else "postgresql"
    connection.dialect.driver = driver
    with pytest.raises(ValueError, match="PostgreSQL"):
        schema.execute_schema(connection, "SELECT 1")


def test_empty_sql_is_rejected():
    connection = MagicMock()
    connection.dialect.name = "postgresql"
    connection.dialect.driver = "psycopg"
    with pytest.raises(ValueError, match="empty"):
        schema.execute_schema(connection, "  ")


def test_cli_failure_is_sanitized_and_engine_disposed(monkeypatch, caplog):
    engine = MagicMock()
    monkeypatch.setattr(schema, "load_settings", lambda _: Settings("postgresql+psycopg://"))
    monkeypatch.setattr(schema, "build_engine", lambda _: engine)
    def fail(*args):
        raise OperationalError("password=private-secret host=private-host")
    monkeypatch.setattr(schema, "apply_schema", fail)
    assert schema.main([]) == 1
    engine.dispose.assert_called_once()
    assert "OperationalError" in caplog.text
    assert "private-secret" not in caplog.text
    assert "private-host" not in caplog.text


def test_missing_env_returns_failure(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert schema.main(["--env-file", str(tmp_path / "missing.env")]) == 1


def test_cli_success(monkeypatch):
    engine = MagicMock()
    apply = MagicMock()
    monkeypatch.setattr(schema, "load_settings", lambda _: Settings("postgresql+psycopg://"))
    monkeypatch.setattr(schema, "build_engine", lambda _: engine)
    monkeypatch.setattr(schema, "apply_schema", apply)
    assert schema.main([]) == 0
    apply.assert_called_once_with(engine, schema.DEFAULT_SCHEMA_PATH)
    engine.dispose.assert_called_once()


def test_missing_schema_file_does_not_open_transaction(tmp_path):
    engine = MagicMock()
    with pytest.raises(FileNotFoundError):
        schema.apply_schema(engine, tmp_path / "missing.sql")
    engine.begin.assert_not_called()

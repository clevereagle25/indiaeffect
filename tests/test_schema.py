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


def test_numbered_migrations_apply_in_order_for_relative_bootstrap(monkeypatch, tmp_path):
    from pathlib import Path
    for filename in ("03_analytics_views.sql", "01_schema.sql", "02_pipeline_logging.sql", "05_state_gsdp.sql"):
        (tmp_path / filename).write_text("SELECT 1;")
    monkeypatch.setattr(schema, "DEFAULT_SCHEMA_PATH", tmp_path / "01_schema.sql")
    monkeypatch.chdir(tmp_path)
    assert [p.name for p in schema.schema_paths(Path("01_schema.sql"))] == [
        "01_schema.sql", "02_pipeline_logging.sql", "03_analytics_views.sql", "05_state_gsdp.sql"]
    assert schema.schema_paths(tmp_path / "03_analytics_views.sql") == [tmp_path / "03_analytics_views.sql"]


def test_default_setup_executes_all_scripts_and_probes_views(monkeypatch, tmp_path):
    bootstrap = tmp_path / "01_schema.sql"
    for name, sql in ((bootstrap.name, "bootstrap"), ("02_pipeline_logging.sql", "logging"), ("03_analytics_views.sql", "views"), ("05_state_gsdp.sql", "states")):
        (tmp_path / name).write_text(sql)
    monkeypatch.setattr(schema, "DEFAULT_SCHEMA_PATH", bootstrap)
    execute = MagicMock()
    monkeypatch.setattr(schema, "execute_schema", execute)
    engine = MagicMock()
    connection = engine.begin.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = 1
    schema.apply_schema(engine, bootstrap)
    assert [call.args[1] for call in execute.call_args_list] == ["bootstrap", "logging", "views", "states"]
    for view in schema.ANALYTICS_VIEWS:
        assert any(view in call.args[0] for call in connection.exec_driver_sql.call_args_list)


def test_manual_role_and_other_unreviewed_sql_are_excluded(monkeypatch,tmp_path):
    for name in (*schema.AUTOMATIC_SQL_FILES,'04_readonly_role.sql','05_unreviewed.sql'):
        (tmp_path/name).write_text('SELECT 1;')
    bootstrap=tmp_path/'01_schema.sql'
    monkeypatch.setattr(schema,'DEFAULT_SCHEMA_PATH',bootstrap)
    assert [path.name for path in schema.schema_paths(bootstrap)]==list(schema.AUTOMATIC_SQL_FILES)


def test_manual_role_file_is_rejected_before_any_database_access(tmp_path):
    engine=MagicMock()
    path=tmp_path/'04_readonly_role.sql'
    path.write_text('CREATE ROLE must_not_be_executed;')
    with pytest.raises(ValueError,match='manual administrator'):
        schema.apply_schema(engine,path)
    engine.begin.assert_not_called()

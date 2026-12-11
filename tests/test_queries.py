"""Read-only SQL contracts, credential precedence, safety, and cache isolation."""
from datetime import date
from unittest.mock import MagicMock

import pandas as pd
import pytest

from indiaeffect import queries


@pytest.fixture(autouse=True)
def clear_query_caches():
    queries._read_view.clear()
    queries._engine.clear()
    yield
    queries._read_view.clear()
    queries._engine.clear()


def test_database_url_environment_then_dotenv_then_secrets(monkeypatch,tmp_path):
    env_file = tmp_path/".env"
    env_file.write_text("DATABASE_URL=postgresql+psycopg://file\n")
    monkeypatch.setenv("DATABASE_URL","postgresql+psycopg://environment")
    assert queries.dashboard_database_url(env_file,{"DATABASE_URL":"secret"}).endswith("environment")
    monkeypatch.delenv("DATABASE_URL")
    assert queries.dashboard_database_url(env_file,{"DATABASE_URL":"secret"}).endswith("file")
    env_file.unlink()
    assert queries.dashboard_database_url(env_file,{"DATABASE_URL":"secret"}) == "secret"
    with pytest.raises(queries.DashboardDataError,match="not configured"):
        queries.dashboard_database_url(env_file,{})


@pytest.mark.parametrize("view",queries.VIEW_SPECS)
def test_queries_read_only_approved_view(view):
    statement,params = queries.build_query(view)
    sql = str(statement)
    assert sql.startswith("SELECT * FROM public."+queries.VIEW_SPECS[view][0])
    assert "ORDER BY" in sql and params == {}
    assert not any(token in sql for token in ("INSERT","UPDATE","DELETE","indicator_observations","pipeline_runs"))


def test_filters_are_bound_values_not_sql_interpolation():
    malicious="x'; DROP TABLE indicators; --"
    statement,params = queries.build_query("cpi",malicious,date(2012,1,1),date(2026,1,1))
    sql = str(statement)
    assert malicious not in sql and "2012-01-01" not in sql
    assert ":series_code" in sql and ":start_date" in sql and ":end_date" in sql
    assert params["series_code"] == malicious


def test_unknown_identifier_and_unsupported_filters_rejected():
    for arguments in (("public.indicators",), ("health","series"), ("health",None,date(2020,1,1))):
        with pytest.raises(ValueError):
            queries.build_query(*arguments)
    with pytest.raises(ValueError):
        queries.build_query("cpi",start_date=date(2026,1,1),end_date=date(2012,1,1))


def test_cache_reuses_reads_returns_copies_and_binds_database_identity(monkeypatch):
    database = {"url":"postgresql+psycopg://first"}
    monkeypatch.setattr(queries,"dashboard_database_url",lambda:database["url"])
    engine = MagicMock(); connection=engine.connect.return_value.__enter__.return_value
    monkeypatch.setattr(queries,"_engine",lambda *_:engine)
    reader=MagicMock(return_value=pd.DataFrame({"value":[1]}))
    monkeypatch.setattr(queries.pd,"read_sql_query",reader)
    first=queries.latest_kpis();first.loc[0,"value"]=999
    assert queries.latest_kpis().loc[0,"value"] == 1
    assert reader.call_count == 1
    connection.exec_driver_sql.assert_called_with("SET TRANSACTION READ ONLY")
    database["url"]="postgresql+psycopg://second"
    queries.latest_kpis()
    assert reader.call_count == 2


def test_query_errors_are_sanitized(monkeypatch,caplog):
    monkeypatch.setattr(queries,"dashboard_database_url",lambda:"postgresql+psycopg://private-secret")
    engine=MagicMock();engine.connect.side_effect=RuntimeError("password=private-secret")
    monkeypatch.setattr(queries,"_engine",lambda *_:engine)
    with pytest.raises(queries.DashboardDataError) as failure:
        queries.latest_kpis()
    assert "private-secret" not in str(failure.value)
    assert "private-secret" not in caplog.text
    assert str(failure.value) == queries.PUBLIC_ERROR


def test_cached_sql_date_filters_still_parameterized(monkeypatch):
    monkeypatch.setattr(queries,"dashboard_database_url",lambda:"postgresql+psycopg://test")
    monkeypatch.setattr(queries,"_engine",lambda *_:MagicMock())
    reader=MagicMock(return_value=pd.DataFrame())
    monkeypatch.setattr(queries.pd,"read_sql_query",reader)
    queries.fetch_view("gdp","gdp_growth_yoy_fred",date(2012,1,1),date(2026,1,1))
    assert reader.call_args.kwargs["params"]["start_date"] == date(2012,1,1)

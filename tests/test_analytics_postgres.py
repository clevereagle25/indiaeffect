"""Analytics contracts and exact math in a transaction-local, rolled-back schema."""
from __future__ import annotations
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from indiaeffect.config import Settings
from indiaeffect.db import build_engine
from indiaeffect.schema import DEFAULT_SCHEMA_PATH, execute_schema, schema_paths

pytestmark = pytest.mark.postgres

COLUMNS = {
    "vw_latest_kpis": "indicator_id series_code name frequency unit source source_series_code observation_date latest_value previous_observation_date previous_period_value period_over_period_change last_updated_at".split(),
    "vw_cpi_analytics": "indicator_id series_code name source source_series_code base_year series_segment observation_date inflation_yoy_pct previous_year_inflation_pct inflation_yoy_change_pp rolling_12m_avg_pct rolling_observation_count last_updated_at".split(),
    "vw_gdp_analytics": "indicator_id series_code name source source_series_code base_year series_kind observation_date calendar_year calendar_quarter gdp_yoy_growth_pct previous_quarter_growth_pct growth_change_pp last_updated_at".split(),
    "vw_monetary_monthly": "month_start repo_rate_pct repo_observation_date repo_source repo_observation_count usd_inr_monthly_avg fx_observation_count fx_last_observation_date fx_source previous_year_monthly_avg usd_inr_yoy_pct cpi_series_code cpi_base_year cpi_series_segment cpi_source cpi_inflation_yoy_pct real_policy_rate_pct is_current_month bond_10y_yield_pct bond_source bond_last_updated_at bond_10y_minus_repo_pp".split(),
    "vw_cpi_components": "indicator_id series_code name source source_series_code base_year series_segment component observation_date inflation_yoy_pct last_updated_at".split(),
    "vw_iip_analytics": "indicator_id series_code name source source_series_code base_year sector observation_date iip_yoy_growth_pct previous_month_growth_pct growth_change_pp last_updated_at".split(),
    "vw_pipeline_health": "dataset run_id latest_run_status latest_run_started_at latest_run_finished_at last_successful_run_at rows_processed rows_loaded duration_seconds warnings error_message".split(),
}
CPI = "cpi_inflation_yoy_base_2012_current"
CPI_NEW = "cpi_inflation_yoy_base_2024_current"
GDP = "gdp_growth_yoy_mospi_base_2011_12"


def seed(connection):
    ids = {}
    def add(code, frequency, values, source="synthetic"):
        indicator_id = connection.execute(text("""
            INSERT INTO indicators (code,name,frequency,unit,source,source_series_code,definition)
            VALUES (:code,:code,:frequency,:unit,:source,:code,'Deterministic fixture only')
            RETURNING indicator_id
        """), {"code": code, "frequency": frequency, "unit": "INR per USD" if code == "usd_inr" else "percent", "source": source}).scalar_one()
        ids[code] = indicator_id
        connection.execute(text("""INSERT INTO indicator_observations (indicator_id,period_start,value)
            VALUES (:id,:period,:value)"""), [{"id": indicator_id, "period": period, "value": Decimal(str(value))} for period,value in values])
    months = [date(2014 + n//12, n%12 + 1, 1) for n in range(24)]
    add(CPI, "monthly", list(zip(months, range(1,25))))
    add("cpi_inflation_yoy_base_2012_back", "monthly", [(date(2012,1,1), 2), (date(2012,2,1), 3)])
    # Deliberate overlap proves no borrowing across bases/segments.
    add(CPI_NEW, "monthly", [(date(2015,1,1), 30)])
    quarters = [date(2014,4,1), date(2014,7,1), date(2014,10,1), date(2015,1,1)]
    for code, values, source in (
        (GDP, [4,5,6,7], "MoSPI"),
        ("gdp_growth_yoy_mospi_base_2022_23", [10,11,12,13], "MoSPI"),
        ("gdp_growth_yoy_fred", [-2,-1,0,1], "FRED/IMF"),
    ):
        add(code, "quarterly", list(zip(quarters,values)),source)
    add("rbi_repo_rate", "daily", [(date(2014,1,10),8), (date(2014,1,31),9),
        (date(2014,2,10),7), (date(2015,1,10),6), (date(2015,1,31),5)], "BIS/RBI")
    fx = []
    for n in range(14):
        year, month = 2014+n//12, n%12+1
        average = 60 if year == 2014 else (72 if month == 1 else 78)
        fx += [(date(year,month,10),average-6), (date(year,month,20),average+6)]
    add("usd_inr", "daily", fx, "FRED/Federal Reserve")
    add("india_bond_10y", "monthly", [(date(2014,1,1),10), (date(2014,3,1),11)])
    for base in ("2012", "2024"):
        add(f"cpi_component_food_inflation_yoy_base_{base}_current", "monthly", [(date(2014,1,1),12 if base=="2012" else 40)])
    for base in ("2011_12", "2022_23"):
        add(f"iip_growth_yoy_general_base_{base}", "monthly", [(date(2014,1,1),1), (date(2014,2,1),3 if base=="2011_12" else 20), (date(2014,4,1),4)])
    start = datetime(2020,1,1,tzinfo=timezone.utc)
    runs = [
        ("cpi","success",start,start+timedelta(seconds=10),10,8,None,'[]'),
        ("cpi","failed",start+timedelta(days=1),start+timedelta(days=1,seconds=20),0,0,"synthetic failure",'["bad data"]'),
        ("repo","success",start,start+timedelta(seconds=5),2,2,None,'[]'),
        ("repo","running",start+timedelta(days=2),None,0,0,None,'[]'),
        ("gdp","failed",start,start+timedelta(seconds=1),0,0,"first failure",'[]'),
        ("gdp","failed",start,start+timedelta(seconds=2),0,0,"latest failure",'[]'),
    ]
    connection.execute(text("""INSERT INTO pipeline_runs
        (dataset,status,started_at,finished_at,rows_processed,rows_loaded,error_message,warnings)
        VALUES (:dataset,:status,:started,:finished,:processed,:loaded,:error,CAST(:warnings AS jsonb))"""),
        [dict(zip(("dataset","status","started","finished","processed","loaded","error","warnings"),row)) for row in runs])
    return ids


@pytest.fixture(scope="module")
def analytics_database():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_engine(url,connect_args={"connect_timeout":5})
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                schema = engine.dialect.identifier_preparer.quote("analytics_test_"+uuid4().hex)
                connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
                connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
                for path in schema_paths(DEFAULT_SCHEMA_PATH):
                    execute_schema(connection,path.read_text())
                yield connection,seed(connection)
            finally:
                transaction.rollback()  # Schema, views and fixture data all disappear.
    finally:
        engine.dispose()


@pytest.fixture
def analytics(analytics_database):
    connection, ids = analytics_database
    savepoint = connection.begin_nested()
    try:
        yield connection, ids
    finally:
        savepoint.rollback()


def one(connection, query, **params):
    return connection.execute(text(query),params).mappings().one()


@pytest.mark.parametrize("view", list(COLUMNS))
def test_views_compile_have_expected_columns_and_rows(analytics,view):
    connection,_ = analytics
    result = connection.exec_driver_sql(f"SELECT * FROM {view} LIMIT 1")
    assert list(result.keys()) == COLUMNS[view]
    assert result.first() is not None


def test_views_are_replaceable_without_changing_rows(analytics):
    connection,_ = analytics
    before = {view:connection.exec_driver_sql(f"SELECT count(*) FROM {view}").scalar_one() for view in COLUMNS}
    sql = (DEFAULT_SCHEMA_PATH.parent/"03_analytics_views.sql").read_text()
    execute_schema(connection,sql)
    execute_schema(connection,sql)
    after = {view:connection.exec_driver_sql(f"SELECT count(*) FROM {view}").scalar_one() for view in COLUMNS}
    assert before == after


def test_latest_kpi_partition_and_change_math(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_latest_kpis WHERE series_code=:code",code=CPI)
    assert row["observation_date"] == date(2015,12,1)
    assert (row["latest_value"],row["previous_period_value"],row["period_over_period_change"]) == (24,23,1)
    assert connection.exec_driver_sql("SELECT count(*) FROM vw_latest_kpis").scalar_one() == 13
    new = one(connection,"SELECT * FROM vw_latest_kpis WHERE series_code=:code",code=CPI_NEW)
    assert new["previous_period_value"] is None


def test_latest_kpi_does_not_bridge_missing_month(analytics):
    connection,ids = analytics
    connection.execute(text("DELETE FROM indicator_observations WHERE indicator_id=:id AND period_start=:date"),{"id":ids[CPI],"date":date(2015,11,1)})
    row = one(connection,"SELECT * FROM vw_latest_kpis WHERE series_code=:code",code=CPI)
    assert row["previous_observation_date"] == date(2015,10,1)
    assert row["previous_period_value"] is None and row["period_over_period_change"] is None


def test_cpi_calendar_yoy_and_full_twelve_month_average(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_cpi_analytics WHERE series_code=:code AND observation_date=:date",code=CPI,date=date(2015,1,1))
    assert row["previous_year_inflation_pct"] == 1
    assert row["inflation_yoy_change_pp"] == 12  # 13% minus 1%, not 1200%.
    assert row["rolling_12m_avg_pct"] == Decimal("7.5")  # Feb 2014..Jan 2015: 2..13.
    assert row["rolling_observation_count"] == 12
    initial = one(connection,"SELECT * FROM vw_cpi_analytics WHERE series_code=:code AND observation_date=:date",code=CPI,date=date(2014,11,1))
    assert initial["rolling_12m_avg_pct"] is None
    assert initial["previous_year_inflation_pct"] is None


def test_cpi_gap_nulls_rolling_but_exact_calendar_yoy_remains_valid(analytics):
    connection,ids = analytics
    connection.execute(text("DELETE FROM indicator_observations WHERE indicator_id=:id AND period_start=:date"),{"id":ids[CPI],"date":date(2014,5,1)})
    row = one(connection,"SELECT * FROM vw_cpi_analytics WHERE series_code=:code AND observation_date=:date",code=CPI,date=date(2015,1,1))
    assert row["previous_year_inflation_pct"] == 1
    assert row["rolling_observation_count"] == 11 and row["rolling_12m_avg_pct"] is None
    missing_comparator = one(connection,"SELECT * FROM vw_cpi_analytics WHERE series_code=:code AND observation_date=:date",code=CPI,date=date(2015,5,1))
    assert missing_comparator["inflation_yoy_change_pp"] is None
    assert missing_comparator["rolling_12m_avg_pct"] == Decimal("11.5")


def test_cpi_never_borrows_other_base_history(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_cpi_analytics WHERE series_code=:code",code=CPI_NEW)
    assert row["base_year"] == "2024" and row["rolling_observation_count"] == 1
    assert row["inflation_yoy_change_pp"] is None and row["rolling_12m_avg_pct"] is None


def test_gdp_labels_and_growth_values_are_not_recalculated(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_gdp_analytics WHERE series_code=:code AND observation_date=:date",code=GDP,date=date(2015,1,1))
    assert row["base_year"] == "2011-12" and row["series_kind"] == "mospi"
    assert (row["gdp_yoy_growth_pct"],row["previous_quarter_growth_pct"],row["growth_change_pp"]) == (7,6,1)
    assert row["calendar_quarter"] == 1
    fred = one(connection,"SELECT * FROM vw_gdp_analytics WHERE series_code='gdp_growth_yoy_fred' AND observation_date=:date",date=date(2015,1,1))
    assert fred["base_year"] is None and fred["series_kind"] == "fred_reference" and fred["gdp_yoy_growth_pct"] == 1


def test_gdp_missing_quarter_does_not_compare_adjacent_available_rows(analytics):
    connection,ids = analytics
    connection.execute(text("DELETE FROM indicator_observations WHERE indicator_id=:id AND period_start=:date"),{"id":ids[GDP],"date":date(2014,10,1)})
    row = one(connection,"SELECT * FROM vw_gdp_analytics WHERE series_code=:code AND observation_date=:date",code=GDP,date=date(2015,1,1))
    assert row["previous_quarter_growth_pct"] is None and row["growth_change_pp"] is None


def test_monetary_month_end_repo_fx_average_yoy_and_real_rate(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2015,1,1),code=CPI)
    assert row["repo_rate_pct"] == 5 and row["repo_observation_date"] == date(2015,1,31)
    assert row["repo_observation_count"] == 2
    assert row["usd_inr_monthly_avg"] == 72 and row["fx_observation_count"] == 2
    assert row["previous_year_monthly_avg"] == 60 and row["usd_inr_yoy_pct"] == 20
    assert row["real_policy_rate_pct"] == -8  # Last repo 5 minus CPI 13.
    alternate = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2015,1,1),code=CPI_NEW)
    assert alternate["real_policy_rate_pct"] == -25 and alternate["cpi_base_year"] == "2024"


def test_fx_yoy_matches_calendar_month_across_intervening_gap(analytics):
    connection,ids = analytics
    connection.execute(text("DELETE FROM indicator_observations WHERE indicator_id=:id AND period_start>=:start AND period_start<:end"),{"id":ids["usd_inr"],"start":date(2014,6,1),"end":date(2014,7,1)})
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2015,1,1),code=CPI)
    assert row["usd_inr_yoy_pct"] == 20


def test_missing_comparators_and_overlap_remain_null(analytics):
    connection,_ = analytics
    first = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2014,1,1),code=CPI)
    assert first["usd_inr_yoy_pct"] is None
    feb = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2015,2,1),code=CPI)
    assert feb["repo_rate_pct"] is None and feb["real_policy_rate_pct"] is None
    assert feb["usd_inr_yoy_pct"] == 30
    old = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date",date=date(2012,1,1))
    assert old["repo_rate_pct"] is None and old["usd_inr_monthly_avg"] is None
    assert old["real_policy_rate_pct"] is None


def test_missing_or_zero_fx_denominator_returns_null(analytics):
    connection,ids = analytics
    connection.execute(text("UPDATE indicator_observations SET value=0 WHERE indicator_id=:id AND period_start>=:start AND period_start<:end"),{"id":ids["usd_inr"],"start":date(2014,1,1),"end":date(2014,2,1)})
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:date AND cpi_series_code=:code",date=date(2015,1,1),code=CPI)
    assert row["usd_inr_yoy_pct"] is None


def test_pipeline_health_preserves_last_success_and_latest_failure(analytics):
    connection,_ = analytics
    cpi = one(connection,"SELECT * FROM vw_pipeline_health WHERE dataset='cpi'")
    assert cpi["latest_run_status"] == "failed" and cpi["error_message"] == "synthetic failure"
    assert cpi["duration_seconds"] == 20 and cpi["warnings"] == ["bad data"] and cpi["rows_processed"] == 0
    assert cpi["last_successful_run_at"] == datetime(2020,1,1,0,0,10,tzinfo=timezone.utc)
    repo = one(connection,"SELECT * FROM vw_pipeline_health WHERE dataset='repo'")
    assert repo["latest_run_status"] == "running" and repo["duration_seconds"] is None
    assert repo["last_successful_run_at"] is not None
    gdp = one(connection,"SELECT * FROM vw_pipeline_health WHERE dataset='gdp'")
    assert gdp["last_successful_run_at"] is None and gdp["error_message"] == "latest failure"


def test_views_return_expected_columns_and_nonempty_live_data():
    url = os.getenv("ANALYTICS_LIVE_DATABASE_URL")
    if not url:
        pytest.skip("ANALYTICS_LIVE_DATABASE_URL is not configured; fixture tests still run in CI")
    engine = build_engine(Settings(url))
    try:
        with engine.connect() as connection:
            for view, columns in COLUMNS.items():
                result = connection.exec_driver_sql(f"SELECT * FROM public.{view} LIMIT 1")
                assert list(result.keys()) == columns
                assert result.first() is not None, f"{view} has no live data"
    finally:
        engine.dispose()


def test_real_rate_all_rows_match_same_month_cpi_without_base_blending(analytics):
    connection,_ = analytics
    rows = connection.execute(text("SELECT * FROM vw_monetary_monthly WHERE real_policy_rate_pct IS NOT NULL")).mappings().all()
    assert rows
    assert any(row['real_policy_rate_pct'] > 0 for row in rows)
    assert any(row['real_policy_rate_pct'] < 0 for row in rows)
    for row in rows:
        assert row['real_policy_rate_pct'] == row['repo_rate_pct'] - row['cpi_inflation_yoy_pct']
        cpi = one(connection, "SELECT * FROM vw_cpi_analytics WHERE series_code=:code AND observation_date=:month", code=row['cpi_series_code'], month=row['month_start'])
        assert cpi['base_year'] == row['cpi_base_year']
        assert cpi['series_segment'] == row['cpi_series_segment']
        assert cpi['inflation_yoy_pct'] == row['cpi_inflation_yoy_pct']


def test_bond_spread_exact_month_and_missing_match(analytics):
    connection,_ = analytics
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:month",month=date(2014,1,1))
    assert row['bond_10y_yield_pct'] == 10 and row['bond_10y_minus_repo_pp'] == 1
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:month",month=date(2014,3,1))
    assert row['bond_10y_yield_pct'] == 11 and row['bond_10y_minus_repo_pp'] is None
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:month",month=date(2014,2,1))
    assert row['bond_10y_yield_pct'] is None and row['bond_10y_minus_repo_pp'] is None


def test_components_never_pollute_headline_or_real_rate(analytics):
    connection,_ = analytics
    rows = connection.exec_driver_sql("SELECT * FROM vw_cpi_components ORDER BY base_year").mappings().all()
    assert [row['inflation_yoy_pct'] for row in rows] == [12,40]
    assert [row['base_year'] for row in rows] == ['2012','2024']
    assert all(row['component']=='food' and row['series_segment']=='current' for row in rows)
    row = one(connection,"SELECT * FROM vw_monetary_monthly WHERE month_start=:month",month=date(2014,1,1))
    assert row['cpi_inflation_yoy_pct']==1 and row['real_policy_rate_pct']==8


def test_iip_windows_keep_bases_and_calendar_gaps_separate(analytics):
    connection,_ = analytics
    for base,change in [('2011-12',2),('2022-23',19)]:
        row = one(connection,"SELECT * FROM vw_iip_analytics WHERE base_year=:base AND observation_date=:month",base=base,month=date(2014,2,1))
        assert row['previous_month_growth_pct']==1 and row['growth_change_pp']==change
        row = one(connection,"SELECT * FROM vw_iip_analytics WHERE base_year=:base AND observation_date=:month",base=base,month=date(2014,4,1))
        assert row['previous_month_growth_pct'] is None and row['growth_change_pp'] is None

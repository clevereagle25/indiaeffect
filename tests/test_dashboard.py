"""Offline Streamlit smoke tests for every page, filters, and safe error states."""
import json
from datetime import date
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import pytest
from streamlit.testing.v1 import AppTest

from indiaeffect import queries
from indiaeffect.ui.common import line_trace,safe_warning
from dashboard_fixtures import CPI_NEW,GDP_MAIN,sample_frames

PAGES=("overview","inflation","gdp","monetary","health")


@pytest.fixture
def frames(monkeypatch):
    result=sample_frames()
    for function,key in (("latest_kpis","latest"),("cpi_analytics","cpi"),("gdp_analytics","gdp"),("monetary_monthly","monetary"),("pipeline_health","health")):
        monkeypatch.setattr(queries,function,lambda key=key:result[key].copy())
    return result


def app(page):
    return AppTest.from_string(f"from indiaeffect.ui.pages.{page} import render\nrender()",default_timeout=15).run()


@pytest.mark.parametrize("page",PAGES)
def test_every_page_renders_view_data(frames,page):
    rendered=app(page)
    assert not rendered.exception and not rendered.error
    assert rendered.title
    if page=="overview":assert len(rendered.metric)==4
    if page in ("inflation","gdp"):assert len(rendered.get("plotly_chart"))==1
    if page=="monetary":assert len(rendered.get("plotly_chart"))==3
    if page=="health":assert len(rendered.dataframe)==1 and rendered.warning


@pytest.mark.parametrize("page",PAGES)
def test_every_page_handles_empty_views(frames,page):
    for key in frames:frames[key]=pd.DataFrame()
    rendered=app(page)
    assert not rendered.exception and not rendered.error and rendered.info


@pytest.mark.parametrize("page",PAGES)
def test_every_page_hides_unexpected_exception_details(frames,monkeypatch,page):
    def failure():raise RuntimeError("postgresql://user:private-secret@private-host/database")
    for name in ("latest_kpis","cpi_analytics","gdp_analytics","monetary_monthly","pipeline_health"):
        monkeypatch.setattr(queries,name,failure)
    rendered=app(page)
    assert not rendered.exception and rendered.error
    assert all("private-secret" not in element.value for element in rendered.error)
    assert all("private-host" not in element.value for element in rendered.error)


def test_main_dashboard_navigation_mounts_overview(frames):
    entry=Path(__file__).resolve().parents[1]/"src/indiaeffect/dashboard.py"
    rendered=AppTest.from_file(str(entry),default_timeout=15).run()
    assert not rendered.exception and not rendered.error
    assert len(rendered.metric)==4


def test_inflation_selection_and_date_filter(frames):
    rendered=app("inflation")
    rendered.multiselect[0].set_value([CPI_NEW]).run()
    assert not rendered.exception and not rendered.error
    rendered.date_input[0].set_value((date(2014,1,1),date(2014,2,1))).run()
    assert not rendered.exception and not rendered.error
    assert rendered.info and not rendered.get("plotly_chart")


def test_gdp_selector_separates_fred_and_mospi(frames):
    rendered=app("gdp")
    assert rendered.selectbox[0].value==GDP_MAIN
    rendered.selectbox[0].set_value("gdp_growth_yoy_fred").run()
    assert not rendered.exception and not rendered.error
    spec=json.loads(rendered.get("plotly_chart")[0].proto.spec)
    assert len(spec["data"])==1 and "FRED" in spec["data"][0]["name"]


def test_plot_traces_keep_missing_months_blank(frames):
    figure=go.Figure()
    line_trace(figure,frames["cpi"].iloc[:3],"observation_date","inflation_yoy_pct","test","#123456")
    assert len(figure.data[0].x)==4
    assert figure.data[0].y[2] is None and figure.data[0].connectgaps is False


def test_pipeline_failure_hides_raw_error_message(frames):
    frames["health"].loc[0,"latest_run_status"]="failed"
    frames["health"].loc[0,"error_message"]="password=private-secret"
    rendered=app("health")
    assert not rendered.exception and rendered.error
    assert all("private-secret" not in element.value for element in rendered.error)
    assert "error_message" not in rendered.dataframe[0].value.columns


def test_source_warning_redacts_credential_patterns():
    assert "private-secret" not in safe_warning("password=private-secret postgresql://user:private-secret@host/db")


@pytest.mark.parametrize('age_days,warning',[(5,False),(7,True)])
def test_freshness_banner_matches_scheduled_refresh_cadence(frames,age_days,warning):
    frames['health']['last_successful_run_at']=pd.Timestamp.now(tz='UTC')-pd.Timedelta(days=age_days)
    frames['health']['warnings']=[[] for _ in range(len(frames['health']))]
    rendered=AppTest.from_string('from indiaeffect import queries\nfrom indiaeffect.ui.pages.overview import freshness_banner\nfreshness_banner(queries.pipeline_health())').run()
    assert not rendered.exception
    assert bool(rendered.warning)==warning
    assert bool(rendered.success)==(not warning)

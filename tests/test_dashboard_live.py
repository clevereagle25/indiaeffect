"""Optional live-view AppTest smoke tests; no external-source ingestion or writes."""
from __future__ import annotations
import os
import pytest
from streamlit.testing.v1 import AppTest
from indiaeffect import queries

pytestmark = pytest.mark.postgres


@pytest.mark.parametrize("page,charts",[("overview",4),("inflation",2),("gdp",1),("monetary",5),("health",0),("correlations",1),("activity",1),("states",2)])
def test_each_page_renders_live_postgresql_views(monkeypatch,page,charts):
    url=os.getenv("DASHBOARD_LIVE_DATABASE_URL")
    if not url:
        pytest.skip("DASHBOARD_LIVE_DATABASE_URL is not configured")
    monkeypatch.setattr(queries,"dashboard_database_url",lambda:url)
    queries._read_view.clear()
    rendered=AppTest.from_string(f"from indiaeffect.ui.pages.{page} import render\nrender()",default_timeout=45).run()
    assert not rendered.exception and not rendered.error
    assert len(rendered.get("plotly_chart"))==charts
    if page=="overview":
        assert len(rendered.metric)==4
        assert all(metric.value!="—" for metric in rendered.metric)
    elif page=="health":
        assert len(rendered.dataframe[0].value)==8
    queries._read_view.clear()

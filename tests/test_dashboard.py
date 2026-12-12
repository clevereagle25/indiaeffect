"""Offline Streamlit smoke tests for every page, filters, and safe error states."""
from __future__ import annotations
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

PAGES=("overview","inflation","gdp","monetary","health","correlations","activity","states")


@pytest.fixture
def frames(monkeypatch):
    result=sample_frames()
    for function,key in (("latest_kpis","latest"),("cpi_analytics","cpi"),("gdp_analytics","gdp"),("monetary_monthly","monetary"),("pipeline_health","health"),("cpi_components","components"),("iip_analytics","iip"),("state_gsdp_analytics","states")):
        monkeypatch.setattr(queries,function,lambda key=key:result[key].copy())
    return result


def app(page):
    return AppTest.from_string(f"from indiaeffect.ui.pages.{page} import render\nrender()",default_timeout=15).run()


@pytest.mark.parametrize("page",PAGES)
def test_every_page_renders_view_data(frames,page):
    rendered=app(page)
    assert not rendered.exception and not rendered.error
    assert rendered.title
    if page=="overview":assert len(rendered.metric)==4 and len(rendered.get("plotly_chart"))==4
    if page in ("inflation","gdp","activity"):assert len(rendered.get("plotly_chart"))==(2 if page=="inflation" else 1)
    if page=="monetary":assert len(rendered.get("plotly_chart"))==5
    if page=="health":assert len(rendered.dataframe)==1 and rendered.warning


@pytest.mark.parametrize("page",PAGES)
def test_every_page_handles_empty_views(frames,page):
    for key in frames:frames[key]=pd.DataFrame()
    rendered=app(page)
    assert not rendered.exception and not rendered.error and rendered.info


@pytest.mark.parametrize("page",PAGES)
def test_every_page_hides_unexpected_exception_details(frames,monkeypatch,page):
    def failure():raise RuntimeError("postgresql://user:private-secret@private-host/database")
    for name in ("latest_kpis","cpi_analytics","gdp_analytics","monetary_monthly","pipeline_health","cpi_components","iip_analytics","state_gsdp_analytics"):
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
    assert rendered.info and all(chart.key != "cpi_chart" for chart in rendered.get("plotly_chart"))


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


def test_overview_ignores_source_caveats_and_running_attempts(frames):
    frames['health']['warnings']=[['CPI published inflation unavailable June-December 2013'],
        ['routine source coverage note'],['rbi_repo_rate: stale, latest 2026-10-19, age 53 days exceeds 14'],[],[],[],[],[]]
    frames['health'].loc[0,'latest_run_status']='running'
    rendered=app('overview')
    assert not rendered.exception and not rendered.error and not rendered.warning
    assert rendered.success


def test_overview_failed_attempt_is_an_operational_error(frames):
    frames['health'].loc[0,'latest_run_status']='failed'
    rendered=app('overview')
    assert not rendered.exception and len(rendered.error)==1
    assert 'CPI' in rendered.error[0].value and 'failed' in rendered.error[0].value


def test_missing_success_is_an_overdue_refresh(frames):
    frames['health'].loc[0,'last_successful_run_at']=None
    rendered=app('overview')
    assert not rendered.exception and rendered.warning
    assert 'Scheduled refresh overdue' in rendered.warning[0].value


def test_known_historical_cpi_notes_are_neutral_and_table_is_compact(frames):
    frames['health']['warnings']=[[
        'CPI published inflation unavailable June-December 2013 in the verified API; back/current segments are separate and not interpolated.',
        'cpi_inflation_yoy_base_2012_current: source-labelled unavailable inflation omitted at 2020-04-01, 2020-05-01',
    ],[],[],[],[],[],[],[]]
    rendered=app('health')
    assert not rendered.exception and not rendered.error and not rendered.warning
    assert len(rendered.info)==2
    table=rendered.dataframe[0].value
    assert list(table.columns)==['Dataset','Status','Last Run (IST)','Last Success (IST)','Rows','Duration']
    assert table['Dataset'].tolist()==['CPI','GDP','REPO','FX','BOND','CPI_COMPONENTS','IIP','GSDP']
    assert table['Duration'].tolist()==['1.5 s']*8
    assert table['Last Run (IST)'].str.len().max()<=18


def test_only_known_caveats_get_neutral_classification():
    from indiaeffect.ui.alerts import source_notice
    assert source_notice('cpi','Unexpected monthly gap after 2025-01-01')[0]=='warning'
    assert source_notice('cpi','source-labelled unavailable inflation omitted at 2025-01-01')[0]=='warning'
    assert source_notice('repo','rbi_repo_rate: stale, latest 2026-01-01, age 15 days exceeds 14',date(2026,3,17)) is None
    level,message=source_notice('repo','rbi_repo_rate: stale, latest 2026-01-01, age 15 days exceeds 14',date(2026,3,18))
    assert level=='warning' and 'age 76 days exceeds 75' in message


def test_five_year_window_is_calendar_based_and_excludes_future():
    from indiaeffect.ui.pages.overview import recent_trend
    frame=pd.DataFrame({'date':[date(2021,12,10),date(2021,12,11),date(2026,12,11),date(2026,12,12)]})
    result=recent_trend(frame,'date',pd.Timestamp('2026-12-11',tz='Asia/Kolkata'))
    assert result['date'].tolist()==[date(2021,12,11),date(2026,12,11)]


def test_overview_trends_separate_cpi_bases_and_gdp_providers(frames):
    extra=frames['cpi'].iloc[[0]].copy();extra['observation_date']=date(2025,1,1)
    frames['cpi']=pd.concat([frames['cpi'],extra],ignore_index=True)
    rendered=app('overview')
    charts=rendered.get('plotly_chart')
    assert len(charts)==4 and not rendered.error
    cpi_spec=json.loads(charts[0].proto.spec)
    assert {trace['name'] for trace in cpi_spec['data']}=={'2012 · Current','2024 · Current'}
    assert all(not trace['connectgaps'] for trace in cpi_spec['data'])
    gdp_spec=json.loads(charts[1].proto.spec)
    assert {trace['name'] for trace in gdp_spec['data']}=={'MoSPI · 2022-23','FRED reference'}
    assert all(trace['type']=='bar' for trace in gdp_spec['data'])


@pytest.mark.parametrize('page',('inflation','gdp','monetary'))
def test_filtered_pages_offer_csv_download(frames,page):
    rendered=app(page)
    buttons=rendered.get('download_button')
    assert len(buttons)==(3 if page=='monetary' else 2 if page=='inflation' else 1) and buttons[0].proto.label=='Download filtered CSV'


@pytest.mark.parametrize('page,selected,start,end,expected_rows',[
    ('inflation',CPI_NEW,date(2026,1,1),date(2026,1,1),1),
    ('gdp','gdp_growth_yoy_fred',date(2026,1,1),date(2026,4,1),2),
    ('monetary',None,date(2024,1,1),date(2024,2,1),2),
])
def test_csv_bytes_match_date_and_series_filters(frames,monkeypatch,page,selected,start,end,expected_rows):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app(page)
    if page=='inflation':rendered.multiselect[0].set_value([selected]).run()
    elif page=='gdp':rendered.selectbox[0].set_value(selected).run()
    rendered.date_input[0].set_value((start,end)).run()
    assert not rendered.exception and not rendered.error
    payload=[item for item in captured if item['key'] in ('cpi_download','gdp_download','monetary_download')][-1]
    assert payload['mime']=='text/csv' and payload['on_click']=='ignore'
    exported=pd.read_csv(BytesIO(payload['data']))
    assert len(exported)==expected_rows
    date_column='month_start' if page=='monetary' else 'observation_date'
    assert pd.to_datetime(exported[date_column]).dt.date.between(start,end).all()
    if selected:assert set(exported['series_code'])=={selected}


def test_monetary_export_keeps_fx_months_without_other_cpi_bases(frames):
    from indiaeffect.ui.pages.monetary import export_data
    frame=frames['monetary'].copy()
    extra=frame.iloc[[0]].copy()
    extra['cpi_series_code']=CPI_NEW;extra['cpi_base_year']='2024';extra['real_policy_rate_pct']=4.0
    frame=pd.concat([frame,extra],ignore_index=True)
    exported=export_data(frame,CPI_NEW)
    assert len(exported)==3 and set(exported['cpi_series_code'].dropna())=={CPI_NEW}
    assert exported['usd_inr_monthly_avg'].notna().all()
    assert exported['real_policy_rate_pct'].notna().sum()==1
    assert len(export_data(frame,'All bases separately'))==4


def test_all_pages_share_eight_cached_view_reads(monkeypatch):
    from unittest.mock import MagicMock
    frames=sample_frames()
    queries._read_view.clear()
    monkeypatch.setattr(queries,'dashboard_database_url',lambda:'postgresql+psycopg://cache-test')
    monkeypatch.setattr(queries,'_engine',lambda *_:MagicMock())
    def read(statement,*args,**kwargs):
        for name,(view,_,_) in queries.VIEW_SPECS.items():
            if 'public.'+view in str(statement):return frames[name].copy()
        raise AssertionError('Unexpected view query')
    reader=MagicMock(side_effect=read)
    monkeypatch.setattr(queries.pd,'read_sql_query',reader)
    try:
        rendered=app('overview');rendered.run()
        assert not rendered.error and len(rendered.get('plotly_chart'))==4
        assert reader.call_count==5
        for page in ('inflation','gdp','monetary','health','correlations','activity','states'):
            assert not app(page).error
        assert reader.call_count==8
    finally:queries._read_view.clear()


def test_overview_keeps_kpis_when_trend_views_are_empty(frames):
    for name in ('cpi','gdp','monetary'):frames[name]=pd.DataFrame()
    rendered=app('overview')
    assert not rendered.exception and not rendered.error
    assert len(rendered.metric)==4 and len(rendered.get('plotly_chart'))==4


def test_latest_observations_table_is_newest_first_with_deterministic_ties(frames):
    frame=frames['latest'].copy()
    frame['observation_date']=[date(2013,5,1),date(2026,7,1),date(2026,10,19),date(2026,10,19)]
    frame['name']=['Historical CPI','GDP','Zulu repo','Alpha FX']
    original=frame.copy(deep=True)
    frames['latest']=frame
    rendered=app('overview')
    assert not rendered.exception and not rendered.error
    table=rendered.dataframe[0].value
    assert pd.to_datetime(table['observation_date']).is_monotonic_decreasing
    assert table['name'].tolist()==['Alpha FX','Zulu repo','GDP','Historical CPI']
    pd.testing.assert_frame_equal(frames['latest'],original)


def test_monetary_caption_explains_bis_release_lag(frames):
    rendered=app('monetary')
    assert not rendered.exception and not rendered.error
    assert any('latest official BIS release' in caption.value
               and 'RBI DBIE' in caption.value
               and 'publication lag' in caption.value for caption in rendered.caption)


def test_inflation_band_shapes_and_filtered_counts(frames):
    rendered=app('inflation')
    spec=json.loads(rendered.get('plotly_chart')[0].proto.spec)
    assert any(shape.get('y0')==2 and shape.get('y1')==6 for shape in spec['layout']['shapes'])
    assert any(shape.get('y0')==4 and shape['line'].get('dash')=='dash' for shape in spec['layout']['shapes'])
    assert [metric.value for metric in rendered.metric]==['0','5','0']
    rendered.multiselect[0].set_value([CPI_NEW]).run()
    assert [metric.value for metric in rendered.metric]==['0','2','0']


def test_real_policy_reference_and_export(frames,monkeypatch):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app('monetary')
    spec=json.loads(rendered.get('plotly_chart')[1].proto.spec)
    assert spec['layout']['shapes'][0]['y0']==0
    payload=[item for item in captured if item['key']=='real_policy_download'][-1]
    exported=pd.read_csv(BytesIO(payload['data']))
    assert (exported.real_policy_rate_pct==exported.repo_rate_pct-exported.cpi_inflation_yoy_pct).all()
    assert set(exported.cpi_base_year)=={2012}


def test_correlations_controls_and_empty_lag(frames):
    rendered=app('correlations')
    assert not rendered.exception and not rendered.error
    assert rendered.metric[1].value=='3'
    rendered.slider[0].set_value(12).run()
    assert rendered.metric[1].value=='0' and rendered.info
    rendered.selectbox[1].set_value('USD/INR monthly average vs CPI').run()
    assert not rendered.slider and rendered.metric[1].value=='3'
    assert any('does not imply causation' in item.value for item in rendered.caption)


def test_component_filter_and_csv_never_merge_bases(frames,monkeypatch):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app('inflation')
    code='cpi_component_food_inflation_yoy_base_2012_current'
    rendered.multiselect[1].set_value([code]).run()
    rendered.date_input[1].set_value((date(2026,1,1),date(2026,1,1))).run()
    assert not rendered.error and not rendered.exception
    payload=[item for item in captured if item['key']=='component_download'][-1]
    exported=pd.read_csv(BytesIO(payload['data']))
    assert len(exported)==1 and set(exported.series_code)=={code}
    assert set(exported.base_year)=={2012}
    spec=json.loads(rendered.get('plotly_chart')[1].proto.spec)
    assert len(spec['data'])==1 and '2012' in spec['data'][0]['name']


def test_activity_base_selection_and_filtered_csv(frames,monkeypatch):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app('activity')
    rendered.multiselect[0].set_value(list(frames['iip'].series_code.unique())).run()
    spec=json.loads(rendered.get('plotly_chart')[0].proto.spec)
    assert len(spec['data'])==2
    rendered.date_input[0].set_value((date(2026,2,1),date(2026,2,1))).run()
    exported=pd.read_csv(BytesIO(captured[-1]['data']))
    assert len(exported)==2 and set(exported.base_year)=={'2011-12','2022-23'}
    rendered.multiselect[0].set_value([]).run()
    assert rendered.info and not rendered.get('plotly_chart')


def test_bond_chart_and_export_use_same_filtered_months(frames,monkeypatch):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app('monetary')
    rendered.date_input[0].set_value((date(2024,1,1),date(2024,2,1))).run()
    payload=[item for item in captured if item['key']=='bond_download'][-1]
    exported=pd.read_csv(BytesIO(payload['data']))
    assert len(exported)==2
    assert (exported.bond_10y_minus_repo_pp==exported.bond_10y_yield_pct-exported.repo_rate_pct).all()
    assert len(rendered.get('plotly_chart')[-1].proto.spec)>0
    spec=json.loads(rendered.get('plotly_chart')[-1].proto.spec)
    assert len(spec['data'])==2


def test_states_fiscal_filter_level_toggle_and_csv(frames,monkeypatch):
    from io import BytesIO
    from indiaeffect.ui import common
    captured=[]
    monkeypatch.setattr(common.st,'download_button',lambda *args,**kwargs:captured.append(kwargs))
    rendered=app('states')
    assert not rendered.exception and not rendered.error and len(rendered.get('plotly_chart'))==2
    assert any('Kerala' in element.value for element in rendered.info)
    payload=[item for item in captured if item['key']=='states_ranking_download'][-1]
    exported=pd.read_csv(BytesIO(payload['data']))
    assert set(exported.fiscal_year)=={'2025-26'} and len(exported)==2
    assert exported.gsdp_yoy_growth_pct.is_monotonic_decreasing
    assert 'Kerala' not in set(exported.state_name)
    rendered.selectbox[1].set_value('2024-25').run()
    rendered.radio[0].set_value('Constant-price level').run()
    exported=pd.read_csv(BytesIO([item for item in captured if item['key']=='states_ranking_download'][-1]['data']))
    assert set(exported.fiscal_year)=={'2024-25'} and len(exported)==3
    assert exported.gsdp_constant_price.is_monotonic_decreasing
    rendered.multiselect[0].set_value([1]).run()
    history=pd.read_csv(BytesIO([item for item in captured if item['key']=='states_history_download'][-1]['data']))
    assert set(history.state_code)=={1} and len(history)==3
    rendered.multiselect[0].set_value([]).run()
    assert rendered.info and len(rendered.get('plotly_chart'))==1


def test_state_annual_trends_preserve_missing_years_and_nulls(frames):
    from indiaeffect.ui.pages.states import trend_figure,ranked_data
    frame=frames['states']
    gapped=frame.loc[~(frame.state_code.eq(1)&frame.fiscal_year_start.eq(2024))]
    figure=trend_figure(gapped,[1,13],'gsdp_constant_price')
    assert len(figure.data[0].x)==3 and figure.data[0].y[1] is None
    assert figure.data[1].y[-1] is None
    assert all(trace.connectgaps is False for trace in figure.data)
    ranked=ranked_data(frame,'2025-26','gsdp_constant_price',1)
    assert len(ranked)==1 and ranked.iloc[0].state_name=='Tamil Nadu'
    with pytest.raises(ValueError):ranked_data(frame,'2025-26','unsafe_column',None)


def test_state_page_keeps_base_cohorts_separate(frames):
    other=frames['states'].copy().assign(base_year='2022-23',gsdp_constant_price=999)
    frames['states']=pd.concat([frames['states'],other],ignore_index=True)
    rendered=app('states')
    rendered.selectbox[0].set_value(('2022-23','Current','₹ Crore')).run()
    rendered.radio[0].set_value('Constant-price level').run()
    assert not rendered.exception and not rendered.error
    spec=json.loads(rendered.get('plotly_chart')[0].proto.spec)
    assert len(spec['data'])==1
    import base64
    import numpy as np
    values=spec['data'][0]['x']
    if isinstance(values,dict):values=np.frombuffer(base64.b64decode(values['bdata']),dtype=values['dtype']).tolist()
    assert values==[999,999,999]
    assert len(rendered.get('plotly_chart')[1].proto.spec)>0

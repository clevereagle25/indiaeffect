"""Annual state real GSDP comparisons, exclusively from the cached SQL view."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, csv_download, load_frame, safe_page, style_chart

METRICS = {"Real GSDP growth (YoY %)": "gsdp_yoy_growth_pct", "Constant-price level": "gsdp_constant_price"}


def ranked_data(frame: pd.DataFrame, fiscal_year: str, metric: str, limit: int | None) -> pd.DataFrame:
    """Sort eligible observations without treating missing values as zeros."""
    if metric not in METRICS.values():
        raise ValueError("Unsupported GSDP measure")
    ranked = frame.loc[frame['fiscal_year'].eq(fiscal_year)].dropna(subset=[metric])
    ranked = ranked.sort_values([metric,'state_name'],ascending=[False,True])
    return ranked.head(limit).copy() if limit is not None else ranked.copy()


def trend_figure(frame: pd.DataFrame, codes: list[int], metric: str) -> go.Figure:
    """Separate annual traces with explicit missing-year positions, never monthly fill."""
    figure = go.Figure()
    for index, code in enumerate(codes):
        group = frame.loc[frame['state_code'].eq(code)].sort_values('fiscal_year_start')
        if group.empty:
            continue
        years = range(int(group['fiscal_year_start'].min()),int(group['fiscal_year_start'].max())+1)
        values = group.set_index('fiscal_year_start')[metric].reindex(years)
        figure.add_trace(go.Scatter(x=[f'{year}-04-01' for year in years],
            y=[None if pd.isna(value) else float(value) for value in values],mode='lines+markers',
            customdata=[f'{year}-{(year+1)%100:02d}' for year in years],
            name=str(group.iloc[0]['state_name']),connectgaps=False,
            line=dict(color=COLORS[index%len(COLORS)]),
            hovertemplate='FY %{customdata}: %{y:.2f}<extra>%{fullData.name}</extra>'))
    return figure


@safe_page
def render() -> None:
    st.title("States & GSDP")
    st.caption("MoSPI annual constant-price state domestic product. Fiscal years run April–March; growth is calculated only from consecutive same-state/base levels.")
    frame = load_frame(queries.state_gsdp_analytics)
    if frame is None:
        return
    if frame.empty:
        st.info("No state GSDP data are available yet.")
        return
    bases = frame[['base_year','series_segment','unit']].drop_duplicates()
    choices = [tuple(row) for row in bases.itertuples(index=False,name=None)]
    basis = st.selectbox("Base / segment / unit",choices,format_func=lambda item:f"{item[0]} · {item[1]} · {item[2]}",key="states_basis")
    same_basis = frame.loc[frame['base_year'].eq(basis[0]) & frame['series_segment'].eq(basis[1]) & frame['unit'].eq(basis[2])]
    fiscal_year = st.selectbox("Fiscal year",sorted(same_basis['fiscal_year'].unique(),reverse=True),key="states_year")
    label = st.radio("Rank by",list(METRICS),horizontal=True,key="states_metric")
    metric = METRICS[label]
    scope = st.selectbox("Ranking coverage",["Top 10","All available States/UTs"],key="states_scope")
    year_rows = same_basis.loc[same_basis['fiscal_year'].eq(fiscal_year)]
    eligible = int(year_rows[metric].notna().sum())
    st.caption(f"FY {fiscal_year}: {eligible} eligible of {len(year_rows)} States/UTs in this dataset. Rankings cover available observations, not every Indian jurisdiction; ties share SQL rank.")
    missing = year_rows.loc[year_rows[metric].isna(),'state_name'].sort_values().tolist()
    if missing:
        st.info("Unavailable for this measure/year (not ranked or filled): "+", ".join(missing))
    ranked = ranked_data(same_basis,fiscal_year,metric,10 if scope=="Top 10" else None)
    csv_download(ranked,"indiaeffect_state_gsdp_ranking.csv","states_ranking_download",label="Download ranked CSV (published values)")
    unit = "Growth (YoY %)" if metric=='gsdp_yoy_growth_pct' else f"Constant-price GSDP ({basis[2]})"
    if ranked.empty:
        st.info("No eligible values for this year/measure. The first fiscal year has no prior-year growth comparator.")
    else:
        chart_rows = ranked.sort_values([metric,'state_name'],ascending=[True,False])
        figure = go.Figure(go.Bar(x=chart_rows[metric],y=chart_rows['state_name'],orientation='h',marker_color=COLORS[0]))
        figure.add_vline(x=0,line_color='gray',line_width=1)
        figure.update_xaxes(title_text=unit)
        figure = style_chart(figure,"State / UT")
        figure.update_layout(height=max(430,len(ranked)*26+120),margin=dict(l=180,r=20,t=50,b=40))
        st.plotly_chart(figure,key="states_ranking_chart",width="stretch")
    st.subheader("Historical multi-state comparison")
    labels = dict(zip(same_basis['state_code'],same_basis['state_name']))
    codes = sorted(labels,key=lambda code:labels[code])
    defaults = ranked['state_code'].head(5).tolist() or codes[:5]
    selected = st.multiselect("Compare States / UTs",codes,default=defaults,format_func=labels.get,key="states_comparison")
    history = same_basis.loc[same_basis['state_code'].isin(selected)].copy()
    csv_download(history,"indiaeffect_state_gsdp_history.csv","states_history_download",label="Download comparison history CSV")
    if selected:
        st.plotly_chart(style_chart(trend_figure(same_basis,selected,metric),unit),key="states_history_chart",width="stretch")
    else:
        st.info("Select at least one State/UT for historical comparison.")
    st.caption("Base years and segments remain separate. No interpolation, cross-base growth or carry-forward is used. State estimate/provisional flags are not supplied in the verified API; values may be revised. Geographic boundaries/definitions may change, so long-run comparisons require care.")
    st.caption("All-India GDP shares are provided in the CSV only when a unique national Final Estimates record matches the fiscal year, base, segment and unit. Other years remain blank; available state levels are never summed into a national denominator. Currently the verified comparator is FY 2022–23 only; different release vintages may limit comparability.")

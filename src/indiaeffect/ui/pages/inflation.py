"""Monthly CPI chart with separate traces for each source/base segment."""
from __future__ import annotations
from indiaeffect.analysis import tolerance_counts
import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, csv_download, date_filter, line_trace, load_frame, safe_page, series_labels, style_chart


@safe_page
def render() -> None:
    st.title("Inflation")
    st.caption("Published monthly CPI inflation and its complete 12-month rolling average.")
    frame = load_frame(queries.cpi_analytics)
    if frame is None:
        return
    if frame.empty:
        st.info("No CPI observations are available yet.")
        return
    labels = series_labels(frame)
    selected = st.multiselect("CPI series / base",list(labels),default=list(labels),format_func=labels.get,key="cpi_series")
    filtered = date_filter(frame,"observation_date","cpi")
    if filtered is None:
        return
    filtered = filtered.loc[filtered["series_code"].isin(selected)]
    if filtered.empty:
        st.info("Select a CPI series with observations in this date range.")
        return
    csv_download(filtered,"indiaeffect_cpi.csv","cpi_download")
    below, within, above = tolerance_counts(filtered["inflation_yoy_pct"])
    for column, label, value in zip(st.columns(3), ("Below 2%", "Within 2–6%", "Above 6%"), (below, within, above)):
        column.metric(label, value)
    st.caption("Counts are observed series-months in the active filters; overlapping bases count separately. The 2% and 6% boundaries are included in the band.")
    figure = go.Figure()
    figure.add_hrect(y0=2, y1=6, fillcolor="green", opacity=0.10, line_width=0, layer="below")
    figure.add_hline(y=4, line_dash="dash", line_color="gray", line_width=1)
    st.caption("RBI inflation reference: 2–6% tolerance band; dashed 4% midpoint target.")
    for index,code in enumerate(selected):
        group = filtered.loc[filtered["series_code"] == code]
        if group.empty:
            continue
        color = COLORS[index % len(COLORS)]
        chart_label = str(group.iloc[0]["base_year"])+" · "+str(group.iloc[0]["series_segment"]).title()
        line_trace(figure,group,"observation_date","inflation_yoy_pct",chart_label,color)
        line_trace(figure,group,"observation_date","rolling_12m_avg_pct",chart_label+" · 12m average",color,"dash")
    st.plotly_chart(style_chart(figure,"Inflation (%)"),key="cpi_chart",width="stretch")
    st.caption("Each base/segment is drawn separately. Missing months remain gaps. The rolling average is blank until 12 consecutive months are available.")
    st.info("Published inflation is unavailable for June–December 2013 and April–May 2020 in the verified historical series. No values are filled or linked across bases.")

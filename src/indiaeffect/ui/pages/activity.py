"""Official monthly IIP growth, with separate bases and sector classifications."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, csv_download, date_filter, line_trace, load_frame, safe_page, series_labels, style_chart


@safe_page
def render() -> None:
    st.title("Growth & Activity — IIP")
    st.caption("MoSPI published monthly General and sectoral IIP YoY growth; no derived cross-base growth.")
    frame = load_frame(queries.iip_analytics)
    if frame is None:
        return
    if frame.empty:
        st.info("No monthly IIP observations are available yet.")
        return
    labels = series_labels(frame)
    preferred = [code for code in labels if code.endswith("2022_23") and "_general_" in code]
    selected = st.multiselect("IIP sector / base", list(labels), default=preferred or list(labels)[:1], format_func=labels.get, key="iip_series")
    filtered = date_filter(frame, "observation_date", "iip")
    if filtered is None:
        return
    filtered = filtered.loc[filtered["series_code"].isin(selected)]
    csv_download(filtered, "indiaeffect_iip.csv", "iip_download")
    if filtered.empty:
        st.info("Select an IIP series with observations in this date range.")
        return
    figure = go.Figure()
    for index, (code, group) in enumerate(filtered.groupby("series_code", sort=False)):
        line_trace(figure, group, "observation_date", "iip_yoy_growth_pct", labels[code], COLORS[index % len(COLORS)])
    figure.add_hline(y=0, line_color="gray", line_width=1)
    st.plotly_chart(style_chart(figure, "IIP growth (YoY %)"), key="iip_chart", width="stretch")
    st.info("Bases remain independent: 2011–12 (Apr 2012–Mar 2026) and 2022–23 (from Apr 2023). Mining & Quarrying and Electricity & Gas Supply are the newer official classifications; no splicing or interpolation is applied. Published old-base growth is null in April 2021 for all four selected sectors; these values remain absent.")

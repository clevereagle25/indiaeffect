"""Descriptive monthly comparisons within a single CPI base and segment."""
from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.analysis import align_comparison, pearson
from indiaeffect.ui.common import csv_download, date_filter, load_frame, safe_page, style_chart


@safe_page
def render() -> None:
    st.title("Macro Correlations & Lags")
    st.caption("Correlation does not imply causation. These descriptive comparisons do not estimate policy effects.")
    frame = load_frame(queries.monetary_monthly)
    if frame is None:
        return
    if frame.empty or frame["cpi_series_code"].dropna().empty:
        st.info("No overlapping monthly CPI data are available yet.")
        return
    metadata = frame.dropna(subset=["cpi_series_code"])[["cpi_series_code", "cpi_base_year", "cpi_series_segment"]].drop_duplicates()
    labels = {row.cpi_series_code: f"CPI {row.cpi_base_year} · {row.cpi_series_segment}" for row in metadata.itertuples()}
    series = st.selectbox("CPI base / segment", list(labels), format_func=labels.get, key="correlation_basis")
    selected = frame.loc[frame["cpi_series_code"].eq(series)]
    filtered = date_filter(selected, "month_start", "correlation")
    if filtered is None:
        return
    choices = {"Repo rate → CPI (policy lag)": "repo_rate_pct", "USD/INR monthly average vs CPI": "usd_inr_monthly_avg", "USD/INR YoY % change vs CPI": "usd_inr_yoy_pct"}
    comparison = st.selectbox("Comparison", list(choices), key="correlation_comparison")
    predictor = choices[comparison]
    lag = st.slider("Policy lag (months)", 0, 12, 0, key="correlation_lag") if predictor == "repo_rate_pct" else 0
    st.caption("Lag L pairs repo in month t−L with CPI in month t. Both months must be inside the selected range and CPI segment. Missing months are never filled.")
    aligned = align_comparison(filtered, series, predictor, lag)
    result = pearson(aligned, predictor)
    left, right = st.columns(2)
    left.metric("Pearson r", "—" if result is None else f"{result:.3f}")
    right.metric("Paired months (n)", len(aligned))
    csv_download(aligned, "indiaeffect_correlations.csv", "correlation_download")
    if aligned.empty:
        st.info("No matching observations for this comparison and lag.")
        return
    if result is None:
        st.info("Pearson r requires at least three finite pairs and variation in both series.")
    figure = go.Figure(go.Scatter(x=aligned[predictor], y=aligned["cpi_inflation_yoy_pct"], mode="markers", name=labels[series], customdata=aligned[["month_start", "predictor_month"]].astype(str), hovertemplate="CPI month: %{customdata[0]}<br>Comparison month: %{customdata[1]}<br>x: %{x:.2f}<br>CPI: %{y:.2f}%<extra></extra>"))
    figure.update_xaxes(title_text=predictor.replace("_", " "))
    st.plotly_chart(style_chart(figure, "CPI inflation YoY (%)"), key="correlation_chart", width="stretch")
    st.caption("Results depend on the sample window, trends and serial dependence. No statistical significance or causal conclusion is implied.")

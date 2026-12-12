"""Monthly policy rates and FX using only the aligned SQL-view fields."""
from __future__ import annotations
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, csv_download, date_filter, line_trace, load_frame, safe_page, style_chart


def export_data(frame: pd.DataFrame, basis: str) -> pd.DataFrame:
    """Retain displayed repo/FX months, with only the selected CPI-derived fields."""
    if basis == "All bases separately":
        return frame.sort_values("month_start").copy()
    export = frame.assign(_basis_match=frame["cpi_series_code"].eq(basis))
    export = export.sort_values("_basis_match",ascending=False).drop_duplicates("month_start").copy()
    columns = [column for column in ("cpi_series_code","cpi_base_year","cpi_series_segment","cpi_source",
               "cpi_inflation_yoy_pct","real_policy_rate_pct") if column in export]
    export.loc[~export["_basis_match"],columns] = None
    return export.drop(columns="_basis_match").sort_values("month_start")


@safe_page
def render() -> None:
    st.title("Monetary & FX")
    st.caption("Policy rates, inflation-adjusted policy rates and the rupee against the dollar.")
    frame = load_frame(queries.monetary_monthly)
    if frame is None:
        return
    if frame.empty:
        st.info("No monthly monetary or FX observations are available yet.")
        return
    codes = list(frame["cpi_series_code"].dropna().unique())
    labels = {str(row.cpi_series_code): f"CPI {row.cpi_base_year} · {str(row.cpi_series_segment).title()}"
              for row in frame.dropna(subset=["cpi_series_code"])[["cpi_series_code","cpi_base_year","cpi_series_segment"]].drop_duplicates().itertuples()}
    basis = st.selectbox("CPI basis for the real policy rate",["All bases separately",*codes],
                         format_func=lambda code: labels.get(code,code),key="monetary_basis")
    filtered = date_filter(frame,"month_start","monetary")
    if filtered is None:
        return
    csv_download(export_data(filtered,basis),"indiaeffect_monetary_fx.csv","monetary_download")
    monthly = filtered.drop_duplicates("month_start").sort_values("month_start")
    figure = go.Figure()
    line_trace(figure,monthly,"month_start","repo_rate_pct","Repo · last published in month",COLORS[0])
    st.subheader("Policy rates")
    st.caption("Repo data tracks the latest official BIS release, not a live RBI DBIE scrape. Very recent RBI policy announcements may appear with an upstream publication lag.")
    st.plotly_chart(style_chart(figure,"Rate (%)"),key="policy_chart",width="stretch")
    st.caption("Real policy rate = monthly last-published repo rate minus same-month CPI inflation. This is an approximate ex-post measure; missing overlaps stay blank.")
    st.subheader("Real policy rate")
    figure = go.Figure()
    for index,code in enumerate(codes):
        if basis != "All bases separately" and basis != code:
            continue
        group = filtered.loc[filtered["cpi_series_code"] == code]
        if not group.empty:
            line_trace(figure,group,"month_start","real_policy_rate_pct","Real policy · "+labels.get(code,str(code)),COLORS[(index+1)%len(COLORS)])
    figure.add_hline(y=0, line_dash="dash", line_color="gray", line_width=1)
    st.plotly_chart(style_chart(figure,"Real rate (%)"),key="real_policy_chart",width="stretch")
    st.caption("Above zero: positive / tighter real-rate regime. Below zero: negative / accommodative real-rate regime. This descriptive ex-post measure alone does not establish the overall policy stance.")
    real = filtered.loc[filtered["cpi_series_code"].notna() & filtered["real_policy_rate_pct"].notna()].copy()
    if basis != "All bases separately":
        real = real.loc[real["cpi_series_code"].eq(basis)]
    csv_download(real,"indiaeffect_real_policy_rate.csv","real_policy_download",label="Download real policy rate CSV")
    left,right = st.columns(2)
    with left:
        st.subheader("USD / INR")
        fx = go.Figure()
        line_trace(fx,monthly,"month_start","usd_inr_monthly_avg","Monthly average",COLORS[1])
        st.plotly_chart(style_chart(fx,"INR per USD"),key="fx_chart",width="stretch")
    with right:
        st.subheader("Rupee movement, year on year")
        yoy = go.Figure()
        line_trace(yoy,monthly,"month_start","usd_inr_yoy_pct","USD/INR YoY change",COLORS[2])
        st.plotly_chart(style_chart(yoy,"Change (%)"),key="fx_yoy_chart",width="stretch")
    st.subheader("10Y bond yield & term spread")
    bond = go.Figure()
    line_trace(bond,monthly,"month_start","bond_10y_yield_pct","10Y yield · OECD via FRED",COLORS[0])
    line_trace(bond,monthly,"month_start","bond_10y_minus_repo_pp","10Y − repo spread (pp)",COLORS[2])
    bond.add_hline(y=0,line_dash="dash",line_color="gray",line_width=1)
    st.plotly_chart(style_chart(bond,"Yield (%) / spread (pp)"),key="bond_chart",width="stretch")
    bond_columns = ["month_start","bond_10y_yield_pct","bond_10y_minus_repo_pp","bond_source","bond_last_updated_at","repo_rate_pct","repo_observation_date"]
    csv_download(monthly[bond_columns],"indiaeffect_bond_spread.csv","bond_download",label="Download bond yield & spread CSV")
    st.caption("Published monthly 10Y yield minus the last published repo observation in the same month; differing within-month conventions mean this is an approximate term spread. Missing matches remain blank; neither series is carried forward.")
    st.caption("FX averages use published daily observations only. Positive USD/INR growth means more rupees per dollar. Repo: BIS/RBI. FX: Federal Reserve H.10 via FRED.")
    st.warning("Months may be partial, especially the current month or the final month of a stale feed. Check the coverage dates and Pipeline Health before comparing periods.")
    with st.expander("Monthly coverage"):
        st.dataframe(monthly[["month_start","repo_observation_date","repo_observation_count","fx_last_observation_date","fx_observation_count","is_current_month"]],hide_index=True,width="stretch")

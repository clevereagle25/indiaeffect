"""Current KPI snapshot with explicit provenance and pipeline freshness."""
import pandas as pd
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import load_frame, safe_page, warnings_for

PREFERRED = [
    ("CPI inflation", "cpi_inflation_yoy_base_2024_current", "cpi_inflation_"),
    ("GDP growth", "gdp_growth_yoy_mospi_base_2022_23", "gdp_growth_"),
    ("Repo rate", "rbi_repo_rate", "rbi_repo_rate"),
    ("USD / INR", "usd_inr", "usd_inr"),
]


def freshness_banner(health: pd.DataFrame) -> None:
    if health.empty:
        st.warning("No pipeline run history is available yet.")
        return
    attention = []
    now = pd.Timestamp.now(tz="UTC")
    for row in health.itertuples():
        last = pd.to_datetime(row.last_successful_run_at,utc=True)
        if row.latest_run_status != "success" or pd.isna(last) or now-last > pd.Timedelta(hours=24) or warnings_for(row.warnings):
            attention.append(str(row.dataset).upper())
    if attention:
        st.warning("Coverage or freshness needs attention: " + ", ".join(attention) + ". See Pipeline Health for details.")
    else:
        st.success("All datasets completed successfully within 24 hours, with no recorded source warnings.")


@safe_page
def render() -> None:
    st.title("India, in indicators")
    st.caption("A snapshot of inflation, growth, monetary policy and the rupee.")
    frame = load_frame(queries.latest_kpis)
    health = load_frame(queries.pipeline_health)
    if health is not None:
        freshness_banner(health)
    if frame is None:
        return
    if frame.empty:
        st.info("No economic observations are available yet. Run the ingestion pipeline to populate the dashboard.")
        return
    for column,(label,preferred,prefix) in zip(st.columns(4),PREFERRED):
        with column:
            selected = frame.loc[frame["series_code"] == preferred]
            if selected.empty:
                selected = frame.loc[frame["series_code"].str.startswith(prefix)].sort_values("observation_date",ascending=False)
            if selected.empty:
                st.metric(label,"—")
                st.caption("No observation available")
                continue
            row = selected.iloc[0]
            is_fx = row["series_code"] == "usd_inr"
            value = "—" if pd.isna(row["latest_value"]) else (f"₹{float(row['latest_value']):.2f}" if is_fx else f"{float(row['latest_value']):.2f}%")
            delta = None if pd.isna(row["period_over_period_change"]) else f"{float(row['period_over_period_change']):+.2f} {'INR/USD' if is_fx else 'pp'}"
            st.metric(label,value,delta=delta,delta_color="off")
            st.caption(f"As of {pd.Timestamp(row['observation_date']):%d %b %Y} · {row['source']}")
            st.caption(str(row["name"]))
    st.caption("Deltas compare the prior published period. pp = percentage points. GDP values are year-on-year growth; base and provider are preserved.")
    with st.expander("Latest observations across all series"):
        st.dataframe(frame[["name","latest_value","unit","observation_date","source"]],hide_index=True,width="stretch")

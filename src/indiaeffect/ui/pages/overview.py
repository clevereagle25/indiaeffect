"""Current KPI snapshot with explicit provenance and pipeline freshness."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import COLORS, line_trace, load_frame, safe_page, style_chart

PREFERRED = [
    ("CPI inflation", "cpi_inflation_yoy_base_2024_current", "cpi_inflation_"),
    ("GDP growth", "gdp_growth_yoy_mospi_base_2022_23", "gdp_growth_"),
    ("Repo rate", "rbi_repo_rate", "rbi_repo_rate"),
    ("USD / INR", "usd_inr", "usd_inr"),
]


def freshness_banner(health: pd.DataFrame) -> None:
    if health.empty:
        st.info("No pipeline run history is available yet.")
        return
    failed, overdue = [], []
    now = pd.Timestamp.now(tz="UTC")
    for row in health.itertuples():
        last = pd.to_datetime(row.last_successful_run_at, utc=True, errors="coerce")
        if row.latest_run_status == "failed":
            failed.append(str(row.dataset).upper())
        if pd.isna(last) or now-last > pd.Timedelta(days=6):
            overdue.append(str(row.dataset).upper())
    missing = {"cpi", "gdp", "repo", "fx", "bond", "cpi_components", "iip", "gsdp"} - set(health["dataset"].str.lower())
    overdue.extend(sorted(name.upper() for name in missing))
    if failed:
        message = "Latest pipeline attempt failed: " + ", ".join(failed) + "."
        if overdue:
            message += " Scheduled refresh overdue: " + ", ".join(overdue) + "."
        st.error(message + " See Pipeline Health for details.")
    elif overdue:
        st.warning("Scheduled refresh overdue: " + ", ".join(overdue) + ". See Pipeline Health for details.")
    else:
        st.success("Scheduled refreshes are on track. Source coverage details are in Pipeline Health.")


def recent_trend(frame: pd.DataFrame, date_column: str,
                 as_of: pd.Timestamp | None = None) -> pd.DataFrame:
    """Presentation-only five-calendar-year window anchored to today, not stale data."""
    if frame.empty:
        return frame.copy()
    today = as_of if as_of is not None else pd.Timestamp.now(tz="Asia/Kolkata")
    today = pd.Timestamp(today).tz_localize(None).normalize()
    dates = pd.to_datetime(frame[date_column])
    return frame.loc[(dates >= today-pd.DateOffset(years=5)) & (dates <= today)].copy()


def render_trends() -> None:
    # These are the same cache-backed calls used by the detail pages. All pages
    # together still require only one initial SELECT per approved view.
    cpi = load_frame(queries.cpi_analytics)
    gdp = load_frame(queries.gdp_analytics)
    monetary = load_frame(queries.monetary_monthly)
    st.subheader("Five-year trends")
    top = st.columns(2)
    bottom = st.columns(2)
    with top[0]:
        st.markdown("**CPI inflation**")
        figure = go.Figure()
        if cpi is not None:
            recent = recent_trend(cpi, "observation_date")
            for index,(code, group) in enumerate(() if recent.empty else recent.groupby("series_code", sort=False)):
                label = f"{group.iloc[0]['base_year']} · {str(group.iloc[0]['series_segment']).title()}"
                line_trace(figure,group,"observation_date","inflation_yoy_pct",label,COLORS[index % len(COLORS)])
        if not figure.data:
            st.caption("No CPI observations in the last five years.")
        st.plotly_chart(style_chart(figure,"Inflation (YoY %)"),key="overview_cpi",width="stretch")
    with top[1]:
        st.markdown("**GDP growth**")
        figure = go.Figure()
        if gdp is not None:
            recent = recent_trend(gdp, "observation_date")
            for index,(code, group) in enumerate(() if recent.empty else recent.groupby("series_code", sort=False)):
                label = "FRED reference" if group.iloc[0]["series_kind"] == "fred_reference" else "MoSPI · " + str(group.iloc[0]["base_year"])
                figure.add_trace(go.Bar(x=group["observation_date"],y=group["gdp_yoy_growth_pct"],
                                       name=label,marker_color=COLORS[index % len(COLORS)]))
        if not figure.data:
            st.caption("No GDP observations in the last five years.")
        st.plotly_chart(style_chart(figure,"GDP growth (YoY %)"),key="overview_gdp",width="stretch")
    monthly = None
    if monetary is not None and not monetary.empty:
        monthly = recent_trend(monetary, "month_start").drop_duplicates("month_start")
    for column,title,value,unit,key,color in (
        (bottom[0],"RBI repo rate","repo_rate_pct","Rate (%)","overview_repo",COLORS[0]),
        (bottom[1],"USD / INR","usd_inr_monthly_avg","INR per USD","overview_fx",COLORS[1]),
    ):
        with column:
            st.markdown(f"**{title}**")
            figure = go.Figure()
            if monthly is not None and not monthly.empty:
                line_trace(figure,monthly,"month_start",value,title,color)
            if not figure.data:
                st.caption("No observations in the last five years.")
            st.plotly_chart(style_chart(figure,unit),key=key,width="stretch")
    st.caption("Last five calendar years. CPI bases and GDP sources remain separate. Repo uses the last published monthly observation; FX uses monthly averages. Gaps are not filled.")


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
    render_trends()
    with st.expander("Latest observations across all series"):
        latest = frame.sort_values(["observation_date", "name", "series_code"],
                                   ascending=[False, True, True], na_position="last")
        st.dataframe(latest[["name","latest_value","unit","observation_date","source"]],hide_index=True,width="stretch")

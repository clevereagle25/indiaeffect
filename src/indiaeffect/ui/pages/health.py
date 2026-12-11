"""Pipeline status and persisted source-quality/freshness warnings."""
import pandas as pd
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import display_time, load_frame, safe_page, warnings_for
from indiaeffect.ui.alerts import source_notice


@safe_page
def render() -> None:
    st.title("Pipeline Health")
    st.caption("Latest attempt, most recent successful refresh and source coverage warnings.")
    frame = load_frame(queries.pipeline_health)
    if frame is None:
        return
    if frame.empty:
        st.info("No pipeline runs have been recorded yet.")
        return
    display = frame[["dataset","latest_run_status","latest_run_started_at","last_successful_run_at","rows_processed","duration_seconds"]].copy()
    display["dataset"] = display["dataset"].str.upper()
    display["duration_seconds"] = display["duration_seconds"].map(lambda value: "—" if value is None or pd.isna(value) else f"{float(value):.1f} s")
    for column in ("latest_run_started_at","last_successful_run_at"):
        display[column] = display[column].map(lambda value: display_time(value,compact=True))
    display = display.rename(columns={"dataset":"Dataset","latest_run_status":"Status","latest_run_started_at":"Last Run (IST)","last_successful_run_at":"Last Success (IST)","rows_processed":"Rows","duration_seconds":"Duration"})
    st.dataframe(display,hide_index=True,width="stretch")
    for row in frame.itertuples():
        if row.latest_run_status == "failed":
            st.error(f"{str(row.dataset).upper()}: the latest attempt failed. The previous successful observations remain available.")
        elif row.latest_run_status == "running":
            st.info(f"{str(row.dataset).upper()}: an attempt is running. Its duration will appear when it finishes.")
        for warning in warnings_for(row.warnings):
            notice = source_notice(str(row.dataset),warning)
            if notice is not None:
                level,message = notice
                renderer = st.info if level == "info" else st.warning
                renderer(f"{str(row.dataset).upper()} · {message}")
    st.caption("Run completion and economic-data freshness are different. A successful load can still contain a stale upstream feed or documented historical gaps. Results are cached for up to one hour.")

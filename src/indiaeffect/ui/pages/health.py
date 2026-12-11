"""Pipeline status and persisted source-quality/freshness warnings."""
import streamlit as st
from indiaeffect import queries
from indiaeffect.ui.common import display_time, load_frame, safe_page, warnings_for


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
    display = frame[["dataset","latest_run_status","latest_run_started_at","last_successful_run_at","rows_processed","rows_loaded","duration_seconds"]].copy()
    for column in ("latest_run_started_at","last_successful_run_at"):
        display[column] = display[column].map(display_time)
    display = display.rename(columns={"dataset":"Dataset","latest_run_status":"Latest status","latest_run_started_at":"Last attempt (IST)","last_successful_run_at":"Last success (IST)","rows_processed":"Rows processed","rows_loaded":"Rows inserted / changed","duration_seconds":"Duration (s)"})
    st.dataframe(display,hide_index=True,width="stretch")
    for row in frame.itertuples():
        if row.latest_run_status == "failed":
            st.error(f"{str(row.dataset).upper()}: the latest attempt failed. The previous successful observations remain available.")
        elif row.latest_run_status == "running":
            st.info(f"{str(row.dataset).upper()}: an attempt is running. Its duration will appear when it finishes.")
        for warning in warnings_for(row.warnings):
            st.warning(f"{str(row.dataset).upper()} · {warning}")
    st.caption("Run completion and economic-data freshness are different. A successful load can still contain a stale upstream feed or documented historical gaps. Results are cached for up to one hour.")

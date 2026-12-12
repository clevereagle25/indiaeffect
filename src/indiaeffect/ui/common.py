"""Safe rendering, chart styling and presentation-only filters."""
import logging
import re
from functools import wraps
from typing import Callable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from indiaeffect.queries import DashboardDataError, PUBLIC_ERROR

logger = logging.getLogger(__name__)
COLORS = ["#c26b36", "#237c80", "#5a66a3", "#a44968"]


def safe_page(function: Callable) -> Callable:
    @wraps(function)
    def wrapped() -> None:
        try:
            function()
        except Exception as error:
            logger.error("Dashboard rendering failed (%s)", type(error).__name__)
            st.error(PUBLIC_ERROR)
    return wrapped


def load_frame(fetcher: Callable[[], pd.DataFrame]) -> pd.DataFrame | None:
    try:
        return fetcher()
    except DashboardDataError as error:
        st.error(str(error))
        return None


def date_filter(frame: pd.DataFrame, column: str, key: str) -> pd.DataFrame | None:
    dates = pd.to_datetime(frame[column], errors="coerce")
    if dates.isna().any():
        st.warning("Some observation dates are unavailable; this chart cannot be displayed.")
        return None
    start, end = dates.min().date(), dates.max().date()
    selected = st.date_input("Date range", value=(start, end), min_value=start, max_value=end,
                             format="YYYY-MM-DD", key=f"{key}_dates")
    if not isinstance(selected, (tuple, list)) or len(selected) != 2:
        st.info("Choose both a start date and an end date.")
        return None
    filtered = frame.loc[(dates.dt.date >= selected[0]) & (dates.dt.date <= selected[1])].copy()
    if filtered.empty:
        st.info("No observations in the selected date range.")
        return None
    return filtered


def style_chart(figure: go.Figure, y_title: str) -> go.Figure:
    figure.update_layout(template="plotly_white", height=430, margin=dict(l=12,r=12,t=85,b=12),
                         yaxis_title=y_title, xaxis_title=None, hovermode="x unified",
                         legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(size=11)),
                         paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    figure.update_xaxes(showgrid=False)
    return figure


def line_trace(figure: go.Figure, frame: pd.DataFrame, date_column: str, value_column: str,
               name: str, color: str, dash: str = "solid") -> None:
    data = frame[[date_column,value_column]].copy()
    data[date_column] = pd.to_datetime(data[date_column])
    data = data.sort_values(date_column).set_index(date_column)
    # Insert null positions solely for drawing breaks, never as imputed values.
    data = data.reindex(pd.date_range(data.index.min(),data.index.max(),freq="MS"))
    values = [None if pd.isna(v) else float(v) for v in data[value_column]]
    figure.add_trace(go.Scatter(x=data.index, y=values, name=name, mode="lines+markers",
                               connectgaps=False, line=dict(color=color,dash=dash,width=2),
                               marker=dict(size=3), hovertemplate="%{y:.2f}<extra>%{fullData.name}</extra>"))


def series_labels(frame: pd.DataFrame) -> dict[str, str]:
    return {str(row.series_code): str(row.name) for row in frame[["series_code","name"]].drop_duplicates().itertuples()}


def safe_warning(value: object) -> str:
    message = str(value)
    message = re.sub(r"[a-zA-Z][a-zA-Z0-9+.-]*://[^\s]+", "[redacted URL]", message)
    return re.sub(r"(?i)(password|api_key|token|secret)\s*[:=]\s*[^\s,;]+", r"\1=[redacted]", message)


def warnings_for(value: object) -> list[str]:
    return [safe_warning(item) for item in value] if isinstance(value,(list,tuple)) else []


def display_time(value: object, compact: bool = False) -> str:
    if pd.isna(value):
        return "—"
    return pd.Timestamp(value).tz_convert("Asia/Kolkata").strftime("%d %b %y %H:%M" if compact else "%d %b %Y, %H:%M IST")


def csv_download(frame: pd.DataFrame, filename: str, key: str, label: str = "Download filtered CSV") -> None:
    """Export only the already-filtered view rows; no extra data access or rerun."""
    st.download_button(label, data=frame.to_csv(index=False).encode("utf-8"),
                       file_name=filename, mime="text/csv", key=key, on_click="ignore")

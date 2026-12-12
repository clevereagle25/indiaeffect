"""Read-only, cached access to the approved PostgreSQL analytics views."""
import hashlib
import logging
import os
from datetime import date
from pathlib import Path
from typing import Any, Mapping

import pandas as pd
import streamlit as st
from dotenv import dotenv_values
from sqlalchemy import Engine, text

from indiaeffect.config import Settings
from indiaeffect.db import build_engine
from indiaeffect.paths import PROJECT_ROOT

logger = logging.getLogger(__name__)
VIEW_SPECS = {
    "latest": ("vw_latest_kpis", "observation_date", "series_code"),
    "cpi": ("vw_cpi_analytics", "observation_date", "series_code"),
    "gdp": ("vw_gdp_analytics", "observation_date", "series_code"),
    "monetary": ("vw_monetary_monthly", "month_start", "cpi_series_code"),
    "components": ("vw_cpi_components", "observation_date", "series_code"),
    "iip": ("vw_iip_analytics", "observation_date", "series_code"),
    "states": ("vw_state_gsdp_analytics", "fiscal_year_date", "state_name"),
    "health": ("vw_pipeline_health", None, None),
}
PUBLIC_ERROR = "Data is temporarily unavailable. Please try again later or contact the dashboard maintainer."


class DashboardDataError(RuntimeError):
    """Safe public error with no credentials or provider/driver exception details."""


def dashboard_database_url(env_file: Path = PROJECT_ROOT / ".env", secrets: Mapping[str, Any] | None = None) -> str:
    """Precedence: exported environment, repository .env, then top-level st.secrets."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        url = str(dotenv_values(env_file).get("DATABASE_URL") or "").strip()
    if not url:
        try:
            url = str((st.secrets if secrets is None else secrets).get("DATABASE_URL", "")).strip()
        except FileNotFoundError:
            url = ""
    if not url:
        raise DashboardDataError("Dashboard database is not configured. The maintainer must set DATABASE_URL.")
    return url


def build_query(view: str, series_code: str | None = None, start_date: date | None = None,
                end_date: date | None = None) -> tuple[Any, dict[str, Any]]:
    if view not in VIEW_SPECS:
        raise ValueError("Unknown analytics view")
    name, date_column, series_column = VIEW_SPECS[view]
    if start_date and end_date and start_date > end_date:
        raise ValueError("Date range is reversed")
    clauses, params = [], {}
    if series_code is not None:
        if series_column is None:
            raise ValueError("This view has no series filter")
        clauses.append(f"{series_column} = :series_code")
        params["series_code"] = series_code
    for operator, key, value in ((">=", "start_date", start_date), ("<=", "end_date", end_date)):
        if value is not None:
            if date_column is None:
                raise ValueError("This view has no date filter")
            clauses.append(f"{date_column} {operator} :{key}")
            params[key] = value
    # Identifiers come exclusively from the fixed registry above. Values are bound.
    sql = f"SELECT * FROM public.{name}"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY " + (f"{date_column}, {series_column}" if date_column else "dataset")
    return text(sql), params


@st.cache_resource(show_spinner=False)
def _engine(database_key: str, _database_url: str) -> Engine:
    return build_engine(Settings(_database_url))


@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def _read_view(view: str, database_key: str, series_code: str | None,
               start_date: date | None, end_date: date | None, _database_url: str) -> pd.DataFrame:
    try:
        statement, params = build_query(view, series_code, start_date, end_date)
        with _engine(database_key, _database_url).connect() as connection:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            return pd.read_sql_query(statement, connection, params=params)
    except Exception as error:
        logger.error("Dashboard view read failed (%s)", type(error).__name__)
        raise DashboardDataError(PUBLIC_ERROR) from None


def fetch_view(view: str, series_code: str | None = None, start_date: date | None = None,
               end_date: date | None = None) -> pd.DataFrame:
    try:
        url = dashboard_database_url()
        # URL is neither rendered nor used as a readable cache key. A changed URL
        # creates a new namespace; underscore exclusion never mixes two databases.
        database_key = hashlib.sha256(url.encode()).hexdigest()
        return _read_view(view, database_key, series_code, start_date, end_date, url)
    except DashboardDataError:
        raise
    except Exception as error:
        logger.error("Dashboard configuration failed (%s)", type(error).__name__)
        raise DashboardDataError(PUBLIC_ERROR) from None


def latest_kpis() -> pd.DataFrame:
    return fetch_view("latest")


def cpi_analytics() -> pd.DataFrame:
    return fetch_view("cpi")


def gdp_analytics() -> pd.DataFrame:
    return fetch_view("gdp")


def monetary_monthly() -> pd.DataFrame:
    return fetch_view("monetary")


def pipeline_health() -> pd.DataFrame:
    return fetch_view("health")


def cpi_components() -> pd.DataFrame:
    return fetch_view("components")


def iip_analytics() -> pd.DataFrame:
    return fetch_view("iip")


def state_gsdp_analytics() -> pd.DataFrame:
    return fetch_view("states")

"""Calendar-aligned descriptive analysis of cached monthly view observations."""
from __future__ import annotations

import math
import numpy as np
import pandas as pd


def tolerance_counts(values: pd.Series) -> tuple[int, int, int]:
    """Count finite series-month observations; boundaries 2 and 6 are inclusive."""
    values = pd.to_numeric(values, errors="coerce")
    values = values[np.isfinite(values)]
    return int((values < 2).sum()), int(values.between(2, 6).sum()), int((values > 6).sum())


def align_comparison(frame: pd.DataFrame, series: str, predictor: str, lag: int = 0) -> pd.DataFrame:
    """Match predictor at t-lag to CPI at t within the supplied filtered segment.

    Exact calendar joins retain missing months as missing, never shift by row or
    borrow observations outside the selected CPI segment/date window.
    """
    if predictor not in {"repo_rate_pct", "usd_inr_monthly_avg", "usd_inr_yoy_pct"}:
        raise ValueError("Unsupported comparison")
    if not 0 <= lag <= 12 or (predictor != "repo_rate_pct" and lag != 0):
        raise ValueError("Invalid policy lag")
    selected = frame.loc[frame["cpi_series_code"].eq(series)].copy()
    selected["month_start"] = pd.to_datetime(selected["month_start"])
    if selected["month_start"].duplicated().any():
        raise ValueError("Duplicate monthly observations in selected CPI series")
    columns = ["month_start", "cpi_series_code", "cpi_base_year", "cpi_series_segment", "cpi_inflation_yoy_pct"]
    outcomes = selected[columns]
    predictors = selected[["month_start", predictor]].rename(columns={"month_start": "predictor_month"})
    predictors["month_start"] = predictors["predictor_month"] + pd.DateOffset(months=lag)
    aligned = outcomes.merge(predictors, on="month_start", how="inner", validate="one_to_one")
    for column in (predictor, "cpi_inflation_yoy_pct"):
        aligned[column] = pd.to_numeric(aligned[column], errors="coerce")
    aligned = aligned.loc[np.isfinite(aligned[predictor]) & np.isfinite(aligned["cpi_inflation_yoy_pct"])].copy()
    aligned["policy_lag_months"] = lag
    return aligned.sort_values("month_start").reset_index(drop=True)


def pearson(frame: pd.DataFrame, predictor: str) -> float | None:
    """Return undefined for fewer than three pairs or constant observations."""
    if len(frame) < 3 or frame[predictor].nunique() < 2 or frame["cpi_inflation_yoy_pct"].nunique() < 2:
        return None
    result = float(frame[predictor].corr(frame["cpi_inflation_yoy_pct"]))
    return result if math.isfinite(result) else None

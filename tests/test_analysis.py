"""Finite observations, calendar lag matching and base isolation."""
from __future__ import annotations

import pandas as pd
import pytest
from indiaeffect.analysis import align_comparison, pearson, tolerance_counts


def sample() -> pd.DataFrame:
    return pd.DataFrame({"month_start": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-04-01", "2024-05-01"]), "cpi_series_code": "old", "cpi_base_year": "2012", "cpi_series_segment": "current", "cpi_inflation_yoy_pct": [2., 4., 6., 8.], "repo_rate_pct": [1., 2., 3., 4.], "usd_inr_monthly_avg": [60., 61., 62., 63.], "usd_inr_yoy_pct": [None, 1., 2., 3.]})


def test_band_inclusive_boundaries_and_nonfinite():
    assert tolerance_counts(pd.Series([1.9, 2, 4, 6, 6.1, None, float("inf")])) == (1, 3, 1)


def test_calendar_lag_does_not_bridge_missing_months_or_bases():
    frame = sample()
    other = frame.copy().assign(cpi_series_code="new", cpi_base_year="2024", repo_rate_pct=99)
    aligned = align_comparison(pd.concat([frame, other]), "old", "repo_rate_pct", 1)
    assert aligned.month_start.dt.month.tolist() == [2, 5]
    assert aligned.repo_rate_pct.tolist() == [1, 3]
    assert set(aligned.cpi_base_year) == {"2012"}
    assert align_comparison(frame.iloc[1:], "old", "repo_rate_pct", 1).month_start.dt.month.tolist() == [5]
    assert align_comparison(frame, "old", "repo_rate_pct", 12).empty


@pytest.mark.parametrize("predictor", ["repo_rate_pct", "usd_inr_monthly_avg", "usd_inr_yoy_pct"])
def test_pearson_and_pairwise_missing(predictor):
    aligned = align_comparison(sample(), "old", predictor)
    assert len(aligned) == (3 if predictor == "usd_inr_yoy_pct" else 4)
    assert pearson(aligned, predictor) == pytest.approx(1)
    assert pearson(aligned.iloc[:2], predictor) is None
    assert pearson(aligned.assign(**{predictor: 1}), predictor) is None


def test_invalid_comparisons_and_duplicate_keys():
    with pytest.raises(ValueError):
        align_comparison(pd.concat([sample(), sample()]), "old", "repo_rate_pct")
    for predictor, lag in [("bad", 0), ("repo_rate_pct", 13), ("usd_inr_yoy_pct", 1)]:
        with pytest.raises(ValueError):
            align_comparison(sample(), "old", predictor, lag)

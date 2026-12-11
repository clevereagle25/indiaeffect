# SQL analytics contract

Apply the views with the existing setup command:

```sh
.venv/bin/python scripts/apply_schema.py
```

Default setup applies `01_schema.sql`, `02_pipeline_logging.sql`, then
`03_analytics_views.sql`, atomically. All five views use `CREATE OR REPLACE VIEW`.
The schema runner checks that each view can be queried before committing. Relative
`--schema-file sql/01_schema.sql` also applies the numbered migrations; another
explicit custom SQL file is applied alone. These are ordinary PostgreSQL views,
so results reflect committed data without materialized-view refreshes.

Views bind to tables in the schema where they are created. Normal application
setup uses `public`; tests use a transaction-local disposable schema. SQL consumers
should parameterize filters and explicitly order results; no view promises row order.

## View definitions

| View | Grain | Important columns / meaning |
|---|---|---|
| `vw_latest_kpis` | One latest observation per stored series | `series_code`, `observation_date`, `latest_value`, `previous_observation_date`, `previous_period_value`, `period_over_period_change`, `source`, `unit` |
| `vw_cpi_analytics` | One month per CPI series | `base_year`, `series_segment`, `inflation_yoy_pct`, `previous_year_inflation_pct`, `inflation_yoy_change_pp`, `rolling_12m_avg_pct`, `rolling_observation_count` |
| `vw_gdp_analytics` | One calendar quarter per GDP series | `base_year`, `series_kind`, `gdp_yoy_growth_pct`, `previous_quarter_growth_pct`, `growth_change_pp`, calendar year/quarter and source |
| `vw_monetary_monthly` | One month per overlapping CPI series, or one row with null CPI when none exists | Last published monthly repo, average published daily USD/INR, FX YoY %, CPI identity/value, real policy rate, dates and counts |
| `vw_pipeline_health` | One latest run per dataset with recorded runs | Latest status/timestamps, last successful completion, processed/changed rows, duration, warnings and error |

## Math and missing-data rules

### Latest KPIs

`period_over_period_change = latest_value - previous_period_value`, in the series'
original units. For CPI, GDP and repo rates this is a **percentage-point** difference;
for USD/INR it is an INR/USD difference. It is not a percent-change calculation.
Monthly and quarterly previous values must be exactly one calendar period earlier;
otherwise the previous-period value/change are null. `previous_observation_date`
still exposes the date of the preceding stored observation. Daily series compare
with the previous published observation; no unverified business/holiday calendar
is assumed.

### CPI

The ingested value is already a published year-on-year inflation percentage.
`inflation_yoy_change_pp` is **inflation this month minus inflation in the same
month of the previous year**, expressed in percentage points. It is not another
calculation of CPI index growth. An exact calendar self-join handles intervening
missing months; `LAG(...,12)` is used only when its date matches that calendar month.
If the actual comparison month is absent, the YoY change stays null.

The rolling average uses a calendar `RANGE` window from 11 months before the
observation through the current month. It is returned only when the window contains
12 observations. Unique, aligned monthly dates ensure that means 12 consecutive
months, not the last 12 available rows across a gap. Initial windows and windows
containing the documented CPI omissions return null, with the count exposed.
All windows and calendar joins are partitioned by `indicator_id`, preserving
base-2012 Back, base-2012 Current and base-2024 Current separately.

### GDP

`gdp_yoy_growth_pct` is the same already-computed YoY growth stored by ingestion;
the SQL layer does not calculate growth from growth rates. Consecutive-quarter
changes in that YoY growth rate are expressed in percentage points. Missing
quarters produce null previous-quarter comparisons. MoSPI bases are explicit;
FRED is labelled `series_kind = 'fred_reference'` with **null base_year**, because
the verified FRED contract does not expose a base-year field. It is never assigned
an invented MoSPI base or coalesced into a MoSPI series.

### Monthly monetary alignment

- Repo is the **last published observation available within that calendar month**,
  selected with `ROW_NUMBER`, not an average or a forward-filled calendar month-end
  rate. `repo_observation_date` and `repo_observation_count` expose its coverage.
- USD/INR is the unweighted arithmetic average of the published daily observations
  in the month. Missing/holiday dates contribute neither zeros nor repeated rates.
  `fx_observation_count` and `fx_last_observation_date` expose coverage.
- `usd_inr_yoy_pct = 100 * (monthly_average / same_month_last_year_average - 1)`.
  The calendar join remains correct if an intervening month is absent. A missing
  or zero comparison average yields null, preventing division by zero.
- `real_policy_rate_pct = repo_rate_pct - cpi_inflation_yoy_pct`. This is an
  approximate **ex-post** measure based on contemporaneous published inflation,
  not an expected-inflation or compounded Fisher calculation.
- Calendar alignment is a full union of available repo/FX/CPI months. Missing
  datasets remain null; there is no backward/forward fill and no cross-base CPI
  selection. If two CPI series overlap, the view intentionally returns two labelled
  rows rather than silently choosing a base. Use `(month_start, cpi_series_code)`
  as the grain; the CPI code is null when no CPI observation is available.
- A month can be partial, especially the current month or the final month of a
  stale source. Averages/YoY use available published observations, not guaranteed
  complete-month samples. `is_current_month` uses Asia/Kolkata time; show it with
  observation dates/counts and pipeline warnings in the dashboard. The view does
  not invent a holiday calendar or claim completeness from a row count.

### Pipeline health

Latest means greatest `started_at`, with `run_id` breaking ties. Last success is
`MAX(finished_at) FILTER (WHERE status='success')`, independently of the latest
run's status. Thus a new failed/running run does not erase the previous success.
Rows, warnings, error and duration describe the latest run; a running duration is
null until it finishes. A dataset with no successful attempt has null last success.
Datasets without any recorded run have no row.

## Querying from Streamlit

Streamlit can query these views directly and apply bound date/series filters;
no pandas window calculations or provider/base reconciliation are needed.

```python
from sqlalchemy import text

frame = pandas.read_sql_query(
    text("SELECT * FROM public.vw_cpi_analytics "
         "WHERE series_code = :series ORDER BY observation_date"),
    engine,
    params={"series": "cpi_inflation_yoy_base_2024_current"},
)
```

The dashboard remains unchanged in this milestone. It must retain series/base
labels, distinguish percentage points from percent change, and display missing
and partial coverage rather than hiding it.

## Verification

`tests/test_analytics_postgres.py` applies all SQL inside one disposable transaction,
seeds deterministic overlapping series, checks exact column contracts/nonempty
results, and verifies rolling averages, missing-period guards, calendar YoY,
month-end repo selection, FX averages, real rates and pipeline-health ranking.
Each test uses a savepoint; the outer transaction rolls back the entire schema.

CI runs these fixtures using `TEST_DATABASE_URL`. An optional
`ANALYTICS_LIVE_DATABASE_URL` enables the separate read-only test requiring all
five public views to return nonempty ingested data. No network data fetching is
needed for the fixture tests. `verification/live_analytics_verification.json` records view counts
and fingerprints showing that ordered setup and testing preserved the application
tables and existing run logs.

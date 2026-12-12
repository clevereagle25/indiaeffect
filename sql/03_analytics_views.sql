-- Analytics contract: views never splice source/base series or fill missing data.
CREATE OR REPLACE VIEW vw_latest_kpis AS
WITH ordered AS (
    SELECT i.indicator_id, i.code AS series_code, i.name, i.frequency, i.unit,
           i.source, i.source_series_code, o.period_start AS observation_date,
           o.value AS latest_value, o.last_updated_at,
           LAG(o.value) OVER series_time AS prior_value,
           LAG(o.period_start) OVER series_time AS previous_observation_date,
           ROW_NUMBER() OVER (
               PARTITION BY i.indicator_id ORDER BY o.period_start DESC
           ) AS latest_rank
    FROM indicators i
    JOIN indicator_observations o USING (indicator_id)
    WINDOW series_time AS (PARTITION BY i.indicator_id ORDER BY o.period_start)
), aligned AS (
    SELECT *, CASE
        WHEN frequency = 'daily' THEN prior_value
        WHEN frequency = 'monthly'
            AND previous_observation_date = (observation_date - INTERVAL '1 month')::date
            THEN prior_value
        WHEN frequency = 'quarterly'
            AND previous_observation_date = (observation_date - INTERVAL '3 months')::date
            THEN prior_value
    END AS previous_period_value
    FROM ordered
    WHERE latest_rank = 1
)
SELECT indicator_id, series_code, name, frequency, unit, source, source_series_code,
       observation_date, latest_value, previous_observation_date, previous_period_value,
       latest_value - previous_period_value AS period_over_period_change,
       last_updated_at
FROM aligned;

CREATE OR REPLACE VIEW vw_cpi_analytics AS
WITH selected AS (
    SELECT i.indicator_id, i.code AS series_code, i.name, i.source,
           i.source_series_code,
           CASE i.code WHEN 'cpi_inflation_yoy_base_2024_current' THEN '2024'
               ELSE '2012' END AS base_year,
           CASE i.code WHEN 'cpi_inflation_yoy_base_2012_back' THEN 'back'
               ELSE 'current' END AS series_segment,
           o.period_start AS observation_date, o.value AS inflation_yoy_pct,
           o.last_updated_at
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.frequency = 'monthly' AND i.code IN (
        'cpi_inflation_yoy_base_2012_back', 'cpi_inflation_yoy_base_2012_current',
        'cpi_inflation_yoy_base_2024_current'
    )
), windowed AS (
    SELECT *, LAG(inflation_yoy_pct, 12) OVER series_time AS lag_12_value,
           LAG(observation_date, 12) OVER series_time AS lag_12_date,
           AVG(inflation_yoy_pct) OVER calendar_year AS rolling_average,
           COUNT(*) OVER calendar_year AS rolling_observation_count
    FROM selected
    WINDOW series_time AS (PARTITION BY indicator_id ORDER BY observation_date),
           calendar_year AS (PARTITION BY indicator_id ORDER BY observation_date
               RANGE BETWEEN INTERVAL '11 months' PRECEDING AND CURRENT ROW)
), aligned AS (
    -- Calendar-date guard: 12 observations are not necessarily 12 calendar months.
    SELECT current_month.*, COALESCE(
        CASE WHEN current_month.lag_12_date = (current_month.observation_date - INTERVAL '1 year')::date
            THEN current_month.lag_12_value END,
        previous_year.inflation_yoy_pct
    ) AS previous_year_inflation_pct
    FROM windowed current_month
    LEFT JOIN selected previous_year
        ON previous_year.indicator_id = current_month.indicator_id
        AND previous_year.observation_date = (current_month.observation_date - INTERVAL '1 year')::date
)
SELECT indicator_id, series_code, name, source, source_series_code, base_year,
       series_segment, observation_date, inflation_yoy_pct, previous_year_inflation_pct,
       inflation_yoy_pct - previous_year_inflation_pct AS inflation_yoy_change_pp,
       CASE WHEN rolling_observation_count = 12 THEN rolling_average
           END AS rolling_12m_avg_pct,
       rolling_observation_count, last_updated_at
FROM aligned;

CREATE OR REPLACE VIEW vw_gdp_analytics AS
WITH selected AS (
    SELECT i.indicator_id, i.code AS series_code, i.name, i.source, i.source_series_code,
           CASE i.code WHEN 'gdp_growth_yoy_mospi_base_2011_12' THEN '2011-12'
               WHEN 'gdp_growth_yoy_mospi_base_2022_23' THEN '2022-23'
               ELSE NULL END::text AS base_year,
           CASE i.code WHEN 'gdp_growth_yoy_fred' THEN 'fred_reference'
               ELSE 'mospi' END AS series_kind,
           o.period_start AS observation_date, o.value AS gdp_yoy_growth_pct,
           o.last_updated_at
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.frequency = 'quarterly' AND i.code IN (
        'gdp_growth_yoy_mospi_base_2011_12', 'gdp_growth_yoy_mospi_base_2022_23',
        'gdp_growth_yoy_fred'
    )
), windowed AS (
    SELECT *, LAG(gdp_yoy_growth_pct) OVER series_time AS prior_growth,
           LAG(observation_date) OVER series_time AS prior_date
    FROM selected
    WINDOW series_time AS (PARTITION BY indicator_id ORDER BY observation_date)
), aligned AS (
    SELECT *, CASE WHEN prior_date = (observation_date - INTERVAL '3 months')::date
        THEN prior_growth END AS previous_quarter_growth_pct
    FROM windowed
)
SELECT indicator_id, series_code, name, source, source_series_code, base_year,
       series_kind, observation_date,
       EXTRACT(YEAR FROM observation_date)::integer AS calendar_year,
       EXTRACT(QUARTER FROM observation_date)::integer AS calendar_quarter,
       gdp_yoy_growth_pct, previous_quarter_growth_pct,
       gdp_yoy_growth_pct - previous_quarter_growth_pct AS growth_change_pp,
       last_updated_at
FROM aligned;

CREATE OR REPLACE VIEW vw_monetary_monthly AS
WITH repo_ranked AS (
    SELECT date_trunc('month', o.period_start)::date AS month_start,
           o.period_start, o.value, i.source,
           COUNT(*) OVER (
               PARTITION BY date_trunc('month', o.period_start)
           ) AS repo_observation_count,
           ROW_NUMBER() OVER (
               PARTITION BY date_trunc('month', o.period_start)
               ORDER BY o.period_start DESC
           ) AS month_rank
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.code = 'rbi_repo_rate' AND i.frequency = 'daily'
), repo_monthly AS (
    SELECT month_start, value AS repo_rate_pct, period_start AS repo_observation_date,
           source AS repo_source, repo_observation_count
    FROM repo_ranked WHERE month_rank = 1
), fx_monthly AS (
    SELECT date_trunc('month', o.period_start)::date AS month_start,
           AVG(o.value) AS usd_inr_monthly_avg, COUNT(*) AS fx_observation_count,
           MAX(o.period_start) AS fx_last_observation_date, MAX(i.source) AS fx_source
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.code = 'usd_inr' AND i.frequency = 'daily'
    GROUP BY date_trunc('month', o.period_start)::date
), fx_aligned AS (
    -- Match calendar months even if an intervening month is unavailable.
    SELECT current_month.*, previous_year.usd_inr_monthly_avg AS previous_year_monthly_avg
    FROM fx_monthly current_month
    LEFT JOIN fx_monthly previous_year
        ON previous_year.month_start = (current_month.month_start - INTERVAL '1 year')::date
), bond_monthly AS (
    SELECT o.period_start AS month_start, o.value AS bond_10y_yield_pct,
           i.source AS bond_source, o.last_updated_at AS bond_last_updated_at
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.code = 'india_bond_10y' AND i.frequency = 'monthly'
), months AS (
    SELECT month_start FROM bond_monthly
    UNION SELECT month_start FROM repo_monthly
    UNION SELECT month_start FROM fx_monthly
    UNION SELECT observation_date FROM vw_cpi_analytics
)
SELECT m.month_start, r.repo_rate_pct, r.repo_observation_date, r.repo_source,
       r.repo_observation_count, f.usd_inr_monthly_avg, f.fx_observation_count,
       f.fx_last_observation_date, f.fx_source, f.previous_year_monthly_avg,
       100 * (f.usd_inr_monthly_avg / NULLIF(f.previous_year_monthly_avg, 0) - 1)
           AS usd_inr_yoy_pct,
       c.series_code AS cpi_series_code, c.base_year AS cpi_base_year,
       c.series_segment AS cpi_series_segment, c.source AS cpi_source,
       c.inflation_yoy_pct AS cpi_inflation_yoy_pct,
       r.repo_rate_pct - c.inflation_yoy_pct AS real_policy_rate_pct,
       m.month_start = date_trunc('month', timezone('Asia/Kolkata', CURRENT_TIMESTAMP))::date
           AS is_current_month,
       b.bond_10y_yield_pct, b.bond_source, b.bond_last_updated_at,
       b.bond_10y_yield_pct - r.repo_rate_pct AS bond_10y_minus_repo_pp
FROM months m
LEFT JOIN repo_monthly r USING (month_start)
LEFT JOIN fx_aligned f USING (month_start)
LEFT JOIN bond_monthly b USING (month_start)
LEFT JOIN vw_cpi_analytics c ON c.observation_date = m.month_start;

CREATE OR REPLACE VIEW vw_pipeline_health AS
WITH ranked AS (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY dataset ORDER BY started_at DESC, run_id DESC
    ) AS latest_rank,
    MAX(finished_at) FILTER (WHERE status = 'success') OVER (
        PARTITION BY dataset
    ) AS last_successful_run_at
    FROM pipeline_runs
)
SELECT dataset, run_id, status AS latest_run_status, started_at AS latest_run_started_at,
       finished_at AS latest_run_finished_at, last_successful_run_at,
       rows_processed, rows_loaded, duration_seconds, warnings, error_message
FROM ranked WHERE latest_rank = 1;

-- Component rows never enter headline CPI, real rates or correlation inputs.
CREATE OR REPLACE VIEW vw_cpi_components AS
WITH selected AS (
    SELECT i.indicator_id, i.code AS series_code, i.name, i.source, i.source_series_code,
           substring(i.code from '_base_(2012|2024)_') AS base_year,
           substring(i.code from '_(back|current)$') AS series_segment,
           substring(i.code from '^cpi_component_(food|fuel|housing|misc)_') AS component,
           o.period_start AS observation_date, o.value AS inflation_yoy_pct,
           o.last_updated_at
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.frequency = 'monthly'
      AND i.code ~ '^cpi_component_(food|fuel|housing|misc)_inflation_yoy_base_(2012|2024)_(back|current)$'
)
SELECT * FROM selected;

CREATE OR REPLACE VIEW vw_iip_analytics AS
WITH selected AS (
    SELECT i.indicator_id, i.code AS series_code, i.name, i.source, i.source_series_code,
           replace(substring(i.code from '_base_(2011_12|2022_23)$'), '_', '-') AS base_year,
           substring(i.code from '^iip_growth_yoy_(general|mining|manufacturing|electricity_gas|electricity)_base_') AS sector,
           o.period_start AS observation_date, o.value AS iip_yoy_growth_pct,
           o.last_updated_at
    FROM indicators i JOIN indicator_observations o USING (indicator_id)
    WHERE i.frequency = 'monthly'
      AND i.code ~ '^iip_growth_yoy_(general|mining|manufacturing|electricity_gas|electricity)_base_(2011_12|2022_23)$'
), ordered AS (
    SELECT *, LAG(iip_yoy_growth_pct) OVER series_time AS prior_growth,
           LAG(observation_date) OVER series_time AS prior_date
    FROM selected
    WINDOW series_time AS (PARTITION BY indicator_id ORDER BY observation_date)
)
SELECT indicator_id, series_code, name, source, source_series_code, base_year, sector,
       observation_date, iip_yoy_growth_pct,
       CASE WHEN prior_date = (observation_date - INTERVAL '1 month')::date
           THEN prior_growth END AS previous_month_growth_pct,
       CASE WHEN prior_date = (observation_date - INTERVAL '1 month')::date
           THEN iip_yoy_growth_pct - prior_growth END AS growth_change_pp,
       last_updated_at
FROM ordered;

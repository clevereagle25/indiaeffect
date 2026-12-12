-- Annual state accounts have their own dimensions; never repurpose monthly keys.
CREATE TABLE IF NOT EXISTS gsdp_states (
    state_code SMALLINT PRIMARY KEY,
    state_name TEXT NOT NULL UNIQUE CHECK (btrim(state_name) <> '')
);
CREATE TABLE IF NOT EXISTS gsdp_series (
    gsdp_series_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    state_code SMALLINT NOT NULL REFERENCES gsdp_states(state_code),
    base_year TEXT NOT NULL CHECK (base_year ~ '^[0-9]{4}-[0-9]{2}$'),
    series_segment TEXT NOT NULL CHECK (series_segment IN ('Current', 'Back')),
    unit TEXT NOT NULL CHECK (btrim(unit) <> ''),
    source TEXT NOT NULL DEFAULT 'MoSPI NAS',
    source_indicator_code INTEGER NOT NULL DEFAULT 23 CHECK (source_indicator_code = 23),
    UNIQUE (state_code, base_year, series_segment, unit)
);
CREATE TABLE IF NOT EXISTS gsdp_observations (
    gsdp_series_id BIGINT NOT NULL REFERENCES gsdp_series(gsdp_series_id),
    fiscal_year_start SMALLINT NOT NULL CHECK (fiscal_year_start BETWEEN 1900 AND 2199),
    constant_price NUMERIC CHECK (constant_price > 0 AND constant_price NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
    source_status TEXT NOT NULL CHECK (source_status IN ('published', 'unavailable')),
    estimate_status TEXT,
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (gsdp_series_id, fiscal_year_start),
    CHECK ((constant_price IS NULL AND source_status='unavailable') OR (constant_price IS NOT NULL AND source_status='published'))
);
CREATE TABLE IF NOT EXISTS gsdp_national_comparators (
    base_year TEXT NOT NULL,
    series_segment TEXT NOT NULL,
    unit TEXT NOT NULL,
    fiscal_year_start SMALLINT NOT NULL CHECK (fiscal_year_start BETWEEN 1900 AND 2199),
    constant_price NUMERIC NOT NULL CHECK (constant_price > 0 AND constant_price NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric)),
    revision TEXT NOT NULL CHECK (revision = 'Final Estimates'),
    source TEXT NOT NULL DEFAULT 'MoSPI NAS / indicator 5',
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (base_year, series_segment, unit, fiscal_year_start)
);
CREATE OR REPLACE TRIGGER gsdp_touch_updated_at BEFORE UPDATE ON gsdp_observations
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_touch_updated_at();
CREATE OR REPLACE TRIGGER gsdp_national_touch_updated_at BEFORE UPDATE ON gsdp_national_comparators
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_touch_updated_at();

CREATE OR REPLACE VIEW vw_state_gsdp_analytics AS
WITH ordered AS (
    SELECT s.gsdp_series_id, s.state_code, d.state_name, s.base_year,
           s.series_segment, s.unit, s.source, s.source_indicator_code,
           o.fiscal_year_start,
           o.fiscal_year_start::text || '-' || lpad(((o.fiscal_year_start+1)%100)::text,2,'0') AS fiscal_year,
           make_date(o.fiscal_year_start,4,1) AS fiscal_year_date,
           o.constant_price AS gsdp_constant_price, o.source_status, o.estimate_status,
           o.last_updated_at,
           LAG(o.constant_price) OVER series_time AS prior_level,
           LAG(o.fiscal_year_start) OVER series_time AS prior_fiscal_year
    FROM gsdp_series s JOIN gsdp_states d USING (state_code)
    JOIN gsdp_observations o USING (gsdp_series_id)
    WINDOW series_time AS (PARTITION BY s.gsdp_series_id ORDER BY o.fiscal_year_start)
), growth AS (
    SELECT *, CASE WHEN prior_fiscal_year = fiscal_year_start-1 THEN prior_level END AS previous_year_constant_price,
           CASE WHEN prior_fiscal_year = fiscal_year_start-1
               THEN 100*(gsdp_constant_price/NULLIF(prior_level,0)-1) END AS gsdp_yoy_growth_pct
    FROM ordered
), ranked AS (
    SELECT *, CASE WHEN gsdp_constant_price IS NOT NULL THEN
           RANK() OVER cohort_level END AS level_rank,
           CASE WHEN gsdp_yoy_growth_pct IS NOT NULL THEN
           RANK() OVER cohort_growth END AS growth_rank,
           COUNT(gsdp_constant_price) OVER cohort AS states_with_level,
           COUNT(gsdp_yoy_growth_pct) OVER cohort AS states_with_growth,
           COUNT(*) OVER cohort AS states_in_dataset
    FROM growth
    WINDOW cohort AS (PARTITION BY base_year, series_segment, unit, fiscal_year_start),
           cohort_level AS (PARTITION BY base_year, series_segment, unit, fiscal_year_start ORDER BY gsdp_constant_price DESC NULLS LAST),
           cohort_growth AS (PARTITION BY base_year, series_segment, unit, fiscal_year_start ORDER BY gsdp_yoy_growth_pct DESC NULLS LAST)
)
SELECT r.gsdp_series_id, r.state_code, r.state_name, r.base_year, r.series_segment,
       r.unit, r.source, r.source_indicator_code, r.fiscal_year_start, r.fiscal_year,
       r.fiscal_year_date, r.gsdp_constant_price, r.previous_year_constant_price,
       r.gsdp_yoy_growth_pct, r.level_rank, r.growth_rank,
       r.states_with_level, r.states_with_growth, r.states_in_dataset,
       n.constant_price AS all_india_gdp_constant_price,
       100*r.gsdp_constant_price/NULLIF(n.constant_price,0) AS share_of_all_india_gdp_pct,
       n.revision AS all_india_revision, n.source AS all_india_source,
       r.source_status, r.estimate_status, r.last_updated_at
FROM ranked r
LEFT JOIN gsdp_national_comparators n ON n.base_year=r.base_year
    AND n.series_segment=r.series_segment AND n.unit=r.unit
    AND n.fiscal_year_start=r.fiscal_year_start;

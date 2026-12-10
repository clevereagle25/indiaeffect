-- PostgreSQL 14+. Run in one transaction using scripts/apply_schema.py.
-- Bootstrap only: IF NOT EXISTS does not migrate incompatible existing tables.
CREATE TABLE IF NOT EXISTS indicators (
    indicator_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (btrim(code) <> ''),
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    frequency TEXT NOT NULL CHECK (frequency IN ('daily', 'monthly', 'quarterly')),
    unit TEXT NOT NULL CHECK (btrim(unit) <> ''),
    source TEXT NOT NULL CHECK (btrim(source) <> ''),
    source_series_code TEXT NOT NULL CHECK (btrim(source_series_code) <> ''),
    definition TEXT NOT NULL CHECK (btrim(definition) <> ''),
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT indicators_source_series_key UNIQUE (source, source_series_code)
);

-- One current value per series and observation period; no revision history.
-- Canonical dates: day itself, month start, or calendar-quarter start.
-- Map Indian fiscal Q1 to April, Q2 to July, Q3 to October, Q4 to January.
CREATE TABLE IF NOT EXISTS indicator_observations (
    indicator_id BIGINT NOT NULL REFERENCES indicators (indicator_id),
    period_start DATE NOT NULL CHECK (isfinite(period_start)),
    value NUMERIC NOT NULL CHECK (
        value NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)
    ),
    last_updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT indicator_observations_series_period_key
        PRIMARY KEY (indicator_id, period_start)
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset TEXT NOT NULL CHECK (btrim(dataset) <> ''),
    started_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    finished_at TIMESTAMPTZ,
    rows_loaded BIGINT NOT NULL DEFAULT 0 CHECK (rows_loaded >= 0),
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'success', 'failed')),
    error_message TEXT,
    rows_processed BIGINT NOT NULL DEFAULT 0 CHECK (rows_processed >= 0),
    warnings JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(warnings) = 'array'),
    duration_seconds NUMERIC GENERATED ALWAYS AS
        (EXTRACT(EPOCH FROM (finished_at - started_at))) STORED,
    CHECK (finished_at IS NULL OR finished_at >= started_at),
    CHECK (
        (status = 'running' AND finished_at IS NULL AND error_message IS NULL)
        OR (status = 'success' AND finished_at IS NOT NULL AND error_message IS NULL)
        OR (status = 'failed' AND finished_at IS NOT NULL
            AND error_message IS NOT NULL AND btrim(error_message) <> '')
    )
);

CREATE INDEX IF NOT EXISTS pipeline_runs_dataset_started_idx
    ON pipeline_runs (dataset, started_at DESC);

CREATE OR REPLACE FUNCTION indiaeffect_touch_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.last_updated_at := clock_timestamp();
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER indicators_touch_updated_at
    BEFORE UPDATE ON indicators
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_touch_updated_at();

CREATE OR REPLACE TRIGGER observations_touch_updated_at
    BEFORE UPDATE ON indicator_observations
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_touch_updated_at();

CREATE OR REPLACE FUNCTION indiaeffect_validate_period()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    series_frequency TEXT;
BEGIN
    SELECT frequency INTO series_frequency FROM indicators
        WHERE indicator_id = NEW.indicator_id FOR SHARE;
    IF series_frequency = 'monthly'
        AND NEW.period_start <> date_trunc('month', NEW.period_start)::date THEN
        RAISE EXCEPTION 'Monthly observations require a month-start date'
            USING ERRCODE = '23514';
    ELSIF series_frequency = 'quarterly'
        AND NEW.period_start <> date_trunc('quarter', NEW.period_start)::date THEN
        RAISE EXCEPTION 'Quarterly observations require a quarter-start date'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER observations_validate_period
    BEFORE INSERT OR UPDATE ON indicator_observations
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_validate_period();

-- Frequency defines the series identity; change the code/create a new series
-- rather than silently reinterpreting existing observations.
CREATE OR REPLACE FUNCTION indiaeffect_keep_frequency()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.frequency IS DISTINCT FROM OLD.frequency THEN
        RAISE EXCEPTION 'Indicator frequency is immutable; create a new series'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER indicators_keep_frequency
    BEFORE UPDATE ON indicators
    FOR EACH ROW EXECUTE FUNCTION indiaeffect_keep_frequency();

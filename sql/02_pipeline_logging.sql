-- Upgrade existing milestone-2 installations without altering their data.
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS rows_processed BIGINT
    NOT NULL DEFAULT 0 CHECK (rows_processed >= 0);
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS warnings JSONB
    NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(warnings) = 'array');
ALTER TABLE pipeline_runs ADD COLUMN IF NOT EXISTS duration_seconds NUMERIC
    GENERATED ALWAYS AS (EXTRACT(EPOCH FROM (finished_at - started_at))) STORED;

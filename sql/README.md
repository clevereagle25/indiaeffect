# PostgreSQL schema

`01_schema.sql` is an idempotent **bootstrap** for PostgreSQL 14+.
It does not migrate an incompatible pre-existing schema. Run from the repository:

```sh
.venv/bin/python scripts/apply_schema.py
# Equivalent: .venv/bin/python -m indiaeffect.schema
```

The default script applies `01_schema.sql` and numbered migrations, including
`02_pipeline_logging.sql` and `03_analytics_views.sql`, in one transaction. The script reads the repository-root `.env` by default; exported variables take
precedence. `--env-file` and `--schema-file` accept explicit paths. The configured
PostgreSQL database must already exist; the script does not provision databases
or roles. Use `postgresql+psycopg://...` with DDL permissions. Connectivity is
verified on the same connection used for a single atomic schema transaction.

## Model

- `indicators`: normalized series catalogue with code, name, frequency, unit,
  source, exact source-series identifier/selection, definition, and update time.
  A series code represents a specific base/transform, not just “GDP”. `code` and
  `(source, source_series_code)` are unique. Frequency is immutable.
- `indicator_observations`: one current numeric value per `(indicator_id,
  period_start)`. The primary key is the upsert conflict target. A foreign key
  ties observations to metadata without repeating source/unit on every row.
  Dates must align with the series' daily/monthly/quarterly frequency; nonfinite
  numbers are rejected. Use UTC-aware timestamps. No revision history.
- `pipeline_runs`: one row per attempt, including dataset, start/end times,
  committed rows loaded, status (`running`, `success`, `failed`), and sanitized
  error message. A running row has no end time; successful/failed rows require one.
  Failed runs require an error message. Never store credentials in error messages.

`last_updated_at` means **local insert/update time**, not provider release time.
Triggers refresh it on updates. The ingestion upsert skips unchanged values,
so unchanged reruns preserve both observation counts and update timestamps.

Canonical period dates are the day, month start, or calendar-quarter start.
For Indian FY 2012–13, Q1 maps to 2012-04-01 and Q4 to 2013-01-01. YoY growth
must match the same quarter in the previous year; it is not QoQ or annualized.

Parameterized observation upsert, after resolving the series metadata:

```python
from sqlalchemy import text

connection.execute(text('''
    INSERT INTO indicator_observations (indicator_id, period_start, value)
    VALUES (:indicator_id, :period_start, :value)
    ON CONFLICT (indicator_id, period_start)
    DO UPDATE SET value = EXCLUDED.value
'''), values)
```

The schema runner executes the trusted static SQL file as one batch, preserving
PL/pgSQL function bodies. Never pass untrusted strings as schema SQL. Future
schema alterations require separate versioned migrations.

## Tests

```sh
.venv/bin/python -m pytest -q
# Opt into live tests only against a database where temporary DDL is allowed:
# Export TEST_DATABASE_URL securely, then:
.venv/bin/python -m pytest -q -m postgres
```

Integration tests create a uniquely named schema in a transaction, set a local
search path, and roll back schema/data changes. They never load synthetic rows
into the application tables. TEST_DATABASE_URL is explicit; tests do not silently
use production DATABASE_URL. CI supplies a disposable PostgreSQL 16 service.

The additive `02_pipeline_logging.sql` migration adds validated `rows_processed`,
JSON `warnings`, and generated `duration_seconds` to existing run logs. See
`docs/pipeline.md` for transaction and status semantics.

`03_analytics_views.sql` defines the five ordinary analytics views with CTEs and
window functions. An explicit allowlist applies 01 → 02 → 03 and probes the views before
commit. See `docs/analytics.md` for exact columns, units, gaps and monthly coverage.

`04_readonly_role.sql` is a manual administrator template, not a migration. The
schema runner excludes it from default setup and rejects an explicit attempt to
apply it. Review `docs/deployment.md` before running it manually with psql; no
credentials or live privilege changes are included in automatic setup/tests.

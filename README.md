# Indiaeffect

An automated India economic data pipeline and Streamlit dashboard, built as a
Data Analyst / Data Engineer portfolio project.

MVP indicators: **CPI inflation, GDP growth, repo rate, USD/INR**.

## Local setup

Requires Python 3.11+ and PostgreSQL for future ingestion work.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
# Edit .env with your own local database credentials.
python -m pytest -q
python -m streamlit run src/indiaeffect/dashboard.py
```

Never commit `.env` or real credentials. `load_settings()` reads `.env` relative
to the working directory; exported environment variables take precedence.
Run commands from the project root. The dashboard requires PostgreSQL with the
five analytics views applied and populated by ingestion.

## Structure

- `src/indiaeffect/`: installable package; configuration, logging, database helpers,
  and dashboard entry point.
- `tests/`: offline checks and isolated live PostgreSQL integration tests.
- `sql/`: PostgreSQL bootstrap schema and analytical-view conventions.
- `.github/workflows/ci.yml`: automated tests on pushes and pull requests.

## Milestones

1. Foundation: package, virtual environment, dependencies, configuration, logging,
   database helpers, dashboard shell, tests, and CI.
2. Source verification and PostgreSQL schema: source contracts/caveats, normalized
   series and observations, run logging, transactional setup, and live tests.
3. Implement indicator ingestion with validation, idempotent loading, and tests;
   then analytical SQL views, scheduled ingestion, and populated dashboard charts.

## Source verification and database setup

See [verified source requests and caveats](docs/data_sources.md) and the
[PostgreSQL model and upsert contract](sql/README.md).
After configuring `.env`, apply the schema idempotently:

```sh
.venv/bin/python scripts/apply_schema.py
```

The database must already exist. The command verifies live connectivity and
applies DDL atomically; a failure returns a nonzero exit code. Integration tests
require an explicitly exported `TEST_DATABASE_URL`; CI provides PostgreSQL 16.

## Run ingestion

```sh
.venv/bin/python scripts/run_pipeline.py
.venv/bin/python scripts/run_pipeline.py --dataset cpi
```

See [pipeline behavior and validation policy](docs/pipeline.md) for source segments,
known historical gaps, upsert semantics, warnings, and run-log queries. GDP bases
and the FRED reference remain separate series. A successful rerun changes no rows
unless source values change. The dashboard reads the five analytics views; scheduled refreshes and cloud
deployment are future milestones.

## SQL analytics

The [analytics contract](docs/analytics.md) documents five pre-computed PostgreSQL
views for latest KPIs, CPI, GDP, monthly monetary alignment, and pipeline health.
`python scripts/apply_schema.py` applies them after the schema/logging migrations.
The views preserve source/base identities and leave invalid/missing comparisons
null. Streamlit can query these views directly for the next dashboard milestone.

## Dashboard

```sh
.venv/bin/python -m streamlit run src/indiaeffect/dashboard.py
```

Five pages cover Overview, Inflation, GDP, Monetary & FX, and Pipeline Health.
See [dashboard configuration, caching, and tests](docs/dashboard.md), including
`.env`/environment and Streamlit secrets support. Each data query reads an approved
analytics view in a read-only transaction and caches its result for one hour.

![Indiaeffect dashboard Overview](docs/dashboard_overview.png)

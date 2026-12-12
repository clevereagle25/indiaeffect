# Deployment and scheduled refreshes

Status: the [live Streamlit app](https://indiaeffect.streamlit.app) and
[GitHub Actions pipeline](https://github.com/clevereagle25/indiaeffect/actions/workflows/pipeline.yml)
are **verified and active**, as confirmed by the project maintainer. The instructions
below describe the running deployment and how to maintain or recreate it.

## Exact Streamlit Community Cloud settings

| Setting | Value |
|---|---|
| Repository | `clevereagle25/indiaeffect` (the configured Git remote) |
| Branch | `main` |
| Main file path | `src/indiaeffect/dashboard.py` |
| Python version, Advanced settings | **3.14** (local verification used 3.14.0; select 3.14 explicitly) |
| Dependency file | Repository-root `requirements.txt` |
| Secrets | Top-level `DATABASE_URL` in TOML, as shown below |

Community Cloud asks for a repository, branch and entrypoint, and lets you select
Python and add secrets under Advanced settings. Its documented default is 3.12;
this project selects 3.14 to match the local runtime and scheduled workflow.
[Official deployment instructions](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy).

Use the actual connection information in the Cloud app's
**Advanced settings → Secrets** field:

```toml
DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"
```

Use the provider's real host, port, database and SSL parameters. URL-encode reserved
characters in usernames/passwords. Keep the `+psycopg` driver suffix. Do not paste
credentials into the README, issue reports, screenshots or committed files.

The database must already exist and be reachable from the cloud runtimes. Populate
it and apply all SQL before deploying the dashboard. The dashboard opens read-only
transactions and reads only the eight public analytics views. Use the manual least-privilege
dashboard-role procedure below when configuring Cloud credentials; the GitHub ingestion
credential needs schema and write permissions. This repo does not create database
users or grant privileges automatically.

### Why imports work on Cloud

`requirements.txt` contains `.`. Pip builds and installs the local `indiaeffect`
package **normally, not editably**, using the runtime dependencies declared once in
`pyproject.toml`. Community Cloud supports root-level requirements files and runs
from the repository checkout. [Dependency guidance](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies),
[file-organization guidance](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/file-organization).

`src/indiaeffect/paths.py` resolves checkout SQL/configuration assets from a source
checkout or the repository working directory when installed as a wheel. SQL and
`.env` are checkout assets, not wheel package data; run the CLI from the repository
root. Imports also work outside the checkout, but resource-using commands require
the checkout working directory. No `PYTHONPATH` or pre-existing editable install is
required. The UI's configuration precedence remains environment → `.env` →
`st.secrets`; the ingestion CLI uses environment/`.env` only.

A fresh temporary venv was installed with `pip install -r requirements.txt`.
Verification confirmed imports from its `site-packages`, non-editable installation
metadata, correct SQL asset paths, imports outside the checkout, and live Overview
rendering. See `verification/deployment_verification.json` for that timestamped
local check; the hosted application and Actions pipeline are also active and verified.
Runtime dependencies currently follow `pyproject.toml` without a frozen lockfile.

### Publish sequence

1. Commit and push the project, including `requirements.txt`, to `main` in the
   configured GitHub repository.
2. Configure the GitHub secret below and manually run ingestion once; confirm all
   eight datasets succeed. This applies SQL 01 → 02 → 03 → 05 and populates the views.
3. In Streamlit Community Cloud, choose Create app and enter the exact settings
   above. Add the TOML secret and deploy.
4. Confirm all eight pages render, including source/base labels and pipeline warnings.
5. Verify the README links to the active app at
   [indiaeffect.streamlit.app](https://indiaeffect.streamlit.app).

## GitHub Actions pipeline

Workflow: `.github/workflows/pipeline.yml` → **Economic data pipeline**.

Configure **GitHub repository → Settings → Secrets and variables → Actions → New
repository secret**, named **`DATABASE_URL`**. Its value is the raw SQLAlchemy URL,
without TOML assignment or surrounding quotes:

```text
postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
```

The workflow checks out the repository, selects Python 3.14, installs
`requirements.txt`, checks the secret, applies ordered SQL idempotently, and runs
`scripts/run_pipeline.py` for all indicators. It has read-only repository-token
permissions, a 20-minute timeout, and concurrency control that avoids cancelling
an active refresh. The database secret is supplied only to the three steps that
need it, rather than dependency-install steps.

The requested cron is exactly **`0 2 */5 * *`**: 02:00 UTC / **07:30 IST** on
calendar days **1, 6, 11, 16, 21, 26 and 31**, where those days exist. Day-of-month
stepping resets each month; this is not a strict 120-hour interval. Schedules run
on the repository's default branch and may be delayed by GitHub. Keep `main` as
the default branch or reconcile the deployment branch if that setting changes.
[Official schedule semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

For the first refresh or a retry, open **Actions → Economic data pipeline → Run
workflow**, select `main`, and start the manual run. GitHub requires the workflow
file on the default branch for normal schedule/manual availability. Repository
Actions must be enabled; GitHub may disable inactive public-repository schedules.

### FRED API key for cloud ingestion

Create a free registered key through [FRED API keys](https://fred.stlouisfed.org/docs/api/api_key.html).
Add a second GitHub Actions **repository secret**, named **`FRED_API_KEY`**, whose
value is the key alone (no TOML assignment or surrounding quotes). The workflow
passes it **only to Run all indicators**, not to checkout, dependency installation,
secret validation, schema setup, or the dashboard. For local ingestion, add:

```dotenv
FRED_API_KEY=YOUR_REGISTERED_FRED_API_KEY
```

An exported value takes precedence over `.env`, as with other CLI configuration.
`load_settings()` loads `.env` before provider extraction. Streamlit does not fetch
FRED data and does not need this key in its Community Cloud secrets.

Both GDP's independent `NGDPRNSAXDCINQ` reference and USD/INR `DEXINUS` use the
shared adapter in `src/indiaeffect/sources/fred.py`:

- With a nonblank key: GET `https://api.stlouisfed.org/fred/series/observations`
  with `file_type=json`, the existing `series_id`/start date, ascending order and
  `limit`/`offset` pagination. Validate response metadata and normalize documented
  `observations[].date`/`value` fields into the existing transforms. No new GDP
  growth calculation, source identity or base selection is introduced.
- Without a key: preserve the existing keyless `fredgraph.csv` downloads. They
  may fail from GitHub-hosted/cloud addresses; the reported failure does not by
  itself prove the provider blocked an IP. A key is recommended for cloud runs.
- A configured but invalid key/API error fails the dataset explicitly; it never
  silently falls back to CSV. HTTP 400/401/403 are not retried. Missing FX `.`
  observations remain missing; GDP level gaps still fail validation.
- Both FRED hosts use **5-second connect / 20-second read-inactivity timeouts**,
  **at most two retries** (three attempts), transient 429/500/502/503/504 handling,
  exponential backoff capped at 5 seconds, and Retry-After waits capped at 10 seconds.
  These are per-attempt inactivity limits, not a strict end-to-end deadline.
  MoSPI/BIS retain their existing transport policy.
- Request keys/URLs/provider bodies are excluded from domain errors and pipeline
  logs. urllib3 retry/debug messages redact `api_key` query values as well.

Official contract: [FRED observations API](https://fred.stlouisfed.org/docs/api/fred/series_observations.html).
When rotating the GitHub secret or changing transport code, manually rerun the
workflow and confirm both `gdp` and `fx` report `transport=official JSON API`.

### GitHub action runtimes

Both workflows track the latest Node 24-compatible major versions verified for
this update: [`actions/checkout@v7`](https://github.com/actions/checkout/tree/v7)
and [`actions/setup-python@v7`](https://github.com/actions/setup-python/tree/v7).
The latest releases checked were checkout 7.0.1 and setup-python 7.1.0; major tags
receive compatible fixes without another workflow edit.
Their official `action.yml` files declare `runs.using: node24`
([checkout](https://github.com/actions/checkout/blob/v7.0.1/action.yml),
[setup-python](https://github.com/actions/setup-python/blob/v7.1.0/action.yml)).
The jobs use GitHub-hosted `ubuntu-latest` runners. These updates remove the old
Node 20 action runtimes; they do not change the application's Python version.

### Failures and observability

An absent secret, failed schema application, or any failed dataset causes a nonzero
workflow result and a static `::error::` annotation. The existing Python CLIs log
controlled validation reasons or exception classes, not connection URLs, driver
bodies or raw tracebacks. The shell does not echo the secret or enable tracing.
GitHub masks stored secrets, but masking is not relied on as the only protection.

A connected pipeline records each dataset attempt, processed/changed rows, duration,
warnings and safe error reasons in `pipeline_runs`; Pipeline Health reads the
corresponding view. A database outage cannot be logged to that same database, so
inspect the failed Actions step. Data validation blocks the affected dataset while
allowing the other datasets to complete; the overall workflow still fails.

Warnings about known CPI gaps or stale upstream feeds do not fail an otherwise
valid historical load. Every run refetches the configured historical series so
source revisions can update existing keys; unchanged values are no-ops. The
Streamlit data cache can take up to one hour to reflect a new load. Its operational
freshness banner allows six days between successes, matching the five-day cron
with one day of grace; source-quality warnings are displayed independently.

## Tests and workflow validation

```sh
python -m pip install ".[dev]"
python -m pytest -q
```

Offline tests run without credentials. CI supplies disposable PostgreSQL for SQL
and transactional tests. Optional live checks require explicitly exported
`TEST_DATABASE_URL`, `ANALYTICS_LIVE_DATABASE_URL`, and `DASHBOARD_LIVE_DATABASE_URL`;
never implicitly use a production connection for test cleanup.

Both workflow YAML files are parsed in pytest and validated with **actionlint
v1.7.12**, downloaded from its official release and verified against the published
SHA-256 checksum. Shellcheck/Pyflakes integration is disabled when those optional
binaries are absent; YAML, GitHub expressions, step/job schemas and workflow
semantics are still checked. [Official validator release](https://github.com/rhysd/actionlint/releases/tag/v1.7.12).

### Local FRED JSON verification

Authenticated GDP and FX ingestion completed successfully using `.env` and the
configured PostgreSQL database: GDP processed 126 observations and FX processed
3,732, with zero inserted/changed rows in either dataset. Two JSON API calls and
zero CSV calls were observed. The full live-enabled pytest suite passed all
173 tests with no skips. See `verification/fred_api_verification.json` for run IDs/durations.
This receipt records the earlier local FRED check. The maintainer has since
confirmed the GitHub-hosted pipeline is verified and active.

## Manual least-privilege Streamlit role

The [04_readonly_role.sql template](../sql/04_readonly_role.sql) is **manual-only**.
Automatic schema setup explicitly allows only SQL 01–03 and 05, and rejects this file even
when passed with `--schema-file`. Neither CI nor the scheduled pipeline applies it.
No role, password, grants, or existing database privileges are changed by adding
this template. It deliberately fails if `indiaeffect_dashboard` already exists;
review an existing role rather than silently reusing one with unknown access.

### 1. Connect as the database administrator

Use a trusted provider SQL console or `psql` with CREATEROLE/grant authority. The
psql template uses `\gset`; for a provider console, execute the SQL statements with
the quoted database name substituted for `:"dashboard_database"`. Prefer psql:

```sh
# Configure SSL as required by your provider; password is prompted, not in history.
PGSSLMODE=require psql -h HOST -p 5432 -U ADMIN_USER -d DATABASE -W -X -v ON_ERROR_STOP=1
```

Use provider connection details, not literal HOST/ADMIN_USER/DATABASE. `psql` uses
libpq connection syntax, not SQLAlchemy's `postgresql+psycopg` URL suffix. Keep the
GitHub Actions `DATABASE_URL` as the separate ingestion/schema-owner credential.

### 2. Review additive PUBLIC privileges

PostgreSQL grants are additive. Every role belongs to `PUBLIC`, including a role
with `NOINHERIT`; revoking a privilege from the new role alone cannot deny a PUBLIC
grant. The template checks effective access and **rolls back** if broad privileges
would allow other application-table/column/sequence access, database/schema creation,
temporary tables, maintenance privileges (PostgreSQL 17+), or accessible
application SECURITY DEFINER functions.

Review these inherited grants before running the template. On a **dedicated MVP
database**, an administrator can explicitly revoke the relevant shared privileges
below after confirming other users retain the permissions they need:

```sql
-- Replace YOUR_DATABASE with the actual quoted database identifier.
-- These affect every role receiving access through PUBLIC; review before executing.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE, TEMPORARY ON DATABASE "YOUR_DATABASE" FROM PUBLIC;
```

If audits find PUBLIC SELECT/column/sequence grants or SECURITY DEFINER function
execution on other application objects, revoke those **specific** shared grants
and grant needed access back to the appropriate named roles. Do not perform blanket
revokes on a shared database without reviewing the other applications. The template
does not make these shared changes automatically. Normal PostgreSQL system-catalog
visibility is outside the application-view boundary.

### 3. Apply the reviewed template manually

In the administrator psql session, from the repository working directory:

```text
\i sql/04_readonly_role.sql
```

It creates a fresh `indiaeffect_dashboard` login role with no superuser, role/database
creation, replication, inheritance, or RLS-bypass capabilities. It grants CONNECT
to the current database, USAGE on `public`, and **SELECT on exactly**:

- `public.vw_latest_kpis`
- `public.vw_cpi_analytics`
- `public.vw_gdp_analytics`
- `public.vw_monetary_monthly`
- `public.vw_pipeline_health`
- `public.vw_cpi_components`
- `public.vw_iip_analytics`
- `public.vw_state_gsdp_analytics`

It grants no base-table or sequence access, no write privileges, no role memberships,
no grant options and no default privileges on future objects. The audits and grants
run in one transaction; audit failure leaves no partially configured role behind.
Views use their owner's underlying-table permissions, so do **not** grant base-table
SELECT or enable `security_invoker` to make the dashboard work. The template rejects
security-invoker analytics views. `CREATE OR REPLACE VIEW` preserves existing view
grants; a deliberately dropped/recreated view needs its grants reapplied manually.

`default_transaction_read_only=on` is also configured as defense in depth. A client
can change that session default; the actual security boundary is the object grants,
not the default or the dashboard's read-only transactions.

### 4. Set the password privately

After the template commits, use the interactive prompt in the administrator session:

```text
\password indiaeffect_dashboard
```

Use a fresh strong password; do not put it in SQL files, commands, commits or receipts.
If the provider manages role passwords through its console, use that supported
mechanism. A fresh role has no usable password until this step.

### 5. Verify as the dashboard role

Open a new psql connection as `indiaeffect_dashboard`. Run these queries separately:

```sql
SELECT current_user;
SELECT * FROM public.vw_latest_kpis LIMIT 1;
SELECT * FROM public.vw_cpi_analytics LIMIT 1;
SELECT * FROM public.vw_gdp_analytics LIMIT 1;
SELECT * FROM public.vw_monetary_monthly LIMIT 1;
SELECT * FROM public.vw_pipeline_health LIMIT 1;
SELECT * FROM public.vw_cpi_components LIMIT 1;
SELECT * FROM public.vw_iip_analytics LIMIT 1;
SELECT * FROM public.vw_state_gsdp_analytics LIMIT 1;

-- Each application-base-table read must report permission denied:
SELECT * FROM public.indicators LIMIT 1;
SELECT * FROM public.indicator_observations LIMIT 1;
SELECT * FROM public.pipeline_runs LIMIT 1;

-- Both results must be false:
SELECT has_schema_privilege(current_user, 'public', 'CREATE');
SELECT has_table_privilege(current_user, 'public.indicator_observations',
                          'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER');
```

If a check fails, fix permissions before changing Cloud secrets. Do not broaden the
role's permissions to bypass an error. Recheck after later privilege/schema changes.

### 6. Configure only the Cloud dashboard credential

Set the app's Community Cloud `DATABASE_URL` secret using the new role and its
privately chosen, URL-encoded password:

```toml
DATABASE_URL = "postgresql+psycopg://indiaeffect_dashboard:PASSWORD@HOST:5432/DATABASE?sslmode=require"
```

Retain the provider's required host/port/SSL options. Restart/reboot the Cloud app so
cached connection resources are recreated, then confirm all eight pages load. Ensure
no exported environment variable or deployed `.env` overrides this secret. Keep
GitHub Actions' `DATABASE_URL` unchanged as the separate write-capable credential;
`FRED_API_KEY` belongs only to ingestion. The manual role template is reviewed and
contract-tested in this repository; it is not automatically executed against the
live database during tests or normal setup.

PostgreSQL references: [view-owner and security-invoker permissions](https://www.postgresql.org/docs/current/sql-createview.html),
[GRANT / PUBLIC privileges](https://www.postgresql.org/docs/current/sql-grant.html).


## v1.2 indicator expansion deployment

The scheduled/manual workflow applies SQL 01–03 and 05 idempotently and runs all eight
datasets. `FRED_API_KEY` is now required for the bond dataset, which uses only the
official JSON API (no CSV fallback). The workflow passes it only to the ingestion
step and fails with a sanitized message when it is missing. Set/update it under
repository Settings → Secrets and variables → Actions; no FRED key belongs in
Streamlit secrets, since the app only reads PostgreSQL views.

Apply the updated SQL before deploying the dashboard. `CREATE OR REPLACE VIEW`
appends bond fields without removing existing monetary columns. Two new views,
`vw_cpi_components` and `vw_iip_analytics`, require manual SELECT grants for an
**existing** read-only Cloud role. Do not rerun the fresh-role creation template
against a role that already exists. In a trusted administrator session, review
that role's effective privileges and then execute only:

```sql
GRANT SELECT ON TABLE public.vw_cpi_components, public.vw_iip_analytics
TO indiaeffect_dashboard;
```

Re-run the read-only access checks above for all eight views; base tables must
still be denied. The updated fresh-role template already includes exactly these
eight views. This milestone does not execute role creation or grants automatically.
Keep the same Cloud entry point, branch and Python settings. Restart/redeploy the
app to refresh its cached connection and load the Growth & Activity page. Run the
manual pipeline and check all eight latest statuses in Pipeline Health.


## State GSDP deployment

The automatic migration allowlist is now SQL **01 → 02 → 03 → 05**.
`05_state_gsdp.sql` creates normalized annual state dimensions/observations,
a separate national comparison table and `vw_state_gsdp_analytics`. Schema
application remains atomic and idempotent; SQL 04 is still never auto-run.
The workflow's `--dataset all` includes `gsdp` without a new secret or provider.

Before deploying the updated dashboard, run schema setup and
`python scripts/run_pipeline.py --dataset gsdp` using the ingestion credential.
An administrator must manually grant the existing Cloud read-only role only:

```sql
GRANT SELECT ON TABLE public.vw_state_gsdp_analytics TO indiaeffect_dashboard;
```

The fresh-role template now grants exactly eight views and audits inherited
privileges. Do not rerun role creation for an existing role. Verify view SELECT
works and SELECT on `gsdp_states`, `gsdp_series`, `gsdp_observations` and
`gsdp_national_comparators` is denied. No base-table privileges are required.
Keep the same Streamlit entry point and Python settings; redeploy/restart to load
the States & GSDP navigation item. No role or privilege change is automatically
executed by this milestone.

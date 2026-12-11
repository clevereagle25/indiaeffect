# Deployment and scheduled refreshes

Status: configuration is ready and a clean regular package installation has been
verified locally. A hosted Streamlit demo and a successful GitHub-hosted scheduled
run have **not** been verified. No account settings or repository secrets were
changed by this milestone. The README demo link intentionally remains a placeholder.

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

Add this in the Cloud app's **Advanced settings → Secrets** field, replacing every
placeholder with the actual connection information:

```toml
DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"
```

Use the provider's real host, port, database and SSL parameters. URL-encode reserved
characters in usernames/passwords. Keep the `+psycopg` driver suffix. Do not paste
credentials into the README, issue reports, screenshots or committed files.

The database must already exist and be reachable from the cloud runtimes. Populate
it and apply all SQL before deploying the dashboard. The dashboard opens read-only
transactions and reads only the five public analytics views. A dedicated SELECT-only
dashboard role is recommended when configuring credentials; the GitHub ingestion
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
rendering. See `deployment_verification.json`. This was a local macOS check;
GitHub's Ubuntu runner and hosted Community Cloud execution remain external checks.
Runtime dependencies currently follow `pyproject.toml` without a frozen lockfile.

### Publish sequence

1. Commit and push the project, including `requirements.txt`, to `main` in the
   configured GitHub repository.
2. Configure the GitHub secret below and manually run ingestion once; confirm all
   four datasets succeed. This applies SQL 01 → 02 → 03 and populates the views.
3. In Streamlit Community Cloud, choose Create app and enter the exact settings
   above. Add the TOML secret and deploy.
4. Confirm all five pages render, including source/base labels and pipeline warnings.
5. Copy the actual assigned `https://…streamlit.app` URL into the README's Live demo
   placeholder. No live demo URL is assumed by this repository.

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

# Indiaeffect

**An India economic data pipeline and analytics dashboard — from verified public
sources to validated PostgreSQL data and interactive charts.**

[Live demo](https://indiaeffect.streamlit.app) ·
[Deployment guide](docs/deployment.md) ·
[Source verification](docs/data_sources.md) ·
[GitHub Actions](https://github.com/clevereagle25/indiaeffect/actions)

## The problem

India's economic indicators are spread across providers, frequencies and base-year
series. A chart can look convincing while silently mixing GDP bases, treating a
stale policy rate as current, or drawing through missing inflation observations.

Indiaeffect makes those decisions explicit. It ingests **CPI inflation, real GDP
YoY growth, the RBI repo rate and USD/INR**, validates data before loading, preserves
source/base identity, and serves an eight-page dashboard from pre-computed SQL views.
Built as a portfolio project for **Data Analyst / Data Engineer** roles.

**Stack:** Python · pandas · requests · SQLAlchemy · PostgreSQL · SQL window
functions · Streamlit · Plotly · GitHub Actions · pytest.

## Live demo

[Open Indiaeffect on Streamlit Community Cloud](https://indiaeffect.streamlit.app)

![Indiaeffect Overview with live PostgreSQL data](docs/dashboard_overview.png)

The screenshot was captured locally. Historical observations and upstream
freshness vary by source.

## Architecture

```mermaid
flowchart LR
    A["GitHub Actions<br/>scheduled + manual"] --> M["Apply SQL 01 → 02 → 03 → 05"]
    M --> E["Python extraction<br/>timeouts · retries · pagination"]
    S["MoSPI · BIS · FRED<br/>verified APIs / CSV"] --> E
    E --> V{"Validation gate"}
    V -->|valid| L["Atomic PostgreSQL upserts"]
    V -->|invalid| R["Pipeline run log<br/>status · rows · duration · warnings"]
    L --> D["Series catalogue + observations"]
    L --> R
    D --> Q["Eight SQL analytics views<br/>CTEs · LAG · rolling AVG"]
    R --> Q
    Q --> C["Read-only SQLAlchemy queries<br/>one-hour data cache"]
    C --> U["Streamlit + Plotly<br/>eight dashboard pages"]
```

The scheduled workflow is implemented in this repository. Configuration and
operating instructions are in the [deployment guide](docs/deployment.md).

## Verified data sources

Requests and fields were checked against provider documentation and live responses
on 10–12 December 2026. Full coverage details and reproducible URLs are in
[`docs/data_sources.md`](docs/data_sources.md).

| Indicator | Provider / exact example request | Frequency | Authentication / caveat |
|---|---|---|---|
| CPI inflation | [MoSPI historical headline CPI](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2012&level=Group&year=2012&state_code=99&sector_code=3&group_code=0&subgroup_code=0.99&limit=100), [current base](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2024&year=2026&month_code=10&state_code=1&sector_code=3&division_code=0&limit=10) | Monthly | Guest API access; Back/Current filters disambiguate history; bases and unavailable months remain separate |
| Real GDP YoY | [MoSPI quarterly levels](https://api.mospi.gov.in/api/nas/getNASData?indicator_code=5&base_year=2011-12&frequency_code=Quarterly&year=2011-12,2012-13&limit=10), [independent FRED reference](https://fred.stlouisfed.org/graph/fredgraph.csv?id=NGDPRNSAXDCINQ&cosd=2011-01-01) | Quarterly | Keyless verified requests; growth computed from same-series real levels with a full year of warmup |
| RBI repo rate | [BIS `WS_CBPOL/D.IN`](https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN?startPeriod=2012-01-01&format=csvfile) | Daily | No key for tested SDMX CSV; source lag is exposed as a warning |
| USD/INR | [FRED `DEXINUS`](https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&cosd=2012-01-01) | Daily | Keyless CSV download; INR per USD, Federal Reserve H.10 noon rate; not a live trading quote |

| India 10Y government bond yield | [FRED JSON `INDIRLTLT01STM`](https://api.stlouisfed.org/fred/series/observations?series_id=INDIRLTLT01STM&file_type=json&observation_start=2012-01-01) | Monthly | API key required; OECD percent, NSA; 178 rows Jan 2012–Oct 2026 |
| CPI components | [MoSPI 2012 groups](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2012&level=Group&series=Current&year=2025&state_code=99&sector_code=3&group_code=1,4,5,6&subgroup_code=1.99,4.99,5.99,6.99&limit=100) | Monthly | Guest; 12 distinct base/segment/component series, 661 rows; newer classifications differ; no synthetic core |
| State real GSDP | [MoSPI NAS indicator 23](https://api.mospi.gov.in/api/nas/getNASData?indicator_code=23&base_year=2011-12&series=Current&frequency_code=Annually&limit=200) | Annual fiscal year | Guest JSON; base 2011–12, 30 States/UTs, incomplete latest year; no scraping |
| IIP YoY growth | [MoSPI monthly IIP](https://api.mospi.gov.in/api/iip/getIIPData?frequency=Monthly&base_year=2022-23&year=2026&category_code=1,2,3,4,12,13,14&limit=200) | Monthly | Guest; General plus three sectors per base; published growth, separate bases, known Apr 2021 nulls omitted |

Bond ingestion requires the official FRED JSON API and `FRED_API_KEY`; the scheduled workflow checks this secret before ingestion. GDP/FX ingestion prefers its official JSON API when `FRED_API_KEY` is configured;
otherwise it uses the keyless CSV downloads listed above. Configure the key as a
GitHub Actions secret for cloud ingestion (see the deployment guide). No RBI DBIE scraping or paid data service is used. Free access does not
remove provider attribution/licensing requirements.

## Run locally

Use **Python 3.14** to match the verified runtime and deployment setting. PostgreSQL
14+ is required; CI uses PostgreSQL 16. Commands below run from the repository root.

```sh
git clone https://github.com/clevereagle25/indiaeffect.git
cd indiaeffect
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with a real PostgreSQL URL; the database must already exist:

```dotenv
DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require
LOG_LEVEL=INFO
```

Use the SSL options appropriate to your provider/local server. Do not commit `.env`
or `.streamlit/secrets.toml`.

```sh
python scripts/apply_schema.py
python scripts/run_pipeline.py
python -m streamlit run src/indiaeffect/dashboard.py
```

For one dataset: `python scripts/run_pipeline.py --dataset gdp`
(other choices: `cpi`, `repo`, `fx`). `requirements.txt` performs a regular package
install; no editable install or `PYTHONPATH` adjustment is needed.

## Dashboard and SQL analytics

| Page | What it shows | View |
|---|---|---|
| Overview | Latest KPIs, source/date labels, five-year trend grid and operational refresh alerts | `vw_latest_kpis`, `vw_pipeline_health` |
| Inflation | Headline CPI band/rolling average plus independent component breakdown and CSV | `vw_cpi_analytics`, `vw_cpi_components` |
| GDP | Quarterly YoY growth with explicit MoSPI-base or FRED selection | `vw_gdp_analytics` |
| Monetary & FX | Monthly repo, separate real-rate chart and CSV, USD/INR average and YoY movement | `vw_monetary_monthly` |
| Growth & Activity | Published monthly IIP YoY; independent bases/sector selector and filtered CSV | `vw_iip_analytics` |
| Correlations & Lags | Single-base CPI comparisons with repo lags (0–12 months) or FX; Pearson r, sample size and aligned CSV | `vw_monetary_monthly` |
| States & GSDP | Fiscal-year growth/level rankings, multi-state annual trends and CSV; independent base cohorts | `vw_state_gsdp_analytics` |
| Pipeline Health | Compact status table, neutral historical caveats, and actionable warnings | `vw_pipeline_health` |

Streamlit reads **only these eight views** in read-only transactions. Window math
lives in PostgreSQL; UI interactions filter cached results rather than repeatedly
querying the database. Detailed contracts: [analytics](docs/analytics.md),
[pipeline](docs/pipeline.md), [dashboard](docs/dashboard.md).

## Engineering decisions and challenges

- **Repo source trade-off:** ingest the RBI overnight repo rate from the official
  BIS API rather than scraping RBI's DBIE web portal, keeping scheduled GitHub
  Actions runs reliable and avoiding brittle scraping. Upstream BIS publication
  lags remain visible through exact observation dates and Pipeline Health.
- **Base-year separation:** preserve MoSPI CPI/GDP bases and the FRED GDP reference
  as independent series. GDP YoY uses the same quarter a year earlier, never
  cross-base levels or a positional shift across a missing quarter.
- **Idempotent loading:** a unique `(indicator_id, period_start)` key and bound
  `ON CONFLICT` upserts update changed observations only. Unchanged reruns preserve
  both values and update timestamps; no revision-history table is claimed.
- **Validation blocks loading:** reject invalid dates, duplicates, null/nonfinite
  values, implausible bounds and unexpected monthly/quarterly gaps before any
  dataset rows are written. A load failure rolls back the entire dataset while
  a separate transaction records its failure reason.
- **Missing data stays visible:** June–December 2013 published CPI inflation is
  unavailable in the checked API; source-marked April/May 2020 null inflation is
  omitted with warnings. No interpolation or hidden base linking fills these gaps.
- **View-backed caching:** SQL CTEs/window functions compute analytics; the query
  layer allowlists views, binds filter values, caches for 3,600 seconds, and keeps
  cache namespaces separate across configured databases.
- **Connection-pool isolation:** application and fixture schemas use transaction-local
  search paths. Integration tests guard cleanup and verify application tables are
  unchanged, including with a transaction pooler.
- **Operational clarity:** a successful run can still contain stale source data.
  Warnings are persisted and displayed; credentials and raw driver tracebacks are
  excluded from workflow/UI errors.

## Scheduling and deployment

`.github/workflows/pipeline.yml` supports manual dispatch and the requested
`0 2 */5 * *` schedule: **07:30 IST** on days 1, 6, 11, 16, 21, 26 and 31 where
present. This resets each month rather than guaranteeing exactly 120 hours.
Set the GitHub Actions repository secret `DATABASE_URL`, push to the default branch,
and perform a manual run before relying on the schedule.

Community Cloud settings: branch **`main`**, entrypoint
**`src/indiaeffect/dashboard.py`**, Python **3.14**, and a top-level `DATABASE_URL`
TOML secret. See [exact deployment steps](docs/deployment.md).

## Tests and evidence

```sh
python -m pip install ".[dev]"
python -m pytest -q
```

Offline tests cover parsing, source contracts, validation, query safety/caching,
configuration and AppTest rendering. CI provides disposable PostgreSQL for SQL
math, constraints, rollback, logging and idempotency tests. Optional live-view/page
checks require explicitly configured test URLs; see the deployment guide.

The live Streamlit app and scheduled GitHub Actions pipeline are verified and
active, as confirmed by the maintainer. Supporting timestamped local evidence:

- **157 tests passed** with PostgreSQL and live dashboard checks enabled; both
  workflow files passed YAML parsing and actionlint validation.

- **8,057 observations / eight labelled series**; a second full pipeline pass
  changed zero rows and preserved value/update-time fingerprints.
- **Five analytics views** returned nonempty live data.
- **Five dashboard pages** rendered live data; reruns across pages used five cached
  SELECTs total, one per view.
- **Regular clean installation** imported from fresh `site-packages` and rendered
  the live Overview without relying on the development editable installation.

Receipts: [pipeline](docs/verification/live_pipeline_verification.json),
[analytics](docs/verification/live_analytics_verification.json),
[dashboard](docs/verification/live_dashboard_verification.json),
[installation](docs/verification/deployment_verification.json),
[FRED API](docs/verification/fred_api_verification.json),
[hygiene/security](docs/verification/hygiene_verification.json).

## Project layout

```text
src/indiaeffect/     Typed extraction, validation, loading, queries and UI modules
scripts/            Schema application and pipeline CLI entrypoints
sql/                Automatic SQL 01–03 and 05 plus a manual read-only-role template
tests/              Offline, PostgreSQL and Streamlit AppTest coverage
.github/workflows/  CI tests and scheduled/manual ingestion
.streamlit/         Theme, safe error settings and secrets template
docs/               Source contracts, deployment guide, verification and resume bullets
```

The original four-indicator MVP now includes bond yields, published CPI components and IIP growth. Scheduled ingestion and hosted deployment use the account configuration
described in the deployment guide; rate limits, upstream revisions,
source staleness, partial months, unfrozen dependencies and the absence of revision
history remain documented limitations. [Resume bullets](docs/resume_bullets.md).

### v1.1 UX polish

Overview includes a five-year 2×2 Plotly trend grid using the same cached views.
Operational alerts distinguish failed/missed refreshes from historical caveats;
repo staleness allows 75 days. Pipeline Health has a compact six-column table, and
all three detailed indicator pages export their filtered data as CSV.

### Deployment hygiene and least privilege

[Verification receipts](docs/verification/) are grouped separately from guides.
Both workflows use Node 24-compatible `actions/checkout@v7` and
`actions/setup-python@v7`. Streamlit can use a dedicated login with SELECT on only
the eight analytics views; follow the [manual role procedure](docs/deployment.md#manual-least-privilege-streamlit-role).
`sql/04_readonly_role.sql` contains no credentials and is excluded from automatic
schema application. GitHub ingestion retains its separate write-capable credential.

### v1.2 analytical upgrades

CPI charts show a 2–6% tolerance reference band, 4% midpoint and filtered
series-month counts. Real policy rates retain same-month CPI base/segment labels
and have a zero reference line and dedicated export. Correlations use exact
calendar-month matches within one selected CPI segment and date range, never
interpolation or cross-base stitching. Pearson r is descriptive, requires at
least three varying pairs, and does not imply causation. All features reuse
the existing five cached SQL views, with no new API or database privileges.

### v1.2 official API expansion

Seven dataset runs now cover `cpi`, `gdp`, `repo`, `fx`, `bond`, `cpi_components`
and `iip`. The component breakdown reads `vw_cpi_components` separately from
headline CPI, so component values cannot enter real-rate or correlation math.
The monetary view adds the published monthly 10Y yield and exact-month
`bond_10y_minus_repo_pp`; no repo carry-forward is used. The yield is monthly,
while repo is last-published within the month, so the spread is approximate.

[Live source verification](docs/verification/new_sources_verification.json) and
[load/idempotency verification](docs/verification/new_indicators_verification.json)
record the exact contracts, per-series counts and run IDs. These receipts document
local verification; deployment of this update still requires publishing the code
and manually granting the two new views to an existing Streamlit read-only role.


Verified v1.2 expansion locally: **178 bond observations, 661 CPI component
observations and 840 IIP observations** (1,679 total across 21 new series).
Second runs inserted/changed zero rows. **256 tests passed on both Python 3.11
and 3.14**, including PostgreSQL math/run logs and all seven live AppTest pages.


### State-wise GSDP comparison

The `gsdp` dataset uses the existing MoSPI NAS JSON API, verified before
implementation. It preserves native NAS state codes/names, fiscal years,
base/segment and constant-price unit in normalized regional tables. It never
puts annual observations into monthly/quarterly series. SQL computes calendar-
fiscal-year-matched YoY, tied ranks and coverage counts for each base/unit cohort.
Missing latest-year levels are explicit `unavailable` values, never zero-filled.

Verified live coverage is **450 state-year records across 30 States/UTs**,
FY 2011–12 through 2025–26: **435 published levels, 15 unavailable values,
405 computed YoY values**, plus **one same-base national comparator**. The
second ingestion pass changed zero rows and preserved update timestamps.
This is not complete coverage of all Indian jurisdictions. State estimate flags
are absent in the API; revisions and geographic boundary changes need care.

The national GDP API contains multiple estimate vintages without release dates.
All-India shares therefore use only a unique **Final Estimates** record matching
base, segment, unit and fiscal year (currently FY 2022–23); other years remain
blank. Shares are descriptive comparisons across possibly different release
vintages, not a reconciliation of state accounts with national GDP. No state sum
or newer-base GDP is substituted as the denominator. State base 2022–23 is not
currently available from this API.

Run `python scripts/run_pipeline.py --dataset gsdp`; scheduled `--dataset all`
now includes eight datasets. SQL **01 → 02 → 03 → 05** applies automatically;
SQL 04 remains manual. [Source receipt](docs/verification/state_gsdp_sources_verification.json)
and [load receipt](docs/verification/state_gsdp_ingestion_verification.json)
record exact requests, state-code checks and row counts. An existing Cloud
read-only role needs a manual SELECT grant on the new analytics view.


State-comparison verification: **307 tests passed on Python 3.11 and 3.14**
with no skips, including isolated PostgreSQL storage/rank/growth/share tests and
all eight live Streamlit AppTest pages. No scraping or automatic role/grant
changes were introduced.

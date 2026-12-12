# Streamlit dashboard

Start locally from the repository root after installing the project dependencies:

```sh
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m streamlit run src/indiaeffect/dashboard.py
```

The dashboard is read-only. Ingestion and schema setup remain separate commands.

## Configuration

The dashboard resolves `DATABASE_URL` in this order:

1. Exported environment variable.
2. Repository-root `.env`.
3. Top-level `st.secrets["DATABASE_URL"]`.

Use a SQLAlchemy URL with the psycopg driver:

```toml
DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE?sslmode=require"
```

For local Streamlit secrets, copy `.streamlit/secrets.toml.example` to
`.streamlit/secrets.toml` and replace the placeholders. The real secrets file is
ignored by git. Streamlit Community Cloud can use the same top-level TOML secret;
the live app is active. No database URL is displayed or logged.

The standalone ingestion scripts retain their existing environment/`.env` behavior;
Streamlit secrets support belongs only to the dashboard query layer.

## Pages

| Page | PostgreSQL view | Behavior |
|---|---|---|
| Overview | `vw_latest_kpis`, `vw_pipeline_health` | Four KPI cards, a cached five-year 2×2 trend grid, all-series details, and operational refresh alerts |
| Inflation | `vw_cpi_analytics`, `vw_cpi_components` | Multi-series base selector, date range, separate Plotly CPI/rolling-average traces |
| GDP | `vw_gdp_analytics` | Explicit MoSPI-base/FRED selector, date range, quarterly YoY bar chart |
| Monetary & FX | `vw_monetary_monthly` | CPI-basis selector, date range, repo/real-policy chart, FX monthly-average and YoY charts, coverage table |
| Correlations & Lags | `vw_monetary_monthly` | Single CPI base/segment, exact monthly lag alignment, Pearson r/n and paired CSV |
| Growth & Activity | `vw_iip_analytics` | Published monthly General/sectoral IIP YoY, independent base selector and CSV |
| States & GSDP | `vw_state_gsdp_analytics` | Fiscal-year growth/level ranks, multi-state annual history, cohort selector, separate ranking/history CSV exports |
| Pipeline Health | `vw_pipeline_health` | Compact status/time/rows/duration table; neutral historical caveats and actionable warnings |

The Overview prefers current MoSPI CPI/GDP base series and labels them explicitly.
If a preferred series is absent, it shows the latest available series in that
indicator family with its own name/source. No other series is substituted into
historical charts or economic calculations.

Dates in pipeline status tables are shown in Asia/Kolkata time. The banner flags failed latest attempts or missed refreshes (no successful run,
a success older than six days, or a dataset absent from otherwise populated run
history). Known CPI gaps and other source warnings never trigger it; a running
attempt with a recent success is not an alert. That six-day threshold (five-day schedule plus one-day grace) is a dashboard operational policy; a recent
successful run does not imply the upstream economic observations are current.

## Query/cache boundary

`src/indiaeffect/queries.py` contains the only dashboard database reads. Its fixed
registry permits exactly the eight analytics views. SQL filter values use bound
parameters; view/column identifiers come from the registry, never widget input.
Each connection begins a PostgreSQL **read-only transaction**. The dashboard never
reads ingestion base tables, runs migrations, or fetches external provider data.

View results use `@st.cache_data(ttl=3600)` and engines use `@st.cache_resource`.
A SHA-256 fingerprint of the configured database URL partitions cache namespaces;
the actual URL is excluded from function hashing/representation. Changing database
credentials/configuration cannot return another database's cached result. The
cache contains public economic-view results, not user-specific records.

Each page fetches its full cached view and applies date/series filters locally,
so changing controls reuses results. Optional parameterized SQL date/series filters
are also available through `fetch_view(...)`. Cached results are copies, protecting
other sessions from accidental presentation changes. New ingestion results can
take up to one hour to appear. No UI control clears global caches on every rerun.

## Presentation and missing values

Economic growth and rolling-window math is computed in SQL. KPI differences, CPI rolling
averages, GDP YoY, real policy rates and FX YoY all come from the SQL views.
Python additionally counts inflation-band observations and computes descriptive correlations from calendar-aligned cached view rows.

CPI traces remain separate per base **and** Back/Current segment. Plotly receives
null positions for missing calendar months, with `connectgaps=False`, preventing
lines across unavailable months. Rolling averages stay blank when the SQL view
returns null. GDP uses bars for one selected provider/base at a time.

Monetary charts preserve separate CPI bases. Repo/FX values repeated across CPI
basis rows in the aligned view are displayed once per month, while real-policy
traces retain their CPI identity. Dates/counts and a partial-month notice remain
visible. No interpolation, forward fill, cross-base linking or client-side growth
calculation occurs. KPI deltas for percent-valued series are percentage points;
USD/INR deltas are INR/USD. Delta colors are neutral to avoid implying that higher
inflation or a weaker rupee is automatically favorable.

## Failure handling and tests

Empty views and empty selections produce plain-language messages. Query failures
show a controlled public message; server logs record the exception class only.
Unexpected page-render failures are caught by a shared boundary. Raw pipeline error
messages are excluded from UI tables, credential-shaped warning strings are
redacted, and `.streamlit/config.toml` disables detailed exception display.

`tests/test_queries.py` verifies view allowlisting, parameter binding, configuration
precedence, cache reuse/copies/database isolation, and sanitized failures.
`tests/test_dashboard.py` runs AppTest against every page, including empty/error
states, navigation, date/base selectors and missing-month chart breaks. Synthetic
fixtures live in `tests/dashboard_fixtures.py` and do not contain real observations.

`verification/live_dashboard_verification.json` records real PostgreSQL rendering for all five
pages plus the navigation entry point, server health, unchanged database tables,
and **five SELECTs total** across all pages and repeated reruns. Browser inspection
also confirms the actual local app renders its cards, charts and status warnings.

Official references: [Streamlit navigation](https://docs.streamlit.io/develop/api-reference/navigation/st.navigation),
[data cache](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.cache_data),
[secrets](https://docs.streamlit.io/develop/api-reference/connections/st.secrets),
and [Plotly line charts](https://plotly.com/python/line-charts/).

For live pytest smoke tests, export `DASHBOARD_LIVE_DATABASE_URL` securely.
`tests/test_dashboard_live.py` renders every page against populated views without
mocking the query layer. `docs/dashboard_overview.png` is a browser-captured preview.

## v1.1 UX and alert polish

Overview places four Plotly trends in a 2×2 grid below the KPI cards: CPI, GDP YoY,
monthly repo, and USD/INR monthly average. Its five-calendar-year window is anchored
to the current Asia/Kolkata date, so stale history is not presented as current.
CPI bases/segments and GDP bases/FRED reference are separate traces. GDP uses
quarterly bars; monthly lines retain explicit gap breaks. Empty trend histories
leave KPI cards available and show neutral missing-data captions.

The grid uses the existing cached CPI, GDP and monetary-view functions. All pages
and reruns still require only five initial view SELECTs total (one per existing
view); the grid adds no SQL statement or round trip beyond these shared cache fills.

The Overview banner is operational-only: a failed latest run is an error; a missed
six-day refresh deadline/no successful run is a warning. Empty installation history
is informational. Historical CPI notes and routine source coverage never trigger
this banner. Pipeline Health classifies known CPI June–December 2013 and explicit
April/May 2020 omissions as `st.info`. Unrecognized quality issues and real source
staleness remain warnings; failed runs remain errors.

Repo source staleness is now 75 days. Health re-evaluates legacy repo warning dates
under this current policy, hiding obsolete within-threshold warnings and updating
stale ones, while leaving persisted pipeline history untouched.

The health table has six compact, full-width columns: Dataset, Status, Last Run
(IST), Last Success (IST), Rows, Duration. Dataset labels are uppercase, dates are
compact IST timestamps, Rows means processed observations, and duration is shown
in seconds (blank while running).

Inflation, GDP and Monetary & FX offer UTF-8 CSV downloads of the current date and
series selection, with no extra query or download-triggered rerun. Monetary export
retains displayed repo/FX months; when a specific CPI basis is selected, other CPI
and real-policy fields are blanked rather than exporting the wrong basis. All-bases
exports preserve labelled overlapping rows from the view.

## v1.2 analytical upgrades

Inflation shows the 2–6% reference tolerance band and dashed 4% target, with
filtered counts below, within (inclusive boundaries) and above the band. Counts
represent series-months; overlapping bases are counted separately.

Monetary & FX has separate nominal and real-rate charts. The latter includes
a zero reference line and a dedicated filtered CSV export. The existing
`vw_monetary_monthly` already subtracts same-month CPI from repo separately for
each labelled CPI base/segment. No sixth view or read-only grant is required.

Correlations & Lags uses that same cached view and selects exactly one CPI
base/segment. Repo lag L joins repo at t−L to CPI at t by exact calendar month,
with both dates inside the selected range and segment. FX comparisons use
same-month average or YoY change. Missing/nonfinite pairs are omitted without
filling or interpolation. Pearson r requires at least three pairs and variation
in both series; otherwise it is undefined. The paired sample and dates can be
downloaded as CSV. Correlation is descriptive and does not imply causation.


## v1.2 official API expansion

The Inflation page includes an independent component breakdown with its own
series/date controls and CSV; headline CPI remains the only input to real policy
rates and correlations. The Monetary & FX page adds a fifth chart for published
monthly 10Y yields and exact-month 10Y-minus-repo spreads, with its own CSV.
Growth & Activity is the seventh page and reads published IIP YoY growth only.

The query allowlist now has eight views, including the state comparison view. Overview still uses its five original
cached reads; visiting every page fills eight caches total. No chart calls an
external API. Two new view grants are manual administrator work for an existing
Cloud read-only role (see deployment instructions); no roles or credentials are
changed by schema application. Pipeline Health and the Overview refresh banner
track all eight datasets. Exact source-null IIP April 2021 and known component
coverage notices appear as neutral information; actual failed attempts stay errors.


## State GSDP page

The eighth page uses one additional cached read-only view. A base/segment/unit
selector scopes both ranking and history. Fiscal-year and growth/level selectors
control ranked bars; Top 10/All selects eligible published observations only,
with deterministic name sorting for ties. The SQL view preserves tied ranks and
coverage counts. Explicit unavailable levels and first-year growth are not zero.

Ranking CSV contains the displayed eligible FY/cohort/measure selection. The
comparison history CSV contains all years for the selected States/UTs within
that same cohort, including explicit nulls. Annual trend traces insert missing
fiscal-year positions solely to break lines (`connectgaps=False`); no monthly
resampling or economic value interpolation is used. All-India comparison values
are included in CSV only where a unique same-base Final Estimates denominator
exists. Data are read from the view, never APIs or ingestion tables.

Coverage is 30 verified States/UTs; the latest FY has 15 published values. The
UI names unavailable jurisdictions, labels the fiscal-year/base and missing
estimate/provisional metadata, and warns about revisions and geography changes.
Known coverage limitations are neutral Pipeline Health information; failed loads
and missed scheduled refreshes remain operational alerts for all eight datasets.

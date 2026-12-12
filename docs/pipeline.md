# Ingestion pipeline

Install the package, configure `.env`, and apply the additive migration first:

```sh
.venv/bin/python scripts/apply_schema.py
.venv/bin/python scripts/run_pipeline.py
.venv/bin/python scripts/run_pipeline.py --dataset gdp
# Also available without relying on a generated console-script wrapper:
.venv/bin/python -m indiaeffect.pipeline --dataset fx
```

Choices are `all` (default), `cpi`, `gdp`, `repo`, `fx`. The command exits nonzero
if any dataset fails, while continuing other datasets after a data/source failure.
It reads the repository-root `.env`; exported environment values take precedence.
The engine uses transaction-local `public` schema selection, including through
transaction poolers such as Neon/PgBouncer. An unavailable database cannot receive
a run log; this is reported as an infrastructure failure with a nonzero exit.

## Source identity and coverage

Only endpoints/fields documented in `data_sources.md` are used. MoSPI requests
validate `statusCode`, records and pagination metadata on every page; changed
pagination counts fail the dataset instead of accepting an inconsistent snapshot.
HTTP GETs use connect/read timeouts and bounded retry counts for transient failures
and rate limits. Provider Retry-After headers are respected.

CPI has three independent published-inflation series: base-2012 Back
(Jan 2012–May 2013), base-2012 Current (Jan 2014–Dec 2025), and base-2024
(from Jan 2026). June–December 2013 is unavailable in the verified published
inflation field. April/May 2020 source-marked null inflation is omitted, explicitly
warned, and never imputed. These are the only intentional CPI omissions.

GDP has three independent YoY series: MoSPI base 2011–12, MoSPI base 2022–23,
and FRED/IMF `NGDPRNSAXDCINQ`. Compute `100*(level[t]/level[t-4]-1)` by matching
the **same calendar quarter one year earlier**, within one provider/base series.
Require positive finite levels, unique quarter keys, contiguous inputs and a full
year of warmup. Sort before calculation. MoSPI fiscal Q1 maps to April; Q4 maps to
January of the following year. Warmup periods are not loaded as growth values.
MoSPI's initial unsupported YoY quarter is covered only by the separate FRED
reference, never by a hidden fallback/coalescing operation.

The repo series is BIS `D.IN`; USD/INR is Federal Reserve H.10 via FRED `DEXINUS`.
Known provider daily missing markers are omitted. Dates are still validated before
omitting a missing value, and duplicate daily keys fail even if one value is missing.
No source prices/rates are zero-filled, forward-filled or interpolated.

## Validation gate

Every series in a dataset must pass before **any** metadata/observations are loaded:

- Dates must exist, be canonical, fall within requested coverage and not be future
  dated. Monthly/quarterly dates must align to period starts.
- Reject empty series, duplicate series/source identities and duplicate observation
  keys. Require expected coverage start and any declared archived coverage end.
- Reject null/non-numeric/nonfinite values. Bounds (inclusive): CPI −20 to 50%,
  GDP YoY −50 to 60%, repo 0 to 30%, USD/INR 1 to 200 INR/USD. These broad
  engineering sanity limits are explicit project policy, not statistical forecasts.
  Unexpected legitimate extremes require a reviewed policy change.
- Unexpected monthly/quarterly gaps are failures. Only the exact documented CPI
  source omissions are allowed, with warnings. GDP input-level gaps fail before
  computing growth, preventing comparisons across missing quarters.
- Daily spacing over seven calendar days produces a warning, since the MVP has
  no verified market/holiday calendar. It is a heuristic, not proof of completeness.
- Staleness thresholds are 75 days for monthly CPI, 200 days for quarterly GDP,
  75 days for repo, and 14 days for daily FX, measured from period start. Source lag produces
  warnings rather than rejecting otherwise valid historical data. Archived CPI
  segments have a required end instead of an inappropriate freshness check.

## Transactions, upserts and run logging

A `running` record is committed before extraction. Extraction/validation never
writes observations. Validated data and the `success` status commit in one
transaction per dataset. If any series load fails, the entire dataset transaction
rolls back; a separate transaction records `failed`, zero loaded rows and a safe
reason. Unchanged existing observations survive a later validation/source failure.
A hard process kill can leave a visible `running` row; automatic recovery of
abandoned runs is outside this milestone.

Natural conflict key is `(indicator_id, period_start)`. Parameterized SQL inserts
new values and updates changed values. Unchanged values are no-ops, preserving
`last_updated_at`. Source/unit/frequency identity conflicts fail rather than silently
reinterpreting existing history. Data missing from a later source response is not
deleted; source removals need a separate reviewed reconciliation policy.

`pipeline_runs` includes:

- `rows_processed`: number of validated observations submitted on success.
- `rows_loaded`: observations inserted or changed, excluding unchanged rows.
- `started_at`, `finished_at`, and generated `duration_seconds`: wall-clock elapsed
  time, including extraction, validation, database work and lock waiting.
- `warnings`: JSON array containing source coverage, gap and staleness messages.
- `error_message`: controlled validation reason or sanitized exception class/HTTP
  status. Driver/provider exception bodies and credentials are never stored.

Transactional advisory locks serialize writes for each dataset. Extraction occurs
before locking, so concurrent refreshes can fetch different snapshots; schedule
only one refresh per dataset until provider revision ordering is verified.

```sql
SELECT run_id, dataset, status, rows_processed, rows_loaded,
       duration_seconds, warnings, error_message
FROM public.pipeline_runs
ORDER BY run_id DESC;
```

## Tests and live verification

`pytest` runs offline contracts and validation tests. Export `TEST_DATABASE_URL`
securely to enable real PostgreSQL tests. The pipeline integration suite uses a
unique schema, sets its search path **within every transaction**, qualifies cleanup,
and checks that public application tables are unchanged. CI supplies PostgreSQL 16.
Never use session-level schema state as isolation through a transaction pooler.

`verification/live_pipeline_verification.json` records two successful full live passes. It compares
per-series counts, all stored values and update timestamps; the second pass must
have zero changed rows and no duplicate keys. Overlapping base/reference series
are counted independently and must remain labelled as such in the dashboard.

Final verified load on 11 December 2026: 8,057 observations across eight explicit
series (CPI 169; GDP 126 including overlapping bases/reference; repo 4,030;
USD/INR 3,732). The second full pass changed zero rows and preserved all value
and update-time fingerprints. Both passes' four run records include durations
and warnings. Bounds/malformed-input tests confirm failed validation writes no
indicator rows and commits a failure reason to the run table.

FRED transport now prefers the official JSON API whenever `FRED_API_KEY` is
configured in the environment or CLI-loaded `.env`. It uses 5/20-second connect/read
inactivity limits and two retries; keyless CSV remains the unconfigured fallback.
Both transports feed the same GDP/FX transforms. See `deployment.md` for details.


## v1.2 official API datasets

Run `--dataset bond`, `--dataset cpi_components` or `--dataset iip`; `all` includes
all seven datasets. Bond requires `FRED_API_KEY` and uses the shared JSON client.
All use the existing atomic validation/upsert/run-log boundary. Engineering bounds
are bond 0–30%, component inflation −50–100%, IIP growth −100–500%; freshness
thresholds are 100, 75 and 100 days respectively. Bounds are broad sanity gates,
not statistical limits or economic forecasts. Verified historical ends suppress
staleness for discontinued base segments. Coverage caveats remain persisted and
are shown neutrally in Pipeline Health; new failures remain errors.

See [verified contracts](data_sources.md#v12-official-api-expansion--verified-12-december-2026)
for exact source-labelled omissions. Only published YoY values are ingested; no
weighting, backfilling or cross-base derivation is performed. The April 2021 IIP
source nulls are explicitly permitted gaps, while all other nulls/gaps block loads.


## Annual regional GSDP

`--dataset gsdp` uses a typed annual batch and its own pre-load validation and
transactional loader, sharing the standard `pipeline_runs` lifecycle. The batch
contains all 450 source state-year rows (435 published, 15 latest-FY nulls) and
one conservative national comparator. `rows_processed=451` counts source storage
rows, not derived YoY or ranks. Second runs update no unchanged values/timestamps.

Native state codes/names are verified against documented API `state_code`
filters. Validation requires all 30 verified jurisdictions, contiguous fiscal-year
keys from 2011, correct base/segment/unit, positive finite levels ≤100,000,000
crore and implied YoY between −50% and 100%. These are broad engineering gates.
Only explicit latest-FY nulls are permitted; historical nulls/gaps fail. Annual
staleness is a warning when latest history is over one completed fiscal year
behind. The five-day operational refresh policy still applies to the dataset.

Regional observations and national denominators commit atomically with success
logging. State identity conflicts, disappeared previously accepted national Final
Estimates or failed writes roll back all regional changes and persist a failure.
Unique keys and `IS DISTINCT FROM` upserts prevent duplicate or timestamp churn.
No revision history or unprovided source release timestamp is invented.

# Data source verification

Checked **10 December 2026 (Asia/Kolkata)** using official documentation and
unauthenticated HTTP requests. “Live verified” means HTTP 200 **and the expected
payload**, not just a reachable URL. Spot checks establish availability, not
an audited gap-free history or an uptime guarantee. No ingestion runs yet.

## Recommended sources and alternatives

| Dataset / choice | Exact request URL | Format / frequency | API key | Verification and caveats |
|---|---|---|---|---|
| CPI inflation, MoSPI / e-Sankhyiki, historical base 2012 | [2012 headline CPI](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2012&level=Group&year=2012&state_code=99&sector_code=3&group_code=0&subgroup_code=0.99&limit=100) | JSON; monthly; inflation in percent | None for guest requests | **Live verified:** all 12 months of 2012 have index and inflation values. A separate 2025 query returned 12 months. Choose All India / Combined / General, not CPI food or industrial workers. Page through `meta_data.totalPages`; inspect `statusCode` as well as HTTP status. |
| CPI inflation, MoSPI / e-Sankhyiki, current base 2024 | [October 2026 headline CPI](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2024&year=2026&month_code=10&state_code=1&sector_code=3&division_code=0&limit=10) | JSON; monthly | None for guest requests | **Live verified:** one All India / Combined / CPI (General) record. State codes and response fields differ from base 2012. Keep bases separate; any combined dashboard needs a visible methodology break. A historical linking policy is **not yet verified**. |
| GDP growth, MoSPI / e-Sankhyiki, historical base 2011–12 | [Quarterly GDP levels, FY 2011–12 and 2012–13](https://api.mospi.gov.in/api/nas/getNASData?indicator_code=5&base_year=2011-12&frequency_code=Quarterly&year=2011-12,2012-13&limit=10) | JSON; quarterly; constant/current price levels in ₹ crore | None for guest requests | **Live verified:** 8 quarters, indicator explicitly labelled Gross Domestic Product. Derive real YoY growth as `100 * (constant_price[t] / constant_price[t-4] - 1)` using four matching quarters from the same base. Indian fiscal Q1 is Apr–Jun; FY 2011–12 Q4 is Jan–Mar 2012. Jan–Mar 2012 YoY requires FY 2010–11 Q4, whose availability in this API is **unverified**. |
| GDP growth, MoSPI / e-Sankhyiki, current base 2022–23 | [FY 2026–27 quarterly GDP](https://api.mospi.gov.in/api/nas/getNASData?indicator_code=5&base_year=2022-23&frequency_code=Quarterly&year=2026-27&limit=10) | JSON; quarterly levels | None for guest requests | **Live verified:** fiscal Q1 and Q2; `constant_price` available. Derive YoY within the same base, handle revised releases, and retain explicit base metadata. Do not concatenate old/new GDP levels for a growth calculation. |
| Repo rate, direct BIS (preferred over DBnomics mirror) | [BIS D.IN since 2012](https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN?startPeriod=2012-01-01&format=csvfile) | SDMX CSV; daily, end of period; percent per year | None in tested request | **Live verified:** 5,393 rows including missing dates; first nonmissing 2012-01-02, last nonmissing **2026-10-19**. BIS identifies the India series as the official overnight repo rate since 2001. Source currently lags the check date; do not label it “today’s rate”. Weekly publication differs from daily observation frequency. `NaN` and missing-status rows are not zero. The tested v1 route works; official docs now advertise v2, so future-version migration remains to be checked. |
| USD/INR, FRED DEXINUS (keyless MVP download) | [FRED CSV since 2012](https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS&cosd=2012-01-01) | CSV; daily business observations; INR per USD | None for this graph download | **Live verified:** header `observation_date,DEXINUS`; returned 2012-01-03 through **2026-12-04**. Federal Reserve H.10 New York noon buying rate, not RBI reference rate or a live trading quote. Missing values/holidays must not be zero-filled. This is a download endpoint, not the documented FRED API contract. |
| USD/INR, documented FRED API | [JSON observations request](https://api.stlouisfed.org/fred/series/observations?series_id=DEXINUS&file_type=json&observation_start=2012-01-01) | JSON (also XML, XLSX, zipped CSV); daily | **Required:** add your registered `api_key` | Endpoint and series **verified in official docs**; authenticated GDP/FX extraction is now **live verified** using a local key. See `verification/fred_api_verification.json` for the separate database-load status. Preferred if an API contract is required. |
| GDP fallback, FRED IMF real GDP NGDPRNSAXDCINQ | [Quarterly levels CSV including 2011](https://fred.stlouisfed.org/graph/fredgraph.csv?id=NGDPRNSAXDCINQ&cosd=2011-01-01) | CSV; quarterly; millions of domestic currency, not seasonally adjusted | No key for CSV; key required for FRED API | **Live verified:** starts 2011-01-01 in this request, ends 2026-04-01. Full FRED table dates to 2004-04-01, providing a possible Jan–Mar 2012 YoY fallback. This is a level series, not a published growth series. Revisions, rebasing, source coverage and latest-release lag require care; do not mix with MoSPI levels in a single calculation. |
| Repo alternative, DBnomics BIS mirror | [DBnomics BIS/WS_CBPOL/D.IN](https://api.db.nomics.world/v22/series/BIS/WS_CBPOL/D.IN?observations=1) | JSON; daily | None in tested request | **Live verified, stale:** indexed 2025-07-10; final observation 2025-07-07. Good historical fallback, unsuitable for the current dashboard without a freshness alert. Values include string `NA`; align `period` and `value` arrays. |
| World Bank inflation fallback | [FP.CPI.TOTL.ZG, India since 2012](https://api.worldbank.org/v2/country/IND/indicator/FP.CPI.TOTL.ZG?format=json&date=2012:2026) | JSON; **annual** | None | **Live verified**, but does **not** meet monthly MVP frequency. Do not manufacture monthly data from annual values. |
| World Bank GDP fallback | [NY.GDP.MKTP.KD.ZG, India since 2012](https://api.worldbank.org/v2/country/IND/indicator/NY.GDP.MKTP.KD.ZG?format=json&date=2012:2026) | JSON; **annual** | None | **Live verified**, but does **not** meet quarterly MVP frequency. An API frequency parameter does not turn this annual series into quarterly GDP. |

All tested recommended downloads were free to access. Cite providers and review
provider terms before publishing; free access does not imply unrestricted reuse.

## Official documentation and verified field contracts

- [Current CPI OpenAPI specification](https://esankhyiki.mospi.gov.in/layout/swagger_user_cpi.yaml)
  and [CPI API tab](https://esankhyiki.mospi.gov.in/macroindicators?product=cpi&tab=api).
  Version 2.0.0 documents guest access, per-IP rate limits, `limit` 10–100 and
  1-based `page`. HTTP 200 can contain no data. The old CPI user manual describes
  an older endpoint and token policy; it is not the implementation contract.
- [CPI base-2012 code metadata](https://api.mospi.gov.in/api/cpi/getCpiFilterByLevelAndBaseYear?base_year=2012&level=Group)
  returned All India=99, Combined=3, General=0, General-Overall=0.99. These are
  observed codes, not inferred. Base 2024 uses All India=1 and division=0 for
  CPI (General), confirmed by the response above.
- CPI base 2012 actual fields: `baseyear`, `year`, `month`, `state`, `sector`,
  `group`, `subgroup`, `index`, `inflation`, `status`. Base 2024 uses `base_year`
  and `division`, adds `series`, and has different classification fields.
  Numeric data are strings; treat nulls explicitly. Preserve source base and
  provisional/final status in the ingestion contract even without revision history.
- [Current NAS OpenAPI specification](https://esankhyiki.mospi.gov.in/layout/swagger_user_nas.yaml)
  documents optional guest authentication, `indicator_code`, fiscal `year`,
  `frequency_code`, `base_year`, and pagination (`limit` up to 200).
  Actual GDP fields: `base_year`, `series`, `year`, `indicator`, `frequency`,
  `revision`, `quarter`, `current_price`, `constant_price`, `unit`.
  The checked sample has null `revision`; a reliable revision-selection rule and
  a continuous same-base quarterly history are **not yet fully verified**.
- [FRED observations API](https://fred.stlouisfed.org/docs/api/fred/series_observations.html)
  and [API key rules](https://fred.stlouisfed.org/docs/api/api_key.html).
  JSON observations contain `date` and `value`; missing values may be `.`.
  [DEXINUS series definition](https://fred.stlouisfed.org/series/DEXINUS) and
  [real GDP metadata/history](https://fred.stlouisfed.org/data/NGDPRNSAXDCINQ).
- [BIS India series](https://data.bis.org/topics/CBPOL/BIS%2CWS_CBPOL%2C1.0/D.IN),
  [policy-rate methodology](https://www.bis.org/pages/statistics/cbpol-doc.pdf),
  [API documentation](https://stats.bis.org/api-doc/v2/), and
  [permitted use](https://data.bis.org/help/legal).
  Tested CSV fields include `FREQ`, `REF_AREA`, `TIME_PERIOD`, `OBS_VALUE`,
  `OBS_STATUS`, `UNIT_MEASURE`, `UNIT_MULT`, `COMPILATION`, `SOURCE_REF`.
- [DBnomics API documentation](https://docs.db.nomics.world/web-api/): inspect
  `series.docs[0].period`, `value`, and `indexed_at`; a working mirror can be stale.
- [World Bank API authentication](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api)
  and [query structures/frequencies](https://datahelpdesk.worldbank.org/knowledgebase/articles/898581).

## Ingestion decisions still required

Use MoSPI CPI and quarterly real GDP, direct BIS repo, and FRED USD/INR. Keep
separate internal series codes for bases and transformations. No source metadata
is seeded in the database until each ingestion contract is implemented.

Before a full historical load, enumerate all pages, check coverage/gaps from
2012, verify overlapping old/new bases and revision precedence, and explicitly
choose how to display series breaks. For GDP, either leave the initial unverified
YoY quarter missing or use a consistently defined fallback series for its entire
history. Never label a mixed-base calculation as verified growth.

## Full-ingestion verification (11 December 2026)

Full-history extraction revealed limitations that the earlier spot checks did not:

- Omitting CPI `series` returns overlapping Back/Current records for Jan–May 2013.
  The implementation queries [Back, 2012–2013](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2012&level=Group&series=Back&year=2012,2013&state_code=99&sector_code=3&group_code=0&subgroup_code=0.99&limit=100)
  and [Current, 2014 onward](https://api.mospi.gov.in/api/cpi/getCPIData?base_year=2012&level=Group&series=Current&year=2014,2015,2016,2017,2018,2019,2020,2021,2022,2023,2024,2025&state_code=99&sector_code=3&group_code=0&subgroup_code=0.99&limit=100)
  separately. Current/Back are verified values from the existing metadata API.
  **No duplicate is silently discarded.**
- Back-series published inflation ends in May 2013; the Current series returns
  null inflation throughout 2013. The checked API therefore does **not** provide
  published inflation for June–December 2013. The pipeline leaves that coverage
  gap explicit, keeps Back/Current as separate series, and emits a run warning.
- For April/May 2020 the headline API supplies an index but `inflation: null` and
  `status: F*`. These exact source-labelled unavailable inflation periods are
  omitted with a warning; they are not filled from imputed indices. All other
  null inflation values in a requested segment fail the dataset. MoSPI's
  [June 2020 release](https://www.mospi.gov.in/sites/default/files/press_release/CPI%20Press%20Release%20June%202020.pdf)
  documents the special imputation exercise; the [CPI warehouse](https://www.cpi.mospi.gov.in/Default1.aspx)
  provides related metadata. The live API's missing inflation remains authoritative
  for this pipeline, even where an index is available.
- MoSPI GDP base 2011–12 currently yields growth through calendar Q3 2025;
  base 2022–23 supplies a separate, more recent series. FRED GDP is always loaded
  as an independent reference/fallback series with history from Q1 2012. No
  source/base is spliced into another series and no release is chosen arbitrarily
  from duplicate quarter keys.

The migration and pipeline preserve these limitations as metadata and persisted
warnings. See `pipeline.md` for validation policy and the live verification receipt
for exact per-series counts, dates, fingerprints, and run IDs.

## FRED JSON transport update

The shared FRED adapter now prefers the official observations API when
`FRED_API_KEY` is set, and retains CSV only when no key is configured. Exact GDP
JSON request (add your key privately):
[NGDPRNSAXDCINQ observations](https://api.stlouisfed.org/fred/series/observations?series_id=NGDPRNSAXDCINQ&file_type=json&observation_start=2011-01-01).
USD/INR uses the documented DEXINUS JSON request above. Both use documented
`count`, `offset`, `limit`, and `observations[].date`/`value`; missing `.` values
are passed to the existing indicator-specific validation/transform policy.
See `deployment.md` for key configuration, retry bounds and cloud verification.

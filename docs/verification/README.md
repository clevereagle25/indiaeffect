# Verification receipts

This directory holds the timestamped local verification records for pipeline
idempotency, SQL analytics, dashboard rendering, package installation and FRED
JSON ingestion. Historical fields describe what was checked **at that time**;
for example, an older receipt's hosted-execution flag is not a current deployment
status. Current status is documented in [deployment.md](../deployment.md): the
[Streamlit app](https://indiaeffect.streamlit.app) and scheduled GitHub Actions
pipeline are verified and active, as confirmed by the project maintainer.

Keep future `*_verification.json` files here, not directly under `docs/`. Do not
store secrets, connection strings, credentials or raw exception bodies in receipts.

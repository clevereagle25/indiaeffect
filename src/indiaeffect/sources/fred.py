"""Shared FRED transport: official JSON with a key, keyless CSV otherwise."""
from __future__ import annotations
import logging
import os
from typing import Any

import requests

from indiaeffect.models import DataError
from indiaeffect.sources.common import HttpClient, csv_records

logger = logging.getLogger(__name__)
API_URL = "https://api.stlouisfed.org/fred/series/observations"
CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
TIMEOUT = (5, 20)
PAGE_LIMIT = 10000


def _request(client: HttpClient, url: str, params: dict[str, Any]) -> requests.Response:
    try:
        return client.get(url, params, timeout=TIMEOUT)
    except requests.RequestException as error:
        status = error.response.status_code if error.response is not None else None
        # Request exceptions and FRED error bodies may contain the API key/URL.
        raise DataError(f"FRED request failed ({type(error).__name__}, HTTP {status}); verify API credentials and source availability") from None


def fetch_records(client: HttpClient, series_id: str, start_date: str, *, require_api_key: bool = False) -> list[dict[str, str]]:
    """Normalize transports to the existing CSV transform contract, without imputation.

    The CLI loads .env before extraction. A configured key is authoritative:
    authentication/API failures never silently fall back to the blocked CSV host.
    """
    key = os.getenv("FRED_API_KEY", "").strip()
    if not key and require_api_key:
        raise DataError("FRED_API_KEY is required for official JSON bond ingestion")
    if not key:
        logger.info("FRED series=%s transport=CSV (FRED_API_KEY not configured)", series_id)
        return csv_records(_request(client, CSV_URL, {"id": series_id, "cosd": start_date}),
                           {"observation_date", series_id})
    logger.info("FRED series=%s transport=official JSON API", series_id)
    records: list[dict[str, str]] = []
    expected_count: int | None = None
    offset = 0
    for _ in range(100):
        response = _request(client, API_URL, {
            "series_id": series_id, "api_key": key, "file_type": "json",
            "observation_start": start_date, "sort_order": "asc",
            "limit": PAGE_LIMIT, "offset": offset,
        })
        try:
            payload = response.json()
        except ValueError:
            raise DataError("FRED API returned a non-JSON response") from None
        if not isinstance(payload, dict) or "error_code" in payload:
            raise DataError("FRED API returned an error envelope; verify API credentials")
        rows = payload.get("observations")
        count, reported_offset, limit = (payload.get(name) for name in ("count", "offset", "limit"))
        if (any(type(value) is not int for value in (count, reported_offset, limit))
                or count <= 0 or reported_offset != offset or not 1 <= limit <= PAGE_LIMIT
                or not isinstance(rows, list) or not rows or len(rows) > limit):
            raise DataError("FRED API pagination or observations are missing/malformed")
        if expected_count is None:
            expected_count = count
        if count != expected_count or len(records) + len(rows) > count:
            raise DataError("FRED API pagination count changed or is inconsistent")
        for row in rows:
            if not isinstance(row, dict) or "date" not in row or not isinstance(row.get("value"), str):
                raise DataError("FRED API observation fields are missing/malformed")
            records.append({"observation_date": row["date"], series_id: row["value"]})
        if len(records) == count:
            return records
        if len(rows) != limit:
            raise DataError("FRED API returned an incomplete intermediate page")
        offset += len(rows)
    raise DataError("FRED API pagination safety limit exceeded")

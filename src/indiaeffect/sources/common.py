"""HTTP and parsing helpers for the documented source contracts."""
import csv
import io
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from indiaeffect.models import DataError


class BoundedFredRetry(Retry):
    """Respect rate-limit headers without sleeping for unbounded provider delays."""
    def get_retry_after(self, response: Any) -> float | None:
        delay = super().get_retry_after(response)
        return min(delay, 10) if delay is not None else None


class RedactFredKey(logging.Filter):
    """urllib3 retry/debug messages can include query strings containing API keys."""
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = re.sub(r"(?i)(api_key(?:=|%3D))[^&\s]+", r"\1[REDACTED]", message)
        if redacted != message:
            record.msg, record.args = redacted, ()
        return True


_FRED_KEY_FILTER = RedactFredKey()


class HttpClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=frozenset({"GET"}), respect_retry_after_header=True)
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        fred_retry = BoundedFredRetry(total=2, connect=2, read=2, status=2, other=0,
            backoff_factor=1, backoff_max=5, status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}), respect_retry_after_header=True, raise_on_status=False)
        for host in ("https://api.stlouisfed.org/", "https://fred.stlouisfed.org/"):
            self.session.mount(host, HTTPAdapter(max_retries=fred_retry))
        for name in ("urllib3.connectionpool", "urllib3.util.retry"):
            logger = logging.getLogger(name)
            if _FRED_KEY_FILTER not in logger.filters:
                logger.addFilter(_FRED_KEY_FILTER)
        self.session.headers["User-Agent"] = "Indiaeffect/0.1 portfolio data pipeline"

    def get(self, url: str, params: dict[str, Any] | None = None,
            *, timeout: tuple[float, float] = (10, 60)) -> requests.Response:
        response = self.session.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response

    def close(self) -> None:
        self.session.close()


def number(value: Any, field: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise DataError(f"Missing or invalid numeric field: {field}")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DataError(f"Malformed numeric field: {field}") from None
    if not result.is_finite():
        raise DataError(f"Nonfinite numeric field: {field}")
    return result


def iso_date(value: Any) -> date:
    if not isinstance(value, str) or not value:
        raise DataError("Missing observation date")
    try:
        result = date.fromisoformat(value)
    except ValueError:
        raise DataError("Malformed observation date") from None
    if result.isoformat() != value:
        raise DataError("Observation date must use YYYY-MM-DD")
    return result


def csv_records(response: requests.Response, required: set[str]) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(response.text))
    if not required.issubset(reader.fieldnames or []):
        raise DataError("CSV response missing required columns")
    return list(reader)


def mospi_records(client: HttpClient, url: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    expected_total: int | None = None
    total_pages: int | None = None
    for page in range(1, 1001):
        try:
            payload = client.get(url, {**params, "page": page}).json()
        except requests.exceptions.JSONDecodeError:
            raise DataError("MoSPI returned a non-JSON response") from None
        if not isinstance(payload, dict) or payload.get("statusCode") is not True:
            raise DataError("MoSPI response reported failure or an unexpected envelope")
        rows = payload.get("data")
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise DataError("MoSPI response has malformed records")
        meta = payload.get("meta_data")
        if not rows and page == 1:
            raise DataError("MoSPI returned no observations")
        if not isinstance(meta, dict):
            raise DataError("MoSPI pagination metadata is missing")
        try:
            reported_page = int(meta["page"])
            pages = int(meta["totalPages"])
            total = int(meta["totalRecords"])
        except (KeyError, TypeError, ValueError):
            raise DataError("MoSPI pagination metadata is malformed") from None
        if not (reported_page == page and 1 <= pages <= 1000 and total > 0):
            raise DataError("MoSPI pagination metadata is inconsistent")
        if page == 1:
            expected_total, total_pages = total, pages
        if total != expected_total or pages != total_pages or not rows:
            raise DataError("MoSPI pagination changed or returned an empty intermediate page")
        records.extend(rows)
        if page == pages:
            if len(records) != total:
                raise DataError("MoSPI pagination record count mismatch")
            return records
    raise DataError("MoSPI pagination safety limit exceeded")

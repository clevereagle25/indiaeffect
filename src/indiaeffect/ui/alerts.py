"""Separate operational alerts from known historical source caveats."""
from __future__ import annotations
from datetime import date
import re

import pandas as pd

from indiaeffect.ui.common import safe_warning
from indiaeffect.validation import MAX_AGE_DAYS


def source_notice(dataset: str, message: str, as_of: date | None = None) -> tuple[str, str] | None:
    """Classify a persisted note without changing the original pipeline history."""
    message = safe_warning(message)
    lower = message.lower()
    if dataset.lower() in {"cpi", "cpi_components"}:
        historical_2013 = "inflation unavailable" in lower and "2013" in lower
        dates = set(re.findall(r"\d{4}-\d{2}-\d{2}", message))
        historical_2020 = ("source-labelled unavailable inflation omitted" in lower
                           and bool(dates) and dates <= {"2020-04-01", "2020-05-01"})
        if historical_2013 or historical_2020:
            return "info", message
    if (dataset.lower() == "cpi_components" and message.startswith("Component Back histories")) or (dataset.lower() == "iip" and message.startswith("Base 2011-12 starts")):
        return "info", message
    if dataset.lower() == "iip" and "source-labelled unavailable IIP growth omitted at 2021-04-01" in message:
        return "info", message
    if dataset.lower() == "gsdp" and message.startswith(("GSDP covers ", "GSDP All-India shares ", "GSDP: ")):
        return "info", message
    if dataset.lower() == "repo":
        match = re.search(r"rbi_repo_rate: stale, latest (\d{4}-\d{2}-\d{2})", message)
        if match:
            # Older successful runs may still contain warnings under the old
            # 14-day policy. Evaluate those dates using the current threshold.
            today = as_of or pd.Timestamp.now(tz="Asia/Kolkata").date()
            try:
                latest = date.fromisoformat(match.group(1))
            except ValueError:
                return "warning", message
            age = (today - latest).days
            threshold = MAX_AGE_DAYS["repo"]
            if age <= threshold:
                return None
            message = f"rbi_repo_rate: stale, latest {latest}, age {age} days exceeds {threshold}"
    return "warning", message

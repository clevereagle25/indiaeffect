"""Orchestrate extraction, validation gates, atomic loading, and run status."""
from __future__ import annotations
import argparse
import logging
from datetime import date, datetime
from typing import Callable, Protocol
from zoneinfo import ZoneInfo

import requests
from psycopg import Error as PsycopgError
from sqlalchemy.exc import SQLAlchemyError

from indiaeffect.config import load_settings
from indiaeffect.db import build_engine
from indiaeffect.loader import PostgresStore
from indiaeffect.logging_config import configure_logging
from indiaeffect.models import DataError, RunResult, Series
from indiaeffect.schema import PROJECT_ROOT
from indiaeffect.sources import bond, cpi, cpi_components, fx, gdp, gsdp, iip, repo
from indiaeffect.sources.common import HttpClient
from indiaeffect.validation import validate
from indiaeffect.state_models import StateGSDPBatch
from indiaeffect.state_validation import validate_gsdp

logger = logging.getLogger(__name__)
Extractor = Callable[[HttpClient, date], list[Series] | StateGSDPBatch]
EXTRACTORS: dict[str, Extractor] = {
    "gsdp": gsdp.extract,
    "bond": bond.extract, "cpi_components": cpi_components.extract, "iip": iip.extract,
    "cpi": cpi.extract, "gdp": gdp.extract, "repo": repo.extract, "fx": fx.extract,
}


class Store(Protocol):
    def start_run(self, dataset: str) -> int: ...
    def fail_run(self, run_id: int, reason: str) -> None: ...
    def load_gsdp(self, run_id: int, batch: StateGSDPBatch, warnings: tuple[str, ...]) -> tuple[int, int]: ...
    def load(self, run_id: int, series: list[Series], warnings: tuple[str, ...]) -> tuple[int, int]: ...


def run_dataset(dataset: str, store: Store, client: HttpClient, as_of: date,
                extractor: Extractor | None = None) -> RunResult:
    run_id = store.start_run(dataset)
    logger.info("Starting dataset=%s run_id=%s", dataset, run_id)
    try:
        series = (extractor or EXTRACTORS[dataset])(client, as_of)
        if dataset == "gsdp":
            if not isinstance(series, StateGSDPBatch):
                raise DataError("GSDP extractor returned an invalid annual batch")
            warnings = validate_gsdp(series, as_of)
        else:
            if isinstance(series, StateGSDPBatch):
                raise DataError("Annual regional data require the GSDP dataset")
            warnings = validate(dataset, series, as_of)
        for warning in warnings:
            logger.warning("%s", warning)
        if isinstance(series, StateGSDPBatch):
            processed, loaded = store.load_gsdp(run_id, series, warnings)
        else:
            processed, loaded = store.load(run_id, series, warnings)
    except Exception as error:
        # Own validation errors contain only controlled field/series identifiers.
        # Provider/driver exception strings may contain URLs, passwords, or HTML.
        if isinstance(error, DataError):
            reason = str(error)
        elif isinstance(error, requests.RequestException):
            status = error.response.status_code if error.response is not None else None
            reason = f"Source request failed ({type(error).__name__}, HTTP {status}); no dataset rows committed"
        else:
            reason = f"Pipeline failed ({type(error).__name__}); no dataset rows committed"
        store.fail_run(run_id, reason)
        logger.error("dataset=%s run_id=%s failed: %s", dataset, run_id, reason)
        return RunResult(dataset, run_id, "failed", 0, 0, error=reason)
    logger.info("dataset=%s run_id=%s success processed=%s inserted_or_changed=%s", dataset, run_id, processed, loaded)
    return RunResult(dataset, run_id, "success", processed, loaded, warnings)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=("all", *EXTRACTORS), default="all")
    parser.add_argument("--env-file", default=str(PROJECT_ROOT / ".env"))
    args = parser.parse_args(argv)
    configure_logging()
    engine = None
    client = None
    try:
        settings = load_settings(args.env_file)
        logging.getLogger().setLevel(settings.log_level)
        engine = build_engine(settings)
        store = PostgresStore(engine)
        client = HttpClient()
        as_of = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        datasets = list(EXTRACTORS) if args.dataset == "all" else [args.dataset]
        results = [run_dataset(dataset, store, client, as_of) for dataset in datasets]
        return int(any(result.status != "success" for result in results))
    except (ValueError, OSError, SQLAlchemyError, PsycopgError) as error:
        logger.error("Pipeline infrastructure failure (%s). Verify .env, connectivity and schema; run logging may be unavailable.", type(error).__name__)
        return 1
    finally:
        if client is not None:
            client.close()
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())

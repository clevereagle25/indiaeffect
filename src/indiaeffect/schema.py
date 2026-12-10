"""Transactional application of the repository's trusted PostgreSQL bootstrap SQL."""
import argparse
import logging
from pathlib import Path

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import SQLAlchemyError
from psycopg import Error as PsycopgError

from indiaeffect.config import load_settings
from indiaeffect.db import build_engine
from indiaeffect.logging_config import configure_logging

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "sql" / "01_schema.sql"


def execute_schema(connection: Connection, sql: str) -> None:
    """Execute trusted, checked-in DDL, including PostgreSQL function bodies.

    Do not split on semicolons: PL/pgSQL functions contain them. Runtime data
    values must still use bound parameters; this batch contains static DDL only.
    The caller owns the transaction.
    """
    if connection.dialect.name != "postgresql" or connection.dialect.driver != "psycopg":
        raise ValueError("Schema setup requires PostgreSQL with the psycopg driver.")
    if not sql.strip():
        raise ValueError("Schema SQL is empty.")
    with connection.connection.driver_connection.cursor() as cursor:
        cursor.execute(sql, prepare=False)


ANALYTICS_VIEWS = (
    "vw_latest_kpis", "vw_cpi_analytics", "vw_gdp_analytics",
    "vw_monetary_monthly", "vw_pipeline_health",
)


def schema_paths(schema_path: Path) -> list[Path]:
    """Return bootstrap and numbered migrations in filename order for default setup.

    A custom file is applied alone. Relative spellings of the default bootstrap
    still apply its sibling migrations. Read all files before opening a transaction.
    """
    if schema_path.resolve() != DEFAULT_SCHEMA_PATH.resolve():
        return [schema_path]
    return [DEFAULT_SCHEMA_PATH] + [
        path for path in sorted(DEFAULT_SCHEMA_PATH.parent.glob("[0-9][0-9]_*.sql"))
        if path != DEFAULT_SCHEMA_PATH
    ]


def apply_schema(engine: Engine, schema_path: Path = DEFAULT_SCHEMA_PATH) -> None:
    """Verify connectivity and apply numbered SQL files atomically in order."""
    paths = schema_paths(schema_path)
    scripts = [path.read_text(encoding="utf-8") for path in paths]
    with engine.begin() as connection:
        if connection.execute(text("SELECT :probe"), {"probe": 1}).scalar_one() != 1:
            raise RuntimeError("Database connectivity probe failed.")
        for sql in scripts:
            execute_schema(connection, sql)
        # Verify expected objects are queryable before committing the transaction.
        for table in ("indicators", "indicator_observations", "pipeline_runs"):
            connection.exec_driver_sql(f"SELECT 1 FROM {table} LIMIT 0")
        if schema_path.resolve() == DEFAULT_SCHEMA_PATH.resolve():
            for view in ANALYTICS_VIEWS:
                connection.exec_driver_sql(f"SELECT * FROM {view} LIMIT 0")
    logger.info("Live PostgreSQL connectivity verified; schema applied successfully.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=PROJECT_ROOT / ".env")
    parser.add_argument("--schema-file", type=Path, default=DEFAULT_SCHEMA_PATH)
    args = parser.parse_args(argv)
    configure_logging()
    engine: Engine | None = None
    try:
        settings = load_settings(args.env_file)
        configure_logging(settings.log_level)
        engine = build_engine(settings)
        apply_schema(engine, args.schema_file)
        return 0
    except (ValueError, OSError, SQLAlchemyError, PsycopgError, RuntimeError) as error:
        # Driver/configuration exception strings can contain credentials or URLs.
        logger.error(
            "Schema setup failed (%s). Verify .env DATABASE_URL, PostgreSQL "
            "availability/permissions, and the schema file. No changes committed.",
            type(error).__name__,
        )
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())

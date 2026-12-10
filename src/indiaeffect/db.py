"""Database connection helpers. Engines connect lazily."""
import logging

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from indiaeffect.config import Settings

logger = logging.getLogger(__name__)


def build_engine(settings: Settings) -> Engine:
    url = make_url(settings.database_url)
    connect_args = {"connect_timeout": 10} if url.drivername == "postgresql+psycopg" else {}
    engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    if url.drivername == "postgresql+psycopg":
        @event.listens_for(engine, "begin")
        def set_schema(connection: Connection) -> None:
            # Scope every transaction explicitly; pooler sessions may be reused.
            connection.exec_driver_sql("SET LOCAL search_path TO public")
    return engine


def check_connection(engine: Engine) -> bool:
    """Probe availability without logging credentials or driver error details."""
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT :value"), {"value": 1}).scalar_one() == 1
    except SQLAlchemyError:
        logger.error("Database connection check failed; verify configuration and availability.")
        return False

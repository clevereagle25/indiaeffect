"""Database connection helpers. Engines connect lazily."""
import logging

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from indiaeffect.config import Settings

logger = logging.getLogger(__name__)


def build_engine(settings: Settings) -> Engine:
    url = make_url(settings.database_url)
    connect_args = {"connect_timeout": 10} if url.drivername == "postgresql+psycopg" else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def check_connection(engine: Engine) -> bool:
    """Probe availability without logging credentials or driver error details."""
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT :value"), {"value": 1}).scalar_one() == 1
    except SQLAlchemyError:
        logger.error("Database connection check failed; verify configuration and availability.")
        return False

"""Environment-based application configuration."""
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    database_url: str
    log_level: str = "INFO"


def load_settings(env_file: str | Path = ".env") -> Settings:
    """Read local configuration without overriding exported environment values."""
    load_dotenv(env_file, override=False)
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise ValueError("DATABASE_URL is required; copy .env.example to .env.")
    level = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    if level not in logging.getLevelNamesMapping():
        raise ValueError(f"Invalid LOG_LEVEL: {level}")
    return Settings(database_url=database_url, log_level=level)

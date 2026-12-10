"""Offline foundation checks; no PostgreSQL server or network required."""
import logging

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError

from indiaeffect.config import load_settings
from indiaeffect.db import check_connection


def test_missing_database_url(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        load_settings(tmp_path / "missing.env")


def test_environment_overrides_dotenv(monkeypatch, tmp_path):
    config = tmp_path / ".env"
    config.write_text("DATABASE_URL=sqlite:///ignored.db\nLOG_LEVEL=INFO\n")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    settings = load_settings(config)
    assert settings.database_url == "sqlite://"
    assert settings.log_level == "DEBUG"


def test_invalid_log_level(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setenv("LOG_LEVEL", "INVALID")
    with pytest.raises(ValueError, match="LOG_LEVEL"):
        load_settings(tmp_path / "missing.env")


def test_connection_probe():
    engine = create_engine("sqlite://")
    try:
        assert check_connection(engine)
    finally:
        engine.dispose()


def test_failed_connection_does_not_log_credentials(caplog):
    class UnavailableEngine:
        def connect(self):
            raise OperationalError("secret-password", {}, Exception("secret-password"))

    with caplog.at_level(logging.ERROR):
        assert not check_connection(UnavailableEngine())
    assert "connection check failed" in caplog.text
    assert "secret-password" not in caplog.text

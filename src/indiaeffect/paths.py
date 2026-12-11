"""Find checkout resources for both source and regular package installations."""
from pathlib import Path


def repository_root(source_file: Path | None = None, working_directory: Path | None = None) -> Path:
    """Prefer a source checkout; regular wheel installs use the checkout working directory.

    Cloud and CLI commands run from the repository root. An installed package can
    still be imported elsewhere; resource-using commands then require that cwd.
    SQL and configuration are checkout assets rather than wheel package data.
    """
    source_file = source_file or Path(__file__)
    working_directory = (working_directory or Path.cwd()).resolve()
    for candidate in (source_file.resolve().parents[2], working_directory):
        if (candidate / "pyproject.toml").is_file() and (candidate / "sql" / "01_schema.sql").is_file():
            return candidate
    return working_directory


PROJECT_ROOT = repository_root()

"""Central configuration.

Every setting comes from an environment variable so the same code runs in the
develop, stage and production environments. Secrets (DB_PASSWORD) are never
stored in code or in Git - they live in env/<environment>.env (git-ignored).
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Mapping, Optional

from sqlalchemy.engine import URL

VALID_ENVS = ("develop", "stage", "production")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")

DEFAULT_INPUT_CSV = PROJECT_ROOT / "data" / "raw" / "traffic_violations.csv"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
DEFAULT_LOG_DIR = PROJECT_ROOT / "logs"
DEFAULT_SCHEMA_SQL = PROJECT_ROOT / "sql" / "schema.sql"

LOGGER_NAME = "tvp"


class ConfigError(Exception):
    """Raised when the configuration is missing or invalid."""


def _get_int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


def _get_float(env: Mapping[str, str], name: str, default: float, minimum: float = 0.0) -> float:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}, got {value}")
    return value


@dataclass(frozen=True)
class Settings:
    app_env: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str = field(repr=False)  # repr=False: never printed in logs
    db_schema: str = "public"
    input_csv: Path = DEFAULT_INPUT_CSV
    output_dir: Path = DEFAULT_OUTPUT_DIR
    log_dir: Path = DEFAULT_LOG_DIR
    schema_sql: Path = DEFAULT_SCHEMA_SQL
    log_level: str = "INFO"
    fine_threshold: float = 2_000_000.0
    batch_size: int = 1000
    db_retry_attempts: int = 5
    db_retry_delay_sec: float = 2.0
    db_connect_timeout_sec: int = 5

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None, require_db: bool = True) -> "Settings":
        env = os.environ if env is None else env

        app_env = env.get("APP_ENV", "develop").strip().lower()
        if app_env not in VALID_ENVS:
            raise ConfigError(f"APP_ENV must be one of {VALID_ENVS}, got {app_env!r}")

        password = env.get("DB_PASSWORD", "")
        if require_db and not password:
            raise ConfigError(
                "DB_PASSWORD is not set. Put it in env/<environment>.env "
                "(run './run_pipeline.sh <env> init' to create one). "
                "Never hard-code passwords in code or commit them to Git."
            )

        schema = env.get("DB_SCHEMA", "public").strip() or "public"
        if not _SCHEMA_RE.match(schema):
            raise ConfigError(f"DB_SCHEMA {schema!r} is not a valid lowercase identifier")

        log_level = env.get("LOG_LEVEL", "INFO").strip().upper()
        if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            raise ConfigError(f"LOG_LEVEL {log_level!r} is not a valid logging level")

        def _path(name: str, default: Path) -> Path:
            raw = env.get(name, "").strip()
            return Path(raw) if raw else default

        return cls(
            app_env=app_env,
            db_host=env.get("DB_HOST", "localhost").strip() or "localhost",
            db_port=_get_int(env, "DB_PORT", 5432, minimum=1),
            db_name=env.get("DB_NAME", "traffic").strip() or "traffic",
            db_user=env.get("DB_USER", "traffic_user").strip() or "traffic_user",
            db_password=password,
            db_schema=schema,
            input_csv=_path("INPUT_CSV", DEFAULT_INPUT_CSV),
            output_dir=_path("OUTPUT_DIR", DEFAULT_OUTPUT_DIR),
            log_dir=_path("LOG_DIR", DEFAULT_LOG_DIR),
            schema_sql=_path("SCHEMA_SQL", DEFAULT_SCHEMA_SQL),
            log_level=log_level,
            fine_threshold=_get_float(env, "FINE_THRESHOLD", 2_000_000.0),
            batch_size=_get_int(env, "BATCH_SIZE", 1000, minimum=1),
            db_retry_attempts=_get_int(env, "DB_RETRY_ATTEMPTS", 5, minimum=1),
            db_retry_delay_sec=_get_float(env, "DB_RETRY_DELAY_SEC", 2.0),
            db_connect_timeout_sec=_get_int(env, "DB_CONNECT_TIMEOUT_SEC", 5, minimum=1),
        )

    def database_url(self) -> URL:
        # URL.create escapes special characters in the password for us.
        return URL.create(
            "postgresql+psycopg2",
            username=self.db_user,
            password=self.db_password,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )

    def describe_database(self) -> str:
        """Connection description that is safe to log (no password)."""
        return f"{self.db_user}@{self.db_host}:{self.db_port}/{self.db_name} (schema={self.db_schema})"


def setup_logging(settings: Settings) -> logging.Logger:
    """Console + rotating file logging. Safe to call more than once."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(settings.log_level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()

    fmt = logging.Formatter(
        f"%(asctime)s | %(levelname)-8s | {settings.app_env} | %(name)s.%(module)s | %(message)s"
    )
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logger.addHandler(console)

    try:
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            settings.log_dir / f"pipeline_{settings.app_env}.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        logger.addHandler(file_handler)
    except OSError as exc:  # unwritable log dir must not kill the pipeline
        logger.warning("Could not write log file in %s (%s); logging to console only.", settings.log_dir, exc)
    return logger


def get_logger(name: str = "") -> logging.Logger:
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)

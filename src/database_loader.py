"""Steps 4, 5 and 7 - load the data into PostgreSQL.

* Idempotent: ``INSERT ... ON CONFLICT (violation_id) DO NOTHING`` - running the
  same file again inserts nothing new.
* All-or-nothing: valid rows, rejected rows and the audit row are written in ONE
  transaction, so a crash never leaves a half-loaded state.
* Resilient: transient connection errors are retried a limited number of times
  with exponential back-off; configuration errors (wrong password...) fail fast.
* Friendly: failures produce a readable message (host, port, hints) - and never
  contain the password.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, List, Optional, TypeVar

import pandas as pd
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from .config import Settings, get_logger
from .data_validation import EXPECTED_COLUMNS

log = get_logger("database")

T = TypeVar("T")

TRANSIENT_MARKERS = (
    "connection refused",
    "could not connect",
    "timeout expired",
    "timed out",
    "starting up",
    "the database system is",
    "server closed the connection",
    "connection reset",
    "terminating connection",
    "connection already closed",
)
MAX_BACKOFF_SEC = 30.0


class DatabaseConnectionError(Exception):
    """The database could not be reached (after the allowed retries) or refused the login."""


@dataclass
class LoadResult:
    rows_inserted: int
    rows_already_present: int
    rejected_stored: int


# ---------------------------------------------------------------------------------
# connection + retry
# ---------------------------------------------------------------------------------
def build_engine(settings: Settings) -> Engine:
    return sa.create_engine(
        settings.database_url(),
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_sec,
            "options": f"-c search_path={settings.db_schema}",
        },
    )


def is_transient(exc: BaseException) -> bool:
    """True for errors that may disappear by themselves (DB still starting, network blip)."""
    text = str(getattr(exc, "orig", exc)).lower()
    return any(marker in text for marker in TRANSIENT_MARKERS)


def friendly_message(settings: Settings, exc: BaseException) -> str:
    raw = str(getattr(exc, "orig", exc)).strip()
    reason = raw.splitlines()[0] if raw else type(exc).__name__
    return (
        f"Could not connect to PostgreSQL [{settings.describe_database()}]: {reason}\n"
        "Things to check:\n"
        "  1. Is the database service running and healthy?   ->  ./run_pipeline.sh <env> ps\n"
        "  2. Inside Docker Compose DB_HOST must be the service name 'db' (never 'localhost').\n"
        "  3. Are DB_PORT, DB_NAME, DB_USER and DB_PASSWORD in your env file correct?"
    )


def retry_call(
    func: Callable[[], T],
    settings: Settings,
    what: str = "database operation",
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Run ``func``; retry only transient OperationalErrors, at most ``db_retry_attempts`` times."""
    attempts = settings.db_retry_attempts
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except OperationalError as exc:
            if not is_transient(exc):
                log.error("%s failed with a non-transient error: %s", what, exc.orig)
                raise DatabaseConnectionError(friendly_message(settings, exc)) from exc
            if attempt == attempts:
                log.error("%s failed after %d attempt(s).", what, attempts)
                raise DatabaseConnectionError(friendly_message(settings, exc)) from exc
            wait = min(settings.db_retry_delay_sec * 2 ** (attempt - 1), MAX_BACKOFF_SEC)
            log.warning("%s failed (attempt %d/%d): %s - retrying in %.1fs", what, attempt, attempts, exc.orig, wait)
            sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover


def wait_for_database(engine: Engine, settings: Settings) -> None:
    def _ping() -> None:
        with engine.connect() as conn:
            conn.execute(sa.text("SELECT 1"))

    retry_call(_ping, settings, what="Database connection")
    log.info("Connected to PostgreSQL [%s]", settings.describe_database())


def apply_schema(engine: Engine, settings: Settings) -> None:
    """Create the schema (if custom) and all tables. Safe to run repeatedly."""
    sql = settings.schema_sql.read_text(encoding="utf-8")

    def _apply() -> None:
        with engine.begin() as conn:
            if settings.db_schema != "public":
                conn.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{settings.db_schema}"')
            conn.exec_driver_sql(sql)

    retry_call(_apply, settings, what="Applying schema")
    log.info("Schema is up to date (%s)", settings.schema_sql.name)


# ---------------------------------------------------------------------------------
# conversion helpers
# ---------------------------------------------------------------------------------
def _to_python(value):
    """pandas/numpy scalar -> plain Python value (NaN/NA/NaT -> None)."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and value != value:
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):
        return value.item()
    return value


def dataframe_to_records(df: pd.DataFrame) -> List[Dict[str, object]]:
    cols = list(df.columns)
    return [
        {c: _to_python(v) for c, v in zip(cols, row)}
        for row in df.astype(object).itertuples(index=False, name=None)
    ]


def _chunks(items: List[dict], size: int) -> Iterable[List[dict]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _reflect(conn, name: str) -> sa.Table:
    return sa.Table(name, sa.MetaData(), autoload_with=conn)


def _rejected_rows(rejected: pd.DataFrame, source_file: str) -> List[dict]:
    rows = []
    for _, rec in rejected.iterrows():
        vid = rec.get("violation_id")
        rows.append(
            {
                "source_file": source_file,
                "source_row": int(rec["source_row"]),
                "violation_id": None if pd.isna(vid) else str(vid)[:50],
                "reject_reasons": list(rec["reject_reasons"]),
                "raw_record": {c: (None if pd.isna(rec.get(c)) else str(rec.get(c))) for c in EXPECTED_COLUMNS},
            }
        )
    return rows


# ---------------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------------
def load_to_database(
    engine: Engine,
    settings: Settings,
    cleaned: pd.DataFrame,
    rejected: pd.DataFrame,
    source_file: str,
    run_info: Dict[str, object],
    sleep: Callable[[float], None] = time.sleep,
) -> LoadResult:
    """Write valid rows, rejected rows and the audit row in a single transaction."""
    records = dataframe_to_records(cleaned)
    for rec in records:
        rec["source_file"] = source_file
    rejected_rows = _rejected_rows(rejected, source_file)

    def _load() -> LoadResult:
        with engine.begin() as conn:
            violations = _reflect(conn, "traffic_violations")
            rejected_tbl = _reflect(conn, "rejected_records")
            runs = _reflect(conn, "pipeline_runs")

            # rejected rows of this file are replaced, so re-runs stay consistent
            conn.execute(sa.delete(rejected_tbl).where(rejected_tbl.c.source_file == source_file))
            for chunk in _chunks(rejected_rows, settings.batch_size):
                conn.execute(pg_insert(rejected_tbl).values(chunk))

            inserted = 0
            for chunk in _chunks(records, settings.batch_size):
                stmt = pg_insert(violations).values(chunk).on_conflict_do_nothing(index_elements=["violation_id"])
                inserted += conn.execute(stmt).rowcount

            conn.execute(
                sa.insert(runs).values(
                    started_at=run_info["started_at"],
                    finished_at=datetime.now(timezone.utc),
                    app_env=settings.app_env,
                    source_file=source_file,
                    rows_read=run_info["rows_read"],
                    rows_valid=len(records),
                    rows_rejected=len(rejected_rows),
                    rows_inserted=inserted,
                    rows_already_present=len(records) - inserted,
                )
            )
        return LoadResult(
            rows_inserted=inserted,
            rows_already_present=len(records) - inserted,
            rejected_stored=len(rejected_rows),
        )

    result = retry_call(_load, settings, what="Loading data", sleep=sleep)
    log.info(
        "Load finished: %d inserted, %d already present (skipped), %d rejected rows stored",
        result.rows_inserted,
        result.rows_already_present,
        result.rejected_stored,
    )
    return result

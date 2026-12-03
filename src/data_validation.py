"""Step 2 - read the raw CSV, profile it, and validate every record.

Design rules
------------
* Each validation rule is a small, separate function that returns a boolean
  mask (True = this row breaks the rule). Rules never modify the data.
* Nothing is silently dropped: every rejected row is kept together with the
  list of reasons (see ``ValidationResult.rejected``) and written to
  ``rejected_records.csv`` / the ``rejected_records`` table.
* The CSV is read with ``dtype=str`` so that validation sees exactly what is in
  the file; typed parsing happens in ``data_cleaning`` after validation.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd

from .config import get_logger

log = get_logger("validation")

# --- data contract (version 1) -------------------------------------------------
EXPECTED_COLUMNS: List[str] = [
    "violation_id",
    "violation_date",
    "city",
    "district",
    "vehicle_type",
    "violation_type",
    "fine_amount",
    "is_repeat_offender",
    "latitude",
    "longitude",
]
# A record without one of these cannot be analysed or loaded -> it is rejected.
REQUIRED_NOT_NULL: List[str] = ["violation_id", "violation_date", "city", "violation_type", "fine_amount"]

# --- reject reason codes (stable strings: they are stored in the database) -------
NULL_PREFIX = "null_"  # e.g. null_fine_amount
INVALID_DATE = "invalid_date"
INVALID_FINE = "invalid_fine_amount"
NEGATIVE_FINE = "negative_fine_amount"
INVALID_LATITUDE = "invalid_latitude"
INVALID_LONGITUDE = "invalid_longitude"
INCOMPLETE_COORDINATES = "incomplete_coordinates"
INVALID_BOOLEAN = "invalid_is_repeat_offender"
DUPLICATE_ID = "duplicate_violation_id"

TRUE_VALUES = {"true", "1", "yes", "y", "t"}
FALSE_VALUES = {"false", "0", "no", "n", "f"}

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class DataValidationError(Exception):
    """The input file as a whole cannot be processed (missing, empty, unreadable)."""


class SchemaError(DataValidationError):
    """The input file does not satisfy the data contract (e.g. missing columns)."""


@dataclass
class ValidationResult:
    valid: pd.DataFrame      # raw (string) rows that passed every rule
    rejected: pd.DataFrame   # raw rows that failed >= 1 rule, plus ``reject_reasons``
    reason_counts: Dict[str, int]  # rows flagged per rule (a row may be flagged by several)

    @property
    def rows_valid(self) -> int:
        return len(self.valid)

    @property
    def rows_rejected(self) -> int:
        return len(self.rejected)


# ---------------------------------------------------------------------------------
# reading + profiling
# ---------------------------------------------------------------------------------
def read_raw_csv(path: Path | str) -> pd.DataFrame:
    """Read the CSV as text. Raises DataValidationError/SchemaError with clear messages."""
    path = Path(path)
    if not path.is_file():
        raise DataValidationError(f"Input file not found: {path}")
    if path.stat().st_size == 0:
        raise DataValidationError(f"Input file is empty (0 bytes): {path}")
    try:
        df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    except pd.errors.EmptyDataError as exc:
        raise DataValidationError(f"Input file has no data: {path}") from exc
    except (pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise DataValidationError(f"Input file is not a valid UTF-8 CSV: {path} ({exc})") from exc

    df.columns = [str(c).strip() for c in df.columns]
    check_required_columns(df)
    return df


def check_required_columns(df: pd.DataFrame) -> None:
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(
            f"Input file is missing required column(s): {missing}. "
            f"Expected columns: {EXPECTED_COLUMNS}"
        )


def extra_columns(df: pd.DataFrame) -> List[str]:
    """Columns that are not part of the contract (schema drift). They are ignored."""
    return [c for c in df.columns if c not in EXPECTED_COLUMNS]


def profile_dataframe(df: pd.DataFrame) -> dict:
    """Step 2 report: record count, columns, dtypes and null counts."""
    ids = df["violation_id"].dropna().str.strip() if "violation_id" in df else pd.Series(dtype=str)
    id_counts = ids.value_counts()
    return {
        "rows": int(len(df)),
        "columns": list(df.columns),
        "dtypes": {c: str(t) for c, t in df.dtypes.items()},
        "null_counts": {c: int(df[c].isna().sum()) for c in df.columns},
        "duplicate_id_values": int((id_counts > 1).sum()),
        "extra_columns": extra_columns(df),
    }

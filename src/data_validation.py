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


# ---------------------------------------------------------------------------------
# parsing helpers (shared with data_cleaning)
# ---------------------------------------------------------------------------------
def blank_mask(series: pd.Series) -> pd.Series:
    """True where the value is missing or only whitespace."""
    return series.fillna("").astype(str).str.strip().eq("")


def parse_datetime(series: pd.Series) -> pd.Series:
    """Parse timestamps; unparseable values become NaT.

    Contract format is ``YYYY-MM-DD HH:MM:SS``; plain ISO-8601 variants
    (``2025-01-31``, ``2025-01-31T10:00:00``) are accepted as a fallback.
    """
    parsed = pd.to_datetime(series, format=DATE_FORMAT, errors="coerce")
    retry = parsed.isna() & ~blank_mask(series)
    if retry.any():
        fallback = pd.to_datetime(series[retry], format="ISO8601", errors="coerce")
        parsed = parsed.combine_first(fallback)
    return parsed


def parse_numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def parse_boolean(series: pd.Series) -> pd.Series:
    """'true'/'1'/'yes' -> True, 'false'/'0'/'no' -> False, anything else -> <NA>."""
    lowered = series.fillna("").astype(str).str.strip().str.lower()
    result = pd.Series(pd.NA, index=series.index, dtype="boolean")
    result[lowered.isin(TRUE_VALUES)] = True
    result[lowered.isin(FALSE_VALUES)] = False
    return result


# ---------------------------------------------------------------------------------
# individual validation rules (each returns a mask: True = rule violated)
# ---------------------------------------------------------------------------------
def find_null_required(df: pd.DataFrame) -> Dict[str, pd.Series]:
    return {f"{NULL_PREFIX}{col}": blank_mask(df[col]) for col in REQUIRED_NOT_NULL}


def find_invalid_dates(df: pd.DataFrame) -> pd.Series:
    """Non-empty value that cannot be parsed as a timestamp."""
    return ~blank_mask(df["violation_date"]) & parse_datetime(df["violation_date"]).isna()


def find_invalid_fines(df: pd.DataFrame) -> Dict[str, pd.Series]:
    raw = df["fine_amount"]
    numeric = parse_numeric(raw)
    not_blank = ~blank_mask(raw)
    return {
        # text that is not a number, or an infinite value
        INVALID_FINE: not_blank & ~np.isfinite(numeric),
        NEGATIVE_FINE: numeric < 0,
    }


def find_invalid_coordinates(df: pd.DataFrame) -> Dict[str, pd.Series]:
    lat_blank, lon_blank = blank_mask(df["latitude"]), blank_mask(df["longitude"])
    lat, lon = parse_numeric(df["latitude"]), parse_numeric(df["longitude"])
    return {
        # non-numeric text and out-of-range numbers are both invalid
        INVALID_LATITUDE: ~lat_blank & ~lat.between(-90, 90),
        INVALID_LONGITUDE: ~lon_blank & ~lon.between(-180, 180),
        # location is optional, but a lone latitude or longitude is meaningless
        INCOMPLETE_COORDINATES: lat_blank ^ lon_blank,
    }


def find_invalid_booleans(df: pd.DataFrame) -> pd.Series:
    lowered = df["is_repeat_offender"].fillna("").astype(str).str.strip().str.lower()
    return ~blank_mask(df["is_repeat_offender"]) & ~lowered.isin(TRUE_VALUES | FALSE_VALUES)


def find_duplicate_ids(df: pd.DataFrame, exclude: pd.Series) -> pd.Series:
    """Second and later occurrences of a violation_id.

    Only rows that passed every other rule take part, so the *first valid*
    occurrence is the one that is kept. Duplicates are never deleted silently:
    they are rejected with the ``duplicate_violation_id`` reason.
    """
    candidates = df.loc[~exclude, "violation_id"].str.strip()
    dup_index = candidates[candidates.duplicated(keep="first")].index
    return pd.Series(df.index.isin(dup_index), index=df.index)


# ---------------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------------
def collect_rule_masks(df: pd.DataFrame) -> Dict[str, pd.Series]:
    masks: Dict[str, pd.Series] = {}
    masks.update(find_null_required(df))
    masks[INVALID_DATE] = find_invalid_dates(df)
    masks.update(find_invalid_fines(df))
    masks.update(find_invalid_coordinates(df))
    masks[INVALID_BOOLEAN] = find_invalid_booleans(df)
    return masks


def validate(df: pd.DataFrame) -> ValidationResult:
    """Split the raw rows into valid and rejected (with reasons)."""
    check_required_columns(df)
    df = df.reset_index(drop=True)
    df["source_row"] = df.index + 2  # line number in the CSV file (line 1 is the header)

    if df.empty:
        rejected = df.copy()
        rejected["reject_reasons"] = pd.Series(dtype=object)
        return ValidationResult(valid=df.copy(), rejected=rejected, reason_counts={})

    masks = collect_rule_masks(df)
    any_failure = pd.Series(False, index=df.index)
    for mask in masks.values():
        any_failure |= mask.fillna(False)
    masks[DUPLICATE_ID] = find_duplicate_ids(df, exclude=any_failure)

    reasons: Dict[int, List[str]] = {}
    reason_counts: Dict[str, int] = {}
    for name, mask in masks.items():
        flagged = mask.fillna(False)
        if flagged.any():
            reason_counts[name] = int(flagged.sum())
            for idx in flagged[flagged].index:
                reasons.setdefault(int(idx), []).append(name)

    rejected_mask = df.index.isin(list(reasons))
    rejected = df[rejected_mask].copy()
    rejected["reject_reasons"] = [reasons[int(i)] for i in rejected.index]
    valid = df[~rejected_mask].copy()

    for name, count in sorted(reason_counts.items()):
        log.warning("Rule %-28s flagged %d row(s)", name, count)
    log.info("Validation finished: %d valid, %d rejected (of %d)", len(valid), len(rejected), len(df))
    return ValidationResult(valid=valid, rejected=rejected, reason_counts=reason_counts)


def write_rejected_csv(rejected: pd.DataFrame, path: Path | str) -> Path:
    """Write rejected rows (+ reasons) for human review. BOM so Excel shows Persian text."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    out = rejected.copy()
    out["reject_reasons"] = out["reject_reasons"].map(lambda r: ";".join(r))
    ordered = ["source_row", *EXPECTED_COLUMNS, "reject_reasons"]
    out[[c for c in ordered if c in out.columns]].to_csv(path, index=False, encoding="utf-8-sig")
    return path

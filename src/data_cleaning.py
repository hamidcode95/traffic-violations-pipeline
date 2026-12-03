"""Step 3 - turn validated raw rows into a clean, typed, analysis-ready table.

Missing-value policy (one policy per column, on purpose - see docs/DATA_CONTRACT.md)
----------------------------------------------------------------------------------
* violation_id, violation_date, city, violation_type, fine_amount
      Required. A missing value rejects the record in data_validation; nothing is
      imputed (inventing an id, a date or a fine would corrupt the analysis).
* district, vehicle_type
      Descriptive categories. Missing values and placeholders such as
      "نوع نامشخص" are replaced by the single label UNKNOWN_LABEL, so the record
      still counts in totals and "unknown" stays visible as its own group.
* city
      Required, but the placeholder "شهر نامشخص" is mapped to UNKNOWN_LABEL.
* is_repeat_offender
      Left as NULL when missing: "unknown" is not the same as "False".
* latitude / longitude
      Optional. Kept as NULL when both are missing. Invalid or half-missing
      coordinates were already rejected by data_validation.
"""
from __future__ import annotations

import pandas as pd

from .config import get_logger
from .data_validation import EXPECTED_COLUMNS, parse_boolean, parse_datetime, parse_numeric

log = get_logger("cleaning")

UNKNOWN_LABEL = "نامشخص"
PLACEHOLDERS = {"شهر نامشخص", "نوع نامشخص", "منطقه نامشخص", "نامشخص", "unknown", "n/a", "na", "null", "none", "-"}
TEXT_COLUMNS = ["violation_id", "city", "district", "vehicle_type", "violation_type"]

_CHAR_MAP = str.maketrans(
    {
        "\u064a": "\u06cc",  # Arabic yeh  -> Persian yeh
        "\u0643": "\u06a9",  # Arabic kaf  -> Persian kaf
        "\u200c": " ",       # zero-width non-joiner -> space (consistent grouping keys)
        **{ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")},  # Persian digits -> ASCII
        **{ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")},  # Arabic-Indic digits -> ASCII
    }
)


def normalize_text(value):
    """Trim, unify Arabic/Persian letters and digits, collapse repeated spaces."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return pd.NA
    text = str(value).translate(_CHAR_MAP)
    text = " ".join(text.split())
    return text if text else pd.NA


def _normalize_series(series: pd.Series) -> pd.Series:
    return series.map(normalize_text).astype(object)


def clean(valid_df: pd.DataFrame) -> pd.DataFrame:
    """Return the clean table with the columns of the data contract, sorted by violation_id.

    ``valid_df`` must already have passed ``data_validation.validate``.
    """
    df = valid_df.copy()

    for col in TEXT_COLUMNS:
        df[col] = _normalize_series(df[col])

    # placeholders / missing descriptive categories -> one explicit "unknown" label
    for col in ("city", "district", "vehicle_type"):
        lowered = df[col].map(lambda v: v.lower() if isinstance(v, str) else v)
        df[col] = df[col].mask(lowered.isin(PLACEHOLDERS) | df[col].isna(), UNKNOWN_LABEL)

    df["violation_date"] = parse_datetime(df["violation_date"])
    # always float64, even when every value in the file happens to be an integer
    df["fine_amount"] = parse_numeric(df["fine_amount"]).astype(float).round(2)
    df["latitude"] = parse_numeric(df["latitude"]).astype(float)
    df["longitude"] = parse_numeric(df["longitude"]).astype(float)
    df["is_repeat_offender"] = parse_boolean(df["is_repeat_offender"])

    cleaned = df[EXPECTED_COLUMNS].sort_values("violation_id", kind="stable").reset_index(drop=True)
    unknown = {c: int((cleaned[c] == UNKNOWN_LABEL).sum()) for c in ("city", "district", "vehicle_type")}
    log.info("Cleaning finished: %d rows, 'unknown' labels per column: %s", len(cleaned), unknown)
    return cleaned


def write_clean_csv(cleaned: pd.DataFrame, path) -> None:
    from pathlib import Path

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(path, index=False, encoding="utf-8")


def split_invalid_coordinates(df: pd.DataFrame):
    """Separate rows whose coordinates are out of range or only half present.

    data_validation already rejects such rows, so on the normal path ``bad`` is
    empty; this is a second line of defence for typed data (Step 3 requirement).
    Returns ``(ok, bad)``.
    """
    lat, lon = df["latitude"], df["longitude"]
    out_of_range = (lat.notna() & ~lat.between(-90, 90)) | (lon.notna() & ~lon.between(-180, 180))
    half_missing = lat.isna() ^ lon.isna()
    bad_mask = out_of_range | half_missing
    return df[~bad_mask].reset_index(drop=True), df[bad_mask].reset_index(drop=True)

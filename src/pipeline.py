"""Pipeline entry point:  python -m src.pipeline [--input FILE] [--output-dir DIR]

CSV -> validate -> clean -> analysis report

Exit codes
    0  success
    1  unexpected error (see the log)
    2  bad input: missing/empty file, missing columns, invalid configuration
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from . import analysis
from .config import ConfigError, Settings, get_logger, setup_logging
from .data_cleaning import clean, split_invalid_coordinates, write_clean_csv
from .data_validation import (
    DataValidationError,
    extra_columns,
    profile_dataframe,
    read_raw_csv,
    validate,
    write_rejected_csv,
)

EXIT_OK, EXIT_UNEXPECTED, EXIT_BAD_INPUT = 0, 1, 2

log = get_logger("pipeline")


def run(settings: Settings) -> dict:
    """Run the whole pipeline once and return the run summary (also saved as run_summary.json)."""
    started_at = datetime.now(timezone.utc)
    source_file = settings.input_csv.name
    out_dir = settings.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("Pipeline started | env=%s | input=%s", settings.app_env, settings.input_csv)

    # 1) read + profile --------------------------------------------------------------
    raw = read_raw_csv(settings.input_csv)
    profile = profile_dataframe(raw)
    log.info("Read %d rows | columns=%s", profile["rows"], profile["columns"])
    log.info("Null counts: %s", {k: v for k, v in profile["null_counts"].items() if v})
    log.info("Duplicate id values in the raw file: %d", profile["duplicate_id_values"])
    if extra_columns(raw):
        log.warning("Columns outside the data contract are ignored: %s", extra_columns(raw))
    if profile["rows"] == 0:
        log.warning("The input file has a header but no data rows - nothing to load.")

    # 2) validate --------------------------------------------------------------------
    result = validate(raw)
    rejected_path = write_rejected_csv(result.rejected, out_dir / "rejected_records.csv")

    # 3) clean -----------------------------------------------------------------------
    cleaned = clean(result.valid)
    cleaned, bad_coords = split_invalid_coordinates(cleaned)  # defence in depth
    if len(bad_coords):
        bad_coords.to_csv(out_dir / "invalid_coordinates.csv", index=False)
        log.warning("%d record(s) with invalid coordinates were set aside", len(bad_coords))
    write_clean_csv(cleaned, out_dir / "traffic_violations_clean.csv")

    summary = {
        "app_env": settings.app_env,
        "source_file": source_file,
        "started_at": started_at.isoformat(),
        "rows_read": profile["rows"],
        "rows_valid": int(len(cleaned)),
        "rows_rejected": int(result.rows_rejected),
        "reject_reasons": result.reason_counts,
    }

    # 4) analysis report --------------------------------------------------------------
    report = analysis.build_report(cleaned, settings.fine_threshold, result.reason_counts, result.rows_rejected)
    analysis.write_report(report, out_dir)

    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    log.info(
        "Pipeline finished | read=%d valid=%d rejected=%d",
        summary["rows_read"], summary["rows_valid"], summary["rows_rejected"],
    )
    log.info("Outputs written to %s (rejected rows: %s)", out_dir, rejected_path.name)
    return summary


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m src.pipeline", description=__doc__.split("\n")[0])
    parser.add_argument("--input", help="CSV file (default: INPUT_CSV or data/raw/traffic_violations.csv)")
    parser.add_argument("--output-dir", help="where reports are written (default: OUTPUT_DIR or data/processed)")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    os.umask(0o027)  # new files: rw-r-----, new dirs: rwxr-x---
    args = parse_args(argv)
    try:
        settings = Settings.from_env(require_db=False)
        overrides = {}
        if args.input:
            overrides["input_csv"] = Path(args.input)
        if args.output_dir:
            overrides["output_dir"] = Path(args.output_dir)
        if overrides:
            from dataclasses import replace
            settings = replace(settings, **overrides)
    except ConfigError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return EXIT_BAD_INPUT

    setup_logging(settings)
    try:
        run(settings)
        return EXIT_OK
    except DataValidationError as exc:
        log.error("INPUT ERROR: %s", exc)
        return EXIT_BAD_INPUT
    except Exception:  # noqa: BLE001 - last line of defence, the traceback goes to the log
        log.exception("Unexpected error")
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    raise SystemExit(main())

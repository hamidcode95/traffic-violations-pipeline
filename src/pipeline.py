"""Pipeline entry point:  python -m src.pipeline [--input FILE] [--output-dir DIR] [--skip-db]

CSV -> validate -> clean -> (PostgreSQL) -> analysis report

Exit codes
    0  success
    1  unexpected error (see the log)
    2  bad input: missing/empty file, missing columns, invalid configuration
    3  database unreachable / login refused (after the allowed retries)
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
from .database_loader import DatabaseConnectionError, apply_schema, build_engine, load_to_database, wait_for_database

EXIT_OK, EXIT_UNEXPECTED, EXIT_BAD_INPUT, EXIT_DB = 0, 1, 2, 3

log = get_logger("pipeline")


def run(settings: Settings, skip_db: bool = False) -> dict:
    """Run the whole pipeline once and return the run summary (also saved as run_summary.json)."""
    started_at = datetime.now(timezone.utc)
    source_file = settings.input_csv.name
    out_dir = settings.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    log.info("Pipeline started | env=%s | input=%s | db=%s", settings.app_env, settings.input_csv,
             "skipped" if skip_db else settings.describe_database())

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
        "rows_inserted": None,
        "rows_already_present": None,
        "database": None if skip_db else settings.describe_database(),
    }

    # 4) load ------------------------------------------------------------------------
    if skip_db:
        log.info("--skip-db given: database load skipped")
    else:
        engine = build_engine(settings)
        try:
            wait_for_database(engine, settings)
            apply_schema(engine, settings)
            load = load_to_database(
                engine, settings, cleaned, result.rejected, source_file,
                run_info={"started_at": started_at, "rows_read": profile["rows"]},
            )
            summary["rows_inserted"] = load.rows_inserted
            summary["rows_already_present"] = load.rows_already_present
        finally:
            engine.dispose()

    # 5) analysis report --------------------------------------------------------------
    report = analysis.build_report(cleaned, settings.fine_threshold, result.reason_counts, result.rows_rejected)
    analysis.write_report(report, out_dir)

    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    log.info(
        "Pipeline finished | read=%d valid=%d rejected=%d inserted=%s already_present=%s",
        summary["rows_read"], summary["rows_valid"], summary["rows_rejected"],
        summary["rows_inserted"], summary["rows_already_present"],
    )
    log.info("Outputs written to %s (rejected rows: %s)", out_dir, rejected_path.name)
    return summary


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m src.pipeline", description=__doc__.split("\n")[0])
    parser.add_argument("--input", help="CSV file (default: INPUT_CSV or data/raw/traffic_violations.csv)")
    parser.add_argument("--output-dir", help="where reports are written (default: OUTPUT_DIR or data/processed)")
    parser.add_argument("--skip-db", action="store_true", help="validate, clean and analyse only; do not touch the database")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    os.umask(0o027)  # new files: rw-r-----, new dirs: rwxr-x---
    args = parse_args(argv)
    try:
        settings = Settings.from_env(require_db=not args.skip_db)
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
        run(settings, skip_db=args.skip_db)
        return EXIT_OK
    except DataValidationError as exc:
        log.error("INPUT ERROR: %s", exc)
        return EXIT_BAD_INPUT
    except DatabaseConnectionError as exc:
        log.error("DATABASE ERROR: %s", exc)
        return EXIT_DB
    except Exception:  # noqa: BLE001 - last line of defence, the traceback goes to the log
        log.exception("Unexpected error")
        return EXIT_UNEXPECTED


if __name__ == "__main__":
    raise SystemExit(main())

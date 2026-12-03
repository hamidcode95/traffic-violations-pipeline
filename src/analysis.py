"""Steps 3 and 4 - indicators with Pandas/NumPy and a cross-check against SQL.

Every function takes the *clean* DataFrame produced by ``data_cleaning.clean``
and has a deterministic order (ties are broken alphabetically), so re-running
the pipeline on the same input always gives the same report.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import sqlalchemy as sa

from .config import PROJECT_ROOT, get_logger

log = get_logger("analysis")

QUERIES_FILE = PROJECT_ROOT / "sql" / "analysis_queries.sql"
_QUERY_HEADER = re.compile(r"^--\s*name:\s*(\w+)\s*$", re.MULTILINE)


# ---------------------------------------------------------------------------------
# counting indicators
# ---------------------------------------------------------------------------------
def total_violations(df: pd.DataFrame) -> int:
    return int(len(df))


def counts_by(df: pd.DataFrame, column: str) -> pd.DataFrame:
    out = df.groupby(column, dropna=False).size().rename("cnt").reset_index()
    return out.sort_values(["cnt", column], ascending=[False, True]).reset_index(drop=True)


def counts_by_district(df: pd.DataFrame) -> pd.DataFrame:
    """District names repeat across cities, so the key is (city, district)."""
    out = df.groupby(["city", "district"]).size().rename("cnt").reset_index()
    return out.sort_values(["cnt", "city", "district"], ascending=[False, True, True]).reset_index(drop=True)


def top_districts(df: pd.DataFrame, n: int = 5) -> pd.DataFrame:
    return counts_by_district(df).head(n).reset_index(drop=True)


def top_violation_per_district(df: pd.DataFrame) -> pd.DataFrame:
    counts = df.groupby(["city", "district", "violation_type"]).size().rename("cnt").reset_index()
    counts = counts.sort_values(["city", "district", "cnt", "violation_type"], ascending=[True, True, False, True])
    return counts.drop_duplicates(["city", "district"]).reset_index(drop=True)


def monthly_counts(df: pd.DataFrame) -> pd.DataFrame:
    months = df["violation_date"].dt.strftime("%Y-%m")
    out = months.value_counts().rename_axis("year_month").rename("cnt").reset_index()
    return out.sort_values("year_month").reset_index(drop=True)


def vehicle_share(df: pd.DataFrame) -> pd.DataFrame:
    out = counts_by(df, "vehicle_type")
    out["share_pct"] = (out["cnt"] * 100.0 / out["cnt"].sum()).round(2)
    return out


# ---------------------------------------------------------------------------------
# fine indicators (NumPy)
# ---------------------------------------------------------------------------------
def fine_summary(df: pd.DataFrame) -> Dict[str, float]:
    """Mean, median, min and max of the fine amount, computed with NumPy."""
    fines = df["fine_amount"].to_numpy(dtype=float)
    if fines.size == 0:
        return {"mean": float("nan"), "median": float("nan"), "min": float("nan"), "max": float("nan")}
    return {
        "mean": round(float(np.mean(fines)), 2),
        "median": round(float(np.median(fines)), 2),
        "min": float(np.min(fines)),
        "max": float(np.max(fines)),
    }


def mean_fine_by(df: pd.DataFrame, column: str) -> pd.DataFrame:
    out = df.groupby(column).agg(cnt=("fine_amount", "size"), avg_fine=("fine_amount", "mean")).reset_index()
    out["avg_fine"] = out["avg_fine"].round(2)
    return out.sort_values(["avg_fine", column], ascending=[False, True]).reset_index(drop=True)


def repeat_offender_comparison(df: pd.DataFrame) -> pd.DataFrame:
    label = np.where(df["is_repeat_offender"].isna(), "unknown", np.where(df["is_repeat_offender"].fillna(False), "repeat", "non_repeat"))
    out = df.assign(offender_group=label).groupby("offender_group").agg(
        cnt=("fine_amount", "size"), avg_fine=("fine_amount", "mean")
    )
    out["avg_fine"] = out["avg_fine"].round(2)
    return out.reset_index().sort_values("offender_group").reset_index(drop=True)


def high_fine_mask(df: pd.DataFrame, threshold: float) -> pd.Series:
    """Boolean mask: fines strictly above a fixed threshold (Boolean Masking)."""
    return df["fine_amount"] > threshold


def top_percent_fines(df: pd.DataFrame, percent: float = 10.0) -> tuple[float, pd.DataFrame]:
    """Rows in the top ``percent`` of fines. Uses the continuous quantile, like SQL percentile_cont."""
    if df.empty:
        return float("nan"), df.copy()
    cutoff = float(np.quantile(df["fine_amount"].to_numpy(dtype=float), 1 - percent / 100.0))
    rows = df[df["fine_amount"] >= cutoff].sort_values(["fine_amount", "violation_id"], ascending=[False, True])
    return cutoff, rows.reset_index(drop=True)


# ---------------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------------
def _records(df: pd.DataFrame) -> List[dict]:
    return json.loads(df.to_json(orient="records", force_ascii=False))


def build_report(
    df: pd.DataFrame,
    fine_threshold: float,
    reject_reason_counts: Optional[Dict[str, int]] = None,
    rows_rejected: int = 0,
) -> dict:
    cutoff, top_rows = top_percent_fines(df)
    by_type = counts_by(df, "violation_type")
    by_district = counts_by_district(df)
    return {
        "total_violations": total_violations(df),
        "most_frequent_violation_type": _records(by_type.head(1))[0] if len(df) else None,
        "top_district": _records(by_district.head(1))[0] if len(df) else None,
        "violations_by_type": _records(by_type),
        "violations_by_vehicle_type": _records(vehicle_share(df)),
        "top5_districts": _records(top_districts(df)),
        "top_violation_per_district": _records(top_violation_per_district(df)),
        "monthly_trend": _records(monthly_counts(df)),
        "fine_summary": fine_summary(df),
        "mean_fine_by_violation_type": _records(mean_fine_by(df, "violation_type")),
        "repeat_offender_comparison": _records(repeat_offender_comparison(df)),
        "fine_threshold": fine_threshold,
        "violations_above_threshold": int(high_fine_mask(df, fine_threshold).sum()),
        "top_10_percent_fines": {"cutoff": round(cutoff, 2), "count": int(len(top_rows))},
        "rejected_rows": rows_rejected,
        "reject_reasons": reject_reason_counts or {},
    }


def _md_table(rows: List[dict]) -> str:
    if not rows:
        return "_no data_\n"
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def report_to_markdown(report: dict) -> str:
    fs = report["fine_summary"]
    top10 = report["top_10_percent_fines"]
    parts = [
        "# Traffic violations - analysis report\n",
        f"- Total valid violations: **{report['total_violations']}**",
        f"- Rejected rows (see rejected_records.csv): **{report['rejected_rows']}**",
        f"- Most frequent violation type: **{(report['most_frequent_violation_type'] or {}).get('violation_type')}**",
        f"- Top district: **{(report['top_district'] or {}).get('city')} / {(report['top_district'] or {}).get('district')}**",
        f"- Fine amount - mean: {fs['mean']}, median: {fs['median']}, min: {fs['min']}, max: {fs['max']}",
        f"- Violations with fine > {report['fine_threshold']:.0f}: {report['violations_above_threshold']}",
        f"- Top 10% fines: cutoff {top10['cutoff']}, {top10['count']} records\n",
        "## Violations by type\n", _md_table(report["violations_by_type"]),
        "## Vehicle type share\n", _md_table(report["violations_by_vehicle_type"]),
        "## Top 5 districts\n", _md_table(report["top5_districts"]),
        "## Monthly trend\n", _md_table(report["monthly_trend"]),
        "## Mean fine by violation type\n", _md_table(report["mean_fine_by_violation_type"]),
        "## Repeat offenders vs others\n", _md_table(report["repeat_offender_comparison"]),
        "## Rejected rows by reason\n",
        _md_table([{"reason": k, "rows": v} for k, v in sorted(report["reject_reasons"].items())]),
    ]
    return "\n".join(parts)


def write_report(report: dict, out_dir: Path | str) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "analysis_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
    )
    (out_dir / "analysis_report.md").write_text(report_to_markdown(report), encoding="utf-8")


# ---------------------------------------------------------------------------------
# SQL cross-check (used by the integration tests and by --compare-sql)
# ---------------------------------------------------------------------------------
def load_queries(path: Path | str = QUERIES_FILE) -> Dict[str, str]:
    """Split analysis_queries.sql into {name: sql} using the '-- name:' headers."""
    text = Path(path).read_text(encoding="utf-8")
    headers = list(_QUERY_HEADER.finditer(text))
    return {
        h.group(1): text[h.end() : (headers[i + 1].start() if i + 1 < len(headers) else len(text))].strip()
        for i, h in enumerate(headers)
    }


def run_query(conn, sql: str) -> pd.DataFrame:
    frame = pd.read_sql(sa.text(sql), conn)
    for col in frame.columns:  # NUMERIC arrives as Decimal -> float
        if frame[col].dtype == object and len(frame) and frame[col].map(lambda v: hasattr(v, "as_tuple")).all():
            frame[col] = frame[col].astype(float)
    return frame


def _same(sql_df: pd.DataFrame, pandas_df: pd.DataFrame, sort_by: List[str], atol: float = 0.011) -> bool:
    a = sql_df.sort_values(sort_by).reset_index(drop=True)
    b = pandas_df[list(sql_df.columns)].sort_values(sort_by).reset_index(drop=True)
    if a.shape != b.shape:
        return False
    for col in a.columns:
        if pd.api.types.is_numeric_dtype(a[col]) and pd.api.types.is_numeric_dtype(b[col]):
            if not np.allclose(a[col].astype(float), b[col].astype(float), atol=atol, equal_nan=True):
                return False
        elif not (a[col].astype(str).to_numpy() == b[col].astype(str).to_numpy()).all():
            return False
    return True


def compare_sql_with_pandas(engine, df: pd.DataFrame, queries: Optional[Dict[str, str]] = None) -> List[dict]:
    """Run key SQL queries and compare them with the Pandas result on the same data."""
    queries = queries or load_queries()
    cutoff, top_rows = top_percent_fines(df)
    checks = []

    with engine.connect() as conn:
        def record(name: str, ok: bool, sql_value, pandas_value) -> None:
            checks.append({"check": name, "ok": bool(ok), "sql": sql_value, "pandas": pandas_value})

        total = int(run_query(conn, queries["q01_total_violations"]).iloc[0, 0])
        record("q01 total violations", total == len(df), total, len(df))

        sql_df = run_query(conn, queries["q04_avg_fine_by_violation_type"])
        record("q04 avg fine by type", _same(sql_df, mean_fine_by(df, "violation_type"), ["violation_type"]),
               len(sql_df), len(mean_fine_by(df, "violation_type")))

        sql_df = run_query(conn, queries["q05_monthly_trend"])[["year_month", "cnt"]]
        record("q05 monthly counts", _same(sql_df, monthly_counts(df), ["year_month"]), len(sql_df), len(monthly_counts(df)))

        sql_df = run_query(conn, queries["q06_vehicle_type_share"])
        record("q06 vehicle share", _same(sql_df, vehicle_share(df), ["vehicle_type"]), len(sql_df), len(vehicle_share(df)))

        sql_df = run_query(conn, queries["q07_top5_districts"])[["city", "district", "cnt"]]
        record("q07 top 5 districts", _same(sql_df, top_districts(df), ["city", "district"]), len(sql_df), 5)

        sql_df = run_query(conn, queries["q08_top_violation_per_district"])
        record("q08 top violation per district",
               _same(sql_df, top_violation_per_district(df), ["city", "district"]), len(sql_df),
               len(top_violation_per_district(df)))

        sql_df = run_query(conn, queries["q09_repeat_offender_fine"])
        record("q09 repeat offender fines",
               _same(sql_df, repeat_offender_comparison(df), ["offender_group"]), len(sql_df),
               len(repeat_offender_comparison(df)))

        sql_df = run_query(conn, queries["q10_top_10_percent_fines"])
        same_ids = set(sql_df["violation_id"]) == set(top_rows["violation_id"])
        record("q10 top 10 percent fines", same_ids, len(sql_df), len(top_rows))
    return checks


# ---------------------------------------------------------------------------------
# command line: python -m src.analysis --input data/processed/traffic_violations_clean.csv
# ---------------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Print the analysis report for a clean CSV.")
    parser.add_argument("--input", default=str(PROJECT_ROOT / "data" / "processed" / "traffic_violations_clean.csv"))
    parser.add_argument("--fine-threshold", type=float, default=2_000_000.0)
    args = parser.parse_args(argv)
    df = pd.read_csv(args.input, parse_dates=["violation_date"], dtype={"is_repeat_offender": "boolean"})
    print(report_to_markdown(build_report(df, args.fine_threshold)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Automated tests for the traffic-violations pipeline.

* Unit tests    - no database needed (validation, cleaning, analysis, config, retry).
* Boundary tests - empty file, missing column, bad date, negative fine, duplicate id,
                   unreachable database.
* Integration tests (marker: integration) - need PostgreSQL; they are skipped
  automatically when DB_PASSWORD is not set or the database is unreachable.
  Each test uses its own temporary schema and drops it afterwards.
"""
from __future__ import annotations

import os
import uuid
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from sqlalchemy.exc import OperationalError

from src import analysis
from src.config import ConfigError, Settings
from src.data_cleaning import UNKNOWN_LABEL, clean, normalize_text, split_invalid_coordinates
from src.data_validation import (
    DUPLICATE_ID,
    EXPECTED_COLUMNS,
    INCOMPLETE_COORDINATES,
    INVALID_BOOLEAN,
    INVALID_DATE,
    INVALID_FINE,
    INVALID_LATITUDE,
    INVALID_LONGITUDE,
    NEGATIVE_FINE,
    DataValidationError,
    SchemaError,
    profile_dataframe,
    read_raw_csv,
    validate,
    write_rejected_csv,
)
from src.database_loader import (
    DatabaseConnectionError,
    apply_schema,
    build_engine,
    friendly_message,
    is_transient,
    load_to_database,
    retry_call,
    wait_for_database,
)
from src.pipeline import EXIT_BAD_INPUT, EXIT_OK, main, run

# ------------------------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------------------------
DEFAULTS = {
    "violation_date": "2025-03-10 10:00:00",
    "city": "تهران",
    "district": "منطقه 1",
    "vehicle_type": "سواری",
    "violation_type": "سرعت غیرمجاز",
    "fine_amount": "1000000",
    "is_repeat_offender": "False",
    "latitude": "35.70",
    "longitude": "51.40",
}


def make_raw(*overrides: dict) -> pd.DataFrame:
    """Raw (all-string) DataFrame; each dict overrides the defaults of one row."""
    rows = []
    for i, ov in enumerate(overrides or [{}, {}, {}], start=1):
        row = {"violation_id": f"TV{i:06d}", **DEFAULTS, **ov}
        rows.append(row)
    return pd.DataFrame(rows, columns=EXPECTED_COLUMNS)


def reasons_of(result, violation_id: str):
    rej = result.rejected
    return list(rej.loc[rej["violation_id"] == violation_id, "reject_reasons"].iloc[0])


def write_csv(path, df: pd.DataFrame):
    df.to_csv(path, index=False, encoding="utf-8")
    return path


@pytest.fixture
def base_env(tmp_path):
    return {
        "APP_ENV": "develop",
        "DB_PASSWORD": "secret-pw",
        "OUTPUT_DIR": str(tmp_path / "out"),
        "LOG_DIR": str(tmp_path / "logs"),
    }


# ------------------------------------------------------------------------------------
# validation - one test per rule
# ------------------------------------------------------------------------------------
class TestValidation:
    def test_clean_data_has_no_rejects(self):
        result = validate(make_raw())
        assert result.rows_valid == 3 and result.rows_rejected == 0

    def test_null_required_field_is_rejected(self):
        result = validate(make_raw({}, {"fine_amount": None}, {"violation_type": "  "}))
        assert reasons_of(result, "TV000002") == ["null_fine_amount"]
        assert reasons_of(result, "TV000003") == ["null_violation_type"]

    def test_invalid_date_is_rejected(self):
        result = validate(make_raw({}, {"violation_date": "تاریخ نامعتبر"}, {"violation_date": "2025-13-45 99:99:99"}))
        assert result.rows_rejected == 2
        assert INVALID_DATE in reasons_of(result, "TV000002")

    def test_iso_date_variants_are_accepted(self):
        result = validate(make_raw({"violation_date": "2025-03-10"}, {"violation_date": "2025-03-10T08:30:00"}))
        assert result.rows_rejected == 0

    def test_negative_fine_is_rejected(self):
        result = validate(make_raw({"fine_amount": "-250000"}))
        assert reasons_of(result, "TV000001") == [NEGATIVE_FINE]

    def test_non_numeric_fine_is_rejected(self):
        result = validate(make_raw({"fine_amount": "abc"}))
        assert reasons_of(result, "TV000001") == [INVALID_FINE]

    def test_zero_fine_is_allowed(self):
        assert validate(make_raw({"fine_amount": "0"})).rows_rejected == 0

    @pytest.mark.parametrize(
        "lat, lon, expected",
        [
            ("95", "51.4", INVALID_LATITUDE),
            ("-90.5", "51.4", INVALID_LATITUDE),
            ("35.7", "210", INVALID_LONGITUDE),
            ("35.7", "-181", INVALID_LONGITUDE),
            ("north", "51.4", INVALID_LATITUDE),
            (None, "51.4", INCOMPLETE_COORDINATES),
            ("35.7", None, INCOMPLETE_COORDINATES),
        ],
    )
    def test_bad_coordinates_are_rejected(self, lat, lon, expected):
        result = validate(make_raw({"latitude": lat, "longitude": lon}))
        assert expected in reasons_of(result, "TV000001")

    def test_boundary_coordinates_are_valid(self):
        result = validate(make_raw({"latitude": "90", "longitude": "-180"}, {"latitude": "-90", "longitude": "180"}))
        assert result.rows_rejected == 0

    def test_missing_coordinates_pair_is_valid(self):
        assert validate(make_raw({"latitude": None, "longitude": None})).rows_rejected == 0

    def test_invalid_boolean_is_rejected(self):
        result = validate(make_raw({"is_repeat_offender": "maybe"}, {"is_repeat_offender": None}))
        assert reasons_of(result, "TV000001") == [INVALID_BOOLEAN]
        assert result.rows_valid == 1  # missing boolean is allowed (unknown)

    def test_duplicate_id_keeps_first_and_rejects_rest(self):
        raw = make_raw({}, {}, {})
        raw.loc[2, "violation_id"] = "TV000001"
        result = validate(raw)
        assert result.rows_rejected == 1
        assert reasons_of(result, "TV000001") == [DUPLICATE_ID]
        assert int(result.rejected["source_row"].iloc[0]) == 4  # line 4 of the CSV
        assert "TV000001" in set(result.valid["violation_id"])

    def test_duplicate_of_an_invalid_row_keeps_the_valid_one(self):
        raw = make_raw({"fine_amount": "-5"}, {})
        raw.loc[1, "violation_id"] = "TV000001"
        result = validate(raw)
        assert result.rows_valid == 1 and result.valid["fine_amount"].iloc[0] == "1000000"
        assert reasons_of(result, "TV000001") == [NEGATIVE_FINE]

    def test_row_with_several_problems_lists_all_reasons(self):
        result = validate(make_raw({"fine_amount": "-1", "violation_date": "bad"}))
        assert set(reasons_of(result, "TV000001")) == {NEGATIVE_FINE, INVALID_DATE}

    def test_nothing_is_lost(self):
        raw = make_raw({"fine_amount": "-1"}, {}, {"violation_date": "x"}, {})
        result = validate(raw)
        assert result.rows_valid + result.rows_rejected == len(raw)

    def test_empty_dataframe_is_handled(self):
        result = validate(pd.DataFrame(columns=EXPECTED_COLUMNS))
        assert result.rows_valid == 0 and result.rows_rejected == 0

    def test_missing_column_raises_schema_error(self):
        with pytest.raises(SchemaError, match="fine_amount"):
            validate(make_raw().drop(columns=["fine_amount"]))

    def test_profile_reports_counts(self):
        raw = make_raw({}, {"district": None})
        raw.loc[1, "violation_id"] = "TV000001"
        prof = profile_dataframe(raw)
        assert prof["rows"] == 2 and prof["null_counts"]["district"] == 1 and prof["duplicate_id_values"] == 1

    def test_rejected_csv_contains_reasons(self, tmp_path):
        result = validate(make_raw({"fine_amount": "-1"}))
        path = write_rejected_csv(result.rejected, tmp_path / "rej.csv")
        out = pd.read_csv(path, encoding="utf-8-sig")
        assert out.loc[0, "reject_reasons"] == NEGATIVE_FINE and out.loc[0, "source_row"] == 2


class TestReadingFiles:
    def test_missing_file(self, tmp_path):
        with pytest.raises(DataValidationError, match="not found"):
            read_raw_csv(tmp_path / "nope.csv")

    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty.csv"
        path.write_text("")
        with pytest.raises(DataValidationError, match="empty"):
            read_raw_csv(path)

    def test_header_only_file_gives_zero_rows(self, tmp_path):
        path = write_csv(tmp_path / "h.csv", pd.DataFrame(columns=EXPECTED_COLUMNS))
        assert len(read_raw_csv(path)) == 0

    def test_missing_column_in_file(self, tmp_path):
        path = write_csv(tmp_path / "m.csv", make_raw().drop(columns=["city"]))
        with pytest.raises(SchemaError, match="city"):
            read_raw_csv(path)

    def test_extra_column_is_ignored_by_clean(self):
        raw = make_raw()
        raw["new_column"] = "x"
        cleaned = clean(validate(raw).valid)
        assert list(cleaned.columns) == EXPECTED_COLUMNS


# ------------------------------------------------------------------------------------
# cleaning
# ------------------------------------------------------------------------------------
class TestCleaning:
    def test_types_after_cleaning(self):
        cleaned = clean(validate(make_raw()).valid)
        assert str(cleaned["violation_date"].dtype).startswith("datetime64")
        assert cleaned["fine_amount"].dtype == float
        assert str(cleaned["is_repeat_offender"].dtype) == "boolean"

    def test_placeholders_and_nulls_become_unknown_label(self):
        raw = make_raw({"city": "شهر نامشخص"}, {"vehicle_type": "نوع نامشخص"}, {"district": None, "vehicle_type": None})
        cleaned = clean(validate(raw).valid)
        assert cleaned.loc[0, "city"] == UNKNOWN_LABEL
        assert cleaned.loc[1, "vehicle_type"] == UNKNOWN_LABEL
        assert cleaned.loc[2, "district"] == UNKNOWN_LABEL and cleaned.loc[2, "vehicle_type"] == UNKNOWN_LABEL

    def test_unknown_repeat_offender_stays_null_not_false(self):
        cleaned = clean(validate(make_raw({"is_repeat_offender": None})).valid)
        assert pd.isna(cleaned.loc[0, "is_repeat_offender"])

    def test_text_is_normalised(self):
        assert normalize_text("  منطقه   ۹ ") == "منطقه 9"
        assert normalize_text("علي") == "علی"
        assert pd.isna(normalize_text("   "))

    def test_output_is_sorted_by_id(self):
        raw = make_raw({}, {}, {}).iloc[::-1]
        assert list(clean(validate(raw).valid)["violation_id"]) == ["TV000001", "TV000002", "TV000003"]

    def test_cleaning_is_deterministic(self):
        raw = make_raw({}, {"district": None}, {})
        pd.testing.assert_frame_equal(clean(validate(raw).valid), clean(validate(raw).valid))

    def test_split_invalid_coordinates(self):
        df = pd.DataFrame({"latitude": [35.0, 95.0, np.nan, np.nan], "longitude": [51.0, 51.0, 51.0, np.nan]})
        ok, bad = split_invalid_coordinates(df)
        assert len(ok) == 2 and len(bad) == 2  # valid pair + empty pair stay; out-of-range + half-missing go


# ------------------------------------------------------------------------------------
# analysis (Pandas / NumPy)
# ------------------------------------------------------------------------------------
@pytest.fixture
def small_clean():
    raw = make_raw(
        {"fine_amount": "1000000", "violation_type": "A", "city": "تهران", "district": "منطقه 1", "violation_date": "2025-01-05 10:00:00", "is_repeat_offender": "True"},
        {"fine_amount": "2000000", "violation_type": "A", "city": "تهران", "district": "منطقه 1", "violation_date": "2025-01-20 10:00:00", "is_repeat_offender": "False"},
        {"fine_amount": "3000000", "violation_type": "B", "city": "مشهد", "district": "منطقه 1", "violation_date": "2025-02-02 10:00:00", "is_repeat_offender": None},
        {"fine_amount": "4000000", "violation_type": "B", "city": "تهران", "district": "منطقه 2", "violation_date": "2025-02-03 10:00:00", "is_repeat_offender": "False"},
    )
    return clean(validate(raw).valid)


class TestAnalysis:
    def test_total(self, small_clean):
        assert analysis.total_violations(small_clean) == 4

    def test_fine_summary_numpy(self, small_clean):
        s = analysis.fine_summary(small_clean)
        assert s == {"mean": 2500000.0, "median": 2500000.0, "min": 1000000.0, "max": 4000000.0}

    def test_fine_summary_of_empty_frame(self):
        empty = clean(validate(pd.DataFrame(columns=EXPECTED_COLUMNS)).valid)
        assert np.isnan(analysis.fine_summary(empty)["mean"])

    def test_counts_by_type_tie_is_alphabetical(self, small_clean):
        out = analysis.counts_by(small_clean, "violation_type")
        assert list(out["violation_type"]) == ["A", "B"] and list(out["cnt"]) == [2, 2]

    def test_district_key_includes_city(self, small_clean):
        out = analysis.counts_by_district(small_clean)
        assert len(out) == 3  # 'منطقه 1' of Tehran and of Mashhad are different districts
        assert out.iloc[0]["city"] == "تهران" and out.iloc[0]["district"] == "منطقه 1" and out.iloc[0]["cnt"] == 2

    def test_monthly_counts(self, small_clean):
        out = analysis.monthly_counts(small_clean)
        assert list(out["year_month"]) == ["2025-01", "2025-02"] and list(out["cnt"]) == [2, 2]

    def test_vehicle_share_sums_to_100(self, small_clean):
        assert analysis.vehicle_share(small_clean)["share_pct"].sum() == pytest.approx(100.0)

    def test_boolean_masking_threshold(self, small_clean):
        mask = analysis.high_fine_mask(small_clean, 2_500_000)
        assert mask.sum() == 2 and set(small_clean[mask]["fine_amount"]) == {3000000.0, 4000000.0}

    def test_top_percent_uses_continuous_quantile(self, small_clean):
        cutoff, rows = analysis.top_percent_fines(small_clean, 10)
        assert cutoff == pytest.approx(np.quantile([1e6, 2e6, 3e6, 4e6], 0.9)) and len(rows) == 1

    def test_repeat_offender_groups(self, small_clean):
        out = analysis.repeat_offender_comparison(small_clean).set_index("offender_group")
        assert set(out.index) == {"repeat", "non_repeat", "unknown"}
        assert out.loc["non_repeat", "avg_fine"] == 3000000.0

    def test_top_violation_per_district(self, small_clean):
        out = analysis.top_violation_per_district(small_clean)
        row = out[(out["city"] == "تهران") & (out["district"] == "منطقه 1")].iloc[0]
        assert row["violation_type"] == "A" and row["cnt"] == 2

    def test_queries_file_has_cte_and_two_window_functions(self):
        text = "\n".join(analysis.load_queries().values()).upper()
        assert "WITH " in text
        assert sum(fn in text for fn in ("ROW_NUMBER()", "RANK()", "SUM(COUNT(*)) OVER", "LAG(")) >= 2


# ------------------------------------------------------------------------------------
# configuration
# ------------------------------------------------------------------------------------
class TestConfig:
    def test_missing_password_is_a_clear_error(self):
        with pytest.raises(ConfigError, match="DB_PASSWORD"):
            Settings.from_env({"APP_ENV": "develop"})

    def test_password_not_required_when_db_is_skipped(self):
        assert Settings.from_env({}, require_db=False).db_password == ""

    def test_unknown_environment_is_rejected(self):
        with pytest.raises(ConfigError, match="APP_ENV"):
            Settings.from_env({"APP_ENV": "qa", "DB_PASSWORD": "x"})

    @pytest.mark.parametrize("env", ["develop", "stage", "production"])
    def test_all_environments_are_accepted(self, env):
        assert Settings.from_env({"APP_ENV": env, "DB_PASSWORD": "x"}).app_env == env

    def test_invalid_number_is_rejected(self):
        with pytest.raises(ConfigError, match="DB_PORT"):
            Settings.from_env({"DB_PASSWORD": "x", "DB_PORT": "abc"})

    def test_password_is_never_in_repr_or_description(self):
        s = Settings.from_env({"DB_PASSWORD": "s3cr3t-value"})
        assert "s3cr3t-value" not in repr(s) and "s3cr3t-value" not in s.describe_database()

    def test_unsafe_schema_name_is_rejected(self):
        with pytest.raises(ConfigError, match="DB_SCHEMA"):
            Settings.from_env({"DB_PASSWORD": "x", "DB_SCHEMA": 'public"; DROP TABLE x;--'})


# ------------------------------------------------------------------------------------
# retry + database failures (no database required)
# ------------------------------------------------------------------------------------
def _op_error(message: str) -> OperationalError:
    return OperationalError("SELECT 1", {}, Exception(message))


class TestRetryAndFailures:
    @pytest.fixture
    def settings(self):
        return Settings.from_env({"DB_PASSWORD": "pw-123", "DB_RETRY_ATTEMPTS": "3", "DB_RETRY_DELAY_SEC": "0"})

    def test_transient_error_is_retried_then_succeeds(self, settings):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise _op_error("connection refused")
            return "ok"

        assert retry_call(flaky, settings, sleep=lambda s: None) == "ok" and len(calls) == 3

    def test_gives_up_after_limited_attempts(self, settings):
        calls = []

        def always_down():
            calls.append(1)
            raise _op_error("connection refused")

        with pytest.raises(DatabaseConnectionError):
            retry_call(always_down, settings, sleep=lambda s: None)
        assert len(calls) == 3

    def test_wrong_password_is_not_retried(self, settings):
        calls = []

        def bad_login():
            calls.append(1)
            raise _op_error('password authentication failed for user "x"')

        with pytest.raises(DatabaseConnectionError):
            retry_call(bad_login, settings, sleep=lambda s: None)
        assert len(calls) == 1

    def test_backoff_doubles(self, settings):
        waits = []
        s = replace(settings, db_retry_delay_sec=1.0, db_retry_attempts=4)

        def down():
            raise _op_error("connection refused")

        with pytest.raises(DatabaseConnectionError):
            retry_call(down, s, sleep=waits.append)
        assert waits == [1.0, 2.0, 4.0]

    def test_transient_detection(self):
        assert is_transient(_op_error("the database system is starting up"))
        assert not is_transient(_op_error('database "x" does not exist'))

    def test_unreachable_database_gives_friendly_error_without_password(self):
        s = Settings.from_env(
            {"DB_PASSWORD": "pw-123", "DB_HOST": "127.0.0.1", "DB_PORT": "1",
             "DB_RETRY_ATTEMPTS": "2", "DB_RETRY_DELAY_SEC": "0", "DB_CONNECT_TIMEOUT_SEC": "1"}
        )
        engine = build_engine(s)
        with pytest.raises(DatabaseConnectionError) as info:
            wait_for_database(engine, s)
        message = str(info.value)
        assert "127.0.0.1:1" in message and "DB_HOST" in message and "pw-123" not in message
        engine.dispose()

    def test_friendly_message_mentions_service_name_hint(self):
        s = Settings.from_env({"DB_PASSWORD": "x"})
        assert "service name 'db'" in friendly_message(s, _op_error("connection refused"))


# ------------------------------------------------------------------------------------
# command line behaviour / exit codes (no database required: --skip-db)
# ------------------------------------------------------------------------------------
class TestCommandLine:
    def _env(self, monkeypatch, base_env):
        for key, value in base_env.items():
            monkeypatch.setenv(key, value)

    def test_success_with_skip_db(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        csv = write_csv(tmp_path / "in.csv", make_raw({}, {"fine_amount": "-5"}))
        assert main(["--input", str(csv), "--skip-db"]) == EXIT_OK
        out = tmp_path / "out"
        assert (out / "rejected_records.csv").exists() and (out / "traffic_violations_clean.csv").exists()
        assert (out / "run_summary.json").exists() and (out / "analysis_report.md").exists()

    def test_missing_file_exit_code(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        assert main(["--input", str(tmp_path / "x.csv"), "--skip-db"]) == EXIT_BAD_INPUT

    def test_empty_file_exit_code(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        (tmp_path / "e.csv").write_text("")
        assert main(["--input", str(tmp_path / "e.csv"), "--skip-db"]) == EXIT_BAD_INPUT

    def test_missing_column_exit_code(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        csv = write_csv(tmp_path / "m.csv", make_raw().drop(columns=["district"]))
        assert main(["--input", str(csv), "--skip-db"]) == EXIT_BAD_INPUT

    def test_header_only_file_is_not_an_error(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        csv = write_csv(tmp_path / "h.csv", pd.DataFrame(columns=EXPECTED_COLUMNS))
        assert main(["--input", str(csv), "--skip-db"]) == EXIT_OK

    def test_missing_password_exit_code(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        monkeypatch.delenv("DB_PASSWORD")
        csv = write_csv(tmp_path / "in.csv", make_raw())
        assert main(["--input", str(csv)]) == EXIT_BAD_INPUT

    def test_same_input_gives_same_report(self, tmp_path, monkeypatch, base_env):
        self._env(monkeypatch, base_env)
        csv = write_csv(tmp_path / "in.csv", make_raw({}, {"city": "مشهد"}, {"fine_amount": "-1"}))
        main(["--input", str(csv), "--skip-db"])
        first = (tmp_path / "out" / "analysis_report.json").read_text(encoding="utf-8")
        main(["--input", str(csv), "--skip-db"])
        assert first == (tmp_path / "out" / "analysis_report.json").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------
# integration tests (PostgreSQL)
# ------------------------------------------------------------------------------------
@pytest.fixture
def db_settings(tmp_path):
    if not os.environ.get("DB_PASSWORD"):
        pytest.skip("DB_PASSWORD not set - integration tests need PostgreSQL")
    schema = f"test_{uuid.uuid4().hex[:8]}"
    env = dict(os.environ, DB_SCHEMA=schema, DB_RETRY_ATTEMPTS="1", DB_RETRY_DELAY_SEC="0",
               OUTPUT_DIR=str(tmp_path / "out"), LOG_DIR=str(tmp_path / "logs"))
    settings = Settings.from_env(env)
    engine = build_engine(settings)
    try:
        engine.connect().close()
    except OperationalError:
        engine.dispose()
        pytest.skip("PostgreSQL is not reachable - integration test skipped")
    yield settings
    with engine.begin() as conn:
        conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
    engine.dispose()


def _scalar(settings, sql):
    engine = build_engine(settings)
    try:
        with engine.connect() as conn:
            return conn.exec_driver_sql(sql).scalar()
    finally:
        engine.dispose()


def _sample_csv(tmp_path):
    raw = make_raw(
        {"violation_type": "سرعت غیرمجاز", "fine_amount": "1000000", "violation_date": "2025-01-05 10:00:00"},
        {"violation_type": "پارک دوبل", "fine_amount": "2000000", "violation_date": "2025-01-25 11:00:00", "city": "مشهد", "is_repeat_offender": "True"},
        {"violation_type": "پارک دوبل", "fine_amount": "3000000", "violation_date": "2025-02-02 12:00:00", "is_repeat_offender": None},
        {"fine_amount": "-1"},                              # rejected: negative fine
        {"violation_date": "not a date"},                   # rejected: invalid date
        {"fine_amount": "1500000", "latitude": "95"},       # rejected: bad latitude
        {"fine_amount": "4000000", "violation_date": "2025-02-10 09:00:00"},
    )
    raw.loc[6, "violation_id"] = "TV000001"                 # rejected: duplicate id
    return write_csv(tmp_path / "sample.csv", raw)


@pytest.mark.integration
class TestIntegration:
    def test_file_to_database_end_to_end(self, db_settings, tmp_path):
        settings = replace(db_settings, input_csv=_sample_csv(tmp_path))
        summary = run(settings)
        assert (summary["rows_read"], summary["rows_valid"], summary["rows_rejected"]) == (7, 3, 4)
        assert summary["rows_inserted"] == 3 and summary["rows_already_present"] == 0
        assert _scalar(settings, "SELECT COUNT(*) FROM traffic_violations") == 3
        assert _scalar(settings, "SELECT COUNT(*) FROM rejected_records") == 4

    def test_rerun_does_not_create_duplicates(self, db_settings, tmp_path):
        settings = replace(db_settings, input_csv=_sample_csv(tmp_path))
        run(settings)
        second = run(settings)
        assert second["rows_inserted"] == 0 and second["rows_already_present"] == 3
        assert _scalar(settings, "SELECT COUNT(*) FROM traffic_violations") == 3
        assert _scalar(settings, "SELECT COUNT(*) FROM rejected_records") == 4  # replaced, not doubled
        assert _scalar(settings, "SELECT COUNT(*) FROM pipeline_runs") == 2     # audit: one row per run

    def test_new_rows_in_a_second_file_are_added_once(self, db_settings, tmp_path):
        run(replace(db_settings, input_csv=_sample_csv(tmp_path)))
        extra = write_csv(tmp_path / "second.csv", make_raw({}, {}, {}, {}).assign(
            violation_id=["TV000001", "TV000002", "TV000050", "TV000051"]))
        result = run(replace(db_settings, input_csv=extra))
        assert result["rows_inserted"] == 2 and result["rows_already_present"] == 2

    def test_reject_reasons_are_stored_and_queryable(self, db_settings, tmp_path):
        run(replace(db_settings, input_csv=_sample_csv(tmp_path)))
        reasons = _scalar(db_settings, "SELECT array_to_string(array_agg(DISTINCT r ORDER BY r), ',') "
                                       "FROM rejected_records, unnest(reject_reasons) r")
        assert reasons == f"{DUPLICATE_ID},{INVALID_DATE},{INVALID_LATITUDE},{NEGATIVE_FINE}"

    def test_database_constraints_protect_the_table(self, db_settings, tmp_path):
        run(replace(db_settings, input_csv=_sample_csv(tmp_path)))
        with pytest.raises(Exception):  # primary key
            _scalar(db_settings, "INSERT INTO traffic_violations (violation_id, violation_date, city, district, "
                                 "vehicle_type, violation_type, fine_amount, source_file) VALUES "
                                 "('TV000001', now(), 'c', 'd', 'v', 't', 1, 'f')")
        with pytest.raises(Exception):  # negative fine
            _scalar(db_settings, "INSERT INTO traffic_violations (violation_id, violation_date, city, district, "
                                 "vehicle_type, violation_type, fine_amount, source_file) VALUES "
                                 "('X1', now(), 'c', 'd', 'v', 't', -1, 'f')")

    def test_sql_results_match_pandas(self, db_settings, tmp_path):
        settings = replace(db_settings, input_csv=_sample_csv(tmp_path))
        run(settings)
        cleaned = pd.read_csv(settings.output_dir / "traffic_violations_clean.csv",
                              parse_dates=["violation_date"], dtype={"is_repeat_offender": "boolean"})
        engine = build_engine(settings)
        try:
            checks = analysis.compare_sql_with_pandas(engine, cleaned)
        finally:
            engine.dispose()
        failed = [c for c in checks if not c["ok"]]
        assert not failed, failed

    def test_apply_schema_twice_is_safe(self, db_settings):
        engine = build_engine(db_settings)
        try:
            apply_schema(engine, db_settings)
            apply_schema(engine, db_settings)
        finally:
            engine.dispose()

    def test_failed_load_rolls_back_everything(self, db_settings, tmp_path):
        settings = replace(db_settings, input_csv=_sample_csv(tmp_path))
        engine = build_engine(settings)
        try:
            wait_for_database(engine, settings)
            apply_schema(engine, settings)
            cleaned = clean(validate(read_raw_csv(settings.input_csv)).valid)
            cleaned.loc[0, "fine_amount"] = -1.0  # violates the CHECK constraint inside the transaction
            with pytest.raises(Exception):
                load_to_database(engine, settings, cleaned, validate(read_raw_csv(settings.input_csv)).rejected,
                                 "sample.csv", {"started_at": pd.Timestamp.now(tz="UTC").to_pydatetime(), "rows_read": 7})
        finally:
            engine.dispose()
        assert _scalar(settings, "SELECT COUNT(*) FROM traffic_violations") == 0
        assert _scalar(settings, "SELECT COUNT(*) FROM rejected_records") == 0
        assert _scalar(settings, "SELECT COUNT(*) FROM pipeline_runs") == 0

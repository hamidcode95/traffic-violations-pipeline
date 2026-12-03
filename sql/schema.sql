-- =====================================================================
-- schema.sql  -  data contract version 1  (PostgreSQL)
-- Safe to run many times: every statement is IF NOT EXISTS (idempotent).
-- Do not use the percent sign in this file (it is executed as-is by psycopg2).
-- =====================================================================

-- Main table: one row per valid traffic violation.
CREATE TABLE IF NOT EXISTS traffic_violations (
    violation_id        VARCHAR(20)       PRIMARY KEY,          -- uniqueness => idempotent loads
    violation_date      TIMESTAMP         NOT NULL,
    city                VARCHAR(50)       NOT NULL,
    district            VARCHAR(50)       NOT NULL,             -- 'نامشخص' when unknown
    vehicle_type        VARCHAR(50)       NOT NULL,             -- 'نامشخص' when unknown
    violation_type      VARCHAR(100)      NOT NULL,
    fine_amount         NUMERIC(14, 2)    NOT NULL,
    is_repeat_offender  BOOLEAN,                                -- NULL = unknown (not the same as FALSE)
    latitude            DOUBLE PRECISION,                       -- optional location
    longitude           DOUBLE PRECISION,
    source_file         VARCHAR(255)      NOT NULL,             -- lineage: which file loaded this row
    ingested_at         TIMESTAMPTZ       NOT NULL DEFAULT now(),
    CONSTRAINT ck_fine_non_negative   CHECK (fine_amount >= 0),
    CONSTRAINT ck_latitude_range      CHECK (latitude  BETWEEN -90  AND 90),
    CONSTRAINT ck_longitude_range     CHECK (longitude BETWEEN -180 AND 180),
    CONSTRAINT ck_coordinates_paired  CHECK ((latitude IS NULL) = (longitude IS NULL))
);

CREATE INDEX IF NOT EXISTS ix_tv_violation_date ON traffic_violations (violation_date);
CREATE INDEX IF NOT EXISTS ix_tv_city_district  ON traffic_violations (city, district);
CREATE INDEX IF NOT EXISTS ix_tv_violation_type ON traffic_violations (violation_type);

-- Quarantine table: rejected rows are never lost, they are stored with the reasons.
CREATE TABLE IF NOT EXISTS rejected_records (
    source_file     VARCHAR(255)  NOT NULL,
    source_row      INTEGER       NOT NULL,                     -- line number in the CSV (header = 1)
    violation_id    VARCHAR(50),
    reject_reasons  TEXT[]        NOT NULL,
    raw_record      JSONB         NOT NULL,                     -- the original values as read
    rejected_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (source_file, source_row)
);

-- Audit log: one row per successful pipeline run (counts of read/valid/rejected/loaded).
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id               BIGSERIAL     PRIMARY KEY,
    started_at           TIMESTAMPTZ   NOT NULL,
    finished_at          TIMESTAMPTZ   NOT NULL,
    app_env              VARCHAR(20)   NOT NULL,
    source_file          VARCHAR(255)  NOT NULL,
    rows_read            INTEGER       NOT NULL,
    rows_valid           INTEGER       NOT NULL,
    rows_rejected        INTEGER       NOT NULL,
    rows_inserted        INTEGER       NOT NULL,
    rows_already_present INTEGER       NOT NULL
);

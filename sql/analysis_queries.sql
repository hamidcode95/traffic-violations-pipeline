-- =====================================================================
-- analysis_queries.sql  -  answers to the business questions (PostgreSQL)
-- Each query starts with a "-- name: <id>" line so that the tests can load
-- and run exactly these queries (see src/analysis.py: load_queries).
-- Windows/CTE used: CTE (q05, q07, q08, q10), ROW_NUMBER (q07, q08),
-- RANK (q02), SUM() OVER (q05, q06), LAG (q05).
-- Note: district names repeat across cities ("منطقه 9" exists in Tehran AND
-- Mashhad), so every district question groups by (city, district).
-- =====================================================================

-- name: q01_total_violations
-- Q1. How many violations are stored?
SELECT COUNT(*) AS total_violations
FROM traffic_violations;

-- name: q02_violation_type_frequency
-- Q2. Which violation type is the most frequent? (rank 1 = most frequent)
SELECT violation_type,
       COUNT(*)                                  AS cnt,
       RANK() OVER (ORDER BY COUNT(*) DESC)      AS freq_rank
FROM traffic_violations
GROUP BY violation_type
ORDER BY cnt DESC, violation_type;

-- name: q03_top_district
-- Q3. Which district (city + district) has the most violations?
SELECT city, district, COUNT(*) AS cnt
FROM traffic_violations
GROUP BY city, district
ORDER BY cnt DESC, city, district
LIMIT 1;

-- name: q04_avg_fine_by_violation_type
-- Q4. Average fine per violation type.
SELECT violation_type,
       COUNT(*)                       AS cnt,
       ROUND(AVG(fine_amount), 2)     AS avg_fine
FROM traffic_violations
GROUP BY violation_type
ORDER BY avg_fine DESC, violation_type;

-- name: q05_monthly_trend
-- Q5. Monthly trend, with change versus the previous month and a running total.
WITH monthly AS (
    SELECT CAST(date_trunc('month', violation_date) AS date) AS month_start,
           COUNT(*)                                          AS cnt
    FROM traffic_violations
    GROUP BY 1
)
SELECT to_char(month_start, 'YYYY-MM')                      AS year_month,
       cnt,
       cnt - LAG(cnt) OVER (ORDER BY month_start)           AS change_vs_prev_month,
       SUM(cnt) OVER (ORDER BY month_start)                 AS cumulative_cnt
FROM monthly
ORDER BY month_start;

-- name: q06_vehicle_type_share
-- Q6. Share of each vehicle type in all violations.
SELECT vehicle_type,
       COUNT(*)                                                  AS cnt,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)        AS share_pct
FROM traffic_violations
GROUP BY vehicle_type
ORDER BY cnt DESC, vehicle_type;

-- name: q07_top5_districts
-- Q7. Top 5 districts by number of violations.
WITH district_counts AS (
    SELECT city, district, COUNT(*) AS cnt
    FROM traffic_violations
    GROUP BY city, district
)
SELECT city, district, cnt,
       ROW_NUMBER() OVER (ORDER BY cnt DESC, city, district) AS position
FROM district_counts
ORDER BY position
LIMIT 5;

-- name: q08_top_violation_per_district
-- Q8. Most frequent violation type inside every district (ties: alphabetical).
WITH counts AS (
    SELECT city, district, violation_type, COUNT(*) AS cnt
    FROM traffic_violations
    GROUP BY city, district, violation_type
),
ranked AS (
    SELECT city, district, violation_type, cnt,
           ROW_NUMBER() OVER (PARTITION BY city, district
                              ORDER BY cnt DESC, violation_type) AS rn
    FROM counts
)
SELECT city, district, violation_type, cnt
FROM ranked
WHERE rn = 1
ORDER BY city, district;

-- name: q09_repeat_offender_fine
-- Q9. Do repeat offenders pay different fines? (NULL = unknown history)
SELECT CASE WHEN is_repeat_offender IS NULL THEN 'unknown'
            WHEN is_repeat_offender         THEN 'repeat'
            ELSE 'non_repeat' END           AS offender_group,
       COUNT(*)                             AS cnt,
       ROUND(AVG(fine_amount), 2)           AS avg_fine
FROM traffic_violations
GROUP BY 1
ORDER BY 1;

-- name: q10_top_10_percent_fines
-- Q10. Records in the top 10 percent of fine amounts (continuous 90th percentile).
WITH threshold AS (
    SELECT percentile_cont(0.9) WITHIN GROUP (ORDER BY fine_amount) AS p90
    FROM traffic_violations
)
SELECT v.violation_id, v.city, v.district, v.violation_type, v.fine_amount
FROM traffic_violations v
CROSS JOIN threshold t
WHERE v.fine_amount >= t.p90
ORDER BY v.fine_amount DESC, v.violation_id;

-- name: q11_rejected_by_reason
-- Q11. How many records were rejected, and why? (one row may have several reasons)
SELECT reason, COUNT(*) AS rejected_rows
FROM rejected_records r
CROSS JOIN LATERAL unnest(r.reject_reasons) AS reason
GROUP BY reason
ORDER BY rejected_rows DESC, reason;

-- name: q11b_rejected_total
-- Q11 (total). Distinct rejected rows per source file.
SELECT source_file, COUNT(*) AS rejected_rows
FROM rejected_records
GROUP BY source_file
ORDER BY source_file;

-- name: q12_pipeline_runs
-- Audit: counts of every successful pipeline run (idempotency check: rows_inserted = 0 on re-runs).
SELECT run_id, app_env, source_file, rows_read, rows_valid, rows_rejected,
       rows_inserted, rows_already_present
FROM pipeline_runs
ORDER BY run_id;

-- ============================================================================
-- OVALENS DBMS CAPSTONE — HANDS-ON VERIFICATION & LIVE DEFENSE DEMO QUERIES
-- Run AFTER executing ovalens_dbms_complete_mysql.sql in MySQL Workbench / XAMPP
-- ============================================================================

USE ovalens_hatchery_db;

-- ============================================================================
-- 1. RECORD COUNTS: VERIFY EXACT RECORD COUNTS ACROSS ALL 15 TABLES
--    Independent Tables Rule : 5 to 50 records
--    Dependent Tables Rule   : 20 to 30 records
-- ============================================================================
SELECT '1. Independent' AS category, 'users'                      AS table_name, COUNT(*) AS row_count, '5 - 50'  AS required_range FROM users
UNION ALL SELECT '1. Independent', 'duck_breeds',                 COUNT(*), '5 - 50'  FROM duck_breeds
UNION ALL SELECT '1. Independent', 'breeder_farms',               COUNT(*), '5 - 50'  FROM breeder_farms
UNION ALL SELECT '1. Independent', 'incubators',                  COUNT(*), '5 - 50'  FROM incubators
UNION ALL SELECT '1. Independent', 'edge_devices',                COUNT(*), '5 - 50'  FROM edge_devices
UNION ALL SELECT '1. Independent', 'candling_anomaly_types',      COUNT(*), '5 - 50'  FROM candling_anomaly_types
UNION ALL SELECT '1. Independent', 'buyers',                      COUNT(*), '5 - 50'  FROM buyers
UNION ALL SELECT '2. Dependent',   'batches',                     COUNT(*), '20 - 30' FROM batches
UNION ALL SELECT '2. Dependent',   'candling_sessions',           COUNT(*), '20 - 30' FROM candling_sessions
UNION ALL SELECT '2. Dependent',   'egg_scans',                   COUNT(*), '20 - 30' FROM egg_scans
UNION ALL SELECT '2. Dependent',   'harvest_orders',              COUNT(*), '20 - 30' FROM harvest_orders
UNION ALL SELECT '2. Dependent',   'audit_logs',                  COUNT(*), '20 - 30' FROM audit_logs
UNION ALL SELECT '3. Associative', 'session_operator_assignments',COUNT(*), 'M:N (1:15, 2:10, 3:20, 4:18)' FROM session_operator_assignments
UNION ALL SELECT '3. Associative', 'scan_anomaly_detections',     COUNT(*), 'M:N (1:15, 2:10, 3:20, 4:18)' FROM scan_anomaly_detections
UNION ALL SELECT '3. Associative', 'batch_order_allocations',     COUNT(*), 'M:N (1:15, 2:10, 3:20, 4:18)' FROM batch_order_allocations;


-- ============================================================================
-- 2. RUBRIC #4 AUDIT: VERIFY M:N ASSOCIATIVE CARDINALITY DISTRIBUTIONS
--    Expected Top 4 Parents: Parent 1 -> 15 | Parent 2 -> 10 | Parent 3 -> 20 | Parent 4 -> 18
-- ============================================================================

-- 2A. M:N #1: Users <-> Candling Sessions
SELECT
    u.user_id AS parent_id,
    u.full_name,
    u.role,
    COUNT(soa.session_id) AS linked_child_records
FROM users u
INNER JOIN session_operator_assignments soa ON soa.user_id = u.user_id
WHERE u.user_id IN (1, 2, 3, 4)
GROUP BY u.user_id, u.full_name, u.role
ORDER BY u.user_id;

-- 2B. M:N #2: Candling Anomaly Types <-> Egg Scans
SELECT
    cat.anomaly_type_id AS parent_id,
    cat.anomaly_code,
    cat.anomaly_name,
    COUNT(sad.scan_id) AS linked_child_records
FROM candling_anomaly_types cat
INNER JOIN scan_anomaly_detections sad ON sad.anomaly_type_id = cat.anomaly_type_id
WHERE cat.anomaly_type_id IN (1, 2, 3, 4)
GROUP BY cat.anomaly_type_id, cat.anomaly_code, cat.anomaly_name
ORDER BY cat.anomaly_type_id;

-- 2C. M:N #3: Batches <-> Harvest Orders
SELECT
    b.batch_id AS parent_id,
    b.batch_code,
    COUNT(DISTINCT boa.order_id) AS linked_child_records
FROM batches b
INNER JOIN batch_order_allocations boa ON boa.batch_id = b.batch_id
WHERE b.batch_id IN (1, 2, 3, 4)
GROUP BY b.batch_id, b.batch_code
ORDER BY b.batch_id;


-- ============================================================================
-- 3. RUBRIC #5 DEMO: QUERY ALL 7 MULTI-TABLE SQL VIEWS (3 TO 5 TABLES EACH)
-- ============================================================================
SELECT * FROM vw_session_scan_totals;
SELECT * FROM vw_batch_candling_yield_summary;
SELECT * FROM vw_manual_review_anomaly_queue;
SELECT * FROM vw_operator_shift_workload;
SELECT * FROM vw_breeder_farm_quality_benchmark;
SELECT * FROM vw_monthly_penoy_and_duckling_sales;
SELECT * FROM vw_station_hardware_latency_audit;


-- ============================================================================
-- 4. RUBRIC #6 DEMO: CALL ALL 8 AGGREGATE STORED PROCEDURES
-- ============================================================================

-- SP 1: Total hatchery revenue between June and August 2026 (excluding unpaid orders)
CALL sp_get_revenue_by_period('2026-06-01', '2026-08-31', 'ALL', 1);

-- SP 2: Batch candling diagnostics for 'KAY' (Kayumanggi) scans with confidence >= 0.85
CALL sp_get_batch_candling_diagnostics('KAY', 0.8500);

-- SP 3: Active operator workload summary requiring at least 5 assigned sessions
CALL sp_get_operator_workload_summary('ALL', '2026-06-01', '2026-08-31', 5);

-- SP 4: Breeder farm yield across all municipalities & breeds (completed batches only)
CALL sp_get_breeder_farm_yield_report('', 'ALL', 1);

-- SP 5: Edge device ONNX latency health check (devices averaging <= 35.00 ms)
CALL sp_get_device_inference_performance('ALL', 35.00);

-- SP 6: Medium & High severity optical anomalies detected during June-August 2026
CALL sp_get_anomaly_frequency_analysis('ALL', 1, '2026-06-01', '2026-08-31');

-- SP 7: Users registered between May and July 2026 and all their recorded audit events
CALL sp_get_user_registration_and_audit_summary('2026-05-01', '2026-07-31', '');

-- SP 8: Day-10 Penoy cash salvage + incubator kWh electricity savings at PHP 12.50/kWh
CALL sp_get_economic_penoy_energy_roi('ALL', 12.50);


-- ============================================================================
-- 5. RUBRIC #7 DEMO: VERIFY ALL 7 TRIGGERS (POSITIVE PROOF + GUARD TESTS)
-- ============================================================================

-- 5A. Verify Trigger 2 (trg_batches_before_insert_schedule) scheduled the 28-day target for these Itik Pinas batches
SELECT batch_id, batch_code, breed_id, set_date, target_hatch_date,
       DATEDIFF(target_hatch_date, set_date) AS auto_computed_incubation_days
FROM batches
WHERE batch_id IN (1, 7, 19);

-- 5B. Inspect the two currently unresolved scans and the live session totals.
SELECT scan_id, routing_action FROM egg_scans WHERE routing_action = 'MANUAL_REVIEW';
SELECT session_id, session_code, total_scanned, fertile_count, infertile_count, manual_review_count, avg_inference_ms
FROM vw_session_scan_totals
WHERE total_scanned > 0
ORDER BY session_id;

-- 5C. Verify Trigger 5 (trg_egg_scans_after_update_override_audit) wrote 3 override audit trail entries
SELECT log_id, user_id, action_code, target_table, target_record_id, change_summary, logged_at
FROM audit_logs
WHERE action_code = 'MANUAL_CLASSIFICATION_OVERRIDE';

-- 5D. NEGATIVE GUARD TRIGGER TESTS (Uncomment one at a time during live defense to demonstrate SIGNAL SQLSTATE '45000'):

-- [Test Trigger 1 - Invalid Email Blocked]:
-- INSERT INTO users (employee_code, email, password_hash, full_name, role)
-- VALUES ('EMP-2026-999', 'invalid-email-no-domain', 'hash', 'Test Operator', 'OPERATOR');

-- [Test Trigger 6 - Hatch Count Overflow Blocked]:
-- UPDATE batches SET hatched_count = 9999 WHERE batch_id = 13;

-- [Test Trigger 7 - Deleting a Completed/Candled Batch Blocked]:
-- DELETE FROM batches WHERE batch_id = 1;

-- Checkpoint guard: all 25 sessions should be exactly 10 calendar days after setting.
SELECT DATEDIFF(cs.started_at, b.set_date) AS incubation_day, COUNT(*) AS sessions
FROM candling_sessions cs JOIN batches b ON b.batch_id = cs.batch_id
GROUP BY DATEDIFF(cs.started_at, b.set_date);

-- Expected: zero rows. Compare each reported total with an independent sum of batches.
SELECT v.farm_code, v.total_eggs_set, SUM(b.initial_egg_count) AS eggs_from_batches
FROM vw_breeder_farm_quality_benchmark v JOIN batches b ON b.farm_id = v.farm_id
GROUP BY v.farm_code, v.total_eggs_set
HAVING v.total_eggs_set <> SUM(b.initial_egg_count);

-- A reversible deletion changes the projected scan count from 2 to 1, then back to 2.
START TRANSACTION;
DELETE FROM egg_scans WHERE scan_id = 1;
SELECT total_scanned FROM vw_session_scan_totals WHERE session_id = 1;
ROLLBACK;
SELECT total_scanned FROM vw_session_scan_totals WHERE session_id = 1;

-- Optional negative checkpoint test. Expected SQLSTATE 45000.
-- INSERT INTO candling_sessions (session_code, batch_id, device_id, started_at)
-- VALUES ('CHECK-DAY-9', 1, 1, '2026-06-10 08:00:00');

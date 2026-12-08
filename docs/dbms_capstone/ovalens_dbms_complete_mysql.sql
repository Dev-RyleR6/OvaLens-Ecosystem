-- ============================================================================
-- OVALENS ECOSYSTEM — CAPSTONE PROJECT DATABASE IMPLEMENTATION (MYSQL EDITION)
-- Institution : Foundation University - Dumaguete City
-- Project     : OvaLens Automated Duck Egg Candling & Hatchery Management System
-- Dialect     : MariaDB 10.4.32 (XAMPP course edition)
-- Schema Std  : Strict Third Normal Form (3NF) — 15 Tables
--               * 7 Independent (Parent) Tables   : 6–12 records each (Rule: 5–50)
--               * 5 Dependent (Child) Tables      : 22–30 records each (Rule: 20–30)
--               * 3 Associative (M:N) Tables      : Exact 1:15, 2:10, 3:20, 4:18+
--               * 7 SQL Views                     : 3–5 joined tables + WHERE/GROUP BY/HAVING
--               * 8 Aggregate Stored Procedures   : SUM/COUNT/AVG/MIN/MAX + dynamic filters
--               * 7 BEFORE/AFTER Triggers         : Validation, schedules, routing, override audit, deletion guard
-- ============================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 1;
SET SQL_MODE = 'STRICT_TRANS_TABLES,ONLY_FULL_GROUP_BY,NO_ENGINE_SUBSTITUTION';

-- Install in an empty schema. A second import stops here and preserves existing data.
CREATE DATABASE ovalens_hatchery_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE ovalens_hatchery_db;

-- ============================================================================
-- SECTION 1: RELATIONAL SCHEMA DDL (15 NORMALIZED 3NF TABLES)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- PART 1A: INDEPENDENT / PARENT TABLES (7 Tables — 5 to 50 records each)
-- ----------------------------------------------------------------------------

-- 1. USERS (Hatchery Staff, Operators, QA Inspectors, Managers, Admins)
CREATE TABLE users (
    user_id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    employee_code   VARCHAR(20)  NOT NULL,
    email           VARCHAR(255) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    full_name       VARCHAR(128) NOT NULL,
    role            ENUM('ADMIN', 'MANAGER', 'OPERATOR', 'QA_INSPECTOR') NOT NULL DEFAULT 'OPERATOR',
    is_active       TINYINT(1)   NOT NULL DEFAULT 1,
    registered_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT uk_users_employee_code UNIQUE (employee_code),
    CONSTRAINT uk_users_email         UNIQUE (email),
    CONSTRAINT chk_users_is_active    CHECK (is_active IN (0, 1))
) ENGINE=InnoDB;

-- 2. DUCK_BREEDS (Biological & Economic Reference Parameters per Breed)
CREATE TABLE duck_breeds (
    breed_id                 INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    breed_code               VARCHAR(24)   NOT NULL,
    breed_name               VARCHAR(80)   NOT NULL,
    incubation_days          TINYINT UNSIGNED NOT NULL DEFAULT 28,
    baseline_fertility_pct   DECIMAL(5,2)  NOT NULL,
    post_day10_viability_pct DECIMAL(5,2)  NOT NULL,
    penoy_unit_price_php     DECIMAL(8,2)  NOT NULL DEFAULT 14.00,
    duckling_unit_price_php  DECIMAL(8,2)  NOT NULL DEFAULT 40.00,
    kwh_saved_per_culled_egg DECIMAL(6,4)  NOT NULL DEFAULT 0.2000,
    CONSTRAINT uk_duck_breeds_code       UNIQUE (breed_code),
    CONSTRAINT uk_duck_breeds_name       UNIQUE (breed_name),
    CONSTRAINT chk_breed_inc_days        CHECK (incubation_days BETWEEN 21 AND 40),
    CONSTRAINT chk_breed_fertility_pct   CHECK (baseline_fertility_pct BETWEEN 0.00 AND 100.00),
    CONSTRAINT chk_breed_viability_pct   CHECK (post_day10_viability_pct BETWEEN 0.00 AND 100.00),
    CONSTRAINT chk_breed_penoy_price     CHECK (penoy_unit_price_php > 0.00),
    CONSTRAINT chk_breed_duckling_price  CHECK (duckling_unit_price_php > 0.00),
    CONSTRAINT chk_breed_kwh_saved       CHECK (kwh_saved_per_culled_egg >= 0.0000)
) ENGINE=InnoDB;

-- 3. BREEDER_FARMS (Accredited Source Flocks in Negros Oriental)
CREATE TABLE breeder_farms (
    farm_id         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    farm_code       VARCHAR(24)  NOT NULL,
    farm_name       VARCHAR(128) NOT NULL,
    municipality    VARCHAR(80)  NOT NULL,
    contact_person  VARCHAR(100) NOT NULL,
    contact_phone   VARCHAR(25)  NOT NULL,
    flock_size      INT UNSIGNED NOT NULL,
    is_accredited   TINYINT(1)   NOT NULL DEFAULT 1,
    CONSTRAINT uk_breeder_farms_code  UNIQUE (farm_code),
    CONSTRAINT uk_breeder_farms_name  UNIQUE (farm_name),
    CONSTRAINT chk_farm_flock_size    CHECK (flock_size > 0),
    CONSTRAINT chk_farm_accredited    CHECK (is_accredited IN (0, 1))
) ENGINE=InnoDB;

-- 4. INCUBATORS (Setter & Hatcher Thermal Units)
CREATE TABLE incubators (
    incubator_id        INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    incubator_code      VARCHAR(24)  NOT NULL,
    incubator_name      VARCHAR(100) NOT NULL,
    unit_type           ENUM('SETTER', 'HATCHER', 'COMBO') NOT NULL DEFAULT 'SETTER',
    egg_capacity        INT UNSIGNED NOT NULL,
    rated_power_watts   INT UNSIGNED NOT NULL,
    target_temp_c       DECIMAL(4,2) NOT NULL DEFAULT 37.50,
    target_humidity_pct DECIMAL(5,2) NOT NULL DEFAULT 60.00,
    operational_status  ENUM('ACTIVE', 'MAINTENANCE', 'STANDBY') NOT NULL DEFAULT 'ACTIVE',
    CONSTRAINT uk_incubators_code     UNIQUE (incubator_code),
    CONSTRAINT chk_inc_capacity       CHECK (egg_capacity BETWEEN 100 AND 20000),
    CONSTRAINT chk_inc_power          CHECK (rated_power_watts > 0),
    CONSTRAINT chk_inc_temp           CHECK (target_temp_c BETWEEN 35.00 AND 39.50),
    CONSTRAINT chk_inc_humidity       CHECK (target_humidity_pct BETWEEN 40.00 AND 90.00)
) ENGINE=InnoDB;

-- 5. EDGE_DEVICES (Optical Candling & Conveyor Sorting Stations)
CREATE TABLE edge_devices (
    device_id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    device_code          VARCHAR(32)  NOT NULL,
    device_name          VARCHAR(128) NOT NULL,
    ip_address           VARCHAR(45)  NULL,
    hardware_platform    VARCHAR(64)  NOT NULL DEFAULT 'Raspberry Pi 5 (8GB)',
    onnx_model_version   VARCHAR(64)  NOT NULL DEFAULT 'yolov8n-fp16-v3.0',
    status               ENUM('ONLINE', 'OFFLINE', 'SCANNING', 'ERROR') NOT NULL DEFAULT 'OFFLINE',
    conveyor_speed_cm_s  DECIMAL(5,2) NOT NULL DEFAULT 10.00,
    conveyor_dist_cm     DECIMAL(5,2) NOT NULL DEFAULT 25.00,
    servo_pulse_ms       INT UNSIGNED NOT NULL DEFAULT 250,
    sort_confidence      DECIMAL(5,4) NOT NULL DEFAULT 0.7000 CHECK (sort_confidence BETWEEN 0.7000 AND 1.0000),
    last_heartbeat       DATETIME     NULL,
    CONSTRAINT uk_edge_devices_code   UNIQUE (device_code),
    CONSTRAINT uk_edge_devices_ip     UNIQUE (ip_address),
    CONSTRAINT chk_dev_conv_speed     CHECK (conveyor_speed_cm_s > 0.00),
    CONSTRAINT chk_dev_conv_dist      CHECK (conveyor_dist_cm > 0.00),
    CONSTRAINT chk_dev_servo_pulse    CHECK (servo_pulse_ms BETWEEN 50 AND 2000)
) ENGINE=InnoDB;

-- 6. CANDLING_ANOMALY_TYPES (Optical & Morphological Detection Markers Catalog)
CREATE TABLE candling_anomaly_types (
    anomaly_type_id      INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    anomaly_code         VARCHAR(32)  NOT NULL,
    anomaly_name         VARCHAR(100) NOT NULL,
    biological_category  ENUM('VIABLE_MARKER', 'INFERTILE_MARKER', 'EMBRYO_MORTALITY', 'SHELL_DEFECT', 'OPTICAL_AMBIGUITY') NOT NULL,
    severity             ENUM('NONE', 'LOW', 'MEDIUM', 'HIGH') NOT NULL,
    recommended_routing  ENUM('ACCEPT', 'REJECT', 'MANUAL_REVIEW') NOT NULL,
    description          VARCHAR(255) NOT NULL,
    CONSTRAINT uk_anomaly_types_code UNIQUE (anomaly_code),
    CONSTRAINT uk_anomaly_types_name UNIQUE (anomaly_name)
) ENGINE=InnoDB;

-- 7. BUYERS (Commercial Penoy Wholesalers & Duckling Poultry Buyers)
CREATE TABLE buyers (
    buyer_id        INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    buyer_code      VARCHAR(24)  NOT NULL,
    business_name   VARCHAR(128) NOT NULL,
    buyer_type      ENUM('PENOY_WHOLESALER', 'POULTRY_RAISER', 'BALUT_PROCESSOR', 'RESEARCH_PARTNER') NOT NULL,
    municipality    VARCHAR(80)  NOT NULL,
    contact_person  VARCHAR(100) NOT NULL,
    contact_phone   VARCHAR(25)  NOT NULL,
    CONSTRAINT uk_buyers_code UNIQUE (buyer_code),
    CONSTRAINT uk_buyers_name UNIQUE (business_name)
) ENGINE=InnoDB;


-- ----------------------------------------------------------------------------
-- PART 1B: DEPENDENT / CHILD TABLES (5 Tables — 20 to 30 records each)
-- ----------------------------------------------------------------------------

-- 8. BATCHES (28-Day Duck Egg Incubation Batches — 24 records)
CREATE TABLE batches (
    batch_id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    batch_code         VARCHAR(32)  NOT NULL,
    breed_id           INT UNSIGNED NOT NULL,
    farm_id            INT UNSIGNED NOT NULL,
    incubator_id       INT UNSIGNED NOT NULL,
    created_by         INT UNSIGNED NULL,
    initial_egg_count  INT UNSIGNED NOT NULL,
    set_date           DATETIME     NOT NULL,
    target_hatch_date  DATETIME     NOT NULL,
    current_stage      ENUM('SETTING', 'DAY_10', 'HATCHED', 'COMPLETED') NOT NULL DEFAULT 'SETTING',
    status             ENUM('INCUBATING', 'CANDLING_DUE', 'COMPLETED', 'ARCHIVED') NOT NULL DEFAULT 'INCUBATING',
    hatched_count      INT UNSIGNED NOT NULL DEFAULT 0,
    unhatched_count    INT UNSIGNED NOT NULL DEFAULT 0,
    notes              VARCHAR(255) NULL,
    created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_batches_code         UNIQUE (batch_code),
    CONSTRAINT fk_batches_breed        FOREIGN KEY (breed_id)     REFERENCES duck_breeds(breed_id)     ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_batches_farm         FOREIGN KEY (farm_id)      REFERENCES breeder_farms(farm_id)    ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_batches_incubator    FOREIGN KEY (incubator_id) REFERENCES incubators(incubator_id)  ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_batches_creator      FOREIGN KEY (created_by)   REFERENCES users(user_id)            ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_batches_egg_count   CHECK (initial_egg_count > 0),
    CONSTRAINT chk_batches_dates       CHECK (target_hatch_date >= set_date),
    CONSTRAINT chk_batches_hatch_sum   CHECK (hatched_count + unhatched_count <= initial_egg_count),
    INDEX idx_batches_status_stage (status, current_stage),
    INDEX idx_batches_set_date (set_date)
) ENGINE=InnoDB;

-- 9. CANDLING_SESSIONS (Day-10 Optical Candling Runs — 25 records)
CREATE TABLE candling_sessions (
    session_id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    session_code         VARCHAR(32)  NOT NULL,
    batch_id             INT UNSIGNED NOT NULL,
    device_id            INT UNSIGNED NOT NULL,
    candling_stage       ENUM('DAY_10') NOT NULL DEFAULT 'DAY_10',
    started_at           DATETIME     NOT NULL,
    ended_at             DATETIME     NULL,
    CONSTRAINT uk_candling_sessions_code UNIQUE (session_code),
    CONSTRAINT fk_sessions_batch         FOREIGN KEY (batch_id)  REFERENCES batches(batch_id)         ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_sessions_device        FOREIGN KEY (device_id) REFERENCES edge_devices(device_id)   ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_sessions_times        CHECK (ended_at IS NULL OR ended_at >= started_at),
    INDEX idx_sessions_batch (batch_id),
    INDEX idx_sessions_started_at (started_at)
) ENGINE=InnoDB;

-- 10. EGG_SCANS (Individual Egg Candling Inspections — 30 records; pure 3NF via session_id)
CREATE TABLE egg_scans (
    scan_id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    scan_uuid        CHAR(36)     NOT NULL,
    session_id       INT UNSIGNED NOT NULL,
    sequence_number  INT UNSIGNED NOT NULL,
    cradle_index     INT UNSIGNED NOT NULL,
    final_class      ENUM('FERTILE', 'INFERTILE') NOT NULL,
    confidence       DECIMAL(5,4) NOT NULL,
    inference_ms     INT UNSIGNED NOT NULL,
    routing_action   ENUM('ACCEPT', 'REJECT', 'MANUAL_REVIEW') NOT NULL,
    aspect_ratio     DECIMAL(4,2) NULL,
    vascular_index   DECIMAL(5,3) NULL,
    image_url        VARCHAR(255) NULL,
    is_overridden    TINYINT(1)   NOT NULL DEFAULT 0,
    overridden_by    INT UNSIGNED NULL,
    override_reason  VARCHAR(255) NULL,
    overridden_at    DATETIME     NULL,
    scanned_at       DATETIME     NOT NULL,
    CONSTRAINT uk_egg_scans_uuid        UNIQUE (scan_uuid),
    CONSTRAINT uk_egg_scans_sess_seq    UNIQUE (session_id, sequence_number),
    CONSTRAINT fk_scans_session         FOREIGN KEY (session_id)    REFERENCES candling_sessions(session_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_scans_overridden_by   FOREIGN KEY (overridden_by) REFERENCES users(user_id)                ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_scans_seq            CHECK (sequence_number >= 1),
    CONSTRAINT chk_scans_cradle         CHECK (cradle_index >= 1),
    CONSTRAINT chk_scans_confidence     CHECK (confidence BETWEEN 0.0000 AND 1.0000),
    CONSTRAINT chk_scans_aspect         CHECK (aspect_ratio IS NULL OR aspect_ratio BETWEEN 0.40 AND 1.50),
    CONSTRAINT chk_scans_vascular       CHECK (vascular_index IS NULL OR vascular_index BETWEEN 0.000 AND 1.000),
    CONSTRAINT chk_scans_overridden     CHECK (is_overridden IN (0, 1)),
    INDEX idx_scans_class_conf (final_class, confidence),
    INDEX idx_scans_routing (routing_action),
    INDEX idx_scans_scanned_at (scanned_at)
) ENGINE=InnoDB;

-- 11. HARVEST_ORDERS (Commercial Day-10 Penoy & Day-28 Duckling Orders — 22 records)
CREATE TABLE harvest_orders (
    order_id        INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    order_number    VARCHAR(32)  NOT NULL,
    buyer_id        INT UNSIGNED NOT NULL,
    approved_by     INT UNSIGNED NULL,
    order_date      DATETIME     NOT NULL,
    order_status    ENUM('PENDING', 'APPROVED', 'RELEASED', 'CANCELLED') NOT NULL DEFAULT 'PENDING',
    payment_status  ENUM('UNPAID', 'PARTIAL', 'PAID') NOT NULL DEFAULT 'UNPAID',
    remarks         VARCHAR(255) NULL,
    CONSTRAINT uk_harvest_orders_num  UNIQUE (order_number),
    CONSTRAINT fk_orders_buyer        FOREIGN KEY (buyer_id)    REFERENCES buyers(buyer_id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_orders_approver     FOREIGN KEY (approved_by) REFERENCES users(user_id)   ON DELETE SET NULL ON UPDATE CASCADE,
    INDEX idx_orders_date_status (order_date, order_status)
) ENGINE=InnoDB;

-- 12. AUDIT_LOGS (Security & Classification Override Trail — 25 records)
CREATE TABLE audit_logs (
    log_id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id           INT UNSIGNED NULL,
    action_code       VARCHAR(64)  NOT NULL,
    target_table      VARCHAR(64)  NOT NULL,
    target_record_id  VARCHAR(64)  NOT NULL,
    change_summary    VARCHAR(255) NOT NULL,
    ip_address        VARCHAR(45)  NULL,
    logged_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_logs_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE SET NULL ON UPDATE CASCADE,
    INDEX idx_audit_action_date (action_code, logged_at)
) ENGINE=InnoDB;


-- ----------------------------------------------------------------------------
-- PART 1C: ASSOCIATIVE / JUNCTION TABLES (3 M:N Tables — 1:15, 2:10, 3:20, 4:18+)
-- ----------------------------------------------------------------------------

-- 13. SESSION_OPERATOR_ASSIGNMENTS (M:N between CANDLING_SESSIONS and USERS)
CREATE TABLE session_operator_assignments (
    session_id       INT UNSIGNED      NOT NULL,
    user_id          INT UNSIGNED      NOT NULL,
    shift_role       ENUM('LEAD_OPERATOR', 'EGG_LOADER', 'QA_VERIFIER') NOT NULL DEFAULT 'LEAD_OPERATOR',
    minutes_on_duty  SMALLINT UNSIGNED NOT NULL DEFAULT 45,
    assigned_at      DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (session_id, user_id),
    CONSTRAINT fk_soa_session FOREIGN KEY (session_id) REFERENCES candling_sessions(session_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_soa_user    FOREIGN KEY (user_id)    REFERENCES users(user_id)                ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_soa_mins   CHECK (minutes_on_duty > 0),
    INDEX idx_soa_user (user_id)
) ENGINE=InnoDB;

-- 14. SCAN_ANOMALY_DETECTIONS (M:N between EGG_SCANS and CANDLING_ANOMALY_TYPES)
CREATE TABLE scan_anomaly_detections (
    scan_id               INT UNSIGNED NOT NULL,
    anomaly_type_id       INT UNSIGNED NOT NULL,
    detection_confidence  DECIMAL(5,4) NOT NULL,
    bbox_x                DECIMAL(5,4) NOT NULL,
    bbox_y                DECIMAL(5,4) NOT NULL,
    bbox_w                DECIMAL(5,4) NOT NULL,
    bbox_h                DECIMAL(5,4) NOT NULL,
    PRIMARY KEY (scan_id, anomaly_type_id),
    CONSTRAINT fk_sad_scan    FOREIGN KEY (scan_id)         REFERENCES egg_scans(scan_id)                       ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_sad_anomaly FOREIGN KEY (anomaly_type_id) REFERENCES candling_anomaly_types(anomaly_type_id)  ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_sad_conf   CHECK (detection_confidence BETWEEN 0.0000 AND 1.0000),
    CONSTRAINT chk_sad_bbox_x CHECK (bbox_x BETWEEN 0.0000 AND 1.0000),
    CONSTRAINT chk_sad_bbox_y CHECK (bbox_y BETWEEN 0.0000 AND 1.0000),
    CONSTRAINT chk_sad_bbox_w CHECK (bbox_w BETWEEN 0.0001 AND 1.0000),
    CONSTRAINT chk_sad_bbox_h CHECK (bbox_h BETWEEN 0.0001 AND 1.0000),
    INDEX idx_sad_anomaly (anomaly_type_id)
) ENGINE=InnoDB;

-- 15. BATCH_ORDER_ALLOCATIONS (M:N between HARVEST_ORDERS and BATCHES)
CREATE TABLE batch_order_allocations (
    order_id        INT UNSIGNED NOT NULL,
    batch_id        INT UNSIGNED NOT NULL,
    product_type    ENUM('PENOY_SALVAGE', 'HATCHED_DUCKLING') NOT NULL,
    quantity        INT UNSIGNED NOT NULL,
    unit_price_php  DECIMAL(8,2) NOT NULL,
    PRIMARY KEY (order_id, batch_id, product_type),
    CONSTRAINT fk_boa_order FOREIGN KEY (order_id) REFERENCES harvest_orders(order_id) ON DELETE CASCADE  ON UPDATE CASCADE,
    CONSTRAINT fk_boa_batch FOREIGN KEY (batch_id) REFERENCES batches(batch_id)        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_boa_qty  CHECK (quantity > 0),
    CONSTRAINT chk_boa_prc  CHECK (unit_price_php > 0.00),
    INDEX idx_boa_batch (batch_id)
) ENGINE=InnoDB;


-- ============================================================================
-- SECTION 2: TRIGGERS (7 BEFORE/AFTER TRIGGERS FOR INTEGRITY, ROUTING & AUDIT)
-- Installed before seeding so all example records pass through the same guards.
-- ============================================================================

DELIMITER $$

-- Trigger 1 (BEFORE INSERT on users): Normalize email/name & enforce format/uniqueness
CREATE TRIGGER trg_users_before_insert_validate
BEFORE INSERT ON users
FOR EACH ROW
BEGIN
    DECLARE v_dup_count INT DEFAULT 0;

    SET NEW.email = LOWER(TRIM(NEW.email));
    SET NEW.full_name = TRIM(NEW.full_name);
    SET NEW.employee_code = UPPER(TRIM(NEW.employee_code));

    IF CHAR_LENGTH(NEW.full_name) < 3 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Validation Error: User full_name must contain at least 3 characters.';
    END IF;

    IF NEW.email NOT LIKE '%_@_%._%' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Validation Error: Invalid email format supplied for hatchery user.';
    END IF;

    SELECT COUNT(*) INTO v_dup_count
    FROM users
    WHERE email = NEW.email OR employee_code = NEW.employee_code;

    IF v_dup_count > 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Duplicate Error: Email or employee_code is already registered.';
    END IF;
END$$

-- Trigger 2 (BEFORE INSERT on batches): Validate egg count & auto-schedule target_hatch_date
CREATE TRIGGER trg_batches_before_insert_schedule
BEFORE INSERT ON batches
FOR EACH ROW
BEGIN
    DECLARE v_inc_days TINYINT UNSIGNED DEFAULT 28;

    IF NEW.initial_egg_count <= 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Validation Error: initial_egg_count must be greater than zero.';
    END IF;

    SELECT incubation_days INTO v_inc_days
    FROM duck_breeds
    WHERE breed_id = NEW.breed_id;

    IF NEW.target_hatch_date IS NULL OR NEW.target_hatch_date <= NEW.set_date THEN
        SET NEW.target_hatch_date = DATE_ADD(NEW.set_date, INTERVAL v_inc_days DAY);
    END IF;
END$$

-- Trigger 3 (BEFORE INSERT on egg_scans): Enforce low-confidence MANUAL_REVIEW safety gate
CREATE TRIGGER trg_egg_scans_before_insert_routing_guard
BEFORE INSERT ON egg_scans
FOR EACH ROW
BEGIN
    DECLARE v_threshold DECIMAL(5,4) DEFAULT 0.7000;
    SELECT ed.sort_confidence INTO v_threshold
    FROM candling_sessions cs JOIN edge_devices ed ON ed.device_id = cs.device_id
    WHERE cs.session_id = NEW.session_id;

    IF NEW.confidence < 0.0000 OR NEW.confidence > 1.0000 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Validation Error: Scan confidence must be between 0.0000 and 1.0000.';
    END IF;

    -- Keep an explicit review decision and apply the saved station threshold.
    IF NEW.confidence < v_threshold THEN
        SET NEW.routing_action = 'MANUAL_REVIEW';
    ELSEIF NEW.routing_action <> 'MANUAL_REVIEW' THEN
        SET NEW.routing_action = IF(NEW.final_class = 'FERTILE', 'ACCEPT', 'REJECT');
    END IF;
END$$

-- Trigger 4: Accept Day-10 sessions for the three Itik Pinas model breeds.
CREATE TRIGGER trg_sessions_before_insert_checkpoint
BEFORE INSERT ON candling_sessions
FOR EACH ROW
BEGIN
    DECLARE v_set_date DATETIME;
    DECLARE v_breed VARCHAR(24);
    SELECT b.set_date, db.breed_code INTO v_set_date, v_breed
    FROM batches b JOIN duck_breeds db ON db.breed_id = b.breed_id
    WHERE b.batch_id = NEW.batch_id;

    IF v_breed NOT IN ('ITIM', 'KHAKI', 'KAYUMANGGI') OR DATEDIFF(NEW.started_at, v_set_date) <> 10 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Candling requires an Itik Pinas batch at the Day-10 checkpoint.';
    END IF;
END$$

-- Trigger 5: Record changes to class or routing.
CREATE TRIGGER trg_egg_scans_after_update_override_audit
AFTER UPDATE ON egg_scans
FOR EACH ROW
BEGIN
    IF OLD.final_class <> NEW.final_class OR OLD.routing_action <> NEW.routing_action THEN
        INSERT INTO audit_logs (
            user_id, action_code, target_table, target_record_id, change_summary, ip_address, logged_at
        ) VALUES (
            NEW.overridden_by,
            'MANUAL_CLASSIFICATION_OVERRIDE',
            'egg_scans',
            CAST(NEW.scan_id AS CHAR),
            CONCAT('Scan ', NEW.scan_uuid, ': ', OLD.final_class, ' (', OLD.routing_action, ') -> ',
                   NEW.final_class, ' (', NEW.routing_action, ') | Reason: ',
                   COALESCE(NEW.override_reason, 'Operator QA visual override')),
            NULL,
            COALESCE(NEW.overridden_at, CURRENT_TIMESTAMP)
        );
    END IF;
END$$

-- Trigger 6 (BEFORE UPDATE on batches): Prevent biological count overflow & stage regression
CREATE TRIGGER trg_batches_before_update_integrity
BEFORE UPDATE ON batches
FOR EACH ROW
BEGIN
    IF (NEW.hatched_count + NEW.unhatched_count) > NEW.initial_egg_count THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Integrity Error: hatched_count + unhatched_count cannot exceed initial_egg_count.';
    END IF;

    IF OLD.status = 'COMPLETED' AND NEW.current_stage IN ('SETTING', 'DAY_10') THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'State Transition Error: Cannot revert a COMPLETED batch to an earlier incubation stage.';
    END IF;

    IF NEW.current_stage IN ('HATCHED', 'COMPLETED') AND NEW.hatched_count > 0 AND NEW.status <> 'ARCHIVED' THEN
        SET NEW.status = 'COMPLETED';
    END IF;
END$$

-- Trigger 7 (BEFORE DELETE on batches): Block deletion of completed/candled/allocated batches
CREATE TRIGGER trg_batches_before_delete_guard
BEFORE DELETE ON batches
FOR EACH ROW
BEGIN
    DECLARE v_session_cnt INT DEFAULT 0;
    DECLARE v_alloc_cnt   INT DEFAULT 0;

    IF OLD.status IN ('COMPLETED', 'ARCHIVED') THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Delete Blocked: Completed or archived hatchery batches cannot be deleted.';
    END IF;

    SELECT COUNT(*) INTO v_session_cnt FROM candling_sessions WHERE batch_id = OLD.batch_id;
    IF v_session_cnt > 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Delete Blocked: Batch already has recorded Day-10 candling sessions.';
    END IF;

    SELECT COUNT(*) INTO v_alloc_cnt FROM batch_order_allocations WHERE batch_id = OLD.batch_id;
    IF v_alloc_cnt > 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'Delete Blocked: Batch is linked to commercial harvest order allocations.';
    END IF;
END$$

DELIMITER ;


-- ============================================================================
-- SECTION 3: COMPLIANT SEED DATA (EXACT RUBRIC ROW COUNTS & M:N RATIOS)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 3A. INDEPENDENT TABLES SEED DATA (5–50 records each)
-- ----------------------------------------------------------------------------

-- 1. USERS: 12 records
INSERT INTO users (employee_code, email, password_hash, full_name, role, is_active, registered_at) VALUES
('EMP-2026-001', 'pedro.penduko@ovalens.fu.edu.ph',  '$2b$12$OvalensHash01PedroPendukoOp',   'Pedro Penduko',         'OPERATOR',     1, '2026-05-02 08:00:00'),
('EMP-2026-002', 'ana.villanueva@ovalens.fu.edu.ph', '$2b$12$OvalensHash02AnaVillanuevaOp',  'Ana Villanueva',        'OPERATOR',     1, '2026-05-04 08:30:00'),
('EMP-2026-003', 'marco.reyes@ovalens.fu.edu.ph',    '$2b$12$OvalensHash03MarcoReyesOp',     'Marco Reyes',           'OPERATOR',     1, '2026-05-06 09:00:00'),
('EMP-2026-004', 'clarissa.lim@ovalens.fu.edu.ph',   '$2b$12$OvalensHash04ClarissaLimQA',    'Clarissa Lim',          'QA_INSPECTOR', 1, '2026-05-10 08:15:00'),
('EMP-2026-005', 'ryle.gabotero@foundationu.com',    '$2b$12$OvalensHash05RyleGaboteroAdm',  'Ryle Gabotero',         'ADMIN',        1, '2026-05-01 07:30:00'),
('EMP-2026-006', 'maria.santos@ovalens.fu.edu.ph',   '$2b$12$OvalensHash06MariaSantosMgr',   'Engr. Maria Santos',    'MANAGER',      1, '2026-05-01 08:00:00'),
('EMP-2026-007', 'juan.delacruz@ovalens.fu.edu.ph',  '$2b$12$OvalensHash07JuanDelaCruzAdm',  'Dr. Juan Dela Cruz',    'ADMIN',        1, '2026-05-01 08:05:00'),
('EMP-2026-008', 'jerome.bautista@ovalens.fu.edu.ph','$2b$12$OvalensHash08JeromeBautistaOp', 'Jerome Bautista',       'OPERATOR',     1, '2026-06-01 08:00:00'),
('EMP-2026-009', 'leah.mendoza@ovalens.fu.edu.ph',   '$2b$12$OvalensHash09LeahMendozaQA',    'Leah Mendoza',          'QA_INSPECTOR', 1, '2026-06-12 08:00:00'),
('EMP-2026-010', 'paolo.garcia@ovalens.fu.edu.ph',   '$2b$12$OvalensHash10PaoloGarciaMgr',   'Paolo Garcia',          'MANAGER',      1, '2026-06-20 09:00:00'),
('EMP-2026-011', 'noel.castro@ovalens.fu.edu.ph',    '$2b$12$OvalensHash11NoelCastroOp',     'Noel Castro',           'OPERATOR',     1, '2026-07-05 08:00:00'),
('EMP-2026-012', 'diana.flores@ovalens.fu.edu.ph',   '$2b$12$OvalensHash12DianaFloresOp',    'Diana Flores',          'OPERATOR',     0, '2026-05-15 08:00:00');

-- 2. DUCK_BREEDS: 7 records
INSERT INTO duck_breeds (breed_code, breed_name, incubation_days, baseline_fertility_pct, post_day10_viability_pct, penoy_unit_price_php, duckling_unit_price_php, kwh_saved_per_culled_egg) VALUES
('KAYUMANGGI',     'IP-Kayumanggi',  28, 88.50, 89.00, 14.00, 42.00, 0.2000),
('ITIM',           'IP-Itim',     28, 82.00, 84.00, 14.00, 38.00, 0.2000),
('KHAKI', 'IP-Khaki',      28, 86.00, 86.50, 14.00, 45.00, 0.2100),
('PEKIN',          'American White Pekin',           28, 84.50, 87.00, 16.00, 55.00, 0.2200),
('MUSCOVY',        'Muscovy (Bibe) Meat Duck',       35, 80.00, 85.00, 16.00, 60.00, 0.2600),
('TSAIYA',         'Brown Tsaiya Layer Duck',        28, 87.00, 88.00, 14.50, 44.00, 0.2000),
('INDIAN_RUNNER',  'Indian Runner Forager Duck',     28, 85.00, 86.00, 14.00, 43.00, 0.1950);

-- 3. BREEDER_FARMS: 8 records
INSERT INTO breeder_farms (farm_code, farm_name, municipality, contact_person, contact_phone, flock_size, is_accredited) VALUES
('FARM-BYW-01', 'Bayawan Riverbank Duck Breeder Farm',    'Bayawan City',   'Ernesto Macias',     '0917-410-2201', 3200, 1),
('FARM-VLC-02', 'Valencia Highland Waterfowl Coop',       'Valencia',       'Lorna Teves',        '0917-410-2202', 2100, 1),
('FARM-SBL-03', 'Sibulan Coastal Itikan Agriventures',    'Sibulan',        'Ramon Arnaiz',       '0917-410-2203', 2800, 1),
('FARM-TNJ-04', 'Tanjay Delta Mallard Breeders',          'Tanjay City',    'Evelyn Villegas',    '0917-410-2204', 3500, 1),
('FARM-BAS-05', 'Bais Lagoon Agro-Poultry Farm',          'Bais City',      'Hector Montenegro',  '0917-410-2205', 2600, 1),
('FARM-STN-06', 'Siaton Southern Flock Station',          'Siaton',         'Celia Ragay',        '0917-410-2206', 1900, 1),
('FARM-DAU-07', 'Dauin Organic Duck Homestead',           'Dauin',          'Nestor Alcala',      '0917-410-2207', 1500, 1),
('FARM-DGT-08', 'Dumaguete Banica Trial Breeder Lot',     'Dumaguete City', 'Grace Perdices',     '0917-410-2208', 1100, 0);

-- 4. INCUBATORS: 10 records
INSERT INTO incubators (incubator_code, incubator_name, unit_type, egg_capacity, rated_power_watts, target_temp_c, target_humidity_pct, operational_status) VALUES
('INC-SET-A1', 'Setter Cabinet Alpha-1',   'SETTER',  1000, 450, 37.50, 58.00, 'ACTIVE'),
('INC-SET-A2', 'Setter Cabinet Alpha-2',   'SETTER',  1000, 450, 37.50, 58.00, 'ACTIVE'),
('INC-SET-B1', 'Setter Cabinet Beta-1',    'SETTER',  1200, 500, 37.50, 59.00, 'ACTIVE'),
('INC-SET-B2', 'Setter Cabinet Beta-2',    'SETTER',  1200, 500, 37.50, 59.00, 'ACTIVE'),
('INC-SET-C1', 'Setter Cabinet Gamma-1',   'SETTER',  1500, 580, 37.45, 60.00, 'ACTIVE'),
('INC-SET-C2', 'Setter Cabinet Gamma-2',   'SETTER',  1500, 580, 37.45, 60.00, 'MAINTENANCE'),
('INC-HAT-D1', 'Hatcher Unit Delta-1',     'HATCHER',  800, 420, 37.10, 75.00, 'ACTIVE'),
('INC-HAT-D2', 'Hatcher Unit Delta-2',     'HATCHER',  800, 420, 37.10, 75.00, 'ACTIVE'),
('INC-CMB-E1', 'Research Combo Unit E1',   'COMBO',    600, 380, 37.40, 62.00, 'ACTIVE'),
('INC-CMB-E2', 'Backup Combo Unit E2',     'COMBO',    600, 380, 37.40, 62.00, 'STANDBY');

-- 5. EDGE_DEVICES: 6 records
INSERT INTO edge_devices (device_code, device_name, ip_address, hardware_platform, onnx_model_version, status, conveyor_speed_cm_s, conveyor_dist_cm, servo_pulse_ms, last_heartbeat) VALUES
('STATION-01-RP5', 'Primary RPi 5 Optical Sorter Line 1',   '192.168.1.120', 'Raspberry Pi 5 (8GB)',      'yolov8n-fp16-v3.0', 'ONLINE',   12.50, 25.00, 250, '2026-08-23 16:40:00'),
('STATION-02-RP5', 'Secondary RPi 5 Optical Sorter Line 2', '192.168.1.121', 'Raspberry Pi 5 (8GB)',      'yolov8n-fp16-v3.0', 'ONLINE',   12.00, 25.00, 250, '2026-08-23 16:39:45'),
('STATION-03-WIN', 'QA Lab Workstation Candling Rig',       '192.168.1.125', 'Windows 11 x86_64 Mini-PC', 'yolov8n-fp16-v3.0', 'ONLINE',   10.00, 22.00, 260, '2026-08-23 16:38:10'),
('STATION-04-JET', 'High-Throughput Jetson Sorter Line 3',  '192.168.1.130', 'NVIDIA Jetson Orin Nano',   'yolov8s-fp16-v3.1', 'SCANNING', 14.00, 28.00, 220, '2026-08-23 16:40:05'),
('STATION-05-RP5', 'Mobile Breeder Farm Audit Rig',         '192.168.1.135', 'Raspberry Pi 5 (4GB)',      'yolov8n-fp16-v2.4', 'OFFLINE',  10.00, 20.00, 250, '2026-08-21 11:15:00'),
('STATION-06-PRO', 'Capstone Prototype Calibration Bench',  '192.168.1.140', 'ESP32 Three-Board + PC',    'yolov8n-fp16-v3.0', 'ERROR',     9.50, 24.00, 280, '2026-08-20 14:20:00');

-- 6. CANDLING_ANOMALY_TYPES: 8 records
INSERT INTO candling_anomaly_types (anomaly_code, anomaly_name, biological_category, severity, recommended_routing, description) VALUES
('VASCULAR_WEB',       'Active Spider-Vein Vascular Network', 'VIABLE_MARKER',     'NONE',   'ACCEPT',        'Healthy Day-10 branching blood vessels radiating from viable duck embryo.'),
('CLEAR_INFERTILE',    'Clear Unfertilized Yolk (Penoy)',     'INFERTILE_MARKER',  'LOW',    'REJECT',        'Transparent lumen lacking embryonic vascularization; route to Day-10 Penoy salvage.'),
('AIRCELL_BOUNDARY',   'Defined Blunt-End Air Cell Contour',  'VIABLE_MARKER',     'NONE',   'ACCEPT',        'Normal air pocket boundary detected at the blunt pole during candling.'),
('LOW_TRANSLUCENCY',   'Dense Pigmented Shell Attenuation',   'OPTICAL_AMBIGUITY', 'MEDIUM', 'MANUAL_REVIEW', 'Thick or mottled duck eggshell reduces optical contrast across lumen.'),
('BLOOD_RING',         'Early Embryonic Mortality Blood Ring','EMBRYO_MORTALITY',  'HIGH',   'REJECT',        'Coagulated peripheral blood ring indicating early embryo death prior to Day 10.'),
('HAIRLINE_CRACK',     'Micro Eggshell Hairline Fracture',    'SHELL_DEFECT',      'HIGH',   'REJECT',        'Structural shell crack risking bacterial contamination inside setter cabinet.'),
('MISALIGNED_AIRCELL', 'Displaced or Saddle Air Pocket',      'OPTICAL_AMBIGUITY', 'MEDIUM', 'MANUAL_REVIEW', 'Air pocket shifted laterally from blunt pole; requires QA visual verification.'),
('OFFCENTER_EMBRYO',   'Peripheral Off-Axis Germinal Disc',   'OPTICAL_AMBIGUITY', 'LOW',    'MANUAL_REVIEW', 'Embryo shadow positioned near shell wall causing borderline AI confidence.');

-- 7. BUYERS: 10 records
INSERT INTO buyers (buyer_code, business_name, buyer_type, municipality, contact_person, contact_phone) VALUES
('BUY-DGT-01', 'Boulevard Penoy & Balut Wholesale',     'PENOY_WHOLESALER', 'Dumaguete City', 'Arturo Cuevas',    '0918-550-1001'),
('BUY-DGT-02', 'Negros Oriental Streetfood Supply',     'PENOY_WHOLESALER', 'Dumaguete City', 'Marites Solis',    '0918-550-1002'),
('BUY-BYW-03', 'Bayawan Layer Replacement Growers',     'POULTRY_RAISER',   'Bayawan City',   'Danilo Tolentino', '0918-550-1003'),
('BUY-TNJ-04', 'Tanjay Golden Balut Processors',        'BALUT_PROCESSOR',  'Tanjay City',    'Rosario Mira',     '0918-550-1004'),
('BUY-SBL-05', 'Sibulan Backyard Duckling Dispersal',   'POULTRY_RAISER',   'Sibulan',        'Vicente Calumpang','0918-550-1005'),
('BUY-BAS-06', 'Bais Market Boiled Penoy Distributors', 'PENOY_WHOLESALER', 'Bais City',      'Yolanda Real',     '0918-550-1006'),
('BUY-VLC-07', 'Valencia Upland Duck Egg Farms',        'POULTRY_RAISER',   'Valencia',       'Samuel Flores',    '0918-550-1007'),
('BUY-STN-08', 'Siaton Coastal Poultry Traders',        'POULTRY_RAISER',   'Siaton',         'Imelda Torres',    '0918-550-1008'),
('BUY-DAU-09', 'Dauin Night Market Delicacies',         'PENOY_WHOLESALER', 'Dauin',          'Rowena Beltran',   '0918-550-1009'),
('BUY-DGT-10', 'FU College of Agriculture Extension',   'RESEARCH_PARTNER', 'Dumaguete City', 'Dr. Benigno Uy',   '0918-550-1010');


-- ----------------------------------------------------------------------------
-- 3B. DEPENDENT TABLES SEED DATA (20–30 records each)
-- ----------------------------------------------------------------------------

-- 8. BATCHES: 24 records (12 COMPLETED, 8 DAY_10 INCUBATING/CANDLING_DUE, 4 SETTING)
-- Note: target_hatch_date passed as set_date triggers trg_batches_before_insert_schedule to add breed incubation_days!
INSERT INTO batches (batch_code, breed_id, farm_id, incubator_id, created_by, initial_egg_count, set_date, target_hatch_date, current_stage, status, hatched_count, unhatched_count, notes) VALUES
('BATCH-2026-06-KAY-01', 1, 1, 1, 6, 500, '2026-06-01 07:00:00', '2026-06-01 07:00:00', 'COMPLETED', 'COMPLETED',    402,  98, 'Bayawan Kayumanggi summer batch; high viability.'),
('BATCH-2026-06-ITM-02', 2, 2, 2, 6, 450, '2026-06-03 07:30:00', '2026-06-03 07:30:00', 'COMPLETED', 'COMPLETED',    318, 132, 'Valencia native Itim batch; strong Penoy salvage.'),
('BATCH-2026-06-KHK-03', 3, 3, 3, 5, 600, '2026-06-05 08:00:00', '2026-06-05 08:00:00', 'COMPLETED', 'COMPLETED',    468, 132, 'Sibulan IP-Khaki trial batch; 78.0% total hatch.'),
('BATCH-2026-06-KAY-04', 1, 4, 4, 6, 550, '2026-06-08 07:00:00', '2026-06-08 07:00:00', 'COMPLETED', 'COMPLETED',    445, 105, 'Tanjay Delta breeder flock; top hatch yield.'),
('BATCH-2026-06-KHK-05', 3, 5, 5, 10,400, '2026-06-12 07:30:00', '2026-06-12 07:30:00', 'COMPLETED', 'COMPLETED',    304,  96, 'Bais IP-Khaki ducklings.'),
('BATCH-2026-06-KAY-06', 1, 1, 1, 6, 500, '2026-06-15 08:00:00', '2026-06-15 08:00:00', 'COMPLETED', 'COMPLETED',    395, 105, 'IP-Kayumanggi flock.'),
('BATCH-2026-07-ITM-07', 2, 6, 9, 10,350, '2026-06-25 07:00:00', '2026-06-25 07:00:00', 'COMPLETED', 'COMPLETED',    245, 105, '28-day IP-Itim incubation cycle completed.'),
('BATCH-2026-07-KAY-08', 1, 1, 2, 6, 520, '2026-07-02 07:00:00', '2026-07-02 07:00:00', 'COMPLETED', 'COMPLETED',    418, 102, 'Consistent Day-10 vascular detection.'),
('BATCH-2026-07-KHK-09', 3, 3, 3, 5, 600, '2026-07-06 08:00:00', '2026-07-06 08:00:00', 'COMPLETED', 'COMPLETED',    474, 126, 'Khaki layer replacements for Bayawan growers.'),
('BATCH-2026-07-ITM-10', 2, 7, 4, 10,380, '2026-07-10 07:30:00', '2026-07-10 07:30:00', 'COMPLETED', 'COMPLETED',    282,  98, 'Dauin IP-Itim flock.'),
('BATCH-2026-07-ITM-11', 2, 2, 5, 6, 480, '2026-07-14 08:00:00', '2026-07-14 08:00:00', 'COMPLETED', 'COMPLETED',    336, 144, 'Itim flock; 74 infertile Penoy culled Day 10.'),
('BATCH-2026-07-KAY-12', 1, 4, 1, 5, 500, '2026-07-18 07:00:00', '2026-07-18 07:00:00', 'COMPLETED', 'COMPLETED',    410,  90, 'Benchmark capstone validation batch.'),
('BATCH-2026-08-KAY-13', 1, 1, 2, 6, 500, '2026-08-05 07:00:00', '2026-08-05 07:00:00', 'DAY_10',    'INCUBATING',     0,   0, 'Day-10 candled; transferred fertile eggs back to setter.'),
('BATCH-2026-08-ITM-14', 2, 2, 3, 6, 460, '2026-08-07 07:30:00', '2026-08-07 07:30:00', 'DAY_10',    'INCUBATING',     0,   0, 'Itim batch past Day-10 candling.'),
('BATCH-2026-08-KHK-15', 3, 3, 4, 10,580, '2026-08-08 08:00:00', '2026-08-08 08:00:00', 'DAY_10',    'INCUBATING',     0,   0, 'Khaki batch currently at Day 15 incubation.'),
('BATCH-2026-08-KHK-16', 3, 5, 5, 10,420, '2026-08-10 07:30:00', '2026-08-10 07:30:00', 'DAY_10',    'INCUBATING',     0,   0, 'IP-Khaki batch candled on Line 2.'),
('BATCH-2026-08-KAY-17', 1, 4, 1, 6, 500, '2026-08-11 08:00:00', '2026-08-11 08:00:00', 'DAY_10',    'INCUBATING',     0,   0, 'IP-Kayumanggi batch candled with ONNX v3.0.'),
('BATCH-2026-08-KAY-18', 1, 1, 2, 5, 500, '2026-08-12 07:00:00', '2026-08-12 07:00:00', 'DAY_10',    'INCUBATING',     0,   0, 'Live capstone demonstration batch.'),
('BATCH-2026-08-ITM-19', 2, 6, 9, 10,360, '2026-08-13 07:00:00', '2026-08-13 07:00:00', 'DAY_10',    'INCUBATING',     0,   0, 'IP-Itim Day-10 optical verification run.'),
('BATCH-2026-08-ITM-20', 2, 7, 3, 6, 400, '2026-08-13 08:30:00', '2026-08-13 08:30:00', 'SETTING',   'CANDLING_DUE',   0,   0, 'Elapsed 10 days; scheduled for candling today.'),
('BATCH-2026-08-KAY-21', 1, 3, 4, 6, 500, '2026-08-18 07:00:00', '2026-08-18 07:00:00', 'SETTING',   'INCUBATING',     0,   0, 'Day 5 early embryonic development.'),
('BATCH-2026-08-KHK-22', 3, 5, 5, 10,550, '2026-08-20 07:30:00', '2026-08-20 07:30:00', 'SETTING',   'INCUBATING',     0,   0, 'Day 3 setter cabinet Beta-2.'),
('BATCH-2026-08-ITM-23', 2, 8, 9, 5, 300, '2026-08-21 08:00:00', '2026-08-21 08:00:00', 'SETTING',   'INCUBATING',     0,   0, 'Trial unaccredited lot under research observation.'),
('BATCH-2026-08-KAY-24', 1, 1, 1, 6, 500, '2026-08-22 07:00:00', '2026-08-22 07:00:00', 'SETTING',   'INCUBATING',     0,   0, 'Newly loaded batch; zero candling sessions yet.');

-- 9. CANDLING_SESSIONS: 25 records (Covers batches 1..19, with larger batches split across 2 runs)
-- Session totals are computed from the current scans by vw_session_scan_totals.
INSERT INTO candling_sessions (session_code, batch_id, device_id, candling_stage, started_at, ended_at) VALUES
('SESS-2026-001',  1, 1, 'DAY_10', '2026-06-11 08:00:00', '2026-06-11 08:45:00'),
('SESS-2026-002',  2, 1, 'DAY_10', '2026-06-13 08:15:00', '2026-06-13 08:55:00'),
('SESS-2026-003',  3, 2, 'DAY_10', '2026-06-15 09:00:00', '2026-06-15 09:50:00'),
('SESS-2026-004',  4, 1, 'DAY_10', '2026-06-18 08:00:00', '2026-06-18 08:48:00'),
('SESS-2026-005',  5, 2, 'DAY_10', '2026-06-22 08:30:00', '2026-06-22 09:08:00'),
('SESS-2026-006',  6, 1, 'DAY_10', '2026-06-25 08:00:00', '2026-06-25 08:44:00'),
('SESS-2026-007',  7, 3, 'DAY_10', '2026-07-05 10:00:00', '2026-07-05 10:35:00'),
('SESS-2026-008',  8, 1, 'DAY_10', '2026-07-12 08:00:00', '2026-07-12 08:46:00'),
('SESS-2026-009',  9, 4, 'DAY_10', '2026-07-16 08:00:00', '2026-07-16 08:38:00'),
('SESS-2026-010', 10, 2, 'DAY_10', '2026-07-20 09:00:00', '2026-07-20 09:36:00'),
('SESS-2026-011', 11, 1, 'DAY_10', '2026-07-24 08:10:00', '2026-07-24 08:52:00'),
('SESS-2026-012', 12, 4, 'DAY_10', '2026-07-28 08:00:00', '2026-07-28 08:35:00'),
('SESS-2026-013', 13, 1, 'DAY_10', '2026-08-15 08:00:00', '2026-08-15 08:25:00'),
('SESS-2026-014', 13, 2, 'DAY_10', '2026-08-15 08:30:00', '2026-08-15 08:55:00'),
('SESS-2026-015', 14, 1, 'DAY_10', '2026-08-17 08:00:00', '2026-08-17 08:42:00'),
('SESS-2026-016', 15, 4, 'DAY_10', '2026-08-18 08:00:00', '2026-08-18 08:24:00'),
('SESS-2026-017', 15, 4, 'DAY_10', '2026-08-18 08:30:00', '2026-08-18 08:54:00'),
('SESS-2026-018', 16, 2, 'DAY_10', '2026-08-20 09:00:00', '2026-08-20 09:38:00'),
('SESS-2026-019', 17, 1, 'DAY_10', '2026-08-21 08:00:00', '2026-08-21 08:25:00'),
('SESS-2026-020', 17, 3, 'DAY_10', '2026-08-21 08:30:00', '2026-08-21 08:55:00'),
('SESS-2026-021', 18, 1, 'DAY_10', '2026-08-22 08:00:00', '2026-08-22 08:22:00'),
('SESS-2026-022', 18, 2, 'DAY_10', '2026-08-22 08:25:00', '2026-08-22 08:48:00'),
('SESS-2026-023', 18, 3, 'DAY_10', '2026-08-22 09:00:00', '2026-08-22 09:20:00'),
('SESS-2026-024', 19, 4, 'DAY_10', '2026-08-23 08:00:00', '2026-08-23 08:30:00'),
('SESS-2026-025', 19, 3, 'DAY_10', '2026-08-23 09:00:00', NULL);

-- 10. EGG_SCANS: 30 records (Scans 1..20 initially FERTILE [18..20 <0.70 -> MANUAL_REVIEW]; Scans 21..30 INFERTILE [29..30 <0.70 -> MANUAL_REVIEW])
-- Note: trg_egg_scans_before_insert_routing_guard enforces MANUAL_REVIEW for <0.70 confidence,
--       and vw_session_scan_totals counts the saved decision.
INSERT INTO egg_scans (scan_uuid, session_id, sequence_number, cradle_index, final_class, confidence, inference_ms, routing_action, aspect_ratio, vascular_index, image_url, scanned_at) VALUES
('7c9e6679-7425-40de-944b-e07fc1f90001',  1, 1,  1, 'FERTILE',   0.9720, 26, 'ACCEPT',        0.76, 0.842, '/storage/7c9e6679-7425-40de-944b-e07fc1f90001.jpg', '2026-06-11 08:02:10'),
('7c9e6679-7425-40de-944b-e07fc1f90002',  1, 2,  2, 'FERTILE',   0.9580, 28, 'ACCEPT',        0.78, 0.815, '/storage/7c9e6679-7425-40de-944b-e07fc1f90002.jpg', '2026-06-11 08:02:18'),
('7c9e6679-7425-40de-944b-e07fc1f90003',  2, 1,  1, 'FERTILE',   0.9410, 29, 'ACCEPT',        0.75, 0.790, '/storage/7c9e6679-7425-40de-944b-e07fc1f90003.jpg', '2026-06-13 08:16:05'),
('7c9e6679-7425-40de-944b-e07fc1f90004',  3, 1,  1, 'FERTILE',   0.9650, 27, 'ACCEPT',        0.77, 0.860, '/storage/7c9e6679-7425-40de-944b-e07fc1f90004.jpg', '2026-06-15 09:03:12'),
('7c9e6679-7425-40de-944b-e07fc1f90005',  4, 1,  1, 'FERTILE',   0.9510, 25, 'ACCEPT',        0.79, 0.830, '/storage/7c9e6679-7425-40de-944b-e07fc1f90005.jpg', '2026-06-18 08:04:00'),
('7c9e6679-7425-40de-944b-e07fc1f90006',  5, 1,  1, 'FERTILE',   0.9340, 30, 'ACCEPT',        0.74, 0.774, '/storage/7c9e6679-7425-40de-944b-e07fc1f90006.jpg', '2026-06-22 08:32:40'),
('7c9e6679-7425-40de-944b-e07fc1f90007',  6, 1,  1, 'FERTILE',   0.9620, 26, 'ACCEPT',        0.76, 0.851, '/storage/7c9e6679-7425-40de-944b-e07fc1f90007.jpg', '2026-06-25 08:05:22'),
('7c9e6679-7425-40de-944b-e07fc1f90008',  7, 1,  1, 'FERTILE',   0.9190, 33, 'ACCEPT',        0.81, 0.748, '/storage/7c9e6679-7425-40de-944b-e07fc1f90008.jpg', '2026-07-05 10:04:15'),
('7c9e6679-7425-40de-944b-e07fc1f90009',  8, 1,  1, 'FERTILE',   0.9780, 24, 'ACCEPT',        0.77, 0.889, '/storage/7c9e6679-7425-40de-944b-e07fc1f90009.jpg', '2026-07-12 08:03:09'),
('7c9e6679-7425-40de-944b-e07fc1f90010',  9, 1,  1, 'FERTILE',   0.9810, 19, 'ACCEPT',        0.76, 0.902, '/storage/7c9e6679-7425-40de-944b-e07fc1f90010.jpg', '2026-07-16 08:02:44'),
('7c9e6679-7425-40de-944b-e07fc1f90011', 10, 1,  1, 'FERTILE',   0.9460, 28, 'ACCEPT',        0.75, 0.804, '/storage/7c9e6679-7425-40de-944b-e07fc1f90011.jpg', '2026-07-20 09:04:50'),
('7c9e6679-7425-40de-944b-e07fc1f90012', 11, 1,  1, 'FERTILE',   0.9280, 29, 'ACCEPT',        0.78, 0.765, '/storage/7c9e6679-7425-40de-944b-e07fc1f90012.jpg', '2026-07-24 08:13:30'),
('7c9e6679-7425-40de-944b-e07fc1f90013', 12, 1,  1, 'FERTILE',   0.9840, 18, 'ACCEPT',        0.77, 0.910, '/storage/7c9e6679-7425-40de-944b-e07fc1f90013.jpg', '2026-07-28 08:01:55'),
('7c9e6679-7425-40de-944b-e07fc1f90014', 13, 1,  1, 'FERTILE',   0.9550, 27, 'ACCEPT',        0.76, 0.835, '/storage/7c9e6679-7425-40de-944b-e07fc1f90014.jpg', '2026-08-15 08:03:10'),
('7c9e6679-7425-40de-944b-e07fc1f90015', 14, 1,  1, 'FERTILE',   0.9490, 28, 'ACCEPT',        0.77, 0.822, '/storage/7c9e6679-7425-40de-944b-e07fc1f90015.jpg', '2026-08-15 08:33:12'),
('7c9e6679-7425-40de-944b-e07fc1f90016', 16, 1,  1, 'FERTILE',   0.8920, 21, 'ACCEPT',        0.80, 0.712, '/storage/7c9e6679-7425-40de-944b-e07fc1f90016.jpg', '2026-08-18 08:04:05'),
('7c9e6679-7425-40de-944b-e07fc1f90017', 19, 1,  1, 'FERTILE',   0.8850, 27, 'ACCEPT',        0.79, 0.705, '/storage/7c9e6679-7425-40de-944b-e07fc1f90017.jpg', '2026-08-21 08:05:00'),
('7c9e6679-7425-40de-944b-e07fc1f90018', 21, 1,  1, 'FERTILE',   0.6650, 31, 'ACCEPT',        0.82, 0.410, '/storage/7c9e6679-7425-40de-944b-e07fc1f90018.jpg', '2026-08-22 08:03:15'),
('7c9e6679-7425-40de-944b-e07fc1f90019', 22, 1,  1, 'FERTILE',   0.6820, 29, 'MANUAL_REVIEW', 0.80, 0.520, '/storage/7c9e6679-7425-40de-944b-e07fc1f90019.jpg', '2026-08-22 08:28:40'),
('7c9e6679-7425-40de-944b-e07fc1f90020', 23, 1,  1, 'FERTILE',   0.6910, 34, 'MANUAL_REVIEW', 0.78, 0.545, '/storage/7c9e6679-7425-40de-944b-e07fc1f90020.jpg', '2026-08-22 09:04:12'),
('7c9e6679-7425-40de-944b-e07fc1f90021',  2, 2,  2, 'INFERTILE', 0.9480, 27, 'REJECT',        0.75, 0.085, '/storage/7c9e6679-7425-40de-944b-e07fc1f90021.jpg', '2026-06-13 08:17:20'),
('7c9e6679-7425-40de-944b-e07fc1f90022',  3, 2,  2, 'INFERTILE', 0.9320, 28, 'REJECT',        0.76, 0.140, '/storage/7c9e6679-7425-40de-944b-e07fc1f90022.jpg', '2026-06-15 09:05:00'),
('7c9e6679-7425-40de-944b-e07fc1f90023',  5, 2,  2, 'INFERTILE', 0.9560, 29, 'REJECT',        0.74, 0.062, '/storage/7c9e6679-7425-40de-944b-e07fc1f90023.jpg', '2026-06-22 08:35:10'),
('7c9e6679-7425-40de-944b-e07fc1f90024', 11, 2,  2, 'INFERTILE', 0.9210, 30, 'REJECT',        0.77, 0.112, '/storage/7c9e6679-7425-40de-944b-e07fc1f90024.jpg', '2026-07-24 08:16:05'),
('7c9e6679-7425-40de-944b-e07fc1f90025', 15, 1,  1, 'INFERTILE', 0.9390, 27, 'REJECT',        0.76, 0.155, '/storage/7c9e6679-7425-40de-944b-e07fc1f90025.jpg', '2026-08-17 08:06:18'),
('7c9e6679-7425-40de-944b-e07fc1f90026', 17, 1,  1, 'INFERTILE', 0.9150, 20, 'REJECT',        0.78, 0.094, '/storage/7c9e6679-7425-40de-944b-e07fc1f90026.jpg', '2026-08-18 08:34:50'),
('7c9e6679-7425-40de-944b-e07fc1f90027', 18, 1,  1, 'INFERTILE', 0.9270, 28, 'REJECT',        0.75, 0.078, '/storage/7c9e6679-7425-40de-944b-e07fc1f90027.jpg', '2026-08-20 09:06:30'),
('7c9e6679-7425-40de-944b-e07fc1f90028', 20, 1,  1, 'INFERTILE', 0.9040, 32, 'REJECT',        0.77, 0.105, '/storage/7c9e6679-7425-40de-944b-e07fc1f90028.jpg', '2026-08-21 08:34:15'),
('7c9e6679-7425-40de-944b-e07fc1f90029', 24, 1,  1, 'INFERTILE', 0.6540, 22, 'REJECT',        0.81, 0.295, '/storage/7c9e6679-7425-40de-944b-e07fc1f90029.jpg', '2026-08-23 08:05:40'),
('7c9e6679-7425-40de-944b-e07fc1f90030', 25, 1,  1, 'INFERTILE', 0.6780, 33, 'MANUAL_REVIEW', 0.79, 0.340, '/storage/7c9e6679-7425-40de-944b-e07fc1f90030.jpg', '2026-08-23 09:04:55');

-- 11. HARVEST_ORDERS: 22 records
INSERT INTO harvest_orders (order_number, buyer_id, approved_by, order_date, order_status, payment_status, remarks) VALUES
('ORD-2026-001',  1,  6, '2026-06-12 10:00:00', 'RELEASED',  'PAID',    'Day-10 Penoy salvage & early summer duckling reservation.'),
('ORD-2026-002',  2,  6, '2026-06-14 11:00:00', 'RELEASED',  'PAID',    'Streetfood boiled Penoy wholesale.'),
('ORD-2026-003',  3,  6, '2026-06-29 09:00:00', 'RELEASED',  'PAID',    'Kayumanggi & Khaki layer ducklings.'),
('ORD-2026-004',  4, 10, '2026-07-01 10:30:00', 'RELEASED',  'PAID',    'Tanjay processor bulk harvest order.'),
('ORD-2026-005',  5,  6, '2026-07-03 14:00:00', 'RELEASED',  'PAID',    'Sibulan backyard duckling dispersal.'),
('ORD-2026-006',  6, 10, '2026-07-06 09:30:00', 'RELEASED',  'PAID',    'Bais market Penoy & duckling combo.'),
('ORD-2026-007',  7,  6, '2026-07-08 11:15:00', 'RELEASED',  'PAID',    'Valencia upland grower ducklings.'),
('ORD-2026-008',  8, 10, '2026-07-11 13:00:00', 'RELEASED',  'PAID',    'Siaton coastal poultry restocking.'),
('ORD-2026-009',  9,  6, '2026-07-15 15:00:00', 'RELEASED',  'PAID',    'Dauin night market Penoy supply.'),
('ORD-2026-010', 10,  7, '2026-07-18 09:00:00', 'RELEASED',  'PAID',    'FU Agriculture extension trial cohort.'),
('ORD-2026-011',  1,  6, '2026-07-22 10:00:00', 'RELEASED',  'PAID',    'Mid-July Penoy & duckling allocation.'),
('ORD-2026-012',  3, 10, '2026-07-26 09:30:00', 'RELEASED',  'PAID',    'Bayawan grower batch #2.'),
('ORD-2026-013',  5,  6, '2026-07-30 11:00:00', 'RELEASED',  'PAID',    'Late-July Sibulan duckling delivery.'),
('ORD-2026-014',  7, 10, '2026-08-03 10:00:00', 'RELEASED',  'PAID',    'Early August duckling release.'),
('ORD-2026-015',  2,  6, '2026-08-06 14:30:00', 'RELEASED',  'PAID',    'August Penoy wholesale pickup.'),
('ORD-2026-016',  4, 10, '2026-08-10 09:45:00', 'RELEASED',  'PARTIAL', 'Tanjay August multi-batch order.'),
('ORD-2026-017',  6,  6, '2026-08-14 11:20:00', 'APPROVED',  'PAID',    'Bais market mid-August allocation.'),
('ORD-2026-018',  8, 10, '2026-08-16 13:30:00', 'APPROVED',  'PARTIAL', 'Siaton August duckling & Penoy order.'),
('ORD-2026-019',  9,  6, '2026-08-18 15:10:00', 'APPROVED',  'PAID',    'Dauin Penoy salvage batch 13-15.'),
('ORD-2026-020',  1,  6, '2026-08-20 10:00:00', 'APPROVED',  'UNPAID',  'Boulevard late-August allocation.'),
('ORD-2026-021',  2, 10, '2026-08-22 10:30:00', 'PENDING',   'UNPAID',  'Pending pickup for Day-10 Penoy salvage.'),
('ORD-2026-022', 10,  7, '2026-08-23 09:00:00', 'APPROVED',  'PAID',    'Capstone research verification lot.');

-- 12. AUDIT_LOGS: 22 initial seed records (+ 3 live AFTER UPDATE trigger records below = 25 total!)
INSERT INTO audit_logs (user_id, action_code, target_table, target_record_id, change_summary, ip_address, logged_at) VALUES
(5,  'SYSTEM_INITIALIZED',        'system',            'OVALENS-V2', 'OvaLens Hatchery Relational Database initialized.',                 '127.0.0.1',     '2026-05-01 07:35:00'),
(5,  'DEVICE_REGISTERED',         'edge_devices',      '1',          'Registered STATION-01-RP5 optical candling conveyor.',              '192.168.1.120', '2026-05-02 09:00:00'),
(5,  'DEVICE_REGISTERED',         'edge_devices',      '2',          'Registered STATION-02-RP5 secondary candling conveyor.',            '192.168.1.121', '2026-05-02 09:15:00'),
(6,  'FARM_ACCREDITED',           'breeder_farms',     '1',          'Accredited Bayawan Riverbank Duck Breeder Farm.',                   '192.168.1.10',  '2026-05-10 10:00:00'),
(6,  'BATCH_CREATED',             'batches',           '1',          'Created BATCH-2026-06-KAY-01 (500 Kayumanggi eggs).',               '192.168.1.10',  '2026-06-01 07:05:00'),
(6,  'BATCH_CREATED',             'batches',           '2',          'Created BATCH-2026-06-ITM-02 (450 Itim eggs).',                     '192.168.1.10',  '2026-06-03 07:35:00'),
(5,  'BATCH_CREATED',             'batches',           '3',          'Created BATCH-2026-06-KHK-03 (600 IP-Khaki eggs).',           '192.168.1.11',  '2026-06-05 08:05:00'),
(1,  'SESSION_COMPLETED',         'candling_sessions', '1',          'Completed Day-10 candling session SESS-2026-001.',                  '192.168.1.120', '2026-06-11 08:45:10'),
(1,  'SESSION_COMPLETED',         'candling_sessions', '2',          'Completed Day-10 candling session SESS-2026-002.',                  '192.168.1.120', '2026-06-13 08:55:12'),
(6,  'HATCH_FINALIZED',           'batches',           '1',          'Finalized BATCH-2026-06-KAY-01: 402 hatched, 98 unhatched.',        '192.168.1.10',  '2026-06-29 08:30:00'),
(6,  'HATCH_FINALIZED',           'batches',           '2',          'Finalized BATCH-2026-06-ITM-02: 318 hatched, 132 unhatched.',       '192.168.1.10',  '2026-07-01 08:30:00'),
(5,  'HATCH_FINALIZED',           'batches',           '3',          'Finalized BATCH-2026-06-KHK-03: 468 hatched, 132 unhatched.',       '192.168.1.11',  '2026-07-03 08:45:00'),
(10, 'INCUBATOR_MAINTENANCE',     'incubators',        '6',          'Placed INC-SET-C2 into scheduled fan calibration maintenance.',     '192.168.1.14',  '2026-07-15 16:00:00'),
(5,  'MODEL_WEIGHTS_UPDATED',     'edge_devices',      '4',          'Deployed yolov8s-fp16-v3.1 ONNX weights to STATION-04-JET.',        '192.168.1.130', '2026-07-16 07:45:00'),
(7,  'USER_DEACTIVATED',          'users',             '12',         'Marked seasonal operator Diana Flores inactive after end of term.', '192.168.1.12',  '2026-07-31 17:00:00'),
(6,  'ORDER_RELEASED',            'harvest_orders',    '11',         'Released order ORD-2026-011 after full payment confirmation.',      '192.168.1.10',  '2026-07-22 14:00:00'),
(10, 'BATCH_CREATED',             'batches',           '15',         'Created BATCH-2026-08-KHK-15 (580 IP-Khaki eggs).',           '192.168.1.14',  '2026-08-08 08:05:00'),
(5,  'BATCH_CREATED',             'batches',           '18',         'Created live capstone demo batch BATCH-2026-08-KAY-18.',            '192.168.1.11',  '2026-08-12 07:05:00'),
(5,  'DEVICE_FAULT_LOGGED',       'edge_devices',      '6',          'Logged serial timeout fault on prototype bench STATION-06-PRO.',    '192.168.1.140', '2026-08-20 14:21:00'),
(6,  'MILESTONE_ALERT_TRIGGERED', 'batches',           '20',         'Flagged BATCH-2026-08-ITM-20 as CANDLING_DUE on Day 10.',           '192.168.1.10',  '2026-08-23 06:00:00'),
(7,  'DATABASE_BACKUP_CREATED',   'system',            'BACKUP-0823','Created compressed hatchery snapshot ovalens_backup_20260823.',     '192.168.1.12',  '2026-08-23 07:00:00'),
(3,  'SESSION_STARTED',           'candling_sessions', '25',         'Opened active candling session SESS-2026-025 on STATION-03-WIN.',   '192.168.1.125', '2026-08-23 09:00:05');


-- ----------------------------------------------------------------------------
-- 3C. ASSOCIATIVE (M:N) TABLES SEED DATA
-- Satisfies exact Parent 1 -> 15, Parent 2 -> 10, Parent 3 -> 20, Parent 4 -> 18!
-- ----------------------------------------------------------------------------

-- 13. SESSION_OPERATOR_ASSIGNMENTS (81 rows)
--     user_id=1 -> 15 sessions | user_id=2 -> 10 sessions | user_id=3 -> 20 sessions | user_id=4 -> 18 sessions
INSERT INTO session_operator_assignments (session_id, user_id, shift_role, minutes_on_duty, assigned_at) VALUES
-- Parent 1 (user_id = 1, Pedro Penduko): 15 records (sessions 1..15)
( 1, 1, 'LEAD_OPERATOR', 45, '2026-06-11 07:55:00'),
( 2, 1, 'LEAD_OPERATOR', 40, '2026-06-13 08:10:00'),
( 3, 1, 'EGG_LOADER',    50, '2026-06-15 08:55:00'),
( 4, 1, 'LEAD_OPERATOR', 48, '2026-06-18 07:55:00'),
( 5, 1, 'EGG_LOADER',    38, '2026-06-22 08:25:00'),
( 6, 1, 'LEAD_OPERATOR', 44, '2026-06-25 07:55:00'),
( 7, 1, 'EGG_LOADER',    35, '2026-07-05 09:55:00'),
( 8, 1, 'LEAD_OPERATOR', 46, '2026-07-12 07:55:00'),
( 9, 1, 'EGG_LOADER',    38, '2026-07-16 07:55:00'),
(10, 1, 'EGG_LOADER',    36, '2026-07-20 08:55:00'),
(11, 1, 'LEAD_OPERATOR', 42, '2026-07-24 08:05:00'),
(12, 1, 'EGG_LOADER',    35, '2026-07-28 07:55:00'),
(13, 1, 'LEAD_OPERATOR', 25, '2026-08-15 07:55:00'),
(14, 1, 'EGG_LOADER',    25, '2026-08-15 08:25:00'),
(15, 1, 'LEAD_OPERATOR', 42, '2026-08-17 07:55:00'),
-- Parent 2 (user_id = 2, Ana Villanueva): 10 records (sessions 16..25)
(16, 2, 'LEAD_OPERATOR', 24, '2026-08-18 07:55:00'),
(17, 2, 'LEAD_OPERATOR', 24, '2026-08-18 08:25:00'),
(18, 2, 'LEAD_OPERATOR', 38, '2026-08-20 08:55:00'),
(19, 2, 'EGG_LOADER',    25, '2026-08-21 07:55:00'),
(20, 2, 'LEAD_OPERATOR', 25, '2026-08-21 08:25:00'),
(21, 2, 'EGG_LOADER',    22, '2026-08-22 07:55:00'),
(22, 2, 'LEAD_OPERATOR', 23, '2026-08-22 08:20:00'),
(23, 2, 'EGG_LOADER',    20, '2026-08-22 08:55:00'),
(24, 2, 'LEAD_OPERATOR', 30, '2026-08-23 07:55:00'),
(25, 2, 'EGG_LOADER',    30, '2026-08-23 08:55:00'),
-- Parent 3 (user_id = 3, Marco Reyes): 20 records (sessions 1..15 and 19..23)
( 1, 3, 'EGG_LOADER',    45, '2026-06-11 07:55:00'),
( 2, 3, 'EGG_LOADER',    40, '2026-06-13 08:10:00'),
( 3, 3, 'LEAD_OPERATOR', 50, '2026-06-15 08:55:00'),
( 4, 3, 'EGG_LOADER',    48, '2026-06-18 07:55:00'),
( 5, 3, 'LEAD_OPERATOR', 38, '2026-06-22 08:25:00'),
( 6, 3, 'EGG_LOADER',    44, '2026-06-25 07:55:00'),
( 7, 3, 'LEAD_OPERATOR', 35, '2026-07-05 09:55:00'),
( 8, 3, 'EGG_LOADER',    46, '2026-07-12 07:55:00'),
( 9, 3, 'LEAD_OPERATOR', 38, '2026-07-16 07:55:00'),
(10, 3, 'LEAD_OPERATOR', 36, '2026-07-20 08:55:00'),
(11, 3, 'EGG_LOADER',    42, '2026-07-24 08:05:00'),
(12, 3, 'LEAD_OPERATOR', 35, '2026-07-28 07:55:00'),
(13, 3, 'EGG_LOADER',    25, '2026-08-15 07:55:00'),
(14, 3, 'LEAD_OPERATOR', 25, '2026-08-15 08:25:00'),
(15, 3, 'EGG_LOADER',    42, '2026-08-17 07:55:00'),
(19, 3, 'LEAD_OPERATOR', 25, '2026-08-21 07:55:00'),
(20, 3, 'EGG_LOADER',    25, '2026-08-21 08:25:00'),
(21, 3, 'LEAD_OPERATOR', 22, '2026-08-22 07:55:00'),
(23, 3, 'LEAD_OPERATOR', 20, '2026-08-22 08:55:00'),
(25, 3, 'LEAD_OPERATOR', 30, '2026-08-23 08:55:00'),
-- Parent 4 (user_id = 4, Clarissa Lim QA): 18 records (sessions 8..25)
( 8, 4, 'QA_VERIFIER',   46, '2026-07-12 07:55:00'),
( 9, 4, 'QA_VERIFIER',   38, '2026-07-16 07:55:00'),
(10, 4, 'QA_VERIFIER',   36, '2026-07-20 08:55:00'),
(11, 4, 'QA_VERIFIER',   42, '2026-07-24 08:05:00'),
(12, 4, 'QA_VERIFIER',   35, '2026-07-28 07:55:00'),
(13, 4, 'QA_VERIFIER',   25, '2026-08-15 07:55:00'),
(14, 4, 'QA_VERIFIER',   25, '2026-08-15 08:25:00'),
(15, 4, 'QA_VERIFIER',   42, '2026-08-17 07:55:00'),
(16, 4, 'QA_VERIFIER',   24, '2026-08-18 07:55:00'),
(17, 4, 'QA_VERIFIER',   24, '2026-08-18 08:25:00'),
(18, 4, 'QA_VERIFIER',   38, '2026-08-20 08:55:00'),
(19, 4, 'QA_VERIFIER',   25, '2026-08-21 07:55:00'),
(20, 4, 'QA_VERIFIER',   25, '2026-08-21 08:25:00'),
(21, 4, 'QA_VERIFIER',   22, '2026-08-22 07:55:00'),
(22, 4, 'QA_VERIFIER',   23, '2026-08-22 08:20:00'),
(23, 4, 'QA_VERIFIER',   20, '2026-08-22 08:55:00'),
(24, 4, 'QA_VERIFIER',   30, '2026-08-23 07:55:00'),
(25, 4, 'QA_VERIFIER',   30, '2026-08-23 08:55:00'),
-- Additional staff assignments (users 8, 9, 11): 18 records
( 1, 9, 'QA_VERIFIER',   45, '2026-06-11 07:55:00'),
( 2, 9, 'QA_VERIFIER',   40, '2026-06-13 08:10:00'),
( 3, 9, 'QA_VERIFIER',   50, '2026-06-15 08:55:00'),
( 4, 9, 'QA_VERIFIER',   48, '2026-06-18 07:55:00'),
( 5, 9, 'QA_VERIFIER',   38, '2026-06-22 08:25:00'),
( 6, 9, 'QA_VERIFIER',   44, '2026-06-25 07:55:00'),
( 7, 9, 'QA_VERIFIER',   35, '2026-07-05 09:55:00'),
(16, 8, 'EGG_LOADER',    24, '2026-08-18 07:55:00'),
(17, 8, 'EGG_LOADER',    24, '2026-08-18 08:25:00'),
(18, 8, 'EGG_LOADER',    38, '2026-08-20 08:55:00'),
(22, 8, 'EGG_LOADER',    23, '2026-08-22 08:20:00'),
(24, 8, 'EGG_LOADER',    30, '2026-08-23 07:55:00'),
(13,11, 'EGG_LOADER',    25, '2026-08-15 07:55:00'),
(14,11, 'EGG_LOADER',    25, '2026-08-15 08:25:00'),
(15,11, 'EGG_LOADER',    42, '2026-08-17 07:55:00'),
(21,11, 'EGG_LOADER',    22, '2026-08-22 07:55:00'),
(23,11, 'EGG_LOADER',    20, '2026-08-22 08:55:00'),
(25,11, 'QA_VERIFIER',   30, '2026-08-23 08:55:00');

-- 14. SCAN_ANOMALY_DETECTIONS (79 rows)
--     anomaly_type_id=1 -> 15 scans | 2 -> 10 scans | 3 -> 20 scans | 4 -> 18 scans
INSERT INTO scan_anomaly_detections (scan_id, anomaly_type_id, detection_confidence, bbox_x, bbox_y, bbox_w, bbox_h) VALUES
-- Parent 1 (anomaly_type_id = 1, VASCULAR_WEB): 15 records (scans 1..15)
( 1, 1, 0.9720, 0.5000, 0.5000, 0.4200, 0.5800),
( 2, 1, 0.9580, 0.4950, 0.5050, 0.4150, 0.5750),
( 3, 1, 0.9410, 0.5020, 0.4980, 0.4300, 0.5900),
( 4, 1, 0.9650, 0.5100, 0.5000, 0.4250, 0.5850),
( 5, 1, 0.9510, 0.4900, 0.5100, 0.4180, 0.5700),
( 6, 1, 0.9340, 0.5050, 0.4950, 0.4220, 0.5820),
( 7, 1, 0.9620, 0.5000, 0.5000, 0.4200, 0.5800),
( 8, 1, 0.9190, 0.4880, 0.5120, 0.4350, 0.5950),
( 9, 1, 0.9780, 0.5010, 0.4990, 0.4190, 0.5790),
(10, 1, 0.9810, 0.5000, 0.5000, 0.4150, 0.5750),
(11, 1, 0.9460, 0.4970, 0.5030, 0.4240, 0.5840),
(12, 1, 0.9280, 0.5080, 0.4920, 0.4280, 0.5880),
(13, 1, 0.9840, 0.5000, 0.5000, 0.4120, 0.5720),
(14, 1, 0.9550, 0.4960, 0.5040, 0.4210, 0.5810),
(15, 1, 0.9490, 0.5030, 0.4970, 0.4230, 0.5830),
-- Parent 2 (anomaly_type_id = 2, CLEAR_INFERTILE): 10 records (scans 21..30)
(21, 2, 0.9480, 0.5000, 0.5000, 0.4300, 0.5900),
(22, 2, 0.9320, 0.5040, 0.4960, 0.4250, 0.5850),
(23, 2, 0.9560, 0.4980, 0.5020, 0.4200, 0.5800),
(24, 2, 0.9210, 0.5020, 0.5010, 0.4320, 0.5920),
(25, 2, 0.9390, 0.4950, 0.5050, 0.4260, 0.5860),
(26, 2, 0.9150, 0.5060, 0.4940, 0.4280, 0.5880),
(27, 2, 0.9270, 0.5000, 0.5000, 0.4220, 0.5820),
(28, 2, 0.9040, 0.4920, 0.5080, 0.4340, 0.5940),
(29, 2, 0.6540, 0.5100, 0.4900, 0.4380, 0.5960),
(30, 2, 0.6780, 0.4890, 0.5110, 0.4360, 0.5950),
-- Parent 3 (anomaly_type_id = 3, AIRCELL_BOUNDARY): 20 records (scans 1..12 and 21..28)
( 1, 3, 0.9500, 0.5000, 0.2100, 0.3100, 0.1400),
( 2, 3, 0.9420, 0.4980, 0.2150, 0.3050, 0.1380),
( 3, 3, 0.9310, 0.5020, 0.2080, 0.3150, 0.1420),
( 4, 3, 0.9480, 0.5050, 0.2120, 0.3120, 0.1410),
( 5, 3, 0.9390, 0.4950, 0.2180, 0.3080, 0.1390),
( 6, 3, 0.9250, 0.5010, 0.2140, 0.3100, 0.1400),
( 7, 3, 0.9510, 0.5000, 0.2100, 0.3110, 0.1400),
( 8, 3, 0.9120, 0.4920, 0.2200, 0.3180, 0.1450),
( 9, 3, 0.9600, 0.5000, 0.2090, 0.3090, 0.1390),
(10, 3, 0.9640, 0.5000, 0.2080, 0.3070, 0.1380),
(11, 3, 0.9330, 0.4990, 0.2130, 0.3130, 0.1410),
(12, 3, 0.9180, 0.5040, 0.2160, 0.3140, 0.1420),
(21, 3, 0.9300, 0.5000, 0.2150, 0.3100, 0.1400),
(22, 3, 0.9240, 0.5030, 0.2170, 0.3120, 0.1410),
(23, 3, 0.9400, 0.4970, 0.2120, 0.3080, 0.1390),
(24, 3, 0.9150, 0.5010, 0.2190, 0.3150, 0.1430),
(25, 3, 0.9280, 0.4960, 0.2140, 0.3110, 0.1400),
(26, 3, 0.9080, 0.5050, 0.2180, 0.3140, 0.1420),
(27, 3, 0.9190, 0.5000, 0.2130, 0.3090, 0.1390),
(28, 3, 0.8950, 0.4940, 0.2210, 0.3170, 0.1440),
-- Parent 4 (anomaly_type_id = 4, LOW_TRANSLUCENCY): 18 records (scans 5..14, 18..20, 26..30)
( 5, 4, 0.7800, 0.5000, 0.5000, 0.4400, 0.6000),
( 6, 4, 0.8050, 0.5000, 0.5000, 0.4420, 0.6020),
( 7, 4, 0.7620, 0.5000, 0.5000, 0.4380, 0.5980),
( 8, 4, 0.8340, 0.5000, 0.5000, 0.4450, 0.6050),
( 9, 4, 0.7450, 0.5000, 0.5000, 0.4360, 0.5960),
(10, 4, 0.7380, 0.5000, 0.5000, 0.4350, 0.5950),
(11, 4, 0.7910, 0.5000, 0.5000, 0.4410, 0.6010),
(12, 4, 0.8180, 0.5000, 0.5000, 0.4430, 0.6030),
(13, 4, 0.7320, 0.5000, 0.5000, 0.4340, 0.5940),
(14, 4, 0.7750, 0.5000, 0.5000, 0.4390, 0.5990),
(18, 4, 0.8650, 0.5000, 0.5000, 0.4480, 0.6080),
(19, 4, 0.8520, 0.5000, 0.5000, 0.4460, 0.6060),
(20, 4, 0.8490, 0.5000, 0.5000, 0.4450, 0.6050),
(26, 4, 0.8120, 0.5000, 0.5000, 0.4420, 0.6020),
(27, 4, 0.7980, 0.5000, 0.5000, 0.4400, 0.6000),
(28, 4, 0.8260, 0.5000, 0.5000, 0.4440, 0.6040),
(29, 4, 0.8840, 0.5000, 0.5000, 0.4500, 0.6100),
(30, 4, 0.8710, 0.5000, 0.5000, 0.4490, 0.6090),
-- Remaining anomaly types (5=BLOOD_RING, 6=HAIRLINE_CRACK, 7=MISALIGNED_AIRCELL, 8=OFFCENTER_EMBRYO): 16 records
(18, 5, 0.7420, 0.5120, 0.5200, 0.3600, 0.3800),
(22, 5, 0.8950, 0.5050, 0.5100, 0.3700, 0.3900),
(25, 5, 0.9100, 0.4980, 0.5080, 0.3650, 0.3850),
(29, 5, 0.7680, 0.5150, 0.5180, 0.3720, 0.3920),
(18, 6, 0.7150, 0.6100, 0.4400, 0.1800, 0.2900),
(24, 6, 0.8820, 0.5950, 0.4600, 0.1950, 0.3100),
(29, 6, 0.7340, 0.6050, 0.4500, 0.1850, 0.3000),
(16, 7, 0.8100, 0.3800, 0.2600, 0.2900, 0.1600),
(17, 7, 0.8040, 0.3900, 0.2550, 0.2850, 0.1550),
(19, 7, 0.8350, 0.3750, 0.2700, 0.2950, 0.1650),
(20, 7, 0.8280, 0.3820, 0.2650, 0.2920, 0.1620),
(30, 7, 0.8420, 0.3700, 0.2750, 0.3000, 0.1700),
(16, 8, 0.8620, 0.6200, 0.5400, 0.2500, 0.2700),
(17, 8, 0.8580, 0.6150, 0.5350, 0.2450, 0.2650),
(19, 8, 0.7900, 0.6300, 0.5500, 0.2550, 0.2750),
(20, 8, 0.7950, 0.6250, 0.5450, 0.2520, 0.2720);

-- 15. BATCH_ORDER_ALLOCATIONS (75 rows)
--     batch_id=1 -> 15 allocations | 2 -> 10 allocations | 3 -> 20 allocations | 4 -> 18 allocations
INSERT INTO batch_order_allocations (order_id, batch_id, product_type, quantity, unit_price_php) VALUES
-- Parent 1 (batch_id = 1): 15 distinct orders
( 3, 1, 'HATCHED_DUCKLING', 40, 42.00),
( 4, 1, 'HATCHED_DUCKLING', 35, 42.00),
( 5, 1, 'HATCHED_DUCKLING', 50, 42.00),
( 6, 1, 'HATCHED_DUCKLING', 45, 42.00),
( 7, 1, 'HATCHED_DUCKLING', 40, 42.00),
( 8, 1, 'HATCHED_DUCKLING', 30, 42.00),
( 9, 1, 'HATCHED_DUCKLING', 45, 42.00),
(10, 1, 'HATCHED_DUCKLING', 35, 42.00),
(11, 1, 'HATCHED_DUCKLING', 40, 42.00),
(12, 1, 'HATCHED_DUCKLING', 30, 42.00),
( 1, 1, 'PENOY_SALVAGE',    15, 14.00),
( 2, 1, 'PENOY_SALVAGE',    18, 14.00),
(13, 1, 'PENOY_SALVAGE',    12, 14.00),
(14, 1, 'PENOY_SALVAGE',    14, 14.00),
(15, 1, 'PENOY_SALVAGE',    10, 14.00),
-- Parent 2 (batch_id = 2): 10 distinct orders
( 6, 2, 'HATCHED_DUCKLING', 38, 38.00),
( 7, 2, 'HATCHED_DUCKLING', 43, 38.00),
( 8, 2, 'HATCHED_DUCKLING', 48, 38.00),
( 9, 2, 'HATCHED_DUCKLING', 33, 38.00),
(10, 2, 'HATCHED_DUCKLING', 38, 38.00),
(11, 2, 'HATCHED_DUCKLING', 46, 38.00),
(12, 2, 'HATCHED_DUCKLING', 48, 38.00),
(13, 2, 'PENOY_SALVAGE',    25, 14.00),
(14, 2, 'PENOY_SALVAGE',    20, 14.00),
(15, 2, 'PENOY_SALVAGE',    22, 14.00),
-- Parent 3 (batch_id = 3): 20 distinct orders
( 5, 3, 'HATCHED_DUCKLING', 33, 45.00),
( 6, 3, 'HATCHED_DUCKLING', 28, 45.00),
( 7, 3, 'HATCHED_DUCKLING', 43, 45.00),
( 8, 3, 'HATCHED_DUCKLING', 38, 45.00),
( 9, 3, 'HATCHED_DUCKLING', 36, 45.00),
(10, 3, 'HATCHED_DUCKLING', 40, 45.00),
(11, 3, 'HATCHED_DUCKLING', 34, 45.00),
(12, 3, 'HATCHED_DUCKLING', 38, 45.00),
(13, 3, 'HATCHED_DUCKLING', 32, 45.00),
(14, 3, 'HATCHED_DUCKLING', 28, 45.00),
(15, 3, 'HATCHED_DUCKLING', 42, 45.00),
(16, 3, 'HATCHED_DUCKLING', 44, 45.00),
( 1, 3, 'PENOY_SALVAGE',    14, 14.00),
( 2, 3, 'PENOY_SALVAGE',    12, 14.00),
( 3, 3, 'PENOY_SALVAGE',    16, 14.00),
( 4, 3, 'PENOY_SALVAGE',    15, 14.00),
(17, 3, 'PENOY_SALVAGE',    14, 14.00),
(18, 3, 'PENOY_SALVAGE',    12, 14.00),
(19, 3, 'PENOY_SALVAGE',    18, 14.00),
(20, 3, 'PENOY_SALVAGE',    15, 14.00),
-- Parent 4 (batch_id = 4): 18 distinct orders
(11, 4, 'HATCHED_DUCKLING', 40, 42.00),
(12, 4, 'HATCHED_DUCKLING', 45, 42.00),
(13, 4, 'HATCHED_DUCKLING', 50, 42.00),
(14, 4, 'HATCHED_DUCKLING', 42, 42.00),
(15, 4, 'HATCHED_DUCKLING', 38, 42.00),
(16, 4, 'HATCHED_DUCKLING', 46, 42.00),
(17, 4, 'HATCHED_DUCKLING', 44, 42.00),
(18, 4, 'HATCHED_DUCKLING', 48, 42.00),
(19, 4, 'HATCHED_DUCKLING', 40, 42.00),
(20, 4, 'HATCHED_DUCKLING', 42, 42.00),
( 7, 4, 'PENOY_SALVAGE',    12, 14.00),
( 8, 4, 'PENOY_SALVAGE',    10, 14.00),
( 3, 4, 'PENOY_SALVAGE',    12, 14.00),
( 4, 4, 'PENOY_SALVAGE',    10, 14.00),
( 5, 4, 'PENOY_SALVAGE',    11, 14.00),
( 6, 4, 'PENOY_SALVAGE',    10, 14.00),
(21, 4, 'PENOY_SALVAGE',    12, 14.00),
(22, 4, 'PENOY_SALVAGE',     8, 14.00),
-- Additional batch allocations (batches 5..15): 12 records
(13, 5, 'HATCHED_DUCKLING', 60, 45.00),
(14, 6, 'HATCHED_DUCKLING', 75, 42.00),
(15, 7, 'HATCHED_DUCKLING', 50, 38.00),
(16, 8, 'HATCHED_DUCKLING', 80, 42.00),
(17, 9, 'HATCHED_DUCKLING', 90, 45.00),
(18, 10, 'HATCHED_DUCKLING', 65, 38.00),
(19,11, 'PENOY_SALVAGE',    35, 14.00),
(20, 12, 'HATCHED_DUCKLING', 85, 42.00),
(21,13, 'PENOY_SALVAGE',    28, 14.00),
(21,14, 'PENOY_SALVAGE',    32, 14.00),
(22,15, 'PENOY_SALVAGE',    24, 14.00),
(22, 12, 'HATCHED_DUCKLING', 40, 42.00);

-- ----------------------------------------------------------------------------
-- 3D. HUMAN-IN-THE-LOOP QA OVERRIDES (Fires trg_egg_scans_after_update_override_audit!)
-- Appends 3 audit rows to audit_logs (22 + 3 = 25 rows)!
-- ----------------------------------------------------------------------------
UPDATE egg_scans
SET final_class     = 'INFERTILE',
    routing_action  = 'REJECT',
    is_overridden   = 1,
    overridden_by   = 4,
    override_reason = 'QA lamp review confirmed early blood ring & hairline crack.',
    overridden_at   = '2026-08-22 08:25:00'
WHERE scan_id = 18;

UPDATE egg_scans
SET final_class     = 'FERTILE',
    routing_action  = 'ACCEPT',
    is_overridden   = 1,
    overridden_by   = 4,
    override_reason = 'QA lamp review verified viable peripheral embryo behind thick shell.',
    overridden_at   = '2026-08-22 08:50:00'
WHERE scan_id = 19;

UPDATE egg_scans
SET final_class     = 'INFERTILE',
    routing_action  = 'REJECT',
    is_overridden   = 1,
    overridden_by   = 9,
    override_reason = 'Confirmed clear unfertilized Penoy yolk on manual candling bench.',
    overridden_at   = '2026-08-23 08:32:00'
WHERE scan_id = 29;


-- ============================================================================
-- SECTION 4: SQL VIEWS (7 VIEWS COMBINING 3 TO 5 RELATED TABLES)
-- Each view includes a filter or grouping clause.
-- ============================================================================

-- View 1 (3 Tables): Live Per-Session Scan & Latency Summary (includes 0-scan sessions; rounding after aggregation)
CREATE OR REPLACE VIEW vw_session_scan_totals AS
SELECT cs.session_id, cs.session_code, cs.batch_id, cs.started_at, ed.device_id, ed.device_code,
       COUNT(es.scan_id) AS total_scanned,
       COUNT(CASE WHEN es.final_class = 'FERTILE' THEN 1 END) AS fertile_count,
       COUNT(CASE WHEN es.final_class = 'INFERTILE' THEN 1 END) AS infertile_count,
       COUNT(CASE WHEN es.routing_action = 'MANUAL_REVIEW' THEN 1 END) AS manual_review_count,
       COUNT(CASE WHEN es.routing_action = 'REJECT' THEN 1 END) AS rejected_count,
       COALESCE(SUM(es.inference_ms), 0) AS total_inference_ms,
       COALESCE(ROUND(AVG(es.inference_ms), 2), 0) AS avg_inference_ms
FROM candling_sessions cs
JOIN edge_devices ed ON ed.device_id = cs.device_id
LEFT JOIN egg_scans es ON es.session_id = cs.session_id
GROUP BY cs.session_id, cs.session_code, cs.batch_id, cs.started_at, ed.device_id, ed.device_code;

-- View 2 (5 Tables): Batch Candling Fertility, Breed Baseline Variance & Hatch Yield
CREATE OR REPLACE VIEW vw_batch_candling_yield_summary AS
SELECT
    b.batch_id,
    b.batch_code,
    db.breed_name,
    bf.farm_name                AS supplier_farm,
    bf.municipality             AS farm_municipality,
    b.initial_egg_count,
    b.current_stage,
    b.status,
    COUNT(DISTINCT cs.session_id)                                     AS session_count,
    COUNT(es.scan_id)                                                 AS sampled_scans,
    SUM(CASE WHEN es.final_class = 'FERTILE'   THEN 1 ELSE 0 END)     AS fertile_scans,
    SUM(CASE WHEN es.final_class = 'INFERTILE' THEN 1 ELSE 0 END)     AS infertile_penoy_scans,
    ROUND(
        SUM(CASE WHEN es.final_class = 'FERTILE' THEN 1 ELSE 0 END) * 100.0
        / COUNT(es.scan_id), 2
    )                                                                 AS observed_fertility_pct,
    db.baseline_fertility_pct,
    b.hatched_count,
    ROUND(b.hatched_count * 100.0 / b.initial_egg_count, 2)           AS actual_hatchability_pct
FROM batches b
INNER JOIN duck_breeds db       ON db.breed_id   = b.breed_id
INNER JOIN breeder_farms bf     ON bf.farm_id    = b.farm_id
INNER JOIN candling_sessions cs ON cs.batch_id   = b.batch_id
INNER JOIN egg_scans es         ON es.session_id = cs.session_id
WHERE b.status IN ('INCUBATING', 'CANDLING_DUE', 'COMPLETED')
GROUP BY
    b.batch_id, b.batch_code, db.breed_name, bf.farm_name, bf.municipality,
    b.initial_egg_count, b.current_stage, b.status, db.baseline_fertility_pct, b.hatched_count
HAVING COUNT(es.scan_id) >= 1;

-- View 3 (5 Tables): Human-in-the-Loop QA Manual Review & Optical Anomaly Queue
CREATE OR REPLACE VIEW vw_manual_review_anomaly_queue AS
SELECT
    es.scan_id,
    es.scan_uuid,
    b.batch_code,
    cs.session_code,
    es.final_class,
    es.confidence               AS scan_confidence,
    es.routing_action,
    es.is_overridden,
    COUNT(sad.anomaly_type_id)  AS detected_marker_count,
    GROUP_CONCAT(cat.anomaly_code ORDER BY sad.detection_confidence DESC SEPARATOR ', ') AS anomaly_markers,
    MAX(sad.detection_confidence) AS peak_marker_confidence,
    es.scanned_at
FROM egg_scans es
INNER JOIN candling_sessions cs         ON cs.session_id       = es.session_id
INNER JOIN batches b                    ON b.batch_id          = cs.batch_id
LEFT JOIN scan_anomaly_detections sad   ON sad.scan_id         = es.scan_id
LEFT JOIN candling_anomaly_types cat    ON cat.anomaly_type_id = sad.anomaly_type_id
WHERE es.routing_action = 'MANUAL_REVIEW'
GROUP BY
    es.scan_id, es.scan_uuid, b.batch_code, cs.session_code,
    es.final_class, es.confidence, es.routing_action, es.is_overridden, es.scanned_at;

-- View 4 (5 Tables): Active Operator Shift Workload & Station Throughput
CREATE OR REPLACE VIEW vw_operator_shift_workload AS
SELECT
    u.user_id,
    u.employee_code,
    u.full_name                 AS staff_name,
    u.role                      AS account_role,
    COUNT(DISTINCT soa.session_id)         AS sessions_assigned,
    COUNT(DISTINCT ed.device_id)           AS distinct_stations_operated,
    SUM(soa.minutes_on_duty)               AS total_duty_minutes,
    SUM(COALESCE(scans.scan_count, 0))     AS cumulative_session_scans,
    ROUND(SUM(scans.total_ms) / NULLIF(SUM(scans.scan_count), 0), 2)     AS mean_station_latency_ms
FROM users u
INNER JOIN session_operator_assignments soa ON soa.user_id    = u.user_id
INNER JOIN candling_sessions cs ON cs.session_id = soa.session_id
INNER JOIN edge_devices ed ON ed.device_id = cs.device_id
LEFT JOIN (
    SELECT session_id, COUNT(*) AS scan_count, SUM(inference_ms) AS total_ms
    FROM egg_scans GROUP BY session_id
) scans ON scans.session_id = cs.session_id
WHERE u.is_active = 1
GROUP BY u.user_id, u.employee_code, u.full_name, u.role
HAVING COUNT(DISTINCT soa.session_id) >= 3;

-- View 5 (4 Tables): Accredited Breeder Farm Flock Quality Benchmark
CREATE OR REPLACE VIEW vw_breeder_farm_quality_benchmark AS
SELECT
    bf.farm_id,
    bf.farm_code,
    bf.farm_name,
    bf.municipality,
    COUNT(DISTINCT b.batch_id)             AS batches_supplied,
    COUNT(DISTINCT db.breed_id)            AS breeds_supplied,
    SUM(b.initial_egg_count)               AS total_eggs_set,
    SUM(b.hatched_count)                   AS total_ducklings_hatched,
    SUM(COALESCE(cs.run_count, 0))         AS candling_runs_logged,
    ROUND(AVG(db.baseline_fertility_pct), 2) AS target_breed_fertility_pct
FROM breeder_farms bf
INNER JOIN batches b            ON b.farm_id   = bf.farm_id
INNER JOIN duck_breeds db       ON db.breed_id = b.breed_id
LEFT JOIN (
    SELECT batch_id, COUNT(*) AS run_count FROM candling_sessions GROUP BY batch_id
) cs ON cs.batch_id = b.batch_id
WHERE bf.is_accredited = 1
GROUP BY bf.farm_id, bf.farm_code, bf.farm_name, bf.municipality
HAVING COUNT(DISTINCT b.batch_id) >= 2;

-- View 6 (4 Tables): Monthly Commercial Penoy Salvage & Duckling Sales Ledger
CREATE OR REPLACE VIEW vw_monthly_penoy_and_duckling_sales AS
SELECT
    DATE_FORMAT(ho.order_date, '%Y-%m')    AS sales_month,
    byr.buyer_code,
    byr.business_name,
    byr.buyer_type,
    COUNT(DISTINCT ho.order_id)            AS order_count,
    COUNT(DISTINCT b.batch_id)             AS source_batches_count,
    SUM(CASE WHEN boa.product_type = 'PENOY_SALVAGE'    THEN boa.quantity ELSE 0 END) AS penoy_units_sold,
    SUM(CASE WHEN boa.product_type = 'HATCHED_DUCKLING' THEN boa.quantity ELSE 0 END) AS duckling_units_sold,
    ROUND(SUM(boa.quantity * boa.unit_price_php), 2)                                  AS gross_revenue_php
FROM buyers byr
INNER JOIN harvest_orders ho           ON ho.buyer_id = byr.buyer_id
INNER JOIN batch_order_allocations boa ON boa.order_id = ho.order_id
INNER JOIN batches b                   ON b.batch_id   = boa.batch_id
WHERE ho.order_status IN ('APPROVED', 'RELEASED')
GROUP BY DATE_FORMAT(ho.order_date, '%Y-%m'), byr.buyer_code, byr.business_name, byr.buyer_type
HAVING SUM(boa.quantity * boa.unit_price_php) > 0.00;

-- View 7 (4 Tables): Edge Optical Sorting Station Inference & Hardware Efficiency
CREATE OR REPLACE VIEW vw_station_hardware_latency_audit AS
SELECT
    ed.device_id,
    ed.device_code,
    ed.device_name,
    ed.hardware_platform,
    ed.onnx_model_version,
    ed.status                              AS current_status,
    COUNT(DISTINCT cs.session_id)          AS sessions_hosted,
    COUNT(DISTINCT b.batch_id)             AS batches_processed,
    COUNT(es.scan_id)                      AS total_audited_scans,
    ROUND(AVG(es.inference_ms), 2)         AS avg_inference_ms,
    MIN(es.inference_ms)                   AS min_inference_ms,
    MAX(es.inference_ms)                   AS max_inference_ms,
    ROUND(AVG(es.confidence) * 100.0, 2)   AS avg_confidence_pct
FROM edge_devices ed
INNER JOIN candling_sessions cs ON cs.device_id  = ed.device_id
INNER JOIN batches b            ON b.batch_id    = cs.batch_id
INNER JOIN egg_scans es         ON es.session_id = cs.session_id
WHERE ed.status <> 'ERROR'
GROUP BY
    ed.device_id, ed.device_code, ed.device_name,
    ed.hardware_platform, ed.onnx_model_version, ed.status
HAVING COUNT(es.scan_id) >= 2;


-- ============================================================================
-- SECTION 5: STORED PROCEDURES (8 AGGREGATE PROCEDURES WITH DYNAMIC INPUTS)
-- Uses SUM(), COUNT(), AVG(), MAX(), MIN() + Dates, Keywords, AND/OR/NOT logic
-- ============================================================================

DELIMITER $$

-- Procedure 1: Total Hatchery Sales Revenue & Order Metrics for a Date Period
CREATE PROCEDURE sp_get_revenue_by_period(
    IN p_start_date     DATE,
    IN p_end_date       DATE,
    IN p_product_type   VARCHAR(32),   -- 'ALL', 'PENOY_SALVAGE', or 'HATCHED_DUCKLING'
    IN p_exclude_unpaid TINYINT(1)     -- 1 = exclude UNPAID orders (NOT logic), 0 = include all
)
BEGIN
    SELECT
        boa.product_type,
        COUNT(DISTINCT ho.order_id)                      AS total_orders,
        SUM(boa.quantity)                                AS total_units_sold,
        ROUND(SUM(boa.quantity * boa.unit_price_php), 2) AS total_revenue_php,
        ROUND(AVG(boa.quantity * boa.unit_price_php), 2) AS avg_allocation_value_php,
        MIN(boa.unit_price_php)                          AS min_unit_price_php,
        MAX(boa.unit_price_php)                          AS max_unit_price_php
    FROM harvest_orders ho
    INNER JOIN batch_order_allocations boa ON boa.order_id = ho.order_id
    WHERE DATE(ho.order_date) BETWEEN p_start_date AND p_end_date
      AND ho.order_status IN ('APPROVED', 'RELEASED')
      AND (p_product_type = 'ALL' OR boa.product_type = p_product_type)
      AND NOT (p_exclude_unpaid = 1 AND ho.payment_status = 'UNPAID')
    GROUP BY boa.product_type
    ORDER BY total_revenue_php DESC;
END$$

-- Procedure 2: Batch Candling Fertility, Vascular Index & Inference Bounds Search
CREATE PROCEDURE sp_get_batch_candling_diagnostics(
    IN p_batch_keyword  VARCHAR(64),
    IN p_min_confidence DECIMAL(5,4)
)
BEGIN
    SELECT
        b.batch_code,
        db.breed_name,
        COUNT(es.scan_id)                                             AS matching_scans,
        SUM(CASE WHEN es.final_class = 'FERTILE'   THEN 1 ELSE 0 END) AS fertile_count,
        SUM(CASE WHEN es.final_class = 'INFERTILE' THEN 1 ELSE 0 END) AS infertile_count,
        ROUND(AVG(es.confidence) * 100.0, 2)                          AS avg_confidence_pct,
        ROUND(AVG(es.vascular_index), 3)                              AS avg_vascular_index,
        MIN(es.inference_ms)                                          AS fastest_inference_ms,
        MAX(es.inference_ms)                                          AS slowest_inference_ms
    FROM batches b
    INNER JOIN duck_breeds db       ON db.breed_id   = b.breed_id
    INNER JOIN candling_sessions cs ON cs.batch_id   = b.batch_id
    INNER JOIN egg_scans es         ON es.session_id = cs.session_id
    WHERE (b.batch_code LIKE CONCAT('%', p_batch_keyword, '%')
           OR db.breed_code LIKE CONCAT('%', p_batch_keyword, '%'))
      AND es.confidence >= p_min_confidence
    GROUP BY b.batch_id, b.batch_code, db.breed_name
    ORDER BY matching_scans DESC, b.batch_code ASC;
END$$

-- Procedure 3: Operator Productivity & Duty Hours within a Date Range
CREATE PROCEDURE sp_get_operator_workload_summary(
    IN p_role_filter   VARCHAR(32),   -- 'ALL' or specific role ('OPERATOR', 'QA_INSPECTOR', etc.)
    IN p_start_date    DATE,
    IN p_end_date      DATE,
    IN p_min_sessions  INT
)
BEGIN
    SELECT
        u.employee_code,
        u.full_name,
        u.role,
        COUNT(soa.session_id)              AS sessions_worked,
        SUM(soa.minutes_on_duty)           AS total_minutes_on_duty,
        ROUND(AVG(soa.minutes_on_duty), 1) AS avg_minutes_per_session,
        MIN(DATE(cs.started_at))           AS first_session_date,
        MAX(DATE(cs.started_at))           AS latest_session_date,
        SUM(cs.total_scanned)              AS total_scans_in_assigned_runs
    FROM users u
    INNER JOIN session_operator_assignments soa ON soa.user_id   = u.user_id
    INNER JOIN vw_session_scan_totals cs             ON cs.session_id = soa.session_id
    WHERE DATE(cs.started_at) BETWEEN p_start_date AND p_end_date
      AND (p_role_filter = 'ALL' OR u.role = p_role_filter)
      AND NOT (u.is_active = 0)
    GROUP BY u.user_id, u.employee_code, u.full_name, u.role
    HAVING COUNT(soa.session_id) >= p_min_sessions
    ORDER BY sessions_worked DESC, total_minutes_on_duty DESC;
END$$

-- Procedure 4: Breeder Farm Yield & Hatchability Ranking by Municipality / Breed
CREATE PROCEDURE sp_get_breeder_farm_yield_report(
    IN p_municipality_keyword VARCHAR(80),
    IN p_breed_code           VARCHAR(24),  -- 'ALL' or specific breed_code
    IN p_only_completed       TINYINT(1)    -- 1 = completed batches only, 0 = all non-archived
)
BEGIN
    SELECT
        bf.farm_code,
        bf.farm_name,
        bf.municipality,
        COUNT(b.batch_id)                                         AS total_batches,
        SUM(b.initial_egg_count)                                  AS total_eggs_supplied,
        SUM(b.hatched_count)                                      AS total_hatched_ducklings,
        MIN(b.initial_egg_count)                                  AS smallest_batch_eggs,
        MAX(b.initial_egg_count)                                  AS largest_batch_eggs,
        ROUND(AVG(
            CASE WHEN b.status = 'COMPLETED'
                 THEN (b.hatched_count * 100.0 / b.initial_egg_count)
                 ELSE NULL END
        ), 2)                                                     AS avg_completed_hatchability_pct
    FROM breeder_farms bf
    INNER JOIN batches b      ON b.farm_id   = bf.farm_id
    INNER JOIN duck_breeds db ON db.breed_id = b.breed_id
    WHERE bf.municipality LIKE CONCAT('%', p_municipality_keyword, '%')
      AND (p_breed_code = 'ALL' OR db.breed_code = p_breed_code)
      AND ((p_only_completed = 1 AND b.status = 'COMPLETED')
           OR (p_only_completed = 0 AND NOT (b.status = 'ARCHIVED')))
    GROUP BY bf.farm_id, bf.farm_code, bf.farm_name, bf.municipality
    ORDER BY total_eggs_supplied DESC;
END$$

-- Procedure 5: Edge Station ONNX Inference Latency & Confidence Health Check
CREATE PROCEDURE sp_get_device_inference_performance(
    IN p_device_status  VARCHAR(20),    -- 'ALL' or 'ONLINE', 'SCANNING', 'OFFLINE'
    IN p_max_latency_ms DECIMAL(6,2)
)
BEGIN
    SELECT
        ed.device_code,
        ed.device_name,
        ed.hardware_platform,
        ed.onnx_model_version,
        ed.status,
        COUNT(DISTINCT cs.session_id)        AS total_sessions,
        COUNT(es.scan_id)                    AS total_scans,
        ROUND(AVG(es.inference_ms), 2)       AS avg_latency_ms,
        MIN(es.inference_ms)                 AS min_latency_ms,
        MAX(es.inference_ms)                 AS max_latency_ms,
        ROUND(AVG(es.confidence) * 100.0, 2) AS avg_confidence_pct
    FROM edge_devices ed
    INNER JOIN candling_sessions cs ON cs.device_id  = ed.device_id
    INNER JOIN egg_scans es         ON es.session_id = cs.session_id
    WHERE (p_device_status = 'ALL' OR ed.status = p_device_status)
    GROUP BY ed.device_id, ed.device_code, ed.device_name, ed.hardware_platform, ed.onnx_model_version, ed.status
    HAVING AVG(es.inference_ms) <= p_max_latency_ms
    ORDER BY avg_latency_ms ASC;
END$$

-- Procedure 6: Candling Optical Anomaly Frequency & Confidence Breakdown
CREATE PROCEDURE sp_get_anomaly_frequency_analysis(
    IN p_category_filter VARCHAR(32),   -- 'ALL' or biological_category
    IN p_high_or_med_only TINYINT(1),   -- 1 = MEDIUM/HIGH severity only, 0 = all severities
    IN p_start_date      DATE,
    IN p_end_date        DATE
)
BEGIN
    SELECT
        cat.anomaly_code,
        cat.anomaly_name,
        cat.biological_category,
        cat.severity,
        COUNT(sad.scan_id)                                AS occurrence_count,
        ROUND(AVG(sad.detection_confidence) * 100.0, 2)   AS avg_detection_conf_pct,
        MIN(sad.detection_confidence)                     AS min_detection_conf,
        MAX(sad.detection_confidence)                     AS max_detection_conf
    FROM candling_anomaly_types cat
    INNER JOIN scan_anomaly_detections sad ON sad.anomaly_type_id = cat.anomaly_type_id
    INNER JOIN egg_scans es                ON es.scan_id          = sad.scan_id
    WHERE DATE(es.scanned_at) BETWEEN p_start_date AND p_end_date
      AND (p_category_filter = 'ALL' OR cat.biological_category = p_category_filter)
      AND (p_high_or_med_only = 0 OR cat.severity IN ('MEDIUM', 'HIGH'))
    GROUP BY cat.anomaly_type_id, cat.anomaly_code, cat.anomaly_name, cat.biological_category, cat.severity
    ORDER BY occurrence_count DESC;
END$$

-- Procedure 7: User Registration & Security Audit Activity Summary by Date Window
CREATE PROCEDURE sp_get_user_registration_and_audit_summary(
    IN p_reg_start_date DATE,
    IN p_reg_end_date   DATE,
    IN p_action_keyword VARCHAR(64)
)
BEGIN
    SELECT
        u.role,
        COUNT(DISTINCT u.user_id)                           AS users_registered_in_window,
        COUNT(DISTINCT CASE WHEN u.is_active = 1 THEN u.user_id END)    AS active_user_records,
        COUNT(al.log_id)                                    AS matching_audit_events,
        MIN(u.registered_at)                                AS earliest_registration,
        MAX(al.logged_at)                                   AS latest_audit_timestamp
    FROM users u
    LEFT JOIN audit_logs al
           ON al.user_id = u.user_id
          AND al.action_code LIKE CONCAT('%', p_action_keyword, '%')
    WHERE DATE(u.registered_at) BETWEEN p_reg_start_date AND p_reg_end_date
    GROUP BY u.role
    ORDER BY users_registered_in_window DESC, matching_audit_events DESC;
END$$

-- Procedure 8: Day-10 Penoy Salvage & Incubator Thermal Electricity Savings ROI
CREATE PROCEDURE sp_get_economic_penoy_energy_roi(
    IN p_breed_code           VARCHAR(24),   -- 'ALL' or breed_code
    IN p_electricity_rate_php DECIMAL(6,2)   -- e.g. 12.50 PHP per kWh
)
BEGIN
    SELECT
        db.breed_code,
        db.breed_name,
        COUNT(DISTINCT b.batch_id)                                                   AS evaluated_batches,
        SUM(COALESCE(cs.rejected_count, 0))                                                      AS culled_penoy_eggs,
        SUM(b.hatched_count)                                                         AS hatched_ducklings,
        ROUND(SUM(COALESCE(cs.rejected_count, 0) * db.penoy_unit_price_php), 2)                  AS penoy_salvage_value_php,
        ROUND(SUM(COALESCE(cs.rejected_count, 0) * db.kwh_saved_per_culled_egg * p_electricity_rate_php), 2) AS electricity_saved_php,
        ROUND(SUM(b.hatched_count * db.duckling_unit_price_php), 2)                  AS duckling_gross_value_php,
        ROUND(
            SUM(COALESCE(cs.rejected_count, 0) * db.penoy_unit_price_php)
            + SUM(COALESCE(cs.rejected_count, 0) * db.kwh_saved_per_culled_egg * p_electricity_rate_php)
            + SUM(b.hatched_count * db.duckling_unit_price_php), 2
        )                                                                            AS total_economic_yield_php
    FROM duck_breeds db
    INNER JOIN batches b            ON b.breed_id = db.breed_id
    LEFT JOIN (
        SELECT batch_id, SUM(rejected_count) AS rejected_count
        FROM vw_session_scan_totals GROUP BY batch_id
    ) cs ON cs.batch_id = b.batch_id
    WHERE (p_breed_code = 'ALL' OR db.breed_code = p_breed_code)
      AND NOT (b.status = 'ARCHIVED')
    GROUP BY db.breed_id, db.breed_code, db.breed_name
    ORDER BY total_economic_yield_php DESC;
END$$

DELIMITER ;

# OvaLens Hatchery DBMS — Complete Database Object Documentation

**Course**: Database Management Systems (Final Output: Capstone Project Database Implementation)  
**Institution**: Foundation University — Dumaguete City  
**Database Name**: `ovalens_hatchery_db`  
**Target RDBMS**: MariaDB 10.4.32 (XAMPP) / MySQL 8.0+ (`InnoDB`, `utf8mb4_unicode_ci`)  
**Source Script**: [`ovalens_dbms_complete_mysql.sql`](ovalens_dbms_complete_mysql.sql)  
**ERD Artifacts**: [`ovalens_dbms_erd.pdf`](../diagrams/database_erds/ovalens_dbms_erd.pdf) · [`ovalens_dbms_3nf.dbml`](../diagrams/database_erds/ovalens_dbms_3nf.dbml)  

---

## 1. Rubric Compliance Overview

| Course Requirement | Implementation in `ovalens_hatchery_db` |
| :--- | :--- |
| **1. Relational Design & 3NF** | 15 normalized 3NF tables (`InnoDB`), 17 foreign keys, named `UNIQUE` and `CHECK` constraints, strict SQL mode (`STRICT_TRANS_TABLES,ONLY_FULL_GROUP_BY,NO_ENGINE_SUBSTITUTION`). |
| **2. Entity-Relationship Diagram** | Complete 3-page ERD ([`ovalens_dbms_erd.pdf`](../diagrams/database_erds/ovalens_dbms_erd.pdf)) + editable DBML ([`ovalens_dbms_3nf.dbml`](../diagrams/database_erds/ovalens_dbms_3nf.dbml)) + Mermaid ERD ([`README_STUDY_GUIDE.md`](README_STUDY_GUIDE.md)) showing all 15 tables, attributes, keys, and `1` / `0..1` / `0..*` cardinalities. |
| **3. Record Counts** | **7 Parent tables (5–50 rule):** `users` (12), `duck_breeds` (7), `breeder_farms` (8), `incubators` (10), `edge_devices` (6), `candling_anomaly_types` (8), `buyers` (10).<br>**5 Child tables (20–30 rule):** `batches` (24), `candling_sessions` (25), `egg_scans` (30), `harvest_orders` (22), `audit_logs` (25 = 22 seed + 3 trigger-logged overrides). |
| **4. Associative (M:N) Tables** | 3 composite-PK junction tables, each satisfying exact parent 1–4 link counts (`1→15`, `2→10`, `3→20`, `4→18`): `session_operator_assignments` (81 rows), `scan_anomaly_detections` (79 rows), `batch_order_allocations` (75 rows). |
| **5. Views (≥ 5, 3–5 tables)** | **7 SQL views** joining 3–5 tables each with `GROUP BY`, `WHERE`, and/or `HAVING` clauses. |
| **6. Stored Procedures (5–10)** | **8 parameterized stored procedures** combining `SUM()`, `COUNT()`, `AVG()`, `MIN()`, `MAX()` with date, keyword, threshold, and `AND`/`OR`/`NOT` filters. |
| **7. Triggers (5–10, BEFORE/AFTER)** | **7 triggers** covering `BEFORE INSERT`, `BEFORE UPDATE`, `AFTER UPDATE`, and `BEFORE DELETE` for input validation, auto-scheduling, safety routing, audit logging, and deletion protection. |

---

## 2. Tables Data Dictionary (15 Normalized 3NF Tables)

### 2.1 Independent / Parent Tables (7 Tables)

#### 1. `users` (12 rows)
Stores hatchery personnel accounts across operator, QA inspector, manager, and administrator roles.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `user_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate user identifier. |
| `employee_code` | `VARCHAR(20)` | No | — | `UNIQUE (uk_users_employee_code)` | Institutional staff code (e.g., `EMP-2026-001`); uppercased by trigger. |
| `email` | `VARCHAR(255)` | No | — | `UNIQUE (uk_users_email)` | Staff email; lowercased and validated by trigger. |
| `password_hash` | `VARCHAR(255)` | No | — | — | Bcrypt password hash. |
| `full_name` | `VARCHAR(128)` | No | — | — | Full display name (minimum 3 characters enforced by trigger). |
| `role` | `ENUM('ADMIN','MANAGER','OPERATOR','QA_INSPECTOR')` | No | `'OPERATOR'` | — | Hatchery access & workflow role. |
| `is_active` | `TINYINT(1)` | No | `1` | `CHECK (is_active IN (0, 1))` | Active account flag (`1` = active, `0` = deactivated). |
| `registered_at` | `DATETIME` | No | `CURRENT_TIMESTAMP` | — | Account registration timestamp. |
| `updated_at` | `DATETIME` | No | `CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | — | Last profile modification timestamp. |

---

#### 2. `duck_breeds` (7 rows)
Reference catalog of biological incubation parameters, fertility/viability baselines, and PHP economic unit rates per duck breed.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `breed_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate breed identifier. |
| `breed_code` | `VARCHAR(24)` | No | — | `UNIQUE (uk_duck_breeds_code)` | Short breed code (e.g., `KAYUMANGGI`, `ITIM`, `KHAKI`). |
| `breed_name` | `VARCHAR(80)` | No | — | `UNIQUE (uk_duck_breeds_name)` | Official breed name (e.g., `IP-Kayumanggi`). |
| `incubation_days` | `TINYINT UNSIGNED` | No | `28` | `CHECK (incubation_days BETWEEN 21 AND 40)` | Full incubation cycle length in days. |
| `baseline_fertility_pct` | `DECIMAL(5,2)` | No | — | `CHECK (baseline_fertility_pct BETWEEN 0.00 AND 100.00)` | Expected Day-10 fertility baseline (%). |
| `post_day10_viability_pct` | `DECIMAL(5,2)` | No | — | `CHECK (post_day10_viability_pct BETWEEN 0.00 AND 100.00)` | Expected Day-10 to hatch survival rate (%). |
| `penoy_unit_price_php` | `DECIMAL(8,2)` | No | `14.00` | `CHECK (penoy_unit_price_php > 0.00)` | Day-10 infertile *Penoy* salvage price (PHP). |
| `duckling_unit_price_php` | `DECIMAL(8,2)` | No | `40.00` | `CHECK (duckling_unit_price_php > 0.00)` | Day-old hatched duckling unit price (PHP). |
| `kwh_saved_per_culled_egg` | `DECIMAL(6,4)` | No | `0.2000` | `CHECK (kwh_saved_per_culled_egg >= 0.0000)` | Estimated incubator kWh saved per Day-10 culled egg. |

---

#### 3. `breeder_farms` (8 rows)
Source breeder farms in Negros Oriental supplying duck egg batches.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `farm_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate farm identifier. |
| `farm_code` | `VARCHAR(24)` | No | — | `UNIQUE (uk_breeder_farms_code)` | Short supplier code (e.g., `FARM-BYW-01`). |
| `farm_name` | `VARCHAR(128)` | No | — | `UNIQUE (uk_breeder_farms_name)` | Registered breeder farm name. |
| `municipality` | `VARCHAR(80)` | No | — | — | Municipality or city in Negros Oriental. |
| `contact_person` | `VARCHAR(100)` | No | — | — | Farm owner or coordinator name. |
| `contact_phone` | `VARCHAR(25)` | No | — | — | Contact mobile number. |
| `flock_size` | `INT UNSIGNED` | No | — | `CHECK (flock_size > 0)` | Active laying flock headcount. |
| `is_accredited` | `TINYINT(1)` | No | `1` | `CHECK (is_accredited IN (0, 1))` | Hatchery accreditation flag (`1` = accredited). |

---

#### 4. `incubators` (10 rows)
Thermal setter, hatcher, and combo incubation cabinets.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `incubator_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate incubator identifier. |
| `incubator_code` | `VARCHAR(24)` | No | — | `UNIQUE (uk_incubators_code)` | Equipment code (e.g., `INC-SET-A1`). |
| `incubator_name` | `VARCHAR(100)` | No | — | — | Human-readable cabinet label. |
| `unit_type` | `ENUM('SETTER','HATCHER','COMBO')` | No | `'SETTER'` | — | Functional cabinet role. |
| `egg_capacity` | `INT UNSIGNED` | No | — | `CHECK (egg_capacity BETWEEN 100 AND 20000)` | Maximum egg capacity. |
| `rated_power_watts` | `INT UNSIGNED` | No | — | `CHECK (rated_power_watts > 0)` | Rated electrical power draw (W). |
| `target_temp_c` | `DECIMAL(4,2)` | No | `37.50` | `CHECK (target_temp_c BETWEEN 35.00 AND 39.50)` | Target incubation temperature (°C). |
| `target_humidity_pct` | `DECIMAL(5,2)` | No | `60.00` | `CHECK (target_humidity_pct BETWEEN 40.00 AND 90.00)` | Target relative humidity (%). |
| `operational_status` | `ENUM('ACTIVE','MAINTENANCE','STANDBY')` | No | `'ACTIVE'` | — | Current equipment status. |

---

#### 5. `edge_devices` (6 rows)
Edge CV optical candling and conveyor sorting stations.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `device_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate station identifier. |
| `device_code` | `VARCHAR(32)` | No | — | `UNIQUE (uk_edge_devices_code)` | Station identifier (e.g., `STATION-01-RP5`). |
| `device_name` | `VARCHAR(128)` | No | — | — | Descriptive station label. |
| `ip_address` | `VARCHAR(45)` | Yes | `NULL` | `UNIQUE (uk_edge_devices_ip)` | Local LAN IPv4/IPv6 address. |
| `hardware_platform` | `VARCHAR(64)` | No | `'Raspberry Pi 5 (8GB)'` | — | Edge compute host descriptor. |
| `onnx_model_version` | `VARCHAR(64)` | No | `'yolov8n-fp16-v3.0'` | — | Deployed YOLOv8 ONNX model tag. |
| `status` | `ENUM('ONLINE','OFFLINE','SCANNING','ERROR')` | No | `'OFFLINE'` | — | Live station status. |
| `conveyor_speed_cm_s` | `DECIMAL(5,2)` | No | `10.00` | `CHECK (conveyor_speed_cm_s > 0.00)` | Belt linear speed (cm/s). |
| `conveyor_dist_cm` | `DECIMAL(5,2)` | No | `25.00` | `CHECK (conveyor_dist_cm > 0.00)` | Camera-to-diverter travel distance (cm). |
| `servo_pulse_ms` | `INT UNSIGNED` | No | `250` | `CHECK (servo_pulse_ms BETWEEN 50 AND 2000)` | Diverter actuation pulse duration (ms). |
| `sort_confidence` | `DECIMAL(5,4)` | No | `0.7000` | `CHECK (sort_confidence BETWEEN 0.7000 AND 1.0000)` | Station minimum confidence floor for automatic sorting. |
| `last_heartbeat` | `DATETIME` | Yes | `NULL` | — | Timestamp of last telemetry heartbeat. |

---

#### 6. `candling_anomaly_types` (8 rows)
Standardized optical and morphological markers detected during Day-10 candling.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `anomaly_type_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate marker identifier. |
| `anomaly_code` | `VARCHAR(32)` | No | — | `UNIQUE (uk_anomaly_types_code)` | Short marker code (e.g., `VASCULAR_WEB`, `BLOOD_RING`). |
| `anomaly_name` | `VARCHAR(100)` | No | — | `UNIQUE (uk_anomaly_types_name)` | Descriptive marker name. |
| `biological_category` | `ENUM('VIABLE_MARKER','INFERTILE_MARKER','EMBRYO_MORTALITY','SHELL_DEFECT','OPTICAL_AMBIGUITY')` | No | — | — | Biological or optical classification group. |
| `severity` | `ENUM('NONE','LOW','MEDIUM','HIGH')` | No | — | — | Risk/severity tier. |
| `recommended_routing` | `ENUM('ACCEPT','REJECT','MANUAL_REVIEW')` | No | — | — | Recommended sorting action for this marker. |
| `description` | `VARCHAR(255)` | No | — | — | Detailed visual description. |

---

#### 7. `buyers` (10 rows)
Commercial buyers of Day-10 *Penoy* salvage eggs and Day-28 hatched ducklings.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `buyer_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate buyer identifier. |
| `buyer_code` | `VARCHAR(24)` | No | — | `UNIQUE (uk_buyers_code)` | Short customer code (e.g., `BUY-DGT-01`). |
| `business_name` | `VARCHAR(128)` | No | — | `UNIQUE (uk_buyers_name)` | Registered business or partner name. |
| `buyer_type` | `ENUM('PENOY_WHOLESALER','POULTRY_RAISER','BALUT_PROCESSOR','RESEARCH_PARTNER')` | No | — | — | Customer segment. |
| `municipality` | `VARCHAR(80)` | No | — | — | Municipality or city. |
| `contact_person` | `VARCHAR(100)` | No | — | — | Primary representative. |
| `contact_phone` | `VARCHAR(25)` | No | — | — | Contact number. |

---

### 2.2 Dependent / Child Tables (5 Tables)

#### 8. `batches` (24 rows)
28-day incubation batches linking breed, source breeder farm, incubator cabinet, and creating staff member.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `batch_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate batch identifier. |
| `batch_code` | `VARCHAR(32)` | No | — | `UNIQUE (uk_batches_code)` | Business batch code (e.g., `BATCH-2026-06-KAY-01`). |
| `breed_id` | `INT UNSIGNED` | No | — | `FK (fk_batches_breed) → duck_breeds(breed_id) ON DELETE RESTRICT ON UPDATE CASCADE` | Target breed (`1`–`3` *Itik Pinas* in active batches). |
| `farm_id` | `INT UNSIGNED` | No | — | `FK (fk_batches_farm) → breeder_farms(farm_id) ON DELETE RESTRICT ON UPDATE CASCADE` | Source breeder farm. |
| `incubator_id` | `INT UNSIGNED` | No | — | `FK (fk_batches_incubator) → incubators(incubator_id) ON DELETE RESTRICT ON UPDATE CASCADE` | Assigned setter/combo cabinet. |
| `created_by` | `INT UNSIGNED` | Yes | `NULL` | `FK (fk_batches_creator) → users(user_id) ON DELETE SET NULL ON UPDATE CASCADE` | Staff member who registered the batch. |
| `initial_egg_count` | `INT UNSIGNED` | No | — | `CHECK (initial_egg_count > 0)` | Total eggs loaded at Day 0. |
| `set_date` | `DATETIME` | No | — | `INDEX (idx_batches_set_date)` | Incubation start timestamp. |
| `target_hatch_date` | `DATETIME` | No | — | `CHECK (target_hatch_date >= set_date)` | Expected hatch date (auto-computed by `BEFORE INSERT` trigger if `<= set_date`). |
| `current_stage` | `ENUM('SETTING','DAY_10','HATCHED','COMPLETED')` | No | `'SETTING'` | `INDEX (idx_batches_status_stage)` | Current lifecycle stage. |
| `status` | `ENUM('INCUBATING','CANDLING_DUE','COMPLETED','ARCHIVED')` | No | `'INCUBATING'` | `INDEX (idx_batches_status_stage)` | Operational batch status. |
| `hatched_count` | `INT UNSIGNED` | No | `0` | `CHECK (hatched_count + unhatched_count <= initial_egg_count)` | Confirmed live ducklings hatched. |
| `unhatched_count` | `INT UNSIGNED` | No | `0` | `CHECK (hatched_count + unhatched_count <= initial_egg_count)` | Non-hatched/culled eggs accounted at completion. |
| `notes` | `VARCHAR(255)` | Yes | `NULL` | — | Hatchery notes. |
| `created_at` | `DATETIME` | No | `CURRENT_TIMESTAMP` | — | Row creation timestamp. |

---

#### 9. `candling_sessions` (25 rows)
Day-10 optical candling runs executed on a specific batch and edge sorting station. Summary scan counts and average latency are derived dynamically by `vw_session_scan_totals` to preserve 3NF.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `session_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate session identifier. |
| `session_code` | `VARCHAR(32)` | No | — | `UNIQUE (uk_candling_sessions_code)` | Session identifier (e.g., `SESS-2026-001`). |
| `batch_id` | `INT UNSIGNED` | No | — | `FK (fk_sessions_batch) → batches(batch_id) ON DELETE RESTRICT ON UPDATE CASCADE`, `INDEX (idx_sessions_batch)` | Candled incubation batch. |
| `device_id` | `INT UNSIGNED` | No | — | `FK (fk_sessions_device) → edge_devices(device_id) ON DELETE RESTRICT ON UPDATE CASCADE` | Sorting station used. |
| `candling_stage` | `ENUM('DAY_10')` | No | `'DAY_10'` | — | Fixed Day-10 candling checkpoint. |
| `started_at` | `DATETIME` | No | — | `INDEX (idx_sessions_started_at)` | Session start timestamp (validated as Day 10 by trigger). |
| `ended_at` | `DATETIME` | Yes | `NULL` | `CHECK (ended_at IS NULL OR ended_at >= started_at)` | Session completion timestamp (`NULL` if active). |

---

#### 10. `egg_scans` (30 rows)
Individual egg candling inspections normalized to 3NF (references `candling_sessions` only, eliminating transitive `batch_id` dependency).

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `scan_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate scan identifier. |
| `scan_uuid` | `CHAR(36)` | No | — | `UNIQUE (uk_egg_scans_uuid)` | Edge-generated idempotency UUID. |
| `session_id` | `INT UNSIGNED` | No | — | `FK (fk_scans_session) → candling_sessions(session_id) ON DELETE CASCADE ON UPDATE CASCADE`, `UNIQUE (session_id, sequence_number)` | Parent candling session. |
| `sequence_number` | `INT UNSIGNED` | No | — | `UNIQUE (session_id, sequence_number)`, `CHECK (sequence_number >= 1)` | 1-based egg index within the session. |
| `cradle_index` | `INT UNSIGNED` | No | — | `CHECK (cradle_index >= 1)` | Physical conveyor cradle index. |
| `final_class` | `ENUM('FERTILE','INFERTILE')` | No | — | `INDEX (idx_scans_class_conf)` | Strict 2-class biological fertility result. |
| `confidence` | `DECIMAL(5,4)` | No | — | `CHECK (confidence BETWEEN 0.0000 AND 1.0000)`, `INDEX (idx_scans_class_conf)` | Model classification confidence score. |
| `inference_ms` | `INT UNSIGNED` | No | — | — | ONNX inference latency (ms). |
| `routing_action` | `ENUM('ACCEPT','REJECT','MANUAL_REVIEW')` | No | — | `INDEX (idx_scans_routing)` | Sorting actuator decision (`MANUAL_REVIEW` enforced below station threshold). |
| `aspect_ratio` | `DECIMAL(4,2)` | Yes | `NULL` | `CHECK (aspect_ratio IS NULL OR aspect_ratio BETWEEN 0.40 AND 1.50)` | Egg contour aspect ratio. |
| `vascular_index` | `DECIMAL(5,3)` | Yes | `NULL` | `CHECK (vascular_index IS NULL OR vascular_index BETWEEN 0.000 AND 1.000)` | Normalized blood-vessel density metric. |
| `image_url` | `VARCHAR(255)` | Yes | `NULL` | — | Stored candling frame path. |
| `is_overridden` | `TINYINT(1)` | No | `0` | `CHECK (is_overridden IN (0, 1))` | Human-in-the-loop override flag. |
| `overridden_by` | `INT UNSIGNED` | Yes | `NULL` | `FK (fk_scans_overridden_by) → users(user_id) ON DELETE SET NULL ON UPDATE CASCADE` | QA staff member who overrode the result. |
| `override_reason` | `VARCHAR(255)` | Yes | `NULL` | — | Justification for QA override. |
| `overridden_at` | `DATETIME` | Yes | `NULL` | — | Override timestamp. |
| `scanned_at` | `DATETIME` | No | — | `INDEX (idx_scans_scanned_at)` | Edge frame capture timestamp. |

---

#### 11. `harvest_orders` (22 rows)
Commercial orders placed by buyers for Day-10 *Penoy* salvage eggs and Day-28 hatched ducklings.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `order_id` | `INT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate order identifier. |
| `order_number` | `VARCHAR(32)` | No | — | `UNIQUE (uk_harvest_orders_num)` | Commercial order reference (e.g., `ORD-2026-001`). |
| `buyer_id` | `INT UNSIGNED` | No | — | `FK (fk_orders_buyer) → buyers(buyer_id) ON DELETE RESTRICT ON UPDATE CASCADE` | Purchasing buyer. |
| `approved_by` | `INT UNSIGNED` | Yes | `NULL` | `FK (fk_orders_approver) → users(user_id) ON DELETE SET NULL ON UPDATE CASCADE` | Approving manager/admin. |
| `order_date` | `DATETIME` | No | — | `INDEX (idx_orders_date_status)` | Order placement timestamp. |
| `order_status` | `ENUM('PENDING','APPROVED','RELEASED','CANCELLED')` | No | `'PENDING'` | `INDEX (idx_orders_date_status)` | Fulfillment workflow state. |
| `payment_status` | `ENUM('UNPAID','PARTIAL','PAID')` | No | `'UNPAID'` | — | Payment settlement status. |
| `remarks` | `VARCHAR(255)` | Yes | `NULL` | — | Order notes. |

---

#### 12. `audit_logs` (25 rows: 22 seed + 3 trigger-generated)
System security, equipment, batch lifecycle, and automated QA override audit trail.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `log_id` | `BIGINT UNSIGNED` | No | `AUTO_INCREMENT` | `PRIMARY KEY` | Surrogate audit log identifier. |
| `user_id` | `INT UNSIGNED` | Yes | `NULL` | `FK (fk_audit_logs_user) → users(user_id) ON DELETE SET NULL ON UPDATE CASCADE` | Acting staff member (`NULL` if system/deleted user). |
| `action_code` | `VARCHAR(64)` | No | — | `INDEX (idx_audit_action_date)` | Event code (e.g., `MANUAL_CLASSIFICATION_OVERRIDE`, `BATCH_CREATED`). |
| `target_table` | `VARCHAR(64)` | No | — | — | Affected entity/table name. |
| `target_record_id` | `VARCHAR(64)` | No | — | — | Target record identifier. |
| `change_summary` | `VARCHAR(255)` | No | — | — | Human-readable change description. |
| `ip_address` | `VARCHAR(45)` | Yes | `NULL` | — | Originating client/station IP address. |
| `logged_at` | `DATETIME` | No | `CURRENT_TIMESTAMP` | `INDEX (idx_audit_action_date)` | Audit event timestamp. |

---

### 2.3 Associative / Many-to-Many Junction Tables (3 Tables)

#### 13. `session_operator_assignments` (81 rows)
Resolves the M:N relationship between `candling_sessions` and `users`. Top-4 parent distribution: `user_id` `1→15`, `2→10`, `3→20`, `4→18`.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `session_id` | `INT UNSIGNED` | No | — | `PK (session_id, user_id)`, `FK (fk_soa_session) → candling_sessions(session_id) ON DELETE CASCADE ON UPDATE CASCADE` | Assigned candling session. |
| `user_id` | `INT UNSIGNED` | No | — | `PK (session_id, user_id)`, `FK (fk_soa_user) → users(user_id) ON DELETE RESTRICT ON UPDATE CASCADE`, `INDEX (idx_soa_user)` | Assigned staff member. |
| `shift_role` | `ENUM('LEAD_OPERATOR','EGG_LOADER','QA_VERIFIER')` | No | `'LEAD_OPERATOR'` | — | Specific role held during this session. |
| `minutes_on_duty` | `SMALLINT UNSIGNED` | No | `45` | `CHECK (minutes_on_duty > 0)` | Duty duration in minutes. |
| `assigned_at` | `DATETIME` | No | `CURRENT_TIMESTAMP` | — | Assignment timestamp. |

---

#### 14. `scan_anomaly_detections` (79 rows)
Resolves the M:N relationship between `egg_scans` and `candling_anomaly_types`, decomposing 1NF repeating bounding-box detections. Top-4 parent distribution: `anomaly_type_id` `1→15`, `2→10`, `3→20`, `4→18`.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `scan_id` | `INT UNSIGNED` | No | — | `PK (scan_id, anomaly_type_id)`, `FK (fk_sad_scan) → egg_scans(scan_id) ON DELETE CASCADE ON UPDATE CASCADE` | Inspected egg scan. |
| `anomaly_type_id` | `INT UNSIGNED` | No | — | `PK (scan_id, anomaly_type_id)`, `FK (fk_sad_anomaly) → candling_anomaly_types(anomaly_type_id) ON DELETE RESTRICT ON UPDATE CASCADE`, `INDEX (idx_sad_anomaly)` | Detected optical/biological marker. |
| `detection_confidence` | `DECIMAL(5,4)` | No | — | `CHECK (detection_confidence BETWEEN 0.0000 AND 1.0000)` | Detector confidence for this marker. |
| `bbox_x` | `DECIMAL(5,4)` | No | — | `CHECK (bbox_x BETWEEN 0.0000 AND 1.0000)` | Normalized bounding-box center X. |
| `bbox_y` | `DECIMAL(5,4)` | No | — | `CHECK (bbox_y BETWEEN 0.0000 AND 1.0000)` | Normalized bounding-box center Y. |
| `bbox_w` | `DECIMAL(5,4)` | No | — | `CHECK (bbox_w BETWEEN 0.0001 AND 1.0000)` | Normalized bounding-box width. |
| `bbox_h` | `DECIMAL(5,4)` | No | — | `CHECK (bbox_h BETWEEN 0.0001 AND 1.0000)` | Normalized bounding-box height. |

---

#### 15. `batch_order_allocations` (75 rows)
Resolves the M:N relationship between `harvest_orders` and `batches`, keyed by `(order_id, batch_id, product_type)`. Top-4 parent distribution: `batch_id` `1→15`, `2→10`, `3→20`, `4→18` distinct orders.

| Column | Data Type | Nullable | Default | Key / Constraints | Description |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `order_id` | `INT UNSIGNED` | No | — | `PK (order_id, batch_id, product_type)`, `FK (fk_boa_order) → harvest_orders(order_id) ON DELETE CASCADE ON UPDATE CASCADE` | Commercial harvest order. |
| `batch_id` | `INT UNSIGNED` | No | — | `PK (order_id, batch_id, product_type)`, `FK (fk_boa_batch) → batches(batch_id) ON DELETE RESTRICT ON UPDATE CASCADE`, `INDEX (idx_boa_batch)` | Source incubation batch. |
| `product_type` | `ENUM('PENOY_SALVAGE','HATCHED_DUCKLING')` | No | — | `PK (order_id, batch_id, product_type)` | Product tier allocated from the batch. |
| `quantity` | `INT UNSIGNED` | No | — | `CHECK (quantity > 0)` | Allocated egg/duckling count. |
| `unit_price_php` | `DECIMAL(8,2)` | No | — | `CHECK (unit_price_php > 0.00)` | Agreed unit price (PHP) at order booking. |

---

## 3. SQL Views Documentation (7 Multi-Table Views)

Every view combines **3 to 5 tables** and applies `GROUP BY`, `WHERE`, and/or `HAVING` clauses to answer real hatchery queries without duplicating mutable rollup columns.

| # | View Name | Underlying Tables (Count) | Join & Filter / Grouping Logic | Projected Columns & Business Purpose |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `vw_session_scan_totals` | `candling_sessions`, `edge_devices`, `egg_scans` (**3**) | `INNER JOIN` + `LEFT JOIN`; `GROUP BY cs.session_id, cs.session_code, cs.batch_id, cs.started_at, ed.device_id, ed.device_code` | `session_id`, `session_code`, `batch_id`, `started_at`, `device_id`, `device_code`, `total_scanned`, `fertile_count`, `infertile_count`, `manual_review_count`, `rejected_count`, `total_inference_ms`, `avg_inference_ms`. Computes live per-session totals including zero-scan sessions. |
| 2 | `vw_batch_candling_yield_summary` | `batches`, `duck_breeds`, `breeder_farms`, `candling_sessions`, `egg_scans` (**5**) | `INNER JOIN`; `WHERE b.status IN ('INCUBATING', 'CANDLING_DUE', 'COMPLETED')`; `GROUP BY` batch; `HAVING COUNT(es.scan_id) >= 1` | `batch_id`, `batch_code`, `breed_name`, `supplier_farm`, `farm_municipality`, `initial_egg_count`, `current_stage`, `status`, `session_count`, `sampled_scans`, `fertile_scans`, `infertile_penoy_scans`, `observed_fertility_pct`, `baseline_fertility_pct`, `hatched_count`, `actual_hatchability_pct`. Compares sampled Day-10 fertility to breed baselines and final Day-28 hatchability. |
| 3 | `vw_manual_review_anomaly_queue` | `egg_scans`, `candling_sessions`, `batches`, `scan_anomaly_detections`, `candling_anomaly_types` (**5**) | `INNER JOIN` + `LEFT JOIN`; `WHERE es.routing_action = 'MANUAL_REVIEW'`; `GROUP BY` scan | `scan_id`, `scan_uuid`, `batch_code`, `session_code`, `final_class`, `scan_confidence`, `routing_action`, `is_overridden`, `detected_marker_count`, `anomaly_markers`, `peak_marker_confidence`, `scanned_at`. Surfaces unresolved QA review items even when zero markers were detected. |
| 4 | `vw_operator_shift_workload` | `users`, `session_operator_assignments`, `candling_sessions`, `edge_devices`, `egg_scans` (**5**) | `INNER JOIN` + `LEFT JOIN` aggregated scan subquery; `WHERE u.is_active = 1`; `GROUP BY` user; `HAVING COUNT(DISTINCT soa.session_id) >= 3` | `user_id`, `employee_code`, `staff_name`, `account_role`, `sessions_assigned`, `distinct_stations_operated`, `total_duty_minutes`, `cumulative_session_scans`, `mean_station_latency_ms`. Measures active operator workload and station coverage. |
| 5 | `vw_breeder_farm_quality_benchmark` | `breeder_farms`, `batches`, `duck_breeds`, `candling_sessions` (**4**) | `INNER JOIN` + `LEFT JOIN` session count subquery; `WHERE bf.is_accredited = 1`; `GROUP BY` farm; `HAVING COUNT(DISTINCT b.batch_id) >= 2` | `farm_id`, `farm_code`, `farm_name`, `municipality`, `batches_supplied`, `breeds_supplied`, `total_eggs_set`, `total_ducklings_hatched`, `candling_runs_logged`, `target_breed_fertility_pct`. Benchmarks accredited supplier farms without inflating egg totals when batches have multiple candling sessions. |
| 6 | `vw_monthly_penoy_and_duckling_sales` | `buyers`, `harvest_orders`, `batch_order_allocations`, `batches` (**4**) | `INNER JOIN`; `WHERE ho.order_status IN ('APPROVED', 'RELEASED')`; `GROUP BY` month & buyer; `HAVING SUM(boa.quantity * boa.unit_price_php) > 0.00` | `sales_month`, `buyer_code`, `business_name`, `buyer_type`, `order_count`, `source_batches_count`, `penoy_units_sold`, `duckling_units_sold`, `gross_revenue_php`. Summarizes monthly commercial revenue by customer. |
| 7 | `vw_station_hardware_latency_audit` | `edge_devices`, `candling_sessions`, `batches`, `egg_scans` (**4**) | `INNER JOIN`; `WHERE ed.status <> 'ERROR'`; `GROUP BY` device; `HAVING COUNT(es.scan_id) >= 2` | `device_id`, `device_code`, `device_name`, `hardware_platform`, `onnx_model_version`, `current_status`, `sessions_hosted`, `batches_processed`, `total_audited_scans`, `avg_inference_ms`, `min_inference_ms`, `max_inference_ms`, `avg_confidence_pct`. Audits ONNX latency SLA across operational sorting stations. |

---

## 4. Stored Procedures Documentation (8 Parameterized Aggregate Procedures)

| # | Procedure Signature | Input Parameters & Conditional Logic | Aggregates Used | Output Columns & Sample Call |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `sp_get_revenue_by_period(IN p_start_date DATE, IN p_end_date DATE, IN p_product_type VARCHAR(32), IN p_exclude_unpaid TINYINT(1))` | Date window (`BETWEEN`), product filter (`'ALL'` / `'PENOY_SALVAGE'` / `'HATCHED_DUCKLING'`), unpaid exclusion (`AND`, `OR`, `NOT`). | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `product_type`, `total_orders`, `total_units_sold`, `total_revenue_php`, `avg_allocation_value_php`, `min_unit_price_php`, `max_unit_price_php`.<br>`CALL sp_get_revenue_by_period('2026-06-01', '2026-08-31', 'ALL', 1);` |
| 2 | `sp_get_batch_candling_diagnostics(IN p_batch_keyword VARCHAR(64), IN p_min_confidence DECIMAL(5,4))` | Keyword `LIKE` match on `batch_code` or `breed_code` (`OR`) combined (`AND`) with minimum scan confidence. | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `batch_code`, `breed_name`, `matching_scans`, `fertile_count`, `infertile_count`, `avg_confidence_pct`, `avg_vascular_index`, `fastest_inference_ms`, `slowest_inference_ms`.<br>`CALL sp_get_batch_candling_diagnostics('KAY', 0.8500);` |
| 3 | `sp_get_operator_workload_summary(IN p_role_filter VARCHAR(32), IN p_start_date DATE, IN p_end_date DATE, IN p_min_sessions INT)` | Session date `BETWEEN`, role (`'ALL'` or role enum with `OR`), active check (`AND NOT (u.is_active = 0)`), `HAVING` min sessions. | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `employee_code`, `full_name`, `role`, `sessions_worked`, `total_minutes_on_duty`, `avg_minutes_per_session`, `first_session_date`, `latest_session_date`, `total_scans_in_assigned_runs`.<br>`CALL sp_get_operator_workload_summary('ALL', '2026-06-01', '2026-08-31', 5);` |
| 4 | `sp_get_breeder_farm_yield_report(IN p_municipality_keyword VARCHAR(80), IN p_breed_code VARCHAR(24), IN p_only_completed TINYINT(1))` | Municipality `LIKE` keyword, breed filter (`'ALL'` / `breed_code` with `OR`), completion flag (`AND`/`OR`/`NOT` excluding `ARCHIVED`). | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `farm_code`, `farm_name`, `municipality`, `total_batches`, `total_eggs_supplied`, `total_hatched_ducklings`, `smallest_batch_eggs`, `largest_batch_eggs`, `avg_completed_hatchability_pct`.<br>`CALL sp_get_breeder_farm_yield_report('', 'ALL', 1);` |
| 5 | `sp_get_device_inference_performance(IN p_device_status VARCHAR(20), IN p_max_latency_ms DECIMAL(6,2))` | Device status filter (`'ALL'` or `ed.status` with `OR`), `HAVING AVG(es.inference_ms) <= p_max_latency_ms`. | `COUNT`, `AVG`, `MIN`, `MAX` | `device_code`, `device_name`, `hardware_platform`, `onnx_model_version`, `status`, `total_sessions`, `total_scans`, `avg_latency_ms`, `min_latency_ms`, `max_latency_ms`, `avg_confidence_pct`.<br>`CALL sp_get_device_inference_performance('ALL', 35.00);` |
| 6 | `sp_get_anomaly_frequency_analysis(IN p_category_filter VARCHAR(32), IN p_high_or_med_only TINYINT(1), IN p_start_date DATE, IN p_end_date DATE)` | Scan date `BETWEEN`, category filter (`OR`), severity flag (`MEDIUM`/`HIGH` only vs all, `AND`/`OR`). | `COUNT`, `AVG`, `MIN`, `MAX` | `anomaly_code`, `anomaly_name`, `biological_category`, `severity`, `occurrence_count`, `avg_detection_conf_pct`, `min_detection_conf`, `max_detection_conf`.<br>`CALL sp_get_anomaly_frequency_analysis('ALL', 1, '2026-06-01', '2026-08-31');` |
| 7 | `sp_get_user_registration_and_audit_summary(IN p_reg_start_date DATE, IN p_reg_end_date DATE, IN p_action_keyword VARCHAR(64))` | Registration date `BETWEEN` (`WHERE`) plus `LEFT JOIN` `action_code LIKE` keyword filter (`AND`) to retain roles without matching audit logs. | `COUNT`, `MIN`, `MAX` | `role`, `users_registered_in_window`, `active_user_records`, `matching_audit_events`, `earliest_registration`, `latest_audit_timestamp`.<br>`CALL sp_get_user_registration_and_audit_summary('2026-05-01', '2026-07-31', '');` |
| 8 | `sp_get_economic_penoy_energy_roi(IN p_breed_code VARCHAR(24), IN p_electricity_rate_php DECIMAL(6,2))` | Breed filter (`'ALL'` / `breed_code` with `OR`), excludes archived batches (`AND NOT (b.status = 'ARCHIVED')`), applies input electricity tariff. | `COUNT`, `SUM` | `breed_code`, `breed_name`, `evaluated_batches`, `culled_penoy_eggs`, `hatched_ducklings`, `penoy_salvage_value_php`, `electricity_saved_php`, `duckling_gross_value_php`, `total_economic_yield_php`.<br>`CALL sp_get_economic_penoy_energy_roi('ALL', 12.50);` |

---

## 5. Triggers Documentation (7 Automated Integrity & Audit Triggers)

| # | Trigger Name | Table | Timing & Event | Logic, Automation & Error Signals (`SQLSTATE '45000'`) |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `trg_users_before_insert_validate` | `users` | `BEFORE INSERT` | Normalizes `email` (lowercase/trim), `full_name` (trim), and `employee_code` (uppercase/trim). Rejects `full_name < 3` chars, emails not matching `%_@_%._%`, or duplicate `email`/`employee_code` via `SIGNAL SQLSTATE '45000'`. |
| 2 | `trg_batches_before_insert_schedule` | `batches` | `BEFORE INSERT` | Rejects `initial_egg_count <= 0` (`SQLSTATE '45000'`). Looks up `duck_breeds.incubation_days` and sets `NEW.target_hatch_date = DATE_ADD(NEW.set_date, INTERVAL v_inc_days DAY)` whenever `target_hatch_date IS NULL` or `<= set_date`. |
| 3 | `trg_egg_scans_before_insert_routing_guard` | `egg_scans` | `BEFORE INSERT` | Validates `confidence` in `[0.0000, 1.0000]`. Reads the station's saved `edge_devices.sort_confidence` (default `0.7000`): forces `MANUAL_REVIEW` when `confidence < v_threshold`; otherwise maps `FERTILE → ACCEPT` and `INFERTILE → REJECT` while preserving an explicit `MANUAL_REVIEW`. |
| 4 | `trg_sessions_before_insert_checkpoint` | `candling_sessions` | `BEFORE INSERT` | Enforces biological scope: verifies the batch belongs to `'ITIM'`, `'KHAKI'`, or `'KAYUMANGGI'` and `DATEDIFF(NEW.started_at, b.set_date) = 10`, otherwise raises `SQLSTATE '45000'`. |
| 5 | `trg_egg_scans_after_update_override_audit` | `egg_scans` | `AFTER UPDATE` | Whenever `final_class` or `routing_action` changes, inserts a `MANUAL_CLASSIFICATION_OVERRIDE` record into `audit_logs` capturing `overridden_by`, `scan_uuid`, before/after states, and `override_reason`. |
| 6 | `trg_batches_before_update_integrity` | `batches` | `BEFORE UPDATE` | Rejects `hatched_count + unhatched_count > initial_egg_count` and prevents reverting a `COMPLETED` batch back to `SETTING` or `DAY_10` (`SQLSTATE '45000'`). Automatically promotes `status = 'COMPLETED'` when `current_stage IN ('HATCHED', 'COMPLETED')` and `hatched_count > 0` (unless `ARCHIVED`). |
| 7 | `trg_batches_before_delete_guard` | `batches` | `BEFORE DELETE` | Blocks deletion (`SQLSTATE '45000'`) if `status IN ('COMPLETED', 'ARCHIVED')` or if child rows exist in `candling_sessions` or `batch_order_allocations`. |

---

## 6. Verification & Execution Instructions

1. Start MariaDB in XAMPP and connect with a privileged client from the repository root:
   ```powershell
   C:\xampp\mysql\bin\mysql.exe --abort-source-on-error -u root -p
   ```
2. Install the schema, triggers, seed data, views, and stored procedures, then run the verification suite:
   ```sql
   SOURCE docs/dbms_capstone/ovalens_dbms_complete_mysql.sql
   SOURCE docs/dbms_capstone/06_verification_and_demo_queries.sql
   ```
3. Run the automated Python schema and MariaDB integration suite:
   ```powershell
   $env:OVALENS_COURSE_MYSQL = 'C:\xampp\mysql\bin\mysql.exe'
   python -m pytest backend/tests/test_dbms_course_submission.py -v
   ```

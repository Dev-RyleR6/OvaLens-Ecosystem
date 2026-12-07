# OvaLens Capstone DBMS Implementation & Team Study Guide (195 / 195 Max-Rubric Edition)

> **Database**: `ovalens_hatchery_db` (MySQL 8.0+ / MariaDB 10.4+ — MySQL Workbench & XAMPP Compatible)  
> **Master SQL Script**: [`ovalens_dbms_complete_mysql.sql`](./ovalens_dbms_complete_mysql.sql)  
> **Verification & Demo Queries**: [`06_verification_and_demo_queries.sql`](./06_verification_and_demo_queries.sql)  
> **DBML ERD Source**: [`../diagrams/database_erds/ovalens_dbms_3nf.dbml`](../diagrams/database_erds/ovalens_dbms_3nf.dbml)

---

## 1. Quick-Start: Running in MySQL Workbench or XAMPP (phpMyAdmin)

### Option A — MySQL Workbench (Recommended for Automatic Crow's Foot ERD Export)
1. Open **MySQL Workbench** and connect to your local MySQL instance.
2. Go to **File → Open SQL Script...** and select `ovalens_dbms_complete_mysql.sql`.
3. Click the **Execute (⚡)** icon — this creates `ovalens_hatchery_db`, all 15 tables, 7 triggers, compliant seed records, 6 views, and 8 stored procedures.
4. **Generate Visual ERD**: Click **Database → Reverse Engineer...** → select `ovalens_hatchery_db` → Finish. MySQL Workbench automatically draws the complete 15-table Crow's Foot EER Diagram!
5. Open `06_verification_and_demo_queries.sql` to test every view, stored procedure, and trigger.

### Option B — XAMPP (phpMyAdmin)
1. Start **Apache** and **MySQL** in the XAMPP Control Panel.
2. Open `http://localhost/phpmyadmin` → click the **Import** tab.
3. Choose `ovalens_dbms_complete_mysql.sql` and click **Import / Go**.
4. To view the interactive ERD in phpMyAdmin: click `ovalens_hatchery_db` → **More → Designer**.

### Option C — Instant Web ERD (`dbdiagram.io`)
1. Open `https://dbdiagram.io/d`.
2. Paste the contents of `docs/diagrams/database_erds/ovalens_dbms_3nf.dbml` and export to **PDF / PNG / SVG**.

---

## 2. Complete Entity-Relationship Diagram (15 Normalized 3NF Tables)

```mermaid
erDiagram
    duck_breeds            ||--o{ batches                      : "classifies (breed_id)"
    breeder_farms          ||--o{ batches                      : "supplies (farm_id)"
    incubators             ||--o{ batches                      : "incubates (incubator_id)"
    users                  ||--o{ batches                      : "creates (created_by)"
    batches                ||--o{ candling_sessions            : "undergoes (batch_id)"
    edge_devices           ||--o{ candling_sessions            : "hosts (device_id)"
    candling_sessions      ||--o{ egg_scans                    : "records (session_id)"
    users                  ||--o{ egg_scans                    : "overrides (overridden_by)"
    buyers                 ||--o{ harvest_orders               : "places (buyer_id)"
    users                  ||--o{ harvest_orders               : "approves (approved_by)"
    users                  ||--o{ audit_logs                   : "triggers (user_id)"

    candling_sessions      ||--o{ session_operator_assignments : "staffed_by (M:N)"
    users                  ||--o{ session_operator_assignments : "assigned_to (M:N)"

    egg_scans              ||--o{ scan_anomaly_detections      : "exhibits (M:N)"
    candling_anomaly_types ||--o{ scan_anomaly_detections      : "detected_in (M:N)"

    harvest_orders         ||--o{ batch_order_allocations      : "allocates (M:N)"
    batches                ||--o{ batch_order_allocations      : "fulfills (M:N)"

    users {
        int_unsigned user_id PK
        varchar employee_code UK
        varchar email UK
        varchar password_hash
        varchar full_name
        enum role
        tinyint is_active
        datetime registered_at
        datetime updated_at
    }

    duck_breeds {
        int_unsigned breed_id PK
        varchar breed_code UK
        varchar breed_name UK
        tinyint_unsigned incubation_days
        decimal baseline_fertility_pct
        decimal post_day10_viability_pct
        decimal penoy_unit_price_php
        decimal duckling_unit_price_php
        decimal kwh_saved_per_culled_egg
    }

    breeder_farms {
        int_unsigned farm_id PK
        varchar farm_code UK
        varchar farm_name UK
        varchar municipality
        varchar contact_person
        varchar contact_phone
        int_unsigned flock_size
        tinyint is_accredited
    }

    incubators {
        int_unsigned incubator_id PK
        varchar incubator_code UK
        varchar incubator_name
        enum unit_type
        int_unsigned egg_capacity
        int_unsigned rated_power_watts
        decimal target_temp_c
        decimal target_humidity_pct
        enum operational_status
    }

    edge_devices {
        int_unsigned device_id PK
        varchar device_code UK
        varchar device_name
        varchar ip_address UK
        varchar hardware_platform
        varchar onnx_model_version
        enum status
        decimal conveyor_speed_cm_s
        decimal conveyor_dist_cm
        int_unsigned servo_pulse_ms
        datetime last_heartbeat
    }

    candling_anomaly_types {
        int_unsigned anomaly_type_id PK
        varchar anomaly_code UK
        varchar anomaly_name UK
        enum biological_category
        enum severity
        enum recommended_routing
        varchar description
    }

    buyers {
        int_unsigned buyer_id PK
        varchar buyer_code UK
        varchar business_name UK
        enum buyer_type
        varchar municipality
        varchar contact_person
        varchar contact_phone
    }

    batches {
        int_unsigned batch_id PK
        varchar batch_code UK
        int_unsigned breed_id FK
        int_unsigned farm_id FK
        int_unsigned incubator_id FK
        int_unsigned created_by FK
        int_unsigned initial_egg_count
        datetime set_date
        datetime target_hatch_date
        enum current_stage
        enum status
        int_unsigned hatched_count
        int_unsigned unhatched_count
        varchar notes
        datetime created_at
    }

    candling_sessions {
        int_unsigned session_id PK
        varchar session_code UK
        int_unsigned batch_id FK
        int_unsigned device_id FK
        enum candling_stage
        datetime started_at
        datetime ended_at
        int_unsigned total_scanned
        int_unsigned fertile_count
        int_unsigned infertile_count
        int_unsigned manual_review_count
        decimal avg_inference_ms
    }

    egg_scans {
        int_unsigned scan_id PK
        char scan_uuid UK
        int_unsigned session_id FK
        int_unsigned sequence_number
        int_unsigned cradle_index
        enum final_class
        decimal confidence
        int_unsigned inference_ms
        enum routing_action
        decimal aspect_ratio
        decimal vascular_index
        varchar image_url
        tinyint is_overridden
        int_unsigned overridden_by FK
        varchar override_reason
        datetime overridden_at
        datetime scanned_at
    }

    harvest_orders {
        int_unsigned order_id PK
        varchar order_number UK
        int_unsigned buyer_id FK
        int_unsigned approved_by FK
        datetime order_date
        enum order_status
        enum payment_status
        varchar remarks
    }

    audit_logs {
        bigint_unsigned log_id PK
        int_unsigned user_id FK
        varchar action_code
        varchar target_table
        varchar target_record_id
        varchar change_summary
        varchar ip_address
        datetime logged_at
    }

    session_operator_assignments {
        int_unsigned session_id PK_FK
        int_unsigned user_id PK_FK
        enum shift_role
        smallint_unsigned minutes_on_duty
        datetime assigned_at
    }

    scan_anomaly_detections {
        int_unsigned scan_id PK_FK
        int_unsigned anomaly_type_id PK_FK
        decimal detection_confidence
        decimal bbox_x
        decimal bbox_y
        decimal bbox_w
        decimal bbox_h
    }

    batch_order_allocations {
        int_unsigned order_id PK_FK
        int_unsigned batch_id PK_FK
        enum product_type PK
        int_unsigned quantity
        decimal unit_price_php
    }
```

---

## 3. Normalization Proof (`UNF → 1NF → 2NF → 3NF`) — Study Notes for Oral Defense

If the panel asks *"How did you normalize the OvaLens database?"*, walk through these three steps:

1. **First Normal Form (1NF) — Atomicity & Eliminating Repeating Groups**:
   - *Problem in Raw Edge Telemetry*: A single egg scan originally contained a multi-valued JSON array of bounding-box detections (`detections: [{class, bbox, confidence}, ...]`), and a single candling session could involve multiple staff members (`loader`, `lead_operator`, `qa_verifier`).
   - *1NF Resolution*: Every column in all 15 tables holds a single atomic scalar value. Multi-valued bounding boxes were decomposed into `scan_anomaly_detections`, and multi-staff rosters into `session_operator_assignments`.
2. **Second Normal Form (2NF) — No Partial Dependencies on Composite Keys**:
   - *Check on Composite-PK Associative Tables*:
     - In `session_operator_assignments`, `PRIMARY KEY (session_id, user_id)`: `shift_role`, `minutes_on_duty`, and `assigned_at` depend on **both** the specific session and the specific operator (not on `user_id` alone — user details like `full_name` and `email` stay in `users`).
     - In `scan_anomaly_detections`, `PRIMARY KEY (scan_id, anomaly_type_id)`: `detection_confidence` and bounding box coordinates `(bbox_x, bbox_y, bbox_w, bbox_h)` depend on **that specific anomaly detected on that specific scan** (while `anomaly_name` and `severity` stay in `candling_anomaly_types`).
     - In `batch_order_allocations`, `PRIMARY KEY (order_id, batch_id, product_type)`: `quantity` and `unit_price_php` depend on the exact order, source batch, and product tier (`PENOY_SALVAGE` vs. `HATCHED_DUCKLING`).
3. **Third Normal Form (3NF) — No Transitive Dependencies (`A → B → C`)**:
   - *Removed `batch_id` from `egg_scans`*: Because `scan_id → session_id` and `session_id → batch_id`, storing `batch_id` inside `egg_scans` would be a transitive dependency. Removing it guarantees pure 3NF.
   - *Removed `operator_name` from `candling_sessions`*: Operator names depend on `user_id`, not `session_id`.
   - *Extracted `duck_breeds`, `breeder_farms`, and `incubators` from `batches`*: Breed biological rates (`baseline_fertility_pct`, `incubation_days`), farm municipality/flock size, and incubator wattage/capacity depend on the breed, farm, and incubator respectively — not on `batch_id`.
   - *Note on Trigger-Maintained Rollups in `candling_sessions`*: `total_scanned`, `fertile_count`, `infertile_count`, `manual_review_count`, and `avg_inference_ms` are controlled operational summary counters maintained atomically by `AFTER INSERT` and `AFTER UPDATE` triggers on `egg_scans` so station throughput queries run in `O(1)` without drift.

---

## 4. Table Inventory, Record Counts & Constraints Matrix

### 4.1 Independent / Parent Tables (Rubric #3: 5–50 Records Each)
| # | Table | Rows | Primary Key | Key Constraints (`UNIQUE` / `CHECK`) | Business Role |
| :-: | :--- | :-: | :--- | :--- | :--- |
| 1 | `users` | **12** | `user_id` | `UNIQUE(employee_code)`, `UNIQUE(email)`, `CHECK(is_active IN (0,1))` | Hatchery operators, QA inspectors, managers, admins |
| 2 | `duck_breeds` | **7** | `breed_id` | `UNIQUE(breed_code)`, `CHECK(incubation_days BETWEEN 21 AND 40)` | Breed incubation days, fertility baselines & PHP unit prices |
| 3 | `breeder_farms` | **8** | `farm_id` | `UNIQUE(farm_code)`, `CHECK(flock_size > 0)` | Negros Oriental supplier duck farms |
| 4 | `incubators` | **10** | `incubator_id` | `UNIQUE(incubator_code)`, `CHECK(target_temp_c BETWEEN 35 AND 39.5)` | Setter, hatcher, and combo thermal cabinets |
| 5 | `edge_devices` | **6** | `device_id` | `UNIQUE(device_code)`, `UNIQUE(ip_address)`, `CHECK(servo_pulse_ms BETWEEN 50 AND 2000)` | RPi 5 / Jetson / PC optical candling stations |
| 6 | `candling_anomaly_types` | **8** | `anomaly_type_id` | `UNIQUE(anomaly_code)`, `UNIQUE(anomaly_name)` | Standardized optical & morphological candling markers |
| 7 | `buyers` | **10** | `buyer_id` | `UNIQUE(buyer_code)`, `UNIQUE(business_name)` | Wholesale *Penoy* buyers & duckling poultry raisers |

### 4.2 Dependent / Child Tables (Rubric #4: 20–30 Records Each)
| # | Table | Rows | Primary Key | Foreign Keys | Key Integrity Constraints |
| :-: | :--- | :-: | :--- | :--- | :--- |
| 8 | `batches` | **24** | `batch_id` | `breed_id`, `farm_id`, `incubator_id`, `created_by` | `CHECK(hatched_count + unhatched_count <= initial_egg_count)` |
| 9 | `candling_sessions` | **25** | `session_id` | `batch_id`, `device_id` | `CHECK(ended_at IS NULL OR ended_at >= started_at)` |
| 10 | `egg_scans` | **30** | `scan_id` | `session_id`, `overridden_by` | `UNIQUE(session_id, sequence_number)`, `CHECK(confidence BETWEEN 0 AND 1)` |
| 11 | `harvest_orders` | **22** | `order_id` | `buyer_id`, `approved_by` | `UNIQUE(order_number)` |
| 12 | `audit_logs` | **25** | `log_id` | `user_id` | 22 seed logs + 3 auto-generated by `AFTER UPDATE` override trigger |

### 4.3 Associative / Many-to-Many Tables (Rubric #5: Exact `1:15`, `2:10`, `3:20`, `4:18` Ratios)
Every single associative table satisfies the exact parent-to-child link distribution on its first four parent records:

| # | Associative Table | Total Rows | Composite PK | Parent Entities Linked | Top-4 Parent Link Distribution |
| :-: | :--- | :-: | :--- | :--- | :--- |
| 13 | `session_operator_assignments` | **81** | `(session_id, user_id)` | `users` ↔ `candling_sessions` | `user_id` 1 → **15**, 2 → **10**, 3 → **20**, 4 → **18** |
| 14 | `scan_anomaly_detections` | **79** | `(scan_id, anomaly_type_id)` | `candling_anomaly_types` ↔ `egg_scans` | `anomaly_type_id` 1 → **15**, 2 → **10**, 3 → **20**, 4 → **18** |
| 15 | `batch_order_allocations` | **75** | `(order_id, batch_id, product_type)` | `batches` ↔ `harvest_orders` | `batch_id` 1 → **15**, 2 → **10**, 3 → **20**, 4 → **18** |

---

## 5. Views, Stored Procedures & Triggers Study Reference

### 5.1 Six (6) SQL Views (Rubric #6: 4–5 Joined Tables + `WHERE` + `GROUP BY` + `HAVING`)
| View Name | Tables Joined (Count) | Filtering & Grouping Logic | Real-World Hatchery Question Answered |
| :--- | :--- | :--- | :--- |
| `vw_batch_candling_yield_summary` | `batches`, `duck_breeds`, `breeder_farms`, `candling_sessions`, `egg_scans` (**5**) | `WHERE status IN (...)` + `GROUP BY batch_id` + `HAVING COUNT(scan_id) >= 1` | How does each batch's Day-10 fertility compare against its breed baseline and final Day-28 hatchability? |
| `vw_manual_review_anomaly_queue` | `egg_scans`, `candling_sessions`, `batches`, `scan_anomaly_detections`, `candling_anomaly_types` (**5**) | `WHERE routing_action='MANUAL_REVIEW' OR confidence<0.90 OR is_overridden=1` + `GROUP BY scan_id` + `HAVING COUNT(...) >= 1` | Which borderline or overridden egg scans require QA attention and which optical anomalies were detected on them? |
| `vw_operator_shift_workload` | `users`, `session_operator_assignments`, `candling_sessions`, `edge_devices` (**4**) | `WHERE is_active = 1` + `GROUP BY user_id` + `HAVING COUNT(DISTINCT session_id) >= 3` | What is each active operator's total duty minutes, station coverage, and candling session load? |
| `vw_breeder_farm_quality_benchmark` | `breeder_farms`, `batches`, `duck_breeds`, `candling_sessions` (**4**) | `WHERE is_accredited = 1` + `GROUP BY farm_id` + `HAVING COUNT(DISTINCT batch_id) >= 2` | Which accredited Negros Oriental breeder farms deliver the highest egg volume and duckling yield? |
| `vw_monthly_penoy_and_duckling_sales` | `buyers`, `harvest_orders`, `batch_order_allocations`, `batches` (**4**) | `WHERE order_status IN ('APPROVED','RELEASED')` + `GROUP BY sales_month, buyer` + `HAVING SUM(...) > 0` | How much monthly revenue is generated per buyer from Day-10 *Penoy* salvage vs. Day-28 ducklings? |
| `vw_station_hardware_latency_audit` | `edge_devices`, `candling_sessions`, `egg_scans`, `batches` (**4**) | `WHERE ed.status <> 'ERROR'` + `GROUP BY device_id` + `HAVING COUNT(scan_id) >= 2` | What are the `AVG`, `MIN`, and `MAX` ONNX inference latencies across operational sorting stations? |

### 5.2 Eight (8) Stored Procedures with Aggregates (Rubric #7: 7–10 Procedures for Max Band)
| # | Stored Procedure | Input Parameters | Aggregates Used | Conditional Operators Demonstrated |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `sp_get_revenue_by_period` | `(p_start_date, p_end_date, p_product_type, p_exclude_unpaid)` | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `BETWEEN`, `<>`, `OR`, `AND NOT (...)` |
| 2 | `sp_get_batch_candling_diagnostics` | `(p_batch_keyword, p_min_confidence)` | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `LIKE`, `OR`, `AND`, `>=`, `CASE WHEN` |
| 3 | `sp_get_operator_workload_summary` | `(p_role_filter, p_start_date, p_end_date, p_min_sessions)` | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `BETWEEN`, `OR`, `AND NOT`, `HAVING >=` |
| 4 | `sp_get_breeder_farm_yield_report` | `(p_municipality_keyword, p_breed_code, p_only_completed)` | `COUNT`, `SUM`, `AVG`, `MIN`, `MAX` | `LIKE`, `AND`, `OR`, `NOT` |
| 5 | `sp_get_device_inference_performance` | `(p_device_status, p_max_latency_ms)` | `COUNT`, `AVG`, `MIN`, `MAX` | `OR`, `HAVING AVG(...) <=` |
| 6 | `sp_get_anomaly_frequency_analysis` | `(p_category_filter, p_high_or_med_only, p_start_date, p_end_date)` | `COUNT`, `AVG`, `MIN`, `MAX` | `BETWEEN`, `AND`, `OR`, `IN` |
| 7 | `sp_get_user_registration_and_audit_summary` | `(p_reg_start_date, p_reg_end_date, p_action_keyword)` | `COUNT`, `SUM`, `MIN`, `MAX` | `LEFT JOIN ... AND LIKE`, `BETWEEN` |
| 8 | `sp_get_economic_penoy_energy_roi` | `(p_breed_code, p_electricity_rate_php)` | `COUNT`, `SUM` | `OR`, `AND NOT`, arithmetic ROI formula |

### 5.3 Seven (7) `BEFORE` / `AFTER` Triggers (Rubric #8: 5–7 Effective Triggers for Max Band)
| # | Trigger Name | Table | Timing & Event | Integrity / Automation Behavior |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `trg_users_before_insert_validate` | `users` | `BEFORE INSERT` | Trims/lowercases `email`, uppercases `employee_code`, validates `@` domain & name length, blocks duplicates via `SIGNAL SQLSTATE '45000'`. |
| 2 | `trg_batches_before_insert_schedule` | `batches` | `BEFORE INSERT` | Validates `initial_egg_count > 0`, queries `duck_breeds.incubation_days` (28 or 35 days for Muscovy), and auto-sets `target_hatch_date`. |
| 3 | `trg_egg_scans_before_insert_routing_guard` | `egg_scans` | `BEFORE INSERT` | Validates `confidence` range and enforces OvaLens safety policy: any scan with `confidence < 0.7000` is forced to `MANUAL_REVIEW`. |
| 4 | `trg_egg_scans_after_insert_session_rollup` | `egg_scans` | `AFTER INSERT` | Atomically updates parent `candling_sessions` (`avg_inference_ms`, `total_scanned`, `fertile_count`, `infertile_count`, `manual_review_count`). |
| 5 | `trg_egg_scans_after_update_override_audit` | `egg_scans` | `AFTER UPDATE` | Reconciles `candling_sessions` counters on QA override and inserts an immutable `MANUAL_CLASSIFICATION_OVERRIDE` row into `audit_logs`. |
| 6 | `trg_batches_before_update_integrity` | `batches` | `BEFORE UPDATE` | Blocks biological overflow (`hatched + unhatched > initial`), prevents reverting `COMPLETED` batches, and auto-marks `COMPLETED` on hatch. |
| 7 | `trg_batches_before_delete_guard` | `batches` | `BEFORE DELETE` | Prevents deleting any `COMPLETED`/`ARCHIVED` batch or any batch referenced by `candling_sessions` or `batch_order_allocations`. |

---

## 6. Hands-On Defense Prep & Team Role Split (Rubric #9: 45–50 Pts)

### Recommended 4-Member Team Presentation Split
- **Member 1 — Schema Architect & Normalization**: Presents the 15-table ERD, explains 1NF → 2NF → 3NF decisions, demonstrates `CHECK` and `FOREIGN KEY` constraints, and runs the 15-table record count audit query.
- **Member 2 — Associative M:N & Multi-Table Views**: Explains the 3 many-to-many junction tables (`15, 10, 20, 18` cardinality proof) and demonstrates Views 1–6 explaining `INNER JOIN` vs. `LEFT JOIN` and `WHERE` vs. `HAVING`.
- **Member 3 — Stored Procedures & Dynamic Analytics**: Demonstrates `CALL` statements for Procedures 1–8, explaining input parameters, `SUM/COUNT/AVG/MIN/MAX`, and boolean `AND / OR / NOT` filtering.
- **Member 4 — Triggers, Audit Trail & Live Error Guards**: Demonstrates how inserting/updating an `egg_scan` automatically updates `candling_sessions` and `audit_logs`, then runs the 3 negative guard tests (`SIGNAL SQLSTATE '45000'`) live.

### 5 Practice Ad-Hoc Queries for Live Panel Q&A
1. **"Find batches that have NOT yet undergone any candling session (`LEFT JOIN ... IS NULL`)"**:
   ```sql
   SELECT b.batch_id, b.batch_code, b.current_stage, b.status, b.set_date
   FROM batches b
   LEFT JOIN candling_sessions cs ON cs.batch_id = b.batch_id
   WHERE cs.session_id IS NULL;
   ```
2. **"Find which duck breed generated the highest total commercial revenue"**:
   ```sql
   SELECT db.breed_name, ROUND(SUM(boa.quantity * boa.unit_price_php), 2) AS total_revenue_php
   FROM duck_breeds db
   INNER JOIN batches b ON b.breed_id = db.breed_id
   INNER JOIN batch_order_allocations boa ON boa.batch_id = b.batch_id
   GROUP BY db.breed_id, db.breed_name
   ORDER BY total_revenue_php DESC
   LIMIT 1;
   ```
3. **"List egg scans whose inference latency was faster than the overall database average (Subquery)"**:
   ```sql
   SELECT scan_id, scan_uuid, final_class, confidence, inference_ms
   FROM egg_scans
   WHERE inference_ms < (SELECT AVG(inference_ms) FROM egg_scans)
   ORDER BY inference_ms ASC;
   ```
4. **"Show operators who verified at least 10 sessions specifically in the `QA_VERIFIER` shift role"**:
   ```sql
   SELECT u.full_name, u.role, COUNT(soa.session_id) AS qa_sessions
   FROM users u
   INNER JOIN session_operator_assignments soa ON soa.user_id = u.user_id
   WHERE soa.shift_role = 'QA_VERIFIER'
   GROUP BY u.user_id, u.full_name, u.role
   HAVING COUNT(soa.session_id) >= 10;
   ```
5. **"Safely demonstrate `BEFORE DELETE` trigger protection without losing data"**:
   ```sql
   -- Fails as expected because batch_id = 1 is COMPLETED and has sessions/orders:
   DELETE FROM batches WHERE batch_id = 1;
   ```

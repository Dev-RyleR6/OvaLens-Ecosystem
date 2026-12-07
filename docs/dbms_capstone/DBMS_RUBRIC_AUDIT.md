# OvaLens DBMS Capstone Alignment Audit & Max-Score Blueprint

> [!WARNING]
> **Verdict: `ovalens_database_schema.md` does NOT yet satisfy the DBMS course requirements for a high/maximum grade.**
> Why? [ovalens_database_schema.md](./OVALENS_CODEBASE_DB_SCHEMA.md) accurately extracted what is currently in the OvaLens Python/FastAPI codebase â€” where aggregations, validations, rollups, and audit logs live in **Python services** instead of **SQL Views, Stored Procedures, Triggers, and Associative (M:N) Tables**. Submitting the as-is codebase schema would lose **~95+ of 145 technical/documentation points**.

---

## 1. Rubric-by-Rubric Scorecard (Current `ovalens_database_schema.md` vs. Max-Score Standard)

| # | Rubric Criterion | Max Pts | Current As-Is Est. | Status | Exact Gap in Current `ovalens_database_schema.md` & Codebase |
| :-: | :--- | :-: | :-: | :-: | :--- |
| **1** | **Database Design & Implementation** | **20** | 14â€“16 | âš ï¸ Partial | Missing 3NF lookup tables (`incubators`, `duck_breeds`, `breeder_farms`); transitive redundancies (`egg_scans.batch_id` via `session_id`, `candling_sessions.operator_name` via `operator_id`); non-1NF JSON arrays (`detections`, `telemetry`); singleton `hatchery_settings`; `CHECK` constraints enforced in Python instead of SQL DDL. |
| **2** | **Entity-Relationship Diagram (ERD)** | **10** | 7â€“8 | âš ï¸ Partial | Mermaid ERD matches the 7 app tables, but lacks associative (M:N) entities, normalized parent tables, and explicit cardinality labels for a complete academic ERD. |
| **3** | **Independent Tables Records (5â€“50 rows each)** | **10** | 4â€“5 | âŒ Fails | In [seed_db.py](../../backend/seed/seed_db.py): `users` = **5** (borderline min), `devices` = **2** (**< 5 min**), `hatchery_settings` = **1** (**< 5 min**). |
| **4** | **Dependent Table Records (20â€“30 rows each)** | **10** | 3â€“5 | âŒ Fails | In [seed_db.py](../../backend/seed/seed_db.py): `batches` = **4** (**< 20**), `candling_sessions` = **1** (**< 20**), `audit_logs` = **1** (**< 20**), `egg_scans` = **500** (**> 30** rubric window). |
| **5** | **Associative Tables (M:N Relationships)** | **15** | **0â€“2** | âŒ Missing | **Zero many-to-many junction tables exist** in the current schema. Every relationship is `1:N`, so the required `1â†’15`, `2â†’10`, `3â†’20`, `4â†’18` ratios are completely absent. |
| **6** | **SQL Views (Min 5 views, 3â€“5 tables each)** | **25** | **0** *(code)* / **10** *(doc)* | âŒ Fails | **0 native SQL views** exist in the codebase. Section 4.2 of `ovalens_database_schema.md` drafted only **3** sample views, and 2 of them join only **2 tables** instead of the required **3â€“5 tables**. |
| **7** | **Stored Procedures with Aggregates** | **25** | **0** | âŒ Missing | **0 stored procedures** exist. *(Note: Task text says 5â€“10, but **Rubric #7 requires 7â€“10 procedures** with `SUM`/`COUNT`/`AVG`/`MAX`/`MIN` + dynamic inputs to earn **23â€“25 pts**!)* |
| **8** | **Triggers (Min 5 BEFORE/AFTER)** | **15** | **0** | âŒ Missing | **0 SQL triggers** exist. Validation, session counter rollups, and override audit logging are all written in Python ([scan_service.py](../../backend/app/services/scan_service.py)) rather than SQL `BEFORE`/`AFTER` triggers. |
| **9** | **Hands-On Query Implementation & Team Eval** | **50** | â€” | ðŸ“š Needs Study Pack | Current `ovalens_database_schema.md` has no hands-on SQL query bank, normalization walkthrough (1NFâ†’2NFâ†’3NF), or per-member defense Q&A for live evaluation. |
| **10** | **Documentation & Presentation** | **15** | 9 | âš ï¸ Partial | Documents the FastAPI/Edge sync architecture well, but lacks formal DBMS deliverables (Data Dictionary with constraints, SP/Trigger/View test outputs, RDBMS compatibility). |
| | **TOTAL** | **195** | **~37â€“55** *(+ oral)* | ðŸš¨ Action Needed | Must build a dedicated **DBMS Course Edition** of the OvaLens schema & study package. |

---

## 2. Critical RDBMS Compatibility Check: MySQL vs. PostgreSQL 16

> [!IMPORTANT]
> Look at the General Reminder in your prompt:
> *"All SQL statements must be tested and executable in **MySQL (or your designated RDBMS)**."*
>
> - **Current OvaLens Codebase**: Uses **PostgreSQL 16** syntax (`UUID`, `TIMESTAMPTZ`, `JSONB`, `CREATE TYPE ... AS ENUM`, `BIGSERIAL`, `PL/pgSQL`). **PostgreSQL DDL will NOT run in MySQL / MariaDB / XAMPP / MySQL Workbench** without dialect translation (`CHAR(36)` or `INT AUTO_INCREMENT`, `DATETIME`, `ENUM(...)` inline on columns, `DELIMITER $$` for procedures/triggers, `SIGNAL SQLSTATE '45000'`).
> - If your instructor grades in **MySQL Workbench / XAMPP**, we should write the DBMS Capstone SQL package natively in **MySQL 8.0+**. If **PostgreSQL 16** (`pgAdmin 4`) is approved as your designated RDBMS, we can write it in **PostgreSQL 16** (and optionally keep it compatible with your FastAPI backend).

---

## 3. Blueprint to Reach the Maximum Grade Band (195 / 195)

Without inventing fake or off-topic entities, we can extend OvaLens's real duck-hatchery domain into a **strict 3NF relational schema** (14 tables: 6 Independent, 5 Dependent, 3 Associative) that hits **every single rubric ceiling**:

### 3.1 Normalized 3NF Table Plan & Exact Record Counts

#### A. Independent / Parent Tables (*Rule: 5â€“50 realistic records each â†’ Target 9â€“10/10 pts*)
1. **`users`** (**12 records**) â€” Hatchery Admins, Managers, Candling Operators, QA Inspectors.
2. **`duck_breeds`** (**7 records**) â€” Normalizes the `DuckBreed` enum and [forecast_service.py](../../backend/app/services/forecast_service.py) parameters (`KAYUMANGGI`, `ITIM`, `KHAKI_CAMPBELL`, `PEKIN`, `MUSCOVY`, `TSAIYA`, `INDIAN_RUNNER`) with `baseline_fertility_pct`, `post_day10_viability_pct`, `incubation_days`, `penoy_unit_price_php`, `duckling_unit_price_php`, `kwh_saved_per_culled_egg`. *(Replaces the 1-row `hatchery_settings` singleton problem!)*
3. **`breeder_farms`** (**8 records**) â€” Accredited supplier farms in Negros Oriental (e.g., Bayawan, Valencia, Sibulan, Tanjay, Bais, Siaton, Dauin, Dumaguete) supplying fertilized egg batches.
4. **`incubators`** (**10 records**) â€” Normalizes `batches.incubator_id` (`INC-A1`..`INC-E2`) with `egg_capacity`, `power_watts`, `target_temp_c`, `target_humidity_pct`, `status`.
5. **`edge_devices`** (**6 records**) â€” Optical candling & sorting stations (`STATION-01-RP5`..`STATION-06`) with hardware platform, ONNX model version, conveyor & servo calibration.
6. **`candling_anomaly_types`** (**8 records**) â€” Standardized optical/biological markers (*Active Vascular Web*, *Clear Infertile Yolk / Penoy*, *Early Blood Ring*, *Hairline Shell Crack*, *Misaligned Air Cell*, *Double Yolk*, *Low Shell Translucency*, *Off-Center Embryo*).
7. **`buyers`** (**10 records**) â€” Local *Penoy* street-food wholesalers and duckling poultry buyers.

#### B. Dependent / Child Tables (*Rule: 20â€“30 records each with logical FKs â†’ Target 9â€“10/10 pts*)
1. **`batches`** (**24 records**) â€” FKs â†’ `duck_breeds`, `breeder_farms`, `incubators`, `users(created_by)`.
2. **`candling_sessions`** (**25 records**) â€” FKs â†’ `batches`, `edge_devices` (removes redundant `operator_name` string; operators linked cleanly via M:N shift roster or lead FK).
3. **`egg_scans`** (**30 records**) â€” FKs â†’ `candling_sessions` (removes transitive `batch_id` redundancy so strict 3NF holds; represents audited & sampled candling inspections across sessions).
4. **`harvest_orders`** (**22 records**) â€” FKs â†’ `buyers`, `users(approved_by)` for Day-10 *Penoy* salvage sales and Day-28 hatched duckling orders.
5. **`audit_logs`** (**25 records**) â€” FK â†’ `users(user_id)` tracking overrides, batch stage transitions, and system actions.

#### C. Associative / Many-to-Many Tables (*Rule: Realistic M:N with â‰¥ `1:15`, `2:10`, `3:20`, `4:18` distributions â†’ Target 14â€“15/15 pts*)
1. **`session_operator_assignments`** (`session_id` FK + `user_id` FK, `assignment_role` ENUM `LEAD_OPERATOR`/`LOADER`/`QA_REVIEWER`, `assigned_at`):
   - Models staff working multiple candling sessions and sessions staffed by multiple personnel.
   - Seeded to satisfy exact parent-to-child link counts:
     - Operator 1 â†’ **15** session assignments
     - Operator 2 â†’ **10** session assignments
     - Operator 3 â†’ **20** session assignments
     - Operator 4 â†’ **18** session assignments
2. **`scan_anomaly_detections`** (`scan_id` FK + `anomaly_type_id` FK, `bbox_x`, `bbox_y`, `bbox_w`, `bbox_h`, `detection_confidence`):
   - Normalizes the multi-valued `detections` JSON array into 1NF/3NF: one egg scan can exhibit multiple optical detections, and each anomaly type appears across many scans (seeded with â‰¥ 63 M:N links matching the required ratios).
3. **`batch_order_allocations`** (`order_id` FK + `batch_id` FK + `product_type` (`PENOY`/`DUCKLING`), `quantity`, `unit_price_php`):
   - One buyer order can draw *Penoy* or ducklings from multiple batches, and one batch fulfills multiple buyer orders.

---

### 3.2 Planned Advanced SQL Objects (Targeting Full Marks)

#### 1. Six (6) Complex SQL Views *(Rubric #6: â‰¥ 5 views, 3â€“5 tables each, `WHERE`/`GROUP BY`/`HAVING` â†’ 23â€“25/25 pts)*
1. `vw_batch_candling_yield_summary` â€” Joins **5 tables** (`batches`, `duck_breeds`, `breeder_farms`, `candling_sessions`, `egg_scans`) with `WHERE`, `GROUP BY`, and `HAVING COUNT(scan_id) >= 1`.
2. `vw_manual_review_anomaly_queue` â€” Joins **5 tables** (`egg_scans`, `candling_sessions`, `batches`, `scan_anomaly_detections`, `candling_anomaly_types`) filtering unreviewed / low-confidence scans (`WHERE`).
3. `vw_operator_shift_workload` â€” Joins **4 tables** (`users`, `session_operator_assignments`, `candling_sessions`, `edge_devices`) summarizing operator session load and throughput (`WHERE`, `GROUP BY`, `HAVING`).
4. `vw_breeder_farm_fertility_benchmark` â€” Joins **4 tables** (`breeder_farms`, `batches`, `duck_breeds`, `egg_scans`) comparing supplier flock fertility vs. breed baseline (`GROUP BY`, `HAVING`).
5. `vw_penoy_and_duckling_sales_ledger` â€” Joins **4 tables** (`buyers`, `harvest_orders`, `batch_order_allocations`, `batches`) calculating monthly/batch revenue (`WHERE`, `GROUP BY`, `HAVING`).
6. `vw_station_hardware_efficiency` â€” Joins **4 tables** (`edge_devices`, `candling_sessions`, `egg_scans`, `incubators`/`batches`) measuring ONNX inference latency and sorting volume (`WHERE`, `GROUP BY`).

#### 2. Eight (8) Stored Procedures with Aggregates *(Rubric #7: **7â€“10 procedures** for 23â€“25/25 pts)*
1. `sp_total_hatchery_revenue_by_period(p_start_date, p_end_date, p_product_type)` â€” `SUM()`, `COUNT()`, `AVG()`, `MAX()`
2. `sp_batch_fertility_and_latency_stats(p_batch_code, p_min_confidence)` â€” `COUNT()`, `AVG()`, `MIN()`, `MAX()`
3. `sp_search_farm_performance(p_farm_keyword, p_breed_code, p_min_fertility)` â€” `COUNT()`, `SUM()`, `AVG()` with `LIKE`, `AND`/`OR`
4. `sp_operator_productivity_report(p_role, p_start_date, p_end_date, p_exclude_inactive)` â€” `COUNT()`, `SUM()`, `AVG()` with `AND`/`NOT`
5. `sp_device_inference_health_audit(p_status, p_latency_ceiling_ms)` â€” `AVG()`, `MIN()`, `MAX()`, `COUNT()`
6. `sp_anomaly_occurrence_summary(p_start_date, p_end_date, p_exclude_normal)` â€” `COUNT()`, `AVG()`, `MAX()`
7. `sp_incubator_utilization_and_hatch_rate(p_min_capacity, p_batch_status)` â€” `SUM()`, `AVG()`, `MIN()`, `MAX()`, `COUNT()`
8. `sp_user_audit_activity_window(p_start_date, p_end_date, p_action_keyword)` â€” `COUNT()`, `MIN()`, `MAX()`

#### 3. Seven (7) `BEFORE` / `AFTER` Triggers *(Rubric #8: **5â€“7 effective triggers** for 14â€“15/15 pts)*
1. **`BEFORE INSERT` on `users`** (`trg_users_bi_validate`) â€” Trims/lowercases email, validates email format & non-empty name, blocks duplicate accounts with custom error.
2. **`BEFORE INSERT` on `batches`** (`trg_batches_bi_schedule`) â€” Enforces `initial_egg_count > 0` and auto-calculates `target_hatch_date = set_date + 28 days` from `duck_breeds.incubation_days`.
3. **`BEFORE INSERT` on `egg_scans`** (`trg_egg_scans_bi_routing_guard`) â€” Enforces `confidence BETWEEN 0 AND 1` and automatically forces `routing_action = 'MANUAL_REVIEW'` whenever `confidence < 0.70`.
4. **`AFTER INSERT` on `egg_scans`** (`trg_egg_scans_ai_session_rollup`) â€” Automatically updates parent `candling_sessions` (`total_scanned`, `fertile_count`, `infertile_count`, `manual_review_count`, `avg_inference_ms`).
5. **`AFTER UPDATE` on `egg_scans`** (`trg_egg_scans_au_override_audit`) â€” Automatically logs an immutable `MANUAL_CLASSIFICATION_OVERRIDE` entry into `audit_logs` and reconciles session counters when `final_class` changes.
6. **`BEFORE UPDATE` on `batches`** (`trg_batches_bu_hatch_integrity`) â€” Blocks updates where `hatched_count + unhatched_count > initial_egg_count` or illegal backward stage transitions from `COMPLETED`.
7. **`BEFORE DELETE` on `batches`** (`trg_batches_bd_prevent_active_delete`) â€” Prevents deleting any batch that already has recorded `candling_sessions`, `COMPLETED` status, or finalized `batch_order_allocations`.


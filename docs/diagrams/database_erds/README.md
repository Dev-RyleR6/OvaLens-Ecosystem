# Database Entity-Relationship Diagrams (ERDs)

Place PostgreSQL 16 relational database diagrams, table schemas, and foreign key relationships here (`.svg`, `.png`, `.dbml`).
This document contains the Entity-Relationship Diagrams (ERDs) derived directly from the **OvaLens** production models:

* PostgreSQL 16 Master Central Schema
* SQLite WAL Edge Local Store Schema
1. **PostgreSQL 16 Master Central Schema** — [`backend/app/models/`](file:///d:/Ryle_Gabotero/side_projects/Capstone/backend/app/models/__init__.py)
2. **SQLite WAL Edge Local Store Schema** — [`edge/src/db/local_db.py`](file:///d:/Ryle_Gabotero/side_projects/Capstone/edge/src/db/local_db.py)

---

## 1. PostgreSQL 16 Master Central Schema (`backend/`)

```mermaid
erDiagram
    users {
        UUID user_id PK
        VARCHAR_255 email UK "Unique, indexed"
        VARCHAR_255 hashed_password
        VARCHAR_128 full_name
        ENUM role "ADMIN | MANAGER | OPERATOR"
        BOOLEAN is_active "Default true"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    devices {
        VARCHAR_64 device_id PK
        VARCHAR_128 device_name
        VARCHAR_45 ip_address "Nullable"
        VARCHAR_64 hardware_platform "Default Raspberry Pi 5"
        VARCHAR_64 model_version "Default yolov8n-onnx-v1.0"
        ENUM status "ONLINE | OFFLINE | SCANNING | ERROR"
        TIMESTAMPTZ last_heartbeat "Nullable"
        NUMERIC_5_2 conveyor_speed_cm_s "Default 10.00"
        NUMERIC_5_2 conveyor_dist_cm "Default 25.00"
        INTEGER servo_pulse_ms "Default 250"
        VARCHAR_255 edge_url "Nullable"
        JSON telemetry "Nullable"
        JSON calibration_sync "Nullable"
        TIMESTAMPTZ created_at
    }

    batches {
        VARCHAR_64 batch_id PK
        VARCHAR_64 batch_code UK "Unique, indexed"
        ENUM breed "KAYUMANGGI | ITIM | KHAKI"
        VARCHAR_64 incubator_id
        INTEGER initial_egg_count
        TIMESTAMPTZ set_date
        TIMESTAMPTZ target_hatch_date
        ENUM current_stage "SETTING | DAY_10 | HATCHED | COMPLETED"
        ENUM status "INCUBATING | CANDLING_DUE | COMPLETED | ARCHIVED"
        INTEGER hatched_count "Default 0"
        INTEGER unhatched_count "Default 0"
        TEXT notes "Nullable"
        UUID created_by FK "users.user_id ON DELETE SET NULL"
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    candling_sessions {
        UUID session_id PK
        VARCHAR_64 batch_id FK "batches.batch_id ON DELETE CASCADE"
        VARCHAR_64 device_id FK "devices.device_id ON DELETE RESTRICT"
        ENUM stage "DAY_10"
        VARCHAR_128 operator_name
        UUID operator_id FK "users.user_id ON DELETE SET NULL"
        TIMESTAMPTZ started_at
        TIMESTAMPTZ ended_at "Nullable"
        INTEGER total_scanned "Default 0"
        INTEGER fertile_count "Default 0"
        INTEGER infertile_count "Default 0"
        INTEGER manual_review_count "Default 0"
        NUMERIC_6_2 avg_inference_ms "Default 0.00"
        TIMESTAMPTZ created_at
    }

    egg_scans {
        UUID scan_id PK
        UUID session_id FK "candling_sessions.session_id ON DELETE CASCADE"
        VARCHAR_64 batch_id FK "batches.batch_id ON DELETE CASCADE"
        INTEGER sequence_number
        ENUM final_class "FERTILE | INFERTILE"
        NUMERIC_5_4 confidence
        INTEGER inference_ms
        ENUM routing_action "ACCEPT | REJECT | MANUAL_REVIEW"
        TEXT image_url "Nullable"
        TEXT thumbnail_url "Nullable"
        JSONB detections "Default []"
        INTEGER cradle_index "Nullable"
        NUMERIC_4_2 aspect_ratio "Nullable"
        NUMERIC_5_3 vascular_index "Nullable"
        BOOLEAN is_overridden "Default false"
        TEXT override_reason "Nullable"
        TIMESTAMPTZ overridden_at "Nullable"
        TIMESTAMPTZ scanned_at
        TIMESTAMPTZ synced_at
    }

    audit_logs {
        BIGINT log_id PK "Autoincrement"
        UUID user_id FK "users.user_id ON DELETE SET NULL"
        VARCHAR_64 action "Indexed"
        VARCHAR_64 entity_type
        VARCHAR_64 entity_id
        JSONB details "Default {}"
        VARCHAR_45 ip_address "Nullable"
        TIMESTAMPTZ created_at "Indexed"
    }

    notification_reads {
        UUID read_id PK
        UUID user_id FK "users.user_id ON DELETE CASCADE"
        VARCHAR_128 notification_key "Unique with user_id"
        TIMESTAMPTZ read_at
    }

    hatchery_settings {
        UUID setting_id PK "Singleton facility config"
        INTEGER singleton_key UK "Unique, CHECK singleton_key = 1"
        VARCHAR_128 facility_name
        VARCHAR_128 institution
        NUMERIC_6_2 penoy_unit_price_php "Default 14.00"
        NUMERIC_6_2 duckling_unit_price_php "Default 40.00"
        NUMERIC_6_2 electricity_kwh_rate_php "Default 12.50"
        NUMERIC_6_4 kwh_saved_per_culled_egg "Default 0.2000"
        NUMERIC_4_3 confidence_threshold "Default 0.850"
        NUMERIC_5_2 conveyor_speed_cm_s "Default 10.00"
        NUMERIC_5_2 conveyor_distance_cm "Default 25.00"
        TIMESTAMPTZ updated_at
    }

    users ||--o{ batches : "creates (created_by)"
    users ||--o{ candling_sessions : "operates (operator_id)"
    users ||--o{ audit_logs : "triggers (user_id)"
    users ||--o{ notification_reads : "acknowledges (user_id)"
    devices ||--o{ candling_sessions : "runs (device_id)"
    batches ||--o{ candling_sessions : "undergoes (batch_id)"
    batches ||--o{ egg_scans : "records (batch_id)"
    candling_sessions ||--o{ egg_scans : "captures (session_id)"
```

### Key Constraints & Indexes (`backend/app/models/`)
- **`batches`**:
  - `ck_batches_initial_positive`: `initial_egg_count > 0`
  - `ck_batches_hatch_nonnegative`: `hatched_count >= 0 AND unhatched_count >= 0`
  - `ck_batches_hatch_sum_bound`: `hatched_count + unhatched_count <= initial_egg_count`
- **`candling_sessions`**:
  - `uq_candling_sessions_session_batch (session_id, batch_id)` — enables composite FK integrity from scans
- **`egg_scans`**:
  - `fk_scans_session_batch`: `FOREIGN KEY (session_id, batch_id) REFERENCES candling_sessions(session_id, batch_id) ON DELETE CASCADE`
  - `idx_scans_batch_scanned (batch_id, scanned_at)`
  - `idx_scans_session_class (session_id, final_class)`
  - `idx_scans_session_seq (session_id, sequence_number)`
  - `idx_scans_class_conf (final_class, confidence)`
  - `idx_scans_routing_action (routing_action)`
  - `idx_scans_is_overridden (is_overridden)`
  - `ck_scans_confidence_range`, `ck_scans_inference_nonnegative`, `ck_scans_sequence_positive`
  - Edge ingestion enforces idempotency via PostgreSQL `ON CONFLICT (scan_id) DO NOTHING`.
- **`hatchery_settings`**:
  - `uq_hatchery_settings_singleton (singleton_key)` + `ck_settings_singleton`, `ck_settings_economic_nonnegative`, `ck_settings_conf_range`, `ck_settings_conveyor_positive`
- **`notification_reads`**:
  - `uq_notification_read_user_key (user_id, notification_key)`

---

## 2. SQLite WAL Edge Local Store Schema (`edge/db/local_scans.db`)

The Edge station persists every operator choice, batch draft, candling session, scan image outbox entry, and conveyor recovery checkpoint locally using SQLite with `PRAGMA journal_mode = WAL;`, `PRAGMA synchronous = NORMAL;`, and `PRAGMA foreign_keys = ON;`.

```mermaid
erDiagram
    local_sessions {
        TEXT session_id PK
        TEXT batch_id
        TEXT device_id
        TEXT stage
        TEXT operator_name
        TEXT operator_id
        TEXT started_at
        TEXT ended_at "Nullable"
        INTEGER total_scanned "Default 0"
        INTEGER fertile_count "Default 0"
        INTEGER infertile_count "Default 0"
        INTEGER manual_review_count "Default 0"
        REAL avg_inference_ms "Default 0.0"
        INTEGER defer_sync "Default 0"
        TEXT end_synced_at "Nullable"
        TEXT sync_last_attempt_at "Nullable"
        TEXT sync_error "Nullable"
        INTEGER mark_batch_candled "Default 0"
    }

    local_scans {
        TEXT scan_id PK
        TEXT session_id FK "local_sessions.session_id"
        TEXT batch_id
        INTEGER sequence_number
        TEXT final_class "FERTILE | INFERTILE"
        REAL confidence
        INTEGER inference_ms
        TEXT routing_action "ACCEPT | REJECT | MANUAL_REVIEW"
        TEXT image_path "Nullable"
        TEXT detections_json "Nullable"
        TEXT evidence_json "Nullable"
        TEXT scanned_at
        INTEGER is_synced "Default 0"
        TEXT synced_at "Nullable"
        TEXT image_synced_at "Nullable"
        TEXT image_url "Nullable"
        TEXT image_sync_error "Nullable"
        TEXT image_last_attempt_at "Nullable"
    }

    local_batches {
        TEXT batch_id PK
        TEXT batch_code UK "Unique"
        TEXT breed
        TEXT incubator_id
        INTEGER initial_egg_count
        TEXT set_date
        TEXT notes "Nullable"
        TEXT device_id
        TEXT operator_name
        TEXT operator_id "Nullable"
        TEXT origin "LOCAL | CACHED"
        TEXT created_at
        TEXT synced_at "Nullable"
        TEXT last_attempt_at "Nullable"
        TEXT sync_error "Nullable"
        INTEGER sync_blocked "Default 0"
        TEXT current_stage "Default SETTING"
        TEXT status "Default INCUBATING"
        INTEGER remote_total_scanned "Default 0"
    }

    operator_cache {
        TEXT user_id PK
        TEXT full_name
        TEXT role
    }

    operator_preferences {
        INTEGER id PK "CHECK id = 1"
        TEXT selected_id "Nullable"
        TEXT downloaded_at "Nullable"
    }

    batch_preferences {
        INTEGER id PK "CHECK id = 1"
        TEXT data_json
    }

    machine_journal {
        TEXT device_id PK
        TEXT state_json "Crash recovery & gate checkpoint"
    }

    local_schema_migrations {
        TEXT version PK "e.g. two_class_v1"
    }

    local_batches ||--o{ local_sessions : "logical batch_id"
    local_sessions ||--o{ local_scans : "session_id FK"
    operator_cache ||--o{ local_sessions : "logical operator_id"
```

### Edge SQLite Indexes (`edge/src/db/local_db.py`)
- `idx_scans_sync ON local_scans(is_synced)` — metadata sync outbox scan lookup
- `idx_scan_image_outbox ON local_scans(image_last_attempt_at, scanned_at, scan_id) WHERE is_synced = 1 AND image_path IS NOT NULL AND image_synced_at IS NULL` — independent two-phase photo upload outbox
- `idx_scans_session ON local_scans(session_id)`
- `idx_scans_batch_seq ON local_scans(batch_id, sequence_number)`
- `idx_scans_batch_class ON local_scans(batch_id, final_class, sequence_number)`

---

## 3. Edge-to-Central Synchronization Mapping

| Edge SQLite Table | Sync Direction | Target Backend Endpoint & Table |
| :--- | :--- | :--- |
| `local_batches` | Bidirectional | `POST /api/v1/batches/register` / `GET /api/v1/batches/active?include_ids=...` $\leftrightarrow$ PostgreSQL `batches` |
| `operator_cache` | Pull (Backend $\to$ Edge) | `GET /api/v1/users/operators` (or active roster) $\to$ cached offline |
| `local_sessions` | Push (Edge $\to$ Backend) | `POST /api/v1/sessions` & completion update $\to$ PostgreSQL `candling_sessions` |
| `local_scans` (`is_synced=0`) | Push (Edge $\to$ Backend) | `POST /api/v1/scans/sync` (up to 50/batch, idempotent `ON CONFLICT (scan_id) DO NOTHING`) $\to$ `egg_scans` |
| `local_scans` (`image_synced_at IS NULL`) | Push (Edge $\to$ Backend) | Image upload outbox after metadata sync $\to$ updates `egg_scans.image_url` |

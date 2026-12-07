# OvaLens Ecosystem â€” Database Schema, ERDs & Views

> [!NOTE]
> OvaLens uses a **dual-tier, offline-first relational architecture**:
> 1. **Central Hatchery Database (`hatchery_db`)** â€” **PostgreSQL 16** managed via SQLAlchemy 2.0 ([database.py](../../backend/app/core/database.py), [docker-compose.yml](../../docker-compose.yml)).
> 2. **Edge Station Store (`local_scans.db` / `prototype_scans.db`)** â€” **SQLite 3 (WAL mode)** for zero-latency conveyor persistence and outbox replay ([local_db.py](../../edge/src/db/local_db.py), [sync_worker.py](../../edge/src/sync/sync_worker.py)).

---

## 1. Architecture & Data Synchronization Flow

```mermaid
flowchart LR
    subgraph Edge["Edge Station (SQLite 3 WAL)"]
        LB["local_batches"]
        LS["local_sessions"]
        LSC["local_scans"]
        MJ["machine_journal"]
        OC["operator_cache"]
        IMG_E["edge/db/local_scans/*.jpg"]
    end

    subgraph Sync["BackgroundSyncWorker (3s Poll / 15s Heartbeat)"]
        W1["POST /api/v1/batches/register"]
        W2["POST /api/v1/sessions"]
        W3["POST /api/v1/scans/sync"]
        W4["POST /api/v1/scans/upload-image"]
        W5["PUT /api/v1/sessions/{id}/end"]
        W6["POST /api/v1/devices/{id}/heartbeat"]
    end

    subgraph Central["Central Backend (PostgreSQL 16: hatchery_db)"]
        U["users"]
        D["devices"]
        B["batches"]
        CS["candling_sessions"]
        ES["egg_scans"]
        AL["audit_logs"]
        HS["hatchery_settings"]
        IMG_C["storage/candling_scans/*.jpg"]
        BKP["backups/*.json.gz"]
    end

    LB --> W1 --> B
    LS --> W2 --> CS
    LSC --> W3 --> ES
    IMG_E --> W4 --> IMG_C
    W4 --> ES
    LS --> W5 --> CS
    MJ -.-> W6 --> D
    U -. "GET /api/v1/operators" .-> OC
    B -. "GET /api/v1/batches/active" .-> LB
    Central --> BKP
```

---

## 2. Central Database Schema â€” PostgreSQL 16 (`hatchery_db`)

### 2.1 Entity-Relationship Diagram (PostgreSQL 16)

```mermaid
erDiagram
    users ||--o{ batches : "creates (created_by)"
    users ||--o{ candling_sessions : "operates (operator_id)"
    users ||--o{ audit_logs : "performs (user_id)"
    devices ||--o{ candling_sessions : "executes (device_id)"
    batches ||--o{ candling_sessions : "undergoes (batch_id)"
    batches ||--o{ egg_scans : "contains (batch_id)"
    candling_sessions ||--o{ egg_scans : "records (session_id)"

    users {
        uuid user_id PK "UUID v4"
        varchar email UK "VARCHAR(255) NOT NULL"
        varchar hashed_password "VARCHAR(255) NOT NULL"
        varchar full_name "VARCHAR(128) NOT NULL"
        userrole role "DEFAULT OPERATOR"
        boolean is_active "DEFAULT true"
        timestamptz created_at
        timestamptz updated_at
    }

    devices {
        varchar device_id PK "VARCHAR(64)"
        varchar device_name "VARCHAR(128) NOT NULL"
        varchar ip_address "VARCHAR(45) NULL"
        varchar hardware_platform "VARCHAR(64) DEFAULT Raspberry Pi 5"
        varchar model_version "VARCHAR(64) DEFAULT yolov8n-onnx-v1.0"
        devicestatus status "DEFAULT OFFLINE"
        timestamptz last_heartbeat "NULL"
        numeric conveyor_speed_cm_s "NUMERIC(5,2) DEFAULT 10.00"
        numeric conveyor_dist_cm "NUMERIC(5,2) DEFAULT 25.00"
        integer servo_pulse_ms "DEFAULT 250"
        varchar edge_url "VARCHAR(255) NULL"
        json telemetry "Live hardware/AI JSON"
        timestamptz created_at
    }

    batches {
        varchar batch_id PK "VARCHAR(64)"
        varchar batch_code UK "VARCHAR(64) NOT NULL"
        duckbreed breed "NOT NULL"
        varchar incubator_id "VARCHAR(64) NOT NULL"
        integer initial_egg_count "NOT NULL"
        timestamptz set_date "NOT NULL"
        timestamptz target_hatch_date "set_date + 28 days"
        batchstage current_stage "DEFAULT SETTING"
        batchstatus status "DEFAULT INCUBATING"
        integer hatched_count "DEFAULT 0"
        integer unhatched_count "DEFAULT 0"
        text notes "NULL"
        uuid created_by FK "NULL ON DELETE SET NULL"
        timestamptz created_at
        timestamptz updated_at
    }

    candling_sessions {
        uuid session_id PK "Edge-generated UUID"
        varchar batch_id FK "ON DELETE CASCADE"
        varchar device_id FK "ON DELETE RESTRICT"
        candlingstage stage "DAY_10"
        varchar operator_name "VARCHAR(128) NOT NULL"
        uuid operator_id FK "NULL ON DELETE SET NULL"
        timestamptz started_at "NOT NULL"
        timestamptz ended_at "NULL until closed"
        integer total_scanned "Rollup cache DEFAULT 0"
        integer fertile_count "Rollup cache DEFAULT 0"
        integer infertile_count "Rollup cache DEFAULT 0"
        integer manual_review_count "Rollup cache DEFAULT 0"
        numeric avg_inference_ms "NUMERIC(6,2) DEFAULT 0.00"
        timestamptz created_at
    }

    egg_scans {
        uuid scan_id PK "Edge-generated UUID"
        uuid session_id FK "ON DELETE CASCADE"
        varchar batch_id FK "ON DELETE CASCADE"
        integer sequence_number "1-based run sequence"
        fertilityclass final_class "FERTILE or INFERTILE"
        numeric confidence "NUMERIC(5,4) 0.0000-1.0000"
        integer inference_ms "Latency in ms"
        routingaction routing_action "ACCEPT, REJECT, MANUAL_REVIEW"
        text image_url "NULL or /storage/{scan_id}.jpg"
        text thumbnail_url "NULL or /storage/{scan_id}.jpg"
        jsonb detections "Bounding boxes array"
        integer cradle_index "NULL holder index"
        numeric aspect_ratio "NUMERIC(4,2) NULL"
        numeric vascular_index "NUMERIC(5,3) NULL"
        boolean is_overridden "DEFAULT false"
        text override_reason "NULL"
        timestamptz overridden_at "NULL"
        timestamptz scanned_at "NOT NULL"
        timestamptz synced_at
    }

    audit_logs {
        bigint log_id PK "BIGSERIAL AUTOINCREMENT"
        uuid user_id FK "NULL ON DELETE SET NULL"
        varchar action "VARCHAR(64) NOT NULL"
        varchar entity_type "Polymorphic target type"
        varchar entity_id "Polymorphic target ID"
        jsonb details "Event context payload"
        varchar ip_address "VARCHAR(45) NULL"
        timestamptz created_at
    }

    hatchery_settings {
        uuid setting_id PK "Singleton row UUID"
        varchar facility_name "VARCHAR(128)"
        varchar institution "VARCHAR(128)"
        numeric penoy_unit_price_php "NUMERIC(6,2) DEFAULT 14.00"
        numeric duckling_unit_price_php "NUMERIC(6,2) DEFAULT 40.00"
        numeric electricity_kwh_rate_php "NUMERIC(6,2) DEFAULT 12.50"
        numeric kwh_saved_per_culled_egg "NUMERIC(6,4) DEFAULT 0.2000"
        numeric confidence_threshold "NUMERIC(4,3) DEFAULT 0.850"
        numeric conveyor_speed_cm_s "NUMERIC(5,2) DEFAULT 10.00"
        numeric conveyor_distance_cm "NUMERIC(5,2) DEFAULT 25.00"
        timestamptz updated_at
    }
```

> [!IMPORTANT]
> `audit_logs` also maintains a **logical polymorphic association** via `(entity_type, entity_id)` referencing `SCAN` (`egg_scans.scan_id`), `BATCH` (`batches.batch_id`), `HATCHERY_SETTINGS` (`hatchery_settings.setting_id`), `BACKUP` (archive filename), or `SYSTEM` (`OVALENS-CORE`).

---

### 2.2 PostgreSQL Native `ENUM` Types

Defined across [app/models/](../../backend/app/models/__init__.py) and enforced in PostgreSQL via [migrations.py](../../backend/app/core/migrations.py) and [migrate_to_two_classes.py](../../scripts/migrate_to_two_classes.py):

| PostgreSQL Type | Allowed Values | Used In | Domain Notes |
| :--- | :--- | :--- | :--- |
| `userrole` | `ADMIN`, `MANAGER`, `OPERATOR` | `users.role` | RBAC permission tiers |
| `devicestatus` | `ONLINE`, `OFFLINE`, `SCANNING`, `ERROR` | `devices.status` | Updated via 15s edge heartbeat or `/live` probe |
| `duckbreed` | `KAYUMANGGI`, `ITIM`, `KHAKI` | `batches.breed` | Drives breed fertility & hatch viability baselines |
| `batchstage` | `SETTING`, `DAY_10`, `HATCHED`, `COMPLETED` | `batches.current_stage` | `DAY_18`/`DAY_25` retired in two-class migration |
| `batchstatus` | `INCUBATING`, `CANDLING_DUE`, `COMPLETED`, `ARCHIVED` | `batches.status` | Milestone engine flags `CANDLING_DUE` at â‰¥ 10 days |
| `candlingstage` | `DAY_10` | `candling_sessions.stage` | Single Day-10 candling checkpoint contract |
| `fertilityclass` | `FERTILE`, `INFERTILE` | `egg_scans.final_class` | Binary biological label (`ABNORMAL` merged into `INFERTILE`) |
| `routingaction` | `ACCEPT`, `REJECT`, `MANUAL_REVIEW` | `egg_scans.routing_action` | `MANUAL_REVIEW` added via startup migration for low-confidence scans |

---

### 2.3 Detailed Table Specifications (PostgreSQL)

#### 1. `users` ([user.py](../../backend/app/models/user.py))
| Column | Type | Nullable | Default | Constraints / Indexes |
| :--- | :--- | :---: | :--- | :--- |
| `user_id` | `UUID` | No | `uuid4()` | `PRIMARY KEY` |
| `email` | `VARCHAR(255)` | No | â€” | `UNIQUE`, `ix_users_email` |
| `hashed_password` | `VARCHAR(255)` | No | â€” | Bcrypt hash |
| `full_name` | `VARCHAR(128)` | No | â€” | Displayed in operator roster & PDF certificates |
| `role` | `ENUM(userrole)` | No | `'OPERATOR'` | `ADMIN`, `MANAGER`, `OPERATOR` |
| `is_active` | `BOOLEAN` | No | `TRUE` | Filters `/api/v1/operators` active staff roster |
| `created_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | â€” |
| `updated_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | Auto-updated via ORM `onupdate` |

#### 2. `devices` ([device.py](../../backend/app/models/device.py))
| Column | Type | Nullable | Default | Constraints / Notes |
| :--- | :--- | :---: | :--- | :--- |
| `device_id` | `VARCHAR(64)` | No | â€” | `PRIMARY KEY` (e.g., `STATION-01-RP5`) |
| `device_name` | `VARCHAR(128)` | No | â€” | Human-readable station label |
| `ip_address` | `VARCHAR(45)` | Yes | `NULL` | IPv4 / IPv6 |
| `hardware_platform` | `VARCHAR(64)` | No | `'Raspberry Pi 5'` | Host platform descriptor |
| `model_version` | `VARCHAR(64)` | No | `'yolov8n-onnx-v1.0'` | Active ONNX weight identifier |
| `status` | `ENUM(devicestatus)` | No | `'OFFLINE'` | Station liveness state |
| `last_heartbeat` | `TIMESTAMPTZ` | Yes | `NULL` | Last `/heartbeat` or `/live` contact |
| `conveyor_speed_cm_s` | `NUMERIC(5,2)` | No | `10.00` | Calibration speed (cm/s) |
| `conveyor_dist_cm` | `NUMERIC(5,2)` | No | `25.00` | Camera-to-diverter travel distance (cm) |
| `servo_pulse_ms` | `INTEGER` | No | `250` | Diverter actuation pulse duration (ms) |
| `edge_url` | `VARCHAR(255)` | Yes | `NULL` | Added in `migrations.py` (e.g. `http://127.0.0.1:8008`) |
| `telemetry` | `JSON` | Yes | `NULL` | Added in `migrations.py`; full live diagnostics snapshot |
| `created_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | â€” |

#### 3. `batches` ([batch.py](../../backend/app/models/batch.py))
| Column | Type | Nullable | Default | Constraints / Indexes |
| :--- | :--- | :---: | :--- | :--- |
| `batch_id` | `VARCHAR(64)` | No | â€” | `PRIMARY KEY` |
| `batch_code` | `VARCHAR(64)` | No | â€” | `UNIQUE`, `ix_batches_batch_code` |
| `breed` | `ENUM(duckbreed)` | No | â€” | `KAYUMANGGI`, `ITIM`, `KHAKI` |
| `incubator_id` | `VARCHAR(64)` | No | â€” | Setter/Incubator unit ID |
| `initial_egg_count` | `INTEGER` | No | â€” | Total eggs set on Day 0 |
| `set_date` | `TIMESTAMPTZ` | No | â€” | Incubation start timestamp |
| `target_hatch_date` | `TIMESTAMPTZ` | No | â€” | `set_date + 28 days` |
| `current_stage` | `ENUM(batchstage)` | No | `'SETTING'` | `SETTING` â†’ `DAY_10` â†’ `HATCHED` / `COMPLETED` |
| `status` | `ENUM(batchstatus)` | No | `'INCUBATING'` | `ix_batches_status` |
| `hatched_count` | `INTEGER` | No | `0` | Must be `<= initial_egg_count` (app-validated) |
| `unhatched_count` | `INTEGER` | No | `0` | Populated at Day-28 hatch finalization |
| `notes` | `TEXT` | Yes | `NULL` | Free-text and appended `[Final Hatch]` notes |
| `created_by` | `UUID` | Yes | `NULL` | `FK â†’ users.user_id ON DELETE SET NULL` |
| `created_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | â€” |
| `updated_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | Auto-updated via ORM `onupdate` |

#### 4. `candling_sessions` ([session.py](../../backend/app/models/session.py))
| Column | Type | Nullable | Default | Constraints / Indexes |
| :--- | :--- | :---: | :--- | :--- |
| `session_id` | `UUID` | No | â€” | `PRIMARY KEY` (minted on Edge) |
| `batch_id` | `VARCHAR(64)` | No | â€” | `FK â†’ batches.batch_id ON DELETE CASCADE`, `ix_candling_sessions_batch_id` |
| `device_id` | `VARCHAR(64)` | No | â€” | `FK â†’ devices.device_id ON DELETE RESTRICT` |
| `stage` | `ENUM(candlingstage)` | No | â€” | `'DAY_10'` |
| `operator_name` | `VARCHAR(128)` | No | â€” | Captured operator name snapshot |
| `operator_id` | `UUID` | Yes | `NULL` | `FK â†’ users.user_id ON DELETE SET NULL` (added in `migrations.py`) |
| `started_at` | `TIMESTAMPTZ` | No | â€” | Run start timestamp |
| `ended_at` | `TIMESTAMPTZ` | Yes | `NULL` | Must be timezone-aware and `>= started_at` |
| `total_scanned` | `INTEGER` | No | `0` | Recomputed on `/scans/sync` & `/override` |
| `fertile_count` | `INTEGER` | No | `0` | Recomputed rollup counter |
| `infertile_count` | `INTEGER` | No | `0` | Recomputed rollup counter |
| `manual_review_count` | `INTEGER` | No | `0` | Added in `migrations.py`; recomputed rollup counter |
| `avg_inference_ms` | `NUMERIC(6,2)` | No | `0.00` | Mean inference latency (ms) |
| `created_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | â€” |

*Computed ORM Properties on `CandlingSessionModel`* ([session_metrics.py](../../backend/app/core/session_metrics.py)):
- `duration_seconds`: `(ended_at - started_at).total_seconds()` when closed and valid.
- `eggs_per_minute`: `round((total_scanned / duration_seconds) * 60, 2)`.

#### 5. `egg_scans` ([scan.py](../../backend/app/models/scan.py))
| Column | Type | Nullable | Default | Constraints / Indexes |
| :--- | :--- | :---: | :--- | :--- |
| `scan_id` | `UUID` | No | â€” | `PRIMARY KEY` (idempotent ingestion key: `ON CONFLICT DO NOTHING`) |
| `session_id` | `UUID` | No | â€” | `FK â†’ candling_sessions.session_id ON DELETE CASCADE`, `ix_egg_scans_session_id` |
| `batch_id` | `VARCHAR(64)` | No | â€” | `FK â†’ batches.batch_id ON DELETE CASCADE`, `ix_egg_scans_batch_id` |
| `sequence_number` | `INTEGER` | No | â€” | 1-based egg index within session |
| `final_class` | `ENUM(fertilityclass)` | No | â€” | `FERTILE` or `INFERTILE` |
| `confidence` | `NUMERIC(5,4)` | No | â€” | Model confidence score (`0.0000`â€“`1.0000`) |
| `inference_ms` | `INTEGER` | No | â€” | ONNX Runtime latency in ms |
| `routing_action` | `ENUM(routingaction)` | No | â€” | `ACCEPT`, `REJECT`, `MANUAL_REVIEW` |
| `image_url` | `TEXT` | Yes | `NULL` | Populated by `/scans/upload-image` (`SELECT ... FOR UPDATE`) |
| `thumbnail_url` | `TEXT` | Yes | `NULL` | Currently mirrors `image_url` |
| `detections` | `JSONB` | No | `'[]'` | Bounding-box array (`bbox`, `class`, `confidence`) |
| `cradle_index` | `INTEGER` | Yes | `NULL` | Physical egg holder/cradle slot index (`migrations.py`) |
| `aspect_ratio` | `NUMERIC(4,2)` | Yes | `NULL` | Egg geometry aspect ratio (`migrations.py`) |
| `vascular_index` | `NUMERIC(5,3)` | Yes | `NULL` | Computed blood-vessel density metric (`migrations.py`) |
| `is_overridden` | `BOOLEAN` | No | `FALSE` | Human-in-the-loop override flag (`migrations.py`) |
| `override_reason` | `TEXT` | Yes | `NULL` | Operator justification (`migrations.py`) |
| `overridden_at` | `TIMESTAMPTZ` | Yes | `NULL` | Override timestamp (`migrations.py`) |
| `scanned_at` | `TIMESTAMPTZ` | No | â€” | Edge capture timestamp |
| `synced_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | Central ingestion timestamp |

#### 6. `audit_logs` ([audit.py](../../backend/app/models/audit.py))
| Column | Type | Nullable | Default | Constraints / Indexes |
| :--- | :--- | :---: | :--- | :--- |
| `log_id` | `BIGINT` | No | `autoincrement` | `PRIMARY KEY` |
| `user_id` | `UUID` | Yes | `NULL` | `FK â†’ users.user_id ON DELETE SET NULL` |
| `action` | `VARCHAR(64)` | No | â€” | `ix_audit_logs_action` (e.g. `MANUAL_CLASSIFICATION_OVERRIDE`, `BATCH_CREATED`, `SETTINGS_UPDATED`, `DATABASE_BACKUP_CREATED`, `SYSTEM_INITIALIZED`) |
| `entity_type` | `VARCHAR(64)` | No | â€” | `SCAN`, `BATCH`, `HATCHERY_SETTINGS`, `BACKUP`, `SYSTEM` |
| `entity_id` | `VARCHAR(64)` | No | â€” | Target primary key or filename string |
| `details` | `JSONB` | No | `'{}'` | Structured before/after audit metadata |
| `ip_address` | `VARCHAR(45)` | Yes | `NULL` | Client IPv4/IPv6 |
| `created_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | `ix_audit_logs_created_at` |

#### 7. `hatchery_settings` ([settings.py](../../backend/app/models/settings.py))
Singleton table auto-provisioned on first read via `_get_or_create_settings()`:

| Column | Type | Nullable | Default | Purpose |
| :--- | :--- | :---: | :--- | :--- |
| `setting_id` | `UUID` | No | `uuid4()` | `PRIMARY KEY` |
| `facility_name` | `VARCHAR(128)` | No | `'Foundation University Automated Hatchery'` | Report & UI branding |
| `institution` | `VARCHAR(128)` | No | `'Foundation University - Dumaguete City'` | Certificate header branding |
| `penoy_unit_price_php` | `NUMERIC(6,2)` | No | `14.00` | Day-10 infertile *Penoy* salvage unit price (PHP) |
| `duckling_unit_price_php` | `NUMERIC(6,2)` | No | `40.00` | Hatched duckling unit price (PHP) |
| `electricity_kwh_rate_php` | `NUMERIC(6,2)` | No | `12.50` | Utility rate (PHP/kWh) |
| `kwh_saved_per_culled_egg` | `NUMERIC(6,4)` | No | `0.2000` | Thermal energy saved per culled egg (Days 10â€“28) |
| `confidence_threshold` | `NUMERIC(4,3)` | No | `0.850` | AI acceptance confidence floor |
| `conveyor_speed_cm_s` | `NUMERIC(5,2)` | No | `10.00` | Default conveyor speed (cm/s) |
| `conveyor_distance_cm` | `NUMERIC(5,2)` | No | `25.00` | Default travel distance (cm) |
| `updated_at` | `TIMESTAMPTZ` | Yes | `now(utc)` | Auto-updated via ORM `onupdate` |

---

### 2.4 PostgreSQL Index Catalog

| Table | Index Name | Columns | Purpose |
| :--- | :--- | :--- | :--- |
| `users` | `ix_users_email` (UNIQUE) | `(email)` | Auth lookup & uniqueness |
| `batches` | `ix_batches_batch_code` (UNIQUE) | `(batch_code)` | Duplicate batch code prevention |
| `batches` | `ix_batches_status` | `(status)` | Active/incubating milestone queries |
| `candling_sessions` | `ix_candling_sessions_batch_id` | `(batch_id)` | Batch session history joins |
| `egg_scans` | `ix_egg_scans_session_id` | `(session_id)` | Session rollup aggregations |
| `egg_scans` | `ix_egg_scans_batch_id` | `(batch_id)` | Batch scan filtering |
| `egg_scans` | `idx_scans_batch_scanned` | `(batch_id, scanned_at)` | Chronological scan explorer & CSV export |
| `egg_scans` | `idx_scans_session_class` | `(session_id, final_class)` | Per-session class counts |
| `egg_scans` | `idx_scans_class_conf` | `(final_class, confidence)` | Confidence tier filtering (`HIGH`, `MID`, `LOW`) |
| `egg_scans` | `idx_scans_routing_action` | `(routing_action)` | `MANUAL_REVIEW` queue lookup |
| `egg_scans` | `idx_scans_is_overridden` | `(is_overridden)` | Human-in-the-loop override filtering |
| `audit_logs` | `ix_audit_logs_action` | `(action)` | Audit action filtering |
| `audit_logs` | `ix_audit_logs_created_at` | `(created_at)` | Reverse-chronological security trail |

---

## 3. Edge Station Database Schema â€” SQLite 3 WAL (`local_scans.db`)

Defined in [local_db.py](../../edge/src/db/local_db.py) (and instantiated separately as `prototype_scans.db` in [vision.py](../../firmware/prototype/vision.py)).

**Connection Pragmas & Locking**:
- `PRAGMA journal_mode = WAL;`
- `PRAGMA synchronous = NORMAL;`
- `PRAGMA foreign_keys = ON;`
- `PRAGMA cache_size = -8000;` (~8 MB page cache)
- `PRAGMA mmap_size = 268435456;` (256 MB memory-mapped I/O)
- `PRAGMA temp_store = MEMORY;`
- Cross-process byte locks: `local_scans.db.lock` (storage critical section) and `local_scans.db.operator.lock` (single active station UI guard).

### 3.1 Entity-Relationship Diagram (Edge SQLite WAL)

```mermaid
erDiagram
    local_batches ||..o{ local_sessions : "logical batch_id"
    local_batches ||..o{ local_scans : "logical batch_id"
    operator_cache ||..o{ local_batches : "logical operator_id"
    operator_cache ||..o{ local_sessions : "logical operator_id"
    operator_cache ||..o| operator_preferences : "selected_id"
    local_sessions ||--o{ local_scans : "FK session_id"

    local_batches {
        text batch_id PK
        text batch_code UK "NOT NULL"
        text breed "NOT NULL"
        text incubator_id "NOT NULL"
        integer initial_egg_count "NOT NULL"
        text set_date "ISO-8601"
        text notes "NULL"
        text device_id "NOT NULL"
        text operator_name "NOT NULL"
        text operator_id "NULL"
        text origin "LOCAL or CACHED"
        text created_at "ISO-8601"
        text synced_at "NULL until registered"
        text last_attempt_at "NULL"
        text sync_error "NULL"
        integer sync_blocked "DEFAULT 0"
    }

    local_sessions {
        text session_id PK
        text batch_id "NOT NULL"
        text device_id "NOT NULL"
        text stage "DAY_10"
        text operator_name "NOT NULL"
        text operator_id "NULL"
        text started_at "ISO-8601"
        text ended_at "NULL while open"
        integer total_scanned "DEFAULT 0"
        integer fertile_count "DEFAULT 0"
        integer infertile_count "DEFAULT 0"
        integer manual_review_count "DEFAULT 0"
        real avg_inference_ms "DEFAULT 0.0"
        integer defer_sync "DEFAULT 0 (draft mode)"
        text end_synced_at "NULL until PUT /end ack"
        text sync_last_attempt_at "NULL"
        text sync_error "NULL"
    }

    local_scans {
        text scan_id PK
        text session_id FK "REFERENCES local_sessions"
        text batch_id "NOT NULL"
        integer sequence_number "NOT NULL >= 1"
        text final_class "FERTILE or INFERTILE"
        real confidence "0.0 - 1.0"
        integer inference_ms "NOT NULL >= 0"
        text routing_action "ACCEPT, REJECT, MANUAL_REVIEW"
        text image_path "Local JPEG path"
        text detections_json "JSON array string"
        text evidence_json "Latch verification JSON"
        text scanned_at "ISO-8601"
        integer is_synced "0 or 1 (metadata ack)"
        text synced_at "ISO-8601"
        text image_synced_at "NULL until photo ack"
        text image_url "Backend /storage URL"
        text image_sync_error "NULL"
        text image_last_attempt_at "NULL"
    }

    machine_journal {
        text device_id PK
        text state_json "Serialized station state"
    }

    operator_cache {
        text user_id PK
        text full_name "NOT NULL"
        text role "ADMIN, MANAGER, OPERATOR"
    }

    operator_preferences {
        integer id PK "CHECK (id = 1)"
        text selected_id "Active user_id"
        text downloaded_at "Roster sync timestamp"
    }

    batch_preferences {
        integer id PK "CHECK (id = 1)"
        text data_json "Last selected batch & target"
    }

    local_schema_migrations {
        text version PK "e.g. two_class_v1"
    }
```

### 3.2 Edge SQLite Indexes (Including Partial Outbox Index)

| Index Name | Table | Definition | Purpose |
| :--- | :--- | :--- | :--- |
| `idx_scans_sync` | `local_scans` | `(is_synced)` | Fast polling of unsynced scan metadata |
| `idx_scan_image_outbox` | `local_scans` | `(image_last_attempt_at, scanned_at, scan_id) WHERE is_synced = 1 AND image_path IS NOT NULL AND image_synced_at IS NULL` | Partial index powering the durable photo upload outbox |
| `idx_scans_session` | `local_scans` | `(session_id)` | Session scan lookups & draft discard deletes |
| `idx_scans_batch_seq` | `local_scans` | `(batch_id, sequence_number)` | Ordered local UI scan table & CSV export |
| `idx_scans_batch_class` | `local_scans` | `(batch_id, final_class, sequence_number)` | Filtered local batch explorer |

---

## 4. Database Views, Virtual Projections & Analytical Queries

> [!NOTE]
> Neither PostgreSQL nor SQLite defines native `CREATE VIEW`, `CREATE MATERIALIZED VIEW`, or `CREATE TRIGGER` objects in DDL. Instead, OvaLens implements **ORM-level virtual views** in the service layer so business logic deliberately aggregates immutable `egg_scans` rows rather than trusting mutable session rollup caches ([scan_metrics.py](../../backend/app/services/scan_metrics.py)).

### 4.1 Existing Application Virtual Views

| Virtual View / Projection | Source File | Underlying Join / Filter Logic | Consumers |
| :--- | :--- | :--- | :--- |
| **Canonical Scan Totals (`scan_totals`)** | [scan_metrics.py](../../backend/app/services/scan_metrics.py#L8-L31) | `egg_scans JOIN batches` filtered by optional `(batch_id, breed, status, session_id)`. Flags `manual_review` whenever `routing_action = 'MANUAL_REVIEW' OR (confidence < 0.70 AND is_overridden = FALSE)`. | Batch summaries, deep analytics, mortality trends, economic yield |
| **Hatchery Overview KPIs** | [analytics_service.py](../../backend/app/services/analytics_service.py#L24-L54) | Aggregates total/fertile/infertile scans, `AVG(inference_ms)`, `SUM(hatched_count)`, `SUM(initial_egg_count)`, and active batches (`INCUBATING`, `CANDLING_DUE`). | `GET /api/v1/analytics/overview` |
| **Breed Performance Matrix** | [analytics_service.py](../../backend/app/services/analytics_service.py#L57-L85) | Groups `batches` and `egg_scans JOIN batches` across `KAYUMANGGI`, `ITIM`, `KHAKI` for fertility % and Day-28 hatchability %. | `GET /api/v1/analytics/breed-comparison`, `/mortality-progression` |
| **Economic & Penoy Salvage Yield** | [analytics_service.py](../../backend/app/services/analytics_service.py#L102-L131) | Combines `scan_totals.infertile`, `SUM(batches.hatched_count)`, and `hatchery_settings` unit rates to compute Penoy cash salvage + electricity saved + duckling revenue. | `GET /api/v1/analytics/economic-yield` |
| **Biological Hatch Forecast** | [forecast_service.py](../../backend/app/services/forecast_service.py#L21-L147) | Projects Day-28 hatched ducklings from Day-10 `egg_scans` fertility scaled by breed post-Day-10 survival (`KAYUMANGGI`: 89%, `KHAKI`: 86.5%, `ITIM`: 84%) and flags `OPTIMAL` / `WARNING` (-8%) / `CRITICAL` (-15%) anomalies. | `GET /api/v1/batches/{id}/forecast` |
| **Active Staff Attribution Roster** | [operators.py](../../backend/app/api/v1/endpoints/operators.py#L11-L15) | Projects `(user_id, full_name, role)` from `users WHERE is_active = TRUE ORDER BY full_name, user_id`. | `GET /api/v1/operators` â†’ cached in Edge `operator_cache` |
| **Edge Unified Sync Status Projection** | [local_db.py](../../edge/src/db/local_db.py#L381-L415) | Computes composite boolean `(is_synced = 1 AND (COALESCE(image_path, '') = '' OR image_synced_at IS NOT NULL)) AS is_synced` so a scan only shows synced once **both** metadata and JPEG evidence are acknowledged. | Edge UI scan table & CSV exports |

### 4.2 Equivalent PostgreSQL `CREATE VIEW` DDL (For pgAdmin / Adminer / BI Tools)

If you want to materialize or query these projections directly in PostgreSQL (`ovalens_pgadmin` on `:5050` or `ovalens_adminer` on `:8080`), these SQL views match the exact application semantics:

```sql
-- 1. Canonical Batch Summary & Economic Salvage View
CREATE OR REPLACE VIEW vw_batch_candling_summary AS
SELECT
    b.batch_id,
    b.batch_code,
    b.breed,
    b.incubator_id,
    b.initial_egg_count,
    b.set_date,
    b.target_hatch_date,
    b.current_stage,
    b.status,
    b.hatched_count,
    b.unhatched_count,
    COUNT(s.scan_id) AS total_scanned,
    COALESCE(SUM(CASE WHEN s.final_class = 'FERTILE' THEN 1 ELSE 0 END), 0) AS fertile_count,
    COALESCE(SUM(CASE WHEN s.final_class = 'INFERTILE' THEN 1 ELSE 0 END), 0) AS infertile_count,
    COALESCE(SUM(CASE WHEN s.routing_action = 'MANUAL_REVIEW'
                        OR (s.confidence < 0.70 AND s.is_overridden = FALSE)
                      THEN 1 ELSE 0 END), 0) AS manual_review_count,
    ROUND(
        CASE WHEN COUNT(s.scan_id) > 0
             THEN (SUM(CASE WHEN s.final_class = 'FERTILE' THEN 1 ELSE 0 END)::numeric / COUNT(s.scan_id)) * 100
             ELSE 0 END, 2
    ) AS fertility_rate_pct,
    ROUND(
        CASE WHEN b.initial_egg_count > 0
             THEN (b.hatched_count::numeric / b.initial_egg_count) * 100
             ELSE 0 END, 2
    ) AS hatchability_rate_pct,
    ROUND(COALESCE(AVG(s.inference_ms), 0)::numeric, 2) AS avg_inference_ms
FROM batches b
LEFT JOIN egg_scans s ON s.batch_id = b.batch_id
GROUP BY b.batch_id;

-- 2. Human-in-the-Loop Manual Review Queue View
CREATE OR REPLACE VIEW vw_manual_review_queue AS
SELECT
    s.scan_id,
    s.batch_id,
    b.batch_code,
    s.session_id,
    cs.device_id,
    cs.operator_name,
    s.sequence_number,
    s.final_class,
    s.confidence,
    s.routing_action,
    s.is_overridden,
    s.override_reason,
    s.overridden_at,
    s.image_url,
    s.scanned_at
FROM egg_scans s
JOIN batches b ON b.batch_id = s.batch_id
JOIN candling_sessions cs ON cs.session_id = s.session_id
WHERE s.routing_action = 'MANUAL_REVIEW'
   OR (s.confidence < 0.70 AND s.is_overridden = FALSE);

-- 3. Breed Fertility & Hatchability Benchmark View
CREATE OR REPLACE VIEW vw_breed_performance AS
SELECT
    b.breed,
    COUNT(DISTINCT b.batch_id) AS batch_count,
    COALESCE(SUM(DISTINCT b.initial_egg_count), 0) AS initial_eggs,
    COUNT(s.scan_id) AS scanned_eggs,
    COALESCE(SUM(CASE WHEN s.final_class = 'FERTILE' THEN 1 ELSE 0 END), 0) AS fertile_count,
    COALESCE(SUM(CASE WHEN s.final_class = 'INFERTILE' THEN 1 ELSE 0 END), 0) AS infertile_penoy_count,
    COALESCE(SUM(DISTINCT b.hatched_count), 0) AS hatched_ducklings
FROM batches b
LEFT JOIN egg_scans s ON s.batch_id = b.batch_id
GROUP BY b.breed;
```

---

## 5. Semi-Structured JSON / JSONB Column Schemas

| Column | Type | Structure & Example Keys |
| :--- | :--- | :--- |
| `egg_scans.detections` / `local_scans.detections_json` | `JSONB` / `TEXT` | `[{"bbox": [0.50, 0.50, 0.42, 0.58], "class": "FERTILE", "confidence": 0.964, "verification": {"seconds": 1.5, "frames": 8, "minimum_confidence": 0.91}}]` |
| `local_scans.evidence_json` | `TEXT` | Stationary capture stability proof: `{"seconds": 1.52, "frames": 10, "minimum_confidence": 0.89}` |
| `devices.telemetry` | `JSON` | `{hostname, ip_address, hardware_platform, camera: {index, identity, resolution, fps, is_mock, status}, ai_model: {engine_type, model_version, sort_confidence, iou_threshold}, iot_rig: {rig_profile, conveyor_port, is_connected, holder_steps, sorter_steps, fertile_angle, infertile_angle, board_state}, storage: {unsynced_scans, mode}, active_batch_code, active_operator, status}` |
| `audit_logs.details` | `JSONB` | Override: `{previous_class, new_class, reason, batch_id, sequence_number}`<br>Edge Batch: `{source: "EDGE", device_id, operator_name, operator_id}`<br>Settings: `{updated_fields: [...], updated_by}`<br>Backup: `{filename, file_size_kb, triggered_by}` |
| `machine_journal.state_json` | `TEXT` | Durable local hardware/station recovery journal keyed by `device_id` |
| `batch_preferences.data_json` | `TEXT` | `{batch_id, breed, incubator_id, operator, egg_count}` |

---

## 6. Migrations, Backups & Planned Schema Evolution

1. **Startup Idempotent Migrations** ([migrations.py](../../backend/app/core/migrations.py)):
   - Automatically runs after `Base.metadata.create_all(bind=engine)` in [main.py](../../backend/app/main.py).
   - Safely applies `ALTER TYPE routingaction ADD VALUE IF NOT EXISTS 'MANUAL_REVIEW'`, adds `operator_id` and `manual_review_count` to `candling_sessions`, adds override & physical tracking columns (`is_overridden`, `override_reason`, `overridden_at`, `cradle_index`, `aspect_ratio`, `vascular_index`) + indexes to `egg_scans`, and adds `edge_url` + `telemetry` to `devices`.
2. **Legacy 3-Class â†’ 2-Class Contract Migration** ([migrate_to_two_classes.py](../../scripts/migrate_to_two_classes.py) & `local_schema_migrations` in [local_db.py](../../edge/src/db/local_db.py#L195-L218)):
   - Re-mapped legacy `ABNORMAL` scans into `INFERTILE`, rolled `abnormal_count` into `infertile_count`, dropped `abnormal_count`, and restricted candling stages strictly to `DAY_10`.
3. **Compressed Snapshot Backups** ([backup_service.py](../../backend/app/services/backup_service.py)):
   - `POST /api/v1/settings/backups/create` serializes `hatchery_settings`, `users`, `devices`, `batches`, `candling_sessions`, and `egg_scans` into `backend/backups/ovalens_backup_YYYYMMDD_HHMMSS.json.gz`.
4. **Proposed Position-Based Schema Extension** ([OVALENS_POSITION_BASED_DATABASE_AUDIT.md](../../docs/OVALENS_POSITION_BASED_DATABASE_AUDIT.md)):
   - Planned (not yet active in code) additive tables for hardware cycle tracking: `calibration_profiles`, `operation_cycles` (unique on `(session_id, holder_sequence)`), and immutable `operation_events` so empty-cradle cycles and motor faults are persisted separately from biological `egg_scans`.


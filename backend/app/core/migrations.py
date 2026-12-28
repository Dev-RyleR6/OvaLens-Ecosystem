"""
Automatic lightweight schema migrations for PostgreSQL.
Ensures that schema evolutions (new enum values, new columns, indexes)
are applied safely on startup without requiring destructive database resets.
"""

from sqlalchemy import text
from sqlalchemy.engine import Engine


def _add_constraint_if_missing(conn, table: str, name: str, clause: str) -> None:
    exists = conn.execute(
        text("SELECT 1 FROM pg_constraint WHERE conname = :constraint_name"),
        {"constraint_name": name},
    ).scalar()
    if not exists:
        conn.execute(text(f'ALTER TABLE "{table}" ADD CONSTRAINT "{name}" {clause}'))


def run_migrations(engine: Engine) -> None:
    """Run idempotent schema updates on startup under an advisory lock."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("SELECT pg_advisory_lock(842901);"))
        try:
            conn.execute(text("ALTER TABLE candling_sessions ADD COLUMN IF NOT EXISTS operator_id UUID REFERENCES users(user_id) ON DELETE SET NULL;"))
            conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT FALSE;"))
            # Migrate batches.breed from fixed duckbreed enum to dynamic VARCHAR(32)
            breed_type = conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = 'batches' AND column_name = 'breed';"
                )
            ).scalar()
            if breed_type and breed_type.lower() == "user-defined":
                conn.execute(text("ALTER TABLE batches ALTER COLUMN breed TYPE VARCHAR(32) USING breed::text;"))
            # Ensure default breeds exist in breeds table
            for code, label in (("KAYUMANGGI", "IP-Kayumanggi"), ("ITIM", "IP-Itim"), ("KHAKI", "IP-Khaki")):
                conn.execute(
                    text(
                        "INSERT INTO breeds (breed_code, display_name, is_active, created_at) "
                        "VALUES (:code, :label, TRUE, NOW()) ON CONFLICT (breed_code) DO NOTHING;"
                    ),
                    {"code": code, "label": label},
                )
            # 1. Update routingaction enum to include MANUAL_REVIEW if not present
            enum_exists = conn.execute(
                text(
                    """
                    SELECT 1 FROM pg_enum e
                    JOIN pg_type t ON e.enumtypid = t.oid
                    WHERE t.typname = 'routingaction' AND e.enumlabel = 'MANUAL_REVIEW';
                    """
                )
            ).scalar()
            if not enum_exists:
                conn.execute(text("ALTER TYPE routingaction ADD VALUE IF NOT EXISTS 'MANUAL_REVIEW';"))

            # 2. Add manual_review_count to candling_sessions
            conn.execute(text(
                "ALTER TABLE candling_sessions ADD COLUMN IF NOT EXISTS manual_review_count INTEGER DEFAULT 0 NOT NULL;"
            ))

            # 3. Add override and physical tracking columns to egg_scans
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS is_overridden BOOLEAN DEFAULT FALSE NOT NULL;"
            ))
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS override_reason TEXT;"
            ))
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS overridden_at TIMESTAMP WITH TIME ZONE;"
            ))
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS cradle_index INTEGER;"
            ))
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS aspect_ratio NUMERIC(4, 2);"
            ))
            conn.execute(text(
                "ALTER TABLE egg_scans ADD COLUMN IF NOT EXISTS vascular_index NUMERIC(5, 3);"
            ))

            # 4. Add edge_url, telemetry, and calibration_sync columns to devices
            conn.execute(text(
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS edge_url VARCHAR(255);"
            ))
            conn.execute(text(
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS telemetry JSON;"
            ))
            conn.execute(text(
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS calibration_sync JSON;"
            ))
            conn.execute(text(
                "ALTER TABLE devices ADD COLUMN IF NOT EXISTS model_sync JSON;"
            ))

            # 5. Singleton key & invariants on hatchery_settings, batches, and egg_scans
            conn.execute(text(
                "ALTER TABLE hatchery_settings ADD COLUMN IF NOT EXISTS singleton_key INTEGER DEFAULT 1 NOT NULL;"
            ))
            # Retain only the newest row if duplicate settings rows existed from an earlier race.
            conn.execute(text(
                """
                DELETE FROM hatchery_settings
                WHERE setting_id NOT IN (
                    SELECT setting_id FROM hatchery_settings
                    ORDER BY updated_at DESC NULLS LAST, setting_id ASC
                    LIMIT 1
                );
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_hatchery_settings_singleton ON hatchery_settings(singleton_key);"
            ))
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_singleton", "CHECK (singleton_key = 1)")
            _add_constraint_if_missing(
                conn,
                "hatchery_settings",
                "ck_settings_economic_nonnegative",
                "CHECK (penoy_unit_price_php >= 0 AND duckling_unit_price_php >= 0 AND electricity_kwh_rate_php >= 0 AND kwh_saved_per_culled_egg >= 0)",
            )
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_conf_range", "CHECK (confidence_threshold >= 0 AND confidence_threshold <= 1)")
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_conveyor_positive", "CHECK (conveyor_speed_cm_s > 0 AND conveyor_distance_cm > 0)")

            conn.execute(text(
                "ALTER TABLE hatchery_settings ADD COLUMN IF NOT EXISTS device_offline_timeout_seconds INTEGER DEFAULT 90 NOT NULL;"
            ))
            conn.execute(text(
                "ALTER TABLE hatchery_settings ADD COLUMN IF NOT EXISTS low_fertility_alert_threshold NUMERIC(5, 2) DEFAULT 60.00 NOT NULL;"
            ))
            conn.execute(text(
                "ALTER TABLE hatchery_settings ADD COLUMN IF NOT EXISTS high_review_rate_alert_threshold NUMERIC(5, 2) DEFAULT 20.00 NOT NULL;"
            ))
            conn.execute(text(
                "ALTER TABLE hatchery_settings ADD COLUMN IF NOT EXISTS overdue_grace_days INTEGER DEFAULT 1 NOT NULL;"
            ))
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_offline_timeout_range", "CHECK (device_offline_timeout_seconds >= 15 AND device_offline_timeout_seconds <= 3600)")
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_low_fertility_range", "CHECK (low_fertility_alert_threshold >= 0 AND low_fertility_alert_threshold <= 100)")
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_high_review_range", "CHECK (high_review_rate_alert_threshold >= 1 AND high_review_rate_alert_threshold <= 100)")
            _add_constraint_if_missing(conn, "hatchery_settings", "ck_settings_grace_days_range", "CHECK (overdue_grace_days >= 0 AND overdue_grace_days <= 14)")

            conn.execute(text(
                "ALTER TABLE batches ADD COLUMN IF NOT EXISTS recheck_requested BOOLEAN DEFAULT FALSE NOT NULL;"
            ))
            conn.execute(text(
                "ALTER TABLE batches ADD COLUMN IF NOT EXISTS recheck_reason TEXT;"
            ))
            conn.execute(text(
                "ALTER TABLE batches ADD COLUMN IF NOT EXISTS recheck_requested_by VARCHAR(128);"
            ))
            conn.execute(text(
                "ALTER TABLE batches ADD COLUMN IF NOT EXISTS recheck_requested_at TIMESTAMP WITH TIME ZONE;"
            ))

            _add_constraint_if_missing(conn, "batches", "ck_batches_initial_positive", "CHECK (initial_egg_count > 0)")
            _add_constraint_if_missing(conn, "batches", "ck_batches_hatch_nonnegative", "CHECK (hatched_count >= 0 AND unhatched_count >= 0)")
            _add_constraint_if_missing(conn, "batches", "ck_batches_hatch_sum_bound", "CHECK (hatched_count + unhatched_count <= initial_egg_count)")

            _add_constraint_if_missing(conn, "egg_scans", "ck_scans_confidence_range", "CHECK (confidence >= 0 AND confidence <= 1)")
            _add_constraint_if_missing(conn, "egg_scans", "ck_scans_inference_nonnegative", "CHECK (inference_ms >= 0)")
            _add_constraint_if_missing(conn, "egg_scans", "ck_scans_sequence_positive", "CHECK (sequence_number >= 1)")
            _add_constraint_if_missing(
                conn,
                "candling_sessions",
                "uq_candling_sessions_session_batch",
                "UNIQUE (session_id, batch_id)",
            )
            _add_constraint_if_missing(
                conn,
                "egg_scans",
                "fk_scans_session_batch",
                "FOREIGN KEY (session_id, batch_id) REFERENCES candling_sessions(session_id, batch_id) ON DELETE CASCADE",
            )

            # 6. Indexes for fast query filtering
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_scans_routing_action ON egg_scans(routing_action);"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_scans_is_overridden ON egg_scans(is_overridden);"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_scans_session_seq ON egg_scans(session_id, sequence_number);"
            ))
            # Safely renumber any legacy duplicate (session_id, sequence_number) before creating unique index.
            conn.execute(text(
                """
                WITH ranked AS (
                    SELECT
                        scan_id,
                        session_id,
                        ROW_NUMBER() OVER (PARTITION BY session_id, sequence_number ORDER BY scanned_at ASC, scan_id ASC) AS rn,
                        MAX(sequence_number) OVER (PARTITION BY session_id) AS max_seq
                    FROM egg_scans
                ),
                dups AS (
                    SELECT
                        scan_id,
                        max_seq + ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY scan_id ASC) AS new_seq
                    FROM ranked
                    WHERE rn > 1
                )
                UPDATE egg_scans e
                SET sequence_number = dups.new_seq
                FROM dups
                WHERE e.scan_id = dups.scan_id;
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_scans_session_seq ON egg_scans(session_id, sequence_number);"
            ))
            conn.execute(text(
                "ALTER TABLE model_releases ADD COLUMN IF NOT EXISTS artifacts_url VARCHAR(512);"
            ))
            conn.execute(text(
                "ALTER TABLE model_releases ADD COLUMN IF NOT EXISTS notebook_url VARCHAR(512);"
            ))
            conn.execute(text(
                "ALTER TABLE candling_sessions ADD COLUMN IF NOT EXISTS set_number INTEGER NOT NULL DEFAULT 1;"
            ))
            conn.execute(text(
                """
                WITH ranked AS (
                    SELECT
                        session_id,
                        ROW_NUMBER() OVER (PARTITION BY batch_id ORDER BY started_at ASC, session_id ASC) AS expected_set
                    FROM candling_sessions
                ),
                clashes AS (
                    SELECT batch_id
                    FROM candling_sessions
                    GROUP BY batch_id, set_number
                    HAVING COUNT(*) > 1
                )
                UPDATE candling_sessions s
                SET set_number = ranked.expected_set
                FROM ranked
                WHERE s.session_id = ranked.session_id
                  AND s.batch_id IN (SELECT batch_id FROM clashes);
                """
            ))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_candling_sessions_batch_set ON candling_sessions(batch_id, set_number);"
            ))
            _add_constraint_if_missing(conn, "candling_sessions", "ck_sessions_set_positive", "CHECK (set_number >= 1)")
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(842901);"))

"""
Local SQLite Manager with Write-Ahead Logging (WAL) Mode
Ensures non-blocking, zero-latency local scan recording on the conveyor edge machine.
"""

import os
import sqlite3
import json
import math
import re
import sys
import uuid
import threading
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any


class LocalDatabaseManager:
    AUTO_SESSION_SEQ = True
    _locks_guard = threading.Lock()
    _file_locks = {}

    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            base_dir = (
                os.path.dirname(os.path.abspath(sys.executable))
                if getattr(sys, "frozen", False)
                else os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            )
            db_path = os.path.join(base_dir, "db", "local_scans.db")

        self.db_path = os.path.realpath(os.fspath(db_path))
        with self._locks_guard:
            self._access_lock = self._file_locks.setdefault(os.path.normcase(os.path.realpath(db_path)), threading.RLock())
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    @contextmanager
    def _get_connection(self):
        # Serialize connection lifetimes, including close/checkpoint, across
        # station threads/processes. Older SQLite WAL runtimes have a reset race.
        # Network and photo I/O are outside this short storage critical section.
        with self._access_lock, self._process_access():
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA synchronous = NORMAL;")
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute("PRAGMA cache_size = -8000;")
                conn.execute("PRAGMA mmap_size = 268435456;")
                conn.execute("PRAGMA temp_store = MEMORY;")
                with conn:
                    yield conn
            finally:
                conn.close()

    @contextmanager
    def _process_access(self, lock_suffix=".lock", timeout=10):
        with open(self.db_path + lock_suffix, "a+b") as handle:
            deadline = time.monotonic() + timeout
            if os.name == "nt":
                import msvcrt
                def lock():
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                def unlock():
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                def lock():
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                def unlock():
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            while True:
                try:
                    lock()
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Local storage is busy; scan retained for inspection.") from None
                    time.sleep(.01)
            try:
                if os.fstat(handle.fileno()).st_size == 0:
                    handle.write(b"\0")
                    handle.flush()
                yield
            finally:
                unlock()

    @contextmanager
    def operator_session(self):
        """Hold one operator process per database and save drafts left by a crash."""
        with ExitStack() as stack:
            try:
                stack.enter_context(self._process_access(".operator.lock", timeout=0))
            except TimeoutError as exc:
                raise RuntimeError("OvaLens is already open for this station.") from exc
            with self._get_connection() as conn:
                conn.execute("""
                    UPDATE local_sessions SET ended_at = MAX(started_at, COALESCE(
                        (SELECT MAX(scanned_at) FROM local_scans WHERE session_id = local_sessions.session_id),
                        started_at
                    ))
                    WHERE defer_sync = 1 AND NULLIF(ended_at, '') IS NULL;
                """)
            yield

    def _init_db(self):
        with self._get_connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS local_sessions (
                    session_id TEXT PRIMARY KEY,
                    batch_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    set_number INTEGER NOT NULL DEFAULT 1,
                    operator_name TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    total_scanned INTEGER DEFAULT 0,
                    fertile_count INTEGER DEFAULT 0,
                    infertile_count INTEGER DEFAULT 0,
                    manual_review_count INTEGER DEFAULT 0,
                    avg_inference_ms REAL DEFAULT 0.0
                );
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS local_scans (
                    scan_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    batch_id TEXT NOT NULL,
                    sequence_number INTEGER NOT NULL,
                    final_class TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    inference_ms INTEGER NOT NULL,
                    routing_action TEXT NOT NULL,
                    image_path TEXT,
                    detections_json TEXT,
                    scanned_at TEXT NOT NULL,
                    is_synced INTEGER DEFAULT 0,
                    synced_at TEXT,
                    FOREIGN KEY (session_id) REFERENCES local_sessions(session_id)
                );
            """)

            session_columns = {r[1] for r in conn.execute("PRAGMA table_info(local_sessions);")}
            if "defer_sync" not in session_columns:
                conn.execute("ALTER TABLE local_sessions ADD COLUMN defer_sync INTEGER NOT NULL DEFAULT 0;")
            for column in ("end_synced_at", "sync_last_attempt_at", "sync_error"):
                if column not in session_columns:
                    conn.execute(f"ALTER TABLE local_sessions ADD COLUMN {column} TEXT;")
            if "mark_batch_candled" not in session_columns:
                conn.execute("ALTER TABLE local_sessions ADD COLUMN mark_batch_candled INTEGER NOT NULL DEFAULT 0;")
            if "set_number" not in session_columns:
                conn.execute("ALTER TABLE local_sessions ADD COLUMN set_number INTEGER NOT NULL DEFAULT 1;")
            set_clashes = {
                row[0] for row in conn.execute(
                    "SELECT batch_id FROM local_sessions GROUP BY batch_id, set_number HAVING COUNT(*) > 1;"
                ).fetchall()
            }
            if set_clashes:
                for bid in set_clashes:
                    rows = conn.execute(
                        "SELECT session_id FROM local_sessions WHERE batch_id = ? ORDER BY started_at ASC, session_id ASC;",
                        (bid,),
                    ).fetchall()
                    for idx, row in enumerate(rows, start=1):
                        conn.execute(
                            "UPDATE local_sessions SET set_number = ? WHERE session_id = ?;",
                            (idx, row["session_id"]),
                        )
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_local_sessions_batch_set ON local_sessions(batch_id, set_number);")
            scan_columns = {r[1] for r in conn.execute("PRAGMA table_info(local_scans);")}
            if "evidence_json" not in scan_columns:
                conn.execute("ALTER TABLE local_scans ADD COLUMN evidence_json TEXT;")
            # Metadata and photos have independent acknowledgements. Existing saved
            # photos automatically enter the outbox, including already-synced scans.
            for column in ("image_synced_at", "image_url", "image_sync_error", "image_last_attempt_at"):
                if column not in scan_columns:
                    conn.execute(f"ALTER TABLE local_scans ADD COLUMN {column} TEXT;")
            conn.execute("CREATE TABLE IF NOT EXISTS machine_journal (device_id TEXT PRIMARY KEY, state_json TEXT NOT NULL);")
            conn.execute("""CREATE TABLE IF NOT EXISTS local_batches (
                batch_id TEXT PRIMARY KEY, batch_code TEXT NOT NULL UNIQUE, breed TEXT NOT NULL,
                incubator_id TEXT NOT NULL, initial_egg_count INTEGER NOT NULL, set_date TEXT NOT NULL,
                notes TEXT, device_id TEXT NOT NULL, operator_name TEXT NOT NULL,
                origin TEXT NOT NULL, created_at TEXT NOT NULL, synced_at TEXT,
                last_attempt_at TEXT, sync_error TEXT);""")
            batch_columns = {r[1] for r in conn.execute("PRAGMA table_info(local_batches);")}
            if "operator_id" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN operator_id TEXT;")
            if "operator_id" not in session_columns:
                conn.execute("ALTER TABLE local_sessions ADD COLUMN operator_id TEXT;")
            conn.execute("""CREATE TABLE IF NOT EXISTS operator_cache (
                user_id TEXT PRIMARY KEY, full_name TEXT NOT NULL, role TEXT NOT NULL);""")
            conn.execute("""CREATE TABLE IF NOT EXISTS operator_preferences (
                id INTEGER PRIMARY KEY CHECK(id=1), selected_id TEXT, downloaded_at TEXT);""")
            if "sync_blocked" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN sync_blocked INTEGER NOT NULL DEFAULT 0;")
                conn.execute("""UPDATE local_batches SET sync_blocked=1 WHERE
                    sync_error LIKE '%conflicts with a backend record%'
                    OR sync_error LIKE '%acknowledgement does not match%';""")
            conn.execute("""CREATE TABLE IF NOT EXISTS batch_preferences (
                id INTEGER PRIMARY KEY CHECK(id=1), data_json TEXT NOT NULL);""")
            if "manual_review_count" not in session_columns:
                conn.execute("ALTER TABLE local_sessions ADD COLUMN manual_review_count INTEGER DEFAULT 0;")
            if "current_stage" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN current_stage TEXT NOT NULL DEFAULT 'SETTING';")
            if "status" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN status TEXT NOT NULL DEFAULT 'INCUBATING';")
            if "remote_total_scanned" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN remote_total_scanned INTEGER NOT NULL DEFAULT 0;")
            if "remote_max_set" not in batch_columns:
                conn.execute("ALTER TABLE local_batches ADD COLUMN remote_max_set INTEGER NOT NULL DEFAULT 0;")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scans_sync ON local_scans(is_synced);")
            conn.execute("""CREATE INDEX IF NOT EXISTS idx_scan_image_outbox
                ON local_scans(image_last_attempt_at, scanned_at, scan_id)
                WHERE is_synced = 1 AND image_path IS NOT NULL AND image_synced_at IS NULL;""")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scans_session ON local_scans(session_id);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scans_batch_seq ON local_scans(batch_id, sequence_number);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_scans_batch_class ON local_scans(batch_id, final_class, sequence_number);")
            # Normalize any legacy intra-session duplicate sequence numbers before enforcing uniqueness.
            dups = conn.execute("""
                SELECT l1.scan_id, l1.session_id
                FROM local_scans l1
                WHERE EXISTS (
                    SELECT 1 FROM local_scans l2
                    WHERE l2.session_id = l1.session_id
                      AND l2.sequence_number = l1.sequence_number
                      AND (l2.scanned_at < l1.scanned_at OR (l2.scanned_at = l1.scanned_at AND l2.rowid < l1.rowid))
                )
                ORDER BY l1.session_id, l1.scanned_at, l1.rowid;
            """).fetchall()
            if dups:
                max_by_sess = {}
                for row in dups:
                    sid = row["session_id"]
                    if sid not in max_by_sess:
                        max_by_sess[sid] = int(conn.execute(
                            "SELECT COALESCE(MAX(sequence_number), 0) FROM local_scans WHERE session_id = ?;",
                            (sid,),
                        ).fetchone()[0] or 0)
                    max_by_sess[sid] += 1
                    conn.execute(
                        "UPDATE local_scans SET sequence_number = ? WHERE scan_id = ?;",
                        (max_by_sess[sid], row["scan_id"]),
                    )
            conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_local_scans_session_seq ON local_scans(session_id, sequence_number);")
            self._migrate_legacy_contract(conn)
            conn.commit()

    @staticmethod
    def _migrate_legacy_contract(conn: sqlite3.Connection) -> None:
        """Normalize records from the retired domain contract before operation."""
        conn.execute("CREATE TABLE IF NOT EXISTS local_schema_migrations (version TEXT PRIMARY KEY);")
        if conn.execute("SELECT 1 FROM local_schema_migrations WHERE version = ?;",
                        ("two_class_v1",)).fetchone():
            return
        session_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(local_sessions);").fetchall()
        }
        if "abnormal_count" in session_columns:
            conn.execute("""
                UPDATE local_sessions
                SET infertile_count = infertile_count + abnormal_count,
                    stage = 'DAY_10';
            """)
            try:
                conn.execute("ALTER TABLE local_sessions DROP COLUMN abnormal_count;")
            except sqlite3.OperationalError:
                # Older SQLite versions may retain the unused legacy column.
                pass
        else:
            conn.execute("UPDATE local_sessions SET stage = 'DAY_10' WHERE stage <> 'DAY_10';")
        conn.execute("UPDATE local_scans SET final_class = 'INFERTILE' WHERE final_class = 'ABNORMAL';")
        conn.execute("INSERT INTO local_schema_migrations (version) VALUES (?);", ("two_class_v1",))

    def save_local_batch(self, record, device_id, operator_name, operator_id=None):
        from ..core.batches import validate_batch_record, same_batch
        values = validate_batch_record(record)
        if not isinstance(device_id, str) or not device_id.strip() or len(device_id) > 64:
            raise ValueError("A station ID is required to create a batch.")
        if not isinstance(operator_name, str) or not operator_name.strip() or len(operator_name.strip()) > 128:
            raise ValueError("Enter the operator name (1–128 characters).")
        with self._get_connection() as conn:
            existing = conn.execute("SELECT * FROM local_batches WHERE batch_id=?;", (values["batch_id"],)).fetchone()
            if existing:
                if not same_batch(dict(existing), values):
                    raise ValueError("This batch already exists with different details. Choose it under Existing batch.")
                return dict(existing)
            try:
                conn.execute("""INSERT INTO local_batches
                    (batch_id,batch_code,breed,incubator_id,initial_egg_count,set_date,notes,
                     device_id,operator_name,operator_id,origin,created_at)
                    VALUES (:batch_id,:batch_code,:breed,:incubator_id,:initial_egg_count,:set_date,:notes,
                            :device_id,:operator_name,:operator_id,'LOCAL',:created_at);""",
                    {**values, "device_id": device_id.strip(), "operator_name": operator_name.strip(), "operator_id": operator_id,
                     "created_at": datetime.now(timezone.utc).isoformat()})
            except sqlite3.IntegrityError:
                raise ValueError("Batch code already exists. Select the existing batch instead.") from None
            conn.commit()
        return self.get_local_batch(values["batch_id"])

    def get_local_batch(self, batch_id):
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM local_batches WHERE batch_id=?;", (batch_id,)).fetchone()
            if not row:
                return None
            item = dict(row)
            local_total, unsynced_total = self._batch_scan_counts(conn, batch_id).get(batch_id, (0, 0))
            remote_total = int(item.get("remote_total_scanned") or 0)
            item["total_scanned"] = max(remote_total + unsynced_total, local_total)
            local_max_set = self._batch_max_sets(conn, batch_id).get(batch_id, 0)
            remote_max_set = int(item.get("remote_max_set") or 0)
            set_count = max(local_max_set, remote_max_set)
            item["set_count"] = set_count
            item["next_set_number"] = set_count + 1
            confirmed = bool(conn.execute(
                "SELECT 1 FROM local_sessions WHERE batch_id=? AND mark_batch_candled=1 LIMIT 1;",
                (batch_id,),
            ).fetchone())
            if confirmed and (item.get("current_stage") or "SETTING") == "SETTING":
                item["current_stage"] = "DAY_10"
            return item

    def cache_batches(self, records):
        from ..core.batches import validate_batch_record
        with self._get_connection() as conn:
            for record in records:
                values = validate_batch_record(record)
                raw_stage = str(record.get("current_stage") or "SETTING").strip().upper()
                current_stage = raw_stage if raw_stage in {"SETTING", "DAY_10", "HATCHED", "COMPLETED"} else "SETTING"
                raw_status = str(record.get("status") or "INCUBATING").strip().upper()
                batch_status = raw_status if raw_status in {"INCUBATING", "CANDLING_DUE", "COMPLETED", "ARCHIVED"} else "INCUBATING"
                raw_total = record.get("total_scanned")
                remote_total = raw_total if type(raw_total) is int and raw_total >= 0 else 0
                raw_max_set = record.get("max_set_number")
                raw_sess_cnt = record.get("session_count")
                remote_max_set = max(
                    raw_max_set if type(raw_max_set) is int and raw_max_set >= 0 else 0,
                    raw_sess_cnt if type(raw_sess_cnt) is int and raw_sess_cnt >= 0 else 0,
                )
                if conn.execute("SELECT 1 FROM local_batches WHERE batch_code=? AND batch_id<>?;",
                                (values["batch_code"], values["batch_id"])).fetchone():
                    continue  # A conflicting server code cannot hide other available batches.
                local_confirmed = conn.execute(
                    "SELECT 1 FROM local_sessions WHERE batch_id=? AND mark_batch_candled=1 LIMIT 1;",
                    (values["batch_id"],),
                ).fetchone()
                if local_confirmed and current_stage == "SETTING":
                    current_stage = "DAY_10"
                conn.execute("""INSERT INTO local_batches
                    (batch_id,batch_code,breed,incubator_id,initial_egg_count,set_date,notes,
                     device_id,operator_name,origin,created_at,synced_at,
                     current_stage,status,remote_total_scanned,remote_max_set)
                    VALUES (:batch_id,:batch_code,:breed,:incubator_id,:initial_egg_count,:set_date,:notes,
                            '', '', 'CACHED', :now, :now, :current_stage, :status, :remote_total_scanned, :remote_max_set)
                    ON CONFLICT(batch_id) DO UPDATE SET batch_code=excluded.batch_code, breed=excluded.breed,
                        incubator_id=excluded.incubator_id, initial_egg_count=excluded.initial_egg_count,
                        set_date=excluded.set_date, notes=excluded.notes,
                        current_stage=excluded.current_stage, status=excluded.status,
                        remote_total_scanned=MAX(local_batches.remote_total_scanned, excluded.remote_total_scanned),
                        remote_max_set=MAX(local_batches.remote_max_set, excluded.remote_max_set)
                    WHERE local_batches.synced_at IS NOT NULL;""",
                    {
                        **values,
                        "current_stage": current_stage,
                        "status": batch_status,
                        "remote_total_scanned": remote_total,
                        "remote_max_set": remote_max_set,
                        "now": datetime.now(timezone.utc).isoformat(),
                    })
            conn.commit()

    def _batch_scan_counts(self, conn, batch_id: Optional[str] = None) -> Dict[str, tuple]:
        if batch_id is not None:
            row = conn.execute(
                """SELECT COUNT(*) AS local_total,
                          SUM(CASE WHEN is_synced = 0 THEN 1 ELSE 0 END) AS unsynced_total
                   FROM local_scans WHERE batch_id = ?;""",
                (batch_id,),
            ).fetchone()
            return {batch_id: (int(row["local_total"] or 0), int(row["unsynced_total"] or 0))} if row else {}
        counts = {}
        for row in conn.execute(
            """SELECT batch_id, COUNT(*) AS local_total,
                      SUM(CASE WHEN is_synced = 0 THEN 1 ELSE 0 END) AS unsynced_total
               FROM local_scans GROUP BY batch_id;"""
        ):
            counts[row["batch_id"]] = (int(row["local_total"] or 0), int(row["unsynced_total"] or 0))
        return counts

    @staticmethod
    def _batch_max_sets(conn, batch_id: Optional[str] = None) -> Dict[str, int]:
        if batch_id is not None:
            row = conn.execute(
                "SELECT COALESCE(MAX(set_number), 0) AS max_set FROM local_sessions WHERE batch_id = ?;",
                (batch_id,),
            ).fetchone()
            return {batch_id: int(row["max_set"] or 0)} if row else {batch_id: 0}
        return {
            row["batch_id"]: int(row["max_set"] or 0)
            for row in conn.execute(
                "SELECT batch_id, COALESCE(MAX(set_number), 0) AS max_set FROM local_sessions GROUP BY batch_id;"
            )
        }

    def list_available_batches(self):
        with self._get_connection() as conn:
            scan_counts = self._batch_scan_counts(conn)
            max_sets = self._batch_max_sets(conn)
            confirmed_batches = {
                row[0] for row in conn.execute("SELECT DISTINCT batch_id FROM local_sessions WHERE mark_batch_candled=1;")
            }
            records = []
            for row in conn.execute("SELECT * FROM local_batches ORDER BY created_at DESC, batch_id;"):
                item = dict(row)
                local_total, unsynced_total = scan_counts.get(item["batch_id"], (0, 0))
                remote_total = int(item.get("remote_total_scanned") or 0)
                item["total_scanned"] = max(remote_total + unsynced_total, local_total)
                set_count = max(max_sets.get(item["batch_id"], 0), int(item.get("remote_max_set") or 0))
                item["set_count"] = set_count
                item["next_set_number"] = set_count + 1
                if item["batch_id"] in confirmed_batches and (item.get("current_stage") or "SETTING") == "SETTING":
                    item["current_stage"] = "DAY_10"
                records.append(item)
            # Legacy references remain untouched until the worker supplies their real metadata.
            for row in conn.execute("""SELECT s.batch_id,
                s.batch_id AS batch_code, 1 AS needs_details FROM local_sessions s
                WHERE NOT EXISTS (SELECT 1 FROM local_batches b WHERE b.batch_id=s.batch_id)
                GROUP BY s.batch_id ORDER BY MAX(s.started_at) DESC;"""):
                item = dict(row)
                local_total, _ = scan_counts.get(item["batch_id"], (0, 0))
                item["total_scanned"] = local_total
                set_count = max_sets.get(item["batch_id"], 0)
                item["set_count"] = set_count
                item["next_set_number"] = set_count + 1
                records.append(item)
            return records

    def get_batch_progress(self, batch_id: str) -> Dict[str, Any]:
        with self._get_connection() as conn:
            batch_row = conn.execute("SELECT * FROM local_batches WHERE batch_id = ?;", (batch_id,)).fetchone()
            local_total, unsynced_total = self._batch_scan_counts(conn, batch_id).get(batch_id, (0, 0))
            local_max_set = self._batch_max_sets(conn, batch_id).get(batch_id, 0)
            confirmed = bool(conn.execute(
                "SELECT 1 FROM local_sessions WHERE batch_id = ? AND mark_batch_candled = 1 LIMIT 1;",
                (batch_id,),
            ).fetchone())
            remote_total = int((batch_row["remote_total_scanned"] if batch_row else 0) or 0)
            remote_max_set = int((batch_row["remote_max_set"] if batch_row else 0) or 0)
            set_count = max(local_max_set, remote_max_set)
            current_stage = (batch_row["current_stage"] if batch_row else "SETTING") or "SETTING"
            if confirmed and current_stage == "SETTING":
                current_stage = "DAY_10"
            return {
                "batch_id": batch_id,
                "initial_egg_count": int(batch_row["initial_egg_count"]) if batch_row else 0,
                "total_scanned": max(remote_total + unsynced_total, local_total),
                "set_count": set_count,
                "next_set_number": set_count + 1,
                "current_stage": current_stage,
                "status": (batch_row["status"] if batch_row else "INCUBATING") or "INCUBATING",
                "set_date": batch_row["set_date"] if batch_row else None,
                "locally_confirmed": confirmed,
            }

    def get_pending_batches(self, limit=5):
        with self._get_connection() as conn:
            return [dict(row) for row in conn.execute("""SELECT * FROM local_batches WHERE synced_at IS NULL
                ORDER BY last_attempt_at, created_at, batch_id LIMIT ?;""", (limit,))]

    def mark_batch_attempt(self, batch_id, error=None, synced=False, blocked=None):
        with self._get_connection() as conn:
            now = datetime.now(timezone.utc).isoformat()
            conn.execute("""UPDATE local_batches SET last_attempt_at=?, sync_error=?, synced_at=?
                WHERE batch_id=?;""", (now, error, now if synced else None, batch_id))
            if synced or blocked is not None:
                conn.execute("UPDATE local_batches SET sync_blocked=? WHERE batch_id=?;",
                             (0 if synced else int(blocked), batch_id))
            conn.commit()

    def get_synced_batch_ids(self, limit: int = 100) -> List[str]:
        with self._get_connection() as conn:
            return [
                row[0] for row in conn.execute(
                    "SELECT batch_id FROM local_batches WHERE synced_at IS NOT NULL ORDER BY created_at DESC LIMIT ?;",
                    (limit,),
                )
            ]

    def get_pending_batch_count(self):
        with self._get_connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM local_batches WHERE synced_at IS NULL;").fetchone()[0]

    def get_batch_preferences(self):
        with self._get_connection() as conn:
            row = conn.execute("SELECT data_json FROM batch_preferences WHERE id=1;").fetchone()
            return json.loads(row[0]) if row else {}

    def cache_operators(self, records):
        """Replace only a completely validated successful roster, including empty lists."""
        from uuid import UUID
        if not isinstance(records, list):
            raise ValueError("Invalid operator roster")
        values = []
        seen = set()
        for record in records:
            identity = str(UUID(record["user_id"]))
            name, role = record["full_name"], record["role"]
            if identity in seen or not isinstance(name, str) or not name.strip() or len(name) > 128 or role not in {"ADMIN", "MANAGER", "OPERATOR"}:
                raise ValueError("Invalid operator roster")
            seen.add(identity)
            values.append((identity, name.strip(), role))
        with self._get_connection() as conn:
            conn.execute("DELETE FROM operator_cache;")
            conn.executemany("INSERT INTO operator_cache VALUES (?,?,?);", values)
            conn.execute("""INSERT INTO operator_preferences(id,downloaded_at) VALUES(1,?)
                ON CONFLICT(id) DO UPDATE SET downloaded_at=excluded.downloaded_at;""",
                (datetime.now(timezone.utc).isoformat(),))
            conn.commit()

    def get_operator_state(self):
        with self._get_connection() as conn:
            prefs = conn.execute("SELECT * FROM operator_preferences WHERE id=1;").fetchone()
            return {"operators": [dict(r) for r in conn.execute("SELECT * FROM operator_cache ORDER BY full_name,user_id;")],
                    "selected_id": prefs["selected_id"] if prefs else None,
                    "downloaded_at": prefs["downloaded_at"] if prefs else None}

    def get_operator(self, operator_id):
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM operator_cache WHERE user_id=?;", (operator_id,)).fetchone()
            return dict(row) if row else None

    def select_operator(self, operator_id):
        with self._get_connection() as conn:
            row = conn.execute("SELECT * FROM operator_cache WHERE user_id=?;", (operator_id,)).fetchone()
            if row is None:
                raise ValueError("Choose an active registered operator. Refresh the staff roster to retry.")
            conn.execute("""INSERT INTO operator_preferences(id,selected_id) VALUES(1,?)
                ON CONFLICT(id) DO UPDATE SET selected_id=excluded.selected_id;""", (operator_id,))
            conn.commit()
            return dict(row)

    def remember_batch_selection(self, batch_id, operator_name, target, *, force_override: bool = False):
        from ..core.operator_flow import validate_batch_config
        batch_id, operator_name, target = validate_batch_config(batch_id, operator_name, target, "DAY_10")
        batch = self.get_local_batch(batch_id)
        if batch is None:
            raise ValueError("Complete this batch's incubation details before selecting it.")
        if target > batch["initial_egg_count"]:
            raise ValueError("This run's scan target cannot exceed the original egg count.")
        values = {"batch_id": batch_id, "breed": batch["breed"], "incubator_id": batch["incubator_id"],
                  "operator": operator_name, "egg_count": target, "force_override": bool(force_override)}
        with self._get_connection() as conn:
            conn.execute("INSERT INTO batch_preferences VALUES (1,?) ON CONFLICT(id) DO UPDATE SET data_json=excluded.data_json;",
                         (json.dumps(values),))
            conn.commit()
        return batch

    def get_distinct_batches(self) -> List[Dict[str, Any]]:
        """Fetch all unique batches stored in local SQLite with scan counts and latest timestamp."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT 
                    batch_id,
                    COUNT(*) as total_scans,
                    SUM(CASE WHEN final_class = 'FERTILE' THEN 1 ELSE 0 END) as fertile_count,
                    SUM(CASE WHEN final_class = 'INFERTILE' THEN 1 ELSE 0 END) as infertile_count,
                    MAX(scanned_at) as last_scanned_at
                FROM local_scans
                GROUP BY batch_id
                ORDER BY last_scanned_at DESC;
            """)
            return [dict(row) for row in cursor.fetchall()]

    def get_scans_by_batch(self, batch_id: str, limit: Optional[int] = 300, class_filter: Optional[str] = None, search_query: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch scans for a batch or ALL batches with optional class and text filtering."""
        with self._get_connection() as conn:
            query = """
                SELECT c.sequence_number, c.scan_id, c.batch_id, c.session_id,
                    COALESCE(s.set_number, 1) AS set_number,
                    c.final_class, c.confidence, c.inference_ms, c.routing_action, c.scanned_at,
                    (c.is_synced = 1 AND (COALESCE(c.image_path, '') = '' OR c.image_synced_at IS NOT NULL)) AS is_synced
                FROM local_scans c
                LEFT JOIN local_sessions s ON s.session_id = c.session_id
                WHERE 1=1
            """
            params: List[Any] = []

            if batch_id and batch_id != "ALL":
                query += " AND c.batch_id = ?"
                params.append(batch_id)

            if class_filter and class_filter != "ALL":
                query += " AND c.final_class = ?"
                params.append(class_filter)

            if search_query:
                clean_query = search_query.lstrip("#").strip()
                set_match = re.fullmatch(r"(?:set\s*|s)(\d+)", clean_query, re.IGNORECASE)
                if set_match:
                    query += " AND COALESCE(s.set_number, 1) = ?"
                    params.append(int(set_match.group(1)))
                elif clean_query.isdigit():
                    query += " AND c.sequence_number = ?"
                    params.append(int(clean_query))
                else:
                    query += " AND (c.scan_id LIKE ? OR c.final_class LIKE ?)"
                    params.extend([f"%{clean_query}%", f"%{clean_query}%"])

            if batch_id and batch_id != "ALL":
                query += " ORDER BY set_number DESC, c.sequence_number DESC, c.scanned_at DESC"
            else:
                query += " ORDER BY c.scanned_at DESC, set_number DESC, c.sequence_number DESC"
            if limit is not None:
                query += " LIMIT ?"
                params.append(limit)

            cursor = conn.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def export_batch_csv(self, batch_id: str, class_filter: Optional[str] = None, output_dir: Optional[str] = None) -> str:
        """Export batch scans to CSV, optionally filtered by class."""
        import csv
        if output_dir is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            output_dir = os.path.join(base_dir, "exports")
        os.makedirs(output_dir, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        batch_tag = self._filename_tag("ALL_BATCHES" if batch_id == "ALL" else batch_id)
        filter_tag = f"_{self._filename_tag(class_filter.lower())}" if class_filter and class_filter != "ALL" else ""
        filename = f"OvaLens_{batch_tag}{filter_tag}_{timestamp}.csv"
        filepath = os.path.join(output_dir, filename)

        scans = self.get_scans_by_batch(batch_id, limit=None, class_filter=class_filter)
        with open(filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["#", "Scan ID", "Batch Code", "Set", "Classification", "Confidence", "Action", "Latency (ms)", "Timestamp (UTC)", "Server Synced"])
            for r in scans:
                writer.writerow([
                    r["sequence_number"],
                    r["scan_id"],
                    r["batch_id"],
                    f"Set {int(r.get('set_number') or 1)}",
                    r["final_class"],
                    f"{r['confidence']*100:.2f}%",
                    r["routing_action"],
                    r["inference_ms"],
                    r["scanned_at"],
                    "YES" if r["is_synced"] else "NO"
                ])
        return filepath

    def next_batch_set_number(self, batch_id: str) -> int:
        """Return the sequential Set number (1, 2, 3...) for the next session on a batch."""
        with self._get_connection() as conn:
            local_max = self._batch_max_sets(conn, batch_id).get(batch_id, 0)
            batch_row = conn.execute(
                "SELECT COALESCE(remote_max_set, 0) FROM local_batches WHERE batch_id = ?;",
                (batch_id,),
            ).fetchone()
            remote_max = int(batch_row[0] or 0) if batch_row else 0
            return max(local_max, remote_max) + 1

    def update_session_set_number(self, session_id: str, set_number: int) -> None:
        if type(set_number) is not int or set_number < 1:
            return
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            row = conn.execute(
                "SELECT batch_id, set_number FROM local_sessions WHERE session_id = ?;",
                (session_id,),
            ).fetchone()
            if not row:
                conn.commit()
                return
            old_set = int(row["set_number"] or 1)
            if old_set == set_number:
                conn.commit()
                return

            batch_id = row["batch_id"]
            other_rows = conn.execute(
                """
                SELECT s.session_id, s.set_number,
                       (s.end_synced_at IS NOT NULL OR EXISTS (
                           SELECT 1 FROM local_scans c
                           WHERE c.session_id = s.session_id AND c.is_synced = 1
                       )) AS is_synced
                FROM local_sessions s
                WHERE s.batch_id = ? AND s.session_id <> ?
                ORDER BY s.set_number ASC, s.started_at ASC, s.session_id ASC;
                """,
                (batch_id, session_id),
            ).fetchall()

            relocate = []
            fixed_sets = {set_number}
            for other in other_rows:
                other_set = int(other["set_number"] or 1)
                must_move = (other_set == set_number) or (
                    set_number > old_set
                    and other_set > old_set
                    and not bool(other["is_synced"])
                )
                if must_move:
                    relocate.append((other["session_id"], other_set))
                else:
                    fixed_sets.add(other_set)

            temp_set = min([0, *fixed_sets, *(s for _, s in relocate)]) - 1
            conn.execute(
                "UPDATE local_sessions SET set_number = ? WHERE session_id = ?;",
                (temp_set, session_id),
            )
            for idx, (other_id, _) in enumerate(relocate, start=1):
                conn.execute(
                    "UPDATE local_sessions SET set_number = ? WHERE session_id = ?;",
                    (temp_set - idx, other_id),
                )

            conn.execute(
                "UPDATE local_sessions SET set_number = ? WHERE session_id = ?;",
                (set_number, session_id),
            )
            shift = max(1, set_number - old_set) if set_number > old_set else 1
            next_min = set_number + 1
            for other_id, prev_set in relocate:
                candidate = max(next_min, prev_set + shift)
                while candidate in fixed_sets:
                    candidate += 1
                fixed_sets.add(candidate)
                next_min = candidate + 1
                conn.execute(
                    "UPDATE local_sessions SET set_number = ? WHERE session_id = ?;",
                    (candidate, other_id),
                )
            conn.execute(
                """
                UPDATE local_batches
                SET remote_max_set = MAX(COALESCE(remote_max_set, 0), ?)
                WHERE batch_id = ?;
                """,
                (set_number, batch_id),
            )
            conn.commit()

    def create_session(self, session_id: str, batch_id: str, device_id: str, stage: str,
                       operator_name: str, operator_id=None, *, defer_sync=False,
                       set_number: Optional[int] = None) -> Dict[str, Any]:
        if stage != "DAY_10":
            raise ValueError("OvaLens supports only the DAY_10 candling stage.")
        started_at = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            local_max = self._batch_max_sets(conn, batch_id).get(batch_id, 0)
            batch_row = conn.execute(
                "SELECT COALESCE(remote_max_set, 0) FROM local_batches WHERE batch_id = ?;",
                (batch_id,),
            ).fetchone()
            remote_max = int(batch_row[0] or 0) if batch_row else 0
            if set_number is None:
                assigned_set = max(local_max, remote_max) + 1
            else:
                if type(set_number) is not int or set_number < 1:
                    raise ValueError("set_number must be a positive integer.")
                assigned_set = set_number
            conn.execute("""
                INSERT INTO local_sessions
                    (session_id, batch_id, device_id, stage, set_number, operator_name, started_at, operator_id, defer_sync)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """, (session_id, batch_id, device_id, stage, assigned_set, operator_name, started_at, operator_id, int(defer_sync)))
            conn.commit()

        return {
            "session_id": session_id,
            "batch_id": batch_id,
            "device_id": device_id,
            "stage": stage,
            "set_number": assigned_set,
            "operator_name": operator_name,
            "operator_id": operator_id,
            "started_at": started_at
        }

    def check_readiness(self, full=True):
        """Probe real WAL writes and image storage without altering scan evidence."""
        import shutil
        import tempfile
        directory = os.path.join(os.path.dirname(self.db_path), "local_scans")
        os.makedirs(directory, exist_ok=True)
        if shutil.disk_usage(directory).free < 256 * 1024 * 1024:
            raise OSError("Less than 256 MB free. Free disk space before sorting.")
        with self._get_connection() as conn:
            if conn.execute("PRAGMA journal_mode;").fetchone()[0].lower() != "wal":
                raise OSError("Local scan database requires WAL mode.")
            if full and conn.execute("PRAGMA quick_check;").fetchone()[0] != "ok":
                raise OSError("Local database integrity check failed. Preserve the database and contact support.")
            probe = "readiness-" + str(uuid.uuid4())
            conn.execute("INSERT INTO machine_journal(device_id, state_json) VALUES (?, ?)", (probe, "{}"))
            conn.execute("DELETE FROM machine_journal WHERE device_id = ?", (probe,))
        fd, temporary = tempfile.mkstemp(dir=directory, prefix="readiness-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(b"OvaLens storage check")
                stream.flush()
                os.fsync(stream.fileno())
        finally:
            os.unlink(temporary)
        return True

    def save_scan_image(self, scan_id, image):
        """Atomically persist the captured evidence before releasing its egg."""
        import cv2
        import tempfile
        scan_id = str(uuid.UUID(str(scan_id)))
        directory = os.path.join(os.path.dirname(self.db_path), "local_scans")
        os.makedirs(directory, exist_ok=True)
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            raise OSError("Could not encode candling evidence")
        target = os.path.join(directory, scan_id + ".jpg")
        fd, temporary = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(encoded.tobytes())
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return target

    def next_session_sequence(self, session_id: str) -> int:
        """Compute the next scan sequence number within a specific session/set."""
        with self._get_connection() as conn:
            local_max = int(conn.execute(
                "SELECT COALESCE(MAX(sequence_number), 0) FROM local_scans WHERE session_id = ?;",
                (session_id,),
            ).fetchone()[0] or 0)
            return local_max + 1

    def record_scan(self, scan_id: str, session_id: str, batch_id: str, sequence_number: Optional[int],
                    final_class: str, confidence: float, inference_ms: int, routing_action: str,
                    detections: list, image_path: Optional[str] = None,
                    evidence: Optional[dict] = None) -> Dict[str, Any]:
        if final_class not in {"FERTILE", "INFERTILE"}:
            raise ValueError("final_class must be FERTILE or INFERTILE.")
        if (not isinstance(confidence, (int, float)) or not math.isfinite(confidence)
                or not 0 <= confidence <= 1):
            raise ValueError("confidence must be finite and between 0 and 1.")
        expected = "ACCEPT" if final_class == "FERTILE" else "REJECT"
        if routing_action not in {expected, "MANUAL_REVIEW"}:
            raise ValueError("routing action contradicts classification.")
        # Automatic cycles validate the configured (>=70%) threshold and stable
        # stopped evidence before this durable write. Diagnostics still use 75%.
        if confidence < 0.70 and routing_action != "MANUAL_REVIEW":
            raise ValueError("Low confidence requires MANUAL_REVIEW.")
        if sequence_number is not None and (type(sequence_number) is not int or sequence_number < 1):
            raise ValueError("Sequence and latency must be nonnegative integers (sequence >= 1).")
        if type(inference_ms) is not int or inference_ms < 0:
            raise ValueError("Sequence and latency must be nonnegative integers (sequence >= 1).")
        scanned_at = datetime.now(timezone.utc).isoformat()
        det_json = json.dumps(detections)

        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            session = conn.execute("SELECT batch_id, ended_at, set_number FROM local_sessions WHERE session_id = ?;",
                                   (session_id,)).fetchone()
            if session is None or session["batch_id"] != batch_id or session["ended_at"]:
                raise ValueError("Scan requires an open session with the same batch ID.")
            if sequence_number is None:
                local_max = int(conn.execute(
                    "SELECT COALESCE(MAX(sequence_number), 0) FROM local_scans WHERE session_id = ?;",
                    (session_id,),
                ).fetchone()[0] or 0)
                sequence_number = local_max + 1
            conn.execute("""
                INSERT INTO local_scans (
                    scan_id, session_id, batch_id, sequence_number,
                    final_class, confidence, inference_ms, routing_action,
                    image_path, detections_json, scanned_at, is_synced
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0);
            """, (
                scan_id, session_id, batch_id, sequence_number,
                final_class, confidence, inference_ms, routing_action,
                image_path, det_json, scanned_at
            ))

            # Update session rollup counters
            if evidence is not None:
                conn.execute("UPDATE local_scans SET evidence_json = ? WHERE scan_id = ?;",
                             (json.dumps(evidence, allow_nan=False), scan_id))
            col = ("manual_review_count" if routing_action == "MANUAL_REVIEW" else
                   "fertile_count" if final_class == "FERTILE" else "infertile_count")
            conn.execute(f"""
                UPDATE local_sessions
                SET total_scanned = total_scanned + 1,
                    {col} = {col} + 1
                WHERE session_id = ?;
            """, (session_id,))
            conn.commit()

        return {
            "scan_id": scan_id,
            "sequence_number": sequence_number,
            "set_number": int(session["set_number"] or 1),
            "final_class": final_class,
            "confidence": confidence,
            "routing_action": routing_action,
            "inference_ms": inference_ms,
            "scanned_at": scanned_at
        }

    def save_machine_state(self, device_id: str, state: dict):
        with self._get_connection() as conn:
            conn.execute("INSERT INTO machine_journal(device_id, state_json) VALUES (?, ?) "
                         "ON CONFLICT(device_id) DO UPDATE SET state_json=excluded.state_json;",
                         (device_id, json.dumps(state, allow_nan=False)))
            conn.commit()

    def load_machine_state(self, device_id: str):
        with self._get_connection() as conn:
            row = conn.execute("SELECT state_json FROM machine_journal WHERE device_id=?;", (device_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def get_pending_scan_sessions(self, limit=5):
        with self._get_connection() as conn:
            return [dict(row) for row in conn.execute("""
                SELECT s.* FROM local_sessions s
                WHERE (s.defer_sync = 0 OR NULLIF(s.ended_at, '') IS NOT NULL) AND EXISTS (
                    SELECT 1 FROM local_scans c WHERE c.session_id=s.session_id AND c.is_synced=0)
                ORDER BY s.sync_last_attempt_at, s.started_at, s.session_id LIMIT ?;
            """, (limit,))]

    def get_pending_session_ends(self, limit=5):
        with self._get_connection() as conn:
            return [dict(row) for row in conn.execute("""
                SELECT s.* FROM local_sessions s
                WHERE s.ended_at IS NOT NULL AND s.ended_at<>'' AND s.end_synced_at IS NULL
                  AND NOT EXISTS (SELECT 1 FROM local_scans c
                    WHERE c.session_id=s.session_id AND c.is_synced=0)
                ORDER BY s.sync_last_attempt_at, s.started_at, s.session_id LIMIT ?;
            """, (limit,))]

    def mark_session_sync_attempt(self, session_id, error=None):
        with self._get_connection() as conn:
            conn.execute("UPDATE local_sessions SET sync_last_attempt_at=?, sync_error=? WHERE session_id=?;",
                (datetime.now(timezone.utc).isoformat(), error, session_id))
            conn.commit()

    def mark_session_end_synced(self, session_id, ended_at):
        with self._get_connection() as conn:
            conn.execute("""UPDATE local_sessions SET end_synced_at=?, sync_error=NULL
                WHERE session_id=? AND ended_at=?;""",
                (datetime.now(timezone.utc).isoformat(), session_id, ended_at))
            conn.commit()

    def get_pending_session_end_count(self):
        with self._get_connection() as conn:
            return conn.execute("""SELECT COUNT(*) FROM local_sessions
                WHERE ended_at IS NOT NULL AND ended_at<>'' AND end_synced_at IS NULL;""").fetchone()[0]

    def get_uncommitted_scans(self, limit: int = 50, session_id=None, *, uploadable_only=False) -> List[Dict[str, Any]]:
        """Fetch unsynced scans, optionally limited to those released for upload."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT c.* FROM local_scans c JOIN local_sessions s ON s.session_id = c.session_id
                WHERE c.is_synced = 0 AND (? IS NULL OR c.session_id = ?)
                    AND (? = 0 OR s.defer_sync = 0 OR NULLIF(s.ended_at, '') IS NOT NULL)
                ORDER BY sequence_number ASC
                LIMIT ?;
            """, (session_id, session_id, int(uploadable_only), limit))
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_unsynced_count(self) -> int:
        """Count scans whose metadata or saved photo still needs acknowledgement."""
        with self._get_connection() as conn:
            cursor = conn.execute("""SELECT COUNT(*) FROM local_scans WHERE is_synced = 0
                OR (COALESCE(image_path, '') <> '' AND image_synced_at IS NULL);""")
            return cursor.fetchone()[0]

    def get_pending_scan_images(self, limit: int = 5) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            return [dict(row) for row in conn.execute("""
                SELECT * FROM local_scans WHERE is_synced = 1
                    AND image_path IS NOT NULL AND image_path <> '' AND image_synced_at IS NULL
                ORDER BY image_last_attempt_at, scanned_at, scan_id LIMIT ?;
            """, (limit,))]

    def mark_scan_image_attempt(self, scan_id: str, error: str):
        with self._get_connection() as conn:
            conn.execute("""UPDATE local_scans SET image_last_attempt_at = ?, image_sync_error = ?
                WHERE scan_id = ? AND image_synced_at IS NULL;""",
                (datetime.now(timezone.utc).isoformat(), error[:500], scan_id))

    def mark_scan_image_synced(self, scan_id: str, image_url: str):
        with self._get_connection() as conn:
            conn.execute("""UPDATE local_scans SET image_synced_at = ?, image_url = ?,
                image_sync_error = NULL WHERE scan_id = ?;""",
                (datetime.now(timezone.utc).isoformat(), image_url, scan_id))

    def mark_scans_synced(self, scan_ids: List[str]):
        """Mark a batch of scan UUIDs as successfully committed to central PostgreSQL."""
        if not scan_ids:
            return
        now = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            placeholders = ",".join("?" * len(scan_ids))
            conn.execute(f"""
                UPDATE local_scans
                SET is_synced = 1, synced_at = ?
                WHERE scan_id IN ({placeholders});
            """, [now] + scan_ids)
            conn.commit()

    def get_session_stats(self, session_id: str) -> Dict[str, Any]:
        from ..core.session_metrics import session_metrics

        with self._get_connection() as conn:
            cursor = conn.execute("SELECT * FROM local_sessions WHERE session_id = ?;", (session_id,))
            row = cursor.fetchone()
            if row:
                stats = dict(row)
                stats.update(session_metrics(stats["started_at"], stats["ended_at"], stats["total_scanned"]))
                return stats
            return {}

    def get_recent_scans(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT c.scan_id, c.sequence_number, COALESCE(s.set_number, 1) AS set_number,
                    c.final_class, c.confidence, c.inference_ms, c.routing_action, c.scanned_at,
                    (c.is_synced = 1 AND (COALESCE(c.image_path, '') = '' OR c.image_synced_at IS NOT NULL)) AS is_synced
                FROM local_scans c
                LEFT JOIN local_sessions s ON s.session_id = c.session_id
                ORDER BY c.scanned_at DESC, c.sequence_number DESC
                LIMIT ?;
            """, (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def complete_session(
        self,
        session_id: str,
        ended_at: Optional[str] = None,
        mark_batch_candled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Finalize session metadata, commit counts, and execute SQLite WAL checkpoint."""
        if not ended_at:
            ended_at = datetime.now(timezone.utc).isoformat()
        with self._get_connection() as conn:
            conn.execute("""
                UPDATE local_sessions
                SET ended_at = ?
                WHERE session_id = ? AND (ended_at IS NULL OR ended_at = '');
            """, (ended_at, session_id))
            if mark_batch_candled is not None:
                self._apply_session_candling_confirmation(conn, session_id, bool(mark_batch_candled))
            conn.commit()
            # Run a passive WAL checkpoint to flush pending transactions to disk safely
            try:
                conn.execute("PRAGMA wal_checkpoint(PASSIVE);")
            except Exception:
                pass
        return self.get_session_stats(session_id)

    def set_session_candling_confirmed(self, session_id: str, mark_candled: bool = True) -> Dict[str, Any]:
        """Persist Day 10 batch completion confirmation on a session and queue backend re-sync."""
        with self._get_connection() as conn:
            self._apply_session_candling_confirmation(conn, session_id, bool(mark_candled))
            conn.commit()
        return self.get_session_stats(session_id)

    @staticmethod
    def _apply_session_candling_confirmation(conn, session_id: str, mark_candled: bool) -> None:
        row = conn.execute(
            "SELECT batch_id, mark_batch_candled FROM local_sessions WHERE session_id = ?;",
            (session_id,),
        ).fetchone()
        if row is None:
            return
        new_flag = 1 if mark_candled else 0
        if int(row["mark_batch_candled"] or 0) != new_flag:
            conn.execute(
                "UPDATE local_sessions SET mark_batch_candled = ?, end_synced_at = NULL WHERE session_id = ?;",
                (new_flag, session_id),
            )
        if mark_candled:
            conn.execute(
                """UPDATE local_batches
                   SET current_stage = CASE WHEN current_stage = 'SETTING' THEN 'DAY_10' ELSE current_stage END,
                       status = CASE WHEN status = 'CANDLING_DUE' THEN 'INCUBATING' ELSE status END
                   WHERE batch_id = ?;""",
                (row["batch_id"],),
            )
        else:
            still_confirmed = conn.execute(
                "SELECT 1 FROM local_sessions WHERE batch_id = ? AND mark_batch_candled = 1 LIMIT 1;",
                (row["batch_id"],),
            ).fetchone()
            if not still_confirmed:
                conn.execute(
                    """UPDATE local_batches
                       SET current_stage = CASE WHEN current_stage = 'DAY_10' THEN 'SETTING' ELSE current_stage END
                       WHERE batch_id = ?;""",
                    (row["batch_id"],),
                )

    def discard_open_session(self, session_id: str) -> int:
        """Remove a local draft and return the number of photos that could not be removed."""
        with self._get_connection() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            session = conn.execute("SELECT defer_sync, ended_at FROM local_sessions WHERE session_id = ?;",
                                   (session_id,)).fetchone()
            if not session:
                return 0
            if (not session["defer_sync"] or session["ended_at"] or conn.execute(
                    "SELECT 1 FROM local_scans WHERE session_id = ? AND is_synced = 1 LIMIT 1;",
                    (session_id,)).fetchone()):
                raise ValueError("This run is already saved or may have synced. Choose Save and exit to keep it.")
            photos = conn.execute("""SELECT scan_id, image_path FROM local_scans
                                     WHERE session_id = ? AND NULLIF(image_path, '') IS NOT NULL;""",
                                  (session_id,)).fetchall()
            conn.execute("DELETE FROM local_scans WHERE session_id = ?;", (session_id,))
            conn.execute("DELETE FROM local_sessions WHERE session_id = ?;", (session_id,))

        folder = Path(self.db_path).parent / "local_scans"
        remaining = 0
        for photo in photos:
            try:
                expected = folder / f"{uuid.UUID(photo['scan_id'])}.jpg"
                if Path(photo["image_path"]).absolute() != expected:
                    raise ValueError("Unexpected scan photo path")
                expected.unlink(missing_ok=True)
            except (OSError, ValueError):
                remaining += 1
        return remaining



    def export_session_csv(self, session_id: str, output_dir: Optional[str] = None) -> str:
        """Generate a complete, timestamped CSV export report of an egg sorting run."""
        import csv
        if output_dir is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            output_dir = os.path.join(base_dir, "exports")
        os.makedirs(output_dir, exist_ok=True)

        session_stats = self.get_session_stats(session_id)
        batch_id = session_stats.get("batch_id", "BATCH-UNKNOWN")
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"OvaLens_Report_{self._filename_tag(batch_id)}_{timestamp}.csv"
        filepath = os.path.join(output_dir, filename)

        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT sequence_number, scan_id, batch_id, final_class, confidence, routing_action, inference_ms, scanned_at,
                    (is_synced = 1 AND (COALESCE(image_path, '') = '' OR image_synced_at IS NOT NULL)) AS is_synced
                FROM local_scans
                WHERE session_id = ?
                ORDER BY sequence_number ASC;
            """, (session_id,))
            rows = cursor.fetchall()

        with open(filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            set_label = f"Set {int(session_stats.get('set_number') or 1)}"
            writer.writerow(["#", "Scan ID", "Batch Code", "Set", "Classification", "Confidence", "Action", "Latency (ms)", "Timestamp (UTC)", "Server Synced"])
            for r in rows:
                writer.writerow([
                    r["sequence_number"],
                    r["scan_id"],
                    r["batch_id"],
                    set_label,
                    r["final_class"],
                    f"{r['confidence']*100:.2f}%",
                    r["routing_action"],
                    r["inference_ms"],
                    r["scanned_at"],
                    "YES" if r["is_synced"] else "NO"
                ])

        return filepath

    @staticmethod
    def _filename_tag(value: str) -> str:
        """Keep identifiers in filenames from introducing directories."""
        return re.sub(r"[^A-Za-z0-9_-]", "_", str(value))[:100] or "UNKNOWN"

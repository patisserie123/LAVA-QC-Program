"""
database.py
───────────
SQLite Index (qc.db) implementation per specification:
  - PRAGMA foreign_keys = ON;
  - 3 tables: campaigns, checks, history
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from config import DB_FILE, JOB_LEASE_SECONDS


def get_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path or DB_FILE), timeout=10.0)
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Optional[Path | str] = None) -> None:
    conn = get_connection(db_path)
    with conn:
        conn.executescript("""
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS campaigns (
            campaign_id        INTEGER PRIMARY KEY,
            folder_path        TEXT    NOT NULL,
            campaign_json_path TEXT
        );

        CREATE TABLE IF NOT EXISTS checks (
            check_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id   INTEGER NOT NULL,
            check_num     INTEGER,
            check_date    TEXT    NOT NULL,
            check_scope   TEXT    NOT NULL CHECK (check_scope IN ('FULL', 'PARTIAL')),
            check_result  TEXT    NOT NULL CHECK (check_result IN ('PASS', 'FAIL')),
            report_path   TEXT    NOT NULL,
            summary_path  TEXT    NOT NULL,
            FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS history (
            history_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id     INTEGER NOT NULL,
            event_type      TEXT    NOT NULL CHECK (event_type IN ('IMPORT', 'UPDATE', 'DELETE')),
            event_date      TEXT    NOT NULL,
            excel_filename  TEXT,
            check_id        INTEGER,
            FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE,
            FOREIGN KEY (check_id) REFERENCES checks(check_id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS known_devices (
            device_id   TEXT PRIMARY KEY,
            first_seen  TEXT NOT NULL,
            last_seen   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS job_runs (
            job_id               TEXT    PRIMARY KEY,
            job_type             TEXT    NOT NULL CHECK (job_type IN ('EXCEL', 'SINGLE_TAG')),
            status               TEXT    NOT NULL CHECK (status IN ('RUNNING', 'CANCEL_REQUESTED', 'CANCELLING', 'CANCELLED', 'COMPLETED', 'FAILED')),
            instance_id          TEXT    NOT NULL,
            fencing_token        INTEGER NOT NULL,
            total_placements     INTEGER NOT NULL DEFAULT 0,
            completed_placements INTEGER NOT NULL DEFAULT 0,
            passed_count         INTEGER NOT NULL DEFAULT 0,
            warning_count        INTEGER NOT NULL DEFAULT 0,
            failed_count         INTEGER NOT NULL DEFAULT 0,
            fail_warning_count   INTEGER NOT NULL DEFAULT 0,
            verdict              TEXT,
            cancel_requested     INTEGER NOT NULL DEFAULT 0,
            metadata_json        TEXT,
            created_at           TEXT    NOT NULL,
            started_at           TEXT    NOT NULL,
            updated_at           TEXT    NOT NULL,
            heartbeat_at         TEXT    NOT NULL,
            lease_expires_at     TEXT    NOT NULL
        );

        CREATE TABLE IF NOT EXISTS job_results (
            result_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id       TEXT    NOT NULL,
            placement_id INTEGER NOT NULL,
            campaign_id  INTEGER NOT NULL,
            result_json  TEXT    NOT NULL,
            created_at   TEXT    NOT NULL,
            FOREIGN KEY (job_id) REFERENCES job_runs(job_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS job_events (
            event_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id       TEXT    NOT NULL,
            event_type   TEXT    NOT NULL,
            payload_json TEXT    NOT NULL,
            created_at   TEXT    NOT NULL,
            FOREIGN KEY (job_id) REFERENCES job_runs(job_id) ON DELETE CASCADE
        );
        """)

        # Lightweight schema migrations for existing databases
        camp_cols = {row["name"] for row in conn.execute("PRAGMA table_info(campaigns);").fetchall()}
        if "campaign_json_path" not in camp_cols:
            conn.execute("ALTER TABLE campaigns ADD COLUMN campaign_json_path TEXT;")

        check_cols = {row["name"] for row in conn.execute("PRAGMA table_info(checks);").fetchall()}
        check_sql_row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='checks';").fetchone()
        sql_str = check_sql_row["sql"] if check_sql_row and check_sql_row["sql"] else ""

        if "'PASS', 'FAIL'" in sql_str or "warning_placements" not in check_cols or "'CANCELLED'" not in sql_str:
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("""
            CREATE TABLE IF NOT EXISTS checks_new (
                check_id      INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id   INTEGER NOT NULL,
                check_num     INTEGER,
                check_date    TEXT    NOT NULL,
                check_scope   TEXT    NOT NULL CHECK (check_scope IN ('FULL', 'PARTIAL', 'SINGLE_TAG')),
                check_result  TEXT    NOT NULL CHECK (check_result IN ('PASS', 'WARNING', 'FAIL', 'FAIL_WARNING', 'CANCELLED')),
                warning_placements INTEGER DEFAULT 0,
                fail_warning_placements INTEGER DEFAULT 0,
                report_path   TEXT    NOT NULL,
                summary_path  TEXT    NOT NULL,
                FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE
            );
            """)
            if check_cols:
                cols_to_copy = [c for c in check_cols if c in ['check_id', 'campaign_id', 'check_num', 'check_date', 'check_scope', 'check_result', 'warning_placements', 'fail_warning_placements', 'report_path', 'summary_path']]
                col_names = ", ".join(cols_to_copy)
                conn.execute(f"INSERT INTO checks_new ({col_names}) SELECT {col_names} FROM checks;")
                conn.execute("DROP TABLE checks;")
            conn.execute("ALTER TABLE checks_new RENAME TO checks;")
            conn.execute("PRAGMA foreign_keys = ON;")
        elif "check_num" not in check_cols:
            conn.execute("ALTER TABLE checks ADD COLUMN check_num INTEGER;")
            conn.execute("UPDATE checks SET check_num = check_id WHERE check_num IS NULL;")
    conn.close()


def ensure_db_exists(db_path: Path | str = DB_FILE) -> None:
    """Create and initialize the SQLite database if it does not exist yet."""
    init_db(db_path)


def upsert_campaign(
    campaign_id: int,
    folder_path: str,
    campaign_json_path: Optional[str] = None,
    db_path: Path | str = DB_FILE,
) -> None:
    conn = get_connection(db_path)
    with conn:
        conn.execute("""
            INSERT INTO campaigns (campaign_id, folder_path, campaign_json_path)
            VALUES (?, ?, ?)
            ON CONFLICT(campaign_id) DO UPDATE SET
                folder_path = excluded.folder_path,
                campaign_json_path = COALESCE(excluded.campaign_json_path, campaigns.campaign_json_path);
        """, (campaign_id, folder_path, campaign_json_path))
    conn.close()


def get_campaign_record(campaign_id: int, db_path: Path | str = DB_FILE) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    row = conn.execute(
        "SELECT campaign_id, folder_path, campaign_json_path FROM campaigns WHERE campaign_id = ?;",
        (campaign_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_check(campaign_id: int, check_ref: int, db_path: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    target = get_check(campaign_id, check_ref, db_path=db_path)
    if not target:
        return None
    conn = get_connection(db_path)
    with conn:
        conn.execute("DELETE FROM checks WHERE check_id = ?;", (target["check_id"],))
    conn.close()
    return target


def delete_campaign(campaign_id: int, db_path: Path | str = DB_FILE) -> bool:
    conn = get_connection(db_path)
    with conn:
        cursor = conn.execute("DELETE FROM campaigns WHERE campaign_id = ?;", (campaign_id,))
        deleted = cursor.rowcount > 0
    conn.close()
    return deleted


def insert_check(
    campaign_id: int,
    check_date: str,
    check_scope: str,
    check_result: str,
    report_path: str,
    summary_path: str,
    check_num: Optional[int] = None,
    warning_placements: int = 0,
    fail_warning_placements: int = 0,
    db_path: Path | str = DB_FILE
) -> int:
    conn = get_connection(db_path)
    with conn:
        if check_num is None:
            row = conn.execute(
                "SELECT COALESCE(MAX(check_num), 0) + 1 AS next_num FROM checks WHERE campaign_id = ?;",
                (campaign_id,),
            ).fetchone()
            check_num = int(row["next_num"]) if row else 1
        cursor = conn.execute("""
            INSERT INTO checks (campaign_id, check_num, check_date, check_scope, check_result, warning_placements, fail_warning_placements, report_path, summary_path)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (campaign_id, check_num, check_date, check_scope, check_result, warning_placements, fail_warning_placements, report_path, summary_path))
        check_id = cursor.lastrowid
    conn.close()
    return check_id


def insert_history(
    campaign_id: int,
    event_type: str,
    event_date: str,
    excel_filename: Optional[str] = None,
    check_id: Optional[int] = None,
    db_path: Path | str = DB_FILE
) -> int:
    conn = get_connection(db_path)
    with conn:
        cursor = conn.execute("""
            INSERT INTO history (campaign_id, event_type, event_date, excel_filename, check_id)
            VALUES (?, ?, ?, ?, ?);
        """, (campaign_id, event_type, event_date, excel_filename, check_id))
        history_id = cursor.lastrowid
    conn.close()
    return history_id


def list_campaigns(db_path: Path | str = DB_FILE) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("""
        SELECT c.campaign_id, c.folder_path,
               COUNT(ch.check_id) as total_checks,
               MAX(ch.check_date) as last_check_date,
               (SELECT check_result FROM checks WHERE campaign_id = c.campaign_id ORDER BY check_id DESC LIMIT 1) as latest_result
        FROM campaigns c
        LEFT JOIN checks ch ON c.campaign_id = ch.campaign_id
        GROUP BY c.campaign_id
        ORDER BY c.campaign_id DESC;
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_next_check_num(campaign_id: int, db_path: Path | str = DB_FILE) -> int:
    conn = get_connection(db_path)
    row = conn.execute(
        "SELECT COALESCE(MAX(check_num), 0) + 1 AS next_num FROM checks WHERE campaign_id = ?;",
        (campaign_id,),
    ).fetchone()
    conn.close()
    return int(row["next_num"]) if row else 1


def get_campaign_checks(campaign_id: int, db_path: Path | str = DB_FILE) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("""
        SELECT check_id, COALESCE(check_num, check_id) AS check_num, campaign_id, check_date, check_scope, check_result, report_path, summary_path
        FROM checks
        WHERE campaign_id = ?
        ORDER BY COALESCE(check_num, check_id) DESC, check_id DESC;
    """, (campaign_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_check(campaign_id: int, check_ref: int, db_path: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    row = conn.execute("""
        SELECT check_id, COALESCE(check_num, check_id) AS check_num, campaign_id, check_date, check_scope, check_result, report_path, summary_path
        FROM checks
        WHERE campaign_id = ? AND (check_num = ? OR check_id = ?)
        ORDER BY CASE WHEN check_num = ? THEN 0 ELSE 1 END, check_id DESC
        LIMIT 1;
    """, (campaign_id, check_ref, check_ref, check_ref)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_campaign_history(campaign_id: int, db_path: Path | str = DB_FILE) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute("""
        SELECT history_id, campaign_id, event_type, event_date, excel_filename, check_id
        FROM history
        WHERE campaign_id = ?
        ORDER BY history_id DESC;
    """, (campaign_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def is_known_device(device_id: str, db_path: Optional[Path | str] = None) -> bool:
    """Return True if the given device_id has already been registered."""
    cleaned = (device_id or "").strip()
    if not cleaned:
        return False
    conn = get_connection(db_path or DB_FILE)
    row = conn.execute(
        "SELECT 1 FROM known_devices WHERE device_id = ?;",
        (cleaned,),
    ).fetchone()
    conn.close()
    return row is not None


def register_device(device_id: str, db_path: Optional[Path | str] = None) -> None:
    """Record or update a device_id in known_devices."""
    cleaned = (device_id or "").strip()
    if not cleaned:
        return
    conn = get_connection(db_path or DB_FILE)
    with conn:
        conn.execute("""
            INSERT INTO known_devices (device_id, first_seen, last_seen)
            VALUES (?, datetime('now'), datetime('now'))
            ON CONFLICT(device_id) DO UPDATE SET last_seen = datetime('now');
        """, (cleaned,))
    conn.close()


# ──────────────────────────────────────────────
#  Job Coordination, Locking, Heartbeat & Events
# ──────────────────────────────────────────────

ACTIVE_JOB_STATUSES = ("RUNNING", "CANCEL_REQUESTED", "CANCELLING")
TERMINAL_JOB_STATUSES = ("CANCELLED", "COMPLETED", "FAILED")


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _mark_job_server_lost(
    conn: sqlite3.Connection,
    job_id: str,
    metadata_json: Optional[str],
    now_iso: str,
) -> None:
    meta: dict[str, Any] = {}
    if metadata_json:
        try:
            meta = json.loads(metadata_json)
        except Exception:
            meta = {}
    if not meta.get("unrun_summary"):
        meta["unrun_summary"] = "Job interrupted because the server stopped or restarted."
    conn.execute(
        """
        UPDATE job_runs
        SET status = 'FAILED', verdict = 'SERVER_LOST', metadata_json = ?, updated_at = ?
        WHERE job_id = ? AND status IN ('RUNNING', 'CANCEL_REQUESTED', 'CANCELLING');
        """,
        (json.dumps(meta, ensure_ascii=False), now_iso, job_id),
    )


def reconcile_stale_jobs(
    active_instance_id: Optional[str] = None,
    *,
    mark_own_active_lost: bool = False,
    db_path: Optional[Path | str] = None,
) -> int:
    """
    Marks orphaned or lease-expired active jobs as FAILED with verdict SERVER_LOST.
    Returns the number of jobs transitioned to FAILED.
    """
    conn = get_connection(db_path)
    conn.isolation_level = None
    now = _now_utc()
    now_iso = now.isoformat()
    reconciled = 0

    try:
        conn.execute("BEGIN IMMEDIATE;")
        active_rows = conn.execute(
            """
            SELECT job_id, instance_id, lease_expires_at, metadata_json
            FROM job_runs
            WHERE status IN ('RUNNING', 'CANCEL_REQUESTED', 'CANCELLING');
            """
        ).fetchall()

        for row in active_rows:
            exp_dt = _parse_iso(row["lease_expires_at"])
            is_expired = exp_dt is None or exp_dt <= now
            is_other_instance = (
                active_instance_id is not None
                and row["instance_id"] != active_instance_id
            )
            is_own_shutdown = (
                mark_own_active_lost
                and active_instance_id is not None
                and row["instance_id"] == active_instance_id
            )
            if is_expired or is_other_instance or is_own_shutdown:
                _mark_job_server_lost(conn, row["job_id"], row["metadata_json"], now_iso)
                reconciled += 1

        conn.execute("COMMIT;")
        return reconciled
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def acquire_job_lock(
    job_id: str,
    job_type: str,
    instance_id: str,
    total_placements: int = 0,
    metadata: Optional[dict[str, Any]] = None,
    lease_seconds: int = JOB_LEASE_SECONDS,
    db_path: Optional[Path | str] = None,
) -> tuple[bool, Optional[int], Optional[str]]:
    """
    Atomically acquires the single-active-job lock in SQLite.
    Returns (acquired, fencing_token, active_job_id_if_rejected).
    """
    conn = get_connection(db_path)
    conn.isolation_level = None
    now = _now_utc()
    now_iso = now.isoformat()
    lease_iso = (now + timedelta(seconds=lease_seconds)).isoformat()
    meta_str = json.dumps(metadata or {}, ensure_ascii=False)

    try:
        conn.execute("BEGIN IMMEDIATE;")
        active_rows = conn.execute(
            "SELECT job_id, instance_id, lease_expires_at, metadata_json FROM job_runs WHERE status IN ('RUNNING', 'CANCEL_REQUESTED', 'CANCELLING');"
        ).fetchall()

        for row in active_rows:
            exp_dt = _parse_iso(row["lease_expires_at"])
            if exp_dt is not None and exp_dt > now and row["instance_id"] == instance_id:
                conn.execute("ROLLBACK;")
                return False, None, row["job_id"]
            # Expired lease or dead prior instance: mark stale job FAILED with SERVER_LOST
            _mark_job_server_lost(conn, row["job_id"], row["metadata_json"], now_iso)

        token_row = conn.execute("SELECT COALESCE(MAX(fencing_token), 0) + 1 AS next_token FROM job_runs;").fetchone()
        fencing_token = int(token_row["next_token"]) if token_row else 1

        conn.execute(
            """
            INSERT INTO job_runs (
                job_id, job_type, status, instance_id, fencing_token,
                total_placements, completed_placements, passed_count, warning_count,
                failed_count, fail_warning_count, verdict, cancel_requested,
                metadata_json, created_at, started_at, updated_at, heartbeat_at, lease_expires_at
            ) VALUES (?, ?, 'RUNNING', ?, ?, ?, 0, 0, 0, 0, 0, NULL, 0, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                job_type,
                instance_id,
                fencing_token,
                total_placements,
                meta_str,
                now_iso,
                now_iso,
                now_iso,
                now_iso,
                lease_iso,
            ),
        )
        conn.execute("COMMIT;")
        return True, fencing_token, None
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def renew_job_heartbeat(
    job_id: str,
    fencing_token: int,
    lease_seconds: int = JOB_LEASE_SECONDS,
    db_path: Optional[Path | str] = None,
) -> bool:
    now = _now_utc()
    now_iso = now.isoformat()
    lease_iso = (now + timedelta(seconds=lease_seconds)).isoformat()
    conn = get_connection(db_path)
    with conn:
        cursor = conn.execute(
            """
            UPDATE job_runs
            SET heartbeat_at = ?, lease_expires_at = ?, updated_at = ?
            WHERE job_id = ? AND fencing_token = ?
              AND status IN ('RUNNING', 'CANCEL_REQUESTED', 'CANCELLING');
            """,
            (now_iso, lease_iso, now_iso, job_id, fencing_token),
        )
        updated = cursor.rowcount > 0
    conn.close()
    return updated


def request_job_cancel(job_id: str, db_path: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    """Idempotently marks a job as CANCEL_REQUESTED if it is currently RUNNING."""
    now_iso = _now_utc().isoformat()
    conn = get_connection(db_path)
    with conn:
        row = conn.execute("SELECT * FROM job_runs WHERE job_id = ?;", (job_id,)).fetchone()
        if not row:
            conn.close()
            return None
        if row["status"] == "RUNNING":
            conn.execute(
                """
                UPDATE job_runs
                SET cancel_requested = 1, status = 'CANCEL_REQUESTED', updated_at = ?
                WHERE job_id = ? AND status = 'RUNNING';
                """,
                (now_iso, job_id),
            )
        elif row["status"] in ("CANCEL_REQUESTED", "CANCELLING"):
            conn.execute(
                "UPDATE job_runs SET cancel_requested = 1, updated_at = ? WHERE job_id = ?;",
                (now_iso, job_id),
            )
        updated_row = conn.execute("SELECT * FROM job_runs WHERE job_id = ?;", (job_id,)).fetchone()
    conn.close()
    return dict(updated_row) if updated_row else None


def is_cancel_requested(job_id: str, db_path: Optional[Path | str] = None) -> bool:
    conn = get_connection(db_path)
    row = conn.execute(
        "SELECT cancel_requested, status FROM job_runs WHERE job_id = ?;",
        (job_id,),
    ).fetchone()
    conn.close()
    if not row:
        return False
    return bool(row["cancel_requested"]) or row["status"] in ("CANCEL_REQUESTED", "CANCELLING", "CANCELLED")


def update_job_totals(
    job_id: str,
    fencing_token: int,
    total_placements: int,
    metadata: Optional[dict[str, Any]] = None,
    db_path: Optional[Path | str] = None,
) -> bool:
    now_iso = _now_utc().isoformat()
    conn = get_connection(db_path)
    with conn:
        if metadata is not None:
            existing = conn.execute(
                "SELECT metadata_json FROM job_runs WHERE job_id = ? AND fencing_token = ?;",
                (job_id, fencing_token),
            ).fetchone()
            merged = {}
            if existing and existing["metadata_json"]:
                try:
                    merged = json.loads(existing["metadata_json"])
                except Exception:
                    merged = {}
            merged.update(metadata)
            cursor = conn.execute(
                """
                UPDATE job_runs
                SET total_placements = ?, metadata_json = ?, updated_at = ?
                WHERE job_id = ? AND fencing_token = ?;
                """,
                (total_placements, json.dumps(merged, ensure_ascii=False), now_iso, job_id, fencing_token),
            )
        else:
            cursor = conn.execute(
                """
                UPDATE job_runs
                SET total_placements = ?, updated_at = ?
                WHERE job_id = ? AND fencing_token = ?;
                """,
                (total_placements, now_iso, job_id, fencing_token),
            )
        ok = cursor.rowcount > 0
    conn.close()
    return ok


def update_job_status(
    job_id: str,
    fencing_token: int,
    status: str,
    verdict: Optional[str] = None,
    metadata: Optional[dict[str, Any]] = None,
    db_path: Optional[Path | str] = None,
) -> bool:
    now_iso = _now_utc().isoformat()
    conn = get_connection(db_path)
    with conn:
        existing = conn.execute(
            "SELECT metadata_json FROM job_runs WHERE job_id = ? AND fencing_token = ?;",
            (job_id, fencing_token),
        ).fetchone()
        if not existing:
            conn.close()
            return False

        meta_str = existing["metadata_json"]
        if metadata is not None:
            merged = {}
            if meta_str:
                try:
                    merged = json.loads(meta_str)
                except Exception:
                    merged = {}
            merged.update(metadata)
            meta_str = json.dumps(merged, ensure_ascii=False)

        cursor = conn.execute(
            """
            UPDATE job_runs
            SET status = ?, verdict = COALESCE(?, verdict), metadata_json = ?, updated_at = ?
            WHERE job_id = ? AND fencing_token = ?;
            """,
            (status, verdict, meta_str, now_iso, job_id, fencing_token),
        )
        ok = cursor.rowcount > 0
    conn.close()
    return ok


def record_job_placement_result(
    job_id: str,
    fencing_token: int,
    placement_id: int,
    campaign_id: int,
    result_dict: dict[str, Any],
    db_path: Optional[Path | str] = None,
) -> bool:
    now_iso = _now_utc().isoformat()
    verdict = result_dict.get("verdict", "FAIL")
    p_inc = 1 if verdict == "PASS" else 0
    w_inc = 1 if verdict == "WARNING" else 0
    fw_inc = 1 if verdict == "FAIL_WARNING" else 0
    f_inc = 1 if verdict not in ("PASS", "WARNING", "FAIL_WARNING") else 0

    conn = get_connection(db_path)
    with conn:
        owner = conn.execute(
            "SELECT 1 FROM job_runs WHERE job_id = ? AND fencing_token = ?;",
            (job_id, fencing_token),
        ).fetchone()
        if not owner:
            conn.close()
            return False

        conn.execute(
            """
            INSERT INTO job_results (job_id, placement_id, campaign_id, result_json, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (job_id, placement_id, campaign_id, json.dumps(result_dict, ensure_ascii=False), now_iso),
        )
        conn.execute(
            """
            UPDATE job_runs
            SET completed_placements = completed_placements + 1,
                passed_count = passed_count + ?,
                warning_count = warning_count + ?,
                failed_count = failed_count + ?,
                fail_warning_count = fail_warning_count + ?,
                updated_at = ?
            WHERE job_id = ? AND fencing_token = ?;
            """,
            (p_inc, w_inc, f_inc, fw_inc, now_iso, job_id, fencing_token),
        )
    conn.close()
    return True


def append_job_event(
    job_id: str,
    event_type: str,
    payload: dict[str, Any],
    db_path: Optional[Path | str] = None,
) -> int:
    now_iso = _now_utc().isoformat()
    conn = get_connection(db_path)
    with conn:
        cursor = conn.execute(
            """
            INSERT INTO job_events (job_id, event_type, payload_json, created_at)
            VALUES (?, ?, ?, ?);
            """,
            (job_id, event_type, json.dumps(payload, ensure_ascii=False), now_iso),
        )
        event_id = int(cursor.lastrowid)
    conn.close()
    return event_id


def get_job_events(
    job_id: str,
    after_event_id: int = 0,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT event_id, job_id, event_type, payload_json, created_at
        FROM job_events
        WHERE job_id = ? AND event_id > ?
        ORDER BY event_id ASC;
        """,
        (job_id, after_event_id),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        try:
            item["payload"] = json.loads(item["payload_json"])
        except Exception:
            item["payload"] = {}
        result.append(item)
    return result


def get_job(job_id: str, db_path: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM job_runs WHERE job_id = ?;", (job_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_latest_job(db_path: Optional[Path | str] = None) -> Optional[dict[str, Any]]:
    conn = get_connection(db_path)
    row = conn.execute(
        "SELECT * FROM job_runs ORDER BY created_at DESC, rowid DESC LIMIT 1;"
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_job_results(job_id: str, db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT result_id, placement_id, campaign_id, result_json, created_at
        FROM job_results
        WHERE job_id = ?
        ORDER BY result_id ASC;
        """,
        (job_id,),
    ).fetchall()
    conn.close()
    results = []
    for r in rows:
        try:
            parsed = json.loads(r["result_json"])
        except Exception:
            parsed = {}
        results.append(parsed)
    return results

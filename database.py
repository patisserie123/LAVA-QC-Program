"""
database.py
───────────
SQLite Index (qc.db) implementation per specification:
  - PRAGMA foreign_keys = ON;
  - 3 tables: campaigns, checks, history
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Optional

from config import DB_FILE


def get_connection(db_path: Path | str = DB_FILE) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | str = DB_FILE) -> None:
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
        """)

        # Lightweight schema migrations for existing databases
        camp_cols = {row["name"] for row in conn.execute("PRAGMA table_info(campaigns);").fetchall()}
        if "campaign_json_path" not in camp_cols:
            conn.execute("ALTER TABLE campaigns ADD COLUMN campaign_json_path TEXT;")

        check_cols = {row["name"] for row in conn.execute("PRAGMA table_info(checks);").fetchall()}
        check_sql_row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='checks';").fetchone()
        sql_str = check_sql_row["sql"] if check_sql_row and check_sql_row["sql"] else ""

        if "'PASS', 'FAIL'" in sql_str or "warning_placements" not in check_cols:
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.execute("""
            CREATE TABLE IF NOT EXISTS checks_new (
                check_id      INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id   INTEGER NOT NULL,
                check_num     INTEGER,
                check_date    TEXT    NOT NULL,
                check_scope   TEXT    NOT NULL CHECK (check_scope IN ('FULL', 'PARTIAL', 'SINGLE_TAG')),
                check_result  TEXT    NOT NULL CHECK (check_result IN ('PASS', 'WARNING', 'FAIL', 'FAIL_WARNING')),
                warning_placements INTEGER DEFAULT 0,
                fail_warning_placements INTEGER DEFAULT 0,
                report_path   TEXT    NOT NULL,
                summary_path  TEXT    NOT NULL,
                FOREIGN KEY (campaign_id) REFERENCES campaigns(campaign_id) ON DELETE CASCADE
            );
            """)
            if check_cols:
                cols_to_copy = [c for c in check_cols if c in ['check_id', 'campaign_id', 'check_num', 'check_date', 'check_scope', 'check_result', 'report_path', 'summary_path']]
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


def get_check(campaign_id: int, check_ref: int, db_path: Path | str = DB_FILE) -> Optional[dict[str, Any]]:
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

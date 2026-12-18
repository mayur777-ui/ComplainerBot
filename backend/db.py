import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "app.db")

_conn: sqlite3.Connection | None = None
_lock = threading.Lock()


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        db_path = os.getenv("SQLITE_PATH") or DEFAULT_DB_PATH
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(db_path, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
    return _conn


def execute(sql: str, args: list[Any] = None) -> dict:
    with _lock:
        conn = _get_conn()
        cur = conn.execute(sql, args or [])
        rows = cur.fetchall()
        conn.commit()
        cols = [{"name": d[0]} for d in (cur.description or [])]
        return {
            "cols": cols,
            "rows": [dict(r) for r in rows],
            "affected_row_count": cur.rowcount if cur.rowcount > 0 else 0,
        }


def affected_rows(result: dict) -> int:
    return int(result.get("affected_row_count", 0) or 0)


# Base tables (created by seed.py). MIGRATIONS below catches up databases seeded by older versions.
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS employees (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        department TEXT,
        role TEXT,
        manager TEXT,
        leave_balance INTEGER,
        email TEXT,
        is_new_joiner INTEGER DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS tickets (
        id TEXT PRIMARY KEY,
        title TEXT,
        description TEXT,
        priority TEXT,
        status TEXT,
        created_at TEXT,
        department TEXT,
        resolved_by_kb INTEGER DEFAULT 0,
        employee_id TEXT,
        notion_page_id TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS reports (
        id TEXT PRIMARY KEY,
        type TEXT,
        period TEXT,
        summary TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ticket_events (
        id TEXT PRIMARY KEY,
        ticket_id TEXT NOT NULL,
        status TEXT NOT NULL,
        note TEXT,
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS ticket_comments (
        id TEXT PRIMARY KEY,
        ticket_id TEXT NOT NULL,
        author TEXT NOT NULL,
        comment TEXT NOT NULL,
        created_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS leave_requests (
        id TEXT PRIMARY KEY,
        employee_id TEXT NOT NULL,
        employee_name TEXT,
        days INTEGER NOT NULL,
        status TEXT NOT NULL,
        requested_at TEXT,
        decided_at TEXT,
        decided_by TEXT
    )""",
]


MIGRATIONS = [
    "ALTER TABLE tickets ADD COLUMN department TEXT",
    "ALTER TABLE tickets ADD COLUMN resolved_by_kb INTEGER DEFAULT 0",
    "ALTER TABLE tickets ADD COLUMN employee_id TEXT",
    "ALTER TABLE tickets ADD COLUMN notion_page_id TEXT",
    "ALTER TABLE employees ADD COLUMN is_new_joiner INTEGER DEFAULT 0",
    """CREATE TABLE IF NOT EXISTS leave_requests (
        id TEXT PRIMARY KEY,
        employee_id TEXT NOT NULL,
        employee_name TEXT,
        days INTEGER NOT NULL,
        status TEXT NOT NULL,
        requested_at TEXT,
        decided_at TEXT,
        decided_by TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS metrics_counters (
        name TEXT PRIMARY KEY,
        value INTEGER DEFAULT 0
    )""",
    """CREATE TABLE IF NOT EXISTS onboarding_tasks (
        id TEXT PRIMARY KEY,
        employee_id TEXT NOT NULL,
        title TEXT NOT NULL,
        category TEXT,
        status TEXT NOT NULL,
        created_at TEXT,
        completed_at TEXT
    )""",
]


def migrate():
    """Idempotent: creates missing tables, then adds columns that older seeded databases lack."""
    for stmt in SCHEMA:
        execute(stmt)
    for stmt in MIGRATIONS:
        try:
            execute(stmt)
        except Exception as e:
            if "duplicate column" not in str(e).lower():
                raise


def ping() -> dict:
    try:
        execute("SELECT 1")
        return {"status": "up"}
    except Exception as e:
        return {"status": "down", "error": str(e)}


def rows_to_dicts(result: dict) -> list[dict]:
    return result.get("rows", [])

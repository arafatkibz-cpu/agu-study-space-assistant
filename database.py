"""Read-only data access layer.

Security boundary:
* The measurements DB is opened with SQLite URI `mode=ro` AND `PRAGMA query_only=ON`,
  so even a bug elsewhere in the app cannot INSERT/UPDATE/DELETE/DROP.
* Every query is a fixed `SELECT` string; user input only ever travels through `?`
  placeholders. There is no string-concatenated SQL in this module.
* Guardrail audit events go to a *separate* file (audit_log.db) so the measurement
  DB itself never needs a writable handle at runtime. Message text is never logged.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent
AUDIT_DB_PATH = Path(os.getenv("AUDIT_DB_PATH", BASE_DIR / "audit_log.db"))


def db_path() -> Path:
    return Path(os.getenv("DB_PATH", BASE_DIR / "agu_spaces.db"))


@contextmanager
def read_only_connection() -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    try:
        yield con
    finally:
        con.close()


# ---------- fixed, parameterized SELECT statements ----------
SQL_ALL = "SELECT * FROM measurements ORDER BY record_id"
SQL_BY_SLOT = "SELECT * FROM measurements WHERE time_slot = ? ORDER BY record_id"
SQL_FILTERED = (
    "SELECT * FROM measurements "
    "WHERE (? IS NULL OR location = ?) "
    "AND (? IS NULL OR time_slot = ?) "
    "AND (? IS NULL OR location LIKE ? ESCAPE '\\' OR field_notes LIKE ? ESCAPE '\\') "
    "ORDER BY record_id"
)
SQL_COUNT = "SELECT COUNT(*) FROM measurements"
SQL_LOCATIONS = "SELECT DISTINCT location FROM measurements ORDER BY location"


def _rows(sql: str, params: tuple = ()) -> list[dict]:
    with read_only_connection() as con:
        return [dict(r) for r in con.execute(sql, params).fetchall()]


def all_measurements() -> list[dict]:
    return _rows(SQL_ALL)


def measurements_for_slot(time_slot: str) -> list[dict]:
    return _rows(SQL_BY_SLOT, (time_slot,))


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def filtered_measurements(location: str | None, time_slot: str | None, search: str | None) -> list[dict]:
    like = f"%{_escape_like(search)}%" if search else None
    return _rows(SQL_FILTERED, (location, location, time_slot, time_slot, search, like, like))


def record_count() -> int:
    with read_only_connection() as con:
        return con.execute(SQL_COUNT).fetchone()[0]


def locations() -> list[str]:
    return [r["location"] for r in _rows(SQL_LOCATIONS)]


def attempt_write_for_demo() -> str:
    """Security self-test: prove the runtime connection refuses writes."""
    try:
        with read_only_connection() as con:
            con.execute("DELETE FROM measurements WHERE record_id = ?", ("M01",))
        return "UNEXPECTED: write succeeded"
    except sqlite3.Error as exc:  # expected path
        return f"Blocked by SQLite: {exc}"


# ---------- guardrail audit log (separate file, no message content) ----------
_audit_lock = threading.Lock()
_AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS guardrail_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_utc TEXT NOT NULL,
    guardrail TEXT NOT NULL,
    endpoint TEXT NOT NULL
);
"""


def _audit_con() -> sqlite3.Connection:
    con = sqlite3.connect(AUDIT_DB_PATH, check_same_thread=False)
    con.executescript(_AUDIT_SCHEMA)
    return con


def log_guardrail(guardrail: str, endpoint: str = "/api/chat") -> None:
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with _audit_lock:
        con = _audit_con()
        try:
            con.execute(
                "INSERT INTO guardrail_events (ts_utc, guardrail, endpoint) VALUES (?, ?, ?)",
                (ts, guardrail, endpoint),
            )
            con.commit()
        finally:
            con.close()


def recent_guardrail_events(limit: int = 25) -> dict:
    with _audit_lock:
        con = _audit_con()
        try:
            rows = con.execute(
                "SELECT ts_utc, guardrail, endpoint FROM guardrail_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            totals = con.execute(
                "SELECT guardrail, COUNT(*) FROM guardrail_events GROUP BY guardrail ORDER BY guardrail"
            ).fetchall()
        finally:
            con.close()
    return {
        "recent": [{"ts_utc": r[0], "guardrail": r[1], "endpoint": r[2]} for r in rows],
        "totals": {g: c for g, c in totals},
    }

"""SQLite persistence layer for multi-client ABA reauthorization workflow.

Stores clients, auth periods, extracted clinical data, and generated narratives.
All JSON-serialized Pydantic models are stored as TEXT columns.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from schemas.clinical_data import ExtractedClinicalData
from schemas.narrative import AnthemReauthNarrative, Narrative, ReauthTemplate, TemplateSection, parse_narrative

# ABA_DB_PATH lets a test or demo run against a throwaway database
DB_PATH = Path(os.environ.get("ABA_DB_PATH") or Path(__file__).parent / "aba_auth.db")


def _now() -> str:
    return datetime.utcnow().isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


# Only one thread at a time may have a connection open. SQLite 3.51.0 (what Python ships with on
# some current Macs) can deadlock inside the library when several threads open and close
# connections to the same file at once, which froze the whole API. Every database call here is a
# few milliseconds, so taking turns costs nothing noticeable. Re-entrant, so a function that calls
# another store function while it holds a connection doesn't wait on itself.
_db_lock = threading.RLock()


@contextmanager
def get_db():
    """Context manager for database connections with WAL mode."""
    with _db_lock:
        conn = sqlite3.connect(str(DB_PATH))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def init_db():
    """Create tables if they don't exist."""
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS clients (
                id TEXT PRIMARY KEY,
                client_identifier TEXT,
                display_name TEXT NOT NULL,
                diagnosis_codes TEXT DEFAULT '[]',
                date_of_birth TEXT,
                payor TEXT DEFAULT 'anthem_blue_cross_ca',
                status TEXT DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_periods (
                id TEXT PRIMARY KEY,
                client_id TEXT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
                period_start TEXT NOT NULL,
                period_end TEXT NOT NULL,
                status TEXT DEFAULT 'draft',
                extracted_data TEXT,
                narrative_data TEXT,
                validation_result TEXT,
                uploaded_filename TEXT,
                uploaded_at TEXT,
                extracted_at TEXT,
                generated_at TEXT,
                exported_at TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Practice-supplied payor templates. Only structure and style are stored
            -- (section titles/guidance, tone notes) -- never the uploaded report itself.
            CREATE TABLE IF NOT EXISTS payor_templates (
                id TEXT PRIMARY KEY,
                payor TEXT NOT NULL,
                name TEXT NOT NULL,
                sections TEXT NOT NULL,
                style_notes TEXT DEFAULT '',
                source_filename TEXT,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Settings saved as JSON. scope is 'practice' (shared) or 'user:<username>'.
            CREATE TABLE IF NOT EXISTS app_settings (
                scope TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Billing codes. A removed code is kept (is_active = 0) so records that use it
            -- can still show its label. An empty table means the defaults are in use.
            CREATE TABLE IF NOT EXISTS service_types (
                code TEXT PRIMARY KEY,
                label TEXT NOT NULL,
                minutes_per_unit INTEGER NOT NULL,
                delivered_by TEXT NOT NULL,
                counts_as_direct INTEGER NOT NULL,
                counts_as_supervision INTEGER NOT NULL,
                position INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Signed-in browsers. Kept here rather than only in the cookie so that signing out,
            -- removing a user or resetting a password really ends the session.
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_seen REAL NOT NULL
            );

            -- Who did what, and when. Ids only, never names or clinical content. The triggers
            -- make it append-only for the app.
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                username TEXT,
                ip TEXT,
                action TEXT NOT NULL,
                status INTEGER,
                client_id TEXT,
                period_id TEXT,
                detail TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_audit_username ON audit_log(username, id);
            CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
                BEGIN SELECT RAISE(ABORT, 'the activity log cannot be changed'); END;
            CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
                BEGIN SELECT RAISE(ABORT, 'the activity log cannot be changed'); END;

            CREATE INDEX IF NOT EXISTS idx_payor_templates_payor
                ON payor_templates(payor, is_active);

            CREATE INDEX IF NOT EXISTS idx_auth_periods_client
                ON auth_periods(client_id);
            CREATE INDEX IF NOT EXISTS idx_auth_periods_status
                ON auth_periods(status);
            CREATE INDEX IF NOT EXISTS idx_clients_status
                ON clients(status);
        """)


# ── Client CRUD ──────────────────────────────────────────────────────

def create_client(
    display_name: str,
    client_identifier: Optional[str] = None,
    diagnosis_codes: Optional[list[str]] = None,
    payor: str = "anthem_blue_cross_ca",
) -> str:
    """Create a new client. Returns client ID."""
    client_id = _new_id()
    now = _now()
    with get_db() as conn:
        conn.execute(
            """INSERT INTO clients (id, client_identifier, display_name, diagnosis_codes, payor, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (client_id, client_identifier, display_name, json.dumps(diagnosis_codes or []), payor, now, now),
        )
    return client_id


def update_client(client_id: str, **kwargs):
    """Update client fields. Pass field=value pairs."""
    allowed = {"display_name", "client_identifier", "diagnosis_codes", "date_of_birth", "payor", "status"}
    updates = {k: v for k, v in kwargs.items() if k in allowed}
    if not updates:
        return
    if "diagnosis_codes" in updates and isinstance(updates["diagnosis_codes"], list):
        updates["diagnosis_codes"] = json.dumps(updates["diagnosis_codes"])
    updates["updated_at"] = _now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [client_id]
    with get_db() as conn:
        conn.execute(f"UPDATE clients SET {set_clause} WHERE id = ?", values)


def get_client(client_id: str) -> Optional[dict]:
    """Get a single client by ID."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    if row is None:
        return None
    d = dict(row)
    d["diagnosis_codes"] = json.loads(d["diagnosis_codes"]) if d["diagnosis_codes"] else []
    return d


def list_clients(status: str = "active") -> list[dict]:
    """List all clients with the given status."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM clients WHERE status = ? ORDER BY display_name", (status,)
        ).fetchall()
    result = []
    for row in rows:
        d = dict(row)
        d["diagnosis_codes"] = json.loads(d["diagnosis_codes"]) if d["diagnosis_codes"] else []
        result.append(d)
    return result


def delete_client(client_id: str):
    """Delete a client and all their auth periods."""
    with get_db() as conn:
        conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))


# ── Auth Period CRUD ─────────────────────────────────────────────────

def create_auth_period(
    client_id: str,
    period_start: str,
    period_end: str,
) -> str:
    """Create a new auth period for a client. Returns period ID."""
    period_id = _new_id()
    now = _now()
    with get_db() as conn:
        conn.execute(
            """INSERT INTO auth_periods (id, client_id, period_start, period_end, status, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'draft', ?, ?)""",
            (period_id, client_id, period_start, period_end, now, now),
        )
    return period_id


def get_auth_period(period_id: str) -> Optional[dict]:
    """Get a single auth period by ID, with deserialized JSON fields."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM auth_periods WHERE id = ?", (period_id,)).fetchone()
    if row is None:
        return None
    return _deserialize_period(dict(row))


def list_auth_periods(client_id: str) -> list[dict]:
    """List all auth periods for a client, newest first."""
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM auth_periods WHERE client_id = ? ORDER BY period_end DESC",
            (client_id,),
        ).fetchall()
    return [_deserialize_period(dict(row)) for row in rows]


def get_prior_period(client_id: str, current_period_id: str) -> Optional[dict]:
    """Get the auth period immediately before the current one (for comparison)."""
    current = get_auth_period(current_period_id)
    if not current:
        return None
    with get_db() as conn:
        row = conn.execute(
            """SELECT * FROM auth_periods
               WHERE client_id = ? AND id != ? AND period_end <= ?
               ORDER BY period_end DESC LIMIT 1""",
            (client_id, current_period_id, current["period_start"]),
        ).fetchone()
    if row is None:
        return None
    return _deserialize_period(dict(row))


def _deserialize_period(d: dict) -> dict:
    """Deserialize JSON fields in an auth_period row."""
    if d.get("extracted_data"):
        try:
            d["extracted_data_parsed"] = ExtractedClinicalData.model_validate_json(d["extracted_data"])
        except Exception:
            d["extracted_data_parsed"] = None
    else:
        d["extracted_data_parsed"] = None

    if d.get("narrative_data"):
        try:
            d["narrative_data_parsed"] = parse_narrative(d["narrative_data"])
        except Exception:
            d["narrative_data_parsed"] = None
    else:
        d["narrative_data_parsed"] = None

    if d.get("validation_result"):
        try:
            d["validation_result_parsed"] = json.loads(d["validation_result"])
        except Exception:
            d["validation_result_parsed"] = None
    else:
        d["validation_result_parsed"] = None

    return d


# ── Save pipeline outputs ────────────────────────────────────────────

def save_extraction(
    period_id: str,
    clinical_data: ExtractedClinicalData,
    filename: str,
    validation_result: Optional[dict] = None,
):
    """Save extracted clinical data to an auth period."""
    now = _now()
    with get_db() as conn:
        conn.execute(
            """UPDATE auth_periods
               SET extracted_data = ?, validation_result = ?,
                   uploaded_filename = ?, extracted_at = ?,
                   status = CASE WHEN status = 'draft' THEN 'in_progress' ELSE status END,
                   updated_at = ?
               WHERE id = ?""",
            (
                clinical_data.model_dump_json(),
                json.dumps(validation_result) if validation_result else None,
                filename,
                now,
                now,
                period_id,
            ),
        )


def save_clinical_data(period_id: str, clinical_data: ExtractedClinicalData, validation_result: Optional[dict] = None):
    """Save edited clinical data (from Review page)."""
    now = _now()
    with get_db() as conn:
        conn.execute(
            """UPDATE auth_periods
               SET extracted_data = ?, validation_result = ?, updated_at = ?
               WHERE id = ?""",
            (
                clinical_data.model_dump_json(),
                json.dumps(validation_result) if validation_result else None,
                now,
                period_id,
            ),
        )


def save_narrative(period_id: str, narrative: Narrative):
    """Save generated/edited narrative."""
    now = _now()
    with get_db() as conn:
        conn.execute(
            """UPDATE auth_periods
               SET narrative_data = ?, generated_at = ?,
                   status = 'generated', updated_at = ?
               WHERE id = ?""",
            (narrative.model_dump_json(), now, now, period_id),
        )


def save_export(period_id: str):
    """Mark an auth period as exported."""
    now = _now()
    with get_db() as conn:
        conn.execute(
            """UPDATE auth_periods
               SET exported_at = ?, status = 'exported', updated_at = ?
               WHERE id = ?""",
            (now, now, period_id),
        )


def mark_submitted(period_id: str):
    """Mark an auth period as submitted to the payor."""
    now = _now()
    with get_db() as conn:
        conn.execute(
            """UPDATE auth_periods SET status = 'submitted', updated_at = ? WHERE id = ?""",
            (now, period_id),
        )


def update_period_notes(period_id: str, notes: str):
    """Save BCBA notes on an auth period."""
    with get_db() as conn:
        conn.execute(
            "UPDATE auth_periods SET notes = ?, updated_at = ? WHERE id = ?",
            (notes, _now(), period_id),
        )


# ── Dashboard query ──────────────────────────────────────────────────

def get_dashboard_data() -> list[dict]:
    """
    Get all active clients with their most recent auth period info.
    Returns list sorted by auth expiration (soonest first).
    """
    with get_db() as conn:
        rows = conn.execute("""
            SELECT
                c.id AS client_id,
                c.display_name,
                c.client_identifier,
                c.diagnosis_codes,
                c.payor,
                ap.id AS period_id,
                ap.period_start,
                ap.period_end,
                ap.status AS period_status,
                ap.updated_at AS period_updated,
                ap.uploaded_filename
            FROM clients c
            LEFT JOIN auth_periods ap ON ap.id = (
                SELECT id FROM auth_periods
                WHERE client_id = c.id
                ORDER BY period_end DESC
                LIMIT 1
            )
            WHERE c.status = 'active'
            ORDER BY
                CASE WHEN ap.period_end IS NULL THEN '9999-12-31' ELSE ap.period_end END ASC,
                c.display_name ASC
        """).fetchall()

    result = []
    today = date.today().isoformat()
    for row in rows:
        d = dict(row)
        d["diagnosis_codes"] = json.loads(d["diagnosis_codes"]) if d["diagnosis_codes"] else []

        # Calculate urgency
        if d["period_end"]:
            days_remaining = (date.fromisoformat(d["period_end"]) - date.today()).days
            d["days_until_expiry"] = days_remaining
            if days_remaining < 0:
                d["urgency"] = "expired"
            elif days_remaining <= 14:
                d["urgency"] = "critical"
            elif days_remaining <= 30:
                d["urgency"] = "soon"
            else:
                d["urgency"] = "ok"
        else:
            d["days_until_expiry"] = None
            d["urgency"] = "no_period"

        result.append(d)

    return result


# Auto-initialize on import
init_db()


# ── Payor templates ──────────────────────────────────────────────────

def _row_to_template(row) -> ReauthTemplate:
    return ReauthTemplate(
        id=row["id"],
        payor=row["payor"],
        name=row["name"],
        sections=[TemplateSection(**s) for s in json.loads(row["sections"])],
        style_notes=row["style_notes"] or "",
        source_filename=row["source_filename"],
    )


def save_template(
    payor: str,
    name: str,
    sections: list[TemplateSection],
    style_notes: str = "",
    source_filename: Optional[str] = None,
) -> str:
    """Save a template and make it the active one for the payor."""
    template_id = _new_id()
    now = _now()
    with get_db() as conn:
        conn.execute("UPDATE payor_templates SET is_active = 0 WHERE payor = ?", (payor,))
        conn.execute(
            """INSERT INTO payor_templates
               (id, payor, name, sections, style_notes, source_filename, is_active, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)""",
            (
                template_id, payor, name,
                json.dumps([s.model_dump() for s in sections]),
                style_notes, source_filename, now, now,
            ),
        )
    return template_id


def get_active_template(payor: str) -> Optional[ReauthTemplate]:
    """The template currently used for a payor, or None for the built-in default."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM payor_templates WHERE payor = ? AND is_active = 1 "
            "ORDER BY created_at DESC LIMIT 1",
            (payor,),
        ).fetchone()
    return _row_to_template(row) if row else None


def clear_active_template(payor: str):
    """Go back to the built-in default for a payor (keeps saved templates)."""
    with get_db() as conn:
        conn.execute("UPDATE payor_templates SET is_active = 0 WHERE payor = ?", (payor,))


# ── Settings and service types ───────────────────────────────────────

def get_settings(scope: str) -> dict:
    """What has been saved for a scope ('practice' or 'user:<username>'); {} if nothing has."""
    with get_db() as conn:
        row = conn.execute("SELECT value FROM app_settings WHERE scope = ?", (scope,)).fetchone()
    return json.loads(row["value"]) if row else {}


def save_settings(scope: str, value: dict):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO app_settings (scope, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(scope) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (scope, json.dumps(value), _now()),
        )


def list_service_types() -> list[dict]:
    """The service types in use, in the order they were saved. Empty until some are saved."""
    with get_db() as conn:
        rows = conn.execute(
            """SELECT code, label, minutes_per_unit, delivered_by, counts_as_direct, counts_as_supervision
               FROM service_types WHERE is_active = 1 ORDER BY position"""
        ).fetchall()
    return [
        {
            **dict(row),
            "counts_as_direct": bool(row["counts_as_direct"]),
            "counts_as_supervision": bool(row["counts_as_supervision"]),
        }
        for row in rows
    ]


def replace_service_types(service_types: list[dict]):
    """Make this list the service types in use. Codes left out are deactivated, not deleted."""
    now = _now()
    with get_db() as conn:
        conn.execute("UPDATE service_types SET is_active = 0, updated_at = ? WHERE is_active = 1", (now,))
        conn.executemany(
            """INSERT INTO service_types
               (code, label, minutes_per_unit, delivered_by, counts_as_direct, counts_as_supervision,
                position, is_active, created_at, updated_at)
               VALUES (:code, :label, :minutes_per_unit, :delivered_by, :counts_as_direct,
                       :counts_as_supervision, :position, 1, :now, :now)
               ON CONFLICT(code) DO UPDATE SET
                   label = excluded.label, minutes_per_unit = excluded.minutes_per_unit,
                   delivered_by = excluded.delivered_by, counts_as_direct = excluded.counts_as_direct,
                   counts_as_supervision = excluded.counts_as_supervision,
                   position = excluded.position, is_active = 1, updated_at = excluded.updated_at""",
            [{**row, "position": i, "now": now} for i, row in enumerate(service_types)],
        )


# ── Sessions ─────────────────────────────────────────────────────────

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(username: str) -> str:
    """Start a session and return its token. Only a hash of the token is stored."""
    token = secrets.token_urlsafe(32)
    now = time.time()
    with get_db() as conn:
        conn.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (_token_hash(token), username, now, now))
    return token


def touch_session(token: str, idle_seconds: float, max_seconds: float) -> Optional[str]:
    """The session's username, marking it as just used, or None if it has ended or run out."""
    now = time.time()
    with get_db() as conn:
        conn.execute(
            "DELETE FROM sessions WHERE last_seen < ? OR created_at < ?", (now - idle_seconds, now - max_seconds)
        )
        row = conn.execute("SELECT username FROM sessions WHERE token_hash = ?", (_token_hash(token),)).fetchone()
        if row is None:
            return None
        conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, _token_hash(token)))
    return row["username"]


def end_session(token: str) -> None:
    with get_db() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def end_user_sessions(username: str) -> None:
    with get_db() as conn:
        conn.execute("DELETE FROM sessions WHERE username = ?", (username,))


# ── Activity log ─────────────────────────────────────────────────────

def record_activity(
    action: str,
    username: Optional[str] = None,
    ip: Optional[str] = None,
    status: Optional[int] = None,
    client_id: Optional[str] = None,
    period_id: Optional[str] = None,
    detail: Optional[str] = None,
) -> None:
    with get_db() as conn:
        conn.execute(
            """INSERT INTO audit_log (at, username, ip, action, status, client_id, period_id, detail)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (_now(), username, ip, action, status, client_id, period_id, detail),
        )


def list_activity(limit: int, before_id: Optional[int] = None, username: Optional[str] = None) -> list[dict]:
    """Newest first. The client is looked up now, so the log itself holds only ids."""
    with get_db() as conn:
        rows = conn.execute(
            """SELECT a.*, c.id AS known_client_id, c.display_name AS client_name
               FROM audit_log a
               LEFT JOIN auth_periods p ON p.id = a.period_id
               LEFT JOIN clients c ON c.id = COALESCE(a.client_id, p.client_id)
               WHERE (? IS NULL OR a.id < ?) AND (? IS NULL OR a.username = ?)
               ORDER BY a.id DESC LIMIT ?""",
            (before_id, before_id, username, username, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def activity_usernames() -> list[str]:
    with get_db() as conn:
        rows = conn.execute("SELECT DISTINCT username FROM audit_log WHERE username IS NOT NULL ORDER BY username")
        return [row["username"] for row in rows]

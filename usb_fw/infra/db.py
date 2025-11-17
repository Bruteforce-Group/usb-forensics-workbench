"""SQLite database connection, migrations, and repository functions."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from usb_fw.config import get_settings
from usb_fw.core.models import Case, Device, Image, Macro, MacroParameter, Operation, SandboxSession


class Database:
    """Database connection and operations."""

    def __init__(self, db_path: Path | None = None) -> None:
        """Initialize database connection."""
        settings = get_settings()
        self.db_path = db_path or settings.resolved_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        # Cases
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS cases (
                id TEXT PRIMARY KEY,
                display_name TEXT,
                description TEXT,
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                root_path TEXT
            )
        """
        )

        # Devices
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY,
                usb_id TEXT NOT NULL,
                serial TEXT,
                description TEXT NOT NULL,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                notes TEXT
            )
        """
        )

        # Case-Device relationships
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS case_devices (
                case_id TEXT NOT NULL,
                device_id TEXT NOT NULL,
                PRIMARY KEY (case_id, device_id),
                FOREIGN KEY (case_id) REFERENCES cases(id),
                FOREIGN KEY (device_id) REFERENCES devices(id)
            )
        """
        )

        # Images
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS images (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                device_usb_id TEXT NOT NULL,
                image_path TEXT NOT NULL,
                created_at TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                hash_sha256 TEXT,
                hash_md5 TEXT,
                label TEXT,
                FOREIGN KEY (case_id) REFERENCES cases(id)
            )
        """
        )

        # Operations
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS operations (
                id TEXT PRIMARY KEY,
                case_id TEXT,
                device_usb_id TEXT,
                image_id TEXT,
                type TEXT NOT NULL,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT DEFAULT 'pending',
                details_json TEXT,
                correlation_id TEXT,
                FOREIGN KEY (case_id) REFERENCES cases(id),
                FOREIGN KEY (image_id) REFERENCES images(id)
            )
        """
        )

        # Macros
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS macros (
                name TEXT PRIMARY KEY,
                description TEXT NOT NULL,
                definition_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """
        )

        # Sandbox sessions
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sandbox_sessions (
                id TEXT PRIMARY KEY,
                case_id TEXT NOT NULL,
                device_usb_id TEXT,
                image_id TEXT,
                container_id TEXT,
                status TEXT DEFAULT 'creating',
                created_at TEXT NOT NULL,
                notes TEXT,
                FOREIGN KEY (case_id) REFERENCES cases(id),
                FOREIGN KEY (image_id) REFERENCES images(id)
            )
        """
        )

        conn.commit()
        conn.close()

    def get_connection(self) -> sqlite3.Connection:
        """Get database connection."""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        # Enable WAL mode for better concurrency
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn


# Repository functions

_db: Database | None = None


def get_db() -> Database:
    """Get singleton database instance."""
    global _db
    if _db is None:
        _db = Database()
    return _db


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Convert SQLite row to dictionary."""
    return dict(row)


# Case operations

def create_case(case: Case) -> None:
    """Create a new case."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO cases (id, display_name, description, status, created_at, updated_at, root_path)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """,
        (
            case.id,
            case.display_name,
            case.description,
            case.status,
            case.created_at.isoformat(),
            case.updated_at.isoformat(),
            case.root_path,
        ),
    )
    conn.commit()
    conn.close()


def get_case(case_id: str) -> Case | None:
    """Get case by ID."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM cases WHERE id = ?", (case_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = _row_to_dict(row)
    return Case(
        id=d["id"],
        display_name=d["display_name"],
        description=d["description"],
        status=d["status"],
        created_at=datetime.fromisoformat(d["created_at"]),
        updated_at=datetime.fromisoformat(d["updated_at"]),
        root_path=d["root_path"],
    )


def list_cases() -> list[Case]:
    """List all cases."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM cases ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    cases = []
    for row in rows:
        d = _row_to_dict(row)
        cases.append(
            Case(
                id=d["id"],
                display_name=d["display_name"],
                description=d["description"],
                status=d["status"],
                created_at=datetime.fromisoformat(d["created_at"]),
                updated_at=datetime.fromisoformat(d["updated_at"]),
                root_path=d["root_path"],
            )
        )
    return cases


# Device operations

def create_device(device: Device) -> None:
    """Create or update device."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO devices (id, usb_id, serial, description, first_seen_at, last_seen_at, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            last_seen_at = excluded.last_seen_at,
            description = excluded.description,
            notes = COALESCE(excluded.notes, notes)
    """,
        (
            device.id,
            device.usb_id,
            device.serial,
            device.description,
            device.first_seen_at.isoformat(),
            device.last_seen_at.isoformat(),
            device.notes,
        ),
    )
    conn.commit()
    conn.close()


def get_device(device_id: str) -> Device | None:
    """Get device by ID."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM devices WHERE id = ?", (device_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = _row_to_dict(row)
    return Device(
        id=d["id"],
        usb_id=d["usb_id"],
        serial=d["serial"],
        description=d["description"],
        first_seen_at=datetime.fromisoformat(d["first_seen_at"]),
        last_seen_at=datetime.fromisoformat(d["last_seen_at"]),
        notes=d["notes"],
    )


def link_device_to_case(case_id: str, device_id: str) -> None:
    """Link device to case."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO case_devices (case_id, device_id) VALUES (?, ?)",
        (case_id, device_id),
    )
    conn.commit()
    conn.close()


# Image operations

def create_image(image: Image) -> None:
    """Create image record."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO images (id, case_id, device_usb_id, image_path, created_at, size_bytes, hash_sha256, hash_md5, label)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (
            image.id,
            image.case_id,
            image.device_usb_id,
            image.image_path,
            image.created_at.isoformat(),
            image.size_bytes,
            image.hash_sha256,
            image.hash_md5,
            image.label,
        ),
    )
    conn.commit()
    conn.close()


def get_image(image_id: str) -> Image | None:
    """Get image by ID."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM images WHERE id = ?", (image_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = _row_to_dict(row)
    return Image(
        id=d["id"],
        case_id=d["case_id"],
        device_usb_id=d["device_usb_id"],
        image_path=d["image_path"],
        created_at=datetime.fromisoformat(d["created_at"]),
        size_bytes=d["size_bytes"],
        hash_sha256=d["hash_sha256"],
        hash_md5=d["hash_md5"],
        label=d["label"],
    )


def list_images_for_case(case_id: str) -> list[Image]:
    """List images for a case."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM images WHERE case_id = ? ORDER BY created_at DESC", (case_id,))
    rows = cursor.fetchall()
    conn.close()
    images = []
    for row in rows:
        d = _row_to_dict(row)
        images.append(
            Image(
                id=d["id"],
                case_id=d["case_id"],
                device_usb_id=d["device_usb_id"],
                image_path=d["image_path"],
                created_at=datetime.fromisoformat(d["created_at"]),
                size_bytes=d["size_bytes"],
                hash_sha256=d["hash_sha256"],
                hash_md5=d["hash_md5"],
                label=d["label"],
            )
        )
    return images


def get_last_image_for_case(case_id: str) -> Image | None:
    """Get last image for a case."""
    images = list_images_for_case(case_id)
    return images[0] if images else None


# Operation operations

def create_operation(operation: Operation) -> None:
    """Create operation record."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO operations (id, case_id, device_usb_id, image_id, type, started_at, completed_at, status, details_json, correlation_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (
            operation.id,
            operation.case_id,
            operation.device_usb_id,
            operation.image_id,
            operation.type,
            operation.started_at.isoformat(),
            operation.completed_at.isoformat() if operation.completed_at else None,
            operation.status,
            operation.details_json,
            operation.correlation_id,
        ),
    )
    conn.commit()
    conn.close()


def update_operation(operation_id: str, status: str | None = None, completed_at: datetime | None = None, details_json: str | None = None) -> None:
    """Update operation."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    updates = []
    params = []
    if status is not None:
        updates.append("status = ?")
        params.append(status)
    if completed_at is not None:
        updates.append("completed_at = ?")
        params.append(completed_at.isoformat())
    if details_json is not None:
        updates.append("details_json = ?")
        params.append(details_json)
    if updates:
        params.append(operation_id)
        cursor.execute(f"UPDATE operations SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
    conn.close()


# Macro operations

def create_macro(macro: Macro) -> None:
    """Create or update macro."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    now = datetime.utcnow().isoformat()
    definition = {
        "description": macro.description,
        "parameters": [p.model_dump() for p in macro.parameters],
        "steps": macro.steps,
    }
    cursor.execute(
        """
        INSERT INTO macros (name, description, definition_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET
            description = excluded.description,
            definition_json = excluded.definition_json,
            updated_at = excluded.updated_at
    """,
        (macro.name, macro.description, json.dumps(definition), now, now),
    )
    conn.commit()
    conn.close()


def get_macro(name: str) -> Macro | None:
    """Get macro by name."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM macros WHERE name = ?", (name,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = _row_to_dict(row)
    definition = json.loads(d["definition_json"])
    return Macro(
        name=d["name"],
        description=d["description"],
        parameters=[MacroParameter(**p) for p in definition["parameters"]],
        steps=definition["steps"],
        created_at=datetime.fromisoformat(d["created_at"]) if d["created_at"] else None,
        updated_at=datetime.fromisoformat(d["updated_at"]) if d["updated_at"] else None,
    )


def list_macros() -> list[Macro]:
    """List all macros."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM macros ORDER BY name")
    rows = cursor.fetchall()
    conn.close()
    macros = []
    for row in rows:
        d = _row_to_dict(row)
        definition = json.loads(d["definition_json"])
        macros.append(
            Macro(
                name=d["name"],
                description=d["description"],
                parameters=[MacroParameter(**p) for p in definition["parameters"]],
                steps=definition["steps"],
                created_at=datetime.fromisoformat(d["created_at"]) if d["created_at"] else None,
                updated_at=datetime.fromisoformat(d["updated_at"]) if d["updated_at"] else None,
            )
        )
    return macros


# Sandbox operations

def create_sandbox_session(session: SandboxSession) -> None:
    """Create sandbox session."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO sandbox_sessions (id, case_id, device_usb_id, image_id, container_id, status, created_at, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """,
        (
            session.id,
            session.case_id,
            session.device_usb_id,
            session.image_id,
            session.container_id,
            session.status,
            session.created_at.isoformat(),
            session.notes,
        ),
    )
    conn.commit()
    conn.close()


def get_sandbox_session(session_id: str) -> SandboxSession | None:
    """Get sandbox session by ID."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM sandbox_sessions WHERE id = ?", (session_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    d = _row_to_dict(row)
    return SandboxSession(
        id=d["id"],
        case_id=d["case_id"],
        device_usb_id=d["device_usb_id"],
        image_id=d["image_id"],
        container_id=d["container_id"],
        status=d["status"],
        created_at=datetime.fromisoformat(d["created_at"]),
        notes=d["notes"],
    )


def list_sandbox_sessions(case_id: str | None = None) -> list[SandboxSession]:
    """List sandbox sessions."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    if case_id:
        cursor.execute("SELECT * FROM sandbox_sessions WHERE case_id = ? ORDER BY created_at DESC", (case_id,))
    else:
        cursor.execute("SELECT * FROM sandbox_sessions ORDER BY created_at DESC")
    rows = cursor.fetchall()
    conn.close()
    sessions = []
    for row in rows:
        d = _row_to_dict(row)
        sessions.append(
            SandboxSession(
                id=d["id"],
                case_id=d["case_id"],
                device_usb_id=d["device_usb_id"],
                image_id=d["image_id"],
                container_id=d["container_id"],
                status=d["status"],
                created_at=datetime.fromisoformat(d["created_at"]),
                notes=d["notes"],
            )
        )
    return sessions


def get_last_sandbox_for_case(case_id: str) -> SandboxSession | None:
    """Get last sandbox session for a case."""
    sessions = list_sandbox_sessions(case_id)
    return sessions[0] if sessions else None


def update_sandbox_session(session_id: str, status: str | None = None, container_id: str | None = None) -> None:
    """Update sandbox session."""
    conn = get_db().get_connection()
    cursor = conn.cursor()
    updates = []
    params = []
    if status is not None:
        updates.append("status = ?")
        params.append(status)
    if container_id is not None:
        updates.append("container_id = ?")
        params.append(container_id)
    if updates:
        params.append(session_id)
        cursor.execute(f"UPDATE sandbox_sessions SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
    conn.close()


"""Granular per-device permission scopes.

The peer API has always required an approved device and a matching bearer
token. Permissions add a second, explicit layer so an owner can keep a paired
computer trusted while limiting what it may do (for example, browse but not
download).

Safe defaults preserve the original behaviour for devices approved before
this layer existed: ``browse`` and ``download`` are allowed, while remote
playback control (not implemented yet) is not.
"""

from __future__ import annotations

from typing import Any, Optional

from .database import Database

BROWSE = "browse"
DOWNLOAD = "download"
REMOTE_PLAY = "remote_play"

SCOPES = (BROWSE, DOWNLOAD, REMOTE_PLAY)

SCOPE_LABELS = {
    BROWSE: "Browse shared library",
    DOWNLOAD: "Download shareable files",
    REMOTE_PLAY: "Remote playback control",
}

SCOPE_DESCRIPTIONS = {
    BROWSE: "List titles this device has explicitly marked shareable.",
    DOWNLOAD: "Fetch shareable files with resumable, verified transfers.",
    REMOTE_PLAY: "Reserved for the planned remote-control stage; not active yet.",
}

DEFAULT_ALLOWED = {
    BROWSE: True,
    DOWNLOAD: True,
    REMOTE_PLAY: False,
}


class DevicePermissionStore:
    """SQLite-backed permission rows, with safe defaults for missing rows."""

    def __init__(self, database: Database):
        self._db = database

    def get(self, device_id: str) -> dict[str, bool]:
        result = dict(DEFAULT_ALLOWED)
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT scope, allowed FROM device_permissions WHERE device_id = ?",
                (str(device_id),),
            ).fetchall()
        for row in rows:
            scope = str(row["scope"])
            if scope in result:
                result[scope] = bool(row["allowed"])
        return result

    def allowed(self, device_id: str, scope: str) -> bool:
        if scope not in DEFAULT_ALLOWED:
            return False
        with self._db.get_connection() as conn:
            row = conn.execute(
                """
                SELECT allowed FROM device_permissions
                WHERE device_id = ? AND scope = ?
                """,
                (str(device_id), scope),
            ).fetchone()
        if row is None:
            return DEFAULT_ALLOWED[scope]
        return bool(row["allowed"])

    def set(self, device_id: str, scope: str, allowed: bool) -> None:
        if scope not in DEFAULT_ALLOWED:
            raise ValueError(f"Unknown permission scope: {scope}")
        with self._db.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO device_permissions (device_id, scope, allowed, updated_at)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(device_id, scope) DO UPDATE SET
                    allowed = excluded.allowed,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (str(device_id), scope, int(bool(allowed))),
            )
            conn.commit()

    def set_all(self, device_id: str, values: dict[str, bool]) -> None:
        for scope, allowed in values.items():
            if scope in DEFAULT_ALLOWED:
                self.set(device_id, scope, allowed)

    def clear(self, device_id: str) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                "DELETE FROM device_permissions WHERE device_id = ?", (str(device_id),)
            )
            conn.commit()

    def summary(self, device_id: str) -> str:
        values = self.get(device_id)
        enabled = [SCOPE_LABELS[scope].split()[0].lower() for scope in SCOPES if values[scope]]
        return ", ".join(enabled) if enabled else "no permissions"

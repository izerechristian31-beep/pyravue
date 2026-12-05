"""Persistence for devices that have been paired (or are awaiting approval)."""

from __future__ import annotations

import hmac
from typing import Any, Optional

from .database import Database


class TrustStore:
    """SQLite-backed trusted-device table.

    A device is only usable by the HTTP server when ``approved = 1`` and the
    supplied bearer token matches the stored token for that device.
    """

    def __init__(self, database: Database):
        self._db = database

    def get(self, device_id: str) -> Optional[dict[str, Any]]:
        with self._db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM trusted_devices WHERE device_id = ?", (device_id,)
            ).fetchone()
        return dict(row) if row else None

    def upsert_pending(
        self,
        device_id: str,
        device_name: str,
        host: str,
        port: int,
    ) -> None:
        """Record a pairing request as pending without granting access.

        If the device is already approved, only its network address is
        refreshed; it is never silently downgraded by an incoming request.
        """

        existing = self.get(device_id)
        with self._db.get_connection() as conn:
            if existing and existing.get("approved"):
                conn.execute(
                    """
                    UPDATE trusted_devices
                    SET device_name = ?, host = ?, port = ?,
                        last_seen = CURRENT_TIMESTAMP
                    WHERE device_id = ?
                    """,
                    (device_name, host, int(port), device_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO trusted_devices
                        (device_id, device_name, host, port, auth_token,
                         approved, last_seen)
                    VALUES (?, ?, ?, ?, NULL, 0, CURRENT_TIMESTAMP)
                    ON CONFLICT(device_id) DO UPDATE SET
                        device_name = excluded.device_name,
                        host = excluded.host,
                        port = excluded.port,
                        last_seen = CURRENT_TIMESTAMP
                    """,
                    (device_id, device_name, host, int(port)),
                )
            conn.commit()

    def approve(self, device_id: str, auth_token: str) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                """
                UPDATE trusted_devices
                SET auth_token = ?, approved = 1, last_seen = CURRENT_TIMESTAMP
                WHERE device_id = ?
                """,
                (auth_token, device_id),
            )
            conn.commit()

    def add_trusted(
        self,
        device_id: str,
        device_name: str,
        host: str,
        port: int,
        auth_token: str,
        approved: bool = True,
    ) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO trusted_devices
                    (device_id, device_name, host, port, auth_token,
                     approved, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    host = excluded.host,
                    port = excluded.port,
                    auth_token = excluded.auth_token,
                    approved = excluded.approved,
                    last_seen = CURRENT_TIMESTAMP
                """,
                (
                    device_id,
                    device_name,
                    host,
                    int(port),
                    auth_token,
                    int(bool(approved)),
                ),
            )
            conn.commit()

    def revoke(self, device_id: str) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                """
                UPDATE trusted_devices
                SET approved = 0, auth_token = NULL,
                    last_seen = CURRENT_TIMESTAMP
                WHERE device_id = ?
                """,
                (device_id,),
            )
            conn.commit()

    def remove(self, device_id: str) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                "DELETE FROM trusted_devices WHERE device_id = ?", (device_id,)
            )
            conn.commit()

    def touch(self, device_id: str) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                """
                UPDATE trusted_devices
                SET last_seen = CURRENT_TIMESTAMP
                WHERE device_id = ?
                """,
                (device_id,),
            )
            conn.commit()

    def authenticate(self, device_id: Optional[str], token: Optional[str]) -> tuple[bool, str]:
        """Validate an incoming peer identity.

        Returns ``(allowed, reason)``. Reasons let the server distinguish
        authentication failures (401) from known-but-unapproved devices (403).
        """

        if not device_id or not token:
            return False, "missing"
        row = self.get(device_id)
        if row is None:
            return False, "unknown"
        if not row.get("approved"):
            return False, "pending"
        stored = row.get("auth_token") or ""
        if not stored or not hmac.compare_digest(str(stored), str(token)):
            return False, "invalid_token"
        self.touch(device_id)
        return True, "ok"

    def is_approved(self, device_id: str) -> bool:
        row = self.get(device_id)
        return bool(row and row.get("approved"))

    def get_token(self, device_id: str) -> Optional[str]:
        row = self.get(device_id)
        if row and row.get("approved"):
            return row.get("auth_token")
        return None

    def list_trusted(self) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM trusted_devices
                ORDER BY approved DESC, device_name COLLATE NOCASE
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def list_approved(self) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM trusted_devices
                WHERE approved = 1
                ORDER BY device_name COLLATE NOCASE
                """
            ).fetchall()
        return [dict(row) for row in rows]

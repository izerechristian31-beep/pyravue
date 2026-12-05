"""Persistence for in-progress and completed file transfers."""

from __future__ import annotations

from typing import Any, Optional

from .database import Database

_UPDATE_FIELDS = {
    "peer_device_id",
    "video_id",
    "filename",
    "expected_sha256",
    "total_bytes",
    "downloaded_bytes",
    "status",
    "local_path",
    "part_path",
    "error_message",
}


class TransferStore:
    def __init__(self, database: Database):
        self._db = database

    def create(
        self,
        *,
        peer_device_id: str,
        video_id: int,
        filename: str,
        expected_sha256: Optional[str],
        total_bytes: int,
        status: str,
        local_path: str,
        part_path: str,
    ) -> int:
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO transfers
                    (peer_device_id, video_id, filename, expected_sha256,
                     total_bytes, downloaded_bytes, status, local_path,
                     part_path, error_message, updated_at)
                VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, NULL, CURRENT_TIMESTAMP)
                """,
                (
                    peer_device_id,
                    int(video_id),
                    filename,
                    expected_sha256,
                    int(total_bytes),
                    status,
                    local_path,
                    part_path,
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def update(self, transfer_id: int, **fields: Any) -> None:
        unknown = set(fields) - _UPDATE_FIELDS
        if unknown:
            raise ValueError(f"Unknown transfer fields: {sorted(unknown)}")
        if not fields:
            return
        assignments = ", ".join(f"{name} = ?" for name in fields)
        values = list(fields.values())
        with self._db.get_connection() as conn:
            conn.execute(
                f"""
                UPDATE transfers
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (*values, int(transfer_id)),
            )
            conn.commit()

    def get(self, transfer_id: int) -> Optional[dict[str, Any]]:
        with self._db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM transfers WHERE id = ?", (int(transfer_id),)
            ).fetchone()
        return dict(row) if row else None

    def list_recent(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM transfers
                ORDER BY updated_at DESC, id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete(self, transfer_id: int) -> None:
        with self._db.get_connection() as conn:
            conn.execute("DELETE FROM transfers WHERE id = ?", (int(transfer_id),))
            conn.commit()

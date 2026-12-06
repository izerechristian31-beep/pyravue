"""Append-only local audit log used by the Brain and recovery views."""

from __future__ import annotations

from typing import Any, Optional

from .database import Database

SEVERITIES = ("info", "success", "warning", "error")


class AuditLog:
    def __init__(self, database: Database):
        self._db = database

    def record(
        self,
        category: str,
        action: str,
        detail: str = "",
        severity: str = "info",
    ) -> int:
        severity = severity if severity in SEVERITIES else "info"
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO audit_log (category, action, detail, severity)
                VALUES (?, ?, ?, ?)
                """,
                (str(category)[:60], str(action)[:160], str(detail)[:2000], severity),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def list_recent(
        self,
        limit: int = 50,
        *,
        category: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            if category:
                rows = conn.execute(
                    """
                    SELECT * FROM audit_log
                    WHERE category = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (str(category), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
        return [dict(row) for row in rows]

    def count(self, *, category: Optional[str] = None) -> int:
        with self._db.get_connection() as conn:
            if category:
                row = conn.execute(
                    "SELECT COUNT(*) AS total FROM audit_log WHERE category = ?",
                    (str(category),),
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) AS total FROM audit_log").fetchone()
        return int(row["total"]) if row else 0

    def clear(self) -> None:
        with self._db.get_connection() as conn:
            conn.execute("DELETE FROM audit_log")
            conn.commit()

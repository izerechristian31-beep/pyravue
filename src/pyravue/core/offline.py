"""Offline-first preference and durable action queue."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

from .config import ConfigService
from .database import Database

OFFLINE_PREF = "pref_offline_mode"
RECOVERY_PREF = "pref_auto_recovery"


class OfflineModeService:
    def __init__(self, database: Database, config: ConfigService):
        self._db = database
        self._config = config

    def enabled(self) -> bool:
        return bool(self._config.get_json(OFFLINE_PREF, False))

    def set_enabled(self, enabled: bool) -> None:
        self._config.set_json(OFFLINE_PREF, bool(enabled))

    def auto_recovery(self) -> bool:
        return bool(self._config.get_json(RECOVERY_PREF, True))

    def set_auto_recovery(self, enabled: bool) -> None:
        self._config.set_json(RECOVERY_PREF, bool(enabled))

    def queue(self, kind: str, payload: dict[str, Any]) -> int:
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO offline_queue (kind, payload_json, status)
                VALUES (?, ?, 'queued')
                """,
                (str(kind)[:60], json.dumps(payload)),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def list_queue(self, status: Optional[str] = None) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM offline_queue WHERE status = ? ORDER BY id",
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM offline_queue ORDER BY id DESC"
                ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["payload"] = json.loads(item.get("payload_json") or "{}")
            except (TypeError, ValueError):
                item["payload"] = {}
            result.append(item)
        return result

    def mark(
        self,
        queue_id: int,
        status: str,
        error: Optional[str] = None,
    ) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                """
                UPDATE offline_queue
                SET status = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (str(status), error, int(queue_id)),
            )
            conn.commit()

    def clear(self, status: Optional[str] = None) -> int:
        with self._db.get_connection() as conn:
            if status:
                cursor = conn.execute(
                    "DELETE FROM offline_queue WHERE status = ?", (status,)
                )
            else:
                cursor = conn.execute("DELETE FROM offline_queue")
            conn.commit()
            return int(cursor.rowcount or 0)

    def counts(self) -> dict[str, int]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS total FROM offline_queue GROUP BY status"
            ).fetchall()
        return {str(row["status"]): int(row["total"]) for row in rows}

    async def process(
        self,
        handler: Callable[[str, dict[str, Any]], Any],
    ) -> dict[str, int]:
        """Process queued items in order. ``handler`` may be async or sync."""

        import inspect

        completed = 0
        failed = 0
        for item in self.list_queue("queued"):
            try:
                result = handler(str(item["kind"]), dict(item.get("payload") or {}))
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:  # noqa: BLE001 - record and continue
                self.mark(int(item["id"]), "failed", str(exc)[:1000])
                failed += 1
            else:
                self.mark(int(item["id"]), "done", None)
                completed += 1
        return {"completed": completed, "failed": failed}

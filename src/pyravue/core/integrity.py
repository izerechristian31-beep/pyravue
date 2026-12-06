"""On-demand storage integrity scanning for catalogued videos."""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from .audit import AuditLog
from .database import Database
from .library import VideoLibrary, sha256_file


class StorageIntegrityScanner:
    """Recompute SHA-256 for local files and persist evidence.

    This is intentionally explicit and on-demand: hashing an entire library can
    take time, and the app should never present a stale scan as current.
    """

    def __init__(
        self,
        database: Database,
        library: VideoLibrary,
        audit: Optional[AuditLog] = None,
    ):
        self._db = database
        self._library = library
        self._audit = audit or AuditLog(database)

    def scan(self) -> dict[str, Any]:
        videos = self._library.list_videos()
        details: list[dict[str, Any]] = []
        ok_count = 0
        missing_count = 0
        mismatch_count = 0

        for video in videos:
            path = str(video.get("path") or "")
            expected = str(video.get("sha256") or "").lower()
            entry = {
                "video_id": int(video.get("id") or 0),
                "title": str(video.get("title") or "Untitled"),
                "path": path,
            }
            if not path or not os.path.isfile(path):
                entry.update(status="missing", expected=expected, actual="")
                missing_count += 1
                details.append(entry)
                continue
            try:
                actual = sha256_file(path)
            except OSError as exc:
                entry.update(status="unreadable", expected=expected, actual="", error=str(exc))
                missing_count += 1
                details.append(entry)
                continue
            if expected and actual != expected:
                entry.update(status="mismatch", expected=expected, actual=actual)
                mismatch_count += 1
            else:
                entry.update(status="ok", expected=expected or actual, actual=actual)
                ok_count += 1
                if not expected:
                    # Fill a missing baseline hash only after it was just computed.
                    try:
                        self._library.ensure_sha256(int(video["id"]))
                    except Exception:  # noqa: BLE001 - scan should continue
                        pass
            details.append(entry)

        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO integrity_scans
                    (started_at, finished_at, videos_checked, ok_count,
                     missing_count, mismatch_count, details_json)
                VALUES (CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, ?, ?, ?, ?, ?)
                """,
                (
                    len(videos),
                    ok_count,
                    missing_count,
                    mismatch_count,
                    json.dumps(details),
                ),
            )
            conn.commit()
            scan_id = int(cursor.lastrowid)

        severity = "error" if mismatch_count else ("warning" if missing_count else "success")
        self._audit.record(
            "integrity",
            "Storage integrity scan completed",
            f"{len(videos)} checked · {ok_count} ok · {missing_count} missing · "
            f"{mismatch_count} changed",
            severity,
        )
        return {
            "scan_id": scan_id,
            "videos_checked": len(videos),
            "ok_count": ok_count,
            "missing_count": missing_count,
            "mismatch_count": mismatch_count,
            "details": details,
        }

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM integrity_scans ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["scan_id"] = item.get("id")
            raw = item.pop("details_json", None)
            try:
                item["details"] = json.loads(raw) if raw else []
            except (TypeError, ValueError):
                item["details"] = []
            result.append(item)
        return result

    def latest(self) -> Optional[dict[str, Any]]:
        history = self.history(limit=1)
        return history[0] if history else None

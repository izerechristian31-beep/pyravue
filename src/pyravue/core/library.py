"""Video library storage and local file integrity helpers."""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any, Optional

from .database import Database


def sha256_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    """Compute the SHA-256 digest of a file without loading it into memory."""

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


class VideoLibrary:
    """CRUD operations for catalogued local videos.

    Only rows with ``shareable = 1`` are ever exposed to peers. The local
    filesystem path is never sent to remote peers; peers address videos by
    their catalogued integer ID only.
    """

    def __init__(self, database: Database):
        self._db = database

    def add_video(
        self,
        path: str,
        *,
        title: Optional[str] = None,
        rights_label: Optional[str] = None,
        shareable: bool = True,
        source_url: Optional[str] = None,
        duration_sec: Optional[float] = None,
        sha256: Optional[str] = None,
    ) -> int:
        resolved = os.path.realpath(os.path.expanduser(path))
        if not os.path.isfile(resolved):
            raise FileNotFoundError(f"Video file not found: {path}")

        size_bytes = os.path.getsize(resolved)
        digest = sha256 or sha256_file(resolved)
        display_title = title or os.path.basename(resolved)

        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO local_videos
                    (title, path, size_bytes, sha256, duration_sec,
                     rights_label, shareable, source_url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    title = excluded.title,
                    size_bytes = excluded.size_bytes,
                    sha256 = excluded.sha256,
                    duration_sec = excluded.duration_sec,
                    rights_label = excluded.rights_label,
                    shareable = excluded.shareable,
                    source_url = excluded.source_url
                """,
                (
                    display_title,
                    resolved,
                    size_bytes,
                    digest,
                    duration_sec,
                    rights_label,
                    int(bool(shareable)),
                    source_url,
                ),
            )
            conn.commit()
            cursor.execute("SELECT id FROM local_videos WHERE path = ?", (resolved,))
            row = cursor.fetchone()
        if row is None:  # pragma: no cover - defensive
            raise RuntimeError("Failed to store video")
        return int(row["id"])

    def get_video(self, video_id: int) -> Optional[dict[str, Any]]:
        with self._db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM local_videos WHERE id = ?", (int(video_id),)
            ).fetchone()
        return dict(row) if row else None

    def get_shareable_video(self, video_id: int) -> Optional[dict[str, Any]]:
        with self._db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM local_videos WHERE id = ? AND shareable = 1",
                (int(video_id),),
            ).fetchone()
        return dict(row) if row else None

    def list_videos(self) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM local_videos ORDER BY added_at DESC, id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def list_shareable(self) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM local_videos
                WHERE shareable = 1
                ORDER BY added_at DESC, id DESC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def ensure_sha256(self, video_id: int) -> Optional[str]:
        """Return the hash for a local video, computing it lazily if missing."""

        video = self.get_video(video_id)
        if video is None:
            return None
        if video.get("sha256") and video.get("size_bytes") is not None:
            return str(video["sha256"])
        path = video["path"]
        if not os.path.isfile(path):
            return None
        digest = sha256_file(path)
        size = os.path.getsize(path)
        with self._db.get_connection() as conn:
            conn.execute(
                "UPDATE local_videos SET sha256 = ?, size_bytes = ? WHERE id = ?",
                (digest, size, int(video_id)),
            )
            conn.commit()
        return digest

    def set_shareable(self, video_id: int, shareable: bool) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                "UPDATE local_videos SET shareable = ? WHERE id = ?",
                (int(bool(shareable)), int(video_id)),
            )
            conn.commit()

    @staticmethod
    def public_video(video: dict[str, Any]) -> dict[str, Any]:
        """Convert a DB row into the metadata safe to send to a peer."""

        return {
            "id": int(video["id"]),
            "title": video["title"],
            "filename": os.path.basename(video["path"]),
            "size_bytes": int(video["size_bytes"] or 0),
            "sha256": video.get("sha256"),
            "duration_sec": video.get("duration_sec"),
            "rights_label": video.get("rights_label"),
        }

    def public_shareable_videos(self) -> list[dict[str, Any]]:
        result = []
        for video in self.list_shareable():
            # Make sure every advertised file can be integrity-checked.
            if not video.get("sha256"):
                try:
                    video["sha256"] = self.ensure_sha256(int(video["id"]))
                except OSError:
                    continue
            result.append(self.public_video(video))
        return result


def fsync_directory(path: str) -> None:
    """Best-effort fsync of a directory so an atomic rename is durable."""

    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def now_timestamp() -> float:
    return time.time()

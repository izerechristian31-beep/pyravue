"""Local, rule-based PYRAVUE assistant.

The assistant answers a small set of questions about this installation using
SQLite state and short documented rules. It is not a language model, it does
not call the cloud, and it refuses to invent measurements.
"""

from __future__ import annotations

import os
import re
from typing import Any, Callable, Optional

from .config import ConfigService
from .database import Database
from .library import VideoLibrary
from .transfers import TransferStore
from .trust import TrustStore


def _human_bytes(value: int) -> str:
    size = float(max(0, int(value)))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


class LocalAssistant:
    def __init__(
        self,
        database: Database,
        library: VideoLibrary,
        trust: TrustStore,
        transfers: TransferStore,
        config: ConfigService,
        *,
        status_provider: Optional[Callable[[], dict[str, Any]]] = None,
    ):
        self._db = database
        self._library = library
        self._trust = trust
        self._transfers = transfers
        self._config = config
        self._status_provider = status_provider

    # ------------------------------------------------------------------
    def answer(self, question: str) -> dict[str, Any]:
        question = (question or "").strip()
        if not question:
            return self._reply(
                "Ask me about your library, paired devices, transfers, subtitles, "
                "offline mode, or how a feature works.",
                sources=["local rule engine"],
                intent="empty",
            )
        lowered = question.lower()
        intent, answer, sources = self._route(lowered, question)
        self._record(question, answer, sources)
        return self._reply(answer, sources=sources, intent=intent)

    def _route(
        self, lowered: str, original: str
    ) -> tuple[str, str, list[str]]:
        videos = self._library.list_videos()
        shareable = [video for video in videos if video.get("shareable")]
        missing = [
            video for video in videos if not os.path.isfile(str(video.get("path") or ""))
        ]
        total_bytes = sum(int(video.get("size_bytes") or 0) for video in videos)
        approved = self._trust.list_approved()
        transfers = self._transfers.list_recent(limit=200)
        failed = [
            item
            for item in transfers
            if item.get("status") in {"failed", "integrity_failed"}
        ]
        interrupted = [
            item for item in transfers if item.get("status") == "interrupted"
        ]

        if any(word in lowered for word in ("hello", "hi ", "hey")) and len(lowered) < 24:
            return (
                "greeting",
                "Hello. I am the local PYRAVUE assistant. I can read the library, "
                "trust store and transfer history on this computer. I cannot browse "
                "the internet or answer general-knowledge questions.",
                ["local rule engine"],
            )

        if any(word in lowered for word in ("library", "how many videos", "titles", "catalogue", "catalog")):
            return (
                "library",
                f"This computer has {len(videos)} catalogued title(s): "
                f"{len(shareable)} shareable and {len(videos) - len(shareable)} private. "
                f"The catalogue occupies {_human_bytes(total_bytes)} on disk. "
                + (f"{len(missing)} file(s) are currently missing." if missing else "Every catalogued file is present."),
                ["local_videos"],
            )

        if any(word in lowered for word in ("device", "peer", "trusted", "pair")):
            status = self._status_provider() if self._status_provider else {}
            running = "running" if status.get("started") else "not running"
            return (
                "devices",
                f"The peer server is {running}. {len(approved)} device(s) are trusted. "
                "Pairing always requires a six-digit PIN and explicit local approval on "
                "the other computer; a discovered device is never auto-trusted.",
                ["trusted_devices", "network state"],
            )

        if any(word in lowered for word in ("transfer", "download", "resume", "pause")):
            active = [
                item
                for item in transfers
                if item.get("status") in {"downloading", "verifying", "queued"}
            ]
            detail = f"{len(active)} active, {len(interrupted)} paused/resumable, {len(failed)} failed."
            if interrupted:
                detail += " Open Transfers and choose Resume to continue from the retained .part file."
            if failed:
                detail += " Failed or mismatched files were quarantined and never entered the library."
            return ("transfers", detail, ["transfers"])

        if any(word in lowered for word in ("subtitle", "caption", "srt", "vtt")):
            return (
                "subtitles",
                "The cinema player can import SRT and WebVTT subtitle files stored on this "
                "computer. Open a video, press Subtitles, then choose Import. Timing delay "
                "and font size are saved in Settings → Subtitles. PYRAVUE never downloads "
                "subtitles from third-party sites.",
                ["subtitle_tracks", "player"],
            )

        if any(word in lowered for word in ("offline", "airplane", "disconnected")):
            enabled = bool(self._config.get_json("pref_offline_mode", False))
            return (
                "offline",
                "Offline-first mode is "
                + ("ON. Remote libraries and downloads are blocked; requests can be queued." if enabled else "OFF.")
                + " Local playback, the library, subtitles and integrity scans keep working "
                "without any network connection. You can toggle it in Settings → Offline & Recovery.",
                ["settings"],
            )

        if any(word in lowered for word in ("integrity", "hash", "corrupt", "scan")):
            return (
                "integrity",
                "Open Storage Integrity and run a scan. PYRAVUE recomputes SHA-256 for each "
                "catalogued file, reports missing or changed files, and stores the result "
                "locally. A mismatch is evidence, not an automatic deletion.",
                ["integrity_scans", "local_videos"],
            )

        if any(word in lowered for word in ("privacy", "cloud", "ai", "telemetry", "data")):
            return (
                "privacy",
                "PYRAVUE stores accounts, library metadata, trust state and history in a "
                "local SQLite database. It has no cloud account, no telemetry, no external "
                "AI service, and its peer API binds a local LAN interface. Traffic is "
                "authenticated HTTP, not end-to-end encrypted.",
                ["settings", "audit_log"],
            )

        if any(word in lowered for word in ("source", "fastest", "which device has", "who has")):
            return (
                "sources",
                "Smart Source Switching compares the trusted devices that actually have a "
                "matching shareable title, measures each request, and ranks the real results. "
                "Open Remote Libraries and use Compare sources on a title; no unmeasured "
                "device is presented as the best source.",
                ["trusted_devices", "remote libraries"],
            )

        titles = self._title_matches(original)
        if titles:
            lines = "; ".join(
                f"“{video.get('title')}” on this computer" for video in titles[:4]
            )
            return (
                "titles",
                f"I found {len(titles)} local title(s) matching your words: {lines}.",
                ["local_videos"],
            )

        return (
            "fallback",
            "I can answer questions about the local library, trusted devices, transfers, "
            "subtitles, offline mode, integrity scans and privacy. I am a deterministic "
            "rule engine, so I do not answer general questions or invent network values. "
            "Try: “how big is my library?” or “how do I resume a transfer?”",
            ["local rule engine"],
        )

    def _title_matches(self, question: str) -> list[dict]:
        words = [
            word
            for word in re.findall(r"[a-zA-Z0-9]{4,}", question.lower())
            if word not in {"what", "which", "where", "when", "does", "have", "with", "about", "tell", "video", "videos", "movie", "movies", "there"}
        ]
        if not words:
            return []
        matches = []
        for video in self._library.list_videos():
            title = str(video.get("title") or "").lower()
            if any(word in title for word in words):
                matches.append(video)
        return matches

    def _reply(self, answer: str, *, sources: list[str], intent: str) -> dict[str, Any]:
        return {
            "answer": answer,
            "sources": sources,
            "intent": intent,
            "engine": "local deterministic rules",
        }

    def _record(self, question: str, answer: str, sources: list[str]) -> None:
        with self._db.get_connection() as conn:
            conn.execute(
                "INSERT INTO assistant_history (question, answer, sources) VALUES (?, ?, ?)",
                (question[:1000], answer[:4000], ", ".join(sources)[:400]),
            )
            conn.commit()

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM assistant_history ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(row) for row in rows]

    def clear_history(self) -> None:
        with self._db.get_connection() as conn:
            conn.execute("DELETE FROM assistant_history")
            conn.commit()

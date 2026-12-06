"""Local subtitle parsing and track storage.

Only subtitle files that already exist on this computer are imported. PYRAVUE
does not fetch subtitles from third-party services.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from .database import Database

_TIME_RE = re.compile(
    r"(?P<h>\d{1,2}):(?P<m>\d{2}):(?P<s>\d{2})[,.](?P<ms>\d{1,3})"
)
_ARROW_RE = re.compile(r"\s*-->\s*")


@dataclass(frozen=True)
class SubtitleCue:
    start: float
    end: float
    text: str


def _time_to_seconds(value: str) -> float:
    match = _TIME_RE.search(value.strip())
    if not match:
        raise ValueError(f"Invalid subtitle timestamp: {value!r}")
    ms = int(match.group("ms").ljust(3, "0")[:3])
    return (
        int(match.group("h")) * 3600
        + int(match.group("m")) * 60
        + int(match.group("s"))
        + ms / 1000.0
    )


def parse_subtitles(text: str, format_hint: str = "") -> list[SubtitleCue]:
    """Parse SRT or WebVTT text into ordered cues."""

    text = (text or "").replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    if format_hint.lower() == "vtt" or text.lstrip().startswith("WEBVTT"):
        text = re.sub(r"^WEBVTT[^\n]*\n", "", text.lstrip(), count=1)
        text = re.sub(r"^NOTE[^\n]*(?:\n(?!\n).*)*\n*", "", text, flags=re.MULTILINE)

    cues: list[SubtitleCue] = []
    blocks = re.split(r"\n\s*\n", text.strip()) if text.strip() else []
    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        timing_index = next(
            (index for index, line in enumerate(lines) if "-->" in line), None
        )
        if timing_index is None:
            continue
        parts = _ARROW_RE.split(lines[timing_index].strip())
        if len(parts) < 2:
            continue
        try:
            start = _time_to_seconds(parts[0])
            # Strip VTT cue settings after the end timestamp.
            end = _time_to_seconds(parts[1].split()[0])
        except ValueError:
            continue
        body = "\n".join(lines[timing_index + 1 :]).strip()
        if not body:
            continue
        cues.append(SubtitleCue(start=start, end=max(start, end), text=body))
    cues.sort(key=lambda cue: (cue.start, cue.end))
    return cues


def cue_at(cues: Iterable[SubtitleCue], position: float) -> Optional[str]:
    for cue in cues:
        if cue.start <= position <= cue.end:
            return cue.text
    return None


def _language_from_name(name: str) -> str:
    parts = os.path.splitext(name)[0].split(".")
    if len(parts) >= 2:
        candidate = parts[-1].lower()
        if 2 <= len(candidate) <= 5 and candidate.isalpha():
            return candidate
    return ""


class SubtitleManager:
    def __init__(self, database: Database):
        self._db = database

    def list_for(self, video_id: int) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM subtitle_tracks
                WHERE video_id = ?
                ORDER BY added_at, id
                """,
                (int(video_id),),
            ).fetchall()
        return [dict(row) for row in rows]

    def get(self, track_id: int) -> Optional[dict[str, Any]]:
        with self._db.get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM subtitle_tracks WHERE id = ?", (int(track_id),)
            ).fetchone()
        return dict(row) if row else None

    def import_file(
        self,
        video_id: int,
        path: str,
        *,
        label: Optional[str] = None,
        language: Optional[str] = None,
    ) -> int:
        resolved = os.path.realpath(os.path.expanduser(path))
        if not os.path.isfile(resolved):
            raise FileNotFoundError(f"Subtitle file not found: {path}")
        ext = os.path.splitext(resolved)[1].lower().lstrip(".")
        if ext not in {"srt", "vtt"}:
            raise ValueError("Only SRT and WebVTT subtitle files are supported")
        # Parse before committing metadata so broken files surface immediately.
        with open(resolved, "r", encoding="utf-8", errors="replace") as handle:
            cues = parse_subtitles(handle.read(), ext)
        if not cues:
            raise ValueError("No readable subtitle cues were found in that file")
        display_label = label or os.path.basename(resolved)
        detected_language = language if language is not None else _language_from_name(display_label)
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO subtitle_tracks
                    (video_id, path, label, language, format)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(video_id, path) DO UPDATE SET
                    label = excluded.label,
                    language = excluded.language,
                    format = excluded.format
                """,
                (int(video_id), resolved, display_label, detected_language, ext),
            )
            conn.commit()
            row = cursor.execute(
                "SELECT id FROM subtitle_tracks WHERE video_id = ? AND path = ?",
                (int(video_id), resolved),
            ).fetchone()
        if row is None:  # pragma: no cover - defensive
            raise RuntimeError("Failed to store subtitle track")
        return int(row["id"])

    def remove(self, track_id: int) -> None:
        with self._db.get_connection() as conn:
            conn.execute("DELETE FROM subtitle_tracks WHERE id = ?", (int(track_id),))
            conn.commit()

    def load(self, track_id: int) -> list[SubtitleCue]:
        track = self.get(track_id)
        if track is None:
            raise FileNotFoundError("Subtitle track record no longer exists")
        path = str(track.get("path") or "")
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Subtitle file is missing: {path}")
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return parse_subtitles(handle.read(), str(track.get("format") or ""))

"""Local-only user state stored as JSON in the settings table."""

from __future__ import annotations

import time
from typing import Any, Optional

from ..core.config import ConfigService

WATCHLIST_KEY = "watchlist_ids"
CONTINUE_KEY = "continue_watching"


def get_watchlist(config: ConfigService) -> list[int]:
    raw = config.get_json(WATCHLIST_KEY, [])
    if not isinstance(raw, list):
        return []
    result = []
    for value in raw:
        try:
            result.append(int(value))
        except (TypeError, ValueError):
            continue
    return result


def set_watchlist(config: ConfigService, ids: list[int]) -> None:
    config.set_json(WATCHLIST_KEY, sorted({int(value) for value in ids}))


def is_in_watchlist(config: ConfigService, video_id: int) -> bool:
    return int(video_id) in get_watchlist(config)


def toggle_watchlist(config: ConfigService, video_id: int) -> bool:
    ids = get_watchlist(config)
    video_id = int(video_id)
    if video_id in ids:
        ids = [value for value in ids if value != video_id]
        added = False
    else:
        ids.append(video_id)
        added = True
    set_watchlist(config, ids)
    return added


def get_continue_entries(config: ConfigService) -> list[dict[str, Any]]:
    raw = config.get_json(CONTINUE_KEY, {})
    if not isinstance(raw, dict):
        return []
    entries = []
    for key, value in raw.items():
        if not isinstance(value, dict):
            continue
        try:
            entry = dict(value)
            entry["video_id"] = int(entry.get("video_id") or key)
        except (TypeError, ValueError):
            continue
        entries.append(entry)
    entries.sort(key=lambda item: float(item.get("updated_at") or 0), reverse=True)
    return entries


def record_continue(
    config: ConfigService,
    video: dict[str, Any],
    position: float,
    duration: float,
) -> None:
    if duration <= 1:
        return
    entries = {str(item["video_id"]): item for item in get_continue_entries(config)}
    try:
        video_id = int(video["id"])
    except (KeyError, TypeError, ValueError):
        return
    ratio = max(0.0, min(1.0, position / duration))
    if ratio >= 0.97:
        entries.pop(str(video_id), None)
    else:
        entries[str(video_id)] = {
            "video_id": video_id,
            "title": str(video.get("title") or video.get("filename") or "Untitled"),
            "filename": str(video.get("filename") or ""),
            "path": str(video.get("path") or ""),
            "position": float(position),
            "duration": float(duration),
            "updated_at": time.time(),
        }
    config.set_json(CONTINUE_KEY, entries)


def remove_continue(config: ConfigService, video_id: int) -> None:
    entries = {str(item["video_id"]): item for item in get_continue_entries(config)}
    entries.pop(str(int(video_id)), None)
    config.set_json(CONTINUE_KEY, entries)


def clear_continue(config: ConfigService) -> None:
    config.set_json(CONTINUE_KEY, {})


def save_preference(config: ConfigService, key: str, value: Any) -> None:
    config.set_json(f"pref_{key}", value)


def load_preference(config: ConfigService, key: str, default: Optional[Any] = None) -> Any:
    return config.get_json(f"pref_{key}", default)

"""Deterministic natural-language search over the local library and providers.

This is deliberately a local rule engine. It does not call a language model,
does not upload queries, and never claims to understand more than its small,
documented grammar. Results always explain why they matched.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from .database import Database
from .library import VideoLibrary
from .providers import PROVIDERS

_DURATION_RE = re.compile(
    r"(under|below|less than|shorter than|over|above|more than|longer than)\s+"
    r"(\d+)\s*(minutes?|mins?|hours?|hrs?)",
    re.IGNORECASE,
)


def _parse_duration(query: str) -> tuple[Optional[str], Optional[float]]:
    match = _DURATION_RE.search(query)
    if not match:
        return None, None
    direction = match.group(1).lower()
    amount = float(match.group(2))
    unit = match.group(3).lower()
    seconds = amount * 3600 if unit.startswith("hour") or unit.startswith("hr") else amount * 60
    mode = "under" if direction in {"under", "below", "less than", "shorter than"} else "over"
    return mode, seconds


def _query_text(query: str) -> str:
    """Strip recognised filters so the remaining words are searchable."""

    text = _DURATION_RE.sub(" ", query)
    for phrase in (
        "show me", "find me", "find", "show", "search for", "search", "please",
        "i want", "videos", "video", "films", "film", "movies", "movie",
        "titles", "title", "that are", "which are",
        "in my library", "in the library", "local", "locally", "from providers",
        "online", "on the internet", "public domain", "open licence", "open license",
        "creative commons", "shareable", "private", "downloaded", "minutes", "minute",
    ):
        text = re.sub(rf"\b{re.escape(phrase)}\b", " ", text, flags=re.IGNORECASE)
    return " ".join(text.split()).strip().lower()


class NaturalLanguageSearch:
    def __init__(self, database: Database, library: VideoLibrary):
        self._db = database
        self._library = library

    # ------------------------------------------------------------------
    def search(self, query: str, *, limit: int = 24) -> dict[str, Any]:
        query = (query or "").strip()
        if not query:
            self._record(query, 0)
            return {"query": query, "results": [], "explanation": "Enter a search phrase."}

        lower = query.lower()
        duration_mode, duration_seconds = _parse_duration(query)
        needle = _query_text(query)
        want_shareable = "shareable" in lower or "shared" in lower
        want_private = "private" in lower
        want_public_domain = "public domain" in lower
        want_open = any(word in lower for word in ("open licence", "open license", "creative commons"))
        providers_only = any(word in lower for word in ("provider", "online", "internet", "archive", "nasa", "wikimedia", "loc", "library of congress"))
        local_only = any(word in lower for word in ("my library", "local", "downloaded", "on this computer"))

        results: list[dict[str, Any]] = []
        videos = self._library.list_videos()
        for video in videos:
            score = self._score_video(video, needle)
            if score <= 0 and needle:
                continue
            duration = float(video.get("duration_sec") or 0)
            if duration_mode == "under" and duration_seconds is not None:
                if not duration or duration > duration_seconds:
                    continue
            if duration_mode == "over" and duration_seconds is not None:
                if duration < duration_seconds:
                    continue
            if want_shareable and not video.get("shareable"):
                continue
            if want_private and video.get("shareable"):
                continue
            rights = str(video.get("rights_label") or "").lower()
            if want_public_domain and "public" not in rights:
                continue
            if want_open and not any(word in rights for word in ("open", "creative", "cc ")):
                continue
            if self._is_missing(video):
                continue
            results.append(
                {
                    "kind": "local",
                    "title": str(video.get("title") or "Untitled"),
                    "description": self._video_description(video),
                    "rights": video.get("rights_label") or "Not labelled",
                    "video": video,
                    "score": score,
                    "reason": self._video_reason(video, needle),
                }
            )

        if not local_only:
            for provider in self._provider_matches(needle):
                rights = str(provider.get("rights") or "").lower()
                if want_public_domain and "public" not in rights:
                    continue
                if want_open and "open" not in rights:
                    continue
                if want_shareable or want_private:
                    continue
                results.append(
                    {
                        "kind": "provider",
                        "title": provider["name"],
                        "description": provider["description"],
                        "rights": provider["rights"],
                        "provider": provider,
                        "score": 40,
                        "reason": "Legitimate provider catalogue match — opens the official site.",
                    }
                )

        results.sort(key=lambda item: (-int(item.get("score") or 0), str(item.get("title") or "").lower()))
        results = results[: max(1, int(limit))]
        explanation = self._explanation(
            needle,
            results,
            duration_mode,
            duration_seconds,
            want_shareable,
            want_private,
            want_public_domain,
            want_open,
        )
        self._record(query, len(results))
        return {
            "query": query,
            "results": results,
            "explanation": explanation,
            "filters": {
                "duration": duration_mode,
                "duration_seconds": duration_seconds,
                "shareable": want_shareable,
                "private": want_private,
                "public_domain": want_public_domain,
                "open_licence": want_open,
                "providers_only": providers_only,
                "local_only": local_only,
            },
        }

    # ------------------------------------------------------------------
    def _score_video(self, video: dict, needle: str) -> int:
        if not needle:
            return 1
        haystack = " ".join(
            str(video.get(key) or "") for key in ("title", "path", "rights_label", "source_url")
        ).lower()
        if needle in haystack:
            title = str(video.get("title") or "").lower()
            if needle in title:
                return 120 if title.startswith(needle) else 100
            return 70
        words = [word for word in needle.split() if len(word) > 2]
        if not words:
            return 0
        matched = sum(1 for word in words if word in haystack)
        if matched == len(words):
            return 60
        if matched:
            return 20 + 10 * matched
        return 0

    def _provider_matches(self, needle: str) -> list[dict]:
        if not needle:
            return list(PROVIDERS)
        matches = []
        for provider in PROVIDERS:
            haystack = " ".join(
                [
                    provider["name"],
                    provider["category"],
                    provider["description"],
                    provider["rights"],
                    " ".join(text for text, _tone in provider["tags"]),
                ]
            ).lower()
            if needle in haystack:
                matches.append(provider)
            else:
                words = [word for word in needle.split() if len(word) > 2]
                if words and any(word in haystack for word in words):
                    matches.append(provider)
        return matches

    @staticmethod
    def _is_missing(video: dict) -> bool:
        import os

        return not os.path.isfile(str(video.get("path") or ""))

    @staticmethod
    def _video_description(video: dict) -> str:
        parts = ["Local library"]
        if video.get("rights_label"):
            parts.append(str(video["rights_label"]))
        if video.get("shareable"):
            parts.append("shareable")
        if video.get("size_bytes"):
            parts.append(f"{int(video['size_bytes']) / (1024 * 1024):.1f} MiB")
        return " · ".join(parts)

    @staticmethod
    def _video_reason(video: dict, needle: str) -> str:
        title = str(video.get("title") or "")
        if needle and needle in title.lower():
            return f"Title contains “{needle}”."
        if needle:
            return "Metadata or filesystem path matches your words."
        return "Matched the local library."

    @staticmethod
    def _explanation(
        needle: str,
        results: list[dict],
        duration_mode: Optional[str],
        duration_seconds: Optional[float],
        shareable: bool,
        private: bool,
        public_domain: bool,
        open_licence: bool,
    ) -> str:
        filters = []
        if duration_mode and duration_seconds:
            label = f"{duration_seconds / 60:.0f} minutes"
            filters.append(("shorter than " if duration_mode == "under" else "longer than ") + label)
        if shareable:
            filters.append("shareable only")
        if private:
            filters.append("private only")
        if public_domain:
            filters.append("public-domain rights label")
        if open_licence:
            filters.append("open-licence rights label")
        basis = f"Interpreted “{needle}”" if needle else "No text filter"
        if filters:
            basis += " with " + ", ".join(filters)
        if not results:
            return basis + ". Nothing matched; try fewer words or clear licence filters."
        return basis + f". {len(results)} match(es), ranked locally by title and metadata."

    def _record(self, query: str, count: int) -> None:
        if not query:
            return
        with self._db.get_connection() as conn:
            conn.execute(
                "INSERT INTO search_history (query, source, result_count) VALUES (?, 'local', ?)",
                (query[:400], int(count)),
            )
            conn.commit()

    def history(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM search_history ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        return [dict(row) for row in rows]

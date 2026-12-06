"""Deterministic ranking for Smart Source Switching."""

from __future__ import annotations

from typing import Any, Iterable


def rank_sources(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank real, measured sources.

    Rules, in order:
    1. A source must have a matching shareable title (``matched`` truthy).
    2. Fewer measured milliseconds wins; unknown latency sorts last.
    3. A source with more matching titles wins ties.
    4. Device name is the stable final tie-breaker.

    The function never invents a latency for a device that did not answer.
    """

    def key(source: dict[str, Any]):
        latency = source.get("latency_ms")
        known = isinstance(latency, (int, float))
        return (
            0 if source.get("matched", True) else 1,
            0 if known else 1,
            float(latency) if known else 0.0,
            -int(source.get("match_count") or 0),
            str(source.get("device_name") or source.get("peer_device_id") or "").lower(),
        )

    return sorted(
        (dict(source) for source in sources),
        key=key,
    )


def fastest_source(sources: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    ranked = rank_sources(sources)
    return ranked[0] if ranked else None

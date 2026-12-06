"""Legitimate discovery providers used by Discover and local search.

Every provider links back to its official catalogue. PYRAVUE never rips
streams, bypasses DRM or subscriptions, or re-hosts protected content.
"""

from __future__ import annotations

PROVIDERS: list[dict] = [
    {
        "name": "Internet Archive",
        "icon": "library",
        "category": "Public Domain",
        "description": "Feature films, ephemeral films and audio collections in the public domain.",
        "tags": [("Public domain", "green"), ("Free to stream", "blue")],
        "url": "https://archive.org/details/movies",
        "rights": "Public domain / provider terms",
    },
    {
        "name": "Library of Congress",
        "icon": "shield",
        "category": "Documentaries",
        "description": "National film registry selections and historical moving-image collections.",
        "tags": [("Public domain", "green"), ("External provider", "gray")],
        "url": "https://www.loc.gov/film-and-videos/",
        "rights": "Public domain / official collection",
    },
    {
        "name": "Wikimedia Commons",
        "icon": "compass",
        "category": "Educational",
        "description": "Freely licensed video and animation contributed under open licences.",
        "tags": [("Open licence", "violet"), ("Free to stream", "blue")],
        "url": "https://commons.wikimedia.org/wiki/Category:Videos",
        "rights": "Open licence (often CC BY-SA)",
    },
    {
        "name": "Open Culture",
        "icon": "film",
        "category": "Movies",
        "description": "Curated index of free movies, documentaries and educational clips.",
        "tags": [("External provider", "gray"), ("Rights not verified", "amber")],
        "url": "https://www.openculture.com/freemoviesonline",
        "rights": "Index only — verify each title",
    },
    {
        "name": "NASA Image & Video Library",
        "icon": "sparkle",
        "category": "Documentaries",
        "description": "Official mission footage and educational material, mostly public domain.",
        "tags": [("Public domain", "green"), ("Official provider", "blue")],
        "url": "https://images.nasa.gov/",
        "rights": "Public domain (NASA media guidelines)",
    },
    {
        "name": "Khan Academy",
        "icon": "brain",
        "category": "Educational",
        "description": "Open educational videos; external streaming only, never ripped or re-hosted.",
        "tags": [("Open licence", "violet"), ("Region may be restricted", "amber")],
        "url": "https://www.khanacademy.org/",
        "rights": "Open educational licence / provider terms",
    },
]

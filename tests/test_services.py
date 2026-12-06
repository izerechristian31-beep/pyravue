"""Tests for the local-first service layer added for the premium release."""

from __future__ import annotations

import asyncio
import os

import pytest

from pyravue.core.assistant import LocalAssistant
from pyravue.core.audit import AuditLog
from pyravue.core.config import ConfigService
from pyravue.core.database import Database
from pyravue.core.integrity import StorageIntegrityScanner
from pyravue.core.library import VideoLibrary
from pyravue.core.offline import OfflineModeService
from pyravue.core.permissions import BROWSE, DOWNLOAD, DevicePermissionStore
from pyravue.core.providers import PROVIDERS
from pyravue.core.search import NaturalLanguageSearch
from pyravue.core.source_selection import rank_sources
from pyravue.core.subtitles import SubtitleManager, parse_subtitles
from pyravue.core.transfers import TransferStore
from pyravue.core.trust import TrustStore


@pytest.fixture()
def services(tmp_path):
    database = Database(str(tmp_path / "pyravue-test.db"))
    config = ConfigService(database)
    library = VideoLibrary(database)
    return database, config, library


def _write_video(path, content=b"pyravue-test-video"):
    path.write_bytes(content)
    return str(path)


def test_permissions_default_and_override(services):
    database, _config, _library = services
    store = DevicePermissionStore(database)
    values = store.get("peer-a")
    assert values == {BROWSE: True, DOWNLOAD: True, "remote_play": False}

    store.set("peer-a", BROWSE, False)
    assert store.allowed("peer-a", BROWSE) is False
    assert store.allowed("peer-a", DOWNLOAD) is True

    with pytest.raises(ValueError):
        store.set("peer-a", "not-a-scope", True)

    store.clear("peer-a")
    assert store.allowed("peer-a", BROWSE) is True


def test_audit_log_records_and_counts(services):
    database, _config, _library = services
    audit = AuditLog(database)
    audit.record("transfer", "Completed", "a.mp4", "success")
    audit.record("pairing", "Approved", "peer-a", "info")
    assert audit.count() == 2
    assert audit.count(category="transfer") == 1
    recent = audit.list_recent(limit=5)
    assert recent[0]["action"] == "Approved"
    audit.clear()
    assert audit.count() == 0


def test_subtitle_parsing_and_import(services, tmp_path):
    _database, _config, library = services
    video_path = _write_video(tmp_path / "movie.mp4")
    video_id = library.add_video(video_path, title="Movie")

    srt = tmp_path / "movie.en.srt"
    srt.write_text(
        "1\n00:00:01,000 --> 00:00:03,500\nHello there\n\n"
        "2\n00:00:04,000 --> 00:00:06,000\nSecond line\n",
        encoding="utf-8",
    )
    cues = parse_subtitles(srt.read_text(encoding="utf-8"), "srt")
    assert len(cues) == 2
    assert cues[0].text == "Hello there"

    manager = SubtitleManager(_database)
    track_id = manager.import_file(video_id, str(srt))
    tracks = manager.list_for(video_id)
    assert len(tracks) == 1
    assert tracks[0]["language"] == "en"
    loaded = manager.load(track_id)
    assert len(loaded) == 2
    manager.remove(track_id)
    assert manager.list_for(video_id) == []


def test_webvtt_is_supported(services, tmp_path):
    _database, _config, library = services
    video_path = _write_video(tmp_path / "clip.mp4")
    video_id = library.add_video(video_path, title="Clip")
    vtt = tmp_path / "clip.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:00.000 --> 00:00:02.000 align:start\nA cue\n",
        encoding="utf-8",
    )
    manager = SubtitleManager(_database)
    track_id = manager.import_file(video_id, str(vtt))
    assert manager.load(track_id)[0].text == "A cue"


def test_source_ranking_requires_measurement():
    ranked = rank_sources(
        [
            {"device_name": "Silent", "matched": True, "latency_ms": None, "match_count": 3},
            {"device_name": "Fast", "matched": True, "latency_ms": 12.0, "match_count": 1},
            {"device_name": "Slow", "matched": True, "latency_ms": 80.0, "match_count": 2},
            {"device_name": "No match", "matched": False, "latency_ms": 5.0, "match_count": 0},
        ]
    )
    assert [item["device_name"] for item in ranked] == [
        "Fast",
        "Slow",
        "Silent",
        "No match",
    ]


def test_offline_queue_processes_and_fails(services):
    database, config, _library = services
    offline = OfflineModeService(database, config)
    assert offline.enabled() is False
    offline.set_enabled(True)
    assert offline.enabled() is True
    offline.set_enabled(False)

    good = offline.queue("download", {"name": "good"})
    offline.queue("download", {"name": "bad"})
    assert offline.counts().get("queued") == 2

    async def handler(kind: str, payload: dict):
        if payload.get("name") == "bad":
            raise RuntimeError("boom")

    result = asyncio.run(offline.process(handler))
    assert result == {"completed": 1, "failed": 1}
    assert offline.list_queue("done")[0]["id"] == good
    assert offline.list_queue("failed")[0]["error_message"] == "boom"


def test_integrity_scan_detects_ok_change_and_missing(services, tmp_path):
    database, _config, library = services
    good_path = tmp_path / "good.mp4"
    missing_path = tmp_path / "missing.mp4"
    _write_video(good_path)
    _write_video(missing_path, b"temporary")
    library.add_video(str(good_path), title="Good")
    library.add_video(str(missing_path), title="Missing")
    os.remove(missing_path)

    scanner = StorageIntegrityScanner(database, library, AuditLog(database))
    first = scanner.scan()
    assert first["videos_checked"] == 2
    assert first["ok_count"] == 1
    assert first["missing_count"] == 1
    assert first["mismatch_count"] == 0

    good_path.write_bytes(b"changed contents")
    second = scanner.scan()
    assert second["mismatch_count"] == 1
    assert scanner.latest()["scan_id"] == second["scan_id"]


def test_natural_language_search_filters_local_and_providers(services, tmp_path):
    _database, _config, library = services
    short_path = _write_video(tmp_path / "short.mp4")
    long_path = _write_video(tmp_path / "long.mp4")
    library.add_video(
        short_path,
        title="Public Domain Space Short",
        rights_label="Public domain",
        duration_sec=300,
        shareable=True,
    )
    library.add_video(
        long_path,
        title="Public Domain Space Epic",
        rights_label="Public domain",
        duration_sec=7200,
        shareable=False,
    )

    search = NaturalLanguageSearch(_database, library)
    result = search.search("public domain films under 60 minutes that are shareable")
    titles = [item["title"] for item in result["results"]]
    assert "Public Domain Space Short" in titles
    assert "Public Domain Space Epic" not in titles
    assert result["filters"]["duration"] == "under"

    provider_result = search.search("nasa official footage")
    assert any(item["kind"] == "provider" for item in provider_result["results"])


def test_assistant_answers_from_local_database(services, tmp_path):
    database, config, library = services
    video_path = _write_video(tmp_path / "doc.mp4", b"x" * 2048)
    library.add_video(video_path, title="Doc", shareable=True)

    assistant = LocalAssistant(
        database,
        library,
        TrustStore(database),
        TransferStore(database),
        config,
        status_provider=lambda: {"started": True},
    )
    reply = assistant.answer("how big is my library?")
    assert reply["intent"] == "library"
    assert "1 catalogued" in reply["answer"]
    assert "4.0 KiB" in reply["answer"] or "2.0 KiB" in reply["answer"]
    assert assistant.history(limit=5)

    fallback = assistant.answer("what is the weather in paris?")
    assert fallback["intent"] == "fallback"

    assistant.clear_history()
    assert assistant.history(limit=5) == []


def test_provider_catalogue_links_are_official():
    assert PROVIDERS
    for provider in PROVIDERS:
        assert provider["url"].startswith("https://")
        assert provider["rights"]

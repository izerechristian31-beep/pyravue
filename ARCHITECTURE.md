# PYRAVUE Architecture

## 1. Design Principles

- **Linux-first, LAN-first, offline-first:** Core features (auth, library, playback, LAN discovery/transfers, cached discovery) operate without internet access or paid cloud services.
- **Modular separation of concerns:** Keep UI (`ui/`), persistence (`core/database.py`), security/auth (`core/auth.py`), networking (`network/`), discovery (`discovery/`), playback (`playback/`), and future Prototype 002/003 engines cleanly decoupled.
- **No duplicate engines:** Upgrade existing modules (e.g., extend `network/` + `transfer_manager/` rather than building a second HTTP/transfer stack).
- **Async UI responsiveness:** PySide6 runs on a `qasync.QEventLoop` (or dedicated async worker integration) so network I/O and library scans never freeze the Qt main thread.
- **Strict security & legal boundaries:**
  - Local passwords hashed with salted `PBKDF2-HMAC-SHA256` (100,000+ iterations).
  - Peer HTTP server restricted to trusted/paired devices (`device_id` + per-peer shared bearer token from one-time PIN + explicit approval).
  - Path confinement + SHA-256 verification + `.part` + `fsync` + `os.replace()` for all downloads.
  - Zero scraping of protected sites, DRM bypass, stream ripping, or unauthorized redistribution.

---

## 2. Repository Structure (Current + Planned)

### Existing (Stage 1)
```text
pyravue/
├── pyproject.toml
├── requirements.txt
├── README.md
├── ROADMAP.md
├── ARCHITECTURE.md
├── DEVELOPMENT_STATUS.md
├── src/pyravue/
│   ├── __init__.py
│   ├── main.py                  # App entry point (PySide6 + qasync)
│   ├── core/
│   │   ├── __init__.py
│   │   ├── auth.py              # Local PBKDF2-HMAC-SHA256 sign-up/sign-in
│   │   ├── config.py            # Device identity, ports, folder settings
│   │   └── database.py          # SQLite schema & connection manager
│   └── ui/
│       ├── __init__.py
│       ├── auth_dialog.py       # Sign-up / Sign-in Qt dialog
│       └── main_window.py       # Sidebar navigation & 7 main views
└── tests/
    ├── __init__.py
    ├── test_auth.py
    ├── test_config.py
    ├── test_database.py
    └── test_gui.py
```

### Planned Additions — Prototype 001 (Stages 2–6)
```text
src/pyravue/
├── core/
│   ├── library.py               # Local folder scanner, ffprobe fallback, SHA-256
│   └── playback.py              # mpv launcher + xdg-open system fallback
├── network/
│   ├── discovery.py             # Zeroconf (_pyravue._tcp.local) + manual IP:port
│   ├── pairing.py               # One-time PIN + explicit approval + device tokens
│   ├── server.py                # Authenticated aiohttp server (catalogue + Range 206)
│   └── client.py                # Async peer client + .part/fsync/os.replace + SHA-256
├── discovery/
│   ├── models.py                # Rights labels & media metadata models
│   ├── adapters.py              # Internet Archive, LoC Screening Room, official links
│   └── service.py               # Search, filter, offline SQLite cache manager
└── ui/pages/                    # Modularized Qt pages wired to MainWindow
```

### Planned Additions — Prototype 002 & 003 (8 Roadmap Features)
Each module integrates with existing SQLite, `network/`, and `playback/` layers:
- `src/pyravue/playback_sync/` *(Feature C — Continue Watching)*: `playback_progress` table, timestamped sync payloads over `network/server.py` & `network/client.py`, offline sync queue.
- `src/pyravue/subtitle_manager/` *(Feature F — Subtitle Manager)*: `.srt`/`.vtt` discovery, language/delay preferences in SQLite, `mpv` `--sub-file`/`--sub-delay` integration.
- `src/pyravue/network_monitor/` *(Feature H — Network Health Monitor)*: passive latency probes to paired peers, byte/throughput counters, disconnect/error ring buffer, diagnostics UI tab.
- `src/pyravue/device_network_map/` *(Feature A — Device Network Map)*: Qt `QGraphicsView` / node-link topology view reading `trusted_devices`, `network_monitor`, and `transfers` state.
- `src/pyravue/transfer_manager/` *(Feature D — Intelligent Transfer Manager)*: evolves Stage 2 transfer logic into a priority queue, deduplicator, bandwidth-aware scheduler, and multi-source selector.
- `src/pyravue/remote_playback/` *(Feature G — Watch on Another Device)*: authenticated `/api/playback/*` endpoints on `network/server.py` controlling `core/playback.py` (via `mpv` JSON IPC socket) with live status feedback.
- `src/pyravue/brain/` *(Feature B — PYRAVUE Brain)*: rule-based Python analyzer (duplicate SHA-256/metadata detection, viewing preference scoring, peer/source health ranking, human-readable error explanations).
- `src/pyravue/distributed_storage/` *(Feature E — Distributed Video Storage)*: peer catalogue aggregator (`peer_videos` table), whole-file multi-source failover, rights/ownership verification before replication.

---

## 3. SQLite Schema Overview

Existing Stage 1 tables in `src/pyravue/core/database.py`:
- `users` — local accounts (`username`, `password_hash`, `salt`, `created_at`)
- `settings` — key-value configuration (`device_id`, `device_name`, `shared_folders`, `download_dir`, `server_port`)
- `local_videos` — local catalog (`title`, `path`, `size_bytes`, `sha256`, `duration_sec`, `rights_label`, `shareable`, `source_url`, `added_at`)
- `trusted_devices` — paired peers (`device_id`, `device_name`, `host`, `port`, `auth_token`, `approved`, `last_seen`)
- `transfers` — resumable transfer state (`peer_device_id`, `video_id`, `filename`, `expected_sha256`, `total_bytes`, `downloaded_bytes`, `status`, `local_path`, `part_path`, `error_message`, `updated_at`)
- `discovery_cache` — cached legal media metadata (`source`, `external_id`, `title`, `category`, `genre`, `description`, `thumbnail_url`, `official_url`, `rights_label`, `region_note`, `shareable_p2p`, `metadata_json`, `cached_at`)

Planned Prototype 002/003 tables:
- `playback_progress` *(Feature C)* — position, duration, completed flag, updated_at, last_device_id
- `subtitle_prefs` *(Feature F)* — video_id, subtitle_path, language, delay_ms
- `network_events` *(Feature H)* — peer_device_id, event_type, latency_ms, detail, recorded_at
- `peer_videos` *(Feature E)* — remote/replicated video availability index across trusted devices

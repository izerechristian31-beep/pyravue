# PYRAVUE Roadmap

**Project:** PYRAVUE — Intelligent Offline Video Ecosystem  
**Target Platform:** Linux desktop (Python 3.11+, PySide6, SQLite, asyncio + qasync), Hybrid P2P LAN-first  
**Cost Constraint:** Zero paid APIs, zero cloud dependencies, local-first algorithms and open-source packages.

---

## Prototype 001 — Foundation, LAN P2P, Legal Discovery & Verification

> **Rule:** Finish and stabilize Prototype 001 before implementing Prototype 002 or 003 features. Do not claim two-computer LAN features are verified until tested on two physical Linux computers.

| Stage | Scope | Status | Notes |
|---|---|---|---|
| **Stage 1** | Foundation: repo layout, `.venv`, SQLite schema, PBKDF2-HMAC-SHA256 local auth, config service, PySide6 + qasync shell (7 screens), unit & GUI smoke tests | **In Progress** | Source & test files exist; `test_auth`, `test_database`, `test_config` pass (`3 passed`); `PySide6-Essentials` installing; `main.py` qasync startup loop needs targeted fix before live launch. |
| **Stage 2** | LAN P2P Network Engine: Zeroconf/mDNS (`_pyravue._tcp.local`), manual `IP:port` fallback, one-time PIN pairing, explicit approval, persistent trusted identities, secure `aiohttp` HTTP server, shareable video listing, HTTP Range (`206`), `.part` + `fsync` + `os.replace()`, SHA-256 verification, path-traversal & unauthorized peer protection | **Pending** | Depends on Stage 1 completion & passing GUI/unit baseline. |
| **Stage 3** | Discover Movies & Videos: Internet Archive, Library of Congress National Screening Room, official YouTube links, Plex/Tubi/Pluto TV/FilmRise (external/region-labeled), Cinejoy (unverified/optional external link only, zero scraping/ripping), offline SQLite metadata cache, rights labels & P2P sharing guardrails | **Pending** | Depends on Stage 1 DB (`discovery_cache`) and UI shell. |
| **Stage 4** | Full Desktop Integration & Polish: wire Home, My Library (folder scan + `ffprobe`/fallback + SHA-256), Discover, Nearby Devices, Remote Libraries, Transfers (start/pause/resume/cancel/retry), Settings persistence, `mpv`/system playback launcher, polished QSS styling | **Pending** | Integrates Stages 1–3 with zero dead buttons. |
| **Stage 5** | Testing Session & Report (`TESTING_REPORT.md`): 12 test areas separated strictly into Unit Tests, One-Computer Loopback Tests, and Pending Two-Computer Physical LAN Tests | **Pending** | Two-computer LAN tests require two physical Linux hosts on the same LAN. |
| **Stage 6** | Prototype 001 Review, Cleanup & Docs: security/privacy audit, `install.sh`, `INSTALL_LINUX.md`, `TROUBLESHOOTING.md`, updated `README.md`, final test verification | **Pending** | Prototype 001 demonstration milestone (not production-ready). |

---

## Prototype 002 — Multi-Device Experience, Subtitles & Transfer Intelligence

Implemented strictly in this order after Prototype 001 is stable and verified:

1. **Feature C — Continue Watching (`playback_sync`)**
   - Persist playback position, duration, completion status, and last playback device in SQLite (`playback_progress`).
   - Sync lightweight playback metadata across paired trusted devices over the existing P2P HTTP API (never sync copyrighted video files just to sync progress).
   - Deterministic conflict resolution (updated timestamp + device tie-breaker) and offline queue/reconciliation on reconnect.
   - *Complexity:* Low–Medium. *Depends on:* Prototype 001 (`local_videos`, `trusted_devices`, `playback`).

2. **Feature F — Subtitle Manager (`subtitle_manager`)**
   - Support `.srt` and `.vtt` (WebVTT) local subtitle files, auto-detect matching filenames beside video files, allow loading external subtitle files, track language & delay offset preferences in SQLite, and pass flags/tracks cleanly to `mpv` (or warn when using basic `xdg-open` fallback).
   - Zero unauthorized subtitle downloading/scraping.
   - *Complexity:* Low–Medium. *Depends on:* Prototype 001 (`playback`, `local_videos`).

3. **Feature H — Network Health Monitor (`network_monitor`)**
   - Diagnostics dashboard displaying connected peer count, real measured RTT latency, observed transfer throughput, active transfers, failed connections, recent disconnections, and network error log.
   - Explicitly distinguish measured values from estimates; never expose private network info to untrusted peers.
   - *Complexity:* Medium. *Depends on:* Prototype 001 (`network`, `transfers`).

4. **Feature A — Device Network Map (`device_network_map`)**
   - Visual Qt graphics/node-link dashboard of discovered/explicitly paired trusted devices, names/IDs, online/offline availability, local IP:port, connection type (mDNS vs manual IP), shared library counts, active transfers, and last-seen timestamps.
   - Click any trusted device to open its Remote Library & status inspector. Never scan unrelated networks.
   - *Complexity:* Medium. *Depends on:* Prototype 001 (`trusted_devices`, `discovery`) + Feature H (`network_monitor` telemetry).

5. **Feature D — Intelligent Transfer Manager (`transfer_manager`)**
   - Upgrade Stage 2's single-transfer engine in-place (no duplicate transfer system) with priority queue, multiple concurrent/queued transfers, per-file deduplication, pause/resume/retry, bandwidth monitoring, and multi-peer source selection across trusted devices.
   - *Complexity:* Medium–High. *Depends on:* Prototype 001 (`network`, `transfers`) + Feature H (`network_monitor`).

6. **Feature G — Watch on Another Device (`remote_playback`)**
   - Authenticated LAN remote-control protocol between paired devices: list available playback targets, send play/pause/seek/volume commands for authorized local or shared videos, report live playback status, and handle disconnects gracefully.
   - *Complexity:* Medium–High. *Depends on:* Prototype 001 (`network` auth, `playback`) + Feature C (`playback_sync`).

---

## Prototype 003 — Local Intelligence & Distributed Storage

Implemented after Prototype 002 features are tested:

7. **Feature B — PYRAVUE Brain (`brain`)**
   - Modular, rule-based local Python intelligence engine separated from UI:
     - Local library analysis, metadata organization, and exact/near-duplicate detection (SHA-256 + filename/duration heuristics).
     - Local viewing-preference recommendations (never inventing capabilities not built).
     - Network-aware source ranking & transfer anomaly diagnosis with plain-language explanations and actionable suggestions.
   - Zero paid AI or mandatory internet access; pluggable interface for optional local open-weight models later.
   - *Complexity:* High. *Depends on:* Features A, C, D, H + Prototype 001 library/discovery data.

8. **Feature E — Distributed Video Storage (`distributed_storage`)**
   - Distributed index mapping which trusted devices hold each permitted video (public domain, open licence, user-owned, or explicitly shared).
   - Whole-file replication, unavailable-device detection, multi-source failover on disconnect, clear ownership/rights metadata, and folder-level sharing controls.
   - Architecture leaves room for future chunked/sharded storage without implementing erasure coding prematurely.
   - *Complexity:* High. *Depends on:* Features A, D, B + Prototype 001 (`local_videos`, `trusted_devices`).

---

## Feature Dependency Summary

```text
Prototype 001 (Stages 1–6)
  ├──> Feature C: Continue Watching (playback_sync)
  ├──> Feature F: Subtitle Manager (subtitle_manager)
  └──> Feature H: Network Health Monitor (network_monitor)
         ├──> Feature A: Device Network Map (device_network_map)
         ├──> Feature D: Intelligent Transfer Manager (transfer_manager)
         └──> Feature G: Watch on Another Device (remote_playback) [also uses Feature C]
                └──> Feature B: PYRAVUE Brain (brain) [uses A, C, D, H]
                       └──> Feature E: Distributed Video Storage (distributed_storage) [uses A, D, B]
```

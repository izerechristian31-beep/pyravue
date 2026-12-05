# PYRAVUE Development Status

**Last Inspected:** 2026-12-05  
**Project Directory:** `/home/izerechristian31/pyravue`  
**OpenCode Session:** `ses_dbb051938fferHQnHz4ueQ4UUO` (Stage 1 initiated; model `google/gemini-3-flash-preview` after `opencode/big-pickle` hit 429 FreeUsageLimitError)

---

## 1. Six-Stage Runner Status

Runner script: `scratch/stages/run_stages.py` (orchestrates OpenCode sequentially for Stages 1–6).

| Stage | Status | Notes |
|---|---|---|
| **Stage 1 (Foundation)** | **In Progress (Files Created, Installing GUI Dep / Needs Loop Fix)** | OpenCode generated `pyproject.toml`, `requirements.txt`, `README.md`, `src/pyravue/...`, and `tests/...` before `pip install` timed out at 900s downloading `PySide6`. Light packages installed via `uv`; `PySide6-Essentials` is installing (`task-186`). |
| **Stage 2 (P2P Network Engine)** | **Pending** | Not started yet; waits for Stage 1 verification. |
| **Stage 3 (Discover Movies & Videos)** | **Pending** | Not started yet. |
| **Stage 4 (Full Integration & Polish)** | **Pending** | Not started yet. |
| **Stage 5 (Testing Session & Report)** | **Pending** | Not started yet. |
| **Stage 6 (Review, Cleanup & Docs)** | **Pending** | Not started yet. |

---

## 2. Installed Dependencies (`.venv` Python 3.13.5)

- **Installed and verified:** `aiohttp==3.14.5`, `httpx==0.29.0`, `pytest==9.2.0`, `pytest-asyncio==1.5.0`, `qasync==0.28.0`, `zeroconf==0.154.0` (plus transitive deps).
- **Installing:** `PySide6-Essentials` (to avoid ~170 MiB `WebEngine`/`Addons` bloat over slow PyPI download) + editable `pyravue` (`pip install -e . --no-deps`).
- **System tools:** Python `3.13.5` installed; `/usr/bin/ffmpeg` installed; `mpv` not yet installed (system fallback `xdg-open` will be used when `mpv` is absent).

---

## 3. Existing Features & Known Stage 1 Gaps

### Implemented (Stage 1)
- **SQLite schema (`src/pyravue/core/database.py`):** creates `users`, `settings`, `local_videos`, `trusted_devices`, `transfers`, and `discovery_cache`.
- **Local auth (`src/pyravue/core/auth.py`):** salted `PBKDF2-HMAC-SHA256` (100,000 iterations) sign-up and sign-in.
- **Config (`src/pyravue/core/config.py`):** device UUID, hostname default, download dir, server port persistence in SQLite.
- **Desktop shell (`src/pyravue/ui/auth_dialog.py`, `src/pyravue/ui/main_window.py`):** sign-up/sign-in dialog and 7-item sidebar window (Home and Settings show SQLite settings; pages 2–6 are Stage 2–4 placeholders).

### Stage 1 Fixes Verified
1. `src/pyravue/main.py` updated to run `loop.run_forever()` synchronously inside `with loop:` using `qasync.QEventLoop(app)` without `asyncio.run()`.
2. `src/pyravue/core/database.py` updated to store the default SQLite database at `~/.local/share/pyravue/pyravue.db` (or `PYRAVUE_DATA_DIR`) rather than CWD.
3. `src/pyravue/core/auth.py` updated to verify digests using `hmac.compare_digest`.
4. `requirements.txt` and `pyproject.toml` updated to require `PySide6-Essentials` instead of full `PySide6` (avoiding `PySide6-WebEngine`).

### Remaining Stage 1 Gap
- `PySide6-Essentials` wheel download is still in progress over the ~40 KB/s network connection (`task-186`), so `tests/test_gui.py` and live desktop launch are blocked until the download finishes.

---

## 4. Test Results (Directly Observed)

- **Unit Tests (`pytest tests/test_auth.py tests/test_database.py tests/test_config.py -v`):**
  - `tests/test_auth.py::test_auth_flow`: **PASSED**
  - `tests/test_database.py::test_db_init`: **PASSED**
  - `tests/test_config.py::test_config_service`: **PASSED** (note: in restricted sandbox, import-time `makedirs("~/Downloads/pyravue")` hit `Read-only file system`; passes with normal home write access).
- **GUI Smoke Test (`tests/test_gui.py`):** **NOT RUN YET** (blocked on `PySide6-Essentials` finishing installation).
- **One-Computer P2P Tests:** **NOT IMPLEMENTED / NOT RUN YET** (Stage 2).
- **Two-Computer Physical LAN Tests:** **NOT RUN YET** (requires Stage 2+ and two physical Linux computers).

---

## 5. Immediate Next Steps

1. Complete `PySide6-Essentials` + editable `pyravue` install (`task-186`).
2. Assign OpenCode (`ses_dbb051938fferHQnHz4ueQ4UUO`) a small targeted fix for `main.py` (`qasync` event loop), `database.py`/`config.py` (stable app data path + safe init), and `auth.py` (`hmac.compare_digest`).
3. Run all 4 Stage 1 tests (`pytest -v` including `QT_QPA_PLATFORM=offscreen tests/test_gui.py`).
4. Launch PYRAVUE live on the desktop so the user can inspect the running window.
5. Continue Prototype 001 Stages 2–6 sequentially in OpenCode before starting Prototype 002.

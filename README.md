# PYRAVUE

Intelligent offline video ecosystem. PYRAVUE is a LAN-first, zero-cloud Python
desktop application for two trusted Linux computers.

## Stack

- Python 3.11+ (developed on 3.13)
- PySide6-Essentials + qasync
- SQLite (`sqlite3`)
- aiohttp for the peer HTTP API
- Zeroconf/mDNS for LAN discovery

## Stage 1 — Foundation

- SQLite schema: users, settings, local videos, trusted devices, transfers,
  discovery cache.
- Salted PBKDF2-HMAC-SHA256 password hashing and constant-time verification.
- Device configuration persisted in SQLite.
- PySide6 + qasync main window with sidebar navigation and login/sign-up.

## Stage 2 — P2P Network Engine

- mDNS advertisement/browsing on `_pyravue._tcp.local.` plus manual IP/port
  fallback.
- Six-digit, five-minute, single-use pairing PINs.
- Pending pairing requests that require explicit local approval. Devices are
  never auto-trusted.
- Persistent trusted-device identities (device ID + per-peer bearer token) in
  SQLite.
- Local aiohttp server authenticated with device ID + bearer token.
- `GET /api/videos` returns only catalogued videos marked shareable.
- `GET /api/videos/{id}/download` supports `Accept-Ranges: bytes`,
  `206 Partial Content`, and resume via `Range: bytes=N-`.
- Resumable `.part` downloads with `fsync`, SHA-256 verification, atomic
  `os.replace()`, and quarantine on integrity failure.
- Strict path confinement and numeric catalogued IDs; peers never provide
  filesystem paths.
- Unauthorized peers receive 401 (unknown/bad token) or 403 (pending approval).

No paid APIs, cloud services, Wi-Fi passwords, or public-internet exposure are
used. By default the server binds the detected LAN interface (`bind_host` =
`auto`), not every interface.

## Install and run

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install -e .

# GUI (starts the peer server and mDNS discovery after login)
PYTHONPATH=src .venv/bin/python -m pyravue.main
```

For two computers: start PYRAVUE on both, put them on the same LAN, then either
wait for mDNS discovery under **Nearby Devices** or enter the other computer's
LAN IP and port manually. Generate a PIN on one computer, enter it on the
other, then approve the pending request locally on the first computer.

## Tests

```bash
# Fast/unit + one-computer loopback tests (GUI test needs PySide6)
PYTHONPATH=src .venv/bin/python -m pytest --ignore=tests/test_gui.py -v

# Full suite, including the headless GUI smoke test, when PySide6 is installed
QT_QPA_PLATFORM=offscreen PYTHONPATH=src .venv/bin/python -m pytest -v

# Opt-in real mDNS smoke test (requires working multicast)
PYRAVUE_RUN_MDNS_TESTS=1 PYTHONPATH=src .venv/bin/python -m pytest tests/test_p2p_network.py -v

# Opt-in test against a real second physical computer
PYRAVUE_LAN_HOST=192.168.1.42 PYRAVUE_LAN_PORT=8080 \
  PYTHONPATH=src .venv/bin/python -m pytest tests/test_p2p_network.py -v
```

`tests/test_p2p_network.py` is organised into three clearly labelled sections:
unit tests, one-computer loopback integration tests, and opt-in
two-physical-computer LAN tests. The physical-computer test is skipped unless
`PYRAVUE_LAN_HOST` is set and was **not** run as part of the automated suite.

## Security notes

- Bearer tokens are exchanged only after PIN validation and explicit approval.
- Traffic is LAN-local plain HTTP; do not port-forward the peer server or expose
  it to the public internet.
- Downloads are accepted only from catalogued, shareable video IDs. Temporary
  files are confined to the configured download directory with resolved-path
  checks.
- A SHA-256 mismatch never replaces the final file; the partial file is
  quarantined instead.

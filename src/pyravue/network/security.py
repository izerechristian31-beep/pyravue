"""Security helpers: hashing, tokens, path confinement, and Range parsing."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import socket
import unicodedata
from typing import Iterable, Optional

from .errors import PathTraversalError, RangeError


# ---------------------------------------------------------------------------
# Tokens, PINs, and hashes
# ---------------------------------------------------------------------------

def new_auth_token() -> str:
    """Create a high-entropy bearer token shared only by two paired peers."""

    return secrets.token_urlsafe(32)


def new_request_secret() -> str:
    """Secret used by the initiating peer to collect its pairing result."""

    return secrets.token_urlsafe(24)


def generate_pin() -> str:
    """Return a zero-padded six digit one-time PIN."""

    return f"{secrets.randbelow(1_000_000):06d}"


def hash_pin(pin: str, salt: bytes) -> str:
    return hashlib.sha256(salt + pin.encode("utf-8")).hexdigest()


def verify_pin_digest(pin: str, salt: bytes, digest: str) -> bool:
    return hmac.compare_digest(hash_pin(pin, salt), digest)


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(str(left), str(right))


def sha256_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Path safety
# ---------------------------------------------------------------------------

_UNSAFE_NAME = re.compile(r"[\x00-\x1f\x7f]")


def safe_filename(name: Optional[str], fallback: str = "video.bin") -> str:
    """Reduce a peer-supplied name to a harmless basename.

    Both POSIX and Windows separators are treated as separators, control
    characters are removed, and empty or dot-only results fall back to a
    locally generated name. This is defence in depth; peers are never allowed
    to choose a destination path directly.
    """

    if not name:
        return fallback
    candidate = unicodedata.normalize("NFKC", str(name))
    candidate = candidate.replace("\\", "/")
    candidate = candidate.split("/")[-1]
    candidate = _UNSAFE_NAME.sub("", candidate).strip().strip(".")
    if not candidate or candidate in {".", ".."}:
        return fallback
    # Keep filesystem component lengths reasonable.
    if len(candidate) > 200:
        stem, extension = os.path.splitext(candidate)
        candidate = stem[: 200 - len(extension)] + extension
    return candidate


def safe_join(base_dir: str, *parts: str) -> str:
    """Join untrusted components and guarantee the result stays under base."""

    base = os.path.realpath(os.path.abspath(os.path.expanduser(base_dir)))
    candidate = os.path.realpath(os.path.join(base, *parts))
    try:
        common = os.path.commonpath([base, candidate])
    except ValueError as exc:  # different drives on Windows
        raise PathTraversalError("Path escaped the target directory") from exc
    if common != base:
        raise PathTraversalError("Path escaped the target directory")
    return candidate


def is_within(base_dir: str, candidate: str) -> bool:
    try:
        return safe_join(base_dir, os.path.relpath(candidate, base_dir)) == os.path.realpath(candidate)
    except (PathTraversalError, ValueError):
        return False


# ---------------------------------------------------------------------------
# HTTP Range parsing
# ---------------------------------------------------------------------------

def parse_range_header(header: Optional[str], file_size: int) -> Optional[tuple[int, int]]:
    """Parse a single-range ``Range`` header into inclusive byte offsets.

    Returns ``None`` when no Range header is present. Raises ``RangeError``
    for malformed or unsatisfiable ranges. Multi-range requests are rejected
    because the P2P downloader only needs contiguous resume ranges.
    """

    if not header:
        return None
    header = header.strip()
    if not header.lower().startswith("bytes="):
        raise RangeError("Only byte ranges are supported")
    spec = header[6:].strip()
    if not spec:
        raise RangeError("Empty range")
    if "," in spec:
        raise RangeError("Multiple ranges are not supported")

    if "-" not in spec:
        raise RangeError("Malformed range")
    start_text, end_text = spec.split("-", 1)
    start_text = start_text.strip()
    end_text = end_text.strip()

    if file_size < 0:
        raise RangeError("Invalid file size")

    if start_text == "":
        # Suffix range: bytes=-N -> last N bytes.
        if not end_text:
            raise RangeError("Malformed suffix range")
        try:
            suffix = int(end_text)
        except ValueError as exc:
            raise RangeError("Malformed suffix range") from exc
        if suffix <= 0:
            raise RangeError("Invalid suffix range")
        if file_size == 0:
            raise RangeError("Range not satisfiable")
        start = max(0, file_size - suffix)
        end = file_size - 1
        return start, end

    try:
        start = int(start_text)
        end = int(end_text) if end_text else file_size - 1
    except ValueError as exc:
        raise RangeError("Malformed range") from exc

    if start < 0 or start >= file_size or end < start:
        raise RangeError("Range not satisfiable")
    end = min(end, file_size - 1)
    return start, end


# ---------------------------------------------------------------------------
# LAN address helpers
# ---------------------------------------------------------------------------

def detect_lan_ip() -> str:
    """Best-effort local LAN IPv4 address without sending any traffic.

    Tries the hostname, a route-selection UDP socket, and finally Linux
    interface enumeration. Falls back to loopback, which keeps the peer server
    local rather than accidentally exposing it.
    """

    candidates: list[str] = []
    try:
        hostname_ip = socket.gethostbyname(socket.gethostname())
        if hostname_ip:
            candidates.append(hostname_ip)
    except OSError:
        pass

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # UDP connect performs route selection only; it sends no traffic.
        sock.connect(("10.255.255.255", 1))
        candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    finally:
        sock.close()

    # Linux interface enumeration is useful on isolated LANs with no default
    # route, where the route-selection trick above fails.
    try:
        import fcntl
        import struct

        for _, interface in socket.if_nameindex():
            if interface == "lo":
                continue
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                request = struct.pack("256s", interface[:15].encode("utf-8"))
                result = fcntl.ioctl(probe.fileno(), 0x8915, request)  # SIOCGIFADDR
                candidates.append(socket.inet_ntoa(result[20:24]))
            except OSError:
                pass
            finally:
                probe.close()
    except (ImportError, OSError):
        pass

    for address in candidates:
        if address and not address.startswith("127.") and not address.startswith("169.254."):
            return address
    return "127.0.0.1"


def host_for_url(host: str) -> str:
    return f"[{host}]" if ":" in host and not host.startswith("[") else host


def sanitize_ws_name(value: str, fallback: str = "pyravue") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _-]+", "-", value or "").strip(" -")
    return cleaned[:48] or fallback


def as_list(values: Iterable[str]) -> list[str]:
    return [str(value) for value in values]

"""Data objects shared by discovery, pairing, server, and client code."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class PeerEndpoint:
    device_id: str
    device_name: str
    host: str
    port: int
    source: str = "mdns"
    last_seen: float = field(default_factory=time.time)

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"


@dataclass(frozen=True)
class PairingPin:
    pin: str
    expires_at: float
    created_at: float = field(default_factory=time.time)

    @property
    def expires_in(self) -> int:
        return max(0, int(self.expires_at - time.time()))


@dataclass(frozen=True)
class PairingRequest:
    request_id: str
    device_id: str
    device_name: str
    host: str
    port: int
    status: str
    created_at: float
    expires_at: float
    token: Optional[str] = None


@dataclass(frozen=True)
class DownloadResult:
    transfer_id: int
    path: str
    sha256: str
    bytes_downloaded: int
    resumed: bool

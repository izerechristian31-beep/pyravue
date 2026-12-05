"""High-level facade combining discovery, pairing, server, and client."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional

from ..core.config import ConfigService
from ..core.database import Database
from ..core.library import VideoLibrary
from ..core.transfers import TransferStore
from ..core.trust import TrustStore
from .client import PeerClient
from .discovery import DiscoveryService
from .errors import AuthError, PairingError, PyravueNetworkError
from .models import DownloadResult, PairingPin, PairingRequest, PeerEndpoint
from .pairing import PairingManager
from .security import detect_lan_ip, new_request_secret
from .server import PeerServer


@dataclass
class PairingAttempt:
    peer: PeerEndpoint
    client: PeerClient
    request_id: str
    request_secret: str
    status: str = "pending"
    token: Optional[str] = None
    created_at: float = field(default_factory=time.time)


class NetworkManager:
    """Owns one device's P2P engine for the lifetime of the application."""

    def __init__(
        self,
        *,
        config: ConfigService,
        database: Database,
        library: Optional[VideoLibrary] = None,
        trust: Optional[TrustStore] = None,
        transfers: Optional[TransferStore] = None,
        bind_host: Optional[str] = None,
        port: Optional[int] = None,
        discovery_enabled: Optional[bool] = None,
    ):
        self.config = config
        self.database = database
        self.library = library or VideoLibrary(database)
        self.trust = trust or TrustStore(database)
        self.transfers = transfers or TransferStore(database)
        self.device_id = config.device_id()
        self.device_name = config.device_name()
        self.bind_host = bind_host if bind_host is not None else config.bind_host()
        self.port = int(port) if port is not None else config.server_port()
        self.discovery_enabled = (
            config.discovery_enabled() if discovery_enabled is None else bool(discovery_enabled)
        )
        self.server = PeerServer(
            device_id=self.device_id,
            device_name=self.device_name,
            library=self.library,
            trust=self.trust,
            pairing=PairingManager(self.trust),
            host=self.bind_host,
            port=self.port,
        )
        self.discovery: Optional[DiscoveryService] = None
        self.started = False
        self.last_error: Optional[str] = None
        self.last_notice: Optional[str] = None
        self._manual_peers: dict[str, PeerEndpoint] = {}
        self._clients: dict[str, PeerClient] = {}
        self._attempts: dict[str, PairingAttempt] = {}

    @classmethod
    def from_defaults(cls) -> "NetworkManager":
        from ..core.config import config_service
        from ..core.database import db

        return cls(config=config_service, database=db)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def start(self) -> int:
        if self.started:
            return self.port
        self.last_error = None
        self.last_notice = None
        bind_host = self.bind_host
        if bind_host in {"", "auto"}:
            # LAN-only default: bind the detected LAN interface rather than
            # all interfaces, so the peer API is not exposed on a public NIC.
            bind_host = detect_lan_ip()
            self.bind_host = bind_host
        try:
            actual_port = await self.server.start(bind_host, self.port)
        except OSError as exc:
            # A configured port may already be in use (for example during a
            # second app instance). Fall back to an ephemeral LAN port.
            self.last_notice = f"Port {self.port} unavailable ({exc}); using a random port"
            try:
                actual_port = await self.server.start(bind_host, 0)
            except OSError as fallback_exc:
                self.last_error = f"Could not start peer server: {fallback_exc}"
                raise PyravueNetworkError(self.last_error) from fallback_exc

        self.port = actual_port
        self.server.advertise_host = (
            detect_lan_ip()
            if bind_host in {"", "0.0.0.0", "::"} or bind_host is None
            else bind_host
        )
        self.config.set_setting("server_port", str(actual_port))
        self.started = True

        if self.discovery_enabled:
            discovery = DiscoveryService(self.device_id, self.device_name)
            try:
                # Zeroconf's synchronous registration can block; keep the Qt
                # event loop responsive and avoid event-loop policy conflicts.
                await asyncio.to_thread(
                    discovery.start, self.server.advertise_host, actual_port
                )
                self.discovery = discovery
            except Exception as exc:
                self.last_error = f"mDNS discovery unavailable: {exc}"
                try:
                    await asyncio.to_thread(discovery.stop)
                except Exception:
                    pass
        return actual_port

    async def stop(self) -> None:
        if self.discovery is not None:
            try:
                await asyncio.to_thread(self.discovery.stop)
            except Exception:
                pass
            self.discovery = None
        for client in list(self._clients.values()):
            try:
                await client.close()
            except Exception:
                pass
        self._clients.clear()
        for attempt in list(self._attempts.values()):
            try:
                await attempt.client.close()
            except Exception:
                pass
        self._attempts.clear()
        await self.server.stop()
        self.started = False

    # ------------------------------------------------------------------
    # Discovery and manual connection
    # ------------------------------------------------------------------
    def peers(self) -> list[PeerEndpoint]:
        combined: dict[str, PeerEndpoint] = {}
        if self.discovery is not None:
            for peer in self.discovery.list_peers():
                combined[peer.device_id] = peer
        for peer in self._manual_peers.values():
            combined[peer.device_id] = peer
        # Keep previously paired devices usable from Remote Libraries even if
        # mDNS is blocked or the peer has not re-advertised this session.
        for row in self.trust.list_approved():
            device_id = row["device_id"]
            if device_id not in combined and row.get("host") and row.get("port"):
                combined[device_id] = PeerEndpoint(
                    device_id=device_id,
                    device_name=row.get("device_name") or device_id,
                    host=str(row["host"]),
                    port=int(row["port"]),
                    source="trusted",
                )
        return sorted(combined.values(), key=lambda peer: peer.device_name.lower())

    async def connect_manual(self, host: str, port: int) -> PeerEndpoint:
        client = PeerClient(
            host,
            int(port),
            device_id=self.device_id,
            device_name=self.device_name,
        )
        try:
            info = await client.get_info()
        finally:
            await client.close()
        device_id = str(info.get("device_id") or "")
        if not device_id:
            raise PyravueNetworkError("Peer did not identify itself")
        if device_id == self.device_id:
            raise PyravueNetworkError("That address belongs to this device")
        peer = PeerEndpoint(
            device_id=device_id,
            device_name=str(info.get("device_name") or device_id),
            host=host,
            port=int(info.get("port") or port),
            source="manual",
        )
        self._manual_peers[device_id] = peer
        return peer

    # ------------------------------------------------------------------
    # Pairing
    # ------------------------------------------------------------------
    def create_pairing_pin(self) -> PairingPin:
        return self.server.pairing.create_pin()

    def pending_pairings(self) -> list[PairingRequest]:
        return self.server.pairing.list_pending()

    def approve_pairing(self, request_id: str) -> PairingRequest:
        return self.server.pairing.approve(request_id)

    def deny_pairing(self, request_id: str) -> PairingRequest:
        return self.server.pairing.deny(request_id)

    async def pair_with_peer(self, peer: PeerEndpoint, pin: str) -> PairingAttempt:
        if not self.started:
            raise PairingError("Network service is not running yet")
        advertise_host = self.server.advertise_host or self.bind_host
        client = PeerClient(
            peer.host,
            peer.port,
            device_id=self.device_id,
            device_name=self.device_name,
            peer_device_id=peer.device_id,
            advertise_host=advertise_host,
            advertise_port=self.port,
        )
        secret = new_request_secret()
        try:
            response = await client.pair_request(pin, secret)
        except Exception:
            await client.close()
            raise
        attempt = PairingAttempt(
            peer=peer,
            client=client,
            request_id=str(response["request_id"]),
            request_secret=secret,
            status=str(response.get("status") or "pending"),
        )
        self._attempts[attempt.request_id] = attempt
        return attempt

    async def poll_pairing(self, attempt: PairingAttempt) -> PairingAttempt:
        response = await attempt.client.pair_status(
            attempt.request_id, attempt.request_secret
        )
        attempt.status = str(response.get("status") or "pending")
        token = response.get("auth_token")
        if attempt.status == "approved" and token:
            attempt.token = str(token)
            self.trust.add_trusted(
                attempt.peer.device_id,
                attempt.peer.device_name,
                attempt.peer.host,
                attempt.peer.port,
                attempt.token,
                approved=True,
            )
            attempt.client.token = attempt.token
            self._attempts.pop(attempt.request_id, None)
        elif attempt.status in {"denied", "expired"}:
            self._attempts.pop(attempt.request_id, None)
        return attempt

    async def wait_for_approval(
        self,
        attempt: PairingAttempt,
        *,
        timeout: float = 300.0,
        interval: float = 1.0,
    ) -> PairingAttempt:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            await self.poll_pairing(attempt)
            if attempt.status == "approved":
                await attempt.client.close()
                return attempt
            if attempt.status in {"denied", "expired"}:
                await attempt.client.close()
                raise PairingError(f"Pairing {attempt.status}")
            await asyncio.sleep(interval)
        await attempt.client.close()
        raise PairingError("Timed out waiting for local approval")

    # ------------------------------------------------------------------
    # Authenticated peer operations
    # ------------------------------------------------------------------
    def _client_for(self, peer: PeerEndpoint) -> PeerClient:
        token = self.trust.get_token(peer.device_id)
        if not token:
            raise AuthError("Pair with this device before requesting its library")
        existing = self._clients.get(peer.device_id)
        if (
            existing is not None
            and existing.token == token
            and existing.host == peer.host
            and existing.port == peer.port
        ):
            return existing
        client = PeerClient(
            peer.host,
            peer.port,
            device_id=self.device_id,
            device_name=self.device_name,
            token=token,
            peer_device_id=peer.device_id,
        )
        self._clients[peer.device_id] = client
        return client

    async def remote_videos(self, peer: PeerEndpoint) -> list[dict]:
        client = self._client_for(peer)
        return await client.list_videos()

    async def download_video(
        self,
        peer: PeerEndpoint,
        video: dict,
        *,
        stop_event: Optional[asyncio.Event] = None,
        on_progress=None,
    ) -> DownloadResult:
        client = self._client_for(peer)
        return await client.download_video(
            video,
            self.config.download_dir(),
            transfers=self.transfers,
            stop_event=stop_event,
            on_progress=on_progress,
        )

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------
    def trusted_devices(self) -> list[dict]:
        return self.trust.list_trusted()

    def transfer_history(self, limit: int = 100) -> list[dict]:
        return self.transfers.list_recent(limit=limit)

    def status_text(self) -> str:
        if not self.started:
            return self.last_error or "Network service stopped"
        discovered = len(self.discovery.list_peers()) if self.discovery else 0
        return (
            f"Listening on {self.server.advertise_host or self.bind_host}:{self.port} · "
            f"{discovered} mDNS peer(s)"
        )

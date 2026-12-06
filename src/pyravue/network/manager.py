"""High-level facade combining discovery, pairing, server, and client."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional

from ..core.assistant import LocalAssistant
from ..core.audit import AuditLog
from ..core.config import ConfigService
from ..core.database import Database
from ..core.integrity import StorageIntegrityScanner
from ..core.library import VideoLibrary
from ..core.offline import OfflineModeService
from ..core.permissions import DevicePermissionStore
from ..core.search import NaturalLanguageSearch
from ..core.source_selection import rank_sources
from ..core.subtitles import SubtitleManager
from ..core.transfers import TransferStore
from ..core.trust import TrustStore
from .client import PeerClient
from .discovery import DiscoveryService
from .errors import (
    AuthError,
    DownloadInterrupted,
    IntegrityError,
    OfflineModeError,
    PairingError,
    PyravueNetworkError,
)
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
        permissions: Optional[DevicePermissionStore] = None,
        audit: Optional[AuditLog] = None,
        offline: Optional[OfflineModeService] = None,
        bind_host: Optional[str] = None,
        port: Optional[int] = None,
        discovery_enabled: Optional[bool] = None,
    ):
        self.config = config
        self.database = database
        self.library = library or VideoLibrary(database)
        self.trust = trust or TrustStore(database)
        self.transfers = transfers or TransferStore(database)
        self.permission_store = permissions or DevicePermissionStore(database)
        self.audit = audit or AuditLog(database)
        self.offline = offline or OfflineModeService(database, config)
        self.subtitles = SubtitleManager(database)
        self.search_service = NaturalLanguageSearch(database, self.library)
        self.integrity = StorageIntegrityScanner(database, self.library, self.audit)
        self.assistant = LocalAssistant(
            database,
            self.library,
            self.trust,
            self.transfers,
            config,
            status_provider=self._assistant_status,
        )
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
            permissions=self.permission_store,
            audit=self.audit,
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
        self._download_stops: dict[int, asyncio.Event] = {}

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
        pin = self.server.pairing.create_pin()
        self.audit.record(
            "pairing",
            "Pairing PIN created",
            "Single-use PIN valid for five minutes",
            "info",
        )
        return pin

    def pending_pairings(self) -> list[PairingRequest]:
        return self.server.pairing.list_pending()

    def approve_pairing(self, request_id: str) -> PairingRequest:
        request = self.server.pairing.approve(request_id)
        self.audit.record(
            "pairing",
            "Device approved",
            f"{request.device_name} ({request.device_id})",
            "success",
        )
        return request

    def deny_pairing(self, request_id: str) -> PairingRequest:
        request = self.server.pairing.deny(request_id)
        self.audit.record(
            "pairing",
            "Pairing denied",
            f"{request.device_name} ({request.device_id})",
            "warning",
        )
        return request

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
        if self.offline.enabled():
            raise OfflineModeError(
                "Offline-first mode is active. Turn it off in Settings → Offline & Recovery "
                "to browse remote libraries."
            )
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
        if self.offline.enabled():
            raise OfflineModeError(
                "Offline-first mode is active. The request was not started; "
                "you can queue it from Remote Libraries or disable offline mode."
            )
        client = self._client_for(peer)
        stop = stop_event or asyncio.Event()
        title = str(video.get("title") or video.get("filename") or "video")

        def on_created(transfer_id: int) -> None:
            self._download_stops[int(transfer_id)] = stop

        self.audit.record(
            "transfer",
            "Download started",
            f"{title} from {peer.device_name}",
            "info",
        )
        try:
            result = await client.download_video(
                video,
                self.config.download_dir(),
                transfers=self.transfers,
                stop_event=stop,
                on_progress=on_progress,
                on_transfer_created=on_created,
            )
        except DownloadInterrupted as exc:
            self.audit.record(
                "transfer",
                "Download paused",
                f"{title} at {exc.bytes_downloaded} bytes; resume is available",
                "warning",
            )
            raise
        except IntegrityError as exc:
            self.audit.record(
                "transfer",
                "Integrity check failed",
                f"{title}: {exc}",
                "error",
            )
            raise
        except Exception as exc:  # noqa: BLE001 - re-raised after audit
            self.audit.record(
                "transfer",
                "Download failed",
                f"{title}: {exc}",
                "error",
            )
            raise
        else:
            self.audit.record(
                "transfer",
                "Download verified",
                f"{title} · {result.bytes_downloaded} bytes",
                "success",
            )
            return result
        finally:
            for transfer_id, event in list(self._download_stops.items()):
                if event is stop:
                    self._download_stops.pop(transfer_id, None)

    def pause_transfer(self, transfer_id: int) -> bool:
        """Request a clean pause for an active transfer."""

        event = self._download_stops.get(int(transfer_id))
        if event is None:
            return False
        event.set()
        return True

    def transfer_peer(self, peer_device_id: str) -> Optional[PeerEndpoint]:
        row = self.trust.get(peer_device_id)
        if not row or not row.get("approved") or not row.get("host") or not row.get("port"):
            return None
        return PeerEndpoint(
            device_id=peer_device_id,
            device_name=str(row.get("device_name") or peer_device_id),
            host=str(row["host"]),
            port=int(row["port"]),
            source="trusted",
        )

    async def resume_transfer(self, transfer_id: int) -> DownloadResult:
        """Resume an interrupted transfer using the retained ``.part`` file."""

        if self.offline.enabled():
            raise OfflineModeError(
                "Offline-first mode is active. Resume is unavailable until it is disabled."
            )
        transfer = self.transfers.get(int(transfer_id))
        if transfer is None:
            raise PyravueNetworkError("Transfer record no longer exists")
        status = str(transfer.get("status") or "")
        if status not in {"interrupted", "failed", "queued"}:
            raise PyravueNetworkError(
                f"Transfer status '{status}' cannot be resumed from here"
            )
        peer = self.transfer_peer(str(transfer.get("peer_device_id") or ""))
        if peer is None:
            raise AuthError(
                "The source device is no longer trusted. Pair with it again to resume."
            )
        videos = await self.remote_videos(peer)
        try:
            video_id = int(transfer.get("video_id") or 0)
        except (TypeError, ValueError):
            video_id = 0
        video = next(
            (item for item in videos if int(item.get("id") or 0) == video_id), None
        )
        if video is None:
            raise PyravueNetworkError(
                "The peer no longer shares this title, so it cannot be resumed."
            )
        return await self.download_video(peer, video)

    async def find_sources(
        self,
        title: str = "",
        *,
        timeout: float = 4.0,
    ) -> list[dict]:
        """Measure trusted peers and rank them with the real results only.

        Each peer is asked for its shareable catalogue and the elapsed time is
        recorded. Devices that do not answer are returned with an error and no
        latency; they are never presented as the fastest source.
        """

        if self.offline.enabled():
            raise OfflineModeError(
                "Offline-first mode is active. Source comparison needs the LAN."
            )
        needle = (title or "").strip().lower()
        rows = self.trust.list_approved()
        sources: list[dict] = []

        async def probe(row: dict) -> dict:
            peer = PeerEndpoint(
                device_id=str(row["device_id"]),
                device_name=str(row.get("device_name") or row["device_id"]),
                host=str(row.get("host") or ""),
                port=int(row.get("port") or 0),
                source="trusted",
            )
            if not peer.host or not peer.port:
                return {
                    "device_id": peer.device_id,
                    "device_name": peer.device_name,
                    "peer": peer,
                    "matched": False,
                    "match_count": 0,
                    "latency_ms": None,
                    "error": "No stored address",
                }
            started = time.monotonic()
            try:
                videos = await asyncio.wait_for(self.remote_videos(peer), timeout=timeout)
            except Exception as exc:  # noqa: BLE001 - each peer is independent
                return {
                    "device_id": peer.device_id,
                    "device_name": peer.device_name,
                    "peer": peer,
                    "matched": False,
                    "match_count": 0,
                    "latency_ms": None,
                    "error": str(exc),
                }
            latency_ms = (time.monotonic() - started) * 1000.0
            matches = [
                video
                for video in videos
                if not needle
                or needle
                in " ".join(
                    str(video.get(key) or "")
                    for key in ("title", "filename", "rights_label")
                ).lower()
            ]
            return {
                "device_id": peer.device_id,
                "device_name": peer.device_name,
                "peer": peer,
                "matched": bool(matches) if needle else bool(videos),
                "match_count": len(matches),
                "latency_ms": latency_ms,
                "error": None,
                "sample": (matches[0].get("title") if matches else None),
            }

        if rows:
            sources = list(
                await asyncio.gather(*(probe(row) for row in rows))
            )
        ranked = rank_sources(sources)
        self.audit.record(
            "source_selection",
            "Source comparison complete",
            f"{len(ranked)} trusted device(s) probed"
            + (f" for “{title}”" if title else "")
            + (
                f"; fastest measured: {ranked[0]['device_name']} "
                f"({ranked[0]['latency_ms']:.0f} ms)"
                if ranked and ranked[0].get("latency_ms") is not None
                else "; no measured source"
            ),
            "info" if any(item.get("latency_ms") is not None for item in ranked) else "warning",
        )
        return ranked

    async def recover_network(self) -> dict:
        """Restart the local peer service and clear stale clients.

        Recovery only acts on this device. It never reboots routers, changes
        firewall rules, or claims to heal a network it cannot measure.
        """

        steps: list[str] = []
        try:
            for client in list(self._clients.values()):
                try:
                    await client.close()
                except Exception:  # noqa: BLE001
                    pass
            self._clients.clear()
            steps.append("Closed stale peer connections")
            if self.discovery is not None:
                try:
                    await asyncio.to_thread(self.discovery.stop)
                except Exception:  # noqa: BLE001
                    pass
                self.discovery = None
                steps.append("Stopped mDNS discovery")
            await self.server.stop()
            self.started = False
            steps.append("Stopped peer server")
            port = await self.start()
            steps.append(f"Restarted peer server on port {port}")
            self.last_notice = "Network auto-recovery completed"
            self.audit.record(
                "network",
                "Network auto-recovery completed",
                " · ".join(steps),
                "success",
            )
            return {"ok": True, "steps": steps, "port": port, "error": None}
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"Network recovery failed: {exc}"
            self.audit.record(
                "network",
                "Network auto-recovery failed",
                f"{exc} · steps: {' · '.join(steps) or 'none'}",
                "error",
            )
            return {"ok": False, "steps": steps, "port": self.port, "error": str(exc)}

    def permission_for(self, device_id: str) -> dict[str, bool]:
        return self.permission_store.get(device_id)

    def set_permission(self, device_id: str, scope: str, allowed: bool) -> None:
        self.permission_store.set(device_id, scope, allowed)
        self.audit.record(
            "permissions",
            "Permission updated",
            f"{device_id}: {scope} {'enabled' if allowed else 'disabled'}",
            "info",
        )

    def revoke_device(self, device_id: str) -> None:
        for transfer_id, event in list(self._download_stops.items()):
            event.set()
        self.trust.revoke(device_id)
        self.permission_store.clear(device_id)
        client = self._clients.pop(device_id, None)
        if client is not None:
            try:
                asyncio.get_running_loop().create_task(client.close())
            except RuntimeError:
                pass
        self.audit.record(
            "pairing",
            "Device access revoked",
            f"{device_id}; permissions cleared",
            "warning",
        )

    def queue_download(self, peer: PeerEndpoint, video: dict) -> int:
        queue_id = self.offline.queue(
            "download",
            {
                "peer": {
                    "device_id": peer.device_id,
                    "device_name": peer.device_name,
                    "host": peer.host,
                    "port": peer.port,
                },
                "video": video,
            },
        )
        self.audit.record(
            "offline",
            "Download queued",
            f"{video.get('title') or video.get('id')} from {peer.device_name}",
            "info",
        )
        return queue_id

    async def process_offline_queue(self) -> dict:
        if self.offline.enabled():
            raise OfflineModeError(
                "Disable offline-first mode before processing the queue."
            )

        async def handler(kind: str, payload: dict) -> None:
            if kind != "download":
                raise ValueError(f"Unsupported queued action: {kind}")
            peer_data = dict(payload.get("peer") or {})
            video = payload.get("video")
            if not isinstance(video, dict) or not peer_data.get("host"):
                raise ValueError("Queued download is missing its source details")
            peer = PeerEndpoint(
                device_id=str(peer_data.get("device_id") or ""),
                device_name=str(peer_data.get("device_name") or "trusted device"),
                host=str(peer_data["host"]),
                port=int(peer_data.get("port") or 0),
                source="trusted",
            )
            await self.download_video(peer, video)

        result = await self.offline.process(handler)
        self.audit.record(
            "offline",
            "Offline queue processed",
            f"{result['completed']} completed · {result['failed']} failed",
            "success" if not result["failed"] else "warning",
        )
        return result

    def _assistant_status(self) -> dict:
        return {
            "started": self.started,
            "port": self.port,
            "peers": len(self.discovery.list_peers()) if self.discovery else 0,
        }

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

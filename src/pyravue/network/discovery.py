"""Zeroconf/mDNS advertisement and LAN peer discovery.

The service type is ``_pyravue._tcp.local.``. Discovery is best-effort: the
application still supports manual host/port entry if multicast DNS is blocked
by a firewall or unavailable on the network.
"""

from __future__ import annotations

import socket
import threading
from typing import Callable, Optional

from zeroconf import ServiceBrowser, ServiceInfo, Zeroconf

from .models import PeerEndpoint
from .security import detect_lan_ip, sanitize_ws_name

SERVICE_TYPE = "_pyravue._tcp.local."
PROTOCOL_VERSION = "1"


def _decode(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def build_service_info(
    device_id: str,
    device_name: str,
    host: str,
    port: int,
) -> ServiceInfo:
    """Build the mDNS service record advertised on the LAN."""

    advertised_host = host
    if not advertised_host or advertised_host in {"0.0.0.0", "::"}:
        advertised_host = detect_lan_ip()

    safe_name = sanitize_ws_name(device_name, "pyravue")
    suffix = device_id.replace("-", "")[:8] or "device"
    instance = f"{safe_name} ({suffix})"
    server_name = f"{sanitize_ws_name(device_name, 'pyravue').replace(' ', '-')}-{suffix}.local."

    try:
        address = socket.inet_aton(advertised_host)
    except OSError:
        address = socket.inet_pton(socket.AF_INET6, advertised_host)

    return ServiceInfo(
        SERVICE_TYPE,
        f"{instance}.{SERVICE_TYPE}",
        addresses=[address],
        port=int(port),
        properties={
            "device_id": device_id,
            "device_name": device_name,
            "version": PROTOCOL_VERSION,
        },
        server=server_name,
    )


def parse_service_info(info) -> Optional[PeerEndpoint]:
    """Convert a Zeroconf ``ServiceInfo`` into a peer, or None if malformed."""

    properties = getattr(info, "properties", None) or {}
    decoded = {_decode(key): _decode(value) for key, value in properties.items()}
    device_id = decoded.get("device_id", "").strip()
    if not device_id:
        return None

    port = int(getattr(info, "port", 0) or 0)
    if port <= 0 or port > 65535:
        return None

    host = ""
    try:
        addresses = info.parsed_addresses()
    except Exception:
        addresses = []
    if addresses:
        # Prefer IPv4 for simple LAN URLs, then fall back to whatever exists.
        ipv4 = [address for address in addresses if ":" not in address]
        host = (ipv4 or addresses)[0]
    if not host:
        raw_addresses = getattr(info, "addresses", None) or []
        for raw in raw_addresses:
            try:
                host = socket.inet_ntoa(raw)
                break
            except OSError:
                try:
                    host = socket.inet_ntop(socket.AF_INET6, raw)
                    break
                except OSError:
                    continue
    if not host:
        return None

    device_name = decoded.get("device_name") or getattr(info, "name", device_id)
    return PeerEndpoint(
        device_id=device_id,
        device_name=device_name,
        host=host,
        port=port,
        source="mdns",
    )


class DiscoveryService:
    """Advertise this device and browse for other PYRAVUE nodes."""

    def __init__(
        self,
        device_id: str,
        device_name: str,
        *,
        zeroconf_factory: Optional[Callable[[], Zeroconf]] = None,
        browser_factory: Optional[Callable] = None,
    ):
        self.device_id = device_id
        self.device_name = device_name
        self._zeroconf_factory = zeroconf_factory or Zeroconf
        self._browser_factory = browser_factory
        self._zeroconf: Optional[Zeroconf] = None
        self._browser = None
        self._info: Optional[ServiceInfo] = None
        self._peers: dict[str, PeerEndpoint] = {}
        self._service_names: dict[str, str] = {}
        self._lock = threading.Lock()
        self._started = False
        self.last_error: Optional[str] = None

    @property
    def started(self) -> bool:
        return self._started

    def start(self, host: str, port: int) -> None:
        if self._started:
            return
        zc = self._zeroconf_factory()
        info = build_service_info(self.device_id, self.device_name, host, port)
        try:
            zc.register_service(info)
            if self._browser_factory is not None:
                browser = self._browser_factory(
                    zc, SERVICE_TYPE, handlers=[self._on_service_state_change]
                )
            else:
                browser = ServiceBrowser(
                    zc, SERVICE_TYPE, handlers=[self._on_service_state_change]
                )
        except Exception:
            try:
                zc.close()
            except Exception:
                pass
            raise
        self._zeroconf = zc
        self._info = info
        self._browser = browser
        self._started = True
        self.last_error = None

    def stop(self) -> None:
        browser, zc, info = self._browser, self._zeroconf, self._info
        self._browser = None
        self._zeroconf = None
        self._info = None
        self._started = False
        if browser is not None:
            try:
                browser.cancel()
            except Exception:
                pass
        if zc is not None:
            try:
                if info is not None:
                    zc.unregister_service(info)
            except Exception:
                pass
            try:
                zc.close()
            except Exception:
                pass
        with self._lock:
            self._peers.clear()
            self._service_names.clear()

    # ------------------------------------------------------------------
    # Internal browsing callbacks
    # ------------------------------------------------------------------
    def _on_service_state_change(self, zeroconf, service_type, name, state_change) -> None:
        state = getattr(state_change, "name", str(state_change)).lower()
        if state == "removed":
            self._handle_removed(name)
            return
        if state not in {"added", "updated"}:
            return
        try:
            info = zeroconf.get_service_info(service_type, name, timeout=2000)
        except Exception:
            return
        if info is not None:
            self._handle_service_info(info)

    def _handle_service_info(self, info) -> Optional[PeerEndpoint]:
        """Parse and store a discovered service record (also used in tests)."""

        peer = parse_service_info(info)
        if peer is None or peer.device_id == self.device_id:
            return None
        with self._lock:
            self._peers[peer.device_id] = peer
            self._service_names[peer.device_id] = getattr(info, "name", peer.device_id)
        return peer

    def _handle_removed(self, service_name: str) -> None:
        with self._lock:
            device_id = None
            for key, value in self._service_names.items():
                if value == service_name:
                    device_id = key
                    break
            if device_id is not None:
                self._service_names.pop(device_id, None)
                self._peers.pop(device_id, None)

    def list_peers(self) -> list[PeerEndpoint]:
        with self._lock:
            peers = list(self._peers.values())
        return sorted(peers, key=lambda peer: peer.device_name.lower())

    def _reset_for_tests(self) -> None:  # pragma: no cover - convenience
        with self._lock:
            self._peers.clear()
            self._service_names.clear()

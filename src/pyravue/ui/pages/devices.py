"""Nearby devices, pairing, network map, and remote playback control."""

from __future__ import annotations

import math
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...network.client import PeerClient
from ...network.manager import NetworkManager
from ...network.models import PeerEndpoint
from .. import theme
from ..async_utils import run_async, show_toast
from ..widgets import (
    Card,
    DeviceCard,
    EmptyState,
    IconTile,
    SectionHeader,
    SegmentedControl,
    StatusDot,
    badge,
    hbox,
    icon_button,
    label,
    vbox,
)
from .base import Page


def _local_peer(manager: NetworkManager) -> PeerEndpoint:
    address = manager.server.advertise_host or manager.bind_host or "127.0.0.1"
    return PeerEndpoint(
        device_id=manager.device_id,
        device_name=f"{manager.device_name} (this computer)",
        host=address,
        port=manager.port,
        source="local",
    )


def _trusted_peers(manager: NetworkManager) -> list[PeerEndpoint]:
    peers = []
    for row in manager.trust.list_approved():
        if not row.get("host") or not row.get("port"):
            continue
        peers.append(
            PeerEndpoint(
                device_id=row["device_id"],
                device_name=row.get("device_name") or row["device_id"],
                host=str(row["host"]),
                port=int(row["port"]),
                source="trusted",
            )
        )
    return peers


def _error_toast(page: QWidget, exc: Exception, prefix: str = "") -> None:
    show_toast(page, f"{prefix}{exc}" if prefix else str(exc), "red")


# ---------------------------------------------------------------------------
# Nearby devices
# ---------------------------------------------------------------------------

class PairingPanel(Card):
    """Create an incoming PIN and approve/deny pending requests."""

    def __init__(self, page: "NearbyDevicesPage", parent=None):
        super().__init__(parent=parent)
        self.page = page
        self.manager = page.manager
        self._pin = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(11)

        header = QHBoxLayout()
        header.setSpacing(9)
        header.addWidget(IconTile("shield", color=theme.P.violet, size=38))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label("Allow a device to pair", "h2"))
        text.addWidget(
            label("Create a single-use PIN, then read it to the person at the other computer.", "muted", wrap=True)
        )
        header.addLayout(text, 1)
        layout.addLayout(header)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(10)
        self.pin_label = label("No active PIN", "metric")
        self.pin_label.setStyleSheet("font-family: 'DejaVu Sans Mono', monospace; letter-spacing: 6px;")
        pin_row.addWidget(self.pin_label)
        pin_row.addStretch(1)
        self.expiry_label = label("", "dim")
        pin_row.addWidget(self.expiry_label)
        self.create_button = QPushButton("Create PIN")
        self.create_button.setProperty("variant", "primary")
        self.create_button.clicked.connect(self._create)
        pin_row.addWidget(self.create_button)
        layout.addLayout(pin_row)

        self.help_label = label(
            "PINs expire after 5 minutes and can only be used once. Pairing always requires "
            "explicit approval on this computer — PYRAVUE never auto-trusts a device.",
            "dim",
            wrap=True,
        )
        layout.addWidget(self.help_label)

        layout.addWidget(label("Pending requests", "h3"))
        self.pending_layout = QVBoxLayout()
        self.pending_layout.setSpacing(8)
        layout.addLayout(self.pending_layout)
        self.pending_empty = label("No pending pairing requests.", "muted")
        self.pending_layout.addWidget(self.pending_empty)

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._tick()

    def _create(self) -> None:
        try:
            self._pin = self.manager.create_pairing_pin()
        except Exception as exc:  # noqa: BLE001
            _error_toast(self, exc, "Could not create PIN: ")
            return
        self.pin_label.setText("  ".join(self._pin.pin))
        self.create_button.setText("New PIN")
        show_toast(self, "Pairing PIN created — valid for 5 minutes", "violet")
        self._tick()

    def _tick(self) -> None:
        if self._pin is not None:
            remaining = self._pin.expires_in
            if remaining <= 0:
                self._pin = None
                self.pin_label.setText("PIN expired")
                self.expiry_label.setText("Create a new PIN to pair")
            else:
                self.expiry_label.setText(
                    f"expires in {remaining // 60}:{remaining % 60:02d}"
                )
        self._render_pending()

    def _render_pending(self) -> None:
        while self.pending_layout.count():
            item = self.pending_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            pending = self.manager.pending_pairings()
        except Exception:  # noqa: BLE001
            pending = []
        if not pending:
            self.pending_layout.addWidget(label("No pending pairing requests.", "muted"))
            return
        for request in pending:
            row = Card()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(12, 10, 12, 10)
            row_layout.setSpacing(10)
            row_layout.addWidget(IconTile("devices", color=theme.P.amber, size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(request.device_name or request.device_id, "h3"))
            text.addWidget(label(f"{request.host}:{request.port} · request {request.request_id[:8]}", "dim"))
            row_layout.addLayout(text, 1)
            row_layout.addWidget(badge("Awaiting approval", "amber"))
            approve = QPushButton("Approve")
            approve.setProperty("variant", "primary")
            approve.clicked.connect(lambda _=False, rid=request.request_id: self._approve(rid))
            row_layout.addWidget(approve)
            deny = QPushButton("Deny")
            deny.setProperty("variant", "danger")
            deny.clicked.connect(lambda _=False, rid=request.request_id: self._deny(rid))
            row_layout.addWidget(deny)
            self.pending_layout.addWidget(row)

    def _approve(self, request_id: str) -> None:
        try:
            self.manager.approve_pairing(request_id)
        except Exception as exc:  # noqa: BLE001
            _error_toast(self, exc, "Could not approve: ")
            return
        show_toast(self, "Device approved and token issued", "green")
        self.page.refresh()

    def _deny(self, request_id: str) -> None:
        try:
            self.manager.deny_pairing(request_id)
        except Exception as exc:  # noqa: BLE001
            _error_toast(self, exc, "Could not deny: ")
            return
        show_toast(self, "Pairing request denied", "gray")
        self.page.refresh()


class NearbyDevicesPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Nearby Devices",
            "Discover computers on this local network and pair them with an explicit PIN.",
        )
        self.setObjectName("NearbyDevicesPage")
        self._last_peers: list[PeerEndpoint] = []

        manual = QPushButton("Manual IP")
        manual.setProperty("variant", "outline")
        manual.setIcon(theme.icon("link", theme.P.text_muted, 15))
        manual.clicked.connect(self._focus_manual)
        self.add_action(manual)

        scan = QPushButton("Scan network")
        scan.setProperty("variant", "primary")
        scan.setIcon(theme.icon("wifi", "#FFFFFF", 15))
        scan.clicked.connect(self._scan)
        self.add_action(scan)

        self.local_card = self._build_local_card()
        self.add(self.local_card)

        columns = QHBoxLayout()
        columns.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(16)
        left.addWidget(
            SectionHeader(
                "Discovered on your LAN",
                "Only devices that announce PYRAVUE via mDNS or were added manually appear here.",
            )
        )
        self.peer_grid = QWidget()
        self.peer_layout = QVBoxLayout(self.peer_grid)
        self.peer_layout.setContentsMargins(0, 0, 0, 0)
        self.peer_layout.setSpacing(10)
        left.addWidget(self.peer_grid)
        self.peer_empty = EmptyState(
            "wifi",
            "No other devices found",
            "Make sure PYRAVUE is running on the other computer and both computers are on "
            "the same local network. You can also connect with a manual IP address.",
            action_text="Open manual connection",
            on_action=self._focus_manual,
            compact=True,
        )
        left.addWidget(self.peer_empty)

        pair_card = self._build_pair_card()
        left.addWidget(pair_card)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(16)
        right.addWidget(
            SectionHeader(
                "Trusted devices",
                "Approved peers hold a shared bearer token and can request your shareable library.",
            )
        )
        self.trusted_layout = QVBoxLayout()
        self.trusted_layout.setSpacing(9)
        right.addLayout(self.trusted_layout)
        self.trusted_empty = label("No trusted devices yet.", "muted", wrap=True)
        right.addWidget(self.trusted_empty)
        right.addSpacing(4)
        self.pairing_panel = PairingPanel(self)
        right.addWidget(self.pairing_panel)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(400)
        columns.addWidget(right_wrap)
        self.add_layout(columns, 1)

        self.manual_card = self._build_manual_card()
        self.add(self.manual_card)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(4000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def _scan(self) -> None:
        if self.manager.discovery is None:
            show_toast(
                self,
                "mDNS discovery is disabled or unavailable. Enable it in Settings or use Manual IP.",
                "amber",
            )
            self._focus_manual()
            return
        show_toast(self, "Scanning the local network for PYRAVUE devices…", "blue")
        self.refresh(force=True)

    def _focus_manual(self) -> None:
        self.manual_card.setVisible(True)
        self.host_input.setFocus()

    def _build_local_card(self) -> Card:
        card = Card(glass=True)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)
        layout.addWidget(IconTile("monitor", color=theme.P.primary, size=50))
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("This computer", "dim"))
        text.addWidget(label(self.manager.device_name, "h2"))
        self.local_detail = label("—", "muted", wrap=True)
        text.addWidget(self.local_detail)
        layout.addLayout(text, 1)
        self.local_badge = badge("Starting", "amber")
        layout.addWidget(self.local_badge)
        return card

    def _build_pair_card(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(10)
        layout.addWidget(label("Pair with a PIN", "h2"))
        layout.addWidget(
            label(
                "Ask the other computer to create a PIN (Nearby Devices → Allow a device to pair), "
                "then enter it here. The other person must still approve the request locally.",
                "muted",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        self.peer_box = QComboBox()
        self.peer_box.setMinimumWidth(190)
        row.addWidget(self.peer_box, 1)
        self.pin_input = QLineEdit()
        self.pin_input.setPlaceholderText("6-digit PIN")
        self.pin_input.setMaxLength(9)
        self.pin_input.setFixedWidth(130)
        row.addWidget(self.pin_input)
        self.pair_button = QPushButton("Send request")
        self.pair_button.setProperty("variant", "primary")
        self.pair_button.clicked.connect(self._pair_from_form)
        row.addWidget(self.pair_button)
        layout.addLayout(row)
        self.pair_status = label("", "dim", wrap=True)
        layout.addWidget(self.pair_status)
        return card

    def _build_manual_card(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(label("Connect with an IP address", "h2"))
        header.addStretch(1)
        close = icon_button("close", tooltip="Hide")
        close.clicked.connect(lambda: card.setVisible(False))
        header.addWidget(close)
        layout.addLayout(header)
        layout.addWidget(
            label(
                "Use this when mDNS is blocked on your network. Only enter addresses on your "
                "own local network.",
                "muted",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        self.host_input = QLineEdit()
        self.host_input.setPlaceholderText("192.168.1.20")
        row.addWidget(self.host_input, 1)
        self.port_input = QSpinBox()
        self.port_input.setRange(1, 65535)
        self.port_input.setValue(8080)
        self.port_input.setFixedWidth(100)
        row.addWidget(self.port_input)
        connect = QPushButton("Connect")
        connect.setProperty("variant", "primary")
        connect.clicked.connect(self._manual_connect)
        row.addWidget(connect)
        layout.addLayout(row)
        self.manual_status = label("", "dim", wrap=True)
        layout.addWidget(self.manual_status)
        card.setVisible(False)
        return card

    # ------------------------------------------------------------------
    def _manual_connect(self) -> None:
        host = self.host_input.text().strip()
        if not host:
            show_toast(self, "Enter the other computer's local IP address", "amber")
            return
        port = int(self.port_input.value())
        self.manual_status.setText(f"Contacting {host}:{port}…")

        async def job():
            peer = await self.manager.connect_manual(host, port)
            self.manual_status.setText(
                f"Found {peer.device_name} at {peer.host}:{peer.port}. Pair to browse its library."
            )
            show_toast(self, f"Found {peer.device_name}", "green")
            self.refresh()

        run_async(job(), on_error=lambda exc: self._manual_error(exc))

    def _manual_error(self, exc: Exception) -> None:
        self.manual_status.setText(f"Could not connect: {exc}")
        show_toast(self, f"Could not connect: {exc}", "red")

    def _focus_pair(self, peer: PeerEndpoint) -> None:
        for index in range(self.peer_box.count()):
            if self.peer_box.itemData(index) == peer.device_id:
                self.peer_box.setCurrentIndex(index)
                break
        self.pin_input.setFocus()

    def _pair_from_form(self) -> None:
        index = self.peer_box.currentIndex()
        peer = self.peer_box.itemData(index) if index >= 0 else None
        if peer is None:
            show_toast(self, "Choose a discovered device first", "amber")
            return
        pin = self.pin_input.text().strip()
        if not pin:
            show_toast(self, "Enter the PIN shown on the other computer", "amber")
            return
        peer_obj = self.peer_box.itemData(index, Qt.ItemDataRole.UserRole + 1)
        if not isinstance(peer_obj, PeerEndpoint):
            show_toast(self, "That device is no longer available", "amber")
            return
        self._send_pair(peer_obj, pin)

    def _send_pair(self, peer: PeerEndpoint, pin: str) -> None:
        self.pair_button.setEnabled(False)
        self.pair_status.setText(f"Sending pairing request to {peer.device_name}…")

        async def job():
            attempt = await self.manager.pair_with_peer(peer, pin)
            self.pair_status.setText(
                f"Waiting for local approval on {peer.device_name}… "
                "The person there must approve PYRAVUE."
            )
            await self.manager.wait_for_approval(attempt, timeout=120.0)
            self.pair_status.setText(f"Paired with {peer.device_name}.")
            self.pin_input.clear()
            show_toast(self, f"Paired with {peer.device_name}", "green")
            self.refresh()

        def failed(exc: Exception) -> None:
            self.pair_button.setEnabled(True)
            self.pair_status.setText(f"Pairing failed: {exc}")
            show_toast(self, f"Pairing failed: {exc}", "red")

        run_async(job(), on_error=failed)

    # ------------------------------------------------------------------
    def refresh(self, force: bool = False) -> None:
        manager = self.manager
        peers = manager.peers()
        self._last_peers = peers
        approved = manager.trust.list_approved()
        discovered_ids = {peer.device_id for peer in peers}

        address = (
            f"{manager.server.advertise_host or manager.bind_host}:{manager.port}"
            if manager.started
            else "server stopped"
        )
        self.local_detail.setText(
            f"Listening on {address}  ·  mDNS "
            f"{'active' if manager.discovery else 'off'}"
            + (f"  ·  {manager.last_error}" if manager.last_error else "")
        )
        self.local_badge.setText("ONLINE" if manager.started else "OFFLINE")
        self.local_badge.setProperty("tone", "green" if manager.started else "red")
        theme.repolish(self.local_badge)

        self._render_peers(peers)
        self._render_trusted(approved)

        current = self.peer_box.currentData()
        self.peer_box.blockSignals(True)
        self.peer_box.clear()
        for peer in peers:
            self.peer_box.addItem(peer.device_name, peer.device_id)
            self.peer_box.setItemData(
                self.peer_box.count() - 1, peer, Qt.ItemDataRole.UserRole + 1
            )
        if current is not None:
            index = self.peer_box.findData(current)
            if index >= 0:
                self.peer_box.setCurrentIndex(index)
        self.peer_box.blockSignals(False)

    def _render_peers(self, peers: list[PeerEndpoint]) -> None:
        while self.peer_layout.count():
            item = self.peer_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        approved_ids = {row["device_id"] for row in self.manager.trust.list_approved()}
        if not peers:
            self.peer_empty.setVisible(True)
            return
        self.peer_empty.setVisible(False)
        for peer in peers:
            paired = peer.device_id in approved_ids
            self.peer_layout.addWidget(
                DeviceCard(
                    peer,
                    status="Trusted" if paired else "Discovered",
                    tone="green" if paired else "blue",
                    details=[
                        f"Address {peer.host}:{peer.port}",
                        f"Source {peer.source}",
                    ],
                    actions=(
                        []
                        if paired
                        else [
                            (
                                "Pair",
                                "primary",
                                lambda _=False, p=peer: self._focus_pair(p),
                            )
                        ]
                    ),
                )
            )

    def _render_trusted(self, rows: list[dict]) -> None:
        while self.trusted_layout.count():
            item = self.trusted_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.trusted_empty.setVisible(not rows)
        for row in rows:
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(13, 11, 13, 11)
            layout.setSpacing(10)
            layout.addWidget(IconTile("shield", color=theme.P.green, size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(row.get("device_name") or row["device_id"], "h3"))
            text.addWidget(
                label(
                    f"{row.get('host') or 'unknown'}:{row.get('port') or '—'} · last seen "
                    f"{row.get('last_seen') or '—'}",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            layout.addWidget(badge("Trusted", "green"))
            revoke = QPushButton("Revoke")
            revoke.setProperty("variant", "danger")
            revoke.clicked.connect(lambda _=False, did=row["device_id"]: self._revoke(did))
            layout.addWidget(revoke)
            self.trusted_layout.addWidget(card)

    def _revoke(self, device_id: str) -> None:
        self.manager.trust.revoke(device_id)
        show_toast(self, "Device access revoked", "amber")
        self.refresh()

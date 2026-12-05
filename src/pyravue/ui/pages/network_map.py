"""Device network map and remote playback control center."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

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
    format_bytes,
    hbox,
    label,
    vbox,
)
from .base import Page


class NetworkMapCanvas(QWidget):
    """Hand-painted mesh of this computer and its peers."""

    selected = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._local: Optional[PeerEndpoint] = None
        self._peers: list[PeerEndpoint] = []
        self._trusted: set[str] = set()
        self._selected_id: Optional[str] = None
        self._node_points: list[tuple[PeerEndpoint, QPointF, bool]] = []
        self.setMinimumHeight(430)
        self.setMouseTracking(True)

    def set_data(
        self, local: Optional[PeerEndpoint], peers: list[PeerEndpoint], trusted: set[str]
    ) -> None:
        self._local = local
        self._peers = peers
        self._trusted = trusted
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        painter.fillRect(self.rect(), QColor("#080D19"))

        # Dot grid.
        painter.setPen(QPen(QColor(255, 255, 255, 9), 1))
        for x in range(0, width, 28):
            for y in range(0, height, 28):
                painter.drawPoint(x, y)

        center = QPointF(width / 2, height / 2)
        radius = min(width, height) * 0.33

        for ring in (0.5, 0.78, 1.0):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(79, 141, 255, 26), 1))
            painter.drawEllipse(center, radius * ring, radius * ring)

        self._node_points = []
        peers = self._peers or []
        count = len(peers)
        for index, peer in enumerate(peers):
            angle = -math.pi / 2 + index * (2 * math.pi / max(1, count))
            point = QPointF(
                center.x() + radius * math.cos(angle),
                center.y() + radius * math.sin(angle),
            )
            self._node_points.append((peer, point, peer.device_id in self._trusted))

        # Connection lines first.
        for peer, point, trusted in self._node_points:
            gradient = QLinearGradient(center, point)
            base = QColor(theme.P.green if trusted else theme.P.primary)
            start = QColor(base)
            start.setAlpha(120 if trusted else 55)
            end = QColor(base)
            end.setAlpha(30)
            gradient.setColorAt(0.0, start)
            gradient.setColorAt(1.0, end)
            pen = QPen(gradient, 1.6)
            pen.setStyle(Qt.PenStyle.DashLine if not trusted else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(center, point)

        # Local node.
        glow = QColor(theme.primary())
        glow.setAlpha(40)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, 46, 46)
        gradient = QLinearGradient(
            QPointF(center.x() - 28, center.y() - 28),
            QPointF(center.x() + 28, center.y() + 28),
        )
        gradient.setColorAt(0.0, QColor(theme.primary()))
        gradient.setColorAt(1.0, QColor(theme.secondary()))
        painter.setBrush(gradient)
        painter.drawEllipse(center, 28, 28)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(center, 8, 8)

        font = QFont()
        font.setBold(True)
        font.setPointSize(9)
        painter.setFont(font)
        painter.setPen(QColor(theme.P.text))
        name = self._local.device_name if self._local else "This computer"
        painter.drawText(
            QRectF(center.x() - 120, center.y() + 54, 240, 20),
            int(Qt.AlignmentFlag.AlignHCenter),
            name,
        )
        font.setPointSize(8)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(theme.P.text_dim))
        painter.drawText(
            QRectF(center.x() - 120, center.y() + 72, 240, 18),
            int(Qt.AlignmentFlag.AlignHCenter),
            "Local node",
        )

        # Peer nodes.
        for peer, point, trusted in self._node_points:
            selected = peer.device_id == self._selected_id
            color = QColor(theme.P.green if trusted else theme.P.primary)
            halo = QColor(color)
            halo.setAlpha(60 if selected else 34)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(point, 30 if selected else 24, 30 if selected else 24)
            painter.setBrush(color)
            painter.drawEllipse(point, 11, 11)
            painter.setBrush(QColor("#070B16"))
            painter.drawEllipse(point, 4.6, 4.6)

            font.setPointSize(9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(theme.P.text if selected else theme.P.text_muted))
            painter.drawText(
                QRectF(point.x() - 100, point.y() + 22, 200, 18),
                int(Qt.AlignmentFlag.AlignHCenter),
                peer.device_name,
            )
            font.setPointSize(8)
            font.setBold(False)
            painter.setFont(font)
            painter.setPen(QColor(theme.P.text_dim))
            painter.drawText(
                QRectF(point.x() - 100, point.y() + 38, 200, 16),
                int(Qt.AlignmentFlag.AlignHCenter),
                "Trusted" if trusted else "Discovered",
            )

        if not peers:
            font.setPointSize(10)
            font.setBold(False)
            painter.setFont(font)
            painter.setPen(QColor(theme.P.text_dim))
            painter.drawText(
                QRectF(0, height - 54, width, 20),
                int(Qt.AlignmentFlag.AlignHCenter),
                "No peers discovered yet — scan the network or add a manual IP address.",
            )
        painter.end()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        position = event.position()
        best: Optional[PeerEndpoint] = None
        best_distance = 34.0
        for peer, point, _trusted in self._node_points:
            distance = math.hypot(point.x() - position.x(), point.y() - position.y())
            if distance < best_distance:
                best = peer
                best_distance = distance
        self._selected_id = best.device_id if best else None
        self.update()
        self.selected.emit(best)


class NetworkMapPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Device Network Map",
            "A live view of this computer, its trusted peers, and the links between them.",
        )
        self.setObjectName("NetworkMapPage")
        self._peers: list[PeerEndpoint] = []
        self._selected: Optional[PeerEndpoint] = None

        self.view_toggle = SegmentedControl([("Map", "network"), ("List", "list")])
        self.view_toggle.changed.connect(self._on_view)
        self.add_action(self.view_toggle)

        refresh = QPushButton("Refresh")
        refresh.setProperty("variant", "outline")
        refresh.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        refresh.clicked.connect(self.refresh)
        self.add_action(refresh)

        self.summary_row = QHBoxLayout()
        self.summary_row.setSpacing(12)
        self.summary_row.addWidget(badge("LOCAL NODE", "blue"))
        self.summary_row.addWidget(badge("TRUSTED", "green"))
        self.summary_row.addWidget(badge("DISCOVERED", "amber"))
        self.summary_row.addStretch(1)
        self.add_layout(self.summary_row)

        content = QHBoxLayout()
        content.setSpacing(16)

        self.canvas = NetworkMapCanvas()
        self.canvas.selected.connect(self._select_peer)
        content.addWidget(self.canvas, 1)

        self.detail = self._build_detail()
        self.detail.setFixedWidth(320)
        content.addWidget(self.detail)
        self.add_layout(content, 1)

        self.list_holder = QWidget()
        self.list_layout = QVBoxLayout(self.list_holder)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(10)
        self.list_holder.setVisible(False)
        self.add(self.list_holder)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def _on_view(self, index: int) -> None:
        self.canvas.setVisible(index == 0)
        self.detail.setVisible(index == 0)
        self.list_holder.setVisible(index == 1)

    def _build_detail(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(10)
        layout.addWidget(label("Selected device", "dim"))
        self.detail_name = label("This computer", "h2")
        layout.addWidget(self.detail_name)
        self.detail_status = label("Local node", "muted")
        layout.addWidget(self.detail_status)
        from ..widgets import divider

        layout.addWidget(divider())
        self.detail_body = QVBoxLayout()
        self.detail_body.setSpacing(7)
        layout.addLayout(self.detail_body)
        layout.addStretch(1)
        self.detail_actions = QVBoxLayout()
        self.detail_actions.setSpacing(8)
        layout.addLayout(self.detail_actions)
        return card

    def _select_peer(self, peer: Optional[PeerEndpoint]) -> None:
        self._selected = peer
        while self.detail_body.count():
            item = self.detail_body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        while self.detail_actions.count():
            item = self.detail_actions.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if peer is None:
            self.detail_name.setText("This computer")
            self.detail_status.setText("Local node")
            self.detail_body.addWidget(label(self.manager.device_name, "h3"))
            self.detail_body.addWidget(
                label(
                    f"Server {'running' if self.manager.started else 'stopped'} · "
                    f"{self.manager.server.advertise_host or self.manager.bind_host}:{self.manager.port}",
                    "muted",
                    wrap=True,
                )
            )
            self.detail_body.addWidget(
                label(f"{len(self.manager.trust.list_approved())} trusted device(s)", "muted")
            )
            go = QPushButton("Open nearby devices")
            go.setProperty("variant", "outline")
            go.clicked.connect(lambda: self._go("devices"))
            self.detail_actions.addWidget(go)
            return

        trusted = peer.device_id in {
            row["device_id"] for row in self.manager.trust.list_approved()
        }
        self.detail_name.setText(peer.device_name)
        self.detail_status.setText("Trusted peer" if trusted else "Discovered peer")
        self.detail_body.addWidget(label(f"Address  {peer.host}:{peer.port}", "muted"))
        self.detail_body.addWidget(label(f"Source  {peer.source}", "muted"))
        self.detail_body.addWidget(
            label("Connection  reachable via local network", "muted")
        )
        self.detail_body.addWidget(
            label(
                "Shared video counts are measured when you open Remote Libraries.",
                "dim",
                wrap=True,
            )
        )

        if trusted:
            revoke = QPushButton("Revoke trust")
            revoke.setProperty("variant", "danger")
            revoke.clicked.connect(lambda: self._revoke(peer))
            self.detail_actions.addWidget(revoke)
            browse = QPushButton("Browse library")
            browse.setProperty("variant", "primary")
            browse.clicked.connect(lambda: self._go("remote"))
            self.detail_actions.addWidget(browse)
        else:
            pair = QPushButton("Pair this device")
            pair.setProperty("variant", "primary")
            pair.clicked.connect(lambda: self._go("devices"))
            self.detail_actions.addWidget(pair)

    def _revoke(self, peer: PeerEndpoint) -> None:
        self.manager.trust.revoke(peer.device_id)
        show_toast(self, f"Revoked access for {peer.device_name}", "amber")
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def refresh(self) -> None:
        peers = self.manager.peers()
        self._peers = peers
        trusted = {row["device_id"] for row in self.manager.trust.list_approved()}
        local = PeerEndpoint(
            device_id=self.manager.device_id,
            device_name=self.manager.device_name,
            host=self.manager.server.advertise_host or self.manager.bind_host,
            port=self.manager.port,
            source="local",
        )
        self.canvas.set_data(local, peers, trusted)
        self._render_list(peers, trusted)

    def _render_list(self, peers: list[PeerEndpoint], trusted: set[str]) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not peers:
            self.list_layout.addWidget(
                EmptyState(
                    "network",
                    "No devices on the map",
                    "Scan the network from Nearby Devices or add a manual IP address.",
                    action_text="Nearby devices",
                    on_action=lambda: self._go("devices"),
                    compact=True,
                )
            )
            return
        for peer in peers:
            is_trusted = peer.device_id in trusted
            self.list_layout.addWidget(
                DeviceCard(
                    peer,
                    status="Trusted" if is_trusted else "Discovered",
                    tone="green" if is_trusted else "blue",
                    details=[f"{peer.host}:{peer.port}", f"Source {peer.source}"],
                    actions=[],
                )
            )


class WatchOnDevicePage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Watch on Another Device",
            "Choose a trusted playback device. Remote control is being prepared and is "
            "clearly marked until each control is actually implemented.",
        )
        self.setObjectName("WatchOnDevicePage")
        self.add_action(badge("Remote control · Stage 3", "amber"))

        session = Card(glass=True)
        layout = QHBoxLayout(session)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)
        layout.addWidget(IconTile("cast", color=theme.P.violet, size=48))
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("Now playing", "dim"))
        text.addWidget(label("No active remote session", "h2"))
        text.addWidget(
            label(
                "Start a video locally, then choose a trusted device to send playback there. "
                "Remote transport controls are not enabled yet.",
                "muted",
                wrap=True,
            )
        )
        layout.addLayout(text, 1)
        self.session_badge = badge("Idle", "gray")
        layout.addWidget(self.session_badge)
        self.add(session)

        self.devices_layout = QVBoxLayout()
        self.devices_layout.setSpacing(10)
        self.add_widget = None

        self.add(
            SectionHeader(
                "Available playback devices",
                "Trusted computers are listed here. Availability is checked on demand.",
            )
        )
        self.devices_holder = QWidget()
        self.devices_holder.setLayout(self.devices_layout)
        self.add(self.devices_holder)
        self.empty_holder = EmptyState(
            "devices",
            "No trusted playback devices",
            "Pair another computer first. PYRAVUE only offers devices you explicitly approved.",
            action_text="Nearby devices",
            on_action=lambda: self._go("devices"),
            compact=True,
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)

        self.status_label = label("", "dim", wrap=True)
        self.add(self.status_label)
        self.add_stretch()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def refresh(self) -> None:
        while self.devices_layout.count():
            item = self.devices_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.manager.trust.list_approved()
        self.empty_holder.setVisible(not rows)
        for row in rows:
            peer = PeerEndpoint(
                device_id=row["device_id"],
                device_name=row.get("device_name") or row["device_id"],
                host=str(row.get("host") or ""),
                port=int(row.get("port") or 0),
                source="trusted",
            )
            self.devices_layout.addWidget(
                DeviceCard(
                    peer,
                    status="Trusted",
                    tone="green",
                    details=[
                        f"{peer.host}:{peer.port}",
                        "Remote playback control is not enabled in this build",
                    ],
                    actions=[
                        (
                            "Check availability",
                            "outline",
                            lambda _=False, p=peer: self._check(p),
                        ),
                        (
                            "Browse library",
                            "ghost",
                            lambda _=False: self._go("remote"),
                        ),
                    ],
                )
            )

    def _check(self, peer: PeerEndpoint) -> None:
        if not peer.host or not peer.port:
            show_toast(self, "This device has no stored network address", "amber")
            return
        self.status_label.setText(f"Checking {peer.device_name}…")

        async def job():
            client = PeerClient(peer.host, peer.port, device_id=self.manager.device_id, device_name=self.manager.device_name)
            started = time.perf_counter()
            try:
                info = await client.get_info()
            finally:
                await client.close()
            elapsed = (time.perf_counter() - started) * 1000
            self.status_label.setText(
                f"{peer.device_name} answered in {elapsed:.0f} ms "
                f"({info.get('device_name') or peer.device_name}). Remote control is still planned."
            )
            show_toast(self, f"{peer.device_name} is reachable", "green")

        run_async(job(), on_error=lambda exc: self._failed(peer, exc))

    def _failed(self, peer: PeerEndpoint, exc: Exception) -> None:
        self.status_label.setText(f"{peer.device_name} is unavailable: {exc}")
        show_toast(self, f"{peer.device_name} is unavailable", "red")

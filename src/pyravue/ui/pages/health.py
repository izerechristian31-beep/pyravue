"""Network health monitor and the local PYRAVUE Brain dashboard."""

from __future__ import annotations

import math
import os
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...network.client import PeerClient
from ...network.manager import NetworkManager
from ...network.models import PeerEndpoint
from .. import theme
from ..async_utils import run_async, show_toast
from ..user_state import load_preference, save_preference
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    SectionHeader,
    Sparkline,
    StatCard,
    StatusDot,
    StorageBar,
    ToggleSwitch,
    badge,
    format_bytes,
    hbox,
    label,
    short_hash,
    vbox,
)
from .base import Page


class NetworkHealthPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Network Health",
            "Measured diagnostics for the local peer network. Nothing here is simulated — "
            "empty charts stay empty until a real measurement is taken.",
        )
        self.setObjectName("NetworkHealthPage")
        self._latencies: dict[str, float] = {}
        self._history: list[float] = []

        run = QPushButton("Run diagnostics")
        run.setProperty("variant", "primary")
        run.setIcon(theme.icon("activity", "#FFFFFF", 15))
        run.clicked.connect(self._diagnose)
        self.add_action(run)

        recover = QPushButton("Run recovery")
        recover.setProperty("variant", "outline")
        recover.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        recover.clicked.connect(self._recover)
        self.add_action(recover)

        refresh = QPushButton("Refresh")
        refresh.setProperty("variant", "outline")
        refresh.clicked.connect(self.refresh)
        self.add_action(refresh)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stat_server = StatCard("server", "Peer server", "—", tone=theme.P.primary)
        self.stat_peers = StatCard("devices", "Reachable peers", "0", tone=theme.P.green)
        self.stat_trusted = StatCard("shield", "Trusted devices", "0", tone=theme.P.violet)
        self.stat_latency = StatCard("clock", "Median latency", "—", tone=theme.P.cyan)
        for card in (self.stat_server, self.stat_peers, self.stat_trusted, self.stat_latency):
            stats.addWidget(card, 1)
        self.add_layout(stats)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(SectionHeader("Measured latency", "Round-trip time to each peer's /api/info endpoint, in milliseconds."))
        chart_card = Card()
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(18, 16, 18, 16)
        chart_layout.setSpacing(9)
        self.sparkline = Sparkline(color=theme.P.cyan, height=150)
        chart_layout.addWidget(self.sparkline)
        self.chart_caption = label("No measurements yet — run diagnostics to populate this chart.", "dim")
        chart_layout.addWidget(self.chart_caption)
        left.addWidget(chart_card)

        left.addWidget(SectionHeader("Peer round-trip times", "Only peers that answered are shown."))
        self.latency_layout = QVBoxLayout()
        self.latency_layout.setSpacing(8)
        left.addLayout(self.latency_layout)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(SectionHeader("Server & discovery", "Live state of this computer's peer service."))
        self.server_card = Card()
        self.server_layout = QVBoxLayout(self.server_card)
        self.server_layout.setContentsMargins(18, 17, 18, 17)
        self.server_layout.setSpacing(9)
        right.addWidget(self.server_card)

        right.addWidget(SectionHeader("Transfer activity", "Counts the database actually contains."))
        self.activity_card = Card()
        self.activity_layout = QVBoxLayout(self.activity_card)
        self.activity_layout.setContentsMargins(18, 17, 18, 17)
        self.activity_layout.setSpacing(9)
        right.addWidget(self.activity_card)

        right.addWidget(SectionHeader("Recent events", "Verified transfers and recent trust changes."))
        self.events_layout = QVBoxLayout()
        self.events_layout.setSpacing(8)
        right.addLayout(self.events_layout)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(380)
        columns.addWidget(right_wrap)

        self.add_layout(columns, 1)
        self.add_stretch()
        self._timer = QTimer(self)
        self._timer.setInterval(8000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        manager = self.manager
        peers = manager.peers()
        approved = manager.trust.list_approved()
        active = [
            item
            for item in manager.transfer_history(limit=200)
            if item.get("status") in {"downloading", "verifying", "queued"}
        ]
        address = (
            f"{manager.server.advertise_host or manager.bind_host}:{manager.port}"
            if manager.started
            else "stopped"
        )
        self.stat_server.set_value("Online" if manager.started else "Offline", address)
        self.stat_peers.set_value(str(len(peers)), f"{len(active)} active transfer(s)")
        self.stat_trusted.set_value(str(len(approved)), "explicitly approved")
        if self._latencies:
            values = sorted(self._latencies.values())
            median = values[len(values) // 2]
            self.stat_latency.set_value(f"{median:.0f} ms", f"{len(values)} measured")
        else:
            self.stat_latency.set_value("—", "not measured")

        self.sparkline.set_values(self._history)
        if self._history:
            self.chart_caption.setText(
                f"{len(self._history)} sample(s) · latest {self._history[-1]:.0f} ms · "
                "values are real round-trip measurements"
            )

        self._render_server(address, approved, active)
        self._render_latency(peers)
        self._render_activity(manager.transfer_history(limit=200))
        self._render_events(approved)

    def _render_server(self, address: str, approved: list[dict], active: list[dict]) -> None:
        while self.server_layout.count():
            item = self.server_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = [
            ("Status", "Running" if self.manager.started else "Stopped", "green" if self.manager.started else "red"),
            ("Listen address", address, "blue"),
            ("mDNS discovery", "Active" if self.manager.discovery else "Disabled / unavailable", "green" if self.manager.discovery else "amber"),
            ("Bind policy", "LAN interface only (never public internet)", "violet"),
            ("Trusted devices", f"{len(approved)} approved", "green"),
            ("Active transfers", str(len(active)), "blue" if active else "gray"),
            ("Last error", self.manager.last_error or "None", "red" if self.manager.last_error else "gray"),
        ]
        for caption, value, tone in rows:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(caption, "muted"))
            row.addStretch(1)
            row.addWidget(label(value, "body"))
            self.server_layout.addLayout(row)

    def _render_latency(self, peers: list[PeerEndpoint]) -> None:
        while self.latency_layout.count():
            item = self.latency_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self._latencies:
            self.latency_layout.addWidget(
                label("Run diagnostics to measure each reachable peer. No placeholder values are shown.", "muted", wrap=True)
            )
            return
        for device_id, value in sorted(self._latencies.items(), key=lambda item: item[1]):
            name = device_id
            for peer in peers:
                if peer.device_id == device_id:
                    name = peer.device_name
                    break
            row = Card()
            layout = QHBoxLayout(row)
            layout.setContentsMargins(12, 9, 12, 9)
            layout.setSpacing(10)
            quality = "green" if value < 60 else ("amber" if value < 160 else "red")
            layout.addWidget(StatusDot(quality))
            layout.addWidget(label(name, "body"), 1)
            layout.addWidget(label(f"{value:.1f} ms", "muted"))
            layout.addWidget(badge("local", "gray"))
            self.latency_layout.addWidget(row)

    def _render_activity(self, transfers: list[dict]) -> None:
        while self.activity_layout.count():
            item = self.activity_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        counts = {
            "Completed": sum(1 for t in transfers if t.get("status") == "completed"),
            "Active": sum(1 for t in transfers if t.get("status") in {"downloading", "verifying", "queued"}),
            "Interrupted": sum(1 for t in transfers if t.get("status") == "interrupted"),
            "Failed / mismatch": sum(1 for t in transfers if t.get("status") in {"failed", "integrity_failed"}),
        }
        maximum = max([1, *counts.values()])
        bar = StorageBar(height=14)
        total = sum(counts.values())
        bar.set_segments(
            [
                (counts["Completed"], theme.P.green),
                (counts["Active"], theme.P.primary),
                (counts["Interrupted"], theme.P.amber),
                (counts["Failed / mismatch"], theme.P.red),
            ]
            if total
            else []
        )
        self.activity_layout.addWidget(bar)
        for name, value in counts.items():
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(name, "muted"))
            row.addStretch(1)
            row.addWidget(label(str(value), "body"))
            self.activity_layout.addLayout(row)
        self.activity_layout.addWidget(
            label(
                f"{sum(int(t.get('downloaded_bytes') or 0) for t in transfers if t.get('status') == 'completed')} "
                "verified bytes recorded in the transfer store."
                if transfers
                else "No transfers recorded yet.",
                "dim",
                wrap=True,
            )
        )
        if not transfers:
            self.activity_layout.addWidget(label("Throughput is not estimated; it is only reported while a transfer runs.", "dim", wrap=True))

    def _render_events(self, approved: list[dict]) -> None:
        while self.events_layout.count():
            item = self.events_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        transfers = self.manager.transfer_history(limit=5)
        if not transfers and not approved:
            self.events_layout.addWidget(label("No recent network events.", "muted"))
            return
        for transfer in transfers:
            tone = "green" if transfer.get("status") == "completed" else (
                "red" if transfer.get("status") in {"failed", "integrity_failed"} else "blue"
            )
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(StatusDot(tone))
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(str(transfer.get("filename") or "Transfer"), "body"))
            text.addWidget(
                label(
                    f"{str(transfer.get('status') or '').replace('_', ' ')} · {transfer.get('updated_at') or ''}",
                    "dim",
                )
            )
            row.addLayout(text, 1)
            self.events_layout.addLayout(row)
        for row_data in approved[:4]:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(StatusDot("green"))
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(row_data.get("device_name") or row_data["device_id"], "body"))
            text.addWidget(label(f"trusted · last seen {row_data.get('last_seen') or '—'}", "dim"))
            row.addLayout(text, 1)
            self.events_layout.addLayout(row)

    def _diagnose(self) -> None:
        peers = self.manager.peers()
        if not peers:
            show_toast(self, "No peers to measure — scan the network first", "amber")
            return
        self.sparkline.set_values([])
        self.chart_caption.setText("Measuring round-trip time to each peer…")

        async def measure(peer: PeerEndpoint) -> Optional[float]:
            client = PeerClient(
                peer.host,
                peer.port,
                device_id=self.manager.device_id,
                device_name=self.manager.device_name,
            )
            started = time.perf_counter()
            try:
                await client.get_info()
            except Exception:  # noqa: BLE001
                return None
            finally:
                await client.close()
            return (time.perf_counter() - started) * 1000

        async def job():
            results: dict[str, float] = {}
            for peer in peers:
                value = await measure(peer)
                if value is not None:
                    results[peer.device_id] = value
            self._latencies = results
            if results:
                sample = sum(results.values()) / len(results)
                self._history = (self._history + [sample])[-24:]
                self.chart_caption.setText(
                    f"{len(results)} peer(s) answered · latest average {sample:.0f} ms"
                )
                show_toast(self, f"Diagnostics complete — {len(results)} peer(s) responded", "green")
            else:
                self.chart_caption.setText("No peer answered. Check the local network and pairing.")
                show_toast(self, "No peer answered diagnostics", "red")
            self.refresh()

        run_async(job(), on_error=lambda exc: show_toast(self, f"Diagnostics failed: {exc}", "red"))

    def _recover(self) -> None:
        show_toast(self, "Restarting this computer's peer service…", "blue")

        async def job():
            return await self.manager.recover_network()

        def failed(exc: Exception) -> None:
            show_toast(self, f"Recovery failed: {exc}", "red")
            self.refresh()

        task = run_async(job(), on_error=failed)
        if task is None:
            show_toast(self, "Recovery needs the application event loop", "amber")
            return
        task.add_done_callback(self._recovery_finished)

    def _recovery_finished(self, finished) -> None:
        try:
            result = finished.result()
        except Exception:  # noqa: BLE001 - reported by run_async
            self.refresh()
            return
        if isinstance(result, dict) and result.get("ok"):
            show_toast(
                self,
                f"Peer service restarted on port {result.get('port')}",
                "green",
            )
            window = self.window()
            refresh = getattr(window, "_refresh_shell", None)
            if callable(refresh):
                refresh()
        elif isinstance(result, dict):
            show_toast(self, f"Recovery failed: {result.get('error')}", "red")
        self.refresh()


class BrainCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._activity = 0.42
        self.setMinimumHeight(320)

    def set_activity(self, value: float) -> None:
        self._activity = max(0.0, min(1.0, value))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#080D19"))
        width, height = self.width(), self.height()
        center = QPointF(width / 2, height / 2)
        radius = min(width, height) * 0.3

        painter.setPen(QPen(QColor(255, 255, 255, 10), 1))
        for x in range(0, width, 30):
            for y in range(0, height, 30):
                painter.drawPoint(x, y)

        for ring in (0.62, 0.9, 1.18):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(139, 92, 246, 26), 1))
            painter.drawEllipse(center, radius * ring, radius * ring)

        nodes = 9
        points = []
        for index in range(nodes):
            angle = -math.pi / 2 + index * (2 * math.pi / nodes)
            distance = radius * (1.02 if index % 2 == 0 else 0.78)
            point = QPointF(
                center.x() + distance * math.cos(angle),
                center.y() + distance * math.sin(angle),
            )
            points.append(point)
            painter.setPen(QPen(QColor(79, 141, 255, 30), 1))
            gradient = QLinearGradient(center, point)
            gradient.setColorAt(0.0, QColor(79, 141, 255, 90))
            gradient.setColorAt(1.0, QColor(139, 92, 246, 20))
            painter.setPen(QPen(gradient, 1.3))
            painter.drawLine(center, point)

        glow = QColor(theme.P.violet)
        glow.setAlpha(46)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(center, radius * 0.78, radius * 0.78)
        gradient = QLinearGradient(
            QPointF(center.x() - radius, center.y() - radius),
            QPointF(center.x() + radius, center.y() + radius),
        )
        gradient.setColorAt(0.0, QColor("#4F8DFF"))
        gradient.setColorAt(1.0, QColor("#8B5CF6"))
        painter.setBrush(gradient)
        painter.drawEllipse(center, radius * 0.42, radius * 0.42)

        # Brain-like folds.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 58), 1.6))
        painter.drawArc(
            QRectF(center.x() - radius * 0.3, center.y() - radius * 0.28, radius * 0.3, radius * 0.52),
            40 * 16, 280 * 16,
        )
        painter.drawArc(
            QRectF(center.x(), center.y() - radius * 0.28, radius * 0.3, radius * 0.52),
            220 * 16, 280 * 16,
        )
        painter.setPen(QPen(QColor(255, 255, 255, 34), 1.2))
        painter.drawLine(
            QPointF(center.x(), center.y() - radius * 0.26),
            QPointF(center.x(), center.y() + radius * 0.26),
        )

        for index, point in enumerate(points):
            pulse = 0.5 + 0.5 * math.sin(time.time() * 1.4 + index)
            color = QColor(theme.P.cyan if index % 3 == 0 else theme.P.violet)
            halo = QColor(color)
            halo.setAlpha(int(30 + 40 * pulse))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(point, 12, 12)
            painter.setBrush(color)
            painter.drawEllipse(point, 4.2, 4.2)

        font = QFont()
        font.setBold(True)
        font.setPointSize(8)
        painter.setFont(font)
        painter.setPen(QColor(theme.P.text))
        painter.drawText(
            QRectF(center.x() - 120, center.y() + radius * 0.52, 240, 18),
            int(Qt.AlignmentFlag.AlignHCenter),
            "LOCAL RULE ENGINE",
        )
        font.setPointSize(7)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(theme.P.text_dim))
        painter.drawText(
            QRectF(center.x() - 140, center.y() + radius * 0.52 + 17, 280, 16),
            int(Qt.AlignmentFlag.AlignHCenter),
            "No cloud model · no telemetry",
        )
        painter.end()


class BrainPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "PYRAVUE Brain",
            "A transparent local decision layer. Every recommendation below is computed from "
            "your own database with simple rules — not a cloud AI.",
        )
        self.setObjectName("BrainPage")
        self.add_action(badge("Local processing only", "violet"))

        hero = Card(glass=True)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(18, 16, 18, 16)
        hero_layout.setSpacing(16)
        self.canvas = BrainCanvas()
        self.canvas.setFixedWidth(430)
        hero_layout.addWidget(self.canvas)
        text = QVBoxLayout()
        text.setSpacing(8)
        text.addWidget(label("Brain status", "dim"))
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        status_row.addWidget(StatusDot("green"))
        status_row.addWidget(label("Rule engine ready", "h2"))
        status_row.addStretch(1)
        text.addLayout(status_row)
        text.addWidget(
            label(
                "PYRAVUE analyses catalogued metadata, file hashes, trust state and transfer "
                "records on this computer. It cannot call external models and does not send "
                "library contents anywhere.",
                "muted",
                wrap=True,
            )
        )
        self.status_badge = badge("Idle · no background job", "gray")
        text.addWidget(self.status_badge)
        text.addStretch(1)
        hero_layout.addLayout(text, 1)
        self.add(hero)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(SectionHeader("Recommendations", "Deterministic suggestions with reasons."))
        self.reco_layout = QVBoxLayout()
        self.reco_layout.setSpacing(9)
        left.addLayout(self.reco_layout)
        left.addWidget(SectionHeader("Video intelligence", "Computed from the local catalogue."))
        self.video_layout = QVBoxLayout()
        self.video_layout.setSpacing(9)
        left.addLayout(self.video_layout)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(SectionHeader("Network intelligence", "Trust and reachability, not prediction."))
        self.net_layout = QVBoxLayout()
        self.net_layout.setSpacing(9)
        right.addLayout(self.net_layout)
        right.addWidget(SectionHeader("Decision history", "Recent rule outcomes from the database."))
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(8)
        right.addLayout(self.history_layout)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(400)
        columns.addWidget(right_wrap)
        self.add_layout(columns, 1)

        privacy = Card()
        privacy_layout = QVBoxLayout(privacy)
        privacy_layout.setContentsMargins(18, 16, 18, 16)
        privacy_layout.setSpacing(10)
        privacy_layout.addWidget(label("Privacy & intelligence preferences", "h2"))
        privacy_layout.addWidget(
            label(
                "These toggles control local conveniences only. Turning them off never "
                "disables transfers, pairing, or integrity verification.",
                "muted",
                wrap=True,
            )
        )
        self.local_toggle = ToggleSwitch()
        self.auto_toggle = ToggleSwitch()
        self._add_toggle(privacy_layout, "Local library analysis", "Reads metadata and hashes on this computer.", self.local_toggle)
        self._add_toggle(privacy_layout, "Automatic recommendations", "Shows rule-based suggestions on dashboards.", self.auto_toggle)
        self.add(privacy)
        self.add_stretch()

        self.local_toggle.setChecked(bool(load_preference(manager.config, "brain_local", True)))
        self.auto_toggle.setChecked(bool(load_preference(manager.config, "brain_auto", True)))
        self.local_toggle.toggled.connect(
            lambda value: save_preference(manager.config, "brain_local", bool(value))
        )
        self.auto_toggle.toggled.connect(
            lambda value: save_preference(manager.config, "brain_auto", bool(value))
        )

        self.refresh()

    def _add_toggle(self, layout: QVBoxLayout, title: str, body: str, switch: ToggleSwitch) -> None:
        row = QHBoxLayout()
        row.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(title, "body"))
        text.addWidget(label(body, "dim", wrap=True))
        row.addLayout(text, 1)
        row.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)

    def refresh(self) -> None:
        videos = self.manager.library.list_videos()
        approved = self.manager.trust.list_approved()
        peers = self.manager.peers()
        transfers = self.manager.transfer_history(limit=200)

        shareable = [video for video in videos if video.get("shareable")]
        private = [video for video in videos if not video.get("shareable")]
        missing = [
            video for video in videos if not os.path.isfile(str(video.get("path") or ""))
        ]
        hashes: dict[str, list[dict]] = {}
        for video in videos:
            digest = str(video.get("sha256") or "")
            if digest:
                hashes.setdefault(digest, []).append(video)
        duplicates = {digest: items for digest, items in hashes.items() if len(items) > 1}
        unhashed = [video for video in videos if not video.get("sha256")]
        no_address = [row for row in approved if not row.get("host") or not row.get("port")]
        failed = [t for t in transfers if t.get("status") in {"failed", "integrity_failed"}]

        activity = min(1.0, (len(peers) + len(approved)) / 6)
        self.canvas.set_activity(activity)
        if transfers or peers:
            self.status_badge.setText("ACTIVE · READING LOCAL STATE")
            self.status_badge.setProperty("tone", "green")
        else:
            self.status_badge.setText("IDLE · NO BACKGROUND JOB")
            self.status_badge.setProperty("tone", "gray")
        theme.repolish(self.status_badge)

        self._render_recommendations(
            len(videos), len(private), len(missing), len(duplicates), len(no_address), len(failed)
        )
        self._render_video(videos, shareable, missing, duplicates, unhashed)
        self._render_network(approved, peers, no_address, transfers)
        self._render_history(transfers, approved, failed)

    def _render_recommendations(
        self,
        total: int,
        private: int,
        missing: int,
        duplicates: int,
        no_address: int,
        failed: int,
    ) -> None:
        while self.reco_layout.count():
            item = self.reco_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        recommendations: list[tuple[str, str, str, str]] = []
        if total == 0:
            recommendations.append(
                ("plus", "Add your first videos", "The library is empty, so there is nothing to analyse yet.", "blue")
            )
        if missing:
            recommendations.append(
                ("info", f"{missing} file(s) missing from disk", "Re-import or remove these entries so peers are not offered unavailable files.", "amber")
            )
        if duplicates:
            recommendations.append(
                ("copy", f"{duplicates} duplicate group(s) by SHA-256", "Identical content is catalogued more than once; keep one copy if space matters.", "violet")
            )
        if private:
            recommendations.append(
                ("shield", f"{private} private title(s)", "They remain invisible to peers. Mark shareable only if you own the rights.", "gray")
            )
        if no_address:
            recommendations.append(
                ("wifi", f"{no_address} trusted device(s) without an address", "Reconnect them so Remote Libraries can reach them.", "amber")
            )
        if failed:
            recommendations.append(
                ("shield-off", f"{failed} failed or mismatched transfer(s)", "Review the transfer evidence; mismatches are quarantined, never published.", "red")
            )
        if not recommendations:
            recommendations.append(
                ("check", "Library looks consistent", "No missing files, duplicates or failed integrity checks were found.", "green")
            )
        tone_colors = {
            "blue": theme.P.primary,
            "green": theme.P.green,
            "amber": theme.P.amber,
            "red": theme.P.red,
            "violet": theme.P.violet,
            "gray": theme.P.text_dim,
        }
        for icon, title, body, tone in recommendations:
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(13, 11, 13, 11)
            layout.setSpacing(11)
            layout.addWidget(IconTile(icon, color=tone_colors.get(tone, theme.P.primary), size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(title, "h3"))
            text.addWidget(label(body, "muted", wrap=True))
            layout.addLayout(text, 1)
            self.reco_layout.addWidget(card)

    def _render_video(self, videos, shareable, missing, duplicates, unhashed) -> None:
        while self.video_layout.count():
            item = self.video_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = [
            ("Titles analysed", str(len(videos)), "blue"),
            ("Shareable", str(len(shareable)), "green"),
            ("Missing files", str(len(missing)), "red" if missing else "gray"),
            ("Duplicate groups", str(len(duplicates)), "amber" if duplicates else "gray"),
            ("Awaiting hash", str(len(unhashed)), "amber" if unhashed else "gray"),
        ]
        for caption, value, tone in rows:
            row = QHBoxLayout()
            row.setSpacing(9)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(caption, "muted"))
            row.addStretch(1)
            row.addWidget(label(value, "body"))
            self.video_layout.addLayout(row)
        for digest, items in list(duplicates.items())[:3]:
            self.video_layout.addWidget(
                label(
                    f"Duplicate {short_hash(digest)}: "
                    + ", ".join(str(item.get("title") or "untitled") for item in items[:3]),
                    "dim",
                    wrap=True,
                )
            )

    def _render_network(self, approved, peers, no_address, transfers) -> None:
        while self.net_layout.count():
            item = self.net_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        peer_ids = {peer.device_id for peer in peers}
        reachable = sum(1 for row in approved if row["device_id"] in peer_ids)
        rows = [
            ("Trusted devices", str(len(approved)), "green"),
            ("Currently discovered", str(len(peers)), "blue"),
            ("Trusted & discovered", str(reachable), "green" if reachable else "gray"),
            ("Without stored address", str(len(no_address)), "amber" if no_address else "gray"),
            ("Transfer evidence", str(len(transfers)), "violet"),
        ]
        for caption, value, tone in rows:
            row = QHBoxLayout()
            row.setSpacing(9)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(caption, "muted"))
            row.addStretch(1)
            row.addWidget(label(value, "body"))
            self.net_layout.addLayout(row)
        self.net_layout.addWidget(
            label(
                "Smart Source Switching ranks only the peers that actually answered, using "
                "measured round-trip time. Open Transfers → Compare sources to run it; no "
                "unmeasured device is ever shown as the fastest.",
                "dim",
                wrap=True,
            )
        )

    def _render_history(self, transfers, approved, failed) -> None:
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not transfers and not approved:
            self.history_layout.addWidget(label("No decisions recorded yet.", "muted"))
            return
        shown = 0
        for transfer in transfers[:4]:
            status = str(transfer.get("status") or "")
            if status == "completed":
                decision = "Accepted a verified transfer"
                tone = "green"
            elif status in {"failed", "integrity_failed"}:
                decision = "Rejected a transfer after verification"
                tone = "red"
            elif status == "interrupted":
                decision = "Paused a transfer; resume retained"
                tone = "amber"
            else:
                decision = "Transfer in progress"
                tone = "blue"
            self.history_layout.addWidget(
                self._history_row(decision, str(transfer.get("filename") or "transfer"), tone)
            )
            shown += 1
        for row_data in approved[:2]:
            self.history_layout.addWidget(
                self._history_row(
                    "Device approved by local user",
                    str(row_data.get("device_name") or row_data["device_id"]),
                    "green",
                )
            )
            shown += 1
        if not shown:
            self.history_layout.addWidget(label("No decisions recorded yet.", "muted"))

    def _history_row(self, title: str, detail: str, tone: str) -> Card:
        card = Card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(9)
        layout.addWidget(StatusDot(tone))
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(label(title, "body"))
        text.addWidget(label(detail, "dim"))
        layout.addLayout(text, 1)
        return card

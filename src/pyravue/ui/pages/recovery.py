"""Offline-first controls, network auto-recovery, and audit history."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import run_async, show_toast
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    LoadingState,
    SectionHeader,
    StatusDot,
    ToggleSwitch,
    badge,
    label,
)
from .base import Page


class ActivityRecoveryPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Activity & Recovery",
            "Restart this device's peer service, review the offline queue, and inspect the "
            "local decision log.",
        )
        self.setObjectName("ActivityRecoveryPage")
        self._recovering = False

        self.add_action(badge("Local actions only", "amber"))

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(
            SectionHeader(
                "Network auto-recovery",
                "Recovery restarts this computer's local peer service and discovery. It does "
                "not reboot routers, change firewall rules, or claim to repair the LAN.",
            )
        )
        self.recovery_card = Card()
        recovery_layout = QVBoxLayout(self.recovery_card)
        recovery_layout.setContentsMargins(18, 17, 18, 17)
        recovery_layout.setSpacing(11)

        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(StatusDot("green"))
        self.status_label = label("Checking peer service…", "h3")
        top.addWidget(self.status_label, 1)
        self.status_badge = badge("Checking", "gray")
        top.addWidget(self.status_badge)
        recovery_layout.addLayout(top)

        self.status_detail = label("—", "muted", wrap=True)
        recovery_layout.addWidget(self.status_detail)

        toggle_row = QWidget()
        toggle_layout = QHBoxLayout(toggle_row)
        toggle_layout.setContentsMargins(0, 0, 0, 0)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label("Automatic recovery preference", "body"))
        text.addWidget(
            label(
                "Saved locally. It is a preference for manual retry flows; PYRAVUE does not "
                "restart in the background without your action.",
                "dim",
                wrap=True,
            )
        )
        toggle_layout.addLayout(text, 1)
        self.auto_recovery = ToggleSwitch()
        self.auto_recovery.setChecked(manager.offline.auto_recovery())
        self.auto_recovery.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_recovery.toggled.connect(self._set_auto_recovery)
        toggle_layout.addWidget(self.auto_recovery)
        recovery_layout.addWidget(toggle_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.recover_button = QPushButton("Run recovery")
        self.recover_button.setProperty("variant", "primary")
        self.recover_button.setIcon(theme.icon("refresh", "#FFFFFF", 15))
        self.recover_button.clicked.connect(self._recover)
        actions.addWidget(self.recover_button)
        refresh = QPushButton("Refresh status")
        refresh.setProperty("variant", "outline")
        refresh.clicked.connect(self.refresh)
        actions.addWidget(refresh)
        actions.addStretch(1)
        recovery_layout.addLayout(actions)

        self.recovery_loading = LoadingState(
            "Restarting the peer service…",
            "Closing stale clients, stopping discovery, and binding the LAN interface again.",
            compact=True,
        )
        self.recovery_loading.setVisible(False)
        recovery_layout.addWidget(self.recovery_loading)
        left.addWidget(self.recovery_card)

        left.addWidget(
            SectionHeader(
                "Offline-first mode",
                "Local playback, the library, subtitles and integrity scans keep working "
                "without a network.",
            )
        )
        offline_card = Card()
        offline_layout = QVBoxLayout(offline_card)
        offline_layout.setContentsMargins(18, 17, 18, 17)
        offline_layout.setSpacing(10)
        offline_top = QHBoxLayout()
        offline_text = QVBoxLayout()
        offline_text.setSpacing(1)
        offline_text.addWidget(label("Block remote actions", "h3"))
        offline_text.addWidget(
            label(
                "Remote libraries, source comparison, and new downloads are refused while "
                "this is on. Queued download requests can be processed after turning it off.",
                "muted",
                wrap=True,
            )
        )
        offline_top.addLayout(offline_text, 1)
        self.offline_switch = ToggleSwitch()
        self.offline_switch.setChecked(manager.offline.enabled())
        self.offline_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.offline_switch.toggled.connect(self._set_offline)
        offline_top.addWidget(self.offline_switch)
        offline_layout.addLayout(offline_top)
        self.offline_badge = badge("ONLINE", "green")
        offline_layout.addWidget(self.offline_badge)
        left.addWidget(offline_card)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(
            SectionHeader(
                "Offline queue",
                "Only actions you explicitly queued appear here.",
            )
        )
        self.queue_card = Card()
        queue_layout = QVBoxLayout(self.queue_card)
        queue_layout.setContentsMargins(18, 17, 18, 17)
        queue_layout.setSpacing(9)
        queue_top = QHBoxLayout()
        self.queue_summary = label("No queued actions", "h3")
        queue_top.addWidget(self.queue_summary, 1)
        self.queue_badge = badge("0", "gray")
        queue_top.addWidget(self.queue_badge)
        queue_layout.addLayout(queue_top)
        self.queue_layout = QVBoxLayout()
        self.queue_layout.setSpacing(7)
        queue_layout.addLayout(self.queue_layout)
        queue_actions = QHBoxLayout()
        queue_actions.setSpacing(8)
        self.process_button = QPushButton("Process queue")
        self.process_button.setProperty("variant", "primary")
        self.process_button.clicked.connect(self._process_queue)
        queue_actions.addWidget(self.process_button)
        clear = QPushButton("Clear completed")
        clear.setProperty("variant", "outline")
        clear.clicked.connect(self._clear_completed)
        queue_actions.addWidget(clear)
        queue_actions.addStretch(1)
        queue_layout.addLayout(queue_actions)
        right.addWidget(self.queue_card)

        right.addWidget(
            SectionHeader(
                "Decision history",
                "The Brain and recovery views read the same append-only local audit log.",
            )
        )
        self.audit_layout = QVBoxLayout()
        self.audit_layout.setSpacing(7)
        right.addLayout(self.audit_layout)
        self.audit_empty = EmptyState(
            "activity",
            "No recorded decisions",
            "Pair a device, queue a download or run a scan to create real history.",
            compact=True,
        )
        right.addWidget(self.audit_empty)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(460)
        columns.addWidget(right_wrap)
        self.add_layout(columns, 1)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def refresh(self) -> None:
        started = self.manager.started
        self.status_label.setText(
            "Peer service online" if started else "Peer service stopped"
        )
        self.status_badge.setText("ONLINE" if started else "OFFLINE")
        self.status_badge.setProperty("tone", "green" if started else "red")
        theme.repolish(self.status_badge)
        if started:
            address = self.manager.server.advertise_host or self.manager.bind_host
            self.status_detail.setText(
                f"Listening on {address}:{self.manager.port} · discovery "
                f"{'active' if self.manager.discovery else 'disabled/unavailable'} · "
                f"{len(self.manager.trust.list_approved())} trusted device(s)"
            )
        else:
            self.status_detail.setText(
                self.manager.last_error
                or "The peer service is stopped. Run recovery to bind the local interface again."
            )
        self.offline_switch.blockSignals(True)
        self.offline_switch.setChecked(self.manager.offline.enabled())
        self.offline_switch.blockSignals(False)
        self.auto_recovery.blockSignals(True)
        self.auto_recovery.setChecked(self.manager.offline.auto_recovery())
        self.auto_recovery.blockSignals(False)
        offline = self.manager.offline.enabled()
        self.offline_badge.setText("OFFLINE-FIRST ON" if offline else "ONLINE")
        self.offline_badge.setProperty("tone", "amber" if offline else "green")
        theme.repolish(self.offline_badge)
        self.process_button.setEnabled(not offline)
        self._render_queue()
        self._render_audit()

    def _recover(self) -> None:
        if self._recovering:
            return
        self._recovering = True
        self.recover_button.setEnabled(False)
        self.recovery_loading.setVisible(True)
        self.status_label.setText("Recovery in progress…")
        self.status_badge.setText("WORKING")
        self.status_badge.setProperty("tone", "amber")
        theme.repolish(self.status_badge)

        def failed(exc: Exception) -> None:
            self._recovering = False
            self.recover_button.setEnabled(True)
            self.recovery_loading.setVisible(False)
            show_toast(self, f"Recovery failed: {exc}", "red")
            self.refresh()

        async def job():
            return await self.manager.recover_network()

        task = run_async(job(), on_error=failed)
        if task is None:
            self._recovering = False
            self.recover_button.setEnabled(True)
            self.recovery_loading.setVisible(False)
            show_toast(self, "Recovery needs the application event loop", "amber")
            return
        task.add_done_callback(self._recovery_finished)

    def _recovery_finished(self, finished) -> None:
        self._recovering = False
        self.recover_button.setEnabled(True)
        self.recovery_loading.setVisible(False)
        try:
            result = finished.result()
        except Exception:  # noqa: BLE001 - handled by run_async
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

    def _set_auto_recovery(self, checked: bool) -> None:
        self.manager.offline.set_auto_recovery(checked)
        show_toast(
            self,
            "Automatic recovery preference saved"
            if checked
            else "Automatic recovery preference disabled",
            "gray",
        )

    def _set_offline(self, checked: bool) -> None:
        self.manager.offline.set_enabled(checked)
        self.manager.audit.record(
            "offline",
            "Offline-first mode changed",
            "enabled" if checked else "disabled",
            "info",
        )
        window = self.window()
        banner_refresh = getattr(window, "_refresh_offline_banner", None)
        if callable(banner_refresh):
            banner_refresh()
        shell_refresh = getattr(window, "_refresh_shell", None)
        if callable(shell_refresh):
            shell_refresh()
        show_toast(
            self,
            "Offline-first mode is ON — remote actions are blocked"
            if checked
            else "Offline-first mode is OFF — LAN actions are available",
            "amber" if checked else "green",
        )
        self.refresh()

    def _render_queue(self) -> None:
        while self.queue_layout.count():
            item = self.queue_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            items = self.manager.offline.list_queue()
        except Exception:  # noqa: BLE001
            items = []
        counts: dict[str, int] = {}
        for item in items:
            counts[str(item.get("status") or "queued")] = counts.get(
                str(item.get("status") or "queued"), 0
            ) + 1
        queued = counts.get("queued", 0)
        self.queue_summary.setText(
            "No queued actions"
            if not items
            else f"{queued} queued · {counts.get('done', 0)} done · "
            f"{counts.get('failed', 0)} failed"
        )
        self.queue_badge.setText(str(queued))
        self.queue_badge.setProperty("tone", "amber" if queued else "gray")
        theme.repolish(self.queue_badge)
        if not items:
            self.queue_layout.addWidget(
                label("Downloads queued while offline will appear here.", "muted", wrap=True)
            )
            return
        for item in items[:8]:
            payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
            video = payload.get("video") if isinstance(payload.get("video"), dict) else {}
            name = str(video.get("title") or video.get("filename") or item.get("kind") or "Action")
            status = str(item.get("status") or "queued")
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(StatusDot({"done": "green", "failed": "red"}.get(status, "amber")))
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(name, "body"))
            text.addWidget(
                label(
                    f"{str(item.get('kind') or '').title()} · {status}"
                    + (
                        f" · {item.get('error_message')}"
                        if item.get("error_message")
                        else ""
                    ),
                    "dim",
                )
            )
            row.addLayout(text, 1)
            row.addWidget(
                badge(
                    status,
                    {"done": "green", "failed": "red"}.get(status, "amber"),
                )
            )
            holder = QWidget()
            holder.setLayout(row)
            self.queue_layout.addWidget(holder)

    def _process_queue(self) -> None:
        if self.manager.offline.enabled():
            show_toast(self, "Turn off offline-first mode first", "amber")
            return
        self.process_button.setEnabled(False)
        show_toast(self, "Processing queued downloads…", "blue")

        def failed(exc: Exception) -> None:
            self.process_button.setEnabled(True)
            show_toast(self, f"Queue processing failed: {exc}", "red")
            self.refresh()

        async def job():
            return await self.manager.process_offline_queue()

        task = run_async(job(), on_error=failed)
        if task is None:
            self.process_button.setEnabled(True)
            show_toast(self, "Queue processing needs the application event loop", "amber")
            return
        task.add_done_callback(self._queue_finished)

    def _queue_finished(self, finished) -> None:
        self.process_button.setEnabled(not self.manager.offline.enabled())
        try:
            result = finished.result()
        except Exception:  # noqa: BLE001
            self.refresh()
            return
        if isinstance(result, dict):
            show_toast(
                self,
                f"Queue processed: {result.get('completed', 0)} completed, "
                f"{result.get('failed', 0)} failed",
                "green" if not result.get("failed") else "amber",
            )
        self.refresh()

    def _clear_completed(self) -> None:
        try:
            removed = self.manager.offline.clear("done")
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Could not clear queue: {exc}", "red")
            return
        show_toast(self, f"Removed {removed} completed queue item(s)", "gray")
        self.refresh()

    def _render_audit(self) -> None:
        while self.audit_layout.count():
            item = self.audit_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            rows = self.manager.audit.list_recent(limit=14)
        except Exception:  # noqa: BLE001
            rows = []
        self.audit_empty.setVisible(not rows)
        for row in rows:
            severity = str(row.get("severity") or "info")
            tone = {
                "success": "green",
                "warning": "amber",
                "error": "red",
            }.get(severity, "blue")
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(11, 8, 11, 8)
            layout.setSpacing(9)
            layout.addWidget(StatusDot(tone))
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(str(row.get("action") or "Event"), "body"))
            detail = str(row.get("detail") or "")
            if detail:
                text.addWidget(label(detail, "dim", wrap=True))
            text.addWidget(
                label(
                    f"{str(row.get('category') or 'general').upper()} · "
                    f"{row.get('created_at') or ''}",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            self.audit_layout.addWidget(card)

"""Explicit per-device permission scopes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...core.permissions import (
    BROWSE,
    DOWNLOAD,
    REMOTE_PLAY,
    SCOPE_DESCRIPTIONS,
    SCOPE_LABELS,
    SCOPES,
)
from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    SectionHeader,
    ToggleSwitch,
    badge,
    label,
)
from .base import Page


class DevicePermissionsPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Device Permissions",
            "A paired device is not automatically allowed to do everything. Choose which "
            "scopes each trusted computer may use.",
        )
        self.setObjectName("DevicePermissionsPage")

        self.add_action(badge("Paired + scoped", "violet"))

        managed = QPushButton("Manage devices")
        managed.setProperty("variant", "outline")
        managed.setIcon(theme.icon("devices", theme.P.text_muted, 15))
        managed.clicked.connect(lambda: self._go("devices"))
        self.add_action(managed)

        refresh = QPushButton("Refresh")
        refresh.setProperty("variant", "outline")
        refresh.clicked.connect(self.refresh)
        self.add_action(refresh)

        info = Card(glass=True)
        info_layout = QHBoxLayout(info)
        info_layout.setContentsMargins(20, 17, 20, 17)
        info_layout.setSpacing(14)
        info_layout.addWidget(IconTile("lock", color=theme.P.primary, size=48))
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("Permissions are enforced by the peer server", "h2"))
        text.addWidget(
            label(
                "The server checks the authenticated device ID against these scopes before "
                "listing the library or serving a file. Safe defaults preserve existing "
                "pairings: browse and download are allowed until you change them.",
                "muted",
                wrap=True,
            )
        )
        text.addWidget(
            label(
                "Remote playback control is reserved for a later stage. Its switch is "
                "disabled and no remote-control API is exposed.",
                "dim",
                wrap=True,
            )
        )
        info_layout.addLayout(text, 1)
        self.add(info)

        header = SectionHeader(
            "Trusted devices",
            "Changes apply immediately to new requests. Active requests are not retroactively cancelled.",
        )
        self.add(header)

        self.device_layout = QVBoxLayout()
        self.device_layout.setSpacing(12)
        self.add_layout(self.device_layout)

        self.empty_holder = EmptyState(
            "shield",
            "No trusted devices",
            "Pair another PYRAVUE computer first. Permissions only apply after the device "
            "has been explicitly approved with a PIN.",
            action_text="Nearby devices",
            on_action=lambda: self._go("devices"),
            tone=theme.P.violet,
        )
        self.add(self.empty_holder)
        self.add_stretch()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def refresh(self) -> None:
        while self.device_layout.count():
            item = self.device_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.manager.trust.list_approved()
        self.empty_holder.setVisible(not rows)
        for row in rows:
            self.device_layout.addWidget(self._device_card(row))

    def _device_card(self, row: dict) -> Card:
        device_id = str(row.get("device_id") or "")
        values = self.manager.permission_for(device_id)
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(17, 15, 17, 15)
        layout.setSpacing(11)

        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(IconTile("monitor", color=theme.P.violet, size=38))
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(str(row.get("device_name") or device_id), "h3"))
        address = f"{row.get('host') or 'unknown'}:{row.get('port') or '—'}"
        text.addWidget(label(f"{address} · {device_id}", "dim"))
        top.addLayout(text, 1)
        enabled = sum(1 for scope in SCOPES if values.get(scope))
        top.addWidget(badge(f"{enabled} scope(s) enabled", "green" if enabled else "gray"))
        layout.addLayout(top)

        for scope in SCOPES:
            if scope == REMOTE_PLAY:
                continue
            row_widget = QWidget()
            row_layout = QHBoxLayout(row_widget)
            row_layout.setContentsMargins(0, 2, 0, 2)
            row_layout.setSpacing(12)
            scope_text = QVBoxLayout()
            scope_text.setSpacing(1)
            scope_text.addWidget(label(SCOPE_LABELS[scope], "body"))
            scope_text.addWidget(label(SCOPE_DESCRIPTIONS[scope], "dim", wrap=True))
            row_layout.addLayout(scope_text, 1)
            switch = ToggleSwitch()
            switch.setChecked(bool(values.get(scope)))
            switch.setCursor(Qt.CursorShape.PointingHandCursor)
            switch.toggled.connect(
                lambda checked, device=device_id, name=scope: self._set(device, name, checked)
            )
            row_layout.addWidget(switch)
            layout.addWidget(row_widget)

        roadmap_row = QWidget()
        roadmap_layout = QHBoxLayout(roadmap_row)
        roadmap_layout.setContentsMargins(0, 2, 0, 2)
        roadmap_layout.setSpacing(12)
        roadmap_text = QVBoxLayout()
        roadmap_text.setSpacing(1)
        roadmap_text.addWidget(label(SCOPE_LABELS[REMOTE_PLAY], "body"))
        roadmap_text.addWidget(label(SCOPE_DESCRIPTIONS[REMOTE_PLAY], "dim", wrap=True))
        roadmap_layout.addLayout(roadmap_text, 1)
        roadmap_layout.addWidget(badge("Roadmap", "amber"))
        layout.addWidget(roadmap_row)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        devices = QPushButton("Open device management")
        devices.setProperty("variant", "ghost")
        devices.clicked.connect(lambda: self._go("devices"))
        actions.addWidget(devices)
        actions.addStretch(1)
        layout.addLayout(actions)
        return card

    def _set(self, device_id: str, scope: str, allowed: bool) -> None:
        try:
            self.manager.set_permission(device_id, scope, allowed)
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Could not update permission: {exc}", "red")
            self.refresh()
            return
        show_toast(
            self,
            f"{SCOPE_LABELS.get(scope, scope)} {'enabled' if allowed else 'disabled'}",
            "green" if allowed else "gray",
        )
        self.refresh()

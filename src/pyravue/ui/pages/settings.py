"""Unified settings workspace with persisted local preferences."""

from __future__ import annotations

import os
import shutil
import time
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..user_state import load_preference, save_preference
from ..widgets import (
    Card,
    IconTile,
    SectionHeader,
    SegmentedControl,
    StatusDot,
    StorageBar,
    ToggleSwitch,
    badge,
    divider,
    format_bytes,
    hbox,
    label,
    open_folder,
    vbox,
)
from .base import Page


CATEGORIES = [
    ("General", "settings"),
    ("Appearance", "sparkle"),
    ("Account", "user"),
    ("Library", "film"),
    ("Playback", "play"),
    ("Subtitles", "list"),
    ("Network", "network"),
    ("Offline & Recovery", "refresh"),
    ("Trusted Devices", "shield"),
    ("Storage", "storage"),
    ("Privacy & Security", "lock"),
    ("Notifications", "bell"),
    ("About PYRAVUE", "info"),
]


class SettingsPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Settings",
            "Configure this installation. Network changes are applied on the next launch.",
            scroll=False,
        )
        self.setObjectName("SettingsPage")
        self._toggles: list[ToggleSwitch] = []

        body = QHBoxLayout()
        body.setSpacing(18)
        self.categories = QListWidget()
        self.categories.setFixedWidth(216)
        self.categories.setStyleSheet(
            "QListWidget { background: #0A1120; border: 1px solid #1C2946; border-radius: 14px;"
            " padding: 6px; }"
            "QListWidget::item { padding: 10px 12px; border-radius: 9px; color: #8D9BB5; }"
            "QListWidget::item:hover { background: #111A2C; color: #E9EFFB; }"
            "QListWidget::item:selected { background: #16213A; color: #FFFFFF; }"
        )
        for name, icon_name in CATEGORIES:
            item = QListWidgetItem(theme.icon(icon_name, theme.P.text_muted, 17), name)
            item.setSizeHint(QSize(0, 42))
            self.categories.addItem(item)
        self.categories.currentRowChanged.connect(self._on_category)
        body.addWidget(self.categories)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        self.add_layout(body, 1)

        self._build_general()
        self._build_appearance()
        self._build_account()
        self._build_library()
        self._build_playback()
        self._build_subtitles()
        self._build_network()
        self._build_offline()
        self._build_trusted()
        self._build_storage()
        self._build_privacy()
        self._build_notifications()
        self._build_about()
        self.categories.setCurrentRow(0)

    # ------------------------------------------------------------------
    def _panel(self, title: str, subtitle: str) -> tuple[QVBoxLayout, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 2, 10, 12)
        layout.setSpacing(16)
        layout.addWidget(SectionHeader(title, subtitle))
        scroll.setWidget(container)
        self.stack.addWidget(scroll)
        return layout, layout

    def _row(self, title: str, body: str, control: QWidget) -> QWidget:
        card = Card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(14)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(title, "body"))
        text.addWidget(label(body, "dim", wrap=True))
        layout.addLayout(text, 1)
        layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        return card

    def _save_button(self, callback: Callable[[], None], text: str = "Save changes") -> QPushButton:
        button = QPushButton(text)
        button.setProperty("variant", "primary")
        button.clicked.connect(callback)
        return button

    # ------------------------------------------------------------------
    def _build_general(self) -> None:
        layout, _ = self._panel("General", "Identity of this installation on your local network.")
        self.device_name_input = QLineEdit(self.manager.config.device_name())
        self.device_name_input.setMinimumWidth(260)
        layout.addWidget(
            self._row(
                "Device name",
                "Shown to paired computers and in the discovery list.",
                self.device_name_input,
            )
        )
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self._save_button(self._save_device_name))
        layout.addLayout(row)

        info = Card()
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(17, 15, 17, 15)
        info_layout.setSpacing(8)
        info_layout.addWidget(label("Installation", "h3"))
        info_layout.addWidget(label(f"PYRAVUE {theme.VERSION} · {theme.STAGE}", "muted"))
        info_layout.addWidget(
            label(
                "This application is offline-first. Accounts, library metadata, trusted "
                "devices and transfer history are stored in a local SQLite database.",
                "muted",
                wrap=True,
            )
        )
        info_layout.addWidget(
            label(f"Data directory: {self.manager.database.db_path}", "mono", selectable=True, wrap=True)
        )
        layout.addWidget(info)
        layout.addStretch(1)

    def _save_device_name(self) -> None:
        name = self.device_name_input.text().strip()
        if not name:
            show_toast(self, "Device name cannot be empty", "amber")
            return
        self.manager.config.set_setting("device_name", name)
        self.manager.device_name = name
        if getattr(self.manager.server, "device_name", None) is not None:
            try:
                self.manager.server.device_name = name
            except Exception:  # noqa: BLE001
                pass
        show_toast(self, "Device name saved (mDNS update applies on restart)", "green")

    def _build_appearance(self) -> None:
        layout, _ = self._panel("Appearance", "Accent palette for the entire PYRAVUE interface.")
        self.accent_box = QComboBox()
        self.accent_box.addItems(list(theme.ACCENTS.keys()))
        self.accent_box.setCurrentText(theme.accent_name())
        self.accent_box.setMinimumWidth(200)
        self.accent_box.currentTextChanged.connect(self._apply_accent)
        layout.addWidget(
            self._row(
                "Accent colour",
                "Changes buttons, progress, selection and the network visualisation.",
                self.accent_box,
            )
        )

        preview = Card()
        preview_layout = QVBoxLayout(preview)
        preview_layout.setContentsMargins(17, 15, 17, 15)
        preview_layout.setSpacing(10)
        preview_layout.addWidget(label("Preview", "h3"))
        chips = QHBoxLayout()
        chips.setSpacing(8)
        for tone, name in (
            (theme.P.primary, "Primary"),
            (theme.P.violet, "Violet"),
            (theme.P.green, "Success"),
            (theme.P.amber, "Warning"),
            (theme.P.red, "Danger"),
        ):
            tile = IconTile("sparkle", color=tone, size=34)
            chips.addWidget(tile)
            chips.addWidget(label(name, "dim"))
        chips.addStretch(1)
        preview_layout.addLayout(chips)
        preview_layout.addWidget(
            label(
                "The dark navy base, fine borders and rounded cards stay constant; only "
                "accent-driven controls change.",
                "muted",
                wrap=True,
            )
        )
        layout.addWidget(preview)
        layout.addStretch(1)

    def _apply_accent(self, name: str) -> None:
        theme.set_accent(name)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet())
        show_toast(self, f"Accent set to {name}", "violet")

    def _build_account(self) -> None:
        layout, _ = self._panel("Account", "Local account used to open this desktop application.")
        username = getattr(self.window(), "username", "") or "Not signed in"
        card = Card()
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(17, 15, 17, 15)
        card_layout.setSpacing(13)
        from ..widgets import Avatar

        card_layout.addWidget(Avatar(username or "PYRAVUE"))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(username, "h3"))
        text.addWidget(label("Local account · no cloud sign-in", "muted"))
        card_layout.addLayout(text, 1)
        card_layout.addWidget(badge("Offline", "blue"))
        layout.addWidget(card)
        layout.addWidget(
            self._row(
                "Password storage",
                "Passwords are hashed with PBKDF2-HMAC-SHA256 and 100,000 iterations. "
                "Plaintext passwords are never stored.",
                badge("PBKDF2", "violet"),
            )
        )
        layout.addWidget(
            self._row(
                "Session",
                "Closing PYRAVUE ends the local session. There is no remote account service.",
                badge("Local only", "green"),
            )
        )
        layout.addStretch(1)

    def _build_library(self) -> None:
        layout, _ = self._panel("Library", "Where videos are catalogued and downloaded.")
        self.download_input = QLineEdit(self.manager.config.download_dir())
        self.download_input.setMinimumWidth(300)
        browse = QPushButton("Browse")
        browse.setProperty("variant", "outline")
        browse.clicked.connect(self._pick_download_dir)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.download_input, 1)
        row.addWidget(browse)
        wrap = QWidget()
        wrap.setLayout(row)
        layout.addWidget(
            self._row(
                "Download folder",
                "Incoming videos are written here as .part files, verified, then atomically renamed.",
                wrap,
            )
        )
        layout.addLayout(self._align(self._save_button(self._save_download_dir)))

        layout.addWidget(SectionHeader("Shared folders", "Folders you intend to import from. PYRAVUE still only shares individually marked titles."))
        self.shared_layout = QVBoxLayout()
        self.shared_layout.setSpacing(8)
        layout.addLayout(self.shared_layout)
        add = QPushButton("Add folder")
        add.setProperty("variant", "outline")
        add.setIcon(theme.icon("folder", theme.P.text_muted, 15))
        add.clicked.connect(self._add_shared_folder)
        layout.addLayout(self._align(add))
        self._render_shared_folders()
        layout.addStretch(1)

    def _align(self, widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(widget)
        return row

    def _pick_download_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose download folder", self.manager.config.download_dir()
        )
        if folder:
            self.download_input.setText(folder)

    def _save_download_dir(self) -> None:
        path = self.download_input.text().strip()
        if not path:
            show_toast(self, "Choose a download folder first", "amber")
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            show_toast(self, f"Could not create folder: {exc}", "red")
            return
        self.manager.config.set_setting("download_dir", path)
        show_toast(self, "Download folder saved", "green")

    def _render_shared_folders(self) -> None:
        while self.shared_layout.count():
            item = self.shared_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        folders = self.manager.config.shared_folders()
        if not folders:
            self.shared_layout.addWidget(
                label("No shared folders registered yet.", "muted", wrap=True)
            )
            return
        for folder in folders:
            card = Card()
            row = QHBoxLayout(card)
            row.setContentsMargins(13, 9, 13, 9)
            row.setSpacing(9)
            row.addWidget(IconTile("folder", color=theme.P.amber, size=30))
            row.addWidget(label(folder, "muted", wrap=True), 1)
            exists = os.path.isdir(folder)
            row.addWidget(badge("Available", "green") if exists else badge("Missing", "red"))
            remove = QPushButton("Remove")
            remove.setProperty("variant", "ghost")
            remove.clicked.connect(lambda _=False, f=folder: self._remove_shared_folder(f))
            row.addWidget(remove)
            self.shared_layout.addWidget(card)

    def _add_shared_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add a shared folder", os.path.expanduser("~"))
        if not folder:
            return
        folders = self.manager.config.shared_folders()
        if folder not in folders:
            folders.append(folder)
            self.manager.config.set_shared_folders(folders)
        self._render_shared_folders()
        show_toast(self, "Folder registered", "green")

    def _remove_shared_folder(self, folder: str) -> None:
        folders = [item for item in self.manager.config.shared_folders() if item != folder]
        self.manager.config.set_shared_folders(folders)
        self._render_shared_folders()

    def _build_playback(self) -> None:
        layout, _ = self._panel("Playback", "Defaults applied when a video opens.")
        volume = load_preference(self.manager.config, "volume", 80)
        self.volume_spin = QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setValue(int(volume))
        self.volume_spin.setSuffix(" %")
        layout.addWidget(
            self._row("Default volume", "Used by the in-app player when multimedia support is installed.", self.volume_spin)
        )
        self.resume_toggle = ToggleSwitch()
        self.resume_toggle.setChecked(bool(load_preference(self.manager.config, "remember_resume", True)))
        layout.addWidget(
            self._row(
                "Remember resume points",
                "Writes local progress for Continue Watching. Stored only on this computer.",
                self.resume_toggle,
            )
        )
        layout.addWidget(
            self._row(
                "Playback engine",
                "In-app playback requires PySide6-Addons and system codecs. Without it, "
                "PYRAVUE opens files in your system player.",
                badge("System fallback", "amber"),
            )
        )
        save = self._save_button(self._save_playback)
        layout.addLayout(self._align(save))
        layout.addStretch(1)

    def _save_playback(self) -> None:
        save_preference(self.manager.config, "volume", int(self.volume_spin.value()))
        save_preference(self.manager.config, "remember_resume", bool(self.resume_toggle.isChecked()))
        show_toast(self, "Playback preferences saved", "green")

    def _build_subtitles(self) -> None:
        layout, _ = self._panel(
            "Subtitles",
            "Appearance and timing for SRT/WebVTT files you import from this computer. "
            "PYRAVUE never fetches subtitles from third-party services.",
        )
        self.subtitle_size = QComboBox()
        for text, value in (
            ("Small (16 px)", 16),
            ("Medium (22 px)", 22),
            ("Large (30 px)", 30),
            ("Extra large (40 px)", 40),
        ):
            self.subtitle_size.addItem(text, value)
        saved_size = int(load_preference(self.manager.config, "subtitle_size", 22) or 22)
        for index in range(self.subtitle_size.count()):
            if int(self.subtitle_size.itemData(index)) == saved_size:
                self.subtitle_size.setCurrentIndex(index)
                break
        layout.addWidget(
            self._row(
                "Overlay size",
                "Applied by the cinema player to the subtitle overlay.",
                self.subtitle_size,
            )
        )
        self.subtitle_delay = QSpinBox()
        self.subtitle_delay.setRange(-10000, 10000)
        self.subtitle_delay.setSingleStep(100)
        self.subtitle_delay.setSuffix(" ms")
        self.subtitle_delay.setValue(
            int(load_preference(self.manager.config, "subtitle_delay_ms", 0) or 0)
        )
        layout.addWidget(
            self._row(
                "Default timing delay",
                "Positive values show subtitles later; negative values show them earlier.",
                self.subtitle_delay,
            )
        )
        manager_button = QPushButton("Open subtitle manager")
        manager_button.setProperty("variant", "outline")
        manager_button.clicked.connect(lambda: self._go("subtitles"))
        layout.addWidget(
            self._row(
                "Imported tracks",
                "Import files, preview parsed cues, and remove tracks in the Subtitles page.",
                manager_button,
            )
        )
        layout.addWidget(
            self._row(
                "Subtitle formats",
                "SRT and WebVTT are parsed locally. Files stay where they are; only their "
                "path and metadata are stored.",
                badge("SRT + VTT", "green"),
            )
        )
        layout.addLayout(self._align(self._save_button(self._save_subtitles)))
        layout.addStretch(1)

    def _save_subtitles(self) -> None:
        size = self.subtitle_size.currentData()
        save_preference(
            self.manager.config,
            "subtitle_size",
            int(size) if size is not None else 22,
        )
        save_preference(
            self.manager.config,
            "subtitle_delay_ms",
            int(self.subtitle_delay.value()),
        )
        show_toast(self, "Subtitle preferences saved", "green")

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def _build_network(self) -> None:
        layout, _ = self._panel(
            "Network",
            "The peer server is bound to a local LAN interface only. It is never exposed to the public internet.",
        )
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(self.manager.config.server_port())
        layout.addWidget(
            self._row(
                "Server port",
                "If the port is busy, PYRAVUE falls back to a random local port at launch.",
                self.port_spin,
            )
        )
        self.bind_box = QComboBox()
        self.bind_box.addItems(["auto", "127.0.0.1"])
        current_bind = self.manager.config.bind_host()
        if current_bind not in {"auto", "127.0.0.1"}:
            self.bind_box.addItem(current_bind)
        self.bind_box.setCurrentText(current_bind)
        layout.addWidget(
            self._row(
                "Bind host",
                "auto resolves the detected LAN address; 127.0.0.1 keeps the server local-only.",
                self.bind_box,
            )
        )
        self.discovery_toggle = ToggleSwitch()
        self.discovery_toggle.setChecked(self.manager.config.discovery_enabled())
        layout.addWidget(
            self._row(
                "mDNS discovery",
                "Advertise as _pyravue._tcp.local so nearby devices can find this computer.",
                self.discovery_toggle,
            )
        )
        layout.addLayout(self._align(self._save_button(self._save_network, "Save & apply on restart")))

        status = Card()
        status_layout = QVBoxLayout(status)
        status_layout.setContentsMargins(17, 15, 17, 15)
        status_layout.setSpacing(8)
        status_layout.addWidget(label("Current session", "h3"))
        address = (
            f"{self.manager.server.advertise_host or self.manager.bind_host}:{self.manager.port}"
            if self.manager.started
            else "server stopped"
        )
        for caption, value, tone in (
            ("Peer server", address, "green" if self.manager.started else "red"),
            ("mDNS", "Active" if self.manager.discovery else "Inactive", "green" if self.manager.discovery else "amber"),
            ("Last error", self.manager.last_error or "None", "red" if self.manager.last_error else "gray"),
        ):
            row = QHBoxLayout()
            row.setSpacing(9)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(caption, "muted"))
            row.addStretch(1)
            row.addWidget(label(value, "body"))
            status_layout.addLayout(row)
        layout.addWidget(status)
        layout.addStretch(1)

    def _save_network(self) -> None:
        self.manager.config.set_setting("server_port", str(self.port_spin.value()))
        self.manager.config.set_setting("bind_host", self.bind_box.currentText())
        self.manager.config.set_setting(
            "discovery_enabled", "1" if self.discovery_toggle.isChecked() else "0"
        )
        show_toast(self, "Network settings saved — restart PYRAVUE to apply", "amber")

    def _build_offline(self) -> None:
        layout, _ = self._panel(
            "Offline & Recovery",
            "Local-first behaviour and manual recovery. Recovery only acts on this "
            "computer's peer service; it never reboots routers or changes firewall rules.",
        )
        self.offline_toggle = ToggleSwitch()
        self.offline_toggle.setChecked(self.manager.offline.enabled())
        self.offline_toggle.toggled.connect(self._save_offline)
        layout.addWidget(
            self._row(
                "Offline-first mode",
                "Blocks remote libraries, source comparison and new downloads. Local "
                "playback, subtitles, integrity scans and the library keep working.",
                self.offline_toggle,
            )
        )
        self.auto_recovery_toggle = ToggleSwitch()
        self.auto_recovery_toggle.setChecked(self.manager.offline.auto_recovery())
        self.auto_recovery_toggle.toggled.connect(self._save_auto_recovery)
        layout.addWidget(
            self._row(
                "Automatic recovery preference",
                "A saved preference for retry flows. PYRAVUE never restarts the peer "
                "service in the background without your action.",
                self.auto_recovery_toggle,
            )
        )

        status = Card()
        status_layout = QVBoxLayout(status)
        status_layout.setContentsMargins(17, 15, 17, 15)
        status_layout.setSpacing(9)
        status_layout.addWidget(label("Current session", "h3"))
        address = (
            f"{self.manager.server.advertise_host or self.manager.bind_host}:{self.manager.port}"
            if self.manager.started
            else "peer server stopped"
        )
        for caption, value, tone in (
            ("Offline-first", "ON" if self.manager.offline.enabled() else "OFF", "amber" if self.manager.offline.enabled() else "green"),
            ("Peer service", address, "green" if self.manager.started else "red"),
            ("Offline queue", f"{self.manager.offline.counts().get('queued', 0)} queued", "blue"),
        ):
            row = QHBoxLayout()
            row.setSpacing(9)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(caption, "muted"))
            row.addStretch(1)
            row.addWidget(label(value, "body"))
            status_layout.addLayout(row)
        layout.addWidget(status)

        links = QHBoxLayout()
        links.setSpacing(8)
        recovery = QPushButton("Open recovery & queue")
        recovery.setProperty("variant", "outline")
        recovery.clicked.connect(lambda: self._go("recovery"))
        links.addWidget(recovery)
        integrity = QPushButton("Storage integrity")
        integrity.setProperty("variant", "outline")
        integrity.clicked.connect(lambda: self._go("integrity"))
        links.addWidget(integrity)
        permissions = QPushButton("Device permissions")
        permissions.setProperty("variant", "outline")
        permissions.clicked.connect(lambda: self._go("permissions"))
        links.addWidget(permissions)
        links.addStretch(1)
        layout.addLayout(links)
        layout.addStretch(1)

    def _save_offline(self, checked: bool) -> None:
        self.manager.offline.set_enabled(bool(checked))
        try:
            self.manager.audit.record(
                "offline",
                "Offline-first mode changed",
                "enabled" if checked else "disabled",
                "info",
            )
        except Exception:  # noqa: BLE001
            pass
        window = self.window()
        banner = getattr(window, "_refresh_offline_banner", None)
        if callable(banner):
            banner()
        show_toast(
            self,
            "Offline-first mode ON — remote actions are blocked"
            if checked
            else "Offline-first mode OFF — LAN actions are available",
            "amber" if checked else "green",
        )

    def _save_auto_recovery(self, checked: bool) -> None:
        self.manager.offline.set_auto_recovery(bool(checked))
        show_toast(
            self,
            "Automatic recovery preference saved"
            if checked
            else "Automatic recovery preference disabled",
            "gray",
        )

    def _build_trusted(self) -> None:
        layout, _ = self._panel(
            "Trusted Devices",
            "Approved peers hold a shared bearer token. Revoking access takes effect immediately.",
        )
        self.trusted_layout = QVBoxLayout()
        self.trusted_layout.setSpacing(9)
        layout.addLayout(self.trusted_layout)
        self.trusted_empty = label("No trusted devices yet.", "muted", wrap=True)
        layout.addWidget(self.trusted_empty)
        layout.addStretch(1)
        self._render_trusted()

    def _render_trusted(self) -> None:
        while self.trusted_layout.count():
            item = self.trusted_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.manager.trust.list_trusted()
        self.trusted_empty.setVisible(not rows)
        for row in rows:
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(15, 12, 15, 12)
            layout.setSpacing(11)
            approved = bool(row.get("approved"))
            layout.addWidget(IconTile("shield", color=theme.P.green if approved else theme.P.amber, size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(row.get("device_name") or row["device_id"], "h3"))
            text.addWidget(
                label(
                    f"{row.get('host') or '—'}:{row.get('port') or '—'} · last seen {row.get('last_seen') or '—'}",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            layout.addWidget(badge("Trusted", "green") if approved else badge("Pending", "amber"))
            if approved:
                revoke = QPushButton("Revoke")
                revoke.setProperty("variant", "danger")
                revoke.clicked.connect(lambda _=False, did=row["device_id"]: self._revoke(did))
                layout.addWidget(revoke)
            else:
                remove = QPushButton("Remove")
                remove.setProperty("variant", "ghost")
                remove.clicked.connect(lambda _=False, did=row["device_id"]: self._remove(did))
                layout.addWidget(remove)
            self.trusted_layout.addWidget(card)

    def _revoke(self, device_id: str) -> None:
        self.manager.trust.revoke(device_id)
        show_toast(self, "Access revoked", "amber")
        self._render_trusted()

    def _remove(self, device_id: str) -> None:
        self.manager.trust.remove(device_id)
        show_toast(self, "Device removed", "gray")
        self._render_trusted()

    def _build_storage(self) -> None:
        layout, _ = self._panel("Storage", "Space used by the local library and the download volume.")
        path = self.manager.config.download_dir()
        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(17, 15, 17, 15)
        card_layout.setSpacing(9)
        card_layout.addWidget(label("Download volume", "h3"))
        card_layout.addWidget(label(path, "mono", wrap=True))
        try:
            usage = shutil.disk_usage(path)
            bar = StorageBar(height=14)
            bar.set_segments(
                [
                    (usage.used, theme.P.primary),
                    (max(0, usage.total - usage.used), theme.P.violet),
                ]
            )
            card_layout.addWidget(bar)
            card_layout.addWidget(
                label(
                    f"{format_bytes(usage.used)} used of {format_bytes(usage.total)} · "
                    f"{format_bytes(usage.free)} free",
                    "muted",
                )
            )
        except OSError as exc:
            card_layout.addWidget(label(f"Could not measure this volume: {exc}", "muted", wrap=True))
        open_button = QPushButton("Open folder")
        open_button.setProperty("variant", "outline")
        open_button.clicked.connect(lambda: open_folder(path))
        card_layout.addWidget(open_button)
        layout.addWidget(card)

        videos = self.manager.library.list_videos()
        total = sum(int(video.get("size_bytes") or 0) for video in videos)
        shared = sum(int(video.get("size_bytes") or 0) for video in videos if video.get("shareable"))
        layout.addWidget(
            self._row(
                "Local library",
                f"{len(videos)} catalogued title(s); {format_bytes(shared)} shareable.",
                badge(format_bytes(total), "violet"),
            )
        )
        layout.addWidget(
            label(
                "Remote storage is measured on demand in Distributed Storage. PYRAVUE does "
                "not invent capacity numbers for offline devices.",
                "dim",
                wrap=True,
            )
        )
        layout.addStretch(1)

    def _build_privacy(self) -> None:
        layout, _ = self._panel(
            "Privacy & Security",
            "PYRAVUE is designed to keep your library and credentials on your own devices.",
        )
        guarantees = [
            ("Local-first storage", "Accounts, metadata and history live in SQLite on this computer."),
            ("LAN-only peer API", "The server binds a detected LAN address, never 0.0.0.0 by default."),
            ("Explicit trust", "A pairing PIN never auto-approves a request; a local user must approve."),
            ("Hashed credentials", "Passwords use PBKDF2-HMAC-SHA256 with per-user salts."),
            ("Integrity before publish", "Downloads must match the advertised SHA-256 or are quarantined."),
            ("No path disclosure", "Peers address videos by catalogued ID; local filesystem paths stay local."),
            ("No telemetry", "No analytics, cloud AI, or external APIs are used by the application."),
        ]
        for title, body in guarantees:
            card = Card()
            row = QHBoxLayout(card)
            row.setContentsMargins(15, 11, 15, 11)
            row.setSpacing(11)
            row.addWidget(IconTile("shield", color=theme.P.green, size=32))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(title, "body"))
            text.addWidget(label(body, "muted", wrap=True))
            row.addLayout(text, 1)
            row.addWidget(badge("Enforced", "green"))
            layout.addWidget(card)
        layout.addStretch(1)

    def _build_notifications(self) -> None:
        layout, _ = self._panel("Notifications", "In-app notices for pairing, discovery and transfers.")
        self.toasts_toggle = ToggleSwitch()
        self.toasts_toggle.setChecked(bool(load_preference(self.manager.config, "toasts", True)))
        layout.addWidget(
            self._row(
                "Show in-app toasts",
                "Transient confirmation messages in the bottom-right corner.",
                self.toasts_toggle,
            )
        )
        self.pairing_toggle = ToggleSwitch()
        self.pairing_toggle.setChecked(bool(load_preference(self.manager.config, "notify_pairing", True)))
        layout.addWidget(
            self._row("Pairing requests", "Highlight new pending requests in Nearby Devices.", self.pairing_toggle)
        )
        self.transfer_toggle = ToggleSwitch()
        self.transfer_toggle.setChecked(bool(load_preference(self.manager.config, "notify_transfer", True)))
        layout.addWidget(
            self._row("Transfer completion", "Notify when a verified download finishes.", self.transfer_toggle)
        )
        layout.addLayout(self._align(self._save_button(self._save_notifications)))

        example = Card()
        example_layout = QVBoxLayout(example)
        example_layout.setContentsMargins(17, 15, 17, 15)
        example_layout.setSpacing(8)
        example_layout.addWidget(label("Notification preview", "h3"))
        for tone, text in (
            ("green", "Device connected · Studio PC"),
            ("violet", "Transfer completed · SHA-256 verified"),
            ("amber", "Pairing request waiting for approval"),
            ("red", "Transfer interrupted · resume available"),
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(StatusDot(tone))
            row.addWidget(label(text, "muted"), 1)
            example_layout.addLayout(row)
        layout.addWidget(example)
        layout.addStretch(1)

    def _save_notifications(self) -> None:
        save_preference(self.manager.config, "toasts", bool(self.toasts_toggle.isChecked()))
        save_preference(self.manager.config, "notify_pairing", bool(self.pairing_toggle.isChecked()))
        save_preference(self.manager.config, "notify_transfer", bool(self.transfer_toggle.isChecked()))
        show_toast(self, "Notification preferences saved", "green")

    def _build_about(self) -> None:
        layout, _ = self._panel("About PYRAVUE", "Intelligent offline video ecosystem.")
        hero = Card(glass=True)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(22, 20, 22, 20)
        hero_layout.setSpacing(9)
        hero_layout.addWidget(label("PYRAVUE", "display"))
        hero_layout.addWidget(label(theme.TAGLINE, "body"))
        hero_layout.addWidget(
            label(
                f"Version {theme.VERSION} · {theme.STAGE}. A Linux desktop application built with "
                "Python, PySide6, asyncio/qasync, aiohttp, zeroconf and SQLite.",
                "muted",
                wrap=True,
            )
        )
        badges = QHBoxLayout()
        badges.setSpacing(7)
        for text, tone in (
            ("Offline-first", "blue"),
            ("LAN-only P2P", "violet"),
            ("SHA-256 verified", "green"),
            ("No telemetry", "gray"),
        ):
            badges.addWidget(badge(text, tone))
        badges.addStretch(1)
        hero_layout.addLayout(badges)
        layout.addWidget(hero)

        values = Card()
        values_layout = QVBoxLayout(values)
        values_layout.setContentsMargins(17, 15, 17, 15)
        values_layout.setSpacing(8)
        values_layout.addWidget(label("What is implemented", "h3"))
        for text in (
            "Local accounts and a persistent SQLite library",
            "Authenticated LAN peer server with explicit PIN pairing and per-device scopes",
            "Shareable-only remote libraries, resumable downloads and SHA-256 verification",
            "Local watchlist, resume points, watch progress and transfer history",
            "Local SRT/WebVTT subtitle import with overlay, timing and size controls",
            "Smart Search and the PYRAVUE Assistant, both deterministic local rule engines",
            "Storage integrity scans, offline-first queueing and manual network recovery",
            "Smart Source Switching ranked only from measured peer responses",
            "A transparent rule-based Brain, network diagnostics and storage measurements",
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(IconTile("check", color=theme.P.green, size=24))
            row.addWidget(label(text, "muted", wrap=True), 1)
            values_layout.addLayout(row)
        values_layout.addWidget(divider())
        values_layout.addWidget(label("Roadmap (not implemented)", "h3"))
        for text in (
            "Cross-device playback synchronisation and remote transport controls",
            "Provider catalogue sync for legitimate public-domain sources",
            "Application-layer encrypted transfers (current transport is authenticated HTTP)",
        ):
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(IconTile("clock", color=theme.P.amber, size=24))
            row.addWidget(label(text, "muted", wrap=True), 1)
            values_layout.addLayout(row)
        layout.addWidget(values)
        layout.addWidget(
            label(
                "PYRAVUE does not download from unauthorised sources, bypass DRM, rip streams, "
                "or access subscription content.",
                "dim",
                wrap=True,
            )
        )
        layout.addStretch(1)

    # ------------------------------------------------------------------
    def _on_category(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            if CATEGORIES[index][0] == "Trusted Devices":
                self._render_trusted()

"""Main application shell: collapsible sidebar, top bar, pages, and toasts."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QSize, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..network.manager import NetworkManager
from . import theme
from .async_utils import run_async
from .pages import (
    ActivityRecoveryPage,
    AssistantPage,
    BrainPage,
    ContinueWatchingPage,
    DevicePermissionsPage,
    DiscoverPage,
    DistributedStoragePage,
    HomePage,
    LibraryPage,
    NearbyDevicesPage,
    NetworkHealthPage,
    NetworkMapPage,
    RemoteLibrariesPage,
    SettingsPage,
    SmartSearchPage,
    StorageIntegrityPage,
    SubtitlesPage,
    TransfersPage,
    WatchOnDevicePage,
    WatchlistPage,
)
from .user_state import load_preference
from .widgets import Avatar, OfflineBanner, StatusDot, icon_label, label

log = logging.getLogger(__name__)

NAV_GROUPS = [
    (
        "WORKSPACE",
        [
            ("home", "Home", "home"),
            ("discover", "Discover", "compass"),
            ("search", "Smart Search", "search"),
            ("library", "My Library", "library"),
            ("watchlist", "Watchlist", "bookmark"),
            ("continue", "Continue Watching", "play"),
        ],
    ),
    (
        "NETWORK",
        [
            ("devices", "Nearby Devices", "devices"),
            ("network_map", "Device Network Map", "network"),
            ("remote", "Remote Libraries", "server"),
            ("storage", "Distributed Storage", "storage"),
            ("transfers", "Transfers", "transfer"),
            ("health", "Network Health", "activity"),
            ("recovery", "Activity & Recovery", "refresh"),
        ],
    ),
    (
        "INTELLIGENCE",
        [
            ("brain", "PYRAVUE Brain", "brain"),
            ("assistant", "PYRAVUE Assistant", "sparkle"),
            ("cast", "Watch on Another Device", "cast"),
        ],
    ),
    (
        "SYSTEM",
        [
            ("settings", "Settings", "settings"),
            ("subtitles", "Subtitles", "eye"),
            ("permissions", "Device Permissions", "lock"),
            ("integrity", "Storage Integrity", "shield"),
        ],
    ),
]


class NavButton(QPushButton):
    def __init__(self, key: str, text: str, icon_name: str):
        super().__init__(text)
        self.key = key
        self._text = text
        self._icon_name = icon_name
        self.setObjectName("NavButton")
        self.setProperty("active", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(38)
        self._refresh_icon()

    def _refresh_icon(self) -> None:
        active = self.property("active") == "true"
        color = "#FFFFFF" if active else theme.P.text_muted
        self.setIcon(theme.icon(self._icon_name, color, 18))

    def set_active(self, active: bool) -> None:
        self.setProperty("active", "true" if active else "false")
        self._refresh_icon()
        theme.repolish(self)

    def set_collapsed(self, collapsed: bool) -> None:
        self.setText("" if collapsed else self._text)
        self.setToolTip(self._text if collapsed else "")


class Sidebar(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(242)
        self.setStyleSheet(
            f"Sidebar {{ background: {theme.P.sidebar}; border-right: 1px solid {theme.P.border_soft}; }}"
        )
        self._collapsed = False
        self._buttons: dict[str, NavButton] = {}
        self._group_labels: list[QLabel] = []
        self._logo_text: list[QWidget] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 16, 14, 14)
        root.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(9)
        self.logo = QLabel()
        self.logo.setPixmap(theme.logo_pixmap(34))
        self.logo.setFixedSize(34, 34)
        header.addWidget(self.logo)
        text = QVBoxLayout()
        text.setSpacing(0)
        title = label("PYRAVUE", "h3")
        title.setStyleSheet("font-size: 15px; font-weight: 800; letter-spacing: 2px;")
        text.addWidget(title)
        text.addWidget(label("Offline video mesh", "dim"))
        holder = QWidget()
        holder.setLayout(text)
        holder.setStyleSheet("background: transparent;")
        header.addWidget(holder, 1)
        self._logo_text.append(holder)
        self.collapse_button = QToolButton()
        self.collapse_button.setIcon(theme.icon("chevron-left", theme.P.text_muted, 16))
        self.collapse_button.setAutoRaise(True)
        self.collapse_button.setToolTip("Collapse sidebar")
        self.collapse_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.collapse_button.setStyleSheet(
            "QToolButton { border: none; border-radius: 7px; padding: 5px; }"
            "QToolButton:hover { background: #111A2C; }"
        )
        self.collapse_button.clicked.connect(self.toggle_collapsed)
        header.addWidget(self.collapse_button)
        root.addLayout(header)
        root.addSpacing(4)

        self.nav_layout = QVBoxLayout()
        self.nav_layout.setSpacing(2)
        for group_name, items in NAV_GROUPS:
            group_label = label(group_name, "dim")
            group_label.setStyleSheet(
                "font-size: 9px; font-weight: 800; letter-spacing: 1.6px; padding: 10px 8px 3px 8px;"
            )
            self._group_labels.append(group_label)
            self.nav_layout.addWidget(group_label)
            for key, text, icon_name in items:
                button = NavButton(key, text, icon_name)
                self._buttons[key] = button
                self.nav_layout.addWidget(button)
        root.addLayout(self.nav_layout)
        root.addStretch(1)

        self.status_row = QHBoxLayout()
        self.status_row.setSpacing(7)
        self.status_dot = StatusDot("amber")
        self.status_row.addWidget(self.status_dot)
        self.status_label = label("Starting network…", "dim")
        self.status_row.addWidget(self.status_label, 1)
        status_wrap = QWidget()
        status_wrap.setLayout(self.status_row)
        status_wrap.setStyleSheet(
            "background: #0B1220; border: 1px solid #18233A; border-radius: 9px;"
        )
        status_wrap.setContentsMargins(8, 7, 8, 7)
        root.addWidget(status_wrap)

        self.user_card = self._build_user_card()
        root.addWidget(self.user_card)

        self.version_label = label(f"PYRAVUE {theme.VERSION} · {theme.STAGE}", "dim")
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        root.addWidget(self.version_label)

        self.username = "Local User"

    def _build_user_card(self) -> QWidget:
        card = QWidget()
        card.setStyleSheet(
            "background: #0B1220; border: 1px solid #18233A; border-radius: 11px;"
        )
        layout = QHBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)
        self.avatar = Avatar("Pyravue", 34)
        layout.addWidget(self.avatar)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.user_name = label("Local User", "body")
        self.user_name.setStyleSheet("font-weight: 700;")
        text.addWidget(self.user_name)
        text.addWidget(label("Local account", "dim"))
        holder = QWidget()
        holder.setLayout(text)
        holder.setStyleSheet("background: transparent; border: none;")
        layout.addWidget(holder, 1)
        self._logo_text.append(holder)
        return card

    def count(self) -> int:
        return len(self._buttons)

    def buttons(self) -> list[NavButton]:
        return list(self._buttons.values())

    def set_username(self, name: str) -> None:
        self.username = name or "Local User"
        self.user_name.setText(self.username)

    def set_active(self, key: str) -> None:
        for button in self._buttons.values():
            button.set_active(button.key == key)

    def update_status(self, online: bool, detail: str) -> None:
        self.status_dot.set_tone("green" if online else "red")
        self.status_label.setText(detail)

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self.setFixedWidth(78 if collapsed else 242)
        for button in self._buttons.values():
            button.set_collapsed(collapsed)
        for group in self._group_labels:
            group.setVisible(not collapsed)
        for widget in self._logo_text:
            widget.setVisible(not collapsed)
        self.version_label.setVisible(not collapsed)
        self.collapse_button.setIcon(
            theme.icon("chevron-right" if collapsed else "chevron-left", theme.P.text_muted, 16)
        )
        self.collapse_button.setToolTip("Expand sidebar" if collapsed else "Collapse sidebar")


class Toast(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setVisible(False)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(13, 10, 16, 10)
        self._layout.setSpacing(9)
        self._dot = StatusDot("blue")
        self._layout.addWidget(self._dot)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._label.setStyleSheet("font-size: 12px; color: #E9EFFB;")
        self._layout.addWidget(self._label, 1)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._animation = QPropertyAnimation(self._effect, b"opacity", self)
        self._animation.setDuration(220)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)

    def show_message(self, message: str, tone: str = "blue") -> None:
        colors = {
            "blue": theme.P.primary,
            "green": theme.P.green,
            "amber": theme.P.amber,
            "red": theme.P.red,
            "violet": theme.P.violet,
            "gray": theme.P.text_muted,
        }
        color = colors.get(tone, theme.P.primary)
        self._dot.set_tone(tone)
        self.setStyleSheet(
            f"Toast {{ background: #0E1728; border: 1px solid {color};"
            f" border-left: 3px solid {color}; border-radius: 12px; }}"
        )
        self._label.setText(message)
        self.adjustSize()
        self.setFixedWidth(min(430, max(280, self._label.sizeHint().width() + 80)))
        self.adjustSize()
        self._place()
        self._effect.setOpacity(1.0)
        self.setVisible(True)
        self.raise_()
        self._animation.stop()
        self._hide_timer.start(3600)

    def fade_out(self) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._effect.opacity())
        self._animation.setEndValue(0.0)
        self._animation.finished.connect(self._finish_hide)
        self._animation.start()

    def _finish_hide(self) -> None:
        try:
            self._animation.finished.disconnect(self._finish_hide)
        except (RuntimeError, TypeError):
            pass
        if self._effect.opacity() <= 0.01:
            self.setVisible(False)

    def _place(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        margin = 22
        self.move(
            parent.width() - self.width() - margin,
            parent.height() - self.height() - margin,
        )


class MainWindow(QMainWindow):
    def __init__(
        self,
        network: Optional[NetworkManager] = None,
        username: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("PYRAVUE - Intelligent Offline Video")
        self.resize(1440, 900)
        self.setMinimumSize(1040, 680)
        self.network = network or NetworkManager.from_defaults()
        self.username = username or "Local User"
        self._network_started = False
        self._shutdown_started = False
        self._shutdown_lock = asyncio.Lock()
        self._page_keys: list[str] = []
        self._pages: dict[str, QWidget] = {}
        self._toast: Optional[Toast] = None
        self._init_ui()

    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        central = QWidget()
        central.setObjectName("AppShell")
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.sidebar = Sidebar()
        self.sidebar.set_username(self.username)
        layout.addWidget(self.sidebar)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self._build_topbar())
        self.offline_banner = OfflineBanner()
        self.offline_banner.action.clicked.connect(lambda: self.go_to("settings"))
        right_layout.addWidget(self.offline_banner)

        self.content_stack = QStackedWidget()
        self.content_stack.setObjectName("ContentStack")
        right_layout.addWidget(self.content_stack, 1)
        layout.addWidget(right, 1)

        self._create_pages()
        self.go_to("home")

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(5000)
        self._status_timer.timeout.connect(self._refresh_shell)
        self._status_timer.start()

    def _build_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setFixedHeight(64)
        bar.setStyleSheet(
            f"QFrame {{ background: {theme.P.bg}; border-bottom: 1px solid {theme.P.border_soft}; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(28, 10, 26, 10)
        layout.setSpacing(12)

        crumb_box = QVBoxLayout()
        crumb_box.setSpacing(1)
        self.crumb = label("PYRAVUE  /  Home", "dim")
        crumb_box.addWidget(self.crumb)
        self.top_title = label("Home", "h2")
        crumb_box.addWidget(self.top_title)
        layout.addLayout(crumb_box)
        layout.addStretch(1)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the current workspace…")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(300)
        self.search.returnPressed.connect(self._global_search)
        layout.addWidget(self.search)

        self.bell = QToolButton()
        self.bell.setIcon(theme.icon("bell", theme.P.text_muted, 19))
        self.bell.setIconSize(QSize(19, 19))
        self.bell.setToolTip("Notifications")
        self.bell.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bell.setStyleSheet(
            "QToolButton { background: transparent; border: 1px solid transparent;"
            " border-radius: 9px; padding: 8px; }"
            "QToolButton:hover { background: #111A2C; border-color: #243453; }"
        )
        self.bell.clicked.connect(self._show_notifications)
        layout.addWidget(self.bell)

        self.badge_label = QLabel("0")
        self.badge_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge_label.setFixedSize(18, 18)
        self.badge_label.setStyleSheet(
            "background: #F87171; color: #FFFFFF; border-radius: 9px;"
            " font-size: 10px; font-weight: 800;"
        )
        self.badge_label.setVisible(False)
        layout.addWidget(self.badge_label)

        self.profile_button = QToolButton()
        self.profile_button.setIcon(theme.icon("user", theme.P.text_muted, 19))
        self.profile_button.setIconSize(QSize(19, 19))
        self.profile_button.setToolTip("Account")
        self.profile_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.profile_button.setStyleSheet(
            "QToolButton { background: #0C1424; border: 1px solid #223152;"
            " border-radius: 18px; padding: 7px; }"
            "QToolButton:hover { border-color: #38507C; }"
        )
        self.profile_button.clicked.connect(self._show_profile_menu)
        layout.addWidget(self.profile_button)

        self._topbar = bar
        return bar

    def _create_pages(self) -> None:
        page_types = {
            "home": HomePage,
            "discover": DiscoverPage,
            "search": SmartSearchPage,
            "library": LibraryPage,
            "watchlist": WatchlistPage,
            "continue": ContinueWatchingPage,
            "devices": NearbyDevicesPage,
            "network_map": NetworkMapPage,
            "remote": RemoteLibrariesPage,
            "storage": DistributedStoragePage,
            "transfers": TransfersPage,
            "health": NetworkHealthPage,
            "recovery": ActivityRecoveryPage,
            "brain": BrainPage,
            "assistant": AssistantPage,
            "cast": WatchOnDevicePage,
            "settings": SettingsPage,
            "subtitles": SubtitlesPage,
            "permissions": DevicePermissionsPage,
            "integrity": StorageIntegrityPage,
        }
        for group, items in NAV_GROUPS:
            for key, text, _icon in items:
                page = page_types[key](self.network)
                self._pages[key] = page
                self._page_keys.append(key)
                self.content_stack.addWidget(page)
                self.sidebar._buttons[key].clicked.connect(
                    lambda _=False, k=key: self.go_to(k)
                )
                self.sidebar._buttons[key].setToolTip(text)

        # Refresh after the pages have a parent so window-aware content resolves.
        for page in self._pages.values():
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:  # noqa: BLE001 - a page should not block startup
                    log.exception("Initial refresh failed for %s", type(page).__name__)

    # ------------------------------------------------------------------
    def go_to(self, key: str) -> None:
        if key not in self._pages:
            return
        index = self._page_keys.index(key)
        self.content_stack.setCurrentIndex(index)
        self.sidebar.set_active(key)
        title = self._page_text(key)
        self.crumb.setText(f"PYRAVUE  /  {title}")
        self.top_title.setText(title)
        self.search.setPlaceholderText(
            f"Search {title.lower()}…" if key in {"library", "remote", "discover"} else "Search the current workspace…"
        )
        page = self._pages[key]
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:  # noqa: BLE001
                log.exception("Refresh failed for page %s", key)

    def _page_text(self, key: str) -> str:
        for _group, items in NAV_GROUPS:
            for item_key, text, _icon in items:
                if item_key == key:
                    return text
        return "Home"

    def _global_search(self) -> None:
        text = self.search.text().strip()
        page = self.content_stack.currentWidget()
        target = getattr(page, "search_input", None)
        if isinstance(target, QLineEdit):
            target.setText(text)
            return
        self.go_to("library")
        target = getattr(self._pages["library"], "search_input", None)
        if isinstance(target, QLineEdit):
            target.setText(text)

    def _show_notifications(self) -> None:
        menu = QMenu(self)
        added = 0
        try:
            pending = self.network.pending_pairings()
        except Exception:  # noqa: BLE001
            pending = []
        for request in pending:
            action = menu.addAction(
                f"Pairing request · {request.device_name or request.device_id}"
            )
            action.triggered.connect(lambda _=False: self.go_to("devices"))
            added += 1
        for transfer in self.network.transfer_history(limit=5):
            status = str(transfer.get("status") or "")
            icon = "✓" if status == "completed" else ("!" if status in {"failed", "integrity_failed"} else "•")
            action = menu.addAction(f"{icon}  {transfer.get('filename') or 'Transfer'} · {status}")
            action.triggered.connect(lambda _=False: self.go_to("transfers"))
            added += 1
        if not added:
            action = menu.addAction("No new notifications")
            action.setEnabled(False)
        menu.addSeparator()
        settings = menu.addAction("Notification settings")
        settings.triggered.connect(lambda: self.go_to("settings"))
        menu.exec(self.bell.mapToGlobal(QPoint(0, self.bell.height() + 6)))

    def _show_profile_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction(f"Signed in as {self.username}").setEnabled(False)
        menu.addSeparator()
        account = menu.addAction("Account settings")
        account.triggered.connect(lambda: self.go_to("settings"))
        about = menu.addAction("About PYRAVUE")
        about.triggered.connect(lambda: self._show_about())
        menu.exec(self.profile_button.mapToGlobal(QPoint(0, self.profile_button.height() + 6)))

    def _show_about(self) -> None:
        QMessageBox.information(
            self,
            "About PYRAVUE",
            f"PYRAVUE {theme.VERSION} — {theme.STAGE}\n{theme.TAGLINE}\n\n"
            "Offline-first peer-to-peer video ecosystem.\n"
            "Your videos. Your devices. Your network.",
        )

    def _refresh_offline_banner(self) -> None:
        try:
            enabled = bool(self.network.offline.enabled())
        except Exception:  # noqa: BLE001
            enabled = False
        self.offline_banner.set_offline(enabled)

    def _refresh_shell(self) -> None:
        manager = self.network
        self._refresh_offline_banner()
        if manager.started:
            self.sidebar.update_status(True, f"Online · :{manager.port}")
        else:
            self.sidebar.update_status(False, "Offline")
        count = 0
        try:
            count += len(manager.pending_pairings())
        except Exception:  # noqa: BLE001
            pass
        try:
            count += sum(
                1
                for item in manager.transfer_history(limit=20)
                if item.get("status") in {"failed", "integrity_failed"}
            )
        except Exception:  # noqa: BLE001
            pass
        if count:
            self.badge_label.setText(str(min(count, 9)))
            self.badge_label.setVisible(True)
        else:
            self.badge_label.setVisible(False)

    # ------------------------------------------------------------------
    def show_toast(self, message: str, tone: str = "blue") -> None:
        try:
            enabled = bool(load_preference(self.network.config, "toasts", True))
        except Exception:  # noqa: BLE001
            enabled = True
        if not enabled:
            return
        if self._toast is None:
            self._toast = Toast(self.centralWidget())
        if not self.isVisible():
            return
        self._toast.show_message(message, tone)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._toast is not None and self._toast.isVisible():
            self._toast._place()

    # ------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._network_started and not self._shutdown_started:
            self._network_started = True
            run_async(self._start_network())
        self._refresh_shell()

    async def _start_network(self) -> None:
        try:
            await self.network.start()
        except Exception as exc:  # noqa: BLE001
            log.exception("Could not start P2P network")
            self._refresh_shell()
            QMessageBox.warning(
                self,
                "Network not started",
                "PYRAVUE started without the peer network:\n\n"
                f"{exc}\n\nYou can still use the local library and settings.",
            )
            return
        for key in ("home", "devices", "network_map", "health", "remote"):
            page = self._pages.get(key)
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                try:
                    refresh()
                except Exception:  # noqa: BLE001
                    log.exception("Refresh failed after network start")
        self._refresh_shell()
        self.show_toast(
            f"Peer server online on port {self.network.port}", "green"
        )

    async def shutdown_async(self) -> None:
        self._shutdown_started = True
        async with self._shutdown_lock:
            try:
                await self.network.stop()
            except Exception:  # noqa: BLE001
                log.exception("Error while stopping the network")

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            loop.create_task(self.shutdown_async())
        super().closeEvent(event)

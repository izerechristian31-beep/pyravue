"""Home dashboard and discovery screens."""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ...network.manager import NetworkManager
from ..async_utils import run_async, show_toast
from ..user_state import get_continue_entries, toggle_watchlist
from ..widgets import (
    Avatar,
    Card,
    EmptyState,
    FlowChips,
    IconTile,
    ResponsiveGrid,
    SectionHeader,
    StatCard,
    StatusDot,
    VideoCard,
    badge,
    format_bytes,
    format_duration,
    hbox,
    icon_button,
    label,
    vbox,
)
from .base import Page


def _username(page: Page) -> str:
    window = page.window()
    name = getattr(window, "username", "") or "Local User"
    return name.split("@")[0]


def _greeting() -> str:
    hour = time.localtime().tm_hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


class HeroNetwork(QWidget):
    """Small decorative mesh used inside the dashboard hero."""

    def __init__(self, peers: int = 0, parent=None):
        super().__init__(parent)
        self._peers = peers
        self.setMinimumSize(300, 150)

    def set_peers(self, peers: int) -> None:
        self._peers = peers
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        center = QPointF(width * 0.48, height * 0.52)
        radius = min(width, height) * 0.36

        for ring in (0.55, 0.82, 1.0):
            pen = QPen(QColor(255, 255, 255, 16), 1)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            r = radius * ring * 1.35
            painter.drawEllipse(center, r, r)

        nodes = max(1, min(self._peers + 1, 6))
        points = []
        for index in range(nodes):
            angle = -1.2 + index * (6.05 / nodes)
            points.append(
                QPointF(
                    center.x() + radius * 1.2 * __import__("math").cos(angle),
                    center.y() + radius * 0.86 * __import__("math").sin(angle),
                )
            )

        for point in points:
            gradient = QLinearGradient(center, point)
            gradient.setColorAt(0.0, QColor(theme.primary()))
            gradient.setColorAt(1.0, QColor(theme.secondary()))
            pen = QPen(gradient, 1.4)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(center, point)

        painter.setPen(Qt.PenStyle.NoPen)
        glow = QColor(theme.primary())
        glow.setAlpha(34)
        painter.setBrush(glow)
        painter.drawEllipse(center, 34, 34)
        painter.setBrush(QColor(theme.primary()))
        painter.drawEllipse(center, 9, 9)
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(center, 3.6, 3.6)

        for point in points[1:]:
            painter.setBrush(QColor(theme.secondary()))
            painter.drawEllipse(point, 5.5, 5.5)
            ring = QColor(theme.secondary())
            ring.setAlpha(50)
            painter.setBrush(ring)
            painter.drawEllipse(point, 12, 12)
        painter.end()


class HomePage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(manager, "Home", "Your private video network at a glance.")
        self.setObjectName("HomePage")
        self._video_lookup: dict[int, dict] = {}

        refresh_button = QPushButton("Refresh")
        refresh_button.setProperty("variant", "outline")
        refresh_button.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        refresh_button.clicked.connect(self.refresh)
        self.add_action(refresh_button)

        add_button = QPushButton("Add Videos")
        add_button.setProperty("variant", "primary")
        add_button.setIcon(theme.icon("plus", "#FFFFFF", 15))
        add_button.clicked.connect(lambda: self._go("library"))
        self.add_action(add_button)

        self.hero = self._build_hero()
        self.add(self.hero)

        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(12)
        self.stat_devices = StatCard("devices", "Connected devices", "0", "offline", tone=theme.P.primary)
        self.stat_shared = StatCard("film", "Shared videos", "0", "local", tone=theme.P.violet)
        self.stat_transfers = StatCard("transfer", "Active transfers", "0", "idle", tone=theme.P.cyan)
        self.stat_storage = StatCard("storage", "Library storage", "0 B", "local", tone=theme.P.green)
        for card in (self.stat_devices, self.stat_shared, self.stat_transfers, self.stat_storage):
            self.stats_row.addWidget(card, 1)
        self.add_layout(self.stats_row)

        main = QHBoxLayout()
        main.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        main.addLayout(left, 1)

        self.continue_section = SectionHeader(
            "Continue watching",
            "Resume across your trusted devices when playback tracking is active.",
            self._link_button("View all", lambda: self._go("continue")),
        )
        left.addWidget(self.continue_section)
        self.continue_holder = QWidget()
        self.continue_row = QHBoxLayout(self.continue_holder)
        self.continue_row.setContentsMargins(0, 0, 0, 0)
        self.continue_row.setSpacing(12)
        left.addWidget(self.continue_holder)

        self.recent_section = SectionHeader(
            "Recently added",
            "Newest titles in your local library.",
            self._link_button("My Library", lambda: self._go("library")),
        )
        left.addWidget(self.recent_section)
        self.recent_grid = ResponsiveGrid(min_column_width=204, spacing=12)
        left.addWidget(self.recent_grid)
        left.addStretch(1)

        rail = QVBoxLayout()
        rail.setSpacing(16)
        rail.setContentsMargins(0, 0, 0, 0)
        self.network_card = self._build_network_card()
        self.storage_card = self._build_storage_card()
        self.activity_card = self._build_activity_card()
        rail.addWidget(self.network_card)
        rail.addWidget(self.storage_card)
        rail.addWidget(self.activity_card, 1)
        rail_wrap = QWidget()
        rail_wrap.setLayout(rail)
        rail_wrap.setFixedWidth(324)
        main.addWidget(rail_wrap)
        self.add_layout(main, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(4000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    # ------------------------------------------------------------------
    def _link_button(self, text: str, callback: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("variant", "ghost")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def _go(self, key: str) -> None:
        window = self.window()
        go = getattr(window, "go_to", None)
        if callable(go):
            go(key)

    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def _build_hero(self) -> QFrame:
        card = QFrame()
        card.setProperty("card", "glass")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        card.setMinimumHeight(184)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(26, 22, 18, 22)
        layout.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(8)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(StatusDot("green"))
        self.hero_status = label("Private network online", "muted")
        title_row.addWidget(self.hero_status)
        title_row.addStretch(1)
        left.addLayout(title_row)
        hour_name = _username(self)
        self.hero_title = label(f"{_greeting()}, {hour_name}", "display")
        left.addWidget(self.hero_title)
        self.hero_subtitle = label(
            "Your devices cooperate over the local network. Nothing leaves your LAN.",
            "body",
            wrap=True,
        )
        self.hero_subtitle.setMaximumWidth(560)
        left.addWidget(self.hero_subtitle)
        self.hero_address = label("—", "mono")
        left.addWidget(self.hero_address)
        left.addStretch(1)

        quick = QHBoxLayout()
        quick.setSpacing(9)
        scan = QPushButton("Scan network")
        scan.setProperty("variant", "primary")
        scan.setIcon(theme.icon("wifi", "#FFFFFF", 15))
        scan.clicked.connect(self._scan)
        quick.addWidget(scan)
        devices = QPushButton("Network map")
        devices.setProperty("variant", "outline")
        devices.setIcon(theme.icon("network", theme.P.text_muted, 15))
        devices.clicked.connect(lambda: self._go("network_map"))
        quick.addWidget(devices)
        quick.addStretch(1)
        left.addLayout(quick)
        layout.addLayout(left, 1)

        self.hero_network = HeroNetwork(0)
        self.hero_network.setFixedWidth(310)
        layout.addWidget(self.hero_network)
        return card

    def _scan(self) -> None:
        show_toast(self, "Refreshing nearby devices…", "blue")
        manager = self.manager
        if manager.discovery is not None:
            self.refresh()
        else:
            show_toast(self, "mDNS discovery is disabled in Settings", "amber")

    def _build_network_card(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("Network health", "h2"))
        top.addStretch(1)
        self.network_badge = badge("Checking", "gray")
        top.addWidget(self.network_badge)
        layout.addLayout(top)
        self.network_summary = label("—", "muted", wrap=True)
        layout.addWidget(self.network_summary)
        self.network_detail = label("—", "dim", wrap=True)
        layout.addWidget(self.network_detail)
        view = QPushButton("Open diagnostics")
        view.setProperty("variant", "outline")
        view.clicked.connect(lambda: self._go("health"))
        layout.addWidget(view)
        return card

    def _build_storage_card(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(label("Storage", "h2"))
        top.addStretch(1)
        self.storage_badge = badge("Local", "gray")
        top.addWidget(self.storage_badge)
        layout.addLayout(top)
        self.storage_value = label("0 B", "metric")
        layout.addWidget(self.storage_value)
        self.storage_caption = label("across the shared library", "muted")
        layout.addWidget(self.storage_caption)
        from ..widgets import StorageBar

        self.storage_bar = StorageBar(height=12)
        layout.addWidget(self.storage_bar)
        view = QPushButton("Distributed storage")
        view.setProperty("variant", "ghost")
        view.clicked.connect(lambda: self._go("storage"))
        layout.addWidget(view)
        return card

    def _build_activity_card(self) -> Card:
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("Recent activity", "h2"))
        top.addStretch(1)
        self.activity_badge = badge("0", "gray")
        top.addWidget(self.activity_badge)
        layout.addLayout(top)
        self.activity_layout = QVBoxLayout()
        self.activity_layout.setSpacing(9)
        layout.addLayout(self.activity_layout)
        layout.addStretch(1)
        view = QPushButton("All transfers")
        view.setProperty("variant", "ghost")
        view.clicked.connect(lambda: self._go("transfers"))
        layout.addWidget(view)
        return card

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        manager = self.manager
        peers = manager.peers()
        approved = manager.trust.list_approved()
        videos = manager.library.list_videos()
        shareable = [video for video in videos if video.get("shareable")]
        transfers = manager.transfer_history(limit=50)
        active = [
            item
            for item in transfers
            if item.get("status") in {"downloading", "queued", "verifying"}
        ]
        total_bytes = sum(int(video.get("size_bytes") or 0) for video in videos)
        shared_bytes = sum(int(video.get("size_bytes") or 0) for video in shareable)
        self._video_lookup = {int(video["id"]): video for video in videos}

        started = manager.started
        address = (
            f"{manager.server.advertise_host or manager.bind_host}:{manager.port}"
            if started
            else "Peer server stopped"
        )
        self.hero_status.setText(
            "Private network online" if started else "Private network offline"
        )
        self.hero_address.setText(
            f"Listening on {address}   ·   {len(approved)} trusted   ·   {len(peers)} discovered"
        )
        self.hero_network.set_peers(len(peers))

        self.stat_devices.set_value(str(len(approved)), f"{len(peers)} discovered")
        self.stat_shared.set_value(str(len(shareable)), f"{len(videos)} total")
        self.stat_transfers.set_value(str(len(active)), f"{len(transfers)} historical")
        self.stat_storage.set_value(format_bytes(total_bytes), f"{format_bytes(shared_bytes)} shared")

        self.network_badge.setText(("HEALTHY" if started else "OFFLINE"))
        self.network_badge.setProperty("tone", "green" if started else "red")
        theme.repolish(self.network_badge)
        self.network_summary.setText(
            f"{len(approved)} trusted device(s) · {len(peers)} currently discovered"
        )
        self.network_detail.setText(
            f"Server: {'running' if started else 'stopped'} · mDNS: "
            f"{'active' if manager.discovery else 'disabled/unavailable'}"
        )

        self.storage_value.setText(format_bytes(total_bytes))
        self.storage_caption.setText(
            f"{format_bytes(shared_bytes)} shareable · {len(videos)} title(s)"
        )
        self.storage_bar.set_segments(
            [
                (shared_bytes, theme.primary()),
                (max(0, total_bytes - shared_bytes), theme.P.violet),
            ]
            if total_bytes
            else []
        )

        self._refresh_continue()
        self._refresh_recent(videos)
        self._refresh_activity(transfers)
        self.activity_badge.setText(str(len(transfers)))
        self.activity_badge.setProperty("tone", "blue" if transfers else "gray")
        theme.repolish(self.activity_badge)

    def _refresh_continue(self) -> None:
        while self.continue_row.count():
            item = self.continue_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        entries = get_continue_entries(self.manager.config)
        shown = 0
        for entry in entries[:3]:
            video = self._video_lookup.get(int(entry.get("video_id") or 0))
            if not video:
                continue
            progress = 0.0
            if entry.get("duration"):
                progress = float(entry.get("position") or 0) / float(entry["duration"])
            card = VideoCard(
                video,
                subtitle="Continue watching",
                progress=progress,
                badges=[(f"{int(progress * 100)}% watched", "blue")],
                on_click=lambda item: self._play(item),
            )
            card.setFixedWidth(224)
            self.continue_row.addWidget(card)
            shown += 1
        if not shown:
            empty = EmptyState(
                "play",
                "Nothing in progress",
                "Start a video and PYRAVUE keeps a local resume point. Tracking "
                "across devices arrives with the playback sync stage.",
                action_text="Browse library",
                on_action=lambda: self._go("library"),
                compact=True,
            )
            self.continue_row.addWidget(empty, 1)
        self.continue_row.addStretch(1)

    def _refresh_recent(self, videos: list[dict]) -> None:
        widgets = []
        for video in videos[:6]:
            widgets.append(
                self._make_video_card(video, subtitle="Recently added")
            )
        if not widgets:
            widgets.append(
                EmptyState(
                    "film",
                    "Your library is empty",
                    "Add videos or import a folder. Only titles you mark shareable "
                    "are advertised to paired devices.",
                    action_text="Add videos",
                    on_action=lambda: self._go("library"),
                    compact=True,
                )
            )
        self.recent_grid.set_widgets(widgets)

    def _make_video_card(self, video: dict, subtitle: str = "") -> VideoCard:
        video_id = int(video.get("id") or 0)
        return VideoCard(
            video,
            subtitle=subtitle,
            badges=[("Shareable", "green")] if video.get("shareable") else [("Private", "gray")],
            on_click=lambda item: self._play(item),
            menu_actions=[
                ("Play", lambda: self._play(video)),
                (
                    "Add to Watchlist",
                    lambda: self._watch(video),
                ),
                (
                    "Toggle shareable",
                    lambda: self._toggle_share(video),
                ),
            ],
        )

    def _play(self, video: dict) -> None:
        from ..player import PlayerDialog

        path = str(video.get("path") or "")
        if not path or not os.path.isfile(path):
            show_toast(self, "That file is no longer available", "red")
            return
        dialog = PlayerDialog(self.manager, video, path, self)
        dialog.exec()

    def _watch(self, video: dict) -> None:
        try:
            added = toggle_watchlist(self.manager.config, int(video["id"]))
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Added to Watchlist" if added else "Removed from Watchlist", "violet")

    def _toggle_share(self, video: dict) -> None:
        try:
            video_id = int(video["id"])
        except (KeyError, TypeError, ValueError):
            return
        self.manager.library.set_shareable(video_id, not bool(video.get("shareable")))
        self.refresh()

    def _refresh_activity(self, transfers: list[dict]) -> None:
        while self.activity_layout.count():
            item = self.activity_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not transfers:
            self.activity_layout.addWidget(
                label("No transfers yet. Activity appears as you share files.", "muted", wrap=True)
            )
            return
        for transfer in transfers[:4]:
            row = QHBoxLayout()
            row.setSpacing(8)
            tone = "green" if transfer.get("status") == "completed" else (
                "red" if transfer.get("status") in {"failed", "integrity_failed"} else "blue"
            )
            row.addWidget(StatusDot(tone))
            text = QVBoxLayout()
            text.setSpacing(0)
            name = label(str(transfer.get("filename") or "Transfer"), "body")
            name.setMaximumWidth(190)
            text.addWidget(name)
            text.addWidget(label(str(transfer.get("status") or "").replace("_", " ").title(), "dim"))
            row.addLayout(text, 1)
            self.activity_layout.addLayout(row)


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

DISCOVERY_PROVIDERS = [
    {
        "name": "Internet Archive",
        "icon": "library",
        "category": "Public Domain",
        "description": "Feature films, ephemeral films and audio collections in the public domain.",
        "tags": [("Public domain", "green"), ("Free to stream", "blue")],
        "url": "https://archive.org/details/movies",
    },
    {
        "name": "Library of Congress",
        "icon": "shield",
        "category": "Documentaries",
        "description": "National film registry selections and historical moving-image collections.",
        "tags": [("Public domain", "green"), ("External provider", "gray")],
        "url": "https://www.loc.gov/film-and-videos/",
    },
    {
        "name": "Wikimedia Commons",
        "icon": "compass",
        "category": "Educational",
        "description": "Freely licensed video and animation contributed under open licences.",
        "tags": [("Open licence", "violet"), ("Free to stream", "blue")],
        "url": "https://commons.wikimedia.org/wiki/Category:Videos",
    },
    {
        "name": "Open Culture",
        "icon": "film",
        "category": "Movies",
        "description": "Curated index of free movies, documentaries and educational clips.",
        "tags": [("External provider", "gray"), ("Rights not verified", "amber")],
        "url": "https://www.openculture.com/freemoviesonline",
    },
    {
        "name": "NASA Image & Video Library",
        "icon": "sparkle",
        "category": "Documentaries",
        "description": "Official mission footage and educational material, mostly public domain.",
        "tags": [("Public domain", "green"), ("Official provider", "blue")],
        "url": "https://images.nasa.gov/",
    },
    {
        "name": "Khan Academy",
        "icon": "brain",
        "category": "Educational",
        "description": "Open educational videos; external streaming only, never ripped or re-hosted.",
        "tags": [("Open licence", "violet"), ("Region may be restricted", "amber")],
        "url": "https://www.khanacademy.org/",
    },
]


class DiscoverPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Discover",
            "A curated gateway to legitimate public-domain, open-licence and official video catalogues.",
        )
        self.setObjectName("DiscoverPage")
        self._search = ""
        self._category = "All"

        hero = Card(glass=True)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 20, 24, 20)
        hero_layout.setSpacing(16)
        icon_tile = IconTile("compass", color=theme.P.violet, size=52)
        hero_layout.addWidget(icon_tile)
        hero_text = QVBoxLayout()
        hero_text.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(label("Discovery catalogue", "h2"))
        title_row.addWidget(badge("Not connected", "amber"))
        title_row.addStretch(1)
        hero_text.addLayout(title_row)
        hero_text.addWidget(
            label(
                "PYRAVUE indexes legitimate catalogues and links back to the official "
                "provider. It never bypasses subscriptions, DRM, or restrictions. "
                "Catalogue sync is planned for Stage 4.",
                "muted",
                wrap=True,
            )
        )
        hero_layout.addLayout(hero_text, 1)
        configure = QPushButton("Provider settings")
        configure.setProperty("variant", "outline")
        configure.clicked.connect(lambda: self._go("settings"))
        hero_layout.addWidget(configure)
        self.add(hero)

        controls = QHBoxLayout()
        controls.setSpacing(12)
        search = QLineEdit()
        search.setPlaceholderText("Search providers, genres or licences…")
        search.setClearButtonEnabled(True)
        search.setMinimumWidth(320)
        search.textChanged.connect(self._on_search)
        controls.addWidget(search)
        controls.addStretch(1)
        source_badge = badge(f"{len(DISCOVERY_PROVIDERS)} LEGITIMATE SOURCES", "blue")
        controls.addWidget(source_badge)
        self.add_layout(controls)

        chips = FlowChips()
        self._categories = [
            "All",
            "Movies",
            "Documentaries",
            "Animation",
            "Educational",
            "Public Domain",
            "Open Licence",
        ]
        for index, category in enumerate(self._categories):
            chips.add_chip(category, checked=index == 0)
        chips.changed.connect(self._on_category)
        self.add(chips)

        self.grid = ResponsiveGrid(min_column_width=320, spacing=14)
        self.add(self.grid)
        self.empty_holder = EmptyState(
            "search",
            "No providers match",
            "Try a broader search term or choose a different category.",
            tone=theme.P.violet,
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)
        self.add_stretch()

        self._render()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def _on_search(self, text: str) -> None:
        self._search = text.strip().lower()
        self._render()

    def _on_category(self, index: int) -> None:
        if 0 <= index < len(self._categories):
            self._category = self._categories[index]
            self._render()

    def _matches(self, provider: dict) -> bool:
        if self._category != "All" and self._category.lower() not in provider["category"].lower():
            return False
        if not self._search:
            return True
        haystack = " ".join(
            [provider["name"], provider["description"], provider["category"]]
            + [tag for tag, _ in provider["tags"]]
        ).lower()
        return self._search in haystack

    def _render(self) -> None:
        providers = [item for item in DISCOVERY_PROVIDERS if self._matches(item)]
        widgets = [self._provider_card(item) for item in providers]
        self.grid.set_widgets(widgets)
        self.grid.setVisible(bool(widgets))
        self.empty_holder.setVisible(not widgets)

    def _provider_card(self, provider: dict) -> Card:
        card = Card(interactive=True)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(IconTile(provider["icon"], color=theme.P.violet, size=42))
        name_box = QVBoxLayout()
        name_box.setSpacing(1)
        name_box.addWidget(label(provider["name"], "h3"))
        name_box.addWidget(label(provider["category"], "muted"))
        top.addLayout(name_box, 1)
        top.addWidget(badge("Not connected", "amber"), 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        body = label(provider["description"], "muted", wrap=True)
        body.setMinimumHeight(42)
        layout.addWidget(body)
        tags = QHBoxLayout()
        tags.setSpacing(6)
        for text, tone in provider["tags"]:
            tags.addWidget(badge(text, tone))
        tags.addStretch(1)
        layout.addLayout(tags)
        link = QPushButton("Open official source")
        link.setProperty("variant", "outline")
        link.setIcon(theme.icon("link", theme.P.text_muted, 14))
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(provider["url"])))
        layout.addWidget(link)
        layout.addStretch(1)
        return card

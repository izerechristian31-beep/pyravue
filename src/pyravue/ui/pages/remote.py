"""Browse and download video libraries from trusted peers."""

from __future__ import annotations

import os
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from ...network.models import PeerEndpoint
from .. import theme
from ..async_utils import run_async, show_toast
from ..player import PlayerDialog
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    PosterWidget,
    ResponsiveGrid,
    SectionHeader,
    badge,
    format_bytes,
    format_duration,
    hbox,
    label,
    short_hash,
    vbox,
)
from .base import Page


class RemoteVideoCard(Card):
    def __init__(
        self,
        video: dict,
        *,
        on_download: Callable[[dict], None],
        parent=None,
    ):
        super().__init__(interactive=True, parent=parent)
        self.video = dict(video)
        self._on_download = on_download
        self._path: Optional[str] = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(8)

        self.poster = PosterWidget(str(video.get("title") or "video"), height=120)
        layout.addWidget(self.poster)
        layout.addWidget(label(str(video.get("title") or video.get("filename") or "Untitled"), "h3"))
        meta = "  ·  ".join(
            part
            for part in (
                format_duration(video.get("duration_sec")),
                format_bytes(video.get("size_bytes")),
            )
            if part
        )
        layout.addWidget(label(meta or "Remote video", "muted"))

        badges = QHBoxLayout()
        badges.setSpacing(6)
        if video.get("rights_label"):
            badges.addWidget(badge(str(video["rights_label"]), "gray"))
        if video.get("sha256"):
            badges.addWidget(badge("Verified source", "violet"))
        badges.addStretch(1)
        layout.addLayout(badges)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status = label("", "dim", wrap=True)
        self.status.setVisible(False)
        layout.addWidget(self.status)

        self.action = QPushButton("Download")
        self.action.setProperty("variant", "primary")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.clicked.connect(self._trigger)
        layout.addWidget(self.action)
        layout.addStretch(1)

    def _trigger(self) -> None:
        if self._path and os.path.isfile(self._path):
            manager = getattr(self, "_manager", None)
            if manager is not None:
                PlayerDialog(
                    manager,
                    {
                        **self.video,
                        "id": int(self.video.get("id") or 0),
                        "path": self._path,
                    },
                    self._path,
                    self.window(),
                ).exec()
            return
        self._on_download(self.video)

    def set_manager(self, manager: NetworkManager) -> None:
        self._manager = manager

    def set_progress(self, downloaded: int, total: int) -> None:
        self.progress.setVisible(True)
        self.status.setVisible(True)
        ratio = downloaded / total if total else 0
        self.progress.setValue(int(max(0.0, min(1.0, ratio)) * 1000))
        self.status.setText(f"{format_bytes(downloaded)} of {format_bytes(total)}")

    def set_busy(self, text: str) -> None:
        self.action.setEnabled(False)
        self.status.setVisible(True)
        self.status.setText(text)

    def set_error(self, text: str) -> None:
        self.action.setEnabled(True)
        self.action.setText("Retry")
        self.status.setVisible(True)
        self.status.setText(text)

    def mark_complete(self, path: str) -> None:
        self._path = path
        self.progress.setVisible(False)
        self.status.setVisible(True)
        self.status.setText(f"Verified and saved to {os.path.basename(path)}")
        self.action.setEnabled(True)
        self.action.setText("Play local copy")
        self.action.setProperty("variant", "outline")
        theme.repolish(self.action)


class RemoteLibrariesPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Remote Libraries",
            "Browse only what a trusted peer has explicitly marked shareable, then download "
            "with resumable, SHA-256-verified transfers.",
        )
        self.setObjectName("RemoteLibrariesPage")
        self._videos: list[dict] = []
        self._peer: Optional[PeerEndpoint] = None
        self._search = ""
        self._cards: dict[int, RemoteVideoCard] = {}

        refresh = QPushButton("Refresh library")
        refresh.setProperty("variant", "outline")
        refresh.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        refresh.clicked.connect(self._load)
        self.add_action(refresh)

        self.devices_button = QPushButton("Manage devices")
        self.devices_button.setProperty("variant", "ghost")
        self.devices_button.clicked.connect(lambda: self._go("devices"))
        self.add_action(self.devices_button)

        controls = Card()
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(13, 10, 13, 10)
        controls_layout.setSpacing(10)
        controls_layout.addWidget(IconTile("server", color=theme.P.violet, size=34))
        self.device_box = QComboBox()
        self.device_box.setMinimumWidth(240)
        self.device_box.currentIndexChanged.connect(self._on_device)
        controls_layout.addWidget(self.device_box)
        controls_layout.addSpacing(4)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search this peer's shareable library…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search)
        controls_layout.addWidget(self.search_input, 1)
        self.add(controls)

        self.meta_label = label("", "dim", wrap=True)
        self.add(self.meta_label)

        self.grid = ResponsiveGrid(min_column_width=210, spacing=14)
        self.add(self.grid)

        self.empty_holder = EmptyState(
            "server",
            "Choose a trusted device",
            "Remote libraries appear here after you pair with another PYRAVUE computer. "
            "Only shareable titles are listed by the peer — never local file paths.",
            action_text="Nearby devices",
            on_action=lambda: self._go("devices"),
            tone=theme.P.violet,
        )
        self.add(self.empty_holder)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(15000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def _tick(self) -> None:
        if self.isVisible() and self._peer is not None and not self._videos:
            self._load()

    def refresh(self) -> None:
        peers = [
            PeerEndpoint(
                device_id=row["device_id"],
                device_name=row.get("device_name") or row["device_id"],
                host=str(row.get("host") or ""),
                port=int(row.get("port") or 0),
                source="trusted",
            )
            for row in self.manager.trust.list_approved()
        ]
        current = self.device_box.currentData()
        self.device_box.blockSignals(True)
        self.device_box.clear()
        for peer in peers:
            self.device_box.addItem(f"{peer.device_name}  ·  {peer.host}:{peer.port}", peer.device_id)
            self.device_box.setItemData(self.device_box.count() - 1, peer, Qt.ItemDataRole.UserRole + 1)
        if current:
            index = self.device_box.findData(current)
            if index >= 0:
                self.device_box.setCurrentIndex(index)
        self.device_box.blockSignals(False)

        if not peers:
            self._peer = None
            self._videos = []
            self._cards.clear()
            self.grid.set_widgets([])
            self.grid.setVisible(False)
            self.meta_label.setText("")
            self.empty_holder.set_title("No trusted devices yet")
            self.empty_holder.set_body(
                "Pair another computer to browse its shared library. PYRAVUE never "
                "connects to unpaired devices."
            )
            self.empty_holder.setVisible(True)
            return

        peer = self.device_box.currentData(Qt.ItemDataRole.UserRole + 1)
        if not isinstance(peer, PeerEndpoint):
            peer = peers[0]
        if self._peer is None or self._peer.device_id != peer.device_id:
            self._peer = peer
            self._videos = []
            self._load()

    def _on_device(self, index: int) -> None:
        peer = self.device_box.itemData(index, Qt.ItemDataRole.UserRole + 1)
        if isinstance(peer, PeerEndpoint):
            self._peer = peer
            self._videos = []
            self._cards.clear()
            self._load()

    def _on_search(self, text: str) -> None:
        self._search = text.strip().lower()
        self._render()

    def _load(self) -> None:
        peer = self._peer
        if peer is None:
            self.refresh()
            return
        self.meta_label.setText(f"Loading shareable videos from {peer.device_name}…")
        self.empty_holder.set_title("Loading remote library")
        self.empty_holder.set_body("Contacting the trusted device over your local network.")
        self.empty_holder.setVisible(not self._videos)
        self.grid.setVisible(bool(self._videos))

        async def job():
            try:
                videos = await self.manager.remote_videos(peer)
            except Exception as exc:  # noqa: BLE001
                self._show_error(peer, exc)
                return
            self._videos = videos
            self.meta_label.setText(
                f"{len(videos)} shareable title(s) on {peer.device_name}  ·  "
                f"{format_bytes(sum(int(v.get('size_bytes') or 0) for v in videos))} total  ·  "
                "paths are never exposed"
            )
            self._render()

        run_async(job(), on_error=lambda exc: self._show_error(peer, exc))

    def _show_error(self, peer: PeerEndpoint, exc: Exception) -> None:
        self._videos = []
        self.grid.set_widgets([])
        self.grid.setVisible(False)
        message = str(exc)
        lowered = message.lower()
        if "reject" in lowered or "pair" in lowered or "auth" in lowered:
            title = "This device no longer trusts this computer"
            body = "Revoke and pair again from Nearby Devices to restore access."
        elif "reach" in lowered or "connect" in lowered or "timeout" in lowered:
            title = f"{peer.device_name} is offline"
            body = "The device may have left the network. Check that PYRAVUE is running there."
        else:
            title = "Could not load the remote library"
            body = message
        self.meta_label.setText("")
        self.empty_holder.set_title(title)
        self.empty_holder.set_body(body + " No cached measurements are shown as live data.")
        self.empty_holder.setVisible(True)
        show_toast(self, title, "red")

    def _visible(self) -> list[dict]:
        if not self._search:
            return self._videos
        needle = self._search
        return [
            video
            for video in self._videos
            if needle
            in " ".join(
                str(video.get(key) or "") for key in ("title", "filename", "rights_label")
            ).lower()
        ]

    def _render(self) -> None:
        videos = self._visible()
        cards: list[RemoteVideoCard] = []
        self._cards = {}
        for video in videos:
            card = RemoteVideoCard(video, on_download=self._download)
            card.set_manager(self.manager)
            try:
                card_id = int(video.get("id") or 0)
            except (TypeError, ValueError):
                card_id = 0
            self._cards[card_id] = card
            cards.append(card)
        self.grid.set_widgets(cards)
        self.grid.setVisible(bool(cards))
        if not cards and self._videos:
            self.empty_holder.set_title("No titles match your search")
            self.empty_holder.set_body("Try a different word or clear the search box.")
            self.empty_holder.setVisible(True)
        elif cards:
            self.empty_holder.setVisible(False)
        else:
            self.empty_holder.set_title(f"{self._peer.device_name if self._peer else 'Peer'} has nothing shared")
            self.empty_holder.set_body(
                "The other computer has no videos marked shareable. Ask its owner to enable "
                "sharing for a title in My Library."
            )
            self.empty_holder.setVisible(True)

    def _download(self, video: dict) -> None:
        peer = self._peer
        if peer is None:
            return
        try:
            card = self._cards[int(video.get("id") or 0)]
        except (KeyError, TypeError, ValueError):
            card = None
        if card is not None:
            card.set_busy("Starting verified download…")

        def progress(downloaded: int, total: int) -> None:
            if card is not None:
                card.set_progress(downloaded, total)

        async def job():
            try:
                result = await self.manager.download_video(
                    peer, video, on_progress=progress
                )
            except Exception as exc:  # noqa: BLE001
                if card is not None:
                    card.set_error(f"Download failed: {exc}")
                show_toast(self, f"Download failed: {exc}", "red")
                return
            if card is not None:
                card.mark_complete(result.path)
            show_toast(
                self,
                f"Downloaded and verified {os.path.basename(result.path)}",
                "green",
            )

        show_toast(self, "Download queued — progress appears in Transfers", "blue")
        run_async(job(), on_error=lambda exc: show_toast(self, f"Download failed: {exc}", "red"))

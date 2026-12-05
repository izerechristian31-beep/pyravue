"""My Library, Watchlist, and Continue Watching screens."""

from __future__ import annotations

import os
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..player import PlayerDialog
from ..user_state import (
    get_continue_entries,
    get_watchlist,
    record_continue,
    remove_continue,
    set_watchlist,
    toggle_watchlist,
)
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    ResponsiveGrid,
    SectionHeader,
    SegmentedControl,
    StatCard,
    VideoCard,
    badge,
    format_bytes,
    format_duration,
    hbox,
    icon_button,
    label,
    open_folder,
    short_hash,
    vbox,
)
from .base import Page

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v",
    ".mpg", ".mpeg", ".wmv", ".flv", ".ts", ".m2ts", ".ogv",
}


def _is_video(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in VIDEO_EXTENSIONS


def _play(page: QWidget, manager: NetworkManager, video: dict, path: Optional[str] = None) -> None:
    target = path or str(video.get("path") or "")
    if not target or not os.path.isfile(target):
        show_toast(page, "That file is no longer available at its catalogued location", "red")
        return
    dialog = PlayerDialog(manager, video, target, page.window())
    dialog.exec()
    refresh = getattr(page, "refresh", None)
    if callable(refresh):
        refresh()


class VideoDetailsDialog(QDialog):
    def __init__(self, manager: NetworkManager, video: dict, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.video = dict(video)
        self.setWindowTitle(f"PYRAVUE — {self.video.get('title') or 'Video details'}")
        self.setMinimumWidth(520)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(IconTile("film", color=theme.P.primary, size=48))
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title_box.addWidget(label(str(self.video.get("title") or "Untitled"), "h2"))
        title_box.addWidget(label(os.path.basename(str(self.video.get("path") or "")), "muted"))
        top.addLayout(title_box, 1)
        top.addWidget(
            badge("Shareable", "green") if self.video.get("shareable") else badge("Private", "gray")
        )
        root.addLayout(top)

        for key, value in (
            ("Size", format_bytes(self.video.get("size_bytes"))),
            ("Duration", format_duration(self.video.get("duration_sec"))),
            ("Rights / licence", self.video.get("rights_label") or "Not labelled"),
            ("SHA-256", self.video.get("sha256") or "Not computed yet"),
            ("Added", self.video.get("added_at") or "Unknown"),
            ("File", self.video.get("path") or "—"),
            (
                "Availability",
                "Available on this device"
                if os.path.isfile(str(self.video.get("path") or ""))
                else "Missing from disk",
            ),
        ):
            row = QHBoxLayout()
            row.setSpacing(12)
            caption = label(key.upper(), "dim")
            caption.setFixedWidth(140)
            row.addWidget(caption)
            row.addWidget(label(str(value), "muted", wrap=True, selectable=True), 1)
            root.addLayout(row)

        note = label(
            "Video files are catalogued by integer ID; peers never receive local paths. "
            "Only shareable titles are advertised.",
            "dim",
            wrap=True,
        )
        root.addWidget(note)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        play = QPushButton("Play")
        play.setProperty("variant", "primary")
        play.clicked.connect(self._play)
        actions.addWidget(play)

        share = QPushButton(
            "Make private" if self.video.get("shareable") else "Make shareable"
        )
        share.setProperty("variant", "outline")
        share.clicked.connect(self._toggle_share)
        actions.addWidget(share)

        watch = QPushButton("Watchlist")
        watch.setProperty("variant", "ghost")
        watch.clicked.connect(self._watch)
        actions.addWidget(watch)

        folder = QPushButton("Open folder")
        folder.setProperty("variant", "ghost")
        folder.clicked.connect(
            lambda: open_folder(os.path.dirname(str(self.video.get("path") or "")))
        )
        actions.addWidget(folder)
        actions.addStretch(1)
        root.addLayout(actions)

    def _play(self) -> None:
        path = str(self.video.get("path") or "")
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "File unavailable", "The file no longer exists at this path.")
            return
        PlayerDialog(self.manager, self.video, path, self).exec()

    def _toggle_share(self) -> None:
        try:
            video_id = int(self.video["id"])
        except (KeyError, TypeError, ValueError):
            return
        new_value = not bool(self.video.get("shareable"))
        self.manager.library.set_shareable(video_id, new_value)
        self.video["shareable"] = int(new_value)
        show_toast(self, "Sharing enabled" if new_value else "Sharing disabled", "green" if new_value else "gray")
        self.accept()

    def _watch(self) -> None:
        try:
            added = toggle_watchlist(self.manager.config, int(self.video["id"]))
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Added to Watchlist" if added else "Removed from Watchlist", "violet")


class VideoRow(Card):
    """Compact list-view row for the local library."""

    def __init__(
        self,
        video: dict,
        *,
        on_play: Callable[[], None],
        on_details: Callable[[], None],
        menu_actions: list[tuple[str, Callable[[], None]]],
        parent=None,
    ):
        super().__init__(interactive=True, parent=parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(12)
        layout.addWidget(IconTile("film", color=theme.P.primary, size=40))

        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        text_box.addWidget(label(str(video.get("title") or "Untitled"), "h3"))
        meta = "  ·  ".join(
            part
            for part in (
                format_duration(video.get("duration_sec")),
                format_bytes(video.get("size_bytes")),
                os.path.basename(str(video.get("path") or "")),
            )
            if part
        )
        text_box.addWidget(label(meta, "muted"))
        layout.addLayout(text_box, 1)

        layout.addWidget(
            badge("Shareable", "green") if video.get("shareable") else badge("Private", "gray")
        )
        if video.get("sha256"):
            layout.addWidget(badge("SHA-256", "violet"))

        play = QPushButton("Play")
        play.setProperty("variant", "outline")
        play.clicked.connect(on_play)
        layout.addWidget(play)

        details = QPushButton("Details")
        details.setProperty("variant", "ghost")
        details.clicked.connect(on_details)
        layout.addWidget(details)

        more = icon_button("more", tooltip="More actions")
        more.clicked.connect(lambda: self._menu(menu_actions))
        layout.addWidget(more)

    def _menu(self, actions: list[tuple[str, Callable[[], None]]]) -> None:
        from PySide6.QtWidgets import QMenu

        if not actions:
            return
        menu = QMenu(self)
        for text, callback in actions:
            menu.addAction(text, callback)
        menu.exec(self.cursor().pos())


class LibraryPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "My Library",
            "Catalogue, organise and choose exactly which videos your trusted devices can see.",
        )
        self.setObjectName("LibraryPage")
        self._videos: list[dict] = []
        self._search = ""
        self._filter = "All titles"
        self._sort = "Recently added"
        self._view = 0

        refresh_button = QPushButton("Refresh")
        refresh_button.setProperty("variant", "outline")
        refresh_button.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        refresh_button.clicked.connect(self.refresh)
        self.add_action(refresh_button)

        folder_button = QPushButton("Import folder")
        folder_button.setProperty("variant", "outline")
        folder_button.setIcon(theme.icon("folder", theme.P.text_muted, 15))
        folder_button.clicked.connect(self._import_folder)
        self.add_action(folder_button)

        add_button = QPushButton("Add videos")
        add_button.setProperty("variant", "primary")
        add_button.setIcon(theme.icon("plus", "#FFFFFF", 15))
        add_button.clicked.connect(self._add_files)
        self.add_action(add_button)

        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(12)
        self.stat_titles = StatCard("film", "Titles catalogued", "0", tone=theme.P.primary)
        self.stat_shared = StatCard("upload", "Shareable", "0", tone=theme.P.green)
        self.stat_storage = StatCard("storage", "Library size", "0 B", tone=theme.P.violet)
        self.stat_missing = StatCard("info", "Missing files", "0", tone=theme.P.amber)
        for card in (self.stat_titles, self.stat_shared, self.stat_storage, self.stat_missing):
            self.stats_row.addWidget(card, 1)
        self.add_layout(self.stats_row)

        controls = Card()
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(13, 10, 13, 10)
        controls_layout.setSpacing(10)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search titles, filenames or licences…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search)
        controls_layout.addWidget(self.search_input, 1)

        self.filter_box = QComboBox()
        self.filter_box.addItems(["All titles", "Shareable only", "Private only"])
        self.filter_box.currentTextChanged.connect(self._on_filter)
        controls_layout.addWidget(self.filter_box)

        self.sort_box = QComboBox()
        self.sort_box.addItems(
            ["Recently added", "Title A–Z", "Largest first", "Longest first"]
        )
        self.sort_box.currentTextChanged.connect(self._on_sort)
        controls_layout.addWidget(self.sort_box)

        self.view_toggle = SegmentedControl(
            [("Grid", "grid"), ("List", "list")]
        )
        self.view_toggle.changed.connect(self._on_view)
        controls_layout.addWidget(self.view_toggle)
        self.add(controls)

        self.result_label = label("", "dim")
        self.add(self.result_label)

        self.grid = ResponsiveGrid(min_column_width=208, spacing=14)
        self.add(self.grid)

        self.list_holder = QWidget()
        self.list_layout = QVBoxLayout(self.list_holder)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(8)
        self.list_holder.setVisible(False)
        self.add(self.list_holder)

        self.empty_holder = EmptyState(
            "film",
            "Your library is empty",
            "Add individual video files or import a folder. Files are hashed locally so "
            "transfers can be verified. Nothing is advertised until you mark it shareable.",
            action_text="Add videos",
            on_action=self._add_files,
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(6000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.refresh()

    # ------------------------------------------------------------------
    def _tick(self) -> None:
        if self.isVisible():
            self.refresh()

    def _on_search(self, text: str) -> None:
        self._search = text.strip().lower()
        self._render()

    def _on_filter(self, text: str) -> None:
        self._filter = text
        self._render()

    def _on_sort(self, text: str) -> None:
        self._sort = text
        self._render()

    def _on_view(self, index: int) -> None:
        self._view = index
        self._render()

    def _add_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Add videos to PYRAVUE",
            os.path.expanduser("~"),
            "Video files (*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.mpg *.mpeg *.wmv *.flv *.ts *.ogv);;All files (*)",
        )
        self._ingest(paths)

    def _import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Import a video folder", os.path.expanduser("~")
        )
        if not folder:
            return
        paths: list[str] = []
        for root, _dirs, files in os.walk(folder):
            for name in files:
                candidate = os.path.join(root, name)
                if _is_video(candidate):
                    paths.append(candidate)
            if len(paths) >= 500:
                break
        if not paths:
            show_toast(self, "No video files found in that folder", "amber")
            return
        self._ingest(paths)

    def _ingest(self, paths: list[str]) -> None:
        if not paths:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        added = 0
        failures = 0
        try:
            for path in paths:
                try:
                    self.manager.library.add_video(path, shareable=True)
                    added += 1
                except Exception:  # noqa: BLE001 - per-file failures are expected
                    failures += 1
        finally:
            QApplication.restoreOverrideCursor()
        message = f"Added {added} video(s)"
        if failures:
            message += f" · {failures} skipped"
        show_toast(self, message, "green" if added else "amber")
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self._videos = self.manager.library.list_videos()
        shareable = [video for video in self._videos if video.get("shareable")]
        total = sum(int(video.get("size_bytes") or 0) for video in self._videos)
        missing = sum(
            1 for video in self._videos if not os.path.isfile(str(video.get("path") or ""))
        )
        self.stat_titles.set_value(str(len(self._videos)), f"{len(shareable)} shared")
        self.stat_shared.set_value(str(len(shareable)), "visible to peers")
        self.stat_storage.set_value(format_bytes(total), "on this device")
        self.stat_missing.set_value(str(missing), "needs attention" if missing else "all present")
        self._render()

    def _visible_videos(self) -> list[dict]:
        videos = list(self._videos)
        if self._filter == "Shareable only":
            videos = [video for video in videos if video.get("shareable")]
        elif self._filter == "Private only":
            videos = [video for video in videos if not video.get("shareable")]
        if self._search:
            needle = self._search

            def matches(video: dict) -> bool:
                haystack = " ".join(
                    str(video.get(key) or "")
                    for key in ("title", "path", "rights_label")
                ).lower()
                return needle in haystack

            videos = [video for video in videos if matches(video)]
        if self._sort == "Title A–Z":
            videos.sort(key=lambda video: str(video.get("title") or "").lower())
        elif self._sort == "Largest first":
            videos.sort(key=lambda video: int(video.get("size_bytes") or 0), reverse=True)
        elif self._sort == "Longest first":
            videos.sort(key=lambda video: float(video.get("duration_sec") or 0), reverse=True)
        return videos

    def _render(self) -> None:
        videos = self._visible_videos()
        total = len(self._videos)
        self.result_label.setText(
            f"Showing {len(videos)} of {total} title(s)"
            + (f"  ·  filter: {self._filter}" if self._filter != "All titles" else "")
        )
        has_any = bool(videos)
        self.empty_holder.setVisible(not has_any)
        if not has_any:
            self.grid.set_widgets([])
            self._clear_list()
            self.grid.setVisible(False)
            self.list_holder.setVisible(False)
            if total == 0:
                self.empty_holder.set_title("Your library is empty")
                self.empty_holder.set_body(
                    "Add individual video files or import a folder. Files are hashed locally "
                    "so transfers can be verified. Nothing is advertised until you mark it shareable."
                )
            else:
                self.empty_holder.set_title("No titles match")
                self.empty_holder.set_body(
                    "Try clearing the search box or changing the filter."
                )
            return

        if self._view == 0:
            self.list_holder.setVisible(False)
            self.grid.setVisible(True)
            self.grid.set_widgets([self._card(video) for video in videos])
        else:
            self.grid.setVisible(False)
            self.list_holder.setVisible(True)
            self._clear_list()
            for video in videos:
                self.list_layout.addWidget(
                    VideoRow(
                        video,
                        on_play=lambda item=video: _play(self, self.manager, item),
                        on_details=lambda item=video: self._show_details(item),
                        menu_actions=self._menu_actions(video),
                    )
                )
            self.list_layout.addStretch(1)

    def _clear_list(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _card(self, video: dict) -> VideoCard:
        return VideoCard(
            video,
            subtitle=str(video.get("rights_label") or "Local video"),
            badges=[("Shareable", "green")] if video.get("shareable") else [("Private", "gray")],
            on_click=lambda item: self._show_details(item),
            menu_actions=self._menu_actions(video),
        )

    def _menu_actions(self, video: dict) -> list[tuple[str, Callable[[], None]]]:
        return [
            ("Play", lambda: _play(self, self.manager, video)),
            ("Details", lambda: self._show_details(video)),
            (
                "Remove from Watchlist" if self._in_watchlist(video) else "Add to Watchlist",
                lambda: self._watch(video),
            ),
            (
                "Make private" if video.get("shareable") else "Make shareable",
                lambda: self._toggle_share(video),
            ),
            ("Open folder", lambda: open_folder(os.path.dirname(str(video.get("path") or "")))),
        ]

    def _in_watchlist(self, video: dict) -> bool:
        try:
            return int(video.get("id") or 0) in get_watchlist(self.manager.config)
        except (TypeError, ValueError):
            return False

    def _show_details(self, video: dict) -> None:
        dialog = VideoDetailsDialog(self.manager, video, self.window())
        dialog.exec()
        self.refresh()

    def _watch(self, video: dict) -> None:
        try:
            added = toggle_watchlist(self.manager.config, int(video["id"]))
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Added to Watchlist" if added else "Removed from Watchlist", "violet")
        self.refresh()

    def _toggle_share(self, video: dict) -> None:
        try:
            video_id = int(video["id"])
        except (KeyError, TypeError, ValueError):
            return
        new_value = not bool(video.get("shareable"))
        self.manager.library.set_shareable(video_id, new_value)
        show_toast(
            self,
            "Sharing enabled for this title" if new_value else "Title is now private",
            "green" if new_value else "gray",
        )
        self.refresh()


class WatchlistPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Watchlist",
            "Titles you saved for later. Watchlists are stored locally on this device.",
        )
        self.setObjectName("WatchlistPage")
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setProperty("variant", "outline")
        self.refresh_button.setIcon(theme.icon("refresh", theme.P.text_muted, 15))
        self.refresh_button.clicked.connect(self.refresh)
        self.add_action(self.refresh_button)

        filter_row = QHBoxLayout()
        self.filter_row = filter_row
        self.add_layout(filter_row)

        self.grid = ResponsiveGrid(min_column_width=208, spacing=14)
        self.add(self.grid)
        self.empty_holder = EmptyState(
            "bookmark",
            "Your watchlist is empty",
            "Open a video's menu and choose Add to Watchlist. Saved titles stay local "
            "and are never uploaded anywhere.",
            action_text="Browse library",
            on_action=lambda: self._go("library"),
            tone=theme.P.violet,
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)
        self.add_stretch()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def refresh(self) -> None:
        ids = set(get_watchlist(self.manager.config))
        videos = [v for v in self.manager.library.list_videos() if int(v["id"]) in ids]
        self._render(videos)

    def _render(self, videos: list[dict]) -> None:
        self.grid.set_widgets(
            [
                VideoCard(
                    video,
                    subtitle=str(video.get("rights_label") or "Saved locally"),
                    on_click=lambda item: self._details(item),
                    menu_actions=[
                        ("Play", lambda item=video: _play(self, self.manager, item)),
                        ("Details", lambda item=video: self._details(item)),
                        ("Remove from Watchlist", lambda item=video: self._remove(item)),
                        (
                            "Open folder",
                            lambda item=video: open_folder(
                                os.path.dirname(str(item.get("path") or ""))
                            ),
                        ),
                    ],
                )
                for video in videos
            ]
        )
        self.grid.setVisible(bool(videos))
        self.empty_holder.setVisible(not videos)

    def _details(self, video: dict) -> None:
        VideoDetailsDialog(self.manager, video, self.window()).exec()
        self.refresh()

    def _remove(self, video: dict) -> None:
        try:
            set_watchlist(
                self.manager.config,
                [value for value in get_watchlist(self.manager.config) if value != int(video["id"])],
            )
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Removed from Watchlist", "gray")
        self.refresh()


class ContinueWatchingPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Continue Watching",
            "Local resume points. Cross-device synchronisation is planned and is clearly "
            "marked until it can be verified.",
        )
        self.setObjectName("ContinueWatchingPage")
        sync_badge = badge("Local only · sync planned", "amber")
        self.add_action(sync_badge)

        clear_button = QPushButton("Clear list")
        clear_button.setProperty("variant", "outline")
        clear_button.clicked.connect(self._clear)
        self.add_action(clear_button)

        self.rows = QVBoxLayout()
        self.rows.setSpacing(10)
        self.add_layout(self.rows)

        self.empty_holder = EmptyState(
            "play",
            "Nothing in progress",
            "Start a video and PYRAVUE keeps a local resume point. Continue Watching will "
            "list unfinished titles here.",
            action_text="Browse library",
            on_action=lambda: self._go("library"),
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)
        self.add_stretch()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def _clear(self) -> None:
        from ..user_state import clear_continue

        clear_continue(self.manager.config)
        show_toast(self, "Continue Watching cleared", "gray")
        self.refresh()

    def refresh(self) -> None:
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        videos = {int(video["id"]): video for video in self.manager.library.list_videos()}
        entries = get_continue_entries(self.manager.config)
        shown = 0
        for entry in entries:
            video = videos.get(int(entry.get("video_id") or 0))
            if not video:
                continue
            duration = float(entry.get("duration") or video.get("duration_sec") or 0)
            position = float(entry.get("position") or 0)
            ratio = position / duration if duration else 0.0
            self.rows.addWidget(self._row(video, entry, ratio))
            shown += 1
        self.empty_holder.setVisible(shown == 0)

    def _row(self, video: dict, entry: dict, ratio: float) -> Card:
        card = Card()
        layout = QHBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(13)
        layout.addWidget(IconTile("play", color=theme.P.primary, size=44))

        text = QVBoxLayout()
        text.setSpacing(4)
        text.addWidget(label(str(video.get("title") or "Untitled"), "h3"))
        position = float(entry.get("position") or 0)
        duration = float(entry.get("duration") or video.get("duration_sec") or 0)
        text.addWidget(
            label(
                f"Resume at {format_duration(position)} of {format_duration(duration)} "
                f"· {int(ratio * 100)}% watched",
                "muted",
            )
        )
        from PySide6.QtWidgets import QProgressBar

        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(int(max(0.0, min(1.0, ratio)) * 1000))
        bar.setTextVisible(False)
        text.addWidget(bar)
        text.addWidget(label("Last watched on this device", "dim"))
        layout.addLayout(text, 1)

        resume = QPushButton("Resume")
        resume.setProperty("variant", "primary")
        resume.clicked.connect(lambda: _play(self, self.manager, video))
        layout.addWidget(resume)

        remove = QPushButton("Remove")
        remove.setProperty("variant", "ghost")
        remove.clicked.connect(lambda: self._remove(video))
        layout.addWidget(remove)
        return card

    def _remove(self, video: dict) -> None:
        try:
            remove_continue(self.manager.config, int(video["id"]))
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Removed from Continue Watching", "gray")
        self.refresh()

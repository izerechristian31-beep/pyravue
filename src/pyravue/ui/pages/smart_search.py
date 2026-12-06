"""Natural-language local search across the library and legitimate providers."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..player import PlayerDialog
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    SectionHeader,
    badge,
    format_bytes,
    format_duration,
    label,
)
from .base import Page


SUGGESTIONS = [
    "public domain films under 60 minutes",
    "shareable documentaries",
    "open licence videos about space",
    "my library recently added",
]


class SmartSearchPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Smart Search",
            "Ask for what you want in plain words. PYRAVUE uses a small local rule engine "
            "over your catalogue and legitimate provider indexes — no cloud model, no upload.",
        )
        self.setObjectName("SmartSearchPage")
        self._last_result: Optional[dict] = None

        self.add_action(badge("Local rules", "violet"))

        hero = Card(glass=True)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(22, 19, 22, 19)
        hero_layout.setSpacing(11)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        title_row.addWidget(IconTile("search", color=theme.P.primary, size=42))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label("Describe the video", "h2"))
        text.addWidget(
            label(
                "Understood filters: duration (under/over N minutes), shareable, private, "
                "public domain, open licence, local only, provider only.",
                "muted",
                wrap=True,
            )
        )
        title_row.addLayout(text, 1)
        hero_layout.addLayout(title_row)

        row = QHBoxLayout()
        row.setSpacing(9)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "e.g. public domain films under 60 minutes that are shareable"
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumHeight(42)
        self.search_input.returnPressed.connect(self._run_search)
        row.addWidget(self.search_input, 1)
        search_button = QPushButton("Search")
        search_button.setProperty("variant", "primary")
        search_button.setIcon(theme.icon("search", "#FFFFFF", 15))
        search_button.clicked.connect(self._run_search)
        row.addWidget(search_button)
        hero_layout.addLayout(row)

        examples = QHBoxLayout()
        examples.setSpacing(7)
        examples.addWidget(label("TRY", "dim"))
        for text_value in SUGGESTIONS:
            chip = QPushButton(text_value)
            chip.setProperty("variant", "chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, value=text_value: self._use(value))
            examples.addWidget(chip)
        examples.addStretch(1)
        hero_layout.addLayout(examples)
        self.add(hero)

        self.explanation = label(
            "Search is deterministic and explains every result it returns.", "dim", wrap=True
        )
        self.add(self.explanation)

        self.result_header = SectionHeader("Results", "Matched locally by title and metadata.")
        self.result_header.setVisible(False)
        self.add(self.result_header)
        self.result_layout = QVBoxLayout()
        self.result_layout.setSpacing(9)
        self.add_layout(self.result_layout)

        self.empty_holder = EmptyState(
            "search",
            "Search your library and trusted catalogues",
            "Try a phrase such as “documentaries under 90 minutes” or “shareable public "
            "domain films”. Provider results always open the official source.",
            tone=theme.P.primary,
        )
        self.add(self.empty_holder)

        self.no_results = EmptyState(
            "info",
            "No matches",
            "Try fewer words or remove a licence/duration filter. PYRAVUE does not invent "
            "titles or silently widen your query.",
            tone=theme.P.amber,
        )
        self.add(self.no_results)
        self.no_results.setVisible(False)

        history_header = SectionHeader("Recent searches", "Stored only in the local database.")
        self.add(history_header)
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(6)
        self.add_layout(self.history_layout)
        self.history_empty = label("No searches yet.", "muted")
        self.add(self.history_empty)
        self.add_stretch()

        self._render_history()

    # ------------------------------------------------------------------
    def _use(self, value: str) -> None:
        self.search_input.setText(value)
        self._run_search()

    def _run_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            show_toast(self, "Enter a phrase to search", "amber")
            self.search_input.setFocus()
            return
        try:
            result = self.manager.search_service.search(query)
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Search failed: {exc}", "red")
            return
        self._last_result = result
        self.explanation.setText(str(result.get("explanation") or ""))
        self._render(result)
        self._render_history()

    def _render(self, result: dict) -> None:
        while self.result_layout.count():
            item = self.result_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        results = list(result.get("results") or [])
        self.empty_holder.setVisible(False)
        self.no_results.setVisible(not results)
        self.result_header.setVisible(bool(results))
        self.result_header.set_subtitle(f"{len(results)} match(es) · ranked locally")
        for item in results:
            self.result_layout.addWidget(self._result_card(item))

    def _result_card(self, result: dict) -> Card:
        card = Card(interactive=True)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(12)
        kind = str(result.get("kind") or "local")
        icon = "film" if kind == "local" else "compass"
        tone = theme.P.primary if kind == "local" else theme.P.violet
        layout.addWidget(IconTile(icon, color=tone, size=42))

        text = QVBoxLayout()
        text.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(label(str(result.get("title") or "Untitled"), "h3"))
        title_row.addWidget(
            badge("Local library", "blue") if kind == "local" else badge("Official provider", "violet")
        )
        title_row.addStretch(1)
        text.addLayout(title_row)
        text.addWidget(label(str(result.get("description") or ""), "muted", wrap=True))

        meta_parts = [str(result.get("rights") or "Rights not labelled")]
        local_video = result.get("video")
        if isinstance(local_video, dict):
            if local_video.get("size_bytes"):
                meta_parts.append(format_bytes(local_video["size_bytes"]))
            if local_video.get("duration_sec"):
                meta_parts.append(format_duration(local_video["duration_sec"]))
        text.addWidget(label("  ·  ".join(meta_parts), "dim", wrap=True))
        reason = str(result.get("reason") or "")
        if reason:
            text.addWidget(label(f"Why: {reason}", "dim", wrap=True))
        layout.addLayout(text, 1)

        if kind == "local" and isinstance(local_video, dict):
            play = QPushButton("Play")
            play.setProperty("variant", "outline")
            play.clicked.connect(lambda _=False, video=local_video: self._play(video))
            layout.addWidget(play)
        else:
            provider = result.get("provider") if isinstance(result.get("provider"), dict) else {}
            url = str(provider.get("url") or "")
            open_button = QPushButton("Open official source")
            open_button.setProperty("variant", "outline")
            open_button.setEnabled(bool(url))
            open_button.clicked.connect(
                lambda _=False, target=url: QDesktopServices.openUrl(QUrl(target))
            )
            layout.addWidget(open_button)
        return card

    def _play(self, video: dict) -> None:
        path = str(video.get("path") or "")
        if not path or not os.path.isfile(path):
            show_toast(self, "That file is no longer available", "red")
            return
        PlayerDialog(self.manager, video, path, self.window()).exec()

    def _render_history(self) -> None:
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        try:
            rows = self.manager.search_service.history(limit=6)
        except Exception:  # noqa: BLE001
            rows = []
        self.history_empty.setVisible(not rows)
        for row in rows:
            button = QPushButton(
                f"{row.get('query')}  ·  {int(row.get('result_count') or 0)} result(s)"
            )
            button.setProperty("variant", "ghost")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("QPushButton { text-align: left; padding: 6px 10px; }")
            button.clicked.connect(
                lambda _=False, query=str(row.get("query") or ""): self._use(query)
            )
            self.history_layout.addWidget(button)

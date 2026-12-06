"""Local subtitle import, preview and playback preferences."""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..user_state import load_preference, save_preference
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    SectionHeader,
    badge,
    label,
)
from .base import Page


SIZE_CHOICES = [
    ("Small", 16),
    ("Medium", 22),
    ("Large", 30),
    ("Extra large", 40),
]


def _format_cue_time(value: float) -> str:
    total = max(0, int(value))
    return f"{total // 60}:{total % 60:02d}"


class SubtitlesPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Subtitles",
            "Import SRT or WebVTT files that already exist on this computer. PYRAVUE never "
            "fetches subtitles from third-party services.",
        )
        self.setObjectName("SubtitlesPage")
        self._videos: list[dict] = []
        self._tracks: list[dict] = []
        self._preview_track: Optional[int] = None

        self.import_button = QPushButton("Import subtitles")
        self.import_button.setProperty("variant", "primary")
        self.import_button.setIcon(theme.icon("folder", "#FFFFFF", 15))
        self.import_button.clicked.connect(self._import)
        self.add_action(self.import_button)

        refresh = QPushButton("Refresh")
        refresh.setProperty("variant", "outline")
        refresh.clicked.connect(self.refresh)
        self.add_action(refresh)

        controls = Card()
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(15, 12, 15, 12)
        controls_layout.setSpacing(11)
        controls_layout.addWidget(IconTile("eye", color=theme.primary(), size=36))
        controls_layout.addWidget(label("Video", "muted"))
        self.video_box = QComboBox()
        self.video_box.setMinimumWidth(330)
        self.video_box.currentIndexChanged.connect(self._on_video)
        controls_layout.addWidget(self.video_box, 1)
        controls_layout.addWidget(badge("SRT + VTT", "blue"))
        self.add(controls)

        settings = Card()
        settings_layout = QHBoxLayout(settings)
        settings_layout.setContentsMargins(16, 13, 16, 13)
        settings_layout.setSpacing(12)
        settings_layout.addWidget(label("Playback defaults", "h3"))
        settings_layout.addSpacing(6)
        settings_layout.addWidget(label("Delay", "muted"))
        self.delay = QSpinBox()
        self.delay.setRange(-10000, 10000)
        self.delay.setSingleStep(100)
        self.delay.setSuffix(" ms")
        self.delay.setFixedWidth(120)
        self.delay.setValue(int(load_preference(self.manager.config, "subtitle_delay_ms", 0) or 0))
        self.delay.valueChanged.connect(self._save_defaults)
        settings_layout.addWidget(self.delay)
        settings_layout.addWidget(label("Size", "muted"))
        self.size_box = QComboBox()
        for text, _value in SIZE_CHOICES:
            self.size_box.addItem(text)
        saved_size = int(load_preference(self.manager.config, "subtitle_size", 22) or 22)
        for index, (_text, value) in enumerate(SIZE_CHOICES):
            if value == saved_size:
                self.size_box.setCurrentIndex(index)
                break
        self.size_box.currentIndexChanged.connect(self._save_defaults)
        settings_layout.addWidget(self.size_box)
        settings_layout.addStretch(1)
        settings_layout.addWidget(
            label("Applied by the cinema player for local subtitle overlays.", "dim")
        )
        self.add(settings)

        columns = QHBoxLayout()
        columns.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(
            SectionHeader(
                "Imported tracks",
                "Stored as file references, not copied subtitle text.",
            )
        )
        self.track_layout = QVBoxLayout()
        self.track_layout.setSpacing(8)
        left.addLayout(self.track_layout)
        self.track_empty = EmptyState(
            "eye",
            "No subtitles for this video",
            "Choose a video above, then import an SRT or WebVTT file from this computer. "
            "Broken files are rejected before any metadata is stored.",
            action_text="Import subtitles",
            on_action=self._import,
            compact=True,
        )
        left.addWidget(self.track_empty)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(
            SectionHeader("Cue preview", "First 30 parsed cues from the selected track.")
        )
        self.preview_card = Card()
        self.preview_layout = QVBoxLayout(self.preview_card)
        self.preview_layout.setContentsMargins(15, 14, 15, 14)
        self.preview_layout.setSpacing(7)
        self.preview_placeholder = label(
            "Select Preview on a track to inspect parsed timing and text.", "muted", wrap=True
        )
        self.preview_layout.addWidget(self.preview_placeholder)
        right.addWidget(self.preview_card)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(430)
        columns.addWidget(right_wrap)
        self.add_layout(columns, 1)
        self.add_stretch()

        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        videos = self.manager.library.list_videos()
        current = self.video_box.currentData()
        self._videos = videos
        self.video_box.blockSignals(True)
        self.video_box.clear()
        for video in videos:
            self.video_box.addItem(str(video.get("title") or "Untitled"), int(video.get("id") or 0))
        if current is not None:
            index = self.video_box.findData(current)
            if index >= 0:
                self.video_box.setCurrentIndex(index)
        self.video_box.blockSignals(False)
        self.import_button.setEnabled(bool(videos))
        if not videos:
            self._tracks = []
            self._render_tracks()
            self.track_empty.set_title("Import a video first")
            self.track_empty.set_body(
                "Subtitles are attached to catalogued local videos. Add a video in My Library, "
                "then return here."
            )
            return
        self._on_video()

    def _on_video(self) -> None:
        video_id = self.video_box.currentData()
        if video_id is None:
            self._tracks = []
        else:
            try:
                self._tracks = self.manager.subtitles.list_for(int(video_id))
            except Exception as exc:  # noqa: BLE001
                self._tracks = []
                show_toast(self, f"Could not read subtitle tracks: {exc}", "red")
        self._preview_track = None
        self._clear_preview()
        self._render_tracks()

    def _render_tracks(self) -> None:
        while self.track_layout.count():
            item = self.track_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.track_empty.setVisible(not self._tracks)
        if not self._tracks:
            if self.video_box.count():
                self.track_empty.set_title("No subtitles for this video")
                self.track_empty.set_body(
                    "Import an SRT or WebVTT file stored on this computer. The file stays "
                    "where it is; only its path and metadata are stored."
                )
            return
        for track in self._tracks:
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(13, 11, 13, 11)
            layout.setSpacing(10)
            layout.addWidget(IconTile("eye", color=theme.primary(), size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(str(track.get("label") or "Subtitle track"), "h3"))
            language = str(track.get("language") or "").upper() or "Language not detected"
            text.addWidget(
                label(
                    f"{language} · {str(track.get('format') or '').upper()} · "
                    f"{os.path.basename(str(track.get('path') or ''))}",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            if str(track.get("language") or "").lower() in {"en", "eng"}:
                layout.addWidget(badge("English", "green"))
            preview = QPushButton("Preview")
            preview.setProperty("variant", "outline")
            preview.clicked.connect(
                lambda _=False, track_id=int(track.get("id") or 0): self._preview(track_id)
            )
            layout.addWidget(preview)
            remove = QPushButton("Remove")
            remove.setProperty("variant", "danger")
            remove.clicked.connect(
                lambda _=False, track_id=int(track.get("id") or 0): self._remove(track_id)
            )
            layout.addWidget(remove)
            self.track_layout.addWidget(card)

    def _import(self) -> None:
        if not self.video_box.count():
            show_toast(self, "Add a video to the library first", "amber")
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import subtitle files",
            os.path.expanduser("~"),
            "Subtitle files (*.srt *.vtt);;All files (*)",
        )
        if not paths:
            return
        video_id = int(self.video_box.currentData() or 0)
        imported = 0
        errors: list[str] = []
        for path in paths:
            try:
                self.manager.subtitles.import_file(video_id, path)
                imported += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{os.path.basename(path)}: {exc}")
        if imported:
            self.manager.audit.record(
                "subtitles",
                "Subtitle track(s) imported",
                f"{imported} file(s) for video {video_id}",
                "success",
            )
            show_toast(self, f"Imported {imported} subtitle track(s)", "green")
        if errors:
            show_toast(self, errors[0], "red")
        self._on_video()

    def _preview(self, track_id: int) -> None:
        self._clear_preview()
        try:
            cues = self.manager.subtitles.load(track_id)
        except Exception as exc:  # noqa: BLE001
            self.preview_placeholder.setText(f"Could not read this subtitle file: {exc}")
            self.preview_placeholder.setVisible(True)
            show_toast(self, str(exc), "red")
            return
        self._preview_track = track_id
        self.preview_placeholder.setVisible(False)
        if not cues:
            self.preview_placeholder.setText("The file parsed successfully but contains no cues.")
            self.preview_placeholder.setVisible(True)
            return
        for cue in cues[:30]:
            row = QHBoxLayout()
            row.setSpacing(10)
            stamp = label(
                f"{_format_cue_time(cue.start)} → {_format_cue_time(cue.end)}", "mono"
            )
            stamp.setFixedWidth(84)
            row.addWidget(stamp, 0, Qt.AlignmentFlag.AlignTop)
            text = label(cue.text.replace("\n", " "), "muted", wrap=True)
            row.addWidget(text, 1)
            self.preview_layout.addLayout(row)
        if len(cues) > 30:
            self.preview_layout.addWidget(
                label(f"… and {len(cues) - 30} more cue(s).", "dim")
            )

    def _clear_preview(self) -> None:
        while self.preview_layout.count():
            item = self.preview_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    child = item.layout().takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()
        self.preview_placeholder = label(
            "Select Preview on a track to inspect parsed timing and text.", "muted", wrap=True
        )
        self.preview_layout.addWidget(self.preview_placeholder)

    def _remove(self, track_id: int) -> None:
        try:
            self.manager.subtitles.remove(track_id)
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Could not remove subtitle track: {exc}", "red")
            return
        self.manager.audit.record(
            "subtitles", "Subtitle track removed", f"track {track_id}", "info"
        )
        show_toast(self, "Subtitle track removed from the catalogue", "gray")
        self._on_video()

    def _save_defaults(self) -> None:
        save_preference(self.manager.config, "subtitle_delay_ms", int(self.delay.value()))
        index = max(0, self.size_box.currentIndex())
        save_preference(self.manager.config, "subtitle_size", SIZE_CHOICES[index][1])

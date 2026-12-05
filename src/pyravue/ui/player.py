"""Cinema-style playback dialog with a graceful no-engine fallback."""

from __future__ import annotations

import os
import time
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ..network.manager import NetworkManager
from . import theme
from .user_state import record_continue, toggle_watchlist
from .widgets import (
    Card,
    IconTile,
    PosterWidget,
    badge,
    format_bytes,
    icon_button,
    label,
    open_folder,
    short_hash,
)

try:  # PySide6-Addons is not required for the rest of the app.
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget

    MULTIMEDIA_AVAILABLE = True
except Exception:  # noqa: BLE001 - optional dependency
    QAudioOutput = None  # type: ignore[assignment]
    QMediaPlayer = None  # type: ignore[assignment]
    QVideoWidget = None  # type: ignore[assignment]
    MULTIMEDIA_AVAILABLE = False


class PlayerSurface(QFrame):
    """Poster surface shown when the multimedia engine is unavailable."""

    def __init__(self, video: dict, parent=None):
        super().__init__(parent)
        self.video = video
        self.setMinimumHeight(360)
        self.setStyleSheet(
            "QFrame { background: #060A14; border: 1px solid #1B2742;"
            " border-radius: 16px; }"
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter, QPainterPath

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2, 2, self.width() - 4, self.height() - 4)
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)
        painter.setClipPath(path)
        painter.fillRect(rect, theme.poster_gradient(str(self.video.get("title") or "video"), self.width(), self.height()))
        for x in range(0, self.width(), 44):
            painter.setPen(QColor(255, 255, 255, 8))
            painter.drawLine(x, 0, x, self.height())
        painter.setOpacity(0.12)
        painter.drawPixmap(
            (self.width() - 120) // 2,
            (self.height() - 120) // 2 - 24,
            theme.pixmap("film", "#FFFFFF", 120),
        )
        painter.setOpacity(1.0)
        painter.end()


class PlayerDialog(QDialog):
    def __init__(
        self,
        manager: NetworkManager,
        video: dict,
        path: str,
        parent=None,
    ):
        super().__init__(parent)
        self.manager = manager
        self.video = dict(video)
        self.path = path
        self._player = None
        self._audio = None
        self._video_widget = None
        self._last_saved = 0.0
        self._duration_ms = int(float(video.get("duration_sec") or 0) * 1000)
        self._position_ms = 0

        self.setWindowTitle("PYRAVUE Cinema")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)
        self._build()
        self._load_source()

    # ------------------------------------------------------------------
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(14)

        top = QHBoxLayout()
        back = icon_button("chevron-left", tooltip="Back")
        back.clicked.connect(self.accept)
        top.addWidget(back)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        heading = label(str(self.video.get("title") or "Untitled"), "h2")
        title_box.addWidget(heading)
        meta = "  ·  ".join(
            value
            for value in (
                self.video.get("rights_label"),
                format_bytes(self.video.get("size_bytes")),
                self.video.get("filename"),
            )
            if value
        )
        title_box.addWidget(label(meta or "Local video", "muted"))
        top.addLayout(title_box, 1)
        top.addWidget(badge("CINEMA MODE", "violet"))
        root.addLayout(top)

        content = QHBoxLayout()
        content.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(12)
        self.surface_holder = QVBoxLayout()
        self.surface_holder.setContentsMargins(0, 0, 0, 0)
        left.addLayout(self.surface_holder, 1)

        if MULTIMEDIA_AVAILABLE:
            self._video_widget = QVideoWidget()
            self._video_widget.setMinimumHeight(380)
            self._video_widget.setStyleSheet(
                "QVideoWidget { background: #060A14; border: 1px solid #1B2742;"
                " border-radius: 16px; }"
            )
            self.surface_holder.addWidget(self._video_widget)
        else:
            self.surface_holder.addWidget(PlayerSurface(self.video))

        self.engine_notice = QLabel(
            "Playback engine not installed. PYRAVUE can open this file in your "
            "system player; in-app playback activates when PySide6-Addons and "
            "system codecs are available."
        )
        self.engine_notice.setWordWrap(True)
        self.engine_notice.setStyleSheet(
            "background: rgba(251,191,36,0.10); border: 1px solid rgba(251,191,36,0.28);"
            " border-radius: 10px; padding: 9px 12px; color: #FCD57A; font-size: 11px;"
        )
        self.engine_notice.setVisible(not MULTIMEDIA_AVAILABLE)
        left.addWidget(self.engine_notice)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.play_button = icon_button("play", tooltip="Play / pause", size=22, color=theme.P.text)
        self.play_button.clicked.connect(self._toggle_play)
        self.play_button.setEnabled(MULTIMEDIA_AVAILABLE)
        controls.addWidget(self.play_button)

        self.position_label = label("0:00", "muted")
        controls.addWidget(self.position_label)

        self.timeline = QSlider(Qt.Orientation.Horizontal)
        self.timeline.setRange(0, 1000)
        self.timeline.sliderMoved.connect(self._seek)
        self.timeline.setEnabled(MULTIMEDIA_AVAILABLE)
        controls.addWidget(self.timeline, 1)

        self.duration_label = label("0:00", "muted")
        controls.addWidget(self.duration_label)

        volume_icon = icon_button("activity", tooltip="Volume", size=17)
        controls.addWidget(volume_icon)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(82)
        self.volume.setEnabled(MULTIMEDIA_AVAILABLE)
        controls.addWidget(self.volume)

        self.speed = QComboBox()
        self.speed.addItems(["1.0×", "0.75×", "1.25×", "1.5×", "2.0×"])
        self.speed.setFixedWidth(82)
        self.speed.setEnabled(MULTIMEDIA_AVAILABLE)
        controls.addWidget(self.speed)

        subtitles = QPushButton("Subtitles")
        subtitles.setProperty("variant", "ghost")
        subtitles.setEnabled(False)
        subtitles.setToolTip("Subtitle track selection is part of Stage 3.")
        controls.addWidget(subtitles)

        fullscreen = icon_button("monitor", tooltip="Fullscreen")
        fullscreen.clicked.connect(self._toggle_fullscreen)
        controls.addWidget(fullscreen)
        left.addLayout(controls)

        content.addLayout(left, 1)

        details = Card()
        details.setFixedWidth(300)
        detail_layout = QVBoxLayout(details)
        detail_layout.setContentsMargins(18, 18, 18, 18)
        detail_layout.setSpacing(12)
        detail_layout.addWidget(label("Video details", "h2"))

        poster = PosterWidget(str(self.video.get("title") or "video"), height=132)
        detail_layout.addWidget(poster)

        for key, value in (
            ("File", self.video.get("filename") or os.path.basename(self.path)),
            ("Size", format_bytes(self.video.get("size_bytes"))),
            ("Duration", self._duration_text()),
            ("Rights", self.video.get("rights_label") or "Not labelled"),
            ("SHA-256", short_hash(self.video.get("sha256"))),
            ("Availability", "Local file" if os.path.isfile(self.path) else "Missing"),
        ):
            row = QVBoxLayout()
            row.setSpacing(1)
            row.addWidget(label(key.upper(), "dim"))
            row.addWidget(label(str(value), "muted", wrap=True))
            detail_layout.addLayout(row)

        detail_layout.addSpacing(2)
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self.watch_button = QPushButton("Watchlist")
        self.watch_button.setProperty("variant", "outline")
        self.watch_button.clicked.connect(self._toggle_watch)
        action_row.addWidget(self.watch_button)

        folder_button = QPushButton("Folder")
        folder_button.setProperty("variant", "ghost")
        folder_button.clicked.connect(lambda: open_folder(os.path.dirname(self.path)))
        action_row.addWidget(folder_button)
        detail_layout.addLayout(action_row)

        self.system_button = QPushButton("Open in System Player")
        self.system_button.setProperty("variant", "primary")
        self.system_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.system_button.clicked.connect(self._open_external)
        detail_layout.addWidget(self.system_button)

        hint = label(
            "PYRAVUE never adds DRM circumvention or stream ripping. Files play "
            "only when the format is supported by the host system.",
            "dim",
            wrap=True,
        )
        detail_layout.addWidget(hint)
        detail_layout.addStretch(1)
        content.addWidget(details)

        root.addLayout(content, 1)

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(5000)
        self._progress_timer.timeout.connect(self._save_progress)
        self._update_watch_button()

    # ------------------------------------------------------------------
    def _duration_text(self) -> str:
        seconds = int(self._duration_ms / 1000)
        if not seconds:
            return "Unknown"
        return f"{seconds // 60}:{seconds % 60:02d}"

    def _load_source(self) -> None:
        if not os.path.isfile(self.path):
            self.engine_notice.setVisible(True)
            self.engine_notice.setText(
                "This file is no longer available at its catalogued location. "
                "Re-import the video or refresh the library."
            )
            self.system_button.setEnabled(False)
            return

        if not MULTIMEDIA_AVAILABLE:
            return

        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._player.setAudioOutput(self._audio)
        self._player.setVideoOutput(self._video_widget)
        self._audio.setVolume(0.8)
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.errorOccurred.connect(self._on_error)
        self._player.setSource(QUrl.fromLocalFile(self.path))
        self.volume.valueChanged.connect(lambda value: self._audio.setVolume(value / 100))
        self.speed.currentTextChanged.connect(self._on_speed)
        self._player.play()
        self._progress_timer.start()

    def _on_position(self, position: int) -> None:
        self._position_ms = position
        if self._duration_ms > 0:
            self.timeline.setValue(int(position / self._duration_ms * 1000))
        self.position_label.setText(self._format_ms(position))

    def _on_duration(self, duration: int) -> None:
        self._duration_ms = duration
        self.duration_label.setText(self._format_ms(duration))
        self.video["duration_sec"] = duration / 1000

    def _on_state(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setIcon(theme.icon("pause" if playing else "play", theme.P.text, 22))

    def _on_error(self, error, error_string: str) -> None:
        self.engine_notice.setVisible(True)
        self.engine_notice.setText(f"Playback error: {error_string or error}")

    def _on_speed(self, text: str) -> None:
        try:
            rate = float(text.replace("×", ""))
        except ValueError:
            rate = 1.0
        if self._player is not None:
            self._player.setPlaybackRate(rate)

    @staticmethod
    def _format_ms(value: int) -> str:
        seconds = max(0, int(value / 1000))
        return f"{seconds // 60}:{seconds % 60:02d}"

    def _toggle_play(self) -> None:
        if self._player is None:
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def _seek(self, value: int) -> None:
        if self._player is not None and self._duration_ms:
            self._player.setPosition(int(self._duration_ms * value / 1000))

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _open_external(self) -> None:
        if not os.path.isfile(self.path):
            QMessageBox.warning(self, "File unavailable", "The file no longer exists.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))

    def _toggle_watch(self) -> None:
        try:
            added = toggle_watchlist(self.manager.config, int(self.video["id"]))
        except (KeyError, TypeError, ValueError):
            return
        self._update_watch_button()
        if hasattr(self.parent(), "show_toast"):
            self.parent().show_toast(
                "Added to Watchlist" if added else "Removed from Watchlist",
                "violet" if added else "gray",
            )

    def _update_watch_button(self) -> None:
        try:
            from .user_state import is_in_watchlist

            in_list = is_in_watchlist(self.manager.config, int(self.video["id"]))
        except Exception:  # noqa: BLE001
            in_list = False
        self.watch_button.setText("In Watchlist ✓" if in_list else "Add to Watchlist")

    def _save_progress(self) -> None:
        if self._player is None or self._duration_ms <= 0:
            return
        now = time.time()
        if now - self._last_saved < 4:
            return
        self._last_saved = now
        record_continue(
            self.manager.config,
            {**self.video, "path": self.path},
            self._position_ms / 1000,
            self._duration_ms / 1000,
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_progress()
        if self._player is not None:
            self._player.stop()
        super().closeEvent(event)

"""Reusable PYRAVUE UI components shared by every screen."""

from __future__ import annotations

import os
from typing import Callable, Iterable, Optional, Sequence

from PySide6.QtCore import (
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme
from .theme import P, pixmap


# ---------------------------------------------------------------------------
# Small layout helpers
# ---------------------------------------------------------------------------

def hbox(*items, spacing: int = 10, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    for item in items:
        if item is None:
            continue
        if isinstance(item, QLayout):
            layout.addLayout(item)
        elif isinstance(item, int):
            layout.addStretch(item)
        else:
            layout.addWidget(item)
    return layout


def vbox(*items, spacing: int = 10, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(*margins)
    for item in items:
        if item is None:
            continue
        if isinstance(item, QLayout):
            layout.addLayout(item)
        elif isinstance(item, int):
            layout.addStretch(item)
        else:
            layout.addWidget(item)
    return layout


def label(
    text: str,
    role: str = "body",
    *,
    wrap: bool = False,
    selectable: bool = False,
) -> QLabel:
    widget = QLabel(text)
    widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def badge(text: str, tone: str = "gray") -> QLabel:
    widget = QLabel(text.upper())
    widget.setProperty("badge", "true")
    widget.setProperty("tone", tone)
    widget.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return widget


def divider() -> QFrame:
    line = QFrame()
    line.setProperty("divider", "true")
    line.setFixedHeight(1)
    return line


def icon_label(name: str, color: str = P.text_muted, size: int = 18) -> QLabel:
    widget = QLabel()
    widget.setPixmap(pixmap(name, color, size))
    widget.setFixedSize(size, size)
    return widget


def icon_button(
    name: str,
    *,
    tooltip: str = "",
    size: int = 20,
    color: str = P.text_muted,
    variant: str = "ghost",
) -> QToolButton:
    button = QToolButton()
    button.setIcon(theme.icon(name, color, size))
    button.setIconSize(QSize(size, size))
    button.setToolTip(tooltip)
    button.setProperty("variant", variant)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        "QToolButton { background: transparent; border: 1px solid transparent;"
        " border-radius: 9px; padding: 7px; }"
        "QToolButton:hover { background: #131E33; border-color: #243453; }"
    )
    return button


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        child = item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif child is not None:
            clear_layout(child)


class ElidedLabel(QLabel):
    """Single-line label that ellipsizes instead of clipping."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full_text = text
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt naming)
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        super().setText(self._full_text)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        metrics = QFontMetrics(self.font())
        text = metrics.elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        )
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(
            self.contentsRect(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            text,
        )
        painter.end()


# ---------------------------------------------------------------------------
# Cards and headers
# ---------------------------------------------------------------------------

class Card(QFrame):
    def __init__(self, *, interactive: bool = False, glass: bool = False, parent=None):
        super().__init__(parent)
        self.setProperty("card", "glass" if glass else "true")
        if interactive:
            self.setProperty("interactive", "true")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)


class IconTile(QWidget):
    def __init__(self, name: str, *, color: str = P.primary, size: int = 38, parent=None):
        super().__init__(parent)
        self._name = name
        self._color = color
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self._size - 1, self._size - 1)
        color = QColor(self._color)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        start = QColor(color)
        start.setAlpha(46)
        end = QColor(color)
        end.setAlpha(18)
        gradient.setColorAt(0.0, start)
        gradient.setColorAt(1.0, end)
        painter.setBrush(gradient)
        painter.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 70), 1))
        painter.drawRoundedRect(rect, 10, 10)
        icon = pixmap(self._name, self._color, int(self._size * 0.48))
        x = (self._size - icon.width() / icon.devicePixelRatio()) / 2
        y = (self._size - icon.height() / icon.devicePixelRatio()) / 2
        painter.drawPixmap(QPointF(x, y), icon)
        painter.end()


class SectionHeader(QWidget):
    def __init__(
        self,
        title: str,
        subtitle: str = "",
        action: Optional[QWidget] = None,
        parent=None,
    ):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(3)
        self.title_label = label(title, "h2")
        text_layout.addWidget(self.title_label)
        self.subtitle_label = label(subtitle, "muted") if subtitle else None
        if self.subtitle_label is not None:
            text_layout.addWidget(self.subtitle_label)
        layout.addLayout(text_layout)
        layout.addStretch(1)
        if action is not None:
            layout.addWidget(action, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_subtitle(self, text: str) -> None:
        if self.subtitle_label is None:
            return
        self.subtitle_label.setText(text)
        self.subtitle_label.setVisible(bool(text))


class StatCard(Card):
    def __init__(
        self,
        icon: str,
        caption: str,
        value: str,
        detail: str = "",
        *,
        tone: str = P.primary,
        parent=None,
    ):
        super().__init__(parent=parent)
        self.setMinimumHeight(122)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(IconTile(icon, color=tone, size=36))
        top.addStretch(1)
        self.detail_label = badge(detail, _tone_for(detail)) if detail else None
        if self.detail_label is not None:
            top.addWidget(self.detail_label)
        layout.addLayout(top)
        self.value_label = label(value, "metric")
        layout.addWidget(self.value_label)
        layout.addWidget(label(caption, "muted"))
        layout.addStretch(1)

    def set_value(self, value: str, detail: str = "") -> None:
        self.value_label.setText(value)
        if self.detail_label is not None:
            self.detail_label.setText(detail.upper())


class EmptyState(QFrame):
    def __init__(
        self,
        icon: str,
        title: str,
        body: str,
        *,
        action_text: str = "",
        on_action: Optional[Callable[[], None]] = None,
        tone: str = P.primary,
        compact: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("card", "soft")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 34 if not compact else 22, 28, 34 if not compact else 22)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile = IconTile(icon, color=tone, size=52)
        layout.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title_label = label(title, "h2")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        self.body_label = label(body, "muted", wrap=True)
        self.body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_label.setMaximumWidth(520)
        layout.addWidget(self.body_label, 0, Qt.AlignmentFlag.AlignHCenter)
        if action_text:
            button = QPushButton(action_text)
            button.setProperty("variant", "outline")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if on_action:
                button.clicked.connect(on_action)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_title(self, text: str) -> None:
        self.title_label.setText(text)

    def set_body(self, text: str) -> None:
        self.body_label.setText(text)


class LoadingState(QFrame):
    """Consistent in-page loading surface with optional detail text."""

    def __init__(
        self,
        title: str = "Loading…",
        body: str = "",
        *,
        compact: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("card", "soft")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28 if compact else 34, 28, 28 if compact else 34)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spinner = QProgressBar()
        self.spinner.setRange(0, 0)
        self.spinner.setTextVisible(False)
        self.spinner.setFixedWidth(190)
        layout.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title_label = label(title, "h2")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        self.body_label = label(body, "muted", wrap=True)
        self.body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_label.setMaximumWidth(520)
        self.body_label.setVisible(bool(body))
        layout.addWidget(self.body_label, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_text(self, title: str, body: str = "") -> None:
        self.title_label.setText(title)
        self.body_label.setText(body)
        self.body_label.setVisible(bool(body))


class ErrorState(QFrame):
    """Consistent error surface with a retry action."""

    def __init__(
        self,
        title: str,
        body: str,
        *,
        action_text: str = "Try again",
        on_action: Optional[Callable[[], None]] = None,
        tone: str = P.red,
        compact: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setProperty("card", "soft")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28 if compact else 34, 28, 28 if compact else 34)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(IconTile("info", color=tone, size=48), 0, Qt.AlignmentFlag.AlignHCenter)
        self.title_label = label(title, "h2")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)
        self.body_label = label(body, "muted", wrap=True)
        self.body_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body_label.setMaximumWidth(540)
        layout.addWidget(self.body_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.action = QPushButton(action_text)
        self.action.setProperty("variant", "outline")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setVisible(bool(action_text))
        if on_action is not None:
            self.action.clicked.connect(on_action)
        layout.addWidget(self.action, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_text(self, title: str, body: str) -> None:
        self.title_label.setText(title)
        self.body_label.setText(body)


class OfflineBanner(QFrame):
    """Thin shell banner shown while offline-first mode is active."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setVisible(False)
        self.setStyleSheet(
            f"OfflineBanner {{ background: rgba(251,191,36,0.10);"
            f" border-bottom: 1px solid rgba(251,191,36,0.32); }}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(28, 7, 26, 7)
        layout.setSpacing(9)
        layout.addWidget(StatusDot("amber"))
        self.label = label(
            "Offline-first mode is on — remote libraries and downloads are paused. "
            "Your local library, playback and integrity scans are available.",
            "muted",
        )
        layout.addWidget(self.label, 1)
        self.action = QPushButton("Offline & Recovery")
        self.action.setProperty("variant", "ghost")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.action)

    def set_offline(self, enabled: bool, detail: str = "") -> None:
        if detail:
            self.label.setText(detail)
        self.setVisible(bool(enabled))


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------

class ToggleSwitch(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(42, 24)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(1, 2, 40, 20)
        if self.isChecked():
            gradient = QLinearGradient(track.topLeft(), track.topRight())
            gradient.setColorAt(0.0, QColor(theme.primary()))
            gradient.setColorAt(1.0, QColor(theme.secondary()))
            painter.setBrush(gradient)
            painter.setPen(QPen(QColor(theme.primary()), 1))
        else:
            painter.setBrush(QColor("#141D31"))
            painter.setPen(QPen(QColor("#2A3A59"), 1))
        painter.drawRoundedRect(track, 10, 10)
        knob_x = 23 if self.isChecked() else 4
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QRectF(knob_x, 5, 14, 14))
        painter.end()


class SegmentedControl(QWidget):
    changed = Signal(int)

    def __init__(self, items: Sequence[tuple[str, str]], parent=None):
        """``items`` is a sequence of ``(text, icon_name)`` pairs."""
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: list[QPushButton] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.setStyleSheet(
            "SegmentedControl { background: #0A1120; border: 1px solid #1D2A46;"
            " border-radius: 11px; }"
        )
        for index, (text, icon_name) in enumerate(items):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if icon_name:
                button.setIcon(theme.icon(icon_name, P.text_muted, 16))
                button.setIconSize(QSize(16, 16))
            button.setStyleSheet(
                "QPushButton { background: transparent; border: 1px solid transparent;"
                " border-radius: 8px; padding: 6px 12px; color: #8D9BB5;"
                " font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { color: #E9EFFB; }"
                "QPushButton:checked { background: #16213A; border-color: #2A3B5E;"
                " color: #FFFFFF; }"
            )
            self._group.addButton(button, index)
            self._buttons.append(button)
            layout.addWidget(button)
        self._buttons[0].setChecked(True)
        self._group.idClicked.connect(self.changed.emit)

    def currentIndex(self) -> int:  # noqa: N802
        return self._group.checkedId()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)


class FlowLayout(QLayout):
    """A simple wrapping horizontal layout used for chips and tag rows."""

    def __init__(self, parent=None, margin: int = 0, spacing: int = 8):
        super().__init__(parent)
        self._items: list = []
        self.setContentsMargins(margin, margin, margin, margin)
        self.setSpacing(spacing)

    def addItem(self, item) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int):  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y = effective.x(), effective.y()
        line_height = 0
        spacing = self.spacing()
        for item in self._items:
            widget = item.widget()
            if widget is not None and not widget.isVisible():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + spacing
                next_x = x + hint.width() + spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class FlowChips(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = FlowLayout(self, margin=0, spacing=8)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.changed = self._group.idClicked

    def add_chip(self, text: str, *, checked: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setProperty("variant", "chip")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        index = len(self._group.buttons())
        self._group.addButton(button, index)
        self._layout.addWidget(button)
        if checked:
            button.setChecked(True)
        return button

    def clear(self) -> None:
        for button in list(self._group.buttons()):
            self._group.removeButton(button)
            self._layout.removeWidget(button)
            button.deleteLater()


# ---------------------------------------------------------------------------
# Video and media cards
# ---------------------------------------------------------------------------

class PosterWidget(QWidget):
    def __init__(self, seed: str, *, height: int = 126, parent=None):
        super().__init__(parent)
        self._seed = seed
        self._height = height
        self._progress: float = 0.0
        self._hovered = False
        self.setFixedHeight(height)

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, value))
        self.update()

    def set_hovered(self, value: bool) -> None:
        self._hovered = value
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        painter.setClipPath(path)
        painter.fillRect(rect, theme.poster_gradient(self._seed, self.width(), self.height()))

        # Subtle grid / scanline texture.
        pen = QPen(QColor(255, 255, 255, 10), 1)
        painter.setPen(pen)
        for x in range(0, self.width(), 26):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 26):
            painter.drawLine(0, y, self.width(), y)

        # Large watermark film glyph.
        glyph = pixmap("film", "#FFFFFF", 54)
        painter.setOpacity(0.16)
        painter.drawPixmap(
            QPointF(
                (self.width() - 54) / 2,
                (self.height() - 54) / 2 - 4,
            ),
            glyph,
        )
        painter.setOpacity(1.0)

        if self._hovered:
            painter.setBrush(QColor(6, 10, 20, 120))
            painter.drawRect(rect)
            painter.setBrush(QColor(255, 255, 255, 232))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QRectF(self.width() / 2 - 21, self.height() / 2 - 21, 42, 42))
            play = pixmap("play", "#0B1220", 22)
            painter.drawPixmap(
                QPointF(self.width() / 2 - 11, self.height() / 2 - 11), play
            )

        if self._progress > 0:
            bar_height = 3.5
            painter.setBrush(QColor(255, 255, 255, 36))
            painter.drawRect(QRectF(0, self.height() - bar_height, self.width(), bar_height))
            painter.setBrush(QColor(theme.primary()))
            painter.drawRect(
                QRectF(0, self.height() - bar_height, self.width() * self._progress, bar_height)
            )
        painter.end()


class VideoCard(Card):
    clicked = Signal(dict)

    def __init__(
        self,
        video: dict,
        *,
        subtitle: str = "",
        progress: float = 0.0,
        badges: Sequence[tuple[str, str]] = (),
        menu_actions: Sequence[tuple[str, Callable[[], None]]] = (),
        on_click: Optional[Callable[[dict], None]] = None,
        parent=None,
    ):
        super().__init__(interactive=True, parent=parent)
        self.video = video
        self._on_click = on_click
        self._menu_actions = list(menu_actions)
        self.setMinimumWidth(196)
        self.setMaximumWidth(340)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(8)

        self.poster = PosterWidget(
            str(video.get("title") or video.get("filename") or "video"), height=124
        )
        self.poster.set_progress(progress)
        layout.addWidget(self.poster)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = ElidedLabel(str(video.get("title") or video.get("filename") or "Untitled"))
        title.setProperty("role", "h3")
        title_row.addWidget(title, 1)
        if self._menu_actions:
            more = icon_button("more", tooltip="More actions", size=16)
            more.setFixedSize(24, 24)
            more.clicked.connect(self._show_menu)
            title_row.addWidget(more, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(title_row)

        meta_parts = []
        if subtitle:
            meta_parts.append(subtitle)
        size_bytes = video.get("size_bytes")
        if size_bytes:
            meta_parts.append(format_bytes(size_bytes))
        duration = video.get("duration_sec")
        if duration:
            meta_parts.append(format_duration(duration))
        meta = label("  ·  ".join(meta_parts) or "Local video", "muted")
        layout.addWidget(meta)

        if badges:
            badge_row = QHBoxLayout()
            badge_row.setSpacing(6)
            for text, tone in badges:
                badge_row.addWidget(badge(text, tone))
            badge_row.addStretch(1)
            layout.addLayout(badge_row)

        layout.addStretch(1)

    def _show_menu(self) -> None:
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        for text, callback in self._menu_actions:
            action = menu.addAction(text)
            action.triggered.connect(callback)
        menu.exec(self.cursor().pos())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.video)
            if self._on_click is not None:
                self._on_click(self.video)
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.poster.set_hovered(True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.poster.set_hovered(False)
        super().leaveEvent(event)


class ResponsiveGrid(QWidget):
    """Grid that reflows card widgets to the available width."""

    def __init__(self, min_column_width: int = 228, spacing: int = 14, parent=None):
        super().__init__(parent)
        self._min_column_width = min_column_width
        self._spacing = spacing
        self._widgets: list[QWidget] = []
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)
        self._columns = 0

    def set_widgets(self, widgets: Iterable[QWidget]) -> None:
        for widget in self._widgets:
            self._grid.removeWidget(widget)
            widget.setParent(None)
            widget.deleteLater()
        self._widgets = list(widgets)
        for widget in self._widgets:
            widget.setParent(self)
        self._columns = 0
        self._reflow()

    def _reflow(self) -> None:
        if not self._widgets:
            return
        available = max(1, self.width())
        columns = max(1, (available + self._spacing) // (self._min_column_width + self._spacing))
        columns = min(columns, len(self._widgets))
        if columns == self._columns:
            return
        self._columns = columns
        for index, widget in enumerate(self._widgets):
            self._grid.addWidget(widget, index // columns, index % columns)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reflow()

    def count(self) -> int:
        return len(self._widgets)


# ---------------------------------------------------------------------------
# Devices, transfers, charts
# ---------------------------------------------------------------------------

class StatusDot(QWidget):
    def __init__(self, tone: str = "green", parent=None):
        super().__init__(parent)
        self._tone = tone
        self.setFixedSize(10, 10)

    def set_tone(self, tone: str) -> None:
        self._tone = tone
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        colors = {
            "green": P.green,
            "amber": P.amber,
            "red": P.red,
            "blue": P.primary,
            "gray": P.text_dim,
            "violet": P.violet,
        }
        color = QColor(colors.get(self._tone, P.green))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        glow = QColor(color)
        glow.setAlpha(60)
        painter.setBrush(glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(1, 1, 8, 8)
        painter.setBrush(color)
        painter.drawEllipse(3, 3, 4, 4)
        painter.end()


class DeviceCard(Card):
    def __init__(
        self,
        peer,
        *,
        status: str = "Discovered",
        tone: str = "blue",
        details: Sequence[str] = (),
        actions: Sequence[tuple[str, str, Callable[[], None]]] = (),
        parent=None,
    ):
        super().__init__(interactive=True, parent=parent)
        self.peer = peer
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 16, 17, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(IconTile("monitor", color=P.primary if tone == "blue" else P.violet, size=40))
        name_box = QVBoxLayout()
        name_box.setSpacing(2)
        name_box.addWidget(ElidedLabel(getattr(peer, "device_name", "Device")))
        name_box.itemAt(0).widget().setProperty("role", "h3")
        address = getattr(peer, "address", "")
        name_box.addWidget(label(address or "Local peer", "muted"))
        top.addLayout(name_box, 1)
        status_box = QVBoxLayout()
        status_box.setSpacing(4)
        tone_row = QHBoxLayout()
        tone_row.setSpacing(6)
        tone_row.addStretch(1)
        tone_row.addWidget(StatusDot("green" if tone == "green" else tone))
        tone_row.addWidget(badge(status, tone))
        status_box.addLayout(tone_row)
        top.addLayout(status_box)
        layout.addLayout(top)

        if details:
            detail_box = QVBoxLayout()
            detail_box.setSpacing(3)
            for item in details:
                detail_box.addWidget(label(item, "muted"))
            layout.addLayout(detail_box)

        if actions:
            button_row = QHBoxLayout()
            button_row.setSpacing(8)
            for text, variant, callback in actions:
                button = QPushButton(text)
                button.setProperty("variant", variant)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(callback)
                button_row.addWidget(button)
            button_row.addStretch(1)
            layout.addLayout(button_row)
        layout.addStretch(1)


class TransferCard(Card):
    def __init__(
        self,
        transfer: dict,
        *,
        actions: Sequence[tuple[str, str, Callable[[], None]]] = (),
        parent=None,
    ):
        super().__init__(parent=parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(17, 15, 17, 15)
        layout.setSpacing(9)

        top = QHBoxLayout()
        top.setSpacing(11)
        top.addWidget(IconTile("transfer", color=P.primary, size=36))
        text_box = QVBoxLayout()
        text_box.setSpacing(2)
        name = ElidedLabel(str(transfer.get("filename") or "Unknown file"))
        name.setProperty("role", "h3")
        text_box.addWidget(name)
        peer = transfer.get("peer_device_id") or "Local peer"
        text_box.addWidget(label(f"From {peer}", "muted"))
        top.addLayout(text_box, 1)
        status = str(transfer.get("status") or "unknown")
        top.addWidget(badge(_pretty_status(status), _tone_for(status)), 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)

        downloaded = int(transfer.get("downloaded_bytes") or 0)
        total = int(transfer.get("total_bytes") or 0)
        ratio = downloaded / total if total else 0
        progress = QProgressBar()
        progress.setRange(0, 1000)
        progress.setValue(int(max(0, min(1, ratio)) * 1000))
        progress.setTextVisible(False)
        layout.addWidget(progress)

        meta_row = QHBoxLayout()
        meta_row.addWidget(
            label(
                f"{format_bytes(downloaded)} of {format_bytes(total)}"
                if total
                else f"{format_bytes(downloaded)} transferred",
                "muted",
            )
        )
        meta_row.addStretch(1)
        if transfer.get("expected_sha256"):
            meta_row.addWidget(badge("SHA-256", "violet"))
        if transfer.get("updated_at"):
            meta_row.addWidget(label(str(transfer.get("updated_at")), "dim"))
        layout.addLayout(meta_row)

        error = transfer.get("error_message")
        if error:
            layout.addWidget(label(str(error), "dim", wrap=True))

        if actions:
            button_row = QHBoxLayout()
            button_row.setSpacing(8)
            for text, variant, callback in actions:
                button = QPushButton(text)
                button.setProperty("variant", variant)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.clicked.connect(callback)
                button_row.addWidget(button)
            button_row.addStretch(1)
            layout.addLayout(button_row)


class Sparkline(QWidget):
    def __init__(self, *, color: str = P.primary, height: int = 120, parent=None):
        super().__init__(parent)
        self._values: list[float] = []
        self._color = color
        self._height = height
        self.setMinimumHeight(height)

    def set_values(self, values: Sequence[float], color: Optional[str] = None) -> None:
        self._values = [float(value) for value in values]
        if color:
            self._color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2, 6, self.width() - 4, self.height() - 14)

        painter.setPen(QPen(QColor(255, 255, 255, 12), 1))
        for index in range(4):
            y = rect.top() + rect.height() * index / 3
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

        if len(self._values) < 2:
            painter.setPen(QColor(P.text_dim))
            font = QFont()
            font.setPointSize(9)
            painter.setFont(font)
            painter.drawText(
                rect,
                int(Qt.AlignmentFlag.AlignCenter),
                "Not enough measurements yet",
            )
            painter.end()
            return

        low = min(self._values)
        high = max(self._values)
        span = max(0.001, high - low)
        step = rect.width() / (len(self._values) - 1)
        points = [
            QPointF(
                rect.left() + index * step,
                rect.bottom() - ((value - low) / span) * (rect.height() - 8) - 4,
            )
            for index, value in enumerate(self._values)
        ]

        area = QPainterPath(QPointF(points[0].x(), rect.bottom()))
        for point in points:
            area.lineTo(point)
        area.lineTo(points[-1].x(), rect.bottom())
        area.closeSubpath()

        color = QColor(self._color)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        top = QColor(color)
        top.setAlpha(80)
        bottom = QColor(color)
        bottom.setAlpha(4)
        gradient.setColorAt(0.0, top)
        gradient.setColorAt(1.0, bottom)
        painter.fillPath(area, gradient)

        line = QPainterPath(points[0])
        for point in points[1:]:
            line.lineTo(point)
        painter.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(line)

        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(points[-1], 3.2, 3.2)
        painter.end()


class StorageBar(QWidget):
    def __init__(self, *, height: int = 16, parent=None):
        super().__init__(parent)
        self._segments: list[tuple[float, str]] = []
        self.setFixedHeight(height)

    def set_segments(self, segments: Sequence[tuple[float, str]]) -> None:
        self._segments = list(segments)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0A1120"))
        painter.drawRoundedRect(rect, self.height() / 2, self.height() / 2)
        total = sum(max(0.0, value) for value, _ in self._segments)
        if total <= 0:
            painter.end()
            return
        x = 0.0
        for value, color in self._segments:
            if value <= 0:
                continue
            width = rect.width() * value / total
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(x, 0, max(3, width), rect.height()), 6, 6)
            x += width
        painter.end()


class Avatar(QWidget):
    def __init__(self, name: str, size: int = 38, parent=None):
        super().__init__(parent)
        self._name = name
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self._size - 2, self._size - 2)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor(theme.primary()))
        gradient.setColorAt(1.0, QColor(theme.secondary()))
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(rect)
        initials = "".join(part[0] for part in self._name.split()[:2]).upper() or "P"
        font = QFont()
        font.setBold(True)
        font.setPointSize(max(7, int(self._size * 0.28)))
        painter.setFont(font)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), initials)
        painter.end()


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------

def format_bytes(value: Optional[int]) -> str:
    if not value:
        return "0 B"
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def format_duration(value: Optional[float]) -> str:
    if not value:
        return "—"
    seconds = int(value)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def short_hash(value: Optional[str]) -> str:
    if not value:
        return "—"
    return value[:10] + "…"


def _tone_for(value: str) -> str:
    text = (value or "").lower()
    if any(word in text for word in ("complete", "approved", "trusted", "online", "verified", "ready", "shareable", "healthy")):
        return "green"
    if any(word in text for word in ("pending", "queued", "paused", "warning", "waiting", "public domain", "region")):
        return "amber"
    if any(word in text for word in ("failed", "error", "offline", "denied", "unavailable", "corrupt", "mismatch")):
        return "red"
    if any(word in text for word in ("downloading", "active", "manual", "mdns", "open licence", "free to stream")):
        return "blue"
    if any(word in text for word in ("violet", "sha", "encrypted")):
        return "violet"
    return "gray"


def _pretty_status(status: str) -> str:
    return str(status or "unknown").replace("_", " ").title()


def open_folder(path: str) -> None:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    if path and os.path.isdir(path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

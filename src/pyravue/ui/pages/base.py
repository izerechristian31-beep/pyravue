"""Base page shell shared by every PYRAVUE screen."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .. import theme
from ...network.manager import NetworkManager
from ..widgets import label


class Page(QWidget):
    """A titled, scrollable workspace page."""

    eyebrow = "WORKSPACE"

    def __init__(
        self,
        manager: NetworkManager,
        title: str,
        subtitle: str = "",
        *,
        scroll: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.manager = manager
        self.page_title = title
        self.setObjectName("Page")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 22, 30, 26)
        outer.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(16)
        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        self.eyebrow_label = label(self.eyebrow.upper(), "dim")
        title_box.addWidget(self.eyebrow_label)
        self.title_label = label(title, "h1")
        title_box.addWidget(self.title_label)
        if subtitle:
            self.subtitle_label = label(subtitle, "body", wrap=True)
            self.subtitle_label.setMaximumWidth(760)
            title_box.addWidget(self.subtitle_label)
        else:
            self.subtitle_label = None
        header.addLayout(title_box, 1)
        self.action_layout = QHBoxLayout()
        self.action_layout.setSpacing(8)
        header.addLayout(self.action_layout)
        outer.addLayout(header)

        self._scroll = scroll
        if scroll:
            scroll_area = QScrollArea()
            scroll_area.setWidgetResizable(True)
            scroll_area.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll_area.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            )
            container = QWidget()
            container.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            self.body = QVBoxLayout(container)
            self.body.setContentsMargins(0, 2, 4, 4)
            self.body.setSpacing(18)
            scroll_area.setWidget(container)
            self.scroll_area = scroll_area
            outer.addWidget(scroll_area, 1)
        else:
            self.scroll_area = None
            self.body = QVBoxLayout()
            self.body.setContentsMargins(0, 0, 0, 0)
            self.body.setSpacing(18)
            outer.addLayout(self.body, 1)

    # ------------------------------------------------------------------
    def add(self, widget: QWidget, stretch: int = 0):
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout, stretch: int = 0):
        self.body.addLayout(layout, stretch)
        return layout

    def add_stretch(self) -> None:
        self.body.addStretch(1)

    def add_action(self, widget: QWidget) -> QWidget:
        self.action_layout.addWidget(widget)
        return widget

    def refresh(self) -> None:
        """Refresh page data. Subclasses override."""


class PlaceholderPage(Page):
    def __init__(self, manager: NetworkManager, title: str, body: str):
        super().__init__(manager, title, body)
        from ..widgets import EmptyState

        self.add(EmptyState("sparkle", title, body), 1)


def apply_page_accent(page: Page) -> None:
    theme.repolish(page)

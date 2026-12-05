"""PYRAVUE design system: tokens, icons, and the global Qt stylesheet.

The visual language is a premium futuristic dark desktop product: deep navy
backgrounds, charcoal surfaces, electric-blue and violet accents, fine borders,
rounded cards, and restrained glows.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer

APP_NAME = "PYRAVUE"
TAGLINE = "Your videos. Your devices. Your network."
VERSION = "0.2.0"
STAGE = "Stage 2"


@dataclass(frozen=True)
class Palette:
    bg: str = "#070B16"
    bg_deep: str = "#050811"
    sidebar: str = "#080D19"
    surface: str = "#0D1424"
    surface_2: str = "#111A2E"
    surface_3: str = "#16213A"
    border: str = "#1C2946"
    border_soft: str = "#16203A"
    text: str = "#E9EFFB"
    text_muted: str = "#8D9BB5"
    text_dim: str = "#64718C"
    primary: str = "#4F8DFF"
    primary_soft: str = "#6AA4FF"
    violet: str = "#8B5CF6"
    cyan: str = "#22D3EE"
    green: str = "#34D399"
    amber: str = "#FBBF24"
    red: str = "#F87171"
    pink: str = "#F472B6"


P = Palette()

ACCENTS = {
    "Electric Blue": ("#4F8DFF", "#6AA4FF", "#8B5CF6"),
    "Violet": ("#8B5CF6", "#A78BFA", "#4F8DFF"),
    "Cyan": ("#22D3EE", "#67E8F9", "#4F8DFF"),
    "Emerald": ("#34D399", "#6EE7B7", "#22D3EE"),
    "Rose": ("#F472B6", "#F9A8D4", "#8B5CF6"),
}

_accent_name = "Electric Blue"


def accent_colors() -> tuple[str, str, str]:
    return ACCENTS.get(_accent_name, ACCENTS["Electric Blue"])


def set_accent(name: str) -> None:
    global _accent_name
    if name in ACCENTS:
        _accent_name = name


def accent_name() -> str:
    return _accent_name


def primary() -> str:
    return accent_colors()[0]


def secondary() -> str:
    return accent_colors()[2]


# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------

ICONS: dict[str, str] = {
    "home": '<path d="M4 10.6 12 4l8 6.6V20a1 1 0 0 1-1 1h-4.6v-6H9.6v6H5a1 1 0 0 1-1-1z"/>',
    "compass": '<circle cx="12" cy="12" r="8.4"/><path d="m15.2 8.8-2 4.4-4.4 2 2-4.4z"/>',
    "library": '<rect x="4" y="4.5" width="4" height="15" rx="1"/><rect x="10" y="4.5" width="4" height="15" rx="1"/><path d="m16.4 5.3 3.1 13.2"/>',
    "bookmark": '<path d="M6.5 4.5h11a1 1 0 0 1 1 1V21l-6.5-4-6.5 4V5.5a1 1 0 0 1 1-1z"/>',
    "play": '<circle cx="12" cy="12" r="8.6"/><path d="M10 8.8 15.4 12 10 15.2z"/>',
    "devices": '<rect x="3.5" y="5" width="12.5" height="9" rx="1.5"/><path d="M7 18h5"/><path d="M9.5 14v4"/><rect x="17" y="9" width="3.5" height="10" rx="1"/>',
    "network": '<circle cx="12" cy="5" r="2.3"/><circle cx="5" cy="18" r="2.3"/><circle cx="19" cy="18" r="2.3"/><path d="m10.7 6.9-4.4 8.6M13.3 6.9l4.4 8.6M7.3 18h9.4"/>',
    "server": '<rect x="4" y="4" width="16" height="6" rx="3"/><rect x="4" y="14" width="16" height="6" rx="3"/><path d="M8 7h.01M8 17h.01"/>',
    "storage": '<ellipse cx="12" cy="6" rx="7.5" ry="3"/><path d="M4.5 6v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3V6"/><path d="M4.5 12v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-6"/>',
    "transfer": '<path d="M4 8h13M13 4l4 4-4 4"/><path d="M20 16H7M11 12l-4 4 4 4"/>',
    "activity": '<path d="M3.5 12h4l2.4-6.5 4.2 13L17 12h3.5"/>',
    "brain": '<path d="M9.2 4.4a3 3 0 0 0-3 3 3 3 0 0 0-1.7 5.4 3 3 0 0 0 2.1 4.9 3 3 0 0 0 5.4 1.3V5.9a3 3 0 0 0-2.8-1.5z"/><path d="M14.8 4.4a3 3 0 0 1 3 3 3 3 0 0 1 1.7 5.4 3 3 0 0 1-2.1 4.9 3 3 0 0 1-5.4 1.3V5.9a3 3 0 0 1 2.8-1.5z"/>',
    "cast": '<path d="M4 17.5a2.5 2.5 0 0 1 2.5 2.5M4 13a7 7 0 0 1 7 7M4 8.5A11.5 11.5 0 0 1 15.5 20"/><path d="M4 5h16a1 1 0 0 1 1 1v4.5M21 16v3a1 1 0 0 1-1 1h-2"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "bell": '<path d="M6.5 9.5a5.5 5.5 0 0 1 11 0c0 4 1.5 5.5 1.5 5.5H5s1.5-1.5 1.5-5.5z"/><path d="M10 18.5a2.2 2.2 0 0 0 4 0"/>',
    "user": '<circle cx="12" cy="8" r="3.6"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "chevron-left": '<path d="m14.5 5-7 7 7 7"/>',
    "chevron-right": '<path d="m9.5 5 7 7-7 7"/>',
    "chevron-down": '<path d="m5 9.5 7 7 7-7"/>',
    "close": '<path d="m6 6 12 12M18 6 6 18"/>',
    "folder": '<path d="M4 7a2 2 0 0 1 2-2h3.5l2 2.5H18a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/>',
    "shield": '<path d="M12 3.5 19 6v5.5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "wifi": '<path d="M4 8.5a12 12 0 0 1 16 0M6.8 11.8a8 8 0 0 1 10.4 0M9.5 15.1a4 4 0 0 1 5 0"/><circle cx="12" cy="18.5" r="1"/>',
    "download": '<path d="M12 4v11M8 11l4 4 4-4"/><path d="M5 19h14"/>',
    "upload": '<path d="M12 20V9M8 13l4-4 4 4"/><path d="M5 5h14"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5.3l3.5 2"/>',
    "star": '<path d="m12 4 2.4 4.9 5.4.8-3.9 3.8.9 5.4-4.8-2.5-4.8 2.5.9-5.4L4.2 9.7l5.4-.8z"/>',
    "filter": '<path d="M4 6h16M7 12h10M10 18h4"/>',
    "grid": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.4"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.4"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.4"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.4"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="18" r="1"/>',
    "trash": '<path d="M4 7h16M9 7V4.5h6V7M6 7l1 13h10l1-13"/><path d="M10 11v5M14 11v5"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.6v.1"/>',
    "check": '<path d="m5 12.5 4.2 4.2L19 6.7"/>',
    "film": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M8 5v14M16 5v14M3.5 9.5h4.5M3.5 14.5h4.5M16 9.5h4.5M16 14.5h4.5"/>',
    "sparkle": '<path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M18.5 15.5 19 17l1.5.5L19 18l-.5 1.5L18 18l-1.5-.5L18 17z"/>',
    "pause": '<rect x="7" y="5" width="3.5" height="14" rx="1"/><rect x="13.5" y="5" width="3.5" height="14" rx="1"/>',
    "link": '<path d="M10 13.5a4 4 0 0 0 5.7 0l2.6-2.6a4 4 0 1 0-5.7-5.7L11.4 6.4"/><path d="M14 10.5a4 4 0 0 0-5.7 0l-2.6 2.6a4 4 0 1 0 5.7 5.7l1.2-1.2"/>',
    "monitor": '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8 20h8M12 16.5V20"/>',
    "shield-off": '<path d="M12 3.5 19 6v5.5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="m9.5 9.5 5 5M14.5 9.5l-5 5"/>',
    "bolt": '<path d="M13 3 5 13.5h5.5L10 21l8-10.5h-5.5z"/>',
    "lock": '<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8.5 10V7.5a3.5 3.5 0 0 1 7 0V10"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
    "more": '<circle cx="6" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18" cy="12" r="1.2"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
    "eye": '<path d="M3.5 12s3-6 8.5-6 8.5 6 8.5 6-3 6-8.5 6-8.5-6-8.5-6z"/><circle cx="12" cy="12" r="2.6"/>',
}


def _svg_document(name: str, color: str, stroke: float = 1.7) -> bytes:
    body = ICONS.get(name, ICONS["info"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="{stroke}" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    ).encode("utf-8")


@lru_cache(maxsize=512)
def icon(name: str, color: str = P.text_muted, size: int = 20) -> QIcon:
    renderer = QSvgRenderer(QByteArray(_svg_document(name, color)))
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return QIcon(pixmap)


@lru_cache(maxsize=512)
def pixmap(name: str, color: str = P.text_muted, size: int = 20) -> QPixmap:
    return icon(name, color, size).pixmap(QSize(size, size))


def logo_pixmap(size: int = 40) -> QPixmap:
    """Gradient prism mark used in the sidebar and auth screen."""

    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = QRectF(0, 0, size * scale, size * scale)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0.0, QColor(primary()))
    gradient.setColorAt(1.0, QColor(secondary()))
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(1, 1, -1, -1), size * 0.28, size * 0.28)
    painter.fillPath(path, gradient)

    prism = QPainterPath()
    cx, cy = size * scale / 2, size * scale / 2
    prism.moveTo(cx, cy - size * 0.30)
    prism.lineTo(cx + size * 0.30, cy + size * 0.24)
    prism.lineTo(cx - size * 0.30, cy + size * 0.24)
    prism.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 236))
    painter.drawPath(prism)

    inner = QPainterPath()
    inner.moveTo(cx, cy - size * 0.10)
    inner.lineTo(cx + size * 0.14, cy + size * 0.18)
    inner.lineTo(cx - size * 0.08, cy + size * 0.18)
    inner.closeSubpath()
    painter.setBrush(QColor(7, 11, 22, 210))
    painter.drawPath(inner)
    painter.end()
    pixmap.setDevicePixelRatio(scale)
    return pixmap


def poster_gradient(seed: str, width: int = 320, height: int = 180) -> QLinearGradient:
    value = sum(ord(ch) for ch in seed) % 5
    pairs = [
        ("#12224A", "#3B2A6B"),
        ("#0E2A3F", "#1B4D6B"),
        ("#2A1538", "#512A5E"),
        ("#0F2B35", "#1C5A52"),
        ("#231A3F", "#3C2C6E"),
    ]
    start, end = pairs[value]
    gradient = QLinearGradient(QPointF(0, 0), QPointF(width, height))
    gradient.setColorAt(0.0, QColor(start))
    gradient.setColorAt(1.0, QColor(end))
    return gradient


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------

def stylesheet() -> str:
    p = P
    a1, a2, a3 = accent_colors()
    return f"""
    * {{
        font-family: "Noto Sans", "DejaVu Sans", "Liberation Sans", sans-serif;
        outline: none;
    }}
    QWidget {{
        color: {p.text};
        font-size: 13px;
    }}
    QMainWindow, QDialog {{
        background: {p.bg};
    }}
    QToolTip {{
        background: #101A2E;
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 6px 9px;
    }}
    QScrollArea, QScrollArea > QWidget > QWidget {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 11px;
        margin: 4px 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #24324F;
        min-height: 36px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{ background: #34456B; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: none;
        height: 0;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 11px;
        margin: 2px 4px;
    }}
    QScrollBar::handle:horizontal {{
        background: #24324F;
        min-width: 36px;
        border-radius: 4px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: none;
        width: 0;
    }}

    QFrame[card="true"] {{
        background: {p.surface};
        border: 1px solid {p.border};
        border-radius: 16px;
    }}
    QFrame[card="true"][interactive="true"]:hover {{
        background: {p.surface_2};
        border-color: #2A3B60;
    }}
    QFrame[card="soft"] {{
        background: {p.surface};
        border: 1px solid {p.border_soft};
        border-radius: 14px;
    }}
    QFrame[card="glass"] {{
        background: rgba(13, 20, 36, 0.72);
        border: 1px solid #223152;
        border-radius: 18px;
    }}
    QFrame[divider="true"] {{
        background: {p.border_soft};
        max-height: 1px;
        min-height: 1px;
        border: none;
    }}

    QLabel[role="display"] {{ font-size: 30px; font-weight: 700; color: #F4F8FF; }}
    QLabel[role="h1"] {{ font-size: 24px; font-weight: 700; color: #F4F8FF; }}
    QLabel[role="h2"] {{ font-size: 17px; font-weight: 700; color: #EFF4FD; }}
    QLabel[role="h3"] {{ font-size: 14px; font-weight: 700; color: #E6EDF9; }}
    QLabel[role="body"] {{ font-size: 13px; color: {p.text_muted}; }}
    QLabel[role="muted"] {{ font-size: 12px; color: {p.text_muted}; }}
    QLabel[role="dim"] {{ font-size: 11px; color: {p.text_dim}; }}
    QLabel[role="metric"] {{ font-size: 26px; font-weight: 700; color: #F4F8FF; }}
    QLabel[role="mono"] {{
        font-family: "Noto Sans Mono", "DejaVu Sans Mono", monospace;
        font-size: 11px;
        color: {p.text_muted};
    }}

    QLabel[badge="true"] {{
        border-radius: 9px;
        padding: 3px 9px;
        font-size: 10px;
        font-weight: 700;
    }}
    QLabel[badge="true"][tone="blue"] {{ background: rgba(79,141,255,0.16); color: #9CC0FF; border: 1px solid rgba(79,141,255,0.30); }}
    QLabel[badge="true"][tone="violet"] {{ background: rgba(139,92,246,0.16); color: #C4B0FF; border: 1px solid rgba(139,92,246,0.32); }}
    QLabel[badge="true"][tone="green"] {{ background: rgba(52,211,153,0.14); color: #7DE7C0; border: 1px solid rgba(52,211,153,0.28); }}
    QLabel[badge="true"][tone="amber"] {{ background: rgba(251,191,36,0.14); color: #FCD57A; border: 1px solid rgba(251,191,36,0.28); }}
    QLabel[badge="true"][tone="red"] {{ background: rgba(248,113,113,0.14); color: #FCA5A5; border: 1px solid rgba(248,113,113,0.28); }}
    QLabel[badge="true"][tone="gray"] {{ background: rgba(141,155,181,0.12); color: #AFBBD0; border: 1px solid rgba(141,155,181,0.22); }}

    QPushButton {{
        background: {p.surface_2};
        color: {p.text};
        border: 1px solid {p.border};
        border-radius: 10px;
        padding: 9px 15px;
        font-weight: 600;
        font-size: 12px;
    }}
    QPushButton:hover {{ background: #17233B; border-color: #2C3C60; }}
    QPushButton:pressed {{ background: #101A2E; }}
    QPushButton:disabled {{ color: #5D6A83; background: #0C1322; border-color: #17213A; }}
    QPushButton[variant="primary"] {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 {a1}, stop:1 {a3});
        border: 1px solid {a2};
        color: #FFFFFF;
    }}
    QPushButton[variant="primary"]:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
            stop:0 {a2}, stop:1 {a3});
    }}
    QPushButton[variant="ghost"] {{
        background: transparent;
        border: 1px solid transparent;
        color: {p.text_muted};
    }}
    QPushButton[variant="ghost"]:hover {{ background: #111A2C; color: {p.text}; }}
    QPushButton[variant="outline"] {{
        background: transparent;
        border: 1px solid #26395C;
        color: #CFE0FA;
    }}
    QPushButton[variant="outline"]:hover {{ background: #111B2F; border-color: #38507C; }}
    QPushButton[variant="danger"] {{
        background: rgba(248,113,113,0.12);
        border: 1px solid rgba(248,113,113,0.35);
        color: #FCA5A5;
    }}
    QPushButton[variant="danger"]:hover {{ background: rgba(248,113,113,0.2); }}
    QPushButton[variant="chip"] {{
        background: #0C1424;
        border: 1px solid {p.border};
        border-radius: 15px;
        padding: 7px 14px;
        color: {p.text_muted};
        font-weight: 600;
    }}
    QPushButton[variant="chip"]:hover {{ border-color: #30456D; color: {p.text}; }}
    QPushButton[variant="chip"]:checked {{
        background: rgba(79,141,255,0.16);
        border-color: rgba(79,141,255,0.55);
        color: #BFD6FF;
    }}

    QPushButton#NavButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 10px;
        padding: 9px 11px;
        text-align: left;
        color: {p.text_muted};
        font-weight: 600;
    }}
    QPushButton#NavButton:hover {{ background: #101A2C; color: #D8E4F8; }}
    QPushButton#NavButton[active="true"] {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(79,141,255,0.18), stop:1 rgba(139,92,246,0.10));
        border: 1px solid rgba(79,141,255,0.32);
        color: #FFFFFF;
    }}
    QPushButton#NavButton[active="true"]:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 rgba(79,141,255,0.24), stop:1 rgba(139,92,246,0.14));
    }}

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background: #0A1120;
        border: 1px solid #1D2A46;
        border-radius: 10px;
        padding: 8px 11px;
        color: {p.text};
        selection-background-color: {a1};
        selection-color: #FFFFFF;
    }}
    QLineEdit:hover, QComboBox:hover, QSpinBox:hover {{ border-color: #2A3C5F; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus {{
        border-color: {a1};
        background: #0B1323;
    }}
    QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {{ color: #5D6A83; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
    QComboBox QAbstractItemView {{
        background: #0E1728;
        border: 1px solid #233252;
        border-radius: 8px;
        padding: 4px;
        selection-background-color: #1A2742;
        color: {p.text};
    }}
    QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        background: #111B2E;
        border: none;
        width: 16px;
    }}

    QCheckBox {{ color: {p.text_muted}; spacing: 9px; }}
    QCheckBox::indicator {{
        width: 17px; height: 17px;
        border: 1px solid #2A3A5A;
        border-radius: 5px;
        background: #0A1120;
    }}
    QCheckBox::indicator:hover {{ border-color: {a1}; }}
    QCheckBox::indicator:checked {{
        background: {a1};
        border-color: {a2};
    }}

    QProgressBar {{
        background: #0A1120;
        border: none;
        border-radius: 4px;
        max-height: 7px;
        min-height: 7px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        border-radius: 4px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {a1}, stop:1 {a3});
    }}

    QMenu {{
        background: #0D1526;
        border: 1px solid #223150;
        border-radius: 10px;
        padding: 6px;
        color: {p.text};
    }}
    QMenu::item {{ padding: 8px 18px; border-radius: 7px; }}
    QMenu::item:selected {{ background: #18243C; }}
    QMenu::separator {{ height: 1px; background: #1D2A46; margin: 5px 8px; }}

    QTabWidget::pane {{ border: none; background: transparent; }}
    QTabBar::tab {{
        background: transparent;
        color: {p.text_muted};
        padding: 8px 14px;
        border: none;
        border-bottom: 2px solid transparent;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{ color: #FFFFFF; border-bottom-color: {a1}; }}
    QTabBar::tab:hover {{ color: #D8E4F8; }}

    QSplitter::handle {{ background: {p.border_soft}; }}

    QStatusBar {{ background: {p.bg}; color: {p.text_muted}; }}
    """


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    font = app.font()
    font.setFamily("Noto Sans")
    font.setPointSize(10)
    app.setFont(font)


def repolish(widget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def draw_glow_rect(painter: QPainter, rect: QRectF, color: QColor, radius: float = 16) -> None:
    painter.save()
    painter.setPen(QPen(color.lighter(130), 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()

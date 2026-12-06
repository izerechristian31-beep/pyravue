"""Local, rule-based PYRAVUE assistant."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import show_toast
from ..widgets import (
    Card,
    EmptyState,
    IconTile,
    SectionHeader,
    badge,
    label,
)
from .base import Page


QUESTIONS = [
    "How big is my library?",
    "How do I resume a transfer?",
    "Is my data sent to the cloud?",
    "How do subtitles work?",
]


class AssistantPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "PYRAVUE Assistant",
            "A deterministic local helper that reads this installation's database. "
            "It is not a language model and cannot browse the internet.",
        )
        self.setObjectName("AssistantPage")
        self._turn = 0

        self.add_action(badge("Local rules · no cloud", "violet"))

        hero = Card(glass=True)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 18, 22, 18)
        hero_layout.setSpacing(14)
        hero_layout.addWidget(IconTile("sparkle", color=theme.P.violet, size=50))
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("Ask about this installation", "h2"))
        text.addWidget(
            label(
                "Answers come from the local SQLite database and documented rules. "
                "The assistant will say when it cannot measure or know something.",
                "muted",
                wrap=True,
            )
        )
        text.addWidget(
            label(
                "It never calls a cloud provider, never uploads questions, and does not "
                "pretend to be a general-purpose AI.",
                "dim",
                wrap=True,
            )
        )
        hero_layout.addLayout(text, 1)
        clear = QPushButton("Clear history")
        clear.setProperty("variant", "ghost")
        clear.clicked.connect(self._clear)
        hero_layout.addWidget(clear)
        self.add(hero)

        ask_card = Card()
        ask_layout = QVBoxLayout(ask_card)
        ask_layout.setContentsMargins(16, 14, 16, 14)
        ask_layout.setSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(9)
        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText(
            "Ask about your library, devices, transfers, subtitles or privacy…"
        )
        self.question_input.setClearButtonEnabled(True)
        self.question_input.setMinimumHeight(42)
        self.question_input.returnPressed.connect(self._ask)
        row.addWidget(self.question_input, 1)
        ask = QPushButton("Ask")
        ask.setProperty("variant", "primary")
        ask.setIcon(theme.icon("sparkle", "#FFFFFF", 15))
        ask.clicked.connect(self._ask)
        row.addWidget(ask)
        ask_layout.addLayout(row)

        chips = QHBoxLayout()
        chips.setSpacing(7)
        chips.addWidget(label("SUGGESTIONS", "dim"))
        for question in QUESTIONS:
            chip = QPushButton(question)
            chip.setProperty("variant", "chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, value=question: self._use(value))
            chips.addWidget(chip)
        chips.addStretch(1)
        ask_layout.addLayout(chips)
        self.add(ask_card)

        header = SectionHeader(
            "Conversation",
            "Stored locally so you can review what the assistant said.",
        )
        self.add(header)

        self.transcript = QVBoxLayout()
        self.transcript.setSpacing(9)
        self.add_layout(self.transcript)

        self.welcome = EmptyState(
            "sparkle",
            "Start with a concrete question",
            "The assistant can report real counts from your library, trust store and "
            "transfer history. For anything else it will point you to the relevant screen.",
            tone=theme.P.violet,
        )
        self.transcript.addWidget(self.welcome)
        self.add_stretch()
        self._render_history()

    # ------------------------------------------------------------------
    def _use(self, question: str) -> None:
        self.question_input.setText(question)
        self._ask()

    def _ask(self) -> None:
        question = self.question_input.text().strip()
        if not question:
            show_toast(self, "Type a question first", "amber")
            self.question_input.setFocus()
            return
        try:
            reply = self.manager.assistant.answer(question)
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Assistant failed: {exc}", "red")
            return
        self.welcome.setVisible(False)
        self._append(question, str(reply.get("answer") or ""), list(reply.get("sources") or []))
        self.question_input.clear()
        self.question_input.setFocus()

    def _append(self, question: str, answer: str, sources: list[str]) -> None:
        self._turn += 1
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(7)

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(badge("You", "gray"))
        prompt = label(question, "body", wrap=True)
        prompt.setStyleSheet("font-weight: 700; color: #EFF4FD;")
        top.addWidget(prompt, 1)
        layout.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(10)
        bottom.addWidget(IconTile("sparkle", color=theme.P.violet, size=34), 0, Qt.AlignmentFlag.AlignTop)
        body = QVBoxLayout()
        body.setSpacing(5)
        answer_label = label(answer, "body", wrap=True)
        answer_label.setStyleSheet("font-size: 13px; color: #CFDBEF;")
        body.addWidget(answer_label)
        source_row = QHBoxLayout()
        source_row.setSpacing(6)
        for source in sources[:4]:
            source_row.addWidget(badge(source.replace("_", " "), "violet"))
        source_row.addStretch(1)
        body.addLayout(source_row)
        bottom.addLayout(body, 1)
        layout.addLayout(bottom)
        self.transcript.addWidget(card)

    def _render_history(self) -> None:
        try:
            rows = list(reversed(self.manager.assistant.history(limit=6)))
        except Exception:  # noqa: BLE001
            rows = []
        if not rows:
            return
        divider = SectionHeader("Earlier questions", "Most recent conversation entries.")
        self.transcript.addWidget(divider)
        for row in rows:
            self._append(
                str(row.get("question") or ""),
                str(row.get("answer") or ""),
                [
                    part.strip()
                    for part in str(row.get("sources") or "").split(",")
                    if part.strip()
                ],
            )
        self.welcome.setVisible(False)

    def _clear(self) -> None:
        try:
            self.manager.assistant.clear_history()
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Could not clear assistant history: {exc}", "red")
            return
        while self.transcript.count():
            item = self.transcript.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.welcome = EmptyState(
            "sparkle",
            "History cleared",
            "Ask a new question about your library, devices, transfers, subtitles, "
            "offline mode or privacy.",
            tone=theme.P.violet,
        )
        self.transcript.addWidget(self.welcome)
        show_toast(self, "Assistant history cleared", "gray")

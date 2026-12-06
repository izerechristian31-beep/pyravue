"""On-demand SHA-256 storage integrity scanner."""

from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...network.manager import NetworkManager
from .. import theme
from ..async_utils import run_async, show_toast
from ..widgets import (
    Card,
    EmptyState,
    ErrorState,
    IconTile,
    LoadingState,
    SectionHeader,
    StatCard,
    badge,
    label,
    short_hash,
)
from .base import Page


class StorageIntegrityPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Storage Integrity",
            "Recompute SHA-256 for every catalogued file and record the evidence. A mismatch "
            "is reported, never silently deleted or “repaired”.",
        )
        self.setObjectName("StorageIntegrityPage")
        self._scanning = False

        self.scan_button = QPushButton("Run integrity scan")
        self.scan_button.setProperty("variant", "primary")
        self.scan_button.setIcon(theme.icon("shield", "#FFFFFF", 15))
        self.scan_button.clicked.connect(self._start_scan)
        self.add_action(self.scan_button)

        self.add_action(badge("On demand", "violet"))

        hero = Card(glass=True)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(21, 18, 21, 18)
        hero_layout.setSpacing(14)
        hero_layout.addWidget(IconTile("shield", color=theme.P.green, size=50))
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addWidget(label("Hash evidence, not automatic deletion", "h2"))
        text.addWidget(
            label(
                "Hashing a large library takes time. PYRAVUE reads each catalogued file, "
                "compares it with the stored SHA-256, and keeps a local scan record. Files "
                "that no longer exist are reported as missing, not marked corrupt.",
                "muted",
                wrap=True,
            )
        )
        text.addWidget(
            label(
                "A scan is a point-in-time result. Run it again after moving files or "
                "completing downloads.",
                "dim",
                wrap=True,
            )
        )
        hero_layout.addLayout(text, 1)
        self.add(hero)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stat_checked = StatCard("film", "Files checked", "—", tone=theme.P.primary)
        self.stat_ok = StatCard("check", "Verified", "—", tone=theme.P.green)
        self.stat_missing = StatCard("info", "Missing", "—", tone=theme.P.amber)
        self.stat_mismatch = StatCard("shield-off", "Changed", "—", tone=theme.P.red)
        for card in (
            self.stat_checked,
            self.stat_ok,
            self.stat_missing,
            self.stat_mismatch,
        ):
            stats.addWidget(card, 1)
        self.add_layout(stats)

        self.loading = LoadingState(
            "Scanning storage integrity…",
            "Hashing catalogued files in the background. You can keep using the rest of the app.",
            compact=True,
        )
        self.loading.setVisible(False)
        self.add(self.loading)

        self.error = ErrorState(
            "Integrity scan failed",
            "The scan did not complete. The library was not modified.",
            action_text="Try again",
            on_action=self._start_scan,
        )
        self.error.setVisible(False)
        self.add(self.error)

        self.empty_holder = EmptyState(
            "shield",
            "No integrity scan yet",
            "Run a scan to verify the stored SHA-256 of each catalogued file. Results are "
            "stored locally and listed below.",
            action_text="Run first scan",
            on_action=self._start_scan,
            tone=theme.P.green,
        )
        self.add(self.empty_holder)

        self.latest_header = SectionHeader(
            "Latest scan",
            "Bounded to the most recent 24 files for readability.",
        )
        self.add(self.latest_header)
        self.details_layout = QVBoxLayout()
        self.details_layout.setSpacing(7)
        self.add_layout(self.details_layout)

        self.history_header = SectionHeader(
            "Scan history",
            "Earlier scans remain available as the library changes.",
        )
        self.add(self.history_header)
        self.history_layout = QVBoxLayout()
        self.history_layout.setSpacing(7)
        self.add_layout(self.history_layout)
        self.add_stretch()
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        if self._scanning:
            return
        try:
            history = self.manager.integrity.history(limit=12)
        except Exception as exc:  # noqa: BLE001
            self.error.set_text("Could not read scan history", str(exc))
            self.error.setVisible(True)
            self.empty_holder.setVisible(False)
            return
        latest = history[0] if history else None
        self.empty_holder.setVisible(latest is None)
        self.latest_header.setVisible(latest is not None)
        self.history_header.setVisible(len(history) > 1)
        self._render_latest(latest)
        self._render_history(history[1:])

    def _start_scan(self) -> None:
        if self._scanning:
            return
        self._scanning = True
        self.scan_button.setEnabled(False)
        self.error.setVisible(False)
        self.loading.setVisible(True)
        self.empty_holder.setVisible(False)
        self.latest_header.setVisible(False)
        self.details_layout.setEnabled(False)

        async def job():
            return await asyncio.to_thread(self.manager.integrity.scan)

        def failed(exc: Exception) -> None:
            self._scanning = False
            self.scan_button.setEnabled(True)
            self.loading.setVisible(False)
            self.error.set_text("Integrity scan failed", str(exc))
            self.error.setVisible(True)
            show_toast(self, f"Integrity scan failed: {exc}", "red")

        def finished(_):
            self._scanning = False
            self.scan_button.setEnabled(True)
            self.loading.setVisible(False)
            self.details_layout.setEnabled(True)
            self.refresh()

        task = run_async(job(), on_error=failed)
        if task is None:
            self._scanning = False
            self.scan_button.setEnabled(True)
            self.loading.setVisible(False)
            self.error.set_text(
                "No event loop is running",
                "The scan needs the application event loop; launch PYRAVUE normally.",
            )
            self.error.setVisible(True)
            return
        task.add_done_callback(finished)

    def _render_latest(self, latest: Optional[dict]) -> None:
        while self.details_layout.count():
            item = self.details_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if latest is None:
            for card in (self.stat_checked, self.stat_ok, self.stat_missing, self.stat_mismatch):
                card.set_value("—", "")
            return
        checked = int(latest.get("videos_checked") or 0)
        ok = int(latest.get("ok_count") or 0)
        missing = int(latest.get("missing_count") or 0)
        mismatch = int(latest.get("mismatch_count") or 0)
        self.stat_checked.set_value(str(checked), latest.get("finished_at") or "recorded")
        self.stat_ok.set_value(str(ok), "matching hashes")
        self.stat_missing.set_value(str(missing), "files absent")
        self.stat_mismatch.set_value(str(mismatch), "hash mismatch")
        details = list(latest.get("details") or [])
        if missing or mismatch:
            self.details_layout.addWidget(
                label(
                    "Review the items below. PYRAVUE never deletes or overwrites a file "
                    "based on a scan result.",
                    "dim",
                    wrap=True,
                )
            )
        for entry in details[:24]:
            status = str(entry.get("status") or "unknown")
            tone = {
                "ok": "green",
                "missing": "amber",
                "unreadable": "amber",
                "mismatch": "red",
            }.get(status, "gray")
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(12, 9, 12, 9)
            layout.setSpacing(10)
            layout.addWidget(IconTile("film", color=theme.P.green if status == "ok" else theme.P.red, size=30))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(str(entry.get("title") or "Untitled"), "body"))
            text.addWidget(
                label(
                    f"{status.upper()} · expected {short_hash(entry.get('expected'))} · "
                    f"actual {short_hash(entry.get('actual'))}",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            layout.addWidget(badge(status, tone))
            self.details_layout.addWidget(card)
        if len(details) > 24:
            self.details_layout.addWidget(
                label(f"… and {len(details) - 24} more file(s) in the stored scan record.", "dim")
            )

    def _render_history(self, rows: list[dict]) -> None:
        while self.history_layout.count():
            item = self.history_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for row in rows:
            card = Card()
            layout = QHBoxLayout(card)
            layout.setContentsMargins(12, 9, 12, 9)
            layout.setSpacing(10)
            layout.addWidget(IconTile("clock", color=theme.P.primary, size=30))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(str(row.get("finished_at") or "Unknown time"), "body"))
            text.addWidget(
                label(
                    f"{int(row.get('videos_checked') or 0)} checked · "
                    f"{int(row.get('ok_count') or 0)} ok · "
                    f"{int(row.get('missing_count') or 0)} missing · "
                    f"{int(row.get('mismatch_count') or 0)} changed",
                    "dim",
                )
            )
            layout.addLayout(text, 1)
            tone = (
                "red"
                if int(row.get("mismatch_count") or 0)
                else ("amber" if int(row.get("missing_count") or 0) else "green")
            )
            layout.addWidget(badge(tone.upper(), tone))
            self.history_layout.addWidget(card)

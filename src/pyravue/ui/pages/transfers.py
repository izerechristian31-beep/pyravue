"""Transfer manager and distributed video storage dashboards."""

from __future__ import annotations

import os
import shutil
import time
from typing import Callable, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ...network.manager import NetworkManager
from ...network.models import PeerEndpoint
from .. import theme
from ..async_utils import run_async, show_toast
from ..widgets import (
    Card,
    EmptyState,
    FlowChips,
    IconTile,
    SectionHeader,
    StatCard,
    StatusDot,
    StorageBar,
    TransferCard,
    badge,
    format_bytes,
    hbox,
    label,
    open_folder,
    short_hash,
    vbox,
)
from .base import Page


class TransferDetailsDialog(QDialog):
    def __init__(self, transfer: dict, parent=None):
        super().__init__(parent)
        self.transfer = dict(transfer)
        self.setWindowTitle("PYRAVUE — Transfer details")
        self.setMinimumWidth(560)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(IconTile("transfer", color=theme.P.primary, size=46))
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(str(transfer.get("filename") or "Transfer"), "h2"))
        text.addWidget(
            label(
                f"From {transfer.get('peer_device_id') or 'local peer'}  ·  "
                f"status {str(transfer.get('status') or 'unknown').replace('_', ' ')}",
                "muted",
            )
        )
        top.addLayout(text, 1)
        root.addLayout(top)

        downloaded = int(transfer.get("downloaded_bytes") or 0)
        total = int(transfer.get("total_bytes") or 0)
        ratio = downloaded / total if total else 0
        from PySide6.QtWidgets import QProgressBar

        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setValue(int(ratio * 1000))
        bar.setTextVisible(False)
        root.addWidget(bar)
        root.addWidget(
            label(
                f"{format_bytes(downloaded)} of {format_bytes(total)} ({int(ratio * 100)}%)",
                "muted",
            )
        )

        for key, value in (
            ("Integrity", "SHA-256 verified before the file is published" if transfer.get("status") == "completed" else "Verification runs after the final byte"),
            ("Expected SHA-256", transfer.get("expected_sha256") or "Not provided"),
            ("Local path", transfer.get("local_path") or "—"),
            ("Partial file", transfer.get("part_path") or "—"),
            ("Resume", "Supported via HTTP Range when a .part file exists"),
            ("Updated", transfer.get("updated_at") or "—"),
            ("Error", transfer.get("error_message") or "None"),
        ):
            row = QHBoxLayout()
            row.setSpacing(12)
            caption = label(key.upper(), "dim")
            caption.setFixedWidth(150)
            row.addWidget(caption)
            row.addWidget(label(str(value), "muted", wrap=True, selectable=True), 1)
            root.addLayout(row)

        note = label(
            "PYRAVUE writes to a .part file, fsyncs it, verifies SHA-256, then atomically "
            "renames. Mismatched files are quarantined and never entered into the library.",
            "dim",
            wrap=True,
        )
        root.addWidget(note)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        path = transfer.get("local_path") or ""
        open_button = QPushButton("Open folder")
        open_button.setProperty("variant", "outline")
        open_button.setEnabled(bool(path and os.path.isdir(os.path.dirname(path))))
        open_button.clicked.connect(lambda: open_folder(os.path.dirname(path)))
        actions.addWidget(open_button)
        close = QPushButton("Close")
        close.setProperty("variant", "primary")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        actions.addStretch(1)
        root.addLayout(actions)


class TransfersPage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Transfers",
            "Resumable, integrity-checked transfers between trusted computers.",
        )
        self.setObjectName("TransfersPage")
        self._filter = "All"
        self._transfers: list[dict] = []

        compare = QPushButton("Compare sources")
        compare.setProperty("variant", "outline")
        compare.setIcon(theme.icon("activity", theme.P.text_muted, 15))
        compare.clicked.connect(self._compare_all)
        self.add_action(compare)

        self.add_action(badge("SHA-256 + resume", "violet"))

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stat_active = StatCard("transfer", "Active", "0", tone=theme.P.primary)
        self.stat_completed = StatCard("check", "Completed", "0", tone=theme.P.green)
        self.stat_failed = StatCard("shield-off", "Needs attention", "0", tone=theme.P.red)
        self.stat_bytes = StatCard("storage", "Verified data", "0 B", tone=theme.P.violet)
        for card in (self.stat_active, self.stat_completed, self.stat_failed, self.stat_bytes):
            stats.addWidget(card, 1)
        self.add_layout(stats)

        chips = FlowChips()
        self._filters = ["All", "Active", "Queued", "Interrupted", "Completed", "Failed"]
        for index, name in enumerate(self._filters):
            chips.add_chip(name, checked=index == 0)
        chips.changed.connect(self._on_filter)
        self.add(chips)

        self.list_layout = QVBoxLayout()
        self.list_layout.setSpacing(10)
        self.add_layout(self.list_layout)

        self.empty_holder = EmptyState(
            "transfer",
            "No transfers yet",
            "When you download a video from a trusted device, progress, speed and "
            "verification results appear here.",
            action_text="Browse remote libraries",
            on_action=lambda: self._go("remote"),
            compact=True,
        )
        self.add(self.empty_holder)
        self.empty_holder.setVisible(False)
        self.add_stretch()

        self._timer = QTimer(self)
        self._timer.setInterval(1800)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def _go(self, key: str) -> None:
        go = getattr(self.window(), "go_to", None)
        if callable(go):
            go(key)

    def _on_filter(self, index: int) -> None:
        if 0 <= index < len(self._filters):
            self._filter = self._filters[index]
            self.refresh()

    def refresh(self) -> None:
        transfers = self.manager.transfer_history(limit=200)
        self._transfers = transfers
        active = [
            item
            for item in transfers
            if item.get("status") in {"downloading", "verifying", "queued"}
        ]
        completed = [item for item in transfers if item.get("status") == "completed"]
        failed = [
            item
            for item in transfers
            if item.get("status") in {"failed", "integrity_failed", "interrupted"}
        ]
        verified = sum(int(item.get("downloaded_bytes") or 0) for item in completed)
        self.stat_active.set_value(str(len(active)), f"{len(transfers)} total")
        self.stat_completed.set_value(str(len(completed)), "hash verified")
        self.stat_failed.set_value(str(len(failed)), "review below")
        self.stat_bytes.set_value(format_bytes(verified), "finalized files")
        self._render()

    def _matches(self, transfer: dict) -> bool:
        status = str(transfer.get("status") or "")
        if self._filter == "All":
            return True
        if self._filter == "Active":
            return status in {"downloading", "verifying"}
        if self._filter == "Queued":
            return status == "queued"
        if self._filter == "Interrupted":
            return status == "interrupted"
        if self._filter == "Completed":
            return status == "completed"
        if self._filter == "Failed":
            return status in {"failed", "integrity_failed"}
        return True

    def _render(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        visible = [item for item in self._transfers if self._matches(item)]
        if not visible:
            self.empty_holder.setVisible(True)
            if self._transfers:
                self.empty_holder.set_title(f"No {self._filter.lower()} transfers")
                self.empty_holder.set_body("Switch filters to see the rest of the history.")
            else:
                self.empty_holder.set_title("No transfers yet")
                self.empty_holder.set_body(
                    "When you download a video from a trusted device, progress, speed and "
                    "verification results appear here."
                )
            return
        self.empty_holder.setVisible(False)
        for transfer in visible:
            status = str(transfer.get("status") or "")
            actions: list[tuple[str, str, Callable[[], None]]] = [
                ("Details", "ghost", lambda _=False, t=transfer: self._details(t))
            ]
            if status in {"downloading", "verifying"}:
                actions.insert(
                    0,
                    (
                        "Pause",
                        "outline",
                        lambda _=False, t=transfer: self._pause(t),
                    ),
                )
            if status in {"interrupted", "failed", "integrity_failed", "queued"}:
                actions.insert(
                    0,
                    (
                        "Resume",
                        "primary",
                        lambda _=False, t=transfer: self._resume(t),
                    ),
                )
            if status in {"failed", "integrity_failed", "interrupted"}:
                actions.insert(
                    1,
                    (
                        "Best source",
                        "ghost",
                        lambda _=False, t=transfer: self._find_source(t),
                    ),
                )
            path = str(transfer.get("local_path") or "")
            if path and os.path.isfile(path):
                actions.insert(
                    0,
                    (
                        "Open folder",
                        "outline",
                        lambda _=False, p=path: open_folder(os.path.dirname(p)),
                    ),
                )
            if status in {"failed", "integrity_failed", "interrupted"}:
                actions.append(
                    (
                        "Remove record",
                        "danger",
                        lambda _=False, t=transfer: self._delete(t),
                    )
                )
            self.list_layout.addWidget(TransferCard(transfer, actions=actions))

    def _pause(self, transfer: dict) -> None:
        try:
            requested = self.manager.pause_transfer(int(transfer["id"]))
        except Exception as exc:  # noqa: BLE001
            show_toast(self, f"Could not pause transfer: {exc}", "red")
            return
        if requested:
            show_toast(
                self,
                "Pause requested — the .part file is retained for resume",
                "amber",
            )
            self.refresh()
        else:
            show_toast(
                self,
                "That transfer is not active in this session; nothing to pause",
                "amber",
            )

    def _resume(self, transfer: dict) -> None:
        try:
            transfer_id = int(transfer["id"])
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Resuming from the retained .part file…", "blue")

        async def job():
            return await self.manager.resume_transfer(transfer_id)

        def failed(exc: Exception) -> None:
            show_toast(self, f"Resume failed: {exc}", "red")
            self.refresh()

        task = run_async(job(), on_error=failed)
        if task is None:
            show_toast(self, "Resume needs the application event loop", "amber")
            return
        task.add_done_callback(self._resume_finished)

    def _resume_finished(self, finished) -> None:
        try:
            result = finished.result()
        except Exception:  # noqa: BLE001 - reported by run_async
            self.refresh()
            return
        path = getattr(result, "path", None)
        if path:
            show_toast(self, f"Resumed and verified {os.path.basename(path)}", "green")
        self.refresh()

    def _find_source(self, transfer: dict) -> None:
        title = str(transfer.get("filename") or transfer.get("title") or "")
        show_toast(self, "Measuring trusted devices for a matching source…", "blue")

        async def job():
            return await self.manager.find_sources(title)

        def failed(exc: Exception) -> None:
            show_toast(self, f"Source comparison failed: {exc}", "red")

        task = run_async(job(), on_error=failed)
        if task is None:
            show_toast(self, "Source comparison needs the application event loop", "amber")
            return
        task.add_done_callback(self._sources_finished)

    def _compare_all(self) -> None:
        show_toast(self, "Comparing all trusted devices…", "blue")

        async def job():
            return await self.manager.find_sources("")

        def failed(exc: Exception) -> None:
            show_toast(self, f"Source comparison failed: {exc}", "red")

        task = run_async(job(), on_error=failed)
        if task is None:
            show_toast(self, "Source comparison needs the application event loop", "amber")
            return
        task.add_done_callback(self._sources_finished)

    def _sources_finished(self, finished) -> None:
        try:
            sources = finished.result()
        except Exception:  # noqa: BLE001 - reported by run_async
            return
        measured = [
            source
            for source in sources
            if source.get("latency_ms") is not None and source.get("matched", True)
        ]
        if measured:
            fastest = measured[0]
            show_toast(
                self,
                f"Fastest measured source: {fastest.get('device_name')} "
                f"({float(fastest['latency_ms']):.0f} ms, "
                f"{int(fastest.get('match_count') or 0)} match(es))",
                "green",
            )
        elif sources:
            show_toast(
                self,
                "No trusted device answered with a matching shareable title",
                "amber",
            )
        else:
            show_toast(self, "No trusted devices to compare", "amber")

    def _details(self, transfer: dict) -> None:
        TransferDetailsDialog(transfer, self.window()).exec()

    def _delete(self, transfer: dict) -> None:
        try:
            self.manager.transfers.delete(int(transfer["id"]))
        except (KeyError, TypeError, ValueError):
            return
        show_toast(self, "Transfer record removed", "gray")
        self.refresh()


class DistributedStoragePage(Page):
    def __init__(self, manager: NetworkManager):
        super().__init__(
            manager,
            "Distributed Storage",
            "See which computer physically holds each video. Remote sizes are only shown "
            "after a real measurement from that device.",
        )
        self.setObjectName("DistributedStoragePage")
        self._measurements: dict[str, dict] = {}

        scan = QPushButton("Measure trusted devices")
        scan.setProperty("variant", "primary")
        scan.setIcon(theme.icon("activity", "#FFFFFF", 15))
        scan.clicked.connect(self._measure_all)
        self.add_action(scan)

        refresh = QPushButton("Refresh")
        refresh.setProperty("variant", "outline")
        refresh.clicked.connect(self.refresh)
        self.add_action(refresh)

        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stat_library = StatCard("film", "Catalogued on this PC", "0 B", tone=theme.P.primary)
        self.stat_shared = StatCard("upload", "Shared over LAN", "0 B", tone=theme.P.green)
        self.stat_disk = StatCard("storage", "Download volume", "0 B", tone=theme.P.violet)
        self.stat_remote = StatCard("devices", "Measured remote", "—", tone=theme.P.cyan)
        for card in (self.stat_library, self.stat_shared, self.stat_disk, self.stat_remote):
            stats.addWidget(card, 1)
        self.add_layout(stats)

        columns = QHBoxLayout()
        columns.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(14)
        left.addWidget(
            SectionHeader(
                "This computer",
                "Local library distribution between shareable and private titles.",
            )
        )
        local_card = Card()
        local_layout = QVBoxLayout(local_card)
        local_layout.setContentsMargins(18, 17, 18, 17)
        local_layout.setSpacing(10)
        self.local_title = label("—", "h2")
        local_layout.addWidget(self.local_title)
        self.local_caption = label("—", "muted", wrap=True)
        local_layout.addWidget(self.local_caption)
        self.storage_bar = StorageBar(height=16)
        local_layout.addWidget(self.storage_bar)
        self.legend = QHBoxLayout()
        self.legend.setSpacing(14)
        local_layout.addLayout(self.legend)
        left.addWidget(local_card)

        left.addWidget(SectionHeader("Largest local videos", "Physically stored on this computer."))
        self.video_layout = QVBoxLayout()
        self.video_layout.setSpacing(8)
        left.addLayout(self.video_layout)
        left.addStretch(1)
        columns.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(
            SectionHeader(
                "Trusted devices",
                "Press Measure to fetch real shareable-library counts and sizes from each peer.",
            )
        )
        self.device_layout = QVBoxLayout()
        self.device_layout.setSpacing(9)
        right.addLayout(self.device_layout)
        self.device_empty = label("No trusted devices to measure.", "muted", wrap=True)
        right.addWidget(self.device_empty)
        right.addStretch(1)
        right_wrap = QWidget()
        right_wrap.setLayout(right)
        right_wrap.setFixedWidth(390)
        columns.addWidget(right_wrap)

        self.add_layout(columns, 1)
        self.status = label("", "dim", wrap=True)
        self.add(self.status)
        self.add_stretch()
        self.refresh()

    def refresh(self) -> None:
        videos = self.manager.library.list_videos()
        total = sum(int(video.get("size_bytes") or 0) for video in videos)
        shared = sum(
            int(video.get("size_bytes") or 0) for video in videos if video.get("shareable")
        )
        download_dir = self.manager.config.download_dir()
        try:
            usage = shutil.disk_usage(download_dir)
            disk_text = f"{format_bytes(usage.used)} used of {format_bytes(usage.total)}"
        except OSError:
            disk_text = "download volume unavailable"
        measured = [
            value
            for value in self._measurements.values()
            if value.get("ok")
        ]
        remote_bytes = sum(int(value.get("bytes") or 0) for value in measured)

        self.stat_library.set_value(format_bytes(total), f"{len(videos)} title(s)")
        self.stat_shared.set_value(format_bytes(shared), "available to peers")
        self.stat_disk.set_value(format_bytes(total), "library footprint")
        self.stat_remote.set_value(
            format_bytes(remote_bytes) if measured else "—",
            f"{len(measured)} measured" if measured else "not measured",
        )

        self.local_title.setText(self.manager.device_name)
        self.local_caption.setText(
            f"{len(videos)} title(s) · {format_bytes(total)} catalogued · {disk_text} on the "
            f"download volume"
        )
        self.storage_bar.set_segments(
            [(shared, theme.P.green), (max(0, total - shared), theme.P.violet)]
            if total
            else []
        )
        while self.legend.count():
            item = self.legend.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for text, color in (
            (f"Shareable {format_bytes(shared)}", theme.P.green),
            (f"Private {format_bytes(max(0, total - shared))}", theme.P.violet),
        ):
            row = QHBoxLayout()
            row.setSpacing(6)
            row.addWidget(StatusDot("green" if color == theme.P.green else "violet"))
            row.addWidget(label(text, "muted"))
            self.legend.addLayout(row)
        self.legend.addStretch(1)

        while self.video_layout.count():
            item = self.video_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        largest = sorted(videos, key=lambda v: int(v.get("size_bytes") or 0), reverse=True)[:6]
        if not largest:
            self.video_layout.addWidget(label("No videos catalogued yet.", "muted"))
        for video in largest:
            row = Card()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(12, 9, 12, 9)
            row_layout.setSpacing(10)
            row_layout.addWidget(IconTile("film", color=theme.P.primary, size=30))
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(label(str(video.get("title") or "Untitled"), "body"))
            text.addWidget(
                label(f"This computer · {short_hash(video.get('sha256'))}", "dim")
            )
            row_layout.addLayout(text, 1)
            row_layout.addWidget(label(format_bytes(video.get("size_bytes")), "muted"))
            row_layout.addWidget(
                badge("Shared", "green") if video.get("shareable") else badge("Private", "gray")
            )
            self.video_layout.addWidget(row)

        self._render_devices()

    def _render_devices(self) -> None:
        while self.device_layout.count():
            item = self.device_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        rows = self.manager.trust.list_approved()
        self.device_empty.setVisible(not rows)
        for row in rows:
            device_id = row["device_id"]
            measurement = self._measurements.get(device_id)
            card = Card()
            layout = QVBoxLayout(card)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(7)
            top = QHBoxLayout()
            top.setSpacing(10)
            top.addWidget(IconTile("monitor", color=theme.P.violet, size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(row.get("device_name") or device_id, "h3"))
            text.addWidget(label(f"{row.get('host')}:{row.get('port')}", "dim"))
            top.addLayout(text, 1)
            if measurement and measurement.get("ok"):
                top.addWidget(badge("Measured", "green"))
            elif measurement and not measurement.get("ok"):
                top.addWidget(badge("Unavailable", "red"))
            else:
                top.addWidget(badge("Not measured", "gray"))
            layout.addLayout(top)
            if measurement and measurement.get("ok"):
                layout.addWidget(
                    label(
                        f"{measurement['count']} shareable title(s) · "
                        f"{format_bytes(measurement['bytes'])} · measured "
                        f"{measurement['when']}",
                        "muted",
                        wrap=True,
                    )
                )
            else:
                layout.addWidget(
                    label(
                        measurement.get("error") if measurement else
                        "Storage on this device has not been measured in this session.",
                        "dim",
                        wrap=True,
                    )
                )
            measure = QPushButton("Measure")
            measure.setProperty("variant", "outline")
            measure.clicked.connect(
                lambda _=False, did=device_id: self._measure(did)
            )
            layout.addWidget(measure)
            self.device_layout.addWidget(card)

    def _measure_all(self) -> None:
        rows = self.manager.trust.list_approved()
        if not rows:
            show_toast(self, "No trusted devices to measure", "amber")
            return
        for row in rows:
            self._measure(row["device_id"])

    def _measure(self, device_id: str) -> None:
        row = self.manager.trust.get(device_id)
        if not row or not row.get("host") or not row.get("port"):
            show_toast(self, "This device has no stored address", "amber")
            return
        peer = PeerEndpoint(
            device_id=device_id,
            device_name=row.get("device_name") or device_id,
            host=str(row["host"]),
            port=int(row["port"]),
            source="trusted",
        )
        self.status.setText(f"Measuring {peer.device_name}…")

        async def job():
            try:
                videos = await self.manager.remote_videos(peer)
            except Exception as exc:  # noqa: BLE001
                self._measurements[device_id] = {
                    "ok": False,
                    "error": f"Unavailable: {exc}",
                    "when": time.strftime("%H:%M:%S"),
                }
                self.status.setText(f"{peer.device_name} could not be measured: {exc}")
                self.refresh()
                return
            self._measurements[device_id] = {
                "ok": True,
                "count": len(videos),
                "bytes": sum(int(video.get("size_bytes") or 0) for video in videos),
                "when": time.strftime("%H:%M:%S"),
            }
            self.status.setText(
                f"Measured {peer.device_name}: {len(videos)} shareable title(s). "
                "Values came from the peer over your LAN."
            )
            self.refresh()

        run_async(job(), on_error=lambda exc: self._measure_failed(peer, exc))

    def _measure_failed(self, peer: PeerEndpoint, exc: Exception) -> None:
        self._measurements[peer.device_id] = {
            "ok": False,
            "error": f"Unavailable: {exc}",
            "when": time.strftime("%H:%M:%S"),
        }
        self.status.setText(f"{peer.device_name} could not be measured: {exc}")
        self.refresh()

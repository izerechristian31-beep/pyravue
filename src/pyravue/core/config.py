"""Device configuration persisted in the SQLite settings table."""

from __future__ import annotations

import json
import os
import socket
import uuid
from typing import Any, Optional

from .database import Database, db


class ConfigService:
    def __init__(self, database: Optional[Database] = None):
        # ``database`` is injectable so tests and multi-peer processes can use
        # isolated settings without touching the default user database.
        self._db = database if database is not None else db
        self._ensure_defaults()

    @property
    def database(self) -> Database:
        return self._db

    def _ensure_defaults(self) -> None:
        defaults = {
            "device_id": str(uuid.uuid4()),
            "device_name": socket.gethostname() or "pyravue-device",
            "shared_folders": "[]",
            "download_dir": os.path.expanduser("~/Downloads/pyravue"),
            "server_port": "8080",
            "bind_host": "auto",
            "discovery_enabled": "1",
        }
        for key, value in defaults.items():
            if self.get_setting(key) is None:
                self.set_setting(key, value)

        download_dir = self.get_setting("download_dir")
        try:
            os.makedirs(download_dir, exist_ok=True)
        except OSError:
            # A read-only / unusual home directory should not prevent the app
            # from starting; download operations will surface a clear error.
            pass

    def get_setting(self, key: str) -> Optional[str]:
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cursor.fetchone()
            return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self._db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
            conn.commit()

    def get_json(self, key: str, default: Any = None) -> Any:
        raw = self.get_setting(key)
        if raw is None:
            return default
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            return default

    def set_json(self, key: str, value: Any) -> None:
        self.set_setting(key, json.dumps(value))

    # Convenience accessors -------------------------------------------------
    def device_id(self) -> str:
        return self.get_setting("device_id") or ""

    def device_name(self) -> str:
        return self.get_setting("device_name") or "pyravue-device"

    def download_dir(self) -> str:
        path = self.get_setting("download_dir") or os.path.expanduser("~/Downloads/pyravue")
        os.makedirs(path, exist_ok=True)
        return path

    def server_port(self) -> int:
        raw = self.get_setting("server_port") or "8080"
        try:
            return int(raw)
        except (TypeError, ValueError):
            return 8080

    def bind_host(self) -> str:
        return self.get_setting("bind_host") or "auto"

    def discovery_enabled(self) -> bool:
        return (self.get_setting("discovery_enabled") or "1").lower() not in {
            "0",
            "false",
            "no",
        }

    def shared_folders(self) -> list[str]:
        value = self.get_json("shared_folders", [])
        if not isinstance(value, list):
            return []
        return [str(item) for item in value]

    def set_shared_folders(self, folders: list[str]) -> None:
        self.set_json("shared_folders", list(folders))


config_service = ConfigService()

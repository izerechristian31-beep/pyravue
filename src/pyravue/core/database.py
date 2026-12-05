import sqlite3
import os
from typing import Optional

class Database:
    def __init__(self, db_path: Optional[str] = None):
        if db_path is None:
            data_dir = os.environ.get("PYRAVUE_DATA_DIR")
            if not data_dir:
                data_dir = os.path.expanduser("~/.local/share/pyravue")
            
            os.makedirs(data_dir, exist_ok=True)
            self.db_path = os.path.join(data_dir, "pyravue.db")
        else:
            # Ensure the directory for the provided path exists if it's a file path
            dir_name = os.path.dirname(db_path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)
            self.db_path = db_path
            
        self._init_db()

    def get_connection(self):
        # A short busy timeout makes concurrent reader/writer access from the
        # network server and UI reliable without a separate DB server.
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_db(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Users table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Settings table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
            """)
            
            # Local Videos table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS local_videos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    path TEXT UNIQUE NOT NULL,
                    size_bytes INTEGER,
                    sha256 TEXT,
                    duration_sec REAL,
                    rights_label TEXT,
                    shareable INTEGER DEFAULT 1,
                    source_url TEXT,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Trusted Devices table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trusted_devices (
                    device_id TEXT PRIMARY KEY,
                    device_name TEXT,
                    host TEXT,
                    port INTEGER,
                    auth_token TEXT,
                    approved INTEGER DEFAULT 0,
                    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Transfers table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS transfers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    peer_device_id TEXT,
                    video_id INTEGER,
                    filename TEXT,
                    expected_sha256 TEXT,
                    total_bytes INTEGER,
                    downloaded_bytes INTEGER DEFAULT 0,
                    status TEXT,
                    local_path TEXT,
                    part_path TEXT,
                    error_message TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Discovery Cache table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS discovery_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT,
                    external_id TEXT,
                    title TEXT,
                    category TEXT,
                    genre TEXT,
                    description TEXT,
                    thumbnail_url TEXT,
                    official_url TEXT,
                    rights_label TEXT,
                    region_note TEXT,
                    shareable_p2p INTEGER DEFAULT 1,
                    metadata_json TEXT,
                    cached_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Indexes used by the Stage 2 P2P engine and library views.
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_local_videos_shareable "
                "ON local_videos(shareable)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_trusted_devices_approved "
                "ON trusted_devices(approved)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_transfers_status "
                "ON transfers(status)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_discovery_cache_source "
                "ON discovery_cache(source)"
            )
            conn.commit()

db = Database()

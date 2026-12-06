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

            # Local playback progress (durable per-video resume points).
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS playback_progress (
                    video_id INTEGER PRIMARY KEY,
                    position_sec REAL NOT NULL DEFAULT 0,
                    duration_sec REAL NOT NULL DEFAULT 0,
                    completed INTEGER DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Imported external subtitle tracks.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS subtitle_tracks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    video_id INTEGER NOT NULL,
                    path TEXT NOT NULL,
                    label TEXT,
                    language TEXT,
                    format TEXT,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(video_id, path)
                )
            """)

            # Granular per-device permissions. Absence of a row means the safe
            # defaults in DevicePermissionStore apply.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS device_permissions (
                    device_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    allowed INTEGER NOT NULL DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (device_id, scope)
                )
            """)

            # Append-only audit/decision log. Used by the Brain, health events,
            # and local assistant so history is real rather than simulated.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT,
                    severity TEXT DEFAULT 'info',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Storage integrity scan history.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS integrity_scans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    finished_at TIMESTAMP,
                    videos_checked INTEGER DEFAULT 0,
                    ok_count INTEGER DEFAULT 0,
                    missing_count INTEGER DEFAULT 0,
                    mismatch_count INTEGER DEFAULT 0,
                    details_json TEXT
                )
            """)

            # Queued actions created while offline-first mode is active.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS offline_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Local natural-language search and assistant history.
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS search_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query TEXT NOT NULL,
                    source TEXT DEFAULT 'local',
                    result_count INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS assistant_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    sources TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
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
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_playback_progress_updated "
                "ON playback_progress(updated_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_subtitle_tracks_video "
                "ON subtitle_tracks(video_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_device_permissions_device "
                "ON device_permissions(device_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_log_created "
                "ON audit_log(created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_log_category "
                "ON audit_log(category)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_integrity_scans_started "
                "ON integrity_scans(started_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_offline_queue_status "
                "ON offline_queue(status, created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_search_history_created "
                "ON search_history(created_at)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_assistant_history_created "
                "ON assistant_history(created_at)"
            )
            conn.commit()

db = Database()

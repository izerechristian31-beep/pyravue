import os
from pyravue.core.database import Database

def test_db_init():
    db_path = "test_pyravue.db"
    if os.path.exists(db_path):
        os.remove(db_path)
    
    db = Database(db_path)
    assert os.path.exists(db_path)
    
    with db.get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cursor.fetchall()]
        assert "users" in tables
        assert "settings" in tables
        assert "local_videos" in tables
    
    os.remove(db_path)

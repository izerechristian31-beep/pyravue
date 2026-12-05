import os
from pyravue.core.auth import AuthService
from pyravue.core.database import Database

def test_auth_flow(monkeypatch):
    db_path = "test_auth.db"
    if os.path.exists(db_path):
        os.remove(db_path)
    
    test_db = Database(db_path)
    # Monkeypatch the db instance in auth.py
    import pyravue.core.auth as auth_mod
    monkeypatch.setattr(auth_mod, "db", test_db)
    
    auth = AuthService()
    assert auth.signup("testuser", "password123") is True
    assert auth.signup("testuser", "password123") is False # Duplicate
    
    assert auth.login("testuser", "password123") is True
    assert auth.login("testuser", "wrong") is False
    assert auth.login("nonexistent", "password123") is False
    
    os.remove(db_path)

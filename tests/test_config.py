import os
from pyravue.core.config import ConfigService
from pyravue.core.database import Database

def test_config_service(monkeypatch):
    db_path = "test_config.db"
    if os.path.exists(db_path):
        os.remove(db_path)
    
    test_db = Database(db_path)
    # Monkeypatch the db instance in config.py
    import pyravue.core.config as config_mod
    monkeypatch.setattr(config_mod, "db", test_db)
    
    config = ConfigService()
    device_id = config.get_setting("device_id")
    assert device_id is not None
    
    config.set_setting("test_key", "test_value")
    assert config.get_setting("test_key") == "test_value"
    
    os.remove(db_path)

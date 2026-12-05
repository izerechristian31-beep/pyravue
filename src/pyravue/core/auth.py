import hashlib
import os
import secrets
import hmac
from .database import db

class AuthService:
    ITERATIONS = 100000
    HASH_NAME = "sha256"

    def _hash_password(self, password: str, salt: bytes = None) -> tuple[str, str]:
        if salt is None:
            salt = secrets.token_bytes(16)
        pwd_hash = hashlib.pbkdf2_hmac(
            self.HASH_NAME,
            password.encode("utf-8"),
            salt,
            self.ITERATIONS
        )
        return pwd_hash.hex(), salt.hex()

    def signup(self, username, password) -> bool:
        pwd_hash, salt = self._hash_password(password)
        try:
            with db.get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO users (username, password_hash, salt) VALUES (?, ?, ?)",
                    (username, pwd_hash, salt)
                )
                conn.commit()
                return True
        except Exception:
            return False

    def login(self, username, password) -> bool:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT password_hash, salt FROM users WHERE username = ?", (username,))
            row = cursor.fetchone()
            if not row:
                return False
            
            stored_hash = row["password_hash"]
            salt = bytes.fromhex(row["salt"])
            
            check_hash, _ = self._hash_password(password, salt)
            return hmac.compare_digest(check_hash, stored_hash)

    def has_users(self) -> bool:
        with db.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users")
            return cursor.fetchone()[0] > 0

auth_service = AuthService()

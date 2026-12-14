"""Password hashing helpers for user accounts."""
from __future__ import annotations

import hashlib
import hmac
import os


class AuthService:
    """Hash and verify passwords using PBKDF2-HMAC-SHA256."""

    ITERATIONS = 100_000

    def hash_password(self, password: str) -> tuple[str, str]:
        salt = os.urandom(16).hex()
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), self.ITERATIONS
        ).hex()
        return digest, salt

    def verify_password(self, password: str, password_hash: str, salt: str) -> bool:
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), self.ITERATIONS
        ).hex()
        return hmac.compare_digest(digest, password_hash)
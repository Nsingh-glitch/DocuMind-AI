import base64
import hashlib

from cryptography.fernet import Fernet

from app.core.config import settings


def _fernet() -> Fernet:
    secret = (
        settings.integrations_encryption_key.get_secret_value()
        if settings.integrations_encryption_key is not None
        else settings.jwt_secret_key.get_secret_value()
    )
    try:
        key = secret.encode("ascii")
        return Fernet(key)
    except (UnicodeEncodeError, ValueError):
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
        return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")

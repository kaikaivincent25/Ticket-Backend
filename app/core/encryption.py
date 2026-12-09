import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from ..config import SENSITIVE_DATA_ENCRYPTION_KEY


def _fernet() -> Fernet:
    if not SENSITIVE_DATA_ENCRYPTION_KEY:
        raise RuntimeError("SENSITIVE_DATA_ENCRYPTION_KEY is not configured")
    raw = SENSITIVE_DATA_ENCRYPTION_KEY.encode()
    try:
        return Fernet(raw)
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
        return Fernet(derived)


def encrypt_value(value: Any) -> str:
    return _fernet().encrypt(json.dumps(value, separators=(",", ":")).encode()).decode()


def decrypt_value(value: str) -> Any:
    try:
        return json.loads(_fernet().decrypt(value.encode()).decode())
    except (InvalidToken, ValueError, TypeError) as error:
        raise ValueError("Invalid encrypted value") from error


def encrypt_sensitive_fields(data: dict[str, Any], sensitive_keys: set[str]) -> dict[str, Any]:
    return {
        key: {"encrypted": encrypt_value(value)} if key in sensitive_keys else value
        for key, value in data.items()
    }

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import asdict
from typing import Any

from miniapp_auth import TelegramMiniAppUser


class SessionAuthError(ValueError):
    pass


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64d(value: str) -> bytes:
    value += "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value.encode("ascii"))


def user_agent_hash(user_agent: str | None) -> str:
    return hashlib.sha256(str(user_agent or "").strip().encode("utf-8")).hexdigest()[:24]


def init_data_hash(init_data: str) -> str:
    return hashlib.sha256(init_data.encode("utf-8")).hexdigest()


def _key(secret: str) -> bytes:
    if not secret:
        raise SessionAuthError("session_secret_missing")
    return hashlib.sha256(secret.encode("utf-8")).digest()


def create_session_token(
    user: TelegramMiniAppUser,
    *,
    secret: str,
    user_agent: str | None,
    ttl_seconds: int = 7200,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "v": 1,
        "iat": now,
        "exp": now + max(300, int(ttl_seconds)),
        "uah": user_agent_hash(user_agent),
        "user": asdict(user),
    }
    encoded = _b64e(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = _b64e(hmac.new(_key(secret), encoded.encode("ascii"), hashlib.sha256).digest())
    return f"{encoded}.{signature}"


def validate_session_token(
    token: str,
    *,
    secret: str,
    user_agent: str | None,
) -> TelegramMiniAppUser:
    try:
        encoded, signature = token.split(".", 1)
    except ValueError as exc:
        raise SessionAuthError("session_invalid") from exc
    expected = _b64e(hmac.new(_key(secret), encoded.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, signature):
        raise SessionAuthError("session_invalid")
    try:
        payload = json.loads(_b64d(encoded))
    except Exception as exc:
        raise SessionAuthError("session_invalid") from exc
    now = int(time.time())
    if int(payload.get("v") or 0) != 1 or int(payload.get("exp") or 0) <= now:
        raise SessionAuthError("session_expired")
    if int(payload.get("iat") or 0) > now + 60:
        raise SessionAuthError("session_invalid")
    if not hmac.compare_digest(str(payload.get("uah") or ""), user_agent_hash(user_agent)):
        raise SessionAuthError("session_device_mismatch")
    user_data = payload.get("user")
    if not isinstance(user_data, dict):
        raise SessionAuthError("session_invalid")
    try:
        return TelegramMiniAppUser(**user_data)
    except Exception as exc:
        raise SessionAuthError("session_invalid") from exc

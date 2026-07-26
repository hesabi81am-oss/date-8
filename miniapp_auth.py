from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class MiniAppAuthError(ValueError):
    """Raised when Telegram Mini App init data is missing or invalid."""


@dataclass(frozen=True)
class TelegramMiniAppUser:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    language_code: str | None = None
    photo_url: str | None = None
    is_premium: bool = False


def validate_telegram_init_data(
    init_data: str,
    bot_token: str,
    *,
    max_age_seconds: int = 86_400,
    now: int | None = None,
) -> TelegramMiniAppUser:
    """Validate Telegram WebApp initData according to Telegram's HMAC scheme."""
    if not init_data or not init_data.strip():
        raise MiniAppAuthError("Telegram initData is missing.")
    if not bot_token:
        raise MiniAppAuthError("BOT_TOKEN is not configured.")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    received_hash = pairs.pop("hash", "")
    if not received_hash:
        raise MiniAppAuthError("Telegram initData hash is missing.")

    data_check_string = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calculated_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash):
        raise MiniAppAuthError("Telegram initData signature is invalid.")

    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError as exc:
        raise MiniAppAuthError("Telegram auth_date is invalid.") from exc

    current_time = int(time.time() if now is None else now)
    if auth_date <= 0 or auth_date > current_time + 60:
        raise MiniAppAuthError("Telegram auth_date is invalid.")
    if max_age_seconds > 0 and current_time - auth_date > max_age_seconds:
        raise MiniAppAuthError("Telegram initData has expired.")

    try:
        raw_user = json.loads(pairs.get("user", "{}"))
        user_id = int(raw_user["id"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise MiniAppAuthError("Telegram user payload is invalid.") from exc

    return TelegramMiniAppUser(
        id=user_id,
        first_name=str(raw_user.get("first_name") or "User")[:128],
        last_name=(str(raw_user.get("last_name"))[:128] if raw_user.get("last_name") else None),
        username=(str(raw_user.get("username"))[:64] if raw_user.get("username") else None),
        language_code=(str(raw_user.get("language_code"))[:16] if raw_user.get("language_code") else None),
        photo_url=(str(raw_user.get("photo_url"))[:2048] if raw_user.get("photo_url") else None),
        is_premium=bool(raw_user.get("is_premium", False)),
    )


def build_test_init_data(
    *,
    bot_token: str,
    user_id: int,
    first_name: str = "Test",
    username: str | None = "test_user",
    auth_date: int | None = None,
) -> str:
    """Create valid initData for local tests only."""
    from urllib.parse import urlencode

    ts = int(time.time() if auth_date is None else auth_date)
    user = {"id": user_id, "first_name": first_name}
    if username:
        user["username"] = username
    pairs = {
        "auth_date": str(ts),
        "query_id": "TEST_QUERY_ID",
        "user": json.dumps(user, separators=(",", ":"), ensure_ascii=False),
    }
    data_check_string = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(pairs)

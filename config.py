import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def _parse_admin_ids(value: str) -> set[int]:
    ids: set[int] = set()
    for item in value.replace(";", ",").split(","):
        item = item.strip()
        if not item:
            continue
        try:
            ids.add(int(item))
        except ValueError:
            raise ValueError(f"ADMIN_IDS contains a non-numeric Telegram user id: {item}")
    return ids


@dataclass(frozen=True)
class Settings:
    bot_token: str = os.getenv("BOT_TOKEN", "").strip()
    admin_ids: set[int] = None  # type: ignore[assignment]
    # Railway-safe default: if a Railway Volume is mounted at /data, the database is kept there.
    # Otherwise it uses ./data so local tests do not pollute the project root.
    default_db_path: str = "/data/dostino.sqlite3" if Path("/data").exists() else "data/dostino.sqlite3"
    db_path: str = os.getenv("DB_PATH", default_db_path)
    backup_dir: str = os.getenv("BACKUP_DIR", str(Path(db_path).parent / "backups"))
    miniapp_url: str = os.getenv("MINIAPP_URL", "").strip()
    miniapp_enabled: bool = os.getenv("MINIAPP_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    profile_approval_required: bool = os.getenv("PROFILE_APPROVAL_REQUIRED", "true").lower() in {"1", "true", "yes", "on"}
    free_daily_likes: int = int(os.getenv("FREE_DAILY_LIKES", "25"))
    vip_daily_likes: int = int(os.getenv("VIP_DAILY_LIKES", "250"))
    free_daily_messages: int = int(os.getenv("FREE_DAILY_MESSAGES", "80"))
    vip_daily_messages: int = int(os.getenv("VIP_DAILY_MESSAGES", "800"))
    support_username: str = os.getenv("SUPPORT_USERNAME", "").strip()
    miniapp_only_users: bool = os.getenv("MINIAPP_ONLY_USERS", "true").lower() in {"1", "true", "yes", "on"}
    miniapp_auth_max_age: int = int(os.getenv("MINIAPP_AUTH_MAX_AGE", "900"))
    miniapp_session_ttl: int = int(os.getenv("MINIAPP_SESSION_TTL", "7200"))
    miniapp_init_exchange_limit: int = int(os.getenv("MINIAPP_INIT_EXCHANGE_LIMIT", "3"))
    session_secret: str = os.getenv("DOSTINO_SESSION_SECRET", "").strip()
    miniapp_dev_mode: bool = os.getenv("MINIAPP_DEV_MODE", "false").lower() in {"1", "true", "yes", "on"}
    miniapp_dev_user_id: int = int(os.getenv("MINIAPP_DEV_USER_ID", "0") or 0)
    miniapp_dev_auto_approve: bool = os.getenv("MINIAPP_DEV_AUTO_APPROVE", "false").lower() in {"1", "true", "yes", "on"}
    port: int = int(os.getenv("PORT", "8080"))
    environment: str = os.getenv("APP_ENV", os.getenv("ENVIRONMENT", "production")).strip().lower()
    image_ocr_enabled: bool = os.getenv("IMAGE_OCR_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    image_scan_fail_closed: bool = os.getenv("IMAGE_SCAN_FAIL_CLOSED", "true").lower() in {"1", "true", "yes", "on"}
    image_max_pixels: int = int(os.getenv("IMAGE_MAX_PIXELS", "24000000"))
    image_max_dimension: int = int(os.getenv("IMAGE_MAX_DIMENSION", "2048"))
    media_scan_concurrency: int = int(os.getenv("MEDIA_SCAN_CONCURRENCY", "2"))
    media_download_concurrency: int = int(os.getenv("MEDIA_DOWNLOAD_CONCURRENCY", "2"))
    ws_ticket_limit_per_minute: int = int(os.getenv("WS_TICKET_LIMIT_PER_MINUTE", "12"))
    ws_max_payload_bytes: int = int(os.getenv("WS_MAX_PAYLOAD_BYTES", "16384"))
    redis_url: str = os.getenv("REDIS_URL", "").strip()
    backup_remote_dir: str = os.getenv("BACKUP_REMOTE_DIR", "").strip()
    backup_hmac_secret: str = os.getenv("BACKUP_HMAC_SECRET", "").strip()
    backup_s3_bucket: str = os.getenv("BACKUP_S3_BUCKET", "").strip()
    backup_s3_prefix: str = os.getenv("BACKUP_S3_PREFIX", "dostino/backups").strip().strip("/")
    backup_s3_endpoint: str = os.getenv("BACKUP_S3_ENDPOINT", "").strip()
    backup_s3_region: str = os.getenv("BACKUP_S3_REGION", "auto").strip()
    image_ocr_languages: str = os.getenv("IMAGE_OCR_LANGUAGES", "eng+fas").strip()
    log_retention_days: int = int(os.getenv("LOG_RETENTION_DAYS", "90"))
    behavior_retention_days: int = int(os.getenv("BEHAVIOR_RETENTION_DAYS", "180"))
    database_busy_timeout_ms: int = int(os.getenv("DATABASE_BUSY_TIMEOUT_MS", "10000"))
    database_backup_interval_seconds: int = int(os.getenv("DATABASE_BACKUP_INTERVAL_SECONDS", "21600"))
    database_backup_on_startup: bool = os.getenv("DATABASE_BACKUP_ON_STARTUP", "false").lower() in {"1", "true", "yes", "on"}

    def __post_init__(self):
        object.__setattr__(self, "admin_ids", _parse_admin_ids(os.getenv("ADMIN_IDS", "")))
        if not self.bot_token:
            raise RuntimeError("BOT_TOKEN is missing. Put it in .env or environment variables.")
        railway_detected = any(os.getenv(name) for name in ("RAILWAY_ENVIRONMENT", "RAILWAY_PROJECT_ID", "RAILWAY_SERVICE_ID"))
        if self.miniapp_dev_mode and (railway_detected or self.environment not in {"development", "dev", "local", "test"}):
            raise RuntimeError("MINIAPP_DEV_MODE is forbidden outside local/test environments.")
        if self.miniapp_auth_max_age < 60 or self.miniapp_auth_max_age > 3600:
            raise RuntimeError("MINIAPP_AUTH_MAX_AGE must be between 60 and 3600 seconds.")
        if self.miniapp_session_ttl < 300 or self.miniapp_session_ttl > 86400:
            raise RuntimeError("MINIAPP_SESSION_TTL must be between 300 and 86400 seconds.")
        if self.miniapp_init_exchange_limit < 1 or self.miniapp_init_exchange_limit > 20:
            raise RuntimeError("MINIAPP_INIT_EXCHANGE_LIMIT must be between 1 and 20.")
        if self.ws_max_payload_bytes < 1024 or self.ws_max_payload_bytes > 262144:
            raise RuntimeError("WS_MAX_PAYLOAD_BYTES must be between 1024 and 262144 bytes.")
        if self.environment in {"production", "prod"}:
            if not self.image_ocr_enabled:
                raise RuntimeError("IMAGE_OCR_ENABLED=false is forbidden in production.")
            if not self.image_scan_fail_closed:
                raise RuntimeError("IMAGE_SCAN_FAIL_CLOSED=false is forbidden in production.")


settings = Settings()

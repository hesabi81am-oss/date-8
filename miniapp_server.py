from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import sqlite3
import secrets
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from telegram import InputFile, Update
from telegram.constants import ParseMode

from bot import (
    PROFILE_PHOTO_POLICY_TEXT,
    PROFILE_PHOTO_POLICY_TEXT_EN,
    PRIVACY_TEXT,
    PRIVACY_TEXT_EN,
    RULES_TEXT,
    RULES_TEXT_EN,
    RULES_VERSION,
    admin_ids_for,
    build_app,
    db,
    run_daily_automations,
)
from config import settings
from keyboards import admin_photo_review, admin_profile_review, payment_receipt_actions, miniapp_button
from miniapp_auth import MiniAppAuthError, TelegramMiniAppUser, validate_telegram_init_data
from api_i18n import requested_language, translate_detail
from media_safety import ImageScanResult, MediaSafetyError, scan_and_sanitize_image, scan_video_frames_for_contact, validate_ocr_runtime
from moderation import detect_contact_info, strip_disallowed_contact
from backup_offsite import upload_backup
from realtime_backend import RealtimeBackend
from session_auth import SessionAuthError, create_session_token, init_data_hash, user_agent_hash, validate_session_token
from observability import configure_logging, metrics, new_request_id, structured

configure_logging()
logger = logging.getLogger("dostino.miniapp")

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_INTRO_BYTES = 20 * 1024 * 1024
MAX_INTRO_SECONDS = 30
MEDIA_CACHE_MAX_BYTES = 32 * 1024 * 1024
MEDIA_CACHE_TTL_SECONDS = 300
ONLINE_WINDOW_SECONDS = 180
PROFILE_REQUIRED_FIELDS = ("nickname", "age", "gender", "looking_for", "city", "goal", "interests", "bio")
ALLOWED_GENDERS = {"مرد", "زن", "سایر", "male", "female", "other"}
ALLOWED_LOOKING_FOR = {"مرد", "زن", "همه", "male", "female", "everyone"}


def _row(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _recently_active(value: Any) -> bool:
    if not value:
        return False
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() <= ONLINE_WINDOW_SECONDS
    except Exception:
        return False


def _is_future(value: Any) -> bool:
    if not value:
        return False
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc) > datetime.now(timezone.utc)
    except Exception:
        return False


def _resolve_user_ref(value: str | int) -> int:
    raw = str(value or "").strip()
    resolved = db.resolve_public_id(raw)
    if resolved is not None:
        return resolved
    if settings.miniapp_dev_mode and raw.isdigit():
        return int(raw)
    raise HTTPException(404, "پروفایل فعال پیدا نشد.")


def _safe_profile(profile: Any, *, include_private: bool = False, viewer_id: int | None = None) -> dict[str, Any] | None:
    if not profile:
        return None
    data = dict(profile)
    profile_user_id = int(data["user_id"])
    public_id = str(data.get("public_id") or db.public_id_for_user(profile_user_id))
    is_online = realtime.is_online(profile_user_id) or _recently_active(data.get("last_active"))
    result = {
        "id": public_id,
        "user_id": public_id,
        "nickname": data.get("nickname"),
        "age": data.get("age"),
        "gender": data.get("gender"),
        "looking_for": data.get("looking_for"),
        "city": data.get("city"),
        "goal": data.get("goal"),
        "interests": data.get("interests"),
        "bio": data.get("bio"),
        "status": data.get("status"),
        "has_photo": bool(data.get("photo_file_id")),
        "photo_url": f"/api/profile-photo/{public_id}" if data.get("photo_file_id") else None,
        "intro_type": data.get("intro_type"),
        "intro_url": f"/api/profile-intro/{public_id}" if data.get("intro_file_id") else None,
        "is_vip": db.is_vip(profile_user_id),
        "verified": str(data.get("status") or "") == "approved",
        "trust_score": int(data.get("trust_score") or 50),
        "last_active": data.get("last_active"),
        "online": is_online,
        "boosted": _is_future(data.get("boost_until")),
    }
    if viewer_id is not None and viewer_id != profile_user_id:
        result["compatibility"] = db.compatibility_score(viewer_id, profile_user_id)
    if include_private:
        result.update(
            {
                # Telegram username is never exposed to another user; this field is only returned for the owner/admin.
                "username": data.get("username"),
                "first_name": data.get("first_name"),
                "vip_until": data.get("vip_until"),
                "boost_until": data.get("boost_until"),
            }
        )
    return result


class LanguageBody(BaseModel):
    language: Literal["fa", "en"]


class ProfileBody(BaseModel):
    nickname: str = Field(min_length=2, max_length=40)
    age: int = Field(ge=18, le=100)
    gender: str = Field(min_length=2, max_length=20)
    looking_for: str = Field(min_length=2, max_length=20)
    city: str = Field(min_length=2, max_length=80)
    goal: str = Field(min_length=2, max_length=120)
    interests: str = Field(min_length=2, max_length=500)
    bio: str = Field(min_length=2, max_length=1000)

    @field_validator("nickname", "city", "goal", "interests", "bio")
    @classmethod
    def clean_text(cls, value: str) -> str:
        value = " ".join(value.strip().split())
        cleaned, _ = strip_disallowed_contact(value)
        cleaned = " ".join(cleaned.replace("[حذف شد]", " ").replace("[REMOVED]", " ").replace("[CONTACT REMOVED]", " ").split())
        if len(cleaned) < 2:
            raise ValueError("پس از حذف لینک، آیدی یا شماره، متن کافی باقی نمانده است.")
        return cleaned

    @field_validator("gender")
    @classmethod
    def valid_gender(cls, value: str) -> str:
        value = value.strip().lower() if value.isascii() else value.strip()
        if value not in ALLOWED_GENDERS:
            raise ValueError("جنسیت معتبر نیست.")
        return value

    @field_validator("looking_for")
    @classmethod
    def valid_looking_for(cls, value: str) -> str:
        value = value.strip().lower() if value.isascii() else value.strip()
        if value not in ALLOWED_LOOKING_FOR:
            raise ValueError("انتخاب جستجو معتبر نیست.")
        return value


class DiscoveryActionBody(BaseModel):
    target_id: str = Field(min_length=4, max_length=32)
    action: Literal["like", "skip", "super_like", "gold_super_like"]
    permanent_skip: bool = False
    # Kept for backward compatibility but intentionally ignored; discovery boosts cannot carry custom text.
    message: str = Field(default="", max_length=0)


class FilterBody(BaseModel):
    gender: str = "default"
    city: str | None = Field(default=None, max_length=80)
    min_age: int | None = Field(default=None, ge=18, le=100)
    max_age: int | None = Field(default=None, ge=18, le=100)
    with_photo: bool = True
    online_only: bool = False


class ReportBody(BaseModel):
    reported_id: str = Field(min_length=4, max_length=32)
    chat_id: int | None = None
    reason: str = Field(min_length=2, max_length=100)
    details: str = Field(default="", max_length=1000)

    @field_validator("details")
    @classmethod
    def sanitize_details(cls, value: str) -> str:
        cleaned, _ = strip_disallowed_contact(value)
        return cleaned.strip()[:1000]


class TicketCreateBody(BaseModel):
    category_id: int
    subject: str = Field(min_length=2, max_length=160)
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("subject", "message")
    @classmethod
    def sanitize_ticket_text(cls, value: str) -> str:
        cleaned, _ = strip_disallowed_contact(value)
        cleaned = " ".join(cleaned.replace("[حذف شد]", " ").replace("[REMOVED]", " ").replace("[CONTACT REMOVED]", " ").split())
        if not cleaned:
            raise ValueError("لینک، آیدی و شماره تماس در تیکت مجاز نیست.")
        return cleaned


class TicketMessageBody(BaseModel):
    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def sanitize_ticket_message(cls, value: str) -> str:
        cleaned, _ = strip_disallowed_contact(value)
        cleaned = cleaned.strip()
        if not cleaned or not _has_meaningful_text_after_redaction(cleaned):
            raise ValueError("لینک، آیدی و شماره تماس در تیکت مجاز نیست.")
        return cleaned


class ChatMessageBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_message_id: str | None = Field(default=None, max_length=80)
    reply_to_id: int | None = Field(default=None, ge=1)


class ChatSettingsBody(BaseModel):
    archived: bool | None = None
    mute_minutes: int | None = Field(default=None, ge=0, le=525600)


class ReactionBody(BaseModel):
    emoji: str | None = Field(default=None, max_length=8)


class ContactRequestBody(BaseModel):
    contact_type: Literal["telegram_id", "phone"]
    contact_value: str = Field(min_length=5, max_length=64)


class ContactResponseBody(BaseModel):
    status: Literal["accepted", "rejected"]


class DeleteAccountBody(BaseModel):
    confirmation: str


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[tuple[int, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, user_id: int, action: str, limit: int, seconds: int) -> bool:
        now = time.monotonic()
        cutoff = now - max(1, seconds)
        key = (int(user_id), str(action))
        with self._lock:
            # Opportunistically prune a bounded sample so inactive user/action
            # keys do not remain forever in a long-running process.
            if len(self._events) > 5000:
                for stale_key in list(self._events.keys())[:512]:
                    stale_events = self._events.get(stale_key)
                    if stale_events is None:
                        continue
                    while stale_events and stale_events[0] < cutoff:
                        stale_events.popleft()
                    if not stale_events:
                        self._events.pop(stale_key, None)
            events = self._events.get(key)
            if events is None:
                events = deque()
                self._events[key] = events
            while events and events[0] < cutoff:
                events.popleft()
            if len(events) >= max(1, limit):
                return False
            events.append(now)
            return True


class RealtimeManager:
    def __init__(self, backend: RealtimeBackend) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()
        self.backend = backend

    async def start(self) -> None:
        await self.backend.start(self._send_local)

    async def stop(self) -> None:
        await self.backend.stop()

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            connections = self._connections[user_id]
            if len(connections) >= 3:
                await websocket.close(code=4429)
                raise RuntimeError("Too many realtime connections")
            connections.add(websocket)
            metrics.set_gauge("websocket_connections", sum(len(items) for items in self._connections.values()))
        await self.backend.touch_presence(user_id)

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(user_id)
            if conns:
                conns.discard(websocket)
                if not conns:
                    self._connections.pop(user_id, None)
            metrics.set_gauge("websocket_connections", sum(len(items) for items in self._connections.values()))

    def is_online(self, user_id: int) -> bool:
        return bool(self._connections.get(user_id))

    async def _send_local(self, user_id: int, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for websocket in list(self._connections.get(user_id, set())):
            try:
                await websocket.send_json(payload)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            await self.disconnect(user_id, websocket)

    async def send_user(self, user_id: int, payload: dict[str, Any]) -> None:
        await self._send_local(user_id, payload)
        await self.backend.publish(user_id, payload)

    async def send_many(self, user_ids: list[int], payload: dict[str, Any]) -> None:
        await asyncio.gather(*(self.send_user(uid, payload) for uid in set(user_ids)), return_exceptions=True)


realtime_backend = RealtimeBackend(settings.redis_url)
realtime = RealtimeManager(realtime_backend)
request_limiter = SlidingWindowLimiter()
_media_cache: OrderedDict[str, tuple[str, bytes, float]] = OrderedDict()
_media_cache_bytes = 0
_media_cache_lock = Lock()
_media_scan_semaphore = asyncio.Semaphore(max(1, settings.media_scan_concurrency))
_media_download_semaphore = asyncio.Semaphore(max(1, settings.media_download_concurrency))


async def _database_maintenance_loop() -> None:
    interval = max(900, int(settings.database_backup_interval_seconds))
    while True:
        await asyncio.sleep(interval)
        try:
            health = await asyncio.to_thread(db.health_report)
            if not health.get("ok"):
                raise RuntimeError(f"Database health check failed before backup: {health}")
            cleanup = await asyncio.to_thread(
                db.cleanup_operational_data,
                log_days=settings.log_retention_days,
                behavior_days=settings.behavior_retention_days,
            )
            logger.info("Operational retention cleanup: %s", cleanup)
            await asyncio.to_thread(db.optimize)
            backup_path = await asyncio.to_thread(db.backup_database, settings.backup_dir, 14)
            verified = await asyncio.to_thread(db.verify_backup, backup_path)
            if not verified.get("ok"):
                raise RuntimeError(f"Backup verification failed: {verified}")
            offsite = await asyncio.to_thread(upload_backup, backup_path, settings)
            metrics.inc("database_backup_success_total")
            logger.info("Database maintenance and verified backup completed: %s offsite=%s", backup_path, offsite)
        except asyncio.CancelledError:
            raise
        except Exception:
            metrics.inc("database_backup_failure_total")
            logger.exception("Database maintenance failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the HTTP service immediately, then initialize heavy subsystems in the background.

    Railway health checks must not wait for Telegram network access, OCR probing,
    full SQLite integrity checks, or startup backups. Those tasks are supervised
    after the ASGI server is listening. Database failures still transition the
    liveness endpoint to HTTP 503 so Railway can restart the service.
    """
    app.state.startup_phase = "starting"
    app.state.startup_error = None
    app.state.core_ready = False
    app.state.database_ready = False
    app.state.ocr_ready = not settings.image_ocr_enabled
    app.state.backup_status = "pending" if settings.database_backup_on_startup else "disabled"
    app.state.telegram_status = "disabled"
    app.state.telegram_error = None
    app.state.telegram_app = None
    app.state.realtime_started = False
    app.state.maintenance_task = None
    app.state.telegram_task = None
    app.state.startup_backup_task = None

    startup_task = asyncio.create_task(_initialize_runtime(app), name="dostino-runtime-init")
    app.state.startup_task = startup_task
    if settings.environment == "test":
        # Deterministic test clients should enter the app only after startup.
        await startup_task
    try:
        # In production, yield immediately so /api/health can answer while
        # database/OCR checks and Telegram startup run in the background.
        yield
    finally:
        tasks = [
            getattr(app.state, "telegram_task", None),
            getattr(app.state, "maintenance_task", None),
            getattr(app.state, "startup_backup_task", None),
            startup_task,
        ]
        for task in tasks:
            if task and not task.done():
                task.cancel()
        for task in tasks:
            if task:
                with suppress(asyncio.CancelledError, Exception):
                    await task
        if getattr(app.state, "realtime_started", False):
            with suppress(Exception):
                await realtime.stop()


async def _initialize_runtime(app: FastAPI) -> None:
    """Initialize database and runtime services without blocking HTTP liveness."""
    try:
        app.state.startup_phase = "database_init"
        await asyncio.to_thread(db.init, settings.admin_ids)
        await asyncio.to_thread(
            db.ensure_admin_panel_settings,
            (
                "stats", "vip", "users", "chats", "profiles", "reports", "required_join",
                "discounts", "crm", "tickets", "broadcast", "payments", "export", "admins",
                "chat_limits", "panels",
            ),
        )

        app.state.startup_phase = "database_check"
        startup_health = await asyncio.to_thread(db.health_report)
        if not startup_health.get("ok"):
            raise RuntimeError(f"Database startup health check failed: {startup_health}")
        app.state.database_ready = True

        if settings.image_ocr_enabled:
            app.state.startup_phase = "ocr_check"
            try:
                ocr_health = await asyncio.to_thread(validate_ocr_runtime, settings.image_ocr_languages)
                app.state.ocr_ready = True
                logger.info("OCR runtime ready: %s", ocr_health)
            except Exception as exc:
                # Image uploads remain fail-closed; the rest of the service can run.
                app.state.ocr_ready = False
                app.state.ocr_error = type(exc).__name__
                logger.exception("OCR runtime validation failed; image uploads will remain blocked")

        app.state.startup_phase = "realtime"
        await realtime.start()
        app.state.realtime_started = True

        # Core API is now safe to serve. Backups and Telegram polling are supervised
        # separately and must never prevent the web service from becoming reachable.
        app.state.core_ready = True
        app.state.startup_phase = "ready"
        app.state.startup_error = None

        app.state.maintenance_task = asyncio.create_task(
            _database_maintenance_loop(), name="dostino-db-maintenance"
        )

        if settings.database_backup_on_startup and settings.environment not in {"test"}:
            app.state.startup_backup_task = asyncio.create_task(
                _create_startup_backup(app), name="dostino-startup-backup"
            )

        skip_bot = os.getenv("MINIAPP_SKIP_BOT_START", "false").lower() in {"1", "true", "yes", "on"}
        if skip_bot:
            app.state.telegram_status = "skipped"
        else:
            app.state.telegram_status = "starting"
            app.state.telegram_task = asyncio.create_task(
                _telegram_supervisor(app), name="dostino-telegram-supervisor"
            )
        logger.info("Dostino Mini App API runtime initialized")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        app.state.core_ready = False
        app.state.database_ready = False
        app.state.startup_phase = "failed"
        app.state.startup_error = type(exc).__name__
        logger.exception("Dostino runtime initialization failed")


async def _create_startup_backup(app: FastAPI) -> None:
    try:
        app.state.backup_status = "running"
        startup_backup = await asyncio.to_thread(db.backup_database, settings.backup_dir, 14)
        backup_health = await asyncio.to_thread(db.verify_backup, startup_backup)
        if not backup_health.get("ok"):
            raise RuntimeError(f"Startup backup verification failed: {backup_health}")
        app.state.backup_status = "ready"
        logger.info("Verified startup database backup: %s", startup_backup)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # A backup failure is operationally important but should not take the
        # HTTP service offline. It is exposed in readiness/metrics and retried
        # by the periodic maintenance loop.
        app.state.backup_status = "failed"
        app.state.backup_error = type(exc).__name__
        metrics.inc("database_backup_failure_total")
        logger.exception("Startup database backup failed")


async def _stop_telegram_runtime(telegram_app: Any, automation_task: asyncio.Task | None) -> None:
    if automation_task:
        automation_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await automation_task
    if telegram_app is None:
        return
    updater = getattr(telegram_app, "updater", None)
    if updater:
        with suppress(Exception):
            await updater.stop()
    with suppress(Exception):
        await telegram_app.stop()
    with suppress(Exception):
        await telegram_app.shutdown()


async def _telegram_supervisor(app: FastAPI) -> None:
    """Run Telegram polling with retries, without blocking Railway health checks."""
    retry_delay = 3
    while True:
        telegram_app = None
        automation_task: asyncio.Task | None = None
        cancelled = False
        try:
            app.state.telegram_status = "starting"
            app.state.telegram_error = None
            telegram_app = build_app()
            await telegram_app.initialize()
            await telegram_app.start()
            if telegram_app.updater:
                await telegram_app.updater.start_polling(
                    allowed_updates=Update.ALL_TYPES,
                    drop_pending_updates=False,
                )
            app.state.telegram_app = telegram_app
            app.state.telegram_status = "running"
            automation_task = asyncio.create_task(
                run_daily_automations(telegram_app), name="dostino-daily-automations"
            )
            retry_delay = 3
            logger.info("Dostino Telegram polling started")

            # start_polling() launches its own task. Supervise it so a network
            # failure or rolling-deploy conflict is retried automatically.
            while True:
                await asyncio.sleep(5)
                updater = getattr(telegram_app, "updater", None)
                if updater is not None and not updater.running:
                    raise RuntimeError("Telegram updater stopped unexpectedly")
        except asyncio.CancelledError:
            cancelled = True
        except Exception as exc:
            app.state.telegram_status = "retrying"
            app.state.telegram_error = type(exc).__name__
            metrics.inc("telegram_polling_restart_total")
            logger.exception("Telegram polling failed; retrying in %s seconds", retry_delay)
        finally:
            app.state.telegram_app = None
            await _stop_telegram_runtime(telegram_app, automation_task)
        if cancelled:
            raise asyncio.CancelledError
        await asyncio.sleep(retry_delay)
        retry_delay = min(60, retry_delay * 2)


app = FastAPI(title="Dostino Mini App", version="3.5.5", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    request_id = new_request_id(request.headers.get("X-Request-ID"))
    started = time.monotonic()
    request.state.request_id = request_id
    path = request.url.path
    startup_exempt = path in {"/api/health", "/api/ready"}
    try:
        if path.startswith("/api/") and not startup_exempt and not getattr(request.app.state, "core_ready", False):
            response = JSONResponse(
                status_code=503,
                content={
                    "detail": "سرویس در حال راه‌اندازی است؛ چند لحظه دیگر دوباره تلاش کن.",
                    "code": "service_starting",
                    "phase": getattr(request.app.state, "startup_phase", "starting"),
                },
            )
        else:
            response = await call_next(request)
    except Exception as exc:
        structured(logger, logging.ERROR, "http_unhandled_exception", request_id=request_id, path=request.url.path, method=request.method, exception_type=type(exc).__name__)
        raise
    response.headers.setdefault("X-Request-ID", request_id)
    duration_ms = round((time.monotonic()-started)*1000, 2)
    metrics.inc("http_requests_total")
    metrics.inc(f"http_status_{response.status_code}")
    metrics.observe_ms("http_request_duration", duration_ms)
    structured(logger, logging.INFO, "http_request", request_id=request_id, path=request.url.path, method=request.method, status=response.status_code, duration_ms=duration_ms)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), payment=(), usb=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' https://telegram.org; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "media-src 'self' blob:; connect-src 'self' https: wss:; "
        "frame-ancestors https://web.telegram.org https://*.telegram.org",
    )
    if request.url.path.startswith("/api/") and not request.url.path.startswith(("/api/profile-photo/", "/api/profile-intro/", "/api/chat-media/")):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.headers.get("x-forwarded-proto", "").lower() == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.exception_handler(HTTPException)
async def localized_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
    language = requested_language(request.headers)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": translate_detail(exc.detail, language)},
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def localized_validation_exception(request: Request, exc: RequestValidationError) -> JSONResponse:
    language = requested_language(request.headers)
    errors = []
    for item in exc.errors():
        message = str(item.get("msg") or "Invalid input")
        if language == "fa":
            if message == "Field required": message = "تکمیل این فیلد الزامی است."
            elif "at least" in message: message = "مقدار واردشده کوتاه‌تر از حد مجاز است."
            elif "at most" in message: message = "مقدار واردشده طولانی‌تر از حد مجاز است."
            elif "valid integer" in message: message = "عدد واردشده معتبر نیست."
        errors.append({**item, "msg": message})
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(sqlite3.OperationalError)
async def database_busy_exception(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    logger.exception("SQLite operational failure")
    language = requested_language(request.headers)
    detail = translate_detail("عملیات دیتابیس موقتاً شلوغ است؛ دوباره تلاش کن.", language)
    return JSONResponse(status_code=503, content={"detail": detail})


def _extract_init_data(
    authorization: str | None,
    x_telegram_init_data: str | None,
) -> str:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() in {"tma", "telegram"} and value:
            return value.strip()
    return (x_telegram_init_data or "").strip()


def _session_secret() -> str:
    return settings.session_secret or f"{settings.bot_token}|{os.getenv('DOSTINO_PUBLIC_ID_SECRET','dostino')}"


async def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    x_telegram_init_data: str | None = Header(default=None),
    x_dev_user_id: str | None = Header(default=None),
    x_dostino_session: str | None = Header(default=None),
) -> TelegramMiniAppUser:
    if settings.miniapp_dev_mode:
        raw_dev_id = x_dev_user_id or (str(settings.miniapp_dev_user_id) if settings.miniapp_dev_user_id else "")
        if raw_dev_id:
            try:
                dev_id = int(raw_dev_id)
            except ValueError as exc:
                raise HTTPException(401, "Dev user id is invalid") from exc
            user = TelegramMiniAppUser(id=dev_id, first_name="Dev User", username=f"dev_{dev_id}")
        else:
            raise HTTPException(401, "MINIAPP_DEV_MODE is enabled but no dev user is configured")
    else:
        request.state.auth_via_init_data = False
        if x_dostino_session:
            try:
                user = validate_session_token(
                    x_dostino_session,
                    secret=_session_secret(),
                    user_agent=request.headers.get("user-agent"),
                )
            except SessionAuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
        else:
            init_data = _extract_init_data(authorization, x_telegram_init_data)
            try:
                user = validate_telegram_init_data(
                    init_data,
                    settings.bot_token,
                    max_age_seconds=settings.miniapp_auth_max_age,
                )
            except MiniAppAuthError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
            if not db.consume_init_exchange(
                init_data_hash(init_data),
                user.id,
                user_agent_hash(request.headers.get("user-agent")),
                settings.miniapp_init_exchange_limit,
            ):
                raise HTTPException(status_code=401, detail="Telegram authorization was already exchanged or used by another device.")
            request.state.auth_via_init_data = True

    db.upsert_user(user.id, user.username, user.first_name)
    db.refresh_temp_bans(user.id)
    row = db.get_user(user.id)
    restore_request = request.url.path == "/api/account/restore"
    if row and row["deleted_at"] and not restore_request:
        raise HTTPException(status_code=410, detail="این حساب در صف حذف قرار دارد.")
    if row and row["is_banned"] and not (restore_request and row["deleted_at"]):
        raise HTTPException(status_code=403, detail="حساب شما مسدود شده است.")
    request.state.telegram_user = user
    return user


def _require_admin(user_id: int, permission: str) -> None:
    """Authorize an owner or a persisted admin with the requested permission."""
    uid = int(user_id)
    if uid in settings.admin_ids:
        return
    if not db.is_admin(uid) or not db.has_admin_permission(uid, str(permission)):
        raise HTTPException(403, "دسترسی مدیریتی لازم را نداری.")


async def current_admin(
    user: TelegramMiniAppUser = Depends(current_user),
) -> TelegramMiniAppUser:
    _require_admin(user.id, "chats")
    return user


def _telegram_app(request: Request):
    telegram_app = getattr(request.app.state, "telegram_app", None)
    if not telegram_app:
        raise HTTPException(503, "Telegram bot service is not available")
    return telegram_app


async def _verify_required_channels(request: Request, user_id: int) -> list[dict[str, Any]]:
    channels = db.get_required_channels(active_only=True)
    if not channels:
        return []
    telegram_app = getattr(request.app.state, "telegram_app", None)
    if not telegram_app:
        return [dict(ch) for ch in channels]
    missing: list[dict[str, Any]] = []
    for channel in channels:
        try:
            member = await telegram_app.bot.get_chat_member(channel["chat_ref"], user_id)
            if member.status in {"member", "administrator", "creator"}:
                db.mark_required_channel_join(int(channel["id"]), user_id)
            else:
                missing.append(dict(channel))
        except Exception:
            missing.append(dict(channel))
    return missing


def _pending_photo_request(user_id: int) -> dict[str, Any] | None:
    with db.tx() as con:
        row = con.execute(
            "SELECT * FROM profile_photo_requests WHERE user_id=? AND status='pending' ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return _row(row)


def _onboarding_stage(user: Any, profile: Any, pending_photo: dict[str, Any] | None, missing_channels: list[dict[str, Any]]) -> str:
    if missing_channels:
        return "required_join"
    if not bool(user["language_selected"]):
        return "language"
    if not user["rules_accepted_at"] or user["rules_version"] != RULES_VERSION:
        return "rules"
    if not profile or any(not profile[field] for field in PROFILE_REQUIRED_FIELDS):
        return "profile"
    if not profile["photo_file_id"] and not pending_photo:
        return "photo"
    if profile["status"] == "rejected":
        return "rejected"
    if profile["status"] == "disabled":
        return "disabled"
    if profile["status"] != "approved":
        return "pending"
    return "ready"


async def base_access_user(
    request: Request,
    user: TelegramMiniAppUser = Depends(current_user),
) -> TelegramMiniAppUser:
    """Enforce required membership, language selection, and accepted rules on API access."""
    missing = await _verify_required_channels(request, user.id)
    if missing:
        raise HTTPException(403, "عضویت در کانال‌های الزامی هنوز تأیید نشده است.")
    row = db.get_user(user.id)
    if not row or not bool(row["language_selected"]):
        raise HTTPException(428, "ابتدا زبان را انتخاب کن.")
    if not row["rules_accepted_at"] or row["rules_version"] != RULES_VERSION:
        raise HTTPException(428, "ابتدا قوانین را بپذیر.")
    return user


async def ready_access_user(
    request: Request,
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> TelegramMiniAppUser:
    profile = db.get_profile(user.id)
    if not profile or profile["status"] != "approved" or not profile["photo_file_id"]:
        raise HTTPException(409, "برای استفاده از این بخش ابتدا پروفایل را تکمیل و تأیید کن.")
    return user


def _unread_total(user_id: int) -> int:
    return sum(int(row["unread_count"] or 0) for row in db.get_user_chats(user_id, active_only=True))


def _incoming_like_count(user_id: int) -> int:
    return db.count_incoming_likes(user_id)


def _user_receipts(user_id: int, limit: int = 20, before_id: int | None = None) -> list[dict[str, Any]]:
    limit = max(1, min(100, int(limit)))
    cursor = "AND pr.id<?" if before_id is not None else ""
    params: tuple[Any, ...] = (user_id, int(before_id), limit) if before_id is not None else (user_id, limit)
    with db.tx() as con:
        rows = con.execute(
            f"""
            SELECT pr.*, vp.title AS plan_title, vp.product_type
            FROM payment_receipts pr
            LEFT JOIN vip_plans vp ON vp.id=pr.plan_id
            WHERE pr.user_id=? {cursor} ORDER BY pr.id DESC LIMIT ?
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def _chat_payload(row: Any, language: str = "fa") -> dict[str, Any]:
    data = dict(row)
    peer_id = int(data["peer_id"])
    peer_public_id = db.public_id_for_user(peer_id)
    last_message = data.get("last_text") or ""
    if data.get("last_message_type") == "photo":
        last_message = "📷 Photo" if language == "en" else "📷 تصویر"
    return {
        "id": int(data["id"]),
        "peer_id": peer_public_id,
        "peer_nickname": data.get("peer_nickname") or ("Dostino user" if language == "en" else "کاربر دوستینو"),
        "peer_photo_url": f"/api/profile-photo/{peer_public_id}",
        "last_message": last_message,
        "last_message_at": data.get("last_message_at"),
        "unread_count": int(data.get("unread_count") or 0),
        "online": realtime.is_online(peer_id) or _recently_active(data.get("peer_last_active")),
        "status": data.get("status"),
        "archived": bool(data.get("archived")),
        "muted_until": data.get("muted_until"),
    }


def _message_payload(row: Any, *, viewer_id: int, peer_read_id: int = 0) -> dict[str, Any]:
    data = dict(row)
    message_id = int(data["id"])
    return {
        "id": message_id,
        "chat_id": int(data["chat_id"]),
        "sender_id": db.public_id_for_user(int(data["sender_id"])),
        "sender_name": data.get("sender_name") or "Dostino user",
        "mine": int(data["sender_id"]) == viewer_id,
        "type": data.get("message_type") or "text",
        "text": data.get("text") or "",
        "blocked_contact": bool(data.get("blocked_contact")),
        "created_at": data.get("created_at"),
        "seen": int(data["sender_id"]) == viewer_id and message_id <= peer_read_id,
        "media_url": f"/api/chat-media/{message_id}" if data.get("file_id") else None,
        "reply_to_id": int(data["original_message_id"]) if data.get("original_message_id") else None,
        "reply": ({
            "id": int(data["original_message_id"]),
            "sender_name": data.get("original_sender_name") or "Dostino user",
            "type": data.get("original_message_type") or "text",
            "text": data.get("original_text") or ("[PHOTO]" if data.get("original_message_type") == "photo" else ""),
        } if data.get("original_message_id") else None),
        "reactions": data.get("reactions") or [],
    }


def _ensure_profile_ready(user_id: int) -> Any:
    profile = db.get_profile(user_id)
    if not profile or profile["status"] != "approved" or not profile["photo_file_id"]:
        raise HTTPException(409, "پروفایل باید کامل، دارای عکس و تأییدشده باشد.")
    return profile


def _ensure_chat_member(chat_id: int, user_id: int) -> tuple[Any, int]:
    chat = db.get_chat(chat_id)
    peer_id = db.get_peer_id(chat_id, user_id)
    if not chat or not peer_id:
        raise HTTPException(404, "چت پیدا نشد یا فعال نیست.")
    return chat, int(peer_id)


async def _store_image_in_telegram(request: Request, data: bytes, filename: str, caption: str) -> str:
    telegram_app = _telegram_app(request)
    storage_targets = list(settings.admin_ids) or [request.state.telegram_user.id]
    last_error: Exception | None = None
    for chat_id in storage_targets:
        try:
            message = await telegram_app.bot.send_photo(
                chat_id=chat_id,
                photo=InputFile(data, filename=filename),
                caption=caption[:900],
            )
            file_id = message.photo[-1].file_id
            with suppress(Exception):
                await telegram_app.bot.delete_message(chat_id=chat_id, message_id=message.message_id)
            return file_id
        except Exception as exc:
            last_error = exc
    logger.error("Could not store image in Telegram: %s", last_error)
    raise HTTPException(503, "آپلود عکس در تلگرام ممکن نشد. تنظیمات ربات و ادمین را بررسی کن.")


def _looks_like_supported_image(data: bytes) -> bool:
    return bool(
        data.startswith(b"\xff\xd8\xff")
        or data.startswith(b"\x89PNG\r\n\x1a\n")
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    )


def _looks_like_intro_media(data: bytes, intro_type: str) -> bool:
    if intro_type == "video":
        return bool(
            (len(data) >= 12 and data[4:8] == b"ftyp")
            or data.startswith(b"\x1aE\xdf\xa3")  # WebM/Matroska
        )
    return bool(
        data.startswith(b"ID3")
        or (len(data) >= 2 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)
        or data.startswith(b"OggS")
        or (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE")
        or (len(data) >= 12 and data[4:8] == b"ftyp")  # M4A/AAC container
    )


async def _read_image(upload: UploadFile) -> bytes:
    if not upload.content_type or not upload.content_type.startswith("image/"):
        raise HTTPException(400, "فقط فایل تصویری مجاز است.")
    data = await upload.read(MAX_IMAGE_BYTES + 1)
    if not data:
        raise HTTPException(400, "فایل تصویر خالی است.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "حجم تصویر باید کمتر از ۸ مگابایت باشد.")
    if not _looks_like_supported_image(data):
        raise HTTPException(400, "فرمت واقعی تصویر معتبر نیست؛ JPG، PNG یا WebP بفرست.")
    return data


def _has_meaningful_text_after_redaction(value: str) -> bool:
    cleaned = str(value or "")
    for marker in ("[REMOVED]", "[CONTACT REMOVED]", "[حذف شد]", "[اطلاعات تماس]"):
        cleaned = cleaned.replace(marker, " ")
    return bool(" ".join(cleaned.split()).strip())


async def _read_safe_user_image(upload: UploadFile) -> ImageScanResult:
    raw = await _read_image(upload)
    try:
        async with _media_scan_semaphore:
            return await asyncio.to_thread(
                scan_and_sanitize_image,
                raw,
                max_pixels=settings.image_max_pixels,
                max_dimension=settings.image_max_dimension,
                ocr_enabled=settings.image_ocr_enabled,
                fail_closed=settings.image_scan_fail_closed,
                ocr_languages=settings.image_ocr_languages,
            )
    except MediaSafetyError as exc:
        reason = str(exc)
        if reason in {"qr_code_detected", "telegram_link", "external_link", "email", "phone", "telegram_handle", "social_handle", "contact_phrase", "obfuscated_protocol", "obfuscated_telegram_link", "obfuscated_email", "obfuscated_domain", "embedded_contact_payload"}:
            raise HTTPException(400, "ارسال تصویر دارای QR، لینک، شماره، ایمیل یا آیدی مجاز نیست.") from exc
        if reason == "image_too_large":
            raise HTTPException(413, "تصویر بیش از حد بزرگ است.") from exc
        if reason == "image_too_small":
            raise HTTPException(400, "تصویر بیش از حد کوچک است.") from exc
        raise HTTPException(400, "این تصویر قابل بررسی ایمن نیست؛ تصویر دیگری بفرست.") from exc


async def _download_telegram_file(request: Request, file_id: str) -> tuple[str, bytes]:
    global _media_cache_bytes
    now = time.time()
    with _media_cache_lock:
        cached = _media_cache.get(file_id)
        if cached and now - cached[2] <= MEDIA_CACHE_TTL_SECONDS:
            _media_cache.move_to_end(file_id)
            return cached[0], cached[1]
        if cached:
            _media_cache_bytes -= len(cached[1])
            _media_cache.pop(file_id, None)

    telegram_app = _telegram_app(request)
    async with _media_download_semaphore:
        tg_file = await telegram_app.bot.get_file(file_id)
        content = bytes(await tg_file.download_as_bytearray())
    if len(content) > MAX_INTRO_BYTES + 1024 * 1024:
        raise HTTPException(413, "فایل بیش از حد بزرگ است.")
    path = (tg_file.file_path or "").lower()
    content_type = "application/octet-stream"
    if path.endswith((".jpg", ".jpeg")): content_type = "image/jpeg"
    elif path.endswith(".png"): content_type = "image/png"
    elif path.endswith(".webp"): content_type = "image/webp"
    elif path.endswith(".mp4"): content_type = "video/mp4"
    elif path.endswith((".mp3", ".mpeg")): content_type = "audio/mpeg"
    elif path.endswith(".ogg"): content_type = "audio/ogg"
    elif path.endswith(".m4a"): content_type = "audio/mp4"

    if len(content) <= MEDIA_CACHE_MAX_BYTES // 2:
        with _media_cache_lock:
            previous = _media_cache.pop(file_id, None)
            if previous:
                _media_cache_bytes -= len(previous[1])
            while _media_cache and _media_cache_bytes + len(content) > MEDIA_CACHE_MAX_BYTES:
                _, (_, old_content, _) = _media_cache.popitem(last=False)
                _media_cache_bytes -= len(old_content)
            _media_cache[file_id] = (content_type, content, now)
            _media_cache_bytes += len(content)
    return content_type, content


async def _read_intro_media(upload: UploadFile) -> tuple[str, bytes]:
    content_type = (upload.content_type or "").lower()
    if content_type.startswith("video/"):
        intro_type = "video"
    elif content_type.startswith("audio/"):
        intro_type = "audio"
    else:
        raise HTTPException(400, "فقط فایل صوتی یا ویدیویی برای معرفی مجاز است.")
    data = await upload.read(MAX_INTRO_BYTES + 1)
    if not data:
        raise HTTPException(400, "فایل معرفی خالی است.")
    if len(data) > MAX_INTRO_BYTES:
        raise HTTPException(413, "حجم معرفی باید کمتر از ۲۰ مگابایت باشد.")
    if not _looks_like_intro_media(data, intro_type):
        raise HTTPException(400, "محتوای واقعی فایل با فرمت صوتی/ویدیویی مجاز هماهنگ نیست.")
    if intro_type == "video":
        try:
            async with _media_scan_semaphore:
                await asyncio.to_thread(
                    scan_video_frames_for_contact,
                    data,
                    ocr_enabled=settings.image_ocr_enabled,
                    fail_closed=settings.image_scan_fail_closed,
                    ocr_languages=settings.image_ocr_languages,
                )
        except MediaSafetyError as exc:
            raise HTTPException(400, "ویدیوی معرفی دارای QR، لینک، شماره، ایمیل یا آیدی است یا قابل بررسی ایمن نیست.") from exc
    return intro_type, data


async def _store_intro_in_telegram(request: Request, data: bytes, filename: str, intro_type: str) -> str:
    telegram_app = _telegram_app(request)
    storage_targets = list(settings.admin_ids) or [request.state.telegram_user.id]
    last_error: Exception | None = None
    for chat_id in storage_targets:
        try:
            if intro_type == "video":
                message = await telegram_app.bot.send_video(chat_id=chat_id, video=InputFile(data, filename=filename), supports_streaming=True)
                media = message.video
            else:
                message = await telegram_app.bot.send_audio(chat_id=chat_id, audio=InputFile(data, filename=filename))
                media = message.audio
            duration = int(getattr(media, "duration", 0) or 0)
            if duration > MAX_INTRO_SECONDS:
                with suppress(Exception):
                    await telegram_app.bot.delete_message(chat_id=chat_id, message_id=message.message_id)
                raise HTTPException(400, f"مدت معرفی باید حداکثر {MAX_INTRO_SECONDS} ثانیه باشد.")
            file_id = media.file_id
            with suppress(Exception):
                await telegram_app.bot.delete_message(chat_id=chat_id, message_id=message.message_id)
            return file_id
        except HTTPException:
            raise
        except Exception as exc:
            last_error = exc
    logger.error("Could not store profile intro in Telegram: %s", last_error)
    raise HTTPException(503, "آپلود معرفی در تلگرام ممکن نشد.")


async def _notify_profile_review(request: Request, request_id: int) -> None:
    telegram_app = _telegram_app(request)
    req = db.get_profile_photo_request(request_id)
    if not req:
        return
    caption = (
        f"📸 عکس پروفایل از مینی‌اپ\n\n"
        f"درخواست: #{request_id}\nکاربر: <code>{req['user_id']}</code>\n"
        f"نام: {html.escape(str(req['nickname'] or '-'))}\nشهر: {html.escape(str(req['city'] or '-'))}\n"
        f"وضعیت پروفایل: {html.escape(str(req['profile_status'] or 'draft'))}"
    )
    for admin_id in admin_ids_for("profiles"):
        try:
            await telegram_app.bot.send_photo(
                admin_id,
                req["file_id"],
                caption=caption,
                parse_mode=ParseMode.HTML,
                reply_markup=admin_photo_review(request_id),
            )
        except Exception as exc:
            logger.warning("Could not notify profile admin %s: %s", admin_id, exc)


async def _notify_profile_data_review(request: Request, user_id: int) -> None:
    telegram_app = _telegram_app(request)
    profile = db.get_profile(user_id)
    if not profile:
        return
    caption = (
        "🖼 پروفایل ساخته/ویرایش‌شده در مینی‌اپ\n\n"
        f"کاربر: <code>{user_id}</code>\n"
        f"نام: {html.escape(str(profile['nickname'] or '-'))} | سن: {html.escape(str(profile['age'] or '-'))}\n"
        f"شهر: {html.escape(str(profile['city'] or '-'))}\nهدف: {html.escape(str(profile['goal'] or '-'))}\n"
        f"علایق: {html.escape(str(profile['interests'] or '-'))}\nبیو: {html.escape(str(profile['bio'] or '-'))}"
    )
    for admin_id in admin_ids_for("profiles"):
        try:
            if profile["photo_file_id"]:
                await telegram_app.bot.send_photo(
                    admin_id,
                    profile["photo_file_id"],
                    caption=caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=admin_profile_review(user_id),
                )
            else:
                await telegram_app.bot.send_message(
                    admin_id,
                    caption,
                    parse_mode=ParseMode.HTML,
                    reply_markup=admin_profile_review(user_id),
                )
        except Exception as exc:
            logger.warning("Could not notify profile admin %s: %s", admin_id, exc)


async def _notify_offline_chat(request: Request, peer_id: int, sender_id: int, text: str) -> None:
    if realtime.is_online(peer_id):
        return
    telegram_app = getattr(request.app.state, "telegram_app", None)
    if not telegram_app or not settings.miniapp_url:
        return
    profile = db.get_profile(sender_id)
    language = db.get_user_language(peer_id)
    fallback_name = "یک نفر" if language == "fa" else "Someone"
    sender_name = html.escape(str(profile["nickname"] if profile and profile["nickname"] else fallback_name))
    safe_text = html.escape(str(text[:350]))
    message = (
        f"💬 پیام جدید از {sender_name}\n\n{safe_text}"
        if language == "fa"
        else f"💬 New message from {sender_name}\n\n{safe_text}"
    )
    try:
        await telegram_app.bot.send_message(
            peer_id,
            message,
            parse_mode=ParseMode.HTML,
            reply_markup=miniapp_button(settings.miniapp_url, language),
        )
    except Exception:
        logger.warning("Could not send Telegram chat notification to user %s", peer_id, exc_info=True)


@app.post("/api/realtime/token")
async def realtime_token(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    if not request_limiter.allow(user.id, "ws_ticket", settings.ws_ticket_limit_per_minute, 60):
        raise HTTPException(429, "درخواست اتصال زنده بیش از حد است.")
    ticket = await realtime_backend.create_ticket(user, ttl=45)
    return {"ok": True, "ticket": ticket, "expires_in": 45}


@app.get("/api/health")
@app.get("/api/healthz")
@app.get("/health")
@app.get("/healthz")
async def health(request: Request) -> dict[str, Any]:
    """Fast process liveness probe used by Railway.

    Liveness must remain HTTP 200 as long as the ASGI process is accepting
    traffic. Database/OCR/Telegram readiness is reported in the payload and by
    ``/api/ready``. This prevents Railway from repeatedly killing a reachable
    service before its logs and diagnostics can be inspected.
    """
    phase = str(getattr(request.app.state, "startup_phase", "starting"))
    core_ready = bool(getattr(request.app.state, "core_ready", False))
    db_parent = Path(settings.db_path).expanduser().parent
    storage_writable = db_parent.exists() and os.access(db_parent, os.W_OK)
    return {
        "ok": True,
        "status": "degraded" if phase == "failed" else ("ready" if core_ready else "starting"),
        "app": "Dostino Mini App",
        "version": "3.5.5",
        "phase": phase,
        "core_ready": core_ready,
        "database_ready": bool(getattr(request.app.state, "database_ready", False)),
        "storage_writable": bool(storage_writable),
        "telegram": str(getattr(request.app.state, "telegram_status", "disabled")),
        "startup_error": str(getattr(request.app.state, "startup_error", "") or "")[:120],
    }


@app.get("/api/ready")
async def ready(request: Request) -> dict[str, Any]:
    if not getattr(request.app.state, "core_ready", False):
        raise HTTPException(503, "Service is still starting")
    try:
        database_health = await asyncio.to_thread(db.readiness_report)
        if not database_health["ok"]:
            raise RuntimeError(f"Database readiness failed: {database_health}")
        return {
            "ok": True,
            "database": database_health,
            "version": "3.5.5",
            "ocr_ready": bool(getattr(request.app.state, "ocr_ready", False)),
            "backup": str(getattr(request.app.state, "backup_status", "unknown")),
            "telegram": str(getattr(request.app.state, "telegram_status", "disabled")),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Readiness check failed")
        raise HTTPException(503, "Service is not ready") from exc


@app.get("/api/admin/metrics")
async def admin_metrics(user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    _require_admin(user.id, "stats")
    metrics.set_gauge("media_cache_bytes", _media_cache_bytes)
    metrics.set_gauge("media_cache_items", len(_media_cache))
    return {"ok": True, "stats": db.stats(), "database": db.readiness_report(), "runtime": metrics.snapshot(), "version": "3.5.5"}


@app.get("/api/bootstrap")
async def bootstrap(request: Request, user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    db.ensure_profile(user.id)
    db_user = db.get_user(user.id)
    profile = db.get_profile(user.id)
    pending_photo = _pending_photo_request(user.id)
    missing_channels = await _verify_required_channels(request, user.id)
    stage = _onboarding_stage(db_user, profile, pending_photo, missing_channels)
    balances = db.super_like_balance(user.id)
    return {
        "ok": True,
        "session_token": create_session_token(user, secret=_session_secret(), user_agent=request.headers.get("user-agent"), ttl_seconds=settings.miniapp_session_ttl),
        "telegram_user": {
            "id": db.public_id_for_user(user.id),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "language_code": user.language_code,
            "is_premium": user.is_premium,
        },
        "user": {
            "id": db.public_id_for_user(user.id),
            "language": db.get_user_language(user.id),
            "language_selected": bool(db_user["language_selected"]),
            "is_vip": db.is_vip(user.id),
            "vip_until": db_user["vip_until"],
            "trust_score": int(db_user["trust_score"] or 50),
            "is_admin": bool(db_user["is_admin"]) or user.id in settings.admin_ids,
            "can_monitor_chats": user.id in settings.admin_ids or (db.is_admin(user.id) and db.has_admin_permission(user.id, "chats")),
            "super_like_credits": balances["normal"],
            "gold_super_like_credits": balances["gold"],
        },
        "profile": _safe_profile(profile, include_private=True),
        "pending_photo": ({"id": int(pending_photo["id"]), "status": pending_photo["status"], "created_at": pending_photo["created_at"]} if pending_photo else None),
        "onboarding_stage": stage,
        "required_channels": [
            {"id": int(ch["id"]), "title": ch["title"], "invite_link": ch["invite_link"]}
            for ch in missing_channels
        ],
        "badges": {
            "likes": _incoming_like_count(user.id),
            "unread_messages": _unread_total(user.id),
        },
        "latest_receipts": _user_receipts(user.id, 5),
        "rules": {
            "version": RULES_VERSION,
            "fa": RULES_TEXT.strip(),
            "en": RULES_TEXT_EN.strip(),
            "privacy_fa": PRIVACY_TEXT.strip(),
            "privacy_en": PRIVACY_TEXT_EN.strip(),
            "photo_policy_fa": PROFILE_PHOTO_POLICY_TEXT.strip(),
            "photo_policy_en": PROFILE_PHOTO_POLICY_TEXT_EN.strip(),
        },
    }


@app.post("/api/join/verify")
async def verify_join(request: Request, user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    missing = await _verify_required_channels(request, user.id)
    return {
        "ok": not missing,
        "required_channels": [
            {"id": int(ch["id"]), "title": ch["title"], "invite_link": ch["invite_link"]}
            for ch in missing
        ],
    }


@app.post("/api/language")
async def set_language(body: LanguageBody, user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    db.set_user_language(user.id, body.language)
    return {"ok": True, "language": body.language}


@app.post("/api/rules/accept")
async def accept_rules(user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    db.accept_rules(user.id, RULES_VERSION)
    db.record_crm_event(user.id, "rules_accepted_miniapp", RULES_VERSION)
    return {"ok": True, "rules_version": RULES_VERSION}


@app.get("/api/profile")
async def get_profile(user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    return {"ok": True, "profile": _safe_profile(db.get_profile(user.id), include_private=True)}


@app.put("/api/profile")
async def update_profile(request: Request, body: ProfileBody, user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    db.ensure_profile(user.id)
    db.update_profile(user.id, body.model_dump())
    current = db.get_profile(user.id)
    if current and current["photo_file_id"]:
        status = db.complete_profile(user.id, settings.profile_approval_required)
        if settings.miniapp_dev_mode and settings.miniapp_dev_auto_approve:
            db.approve_profile(user.id, user.id, True)
            status = "approved"
        elif status == "pending":
            await _notify_profile_data_review(request, user.id)
    else:
        db.update_profile_field(user.id, "status", "draft")
        status = "draft"
    db.record_behavior(user.id, "profile_saved_miniapp", None, f"status={status}")
    return {"ok": True, "status": status, "profile": _safe_profile(db.get_profile(user.id), include_private=True)}


@app.post("/api/profile/photo")
async def upload_profile_photo(
    request: Request,
    photo: UploadFile = File(...),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    if not db.check_rate_limit(user.id, "profile_photo_miniapp", 4, 24 * 60 * 60):
        raise HTTPException(429, "امروز بیش از حد عکس پروفایل فرستادی.")
    scan = await _read_safe_user_image(photo)
    file_id = await _store_image_in_telegram(
        request,
        scan.clean_bytes,
        "profile-sanitized.jpg",
        f"Dostino profile upload | user {user.id} | scan=clean | sha256={scan.sha256[:16]}",
    )
    db.record_behavior(user.id, "profile_image_scan_clean", None, f"sha256={scan.sha256};bytes={len(scan.clean_bytes)}")
    db.ensure_profile(user.id)
    request_id = db.create_profile_photo_request(user.id, file_id, "profile")
    profile = db.get_profile(user.id)
    if profile and all(profile[field] for field in PROFILE_REQUIRED_FIELDS):
        db.complete_profile(user.id, settings.profile_approval_required)
    if settings.miniapp_dev_mode and settings.miniapp_dev_auto_approve:
        db.review_profile_photo_request(user.id, request_id, True, "dev-auto-approve")
        db.approve_profile(user.id, user.id, True)
        status = "approved"
    else:
        await _notify_profile_review(request, request_id)
        status = "pending"
    return {"ok": True, "request_id": request_id, "status": status}


@app.get("/api/profile-photo/{profile_ref}")
async def profile_photo(
    request: Request,
    profile_ref: str,
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> Response:
    profile_user_id = _resolve_user_ref(profile_ref)
    if not request_limiter.allow(user.id, "profile_media", 120, 60):
        raise HTTPException(429, "درخواست فایل بیش از حد است.")
    profile = db.get_profile(profile_user_id)
    if profile_user_id != user.id and not db.can_view_profile_media(user.id, profile_user_id):
        raise HTTPException(404, "عکس پیدا نشد.")
    file_id: str | None = None
    if profile and profile["photo_file_id"] and (profile_user_id == user.id or profile["status"] == "approved"):
        file_id = str(profile["photo_file_id"])
    elif profile_user_id == user.id:
        pending = _pending_photo_request(user.id)
        if pending:
            file_id = str(pending["file_id"])
    if not file_id:
        raise HTTPException(404, "عکس پیدا نشد.")
    content_type, content = await _download_telegram_file(request, file_id)
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, max-age=300"})


@app.post("/api/profile/intro")
async def upload_profile_intro(
    request: Request,
    media: UploadFile = File(...),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    if not db.check_rate_limit(user.id, "profile_intro_upload", 3, 24 * 60 * 60):
        raise HTTPException(429, "امروز بیش از حد فایل معرفی فرستادی.")
    intro_type, data = await _read_intro_media(media)
    file_id = await _store_intro_in_telegram(request, data, media.filename or f"intro.{ 'mp4' if intro_type == 'video' else 'mp3'}", intro_type)
    db.ensure_profile(user.id)
    db.set_profile_intro(user.id, intro_type, file_id)
    profile = db.get_profile(user.id)
    status = str(profile["status"] or "draft") if profile else "draft"
    if profile and all(profile[field] for field in PROFILE_REQUIRED_FIELDS) and profile["photo_file_id"]:
        status = db.complete_profile(user.id, settings.profile_approval_required)
        if settings.miniapp_dev_mode and settings.miniapp_dev_auto_approve:
            db.approve_profile(user.id, user.id, True)
            status = "approved"
        else:
            await _notify_profile_data_review(request, user.id)
    telegram_app = getattr(request.app.state, "telegram_app", None)
    if telegram_app:
        for admin_id in admin_ids_for("profiles"):
            try:
                caption = f"معرفی اختیاری پروفایل {user.id} برای بررسی"
                if intro_type == "video":
                    await telegram_app.bot.send_video(admin_id, file_id, caption=caption, reply_markup=admin_profile_review(user.id))
                else:
                    await telegram_app.bot.send_audio(admin_id, file_id, caption=caption, reply_markup=admin_profile_review(user.id))
            except Exception:
                logger.warning("Could not send intro review notification to admin %s", admin_id, exc_info=True)
    return {"ok": True, "intro_type": intro_type, "status": status, "intro_url": f"/api/profile-intro/{db.public_id_for_user(user.id)}"}


@app.delete("/api/profile/intro")
async def delete_profile_intro(user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    db.set_profile_intro(user.id, None, None)
    return {"ok": True}


@app.get("/api/profile-intro/{profile_ref}")
async def profile_intro(
    request: Request,
    profile_ref: str,
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> Response:
    profile_user_id = _resolve_user_ref(profile_ref)
    if not request_limiter.allow(user.id, "profile_media", 120, 60):
        raise HTTPException(429, "درخواست فایل بیش از حد است.")
    profile = db.get_profile(profile_user_id)
    if not profile or not profile["intro_file_id"]:
        raise HTTPException(404, "معرفی صوتی یا ویدیویی پیدا نشد.")
    if profile_user_id != user.id and not db.can_view_profile_media(user.id, profile_user_id):
        raise HTTPException(404, "معرفی در دسترس نیست.")
    content_type, content = await _download_telegram_file(request, str(profile["intro_file_id"]))
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, max-age=120"})


@app.post("/api/profile/boost")
async def activate_boost(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    if db.is_vip(user.id):
        if not db.check_rate_limit(user.id, "vip_profile_boost", 1, 24 * 60 * 60):
            raise HTTPException(429, "بوست رایگان VIP امروز استفاده شده است.")
    elif not db.consume_super_like_credit(user.id, gold=False):
        raise HTTPException(402, "برای بوست به یک اعتبار سوپرلایک نیاز داری.")
    boost_until = db.activate_profile_boost(user.id, minutes=30)
    db.record_behavior(user.id, "profile_boost", None, boost_until)
    return {"ok": True, "boost_until": boost_until, "balances": db.super_like_balance(user.id)}


@app.get("/api/profile/history")
async def profile_history(
    limit: int = Query(default=30, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    rows = db.get_profile_view_history(user.id, limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    page = rows[:limit]
    return {
        "ok": True,
        "profiles": [_safe_profile(row, viewer_id=user.id) for row in page],
        "has_more": has_more,
        "next_before_id": int(page[-1]["view_id"]) if page and has_more else None,
    }


@app.get("/api/profiles/{profile_ref}")
async def profile_by_id(profile_ref: str, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    profile_user_id = _resolve_user_ref(profile_ref)
    _ensure_profile_ready(user.id)
    if profile_user_id == user.id:
        profile = db.get_profile(user.id)
        return {"ok": True, "profile": _safe_profile(profile, include_private=True)}
    profile = db.get_profile(profile_user_id)
    if not profile or profile["status"] != "approved" or profile["is_banned"]:
        raise HTTPException(404, "پروفایل فعال پیدا نشد.")
    with db.tx() as con:
        blocked = con.execute(
            "SELECT 1 FROM blocks WHERE (blocker_id=? AND blocked_id=?) OR (blocker_id=? AND blocked_id=?)",
            (user.id, profile_user_id, profile_user_id, user.id),
        ).fetchone()
    if blocked:
        raise HTTPException(404, "پروفایل فعال پیدا نشد.")
    db.mark_profile_view(user.id, profile_user_id)
    db.record_behavior(user.id, "search_by_id_miniapp", profile_user_id, None)
    return {"ok": True, "profile": _safe_profile(profile, viewer_id=user.id)}


@app.get("/api/discovery/next")
async def discovery_next(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    if not db.check_rate_limit(user.id, "miniapp_search", 40, 60):
        raise HTTPException(429, "جستجو خیلی سریع انجام شد.")
    candidate = db.get_candidate(user.id, photo_only=True)
    counts = db.discovery_counts(user.id)
    if not candidate:
        return {"ok": True, "candidate": None, "counts": counts, "can_recycle_skips": counts["skipped"] > 0}
    target_id = int(candidate["user_id"])
    db.mark_profile_view(user.id, target_id)
    db.record_behavior(user.id, "search_view", target_id, "miniapp_card")
    return {"ok": True, "candidate": _safe_profile(candidate, viewer_id=user.id), "counts": counts, "can_recycle_skips": False}


@app.post("/api/discovery/recycle-skips")
async def discovery_recycle_skips(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    restored = db.recycle_skips(user.id, include_permanent=False)
    db.reset_profile_views(user.id)
    db.record_behavior(user.id, "recycle_skips", None, f"count={restored}")
    return {"ok": True, "restored": restored}

@app.post("/api/discovery/action")
async def discovery_action(request: Request, body: DiscoveryActionBody, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    target_id = _resolve_user_ref(body.target_id)
    if target_id == user.id:
        raise HTTPException(400, "نمی‌توانی روی پروفایل خودت اقدام کنی.")
    target = db.get_profile(target_id)
    if not target or target["status"] != "approved":
        raise HTTPException(404, "پروفایل دیگر در دسترس نیست.")

    if body.action == "skip":
        db.add_skip(user.id, target_id, permanent=body.permanent_skip, revisit_days=14)
        db.record_behavior(user.id, "skip_permanent" if body.permanent_skip else "skip", target_id, "miniapp")
        return {"ok": True, "matched": False, "will_show_again": not body.permanent_skip}

    if body.action != "like" and db.has_super_like(user.id, target_id):
        raise HTTPException(409, "قبلاً برای این کاربر سوپرلایک فرستاده‌ای.")

    if body.action == "like":
        daily_limit = settings.vip_daily_likes if db.is_vip(user.id) else settings.free_daily_likes
        try:
            matched, _created_like = db.add_like_with_limit(user.id, target_id, daily_limit)
        except ValueError as exc:
            if str(exc) == "daily_like_limit":
                raise HTTPException(402, "سقف لایک روزانه تمام شده است. برای لایک بیشتر VIP تهیه کن.") from exc
            raise
    else:
        marketing = db.marketing_settings()
        is_gold = body.action == "gold_super_like"
        daily_limit = int(marketing.get("vip_daily_gold_super_likes" if is_gold and db.is_vip(user.id) else "free_daily_gold_super_likes" if is_gold else "vip_daily_super_likes" if db.is_vip(user.id) else "free_daily_super_likes", "0" if is_gold else "1"))
        fixed_message = "👑 GOLD" if is_gold else "SUPER LIKE"
        try:
            created = db.add_super_like_with_limit(
                user.id,
                target_id,
                fixed_message,
                daily_limit=daily_limit,
                gold=is_gold,
                normal_credit_cost=int(marketing.get("gold_super_like_normal_credit_cost", "3")),
            )
        except ValueError as exc:
            if str(exc) == "insufficient_super_like_credit":
                raise HTTPException(402, "اعتبار سوپرلایک کافی نیست.") from exc
            raise
        if not created:
            raise HTTPException(409, "قبلاً برای این کاربر سوپرلایک فرستاده‌ای.")
        # A Super Like also counts as the underlying Like, but the Like insert is
        # idempotent and does not re-consume a daily Like quota.
        matched = db.add_like(user.id, target_id)

    chat_id: int | None = None
    if matched:
        _, chat_id = db.create_match_and_chat(user.id, target_id)
        await realtime.send_user(target_id, {"type": "match", "chat_id": chat_id, "peer_id": db.public_id_for_user(user.id)})
    db.record_behavior(user.id, body.action, target_id, "miniapp")

    telegram_app = getattr(request.app.state, "telegram_app", None)
    if telegram_app and settings.miniapp_url:
        try:
            sender = db.get_profile(user.id)
            label = html.escape(str(sender["nickname"] if sender and sender["nickname"] else ("یک نفر" if db.get_user_language(target_id) == "fa" else "Someone")))
            target_language = db.get_user_language(target_id)
            if target_language == "en":
                message = f"🎉 You matched with {label}!" if matched else f"❤️ {label} liked your profile."
            else:
                message = f"🎉 با {label} مچ شدی!" if matched else f"❤️ {label} پروفایلت را پسندید."
            await telegram_app.bot.send_message(target_id, message, parse_mode=ParseMode.HTML, reply_markup=miniapp_button(settings.miniapp_url, target_language))
        except Exception:
            logger.warning("Could not send Telegram like/match notification to user %s", target_id, exc_info=True)
    return {
        "ok": True,
        "matched": matched,
        "chat_id": chat_id,
        "balances": db.super_like_balance(user.id),
        "compatibility": db.compatibility_score(user.id, target_id),
    }

@app.get("/api/likes")
async def likes_overview(
    scope: Literal["received", "sent"] = "received",
    limit: int = Query(default=60, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    _ensure_profile_ready(user.id)
    rows = (
        db.received_likes_history(user.id, limit=limit + 1, before_id=before_id)
        if scope == "received"
        else db.outgoing_likes(user.id, limit=limit + 1, before_id=before_id)
    )
    has_more = len(rows) > limit
    rows = rows[:limit]
    received_total = db.count_received_likes_history(user.id)
    sent_total = db.count_outgoing_likes(user.id)

    with db.tx() as con:
        if scope == "received":
            super_rows = con.execute(
                "SELECT from_user_id AS peer_id, message, created_at FROM super_likes WHERE to_user_id=? ORDER BY id DESC",
                (user.id,),
            ).fetchall()
        else:
            super_rows = con.execute(
                "SELECT to_user_id AS peer_id, message, created_at FROM super_likes WHERE from_user_id=? ORDER BY id DESC",
                (user.id,),
            ).fetchall()
    supers = {int(row["peer_id"]): dict(row) for row in super_rows}

    likes: list[dict[str, Any]] = []
    for row in rows:
        item = _safe_profile(row, viewer_id=user.id)
        if not item:
            continue
        peer_id = int(row["user_id"])
        super_data = supers.get(peer_id)
        item["liked_at"] = row["liked_at"]
        item["matched"] = bool(row["matched"])
        item["super_like"] = bool(super_data)
        item["gold_super_like"] = bool(super_data and str(super_data["message"] or "").startswith("👑 GOLD"))
        item["super_message"] = str(super_data["message"] or "").replace("👑 GOLD: ", "").replace("👑 GOLD", "").strip() if super_data else ""
        likes.append(item)

    return {
        "ok": True,
        "scope": scope,
        "likes": likes,
        "total": received_total if scope == "received" else sent_total,
        "counts": {"received": received_total, "sent": sent_total},
        "has_more": has_more,
        "next_before_id": int(rows[-1]["like_id"]) if rows and has_more else None,
    }


@app.get("/api/chats")
async def chats(
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    archived: bool = Query(default=False),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    rows = db.get_user_chats(user.id, active_only=True, limit=limit + 1, before_id=before_id, archived=archived)
    has_more = len(rows) > limit
    page = rows[:limit]
    language = db.get_user_language(user.id)
    return {
        "ok": True,
        "chats": [_chat_payload(row, language) for row in page],
        "has_more": has_more,
        "next_before_id": int(page[-1]["id"]) if page and has_more else None,
    }


@app.post("/api/chats/{chat_id}/messages")
async def post_chat_message(
    request: Request,
    chat_id: int,
    body: ChatMessageBody,
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    message = await _send_chat_text(request, user.id, chat_id, body.text, body.client_message_id, body.reply_to_id)
    return {"ok": True, "message": message}


@app.get("/api/chats/{chat_id}/messages")
async def chat_messages(
    chat_id: int,
    limit: int = Query(default=80, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user.id)
    with db.tx() as con:
        read_row = con.execute("SELECT last_read_message_id FROM chat_reads WHERE chat_id=? AND user_id=?", (chat_id, peer_id)).fetchone()
        peer_read_id = int(read_row["last_read_message_id"] or 0) if read_row else 0
    rows = db.get_chat_messages(chat_id, limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    messages = rows[-limit:] if has_more else rows
    # Only the initial/latest page marks messages as read. Loading older history never changes ticks.
    if before_id is None:
        db.mark_chat_read(chat_id, user.id)
        await realtime.send_user(peer_id, {"type": "seen", "chat_id": chat_id, "reader_id": db.public_id_for_user(user.id), "last_read_message_id": db.latest_message_id(chat_id)})
    reactions = db.reactions_for_messages([int(row["id"]) for row in messages])
    payloads = []
    for row in messages:
        item = _message_payload(row, viewer_id=user.id, peer_read_id=peer_read_id)
        item["reactions"] = reactions.get(int(row["id"]), [])
        payloads.append(item)
    return {
        "ok": True,
        "chat_id": chat_id,
        "peer_id": db.public_id_for_user(peer_id),
        "messages": payloads,
        "has_more": has_more,
        "next_before_id": int(messages[0]["id"]) if messages and has_more else None,
        "message_limit": db.chat_message_limit(),
        "sent_count": db.count_chat_messages_by_sender(chat_id, user.id, text_only=False),
        "is_vip": db.is_vip(user.id),
        "photo_allowed": not db.chat_limit_enabled("photo"),
    }

@app.post("/api/chats/{chat_id}/settings")
async def update_chat_settings(chat_id: int, body: ChatSettingsBody, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_chat_member(chat_id, user.id)
    if body.archived is not None:
        db.set_chat_archived(chat_id, user.id, body.archived)
    muted_until = None
    if body.mute_minutes is not None:
        muted_until = db.set_chat_muted(chat_id, user.id, body.mute_minutes)
    return {"ok": True, "archived": body.archived, "muted_until": muted_until}


@app.post("/api/chats/{chat_id}/unmatch")
async def unmatch_chat(chat_id: int, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user.id)
    db.unmatch_chat(chat_id, user.id)
    await realtime.send_user(peer_id, {"type": "chat_closed", "chat_id": chat_id, "reason": "unmatch"})
    return {"ok": True, "closed": True}


@app.get("/api/chats/{chat_id}/search")
async def search_chat_messages(
    chat_id: int,
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    _ensure_chat_member(chat_id, user.id)
    rows = db.search_chat_messages(chat_id, user.id, q, limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    page = rows[:limit]
    return {"ok": True, "messages": [_message_payload(row, viewer_id=user.id) for row in page], "has_more": has_more, "next_before_id": int(page[-1]["id"]) if page and has_more else None}


@app.post("/api/chats/{chat_id}/messages/{message_id}/reaction")
async def react_to_message(chat_id: int, message_id: int, body: ReactionBody, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user.id)
    try:
        db.set_message_reaction(chat_id, message_id, user.id, body.emoji)
    except ValueError as exc:
        raise HTTPException(400, "واکنش یا پیام معتبر نیست.") from exc
    reactions = db.reactions_for_messages([message_id]).get(message_id, [])
    await realtime.send_many([user.id, peer_id], {"type": "reaction", "chat_id": chat_id, "message_id": message_id, "reactions": reactions})
    return {"ok": True, "reactions": reactions}


@app.post("/api/chats/{chat_id}/read")
async def mark_read(chat_id: int, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user.id)
    db.mark_chat_read(chat_id, user.id)
    last_id = db.latest_message_id(chat_id)
    await realtime.send_user(peer_id, {"type": "seen", "chat_id": chat_id, "reader_id": db.public_id_for_user(user.id), "last_read_message_id": last_id})
    return {"ok": True, "last_read_message_id": last_id}


async def _send_chat_text(request: Request, user_id: int, chat_id: int, text: str, client_message_id: str | None = None, reply_to_id: int | None = None) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user_id)
    text = text.strip()
    if not text or len(text) > 2000:
        raise HTTPException(400, "پیام باید بین ۱ تا ۲۰۰۰ کاراکتر باشد.")
    if not db.check_rate_limit(user_id, "miniapp_chat_any", 30, 30):
        raise HTTPException(429, "پیام‌ها خیلی سریع ارسال می‌شوند.")
    cleaned, removed_contact = strip_disallowed_contact(text, db.get_user_language(user_id))
    if removed_contact:
        db.record_behavior(user_id, "contact_removed", peer_id, detect_contact_info(text).reason)
    if not cleaned or not _has_meaningful_text_after_redaction(cleaned):
        raise HTTPException(400, "لینک، شماره، آیدی و اطلاعات تماس در پیام مجاز نیست.")
    vip = db.is_vip(user_id)
    daily_limit = settings.vip_daily_messages if vip else settings.free_daily_messages
    try:
        message_id, created = db.add_message_with_quota(
            chat_id,
            user_id,
            cleaned,
            message_type="text",
            blocked_contact=removed_contact,
            client_message_id=client_message_id,
            original_message_id=reply_to_id,
            daily_limit=daily_limit,
            per_chat_limit=db.chat_message_limit(),
            bypass_per_chat_limit=vip,
        )
    except ValueError as exc:
        code = str(exc)
        if code == "chat_message_limit":
            raise HTTPException(402, "سقف پیام این چت پر شده است. برای ادامه گفتگو VIP تهیه کن.") from exc
        if code == "daily_message_limit":
            raise HTTPException(402, "سقف پیام روزانه تمام شده است.") from exc
        if code == "reply_message_invalid":
            raise HTTPException(400, "پیام پاسخ‌داده‌شده در این گفتگو پیدا نشد.") from exc
        raise HTTPException(403, "این گفتگو در دسترس نیست.") from exc
    db.mark_chat_read(chat_id, user_id)
    row = db.get_message(message_id)
    if not row:
        raise HTTPException(503, "پیام ذخیره شد اما بازیابی آن ممکن نشد؛ دوباره گفتگو را باز کن.")
    sender_payload = _message_payload(row, viewer_id=user_id)
    peer_payload = _message_payload(row, viewer_id=peer_id)
    # Payloads are viewer-specific: an incoming message must never be rendered
    # as the receiver's own bubble.
    await asyncio.gather(
        realtime.send_user(user_id, {"type": "message", "message": sender_payload}),
        realtime.send_user(peer_id, {"type": "message", "message": peer_payload}),
        return_exceptions=True,
    )
    if created:
        await _notify_offline_chat(request, peer_id, user_id, cleaned)
    return sender_payload

@app.post("/api/chats/{chat_id}/photo")
async def send_chat_photo(
    request: Request,
    chat_id: int,
    photo: UploadFile = File(...),
    user: TelegramMiniAppUser = Depends(ready_access_user),
) -> dict[str, Any]:
    _, peer_id = _ensure_chat_member(chat_id, user.id)
    if db.chat_limit_enabled("photo"):
        raise HTTPException(403, "ارسال عکس در چت توسط ادمین غیرفعال است.")
    if not request_limiter.allow(user.id, "chat_photo_upload", 6, 60):
        raise HTTPException(429, "عکس‌ها خیلی سریع ارسال می‌شوند.")
    if not db.check_rate_limit(user.id, "miniapp_chat_any", 30, 30):
        raise HTTPException(429, "پیام‌ها خیلی سریع ارسال می‌شوند.")
    vip = db.is_vip(user.id)
    daily_limit = settings.vip_daily_messages if vip else settings.free_daily_messages
    scan = await _read_safe_user_image(photo)
    file_id = await _store_image_in_telegram(
        request,
        scan.clean_bytes,
        "chat-sanitized.jpg",
        f"Dostino chat {chat_id} | user {user.id} | scan=clean | sha256={scan.sha256[:16]}",
    )
    try:
        message_id, _created = db.add_message_with_quota(
            chat_id,
            user.id,
            "[PHOTO]",
            message_type="photo",
            file_id=file_id,
            media_scan_status="clean",
            media_sha256=scan.sha256,
            media_bytes=len(scan.clean_bytes),
            daily_limit=daily_limit,
            per_chat_limit=db.chat_message_limit(),
            bypass_per_chat_limit=vip,
        )
    except ValueError as exc:
        code = str(exc)
        if code == "chat_message_limit":
            raise HTTPException(402, "سقف پیام این چت پر شده است. برای ادامه گفتگو VIP تهیه کن.") from exc
        if code == "daily_message_limit":
            raise HTTPException(402, "سقف پیام روزانه تمام شده است.") from exc
        raise HTTPException(403, "این گفتگو در دسترس نیست.") from exc
    db.mark_chat_read(chat_id, user.id)
    row = db.get_message(message_id)
    if not row:
        raise HTTPException(503, "تصویر ذخیره شد اما بازیابی پیام ممکن نشد؛ دوباره گفتگو را باز کن.")
    sender_payload = _message_payload(row, viewer_id=user.id)
    peer_payload = _message_payload(row, viewer_id=peer_id)
    await asyncio.gather(
        realtime.send_user(user.id, {"type": "message", "message": sender_payload}),
        realtime.send_user(peer_id, {"type": "message", "message": peer_payload}),
        return_exceptions=True,
    )
    return {"ok": True, "message": sender_payload}


@app.get("/api/chat-media/{message_id}")
async def chat_media(request: Request, message_id: int, user: TelegramMiniAppUser = Depends(ready_access_user)) -> Response:
    if not request_limiter.allow(user.id, "chat_media", 180, 60):
        raise HTTPException(429, "درخواست فایل بیش از حد است.")
    with db.tx() as con:
        message = con.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
    if not message or not message["file_id"]:
        raise HTTPException(404, "فایل پیدا نشد.")
    _ensure_chat_member(int(message["chat_id"]), user.id)
    content_type, content = await _download_telegram_file(request, str(message["file_id"]))
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, max-age=300"})


@app.post("/api/chats/{chat_id}/contact-request")
async def create_contact_request(chat_id: int, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    _ensure_chat_member(chat_id, user.id)
    raise HTTPException(410, "ارسال آیدی، شماره و لینک در دوستینو غیرفعال است.")

@app.get("/api/contact-requests")
async def contact_requests(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    return {"ok": True, "requests": [], "contact_exchange_disabled": True}

@app.post("/api/contact-requests/{request_id}/respond")
async def respond_contact_request(request_id: int, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    raise HTTPException(410, "اشتراک‌گذاری اطلاعات تماس غیرفعال است.")

@app.get("/api/filters")
async def get_filters(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    return {"ok": True, "filters": _row(db.get_user_filter(user.id))}


@app.put("/api/filters")
async def update_filters(body: FilterBody, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    if body.min_age and body.max_age and body.min_age > body.max_age:
        raise HTTPException(400, "حداقل سن نمی‌تواند بیشتر از حداکثر سن باشد.")
    for field, value in body.model_dump().items():
        db.update_user_filter(user.id, field, int(value) if isinstance(value, bool) else value)
    return {"ok": True, "filters": _row(db.get_user_filter(user.id))}


@app.post("/api/profile/toggle")
async def toggle_profile(user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    profile = db.get_profile(user.id)
    if not profile:
        raise HTTPException(404, "پروفایل پیدا نشد.")
    try:
        new_status = db.restore_profile(user.id, settings.profile_approval_required) if profile["status"] == "disabled" else db.disable_profile(user.id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "status": new_status}

@app.get("/api/blocks")
async def blocks(user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    rows = []
    for row in db.get_blocks(user.id):
        item = dict(row)
        item["blocked_id"] = db.public_id_for_user(int(row["blocked_id"]))
        item.pop("blocker_id", None)
        rows.append(item)
    return {"ok": True, "blocks": rows}


@app.post("/api/blocks/{blocked_ref}")
async def block_user(blocked_ref: str, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    blocked_id = _resolve_user_ref(blocked_ref)
    if blocked_id == user.id:
        raise HTTPException(400, "نمی‌توانی خودت را بلاک کنی.")
    db.add_block(user.id, blocked_id)
    return {"ok": True}


@app.delete("/api/blocks/{blocked_ref}")
async def unblock_user(blocked_ref: str, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    blocked_id = _resolve_user_ref(blocked_ref)
    reopened = db.unblock(user.id, blocked_id)
    return {"ok": True, "chat_reopened": reopened}


@app.post("/api/reports")
async def report_user(body: ReportBody, user: TelegramMiniAppUser = Depends(ready_access_user)) -> dict[str, Any]:
    reported_id = _resolve_user_ref(body.reported_id)
    details, _ = strip_disallowed_contact(body.details)
    try:
        report_id = db.add_report(user.id, reported_id, body.chat_id, body.reason, details or None)
    except PermissionError as exc:
        raise HTTPException(429, str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.record_behavior(user.id, "report", reported_id, f"report_id={report_id}")
    return {"ok": True, "report_id": report_id, "pending_admin_review": True}

@app.get("/api/admin/chats")
async def admin_chats(
    limit: int = Query(default=50, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    admin: TelegramMiniAppUser = Depends(current_admin),
) -> dict[str, Any]:
    rows = db.admin_chats(limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    rows = rows[:limit]
    chats = []
    for row in rows:
        data = dict(row)
        chats.append({
            "id": int(data["id"]),
            "user1_id": db.public_id_for_user(int(data["user1_id"])),
            "user2_id": db.public_id_for_user(int(data["user2_id"])),
            "user1_name": data.get("user1_name") or "Dostino user",
            "user2_name": data.get("user2_name") or "Dostino user",
            "message_count": int(data.get("message_count") or 0),
            "last_message": "📷 تصویر" if data.get("last_message_type") == "photo" else (data.get("last_text") or ""),
            "last_message_at": data.get("last_message_at"),
            "status": data.get("status"),
            "user1_online": realtime.is_online(int(data["user1_id"])) or _recently_active(data.get("user1_last_active")),
            "user2_online": realtime.is_online(int(data["user2_id"])) or _recently_active(data.get("user2_last_active")),
        })
    return {"ok": True, "chats": chats, "has_more": has_more, "next_before_id": int(rows[-1]["id"]) if rows and has_more else None}


@app.get("/api/admin/chats/{chat_id}/messages")
async def admin_chat_messages(
    chat_id: int,
    limit: int = Query(default=100, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1),
    after_id: int | None = Query(default=None, ge=0),
    admin: TelegramMiniAppUser = Depends(current_admin),
) -> dict[str, Any]:
    if before_id is not None and after_id is not None:
        raise HTTPException(400, "همزمان فقط یکی از before_id یا after_id مجاز است.")
    chat = db.get_chat(chat_id)
    if not chat:
        raise HTTPException(404, "چت پیدا نشد.")
    if after_id is not None:
        rows = db.get_chat_messages_after(chat_id, after_id=after_id, limit=limit + 1)
        has_more = len(rows) > limit
        messages = rows[:limit]
    else:
        rows = db.get_chat_messages(chat_id, limit=limit + 1, before_id=before_id)
        has_more = len(rows) > limit
        messages = rows[-limit:] if has_more else rows
    db.log_admin_chat_view(admin.id, chat_id)
    payloads = []
    for row in messages:
        item = _message_payload(row, viewer_id=admin.id)
        if row["file_id"]:
            item["media_url"] = f"/api/admin/chat-media/{int(row['id'])}"
        payloads.append(item)
    # Deliberately does not call mark_chat_read and sends no realtime event.
    return {
        "ok": True,
        "read_only": True,
        "chat": {"id": chat_id, "user1_id": db.public_id_for_user(int(chat["user1_id"])), "user2_id": db.public_id_for_user(int(chat["user2_id"]))},
        "messages": payloads,
        "has_more": has_more,
        "next_before_id": int(messages[0]["id"]) if messages and has_more and after_id is None else None,
        "next_after_id": int(messages[-1]["id"]) if messages else int(after_id or 0),
    }


@app.get("/api/admin/chat-media/{message_id}")
async def admin_chat_media(
    request: Request,
    message_id: int,
    admin: TelegramMiniAppUser = Depends(current_admin),
) -> Response:
    with db.tx() as con:
        message = con.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
    if not message or not message["file_id"]:
        raise HTTPException(404, "فایل پیدا نشد.")
    content_type, content = await _download_telegram_file(request, str(message["file_id"]))
    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, max-age=120"})


@app.get("/api/store")
async def store(
    receipt_limit: int = Query(default=20, ge=1, le=100),
    receipt_before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    language = db.get_user_language(user.id)
    plans = []
    for row in db.get_vip_plans(active_only=True):
        item = dict(row)
        item["display_title"] = item.get(f"title_{language}") or item.get("title") or ""
        item["display_description"] = item.get(f"description_{language}") or item.get("description") or ""
        plans.append(item)
    payment = db.get_payment_settings()
    public_payment = {
        "card_enabled": payment.get("card_enabled", "0") == "1",
        "card_number": payment.get("card_number", ""),
        "card_holder": payment.get("card_holder", ""),
        "usdt_trc20_enabled": payment.get("usdt_trc20_enabled", "0") == "1",
        "usdt_trc20_wallet": payment.get("usdt_trc20_wallet", ""),
        "trx_enabled": payment.get("trx_enabled", "0") == "1",
        "trx_wallet": payment.get("trx_wallet", ""),
        "payment_note": payment.get("payment_note", ""),
    }
    receipt_rows = _user_receipts(user.id, receipt_limit + 1, receipt_before_id)
    receipt_has_more = len(receipt_rows) > receipt_limit
    receipts = receipt_rows[:receipt_limit]
    return {
        "ok": True, "plans": plans, "payment": public_payment, "receipts": receipts,
        "receipts_has_more": receipt_has_more,
        "receipts_next_before_id": int(receipts[-1]["id"]) if receipts and receipt_has_more else None,
    }


@app.post("/api/store/receipt")
async def submit_receipt(
    request: Request,
    plan_id: int = Form(...),
    payment_method: Literal["card", "usdt_trc20", "trx", "other"] = Form(...),
    discount_code: str = Form(default=""),
    note: str = Form(default=""),
    tx_hash: str = Form(default=""),
    receipt: UploadFile | None = File(default=None),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    plan = db.get_vip_plan(plan_id)
    if not plan or not plan["is_active"]:
        raise HTTPException(404, "پلن فعال پیدا نشد.")
    payment_settings = db.get_payment_settings()
    enabled_key = {"card": "card_enabled", "usdt_trc20": "usdt_trc20_enabled", "trx": "trx_enabled"}.get(payment_method)
    if enabled_key and payment_settings.get(enabled_key, "0") != "1":
        raise HTTPException(400, "این روش پرداخت غیرفعال است.")
    if not receipt and not tx_hash.strip():
        raise HTTPException(400, "عکس رسید یا هش تراکنش لازم است.")
    note, _ = strip_disallowed_contact(note)
    note = note.strip()[:1000]

    discount_percent = 0
    code = discount_code.strip().upper()
    if code:
        discount = db.get_discount_code(code, user.id)
        if not discount:
            raise HTTPException(400, "کد تخفیف معتبر نیست.")
        discount_percent = int(discount["percent"])
    multiplier = max(0, 100 - discount_percent) / 100
    amount_toman = int(plan["price_toman"] or 0)
    amount_usdt = float(plan["price_usdt"] or 0)
    amount_trx = float(plan["price_trx"] or 0)
    final_toman = int(round(amount_toman * multiplier))
    final_usdt = round(amount_usdt * multiplier, 4)
    final_trx = round(amount_trx * multiplier, 4)

    file_id: str | None = None
    if receipt:
        data = await _read_image(receipt)
        file_id = await _store_image_in_telegram(request, data, receipt.filename or "receipt.jpg", f"Dostino payment receipt | user {user.id} | plan {plan_id}")

    categories = db.get_ticket_categories(active_only=True)
    payment_category = next((row for row in categories if "VIP" in row["title"] or "پرداخت" in row["title"]), categories[0] if categories else None)
    try:
        receipt_id = db.create_payment_receipt(
        user.id,
        plan_id,
        payment_method,
        file_id,
        note[:1000] or None,
        discount_code=code or None,
        amount_toman=amount_toman,
        amount_usdt=amount_usdt,
        amount_trx=amount_trx,
        final_toman=final_toman,
        final_usdt=final_usdt,
        final_trx=final_trx,
        discount_percent=discount_percent,
            tx_hash=tx_hash.strip()[:200] or None,
            ticket_id=None,
            ticket_category_id=int(payment_category["id"]) if payment_category else None,
            ticket_subject=(f"خرید {plan['title']}" if payment_category else None),
            ticket_message=(f"پرداخت {plan['title']} با روش {payment_method}. {note}".strip() if payment_category else None),
        )
    except ValueError as exc:
        code = str(exc)
        if code == "payment_receipt_rate_limit":
            raise HTTPException(429, "در ۲۴ ساعت بیش از حد رسید ثبت کرده‌ای.") from exc
        if "هش تراکنش" in code:
            raise HTTPException(409, code) from exc
        raise HTTPException(400, code) from exc

    telegram_app = _telegram_app(request)
    receipt_row = db.get_payment_receipt(receipt_id)
    caption = (
        f"💳 رسید جدید از مینی‌اپ #{receipt_id}\n\n"
        f"کاربر: <code>{user.id}</code>\nپلن: {html.escape(str(plan['title']))}\nروش: {html.escape(str(payment_method))}\n"
        f"تخفیف: {discount_percent}%\nمبلغ نهایی: {final_toman:,} تومان | {final_usdt} USDT | {final_trx} TRX\n"
        f"هش: {html.escape(str(tx_hash.strip() or '-'))}\nیادداشت: {html.escape(str(note or '-'))}"
    )
    for admin_id in admin_ids_for("payments"):
        try:
            if file_id:
                await telegram_app.bot.send_photo(admin_id, file_id, caption=caption, parse_mode=ParseMode.HTML, reply_markup=payment_receipt_actions(receipt_id))
            else:
                await telegram_app.bot.send_message(admin_id, caption, parse_mode=ParseMode.HTML, reply_markup=payment_receipt_actions(receipt_id))
        except Exception as exc:
            logger.warning("Could not notify payment admin %s: %s", admin_id, exc)
    return {"ok": True, "receipt_id": receipt_id, "ticket_id": ticket_id, "receipt": _row(receipt_row)}


@app.get("/api/support/categories")
async def support_categories(user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    language = db.get_user_language(user.id)
    categories = []
    for row in db.get_ticket_categories(active_only=True):
        item = dict(row)
        item["display_title"] = item.get(f"title_{language}") or item.get("title") or ""
        categories.append(item)
    return {"ok": True, "categories": categories}


@app.get("/api/support/tickets")
async def support_tickets(
    limit: int = Query(default=30, ge=1, le=100),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    rows = db.list_tickets(user_id=user.id, limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    page = rows[:limit]
    return {"ok": True, "tickets": [dict(row) for row in page], "has_more": has_more, "next_before_id": int(page[-1]["id"]) if page and has_more else None}


@app.post("/api/support/tickets")
async def create_ticket(body: TicketCreateBody, user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    category = next((row for row in db.get_ticket_categories(active_only=True) if int(row["id"]) == body.category_id), None)
    if not category:
        raise HTTPException(404, "دسته‌بندی تیکت پیدا نشد.")
    ticket_id = db.create_ticket(user.id, body.category_id, body.subject)
    db.add_ticket_message(ticket_id, user.id, "user", text=body.message, message_type="text")
    return {"ok": True, "ticket_id": ticket_id}


@app.get("/api/support/tickets/{ticket_id}")
async def ticket_detail(
    ticket_id: int,
    limit: int = Query(default=80, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1),
    user: TelegramMiniAppUser = Depends(base_access_user),
) -> dict[str, Any]:
    ticket = db.get_ticket(ticket_id)
    if not ticket or int(ticket["user_id"]) != user.id:
        raise HTTPException(404, "تیکت پیدا نشد.")
    rows = db.get_ticket_messages(ticket_id, limit=limit + 1, before_id=before_id)
    has_more = len(rows) > limit
    page = rows[:limit]
    return {"ok": True, "ticket": dict(ticket), "messages": [dict(row) for row in page], "has_more": has_more, "next_before_id": int(page[-1]["id"]) if page and has_more else None}


@app.post("/api/support/tickets/{ticket_id}/messages")
async def ticket_message(ticket_id: int, body: TicketMessageBody, user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    ticket = db.get_ticket(ticket_id)
    if not ticket or int(ticket["user_id"]) != user.id:
        raise HTTPException(404, "تیکت پیدا نشد.")
    if ticket["status"] == "closed":
        raise HTTPException(409, "تیکت بسته است.")
    message_id = db.add_ticket_message(ticket_id, user.id, "user", text=body.message, message_type="text")
    return {"ok": True, "message_id": message_id}


@app.get("/api/account/export")
async def export_account_data(user: TelegramMiniAppUser = Depends(base_access_user)) -> Response:
    if not db.check_rate_limit(user.id, "account_data_export", 2, 24 * 60 * 60):
        raise HTTPException(429, "درخواست خروجی اطلاعات بیش از حد است.")
    payload = await asyncio.to_thread(db.export_user_data, user.id)
    content = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str).encode("utf-8")
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="dostino-data-{db.public_id_for_user(user.id)}.json"'},
    )


@app.post("/api/account/restore")
async def restore_account(user: TelegramMiniAppUser = Depends(current_user)) -> dict[str, Any]:
    restored = db.restore_deleted_account(user.id, user.id)
    if not restored:
        raise HTTPException(409, "این حساب در صف حذف نیست.")
    return {"ok": True, "restored": True}


@app.delete("/api/account")
async def delete_account(body: DeleteAccountBody, user: TelegramMiniAppUser = Depends(base_access_user)) -> dict[str, Any]:
    if body.confirmation != "DELETE":
        raise HTTPException(400, "برای حذف حساب عبارت DELETE لازم است.")
    purge_after = db.delete_user_account(user.id, user.id, by_admin=False)
    return {"ok": True, "deleted": True, "soft_delete": True, "purge_after": purge_after}


def _realtime_access_error(user_id: int) -> str | None:
    db.refresh_temp_bans(user_id)
    user_row = db.get_user(user_id)
    if not user_row or bool(user_row["is_banned"]) or bool(user_row["deleted_at"]):
        return "account_blocked"
    if not bool(user_row["language_selected"]):
        return "language_required"
    if not user_row["rules_accepted_at"] or user_row["rules_version"] != RULES_VERSION:
        return "rules_required"
    profile = db.get_profile(user_id)
    if not profile or profile["status"] != "approved" or not profile["photo_file_id"]:
        return "profile_not_ready"
    return None


def _realtime_error_message(code: str, language: str) -> str:
    messages = {
        "account_blocked": ("حساب شما مسدود یا حذف شده است.", "Your account is blocked or unavailable."),
        "language_required": ("ابتدا زبان را انتخاب کن.", "Choose your language first."),
        "rules_required": ("برای ادامه باید قوانین فعلی را بپذیری.", "Accept the current rules before continuing."),
        "profile_not_ready": ("پروفایل باید کامل، دارای عکس و تأییدشده باشد.", "Your profile must be complete, have a photo, and be approved."),
        "required_join": ("عضویت در کانال‌های الزامی تأیید نشد.", "Required channel membership could not be verified."),
    }
    pair = messages.get(code, ("دسترسی چت منقضی شده است.", "Chat access has expired."))
    return pair[0 if language == "fa" else 1]


async def _ws_required_channels_ok(user_id: int) -> bool:
    channels = db.get_required_channels(active_only=True)
    if not channels:
        return True
    telegram_app = getattr(app.state, "telegram_app", None)
    if not telegram_app:
        return False
    for channel in channels:
        try:
            member = await telegram_app.bot.get_chat_member(channel["chat_ref"], user_id)
            if member.status not in {"member", "administrator", "creator"}:
                return False
            db.mark_required_channel_join(int(channel["id"]), user_id)
        except Exception:
            return False
    return True


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    if not getattr(websocket.app.state, "core_ready", False):
        await websocket.close(code=1013, reason="Service is starting")
        return
    ticket = websocket.query_params.get("ticket", "")
    dev_user = websocket.query_params.get("dev_user_id", "")
    try:
        if settings.miniapp_dev_mode and dev_user:
            user = TelegramMiniAppUser(id=int(dev_user), first_name="Dev User", username=f"dev_{dev_user}")
        else:
            user = await realtime_backend.consume_ticket(ticket)
            if user is None:
                raise MiniAppAuthError("Realtime ticket is invalid or expired")
        db.upsert_user(user.id, user.username, user.first_name)
        db.refresh_temp_bans(user.id)
        row = db.get_user(user.id)
        if row and row["is_banned"]:
            await websocket.close(code=4403)
            return
        language = db.get_user_language(user.id)
    except Exception:
        await websocket.close(code=4401)
        return

    await realtime.connect(user.id, websocket)
    await realtime.send_user(user.id, {"type": "connected", "user_id": db.public_id_for_user(user.id)})
    last_channel_check = 0.0
    try:
        while True:
            raw = await websocket.receive_text()
            if len(raw.encode("utf-8")) > settings.ws_max_payload_bytes:
                await websocket.send_json({"type": "error", "message": "پیام وب‌سوکت بیش از حد بزرگ است." if language == "fa" else "WebSocket payload is too large."})
                await websocket.close(code=4409)
                break
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "message": "ساختار پیام نامعتبر است." if language == "fa" else "Invalid message format."})
                continue
            if not isinstance(payload, dict):
                await websocket.send_json({"type": "error", "message": "ساختار پیام نامعتبر است." if language == "fa" else "Invalid message format."})
                continue
            event_type = str(payload.get("type") or "")
            await realtime_backend.touch_presence(user.id)
            access_error = _realtime_access_error(user.id)
            if access_error:
                await websocket.send_json({"type": "error", "message": _realtime_error_message(access_error, language)})
                await websocket.close(code=4403)
                break
            now = time.monotonic()
            if now - last_channel_check >= 60:
                last_channel_check = now
                if not await _ws_required_channels_ok(user.id):
                    await websocket.send_json({"type": "error", "message": _realtime_error_message("required_join", language)})
                    await websocket.close(code=4403)
                    break
            if event_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if event_type == "typing":
                if not request_limiter.allow(user.id, "typing", 20, 10):
                    continue
                try:
                    chat_id = int(payload["chat_id"])
                    _, peer_id = _ensure_chat_member(chat_id, user.id)
                    await realtime.send_user(peer_id, {"type": "typing", "chat_id": chat_id, "user_id": db.public_id_for_user(user.id), "typing": bool(payload.get("typing", True))})
                except Exception:
                    logger.debug("Ignored invalid typing event for user %s", user.id, exc_info=True)
                continue
            if event_type == "seen":
                try:
                    chat_id = int(payload["chat_id"])
                    _, peer_id = _ensure_chat_member(chat_id, user.id)
                    db.mark_chat_read(chat_id, user.id)
                    await realtime.send_user(peer_id, {"type": "seen", "chat_id": chat_id, "reader_id": db.public_id_for_user(user.id), "last_read_message_id": db.latest_message_id(chat_id)})
                except Exception:
                    message = "خطای پردازش رویداد چت." if language == "fa" else "Could not process the chat event."
                    await websocket.send_json({"type": "error", "message": message})
                continue
            if event_type == "message":
                try:
                    chat_id = int(payload["chat_id"])
                    text = str(payload.get("text") or "")
                    request = Request({"type": "http", "app": app})
                    request.state.telegram_user = user
                    reply_to_raw = payload.get("reply_to_id")
                    reply_to_id = int(reply_to_raw) if reply_to_raw not in {None, ""} else None
                    message = await _send_chat_text(
                        request, user.id, chat_id, text,
                        str(payload.get("client_message_id") or "") or None,
                        reply_to_id,
                    )
                    await websocket.send_json({"type": "message_ack", "message_id": message["id"]})
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "status": exc.status_code, "message": translate_detail(str(exc.detail), language)})
                except Exception as exc:
                    logger.exception("WebSocket message failed")
                    message = "خطای پردازش رویداد چت." if language == "fa" else "Could not process the chat event."
                    await websocket.send_json({"type": "error", "message": message})
                continue
            await websocket.send_json({"type": "error", "message": "نوع رویداد ناشناخته است." if language == "fa" else "Unknown event type."})
    except WebSocketDisconnect:
        pass
    finally:
        await realtime.disconnect(user.id, websocket)


# Static files are mounted last so /api and /ws routes keep priority.
app.mount("/", StaticFiles(directory=Path(__file__).parent / "miniapp", html=True), name="miniapp")

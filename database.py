from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from typing import Any, Iterable

UTC = timezone.utc
SCHEMA_VERSION = 36
MIN_COMPATIBLE_SCHEMA_VERSION = 32
DATABASE_APPLICATION_ID = 0x4453544E  # "DSTN"
APP_VERSION = "3.5.4"



def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def make_public_id(tg_id: int) -> str:
    secret = os.getenv("DOSTINO_PUBLIC_ID_SECRET", os.getenv("BOT_TOKEN", "dostino-local-secret")).encode("utf-8")
    digest = hmac.new(secret, str(int(tg_id)).encode("ascii"), hashlib.sha256).digest()
    token = base64.b32encode(digest[:7]).decode("ascii").rstrip("=")
    return "D" + token[:10]



def normalize_profile_choice(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return {
        "مرد": "male", "male": "male",
        "زن": "female", "female": "female",
        "سایر": "other", "other": "other",
        "همه": "everyone", "everyone": "everyone", "all": "everyone",
        "پیش‌فرض": "default", "default": "default", "": "",
    }.get(raw, raw)


def profile_choice_aliases(value: Any) -> tuple[str, ...]:
    normalized = normalize_profile_choice(value)
    aliases = {
        "male": ("male", "مرد"),
        "female": ("female", "زن"),
        "other": ("other", "سایر"),
        "everyone": ("everyone", "همه", "all"),
        "default": ("default", "پیش‌فرض"),
    }
    return aliases.get(normalized, (normalized,))


def _normalize_match_raw(value: Any) -> str:
    raw = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    raw = raw.replace("ي", "ی").replace("ك", "ک")
    return " ".join(raw.replace("_", " ").replace("-", " ").split())


_MATCH_ALIASES: dict[str, tuple[str, ...]] = {
    "tehran": ("tehran", "تهران"),
    "mashhad": ("mashhad", "مشهد"),
    "isfahan": ("isfahan", "اصفهان", "esfahan"),
    "shiraz": ("shiraz", "شیراز"),
    "tabriz": ("tabriz", "تبریز"),
    "karaj": ("karaj", "کرج"),
    "qom": ("qom", "قم"),
    "ahvaz": ("ahvaz", "اهواز"),
    "rasht": ("rasht", "رشت"),
    "kerman": ("kerman", "کرمان"),
    "yazd": ("yazd", "یزد"),
    "urmia": ("urmia", "orumiyeh", "ارومیه"),
    "serious relationship": ("serious relationship", "serious", "رابطه جدی", "آشنایی جدی"),
    "marriage": ("marriage", "ازدواج"),
    "friendship": ("friendship", "friends", "دوستی"),
    "casual dating": ("casual dating", "casual", "آشنایی", "رابطه غیرجدی"),
    "chat": ("chat", "conversation", "گفتگو", "گفت و گو"),
    "travel": ("travel", "travelling", "سفر", "مسافرت"),
    "music": ("music", "موسیقی", "آهنگ"),
    "movies": ("movies", "movie", "cinema", "فیلم", "سینما"),
    "books": ("books", "book", "reading", "کتاب", "مطالعه"),
    "sports": ("sports", "sport", "ورزش"),
    "gaming": ("gaming", "games", "game", "بازی", "گیم"),
    "art": ("art", "هنر"),
    "cooking": ("cooking", "آشپزی"),
    "nature": ("nature", "طبیعت"),
    "photography": ("photography", "photo", "عکاسی"),
}
_MATCH_ALIAS_LOOKUP = {
    _normalize_match_raw(alias): canonical
    for canonical, aliases in _MATCH_ALIASES.items()
    for alias in aliases
}


def normalize_match_text(value: Any) -> str:
    raw = _normalize_match_raw(value)
    return _MATCH_ALIAS_LOOKUP.get(raw, raw)


def match_text_aliases(value: Any) -> tuple[str, ...]:
    canonical = normalize_match_text(value)
    aliases = _MATCH_ALIASES.get(canonical, (canonical,))
    return tuple(dict.fromkeys(_normalize_match_raw(item) for item in aliases if _normalize_match_raw(item))) or (canonical,)


class DostinoConnection(sqlite3.Connection):
    """SQLite connection with a defensive GC close for cancelled async/thread work."""

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class Database:
    def __init__(self, path: str):
        requested_path = str(path or "").strip()
        if not requested_path:
            raise ValueError("Database path must not be empty")
        self._is_memory = requested_path == ":memory:" or "mode=memory" in requested_path
        self._uri = requested_path.startswith("file:")
        self._anchor_connection: sqlite3.Connection | None = None
        if requested_path == ":memory:":
            requested_path = f"file:dostino_mem_{id(self)}?mode=memory&cache=shared"
            self._uri = True
        self.path = requested_path
        if not self._uri and not self._is_memory:
            db_path = Path(self.path)
            if db_path.parent != Path('.'):
                db_path.parent.mkdir(parents=True, exist_ok=True)
        self._maintenance_lock = RLock()
        self._busy_timeout_ms = max(1000, int(os.getenv("DATABASE_BUSY_TIMEOUT_MS", "10000")))
        synchronous = str(os.getenv("DATABASE_SYNCHRONOUS", "FULL")).strip().upper()
        self._synchronous = synchronous if synchronous in {"OFF", "NORMAL", "FULL", "EXTRA"} else "FULL"
        if self._is_memory:
            self._anchor_connection = self._connect()
            self._anchor_connection.execute("PRAGMA journal_mode = MEMORY")
        else:
            with closing(self._connect()) as con:
                con.execute("PRAGMA journal_mode = WAL")
                con.execute("PRAGMA wal_autocheckpoint = 1000")
                con.execute("PRAGMA journal_size_limit = 67108864")

    def close(self) -> None:
        if self._anchor_connection is not None:
            self._anchor_connection.close()
            self._anchor_connection = None

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(
            self.path,
            timeout=self._busy_timeout_ms / 1000,
            check_same_thread=False,
            uri=self._uri,
            factory=DostinoConnection,
        )
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        con.execute(f"PRAGMA synchronous = {self._synchronous}")
        con.execute("PRAGMA temp_store = MEMORY")
        con.execute("PRAGMA cache_size = -16000")
        return con

    @staticmethod
    def _execute_script_no_commit(con: sqlite3.Connection, script: str) -> None:
        """Execute a SQL script without sqlite3.executescript's implicit COMMIT."""
        buffer: list[str] = []
        for line in str(script).splitlines():
            buffer.append(line)
            statement = "\n".join(buffer).strip()
            if statement and sqlite3.complete_statement(statement):
                con.execute(statement)
                buffer.clear()
        if "\n".join(buffer).strip():
            raise sqlite3.OperationalError("Incomplete SQL statement in migration script")

    @contextmanager
    def tx(self, *, immediate: bool = False):
        con = self._connect()
        try:
            if immediate:
                con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def init(self, admin_ids: Iterable[int]) -> None:
        with self._maintenance_lock, self.tx() as con:
            previous_schema_version = int(con.execute("PRAGMA user_version").fetchone()[0])
            if previous_schema_version > SCHEMA_VERSION:
                raise RuntimeError(f"Database schema {previous_schema_version} is newer than supported {SCHEMA_VERSION}")
            con.executescript(
                """
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS users (
                    tg_id INTEGER PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    is_admin INTEGER DEFAULT 0,
                    vip_until TEXT,
                    is_banned INTEGER DEFAULT 0,
                    trust_score INTEGER DEFAULT 50,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    last_active TEXT,
                    language TEXT DEFAULT 'fa',
                    language_selected INTEGER DEFAULT 0,
                    super_like_credits INTEGER DEFAULT 0,
                    gold_super_like_credits INTEGER DEFAULT 0,
                    deleted_at TEXT,
                    deletion_due_at TEXT,
                    purged_at TEXT
                );

                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL,
                    app_version TEXT NOT NULL,
                    notes TEXT
                );

                CREATE TABLE IF NOT EXISTS profiles (
                    user_id INTEGER PRIMARY KEY REFERENCES users(tg_id) ON DELETE CASCADE,
                    nickname TEXT,
                    age INTEGER,
                    gender TEXT,
                    looking_for TEXT,
                    city TEXT,
                    goal TEXT,
                    interests TEXT,
                    bio TEXT,
                    photo_file_id TEXT,
                    status TEXT DEFAULT 'draft',
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS profile_photo_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    file_id TEXT NOT NULL,
                    request_type TEXT DEFAULT 'profile',
                    status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    reviewed_by INTEGER,
                    reviewed_at TEXT,
                    result_note TEXT
                );

                CREATE TABLE IF NOT EXISTS user_filters (
                    user_id INTEGER PRIMARY KEY REFERENCES users(tg_id) ON DELETE CASCADE,
                    gender TEXT DEFAULT 'default',
                    city TEXT,
                    min_age INTEGER,
                    max_age INTEGER,
                    with_photo INTEGER DEFAULT 0,
                    online_only INTEGER DEFAULT 0,
                    updated_at TEXT
                );

                CREATE TABLE IF NOT EXISTS likes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    to_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    UNIQUE(from_user_id, to_user_id)
                );

                CREATE TABLE IF NOT EXISTS skips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    to_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    UNIQUE(from_user_id, to_user_id)
                );

                CREATE TABLE IF NOT EXISTS profile_views (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    viewer_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    viewed_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    UNIQUE(viewer_id, viewed_id)
                );

                CREATE TABLE IF NOT EXISTS matches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user1_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    user2_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    status TEXT DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    UNIQUE(user1_id, user2_id)
                );

                CREATE TABLE IF NOT EXISTS chats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    match_id INTEGER UNIQUE REFERENCES matches(id) ON DELETE CASCADE,
                    user1_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    user2_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    status TEXT DEFAULT 'active',
                    close_reason TEXT,
                    closed_at TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    sender_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    message_type TEXT DEFAULT 'text',
                    text TEXT,
                    file_id TEXT,
                    blocked_contact INTEGER DEFAULT 0,
                    original_message_id INTEGER,
                    client_message_id TEXT,
                    delivered_at TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_reads (
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    last_read_message_id INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS chat_user_settings (
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    archived INTEGER NOT NULL DEFAULT 0,
                    muted_until TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(chat_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS message_reactions (
                    message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    emoji TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY(message_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS chat_summaries (
                    chat_id INTEGER PRIMARY KEY REFERENCES chats(id) ON DELETE CASCADE,
                    last_message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
                    message_count INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reporter_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    reported_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    chat_id INTEGER,
                    reason TEXT,
                    details TEXT,
                    status TEXT DEFAULT 'open',
                    result TEXT,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    resolved_by INTEGER
                );

                CREATE TABLE IF NOT EXISTS super_likes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    to_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    message TEXT,
                    status TEXT DEFAULT 'sent',
                    UNIQUE(from_user_id, to_user_id)
                );

                CREATE TABLE IF NOT EXISTS user_behavior_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(tg_id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    target_user_id INTEGER,
                    meta TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS auth_exchanges (
                    init_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    user_agent_hash TEXT NOT NULL,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    exchange_count INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS rate_limits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    action TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    blocker_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    blocked_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    UNIQUE(blocker_id, blocked_id)
                );

                CREATE TABLE IF NOT EXISTS subscriptions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    plan TEXT,
                    starts_at TEXT NOT NULL,
                    ends_at TEXT NOT NULL,
                    source TEXT,
                    created_by INTEGER,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS vip_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    days INTEGER NOT NULL,
                    price_toman INTEGER NOT NULL,
                    price_usdt REAL DEFAULT 0,
                    price_trx REAL DEFAULT 0,
                    description TEXT,
                    product_type TEXT DEFAULT 'vip',
                    credit_amount INTEGER DEFAULT 0,
                    gold_credit_amount INTEGER DEFAULT 0,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS contact_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    from_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    to_user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    contact_type TEXT NOT NULL,
                    contact_value TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    responded_at TEXT
                );

                CREATE TABLE IF NOT EXISTS required_channels (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    chat_ref TEXT NOT NULL,
                    invite_link TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    verified_count INTEGER DEFAULT 0,
                    created_by INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS required_channel_joins (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    channel_id INTEGER NOT NULL REFERENCES required_channels(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    verified_at TEXT NOT NULL,
                    UNIQUE(channel_id, user_id)
                );

                CREATE TABLE IF NOT EXISTS discount_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    percent INTEGER NOT NULL,
                    assigned_user_id INTEGER REFERENCES users(tg_id) ON DELETE SET NULL,
                    status TEXT DEFAULT 'active',
                    reason TEXT,
                    created_by INTEGER,
                    created_at TEXT NOT NULL,
                    used_by INTEGER,
                    used_at TEXT,
                    reserved_at TEXT
                );

                CREATE TABLE IF NOT EXISTS crm_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER REFERENCES users(tg_id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    meta TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS marketing_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS automation_locks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    lock_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(user_id, lock_key)
                );

                CREATE TABLE IF NOT EXISTS payment_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chat_limit_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_by INTEGER,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS payment_receipts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    plan_id INTEGER REFERENCES vip_plans(id) ON DELETE SET NULL,
                    payment_method TEXT,
                    payment_network TEXT,
                    discount_code TEXT,
                    status TEXT DEFAULT 'pending',
                    receipt_file_id TEXT,
                    note TEXT,
                    created_at TEXT NOT NULL,
                    reviewed_by INTEGER,
                    reviewed_at TEXT,
                    fulfilled_at TEXT,
                    fulfillment_result TEXT,
                    result_note TEXT
                );

                CREATE TABLE IF NOT EXISTS purchase_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    receipt_id INTEGER NOT NULL UNIQUE REFERENCES payment_receipts(id) ON DELETE RESTRICT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE RESTRICT,
                    plan_id INTEGER REFERENCES vip_plans(id) ON DELETE SET NULL,
                    product_type TEXT NOT NULL,
                    quantity INTEGER DEFAULT 0,
                    starts_at TEXT,
                    ends_at TEXT,
                    result TEXT,
                    created_by INTEGER,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS support_ticket_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS support_tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    category_id INTEGER REFERENCES support_ticket_categories(id) ON DELETE SET NULL,
                    status TEXT DEFAULT 'open',
                    subject TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    closed_at TEXT,
                    closed_by INTEGER
                );

                CREATE TABLE IF NOT EXISTS support_ticket_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                    sender_id INTEGER NOT NULL,
                    sender_role TEXT NOT NULL,
                    message_type TEXT DEFAULT 'text',
                    text TEXT,
                    file_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS admin_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER NOT NULL,
                    action TEXT NOT NULL,
                    target_user_id INTEGER,
                    meta TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS admin_permissions (
                    admin_id INTEGER NOT NULL REFERENCES users(tg_id) ON DELETE CASCADE,
                    permission TEXT NOT NULL,
                    is_allowed INTEGER DEFAULT 1,
                    granted_by INTEGER,
                    granted_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(admin_id, permission)
                );

                CREATE TABLE IF NOT EXISTS admin_panel_settings (
                    panel_key TEXT PRIMARY KEY,
                    is_enabled INTEGER DEFAULT 1,
                    updated_by INTEGER,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS admin_chat_views (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER NOT NULL,
                    chat_id INTEGER NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_profiles_status ON profiles(status);
                CREATE INDEX IF NOT EXISTS idx_profile_photo_requests_status ON profile_photo_requests(status, created_at);
                CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
                CREATE INDEX IF NOT EXISTS idx_chats_users ON chats(user1_id, user2_id);
                CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
                CREATE INDEX IF NOT EXISTS idx_likes_to_user ON likes(to_user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_profile_views_viewer ON profile_views(viewer_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_profile_views_viewed ON profile_views(viewed_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_super_likes_to_user ON super_likes(to_user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_behavior_events ON user_behavior_events(event_type, created_at);
                CREATE INDEX IF NOT EXISTS idx_rate_limits_user_action ON rate_limits(user_id, action, created_at);
                CREATE INDEX IF NOT EXISTS idx_required_channel_joins ON required_channel_joins(channel_id, user_id);
                CREATE INDEX IF NOT EXISTS idx_discount_assigned ON discount_codes(assigned_user_id, status);
                CREATE INDEX IF NOT EXISTS idx_crm_events_user ON crm_events(user_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_support_tickets_status ON support_tickets(status, updated_at);
                CREATE INDEX IF NOT EXISTS idx_support_messages_ticket ON support_ticket_messages(ticket_id, id);
                CREATE INDEX IF NOT EXISTS idx_payment_receipts_status ON payment_receipts(status, created_at);
                CREATE INDEX IF NOT EXISTS idx_admin_permissions_admin ON admin_permissions(admin_id, is_allowed);
                CREATE INDEX IF NOT EXISTS idx_admin_panel_settings_enabled ON admin_panel_settings(is_enabled);
                """
            )

            self._execute_script_no_commit(con, """
                CREATE TRIGGER IF NOT EXISTS trg_messages_summary_insert
                AFTER INSERT ON messages
                BEGIN
                    INSERT INTO chat_summaries(chat_id,last_message_id,message_count,updated_at)
                    VALUES(NEW.chat_id,NEW.id,1,NEW.created_at)
                    ON CONFLICT(chat_id) DO UPDATE SET
                        last_message_id=NEW.id,
                        message_count=chat_summaries.message_count+1,
                        updated_at=NEW.created_at;
                END;
                CREATE TRIGGER IF NOT EXISTS trg_messages_summary_delete
                AFTER DELETE ON messages
                BEGIN
                    UPDATE chat_summaries
                    SET message_count=MAX(0,message_count-1),
                        last_message_id=(SELECT MAX(id) FROM messages WHERE chat_id=OLD.chat_id),
                        updated_at=CURRENT_TIMESTAMP
                    WHERE chat_id=OLD.chat_id;
                END;
            """)
            con.execute("""
                INSERT INTO chat_summaries(chat_id,last_message_id,message_count,updated_at)
                SELECT c.id, MAX(m.id), COUNT(m.id), COALESCE(MAX(m.created_at), c.created_at)
                FROM chats c LEFT JOIN messages m ON m.chat_id=c.id
                GROUP BY c.id
                ON CONFLICT(chat_id) DO UPDATE SET
                    last_message_id=excluded.last_message_id,
                    message_count=excluded.message_count,
                    updated_at=excluded.updated_at
            """)

            # Lightweight migrations for databases created by older versions.
            self._add_column_if_missing(con, "reports", "result", "TEXT")
            self._add_column_if_missing(con, "reports", "resolved_at", "TEXT")
            self._add_column_if_missing(con, "reports", "resolved_by", "INTEGER")
            self._add_column_if_missing(con, "reports", "details", "TEXT")
            self._add_column_if_missing(con, "vip_plans", "price_usdt", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "vip_plans", "price_trx", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "vip_plans", "product_type", "TEXT DEFAULT 'vip'")
            self._add_column_if_missing(con, "vip_plans", "credit_amount", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "vip_plans", "gold_credit_amount", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "discount_code", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "result_note", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "amount_toman", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "amount_usdt", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "amount_trx", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "final_toman", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "final_usdt", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "final_trx", "REAL DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "discount_percent", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "payment_receipts", "tx_hash", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "ticket_id", "INTEGER")
            self._add_column_if_missing(con, "support_tickets", "priority", "TEXT DEFAULT 'normal'")
            self._add_column_if_missing(con, "support_tickets", "assigned_admin_id", "INTEGER")
            self._add_column_if_missing(con, "support_tickets", "internal_note", "TEXT")
            self._add_column_if_missing(con, "support_tickets", "last_admin_response_at", "TEXT")
            self._add_column_if_missing(con, "support_tickets", "last_user_response_at", "TEXT")
            self._add_column_if_missing(con, "required_channels", "campaign_code", "TEXT")
            self._add_column_if_missing(con, "required_channels", "click_count", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "users", "rules_version", "TEXT")
            self._add_column_if_missing(con, "users", "rules_accepted_at", "TEXT")
            self._add_column_if_missing(con, "users", "language", "TEXT DEFAULT 'fa'")
            self._add_column_if_missing(con, "users", "language_selected", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "users", "super_like_credits", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "users", "gold_super_like_credits", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "users", "public_id", "TEXT")
            self._add_column_if_missing(con, "users", "ban_until", "TEXT")
            self._add_column_if_missing(con, "users", "deleted_at", "TEXT")
            self._add_column_if_missing(con, "users", "deletion_due_at", "TEXT")
            self._add_column_if_missing(con, "users", "purged_at", "TEXT")
            self._add_column_if_missing(con, "profiles", "status_before_disabled", "TEXT")
            self._add_column_if_missing(con, "profiles", "intro_type", "TEXT")
            self._add_column_if_missing(con, "profiles", "intro_file_id", "TEXT")
            self._add_column_if_missing(con, "profiles", "boost_until", "TEXT")
            self._add_column_if_missing(con, "skips", "revisit_after", "TEXT")
            self._add_column_if_missing(con, "skips", "permanent", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "reports", "reviewed_trust_delta", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "messages", "media_scan_status", "TEXT")
            self._add_column_if_missing(con, "messages", "media_scan_reason", "TEXT")
            self._add_column_if_missing(con, "messages", "media_sha256", "TEXT")
            self._add_column_if_missing(con, "messages", "media_bytes", "INTEGER DEFAULT 0")
            self._add_column_if_missing(con, "messages", "client_message_id", "TEXT")
            self._add_column_if_missing(con, "messages", "delivered_at", "TEXT")
            self._add_column_if_missing(con, "chats", "close_reason", "TEXT")
            self._add_column_if_missing(con, "chats", "closed_at", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "payment_network", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "fulfilled_at", "TEXT")
            self._add_column_if_missing(con, "payment_receipts", "fulfillment_result", "TEXT")
            self._add_column_if_missing(con, "discount_codes", "reserved_at", "TEXT")
            self._add_column_if_missing(con, "support_ticket_categories", "title_fa", "TEXT")
            self._add_column_if_missing(con, "support_ticket_categories", "title_en", "TEXT")
            self._add_column_if_missing(con, "vip_plans", "title_fa", "TEXT")
            self._add_column_if_missing(con, "vip_plans", "title_en", "TEXT")
            self._add_column_if_missing(con, "vip_plans", "description_fa", "TEXT")
            self._add_column_if_missing(con, "vip_plans", "description_en", "TEXT")

            # Existing duplicate open reports are collapsed before the partial unique index is created.
            con.execute(
                """
                DELETE FROM reports
                WHERE status='open' AND id NOT IN (
                    SELECT MIN(id) FROM reports
                    WHERE status='open'
                    GROUP BY reporter_id, reported_id, IFNULL(chat_id, 0)
                )
                """
            )
            con.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_unique_open "
                "ON reports(reporter_id, reported_id, IFNULL(chat_id,0)) WHERE status='open'"
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_skips_revisit ON skips(from_user_id, permanent, revisit_after)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_profiles_boost ON profiles(boost_until)")

            con.execute("CREATE INDEX IF NOT EXISTS idx_support_tickets_priority ON support_tickets(priority, updated_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_payment_receipts_user ON payment_receipts(user_id, created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_messages_sender_created ON messages(sender_id, created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_messages_chat_sender ON messages(chat_id, sender_id, id)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_chat_user_settings_user ON chat_user_settings(user_id, archived, chat_id DESC)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_message_reactions_message ON message_reactions(message_id)")
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_client_id ON messages(chat_id, sender_id, client_message_id) WHERE client_message_id IS NOT NULL AND client_message_id<>''")
            con.execute("UPDATE payment_receipts SET payment_network=COALESCE(NULLIF(payment_network,''), payment_method) WHERE tx_hash IS NOT NULL AND TRIM(tx_hash)<>''")
            con.execute("""
                UPDATE payment_receipts
                SET result_note=TRIM(COALESCE(result_note,'') || '; legacy duplicate transaction hash removed'), tx_hash=NULL
                WHERE tx_hash IS NOT NULL AND TRIM(tx_hash)<>'' AND id NOT IN (
                    SELECT MIN(id) FROM payment_receipts
                    WHERE tx_hash IS NOT NULL AND TRIM(tx_hash)<>''
                    GROUP BY COALESCE(NULLIF(payment_network,''), payment_method), LOWER(TRIM(tx_hash))
                )
            """)
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_receipts_tx_unique ON payment_receipts(payment_network, tx_hash) WHERE tx_hash IS NOT NULL AND TRIM(tx_hash)<>''")
            con.execute("CREATE INDEX IF NOT EXISTS idx_purchase_ledger_user ON purchase_ledger(user_id, created_at DESC)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_admin_chat_views_recent ON admin_chat_views(admin_id, chat_id, created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_users_last_active ON users(last_active)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_auth_exchanges_last_seen ON auth_exchanges(last_seen)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_rate_limits_created ON rate_limits(created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_rate_limits_user_action_created ON rate_limits(user_id, action, created_at)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_likes_from_id ON likes(from_user_id, id DESC)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_likes_to_id ON likes(to_user_id, id DESC)")
            # Repair legacy rows that violate invariants now enforced by triggers.
            con.execute("DELETE FROM likes WHERE from_user_id=to_user_id")
            con.execute("DELETE FROM skips WHERE from_user_id=to_user_id")
            con.execute("DELETE FROM blocks WHERE blocker_id=blocked_id")
            con.execute("DELETE FROM super_likes WHERE from_user_id=to_user_id")
            con.execute("DELETE FROM matches WHERE user1_id=user2_id")
            con.execute(
                "UPDATE chats SET match_id=NULL,status='closed',close_reason='integrity_repair',closed_at=? "
                "WHERE match_id IS NOT NULL AND NOT EXISTS ("
                "SELECT 1 FROM matches m WHERE m.id=chats.match_id "
                "AND ((m.user1_id=chats.user1_id AND m.user2_id=chats.user2_id) "
                "OR (m.user1_id=chats.user2_id AND m.user2_id=chats.user1_id)))",
                (now_iso(),),
            )
            con.execute(
                "DELETE FROM messages WHERE NOT EXISTS (SELECT 1 FROM chats c WHERE c.id=messages.chat_id "
                "AND messages.sender_id IN (c.user1_id,c.user2_id))"
            )
            con.execute(
                "UPDATE messages SET original_message_id=NULL WHERE original_message_id IS NOT NULL "
                "AND NOT EXISTS (SELECT 1 FROM messages om WHERE om.id=messages.original_message_id AND om.chat_id=messages.chat_id)"
            )
            con.execute(
                "DELETE FROM chat_reads WHERE NOT EXISTS (SELECT 1 FROM chats c WHERE c.id=chat_reads.chat_id "
                "AND chat_reads.user_id IN (c.user1_id,c.user2_id))"
            )
            con.execute(
                "DELETE FROM chat_user_settings WHERE NOT EXISTS (SELECT 1 FROM chats c WHERE c.id=chat_user_settings.chat_id "
                "AND chat_user_settings.user_id IN (c.user1_id,c.user2_id))"
            )
            con.execute(
                "DELETE FROM message_reactions WHERE NOT EXISTS (SELECT 1 FROM messages m JOIN chats c ON c.id=m.chat_id "
                "WHERE m.id=message_reactions.message_id AND message_reactions.user_id IN (c.user1_id,c.user2_id))"
            )
            con.execute(
                "UPDATE reports SET chat_id=NULL WHERE chat_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM chats c "
                "WHERE c.id=reports.chat_id AND reports.reporter_id IN (c.user1_id,c.user2_id) "
                "AND reports.reported_id IN (c.user1_id,c.user2_id))"
            )
            con.execute(
                "UPDATE payment_receipts SET ticket_id=NULL WHERE ticket_id IS NOT NULL AND NOT EXISTS ("
                "SELECT 1 FROM support_tickets st WHERE st.id=payment_receipts.ticket_id AND st.user_id=payment_receipts.user_id)"
            )
            self._execute_script_no_commit(con, """
                DROP TRIGGER IF EXISTS trg_reports_chat_guard_insert;
                DROP TRIGGER IF EXISTS trg_reports_chat_guard_update;
                DROP TRIGGER IF EXISTS trg_receipt_ticket_guard_insert;
                DROP TRIGGER IF EXISTS trg_ticket_message_sender_guard_insert;
                DROP TRIGGER IF EXISTS trg_no_self_like;
                DROP TRIGGER IF EXISTS trg_no_self_skip;
                DROP TRIGGER IF EXISTS trg_no_self_block;
                DROP TRIGGER IF EXISTS trg_no_self_super_like;
                DROP TRIGGER IF EXISTS trg_match_pair_guard;
                DROP TRIGGER IF EXISTS trg_chat_pair_guard;
                DROP TRIGGER IF EXISTS trg_message_participant_guard;
                DROP TRIGGER IF EXISTS trg_message_reply_guard;
                DROP TRIGGER IF EXISTS trg_chat_read_guard;
                DROP TRIGGER IF EXISTS trg_chat_settings_guard;
                DROP TRIGGER IF EXISTS trg_reaction_participant_guard;

                CREATE TRIGGER trg_no_self_like BEFORE INSERT ON likes
                WHEN NEW.from_user_id=NEW.to_user_id BEGIN SELECT RAISE(ABORT,'self_like_forbidden'); END;
                CREATE TRIGGER trg_no_self_skip BEFORE INSERT ON skips
                WHEN NEW.from_user_id=NEW.to_user_id BEGIN SELECT RAISE(ABORT,'self_skip_forbidden'); END;
                CREATE TRIGGER trg_no_self_block BEFORE INSERT ON blocks
                WHEN NEW.blocker_id=NEW.blocked_id BEGIN SELECT RAISE(ABORT,'self_block_forbidden'); END;
                CREATE TRIGGER trg_no_self_super_like BEFORE INSERT ON super_likes
                WHEN NEW.from_user_id=NEW.to_user_id BEGIN SELECT RAISE(ABORT,'self_super_like_forbidden'); END;
                CREATE TRIGGER trg_match_pair_guard BEFORE INSERT ON matches
                WHEN NEW.user1_id>=NEW.user2_id BEGIN SELECT RAISE(ABORT,'invalid_match_pair'); END;
                CREATE TRIGGER trg_chat_pair_guard BEFORE INSERT ON chats
                BEGIN
                    SELECT CASE WHEN NEW.user1_id=NEW.user2_id THEN RAISE(ABORT,'invalid_chat_pair') END;
                    SELECT CASE WHEN NEW.match_id IS NOT NULL AND NOT EXISTS(
                        SELECT 1 FROM matches m WHERE m.id=NEW.match_id
                        AND ((m.user1_id=NEW.user1_id AND m.user2_id=NEW.user2_id)
                          OR (m.user1_id=NEW.user2_id AND m.user2_id=NEW.user1_id))
                    ) THEN RAISE(ABORT,'chat_match_mismatch') END;
                END;
                CREATE TRIGGER trg_message_participant_guard BEFORE INSERT ON messages
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chats c WHERE c.id=NEW.chat_id
                        AND NEW.sender_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'message_sender_not_participant') END;
                END;
                CREATE TRIGGER trg_message_reply_guard BEFORE INSERT ON messages
                WHEN NEW.original_message_id IS NOT NULL BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM messages m WHERE m.id=NEW.original_message_id AND m.chat_id=NEW.chat_id)
                        THEN RAISE(ABORT,'reply_message_mismatch') END;
                END;
                CREATE TRIGGER trg_chat_read_guard BEFORE INSERT ON chat_reads
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chats c WHERE c.id=NEW.chat_id
                        AND NEW.user_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'chat_read_not_participant') END;
                END;
                CREATE TRIGGER trg_chat_settings_guard BEFORE INSERT ON chat_user_settings
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chats c WHERE c.id=NEW.chat_id
                        AND NEW.user_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'chat_setting_not_participant') END;
                END;
                CREATE TRIGGER trg_reaction_participant_guard BEFORE INSERT ON message_reactions
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM messages m JOIN chats c ON c.id=m.chat_id
                        WHERE m.id=NEW.message_id AND NEW.user_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'reaction_not_participant') END;
                END;
                CREATE TRIGGER trg_reports_chat_guard_insert BEFORE INSERT ON reports WHEN NEW.chat_id IS NOT NULL
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chats c WHERE c.id=NEW.chat_id
                        AND NEW.reporter_id IN (c.user1_id,c.user2_id) AND NEW.reported_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'invalid_report_chat') END;
                END;
                CREATE TRIGGER trg_reports_chat_guard_update BEFORE UPDATE OF chat_id ON reports WHEN NEW.chat_id IS NOT NULL
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM chats c WHERE c.id=NEW.chat_id
                        AND NEW.reporter_id IN (c.user1_id,c.user2_id) AND NEW.reported_id IN (c.user1_id,c.user2_id))
                        THEN RAISE(ABORT,'invalid_report_chat') END;
                END;
                CREATE TRIGGER trg_receipt_ticket_guard_insert BEFORE INSERT ON payment_receipts WHEN NEW.ticket_id IS NOT NULL
                BEGIN
                    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM support_tickets st WHERE st.id=NEW.ticket_id AND st.user_id=NEW.user_id)
                        THEN RAISE(ABORT,'invalid_receipt_ticket') END;
                END;
                CREATE TRIGGER trg_ticket_message_sender_guard_insert BEFORE INSERT ON support_ticket_messages
                BEGIN
                    SELECT CASE WHEN NEW.sender_role='user' AND NOT EXISTS(SELECT 1 FROM support_tickets st
                        WHERE st.id=NEW.ticket_id AND st.user_id=NEW.sender_id)
                        THEN RAISE(ABORT,'invalid_ticket_user_sender') END;
                    SELECT CASE WHEN NEW.sender_role!='user' AND NOT EXISTS(SELECT 1 FROM users u
                        WHERE u.tg_id=NEW.sender_id AND u.is_admin=1)
                        THEN RAISE(ABORT,'invalid_ticket_admin_sender') END;
                END;
            """)
            con.execute(f"PRAGMA application_id = {DATABASE_APPLICATION_ID}")
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            con.execute(
                "INSERT INTO schema_migrations(version,applied_at,app_version,notes) VALUES(?,?,?,?) "
                "ON CONFLICT(version) DO NOTHING",
                (SCHEMA_VERSION, now_iso(), APP_VERSION, "database reliability hardening"),
            )
            for existing_user in con.execute("SELECT tg_id FROM users WHERE public_id IS NULL OR public_id='' ").fetchall():
                con.execute("UPDATE users SET public_id=? WHERE tg_id=?", (make_public_id(int(existing_user["tg_id"])), int(existing_user["tg_id"])))
            con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_public_id ON users(public_id)")

            default_payment = {
                "card_number": "6037-XXXX-XXXX-XXXX",
                "card_holder": "نام صاحب کارت",
                "usdt_trc20_wallet": "YOUR_USDT_TRC20_WALLET_ADDRESS",
                "trx_wallet": "YOUR_TRX_WALLET_ADDRESS",
                "payment_note": "بعد از پرداخت، عکس رسید یا هش تراکنش را داخل تیکت پشتیبانی ارسال کنید.",
                "card_enabled": "1",
                "usdt_trc20_enabled": "0",
                "trx_enabled": "0",
            }
            for key, value in default_payment.items():
                con.execute(
                    "INSERT INTO payment_settings(key, value, updated_at) VALUES(?,?,?) ON CONFLICT(key) DO NOTHING",
                    (key, value, now_iso()),
                )

            default_chat_limits = {
                "contact_info": "1",
                # Photo messages are allowed by default in v3.4, but every image
                # must pass the fail-closed QR/contact scanner before storage.
                "photo": "0",
                "video": "1",
                "voice": "1",
                "audio": "1",
                "document": "1",
                "sticker": "1",
                "gif": "1",
                "location": "1",
                "contact_card": "1",
                "video_note": "1",
                "per_chat_message_limit": "15",
            }
            for key, value in default_chat_limits.items():
                con.execute(
                    "INSERT INTO chat_limit_settings(key, value, updated_at) VALUES(?,?,?) ON CONFLICT(key) DO NOTHING",
                    (key, value, now_iso()),
                )
            # v3.3 shipped with photos disabled by default. The v3.4 security
            # scanner makes photo chat safe enough to enable by default. Apply
            # this one-time migration for existing databases; admins can still
            # disable photo messages afterwards from the control panel.
            if previous_schema_version < 34:
                con.execute(
                    "UPDATE chat_limit_settings SET value='0', updated_at=? WHERE key='photo'",
                    (now_iso(),),
                )

            default_categories = ["پرداخت و VIP", "مشکل فنی", "گزارش کاربر", "حذف حساب", "سایر موارد"]
            for title in default_categories:
                con.execute(
                    "INSERT INTO support_ticket_categories(title, is_active, created_at) SELECT ?,1,? WHERE NOT EXISTS (SELECT 1 FROM support_ticket_categories WHERE title=?)",
                    (title, now_iso(), title),
                )
            category_translations = {
                "پرداخت و VIP": "Payment & VIP",
                "مشکل فنی": "Technical issue",
                "گزارش کاربر": "Report a user",
                "حذف حساب": "Delete account",
                "سایر موارد": "Other",
            }
            for fa_title, en_title in category_translations.items():
                con.execute(
                    "UPDATE support_ticket_categories SET title_fa=COALESCE(NULLIF(title_fa,''),?), title_en=COALESCE(NULLIF(title_en,''),?) WHERE title=?",
                    (fa_title, en_title, fa_title),
                )

            default_marketing = {
                "inactive_days": "7",
                "inactive_discount_percent": "10",
                "like_reward_threshold": "20",
                "like_reward_percent": "10",
                "auto_like_reward_enabled": "1",
                "auto_inactive_enabled": "0",
                "vip_expiry_days": "3",
                "vip_expiry_discount_percent": "10",
                "chat_retention_days": "0",
                "free_daily_super_likes": "1",
                "vip_daily_super_likes": "5",
                "super_like_trust_bonus": "3",
                "free_daily_gold_super_likes": "0",
                "vip_daily_gold_super_likes": "1",
                "gold_super_like_normal_credit_cost": "3",
            }
            for key, value in default_marketing.items():
                con.execute(
                    "INSERT INTO marketing_settings(key, value, updated_at) VALUES(?,?,?) ON CONFLICT(key) DO NOTHING",
                    (key, value, now_iso()),
                )
            # v3.2 keeps full chat history by default. Existing untouched 60-day defaults are migrated to unlimited.
            con.execute("UPDATE marketing_settings SET value='0', updated_at=? WHERE key='chat_retention_days' AND value='60'", (now_iso(),))

            existing_plans = con.execute("SELECT COUNT(*) AS c FROM vip_plans").fetchone()["c"]
            if not existing_plans:
                default_plans = [
                    ("VIP یک‌روزه", 1, 29000, 1.0, 10.0, "تست امکانات VIP برای ۲۴ ساعت"),
                    ("VIP هفتگی", 7, 129000, 3.0, 30.0, "اشتراک ویژه هفت‌روزه"),
                    ("VIP ماهانه", 30, 349000, 8.0, 80.0, "اشتراک ویژه سی‌روزه"),
                    ("بوست ۲۴ ساعته", 1, 49000, 1.5, 15.0, "نمایش بالاتر پروفایل برای ۲۴ ساعت"),
                ]
                for title, days, price, price_usdt, price_trx, description in default_plans:
                    product_type = "boost" if "بوست" in title else "vip"
                    con.execute(
                        "INSERT INTO vip_plans(title, days, price_toman, price_usdt, price_trx, description, product_type, is_active, created_at, updated_at) VALUES(?,?,?,?,?,?,?,1,?,?)",
                        (title, days, price, price_usdt, price_trx, description, product_type, now_iso(), now_iso()),
                    )

            # Monetization products for Super Likes. Existing databases get them automatically if missing.
            super_like_products = [
                ("پک ۵ سوپرلایک", 0, 99000, 2.5, 25.0, "۵ سوپرلایک اضافه برای استفاده فراتر از محدودیت روزانه", "super_like_pack", 5, 0),
                ("پک ۱۵ سوپرلایک", 0, 249000, 6.0, 60.0, "۱۵ سوپرلایک اضافه؛ مناسب کاربران فعال", "super_like_pack", 15, 0),
                ("پک ۳ سوپرلایک طلایی", 0, 149000, 4.0, 40.0, "۳ سوپرلایک طلایی با اعلان ویژه و اولویت بیشتر", "gold_super_like_pack", 0, 3),
            ]
            for title, days, price, price_usdt, price_trx, description, product_type, credit_amount, gold_credit_amount in super_like_products:
                con.execute(
                    """
                    INSERT INTO vip_plans(title, days, price_toman, price_usdt, price_trx, description, product_type, credit_amount, gold_credit_amount, is_active, created_at, updated_at)
                    SELECT ?,?,?,?,?,?,?,?,?,1,?,?
                    WHERE NOT EXISTS (SELECT 1 FROM vip_plans WHERE title=?)
                    """,
                    (title, days, price, price_usdt, price_trx, description, product_type, credit_amount, gold_credit_amount, now_iso(), now_iso(), title),
                )

            plan_i18n = {
                "VIP یک‌روزه": ("One-day VIP", "تست امکانات VIP برای ۲۴ ساعت", "Try VIP features for 24 hours"),
                "VIP هفتگی": ("Weekly VIP", "اشتراک ویژه هفت‌روزه", "Seven-day premium membership"),
                "VIP ماهانه": ("Monthly VIP", "اشتراک ویژه سی‌روزه", "Thirty-day premium membership"),
                "بوست ۲۴ ساعته": ("24-hour Boost", "نمایش بالاتر پروفایل برای ۲۴ ساعت", "Higher profile visibility for 24 hours"),
                "پک ۵ سوپرلایک": ("5 Super Likes", "۵ سوپرلایک اضافه برای استفاده فراتر از محدودیت روزانه", "5 extra Super Likes beyond the daily allowance"),
                "پک ۱۵ سوپرلایک": ("15 Super Likes", "۱۵ سوپرلایک اضافه؛ مناسب کاربران فعال", "15 extra Super Likes for active users"),
                "پک ۳ سوپرلایک طلایی": ("3 Gold Super Likes", "۳ سوپرلایک طلایی با اعلان ویژه و اولویت بیشتر", "3 Gold Super Likes with special priority"),
            }
            for fa_title, (en_title, fa_description, en_description) in plan_i18n.items():
                con.execute(
                    """
                    UPDATE vip_plans
                    SET title_fa=COALESCE(NULLIF(title_fa,''),?),
                        title_en=COALESCE(NULLIF(title_en,''),?),
                        description_fa=COALESCE(NULLIF(description_fa,''),?),
                        description_en=COALESCE(NULLIF(description_en,''),?)
                    WHERE title=?
                    """,
                    (fa_title, en_title, fa_description, en_description, fa_title),
                )

            # Correct legacy Boost rows that were created as VIP products.
            con.execute("UPDATE vip_plans SET product_type='boost' WHERE (title='بوست ۲۴ ساعته' OR LOWER(COALESCE(title_en,'')) LIKE '%boost%') AND COALESCE(product_type,'vip')='vip'")

            # Environment owners are authoritative. Delegated admins stay in the DB,
            # but stale environment-owned rows are explicitly demoted.
            owner_ids = {int(item) for item in admin_ids}
            if owner_ids:
                placeholders = ','.join('?' for _ in owner_ids)
                con.execute(f"UPDATE users SET is_admin=0 WHERE is_admin=1 AND tg_id NOT IN ({placeholders}) AND tg_id NOT IN (SELECT admin_id FROM admin_permissions WHERE is_allowed=1)", tuple(owner_ids))
            for admin_id in owner_ids:
                con.execute(
                    "INSERT INTO users(tg_id, public_id, is_admin, created_at, last_active) VALUES(?,?,1,?,?) "
                    "ON CONFLICT(tg_id) DO UPDATE SET is_admin=1, public_id=COALESCE(NULLIF(users.public_id,''),excluded.public_id)",
                    (admin_id, make_public_id(admin_id), now_iso(), now_iso()),
                )

    def _add_column_if_missing(self, con: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
        columns = {row["name"] for row in con.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in columns:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def upsert_user(self, tg_id: int, username: str | None, first_name: str | None) -> sqlite3.Row:
        public_id = make_public_id(tg_id)
        with self.tx() as con:
            con.execute(
                "INSERT INTO users(tg_id, public_id, username, first_name, created_at, last_active) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET public_id=COALESCE(NULLIF(users.public_id,''),excluded.public_id), username=excluded.username, first_name=excluded.first_name, last_active=excluded.last_active WHERE users.purged_at IS NULL",
                (tg_id, public_id, username, first_name, now_iso(), now_iso()),
            )
            return con.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()

    def get_user(self, tg_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute("SELECT * FROM users WHERE tg_id=?", (tg_id,)).fetchone()

    def public_id_for_user(self, tg_id: int) -> str:
        row = self.get_user(tg_id)
        if row and row["public_id"]:
            return str(row["public_id"])
        return make_public_id(tg_id)

    def resolve_public_id(self, value: str | int) -> int | None:
        raw = str(value or "").strip().upper()
        if not raw:
            return None
        with self.tx() as con:
            row = con.execute("SELECT tg_id FROM users WHERE UPPER(public_id)=?", (raw,)).fetchone()
            return int(row["tg_id"]) if row else None

    def get_user_language(self, tg_id: int) -> str:
        row = self.get_user(tg_id)
        lang = str(row["language"] or "fa") if row and "language" in row.keys() else "fa"
        return "en" if lang == "en" else "fa"

    def has_selected_language(self, tg_id: int) -> bool:
        row = self.get_user(tg_id)
        if not row:
            return False
        keys = set(row.keys())
        return bool(row["language_selected"]) if "language_selected" in keys else False

    def set_user_language(self, tg_id: int, language: str) -> None:
        lang = "en" if str(language).lower().startswith("en") else "fa"
        with self.tx() as con:
            con.execute("UPDATE users SET language=?, language_selected=1 WHERE tg_id=?", (lang, tg_id))


    def is_admin(self, tg_id: int) -> bool:
        row = self.get_user(tg_id)
        return bool(row and row["is_admin"])

    def add_admin(self, actor_id: int, target_id: int, permissions: Iterable[str] | None = None) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO users(tg_id, is_admin, created_at, last_active) VALUES(?,1,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET is_admin=1",
                (target_id, now_iso(), now_iso()),
            )
            for perm in permissions or []:
                con.execute(
                    "INSERT INTO admin_permissions(admin_id, permission, is_allowed, granted_by, granted_at, updated_at) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(admin_id, permission) DO UPDATE SET is_allowed=1, granted_by=excluded.granted_by, updated_at=excluded.updated_at",
                    (target_id, str(perm), 1, actor_id, now_iso(), now_iso()),
                )
            self._log_admin(con, actor_id, "add_admin", target_id, "permissions=" + ",".join([str(p) for p in (permissions or [])]))

    def remove_admin(self, actor_id: int, target_id: int) -> None:
        with self.tx() as con:
            con.execute("UPDATE users SET is_admin=0 WHERE tg_id=?", (target_id,))
            con.execute("DELETE FROM admin_permissions WHERE admin_id=?", (target_id,))
            self._log_admin(con, actor_id, "remove_admin", target_id, None)

    def set_admin_permission(self, actor_id: int, target_id: int, permission: str, allowed: bool) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO users(tg_id, is_admin, created_at, last_active) VALUES(?,1,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET is_admin=1",
                (target_id, now_iso(), now_iso()),
            )
            con.execute(
                "INSERT INTO admin_permissions(admin_id, permission, is_allowed, granted_by, granted_at, updated_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(admin_id, permission) DO UPDATE SET is_allowed=excluded.is_allowed, granted_by=excluded.granted_by, updated_at=excluded.updated_at",
                (target_id, permission, 1 if allowed else 0, actor_id, now_iso(), now_iso()),
            )
            self._log_admin(con, actor_id, "set_admin_permission", target_id, f"{permission}={'1' if allowed else '0'}")

    def grant_all_admin_permissions(self, actor_id: int, target_id: int, permissions: Iterable[str]) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO users(tg_id, is_admin, created_at, last_active) VALUES(?,1,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET is_admin=1",
                (target_id, now_iso(), now_iso()),
            )
            for permission in permissions:
                con.execute(
                    "INSERT INTO admin_permissions(admin_id, permission, is_allowed, granted_by, granted_at, updated_at) VALUES(?,?,?,?,?,?) "
                    "ON CONFLICT(admin_id, permission) DO UPDATE SET is_allowed=1, granted_by=excluded.granted_by, updated_at=excluded.updated_at",
                    (target_id, permission, 1, actor_id, now_iso(), now_iso()),
                )
            self._log_admin(con, actor_id, "grant_all_admin_permissions", target_id, ",".join([str(p) for p in permissions]))

    def revoke_all_admin_permissions(self, actor_id: int, target_id: int) -> None:
        with self.tx() as con:
            con.execute("UPDATE admin_permissions SET is_allowed=0, granted_by=?, updated_at=? WHERE admin_id=?", (actor_id, now_iso(), target_id))
            self._log_admin(con, actor_id, "revoke_all_admin_permissions", target_id, None)

    def admin_permissions(self, tg_id: int) -> set[str]:
        with self.tx() as con:
            return {str(r["permission"]) for r in con.execute("SELECT permission FROM admin_permissions WHERE admin_id=? AND is_allowed=1", (tg_id,)).fetchall()}

    def has_admin_permission(self, tg_id: int, permission: str) -> bool:
        with self.tx() as con:
            row = con.execute("SELECT 1 FROM admin_permissions WHERE admin_id=? AND permission=? AND is_allowed=1", (tg_id, permission)).fetchone()
            return bool(row)

    def admins_with_permission(self, permission: str) -> list[int]:
        with self.tx() as con:
            return [int(r["tg_id"]) for r in con.execute(
                """
                SELECT u.tg_id
                FROM users u
                JOIN admin_permissions p ON p.admin_id=u.tg_id
                WHERE u.is_admin=1 AND p.permission=? AND p.is_allowed=1
                """,
                (permission,),
            ).fetchall()]

    def list_admins(self, owner_ids: Iterable[int] | None = None) -> list[dict[str, Any]]:
        owners = {int(x) for x in (owner_ids or [])}
        with self.tx() as con:
            rows = con.execute(
                """
                SELECT u.tg_id, u.username, u.first_name, u.is_admin, u.created_at, u.last_active,
                       GROUP_CONCAT(CASE WHEN p.is_allowed=1 THEN p.permission END) AS permissions
                FROM users u
                LEFT JOIN admin_permissions p ON p.admin_id=u.tg_id
                WHERE u.is_admin=1 OR u.tg_id IN (%s)
                GROUP BY u.tg_id
                ORDER BY u.tg_id ASC
                """ % (",".join(["?"] * len(owners)) if owners else "NULL"),
                tuple(owners),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for r in rows:
                result.append({
                    "tg_id": int(r["tg_id"]),
                    "username": r["username"],
                    "first_name": r["first_name"],
                    "is_admin": bool(r["is_admin"]),
                    "is_owner": int(r["tg_id"]) in owners,
                    "created_at": r["created_at"],
                    "last_active": r["last_active"],
                    "permissions": set((r["permissions"] or "").split(",")) if r["permissions"] else set(),
                })
            # Owners may not exist in users table if init has not run; add a safe placeholder.
            known = {a["tg_id"] for a in result}
            for oid in owners - known:
                result.append({"tg_id": oid, "username": None, "first_name": None, "is_admin": True, "is_owner": True, "created_at": None, "last_active": None, "permissions": set()})
            return result

    def get_admin_detail(self, target_id: int, owner_ids: Iterable[int] | None = None) -> dict[str, Any] | None:
        owners = {int(x) for x in (owner_ids or [])}
        row = self.get_user(target_id)
        if not row and target_id not in owners:
            return None
        perms = self.admin_permissions(target_id)
        return {
            "tg_id": target_id,
            "username": row["username"] if row else None,
            "first_name": row["first_name"] if row else None,
            "is_admin": bool(row["is_admin"]) if row else target_id in owners,
            "is_owner": target_id in owners,
            "permissions": perms,
            "created_at": row["created_at"] if row else None,
            "last_active": row["last_active"] if row else None,
        }

    def recent_admin_access_logs(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT * FROM admin_logs
                WHERE action IN ('add_admin','remove_admin','set_admin_permission','grant_all_admin_permissions','revoke_all_admin_permissions')
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def ensure_admin_panel_settings(self, panel_keys: Iterable[str]) -> None:
        now = now_iso()
        with self.tx() as con:
            for key in panel_keys:
                con.execute(
                    "INSERT INTO admin_panel_settings(panel_key, is_enabled, updated_by, updated_at) VALUES(?,?,?,?) ON CONFLICT(panel_key) DO NOTHING",
                    (str(key), 1, None, now),
                )

    def admin_panel_settings(self) -> dict[str, bool]:
        with self.tx() as con:
            rows = con.execute("SELECT panel_key, is_enabled FROM admin_panel_settings").fetchall()
            return {str(r["panel_key"]): bool(r["is_enabled"]) for r in rows}

    def enabled_admin_panel_keys(self) -> set[str]:
        return {k for k, enabled in self.admin_panel_settings().items() if enabled}

    def is_admin_panel_enabled(self, panel_key: str) -> bool:
        if panel_key == "panels":
            return True
        with self.tx() as con:
            row = con.execute("SELECT is_enabled FROM admin_panel_settings WHERE panel_key=?", (panel_key,)).fetchone()
            return True if row is None else bool(row["is_enabled"])

    def set_admin_panel_enabled(self, admin_id: int, panel_key: str, enabled: bool) -> None:
        if panel_key == "panels":
            raise ValueError("پنل مدیریت پنل‌ها برای جلوگیری از قفل شدن ربات قابل غیرفعال‌سازی نیست.")
        with self.tx() as con:
            con.execute(
                "INSERT INTO admin_panel_settings(panel_key, is_enabled, updated_by, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(panel_key) DO UPDATE SET is_enabled=excluded.is_enabled, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (panel_key, 1 if enabled else 0, admin_id, now_iso()),
            )
            self._log_admin(con, admin_id, "set_admin_panel_enabled", None, f"{panel_key}={'1' if enabled else '0'}")

    def is_vip(self, tg_id: int) -> bool:
        row = self.get_user(tg_id)
        if not row or not row["vip_until"]:
            return False
        try:
            return datetime.fromisoformat(row["vip_until"]) > datetime.now(UTC)
        except ValueError:
            return False

    def set_vip(self, admin_id: int, user_id: int, days: int, plan_name: str | None = None) -> str:
        with self.tx() as con:
            user = con.execute("SELECT tg_id, vip_until FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not user:
                raise ValueError("این کاربر در دیتابیس وجود ندارد. اول باید /start زده باشد.")
            current_until = None
            if user["vip_until"]:
                try:
                    current_until = datetime.fromisoformat(user["vip_until"])
                except ValueError:
                    current_until = None
            base = max(current_until, datetime.now(UTC)) if current_until else datetime.now(UTC)
            until = (base + timedelta(days=days)).replace(microsecond=0).isoformat()
            plan_label = plan_name or f"manual_{days}_days"
            con.execute("UPDATE users SET vip_until=? WHERE tg_id=?", (until, user_id))
            con.execute(
                "INSERT INTO subscriptions(user_id, plan, starts_at, ends_at, source, created_by, created_at) VALUES(?,?,?,?,?,?,?)",
                (user_id, plan_label, now_iso(), until, "admin", admin_id, now_iso()),
            )
            self._log_admin(con, admin_id, "set_vip", user_id, f"plan={plan_label};days={days};until={until}")
            return until

    def remove_vip(self, admin_id: int, user_id: int) -> None:
        with self.tx() as con:
            con.execute("UPDATE users SET vip_until=NULL WHERE tg_id=?", (user_id,))
            self._log_admin(con, admin_id, "remove_vip", user_id, None)

    def get_vip_plans(self, active_only: bool = False) -> list[sqlite3.Row]:
        with self.tx() as con:
            where = "WHERE is_active=1" if active_only else ""
            return con.execute(f"SELECT * FROM vip_plans {where} ORDER BY days ASC, price_toman ASC, id ASC").fetchall()

    def get_vip_plan(self, plan_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute("SELECT * FROM vip_plans WHERE id=?", (plan_id,)).fetchone()

    def create_vip_plan(self, admin_id: int, title: str, days: int, price_toman: int, description: str = "", price_usdt: float = 0.0, price_trx: float = 0.0) -> int:
        if not title or days <= 0 or price_toman < 0:
            raise ValueError("اطلاعات پلن معتبر نیست.")
        with self.tx() as con:
            cur = con.execute(
                "INSERT INTO vip_plans(title, days, price_toman, price_usdt, price_trx, description, is_active, created_at, updated_at) VALUES(?,?,?,?,?,?,1,?,?)",
                (title, days, price_toman, float(price_usdt or 0), float(price_trx or 0), description, now_iso(), now_iso()),
            )
            plan_id = int(cur.lastrowid)
            self._log_admin(con, admin_id, "create_vip_plan", None, f"plan_id={plan_id};title={title};days={days};price={price_toman}")
            return plan_id

    def update_vip_plan(self, admin_id: int, plan_id: int, field: str, value: Any) -> None:
        allowed = {"title", "days", "price_toman", "price_usdt", "price_trx", "description", "is_active"}
        if field not in allowed:
            raise ValueError("فیلد پلن معتبر نیست.")
        if field == "days":
            value = int(value)
            if value <= 0 or value > 3650:
                raise ValueError("مدت پلن معتبر نیست.")
        if field == "price_toman":
            value = int(value)
            if value < 0:
                raise ValueError("قیمت پلن معتبر نیست.")
        if field in {"price_usdt", "price_trx"}:
            value = float(value)
            if value < 0:
                raise ValueError("قیمت کریپتو معتبر نیست.")
        if field == "title" and (not str(value).strip() or len(str(value).strip()) > 60):
            raise ValueError("اسم پلن باید بین ۱ تا ۶۰ کاراکتر باشد.")
        with self.tx() as con:
            cur = con.execute(f"UPDATE vip_plans SET {field}=?, updated_at=? WHERE id=?", (value, now_iso(), plan_id))
            if cur.rowcount == 0:
                raise ValueError("پلن پیدا نشد.")
            self._log_admin(con, admin_id, "update_vip_plan", None, f"plan_id={plan_id};{field}={value}")

    def delete_vip_plan(self, admin_id: int, plan_id: int) -> None:
        with self.tx() as con:
            cur = con.execute("DELETE FROM vip_plans WHERE id=?", (plan_id,))
            if cur.rowcount == 0:
                raise ValueError("پلن پیدا نشد.")
            self._log_admin(con, admin_id, "delete_vip_plan", None, f"plan_id={plan_id}")

    def set_vip_by_plan(self, admin_id: int, user_id: int, plan_id: int) -> tuple[str, sqlite3.Row]:
        # Backward-compatible name: VIP plans activate VIP; Super Like products grant credits.
        return self.apply_plan_purchase(admin_id, user_id, plan_id)

    def grant_super_like_credits(self, admin_id: int, user_id: int, normal: int = 0, gold: int = 0, reason: str = "") -> None:
        with self.tx() as con:
            con.execute(
                "UPDATE users SET super_like_credits = COALESCE(super_like_credits,0) + ?, gold_super_like_credits = COALESCE(gold_super_like_credits,0) + ? WHERE tg_id=?",
                (max(0, int(normal or 0)), max(0, int(gold or 0)), user_id),
            )
            self._log_admin(con, admin_id, "grant_super_like_credits", user_id, f"normal={normal};gold={gold};{reason}")

    def super_like_balance(self, user_id: int) -> dict[str, int]:
        with self.tx() as con:
            row = con.execute("SELECT COALESCE(super_like_credits,0) AS normal, COALESCE(gold_super_like_credits,0) AS gold FROM users WHERE tg_id=?", (user_id,)).fetchone()
            return {"normal": int(row["normal"] if row else 0), "gold": int(row["gold"] if row else 0)}

    def consume_super_like_credit(self, user_id: int, *, gold: bool = False, normal_cost: int = 1) -> bool:
        with self.tx() as con:
            if gold:
                row = con.execute("SELECT COALESCE(gold_super_like_credits,0) AS gold, COALESCE(super_like_credits,0) AS normal FROM users WHERE tg_id=?", (user_id,)).fetchone()
                if not row:
                    return False
                if int(row["gold"] or 0) > 0:
                    con.execute("UPDATE users SET gold_super_like_credits=gold_super_like_credits-1 WHERE tg_id=?", (user_id,))
                    return True
                if int(row["normal"] or 0) >= max(1, int(normal_cost)):
                    con.execute("UPDATE users SET super_like_credits=super_like_credits-? WHERE tg_id=?", (max(1, int(normal_cost)), user_id))
                    return True
                return False
            row = con.execute("SELECT COALESCE(super_like_credits,0) AS normal FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if row and int(row["normal"] or 0) > 0:
                con.execute("UPDATE users SET super_like_credits=super_like_credits-1 WHERE tg_id=?", (user_id,))
                return True
            return False

    def _apply_plan_purchase_in_tx(
        self,
        con: sqlite3.Connection,
        admin_id: int,
        user_id: int,
        plan: sqlite3.Row,
        *,
        receipt_id: int | None = None,
    ) -> str:
        product_type = str(plan["product_type"] or "vip") if "product_type" in plan.keys() else "vip"
        now = datetime.now(UTC)
        result: str
        quantity = 0
        starts_at: str | None = None
        ends_at: str | None = None
        if product_type in {"super_like_pack", "gold_super_like_pack"}:
            normal = int(plan["credit_amount"] or 0) if "credit_amount" in plan.keys() else 0
            gold = int(plan["gold_credit_amount"] or 0) if "gold_credit_amount" in plan.keys() else 0
            cur = con.execute(
                "UPDATE users SET super_like_credits=COALESCE(super_like_credits,0)+?, gold_super_like_credits=COALESCE(gold_super_like_credits,0)+? WHERE tg_id=?",
                (max(0, normal), max(0, gold), user_id),
            )
            if cur.rowcount != 1:
                raise ValueError("کاربر پیدا نشد.")
            quantity = normal + gold
            result = f"credits:normal={normal};gold={gold}"
        elif product_type == "boost":
            days = max(1, int(plan["days"] or 1))
            row = con.execute("SELECT boost_until FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("پروفایل کاربر پیدا نشد.")
            base = now
            current = str(row["boost_until"] or "")
            if current:
                try:
                    parsed = datetime.fromisoformat(current.replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=UTC)
                    if parsed > base:
                        base = parsed
                except ValueError:
                    pass
            until_dt = base + timedelta(days=days)
            ends_at = until_dt.replace(microsecond=0).isoformat()
            starts_at = now.replace(microsecond=0).isoformat()
            con.execute("UPDATE profiles SET boost_until=?, updated_at=? WHERE user_id=?", (ends_at, now_iso(), user_id))
            result = f"boost_until={ends_at}"
            quantity = days
        elif product_type == "vip":
            days = max(1, int(plan["days"] or 1))
            user = con.execute("SELECT vip_until FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not user:
                raise ValueError("کاربر پیدا نشد.")
            base = now
            if user["vip_until"]:
                try:
                    parsed = datetime.fromisoformat(str(user["vip_until"]).replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=UTC)
                    if parsed > base:
                        base = parsed
                except ValueError:
                    pass
            until_dt = base + timedelta(days=days)
            starts_at = now.replace(microsecond=0).isoformat()
            ends_at = until_dt.replace(microsecond=0).isoformat()
            con.execute("UPDATE users SET vip_until=? WHERE tg_id=?", (ends_at, user_id))
            con.execute(
                "INSERT INTO subscriptions(user_id, plan, starts_at, ends_at, source, created_by, created_at) VALUES(?,?,?,?,?,?,?)",
                (user_id, str(plan["title"]), starts_at, ends_at, "payment" if receipt_id else "admin", admin_id, now_iso()),
            )
            result = ends_at
            quantity = days
        else:
            raise ValueError(f"نوع محصول پشتیبانی نمی‌شود: {product_type}")

        if receipt_id is not None:
            con.execute(
                "INSERT INTO purchase_ledger(receipt_id,user_id,plan_id,product_type,quantity,starts_at,ends_at,result,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (receipt_id, user_id, int(plan["id"]), product_type, quantity, starts_at, ends_at, result, admin_id, now_iso()),
            )
        self._log_admin(con, admin_id, "apply_plan_purchase", user_id, f"plan_id={plan['id']};type={product_type};result={result}")
        return result

    def apply_plan_purchase(self, admin_id: int, user_id: int, plan_id: int) -> tuple[str, sqlite3.Row]:
        with self.tx(immediate=True) as con:
            plan = con.execute("SELECT * FROM vip_plans WHERE id=? AND is_active=1", (plan_id,)).fetchone()
            if not plan:
                raise ValueError("این پلن فعال نیست یا وجود ندارد.")
            result = self._apply_plan_purchase_in_tx(con, admin_id, user_id, plan)
            return result, plan

    def approve_payment_receipt(self, admin_id: int, receipt_id: int, result_note: str = "approved_by_admin") -> tuple[str | None, sqlite3.Row | None, sqlite3.Row]:
        """Approve and fulfill exactly once in one BEGIN IMMEDIATE transaction."""
        with self.tx(immediate=True) as con:
            receipt = con.execute("SELECT * FROM payment_receipts WHERE id=?", (receipt_id,)).fetchone()
            if not receipt:
                raise ValueError("رسید پیدا نشد.")
            if str(receipt["status"] or "") != "pending":
                raise ValueError("این رسید قبلاً بررسی شده است.")
            plan = None
            fulfillment: str | None = None
            if receipt["plan_id"] is not None:
                plan = con.execute("SELECT * FROM vip_plans WHERE id=? AND is_active=1", (int(receipt["plan_id"]),)).fetchone()
                if not plan:
                    raise ValueError("پلن رسید وجود ندارد یا غیرفعال است.")
                fulfillment = self._apply_plan_purchase_in_tx(con, admin_id, int(receipt["user_id"]), plan, receipt_id=receipt_id)
            reviewed_at = now_iso()
            cur = con.execute(
                "UPDATE payment_receipts SET status='approved', reviewed_by=?, reviewed_at=?, fulfilled_at=?, fulfillment_result=?, result_note=? WHERE id=? AND status='pending'",
                (admin_id, reviewed_at, reviewed_at, fulfillment, result_note, receipt_id),
            )
            if cur.rowcount != 1:
                raise ValueError("رسید همزمان توسط ادمین دیگری بررسی شد.")
            if receipt["discount_code"]:
                clean_code = str(receipt["discount_code"]).strip().upper()
                con.execute(
                    "UPDATE discount_codes SET status='used', used_by=?, used_at=?, reserved_at=NULL WHERE code=? AND status='reserved' AND used_by=?",
                    (receipt["user_id"], reviewed_at, clean_code, receipt["user_id"]),
                )
            self._log_admin(con, admin_id, "payment_approved", int(receipt["user_id"]), f"receipt_id={receipt_id};fulfillment={fulfillment}")
            updated = con.execute("SELECT * FROM payment_receipts WHERE id=?", (receipt_id,)).fetchone()
            return fulfillment, plan, updated

    def _reopen_ban_closed_chats(self, con: sqlite3.Connection, user_id: int) -> int:
        cur = con.execute(
            """
            UPDATE chats SET status='active', close_reason=NULL, closed_at=NULL
            WHERE (user1_id=? OR user2_id=?) AND status='closed' AND close_reason='ban'
              AND NOT EXISTS (
                SELECT 1 FROM blocks b
                WHERE (b.blocker_id=chats.user1_id AND b.blocked_id=chats.user2_id)
                   OR (b.blocker_id=chats.user2_id AND b.blocked_id=chats.user1_id)
              )
            """,
            (user_id, user_id),
        )
        return int(cur.rowcount or 0)

    def ban_user(self, admin_id: int, user_id: int, banned: bool = True) -> None:
        with self.tx(immediate=True) as con:
            con.execute("UPDATE users SET is_banned=?, ban_until=NULL WHERE tg_id=?", (1 if banned else 0, user_id))
            if banned:
                con.execute("UPDATE chats SET status='closed', close_reason='ban', closed_at=? WHERE (user1_id=? OR user2_id=?) AND status='active'", (now_iso(), user_id, user_id))
            else:
                self._reopen_ban_closed_chats(con, user_id)
            self._log_admin(con, admin_id, "ban_user" if banned else "unban_user", user_id, None)

    def temp_ban_user(self, admin_id: int, user_id: int, hours: int = 24) -> str:
        until = (datetime.now(UTC) + timedelta(hours=max(1, int(hours)))).replace(microsecond=0).isoformat()
        with self.tx(immediate=True) as con:
            con.execute("UPDATE users SET is_banned=1, ban_until=? WHERE tg_id=?", (until, user_id))
            con.execute("UPDATE chats SET status='closed', close_reason='ban', closed_at=? WHERE (user1_id=? OR user2_id=?) AND status='active'", (now_iso(), user_id, user_id))
            self._log_admin(con, admin_id, "temp_ban_user", user_id, f"until={until}")
        return until

    def refresh_temp_bans(self, user_id: int | None = None) -> int:
        with self.tx(immediate=True) as con:
            if user_id is None:
                rows = con.execute("SELECT tg_id FROM users WHERE is_banned=1 AND ban_until IS NOT NULL AND datetime(ban_until) <= datetime('now')").fetchall()
            else:
                rows = con.execute("SELECT tg_id FROM users WHERE tg_id=? AND is_banned=1 AND ban_until IS NOT NULL AND datetime(ban_until) <= datetime('now')", (user_id,)).fetchall()
            ids = [int(row['tg_id']) for row in rows]
            for uid in ids:
                con.execute("UPDATE users SET is_banned=0, ban_until=NULL WHERE tg_id=?", (uid,))
                self._reopen_ban_closed_chats(con, uid)
            return len(ids)

    def delete_user_account(self, admin_or_user_id: int, user_id: int, by_admin: bool = False, grace_days: int = 30) -> str:
        """Soft-delete an account so accidental deletion can be recovered before final purge."""
        deleted_at = now_iso()
        due_at = (datetime.now(UTC) + timedelta(days=max(1, int(grace_days)))).replace(microsecond=0).isoformat()
        with self.tx(immediate=True) as con:
            row = con.execute("SELECT tg_id FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("کاربر پیدا نشد.")
            con.execute(
                "UPDATE users SET deleted_at=?, deletion_due_at=?, is_banned=1, ban_until=NULL WHERE tg_id=?",
                (deleted_at, due_at, user_id),
            )
            con.execute(
                "UPDATE profiles SET status_before_disabled=CASE WHEN status!='disabled' THEN status ELSE status_before_disabled END, status='disabled', updated_at=? WHERE user_id=?",
                (deleted_at, user_id),
            )
            con.execute(
                "UPDATE chats SET status='closed', close_reason='account_deleted', closed_at=? WHERE (user1_id=? OR user2_id=?) AND status='active'",
                (deleted_at, user_id, user_id),
            )
            self._log_admin(con, admin_or_user_id, "admin_delete_account" if by_admin else "user_delete_account", user_id, f"purge_after={due_at}")
        return due_at

    def restore_deleted_account(self, admin_id: int, user_id: int) -> bool:
        with self.tx(immediate=True) as con:
            row = con.execute("SELECT deleted_at,purged_at FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not row or not row["deleted_at"] or row["purged_at"]:
                return False
            con.execute("UPDATE users SET deleted_at=NULL, deletion_due_at=NULL, is_banned=0 WHERE tg_id=?", (user_id,))
            con.execute(
                "UPDATE profiles SET status=COALESCE(NULLIF(status_before_disabled,''),'pending'), status_before_disabled=NULL, updated_at=? WHERE user_id=? AND status='disabled'",
                (now_iso(), user_id),
            )
            con.execute(
                "UPDATE chats SET status='active', close_reason=NULL, closed_at=NULL WHERE (user1_id=? OR user2_id=?) AND close_reason='account_deleted' AND NOT EXISTS (SELECT 1 FROM blocks b WHERE (b.blocker_id=chats.user1_id AND b.blocked_id=chats.user2_id) OR (b.blocker_id=chats.user2_id AND b.blocked_id=chats.user1_id))",
                (user_id, user_id),
            )
            self._log_admin(con, admin_id, "restore_deleted_account", user_id, None)
            return True

    def export_user_data(self, user_id: int) -> dict[str, Any]:
        """Return a portable snapshot of the user's own Dostino data."""
        with self.tx() as con:
            user = con.execute("SELECT * FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not user:
                raise ValueError("کاربر پیدا نشد.")
            chats = con.execute("SELECT * FROM chats WHERE user1_id=? OR user2_id=? ORDER BY id", (user_id, user_id)).fetchall()
            messages = [dict(row) for row in con.execute(
                "SELECT m.* FROM messages m JOIN chats c ON c.id=m.chat_id "
                "WHERE c.user1_id=? OR c.user2_id=? ORDER BY m.id",
                (user_id, user_id),
            ).fetchall()]
            reactions = [dict(row) for row in con.execute(
                "SELECT mr.* FROM message_reactions mr "
                "JOIN messages m ON m.id=mr.message_id JOIN chats c ON c.id=m.chat_id "
                "WHERE c.user1_id=? OR c.user2_id=? ORDER BY mr.message_id,mr.user_id",
                (user_id, user_id),
            ).fetchall()]
            tickets = con.execute("SELECT * FROM support_tickets WHERE user_id=? ORDER BY id", (user_id,)).fetchall()
            ticket_messages = [dict(row) for row in con.execute(
                "SELECT stm.* FROM support_ticket_messages stm "
                "JOIN support_tickets st ON st.id=stm.ticket_id WHERE st.user_id=? ORDER BY stm.id",
                (user_id,),
            ).fetchall()]
            return {
                "exported_at": now_iso(),
                "schema_version": int(con.execute("PRAGMA user_version").fetchone()[0]),
                "user": dict(user),
                "profile": dict(row) if (row := con.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()) else None,
                "filters": dict(row) if (row := con.execute("SELECT * FROM user_filters WHERE user_id=?", (user_id,)).fetchone()) else None,
                "likes": [dict(row) for row in con.execute("SELECT * FROM likes WHERE from_user_id=? OR to_user_id=? ORDER BY id", (user_id, user_id)).fetchall()],
                "super_likes": [dict(row) for row in con.execute("SELECT * FROM super_likes WHERE from_user_id=? OR to_user_id=? ORDER BY id", (user_id, user_id)).fetchall()],
                "matches": [dict(row) for row in con.execute("SELECT * FROM matches WHERE user1_id=? OR user2_id=? ORDER BY id", (user_id, user_id)).fetchall()],
                "chats": [dict(row) for row in chats],
                "messages": messages,
                "message_reactions": reactions,
                "blocks": [dict(row) for row in con.execute("SELECT * FROM blocks WHERE blocker_id=? OR blocked_id=? ORDER BY id", (user_id, user_id)).fetchall()],
                "reports": [dict(row) for row in con.execute("SELECT * FROM reports WHERE reporter_id=? OR reported_id=? ORDER BY id", (user_id, user_id)).fetchall()],
                "tickets": [dict(row) for row in tickets],
                "ticket_messages": ticket_messages,
                "payment_receipts": [dict(row) for row in con.execute("SELECT * FROM payment_receipts WHERE user_id=? ORDER BY id", (user_id,)).fetchall()],
                "purchase_ledger": [dict(row) for row in con.execute("SELECT * FROM purchase_ledger WHERE user_id=? ORDER BY id", (user_id,)).fetchall()],
            }

    def purge_expired_deleted_accounts(self, limit: int = 100) -> int:
        """Permanently anonymize expired accounts without breaking audit ledgers.

        Financial rows use restrictive foreign keys by design. Deleting the user
        row would therefore roll back the whole maintenance transaction. The
        durable solution is to remove user content and PII while retaining a
        non-login tombstone required by payment and moderation audit records.
        """
        purged_at = now_iso()
        with self.tx(immediate=True) as con:
            rows = con.execute(
                "SELECT tg_id FROM users WHERE deleted_at IS NOT NULL AND purged_at IS NULL "
                "AND deletion_due_at IS NOT NULL AND datetime(deletion_due_at)<=datetime('now') "
                "ORDER BY deletion_due_at ASC LIMIT ?",
                (max(1, min(int(limit), 1000)),),
            ).fetchall()
            ids = [int(row["tg_id"]) for row in rows]
            for user_id in ids:
                for table, condition in (
                    ("profiles", "user_id=?"),
                    ("profile_photo_requests", "user_id=?"),
                    ("user_filters", "user_id=?"),
                    ("likes", "from_user_id=? OR to_user_id=?"),
                    ("skips", "from_user_id=? OR to_user_id=?"),
                    ("profile_views", "viewer_id=? OR viewed_id=?"),
                    ("blocks", "blocker_id=? OR blocked_id=?"),
                    ("super_likes", "from_user_id=? OR to_user_id=?"),
                    ("contact_requests", "from_user_id=? OR to_user_id=?"),
                    ("required_channel_joins", "user_id=?"),
                    ("auth_exchanges", "user_id=?"),
                    ("rate_limits", "user_id=?"),
                    ("user_behavior_events", "user_id=?"),
                    ("crm_events", "user_id=?"),
                    ("subscriptions", "user_id=?"),
                    ("automation_locks", "user_id=?"),
                    ("admin_permissions", "admin_id=?"),
                ):
                    params = (user_id, user_id) if " OR " in condition else (user_id,)
                    con.execute(f"DELETE FROM {table} WHERE {condition}", params)
                con.execute(
                    "UPDATE messages SET message_type='deleted',text=NULL,file_id=NULL,blocked_contact=0,"
                    "media_scan_status='purged',media_scan_reason=NULL,media_sha256=NULL,media_bytes=0 "
                    "WHERE sender_id=?",
                    (user_id,),
                )
                con.execute(
                    "UPDATE support_ticket_messages SET message_type='deleted',text=NULL,file_id=NULL WHERE sender_id=?",
                    (user_id,),
                )
                con.execute(
                    "UPDATE support_tickets SET subject='Deleted account',internal_note=NULL WHERE user_id=?",
                    (user_id,),
                )
                con.execute(
                    "UPDATE payment_receipts SET receipt_file_id=NULL,note=NULL WHERE user_id=?",
                    (user_id,),
                )
                con.execute(
                    "UPDATE chats SET status='closed',close_reason='account_purged',closed_at=? "
                    "WHERE user1_id=? OR user2_id=?",
                    (purged_at, user_id, user_id),
                )
                con.execute(
                    "UPDATE users SET username=NULL,first_name='Deleted User',is_admin=0,vip_until=NULL,"
                    "is_banned=1,ban_until=NULL,trust_score=0,last_active=NULL,language='fa',"
                    "language_selected=0,super_like_credits=0,gold_super_like_credits=0,"
                    "deletion_due_at=NULL,purged_at=? WHERE tg_id=?",
                    (purged_at, user_id),
                )
            return len(ids)

    def delete_profile(self, admin_id: int, user_id: int) -> None:
        with self.tx() as con:
            con.execute("DELETE FROM profiles WHERE user_id=?", (user_id,))
            self._log_admin(con, admin_id, "delete_profile", user_id, None)

    def consume_init_exchange(self, init_hash: str, user_id: int, user_agent_hash: str, limit: int = 3) -> bool:
        """Bound repeated exchanges of one Telegram initData value to one browser fingerprint."""
        clean_hash = str(init_hash or "").strip().lower()
        clean_ua = str(user_agent_hash or "").strip().lower()
        if len(clean_hash) != 64 or not clean_ua:
            return False
        with self.tx(immediate=True) as con:
            con.execute("DELETE FROM auth_exchanges WHERE datetime(last_seen)<datetime('now','-1 day')")
            row = con.execute("SELECT * FROM auth_exchanges WHERE init_hash=?", (clean_hash,)).fetchone()
            if not row:
                con.execute(
                    "INSERT INTO auth_exchanges(init_hash,user_id,user_agent_hash,first_seen,last_seen,exchange_count) VALUES(?,?,?,?,?,1)",
                    (clean_hash, user_id, clean_ua, now_iso(), now_iso()),
                )
                return True
            if int(row["user_id"]) != int(user_id) or str(row["user_agent_hash"]) != clean_ua:
                return False
            if int(row["exchange_count"] or 0) >= max(1, int(limit)):
                return False
            con.execute("UPDATE auth_exchanges SET exchange_count=exchange_count+1,last_seen=? WHERE init_hash=?", (now_iso(), clean_hash))
            return True

    def ensure_profile(self, user_id: int) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO profiles(user_id, status, updated_at) VALUES(?, 'draft', ?) ON CONFLICT(user_id) DO NOTHING",
                (user_id, now_iso()),
            )
            con.execute(
                "INSERT INTO user_filters(user_id, updated_at) VALUES(?, ?) ON CONFLICT(user_id) DO NOTHING",
                (user_id, now_iso()),
            )

    def update_profile_field(self, user_id: int, field: str, value: Any) -> None:
        allowed = {"nickname", "age", "gender", "looking_for", "city", "goal", "interests", "bio", "photo_file_id", "status"}
        if field not in allowed:
            raise ValueError("Invalid profile field")
        with self.tx() as con:
            con.execute(f"UPDATE profiles SET {field}=?, updated_at=? WHERE user_id=?", (value, now_iso(), user_id))

    def update_profile(self, user_id: int, values: dict[str, Any]) -> sqlite3.Row:
        allowed = {"nickname", "age", "gender", "looking_for", "city", "goal", "interests", "bio"}
        unexpected = set(values) - allowed
        if unexpected:
            raise ValueError(f"Invalid profile fields: {sorted(unexpected)}")
        if not values:
            profile = self.get_profile(user_id)
            if not profile:
                raise ValueError("پروفایل پیدا نشد.")
            return profile
        with self.tx(immediate=True) as con:
            con.execute("INSERT INTO profiles(user_id,status,updated_at) VALUES(?, 'draft', ?) ON CONFLICT(user_id) DO NOTHING", (user_id, now_iso()))
            assignments = ", ".join(f"{field}=?" for field in values)
            params = [values[field] for field in values]
            params.extend([now_iso(), user_id])
            con.execute(f"UPDATE profiles SET {assignments}, updated_at=? WHERE user_id=?", params)
            row = con.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("پروفایل پیدا نشد.")
            return row

    def create_profile_photo_request(self, user_id: int, file_id: str, request_type: str = "profile") -> int:
        with self.tx() as con:
            cur = con.execute(
                "INSERT INTO profile_photo_requests(user_id, file_id, request_type, status, created_at) VALUES(?,?,?,?,?)",
                (user_id, file_id, request_type, "pending", now_iso()),
            )
            request_id = int(cur.lastrowid)
            con.execute(
                "INSERT INTO crm_events(user_id, event_type, meta, created_at) VALUES(?,?,?,?)",
                (user_id, "profile_photo_submitted", f"request_id={request_id}", now_iso()),
            )
            return request_id

    def get_profile_photo_request(self, request_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                """
                SELECT r.*, p.nickname, p.age, p.gender, p.city, p.goal, p.interests, p.bio, p.status AS profile_status,
                       u.username, u.first_name, u.vip_until, u.trust_score
                FROM profile_photo_requests r
                JOIN users u ON u.tg_id=r.user_id
                LEFT JOIN profiles p ON p.user_id=r.user_id
                WHERE r.id=?
                """,
                (request_id,),
            ).fetchone()

    def get_pending_profile_photo_requests(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT r.*, p.nickname, p.age, p.gender, p.city, p.goal, p.interests, p.bio, p.status AS profile_status,
                       u.username, u.first_name, u.vip_until, u.trust_score
                FROM profile_photo_requests r
                JOIN users u ON u.tg_id=r.user_id
                LEFT JOIN profiles p ON p.user_id=r.user_id
                WHERE r.status='pending'
                ORDER BY r.created_at ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def review_profile_photo_request(self, admin_id: int, request_id: int, approved: bool, note: str | None = None) -> sqlite3.Row:
        with self.tx() as con:
            req = con.execute("SELECT * FROM profile_photo_requests WHERE id=?", (request_id,)).fetchone()
            if not req:
                raise ValueError("درخواست عکس پیدا نشد.")
            if req["status"] != "pending":
                raise ValueError("این درخواست قبلاً بررسی شده است.")
            new_status = "approved" if approved else "rejected"
            con.execute(
                "UPDATE profile_photo_requests SET status=?, reviewed_by=?, reviewed_at=?, result_note=? WHERE id=?",
                (new_status, admin_id, now_iso(), note, request_id),
            )
            if approved:
                con.execute("UPDATE profiles SET photo_file_id=?, updated_at=? WHERE user_id=?", (req["file_id"], now_iso(), req["user_id"]))
                con.execute("UPDATE users SET trust_score = MIN(100, trust_score + 5) WHERE tg_id=?", (req["user_id"],))
            else:
                con.execute("UPDATE users SET trust_score = MAX(0, trust_score - 2) WHERE tg_id=?", (req["user_id"],))
            self._log_admin(con, admin_id, "approve_profile_photo" if approved else "reject_profile_photo", int(req["user_id"]), f"request_id={request_id}")
            return req

    def complete_profile(self, user_id: int, approval_required: bool) -> str:
        """Move a complete profile into review without ever self-approving it."""
        profile = self.get_profile(user_id)
        if not profile:
            raise ValueError("پروفایل پیدا نشد.")
        current = str(profile["status"] or "draft")
        # This deployment requires human review. Keep the legacy argument only
        # for call compatibility; it can no longer disable profile approval.
        status = "pending"
        with self.tx() as con:
            con.execute(
                "UPDATE profiles SET status=?, status_before_disabled=NULL, updated_at=? WHERE user_id=?",
                (status, now_iso(), user_id),
            )
            # Completion rewards are idempotent: only grant once when leaving draft.
            if current == "draft":
                con.execute("UPDATE users SET trust_score = MIN(100, trust_score + 10) WHERE tg_id=?", (user_id,))
        return status

    def get_profile(self, user_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                "SELECT p.*, u.public_id, u.username, u.first_name, u.vip_until, u.trust_score, u.is_banned, u.last_active FROM profiles p JOIN users u ON p.user_id=u.tg_id WHERE p.user_id=?",
                (user_id,),
            ).fetchone()

    def can_view_profile_media(self, viewer_id: int, target_id: int) -> bool:
        if viewer_id == target_id or self.is_admin(viewer_id):
            return True
        with self.tx() as con:
            target = con.execute(
                "SELECT p.status, u.is_banned FROM profiles p JOIN users u ON u.tg_id=p.user_id WHERE p.user_id=?",
                (target_id,),
            ).fetchone()
            if not target or target["status"] != "approved" or target["is_banned"]:
                return False
            # A prior view, like, match, chat, or block is a legitimate relationship.
            # Blocks intentionally remain eligible because product policy allows the
            # blocker to review the profile/photo after blocking.
            related = con.execute(
                """
                SELECT 1 WHERE EXISTS(SELECT 1 FROM profile_views WHERE viewer_id=? AND viewed_id=?)
                   OR EXISTS(SELECT 1 FROM likes WHERE (from_user_id=? AND to_user_id=?) OR (from_user_id=? AND to_user_id=?))
                   OR EXISTS(SELECT 1 FROM chats WHERE (user1_id=? AND user2_id=?) OR (user1_id=? AND user2_id=?))
                   OR EXISTS(SELECT 1 FROM blocks WHERE (blocker_id=? AND blocked_id=?) OR (blocker_id=? AND blocked_id=?))
                """,
                (
                    viewer_id, target_id,
                    viewer_id, target_id, target_id, viewer_id,
                    viewer_id, target_id, target_id, viewer_id,
                    viewer_id, target_id, target_id, viewer_id,
                ),
            ).fetchone()
            return bool(related)

    def get_pending_profiles(self, limit: int = 10) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                "SELECT p.*, u.username, u.first_name, u.vip_until, u.trust_score FROM profiles p JOIN users u ON p.user_id=u.tg_id WHERE p.status='pending' ORDER BY p.updated_at ASC LIMIT ?",
                (limit,),
            ).fetchall()

    def approve_profile(self, admin_id: int, user_id: int, approved: bool) -> None:
        """Apply a review decision exactly once per status transition."""
        target_status = "approved" if approved else "rejected"
        with self.tx() as con:
            row = con.execute("SELECT status FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("پروفایل پیدا نشد.")
            previous = str(row["status"] or "draft")
            if previous == target_status:
                # Repeated admin taps are idempotent and cannot farm/destroy trust.
                return
            con.execute("UPDATE profiles SET status=?, status_before_disabled=NULL, updated_at=? WHERE user_id=?", (target_status, now_iso(), user_id))
            if approved:
                con.execute("UPDATE users SET trust_score = MIN(100, trust_score + 15) WHERE tg_id=?", (user_id,))
            else:
                con.execute("UPDATE users SET trust_score = MAX(0, trust_score - 10) WHERE tg_id=?", (user_id,))
            self._log_admin(con, admin_id, "approve_profile" if approved else "reject_profile", user_id, f"previous={previous}")

    def disable_profile(self, user_id: int) -> str:
        """Disable a profile while preserving its last review state."""
        with self.tx() as con:
            row = con.execute("SELECT status FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("پروفایل پیدا نشد.")
            current = str(row["status"] or "draft")
            if current != "disabled":
                con.execute(
                    "UPDATE profiles SET status_before_disabled=?, status='disabled', updated_at=? WHERE user_id=?",
                    (current, now_iso(), user_id),
                )
            return "disabled"

    def restore_profile(self, user_id: int, approval_required: bool) -> str:
        """Restore only a previously approved profile to approved.

        Pending/rejected/draft profiles can never use disable/enable as an approval bypass.
        """
        with self.tx() as con:
            row = con.execute(
                "SELECT status, status_before_disabled, photo_file_id FROM profiles WHERE user_id=?",
                (user_id,),
            ).fetchone()
            if not row:
                raise ValueError("پروفایل پیدا نشد.")
            previous = str(row["status_before_disabled"] or "draft")
            if previous == "approved":
                restored = "approved"
            elif previous == "rejected":
                restored = "rejected"
            elif row["photo_file_id"]:
                restored = "pending"
            else:
                restored = "draft"
            con.execute(
                "UPDATE profiles SET status=?, status_before_disabled=NULL, updated_at=? WHERE user_id=?",
                (restored, now_iso(), user_id),
            )
            return restored

    def set_profile_intro(self, user_id: int, intro_type: str | None, file_id: str | None) -> None:
        if intro_type not in {None, "audio", "video"}:
            raise ValueError("نوع معرفی معتبر نیست.")
        with self.tx() as con:
            con.execute(
                "UPDATE profiles SET intro_type=?, intro_file_id=?, updated_at=? WHERE user_id=?",
                (intro_type, file_id, now_iso(), user_id),
            )

    def activate_profile_boost(self, user_id: int, minutes: int = 30) -> str:
        until = (datetime.now(UTC) + timedelta(minutes=max(5, min(240, int(minutes))))).replace(microsecond=0).isoformat()
        with self.tx() as con:
            con.execute("UPDATE profiles SET boost_until=?, updated_at=? WHERE user_id=?", (until, now_iso(), user_id))
        return until


    def get_user_filter(self, user_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            con.execute("INSERT INTO user_filters(user_id, updated_at) VALUES(?, ?) ON CONFLICT(user_id) DO NOTHING", (user_id, now_iso()))
            return con.execute("SELECT * FROM user_filters WHERE user_id=?", (user_id,)).fetchone()

    def update_user_filter(self, user_id: int, field: str, value: Any) -> None:
        allowed = {"gender", "city", "min_age", "max_age", "with_photo", "online_only"}
        if field not in allowed:
            raise ValueError("Invalid filter field")
        with self.tx() as con:
            con.execute("INSERT INTO user_filters(user_id, updated_at) VALUES(?, ?) ON CONFLICT(user_id) DO NOTHING", (user_id, now_iso()))
            con.execute(f"UPDATE user_filters SET {field}=?, updated_at=? WHERE user_id=?", (value, now_iso(), user_id))

    def reset_user_filter(self, user_id: int) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO user_filters(user_id, updated_at) VALUES(?, ?) ON CONFLICT(user_id) DO UPDATE SET gender='default', city=NULL, min_age=NULL, max_age=NULL, with_photo=0, online_only=0, updated_at=excluded.updated_at",
                (user_id, now_iso()),
            )

    def mark_profile_view(self, viewer_id: int, viewed_id: int) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT INTO profile_views(viewer_id, viewed_id, created_at) VALUES(?,?,?) "
                "ON CONFLICT(viewer_id, viewed_id) DO UPDATE SET created_at=excluded.created_at",
                (viewer_id, viewed_id, now_iso()),
            )

    def reset_profile_views(self, user_id: int) -> int:
        with self.tx() as con:
            cur = con.execute("DELETE FROM profile_views WHERE viewer_id=?", (user_id,))
            return int(cur.rowcount or 0)

    def reset_skips(self, user_id: int) -> int:
        with self.tx() as con:
            cur = con.execute("DELETE FROM skips WHERE from_user_id=?", (user_id,))
            return int(cur.rowcount or 0)

    def purge_old_profile_views(self, days: int = 7) -> int:
        with self.tx() as con:
            cur = con.execute("DELETE FROM profile_views WHERE datetime(created_at) < datetime('now', ?)", (f"-{int(days)} days",))
            return int(cur.rowcount or 0)

    def get_candidate(self, viewer_id: int, photo_only: bool = True, unseen_hours: int = 24) -> sqlite3.Row | None:
        """Return a diverse candidate while prioritizing reciprocal compatibility.

        Compatibility affects ordering, not hard exclusion, so users still see varied people.
        """
        viewer = self.get_profile(viewer_id)
        filters = self.get_user_filter(viewer_id)
        if not viewer:
            return None

        base_conditions = [
            "p.status='approved'",
            "u.is_banned=0",
            "p.user_id != ?",
            "p.user_id NOT IN (SELECT to_user_id FROM likes WHERE from_user_id=?)",
            "p.user_id NOT IN (SELECT to_user_id FROM skips WHERE from_user_id=? AND (COALESCE(permanent,0)=1 OR revisit_after IS NULL OR datetime(revisit_after)>datetime('now')))",
            "p.user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)",
            "p.user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)",
        ]
        base_params: list[Any] = [viewer_id, viewer_id, viewer_id, viewer_id, viewer_id]

        # An explicit filter remains strict. The profile's default preference is a
        # ranking signal only, so the user can still receive varied suggestions.
        gender_filter = normalize_profile_choice((filters["gender"] if filters else "default") or "default")
        if gender_filter not in {"default", "everyone"}:
            aliases = profile_choice_aliases(gender_filter)
            placeholders = ",".join("LOWER(?)" for _ in aliases)
            base_conditions.append(f"LOWER(p.gender) IN ({placeholders})")
            base_params.extend(aliases)

        if photo_only:
            base_conditions.append("p.photo_file_id IS NOT NULL AND p.photo_file_id != ''")

        if filters:
            if filters["city"]:
                city_aliases = match_text_aliases(filters["city"])
                placeholders = ",".join("LOWER(?)" for _ in city_aliases)
                base_conditions.append(f"LOWER(TRIM(p.city)) IN ({placeholders})")
                base_params.extend(city_aliases)
            if filters["min_age"]:
                base_conditions.append("p.age >= ?")
                base_params.append(int(filters["min_age"]))
            if filters["max_age"]:
                base_conditions.append("p.age <= ?")
                base_params.append(int(filters["max_age"]))
            if filters["with_photo"]:
                base_conditions.append("p.photo_file_id IS NOT NULL AND p.photo_file_id != ''")
            if filters["online_only"]:
                base_conditions.append("datetime(u.last_active) >= datetime('now', '-3 minutes')")

        viewer_gender = normalize_profile_choice(viewer["gender"] or "")
        viewer_looking_for = normalize_profile_choice(viewer["looking_for"] or "everyone")
        viewer_city_aliases = match_text_aliases(viewer["city"] or "")
        viewer_goal_aliases = match_text_aliases(viewer["goal"] or "")
        viewer_city_raw = _normalize_match_raw(viewer["city"] or "")
        viewer_goal_raw = _normalize_match_raw(viewer["goal"] or "")
        viewer_gender_aliases = profile_choice_aliases(viewer_gender)
        viewer_looking_aliases = profile_choice_aliases(viewer_looking_for)
        city_order_placeholders = ",".join("LOWER(?)" for _ in viewer_city_aliases)
        goal_order_placeholders = ",".join("LOWER(?)" for _ in viewer_goal_aliases)
        order_sql = f"""
          (CASE WHEN p.boost_until IS NOT NULL AND datetime(p.boost_until)>datetime('now') THEN 45 ELSE 0 END) +
          (CASE WHEN LOWER(?) IN ('همه','everyone','all','') OR LOWER(COALESCE(p.gender,'')) IN (LOWER(?),LOWER(?)) THEN 30 ELSE 0 END) +
          (CASE WHEN LOWER(COALESCE(p.looking_for,'')) IN ('همه','everyone','all','') OR LOWER(COALESCE(p.looking_for,'')) IN (LOWER(?),LOWER(?)) THEN 30 ELSE 0 END) +
          (CASE WHEN LOWER(TRIM(COALESCE(p.goal,''))) IN ({goal_order_placeholders}) THEN 20 ELSE 0 END) +
          (CASE WHEN LOWER(TRIM(COALESCE(p.city,''))) IN ({city_order_placeholders}) THEN 15 ELSE 0 END) +
          (CASE WHEN LOWER(TRIM(COALESCE(p.goal,'')))=LOWER(?) THEN 4 ELSE 0 END) +
          (CASE WHEN LOWER(TRIM(COALESCE(p.city,'')))=LOWER(?) THEN 3 ELSE 0 END) +
          (CASE WHEN datetime(u.last_active) >= datetime('now','-3 minutes') THEN 10 ELSE 0 END) +
          COALESCE(u.trust_score, 50)
          DESC,
          RANDOM()
        """
        gender_alias_1 = viewer_gender_aliases[0] if viewer_gender_aliases else viewer_gender
        gender_alias_2 = viewer_gender_aliases[1] if len(viewer_gender_aliases) > 1 else gender_alias_1
        looking_alias_1 = viewer_looking_aliases[0] if viewer_looking_aliases else viewer_looking_for
        looking_alias_2 = viewer_looking_aliases[1] if len(viewer_looking_aliases) > 1 else looking_alias_1
        order_params = [
            viewer_looking_for, looking_alias_1, looking_alias_2,
            gender_alias_1, gender_alias_2,
            *viewer_goal_aliases, *viewer_city_aliases,
            viewer_goal_raw, viewer_city_raw,
        ]

        def query(extra_unseen: bool) -> sqlite3.Row | None:
            conditions = list(base_conditions)
            params = list(base_params)
            if extra_unseen:
                conditions.append("p.user_id NOT IN (SELECT viewed_id FROM profile_views WHERE viewer_id=? AND datetime(created_at) >= datetime('now', ?))")
                params.extend([viewer_id, f"-{int(unseen_hours)} hours"])
            with self.tx() as con:
                return con.execute(
                    f"""
                    SELECT p.*, u.username, u.vip_until, u.trust_score, u.last_active
                    FROM profiles p JOIN users u ON p.user_id=u.tg_id
                    WHERE {' AND '.join(conditions)}
                    ORDER BY {order_sql}
                    LIMIT 1
                    """,
                    tuple(params + order_params),
                ).fetchone()

        return query(True) or query(False)

    def compatibility_score(self, viewer_id: int, candidate_id: int) -> dict[str, Any]:
        viewer = self.get_profile(viewer_id)
        candidate = self.get_profile(candidate_id)
        if not viewer or not candidate:
            return {"score": 0, "mutual_preference": False, "reasons": []}
        viewer_filter = self.get_user_filter(viewer_id)
        candidate_filter = self.get_user_filter(candidate_id)
        score = 15
        reasons: list[str] = []

        def accepts(looking_for: Any, gender: Any) -> bool:
            lf = normalize_profile_choice(looking_for)
            g = normalize_profile_choice(gender)
            return lf in {"everyone", ""} or lf == g

        viewer_accepts = accepts(viewer["looking_for"], candidate["gender"])
        candidate_accepts = accepts(candidate["looking_for"], viewer["gender"])
        mutual = viewer_accepts and candidate_accepts
        if mutual:
            score += 30
            reasons.append("ترجیح دوطرفه")
        elif viewer_accepts:
            score += 8
            reasons.append("متناسب با انتخاب تو")

        viewer_age_ok = True
        candidate_age_ok = True
        if viewer_filter:
            if viewer_filter["min_age"] and int(candidate["age"] or 0) < int(viewer_filter["min_age"]): viewer_age_ok = False
            if viewer_filter["max_age"] and int(candidate["age"] or 0) > int(viewer_filter["max_age"]): viewer_age_ok = False
        if candidate_filter:
            if candidate_filter["min_age"] and int(viewer["age"] or 0) < int(candidate_filter["min_age"]): candidate_age_ok = False
            if candidate_filter["max_age"] and int(viewer["age"] or 0) > int(candidate_filter["max_age"]): candidate_age_ok = False
        if viewer_age_ok and candidate_age_ok:
            score += 12
            reasons.append("بازه سنی دوطرفه")
        elif viewer_age_ok:
            score += 5

        if normalize_match_text(viewer["goal"]) == normalize_match_text(candidate["goal"]):
            score += 18
            reasons.append("هدف مشابه")
        if normalize_match_text(viewer["city"]) == normalize_match_text(candidate["city"]):
            score += 8
            reasons.append("شهر مشترک")
        vi = {normalize_match_text(x) for x in str(viewer["interests"] or "").replace("،", ",").split(",") if x.strip()}
        ci = {normalize_match_text(x) for x in str(candidate["interests"] or "").replace("،", ",").split(",") if x.strip()}
        common = vi & ci
        if common:
            score += min(17, 5 + len(common) * 4)
            reasons.append("علایق مشترک")
        return {
            "score": min(100, score),
            "mutual_preference": mutual,
            "viewer_accepts": viewer_accepts,
            "candidate_accepts": candidate_accepts,
            "mutual_age_preference": viewer_age_ok and candidate_age_ok,
            "reasons": reasons[:5],
        }

    def discovery_counts(self, viewer_id: int) -> dict[str, int]:
        with self.tx() as con:
            approved_photo = con.execute(
                "SELECT COUNT(*) AS c FROM profiles p JOIN users u ON p.user_id=u.tg_id WHERE p.status='approved' AND u.is_banned=0 AND p.user_id != ? AND p.photo_file_id IS NOT NULL AND p.photo_file_id != ''",
                (viewer_id,),
            ).fetchone()["c"]
            approved_all = con.execute(
                "SELECT COUNT(*) AS c FROM profiles p JOIN users u ON p.user_id=u.tg_id WHERE p.status='approved' AND u.is_banned=0 AND p.user_id != ?",
                (viewer_id,),
            ).fetchone()["c"]
            viewed_24h = con.execute(
                "SELECT COUNT(*) AS c FROM profile_views WHERE viewer_id=? AND datetime(created_at)>=datetime('now','-24 hours')",
                (viewer_id,),
            ).fetchone()["c"]
            skipped = con.execute("SELECT COUNT(*) AS c FROM skips WHERE from_user_id=?", (viewer_id,)).fetchone()["c"]
            liked = con.execute("SELECT COUNT(*) AS c FROM likes WHERE from_user_id=?", (viewer_id,)).fetchone()["c"]
        return {"approved_photo": int(approved_photo), "approved_all": int(approved_all), "viewed_24h": int(viewed_24h), "skipped": int(skipped), "liked": int(liked)}

    def approve_profile_if_ready_after_photo(self, admin_id: int, user_id: int) -> bool:
        profile = self.get_profile(user_id)
        if not profile:
            return False
        required = ["nickname", "age", "gender", "looking_for", "city", "goal", "interests", "bio", "photo_file_id"]
        if profile["status"] in {"draft", "pending", "rejected"} and all(profile[k] for k in required):
            self.approve_profile(admin_id, user_id, True)
            return True
        return False

    def add_like(self, from_user_id: int, to_user_id: int) -> bool:
        with self.tx() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO likes(from_user_id, to_user_id, created_at) VALUES(?,?,?)",
                (from_user_id, to_user_id, now_iso()),
            )
            # Replaying an already-recorded Like must not farm trust points.
            if cur.rowcount:
                con.execute("UPDATE users SET trust_score = MIN(100, trust_score + 1) WHERE tg_id=?", (from_user_id,))
            reverse = con.execute(
                "SELECT 1 FROM likes WHERE from_user_id=? AND to_user_id=?",
                (to_user_id, from_user_id),
            ).fetchone()
            return bool(reverse)

    def add_like_with_limit(self, from_user_id: int, to_user_id: int, daily_limit: int) -> tuple[bool, bool]:
        """Atomically enforce the daily Like limit and insert one unique Like.

        Returns (matched, created). Existing likes are idempotent and do not
        consume quota or grant trust again.
        """
        with self.tx(immediate=True) as con:
            existing = con.execute("SELECT 1 FROM likes WHERE from_user_id=? AND to_user_id=?", (from_user_id, to_user_id)).fetchone()
            if existing:
                reverse = con.execute("SELECT 1 FROM likes WHERE from_user_id=? AND to_user_id=?", (to_user_id, from_user_id)).fetchone()
                return bool(reverse), False
            count = con.execute("SELECT COUNT(*) AS c FROM likes WHERE from_user_id=? AND date(created_at)=date('now')", (from_user_id,)).fetchone()
            if int(count["c"] if count else 0) >= max(1, int(daily_limit)):
                raise ValueError("daily_like_limit")
            con.execute("INSERT INTO likes(from_user_id,to_user_id,created_at) VALUES(?,?,?)", (from_user_id, to_user_id, now_iso()))
            con.execute("UPDATE users SET trust_score=MIN(100,trust_score+1) WHERE tg_id=?", (from_user_id,))
            reverse = con.execute("SELECT 1 FROM likes WHERE from_user_id=? AND to_user_id=?", (to_user_id, from_user_id)).fetchone()
            return bool(reverse), True

    def add_super_like_with_limit(
        self,
        from_user_id: int,
        to_user_id: int,
        message: str,
        *,
        daily_limit: int,
        gold: bool = False,
        normal_credit_cost: int = 1,
    ) -> bool:
        """Atomically insert a Super Like and consume fallback credits if needed."""
        with self.tx(immediate=True) as con:
            if con.execute("SELECT 1 FROM super_likes WHERE from_user_id=? AND to_user_id=?", (from_user_id, to_user_id)).fetchone():
                return False
            if gold:
                used = con.execute("SELECT COUNT(*) AS c FROM super_likes WHERE from_user_id=? AND date(created_at)=date('now') AND message LIKE '👑 GOLD%'", (from_user_id,)).fetchone()
            else:
                used = con.execute("SELECT COUNT(*) AS c FROM super_likes WHERE from_user_id=? AND date(created_at)=date('now') AND message NOT LIKE '👑 GOLD%'", (from_user_id,)).fetchone()
            needs_credit = int(used["c"] if used else 0) >= max(0, int(daily_limit))
            if needs_credit:
                row = con.execute("SELECT COALESCE(super_like_credits,0) AS normal, COALESCE(gold_super_like_credits,0) AS gold FROM users WHERE tg_id=?", (from_user_id,)).fetchone()
                if not row:
                    raise ValueError("user_not_found")
                if gold and int(row["gold"] or 0) > 0:
                    con.execute("UPDATE users SET gold_super_like_credits=gold_super_like_credits-1 WHERE tg_id=?", (from_user_id,))
                else:
                    cost = max(1, int(normal_credit_cost if gold else 1))
                    if int(row["normal"] or 0) < cost:
                        raise ValueError("insufficient_super_like_credit")
                    con.execute("UPDATE users SET super_like_credits=super_like_credits-? WHERE tg_id=?", (cost, from_user_id))
            con.execute("INSERT INTO super_likes(from_user_id,to_user_id,created_at,message) VALUES(?,?,?,?)", (from_user_id,to_user_id,now_iso(),message[:300]))
            con.execute("UPDATE users SET trust_score=MIN(100,trust_score+2) WHERE tg_id=?", (from_user_id,))
            return True

    def add_skip(self, from_user_id: int, to_user_id: int, *, permanent: bool = False, revisit_days: int = 14) -> None:
        revisit_after = None if permanent else (datetime.now(UTC) + timedelta(days=max(1, min(365, int(revisit_days))))).replace(microsecond=0).isoformat()
        with self.tx() as con:
            con.execute(
                """
                INSERT INTO skips(from_user_id, to_user_id, created_at, revisit_after, permanent)
                VALUES(?,?,?,?,?)
                ON CONFLICT(from_user_id, to_user_id) DO UPDATE SET
                    created_at=excluded.created_at,
                    revisit_after=excluded.revisit_after,
                    permanent=excluded.permanent
                """,
                (from_user_id, to_user_id, now_iso(), revisit_after, 1 if permanent else 0),
            )

    def recycle_skips(self, user_id: int, *, include_permanent: bool = False) -> int:
        with self.tx() as con:
            if include_permanent:
                cur = con.execute("DELETE FROM skips WHERE from_user_id=?", (user_id,))
            else:
                cur = con.execute("DELETE FROM skips WHERE from_user_id=? AND COALESCE(permanent,0)=0", (user_id,))
            return int(cur.rowcount or 0)

    def incoming_likes(self, user_id: int, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT p.*, u.username, u.vip_until, u.trust_score, l.created_at AS liked_at
                FROM likes l
                JOIN profiles p ON p.user_id=l.from_user_id
                JOIN users u ON u.tg_id=l.from_user_id
                WHERE l.to_user_id=?
                  AND p.status='approved'
                  AND u.is_banned=0
                  AND l.from_user_id NOT IN (SELECT to_user_id FROM likes WHERE from_user_id=?)
                  AND l.from_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                ORDER BY l.id DESC LIMIT ?
                """,
                (user_id, user_id, user_id, limit),
            ).fetchall()

    def count_incoming_likes(self, user_id: int) -> int:
        with self.tx() as con:
            row = con.execute(
                """
                SELECT COUNT(*) AS c
                FROM likes l
                JOIN profiles p ON p.user_id=l.from_user_id
                JOIN users u ON u.tg_id=l.from_user_id
                WHERE l.to_user_id=? AND p.status='approved' AND u.is_banned=0
                  AND l.from_user_id NOT IN (SELECT to_user_id FROM likes WHERE from_user_id=?)
                  AND l.from_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                  AND l.from_user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)
                """,
                (user_id, user_id, user_id, user_id),
            ).fetchone()
            return int(row["c"] if row else 0)

    def count_received_likes_history(self, user_id: int) -> int:
        with self.tx() as con:
            row = con.execute(
                """
                SELECT COUNT(*) AS c FROM likes l
                JOIN profiles p ON p.user_id=l.from_user_id
                JOIN users u ON u.tg_id=l.from_user_id
                WHERE l.to_user_id=? AND p.status='approved' AND u.is_banned=0
                  AND l.from_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                  AND l.from_user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)
                  AND l.from_user_id NOT IN (SELECT to_user_id FROM skips WHERE from_user_id=?)
                """,
                (user_id, user_id, user_id, user_id),
            ).fetchone()
            return int(row["c"] if row else 0)

    def count_outgoing_likes(self, user_id: int) -> int:
        with self.tx() as con:
            row = con.execute(
                """
                SELECT COUNT(*) AS c FROM likes l
                JOIN profiles p ON p.user_id=l.to_user_id
                JOIN users u ON u.tg_id=l.to_user_id
                WHERE l.from_user_id=? AND p.status='approved' AND u.is_banned=0
                  AND l.to_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                  AND l.to_user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)
                """,
                (user_id, user_id, user_id),
            ).fetchone()
            return int(row["c"] if row else 0)

    def received_likes_history(self, user_id: int, limit: int = 100, before_id: int | None = None) -> list[sqlite3.Row]:
        limit = max(1, min(200, int(limit)))
        before_sql = "AND l.id<?" if before_id else ""
        params: list[Any] = [user_id, user_id, user_id, user_id, user_id]
        if before_id:
            params.append(int(before_id))
        params.append(limit)
        with self.tx() as con:
            return con.execute(
                f"""
                SELECT p.*, u.public_id, u.username, u.vip_until, u.trust_score,
                       l.id AS like_id, l.created_at AS liked_at,
                       EXISTS(
                           SELECT 1 FROM likes reverse_like
                           WHERE reverse_like.from_user_id=? AND reverse_like.to_user_id=l.from_user_id
                       ) AS matched
                FROM likes l
                JOIN profiles p ON p.user_id=l.from_user_id
                JOIN users u ON u.tg_id=l.from_user_id
                WHERE l.to_user_id=?
                  AND p.status='approved'
                  AND u.is_banned=0
                  AND l.from_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                  AND l.from_user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)
                  AND l.from_user_id NOT IN (SELECT to_user_id FROM skips WHERE from_user_id=?)
                  {before_sql}
                ORDER BY l.id DESC LIMIT ?
                """,
                tuple(params),
            ).fetchall()

    def outgoing_likes(self, user_id: int, limit: int = 100, before_id: int | None = None) -> list[sqlite3.Row]:
        limit = max(1, min(200, int(limit)))
        before_sql = "AND l.id<?" if before_id else ""
        params: list[Any] = [user_id, user_id, user_id, user_id]
        if before_id:
            params.append(int(before_id))
        params.append(limit)
        with self.tx() as con:
            return con.execute(
                f"""
                SELECT p.*, u.public_id, u.username, u.vip_until, u.trust_score,
                       l.id AS like_id, l.created_at AS liked_at,
                       EXISTS(
                           SELECT 1 FROM likes reverse_like
                           WHERE reverse_like.from_user_id=l.to_user_id AND reverse_like.to_user_id=?
                       ) AS matched
                FROM likes l
                JOIN profiles p ON p.user_id=l.to_user_id
                JOIN users u ON u.tg_id=l.to_user_id
                WHERE l.from_user_id=?
                  AND p.status='approved'
                  AND u.is_banned=0
                  AND l.to_user_id NOT IN (SELECT blocked_id FROM blocks WHERE blocker_id=?)
                  AND l.to_user_id NOT IN (SELECT blocker_id FROM blocks WHERE blocked_id=?)
                  {before_sql}
                ORDER BY l.id DESC LIMIT ?
                """,
                tuple(params),
            ).fetchall()

    def create_match_and_chat(self, user_a: int, user_b: int) -> tuple[int, int]:
        u1, u2 = sorted((user_a, user_b))
        with self.tx() as con:
            con.execute(
                "INSERT OR IGNORE INTO matches(user1_id, user2_id, status, created_at) VALUES(?,?, 'active', ?)",
                (u1, u2, now_iso()),
            )
            match = con.execute("SELECT id FROM matches WHERE user1_id=? AND user2_id=?", (u1, u2)).fetchone()
            con.execute(
                "INSERT OR IGNORE INTO chats(match_id, user1_id, user2_id, status, created_at) VALUES(?,?,?, 'active', ?)",
                (match["id"], u1, u2, now_iso()),
            )
            chat = con.execute("SELECT id FROM chats WHERE match_id=?", (match["id"],)).fetchone()
            return match["id"], chat["id"]

    def get_chat(self, chat_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()

    def get_user_chats(
        self,
        user_id: int,
        active_only: bool = True,
        *,
        limit: int = 50,
        before_id: int | None = None,
        archived: bool = False,
    ) -> list[sqlite3.Row]:
        status_sql = "AND c.status='active'" if active_only else ""
        cursor_sql = "AND c.id<?" if before_id is not None else ""
        archive_sql = "AND COALESCE(cus.archived,0)=1" if archived else "AND COALESCE(cus.archived,0)=0"
        params: list[Any] = [user_id, user_id, user_id, user_id, user_id, user_id, user_id, user_id]
        if before_id is not None:
            params.append(int(before_id))
        params.append(max(1, min(200, int(limit))))
        with self.tx() as con:
            return con.execute(
                f"""
                SELECT c.*,
                       CASE WHEN c.user1_id=? THEN c.user2_id ELSE c.user1_id END AS peer_id,
                       p.nickname AS peer_nickname,
                       (SELECT last_active FROM users WHERE tg_id=CASE WHEN c.user1_id=? THEN c.user2_id ELSE c.user1_id END) AS peer_last_active,
                       lm.id AS last_message_id,
                       lm.sender_id AS last_sender_id,
                       lm.text AS last_text,
                       lm.message_type AS last_message_type,
                       lm.created_at AS last_message_at,
                       COALESCE((
                           SELECT COUNT(*) FROM messages m2
                           WHERE m2.chat_id=c.id AND m2.sender_id<>?
                             AND m2.id>COALESCE(cr.last_read_message_id,0)
                       ),0) AS unread_count,
                       COALESCE(cs.message_count,0) AS message_count,
                       COALESCE(cus.archived,0) AS archived,
                       cus.muted_until
                FROM chats c
                LEFT JOIN profiles p ON p.user_id=CASE WHEN c.user1_id=? THEN c.user2_id ELSE c.user1_id END
                LEFT JOIN chat_summaries cs ON cs.chat_id=c.id
                LEFT JOIN messages lm ON lm.id=cs.last_message_id
                LEFT JOIN chat_reads cr ON cr.chat_id=c.id AND cr.user_id=?
                LEFT JOIN chat_user_settings cus ON cus.chat_id=c.id AND cus.user_id=?
                WHERE (c.user1_id=? OR c.user2_id=?) {status_sql} {archive_sql} {cursor_sql}
                ORDER BY COALESCE(lm.id,0) DESC, c.id DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()

    def get_peer_id(self, chat_id: int, user_id: int) -> int | None:
        chat = self.get_chat(chat_id)
        if not chat or chat["status"] != "active":
            return None
        if chat["user1_id"] == user_id:
            return chat["user2_id"]
        if chat["user2_id"] == user_id:
            return chat["user1_id"]
        return None

    def close_chat(self, chat_id: int) -> None:
        with self.tx() as con:
            con.execute("UPDATE chats SET status='closed' WHERE id=?", (chat_id,))

    def add_message(
        self,
        chat_id: int,
        sender_id: int,
        text: str | None,
        message_type: str = "text",
        file_id: str | None = None,
        blocked_contact: bool = False,
        original_message_id: int | None = None,
        *,
        media_scan_status: str | None = None,
        media_scan_reason: str | None = None,
        media_sha256: str | None = None,
        media_bytes: int = 0,
        client_message_id: str | None = None,
    ) -> int:
        with self.tx() as con:
            cur = con.execute(
                """
                INSERT INTO messages(
                    chat_id, sender_id, message_type, text, file_id, blocked_contact,
                    original_message_id, client_message_id, delivered_at, created_at, media_scan_status,
                    media_scan_reason, media_sha256, media_bytes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    chat_id, sender_id, message_type, text, file_id,
                    1 if blocked_contact else 0, original_message_id,
                    (str(client_message_id).strip()[:80] if client_message_id else None), now_iso(), now_iso(),
                    media_scan_status, media_scan_reason, media_sha256,
                    max(0, int(media_bytes or 0)),
                ),
            )
            return int(cur.lastrowid)

    def add_message_with_quota(
        self,
        chat_id: int,
        sender_id: int,
        text: str | None,
        *,
        message_type: str = "text",
        file_id: str | None = None,
        blocked_contact: bool = False,
        media_scan_status: str | None = None,
        media_scan_reason: str | None = None,
        media_sha256: str | None = None,
        media_bytes: int = 0,
        client_message_id: str | None = None,
        original_message_id: int | None = None,
        daily_limit: int,
        per_chat_limit: int,
        bypass_per_chat_limit: bool = False,
    ) -> tuple[int, bool]:
        """Atomically enforce chat/daily quotas and insert one idempotent message.

        Returns (message_id, created). If client_message_id already exists, the
        existing row is returned with created=False and no quota is consumed.
        """
        clean_client_id = str(client_message_id or "").strip()[:80] or None
        with self.tx(immediate=True) as con:
            chat = con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            if not chat or sender_id not in {int(chat["user1_id"]), int(chat["user2_id"])} or str(chat["status"] or "") != "active":
                raise ValueError("chat_unavailable")
            if original_message_id is not None:
                original = con.execute("SELECT id FROM messages WHERE id=? AND chat_id=?", (int(original_message_id), chat_id)).fetchone()
                if not original:
                    raise ValueError("reply_message_invalid")
            if clean_client_id:
                existing = con.execute(
                    "SELECT id FROM messages WHERE chat_id=? AND sender_id=? AND client_message_id=?",
                    (chat_id, sender_id, clean_client_id),
                ).fetchone()
                if existing:
                    return int(existing["id"]), False
            if not bypass_per_chat_limit:
                per_chat = con.execute("SELECT COUNT(*) AS c FROM messages WHERE chat_id=? AND sender_id=?", (chat_id, sender_id)).fetchone()
                if int(per_chat["c"] if per_chat else 0) >= max(1, int(per_chat_limit)):
                    raise ValueError("chat_message_limit")
            daily = con.execute(
                "SELECT COUNT(*) AS c FROM messages WHERE sender_id=? AND datetime(created_at) >= datetime('now','start of day')",
                (sender_id,),
            ).fetchone()
            if int(daily["c"] if daily else 0) >= max(1, int(daily_limit)):
                raise ValueError("daily_message_limit")
            cur = con.execute(
                """
                INSERT INTO messages(
                    chat_id,sender_id,message_type,text,file_id,blocked_contact,
                    original_message_id,client_message_id,delivered_at,created_at,media_scan_status,
                    media_scan_reason,media_sha256,media_bytes
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    chat_id, sender_id, message_type, text, file_id,
                    1 if blocked_contact else 0, original_message_id, clean_client_id, now_iso(), now_iso(),
                    media_scan_status, media_scan_reason, media_sha256,
                    max(0, int(media_bytes or 0)),
                ),
            )
            return int(cur.lastrowid), True

    def set_chat_archived(self, chat_id: int, user_id: int, archived: bool) -> None:
        if self.get_peer_id(chat_id, user_id) is None:
            raise ValueError("chat_unavailable")
        with self.tx(immediate=True) as con:
            con.execute(
                "INSERT INTO chat_user_settings(chat_id,user_id,archived,updated_at) VALUES(?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET archived=excluded.archived,updated_at=excluded.updated_at",
                (chat_id, user_id, 1 if archived else 0, now_iso()),
            )

    def set_chat_muted(self, chat_id: int, user_id: int, minutes: int) -> str | None:
        if self.get_peer_id(chat_id, user_id) is None:
            raise ValueError("chat_unavailable")
        muted_until = None if int(minutes) <= 0 else (datetime.now(UTC)+timedelta(minutes=min(int(minutes), 525600))).replace(microsecond=0).isoformat()
        with self.tx(immediate=True) as con:
            con.execute(
                "INSERT INTO chat_user_settings(chat_id,user_id,muted_until,updated_at) VALUES(?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET muted_until=excluded.muted_until,updated_at=excluded.updated_at",
                (chat_id, user_id, muted_until, now_iso()),
            )
        return muted_until

    def unmatch_chat(self, chat_id: int, user_id: int) -> None:
        with self.tx(immediate=True) as con:
            chat = con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            if not chat or user_id not in {int(chat["user1_id"]), int(chat["user2_id"])}:
                raise ValueError("chat_unavailable")
            con.execute("UPDATE chats SET status='closed',close_reason='unmatch',closed_at=? WHERE id=?", (now_iso(), chat_id))
            if chat["match_id"]:
                con.execute("UPDATE matches SET status='ended' WHERE id=?", (chat["match_id"],))

    def set_message_reaction(self, chat_id: int, message_id: int, user_id: int, emoji: str | None) -> None:
        allowed = {"❤️", "👍", "😂", "😮", "😢", "🔥"}
        with self.tx(immediate=True) as con:
            chat = con.execute("SELECT user1_id,user2_id,status FROM chats WHERE id=?", (chat_id,)).fetchone()
            message = con.execute("SELECT id FROM messages WHERE id=? AND chat_id=?", (message_id, chat_id)).fetchone()
            if not chat or user_id not in {int(chat["user1_id"]), int(chat["user2_id"])} or not message:
                raise ValueError("message_unavailable")
            if not emoji:
                con.execute("DELETE FROM message_reactions WHERE message_id=? AND user_id=?", (message_id, user_id))
                return
            if emoji not in allowed:
                raise ValueError("reaction_invalid")
            con.execute(
                "INSERT INTO message_reactions(message_id,user_id,emoji,created_at) VALUES(?,?,?,?) ON CONFLICT(message_id,user_id) DO UPDATE SET emoji=excluded.emoji,created_at=excluded.created_at",
                (message_id, user_id, emoji, now_iso()),
            )

    def reactions_for_messages(self, message_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        ids = [int(item) for item in message_ids if int(item)>0]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self.tx() as con:
            rows = con.execute(
                f"SELECT message_id,emoji,COUNT(*) AS count FROM message_reactions WHERE message_id IN ({placeholders}) GROUP BY message_id,emoji ORDER BY message_id,emoji",
                tuple(ids),
            ).fetchall()
        result: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            result.setdefault(int(row["message_id"]), []).append({"emoji": row["emoji"], "count": int(row["count"])})
        return result

    def search_chat_messages(self, chat_id: int, user_id: int, query: str, limit: int = 50, before_id: int | None = None) -> list[sqlite3.Row]:
        if self.get_peer_id(chat_id, user_id) is None:
            raise ValueError("chat_unavailable")
        clean = str(query or "").strip()[:200]
        if len(clean) < 2:
            return []
        conditions = ["m.chat_id=?", "m.message_type='text'", "m.text LIKE ? ESCAPE '\\'"]
        escaped = clean.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params: list[Any] = [chat_id, f"%{escaped}%"]
        if before_id is not None:
            conditions.append("m.id<?")
            params.append(int(before_id))
        params.append(max(1, min(int(limit), 100)))
        with self.tx() as con:
            return con.execute(
                f"SELECT m.*,p.nickname AS sender_name,om.text AS original_text,om.message_type AS original_message_type,op.nickname AS original_sender_name FROM messages m LEFT JOIN profiles p ON p.user_id=m.sender_id LEFT JOIN messages om ON om.id=m.original_message_id LEFT JOIN profiles op ON op.user_id=om.sender_id WHERE {' AND '.join(conditions)} ORDER BY m.id DESC LIMIT ?",
                tuple(params),
            ).fetchall()

    def count_chat_messages_by_sender(self, chat_id: int, sender_id: int, text_only: bool = True) -> int:
        with self.tx() as con:
            if text_only:
                row = con.execute(
                    "SELECT COUNT(*) AS c FROM messages WHERE chat_id=? AND sender_id=? AND message_type='text'",
                    (chat_id, sender_id),
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT COUNT(*) AS c FROM messages WHERE chat_id=? AND sender_id=?",
                    (chat_id, sender_id),
                ).fetchone()
            return int(row["c"] if row else 0)

    def chat_message_limit(self) -> int:
        value = self.get_chat_limit_settings().get("per_chat_message_limit", "15")
        try:
            n = int(value)
        except Exception:
            n = 15
        return max(1, min(500, n))

    def set_chat_message_limit(self, admin_id: int, limit: int) -> None:
        limit = max(1, min(500, int(limit)))
        with self.tx() as con:
            con.execute(
                "INSERT INTO chat_limit_settings(key, value, updated_by, updated_at) VALUES('per_chat_message_limit',?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (str(limit), admin_id, now_iso()),
            )
            self._log_admin(con, admin_id, "set_chat_message_limit", None, f"limit={limit}")

    def latest_message_id(self, chat_id: int) -> int:
        with self.tx() as con:
            row = con.execute("SELECT COALESCE(MAX(id),0) AS mid FROM messages WHERE chat_id=?", (chat_id,)).fetchone()
            return int(row["mid"] if row else 0)

    def mark_chat_read(self, chat_id: int, user_id: int) -> None:
        last_id = self.latest_message_id(chat_id)
        with self.tx() as con:
            con.execute(
                "INSERT INTO chat_reads(chat_id, user_id, last_read_message_id, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(chat_id, user_id) DO UPDATE SET last_read_message_id=excluded.last_read_message_id, updated_at=excluded.updated_at",
                (chat_id, user_id, last_id, now_iso()),
            )

    def get_chat_last_preview(self, chat_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                "SELECT * FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT 1",
                (chat_id,),
            ).fetchone()

    def get_recent_chats(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT c.*, p1.nickname AS user1_name, p2.nickname AS user2_name,
                       (SELECT COUNT(*) FROM messages m WHERE m.chat_id=c.id) AS message_count
                FROM chats c
                LEFT JOIN profiles p1 ON p1.user_id=c.user1_id
                LEFT JOIN profiles p2 ON p2.user_id=c.user2_id
                ORDER BY c.id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def get_message(self, message_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                """
                SELECT m.*, p.nickname AS sender_name,
                       om.text AS original_text, om.message_type AS original_message_type,
                       op.nickname AS original_sender_name
                FROM messages m
                LEFT JOIN profiles p ON p.user_id=m.sender_id
                LEFT JOIN messages om ON om.id=m.original_message_id
                LEFT JOIN profiles op ON op.user_id=om.sender_id
                WHERE m.id=?
                """,
                (int(message_id),),
            ).fetchone()

    def get_chat_messages(self, chat_id: int, limit: int = 50, before_id: int | None = None) -> list[sqlite3.Row]:
        limit = max(1, min(200, int(limit)))
        with self.tx() as con:
            if before_id:
                rows = con.execute(
                    """
                    SELECT m.*, p.nickname AS sender_name,
                           om.text AS original_text, om.message_type AS original_message_type,
                           op.nickname AS original_sender_name
                    FROM messages m
                    LEFT JOIN profiles p ON p.user_id=m.sender_id
                    LEFT JOIN messages om ON om.id=m.original_message_id
                    LEFT JOIN profiles op ON op.user_id=om.sender_id
                    WHERE m.chat_id=? AND m.id<?
                    ORDER BY m.id DESC LIMIT ?
                    """,
                    (chat_id, int(before_id), limit),
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT m.*, p.nickname AS sender_name,
                           om.text AS original_text, om.message_type AS original_message_type,
                           op.nickname AS original_sender_name
                    FROM messages m
                    LEFT JOIN profiles p ON p.user_id=m.sender_id
                    LEFT JOIN messages om ON om.id=m.original_message_id
                    LEFT JOIN profiles op ON op.user_id=om.sender_id
                    WHERE m.chat_id=?
                    ORDER BY m.id DESC LIMIT ?
                    """,
                    (chat_id, limit),
                ).fetchall()
            return rows[::-1]

    def get_chat_messages_after(self, chat_id: int, after_id: int, limit: int = 200) -> list[sqlite3.Row]:
        limit = max(1, min(200, int(limit)))
        with self.tx() as con:
            return con.execute(
                """
                SELECT m.*, p.nickname AS sender_name,
                       om.text AS original_text, om.message_type AS original_message_type,
                       op.nickname AS original_sender_name
                FROM messages m
                LEFT JOIN profiles p ON p.user_id=m.sender_id
                LEFT JOIN messages om ON om.id=m.original_message_id
                LEFT JOIN profiles op ON op.user_id=om.sender_id
                WHERE m.chat_id=? AND m.id>?
                ORDER BY m.id ASC LIMIT ?
                """,
                (chat_id, max(0, int(after_id)), limit),
            ).fetchall()

    def admin_chats(self, limit: int = 50, before_id: int | None = None) -> list[sqlite3.Row]:
        limit = max(1, min(100, int(limit)))
        condition = "WHERE c.id<?" if before_id else ""
        params: tuple[Any, ...] = (int(before_id), limit) if before_id else (limit,)
        with self.tx() as con:
            return con.execute(
                f"""
                SELECT c.*, p1.nickname AS user1_name, p2.nickname AS user2_name,
                       u1.last_active AS user1_last_active, u2.last_active AS user2_last_active,
                       COALESCE(cs.message_count,0) AS message_count,
                       lm.id AS last_message_id, lm.text AS last_text, lm.message_type AS last_message_type,
                       lm.created_at AS last_message_at
                FROM chats c
                LEFT JOIN profiles p1 ON p1.user_id=c.user1_id
                LEFT JOIN profiles p2 ON p2.user_id=c.user2_id
                LEFT JOIN users u1 ON u1.tg_id=c.user1_id
                LEFT JOIN users u2 ON u2.tg_id=c.user2_id
                LEFT JOIN chat_summaries cs ON cs.chat_id=c.id
                LEFT JOIN messages lm ON lm.id=cs.last_message_id
                {condition}
                ORDER BY c.id DESC LIMIT ?
                """,
                params,
            ).fetchall()

    def log_admin_chat_view(self, admin_id: int, chat_id: int, throttle_minutes: int = 15) -> bool:
        """Audit a monitor session without writing on every polling request."""
        with self.tx() as con:
            recent = con.execute(
                """
                SELECT id FROM admin_chat_views
                WHERE admin_id=? AND chat_id=?
                  AND datetime(created_at) >= datetime('now', ?)
                ORDER BY id DESC LIMIT 1
                """,
                (admin_id, chat_id, f"-{max(1, int(throttle_minutes))} minutes"),
            ).fetchone()
            if recent:
                return False
            con.execute(
                "INSERT INTO admin_chat_views(admin_id, chat_id, created_at) VALUES(?,?,?)",
                (admin_id, chat_id, now_iso()),
            )
            self._log_admin(con, admin_id, "view_chat", None, f"chat_id={chat_id}")
            return True

    def get_admin_chat_views(self, chat_id: int, limit: int = 10) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute("SELECT * FROM admin_chat_views WHERE chat_id=? ORDER BY id DESC LIMIT ?", (chat_id, limit)).fetchall()

    def add_report(self, reporter_id: int, reported_id: int, chat_id: int | None, reason: str = "گزارش سریع", details: str | None = None) -> int:
        """Create a moderation report without applying automatic punishment.

        One reporter may only keep one open report for the same target/context.
        Trust changes and bans are admin decisions after evidence review.
        """
        if reporter_id == reported_id:
            raise ValueError("گزارش خودت ممکن نیست.")
        with self.tx() as con:
            target = con.execute("SELECT 1 FROM users WHERE tg_id=?", (reported_id,)).fetchone()
            if not target:
                raise ValueError("کاربر گزارش‌شده پیدا نشد.")
            if chat_id is not None:
                chat = con.execute("SELECT user1_id,user2_id FROM chats WHERE id=?", (chat_id,)).fetchone()
                if not chat or reporter_id not in {int(chat["user1_id"]), int(chat["user2_id"])} or reported_id not in {int(chat["user1_id"]), int(chat["user2_id"])}:
                    raise ValueError("این گزارش با گفتگوی انتخاب‌شده مطابقت ندارد.")
            existing = con.execute(
                "SELECT id FROM reports WHERE reporter_id=? AND reported_id=? AND IFNULL(chat_id,0)=IFNULL(?,0) AND status='open'",
                (reporter_id, reported_id, chat_id),
            ).fetchone()
            if existing:
                raise FileExistsError("برای این کاربر یک گزارش باز داری.")
            submitted = int(con.execute(
                "SELECT COUNT(*) AS c FROM reports WHERE reporter_id=? AND datetime(created_at)>=datetime('now','-24 hours')",
                (reporter_id,),
            ).fetchone()["c"])
            if submitted >= 3:
                raise PermissionError("سقف گزارش روزانه پر شده است.")
            cur = con.execute(
                "INSERT INTO reports(reporter_id, reported_id, chat_id, reason, details, status, created_at) VALUES(?,?,?,?,?, 'open', ?)",
                (reporter_id, reported_id, chat_id, reason.strip()[:100], (details or "").strip()[:1000] or None, now_iso()),
            )
            return int(cur.lastrowid)

    def add_block(self, blocker_id: int, blocked_id: int) -> None:
        with self.tx() as con:
            con.execute(
                "INSERT OR IGNORE INTO blocks(blocker_id, blocked_id, created_at) VALUES(?,?,?)",
                (blocker_id, blocked_id, now_iso()),
            )
            con.execute(
                "UPDATE chats SET status='closed' WHERE (user1_id=? AND user2_id=?) OR (user1_id=? AND user2_id=?)",
                (blocker_id, blocked_id, blocked_id, blocker_id),
            )

    def unblock(self, blocker_id: int, blocked_id: int) -> bool:
        """Remove one direction of a block and reopen the chat only when safe."""
        with self.tx() as con:
            con.execute("DELETE FROM blocks WHERE blocker_id=? AND blocked_id=?", (blocker_id, blocked_id))
            reverse = con.execute(
                "SELECT 1 FROM blocks WHERE blocker_id=? AND blocked_id=?",
                (blocked_id, blocker_id),
            ).fetchone()
            users_ok = con.execute(
                "SELECT COUNT(*) AS c FROM users WHERE tg_id IN (?,?) AND is_banned=0",
                (blocker_id, blocked_id),
            ).fetchone()
            active_match = con.execute(
                """
                SELECT 1 FROM matches
                WHERE status='active' AND ((user1_id=? AND user2_id=?) OR (user1_id=? AND user2_id=?))
                LIMIT 1
                """,
                (blocker_id, blocked_id, blocked_id, blocker_id),
            ).fetchone()
            reopened = False
            if not reverse and int(users_ok["c"] if users_ok else 0) == 2 and active_match:
                cur = con.execute(
                    """
                    UPDATE chats SET status='active'
                    WHERE (user1_id=? AND user2_id=?) OR (user1_id=? AND user2_id=?)
                    """,
                    (blocker_id, blocked_id, blocked_id, blocker_id),
                )
                reopened = bool(cur.rowcount)
            return reopened

    def get_blocks(self, blocker_id: int) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT b.*, p.nickname AS blocked_name
                FROM blocks b
                LEFT JOIN profiles p ON p.user_id=b.blocked_id
                WHERE b.blocker_id=?
                ORDER BY b.id DESC
                """,
                (blocker_id,),
            ).fetchall()

    def get_open_reports(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                "SELECT r.*, pr.nickname AS reporter_name, pd.nickname AS reported_name FROM reports r "
                "LEFT JOIN profiles pr ON pr.user_id=r.reporter_id "
                "LEFT JOIN profiles pd ON pd.user_id=r.reported_id "
                "WHERE r.status='open' ORDER BY r.id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    def get_report(self, report_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                "SELECT r.*, pr.nickname AS reporter_name, pd.nickname AS reported_name FROM reports r "
                "LEFT JOIN profiles pr ON pr.user_id=r.reporter_id "
                "LEFT JOIN profiles pd ON pd.user_id=r.reported_id "
                "WHERE r.id=?",
                (report_id,),
            ).fetchone()

    def resolve_report(self, admin_id: int, report_id: int, status: str, result: str = "") -> None:
        if status not in {"resolved", "ignored"}:
            raise ValueError("Invalid report status")
        with self.tx() as con:
            report = con.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
            if not report:
                raise ValueError("گزارش پیدا نشد.")
            con.execute(
                "UPDATE reports SET status=?, result=?, resolved_at=?, resolved_by=? WHERE id=?",
                (status, result, now_iso(), admin_id, report_id),
            )
            self._log_admin(con, admin_id, f"report_{status}", report["reported_id"], f"report_id={report_id};result={result}")

    def create_contact_request(self, chat_id: int, from_user_id: int, to_user_id: int, contact_type: str, contact_value: str) -> int:
        with self.tx() as con:
            cur = con.execute(
                "INSERT INTO contact_requests(chat_id, from_user_id, to_user_id, contact_type, contact_value, status, created_at) VALUES(?,?,?,?,?, 'pending', ?)",
                (chat_id, from_user_id, to_user_id, contact_type, contact_value, now_iso()),
            )
            return int(cur.lastrowid)

    def get_contact_request(self, request_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute("SELECT * FROM contact_requests WHERE id=?", (request_id,)).fetchone()

    def respond_contact_request(self, request_id: int, status: str) -> None:
        with self.tx() as con:
            con.execute("UPDATE contact_requests SET status=?, responded_at=? WHERE id=?", (status, now_iso(), request_id))


    def record_behavior(self, user_id: int | None, event_type: str, target_user_id: int | None = None, meta: str | None = None) -> None:
        with self.tx() as con:
            con.execute("INSERT INTO user_behavior_events(user_id, event_type, target_user_id, meta, created_at) VALUES(?,?,?,?,?)", (user_id, event_type, target_user_id, meta, now_iso()))

    def behavior_stats(self) -> dict[str, int]:
        with self.tx() as con:
            one = lambda q, p=(): int(con.execute(q, p).fetchone()[0])
            return {
                "search_today": one("SELECT COUNT(*) FROM user_behavior_events WHERE event_type='search_view' AND date(created_at)=date('now')"),
                "likes_today": one("SELECT COUNT(*) FROM likes WHERE date(created_at)=date('now')"),
                "super_likes_today": one("SELECT COUNT(*) FROM super_likes WHERE date(created_at)=date('now')"),
                "reports_today": one("SELECT COUNT(*) FROM reports WHERE date(created_at)=date('now')"),
                "matches_today": one("SELECT COUNT(*) FROM matches WHERE date(created_at)=date('now')"),
                "tickets_open": one("SELECT COUNT(*) FROM support_tickets WHERE status!='closed'"),
                "active_users_24h": one("SELECT COUNT(*) FROM users WHERE datetime(last_active)>=datetime('now','-24 hours')"),
            }

    def search_funnel(self) -> dict[str, int]:
        with self.tx() as con:
            one = lambda q, p=(): int(con.execute(q, p).fetchone()[0])
            views = one("SELECT COUNT(*) FROM profile_views WHERE datetime(created_at)>=datetime('now','-24 hours')")
            likes = one("SELECT COUNT(*) FROM likes WHERE datetime(created_at)>=datetime('now','-24 hours')")
            skips = one("SELECT COUNT(*) FROM skips WHERE datetime(created_at)>=datetime('now','-24 hours')")
            matches = one("SELECT COUNT(*) FROM matches WHERE datetime(created_at)>=datetime('now','-24 hours')")
            return {
                "views_24h": views,
                "likes_24h": likes,
                "skips_24h": skips,
                "matches_24h": matches,
                "like_rate_24h": round((likes / views) * 100, 1) if views else 0,
                "match_rate_24h": round((matches / likes) * 100, 1) if likes else 0,
            }

    def get_profile_view_history(self, viewer_id: int, limit: int = 15, before_id: int | None = None) -> list[sqlite3.Row]:
        with self.tx() as con:
            conditions = ["pv.viewer_id=?", "p.status='approved'", "u.is_banned=0", "u.deleted_at IS NULL"]
            params: list[Any] = [viewer_id]
            if before_id is not None:
                conditions.append("pv.id<?")
                params.append(int(before_id))
            params.append(max(1, min(int(limit), 200)))
            return con.execute(f"""
                SELECT pv.id AS view_id, pv.created_at AS viewed_at, p.*, u.username, u.vip_until, u.trust_score, u.last_active
                FROM profile_views pv
                JOIN profiles p ON p.user_id=pv.viewed_id
                JOIN users u ON u.tg_id=pv.viewed_id
                WHERE {' AND '.join(conditions)}
                ORDER BY pv.id DESC LIMIT ?
            """, tuple(params)).fetchall()

    def has_super_like(self, from_user_id: int, to_user_id: int) -> bool:
        with self.tx() as con:
            return bool(con.execute(
                "SELECT 1 FROM super_likes WHERE from_user_id=? AND to_user_id=?",
                (from_user_id, to_user_id),
            ).fetchone())

    def add_super_like(self, from_user_id: int, to_user_id: int, message: str = "") -> bool:
        with self.tx() as con:
            cur = con.execute("INSERT OR IGNORE INTO super_likes(from_user_id, to_user_id, created_at, message) VALUES(?,?,?,?)", (from_user_id, to_user_id, now_iso(), message[:300]))
            if cur.rowcount:
                con.execute("UPDATE users SET trust_score = MIN(100, trust_score + 2) WHERE tg_id=?", (from_user_id,))
            return bool(cur.rowcount)

    def count_today_action(self, table: str, user_col: str, user_id: int) -> int:
        with self.tx() as con:
            if table == "super_likes":
                return int(con.execute("SELECT COUNT(*) AS c FROM super_likes WHERE from_user_id=? AND date(created_at)=date('now')", (user_id,)).fetchone()["c"])
            return self.count_today(table, user_col, user_id)

    def count_today_gold_super_likes(self, user_id: int) -> int:
        with self.tx() as con:
            return int(con.execute("SELECT COUNT(*) AS c FROM super_likes WHERE from_user_id=? AND date(created_at)=date('now') AND message LIKE '👑 GOLD%'", (user_id,)).fetchone()["c"])

    def check_rate_limit(self, user_id: int, action: str, limit: int, seconds: int) -> bool:
        """Atomically consume one slot without deleting other actions' windows."""
        window = max(1, int(seconds))
        max_events = max(1, int(limit))
        clean_action = str(action or "").strip()[:80]
        if not clean_action:
            return False
        with self.tx() as con:
            # Cleaning must be scoped to this action. A short chat window must not
            # erase 24-hour upload/report limits for the same user.
            con.execute(
                "DELETE FROM rate_limits WHERE action=? AND datetime(created_at) < datetime('now', ?)",
                (clean_action, f"-{window} seconds"),
            )
            count = con.execute(
                "SELECT COUNT(*) AS c FROM rate_limits WHERE user_id=? AND action=? AND datetime(created_at) >= datetime('now', ?)",
                (user_id, clean_action, f"-{window} seconds"),
            ).fetchone()["c"]
            if int(count) >= max_events:
                return False
            con.execute("INSERT INTO rate_limits(user_id, action, created_at) VALUES(?,?,?)", (user_id, clean_action, now_iso()))
            return True

    def update_report_details(self, report_id: int, reporter_id: int, details: str) -> None:
        with self.tx() as con:
            con.execute("UPDATE reports SET details=? WHERE id=? AND reporter_id=?", (details.strip()[:1000], report_id, reporter_id))

    def count_today(self, table: str, user_col: str, user_id: int) -> int:
        allowed = {"likes": "from_user_id", "messages": "sender_id"}
        if table not in allowed or allowed[table] != user_col:
            raise ValueError("Invalid count request")
        with self.tx() as con:
            return int(con.execute(
                f"SELECT COUNT(*) AS c FROM {table} WHERE {user_col}=? AND date(created_at)=date('now')",
                (user_id,),
            ).fetchone()["c"])

    def get_user_overview(self, user_id: int) -> dict[str, Any] | None:
        with self.tx() as con:
            user = con.execute("SELECT * FROM users WHERE tg_id=?", (user_id,)).fetchone()
            if not user:
                return None
            profile = con.execute("SELECT * FROM profiles WHERE user_id=?", (user_id,)).fetchone()
            stats = {
                "likes_sent": con.execute("SELECT COUNT(*) FROM likes WHERE from_user_id=?", (user_id,)).fetchone()[0],
                "likes_received": con.execute("SELECT COUNT(*) FROM likes WHERE to_user_id=?", (user_id,)).fetchone()[0],
                "reports_received": con.execute("SELECT COUNT(*) FROM reports WHERE reported_id=?", (user_id,)).fetchone()[0],
                "blocks_received": con.execute("SELECT COUNT(*) FROM blocks WHERE blocked_id=?", (user_id,)).fetchone()[0],
                "messages": con.execute("SELECT COUNT(*) FROM messages WHERE sender_id=?", (user_id,)).fetchone()[0],
                "chats": con.execute("SELECT COUNT(*) FROM chats WHERE user1_id=? OR user2_id=?", (user_id, user_id)).fetchone()[0],
            }
            return {"user": user, "profile": profile, "stats": stats}

    def adjust_trust(self, admin_id: int, user_id: int, delta: int) -> int:
        with self.tx() as con:
            con.execute("UPDATE users SET trust_score = MAX(0, MIN(100, trust_score + ?)) WHERE tg_id=?", (delta, user_id))
            score = con.execute("SELECT trust_score FROM users WHERE tg_id=?", (user_id,)).fetchone()["trust_score"]
            self._log_admin(con, admin_id, "adjust_trust", user_id, f"delta={delta};score={score}")
            return int(score)

    # ---------------- Required join channels ----------------
    def add_required_channel(self, admin_id: int, title: str, chat_ref: str, invite_link: str) -> int:
        if not title.strip() or not chat_ref.strip() or not invite_link.strip():
            raise ValueError("عنوان، شناسه کانال و لینک عضویت الزامی است.")
        with self.tx() as con:
            cur = con.execute(
                "INSERT INTO required_channels(title, chat_ref, invite_link, is_active, verified_count, created_by, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (title.strip(), chat_ref.strip(), invite_link.strip(), 1, 0, admin_id, now_iso(), now_iso()),
            )
            channel_id = int(cur.lastrowid)
            self._log_admin(con, admin_id, "add_required_channel", None, f"channel_id={channel_id};chat_ref={chat_ref};link={invite_link}")
            return channel_id

    def get_required_channels(self, active_only: bool = False) -> list[sqlite3.Row]:
        with self.tx() as con:
            where = "WHERE is_active=1" if active_only else ""
            return con.execute(f"SELECT * FROM required_channels {where} ORDER BY id DESC").fetchall()

    def get_required_channel(self, channel_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute("SELECT * FROM required_channels WHERE id=?", (channel_id,)).fetchone()

    def toggle_required_channel(self, admin_id: int, channel_id: int) -> None:
        with self.tx() as con:
            row = con.execute("SELECT is_active FROM required_channels WHERE id=?", (channel_id,)).fetchone()
            if not row:
                raise ValueError("کانال پیدا نشد.")
            new_value = 0 if row["is_active"] else 1
            con.execute("UPDATE required_channels SET is_active=?, updated_at=? WHERE id=?", (new_value, now_iso(), channel_id))
            self._log_admin(con, admin_id, "toggle_required_channel", None, f"channel_id={channel_id};is_active={new_value}")

    def delete_required_channel(self, admin_id: int, channel_id: int) -> None:
        with self.tx() as con:
            con.execute("DELETE FROM required_channels WHERE id=?", (channel_id,))
            self._log_admin(con, admin_id, "delete_required_channel", None, f"channel_id={channel_id}")

    def mark_required_channel_join(self, channel_id: int, user_id: int) -> bool:
        with self.tx() as con:
            try:
                con.execute(
                    "INSERT INTO required_channel_joins(channel_id, user_id, verified_at) VALUES(?,?,?)",
                    (channel_id, user_id, now_iso()),
                )
                con.execute("UPDATE required_channels SET verified_count=verified_count+1, updated_at=? WHERE id=?", (now_iso(), channel_id))
                return True
            except sqlite3.IntegrityError:
                return False

    def user_joined_required_channels(self, user_id: int) -> set[int]:
        with self.tx() as con:
            return {int(r["channel_id"]) for r in con.execute("SELECT channel_id FROM required_channel_joins WHERE user_id=?", (user_id,)).fetchall()}

    # ---------------- Discounts and CRM ----------------
    def get_marketing_setting(self, key: str, default: str = "") -> str:
        with self.tx() as con:
            row = con.execute("SELECT value FROM marketing_settings WHERE key=?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_marketing_setting(self, admin_id: int, key: str, value: str) -> None:
        allowed = {
            "inactive_days", "inactive_discount_percent",
            "like_reward_threshold", "like_reward_percent", "auto_like_reward_enabled",
            "auto_inactive_enabled", "vip_expiry_days", "vip_expiry_discount_percent",
            "chat_retention_days",
        }
        if key not in allowed:
            raise ValueError("تنظیمات معتبر نیست.")
        with self.tx() as con:
            con.execute(
                "INSERT INTO marketing_settings(key, value, updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, str(value), now_iso()),
            )
            self._log_admin(con, admin_id, "set_marketing_setting", None, f"{key}={value}")

    def marketing_settings(self) -> dict[str, str]:
        with self.tx() as con:
            rows = con.execute("SELECT key, value FROM marketing_settings").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def create_discount_code(self, admin_id: int, percent: int, assigned_user_id: int | None = None, reason: str = "manual") -> sqlite3.Row:
        if percent not in {5, 10, 20}:
            raise ValueError("درصد تخفیف فقط ۵، ۱۰ یا ۲۰ است.")
        import secrets, string
        alphabet = string.ascii_uppercase + string.digits
        with self.tx() as con:
            for _ in range(20):
                code = "VIP" + "".join(secrets.choice(alphabet) for _ in range(8))
                try:
                    cur = con.execute(
                        "INSERT INTO discount_codes(code, percent, assigned_user_id, status, reason, created_by, created_at) VALUES(?,?,?,?,?,?,?)",
                        (code, percent, assigned_user_id, "active", reason, admin_id, now_iso()),
                    )
                    self._log_admin(con, admin_id, "create_discount_code", assigned_user_id, f"code={code};percent={percent};reason={reason}")
                    return con.execute("SELECT * FROM discount_codes WHERE id=?", (int(cur.lastrowid),)).fetchone()
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("ساخت کد تخفیف ناموفق بود.")

    def get_discount_codes(self, limit: int = 30) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute("SELECT * FROM discount_codes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def record_crm_event(self, user_id: int | None, event_type: str, meta: str | None = None) -> None:
        with self.tx() as con:
            con.execute("INSERT INTO crm_events(user_id, event_type, meta, created_at) VALUES(?,?,?,?)", (user_id, event_type, meta, now_iso()))

    def crm_dashboard(self) -> dict[str, int]:
        inactive_days = int(self.get_marketing_setting("inactive_days", "7"))
        with self.tx() as con:
            def one(q: str, args=()) -> int:
                return int(con.execute(q, args).fetchone()[0])
            return {
                "total_users": one("SELECT COUNT(*) FROM users"),
                "new_today": one("SELECT COUNT(*) FROM users WHERE date(created_at)=date('now')"),
                "active_24h": one("SELECT COUNT(*) FROM users WHERE datetime(last_active) >= datetime('now','-1 day')"),
                "inactive": one("SELECT COUNT(*) FROM users WHERE is_banned=0 AND (last_active IS NULL OR datetime(last_active) < datetime('now', ?))", (f"-{inactive_days} days",)),
                "vip_users": one("SELECT COUNT(*) FROM users WHERE vip_until IS NOT NULL AND datetime(vip_until)>datetime('now')"),
                "discount_active": one("SELECT COUNT(*) FROM discount_codes WHERE status='active'"),
                "discount_total": one("SELECT COUNT(*) FROM discount_codes"),
                "join_channels": one("SELECT COUNT(*) FROM required_channels"),
                "join_verified": one("SELECT COUNT(*) FROM required_channel_joins"),
            }

    def inactive_users(self, days: int, limit: int = 50) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                "SELECT u.*, p.nickname FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id WHERE u.is_banned=0 AND (u.last_active IS NULL OR datetime(u.last_active) < datetime('now', ?)) ORDER BY u.last_active ASC LIMIT ?",
                (f"-{days} days", limit),
            ).fetchall()

    def random_users(self, limit: int, exclude_vip: bool = False) -> list[sqlite3.Row]:
        where = "WHERE is_banned=0"
        if exclude_vip:
            where += " AND (vip_until IS NULL OR datetime(vip_until)<=datetime('now'))"
        with self.tx() as con:
            return con.execute(f"SELECT * FROM users {where} ORDER BY RANDOM() LIMIT ?", (limit,)).fetchall()

    def recent_users(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute("SELECT u.*, p.nickname, p.status FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id ORDER BY u.created_at DESC LIMIT ?", (limit,)).fetchall()

    def top_liked_users(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                "SELECT u.tg_id, u.username, u.first_name, p.nickname, COUNT(l.id) AS likes_received FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id LEFT JOIN likes l ON l.to_user_id=u.tg_id GROUP BY u.tg_id ORDER BY likes_received DESC, u.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

    def likes_received_count(self, user_id: int) -> int:
        with self.tx() as con:
            return int(con.execute("SELECT COUNT(*) FROM likes WHERE to_user_id=?", (user_id,)).fetchone()[0])

    def acquire_automation_lock(self, user_id: int, lock_key: str) -> bool:
        with self.tx() as con:
            try:
                con.execute("INSERT INTO automation_locks(user_id, lock_key, created_at) VALUES(?,?,?)", (user_id, lock_key, now_iso()))
                return True
            except sqlite3.IntegrityError:
                return False

    # ---------------- Payments ----------------
    def get_payment_settings(self) -> dict[str, str]:
        with self.tx() as con:
            rows = con.execute("SELECT key, value FROM payment_settings").fetchall()
            return {str(r["key"]): str(r["value"]) for r in rows}

    def set_payment_setting(self, admin_id: int, key: str, value: str) -> None:
        allowed = {
            "card_number", "card_holder", "usdt_trc20_wallet", "trx_wallet", "payment_note",
            "card_enabled", "usdt_trc20_enabled", "trx_enabled",
        }
        if key not in allowed:
            raise ValueError("تنظیمات پرداخت معتبر نیست.")
        clean_value = str(value).strip()
        if key.endswith("_enabled"):
            clean_value = "1" if clean_value in {"1", "true", "True", "on", "روشن", "فعال"} else "0"
        elif not clean_value:
            raise ValueError("مقدار نمی‌تواند خالی باشد.")
        with self.tx() as con:
            con.execute(
                "INSERT INTO payment_settings(key, value, updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, clean_value, now_iso()),
            )
            self._log_admin(con, admin_id, "set_payment_setting", None, f"{key}=updated")

    def get_chat_limit_settings(self) -> dict[str, str]:
        with self.tx() as con:
            rows = con.execute("SELECT key, value FROM chat_limit_settings").fetchall()
            data = {str(r["key"]): str(r["value"]) for r in rows}
        defaults = {
            "contact_info": "1", "photo": "0", "video": "1", "voice": "1", "audio": "1",
            "document": "1", "sticker": "1", "gif": "1", "location": "1",
            "contact_card": "1", "video_note": "1",
            "per_chat_message_limit": "15",
        }
        defaults.update(data)
        return defaults

    def chat_limit_enabled(self, key: str) -> bool:
        return self.get_chat_limit_settings().get(key, "1") == "1"

    def set_chat_limit(self, admin_id: int, key: str, enabled: bool) -> None:
        allowed = {
            "contact_info", "photo", "video", "voice", "audio", "document",
            "sticker", "gif", "location", "contact_card", "video_note",
        }
        if key not in allowed:
            raise ValueError("نوع محدودیت معتبر نیست.")
        with self.tx() as con:
            con.execute(
                "INSERT INTO chat_limit_settings(key, value, updated_by, updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                (key, "1" if enabled else "0", admin_id, now_iso()),
            )
            self._log_admin(con, admin_id, "set_chat_limit", None, f"{key}={'1' if enabled else '0'}")

    def toggle_chat_limit(self, admin_id: int, key: str) -> bool:
        new_value = not self.chat_limit_enabled(key)
        self.set_chat_limit(admin_id, key, new_value)
        return new_value

    def payment_method_enabled(self, method: str) -> bool:
        mapping = {"card": "card_enabled", "usdt_trc20": "usdt_trc20_enabled", "trx": "trx_enabled"}
        key = mapping.get(method)
        if not key:
            return False
        settings = self.get_payment_settings()
        return settings.get(key, "1") == "1"

    def toggle_payment_method(self, admin_id: int, method: str) -> bool:
        mapping = {"card": "card_enabled", "usdt_trc20": "usdt_trc20_enabled", "trx": "trx_enabled"}
        key = mapping.get(method)
        if not key:
            raise ValueError("روش پرداخت معتبر نیست.")
        current = self.get_payment_settings().get(key, "1") == "1"
        new_value = "0" if current else "1"
        self.set_payment_setting(admin_id, key, new_value)
        return new_value == "1"

    def get_discount_code(self, code: str, user_id: int | None = None) -> sqlite3.Row | None:
        clean = str(code or "").strip().upper()
        if not clean:
            return None
        with self.tx() as con:
            if user_id is None:
                return con.execute("SELECT * FROM discount_codes WHERE code=?", (clean,)).fetchone()
            return con.execute(
                "SELECT * FROM discount_codes WHERE code=? AND status='active' AND (assigned_user_id IS NULL OR assigned_user_id=?)",
                (clean, user_id),
            ).fetchone()

    def mark_discount_used(self, code: str, user_id: int) -> None:
        clean = str(code or "").strip().upper()
        if not clean:
            return
        with self.tx() as con:
            row = con.execute("SELECT * FROM discount_codes WHERE code=? AND status IN ('active','reserved')", (clean,)).fetchone()
            if not row:
                return
            con.execute("UPDATE discount_codes SET status='used', used_by=?, used_at=? WHERE code=?", (user_id, now_iso(), clean))

    def create_payment_receipt(
        self,
        user_id: int,
        plan_id: int | None,
        payment_method: str,
        receipt_file_id: str | None,
        note: str | None,
        discount_code: str | None = None,
        amount_toman: int = 0,
        amount_usdt: float = 0.0,
        amount_trx: float = 0.0,
        final_toman: int = 0,
        final_usdt: float = 0.0,
        final_trx: float = 0.0,
        discount_percent: int = 0,
        tx_hash: str | None = None,
        ticket_id: int | None = None,
        payment_network: str | None = None,
        ticket_category_id: int | None = None,
        ticket_subject: str | None = None,
        ticket_message: str | None = None,
    ) -> int:
        if payment_method not in {"card", "usdt_trc20", "trx", "other"}:
            raise ValueError("روش پرداخت معتبر نیست.")
        network = str(payment_network or payment_method).strip().lower()[:32]
        clean_hash = str(tx_hash or "").strip().lower() or None
        with self.tx(immediate=True) as con:
            # Release abandoned discount reservations and rate-limit receipt spam.
            con.execute(
                "UPDATE discount_codes SET status='active', used_by=NULL, used_at=NULL, reserved_at=NULL "
                "WHERE status='reserved' AND reserved_at IS NOT NULL "
                "AND datetime(reserved_at) < datetime('now','-24 hours')"
            )
            con.execute(
                "DELETE FROM rate_limits WHERE action='payment_receipt_submit' "
                "AND datetime(created_at) < datetime('now','-1 day')"
            )
            submitted = con.execute(
                "SELECT COUNT(*) AS c FROM rate_limits WHERE user_id=? AND action='payment_receipt_submit' "
                "AND datetime(created_at) >= datetime('now','-1 day')",
                (user_id,),
            ).fetchone()
            if int(submitted['c'] if submitted else 0) >= 5:
                raise ValueError("payment_receipt_rate_limit")
            if clean_hash:
                duplicate = con.execute("SELECT id FROM payment_receipts WHERE payment_network=? AND LOWER(TRIM(tx_hash))=?", (network, clean_hash)).fetchone()
                if duplicate:
                    raise ValueError("این هش تراکنش قبلاً برای یک رسید دیگر ثبت شده است.")
            if ticket_id is None and ticket_category_id is not None:
                category = con.execute(
                    "SELECT id FROM support_ticket_categories WHERE id=? AND is_active=1",
                    (int(ticket_category_id),),
                ).fetchone()
                if not category:
                    raise ValueError("payment_ticket_category_invalid")
                created_at = now_iso()
                ticket_cur = con.execute(
                    "INSERT INTO support_tickets(user_id,category_id,status,subject,created_at,updated_at,last_user_response_at) VALUES(?,?, 'open', ?, ?, ?, ?)",
                    (user_id, int(ticket_category_id), str(ticket_subject or "Payment")[:160], created_at, created_at, created_at),
                )
                ticket_id = int(ticket_cur.lastrowid)
                con.execute(
                    "INSERT INTO support_ticket_messages(ticket_id,sender_id,sender_role,message_type,text,file_id,created_at) VALUES(?,?, 'user', ?, ?, ?, ?)",
                    (ticket_id, user_id, "photo" if receipt_file_id else "text", str(ticket_message or note or "")[:2000] or None, receipt_file_id, created_at),
                )
            cur = con.execute(
                """
                INSERT INTO payment_receipts(
                    user_id, plan_id, payment_method, payment_network, discount_code, status, receipt_file_id, note, created_at,
                    amount_toman, amount_usdt, amount_trx, final_toman, final_usdt, final_trx,
                    discount_percent, tx_hash, ticket_id
                ) VALUES(?,?,?,?,?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id, plan_id, payment_method, network, str(discount_code or "").upper() or None, receipt_file_id, note, now_iso(),
                    int(amount_toman or 0), float(amount_usdt or 0), float(amount_trx or 0),
                    int(final_toman or 0), float(final_usdt or 0), float(final_trx or 0),
                    int(discount_percent or 0), clean_hash, ticket_id,
                ),
            )
            receipt_id = int(cur.lastrowid)
            con.execute(
                "INSERT INTO rate_limits(user_id,action,created_at) VALUES(?,?,?)",
                (user_id, "payment_receipt_submit", now_iso()),
            )
            if discount_code:
                clean_code = str(discount_code).strip().upper()
                row = con.execute(
                    "SELECT * FROM discount_codes WHERE code=? AND status='active' AND (assigned_user_id IS NULL OR assigned_user_id=?)",
                    (clean_code, user_id),
                ).fetchone()
                if row:
                    # Reserve the discount while the receipt is pending. It becomes used only after admin approval.
                    con.execute("UPDATE discount_codes SET status='reserved', used_by=?, used_at=NULL, reserved_at=? WHERE code=?", (user_id, now_iso(), clean_code))
            return receipt_id

    def get_pending_payment_receipts(self, limit: int = 30) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                "SELECT pr.*, vp.title AS plan_title, vp.days, vp.price_toman, vp.price_usdt, vp.price_trx, p.nickname FROM payment_receipts pr LEFT JOIN vip_plans vp ON vp.id=pr.plan_id LEFT JOIN profiles p ON p.user_id=pr.user_id WHERE pr.status='pending' ORDER BY pr.id DESC LIMIT ?",
                (limit,),
            ).fetchall()

    def get_payment_receipt(self, receipt_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                "SELECT pr.*, vp.title AS plan_title, vp.days, vp.price_toman, vp.price_usdt, vp.price_trx, p.nickname FROM payment_receipts pr LEFT JOIN vip_plans vp ON vp.id=pr.plan_id LEFT JOIN profiles p ON p.user_id=pr.user_id WHERE pr.id=?",
                (receipt_id,),
            ).fetchone()

    def review_payment_receipt(self, admin_id: int, receipt_id: int, status: str, result_note: str = "") -> None:
        if status == "approved":
            self.approve_payment_receipt(admin_id, receipt_id, result_note or "approved_by_admin")
            return
        if status != "rejected":
            raise ValueError("وضعیت رسید معتبر نیست.")
        with self.tx(immediate=True) as con:
            row = con.execute("SELECT * FROM payment_receipts WHERE id=?", (receipt_id,)).fetchone()
            if not row:
                raise ValueError("رسید پیدا نشد.")
            if str(row["status"] or "") != "pending":
                raise ValueError("این رسید قبلاً بررسی شده است.")
            cur = con.execute("UPDATE payment_receipts SET status='rejected', reviewed_by=?, reviewed_at=?, result_note=? WHERE id=? AND status='pending'", (admin_id, now_iso(), result_note, receipt_id))
            if cur.rowcount != 1:
                raise ValueError("رسید همزمان توسط ادمین دیگری بررسی شد.")
            if row["discount_code"]:
                clean_code = str(row["discount_code"]).strip().upper()
                con.execute(
                    "UPDATE discount_codes SET status='active', used_by=NULL, used_at=NULL, reserved_at=NULL WHERE code=? AND status='reserved' AND used_by=?",
                    (clean_code, row["user_id"]),
                )
            self._log_admin(con, admin_id, "payment_rejected", row["user_id"], f"receipt_id={receipt_id}")

    # ---------------- Support tickets ----------------
    def get_ticket_categories(self, active_only: bool = True) -> list[sqlite3.Row]:
        with self.tx() as con:
            where = "WHERE is_active=1" if active_only else ""
            return con.execute(f"SELECT * FROM support_ticket_categories {where} ORDER BY id ASC").fetchall()

    def add_ticket_category(self, admin_id: int, title: str) -> int:
        title = str(title).strip()
        if len(title) < 2 or len(title) > 50:
            raise ValueError("عنوان دسته باید بین ۲ تا ۵۰ کاراکتر باشد.")
        with self.tx() as con:
            cur = con.execute("INSERT INTO support_ticket_categories(title, is_active, created_at) VALUES(?,1,?)", (title, now_iso()))
            category_id = int(cur.lastrowid)
            self._log_admin(con, admin_id, "add_ticket_category", None, f"category_id={category_id};title={title}")
            return category_id

    def toggle_ticket_category(self, admin_id: int, category_id: int) -> None:
        with self.tx() as con:
            row = con.execute("SELECT * FROM support_ticket_categories WHERE id=?", (category_id,)).fetchone()
            if not row:
                raise ValueError("دسته پیدا نشد.")
            new_value = 0 if row["is_active"] else 1
            con.execute("UPDATE support_ticket_categories SET is_active=? WHERE id=?", (new_value, category_id))
            self._log_admin(con, admin_id, "toggle_ticket_category", None, f"category_id={category_id};is_active={new_value}")

    def create_ticket(self, user_id: int, category_id: int, subject: str = "") -> int:
        subject = str(subject or "").strip()[:120]
        with self.tx() as con:
            category = con.execute("SELECT id FROM support_ticket_categories WHERE id=? AND is_active=1", (category_id,)).fetchone()
            if not category:
                raise ValueError("دسته‌بندی پشتیبانی معتبر نیست.")
            cur = con.execute(
                "INSERT INTO support_tickets(user_id, category_id, status, subject, created_at, updated_at) VALUES(?,?, 'open', ?, ?, ?)",
                (user_id, category_id, subject, now_iso(), now_iso()),
            )
            return int(cur.lastrowid)

    def add_ticket_message(self, ticket_id: int, sender_id: int, sender_role: str, text: str | None = None, file_id: str | None = None, message_type: str = "text") -> int:
        if sender_role not in {"user", "admin"}:
            raise ValueError("نقش فرستنده معتبر نیست.")
        if message_type not in {"text", "photo"}:
            raise ValueError("فقط متن و عکس در تیکت پشتیبانی پشتیبانی می‌شود.")
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            if ticket["status"] == "closed":
                raise ValueError("این تیکت بسته شده است.")
            cur = con.execute(
                "INSERT INTO support_ticket_messages(ticket_id, sender_id, sender_role, message_type, text, file_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (ticket_id, sender_id, sender_role, message_type, text, file_id, now_iso()),
            )
            if sender_role == "admin":
                con.execute("UPDATE support_tickets SET updated_at=?, last_admin_response_at=? WHERE id=?", (now_iso(), now_iso(), ticket_id))
            else:
                con.execute("UPDATE support_tickets SET updated_at=?, last_user_response_at=? WHERE id=?", (now_iso(), now_iso(), ticket_id))
            return int(cur.lastrowid)

    def get_ticket(self, ticket_id: int) -> sqlite3.Row | None:
        with self.tx() as con:
            return con.execute(
                "SELECT t.*, c.title AS category_title, p.nickname, u.username, u.first_name FROM support_tickets t LEFT JOIN support_ticket_categories c ON c.id=t.category_id LEFT JOIN profiles p ON p.user_id=t.user_id LEFT JOIN users u ON u.tg_id=t.user_id WHERE t.id=?",
                (ticket_id,),
            ).fetchone()

    def get_ticket_messages(self, ticket_id: int, limit: int = 30, before_id: int | None = None) -> list[sqlite3.Row]:
        with self.tx() as con:
            conditions = ["ticket_id=?"]
            params: list[Any] = [ticket_id]
            if before_id is not None:
                conditions.append("id<?")
                params.append(int(before_id))
            params.append(max(1, min(int(limit), 500)))
            rows = con.execute(
                f"SELECT * FROM support_ticket_messages WHERE {' AND '.join(conditions)} ORDER BY id DESC LIMIT ?",
                tuple(params),
            ).fetchall()
            return list(reversed(rows))

    def list_tickets(self, status: str | None = None, category_id: int | None = None, user_id: int | None = None, priority: str | None = None, assigned_admin_id: int | None = None, unassigned: bool = False, limit: int = 30, before_id: int | None = None) -> list[sqlite3.Row]:
        conditions = []
        params: list[Any] = []
        if status:
            conditions.append("t.status=?")
            params.append(status)
        if category_id:
            conditions.append("t.category_id=?")
            params.append(category_id)
        if user_id:
            conditions.append("t.user_id=?")
            params.append(user_id)
        if priority:
            conditions.append("t.priority=?")
            params.append(priority)
        if assigned_admin_id:
            conditions.append("t.assigned_admin_id=?")
            params.append(assigned_admin_id)
        if unassigned:
            conditions.append("t.assigned_admin_id IS NULL")
        if before_id is not None:
            conditions.append("t.id<?")
            params.append(int(before_id))
        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        params.append(max(1, min(int(limit), 500)))
        with self.tx() as con:
            return con.execute(
                f"SELECT t.*, c.title AS category_title, p.nickname, u.username, u.first_name, (SELECT COUNT(*) FROM support_ticket_messages m WHERE m.ticket_id=t.id) AS message_count FROM support_tickets t LEFT JOIN support_ticket_categories c ON c.id=t.category_id LEFT JOIN profiles p ON p.user_id=t.user_id LEFT JOIN users u ON u.tg_id=t.user_id {where} ORDER BY t.id DESC LIMIT ?",
                tuple(params),
            ).fetchall()

    def close_ticket(self, admin_id: int, ticket_id: int) -> None:
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            con.execute("UPDATE support_tickets SET status='closed', closed_at=?, closed_by=?, updated_at=? WHERE id=?", (now_iso(), admin_id, now_iso(), ticket_id))
            self._log_admin(con, admin_id, "close_ticket", ticket["user_id"], f"ticket_id={ticket_id}")

    def reopen_ticket(self, admin_id: int, ticket_id: int) -> None:
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            con.execute("UPDATE support_tickets SET status='open', closed_at=NULL, closed_by=NULL, updated_at=? WHERE id=?", (now_iso(), ticket_id))
            self._log_admin(con, admin_id, "reopen_ticket", ticket["user_id"], f"ticket_id={ticket_id}")

    def update_ticket_status(self, admin_id: int, ticket_id: int, status: str) -> None:
        allowed = {"open", "reviewing", "waiting_user", "closed"}
        if status not in allowed:
            raise ValueError("وضعیت تیکت معتبر نیست.")
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            if status == "closed":
                con.execute("UPDATE support_tickets SET status=?, closed_at=?, closed_by=?, updated_at=? WHERE id=?", (status, now_iso(), admin_id, now_iso(), ticket_id))
            else:
                con.execute("UPDATE support_tickets SET status=?, closed_at=NULL, closed_by=NULL, updated_at=? WHERE id=?", (status, now_iso(), ticket_id))
            self._log_admin(con, admin_id, "update_ticket_status", ticket["user_id"], f"ticket_id={ticket_id};status={status}")

    def update_ticket_priority(self, admin_id: int, ticket_id: int, priority: str) -> None:
        allowed = {"low", "normal", "high", "urgent"}
        if priority not in allowed:
            raise ValueError("اولویت معتبر نیست.")
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            con.execute("UPDATE support_tickets SET priority=?, updated_at=? WHERE id=?", (priority, now_iso(), ticket_id))
            self._log_admin(con, admin_id, "update_ticket_priority", ticket["user_id"], f"ticket_id={ticket_id};priority={priority}")

    def set_ticket_internal_note(self, admin_id: int, ticket_id: int, note: str) -> None:
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            con.execute("UPDATE support_tickets SET internal_note=?, updated_at=? WHERE id=?", (str(note).strip()[:1000], now_iso(), ticket_id))
            self._log_admin(con, admin_id, "set_ticket_internal_note", ticket["user_id"], f"ticket_id={ticket_id}")


    def assign_ticket(self, admin_id: int, ticket_id: int, target_admin_id: int | None) -> None:
        with self.tx() as con:
            ticket = con.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,)).fetchone()
            if not ticket:
                raise ValueError("تیکت پیدا نشد.")
            con.execute("UPDATE support_tickets SET assigned_admin_id=?, updated_at=? WHERE id=?", (target_admin_id, now_iso(), ticket_id))
            self._log_admin(con, admin_id, "assign_ticket", ticket["user_id"], f"ticket_id={ticket_id};assigned={target_admin_id}")

    def search_tickets(self, query: str, limit: int = 30) -> list[sqlite3.Row]:
        q = str(query or "").strip()[:120]
        conditions = []
        params: list[Any] = []
        if q:
            like = f"%{q}%"
            conditions.append("(CAST(t.id AS TEXT)=? OR CAST(t.user_id AS TEXT)=? OR t.subject LIKE ? OR c.title LIKE ? OR EXISTS (SELECT 1 FROM support_ticket_messages m WHERE m.ticket_id=t.id AND m.text LIKE ?))")
            params.extend([q, q, like, like, like])
        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        params.append(limit)
        with self.tx() as con:
            return con.execute(
                f"SELECT t.*, c.title AS category_title, p.nickname, u.username, u.first_name, (SELECT COUNT(*) FROM support_ticket_messages m WHERE m.ticket_id=t.id) AS message_count FROM support_tickets t LEFT JOIN support_ticket_categories c ON c.id=t.category_id LEFT JOIN profiles p ON p.user_id=t.user_id LEFT JOIN users u ON u.tg_id=t.user_id {where} ORDER BY t.updated_at DESC LIMIT ?",
                tuple(params),
            ).fetchall()

    def report_context_messages(self, report_id: int, limit: int = 8) -> list[sqlite3.Row]:
        report = self.get_report(report_id)
        if not report or not report["chat_id"]:
            return []
        return self.get_chat_messages(int(report["chat_id"]), limit)

    def ticket_dashboard(self, admin_id: int | None = None) -> dict[str, int]:
        with self.tx() as con:
            one = lambda q, p=(): int(con.execute(q, p).fetchone()[0])
            return {
                "all": one("SELECT COUNT(*) FROM support_tickets"),
                "open": one("SELECT COUNT(*) FROM support_tickets WHERE status='open'"),
                "reviewing": one("SELECT COUNT(*) FROM support_tickets WHERE status='reviewing'"),
                "waiting_user": one("SELECT COUNT(*) FROM support_tickets WHERE status='waiting_user'"),
                "closed": one("SELECT COUNT(*) FROM support_tickets WHERE status='closed'"),
                "urgent": one("SELECT COUNT(*) FROM support_tickets WHERE priority='urgent' AND status!='closed'"),
                "unassigned": one("SELECT COUNT(*) FROM support_tickets WHERE assigned_admin_id IS NULL AND status!='closed'"),
                "mine": one("SELECT COUNT(*) FROM support_tickets WHERE assigned_admin_id=? AND status!='closed'", (admin_id or 0,)),
            }

    def users_incomplete_profiles(self, limit: int = 50) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT u.tg_id, u.first_name, u.username, u.created_at, u.last_active, p.status, p.nickname
                FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id
                WHERE u.is_admin=0 AND u.is_banned=0 AND (p.user_id IS NULL OR p.status IN ('draft','pending','rejected'))
                ORDER BY u.created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def vip_expiring_users(self, days: int = 3, limit: int = 50) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT u.tg_id, u.first_name, u.username, u.vip_until, p.nickname
                FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id
                WHERE u.is_banned=0 AND u.vip_until IS NOT NULL
                  AND datetime(u.vip_until)>datetime('now')
                  AND datetime(u.vip_until)<=datetime('now', ?)
                ORDER BY datetime(u.vip_until) ASC LIMIT ?
                """,
                (f"+{int(days)} days", limit),
            ).fetchall()

    def vip_expired_users(self, limit: int = 50) -> list[sqlite3.Row]:
        with self.tx() as con:
            return con.execute(
                """
                SELECT u.tg_id, u.first_name, u.username, u.vip_until, p.nickname
                FROM users u LEFT JOIN profiles p ON p.user_id=u.tg_id
                WHERE u.is_banned=0 AND u.vip_until IS NOT NULL AND datetime(u.vip_until)<=datetime('now')
                ORDER BY datetime(u.vip_until) DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def purge_old_chat_messages(self, admin_id: int | None, days: int) -> int:
        days = int(days)
        if days < 1:
            raise ValueError("روز نگهداری باید حداقل ۱ باشد.")
        with self.tx() as con:
            cur = con.execute(
                """
                DELETE FROM messages
                WHERE datetime(created_at) < datetime('now', ?)
                  AND chat_id NOT IN (SELECT chat_id FROM reports WHERE chat_id IS NOT NULL AND status='open')
                """,
                (f"-{days} days",),
            )
            deleted = int(cur.rowcount or 0)
            if admin_id is not None:
                self._log_admin(con, admin_id, "purge_old_chat_messages", None, f"days={days};deleted={deleted}")
            return deleted

    def accept_rules(self, user_id: int, version: str) -> None:
        with self.tx() as con:
            con.execute("UPDATE users SET rules_version=?, rules_accepted_at=? WHERE tg_id=?", (version, now_iso(), user_id))

    def support_stats(self) -> dict[str, int]:
        with self.tx() as con:
            def one(q: str) -> int:
                return int(con.execute(q).fetchone()[0])
            return {
                "open": one("SELECT COUNT(*) FROM support_tickets WHERE status='open'"),
                "closed": one("SELECT COUNT(*) FROM support_tickets WHERE status='closed'"),
                "categories": one("SELECT COUNT(*) FROM support_ticket_categories"),
                "payment_receipts": one("SELECT COUNT(*) FROM payment_receipts WHERE status='pending'"),
            }

    def stats(self) -> dict[str, int]:
        with self.tx() as con:
            def one(q: str) -> int:
                return int(con.execute(q).fetchone()[0])
            return {
                "users": one("SELECT COUNT(*) FROM users"),
                "approved_profiles": one("SELECT COUNT(*) FROM profiles WHERE status='approved'"),
                "pending_profiles": one("SELECT COUNT(*) FROM profiles WHERE status='pending'"),
                "disabled_profiles": one("SELECT COUNT(*) FROM profiles WHERE status='disabled'"),
                "banned_users": one("SELECT COUNT(*) FROM users WHERE is_banned=1"),
                "vip_users": one("SELECT COUNT(*) FROM users WHERE vip_until IS NOT NULL AND datetime(vip_until)>datetime('now')"),
                "matches": one("SELECT COUNT(*) FROM matches"),
                "active_chats": one("SELECT COUNT(*) FROM chats WHERE status='active'"),
                "messages": one("SELECT COUNT(*) FROM messages"),
                "open_reports": one("SELECT COUNT(*) FROM reports WHERE status='open'"),
                "blocked_media": one("SELECT COUNT(*) FROM messages WHERE message_type LIKE '%blocked%'"),
                "required_channels": one("SELECT COUNT(*) FROM required_channels"),
                "discount_codes": one("SELECT COUNT(*) FROM discount_codes"),
                "crm_events": one("SELECT COUNT(*) FROM crm_events"),
                "support_open": one("SELECT COUNT(*) FROM support_tickets WHERE status='open'"),
                "payment_pending": one("SELECT COUNT(*) FROM payment_receipts WHERE status='pending'"),
            }

    def all_user_ids(self) -> list[int]:
        with self.tx() as con:
            return [int(r["tg_id"]) for r in con.execute("SELECT tg_id FROM users WHERE is_banned=0").fetchall()]

    def checkpoint(self, *, truncate: bool = False) -> tuple[int, int, int]:
        mode = "TRUNCATE" if truncate else "PASSIVE"
        with self._maintenance_lock:
            with closing(self._connect()) as con:
                row = con.execute(f"PRAGMA wal_checkpoint({mode})").fetchone()
                return tuple(int(value or 0) for value in row[:3]) if row else (0, 0, 0)

    @staticmethod
    def _invariant_counts(con: sqlite3.Connection) -> dict[str, int]:
        checks = {
            "self_relationships": """
                SELECT
                    (SELECT COUNT(*) FROM likes WHERE from_user_id=to_user_id) +
                    (SELECT COUNT(*) FROM skips WHERE from_user_id=to_user_id) +
                    (SELECT COUNT(*) FROM blocks WHERE blocker_id=blocked_id) +
                    (SELECT COUNT(*) FROM super_likes WHERE from_user_id=to_user_id) +
                    (SELECT COUNT(*) FROM matches WHERE user1_id=user2_id)
            """,
            "invalid_chat_match": """
                SELECT COUNT(*) FROM chats c WHERE c.match_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM matches m WHERE m.id=c.match_id
                    AND ((m.user1_id=c.user1_id AND m.user2_id=c.user2_id)
                      OR (m.user1_id=c.user2_id AND m.user2_id=c.user1_id))
                )
            """,
            "invalid_message_sender": """
                SELECT COUNT(*) FROM messages m WHERE NOT EXISTS (
                    SELECT 1 FROM chats c WHERE c.id=m.chat_id AND m.sender_id IN (c.user1_id,c.user2_id)
                )
            """,
            "invalid_reply_reference": """
                SELECT COUNT(*) FROM messages m WHERE m.original_message_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM messages om WHERE om.id=m.original_message_id AND om.chat_id=m.chat_id
                )
            """,
            "invalid_chat_reads": """
                SELECT COUNT(*) FROM chat_reads cr WHERE NOT EXISTS (
                    SELECT 1 FROM chats c WHERE c.id=cr.chat_id AND cr.user_id IN (c.user1_id,c.user2_id)
                )
            """,
            "invalid_chat_settings": """
                SELECT COUNT(*) FROM chat_user_settings cus WHERE NOT EXISTS (
                    SELECT 1 FROM chats c WHERE c.id=cus.chat_id AND cus.user_id IN (c.user1_id,c.user2_id)
                )
            """,
            "invalid_reactions": """
                SELECT COUNT(*) FROM message_reactions mr WHERE NOT EXISTS (
                    SELECT 1 FROM messages m JOIN chats c ON c.id=m.chat_id
                    WHERE m.id=mr.message_id AND mr.user_id IN (c.user1_id,c.user2_id)
                )
            """,
            "invalid_report_chat": """
                SELECT COUNT(*) FROM reports r WHERE r.chat_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM chats c WHERE c.id=r.chat_id
                    AND r.reporter_id IN (c.user1_id,c.user2_id)
                    AND r.reported_id IN (c.user1_id,c.user2_id)
                )
            """,
            "invalid_receipt_ticket": """
                SELECT COUNT(*) FROM payment_receipts pr WHERE pr.ticket_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM support_tickets st WHERE st.id=pr.ticket_id AND st.user_id=pr.user_id
                )
            """,
        }
        return {name: int(con.execute(sql).fetchone()[0]) for name, sql in checks.items()}

    def health_report(self) -> dict[str, Any]:
        with closing(self._connect()) as con:
            quick = con.execute("PRAGMA quick_check").fetchone()
            foreign_key_issue = con.execute("PRAGMA foreign_key_check").fetchone()
            page_count = int(con.execute("PRAGMA page_count").fetchone()[0])
            page_size = int(con.execute("PRAGMA page_size").fetchone()[0])
            freelist = int(con.execute("PRAGMA freelist_count").fetchone()[0])
            user_version = int(con.execute("PRAGMA user_version").fetchone()[0])
            application_id = int(con.execute("PRAGMA application_id").fetchone()[0])
            invariants = self._invariant_counts(con)
        wal_path = Path(self.path + "-wal") if not self._is_memory else None
        quick_ok = bool(quick and str(quick[0]).lower() == "ok")
        schema_ok = user_version == SCHEMA_VERSION
        application_ok = application_id == DATABASE_APPLICATION_ID
        invariants_ok = not any(invariants.values())
        return {
            "ok": quick_ok and foreign_key_issue is None and schema_ok and application_ok and invariants_ok,
            "quick_check": str(quick[0]) if quick else "missing",
            "foreign_key_check": "ok" if foreign_key_issue is None else tuple(foreign_key_issue),
            "database_bytes": page_count * page_size,
            "free_pages": freelist,
            "wal_bytes": wal_path.stat().st_size if wal_path and wal_path.exists() else 0,
            "schema_version": user_version,
            "expected_schema_version": SCHEMA_VERSION,
            "application_id": application_id,
            "application_id_ok": application_ok,
            "invariants_ok": invariants_ok,
            "invariants": invariants,
        }

    def readiness_report(self) -> dict[str, Any]:
        """Cheap health probe for frequent platform readiness checks.

        Full integrity and foreign-key checks are intentionally reserved for
        startup and scheduled maintenance because they can become expensive as
        the message database grows.
        """
        with closing(self._connect()) as con:
            probe = con.execute("SELECT 1 AS ok").fetchone()
            journal_mode = str(con.execute("PRAGMA journal_mode").fetchone()[0]).lower()
            user_version = int(con.execute("PRAGMA user_version").fetchone()[0])
            application_id = int(con.execute("PRAGMA application_id").fetchone()[0])
            page_count = int(con.execute("PRAGMA page_count").fetchone()[0])
            page_size = int(con.execute("PRAGMA page_size").fetchone()[0])
        expected_journal = "memory" if self._is_memory else "wal"
        return {
            "ok": bool(
                probe and int(probe["ok"]) == 1
                and journal_mode == expected_journal
                and user_version == SCHEMA_VERSION
                and application_id == DATABASE_APPLICATION_ID
            ),
            "journal_mode": journal_mode,
            "schema_version": user_version,
            "expected_schema_version": SCHEMA_VERSION,
            "application_id": application_id,
            "database_bytes": page_count * page_size,
        }

    def cleanup_operational_data(self, *, log_days: int = 90, behavior_days: int = 180) -> dict[str, int]:
        """Trim operational telemetry without deleting user chat history."""
        with self.tx(immediate=True) as con:
            deleted: dict[str, int] = {}
            for table, column, days in (
                ("rate_limits", "created_at", 2),
                ("auth_exchanges", "last_seen", 1),
                ("admin_chat_views", "created_at", 30),
                ("admin_logs", "created_at", max(7, int(log_days))),
                ("user_behavior_events", "created_at", max(30, int(behavior_days))),
                ("crm_events", "created_at", max(30, int(behavior_days))),
            ):
                cur = con.execute(f"DELETE FROM {table} WHERE datetime({column}) < datetime('now', ?)", (f"-{days} days",))
                deleted[table] = int(cur.rowcount or 0)
        with self.tx(immediate=True) as con:
            cur = con.execute(
                "UPDATE discount_codes SET status='active', used_by=NULL, used_at=NULL, reserved_at=NULL "
                "WHERE status='reserved' AND reserved_at IS NOT NULL "
                "AND datetime(reserved_at) < datetime('now','-24 hours')"
            )
            deleted["expired_discount_reservations"] = int(cur.rowcount or 0)
        deleted["deleted_accounts"] = self.purge_expired_deleted_accounts(limit=200)
        return deleted

    def foreign_key_audit(self) -> list[tuple[Any, ...]]:
        with closing(self._connect()) as con:
            return [tuple(row) for row in con.execute("PRAGMA foreign_key_check").fetchall()]

    def optimize(self) -> None:
        with self._maintenance_lock:
            with closing(self._connect()) as con:
                con.execute("PRAGMA optimize")
                con.execute("PRAGMA wal_checkpoint(PASSIVE)")
                con.commit()

    def backup_database(self, out_dir: str | Path, keep: int = 14) -> Path:
        """Create an atomic, transaction-consistent SQLite backup including WAL changes."""
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime('%Y%m%d_%H%M%S_%f')
        out_path = out_dir / f"dostino_backup_{stamp}.sqlite3"
        temp_path = out_path.with_suffix('.sqlite3.tmp')
        try:
            with self._maintenance_lock:
                source = self._connect()
                destination = sqlite3.connect(temp_path)
                try:
                    source.backup(destination, pages=256, sleep=0.01)
                    result = destination.execute("PRAGMA integrity_check").fetchone()
                    foreign_key_issue = destination.execute("PRAGMA foreign_key_check").fetchone()
                    backup_schema = int(destination.execute("PRAGMA user_version").fetchone()[0])
                    backup_app_id = int(destination.execute("PRAGMA application_id").fetchone()[0])
                    if not result or str(result[0]).lower() != "ok" or foreign_key_issue is not None:
                        raise RuntimeError(f"Backup validation failed: integrity={result}; foreign_key={foreign_key_issue}")
                    if backup_schema != SCHEMA_VERSION or backup_app_id != DATABASE_APPLICATION_ID:
                        raise RuntimeError(
                            f"Backup identity mismatch: schema={backup_schema}; application_id={backup_app_id}"
                        )
                    destination.commit()
                finally:
                    destination.close()
                    source.close()
            os.replace(temp_path, out_path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            out_path.unlink(missing_ok=True)
            raise
        # Stream the checksum so very large message databases do not get loaded
        # into RAM during backup verification.
        digest_builder = hashlib.sha256()
        with out_path.open("rb") as backup_file:
            for chunk in iter(lambda: backup_file.read(1024 * 1024), b""):
                digest_builder.update(chunk)
        digest = digest_builder.hexdigest()
        checksum_path = out_path.with_suffix(out_path.suffix + ".sha256")
        checksum_tmp = checksum_path.with_suffix(checksum_path.suffix + ".tmp")
        checksum_tmp.write_text(digest + "  " + out_path.name + "\n", encoding="utf-8")
        os.replace(checksum_tmp, checksum_path)
        hmac_secret = os.getenv("BACKUP_HMAC_SECRET", "").encode("utf-8")
        hmac_path = out_path.with_suffix(out_path.suffix + ".hmac")
        if hmac_secret:
            signature = hmac.new(hmac_secret, digest.encode("ascii"), hashlib.sha256).hexdigest()
            hmac_tmp = hmac_path.with_suffix(hmac_path.suffix + ".tmp")
            hmac_tmp.write_text(signature + "\n", encoding="utf-8")
            os.replace(hmac_tmp, hmac_path)
        else:
            hmac_path.unlink(missing_ok=True)
        backups = sorted(out_dir.glob("dostino_backup_*.sqlite3"), key=lambda item: item.stat().st_mtime, reverse=True)
        for old in backups[max(1, int(keep)):]:
            old.unlink(missing_ok=True)
            old.with_suffix(old.suffix + ".sha256").unlink(missing_ok=True)
            old.with_suffix(old.suffix + ".hmac").unlink(missing_ok=True)
        return out_path

    def verify_backup(self, backup_path: str | Path) -> dict[str, Any]:
        path = Path(backup_path)
        if not path.is_file():
            raise FileNotFoundError(path)
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as con:
            integrity = con.execute("PRAGMA integrity_check").fetchone()
            foreign_key_issue = con.execute("PRAGMA foreign_key_check").fetchone()
            user_version = int(con.execute("PRAGMA user_version").fetchone()[0])
            application_id = int(con.execute("PRAGMA application_id").fetchone()[0])
            core_tables = {
                str(row[0]) for row in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('users','profiles','messages','schema_migrations')"
                ).fetchall()
            }
        digest_builder = hashlib.sha256()
        with path.open("rb") as backup_file:
            for chunk in iter(lambda: backup_file.read(1024 * 1024), b""):
                digest_builder.update(chunk)
        checksum_path = path.with_suffix(path.suffix + ".sha256")
        expected = checksum_path.read_text(encoding="utf-8").strip().split()[0] if checksum_path.exists() else ""
        actual = digest_builder.hexdigest()
        integrity_ok = bool(integrity and str(integrity[0]).lower() == "ok")
        checksum_ok = bool(expected) and hmac.compare_digest(expected, actual)
        schema_compatible = MIN_COMPATIBLE_SCHEMA_VERSION <= user_version <= SCHEMA_VERSION
        legacy_identity = application_id == 0 and user_version < SCHEMA_VERSION
        identity_ok = schema_compatible and (application_id == DATABASE_APPLICATION_ID or legacy_identity)
        core_tables_ok = {"users", "profiles", "messages"}.issubset(core_tables)
        migration_required = user_version != SCHEMA_VERSION or application_id != DATABASE_APPLICATION_ID or "schema_migrations" not in core_tables
        hmac_secret = os.getenv("BACKUP_HMAC_SECRET", "").encode("utf-8")
        hmac_path = path.with_suffix(path.suffix + ".hmac")
        hmac_ok = True
        if hmac_secret:
            expected_hmac = hmac_path.read_text(encoding="utf-8").strip() if hmac_path.exists() else ""
            actual_hmac = hmac.new(hmac_secret, actual.encode("ascii"), hashlib.sha256).hexdigest()
            hmac_ok = bool(expected_hmac) and hmac.compare_digest(expected_hmac, actual_hmac)
        return {
            "ok": integrity_ok and foreign_key_issue is None and checksum_ok and hmac_ok and identity_ok and core_tables_ok,
            "integrity_check": str(integrity[0]) if integrity else "missing",
            "foreign_key_check": "ok" if foreign_key_issue is None else tuple(foreign_key_issue),
            "checksum_ok": checksum_ok,
            "hmac_ok": hmac_ok,
            "sha256": actual,
            "schema_version": user_version,
            "application_id": application_id,
            "identity_ok": identity_ok,
            "schema_compatible": schema_compatible,
            "legacy_identity": legacy_identity,
            "migration_required": migration_required,
            "core_tables_ok": core_tables_ok,
            "bytes": path.stat().st_size,
        }

    def _log_admin(self, con: sqlite3.Connection, admin_id: int, action: str, target_user_id: int | None, meta: str | None) -> None:
        con.execute(
            "INSERT INTO admin_logs(admin_id, action, target_user_id, meta, created_at) VALUES(?,?,?,?,?)",
            (admin_id, action, target_user_id, meta, now_iso()),
        )

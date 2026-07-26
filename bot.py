from __future__ import annotations

import asyncio
import html
import logging
import tempfile
from pathlib import Path
from typing import Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, ReplyKeyboardRemove, MenuButtonWebApp, WebAppInfo
from telegram.constants import ParseMode
from telegram.error import BadRequest, Forbidden
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import settings
from database import Database
from keyboards import (
    accept_rules_keyboard,
    admin_chat_keyboard,
    admin_menu,
    admin_profile_review,
    admin_photo_review,
    admin_report_actions,
    admin_reports_keyboard,
    admin_select_vip_plan_keyboard,
    admin_user_keyboard,
    admin_vip_keyboard,
    admin_vip_plan_manage_keyboard,
    admin_vip_plans_keyboard,
    admin_required_join_keyboard,
    admin_discounts_keyboard,
    automation_settings_keyboard,
    crm_keyboard,
    discount_percent_keyboard,
    required_join_user_keyboard,
    block_list_keyboard,
    chat_controls,
    chat_space_keyboard,
    contact_consent_keyboard,
    contact_type_keyboard,
    delete_confirm_keyboard,
    edit_profile_keyboard,
    filter_gender_keyboard,
    filter_settings_keyboard,
    gender_keyboard,
    incoming_like_actions,
    looking_for_keyboard,
    main_menu,
    profile_actions,
    settings_keyboard,
    language_keyboard,
    skip_photo_keyboard,
    user_vip_plans_keyboard,
    yes_no_keyboard,
    payment_methods_keyboard,
    payment_receipt_actions,
    payment_receipts_keyboard,
    payment_settings_keyboard,
    support_home_keyboard,
    support_categories_keyboard,
    user_tickets_keyboard,
    ticket_user_actions,
    admin_tickets_keyboard,
    admin_ticket_actions,
    admin_ticket_categories_keyboard,
    admin_access_home_keyboard,
    admin_access_list_keyboard,
    admin_access_detail_keyboard,
    admin_panel_settings_keyboard,
    admin_chat_limits_keyboard,
    report_reasons_keyboard,
    admin_photo_reject_reasons_keyboard,
    super_like_templates_keyboard,
    miniapp_button,
    admin_ticket_filters_keyboard,
    CHAT_LIMIT_LABELS,
    ADMIN_PERMISSION_LABELS,
)
from moderation import detect_contact_info, normalize_contact_value, strip_disallowed_contact
from translations import TRANSLATIONS

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("dating_bot_pro")

db = Database(settings.db_path)
RULES_VERSION = "2026-07-v2.0"

RULES_TEXT = """
سلام 👋
به ربات دوست‌یابی خوش آمدی.

قوانین مهم:
1) استفاده فقط برای افراد ۱۸ سال به بالا مجاز است.
2) ارسال مستقیم آیدی، شماره، لینک، تبلیغ و اطلاعات تماس در چت ناشناس ممنوع است.
3) ارسال یا درخواست آیدی، شماره، لینک و اطلاعات تماس در دوستینو غیرفعال است و موارد متنی به‌صورت خودکار حذف می‌شوند.
4) چت‌ها و پیام‌های مسدودشده برای امنیت، رسیدگی به گزارش‌ها و مدیریت تخلف در سیستم ثبت می‌شوند و ادمین امکان بررسی دارد.
5) ارسال عکس، ویدیو، ویس، فایل، استیکر، گیف، لوکیشن و کانتکت داخل چت کاربران طبق تنظیمات ادمین کنترل می‌شود.
6) عکس پروفایل فقط بعد از تأیید ادمین روی پروفایل نمایش داده می‌شود.
7) مزاحمت، توهین، اسپم، جعل هویت و محتوای نامناسب باعث بن می‌شود.

برای ادامه، قوانین را قبول کن و تأیید کن که بالای ۱۸ سال هستی.
"""

RULES_TEXT_EN = """
Hello 👋
Welcome to Dostino.

Important rules:
1) This bot is only for users aged 18+.
2) Directly sending Telegram IDs, phone numbers, links, ads, or contact details in anonymous chat is not allowed.
3) Sending or requesting IDs, phone numbers, links, and contact details is disabled; text contact details are removed automatically.
4) Chats and blocked messages may be stored for safety, reports, and moderation; admins can review them.
5) Photos, videos, voice messages, files, stickers, GIFs, locations, and contact cards in user chats are controlled by admin settings.
6) Profile photos are visible only after admin approval.
7) Harassment, insults, spam, impersonation, scams, and inappropriate content may lead to a ban.

To continue, accept the rules and confirm that you are over 18.
"""

PRIVACY_TEXT = """
📜 قوانین و حریم خصوصی

• استفاده از ربات فقط برای ۱۸+ مجاز است.
• چت‌ها ناشناس هستند و آیدی تلگرام دو طرف به‌صورت مستقیم نمایش داده نمی‌شود.
• ارسال شماره، آیدی، لینک و تبلیغ در چت حذف می‌شود.
• اشتراک‌گذاری آیدی، شماره، لینک و اطلاعات تماس در دوستینو غیرفعال است.
• ادمین برای امنیت، رسیدگی به گزارش‌ها، جلوگیری از فیک‌اکانت و سوءاستفاده به چت‌ها و لاگ تخلف‌ها دسترسی دارد.
• ارسال عکس در چت فقط در صورت فعال‌بودن این قابلیت توسط ادمین مجاز است؛ سایر فایل‌ها و اطلاعات تماس مسدود هستند.
• عکس پروفایل قبل از نمایش عمومی برای ادمین ارسال می‌شود و فقط پس از تأیید روی پروفایل قرار می‌گیرد. عکس‌های +18، برهنگی، خشونت، تبلیغات، شماره/آیدی/لینک یا تصویر نامعتبر رد می‌شوند.
• برای استفاده از ربات ممکن است عضویت در کانال‌های مشخص‌شده توسط ادمین الزامی باشد.
• کدهای تخفیف روی قیمت پلن VIP اعمال می‌شوند و رسید پرداخت داخل تیکت ثبت می‌شود.
• روش‌های پرداخت کارت، USDT/TRC20 و TRX را ادمین می‌تواند جداگانه فعال یا غیرفعال کند.
• کاربر می‌تواند پروفایل را غیرفعال کند، بلاک‌ها را مدیریت کند یا حسابش را حذف کند.
"""

PRIVACY_TEXT_EN = """
📜 Rules & Privacy

• Dostino is only available to users aged 18 and over.
• Chats are anonymous; the Telegram IDs of both users are not shown directly.
• Phone numbers, handles, links, and advertising are removed from chat messages.
• Sharing handles, phone numbers, links, and contact details is disabled in Dostino.
• For safety, report handling, fake-account prevention, and abuse investigations, authorized admins may review chats and moderation logs.
• Photo messages are available only when enabled by an admin; other files and contact details remain blocked.
• Profile photos are sent for admin review before public display. 18+ content, nudity, violence, advertising, phone numbers, handles, links, or invalid images are rejected.
• Access may require membership in channels selected by the admin.
• Discount codes may apply to VIP plans, and payment receipts are stored with support tickets for review.
• Card, USDT/TRC20, and TRX payment methods can be enabled or disabled separately by the admin.
• Users can disable their profile, manage blocked users, or permanently delete their account.
"""

PROFILE_PHOTO_POLICY_TEXT = """
📸 قوانین عکس پروفایل

برای تأیید سریع‌تر، لطفاً فقط یک عکس واضح، واقعی و محترمانه ارسال کن.

عکس نباید شامل موارد زیر باشد:
• محتوای +18، برهنگی یا تصویر تحریک‌آمیز
• خشونت، توهین یا محتوای آزاردهنده
• تبلیغات، لوگو، لینک، شماره تماس یا آیدی تلگرام
• عکس شخص دیگر بدون اجازه، تصویر جعلی یا عکس نامرتبط

پس از ارسال، عکس برای ادمین فرستاده می‌شود و فقط بعد از تأیید روی پروفایلت نمایش داده می‌شود. در صورت رد شدن، پیام رد عکس برایت ارسال می‌شود و می‌توانی عکس مناسب‌تری بفرستی.
"""

PROFILE_PHOTO_POLICY_TEXT_EN = """
📸 Profile photo rules

For faster approval, please send a clear, real, respectful photo of yourself.

Your photo must not include:
• 18+ content, nudity, or sexually suggestive images
• Violence, insults, or harmful content
• Ads, logos, links, phone numbers, or Telegram IDs
• Another person’s photo without permission, fake images, or unrelated pictures

After sending, your photo will be reviewed by admins. It will be added to your profile only after approval. If it is rejected, you will receive the rejection reason and can send a better photo.
"""


class SimpleUpdate:
    def __init__(self, message, user):
        self.effective_message = message
        self.effective_user = user


def esc(value: Any) -> str:
    return html.escape(str(value or "-"))


def user_id(update: Update | SimpleUpdate) -> int:
    if update.effective_user is None:
        raise RuntimeError("No effective_user")
    return update.effective_user.id


ADMIN_TEXT_PERMISSIONS = {
    "📊 آمار کلی": "stats",
    "👥 مدیریت VIP": "vip",
    "👤 مدیریت کاربران": "users",
    "💬 مشاهده چت‌ها": "chats",
    "🖼 بررسی پروفایل‌ها": "profiles",
    "⚠️ گزارش‌ها": "reports",
    "🔗 عضویت اجباری": "required_join",
    "🎟 کد تخفیف": "discounts",
    "🧩 CRM و اتوماسیون": "crm",
    "🎫 تیکت‌ها": "tickets",
    "📢 پیام همگانی": "broadcast",
    "💳 رسیدهای پرداخت": "payments",
    "📦 خروجی دیتابیس": "export",
    "🧑‍💼 مدیریت ادمین‌ها": "admins",
    "🛡 محدودیت چت": "chat_limits",
    "🧱 مدیریت پنل‌ها": "panels",
}

ADMIN_CALLBACK_PERMISSION_PREFIXES = [
    ("chatlimit_", "chat_limits"),
    ("panel_", "panels"),
    ("admin_access_", "admins"),
    ("payment_", "payments"),
    ("payment", "payments"),
    ("admin_ticket", "tickets"),
    ("admin_user", "users"),
    ("admin_chat", "chats"),
    ("admin_report", "reports"),
    ("admin_join", "required_join"),
    ("discount_", "discounts"),
    ("crm_", "crm"),
    ("admin_photo", "profiles"),
    ("admin_profile", "profiles"),
    ("admin_vip", "vip"),
    ("admin_plan", "vip"),
]

ALL_ADMIN_PERMISSIONS = tuple(ADMIN_PERMISSION_LABELS.keys())


def is_owner_admin(uid: int) -> bool:
    return uid in settings.admin_ids


def is_admin(uid: int) -> bool:
    return is_owner_admin(uid) or db.is_admin(uid)


def has_admin_permission(uid: int, permission: str) -> bool:
    if is_owner_admin(uid):
        return True
    if permission == "stats" and db.is_admin(uid):
        # Every added admin may open the panel and see basic statistics unless explicitly non-admin.
        return True
    return db.has_admin_permission(uid, permission)


def permission_for_admin_callback(data: str) -> str | None:
    if data == "noop":
        return None
    for prefix, permission in ADMIN_CALLBACK_PERMISSION_PREFIXES:
        if data.startswith(prefix):
            return permission
    return None


async def deny_admin_permission(update: Update | SimpleUpdate, permission: str) -> None:
    label = ADMIN_PERMISSION_LABELS.get(permission, permission)
    await update.effective_message.reply_text(f"⛔ به بخش «{label}» دسترسی نداری. از مالک ربات بخواه این دسترسی را برایت فعال کند.")


def admin_ids_for(permission: str) -> list[int]:
    ids = set(settings.admin_ids)
    ids.update(db.admins_with_permission(permission))
    return sorted(ids)


def admin_keyboard_for(uid: int) -> Any:
    enabled = db.enabled_admin_panel_keys()
    if has_admin_permission(uid, "panels"):
        enabled.add("panels")
    return admin_menu(enabled)


def is_admin_panel_available(panel_key: str) -> bool:
    if panel_key == "panels":
        return True
    return db.is_admin_panel_enabled(panel_key)


async def deny_disabled_panel(update: Update | SimpleUpdate, panel_key: str) -> None:
    label = ADMIN_PERMISSION_LABELS.get(panel_key, panel_key)
    await update.effective_message.reply_text(f"⛔ پنل «{label}» فعلاً غیرفعال است. از بخش مدیریت پنل‌ها می‌توانی دوباره فعالش کنی.")


CANCEL_TEXTS = {"❌ لغو عملیات", "❌ Cancel", "لغو", "انصراف", "cancel", "/cancel"}
BACK_TEXTS = {"🔙 برگشت", "🔙 Back", "برگشت", "back"}


def _has_active_admin_operation(context: ContextTypes.DEFAULT_TYPE) -> bool:
    admin_keys = {
        "admin_state", "vip_target", "plan_draft", "editing_plan_id", "discount_percent",
        "admin_reply_ticket_id", "editing_admin_id", "panel_context",
    }
    return any(key in context.user_data for key in admin_keys)


def _clear_current_operation(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.clear()


async def send_home_menu(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, text: str = "منوی اصلی") -> None:
    uid = user_id(update)
    await update.effective_message.reply_text(text, reply_markup=menu_for(uid))


async def send_admin_menu(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, text: str = "🛠 پنل مدیریت") -> None:
    uid = user_id(update)
    if is_admin(uid):
        await update.effective_message.reply_text(text, reply_markup=admin_keyboard_for(uid))
    else:
        await send_home_menu(update, context, "منوی اصلی")


async def cancel_current_operation(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, *, text: str = "✅ عملیات فعلی لغو شد.") -> None:
    uid = user_id(update)
    was_admin_context = _has_active_admin_operation(context) or context.user_data.get("menu_context") == "admin"
    _clear_current_operation(context)
    if was_admin_context and is_admin(uid):
        await update.effective_message.reply_text(text, reply_markup=admin_keyboard_for(uid))
    else:
        await update.effective_message.reply_text(text, reply_markup=menu_for(uid))


async def back_current_operation(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    was_admin_context = _has_active_admin_operation(context) or context.user_data.get("menu_context") == "admin"
    _clear_current_operation(context)
    if was_admin_context and is_admin(uid):
        await update.effective_message.reply_text("🔙 برگشتی به پنل مدیریت.", reply_markup=admin_keyboard_for(uid))
    else:
        await update.effective_message.reply_text("🔙 برگشتی به منوی اصلی.", reply_markup=menu_for(uid))


def active_payment_methods_text(payment_settings: dict[str, str], lang: str = "fa") -> str:
    labels = []
    if payment_settings.get("card_enabled", "1") == "1":
        labels.append("Card transfer" if lang == "en" else "کارت به کارت")
    if payment_settings.get("usdt_trc20_enabled", "0") == "1":
        labels.append("USDT/TRC20")
    if payment_settings.get("trx_enabled", "0") == "1":
        labels.append("TRX")
    return (", ".join(labels) if lang == "en" else "، ".join(labels)) if labels else ("No payment method is active" if lang == "en" else "فعلاً هیچ روش پرداختی فعال نیست")



TEXTS = {
    "search_need_profile_fa": "هنوز پروفایل کامل نداری. /start را بزن و ثبت‌نام را کامل کن.",
    "search_need_profile_en": "Your profile is not complete yet. Send /start and finish registration.",
    "miniapp_not_configured_fa": "✨ مینی‌اپ آماده است، اما لینک آن هنوز در Railway تنظیم نشده. متغیر MINIAPP_URL را با لینک HTTPS مینی‌اپ قرار بده.",
    "miniapp_not_configured_en": "✨ The Mini App is ready, but its URL is not configured yet. Set MINIAPP_URL in Railway to your HTTPS mini app link.",
}
TEXTS.update(TRANSLATIONS)

def tr(uid: int, key: str, **kwargs) -> str:
    lang = lang_of(uid) if 'lang_of' in globals() else 'fa'
    text = TEXTS.get(f"{key}_{lang}") or TEXTS.get(f"{key}_fa") or key
    return text.format(**kwargs)

def lang_of(uid: int) -> str:
    return db.get_user_language(uid)


def has_selected_language(uid: int) -> bool:
    try:
        return db.has_selected_language(uid)
    except Exception:
        return False


def menu_for(uid: int):
    return main_menu(is_admin(uid), lang_of(uid))


def is_text(text: str, fa: str, en: str | None = None) -> bool:
    return text == fa or (en is not None and text == en)


def local(uid: int, fa: str, en: str) -> str:
    return en if lang_of(uid) == "en" else fa


def rules_for(uid: int) -> str:
    return RULES_TEXT_EN if lang_of(uid) == "en" else RULES_TEXT


def photo_policy_for(uid: int) -> str:
    return PROFILE_PHOTO_POLICY_TEXT_EN if lang_of(uid) == "en" else PROFILE_PHOTO_POLICY_TEXT


REPORT_REASON_LABELS = {
    "harassment": "مزاحمت / Harassment",
    "fake": "فیک / Fake profile",
    "inappropriate": "محتوای نامناسب / Inappropriate content",
    "scam": "کلاهبرداری / Scam",
    "ads": "تبلیغات / Advertising",
    "personal_info": "درخواست اطلاعات شخصی / Personal information request",
    "other": "سایر موارد / Other",
}

PHOTO_REJECT_LABELS = {
    "adult": "+18 یا نامناسب",
    "fake": "عکس غیرواقعی یا جعلی",
    "contact": "شماره، آیدی یا لینک داخل عکس",
    "ads": "تبلیغات یا لوگو",
    "quality": "کیفیت پایین یا چهره نامشخص",
    "irrelevant": "عکس نامرتبط",
}


def chat_limit_key_for_message(message) -> str:
    if message.photo:
        return "photo"
    if message.video:
        return "video"
    if message.voice:
        return "voice"
    if message.audio:
        return "audio"
    if message.document:
        return "document"
    if message.sticker:
        return "sticker"
    if message.animation:
        return "gif"
    if message.contact:
        return "contact_card"
    if message.location:
        return "location"
    if message.video_note:
        return "video_note"
    return "document"


def format_chat_limits_text(settings: dict[str, str]) -> str:
    lines = [
        "🛡 محدودیت‌های چت کاربران",
        "",
        "در این بخش مشخص می‌کنی کدام نوع پیام در چت ناشناس بسته باشد. حالت «بسته» یعنی ربات پیام را حذف می‌کند و برای طرف مقابل نمی‌فرستد. حالت «آزاد» یعنی همان نوع پیام بین دو کاربر ارسال می‌شود.",
        f"💬 محدودیت پیام هر نفر در هر چت: {settings.get('per_chat_message_limit', '15')}",
        "بعد از رسیدن به این محدودیت، ارسال آیدی/شماره فقط برای کاربران VIP و از طریق دکمه امن ربات فعال می‌شود.",
        "",
    ]
    for key, label in CHAT_LIMIT_LABELS.items():
        lines.append(f"{'⛔ بسته' if settings.get(key, '1') == '1' else '✅ آزاد'} | {label}")
    return "\n".join(lines)


async def safe_delete(update: Update | SimpleUpdate) -> None:
    msg = update.effective_message
    if not msg:
        return
    try:
        await msg.delete()
    except (BadRequest, Forbidden):
        pass


async def send_after_delete(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, text: str, **kwargs) -> None:
    msg = update.effective_message
    if msg:
        await context.bot.send_message(msg.chat_id, text, **kwargs)


async def register_user(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user:
        return
    db.upsert_user(user.id, user.username, user.first_name)


def format_profile(profile, lang: str = "fa") -> str:
    vip_badge = "⭐ VIP\n" if profile and profile["vip_until"] else ""
    status_note = ""
    if profile and profile["status"] == "disabled":
        status_note = "\n⏸ Disabled" if lang == "en" else "\n⏸ وضعیت: غیرفعال"
    if lang == "en":
        return (
            f"{vip_badge}👤 <b>{esc(profile['nickname'])}</b>, {esc(profile['age'])} years old\n"
            f"📍 City: {esc(profile['city'])}\n"
            f"🚻 Gender: {esc(profile['gender'])}\n"
            f"🎯 Goal: {esc(profile['goal'])}\n"
            f"💘 Looking for: {esc(profile['looking_for'])}\n"
            f"🎵 Interests: {esc(profile['interests'])}\n"
            f"📝 Bio: {esc(profile['bio'])}\n"
            f"🔐 Trust: {esc(profile['trust_score'])}/100{status_note}"
        )
    return (
        f"{vip_badge}👤 <b>{esc(profile['nickname'])}</b>، {esc(profile['age'])} ساله\n"
        f"📍 شهر: {esc(profile['city'])}\n"
        f"🚻 جنسیت: {esc(profile['gender'])}\n"
        f"🎯 هدف: {esc(profile['goal'])}\n"
        f"💘 دنبال: {esc(profile['looking_for'])}\n"
        f"🎵 علایق: {esc(profile['interests'])}\n"
        f"📝 درباره: {esc(profile['bio'])}\n"
        f"🔐 اعتماد: {esc(profile['trust_score'])}/100{status_note}"
    )


def filter_text(user_filter) -> str:
    if not user_filter:
        return "فیلتر خاصی ثبت نشده."
    gender = user_filter["gender"] or "default"
    gender_text = "پیش‌فرض پروفایل" if gender == "default" else gender
    return (
        "🔎 فیلترهای فعلی:\n\n"
        f"جنسیت: {gender_text}\n"
        f"شهر: {user_filter['city'] or 'همه شهرها'}\n"
        f"حداقل سن: {user_filter['min_age'] or '-'}\n"
        f"حداکثر سن: {user_filter['max_age'] or '-'}\n"
        f"فقط عکس‌دار: {'بله' if user_filter['with_photo'] else 'نه'}\n"
        f"فقط آنلاین: {'بله' if user_filter['online_only'] else 'نه'}"
    )


def blocked_media_type(message) -> str:
    if message.photo:
        return "photo_blocked"
    if message.video:
        return "video_blocked"
    if message.voice:
        return "voice_blocked"
    if message.audio:
        return "audio_blocked"
    if message.document:
        return "document_blocked"
    if message.sticker:
        return "sticker_blocked"
    if message.animation:
        return "gif_blocked"
    if message.contact:
        return "contact_blocked"
    if message.location:
        return "location_blocked"
    if message.video_note:
        return "video_note_blocked"
    return "media_blocked"


def status_label(status: str | None) -> str:
    return {
        "draft": "پیش‌نویس",
        "pending": "در انتظار تأیید",
        "approved": "تأیید شده",
        "rejected": "رد شده",
        "disabled": "غیرفعال توسط کاربر",
    }.get(status or "", status or "-")


def parse_percent(value: str) -> int:
    percent = int(str(value).replace("٪", "").replace("%", "").strip())
    if percent not in {5, 10, 20}:
        raise ValueError("درصد تخفیف فقط باید 5، 10 یا 20 باشد.")
    return percent


def discount_message(row) -> str:
    return (
        "🎟 کد تخفیف VIP برای شما ساخته شد.\n\n"
        f"کد: <code>{esc(row['code'])}</code>\n"
        f"درصد تخفیف: {row['percent']}٪\n\n"
        "برای استفاده، همین کد را هنگام ارسال رسید/پیام به ادمین اعلام کن."
    )


def price_line(plan, payment_settings: dict[str, str] | None = None) -> str:
    usdt = float(plan["price_usdt"] or 0)
    trx = float(plan["price_trx"] or 0)
    toman = int(plan["price_toman"] or 0)
    parts = []
    show_card = payment_settings is None or payment_settings.get("card_enabled", "1") == "1"
    show_usdt = payment_settings is None or payment_settings.get("usdt_trc20_enabled", "0") == "1"
    show_trx = payment_settings is None or payment_settings.get("trx_enabled", "0") == "1"
    if show_card and toman:
        parts.append(f"{toman:,} تومان")
    if show_usdt and usdt:
        parts.append(f"{usdt:g} USDT (TRC20)")
    if show_trx and trx:
        parts.append(f"{trx:g} TRX")
    return " / ".join(parts) if parts else "قیمت/روش پرداخت فعال تنظیم نشده"


def payment_settings_text() -> str:
    ps = db.get_payment_settings()
    def onoff(key: str) -> str:
        return "✅ فعال" if ps.get(key, "1") == "1" else "⛔ غیرفعال"
    return (
        "💳 تنظیمات پرداخت فعلی\n\n"
        f"کارت به کارت: {onoff('card_enabled')}\n"
        f"شماره کارت: <code>{esc(ps.get('card_number'))}</code>\n"
        f"به نام: {esc(ps.get('card_holder'))}\n\n"
        f"USDT/TRC20: {onoff('usdt_trc20_enabled')}\n"
        f"آدرس ولت:\n<code>{esc(ps.get('usdt_trc20_wallet'))}</code>\n\n"
        f"TRX: {onoff('trx_enabled')}\n"
        f"آدرس ولت:\n<code>{esc(ps.get('trx_wallet'))}</code>\n\n"
        f"توضیح: {esc(ps.get('payment_note'))}"
    )


def payment_method_label(method: str) -> str:
    return {
        "card": "کارت به کارت",
        "usdt_trc20": "USDT روی TRC20",
        "trx": "TRX",
        "other": "سایر",
    }.get(method, method)


def current_payment_discount(context: ContextTypes.DEFAULT_TYPE) -> tuple[str | None, int]:
    code = context.user_data.get("payment_discount_code")
    percent = int(context.user_data.get("payment_discount_percent") or 0)
    return (str(code).upper(), percent) if code and percent else (None, 0)


def discounted_amounts(plan, percent: int) -> dict[str, float | int]:
    factor = max(0, 100 - int(percent or 0)) / 100
    return {
        "amount_toman": int(plan["price_toman"] or 0),
        "amount_usdt": float(plan["price_usdt"] or 0),
        "amount_trx": float(plan["price_trx"] or 0),
        "final_toman": int(round(int(plan["price_toman"] or 0) * factor)),
        "final_usdt": round(float(plan["price_usdt"] or 0) * factor, 4),
        "final_trx": round(float(plan["price_trx"] or 0) * factor, 4),
    }


def payment_price_text(plan, percent: int = 0, payment_settings: dict[str, str] | None = None) -> str:
    original = price_line(plan, payment_settings)
    if not percent:
        return original
    amounts = discounted_amounts(plan, percent)
    parts = []
    show_card = payment_settings is None or payment_settings.get("card_enabled", "1") == "1"
    show_usdt = payment_settings is None or payment_settings.get("usdt_trc20_enabled", "0") == "1"
    show_trx = payment_settings is None or payment_settings.get("trx_enabled", "0") == "1"
    if show_card and amounts["final_toman"]:
        parts.append(f"{int(amounts['final_toman']):,} تومان")
    if show_usdt and amounts["final_usdt"]:
        parts.append(f"{amounts['final_usdt']:g} USDT")
    if show_trx and amounts["final_trx"]:
        parts.append(f"{amounts['final_trx']:g} TRX")
    return f"{original}\nبعد از تخفیف {percent}٪: " + (" / ".join(parts) if parts else "قیمت/روش پرداخت فعال تنظیم نشده")


def payment_instruction(plan, method: str, context: ContextTypes.DEFAULT_TYPE | None = None, lang: str = "fa") -> str:
    ps = db.get_payment_settings()
    code, percent = current_payment_discount(context) if context else (None, 0)
    method_settings = {"card_enabled": "1" if method == "card" else "0", "usdt_trc20_enabled": "1" if method == "usdt_trc20" else "0", "trx_enabled": "1" if method == "trx" else "0"}
    if lang == "en":
        text = [f"⭐ Plan: {plan['title']}"]
        product_type = plan["product_type"] if "product_type" in plan.keys() else "vip"
        if product_type == "vip":
            text.append(f"Duration: {plan['days']} days")
        elif product_type == "super_like_pack":
            text.append(f"Product: {int(plan['credit_amount'] or 0)} Super Like credits")
        elif product_type == "gold_super_like_pack":
            text.append(f"Product: {int(plan['gold_credit_amount'] or 0)} Golden Super Like credits")
        text.append(f"Payable amount: {payment_price_text(plan, percent, method_settings)}")
        if code:
            text.append(f"Applied discount code: <code>{esc(code)}</code>")
        text.append("")
        if method == "card":
            text += ["💳 Card transfer", f"Card number: <code>{esc(ps.get('card_number'))}</code>", f"Card holder: {esc(ps.get('card_holder'))}"]
        elif method == "usdt_trc20":
            text += ["🟢 USDT payment", "Network: TRC20", f"Wallet address:\n<code>{esc(ps.get('usdt_trc20_wallet'))}</code>"]
        elif method == "trx":
            text += ["🔺 TRX payment", f"Wallet address:\n<code>{esc(ps.get('trx_wallet'))}</code>"]
        text += ["", f"📝 {ps.get('payment_note') or 'After payment, send the receipt or transaction hash in a support ticket.'}", "Tap the receipt ticket button after selecting the method. You can send a receipt photo or transaction hash inside the ticket."]
        return "\n".join(text)
    text = [f"⭐ پلن: {plan['title']}"]
    product_type = plan["product_type"] if "product_type" in plan.keys() else "vip"
    if product_type == "vip":
        text.append(f"مدت: {plan['days']} روز")
    elif product_type == "super_like_pack":
        text.append(f"محصول: {int(plan['credit_amount'] or 0)} اعتبار سوپرلایک")
    elif product_type == "gold_super_like_pack":
        text.append(f"محصول: {int(plan['gold_credit_amount'] or 0)} اعتبار سوپرلایک طلایی")
    text.append(f"قیمت قابل پرداخت: {payment_price_text(plan, percent, method_settings)}")
    if code:
        text.append(f"کد تخفیف اعمال‌شده: <code>{esc(code)}</code>")
    text.append("")
    if method == "card":
        text += ["💳 پرداخت کارت به کارت", f"شماره کارت: <code>{esc(ps.get('card_number'))}</code>", f"به نام: {esc(ps.get('card_holder'))}"]
    elif method == "usdt_trc20":
        text += ["🟢 پرداخت با تتر", "شبکه: TRC20", f"آدرس ولت:\n<code>{esc(ps.get('usdt_trc20_wallet'))}</code>"]
    elif method == "trx":
        text += ["🔺 پرداخت با ترون", f"آدرس ولت:\n<code>{esc(ps.get('trx_wallet'))}</code>"]
    text += ["", f"📝 {ps.get('payment_note') or 'بعد از پرداخت رسید را داخل تیکت پشتیبانی ارسال کنید.'}", "برای ثبت رسید، دکمه ساخت تیکت پرداخت را بزن. داخل تیکت می‌توانی عکس رسید یا هش تراکنش را بفرستی."]
    return "\n".join(text)

def payment_receipt_kwargs_from_context(context: ContextTypes.DEFAULT_TYPE, plan) -> dict[str, Any]:
    code, percent = current_payment_discount(context)
    amounts = discounted_amounts(plan, percent) if plan else {
        "amount_toman": 0, "amount_usdt": 0.0, "amount_trx": 0.0,
        "final_toman": 0, "final_usdt": 0.0, "final_trx": 0.0,
    }
    return {**amounts, "discount_code": code, "discount_percent": percent}


def ticket_status_label(status: str | None) -> str:
    return {"open": "باز", "reviewing": "در حال بررسی", "waiting_user": "منتظر کاربر", "closed": "بسته"}.get(status or "", status or "-")


def ticket_priority_label(priority: str | None) -> str:
    return {"low": "کم", "normal": "عادی", "high": "بالا", "urgent": "فوری"}.get(priority or "normal", priority or "عادی")


def ticket_summary(ticket, messages, lang: str = "fa") -> str:
    status = ticket_status_label(ticket["status"]) if lang == "fa" else {"open":"Open","reviewing":"Reviewing","waiting_user":"Waiting for user","closed":"Closed"}.get(ticket["status"], ticket["status"])
    if lang == "en":
        lines = [
            f"🎫 Ticket #{ticket['id']}",
            f"Category: {ticket['category_title'] or '-'}",
            f"Status: {status}",
            f"Priority: {ticket_priority_label(ticket['priority'] if 'priority' in ticket.keys() else 'normal')}",
            f"User: {ticket['nickname'] or ticket['first_name'] or ticket['user_id']} ({ticket['user_id']})",
            f"Subject: {ticket['subject'] or '-'}",
        ]
        if 'internal_note' in ticket.keys() and ticket['internal_note']:
            lines.append(f"Internal admin note: {ticket['internal_note']}")
        lines += ["", "Latest messages:"]
        if not messages:
            lines.append("No messages yet.")
        for m in messages[-8:]:
            sender = "Admin" if m["sender_role"] == "admin" else "User"
            body = ("[Photo] " + (m["text"] or "")) if m["message_type"] == "photo" else (m["text"] or "-")
            lines.append(f"[{m['created_at']}] {sender}: {body}")
        return "\n".join(lines)
    lines = [
        f"🎫 تیکت #{ticket['id']}",
        f"دسته: {ticket['category_title'] or '-'}",
        f"وضعیت: {status}",
        f"اولویت: {ticket_priority_label(ticket['priority'] if 'priority' in ticket.keys() else 'normal')}",
        f"کاربر: {ticket['nickname'] or ticket['first_name'] or ticket['user_id']} ({ticket['user_id']})",
        f"موضوع: {ticket['subject'] or '-'}",
    ]
    if 'internal_note' in ticket.keys() and ticket['internal_note']:
        lines.append(f"یادداشت داخلی ادمین: {ticket['internal_note']}")
    lines += ["", "آخرین پیام‌ها:"]
    if not messages:
        lines.append("هنوز پیامی ثبت نشده.")
    for m in messages[-8:]:
        sender = "ادمین" if m["sender_role"] == "admin" else "کاربر"
        if m["message_type"] == "photo":
            body = "[عکس] " + (m["text"] or "")
        else:
            body = m["text"] or "-"
        lines.append(f"[{m['created_at']}] {sender}: {body}")
    return "\n".join(lines)


async def notify_admins_ticket(context: ContextTypes.DEFAULT_TYPE, ticket_id: int) -> None:
    ticket = db.get_ticket(ticket_id)
    if not ticket:
        return
    text = f"🎫 تیکت جدید/آپدیت‌شده #{ticket_id}\nکاربر: {ticket['user_id']}\nدسته: {ticket['category_title'] or '-'}\nوضعیت: {ticket_status_label(ticket['status'])}"
    for admin_id in admin_ids_for("tickets"):
        try:
            await context.bot.send_message(admin_id, text, reply_markup=admin_ticket_actions(ticket_id, ticket["status"], ticket["user_id"]))
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)


async def send_ticket_message_to_user(context: ContextTypes.DEFAULT_TYPE, ticket_id: int, text: str | None = None, photo_file_id: str | None = None) -> None:
    ticket = db.get_ticket(ticket_id)
    if not ticket:
        return
    uid = int(ticket["user_id"])
    header = local(uid, f"📩 پاسخ پشتیبانی برای تیکت #{ticket_id}", f"📩 Support reply for ticket #{ticket_id}")
    if photo_file_id:
        await context.bot.send_photo(uid, photo_file_id, caption=f"{header}\n\n{text or ''}")
    else:
        await context.bot.send_message(uid, f"{header}:\n\n{text or ''}", reply_markup=ticket_user_actions(ticket_id, ticket["status"], lang_of(uid)))


async def send_discount_to_user(context: ContextTypes.DEFAULT_TYPE, admin_id: int, target_id: int, percent: int, reason: str) -> bool:
    row = db.create_discount_code(admin_id, percent, target_id, reason)
    try:
        await context.bot.send_message(target_id, discount_message(row), parse_mode=ParseMode.HTML)
        db.record_crm_event(target_id, "discount_sent", f"code={row['code']};percent={percent};reason={reason}")
        return True
    except Exception as e:
        db.record_crm_event(target_id, "discount_send_failed", f"code={row['code']};error={e}")
        return False


async def enforce_required_join(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Return True when user can continue. Sends join prompt and returns False otherwise."""
    uid = user_id(update)
    if is_admin(uid):
        return True
    channels = db.get_required_channels(active_only=True)
    if not channels:
        return True
    # Re-check Telegram membership live, not only the cached DB verification.
    # This prevents users from joining once, verifying, and then leaving required channels.
    missing = []
    for ch in channels:
        try:
            member = await context.bot.get_chat_member(ch["chat_ref"], uid)
            if member.status in {"member", "administrator", "creator"}:
                db.mark_required_channel_join(int(ch["id"]), uid)
            else:
                missing.append(ch)
        except Exception:
            # If the bot cannot verify a channel, keep it missing so the admin notices misconfiguration.
            missing.append(ch)
    if missing:
        await update.effective_message.reply_text(
            local(uid,
                "🔒 برای استفاده از ربات، اول عضو کانال‌های زیر شو و بعد دکمه بررسی را بزن.\n\nاگر عضو شدی و باز هم خطا می‌دهد، ربات باید داخل کانال ادمین باشد و شناسه کانال درست ثبت شده باشد.",
                "🔒 To use the bot, please join the required channels below, then tap the check button.\n\nIf you joined but still get an error, the bot must be admin in that channel and the channel ID must be configured correctly."
            ),
            reply_markup=required_join_user_keyboard(missing),
        )
        return False
    return True


async def verify_required_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    uid = query.from_user.id
    channels = db.get_required_channels(active_only=True)
    if not channels:
        await query.message.reply_text("فعلاً عضویت اجباری فعال نیست.")
        return
    missing = []
    for ch in channels:
        try:
            member = await context.bot.get_chat_member(ch["chat_ref"], uid)
            if member.status in {"member", "administrator", "creator"}:
                db.mark_required_channel_join(int(ch["id"]), uid)
            else:
                missing.append(ch)
        except Exception:
            # If bot is not admin or chat_ref is wrong, keep it missing so admin notices.
            missing.append(ch)
    if missing:
        await query.message.reply_text(
            local(uid,
                "هنوز عضویت در همه کانال‌ها تأیید نشد. اگر عضو شدی و باز هم خطا می‌دهد، از ادمین بخواه شناسه کانال را بررسی کند.",
                "Membership in all required channels is not verified yet. If you joined and still see this, ask the admin to check the channel ID."
            ),
            reply_markup=required_join_user_keyboard(missing),
        )
        return
    db.record_crm_event(uid, "required_join_completed", f"channels={len(channels)}")
    await query.message.reply_text(local(uid, "✅ عضویت تأیید شد.", "✅ Membership verified."))
    # Continue the normal start flow so new users immediately see rules/profile creation instead of a menu that may not work yet.
    await continue_start_after_language(SimpleUpdate(query.message, query.from_user), context)


async def maybe_send_like_reward(context: ContextTypes.DEFAULT_TYPE, target_id: int) -> None:
    ms = db.marketing_settings()
    if ms.get("auto_like_reward_enabled", "1") != "1":
        return
    try:
        threshold = int(ms.get("like_reward_threshold", "20"))
        percent = parse_percent(ms.get("like_reward_percent", "10"))
    except Exception:
        return
    if threshold <= 0:
        return
    count = db.likes_received_count(target_id)
    if count < threshold:
        return
    lock_key = f"like_reward_{threshold}"
    if not db.acquire_automation_lock(target_id, lock_key):
        return
    await send_discount_to_user(context, 0, target_id, percent, f"auto_like_reward_{threshold}")


def format_channels(channels) -> str:
    if not channels:
        return "🔗 هنوز لینک/کانالی برای عضویت اجباری ثبت نشده."
    lines = ["🔗 عضویت اجباری", ""]
    for ch in channels:
        status = "فعال" if ch["is_active"] else "غیرفعال"
        lines.append(f"#{ch['id']} | {ch['title']} | {status} | عضویت تأییدشده: {ch['verified_count']}\nشناسه: {ch['chat_ref']}\nلینک: {ch['invite_link']}")
    return "\n\n".join(lines)


def format_discount_list(rows) -> str:
    if not rows:
        return "هنوز کد تخفیفی ساخته نشده."
    lines = ["🎟 آخرین کدهای تخفیف:", ""]
    for r in rows:
        lines.append(f"#{r['id']} | {r['code']} | {r['percent']}٪ | کاربر: {r['assigned_user_id'] or '-'} | وضعیت: {r['status']} | دلیل: {r['reason'] or '-'}")
    return "\n".join(lines)


def format_crm_dashboard(data: dict[str, int], ms: dict[str, str]) -> str:
    return (
        "🧩 داشبورد CRM و اتوماسیون\n\n"
        f"کل کاربران: {data['total_users']}\n"
        f"کاربران امروز: {data['new_today']}\n"
        f"فعال ۲۴ ساعت اخیر: {data['active_24h']}\n"
        f"غیرفعال طبق تنظیم {ms.get('inactive_days','7')} روز: {data['inactive']}\n"
        f"VIP فعال: {data['vip_users']}\n"
        f"کدهای تخفیف فعال: {data['discount_active']} / کل: {data['discount_total']}\n"
        f"کانال‌های عضویت اجباری: {data['join_channels']}\n"
        f"عضویت‌های تأییدشده از لینک‌ها: {data['join_verified']}\n\n"
        "اتوماسیون‌ها:\n"
        f"• جایزه بعد از لایک دریافتی: {'روشن' if ms.get('auto_like_reward_enabled','1') == '1' else 'خاموش'}\n"
        f"• حد لایک: {ms.get('like_reward_threshold','20')}\n"
        f"• درصد جایزه لایک: {ms.get('like_reward_percent','10')}٪\n"
        f"• درصد کد کاربران غیرفعال: {ms.get('inactive_discount_percent','10')}٪"
    )

async def send_miniapp_entry(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, *, compact: bool = False) -> None:
    """Make the user-facing bot a secure launcher; all user features live in the Mini App."""
    uid = user_id(update)
    entry_lang = lang_of(uid) if has_selected_language(uid) else "both"
    if not settings.miniapp_enabled or not settings.miniapp_url:
        text = (
            "✨ مینی‌اپ در این نسخه مسیر اصلی کاربر است، اما لینک آن هنوز تنظیم نشده است. "
            "متغیر MINIAPP_URL را با آدرس HTTPS همین سرویس قرار بده."
            if lang_of(uid) == "fa" else
            "✨ The Mini App is the primary user experience, but MINIAPP_URL is not configured yet. "
            "Set it to this service's HTTPS URL."
        )
        await update.effective_message.reply_text(text, reply_markup=ReplyKeyboardRemove())
        return
    try:
        await context.bot.set_chat_menu_button(
            chat_id=uid,
            menu_button=MenuButtonWebApp(text="Dostino", web_app=WebAppInfo(url=settings.miniapp_url)),
        )
    except Exception as exc:
        logger.warning("Could not set Mini App menu button for %s: %s", uid, exc)
    if not compact:
        launcher_copy = (
            "منوهای کاربری به مینی‌اپ منتقل شده‌اند. از دکمه زیر وارد شو.\n\n"
            "All user features are available in the Mini App. Open Dostino below."
            if entry_lang == "both"
            else local(
                uid,
                "منوهای کاربری ربات به مینی‌اپ منتقل شدند. از دکمه زیر وارد دوستینو شو.",
                "All user features have moved to the Mini App. Open Dostino below.",
            )
        )
        await update.effective_message.reply_text(launcher_copy, reply_markup=ReplyKeyboardRemove())
    entry_text = (
        "✨ ورود به مینی‌اپ دوستینو / Open Dostino Mini App"
        if entry_lang == "both"
        else local(uid, "✨ ورود به مینی‌اپ دوستینو", "✨ Open Dostino Mini App")
    )
    await update.effective_message.reply_text(
        entry_text,
        reply_markup=miniapp_button(settings.miniapp_url, entry_lang),
    )


async def continue_start_after_language(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    if not await enforce_required_join(update, context):
        return
    profile = db.get_profile(uid)
    if not profile or profile["status"] in {None, "draft", "rejected"}:
        await update.effective_message.reply_text(rules_for(uid), reply_markup=accept_rules_keyboard(lang_of(uid)))
        return
    await update.effective_message.reply_text(local(uid, "به منوی اصلی خوش آمدی.", "Welcome to the main menu."), reply_markup=menu_for(uid))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    context.user_data.clear()
    if settings.miniapp_only_users and not is_admin(user_id(update)):
        await send_miniapp_entry(update, context)
        return
    # Admin accounts keep the legacy bot controls; user accounts are Mini-App-only.
    if settings.miniapp_only_users and is_admin(user_id(update)):
        await send_miniapp_entry(update, context)
        return
    uid = user_id(update)
    if not has_selected_language(uid):
        context.user_data["awaiting_initial_language"] = True
        await update.effective_message.reply_text(
            "🌐 لطفاً زبان ربات را انتخاب کن.\n\n🌐 Please choose your bot language.",
            reply_markup=language_keyboard(lang_of(uid), include_back=False),
        )
        return
    await continue_start_after_language(update, context)


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    if settings.miniapp_only_users and not is_admin(user_id(update)):
        context.user_data.clear()
        await send_miniapp_entry(update, context, compact=True)
        return
    await cancel_current_operation(update, context)


async def admin(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    uid = user_id(update)
    if not is_admin(uid):
        await update.effective_message.reply_text("⛔ دسترسی ادمین نداری.")
        return
    context.user_data["menu_context"] = "admin"
    await update.effective_message.reply_text("🛠 پنل مدیریت", reply_markup=admin_keyboard_for(uid))


async def show_my_profile(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    profile = db.get_profile(uid)
    if not profile or profile["status"] == "draft":
        await update.effective_message.reply_text("هنوز پروفایل نداری. /start را بزن و ثبت‌نام کن.")
        return
    lang = lang_of(uid)
    text = format_profile(profile, lang) + (f"\n\nStatus: <b>{status_label(profile['status'])}</b>" if lang == "en" else f"\n\nوضعیت: <b>{status_label(profile['status'])}</b>")
    if profile["photo_file_id"]:
        await update.effective_message.reply_photo(profile["photo_file_id"], caption=text, parse_mode=ParseMode.HTML)
    else:
        await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML)


async def accept_rules(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    await query.answer()
    uid = query.from_user.id
    db.upsert_user(uid, query.from_user.username, query.from_user.first_name)
    db.ensure_profile(uid)
    db.accept_rules(uid, RULES_VERSION)
    context.user_data.clear()
    context.user_data["profile_step"] = "nickname"
    db.record_crm_event(uid, "welcome_started", "accepted_rules")
    await query.edit_message_text(local(uid, "✅ قوانین ثبت شد.\n\nخوش آمدی 🌟 پروفایلت را کامل کن تا وارد پیشنهادها و مچ‌ها شوی.\nاسم مستعار خودت را بفرست. مثال: امیر", "✅ Rules accepted.\n\nWelcome 🌟 Complete your profile to start discovering matches.\nSend your nickname. Example: Amir"))


async def handle_profile_input(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = user_id(update)
    step = context.user_data.get("profile_step")
    if not step:
        return False

    msg = update.effective_message
    text = (msg.text or "").strip() if msg else ""

    if step == "nickname":
        if detect_contact_info(text).has_contact:
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ داخل نام مستعار نباید شماره، آیدی یا لینک بفرستی.", "⛔ Nickname must not include phone numbers, Telegram IDs, or links."))
            return True
        if len(text) < 2 or len(text) > 30:
            await msg.reply_text(local(uid, "اسم مستعار باید بین ۲ تا ۳۰ کاراکتر باشد.", "Nickname must be 2 to 30 characters."))
            return True
        db.update_profile_field(uid, "nickname", text)
        context.user_data["profile_step"] = "age"
        await msg.reply_text(local(uid, "سن خودت را عددی بفرست. فقط ۱۸ سال به بالا مجاز است.", "Send your age as a number. Only 18+ is allowed."))
        return True

    if step == "age":
        try:
            age = int(text)
        except ValueError:
            await msg.reply_text(local(uid, "سن باید عدد باشد. مثال: 24", "Age must be a number. Example: 24"))
            return True
        if age < 18 or age > 80:
            await msg.reply_text(local(uid, "سن معتبر نیست. استفاده فقط برای ۱۸ سال به بالا مجاز است.", "Invalid age. This bot is only for users aged 18+."))
            return True
        db.update_profile_field(uid, "age", age)
        context.user_data["profile_step"] = "gender"
        await msg.reply_text(local(uid, "جنسیت خودت را انتخاب کن:", "Choose your gender:"), reply_markup=gender_keyboard(lang=lang_of(uid)))
        return True

    if step == "city":
        if detect_contact_info(text).has_contact:
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ شهر نباید شامل شماره، آیدی یا لینک باشد.", "⛔ City must not include phone numbers, Telegram IDs, or links."))
            return True
        if len(text) < 2 or len(text) > 40:
            await msg.reply_text(local(uid, "نام شهر معتبر نیست.", "City name is not valid."))
            return True
        db.update_profile_field(uid, "city", text)
        context.user_data["profile_step"] = "goal"
        await msg.reply_text(local(uid, "هدفت از استفاده از ربات را بنویس. مثال: دوستی، چت، آشنایی محترمانه", "Write your goal. Example: friendship, chat, respectful dating"))
        return True

    if step == "goal":
        if detect_contact_info(text).has_contact:
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ هدف نباید شامل شماره، آیدی یا لینک باشد.", "⛔ Goal must not include phone numbers, Telegram IDs, or links."))
            return True
        if len(text) < 3 or len(text) > 80:
            await msg.reply_text(local(uid, "هدف را کوتاه و واضح بنویس؛ بین ۳ تا ۸۰ کاراکتر.", "Write a short clear goal, 3 to 80 characters."))
            return True
        db.update_profile_field(uid, "goal", text)
        context.user_data["profile_step"] = "interests"
        await msg.reply_text(local(uid, "علاقه‌مندی‌ها را با کاما جدا کن. مثال: موسیقی، فیلم، گیم، ورزش", "Separate interests with commas. Example: music, movies, gaming, sports"))
        return True

    if step == "interests":
        if detect_contact_info(text).has_contact:
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ علاقه‌مندی‌ها نباید شامل شماره، آیدی یا لینک باشد.", "⛔ Interests must not include phone numbers, Telegram IDs, or links."))
            return True
        if len(text) < 2 or len(text) > 120:
            await msg.reply_text(local(uid, "علاقه‌مندی‌ها باید کوتاه و خوانا باشد.", "Interests must be short and readable."))
            return True
        db.update_profile_field(uid, "interests", text)
        context.user_data["profile_step"] = "bio"
        await msg.reply_text(local(uid, "یک بیو کوتاه درباره خودت بنویس. شماره، آیدی و لینک نفرست.", "Write a short bio about yourself. Do not send phone numbers, IDs, or links."))
        return True

    if step == "bio":
        if detect_contact_info(text).has_contact:
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ داخل بیو نباید شماره، آیدی یا لینک بفرستی.", "⛔ Bio must not include phone numbers, Telegram IDs, or links."))
            return True
        if len(text) < 5 or len(text) > 250:
            await msg.reply_text(local(uid, "بیو باید بین ۵ تا ۲۵۰ کاراکتر باشد.", "Bio must be 5 to 250 characters."))
            return True
        db.update_profile_field(uid, "bio", text)
        context.user_data["profile_step"] = "photo"
        await msg.reply_text(photo_policy_for(uid), reply_markup=skip_photo_keyboard(lang_of(uid)))
        return True

    if step == "photo":
        await msg.reply_text(local(uid, "لطفاً یک عکس مطابق قوانین بفرست یا دکمه رد کردن عکس را بزن.", "Please send a photo that follows the rules, or tap skip photo."), reply_markup=skip_photo_keyboard(lang_of(uid)))
        return True

    return False


async def after_profile_changed(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, user_id_value: int) -> None:
    profile = db.get_profile(user_id_value)
    if not profile:
        return
    if profile["status"] == "approved" and settings.profile_approval_required:
        db.update_profile_field(user_id_value, "status", "pending")
        await notify_admins_new_profile(context, user_id_value)
        await update.effective_message.reply_text("✅ تغییر ذخیره شد و برای تأیید مجدد ادمین ارسال شد.")
    else:
        await update.effective_message.reply_text("✅ تغییر ذخیره شد.")


async def handle_edit_or_filter_state(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = user_id(update)
    msg = update.effective_message
    text = (msg.text or "").strip() if msg else ""

    edit_field = context.user_data.get("edit_field")
    if edit_field:
        field = str(edit_field)
        try:
            if field == "age":
                value = int(text)
                if value < 18 or value > 80:
                    raise ValueError("سن باید بین ۱۸ تا ۸۰ باشد.")
            elif field in {"nickname", "city", "goal", "interests", "bio"}:
                if detect_contact_info(text).has_contact:
                    await safe_delete(update)
                    await send_after_delete(update, context, "⛔ این بخش نباید شماره، آیدی یا لینک داشته باشد.")
                    return True
                limits = {
                    "nickname": (2, 30), "city": (2, 40), "goal": (3, 80),
                    "interests": (2, 120), "bio": (5, 250),
                }
                min_len, max_len = limits[field]
                if len(text) < min_len or len(text) > max_len:
                    raise ValueError(f"طول متن باید بین {min_len} تا {max_len} کاراکتر باشد.")
                value = text
            else:
                raise ValueError("فیلد نامعتبر است.")
        except ValueError as e:
            await msg.reply_text(str(e))
            return True
        db.update_profile_field(uid, field, value)
        context.user_data.pop("edit_field", None)
        await after_profile_changed(update, context, uid)
        return True

    filter_field = context.user_data.get("filter_field")
    if filter_field:
        field = str(filter_field)
        try:
            if field == "city":
                value = None if text in {"-", "همه", "حذف"} else text
                if value and (len(value) < 2 or len(value) > 40 or detect_contact_info(value).has_contact):
                    raise ValueError("شهر معتبر نیست. برای حذف فیلتر شهر، - بفرست.")
            elif field in {"min_age", "max_age"}:
                value = None if text in {"-", "حذف"} else int(text)
                if value is not None and (value < 18 or value > 80):
                    raise ValueError("سن باید بین ۱۸ تا ۸۰ باشد.")
            else:
                raise ValueError("فیلتر نامعتبر است.")
        except ValueError as e:
            await msg.reply_text(str(e))
            return True
        db.update_user_filter(uid, field, value)
        context.user_data.pop("filter_field", None)
        await msg.reply_text("✅ فیلتر ذخیره شد.\n\n" + filter_text(db.get_user_filter(uid)), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return True

    return False


async def notify_admins_profile_photo_request(context: ContextTypes.DEFAULT_TYPE, request_id: int) -> None:
    req = db.get_profile_photo_request(request_id)
    if not req:
        return
    text = (
        "📸 عکس پروفایل در انتظار تأیید\n\n"
        f"درخواست: #{request_id}\n"
        f"کاربر: <code>{req['user_id']}</code>\n"
        f"نام: {esc(req['nickname'])}\n"
        f"سن: {esc(req['age'])}\n"
        f"جنسیت: {esc(req['gender'])}\n"
        f"شهر: {esc(req['city'])}\n"
        f"وضعیت پروفایل: {status_label(req['profile_status'])}\n\n"
        "در صورت تأیید، عکس روی پروفایل کاربر قرار می‌گیرد. در صورت رد، عکس ذخیره نمی‌شود و کاربر پیام رد دریافت می‌کند."
    )
    for admin_id in admin_ids_for("profiles"):
        try:
            await context.bot.send_photo(admin_id, req["file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=admin_photo_review(request_id))
        except Exception as e:
            logger.warning("Cannot notify admin about photo request %s: %s", request_id, e)


async def submit_profile_photo_for_review(update: Update, context: ContextTypes.DEFAULT_TYPE, file_id: str, *, registration_flow: bool) -> int:
    uid = user_id(update)
    if not is_admin(uid) and not db.check_rate_limit(uid, "profile_photo", 4, 24*60*60):
        await update.effective_message.reply_text(local(uid, "⛔ امروز بیش از حد عکس پروفایل فرستادی. فردا دوباره امتحان کن.", "⛔ You uploaded too many profile photos today. Try again tomorrow."))
        return 0
    request_id = db.create_profile_photo_request(uid, file_id, "profile")
    await update.effective_message.reply_text(
        f"✅ عکس دریافت شد و برای بررسی ادمین ارسال شد.\nکد درخواست عکس: #{request_id}\n\n"
        "تا زمانی که عکس تأیید نشود، روی پروفایل نمایش داده نمی‌شود."
    )
    await notify_admins_profile_photo_request(context, request_id)
    if registration_flow:
        await finalize_profile(update, context)
    return request_id


async def handle_profile_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    uid = user_id(update)
    msg = update.effective_message
    if settings.miniapp_only_users and not is_admin(uid):
        await send_miniapp_entry(update, context, compact=True)
        return
    file_id = msg.photo[-1].file_id if msg.photo else None
    caption = (msg.caption or "").strip()

    # Ticket photos are allowed and must be handled before profile/chat moderation.
    if context.user_data.get("support_state") == "user_ticket_reply_photo" or context.user_data.get("support_reply_ticket"):
        ticket_id = int(context.user_data.get("reply_ticket_id") or context.user_data.get("support_reply_ticket"))
        try:
            db.add_ticket_message(ticket_id, uid, "user", text=caption or "[عکس رسید/پشتیبانی]", file_id=file_id, message_type="photo")
            plan_id = context.user_data.pop("payment_plan_id", None)
            method = context.user_data.pop("payment_method", None)
            if plan_id:
                plan = db.get_vip_plan(int(plan_id))
                receipt_kwargs = payment_receipt_kwargs_from_context(context, plan)
                receipt_id = db.create_payment_receipt(
                    uid, int(plan_id), str(method or "other"), file_id, caption,
                    ticket_id=ticket_id,
                    **receipt_kwargs,
                )
                db.add_ticket_message(ticket_id, uid, "user", text=f"[رسید پرداخت تصویری ثبت شد: #{receipt_id}]", message_type="text")
        except Exception as e:
            await msg.reply_text(f"خطا در ثبت عکس تیکت: {e}")
            return
        context.user_data.pop("support_state", None)
        context.user_data.pop("reply_ticket_id", None)
        context.user_data.pop("support_reply_ticket", None)
        await msg.reply_text(f"✅ عکس در تیکت #{ticket_id} ثبت شد.")
        await notify_admins_ticket(context, ticket_id)
        return

    if context.user_data.get("admin_state") == "admin_ticket_reply_photo":
        ticket_id = int(context.user_data.get("admin_reply_ticket_id"))
        try:
            db.add_ticket_message(ticket_id, uid, "admin", text=caption, file_id=file_id, message_type="photo")
            await send_ticket_message_to_user(context, ticket_id, text=caption, photo_file_id=file_id)
        except Exception as e:
            await msg.reply_text(f"خطا در ارسال عکس پشتیبانی: {e}")
            return
        context.user_data.pop("admin_state", None)
        context.user_data.pop("admin_reply_ticket_id", None)
        await msg.reply_text("✅ عکس پاسخ پشتیبانی ارسال شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return

    if context.user_data.get("profile_step") == "photo":
        await submit_profile_photo_for_review(update, context, file_id, registration_flow=True)
        return

    if context.user_data.get("edit_photo"):
        await submit_profile_photo_for_review(update, context, file_id, registration_flow=False)
        context.user_data.pop("edit_photo", None)
        await msg.reply_text("✅ عکس جدید برای تأیید ارسال شد. عکس فعلی پروفایل تا زمان تأیید عکس جدید تغییر نمی‌کند.")
        return

    chat_id = context.user_data.get("active_chat_id")
    peer_id = db.get_peer_id(int(chat_id), uid) if chat_id else None
    if chat_id and peer_id:
        file_id = msg.photo[-1].file_id if msg.photo else None
        if db.chat_limit_enabled("photo"):
            db.add_message(int(chat_id), uid, "[PHOTO_BLOCKED]", message_type="photo_blocked", file_id=file_id, original_message_id=msg.message_id)
            await safe_delete(update)
            await send_after_delete(update, context, local(uid, "⛔ ارسال عکس داخل چت توسط ادمین بسته است و برای طرف مقابل ارسال نشد.", "⛔ Photo sending is disabled by admin and was not delivered."))
            return
        await relay_allowed_non_text(update, context, int(chat_id), int(peer_id), "photo")
        return

    await msg.reply_text(local(uid, "عکس فقط برای ساخت/ویرایش پروفایل یا داخل تیکت پشتیبانی قابل استفاده است. برای نمایش در جستجوی کاربران، عکس پروفایل باید توسط ادمین تأیید شود.", "Photos can be used for profile setup/editing or support tickets. Public profile photos must be approved by admin first."))


async def relay_allowed_non_text(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int, peer_id: int, kind: str) -> None:
    msg = update.effective_message
    uid = user_id(update)
    sent_count, limit, _ = _chat_limit_status(uid, chat_id)
    if sent_count >= limit and not db.is_vip(uid):
        await msg.reply_text(local(uid, f"🔒 محدودیت پیام این چت برای تو پر شده است: {sent_count}/{limit}.\nبرای ادامه چت، VIP تهیه کن.", f"🔒 You reached this chat message limit: {sent_count}/{limit}.\nUpgrade to VIP to keep chatting."), reply_markup=chat_space_keyboard(lang_of(uid)))
        return
    caption = msg.caption or ""
    try:
        await context.bot.copy_message(
            chat_id=peer_id,
            from_chat_id=msg.chat_id,
            message_id=msg.message_id,
            reply_markup=chat_controls(chat_id, lang_of(peer_id)),
        )
        db.add_message(chat_id, uid, caption or f"[{kind.upper()}_SENT]", message_type=kind, file_id=None, original_message_id=msg.message_id)
        db.mark_chat_read(chat_id, uid)
        sent_after = db.count_chat_messages_by_sender(chat_id, uid, text_only=False)
        if sent_after == limit:
            await msg.reply_text(local(uid, f"🔐 به سقف {limit} پیام این چت رسیدی. برای ادامه گفتگو، اشتراک VIP لازم است.", f"🔐 You reached the {limit}-message limit in this chat. A VIP subscription is required to continue the conversation."), reply_markup=chat_space_keyboard(lang_of(uid)))
    except Forbidden:
        await msg.reply_text("طرف مقابل ربات را بلاک کرده یا در دسترس نیست.")
    except Exception as e:
        logger.warning("Could not relay media %s in chat %s: %s", kind, chat_id, e)
        await msg.reply_text("ارسال این پیام ممکن نشد.")


async def handle_non_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    uid = user_id(update)
    msg = update.effective_message
    if settings.miniapp_only_users and not is_admin(uid):
        await send_miniapp_entry(update, context, compact=True)
        return
    chat_id = context.user_data.get("active_chat_id")
    if chat_id and db.get_peer_id(int(chat_id), uid):
        peer_id = db.get_peer_id(int(chat_id), uid)
        kind = blocked_media_type(msg)
        limit_key = chat_limit_key_for_message(msg)
        if db.chat_limit_enabled(limit_key):
            db.add_message(int(chat_id), uid, f"[{kind.upper()}]", message_type=kind, original_message_id=msg.message_id)
            await safe_delete(update)
            await send_after_delete(update, context, "⛔ ارسال این نوع پیام داخل چت کاربران توسط ادمین بسته شده و برای طرف مقابل ارسال نشد.")
            return
        await relay_allowed_non_text(update, context, int(chat_id), int(peer_id), limit_key)
        return
    await msg.reply_text("این نوع پیام پشتیبانی نمی‌شود. عکس فقط برای پروفایل یا تیکت پشتیبانی است.")


async def finalize_profile(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    status = db.complete_profile(uid, settings.profile_approval_required)
    context.user_data.pop("profile_step", None)
    if status == "pending":
        await update.effective_message.reply_text(
            "✅ پروفایل ساخته شد و برای تأیید ادمین ارسال شد. بعد از تأیید می‌توانی جستجو را شروع کنی.",
            reply_markup=menu_for(uid),
        )
        await notify_admins_new_profile(context, uid)
    else:
        await update.effective_message.reply_text("✅ پروفایلت فعال شد. از منو جستجو را شروع کن.", reply_markup=menu_for(uid))


async def notify_admins_new_profile(context: ContextTypes.DEFAULT_TYPE, profile_user_id: int) -> None:
    profile = db.get_profile(profile_user_id)
    if not profile:
        return
    text = "🖼 پروفایل برای بررسی:\n\n" + format_profile(profile)
    for admin_id in admin_ids_for("profiles"):
        try:
            if profile["photo_file_id"]:
                await context.bot.send_photo(admin_id, profile["photo_file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=admin_profile_review(profile_user_id))
            else:
                await context.bot.send_message(admin_id, text, parse_mode=ParseMode.HTML, reply_markup=admin_profile_review(profile_user_id))
        except Exception as e:
            logger.warning("Cannot notify admin %s: %s", admin_id, e)


async def browse_next(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    if not is_admin(uid) and not db.check_rate_limit(uid, "search", 25, 60):
        await update.effective_message.reply_text(local(uid, "⏳ جستجو خیلی سریع انجام شد. یک دقیقه بعد دوباره امتحان کن.", "⏳ You are browsing too fast. Try again in a minute."))
        return
    profile = db.get_profile(uid)
    target = update.effective_message
    lang = lang_of(uid)
    if not profile or profile["status"] == "draft":
        await target.reply_text(local(uid, "هنوز پروفایل کامل نداری. /start را بزن و ثبت‌نام را کامل کن.", "Your profile is not complete yet. Send /start and finish registration."))
        return
    if profile["status"] == "pending":
        await target.reply_text(local(uid, "پروفایل تو هنوز در انتظار تأیید ادمین است. بعد از تأیید، جستجو فعال می‌شود.", "Your profile is still waiting for admin approval. Search will be enabled after approval."))
        return
    if profile["status"] == "rejected":
        await target.reply_text(local(uid, "پروفایل تو رد شده است. از بخش تنظیمات اطلاعات یا عکس را اصلاح کن تا دوباره بررسی شود.", "Your profile was rejected. Update your info/photo from Settings so it can be reviewed again."))
        return
    if profile["status"] == "disabled":
        await target.reply_text(local(uid, "پروفایل تو غیرفعال است. از تنظیمات دوباره فعالش کن.", "Your profile is disabled. Enable it again from Settings."))
        return
    if not profile["photo_file_id"]:
        await target.reply_text(local(uid, "برای جستجو باید عکس پروفایل تأییدشده داشته باشی. از تنظیمات عکس بفرست تا ادمین تأیید کند.", "You need an approved profile photo to use search. Upload a photo from Settings and wait for admin approval."))
        return
    # Photo Discovery mode: users do not search by ID. The bot randomly shows approved photo profiles.
    candidate = db.get_candidate(uid, photo_only=True)
    if not candidate:
        counts = db.discovery_counts(uid)
        msg_fa = (
            "فعلاً پروفایل عکس‌دار جدیدی با فیلترهای فعلی پیدا نشد.\n\n"
            f"پروفایل‌های عکس‌دار تأییدشده موجود برای تو: {counts['approved_photo']}\n"
            "اگر چند اکانت ساخته‌ای، مطمئن شو هم پروفایل و هم عکسشان توسط ادمین تأیید شده باشد. همچنین از ⚙️ تنظیمات، فیلترها را سبک‌تر یا ریست کن."
        )
        msg_en = (
            "No new approved photo profile matches your current filters.\n\n"
            f"Approved photo profiles available: {counts['approved_photo']}\n"
            "Make sure other test accounts have both profile and photo approved by admin. You can also loosen/reset filters from Settings."
        )
        await target.reply_text(local(uid, msg_fa, msg_en))
        return
    # Record the view immediately when the profile is displayed.
    # This powers the “previous profiles” screen and prevents repeated cards.
    try:
        db.mark_profile_view(uid, int(candidate["user_id"]))
        db.record_behavior(uid, "search_view", int(candidate["user_id"]), "discovery_card")
    except Exception as e:
        logger.warning("Could not mark profile view: %s", e)
    text = ("🎲 Random profile suggestion\n\n" if lang == "en" else "🎲 پروفایل پیشنهادی رندوم\n\n") + format_profile(candidate, lang)
    await target.reply_photo(candidate["photo_file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=profile_actions(candidate["user_id"], lang))


async def show_profile_history(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    rows = db.get_profile_view_history(uid, 15)
    if not rows:
        await update.effective_message.reply_text(local(uid, "هنوز پروفایل قبلی برای نمایش نداری. از 🔍 جستجو شروع کن.", "You have no previous profiles yet. Start with 🔍 Search."))
        return
    lines = [local(uid, "👁 پروفایل‌های قبلی که دیده‌ای:", "👁 Profiles you viewed before:"), ""]
    buttons = []
    for i, p in enumerate(rows, 1):
        lines.append(f"{i}. {p['nickname'] or p['user_id']} | {p['age'] or '-'} | {p['city'] or '-'}")
        buttons.append([InlineKeyboardButton(f"👁 {i}. {p['nickname'] or p['user_id']}", callback_data=f"history_view:{p['user_id']}")])
    buttons.append([InlineKeyboardButton("♻️ ریست قبلی‌ها / Reset history", callback_data="reset_views")])
    await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(buttons))

async def show_specific_profile(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, target_id: int, from_history: bool = False) -> None:
    uid = user_id(update)
    profile = db.get_profile(target_id)
    if not profile or profile["status"] != "approved" or not profile["photo_file_id"]:
        await update.effective_message.reply_text(local(uid, "این پروفایل دیگر قابل نمایش نیست.", "This profile is no longer available."))
        return
    db.record_behavior(uid, "history_profile_open" if from_history else "profile_open", target_id, None)
    title = "👁 Previous profile\n\n" if lang_of(uid) == "en" else "👁 پروفایل قبلی\n\n"
    await update.effective_message.reply_photo(profile["photo_file_id"], caption=title + format_profile(profile, lang_of(uid)), parse_mode=ParseMode.HTML, reply_markup=profile_actions(target_id, lang_of(uid)))


def _short_chat_text(row) -> str:
    msg_type = row["last_message_type"] if "last_message_type" in row.keys() else None
    txt = row["last_text"] if "last_text" in row.keys() else None
    if not txt:
        if msg_type and msg_type != "text":
            return f"[{msg_type}]"
        return "بدون پیام"
    txt = str(txt).replace("\n", " ").strip()
    return txt[:55] + ("…" if len(txt) > 55 else "")


def _chat_limit_status(uid: int, chat_id: int) -> tuple[int, int, bool]:
    used = db.count_chat_messages_by_sender(chat_id, uid, text_only=False)
    limit = db.chat_message_limit()
    return used, limit, used >= limit


def contact_unlock_message(uid: int, chat_id: int) -> str:
    return local(
        uid,
        "⛔ ارسال آیدی، شماره، لینک و اطلاعات تماس در دوستینو غیرفعال است.",
        "⛔ Sending IDs, phone numbers, links, and contact details is disabled in Dostino.",
    )


def can_start_contact_share(uid: int, chat_id: int) -> tuple[bool, str]:
    return False, contact_unlock_message(uid, chat_id)

def format_chat_history_text(uid: int, chat_id: int, limit: int = 15) -> str:
    msgs = db.get_chat_messages(chat_id, limit=limit)
    used, lim, reached = _chat_limit_status(uid, chat_id)
    if lang_of(uid) == "en":
        lines = [f"💬 Chat #{chat_id}", f"Messages sent by you: {used}/{lim}", ""]
        if not msgs:
            lines.append("No messages yet. Send your first message here.")
        else:
            for m in msgs:
                who = "You" if int(m["sender_id"]) == uid else (m["sender_name"] or "User")
                body = m["text"] or f"[{m['message_type']}]"
                lines.append(f"{who}: {body}")
        lines.append("\nUse 🚪 Exit Chat whenever you want to leave this chat space.")
        return "\n".join(lines)
    lines = [f"💬 چت #{chat_id}", f"پیام‌های ارسال‌شده از سمت تو: {used}/{lim}", ""]
    if not msgs:
        lines.append("هنوز پیامی ثبت نشده. اولین پیام را همینجا بفرست.")
    else:
        for m in msgs:
            who = "تو" if int(m["sender_id"]) == uid else (m["sender_name"] or "کاربر")
            body = m["text"] or f"[{m['message_type']}]"
            lines.append(f"{who}: {body}")
    lines.append("\nهر وقت خواستی از فضای چت خارج شوی، دکمه 🚪 خروج از چت را بزن.")
    return "\n".join(lines)


async def start_contact_share_ui(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    uid = user_id(update)
    context.user_data.pop("contact_flow", None)
    await update.effective_message.reply_text(contact_unlock_message(uid, chat_id))


async def show_chats(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    chats = db.get_user_chats(uid)
    if not chats:
        await update.effective_message.reply_text(local(uid, "هنوز چت فعالی نداری. بعد از مچ شدن چت باز می‌شود.", "You do not have any active chats yet. A chat opens after a match."))
        return
    rows = []
    lines = [local(uid, "💬 چت‌های من", "💬 My Chats"), ""]
    for c in chats[:20]:
        unread = int(c["unread_count"] or 0) if "unread_count" in c.keys() else 0
        badge = f" 🔴 {unread}" if unread else ""
        preview = _short_chat_text(c)
        peer_name = c["peer_nickname"] or c["peer_id"]
        lines.append(f"• #{c['id']} | {peer_name}{badge}\n  {preview}")
        rows.append([InlineKeyboardButton(f"💬 {peer_name}{badge} | #{c['id']}", callback_data=f"open_chat:{c['id']}")])
    await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))


async def open_chat(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    uid = user_id(update)
    peer_id = db.get_peer_id(chat_id, uid)
    if not peer_id:
        await update.effective_message.reply_text(local(uid, "این چت فعال نیست یا به تو تعلق ندارد.", "This chat is not active or does not belong to you."))
        return
    context.user_data["active_chat_id"] = chat_id
    db.mark_chat_read(chat_id, uid)
    await update.effective_message.reply_text(
        format_chat_history_text(uid, chat_id, limit=18),
        reply_markup=chat_space_keyboard(lang_of(uid)),
    )


async def handle_anonymous_chat(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = user_id(update)
    chat_id = context.user_data.get("active_chat_id")
    if not chat_id:
        return False
    chat_id = int(chat_id)
    peer_id = db.get_peer_id(chat_id, uid)
    if not peer_id:
        context.user_data.pop("active_chat_id", None)
        await update.effective_message.reply_text(local(uid, "این چت بسته شده است.", "This chat is closed."), reply_markup=menu_for(uid))
        return True

    text = update.effective_message.text or update.effective_message.caption or ""
    cleaned_text, removed_contact = strip_disallowed_contact(text, lang_of(uid))
    if removed_contact:
        await safe_delete(update)
        text = cleaned_text.strip()
        if not text or text.replace("[حذف شد]", "").strip() == "":
            await send_after_delete(
                update, context,
                local(uid, "⛔ پیام فقط شامل لینک، آیدی یا شماره بود و ارسال نشد.", "⛔ The message only contained contact details and was not sent."),
                reply_markup=chat_space_keyboard(lang_of(uid)),
            )
            return True
        await send_after_delete(
            update, context,
            local(uid, "⚠️ لینک، آیدی یا شماره از پیام حذف شد و متن باقی‌مانده ارسال می‌شود.", "⚠️ Contact details were removed; the remaining text will be sent."),
            reply_markup=chat_space_keyboard(lang_of(uid)),
        )

    sent_count, limit, _ = _chat_limit_status(uid, chat_id)
    if sent_count >= limit and not db.is_vip(uid):
        await update.effective_message.reply_text(local(
            uid,
            f"🔒 محدودیت پیام این چت برای تو پر شده است: {sent_count}/{limit}.\nبرای ادامه چت، VIP تهیه کن.",
            f"🔒 You reached this chat message limit: {sent_count}/{limit}.\nUpgrade to VIP to keep chatting.",
        ), reply_markup=chat_space_keyboard(lang_of(uid)))
        return True

    if text:
        db.add_message(chat_id, uid, text, original_message_id=update.effective_message.message_id)
        db.mark_chat_read(chat_id, uid)
        sender_profile = db.get_profile(uid)
        sender_name = sender_profile["nickname"] if sender_profile and sender_profile["nickname"] else ("Someone" if lang_of(peer_id) == "en" else "یک نفر")
        try:
            await context.bot.send_message(
                peer_id,
                local(peer_id, f"💬 پیام جدید از {sender_name}:\n{text}", f"💬 New message from {sender_name}:\n{text}"),
                reply_markup=chat_controls(chat_id, lang_of(peer_id)),
            )
        except Forbidden:
            await update.effective_message.reply_text(local(uid, "طرف مقابل ربات را بلاک کرده یا در دسترس نیست.", "The other user blocked the bot or is unavailable."))
            return True
        # No sent confirmation, so the chat feels like a real chat space.
        sent_after = db.count_chat_messages_by_sender(chat_id, uid, text_only=False)
        if sent_after == limit:
            await update.effective_message.reply_text(local(
                uid,
                f"🔐 به سقف {limit} پیام این چت رسیدی. برای ادامه گفتگو، اشتراک VIP لازم است.",
                f"🔐 You reached the {limit}-message limit in this chat. A VIP subscription is required to continue the conversation.",
            ), reply_markup=chat_space_keyboard(lang_of(uid)))
        return True

    await update.effective_message.reply_text(local(uid, "فعلاً فقط پیام متنی در این بخش پشتیبانی می‌شود.", "Only text messages are supported here for now."), reply_markup=chat_space_keyboard(lang_of(uid)))
    return True


async def handle_contact_flow(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not context.user_data.get("contact_flow"):
        return False
    uid = user_id(update)
    context.user_data.pop("contact_flow", None)
    await safe_delete(update)
    await update.effective_message.reply_text(local(uid, "⛔ اشتراک‌گذاری اطلاعات تماس غیرفعال است.", "⛔ Contact sharing is disabled."))
    return True

def format_vip_plans_text(plans, payment_settings: dict[str, str] | None = None, lang: str = "fa") -> str:
    if not plans:
        return "No active VIP plans are available yet." if lang == "en" else "فعلاً پلن VIP فعالی تعریف نشده."
    lines = (["⭐ Active VIP & Super Like plans:", ""] if lang == "en" else ["⭐ پلن‌های فعال VIP و سوپرلایک:", ""])
    for plan in plans:
        product_type = plan["product_type"] if "product_type" in plan.keys() else "vip"
        if lang == "en":
            if product_type == "super_like_pack":
                kind = f"💎 Super Like pack ({int(plan['credit_amount'] or 0)} credits)"
                duration = "Credits"
            elif product_type == "gold_super_like_pack":
                kind = f"👑 Golden Super Like pack ({int(plan['gold_credit_amount'] or 0)} credits)"
                duration = "Credits"
            else:
                kind = "⭐ VIP"
                duration = f"{plan['days']} days"
            desc = f" - {plan['description']}" if plan["description"] else ""
            lines.append(f"• {kind} | {plan['title']} | {duration} | {price_line(plan, payment_settings)}{desc}")
        else:
            if product_type == "super_like_pack":
                kind = f"💎 پک سوپرلایک ({int(plan['credit_amount'] or 0)} عدد)"
                duration = "اعتباری"
            elif product_type == "gold_super_like_pack":
                kind = f"👑 پک سوپرلایک طلایی ({int(plan['gold_credit_amount'] or 0)} عدد)"
                duration = "اعتباری"
            else:
                kind = "⭐ VIP"
                duration = f"{plan['days']} روز"
            desc = f" - {plan['description']}" if plan["description"] else ""
            lines.append(f"• {kind} | {plan['title']} | {duration} | {price_line(plan, payment_settings)}{desc}")
    return "\n".join(lines)


def format_admin_plan_detail(plan) -> str:
    status = "فعال" if plan["is_active"] else "غیرفعال"
    return (
        f"📦 پلن VIP #{plan['id']}\n\n"
        f"نام: {plan['title']}\n"
        f"مدت: {plan['days']} روز\n"
        f"قیمت: {plan['price_toman']:,} تومان\n"
        f"وضعیت: {status}\n"
        f"توضیح: {plan['description'] or '-'}"
    )


async def show_settings(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    await update.effective_message.reply_text(local(uid, "⚙️ تنظیمات", "⚙️ Settings"), reply_markup=settings_keyboard(lang_of(uid)))


async def show_incoming_likes(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = user_id(update)
    lang = lang_of(uid)
    if not db.is_vip(uid):
        await update.effective_message.reply_text(local(uid, "❤️ دیدن کسانی که لایکت کرده‌اند مخصوص VIP است. از بخش ⭐ VIP می‌توانی پلن‌ها و پک‌های سوپرلایک را ببینی.", "❤️ Seeing who liked you is a VIP feature. Check ⭐ VIP for plans and Super Like packs."))
        return
    likes = db.incoming_likes(uid, 10)
    if not likes:
        await update.effective_message.reply_text(local(uid, "فعلاً لایک جدیدی نداری.", "You have no new likes yet."))
        return
    await update.effective_message.reply_text(local(uid, f"❤️ {len(likes)} نفر آخر که تو را لایک کرده‌اند:", f"❤️ Last {len(likes)} people who liked you:"))
    for p in likes:
        text = ("❤️ این کاربر تو را لایک کرده:\n\n" if lang == "fa" else "❤️ This user liked you:\n\n") + format_profile(p, lang)
        if p["photo_file_id"]:
            await update.effective_message.reply_photo(p["photo_file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=incoming_like_actions(p["user_id"]))
        else:
            await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=incoming_like_actions(p["user_id"]))


async def show_admin_vip_plans(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    plans = db.get_vip_plans(active_only=False)
    if not plans:
        await update.effective_message.reply_text("هنوز پلنی ساخته نشده.", reply_markup=admin_vip_keyboard())
        return
    lines = ["📋 مدیریت پلن‌های VIP", ""]
    for plan in plans:
        status = "✅ فعال" if plan["is_active"] else "⛔ غیرفعال"
        lines.append(f"#{plan['id']} | {plan['title']} | {plan['days']} روز | {plan['price_toman']:,} تومان | {status}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=admin_vip_plans_keyboard(plans))


async def show_admin_plan_detail(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, plan_id: int) -> None:
    plan = db.get_vip_plan(plan_id)
    if not plan:
        await update.effective_message.reply_text("پلن پیدا نشد.")
        return
    await update.effective_message.reply_text(format_admin_plan_detail(plan), reply_markup=admin_vip_plan_manage_keyboard(plan_id, bool(plan["is_active"])))


async def handle_support_state(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = user_id(update)
    msg = update.effective_message
    text = (msg.text or "").strip() if msg else ""
    state = context.user_data.get("support_state")
    if not state:
        return False

    if state == "payment_discount_code":
        plan_id = int(context.user_data.get("payment_plan_id") or 0)
        code = text.strip().upper()
        row = db.get_discount_code(code, uid)
        if not row:
            await msg.reply_text("کد تخفیف معتبر نیست، منقضی شده یا برای حساب شما نیست.")
            return True
        context.user_data["payment_discount_code"] = row["code"]
        context.user_data["payment_discount_percent"] = int(row["percent"])
        context.user_data["support_state"] = None
        context.user_data.pop("support_state", None)
        plan = db.get_vip_plan(plan_id)
        await msg.reply_text(
            f"✅ کد تخفیف {row['percent']}٪ اعمال شد.\n\n"
            f"قیمت جدید:\n{payment_price_text(plan, int(row['percent'])) if plan else '-'}\n\n"
            "حالا روش پرداخت را انتخاب کن.",
            reply_markup=payment_methods_keyboard(plan_id, db.get_payment_settings(), lang=lang_of(uid)),
        )
        return True

    if state == "new_ticket_subject":
        category_id = int(context.user_data.get("support_category_id"))
        if len(text) < 2 or len(text) > 120:
            await msg.reply_text("موضوع تیکت را بین ۲ تا ۱۲۰ کاراکتر بفرست.")
            return True
        try:
            if not is_admin(uid) and not db.check_rate_limit(uid, "ticket_create", 5, 24*60*60):
                await msg.reply_text(local(uid, "⛔ امروز بیش از حد تیکت ساختی. لطفاً تیکت‌های قبلی را ادامه بده.", "⛔ You created too many tickets today. Please continue your existing tickets."))
                return True
            ticket_id = db.create_ticket(uid, category_id, text)
        except Exception as e:
            await msg.reply_text(f"خطا در ساخت تیکت: {e}")
            return True
        context.user_data.pop("support_state", None)
        context.user_data.pop("support_category_id", None)
        context.user_data["support_reply_ticket"] = ticket_id
        # Keep payment metadata for the first receipt message if this ticket came from payment flow.
        await msg.reply_text(
            f"✅ تیکت #{ticket_id} ساخته شد. حالا متن پیام یا عکس رسید را بفرست.\n"
            "در پشتیبانی ارسال عکس آزاد است، ولی فقط داخل همین تیکت ذخیره می‌شود."
        )
        await notify_admins_ticket(context, ticket_id)
        return True

    if state == "user_ticket_reply_text" or "support_reply_ticket" in context.user_data:
        ticket_id = int(context.user_data.get("reply_ticket_id") or context.user_data.get("support_reply_ticket"))
        if not text:
            await msg.reply_text("متن پیام را بفرست یا از دکمه ارسال عکس استفاده کن.")
            return True
        try:
            db.add_ticket_message(ticket_id, uid, "user", text=text, message_type="text")
            # If this is a payment receipt ticket, also create a pending receipt record once.
            plan_id = context.user_data.pop("payment_plan_id", None)
            method = context.user_data.pop("payment_method", None)
            if plan_id:
                plan = db.get_vip_plan(int(plan_id))
                receipt_kwargs = payment_receipt_kwargs_from_context(context, plan)
                receipt_id = db.create_payment_receipt(
                    uid, int(plan_id), str(method or "other"), None, text,
                    ticket_id=ticket_id,
                    tx_hash=text.strip() if str(method or "") in {"usdt_trc20", "trx"} else None,
                    **receipt_kwargs,
                )
                db.add_ticket_message(ticket_id, uid, "user", text=f"[رسید پرداخت ثبت شد: #{receipt_id}]", message_type="text")
        except Exception as e:
            await msg.reply_text(f"خطا در ثبت پیام تیکت: {e}")
            return True
        context.user_data.pop("support_state", None)
        context.user_data.pop("reply_ticket_id", None)
        context.user_data.pop("support_reply_ticket", None)
        await msg.reply_text(local(uid, f"✅ پیام شما در تیکت #{ticket_id} ثبت شد.", f"✅ Your message was added to ticket #{ticket_id}."), reply_markup=menu_for(uid))
        await notify_admins_ticket(context, ticket_id)
        return True

    return False


async def handle_admin_state(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = user_id(update)
    if not is_admin(uid):
        return False
    state = context.user_data.get("admin_state")
    if not state:
        return False
    text = (update.effective_message.text or "").strip()

    if state == "admin_access_add_id":
        try:
            target_id = int(text)
        except ValueError:
            await update.effective_message.reply_text("آیدی عددی معتبر بفرست. مثال: 123456789")
            return True
        if target_id in settings.admin_ids:
            await update.effective_message.reply_text("این کاربر جزو ادمین‌های اصلی .env است و همین حالا دسترسی کامل دارد.")
            context.user_data.pop("admin_state", None)
            await show_admin_access_detail(update, context, target_id)
            return True
        db.add_admin(uid, target_id, permissions=[])
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(
            f"✅ کاربر {target_id} به لیست ادمین‌ها اضافه شد.\n\n"
            "حالا از دکمه‌های زیر می‌توانی همه دسترسی‌ها را یکجا بدهی یا فقط دسترسی‌های موردنیاز را فعال کنی."
        )
        try:
            await context.bot.send_message(target_id, "🛡 شما به‌عنوان ادمین ربات اضافه شدید. دسترسی‌های شما توسط مالک/مدیر ربات تنظیم می‌شود.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        await show_admin_access_detail(update, context, target_id)
        return True

    if state == "vip_add_user":
        try:
            target_id = int(text)
        except ValueError:
            await update.effective_message.reply_text("آیدی عددی کاربر را بفرست.")
            return True
        user = db.get_user(target_id)
        if not user:
            await update.effective_message.reply_text("این کاربر هنوز در دیتابیس نیست؛ باید یک‌بار /start زده باشد.")
            return True
        context.user_data["vip_target"] = target_id
        context.user_data.pop("admin_state", None)
        plans = db.get_vip_plans(active_only=True)
        await update.effective_message.reply_text(f"برای کاربر {target_id} کدام پلن VIP فعال شود؟", reply_markup=admin_select_vip_plan_keyboard(plans, target_id))
        return True

    if state == "vip_add_custom_days":
        try:
            days = int(text)
            if days <= 0 or days > 3650:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("تعداد روز معتبر بفرست. مثال: 30")
            return True
        target_id = int(context.user_data["vip_target"])
        try:
            until = db.set_vip(uid, target_id, days, f"مدت دلخواه {days} روز")
        except ValueError as e:
            await update.effective_message.reply_text(str(e))
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("vip_target", None)
        await update.effective_message.reply_text(f"✅ کاربر {target_id} تا تاریخ زیر VIP شد:\n{until}", reply_markup=admin_keyboard_for(user_id(update)))
        try:
            await context.bot.send_message(target_id, "⭐ حساب شما توسط ادمین VIP شد.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return True

    if state == "plan_add_title":
        if len(text) < 2 or len(text) > 60:
            await update.effective_message.reply_text("اسم پلن باید بین ۲ تا ۶۰ کاراکتر باشد. مثال: VIP سه‌روزه")
            return True
        context.user_data["plan_draft"] = {"title": text}
        context.user_data["admin_state"] = "plan_add_days"
        await update.effective_message.reply_text("مدت پلن را به روز بفرست. مثال: 30")
        return True

    if state == "plan_add_days":
        try:
            days = int(text)
            if days <= 0 or days > 3650:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("مدت معتبر نیست. یک عدد روز بفرست. مثال: 7")
            return True
        context.user_data.setdefault("plan_draft", {})["days"] = days
        context.user_data["admin_state"] = "plan_add_price"
        await update.effective_message.reply_text("قیمت پلن را به تومان و عددی بفرست. مثال: 129000")
        return True

    if state == "plan_add_price":
        try:
            price = int(text.replace(",", ""))
            if price < 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("قیمت تومان معتبر نیست. فقط عدد بفرست. مثال: 129000")
            return True
        context.user_data.setdefault("plan_draft", {})["price_toman"] = price
        context.user_data["admin_state"] = "plan_add_usdt"
        await update.effective_message.reply_text("قیمت پلن را به USDT روی شبکه TRC20 بفرست. مثال: 8 یا 8.5")
        return True

    if state == "plan_add_usdt":
        try:
            price_usdt = float(text.replace(",", "."))
            if price_usdt < 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("قیمت USDT معتبر نیست. مثال: 8 یا 8.5")
            return True
        context.user_data.setdefault("plan_draft", {})["price_usdt"] = price_usdt
        context.user_data["admin_state"] = "plan_add_trx"
        await update.effective_message.reply_text("قیمت پلن را به TRX بفرست. مثال: 80")
        return True

    if state == "plan_add_trx":
        try:
            price_trx = float(text.replace(",", "."))
            if price_trx < 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("قیمت TRX معتبر نیست. مثال: 80")
            return True
        draft = context.user_data.get("plan_draft", {})
        try:
            plan_id = db.create_vip_plan(uid, draft["title"], int(draft["days"]), int(draft.get("price_toman", 0)), price_usdt=float(draft.get("price_usdt", 0)), price_trx=price_trx)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا در ساخت پلن: {e}")
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("plan_draft", None)
        await update.effective_message.reply_text(f"✅ پلن جدید ساخته شد. شناسه پلن: {plan_id}", reply_markup=admin_vip_keyboard())
        return True

    if state in {"plan_edit_price", "plan_edit_usdt", "plan_edit_trx", "plan_edit_days", "plan_edit_title"}:
        plan_id = int(context.user_data.get("editing_plan_id"))
        try:
            if state == "plan_edit_price":
                value = int(text.replace(",", ""))
                db.update_vip_plan(uid, plan_id, "price_toman", value)
            elif state == "plan_edit_usdt":
                value = float(text.replace(",", "."))
                db.update_vip_plan(uid, plan_id, "price_usdt", value)
            elif state == "plan_edit_trx":
                value = float(text.replace(",", "."))
                db.update_vip_plan(uid, plan_id, "price_trx", value)
            elif state == "plan_edit_days":
                value = int(text)
                db.update_vip_plan(uid, plan_id, "days", value)
            else:
                value = text.strip()
                db.update_vip_plan(uid, plan_id, "title", value)
        except Exception as e:
            await update.effective_message.reply_text(f"مقدار معتبر نیست: {e}")
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("editing_plan_id", None)
        await update.effective_message.reply_text("✅ پلن آپدیت شد.")
        await show_admin_plan_detail(update, context, plan_id)
        return True

    if state == "vip_remove_user":
        try:
            target_id = int(text)
        except ValueError:
            await update.effective_message.reply_text("آیدی عددی کاربر را بفرست.")
            return True
        db.remove_vip(uid, target_id)
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(f"✅ VIP کاربر {target_id} حذف شد.", reply_markup=admin_keyboard_for(user_id(update)))
        try:
            await context.bot.send_message(target_id, "⭐ اشتراک VIP شما توسط ادمین حذف شد.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return True

    if state == "admin_user_lookup":
        try:
            target_id = int(text)
        except ValueError:
            await update.effective_message.reply_text("آیدی عددی کاربر را بفرست.")
            return True
        context.user_data.pop("admin_state", None)
        await show_admin_user(update, context, target_id)
        return True

    if state == "admin_chat_lookup":
        try:
            chat_id = int(text)
        except ValueError:
            await update.effective_message.reply_text("شماره چت را عددی بفرست. مثال: 12")
            return True
        context.user_data.pop("admin_state", None)
        await send_admin_chat_view(update, context, chat_id)
        return True

    if state == "join_add":
        parts = [part.strip() for part in text.split("|")]
        if len(parts) != 3:
            await update.effective_message.reply_text(
                "فرمت درست:\n@channel یا -100... | عنوان کانال | لینک عضویت\n\nمثال:\n@vordexfx | کانال اصلی | https://t.me/vordexfx"
            )
            return True
        chat_ref, title, invite_link = parts
        try:
            channel_id = db.add_required_channel(uid, title, chat_ref, invite_link)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا در افزودن کانال: {e}")
            return True
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(
            f"✅ کانال عضویت اجباری اضافه شد. شناسه داخلی: {channel_id}\n"
            "برای کانال خصوصی، ربات باید ادمین کانال باشد و chat_ref باید آیدی عددی -100... باشد.",
            reply_markup=admin_keyboard_for(user_id(update)),
        )
        return True

    if state == "discount_user_target":
        try:
            target_id = int(text)
            percent = int(context.user_data["discount_percent"])
            if not db.get_user(target_id):
                await update.effective_message.reply_text("این کاربر در دیتابیس نیست؛ باید اول /start زده باشد.")
                return True
        except Exception:
            await update.effective_message.reply_text("آیدی عددی معتبر بفرست.")
            return True
        sent = await send_discount_to_user(context, uid, target_id, percent, "admin_specific_user")
        context.user_data.pop("admin_state", None)
        context.user_data.pop("discount_percent", None)
        await update.effective_message.reply_text("✅ کد ساخته و ارسال شد." if sent else "کد ساخته شد ولی ارسال پیام به کاربر ناموفق بود.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state == "discount_random_count":
        try:
            count = int(text)
            percent = int(context.user_data["discount_percent"])
            if count <= 0 or count > 500:
                raise ValueError
        except Exception:
            await update.effective_message.reply_text("تعداد معتبر بفرست؛ بین ۱ تا ۵۰۰.")
            return True
        users = db.random_users(count, exclude_vip=True)
        sent = 0
        for u in users:
            if await send_discount_to_user(context, uid, int(u["tg_id"]), percent, "admin_random_users"):
                sent += 1
        context.user_data.pop("admin_state", None)
        context.user_data.pop("discount_percent", None)
        await update.effective_message.reply_text(f"✅ برای {sent} نفر از {len(users)} کاربر رندوم کد تخفیف ارسال شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state == "discount_inactive_count":
        try:
            count = int(text)
            percent = int(context.user_data["discount_percent"])
            days = int(db.get_marketing_setting("inactive_days", "7"))
            if count <= 0 or count > 1000:
                raise ValueError
        except Exception:
            await update.effective_message.reply_text("تعداد معتبر بفرست؛ بین ۱ تا ۱۰۰۰.")
            return True
        users = db.inactive_users(days, count)
        sent = 0
        for u in users:
            if await send_discount_to_user(context, uid, int(u["tg_id"]), percent, f"inactive_{days}_days"):
                sent += 1
        context.user_data.pop("admin_state", None)
        context.user_data.pop("discount_percent", None)
        await update.effective_message.reply_text(f"✅ برای {sent} نفر از کاربران غیرفعال کد تخفیف ارسال شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state and str(state).startswith("crm_setting:"):
        key = str(state).split(":", 1)[1]
        try:
            if key in {"inactive_discount_percent", "like_reward_percent", "vip_expiry_discount_percent"}:
                value = str(parse_percent(text))
            else:
                number = int(text)
                if number <= 0 or number > 10000:
                    raise ValueError
                value = str(number)
            db.set_marketing_setting(uid, key, value)
        except Exception as e:
            await update.effective_message.reply_text(f"مقدار معتبر نیست: {e}")
            return True
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text("✅ تنظیمات اتوماسیون ذخیره شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state and str(state).startswith("payment_setting:"):
        key = str(state).split(":", 1)[1]
        try:
            db.set_payment_setting(uid, key, text)
        except Exception as e:
            await update.effective_message.reply_text(f"مقدار معتبر نیست: {e}")
            return True
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text("✅ تنظیمات پرداخت ذخیره شد.", reply_markup=payment_settings_keyboard(db.get_payment_settings()), parse_mode=ParseMode.HTML)
        await update.effective_message.reply_text(payment_settings_text(), parse_mode=ParseMode.HTML)
        return True

    if state == "admin_ticket_reply_text":
        ticket_id = int(context.user_data.get("admin_reply_ticket_id"))
        if len(text) < 1:
            await update.effective_message.reply_text("متن پاسخ را بفرست.")
            return True
        try:
            db.add_ticket_message(ticket_id, uid, "admin", text=text, message_type="text")
            await send_ticket_message_to_user(context, ticket_id, text=text)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا در ارسال پاسخ: {e}")
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("admin_reply_ticket_id", None)
        await update.effective_message.reply_text("✅ پاسخ تیکت ارسال شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state == "admin_ticket_internal_note":
        ticket_id = int(context.user_data.get("admin_reply_ticket_id"))
        try:
            db.set_ticket_internal_note(uid, ticket_id, text)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا در ذخیره یادداشت: {e}")
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("admin_reply_ticket_id", None)
        await update.effective_message.reply_text("✅ یادداشت داخلی ذخیره شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    if state == "admin_ticket_search":
        context.user_data.pop("admin_state", None)
        q = text.strip().replace("#", "")
        if q.isdigit():
            ticket = db.get_ticket(int(q))
            if ticket:
                await show_admin_ticket(SimpleUpdate(update.effective_message, update.effective_user), context, int(q))
                return True
        rows = db.search_tickets(q, limit=20)
        if not rows:
            await update.effective_message.reply_text("🔎 تیکتی با این جستجو پیدا نشد.", reply_markup=admin_keyboard_for(uid))
            return True
        await update.effective_message.reply_text("🔎 نتایج جستجوی تیکت:", reply_markup=admin_tickets_keyboard(rows))
        return True

    if state == "admin_ticket_assign_to":
        ticket_id = int(context.user_data.get("admin_reply_ticket_id"))
        try:
            target_admin_id = int(text.strip())
            if not is_admin(target_admin_id):
                await update.effective_message.reply_text("این آیدی در ربات ادمین نیست. اول از بخش مدیریت ادمین‌ها اضافه‌اش کن.")
                return True
            db.assign_ticket(uid, ticket_id, target_admin_id)
        except Exception as e:
            await update.effective_message.reply_text(str(e))
            return True
        context.user_data.pop("admin_state", None)
        context.user_data.pop("admin_reply_ticket_id", None)
        await update.effective_message.reply_text(f"✅ تیکت #{ticket_id} به ادمین {target_admin_id} ارجاع شد.", reply_markup=admin_keyboard_for(uid))
        await show_admin_ticket(SimpleUpdate(update.effective_message, update.effective_user), context, ticket_id)
        return True

    if state == "admin_ticket_category_add":
        try:
            cat_id = db.add_ticket_category(uid, text)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا: {e}")
            return True
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(f"✅ دسته جدید ساخته شد: #{cat_id}", reply_markup=admin_ticket_categories_keyboard(db.get_ticket_categories(active_only=False)))
        return True

    if state == "chat_message_limit_set":
        try:
            limit = int(text.strip())
            db.set_chat_message_limit(user_id(update), limit)
        except Exception as e:
            await update.effective_message.reply_text(f"خطا: {e}\nعدد معتبر بین ۱ تا ۵۰۰ بفرست.")
            return True
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(f"✅ محدودیت پیام هر نفر در هر چت روی {db.chat_message_limit()} تنظیم شد.", reply_markup=admin_keyboard_for(user_id(update)))
        await show_admin_chat_limits(update, context)
        return True

    if state == "broadcast":
        ids = db.all_user_ids()
        sent = 0
        for target_id in ids:
            try:
                await context.bot.send_message(target_id, f"📢 پیام مدیریت:\n\n{text}")
                sent += 1
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)
        context.user_data.pop("admin_state", None)
        await update.effective_message.reply_text(f"✅ پیام همگانی برای {sent} کاربر ارسال شد.", reply_markup=admin_keyboard_for(user_id(update)))
        return True

    return False


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    uid = user_id(update)
    db.refresh_temp_bans(uid)
    user = db.get_user(uid)
    text = (update.effective_message.text or "").strip()
    if settings.miniapp_only_users and not is_admin(uid):
        context.user_data.clear()
        await send_miniapp_entry(update, context, compact=True)
        return
    if user and user["is_banned"] and not is_admin(uid):
        await update.effective_message.reply_text(local(uid, "⛔ حساب شما بن شده است.", "⛔ Your account is banned."))
        return
    if not is_admin(uid) and not db.check_rate_limit(uid, "text", 60, 60):
        await update.effective_message.reply_text(local(uid, "⏳ پیام‌ها خیلی سریع ارسال می‌شوند. چند لحظه صبر کن.", "⏳ You are sending messages too fast. Please wait."))
        return

    # Global navigation must work even while the bot is waiting for an ID, price, ticket text, receipt, profile field, etc.
    if text in CANCEL_TEXTS:
        await cancel_current_operation(update, context)
        return
    if text in BACK_TEXTS:
        await back_current_operation(update, context)
        return

    if not has_selected_language(uid):
        context.user_data.clear()
        context.user_data["awaiting_initial_language"] = True
        await update.effective_message.reply_text(
            "🌐 لطفاً اول زبان ربات را انتخاب کن.\n\n🌐 Please choose your bot language first.",
            reply_markup=language_keyboard(lang_of(uid), include_back=False),
        )
        return

    # Chat-space quick buttons must work before normal menu routing.
    active_chat = context.user_data.get("active_chat_id")
    if active_chat:
        active_chat = int(active_chat)
        if is_text(text, "🚪 خروج از چت", "🚪 Exit Chat"):
            context.user_data.pop("active_chat_id", None)
            await update.effective_message.reply_text(local(uid, "🚪 از فضای چت خارج شدی. چت بسته نشد و از 💬 چت‌های من می‌توانی دوباره برگردی.", "🚪 You left the chat space. The chat is not closed; you can return from 💬 My Chats."), reply_markup=menu_for(uid))
            return
        if is_text(text, "🔐 ارسال آیدی/شماره", "🔐 Send ID/Phone"):
            await start_contact_share_ui(update, context, active_chat)
            return
        if is_text(text, "💬 چت‌های من", "💬 My Chats"):
            context.user_data.pop("active_chat_id", None)
            await show_chats(update, context)
            return
        if is_text(text, "🏠 منوی اصلی", "🏠 Main Menu"):
            context.user_data.pop("active_chat_id", None)
            await update.effective_message.reply_text(local(uid, "منوی اصلی", "Main menu"), reply_markup=menu_for(uid))
            return

    if context.user_data.get("pending_report_detail"):
        pr = context.user_data.pop("pending_report_detail")
        detail = text.strip()
        if detail and detail not in {"-", "ندارم", "skip", "Skip"}:
            db.update_report_details(int(pr["report_id"]), uid, detail)
            await update.effective_message.reply_text(local(uid, "✅ توضیح گزارش ثبت شد.", "✅ Report details saved."))
        else:
            await update.effective_message.reply_text(local(uid, "✅ گزارش بدون توضیح تکمیلی ثبت شد.", "✅ Report saved without extra details."))
        return

    if not await enforce_required_join(update, context):
        return

    if await handle_support_state(update, context):
        return
    if await handle_admin_state(update, context):
        return
    if await handle_contact_flow(update, context):
        return
    if await handle_edit_or_filter_state(update, context):
        return
    if await handle_profile_input(update, context):
        return

    text = (update.effective_message.text or "").strip()

    if is_text(text, "🛠 پنل ادمین", "🛠 Admin Panel"):
        await admin(update, context)
        return
    if is_text(text, "🏠 منوی اصلی", "🏠 Main Menu"):
        _clear_current_operation(context)
        await update.effective_message.reply_text(local(uid, "منوی اصلی", "Main menu"), reply_markup=menu_for(uid))
        return
    if is_text(text, "👤 پروفایل من", "👤 My Profile"):
        await show_my_profile(update, context)
        return
    if is_text(text, "🔍 جستجو", "🔍 Search"):
        await browse_next(update, context)
        return
    if is_text(text, "💬 چت‌های من", "💬 My Chats"):
        await show_chats(update, context)
        return
    if text == "⭐ VIP":
        plans = db.get_vip_plans(active_only=True)
        payment_settings = db.get_payment_settings()
        if lang_of(uid) == "en":
            intro = (
                format_vip_plans_text(plans, payment_settings, lang="en") +
                "\n\nVIP benefits: more likes, more messages, higher discovery priority, seeing who liked you, advanced filters, and more Super Likes.\n"
                f"Active payment methods: {active_payment_methods_text(payment_settings, lang='en')}\n"
                "Only payment methods enabled by admin are shown. Super Like packs are also listed here."
            )
        else:
            intro = (
                format_vip_plans_text(plans, payment_settings) +
                "\n\nامکانات VIP: لایک بیشتر، پیام بیشتر، نمایش بالاتر، دیدن لایک‌کننده‌ها، فیلترهای حرفه‌ای و سوپرلایک بیشتر.\n"
                f"روش‌های پرداخت فعال: {active_payment_methods_text(payment_settings)}\n"
                "پک‌های سوپرلایک هم در همین بخش قابل خرید هستند و ادمین می‌تواند هر روش پرداخت را جداگانه فعال/غیرفعال کند."
            )
        await update.effective_message.reply_text(intro, reply_markup=user_vip_plans_keyboard(plans, payment_settings, lang_of(uid)) if plans else None)
        return
    if is_text(text, "❤️ لایک‌ها", "❤️ Likes"):
        await show_incoming_likes(update, context)
        return
    if is_text(text, "📩 پشتیبانی", "📩 Support"):
        await update.effective_message.reply_text(local(uid, "🎫 پشتیبانی تیکتی\nمی‌توانی تیکت دسته‌بندی‌شده بسازی، متن یا عکس بفرستی و پاسخ ادمین را همینجا دریافت کنی.", "🎫 Ticket Support\nCreate categorized tickets, send text/photos, and receive admin replies here."), reply_markup=support_home_keyboard(lang_of(uid)))
        return
    if is_text(text, "⚙️ تنظیمات", "⚙️ Settings"):
        await show_settings(update, context)
        return
    if is_text(text, "📜 قوانین", "📜 Rules"):
        await update.effective_message.reply_text(local(uid, PRIVACY_TEXT, PRIVACY_TEXT.replace("📜 قوانین و حریم خصوصی", "📜 Rules & Privacy")))
        return

    if is_admin(uid):
        required_admin_perm = ADMIN_TEXT_PERMISSIONS.get(text)
        if required_admin_perm and not is_admin_panel_available(required_admin_perm):
            await deny_disabled_panel(update, required_admin_perm)
            return
        if required_admin_perm and not has_admin_permission(uid, required_admin_perm):
            await deny_admin_permission(update, required_admin_perm)
            return

        if text == "📊 آمار کلی":
            s = db.stats()
            bs = db.behavior_stats()
            funnel = db.search_funnel()
            await update.effective_message.reply_text(
                "📊 آمار کلی\n\n"
                f"کاربران: {s['users']}\n"
                f"پروفایل تأییدشده: {s['approved_profiles']}\n"
                f"پروفایل در انتظار: {s['pending_profiles']}\n"
                f"پروفایل غیرفعال: {s['disabled_profiles']}\n"
                f"کاربران بن‌شده: {s['banned_users']}\n"
                f"کاربران VIP: {s['vip_users']}\n"
                f"مچ‌ها: {s['matches']}\n"
                f"چت‌های فعال: {s['active_chats']}\n"
                f"پیام‌ها: {s['messages']}\n"
                f"مدیا/تماس مسدودشده: {s['blocked_media']}\n"
                f"گزارش‌های باز: {s['open_reports']}\n"
                f"کانال‌های عضویت اجباری: {s['required_channels']}\n"
                f"کدهای تخفیف: {s['discount_codes']}\n"
                f"رویدادهای CRM: {s['crm_events']}\n"
                f"تیکت‌های باز: {s['support_open']}\n"
                f"رسیدهای پرداخت در انتظار: {s['payment_pending']}\n\n"
                "📈 رفتار کاربران امروز/۲۴ ساعت اخیر\n"
                f"جستجو امروز: {bs['search_today']} | بازدید ۲۴ساعت: {funnel['views_24h']}\n"
                f"لایک امروز: {bs['likes_today']} | سوپرلایک امروز: {bs['super_likes_today']}\n"
                f"مچ امروز: {bs['matches_today']} | گزارش امروز: {bs['reports_today']}\n"
                f"کاربران فعال ۲۴ساعت: {bs['active_users_24h']}\n"
                f"نرخ لایک به بازدید ۲۴ساعت: {funnel.get('like_rate_24h', 0)}٪ | نرخ مچ به لایک: {funnel.get('match_rate_24h', 0)}٪"
            )
            return
        if text == "👥 مدیریت VIP":
            await update.effective_message.reply_text("مدیریت VIP:", reply_markup=admin_vip_keyboard())
            return
        if text == "👤 مدیریت کاربران":
            context.user_data["admin_state"] = "admin_user_lookup"
            await update.effective_message.reply_text("آیدی عددی کاربر را بفرست.")
            return
        if text == "💬 مشاهده چت‌ها":
            await show_admin_chats(update, context)
            return
        if text == "🖼 بررسی پروفایل‌ها":
            await show_pending_profiles(update, context)
            return
        if text == "⚠️ گزارش‌ها":
            await show_reports(update, context)
            return
        if text == "🔗 عضویت اجباری":
            channels = db.get_required_channels(active_only=False)
            await update.effective_message.reply_text(format_channels(channels), reply_markup=admin_required_join_keyboard(channels))
            return
        if text == "🎟 کد تخفیف":
            await update.effective_message.reply_text("🎟 مدیریت کدهای تخفیف", reply_markup=admin_discounts_keyboard())
            return
        if text == "🧩 CRM و اتوماسیون":
            await update.effective_message.reply_text("🧩 CRM و اتوماسیون بازاریابی", reply_markup=crm_keyboard())
            return
        if text == "🎫 تیکت‌ها":
            await show_admin_tickets(update, context)
            return
        if text == "💳 رسیدهای پرداخت":
            await show_payment_receipts(update, context)
            return
        if text == "📦 خروجی دیتابیس":
            await export_database(update, context)
            return
        if text == "🧑‍💼 مدیریت ادمین‌ها":
            await show_admin_access_home(update, context)
            return
        if text == "🛡 محدودیت چت":
            await show_admin_chat_limits(update, context)
            return
        if text == "🧱 مدیریت پنل‌ها":
            await show_admin_panel_management(update, context)
            return
        if text == "📢 پیام همگانی":
            context.user_data["admin_state"] = "broadcast"
            await update.effective_message.reply_text("متن پیام همگانی را بفرست.")
            return

    if await handle_anonymous_chat(update, context):
        return

    await update.effective_message.reply_text("از منو یک گزینه انتخاب کن.", reply_markup=menu_for(uid))



SUPER_LIKE_TEMPLATES = {
    "special": {
        "fa": "پروفایلت واقعاً خاص بود و دوست دارم بیشتر باهات آشنا بشم.",
        "en": "Your profile really stood out. I’d love to know you better.",
    },
    "interests": {
        "fa": "به‌نظر میاد علایق مشترک زیادی داریم. خوشحال می‌شم چت کنیم.",
        "en": "Looks like we share some interests. I’d be happy to chat.",
    },
    "respect": {
        "fa": "با احترام، دوست دارم فرصت آشنایی بیشتری داشته باشیم.",
        "en": "Respectfully, I’d like to have a chance to get to know you.",
    },
    "gold": {
        "fa": "سوپرلایک طلایی: پروفایلت برای من جزو پیشنهادهای ویژه بود.",
        "en": "Golden Super Like: your profile was one of my special picks.",
    },
}

async def perform_super_like(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, target_id: int, template_key: str = "special") -> None:
    uid = user_id(update)
    ms = db.marketing_settings()
    is_gold = template_key == "gold"
    normal_limit = int(ms.get("vip_daily_super_likes", "5") if db.is_vip(uid) else ms.get("free_daily_super_likes", "1"))
    gold_limit = int(ms.get("vip_daily_gold_super_likes", "1") if db.is_vip(uid) else ms.get("free_daily_gold_super_likes", "0"))
    normal_cost_for_gold = int(ms.get("gold_super_like_normal_credit_cost", "3"))

    if db.has_super_like(uid, target_id):
        await update.effective_message.reply_text(local(uid, "قبلاً به این کاربر سوپرلایک داده‌ای.", "You already sent this user a Super Like."))
        return
    if not db.check_rate_limit(uid, "super_like", 5, 3600):
        await update.effective_message.reply_text(local(uid, "⏳ سوپرلایک زیاد پشت‌سرهم فرستادی. کمی بعد دوباره امتحان کن.", "⏳ Too many Super Likes. Try again later."))
        return

    balance = db.super_like_balance(uid)
    used_paid_credit = False
    if is_gold:
        # Golden Super Like is designed as a monetized premium action: VIP gets a tiny daily quota; otherwise it uses paid credits.
        if db.count_today_gold_super_likes(uid) >= gold_limit:
            if not db.consume_super_like_credit(uid, gold=True, normal_cost=normal_cost_for_gold):
                await update.effective_message.reply_text(local(
                    uid,
                    f"👑 سوپرلایک طلایی امروزت تمام شده. برای ارسال طلایی، پک طلایی بخر یا {normal_cost_for_gold} اعتبار سوپرلایک عادی داشته باش.\nاعتبار فعلی: {balance['normal']} عادی | {balance['gold']} طلایی\nاز بخش ⭐ VIP می‌توانی پک سوپرلایک بخری.",
                    f"👑 You have no Golden Super Likes left today. Buy a Golden pack or use {normal_cost_for_gold} normal Super Like credits.\nCurrent balance: {balance['normal']} normal | {balance['gold']} golden\nYou can buy Super Like packs from ⭐ VIP.",
                ))
                return
            used_paid_credit = True
    else:
        if db.count_today_action("super_likes", "from_user_id", uid) >= normal_limit:
            if not db.consume_super_like_credit(uid, gold=False):
                await update.effective_message.reply_text(local(
                    uid,
                    f"💎 محدودیت سوپرلایک امروزت تمام شده و اعتبار اضافه نداری.\nاعتبار فعلی: {balance['normal']} عادی | {balance['gold']} طلایی\nبرای سوپرلایک بیشتر از بخش ⭐ VIP پک سوپرلایک بخر یا VIP شو.",
                    f"💎 You used all daily Super Likes and have no extra credits.\nCurrent balance: {balance['normal']} normal | {balance['gold']} golden\nBuy a Super Like pack or upgrade to VIP from ⭐ VIP.",
                ))
                return
            used_paid_credit = True

    target_lang = lang_of(target_id)
    msg_text = local(target_id, "سوپرلایک طلایی" if is_gold else "سوپرلایک ویژه", "Golden Super Like" if is_gold else "Special Super Like")
    stored_msg = "👑 GOLD" if is_gold else "SUPER LIKE"
    ok = db.add_super_like(uid, target_id, stored_msg)
    if not ok:
        await update.effective_message.reply_text(local(uid, "قبلاً به این کاربر سوپرلایک داده‌ای. پروفایل بعدی را می‌آورم...", "You already sent this user a Super Like. Loading next profile..."))
        await browse_next(update, context)
        return

    is_match = db.add_like(uid, target_id)
    db.record_behavior(uid, "gold_super_like" if is_gold else "super_like", target_id, f"template={template_key};paid_credit={used_paid_credit}")
    try:
        sender_profile = db.get_profile(uid)
        sender_name = sender_profile["nickname"] if sender_profile and sender_profile["nickname"] else ("Someone" if target_lang == "en" else "یک نفر")
        if is_gold:
            fa = f"👑💎 سوپرلایک طلایی داری!\n\n{sender_name} برایت سوپرلایک طلایی فرستاد و پروفایلت را واقعاً خاص دیده:\n«{msg_text}»\n\nاین درخواست در بخش ❤️ لایک‌ها بالاتر نمایش داده می‌شود."
            en = f"👑💎 You received a Golden Super Like!\n\n{sender_name} sent you a Golden Super Like:\n“{msg_text}”\n\nThis request is highlighted in ❤️ Likes."
        else:
            fa = f"💎 سوپرلایک ویژه داری!\n\n{sender_name} برایت سوپرلایک فرستاد:\n«{msg_text}»\n\nاز بخش ❤️ لایک‌ها می‌توانی بررسی کنی."
            en = f"💎 You received a special Super Like!\n\n{sender_name} sent you:\n“{msg_text}”\n\nCheck it in ❤️ Likes."
        await context.bot.send_message(target_id, local(target_id, fa, en))
    except Exception as exc:
        logger.warning("Non-critical Telegram operation failed: %s", exc)

    balance_after = db.super_like_balance(uid)
    if is_match:
        _, chat_id = db.create_match_and_chat(uid, target_id)
        context.user_data["active_chat_id"] = chat_id
        db.mark_chat_read(chat_id, uid)
        await update.effective_message.reply_text(local(uid, f"🎉 سوپرلایک باعث مچ شد! فضای چت #{chat_id} باز شد. پیام اولت را همینجا بفرست.", f"🎉 Your Super Like created a match! Chat space #{chat_id} is open. Send your first message here."), reply_markup=chat_space_keyboard(lang_of(uid)))
        try:
            await context.bot.send_message(target_id, local(target_id, f"🎉 سوپرلایک به مچ تبدیل شد! برای جواب دادن دکمه زیر را بزن.", f"🎉 A Super Like turned into a match! Tap below to reply."), reply_markup=chat_controls(chat_id, lang_of(target_id)))
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
    else:
        await update.effective_message.reply_text(local(
            uid,
            f"{'👑 سوپرلایک طلایی' if is_gold else '💎 سوپرلایک'} ارسال شد.\nاعتبار باقی‌مانده: {balance_after['normal']} عادی | {balance_after['gold']} طلایی\nپروفایل بعدی را می‌آورم...",
            f"{'👑 Golden Super Like' if is_gold else '💎 Super Like'} sent.\nRemaining balance: {balance_after['normal']} normal | {balance_after['gold']} golden\nLoading next profile...",
        ))
        await browse_next(update, context)

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await register_user(update, context)
    query = update.callback_query
    if not query:
        return
    await query.answer()
    uid = query.from_user.id
    data = query.data or ""

    if settings.miniapp_only_users and not is_admin(uid):
        context.user_data.clear()
        await query.message.reply_text(
            local(uid, "این بخش به مینی‌اپ منتقل شده است.", "This section has moved to the Mini App."),
            reply_markup=miniapp_button(settings.miniapp_url, lang_of(uid)) if settings.miniapp_url else None,
        )
        return

    if data == "noop":
        return
    if data == "global_cancel":
        await cancel_current_operation(SimpleUpdate(query.message, query.from_user), context)
        return
    if data == "back_main":
        _clear_current_operation(context)
        await query.message.reply_text("🔙 برگشتی به منوی اصلی.", reply_markup=menu_for(uid))
        return
    if data == "back_admin":
        _clear_current_operation(context)
        await admin(SimpleUpdate(query.message, query.from_user), context)
        return
    if data == "vip_back":
        plans = db.get_vip_plans(active_only=True)
        payment_settings = db.get_payment_settings()
        await query.message.reply_text(
            format_vip_plans_text(plans, payment_settings, lang_of(uid)) + "\n\n" + local(uid, f"روش‌های پرداخت فعال: {active_payment_methods_text(payment_settings)}", f"Active payment methods: {active_payment_methods_text(payment_settings, lang='en')}"),
            reply_markup=user_vip_plans_keyboard(plans, payment_settings, lang_of(uid)) if plans else None,
        )
        return

    if data.startswith("lang:"):
        selected = data.split(":", 1)[1]
        db.set_user_language(uid, selected)
        initial_flow = bool(context.user_data.get("awaiting_initial_language"))
        context.user_data.clear()
        if selected == "en":
            await query.message.reply_text("✅ Language set to English.")
        else:
            await query.message.reply_text("✅ زبان ربات فارسی شد.")
        if initial_flow:
            await continue_start_after_language(SimpleUpdate(query.message, query.from_user), context)
        else:
            await query.message.reply_text(local(uid, "به منوی اصلی برگشتی.", "Back to main menu."), reply_markup=menu_for(uid))
        return

    db.refresh_temp_bans(uid)
    user = db.get_user(uid)
    if user and user["is_banned"] and not is_admin(uid):
        await query.message.reply_text(local(uid, "⛔ حساب شما بن شده است.", "⛔ Your account is banned."))
        return

    if data == "required_join_check":
        await verify_required_join(update, context)
        return

    if not await enforce_required_join(SimpleUpdate(query.message, query.from_user), context):
        return

    if data == "accept_rules":
        await accept_rules(update, context)
        return

    if data.startswith("profile_gender:"):
        if context.user_data.get("profile_step") != "gender":
            return
        gender = data.split(":", 1)[1]
        db.update_profile_field(uid, "gender", gender)
        context.user_data["profile_step"] = "looking_for"
        await query.edit_message_text(local(uid, "دوست داری چه پروفایل‌هایی به تو پیشنهاد شود؟", "What profiles would you like to see?"), reply_markup=looking_for_keyboard(lang=lang_of(uid)))
        return

    if data.startswith("profile_looking:"):
        if context.user_data.get("profile_step") != "looking_for":
            return
        looking_for = data.split(":", 1)[1]
        db.update_profile_field(uid, "looking_for", looking_for)
        context.user_data["profile_step"] = "city"
        await query.edit_message_text("شهر خودت را بنویس. مثال: تهران")
        return

    if data == "skip_photo":
        if context.user_data.get("profile_step") != "photo":
            return
        await query.edit_message_text("عکس فعلاً رد شد.")
        await finalize_profile(SimpleUpdate(query.message, query.from_user), context)
        return

    if data == "browse_next":
        await browse_next(SimpleUpdate(query.message, query.from_user), context)
        return

    if data.startswith("like:") or data.startswith("like_back:"):
        target_id = int(data.split(":", 1)[1])
        limit = settings.vip_daily_likes if db.is_vip(uid) else settings.free_daily_likes
        if db.count_today("likes", "from_user_id", uid) >= limit:
            await query.message.reply_text("محدودیت لایک امروزت تمام شده. با VIP محدودیت بیشتر می‌شود.")
            return
        is_match = db.add_like(uid, target_id)
        await maybe_send_like_reward(context, target_id)
        if is_match:
            _, chat_id = db.create_match_and_chat(uid, target_id)
            context.user_data["active_chat_id"] = chat_id
            db.mark_chat_read(chat_id, uid)
            await query.message.reply_text(local(uid, f"🎉 مچ شدید! فضای چت #{chat_id} باز شد. پیام اولت را همینجا بفرست.", f"🎉 It’s a match! Chat space #{chat_id} is open. Send your first message here."), reply_markup=chat_space_keyboard(lang_of(uid)))
            try:
                await context.bot.send_message(target_id, local(target_id, f"🎉 یک مچ جدید داری! برای ورود و جواب دادن دکمه زیر را بزن.", f"🎉 You have a new match! Tap below to enter and reply."), reply_markup=chat_controls(chat_id, lang_of(target_id)))
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)
        else:
            await query.message.reply_text("❤️ لایک ثبت شد. پروفایل بعدی را می‌آورم...")
            await browse_next(SimpleUpdate(query.message, query.from_user), context)
        return

    if data.startswith("skip:"):
        target_id = int(data.split(":", 1)[1])
        db.add_skip(uid, target_id)
        await query.message.reply_text("رد شد. پروفایل بعدی را می‌آورم...")
        await browse_next(SimpleUpdate(query.message, query.from_user), context)
        return

    if data.startswith("super_like_menu:"):
        target_id = int(data.split(":", 1)[1])
        await query.message.reply_text(local(uid, "💎 نوع سوپرلایک را انتخاب کن:", "💎 Choose your Super Like style:"), reply_markup=super_like_templates_keyboard(target_id, lang_of(uid)))
        return

    if data.startswith("super_like_msg:"):
        _, target_raw, template_key = data.split(":", 2)
        await perform_super_like(SimpleUpdate(query.message, query.from_user), context, int(target_raw), template_key)
        return

    if data.startswith("super_like:"):
        target_id = int(data.split(":", 1)[1])
        await perform_super_like(SimpleUpdate(query.message, query.from_user), context, target_id, "special")
        return

    if data.startswith("report_start:"):
        target_id = int(data.split(":", 1)[1])
        await query.message.reply_text("دلیل گزارش را انتخاب کن / Choose report reason:", reply_markup=report_reasons_keyboard(target_id, lang=lang_of(uid)))
        return
    if data.startswith("report_reason:"):
        _, target_raw, chat_raw, reason_key = data.split(":", 3)
        target_id = int(target_raw)
        chat_id = int(chat_raw) if int(chat_raw) else None
        reason = REPORT_REASON_LABELS.get(reason_key, reason_key)
        try:
            report_id = db.add_report(uid, target_id, chat_id, reason)
        except FileExistsError:
            await query.message.reply_text(local(uid, "برای این کاربر یک گزارش باز داری؛ گزارش تکراری ثبت نشد.", "You already have an open report for this user; duplicate report rejected."))
            return
        except (PermissionError, ValueError) as exc:
            await query.message.reply_text(str(exc))
            return
        await query.message.reply_text(local(uid, f"⚠️ گزارش #{report_id} برای بررسی ادمین ثبت شد. هیچ مجازات خودکاری اعمال نمی‌شود.", f"⚠️ Report #{report_id} was queued for admin review. No automatic penalty is applied."))
        if not chat_id:
            await browse_next(SimpleUpdate(query.message, query.from_user), context)
        return

    if data.startswith("block:"):
        target_id = int(data.split(":", 1)[1])
        db.add_block(uid, target_id)
        await query.message.reply_text("🚫 کاربر بلاک شد. پروفایل بعدی را می‌آورم...")
        await browse_next(SimpleUpdate(query.message, query.from_user), context)
        return

    if data.startswith("chat_reply:"):
        chat_id = int(data.split(":", 1)[1])
        await open_chat(SimpleUpdate(query.message, query.from_user), context, chat_id)
        return

    if data.startswith("chat_exit:"):
        chat_id = int(data.split(":", 1)[1])
        if context.user_data.get("active_chat_id") == chat_id or str(context.user_data.get("active_chat_id")) == str(chat_id):
            context.user_data.pop("active_chat_id", None)
        await query.message.reply_text(local(uid, "🚪 از فضای چت خارج شدی. چت بسته نشد و از 💬 چت‌های من می‌توانی دوباره برگردی.", "🚪 You left the chat space. The chat is not closed; you can return from 💬 My Chats."), reply_markup=menu_for(uid))
        return

    if data.startswith("open_chat:"):
        chat_id = int(data.split(":", 1)[1])
        await open_chat(SimpleUpdate(query.message, query.from_user), context, chat_id)
        return

    if data.startswith("contact_start:") or data.startswith("contact_type:") or data.startswith("contact_accept:") or data.startswith("contact_reject:"):
        context.user_data.pop("contact_flow", None)
        await query.message.reply_text(local(uid, "⛔ اشتراک‌گذاری آیدی، شماره و لینک غیرفعال است.", "⛔ Sharing IDs, phone numbers, and links is disabled."))
        return

    if data.startswith("chat_report:"):
        chat_id = int(data.split(":", 1)[1])
        peer_id = db.get_peer_id(chat_id, uid)
        if peer_id:
            await query.message.reply_text("دلیل گزارش چت را انتخاب کن / Choose chat report reason:", reply_markup=report_reasons_keyboard(peer_id, chat_id, lang_of(uid)))
        return

    if data.startswith("chat_block:"):
        chat_id = int(data.split(":", 1)[1])
        peer_id = db.get_peer_id(chat_id, uid)
        if peer_id:
            db.add_block(uid, peer_id)
            context.user_data.pop("active_chat_id", None)
            await query.message.reply_text("🚫 کاربر بلاک شد و چت بسته شد.")
        return

    if data.startswith("chat_end:"):
        chat_id = int(data.split(":", 1)[1])
        peer_id = db.get_peer_id(chat_id, uid)
        if peer_id:
            db.close_chat(chat_id)
            context.user_data.pop("active_chat_id", None)
            await query.message.reply_text("چت بسته شد.")
            try:
                await context.bot.send_message(peer_id, "طرف مقابل چت را پایان داد.")
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)
        return

    if data.startswith("vip_info:"):
        plan_id = int(data.split(":", 1)[1])
        plan = db.get_vip_plan(plan_id)
        if not plan or not plan["is_active"]:
            await query.message.reply_text("این پلن در حال حاضر فعال نیست.")
            return
        code, percent = current_payment_discount(context)
        payment_settings = db.get_payment_settings()
        await query.message.reply_text(
            f"⭐ {plan['title']}\n\n"
            f"مدت: {plan['days']} روز\n"
            f"قیمت با روش‌های فعال:\n{payment_price_text(plan, percent, payment_settings)}\n"
            f"توضیح: {plan['description'] or '-'}\n\n"
            f"روش‌های پرداخت فعال: {active_payment_methods_text(payment_settings)}\n"
            "ابتدا یکی از روش‌های فعال را انتخاب کن؛ بعد از انتخاب روش، دکمه ثبت رسید نمایش داده می‌شود.",
            reply_markup=payment_methods_keyboard(plan_id, payment_settings, include_receipt=False, lang=lang_of(uid)),
        )
        return

    if data.startswith("pay_method:"):
        _, plan_id_raw, method = data.split(":")
        plan_id = int(plan_id_raw)
        plan = db.get_vip_plan(plan_id)
        if not plan or not plan["is_active"]:
            await query.message.reply_text("این پلن فعال نیست.")
            return
        if not db.payment_method_enabled(method):
            await query.message.reply_text("این روش پرداخت فعلاً توسط ادمین غیرفعال شده است.")
            return
        context.user_data["payment_plan_id"] = plan_id
        context.user_data["payment_method"] = method
        await query.message.reply_text(payment_instruction(plan, method, context, lang_of(uid)), parse_mode=ParseMode.HTML, reply_markup=payment_methods_keyboard(plan_id, db.get_payment_settings(), include_receipt=True, selected_method=method, lang=lang_of(uid)))
        return

    if data.startswith("pay_discount:"):
        plan_id = int(data.split(":", 1)[1])
        plan = db.get_vip_plan(plan_id)
        if not plan or not plan["is_active"]:
            await query.message.reply_text("این پلن فعال نیست.")
            return
        context.user_data["payment_plan_id"] = plan_id
        context.user_data["support_state"] = "payment_discount_code"
        await query.message.reply_text("کد تخفیف را بفرست. مثال: ABCD1234")
        return

    # User support callbacks.
    if data == "support_home":
        await query.message.reply_text(local(uid, "🎫 پشتیبانی تیکتی", "🎫 Ticket Support"), reply_markup=support_home_keyboard(lang_of(uid)))
        return
    if data == "support_new":
        cats = db.get_ticket_categories(active_only=True)
        await query.message.reply_text(local(uid, "دسته‌بندی تیکت را انتخاب کن:", "Choose a ticket category:"), reply_markup=support_categories_keyboard(cats, lang_of(uid)))
        return
    if data.startswith("support_new_category_payment:"):
        parts = data.split(":")
        plan_id = int(parts[1])
        method = parts[2] if len(parts) > 2 else str(context.user_data.get("payment_method") or "")
        if not method or not db.payment_method_enabled(method):
            await query.message.reply_text("لطفاً اول یکی از روش‌های پرداخت فعال را انتخاب کن.")
            return
        context.user_data["payment_method"] = method
        cats = db.get_ticket_categories(active_only=True)
        payment_cat = next((c for c in cats if "پرداخت" in c["title"] or "VIP" in c["title"].upper()), cats[0] if cats else None)
        if not payment_cat:
            await query.message.reply_text("دسته‌بندی پشتیبانی وجود ندارد.")
            return
        plan = db.get_vip_plan(plan_id)
        subject = f"رسید پرداخت پلن {plan['title'] if plan else plan_id}"
        ticket_id = db.create_ticket(uid, int(payment_cat["id"]), subject)
        context.user_data["support_reply_ticket"] = ticket_id
        context.user_data["payment_plan_id"] = plan_id
        context.user_data["payment_method"] = method
        code, percent = current_payment_discount(context)
        method_settings = {"card_enabled": "1" if method == "card" else "0", "usdt_trc20_enabled": "1" if method == "usdt_trc20" else "0", "trx_enabled": "1" if method == "trx" else "0"}
        price_hint = payment_price_text(plan, percent, method_settings) if plan else "-"
        await query.message.reply_text(
            f"✅ تیکت پرداخت #{ticket_id} ساخته شد.\n\n"
            f"پلن: {plan['title'] if plan else plan_id}\n"
            f"روش پرداخت: {payment_method_label(context.user_data.get('payment_method','other'))}\n"
            f"قیمت نهایی:\n{price_hint}\n\n"
            "حالا عکس رسید یا هش تراکنش را بفرست. اگر کد تخفیف داری، قبل از پرداخت از دکمه «وارد کردن کد تخفیف» استفاده کن."
        )
        await notify_admins_ticket(context, ticket_id)
        return

    if data.startswith("support_category:"):
        cat_id = int(data.split(":", 1)[1])
        context.user_data["support_category_id"] = cat_id
        context.user_data["support_state"] = "new_ticket_subject"
        await query.message.reply_text("موضوع کوتاه تیکت را بفرست. مثال: مشکل پرداخت VIP")
        return
    if data == "support_my":
        tickets = db.list_tickets(user_id=uid, limit=20)
        if not tickets:
            await query.message.reply_text(local(uid, "هنوز تیکتی نداری.", "You do not have any tickets yet."), reply_markup=support_home_keyboard(lang_of(uid)))
        else:
            await query.message.reply_text(local(uid, "📋 تیکت‌های من:", "📋 My Tickets:"), reply_markup=user_tickets_keyboard(tickets, lang_of(uid)))
        return
    if data.startswith("support_view:"):
        ticket_id = int(data.split(":", 1)[1])
        ticket = db.get_ticket(ticket_id)
        if not ticket or int(ticket["user_id"]) != uid:
            await query.message.reply_text(local(uid, "این تیکت به شما تعلق ندارد.", "This ticket does not belong to you."))
            return
        await show_support_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("support_user_reply:"):
        ticket_id = int(data.split(":", 1)[1])
        ticket = db.get_ticket(ticket_id)
        if not ticket or int(ticket["user_id"]) != uid or ticket["status"] not in {"open", "waiting_user"}:
            await query.message.reply_text("امکان پاسخ به این تیکت وجود ندارد.")
            return
        context.user_data["support_state"] = "user_ticket_reply_text"
        context.user_data["reply_ticket_id"] = ticket_id
        await query.message.reply_text(local(uid, "متن پاسخ را بفرست.", "Send your text reply."))
        return
    if data.startswith("support_user_photo:"):
        ticket_id = int(data.split(":", 1)[1])
        ticket = db.get_ticket(ticket_id)
        if not ticket or int(ticket["user_id"]) != uid or ticket["status"] not in {"open", "waiting_user", "reviewing"}:
            await query.message.reply_text("امکان ارسال عکس به این تیکت وجود ندارد.")
            return
        context.user_data["support_state"] = "user_ticket_reply_photo"
        context.user_data["reply_ticket_id"] = ticket_id
        await query.message.reply_text(local(uid, "عکس را بفرست. می‌توانی کپشن هم بنویسی.", "Send the photo. You may add a caption too."))
        return

    # User settings callbacks.
    if data == "settings_back":
        await show_settings(SimpleUpdate(query.message, query.from_user), context)
        return
    if data == "settings_edit_profile":
        await query.message.reply_text(local(uid, "کدام بخش پروفایل را ویرایش می‌کنی؟", "Which profile field do you want to edit?"), reply_markup=edit_profile_keyboard(lang_of(uid)))
        return
    if data == "settings_filters":
        await query.message.reply_text(filter_text(db.get_user_filter(uid)), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data == "settings_privacy":
        await query.message.reply_text(PRIVACY_TEXT)
        return
    if data == "settings_language":
        await query.message.reply_text(local(uid, "🌐 زبان ربات را انتخاب کن:", "🌐 Choose bot language:"), reply_markup=language_keyboard(lang_of(uid)))
        return
    if data == "settings_history" or data == "browse_history":
        await show_profile_history(SimpleUpdate(query.message, query.from_user), context)
        return
    if data.startswith("history_view:"):
        await show_specific_profile(SimpleUpdate(query.message, query.from_user), context, int(data.split(":",1)[1]), from_history=True)
        return
    if data == "reset_views":
        count = db.reset_profile_views(uid)
        await query.message.reply_text(local(uid, f"♻️ {count} پروفایل قبلی از تاریخچه حذف شد.", f"♻️ {count} viewed profiles were removed from your history."))
        return
    if data == "settings_blocks":
        blocks = db.get_blocks(uid)
        if not blocks:
            await query.message.reply_text(local(uid, "لیست بلاک‌شده‌ها خالی است.", "Your blocked list is empty."), reply_markup=settings_keyboard(lang_of(uid)))
        else:
            await query.message.reply_text(local(uid, "🚫 بلاک‌شده‌ها:", "🚫 Blocked users:"), reply_markup=block_list_keyboard(blocks, lang_of(uid)))
        return
    if data.startswith("unblock:"):
        target_id = int(data.split(":", 1)[1])
        db.unblock(uid, target_id)
        await query.message.reply_text(local(uid, "✅ کاربر از بلاک خارج شد.", "✅ User unblocked."))
        return
    if data == "settings_toggle_profile":
        profile = db.get_profile(uid)
        if not profile:
            await query.message.reply_text(local(uid, "پروفایل پیدا نشد.", "Profile not found."))
            return
        if profile["status"] == "approved":
            db.update_profile_field(uid, "status", "disabled")
            await query.message.reply_text("⏸ پروفایل غیرفعال شد و در جستجو نمایش داده نمی‌شود.")
        elif profile["status"] == "disabled":
            db.update_profile_field(uid, "status", "approved")
            await query.message.reply_text("✅ پروفایل دوباره فعال شد.")
        else:
            await query.message.reply_text("پروفایل فقط وقتی تأییدشده یا غیرفعال باشد قابل تغییر وضعیت است.")
        return
    if data == "settings_delete_account":
        await query.message.reply_text(local(uid, "آیا مطمئنی؟ با حذف حساب، پروفایل، لایک‌ها، مچ‌ها و چت‌ها حذف می‌شود.", "Are you sure? Deleting your account removes your profile, likes, matches, and chats."), reply_markup=delete_confirm_keyboard(lang_of(uid)))
        return
    if data == "delete_confirm":
        db.delete_user_account(uid, uid, by_admin=False)
        context.user_data.clear()
        await query.message.reply_text(local(uid, "🗑 حساب شما حذف شد. برای شروع دوباره /start بزن.", "🗑 Your account was deleted. Send /start to begin again."))
        return
    if data.startswith("edit_field:"):
        field = data.split(":", 1)[1]
        context.user_data["edit_field"] = field
        labels = {"nickname": "نام مستعار", "age": "سن", "city": "شهر", "goal": "هدف", "interests": "علایق", "bio": "بیو"}
        await query.message.reply_text(f"مقدار جدید برای {labels.get(field, field)} را بفرست.")
        return
    if data == "edit_gender_menu":
        await query.message.reply_text(local(uid, "جنسیت جدید را انتخاب کن:", "Choose your new gender:"), reply_markup=gender_keyboard("edit_gender", lang_of(uid)))
        return
    if data == "edit_looking_menu":
        await query.message.reply_text(local(uid, "دنبال چه پروفایل‌هایی هستی؟", "What profiles are you looking for?"), reply_markup=looking_for_keyboard("edit_looking", lang_of(uid)))
        return
    if data.startswith("edit_gender:"):
        gender = data.split(":", 1)[1]
        db.update_profile_field(uid, "gender", gender)
        await after_profile_changed(SimpleUpdate(query.message, query.from_user), context, uid)
        return
    if data.startswith("edit_looking:"):
        looking = data.split(":", 1)[1]
        db.update_profile_field(uid, "looking_for", looking)
        await after_profile_changed(SimpleUpdate(query.message, query.from_user), context, uid)
        return
    if data == "edit_photo":
        context.user_data["edit_photo"] = True
        await query.message.reply_text(photo_policy_for(uid))
        return
    if data == "filter_gender_menu":
        await query.message.reply_text("جنسیت فیلتر جستجو را انتخاب کن:", reply_markup=filter_gender_keyboard(lang=lang_of(uid)))
        return
    if data.startswith("filter_gender:"):
        value = data.split(":", 1)[1]
        db.update_user_filter(uid, "gender", value)
        await query.message.reply_text("✅ فیلتر جنسیت ذخیره شد.\n\n" + filter_text(db.get_user_filter(uid)), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data.startswith("filter_field:"):
        field = data.split(":", 1)[1]
        context.user_data["filter_field"] = field
        label = {"city": "شهر", "min_age": "حداقل سن", "max_age": "حداکثر سن"}.get(field, field)
        await query.message.reply_text(f"مقدار {label} را بفرست. برای حذف این فیلتر، - بفرست.")
        return
    if data == "filter_with_photo_menu":
        await query.message.reply_text(local(uid, "فقط پروفایل عکس‌دار نمایش داده شود؟", "Show only profiles with photos?"), reply_markup=yes_no_keyboard("filter_with_photo", lang_of(uid)))
        return
    if data == "filter_online_menu":
        await query.message.reply_text(local(uid, "فقط کاربران آنلاین/فعال اخیر نمایش داده شوند؟", "Show only online/recently active users?"), reply_markup=yes_no_keyboard("filter_online", lang_of(uid)))
        return
    if data.startswith("filter_with_photo:"):
        db.update_user_filter(uid, "with_photo", int(data.split(":", 1)[1]))
        await query.message.reply_text("✅ فیلتر ذخیره شد.\n\n" + filter_text(db.get_user_filter(uid)), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data.startswith("filter_online:"):
        db.update_user_filter(uid, "online_only", int(data.split(":", 1)[1]))
        await query.message.reply_text("✅ فیلتر ذخیره شد.\n\n" + filter_text(db.get_user_filter(uid)), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data == "filter_reset":
        db.reset_user_filter(uid)
        await query.message.reply_text(local(uid, "♻️ همه فیلترها حذف شد.", "♻️ All filters were reset."), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data == "filter_reset_views":
        count = db.reset_profile_views(uid)
        await query.message.reply_text(local(uid, f"👁 {count} پروفایل دیده‌شده ریست شد.", f"👁 {count} seen profiles were reset."), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return
    if data == "filter_reset_skips":
        count = db.reset_skips(uid)
        await query.message.reply_text(local(uid, f"↩️ {count} پروفایل ردشده دوباره قابل نمایش شد.", f"↩️ {count} skipped profiles can be shown again."), reply_markup=filter_settings_keyboard(lang_of(uid)))
        return

    # Admin callbacks after this point.
    if not is_admin(uid):
        await query.message.reply_text("⛔ دسترسی نداری.")
        return

    required_admin_perm = permission_for_admin_callback(data)
    if required_admin_perm and not is_admin_panel_available(required_admin_perm):
        await deny_disabled_panel(SimpleUpdate(query.message, query.from_user), required_admin_perm)
        return
    if required_admin_perm and not has_admin_permission(uid, required_admin_perm):
        await deny_admin_permission(SimpleUpdate(query.message, query.from_user), required_admin_perm)
        return

    if data == "noop":
        return

    if data == "chatlimit_set_message_limit":
        context.user_data["admin_state"] = "chat_message_limit_set"
        await query.message.reply_text(f"عدد محدودیت پیام هر نفر در هر چت را بفرست. مقدار فعلی: {db.chat_message_limit()}\nمثال: 15")
        return

    if data == "chatlimit_refresh":
        await show_admin_chat_limits(SimpleUpdate(query.message, query.from_user), context)
        return
    if data.startswith("chatlimit_toggle:"):
        key = data.split(":", 1)[1]
        try:
            enabled = db.toggle_chat_limit(uid, key)
        except ValueError as e:
            await query.message.reply_text(str(e))
            return
        label = CHAT_LIMIT_LABELS.get(key, key)
        await query.message.reply_text(f"✅ محدودیت «{label}» {'فعال شد و بسته است' if enabled else 'غیرفعال شد و آزاد است'}.")
        await show_admin_chat_limits(SimpleUpdate(query.message, query.from_user), context)
        return

    if data == "panel_refresh":
        await show_admin_panel_management(SimpleUpdate(query.message, query.from_user), context)
        return
    if data.startswith("panel_toggle:"):
        panel_key = data.split(":", 1)[1]
        if panel_key == "panels":
            await query.message.reply_text("⛔ پنل مدیریت پنل‌ها برای جلوگیری از قفل شدن ربات قابل غیرفعال‌سازی نیست.")
            return
        current = db.is_admin_panel_enabled(panel_key)
        db.set_admin_panel_enabled(uid, panel_key, not current)
        label = ADMIN_PERMISSION_LABELS.get(panel_key, panel_key)
        await query.message.reply_text(f"✅ وضعیت پنل «{label}» به {'فعال' if not current else 'غیرفعال'} تغییر کرد.")
        await show_admin_panel_management(SimpleUpdate(query.message, query.from_user), context)
        return

    if data == "admin_access_list":
        await show_admin_access_list(SimpleUpdate(query.message, query.from_user), context)
        return
    if data == "admin_access_add":
        context.user_data["admin_state"] = "admin_access_add_id"
        await query.message.reply_text("آیدی عددی کاربری که می‌خواهی ادمین شود را بفرست. اگر هنوز /start نزده باشد هم اضافه می‌شود، ولی برای دریافت پیام باید بعداً ربات را استارت کند.")
        return
    if data == "admin_access_logs":
        logs = db.recent_admin_access_logs(20)
        if not logs:
            await query.message.reply_text("هنوز تغییری در دسترسی ادمین‌ها ثبت نشده.", reply_markup=admin_access_home_keyboard())
            return
        lines = ["📝 آخرین تغییرات دسترسی ادمین‌ها:", ""]
        for l in logs:
            lines.append(f"#{l['id']} | ادمین: {l['admin_id']} | عملیات: {l['action']} | هدف: {l['target_user_id'] or '-'} | {l['meta'] or '-'} | {l['created_at']}")
        await query.message.reply_text("\n".join(lines), reply_markup=admin_access_home_keyboard())
        return
    if data.startswith("admin_access_view:"):
        target_id = int(data.split(":", 1)[1])
        await show_admin_access_detail(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_access_toggle:"):
        _, target_raw, permission = data.split(":", 2)
        target_id = int(target_raw)
        if is_owner_admin(target_id):
            await query.message.reply_text("👑 ادمین اصلی از داخل ربات قابل محدود شدن نیست.")
            return
        current = db.has_admin_permission(target_id, permission)
        db.set_admin_permission(uid, target_id, permission, not current)
        await query.message.reply_text("✅ دسترسی تغییر کرد.")
        await show_admin_access_detail(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_access_all:"):
        _, target_raw, mode = data.split(":", 2)
        target_id = int(target_raw)
        if is_owner_admin(target_id):
            await query.message.reply_text("👑 دسترسی ادمین اصلی همیشه کامل است.")
            return
        if mode == "grant":
            db.grant_all_admin_permissions(uid, target_id, ALL_ADMIN_PERMISSIONS)
            await query.message.reply_text("✅ همه دسترسی‌ها داده شد.")
        else:
            db.revoke_all_admin_permissions(uid, target_id)
            await query.message.reply_text("⛔ همه دسترسی‌ها گرفته شد. کاربر هنوز ادمین است ولی فقط تا زمانی که دسترسی بگیرد می‌تواند بخش‌ها را باز کند.")
        await show_admin_access_detail(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_access_remove:"):
        target_id = int(data.split(":", 1)[1])
        if is_owner_admin(target_id):
            await query.message.reply_text("👑 ادمین اصلی که داخل .env است قابل حذف از داخل ربات نیست.")
            return
        if target_id == uid:
            await query.message.reply_text("برای امنیت، نمی‌توانی دسترسی ادمین خودت را حذف کنی.")
            return
        db.remove_admin(uid, target_id)
        await query.message.reply_text(f"🗑 کاربر {target_id} از ادمین‌ها حذف شد.")
        try:
            await context.bot.send_message(target_id, "⛔ دسترسی ادمین شما توسط مالک/مدیر ربات حذف شد.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        await show_admin_access_list(SimpleUpdate(query.message, query.from_user), context)
        return

    if data == "payment_settings":
        await query.message.reply_text(payment_settings_text(), parse_mode=ParseMode.HTML, reply_markup=payment_settings_keyboard(db.get_payment_settings()))
        return
    if data.startswith("payment_toggle:"):
        method = data.split(":", 1)[1]
        try:
            enabled = db.toggle_payment_method(uid, method)
        except Exception as e:
            await query.message.reply_text(str(e))
            return
        await query.message.reply_text(
            f"✅ روش پرداخت {payment_method_label(method)} {'فعال' if enabled else 'غیرفعال'} شد.\n\n" + payment_settings_text(),
            parse_mode=ParseMode.HTML,
            reply_markup=payment_settings_keyboard(db.get_payment_settings()),
        )
        return

    if data.startswith("payment_set:"):
        key = data.split(":", 1)[1]
        labels = {
            "card_number": "شماره کارت را بفرست.",
            "card_holder": "نام صاحب کارت را بفرست.",
            "usdt_trc20_wallet": "آدرس ولت USDT روی شبکه TRC20 را بفرست.",
            "trx_wallet": "آدرس ولت TRX را بفرست.",
            "payment_note": "توضیح پرداخت را بفرست.",
        }
        context.user_data["admin_state"] = f"payment_setting:{key}"
        await query.message.reply_text(labels.get(key, "مقدار جدید را بفرست."))
        return
    if data == "payment_receipts":
        await show_payment_receipts(SimpleUpdate(query.message, query.from_user), context)
        return
    if data.startswith("payment_receipt:"):
        receipt_id = int(data.split(":", 1)[1])
        await show_payment_receipt(SimpleUpdate(query.message, query.from_user), context, receipt_id)
        return
    if data.startswith("payment_approve:"):
        receipt_id = int(data.split(":", 1)[1])
        receipt = db.get_payment_receipt(receipt_id)
        if not receipt:
            await query.message.reply_text("رسید پیدا نشد.")
            return
        try:
            result, plan, _updated_receipt = db.approve_payment_receipt(uid, receipt_id, "approved_by_admin")
        except ValueError as exc:
            await query.message.reply_text(f"⛔ {exc}")
            return
        if plan:
            product_type = str(plan["product_type"] or "vip") if "product_type" in plan.keys() else "vip"
            if product_type in {"super_like_pack", "gold_super_like_pack"}:
                normal = int(plan["credit_amount"] or 0) if "credit_amount" in plan.keys() else 0
                gold = int(plan["gold_credit_amount"] or 0) if "gold_credit_amount" in plan.keys() else 0
                await query.message.reply_text(f"✅ رسید یک‌بار و اتمیک تأیید شد و پک {plan['title']} فعال شد.\nاعتبار سوپرلایک: {normal} | طلایی: {gold}")
                try:
                    await context.bot.send_message(int(receipt["user_id"]), local(int(receipt["user_id"]), f"✅ رسید پرداخت شما تأیید شد و پک {plan['title']} فعال شد.\nاعتبار سوپرلایک: {normal} | سوپرلایک طلایی: {gold}", f"✅ Your payment was approved and {plan['title']} is now active.\nSuper Like credits: {normal} | Golden credits: {gold}"))
                except Exception:
                    logger.exception("payment approval notification failed", extra={"user_id": int(receipt["user_id"]), "receipt_id": receipt_id})
            elif product_type == "boost":
                await query.message.reply_text(f"✅ رسید تأیید شد و Boost پروفایل فعال شد.\n{result}")
                try:
                    await context.bot.send_message(int(receipt["user_id"]), local(int(receipt["user_id"]), "✅ رسید پرداخت شما تأیید شد و Boost پروفایل فعال شد.", "✅ Your payment was approved and your profile Boost is active."))
                except Exception:
                    logger.exception("boost approval notification failed", extra={"user_id": int(receipt["user_id"]), "receipt_id": receipt_id})
            else:
                await query.message.reply_text(f"✅ رسید تأیید شد و پلن {plan['title']} برای کاربر فعال شد.\nپایان VIP: {result}")
                try:
                    await context.bot.send_message(int(receipt["user_id"]), local(int(receipt["user_id"]), f"✅ رسید پرداخت شما تأیید شد و پلن {plan['title']} فعال شد.", f"✅ Your payment was approved and plan {plan['title']} is now active."))
                except Exception:
                    logger.exception("vip approval notification failed", extra={"user_id": int(receipt["user_id"]), "receipt_id": receipt_id})
        else:
            await query.message.reply_text("✅ رسید تأیید شد؛ این رسید محصول خودکار نداشت.")
        return
    if data.startswith("payment_reject:"):
        receipt_id = int(data.split(":", 1)[1])
        receipt = db.get_payment_receipt(receipt_id)
        if not receipt:
            await query.message.reply_text("رسید پیدا نشد.")
            return
        db.review_payment_receipt(uid, receipt_id, "rejected", "rejected_by_admin")
        await query.message.reply_text("❌ رسید رد شد.")
        try:
            await context.bot.send_message(int(receipt["user_id"]), f"❌ رسید پرداخت شما رد شد. لطفاً از پشتیبانی پیگیری کنید. شماره رسید: #{receipt_id}")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return

    if data.startswith("admin_ticket_filter_priority:"):
        await show_admin_tickets(SimpleUpdate(query.message, query.from_user), context, priority=data.split(":",1)[1])
        return
    if data.startswith("admin_ticket_filter:"):
        f = data.split(":",1)[1]
        if f == "all":
            await show_admin_tickets(SimpleUpdate(query.message, query.from_user), context)
        elif f == "mine":
            await show_admin_tickets(SimpleUpdate(query.message, query.from_user), context, mine=True)
        elif f == "unassigned":
            await show_admin_tickets(SimpleUpdate(query.message, query.from_user), context, unassigned=True)
        else:
            await show_admin_tickets(SimpleUpdate(query.message, query.from_user), context, status=f)
        return
    if data == "admin_ticket_search":
        context.user_data["admin_state"] = "admin_ticket_search"
        await query.message.reply_text("🔎 شماره تیکت، آیدی کاربر، موضوع یا کلمه‌ای از متن تیکت را بفرست.")
        return

    if data.startswith("admin_ticket_assign_to:"):
        ticket_id = int(data.split(":",1)[1])
        context.user_data["admin_state"] = "admin_ticket_assign_to"
        context.user_data["admin_reply_ticket_id"] = ticket_id
        await query.message.reply_text("آیدی عددی ادمینی که باید مسئول این تیکت شود را بفرست.")
        return

    if data.startswith("admin_ticket_assign_me:"):
        ticket_id = int(data.split(":",1)[1])
        db.assign_ticket(uid, ticket_id, uid)
        await query.message.reply_text("✅ تیکت به شما ارجاع شد.")
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("admin_ticket_unassign:"):
        ticket_id = int(data.split(":",1)[1])
        db.assign_ticket(uid, ticket_id, None)
        await query.message.reply_text("✅ مسئول تیکت حذف شد.")
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data == "admin_ticket_categories":
        await query.message.reply_text("⚙️ دسته‌بندی‌های تیکت", reply_markup=admin_ticket_categories_keyboard(db.get_ticket_categories(active_only=False)))
        return
    if data == "admin_ticket_category_add":
        context.user_data["admin_state"] = "admin_ticket_category_add"
        await query.message.reply_text("نام دسته‌بندی جدید را بفرست. مثال: احراز پرداخت")
        return
    if data.startswith("admin_ticket_category_toggle:"):
        category_id = int(data.split(":", 1)[1])
        db.toggle_ticket_category(uid, category_id)
        await query.message.reply_text("✅ وضعیت دسته تغییر کرد.", reply_markup=admin_ticket_categories_keyboard(db.get_ticket_categories(active_only=False)))
        return
    if data.startswith("admin_ticket_view:"):
        ticket_id = int(data.split(":", 1)[1])
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("admin_ticket_reply:"):
        ticket_id = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "admin_ticket_reply_text"
        context.user_data["admin_reply_ticket_id"] = ticket_id
        await query.message.reply_text("متن پاسخ پشتیبانی را بفرست.")
        return
    if data.startswith("admin_ticket_photo:"):
        ticket_id = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "admin_ticket_reply_photo"
        context.user_data["admin_reply_ticket_id"] = ticket_id
        await query.message.reply_text("عکس پاسخ پشتیبانی را بفرست. می‌توانی کپشن هم بنویسی.")
        return
    if data.startswith("admin_ticket_close:"):
        ticket_id = int(data.split(":", 1)[1])
        db.close_ticket(uid, ticket_id)
        ticket = db.get_ticket(ticket_id)
        await query.message.reply_text("✅ تیکت بسته شد.")
        if ticket:
            try:
                await context.bot.send_message(int(ticket["user_id"]), f"✅ تیکت #{ticket_id} توسط پشتیبانی بسته شد.")
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)
        return
    if data.startswith("admin_ticket_reopen:"):
        ticket_id = int(data.split(":", 1)[1])
        db.reopen_ticket(uid, ticket_id)
        await query.message.reply_text("🔓 تیکت دوباره باز شد.")
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("admin_ticket_status:"):
        _, ticket_id_raw, status = data.split(":")
        ticket_id = int(ticket_id_raw)
        try:
            db.update_ticket_status(uid, ticket_id, status)
        except Exception as e:
            await query.message.reply_text(str(e))
            return
        await query.message.reply_text("✅ وضعیت تیکت تغییر کرد.")
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("admin_ticket_priority:"):
        _, ticket_id_raw, priority = data.split(":")
        ticket_id = int(ticket_id_raw)
        try:
            db.update_ticket_priority(uid, ticket_id, priority)
        except Exception as e:
            await query.message.reply_text(str(e))
            return
        await query.message.reply_text("✅ اولویت تیکت تغییر کرد.")
        await show_admin_ticket(SimpleUpdate(query.message, query.from_user), context, ticket_id)
        return
    if data.startswith("admin_ticket_note:"):
        ticket_id = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "admin_ticket_internal_note"
        context.user_data["admin_reply_ticket_id"] = ticket_id
        await query.message.reply_text("یادداشت داخلی این تیکت را بفرست. این متن برای کاربر نمایش داده نمی‌شود.")
        return

    if data.startswith("admin_user_view:"):
        target_id = int(data.split(":", 1)[1])
        await show_admin_user(SimpleUpdate(query.message, query.from_user), context, target_id)
        return

    # v1.3 required join / discounts / CRM callbacks.
    if data == "admin_join_add":
        context.user_data["admin_state"] = "join_add"
        await query.message.reply_text(
            "اطلاعات کانال را با این فرمت بفرست:\n"
            "@channel یا -100... | عنوان کانال | لینک عضویت\n\n"
            "مثال:\n@vordexfx | کانال اصلی | https://t.me/vordexfx\n\n"
            "برای کانال خصوصی، ربات باید ادمین کانال باشد و شناسه -100... لازم است."
        )
        return
    if data.startswith("admin_join_toggle:"):
        channel_id = int(data.split(":", 1)[1])
        try:
            db.toggle_required_channel(uid, channel_id)
        except Exception as e:
            await query.message.reply_text(str(e))
            return
        channels = db.get_required_channels(active_only=False)
        await query.message.reply_text("✅ وضعیت کانال تغییر کرد.\n\n" + format_channels(channels), reply_markup=admin_required_join_keyboard(channels))
        return
    if data.startswith("admin_join_delete:"):
        channel_id = int(data.split(":", 1)[1])
        db.delete_required_channel(uid, channel_id)
        channels = db.get_required_channels(active_only=False)
        await query.message.reply_text("🗑 کانال حذف شد.\n\n" + format_channels(channels), reply_markup=admin_required_join_keyboard(channels))
        return
    if data.startswith("admin_join_stats:"):
        channel_id = int(data.split(":", 1)[1])
        ch = db.get_required_channel(channel_id)
        if not ch:
            await query.message.reply_text("کانال پیدا نشد.")
            return
        await query.message.reply_text(
            f"🔗 آمار لینک #{ch['id']}\n\n"
            f"عنوان: {ch['title']}\n"
            f"شناسه بررسی عضویت: {ch['chat_ref']}\n"
            f"لینک: {ch['invite_link']}\n"
            f"وضعیت: {'فعال' if ch['is_active'] else 'غیرفعال'}\n"
            f"تعداد عضویت تأییدشده با این لینک: {ch['verified_count']}"
        )
        return

    if data == "discount_user_start":
        await query.message.reply_text("درصد کد برای کاربر مشخص را انتخاب کن:", reply_markup=discount_percent_keyboard("discount_user_percent"))
        return
    if data.startswith("discount_user_percent:"):
        context.user_data["discount_percent"] = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "discount_user_target"
        await query.message.reply_text("آیدی عددی کاربر مقصد را بفرست.")
        return
    if data == "discount_random_start":
        await query.message.reply_text("درصد کد رندوم را انتخاب کن:", reply_markup=discount_percent_keyboard("discount_random_percent"))
        return
    if data.startswith("discount_random_percent:"):
        context.user_data["discount_percent"] = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "discount_random_count"
        await query.message.reply_text("برای چند کاربر رندوم غیر VIP کد ساخته و ارسال شود؟")
        return
    if data == "discount_inactive_start":
        await query.message.reply_text("درصد کد برای کاربران غیرفعال را انتخاب کن:", reply_markup=discount_percent_keyboard("discount_inactive_percent"))
        return
    if data.startswith("discount_inactive_percent:"):
        context.user_data["discount_percent"] = int(data.split(":", 1)[1])
        context.user_data["admin_state"] = "discount_inactive_count"
        days = db.get_marketing_setting("inactive_days", "7")
        await query.message.reply_text(f"برای چند کاربر غیرفعال‌تر از {days} روز کد ارسال شود؟")
        return
    if data == "discount_list":
        await query.message.reply_text(format_discount_list(db.get_discount_codes(30)))
        return

    if data == "crm_dashboard":
        ms = db.marketing_settings()
        await query.message.reply_text(format_crm_dashboard(db.crm_dashboard(), ms), reply_markup=crm_keyboard())
        return
    if data == "crm_inactive":
        days = int(db.get_marketing_setting("inactive_days", "7"))
        users = db.inactive_users(days, 20)
        if not users:
            await query.message.reply_text("کاربر غیرفعال طبق تنظیم فعلی نداریم.", reply_markup=crm_keyboard())
            return
        lines = [f"😴 کاربران غیرفعال‌تر از {days} روز:", ""]
        for u in users:
            lines.append(f"{u['tg_id']} | {u['nickname'] or u['first_name'] or '-'} | آخرین فعالیت: {u['last_active'] or '-'}")
        await query.message.reply_text("\n".join(lines), reply_markup=crm_keyboard())
        return
    if data == "crm_top_liked":
        rows = db.top_liked_users(20)
        lines = ["🔥 کاربران با بیشترین لایک دریافتی:", ""]
        for r in rows:
            lines.append(f"{r['tg_id']} | {r['nickname'] or r['first_name'] or '-'} | لایک: {r['likes_received']}")
        await query.message.reply_text("\n".join(lines), reply_markup=crm_keyboard())
        return
    if data == "crm_recent_users":
        rows = db.recent_users(20)
        lines = ["🆕 آخرین کاربران:", ""]
        for r in rows:
            lines.append(f"{r['tg_id']} | {r['nickname'] or r['first_name'] or '-'} | وضعیت پروفایل: {r['status'] or '-'} | {r['created_at']}")
        await query.message.reply_text("\n".join(lines), reply_markup=crm_keyboard())
        return
    if data == "crm_incomplete":
        rows = db.users_incomplete_profiles(30)
        lines = ["🧩 کاربران با ثبت‌نام/پروفایل ناقص:", ""]
        for r in rows:
            lines.append(f"{r['tg_id']} | {r['nickname'] or r['first_name'] or '-'} | وضعیت: {r['status'] or 'بدون پروفایل'} | {r['created_at']}")
        await query.message.reply_text("\n".join(lines) if len(lines) > 2 else "کاربر ناقص نداریم.", reply_markup=crm_keyboard())
        return
    if data == "crm_vip_expiring":
        days = int(db.get_marketing_setting("vip_expiry_days", "3"))
        rows = db.vip_expiring_users(days, 30)
        lines = [f"⏳ VIPهای نزدیک پایان تا {days} روز آینده:", ""]
        for r in rows:
            lines.append(f"{r['tg_id']} | {r['nickname'] or r['first_name'] or '-'} | پایان: {r['vip_until']}")
        await query.message.reply_text("\n".join(lines) if len(lines) > 2 else "کاربر VIP نزدیک پایان نداریم.", reply_markup=crm_keyboard())
        return
    if data == "crm_vip_expired":
        rows = db.vip_expired_users(30)
        lines = ["⌛ کاربران VIP تمام‌شده:", ""]
        for r in rows:
            lines.append(f"{r['tg_id']} | {r['nickname'] or r['first_name'] or '-'} | پایان: {r['vip_until']}")
        await query.message.reply_text("\n".join(lines) if len(lines) > 2 else "VIP تمام‌شده‌ای ثبت نشده.", reply_markup=crm_keyboard())
        return
    if data == "crm_cleanup_chats":
        await query.message.reply_text(
            "🔒 حذف خودکار پیام‌ها غیرفعال است؛ تاریخچه کامل گفتگوها برای امنیت و مانیتورینگ نگه‌داری می‌شود.",
            reply_markup=crm_keyboard(),
        )
        return

    if data == "crm_settings":
        ms = db.marketing_settings()
        text_settings = (
            "⚙️ تنظیمات اتوماسیون\n\n"
            f"روز غیرفعالی: {ms.get('inactive_days','7')}\n"
            f"درصد تخفیف غیرفعال‌ها: {ms.get('inactive_discount_percent','10')}٪\n"
            f"حد لایک برای جایزه: {ms.get('like_reward_threshold','20')}\n"
            f"درصد جایزه لایک: {ms.get('like_reward_percent','10')}٪\n"
            f"اتوماسیون جایزه لایک: {'روشن' if ms.get('auto_like_reward_enabled','1') == '1' else 'خاموش'}"
        )
        await query.message.reply_text(text_settings, reply_markup=automation_settings_keyboard(ms))
        return
    if data == "crm_run_inactive_discount":
        percent = int(db.get_marketing_setting("inactive_discount_percent", "10"))
        context.user_data["discount_percent"] = percent
        context.user_data["admin_state"] = "discount_inactive_count"
        days = db.get_marketing_setting("inactive_days", "7")
        await query.message.reply_text(f"کمپین آماده است. برای چند کاربر غیرفعال‌تر از {days} روز کد {percent}٪ ارسال شود؟")
        return
    if data in {"crm_set_inactive_days", "crm_set_inactive_percent", "crm_set_like_threshold", "crm_set_like_percent", "crm_set_vip_expiry_days"}:
        mapping = {
            "crm_set_inactive_days": ("inactive_days", "تعداد روز غیرفعالی را عددی بفرست. مثال: 7"),
            "crm_set_inactive_percent": ("inactive_discount_percent", "درصد تخفیف غیرفعال‌ها را بفرست: 5 یا 10 یا 20"),
            "crm_set_like_threshold": ("like_reward_threshold", "بعد از چند لایک دریافتی کد تخفیف ارسال شود؟ مثال: 20"),
            "crm_set_like_percent": ("like_reward_percent", "درصد کد تخفیف جایزه لایک را بفرست: 5 یا 10 یا 20"),
            "crm_set_vip_expiry_days": ("vip_expiry_days", "چند روز مانده به پایان VIP در CRM نمایش داده شود؟ مثال: 3"),
        }
        key, prompt = mapping[data]
        context.user_data["admin_state"] = f"crm_setting:{key}"
        await query.message.reply_text(prompt)
        return
    if data == "crm_toggle_inactive_auto":
        ms = db.marketing_settings()
        new_value = "0" if ms.get("auto_inactive_enabled", "0") == "1" else "1"
        db.set_marketing_setting(uid, "auto_inactive_enabled", new_value)
        await query.message.reply_text("✅ وضعیت اتوماسیون غیرفعال‌ها تغییر کرد.", reply_markup=automation_settings_keyboard(db.marketing_settings()))
        return

    if data == "crm_toggle_like_auto":
        ms = db.marketing_settings()
        new_value = "0" if ms.get("auto_like_reward_enabled", "1") == "1" else "1"
        db.set_marketing_setting(uid, "auto_like_reward_enabled", new_value)
        await query.message.reply_text("✅ وضعیت اتوماسیون جایزه لایک تغییر کرد.", reply_markup=automation_settings_keyboard(db.marketing_settings()))
        return

    if data == "admin_vip_add":
        context.user_data["admin_state"] = "vip_add_user"
        await query.message.reply_text("آیدی عددی کاربر را بفرست.")
        return
    if data == "admin_vip_remove":
        context.user_data["admin_state"] = "vip_remove_user"
        await query.message.reply_text("آیدی عددی کاربر را بفرست تا VIP حذف شود.")
        return
    if data == "admin_vip_back":
        context.user_data.pop("admin_state", None)
        await query.message.reply_text("مدیریت VIP:", reply_markup=admin_vip_keyboard())
        return
    if data == "admin_plan_list":
        await show_admin_vip_plans(SimpleUpdate(query.message, query.from_user), context)
        return
    if data == "admin_plan_add":
        context.user_data["admin_state"] = "plan_add_title"
        await query.message.reply_text("اسم پلن جدید را بفرست. مثال: VIP سه‌روزه")
        return
    if data.startswith("admin_plan_manage:"):
        plan_id = int(data.split(":", 1)[1])
        await show_admin_plan_detail(SimpleUpdate(query.message, query.from_user), context, plan_id)
        return
    if data.startswith("admin_plan_edit_price:"):
        plan_id = int(data.split(":", 1)[1])
        context.user_data["editing_plan_id"] = plan_id
        context.user_data["admin_state"] = "plan_edit_price"
        await query.message.reply_text("قیمت جدید را به تومان و فقط عددی بفرست. مثال: 199000")
        return
    if data.startswith("admin_plan_edit_usdt:"):
        plan_id = int(data.split(":", 1)[1])
        context.user_data["editing_plan_id"] = plan_id
        context.user_data["admin_state"] = "plan_edit_usdt"
        await query.message.reply_text("قیمت جدید USDT/TRC20 را بفرست. مثال: 8.5")
        return
    if data.startswith("admin_plan_edit_trx:"):
        plan_id = int(data.split(":", 1)[1])
        context.user_data["editing_plan_id"] = plan_id
        context.user_data["admin_state"] = "plan_edit_trx"
        await query.message.reply_text("قیمت جدید TRX را بفرست. مثال: 80")
        return
    if data.startswith("admin_plan_edit_days:"):
        plan_id = int(data.split(":", 1)[1])
        context.user_data["editing_plan_id"] = plan_id
        context.user_data["admin_state"] = "plan_edit_days"
        await query.message.reply_text("مدت جدید را به روز و فقط عددی بفرست. مثال: 30")
        return
    if data.startswith("admin_plan_edit_title:"):
        plan_id = int(data.split(":", 1)[1])
        context.user_data["editing_plan_id"] = plan_id
        context.user_data["admin_state"] = "plan_edit_title"
        await query.message.reply_text("اسم جدید پلن را بفرست.")
        return
    if data.startswith("admin_plan_toggle:"):
        plan_id = int(data.split(":", 1)[1])
        plan = db.get_vip_plan(plan_id)
        if not plan:
            await query.message.reply_text("پلن پیدا نشد.")
            return
        db.update_vip_plan(uid, plan_id, "is_active", 0 if plan["is_active"] else 1)
        await query.message.reply_text("✅ وضعیت پلن تغییر کرد.")
        await show_admin_plan_detail(SimpleUpdate(query.message, query.from_user), context, plan_id)
        return
    if data.startswith("admin_plan_delete:"):
        plan_id = int(data.split(":", 1)[1])
        try:
            db.delete_vip_plan(uid, plan_id)
        except ValueError as e:
            await query.message.reply_text(str(e))
            return
        await query.message.reply_text("🗑 پلن حذف شد.")
        await show_admin_vip_plans(SimpleUpdate(query.message, query.from_user), context)
        return
    if data.startswith("admin_vip_apply_plan:"):
        _, target_id_raw, plan_id_raw = data.split(":")
        target_id = int(target_id_raw)
        plan_id = int(plan_id_raw)
        try:
            until, plan = db.set_vip_by_plan(uid, target_id, plan_id)
        except ValueError as e:
            await query.message.reply_text(str(e))
            return
        context.user_data.pop("vip_target", None)
        await query.message.reply_text(f"✅ پلن {plan['title']} برای کاربر {target_id} فعال شد.\nپایان VIP:\n{until}", reply_markup=admin_keyboard_for(user_id(update)))
        try:
            await context.bot.send_message(target_id, f"⭐ پلن {plan['title']} برای حساب شما فعال شد.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return
    if data.startswith("admin_vip_apply_custom:"):
        target_id = int(data.split(":", 1)[1])
        context.user_data["vip_target"] = target_id
        context.user_data["admin_state"] = "vip_add_custom_days"
        await query.message.reply_text("چند روز VIP شود؟ مثال: 30")
        return
    if data.startswith("admin_photo_reject_menu:"):
        request_id = int(data.split(":", 1)[1])
        await query.message.reply_text("دلیل رد عکس را انتخاب کن:", reply_markup=admin_photo_reject_reasons_keyboard(request_id))
        return
    if data.startswith("admin_photo_approve:") or data.startswith("admin_photo_reject_reason:"):
        approved = data.startswith("admin_photo_approve:")
        if approved:
            request_id = int(data.split(":", 1)[1])
            note = None
        else:
            _, request_raw, reason_key = data.split(":", 2)
            request_id = int(request_raw)
            note = PHOTO_REJECT_LABELS.get(reason_key, reason_key)
        try:
            req = db.review_profile_photo_request(uid, request_id, approved, note)
        except Exception as e:
            await query.message.reply_text(f"خطا: {e}")
            return
        if approved:
            auto_profile_approved = db.approve_profile_if_ready_after_photo(uid, int(req["user_id"]))
            approved_extra = "\n✅ پروفایل هم به‌صورت خودکار فعال شد." if auto_profile_approved else ""
            await query.message.reply_text("✅ عکس پروفایل تأیید شد و روی پروفایل کاربر قرار گرفت." + approved_extra)
            target_uid = int(req["user_id"])
            user_msg = local(
                target_uid,
                "✅ عکس پروفایل شما تأیید شد و روی پروفایلتان قرار گرفت." + ("\n✅ پروفایل شما هم فعال شد و جستجو برایتان در دسترس است." if auto_profile_approved else ""),
                "✅ Your profile photo was approved and added to your profile." + ("\n✅ Your profile is now active and Discovery is available." if auto_profile_approved else ""),
            )
        else:
            await query.message.reply_text(f"❌ عکس پروفایل رد شد. دلیل: {note}")
            target_uid = int(req["user_id"])
            user_msg = local(
                target_uid,
                f"❌ عکس پروفایل شما تأیید نشد.\nدلیل: {note}\n\nلطفاً یک عکس واضح، محترمانه و مطابق قوانین ارسال کنید. عکس نباید شامل محتوای +18، شماره/آیدی/لینک، تبلیغ یا تصویر نامعتبر باشد.",
                f"❌ Your profile photo was not approved.\nReason: {note or 'Policy violation'}\n\nPlease upload a clear, respectful image. It must not contain adult content, QR codes, phone numbers, handles, links, advertising, or invalid imagery.",
            )
        try:
            await context.bot.send_message(int(req["user_id"]), user_msg)
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return

    if data.startswith("admin_profile_approve:") or data.startswith("admin_profile_reject:"):
        action, target = data.split(":", 1)
        target_id = int(target)
        approved = action.endswith("approve")
        db.approve_profile(uid, target_id, approved)
        await query.message.reply_text("✅ پروفایل تأیید شد." if approved else "❌ پروفایل رد شد.")
        try:
            await context.bot.send_message(target_id, local(target_id, "✅ پروفایل شما تأیید شد و می‌توانید جستجو کنید." if approved else "❌ پروفایل شما رد شد. لطفاً اطلاعات مناسب‌تری ثبت کنید.", "✅ Your profile was approved and you can now use Discovery." if approved else "❌ Your profile was rejected. Please update it with appropriate information."))
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        return
    if data.startswith("admin_chat_view:"):
        chat_id = int(data.split(":", 1)[1])
        await send_admin_chat_view(SimpleUpdate(query.message, query.from_user), context, chat_id)
        return
    if data.startswith("admin_chat_export:"):
        chat_id = int(data.split(":", 1)[1])
        await export_admin_chat(update, context, chat_id)
        return
    if data.startswith("admin_user_toggle_ban:"):
        target_id = int(data.split(":", 1)[1])
        overview = db.get_user_overview(target_id)
        if not overview:
            await query.message.reply_text("کاربر پیدا نشد.")
            return
        banned = not bool(overview["user"]["is_banned"])
        db.ban_user(uid, target_id, banned)
        await query.message.reply_text("✅ وضعیت بن تغییر کرد.")
        await show_admin_user(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_user_add_vip:"):
        target_id = int(data.split(":", 1)[1])
        plans = db.get_vip_plans(active_only=True)
        await query.message.reply_text(f"برای کاربر {target_id} کدام پلن VIP فعال شود؟", reply_markup=admin_select_vip_plan_keyboard(plans, target_id))
        return
    if data.startswith("admin_user_remove_vip:"):
        target_id = int(data.split(":", 1)[1])
        db.remove_vip(uid, target_id)
        await query.message.reply_text("✅ VIP حذف شد.")
        await show_admin_user(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_user_delete_profile:"):
        target_id = int(data.split(":", 1)[1])
        db.delete_profile(uid, target_id)
        await query.message.reply_text("🖼 پروفایل کاربر حذف شد.")
        return
    if data.startswith("admin_user_delete_account:"):
        target_id = int(data.split(":", 1)[1])
        db.delete_user_account(uid, target_id, by_admin=True)
        await query.message.reply_text("🗑 حساب کاربر کامل حذف شد.")
        return
    if data.startswith("admin_user_trust_plus:"):
        target_id = int(data.split(":", 1)[1])
        score = db.adjust_trust(uid, target_id, 10)
        await query.message.reply_text(f"✅ امتیاز اعتماد جدید: {score}")
        return
    if data.startswith("admin_user_trust_minus:"):
        target_id = int(data.split(":", 1)[1])
        score = db.adjust_trust(uid, target_id, -10)
        await query.message.reply_text(f"✅ امتیاز اعتماد جدید: {score}")
        return
    if data.startswith("admin_user_chats:"):
        target_id = int(data.split(":", 1)[1])
        await show_admin_user_chats(SimpleUpdate(query.message, query.from_user), context, target_id)
        return
    if data.startswith("admin_report_view:"):
        report_id = int(data.split(":", 1)[1])
        await show_report_detail(SimpleUpdate(query.message, query.from_user), context, report_id)
        return
    if data.startswith("admin_report_warn:"):
        _, report_id_raw, reported_id_raw = data.split(":")
        report_id = int(report_id_raw); reported_id = int(reported_id_raw)
        db.adjust_trust(uid, reported_id, -5)
        db.resolve_report(uid, report_id, "resolved", "warning_sent")
        try:
            await context.bot.send_message(reported_id, "⚠️ هشدار رسمی پشتیبانی: یک گزارش تخلف درباره رفتار شما تأیید شد. لطفاً قوانین و حریم خصوصی ربات را رعایت کنید. تکرار تخلف می‌تواند باعث محدودیت یا بن شود.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        await query.message.reply_text("✅ هشدار ارسال شد، اعتماد کاربر کاهش یافت و گزارش بسته شد.")
        return

    if data.startswith("admin_report_trust_minus:"):
        _, report_id_raw, reported_id_raw = data.split(":")
        report_id = int(report_id_raw); reported_id = int(reported_id_raw)
        score = db.adjust_trust(uid, reported_id, -20)
        db.resolve_report(uid, report_id, "resolved", f"trust_minus_20;score={score}")
        await query.message.reply_text(f"✅ امتیاز اعتماد کاربر کم شد. امتیاز جدید: {score}. گزارش بسته شد.")
        return

    if data.startswith("admin_report_tempban:"):
        _, report_id_raw, reported_id_raw = data.split(":")
        report_id = int(report_id_raw); reported_id = int(reported_id_raw)
        db.temp_ban_user(uid, reported_id, hours=24)
        db.resolve_report(uid, report_id, "resolved", "temp_ban_24h")
        try:
            await context.bot.send_message(reported_id, "⏳ حساب شما به‌دلیل گزارش تخلف معتبر، به مدت ۲۴ ساعت محدود شد.")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)
        await query.message.reply_text("✅ کاربر به مدت ۲۴ ساعت بن موقت شد و گزارش بسته شد.")
        return

    if data.startswith("admin_report_ban:"):
        _, report_id_raw, reported_id_raw = data.split(":")
        report_id = int(report_id_raw)
        reported_id = int(reported_id_raw)
        db.ban_user(uid, reported_id, True)
        db.resolve_report(uid, report_id, "resolved", "banned_by_admin")
        await query.message.reply_text("🚫 کاربر بن شد و گزارش بسته شد.")
        return
    if data.startswith("admin_report_resolve:"):
        report_id = int(data.split(":", 1)[1])
        db.resolve_report(uid, report_id, "resolved", "closed_by_admin")
        await query.message.reply_text("✅ گزارش بسته شد.")
        return
    if data.startswith("admin_report_ignore:"):
        report_id = int(data.split(":", 1)[1])
        db.resolve_report(uid, report_id, "ignored", "ignored_by_admin")
        await query.message.reply_text("❌ گزارش نادیده گرفته شد.")
        return



async def show_admin_chat_limits(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings_map = db.get_chat_limit_settings()
    await update.effective_message.reply_text(format_chat_limits_text(settings_map), reply_markup=admin_chat_limits_keyboard(settings_map))


async def show_admin_panel_management(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings_map = db.admin_panel_settings()
    enabled_count = sum(1 for k, enabled in settings_map.items() if enabled and k != "panels")
    total_count = len([k for k in ADMIN_PERMISSION_LABELS.keys() if k != "panels"])
    await update.effective_message.reply_text(
        "🧱 مدیریت پنل‌ها\n\n"
        "از این بخش می‌توانی پنل‌های ادمین را به‌صورت کلی فعال یا غیرفعال کنی. "
        "وقتی یک پنل غیرفعال شود، از منوی ادمین حذف می‌شود و حتی با دکمه‌های قدیمی هم باز نمی‌شود.\n\n"
        f"پنل‌های فعال: {enabled_count} از {total_count}\n"
        "نکته امنیتی: پنل مدیریت پنل‌ها خودش قابل غیرفعال‌سازی نیست تا ربات قفل نشود.",
        reply_markup=admin_panel_settings_keyboard(settings_map),
    )


async def show_admin_access_home(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = (
        "🧑‍💼 مدیریت ادمین‌ها و سطح دسترسی\n\n"
        "از این بخش می‌توانی ادمین جدید اضافه کنی، دسترسی هر ادمین را جداگانه فعال/غیرفعال کنی و تاریخچه تغییرات را ببینی.\n\n"
        "👑 ادمین‌های اصلی داخل فایل .env همیشه دسترسی کامل دارند و از داخل ربات قابل حذف یا محدودسازی نیستند."
    )
    await update.effective_message.reply_text(text, reply_markup=admin_access_home_keyboard())


async def show_admin_access_list(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    admins = db.list_admins(settings.admin_ids)
    if not admins:
        await update.effective_message.reply_text("ادمینی ثبت نشده.", reply_markup=admin_access_home_keyboard())
        return
    lines = ["📋 لیست ادمین‌ها:", ""]
    for a in admins:
        perms = "کامل" if a["is_owner"] else f"{len(a['permissions'])} دسترسی"
        name = a["first_name"] or ("@" + a["username"] if a["username"] else "-")
        role = "👑 مالک" if a["is_owner"] else "🛡 ادمین"
        lines.append(f"{role} | {a['tg_id']} | {name} | {perms}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=admin_access_list_keyboard(admins))


async def show_admin_access_detail(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, target_id: int) -> None:
    detail = db.get_admin_detail(target_id, settings.admin_ids)
    if not detail or not detail["is_admin"]:
        await update.effective_message.reply_text("این کاربر ادمین نیست یا در دیتابیس پیدا نشد.", reply_markup=admin_access_home_keyboard())
        return
    perms = set(ALL_ADMIN_PERMISSIONS) if detail["is_owner"] else set(detail["permissions"])
    name = detail["first_name"] or ("@" + detail["username"] if detail["username"] else "-")
    active_labels = [ADMIN_PERMISSION_LABELS[p] for p in ALL_ADMIN_PERMISSIONS if p in perms]
    text = (
        f"🛡 مدیریت دسترسی ادمین\n\n"
        f"آیدی: <code>{target_id}</code>\n"
        f"نام: {esc(name)}\n"
        f"نوع: {'👑 مالک اصلی' if detail['is_owner'] else 'ادمین قابل مدیریت'}\n"
        f"آخرین فعالیت: {esc(detail['last_active'])}\n\n"
        f"دسترسی‌های فعال:\n" + ("\n".join([f"• {x}" for x in active_labels]) if active_labels else "هیچ دسترسی فعالی ندارد.")
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=admin_access_detail_keyboard(target_id, perms, detail["is_owner"]))


async def show_admin_chats(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    chats = db.get_recent_chats(20)
    if not chats:
        await update.effective_message.reply_text("هنوز چتی ثبت نشده.")
        return
    rows = []
    lines = ["💬 آخرین چت‌ها:"]
    for c in chats:
        lines.append(f"#{c['id']} | {c['user1_name'] or c['user1_id']} ↔ {c['user2_name'] or c['user2_id']} | پیام‌ها: {c['message_count']} | وضعیت: {c['status']}")
        rows.append([InlineKeyboardButton(f"چت #{c['id']}", callback_data=f"admin_chat_view:{c['id']}"), InlineKeyboardButton("TXT", callback_data=f"admin_chat_export:{c['id']}")])
    await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))


async def send_admin_chat_view(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    uid = user_id(update)
    chat = db.get_chat(chat_id)
    if not chat:
        await update.effective_message.reply_text("چت پیدا نشد.")
        return
    db.log_admin_chat_view(uid, chat_id)
    messages = db.get_chat_messages(chat_id, 40)
    views = db.get_admin_chat_views(chat_id, 5)
    lines = [f"🕵️ چت #{chat_id} | {chat['user1_id']} ↔ {chat['user2_id']} | وضعیت: {chat['status']}", ""]
    if views:
        lines.append("بازدید ادمین‌ها: " + "، ".join([f"{v['admin_id']} در {v['created_at']}" for v in views]))
        lines.append("")
    if not messages:
        lines.append("پیامی ثبت نشده.")
    for m in messages:
        flag = ""
        if m["blocked_contact"]:
            flag += " ⛔CONTACT_BLOCKED"
        if "blocked" in (m["message_type"] or ""):
            flag += f" ⛔{m['message_type'].upper()}"
        lines.append(f"[{m['created_at']}] {m['sender_name'] or m['sender_id']}{flag}: {m['text'] or '[non-text]'}")
    text = "\n".join(lines)
    if len(text) > 3900:
        text = text[-3900:]
    await update.effective_message.reply_text(text, reply_markup=admin_chat_keyboard(chat_id))


async def export_admin_chat(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    query = update.callback_query
    target_message = query.message if query else update.effective_message
    chat = db.get_chat(chat_id)
    if not chat:
        await target_message.reply_text("چت پیدا نشد.")
        return
    if query:
        db.log_admin_chat_view(query.from_user.id, chat_id)
    messages = db.get_chat_messages(chat_id, 10000)
    content = [f"Chat #{chat_id} | {chat['user1_id']} <-> {chat['user2_id']} | status={chat['status']}", ""]
    for m in messages:
        flag = " CONTACT_BLOCKED" if m["blocked_contact"] else ""
        if "blocked" in (m["message_type"] or ""):
            flag += f" {m['message_type'].upper()}"
        content.append(f"[{m['created_at']}] sender={m['sender_id']} name={m['sender_name']}{flag}: {m['text'] or '[non-text]'}")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=f"_chat_{chat_id}.txt", delete=False) as f:
        f.write("\n".join(content))
        path = Path(f.name)
    try:
        await target_message.reply_document(InputFile(path.open("rb"), filename=f"chat_{chat_id}.txt"))
    finally:
        path.unlink(missing_ok=True)


async def show_pending_profiles(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    profiles = db.get_pending_profiles(10)
    photo_requests = db.get_pending_profile_photo_requests(10)
    if not profiles and not photo_requests:
        await update.effective_message.reply_text("پروفایل یا عکس پروفایل در انتظار بررسی وجود ندارد.")
        return
    for p in profiles:
        text = "🖼 پروفایل در انتظار بررسی:\n\n" + format_profile(p)
        if p["photo_file_id"]:
            await update.effective_message.reply_photo(p["photo_file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=admin_profile_review(p["user_id"]))
        else:
            await update.effective_message.reply_text(text, parse_mode=ParseMode.HTML, reply_markup=admin_profile_review(p["user_id"]))
    for r in photo_requests:
        text = (
            "📸 عکس پروفایل در انتظار بررسی:\n\n"
            f"درخواست: #{r['id']}\n"
            f"کاربر: <code>{r['user_id']}</code>\n"
            f"نام: {esc(r['nickname'])}\n"
            f"شهر: {esc(r['city'])}\n"
            f"وضعیت پروفایل: {status_label(r['profile_status'])}"
        )
        await update.effective_message.reply_photo(r["file_id"], caption=text, parse_mode=ParseMode.HTML, reply_markup=admin_photo_review(r["id"]))


async def show_reports(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    reports = db.get_open_reports(20)
    if not reports:
        await update.effective_message.reply_text("گزارش باز نداریم.")
        return
    lines = ["⚠️ گزارش‌های باز:"]
    for r in reports:
        lines.append(f"#{r['id']} | گزارش‌دهنده: {r['reporter_name'] or r['reporter_id']} | متخلف: {r['reported_name'] or r['reported_id']} | چت: {r['chat_id'] or '-'} | دلیل: {r['reason']}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=admin_reports_keyboard(reports))


async def show_report_detail(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, report_id: int) -> None:
    r = db.get_report(report_id)
    if not r:
        await update.effective_message.reply_text("گزارش پیدا نشد.")
        return
    text = (
        f"⚠️ گزارش #{r['id']}\n\n"
        f"وضعیت: {r['status']}\n"
        f"گزارش‌دهنده: {r['reporter_name'] or r['reporter_id']} ({r['reporter_id']})\n"
        f"متخلف: {r['reported_name'] or r['reported_id']} ({r['reported_id']})\n"
        f"چت: {r['chat_id'] or '-'}\n"
        f"دلیل: {r['reason']}\n"
        f"توضیح کاربر: {(r['details'] if 'details' in r.keys() and r['details'] else '-')}\n"
        f"زمان: {r['created_at']}"
    )
    if r["chat_id"]:
        recent = db.report_context_messages(report_id, 8)
        if recent:
            lines = ["", "آخرین پیام‌های مرتبط با گزارش:"]
            for m in recent[-8:]:
                sender = "متخلف" if int(m["sender_id"]) == int(r["reported_id"]) else "گزارش‌دهنده/طرف مقابل"
                body = m["text"] if m["message_type"] == "text" else f"[{m['message_type']}]"
                lines.append(f"{sender}: {body or '-'}")
            text += "\n" + "\n".join(lines)
    await update.effective_message.reply_text(text, reply_markup=admin_report_actions(r["id"], r["reported_id"], r["chat_id"]))


async def show_admin_user(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, target_id: int) -> None:
    overview = db.get_user_overview(target_id)
    if not overview:
        await update.effective_message.reply_text("کاربر پیدا نشد. باید حداقل یک‌بار /start زده باشد.")
        return
    user = overview["user"]
    profile = overview["profile"]
    stats = overview["stats"]
    text = (
        f"👤 مدیریت کاربر {target_id}\n\n"
        f"یوزرنیم: @{user['username'] or '-'}\n"
        f"نام: {user['first_name'] or '-'}\n"
        f"ادمین: {'بله' if user['is_admin'] else 'نه'}\n"
        f"بن: {'بله' if user['is_banned'] else 'نه'}\n"
        f"VIP تا: {user['vip_until'] or '-'}\n"
        f"اعتماد: {user['trust_score']}/100\n"
        f"آخرین فعالیت: {user['last_active'] or '-'}\n\n"
        f"پروفایل: {status_label(profile['status']) if profile else 'ندارد'}\n"
        f"نام پروفایل: {(profile['nickname'] if profile else '-') or '-'}\n"
        f"شهر: {(profile['city'] if profile else '-') or '-'}\n\n"
        f"لایک ارسالی: {stats['likes_sent']} | لایک دریافتی: {stats['likes_received']}\n"
        f"چت‌ها: {stats['chats']} | پیام‌ها: {stats['messages']}\n"
        f"گزارش دریافتی: {stats['reports_received']} | بلاک دریافتی: {stats['blocks_received']}"
    )
    await update.effective_message.reply_text(text, reply_markup=admin_user_keyboard(target_id, bool(user["is_banned"]), db.is_vip(target_id)))


async def show_admin_user_chats(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, target_id: int) -> None:
    chats = db.get_user_chats(target_id, active_only=False)
    if not chats:
        await update.effective_message.reply_text("این کاربر چتی ندارد.")
        return
    rows = []
    lines = [f"💬 چت‌های کاربر {target_id}:"]
    for c in chats[:20]:
        lines.append(f"#{c['id']} | طرف مقابل: {c['peer_nickname'] or c['peer_id']} | وضعیت: {c['status']}")
        rows.append([InlineKeyboardButton(f"مشاهده چت #{c['id']}", callback_data=f"admin_chat_view:{c['id']}")])
    await update.effective_message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))


async def show_support_ticket(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, ticket_id: int) -> None:
    uid = user_id(update)
    ticket = db.get_ticket(ticket_id)
    if not ticket or int(ticket["user_id"]) != uid:
        await update.effective_message.reply_text("تیکت پیدا نشد یا به شما تعلق ندارد.")
        return
    messages = db.get_ticket_messages(ticket_id, 20)
    await update.effective_message.reply_text(ticket_summary(ticket, messages, lang_of(uid)), reply_markup=ticket_user_actions(ticket_id, ticket["status"], lang_of(uid)))
    # Send recent photos too, so the user/admin can see the image history.
    for m in messages[-5:]:
        if m["message_type"] == "photo" and m["file_id"]:
            try:
                sender = "پشتیبانی" if m["sender_role"] == "admin" else "شما"
                await update.effective_message.reply_photo(m["file_id"], caption=f"عکس تیکت #{ticket_id} | {sender}\n{m['text'] or ''}")
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)


async def show_admin_tickets(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, status: str | None = None, priority: str | None = None, mine: bool = False, unassigned: bool = False) -> None:
    uid = user_id(update)
    tickets = db.list_tickets(status=status, priority=priority, assigned_admin_id=uid if mine else None, unassigned=unassigned, limit=30)
    dash = db.ticket_dashboard(uid)
    header = (
        "🎫 داشبورد تیکتینگ حرفه‌ای\n\n"
        f"باز: {dash['open']} | بررسی: {dash['reviewing']} | منتظر کاربر: {dash['waiting_user']}\n"
        f"فوری: {dash['urgent']} | بدون مسئول: {dash['unassigned']} | تیکت‌های من: {dash['mine']}\n"
    )
    if not tickets:
        await update.effective_message.reply_text(header + "\nتیکتی با این فیلتر پیدا نشد.", reply_markup=admin_ticket_filters_keyboard())
        return
    lines = [header, "آخرین تیکت‌ها:", ""]
    for t in tickets[:20]:
        assigned = t['assigned_admin_id'] if 'assigned_admin_id' in t.keys() and t['assigned_admin_id'] else '-'
        lines.append(f"#{t['id']} | کاربر: {t['user_id']} | {t['status']} | {t['priority']} | مسئول: {assigned} | دسته: {t['category_title'] or '-'} | پیام‌ها: {t['message_count']}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=admin_tickets_keyboard(tickets))
    await update.effective_message.reply_text("فیلترهای سریع:", reply_markup=admin_ticket_filters_keyboard())


async def show_admin_ticket(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, ticket_id: int) -> None:
    ticket = db.get_ticket(ticket_id)
    if not ticket:
        await update.effective_message.reply_text("تیکت پیدا نشد.")
        return
    messages = db.get_ticket_messages(ticket_id, 30)
    await update.effective_message.reply_text(ticket_summary(ticket, messages), reply_markup=admin_ticket_actions(ticket_id, ticket["status"], ticket["user_id"]))
    for m in messages[-8:]:
        if m["message_type"] == "photo" and m["file_id"]:
            try:
                sender = "ادمین" if m["sender_role"] == "admin" else "کاربر"
                await update.effective_message.reply_photo(m["file_id"], caption=f"عکس تیکت #{ticket_id} | {sender}\n{m['text'] or ''}")
            except Exception as exc:
                logger.warning("Non-critical Telegram operation failed: %s", exc)


async def show_payment_receipts(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    rows = db.get_pending_payment_receipts(30)
    if not rows:
        await update.effective_message.reply_text("🧾 رسید پرداخت در انتظار بررسی نداریم.")
        return
    lines = ["🧾 رسیدهای پرداخت در انتظار:", ""]
    for r in rows[:20]:
        lines.append(f"#{r['id']} | کاربر: {r['user_id']} | پلن: {r['plan_title'] or '-'} | روش: {payment_method_label(r['payment_method'])} | زمان: {r['created_at']}")
    await update.effective_message.reply_text("\n".join(lines), reply_markup=payment_receipts_keyboard(rows))


async def show_payment_receipt(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE, receipt_id: int) -> None:
    r = db.get_payment_receipt(receipt_id)
    if not r:
        await update.effective_message.reply_text("رسید پیدا نشد.")
        return
    text = (
        f"🧾 رسید پرداخت #{r['id']}\n\n"
        f"کاربر: {r['nickname'] or r['user_id']} ({r['user_id']})\n"
        f"پلن: {r['plan_title'] or '-'}\n"
        f"قیمت پلن: {price_line(r) if r['plan_id'] else '-'}\n"
        f"روش پرداخت: {payment_method_label(r['payment_method'])}\n"
        f"کد تخفیف: {r['discount_code'] or '-'}\n"
        f"وضعیت: {r['status']}\n"
        f"توضیح/هش: {r['note'] or '-'}\n"
        f"زمان: {r['created_at']}"
    )
    await update.effective_message.reply_text(text, reply_markup=payment_receipt_actions(r["id"], r["user_id"], r["plan_id"]))
    if r["receipt_file_id"]:
        try:
            await update.effective_message.reply_photo(r["receipt_file_id"], caption=f"عکس رسید #{receipt_id}")
        except Exception as exc:
            logger.warning("Non-critical Telegram operation failed: %s", exc)


async def export_database(update: Update | SimpleUpdate, context: ContextTypes.DEFAULT_TYPE) -> None:
    path = db.backup_database(tempfile.gettempdir())
    try:
        await update.effective_message.reply_document(InputFile(path.open("rb"), filename=path.name), caption="📦 خروجی دیتابیس SQLite")
    finally:
        path.unlink(missing_ok=True)



async def send_auto_discount(context: ContextTypes.DEFAULT_TYPE, admin_id: int, target_id: int, percent: int, reason: str) -> bool:
    if db.acquire_automation_lock(target_id, reason):
        return await send_discount_to_user(context, admin_id, target_id, percent, reason)
    return False


async def run_daily_automations(app: Application) -> None:
    """Lightweight daily CRM loop without requiring PTB job-queue extras."""
    await asyncio.sleep(10)
    while True:
        try:
            ms = db.marketing_settings()
            owner_id = next(iter(settings.admin_ids), None)
            today_key = __import__('datetime').datetime.utcnow().strftime('%Y%m%d')
            sent_inactive = sent_vip = 0
            if owner_id and ms.get("auto_inactive_enabled", "0") == "1":
                days = int(ms.get("inactive_days", "7"))
                percent = int(ms.get("inactive_discount_percent", "10"))
                for u in db.inactive_users(days, 100):
                    if await send_auto_discount(app, owner_id, int(u["tg_id"]), percent, f"auto_inactive_{days}_{today_key}"):
                        sent_inactive += 1
            if owner_id:
                days = int(ms.get("vip_expiry_days", "3"))
                percent = int(ms.get("vip_expiry_discount_percent", "10"))
                for u in db.vip_expiring_users(days, 100):
                    if await send_auto_discount(app, owner_id, int(u["tg_id"]), percent, f"auto_vip_expiry_{days}_{today_key}"):
                        sent_vip += 1
            # Chat messages are retained indefinitely. Only non-message operational
            # records such as old profile views are cleaned automatically.
            deleted = 0
            views_deleted = db.purge_old_profile_views(7)
            backup_path = db.backup_database(Path(settings.backup_dir))
            db.record_crm_event(None, "daily_automation", f"inactive={sent_inactive};vip_expiry={sent_vip};messages_deleted={deleted};views_deleted={views_deleted};backup={backup_path}")
            if owner_id and (sent_inactive or sent_vip or deleted):
                try:
                    await app.bot.send_message(owner_id, f"🤖 گزارش اتوماسیون روزانه\nکد غیرفعال‌ها: {sent_inactive}\nکد پایان VIP: {sent_vip}\nپیام پاک‌شده: {deleted}\nبکاپ: {backup_path}")
                except Exception as exc:
                    logger.warning("Non-critical Telegram operation failed: %s", exc)
        except Exception as e:
            logger.exception("Daily automation failed: %s", e)
        await asyncio.sleep(24 * 60 * 60)


async def post_init(app: Application) -> None:
    asyncio.create_task(run_daily_automations(app))

def build_app() -> Application:
    db.init(settings.admin_ids)
    db.ensure_admin_panel_settings(ALL_ADMIN_PERMISSIONS)
    app = ApplicationBuilder().token(settings.bot_token).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.PHOTO, handle_profile_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(MessageHandler(~filters.TEXT & ~filters.COMMAND, handle_non_text))
    return app


def main() -> None:
    app = build_app()
    logger.info("Dating Bot Pro started")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton, WebAppInfo


def main_menu(is_admin: bool = False, lang: str = "fa") -> ReplyKeyboardMarkup:
    if lang == "en":
        rows = [
            [KeyboardButton("🔍 Search"), KeyboardButton("👤 My Profile")],
            [KeyboardButton("💬 My Chats"), KeyboardButton("❤️ Likes")],
            [KeyboardButton("⭐ VIP"), KeyboardButton("⚙️ Settings")],
            [KeyboardButton("📩 Support"), KeyboardButton("📜 Rules")],
            [KeyboardButton("✨ Mini App")],
        ]
        if is_admin:
            rows.append([KeyboardButton("🛠 Admin Panel")])
        rows.append([KeyboardButton("🔙 Back"), KeyboardButton("❌ Cancel")])
    else:
        rows = [
            [KeyboardButton("🔍 جستجو"), KeyboardButton("👤 پروفایل من")],
            [KeyboardButton("💬 چت‌های من"), KeyboardButton("❤️ لایک‌ها")],
            [KeyboardButton("⭐ VIP"), KeyboardButton("⚙️ تنظیمات")],
            [KeyboardButton("📩 پشتیبانی"), KeyboardButton("📜 قوانین")],
            [KeyboardButton("✨ مینی‌اپ")],
        ]
        if is_admin:
            rows.append([KeyboardButton("🛠 پنل ادمین")])
        rows.append([KeyboardButton("🔙 برگشت"), KeyboardButton("❌ لغو عملیات")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def chat_space_keyboard(lang: str = "fa") -> ReplyKeyboardMarkup:
    if lang == "en":
        rows = [
            [KeyboardButton("🚪 Exit Chat"), KeyboardButton("🔐 Send ID/Phone")],
            [KeyboardButton("💬 My Chats"), KeyboardButton("🏠 Main Menu")],
            [KeyboardButton("❌ Cancel")],
        ]
    else:
        rows = [
            [KeyboardButton("🚪 خروج از چت"), KeyboardButton("🔐 ارسال آیدی/شماره")],
            [KeyboardButton("💬 چت‌های من"), KeyboardButton("🏠 منوی اصلی")],
            [KeyboardButton("❌ لغو عملیات")],
        ]
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


ADMIN_PANEL_BUTTONS = [
    ("stats", "📊 آمار کلی"),
    ("vip", "👥 مدیریت VIP"),
    ("users", "👤 مدیریت کاربران"),
    ("chats", "💬 مشاهده چت‌ها"),
    ("profiles", "🖼 بررسی پروفایل‌ها"),
    ("reports", "⚠️ گزارش‌ها"),
    ("required_join", "🔗 عضویت اجباری"),
    ("discounts", "🎟 کد تخفیف"),
    ("crm", "🧩 CRM و اتوماسیون"),
    ("tickets", "🎫 تیکت‌ها"),
    ("broadcast", "📢 پیام همگانی"),
    ("payments", "💳 رسیدهای پرداخت"),
    ("export", "📦 خروجی دیتابیس"),
    ("admins", "🧑‍💼 مدیریت ادمین‌ها"),
    ("chat_limits", "🛡 محدودیت چت"),
    ("panels", "🧱 مدیریت پنل‌ها"),
]


def admin_menu(enabled_panels: set[str] | list[str] | tuple[str, ...] | None = None) -> ReplyKeyboardMarkup:
    enabled = set(enabled_panels) if enabled_panels is not None else {key for key, _ in ADMIN_PANEL_BUTTONS}
    rows = []
    current = []
    for key, label in ADMIN_PANEL_BUTTONS:
        if key in enabled:
            current.append(KeyboardButton(label))
            if len(current) == 2:
                rows.append(current)
                current = []
    if current:
        rows.append(current)
    rows.append([KeyboardButton("🔙 برگشت"), KeyboardButton("❌ لغو عملیات")])
    rows.append([KeyboardButton("🏠 منوی اصلی")])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def accept_rules_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    label = "✅ Accept rules and confirm 18+" if lang == "en" else "✅ قبول قوانین و تأیید ۱۸+"
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data="accept_rules")]])


def gender_keyboard(prefix: str = "profile_gender", lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("👨 Male", callback_data=f"{prefix}:مرد"), InlineKeyboardButton("👩 Female", callback_data=f"{prefix}:زن")],
            [InlineKeyboardButton("Prefer not to say", callback_data=f"{prefix}:نامشخص")],
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👨 مرد", callback_data=f"{prefix}:مرد"), InlineKeyboardButton("👩 زن", callback_data=f"{prefix}:زن")],
        [InlineKeyboardButton("ترجیح می‌دهم نگویم", callback_data=f"{prefix}:نامشخص")],
    ])


def looking_for_keyboard(prefix: str = "profile_looking", lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("👨 Men", callback_data=f"{prefix}:مرد"), InlineKeyboardButton("👩 Women", callback_data=f"{prefix}:زن")],
            [InlineKeyboardButton("Everyone", callback_data=f"{prefix}:همه")],
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👨 مرد", callback_data=f"{prefix}:مرد"), InlineKeyboardButton("👩 زن", callback_data=f"{prefix}:زن")],
        [InlineKeyboardButton("همه", callback_data=f"{prefix}:همه")],
    ])


def filter_gender_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        return InlineKeyboardMarkup([
            [InlineKeyboardButton("Profile default", callback_data="filter_gender:default")],
            [InlineKeyboardButton("👨 Male", callback_data="filter_gender:مرد"), InlineKeyboardButton("👩 Female", callback_data="filter_gender:زن")],
            [InlineKeyboardButton("Everyone", callback_data="filter_gender:همه")],
        ])
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("پیش‌فرض پروفایل", callback_data="filter_gender:default")],
        [InlineKeyboardButton("👨 مرد", callback_data="filter_gender:مرد"), InlineKeyboardButton("👩 زن", callback_data="filter_gender:زن")],
        [InlineKeyboardButton("همه", callback_data="filter_gender:همه")],
    ])


def yes_no_keyboard(prefix: str, lang: str = "fa") -> InlineKeyboardMarkup:
    yes, no = ("✅ Yes", "❌ No") if lang == "en" else ("✅ بله", "❌ نه")
    return InlineKeyboardMarkup([[InlineKeyboardButton(yes, callback_data=f"{prefix}:1"), InlineKeyboardButton(no, callback_data=f"{prefix}:0")]])


def skip_photo_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    label = "Skip photo for now" if lang == "en" else "رد کردن عکس فعلاً"
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data="skip_photo")]])




def admin_photo_review(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ تأیید عکس", callback_data=f"admin_photo_approve:{request_id}")],
            [InlineKeyboardButton("❌ رد عکس با دلیل", callback_data=f"admin_photo_reject_menu:{request_id}")],
        ]
    )


def profile_actions(candidate_id: int, lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        like, skip, report, block, nxt, prev, super_like = "❤️ Like", "❌ Skip", "⚠️ Report", "🚫 Block", "➡️ Next", "👁 Previous", "💎 Super Like"
    else:
        like, skip, report, block, nxt, prev, super_like = "❤️ لایک", "❌ رد", "⚠️ گزارش", "🚫 بلاک", "➡️ بعدی", "👁 قبلی‌ها", "💎 سوپرلایک"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(like, callback_data=f"like:{candidate_id}"), InlineKeyboardButton(skip, callback_data=f"skip:{candidate_id}")],
            [InlineKeyboardButton(super_like, callback_data=f"super_like_menu:{candidate_id}")],
            [InlineKeyboardButton(report, callback_data=f"report_start:{candidate_id}"), InlineKeyboardButton(block, callback_data=f"block:{candidate_id}")],
            [InlineKeyboardButton(prev, callback_data="browse_history"), InlineKeyboardButton(nxt, callback_data="browse_next")],
        ]
    )



def super_like_templates_keyboard(target_id: int, lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [
            [InlineKeyboardButton("💎 Special intro", callback_data=f"super_like_msg:{target_id}:special")],
            [InlineKeyboardButton("🎯 Shared interests", callback_data=f"super_like_msg:{target_id}:interests")],
            [InlineKeyboardButton("🤝 Respectful request", callback_data=f"super_like_msg:{target_id}:respect")],
            [InlineKeyboardButton("👑 Golden Super Like", callback_data=f"super_like_msg:{target_id}:gold")],
            [InlineKeyboardButton("🛒 Buy Super Like Pack", callback_data="vip_back")],
            [InlineKeyboardButton("🔙 Back", callback_data="browse_next")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("💎 معرفی خاص", callback_data=f"super_like_msg:{target_id}:special")],
            [InlineKeyboardButton("🎯 علایق مشترک", callback_data=f"super_like_msg:{target_id}:interests")],
            [InlineKeyboardButton("🤝 درخواست محترمانه", callback_data=f"super_like_msg:{target_id}:respect")],
            [InlineKeyboardButton("👑 سوپرلایک طلایی", callback_data=f"super_like_msg:{target_id}:gold")],
            [InlineKeyboardButton("🛒 خرید پک سوپرلایک", callback_data="vip_back")],
            [InlineKeyboardButton("🔙 برگشت", callback_data="browse_next")],
        ]
    return InlineKeyboardMarkup(rows)

def incoming_like_actions(liker_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("❤️ لایک متقابل و مچ", callback_data=f"like_back:{liker_id}"), InlineKeyboardButton("❌ رد", callback_data=f"skip:{liker_id}")],
            [InlineKeyboardButton("⚠️ گزارش", callback_data=f"report_start:{liker_id}"), InlineKeyboardButton("🚫 بلاک", callback_data=f"block:{liker_id}")],
        ]
    )




def report_reasons_keyboard(target_id: int, chat_id: int | None = None, lang: str = "fa") -> InlineKeyboardMarkup:
    prefix = f"report_reason:{target_id}:{chat_id or 0}"
    if lang == "en":
        rows = [[InlineKeyboardButton("Harassment", callback_data=f"{prefix}:harassment")], [InlineKeyboardButton("Fake profile", callback_data=f"{prefix}:fake")], [InlineKeyboardButton("Inappropriate content", callback_data=f"{prefix}:inappropriate")], [InlineKeyboardButton("Scam", callback_data=f"{prefix}:scam")], [InlineKeyboardButton("Ads", callback_data=f"{prefix}:ads")], [InlineKeyboardButton("Personal information request", callback_data=f"{prefix}:personal_info")], [InlineKeyboardButton("Other", callback_data=f"{prefix}:other")], [InlineKeyboardButton("🔙 Back", callback_data="browse_next")]]
    else:
        rows = [[InlineKeyboardButton("مزاحمت", callback_data=f"{prefix}:harassment")], [InlineKeyboardButton("فیک", callback_data=f"{prefix}:fake")], [InlineKeyboardButton("محتوای نامناسب", callback_data=f"{prefix}:inappropriate")], [InlineKeyboardButton("کلاهبرداری", callback_data=f"{prefix}:scam")], [InlineKeyboardButton("تبلیغات", callback_data=f"{prefix}:ads")], [InlineKeyboardButton("درخواست اطلاعات شخصی", callback_data=f"{prefix}:personal_info")], [InlineKeyboardButton("سایر موارد", callback_data=f"{prefix}:other")], [InlineKeyboardButton("🔙 برگشت", callback_data="browse_next")]]
    return InlineKeyboardMarkup(rows)


def admin_photo_reject_reasons_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("+18 یا نامناسب", callback_data=f"admin_photo_reject_reason:{request_id}:adult")],
            [InlineKeyboardButton("عکس غیرواقعی/جعلی", callback_data=f"admin_photo_reject_reason:{request_id}:fake")],
            [InlineKeyboardButton("شماره/آیدی/لینک داخل عکس", callback_data=f"admin_photo_reject_reason:{request_id}:contact")],
            [InlineKeyboardButton("تبلیغات/لوگو", callback_data=f"admin_photo_reject_reason:{request_id}:ads")],
            [InlineKeyboardButton("کیفیت پایین/نامشخص", callback_data=f"admin_photo_reject_reason:{request_id}:quality")],
            [InlineKeyboardButton("عکس نامرتبط", callback_data=f"admin_photo_reject_reason:{request_id}:irrelevant")],
        ]
    )

def chat_controls(chat_id: int, lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [
            [InlineKeyboardButton("↩️ Reply", callback_data=f"chat_reply:{chat_id}"), InlineKeyboardButton("📖 Open chat", callback_data=f"open_chat:{chat_id}")],
            [InlineKeyboardButton("🔐 Send ID/Phone", callback_data=f"contact_start:{chat_id}")],
            [InlineKeyboardButton("⚠️ Report", callback_data=f"chat_report:{chat_id}"), InlineKeyboardButton("🚫 Block", callback_data=f"chat_block:{chat_id}")],
            [InlineKeyboardButton("🚪 Exit chat", callback_data=f"chat_exit:{chat_id}")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("↩️ جواب دادن", callback_data=f"chat_reply:{chat_id}"), InlineKeyboardButton("📖 باز کردن چت", callback_data=f"open_chat:{chat_id}")],
            [InlineKeyboardButton("🔐 ارسال آیدی/شماره", callback_data=f"contact_start:{chat_id}")],
            [InlineKeyboardButton("⚠️ گزارش", callback_data=f"chat_report:{chat_id}"), InlineKeyboardButton("🚫 بلاک", callback_data=f"chat_block:{chat_id}")],
            [InlineKeyboardButton("🚪 خروج از چت", callback_data=f"chat_exit:{chat_id}")],
        ]
    return InlineKeyboardMarkup(rows)


def contact_type_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("آیدی تلگرام", callback_data=f"contact_type:{chat_id}:telegram_id")],
            [InlineKeyboardButton("شماره موبایل", callback_data=f"contact_type:{chat_id}:phone")],
            [InlineKeyboardButton("لغو", callback_data=f"open_chat:{chat_id}")],
        ]
    )


def contact_consent_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ قبول و نمایش", callback_data=f"contact_accept:{request_id}")],
            [InlineKeyboardButton("❌ رد درخواست", callback_data=f"contact_reject:{request_id}")],
        ]
    )


def settings_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [
            [InlineKeyboardButton("✏️ Edit Profile", callback_data="settings_edit_profile")],
            [InlineKeyboardButton("🔎 Search Filters", callback_data="settings_filters")],
            [InlineKeyboardButton("👁 Previous Profiles", callback_data="settings_history")],
            [InlineKeyboardButton("🚫 Blocked Users", callback_data="settings_blocks")],
            [InlineKeyboardButton("⏸ Enable/Disable Profile", callback_data="settings_toggle_profile")],
            [InlineKeyboardButton("🗑 Delete Account", callback_data="settings_delete_account")],
            [InlineKeyboardButton("🌐 Language / زبان", callback_data="settings_language")],
            [InlineKeyboardButton("📜 Rules & Privacy", callback_data="settings_privacy")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("✏️ ویرایش پروفایل", callback_data="settings_edit_profile")],
            [InlineKeyboardButton("🔎 فیلتر جستجو", callback_data="settings_filters")],
            [InlineKeyboardButton("👁 پروفایل‌های قبلی", callback_data="settings_history")],
            [InlineKeyboardButton("🚫 بلاک‌شده‌ها", callback_data="settings_blocks")],
            [InlineKeyboardButton("⏸ غیرفعال/فعال کردن پروفایل", callback_data="settings_toggle_profile")],
            [InlineKeyboardButton("🗑 حذف حساب", callback_data="settings_delete_account")],
            [InlineKeyboardButton("🌐 زبان / Language", callback_data="settings_language")],
            [InlineKeyboardButton("📜 قوانین و حریم خصوصی", callback_data="settings_privacy")],
        ]
    return InlineKeyboardMarkup(rows)


def language_keyboard(lang: str = "fa", include_back: bool = True) -> InlineKeyboardMarkup:
    back = "🔙 Back" if lang == "en" else "🔙 برگشت"
    rows = [[InlineKeyboardButton("🇮🇷 فارسی", callback_data="lang:fa"), InlineKeyboardButton("🇬🇧 English", callback_data="lang:en")]]
    if include_back:
        rows.append([InlineKeyboardButton(back, callback_data="settings_back")])
    return InlineKeyboardMarkup(rows)


def edit_profile_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [
            [InlineKeyboardButton("Nickname", callback_data="edit_field:nickname"), InlineKeyboardButton("Age", callback_data="edit_field:age")],
            [InlineKeyboardButton("Gender", callback_data="edit_gender_menu"), InlineKeyboardButton("Looking for", callback_data="edit_looking_menu")],
            [InlineKeyboardButton("City", callback_data="edit_field:city"), InlineKeyboardButton("Goal", callback_data="edit_field:goal")],
            [InlineKeyboardButton("Interests", callback_data="edit_field:interests"), InlineKeyboardButton("Bio", callback_data="edit_field:bio")],
            [InlineKeyboardButton("Profile Photo", callback_data="edit_photo")],
            [InlineKeyboardButton("🔙 Back", callback_data="settings_back")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("نام مستعار", callback_data="edit_field:nickname"), InlineKeyboardButton("سن", callback_data="edit_field:age")],
            [InlineKeyboardButton("جنسیت", callback_data="edit_gender_menu"), InlineKeyboardButton("دنبال چه کسی", callback_data="edit_looking_menu")],
            [InlineKeyboardButton("شهر", callback_data="edit_field:city"), InlineKeyboardButton("هدف", callback_data="edit_field:goal")],
            [InlineKeyboardButton("علایق", callback_data="edit_field:interests"), InlineKeyboardButton("بیو", callback_data="edit_field:bio")],
            [InlineKeyboardButton("عکس پروفایل", callback_data="edit_photo")],
            [InlineKeyboardButton("🔙 برگشت", callback_data="settings_back")],
        ]
    return InlineKeyboardMarkup(rows)


def filter_settings_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [
            [InlineKeyboardButton("Gender", callback_data="filter_gender_menu"), InlineKeyboardButton("City", callback_data="filter_field:city")],
            [InlineKeyboardButton("Min age", callback_data="filter_field:min_age"), InlineKeyboardButton("Max age", callback_data="filter_field:max_age")],
            [InlineKeyboardButton("Photo only", callback_data="filter_with_photo_menu"), InlineKeyboardButton("Online only", callback_data="filter_online_menu")],
            [InlineKeyboardButton("♻️ Reset all filters", callback_data="filter_reset")],
            [InlineKeyboardButton("👁 Reset seen", callback_data="filter_reset_views"), InlineKeyboardButton("↩️ Reset skipped", callback_data="filter_reset_skips")],
            [InlineKeyboardButton("🔙 Back", callback_data="settings_back")],
        ]
    else:
        rows = [
            [InlineKeyboardButton("جنسیت", callback_data="filter_gender_menu"), InlineKeyboardButton("شهر", callback_data="filter_field:city")],
            [InlineKeyboardButton("حداقل سن", callback_data="filter_field:min_age"), InlineKeyboardButton("حداکثر سن", callback_data="filter_field:max_age")],
            [InlineKeyboardButton("فقط عکس‌دار", callback_data="filter_with_photo_menu"), InlineKeyboardButton("فقط آنلاین", callback_data="filter_online_menu")],
            [InlineKeyboardButton("♻️ حذف همه فیلترها", callback_data="filter_reset")],
            [InlineKeyboardButton("👁 ریست دیده‌شده‌ها", callback_data="filter_reset_views"), InlineKeyboardButton("↩️ ریست ردشده‌ها", callback_data="filter_reset_skips")],
            [InlineKeyboardButton("🔙 برگشت", callback_data="settings_back")],
        ]
    return InlineKeyboardMarkup(rows)


def block_list_keyboard(blocks, lang: str = "fa") -> InlineKeyboardMarkup:
    rows = []
    for block in blocks[:20]:
        label = f"✅ Unblock {block['blocked_name'] or block['blocked_id']}" if lang == "en" else f"✅ آزاد کردن {block['blocked_name'] or block['blocked_id']}"
        rows.append([InlineKeyboardButton(label, callback_data=f"unblock:{block['blocked_id']}")])
    rows.append([InlineKeyboardButton("🔙 Back" if lang == "en" else "🔙 برگشت", callback_data="settings_back")])
    return InlineKeyboardMarkup(rows)


def delete_confirm_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        return InlineKeyboardMarkup([[InlineKeyboardButton("🗑 Yes, delete my account", callback_data="delete_confirm")], [InlineKeyboardButton("Cancel", callback_data="settings_back")]])
    return InlineKeyboardMarkup([[InlineKeyboardButton("🗑 بله، حذف کامل حساب", callback_data="delete_confirm")], [InlineKeyboardButton("لغو", callback_data="settings_back")]])


def admin_vip_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ VIP کردن کاربر", callback_data="admin_vip_add")],
            [InlineKeyboardButton("➖ حذف VIP کاربر", callback_data="admin_vip_remove")],
            [InlineKeyboardButton("📋 پلن‌های VIP", callback_data="admin_plan_list")],
            [InlineKeyboardButton("➕ ساخت پلن جدید", callback_data="admin_plan_add")],
            [InlineKeyboardButton("💳 تنظیمات پرداخت", callback_data="payment_settings")],
            [InlineKeyboardButton("🧾 رسیدهای پرداخت", callback_data="payment_receipts")],
        ]
    )


def admin_vip_plans_keyboard(plans) -> InlineKeyboardMarkup:
    rows = []
    for plan in plans:
        status = "✅" if plan["is_active"] else "⛔"
        rows.append([InlineKeyboardButton(f"{status} {plan['title']} | {plan['days']} روز | {float(plan['price_usdt'] or 0):g} USDT | {float(plan['price_trx'] or 0):g} TRX", callback_data=f"admin_plan_manage:{plan['id']}")])
    rows.append([InlineKeyboardButton("➕ ساخت پلن جدید", callback_data="admin_plan_add")])
    rows.append([InlineKeyboardButton("🔙 برگشت", callback_data="admin_vip_back")])
    return InlineKeyboardMarkup(rows)


def admin_vip_plan_manage_keyboard(plan_id: int, is_active: bool = True) -> InlineKeyboardMarkup:
    active_text = "⛔ غیرفعال کردن" if is_active else "✅ فعال کردن"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✏️ قیمت تومان", callback_data=f"admin_plan_edit_price:{plan_id}")],
            [InlineKeyboardButton("💵 قیمت USDT", callback_data=f"admin_plan_edit_usdt:{plan_id}"), InlineKeyboardButton("🔺 قیمت TRX", callback_data=f"admin_plan_edit_trx:{plan_id}")],
            [InlineKeyboardButton("🗓 تغییر مدت", callback_data=f"admin_plan_edit_days:{plan_id}")],
            [InlineKeyboardButton("📝 تغییر اسم", callback_data=f"admin_plan_edit_title:{plan_id}")],
            [InlineKeyboardButton(active_text, callback_data=f"admin_plan_toggle:{plan_id}")],
            [InlineKeyboardButton("🗑 حذف پلن", callback_data=f"admin_plan_delete:{plan_id}")],
            [InlineKeyboardButton("🔙 لیست پلن‌ها", callback_data="admin_plan_list")],
        ]
    )


def admin_select_vip_plan_keyboard(plans, target_user_id: int) -> InlineKeyboardMarkup:
    rows = []
    for plan in plans:
        rows.append([InlineKeyboardButton(f"{plan['title']} | {plan['days']} روز | {float(plan['price_usdt'] or 0):g} USDT | {float(plan['price_trx'] or 0):g} TRX", callback_data=f"admin_vip_apply_plan:{target_user_id}:{plan['id']}")])
    rows.append([InlineKeyboardButton("✍️ مدت دلخواه", callback_data=f"admin_vip_apply_custom:{target_user_id}")])
    rows.append([InlineKeyboardButton("🔙 برگشت", callback_data="admin_vip_back")])
    return InlineKeyboardMarkup(rows)


def _active_payment_price_label(plan, settings: dict | None = None) -> str:
    settings = settings or {"card_enabled": "1", "usdt_trc20_enabled": "1", "trx_enabled": "1"}
    parts = []
    if settings.get("card_enabled", "1") == "1" and int(plan["price_toman"] or 0):
        parts.append(f"{int(plan['price_toman'] or 0):,} تومان")
    if settings.get("usdt_trc20_enabled", "1") == "1" and float(plan["price_usdt"] or 0):
        parts.append(f"{float(plan['price_usdt'] or 0):g} USDT")
    if settings.get("trx_enabled", "1") == "1" and float(plan["price_trx"] or 0):
        parts.append(f"{float(plan['price_trx'] or 0):g} TRX")
    return " / ".join(parts) if parts else "روش پرداخت فعالی ندارد"


def user_vip_plans_keyboard(plans, settings: dict | None = None, lang: str = "fa") -> InlineKeyboardMarkup:
    rows = []
    for plan in plans:
        badge = "💎" if ("product_type" in plan.keys() and plan["product_type"] != "vip") else "⭐"
        rows.append([InlineKeyboardButton(f"{badge} {plan['title']} - {_active_payment_price_label(plan, settings)}", callback_data=f"vip_info:{plan['id']}")])
    back = "🔙 Back" if lang == "en" else "🔙 برگشت"
    cancel = "❌ Cancel" if lang == "en" else "❌ لغو عملیات"
    rows.append([InlineKeyboardButton(back, callback_data="back_main"), InlineKeyboardButton(cancel, callback_data="global_cancel")])
    return InlineKeyboardMarkup(rows)


def admin_profile_review(profile_user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✅ تأیید", callback_data=f"admin_profile_approve:{profile_user_id}")],
            [InlineKeyboardButton("❌ رد", callback_data=f"admin_profile_reject:{profile_user_id}")],
        ]
    )


def admin_chat_keyboard(chat_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("🔄 آخرین پیام‌ها", callback_data=f"admin_chat_view:{chat_id}")],
            [InlineKeyboardButton("🧾 خروجی TXT", callback_data=f"admin_chat_export:{chat_id}")],
        ]
    )


def admin_user_keyboard(user_id: int, is_banned: bool, is_vip: bool) -> InlineKeyboardMarkup:
    ban_text = "✅ آزاد کردن از بن" if is_banned else "🚫 بن دائم"
    vip_text = "➖ حذف VIP" if is_vip else "➕ VIP کردن"
    vip_callback = f"admin_user_remove_vip:{user_id}" if is_vip else f"admin_user_add_vip:{user_id}"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(ban_text, callback_data=f"admin_user_toggle_ban:{user_id}"), InlineKeyboardButton(vip_text, callback_data=vip_callback)],
            [InlineKeyboardButton("💬 چت‌های کاربر", callback_data=f"admin_user_chats:{user_id}"), InlineKeyboardButton("🖼 حذف پروفایل", callback_data=f"admin_user_delete_profile:{user_id}")],
            [InlineKeyboardButton("➕ اعتماد", callback_data=f"admin_user_trust_plus:{user_id}"), InlineKeyboardButton("➖ اعتماد", callback_data=f"admin_user_trust_minus:{user_id}")],
            [InlineKeyboardButton("🗑 حذف کامل حساب", callback_data=f"admin_user_delete_account:{user_id}")],
        ]
    )


def admin_reports_keyboard(reports) -> InlineKeyboardMarkup:
    rows = []
    for report in reports[:20]:
        rows.append([InlineKeyboardButton(f"گزارش #{report['id']} | متخلف: {report['reported_name'] or report['reported_id']}", callback_data=f"admin_report_view:{report['id']}")])
    return InlineKeyboardMarkup(rows)


def admin_report_actions(report_id: int, reported_id: int, chat_id: int | None) -> InlineKeyboardMarkup:
    rows = []
    if chat_id:
        rows.append([InlineKeyboardButton("💬 مشاهده چت مربوطه", callback_data=f"admin_chat_view:{chat_id}")])
    rows.append([InlineKeyboardButton("⚠️ هشدار رسمی", callback_data=f"admin_report_warn:{report_id}:{reported_id}"), InlineKeyboardButton("➖ کاهش اعتماد", callback_data=f"admin_report_trust_minus:{report_id}:{reported_id}")])
    rows.append([InlineKeyboardButton("⏳ بن موقت ۲۴ساعت", callback_data=f"admin_report_tempban:{report_id}:{reported_id}"), InlineKeyboardButton("🚫 بن دائم", callback_data=f"admin_report_ban:{report_id}:{reported_id}")])
    rows.append([InlineKeyboardButton("✅ بستن گزارش", callback_data=f"admin_report_resolve:{report_id}"), InlineKeyboardButton("❌ نادیده گرفتن", callback_data=f"admin_report_ignore:{report_id}")])
    return InlineKeyboardMarkup(rows)


# ---------------- v1.3 marketing / CRM keyboards ----------------
def required_join_user_keyboard(channels) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        rows.append([InlineKeyboardButton(f"📢 عضویت در {ch['title']}", url=ch['invite_link'])])
    rows.append([InlineKeyboardButton("✅ عضو شدم، بررسی کن", callback_data="required_join_check")])
    return InlineKeyboardMarkup(rows)


def admin_required_join_keyboard(channels) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("➕ افزودن لینک/کانال", callback_data="admin_join_add")]]
    for ch in channels[:30]:
        status = "✅" if ch["is_active"] else "⛔"
        rows.append([InlineKeyboardButton(f"{status} {ch['title']} | عضویت: {ch['verified_count']}", callback_data=f"admin_join_stats:{ch['id']}")])
        rows.append([
            InlineKeyboardButton("فعال/غیرفعال", callback_data=f"admin_join_toggle:{ch['id']}"),
            InlineKeyboardButton("🗑 حذف", callback_data=f"admin_join_delete:{ch['id']}"),
        ])
    return InlineKeyboardMarkup(rows)


def admin_discounts_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("👤 کد برای کاربر مشخص", callback_data="discount_user_start")],
            [InlineKeyboardButton("🎲 کد رندوم برای چند کاربر", callback_data="discount_random_start")],
            [InlineKeyboardButton("😴 کد برای کاربران غیرفعال", callback_data="discount_inactive_start")],
            [InlineKeyboardButton("📋 آخرین کدها", callback_data="discount_list")],
        ]
    )


def discount_percent_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("۵٪", callback_data=f"{prefix}:5"), InlineKeyboardButton("۱۰٪", callback_data=f"{prefix}:10"), InlineKeyboardButton("۲۰٪", callback_data=f"{prefix}:20")]]
    )


def crm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📊 داشبورد CRM", callback_data="crm_dashboard")],
            [InlineKeyboardButton("😴 کاربران غیرفعال", callback_data="crm_inactive"), InlineKeyboardButton("🔥 بیشترین لایک", callback_data="crm_top_liked")],
            [InlineKeyboardButton("🆕 کاربران جدید", callback_data="crm_recent_users"), InlineKeyboardButton("🧩 ثبت‌نام ناقص", callback_data="crm_incomplete")],
            [InlineKeyboardButton("⏳ VIP نزدیک پایان", callback_data="crm_vip_expiring"), InlineKeyboardButton("⌛ VIP تمام‌شده", callback_data="crm_vip_expired")],
            [InlineKeyboardButton("⚙️ تنظیمات اتوماسیون", callback_data="crm_settings")],
            [InlineKeyboardButton("🚀 اجرای کمپین کاربران غیرفعال", callback_data="crm_run_inactive_discount")],
        ]
    )


def automation_settings_keyboard(settings: dict) -> InlineKeyboardMarkup:
    enabled = settings.get("auto_like_reward_enabled", "1") == "1"
    inactive_enabled = settings.get("auto_inactive_enabled", "0") == "1"
    toggle_text = "⛔ خاموش کردن جایزه لایک" if enabled else "✅ روشن کردن جایزه لایک"
    inactive_text = "⛔ خاموش کردن اتوماسیون غیرفعال‌ها" if inactive_enabled else "✅ روشن کردن اتوماسیون غیرفعال‌ها"
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("تغییر روز غیرفعالی", callback_data="crm_set_inactive_days")],
            [InlineKeyboardButton("تغییر درصد کد غیرفعال‌ها", callback_data="crm_set_inactive_percent")],
            [InlineKeyboardButton("تغییر حد لایک جایزه", callback_data="crm_set_like_threshold")],
            [InlineKeyboardButton("تغییر درصد جایزه لایک", callback_data="crm_set_like_percent")],
            [InlineKeyboardButton("تغییر روز هشدار پایان VIP", callback_data="crm_set_vip_expiry_days")],
            [InlineKeyboardButton(toggle_text, callback_data="crm_toggle_like_auto")],
            [InlineKeyboardButton(inactive_text, callback_data="crm_toggle_inactive_auto")],
        ]
    )


# ---------------- v1.4 payment and support keyboards ----------------
def payment_settings_keyboard(settings: dict | None = None) -> InlineKeyboardMarkup:
    settings = settings or {"card_enabled": "1", "usdt_trc20_enabled": "0", "trx_enabled": "0"}
    def toggle_label(key: str, title: str) -> str:
        default = "1" if key == "card_enabled" else "0"
        return ("✅ " if settings.get(key, default) == "1" else "⛔ ") + title
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(toggle_label("card_enabled", "کارت فعال/غیرفعال"), callback_data="payment_toggle:card")],
            [InlineKeyboardButton(toggle_label("usdt_trc20_enabled", "USDT/TRC20 فعال/غیرفعال"), callback_data="payment_toggle:usdt_trc20")],
            [InlineKeyboardButton(toggle_label("trx_enabled", "TRX فعال/غیرفعال"), callback_data="payment_toggle:trx")],
            [InlineKeyboardButton("💳 شماره کارت", callback_data="payment_set:card_number"), InlineKeyboardButton("👤 صاحب کارت", callback_data="payment_set:card_holder")],
            [InlineKeyboardButton("🟢 ولت USDT TRC20", callback_data="payment_set:usdt_trc20_wallet")],
            [InlineKeyboardButton("🔺 ولت TRX", callback_data="payment_set:trx_wallet")],
            [InlineKeyboardButton("📝 توضیح پرداخت", callback_data="payment_set:payment_note")],
            [InlineKeyboardButton("🧾 رسیدهای پرداخت", callback_data="payment_receipts")],
        ]
    )


def payment_methods_keyboard(
    plan_id: int,
    settings: dict | None = None,
    include_receipt: bool = False,
    selected_method: str | None = None,
    lang: str = "fa",
) -> InlineKeyboardMarkup:
    settings = settings or {"card_enabled": "1", "usdt_trc20_enabled": "0", "trx_enabled": "0"}
    rows = []
    active_methods = []
    if settings.get("card_enabled", "1") == "1":
        active_methods.append("card")
        rows.append([InlineKeyboardButton("💳 Card transfer" if lang == "en" else "💳 کارت به کارت", callback_data=f"pay_method:{plan_id}:card")])
    if settings.get("usdt_trc20_enabled", "0") == "1":
        active_methods.append("usdt_trc20")
        rows.append([InlineKeyboardButton("🟢 USDT on TRC20" if lang == "en" else "🟢 تتر USDT روی TRC20", callback_data=f"pay_method:{plan_id}:usdt_trc20")])
    if settings.get("trx_enabled", "0") == "1":
        active_methods.append("trx")
        rows.append([InlineKeyboardButton("🔺 TRX" if lang == "en" else "🔺 ترون TRX", callback_data=f"pay_method:{plan_id}:trx")])

    if active_methods:
        rows.append([InlineKeyboardButton("🎟 Enter discount code" if lang == "en" else "🎟 وارد کردن کد تخفیف", callback_data=f"pay_discount:{plan_id}")])
        if include_receipt and selected_method in active_methods:
            rows.append([InlineKeyboardButton("🎫 Submit receipt in support ticket" if lang == "en" else "🎫 ثبت رسید در تیکت پشتیبانی", callback_data=f"support_new_category_payment:{plan_id}:{selected_method}")])
    else:
        rows.append([InlineKeyboardButton("⛔ No payment method is active" if lang == "en" else "⛔ فعلاً هیچ روش پرداختی فعال نیست", callback_data="noop")])

    rows.append([InlineKeyboardButton("🔙 Back to plans" if lang == "en" else "🔙 برگشت به پلن‌ها", callback_data="vip_back")])
    rows.append([InlineKeyboardButton("❌ Cancel" if lang == "en" else "❌ لغو عملیات", callback_data="global_cancel")])
    return InlineKeyboardMarkup(rows)


def payment_receipts_keyboard(rows) -> InlineKeyboardMarkup:
    keyboard = []
    for r in rows[:20]:
        keyboard.append([InlineKeyboardButton(f"رسید #{r['id']} | کاربر {r['user_id']} | {r['payment_method']}", callback_data=f"payment_receipt:{r['id']}")])
    return InlineKeyboardMarkup(keyboard or [[InlineKeyboardButton("رسیدی نیست", callback_data="noop")]])


def payment_receipt_actions(receipt_id: int, user_id: int, plan_id: int | None) -> InlineKeyboardMarkup:
    rows = []
    if plan_id:
        rows.append([InlineKeyboardButton("✅ تأیید رسید و فعال‌سازی VIP", callback_data=f"payment_approve:{receipt_id}")])
    rows.append([InlineKeyboardButton("❌ رد رسید", callback_data=f"payment_reject:{receipt_id}")])
    rows.append([InlineKeyboardButton("👤 مدیریت کاربر", callback_data=f"admin_user_view:{user_id}")])
    return InlineKeyboardMarkup(rows)


def support_home_keyboard(lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "en":
        rows = [[InlineKeyboardButton("🎫 New Ticket", callback_data="support_new")], [InlineKeyboardButton("📋 My Tickets", callback_data="support_my")], [InlineKeyboardButton("🔙 Back", callback_data="back_main"), InlineKeyboardButton("❌ Cancel", callback_data="global_cancel")]]
    else:
        rows = [[InlineKeyboardButton("🎫 ساخت تیکت جدید", callback_data="support_new")], [InlineKeyboardButton("📋 تیکت‌های من", callback_data="support_my")], [InlineKeyboardButton("🔙 برگشت", callback_data="back_main"), InlineKeyboardButton("❌ لغو عملیات", callback_data="global_cancel")]]
    return InlineKeyboardMarkup(rows)


def support_categories_keyboard(categories, lang: str = "fa") -> InlineKeyboardMarkup:
    rows = []
    category_en = {"پرداخت و VIP": "Payment & VIP", "مشکل فنی": "Technical Issue", "گزارش کاربر": "Report User", "حذف حساب": "Delete Account", "سایر موارد": "Other"}
    for cat in categories[:20]:
        title = category_en.get(cat["title"], cat["title"]) if lang == "en" else cat["title"]
        rows.append([InlineKeyboardButton(title, callback_data=f"support_category:{cat['id']}")])
    rows.append([InlineKeyboardButton("🔙 Back" if lang == "en" else "🔙 برگشت", callback_data="support_home")])
    return InlineKeyboardMarkup(rows)


def user_tickets_keyboard(tickets, lang: str = "fa") -> InlineKeyboardMarkup:
    rows = []
    category_en = {"پرداخت و VIP": "Payment & VIP", "مشکل فنی": "Technical Issue", "گزارش کاربر": "Report User", "حذف حساب": "Delete Account", "سایر موارد": "Other"}
    for t in tickets[:20]:
        status = ("Open" if t["status"] == "open" else "Closed") if lang == "en" else ("باز" if t["status"] == "open" else "بسته")
        cat = category_en.get(t["category_title"], t["category_title"]) if lang == "en" else t["category_title"]
        rows.append([InlineKeyboardButton(f"#{t['id']} | {cat or '-'} | {status}", callback_data=f"support_view:{t['id']}")])
    rows.append([InlineKeyboardButton("🎫 New Ticket" if lang == "en" else "🎫 تیکت جدید", callback_data="support_new")])
    return InlineKeyboardMarkup(rows)


def ticket_user_actions(ticket_id: int, status: str, lang: str = "fa") -> InlineKeyboardMarkup:
    rows = []
    if status in {"open", "waiting_user"}:
        reply = "✍️ Text Reply" if lang == "en" else "✍️ پاسخ متنی"
        photo = "🖼 Send Photo" if lang == "en" else "🖼 ارسال عکس"
        rows.append([InlineKeyboardButton(reply, callback_data=f"support_user_reply:{ticket_id}"), InlineKeyboardButton(photo, callback_data=f"support_user_photo:{ticket_id}")])
    rows.append([InlineKeyboardButton("🔙 My Tickets" if lang == "en" else "🔙 تیکت‌های من", callback_data="support_my")])
    return InlineKeyboardMarkup(rows)


def admin_tickets_keyboard(tickets) -> InlineKeyboardMarkup:
    rows = []
    for t in tickets[:30]:
        status = "باز" if t["status"] == "open" else "بسته"
        rows.append([InlineKeyboardButton(f"#{t['id']} | {t['category_title'] or '-'} | {status} | کاربر {t['user_id']}", callback_data=f"admin_ticket_view:{t['id']}")])
    rows.append([InlineKeyboardButton("⚙️ دسته‌بندی‌ها", callback_data="admin_ticket_categories")])
    return InlineKeyboardMarkup(rows)


def admin_ticket_actions(ticket_id: int, status: str, user_id: int) -> InlineKeyboardMarkup:
    rows = []
    if status != "closed":
        rows.append([InlineKeyboardButton("✍️ پاسخ متنی", callback_data=f"admin_ticket_reply:{ticket_id}"), InlineKeyboardButton("🖼 پاسخ عکس", callback_data=f"admin_ticket_photo:{ticket_id}")])
        rows.append([
            InlineKeyboardButton("در حال بررسی", callback_data=f"admin_ticket_status:{ticket_id}:reviewing"),
            InlineKeyboardButton("منتظر کاربر", callback_data=f"admin_ticket_status:{ticket_id}:waiting_user"),
        ])
        rows.append([InlineKeyboardButton("✅ بستن تیکت", callback_data=f"admin_ticket_status:{ticket_id}:closed")])
    else:
        rows.append([InlineKeyboardButton("🔓 باز کردن دوباره", callback_data=f"admin_ticket_status:{ticket_id}:open")])
    rows.append([
        InlineKeyboardButton("اولویت کم", callback_data=f"admin_ticket_priority:{ticket_id}:low"),
        InlineKeyboardButton("فوری", callback_data=f"admin_ticket_priority:{ticket_id}:urgent"),
    ])
    rows.append([InlineKeyboardButton("📝 یادداشت داخلی", callback_data=f"admin_ticket_note:{ticket_id}")])
    rows.append([InlineKeyboardButton("🙋 گرفتن مسئولیت", callback_data=f"admin_ticket_assign_me:{ticket_id}"), InlineKeyboardButton("👤 ارجاع به ادمین", callback_data=f"admin_ticket_assign_to:{ticket_id}")])
    rows.append([InlineKeyboardButton("🚫 حذف مسئول", callback_data=f"admin_ticket_unassign:{ticket_id}")])
    rows.append([InlineKeyboardButton("👤 مدیریت کاربر", callback_data=f"admin_user_view:{user_id}")])
    return InlineKeyboardMarkup(rows)


def admin_ticket_categories_keyboard(categories) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("➕ افزودن دسته", callback_data="admin_ticket_category_add")]]
    for cat in categories[:30]:
        status = "✅" if cat["is_active"] else "⛔"
        rows.append([InlineKeyboardButton(f"{status} {cat['title']}", callback_data=f"admin_ticket_category_toggle:{cat['id']}")])
    return InlineKeyboardMarkup(rows)


CHAT_LIMIT_LABELS = {
    "contact_info": "شماره/آیدی/لینک داخل متن",
    "photo": "عکس",
    "video": "ویدیو",
    "voice": "ویس",
    "audio": "فایل صوتی",
    "document": "فایل/Document",
    "sticker": "استیکر",
    "gif": "گیف",
    "location": "لوکیشن",
    "contact_card": "کانتکت تلگرام",
    "video_note": "ویدیو نوت",
}


def admin_chat_limits_keyboard(settings: dict[str, str]) -> InlineKeyboardMarkup:
    rows = []
    limit = settings.get("per_chat_message_limit", "15")
    rows.append([InlineKeyboardButton(f"💬 محدودیت پیام هر نفر در هر چت: {limit}", callback_data="chatlimit_set_message_limit")])
    for key, label in CHAT_LIMIT_LABELS.items():
        enabled = settings.get(key, "1") == "1"
        # enabled means the restriction is ON and the content is blocked.
        status = "⛔ بسته" if enabled else "✅ آزاد"
        rows.append([InlineKeyboardButton(f"{status} | {label}", callback_data=f"chatlimit_toggle:{key}")])
    rows.append([InlineKeyboardButton("🔄 بروزرسانی", callback_data="chatlimit_refresh")])
    return InlineKeyboardMarkup(rows)


# ---------------- v1.8 admin access management keyboards ----------------
ADMIN_PERMISSION_LABELS = {
    "stats": "📊 آمار کلی",
    "vip": "👥 مدیریت VIP و پلن‌ها",
    "payments": "💳 پرداخت و رسیدها",
    "users": "👤 مدیریت کاربران",
    "chats": "💬 مشاهده چت‌ها",
    "profiles": "🖼 بررسی پروفایل‌ها و عکس‌ها",
    "reports": "⚠️ گزارش‌ها",
    "required_join": "🔗 عضویت اجباری",
    "discounts": "🎟 کد تخفیف",
    "crm": "🧩 CRM و اتوماسیون",
    "tickets": "🎫 تیکت‌ها",
    "broadcast": "📢 پیام همگانی",
    "export": "📦 خروجی دیتابیس",
    "admins": "🧑‍💼 مدیریت ادمین‌ها",
    "chat_limits": "🛡 محدودیت چت",
    "panels": "🧱 مدیریت پنل‌ها",
}


def admin_access_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ افزودن ادمین", callback_data="admin_access_add")],
            [InlineKeyboardButton("📋 لیست ادمین‌ها", callback_data="admin_access_list")],
            [InlineKeyboardButton("📝 آخرین تغییرات دسترسی", callback_data="admin_access_logs")],
        ]
    )


def admin_access_list_keyboard(admins) -> InlineKeyboardMarkup:
    rows = []
    for a in admins[:50]:
        badge = "👑" if a.get("is_owner") else "🛡" if a.get("is_admin") else "کاربر"
        name = a.get("first_name") or a.get("username") or a.get("tg_id")
        rows.append([InlineKeyboardButton(f"{badge} {name} | {a.get('tg_id')}", callback_data=f"admin_access_view:{a.get('tg_id')}")])
    rows.append([InlineKeyboardButton("➕ افزودن ادمین", callback_data="admin_access_add")])
    return InlineKeyboardMarkup(rows)


def admin_access_detail_keyboard(admin_id: int, permissions: set[str] | list[str], is_owner: bool = False) -> InlineKeyboardMarkup:
    perms = set(permissions or [])
    rows = []
    if not is_owner:
        rows.append([
            InlineKeyboardButton("✅ دادن همه دسترسی‌ها", callback_data=f"admin_access_all:{admin_id}:grant"),
            InlineKeyboardButton("⛔ گرفتن همه دسترسی‌ها", callback_data=f"admin_access_all:{admin_id}:revoke"),
        ])
        for key, label in ADMIN_PERMISSION_LABELS.items():
            status = "✅" if key in perms else "⛔"
            rows.append([InlineKeyboardButton(f"{status} {label}", callback_data=f"admin_access_toggle:{admin_id}:{key}")])
        rows.append([InlineKeyboardButton("🗑 حذف از ادمین‌ها", callback_data=f"admin_access_remove:{admin_id}")])
    rows.append([InlineKeyboardButton("📋 برگشت به لیست ادمین‌ها", callback_data="admin_access_list")])
    return InlineKeyboardMarkup(rows)


def admin_panel_settings_keyboard(panel_settings: dict[str, bool] | list[dict]) -> InlineKeyboardMarkup:
    if isinstance(panel_settings, dict):
        enabled_map = {str(k): bool(v) for k, v in panel_settings.items()}
    else:
        enabled_map = {str(r["panel_key"]): bool(r["is_enabled"]) for r in panel_settings}
    rows = []
    for key, label in ADMIN_PERMISSION_LABELS.items():
        if key == "panels":
            continue
        status = "✅ فعال" if enabled_map.get(key, True) else "⛔ غیرفعال"
        rows.append([InlineKeyboardButton(f"{status} | {label}", callback_data=f"panel_toggle:{key}")])
    rows.append([InlineKeyboardButton("🔄 بروزرسانی لیست", callback_data="panel_refresh")])
    return InlineKeyboardMarkup(rows)


def miniapp_button(url: str, lang: str = "fa") -> InlineKeyboardMarkup:
    if lang == "both":
        label = "✨ باز کردن دوستینو / Open Dostino"
    else:
        label = "✨ Open Mini App" if lang == "en" else "✨ باز کردن مینی‌اپ"
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, web_app=WebAppInfo(url=url))]])

def admin_ticket_filters_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("همه", callback_data="admin_ticket_filter:all"), InlineKeyboardButton("باز", callback_data="admin_ticket_filter:open")],
        [InlineKeyboardButton("در حال بررسی", callback_data="admin_ticket_filter:reviewing"), InlineKeyboardButton("منتظر کاربر", callback_data="admin_ticket_filter:waiting_user")],
        [InlineKeyboardButton("فوری", callback_data="admin_ticket_filter_priority:urgent"), InlineKeyboardButton("تیکت‌های من", callback_data="admin_ticket_filter:mine")],
        [InlineKeyboardButton("بدون مسئول", callback_data="admin_ticket_filter:unassigned"), InlineKeyboardButton("بسته", callback_data="admin_ticket_filter:closed")],
        [InlineKeyboardButton("🔎 جستجوی تیکت", callback_data="admin_ticket_search"), InlineKeyboardButton("⚙️ دسته‌بندی‌ها", callback_data="admin_ticket_categories")],
    ])

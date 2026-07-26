from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Dostino intentionally keeps the first contact inside the moderated Mini App.
# Detection therefore handles common obfuscation techniques, Persian/Arabic digits,
# zero-width characters, spaced domains/protocols, and written-out email separators.
ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

TELEGRAM_HANDLE_RE = re.compile(r"(?i)(?<![a-z0-9_@])@[a-z0-9_]{4,32}\b")
TELEGRAM_LINK_RE = re.compile(
    r"(?i)(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/[a-z0-9_+\-]{3,64}\b|"
    r"tg://(?:resolve|user|openmessage)[^\s]*"
)
GENERIC_URL_RE = re.compile(
    r"(?i)(?:https?://|www\.)\S+|"
    r"\b[a-z0-9][a-z0-9\-]{1,62}\.(?:com|net|org|io|ir|me|app|co|de|uk|info|xyz|site|online|shop|link|cc|tv)(?:/\S*)?"
)
EMAIL_RE = re.compile(r"(?i)\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().\-]{7,}\d)(?!\d)")
SOCIAL_HANDLE_RE = re.compile(
    r"(?i)\b(?:instagram|insta|whatsapp|واتساپ|اینستا|تلگرام|telegram|snapchat|discord|signal)\s*[:：\-]?\s*[a-z0-9_@.+\-]{3,}"
)
CONTACT_WORD_RE = re.compile(
    r"(?i)(ایدی|آیدی|شناسه|تلگرامم|telegram|whatsapp|واتساپ|شماره|number|phone|contact|پیوی|دایرکت|اینستا|instagram|واتس)"
)

# Raw obfuscation patterns are checked before canonicalization.
SPACED_PROTOCOL_RE = re.compile(
    r"(?i)(?:h\s*t\s*t\s*p\s*s?|t\s*g)\s*:\s*/\s*/\s*[a-z0-9]"
)
SPACED_DOMAIN_RE = re.compile(
    r"(?i)\b[a-z0-9](?:[a-z0-9\-]|\s){1,80}\s*(?:\.|\[\s*dot\s*\]|\(\s*dot\s*\)|\s+dot\s+)\s*"
    r"(?:com|net|org|io|ir|me|app|co|de|uk|info|xyz|site|online|shop|link|cc|tv)\b"
)
OBFUSCATED_EMAIL_RE = re.compile(
    r"(?i)\b[a-z0-9._%+\-]{1,64}\s*(?:@|\[\s*at\s*\]|\(\s*at\s*\)|\s+at\s+)\s*"
    r"[a-z0-9.\-]{1,120}\s*(?:\.|\[\s*dot\s*\]|\(\s*dot\s*\)|\s+dot\s+)\s*[a-z]{2,}\b"
)
SPACED_TELEGRAM_RE = re.compile(
    r"(?i)(?:t\s*\.\s*me|telegram\s*\.\s*me|telegram\s*\.\s*dog)\s*/\s*[a-z0-9_+\-]{3,64}"
)


@dataclass(frozen=True)
class ContactDetection:
    has_contact: bool
    reason: str = ""


def _canonicalize_separators(value: str) -> str:
    # Convert common written separators to their literal form. This is only for
    # detection and is never shown back to the user.
    value = re.sub(r"(?i)\[\s*at\s*\]|\(\s*at\s*\)", "@", value)
    value = re.sub(r"(?i)\[\s*dot\s*\]|\(\s*dot\s*\)", ".", value)
    value = re.sub(r"(?i)(?<=[a-z0-9._%+\-])\s+at\s+(?=[a-z0-9])", "@", value)
    value = re.sub(r"(?i)(?<=[a-z0-9])\s+dot\s+(?=[a-z])", ".", value)
    # Remove whitespace around URL/email punctuation and inside common protocols.
    value = re.sub(r"\s*([@./:_\-])\s*", r"\1", value)
    value = re.sub(r"(?i)h\s*t\s*t\s*p\s*s?", lambda m: re.sub(r"\s+", "", m.group(0)), value)
    value = re.sub(r"(?i)t\s*g(?=://)", "tg", value)
    return value


def normalize_for_detection(text: str | None) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = ZERO_WIDTH_RE.sub("", value).translate(PERSIAN_DIGITS)
    value = " ".join(value.split())
    return _canonicalize_separators(value)


def detect_contact_info(text: str | None) -> ContactDetection:
    raw = unicodedata.normalize("NFKC", str(text or ""))
    raw = ZERO_WIDTH_RE.sub("", raw).translate(PERSIAN_DIGITS)
    if not raw.strip():
        return ContactDetection(False)

    raw_checks = (
        (SPACED_PROTOCOL_RE, "obfuscated_protocol"),
        (SPACED_TELEGRAM_RE, "obfuscated_telegram_link"),
        (OBFUSCATED_EMAIL_RE, "obfuscated_email"),
        (SPACED_DOMAIN_RE, "obfuscated_domain"),
    )
    for pattern, reason in raw_checks:
        if pattern.search(raw):
            return ContactDetection(True, reason)

    normalized = normalize_for_detection(raw)
    checks = (
        (TELEGRAM_LINK_RE, "telegram_link"),
        (GENERIC_URL_RE, "external_link"),
        (EMAIL_RE, "email"),
        (TELEGRAM_HANDLE_RE, "telegram_handle"),
        (PHONE_RE, "phone"),
        (SOCIAL_HANDLE_RE, "social_handle"),
    )
    for pattern, reason in checks:
        if pattern.search(normalized):
            return ContactDetection(True, reason)

    # Contact keywords combined with a long numeric/handle-like token are blocked too.
    if CONTACT_WORD_RE.search(normalized) and (
        "@" in normalized
        or re.search(r"\d[\d\s._\-]{4,}\d", normalized)
        or re.search(r"[a-z0-9_]{5,}", normalized, re.I)
    ):
        return ContactDetection(True, "contact_phrase")
    return ContactDetection(False)


def strip_disallowed_contact(text: str | None, language: str = "fa") -> tuple[str, bool]:
    """Remove links/contact tokens while preserving the rest of a message.

    The returned text is normalized and safe to store/display. Detection occurs
    before substitution so obfuscated forms cannot bypass the filter.
    """
    original = str(text or "")
    replacement = "[REMOVED]" if str(language).lower().startswith("en") else "[حذف شد]"
    contact_replacement = "[CONTACT REMOVED]" if str(language).lower().startswith("en") else "[اطلاعات تماس حذف شد]"
    detection = detect_contact_info(original)
    value = normalize_for_detection(original)
    changed = detection.has_contact

    for pattern in (TELEGRAM_LINK_RE, GENERIC_URL_RE, EMAIL_RE, TELEGRAM_HANDLE_RE, PHONE_RE, SOCIAL_HANDLE_RE):
        value, count = pattern.subn(replacement, value)
        changed = changed or bool(count)

    # If an obfuscated token was detected but canonical substitution did not find
    # it cleanly, remove the suspicious token/line conservatively.
    if detection.has_contact:
        value = re.sub(
            r"(?i)\S*(?:https?|www|t\.me|telegram|tg://|@|\.(?:com|net|org|io|ir|me|app|co|de|uk|info|xyz|site|online|shop|link|cc|tv))\S*",
            replacement,
            value,
        )
        if CONTACT_WORD_RE.search(value):
            value = CONTACT_WORD_RE.sub(contact_replacement, value)
            value = re.sub(r"[@\d][@\d\s._\-]{4,}", replacement, value)

    value = " ".join(value.split()).strip()
    return value, changed


def normalize_contact_value(contact_type: str, raw_value: str) -> str:
    """Legacy helper retained for database compatibility; public exchange is disabled."""
    value = raw_value.strip()
    if contact_type == "telegram_id":
        if value.startswith(("https://t.me/", "http://t.me/", "t.me/")):
            value = value.rsplit("/", 1)[-1]
        if not value.startswith("@"):
            value = "@" + value
        if not re.fullmatch(r"@[a-zA-Z0-9_]{5,32}", value):
            raise ValueError("آیدی تلگرام معتبر نیست.")
        return value
    if contact_type == "phone":
        cleaned = re.sub(r"[\s().\-]", "", value).translate(PERSIAN_DIGITS)
        if not re.fullmatch(r"\+?\d{8,15}", cleaned):
            raise ValueError("شماره معتبر نیست.")
        return cleaned
    raise ValueError("نوع اطلاعات تماس نامعتبر است.")

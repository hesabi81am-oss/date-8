# گزارش جامع اصلاحات DOSTINO v3.5.1

## تمرکز نسخه

نسخه ۳.۵.۱ ادامه نسخه ۳.۵ است و به‌صورت اختصاصی روی صحت، دوام و بازیابی دیتابیس کار می‌کند.

## تغییرات اصلی

### Migration و هویت دیتابیس

- ارتقا Schema از 35 به 36
- Migration کاملاً اتمیک با `BEGIN IMMEDIATE`
- Rollback کامل در صورت شکست هر مرحله
- ثبت Migration در `schema_migrations`
- افزودن Application ID اختصاصی `DSTN`
- توقف امن در صورت مشاهده Schema جدیدتر از کد

### یکپارچگی داده

- Trigger برای جلوگیری از Self Like، Self Skip، Self Block، Self Super Like و Self Match
- کنترل اینکه اعضای Chat با Match یکسان باشند
- جلوگیری از ارسال پیام توسط فرد خارج از Chat
- جلوگیری از Reply به پیام Chat دیگر
- کنترل Reaction، Read State و Chat Settings برای اعضای واقعی گفتگو
- کنترل Report متصل به Chat و Ticket متصل به رسید همان کاربر
- Health Check برای روابط ناسازگار و رکوردهای قدیمی

### حذف حساب و Export

- رفع خطای Export هنگام وجود Reaction
- بازنویسی Export با Joinهای امن و بدون محدودیت تعداد Placeholder
- حذف نهایی حساب به شکل Anonymization قابل Audit
- حفظ Purchase Ledger و رسید مالی بدون نگهداری فایل رسید یا یادداشت شخصی
- جلوگیری از بازیابی یا زنده‌کردن دوباره حساب Purged

### بکاپ و بازیابی

- ساخت بکاپ از API داخلی SQLite و دربرگرفتن WAL
- انتشار اتمیک بکاپ فقط پس از Integrity Check
- SHA-256 Sidecar اجباری برای بکاپ جدید
- HMAC اختیاری با `BACKUP_HMAC_SECRET`
- شناسایی دستکاری فایل بکاپ
- Verify و Restore Drill برای Schema 35 و 36
- ابزارهای `schema_status.py`، `verify_backup.py`، `restore_backup.py` و `restore_drill.py`

### پایداری همزمانی

- اصلاح دیتابیس حافظه‌ای با Shared URI و Anchor Connection
- `synchronous=FULL` به‌صورت پیش‌فرض
- WAL Autocheckpoint و محدودیت Journal
- تست ۱۲۰ Write همزمان با حفظ تمام رکوردها

## نتیجه نهایی

- ۷۶ تست موفق
- Coverage کل ۴۶.۶۳٪
- Coverage دیتابیس حدود ۶۴٪
- Migration واقعی نسخه 35 به 36 با حفظ User/Profile موفق
- Backup، Verify، Restore و Restore Drill واقعی موفق
- Integrity، Foreign Key و تمام Invariantها سالم

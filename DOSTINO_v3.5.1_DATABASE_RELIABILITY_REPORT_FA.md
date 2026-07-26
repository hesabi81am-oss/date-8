# گزارش نهایی پایداری دیتابیس DOSTINO v3.5.1

## نتیجه

دیتابیس نسخه ۳.۵ به‌صورت مستقیم بررسی و به Schema 36 ارتقا داده شد. ایرادهای کشف‌شده در Export، Purge حساب، Migration، بکاپ و دیتابیس حافظه‌ای اصلاح شدند.

## نقص‌های واقعی پیدا و اصلاح‌شده

1. Export اطلاعات کاربر در صورت وجود Reaction به‌علت مرتب‌سازی روی ستون ناموجود `id` شکست می‌خورد.
2. حذف نهایی حساب دارای سابقه خرید به‌علت Foreign Keyهای مالی Rollback می‌شد.
3. دیتابیس `:memory:` با هر اتصال جدید داده را از دست می‌داد.
4. اجرای `executescript` می‌توانست Migration را در میانه کار Commit کند.
5. بکاپ فاقد هویت اختصاصی دیتابیس و دفتر ثبت Migration بود.
6. Restore بکاپ قدیمی مسیر کنترل‌شده Migration نداشت.
7. چند رابطه حساس فقط در کد بررسی می‌شدند و دیتابیس از آن‌ها دفاع نمی‌کرد.

## نتیجه آزمون عملی

- Schema 36 و Application ID صحیح
- Migration از Schema 35 با حفظ کاربر، پروفایل و تصویر موفق
- Integrity Check: `ok`
- Foreign Key Check: بدون خطا
- ۹ کنترل invariant: بدون خطا
- ۱۲۰ Write همزمان: تمام ۱۲۰ رکورد ثبت شد
- ساخت بکاپ واقعی: موفق
- Verify SHA-256/HMAC: موفق
- Restore واقعی به فایل جدید: موفق
- تعداد User، Message و Reaction قبل و بعد از Restore برابر
- تشخیص دستکاری بکاپ: موفق
- ۷۶ تست از ۷۶ تست موفق

## توصیه استقرار

- `DB_PATH` روی Railway Volume مانند `/data/dostino.sqlite3` قرار گیرد.
- `DATABASE_SYNCHRONOUS=FULL` حفظ شود.
- برای بکاپ معتبر `BACKUP_HMAC_SECRET` تنظیم شود.
- بکاپ خارج از همان Volume با S3 یا Remote Adapter فعال شود.
- پیش از هر Deploy بزرگ، `python scripts/schema_status.py /data/dostino.sqlite3` و Restore Drill اجرا شود.

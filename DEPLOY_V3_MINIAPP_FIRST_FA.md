# راهنمای استقرار DOSTINO v3.5.4 روی Railway

## ۱. آماده‌سازی

- محتویات ZIP را مستقیماً در ریشه Repository قرار دهید؛ پوشه اضافه نسازید.
- وجود `Dockerfile`، `requirements.txt` و `start.py` را در صفحه اصلی GitHub کنترل کنید.
- Build دیگر به فایل `requirements.lock.txt` وابسته نیست؛ بااین‌حال فایل Lock برای ممیزی داخل بسته حفظ شده است.
- یک Railway Service از همان Repository بسازید.
- یک Volume پایدار را روی `/data` Mount کنید. EntryPoint قبل از اجرای برنامه دسترسی نوشتن را آزمایش می‌کند و در صورت خطا پیام واضح در Deploy Log می‌دهد.

## ۲. Variables ضروری

```env
APP_ENV=production
BOT_TOKEN=توکن_ربات
ADMIN_IDS=آیدی_عددی_ادمین_اصلی
DB_PATH=/data/dostino.sqlite3
BACKUP_DIR=/data/backups
MINIAPP_ENABLED=true
MINIAPP_ONLY_USERS=true
MINIAPP_URL=https://YOUR-SERVICE.up.railway.app
MINIAPP_DEV_MODE=false
MINIAPP_DEV_AUTO_APPROVE=false
PROFILE_APPROVAL_REQUIRED=true
IMAGE_OCR_ENABLED=true
IMAGE_SCAN_FAIL_CLOSED=true
IMAGE_OCR_LANGUAGES=eng+fas
DOSTINO_PUBLIC_ID_SECRET=یک_رشته_تصادفی_ثابت_و_طولانی
```

برای امنیت بیشتر یک مقدار ثابت نیز وارد کنید:

```env
DOSTINO_SESSION_SECRET=یک_رشته_تصادفی_جداگانه
BACKUP_HMAC_SECRET=یک_رشته_تصادفی_جداگانه
```

## ۳. OCR فارسی

سرور باید زبان `fas` تسرکت را داشته باشد. پس از Deploy، نصب زبان‌ها را در لاگ Startup بررسی کنید. اگر `fas.traineddata` وجود نداشته باشد، تشخیص متن فارسی کامل نیست؛ Fail-Closed همچنان خرابی کامل OCR را مسدود می‌کند.

## ۴. چند Replica

قبل از افزایش Replica:

```env
REDIS_URL=redis://...
```

Presence، Ticket و Pub/Sub با Redis هماهنگ می‌شوند. دیتابیس نسخه ۳.۵ همچنان SQLite است؛ تا زمان مهاجرت PostgreSQL فقط یک Writer Replica توصیه می‌شود.

## ۵. بکاپ خارج از Volume

یکی از این دو مسیر را فعال کنید:

```env
BACKUP_REMOTE_DIR=/mounted/remote/path
```

یا:

```env
BACKUP_S3_BUCKET=...
BACKUP_S3_PREFIX=dostino/backups
BACKUP_S3_ENDPOINT=...
BACKUP_S3_REGION=auto
```

## ۶. BotFather

- دامنه Mini App را روی دامنه HTTPS Railway ثبت کنید.
- Menu Button ربات را روی همان `MINIAPP_URL` تنظیم کنید.
- کاربر پس از `/start` فقط Launcher مینی‌اپ را می‌بیند.

## ۷. Healthcheck

در نسخه ۳.۵.۴، مسیرهای `/health`، `/healthz`، `/api/health` و `/api/healthz` همگی Liveness سریع هستند. تنظیم Railway همچنان باید `/api/health` باشد.

Railway Healthcheck باید روی مسیر سریع زیر باشد:

```text
/api/health
```

مسیر `/api/health` فقط زنده‌بودن سرویس را بررسی می‌کند و به Telegram، OCR، بکاپ یا اسکن کامل دیتابیس وابسته نیست. مسیر `/api/ready` برای بررسی آماده‌بودن دیتابیس و سرویس‌های داخلی است.

پس از استقرار این مسیرها را بررسی کنید:

- `/api/health`
- `/api/ready`
- `/api/bootstrap` فقط از داخل Telegram Mini App

## ۸. کنترل قبل از انتشار

```bash
python scripts/release_gate.py
python scripts/schema_status.py /data/dostino.sqlite3
```

بعد از اولین بکاپ:

```bash
python scripts/restore_drill.py /data/backups/BACKUP.sqlite3
```

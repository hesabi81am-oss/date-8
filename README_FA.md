# DOSTINO v3.5.4 — Core Correctness, Chat Security & Database Hardening

دوستینو یک ربات تلگرام و Telegram Mini App فارسی/انگلیسی برای ساخت پروفایل، کشف کاربران، لایک و مچ، چت آنلاین، فروشگاه، پشتیبانی و نظارت مدیریتی است. در حالت `MINIAPP_ONLY_USERS=true` کاربر پس از `/start` فقط وارد مینی‌اپ می‌شود و پنل ادمین تلگرام حفظ می‌شود.

## مهم‌ترین اصلاحات نسخه ۳.۵

- تأیید رسید یک‌بارمصرف و اتمیک، Ledger خرید و جلوگیری از استفاده تکراری هش تراکنش
- تفکیک کامل Boost از VIP
- سهمیه اتمیک پیام، عکس، Like و Super Like و جلوگیری از درخواست‌های همزمان و تکراری
- `client_message_id` برای Idempotency پیام و Reply واقعی در HTTP و WebSocket
- Reply، Reaction، Archive، Mute، Search و Unmatch داخل رابط چت
- وضعیت Delivered، Seen، Typing، Presence و Ticket یک‌بارمصرف WebSocket
- سقف Payload وب‌سوکت و Rate Limit ساخت Ticket
- Redis اختیاری برای Presence، Ticket و Pub/Sub در چند Replica
- اسکن Fail-Closed عکس، QR، OCR و اطلاعات تماس؛ حذف EXIF/GPS و Re-encode امن
- نمونه‌برداری و بررسی فریم‌های ویدیوی معرفی؛ معرفی صوتی/ویدیویی همچنان در صف بررسی ادمین
- نشست HMAC کوتاه‌عمر و متصل به مرورگر پس از اعتبارسنجی Telegram initData
- خروجی داده کاربر، حذف نرم ۳۰روزه و بازیابی حساب
- SQLite WAL با اتصال‌های کوتاه‌عمر، تراکنش‌های `BEGIN IMMEDIATE` و Queryهای مانیتورینگ بهینه
- بکاپ اتمیک با Integrity Check، SHA-256، HMAC اختیاری و ارسال اختیاری به S3 یا مسیر دوردست
- ابزار Verify، Restore، Restore Drill و Schema Status
- مانیتورینگ Read-Only چت ادمین بدون Seen و با دریافت فقط پیام‌های جدید
- رابط و خطاهای API فارسی/انگلیسی با RTL/LTR کامل
- Release Gate شامل تست، Coverage، کامپایل، JavaScript Syntax، Quality Audit و Manifest

## اجرای محلی

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
cp .env.example .env
python start.py
```

برای تست توسعه، فقط روی دستگاه محلی:

```env
APP_ENV=development
MINIAPP_DEV_MODE=true
MINIAPP_DEV_USER_ID=123456789
```

`MINIAPP_DEV_MODE=true` در Production و Railway عمداً باعث توقف برنامه می‌شود.

## Railway

این بسته دارای `Dockerfile` و `nixpacks.toml` است. مسیر نصب اصلی `requirements.txt` است و Build به وجود `requirements.lock.txt` وابسته نیست.

1. فایل ZIP را استخراج و محتویات را در Repository قرار دهید.
2. یک Volume پایدار روی `/data` متصل کنید.
3. Variables ضروری را از `.env.example` وارد کنید.
4. `MINIAPP_URL` را روی دامنه HTTPS سرویس Railway قرار دهید.
5. Healthcheck Railway باید `/api/health` باشد؛ `/api/ready` فقط برای بررسی آمادگی داخلی استفاده شود.
6. نسخه ۳.۵.۴ مسیر Volume را قبل از اجرای SQLite می‌سازد و نوشتن روی `/data` را آزمایش می‌کند؛ بنابراین به `RAILWAY_RUN_UID` وابسته نیست.
6. در BotFather، دامنه Mini App و Menu Button را روی همان URL تنظیم کنید.

متغیرهای ضروری:

```env
APP_ENV=production
BOT_TOKEN=...
ADMIN_IDS=...
DB_PATH=/data/dostino.sqlite3
BACKUP_DIR=/data/backups
MINIAPP_URL=https://your-service.up.railway.app
MINIAPP_DEV_MODE=false
PROFILE_APPROVAL_REQUIRED=true
IMAGE_OCR_ENABLED=true
IMAGE_SCAN_FAIL_CLOSED=true
DOSTINO_PUBLIC_ID_SECRET=LONG_RANDOM_SECRET
```

برای چند Replica، `REDIS_URL` الزامی است. خود دیتابیس این نسخه همچنان SQLite است؛ برای ترافیک بسیار بالا مهاجرت کامل به PostgreSQL توصیه می‌شود.

## امنیت رسانه

- عکس پاک پس از Decode، Scan و Re-encode به JPEG ذخیره می‌شود.
- عکس دارای QR، URL، ایمیل، شماره یا Handle رد می‌شود.
- اگر اسکن OCR در حالت Fail-Closed انجام نشود، رسانه رد می‌شود.
- `IMAGE_OCR_LANGUAGES=eng+fas` تنظیم شده است؛ برای OCR واقعی فارسی باید `fas.traineddata` روی سرور نصب باشد.
- ویدیو با نمونه‌برداری حداکثر ۱۰ فریم بررسی می‌شود؛ صوت به‌صورت خودکار Speech-to-Text نمی‌شود و بررسی انسانی لازم است.

## پایداری دیتابیس

این نسخه از Schema 36، شناسه اختصاصی دیتابیس دوستینو، Migration اتمیک، کنترل یکپارچگی داخلی، حالت `FULL` برای دوام نوشتن‌ها، امضای HMAC بکاپ و ناشناس‌سازی امن حساب‌های حذف‌شده استفاده می‌کند.

## بکاپ و بازیابی

```bash
python scripts/verify_backup.py /data/backups/dostino_backup_....sqlite3
python scripts/restore_drill.py /data/backups/dostino_backup_....sqlite3
python scripts/schema_status.py /data/dostino.sqlite3
python scripts/restore_backup.py BACKUP.sqlite3 --target /data/dostino.sqlite3 --yes
```

برای نسخه خارج از Railway Volume یکی از این روش‌ها را تنظیم کنید:

```env
BACKUP_REMOTE_DIR=/mounted/remote/path
# یا
BACKUP_S3_BUCKET=...
BACKUP_S3_PREFIX=dostino/backups
BACKUP_S3_ENDPOINT=...
BACKUP_S3_REGION=auto
```

## تست و کنترل کیفیت

```bash
python scripts/release_gate.py
```

ابزارهای Ruff، MyPy و Bandit در `requirements-dev.txt` و تنظیمات پروژه قرار دارند. Release Gate در صورت نصب آن‌ها را اجرا می‌کند؛ با `STRICT_QUALITY_TOOLS=true` نبود هرکدام باعث شکست Release می‌شود.

## محدودیت‌های شفاف

- پرداخت واقعی و اتصال درگاه بانکی خودکار نیست؛ رسید دستی هنوز وجود دارد.
- رسانه کاربر عمدتاً با Telegram `file_id` نگه‌داری می‌شود و Object Storage مستقل کامل نشده است.
- دیتابیس Production این نسخه SQLite است، نه PostgreSQL.
- OCR فارسی به نصب زبان فارسی Tesseract روی سرور وابسته است.
- گفتار فایل صوتی به‌صورت خودکار تحلیل نمی‌شود.
- پنل کاربر و خطاهای اصلی دو‌زبانه‌اند؛ بخشی از پنل قدیمی ادمین تلگرام همچنان فارسی است.
- تست واقعی Telegram Bot API، Redis، S3 و Railway به Credential و محیط Production نیاز دارد.

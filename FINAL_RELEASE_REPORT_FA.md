# گزارش نهایی Release — DOSTINO v3.5.4

## هدف نسخه

این نسخه خطای `Network > Healthcheck failure` در Railway را ریشه‌ای اصلاح می‌کند. سرویس HTTP دیگر برای پاسخ‌دادن به Healthcheck منتظر اتصال Telegram، بررسی OCR، بکاپ اولیه یا اسکن کامل SQLite نمی‌ماند.

## اصلاحات استقرار

- Healthcheck Railway از `/api/ready` به `/api/health` تغییر کرد.
- Healthcheck سریع و مستقل از Telegram، OCR، بکاپ و Queryهای دیتابیس شد.
- شروع Telegram Bot به Supervisor پس‌زمینه منتقل شد.
- خطای موقت شبکه، توکن، Conflict در Rolling Deploy یا قطعی Telegram دیگر Mini App را Offline نمی‌کند.
- Polling با Backoff خودکار ۳ تا ۶۰ ثانیه دوباره تلاش می‌کند.
- راه‌اندازی سنگین دیتابیس و OCR پس از شروع ASGI انجام می‌شود؛ APIهای اصلی تا آماده‌شدن با 503 کنترل‌شده پاسخ می‌دهند.
- Frontend هنگام 503 راه‌اندازی به‌صورت خودکار Retry می‌کند.
- بکاپ Startup غیرمسدودکننده شد و شکست آن باعث Down شدن سرویس نمی‌شود.
- WebSocket تا آماده‌شدن هسته با کد 1013 بسته می‌شود.
- Dockerfile دارای HEALTHCHECK داخلی شد.
- `railway.json` به‌طور صریح Dockerfile Builder، پورت پویا و Timeout 300 ثانیه دارد.
- Uvicorn با یک Worker اجرا می‌شود تا SQLite، Polling و اتصال‌های WebSocket ناسازگار نشوند.

## نتیجه آزمون

- ۸۶ تست از ۸۶ تست موفق
- Coverage کل: 47.11٪
- Compile تمام فایل‌های Python: موفق
- JavaScript syntax check: موفق
- Quality Audit: موفق
- Release Gate: موفق
- اجرای Production-like با OCR فارسی/انگلیسی و بکاپ Startup: موفق
- `/api/health` در حدود ۰.۵ ثانیه پاسخ داد
- `/api/ready` پس از آماده‌شدن دیتابیس پاسخ 200 داد
- شبیه‌سازی شکست مداوم Telegram: Healthcheck و Mini App همچنان سالم ماندند
- SQLite Schema 36، WAL، Integrity و بکاپ امضاشده حفظ شدند

## مسیرهای سلامت

- `/api/health`: Liveness سریع برای Railway
- `/api/ready`: Readiness دیتابیس، OCR، بکاپ و وضعیت Telegram

## نکته استقرار

فایل‌های داخل ZIP باید مستقیماً در ریشه GitHub قرار بگیرند. در Railway یک Volume روی `/data` متصل شود و Healthcheck دستی نیز روی `/api/health` تنظیم شود.

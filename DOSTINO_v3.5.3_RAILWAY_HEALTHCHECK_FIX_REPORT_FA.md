# گزارش اصلاح Healthcheck Railway — DOSTINO v3.5.4

## خطای مشاهده‌شده

Build و Deploy کامل می‌شدند، اما مرحله `Network > Healthcheck` پس از حدود ۹۰ ثانیه شکست می‌خورد. علت اصلی این بود که FastAPI پیش از بازکردن پورت منتظر این عملیات می‌ماند:

1. Full Health Check دیتابیس
2. اعتبارسنجی OCR فارسی و انگلیسی
3. بکاپ هنگام شروع
4. اتصال و Polling تلگرام

هر تأخیر شبکه، Conflict بین Replica قدیمی و جدید یا پاسخ‌ندادن Telegram باعث می‌شد Railway هیچ پاسخ HTTP دریافت نکند.

## اصلاح ریشه‌ای

- ASGI بلافاصله بالا می‌آید و `/api/health` پاسخ می‌دهد.
- آماده‌سازی دیتابیس در Task پس‌زمینه انجام می‌شود.
- تا آماده‌شدن هسته، APIهای حساس 503 با کد `service_starting` می‌دهند.
- Frontend این وضعیت را تشخیص می‌دهد و خودکار Retry می‌کند.
- Telegram Polling مستقل است و با Backoff خودکار Retry می‌شود.
- شکست Telegram باعث Fail شدن Healthcheck نمی‌شود.
- شکست واقعی دیتابیس وضعیت Startup را `failed` می‌کند و `/api/health` به 503 تغییر می‌کند تا Railway سرویس را Restart کند.
- Startup Backup و OCR مانع بازشدن پورت نیستند.

## خطاهای احتمالی دیگری که بسته شدند

- Healthcheck سنگین روی `/api/ready`
- Fail شدن Deploy هنگام Rolling Deployment و Conflict Polling
- Down شدن کل Mini App به‌علت اختلال Telegram
- بازشدن WebSocket پیش از آماده‌شدن Database/Realtime
- نمایش خطای دائمی Frontend هنگام Startup چندثانیه‌ای
- عدم Retry خودکار Bot پس از توقف Updater
- Worker چندگانه ناسازگار با SQLite و In-memory WebSocket
- نبود Docker HEALTHCHECK داخلی

## آزمون‌های نهایی

- ۸۶ تست موفق
- تست Liveness مستقل از دیتابیس
- تست 503 کنترل‌شده برای APIهای اصلی در Startup
- تست Fail شدن Liveness در Startup Failure واقعی
- تست Retry خودکار Frontend
- تست Production-like واقعی با Backup و OCR
- تست شبیه‌سازی شکست Telegram بدون Offline شدن HTTP

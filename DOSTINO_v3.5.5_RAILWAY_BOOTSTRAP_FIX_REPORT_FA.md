# گزارش اصلاح Railway — DOSTINO v3.5.5

## مشکل

صفحه Railway فقط `Healthcheck failure` را نشان می‌داد. این پیام علت اصلی نیست؛ اگر برنامه پیش از بازکردن پورت در مرحله Import، تنظیمات، دیتابیس یا ماژول Telegram متوقف شود، Railway فقط شکست شبکه را نمایش می‌دهد.

## اصلاح ریشه‌ای

- یک ASGI Bootstrap سبک پیش از واردکردن کل ربات اجرا می‌شود.
- پورت Railway بلافاصله روی `0.0.0.0:$PORT` باز می‌شود.
- مسیر `/health` مستقل از دیتابیس، OCR و Telegram همیشه پاسخ 200 می‌دهد.
- برنامه اصلی در پس‌زمینه Import و Start می‌شود.
- خطای واقعی برنامه بدون نمایش توکن در `/api/bootstrap-status` قابل مشاهده است.
- Start Command از طریق `railway.json` روی `python /app/start.py` قفل شده است.
- Config as Code مسیر Healthcheck را روی `/health` و Timeout را روی 600 ثانیه قرار می‌دهد.
- Python پایه از 3.13 به 3.12 تغییر کرد تا سازگاری Wheelها پایدارتر باشد.
- Docker Build پس از نصب وابستگی‌ها Import واقعی `telegram`, `fastapi`, `uvicorn`, `Pillow`, `OpenCV`, `NumPy` و `pytesseract` را بررسی می‌کند؛ نبود وابستگی در Build متوقف می‌شود، نه در Healthcheck.
- اگر `/data` قابل نوشتن نباشد، سرویس بالا می‌آید و موقتاً روی `/app/data` یا `/tmp` اجرا می‌شود و این وضعیت در Health مشخص است.

## مسیرهای تشخیص

- `/health` — لایونس Railway، همیشه 200
- `/api/bootstrap-status` — وضعیت Import و خطای امن برنامه اصلی
- `/api/ready` — آمادگی واقعی دیتابیس و سرویس‌ها

## نکته

برای ماندگاری دیتابیس، Volume باید همچنان روی `/data` متصل باشد. حالت fallback فقط برای جلوگیری از شکست کامل Deploy است و جای Volume دائمی را نمی‌گیرد.

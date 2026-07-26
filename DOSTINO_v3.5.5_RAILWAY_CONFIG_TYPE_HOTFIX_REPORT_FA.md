# گزارش اصلاح Config Railway — DOSTINO v3.5.5

## خطای مشاهده‌شده

Railway در مرحله Snapshot Code فایل `railway.json` را رد می‌کرد:

```text
Failed to parse your service config.
Error: deploy.drainingSeconds: Expected number, received string
```

## اصلاح

- گزینه اختیاری `drainingSeconds` از `railway.json` حذف شد.
- سایر گزینه‌های عددی به‌صورت JSON Number باقی ماندند.
- تست رگرسیون اضافه شد تا `healthcheckTimeout`، `restartPolicyMaxRetries`، `overlapSeconds` و `drainingSeconds` هرگز به‌صورت String وارد Config نشوند.
- Build، Start Command و Healthcheck بدون تغییر باقی ماندند.

## Config نهایی

- Builder: Dockerfile
- Start command: `python /app/start.py`
- Healthcheck: `/health`
- Healthcheck timeout: `600`
- Restart policy: `ON_FAILURE`
- Max retries: `10`

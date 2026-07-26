# DOSTINO v3.5.4 — Core Correctness, Chat Security & Database Hardening

Dostino is a Persian/English Telegram bot and Mini App for profiles, discovery, Likes and Matches, realtime chat, store, support, and read-only administrative monitoring. With `MINIAPP_ONLY_USERS=true`, regular users receive only the Mini App launcher after `/start`, while the Telegram admin panel remains available.

## v3.5 highlights

- Atomic, exactly-once receipt approval, purchase ledger, and duplicate transaction-hash protection
- Correct Boost fulfillment, separated from VIP
- Atomic message/photo/Like/Super Like quotas and request idempotency
- Realtime Reply, Reaction, Archive, Mute, Search, Unmatch, Delivered, Seen, and Typing
- One-use WebSocket tickets, payload limits, and optional Redis Presence/Pub/Sub
- Fail-closed QR/OCR/contact scanning, EXIF/GPS removal, and safe JPEG re-encoding
- Sampled intro-video frame scanning and mandatory admin review for intro media
- Short-lived HMAC Mini App sessions bound to the browser after Telegram initData validation
- User data export, 30-day soft deletion, and account recovery
- Hardened SQLite WAL transactions, optimized monitoring queries, verified backups, and restore tools
- Full FA/EN Mini App interface and translated API errors with RTL/LTR switching
- Release Gate with tests, coverage, Python/JavaScript validation, quality audit, and source manifest

## Local run

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
cp .env.example .env
python start.py
```

Development bypasses must remain local only. Production rejects `MINIAPP_DEV_MODE=true`.

## Railway

Mount a persistent Volume at `/data`, configure the variables from `.env.example`, set `MINIAPP_URL` to the HTTPS Railway domain, and use `/api/health` as the Railway liveness healthcheck and `/api/ready` for internal readiness. Configure the same Mini App domain and Menu Button in BotFather.

For multiple replicas, configure `REDIS_URL`. This release still uses SQLite; a complete PostgreSQL migration is recommended before very high traffic.

## Media safety

Images are decoded, scanned, stripped of metadata, and re-encoded before storage. QR codes and detected URLs, handles, email addresses, and phone numbers are blocked. Persian OCR requires the Tesseract `fas.traineddata` package on the server. Video scanning samples frames; audio speech is not automatically transcribed and still requires human review.

## Database reliability

This release uses Schema 36, a Dostino SQLite application identifier, atomic migrations, startup invariant checks, FULL synchronous durability by default, signed backup sidecars when `BACKUP_HMAC_SECRET` is configured, and anonymized account purging that preserves financial audit rows.

## Backup tools

```bash
python scripts/verify_backup.py BACKUP.sqlite3
python scripts/restore_drill.py BACKUP.sqlite3
python scripts/schema_status.py /data/dostino.sqlite3
python scripts/restore_backup.py BACKUP.sqlite3 --target /data/dostino.sqlite3 --yes
```

Optional offsite backup supports a remote mounted directory or S3-compatible storage.

## Quality gate

```bash
python scripts/release_gate.py
```

Ruff, MyPy, and Bandit are declared as development dependencies. The gate runs them when installed; set `STRICT_QUALITY_TOOLS=true` to require them.

## Transparent limitations

- Payments remain manual-receipt based; no automatic bank gateway is included.
- User media primarily relies on Telegram `file_id`; a complete independent object store is not included.
- Production storage is hardened SQLite, not PostgreSQL.
- Persian OCR depends on the server-side Tesseract language pack.
- Audio speech-to-text moderation is not automatic.
- The Mini App and core user errors are bilingual; parts of the legacy Telegram admin panel remain Persian.
- Real Telegram, Railway, Redis, and S3 integration tests require production credentials.

from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn


def _safe_port() -> int:
    raw = os.getenv("PORT", "8080").strip()
    try:
        port = int(raw)
    except ValueError:
        port = 8080
    if not 1 <= port <= 65535:
        port = 8080
    os.environ["PORT"] = str(port)
    return port


def _prepare_storage() -> None:
    requested_db = Path(os.getenv("DB_PATH", "/data/dostino.sqlite3")).expanduser()
    requested_backup = Path(os.getenv("BACKUP_DIR", str(requested_db.parent / "backups"))).expanduser()
    try:
        requested_db.parent.mkdir(parents=True, exist_ok=True)
        requested_backup.mkdir(parents=True, exist_ok=True)
        probe = requested_db.parent / ".dostino-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except Exception as exc:
        fallback_root = Path("/app/data")
        try:
            fallback_root.mkdir(parents=True, exist_ok=True)
        except Exception:
            fallback_root = Path("/tmp/dostino-runtime")
            fallback_root.mkdir(parents=True, exist_ok=True)
        os.environ["DB_PATH"] = str(fallback_root / "dostino.sqlite3")
        os.environ["BACKUP_DIR"] = str(fallback_root / "backups")
        os.environ["DOSTINO_STORAGE_FALLBACK"] = "true"
        Path(os.environ["BACKUP_DIR"]).mkdir(parents=True, exist_ok=True)
        print(
            f"DOSTINO_STORAGE_WARNING requested={requested_db} error={type(exc).__name__} "
            f"fallback={os.environ['DB_PATH']}",
            flush=True,
        )


if __name__ == "__main__":
    _prepare_storage()
    port = _safe_port()
    log_level = os.getenv("LOG_LEVEL", "info").strip().lower()
    if log_level not in {"critical", "error", "warning", "info", "debug", "trace"}:
        log_level = "info"
    try:
        concurrency = max(32, min(2000, int(os.getenv("UVICORN_LIMIT_CONCURRENCY", "500"))))
    except ValueError:
        concurrency = 500
    logging.basicConfig(level=getattr(logging, log_level.upper(), logging.INFO))
    print(f"DOSTINO_BOOTSTRAP_LISTENING host=0.0.0.0 port={port}", flush=True)
    uvicorn.run(
        "railway_bootstrap:app",
        host="0.0.0.0",
        port=port,
        workers=1,
        proxy_headers=True,
        forwarded_allow_ips="*",
        access_log=True,
        log_level=log_level,
        ws_max_size=max(16384, int(os.getenv("WS_MAX_PAYLOAD_BYTES", "16384") or 16384)),
        limit_concurrency=concurrency,
        timeout_keep_alive=20,
        timeout_graceful_shutdown=30,
        lifespan="on",
    )

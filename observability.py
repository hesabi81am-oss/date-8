from __future__ import annotations

import json
import logging
import os
import time
import uuid
from contextvars import ContextVar
from typing import Any

_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def configure_logging() -> None:
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s",
    )
    old_factory = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = old_factory(*args, **kwargs)
        record.request_id = _request_id.get()
        return record

    logging.setLogRecordFactory(factory)


def new_request_id(value: str | None = None) -> str:
    rid = (value or "").strip()[:80] or uuid.uuid4().hex
    _request_id.set(rid)
    return rid


def structured(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    payload = {"event": event, "ts": int(time.time()), **fields}
    logger.log(level, json.dumps(payload, ensure_ascii=False, default=str))

from collections import defaultdict
from threading import Lock


class MetricsRegistry:
    """Small process-local metrics registry for operational diagnostics.

    Redis/database-backed product state remains authoritative; these counters are
    intentionally ephemeral and are exposed only to authenticated admins.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._counters: dict[str, int] = defaultdict(int)
        self._gauges: dict[str, float] = {}
        self._timings: dict[str, dict[str, float]] = {}

    def inc(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[str(name)] += int(value)

    def set_gauge(self, name: str, value: float) -> None:
        with self._lock:
            self._gauges[str(name)] = float(value)

    def observe_ms(self, name: str, value: float) -> None:
        with self._lock:
            item = self._timings.setdefault(str(name), {"count": 0.0, "sum_ms": 0.0, "max_ms": 0.0})
            item["count"] += 1
            item["sum_ms"] += float(value)
            item["max_ms"] = max(item["max_ms"], float(value))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            timings = {
                name: {
                    "count": int(item["count"]),
                    "avg_ms": round(item["sum_ms"] / item["count"], 2) if item["count"] else 0,
                    "max_ms": round(item["max_ms"], 2),
                }
                for name, item in self._timings.items()
            }
            return {"counters": dict(self._counters), "gauges": dict(self._gauges), "timings": timings}


metrics = MetricsRegistry()

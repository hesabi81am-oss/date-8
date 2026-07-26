from __future__ import annotations

import asyncio
import importlib
import json
import os
import time
from contextlib import suppress
from typing import Any, Awaitable, Callable

ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]

HEALTH_PATHS = {"/", "/health", "/healthz", "/api/health", "/api/healthz"}


class RailwayBootstrapApp:
    """Small ASGI bootstrap that opens Railway's port before heavy imports run.

    The real FastAPI application is imported and started in the background. This
    prevents import/database/Telegram startup errors from looking like a generic
    Railway network failure. Health endpoints always remain reachable, while
    application endpoints return 503 until the real app is ready.
    """

    def __init__(self) -> None:
        self.started_at = time.monotonic()
        self.target_app: ASGIApp | None = None
        self.target_status = "starting"
        self.target_error = ""
        self.load_task: asyncio.Task[None] | None = None
        self.target_lifespan_task: asyncio.Task[None] | None = None
        self.target_receive_queue: asyncio.Queue[dict[str, Any]] | None = None
        self.target_shutdown_complete: asyncio.Event | None = None

    async def __call__(self, scope: dict[str, Any], receive: Callable[[], Awaitable[dict[str, Any]]], send: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self._lifespan(receive, send)
            return
        if scope_type == "http":
            path = str(scope.get("path") or "/")
            if path in HEALTH_PATHS:
                await self._send_json(send, 200, self._health_payload())
                return
            if path == "/api/bootstrap-status":
                await self._send_json(send, 200, self._health_payload(include_error=True))
                return
            if self.target_app is None:
                await self._send_json(
                    send,
                    503,
                    {
                        "ok": False,
                        "error": "service_starting",
                        "bootstrap": self.target_status,
                        "diagnostics": "/api/bootstrap-status",
                    },
                )
                return
            await self.target_app(scope, receive, send)
            return
        if scope_type == "websocket":
            if self.target_app is None:
                await send({"type": "websocket.close", "code": 1013, "reason": "Service is starting"})
                return
            await self.target_app(scope, receive, send)
            return

    async def _lifespan(self, receive: Callable[[], Awaitable[dict[str, Any]]], send: Callable[[dict[str, Any]], Awaitable[None]]) -> None:
        while True:
            message = await receive()
            message_type = message.get("type")
            if message_type == "lifespan.startup":
                self.load_task = asyncio.create_task(self._load_target(), name="dostino-target-loader")
                await send({"type": "lifespan.startup.complete"})
            elif message_type == "lifespan.shutdown":
                await self._shutdown_target()
                if self.load_task and not self.load_task.done():
                    self.load_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await self.load_task
                await send({"type": "lifespan.shutdown.complete"})
                return

    async def _load_target(self) -> None:
        target_ref = os.getenv("DOSTINO_TARGET_APP", "miniapp_server:app").strip() or "miniapp_server:app"
        try:
            self.target_status = "importing"
            module_name, app_name = target_ref.split(":", 1)
            module = await asyncio.to_thread(importlib.import_module, module_name)
            target = getattr(module, app_name)
            self.target_status = "starting"
            await self._start_target_lifespan(target)
            self.target_app = target
            self.target_status = "ready"
            self.target_error = ""
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # Keep bootstrap alive and expose a safe diagnostic.
            self.target_app = None
            self.target_status = "failed"
            self.target_error = f"{type(exc).__name__}: {exc}"[:500]
            print(f"DOSTINO_BOOTSTRAP_ERROR {self.target_error}", flush=True)

    async def _start_target_lifespan(self, target: ASGIApp) -> None:
        receive_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        startup_result: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        shutdown_complete = asyncio.Event()

        async def target_receive() -> dict[str, Any]:
            return await receive_queue.get()

        async def target_send(message: dict[str, Any]) -> None:
            message_type = message.get("type")
            if message_type in {"lifespan.startup.complete", "lifespan.startup.failed"} and not startup_result.done():
                startup_result.set_result(message)
            elif message_type in {"lifespan.shutdown.complete", "lifespan.shutdown.failed"}:
                shutdown_complete.set()

        scope = {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}}
        task = asyncio.create_task(target(scope, target_receive, target_send), name="dostino-target-lifespan")
        await receive_queue.put({"type": "lifespan.startup"})
        result = await asyncio.wait_for(startup_result, timeout=60)
        if result.get("type") == "lifespan.startup.failed":
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            raise RuntimeError(str(result.get("message") or "Target ASGI startup failed"))
        self.target_lifespan_task = task
        self.target_receive_queue = receive_queue
        self.target_shutdown_complete = shutdown_complete

    async def _shutdown_target(self) -> None:
        if self.target_receive_queue and self.target_lifespan_task:
            with suppress(Exception):
                await self.target_receive_queue.put({"type": "lifespan.shutdown"})
                if self.target_shutdown_complete:
                    await asyncio.wait_for(self.target_shutdown_complete.wait(), timeout=20)
            if not self.target_lifespan_task.done():
                self.target_lifespan_task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self.target_lifespan_task

    def _health_payload(self, *, include_error: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": True,
            "app": "Dostino Railway Bootstrap",
            "version": "3.5.5",
            "bootstrap": self.target_status,
            "target_loaded": self.target_app is not None,
            "uptime_seconds": round(time.monotonic() - self.started_at, 2),
            "port": int(os.getenv("PORT", "8080") or 8080),
            "storage_fallback": os.getenv("DOSTINO_STORAGE_FALLBACK", "false").lower() == "true",
        }
        if include_error:
            payload["target_error"] = self.target_error
        return payload

    @staticmethod
    async def _send_json(send: Callable[[dict[str, Any]], Awaitable[None]], status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json; charset=utf-8"), (b"content-length", str(len(body)).encode("ascii"))],
        })
        await send({"type": "http.response.body", "body": body})


app = RailwayBootstrapApp()

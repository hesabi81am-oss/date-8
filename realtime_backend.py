from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from dataclasses import asdict
from typing import Any, Awaitable, Callable

from miniapp_auth import TelegramMiniAppUser

logger = logging.getLogger("dostino.realtime_backend")


class RealtimeBackend:
    """Optional Redis bridge for tickets, cross-replica events, and presence."""

    def __init__(self, redis_url: str) -> None:
        self.redis_url = str(redis_url or "").strip()
        self.instance_id = uuid.uuid4().hex
        self._redis: Any = None
        self._pubsub: Any = None
        self._task: asyncio.Task[Any] | None = None
        self._local_tickets: dict[str, tuple[TelegramMiniAppUser, float]] = {}
        self._local_lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.redis_url)

    async def start(self, callback: Callable[[int, dict[str, Any]], Awaitable[None]]) -> None:
        if not self.enabled:
            return
        try:
            import redis.asyncio as redis

            self._redis = redis.from_url(self.redis_url, encoding="utf-8", decode_responses=True, socket_timeout=5)
            await self._redis.ping()
            self._pubsub = self._redis.pubsub(ignore_subscribe_messages=True)
            await self._pubsub.psubscribe("dostino:rt:*")
            self._task = asyncio.create_task(self._listen(callback), name="dostino-redis-realtime")
            logger.info("Redis realtime backend connected instance=%s", self.instance_id)
        except Exception:
            logger.exception("Redis realtime backend failed to start")
            raise

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._pubsub:
            await self._pubsub.close()
            self._pubsub = None
        if self._redis:
            await self._redis.close()
            self._redis = None

    async def _listen(self, callback: Callable[[int, dict[str, Any]], Awaitable[None]]) -> None:
        assert self._pubsub is not None
        while True:
            message = await self._pubsub.get_message(timeout=1.0)
            if not message:
                await asyncio.sleep(0.02)
                continue
            try:
                envelope = json.loads(message["data"])
                if envelope.get("origin") == self.instance_id:
                    continue
                channel = str(message.get("channel") or "")
                user_id = int(channel.rsplit(":", 1)[1])
                payload = envelope.get("payload")
                if isinstance(payload, dict):
                    await callback(user_id, payload)
            except Exception:
                logger.exception("Invalid Redis realtime event")

    async def publish(self, user_id: int, payload: dict[str, Any]) -> None:
        if self._redis is None:
            return
        envelope = json.dumps({"origin": self.instance_id, "payload": payload}, ensure_ascii=False, separators=(",", ":"))
        await self._redis.publish(f"dostino:rt:{int(user_id)}", envelope)

    async def touch_presence(self, user_id: int, ttl: int = 180) -> None:
        if self._redis is not None:
            await self._redis.set(f"dostino:presence:{int(user_id)}", self.instance_id, ex=max(30, int(ttl)))

    async def create_ticket(self, user: TelegramMiniAppUser, ttl: int = 45) -> str:
        token = secrets.token_urlsafe(32)
        if self._redis is not None:
            payload = json.dumps(asdict(user), ensure_ascii=False, separators=(",", ":"))
            ok = await self._redis.set(f"dostino:ws-ticket:{token}", payload, ex=max(10, int(ttl)), nx=True)
            if not ok:
                return await self.create_ticket(user, ttl)
            return token
        now = time.time()
        async with self._local_lock:
            for old, (_, expires) in list(self._local_tickets.items()):
                if expires <= now:
                    self._local_tickets.pop(old, None)
            if len(self._local_tickets) > 5000:
                for old in list(self._local_tickets)[:1000]:
                    self._local_tickets.pop(old, None)
            self._local_tickets[token] = (user, now + ttl)
        return token

    async def consume_ticket(self, token: str) -> TelegramMiniAppUser | None:
        if not token:
            return None
        if self._redis is not None:
            key = f"dostino:ws-ticket:{token}"
            try:
                payload = await self._redis.getdel(key)
            except AttributeError:
                async with self._redis.pipeline(transaction=True) as pipe:
                    await pipe.watch(key)
                    payload = await pipe.get(key)
                    pipe.multi()
                    pipe.delete(key)
                    await pipe.execute()
            if not payload:
                return None
            data = json.loads(payload)
            return TelegramMiniAppUser(**data)
        async with self._local_lock:
            value = self._local_tickets.pop(token, None)
        if not value or value[1] <= time.time():
            return None
        return value[0]

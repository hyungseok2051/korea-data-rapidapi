"""Small TTL cache for upstream data.

Feeds are read-only and change slowly (charts every few minutes, public
announcements every few hours), so caching keeps responses fast and the
data.go.kr daily quota low.

Refreshes are single-flight: when a key is already being fetched, other callers
share that fetch but wait for it no longer than the request budget, so a stalled
portal cannot park a later request behind it.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable

from . import config
from .http import ApiError


class TTLCache:
    # How long an expired entry is kept so a failed refresh can still answer.
    STALE_GRACE_SECONDS = 6 * 3600
    PRUNE_AT_ENTRIES = 512

    def __init__(self) -> None:
        self._entries: dict[str, tuple[float, Any]] = {}
        self._inflight: dict[str, asyncio.Future[Any]] = {}

    def get(self, key: str) -> Any | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at < time.monotonic():
            return None
        return value

    def get_stale(self, key: str) -> Any | None:
        """Return the last good value even after its TTL, for a failed refresh."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if expires_at + self.STALE_GRACE_SECONDS < time.monotonic():
            return None
        return value

    def set(self, key: str, value: Any, ttl_seconds: float) -> None:
        self._entries[key] = (time.monotonic() + max(0.0, ttl_seconds), value)
        if len(self._entries) > self.PRUNE_AT_ENTRIES:
            cutoff = time.monotonic() - self.STALE_GRACE_SECONDS
            for stale_key in [
                name for name, (expires_at, _) in self._entries.items() if expires_at < cutoff
            ]:
                self._entries.pop(stale_key, None)

    def clear(self) -> None:
        self._entries.clear()
        self._inflight.clear()

    async def get_or_set(
        self,
        key: str,
        ttl_seconds: float,
        factory: Callable[[], Awaitable[Any]],
        wait_timeout: float | None = None,
    ) -> tuple[Any, bool]:
        """Return ``(value, served_from_cache)``, running ``factory`` once.

        Errors are never cached.
        """
        cached = self.get(key)
        if cached is not None:
            return cached, True

        shared = self._inflight.get(key)
        if shared is None:
            shared = asyncio.ensure_future(self._fill(key, ttl_seconds, factory))
            self._inflight[key] = shared
            shared.add_done_callback(lambda done, k=key: self._forget(k, done))
            return await shared, False

        budget = config.cache_wait_timeout() if wait_timeout is None else wait_timeout
        try:
            return await asyncio.wait_for(asyncio.shield(shared), timeout=budget), True
        except (asyncio.TimeoutError, TimeoutError) as exc:
            raise ApiError(
                f"the {key.split(':')[0]} feed is still refreshing upstream; "
                "try again in a few seconds"
            ) from exc

    async def _fill(
        self, key: str, ttl_seconds: float, factory: Callable[[], Awaitable[Any]]
    ) -> Any:
        value = await factory()
        self.set(key, value, ttl_seconds)
        return value

    def _forget(self, key: str, done: "asyncio.Future[Any]") -> None:
        if self._inflight.get(key) is done:
            self._inflight.pop(key, None)
        if not done.cancelled():  # mark the outcome as retrieved
            done.exception()


data_cache = TTLCache()
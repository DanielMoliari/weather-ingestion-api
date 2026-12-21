import asyncio
import time
from collections.abc import Awaitable, Callable


class TokenBucket:
    def __init__(
        self,
        calls_per_minute: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if calls_per_minute < 1:
            raise ValueError("calls_per_minute precisa ser >= 1")
        self._capacity = float(calls_per_minute)
        self._rate_per_second = calls_per_minute / 60.0
        self._tokens = self._capacity
        self._clock = clock
        self._sleep = sleep
        self._updated_at = clock()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = self._clock()
        elapsed = max(0.0, now - self._updated_at)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._rate_per_second)
        self._updated_at = now

    async def acquire(self) -> float:
        async with self._lock:
            self._refill()
            waited = 0.0
            if self._tokens < 1:
                wait = (1 - self._tokens) / self._rate_per_second
                await self._sleep(wait)
                waited = wait
                self._refill()
            self._tokens -= 1
            return waited

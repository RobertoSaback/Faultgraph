"""Admission control in front of the work a public visitor can trigger.

Two kinds of limit live here, both in memory and per API process (the API runs as one
process; see deploy/README.md):

- **Rates per client**: how many sessions, Scenario Runs and searches one client may start
  in a sliding window. They bound what one visitor can take from the others.
- **In flight**: how many searches may run or wait at once. A search beyond that is
  refused at once instead of holding a server thread while it queues for the model lock.

They reset when the process restarts. The limits that must survive a restart, daily totals
for the whole deployment, are counted in SQLite (`storage.quota`).

A client is identified by its network address, taken from `X-Forwarded-For` only when the
deployment says how many proxies it trusts. The address is never stored or logged: limits
are keyed by an HMAC of it under a key generated when the process starts.
"""

import hashlib
import hmac
import math
import secrets
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from fastapi import HTTPException, Request, status

from faultgraph.domain.settings import Settings

# Bound on the number of clients remembered per limit, so a flood of distinct addresses
# cannot grow memory without limit. The least recently seen client is forgotten first.
MAX_TRACKED_CLIENTS = 10_000


class RateLimiter:
    """At most `limit` events per key in any window of `window_s` seconds."""

    def __init__(
        self,
        limit: int,
        window_s: float,
        now: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_TRACKED_CLIENTS,
    ) -> None:
        self._limit = limit
        self._window = window_s
        self._now = now
        self._max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def hit(self, key: str) -> float | None:
        """Count one event. Returns None if admitted, or the seconds to wait if refused."""
        with self._lock:
            now = self._now()
            hits = self._hits.pop(key, None) or deque()
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            self._hits[key] = hits
            while len(self._hits) > self._max_keys:
                self._hits.popitem(last=False)
            if len(hits) >= self._limit:
                return max(hits[0] + self._window - now, 0.0)
            hits.append(now)
            return None


class InFlightLimit:
    """At most `limit` holders at once. Never waits: a holder beyond the limit is refused."""

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._held = 0
        self._lock = threading.Lock()

    @property
    def held(self) -> int:
        return self._held

    @contextmanager
    def hold(self) -> Iterator[bool]:
        with self._lock:
            admitted = self._held < self._limit
            if admitted:
                self._held += 1
        try:
            yield admitted
        finally:
            if admitted:
                with self._lock:
                    self._held -= 1


class Admission:
    def __init__(self, settings: Settings, now: Callable[[], float] = time.monotonic) -> None:
        self._hops = settings.trusted_proxy_hops
        self._key = secrets.token_bytes(32)
        self.sessions = RateLimiter(settings.max_sessions_per_client_per_hour, 3600, now)
        self.scenario_runs = RateLimiter(settings.max_scenario_runs_per_client_per_hour, 3600, now)
        self.searches = RateLimiter(settings.max_searches_per_client_per_minute, 60, now)
        self.searches_in_flight = InFlightLimit(settings.max_searches_in_flight)

    def client(self, request: Request) -> str:
        """An opaque key for the client that sent the request."""
        address = request.client.host if request.client else ""
        if self._hops:
            # Each trusted proxy appends the address it received the request from. Anything
            # to the left of those entries was written by the client and is not trusted.
            forwarded = [
                part.strip()
                for header in request.headers.getlist("x-forwarded-for")
                for part in header.split(",")
                if part.strip()
            ]
            if len(forwarded) >= self._hops:
                address = forwarded[-self._hops]
        return hmac.new(self._key, address.encode(), hashlib.sha256).hexdigest()[:32]

    def check(self, limiter: RateLimiter, request: Request, what: str) -> None:
        """Count one request against a per-client rate, or answer 429 with Retry-After."""
        wait = limiter.hit(self.client(request))
        if wait is not None:
            raise too_many(f"too many {what} from this client; try again later", wait)


def too_many(message: str, retry_after_s: float) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        message,
        headers={"Retry-After": str(max(1, math.ceil(retry_after_s)))},
    )


def busy(message: str, retry_after_s: int = 1) -> HTTPException:
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE, message, headers={"Retry-After": str(retry_after_s)}
    )


def admission(request: Request) -> Admission:
    found: Admission = request.app.state.admission
    return found

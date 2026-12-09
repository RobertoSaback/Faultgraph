from fastapi import Request

from faultgraph.api.admission import Admission, InFlightLimit, RateLimiter
from faultgraph.domain.settings import Settings


class Clock:
    def __init__(self) -> None:
        self.s = 1000.0

    def __call__(self) -> float:
        return self.s


def _request(client: str, forwarded: tuple[str, ...] = ()) -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    return Request(
        {"type": "http", "method": "POST", "path": "/", "headers": headers, "client": (client, 1)}
    )


def test_a_rate_limit_admits_up_to_its_limit_per_window_and_says_how_long_to_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=2, window_s=60, now=clock)
    assert limiter.hit("a") is None
    clock.s += 10
    assert limiter.hit("a") is None
    assert limiter.hit("a") == 50  # the first hit leaves the window in 50 s
    assert limiter.hit("b") is None  # other clients are not affected
    clock.s += 50
    assert limiter.hit("a") is None


def test_a_refused_request_does_not_extend_the_wait() -> None:
    clock = Clock()
    limiter = RateLimiter(limit=1, window_s=60, now=clock)
    limiter.hit("a")
    for _ in range(100):
        limiter.hit("a")
    clock.s += 60
    assert limiter.hit("a") is None


def test_memory_is_bounded_by_forgetting_the_least_recent_client() -> None:
    limiter = RateLimiter(limit=1, window_s=60, now=Clock(), max_keys=3)
    for key in ("a", "b", "c", "d"):
        limiter.hit(key)
    assert limiter.hit("a") is None  # forgotten, so admitted again
    assert limiter.hit("d") is not None


def test_in_flight_never_waits_and_releases_on_error() -> None:
    gate = InFlightLimit(1)
    with gate.hold() as first, gate.hold() as second:
        assert first and not second
    assert gate.held == 0
    try:
        with gate.hold():
            raise RuntimeError
    except RuntimeError:
        pass
    assert gate.held == 0


def test_forwarded_for_is_ignored_unless_a_proxy_is_trusted() -> None:
    direct = Admission(Settings(_env_file=None))
    spoofed = (_request("10.0.0.2", ("1.1.1.1",)), _request("10.0.0.2", ("2.2.2.2",)))
    assert direct.client(spoofed[0]) == direct.client(spoofed[1])


def test_behind_one_proxy_the_client_is_the_address_the_proxy_appended() -> None:
    proxied = Admission(Settings(_env_file=None, trusted_proxy_hops=1))
    # The visitor can prepend anything; only the last entry was written by the proxy.
    forged = _request("172.18.0.5", ("1.1.1.1, 203.0.113.9",))
    honest = _request("172.18.0.5", ("203.0.113.9",))
    other = _request("172.18.0.5", ("198.51.100.4",))
    assert proxied.client(forged) == proxied.client(honest)
    assert proxied.client(honest) != proxied.client(other)


def test_the_client_key_does_not_reveal_the_address() -> None:
    gate = Admission(Settings(_env_file=None))
    key = gate.client(_request("203.0.113.9"))
    assert "203.0.113.9" not in key
    # A fresh key per process: the same address maps elsewhere after a restart.
    assert Admission(Settings(_env_file=None)).client(_request("203.0.113.9")) != key

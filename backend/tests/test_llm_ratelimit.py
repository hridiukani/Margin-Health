import pytest

from margin.llm.ratelimit import RateLimiter, estimate_tokens


class FakeClock:
    def __init__(self):
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock():
    return FakeClock()


def test_estimate_tokens_is_conservative():
    assert estimate_tokens("") == 0
    assert estimate_tokens("x" * 3500) == 1000


def test_calls_under_budget_do_not_wait(clock):
    rl = RateLimiter(8000, 30, clock=clock, sleep=clock.sleep)
    for _ in range(3):
        _, waited = rl.acquire(2000)
        assert waited == 0
    assert rl.tokens_in_window() == 6000


def test_waits_for_oldest_call_to_leave_window_when_tokens_would_overflow(clock):
    rl = RateLimiter(8000, None, clock=clock, sleep=clock.sleep)
    rl.acquire(5000)
    clock.now += 10
    _, waited = rl.acquire(4000)  # 9000 > 8000: must wait ~50s for the first call to expire
    assert 49 < waited < 51
    assert rl.tokens_in_window() == 4000


def test_requests_per_minute_is_enforced(clock):
    rl = RateLimiter(None, 2, clock=clock, sleep=clock.sleep)
    rl.acquire(1)
    rl.acquire(1)
    _, waited = rl.acquire(1)
    assert waited > 59


def test_settle_replaces_estimate_with_actual_usage(clock):
    rl = RateLimiter(8000, None, clock=clock, sleep=clock.sleep)
    reservation, _ = rl.acquire(6000)
    reservation.settle(1500)  # the call used far less than estimated
    _, waited = rl.acquire(6000)
    assert waited == 0


def test_oversized_call_runs_once_window_is_empty(clock):
    rl = RateLimiter(1000, None, clock=clock, sleep=clock.sleep)
    _, waited = rl.acquire(5000)
    assert waited == 0


def test_concurrent_callers_never_overshoot_the_budget():
    import threading
    import time as real_time

    rl = RateLimiter(10_000, None, window_s=0.5)
    in_window_peaks = []

    def worker():
        rl.acquire(3000)
        in_window_peaks.append(rl.tokens_in_window())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    start = real_time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(in_window_peaks) <= 10_000
    assert real_time.monotonic() - start >= 0.5  # 8 x 3000 tokens needed at least one window to drain


def test_disabled_limiter_never_waits(clock):
    rl = RateLimiter(None, None, clock=clock, sleep=clock.sleep)
    assert not rl.enabled
    for _ in range(100):
        assert rl.acquire(10**6)[1] == 0

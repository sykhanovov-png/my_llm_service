"""Тесты модуля безопасности (rate limiting)."""

import time

from security import RateLimiter


def test_rate_limiter_blocks_over_limit():
    limiter = RateLimiter(limit=3, window=60)
    assert [limiter.allow("ip") for _ in range(3)] == [True, True, True]
    assert limiter.allow("ip") is False


def test_rate_limiter_separate_keys():
    limiter = RateLimiter(limit=1, window=60)
    assert limiter.allow("a") is True
    assert limiter.allow("b") is True
    assert limiter.allow("a") is False


def test_rate_limiter_unlimited_when_zero():
    limiter = RateLimiter(limit=0, window=60)
    assert all(limiter.allow("ip") for _ in range(100))


def test_rate_limiter_window_expiry():
    limiter = RateLimiter(limit=1, window=0.05)
    assert limiter.allow("ip") is True
    assert limiter.allow("ip") is False
    time.sleep(0.06)
    assert limiter.allow("ip") is True


def test_rate_limiter_reset():
    limiter = RateLimiter(limit=1, window=60)
    assert limiter.allow("ip") is True
    limiter.reset()
    assert limiter.allow("ip") is True

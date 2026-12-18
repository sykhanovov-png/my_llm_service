"""Тесты кеша TTLCache."""

import time

from cache.backend import TTLCache


def test_set_and_get():
    cache = TTLCache(default_ttl=60)
    cache.set("key", "value")
    assert cache.get("key") == "value"


def test_miss_returns_none_and_counts():
    cache = TTLCache()
    assert cache.get("missing") is None
    assert cache.stats["misses"] == 1
    assert cache.stats["hits"] == 0


def test_entry_expires_by_ttl():
    cache = TTLCache(default_ttl=1)
    cache.set("key", "value", ttl=0.05)
    time.sleep(0.06)
    assert cache.get("key") is None


def test_invalidate():
    cache = TTLCache()
    cache.set("key", "value")
    assert cache.invalidate("key") is True
    assert cache.get("key") is None


def test_stats_hit_rate():
    cache = TTLCache()
    cache.set("a", "1")
    cache.get("a")  # hit
    cache.get("b")  # miss
    stats = cache.stats
    assert stats["hits"] == 1
    assert stats["misses"] == 1
    assert stats["hit_rate"] == 0.5


def test_max_size_eviction():
    cache = TTLCache(default_ttl=60, max_size=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)
    assert cache.stats["size"] <= 2
    assert cache.stats["max_size"] == 2


def test_purge_expired():
    cache = TTLCache(default_ttl=1)
    cache.set("a", 1, ttl=0.05)
    cache.set("b", 2)
    time.sleep(0.06)
    assert cache.purge_expired() == 1
    assert cache.get("b") == 2

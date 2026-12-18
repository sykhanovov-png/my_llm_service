"""Кеш с TTL на основе dict: потокобезопасный, с ограничением размера."""

import threading
import time
from typing import Any, Optional

from logger_config import logger


class CacheEntry:
    """Одна запись кеша: значение + время истечения."""

    __slots__ = ("value", "expires_at")

    def __init__(self, value: Any, ttl: float):
        self.value = value
        self.expires_at = time.time() + ttl if ttl > 0 else float("inf")

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires_at


class TTLCache:
    """Потокобезопасный in-memory кеш с TTL и ограничением размера.

    При превышении ``max_size`` сначала удаляются просроченные записи,
    затем — самые старые (по времени истечения). ``max_size <= 0`` — без лимита.
    """

    def __init__(self, default_ttl: float = 3600, max_size: int = 0):
        self._store: dict[str, CacheEntry] = {}
        self._default_ttl = default_ttl
        self._max_size = max_size
        self._hits = 0
        self._misses = 0
        self._lock = threading.RLock()

    def get(self, key: str) -> Optional[Any]:
        """Получить значение из кеша. Возвращает None если нет или истёк TTL."""
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self._misses += 1
                logger.debug("TTLCache.get: miss (key not found) — %s", key)
                return None
            if entry.is_expired:
                del self._store[key]
                self._misses += 1
                logger.debug("TTLCache.get: miss (expired) — %s", key)
                return None
            self._hits += 1
            logger.debug("TTLCache.get: hit — %s", key)
            return entry.value

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        """Сохранить значение в кеш с TTL и при необходимости вытеснить старые."""
        with self._lock:
            effective_ttl = ttl if ttl is not None else self._default_ttl
            self._store[key] = CacheEntry(value, effective_ttl)
            self._evict_if_needed()
            logger.debug("TTLCache.set: key=%s, ttl=%s", key, effective_ttl)

    def _evict_if_needed(self) -> None:
        """Удаляет просроченные, затем самые старые записи при переполнении."""
        if self._max_size <= 0 or len(self._store) <= self._max_size:
            return

        now = time.time()
        for key in [k for k, e in self._store.items() if e.expires_at < now]:
            del self._store[key]

        while len(self._store) > self._max_size:
            oldest = min(self._store, key=lambda k: self._store[k].expires_at)
            del self._store[oldest]
            logger.debug("TTLCache._evict_if_needed: вытеснена запись %s", oldest)

    def purge_expired(self) -> int:
        """Удаляет все просроченные записи. Возвращает число удалённых."""
        with self._lock:
            now = time.time()
            expired = [k for k, e in self._store.items() if e.expires_at < now]
            for key in expired:
                del self._store[key]
            return len(expired)

    def invalidate(self, key: str) -> bool:
        """Удалить запись из кеша. Возвращает True если запись существовала."""
        with self._lock:
            removed = self._store.pop(key, None) is not None
            if removed:
                logger.debug("TTLCache.invalidate: key=%s", key)
            return removed

    @property
    def stats(self) -> dict:
        """Статистика кеша."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = self._hits / total if total > 0 else 0.0
            return {
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": round(hit_rate, 4),
                "size": len(self._store),
                "max_size": self._max_size,
            }

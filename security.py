"""Модуль безопасности: аутентификация по API-ключу и rate limiting.

Публичный API:
    * ``require_api_key`` — декоратор проверки заголовка ``X-API-Key``;
    * ``rate_limit`` — декоратор ограничения частоты запросов по IP;
    * ``RateLimiter`` — реализация скользящего окна (для тестов и переиспользования).
"""

import hmac
import threading
import time
from functools import wraps
from typing import Callable, Dict, List

from flask import jsonify, request

from config import settings
from logger_config import logger


class RateLimiter:
    """Простой in-memory rate limiter со скользящим окном.

    ``limit <= 0`` означает отсутствие ограничения.
    """

    def __init__(self, limit: int, window: float):
        self.limit = limit
        self.window = window
        self._hits: Dict[str, List[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        """Разрешить запрос для ``key`` (например, IP-адреса)."""
        if self.limit <= 0:
            return True

        now = time.time()
        cutoff = now - self.window
        with self._lock:
            timestamps = [t for t in self._hits.get(key, []) if t > cutoff]
            if len(timestamps) >= self.limit:
                self._hits[key] = timestamps
                return False
            timestamps.append(now)
            self._hits[key] = timestamps
            return True

    def reset(self) -> None:
        """Сбросить состояние (используется в тестах)."""
        with self._lock:
            self._hits.clear()


# Глобальный лимитер на основе конфигурации.
rate_limiter = RateLimiter(settings.rate_limit, settings.rate_window)


def _client_ip() -> str:
    """IP клиента (remote_addr). X-Forwarded-For не используется как доверенный."""
    return request.remote_addr or "unknown"


def require_api_key(func: Callable) -> Callable:
    """Требует корректный заголовок ``X-API-Key``, если ключ сконфигурирован.

    Если ``settings.api_key`` пуст — проверка пропускается (режим разработки).
    """

    @wraps(func)
    def wrapper(*args, **kwargs):
        if settings.api_key:
            provided = request.headers.get("X-API-Key", "")
            if not hmac.compare_digest(provided, settings.api_key):
                logger.warning(
                    "security.require_api_key: отклонён запрос без валидного ключа, ip=%s",
                    _client_ip(),
                )
                return jsonify({"error": "Неавторизованный доступ"}), 401
        return func(*args, **kwargs)

    return wrapper


def rate_limit(func: Callable) -> Callable:
    """Ограничивает частоту запросов по IP клиента."""

    @wraps(func)
    def wrapper(*args, **kwargs):
        ip = _client_ip()
        if not rate_limiter.allow(ip):
            logger.warning(
                "security.rate_limit: превышен лимит запросов, ip=%s", ip
            )
            return jsonify(
                {"error": "Слишком много запросов. Попробуйте позже."}
            ), 429
        return func(*args, **kwargs)

    return wrapper

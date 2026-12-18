"""Настройка логирования: консоль + файл, структурированный JSON-формат.

Публичный API:
    * ``logger`` — общий логгер сервиса;
    * ``setup_logger(name)`` — фабрика логгера;
    * ``log_event(logger, event, **fields)`` — структурированное событие;
    * ``timed(logger, stage, **fields)`` — контекстный менеджер замера времени этапа.
"""

import json
import logging
import logging.handlers
import os
import time
from contextlib import contextmanager
from typing import Any, Iterator

from config import settings


# Стандартные атрибуты LogRecord — исключаются из структурированных полей,
# чтобы в JSON попадали только пользовательские extra-поля.
_STANDARD_ATTRS = set(
    logging.LogRecord(
        name="", level=0, pathname="", lineno=0, msg="", args=(), exc_info=None
    ).__dict__.keys()
) | {"message", "asctime", "taskName", "exc_text"}


def truncate(text: object, limit: int = 500) -> str:
    """Обрезает длинный текст для логирования (защита от раздувания логов)."""
    value = "" if text is None else str(text)
    if len(value) <= limit:
        return value
    return f"{value[:limit]}...(+{len(value) - limit})"


class JsonFormatter(logging.Formatter):
    """Форматтер, сериализующий каждую запись лога в одну JSON-строку."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Пользовательские структурированные поля (переданные через extra=...)
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logger(name: str = "my_llm_service") -> logging.Logger:
    """Создаёт и настраивает логгер с выводом в консоль и файл."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    logger.propagate = False

    # Защита от дублирования обработчиков при повторном импорте.
    if logger.handlers:
        return logger

    if settings.log_json:
        formatter: logging.Formatter = JsonFormatter()
    else:
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    # Консоль
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # Файл (с ротацией: 5 МБ, 5 файлов)
    file_handler = logging.handlers.RotatingFileHandler(
        settings.log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Ограничиваем права доступа к файлу логов (только владелец)
    try:
        os.chmod(settings.log_file, 0o600)
    except OSError:
        pass

    return logger


def log_event(
    logger: logging.Logger,
    event: str,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Пишет структурированное событие: сообщение = ``event``, поля — ``fields``."""
    logger.log(level, event, extra=fields)


@contextmanager
def timed(
    logger: logging.Logger,
    stage: str,
    level: int = logging.INFO,
    **fields: Any,
) -> Iterator[None]:
    """Контекстный менеджер, логирующий длительность этапа в миллисекундах.

    Пример::

        with timed(logger, "llm_call", model="GigaChat"):
            response = provider.generate(...)
    """
    start = time.perf_counter()
    try:
        yield
    finally:
        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.log(
            level,
            f"stage:{stage}",
            extra={"stage": stage, "duration_ms": duration_ms, **fields},
        )


logger = setup_logger()

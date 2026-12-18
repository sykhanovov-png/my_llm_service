"""Пост-обработка ответа LLM."""

import re

from logger_config import logger


def post_process(text: str) -> str:
    """
    Очищает ответ LLM:
      - убирает лишние пробелы и переносы строк
      - удаляет ведущие/конечные пробелы
      - заменяет множественные пробелы на одинарные
    """
    if not text:
        logger.warning("post_process: пустой текст на входе")
        return text

    # Множественные переносы строк → двойной
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Множественные пробелы в строке → одинарный
    text = re.sub(r"[^\S\n]+", " ", text)
    # Обрезка
    text = text.strip()

    logger.info("post_process: ответ очищен, длина до=%d → после=%d", len(text), len(text))
    return text


def validate_response(text: str) -> str:
    """
    Проверяет, что ответ не пустой.
    Возвращает текст или выбрасывает ValueError.
    """
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Ответ от LLM пустой после пост-обработки")
    return cleaned

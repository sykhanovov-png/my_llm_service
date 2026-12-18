"""Бизнес-логика: выбор сценария → промпт → кеш → LLM → пост-обработка."""

import hashlib
import json

from config import settings
from cache.backend import TTLCache
from llm.prompts import DEFAULT_SCENARIO, build_prompt
from llm.provider import GigaChatProvider, LLMError, LLMProviderOfflineError
from services.postprocessing import post_process, validate_response
from logger_config import logger, log_event, timed, truncate

# Глобальный кеш и провайдер
_cache = TTLCache(default_ttl=settings.cache_ttl, max_size=settings.cache_max_size)
_provider = GigaChatProvider()


def generate(message: str, scenario: str = DEFAULT_SCENARIO) -> str:
    """
    Основной поток генерации:
      1. Формируем промпт (system + user) для выбранного сценария
      2. Проверяем кеш по ключу (текст + модель + температура + системный промпт)
      3. Вызываем LLM
      4. Пост-обработка и валидация
      5. Сохраняем результат в кеш
    """
    logger.info(
        "services.generate: начало обработки, сценарий=%s, длина=%d",
        scenario,
        len(message),
    )

    # --- Промпт (нужен для ключа кеша) ---
    with timed(logger, "prompt_build", scenario=scenario):
        system_prompt, user_prompt = build_prompt(message, scenario)

    # --- Кеш ---
    cache_key = _make_cache_key(user_prompt, system_prompt, scenario)
    with timed(logger, "cache_lookup"):
        cached = _cache.get(cache_key)

    if cached is not None:
        log_event(logger, "cache_hit", cache_key=cache_key, stats=_cache.stats)
        return cached

    log_event(logger, "cache_miss", cache_key=cache_key, stats=_cache.stats)

    # --- LLM ---
    try:
        with timed(logger, "llm_call", model=settings.gigachat_model):
            raw_response = _provider.generate(system_prompt, user_prompt)
    except LLMProviderOfflineError as exc:
        logger.error("services.generate: LLM недоступен: %s", exc)
        raise
    except LLMError as exc:
        logger.error("services.generate: ошибка LLM: %s", exc)
        raise

    logger.info("services.generate: сырой ответ LLM: %s", truncate(raw_response))

    # --- Пост-обработка ---
    with timed(logger, "postprocess"):
        cleaned = post_process(raw_response)
        validated = validate_response(cleaned)

    # --- Сохраняем в кеш ---
    _cache.set(cache_key, validated)
    log_event(logger, "cache_store", cache_key=cache_key, stats=_cache.stats)

    logger.info("services.generate: итоговый ответ: %s", truncate(validated))
    logger.info("services.generate: готово, длина ответа=%d", len(validated))
    return validated


def _make_cache_key(user_prompt: str, system_prompt: str, scenario: str) -> str:
    """
    Ключ кеша учитывает:
      * текст запроса;
      * системный промпт (сценарий);
      * параметры модели (модель, температуру, max_tokens).
    """
    payload = {
        "message": user_prompt,
        "system_prompt": system_prompt,
        "scenario": scenario,
        "model": settings.gigachat_model,
        "temperature": settings.gigachat_temperature,
        "max_tokens": settings.gigachat_max_tokens,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return "llm:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()

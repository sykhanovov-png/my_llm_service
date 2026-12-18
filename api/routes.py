"""API-слой: Flask-эндпоинты."""

import traceback

from flask import Blueprint, jsonify, request

from config import settings
from logger_config import logger, timed, truncate
from security import rate_limit, require_api_key
from services.generation import generate
from llm.prompts import DEFAULT_SCENARIO, available_scenarios
from llm.provider import LLMError, LLMProviderOfflineError

api = Blueprint("api", __name__)

MAX_MESSAGE_LENGTH = 1000


@api.route("/chat", methods=["POST"])
@rate_limit
@require_api_key
def chat():
    """
    POST /chat
    Body: {"message": "текст запроса", "scenario": "chat|summarize"}
    Заголовок X-API-Key требуется, если задан API_KEY.
    """
    logger.info("api.chat: входящий запрос")

    # --- Валидация ввода ---
    with timed(logger, "validation"):
        data = request.get_json(silent=True)
        if data is None:
            logger.warning("api.chat: невалидный JSON")
            return jsonify({"error": "Требуется JSON в теле запроса"}), 400

        message = data.get("message")
        if message is None:
            logger.warning("api.chat: поле message отсутствует")
            return jsonify({"error": "Отсутствует поле 'message'"}), 400

        if not isinstance(message, str):
            logger.warning("api.chat: message должен быть строкой")
            return jsonify({"error": "Поле 'message' должно быть строкой"}), 400

        message = message.strip()

        if len(message) == 0:
            logger.warning("api.chat: message пустое")
            return jsonify({"error": "Сообщение не может быть пустым"}), 400

        if len(message) > MAX_MESSAGE_LENGTH:
            logger.warning(
                "api.chat: message слишком длинное (%d > %d)",
                len(message),
                MAX_MESSAGE_LENGTH,
            )
            return jsonify(
                {"error": "Длина сообщения не должна превышать 1000 символов"}
            ), 400

        scenario = data.get("scenario", DEFAULT_SCENARIO)
        if not isinstance(scenario, str) or scenario not in available_scenarios():
            logger.warning("api.chat: неизвестный сценарий '%s'", scenario)
            return jsonify(
                {
                    "error": "Неизвестный сценарий. Доступные: "
                    + ", ".join(available_scenarios())
                }
            ), 400

    logger.info(
        "api.chat: валидация пройдена, message_len=%d, scenario=%s",
        len(message),
        scenario,
    )
    logger.info("api.chat: входящее сообщение: %s", truncate(message))

    # --- Генерация ---
    try:
        response_text = generate(message, scenario)
    except LLMProviderOfflineError:
        logger.error("api.chat: LLM недоступен → fallback-ответ (503)")
        return jsonify(
            {"error": settings.fallback_message, "fallback": True}
        ), 503
    except LLMError as exc:
        # Детали ошибки пишем в лог, клиенту отдаём обобщённое сообщение
        logger.error("api.chat: ошибка LLM: %s", exc)
        return jsonify({"error": "Ошибка генерации. Попробуйте позже."}), 503
    except Exception:
        logger.error("api.chat: непредвиденная ошибка:\n%s", traceback.format_exc())
        return jsonify({"error": "Внутренняя ошибка сервера"}), 500

    logger.info("api.chat: успешный ответ, длина=%d", len(response_text))
    return jsonify({"response": response_text}), 200


@api.route("/health", methods=["GET"])
def health():
    """GET /health — проверка работоспособности."""
    return jsonify({"status": "ok"}), 200


@api.route("/cache/stats", methods=["GET"])
def cache_stats():
    """GET /cache/stats — статистика кеша."""
    from services.generation import _cache

    return jsonify(_cache.stats), 200

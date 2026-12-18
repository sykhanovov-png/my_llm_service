"""Точка входа в приложение my_llm_service."""

from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider

from config import settings
from logger_config import logger
from api.routes import api


class Utf8JSONProvider(DefaultJSONProvider):
    """JSON-провайдер с выводом кириллицы без \\uXXXX-экранирования."""

    ensure_ascii = False


def create_app() -> Flask:
    """Фабрика Flask-приложения."""
    app = Flask(__name__)

    # Кириллица в JSON без \uXXXX (через собственный JSON-провайдер)
    app.json = Utf8JSONProvider(app)

    # Ограничение размера тела запроса (защита от исчерпания памяти)
    app.config["MAX_CONTENT_LENGTH"] = settings.max_content_length

    # Регистрация Blueprint
    app.register_blueprint(api)

    # Обработчик превышения размера запроса
    @app.errorhandler(413)
    def payload_too_large(_error):
        return jsonify({"error": "Размер запроса превышает допустимый"}), 413

    # Предупреждения о небезопасной конфигурации
    _log_security_warnings()

    logger.info("Flask app created, host=%s, port=%d, debug=%s",
                settings.flask_host, settings.flask_port, settings.debug)

    return app


def _log_security_warnings() -> None:
    """Логирует предупреждения при небезопасных настройках."""
    if settings.debug:
        logger.warning(
            "security: включён режим отладки (debug=True) — недопустимо в проде"
        )
    if settings.flask_host in ("0.0.0.0", "::"):
        logger.warning(
            "security: сервер слушает все интерфейсы (%s) — используйте reverse proxy",
            settings.flask_host,
        )
    if not settings.api_key:
        logger.warning(
            "security: API_KEY не задан — аутентификация /chat отключена"
        )
    if not settings.gigachat_verify_ssl:
        logger.warning(
            "security: проверка TLS отключена (GIGA_VERIFY_SSL=false)"
        )


app = create_app()


if __name__ == "__main__":
    app.run(
        host=settings.flask_host,
        port=settings.flask_port,
        debug=settings.debug,
    )

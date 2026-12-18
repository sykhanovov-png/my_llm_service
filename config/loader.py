"""Загрузка конфигурации сервиса my_llm_service.

Источники значений (по возрастанию приоритета):
    1. ``DEFAULTS`` — значения по умолчанию в коде;
    2. ``config/config.yaml`` — файл конфигурации (если установлен PyYAML);
    3. переменные окружения / ``.env``.

Публичный API: класс :class:`Settings` и готовый экземпляр ``settings``.
"""

import os
from typing import Any, Dict

from dotenv import load_dotenv

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML опционален
    yaml = None


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "config.yaml")


# Значения по умолчанию (полностью повторяют config.yaml).
DEFAULTS: Dict[str, Any] = {
    "gigachat": {
        "key": "",
        "access_token": "",
        "scope": "GIGACHAT_API_PERS",
        "model": "GigaChat",
        "verify_ssl": True,
        "temperature": 0.7,
        "max_tokens": 2048,
        "timeout": 10,
    },
    "llm": {
        "max_retries": 3,
        "retry_base_delay": 1,
        "retry_max_delay": 30,
    },
    "cache": {"ttl": 600, "max_size": 1000},
    "server": {
        "host": "127.0.0.1",
        "port": 5000,
        "env": "production",
        "max_content_length": 16384,
    },
    "logging": {"level": "INFO", "file": "app.log", "json": True},
    "fallback": {"message": "Сервис временно недоступен, попробуйте позже."},
    "security": {"api_key": "", "rate_limit": 60, "rate_window": 60},
    "scenarios": {"default": "chat"},
}


# (переменная окружения, секция, ключ, тип)
ENV_MAP = [
    ("GIGA_CHAT_KEY", "gigachat", "key", str),
    ("GIGA_ACCESS_TOKEN", "gigachat", "access_token", str),
    ("GIGA_SCOPE", "gigachat", "scope", str),
    ("GIGA_MODEL", "gigachat", "model", str),
    ("GIGA_VERIFY_SSL", "gigachat", "verify_ssl", "bool"),
    ("LLM_TEMPERATURE", "gigachat", "temperature", float),
    ("LLM_MAX_TOKENS", "gigachat", "max_tokens", int),
    ("LLM_TIMEOUT", "gigachat", "timeout", int),
    ("LLM_MAX_RETRIES", "llm", "max_retries", int),
    ("LLM_RETRY_DELAY", "llm", "retry_base_delay", int),
    ("CACHE_TTL", "cache", "ttl", int),
    ("CACHE_MAX_SIZE", "cache", "max_size", int),
    ("FLASK_HOST", "server", "host", str),
    ("FLASK_PORT", "server", "port", int),
    ("FLASK_ENV", "server", "env", str),
    ("MAX_CONTENT_LENGTH", "server", "max_content_length", int),
    ("LOG_LEVEL", "logging", "level", str),
    ("LOG_FILE", "logging", "file", str),
    ("LOG_JSON", "logging", "json", "bool"),
    ("API_KEY", "security", "api_key", str),
    ("RATE_LIMIT", "security", "rate_limit", int),
    ("RATE_WINDOW", "security", "rate_window", int),
]

_TRUTHY = ("true", "1", "yes", "on")


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Рекурсивно накладывает ``override`` поверх ``base``."""
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _coerce(value: str, target: Any) -> Any:
    """Приводит строковое значение из окружения к нужному типу."""
    if target == "bool":
        return value.strip().lower() in _TRUTHY
    try:
        return target(value)
    except (TypeError, ValueError):
        return value


def _load_yaml(path: str) -> Dict[str, Any]:
    """Читает YAML-файл конфигурации. При отсутствии PyYAML вернёт {}."""
    if not os.path.exists(path):
        return {}
    if yaml is None:
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return data if isinstance(data, dict) else {}


def _apply_env(data: Dict[str, Any]) -> Dict[str, Any]:
    """Переопределяет значения из переменных окружения."""
    for env_var, section, key, target in ENV_MAP:
        raw = os.getenv(env_var)
        if raw is None or raw == "":
            continue
        data.setdefault(section, {})[key] = _coerce(raw, target)
    return data


class Settings:
    """Типизированный доступ к настройкам сервиса."""

    def __init__(self, data: Dict[str, Any]):
        giga = data["gigachat"]
        llm = data["llm"]
        cache = data["cache"]
        server = data["server"]
        logging_cfg = data["logging"]
        fallback = data["fallback"]
        security = data["security"]
        scenarios = data["scenarios"]

        # GigaChat
        self.gigachat_key: str = str(giga["key"])
        self.gigachat_access_token: str = str(giga["access_token"])
        self.gigachat_scope: str = str(giga["scope"])
        self.gigachat_model: str = str(giga["model"])
        self.gigachat_verify_ssl: bool = bool(giga["verify_ssl"])
        self.gigachat_temperature: float = float(giga["temperature"])
        self.gigachat_max_tokens: int = int(giga["max_tokens"])
        self.gigachat_timeout: int = int(giga["timeout"])

        # Retry
        self.llm_max_retries: int = int(llm["max_retries"])
        self.llm_retry_delay: int = int(llm["retry_base_delay"])
        self.llm_retry_max_delay: int = int(llm["retry_max_delay"])

        # Cache
        self.cache_ttl: int = int(cache["ttl"])
        self.cache_max_size: int = int(cache["max_size"])

        # Server
        self.flask_host: str = str(server["host"])
        self.flask_port: int = int(server["port"])
        self.debug: bool = str(server["env"]) == "development"
        self.max_content_length: int = int(server["max_content_length"])

        # Logging
        self.log_level: str = str(logging_cfg["level"])
        self.log_file: str = str(logging_cfg["file"])
        self.log_json: bool = bool(logging_cfg["json"])

        # Fallback / scenarios
        self.fallback_message: str = str(fallback["message"])
        self.default_scenario: str = str(scenarios["default"])

        # Security
        self.api_key: str = str(security["api_key"])
        self.rate_limit: int = int(security["rate_limit"])
        self.rate_window: int = int(security["rate_window"])


def load_config() -> Settings:
    """Собирает итоговую конфигурацию из файла и переменных окружения."""
    load_dotenv()
    data = _deep_merge(DEFAULTS, _load_yaml(CONFIG_FILE))
    data = _apply_env(data)
    return Settings(data)

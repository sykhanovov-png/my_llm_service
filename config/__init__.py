"""Пакет конфигурации сервиса my_llm_service.

Экспортирует готовый экземпляр :data:`settings` и класс :class:`Settings`,
сохраняя совместимость с прежним ``from config import settings``.
"""

from config.loader import CONFIG_FILE, Settings, load_config

settings = load_config()

__all__ = ["Settings", "settings", "load_config", "CONFIG_FILE"]

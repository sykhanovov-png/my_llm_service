"""Провайдер GigaChat с OAuth-аутентификацией, retry, timeout и fallback."""

import threading
import time
import uuid
from typing import Any, Optional, Protocol

import requests
from requests.exceptions import ConnectionError, Timeout, RequestException

from config import settings
from logger_config import logger, truncate


# ── GigaChat эндпоинты (актуальные) ──────────────────────────────────
# NGW OAuth — порт 9443, путь /api/v2/oauth, self-signed cert
NGW_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"

# Новый базовый URL API (gigachat.devices.sberbank.ru работает стабильно)
GIGACHAT_URL = "https://gigachat.devices.sberbank.ru"

# Верификация модели — дешёвый вызов для проверки токена
MODELS_URL = f"{GIGACHAT_URL}/api/v1/models"


class LLMError(Exception):
    """Ошибка вызова LLM."""


class LLMProviderOfflineError(LLMError):
    """LLM-сервис недоступен."""


class _ResponseLike(Protocol):
    """Минимальный интерфейс ответа с методом ``json()``.

    Позволяет принимать как ``requests.Response``, так и тестовые заглушки.
    """

    def json(self) -> Any: ...


class GigaChatProvider:
    """
    Провайдер GigaChat.

    OAuth-поток:
      1. Ключ из .env (GIGA_CHAT_KEY) декодируется как client_id:client_secret
      2. POST к NGW: https://ngw.devices.sberbank.ru:9443/api/v2/oauth
         — Authorization: Basic <key>
         — RqUID: <uuid4>
         — scope=GIGACHATAPIPERS
      3. Ответ: {"accesstoken": "eyJ...", "expiresat": <timestamp>}
      4. Вызов GigaChat API: https://api.giga.chat/api/v1/chat/completions
      5. Кеш токена до истечения expiresat

    Альтернатива:
      Если NGW недоступен, можно передать GIGA_ACCESS_TOKEN напрямую.
    """

    def __init__(
        self,
        key: str = "",
        scope: str = "",
        model: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: int = 0,
        max_retries: int = 0,
        retry_delay: int = 0,
        retry_max_delay: int = 0,
        verify_ssl: bool = True,
    ):
        self.key = key or settings.gigachat_key
        self.scope = scope or settings.gigachat_scope
        self.model = model or settings.gigachat_model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout or settings.gigachat_timeout
        self.max_retries = max_retries or settings.llm_max_retries
        self.retry_delay = retry_delay or settings.llm_retry_delay
        self.retry_max_delay = retry_max_delay or settings.llm_retry_max_delay
        self.verify_ssl = verify_ssl if settings.gigachat_verify_ssl else False
        if not self.verify_ssl:
            logger.warning(
                "GigaChatProvider: проверка TLS отключена — соединение не защищено"
            )

        # Прямой токен (обход OAuth)
        self._direct_token: Optional[str] = settings.gigachat_access_token

        # Кеш access_token + блокировка (потокобезопасность)
        self._token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._token_lock = threading.Lock()

    # ── Публичный API ───────────────────────────────────────────────

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """
        Генерирует ответ на user_prompt.

        Retry при временных ошибках (таймаут, 5xx, 401 при истечении токена).
        Fallback при ошибке основной модели.
        """
        logger.info(
            "GigaChatProvider.generate: model=%s, system_prompt_len=%d, user_prompt_len=%d",
            self.model,
            len(system_prompt),
            len(user_prompt),
        )

        token = self._get_token()

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        url = f"{GIGACHAT_URL}/api/v1/chat/completions"

        try:
            response = self._request_with_retry(url, headers, payload)
            return self._parse_response(response)
        except LLMProviderOfflineError:
            logger.warning(
                "GigaChatProvider.generate: основная модель %s недоступна, fallback",
                self.model,
            )
            return self._fallback(system_prompt, user_prompt)
        except LLMError as exc:
            logger.error("GigaChatProvider.generate: критическая ошибка: %s", exc)
            raise

    # ── Токен ───────────────────────────────────────────────────────

    def _get_token(self) -> str:
        """
        Возвращает access_token.

        Приоритет:
          1. Прямой токен (GIGA_ACCESS_TOKEN из .env)
          2. Кеш токена (если не истёк)
          3. OAuth-поток через NGW

        Потокобезопасно: обновление токена защищено блокировкой.
        """
        # Прямой токен
        if self._direct_token:
            logger.info("GigaChatProvider._get_token: используется прямой токен")
            return self._direct_token

        with self._token_lock:
            # Кеш (за 30 сек до истечения)
            if self._token and time.time() < self._token_expires_at - 30:
                return self._token
            return self._get_token_via_oauth()

    def _get_token_via_oauth(self) -> str:
        """Получение токена через NGW OAuth2."""
        logger.info("GigaChatProvider._get_token_via_oauth: запрашиваем новый access_token")

        client_id, client_secret = self._parse_key(self.key)

        headers = {
            "Authorization": f"Basic {self._b64encode(f'{client_id}:{client_secret}')}",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
        }

        # form-urlencoded, не JSON
        data = {
            "scope": self.scope,
        }

        last_exception: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug(
                    "GigaChatProvider._get_token_via_oauth: attempt %d/%d, url=%s",
                    attempt, self.max_retries, NGW_URL,
                )
                resp = requests.post(
                    NGW_URL,
                    data=data,
                    headers=headers,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )

                if resp.status_code == 200:
                    token_data = resp.json()
                    # Ответ: {"access_token": "...", "expires_at": <unix_ms>}
                    self._token = token_data["access_token"]
                    expires_at_ms = token_data.get("expires_at")
                    if expires_at_ms:
                        # expires_at в миллисекундах
                        self._token_expires_at = float(expires_at_ms) / 1000.0
                    else:
                        # Fallback: 30 минут
                        self._token_expires_at = time.time() + 1800
                    remaining = self._token_expires_at - time.time()
                    logger.info(
                        "GigaChatProvider._get_token_via_oauth: токен получен, "
                        "expires_at=%s (осталось %.0f сек / %.1f мин)",
                        expires_at_ms,
                        remaining,
                        remaining / 60,
                    )
                    assert self._token is not None
                    return self._token

                if resp.status_code == 401:
                    raise LLMError(
                        "Неавторизован: проверьте GIGA_CHAT_KEY (client_id:client_secret)"
                    )

                if resp.status_code >= 500:
                    logger.warning(
                        "GigaChatProvider._get_token_via_oauth: 5xx на attempt %d/%d",
                        attempt, self.max_retries,
                    )
                    if attempt < self.max_retries:
                        time.sleep(self._backoff_delay(attempt))
                    continue

                raise LLMError(
                    f"Ошибка NGW: {resp.status_code} — {resp.text}"
                )

            except (ConnectionError, Timeout) as exc:
                last_exception = exc
                logger.warning(
                    "GigaChatProvider._get_token_via_oauth: attempt %d/%d failed: %s",
                    attempt, self.max_retries, exc,
                )
                if attempt < self.max_retries:
                    time.sleep(self._backoff_delay(attempt))
                continue

            except RequestException as exc:
                raise LLMError(f"Ошибка запроса: {exc}") from exc

        raise LLMProviderOfflineError(
            f"Не удалось получить токен из NGW после {self.max_retries} попыток. "
            "Укажите GIGA_ACCESS_TOKEN в .env для обхода OAuth."
        ) from last_exception

    @staticmethod
    def _parse_key(key: str) -> tuple[str, str]:
        """
        Парсит GIGA_CHAT_KEY в (client_id, client_secret).

        Формат: base64(client_id:client_secret)
        """
        import base64

        try:
            decoded = base64.b64decode(key).decode("utf-8")
            if ":" in decoded:
                parts = decoded.split(":", 1)
                return parts[0], parts[1]
            return key, ""
        except (ValueError, UnicodeDecodeError):
            logger.warning(
                "GigaChatProvider._parse_key: не удалось декодировать ключ"
            )
            return key, ""

    @staticmethod
    def _b64encode(s: str) -> str:
        """Base64-кодирование строки."""
        import base64
        return base64.b64encode(s.encode("utf-8")).decode("utf-8")

    def _backoff_delay(self, attempt: int) -> float:
        """
        Экспоненциальная задержка перед повторной попыткой.

        delay = base * 2^(attempt-1), ограничена сверху ``retry_max_delay``.
        """
        delay = self.retry_delay * (2 ** (attempt - 1))
        return float(min(delay, self.retry_max_delay))

    # ── Верификация токена ──────────────────────────────────────────

    def verify_token(self, token: Optional[str] = None) -> bool:
        """
        Дешёвая проверка: GET https://api.giga.chat/v1/models.

        Если список моделей вернулся — ключ и токен верны.
        """
        tok = token or self._get_token()
        headers = {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/json",
        }
        try:
            resp = requests.get(
                MODELS_URL,
                headers=headers,
                timeout=10,
                verify=self.verify_ssl,
            )
            if resp.status_code == 200:
                data = resp.json()
                models = data.get("data", [])
                logger.info(
                    "GigaChatProvider.verify_token: токен валиден, %d моделей",
                    len(models),
                )
                return True
            logger.warning(
                "GigaChatProvider.verify_token: статус %d — %s",
                resp.status_code, resp.text[:200],
            )
            return False
        except Exception as exc:
            logger.error("GigaChatProvider.verify_token: ошибка — %s", exc)
            return False

    # ── Запрос с retry ─────────────────────────────────────────────

    def _request_with_retry(
        self, url: str, headers: dict, payload: dict
    ) -> requests.Response:
        """Отправляем запрос к GigaChat API с retry-логикой."""
        last_exception: Optional[Exception] = None

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.debug(
                    "GigaChatProvider._request_with_retry: attempt %d/%d, url=%s",
                    attempt, self.max_retries, url,
                )
                response = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                )

                # 5xx — временная ошибка, retry
                if response.status_code >= 500:
                    last_exception = LLMProviderOfflineError(
                        f"Server error {response.status_code}: {response.text}"
                    )
                    logger.warning(
                        "GigaChatProvider._request_with_retry: 5xx, attempt %d/%d",
                        attempt, self.max_retries,
                    )
                    if attempt < self.max_retries:
                        time.sleep(self._backoff_delay(attempt))
                    continue

                # 401 — токен истёк, сбрасываем кеш и retry
                if response.status_code == 401:
                    logger.warning(
                        "GigaChatProvider._request_with_retry: 401, "
                        "сбрасываем кеш токена, attempt %d/%d",
                        attempt, self.max_retries,
                    )
                    self._token = None
                    self._token_expires_at = 0.0
                    if attempt < self.max_retries:
                        time.sleep(self._backoff_delay(attempt))
                        headers["Authorization"] = f"Bearer {self._get_token()}"
                        continue
                    raise LLMError("Неавторизован: токен не обновился после retry")

                # 429 — лимит запросов
                if response.status_code == 429:
                    raise LLMError("Лимит запросов к GigaChat: попробуйте позже")

                if response.status_code != 200:
                    raise LLMError(
                        f"Ошибка GigaChat API: {response.status_code} — {response.text}"
                    )

                return response

            except (ConnectionError, Timeout) as exc:
                last_exception = exc
                logger.warning(
                    "GigaChatProvider._request_with_retry: attempt %d/%d failed: %s",
                    attempt, self.max_retries, exc,
                )
                if attempt < self.max_retries:
                    time.sleep(self._backoff_delay(attempt))
                continue

            except RequestException as exc:
                raise LLMError(f"Ошибка запроса: {exc}") from exc

        raise LLMProviderOfflineError(
            f"Все {self.max_retries} попыток исчерпаны. Последняя ошибка: {last_exception}"
        ) from last_exception

    # ── Парсинг ответа ──────────────────────────────────────────────

    @staticmethod
    def _parse_response(response: "_ResponseLike") -> str:
        """Извлекаем текст ответа из JSON GigaChat API с обработкой ошибок парсинга."""
        try:
            data = response.json()
        except ValueError as exc:
            logger.error("GigaChatProvider._parse_response: невалидный JSON: %s", exc)
            raise LLMError(f"Невалидный JSON в ответе модели: {exc}") from exc

        if not isinstance(data, dict):
            raise LLMError("Неожиданная структура ответа модели (ожидался объект)")

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LLMError("Пустой ответ от GigaChat: отсутствует список choices")

        first = choices[0] if isinstance(choices[0], dict) else {}
        message = first.get("message", {})
        content = message.get("content", "") if isinstance(message, dict) else ""

        if not isinstance(content, str) or not content.strip():
            raise LLMError("Ответ от GigaChat пустой")

        logger.info(
            "GigaChatProvider._parse_response: ответ модели (%d симв.): %s",
            len(content),
            truncate(content),
        )
        return content

    # ── Fallback ────────────────────────────────────────────────────

    def _fallback(self, system_prompt: str, user_prompt: str) -> str:
        """Fallback: повторный вызов с обновлённым токеном."""
        logger.info("GigaChatProvider._fallback: повторный вызов")
        self._token = None
        self._token_expires_at = 0.0

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream": False,
        }

        token = self._get_token()
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        url = f"{GIGACHAT_URL}/api/v1/chat/completions"
        response = self._request_with_retry(url, headers, payload)
        return self._parse_response(response)

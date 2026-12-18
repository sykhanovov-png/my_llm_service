"""Тесты API-слоя (эндпоинт /chat и служебные эндпоинты)."""

from unittest.mock import patch

import pytest

from main import create_app
from config import settings
from security import rate_limiter
from llm.provider import LLMError, LLMProviderOfflineError
from services.generation import _cache


@pytest.fixture
def client():
    app = create_app()
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture(autouse=True)
def clear_state():
    _cache._store.clear()
    rate_limiter.reset()
    yield


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_cache_stats_endpoint(client):
    resp = client.get("/cache/stats")
    assert resp.status_code == 200
    assert "hits" in resp.get_json()


def test_chat_success(client):
    with patch("services.generation._provider.generate", return_value="Ответ модели"):
        resp = client.post("/chat", json={"message": "Привет"})
    assert resp.status_code == 200
    assert resp.get_json()["response"] == "Ответ модели"


def test_chat_repeated_request_uses_cache(client):
    with patch(
        "services.generation._provider.generate", return_value="Кешируемый ответ"
    ) as mocked:
        first = client.post("/chat", json={"message": "Повтор"})
        second = client.post("/chat", json={"message": "Повтор"})

    assert first.get_json()["response"] == "Кешируемый ответ"
    assert second.get_json()["response"] == "Кешируемый ответ"
    # Провайдер вызван один раз — второй ответ пришёл из кеша.
    assert mocked.call_count == 1
    assert _cache.stats["hits"] >= 1


def test_chat_empty_message(client):
    resp = client.post("/chat", json={"message": "   "})
    assert resp.status_code == 400
    assert "пуст" in resp.get_json()["error"].lower()


def test_chat_missing_field(client):
    resp = client.post("/chat", json={})
    assert resp.status_code == 400


def test_chat_wrong_type(client):
    resp = client.post("/chat", json={"message": 123})
    assert resp.status_code == 400


def test_chat_too_long(client):
    resp = client.post("/chat", json={"message": "x" * 1001})
    assert resp.status_code == 400


def test_chat_invalid_json(client):
    resp = client.post("/chat", data="not a json", content_type="application/json")
    assert resp.status_code == 400


def test_chat_unknown_scenario(client):
    resp = client.post("/chat", json={"message": "привет", "scenario": "nope"})
    assert resp.status_code == 400


def test_chat_fallback_on_offline(client):
    with patch(
        "services.generation._provider.generate",
        side_effect=LLMProviderOfflineError("network down"),
    ):
        resp = client.post("/chat", json={"message": "проверка fallback"})

    assert resp.status_code == 503
    body = resp.get_json()
    assert body.get("fallback") is True
    assert "недоступен" in body["error"].lower()


def test_chat_error_details_not_leaked(client):
    """Внутренние детали ошибки не должны попадать в ответ клиенту."""
    with patch(
        "services.generation._provider.generate",
        side_effect=LLMError("SECRET-UPSTREAM-DETAIL"),
    ):
        resp = client.post("/chat", json={"message": "проверка утечки"})

    assert resp.status_code == 503
    assert "SECRET-UPSTREAM-DETAIL" not in resp.get_data(as_text=True)


def test_chat_scenario_summarize(client):
    with patch("services.generation._provider.generate", return_value="Краткое резюме"):
        resp = client.post(
            "/chat", json={"message": "Длинный текст...", "scenario": "summarize"}
        )
    assert resp.status_code == 200
    assert resp.get_json()["response"] == "Краткое резюме"


def test_chat_requires_api_key_when_configured(client, monkeypatch):
    """При заданном API_KEY запрос без ключа → 401, с ключом → 200."""
    monkeypatch.setattr(settings, "api_key", "topsecret")

    unauthorized = client.post("/chat", json={"message": "hi"})
    assert unauthorized.status_code == 401

    with patch("services.generation._provider.generate", return_value="ok"):
        authorized = client.post(
            "/chat", json={"message": "hi"}, headers={"X-API-Key": "topsecret"}
        )
    assert authorized.status_code == 200


def test_chat_payload_too_large(client):
    """Превышение MAX_CONTENT_LENGTH → 413."""
    big_body = {"message": "x" * 1000, "pad": "y" * 20000}
    resp = client.post("/chat", json=big_body)
    assert resp.status_code == 413

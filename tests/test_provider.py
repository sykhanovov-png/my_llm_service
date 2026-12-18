"""Тесты провайдера GigaChat: backoff и парсинг ответа."""

from typing import Any

import pytest

from llm.provider import GigaChatProvider, LLMError


class _FakeResponse:
    """Заглушка ответа с методом ``json()`` (совместима с _ResponseLike)."""

    def __init__(self, payload: Any = None, raise_value_error: bool = False):
        self._payload = payload
        self._raise = raise_value_error

    def json(self):
        if self._raise:
            raise ValueError("Expecting value: line 1 column 1 (char 0)")
        return self._payload


def test_backoff_is_exponential():
    provider = GigaChatProvider(retry_delay=1, retry_max_delay=30, max_retries=3)
    assert [provider._backoff_delay(a) for a in (1, 2, 3)] == [1.0, 2.0, 4.0]


def test_backoff_is_capped():
    provider = GigaChatProvider(retry_delay=1, retry_max_delay=5)
    assert provider._backoff_delay(10) == 5.0


def test_parse_response_valid():
    resp = _FakeResponse({"choices": [{"message": {"content": "Привет"}}]})
    assert GigaChatProvider._parse_response(resp) == "Привет"


def test_parse_response_invalid_json():
    resp = _FakeResponse(raise_value_error=True)
    with pytest.raises(LLMError):
        GigaChatProvider._parse_response(resp)


def test_parse_response_missing_choices():
    resp = _FakeResponse({"choices": []})
    with pytest.raises(LLMError):
        GigaChatProvider._parse_response(resp)


def test_parse_response_empty_content():
    resp = _FakeResponse({"choices": [{"message": {"content": "   "}}]})
    with pytest.raises(LLMError):
        GigaChatProvider._parse_response(resp)


def test_parse_response_wrong_structure():
    resp = _FakeResponse(["not", "a", "dict"])
    with pytest.raises(LLMError):
        GigaChatProvider._parse_response(resp)

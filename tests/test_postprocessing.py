"""Тесты пост-обработки ответа."""

import pytest

from services.postprocessing import post_process, validate_response


def test_post_process_collapses_spaces():
    assert post_process("a    b") == "a b"


def test_post_process_collapses_newlines():
    assert post_process("a\n\n\n\nb") == "a\n\nb"


def test_post_process_strips():
    assert post_process("  текст  ") == "текст"


def test_post_process_empty_returns_empty():
    assert post_process("") == ""


def test_validate_response_ok():
    assert validate_response("  ответ  ") == "ответ"


def test_validate_response_empty_raises():
    with pytest.raises(ValueError):
        validate_response("   ")

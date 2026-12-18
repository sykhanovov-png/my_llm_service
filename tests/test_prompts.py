"""Тесты сценариев и сборки промптов."""

from llm.prompts import DEFAULT_SCENARIO, available_scenarios, build_prompt


def test_available_scenarios():
    scenarios = available_scenarios()
    assert "chat" in scenarios
    assert "summarize" in scenarios


def test_build_prompt_chat():
    system_prompt, user_prompt = build_prompt("Привет", "chat")
    assert user_prompt == "Привет"
    assert system_prompt  # не пустой
    assert "ассистент" in system_prompt.lower()


def test_build_prompt_summarize():
    system_prompt, user_prompt = build_prompt("Длинный текст", "summarize")
    assert user_prompt == "Длинный текст"
    assert "резюме" in system_prompt.lower() or "суммар" in system_prompt.lower()


def test_build_prompt_unknown_scenario_falls_back():
    system_prompt, user_prompt = build_prompt("x", "does-not-exist")
    assert system_prompt
    assert user_prompt == "x"


def test_default_scenario_present():
    assert DEFAULT_SCENARIO in available_scenarios()

"""1.7.0: mejorar el texto de un correo con IA."""
import pytest

from app import ai
from app import secure_env as se
from app.ai import Analyzer, clean_improved


def test_improve_text_prompt_and_result(fake_anthropic):
    an = Analyzer("claude", api_key="sk", model="claude-haiku-5-5")
    text = an.improve_text("ola {nombre}, te escrivo por la factura", "corregir")
    assert text  # el servidor de prueba responde un texto cualquiera
    req = fake_anthropic.requests[-1]
    prompt = req["messages"][0]["content"]
    assert "<texto>\nola {nombre}, te escrivo por la factura\n</texto>" in prompt
    assert "ortografía" in prompt and "{nombre}" in req["system"]


def test_custom_instruction_replaces_action(fake_anthropic):
    Analyzer("claude", api_key="sk", model="claude-haiku-5-5").improve_text("hola", "formal", "agrega que pago el viernes")
    prompt = fake_anthropic.requests[-1]["messages"][0]["content"]
    assert "agrega que pago el viernes" in prompt and "formal" not in prompt


def test_clean_improved_removes_wrappers():
    assert clean_improved("```\nHola\n```") == "Hola"
    assert clean_improved("<texto>\nHola\n</texto>") == "Hola"
    assert clean_improved('"Hola, Ana."') == "Hola, Ana."
    assert clean_improved("«Hola»") == "Hola"
    assert clean_improved('Dijo "sí" y "no"') == 'Dijo "sí" y "no"'


def test_service_requires_ai_and_text(service):
    with pytest.raises(ai.AIError, match="Escribe"):
        service.improve_text("   ")
    with pytest.raises(ai.AIError, match="hace falta IA"):
        service.improve_text("hola")
    with pytest.raises(ai.AIError, match="muy largo"):
        service.improve_text("x" * (ai.MAX_IMPROVE_CHARS + 1))


def test_service_reports_lost_variables(service, monkeypatch):
    class An:
        uses_ai, provider = True, "ollama"

        @staticmethod
        def improve_text(text, action, instruction):
            return "Hola Ana, el monto es {monto}."

    monkeypatch.setattr(service, "analyzer", lambda *a: An())
    res = service.improve_text("hola {nombre}, monto {monto} al {fecha}")
    assert res == {"text": "Hola Ana, el monto es {monto}.", "missing": ["{fecha}", "{nombre}"]}


def test_service_respects_budget(service, fake_anthropic):
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    service.db.set_setting("monthly_budget_usd", 0.0001)
    service.db.add_ai_usage("claude-haiku-5-5", 10_000, 0, 1, 0.001)
    with pytest.raises(ai.AIError, match="presupuesto"):
        service.improve_text("hola")
    assert fake_anthropic.requests == []


def test_usage_is_recorded(service, fake_anthropic):
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    service.db.set_setting("ai_provider", "claude")
    service.improve_text("hola")
    assert len(fake_anthropic.requests) == 1
    calls = sum(m["calls"] for day in service.db.data["ai_usage"].values() for m in day.values())
    assert calls == 1  # se registra en «Uso de IA»

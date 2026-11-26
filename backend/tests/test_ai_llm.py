import json

import httpx
import pytest
import respx
from sqlmodel import Session, select

from dada.ai.audit import AuditedProvider
from dada.ai.factory import select_provider
from dada.ai.llm import AnthropicProvider, OllamaProvider, OpenAICompatibleProvider, extract_json
from dada.ai.rules.provider import RulesProvider
from dada.core.config import Settings
from dada.core.db import get_engine, run_migrations
from dada.domain.models import AIDecisionLog

TEXT = "Segons l'INE, l'atur ha baixat al 10,9% el 2026. Crec que el Govern ho fa fatal."


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def _claims_payload(claims) -> str:
    return json.dumps({"claims": claims})


def test_extract_json_tolerates_fences_and_noise():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Aquí tens: {"a": {"b": 2}} fi') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json("res de JSON")
    with pytest.raises(ValueError):
        extract_json("[1, 2]")


@respx.mock
def test_ollama_request_shape_and_parse():
    route = respx.post("http://localhost:11434/api/chat").mock(
        return_value=httpx.Response(200, json={"message": {"content": _claims_payload([
            {"text": "Segons l'INE, l'atur ha baixat al 10,9% el 2026.", "kind": "factual",
             "check_worthy": True, "confidence": 0.9},
        ])}})
    )
    p = OllamaProvider(_settings(llm_model="salamandra:2b"))
    out = p.classify_claims(TEXT)
    body = json.loads(route.calls.last.request.content)
    assert body["model"] == "salamandra:2b" and body["stream"] is False and body["format"] == "json"
    assert body["options"]["temperature"] == 0
    assert [(c.kind, c.engine, c.check_worthy) for c in out] == [("factual", "llm", True)]


@respx.mock
def test_openai_compatible_uses_env_config_and_bearer():
    route = respx.post("https://api.groq.example/openai/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
            {"metric": "atur", "territory": "Catalunya", "period": "2026", "value": 10.9, "unit": "%"})}}]})
    )
    p = OpenAICompatibleProvider(_settings(llm_base_url="https://api.groq.example/openai/v1/", llm_api_key="k-123",
                                           llm_model="llama-x"))
    s = p.extract_slots("L'atur a Catalunya és del 10,9% el 2026")
    req = route.calls.last.request
    assert req.headers["authorization"] == "Bearer k-123"
    assert json.loads(req.content)["response_format"] == {"type": "json_object"}
    assert (s.metric, s.value, s.unit, s.engine) == ("atur", 10.9, "%", "llm")


@respx.mock
def test_anthropic_request_shape():
    route = respx.post("https://api.anthropic.com/v1/messages").mock(
        return_value=httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(
            {"relation": "contradictory", "confidence": 0.8, "reason": "oposades"})}]})
    )
    p = AnthropicProvider(_settings(llm_api_key="sk-test"))
    r = p.stance("A diu sí", "A diu no")
    req = route.calls.last.request
    assert req.headers["x-api-key"] == "sk-test" and req.headers["anthropic-version"] == "2023-06-01"
    body = json.loads(req.content)
    assert body["model"] == "claude-haiku-5-5" and body["temperature"] == 0 and body["system"]
    assert r.relation == "contradictory" and r.needs_review and r.engine == "llm"


@respx.mock
def test_hallucinated_claims_and_values_are_discarded():
    respx.post("http://localhost:11434/api/chat").mock(
        return_value=httpx.Response(200, json={"message": {"content": _claims_payload([
            {"text": "L'atur ha pujat al 25% segons Eurostat.", "kind": "factual", "check_worthy": True},  # inventada
            {"text": "Crec que el Govern ho fa fatal.", "kind": "opinion", "confidence": 0.8},
            {"text": "Crec que el Govern ho fa fatal.", "kind": "magia"},  # tipus invàlid -> unknown
        ])}})
    )
    out = OllamaProvider(_settings()).classify_claims(TEXT)
    assert [c.text for c in out] == ["Crec que el Govern ho fa fatal."] * 2
    assert [c.kind for c in out] == ["opinion", "unknown"]

    respx.post("http://localhost:11434/api/chat").mock(
        return_value=httpx.Response(200, json={"message": {"content": json.dumps(
            {"metric": "atur", "territory": "França", "period": "2030", "value": 99.0, "unit": "%"})}})
    )
    s = OllamaProvider(_settings()).extract_slots("L'atur a Catalunya és del 10,9% el 2026")
    assert s.value is None and s.territory is None and s.period is None  # res d'això és al text
    assert s.metric == "atur"  # la mètrica canònica sí és vàlida


@respx.mock
@pytest.mark.parametrize("response", [
    httpx.Response(500, json={"error": "boom"}),
    httpx.Response(200, json={"message": {"content": "no és JSON"}}),
    httpx.Response(200, json={"message": {}}),
])
def test_failures_fall_back_to_rules_and_are_flagged(response):
    respx.post("http://localhost:11434/api/chat").mock(return_value=response)
    out = OllamaProvider(_settings()).classify_claims(TEXT)
    assert out and all(c.engine == "rules_fallback" for c in out)
    assert out[0].kind == "factual"  # el RulesProvider ha respost


@respx.mock
def test_network_error_falls_back():
    respx.post("http://localhost:11434/api/chat").mock(side_effect=httpx.ConnectError("sense Ollama"))
    s = OllamaProvider(_settings()).extract_slots("L'atur és del 10,9%")
    assert s.engine == "rules_fallback" and s.value == 10.9


def test_llm_framing_is_deterministic_rules():
    t = "Alarma en los barrios: se disparan los robos"
    assert OllamaProvider(_settings()).score_framing(t) == RulesProvider().score_framing(t)


@pytest.mark.parametrize(("kw", "needle"), [
    (dict(ai_provider="openai_compatible"), "LLM_BASE_URL"),
    (dict(ai_provider="anthropic"), "LLM_API_KEY"),
])
def test_incomplete_config_falls_back_to_rules_with_warning(kw, needle):
    sel = select_provider(_settings(**kw))
    assert sel.effective == "rules" and sel.requested == kw["ai_provider"] and needle in sel.warning


def test_factory_selects_each_provider():
    assert select_provider(_settings()).effective == "rules"
    assert select_provider(_settings(ai_provider="ollama")).effective == "ollama"
    full = dict(llm_base_url="https://x/v1", llm_api_key="k", llm_model="m")
    assert select_provider(_settings(ai_provider="openai_compatible", **full)).effective == "openai_compatible"
    assert select_provider(_settings(ai_provider="anthropic", **full)).effective == "anthropic"


@respx.mock
def test_audit_log_labels_ai_assistance(settings_env):
    run_migrations()
    respx.post("http://localhost:11434/api/chat").mock(
        side_effect=[
            httpx.Response(200, json={"message": {"content": _claims_payload([
                {"text": "Crec que el Govern ho fa fatal.", "kind": "opinion", "confidence": 0.9}])}}),
            httpx.Response(500),
        ]
    )
    with Session(get_engine()) as s:
        a = AuditedProvider(OllamaProvider(_settings(llm_model="m")), s)
        a.classify_claims(TEXT)   # LLM
        a.classify_claims(TEXT)   # error -> fallback a regles
        AuditedProvider(RulesProvider(), s).score_framing("Titular neutre sobre pressupostos")
        s.commit()
        logs = s.exec(select(AIDecisionLog).order_by(AIDecisionLog.id)).all()
    assert [(x.provider, x.task, x.ai_assisted) for x in logs] == [
        ("ollama", "classify_claims", True),
        ("ollama", "classify_claims", False),   # la sortida venia de regles: no és «assistida per IA»
        ("rules", "score_framing", False),
    ]
    assert logs[0].model == "m" and logs[0].prompt_version == "llm-v1" and logs[0].input_text == TEXT
    assert logs[1].output["engines"] == ["rules_fallback"]

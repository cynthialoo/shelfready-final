"""Clear messages when an Ollama model is missing (instead of "could not reach Ollama" or a silent 0%)."""
import asyncio
import json

import httpx
import pytest

from backend import config, llm, optimize, shopper
from backend.facts import DEMO_FILE, FactCard
from backend.platforms import load_profiles


def _fake_ollama(monkeypatch, handler):
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_missing_model_gives_pull_hint(monkeypatch):
    _fake_ollama(monkeypatch, lambda req: httpx.Response(404, json={"error": "model 'llama3.1:8b' not found"}))
    with pytest.raises(llm.ModelNotInstalled) as e:
        asyncio.run(llm.chat_json("llama3.1:8b", "sys", "missing-model-test", {"type": "object"}, force=True))
    assert str(e.value) == "Model llama3.1:8b is not installed. Run: ollama pull llama3.1:8b"


def test_missing_embedding_model_gives_pull_hint(monkeypatch):
    _fake_ollama(monkeypatch, lambda req: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(llm.ModelNotInstalled, match="ollama pull nomic-embed-text"):
        asyncio.run(llm.embed(["a text nobody embedded before 7f3c"], model="nomic-embed-text"))


def test_connection_error_still_says_could_not_reach(monkeypatch):
    def refuse(req):
        raise httpx.ConnectError("connection refused")
    _fake_ollama(monkeypatch, refuse)
    with pytest.raises(llm.LLMError) as e:
        asyncio.run(llm.chat_json("qwen2.5:7b", "sys", "connect-error-test", {"type": "object"}, force=True))
    assert "Could not reach Ollama" in str(e.value) and not isinstance(e.value, llm.ModelNotInstalled)


def _card():
    card = FactCard(**json.loads(DEMO_FILE.read_text(encoding="utf-8")))
    for k in card.model_fields:
        v = getattr(card, k)
        if hasattr(v, "confirmed") and v.value:
            v.confirmed = True
    return card


def test_shopper_all_models_missing_is_unavailable(monkeypatch):
    async def missing(model, *a, **kw):
        raise llm.ModelNotInstalled(model)
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(shopper, "ask", missing)
    card = _card()
    frozen = shopper.setup(card)
    fields = {"title": "Acme tumbler", "bullets": ["Double-wall vacuum insulation"], "description": "A tumbler."}
    out = asyncio.run(optimize.run_shopper(card, load_profiles()["amazon"], fields, {"issues": [], "must_fix": 0,
                                                                                     "score": 100}, frozen=frozen))
    assert out["status"] == "unavailable" and out["fields"] == fields      # listing left unchanged
    assert set(out["before"]["missing_models"]) == set(config.SHOPPER_DEV_MODELS)
    assert "models not installed" in out["message"] and "ollama pull" in out["message"]
    if frozen["synthetic"]:
        assert out["warning"].startswith("Using synthetic demo reference data")


def test_shopper_partial_failure_names_the_failed_model(monkeypatch):
    dev = config.SHOPPER_DEV_MODELS

    async def half(model, question, texts, seed):
        if model == dev[0]:
            raise llm.ModelNotInstalled(model)
        return {"top3": ["A", "B", "C"], "reasons": [], "not_chosen": []}
    monkeypatch.setattr(config, "MODE", "local")
    monkeypatch.setattr(shopper, "ask", half)
    card = _card()
    ev = asyncio.run(shopper.evaluate({"title": "Acme tumbler"}, card, shopper.setup(card), max_questions=2))
    assert ev["status"] == "partial" and ev["failed_models"] == [dev[0]] and dev[0] in ev["message"]


def test_every_chat_call_has_an_output_token_limit(monkeypatch):
    from backend import config
    seen = []

    def handler(req):
        seen.append(json.loads(req.content)["options"])
        return httpx.Response(200, json={"message": {"content": "{\"ok\": true}"}})
    _fake_ollama(monkeypatch, handler)
    asyncio.run(llm.chat_json("qwen2.5:7b", "sys", "token-limit-test", {"type": "object"}, force=True))
    asyncio.run(llm.chat_json("qwen2.5:7b", "sys", "token-limit-test-2", {"type": "object"}))
    assert all(o["num_predict"] == config.MAX_OUTPUT_TOKENS for o in seen) and len(seen) == 2


def test_format_retry_changes_seed_and_room_when_cut_off(monkeypatch):
    seen = []

    def handler(req):
        opts = json.loads(req.content)["options"]
        seen.append(opts)
        if len(seen) == 1:
            return httpx.Response(200, json={"message": {"content": "{\"a\": \"cut"}, "done_reason": "length"})
        return httpx.Response(200, json={"message": {"content": "{\"a\": 1}"}, "done_reason": "stop"})
    _fake_ollama(monkeypatch, handler)
    out = asyncio.run(llm.chat_json("qwen2.5:7b", "sys", "retry-seed-test", {"type": "object"}, seed=1, use_cache=False))
    assert out == {"a": 1} and seen[1]["seed"] != seen[0]["seed"] and seen[1]["num_predict"] == 2 * seen[0]["num_predict"]

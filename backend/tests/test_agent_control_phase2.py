"""Phase 2: provider chain, fallback, caps, test-connection (mocked)."""
import io
import json
import urllib.error

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import secrets as secret_box
from app.core.config import settings
from app.db.base import Base
from app.models import AgentProvider
from app.services import agent_brain, agent_providers
from app.services.agent_providers import ProviderConfig, load_chain, reserve_provider_call


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(settings, "agent_secrets_key", "test-secrets-key-" + "x" * 40)
    monkeypatch.setattr(settings, "agent_llm_enabled", False)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def _provider(db, name, priority, cap=200, key="key-123"):
    row = AgentProvider(name=name, preset="groq",
                        base_url="https://api.groq.com/openai/v1",
                        model="m-" + name,
                        api_key_encrypted=secret_box.encrypt_secret(key),
                        priority=priority, enabled=True, daily_cap=cap)
    db.add(row)
    db.commit()
    return row


def test_chain_ordered_by_priority(db):
    _provider(db, "second", 20)
    _provider(db, "first", 10)
    assert [p.name for p in load_chain(db)] == ["first", "second"]


def test_env_fallback_only_without_db_providers(db, monkeypatch):
    monkeypatch.setattr(settings, "agent_llm_enabled", True)
    monkeypatch.setattr(settings, "agent_llm_api_key", "env-key")
    monkeypatch.setattr(settings, "agent_llm_model", "env-model")
    chain = load_chain(db)
    assert len(chain) == 1 and chain[0].id is None
    _provider(db, "db", 10)
    chain = load_chain(db)
    assert [p.name for p in chain] == ["db"]


def test_daily_cap_reservation(db):
    row = _provider(db, "capped", 10, cap=2)
    assert reserve_provider_call(db, row.id, 2)
    assert reserve_provider_call(db, row.id, 2)
    assert not reserve_provider_call(db, row.id, 2)


def _fake_open_factory(responses):
    calls = []

    def fake_open(request, timeout, pinned_ips=None):
        calls.append(request.full_url)
        outcome = responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        body = json.dumps(outcome).encode()
        response = io.BytesIO(body)
        response.status = 200  # type: ignore[attr-defined]
        return response

    return fake_open, calls


def test_chat_completion_normalizes(db, monkeypatch):
    fake_open, _ = _fake_open_factory([{
        "choices": [{"message": {"content": "hello"}}],
        "usage": {"total_tokens": 12}}])
    monkeypatch.setattr(agent_providers, "_open", fake_open)
    provider = ProviderConfig(id=1, name="g", base_url="https://x.example/v1",
                              model="m", api_key="k", daily_cap=10)
    message = agent_providers.chat_completion(provider, [{"role": "user", "content": "hi"}])
    assert message is not None and message["content"] == "hello"
    assert message["_usage"]["total_tokens"] == 12


def test_fallback_chain_second_provider_answers(db, monkeypatch):
    first = ProviderConfig(id=1, name="first", base_url="https://a.example/v1",
                           model="m1", api_key="k", daily_cap=10)
    second = ProviderConfig(id=2, name="second", base_url="https://b.example/v1",
                            model="m2", api_key="k", daily_cap=10)
    answers = {1: None, 2: {"content": "from second"}}

    def fake_chat(provider, messages, tools=None, timeout=10,
                  temperature=0.4, max_tokens=600):
        return answers[provider.id]

    monkeypatch.setattr(agent_providers, "chat_completion", fake_chat)
    prepared = {"messages": [{"role": "user", "content": "hi"}], "chunks": [],
                "snapshot": [], "fallback": "deterministic",
                "llm_available": True, "providers": [first, second]}
    assert agent_brain.complete_prepared(prepared, "en") == "from second"


def test_fallback_chain_cap_skips_to_next(db, monkeypatch):
    first = ProviderConfig(id=1, name="first", base_url="https://a.example/v1",
                           model="m1", api_key="k", daily_cap=0)
    second = ProviderConfig(id=2, name="second", base_url="https://b.example/v1",
                            model="m2", api_key="k", daily_cap=10)
    monkeypatch.setattr(
        agent_providers, "chat_completion",
        lambda provider, messages, tools=None, timeout=10, temperature=0.4,
        max_tokens=600: {"content": f"from {provider.name}"})
    prepared = {"messages": [{"role": "user", "content": "hi"}], "chunks": [],
                "snapshot": [], "fallback": "deterministic",
                "llm_available": True, "providers": [first, second]}
    reserve = lambda pid, cap: pid != 1  # noqa: E731
    assert agent_brain.complete_prepared(
        prepared, "en", reserve_provider_call=reserve) == "from second"


def test_all_providers_fail_deterministic(db, monkeypatch):
    provider = ProviderConfig(id=1, name="only", base_url="https://a.example/v1",
                              model="m", api_key="k", daily_cap=10)
    monkeypatch.setattr(agent_providers, "chat_completion",
                        lambda *a, **k: None)
    prepared = {"messages": [{"role": "user", "content": "hi"}], "chunks": [],
                "snapshot": [], "fallback": "deterministic answer",
                "llm_available": True, "providers": [provider]}
    assert agent_brain.complete_prepared(prepared, "en") == "deterministic answer"


def test_test_connection_ok_and_http_error(db, monkeypatch):
    provider = ProviderConfig(id=1, name="g", base_url="https://x.example/v1",
                              model="m1", api_key="secret-key", daily_cap=10)
    fake_open, _ = _fake_open_factory([{"data": [{"id": "m1"}]}])
    monkeypatch.setattr(agent_providers, "_open", fake_open)
    assert agent_providers.test_connection(provider)["ok"] is True
    fake_open, _ = _fake_open_factory([
        urllib.error.HTTPError("u", 401, "unauthorized", {}, None)])
    monkeypatch.setattr(agent_providers, "_open", fake_open)
    result = agent_providers.test_connection(provider)
    assert result["ok"] is False and "401" in result["detail"]
    assert "secret-key" not in result["detail"]

"""Tests for the LLM factory. No test calls a real LLM: building a model is offline."""

import pytest
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from wealth_advisor.config import Settings
from wealth_advisor.llm import factory
from wealth_advisor.llm.factory import (
    LlmFactory,
    LlmRole,
    MissingApiKeyError,
    UnsupportedProviderError,
)

FAKE_KEY = "sk-test-not-a-real-key"
FAKE_ANTHROPIC_KEY = "sk-ant-test-not-a-real-key"
ENV_NAMES = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "WEALTH_LLM_CHEAP_MODEL",
    "WEALTH_LLM_STRONG_MODEL",
)


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with a made-up database address and no real key on this machine."""
    monkeypatch.setenv("WEALTH_DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def _factory(monkeypatch: pytest.MonkeyPatch, **env: str) -> LlmFactory:
    """A factory whose settings come only from the variables given here (never a real .env)."""
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return LlmFactory(Settings(_env_file=None))


def test_cheap_jobs_get_the_cheap_model_and_writing_gets_the_strong_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llms = _factory(monkeypatch)

    assert llms.model_name(LlmRole.INTAKE) == "openai:gpt-6-luna"
    assert llms.model_name(LlmRole.RESEARCH) == "openai:gpt-6-luna"
    assert llms.model_name(LlmRole.WRITE) == "openai:gpt-6.2-sol"


def test_every_role_has_a_tier() -> None:
    assert set(factory.ROLE_TIERS) == set(LlmRole)


def test_a_role_gives_a_real_openai_model_with_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    model = _factory(monkeypatch).for_role(LlmRole.WRITE)

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "gpt-6.2-sol"
    # ChatOpenAI may hold a key or a function that fetches one; ours is a plain key.
    assert isinstance(model.openai_api_key, SecretStr)
    assert model.openai_api_key.get_secret_value() == FAKE_KEY
    assert FAKE_KEY not in repr(model)  # the key is hidden when printed


def test_the_model_is_switched_in_config_not_code(monkeypatch: pytest.MonkeyPatch) -> None:
    llms = _factory(monkeypatch, WEALTH_LLM_STRONG_MODEL="openai:gpt-6.3-astra")

    model = llms.for_role(LlmRole.WRITE)

    assert isinstance(model, ChatOpenAI)
    assert model.model_name == "gpt-6.3-astra"


def test_the_provider_is_switched_in_config_not_code(monkeypatch: pytest.MonkeyPatch) -> None:
    llms = _factory(monkeypatch, WEALTH_LLM_STRONG_MODEL="anthropic:claude-sonnet-5-5")

    model = llms.for_role(LlmRole.WRITE)

    assert isinstance(model, ChatAnthropic)
    assert model.model == "claude-sonnet-5-5"
    # It gets Anthropic's key, never OpenAI's.
    assert model.anthropic_api_key.get_secret_value() == FAKE_ANTHROPIC_KEY
    assert FAKE_ANTHROPIC_KEY not in repr(model)


def test_each_tier_can_use_a_different_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    llms = _factory(monkeypatch, WEALTH_LLM_CHEAP_MODEL="anthropic:claude-haiku-5-5")

    assert isinstance(llms.for_role(LlmRole.INTAKE), ChatAnthropic)  # cheap: Anthropic
    assert isinstance(llms.for_role(LlmRole.WRITE), ChatOpenAI)  # strong: still OpenAI


def test_an_unknown_provider_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    llms = _factory(monkeypatch, WEALTH_LLM_STRONG_MODEL="mistral:mistral-large")

    with pytest.raises(UnsupportedProviderError, match=r"'mistral'\. Supported: anthropic, openai"):
        llms.for_role(LlmRole.WRITE)


def test_roles_on_the_same_model_share_one_object(monkeypatch: pytest.MonkeyPatch) -> None:
    llms = _factory(monkeypatch)

    assert llms.for_role(LlmRole.INTAKE) is llms.for_role(LlmRole.RESEARCH)
    assert llms.for_role(LlmRole.INTAKE) is not llms.for_role(LlmRole.WRITE)


@pytest.mark.parametrize("key", [None, ""])  # not in .env at all, or "OPENAI_API_KEY="
def test_a_missing_key_is_a_clear_error(monkeypatch: pytest.MonkeyPatch, key: str | None) -> None:
    if key is not None:
        monkeypatch.setenv("OPENAI_API_KEY", key)
    llms = LlmFactory(Settings(_env_file=None))

    assert llms.model_name(LlmRole.WRITE) == "openai:gpt-6.2-sol"  # names need no key
    with pytest.raises(MissingApiKeyError, match=r"OPENAI_API_KEY is not set.*\.env"):
        llms.for_role(LlmRole.WRITE)


def test_a_missing_anthropic_key_names_the_right_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Anthropic's own library would only fail at the first call, mid-conversation.
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_KEY)  # OpenAI's key is set, but doesn't help
    monkeypatch.setenv("WEALTH_LLM_STRONG_MODEL", "anthropic:claude-sonnet-5-5")
    llms = LlmFactory(Settings(_env_file=None))

    with pytest.raises(MissingApiKeyError, match="ANTHROPIC_API_KEY is not set"):
        llms.for_role(LlmRole.WRITE)

"""The LLM factory: ask for a job ("intake", "write"), get the right chat model back.

This is the Factory pattern. Think of a taxi desk at an airport: you say where you
are going, and the desk picks the car. You never choose the driver yourself.
Here, a graph step says its role, and the factory picks the model from the settings:

    role INTAKE   -> cheap tier  -> "openai:gpt-6-luna"   (understand Priya's sentence)
    role RESEARCH -> cheap tier  -> "openai:gpt-6-luna"   (call the fund tools)
    role WRITE    -> strong tier -> "openai:gpt-6.2-sol"  (write the final answer)

Why tiers? Most calls are simple, so they run on the cheap model (20x cheaper);
only the answer Priya reads uses the stronger one. Why a factory? The provider and
model live in config, so switching (e.g. to another provider) needs no code change.

Supported providers are the rows of PROVIDER_KEYS below: openai and anthropic.
Adding one more (say "google") takes three small steps, and no graph step changes:
  1. pyproject.toml: add its LangChain package (e.g. langchain-google-genai)
  2. config.py:      add a setting for its key (e.g. google_api_key)
  3. this file:      add one row to PROVIDER_KEYS
"""

from collections.abc import Callable
from enum import StrEnum

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from pydantic import SecretStr

from wealth_advisor.config import Settings


class LlmRole(StrEnum):
    """The jobs an LLM does in the research graph (US-6)."""

    INTAKE = "intake"  # turn the user's sentence into a Goal
    RESEARCH = "research"  # decide which fund tools to call
    WRITE = "write"  # write the final, cited answer


class ModelTier(StrEnum):
    """How capable (and expensive) a model must be."""

    CHEAP = "cheap"
    STRONG = "strong"


# Which tier each role needs. Changing a role's tier is a design decision, so it is
# code (reviewed in a PR); changing which model a tier uses is config (.env).
ROLE_TIERS: dict[LlmRole, ModelTier] = {
    LlmRole.INTAKE: ModelTier.CHEAP,
    LlmRole.RESEARCH: ModelTier.CHEAP,
    LlmRole.WRITE: ModelTier.STRONG,
}


# provider -> (the key's name in .env, how to read that key from Settings)
PROVIDER_KEYS: dict[str, tuple[str, Callable[[Settings], SecretStr | None]]] = {
    "openai": ("OPENAI_API_KEY", lambda settings: settings.openai_api_key),
    "anthropic": ("ANTHROPIC_API_KEY", lambda settings: settings.anthropic_api_key),
}


class MissingApiKeyError(RuntimeError):
    """A real LLM was asked for, but its provider's API key isn't set."""


class UnsupportedProviderError(ValueError):
    """The config names a provider this factory doesn't know (not in PROVIDER_KEYS)."""


class LlmFactory:
    """Builds chat models by role. Each model is built once and then reused."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._models: dict[str, BaseChatModel] = {}  # "provider:model" -> built model

    def model_name(self, role: LlmRole) -> str:
        """The configured model for a role. Example: LlmRole.WRITE -> "openai:gpt-6.2-sol"."""
        if ROLE_TIERS[role] is ModelTier.STRONG:
            return self._settings.llm_strong_model
        return self._settings.llm_cheap_model

    def for_role(self, role: LlmRole) -> BaseChatModel:
        """The chat model for a role. Building it makes no network call: that happens
        only when the model is asked something.
        """
        name = self.model_name(role)
        if name not in self._models:
            self._models[name] = self._build(name)
        return self._models[name]

    def _build(self, name: str) -> BaseChatModel:
        """Example: "anthropic:claude-haiku-5-5" -> ChatAnthropic, given ANTHROPIC_API_KEY."""
        provider = name.split(":", 1)[0]  # "openai:gpt-6-luna" -> "openai"
        key = self._api_key(provider)
        # init_chat_model picks the class from the provider (ChatOpenAI, ChatAnthropic, ...).
        return init_chat_model(name, api_key=key.get_secret_value())

    def _api_key(self, provider: str) -> SecretStr:
        """The key for one provider. Checked here for every provider, because not every
        library complains when it's missing (Anthropic's would fail only at the first call).
        """
        if provider not in PROVIDER_KEYS:
            supported = ", ".join(sorted(PROVIDER_KEYS))
            raise UnsupportedProviderError(
                f"Unknown LLM provider {provider!r}. Supported: {supported}."
            )
        variable, read_key = PROVIDER_KEYS[provider]
        key = read_key(self._settings)
        if key is None or not key.get_secret_value():
            raise MissingApiKeyError(
                f"{variable} is not set. Add it to your .env file (see .env.example)."
            )
        return key

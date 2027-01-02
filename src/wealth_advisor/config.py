"""Typed application settings, read from environment variables and a local `.env` file.

Rule for the whole codebase: nothing reads `os.environ` directly. Code receives a
`Settings` object instead, so tests can pass in exactly the values they need.
"""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict

# A chat model is written "provider:model", e.g. "openai:gpt-6-luna". The check below
# stops a typo such as "gpt-6-luna" (no provider) when the app starts, not mid-conversation.
ModelName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_-]*:\S+$")]


class Settings(BaseSettings):
    """All configuration in one typed, validated object.

    Where a value comes from, highest priority first:
    1. an environment variable, e.g. WEALTH_LOG_LEVEL=DEBUG
    2. the `.env` file in the project root (git-ignored)
    3. the default written below

    Each task adds the settings it needs (LLM models in US-6, for example), so this
    class only ever holds settings that some code actually uses.
    """

    model_config = SettingsConfigDict(
        env_prefix="WEALTH_",  # only WEALTH_* variables are read, so nothing clashes
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # other keys in .env (e.g. provider API keys) are not an error
    )

    app_env: Literal["dev", "test", "prod"] = "dev"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # SecretStr hides the value in print(), logs and error messages: it shows '**********'.
    # Read the real value only where it is needed, with .get_secret_value().
    # No default on purpose: the address contains a password, so it must come from
    # .env (your laptop) or a deployment secret (online). If it is missing, the app
    # stops with a clear error instead of quietly using a built-in password.
    database_url: SecretStr

    # ---- LLMs (US-6). Two tiers, so cheap work never runs on the expensive model. ----
    # Change either in .env without touching code, e.g. WEALTH_LLM_STRONG_MODEL=openai:gpt-6.3-astra
    # Prices per 1M tokens (input / output), from OpenAI's pricing page on 2 Jan 2027:
    llm_cheap_model: ModelName = "openai:gpt-6-luna"  # $0.10 / $0.50: understanding, tool use
    llm_strong_model: ModelName = "openai:gpt-6.2-sol"  # $2.00 / $10.00: the written answer
    # Another provider works too, e.g. WEALTH_LLM_CHEAP_MODEL=anthropic:claude-haiku-5-5.
    # Each key keeps its provider's standard name (no WEALTH_ prefix), so it matches their docs.
    # Both are optional: tests and most of the app never call a real LLM, and only the
    # provider you actually use needs its key.
    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")


@lru_cache
def get_settings() -> Settings:
    """Build the settings once and return the same object on every later call.

    Call this only at the program's entry points (the UI, scripts) and pass the
    result down. Everything below receives `Settings` as an argument.
    """
    return Settings()

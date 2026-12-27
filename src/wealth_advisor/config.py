"""Typed application settings, read from environment variables and a local `.env` file.

Rule for the whole codebase: nothing reads `os.environ` directly. Code receives a
`Settings` object instead, so tests can pass in exactly the values they need.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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


@lru_cache
def get_settings() -> Settings:
    """Build the settings once and return the same object on every later call.

    Call this only at the program's entry points (the UI, scripts) and pass the
    result down. Everything below receives `Settings` as an argument.
    """
    return Settings()

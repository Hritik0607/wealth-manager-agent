"""Tests for typed settings: defaults, env overrides, validation and secret hiding."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from wealth_advisor.config import Settings, get_settings

# _env_file=None makes each test ignore any real .env on the developer's machine,
# so the result depends only on what the test itself sets up.


@pytest.fixture(autouse=True)
def test_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test here gets a made-up database address, because it has no default.

    autouse=True: pytest runs this before each test in the file automatically.
    """
    monkeypatch.setenv("WEALTH_DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")


def test_defaults_are_used_when_nothing_is_set() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env == "dev"
    assert settings.log_level == "INFO"


def test_environment_variable_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEALTH_LOG_LEVEL", "DEBUG")

    assert Settings(_env_file=None).log_level == "DEBUG"


def test_env_file_is_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("WEALTH_APP_ENV=prod\n", encoding="utf-8")

    assert Settings(_env_file=env_file).app_env == "prod"


def test_environment_variable_beats_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("WEALTH_APP_ENV=prod\n", encoding="utf-8")
    monkeypatch.setenv("WEALTH_APP_ENV", "test")

    assert Settings(_env_file=env_file).app_env == "test"


def test_invalid_value_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEALTH_APP_ENV", "staging")  # not one of dev / test / prod

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_missing_database_url_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # No built-in password to fall back on: forgetting to set it must stop the app.
    monkeypatch.delenv("WEALTH_DATABASE_URL")

    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)


def test_database_url_is_hidden_when_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    real_url = "postgresql+psycopg://user:s3cret@db.example.com/wealth"
    monkeypatch.setenv("WEALTH_DATABASE_URL", real_url)

    settings = Settings(_env_file=None)

    assert "s3cret" not in repr(settings)
    assert "s3cret" not in str(settings.database_url)
    assert settings.database_url.get_secret_value() == real_url


def test_a_model_name_without_its_provider_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEALTH_LLM_CHEAP_MODEL", "gpt-6-luna")  # missing "openai:"

    with pytest.raises(ValidationError, match="llm_cheap_model"):
        Settings(_env_file=None)


@pytest.mark.parametrize(
    ("variable", "field"),
    [("OPENAI_API_KEY", "openai_api_key"), ("ANTHROPIC_API_KEY", "anthropic_api_key")],
)
def test_an_llm_key_is_read_from_env_file_and_hidden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, variable: str, field: str
) -> None:
    monkeypatch.delenv(variable, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"{variable}=sk-test-secret\n", encoding="utf-8")

    settings = Settings(_env_file=env_file)

    key = getattr(settings, field)
    assert key is not None
    assert key.get_secret_value() == "sk-test-secret"
    assert "sk-test-secret" not in repr(settings)


def test_llm_keys_are_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    settings = Settings(_env_file=None)

    assert settings.openai_api_key is None
    assert settings.anthropic_api_key is None


def test_get_settings_returns_the_same_object() -> None:
    get_settings.cache_clear()

    assert get_settings() is get_settings()

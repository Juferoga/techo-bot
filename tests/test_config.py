import pytest

from techo_bot.config import ConfigError, load_settings
from tests.doubles.telegram import TOKEN
from tests.support import environment


@pytest.mark.parametrize("app_env", ["local", "dev"])
@pytest.mark.parametrize(("token", "fake"), [("", True), ("   ", True), (TOKEN, False)])
def test_an_empty_token_selects_the_fake_mode_in_development(app_env, token, fake):
    assert load_settings(environment(APP_ENV=app_env, TELEGRAM_TOKEN=token)).fake_mode is fake


@pytest.mark.parametrize("app_env", ["staging", "prod"])
def test_deployed_environments_use_telegram_when_there_is_a_token(app_env):
    assert not load_settings(environment(APP_ENV=app_env, TELEGRAM_TOKEN=TOKEN)).fake_mode


def test_secrets_are_not_part_of_the_representation():
    settings = load_settings(environment(TELEGRAM_TOKEN=TOKEN))

    shown = repr(settings)

    assert not [value for value in (TOKEN, "toy-api-key-for-tests", "toy-db-password") if value in shown]


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("API_KEY_BOT", ""),
        ("PORTAL_API_URL", "portal-api:8101"),
        ("APP_ENV", "produccion"),
        ("PORT", "70000"),
        ("DB_PORT", "cinco"),
        ("DB_SCHEMA", "bot,public"),
    ],
)
def test_invalid_configuration_names_the_variable(name, value):
    with pytest.raises(ConfigError, match=name):
        load_settings(environment(**{name: value}))

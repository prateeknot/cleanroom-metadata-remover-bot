"""Configuration parsing and validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from bot.config import Settings
from tests.conftest import build_settings
from tests.fake_telegram import ADMIN_ID, BOT_TOKEN


def test_defaults_with_minimal_env(tmp_path):
    config = build_settings(tmp_path)
    assert config.bot_token == BOT_TOKEN
    assert config.admins == frozenset({ADMIN_ID})
    assert config.default_language == "en"
    assert config.free_daily_limit == 25
    assert config.max_file_bytes == 20 * 1024 * 1024
    assert config.max_image_pixels == 50_000_000
    assert config.report_card_enabled is True
    assert config.maintenance_mode is False
    assert config.version == "1.2.1"
    assert config.is_production is False


def test_empty_token_is_allowed_for_offline_tools_but_runtime_check_fails(tmp_path):
    config = build_settings(tmp_path, BOT_TOKEN="")
    with pytest.raises(ValueError, match="BOT_TOKEN is not set"):
        config.validate_runtime()


def test_invalid_token_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, BOT_TOKEN="not-a-token")


def test_short_token_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, BOT_TOKEN="123:short")


def test_admin_ids_are_normalised(tmp_path):
    config = build_settings(tmp_path, ADMIN_IDS=" 42, 0042; 77  99 ")
    assert config.admin_ids == "42,77,99"
    assert config.admins == frozenset({42, 77, 99})
    assert config.is_admin(42)
    assert config.is_admin("77")
    assert not config.is_admin(123)
    assert not config.is_admin(None)


def test_invalid_admin_id_rejected(tmp_path):
    with pytest.raises(ValidationError):
        build_settings(tmp_path, ADMIN_IDS="42,abc")


def test_log_level_is_normalised_and_validated(tmp_path):
    config = build_settings(tmp_path, LOG_LEVEL="debug")
    assert config.log_level == "DEBUG"
    with pytest.raises(ValidationError):
        build_settings(tmp_path, LOG_LEVEL="LOUD")


def test_numeric_bounds(tmp_path):
    with pytest.raises(ValidationError):
        build_settings(tmp_path, MAX_FILE_BYTES=21 * 1024 * 1024)
    with pytest.raises(ValidationError):
        build_settings(tmp_path, FREE_DAILY_LIMIT=-1)
    with pytest.raises(ValidationError):
        build_settings(tmp_path, COOLDOWN_SECONDS=-0.5)
    with pytest.raises(ValidationError):
        build_settings(tmp_path, MAX_BATCH_FILES=0)
    with pytest.raises(ValidationError):
        build_settings(tmp_path, MAX_IMAGE_PIXELS=100)


def test_env_variables_are_read(tmp_path, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "987654321:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw")
    monkeypatch.setenv("ADMIN_IDS", "5,6")
    monkeypatch.setenv("FREE_DAILY_LIMIT", "7")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "env.sqlite3"))
    monkeypatch.setenv("REPORT_CARD_ENABLED", "false")
    monkeypatch.setenv("DEFAULT_LANGUAGE", "hi")
    config = Settings(_env_file=None)
    assert config.admins == frozenset({5, 6})
    assert config.free_daily_limit == 7
    assert config.database_path == tmp_path / "env.sqlite3"
    assert config.report_card_enabled is False
    assert config.default_language == "hi"


def test_font_env_override(tmp_path, monkeypatch):
    config = build_settings(
        tmp_path,
        CLEANROOM_FONT_REGULAR="/tmp/a.ttf",
        CLEANROOM_FONT_BOLD="/tmp/b.ttf",
        CLEANROOM_FONT_MONO="/tmp/c.ttf",
    )
    monkeypatch.delenv("CLEANROOM_FONT_REGULAR", raising=False)
    config.apply_font_env()
    assert __import__("os").environ["CLEANROOM_FONT_REGULAR"] == "/tmp/a.ttf"
    assert __import__("os").environ["CLEANROOM_FONT_MONO"] == "/tmp/c.ttf"


def test_webhook_defaults_and_derived_endpoint(tmp_path):
    config = build_settings(tmp_path)
    assert config.webhook_url == ""
    assert config.use_webhook is False
    assert config.webhook_endpoint == ""
    assert config.webhook_path == "cleanroom"
    assert config.webhook_port == 8443

    config = build_settings(tmp_path, WEBHOOK_URL="https://bot.example.com/")
    assert config.webhook_url == "https://bot.example.com"
    assert config.use_webhook is True
    assert config.webhook_endpoint == "https://bot.example.com/cleanroom"


def test_webhook_url_requires_https_and_no_query(tmp_path):
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_URL="http://bot.example.com")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_URL="https://bot.example.com/hook?x=1")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_URL="bot.example.com")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_URL="https://")


def test_webhook_path_and_secret_validation(tmp_path):
    config = build_settings(tmp_path, WEBHOOK_PATH="/hook_1/", WEBHOOK_SECRET="abc-DEF_123")
    assert config.webhook_path == "hook_1"
    assert config.webhook_secret == "abc-DEF_123"

    empty_path = build_settings(tmp_path, WEBHOOK_PATH="///")
    assert empty_path.webhook_path == "cleanroom"

    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_PATH="nested/path")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_PATH="bad path")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_SECRET="bad secret!")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, WEBHOOK_PORT=70000)


def test_support_contact_is_optional_and_validated(tmp_path):
    assert build_settings(tmp_path).support_contact == ""
    config = build_settings(tmp_path, SUPPORT_CONTACT="  @helpdesk  ")
    assert config.support_contact == "@helpdesk"
    config = build_settings(tmp_path, SUPPORT_CONTACT="support@example.com")
    assert config.support_contact == "support@example.com"

    with pytest.raises(ValidationError):
        build_settings(tmp_path, SUPPORT_CONTACT="<b>bad</b>")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, SUPPORT_CONTACT="a & b")
    with pytest.raises(ValidationError):
        build_settings(tmp_path, SUPPORT_CONTACT="x" * 121)
    with pytest.raises(ValidationError):
        build_settings(tmp_path, SUPPORT_CONTACT="bad\x00contact")

"""Application entry point tests: CLI flags, config checks and transport selection."""

from __future__ import annotations

from types import SimpleNamespace

from bot.config import Settings
from bot.main import build_application, check_configuration, main, parse_args, run_bot
from tests.conftest import build_settings
from tests.fake_telegram import BOT_TOKEN


def test_parse_args_flags():
    args = parse_args([])
    assert args.check is False and args.version is False
    args = parse_args(["--check"])
    assert args.check is True and args.version is False


def test_main_version_and_configuration_error(tmp_path, monkeypatch, capsys):
    assert main(["--version"]) == 0
    assert "CLEANROOM" in capsys.readouterr().out

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    assert main(["--check"]) == 2
    captured = capsys.readouterr()
    assert "BOT_TOKEN" in captured.err


def test_check_configuration_reports_token_and_valid_db(tmp_path, monkeypatch):
    good = build_settings(tmp_path)
    assert check_configuration(good) == []

    bad = build_settings(tmp_path, BOT_TOKEN="")
    problems = check_configuration(bad)
    assert any("BOT_TOKEN is not set" in p for p in problems)

    # A path whose parent is a regular file cannot be created.
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    unwritable = build_settings(tmp_path, DATABASE_PATH=str(blocker / "db.sqlite3"))
    problems = check_configuration(unwritable)
    assert any("database directory" in p for p in problems)


class _FakeApplication:
    def __init__(self) -> None:
        self.polling: dict | None = None
        self.webhook: dict | None = None

    def run_polling(self, **kwargs) -> None:
        self.polling = kwargs

    def run_webhook(self, **kwargs) -> None:
        self.webhook = kwargs


def test_run_bot_uses_long_polling_by_default(tmp_path, monkeypatch):
    fake = _FakeApplication()
    monkeypatch.setattr("bot.main.build_application", lambda config: fake)
    settings = build_settings(tmp_path)
    run_bot(settings)
    assert fake.polling is not None
    assert fake.polling["allowed_updates"] == ["message", "callback_query"]
    assert fake.polling["drop_pending_updates"] is False
    assert fake.webhook is None


def test_run_bot_uses_webhook_when_configured(tmp_path, monkeypatch):
    fake = _FakeApplication()
    monkeypatch.setattr("bot.main.build_application", lambda config: fake)
    settings = build_settings(
        tmp_path,
        WEBHOOK_URL="https://bot.example.com/",
        WEBHOOK_LISTEN="127.0.0.1",
        WEBHOOK_PORT=9443,
        WEBHOOK_PATH="/cleanroom/",
        WEBHOOK_SECRET="s3cret_token",
    )
    run_bot(settings)
    assert fake.polling is None
    assert fake.webhook == {
        "listen": "127.0.0.1",
        "port": 9443,
        "url_path": "cleanroom",
        "webhook_url": "https://bot.example.com/cleanroom",
        "secret_token": "s3cret_token",
        "allowed_updates": ["message", "callback_query"],
        "drop_pending_updates": False,
    }


def test_run_bot_webhook_without_secret_passes_none(tmp_path, monkeypatch):
    fake = _FakeApplication()
    monkeypatch.setattr("bot.main.build_application", lambda config: fake)
    settings = build_settings(tmp_path, WEBHOOK_URL="https://bot.example.com")
    run_bot(settings)
    assert fake.webhook["secret_token"] is None
    assert fake.webhook["webhook_url"] == "https://bot.example.com/cleanroom"


def test_build_application_registers_handlers(tmp_path):
    settings = build_settings(tmp_path)
    application = build_application(settings)
    assert application.bot_data["config"] is settings
    # 16 commands + callback + 2 message handlers.
    assert len(application.handlers[0]) == 19
    assert application.bot.token == BOT_TOKEN

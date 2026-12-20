"""Application factory and CLI entry point."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from telegram.ext import Application
from telegram.request import HTTPXRequest

from bot import __version__
from bot.config import Settings
from bot.db.repository import Database
from bot.handlers import handle_album_flush, register_handlers
from bot.logging_setup import configure_logging
from bot.services.container import SERVICES_KEY, build_services

logger = logging.getLogger(__name__)


async def _post_init(application: Application) -> None:
    config: Settings = application.bot_data["config"]
    db = Database(config.database_path)
    await db.connect()

    async def _on_album_flush(group_id, items) -> None:
        services = application.bot_data.get(SERVICES_KEY)
        if services is not None:
            await handle_album_flush(application.bot, services, group_id, items)

    services = build_services(config, db, album_on_flush=_on_album_flush)
    application.bot_data[SERVICES_KEY] = services
    application.bot_data["db"] = db
    logger.info(
        "%s %s started · env=%s · db=%s · admins=%d",
        "CLEANROOM",
        config.version,
        config.environment,
        config.database_path,
        len(config.admins),
    )


async def _post_shutdown(application: Application) -> None:
    services = application.bot_data.get(SERVICES_KEY)
    if services is not None:
        if services.album is not None:
            await services.album.shutdown()
        await services.db.close()
    logger.info("CLEANROOM stopped")


def build_application(config: Settings) -> Application:
    """Build a configured Application (no network calls happen here)."""
    api_request = HTTPXRequest(
        connection_pool_size=8,
        connect_timeout=15.0,
        read_timeout=30.0,
        write_timeout=30.0,
        media_write_timeout=60.0,
        pool_timeout=5.0,
    )
    updates_request = HTTPXRequest(
        connection_pool_size=2,
        connect_timeout=15.0,
        read_timeout=45.0,
        write_timeout=20.0,
        pool_timeout=5.0,
    )
    application = (
        Application.builder()
        .token(config.bot_token)
        .request(api_request)
        .get_updates_request(updates_request)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    application.bot_data["config"] = config
    register_handlers(application)
    return application


def run_bot(config: Settings) -> None:
    application = build_application(config)
    allowed_updates = ["message", "callback_query"]
    if config.use_webhook:
        logger.info(
            "starting webhook listener on %s:%s%s",
            config.webhook_listen,
            config.webhook_port,
            config.webhook_endpoint,
        )
        application.run_webhook(
            listen=config.webhook_listen,
            port=config.webhook_port,
            url_path=config.webhook_path,
            webhook_url=config.webhook_endpoint,
            secret_token=config.webhook_secret or None,
            allowed_updates=allowed_updates,
            drop_pending_updates=config.drop_pending_updates,
        )
        return
    application.run_polling(
        allowed_updates=allowed_updates,
        drop_pending_updates=config.drop_pending_updates,
    )


def check_configuration(config: Settings) -> list[str]:
    """Return a list of human-readable configuration problems."""
    problems: list[str] = []
    try:
        config.validate_runtime()
    except ValueError as exc:
        problems.append(str(exc))

    try:
        db_path = Path(config.database_path).expanduser().resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        probe = db_path.parent / ".cleanroom_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        problems.append(f"database directory is not writable: {exc}")
    return problems


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cleanroom",
        description="CLEANROOM — privacy-first metadata remover bot for Telegram",
    )
    parser.add_argument("--check", action="store_true", help="validate configuration and exit")
    parser.add_argument("--version", action="store_true", help="print version and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    try:
        os.umask(0o077)
    except (AttributeError, OSError):  # pragma: no cover - non-POSIX platforms
        pass
    args = parse_args(argv)
    if args.version:
        print(f"CLEANROOM {__version__}")
        return 0

    try:
        config = Settings()
    except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    config.apply_font_env()
    configure_logging(config.log_level)

    if args.check:
        problems = check_configuration(config)
        if problems:
            for problem in problems:
                print(f"error: {problem}", file=sys.stderr)
            return 2
        print(f"CLEANROOM {config.version}: configuration ok (db={config.database_path})")
        return 0

    try:
        config.validate_runtime()
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    logger.info("launching CLEANROOM %s", config.version)
    try:
        run_bot(config)
    except KeyboardInterrupt:  # pragma: no cover - interactive shutdown
        return 130
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

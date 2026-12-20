"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import pytest_asyncio

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.config import Settings  # noqa: E402
from bot.db.repository import Database  # noqa: E402
from bot.services.container import build_services  # noqa: E402
from tests.fake_telegram import (  # noqa: E402
    ADMIN_ID,
    BOT_TOKEN,
    FakeTelegramServer,
    Harness,
    make_bot,
)


def build_settings(tmp_path: Path, **overrides) -> Settings:
    params = {
        "_env_file": None,
        "BOT_TOKEN": BOT_TOKEN,
        "ADMIN_IDS": str(ADMIN_ID),
        "DATABASE_PATH": str(tmp_path / "cleanroom.sqlite3"),
        "ENVIRONMENT": "test",
        "COOLDOWN_SECONDS": 0.0,
        "FREE_DAILY_LIMIT": 25,
        "ALBUM_DEBOUNCE_SECONDS": 0.05,
        "LOG_LEVEL": "WARNING",
    }
    params.update(overrides)
    return Settings(**params)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return build_settings(tmp_path)


@pytest.fixture
def server():
    fake = FakeTelegramServer().start()
    try:
        yield fake
    finally:
        fake.stop()


@pytest_asyncio.fixture
async def harness(server, tmp_path):
    from bot.handlers.media import handle_album_flush

    settings = build_settings(tmp_path)
    db = Database(tmp_path / "cleanroom.sqlite3")
    await db.connect()
    holder: dict = {}

    async def on_flush(group_id, items):
        await handle_album_flush(holder["bot"], holder["services"], group_id, items)

    services = build_services(settings, db, album_on_flush=on_flush)
    holder["services"] = services
    bot = make_bot(server)
    await bot.initialize()
    holder["bot"] = bot
    test_harness = Harness(server, settings, db, services, bot)
    try:
        yield test_harness
    finally:
        await bot.shutdown()
        await db.close()

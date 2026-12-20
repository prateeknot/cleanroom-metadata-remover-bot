"""SQLite repository tests: users, settings, quotas, stats and erasure."""

from __future__ import annotations

import pytest

from bot.db.repository import Database, UserSettings
from bot.utils.formatting import today_utc


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "cleanroom.sqlite3")
    await database.connect()
    try:
        yield database
    finally:
        await database.close()


async def test_connect_ping_and_context_manager(tmp_path):
    path = tmp_path / "nested" / "dir" / "db.sqlite3"
    async with Database(path) as database:
        assert await database.ping() is True
        assert path.exists()
        await database.connect()  # idempotent
    assert database._conn is None  # noqa: SLF001 - lifecycle assertion


async def test_upsert_user_inserts_then_updates(db):
    created = await db.upsert_user(1001, "rahul", "Rahul", "hi-IN")
    assert created.user_id == 1001
    assert created.username == "rahul"
    assert created.first_name == "Rahul"
    assert created.language == "hi"
    assert created.is_blocked is False

    updated = await db.upsert_user(1001, "rahul_new", "Rahul S", "en")
    assert updated.username == "rahul_new"
    assert updated.first_name == "Rahul S"
    assert updated.language == "hi"  # language is preserved after creation
    assert updated.created_at == created.created_at
    assert updated.last_seen_at >= created.last_seen_at


async def test_missing_user_and_settings_defaults(db):
    assert await db.get_user(404) is None
    settings = await db.get_settings(404)
    assert settings == UserSettings()
    assert settings.mode == "standard"
    assert settings.output_format == "original"
    assert settings.quality == 92
    assert settings.report_card is True
    assert settings.language == "en"


async def test_update_settings_persists_every_field(db):
    await db.upsert_user(1001, "rahul", "Rahul", "en")
    saved = await db.update_settings(
        1001,
        UserSettings(mode="strict", output_format="webp", quality=100, report_card=False, language="hi"),
    )
    assert saved.mode == "strict"
    assert saved.output_format == "webp"
    assert saved.quality == 100
    assert saved.report_card is False
    assert saved.language == "hi"
    assert (await db.get_user(1001)).language == "hi"
    assert (await db.get_settings(1001)) == saved


async def test_blocked_users_are_excluded_from_broadcast(db):
    await db.upsert_user(1, None, "A", "en")
    await db.upsert_user(2, None, "B", "en")
    await db.upsert_user(3, None, "C", "en")
    await db.set_blocked(2, True)

    assert await db.all_user_ids() == [1, 3]
    assert await db.all_user_ids(include_blocked=True) == [1, 2, 3]
    await db.set_blocked(2, False)
    assert await db.all_user_ids() == [1, 2, 3]


async def test_usage_counting_excludes_inspections(db):
    await db.upsert_user(1, None, "A", "en")
    await db.record_usage(1, "clean", files=1, bytes_in=100, bytes_out=50)
    await db.record_usage(1, "batch_zip", files=3, bytes_in=300, bytes_out=150)
    await db.record_usage(1, "inspect", files=1, bytes_in=80, bytes_out=0)

    assert await db.count_files_today(1) == 4
    assert await db.count_files_today(1, day=today_utc()) == 4
    assert await db.count_files_today(1, day="1999-01-01") == 0
    assert await db.count_files_today(2) == 0


async def test_stats_aggregate_all_actions(db):
    await db.upsert_user(1, None, "A", "en")
    await db.upsert_user(2, None, "B", "hi")
    await db.set_blocked(2, True)
    await db.record_usage(1, "clean", files=1, bytes_in=100, bytes_out=40)
    await db.record_usage(1, "batch_album", files=2, bytes_in=200, bytes_out=80)
    await db.record_usage(1, "inspect", files=0, bytes_in=70, bytes_out=0)

    stats = await db.stats()
    assert stats.total_users == 2
    assert stats.active_today == 2
    assert stats.blocked_users == 1
    assert stats.total_files == 3
    assert stats.total_bytes_in == 370
    assert stats.total_bytes_out == 120
    assert stats.cleans == 1
    assert stats.inspections == 1
    assert stats.batches == 1


async def test_flags_roundtrip_and_defaults(db):
    assert await db.get_flag("maintenance") is None
    assert await db.get_flag("maintenance", "0") == "0"
    await db.set_flag("maintenance", "1")
    assert await db.get_flag("maintenance") == "1"
    await db.set_flag("maintenance", "0")
    assert await db.get_flag("maintenance") == "0"


async def test_delete_user_erases_settings_and_usage(db):
    await db.upsert_user(1001, "rahul", "Rahul", "en")
    await db.update_settings(1001, UserSettings(mode="strict", language="hi"))
    await db.record_usage(1001, "clean", files=2, bytes_in=200, bytes_out=100)
    await db.upsert_user(1002, None, "Other", "en")
    await db.record_usage(1002, "clean", files=1)

    assert await db.delete_user(1001) is True
    assert await db.get_user(1001) is None
    assert await db.get_settings(1001) == UserSettings()
    assert await db.count_files_today(1001) == 0
    assert await db.get_user(1002) is not None
    assert await db.count_files_today(1002) == 1
    assert await db.delete_user(1001) is False


async def test_database_file_permissions_are_owner_only(tmp_path):
    import os

    if os.name != "posix":
        pytest.skip("POSIX permissions only")
    path = tmp_path / "private.sqlite3"
    db = Database(path)
    await db.connect()
    try:
        assert (path.stat().st_mode & 0o777) == 0o600
    finally:
        await db.close()

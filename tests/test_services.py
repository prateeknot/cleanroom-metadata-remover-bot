"""Service-layer tests: access guard, album buffer, pipeline, i18n, formatting."""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from bot.config import Settings
from bot.core.batch import BatchProcessor
from bot.core.cleaner import Cleaner
from bot.core.models import CleanOptions, MediaRef
from bot.db.repository import Database, UserSettings
from bot.i18n import Translator, get_translator
from bot.services.access import AccessGuard
from bot.services.album import AlbumBuffer, AlbumItem
from bot.services.container import build_services, clean_options_from
from bot.services.pipeline import Pipeline
from bot.services.telegram_io import detect_media
from bot.utils.formatting import (
    format_clock,
    human_duration,
    human_size,
    humanize_uptime,
    iso_now,
    seconds_until_utc_midnight,
    today_utc,
)
from tests.conftest import build_settings
from tests.image_factory import make_clean_jpeg, make_jpeg


# ---------------------------------------------------------------------------
# Access guard
# ---------------------------------------------------------------------------


async def test_guard_maintenance_blocks_users_but_not_admins(tmp_path):
    settings = build_settings(tmp_path, MAINTENANCE_MODE=True)
    db = Database(tmp_path / "db.sqlite3")
    await db.connect()
    try:
        guard = AccessGuard(db, settings)
        assert await guard.is_maintenance() is True
        denied = await guard.check(1001)
        assert denied.allowed is False
        assert denied.reason == "maintenance"
        allowed = await guard.check(1001, is_admin=True)
        assert allowed.allowed is True
        assert allowed.remaining == -1

        await db.set_flag("maintenance", "0")
        assert await guard.is_maintenance() is False
        assert (await guard.check(1001)).allowed is True
    finally:
        await db.close()


async def test_guard_cooldown_uses_clock_and_resets(tmp_path):
    settings = build_settings(tmp_path, COOLDOWN_SECONDS=5.0)
    db = Database(tmp_path / "db.sqlite3")
    await db.connect()
    try:
        now = [100.0]
        guard = AccessGuard(db, settings, clock=lambda: now[0])
        assert (await guard.check(1)).allowed is True
        guard.record(1)
        now[0] = 102.0
        blocked = await guard.check(1)
        assert blocked.allowed is False
        assert blocked.reason == "cooldown"
        assert blocked.retry_after == pytest.approx(3.0)

        # Admins bypass cooldown.
        assert (await guard.check(1, is_admin=True)).allowed is True

        now[0] = 106.0
        assert (await guard.check(1)).allowed is True
        guard.reset(1)
        assert (await guard.check(1)).allowed is True
        guard.reset()
        assert guard._last_action == {}  # noqa: SLF001 - reset assertion
    finally:
        await db.close()


async def test_guard_daily_quota_and_inspection_exemption(tmp_path):
    settings = build_settings(tmp_path, FREE_DAILY_LIMIT=2)
    db = Database(tmp_path / "db.sqlite3")
    await db.connect()
    try:
        await db.upsert_user(1, None, "A", "en")
        guard = AccessGuard(db, settings)
        assert (await guard.check(1)).remaining == 2
        await db.record_usage(1, "clean", files=2)
        denied = await guard.check(1)
        assert denied.allowed is False
        assert denied.reason == "quota"
        assert denied.limit == 2
        assert denied.remaining == 0
        assert denied.retry_after > 0
        # Inspections are free and admins bypass the quota.
        assert (await guard.check(1, enforce_quota=False)).allowed is True
        assert (await guard.check(1, is_admin=True)).allowed is True

        unlimited = build_settings(tmp_path, FREE_DAILY_LIMIT=0)
        guard = AccessGuard(db, unlimited)
        decision = await guard.check(1)
        assert decision.allowed is True
        assert decision.remaining == -1
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Album buffer
# ---------------------------------------------------------------------------


def _album_item(user_id: int = 1) -> AlbumItem:
    return AlbumItem(
        user_id=user_id,
        chat_id=user_id,
        media=MediaRef(file_id="f", file_unique_id="u", kind="image", file_name="a.jpg"),
        message=SimpleNamespace(message_id=1),
        language="en",
    )


async def test_album_buffer_debounces_and_flushes_once():
    flushed: list[tuple[str, list[AlbumItem]]] = []
    done = asyncio.Event()

    async def on_flush(group_id, items):
        flushed.append((group_id, list(items)))
        done.set()

    buffer = AlbumBuffer(debounce=0.02, max_items=3, on_flush=on_flush)
    accepted, count = await buffer.add("g1", _album_item())
    assert accepted is True and count == 1
    assert buffer.count("g1") == 1
    accepted, count = await buffer.add("g1", _album_item(2))
    assert accepted is True and count == 2

    await asyncio.wait_for(done.wait(), timeout=2.0)
    assert len(flushed) == 1
    assert flushed[0][0] == "g1"
    assert len(flushed[0][1]) == 2
    assert buffer.count("g1") == 0
    assert await buffer.flush("g1") is False


async def test_album_buffer_respects_max_items_and_shutdown():
    flushed: list[str] = []

    async def on_flush(group_id, items):
        flushed.append(group_id)

    buffer = AlbumBuffer(debounce=5.0, max_items=1, on_flush=on_flush)
    assert (await buffer.add("g", _album_item())) == (True, 1)
    accepted, count = await buffer.add("g", _album_item(2))
    assert accepted is False and count == 1
    assert buffer.count("g") == 1

    await buffer.shutdown()
    assert buffer.count("g") == 0
    assert flushed == []


# ---------------------------------------------------------------------------
# Pipeline / container
# ---------------------------------------------------------------------------


async def test_pipeline_runs_inspect_clean_and_batch(tmp_path):
    settings = build_settings(tmp_path)
    db = Database(tmp_path / "db.sqlite3")
    await db.connect()
    try:
        services = build_services(settings, db)
        data = make_jpeg(xmp=True)
        report = await services.pipeline.inspect(data, "a.jpg")
        assert report.score > 0
        result = await services.pipeline.clean(data, "a.jpg", CleanOptions())
        assert result.verified is True
        assert result.score_after == 0
        batch = await services.pipeline.process_images(
            [("a.jpg", data), ("clean.jpg", make_clean_jpeg())], CleanOptions()
        )
        assert batch.cleaned_count == 2
    finally:
        await db.close()


async def test_clean_options_from_tolerates_corrupt_rows():
    bad = UserSettings(mode="nope", output_format="bmp", quality=50, report_card=False, language="en")
    options = clean_options_from(bad)
    assert options.mode.value == "standard"
    assert options.output_format.value == "original"
    assert options.quality == 92
    assert options.report_card is False

    good = UserSettings(mode="location", output_format="png", quality=85, report_card=True, language="hi")
    options = clean_options_from(good)
    assert options.mode.value == "location"
    assert options.output_format.value == "png"
    assert options.quality == 85
    assert options.report_card is True


# ---------------------------------------------------------------------------
# i18n
# ---------------------------------------------------------------------------


def test_translation_catalogs_have_identical_keys_and_placeholders():
    import json
    import re
    from pathlib import Path

    directory = Path(__file__).resolve().parents[1] / "bot" / "i18n"
    en = json.loads((directory / "en.json").read_text(encoding="utf-8"))
    hi = json.loads((directory / "hi.json").read_text(encoding="utf-8"))
    assert set(en) == set(hi)
    placeholders = re.compile(r"\{[a-z_]+\}")
    for key in en:
        assert set(placeholders.findall(en[key])) == set(placeholders.findall(hi[key])), key
        assert en[key].strip() and hi[key].strip(), key


def test_translator_lookup_fallback_and_normalisation():
    tr = get_translator()
    assert tr.normalize("hi-IN") == "hi"
    assert tr.normalize("fr") == "en"
    assert tr.normalize(None) == "en"
    assert tr.has("en", "btn.clean") is True
    assert tr.has("hi", "btn.clean") is True
    assert tr.t("en", "settings.saved") == "Saved"
    assert tr.t("hi", "settings.saved") == "सेव हो गया"
    assert tr.t("hi", "btn.clean").startswith("◆")
    assert tr.t("en", "missing.key") == "missing.key"
    assert "CLEANROOM" in tr.t("en", "start.body")
    assert "सेटिंग्स" in tr.t("hi", "settings.title")


def test_translator_handles_missing_catalog_directory(tmp_path):
    tr = Translator(tmp_path)
    assert tr.t("en", "btn.clean") == "btn.clean"


# ---------------------------------------------------------------------------
# Formatting & media detection
# ---------------------------------------------------------------------------


def test_formatting_helpers():
    assert human_size(0) == "0 B"
    assert human_size(1023) == "1023 B"
    assert human_size(1024) == "1.0 KB"
    assert human_size(5 * 1024 * 1024) == "5.0 MB"
    assert human_size(-5) == "0 B"

    assert human_duration(0.5) == "500 ms"
    assert human_duration(12.34) == "12.3 s"
    assert human_duration(90) == "1m 30s"
    assert human_duration(3 * 3600 + 5 * 60) == "3h 05m"
    assert human_duration(2 * 86400 + 3600) == "2d 01h"
    assert humanize_uptime(90) == "1m 30s"
    assert format_clock(90) == "1:30"
    assert format_clock(-3) == "0:00"

    assert iso_now().endswith("Z") and len(iso_now()) == 20
    assert len(today_utc()) == 10
    fixed = datetime(2026, 12, 20, 23, 30, 0, tzinfo=timezone.utc)
    assert seconds_until_utc_midnight(fixed) == pytest.approx(1800.0)
    assert seconds_until_utc_midnight(datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)) == pytest.approx(86400.0)


def test_detect_media_photo_document_and_unknown():
    photo = SimpleNamespace(
        message_id=7,
        photo=[
            SimpleNamespace(file_id="small", file_unique_id="s", file_size=10, width=10, height=10),
            SimpleNamespace(file_id="large", file_unique_id="l", file_size=99, width=80, height=60),
        ],
    )
    ref = detect_media(photo)
    assert ref is not None
    assert ref.kind == "photo"
    assert ref.file_id == "large"
    assert ref.telegram_compressed is True
    assert ref.file_name == "telegram_photo_7.jpg"

    doc = SimpleNamespace(
        message_id=8,
        photo=None,
        document=SimpleNamespace(
            file_id="zip1",
            file_unique_id="z1",
            file_name="photos.ZIP",
            mime_type="application/zip",
            file_size=500,
        ),
    )
    ref = detect_media(doc)
    assert ref is not None and ref.kind == "zip" and ref.file_name == "photos.ZIP"

    image_doc = SimpleNamespace(
        message_id=9,
        photo=None,
        document=SimpleNamespace(
            file_id="img1",
            file_unique_id="i1",
            file_name="photo.webp",
            mime_type="image/webp",
            file_size=100,
        ),
    )
    ref = detect_media(image_doc)
    assert ref is not None and ref.kind == "image"

    unsupported = SimpleNamespace(
        message_id=10,
        photo=None,
        document=SimpleNamespace(
            file_id="txt", file_unique_id="t", file_name="notes.txt", mime_type="text/plain", file_size=5
        ),
    )
    assert detect_media(unsupported) is None
    assert detect_media(SimpleNamespace(message_id=11, photo=None, document=None)) is None

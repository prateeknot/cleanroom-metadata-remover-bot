"""End-to-end handler tests through the real PTB Bot against a fake Bot API."""

from __future__ import annotations

import asyncio
import io
import json
import time
import zipfile

import pytest

from bot.core.inspector import inspect_bytes
from bot.handlers.commands import (
    about_command,
    batch_command,
    broadcast_command,
    cancel_command,
    clean_command,
    forget_command,
    help_command,
    inspect_command,
    language_command,
    maintenance_command,
    privacy_command,
    settings_command,
    start_command,
    stats_command,
    terms_command,
)
from bot.handlers.errors import error_handler
from bot.handlers.media import handle_album_flush, media_handler, text_handler
from tests.fake_telegram import ADMIN_ID, make_user
from tests.image_factory import make_clean_jpeg, make_jpeg, make_png, make_webp


def _last_text(harness, method="sendMessage"):
    call = harness.server.last_call(method)
    assert call is not None, f"no {method} call captured"
    return call["params"].get("text", "")


async def _wait_until(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condition was not met before timeout")


async def test_start_creates_user_and_sends_menu(harness):
    update = harness.update(harness.factory.message("/start"))
    await start_command(update, harness.context())
    call = harness.server.last_call("sendMessage")
    assert call is not None
    assert "CLEANROOM" in call["params"]["text"]
    assert "reply_markup" in call["params"]
    user = await harness.db.get_user(1001)
    assert user is not None
    assert user.language == "en"


async def test_start_hindi_locale(harness):
    payload = harness.factory.message("/start", user=make_user(2002, language_code="hi-IN"))
    await start_command(harness.update(payload), harness.context())
    assert "मेटाडेटा" in _last_text(harness)
    user = await harness.db.get_user(2002)
    assert user.language == "hi"


async def test_clean_document_end_to_end(harness):
    data = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    payload = harness.factory.document("file_clean_1", data, file_name="holiday.jpg")
    await media_handler(harness.update(payload), harness.context())

    documents = harness.server.calls_of("sendDocument")
    assert len(documents) == 1
    upload = documents[0]["files"]["document"]
    assert upload["filename"].startswith("clean_holiday")
    cleaned = upload["content"]
    report = inspect_bytes(cleaned, "clean.jpg")
    assert report.score == 0
    assert [seg.name for seg in report.metadata_segments] == ["APP2 ICC"]

    photos = harness.server.calls_of("sendPhoto")
    assert len(photos) == 1
    assert photos[0]["files"]["photo"]["content"][:8] == b"\x89PNG\r\n\x1a\n"

    stats = await harness.db.stats()
    assert stats.total_files == 1
    assert stats.cleans == 1
    assert stats.total_bytes_out > 0


async def test_inspect_document_returns_report_without_modifying(harness):
    data = make_jpeg(xmp=True)
    ctx = harness.context()
    await inspect_command(harness.update(harness.factory.message("/inspect")), ctx)
    payload2 = harness.factory.document("file_inspect_2", data, file_name="secret.jpg")
    await media_handler(harness.update(payload2), ctx)

    messages = harness.server.calls_of("sendMessage")
    assert any("INSPECTION REPORT" in m["params"]["text"] for m in messages)
    assert any("GPS coordinates" in m["params"]["text"] for m in messages)
    assert harness.server.calls_of("sendDocument") == []
    assert len(harness.server.calls_of("sendPhoto")) == 1
    stats = await harness.db.stats()
    assert stats.inspections == 1
    assert stats.total_files == 0


async def test_photo_message_explains_compression(harness):
    payload = harness.factory.photo("photo_1", make_clean_jpeg())
    await media_handler(harness.update(payload), harness.context())
    docs = harness.server.calls_of("sendDocument")
    assert len(docs) == 1
    caption = docs[0]["params"].get("caption", "")
    assert "Already clean" in caption
    assert "File" in caption


async def test_help_privacy_about_settings_language(harness):
    for command, expected in (
        (help_command, "HOW IT WORKS"),
        (privacy_command, "PRIVACY POLICY"),
        (terms_command, "TERMS OF SERVICE"),
        (about_command, "ABOUT"),
        (settings_command, "SETTINGS"),
        (language_command, "SETTINGS"),
    ):
        harness.server.clear()
        update = harness.update(harness.factory.message("/x"))
        await command(update, harness.context())
        text = _last_text(harness)
        assert expected in text
        assert "reply_markup" in harness.server.last_call("sendMessage")["params"]


async def test_batch_command_and_cancel(harness):
    update = harness.update(harness.factory.message("/batch"))
    await batch_command(update, harness.context())
    assert "Batch mode" in _last_text(harness)

    ctx = harness.context(user_data={"pending_action": "inspect"})
    await cancel_command(harness.update(harness.factory.message("/cancel")), ctx)
    assert ctx.user_data["pending_action"] == "clean"


async def test_text_handler_guides_user(harness):
    update = harness.update(harness.factory.message("hello there"))
    await text_handler(update, harness.context())
    assert "Send a photo" in _last_text(harness)

    harness.server.clear()
    update = harness.update(harness.factory.message("/unknown"))
    await text_handler(update, harness.context())
    assert "Unknown command" in _last_text(harness)


async def test_unsupported_document(harness):
    payload = harness.factory.document(
        "file_txt", b"just text", file_name="notes.txt", mime_type="text/plain"
    )
    await media_handler(harness.update(payload), harness.context())
    assert "not supported" in _last_text(harness)


async def test_inspect_reply_command(harness):
    photo = make_jpeg(xmp=False)
    original = harness.factory.document("file_reply_1", photo, file_name="reply.jpg")["message"]
    update = harness.update(harness.factory.message("/inspect", reply_to=original))
    await inspect_command(update, harness.context())
    messages = harness.server.calls_of("sendMessage")
    assert any("INSPECTION REPORT" in m["params"]["text"] for m in messages)
    assert len(harness.server.calls_of("sendPhoto")) == 1


async def test_clean_reply_without_media(harness):
    plain = harness.factory.message("hello")["message"]
    update = harness.update(harness.factory.message("/clean", reply_to=plain))
    await clean_command(update, harness.context())
    assert "Reply to an image" in _last_text(harness)


async def test_album_is_batched_into_zip(harness):
    first = harness.factory.document(
        "album_1", make_jpeg(xmp=True), file_name="one.jpg", media_group_id="grp_1"
    )
    second = harness.factory.document(
        "album_2", make_png(xmp=True), file_name="two.png", mime_type="image/png", media_group_id="grp_1"
    )
    await media_handler(harness.update(first), harness.context())
    await media_handler(harness.update(second), harness.context())
    # Debounce is 0.05s in tests; wait for the background flush task.
    await _wait_until(lambda: len(harness.server.calls_of("sendDocument")) == 1)
    await _wait_until(lambda: len(harness.server.calls_of("sendPhoto")) == 1)

    docs = harness.server.calls_of("sendDocument")
    assert len(docs) == 1
    upload = docs[0]["files"]["document"]
    assert upload["filename"] == "cleanroom_album.zip"
    with zipfile.ZipFile(io.BytesIO(upload["content"])) as bundle:
        names = set(bundle.namelist())
        assert "report/manifest.json" in names
        assert "report/report.html" in names
        cleaned_names = [n for n in names if n.startswith("cleaned/")]
        assert len(cleaned_names) == 2
        for name in cleaned_names:
            assert inspect_bytes(bundle.read(name), name).score == 0
    assert len(harness.server.calls_of("sendPhoto")) == 1
    stats = await harness.db.stats()
    assert stats.total_files == 2
    assert stats.batches == 1


async def test_zip_upload_is_cleaned(harness):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("trip/a.jpg", make_jpeg(xmp=True))
        bundle.writestr("trip/b.webp", make_webp(xmp=True))
        bundle.writestr("readme.txt", b"hello")
    payload = harness.factory.document(
        "zip_1", archive.getvalue(), file_name="trip.zip", mime_type="application/zip"
    )
    await media_handler(harness.update(payload), harness.context())

    docs = harness.server.calls_of("sendDocument")
    assert len(docs) == 1
    upload = docs[0]["files"]["document"]
    assert upload["filename"] == "clean_trip.zip"
    with zipfile.ZipFile(io.BytesIO(upload["content"])) as bundle:
        names = bundle.namelist()
        assert "cleaned/clean_a.jpg" in names
        assert "cleaned/clean_b.webp" in names
        manifest = bundle.read("report/manifest.json").decode("utf-8")
        assert '"cleaned": 2' in manifest
    assert "Archive cleaned" in docs[0]["params"].get("caption", "")
    assert len(harness.server.calls_of("sendPhoto")) == 1


async def test_invalid_zip_message(harness):
    payload = harness.factory.document(
        "zip_bad", b"not a zip", file_name="bad.zip", mime_type="application/zip"
    )
    await media_handler(harness.update(payload), harness.context())
    assert "valid ZIP" in _last_text(harness)


async def test_settings_callbacks_update_database(harness):
    from bot.handlers.callbacks import callback_router

    await harness.db.upsert_user(1001, "rahul", "Rahul", "en")
    await harness.db.get_settings(1001)

    for data in ("set:mode:strict", "set:format:webp", "set:quality:100", "set:report:off"):
        update = harness.update(harness.factory.callback(data))
        ctx = harness.context()
        await callback_router(update, ctx)
    settings = await harness.db.get_settings(1001)
    assert settings.mode == "strict"
    assert settings.output_format == "webp"
    assert settings.quality == 100
    assert settings.report_card is False
    answers = harness.server.calls_of("answerCallbackQuery")
    assert len(answers) == 4
    edits = harness.server.calls_of("editMessageText")
    assert len(edits) == 4
    assert "Strict" in edits[-1]["params"]["text"]


async def test_language_callback_switches_language(harness):
    from bot.handlers.callbacks import callback_router

    update = harness.update(harness.factory.callback("set:lang:hi"))
    await callback_router(update, harness.context())
    settings = await harness.db.get_settings(1001)
    assert settings.language == "hi"
    edits = harness.server.calls_of("editMessageText")
    assert "सेटिंग्स" in edits[-1]["params"]["text"]

    harness.server.clear()
    update = harness.update(harness.factory.callback("menu:home"))
    await callback_router(update, harness.context())
    assert "मेटाडेटा" in harness.server.last_call("editMessageText")["params"]["text"]


async def test_menu_callbacks_and_expired(harness):
    from bot.handlers.callbacks import callback_router

    await harness.db.upsert_user(1001, "rahul", "Rahul", "en")
    ctx = harness.context()
    for action, expected in (
        ("inspect", "Inspect mode"),
        ("clean", "Clean mode"),
        ("batch", "Batch mode"),
        ("settings", "SETTINGS"),
        ("privacy", "PRIVACY POLICY"),
        ("help", "HOW IT WORKS"),
        ("home", "CLEANROOM"),
    ):
        harness.server.clear()
        update = harness.update(harness.factory.callback(f"menu:{action}"))
        await callback_router(update, ctx)
        edits = harness.server.calls_of("editMessageText")
        assert len(edits) == 1
        assert expected in edits[0]["params"]["text"]

    harness.server.clear()
    await callback_router(harness.update(harness.factory.callback("bogus")), ctx)
    answers = harness.server.calls_of("answerCallbackQuery")
    assert answers and "expired" in answers[0]["params"].get("text", "").lower()


async def test_quota_blocks_cleaning_but_not_inspection(harness):
    # Limit is configured to 1 file per day for this test.
    harness.settings.free_daily_limit = 1
    harness.services.guard.config = harness.settings
    payload = harness.factory.document("q1", make_jpeg(), file_name="q1.jpg")
    await media_handler(harness.update(payload), harness.context())
    assert len(harness.server.calls_of("sendDocument")) == 1

    harness.server.clear()
    payload2 = harness.factory.document("q2", make_jpeg(), file_name="q2.jpg")
    await media_handler(harness.update(payload2), harness.context())
    assert harness.server.calls_of("sendDocument") == []
    assert "Daily limit reached" in _last_text(harness)

    harness.server.clear()
    ctx = harness.context(user_data={"pending_action": "inspect"})
    payload3 = harness.factory.document("q3", make_jpeg(), file_name="q3.jpg")
    await media_handler(harness.update(payload3), ctx)
    assert harness.server.calls_of("sendDocument") == []
    assert len(harness.server.calls_of("sendPhoto")) == 1


async def test_cooldown_blocks_rapid_requests(harness):
    harness.settings.cooldown_seconds = 30.0
    harness.services.guard.config = harness.settings
    payload = harness.factory.document("c1", make_jpeg(), file_name="c1.jpg")
    await media_handler(harness.update(payload), harness.context())
    harness.server.clear()
    payload2 = harness.factory.document("c2", make_jpeg(), file_name="c2.jpg")
    await media_handler(harness.update(payload2), harness.context())
    assert harness.server.calls_of("sendDocument") == []
    assert "try again" in _last_text(harness).lower()


async def test_maintenance_blocks_users_but_not_admins(harness):
    await harness.db.set_flag("maintenance", "1")
    user_payload = harness.factory.document("m1", make_jpeg(), file_name="m1.jpg")
    await media_handler(harness.update(user_payload), harness.context())
    assert "maintenance" in _last_text(harness).lower()
    assert harness.server.calls_of("sendDocument") == []

    harness.server.clear()
    admin_payload = harness.factory.document(
        "m2", make_jpeg(), file_name="m2.jpg", user=make_user(ADMIN_ID)
    )
    await media_handler(harness.update(admin_payload), harness.context())
    assert len(harness.server.calls_of("sendDocument")) == 1


async def test_animated_image_is_rejected(harness):
    from tests.image_factory import make_animated_webp

    payload = harness.factory.document(
        "anim_1", make_animated_webp(), file_name="anim.webp", mime_type="image/webp"
    )
    await media_handler(harness.update(payload), harness.context())
    assert "Animated images are not supported" in _last_text(harness)
    assert harness.server.calls_of("sendDocument") == []


async def test_corrupt_image_is_rejected(harness):
    payload = harness.factory.document(
        "bad_1", b"\xff\xd8\xff\xe0broken", file_name="broken.jpg", mime_type="image/jpeg"
    )
    await media_handler(harness.update(payload), harness.context())
    assert "could not decode" in _last_text(harness)


async def test_file_too_large_message(harness):
    harness.settings.max_file_bytes = 2048
    harness.services.guard.config = harness.settings
    big = make_jpeg(width=400, height=300, quality=95)
    assert len(big) > 2048
    payload = harness.factory.document("big_1", big, file_name="big.jpg")
    await media_handler(harness.update(payload), harness.context())
    assert "too large" in _last_text(harness)


async def test_admin_commands(harness):
    admin = make_user(ADMIN_ID, first_name="Admin")
    # Non-admin is denied.
    update = harness.update(harness.factory.message("/stats", user=make_user(1001)))
    await stats_command(update, harness.context())
    assert "administrators" in _last_text(harness)

    # Seed a user, then check stats as admin.
    await harness.db.upsert_user(1001, "rahul", "Rahul", "en")
    harness.server.clear()
    update = harness.update(harness.factory.message("/stats", user=admin))
    await stats_command(update, harness.context())
    text = _last_text(harness)
    assert "OPERATIONS" in text
    assert "Users: 2" in text

    harness.server.clear()
    update = harness.update(harness.factory.message("/maintenance on", user=admin))
    await maintenance_command(update, harness.context(args=["on"]))
    assert "now ON" in _last_text(harness)
    assert await harness.db.get_flag("maintenance") == "1"

    harness.server.clear()
    update = harness.update(harness.factory.message("/maintenance off", user=admin))
    await maintenance_command(update, harness.context(args=["off"]))
    assert "now OFF" in _last_text(harness)
    assert await harness.db.get_flag("maintenance") == "0"

    harness.server.clear()
    update = harness.update(harness.factory.message("/broadcast", user=admin))
    await broadcast_command(update, harness.context(args=[]))
    assert "Usage" in _last_text(harness)

    harness.server.clear()
    update = harness.update(harness.factory.message("/broadcast hello", user=admin))
    await broadcast_command(update, harness.context(args=["hello", "everyone"]))
    sent_texts = [c["params"]["text"] for c in harness.server.calls_of("sendMessage")]
    assert "hello everyone" in sent_texts
    assert "Broadcast sent to 2 users" in _last_text(harness)


async def test_error_handler_notifies_user(harness):
    await harness.db.upsert_user(1001, "rahul", "Rahul", "hi")
    update = harness.update(harness.factory.message("boom"))
    ctx = harness.context(error=RuntimeError("kaboom"))
    await error_handler(update, ctx)
    assert "कुछ गड़बड़" in _last_text(harness)


async def test_guard_check_without_user_record(harness):
    # Sending a file without /start still upserts the user through media_handler.
    payload = harness.factory.document("fresh_1", make_jpeg(), file_name="fresh.jpg")
    await media_handler(harness.update(payload), harness.context())
    assert await harness.db.get_user(1001) is not None


async def test_forget_command_requires_confirmation_and_erases_data(harness):
    from bot.handlers.callbacks import callback_router

    await harness.db.upsert_user(1001, "rahul", "Rahul", "en")
    await harness.db.record_usage(1001, "clean", files=1, bytes_in=100, bytes_out=50)
    update = harness.update(harness.factory.message("/forget"))
    await forget_command(update, harness.context())

    call = harness.server.last_call("sendMessage")
    assert call is not None
    assert "Delete stored data" in call["params"]["text"]
    markup = json.loads(call["params"]["reply_markup"])["inline_keyboard"]
    assert markup[0][0]["callback_data"] == "forget:yes"
    assert markup[0][1]["callback_data"] == "forget:no"
    # Nothing is deleted until the user confirms.
    assert await harness.db.get_user(1001) is not None

    harness.server.clear()
    await callback_router(harness.update(harness.factory.callback("forget:yes")), harness.context())
    assert await harness.db.get_user(1001) is None
    assert await harness.db.count_files_today(1001) == 0
    assert "Stored data deleted" in harness.server.last_call("editMessageText")["params"]["text"]
    assert harness.server.last_call("answerCallbackQuery") is not None


async def test_forget_cancel_keeps_stored_data(harness):
    from bot.handlers.callbacks import callback_router

    await harness.db.upsert_user(1001, "rahul", "Rahul", "en")
    await harness.db.record_usage(1001, "clean", files=2)
    await callback_router(harness.update(harness.factory.callback("forget:no")), harness.context())
    assert await harness.db.get_user(1001) is not None
    assert await harness.db.count_files_today(1001) == 2
    assert "Nothing was deleted" in harness.server.last_call("editMessageText")["params"]["text"]


async def test_terms_command_localises_and_shows_limits(harness):
    await harness.db.upsert_user(1001, "rahul", "Rahul", "hi")
    update = harness.update(harness.factory.message("/terms"))
    await terms_command(update, harness.context())
    text = _last_text(harness)
    assert "सेवा की शर्तें" in text
    assert "30" in text and "25" in text
    assert "CSAM" in text

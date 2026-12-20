"""Media handling: single files, ZIP archives and Telegram albums."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from telegram.error import TelegramError

from bot.core.batch import BatchProcessor
from bot.core.errors import BatchError, CleanroomError, FileTooLargeError
from bot.core.models import BatchResult, CleanResult, InspectionReport, MediaRef
from bot.core.report_card import render_batch_card, render_report_card
from bot.handlers.common import deny_text, is_admin, load_user, pending_action
from bot.keyboards import main_menu
from bot.services.album import AlbumItem
from bot.services.container import Services, clean_options_from
from bot.services.telegram_io import detect_media, download_bytes, send_card, send_document
from bot.utils.formatting import human_size
from bot.utils.report_text import (
    batch_caption,
    batch_card_caption,
    card_caption,
    clean_caption,
    format_inspection_text,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


async def media_handler(update, context) -> None:
    message = update.effective_message
    services, user, settings = await load_user(update, context)
    language = settings.language
    tr = services.translator
    media = detect_media(message)
    if media is None:
        if getattr(message, "document", None) is not None:
            await message.reply_text(tr.t(language, "media.unsupported"), parse_mode="HTML")
        else:
            await message.reply_text(
                tr.t(language, "media.need_file"),
                reply_markup=main_menu(language, tr),
                parse_mode="HTML",
            )
        return
    await process_media(
        update,
        context,
        services=services,
        user=user,
        settings=settings,
        media=media,
        source=message,
    )


async def text_handler(update, context) -> None:
    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    message = update.effective_message
    text = (getattr(message, "text", "") or "").strip()
    if text.startswith("/"):
        await message.reply_text(tr.t(language, "errors.unknown_command"), parse_mode="HTML")
        return
    await message.reply_text(
        tr.t(language, "media.need_file"),
        reply_markup=main_menu(language, tr),
        parse_mode="HTML",
    )


async def process_media(
    update,
    context,
    *,
    services: Services,
    user,
    settings,
    media: MediaRef,
    source,
    action_override: str | None = None,
) -> None:
    message = update.effective_message
    language = settings.language
    tr = services.translator
    config = services.config

    group_id = getattr(source, "media_group_id", None)
    if group_id and media.kind in ("photo", "image") and services.album is not None:
        item = AlbumItem(
            user_id=user.user_id,
            chat_id=getattr(source, "chat_id", user.user_id),
            media=media,
            message=source,
            language=language,
        )
        accepted, _count = await services.album.add(group_id, item)
        if not accepted:
            await message.reply_text(
                tr.t(
                    language,
                    "media.album_limit",
                    max_files=min(services.album.max_items, config.max_batch_files),
                ),
                parse_mode="HTML",
            )
        return

    action = action_override or pending_action(context)
    if media.kind == "zip":
        action = "batch_zip"

    decision = await services.guard.check(
        user.user_id,
        is_admin=is_admin(services, user.user_id),
        cost=1,
        enforce_quota=action != "inspect",
    )
    if not decision.allowed:
        await message.reply_text(deny_text(services, language, decision), parse_mode="HTML")
        return
    services.guard.record(user.user_id)

    try:
        data = await download_bytes(context.bot, media.file_id, max_bytes=config.max_file_bytes)
    except FileTooLargeError:
        await message.reply_text(
            tr.t(
                language,
                "media.too_large",
                size=human_size(media.file_size or config.max_file_bytes),
                limit=human_size(config.max_file_bytes),
            ),
            parse_mode="HTML",
        )
        return
    except TelegramError:
        logger.exception("file download failed")
        await message.reply_text(tr.t(language, "media.generic_error"), parse_mode="HTML")
        return
    if not data:
        await message.reply_text(tr.t(language, "media.empty"), parse_mode="HTML")
        return

    if action == "inspect":
        await _run_inspect(services, user, settings, message, data, media)
    elif action == "batch_zip":
        await _run_zip(services, user, settings, message, data, media)
    else:
        await _run_clean(services, user, settings, message, data, media)


# ---------------------------------------------------------------------------
# Single-file actions
# ---------------------------------------------------------------------------


async def _run_inspect(services, user, settings, message, data: bytes, media: MediaRef) -> None:
    language = settings.language
    tr = services.translator
    try:
        report = await services.pipeline.inspect(
            data, media.file_name, telegram_compressed=media.telegram_compressed
        )
    except CleanroomError as exc:
        await message.reply_text(user_error_text(services, language, exc), parse_mode="HTML")
        return

    await message.reply_text(format_inspection_text(report, language, tr), parse_mode="HTML")
    await services.db.record_usage(user.user_id, "inspect", files=0, bytes_in=len(data), bytes_out=0)
    if settings.report_card and services.config.report_card_enabled:
        await _send_card(message, report, None, language, services)


async def _run_clean(services, user, settings, message, data: bytes, media: MediaRef) -> None:
    language = settings.language
    tr = services.translator
    options = clean_options_from(settings)
    try:
        result = await services.pipeline.clean(
            data,
            media.file_name,
            options,
            telegram_compressed=media.telegram_compressed,
        )
    except CleanroomError as exc:
        await message.reply_text(user_error_text(services, language, exc), parse_mode="HTML")
        return

    caption = clean_caption(result, language, tr)
    if media.telegram_compressed and "already_clean" in result.warnings:
        caption = caption[:700] + "\n\n<i>" + tr.t(language, "media.photo_note") + "</i>"
    await send_document(message, result.data, result.filename, caption)
    await services.db.record_usage(
        user.user_id,
        "clean",
        files=1,
        bytes_in=len(data),
        bytes_out=len(result.data),
    )
    if settings.report_card and services.config.report_card_enabled and result.source_report is not None:
        await _send_card(message, result.source_report, result, language, services)


async def _run_zip(services, user, settings, message, data: bytes, media: MediaRef) -> None:
    language = settings.language
    tr = services.translator
    options = clean_options_from(settings)
    try:
        batch = await services.pipeline.process_zip(data, media.file_name, options)
    except BatchError as exc:
        await message.reply_text(batch_error_text(services, language, exc), parse_mode="HTML")
        return
    except CleanroomError as exc:
        await message.reply_text(user_error_text(services, language, exc), parse_mode="HTML")
        return

    await send_document(
        message,
        batch.zip_bytes,
        batch.zip_filename,
        batch_caption(batch, language, tr, from_zip=True),
    )
    await services.db.record_usage(
        user.user_id,
        "batch_zip",
        files=batch.cleaned_count,
        bytes_in=len(data),
        bytes_out=len(batch.zip_bytes),
    )
    if settings.report_card and services.config.report_card_enabled:
        await _send_batch_card(message, batch, language, services)


async def _send_card(
    message,
    report: InspectionReport,
    result: CleanResult | None,
    language: str,
    services: Services,
) -> None:
    try:
        card = await asyncio.to_thread(render_report_card, report, result)
        await send_card(
            message,
            card,
            caption=card_caption(report, result, language, services.translator),
        )
    except Exception:  # noqa: BLE001 - a failed card must not fail the job
        logger.exception("report card rendering failed")


async def _send_batch_card(message, batch: BatchResult, language: str, services: Services) -> None:
    try:
        card = await asyncio.to_thread(render_batch_card, batch)
        await send_card(
            message,
            card,
            caption=batch_card_caption(batch, language, services.translator),
        )
    except Exception:  # noqa: BLE001
        logger.exception("batch card rendering failed")


# ---------------------------------------------------------------------------
# Album flush
# ---------------------------------------------------------------------------


async def handle_album_flush(bot: Any, services: Services, group_id: str, items: list[AlbumItem]) -> None:
    """Process a buffered album once the debounce window closes."""
    if not items:
        return
    first = items[0]
    user_id = first.user_id
    settings = await services.db.get_settings(user_id)
    language = settings.language
    tr = services.translator
    config = services.config
    message = first.message

    decision = await services.guard.check(
        user_id,
        is_admin=is_admin(services, user_id),
        cost=len(items),
        enforce_quota=True,
    )
    if not decision.allowed:
        await message.reply_text(deny_text(services, language, decision), parse_mode="HTML")
        return
    services.guard.record(user_id)

    images: list[tuple[str, bytes]] = []
    bytes_in = 0
    for item in items:
        try:
            data = await download_bytes(bot, item.media.file_id, max_bytes=config.max_file_bytes)
        except FileTooLargeError:
            continue
        except TelegramError:
            logger.exception("album item download failed")
            continue
        if data:
            images.append((item.media.file_name, data))
            bytes_in += len(data)

    if not images:
        await message.reply_text(tr.t(language, "media.generic_error"), parse_mode="HTML")
        return

    try:
        batch = await services.pipeline.process_images(
            images, clean_options_from(settings), bundle_name="album"
        )
    except BatchError as exc:
        if exc.code == "too_many_files":
            text = tr.t(
                language,
                "media.album_limit",
                max_files=min(10, config.max_batch_files),
            )
        else:
            text = batch_error_text(services, language, exc)
        await message.reply_text(text, parse_mode="HTML")
        return
    except CleanroomError as exc:
        await message.reply_text(user_error_text(services, language, exc), parse_mode="HTML")
        return

    await send_document(
        message,
        batch.zip_bytes,
        batch.zip_filename,
        batch_caption(batch, language, tr),
    )
    await services.db.record_usage(
        user_id,
        "batch_album",
        files=batch.cleaned_count,
        bytes_in=bytes_in,
        bytes_out=len(batch.zip_bytes),
    )
    if settings.report_card and config.report_card_enabled:
        await _send_batch_card(message, batch, language, services)


# ---------------------------------------------------------------------------
# Error text mapping
# ---------------------------------------------------------------------------


def user_error_text(services: Services, language: str, exc: CleanroomError) -> str:
    tr = services.translator
    config = services.config
    code = getattr(exc, "code", "")
    if code == "animated_image":
        return tr.t(language, "media.animated")
    if code == "unsupported_format":
        return tr.t(language, "media.unsupported")
    if code == "image_too_large":
        return tr.t(
            language,
            "media.image_too_large",
            pixels=getattr(exc, "detail", "") or "?",
            limit=max(1, config.max_image_pixels // 1_000_000),
        )
    if code == "output_too_large":
        return tr.t(language, "media.output_too_large")
    if code == "verification_failed":
        return tr.t(language, "media.verification_failed")
    if code == "corrupt_image":
        return tr.t(language, "media.corrupt")
    return tr.t(language, "media.generic_error")


def batch_error_text(services: Services, language: str, exc: BatchError) -> str:
    tr = services.translator
    config = services.config
    if exc.code == "invalid_zip":
        return tr.t(language, "media.zip_invalid")
    if exc.code == "no_images_in_zip":
        return tr.t(language, "media.zip_empty")
    if exc.code == "too_many_files":
        return tr.t(
            language,
            "media.zip_too_many",
            count=getattr(exc, "detail", "") or "?",
            limit=config.max_batch_files,
        )
    if exc.code == "zip_too_large":
        return tr.t(
            language,
            "media.zip_too_large",
            limit=human_size(config.max_zip_total_bytes),
        )
    if exc.code == "no_valid_images":
        return tr.t(language, "media.zip_no_valid")
    return tr.t(language, "media.generic_error")

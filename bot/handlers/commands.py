"""Command handlers."""

from __future__ import annotations

import asyncio
import logging
import time

from telegram.error import Forbidden, RetryAfter, TelegramError

from bot.handlers.common import (
    about_text,
    deny_text,
    help_text,
    home_text,
    is_admin,
    load_user,
    privacy_text,
    set_pending,
    terms_text,
)
from bot.keyboards import back_menu, forget_menu, language_menu, main_menu, settings_menu
from bot.services.telegram_io import detect_media
from bot.utils.formatting import human_duration, human_size
from bot.utils.report_text import settings_text

logger = logging.getLogger(__name__)


async def start_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    language = settings.language
    tr = services.translator
    action = None
    args = getattr(context, "args", None) or []
    if args and args[0].lower() in ("inspect", "clean", "batch"):
        action = args[0].lower()
        set_pending(context, action)
    text = home_text(services, language)
    if action == "inspect":
        text += "\n\n" + tr.t(language, "action.inspect_ready")
    elif action == "clean":
        text += "\n\n" + tr.t(language, "action.clean_ready")
    elif action == "batch":
        text += "\n\n" + tr.t(language, "action.batch_ready")
    await update.effective_message.reply_text(
        text,
        reply_markup=main_menu(language, tr),
        parse_mode="HTML",
    )


async def help_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    await update.effective_message.reply_text(
        help_text(services, settings.language),
        reply_markup=back_menu(settings.language, services.translator),
        parse_mode="HTML",
    )


async def privacy_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    await update.effective_message.reply_text(
        privacy_text(services, settings.language),
        reply_markup=back_menu(settings.language, services.translator),
        parse_mode="HTML",
    )


async def terms_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    await update.effective_message.reply_text(
        terms_text(services, settings.language),
        reply_markup=back_menu(settings.language, services.translator),
        parse_mode="HTML",
    )


async def forget_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    language = settings.language
    await update.effective_message.reply_text(
        services.translator.t(language, "forget.confirm"),
        reply_markup=forget_menu(language, services.translator),
        parse_mode="HTML",
    )


async def about_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    await update.effective_message.reply_text(
        about_text(services, settings.language),
        reply_markup=back_menu(settings.language, services.translator),
        parse_mode="HTML",
    )


async def settings_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    text = f"<b>{tr.t(language, 'settings.title')}</b>\n\n" + settings_text(settings, language, tr)
    await update.effective_message.reply_text(
        text,
        reply_markup=settings_menu(settings, language, tr),
        parse_mode="HTML",
    )


async def language_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    text = f"<b>{tr.t(language, 'settings.title')}</b>\n\n" + settings_text(settings, language, tr)
    await update.effective_message.reply_text(
        text,
        reply_markup=language_menu(settings, language, tr),
        parse_mode="HTML",
    )


async def _mode_command(update, context, action: str) -> None:
    from bot.handlers.media import process_media

    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    message = update.effective_message
    reply = getattr(message, "reply_to_message", None)
    if reply is not None:
        media = detect_media(reply)
        if media is not None:
            await process_media(
                update,
                context,
                services=services,
                user=user,
                settings=settings,
                media=media,
                source=reply,
                action_override=action,
            )
            return
        await message.reply_text(
            tr.t(language, "action.need_media_reply", command=action),
            parse_mode="HTML",
        )
        return

    # Command used as the caption of the media itself.
    own_media = detect_media(message)
    if own_media is not None and own_media.kind != "zip":
        await process_media(
            update,
            context,
            services=services,
            user=user,
            settings=settings,
            media=own_media,
            source=message,
            action_override=action,
        )
        return

    set_pending(context, action)
    key = "action.inspect_ready" if action == "inspect" else "action.clean_ready"
    await message.reply_text(
        tr.t(language, key),
        reply_markup=back_menu(language, tr),
        parse_mode="HTML",
    )


async def inspect_command(update, context) -> None:
    await _mode_command(update, context, "inspect")


async def clean_command(update, context) -> None:
    await _mode_command(update, context, "clean")


async def batch_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    await update.effective_message.reply_text(
        tr.t(language, "action.batch_ready"),
        reply_markup=back_menu(language, tr),
        parse_mode="HTML",
    )


async def cancel_command(update, context) -> None:
    services, user, settings = await load_user(update, context)
    tr = services.translator
    language = settings.language
    set_pending(context, "clean")
    await update.effective_message.reply_text(
        tr.t(language, "action.cancelled"),
        reply_markup=main_menu(language, tr),
    )


# ---------------------------------------------------------------------------
# Admin commands
# ---------------------------------------------------------------------------


async def _require_admin(update, context):
    services, user, settings = await load_user(update, context)
    if not is_admin(services, user.user_id):
        await update.effective_message.reply_text(
            services.translator.t(settings.language, "errors.admin_only")
        )
        return None
    return services, user, settings


async def stats_command(update, context) -> None:
    result = await _require_admin(update, context)
    if result is None:
        return
    services, user, settings = result
    tr = services.translator
    language = settings.language
    stats = await services.db.stats()
    maintenance = await services.guard.is_maintenance()
    text = tr.t(
        language,
        "admin.stats",
        users=stats.total_users,
        active=stats.active_today,
        blocked=stats.blocked_users,
        files=stats.total_files,
        inspections=stats.inspections,
        batches=stats.batches,
        bytes_in=human_size(stats.total_bytes_in),
        bytes_out=human_size(stats.total_bytes_out),
        uptime=human_duration(time.monotonic() - services.started_at),
        maintenance="ON" if maintenance else "OFF",
    )
    await update.effective_message.reply_text(text, parse_mode="HTML")


async def broadcast_command(update, context) -> None:
    result = await _require_admin(update, context)
    if result is None:
        return
    services, user, settings = result
    tr = services.translator
    language = settings.language
    message = update.effective_message
    text = " ".join(getattr(context, "args", None) or []).strip()
    if not text:
        await message.reply_text(tr.t(language, "errors.broadcast_usage"), parse_mode="HTML")
        return

    sent = 0
    failed = 0
    for chat_id in await services.db.all_user_ids():
        try:
            await context.bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
            sent += 1
        except Forbidden:
            await services.db.set_blocked(chat_id, True)
            failed += 1
        except RetryAfter as exc:
            delay = exc.retry_after
            seconds = delay.total_seconds() if hasattr(delay, "total_seconds") else float(delay)
            await asyncio.sleep(seconds + 0.1)
            try:
                await context.bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
                sent += 1
            except TelegramError:
                failed += 1
        except TelegramError:
            failed += 1
        await asyncio.sleep(0.02)
    await message.reply_text(tr.t(language, "errors.broadcast_done", sent=sent, failed=failed))


async def maintenance_command(update, context) -> None:
    result = await _require_admin(update, context)
    if result is None:
        return
    services, user, settings = result
    tr = services.translator
    language = settings.language
    message = update.effective_message
    args = getattr(context, "args", None) or []
    mode = args[0].lower() if args else ""
    if mode not in ("on", "off"):
        await message.reply_text(tr.t(language, "errors.maintenance_usage"))
        return
    await services.db.set_flag("maintenance", "1" if mode == "on" else "0")
    key = "errors.maintenance_on" if mode == "on" else "errors.maintenance_off"
    await message.reply_text(tr.t(language, key))

"""Inline-keyboard callback routing."""

from __future__ import annotations

import logging

from bot.constants import CB_FORGET, CB_MENU, CB_SET
from bot.core.models import OutputFormat, PrivacyMode
from bot.handlers.common import (
    answer_callback,
    edit_or_send,
    help_text,
    home_text,
    load_user,
    privacy_text,
    set_pending,
)
from bot.keyboards import back_menu, forget_menu, main_menu, settings_menu
from bot.utils.report_text import settings_text

logger = logging.getLogger(__name__)

_MODES = {mode.value for mode in PrivacyMode}
_FORMATS = {fmt.value for fmt in OutputFormat}
_QUALITIES = {"85", "92", "100"}
_LANGUAGES = {"en", "hi"}


def _settings_page(services, settings) -> str:
    tr = services.translator
    return (
        f"<b>{tr.t(settings.language, 'settings.title')}</b>\n\n"
        + settings_text(settings, settings.language, tr)
    )


async def callback_router(update, context) -> None:
    query = update.callback_query
    services, user, settings = await load_user(update, context)
    language = settings.language
    tr = services.translator
    data = query.data or ""
    try:
        if data.startswith(f"{CB_MENU}:"):
            await _handle_menu(query, context, services, user, settings, data.split(":", 1)[1])
        elif data.startswith(f"{CB_SET}:"):
            await _handle_setting(query, context, services, user, settings, data)
        elif data.startswith(f"{CB_FORGET}:"):
            await _handle_forget(query, context, services, user, settings, data.split(":", 1)[1])
        else:
            await answer_callback(query, tr.t(language, "errors.callback_expired"))
    except Exception:  # noqa: BLE001 - never leave a callback unanswered
        logger.exception("callback failed: %s", data)
        await answer_callback(query, tr.t(language, "errors.generic"))


async def _handle_menu(query, context, services, user, settings, action: str) -> None:
    language = settings.language
    tr = services.translator
    if action == "home":
        await answer_callback(query)
        await edit_or_send(
            query, context, user.user_id, home_text(services, language), main_menu(language, tr)
        )
        return
    if action in ("inspect", "clean"):
        set_pending(context, action)
        key = "action.inspect_ready" if action == "inspect" else "action.clean_ready"
        await answer_callback(query)
        await edit_or_send(query, context, user.user_id, tr.t(language, key), back_menu(language, tr))
        return
    if action == "batch":
        await answer_callback(query)
        await edit_or_send(
            query, context, user.user_id, tr.t(language, "action.batch_ready"), back_menu(language, tr)
        )
        return
    if action == "settings":
        await answer_callback(query)
        await edit_or_send(
            query,
            context,
            user.user_id,
            _settings_page(services, settings),
            settings_menu(settings, language, tr),
        )
        return
    if action == "privacy":
        await answer_callback(query)
        await edit_or_send(
            query, context, user.user_id, privacy_text(services, language), back_menu(language, tr)
        )
        return
    if action == "help":
        await answer_callback(query)
        await edit_or_send(
            query, context, user.user_id, help_text(services, language), back_menu(language, tr)
        )
        return
    await answer_callback(query, tr.t(language, "errors.callback_expired"))


async def _handle_forget(query, context, services, user, settings, action: str) -> None:
    language = settings.language
    tr = services.translator
    if action == "yes":
        await services.db.delete_user(user.user_id)
        await answer_callback(query)
        await edit_or_send(
            query, context, user.user_id, tr.t(language, "forget.done"), main_menu(language, tr)
        )
        return
    await answer_callback(query)
    await edit_or_send(
        query, context, user.user_id, tr.t(language, "forget.cancelled"), main_menu(language, tr)
    )


async def _handle_setting(query, context, services, user, settings, data: str) -> None:
    language = settings.language
    tr = services.translator
    parts = data.split(":")
    if len(parts) != 3:
        await answer_callback(query, tr.t(language, "errors.callback_expired"))
        return
    _, field, value = parts
    updated = settings
    if field == "mode" and value in _MODES:
        updated = settings.with_changes(mode=value)
    elif field == "format" and value in _FORMATS:
        updated = settings.with_changes(output_format=value)
    elif field == "quality" and value in _QUALITIES:
        updated = settings.with_changes(quality=int(value))
    elif field == "report" and value in ("on", "off"):
        updated = settings.with_changes(report_card=value == "on")
    elif field == "lang" and value in _LANGUAGES:
        updated = settings.with_changes(language=value)
    else:
        await answer_callback(query, tr.t(language, "errors.callback_expired"))
        return

    saved = await services.db.update_settings(user.user_id, updated)
    language = saved.language
    await answer_callback(query, tr.t(language, "settings.saved"))
    await edit_or_send(
        query,
        context,
        user.user_id,
        _settings_page(services, saved),
        settings_menu(saved, language, tr),
    )

"""Shared handler helpers: user loading, pending state, safe edits."""

from __future__ import annotations

import html
import logging
import math
from typing import Any

from telegram.error import BadRequest

from bot.constants import PENDING_DEFAULT, PENDING_KEY
from bot.db.repository import UserRecord, UserSettings
from bot.services.access import AccessDecision
from bot.services.container import Services, services_from_context
from bot.utils.formatting import human_duration, human_size

logger = logging.getLogger(__name__)


async def load_user(update: Any, context: Any) -> tuple[Services, UserRecord, UserSettings]:
    """Fetch services, upsert the Telegram user and load settings."""
    services = services_from_context(context)
    tg_user = update.effective_user
    language_hint = getattr(tg_user, "language_code", None) or services.config.default_language
    user = await services.db.upsert_user(
        tg_user.id,
        getattr(tg_user, "username", None),
        getattr(tg_user, "first_name", "") or "",
        language_hint,
    )
    settings = await services.db.get_settings(tg_user.id)
    return services, user, settings


def pending_action(context: Any) -> str:
    data = getattr(context, "user_data", None)
    if data is None:
        return PENDING_DEFAULT
    return data.get(PENDING_KEY, PENDING_DEFAULT)


def set_pending(context: Any, action: str) -> None:
    if getattr(context, "user_data", None) is not None:
        context.user_data[PENDING_KEY] = action


def is_admin(services: Services, user_id: int) -> bool:
    return services.config.is_admin(user_id)


def deny_text(services: Services, language: str, decision: AccessDecision) -> str:
    tr = services.translator
    if decision.reason == "maintenance":
        return tr.t(language, "errors.maintenance")
    if decision.reason == "cooldown":
        return tr.t(language, "errors.cooldown", seconds=f"{max(1, math.ceil(decision.retry_after))}s")
    if decision.reason == "quota":
        return tr.t(
            language,
            "errors.quota",
            limit=decision.limit,
            reset=human_duration(decision.retry_after),
        )
    return tr.t(language, "errors.generic")


async def answer_callback(query: Any, text: str | None = None, *, alert: bool = False) -> None:
    try:
        await query.answer(text or "", show_alert=alert)
    except Exception:  # noqa: BLE001 - expired queries are harmless
        logger.debug("answerCallbackQuery failed", exc_info=True)


async def edit_or_send(
    query: Any,
    context: Any,
    user_id: int,
    text: str,
    reply_markup: Any = None,
) -> None:
    message = getattr(query, "message", None)
    if message is not None:
        try:
            await query.edit_message_text(text=text, reply_markup=reply_markup, parse_mode="HTML")
            return
        except BadRequest as exc:
            if "not modified" in str(exc).lower():
                return
            logger.warning("editMessageText failed: %s", exc)
    await context.bot.send_message(
        chat_id=user_id,
        text=text,
        reply_markup=reply_markup,
        parse_mode="HTML",
    )


# ---------------------------------------------------------------------------
# Shared text builders (used by commands and callbacks)
# ---------------------------------------------------------------------------


def home_text(services: Services, language: str) -> str:
    tr = services.translator
    return tr.t(language, "start.body") + "\n\n" + tr.t(language, "start.hint")


def help_text(services: Services, language: str) -> str:
    cfg = services.config
    tr = services.translator
    return f"<b>{tr.t(language, 'help.title')}</b>\n\n" + tr.t(
        language,
        "help.body",
        max_batch=cfg.max_batch_files,
        max_total=human_size(cfg.max_zip_total_bytes),
        daily=cfg.free_daily_limit,
    )


def privacy_text(services: Services, language: str) -> str:
    tr = services.translator
    return f"<b>{tr.t(language, 'privacy.title')}</b>\n\n" + tr.t(language, "privacy.body")


def terms_text(services: Services, language: str) -> str:
    cfg = services.config
    tr = services.translator
    return f"<b>{tr.t(language, 'terms.title')}</b>\n\n" + tr.t(
        language,
        "terms.body",
        max_batch=cfg.max_batch_files,
        daily=cfg.free_daily_limit,
    )


def about_text(services: Services, language: str) -> str:
    tr = services.translator
    text = f"<b>{tr.t(language, 'about.title')}</b>\n\n" + tr.t(
        language,
        "about.body",
        brand=tr.t(language, "brand.name"),
        version=services.config.version,
    )
    contact = services.config.support_contact
    if contact:
        text += "\n\n" + tr.t(language, "about.support", contact=html.escape(contact))
    return text

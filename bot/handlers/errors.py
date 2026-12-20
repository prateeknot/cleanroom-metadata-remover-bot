"""Global error handler: log everything, tell the user nothing sensitive."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


async def error_handler(update, context) -> None:
    logger.error(
        "unhandled exception while processing update %s",
        getattr(update, "update_id", "?"),
        exc_info=context.error,
    )
    try:
        services = (getattr(context, "bot_data", None) or {}).get("services")
        language = "en"
        if services is not None and update is not None:
            tg_user = getattr(update, "effective_user", None)
            if tg_user is not None:
                try:
                    record = await services.db.get_user(tg_user.id)
                    if record is not None:
                        language = record.language
                except Exception:  # noqa: BLE001
                    pass
        text = (
            services.translator.t(language, "errors.generic")
            if services is not None
            else "Something went wrong. Please try again."
        )
        message = update.effective_message if update is not None else None
        if message is not None:
            await message.reply_text(text)
    except Exception:  # noqa: BLE001 - never raise inside the error handler
        logger.exception("error handler failed")

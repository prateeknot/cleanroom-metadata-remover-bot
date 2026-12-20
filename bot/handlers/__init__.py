"""Handler registration."""

from __future__ import annotations

from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters

from bot.handlers.callbacks import callback_router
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

__all__ = ["register_handlers", "handle_album_flush"]


def register_handlers(application) -> None:
    """Attach every command, callback and media handler to the application."""
    commands = {
        "start": start_command,
        "help": help_command,
        "privacy": privacy_command,
        "terms": terms_command,
        "forget": forget_command,
        "about": about_command,
        "settings": settings_command,
        "language": language_command,
        "lang": language_command,
        "inspect": inspect_command,
        "clean": clean_command,
        "batch": batch_command,
        "cancel": cancel_command,
        "stats": stats_command,
        "broadcast": broadcast_command,
        "maintenance": maintenance_command,
    }
    for name, callback in commands.items():
        application.add_handler(CommandHandler(name, callback))

    application.add_handler(CallbackQueryHandler(callback_router))
    application.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, media_handler))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    application.add_error_handler(error_handler)

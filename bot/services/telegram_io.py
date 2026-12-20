"""Telegram-specific I/O helpers: media detection, downloads, uploads."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from telegram import InputFile

from bot.constants import (
    IMAGE_EXTENSIONS,
    IMAGE_MIME_TYPES,
    TELEGRAM_CAPTION_LIMIT,
    ZIP_EXTENSIONS,
    ZIP_MIME_TYPES,
)
from bot.core.errors import FileTooLargeError
from bot.core.models import MediaRef

logger = logging.getLogger(__name__)


def detect_media(message: Any) -> MediaRef | None:
    """Classify the media attached to a Telegram message."""
    photos = getattr(message, "photo", None)
    if photos:
        best = photos[-1]
        return MediaRef(
            file_id=best.file_id,
            file_unique_id=best.file_unique_id,
            kind="photo",
            file_name=f"telegram_photo_{getattr(message, 'message_id', 0)}.jpg",
            file_size=int(getattr(best, "file_size", 0) or 0),
            mime_type="image/jpeg",
            width=int(getattr(best, "width", 0) or 0),
            height=int(getattr(best, "height", 0) or 0),
            telegram_compressed=True,
        )

    document = getattr(message, "document", None)
    if not document:
        return None

    name = document.file_name or f"document_{getattr(message, 'message_id', 0)}"
    extension = Path(name).suffix.lower()
    mime = (document.mime_type or "").lower()

    if extension in ZIP_EXTENSIONS or mime in ZIP_MIME_TYPES:
        kind = "zip"
    elif extension in IMAGE_EXTENSIONS or mime in IMAGE_MIME_TYPES:
        kind = "image"
    else:
        return None

    return MediaRef(
        file_id=document.file_id,
        file_unique_id=document.file_unique_id,
        kind=kind,
        file_name=name,
        file_size=int(getattr(document, "file_size", 0) or 0),
        mime_type=mime,
        telegram_compressed=False,
    )


async def download_bytes(bot: Any, file_id: str, *, max_bytes: int) -> bytes:
    """Download a Telegram file into memory, enforcing the size ceiling."""
    tg_file = await bot.get_file(file_id)
    declared = int(getattr(tg_file, "file_size", 0) or 0)
    if declared and declared > max_bytes:
        raise FileTooLargeError(f"declared size {declared} exceeds {max_bytes}")
    data = bytes(await tg_file.download_as_bytearray())
    if len(data) > max_bytes:
        raise FileTooLargeError(f"downloaded size {len(data)} exceeds {max_bytes}")
    return data


def _caption(caption: str | None) -> str | None:
    if caption is None:
        return None
    return caption[:TELEGRAM_CAPTION_LIMIT]


async def send_document(
    message: Any,
    data: bytes,
    filename: str,
    caption: str | None = None,
    *,
    parse_mode: str = "HTML",
) -> Any:
    return await message.reply_document(
        document=InputFile(data, filename=filename),
        caption=_caption(caption),
        parse_mode=parse_mode if caption else None,
    )


async def send_card(message: Any, png_bytes: bytes, caption: str | None = None) -> Any:
    return await message.reply_photo(
        photo=InputFile(png_bytes, filename="cleanroom-report.png"),
        caption=_caption(caption),
        parse_mode="HTML" if caption else None,
    )

"""Dependency container assembled once at startup and stored in bot_data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from bot.config import Settings
from bot.core.batch import BatchProcessor
from bot.core.cleaner import Cleaner
from bot.core.models import CleanOptions, OutputFormat, PrivacyMode
from bot.db.repository import Database, UserSettings
from bot.i18n import Translator, get_translator
from bot.services.access import AccessGuard
from bot.services.album import AlbumBuffer, FlushCallback
from bot.services.pipeline import Pipeline

SERVICES_KEY = "services"


@dataclass
class Services:
    config: Settings
    db: Database
    guard: AccessGuard
    cleaner: Cleaner
    batch: BatchProcessor
    pipeline: Pipeline
    translator: Translator
    album: AlbumBuffer | None = None
    started_at: float = field(default_factory=time.monotonic)


def build_services(
    config: Settings,
    db: Database,
    *,
    translator: Translator | None = None,
    album_on_flush: FlushCallback | None = None,
) -> Services:
    cleaner = Cleaner(
        max_pixels=config.max_image_pixels,
        max_output_bytes=config.max_output_bytes,
    )
    batch = BatchProcessor(
        cleaner,
        max_files=config.max_batch_files,
        max_total_bytes=config.max_zip_total_bytes,
        max_entry_bytes=config.max_file_bytes,
    )
    pipeline = Pipeline(cleaner, batch, max_concurrent_jobs=config.max_concurrent_jobs)
    guard = AccessGuard(db, config)
    album = (
        AlbumBuffer(
            debounce=config.album_debounce_seconds,
            max_items=min(10, config.max_batch_files),
            on_flush=album_on_flush,
        )
        if album_on_flush is not None
        else None
    )
    return Services(
        config=config,
        db=db,
        guard=guard,
        cleaner=cleaner,
        batch=batch,
        pipeline=pipeline,
        translator=translator or get_translator(),
        album=album,
    )


def services_from_context(context: Any) -> Services:
    services = context.bot_data.get(SERVICES_KEY)
    if services is None:  # pragma: no cover - wiring bug
        raise RuntimeError("Services are not initialised in bot_data")
    return services


def clean_options_from(settings: UserSettings) -> CleanOptions:
    """Convert stored user settings into engine options, tolerating bad rows."""
    try:
        mode = PrivacyMode(settings.mode)
    except ValueError:
        mode = PrivacyMode.STANDARD
    try:
        output_format = OutputFormat(settings.output_format)
    except ValueError:
        output_format = OutputFormat.ORIGINAL
    quality = settings.quality if settings.quality in (85, 92, 100) else 92
    return CleanOptions(
        mode=mode,
        output_format=output_format,
        quality=quality,
        report_card=bool(settings.report_card),
    )

"""Thread-offloaded processing pipeline shared by all handlers."""

from __future__ import annotations

import asyncio

from bot.core.batch import BatchProcessor
from bot.core.cleaner import Cleaner
from bot.core.inspector import inspect_bytes
from bot.core.models import (
    BatchResult,
    CleanOptions,
    CleanResult,
    InspectionReport,
)


class Pipeline:
    """Runs CPU-bound work in worker threads behind a concurrency semaphore."""

    def __init__(
        self,
        cleaner: Cleaner,
        batch: BatchProcessor,
        *,
        max_concurrent_jobs: int = 4,
    ) -> None:
        self.cleaner = cleaner
        self.batch = batch
        self._semaphore = asyncio.Semaphore(max(1, int(max_concurrent_jobs)))

    async def inspect(
        self,
        data: bytes,
        filename: str,
        *,
        telegram_compressed: bool = False,
    ) -> InspectionReport:
        async with self._semaphore:
            return await asyncio.to_thread(
                inspect_bytes,
                data,
                filename,
                telegram_compressed=telegram_compressed,
                max_pixels=self.cleaner.max_pixels,
            )

    async def clean(
        self,
        data: bytes,
        filename: str,
        options: CleanOptions,
        *,
        telegram_compressed: bool = False,
    ) -> CleanResult:
        async with self._semaphore:
            return await asyncio.to_thread(
                self.cleaner.clean,
                data,
                filename,
                options,
                telegram_compressed=telegram_compressed,
            )

    async def process_images(
        self,
        images: list[tuple[str, bytes]],
        options: CleanOptions,
        *,
        bundle_name: str = "album",
        zip_filename: str | None = None,
    ) -> BatchResult:
        async with self._semaphore:
            return await asyncio.to_thread(
                self.batch.process_images,
                images,
                options,
                bundle_name=bundle_name,
                zip_filename=zip_filename,
            )

    async def process_zip(
        self,
        data: bytes,
        filename: str,
        options: CleanOptions,
    ) -> BatchResult:
        async with self._semaphore:
            return await asyncio.to_thread(
                self.batch.process_zip,
                data,
                options,
                filename=filename,
            )

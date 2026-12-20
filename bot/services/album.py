"""Debounced album collector.

Telegram delivers an album as N separate updates sharing ``media_group_id``.
We buffer them briefly and flush once so the batch is processed as a unit.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from bot.core.models import MediaRef

logger = logging.getLogger(__name__)


@dataclass
class AlbumItem:
    user_id: int
    chat_id: int
    media: MediaRef
    message: Any
    language: str = "en"


FlushCallback = Callable[[str, list[AlbumItem]], Awaitable[None]]


class AlbumBuffer:
    def __init__(
        self,
        *,
        debounce: float = 1.4,
        max_items: int = 10,
        on_flush: FlushCallback,
    ) -> None:
        self.debounce = float(debounce)
        self.max_items = int(max_items)
        self._on_flush = on_flush
        self._pending: dict[str, list[AlbumItem]] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def count(self, group_id: str) -> int:
        return len(self._pending.get(group_id, []))

    async def add(self, group_id: str, item: AlbumItem) -> tuple[bool, int]:
        """Buffer an item. Returns ``(accepted, buffered_count)``."""
        items = self._pending.setdefault(group_id, [])
        if len(items) >= self.max_items:
            return False, len(items)
        items.append(item)
        task = self._tasks.get(group_id)
        if task is None or task.done():
            self._tasks[group_id] = asyncio.create_task(self._flush_later(group_id))
        return True, len(items)

    async def _flush_later(self, group_id: str) -> None:
        try:
            await asyncio.sleep(self.debounce)
        except asyncio.CancelledError:  # pragma: no cover - shutdown path
            return
        try:
            await self.flush(group_id)
        except Exception:  # noqa: BLE001 - background task must not die silently
            logger.exception("album flush failed for group %s", group_id)

    async def flush(self, group_id: str) -> bool:
        task = self._tasks.pop(group_id, None)
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
        items = self._pending.pop(group_id, [])
        if not items:
            return False
        await self._on_flush(group_id, items)
        return True

    async def flush_all(self) -> None:
        for group_id in list(self._pending):
            await self.flush(group_id)

    async def shutdown(self) -> None:
        for task in list(self._tasks.values()):
            if not task.done():
                task.cancel()
        self._tasks.clear()
        self._pending.clear()

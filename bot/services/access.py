"""Access control: maintenance gate, per-user cooldown and daily quota."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from bot.config import Settings
from bot.db.repository import Database
from bot.utils.formatting import seconds_until_utc_midnight


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    reason: str | None = None  # "maintenance" | "cooldown" | "quota"
    remaining: int = -1  # -1 means unlimited
    retry_after: float = 0.0
    limit: int = 0


class AccessGuard:
    """Checks whether a user may run an action right now.

    Admins bypass maintenance, cooldown and quota. Inspections are free: they
    are subject to maintenance and cooldown but not to the daily file quota.
    """

    def __init__(
        self,
        db: Database,
        config: Settings,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.db = db
        self.config = config
        self._clock = clock
        self._last_action: dict[int, float] = {}

    async def is_maintenance(self) -> bool:
        flag = await self.db.get_flag("maintenance")
        if flag is None:
            return bool(self.config.maintenance_mode)
        return flag == "1"

    async def check(
        self,
        user_id: int,
        *,
        is_admin: bool = False,
        cost: int = 1,
        enforce_quota: bool = True,
    ) -> AccessDecision:
        if not is_admin and await self.is_maintenance():
            return AccessDecision(allowed=False, reason="maintenance")

        if not is_admin:
            now = self._clock()
            last = self._last_action.get(int(user_id))
            cooldown = float(self.config.cooldown_seconds)
            if last is not None and cooldown > 0:
                elapsed = now - last
                if elapsed < cooldown:
                    return AccessDecision(
                        allowed=False,
                        reason="cooldown",
                        retry_after=cooldown - elapsed,
                    )

        limit = int(self.config.free_daily_limit)
        remaining = -1
        if enforce_quota and limit > 0 and not is_admin:
            used = await self.db.count_files_today(user_id)
            remaining = max(0, limit - used)
            if used + max(1, cost) > limit:
                return AccessDecision(
                    allowed=False,
                    reason="quota",
                    remaining=remaining,
                    retry_after=seconds_until_utc_midnight(),
                    limit=limit,
                )
        return AccessDecision(allowed=True, remaining=remaining, limit=limit)

    def record(self, user_id: int) -> None:
        """Mark an action as completed for cooldown purposes."""
        self._last_action[int(user_id)] = self._clock()

    def reset(self, user_id: int | None = None) -> None:
        if user_id is None:
            self._last_action.clear()
        else:
            self._last_action.pop(int(user_id), None)

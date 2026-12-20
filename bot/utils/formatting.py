"""Formatting helpers for sizes, durations and dates (no emoji, ever)."""

from __future__ import annotations

from datetime import datetime, timezone


def human_size(num_bytes: int | float, precision: int = 1) -> str:
    value = float(max(0, num_bytes))
    if value < 1024:
        return f"{int(value)} B"
    units = ("KB", "MB", "GB", "TB")
    for unit in units:
        value /= 1024.0
        if value < 1024.0 or unit == units[-1]:
            return f"{value:.{precision}f} {unit}"
    return f"{value:.{precision}f} TB"


def human_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 1:
        return f"{int(seconds * 1000)} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes}m {rest:02d}s"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours:02d}h"


def humanize_uptime(seconds: float) -> str:
    return human_duration(seconds)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")


def today_utc() -> str:
    return utc_now().strftime("%Y-%m-%d")


def seconds_until_utc_midnight(now: datetime | None = None) -> float:
    current = now or utc_now()
    tomorrow = current.replace(hour=0, minute=0, second=0, microsecond=0)
    from datetime import timedelta

    tomorrow = tomorrow + timedelta(days=1)
    return max(0.0, (tomorrow - current).total_seconds())


def format_clock(seconds: float) -> str:
    """``90`` -> ``1:30`` (used for retry hints)."""
    total = max(0, int(round(seconds)))
    minutes, secs = divmod(total, 60)
    return f"{minutes}:{secs:02d}"

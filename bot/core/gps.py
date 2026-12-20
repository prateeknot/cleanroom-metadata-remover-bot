"""GPS coordinate conversion and formatting helpers."""

from __future__ import annotations

import math
from typing import Any, Sequence

from bot.core.models import GeoPoint


def rational_to_float(value: Any) -> float | None:
    """Convert a rational-ish value (tuple, IFDRational, int, float, str)."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, (tuple, list)) and len(value) == 2:
        numerator, denominator = value
        try:
            numerator_f = float(numerator)
            denominator_f = float(denominator)
        except (TypeError, ValueError):
            return None
        if denominator_f == 0:
            return None
        return numerator_f / denominator_f
    numerator = getattr(value, "numerator", None)
    denominator = getattr(value, "denominator", None)
    if numerator is not None and denominator is not None:
        try:
            denominator_f = float(denominator)
            return float(numerator) / denominator_f if denominator_f else None
        except (TypeError, ValueError, ZeroDivisionError):
            return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if "/" in text:
            parts = text.split("/", 1)
            try:
                return float(parts[0]) / float(parts[1])
            except (ValueError, ZeroDivisionError):
                return None
        try:
            return float(text)
        except ValueError:
            return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def dms_to_decimal(dms: Sequence[Any], ref: str = "") -> float | None:
    """Convert ``((d, m, s), ref)`` style GPS coordinates to decimal degrees."""
    if dms is None:
        return None
    if isinstance(dms, (str, bytes)):
        return None
    try:
        parts = list(dms)
    except TypeError:
        return None
    if len(parts) != 3:
        return None
    degrees = rational_to_float(parts[0])
    minutes = rational_to_float(parts[1])
    seconds = rational_to_float(parts[2])
    if degrees is None or minutes is None or seconds is None:
        return None
    if not (0 <= minutes < 60 and 0 <= seconds < 60):
        return None
    decimal = abs(degrees) + minutes / 60.0 + seconds / 3600.0
    if not math.isfinite(decimal):
        return None
    ref_text = (ref or "").strip().upper()
    if ref_text.startswith("S") or ref_text.startswith("W"):
        decimal = -decimal
    return decimal


def valid_latitude(value: float) -> bool:
    return -90.0 <= value <= 90.0


def valid_longitude(value: float) -> bool:
    return -180.0 <= value <= 180.0


def decimal_to_dms(value: float) -> tuple[float, float, float]:
    """Split decimal degrees into (degrees, minutes, seconds)."""
    absolute = abs(value)
    degrees = int(absolute)
    minutes_float = (absolute - degrees) * 60.0
    minutes = int(minutes_float)
    seconds = round((minutes_float - minutes) * 60.0, 2)
    if seconds >= 60.0:
        seconds = 0.0
        minutes += 1
    if minutes >= 60:
        minutes = 0
        degrees += 1
    return float(degrees), float(minutes), seconds


def format_dms(dms: Sequence[Any], ref: str = "") -> str:
    """Human readable DMS string, e.g. ``28°36'50.0" N``."""
    values: list[float] = []
    for part in list(dms)[:3]:
        converted = rational_to_float(part)
        if converted is None:
            return ""
        values.append(converted)
    if len(values) != 3:
        return ""
    suffix = f" {ref.strip().upper()}" if ref else ""
    return f"{int(values[0])}°{int(values[1])}'{values[2]:.1f}\"{suffix}"


def format_decimal(value: float, positive: str, negative: str) -> str:
    hemisphere = positive if value >= 0 else negative
    return f"{abs(value):.6f}° {hemisphere}"


def build_geo_point(
    latitude: float,
    longitude: float,
    *,
    altitude: float | None = None,
    dms_latitude: str = "",
    dms_longitude: str = "",
) -> GeoPoint | None:
    if not (valid_latitude(latitude) and valid_longitude(longitude)):
        return None
    if latitude == 0.0 and longitude == 0.0:
        # Null Island almost always means a broken GPS fix.
        return None
    return GeoPoint(
        latitude=latitude,
        longitude=longitude,
        altitude=altitude,
        dms_latitude=dms_latitude,
        dms_longitude=dms_longitude,
    )


def format_altitude(meters: float, below_sea_level: bool = False) -> str:
    signed = -abs(meters) if below_sea_level else meters
    return f"{signed:.1f} m"


def format_coordinates(latitude: float, longitude: float) -> str:
    return (
        f"{format_decimal(latitude, 'N', 'S')}, "
        f"{format_decimal(longitude, 'E', 'W')}"
    )

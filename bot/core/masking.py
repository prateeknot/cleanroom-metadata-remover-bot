"""Small privacy helpers shared by the inspector and report renderers."""

from __future__ import annotations

MASK = "•"


def mask_secret(value: str, visible: int = 3) -> str:
    """Keep the edges of an identifier and hide the middle.

    ``F2LX90ABCDEF`` -> ``F2L••••DEF``. Short values are fully masked so the
    report never leaks more than the raw value would.
    """
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= visible * 2 + 1:
        return MASK * max(4, min(8, len(text)))
    return f"{text[:visible]}{MASK * 4}{text[-visible:]}"


def truncate(text: str, limit: int = 80, suffix: str = "…") -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + suffix


def format_degrees(degrees: float) -> str:
    rounded = round(degrees)
    return f"{rounded}°"

"""Aesthetic privacy report cards rendered with Pillow (2× supersampled).

The card is intentionally built from geometry and typography only: no emoji,
no external images, no network access. Every icon is drawn by ``icons.py``.
"""

from __future__ import annotations

import io
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from bot.constants import VERSION
from bot.core.icons import draw_icon
from bot.core.models import BatchResult, Category, CleanResult, Finding, InspectionReport, PrivacyMode
from bot.core.scorer import risk_color, score_color
from bot.utils.formatting import human_size

CARD_W, CARD_H = 1280, 860
SCALE = 2

PAL = {
    "bg_top": "#060A11",
    "bg_bottom": "#0B1526",
    "panel": "#0C1524",
    "panel_border": "#1B2A41",
    "panel_soft": "#101C2F",
    "hairline": "#17263C",
    "text": "#F8FAFC",
    "text_soft": "#CBD5E1",
    "muted": "#94A3B8",
    "dim": "#64748B",
    "faint": "#4B5A70",
    "track": "#1B2A41",
    "emerald": "#34D399",
    "emerald_title": "#ECFDF5",
    "emerald_sub": "#6EE7B7",
    "green_bg": "#071A15",
    "green_border": "#14532D",
    "red": "#F87171",
    "red_title": "#FEE2E2",
    "red_sub": "#FCA5A5",
    "red_bg": "#1A0E10",
    "red_border": "#7F1D1D",
}

_FONT_CANDIDATES: dict[str, tuple[str, ...]] = {
    "regular": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ),
    "bold": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
    ),
    "mono": (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
        "C:/Windows/Fonts/consola.ttf",
    ),
}

_ICON_BY_KEY = {
    "camera": "camera",
    "lens": "camera",
    "camera_serial": "chip",
    "lens_serial": "chip",
    "image_unique_id": "chip",
    "host_computer": "chip",
    "timestamp": "clock",
    "png_time": "clock",
    "embedded_thumbnail": "image",
    "maker_note": "layers",
    "xmp_packet": "layers",
    "iptc_block": "layers",
    "icc_profile": "palette",
    "jpeg_comment_0": "comment",
    "user_comment": "comment",
    "camera_settings": "camera",
    "orientation": "camera",
}
_ICON_BY_CATEGORY = {
    Category.LOCATION: "pin",
    Category.DEVICE: "camera",
    Category.IDENTITY: "file",
    Category.TIMESTAMP: "clock",
    Category.SOFTWARE: "layers",
    Category.EMBEDDED: "layers",
    Category.OTHER: "layers",
    Category.COLOR: "palette",
    Category.TECHNICAL: "camera",
}


# ---------------------------------------------------------------------------
# Colour & font helpers
# ---------------------------------------------------------------------------


def _rgb(color: str) -> tuple[int, int, int]:
    color = color.lstrip("#")
    return int(color[0:2], 16), int(color[2:4], 16), int(color[4:6], 16)


def _hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(max(0, min(255, int(round(c)))) for c in rgb))


def _mix(color_a: str, color_b: str, amount: float) -> str:
    a, b = _rgb(color_a), _rgb(color_b)
    return _hex(tuple(a[i] + (b[i] - a[i]) * amount for i in range(3)))


def _blend(foreground: str, background: str, alpha: float) -> str:
    return _mix(background, foreground, alpha)


def _font_path(style: str) -> str | None:
    env_name = f"CLEANROOM_FONT_{style.upper()}"
    candidates = []
    override = os.environ.get(env_name)
    if override:
        candidates.append(override)
    candidates.extend(_FONT_CANDIDATES[style])
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    return None


@lru_cache(maxsize=512)
def _load_font(style: str, pixel_size: int) -> ImageFont.ImageFont:
    path = _font_path(style)
    if path:
        try:
            return ImageFont.truetype(path, pixel_size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=pixel_size)
    except TypeError:  # pragma: no cover - very old Pillow
        return ImageFont.load_default()


def _icon_for(finding: Finding) -> str:
    if finding.key.startswith("gps"):
        return "pin"
    if finding.key.startswith("png_text"):
        return "file"
    if finding.key.startswith("jpeg_comment"):
        return "comment"
    return _ICON_BY_KEY.get(finding.key, _ICON_BY_CATEGORY.get(finding.category, "layers"))


# ---------------------------------------------------------------------------
# Canvas wrapper
# ---------------------------------------------------------------------------


class _Card:
    def __init__(self) -> None:
        self.s = SCALE
        self.w = CARD_W * SCALE
        self.h = CARD_H * SCALE
        self.img = self._background()
        self.draw = ImageDraw.Draw(self.img)

    # -- primitives ---------------------------------------------------------
    def p(self, value: float) -> int:
        return int(round(value * self.s))

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str | None = None,
        outline: str | None = None,
        radius: float = 0,
        width: float = 1.0,
    ) -> None:
        box = [self.p(x), self.p(y), self.p(x + w), self.p(y + h)]
        line_width = max(1, self.p(width))
        if radius > 0:
            self.draw.rounded_rectangle(box, radius=self.p(radius), fill=fill, outline=outline, width=line_width)
        else:
            self.draw.rectangle(box, fill=fill, outline=outline, width=line_width)

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1.0) -> None:
        self.draw.line([self.p(x1), self.p(y1), self.p(x2), self.p(y2)], fill=color, width=max(1, self.p(width)))

    def icon(self, name: str, x: float, y: float, size: float, color: str, width: float = 2.0) -> None:
        draw_icon(self.draw, name, self.p(x), self.p(y), self.p(size), color, max(1, self.p(width)))

    def font(self, style: str, size: float) -> ImageFont.ImageFont:
        return _load_font(style, max(6, self.p(size)))

    def text(
        self,
        x: float,
        y: float,
        text: str,
        style: str,
        size: float,
        fill: str,
        anchor: str = "la",
    ) -> None:
        self.draw.text((self.p(x), self.p(y)), text, font=self.font(style, size), fill=fill, anchor=anchor)

    def text_width(self, text: str, style: str, size: float) -> float:
        return self.draw.textlength(text, font=self.font(style, size)) / self.s

    def tracked_width(self, text: str, style: str, size: float, tracking: float) -> float:
        font = self.font(style, size)
        width = sum(self.draw.textlength(ch, font=font) for ch in text) / self.s
        return width + max(0, len(text) - 1) * tracking

    def tracked(
        self,
        x: float,
        y: float,
        text: str,
        style: str,
        size: float,
        fill: str,
        tracking: float = 1.5,
    ) -> float:
        font = self.font(style, size)
        cursor = x
        for ch in text:
            self.draw.text((self.p(cursor), self.p(y)), ch, font=font, fill=fill, anchor="la")
            cursor += self.draw.textlength(ch, font=font) / self.s + tracking
        return cursor

    def fit(self, text: str, style: str, size: float, max_width: float) -> str:
        text = " ".join(str(text).split())
        if self.text_width(text, style, size) <= max_width:
            return text
        ellipsis = "…"
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if self.text_width(text[:mid].rstrip() + ellipsis, style, size) <= max_width:
                low = mid
            else:
                high = mid - 1
        return (text[:low].rstrip() + ellipsis) if low > 0 else ellipsis

    # -- background ---------------------------------------------------------
    def _background(self) -> Image.Image:
        top, bottom = _rgb(PAL["bg_top"]), _rgb(PAL["bg_bottom"])
        gradient = Image.new("RGB", (1, self.h))
        gradient.putdata(
            [tuple(int(top[i] + (bottom[i] - top[i]) * (y / max(1, self.h - 1))) for i in range(3)) for y in range(self.h)]
        )
        base = gradient.resize((self.w, self.h), Image.Resampling.BILINEAR).convert("RGBA")

        glow = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        w, h = self.w, self.h
        gd.ellipse([w * 0.58, -h * 0.42, w * 1.18, h * 0.52], fill=(13, 148, 136, 62))
        gd.ellipse([-w * 0.22, h * 0.48, w * 0.44, h * 1.34], fill=(76, 29, 149, 54))
        gd.ellipse([w * 0.24, -h * 0.22, w * 0.62, h * 0.26], fill=(37, 99, 235, 26))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=250))
        return Image.alpha_composite(base, glow).convert("RGB")

    def finish(self) -> bytes:
        final = self.img.resize((CARD_W, CARD_H), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        final.save(buffer, "PNG", optimize=True)
        return buffer.getvalue()


# ---------------------------------------------------------------------------
# Public renderers
# ---------------------------------------------------------------------------


def render_report_card(report: InspectionReport, result: CleanResult | None = None) -> bytes:
    """Render a before/after card for one file.

    Pass ``result=None`` for an inspection-only card. When ``result`` is given
    the card shows the verified before → after transition.
    """
    card = _Card()
    _draw_header(card)
    _draw_hero(card, report, result)
    if result is None:
        _draw_score_panel(
            card,
            before_score=report.score,
            before_grade=report.grade,
            after_score=None,
            after_grade="UNCHANGED",
            stat_value=len(report.exposed_findings),
            stat_label="IDENTIFIERS FOUND",
            after_active=False,
        )
    else:
        _draw_score_panel(
            card,
            before_score=report.score,
            before_grade=report.grade,
            after_score=result.score_after,
            after_grade=result.grade_after,
            stat_value=len(result.removed),
            stat_label="IDENTIFIERS REMOVED",
            after_active=True,
        )
    findings = result.removed if result is not None else report.exposed_findings
    _draw_findings_panel(
        card,
        findings,
        cleaned=result is not None,
        empty_state=_empty_state_for(report, result),
        total_count=len(findings),
    )
    _draw_status_strip(card, report, result)
    _draw_footer(card)
    return card.finish()


def render_batch_card(batch: BatchResult) -> bytes:
    """Render an aggregate card for an album or ZIP batch."""
    card = _Card()
    _draw_header(card)

    name = card.fit(batch.zip_filename or "batch.zip", "bold", 30, 980)
    card.text(56, 124, name, "bold", 30, PAL["text"])
    meta = (
        f"BATCH  ·  {batch.cleaned_count} IMAGES  ·  {human_size(batch.total_before)} → "
        f"{human_size(batch.total_after)}  ·  {batch.mode.upper()} MODE"
    )
    card.text(57, 170, meta, "mono", 12.5, PAL["muted"])

    _draw_score_panel(
        card,
        before_score=batch.score_before,
        before_grade=batch.grade_before,
        after_score=batch.score_after,
        after_grade=batch.grade_after,
        stat_value=batch.removed_count,
        stat_label="IDENTIFIERS REMOVED",
        after_active=True,
    )

    empty_title = "Nothing to remove"
    empty_sub = f"{batch.cleaned_count} images were already clean."
    _draw_findings_panel(
        card,
        [finding for finding, _ in batch.top_findings],
        cleaned=True,
        empty_state=(empty_title, empty_sub),
        total_count=batch.removed_count,
        counts={finding.key: count for finding, count in batch.top_findings},
        header="TOP IDENTIFIERS REMOVED",
    )

    failed_note = f"  ·  {batch.failed_count} skipped" if batch.failed_count else ""
    _draw_batch_status(card, batch, failed_note)
    _draw_footer(card)
    return card.finish()


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------


def _draw_header(card: _Card) -> None:
    card.rect(56, 42, 50, 50, fill="#0A2420", outline="#1B5E52", radius=15, width=1.2)
    card.icon("shield_check", 67, 53, 28, PAL["emerald"], 2.0)
    card.tracked(120, 46, "CLEANROOM", "bold", 25, PAL["text"], 2.6)
    card.tracked(121, 82, "METADATA REMOVER  /  PRIVACY REPORT", "mono", 9.2, PAL["dim"], 1.6)

    label = "ZERO RETENTION"
    pill_w = card.tracked_width(label, "mono", 9.5, 1.4) + 54
    px = 1224 - pill_w
    card.rect(px, 50, pill_w, 34, fill="#0B1220", outline="#1E293B", radius=17, width=1)
    card.icon("lock", px + 13, 60, 15, PAL["muted"], 1.7)
    card.tracked(px + 35, 62, label, "mono", 9.5, PAL["muted"], 1.4)


def _draw_hero(card: _Card, report: InspectionReport, result: CleanResult | None) -> None:
    name = card.fit(report.filename or "image", "bold", 30, 940)
    card.text(56, 124, name, "bold", 30, PAL["text"])
    if result is None:
        meta = (
            f"{report.format}  ·  {report.width} × {report.height}  ·  "
            f"{human_size(report.size_bytes)}  ·  INSPECTION ONLY"
        )
    elif "already_clean" in result.warnings:
        meta = (
            f"{report.format}  ·  {report.width} × {report.height}  ·  "
            f"{human_size(report.size_bytes)}  ·  ALREADY CLEAN"
        )
    else:
        meta = (
            f"{report.format}  ·  {report.width} × {report.height}  ·  "
            f"{human_size(report.size_bytes)} → {human_size(result.size_after)}  ·  "
            f"{result.options.mode.value.upper()} MODE"
        )
    card.text(57, 170, meta, "mono", 12.2, PAL["muted"])


def _draw_score_panel(
    card: _Card,
    *,
    before_score: int,
    before_grade: str,
    after_score: int | None,
    after_grade: str,
    stat_value: int,
    stat_label: str,
    after_active: bool,
) -> None:
    x, y, w, h = 56, 226, 408, 478
    card.rect(x, y, w, h, fill=PAL["panel"], outline=PAL["panel_border"], radius=22, width=1)
    ix, iw = x + 28, w - 56
    card.tracked(ix, y + 28, "EXPOSURE SCORE", "mono", 9.8, PAL["dim"], 1.9)

    _score_row(card, ix, y + 62, iw, "BEFORE", before_score, f"GRADE {before_grade}", score_color(before_score))
    card.line(ix, y + 188, ix + iw, y + 188, PAL["hairline"], 1)
    if after_active and after_score is not None:
        _score_row(card, ix, y + 208, iw, "AFTER", after_score, f"GRADE {after_grade}", score_color(after_score))
    else:
        _score_row(card, ix, y + 208, iw, "AFTER", None, after_grade, PAL["dim"])

    box_y = y + 356
    box_w = (iw - 12) / 2
    _stat_box(card, ix, box_y, box_w, 94, "layers", str(stat_value), stat_label, PAL["text"])
    _stat_box(card, ix + box_w + 12, box_y, box_w, 94, "lock", "0", "FILES STORED", PAL["emerald"])


def _score_row(
    card: _Card,
    x: float,
    y: float,
    width: float,
    label: str,
    score: int | None,
    grade_text: str,
    color: str,
) -> None:
    card.tracked(x, y, label, "mono", 9.2, PAL["dim"], 1.8)
    if score is None:
        card.text(x - 2, y + 26, "N/A", "bold", 36, PAL["dim"])
    else:
        card.text(x - 3, y + 10, f"{score:02d}", "bold", 58, color)

    pill_w = card.tracked_width(grade_text, "mono", 8.8, 1.1) + 24
    pill_x = x + width - pill_w
    pill_y = y + 34
    card.rect(
        pill_x,
        pill_y,
        pill_w,
        27,
        fill=_blend(color, PAL["panel"], 0.14),
        outline=_blend(color, PAL["panel"], 0.45),
        radius=13.5,
        width=1,
    )
    card.tracked(pill_x + 12, pill_y + 8.5, grade_text, "mono", 8.8, color, 1.1)

    track_y = y + 96
    card.rect(x, track_y, width, 7, fill=PAL["track"], radius=3.5)
    if score is not None and score > 0:
        fill_w = max(12.0, width * min(score, 100) / 100.0)
        card.rect(x, track_y, fill_w, 7, fill=color, radius=3.5)


def _stat_box(
    card: _Card, x: float, y: float, w: float, h: float, icon: str, value: str, label: str, value_color: str
) -> None:
    card.rect(x, y, w, h, fill=PAL["panel_soft"], outline=PAL["hairline"], radius=14, width=1)
    card.icon(icon, x + 14, y + 13, 19, PAL["muted"], 1.7)
    card.text(x + 14, y + 34, value, "bold", 25, value_color)
    card.tracked(x + 14, y + 73, label, "mono", 7.2, PAL["dim"], 0.9)


def _empty_state_for(report: InspectionReport, result: CleanResult | None) -> tuple[str, str]:
    if result is not None:
        if "already_clean" in result.warnings:
            if report.telegram_compressed:
                return "Recompressed by Telegram", "Original metadata was removed before delivery — send as File."
            return "Already clean", "No embedded metadata found — original file kept untouched."
        return "Nothing to remove", "No embedded metadata was found in this file."
    if report.telegram_compressed:
        return "Stripped by Telegram", "Photo recompressed in transit — send as File for the original bytes."
    return "No metadata found", "This file is already clean. Nothing to expose."


def _draw_findings_panel(
    card: _Card,
    findings: list[Finding],
    *,
    cleaned: bool,
    empty_state: tuple[str, str],
    total_count: int,
    counts: dict[str, int] | None = None,
    header: str | None = None,
) -> None:
    x, y, w, h = 488, 226, 736, 478
    card.rect(x, y, w, h, fill=PAL["panel"], outline=PAL["panel_border"], radius=22, width=1)
    ix, iw = x + 28, w - 56
    title = header or ("WHAT WAS REMOVED" if cleaned else "WHAT WE FOUND")
    card.tracked(ix, y + 28, title, "mono", 9.8, PAL["dim"], 1.9)

    pill_w = 44
    card.rect(x + w - 28 - pill_w, y + 22, pill_w, 26, fill="#14233A", radius=13)
    card.text(x + w - 28 - pill_w / 2, y + 35.5, f"{total_count:02d}", "mono", 10.2, PAL["text_soft"], anchor="mm")
    card.line(ix, y + 62, ix + iw, y + 62, PAL["hairline"], 1)

    if not findings:
        title_text, sub_text = empty_state
        cx = x + w / 2
        card.icon("shield_check", cx - 42, y + 112, 84, PAL["emerald"], 2.8)
        card.text(cx, y + 224, title_text, "bold", 25, PAL["text"], anchor="ma")
        card.text(cx, y + 266, card.fit(sub_text, "mono", 11.2, w - 130), "mono", 11.2, PAL["muted"], anchor="ma")
        return

    rows = findings[:5]
    top = y + 78
    for index, finding in enumerate(rows):
        count = counts.get(finding.key, 1) if counts else 1
        _finding_row(card, ix, top + index * 68, iw, finding, cleaned=cleaned, count=count)

    remaining = max(0, len(findings) - len(rows))
    if remaining:
        card.text(
            ix,
            y + h - 36,
            f"+ {remaining} more identifier{'s' if remaining != 1 else ''} in the full report",
            "mono",
            10.2,
            PAL["dim"],
        )


def _finding_row(card: _Card, x: float, y: float, w: float, finding: Finding, *, cleaned: bool, count: int = 1) -> None:
    color = risk_color(finding.risk)
    icon = _icon_for(finding)
    chip = 42
    card.rect(
        x,
        y + 4,
        chip,
        chip,
        fill=_blend(color, PAL["panel"], 0.16),
        outline=_blend(color, PAL["panel"], 0.36),
        radius=12,
        width=1,
    )
    card.icon(icon, x + 9, y + 13, 24, color, 1.9)

    text_x = x + chip + 14
    right_reserve = 112
    max_text_w = w - chip - 14 - right_reserve
    card.text(text_x, y, card.fit(finding.label, "bold", 16.2, max_text_w), "bold", 16.2, PAL["text"])
    card.text(text_x, y + 25, card.fit(finding.value, "mono", 11.2, max_text_w), "mono", 11.2, PAL["muted"])

    right = x + w
    if cleaned:
        card.icon("check", right - 24, y + 9, 22, PAL["emerald"], 1.8)
        if count > 1:
            badge_w = 40
            bx = right - 24 - 12 - badge_w
            card.rect(bx, y + 8, badge_w, 24, fill="#14233A", radius=12)
            card.text(bx + badge_w / 2, y + 20.5, f"×{count}", "mono", 9.4, PAL["text_soft"], anchor="mm")
    else:
        tag = finding.risk.value.upper()
        tag_w = card.tracked_width(tag, "mono", 8.2, 1.0) + 22
        tx = right - tag_w
        card.rect(
            tx,
            y + 9,
            tag_w,
            24,
            fill=_blend(color, PAL["panel"], 0.12),
            outline=_blend(color, PAL["panel"], 0.35),
            radius=12,
            width=1,
        )
        card.tracked(tx + 11, y + 16.5, tag, "mono", 8.2, color, 1.0)


def _draw_status_strip(card: _Card, report: InspectionReport, result: CleanResult | None) -> None:
    if result is not None:
        passed = result.verified
        if "already_clean" in result.warnings:
            if report.telegram_compressed:
                title = "STRIPPED BY TELEGRAM"
                sub = "Photo recompressed in transit  ·  send as File to inspect the original"
            else:
                title = "ALREADY CLEAN"
                sub = "Original file returned untouched  ·  0 identifiers found"
            tone = "green" if not report.telegram_compressed else "red"
        elif passed:
            title = "VERIFIED CLEAN"
            if result.options.mode is PrivacyMode.LOCATION:
                sub = "GPS removed  ·  camera EXIF retained  ·  no sidecar metadata"
            elif result.options.mode is PrivacyMode.STRICT:
                sub = "0 metadata segments remain  ·  GPS-free  ·  ICC stripped"
            elif result.icc_kept:
                sub = "0 personal metadata segments remain  ·  GPS-free  ·  ICC kept"
            else:
                sub = "0 metadata segments remain  ·  GPS-free  ·  EXIF-free"
            tone = "green"
        else:
            title = "VERIFICATION FAILED"
            sub = "Residual metadata detected — file was not delivered"
            tone = "red"
        mode_label = f"MODE: {result.options.mode.value.upper()}"
    else:
        if report.score == 0 and report.telegram_compressed:
            title = "STRIPPED BY TELEGRAM"
            sub = "Photo recompressed in transit  ·  send as File to inspect the original"
            tone = "red"
        elif report.score == 0:
            title = "CLEAN FILE"
            sub = "No embedded metadata found  ·  0 identifiers"
            tone = "green"
        else:
            title = "METADATA EXPOSED"
            segments = len(report.metadata_segments)
            gps_note = "  ·  GPS embedded" if report.has_gps else ""
            sub = (
                f"{len(report.exposed_findings)} identifiers found  ·  "
                f"{segments} metadata segment{'s' if segments != 1 else ''}{gps_note}"
            )
            tone = "red"
        mode_label = "INSPECTION ONLY"

    x, y, w, h = 56, 728, 1168, 78
    if tone == "green":
        bg, border, accent, title_color, sub_color, icon = (
            PAL["green_bg"], PAL["green_border"], PAL["emerald"], PAL["emerald_title"], PAL["emerald_sub"], "shield_check",
        )
    else:
        bg, border, accent, title_color, sub_color, icon = (
            PAL["red_bg"], PAL["red_border"], PAL["red"], PAL["red_title"], PAL["red_sub"], "alert",
        )

    card.rect(x, y, w, h, fill=bg, outline=border, radius=18, width=1)
    card.icon(icon, x + 26, y + 24, 30, accent, 2.2)
    card.tracked(x + 72, y + 16, title, "bold", 16.5, title_color, 1.4)
    card.text(x + 72, y + 44, card.fit(sub, "mono", 10.4, 760), "mono", 10.4, sub_color)

    pill_w = card.tracked_width(mode_label, "mono", 8.8, 1.2) + 32
    px = x + w - 26 - pill_w
    card.rect(px, y + 25, pill_w, 28, fill="#0B1220", outline="#243449", radius=14, width=1)
    card.tracked(px + 16, y + 34, mode_label, "mono", 8.8, PAL["text_soft"], 1.2)


def _draw_batch_status(card: _Card, batch: BatchResult, failed_note: str) -> None:
    x, y, w, h = 56, 728, 1168, 78
    card.rect(x, y, w, h, fill=PAL["green_bg"], outline=PAL["green_border"], radius=18, width=1)
    card.icon("shield_check", x + 26, y + 24, 30, PAL["emerald"], 2.2)
    card.tracked(x + 72, y + 16, "VERIFIED CLEAN", "bold", 16.5, PAL["emerald_title"], 1.4)
    sub = f"{batch.cleaned_count} images cleaned  ·  0 metadata segments remain  ·  GPS-free{failed_note}"
    card.text(x + 72, y + 44, card.fit(sub, "mono", 10.4, 780), "mono", 10.4, PAL["emerald_sub"])
    mode_label = f"MODE: {batch.mode.upper()}"
    pill_w = card.tracked_width(mode_label, "mono", 8.8, 1.2) + 32
    px = x + w - 26 - pill_w
    card.rect(px, y + 25, pill_w, 28, fill="#0B1220", outline="#243449", radius=14, width=1)
    card.tracked(px + 16, y + 34, mode_label, "mono", 8.8, PAL["text_soft"], 1.2)


def _draw_footer(card: _Card) -> None:
    left = f"PROCESSED IN MEMORY  ·  NOTHING STORED  ·  CLEANROOM {VERSION}"
    card.tracked(56, 824, left, "mono", 8.8, PAL["faint"], 1.5)
    right = "01 / PRIVACY SERIES"
    width = card.tracked_width(right, "mono", 8.8, 1.5)
    card.tracked(1224 - width, 824, right, "mono", 8.8, PAL["faint"], 1.5)

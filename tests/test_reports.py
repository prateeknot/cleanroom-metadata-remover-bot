"""Visual report renderer tests: cards, HTML report, icons and text builders."""

from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw

from bot.core.batch import BatchProcessor
from bot.core.cleaner import Cleaner
from bot.core.html_report import render_batch_html
from bot.core.icons import _ICONS, draw_icon
from bot.core.inspector import inspect_bytes
from bot.core.masking import mask_secret, truncate
from bot.core.models import CleanOptions
from bot.core.report_card import CARD_H, CARD_W, render_batch_card, render_report_card
from bot.i18n import get_translator
from bot.utils.report_text import (
    batch_caption,
    batch_card_caption,
    card_caption,
    clean_caption,
    format_inspection_text,
    settings_text,
)
from tests.image_factory import make_clean_jpeg, make_jpeg


def _png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    with Image.open(io.BytesIO(data)) as img:
        return img.size


def test_inspection_card_renders_png_with_expected_dimensions():
    report = inspect_bytes(make_jpeg(xmp=True, iptc=True, comment=True), "IMG_001.jpg")
    card = render_report_card(report)
    assert _png_size(card) == (CARD_W, CARD_H)
    assert len(card) > 20_000


def test_clean_card_and_empty_card_render():
    data = make_jpeg(xmp=True)
    report = inspect_bytes(data, "holiday.jpg")
    result = Cleaner().clean(data, "holiday.jpg", CleanOptions())
    card = render_report_card(report, result)
    assert _png_size(card) == (CARD_W, CARD_H)

    empty = inspect_bytes(make_clean_jpeg(), "clean.jpg")
    empty_card = render_report_card(empty)
    assert _png_size(empty_card) == (CARD_W, CARD_H)


def test_batch_card_renders():
    batch = BatchProcessor(Cleaner()).process_images(
        [("a.jpg", make_jpeg(xmp=True)), ("b.jpg", make_jpeg(iptc=True))],
        bundle_name="album",
    )
    card = render_batch_card(batch)
    assert _png_size(card) == (CARD_W, CARD_H)


def test_batch_card_handles_all_clean_batch():
    batch = BatchProcessor(Cleaner()).process_images([("clean.jpg", make_clean_jpeg())])
    card = render_batch_card(batch)
    assert _png_size(card) == (CARD_W, CARD_H)


def test_all_vector_icons_draw_and_unknown_falls_back():
    image = Image.new("RGB", (240, 80), "black")
    draw = ImageDraw.Draw(image)
    x = 4
    for name in _ICONS:
        draw_icon(draw, name, x, 8, 32, "#FFFFFF", 2)
        x += 36
    draw_icon(draw, "does-not-exist", 200, 8, 32, "#34D399", 2)
    colors = image.getcolors(maxcolors=1_000_000)
    assert colors is not None and len(colors) >= 3
    assert any(color == (52, 211, 153) for _, color in colors)


def test_html_report_escapes_input_and_is_self_contained():
    manifest = {
        "product": "CLEANROOM Metadata Remover",
        "version": "1.2.1",
        "generated_at": "2026-12-20T00:00:00Z",
        "source": "album",
        "archive": "<script>alert(1)</script>",
        "mode": "standard",
        "quality": 92,
        "summary": {
            "total": 2,
            "cleaned": 1,
            "failed": 1,
            "removed_identifiers": 5,
            "score_before": 100,
            "score_after": 0,
            "grade_before": "F",
            "grade_after": "A+",
            "bytes_before": 4000,
            "bytes_after": 1500,
        },
        "files": [
            {
                "source": "a&b.jpg",
                "output": "clean_a_b.jpg",
                "ok": True,
                "format": "JPEG",
                "size_before": 4000,
                "size_after": 1500,
                "width": 160,
                "height": 120,
                "score_before": 100,
                "score_after": 0,
                "grade_before": "F",
                "grade_after": "A+",
                "removed_count": 5,
                "removed": [
                    {
                        "key": "gps_coordinates",
                        "label": "GPS <coordinates>",
                        "value": "28.6° N",
                        "category": "location",
                        "risk": "critical",
                    }
                ],
                "verification_passed": True,
                "warnings": [],
            },
            {"source": "bad.jpg", "ok": False, "error": "corrupt_image", "size_before": 12},
        ],
        "top_findings": [
            {
                "key": "gps_coordinates",
                "label": "GPS <coordinates>",
                "value": "28.6° N",
                "category": "location",
                "risk": "critical",
                "count": 1,
            }
        ],
    }
    html = render_batch_html(manifest)
    assert html.startswith("<!DOCTYPE html>")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>" not in html
    assert "a&amp;b.jpg" in html
    assert "GPS &lt;coordinates&gt;" in html
    assert "<svg" in html
    assert "http://" not in html and "https://" not in html
    assert "Content-Security-Policy" in html


def test_report_text_builders_cover_all_states():
    tr = get_translator()
    data = make_jpeg(xmp=True, iptc=True)
    report = inspect_bytes(data, "x.jpg")
    result = Cleaner().clean(data, "x.jpg", CleanOptions())
    inspect_text = format_inspection_text(report, "en", tr)
    assert "INSPECTION REPORT" in inspect_text
    assert "GPS coordinates" in inspect_text
    assert format_inspection_text(inspect_bytes(make_clean_jpeg(), "c.jpg"), "en", tr).find("already clean") >= 0

    caption = clean_caption(result, "en", tr)
    assert "Cleaned" in caption and "JPEG" in caption
    assert "Already clean" in clean_caption(
        Cleaner().clean(make_clean_jpeg(), "c.jpg", CleanOptions()), "en", tr
    )
    assert "Verified clean" in card_caption(report, result, "en", tr)
    assert "Inspection report" in card_caption(report, None, "en", tr)

    batch = BatchProcessor(Cleaner()).process_images([("a.jpg", data)])
    assert "Batch cleaned" in batch_caption(batch, "en", tr)
    assert "Archive cleaned" in batch_caption(batch, "en", tr, from_zip=True)
    assert "images cleaned" in batch_card_caption(batch, "en", tr)

    from bot.db.repository import UserSettings

    text = settings_text(UserSettings(mode="strict", quality=100, language="en"), "en", tr)
    assert "Strict" in text and "100" in text
    hindi = settings_text(UserSettings(mode="strict", quality=100, language="hi"), "hi", tr)
    assert "स्ट्रिक्ट" in hindi


def test_masking_helpers():
    assert mask_secret("F2LX90ABCDEF") == "F2L••••DEF"
    assert mask_secret("abc") == "••••"
    assert mask_secret("") == ""
    assert truncate("abcdefghij", 5) == "abcd…"
    assert truncate("abc", 5) == "abc"


def test_about_text_shows_support_contact_when_configured(tmp_path):
    from types import SimpleNamespace

    from bot.config import Settings
    from bot.handlers.common import about_text
    from tests.conftest import build_settings

    tr = get_translator()
    config = build_settings(tmp_path, SUPPORT_CONTACT="@helpdesk")
    services = SimpleNamespace(config=config, translator=tr)
    text = about_text(services, "en")
    assert "<b>Support</b>" in text
    assert "@helpdesk" in text

    hindi = about_text(services, "hi")
    assert "सहायता" in hindi

    plain = about_text(SimpleNamespace(config=Settings(_env_file=None), translator=tr), "en")
    assert "Support" not in plain


def test_inspection_text_renders_html_and_compressed_banner():
    tr = get_translator()
    report = inspect_bytes(make_jpeg(gps=True), "x.jpg")
    text = format_inspection_text(report, "en", tr)
    assert "&lt;b&gt;" not in text
    assert "Exposure: <b>" in text
    assert "/100</b>" in text

    stripped = inspect_bytes(make_clean_jpeg(), "tg.jpg", telegram_compressed=True)
    compressed = format_inspection_text(stripped, "en", tr)
    assert "Telegram stripped this photo" in compressed
    assert "Send the image as a <b>File</b>" in compressed
    assert "already clean" not in compressed
    assert "No metadata in the bytes Telegram delivered" in compressed

    hindi = format_inspection_text(stripped, "hi", tr)
    assert "0/100" in hindi
    assert "File" in hindi


def test_compressed_photo_card_caption_does_not_claim_clean():
    tr = get_translator()
    data = make_clean_jpeg()
    report = inspect_bytes(data, "tg.jpg", telegram_compressed=True)
    result = Cleaner().clean(data, "tg.jpg", CleanOptions(), telegram_compressed=True)
    assert "Recompressed by Telegram" in card_caption(report, result, "en", tr)
    assert "Recompressed by Telegram" in card_caption(report, None, "en", tr)
    assert "Inspection report" not in card_caption(report, None, "en", tr)
    assert "रीकंप्रेस" in card_caption(report, result, "hi", tr)
    # The card still renders for a stripped photo.
    assert _png_size(render_report_card(report, result)) == (CARD_W, CARD_H)
    assert _png_size(render_report_card(report)) == (CARD_W, CARD_H)

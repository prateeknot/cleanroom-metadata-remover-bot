"""Metadata inspector tests across formats and edge cases."""

from __future__ import annotations

import io

import piexif
import pytest
from PIL import Image

from bot.core.errors import CorruptImageError, ImageTooLargeError, UnsupportedFormatError
from bot.core.inspector import inspect_bytes
from bot.core.masking import mask_secret
from bot.core.models import Category, RiskLevel
from tests.image_factory import make_clean_jpeg, make_exif_bytes, make_jpeg, make_png, make_webp


def keys(report):
    return {finding.key for finding in report.findings}


def by_key(report, key):
    for finding in report.findings:
        if finding.key == key:
            return finding
    raise AssertionError(f"finding {key} not present")


def test_rich_jpeg_full_findings():
    data = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    report = inspect_bytes(data, "IMG_20261220_143211.jpg")

    assert report.format == "JPEG"
    assert (report.width, report.height) == (160, 120)
    assert report.score == 100
    assert report.grade == "F"
    assert report.has_gps
    assert report.gps is not None
    assert report.gps.latitude == pytest.approx(28.613889, abs=1e-5)
    assert report.gps.longitude == pytest.approx(77.208889, abs=1e-5)
    assert report.gps.altitude == 216.0
    assert report.exif_tag_count >= 20
    assert report.orientation == 1

    found = keys(report)
    for expected in (
        "gps_coordinates",
        "gps_altitude",
        "gps_timestamp",
        "camera",
        "camera_serial",
        "lens",
        "camera_owner",
        "artist",
        "host_computer",
        "software",
        "timestamp",
        "embedded_thumbnail",
        "maker_note",
        "user_comment",
        "image_unique_id",
        "camera_settings",
        "orientation",
        "xmp_packet",
        "xmp_gps",
        "iptc_block",
        "iptc_location",
        "jpeg_comment_0",
        "icc_profile",
        "trailing_data",
    ):
        assert expected in found, f"missing finding: {expected}"

    assert by_key(report, "camera").value == "Apple iPhone 15 Pro"
    assert by_key(report, "camera").risk is RiskLevel.HIGH
    assert by_key(report, "camera_serial").value == "F2L••••DEF"
    assert "F2LX90ABCDEF" not in by_key(report, "camera_serial").value
    assert by_key(report, "gps_coordinates").category is Category.LOCATION
    assert by_key(report, "gps_coordinates").risk is RiskLevel.CRITICAL
    assert by_key(report, "timestamp").value == "2026-12-20 14:32:11 +05:30"
    assert "f/1.8" in by_key(report, "camera_settings").value
    assert "ISO 80" in by_key(report, "camera_settings").value
    assert by_key(report, "icc_profile").weight == 0
    assert "bytes · 32×24" in by_key(report, "embedded_thumbnail").value
    assert by_key(report, "xmp_packet").category is Category.OTHER
    assert "CreatorTool: Lightroom" in by_key(report, "xmp_packet").value
    assert "By-line: Rahul" in by_key(report, "iptc_block").value
    assert "Delhi" in by_key(report, "iptc_location").value

    names = [seg.name for seg in report.metadata_segments]
    assert {"APP1 Exif", "APP1 XMP", "APP13 IPTC / Photoshop", "COM comment", "APP2 ICC"} <= set(names)

    # Sorted strongest-first.
    weights = [finding.weight for finding in report.findings]
    assert weights == sorted(weights, reverse=True)
    assert len(report.exposed_findings) == len(report.findings) - 3  # 2 technical + ICC


def test_clean_jpeg_scores_zero():
    report = inspect_bytes(make_jpeg(exif=False), "clean.jpg")
    assert report.score == 0
    assert report.grade == "A+"
    assert report.exposed_findings == []
    assert report.metadata_segments == []
    assert report.has_gps is False
    assert report.gps is None


def test_gps_only_photo_score():
    exif = {
        "0th": {},
        "Exif": {},
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: ((28, 1), (36, 1), (50, 1)),
            piexif.GPSIFD.GPSLongitudeRef: b"E",
            piexif.GPSIFD.GPSLongitude: ((77, 1), (12, 1), (32, 1)),
        },
        "1st": {},
        "thumbnail": None,
        "Interop": {},
    }
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (1, 2, 3)).save(buffer, "JPEG", exif=piexif.dump(exif))
    report = inspect_bytes(buffer.getvalue(), "gps.jpg")
    assert report.score == 50
    assert report.grade == "D"
    assert report.has_gps
    assert keys(report) == {"gps_coordinates"}
    assert by_key(report, "gps_coordinates").detail.startswith("28°36'50.0\" N")


def test_png_findings_include_text_time_xmp_icc():
    data = make_png(text=True, xmp=True, exif=True, icc=True, time_chunk=True)
    report = inspect_bytes(data, "shot.png")
    assert report.format == "PNG"
    found = keys(report)
    assert "png_text:author" in found
    assert "png_text:software" in found
    assert "png_time" in found
    assert "xmp_packet" in found
    assert "xmp_gps" in found
    assert "icc_profile" in found
    assert "gps_coordinates" in found
    assert by_key(report, "png_text:author").value == "Rahul"
    assert by_key(report, "png_time").value == "2026-12-20 14:32:11 UTC"
    assert report.score == 100
    assert report.has_gps


def test_webp_findings():
    data = make_webp(exif=True, xmp=True, icc=True)
    report = inspect_bytes(data, "shot.webp")
    assert report.format == "WEBP"
    found = keys(report)
    assert {"gps_coordinates", "camera", "xmp_packet", "icc_profile", "timestamp"} <= found
    assert report.score == 100


def test_south_west_gps_and_below_sea_level():
    exif = {
        "0th": {piexif.ImageIFD.Make: b"Canon"},
        "Exif": {},
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"S",
            piexif.GPSIFD.GPSLatitude: ((33, 1), (52, 1), (0, 1)),
            piexif.GPSIFD.GPSLongitudeRef: b"W",
            piexif.GPSIFD.GPSLongitude: ((70, 1), (39, 1), (0, 1)),
            piexif.GPSIFD.GPSAltitudeRef: 1,
            piexif.GPSIFD.GPSAltitude: (50, 1),
            piexif.GPSIFD.GPSSpeed: (10, 1),
            piexif.GPSIFD.GPSSpeedRef: b"K",
            piexif.GPSIFD.GPSImgDirection: (90, 1),
            piexif.GPSIFD.GPSImgDirectionRef: b"T",
            piexif.GPSIFD.GPSProcessingMethod: b"ASCII\x00\x00\x00GPS",
            piexif.GPSIFD.GPSAreaInformation: b"ASCII\x00\x00\x00Connaught Place",
            piexif.GPSIFD.GPSHPositioningError: (5, 1),
            piexif.GPSIFD.GPSDestLatitudeRef: b"N",
            piexif.GPSIFD.GPSDestLatitude: ((28, 1), (0, 1), (0, 1)),
            piexif.GPSIFD.GPSDestLongitudeRef: b"E",
            piexif.GPSIFD.GPSDestLongitude: ((77, 1), (0, 1), (0, 1)),
        },
        "1st": {},
        "thumbnail": None,
        "Interop": {},
    }
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (1, 2, 3)).save(buffer, "JPEG", exif=piexif.dump(exif))
    report = inspect_bytes(buffer.getvalue(), "south.jpg")
    assert report.gps is not None
    assert report.gps.latitude == pytest.approx(-33.866667, abs=1e-5)
    assert report.gps.longitude == pytest.approx(-70.65, abs=1e-5)
    assert report.gps.altitude == -50.0
    found = keys(report)
    for key in ("gps_speed", "gps_direction", "gps_processing", "gps_area", "gps_accuracy", "gps_destination"):
        assert key in found, key
    assert "km/h" in by_key(report, "gps_speed").value
    assert "true" in by_key(report, "gps_direction").value
    assert by_key(report, "gps_area").value == "Connaught Place"


def test_broken_gps_block_is_flagged_without_crashing():
    exif = {
        "0th": {},
        "Exif": {},
        "GPS": {piexif.GPSIFD.GPSLatitudeRef: b"N", piexif.GPSIFD.GPSLatitude: ((200, 1), (0, 1), (0, 1))},
        "1st": {},
        "thumbnail": None,
        "Interop": {},
    }
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), (1, 2, 3)).save(buffer, "JPEG", exif=piexif.dump(exif))
    report = inspect_bytes(buffer.getvalue(), "broken-gps.jpg")
    assert report.gps is None
    assert "gps_block" in keys(report)
    assert report.score == 30


def test_xmp_only_photo_reports_xmp_gps():
    data = make_jpeg(exif=False, xmp=True)
    report = inspect_bytes(data, "xmp-only.jpg")
    assert report.has_gps
    assert report.gps is not None
    assert report.gps.latitude == pytest.approx(28.613888, abs=1e-4)
    found = keys(report)
    assert "xmp_gps" in found and "xmp_packet" in found
    assert report.score == 65
    assert report.grade == "E"


def test_serial_and_unique_id_are_masked():
    assert mask_secret("F2LX90ABCDEF") == "F2L••••DEF"
    assert mask_secret("abc") == "••••"
    assert mask_secret("") == ""
    report = inspect_bytes(make_jpeg(), "mask.jpg")
    assert by_key(report, "image_unique_id").value == "ABC••••890"


def test_telegram_compressed_note():
    report = inspect_bytes(make_clean_jpeg(), "tg.jpg", telegram_compressed=True)
    assert report.telegram_compressed is True
    assert "telegram_compressed" in report.notes
    assert report.score == 0


def test_orientation_is_reported():
    report = inspect_bytes(make_jpeg(orientation=6, gps=False), "rot.jpg")
    assert report.orientation == 6
    assert by_key(report, "orientation").value == "Rotated 90° CW"
    assert by_key(report, "orientation").weight == 0


def test_animated_webp_flag():
    from tests.image_factory import make_animated_webp

    report = inspect_bytes(make_animated_webp(), "anim.webp")
    assert report.animated is True
    assert report.frame_count >= 2
    assert "animated" in report.notes


def test_gif_comment_finding():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), (200, 200, 0)).save(
        buffer, "GIF", comment=b"made with secret tool"
    )
    report = inspect_bytes(buffer.getvalue(), "fun.gif")
    assert report.format == "GIF"
    assert "gif_comment" in keys(report)
    assert by_key(report, "gif_comment").value == "made with secret tool"
    assert "legacy_format" in report.notes


def test_tiff_tags_are_reported():
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), (10, 20, 30)).save(buffer, "TIFF", tiffinfo={315: "Rahul", 305: "Scanner"})
    report = inspect_bytes(buffer.getvalue(), "scan.tiff")
    assert report.format == "TIFF"
    found = keys(report)
    assert "tiff_tags" in found
    assert "artist" in found
    assert report.score > 0


def test_corrupt_and_empty_files_raise():
    with pytest.raises(CorruptImageError):
        inspect_bytes(b"", "empty.jpg")
    with pytest.raises(CorruptImageError):
        inspect_bytes(b"\xff\xd8\xff\xe0this is not a jpeg", "broken.jpg")


def test_unsupported_format_raises():
    ppm = b"P6\n2 2\n255\n" + bytes(12)
    with pytest.raises(UnsupportedFormatError):
        inspect_bytes(ppm, "image.ppm")


def test_image_too_large_raises_with_detail():
    with pytest.raises(ImageTooLargeError) as excinfo:
        inspect_bytes(make_jpeg(width=200, height=200, exif=False), "huge.jpg", max_pixels=10_000)
    assert excinfo.value.detail == "200x200"


def test_grouped_and_top_helpers():
    report = inspect_bytes(make_jpeg(xmp=True, iptc=True), "group.jpg")
    groups = report.grouped()
    categories = [category for category, _ in groups]
    assert categories[0] is Category.LOCATION
    assert categories == sorted(categories, key=lambda c: list(Category).index(c))
    top = report.top(3)
    assert len(top) == 3
    assert top[0].weight >= top[1].weight >= top[2].weight
    counts = report.risk_counts()
    assert counts[RiskLevel.CRITICAL] >= 1

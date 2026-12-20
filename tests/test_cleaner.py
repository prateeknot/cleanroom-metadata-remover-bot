"""Cleaner tests: modes, formats, orientation, verification and edge cases."""

from __future__ import annotations

import io

import piexif
import pytest
from PIL import Image

from bot.core import cleaner as cleaner_module
from bot.core.cleaner import Cleaner, output_filename, safe_filename
from bot.core.errors import (
    AnimatedImageError,
    CleanError,
    CorruptImageError,
    OutputTooLargeError,
    VerificationError,
)
from bot.core.inspector import inspect_bytes
from bot.core.models import Category, CleanOptions, OutputFormat, PrivacyMode, Verification
from tests.image_factory import (
    make_animated_webp,
    make_clean_jpeg,
    make_jpeg,
    make_png,
    make_webp,
)


def keys(findings):
    return {finding.key for finding in findings}


def test_standard_jpeg_strips_everything_but_icc():
    data = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    result = Cleaner().clean(data, "holiday.jpg", CleanOptions(mode=PrivacyMode.STANDARD))

    assert result.filename == "clean_holiday.jpg"
    assert result.format == "JPEG"
    assert result.mime == "image/jpeg"
    assert result.verified is True
    assert result.score_before == 100
    assert result.score_after == 0
    assert result.grade_after == "A+"
    assert result.icc_kept is True
    assert result.removed_count >= 15
    assert result.width == 160 and result.height == 120
    assert result.size_after < result.size_before
    assert result.verification is not None
    assert result.verification.gps_free is True
    assert all(result.verification.checks.values())
    assert result.source_report is not None

    removed = keys(result.removed)
    assert {"gps_coordinates", "camera", "camera_serial", "xmp_packet", "xmp_gps", "iptc_block", "jpeg_comment_0"} <= removed
    assert all(f.weight > 0 for f in result.removed)

    after = inspect_bytes(result.data, result.filename)
    assert after.score == 0
    assert after.has_gps is False
    assert after.exposed_findings == []
    assert [seg.name for seg in after.metadata_segments] == ["APP2 ICC"]
    assert after.format == "JPEG"


def test_strict_mode_strips_icc_too():
    data = make_jpeg(icc=True)
    result = Cleaner().clean(data, "strict.jpg", CleanOptions(mode=PrivacyMode.STRICT))
    assert result.verified
    assert result.icc_kept is False
    assert "icc_stripped" in result.warnings
    after = inspect_bytes(result.data, "strict.jpg")
    assert after.metadata_segments == []
    assert after.score == 0
    assert result.verification.checks["icc_policy"] is True


def test_location_mode_keeps_camera_exif_but_removes_gps_and_sidecars():
    data = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    result = Cleaner().clean(data, "loc.jpg", CleanOptions(mode=PrivacyMode.LOCATION))

    assert result.verified
    assert result.options.mode is PrivacyMode.LOCATION
    assert result.icc_kept is True
    assert result.score_after > 0
    assert result.score_after < result.score_before
    assert "location_mode_exif_dropped" not in result.warnings
    assert result.verification.checks["no_location_findings"] is True
    assert result.verification.checks["no_sidecar_metadata"] is True
    assert result.verification.checks["exif_retained"] is True

    removed = keys(result.removed)
    assert {"gps_coordinates", "gps_altitude", "xmp_packet", "xmp_gps", "iptc_block", "jpeg_comment_0", "embedded_thumbnail", "maker_note", "user_comment", "trailing_data"} <= removed
    assert "camera" not in removed
    assert "camera_settings" not in removed

    after = inspect_bytes(result.data, result.filename)
    after_keys = keys(after.findings)
    assert after.has_gps is False
    assert not [f for f in after.findings if f.category is Category.LOCATION]
    assert "camera" in after_keys
    assert "camera_settings" in after_keys
    assert "timestamp" in after_keys
    assert "embedded_thumbnail" not in after_keys
    assert "maker_note" not in after_keys
    assert "xmp_packet" not in after_keys
    assert "iptc_block" not in after_keys
    assert after.exif_tag_count > 0
    names = [seg.name for seg in after.metadata_segments]
    assert "APP1 Exif" in names
    assert "APP2 ICC" in names
    assert "APP1 XMP" not in names and "APP13 IPTC / Photoshop" not in names and "COM comment" not in names


@pytest.mark.parametrize(
    "data, ext, expected_segments",
    [
        (make_png(xmp=True, icc=True, time_chunk=True), "png", {"eXIf (EXIF)", "iCCP (ICC profile)"}),
        (make_webp(xmp=True, icc=True), "webp", {"EXIF chunk", "ICCP (ICC profile)"}),
    ],
)
def test_location_mode_on_png_and_webp(data, ext, expected_segments):
    result = Cleaner().clean(data, f"photo.{ext}", CleanOptions(mode=PrivacyMode.LOCATION))
    assert result.verified
    after = inspect_bytes(result.data, result.filename)
    assert after.has_gps is False
    assert "camera" in keys(after.findings)
    names = {seg.name for seg in after.metadata_segments}
    assert expected_segments <= names
    assert not [f for f in after.findings if f.category is Category.LOCATION]


def test_location_mode_without_exif_strips_everything():
    data = make_jpeg(exif=False, xmp=True)
    result = Cleaner().clean(data, "noxmp.jpg", CleanOptions(mode=PrivacyMode.LOCATION))
    assert result.verified
    after = inspect_bytes(result.data, result.filename)
    assert after.score == 0
    assert after.metadata_segments == []


def test_standard_png_and_webp_leave_only_icc():
    for data, ext in (
        (make_png(xmp=True, icc=True, time_chunk=True), "png"),
        (make_webp(xmp=True, icc=True), "webp"),
    ):
        result = Cleaner().clean(data, f"file.{ext}")
        assert result.verified, ext
        after = inspect_bytes(result.data, result.filename)
        assert after.score == 0
        assert len(after.metadata_segments) == 1
        assert after.metadata_segments[0].category == "icc"
        assert "icc_profile" in keys(after.findings)
        assert after.format == ext.upper()


def test_format_conversions():
    source = make_jpeg()
    to_png = Cleaner().clean(source, "a.jpg", CleanOptions(output_format=OutputFormat.PNG))
    assert to_png.format == "PNG" and to_png.filename == "clean_a.png"
    assert to_png.verified and "converted_format" in to_png.warnings

    to_webp = Cleaner().clean(source, "a.jpg", CleanOptions(output_format=OutputFormat.WEBP))
    assert to_webp.format == "WEBP" and to_webp.filename == "clean_a.webp"
    assert to_webp.verified

    png_source = make_png(text=False, exif=False)
    to_jpeg = Cleaner().clean(png_source, "b.png", CleanOptions(output_format=OutputFormat.JPEG))
    assert to_jpeg.format == "JPEG" and to_jpeg.filename == "clean_b.jpg"
    assert to_jpeg.verified


def test_alpha_png_to_jpeg_is_flattened_on_white():
    image = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
    for x in range(15, 25):
        for y in range(15, 25):
            image.putpixel((x, y), (220, 30, 30, 255))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    result = Cleaner().clean(buffer.getvalue(), "alpha.png", CleanOptions(output_format=OutputFormat.JPEG))
    assert result.verified
    assert "alpha_flattened" in result.warnings
    decoded = Image.open(io.BytesIO(result.data)).convert("RGB")
    corner = decoded.getpixel((2, 2))
    center = decoded.getpixel((20, 20))
    assert min(corner) >= 245
    assert center[0] > 180 and center[1] < 80


def test_rgba_png_stays_transparent_in_png_output():
    image = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    image.putpixel((12, 12), (0, 200, 100, 255))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    result = Cleaner().clean(buffer.getvalue(), "alpha.png", CleanOptions(output_format=OutputFormat.PNG))
    assert result.verified
    decoded = Image.open(io.BytesIO(result.data)).convert("RGBA")
    assert decoded.getpixel((0, 0))[3] == 0
    assert decoded.getpixel((12, 12))[3] == 255


def test_orientation_is_baked_into_pixels():
    image = Image.new("RGB", (60, 30), (220, 30, 30))
    for x in range(30, 60):
        for y in range(30):
            image.putpixel((x, y), (30, 30, 220))
    exif = {
        "0th": {piexif.ImageIFD.Orientation: 6},
        "Exif": {},
        "GPS": {},
        "1st": {},
        "thumbnail": None,
        "Interop": {},
    }
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=95, exif=piexif.dump(exif))
    result = Cleaner().clean(buffer.getvalue(), "rotated.jpg")

    assert result.verified
    assert result.orientation_before == 6
    assert result.orientation_baked is True
    assert (result.width, result.height) == (30, 60)
    decoded = Image.open(io.BytesIO(result.data)).convert("RGB")
    top = decoded.getpixel((15, 10))
    bottom = decoded.getpixel((15, 50))
    assert top[0] > 170 and top[2] < 80
    assert bottom[2] > 170 and bottom[0] < 80
    after = inspect_bytes(result.data, "clean.jpg")
    assert "orientation" not in keys(after.findings)
    assert after.score == 0


def test_already_clean_file_is_returned_untouched():
    data = make_clean_jpeg()
    cleaner = Cleaner()
    result = cleaner.clean(data, "clean.jpg")
    assert result.data == data
    assert result.warnings == ["already_clean"]
    assert result.filename == "clean.jpg"
    assert result.removed_count == 0
    assert result.verified is True
    assert result.score_before == 0 and result.score_after == 0

    again = cleaner.clean(result.data, result.filename)
    assert again.data == result.data
    assert again.warnings == ["already_clean"]


def test_invalid_quality_rejected():
    with pytest.raises(CleanError) as excinfo:
        Cleaner().clean(make_clean_jpeg(), "x.jpg", CleanOptions(quality=10))
    assert excinfo.value.code == "invalid_quality"


def test_animated_image_rejected():
    with pytest.raises(AnimatedImageError):
        Cleaner().clean(make_animated_webp(), "anim.webp")


def test_output_too_large_raises():
    cleaner = Cleaner(max_output_bytes=100)
    with pytest.raises(OutputTooLargeError):
        cleaner.clean(make_jpeg(), "big.jpg")


def test_corrupt_image_raises():
    with pytest.raises(CorruptImageError):
        Cleaner().clean(b"not an image", "bad.jpg")


def test_verification_failure_blocks_delivery(monkeypatch):
    cleaner = Cleaner()
    original = cleaner._verify

    def fake_verify(cleaned, options, *, keep_icc, location_exif):
        _verification, after = original(cleaned, options, keep_icc=keep_icc, location_exif=location_exif)
        return Verification(passed=False, residual_metadata=["APP1 Exif"], checks={"no_metadata_segments": False}), after

    monkeypatch.setattr(cleaner, "_verify", fake_verify)
    with pytest.raises(VerificationError) as excinfo:
        cleaner.clean(make_jpeg(), "leak.jpg")
    assert excinfo.value.code == "verification_failed"


def test_location_mode_exif_drop_falls_back_with_warning(monkeypatch):
    monkeypatch.setattr(cleaner_module, "_build_location_safe_exif", lambda before, data: (None, False))
    result = Cleaner().clean(make_jpeg(), "loc.jpg", CleanOptions(mode=PrivacyMode.LOCATION))
    assert result.verified
    assert "location_mode_exif_dropped" in result.warnings
    after = inspect_bytes(result.data, result.filename)
    assert after.score == 0


def test_size_increase_warning_for_png_conversion():
    noise = Image.effect_noise((180, 180), 70).convert("RGB")
    buffer = io.BytesIO()
    noise.save(buffer, "JPEG", quality=55)
    result = Cleaner().clean(
        buffer.getvalue(), "noise.jpg", CleanOptions(output_format=OutputFormat.PNG)
    )
    assert result.size_after > result.size_before
    assert "size_increased" in result.warnings
    assert "converted_format" in result.warnings


def test_filename_sanitisation():
    assert output_filename("../../etc/My Photo (1).JPG", "JPEG") == "clean_My_Photo_1.jpg"
    assert output_filename("", "PNG") == "clean_image.png"
    assert output_filename("...weird<<>>.png", "PNG") == "clean_weird.png"
    assert output_filename("photo.webp", "JPEG") == "clean_photo.jpg"
    assert safe_filename("...weird<<>>.png", "PNG") == "weird.png"
    result = Cleaner().clean(make_jpeg(), "../../evil name.jpg")
    assert result.filename == "clean_evil_name.jpg"
    assert "/" not in result.filename and ".." not in result.filename

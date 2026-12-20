"""Metadata inspector: turns raw container bytes into structured findings."""

from __future__ import annotations

import html
import io
import logging
import re
from typing import Any

import exifread
import piexif
from PIL import Image, UnidentifiedImageError

from bot.constants import INSPECTABLE_FORMATS
from bot.core import gps as gps_utils
from bot.core.errors import CorruptImageError, ImageTooLargeError, UnsupportedFormatError
from bot.core.masking import mask_secret, truncate
from bot.core.models import (
    Category,
    ContainerScan,
    Finding,
    GeoPoint,
    InspectionReport,
    RiskLevel,
    TextChunk,
)
from bot.core.scanner import scan_bytes
from bot.core.scorer import compute_score, grade_for

logger = logging.getLogger(__name__)

_ORIENTATION_LABELS = {
    1: "Normal",
    2: "Mirrored horizontally",
    3: "Rotated 180°",
    4: "Mirrored vertically",
    5: "Mirrored horizontally, rotated 270° CW",
    6: "Rotated 90° CW",
    7: "Mirrored horizontally, rotated 90° CW",
    8: "Rotated 270° CW",
}

_IPTC_FIELDS = {
    5: "Object name",
    25: "Keywords",
    55: "Date created",
    80: "By-line",
    85: "By-line title",
    90: "City",
    92: "Sub-location",
    95: "Province/State",
    100: "Country code",
    101: "Country",
    105: "Headline",
    110: "Credit",
    115: "Source",
    116: "Copyright",
    120: "Caption",
    122: "Writer",
}
_IPTC_LOCATION_FIELDS = {90, 92, 95, 100, 101}

_XMP_GPS_LAT = re.compile(r'exif:GPSLatitude="([^"]+)"')
_XMP_GPS_LON = re.compile(r'exif:GPSLongitude="([^"]+)"')


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def inspect_bytes(
    data: bytes,
    filename: str = "image",
    *,
    telegram_compressed: bool = False,
    max_pixels: int = 50_000_000,
) -> InspectionReport:
    """Inspect raw image bytes and return a complete privacy report."""
    if not data:
        raise CorruptImageError("empty file")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            width, height = probe.size
            fmt = (probe.format or "").upper()
            mode = probe.mode
            frame_count = _frame_count(probe)
            animated = bool(getattr(probe, "is_animated", False)) or frame_count > 1
            probe.verify()
    except Image.DecompressionBombError as exc:  # pragma: no cover - defensive
        raise ImageTooLargeError("decompression bomb") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise CorruptImageError(str(exc)) from exc

    if fmt not in INSPECTABLE_FORMATS:
        raise UnsupportedFormatError(f"format {fmt or 'unknown'} is not supported")
    if width <= 0 or height <= 0:
        raise CorruptImageError("invalid dimensions")
    if width * height > max_pixels:
        raise ImageTooLargeError(
            f"{width}x{height} exceeds {max_pixels} pixels", detail=f"{width}x{height}"
        )

    scan = scan_bytes(data)
    if scan.format == "UNKNOWN":
        scan.format = fmt

    findings: list[Finding] = []
    gps_point: GeoPoint | None = None
    tag_count = 0
    orientation = 1

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            exif_findings, gps_point, tag_count, orientation = _extract_exif(scan, data, img, fmt)
            findings.extend(exif_findings)

            # XMP can live in a dedicated segment or inside a PNG iTXt chunk.
            xmp_bytes = scan.xmp_bytes
            if not xmp_bytes:
                for chunk in scan.text_chunks:
                    if chunk.key.lower() == "xml:com.adobe.xmp":
                        xmp_bytes = chunk.value.encode("utf-8", "replace")
                        break
            if xmp_bytes:
                xmp_findings, xmp_gps = _xmp_findings(xmp_bytes)
                findings.extend(xmp_findings)
                if gps_point is None and xmp_gps is not None:
                    gps_point = xmp_gps

            if scan.iptc_payload:
                findings.extend(_iptc_findings(scan.iptc_payload))
            findings.extend(_comment_findings(scan.comments))
            findings.extend(_png_text_findings(scan.text_chunks))
            if scan.png_time:
                finding = _png_time_finding(scan.png_time)
                if finding:
                    findings.append(finding)
            if scan.icc_bytes is not None or scan.find_segment("APP2 ICC") or scan.find_segment("iCCP (ICC profile)") or scan.find_segment("ICCP (ICC profile)"):
                size = len(scan.icc_bytes) if scan.icc_bytes else 0
                findings.append(
                    Finding(
                        key="icc_profile",
                        category=Category.COLOR,
                        label="ICC color profile",
                        value=f"{size:,} bytes" if size else "present",
                        risk=RiskLevel.INFO,
                        weight=0,
                    )
                )
            findings.extend(_generic_container_findings(scan))
            if scan.trailing_bytes > 0:
                findings.append(
                    Finding(
                        key="trailing_data",
                        category=Category.OTHER,
                        label="Appended data after image end",
                        value=f"{scan.trailing_bytes:,} bytes",
                        risk=RiskLevel.LOW,
                        weight=6,
                    )
                )
            if fmt not in ("JPEG", "PNG", "WEBP"):
                findings.extend(_legacy_format_findings(img, fmt, animated))
    except (Image.DecompressionBombError, ImageTooLargeError):
        raise
    except Exception as exc:  # noqa: BLE001 - Pillow raises many decoder errors
        raise CorruptImageError(str(exc)) from exc

    # Stable, readable ordering: strongest findings first, technical last.
    findings.sort(key=lambda f: (f.weight, f.risk.rank), reverse=True)
    score = compute_score(findings)
    notes: list[str] = []
    if telegram_compressed:
        notes.append("telegram_compressed")
    if animated:
        notes.append("animated")
    if scan.truncated:
        notes.append("truncated_container")
    if fmt not in ("JPEG", "PNG", "WEBP"):
        notes.append("legacy_format")

    return InspectionReport(
        filename=filename or "image",
        format=fmt,
        size_bytes=len(data),
        width=width,
        height=height,
        mode=mode,
        findings=findings,
        container=scan,
        score=score,
        grade=grade_for(score),
        icc_bytes=scan.icc_bytes,
        gps=gps_point,
        exif_tag_count=tag_count,
        orientation=orientation,
        animated=animated,
        frame_count=frame_count,
        telegram_compressed=telegram_compressed,
        notes=notes,
    )


def _frame_count(img: Image.Image) -> int:
    try:
        return int(getattr(img, "n_frames", 1) or 1)
    except Exception:  # noqa: BLE001 - some plugins raise on n_frames
        return 1


# ---------------------------------------------------------------------------
# EXIF extraction (piexif -> exifread -> Pillow)
# ---------------------------------------------------------------------------


def _extract_exif(
    scan: ContainerScan, data: bytes, img: Image.Image, fmt: str
) -> tuple[list[Finding], GeoPoint | None, int, int]:
    raw_exif = scan.exif_bytes

    # 1) piexif gives the richest structured view (0th / Exif / GPS / IFD1).
    exif_dict: dict | None = None
    if fmt in ("JPEG", "WEBP"):
        try:
            candidate = piexif.load(data)
            if _has_exif_content(candidate):
                exif_dict = candidate
        except Exception:  # noqa: BLE001 - malformed EXIF is common in the wild
            exif_dict = None
    if exif_dict is None and raw_exif:
        try:
            candidate = piexif.load(raw_exif)
            if _has_exif_content(candidate):
                exif_dict = candidate
        except Exception:  # noqa: BLE001
            exif_dict = None

    if exif_dict is not None:
        findings, point, count, orientation = _findings_from_exif_dict(exif_dict)
        if findings:
            return findings, point, count, orientation

    # 2) exifread fallback for JPEG.
    if fmt == "JPEG":
        try:
            tags = exifread.process_file(io.BytesIO(data), details=False)
            if tags:
                findings, point, orientation = _findings_from_exifread(tags)
                if findings:
                    return findings, point, len(tags), orientation
        except Exception:  # noqa: BLE001
            logger.debug("exifread fallback failed", exc_info=True)

    # 3) Pillow fallback (also covers PNG / WebP edge cases).
    try:
        pil_exif = img.getexif()
        if pil_exif:
            exif_dict = {
                "0th": dict(pil_exif),
                "Exif": dict(pil_exif.get_ifd(0x8769)) if hasattr(pil_exif, "get_ifd") else {},
                "GPS": dict(pil_exif.get_ifd(0x8825)) if hasattr(pil_exif, "get_ifd") else {},
                "Interop": {},
                "1st": {},
                "thumbnail": None,
            }
            findings, point, count, orientation = _findings_from_exif_dict(exif_dict)
            return findings, point, count, orientation
    except Exception:  # noqa: BLE001
        logger.debug("Pillow EXIF fallback failed", exc_info=True)

    return [], None, 0, 1


def _has_exif_content(d: dict) -> bool:
    return bool(
        d.get("0th")
        or d.get("Exif")
        or d.get("GPS")
        or d.get("1st")
        or d.get("thumbnail")
    )


def _findings_from_exif_dict(d: dict) -> tuple[list[Finding], GeoPoint | None, int, int]:
    ifd0 = d.get("0th") or {}
    exif_ifd = d.get("Exif") or {}
    gps_ifd = d.get("GPS") or {}
    ifd1 = d.get("1st") or {}
    thumbnail = d.get("thumbnail") or b""
    findings: list[Finding] = []
    point: GeoPoint | None = None

    def add(
        key: str,
        category: Category,
        label: str,
        value: Any,
        risk: RiskLevel,
        weight: int,
    ) -> None:
        text = _clean(value)
        if text:
            findings.append(Finding(key, category, label, text, risk, weight))

    # -- device identity ----------------------------------------------------
    make = _text(ifd0.get(piexif.ImageIFD.Make))
    model = _text(ifd0.get(piexif.ImageIFD.Model))
    camera = model
    if make and model and not model.lower().startswith(make.lower()):
        camera = f"{make} {model}"
    elif not camera:
        camera = make
    add("camera", Category.DEVICE, "Camera", camera, RiskLevel.HIGH, 20)

    lens_make = _text(exif_ifd.get(piexif.ExifIFD.LensMake))
    lens_model = _text(exif_ifd.get(piexif.ExifIFD.LensModel))
    lens = lens_model
    if lens_make and lens_model and not lens_model.lower().startswith(lens_make.lower()):
        lens = f"{lens_make} {lens_model}"
    add("lens", Category.DEVICE, "Lens", lens, RiskLevel.LOW, 6)

    software = _text(ifd0.get(piexif.ImageIFD.Software))
    add("software", Category.SOFTWARE, "Software", software, RiskLevel.LOW, 8)

    host = _text(ifd0.get(piexif.ImageIFD.HostComputer))
    add("host_computer", Category.DEVICE, "Host computer", host, RiskLevel.MEDIUM, 10)

    serial = _text(exif_ifd.get(piexif.ExifIFD.BodySerialNumber))
    if serial:
        add("camera_serial", Category.DEVICE, "Camera serial", mask_secret(serial), RiskLevel.CRITICAL, 25)
    lens_serial = _text(exif_ifd.get(piexif.ExifIFD.LensSerialNumber))
    if lens_serial:
        add("lens_serial", Category.DEVICE, "Lens serial", mask_secret(lens_serial), RiskLevel.HIGH, 12)
    unique_id = _text(exif_ifd.get(piexif.ExifIFD.ImageUniqueID))
    if unique_id:
        add("image_unique_id", Category.DEVICE, "Image unique ID", mask_secret(unique_id), RiskLevel.HIGH, 15)

    # -- people & authorship ------------------------------------------------
    add("artist", Category.IDENTITY, "Artist / author", _text(ifd0.get(piexif.ImageIFD.Artist)), RiskLevel.MEDIUM, 15)
    add("copyright", Category.IDENTITY, "Copyright", _text(ifd0.get(piexif.ImageIFD.Copyright)), RiskLevel.MEDIUM, 12)
    add("description", Category.IDENTITY, "Image description", _text(ifd0.get(piexif.ImageIFD.ImageDescription)), RiskLevel.MEDIUM, 10)
    add("camera_owner", Category.IDENTITY, "Camera owner", _text(exif_ifd.get(piexif.ExifIFD.CameraOwnerName)), RiskLevel.MEDIUM, 15)

    for tag_id, key, label in (
        (piexif.ImageIFD.XPAuthor, "xp_author", "Windows author"),
        (piexif.ImageIFD.XPTitle, "xp_title", "Windows title"),
        (piexif.ImageIFD.XPComment, "xp_comment", "Windows comment"),
        (piexif.ImageIFD.XPKeywords, "xp_keywords", "Windows keywords"),
        (piexif.ImageIFD.XPSubject, "xp_subject", "Windows subject"),
    ):
        value = _utf16(ifd0.get(tag_id))
        add(key, Category.IDENTITY, label, value, RiskLevel.MEDIUM, 10 if key == "xp_author" else 8)

    user_comment = _decode_user_comment(exif_ifd.get(piexif.ExifIFD.UserComment))
    add("user_comment", Category.IDENTITY, "User comment", user_comment, RiskLevel.MEDIUM, 10)

    # -- timestamps ---------------------------------------------------------
    original = _text(exif_ifd.get(piexif.ExifIFD.DateTimeOriginal))
    digitized = _text(exif_ifd.get(piexif.ExifIFD.DateTimeDigitized))
    modified = _text(ifd0.get(piexif.ImageIFD.DateTime))
    raw_dt = original or digitized or modified
    if raw_dt:
        offset = _text(exif_ifd.get(piexif.ExifIFD.OffsetTimeOriginal))
        subsec = _text(exif_ifd.get(piexif.ExifIFD.SubSecTimeOriginal))
        value = _format_exif_datetime(raw_dt)
        if subsec:
            value += f".{subsec}"
        if offset:
            value += f" {offset}"
        add("timestamp", Category.TIMESTAMP, "Captured at" if original else "Modified at", value, RiskLevel.MEDIUM, 12)

    # -- camera settings (informational, no privacy weight) -----------------
    settings = _camera_settings(exif_ifd)
    add("camera_settings", Category.TECHNICAL, "Camera settings", settings, RiskLevel.INFO, 0)

    raw_orientation = ifd0.get(piexif.ImageIFD.Orientation)
    orientation = _to_int(raw_orientation, default=1)
    if raw_orientation is not None and orientation in _ORIENTATION_LABELS:
        add("orientation", Category.TECHNICAL, "Orientation", _ORIENTATION_LABELS[orientation], RiskLevel.INFO, 0)

    # -- embedded blocks ----------------------------------------------------
    maker_note = exif_ifd.get(piexif.ExifIFD.MakerNote)
    if maker_note:
        size = len(maker_note) if hasattr(maker_note, "__len__") else 0
        add(
            "maker_note",
            Category.EMBEDDED,
            "Maker note",
            f"{size:,} bytes (vendor block)" if size else "present",
            RiskLevel.MEDIUM,
            10,
        )

    if thumbnail or ifd1:
        detail = f"{len(thumbnail):,} bytes" if thumbnail else "thumbnail tags present"
        if thumbnail:
            try:
                with Image.open(io.BytesIO(thumbnail)) as thumb:
                    detail += f" · {thumb.width}×{thumb.height}"
            except Exception:  # noqa: BLE001
                pass
        findings.append(
            Finding("embedded_thumbnail", Category.EMBEDDED, "Embedded thumbnail", detail, RiskLevel.HIGH, 12)
        )

    # -- GPS ----------------------------------------------------------------
    gps_findings, point = _gps_findings(gps_ifd)
    findings.extend(gps_findings)

    tag_count = len(ifd0) + len(exif_ifd) + len(gps_ifd) + len(ifd1)
    return findings, point, tag_count, orientation


def _gps_findings(gps: dict) -> tuple[list[Finding], GeoPoint | None]:
    if not gps:
        return [], None
    findings: list[Finding] = []
    point: GeoPoint | None = None

    lat_raw = gps.get(piexif.GPSIFD.GPSLatitude)
    lon_raw = gps.get(piexif.GPSIFD.GPSLongitude)
    lat_ref = _text(gps.get(piexif.GPSIFD.GPSLatitudeRef)) or "N"
    lon_ref = _text(gps.get(piexif.GPSIFD.GPSLongitudeRef)) or "E"
    lat = gps_utils.dms_to_decimal(lat_raw, lat_ref) if lat_raw is not None else None
    lon = gps_utils.dms_to_decimal(lon_raw, lon_ref) if lon_raw is not None else None

    altitude_raw = gps.get(piexif.GPSIFD.GPSAltitude)
    altitude = gps_utils.rational_to_float(altitude_raw) if altitude_raw is not None else None
    below_sea = _to_int(gps.get(piexif.GPSIFD.GPSAltitudeRef), default=0) == 1

    if lat is not None and lon is not None:
        point = gps_utils.build_geo_point(
            lat,
            lon,
            altitude=(-altitude if altitude is not None and below_sea else altitude),
            dms_latitude=gps_utils.format_dms(lat_raw, lat_ref) if lat_raw is not None else "",
            dms_longitude=gps_utils.format_dms(lon_raw, lon_ref) if lon_raw is not None else "",
        )
        if point is not None:
            detail = f"{point.dms_latitude}, {point.dms_longitude}"
            findings.append(
                Finding(
                    "gps_coordinates",
                    Category.LOCATION,
                    "GPS coordinates",
                    point.coordinates,
                    RiskLevel.CRITICAL,
                    50,
                    detail=detail,
                )
            )
    if point is None:
        findings.append(
            Finding(
                "gps_block",
                Category.LOCATION,
                "GPS data block",
                f"{len(gps)} tags",
                RiskLevel.HIGH,
                30,
            )
        )

    if altitude is not None and point is not None:
        findings.append(
            Finding(
                "gps_altitude",
                Category.LOCATION,
                "Altitude",
                gps_utils.format_altitude(altitude, below_sea),
                RiskLevel.MEDIUM,
                10,
            )
        )

    date_stamp = _text(gps.get(piexif.GPSIFD.GPSDateStamp))
    time_stamp = gps.get(piexif.GPSIFD.GPSTimeStamp)
    if date_stamp:
        value = date_stamp.replace(":", "-")
        if isinstance(time_stamp, (tuple, list)) and len(time_stamp) == 3:
            parts = [gps_utils.rational_to_float(p) for p in time_stamp]
            if all(p is not None for p in parts):
                value += f" {int(parts[0]):02d}:{int(parts[1]):02d}:{int(parts[2]):02d} UTC"
        findings.append(
            Finding("gps_timestamp", Category.LOCATION, "GPS timestamp", value, RiskLevel.MEDIUM, 8)
        )

    speed = gps_utils.rational_to_float(gps.get(piexif.GPSIFD.GPSSpeed))
    if speed is not None:
        unit = {"K": "km/h", "M": "mph", "N": "kn"}.get(
            _text(gps.get(piexif.GPSIFD.GPSSpeedRef)).upper()[:1], ""
        )
        findings.append(
            Finding("gps_speed", Category.LOCATION, "Speed", f"{speed:.1f} {unit}".strip(), RiskLevel.LOW, 6)
        )

    direction = gps_utils.rational_to_float(gps.get(piexif.GPSIFD.GPSImgDirection))
    if direction is not None:
        ref = _text(gps.get(piexif.GPSIFD.GPSImgDirectionRef)).upper()[:1]
        suffix = "° true" if ref == "T" else "° magnetic" if ref == "M" else "°"
        findings.append(
            Finding("gps_direction", Category.LOCATION, "Camera direction", f"{direction:.1f}{suffix}", RiskLevel.LOW, 6)
        )

    processing = _decode_gps_text(gps.get(piexif.GPSIFD.GPSProcessingMethod))
    if processing:
        findings.append(
            Finding("gps_processing", Category.LOCATION, "Location source", processing, RiskLevel.LOW, 4)
        )

    area = _decode_gps_text(gps.get(piexif.GPSIFD.GPSAreaInformation))
    if area:
        findings.append(
            Finding("gps_area", Category.LOCATION, "Location area", truncate(area, 60), RiskLevel.MEDIUM, 8)
        )

    accuracy = gps_utils.rational_to_float(gps.get(piexif.GPSIFD.GPSHPositioningError))
    if accuracy is not None:
        findings.append(
            Finding("gps_accuracy", Category.LOCATION, "GPS accuracy", f"{accuracy:.1f} m", RiskLevel.LOW, 2)
        )

    dest_lat_raw = gps.get(piexif.GPSIFD.GPSDestLatitude)
    dest_lon_raw = gps.get(piexif.GPSIFD.GPSDestLongitude)
    if dest_lat_raw is not None and dest_lon_raw is not None:
        dlat = gps_utils.dms_to_decimal(dest_lat_raw, _text(gps.get(piexif.GPSIFD.GPSDestLatitudeRef)) or "N")
        dlon = gps_utils.dms_to_decimal(dest_lon_raw, _text(gps.get(piexif.GPSIFD.GPSDestLongitudeRef)) or "E")
        if dlat is not None and dlon is not None:
            findings.append(
                Finding(
                    "gps_destination",
                    Category.LOCATION,
                    "Destination coordinates",
                    gps_utils.format_coordinates(dlat, dlon),
                    RiskLevel.MEDIUM,
                    10,
                )
            )

    return findings, point


# ---------------------------------------------------------------------------
# exifread fallback
# ---------------------------------------------------------------------------


def _findings_from_exifread(tags: dict) -> tuple[list[Finding], GeoPoint | None, int]:
    findings: list[Finding] = []

    def raw(name: str) -> str:
        tag = tags.get(name)
        return _clean(getattr(tag, "printable", tag)) if tag is not None else ""

    def add(key: str, category: Category, label: str, value: str, risk: RiskLevel, weight: int) -> None:
        if value:
            findings.append(Finding(key, category, label, value, risk, weight))

    make = raw("Image Make")
    model = raw("Image Model")
    camera = f"{make} {model}" if make and model and not model.lower().startswith(make.lower()) else (model or make)
    add("camera", Category.DEVICE, "Camera", camera, RiskLevel.HIGH, 20)
    add("lens", Category.DEVICE, "Lens", raw("EXIF LensModel"), RiskLevel.LOW, 6)
    add("software", Category.SOFTWARE, "Software", raw("Image Software"), RiskLevel.LOW, 8)
    add("artist", Category.IDENTITY, "Artist / author", raw("Image Artist"), RiskLevel.MEDIUM, 15)
    add("copyright", Category.IDENTITY, "Copyright", raw("Image Copyright"), RiskLevel.MEDIUM, 12)
    serial = raw("EXIF BodySerialNumber")
    if serial:
        add("camera_serial", Category.DEVICE, "Camera serial", mask_secret(serial), RiskLevel.CRITICAL, 25)
    add("lens_serial", Category.DEVICE, "Lens serial", mask_secret(raw("EXIF LensSerialNumber")), RiskLevel.HIGH, 12)

    dt = raw("EXIF DateTimeOriginal") or raw("Image DateTime")
    if dt:
        add("timestamp", Category.TIMESTAMP, "Captured at", _format_exif_datetime(dt), RiskLevel.MEDIUM, 12)

    orientation = 1
    if "Image Orientation" in tags:
        values = getattr(tags["Image Orientation"], "values", None)
        if values:
            orientation = _to_int(values[0], default=1)
    if orientation in _ORIENTATION_LABELS:
        add("orientation", Category.TECHNICAL, "Orientation", _ORIENTATION_LABELS[orientation], RiskLevel.INFO, 0)

    point: GeoPoint | None = None
    gps_lat_tag = tags.get("GPS GPSLatitude")
    gps_lon_tag = tags.get("GPS GPSLongitude")
    if gps_lat_tag is not None and gps_lon_tag is not None:
        lat_ref = raw("GPS GPSLatitudeRef") or "N"
        lon_ref = raw("GPS GPSLongitudeRef") or "E"
        lat_values = list(getattr(gps_lat_tag, "values", []) or [])
        lon_values = list(getattr(gps_lon_tag, "values", []) or [])
        lat = gps_utils.dms_to_decimal(lat_values, lat_ref)
        lon = gps_utils.dms_to_decimal(lon_values, lon_ref)
        alt_tag = tags.get("GPS GPSAltitude")
        altitude = gps_utils.rational_to_float(getattr(alt_tag, "values", [None])[0]) if alt_tag is not None else None
        if lat is not None and lon is not None:
            point = gps_utils.build_geo_point(
                lat,
                lon,
                altitude=altitude,
                dms_latitude=gps_utils.format_dms(lat_values, lat_ref),
                dms_longitude=gps_utils.format_dms(lon_values, lon_ref),
            )
        if point is not None:
            findings.append(
                Finding(
                    "gps_coordinates",
                    Category.LOCATION,
                    "GPS coordinates",
                    point.coordinates,
                    RiskLevel.CRITICAL,
                    50,
                    detail=f"{point.dms_latitude}, {point.dms_longitude}",
                )
            )
        else:
            findings.append(
                Finding("gps_block", Category.LOCATION, "GPS data block", "present", RiskLevel.HIGH, 30)
            )
    elif any(key.startswith("GPS ") for key in tags):
        findings.append(
            Finding("gps_block", Category.LOCATION, "GPS data block", "present", RiskLevel.HIGH, 30)
        )

    thumbnail = tags.get("JPEGThumbnail") or tags.get("TIFFThumbnail")
    if thumbnail:
        detail = f"{len(thumbnail):,} bytes"
        try:
            with Image.open(io.BytesIO(thumbnail)) as thumb:
                detail += f" · {thumb.width}×{thumb.height}"
        except Exception:  # noqa: BLE001
            pass
        findings.append(
            Finding("embedded_thumbnail", Category.EMBEDDED, "Embedded thumbnail", detail, RiskLevel.HIGH, 12)
        )
    if tags.get("EXIF MakerNote"):
        findings.append(
            Finding("maker_note", Category.EMBEDDED, "Maker note", "vendor block", RiskLevel.MEDIUM, 10)
        )
    return findings, point, orientation


# ---------------------------------------------------------------------------
# XMP / IPTC / comments / PNG text / generic
# ---------------------------------------------------------------------------


def _xmp_findings(xmp_bytes: bytes) -> tuple[list[Finding], GeoPoint | None]:
    text = xmp_bytes.decode("utf-8", "replace")
    findings: list[Finding] = []
    parts: list[str] = []

    creator_tool = _xmp_search(
        text,
        (r'xmp:CreatorTool="([^"]+)"', r"<xmp:CreatorTool>([^<]+)</xmp:CreatorTool>"),
    )
    if creator_tool:
        parts.append(f"CreatorTool: {creator_tool}")
    creator = _xmp_search(
        text,
        (r'dc:creator="([^"]+)"', r"<dc:creator>.*?<rdf:li[^>]*>([^<]+)</rdf:li>"),
    )
    if creator:
        parts.append(f"Creator: {creator}")
    description = _xmp_search(
        text,
        (r'dc:description="([^"]+)"', r"<dc:description>.*?<rdf:li[^>]*>([^<]+)</rdf:li>"),
    )
    if description:
        parts.append(f"Description: {truncate(description, 30)}")
    created = _xmp_search(
        text,
        (r'photoshop:DateCreated="([^"]+)"', r'xmp:CreateDate="([^"]+)"'),
    )
    if created:
        parts.append(f"Created: {created}")

    point: GeoPoint | None = None
    lat_match = _XMP_GPS_LAT.search(text)
    lon_match = _XMP_GPS_LON.search(text)
    if lat_match and lon_match:
        lat = _parse_xmp_gps(lat_match.group(1))
        lon = _parse_xmp_gps(lon_match.group(1))
        if lat is not None and lon is not None:
            point = gps_utils.build_geo_point(lat, lon)
            if point is not None:
                findings.append(
                    Finding(
                        "xmp_gps",
                        Category.LOCATION,
                        "GPS coordinates in XMP",
                        point.coordinates,
                        RiskLevel.CRITICAL,
                        50,
                    )
                )

    summary = " · ".join(parts) if parts else f"{len(xmp_bytes):,} bytes packet"
    findings.append(
        Finding(
            "xmp_packet",
            Category.OTHER,
            "XMP metadata",
            truncate(summary, 95),
            RiskLevel.HIGH,
            15,
        )
    )
    return findings, point


def _xmp_search(text: str, patterns: tuple[str, ...]) -> str:
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return html.unescape(match.group(1)).strip()
    return ""


def _parse_xmp_gps(raw: str) -> float | None:
    value = raw.strip()
    if not value:
        return None
    ref = value[-1].upper()
    if ref in "NSEW":
        value = value[:-1]
    else:
        ref = ""
    parts = [p for p in re.split(r"[,;]", value) if p.strip()]
    try:
        numbers = [float(p) for p in parts[:3]]
    except ValueError:
        return None
    if not numbers:
        return None
    decimal = numbers[0]
    if len(numbers) > 1:
        decimal += numbers[1] / 60.0
    if len(numbers) > 2:
        decimal += numbers[2] / 3600.0
    if ref in ("S", "W"):
        decimal = -decimal
    return decimal


def _parse_iptc(payload: bytes) -> list[tuple[int, str]]:
    fields: list[tuple[int, str]] = []
    index = 0
    size = len(payload)
    while index < size:
        marker = payload.find(b"\x1c", index)
        if marker == -1 or marker + 5 > size:
            break
        record = payload[marker + 1]
        dataset = payload[marker + 2]
        length = int.from_bytes(payload[marker + 3 : marker + 5], "big")
        cursor = marker + 5
        if length & 0x8000:
            extra = length & 0x7FFF
            if extra > 4 or cursor + extra > size:
                index = marker + 1
                continue
            length = int.from_bytes(payload[cursor : cursor + extra], "big")
            cursor += extra
        if length > size - cursor or length > 200_000:
            index = marker + 1
            continue
        if record == 2 and dataset in _IPTC_FIELDS and length > 0:
            value = payload[cursor : cursor + length].decode("utf-8", "replace").strip()
            if value:
                fields.append((dataset, value))
        index = cursor + length
    return fields


def _iptc_findings(payload: bytes) -> list[Finding]:
    fields = _parse_iptc(payload)
    findings: list[Finding] = []
    if fields:
        summary = " · ".join(f"{_IPTC_FIELDS[dataset]}: {truncate(value, 28)}" for dataset, value in fields[:4])
        findings.append(
            Finding("iptc_block", Category.OTHER, "IPTC metadata", truncate(summary, 100), RiskLevel.HIGH, 12)
        )
        location_bits = [value for dataset, value in fields if dataset in _IPTC_LOCATION_FIELDS]
        if location_bits:
            findings.append(
                Finding(
                    "iptc_location",
                    Category.LOCATION,
                    "Location in IPTC",
                    truncate(", ".join(location_bits), 80),
                    RiskLevel.MEDIUM,
                    20,
                )
            )
    else:
        findings.append(
            Finding(
                "iptc_block",
                Category.OTHER,
                "IPTC / Photoshop block",
                f"{len(payload):,} bytes",
                RiskLevel.HIGH,
                12,
            )
        )
    return findings


def _comment_findings(comments: list[bytes]) -> list[Finding]:
    findings: list[Finding] = []
    for index, raw in enumerate(comments):
        text = raw.decode("utf-8", "replace").replace("\x00", "").strip()
        findings.append(
            Finding(
                f"jpeg_comment_{index}",
                Category.OTHER,
                "JPEG comment",
                truncate(text, 90) if text else "(empty comment block)",
                RiskLevel.MEDIUM,
                5,
            )
        )
    return findings


def _png_text_findings(chunks: list[TextChunk]) -> list[Finding]:
    findings: list[Finding] = []
    for chunk in chunks:
        key = chunk.key.strip()
        lowered = key.lower()
        if lowered == "xml:com.adobe.xmp":
            continue
        value = chunk.value.strip()
        if lowered in ("author", "artist", "creator", "owner"):
            category, risk, weight = Category.IDENTITY, RiskLevel.MEDIUM, 15
        elif lowered == "copyright":
            category, risk, weight = Category.IDENTITY, RiskLevel.MEDIUM, 12
        elif lowered in ("comment", "description", "title", "subject"):
            category, risk, weight = Category.IDENTITY, RiskLevel.MEDIUM, 8
        elif lowered in ("software", "creator tool", "application", "generator"):
            category, risk, weight = Category.SOFTWARE, RiskLevel.LOW, 8
        elif lowered in ("creation time", "date", "time", "timestamp"):
            category, risk, weight = Category.TIMESTAMP, RiskLevel.MEDIUM, 12
        else:
            category, risk, weight = Category.OTHER, RiskLevel.LOW, 4
        findings.append(
            Finding(
                f"png_text:{lowered}",
                category,
                f"PNG text · {key}",
                truncate(value, 90) if value else "(empty)",
                risk,
                weight,
            )
        )
    return findings


def _png_time_finding(payload: bytes) -> Finding | None:
    if len(payload) < 7:
        return None
    year = int.from_bytes(payload[0:2], "big")
    month, day, hour, minute, second = payload[2:7]
    return Finding(
        "png_time",
        Category.TIMESTAMP,
        "PNG modification time",
        f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d} UTC",
        RiskLevel.MEDIUM,
        12,
    )


def _generic_container_findings(scan: ContainerScan) -> list[Finding]:
    findings: list[Finding] = []
    for segment in scan.metadata_segments():
        if segment.category not in ("other", "embedded"):
            continue
        findings.append(
            Finding(
                f"segment:{segment.name}:{segment.offset}",
                Category.OTHER,
                segment.name,
                f"{segment.size:,} bytes",
                RiskLevel.LOW,
                4,
            )
        )
    return findings


def _legacy_format_findings(img: Image.Image, fmt: str, animated: bool) -> list[Finding]:
    findings: list[Finding] = []
    info = img.info or {}
    if fmt == "GIF":
        comment = info.get("comment")
        if comment:
            text = comment.decode("utf-8", "replace") if isinstance(comment, bytes) else str(comment)
            findings.append(
                Finding("gif_comment", Category.OTHER, "GIF comment", truncate(text, 90), RiskLevel.MEDIUM, 5)
            )
    if fmt == "TIFF":
        try:
            tags = img.tag_v2
            if len(tags):
                findings.append(
                    Finding("tiff_tags", Category.OTHER, "TIFF tags", f"{len(tags)} tags", RiskLevel.MEDIUM, 8)
                )
            artist = tags.get(315)
            if artist:
                findings.append(
                    Finding("artist", Category.IDENTITY, "Artist / author", _text(artist), RiskLevel.MEDIUM, 15)
                )
            software = tags.get(305)
            if software:
                findings.append(
                    Finding("software", Category.SOFTWARE, "Software", _text(software), RiskLevel.LOW, 8)
                )
        except Exception:  # noqa: BLE001
            pass
    return findings


# ---------------------------------------------------------------------------
# Value coercion helpers
# ---------------------------------------------------------------------------


def _clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace").replace("\x00", "").strip()
    text = str(value).strip()
    return "" if text.lower() in ("none", "null") else text


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace").strip("\x00 ").strip()
    return str(value).strip()


def _utf16(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        for encoding in ("utf-16-le", "utf-16-be", "utf-8"):
            try:
                text = value.decode(encoding).strip("\x00 ").strip()
                if text:
                    return text
            except UnicodeDecodeError:
                continue
        return ""
    return str(value).strip()


def _decode_user_comment(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        for prefix, encoding in (
            (b"ASCII\x00\x00\x00", "ascii"),
            (b"UNICODE\x00", "utf-16-be"),
            (b"JIS\x00\x00\x00\x00\x00", "shift_jis"),
        ):
            if value.startswith(prefix):
                try:
                    return value[len(prefix) :].decode(encoding, "replace").strip("\x00 ").strip()
                except Exception:  # noqa: BLE001
                    return ""
        return value.decode("utf-8", "replace").strip("\x00 ").strip()
    return str(value).strip()


def _decode_gps_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        for prefix in (b"ASCII\x00\x00\x00", b"UNICODE\x00"):
            if value.startswith(prefix):
                encoding = "utf-16-be" if prefix.startswith(b"UNICODE") else "ascii"
                value = value[len(prefix) :]
                return value.decode(encoding, "replace").strip("\x00 ").strip()
        return value.decode("utf-8", "replace").strip("\x00 ").strip()
    return str(value).strip()


def _to_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, bytes):
        return value[0] if len(value) == 1 else int.from_bytes(value, "big") if value else default
    if isinstance(value, (tuple, list)):
        return _to_int(value[0], default) if value else default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _format_exif_datetime(raw: str) -> str:
    text = (raw or "").strip().strip("\x00")
    match = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}:\d{2}:\d{2})", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)} {match.group(4)}"
    return text


def _camera_settings(exif_ifd: dict) -> str:
    parts: list[str] = []

    exposure = gps_utils.rational_to_float(exif_ifd.get(piexif.ExifIFD.ExposureTime))
    if exposure is not None and exposure > 0:
        if exposure < 1:
            parts.append(f"1/{round(1 / exposure)}s")
        else:
            parts.append(f"{exposure:g}s")

    fnumber = gps_utils.rational_to_float(exif_ifd.get(piexif.ExifIFD.FNumber))
    if fnumber is not None and fnumber > 0:
        parts.append(f"f/{fnumber:.1f}")

    iso_raw = exif_ifd.get(piexif.ExifIFD.ISOSpeedRatings)
    if isinstance(iso_raw, (tuple, list)):
        iso_raw = iso_raw[0] if iso_raw else None
    iso = _to_int(iso_raw, default=0) if iso_raw is not None else 0
    if iso:
        parts.append(f"ISO {iso}")

    focal = gps_utils.rational_to_float(exif_ifd.get(piexif.ExifIFD.FocalLength))
    if focal is not None and focal > 0:
        parts.append(f"{focal:.1f}mm")

    focal35 = _to_int(exif_ifd.get(piexif.ExifIFD.FocalLengthIn35mmFilm), default=0)
    if focal35:
        parts.append(f"{focal35}mm equiv.")

    flash_raw = exif_ifd.get(piexif.ExifIFD.Flash)
    if flash_raw is not None:
        fired = bool(_to_int(flash_raw, 0) & 0x1)
        parts.append("Flash fired" if fired else "No flash")

    return " · ".join(parts)

"""Byte-level container scanner tests."""

from __future__ import annotations

import struct

from bot.core.scanner import scan_bytes, strip_exif_prefix
from tests.image_factory import make_clean_jpeg, make_jpeg, make_png, make_webp, zlib_crc


def test_jpeg_scanner_finds_every_metadata_block():
    data = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    scan = scan_bytes(data)
    names = scan.metadata_names()
    assert scan.format == "JPEG"
    assert "APP1 Exif" in names
    assert "APP1 XMP" in names
    assert "APP13 IPTC / Photoshop" in names
    assert "COM comment" in names
    assert "APP2 ICC" in names
    assert scan.width == 160 and scan.height == 120
    assert scan.exif_bytes is not None
    assert scan.exif_bytes.startswith((b"MM\x00*", b"II*\x00"))
    assert scan.xmp_bytes and b"xmpmeta" in scan.xmp_bytes
    assert scan.icc_bytes and len(scan.icc_bytes) > 100
    assert scan.comments == [b"secret comment here"]
    assert scan.iptc_payload and scan.iptc_payload.startswith(b"Photoshop 3.0\x00")
    assert scan.trailing_bytes == len(b"APPENDED-BYTES")
    assert not scan.truncated


def test_clean_jpeg_has_only_structural_segments():
    scan = scan_bytes(make_clean_jpeg())
    assert scan.format == "JPEG"
    assert scan.metadata_names() == []
    assert scan.trailing_bytes == 0
    assert any(seg.name == "APP0 JFIF" for seg in scan.segments)
    assert any(seg.name == "SOF0" for seg in scan.segments)


def test_png_scanner_reads_chunks():
    data = make_png(text=True, xmp=True, exif=True, icc=True, time_chunk=True)
    scan = scan_bytes(data)
    names = scan.metadata_names()
    assert scan.format == "PNG"
    assert scan.width == 120 and scan.height == 80
    assert names.count("tEXt (text)") == 2
    assert "iTXt (international text)" in names
    assert "eXIf (EXIF)" in names
    assert "iCCP (ICC profile)" in names
    assert "tIME (timestamp)" in names
    keys = {chunk.key for chunk in scan.text_chunks}
    assert {"Author", "Software", "XML:com.adobe.xmp"} <= keys
    assert scan.exif_bytes and not scan.exif_bytes.startswith(b"Exif\x00\x00")
    assert scan.icc_bytes and len(scan.icc_bytes) > 100
    assert scan.png_time is not None and len(scan.png_time) == 7


def test_png_unknown_ancillary_chunk_is_metadata():
    data = make_png(text=False, exif=False)
    payload = b"private-data"
    chunk = struct.pack(">I", len(payload)) + b"prVt" + payload + struct.pack(">I", zlib_crc(b"prVt" + payload))
    data = data[:-12] + chunk + data[-12:]
    scan = scan_bytes(data)
    assert "chunk prVt" in scan.metadata_names()


def test_clean_png_has_no_metadata():
    data = make_png(text=False, exif=False)
    scan = scan_bytes(data)
    assert scan.metadata_names() == []
    assert scan.format == "PNG"


def test_webp_scanner_reads_chunks():
    data = make_webp(exif=True, xmp=True, icc=True)
    scan = scan_bytes(data)
    names = scan.metadata_names()
    assert scan.format == "WEBP"
    assert "EXIF chunk" in names
    assert "XMP chunk" in names
    assert "ICCP (ICC profile)" in names
    assert scan.width == 120 and scan.height == 80
    assert scan.exif_bytes and scan.xmp_bytes and scan.icc_bytes


def test_clean_webp_has_no_metadata():
    scan = scan_bytes(make_webp(exif=False))
    assert scan.metadata_names() == []
    assert scan.width == 120 and scan.height == 80


def test_animated_webp_detected():
    from tests.image_factory import make_animated_webp

    scan = scan_bytes(make_animated_webp())
    assert scan.format == "WEBP"
    assert scan.animated is True
    assert any(seg.name.startswith("AN") for seg in scan.segments)


def test_unknown_format_and_empty_bytes():
    assert scan_bytes(b"hello world").format == "UNKNOWN"
    assert scan_bytes(b"").format == "UNKNOWN"


def test_truncated_jpeg_is_flagged():
    data = make_jpeg()
    scan = scan_bytes(data[:40])
    assert scan.format == "JPEG"
    assert scan.truncated is True


def test_strip_exif_prefix():
    assert strip_exif_prefix(b"Exif\x00\x00II*\x00") == b"II*\x00"
    assert strip_exif_prefix(b"MM\x00*") == b"MM\x00*"

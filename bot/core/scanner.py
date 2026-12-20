"""Byte-level container scanner for JPEG, PNG and WebP.

This module never trusts Pillow's view of a file. It walks the actual container
structure so the bot can prove what metadata exists *before* cleaning and prove
that nothing remains *after* cleaning.
"""

from __future__ import annotations

import struct
import zlib

from bot.core.models import ContainerScan, SegmentInfo, TextChunk

_JPEG_SOF_MARKERS = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
_JPEG_STANDALONE = {0x01, *range(0xD0, 0xD8)}
_EXIF_PREFIX = b"Exif\x00\x00"
_XMP_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"
_XMP_EXT_HEADER = b"http://ns.adobe.com/xmp/extension/\x00"
_ICC_HEADER = b"ICC_PROFILE\x00"
_PHOTOSHOP_HEADER = b"Photoshop 3.0\x00"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def strip_exif_prefix(payload: bytes) -> bytes:
    return payload[6:] if payload.startswith(_EXIF_PREFIX) else payload


def scan_bytes(data: bytes) -> ContainerScan:
    """Detect the container by magic bytes and walk its structure."""
    if data[:2] == b"\xff\xd8":
        return _scan_jpeg(data)
    if data[:8] == _PNG_SIGNATURE:
        return _scan_png(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _scan_webp(data)
    return ContainerScan(format="UNKNOWN")


# ---------------------------------------------------------------------------
# JPEG
# ---------------------------------------------------------------------------


def _scan_jpeg(data: bytes) -> ContainerScan:
    scan = ContainerScan(format="JPEG")
    size = len(data)
    pos = 2
    icc_parts: list[tuple[int, int, bytes]] = []
    saw_sos = False

    while pos < size:
        if data[pos] != 0xFF:
            scan.truncated = True
            break
        marker_start = pos
        while pos < size and data[pos] == 0xFF:
            pos += 1
        if pos >= size:
            scan.truncated = True
            break
        marker = data[pos]
        pos += 1

        if marker == 0xD9:  # EOI
            scan.trailing_bytes = size - pos
            return _finalize_jpeg(scan, icc_parts)
        if marker == 0xDA:  # SOS — entropy-coded data follows
            saw_sos = True
            break
        if marker in _JPEG_STANDALONE:
            continue

        if pos + 2 > size:
            scan.truncated = True
            break
        seg_len = int.from_bytes(data[pos : pos + 2], "big")
        if seg_len < 2 or pos + seg_len > size:
            scan.truncated = True
            break
        payload = data[pos + 2 : pos + seg_len]
        offset = marker_start
        total = 2 + seg_len
        pos += seg_len

        if marker in _JPEG_SOF_MARKERS:
            if len(payload) >= 5:
                scan.height = int.from_bytes(payload[1:3], "big")
                scan.width = int.from_bytes(payload[3:5], "big")
            scan.segments.append(
                SegmentInfo(f"SOF{marker - 0xC0}", f"SOF{marker - 0xC0}", "structural", offset, total)
            )
            continue

        if marker == 0xE0:  # APP0
            if payload.startswith(b"JFIF\x00"):
                scan.segments.append(SegmentInfo("APP0", "APP0 JFIF", "structural", offset, total))
            elif payload.startswith(b"JFXX\x00"):
                scan.segments.append(
                    SegmentInfo("APP0", "APP0 JFXX (thumbnail)", "embedded", offset, total, True)
                )
            else:
                scan.segments.append(
                    SegmentInfo("APP0", "APP0 (application data)", "other", offset, total, True)
                )
            continue

        if marker == 0xE1:  # APP1
            if payload.startswith(_EXIF_PREFIX):
                scan.segments.append(SegmentInfo("APP1", "APP1 Exif", "exif", offset, total, True))
                if scan.exif_bytes is None:
                    scan.exif_bytes = payload[6:]
            elif payload.startswith(_XMP_HEADER):
                scan.segments.append(SegmentInfo("APP1", "APP1 XMP", "xmp", offset, total, True))
                if scan.xmp_bytes is None:
                    scan.xmp_bytes = payload[len(_XMP_HEADER) :]
            elif payload.startswith(_XMP_EXT_HEADER):
                scan.segments.append(
                    SegmentInfo("APP1", "APP1 XMP Extension", "xmp", offset, total, True)
                )
            else:
                scan.segments.append(
                    SegmentInfo("APP1", "APP1 (unknown)", "other", offset, total, True)
                )
            continue

        if marker == 0xE2:  # APP2
            if payload.startswith(_ICC_HEADER) and len(payload) >= 14:
                sequence = payload[12]
                count = payload[13]
                icc_parts.append((sequence, count, payload[14:]))
                scan.segments.append(
                    SegmentInfo("APP2", "APP2 ICC", "icc", offset, total, True, f"part {sequence}/{count}")
                )
            elif payload.startswith(b"MPF\x00"):
                scan.segments.append(
                    SegmentInfo("APP2", "APP2 MPF (multi-picture)", "embedded", offset, total, True)
                )
            else:
                scan.segments.append(
                    SegmentInfo("APP2", "APP2 (unknown)", "other", offset, total, True)
                )
            continue

        if marker == 0xED:  # APP13
            if payload.startswith(_PHOTOSHOP_HEADER):
                scan.segments.append(
                    SegmentInfo("APP13", "APP13 IPTC / Photoshop", "iptc", offset, total, True)
                )
                if scan.iptc_payload is None:
                    scan.iptc_payload = payload
            else:
                scan.segments.append(
                    SegmentInfo("APP13", "APP13 (unknown)", "other", offset, total, True)
                )
            continue

        if marker == 0xEE:  # APP14
            scan.segments.append(SegmentInfo("APP14", "APP14 Adobe", "structural", offset, total))
            continue

        if marker == 0xFE:  # COM
            scan.segments.append(SegmentInfo("COM", "COM comment", "comment", offset, total, True))
            scan.comments.append(payload)
            continue

        if 0xE3 <= marker <= 0xEF:
            scan.segments.append(
                SegmentInfo(f"APP{marker - 0xE0}", f"APP{marker - 0xE0} (application data)", "other", offset, total, True)
            )
            continue

        if marker == 0xDB:
            scan.segments.append(SegmentInfo("DQT", "DQT", "structural", offset, total))
        elif marker == 0xC4:
            scan.segments.append(SegmentInfo("DHT", "DHT", "structural", offset, total))
        elif marker == 0xDD:
            scan.segments.append(SegmentInfo("DRI", "DRI", "structural", offset, total))
        else:
            scan.segments.append(
                SegmentInfo(f"0x{marker:02X}", f"marker 0x{marker:02X}", "structural", offset, total)
            )

    if saw_sos:
        eoi = data.rfind(b"\xff\xd9")
        if eoi != -1 and eoi >= pos:
            scan.trailing_bytes = size - (eoi + 2)
        elif eoi == -1:
            scan.truncated = True
    return _finalize_jpeg(scan, icc_parts)


def _finalize_jpeg(scan: ContainerScan, icc_parts: list[tuple[int, int, bytes]]) -> ContainerScan:
    if icc_parts:
        expected = icc_parts[0][1]
        ordered = sorted(icc_parts, key=lambda item: item[0])
        if len(ordered) == expected and all(part[1] == expected for part in ordered):
            scan.icc_bytes = b"".join(part[2] for part in ordered)
        else:
            scan.icc_bytes = b"".join(part[2] for part in ordered)
    return scan


# ---------------------------------------------------------------------------
# PNG
# ---------------------------------------------------------------------------


def _scan_png(data: bytes) -> ContainerScan:
    scan = ContainerScan(format="PNG")
    size = len(data)
    pos = 8
    seen_idat = False

    while pos + 8 <= size:
        length = int.from_bytes(data[pos : pos + 4], "big")
        chunk_type = data[pos + 4 : pos + 8]
        payload_start = pos + 8
        payload_end = payload_start + length
        if payload_end + 4 > size:
            scan.truncated = True
            break
        payload = data[payload_start:payload_end]
        total = 12 + length
        offset = pos
        pos = payload_end + 4
        name = chunk_type.decode("latin-1")

        if chunk_type == b"IHDR":
            if length >= 8:
                scan.width = int.from_bytes(payload[0:4], "big")
                scan.height = int.from_bytes(payload[4:8], "big")
            scan.segments.append(SegmentInfo("IHDR", "IHDR", "structural", offset, total))
        elif chunk_type == b"IDAT":
            if not seen_idat:
                scan.segments.append(SegmentInfo("IDAT", "IDAT", "structural", offset, total))
                seen_idat = True
        elif chunk_type == b"IEND":
            scan.segments.append(SegmentInfo("IEND", "IEND", "structural", offset, total))
            scan.trailing_bytes = size - pos
            return scan
        elif chunk_type == b"acTL":
            scan.animated = True
            scan.segments.append(SegmentInfo("acTL", "acTL (APNG animation)", "structural", offset, total))
        elif chunk_type in (b"fcTL", b"fdAT"):
            scan.segments.append(SegmentInfo(name, name, "structural", offset, total))
        elif chunk_type == b"tEXt":
            key, _, value = payload.partition(b"\x00")
            text = value.decode("latin-1", "replace")
            scan.text_chunks.append(TextChunk(key.decode("latin-1", "replace"), text, "tEXt", offset, total))
            scan.segments.append(
                SegmentInfo("tEXt", "tEXt (text)", "text", offset, total, True, key.decode("latin-1", "replace"))
            )
        elif chunk_type == b"zTXt":
            key, _, rest = payload.partition(b"\x00")
            text = ""
            if len(rest) >= 1:
                try:
                    text = zlib.decompress(rest[1:]).decode("latin-1", "replace")
                except zlib.error:
                    text = ""
            scan.text_chunks.append(TextChunk(key.decode("latin-1", "replace"), text, "zTXt", offset, total))
            scan.segments.append(
                SegmentInfo("zTXt", "zTXt (compressed text)", "text", offset, total, True, key.decode("latin-1", "replace"))
            )
        elif chunk_type == b"iTXt":
            key, _, rest = payload.partition(b"\x00")
            text = ""
            if len(rest) >= 2:
                compressed = rest[0] == 1
                remainder = rest[2:]
                _lang, _, remainder = remainder.partition(b"\x00")
                _translated, _, raw_text = remainder.partition(b"\x00")
                if compressed:
                    try:
                        raw_text = zlib.decompress(raw_text)
                    except zlib.error:
                        raw_text = b""
                text = raw_text.decode("utf-8", "replace")
            scan.text_chunks.append(TextChunk(key.decode("latin-1", "replace"), text, "iTXt", offset, total))
            scan.segments.append(
                SegmentInfo("iTXt", "iTXt (international text)", "text", offset, total, True, key.decode("latin-1", "replace"))
            )
        elif chunk_type == b"eXIf":
            scan.segments.append(SegmentInfo("eXIf", "eXIf (EXIF)", "exif", offset, total, True))
            if scan.exif_bytes is None:
                scan.exif_bytes = strip_exif_prefix(payload)
        elif chunk_type == b"iCCP":
            profile_name, _, rest = payload.partition(b"\x00")
            if len(rest) >= 1:
                try:
                    scan.icc_bytes = zlib.decompress(rest[1:])
                except zlib.error:
                    scan.icc_bytes = None
            scan.segments.append(
                SegmentInfo("iCCP", "iCCP (ICC profile)", "icc", offset, total, True, profile_name.decode("latin-1", "replace"))
            )
        elif chunk_type == b"tIME":
            scan.png_time = payload
            scan.segments.append(SegmentInfo("tIME", "tIME (timestamp)", "time", offset, total, True))
        elif chunk_type in (b"gAMA", b"cHRM", b"sRGB", b"pHYs", b"bKGD", b"tRNS", b"sBIT", b"cICP", b"mDCV", b"cLLI", b"PLTE"):
            scan.segments.append(SegmentInfo(name, name, "structural", offset, total))
        else:
            ancillary = bool(chunk_type[0] & 0x20)
            scan.segments.append(
                SegmentInfo(name, f"chunk {name}", "other" if ancillary else "structural", offset, total, ancillary)
            )

    scan.truncated = True
    return scan


# ---------------------------------------------------------------------------
# WebP
# ---------------------------------------------------------------------------


def _scan_webp(data: bytes) -> ContainerScan:
    scan = ContainerScan(format="WEBP")
    size = len(data)
    declared = int.from_bytes(data[4:8], "little") + 8
    limit = min(size, declared) if declared >= 12 else size
    if declared > size:
        scan.truncated = True
    elif declared < size:
        scan.trailing_bytes = size - declared

    pos = 12
    while pos + 8 <= limit:
        fourcc = data[pos : pos + 4]
        chunk_size = int.from_bytes(data[pos + 4 : pos + 8], "little")
        payload_start = pos + 8
        payload_end = payload_start + chunk_size
        if payload_end > size:
            scan.truncated = True
            break
        name = fourcc.decode("latin-1")
        total = 8 + chunk_size + (chunk_size & 1)
        offset = pos
        padded_end = min(payload_end + (chunk_size & 1), size)

        if fourcc == b"VP8X":
            payload = data[payload_start:payload_end]
            if len(payload) >= 10:
                flags = payload[0]
                scan.width = 1 + int.from_bytes(payload[4:7], "little")
                scan.height = 1 + int.from_bytes(payload[7:10], "little")
                if flags & 0x01:
                    scan.animated = True
            scan.segments.append(SegmentInfo("VP8X", "VP8X", "structural", offset, total))
        elif fourcc == b"VP8 ":
            payload = data[payload_start:payload_end]
            if scan.width is None and len(payload) >= 10 and payload[3:6] == b"\x9d\x01\x2a":
                scan.width = int.from_bytes(payload[6:8], "little") & 0x3FFF
                scan.height = int.from_bytes(payload[8:10], "little") & 0x3FFF
            scan.segments.append(SegmentInfo("VP8 ", "VP8", "structural", offset, total))
        elif fourcc == b"VP8L":
            payload = data[payload_start:payload_end]
            if scan.width is None and len(payload) >= 5 and payload[0] == 0x2F:
                bits = int.from_bytes(payload[1:5], "little")
                scan.width = (bits & 0x3FFF) + 1
                scan.height = ((bits >> 14) & 0x3FFF) + 1
            scan.segments.append(SegmentInfo("VP8L", "VP8L", "structural", offset, total))
        elif fourcc == b"ALPH":
            scan.segments.append(SegmentInfo("ALPH", "ALPH", "structural", offset, total))
        elif fourcc == b"ANIM":
            scan.animated = True
            scan.segments.append(SegmentInfo("ANIM", "ANIM (animation)", "structural", offset, total))
        elif fourcc == b"ANMF":
            scan.animated = True
            scan.segments.append(SegmentInfo("ANMF", "ANMF (frame)", "structural", offset, total))
        elif fourcc == b"EXIF":
            payload = data[payload_start:payload_end]
            scan.segments.append(SegmentInfo("EXIF", "EXIF chunk", "exif", offset, total, True))
            if scan.exif_bytes is None:
                scan.exif_bytes = strip_exif_prefix(payload)
        elif fourcc == b"XMP ":
            scan.segments.append(SegmentInfo("XMP ", "XMP chunk", "xmp", offset, total, True))
            if scan.xmp_bytes is None:
                scan.xmp_bytes = data[payload_start:payload_end]
        elif fourcc == b"ICCP":
            scan.segments.append(SegmentInfo("ICCP", "ICCP (ICC profile)", "icc", offset, total, True))
            if scan.icc_bytes is None:
                scan.icc_bytes = data[payload_start:payload_end]
        else:
            scan.segments.append(
                SegmentInfo(name, f"chunk {name}", "other", offset, total, True)
            )
        pos = padded_end

    return scan


def describe_segment(segment: SegmentInfo) -> str:
    """Compact one-line description used in text reports."""
    kind = "metadata" if segment.is_metadata else "structure"
    return f"{segment.name} · {segment.size} B · {kind}"

"""Build deterministic test images with real EXIF, GPS, XMP, IPTC, ICC and more."""

from __future__ import annotations

import io
import struct
from typing import Iterable

import piexif
from PIL import Image, ImageCms
from PIL.PngImagePlugin import PngInfo

XMP_PACKET = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
    b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/" '
    b'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
    b'xmlns:exif="http://ns.adobe.com/exif/1.0/" '
    b'xmp:CreatorTool="Lightroom" dc:creator="Rahul" '
    b'exif:GPSLatitude="28,36.8333N" exif:GPSLongitude="77,12.5333E"/>'
    b"</rdf:RDF></x:xmpmeta>"
)

ICC_PROFILE = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def iptc_block(fields: Iterable[tuple[int, str]] = ((80, "Rahul"), (90, "Delhi"), (101, "India"))) -> bytes:
    data = b"".join(
        b"\x1c" + bytes([2, dataset]) + len(value.encode("utf-8")).to_bytes(2, "big") + value.encode("utf-8")
        for dataset, value in fields
    )
    padding = b"\x00" if len(data) % 2 else b""
    irb = b"8BIM\x04\x04\x00\x00" + len(data).to_bytes(4, "big") + data + padding
    return b"Photoshop 3.0\x00" + irb


def make_exif_bytes(
    *,
    orientation: int = 1,
    gps: bool = True,
    thumbnail: bool = True,
    serial: bool = True,
    with_gps_time: bool = True,
) -> bytes:
    exif_dict: dict = {
        "0th": {
            piexif.ImageIFD.Make: b"Apple",
            piexif.ImageIFD.Model: b"iPhone 15 Pro",
            piexif.ImageIFD.Software: b"iOS 18.1",
            piexif.ImageIFD.DateTime: b"2026:12:20 14:32:11",
            piexif.ImageIFD.Artist: b"Rahul Sharma",
            piexif.ImageIFD.HostComputer: b"Rahul-MacBook",
            piexif.ImageIFD.Orientation: orientation,
        },
        "Exif": {
            piexif.ExifIFD.DateTimeOriginal: b"2026:12:20 14:32:11",
            piexif.ExifIFD.OffsetTimeOriginal: b"+05:30",
            piexif.ExifIFD.LensModel: b"iPhone 15 Pro back triple camera 6.765mm f/1.78",
            piexif.ExifIFD.CameraOwnerName: b"Rahul Sharma",
            piexif.ExifIFD.ISOSpeedRatings: 80,
            piexif.ExifIFD.FNumber: (178, 100),
            piexif.ExifIFD.ExposureTime: (1, 120),
            piexif.ExifIFD.FocalLength: (6765, 1000),
            piexif.ExifIFD.FocalLengthIn35mmFilm: 24,
            piexif.ExifIFD.UserComment: b"ASCII\x00\x00\x00me at home",
            piexif.ExifIFD.MakerNote: b"\x01\x02\x03\x04vendor",
            piexif.ExifIFD.ImageUniqueID: b"ABCDEF1234567890",
        },
        "GPS": {
            piexif.GPSIFD.GPSLatitudeRef: b"N",
            piexif.GPSIFD.GPSLatitude: ((28, 1), (36, 1), (50, 1)),
            piexif.GPSIFD.GPSLongitudeRef: b"E",
            piexif.GPSIFD.GPSLongitude: ((77, 1), (12, 1), (32, 1)),
            piexif.GPSIFD.GPSAltitudeRef: 0,
            piexif.GPSIFD.GPSAltitude: (216, 1),
            piexif.GPSIFD.GPSDateStamp: b"2026:12:20",
        },
        "1st": {},
        "thumbnail": None,
        "Interop": {},
    }
    if serial:
        exif_dict["Exif"][piexif.ExifIFD.BodySerialNumber] = b"F2LX90ABCDEF"
    if gps and with_gps_time:
        exif_dict["GPS"][piexif.GPSIFD.GPSTimeStamp] = ((14, 1), (32, 1), (11, 1))
    if not gps:
        exif_dict["GPS"] = {}
    if thumbnail:
        thumb = Image.new("RGB", (32, 24), (10, 200, 10))
        buffer = io.BytesIO()
        thumb.save(buffer, "JPEG")
        exif_dict["thumbnail"] = buffer.getvalue()
    return piexif.dump(exif_dict)


def _segment(marker: int, payload: bytes) -> bytes:
    return b"\xff" + bytes([marker]) + struct.pack(">H", len(payload) + 2) + payload


def _insert_jpeg_metadata(data: bytes, xmp: bool, iptc: bool, comment: bool) -> bytes:
    prefix = b""
    if xmp:
        prefix += _segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + XMP_PACKET)
    if iptc:
        prefix += _segment(0xED, iptc_block())
    if comment:
        prefix += _segment(0xFE, b"secret comment here")
    return data[:2] + prefix + data[2:] if prefix else data


def make_jpeg(
    *,
    width: int = 160,
    height: int = 120,
    color: tuple[int, int, int] = (30, 90, 180),
    exif: bool = True,
    gps: bool = True,
    xmp: bool = False,
    iptc: bool = False,
    comment: bool = False,
    icc: bool = False,
    thumbnail: bool = True,
    orientation: int = 1,
    trailing: bool = False,
    quality: int = 92,
) -> bytes:
    image = Image.new("RGB", (width, height), color)
    buffer = io.BytesIO()
    kwargs: dict = {"quality": quality}
    if exif:
        kwargs["exif"] = make_exif_bytes(orientation=orientation, gps=gps, thumbnail=thumbnail)
    if icc:
        kwargs["icc_profile"] = ICC_PROFILE
    image.save(buffer, "JPEG", **kwargs)
    data = _insert_jpeg_metadata(buffer.getvalue(), xmp=xmp, iptc=iptc, comment=comment)
    return data + (b"APPENDED-BYTES" if trailing else b"")


def make_png(
    *,
    width: int = 120,
    height: int = 80,
    color: tuple[int, int, int] = (200, 60, 90),
    text: bool = True,
    xmp: bool = False,
    exif: bool = True,
    gps: bool = True,
    icc: bool = False,
    time_chunk: bool = False,
    mode: str = "RGB",
) -> bytes:
    image = Image.new(mode, (width, height), color)
    info = PngInfo()
    if text:
        info.add_text("Author", "Rahul")
        info.add_text("Software", "TestApp")
    if xmp:
        info.add_itxt("XML:com.adobe.xmp", XMP_PACKET.decode("utf-8"))
    kwargs: dict = {"pnginfo": info}
    if exif:
        kwargs["exif"] = make_exif_bytes(gps=gps)
    if icc:
        kwargs["icc_profile"] = ICC_PROFILE
    buffer = io.BytesIO()
    image.save(buffer, "PNG", **kwargs)
    data = buffer.getvalue()
    if time_chunk:
        payload = struct.pack(">HBBBBB", 2026, 12, 20, 14, 32, 11)
        chunk = struct.pack(">I", len(payload)) + b"tIME" + payload + struct.pack(">I", zlib_crc(b"tIME" + payload))
        data = data[:-12] + chunk + data[-12:]
    return data


def make_webp(
    *,
    width: int = 120,
    height: int = 80,
    color: tuple[int, int, int] = (40, 160, 120),
    exif: bool = True,
    gps: bool = True,
    xmp: bool = False,
    icc: bool = False,
    quality: int = 92,
) -> bytes:
    image = Image.new("RGB", (width, height), color)
    kwargs: dict = {"quality": quality}
    if exif:
        kwargs["exif"] = make_exif_bytes(gps=gps)
    if xmp:
        kwargs["xmp"] = XMP_PACKET
    if icc:
        kwargs["icc_profile"] = ICC_PROFILE
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", **kwargs)
    return buffer.getvalue()


def make_clean_jpeg(color: tuple[int, int, int] = (10, 200, 150)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (96, 64), color).save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def make_animated_webp() -> bytes:
    frames = [Image.new("RGB", (32, 32), color) for color in ((255, 0, 0), (0, 255, 0))]
    buffer = io.BytesIO()
    frames[0].save(buffer, "WEBP", save_all=True, append_images=frames[1:], duration=100, loop=0)
    return buffer.getvalue()


def zlib_crc(data: bytes) -> int:
    import zlib

    return zlib.crc32(data) & 0xFFFFFFFF

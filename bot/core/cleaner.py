"""Metadata cleaner: rebuilds pixels and proves the result is clean."""

from __future__ import annotations

import io
import re
import time
from pathlib import Path, PurePosixPath

import piexif
from PIL import Image, ImageOps, UnidentifiedImageError

from bot.constants import FORMAT_EXTENSIONS, FORMAT_MIME
from bot.core.errors import (
    AnimatedImageError,
    CleanError,
    CorruptImageError,
    OutputTooLargeError,
    VerificationError,
)
from bot.core.inspector import inspect_bytes
from bot.core.models import (
    Category,
    CleanOptions,
    CleanResult,
    Finding,
    InspectionReport,
    OutputFormat,
    PrivacyMode,
    Verification,
)
from bot.core.scorer import grade_for

_ICC_SEGMENTS = {"APP2 ICC", "iCCP (ICC profile)", "ICCP (ICC profile)"}
_EXIF_SEGMENTS = {"APP1 Exif", "eXIf (EXIF)", "EXIF chunk"}


class Cleaner:
    """Strips metadata by decoding, re-orienting and re-encoding fresh pixels."""

    def __init__(
        self,
        *,
        max_pixels: int = 50_000_000,
        max_output_bytes: int = 45 * 1024 * 1024,
    ) -> None:
        self.max_pixels = max_pixels
        self.max_output_bytes = max_output_bytes

    def clean(
        self,
        data: bytes,
        filename: str = "image",
        options: CleanOptions | None = None,
        *,
        telegram_compressed: bool = False,
    ) -> CleanResult:
        options = options or CleanOptions()
        if not 60 <= int(options.quality) <= 100:
            raise CleanError("quality must be between 60 and 100", code="invalid_quality")
        started = time.perf_counter()

        before = inspect_bytes(
            data,
            filename,
            telegram_compressed=telegram_compressed,
            max_pixels=self.max_pixels,
        )
        if before.animated:
            raise AnimatedImageError("animated images are not supported")

        # Already clean and no conversion requested: return original bytes
        # untouched (no generational loss).
        if (
            options.output_format is OutputFormat.ORIGINAL
            and before.format in ("JPEG", "PNG", "WEBP")
            and before.score == 0
            and not before.metadata_segments
        ):
            verification, after = self._verify(
                data, options, keep_icc=bool(before.icc_bytes), location_exif=False
            )
            if verification.passed:
                return CleanResult(
                    data=data,
                    filename=safe_filename(filename, before.format),
                    format=before.format,
                    mime=FORMAT_MIME[before.format],
                    size_before=len(data),
                    size_after=len(data),
                    width=before.width,
                    height=before.height,
                    options=options,
                    removed=[],
                    verification=verification,
                    score_before=before.score,
                    score_after=after.score,
                    grade_before=before.grade,
                    grade_after=after.grade,
                    orientation_before=before.orientation,
                    orientation_baked=False,
                    icc_kept=bool(before.icc_bytes),
                    warnings=["already_clean"],
                    duration_ms=(time.perf_counter() - started) * 1000,
                    source_report=before,
                )

        warnings: list[str] = []
        if telegram_compressed:
            warnings.append("telegram_compressed")

        try:
            with Image.open(io.BytesIO(data)) as src:
                src.load()
                has_alpha = _has_alpha(src)
                target = _resolve_target(before.format, options.output_format, has_alpha)
                if target != before.format:
                    warnings.append("converted_format")
                if options.output_format is OutputFormat.ORIGINAL and before.format not in ("JPEG", "PNG", "WEBP"):
                    warnings.append("legacy_format_reencoded")

                try:
                    img = ImageOps.exif_transpose(src)
                except Exception:  # noqa: BLE001 - malformed orientation data
                    img = _manual_orientation(src, before.orientation)
                img.load()
                img = img.copy()
                if img.mode == "P" and "transparency" in img.info:
                    img = img.convert("RGBA")
                img.info = {}
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise CorruptImageError(str(exc)) from exc

        img, flattened = _normalise_mode(img, target, has_alpha)
        if flattened:
            warnings.append("alpha_flattened")

        keep_icc = options.mode in (PrivacyMode.STANDARD, PrivacyMode.LOCATION) and bool(before.icc_bytes)
        if options.mode is PrivacyMode.STRICT and before.icc_bytes:
            warnings.append("icc_stripped")

        exif_out: bytes | None = None
        if options.mode is PrivacyMode.LOCATION:
            if before.format in ("JPEG", "PNG", "WEBP"):
                exif_out, parsed = _build_location_safe_exif(before, data)
                if not parsed:
                    warnings.append("location_mode_exif_dropped")
            else:
                warnings.append("location_mode_stripped_all")

        output = _encode(img, target, options.quality, keep_icc, before.icc_bytes, exif_out)
        if len(output) > self.max_output_bytes:
            raise OutputTooLargeError(
                f"cleaned file is {len(output):,} bytes (limit {self.max_output_bytes:,})"
            )

        verification, after = self._verify(
            output,
            options,
            keep_icc=keep_icc,
            location_exif=bool(exif_out),
        )
        if not verification.passed:
            raise VerificationError(
                "cleaned file failed verification",
                detail=", ".join(k for k, ok in verification.checks.items() if not ok),
            )

        after_keys = {f.key for f in after.findings}
        removed = [
            f
            for f in before.findings
            if f.weight > 0 and f.key not in after_keys
        ]
        if len(output) > len(data):
            warnings.append("size_increased")

        target_name = output_filename(filename, target)
        duration_ms = (time.perf_counter() - started) * 1000
        return CleanResult(
            data=output,
            filename=target_name,
            format=target,
            mime=FORMAT_MIME[target],
            size_before=len(data),
            size_after=len(output),
            width=img.width,
            height=img.height,
            options=options,
            removed=removed,
            verification=verification,
            score_before=before.score,
            score_after=after.score,
            grade_before=before.grade,
            grade_after=grade_for(after.score),
            orientation_before=before.orientation,
            orientation_baked=before.orientation in range(2, 9),
            icc_kept=keep_icc,
            warnings=warnings,
            duration_ms=duration_ms,
            source_report=before,
        )

    def _verify(
        self,
        cleaned: bytes,
        options: CleanOptions,
        *,
        keep_icc: bool,
        location_exif: bool,
    ) -> tuple[Verification, InspectionReport]:
        after = inspect_bytes(cleaned, "cleaned", max_pixels=self.max_pixels)
        segments = after.container.metadata_names() if after.container else []
        allowed: set[str] = set()
        if keep_icc:
            allowed |= _ICC_SEGMENTS
        if options.mode is PrivacyMode.LOCATION and location_exif:
            allowed |= _EXIF_SEGMENTS
        unexpected = [name for name in segments if name not in allowed]

        location_findings = [f for f in after.findings if f.category is Category.LOCATION]
        sensitive = [f for f in after.findings if f.weight > 0]

        if options.mode is PrivacyMode.LOCATION:
            sidecar = [
                f
                for f in after.findings
                if f.weight > 0
                and f.category not in (Category.DEVICE, Category.TIMESTAMP, Category.IDENTITY, Category.SOFTWARE)
            ]
            checks = {
                "no_location_findings": not location_findings and not after.has_gps,
                "no_sidecar_metadata": not unexpected and not sidecar,
                "icc_policy": keep_icc or not any(name in _ICC_SEGMENTS for name in segments),
            }
            if location_exif:
                checks["exif_retained"] = after.exif_tag_count > 0
            gps_free = not location_findings and not after.has_gps
            passed = all(checks.values())
            return (
                Verification(
                    passed=passed,
                    residual_metadata=unexpected,
                    residual_score=after.score,
                    gps_free=gps_free,
                    checks=checks,
                ),
                after,
            )

        checks = {
            "no_metadata_segments": not unexpected,
            "no_sensitive_findings": not sensitive,
            "score_zero": after.score == 0,
            "gps_free": not location_findings and not after.has_gps,
            "icc_policy": keep_icc or not any(name in _ICC_SEGMENTS for name in segments),
        }
        return (
            Verification(
                passed=all(checks.values()),
                residual_metadata=unexpected,
                residual_score=after.score,
                gps_free=not location_findings and not after.has_gps,
                checks=checks,
            ),
            after,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _has_alpha(img: Image.Image) -> bool:
    if img.mode in ("RGBA", "LA", "PA", "RGBa", "La"):
        return True
    if img.mode == "P" and "transparency" in img.info:
        return True
    return "transparency" in img.info


def _resolve_target(source_format: str, requested: OutputFormat, has_alpha: bool) -> str:
    if requested is OutputFormat.ORIGINAL:
        if source_format in ("JPEG", "PNG", "WEBP"):
            return source_format
        return "PNG" if has_alpha else "JPEG"
    return {
        OutputFormat.JPEG: "JPEG",
        OutputFormat.PNG: "PNG",
        OutputFormat.WEBP: "WEBP",
    }[requested]


def _manual_orientation(img: Image.Image, orientation: int) -> Image.Image:
    transpose = Image.Transpose
    operations = {
        2: transpose.FLIP_LEFT_RIGHT,
        3: transpose.ROTATE_180,
        4: transpose.FLIP_TOP_BOTTOM,
        5: transpose.TRANSPOSE,
        6: transpose.ROTATE_270,
        7: transpose.TRANSVERSE,
        8: transpose.ROTATE_90,
    }
    operation = operations.get(orientation)
    if operation is None:
        return img.copy()
    return img.transpose(operation)


def _normalise_mode(img: Image.Image, target: str, has_alpha: bool) -> tuple[Image.Image, bool]:
    """Return an image whose mode the target encoder accepts."""
    flattened = False
    if target == "JPEG":
        if has_alpha or img.mode in ("RGBA", "LA", "PA", "RGBa", "La"):
            rgba = img.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.getchannel("A"))
            flattened = True
            return background, flattened
        if img.mode not in ("RGB", "L"):
            return img.convert("RGB"), flattened
        return img, flattened

    if target == "WEBP":
        if img.mode not in ("RGB", "RGBA"):
            return img.convert("RGBA" if has_alpha else "RGB"), flattened
        return img, flattened

    # PNG accepts grayscale and alpha modes; normalise palette and CMYK.
    if img.mode == "P":
        return img.convert("RGBA" if has_alpha else "RGB"), flattened
    if img.mode in ("RGB", "RGBA", "L", "LA", "1", "I", "I;16"):
        return img, flattened
    return img.convert("RGBA" if has_alpha else "RGB"), flattened


def _encode(
    img: Image.Image,
    target: str,
    quality: int,
    keep_icc: bool,
    icc_bytes: bytes | None,
    exif_out: bytes | None,
) -> bytes:
    buffer = io.BytesIO()
    kwargs: dict = {}
    if keep_icc and icc_bytes:
        kwargs["icc_profile"] = icc_bytes
    if exif_out:
        kwargs["exif"] = exif_out

    if target == "JPEG":
        img.save(buffer, "JPEG", quality=quality, optimize=True, progressive=True, **kwargs)
    elif target == "PNG":
        img.save(buffer, "PNG", optimize=True, **kwargs)
    elif target == "WEBP":
        img.save(buffer, "WEBP", quality=quality, method=4, **kwargs)
    else:  # pragma: no cover - guarded by _resolve_target
        raise CleanError(f"unsupported output format {target}")
    return buffer.getvalue()


def _build_location_safe_exif(before: InspectionReport, data: bytes) -> tuple[bytes | None, bool]:
    """Keep camera EXIF, drop GPS, thumbnail, MakerNote and free-text comments.

    Returns ``(exif_bytes_or_none, parsed_ok)``.
    """
    raw = before.container.exif_bytes if before.container else None
    if not raw:
        return None, True

    exif_dict = None
    for candidate in (raw, data):
        try:
            loaded = piexif.load(candidate)
        except Exception:  # noqa: BLE001
            continue
        if loaded:
            exif_dict = loaded
            break
    if exif_dict is None:
        return None, False

    try:
        exif_dict["GPS"] = {}
        exif_dict["1st"] = {}
        exif_dict["thumbnail"] = None
        exif_ifd = exif_dict.get("Exif") or {}
        exif_ifd.pop(piexif.ExifIFD.MakerNote, None)
        exif_ifd.pop(piexif.ExifIFD.UserComment, None)
        ifd0 = exif_dict.get("0th") or {}
        ifd0.pop(piexif.ImageIFD.XPComment, None)
        if not ifd0 and not exif_ifd and not exif_dict.get("Interop"):
            return None, True
        payload = piexif.dump(exif_dict)
        return payload, True
    except Exception:  # noqa: BLE001
        return None, False


def safe_filename(original: str, fmt: str, prefix: str = "") -> str:
    base = PurePosixPath(str(original or "image").replace("\\", "/")).name
    stem = Path(base).stem
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "", stem)
    stem = re.sub(r"\s+", "_", stem).strip(" ._-")[:60] or "image"
    extension = FORMAT_EXTENSIONS.get(fmt, ".img")
    return f"{prefix}{stem}{extension}"


def output_filename(original: str, fmt: str, prefix: str = "clean_") -> str:
    return safe_filename(original, fmt, prefix=prefix)

"""Batch processing for Telegram albums and ZIP archives."""

from __future__ import annotations

import io
import json
import logging
import re
import time
import zipfile
from pathlib import Path, PurePosixPath

from bot.constants import (
    CLEANABLE_EXTENSIONS,
    HTML_REPORT_NAME,
    MANIFEST_NAME,
    VERSION,
    ZIP_CLEANED_DIR,
    ZIP_REPORT_DIR,
)
from bot.core.cleaner import Cleaner, output_filename
from bot.core.errors import BatchError, CleanroomError
from bot.core.html_report import render_batch_html
from bot.core.models import BatchItem, BatchResult, CleanOptions, Finding
from bot.core.scorer import grade_for
from bot.utils.formatting import iso_now

logger = logging.getLogger(__name__)

MAX_TOP_FINDINGS = 8


class BatchProcessor:
    """Cleans many images and bundles results with manifest + HTML report."""

    def __init__(
        self,
        cleaner: Cleaner | None = None,
        *,
        max_files: int = 30,
        max_total_bytes: int = 80 * 1024 * 1024,
        max_entry_bytes: int = 20 * 1024 * 1024,
    ) -> None:
        self.cleaner = cleaner or Cleaner()
        self.max_files = max_files
        self.max_total_bytes = max_total_bytes
        self.max_entry_bytes = max_entry_bytes

    # -- public API ---------------------------------------------------------
    def process_zip(
        self,
        zip_bytes: bytes,
        options: CleanOptions | None = None,
        *,
        filename: str = "archive.zip",
    ) -> BatchResult:
        options = options or CleanOptions()
        started = time.perf_counter()
        if not zip_bytes:
            raise BatchError("empty zip archive", code="invalid_zip")

        try:
            archive = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except (zipfile.BadZipFile, OSError) as exc:
            raise BatchError("not a valid zip archive", code="invalid_zip") from exc

        items: list[BatchItem] = []
        blobs: dict[str, bytes] = {}
        used_names: set[str] = set()

        with archive:
            infos = [info for info in archive.infolist() if self._is_candidate(info)]
            if not infos:
                raise BatchError("no supported images inside the archive", code="no_images_in_zip")
            if len(infos) > self.max_files:
                raise BatchError(
                    f"archive has {len(infos)} images (limit {self.max_files})",
                    code="too_many_files",
                    detail=str(len(infos)),
                )
            declared = sum(max(0, info.file_size) for info in infos)
            if declared > self.max_total_bytes:
                raise BatchError("archive expands beyond the safety limit", code="zip_too_large")

            total_read = 0
            for info in infos:
                name = _member_name(info.filename)
                if info.file_size > self.max_entry_bytes:
                    items.append(BatchItem(source_name=name, ok=False, error="file_too_large", size_before=info.file_size))
                    continue
                try:
                    with archive.open(info) as handle:
                        data = handle.read(self.max_entry_bytes + 1)
                except Exception as exc:  # noqa: BLE001 - encrypted/corrupt entries
                    logger.warning("zip entry %s could not be read: %s", name, exc)
                    items.append(BatchItem(source_name=name, ok=False, error="read_error"))
                    continue
                total_read += len(data)
                if total_read > self.max_total_bytes:
                    raise BatchError("archive expands beyond the safety limit", code="zip_too_large")
                if len(data) > self.max_entry_bytes:
                    items.append(BatchItem(source_name=name, ok=False, error="file_too_large", size_before=len(data)))
                    continue
                self._process_one(name, data, options, items, blobs, used_names)

        if not any(item.ok for item in items):
            raise BatchError("no valid images could be cleaned", code="no_valid_images")

        stem = _safe_stem(filename or "archive.zip")
        return self._finalize(
            items,
            blobs,
            options,
            source_kind="zip",
            archive_name=filename,
            zip_filename=f"clean_{stem}.zip",
            started=started,
        )

    def process_images(
        self,
        images: list[tuple[str, bytes]],
        options: CleanOptions | None = None,
        *,
        bundle_name: str = "album",
        zip_filename: str | None = None,
    ) -> BatchResult:
        options = options or CleanOptions()
        started = time.perf_counter()
        if not images:
            raise BatchError("no images supplied", code="no_images")
        if len(images) > self.max_files:
            raise BatchError(
                f"batch has {len(images)} images (limit {self.max_files})",
                code="too_many_files",
                detail=str(len(images)),
            )

        items: list[BatchItem] = []
        blobs: dict[str, bytes] = {}
        used_names: set[str] = set()
        for index, (name, data) in enumerate(images):
            clean_name = _member_name(name or f"image_{index + 1}.jpg")
            if len(data) > self.max_entry_bytes:
                items.append(BatchItem(source_name=clean_name, ok=False, error="file_too_large", size_before=len(data)))
                continue
            self._process_one(clean_name, data, options, items, blobs, used_names)

        if not any(item.ok for item in items):
            raise BatchError("no valid images could be cleaned", code="no_valid_images")

        target_name = zip_filename or f"cleanroom_{_safe_stem(bundle_name)}.zip"
        return self._finalize(
            items,
            blobs,
            options,
            source_kind="album" if bundle_name == "album" else "batch",
            archive_name=bundle_name,
            zip_filename=target_name,
            started=started,
        )

    # -- internals ----------------------------------------------------------
    def _is_candidate(self, info: zipfile.ZipInfo) -> bool:
        if info.is_dir():
            return False
        raw = info.filename.replace("\\", "/")
        if raw.startswith("__MACOSX/") or "/__MACOSX/" in raw:
            return False
        base = PurePosixPath(raw).name
        if not base or base.startswith("."):
            return False
        return Path(base).suffix.lower() in CLEANABLE_EXTENSIONS

    def _process_one(
        self,
        name: str,
        data: bytes,
        options: CleanOptions,
        items: list[BatchItem],
        blobs: dict[str, bytes],
        used_names: set[str],
    ) -> None:
        try:
            result = self.cleaner.clean(data, name, options)
        except CleanroomError as exc:
            items.append(
                BatchItem(
                    source_name=name,
                    ok=False,
                    error=exc.code,
                    size_before=len(data),
                )
            )
            return
        except Exception:  # noqa: BLE001 - one bad file must not kill the batch
            logger.exception("unexpected failure while cleaning %s", name)
            items.append(BatchItem(source_name=name, ok=False, error="error", size_before=len(data)))
            return

        output_name = _unique_name(result.filename or output_filename(name, result.format), used_names)
        blobs[output_name] = result.data
        items.append(
            BatchItem(
                source_name=name,
                output_name=output_name,
                ok=True,
                format=result.format,
                size_before=result.size_before,
                size_after=result.size_after,
                width=result.width,
                height=result.height,
                score_before=result.score_before,
                score_after=result.score_after,
                grade_before=result.grade_before,
                grade_after=result.grade_after,
                removed_count=result.removed_count,
                removed=list(result.removed),
                verification_passed=result.verified,
                icc_kept=result.icc_kept,
                warnings=list(result.warnings),
            )
        )

    def _finalize(
        self,
        items: list[BatchItem],
        blobs: dict[str, bytes],
        options: CleanOptions,
        *,
        source_kind: str,
        archive_name: str,
        zip_filename: str,
        started: float,
    ) -> BatchResult:
        cleaned = [item for item in items if item.ok]
        total_before = sum(item.size_before for item in cleaned)
        total_after = sum(item.size_after for item in cleaned)
        removed_count = sum(item.removed_count for item in cleaned)
        score_before = max((item.score_before for item in cleaned), default=0)
        score_after = max((item.score_after for item in cleaned), default=0)
        top_findings = _aggregate_findings(cleaned)

        manifest = {
            "product": "CLEANROOM Metadata Remover",
            "version": VERSION,
            "generated_at": iso_now(),
            "source": source_kind,
            "archive": archive_name,
            "mode": options.mode.value,
            "output_format": options.output_format.value,
            "quality": options.quality,
            "summary": {
                "total": len(items),
                "cleaned": len(cleaned),
                "failed": len(items) - len(cleaned),
                "removed_identifiers": removed_count,
                "score_before": score_before,
                "score_after": score_after,
                "grade_before": grade_for(score_before),
                "grade_after": grade_for(score_after),
                "bytes_before": total_before,
                "bytes_after": total_after,
            },
            "files": [_item_to_manifest(item) for item in items],
            "top_findings": [
                {
                    "key": finding.key,
                    "label": finding.label,
                    "value": finding.value,
                    "category": finding.category.value,
                    "risk": finding.risk.value,
                    "count": count,
                }
                for finding, count in top_findings
            ],
        }
        html_report = render_batch_html(manifest)

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            for item in cleaned:
                bundle.writestr(
                    f"{ZIP_CLEANED_DIR}/{item.output_name}",
                    blobs[item.output_name],
                    compress_type=zipfile.ZIP_STORED,
                )
            bundle.writestr(
                f"{ZIP_REPORT_DIR}/{MANIFEST_NAME}",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
            bundle.writestr(f"{ZIP_REPORT_DIR}/{HTML_REPORT_NAME}", html_report)

        duration_ms = (time.perf_counter() - started) * 1000
        return BatchResult(
            items=items,
            zip_bytes=zip_buffer.getvalue(),
            zip_filename=zip_filename,
            manifest=manifest,
            html=html_report,
            mode=options.mode.value,
            score_before=score_before,
            score_after=score_after,
            grade_before=grade_for(score_before),
            grade_after=grade_for(score_after),
            total_before=total_before,
            total_after=total_after,
            removed_count=removed_count,
            top_findings=top_findings,
            duration_ms=duration_ms,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _aggregate_findings(items: list[BatchItem]) -> list[tuple[Finding, int]]:
    counts: dict[str, int] = {}
    first: dict[str, Finding] = {}
    for item in items:
        for finding in item.removed:
            counts[finding.key] = counts.get(finding.key, 0) + 1
            first.setdefault(finding.key, finding)
    ordered = sorted(
        first.values(),
        key=lambda f: (f.weight, counts[f.key], f.risk.rank),
        reverse=True,
    )
    return [(finding, counts[finding.key]) for finding in ordered[:MAX_TOP_FINDINGS]]


def _item_to_manifest(item: BatchItem) -> dict:
    if not item.ok:
        return {
            "source": item.source_name,
            "ok": False,
            "error": item.error,
            "size_before": item.size_before,
        }
    return {
        "source": item.source_name,
        "output": item.output_name,
        "ok": True,
        "format": item.format,
        "size_before": item.size_before,
        "size_after": item.size_after,
        "width": item.width,
        "height": item.height,
        "score_before": item.score_before,
        "score_after": item.score_after,
        "grade_before": item.grade_before,
        "grade_after": item.grade_after,
        "removed_count": item.removed_count,
        "removed": [
            {
                "key": finding.key,
                "label": finding.label,
                "value": finding.value,
                "category": finding.category.value,
                "risk": finding.risk.value,
            }
            for finding in item.removed
        ],
        "verification_passed": item.verification_passed,
        "icc_kept": item.icc_kept,
        "warnings": list(item.warnings),
    }


def _member_name(raw: str) -> str:
    text = (raw or "").replace("\\", "/")
    base = PurePosixPath(text).name.strip()
    if not base or base in (".", ".."):
        return "image"
    return base[:120]


def _safe_stem(raw: str) -> str:
    base = PurePosixPath(str(raw or "archive").replace("\\", "/")).name
    stem = Path(base).stem
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:50]
    return stem or "archive"


def _unique_name(name: str, used: set[str]) -> str:
    if name not in used:
        used.add(name)
        return name
    stem, dot, extension = name.rpartition(".")
    if not dot:
        stem, extension = name, ""
    counter = 2
    while True:
        candidate = f"{stem}_{counter}.{extension}" if extension else f"{stem}_{counter}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1

"""Batch engine tests: albums, ZIP archives, manifests, reports and safety limits."""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from bot.core.batch import BatchProcessor
from bot.core.cleaner import Cleaner
from bot.core.errors import BatchError
from bot.core.inspector import inspect_bytes
from tests.image_factory import make_clean_jpeg, make_jpeg, make_png, make_webp


def _processor(**kwargs) -> BatchProcessor:
    params = {"max_files": 10, "max_total_bytes": 20 * 1024 * 1024, "max_entry_bytes": 20 * 1024 * 1024}
    params.update(kwargs)
    return BatchProcessor(Cleaner(), **params)


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()


async def test_process_images_builds_verified_bundle():
    processor = _processor()
    batch = processor.process_images(
        [
            ("IMG_001.jpg", make_jpeg(xmp=True, iptc=True)),
            ("IMG_002.png", make_png(text=True, xmp=True, time_chunk=True)),
            ("already_clean.jpg", make_clean_jpeg()),
            ("broken.jpg", b"\xff\xd8\xff\xe0broken"),
        ],
        bundle_name="album",
        zip_filename="album_bundle.zip",
    )

    assert batch.cleaned_count == 3
    assert batch.failed_count == 1
    assert batch.removed_count > 0
    assert batch.zip_filename == "album_bundle.zip"
    assert batch.score_before > 0
    assert batch.score_after == 0
    assert batch.grade_after == "A+"
    assert batch.failed[0].error == "corrupt_image"

    manifest = batch.manifest
    assert manifest["source"] == "album"
    assert manifest["archive"] == "album"
    assert manifest["summary"]["total"] == 4
    assert manifest["summary"]["cleaned"] == 3
    assert manifest["summary"]["failed"] == 1
    assert len(manifest["files"]) == 4
    assert manifest["top_findings"]

    archive = zipfile.ZipFile(io.BytesIO(batch.zip_bytes))
    names = set(archive.namelist())
    assert "report/manifest.json" in names
    assert "report/report.html" in names
    cleaned_files = [n for n in names if n.startswith("cleaned/")]
    assert len(cleaned_files) == 3
    for name in cleaned_files:
        assert inspect_bytes(archive.read(name), name).score == 0

    stored = json.loads(archive.read("report/manifest.json"))
    assert stored["summary"] == manifest["summary"]
    html = archive.read("report/report.html").decode("utf-8")
    assert "Batch privacy report" in html
    assert "album" in html


def test_duplicate_output_names_are_disambiguated():
    processor = _processor()
    batch = processor.process_images(
        [
            ("photo.jpg", make_jpeg()),
            ("photo.jpg", make_jpeg(xmp=True)),
            ("photo.jpg", make_jpeg(iptc=True)),
        ]
    )
    outputs = [item.output_name for item in batch.cleaned]
    assert len(outputs) == 3
    assert len(set(outputs)) == 3
    assert outputs[0] == "clean_photo.jpg"
    assert outputs[1] == "clean_photo_2.jpg"
    assert outputs[2] == "clean_photo_3.jpg"


def test_batch_rejects_empty_oversized_and_invalid_batches():
    processor = _processor(max_files=2)
    with pytest.raises(BatchError) as excinfo:
        processor.process_images([])
    assert excinfo.value.code == "no_images"

    with pytest.raises(BatchError) as excinfo:
        processor.process_images([("a.jpg", make_jpeg()), ("b.jpg", make_jpeg()), ("c.jpg", make_jpeg())])
    assert excinfo.value.code == "too_many_files"
    assert excinfo.value.detail == "3"

    with pytest.raises(BatchError) as excinfo:
        processor.process_images([("bad.jpg", b"not-an-image")])
    assert excinfo.value.code == "no_valid_images"


def test_process_zip_reads_nested_images_and_ignores_junk():
    processor = _processor()
    data = _zip(
        {
            "holiday/IMG_001.jpg": make_jpeg(xmp=True),
            "holiday/deep/IMG_002.webp": make_webp(xmp=True),
            "__MACOSX/holiday/._IMG_001.jpg": b"junk",
            ".hidden.jpg": make_jpeg(),
            "notes.txt": b"not an image",
        }
    )
    batch = processor.process_zip(data, filename="my photos.zip")

    assert batch.cleaned_count == 2
    assert batch.failed_count == 0
    assert batch.zip_filename == "clean_my_photos.zip"
    assert batch.manifest["source"] == "zip"
    assert batch.manifest["archive"] == "my photos.zip"
    sources = {item.source_name for item in batch.items}
    assert sources == {"IMG_001.jpg", "IMG_002.webp"}

    archive = zipfile.ZipFile(io.BytesIO(batch.zip_bytes))
    assert set(archive.namelist()) == {
        "cleaned/clean_IMG_001.jpg",
        "cleaned/clean_IMG_002.webp",
        "report/manifest.json",
        "report/report.html",
    }


def test_process_zip_sanitises_traversal_names():
    processor = _processor()
    batch = processor.process_zip(_zip({"../../etc/evil.jpg": make_jpeg()}), filename="evil.zip")
    assert batch.cleaned_count == 1
    assert batch.items[0].source_name == "evil.jpg"
    assert batch.items[0].output_name == "clean_evil.jpg"
    archive = zipfile.ZipFile(io.BytesIO(batch.zip_bytes))
    for name in archive.namelist():
        assert ".." not in name
        assert not name.startswith("/")


def test_process_zip_rejects_invalid_and_empty_archives():
    processor = _processor()
    with pytest.raises(BatchError) as excinfo:
        processor.process_zip(b"not a zip", filename="x.zip")
    assert excinfo.value.code == "invalid_zip"

    with pytest.raises(BatchError) as excinfo:
        processor.process_zip(_zip({"readme.txt": b"hello"}), filename="x.zip")
    assert excinfo.value.code == "no_images_in_zip"

    with pytest.raises(BatchError) as excinfo:
        processor.process_zip(_zip({"bad.jpg": b"broken"}), filename="x.zip")
    assert excinfo.value.code == "no_valid_images"


def test_process_zip_enforces_file_count_and_size_limits():
    processor = _processor(max_files=1)
    two = _zip({"a.jpg": make_jpeg(), "b.jpg": make_jpeg()})
    with pytest.raises(BatchError) as excinfo:
        processor.process_zip(two, filename="two.zip")
    assert excinfo.value.code == "too_many_files"

    # Declared expanded size guard (zip bomb protection) triggers before reading.
    bomb = _zip({"big.jpg": b"\x00" * (2 * 1024 * 1024)})
    processor = _processor(max_total_bytes=1024 * 1024)
    with pytest.raises(BatchError) as excinfo:
        processor.process_zip(bomb, filename="bomb.zip")
    assert excinfo.value.code == "zip_too_large"


def test_process_zip_skips_entries_over_per_file_limit():
    small = make_clean_jpeg()
    big = make_jpeg(xmp=True)
    assert len(big) > len(small)
    processor = _processor(max_entry_bytes=len(small) + 16)
    batch = processor.process_zip(
        _zip({"big.jpg": big, "small.jpg": small}),
        filename="mixed.zip",
    )
    assert batch.cleaned_count == 1
    assert batch.failed_count == 1
    assert batch.failed[0].source_name == "big.jpg"
    assert batch.failed[0].error == "file_too_large"


def test_batch_reports_carry_expected_fields():
    processor = _processor()
    batch = processor.process_images([("a.jpg", make_jpeg(xmp=True))], bundle_name="album")
    assert batch.html.startswith("<!DOCTYPE html>")
    assert "<svg" in batch.html
    assert "http://" not in batch.html and "https://" not in batch.html
    assert batch.duration_ms >= 0
    assert batch.bytes_saved == batch.total_before - batch.total_after
    assert len(batch.cleaned) == 1
    assert batch.cleaned[0].verification_passed is True

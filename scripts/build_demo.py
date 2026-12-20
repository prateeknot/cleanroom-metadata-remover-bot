#!/usr/bin/env python3
"""Regenerate the deterministic demo assets under ``demo/``.

The fixtures come from ``tests.image_factory`` so the demo cards always match
the exact inputs used by the test-suite.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.core.batch import BatchProcessor  # noqa: E402
from bot.core.cleaner import Cleaner
from bot.core.inspector import inspect_bytes
from bot.core.models import CleanOptions
from bot.core.report_card import render_batch_card, render_report_card
from tests.image_factory import make_clean_jpeg, make_jpeg

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebuild CLEANROOM demo assets")
    parser.add_argument("--out", default=str(ROOT / "demo"), help="output directory")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    rich = make_jpeg(xmp=True, iptc=True, comment=True, icc=True, trailing=True)
    (out / "report_clean.jpg").write_bytes(rich)

    report = inspect_bytes(rich, "IMG_20261220_143211.jpg")
    (out / "card_inspect.png").write_bytes(render_report_card(report))

    cleaner = Cleaner()
    options = CleanOptions()
    result = cleaner.clean(rich, "IMG_20261220_143211.jpg", options)
    (out / "report_clean_cleaned.jpg").write_bytes(result.data)
    (out / "card_clean.png").write_bytes(render_report_card(report, result))

    empty = make_clean_jpeg()
    empty_report = inspect_bytes(empty, "already_clean.jpg")
    (out / "card_empty.png").write_bytes(render_report_card(empty_report))

    batch = BatchProcessor(cleaner).process_images(
        [
            ("IMG_001.jpg", make_jpeg()),
            ("IMG_002.jpg", make_jpeg(xmp=True)),
            ("already_clean.jpg", empty),
            ("broken.jpg", b"\xff\xd8\xff\xe0not-a-real-jpeg"),
        ],
        options,
        bundle_name="album",
        zip_filename="batch_album.zip",
    )
    (out / "batch_album.zip").write_bytes(batch.zip_bytes)
    (out / "batch_report.html").write_text(batch.html, encoding="utf-8")
    (out / "card_batch.png").write_bytes(render_batch_card(batch))

    print(f"demo assets written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

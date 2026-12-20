#!/usr/bin/env python3
"""Local command-line front-end for the CLEANROOM engine.

Inspect or clean an image on your machine without running the Telegram bot.
All processing happens in memory; the only file written is the explicit output.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.core.cleaner import Cleaner  # noqa: E402
from bot.core.errors import CleanroomError
from bot.core.inspector import inspect_bytes
from bot.core.models import CleanOptions, OutputFormat, PrivacyMode
from bot.core.report_card import render_report_card
from bot.utils.formatting import human_size

GLYPH = {"critical": "!!", "high": "! ", "medium": "· ", "low": "  ", "info": "  "}


def _read(path: Path) -> bytes:
    return path.read_bytes()


def _print_report(report) -> None:
    print(f"◆ {report.filename}")
    print(
        f"  {report.format} · {report.width}×{report.height} · {human_size(report.size_bytes)}"
        f" · score {report.score}/100 · grade {report.grade}"
    )
    if report.gps is not None:
        print(f"  GPS: {report.gps.coordinates}")
    print(f"  metadata segments: {len(report.metadata_segments)} · EXIF tags: {report.exif_tag_count}")
    exposed = report.exposed_findings
    if not exposed:
        print("  no embedded identifiers found — file is already clean")
        return
    print(f"  identifiers found: {len(exposed)}")
    for finding in exposed:
        print(
            f"    {GLYPH.get(finding.risk.value, '  ')} {finding.risk.value.upper():8} "
            f"{finding.label}: {finding.value}"
        )
    technical = [f for f in report.findings if f.weight == 0]
    if technical:
        print("  technical:")
        for finding in technical:
            print(f"      {finding.label}: {finding.value}")


def cmd_inspect(args: argparse.Namespace) -> int:
    data = _read(Path(args.image))
    report = inspect_bytes(data, Path(args.image).name)
    if args.json:
        import json

        payload = {
            "file": report.filename,
            "format": report.format,
            "width": report.width,
            "height": report.height,
            "score": report.score,
            "grade": report.grade,
            "gps": report.gps.coordinates if report.gps else None,
            "findings": [
                {
                    "key": f.key,
                    "label": f.label,
                    "value": f.value,
                    "risk": f.risk.value,
                    "category": f.category.value,
                    "weight": f.weight,
                }
                for f in report.findings
            ],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        _print_report(report)
    if args.card:
        Path(args.card).write_bytes(render_report_card(report))
        print(f"  card written to {args.card}")
    return 0


def cmd_clean(args: argparse.Namespace) -> int:
    source = Path(args.image)
    data = _read(source)
    options = CleanOptions(
        mode=PrivacyMode(args.mode),
        output_format=OutputFormat(args.format),
        quality=args.quality,
        report_card=not args.no_card,
    )
    cleaner = Cleaner()
    result = cleaner.clean(data, source.name, options)
    destination = Path(args.output) if args.output else source.with_name(_output_name(result.filename))
    destination.write_bytes(result.data)

    print(f"◆ {source.name} → {destination}")
    print(
        f"  {result.format} · {result.width}×{result.height}"
        f" · {human_size(result.size_before)} → {human_size(result.size_after)}"
        f" · removed {result.removed_count} identifiers"
    )
    print(f"  score {result.score_before}/100 ({result.grade_before}) → {result.score_after}/100 ({result.grade_after})")
    print(f"  mode {result.options.mode.value} · verification {'passed' if result.verified else 'FAILED'}")
    if result.warnings:
        print(f"  notes: {', '.join(result.warnings)}")
    if args.card:
        Path(args.card).write_bytes(render_report_card(result.source_report, result))
        print(f"  card written to {args.card}")
    if not result.verified:
        return 1
    return 0


def _output_name(name: str) -> str:
    from bot.core.cleaner import output_filename

    suffix = Path(name).suffix.lstrip(".").upper() or "JPEG"
    fmt = "JPEG" if suffix == "JPG" else suffix
    try:
        return output_filename(name, fmt)
    except KeyError:
        return f"clean_{name}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="clean_file",
        description="CLEANROOM — inspect or strip image metadata locally",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="analyse a file and print its metadata report")
    inspect.add_argument("image", help="path to an image")
    inspect.add_argument("--json", action="store_true", help="print machine-readable JSON")
    inspect.add_argument("--card", metavar="PNG", help="also render the visual report card")
    inspect.set_defaults(func=cmd_inspect)

    clean = sub.add_parser("clean", help="strip metadata and write a verified clean copy")
    clean.add_argument("image", help="path to an image")
    clean.add_argument("-o", "--output", help="output path (default: clean_<name> beside the source)")
    clean.add_argument("--mode", choices=[m.value for m in PrivacyMode], default="standard")
    clean.add_argument("--format", choices=[f.value for f in OutputFormat], default="original")
    clean.add_argument("--quality", type=int, choices=(85, 92, 100), default=92)
    clean.add_argument("--no-card", action="store_true", help="disable report-card captioning metadata")
    clean.add_argument("--card", metavar="PNG", help="also render the visual before/after card")
    clean.set_defaults(func=cmd_clean)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except CleanroomError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: cannot read file: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

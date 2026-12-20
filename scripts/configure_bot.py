#!/usr/bin/env python3
"""Publish the bot profile (commands, descriptions, menu button) via the Bot API.

Usage (from the project root, with BOT_TOKEN in .env):

    python scripts/configure_bot.py
    python scripts/configure_bot.py --dry-run
    python scripts/configure_bot.py --delete-webhook

The script is idempotent: running it again simply re-applies the same profile.
It never prints the bot token.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bot.config import Settings  # noqa: E402

PUBLIC_COMMANDS_EN: list[tuple[str, str]] = [
    ("start", "Open the main menu"),
    ("help", "How it works, modes and limits"),
    ("inspect", "Analyse the next image or a replied file"),
    ("clean", "Clean the next image or a replied file"),
    ("batch", "Process an album or ZIP of images"),
    ("settings", "Mode, format, quality and report card"),
    ("language", "Switch between English and Hindi"),
    ("privacy", "How your files are handled — zero retention"),
    ("terms", "Terms of service and acceptable use"),
    ("forget", "Delete your stored settings and counters"),
    ("about", "Version, stack and capabilities"),
]

PUBLIC_COMMANDS_HI: list[tuple[str, str]] = [
    ("start", "मुख्य मेनू खोलें"),
    ("help", "यह कैसे काम करता है, मोड और सीमाएँ"),
    ("inspect", "अगली इमेज या रिप्लाई की फ़ाइल जाँचें"),
    ("clean", "अगली इमेज या रिप्लाई की फ़ाइल साफ़ करें"),
    ("batch", "एल्बम या ZIP से कई इमेज प्रोसेस करें"),
    ("settings", "मोड, फ़ॉर्मैट, क्वालिटी और रिपोर्ट कार्ड"),
    ("language", "अंग्रेज़ी और हिंदी के बीच बदलें"),
    ("privacy", "आपकी फ़ाइलें कैसे संभाली जाती हैं — ज़ीरो रिटेंशन"),
    ("terms", "सेवा की शर्तें और स्वीकार्य उपयोग"),
    ("forget", "आपकी सेव की गई सेटिंग्स और काउंटर हटाएँ"),
    ("about", "वर्ज़न, स्टैक और क्षमताएँ"),
]

SHORT_DESCRIPTION_EN = (
    "Strip EXIF, GPS and hidden metadata from photos — in memory, zero retention."
)
SHORT_DESCRIPTION_HI = (
    "फ़ोटो से EXIF, GPS और छिपा मेटाडेटा हटाएँ — मेमोरी में, ज़ीरो रिटेंशन।"
)

DESCRIPTION_EN = (
    "CLEANROOM removes EXIF, GPS, camera serials, timestamps, XMP, IPTC, ICC and "
    "hidden container blocks from images.\n\n"
    "Send a photo or file: inspect it first or clean it and get a verified "
    "before/after report. Batch albums (2-10 images) or a ZIP of up to 30 images.\n\n"
    "Files are processed in memory and never stored. English and Hindi. "
    "Not affiliated with Telegram."
)

DESCRIPTION_HI = (
    "CLEANROOM इमेज से EXIF, GPS, कैमरा सीरियल, टाइमस्टैम्प, XMP, IPTC, ICC और "
    "छिपे कंटेनर ब्लॉक हटाता है।\n\n"
    "फ़ोटो या फ़ाइल भेजें: पहले जाँचें या साफ़ करें और वेरिफाइड बिफ़ोर/आफ़्टर रिपोर्ट पाएँ। "
    "एल्बम (2-10 इमेज) या 30 इमेज तक की ZIP बैच करें।\n\n"
    "फ़ाइलें मेमोरी में प्रोसेस होती हैं और कभी सेव नहीं होतीं। अंग्रेज़ी और हिंदी। "
    "Telegram से संबद्ध नहीं।"
)


def _command_payload(commands: list[tuple[str, str]]) -> dict:
    return {"commands": [{"command": name, "description": desc} for name, desc in commands]}


def plan_payloads() -> list[tuple[str, dict]]:
    """Return the ordered Bot API calls that make up the bot profile."""
    return [
        ("setMyCommands", _command_payload(PUBLIC_COMMANDS_EN)),
        ("setMyCommands", {**_command_payload(PUBLIC_COMMANDS_HI), "language_code": "hi"}),
        ("setMyDescription", {"description": DESCRIPTION_EN}),
        ("setMyDescription", {"description": DESCRIPTION_HI, "language_code": "hi"}),
        ("setMyShortDescription", {"short_description": SHORT_DESCRIPTION_EN}),
        ("setMyShortDescription", {"short_description": SHORT_DESCRIPTION_HI, "language_code": "hi"}),
        ("setChatMenuButton", {"menu_button": {"type": "commands"}}),
    ]


def api_call(token: str, method: str, payload: dict | None = None, *, timeout: float = 20.0):
    """Call one Bot API method and return its ``result``."""
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("description", str(exc))
        except Exception:  # noqa: BLE001 - keep the HTTP status if the body is not JSON
            detail = f"HTTP {exc.code}"
        raise RuntimeError(f"{method} failed: {detail}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"{method} failed: {exc}") from None
    if not body.get("ok"):
        raise RuntimeError(f"{method} failed: {body.get('description', 'unknown error')}")
    return body.get("result")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="configure_bot",
        description="Publish CLEANROOM's commands, descriptions and menu button via the Bot API.",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the payloads and exit")
    parser.add_argument(
        "--delete-webhook",
        action="store_true",
        help="call deleteWebhook before applying the profile (needed for polling)",
    )
    parser.add_argument("--timeout", type=float, default=20.0, help="HTTP timeout in seconds")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payloads = plan_payloads()

    if args.dry_run:
        print("CLEANROOM bot profile (dry run)")
        for method, payload in payloads:
            print(f"- {method}: {json.dumps(payload, ensure_ascii=False)}")
        if args.delete_webhook:
            print("- deleteWebhook: {\"drop_pending_updates\": false}")
        return 0

    try:
        settings = Settings()
        settings.validate_runtime()
    except Exception as exc:  # noqa: BLE001 - pydantic ValidationError or missing token
        print(f"error: {exc}", file=sys.stderr)
        return 2

    token = settings.bot_token
    try:
        me = api_call(token, "getMe", timeout=args.timeout)
        print(f"bot: @{me.get('username', '?')} ({me.get('first_name', '?')})")
        if args.delete_webhook:
            api_call(token, "deleteWebhook", {"drop_pending_updates": False}, timeout=args.timeout)
            print("webhook: deleted (polling ready)")
        for method, payload in payloads:
            api_call(token, method, payload, timeout=args.timeout)
            suffix = f" [{payload['language_code']}]" if "language_code" in payload else ""
            print(f"ok: {method}{suffix}")
    except RuntimeError as exc:
        message = str(exc).replace(token, "<token>")
        print(f"error: {message}", file=sys.stderr)
        return 1
    print("bot profile updated")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

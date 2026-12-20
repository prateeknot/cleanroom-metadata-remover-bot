"""Local CLI tests for scripts/clean_file.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from bot.core.inspector import inspect_bytes
from tests.image_factory import make_jpeg

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "clean_file.py"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_cli_inspect_json_and_card(tmp_path):
    source = tmp_path / "photo.jpg"
    source.write_bytes(make_jpeg(xmp=True, iptc=True))
    card = tmp_path / "card.png"

    result = _run("inspect", str(source), "--json", "--card", str(card))
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout[: result.stdout.index("\n}") + 2])
    assert payload["format"] == "JPEG"
    assert payload["score"] == 100
    assert payload["grade"] == "F"
    assert payload["gps"].startswith("28.613889")
    keys = {finding["key"] for finding in payload["findings"]}
    assert {"gps_coordinates", "camera_serial", "xmp_packet", "iptc_block"} <= keys
    assert card.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_cli_inspect_human_output(tmp_path):
    source = tmp_path / "photo.jpg"
    source.write_bytes(make_jpeg())
    result = _run("inspect", str(source))
    assert result.returncode == 0
    assert "JPEG" in result.stdout
    assert "identifiers found" in result.stdout
    assert "GPS coordinates" in result.stdout


def test_cli_clean_strips_metadata_and_verifies(tmp_path):
    source = tmp_path / "photo.jpg"
    source.write_bytes(make_jpeg(xmp=True, iptc=True))
    output = tmp_path / "cleaned.jpg"
    card = tmp_path / "card.png"

    result = _run("clean", str(source), "-o", str(output), "--mode", "strict", "--card", str(card))
    assert result.returncode == 0, result.stderr
    assert "verification passed" in result.stdout
    assert output.exists() and card.exists()

    report = inspect_bytes(output.read_bytes(), "cleaned.jpg")
    assert report.score == 0
    assert report.metadata_segments == []
    assert report.icc_bytes is None


def test_cli_reports_errors_with_exit_code(tmp_path):
    broken = tmp_path / "broken.jpg"
    broken.write_bytes(b"not an image")
    result = _run("inspect", str(broken))
    assert result.returncode == 2
    assert "error:" in result.stderr

    missing = _run("inspect", str(tmp_path / "missing.jpg"))
    assert missing.returncode == 2
    assert "cannot read" in missing.stderr


def _load_configure_module():
    import importlib.util

    path = ROOT / "scripts" / "configure_bot.py"
    spec = importlib.util.spec_from_file_location("configure_bot", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_configure_bot_commands_and_limits():
    import re

    module = _load_configure_module()
    en_names = [name for name, _ in module.PUBLIC_COMMANDS_EN]
    hi_names = [name for name, _ in module.PUBLIC_COMMANDS_HI]
    assert en_names == hi_names
    assert len(en_names) == 11
    assert "stats" not in en_names and "broadcast" not in en_names
    for name in en_names:
        assert re.fullmatch(r"[a-z0-9_]{1,32}", name)
    for _, description in module.PUBLIC_COMMANDS_EN + module.PUBLIC_COMMANDS_HI:
        assert 1 <= len(description) <= 256
    assert 0 < len(module.SHORT_DESCRIPTION_EN) <= 120
    assert 0 < len(module.SHORT_DESCRIPTION_HI) <= 120
    assert 0 < len(module.DESCRIPTION_EN) <= 512
    assert 0 < len(module.DESCRIPTION_HI) <= 512


def test_configure_bot_plan_payloads():
    module = _load_configure_module()
    payloads = module.plan_payloads()
    methods = [method for method, _ in payloads]
    assert methods == [
        "setMyCommands",
        "setMyCommands",
        "setMyDescription",
        "setMyDescription",
        "setMyShortDescription",
        "setMyShortDescription",
        "setChatMenuButton",
    ]
    assert "language_code" not in payloads[0][1]
    assert payloads[1][1]["language_code"] == "hi"
    assert payloads[3][1]["language_code"] == "hi"
    assert payloads[5][1]["language_code"] == "hi"
    assert payloads[6][1] == {"menu_button": {"type": "commands"}}


def test_configure_bot_dry_run_needs_no_network():
    script = ROOT / "scripts" / "configure_bot.py"
    result = subprocess.run(
        [sys.executable, str(script), "--dry-run", "--delete-webhook"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "setMyCommands" in result.stdout
    assert "deleteWebhook" in result.stdout
    assert "language_code" in result.stdout

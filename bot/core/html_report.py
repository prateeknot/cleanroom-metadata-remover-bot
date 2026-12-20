"""Self-contained dark HTML report embedded in batch archives."""

from __future__ import annotations

import html
from typing import Any

from bot.constants import BRAND, PRODUCT, VERSION
from bot.utils.formatting import human_size

_ICON_PATHS: dict[str, str] = {
    "shield": '<path d="M12 3l7 2.8v5.4c0 4.2-2.8 7.6-7 9.8-4.2-2.2-7-5.6-7-9.8V5.8L12 3z"/><path d="M8.5 12l2.4 2.4 4.6-4.8"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/><circle cx="12" cy="15.5" r="1.2" fill="currentColor"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.7 2.7 5.3-5.6"/>',
    "alert": '<path d="M12 3l9 16H3l9-16z"/><path d="M12 9v5"/><circle cx="12" cy="16.5" r="1" fill="currentColor"/>',
    "pin": '<path d="M12 21s6-5.3 6-10a6 6 0 10-12 0c0 4.7 6 10 6 10z"/><circle cx="12" cy="11" r="2.2"/>',
    "camera": '<rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M8 7l1.5-3h5L16 7"/><circle cx="12" cy="13.5" r="3.6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/>',
    "chip": '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    "file": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 16h4"/>',
    "palette": '<circle cx="12" cy="12" r="9"/><circle cx="9" cy="9" r="1" fill="currentColor"/><circle cx="14" cy="8" r="1" fill="currentColor"/><circle cx="16" cy="12.5" r="1" fill="currentColor"/><circle cx="12.5" cy="16" r="1" fill="currentColor"/>',
    "comment": '<path d="M4 5h16v11H9l-5 4V5z"/><path d="M8 9h8M8 12h5"/>',
    "image": '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8" cy="10" r="1.5"/><path d="M4 17l5-4 3.5 3 3-2.5L20 17"/>',
}

_CSS = """
:root{--bg:#070B12;--panel:#0C1524;--line:#1B2A41;--soft:#101C2F;--text:#F8FAFC;--muted:#94A3B8;--dim:#64748B;--faint:#4B5A70;--green:#34D399;--red:#F87171;--amber:#FBBF24;--blue:#60A5FA}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 500px at 85% -10%,rgba(13,148,136,.22),transparent 60%),radial-gradient(800px 500px at -10% 100%,rgba(76,29,149,.22),transparent 60%),linear-gradient(180deg,#060A11,#0B1526);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"DejaVu Sans",Arial,sans-serif;min-height:100vh;padding:40px 20px 28px}
.wrap{max-width:1080px;margin:0 auto}
.top{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:38px}
.brand{display:flex;align-items:center;gap:14px}
.logo{width:46px;height:46px;border-radius:14px;border:1px solid #1B5E52;background:#0A2420;display:grid;place-items:center;color:var(--green)}
.brand h1{margin:0;font-size:22px;letter-spacing:2.4px}
.brand p{margin:4px 0 0;font:10px/1.2 ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.7px;color:var(--dim)}
.pill{display:inline-flex;align-items:center;gap:8px;border:1px solid #1E293B;background:#0B1220;border-radius:999px;padding:9px 15px;font:10px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.4px;color:var(--muted);white-space:nowrap}
.hero h2{margin:0 0 8px;font-size:32px;letter-spacing:-.4px}
.hero .meta{margin:0;font:12.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;color:var(--muted)}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:26px 0 18px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:18px;padding:18px 20px}
.tile .k{font:9.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.5px;color:var(--dim);text-transform:uppercase}
.tile .v{font-size:27px;font-weight:700;margin-top:8px;line-height:1.1}
.tile .s{font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;color:var(--muted);margin-top:6px}
.green{color:var(--green)}.red{color:var(--red)}.amber{color:var(--amber)}.blue{color:var(--blue)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:20px;padding:22px 24px;margin-top:16px}
.panel h3{margin:0;font:10.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.8px;color:var(--dim);font-weight:600;text-transform:uppercase}
.panel-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}
.count{font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;background:#14233A;color:#CBD5E1;border-radius:999px;padding:4px 11px}
.table-scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;min-width:720px}
th{font:9.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.3px;color:var(--dim);text-align:left;padding:0 10px 10px;font-weight:500;text-transform:uppercase}
td{padding:13px 10px;border-top:1px solid #16243A;font-size:13.5px;vertical-align:top}
td.mono,th.mono{font-family:ui-monospace,"DejaVu Sans Mono",Consolas,monospace;font-size:12px}
.fname{display:flex;gap:11px;align-items:flex-start}
.fname .ic{color:var(--muted);flex:0 0 auto;margin-top:1px}
.fname b{display:block;font-weight:600;word-break:break-all}
.fname span{display:block;color:var(--dim);font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;margin-top:3px}
.badge{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:4px 10px;font:10px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:.6px;white-space:nowrap}
.badge.ok{color:var(--green);background:rgba(52,211,153,.1);border:1px solid rgba(52,211,153,.3)}
.badge.bad{color:var(--red);background:rgba(248,113,113,.1);border:1px solid rgba(248,113,113,.3)}
details{margin-top:4px}
summary{cursor:pointer;color:var(--muted);font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;list-style:none}
summary::-webkit-details-marker{display:none}
summary:before{content:"+ ";color:var(--green)}
details[open] summary:before{content:"- "}
.finds{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px;margin-top:10px}
.find{display:flex;gap:9px;align-items:flex-start;background:var(--soft);border:1px solid #16243A;border-radius:11px;padding:9px 11px}
.find .ic{flex:0 0 auto;margin-top:2px}
.find b{display:block;font-size:12px;font-weight:600}
.find span{display:block;color:var(--muted);font:10.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;margin-top:2px;word-break:break-word}
.top-list{display:flex;flex-wrap:wrap;gap:10px}
.top-item{display:flex;align-items:center;gap:10px;background:var(--soft);border:1px solid #16243A;border-radius:12px;padding:10px 14px}
.top-item b{font-size:13px;font-weight:600}
.top-item em{font-style:normal;font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;color:var(--muted)}
.top-item .n{font:11px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;color:var(--green)}
.empty{color:var(--muted);font:12px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;padding:8px 0}
footer{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;margin-top:26px;color:var(--faint);font:9.5px ui-monospace,"DejaVu Sans Mono",Consolas,monospace;letter-spacing:1.4px}
@media(max-width:760px){.stats{grid-template-columns:repeat(2,1fr)}.hero h2{font-size:26px}body{padding:26px 14px 22px}}
"""


def _svg(name: str, size: int = 18) -> str:
    body = _ICON_PATHS.get(name, _ICON_PATHS["layers"])
    return (
        f'<svg class="ic" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
        f'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
        f'aria-hidden="true">{body}</svg>'
    )


def _icon_for(item: dict[str, Any]) -> str:
    key = str(item.get("key", ""))
    category = str(item.get("category", ""))
    if key.startswith("gps"):
        return "pin"
    if key in ("camera", "lens", "camera_settings", "orientation"):
        return "camera"
    if key in ("camera_serial", "lens_serial", "image_unique_id", "host_computer"):
        return "chip"
    if key in ("timestamp", "png_time"):
        return "clock"
    if key == "icc_profile":
        return "palette"
    if key.startswith("jpeg_comment") or key == "user_comment":
        return "comment"
    if key == "embedded_thumbnail":
        return "image"
    return {
        "location": "pin",
        "device": "camera",
        "identity": "file",
        "timestamp": "clock",
        "software": "layers",
        "embedded": "layers",
        "other": "layers",
        "color": "palette",
    }.get(category, "layers")


def _score_class(score: int) -> str:
    if score == 0:
        return "green"
    if score < 45:
        return "amber"
    return "red"


def render_batch_html(manifest: dict[str, Any]) -> str:
    """Render the batch manifest as a self-contained HTML document."""
    summary = manifest.get("summary", {})
    files = manifest.get("files", [])
    top = manifest.get("top_findings", [])
    mode = str(manifest.get("mode", "standard")).upper()
    archive = html.escape(str(manifest.get("archive", "batch")))
    generated = html.escape(str(manifest.get("generated_at", "")))
    score_before = int(summary.get("score_before", 0))
    score_after = int(summary.get("score_after", 0))

    rows: list[str] = []
    for item in files:
        source = html.escape(str(item.get("source", "file")))
        ok = bool(item.get("ok"))
        removed = item.get("removed", []) or []
        if ok:
            dims = f"{item.get('width', 0)} × {item.get('height', 0)}"
            sub = f"{item.get('format', '')}  ·  {dims}  ·  {human_size(item.get('size_before', 0))} → {human_size(item.get('size_after', 0))}"
            status = f'<span class="badge ok">{_svg("check", 12)}VERIFIED</span>'
            findings_html = ""
            if removed:
                cards = "".join(
                    f'<div class="find">{_svg(_icon_for(f), 15)}<div><b>{html.escape(str(f.get("label", "")))}</b>'
                    f'<span>{html.escape(str(f.get("value", "")))}</span></div></div>'
                    for f in removed
                )
                findings_html = (
                    f"<details><summary>{len(removed)} identifiers removed</summary>"
                    f'<div class="finds">{cards}</div></details>'
                )
            else:
                findings_html = '<div class="empty" style="margin-top:6px">already clean — returned untouched</div>'
            rows.append(
                "<tr>"
                f'<td><div class="fname">{_svg("file", 17)}<div><b>{source}</b><span>{html.escape(sub)}</span></div></div>{findings_html}</td>'
                f'<td class="mono">{human_size(item.get("size_before", 0))}</td>'
                f'<td class="mono"><span class="{_score_class(int(item.get("score_before", 0)))}">{int(item.get("score_before", 0)):02d}</span>'
                f' → <span class="green">{int(item.get("score_after", 0)):02d}</span></td>'
                f'<td class="mono">{int(item.get("removed_count", 0))}</td>'
                f"<td>{status}</td>"
                "</tr>"
            )
        else:
            error = html.escape(str(item.get("error", "failed")))
            rows.append(
                "<tr>"
                f'<td><div class="fname">{_svg("alert", 17)}<div><b>{source}</b><span>skipped · {error}</span></div></div></td>'
                f'<td class="mono">{human_size(item.get("size_before", 0))}</td>'
                '<td class="mono">—</td><td class="mono">—</td>'
                f'<td><span class="badge bad">{_svg("alert", 12)}SKIPPED</span></td>'
                "</tr>"
            )

    if top:
        top_html = '<div class="top-list">' + "".join(
            f'<div class="top-item">{_svg(_icon_for(f), 16)}<div><b>{html.escape(str(f.get("label", "")))}</b> '
            f'<em>{html.escape(str(f.get("value", "")))}</em></div>'
            f'<span class="n">×{int(f.get("count", 1))}</span></div>'
            for f in top
        ) + "</div>"
    else:
        top_html = '<div class="empty">No identifiers were found in this batch.</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>{BRAND} · Batch Privacy Report</title>
<style>{_CSS}</style>
</head>
<body>
<main class="wrap">
  <header class="top">
    <div class="brand">
      <span class="logo">{_svg("shield", 24)}</span>
      <div><h1>{BRAND}</h1><p>{html.escape(PRODUCT.upper())} / BATCH PRIVACY REPORT</p></div>
    </div>
    <span class="pill">{_svg("lock", 14)} ZERO RETENTION</span>
  </header>

  <section class="hero">
    <h2>Batch privacy report</h2>
    <p class="meta">{archive} · {generated} · {mode} MODE</p>
  </section>

  <section class="stats">
    <div class="tile"><div class="k">Images cleaned</div><div class="v green">{int(summary.get("cleaned", 0))}</div><div class="s">{int(summary.get("failed", 0))} skipped</div></div>
    <div class="tile"><div class="k">Identifiers removed</div><div class="v">{int(summary.get("removed_identifiers", 0))}</div><div class="s">across all files</div></div>
    <div class="tile"><div class="k">Exposure score</div><div class="v"><span class="{_score_class(score_before)}">{score_before:02d}</span> → <span class="green">{score_after:02d}</span></div><div class="s">before → after</div></div>
    <div class="tile"><div class="k">Size</div><div class="v" style="font-size:21px">{human_size(summary.get("bytes_before", 0))} → {human_size(summary.get("bytes_after", 0))}</div><div class="s">re-encoded cleanly</div></div>
  </section>

  <section class="panel">
    <div class="panel-head"><h3>Files</h3><span class="count">{len(files):02d}</span></div>
    <div class="table-scroll">
      <table>
        <thead><tr><th>File</th><th>Original</th><th>Score</th><th>Removed</th><th>Status</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </div>
  </section>

  <section class="panel">
    <div class="panel-head"><h3>Top identifiers removed</h3><span class="count">{len(top):02d}</span></div>
    {top_html}
  </section>

  <footer>
    <span>PROCESSED IN MEMORY · NOTHING STORED · {BRAND} {VERSION}</span>
    <span>01 / PRIVACY SERIES</span>
  </footer>
</main>
</body>
</html>
"""

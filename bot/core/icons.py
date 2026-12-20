"""Hand-drawn vector icons for the report card (Pillow primitives only).

Every icon lives in a 100×100 design box and is scaled to the requested square.
No emoji, no external assets, no network fonts — just geometry.
"""

from __future__ import annotations

from PIL import ImageDraw

Point = tuple[float, float]


def _scale(x: float, y: float, size: float):
    def sx(v: float) -> float:
        return x + v * size / 100.0

    def sy(v: float) -> float:
        return y + v * size / 100.0

    return sx, sy


def _stroke(draw: ImageDraw.ImageDraw, pts: list[Point], color: str, width: int, closed: bool = False) -> None:
    points = list(pts)
    if closed:
        points.append(points[0])
    draw.line(points, fill=color, width=max(1, width), joint="curve")
    radius = max(1, width) / 2.0
    for px, py in (points[0], points[-1]):
        draw.ellipse([px - radius, py - radius, px + radius, py + radius], fill=color)


def _circle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: str, width: int) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=max(1, width))


def _dot(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, color: str) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)


def _icon_shield(draw, x, y, size, color, width, *, check: bool = True):
    sx, sy = _scale(x, y, size)
    pts = [(50, 8), (83, 20), (83, 46), (77, 64), (64, 80), (50, 92), (36, 80), (23, 64), (17, 46), (17, 20)]
    _stroke(draw, [(sx(px), sy(py)) for px, py in pts], color, width, closed=True)
    if check:
        _stroke(draw, [(sx(34), sy(49)), (sx(46), sy(61)), (sx(67), sy(37))], color, width)


def _icon_pin(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.ellipse([sx(26), sy(8), sx(74), sy(56)], outline=color, width=max(1, width))
    _dot(draw, sx(50), sy(32), size * 0.075, color)
    _stroke(draw, [(sx(30), sy(47)), (sx(50), sy(92)), (sx(70), sy(47))], color, width)


def _icon_camera(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.rounded_rectangle(
        [sx(11), sy(30), sx(89), sy(83)], radius=size * 0.09, outline=color, width=max(1, width)
    )
    _stroke(draw, [(sx(33), sy(30)), (sx(39), sy(18)), (sx(61), sy(18)), (sx(67), sy(30))], color, width)
    _circle(draw, sx(50), sy(57), size * 0.17, color, width)
    _dot(draw, sx(75), sy(42), size * 0.032, color)


def _icon_clock(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    _circle(draw, sx(50), sy(50), size * 0.37, color, width)
    _stroke(draw, [(sx(50), sy(50)), (sx(50), sy(26))], color, width)
    _stroke(draw, [(sx(50), sy(50)), (sx(67), sy(60))], color, width)
    _dot(draw, sx(50), sy(50), size * 0.035, color)


def _icon_chip(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.rounded_rectangle(
        [sx(25), sy(25), sx(75), sy(75)], radius=size * 0.08, outline=color, width=max(1, width)
    )
    draw.rounded_rectangle(
        [sx(40), sy(40), sx(60), sy(60)], radius=size * 0.03, outline=color, width=max(1, width)
    )
    for pos in (36, 50, 64):
        _stroke(draw, [(sx(pos), sy(10)), (sx(pos), sy(25))], color, width)
        _stroke(draw, [(sx(pos), sy(75)), (sx(pos), sy(90))], color, width)
        _stroke(draw, [(sx(10), sy(pos)), (sx(25), sy(pos))], color, width)
        _stroke(draw, [(sx(75), sy(pos)), (sx(90), sy(pos))], color, width)


def _icon_file(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    outline = [(26, 10), (60, 10), (78, 28), (78, 90), (26, 90)]
    _stroke(draw, [(sx(px), sy(py)) for px, py in outline], color, width, closed=True)
    _stroke(draw, [(sx(60), sy(10)), (sx(60), sy(28)), (sx(78), sy(28))], color, width)
    _stroke(draw, [(sx(38), sy(48)), (sx(66), sy(48))], color, width)
    _stroke(draw, [(sx(38), sy(62)), (sx(60), sy(62))], color, width)
    _stroke(draw, [(sx(38), sy(76)), (sx(54), sy(76))], color, width)


def _icon_comment(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.rounded_rectangle(
        [sx(12), sy(16), sx(88), sy(68)], radius=size * 0.12, outline=color, width=max(1, width)
    )
    _stroke(draw, [(sx(30), sy(68)), (sx(30), sy(89)), (sx(51), sy(68))], color, width)
    _stroke(draw, [(sx(28), sy(35)), (sx(72), sy(35))], color, width)
    _stroke(draw, [(sx(28), sy(49)), (sx(58), sy(49))], color, width)


def _icon_palette(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.ellipse([sx(12), sy(14), sx(88), sy(88)], outline=color, width=max(1, width))
    for cx, cy in ((35, 37), (55, 27), (71, 44), (62, 66)):
        _dot(draw, sx(cx), sy(cy), size * 0.062, color)


def _icon_layers(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    top = [(50, 12), (84, 33), (50, 54), (16, 33)]
    _stroke(draw, [(sx(px), sy(py)) for px, py in top], color, width, closed=True)
    _stroke(draw, [(sx(16), sy(50)), (sx(50), sy(71)), (sx(84), sy(50))], color, width)
    _stroke(draw, [(sx(16), sy(67)), (sx(50), sy(88)), (sx(84), sy(67))], color, width)


def _icon_lock(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.rounded_rectangle(
        [sx(25), sy(44), sx(75), sy(88)], radius=size * 0.08, outline=color, width=max(1, width)
    )
    draw.arc([sx(31), sy(14), sx(69), sy(62)], start=180, end=360, fill=color, width=max(1, width))
    _stroke(draw, [(sx(31), sy(38)), (sx(31), sy(46))], color, width)
    _stroke(draw, [(sx(69), sy(38)), (sx(69), sy(46))], color, width)
    _dot(draw, sx(50), sy(61), size * 0.052, color)
    _stroke(draw, [(sx(50), sy(64)), (sx(50), sy(75))], color, width)


def _icon_check(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    _circle(draw, sx(50), sy(50), size * 0.38, color, width)
    _stroke(draw, [(sx(32), sy(51)), (sx(45), sy(64)), (sx(69), sy(36))], color, width)


def _icon_alert(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    pts = [(50, 10), (91, 85), (9, 85)]
    _stroke(draw, [(sx(px), sy(py)) for px, py in pts], color, width, closed=True)
    _stroke(draw, [(sx(50), sy(36)), (sx(50), sy(60))], color, width)
    _dot(draw, sx(50), sy(72), size * 0.038, color)


def _icon_arrow(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    _stroke(draw, [(sx(10), sy(50)), (sx(88), sy(50))], color, width)
    _stroke(draw, [(sx(66), sy(28)), (sx(88), sy(50)), (sx(66), sy(72))], color, width)


def _icon_image(draw, x, y, size, color, width, **_):
    sx, sy = _scale(x, y, size)
    draw.rounded_rectangle(
        [sx(10), sy(18), sx(90), sy(82)], radius=size * 0.1, outline=color, width=max(1, width)
    )
    _dot(draw, sx(34), sy(38), size * 0.06, color)
    _stroke(draw, [(sx(14), sy(70)), (sx(38), sy(48)), (sx(54), sy(62)), (sx(68), sy(50)), (sx(86), sy(68))], color, width)


_ICONS = {
    "shield": _icon_shield,
    "shield_check": _icon_shield,
    "pin": _icon_pin,
    "camera": _icon_camera,
    "clock": _icon_clock,
    "chip": _icon_chip,
    "file": _icon_file,
    "comment": _icon_comment,
    "palette": _icon_palette,
    "layers": _icon_layers,
    "lock": _icon_lock,
    "check": _icon_check,
    "alert": _icon_alert,
    "arrow": _icon_arrow,
    "image": _icon_image,
}


def draw_icon(
    draw: ImageDraw.ImageDraw,
    name: str,
    x: float,
    y: float,
    size: float,
    color: str,
    width: int,
) -> None:
    """Draw an icon by name inside the square (x, y, size)."""
    _ICONS.get(name, _icon_layers)(draw, x, y, size, color, width)

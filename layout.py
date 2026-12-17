"""Draws the engineering store layout as SVG and highlights item locations.

Layout follows the store drawing: Side Racks 1-6 around the walls, main racks in
three columns (1/2/3, 4/5/6, 7/8/9), each main rack with an A side and a B side.
To change the floor plan for the real store, edit the coordinates below.
"""

from __future__ import annotations

import re
from collections import defaultdict
from html import escape

WALL = "#1534d6"
LABEL = "#1f3fbf"
RACK_STROKE = "#3a3a3a"
SIDE_RACK = "#f0a04b"
HIGHLIGHT = "#ffb000"
HIGHLIGHT_STROKE = "#d62828"

VIEW_W, VIEW_H = 1100, 640
RACK_W, RACK_H = 220, 90

# Main racks: number -> (x, y) of the top-left corner.
MAIN_RACKS = {
    1: (130, 110), 2: (130, 250), 3: (130, 390),
    4: (470, 110), 5: (470, 250), 6: (470, 390),
    7: (810, 110), 8: (810, 250), 9: (810, 390),
}

# Side racks: number -> (x, y, w, h, bays, vertical)
SIDE_RACKS = {
    1: (22, 80, 40, 530, 5, True),
    2: (75, 18, 195, 42, 3, False),
    3: (330, 18, 195, 42, 3, False),
    4: (600, 18, 195, 42, 3, False),
    5: (860, 18, 180, 42, 3, False),
    6: (1048, 70, 40, 200, 2, True),
}
PILLARS = [(283, 18, 34, 34), (548, 18, 34, 34), (812, 18, 34, 34)]
OIL_ROOM = (810, 525, 220, 90)


def _parse_rack(rack: str) -> tuple[str, int | None]:
    m = re.match(r"\s*(side\s*rack|rack)\s*-?\s*0*(\d+)", rack, re.I)
    if m:
        return ("side" if "side" in m.group(1).lower() else "main", int(m.group(2)))
    if "oil" in rack.lower():
        return ("oil", None)
    return ("unknown", None)


def _bin_label(bins: list[str]) -> str:
    bins = list(dict.fromkeys(b for b in bins if b))
    if not bins:
        return ""
    prefix = "Bin " if len(bins) == 1 else "Bins "
    text = ", ".join(bins)
    if len(text) > 22:
        text = ", ".join(bins[:4]) + "…"
    return prefix + text if bins[0][0].isdigit() else text


def _crossed_bays(x, y, w, h, bays, vertical, hl):
    out = []
    fill = HIGHLIGHT if hl else "#fff7ee"
    stroke = HIGHLIGHT_STROKE if hl else SIDE_RACK
    sw = 3 if hl else 1.5
    for i in range(bays):
        if vertical:
            bh = h / bays
            bx, by, bw, bbh = x, y + i * bh, w, bh
        else:
            bw = w / bays
            bx, by, bbh = x + i * bw, y, h
        out.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bbh:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
        out.append(
            f'<path d="M{bx:.1f},{by:.1f} L{bx + bw:.1f},{by + bbh:.1f} M{bx + bw:.1f},{by:.1f} '
            f'L{bx:.1f},{by + bbh:.1f}" stroke="{SIDE_RACK}" stroke-dasharray="5 3" stroke-width="1"/>'
        )
    return out


def _tag(cx, cy, text):
    """Red callout pill centred on (cx, cy)."""
    w = 12 + 7.2 * len(text)
    return (
        f'<rect x="{cx - w / 2:.1f}" y="{cy - 12:.1f}" width="{w:.1f}" height="24" rx="12" '
        f'fill="{HIGHLIGHT_STROKE}"/>'
        f'<text x="{cx:.1f}" y="{cy + 5:.1f}" font-size="13" font-weight="700" fill="#fff" '
        f'text-anchor="middle">{escape(text)}</text>'
    )


def render_layout(locations: list[dict]) -> str:
    """locations: dicts with keys rack, side, bin. Returns an SVG string."""
    # Group bins by (kind, number, side)
    main_hl: dict[tuple[int, str], list[str]] = defaultdict(list)
    side_hl: dict[int, list[str]] = defaultdict(list)
    oil_hl: list[str] = []
    for loc in locations:
        kind, num = _parse_rack(loc.get("rack", ""))
        bin_ = str(loc.get("bin", "")).strip()
        side = str(loc.get("side", "")).strip().upper() or "A"
        if kind == "main" and num in MAIN_RACKS:
            main_hl[(num, side)].append(bin_)
        elif kind == "side" and num in SIDE_RACKS:
            side_hl[num].append(bin_)
        elif kind == "oil":
            oil_hl.append(bin_)

    s: list[str] = [
        f'<svg viewBox="0 0 {VIEW_W} {VIEW_H}" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Arial, Helvetica, sans-serif" style="width:100%;height:auto;display:block">',
        f'<rect x="0" y="0" width="{VIEW_W}" height="{VIEW_H}" fill="#ffffff"/>',
        # walls: thick on left and top like the drawing
        f'<rect x="6" y="6" width="{VIEW_W - 12}" height="{VIEW_H - 12}" fill="none" stroke="#c9d1f5" stroke-width="2"/>',
        f'<rect x="0" y="0" width="14" height="{VIEW_H}" fill="{WALL}"/>',
        f'<rect x="0" y="0" width="{VIEW_W}" height="12" fill="{WALL}"/>',
    ]
    for px, py, pw, ph in PILLARS:
        s.append(f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" fill="{WALL}" stroke="#b00" stroke-width="1"/>')

    tags: list[str] = []

    # Side racks
    for num, (x, y, w, h, bays, vertical) in SIDE_RACKS.items():
        hl = num in side_hl
        s += _crossed_bays(x, y, w, h, bays, vertical, hl)
        color = HIGHLIGHT_STROKE if hl else LABEL
        weight = "700" if hl else "400"
        if vertical:
            tx = x + w + 18 if num == 1 else x - 8
            ty = y + h / 2
            s.append(
                f'<text x="{tx}" y="{ty}" font-size="17" fill="{color}" font-weight="{weight}" '
                f'text-anchor="middle" transform="rotate(90 {tx} {ty})">SIDE RACK {num}</text>'
            )
        else:
            s.append(
                f'<text x="{x + w / 2}" y="{y + h + 22}" font-size="17" fill="{color}" '
                f'font-weight="{weight}" text-anchor="middle">SIDE RACK {num}</text>'
            )
        if hl:
            label = _bin_label(side_hl[num])
            if vertical:
                tags.append(_tag(x + w + 70, y + 30, label))
            else:
                tags.append(_tag(x + w / 2, y + h + 46, label))

    # Main racks
    for num, (x, y) in MAIN_RACKS.items():
        half = RACK_H / 2
        any_hl = (num, "A") in main_hl or (num, "B") in main_hl
        for i, side in enumerate(("A", "B")):
            sy = y + i * half
            hl = (num, side) in main_hl
            fill = HIGHLIGHT if hl else ("#fbfbfb" if any_hl else "#ffffff")
            s.append(f'<rect x="{x}" y="{sy}" width="{RACK_W}" height="{half}" fill="{fill}" stroke="none"/>')
            # dashed shelf line
            s.append(
                f'<line x1="{x}" y1="{sy + half / 2}" x2="{x + RACK_W}" y2="{sy + half / 2}" '
                f'stroke="#888" stroke-dasharray="4 3" stroke-width="1"/>'
            )
            s.append(
                f'<text x="{x + RACK_W * 0.375}" y="{sy + half / 2 + 6}" font-size="15" '
                f'fill="{HIGHLIGHT_STROKE if hl else LABEL}" font-weight="{700 if hl else 400}" '
                f'text-anchor="middle">{side}-SIDE</text>'
            )
        # outline, column dividers, double line between sides
        for c in range(1, 4):
            cx = x + c * RACK_W / 4
            s.append(f'<line x1="{cx}" y1="{y}" x2="{cx}" y2="{y + RACK_H}" stroke="{RACK_STROKE}" stroke-width="1.5"/>')
        s.append(f'<line x1="{x}" y1="{y + half - 2}" x2="{x + RACK_W}" y2="{y + half - 2}" stroke="{RACK_STROKE}" stroke-width="1.5"/>')
        s.append(f'<line x1="{x}" y1="{y + half + 2}" x2="{x + RACK_W}" y2="{y + half + 2}" stroke="{RACK_STROKE}" stroke-width="1.5"/>')
        s.append(
            f'<rect x="{x}" y="{y}" width="{RACK_W}" height="{RACK_H}" fill="none" '
            f'stroke="{HIGHLIGHT_STROKE if any_hl else RACK_STROKE}" stroke-width="{3 if any_hl else 2}"/>'
        )
        lx, ly = x - 16, y + RACK_H / 2
        s.append(
            f'<text x="{lx}" y="{ly}" font-size="17" fill="{HIGHLIGHT_STROKE if any_hl else LABEL}" '
            f'font-weight="{700 if any_hl else 400}" text-anchor="middle" '
            f'transform="rotate(90 {lx} {ly})">RACK {num}</text>'
        )
        for side in ("A", "B"):
            if (num, side) in main_hl:
                # A side: tag just above the rack, B side: just below it
                ty = y - 16 if side == "A" else y + RACK_H + 18
                tags.append(_tag(x + RACK_W / 2, ty, _bin_label(main_hl[(num, side)])))

    # Oil room
    ox, oy, ow, oh = OIL_ROOM
    hl = bool(oil_hl)
    s.append(
        f'<rect x="{ox}" y="{oy}" width="{ow}" height="{oh}" rx="4" '
        f'fill="{HIGHLIGHT if hl else "#eef1fb"}" stroke="{HIGHLIGHT_STROKE if hl else LABEL}" '
        f'stroke-width="{3 if hl else 1.5}" stroke-dasharray="{"" if hl else "6 4"}"/>'
    )
    s.append(
        f'<text x="{ox + ow / 2}" y="{oy + oh / 2 - (8 if hl else -6)}" font-size="18" '
        f'fill="{HIGHLIGHT_STROKE if hl else LABEL}" font-weight="{700 if hl else 400}" '
        f'text-anchor="middle">OIL ROOM</text>'
    )
    if hl:
        tags.append(_tag(ox + ow / 2, oy + oh / 2 + 20, _bin_label(oil_hl)))

    s += tags  # draw callouts last so they sit on top
    s.append("</svg>")
    return "".join(s)


def layout_html(locations: list[dict]) -> str:
    """SVG wrapped in a white card so it reads the same in light and dark theme."""
    return (
        '<div style="background:#fff;border:1px solid #d0d5e2;border-radius:10px;padding:8px;">'
        + render_layout(locations)
        + "</div>"
    )

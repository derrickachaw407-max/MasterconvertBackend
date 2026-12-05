"""Academic-Home 7.0: the figures of a results chapter, drawn here (no chart library: Pillow only).

The owner's reference document (28 Nov 2026) shows each table again as a figure: a panel of small charts, one for each
question of the table, in a calm serif: a donut with its main figure in the middle for a question with two to four
answers, upright bars for ordered groups, ranked bars for long lists and for questions where several answers could be
ticked, and one bar split to 100% for each of several yes/no questions. "Keep the charts colored."

figure_png(table) -> PNG bytes (or None when there is nothing to draw).

Colours: one fixed order (teal, coral, amber, violet, plum), checked for colour-blind separation and against white with
the data-visualisation checks (all pass; amber is light on white, so every chart writes its values beside its marks: a
figure is never read from colour alone). Yes is always teal, No coral, Not sure amber. A ranked list is one hue from
dark (most) to light (least). A rating scale runs coral, grey, teal. Words are always in the ink colour, never in a
mark's colour.
"""
import io
import math
import os
import re

from PIL import Image, ImageDraw, ImageFont

SS = 2                       # everything is drawn twice as large and brought down: smooth edges
W_OUT = 1500                 # the figure's width in the file (6.25 in at 240 dots an inch)
U = SS * 1.32                # one unit of the drawing: at 6.25 inches wide a label of "22" is printed at about 9 points
INK = (31, 44, 71)           # navy
MUTED = (107, 118, 138)
RULE = (226, 166, 59)        # the short amber line under a chart's title
GRID = (222, 226, 232)
WHITE = (255, 255, 255)
CAT = [(0, 144, 154), (217, 100, 79), (226, 166, 59), (103, 96, 194), (180, 83, 138)]   # teal, coral, amber, violet, plum
NEUTRAL = (150, 159, 176)
YES, NO, UNSURE = CAT[0], CAT[1], CAT[2]
RAMP_DARK, RAMP_LIGHT = (10, 92, 100), (190, 222, 222)                                  # ranked bars: most -> least
DIVERGE = [(190, 76, 58), (235, 165, 149), (201, 206, 214), (120, 194, 199), (0, 144, 154)]
_YES_WORDS = {"yes": YES, "no": NO, "not sure": UNSURE, "don't know": UNSURE, "dont know": UNSURE, "do not know": UNSURE, "maybe": UNSURE, "unsure": UNSURE}
_ANSWER_ROLE = {"yes": "yes", "no": "no", "not sure": "unsure", "don't know": "unsure", "dont know": "unsure", "do not know": "unsure", "maybe": "unsure", "unsure": "unsure"}

# 8.0 (the owner, 5 Dec 2026 18:59): the person chooses the figures' colours. "colour": the set above; "mono": shades of one
# colour (teal), dark to light; "grey": greys only, for printing without colour. In every one a mark's value is written
# beside or on it, so nothing is read from colour alone (and each set keeps neighbouring marks clearly apart in lightness).
PALETTES = {
    "colour": {"cat": CAT, "yes": YES, "no": NO, "unsure": UNSURE, "ramp": (RAMP_DARK, RAMP_LIGHT), "diverge": DIVERGE, "rule": RULE, "bar": CAT[0]},
    "mono": {"cat": [(8, 78, 86), (64, 150, 158), (150, 203, 207), (30, 112, 120), (200, 229, 231)], "yes": (8, 78, 86), "no": (150, 203, 207),
             "unsure": (64, 150, 158), "ramp": ((8, 78, 86), (190, 224, 226)), "diverge": [(8, 78, 86), (64, 150, 158), (201, 206, 214), (150, 203, 207), (220, 238, 239)],
             "rule": (64, 150, 158), "bar": (8, 78, 86)},
    "grey": {"cat": [(38, 38, 38), (128, 128, 128), (196, 196, 196), (84, 84, 84), (228, 228, 228)], "yes": (38, 38, 38), "no": (196, 196, 196),
             "unsure": (128, 128, 128), "ramp": ((38, 38, 38), (205, 205, 205)), "diverge": [(30, 30, 30), (95, 95, 95), (150, 150, 150), (196, 196, 196), (232, 232, 232)],
             "rule": (110, 110, 110), "bar": (52, 52, 52)},
}
import threading as _threading
_PAL = _threading.local()


def _p():
    return getattr(_PAL, "v", None) or PALETTES["colour"]

_FONT_DIRS = ["/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/liberation2", "/usr/share/fonts/liberation",
              "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu"]
_FONT_FILES = {"r": ["LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"], "b": ["LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"],
               "i": ["LiberationSerif-Italic.ttf", "DejaVuSerif-Italic.ttf"]}
_fonts = {}


def _font(kind, px):
    key = (kind, int(round(px)))
    if key not in _fonts:
        f = None
        for name in _FONT_FILES[kind]:
            for d in _FONT_DIRS:
                p = os.path.join(d, name)
                if os.path.exists(p):
                    try:
                        f = ImageFont.truetype(p, int(round(px)))
                        break
                    except Exception:
                        f = None
            if f:
                break
        if f is None:
            try:
                f = ImageFont.load_default(size=int(px))
            except Exception:
                f = ImageFont.load_default()
        _fonts[key] = f
    return _fonts[key]


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "").replace("’", "'").strip()).lower()


def _tw(d, text, font):
    return d.textlength(text, font=font)


def _wrap(d, text, font, width, max_lines=3):
    words = str(text).split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if _tw(d, t, font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and _tw(d, last + "…", font) > width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    out = []
    for ln in lines:                                           # one word wider than the room: cut, with a mark
        while len(ln) > 1 and _tw(d, ln, font) > width:
            ln = ln[:-2] + "…"
        out.append(ln)
    return out


def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _lum(c):
    def f(u):
        u /= 255.0
        return u / 12.92 if u <= .04045 else ((u + .055) / 1.055) ** 2.4
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2])


def _on(c):
    """the colour of words written ON a mark: white or ink, whichever reads better"""
    return WHITE if (1.05) / (_lum(c) + .05) >= (_lum(c) + .05) / (_lum(INK) + .05) else INK


def _pct(p):
    try:
        import analysis70 as _A
        return ("%." + str(_A.dec()) + "f%%") % p
    except Exception:
        return "%.1f%%" % p


def _edge(c):
    """a very light mark (the palest grey or teal) gets a thin line round it, so it stands on white paper"""
    return (150, 156, 166) if _lum(c) > 0.62 else None


def _cat_colours(labels):
    keys = [_norm(x) for x in labels]
    P = _p()
    if all(k in _ANSWER_ROLE for k in keys):
        return [P[_ANSWER_ROLE[k]] for k in keys]
    return [P["cat"][i] if i < len(P["cat"]) else NEUTRAL for i in range(len(labels))]


# ---------------------------------------------------------------- which chart for which question
def chart_kind(g):
    """g: one question of a table (its rows are [label, n, %])."""
    rows = g["rows"]
    k = len(rows)
    if g.get("kind") == "multi":
        return "ranked"
    longest = max((len(str(r[0])) for r in rows), default=0)
    ordered = g.get("kind") in ("number", "likert") or (k >= 3 and all(re.search(r"\d", str(r[0])) for r in rows))
    if ordered and k <= 7 and longest <= 16:
        return "bars"
    if ordered:
        return "listed"                                        # in the answers' own order, lying down
    if k <= 4:
        return "donut"
    return "ranked"


def _title(d, x, y, text, width, size=30):
    """a chart's title: capitals, bold, with the short amber line under it. Returns the y below it."""
    f = _font("b", size * U)
    lines = _wrap(d, str(text).upper(), f, width, 3)
    lh = int(size * U * 1.22)
    for i, ln in enumerate(lines):
        d.text((x, y + i * lh), ln, font=f, fill=INK)
    y2 = y + len(lines) * lh + 8 * U
    d.rounded_rectangle([x, y2, x + 64 * U, y2 + 5 * U], radius=3 * U, fill=_p()["rule"])
    return y2 + 5 * U + 26 * U


def _legend(d, x, y, items, width, size=22, values=True, draw=True):
    """items: [(colour, label, value text or None)] side by side when they fit on one line, else one under another.
    Returns the y below it (with draw=False nothing is drawn: the height is y's change)."""
    f = _font("r", size * U)
    fb = _font("b", size * U)
    sw = 18 * U
    lh = int(size * U * 1.5)

    def vw(val):
        return _tw(d, "  " + val, fb) if (values and val) else 0
    total = sum(sw + 10 * U + _tw(d, lab, f) + vw(val) + 34 * U for _, lab, val in items)
    if total - 34 * U <= width:
        if draw:
            cx = x + (width - (total - 34 * U)) / 2
            for col, lab, val in items:
                d.rounded_rectangle([cx, y + lh / 2 - sw / 2, cx + sw, y + lh / 2 + sw / 2], radius=3 * U, fill=col)
                cx += sw + 10 * U
                d.text((cx, y + lh / 2), lab, font=f, fill=INK, anchor="lm")
                cx += _tw(d, lab, f)
                if values and val:
                    d.text((cx, y + lh / 2), "  " + val, font=fb, fill=INK, anchor="lm")
                    cx += vw(val)
                cx += 34 * U
        return y + lh
    wrapped = []
    for col, lab, val in items:
        room = width - sw - 10 * U - vw(val)
        wrapped.append(_wrap(d, lab, f, max(room, 120 * U), 2))
    widest = max(sw + 10 * U + max(_tw(d, ln, f) for ln in lines) + vw(val) for (_, _, val), lines in zip(items, wrapped))
    lx = x + max(0, (width - widest) / 2)
    for (col, lab, val), lines in zip(items, wrapped):
        if draw:
            d.rounded_rectangle([lx, y + lh / 2 - sw / 2, lx + sw, y + lh / 2 + sw / 2], radius=3 * U, fill=col)
            for i, ln in enumerate(lines):
                d.text((lx + sw + 10 * U, y + lh / 2 + i * lh * .82), ln, font=f, fill=INK, anchor="lm")
            if values and val:
                d.text((lx + sw + 10 * U + _tw(d, lines[0], f), y + lh / 2), "  " + val, font=fb, fill=INK, anchor="lm")
        y += lh + (len(lines) - 1) * int(lh * .82)
    return y


# ---------------------------------------------------------------- the charts (each returns the height it needs or draws)
def _donut(d, img, x, y, w, g, draw=True):
    rows = g["rows"]
    cols = _cat_colours([r[0] for r in rows])
    D = int(min(w * .62, 330 * U))
    top = max(rows, key=lambda r: r[1])
    items = [(c, str(r[0]), _pct(r[2])) for r, c in zip(rows, cols)]
    legend_h = _legend(d, 0, 0, items, w, draw=False) + 6 * U
    if not draw:
        return D + 34 * U + legend_h
    cx, cy = x + w / 2, y + D / 2
    box = [cx - D / 2, cy - D / 2, cx + D / 2, cy + D / 2]
    total = sum(r[1] for r in rows) or 1
    a = -90.0
    cuts = []
    for r, col in zip(rows, cols):
        b = a + 360.0 * r[1] / total
        if r[1] > 0:
            d.pieslice(box, a, b, fill=col, outline=_edge(col))
            cuts.append(a)
        a = b
    if len(cuts) > 1:                                          # a thin white line between slices
        for ang in cuts:
            rad = math.radians(ang)
            d.line([cx, cy, cx + (D / 2 + 2) * math.cos(rad), cy + (D / 2 + 2) * math.sin(rad)], fill=WHITE, width=int(round(4 * U)))
    hole = D * .62
    d.ellipse([cx - hole / 2, cy - hole / 2, cx + hole / 2, cy + hole / 2], fill=WHITE)
    fb = _font("b", 44 * U)
    fr = _font("r", 21 * U)
    lab = _wrap(d, str(top[0]), fr, hole * .78, 2)
    block = 44 * U + 8 * U + len(lab) * 25 * U
    ty = cy - block / 2
    d.text((cx, ty + 22 * U), _pct(top[2]), font=fb, fill=INK, anchor="mm")
    for i, ln in enumerate(lab):
        d.text((cx, ty + 44 * U + 8 * U + 12 * U + i * 25 * U), ln, font=fr, fill=MUTED, anchor="mm")
    _legend(d, x, y + D + 34 * U, items, w)
    return D + 34 * U + legend_h


def _bars(d, img, x, y, w, g, draw=True):
    rows = g["rows"]
    k = len(rows)
    H = 300 * U
    fl = _font("r", 21 * U)
    lab_w = (w - 20 * U) / k - 14 * U
    labs = [_wrap(d, str(r[0]), fl, max(lab_w, 60 * U), 3) for r in rows]
    lab_h = max(len(v) for v in labs) * 25 * U + 14 * U
    if not draw:
        return 44 * U + H + lab_h
    mx = max(r[2] for r in rows) or 1
    slot = (w - 20 * U) / k
    bw = min(slot * .62, 120 * U)
    base = y + 44 * U + H
    fb = _font("b", 23 * U)
    best = max(r[1] for r in rows)
    for i, r in enumerate(rows):
        h = max(2 * U, H * r[2] / mx)
        cx = x + 10 * U + slot * (i + .5)
        col = _p()["bar"] if r[1] == best else _mix(_p()["bar"], WHITE, .45)
        d.rounded_rectangle([cx - bw / 2, base - h, cx + bw / 2, base], radius=4 * U, fill=col, corners=(True, True, False, False))
        d.text((cx, base - h - 10 * U), _pct(r[2]), font=fb, fill=INK, anchor="ms")
        for j, ln in enumerate(labs[i]):
            d.text((cx, base + 14 * U + j * 25 * U), ln, font=fl, fill=INK, anchor="mt")
    d.line([x + 6 * U, base, x + w - 6 * U, base], fill=GRID, width=int(round(2 * U)))
    return 44 * U + H + lab_h


def _ranked(d, img, x, y, w, g, draw=True, ranked=True, note=None):
    rows = sorted(g["rows"], key=lambda r: -r[1]) if ranked else list(g["rows"])
    k = len(rows)
    fl = _font("r", 22 * U)
    fb = _font("b", 23 * U)
    lab_w = min(max(_tw(d, str(r[0]), fl) for r in rows), w * .40)
    labs = [_wrap(d, str(r[0]), fl, lab_w, 2) for r in rows]
    lab_w = max(_tw(d, ln, fl) for v in labs for ln in v)
    bar_h, gap = 40 * U, 22 * U
    note_h = 44 * U if note else 0
    total_h = k * bar_h + (k - 1) * gap + note_h
    if not draw:
        return total_h
    x0 = x + lab_w + 16 * U
    room = w - (lab_w + 16 * U) - _tw(d, "100.0%", fb) - 16 * U
    mx = max(r[2] for r in rows) or 1
    order = sorted(range(k), key=lambda i: -rows[i][1])
    rank = {i: n for n, i in enumerate(order)}
    for i, r in enumerate(rows):
        yy = y + i * (bar_h + gap)
        t = rank[i] / max(1, k - 1)
        col = _mix(_p()["ramp"][0], _p()["ramp"][1], t)
        bw = max(3 * U, room * r[2] / mx)
        d.rounded_rectangle([x0, yy, x0 + bw, yy + bar_h], radius=4 * U, fill=col, corners=(False, True, True, False))
        d.text((x0 + bw + 12 * U, yy + bar_h / 2), _pct(r[2]), font=fb, fill=INK, anchor="lm")
        n = len(labs[i])
        for j, ln in enumerate(labs[i]):
            d.text((x0 - 16 * U, yy + bar_h / 2 + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
    if note:
        d.text((x0 + room / 2, y + k * bar_h + (k - 1) * gap + 30 * U), note, font=_font("r", 19 * U), fill=MUTED, anchor="mm")
    return total_h


def _pie(d, img, x, y, w, g, draw=True):
    """8.0: a pie: each answer a slice of the whole, its share written on it where there is room and in the key below"""
    rows = g["rows"]
    cols = _cat_colours([r[0] for r in rows])
    D = int(min(w * .62, 330 * U))
    items = [(c, str(r[0]), _pct(r[2])) for r, c in zip(rows, cols)]
    legend_h = _legend(d, 0, 0, items, w, draw=False) + 6 * U
    if not draw:
        return D + 34 * U + legend_h
    cx, cy = x + w / 2, y + D / 2
    box = [cx - D / 2, cy - D / 2, cx + D / 2, cy + D / 2]
    total = sum(r[1] for r in rows) or 1
    a = -90.0
    cuts, mids = [], []
    for r, col in zip(rows, cols):
        b = a + 360.0 * r[1] / total
        if r[1] > 0:
            d.pieslice(box, a, b, fill=col, outline=_edge(col))
            cuts.append(a)
            mids.append(((a + b) / 2, b - a, r, col))
        a = b
    if len(cuts) > 1:
        for ang in cuts:
            rad = math.radians(ang)
            d.line([cx, cy, cx + (D / 2 + 2) * math.cos(rad), cy + (D / 2 + 2) * math.sin(rad)], fill=WHITE, width=int(round(4 * U)))
    fb = _font("b", 26 * U)
    for mid, span, r, col in mids:
        if span >= 28:
            rad = math.radians(mid)
            tx, ty = cx + D * .31 * math.cos(rad), cy + D * .31 * math.sin(rad)
            d.text((tx, ty), _pct(r[2]), font=fb, fill=_on(col), anchor="mm")
    _legend(d, x, y + D + 34 * U, items, w)
    return D + 34 * U + legend_h


def _line(d, img, x, y, w, g, draw=True):
    """8.0: a line through answers that have an order (ages, years, levels): each point with its share"""
    rows = g["rows"]
    k = len(rows)
    H = 280 * U
    fl = _font("r", 21 * U)
    lab_w = (w - 20 * U) / k - 14 * U
    labs = [_wrap(d, str(r[0]), fl, max(lab_w, 60 * U), 3) for r in rows]
    lab_h = max(len(v) for v in labs) * 25 * U + 14 * U
    if not draw:
        return 54 * U + H + lab_h
    mx = max(r[2] for r in rows) or 1
    slot = (w - 20 * U) / k
    base = y + 54 * U + H
    fb = _font("b", 23 * U)
    col = _p()["bar"]
    for q in (.25, .5, .75, 1.0):
        yy = base - H * q
        d.line([x + 6 * U, yy, x + w - 6 * U, yy], fill=GRID, width=int(round(1.5 * U)))
    pts = [(x + 10 * U + slot * (i + .5), base - H * r[2] / mx) for i, r in enumerate(rows)]
    if len(pts) > 1:
        d.line(pts, fill=col, width=int(round(5 * U)), joint="curve")
    for (px, py), r in zip(pts, rows):
        rr = 10 * U
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=col, outline=WHITE, width=int(round(3 * U)))
        d.text((px, py - 20 * U), _pct(r[2]), font=fb, fill=INK, anchor="ms")
    for i, r in enumerate(rows):
        cx = x + 10 * U + slot * (i + .5)
        for j, ln in enumerate(labs[i]):
            d.text((cx, base + 14 * U + j * 25 * U), ln, font=fl, fill=INK, anchor="mt")
    d.line([x + 6 * U, base, x + w - 6 * U, base], fill=(190, 196, 206), width=int(round(2 * U)))
    return 54 * U + H + lab_h


def _clustered(d, img, x, y, w, items, legend, colours, draw=True):
    """8.0: each item's answers as bars side by side (lying down), each with its share; the key below"""
    fl = _font("r", 22 * U)
    fb = _font("b", 20 * U)
    lab_w = min(max(_tw(d, str(it[0]), fl) for it in items), w * .34)
    labs = [_wrap(d, str(it[0]), fl, lab_w, 3) for it in items]
    lab_w = max(_tw(d, ln, fl) for v in labs for ln in v)
    m = max(1, len(legend))
    bh, inner, gap = 22 * U, 5 * U, 30 * U
    group_h = m * bh + (m - 1) * inner
    k = len(items)
    leg_items = [(c, lab, None) for c, lab in zip(colours, legend)]
    leg_h = _legend(d, 0, 0, leg_items, w, values=False, draw=False) + 30 * U
    total_h = k * group_h + (k - 1) * gap + leg_h
    if not draw:
        return total_h
    x0 = x + lab_w + 16 * U
    room = w - (lab_w + 16 * U) - _tw(d, "100.0%", fb) - 14 * U
    mx = max([max(sh) if sh else 0 for _, sh in items] + [1])
    for i, (lab, shares) in enumerate(items):
        yy = y + i * (group_h + gap)
        for j, sh in enumerate(shares):
            by = yy + j * (bh + inner)
            bw = max(2 * U, room * sh / mx)
            col = colours[j] if j < len(colours) else NEUTRAL
            d.rounded_rectangle([x0, by, x0 + bw, by + bh], radius=3 * U, fill=col, outline=_edge(col), corners=(False, True, True, False))
            d.text((x0 + bw + 10 * U, by + bh / 2), _pct(sh), font=fb, fill=INK, anchor="lm")
        n = len(labs[i])
        for j, ln in enumerate(labs[i]):
            d.text((x0 - 16 * U, yy + group_h / 2 + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
    _legend(d, x, y + k * group_h + (k - 1) * gap + 30 * U, leg_items, w, values=False)
    return total_h


def _stacked(d, img, x, y, w, items, legend, colours, draw=True):
    """items: [(label, [share of each legend entry in %])]: each a bar split to 100%."""
    fl = _font("r", 22 * U)
    fb = _font("b", 21 * U)
    lab_w = min(max(_tw(d, str(it[0]), fl) for it in items), w * .36)
    labs = [_wrap(d, str(it[0]), fl, lab_w, 3) for it in items]
    lab_w = max(_tw(d, ln, fl) for v in labs for ln in v)
    bar_h, gap = 56 * U, 26 * U
    k = len(items)
    leg_items = [(c, lab, None) for c, lab in zip(colours, legend)]
    leg_h = _legend(d, 0, 0, leg_items, w, values=False, draw=False) + 30 * U
    total_h = k * bar_h + (k - 1) * gap + leg_h
    if not draw:
        return total_h
    x0 = x + lab_w + 16 * U
    room = w - (lab_w + 16 * U) - 4 * U
    for i, (lab, shares) in enumerate(items):
        yy = y + i * (bar_h + gap)
        tot = sum(shares) or 1
        cx = x0
        live = [j for j, s in enumerate(shares) if s > 0]
        for j in live:
            seg = room * shares[j] / tot
            x1 = cx + seg
            d.rectangle([cx + (2 * U if j != live[0] else 0), yy, x1, yy + bar_h], fill=colours[j], outline=_edge(colours[j]))
            txt = _pct(shares[j])
            if seg >= _tw(d, txt, fb) + 14 * U:
                d.text((cx + seg / 2, yy + bar_h / 2), txt, font=fb, fill=_on(colours[j]), anchor="mm")
            cx = x1
        n = len(labs[i])
        for j, ln in enumerate(labs[i]):
            d.text((x0 - 16 * U, yy + bar_h / 2 + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
    _legend(d, x, y + k * bar_h + (k - 1) * gap + 30 * U, leg_items, w, values=False)
    return total_h


# ---------------------------------------------------------------- 8.0: a table of several questions in ONE chart
# The owner, 5 Dec 2026 19:50 and 19:53 ("A"): each table gets one figure that shows the whole table; the person may add
# more, up to three for a table, each a different kind. So a table of several questions (sex, age, level …) is no longer a
# panel of small charts: it is one chart, its answers under each question's name, on one scale (the share of respondents).
def _grouped_sizes(n_rows):
    if n_rows <= 14:
        return 34 * U, 14 * U
    if n_rows <= 24:
        return 28 * U, 10 * U
    return 22 * U, 8 * U


def _grouped(d, img, x, y, w, groups, draw=True):
    """bars lying down, each question's answers under its name, in the table's own order; the main answer of each question in
    full colour, the others lighter; every share written at the end of its bar."""
    fl = _font("r", 22 * U)
    fb = _font("b", 23 * U)
    fh = _font("b", 23 * U)
    fn = _font("r", 19 * U)
    rows_all = [r for g in groups for r in g["rows"]]
    bar_h, gap = _grouped_sizes(len(rows_all))
    lab_w = min(max(_tw(d, str(r[0]), fl) for r in rows_all), w * .38)
    labs = [[_wrap(d, str(r[0]), fl, lab_w, 4) for r in g["rows"]] for g in groups]
    if any(ln.endswith("…") for L in labs for v in L for ln in v):     # a long answer: a wider column for the words first
        lab_w = min(max(_tw(d, str(r[0]), fl) for r in rows_all), w * .46)
        labs = [[_wrap(d, str(r[0]), fl, lab_w, 4) for r in g["rows"]] for g in groups]
    lab_w = max(_tw(d, ln, fl) for L in labs for v in L for ln in v)
    heads = [_wrap(d, str(g["label"]), fh, w, 2) for g in groups]
    head_hs = [len(h) * 30 * U + 16 * U for h in heads]
    ggap = 28 * U
    note_h = 32 * U

    def row_h(v):
        return max(bar_h, len(v) * 24 * U + 4 * U)

    total = 0
    for g, L, hh in zip(groups, labs, head_hs):
        total += hh + sum(row_h(v) for v in L) + gap * (len(L) - 1) + (note_h if g.get("kind") == "multi" else 0)
    total += ggap * (len(groups) - 1)
    if not draw:
        return total
    x0 = x + lab_w + 16 * U
    room = w - (lab_w + 16 * U) - _tw(d, "100.0%", fb) - 16 * U
    mx = max(r[2] for r in rows_all) or 1
    yy = y
    for g, L, head, hh in zip(groups, labs, heads, head_hs):
        for j, ln in enumerate(head):
            d.text((x, yy + j * 30 * U), ln, font=fh, fill=INK, anchor="lt")
        d.line([x, yy + hh - 8 * U, x + w, yy + hh - 8 * U], fill=GRID, width=int(round(2 * U)))
        yy += hh
        best = max(r[1] for r in g["rows"])
        for r, v in zip(g["rows"], L):
            rh = row_h(v)
            cy = yy + rh / 2
            col = _p()["bar"] if r[1] == best else _mix(_p()["bar"], WHITE, .45)
            bw = max(3 * U, room * r[2] / mx)
            d.rounded_rectangle([x0, cy - bar_h / 2, x0 + bw, cy + bar_h / 2], radius=4 * U, fill=col, corners=(False, True, True, False))
            d.text((x0 + bw + 12 * U, cy), _pct(r[2]), font=fb, fill=INK, anchor="lm")
            n = len(v)
            for j, ln in enumerate(v):
                d.text((x0 - 16 * U, cy + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
            yy += rh + gap
        yy -= gap
        if g.get("kind") == "multi":
            d.text((x0, yy + note_h / 2 + 4 * U), "More than one answer could be given", font=fn, fill=MUTED, anchor="lm")
            yy += note_h
        yy += ggap
    return total


def _gcols_layout(d, w, groups):
    """upright bars grouped by question: (slot width, the answers' lines, the questions' lines) or None where they don't fit"""
    k = sum(len(g["rows"]) for g in groups)
    if k > 12:
        return None
    gapc = 36 * U
    slot = (w - 20 * U - gapc * (len(groups) - 1)) / k
    if slot < 64 * U:
        return None
    fl = _font("r", 20 * U)
    fh = _font("b", 21 * U)
    labs = []
    for g in groups:
        L = []
        for r in g["rows"]:
            v = _wrap(d, str(r[0]), fl, slot - 10 * U, 9)
            if len(v) > 3 or any(ln.endswith("…") for ln in v) and "…" not in str(r[0]):
                return None                                    # (every word of an answer whole, or no upright bars)
            L.append(v)
        labs.append(L)
    heads = []
    for g in groups:
        name = str(g["label"]) + (" (more than one answer could be given)" if g.get("kind") == "multi" else "")
        v = _wrap(d, name, fh, max(slot * len(g["rows"]) - 4 * U, 90 * U), 9)
        if len(v) > 4 or any(ln.endswith("…") for ln in v) and "…" not in name:
            return None
        heads.append(v)
    return slot, gapc, labs, heads


def _gcols_fit(groups):
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8), WHITE))
    return _gcols_layout(probe, W_OUT * SS - 2 * 36 * U, groups) is not None


def _gcols(d, img, x, y, w, groups, draw=True):
    lay = _gcols_layout(d, w, groups)
    if lay is None:
        return _grouped(d, img, x, y, w, groups, draw)
    slot, gapc, labs, heads = lay
    fl = _font("r", 20 * U)
    fb = _font("b", 22 * U)
    fh = _font("b", 21 * U)
    H = 280 * U
    lab_h = max(len(v) for L in labs for v in L) * 24 * U + 14 * U
    head_h = max(len(h) for h in heads) * 26 * U + 22 * U
    total = 44 * U + H + lab_h + head_h
    if not draw:
        return total
    mx = max(r[2] for g in groups for r in g["rows"]) or 1
    base = y + 44 * U + H
    cx0 = x + 10 * U
    for g, L, head in zip(groups, labs, heads):
        best = max(r[1] for r in g["rows"])
        gx0 = cx0
        for r, v in zip(g["rows"], L):
            cx = cx0 + slot / 2
            bw = min(slot * .66, 110 * U)
            h = max(2 * U, H * r[2] / mx)
            col = _p()["bar"] if r[1] == best else _mix(_p()["bar"], WHITE, .45)
            d.rounded_rectangle([cx - bw / 2, base - h, cx + bw / 2, base], radius=4 * U, fill=col, corners=(True, True, False, False))
            d.text((cx, base - h - 10 * U), _pct(r[2]), font=fb, fill=INK, anchor="ms")
            for j, ln in enumerate(v):
                d.text((cx, base + 12 * U + j * 24 * U), ln, font=fl, fill=INK, anchor="mt")
            cx0 += slot
        yb = base + lab_h + 4 * U
        d.line([gx0 + 8 * U, yb, cx0 - 8 * U, yb], fill=MUTED, width=int(round(2 * U)))
        for j, ln in enumerate(head):
            d.text(((gx0 + cx0) / 2, yb + 10 * U + j * 26 * U), ln, font=fh, fill=INK, anchor="mt")
        cx0 += gapc
    d.line([x + 6 * U, base, x + w - 6 * U, base], fill=GRID, width=int(round(2 * U)))
    return total


def _pies_fit(groups):
    """a pie (or a ring) for each question: only for up to three questions, each a whole of 100% in two to six answers"""
    return 1 <= len(groups) <= 3 and all(g.get("kind") != "multi" and 2 <= len(g["rows"]) <= 6 for g in groups)


# ---------------------------------------------------------------- a table's figure
def _ordered(g):
    rows = g["rows"]
    return g.get("kind") in ("number", "likert") or (len(rows) >= 3 and all(re.search(r"\d", str(r[0])) for r in rows))


def _kind(g, want):
    """the chart one question gets: the suggested one (chart_kind) unless the chosen kind fits it"""
    auto = chart_kind(g)
    k = len(g["rows"])
    if want in (None, "auto", "stacked", "clustered"):
        return auto
    if want in ("pie", "donut"):
        return want if (g.get("kind") != "multi" and 2 <= k <= 6) else auto
    if want == "line":
        return "line" if (_ordered(g) and k >= 3) else auto
    if want == "column":
        return "bars" if k <= 8 else auto
    if want == "bar":
        return "listed" if _ordered(g) else "ranked"
    return auto


def _yesno_set(table):
    groups = [g for g in table.get("groups") or [] if g["rows"]]
    yn = [g for g in groups if g["kind"] == "yesno"]
    return yn if (len(yn) >= 2 and len(yn) == len(groups)) else None


def _cells(table, want="auto"):
    """the charts of a table: [(title, kind, payload, wide)]. want: the kind chosen for this figure (8.0)."""
    out = []
    side = want in ("clustered", "bar", "column")
    if table["kind"] == "scale":
        pts = table["points"]
        cols = [_p()["diverge"][p - 1] for p in pts]
        items = [(r["label"], [c[1] for c in r["cells"]]) for r in table["rows"]]
        out.append((table.get("title"), "clustered" if side else "stacked", (items, table["heads"], cols), True))
        return out
    if table["kind"] == "cross":
        cols = _cat_colours(table["cols"])
        items = [(r, table["row_pct"][i]) for i, r in enumerate(table["rows"])]
        out.append((table.get("title"), "clustered" if side else "stacked", (items, [str(c) for c in table["cols"]], cols), True))
        return out
    groups = [g for g in table["groups"] if g["rows"]]
    yn = _yesno_set(table)
    if yn and (want not in ("pie", "donut") or len(yn) > 3):      # (a pie for each question: three at most, the owner's "less than four")
        legend = []
        for g in yn:
            for r in g["rows"]:
                if str(r[0]) not in legend:
                    legend.append(str(r[0]))
        legend.sort(key=lambda s: {"yes": 0, "no": 1}.get(_norm(s), 2))
        items = [(g["label"], [next((r[2] for r in g["rows"] if str(r[0]) == lab), 0.0) for lab in legend]) for g in yn]
        out.append((table.get("title"), "clustered" if side else "stacked", (items, legend, _cat_colours(legend)), True))
        return out
    if len(groups) >= 2 and not yn:
        # 8.0 (A): the whole table in one chart; a pie or ring for each question only where there are three at most
        if want in ("pie", "donut") and _pies_fit(groups):
            return [(g["label"], want, g, False) for g in groups]
        if want == "column" and _gcols_fit(groups):
            return [(table.get("title"), "gcols", groups, True)]
        return [(table.get("title"), "grouped", groups, True)]
    for g in groups:
        kind = _kind(g, want)
        wide = kind in ("ranked", "listed") and (len(g["rows"]) > 6 or max(len(str(r[0])) for r in g["rows"]) > 26)
        out.append((g["label"], kind, g, wide))
    return out


# the kinds a person can choose for a table's figures, each with how well it fits this table and why (8.0, his 17:52 rule:
# "guide users to choose right and the most suitable options and make them know why"). 8.0 (A, 5 Dec 19:53): every kind
# here shows the WHOLE table (in one chart, or a pie for each of up to three questions); a table may have up to three
# figures, each a different kind. Exactly one kind is "suggested": the one drawn when nothing is chosen.
NONE_WHY = "The table already gives every figure; some schools ask for a figure with each table."


def _one_kind(g):
    """the kind the suggested chart of a one-question table is, in the words of the choices"""
    return {"donut": "donut", "bars": "column"}.get(chart_kind(g), "bar")


def kinds_for(table):
    """[{"kind", "verdict" ("suggested" | "fit" | "limit" | "change"), "why"}] for this table's figures"""
    out = []
    groups = [g for g in table.get("groups") or [] if g["rows"]]
    yn = _yesno_set(table)
    if table["kind"] in ("scale", "cross") or yn:
        what = "statement" if table["kind"] == "scale" else ("group" if table["kind"] == "cross" else "question")
        out.append({"kind": "stacked", "verdict": "suggested", "why": "The whole table in one chart: each %s as one bar split by its answers, so they compare at a glance." % what})
        out.append({"kind": "clustered", "verdict": "fit", "why": "The whole table in one chart: each %s's answers side by side, easy to follow one answer across them. It takes more room." % what})
        if yn:
            for kind, name in (("donut", "ring"), ("pie", "pie")):
                if len(yn) <= 3:
                    out.append({"kind": kind, "verdict": "fit", "why": "A %s for each of its %d questions, side by side: each question's answers make a whole of 100%%." % (name, len(yn))})
                else:
                    out.append({"kind": kind, "verdict": "change", "why": "A %s for each of its %d questions would be too many to read. One chart shows the whole table." % (name, len(yn))})
        out.append({"kind": "none", "verdict": "fit", "why": NONE_WHY})
        return out
    if len(groups) >= 2:
        multi = any(g.get("kind") == "multi" for g in groups)
        out.append({"kind": "bar", "verdict": "suggested", "why": "The whole table in one chart: bars lying down under each question's name, on one scale."})
        if _gcols_fit(groups):
            out.append({"kind": "column", "verdict": "fit", "why": "The whole table in one chart: upright bars, grouped by question."})
        else:
            out.append({"kind": "column", "verdict": "change", "why": "Too many answers, or answers too long, to stand upright side by side. Bars lying down fit them."})
        for kind, name in (("donut", "ring"), ("pie", "pie")):
            if _pies_fit(groups):
                out.append({"kind": kind, "verdict": "fit", "why": "A %s for each of its %d questions, side by side: each question's answers make a whole of 100%%." % (name, len(groups))})
            elif multi:
                out.append({"kind": kind, "verdict": "change", "why": "Where more than one answer could be chosen, the parts don't add up to 100%."})
            elif len(groups) > 3:
                out.append({"kind": kind, "verdict": "change", "why": "A %s for each of its %d questions would be too many to read. One chart shows the whole table." % (name, len(groups))})
            else:
                out.append({"kind": kind, "verdict": "change", "why": "A question here has more than six answers, and thin slices are hard to read."})
        out.append({"kind": "line", "verdict": "change", "why": "A line follows one question's answers in their order; this table has %d questions." % len(groups)})
        out.append({"kind": "none", "verdict": "fit", "why": NONE_WHY})
        return out
    if not groups:
        return [{"kind": "none", "verdict": "suggested", "why": NONE_WHY}]
    g = groups[0]
    k = len(g["rows"])
    sug = _one_kind(g)
    multi = g.get("kind") == "multi"
    why = {
        "bar": "Bars lying down suit long answers and long lists: the longest bar is easy to find.",
        "column": ("Upright bars suit short lists and answers in order, such as ages or levels." if k <= 8 else None),
        "donut": None, "pie": None, "line": None}
    for kind, name in (("donut", "ring"), ("pie", "pie")):
        if multi:
            why[kind] = ("change", "More than one answer could be chosen, so the parts don't add up to 100%.")
        elif k > 6:
            why[kind] = ("change", "More than six answers make slices too thin to read.")
        elif k < 2:
            why[kind] = ("change", "A pie needs at least two answers.")
        else:
            why[kind] = ("fit", ("A ring with the main share written in the middle: the answers make a whole of 100%." if kind == "donut"
                                 else "Each answer a slice of the whole: the answers make a whole of 100%."))
    if why["column"] is None:
        why["column"] = ("change", "More than eight answers are too many to stand upright side by side. Bars lying down fit them.")
    else:
        why["column"] = ("fit", why["column"])
    why["bar"] = ("fit", why["bar"])
    why["line"] = (("fit", "The answers have an order, so a line shows how the share changes along them.") if (_ordered(g) and k >= 3 and not multi)
                   else ("change", "A line joins answers that have an order (ages, years, levels); these have none."))
    for kind in ("bar", "column", "donut", "pie", "line"):
        v, w_ = why[kind]
        out.append({"kind": kind, "verdict": "suggested" if kind == sug else v, "why": w_})
    out.append({"kind": "none", "verdict": "fit", "why": NONE_WHY})
    return out


def resolve(table, want):
    """the kind of chart a choice gives this table (a choice that doesn't fit it gives its suggested one): one of the
    kinds of kinds_for(), or None when nothing would be drawn"""
    if want == "none":
        return None
    try:
        cells = _cells(table, want or "auto")
    except Exception:
        return None
    if not cells:
        return None
    kinds = [c[1] for c in cells]
    if len(cells) > 1:                                         # a pie or a ring for each question
        return kinds[0] if len(set(kinds)) == 1 and kinds[0] in ("pie", "donut") else "bar"
    return {"stacked": "stacked", "clustered": "clustered", "grouped": "bar", "gcols": "column", "donut": "donut", "pie": "pie",
            "bars": "column", "ranked": "bar", "listed": "bar", "line": "line"}.get(kinds[0], kinds[0])


def figure_wants(table, present=None):
    """the kinds this table's figures are drawn in, in order: what was chosen for this table (up to three), else the kind
    chosen for all; two choices that give the same chart are one figure. [] when no figure is wanted or none can be drawn."""
    present = present if isinstance(present, dict) else {}
    raw = (present.get("figs") or {}).get(table.get("no"))
    if isinstance(raw, str):
        raw = [raw]
    lst = [x for x in (raw or []) if isinstance(x, str)][:3] or [present.get("fig") or "auto"]
    out, seen = [], set()
    for want in lst:
        c = resolve(table, want)
        if c and c not in seen:
            seen.add(c)
            out.append(want)
    return out


def _colour_png(table, light, want, colour):
    _PAL.v = PALETTES.get(colour) or PALETTES["colour"]
    try:
        png = _figure_png(table, light, want)
        if png and colour == "grey":                           # black and white: the words' navy ink too, nothing left in colour
            im = Image.open(io.BytesIO(png)).convert("L").convert("RGB")
            buf = io.BytesIO()
            im.save(buf, format="PNG", optimize=True)
            png = buf.getvalue()
        return png
    finally:
        _PAL.v = None


def figure_pngs(table, light=False, present=None):
    """8.0 (A): this table's figures as chosen: [(the kind of chart (kinds_for's words), PNG bytes)], up to three, each a
    different kind; [] when none is wanted or none can be drawn."""
    present = present if isinstance(present, dict) else {}
    out = []
    for want in figure_wants(table, present):
        png = _colour_png(table, light, want, present.get("colour"))
        if png:
            out.append((resolve(table, want), png))
    return out


def figure_png(table, light=False, present=None):
    """The (first) figure that goes with a table: PNG bytes, W_OUT wide. None when the table has nothing to draw (or no figure
    is wanted). light: a smaller file for showing on a screen (its colours counted down to 128; the Word file gets the full
    one). present (8.0): the person's choices: the kinds of figure (for all, or for this table) and the colours."""
    figs = figure_pngs(table, light, present)
    return figs[0][1] if figs else None


def _figure_png(table, light, want):
    try:
        cells = _cells(table, want)
    except Exception:
        return None
    if not cells:
        return None
    W = W_OUT * SS
    pad = 36 * U
    gap_x, gap_y = 70 * U, 64 * U
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8), WHITE))
    alone = len(cells) == 1
    # rows of the panel: wide charts alone, the others two to a row
    rows, buf = [], []
    for c in cells:
        if c[3] or alone:
            if buf:
                rows.append(buf)
                buf = []
            rows.append([c])
        else:
            buf.append(c)
            if len(buf) == 2:
                rows.append(buf)
                buf = []
    if buf:
        rows.append(buf)

    def cell_w(row):
        if len(row) == 2:
            return (W - 2 * pad - gap_x) / 2
        full = W - 2 * pad
        c = row[0]
        if c[1] in ("donut", "pie", "bars", "line") or (c[1] in ("ranked", "listed") and not c[3] and not alone):
            return min(full, 760 * U)                         # a small chart alone on its row is not stretched
        return min(full, 1240 * U)

    def height(c, w):
        title, kind, payload, _ = c
        h = 0
        if title:
            f = _font("b", 30 * U)
            h += len(_wrap(probe, str(title).upper(), f, w, 3)) * int(30 * U * 1.22) + 8 * U + 5 * U + 26 * U
        if kind == "donut":
            h += _donut(probe, None, 0, 0, w, payload, draw=False)
        elif kind == "pie":
            h += _pie(probe, None, 0, 0, w, payload, draw=False)
        elif kind == "bars":
            h += _bars(probe, None, 0, 0, w, payload, draw=False)
        elif kind == "line":
            h += _line(probe, None, 0, 0, w, payload, draw=False)
        elif kind in ("ranked", "listed"):
            h += _ranked(probe, None, 0, 0, w, payload, draw=False, ranked=kind == "ranked", note=_note(payload))
        elif kind == "clustered":
            h += _clustered(probe, None, 0, 0, w, payload[0], payload[1], payload[2], draw=False)
        elif kind == "grouped":
            h += _grouped(probe, None, 0, 0, w, payload, draw=False)
        elif kind == "gcols":
            h += _gcols(probe, None, 0, 0, w, payload, draw=False)
        else:
            h += _stacked(probe, None, 0, 0, w, payload[0], payload[1], payload[2], draw=False)
        return h

    heights = []
    for row in rows:
        w = cell_w(row)
        heights.append(max(height(c, w) for c in row))
    H = int(2 * pad + sum(heights) + gap_y * (len(rows) - 1))
    H = min(H, 9000 * SS)
    img = Image.new("RGB", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    y = pad
    for row, rh in zip(rows, heights):
        w = cell_w(row)
        if len(row) == 2:
            xs = [pad, pad + w + gap_x]
        else:
            xs = [pad + (W - 2 * pad - w) / 2]
        for c, x in zip(row, xs):
            title, kind, payload, _ = c
            yy = y
            if title:
                yy = _title(d, x, yy, title, w)
            if kind == "donut":
                _donut(d, img, x, yy, w, payload)
            elif kind == "pie":
                _pie(d, img, x, yy, w, payload)
            elif kind == "bars":
                _bars(d, img, x, yy, w, payload)
            elif kind == "line":
                _line(d, img, x, yy, w, payload)
            elif kind in ("ranked", "listed"):
                _ranked(d, img, x, yy, w, payload, ranked=kind == "ranked", note=_note(payload))
            elif kind == "clustered":
                _clustered(d, img, x, yy, w, payload[0], payload[1], payload[2])
            elif kind == "grouped":
                _grouped(d, img, x, yy, w, payload)
            elif kind == "gcols":
                _gcols(d, img, x, yy, w, payload)
            else:
                _stacked(d, img, x, yy, w, payload[0], payload[1], payload[2])
        y += rh + gap_y
    out = img.resize((W_OUT, max(1, H // SS)), Image.LANCZOS)
    buf = io.BytesIO()
    if light:
        try:
            out = out.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        except Exception:
            pass
    out.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _note(g):
    return "Share of respondents giving each answer (%); more than one could be given" if isinstance(g, dict) and g.get("kind") == "multi" else None

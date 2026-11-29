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
    return "%.1f%%" % p


def _cat_colours(labels):
    keys = [_norm(x) for x in labels]
    if all(k in _YES_WORDS for k in keys):
        return [_YES_WORDS[k] for k in keys]
    return [CAT[i] if i < len(CAT) else NEUTRAL for i in range(len(labels))]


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
    d.rounded_rectangle([x, y2, x + 64 * U, y2 + 5 * U], radius=3 * U, fill=RULE)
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
            d.pieslice(box, a, b, fill=col)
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
        col = CAT[0] if r[1] == best else _mix(CAT[0], WHITE, .45)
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
        col = _mix(RAMP_DARK, RAMP_LIGHT, t)
        bw = max(3 * U, room * r[2] / mx)
        d.rounded_rectangle([x0, yy, x0 + bw, yy + bar_h], radius=4 * U, fill=col, corners=(False, True, True, False))
        d.text((x0 + bw + 12 * U, yy + bar_h / 2), _pct(r[2]), font=fb, fill=INK, anchor="lm")
        n = len(labs[i])
        for j, ln in enumerate(labs[i]):
            d.text((x0 - 16 * U, yy + bar_h / 2 + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
    if note:
        d.text((x0 + room / 2, y + k * bar_h + (k - 1) * gap + 30 * U), note, font=_font("r", 19 * U), fill=MUTED, anchor="mm")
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
            d.rectangle([cx + (2 * U if j != live[0] else 0), yy, x1, yy + bar_h], fill=colours[j])
            txt = _pct(shares[j])
            if seg >= _tw(d, txt, fb) + 14 * U:
                d.text((cx + seg / 2, yy + bar_h / 2), txt, font=fb, fill=_on(colours[j]), anchor="mm")
            cx = x1
        n = len(labs[i])
        for j, ln in enumerate(labs[i]):
            d.text((x0 - 16 * U, yy + bar_h / 2 + (j - (n - 1) / 2) * 24 * U), ln, font=fl, fill=INK, anchor="rm")
    _legend(d, x, y + k * bar_h + (k - 1) * gap + 30 * U, leg_items, w, values=False)
    return total_h


# ---------------------------------------------------------------- a table's figure
def _cells(table):
    """the charts of a table: [(title, kind, payload, wide)]"""
    out = []
    if table["kind"] == "scale":
        pts = table["points"]
        cols = [DIVERGE[p - 1] for p in pts]
        items = [(r["label"], [c[1] for c in r["cells"]]) for r in table["rows"]]
        out.append((table.get("title"), "stacked", (items, table["heads"], cols), True))
        return out
    if table["kind"] == "cross":
        cols = _cat_colours(table["cols"])
        items = [(r, table["row_pct"][i]) for i, r in enumerate(table["rows"])]
        out.append((table.get("title"), "stacked", (items, [str(c) for c in table["cols"]], cols), True))
        return out
    groups = [g for g in table["groups"] if g["rows"]]
    yn = [g for g in groups if g["kind"] == "yesno"]
    if len(yn) >= 2 and len(yn) == len(groups):
        legend = []
        for g in yn:
            for r in g["rows"]:
                if str(r[0]) not in legend:
                    legend.append(str(r[0]))
        legend.sort(key=lambda s: {"yes": 0, "no": 1}.get(_norm(s), 2))
        items = [(g["label"], [next((r[2] for r in g["rows"] if str(r[0]) == lab), 0.0) for lab in legend]) for g in yn]
        out.append((table.get("title"), "stacked", (items, legend, _cat_colours(legend)), True))
        return out
    for g in groups:
        kind = chart_kind(g)
        wide = kind in ("ranked", "listed") and (len(g["rows"]) > 6 or max(len(str(r[0])) for r in g["rows"]) > 26)
        out.append((g["label"], kind, g, wide))
    return out


def figure_png(table, light=False):
    """The figure that goes with a table: PNG bytes, W_OUT wide. None when the table has nothing to draw.
    light: a smaller file for showing on a screen (its colours counted down to 128; the Word file gets the full one)."""
    try:
        cells = _cells(table)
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
        if c[1] in ("donut", "bars") or (c[1] in ("ranked", "listed") and not c[3] and not alone):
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
        elif kind == "bars":
            h += _bars(probe, None, 0, 0, w, payload, draw=False)
        elif kind in ("ranked", "listed"):
            h += _ranked(probe, None, 0, 0, w, payload, draw=False, ranked=kind == "ranked", note=_note(payload))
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
            elif kind == "bars":
                _bars(d, img, x, yy, w, payload)
            elif kind in ("ranked", "listed"):
                _ranked(d, img, x, yy, w, payload, ranked=kind == "ranked", note=_note(payload))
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

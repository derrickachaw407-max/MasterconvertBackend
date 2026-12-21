"""9.1 (the owner, 21 Dec 2026: "Upgrade the templates and the morph transitions in the slide studio so every template
will have their unique texts and etc which suits their own design, and morph transitions should get their individual
unique transitions other than looking the same").

Each design gets its own type: a title font and a body font that suit what it shows (a notebook writes by hand, a
newsprint design sets its titles like a paper, a circuit board in a monospace), with the title in capitals and spaced
out where the design calls for it. No two designs share the same type. Each Morph design also gets its own motion: how
long the glide takes, how it eases, whether the shapes move together or one after another, and the path they take
(straight, along an arc, with a spin, a bounce or a pop). In PowerPoint the Morph keeps its own length and goes by
object, word or letter to match.

The app's preview (p-x91 in the web app) uses the same tables, copied from voices_json() and motions_json().
"""
import json

# design key (a template's scene key, or its id for the designs without one) -> (title font, body font, look)
# look: "u" capitals, "b" bold title, and a number: the space between letters (hundredths of a point in PowerPoint)
V = {
    # classic, for students and tutors
    "student-classic": ("Franklin Gothic Demi", "Franklin Gothic Book", ""),
    "student-emerald": ("Rockwell", "Tw Cen MT", ""),
    "student-crimson": ("Bookman Old Style", "Gill Sans MT", ""),
    "student-ocean": ("Century Gothic", "Segoe UI", "u100"),
    "student-sunset": ("Cooper Black", "Candara", ""),
    "student-lavender": ("Palatino Linotype", "Corbel", ""),
    "student-forest": ("Gill Sans MT", "Cambria", "ub150"),
    "student-golden": ("Goudy Old Style", "Franklin Gothic Book", ""),
    "student-berry": ("Berlin Sans FB", "Calibri", ""),
    "student-sky": ("Trebuchet MS", "Verdana", "b"),
    "student-charcoal": ("Impact", "Segoe UI", "u50"),
    "student-rose": ("Perpetua", "Gill Sans MT", "50"),
    "tutor-classic": ("Bookman Old Style", "Franklin Gothic Book", ""),
    "tutor-teal": ("Gill Sans MT", "Constantia", "b"),
    "tutor-navy": ("Baskerville Old Face", "Calibri", ""),
    "tutor-clinical-navy": ("Segoe UI Semibold", "Segoe UI", ""),
    "tutor-clinical-blue": ("Franklin Gothic Medium", "Tahoma", ""),
    "tutor-clean-white": ("Calibri Light", "Calibri", ""),
    "tutor-fresh-photo": ("Century Gothic", "Corbel", ""),
    # modern
    "student-modern-neon-mint": ("Century Gothic", "Segoe UI", "50"),
    "student-modern-violet-pop": ("Berlin Sans FB Demi", "Candara", ""),
    "student-modern-coral-wave": ("Candara", "Corbel", "b"),
    "student-modern-midnight-study": ("Bahnschrift", "Segoe UI", "u100"),
    "student-modern-sunrise": ("Gill Sans MT", "Georgia", "b"),
    "student-modern-aqua-photo": ("Tw Cen MT", "Calibri", "ub150"),
    "student-modern-mono-bold": ("Arial Black", "Franklin Gothic Book", "u"),
    "student-modern-rosewood": ("Palatino Linotype", "Candara", ""),
    "tutor-modern-royal-purple": ("Bodoni MT", "Gill Sans MT", ""),
    "tutor-modern-sunset-coral": ("Franklin Gothic Demi", "Constantia", ""),
    "tutor-modern-ocean-teal": ("Segoe UI Light", "Segoe UI", ""),
    "tutor-modern-graphite-gold": ("Baskerville Old Face", "Franklin Gothic Book", "u200"),
    "tutor-modern-forest-sage": ("Gill Sans MT", "Corbel", "b50"),
    "tutor-modern-midnight-indigo": ("Century Gothic", "Verdana", "u150"),
    "tutor-modern-terracotta": ("Goudy Old Style", "Tw Cen MT", ""),
    "tutor-modern-sky-minimal": ("Calibri Light", "Corbel", "100"),
    "tutor-modern-berry-plum": ("Candara", "Segoe UI", "b"),
    "tutor-lecture-maroon": ("Garamond", "Gill Sans MT", ""),
    "tutor-lecture-forest": ("Rockwell", "Calibri", ""),
    "tutor-lecture-purple": ("Tw Cen MT", "Constantia", "b"),
    "tutor-lecture-slate": ("Franklin Gothic Medium", "Segoe UI", "u50"),
    # more designs
    "scene-tiles": ("Gill Sans MT", "Tahoma", "ub100"),
    "scene-ribbon": ("Segoe Script", "Corbel", ""),
    "scene-dots": ("Consolas", "Segoe UI", ""),
    "scene-stripes": ("Impact", "Franklin Gothic Book", "u100"),
    "scene-blocks": ("Arial Black", "Calibri", ""),
    "scene-pills": ("Berlin Sans FB", "Candara", ""),
    "scene-halftone": ("Haettenschweiler", "Tw Cen MT", "u150"),
    "scene-lens": ("Segoe UI Light", "Corbel", "50"),
    "scene-notebook": ("Segoe Print", "Calibri", ""),
    "scene-scrapbook": ("Ink Free", "Georgia", ""),
    "scene-chevrons": ("Tw Cen MT Condensed", "Segoe UI", "u200"),
    "scene-stack": ("Candara", "Calibri", "b"),
    "scene-corners": ("Constantia", "Candara", "b"),
    "scene-quarter": ("Century Gothic", "Gill Sans MT", ""),
    "scene-editorial": ("Bodoni MT", "Georgia", ""),
    "scene-halo": ("Perpetua", "Corbel", "u250"),
    "scene-staircase": ("Rockwell", "Segoe UI", "u50"),
    "scene-tabs": ("Franklin Gothic Medium", "Constantia", ""),
    "scene-blueprint": ("Consolas", "Segoe UI", "u100"),
    "scene-chalk": ("Ink Free", "Segoe UI", ""),
    "scene-graph": ("Bahnschrift", "Calibri", ""),
    "scene-news": ("Baskerville Old Face", "Georgia", "u50"),
    "scene-shelf": ("Goudy Old Style", "Georgia", ""),
    "scene-grad": ("Garamond", "Corbel", ""),
    "scene-helix": ("Century Gothic", "Tahoma", ""),
    "scene-circuit": ("Consolas", "Tahoma", ""),
    "scene-atom": ("Tw Cen MT", "Segoe UI", "b"),
    "scene-clinic": ("Segoe UI Semibold", "Calibri", ""),
    "scene-pulse": ("Franklin Gothic Demi", "Tahoma", ""),
    "scene-cell": ("Corbel", "Segoe UI", "b"),
    "scene-maths": ("Cambria", "Calibri", "b"),
    "scene-flask": ("Gill Sans MT", "Segoe UI", "b"),
    "scene-contour": ("Trebuchet MS", "Corbel", "ub100"),
    "scene-book": ("Palatino Linotype", "Georgia", ""),
    "scene-pitch": ("Impact", "Tahoma", "u100"),
    "scene-parchment": ("Perpetua", "Garamond", ""),
    "scene-equalizer": ("Bahnschrift", "Segoe UI", "u150"),
    "scene-hairline": ("Segoe UI Light", "Tahoma", "200"),
    "scene-clouds": ("Candara", "Calibri", ""),
    "scene-papercut": ("Berlin Sans FB", "Corbel", ""),
    "scene-origami": ("Century Gothic", "Candara", ""),
    "scene-dunes": ("Goudy Old Style", "Gill Sans MT", ""),
    "scene-cafe": ("Cooper Black", "Georgia", ""),
    "scene-scales": ("Corbel", "Tahoma", "b"),
    "scene-lattice": ("Gill Sans MT", "Verdana", "b"),
    "scene-frosted": ("Segoe UI Light", "Corbel", "u200"),
    "scene-brush": ("Segoe Script", "Segoe UI", ""),
    "scene-liquid": ("Candara", "Segoe UI", ""),
    "scene-woven": ("Tw Cen MT", "Georgia", "b"),
    "scene-dusk": ("Constantia", "Calibri", ""),
    "scene-swiss": ("Franklin Gothic Demi", "Calibri", ""),
    "scene-construct": ("Impact", "Tw Cen MT", "u"),
    "scene-confetti": ("Berlin Sans FB Demi", "Calibri", ""),
    "scene-skyline": ("Franklin Gothic Medium", "Calibri", "u100"),
    "scene-bunting": ("Cooper Black", "Corbel", ""),
    "scene-prism": ("Century Gothic", "Verdana", ""),
    "scene-bullseye": ("Arial Black", "Verdana", ""),
    "scene-speech": ("Trebuchet MS", "Segoe UI", "b"),
    "scene-pixels": ("Consolas", "Calibri", "u"),
    "scene-retro": ("Cooper Black", "Tw Cen MT", ""),
    "scene-starry": ("Palatino Linotype", "Corbel", "50"),
    "scene-aurora": ("Segoe UI Light", "Candara", "100"),
    "scene-neon": ("Bahnschrift", "Calibri", "u200"),
    "scene-deco": ("Bodoni MT", "Gill Sans MT", "u300"),
    "scene-moon": ("Garamond", "Calibri", ""),
    "scene-thunder": ("Impact", "Calibri", "u150"),
    "scene-ember": ("Baskerville Old Face", "Candara", ""),
    "scene-glass": ("Constantia", "Segoe UI", "b"),
    # Morph
    "morph-puzzle": ("Franklin Gothic Demi", "Segoe UI", ""),
    "morph-orbit": ("Century Gothic", "Calibri", "u300"),
    "morph-wheel": ("Gill Sans MT", "Calibri", "ub100"),
    "morph-wavestrips": ("Candara", "Segoe UI", "b50"),
    "morph-spiral": ("Segoe Print", "Corbel", ""),
    "morph-carousel": ("Berlin Sans FB", "Tahoma", ""),
    "morph-zoom": ("Arial Black", "Segoe UI", ""),
    "morph-panels": ("Tw Cen MT", "Franklin Gothic Book", "ub150"),
    "morph-stairs": ("Rockwell", "Corbel", ""),
    "morph-bubbles": ("Corbel", "Candara", "b"),
    "morph-pendulum": ("Palatino Linotype", "Calibri", ""),
    "morph-ripple": ("Segoe UI Light", "Calibri", "100"),
    "morph-gears": ("Bahnschrift", "Segoe UI", "u50"),
    "morph-compass": ("Garamond", "Gill Sans MT", "u200"),
    "morph-cards": ("Cooper Black", "Calibri", ""),
    "morph-spotlight": ("Bodoni MT", "Segoe UI", ""),
    "morph-bars": ("Impact", "Calibri", "u50"),
    "morph-cascade": ("Gill Sans MT", "Georgia", "u100"),
    "morph-mountains": ("Trebuchet MS", "Georgia", "b"),
    "morph-progress": ("Consolas", "Segoe UI", "b"),
    "morph-ribbon": ("Constantia", "Corbel", "b"),
    "morph-hive": ("Franklin Gothic Medium", "Verdana", ""),
    "morph-split": ("Century Gothic", "Segoe UI", "b"),
    "morph-kaleido": ("Candara", "Corbel", "ub100"),
    "morph-planet": ("Tw Cen MT", "Calibri", "b100"),
    "morph-snake": ("Verdana", "Tahoma", "b"),
    "morph-blinds": ("Haettenschweiler", "Segoe UI", "u100"),
    "morph-papers": ("Ink Free", "Calibri", ""),
    "morph-sunburst": ("Goudy Old Style", "Candara", ""),
    "morph-confetti": ("Berlin Sans FB Demi", "Segoe UI", ""),
    "morph-sweep": ("Arial Black", "Calibri", "u"),
    "morph-lenses": ("Perpetua", "Calibri", ""),
    "morph-bricks": ("Rockwell", "Franklin Gothic Book", "u100"),
}

# how each font is drawn in the app, where Windows' fonts may be missing (a phone): the nearest it has, in order
STACK = {
    "Arial Black": "'Arial Black','Arial Bold',Gadget,'Helvetica Neue',Arial,sans-serif",
    "Bahnschrift": "Bahnschrift,'DIN Alternate','Avenir Next Condensed','Arial Narrow',Arial,sans-serif",
    "Baskerville Old Face": "'Baskerville Old Face',Baskerville,'Libre Baskerville','Times New Roman',serif",
    "Berlin Sans FB": "'Berlin Sans FB','Arial Rounded MT Bold','Avenir Next','Trebuchet MS',sans-serif",
    "Berlin Sans FB Demi": "'Berlin Sans FB Demi','Arial Rounded MT Bold','Avenir Next','Trebuchet MS',sans-serif",
    "Bodoni MT": "'Bodoni MT','Bodoni 72',Didot,'Times New Roman',serif",
    "Bookman Old Style": "'Bookman Old Style',Bookman,'URW Bookman',Georgia,serif",
    "Calibri": "Calibri,Carlito,'Segoe UI','Helvetica Neue',Arial,sans-serif",
    "Calibri Light": "'Calibri Light',Carlito,'Segoe UI','Helvetica Neue',Arial,sans-serif",
    "Cambria": "Cambria,Caladea,Georgia,serif",
    "Candara": "Candara,'Avenir Next','Trebuchet MS',sans-serif",
    "Century Gothic": "'Century Gothic','Avenir Next',Futura,'Trebuchet MS',sans-serif",
    "Consolas": "Consolas,Menlo,'SF Mono',Monaco,'Courier New',monospace",
    "Constantia": "Constantia,'Hoefler Text',Georgia,serif",
    "Cooper Black": "'Cooper Black','Cooper Std','American Typewriter',Georgia,serif",
    "Corbel": "Corbel,'Avenir Next','Segoe UI',sans-serif",
    "Franklin Gothic Book": "'Franklin Gothic Book','Franklin Gothic','Avenir Next',Arial,sans-serif",
    "Franklin Gothic Demi": "'Franklin Gothic Demi','Franklin Gothic Medium','Avenir Next Condensed','Arial Narrow',Arial,sans-serif",
    "Franklin Gothic Medium": "'Franklin Gothic Medium','Franklin Gothic','Avenir Next Condensed','Arial Narrow',Arial,sans-serif",
    "Garamond": "Garamond,'EB Garamond','Hoefler Text',Palatino,Georgia,serif",
    "Georgia": "Georgia,'Times New Roman',Times,serif",
    "Gill Sans MT": "'Gill Sans MT','Gill Sans',Optima,'Trebuchet MS',sans-serif",
    "Goudy Old Style": "'Goudy Old Style',Goudy,Palatino,'Book Antiqua',Georgia,serif",
    "Haettenschweiler": "Haettenschweiler,Impact,'DIN Condensed','Arial Narrow',sans-serif",
    "Impact": "Impact,Haettenschweiler,'DIN Condensed','Arial Narrow',sans-serif",
    "Ink Free": "'Ink Free','Bradley Hand','Segoe Print','Marker Felt',cursive",
    "Palatino Linotype": "'Palatino Linotype','Book Antiqua',Palatino,Georgia,serif",
    "Perpetua": "Perpetua,'Hoefler Text',Baskerville,Georgia,serif",
    "Rockwell": "Rockwell,'Rockwell Nova','American Typewriter','Courier New',serif",
    "Segoe Print": "'Segoe Print','Bradley Hand',Noteworthy,'Marker Felt',cursive",
    "Segoe Script": "'Segoe Script','Snell Roundhand','Apple Chancery','Brush Script MT',cursive",
    "Segoe UI": "'Segoe UI',-apple-system,'Helvetica Neue',Roboto,Arial,sans-serif",
    "Segoe UI Light": "'Segoe UI Light','Segoe UI',-apple-system,'Helvetica Neue',Roboto,Arial,sans-serif",
    "Segoe UI Semibold": "'Segoe UI Semibold','Segoe UI',-apple-system,'Helvetica Neue',Roboto,Arial,sans-serif",
    "Tahoma": "Tahoma,Verdana,'Segoe UI',sans-serif",
    "Trebuchet MS": "'Trebuchet MS','Segoe UI',Helvetica,Arial,sans-serif",
    "Tw Cen MT": "'Tw Cen MT','Century Gothic','Avenir Next',Futura,sans-serif",
    "Tw Cen MT Condensed": "'Tw Cen MT Condensed','Avenir Next Condensed','Arial Narrow',sans-serif",
    "Verdana": "Verdana,Geneva,Tahoma,sans-serif",
}
# the weight a font's own name stands for, where the app's nearest font needs telling
WEIGHT = {"Arial Black": 900, "Segoe UI Light": 300, "Calibri Light": 300, "Segoe UI Semibold": 600, "Franklin Gothic Demi": 700,
          "Berlin Sans FB Demi": 700}

# Morph designs: how their shapes move. dur: ms in the app; ppt: PowerPoint's Morph length (ms) and how it matches
# (object, word or char); ease: the curve; stag: ms between one shape and the next (and which go first: "in" order, "rev"
# reverse, "mid" from the middle out); path: "line", "arc" (up and over), "dip" (down and under), "spin" (a turn on the way),
# "swing" (a turn there and back), "pop" (grows a little on the way), "bounce" (lands and settles), "drop" (from above),
# "float" (drifts up first), "fan" (each turns a little more), "zig" (a step to the side), "zoom" (shrinks, then grows)
M = {
    "morph-puzzle": dict(dur=1100, ppt=(1400, "byObject"), ease="snap", stag=70, order="in", path="bounce"),
    "morph-orbit": dict(dur=1700, ppt=(2000, "byChar"), ease="smooth", stag=40, order="in", path="arc"),
    "morph-wheel": dict(dur=1400, ppt=(1600, "byObject"), ease="glide", stag=0, order="in", path="spin"),
    "morph-wavestrips": dict(dur=1300, ppt=(1500, "byObject"), ease="wave", stag=60, order="in", path="zig"),
    "morph-spiral": dict(dur=1600, ppt=(1800, "byWord"), ease="smooth", stag=50, order="rev", path="spin"),
    "morph-carousel": dict(dur=1500, ppt=(1700, "byObject"), ease="glide", stag=30, order="in", path="dip"),
    "morph-zoom": dict(dur=1000, ppt=(1200, "byObject"), ease="punch", stag=0, order="in", path="zoom"),
    "morph-panels": dict(dur=900, ppt=(1000, "byObject"), ease="sharp", stag=80, order="in", path="line"),
    "morph-stairs": dict(dur=1200, ppt=(1400, "byObject"), ease="step", stag=90, order="in", path="drop"),
    "morph-bubbles": dict(dur=1900, ppt=(2200, "byWord"), ease="float", stag=60, order="rev", path="float"),
    "morph-pendulum": dict(dur=1500, ppt=(1700, "byObject"), ease="swing", stag=0, order="in", path="swing"),
    "morph-ripple": dict(dur=1600, ppt=(1800, "byObject"), ease="smooth", stag=70, order="mid", path="pop"),
    "morph-gears": dict(dur=1300, ppt=(1500, "byChar"), ease="mech", stag=20, order="in", path="spin"),
    "morph-compass": dict(dur=1400, ppt=(1600, "byObject"), ease="settle", stag=0, order="in", path="swing"),
    "morph-cards": dict(dur=1200, ppt=(1400, "byObject"), ease="snap", stag=60, order="rev", path="fan"),
    "morph-spotlight": dict(dur=1800, ppt=(2000, "byObject"), ease="slow", stag=0, order="in", path="arc"),
    "morph-bars": dict(dur=1000, ppt=(1200, "byObject"), ease="sharp", stag=50, order="in", path="bounce"),
    "morph-cascade": dict(dur=1300, ppt=(1500, "byWord"), ease="glide", stag=90, order="in", path="drop"),
    "morph-mountains": dict(dur=2000, ppt=(2300, "byObject"), ease="slow", stag=110, order="rev", path="line"),
    "morph-progress": dict(dur=1100, ppt=(1300, "byObject"), ease="mech", stag=40, order="in", path="line"),
    "morph-ribbon": dict(dur=1500, ppt=(1700, "byObject"), ease="wave", stag=40, order="in", path="arc"),
    "morph-hive": dict(dur=1200, ppt=(1400, "byWord"), ease="snap", stag=45, order="mid", path="pop"),
    "morph-split": dict(dur=1000, ppt=(1100, "byObject"), ease="punch", stag=0, order="in", path="zig"),
    "morph-kaleido": dict(dur=1700, ppt=(1900, "byChar"), ease="smooth", stag=35, order="mid", path="spin"),
    "morph-planet": dict(dur=2100, ppt=(2400, "byObject"), ease="float", stag=0, order="in", path="arc"),
    "morph-snake": dict(dur=1400, ppt=(1600, "byObject"), ease="wave", stag=75, order="in", path="zig"),
    "morph-blinds": dict(dur=1000, ppt=(1100, "byObject"), ease="step", stag=55, order="in", path="line"),
    "morph-papers": dict(dur=1300, ppt=(1500, "byWord"), ease="settle", stag=70, order="rev", path="fan"),
    "morph-sunburst": dict(dur=1600, ppt=(1800, "byChar"), ease="glide", stag=30, order="mid", path="spin"),
    "morph-confetti": dict(dur=1500, ppt=(1700, "byWord"), ease="float", stag=40, order="rev", path="drop"),
    "morph-sweep": dict(dur=900, ppt=(1000, "byObject"), ease="sharp", stag=35, order="in", path="dip"),
    "morph-lenses": dict(dur=1700, ppt=(1900, "byObject"), ease="slow", stag=50, order="in", path="pop"),
    "morph-bricks": dict(dur=1200, ppt=(1400, "byObject"), ease="step", stag=65, order="in", path="bounce"),
}
EASE = {"snap": "cubic-bezier(.34,1.45,.5,1)", "smooth": "cubic-bezier(.45,0,.2,1)", "glide": "cubic-bezier(.22,.8,.24,1)",
        "wave": "cubic-bezier(.55,.1,.3,1.2)", "punch": "cubic-bezier(.7,0,.2,1.3)", "sharp": "cubic-bezier(.8,0,.2,1)",
        "step": "cubic-bezier(.6,0,.4,1)", "float": "cubic-bezier(.3,.1,.25,1)", "swing": "cubic-bezier(.5,-.3,.45,1.35)",
        "mech": "cubic-bezier(.65,.05,.36,1)", "settle": "cubic-bezier(.2,1.2,.4,1)", "slow": "cubic-bezier(.4,0,.1,1)"}


def look(key):
    """(title font, body font, capitals, bold, spacing) for a design key, or None (Plain White, and anything new)."""
    v = V.get(key)
    if not v:
        return None
    flags = v[2]
    sp = "".join(ch for ch in flags if ch.isdigit())
    return v[0], v[1], "u" in flags, "b" in flags, int(sp or 0)


def voices_json():
    out = {}
    for k in V:
        tf, bf, caps, bold, spc = look(k)
        out[k] = [tf, bf, 1 if caps else 0, 1 if bold else 0, spc]
    return json.dumps({"v": out, "stack": STACK, "weight": WEIGHT}, separators=(",", ":"))


def motions_json():
    return json.dumps({"m": {k: [d["dur"], d["ease"], d["stag"], d["order"], d["path"]] for k, d in M.items()}, "ease": EASE},
                      separators=(",", ":"))


def check():
    """Every design's type is its own; every Morph design's motion is its own; every font has its app stack."""
    seen = {}
    for k, v in V.items():
        if v in seen:
            raise AssertionError(f"{k} has the same type as {seen[v]}")
        seen[v] = k
        for f in v[:2]:
            assert f in STACK, f
    mseen = {}
    for k, d in M.items():
        sig = (d["dur"], d["ease"], d["stag"], d["order"], d["path"])
        assert sig not in mseen, (k, mseen.get(sig))
        mseen[sig] = k
        assert d["ease"] in EASE
    return len(V), len(M)


if __name__ == "__main__":
    print(check())

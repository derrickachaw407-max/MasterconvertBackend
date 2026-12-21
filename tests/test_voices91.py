"""9.1: every slide design has its own type and every Morph design its own motion, and the PowerPoint file carries them."""
import os
import re
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import slidestudio as S  # noqa: E402
import voices91 as V  # noqa: E402

n_v, n_m = V.check()
keys = {(t.get("sk") or k) for k, t in S.TEMPLATES.items()}
missing = sorted(k for k in keys if k not in V.V and not k.endswith("-plain"))
assert not missing, missing
deck = {"title_slide": {"main": "Sleep and screens", "sub": "What we found", "course": "Sleep and screens"},
        "slides": [{"kind": "content", "title": "Key findings", "bullets": [{"text": "Students sleep less", "level": 0}]},
                   {"kind": "content", "title": "What helps", "bullets": [{"text": "Phones away at 10", "level": 0}]}]}
out = tempfile.mkdtemp()
for tid in ("student-classic", "tutor-teal", "student-scene-notebook", "student-morph-orbit", "tutor-morph-panels", "student-plain"):
    p = S.build_template_deck(dict(deck, template=tid), out, tid + ".pptx")
    z = zipfile.ZipFile(p)
    x = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("ppt/slides/slide"))
    t = S.TEMPLATES[tid]
    lk = V.look(t.get("sk") or tid)
    if lk:
        assert lk[0] in x or lk[0] in z.read("ppt/theme/theme1.xml").decode(), (tid, lk[0])
    if t.get("morph"):
        dur, opt = V.M[t["sk"]]["ppt"]
        assert 'p14:dur="%d"><p159:morph option="%s"' % (dur, opt) in x, tid
assert S._V91_NOW.key is None
print("ALL PASS", n_v, "designs,", n_m, "Morph motions")

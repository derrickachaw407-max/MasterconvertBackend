"""Academic-Home 7.5: survey links (the owner, 3 Dec 2026 01:17: "I want the research tool to be able to generate links from
questions and other relators in order to get data from participants to be analyzed. Make it really well"; 01:21: "Make it
in the way that one phone can collect information from multiple people").

A survey is a questionnaire put online: the person's own questions, or their proposal's questionnaire. Participants answer
at its link with no account, and a phone may answer again and again (01:29: "each phone can answer multiple times": the
next person on a shared phone, or someone filling it for others), or one after another on one phone collecting with the
survey's key, with no internet (the app's "Collect on this phone"). The answers go straight into Results and discussion:
table() makes them the rows and columns analysis70 counts, exactly as a file of answers is counted.

7.8 (the owner, 4 Dec 2026 23:53: "Allow the survey to able to be changed or altered before post and after post"): a survey
can be changed after it is online, and every answer already given stays true to what was asked:
  - a question keeps its id for good ("q7" stays q7 wherever it is moved; a new question takes the next number, never one
    used before), and its kind of answer (one, several, a rating on its scale, a number, words) never changes once online;
  - a choice keeps its place in the question's list for good: renamed in place, a removed one only hidden ("show" lists the
    choices people see, in their order), a new one added at the end of the list. An answer is always the place of its
    choice, so an answer given before the change, or sent later by a phone that collected with no internet on the form as
    it was, still means what was chosen;
  - a removed question is kept aside ("off"): no longer asked, nor counted, nor in the spreadsheet; put back, it is all there;
  - the form has a version ("v", one more at each change that changes something), and each answer keeps the version it was
    given on (the spreadsheet shows it once a survey has been changed).

THE RULES THIS MODULE KEEPS:
  - nothing that identifies a participant is asked: a question asking for a name, a phone number, an e-mail address, an
    index number or a home address is refused (clean_form), and no answer is ever written to the server's logs;
  - an answer is checked against its form before it is kept (answer_ok): an option that is not the question's, a number out
    of its range, text past its length: refused;
  - a link's token and a collecting key are random (32 hex characters each), never a counter;
  - nothing here talks to the database or the network: the endpoints in app.py do, under their limits.
"""
import json
import re
import secrets
import statistics
from collections import Counter

MAX_SECTIONS = 12
MAX_QUESTIONS = 80
MAX_OPTIONS = 12
MAX_TEXT = 300            # a question's words
MAX_ANSWER_TEXT = 5000    # a written answer (8.0: 600 before; an open question's answer may be long, as an interview's is)
MAX_ANSWERS = 2000        # answers a survey keeps
MAX_OPEN = 10             # surveys a person may have open at once
TYPES = ("one", "many", "scale", "number", "text")
# the scales, as the proposal's questionnaire sets them out (converters._PROP_SCALES), and a five-point agreement scale
SCALES = {
    "agreement": ["Strongly disagree", "Disagree", "Agree", "Strongly agree"],
    "agreement5": ["Strongly disagree", "Disagree", "Neutral", "Agree", "Strongly agree"],
    "frequency": ["Never", "Rarely", "Sometimes", "Often", "Always"],
}
PERSONAL = re.compile("|".join([
    r"\byour\s+(?:full\s+|first\s+|last\s+|middle\s+|own\s+)?name\b",
    r"\b(?:full|first|last|middle|given|family|maiden|christian)\s+name\b", r"\bsurname\b",
    r"\b(?:respondent|participant|student|patient|client|pupil)(?:['’]s|s['’])?\s+name\b",
    r"\bname\s+of\s+(?:the\s+)?(?:respondent|participant|student|patient|client|pupil)\b",
    r"\b(?:phone|telephone|mobile|cell|whatsapp|momo)\s*(?:number|no\b|no\.|contact)", r"\bcontact\s+(?:number|no\b|details)",
    r"\be-?mail\s+address\b", r"\b(?:what\s+is|enter|write|give|provide|state)\s+your\s+(?:e-?mail|phone|telephone|mobile|whatsapp|address)\b",
    r"^\W*(?:your\s+)?(?:e-?mail|phone|telephone|mobile|address)\W*$",
    r"\bindex\s+(?:number|no\b)", r"\bstudent\s+(?:id|number|no\b)",
    r"\b(?:staff|employee|hospital|patient|folder|registration|reg\.?|matriculation|matric|nhis|insurance|voter)\s+(?:id|number|no\b|card\s+number)",
    r"\bid\s+(?:number|card\s+number)", r"\bnational\s+id", r"\bghana\s+card\s+(?:number|no\b)", r"\bpassport\s+(?:number|no\b)",
    r"\bsocial\s+security\s+number", r"\b(?:home|house|residential|postal|digital|gps)\s+address\b", r"\bhouse\s+number\b",
    r"\bdate\s+of\s+birth\b", r"\bbirth\s*date\b"]), re.I)


class SurveyError(ValueError):
    """something about a survey or an answer the person should be told (its message is for them)"""


def token():
    return secrets.token_hex(16)


def _line(v, cap):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:cap]


def all_questions(form):
    """every question of FORM: those asked, then those taken out (kept aside since 7.8)"""
    for s in (form or {}).get("sections") or []:
        for q in s.get("questions") or []:
            yield q
    for q in (form or {}).get("off") or []:
        yield q


def _qnum(qid):
    m = re.fullmatch(r"q(\d{1,4})", str(qid or ""))
    return int(m.group(1)) if m else 0


def _personal(text):
    if PERSONAL.search(text):
        raise SurveyError("“%s” asks for something that identifies a person. Survey links ask no names, phone numbers, "
                          "e-mail addresses, index numbers or addresses: take it out or ask it another way." % text[:80])


def _new_options(q, text):
    opts = []
    for o in (q.get("options") if isinstance(q.get("options"), list) else [])[:MAX_OPTIONS]:
        o = _line(o, 120)
        if o and o.lower() not in [x.lower() for x in opts]:
            opts.append(o)
    if len(opts) < 2:
        raise SurveyError("“%s” needs at least two answers to choose from." % text[:80])
    return opts


def _kept_options(prev, q, text):
    """the choices of a question already online, changed as the app sends them: [{"k": its place or null, "t": words}] in the
    order people will see them. A choice keeps its place (renamed in place); one left out is hidden; a new one goes at the
    end of the list (the same words as a hidden one: that one, shown again)."""
    opts, show = list(prev.get("options") or []), []
    items = q.get("opts") if isinstance(q.get("opts"), list) else None
    if items is None:                                   # (only words sent: each matched to the choice with the same words)
        items = [{"t": o} for o in (q.get("options") if isinstance(q.get("options"), list) else [])]
    for it in items[:MAX_OPTIONS * 2]:
        if not isinstance(it, dict):
            continue
        t = _line(it.get("t"), 120)
        k = it.get("k")
        if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < len(prev.get("options") or []):
            if k in show:
                continue
            if t:
                opts[k] = t
                show.append(k)
            continue
        if not t:
            continue
        low = [o.lower() for o in opts]
        if t.lower() in low:
            j = low.index(t.lower())
            if j not in show:
                show.append(j)
        else:
            opts.append(t)
            show.append(len(opts) - 1)
    seen = [opts[k].lower() for k in show]
    if len(set(seen)) != len(seen):
        raise SurveyError("“%s” has the same answer twice." % text[:80])
    if len(show) < 2:
        raise SurveyError("“%s” needs at least two answers to choose from." % text[:80])
    if len(show) > MAX_OPTIONS or len(opts) > MAX_OPTIONS * 3:
        raise SurveyError("“%s” has more answers than a question can take (%d)." % (text[:80], MAX_OPTIONS))
    out = {"options": opts}
    if show != list(range(len(opts))):
        out["show"] = show
    return out


def clean_form(raw, old=None):
    """a survey's form, from the app (nothing trusted): {title, intro, consent, sections: [{title, scale?, questions: [{id?,
    type, text, options? | opts?, scale?, min?, max?}]}]}; raises SurveyError when it can't be put online. OLD: the form as it
    is online (7.8: a change to it): its questions keep their ids, kinds and choices' places (see the top of this file)."""
    if not isinstance(raw, dict):
        raise SurveyError("The survey has no questions yet.")
    title = _line(raw.get("title"), 200)
    if len(title) < 4:
        raise SurveyError("Give the survey a title.")
    out = {"title": title, "intro": _line(raw.get("intro"), 1200), "consent": _line(raw.get("consent"), 2400), "sections": []}
    before = {q["id"]: q for q in all_questions(old)} if old else {}
    nxt = max([int((old or {}).get("n") or 0)] + [_qnum(i) for i in before])
    used, n = set(), 0
    for s in (raw.get("sections") if isinstance(raw.get("sections"), list) else [])[:MAX_SECTIONS]:
        if not isinstance(s, dict):
            continue
        scale = s.get("scale") if s.get("scale") in SCALES else None
        qs = []
        for q in (s.get("questions") if isinstance(s.get("questions"), list) else []):
            if not isinstance(q, dict) or n >= MAX_QUESTIONS:
                continue
            text = _line(q.get("text"), MAX_TEXT)
            if not text:
                continue
            _personal(text)
            prev = before.get(q.get("id")) if isinstance(q.get("id"), str) and q.get("id") not in used else None
            if prev is not None:                        # a question already online: its id, its kind, its choices' places
                used.add(prev["id"])
                kind = prev["type"]
                if (q.get("type") in TYPES and q.get("type") != kind) or (kind == "scale" and q.get("scale") in SCALES and q.get("scale") != prev.get("scale")):
                    raise SurveyError("“%s” is online already, so how it is answered can’t change: people have answered it as it is. "
                                      "Take it out and add a new question to ask it another way." % text[:80])
                item = {"id": prev["id"], "type": kind, "text": text}
                if kind in ("one", "many"):
                    item.update(_kept_options(prev, q, text))
                elif kind == "scale":
                    item["scale"] = prev["scale"]
            else:
                nxt += 1
                kind = q.get("type") if q.get("type") in TYPES else ("scale" if scale else "one")
                item = {"id": "q%d" % nxt, "type": kind, "text": text}
                if kind in ("one", "many"):
                    item["options"] = _new_options(q, text)
                elif kind == "scale":
                    item["scale"] = scale or (q.get("scale") if q.get("scale") in SCALES else "agreement")
            if kind == "number":
                lo, hi = q.get("min"), q.get("max")
                item["min"] = lo if isinstance(lo, (int, float)) and not isinstance(lo, bool) else 0
                item["max"] = hi if isinstance(hi, (int, float)) and not isinstance(hi, bool) and hi > item["min"] else 1000000
            qs.append(item)
            n += 1
        if qs:
            sec = {"title": _line(s.get("title"), 160) or "Section %s" % "ABCDEFGHIJKL"[len(out["sections"])], "questions": qs}
            if scale:
                sec["scale"] = scale
            out["sections"].append(sec)
    if not n:
        raise SurveyError("The survey has no questions yet.")
    out["n"] = nxt
    if old:
        off = [dict(q) for q in all_questions(old) if q["id"] not in used]
        if off:
            out["off"] = off[:MAX_QUESTIONS * 2]
        same = json.dumps({k: v for k, v in out.items() if k not in ("n", "v")}, sort_keys=True) == \
            json.dumps({k: v for k, v in old.items() if k not in ("n", "v")}, sort_keys=True)
        out["v"] = int(old.get("v") or 1) + (0 if same else 1)
    else:
        out["v"] = 1
    return out


def from_instrument(tool, title):
    """the proposal's questionnaire (proposal.clean_instrument's shape) as a survey's form: its background questions (a
    question with options: one answer; without: written) and its rated statements, each section on its own scale"""
    if not isinstance(tool, dict) or tool.get("kind") == "guide":
        raise SurveyError("This proposal's instrument is an interview guide: each interview is written down in Interviews (in Tools), not answered at a link.")
    secs = []
    bg = [q for q in (tool.get("background") or []) if isinstance(q, dict) and _line(q.get("q"), MAX_TEXT)]
    if bg:
        qs = []
        for q in bg:
            opts = [o for o in (q.get("options") or []) if _line(o, 120)]
            text = _line(q.get("q"), MAX_TEXT)
            if PERSONAL.search(text):
                continue                                   # (a proposal's questionnaire asks no name; one that does loses it here)
            if re.search(r"\bage\b", text, re.I) and not opts:
                qs.append({"type": "number", "text": text, "min": 0, "max": 120})
            else:
                qs.append({"type": "one", "text": text, "options": opts} if len(opts) >= 2 else {"type": "text", "text": text})
        secs.append({"title": "Section A: Background", "questions": qs})
    for s in tool.get("sections") or []:
        if not isinstance(s, dict) or not s.get("items"):
            continue
        sc = "frequency" if s.get("scale") == "frequency" else "agreement"
        secs.append({"title": _line(s.get("title"), 160), "scale": sc, "questions": [{"type": "scale", "text": _line(i, MAX_TEXT)} for i in s["items"] if _line(i, MAX_TEXT)]})
    return clean_form({"title": title, "intro": _line(tool.get("intro"), 1200), "sections": secs})


def questions(form):
    """the questions asked (in order); those taken out are not among them"""
    for s in form.get("sections") or []:
        for q in s.get("questions") or []:
            yield q


def public(form):
    """what the people answering are given: the questions asked, each choice at its place with the order they are shown in"""
    return {"title": form["title"], "intro": form.get("intro") or "", "consent": form.get("consent") or "", "sections": form["sections"],
            "v": int(form.get("v") or 1)}


def answer_ok(form, raw):
    """an answer, checked against its form: {question id: value}; raises SurveyError. Every question may be left out (a
    participant may skip any question); an answer with nothing in it is refused."""
    if not isinstance(raw, dict):
        raise SurveyError("That answer couldn’t be read.")
    out = {}
    for q in all_questions(form):                       # (a question taken out since: an answer a phone kept from before stands)
        v = raw.get(q["id"])
        if v is None or v == "" or v == []:
            continue
        t = q["type"]
        if t == "one":
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < len(q["options"]):
                raise SurveyError("An answer is not one of its question’s choices.")
        elif t == "many":
            if not isinstance(v, list) or not v or any(not isinstance(x, int) or isinstance(x, bool) or not 0 <= x < len(q["options"]) for x in v):
                raise SurveyError("An answer is not one of its question’s choices.")
            v = sorted(set(v))
        elif t == "scale":
            if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v < len(SCALES[q["scale"]]):
                raise SurveyError("A rating is not one of its scale’s points.")
        elif t == "number":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not q["min"] <= v <= q["max"] or v != v:
                raise SurveyError("A number is outside what its question allows.")
        elif t == "text":
            if not isinstance(v, str):
                raise SurveyError("That answer couldn’t be read.")
            v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v).strip()[:MAX_ANSWER_TEXT]
            if not v:
                continue
        out[q["id"]] = v
    if not out:
        raise SurveyError("Nothing was answered.")
    return out


def table(form, answers):
    """the answers as the columns and rows of a file of answers (analysis70.variables reads them as it reads a file):
    one column a question asked; a question with several answers ticked as one column a choice holding 1 or 0 ("Question/Choice",
    as KoboCollect writes them: the choices shown, in their order, then a hidden one only where someone chose it before it was
    taken out); a rating as its scale's words"""
    heads, cols = [], []
    for q in questions(form):
        if q["type"] == "many":
            shown = q.get("show") if isinstance(q.get("show"), list) else list(range(len(q["options"])))
            hidden = [k for k in range(len(q["options"])) if k not in shown and any(isinstance(a.get(q["id"]), list) and k in a[q["id"]] for a in answers)]
            for k in list(shown) + hidden:
                heads.append("%s/%s" % (q["text"].replace("/", " or "), q["options"][k].replace("/", " or ")))
                cols.append((q["id"], "many", k))
        else:
            heads.append(q["text"])
            cols.append((q["id"], q["type"], None))
    by = {q["id"]: q for q in questions(form)}
    rows = []
    for a in answers:
        row = []
        for qid, t, k in cols:
            v = a.get(qid)
            if v is None:
                row.append("")
            elif t == "many":
                row.append("1" if isinstance(v, list) and k in v else "0")
            elif t == "one":
                row.append(by[qid]["options"][v] if isinstance(v, int) and 0 <= v < len(by[qid]["options"]) else "")
            elif t == "scale":
                sc = SCALES[by[qid]["scale"]]
                row.append(sc[v] if isinstance(v, int) and 0 <= v < len(sc) else "")
            elif t == "number":
                row.append(("%d" % v) if float(v).is_integer() else ("%s" % v))
            else:
                row.append(str(v))
        rows.append(row)
    return heads, rows


def live(form, answers):
    """7.8 (the owner, 4 Dec 2026 23:58: "show live data collection and analysis on the app"): each question asked, with what
    its answers so far add up to: a choice's count (the choices in the order shown; one taken out only where someone chose it),
    a rating's count at each point of its scale and its mean (1 = its first point), a number's count, mean, median, lowest,
    highest and standard deviation, and for written answers how many and the latest three (the survey's own maker only)"""
    out = []
    for q in questions(form):
        got = [a.get(q["id"]) for a in answers]
        got = [v for v in got if v is not None and v != "" and v != []]
        item = {"id": q["id"], "type": q["type"], "text": q["text"], "n": len(got)}
        if q["type"] in ("one", "many"):
            shown = q.get("show") if isinstance(q.get("show"), list) else list(range(len(q["options"])))
            counts = Counter(k for v in got for k in (v if isinstance(v, list) else [v]) if isinstance(k, int) and not isinstance(k, bool))
            ks = list(shown) + sorted(k for k in counts if k not in shown)
            item["counts"] = [{"label": q["options"][k], "n": counts.get(k, 0), "off": k not in shown} for k in ks if 0 <= k < len(q["options"])]
        elif q["type"] == "scale":
            sc = SCALES.get(q.get("scale")) or SCALES["agreement"]
            pts = [v for v in got if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(sc)]
            counts = Counter(pts)
            item["counts"] = [{"label": lab, "n": counts.get(k, 0)} for k, lab in enumerate(sc)]
            if pts:
                item["mean"] = round(sum(v + 1 for v in pts) / len(pts), 2)
                item["points"] = len(sc)
        elif q["type"] == "number":
            xs = sorted(float(v) for v in got if isinstance(v, (int, float)) and not isinstance(v, bool))
            if xs:
                item.update({"mean": round(statistics.fmean(xs), 2), "median": round(statistics.median(xs), 2), "min": xs[0], "max": xs[-1],
                             "sd": round(statistics.stdev(xs), 2) if len(xs) > 1 else None})
        else:
            item["latest"] = [str(v)[:280] for v in got[-3:]][::-1]
        out.append(item)
    return out


def written(form, answers, qid):
    """8.0 (the owner, 5 Dec 2026 14:47): every written answer to one question, newest first, whole (asked for one question at
    a time, not with each refresh of the Live view)"""
    q = next((x for x in questions(form) if x["id"] == qid and x["type"] == "text"), None)
    if not q:
        return None
    got = [{"no": k, "text": str(a.get(q["id"]))[:MAX_ANSWER_TEXT]} for k, a in enumerate(answers, 1)
           if isinstance(a, dict) and isinstance(a.get(q["id"]), str) and a.get(q["id"]).strip()]
    return {"id": q["id"], "text": q["text"], "of": len(answers), "answers": got[::-1]}

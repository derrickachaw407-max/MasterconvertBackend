"""Academic-Home 7.5: survey links (the owner, 3 Dec 2026 01:17: "I want the research tool to be able to generate links from
questions and other relators in order to get data from participants to be analyzed. Make it really well"; 01:21: "Make it
in the way that one phone can collect information from multiple people").

A survey is a questionnaire put online: the person's own questions, or their proposal's questionnaire. Participants answer
at its link with no account, and a phone may answer again and again (01:29: "each phone can answer multiple times": the
next person on a shared phone, or someone filling it for others), or one after another on one phone collecting with the
survey's key, with no internet (the app's "Collect on this phone"). The answers go straight into Results and discussion:
table() makes them the rows and columns analysis70 counts, exactly as a file of answers is counted.

THE RULES THIS MODULE KEEPS:
  - nothing that identifies a participant is asked: a question asking for a name, a phone number, an e-mail address, an
    index number or a home address is refused (clean_form), and no answer is ever written to the server's logs;
  - an answer is checked against its form before it is kept (answer_ok): an option that is not the question's, a number out
    of its range, text past its length: refused;
  - a link's token and a collecting key are random (32 hex characters each), never a counter;
  - nothing here talks to the database or the network: the endpoints in app.py do, under their limits.
"""
import re
import secrets

MAX_SECTIONS = 12
MAX_QUESTIONS = 80
MAX_OPTIONS = 12
MAX_TEXT = 300            # a question's words
MAX_ANSWER_TEXT = 600     # a written answer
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


def clean_form(raw):
    """a survey's form, from the app (nothing trusted): {title, intro, consent, sections: [{title, scale?, questions: [{id,
    type, text, options?, min?, max?}]}]}; raises SurveyError when it can't be put online"""
    if not isinstance(raw, dict):
        raise SurveyError("The survey has no questions yet.")
    title = _line(raw.get("title"), 200)
    if len(title) < 4:
        raise SurveyError("Give the survey a title.")
    out = {"title": title, "intro": _line(raw.get("intro"), 1200), "consent": _line(raw.get("consent"), 2400), "sections": []}
    n = 0
    for s in (raw.get("sections") if isinstance(raw.get("sections"), list) else [])[:MAX_SECTIONS]:
        if not isinstance(s, dict):
            continue
        scale = s.get("scale") if s.get("scale") in SCALES else None
        qs = []
        for q in (s.get("questions") if isinstance(s.get("questions"), list) else []):
            if not isinstance(q, dict) or n >= MAX_QUESTIONS:
                continue
            text = _line(q.get("text"), MAX_TEXT)
            kind = q.get("type") if q.get("type") in TYPES else ("scale" if scale else "one")
            if not text:
                continue
            if PERSONAL.search(text):
                raise SurveyError("“%s” asks for something that identifies a person. Survey links ask no names, phone numbers, "
                                  "e-mail addresses, index numbers or addresses: take it out or ask it another way." % text[:80])
            item = {"id": "q%d" % (n + 1), "type": kind, "text": text}
            if kind in ("one", "many"):
                opts = []
                for o in (q.get("options") if isinstance(q.get("options"), list) else [])[:MAX_OPTIONS]:
                    o = _line(o, 120)
                    if o and o.lower() not in [x.lower() for x in opts]:
                        opts.append(o)
                if len(opts) < 2:
                    raise SurveyError("“%s” needs at least two answers to choose from." % text[:80])
                item["options"] = opts
            elif kind == "scale":
                item["scale"] = scale or (q.get("scale") if q.get("scale") in SCALES else "agreement")
            elif kind == "number":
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
    return out


def from_instrument(tool, title):
    """the proposal's questionnaire (proposal.clean_instrument's shape) as a survey's form: its background questions (a
    question with options: one answer; without: written) and its rated statements, each section on its own scale"""
    if not isinstance(tool, dict) or tool.get("kind") == "guide":
        raise SurveyError("This proposal's instrument is an interview guide: interviews are recorded and written down, not answered at a link.")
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
    for s in form.get("sections") or []:
        for q in s.get("questions") or []:
            yield q


def answer_ok(form, raw):
    """an answer, checked against its form: {question id: value}; raises SurveyError. Every question may be left out (a
    participant may skip any question); an answer with nothing in it is refused."""
    if not isinstance(raw, dict):
        raise SurveyError("That answer couldn’t be read.")
    out = {}
    for q in questions(form):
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
    one column a question; a question with several answers ticked as one column a choice holding 1 or 0 ("Question/Choice",
    as KoboCollect writes them); a rating as its scale's words"""
    heads, cols = [], []
    for q in questions(form):
        if q["type"] == "many":
            for k, o in enumerate(q["options"]):
                heads.append("%s/%s" % (q["text"].replace("/", " or "), o.replace("/", " or ")))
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
                row.append("1" if k in v else "0")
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

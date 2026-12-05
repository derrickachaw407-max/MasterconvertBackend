"""Academic-Home 7.5: Correct my work (the owner, 3 Dec 2026 01:11: "the research tool should be able to accept external works
for corrections and make more features like that").

A research work written anywhere comes back as the person's own Word file, corrected in the way a careful supervisor
would mark it, and nothing else in it changed (its words, its formatting, its fields and links stay as they were):
  - language (spelling, grammar, punctuation, a wrong word, tense) and, for a finished study, chapter three's future tense
    put in the past: each change the smallest that does it;
  - headings whose numbers skip, repeat or stand in the wrong chapter; places where the work disagrees with itself (the
    sample chapter three plans and the number chapter four counts); statistics that don't work out (server/stats66.py):
    for the person to decide.
7.8 (the owner, 4 Dec 2026 23:36: "give the app the ability to perform both jobs plus other related jobs … base on what the
user prefer or demands"): the PERSON chooses, before it starts, (1) the changes TRACKED (Word: Review, accept or reject each
one) or ALREADY MADE (a clean copy: only Academic-Home's own changes are made; the person's own tracked changes stay as they
were), (2) the places to check as NOTES IN THE MARGIN of the file or LISTED IN THE APP only (7.7.1's way: nothing of it in
the file), (3) which corrections (spelling, grammar, punctuation, wrong words, tense), (4) the spelling: the writer's own,
British or American (the words below are changed by code, never in a name, a quotation, a citation or a web address). In
the margin there is only what is to be checked, at its place: no note about the app (his 01:41 rule, "nothing extra").
An app from before 7.8 asks nothing and gets 7.7's way: tracked, notes in the margin, every correction, the writer's spelling.
This module reads and writes the file; it never talks to the network or the writer (server/app.py does, and decides which
changes are taken: a change that touches a figure, a year, a "not", a name, a citation or a quotation is never made).

THE RULES IT KEEPS:
  - only the text of ordinary runs is changed: a run inside a field (a reference manager's citation, a page number, a
    contents line), a hyperlink, a tracked change already there, or a run holding more than its words (a tab, a break, a
    symbol) is never edited, and a change that would touch one is left out;
  - a change is made from the end of a paragraph to its start, so each one lands where it was found;
  - the file's own parts (styles, numbering, headers, pictures, tables) are written back as they came.
"""
import copy
import difflib
import re
from datetime import datetime, timezone

from docx import Document
from docx.oxml.ns import qn

AUTHOR = "Academic-Home"                         # who made each tracked change and note (Word asks every one for its author)
INITIALS = "AH"
MAX_PARAS = 1200
WORDS = ("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN")
_HEAD_RX = re.compile(r"^(?:CHAPTER\s+(?:%s|\d{1,2})\b|(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+\S)" % "|".join(WORDS), re.I)
_REFS_RX = re.compile(r"^\s*(?:references?|reference\s+list|bibliography|works\s+cited|list\s+of\s+references)\s*:?\s*$", re.I)
_CAP_RX = re.compile(r"^\s*(?:table|figure|fig\.|chart|graph)\s+\d", re.I)


class CorrectError(ValueError):
    """something the person should be told (its message is for them)"""


# ---------------------------------------------------------------- reading
def _segments(p_el):
    """The paragraph's text, piece by piece in order: [(run or None, t element or None, text, editable)]. Deleted text is
    left out (it isn't seen); a field's code is left out and its shown result is kept but not editable."""
    out, field = [], 0

    def walk(el, editable):
        nonlocal field
        for ch in el:
            tag = ch.tag
            if tag == qn("w:r"):
                run(ch, editable)
            elif tag in (qn("w:del"), qn("w:moveFrom")):
                continue
            elif tag in (qn("w:hyperlink"), qn("w:ins"), qn("w:moveTo"), qn("w:fldSimple"), qn("w:smartTag"), qn("w:customXml"), qn("w:sdt"), qn("w:sdtContent")):
                walk(ch, False)
            elif tag == qn("w:pPr"):
                continue

    def run(r, editable):
        nonlocal field
        kids = [k for k in r if k.tag != qn("w:rPr")]
        texty = [k for k in kids if k.tag in (qn("w:t"), qn("w:tab"), qn("w:br"), qn("w:cr"), qn("w:noBreakHyphen"), qn("w:softHyphen"), qn("w:sym"))]
        for k in kids:
            if k.tag == qn("w:fldChar"):
                kind = k.get(qn("w:fldCharType"))
                field = field + 1 if kind == "begin" else max(0, field - 1) if kind == "end" else field
        ok = editable and field == 0 and len(texty) == 1 and texty[0].tag == qn("w:t") and not any(k.tag in (qn("w:instrText"), qn("w:fldChar")) for k in kids)
        for k in kids:
            if k.tag == qn("w:t"):
                out.append((r, k, k.text or "", ok))
            elif k.tag == qn("w:tab"):
                out.append((r, None, "\t", False))
            elif k.tag in (qn("w:br"), qn("w:cr")):
                out.append((r, None, "\n", False))
            elif k.tag == qn("w:noBreakHyphen"):
                out.append((r, None, "-", False))
    walk(p_el, True)
    return out


def _style(p):
    try:
        return (p.style.name or "").strip()
    except Exception:
        return ""


def _bold(p):
    rs = [r for r in p.runs if r.text.strip()]
    return bool(rs) and all(bool(r.bold) or bool(getattr(r.style.font, "bold", False)) for r in rs)


def read(path):
    """The paragraphs of the body, in order: [{i, p, text, segs, style, head (0, or 1..3), number, chapter, kind}]."""
    try:
        doc = Document(path)
    except Exception:
        raise CorrectError("That file couldn’t be opened as a Word document. Save it as .docx in Word, then try again.")
    paras, chapter, in_refs, named = [], 0, False, False
    for k, p in enumerate(doc.paragraphs[:MAX_PARAS]):
        segs = _segments(p._p)
        text = "".join(s[2] for s in segs)
        st = _style(p)
        t = text.strip()
        head, number = 0, ""
        m = re.match(r"heading\s*(\d)", st, re.I)
        if m:
            head = max(1, min(3, int(m.group(1))))
        elif st.lower() == "title":
            head = 1
        elif t and len(t) <= 140 and not t.endswith((".", ":", ";", ",")) and _HEAD_RX.match(t) and (_bold(p) or t.isupper()):
            head = 1 if re.match(r"^CHAPTER\b", t, re.I) else 2
        if head:
            mm = re.match(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s", t)
            number = mm.group(1) if mm else ""
            cm = re.match(r"^CHAPTER\s+(%s|\d{1,2})\b" % "|".join(WORDS), t, re.I)
            if cm:
                w = cm.group(1).upper()
                chapter, named = (WORDS.index(w) + 1 if w in WORDS else int(w)), True
            elif number and not named:                   # a work without "CHAPTER …" headings: "3.1 Study Design" is chapter three
                chapter = int(number.split(".")[0]) or chapter
            in_refs = bool(_REFS_RX.match(t))
        elif _REFS_RX.match(t) and len(t) < 40:
            in_refs, head = True, 2
        kind = "head" if head else ("empty" if not t else "toc" if st.lower().startswith("toc") else "caption" if _CAP_RX.match(t) or st.lower() == "caption"
                                     else "ref" if in_refs else "body")
        paras.append({"i": k, "p": p, "text": text, "segs": segs, "style": st, "head": head, "number": number, "chapter": chapter, "named": named, "kind": kind})
    return doc, paras


def plain(doc, paras, now=False):
    """The whole work as plain text, its tables as tab-separated rows where they stand (for the statistics check); NOW:
    as it reads with its changes made"""
    body = doc.element.body
    by_el = {x["p"]._p: x for x in paras}
    out = []
    for el in body.iterchildren():
        if el.tag == qn("w:p") and el in by_el:
            out.append(visible_text(by_el[el]) if now else by_el[el]["text"])
        elif el.tag == qn("w:tbl"):
            for tr in el.iter(qn("w:tr")):
                cells = []
                for tc in tr.iter(qn("w:tc")):
                    cells.append(" ".join("".join(t.text or "" for t in pp.iter(qn("w:t"))) for pp in tc.iter(qn("w:p"))).strip())
                out.append("\t".join(cells))
    return "\n".join(out)


# ---------------------------------------------------------------- checks made by code
def _num(n):
    return [int(x) for x in n.split(".")] if n else []


def numbering_notes(paras):
    """[(paragraph, words)]: a heading number that skips one, comes twice, goes backwards, or stands in another chapter"""
    notes, seen, last = [], {}, {}
    for x in paras:
        if x["kind"] != "head" or not x["number"]:
            continue
        n, key = _num(x["number"]), x["number"]
        if key in seen:
            notes.append((x, f"{key} is used twice: it is also the number of “{seen[key][:60]}”."))
            continue
        seen[key] = x["text"].strip()
        if x["named"] and x["chapter"] and n and n[0] != x["chapter"]:
            name = WORDS[x["chapter"] - 1].lower() if x["chapter"] <= 10 else str(x["chapter"])
            notes.append((x, f"{key} stands in chapter {name}: its number says chapter {n[0]}."))
        if len(n) < 2:
            continue
        parent, prev = tuple(n[:-1]), last.get(tuple(n[:-1]))
        if prev is not None:
            was = ".".join(map(str, parent + (prev,)))
            if n[-1] <= prev:
                notes.append((x, f"{key} comes after {was}: the numbers go backwards here."))
            elif n[-1] > prev + 1:
                notes.append((x, f"{key} comes after {was}: {'.'.join(map(str, parent + (prev + 1,)))} is missing."))
        last[parent] = n[-1]
    return notes


_PLAN_N = re.compile(r"\b(?:sample\s+size\s+(?:of\s+|was\s+|is\s+|will\s+be\s+)?(?:n\s*=\s*)?|a\s+total\s+of\s+|(?:n|N)\s*=\s*)(\d{2,5})\b(?!\s*%)")
_GOT_N = re.compile(r"\b(?:of\s+the\s+|all\s+|a\s+total\s+of\s+)?(\d{2,5})\s+(?:respondents|participants|students|questionnaires|nurses|patients|people)\b(?![^.]*\b(?:were\s+)?(?:distributed|issued|sent|given\s+out)\b)", re.I)


def sample_notes(paras):
    """the sample chapter three plans against the number chapter four counts (a response rate when it is fewer)"""
    three = " ".join(x["text"] for x in paras if x["chapter"] == 3 and x["kind"] == "body")
    four = " ".join(x["text"] for x in paras if x["chapter"] == 4 and x["kind"] in ("body", "caption"))
    if not three or not four:
        return []
    m = _PLAN_N.search(three)
    if not m:
        return []
    planned = int(m.group(1))
    counts = [int(g) for g in _GOT_N.findall(four)]
    counts += [int(g) for g in re.findall(r"\((?:N|n)\s*=\s*(\d{2,5})\)", four)]
    counts = [c for c in counts if 10 <= c <= 100000]
    if not counts:
        return []
    got = max(set(counts), key=counts.count)
    if got == planned:
        return []
    first4 = next((x for x in paras if x["chapter"] == 4 and x["kind"] == "body"), None)
    if not first4:
        return []
    if got < planned:
        return [(first4, f"Chapter three plans a sample of {planned}; chapter four counts {got}, a response rate of {got / planned * 100:.1f}%. Say so at the start of chapter four.")]
    return [(first4, f"Chapter three plans a sample of {planned}, but chapter four counts {got}, more than were planned: check which is right.")]


_FUTURE = re.compile(r"\b(?:will|shall)\s+(?:be\s+)?[a-z]+(?:ed|en|t)\b|\bwill\s+(?:be\s+)?(?:used|done|given|taken|made|sought|obtained|collected|analysed|analyzed|selected|recruited|included|excluded|employed|adopted|conducted|carried|entered|coded|presented|computed|calculated|kept|stored|administered|distributed|explained|informed|assured|protected|destroyed)\b", re.I)


def future_sentences(paras):
    """chapter three's sentences in the future tense (a finished study reports what was done): [(paragraph, start, sentence)]"""
    out = []
    for x in paras:
        if x["chapter"] != 3 or x["kind"] != "body":
            continue
        t = x["text"]
        for m in re.finditer(r"[^.!?]+[.!?]?", t):
            s = m.group(0)
            if _FUTURE.search(s) and not re.search(r"\b(?:future|further)\s+(?:research|studies|study)\b", s, re.I):
                lead = len(s) - len(s.lstrip())
                out.append((x, m.start() + lead, s.strip()))
    return out


# ---------------------------------------------------------------- the smallest change
_TOK = re.compile(r"\s+|[A-Za-z0-9’']+|[^\sA-Za-z0-9’']")


def smallest(old, new):
    """[(start, end, text)] in OLD: the smallest changes that make NEW of it, word by word"""
    a, b = _TOK.findall(old), _TOK.findall(new)
    pos, at = [], 0
    for t in a:
        pos.append(at)
        at += len(t)
    pos.append(at)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        out.append((pos[i1], pos[i2], "".join(b[j1:j2])))
    return out


# ---------------------------------------------------------------- 7.8: what is never touched, and British or American spelling
# A quotation keeps its words (even its mistakes), a citation its letters, a web or email address its spelling.
_QUOTE_RX = re.compile(r"“[^”\n]{1,2000}”|\"[^\"\n]{1,2000}\"")
_CITE_RX = re.compile(r"\([^()]*\b(?:1[5-9]|20)\d{2}[a-z]?\b[^()]*\)|\[[\d,\s–-]+\]")
_ADDR_RX = re.compile(r"\S*(?:://|www\.|@)\S*|\b[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|edu|gov|int|io|ac|uk|gh|ng|za|ke|info)\b\S*", re.I)


def protected(text, cites=True):
    """[(start, end)]: the quotations, citations (unless CITES is False) and web or email addresses of TEXT"""
    return [m.span() for rx in ((_QUOTE_RX, _CITE_RX, _ADDR_RX) if cites else (_QUOTE_RX, _ADDR_RX)) for m in rx.finditer(text or "")]


def in_protected(spans, start, end):
    return any(start < b and a < max(end, start + 1) for a, b in spans)


# The words below are written one way in British and another in American English. A word not listed here is never changed by
# code (the writer may still fix a misspelling the person asked for, in the chosen spelling). Left out on purpose: words
# that are one thing in one sense and another in the other (program/programme, meter (a device)/metre, practice (a noun),
# licence (a noun), cheque, tyre, storey, draught, rigor mortis), plural nouns spelt like a verb ("analyses", "paralyses"),
# and what both write (judgement, focused, dialogue).
_ISE_STEMS = ("agon antagon apolog author capital categor central character civil colon commercial computer conceptual "
              "contextual custom decentral democrat desensit digit dramat econom emphas energ familiar fertil final formal "
              "general global harmon hospital human hypothes ideal immobil immun industrial institutional internal item jeopard "
              "legal local marginal maxim memor minim mobil modern monopol neutral normal operational optim organ patron penal "
              "personal polar popular priorit privat random rational real recogn revolution sanit scrutin sensit social special "
              "standard steril stigmat subsid summar symbol sympath synchron synthes theor trivial urban util vandal vapor victim "
              "visual vocal western catheter").split()
_ISE_ENDS = ("ise", "ised", "ises", "ising", "isation", "isations", "isational", "iser", "isers", "isable")
_PAIRS = """
behaviour behavior behaviours behaviors behavioural behavioral behaviourally behaviorally colour color colours colors
coloured colored colourful colorful colouring coloring favour favor favours favors favoured favored favourable favorable
favourably favorably unfavourable unfavorable favourite favorite favourites favorites honour honor honours honors honoured
honored honourable honorable humour humor labour labor labours labors laboured labored labourer laborer labourers laborers
neighbour neighbor neighbours neighbors neighbouring neighboring neighbourhood neighborhood neighbourhoods neighborhoods
rumour rumor rumours rumors vigour vigor tumour tumor tumours tumors odour odor odours odors flavour flavor flavours flavors
flavoured flavored harbour harbor endeavour endeavor endeavours endeavors endeavoured endeavored armour armor demeanour
demeanor vapour vapor vapours vapors fervour fervor candour candor savour savor clamour clamor valour valor saviour savior
splendour splendor
centre center centres centers centred centered centring centering epicentre epicenter litre liter litres liters millilitre
milliliter millilitres milliliters decilitre deciliter decilitres deciliters kilometre kilometer kilometres kilometers
centimetre centimeter centimetres centimeters millimetre millimeter millimetres millimeters fibre fiber fibres fibers calibre
caliber sombre somber spectre specter lustre luster manoeuvre maneuver manoeuvres maneuvers theatre theater theatres theaters
meagre meager
anaemia anemia anaemic anemic anaesthesia anesthesia anaesthetic anesthetic anaesthetics anesthetics haemoglobin hemoglobin
haemorrhage hemorrhage haemorrhages hemorrhages haemorrhagic hemorrhagic haematology hematology haematological hematological
haematoma hematoma haemodialysis hemodialysis haemolysis hemolysis haemophilia hemophilia leukaemia leukemia paediatric
pediatric paediatrics pediatrics paediatrician pediatrician paediatricians pediatricians gynaecology gynecology
gynaecological gynecological gynaecologist gynecologist orthopaedic orthopedic orthopaedics orthopedics oesophagus esophagus
oesophageal esophageal oestrogen estrogen foetus fetus foetuses fetuses foetal fetal oedema edema diarrhoea diarrhea
caesarean cesarean faeces feces faecal fecal aetiology etiology ischaemia ischemia ischaemic ischemic septicaemia septicemia
hypoglycaemia hypoglycemia hyperglycaemia hyperglycemia glycaemic glycemic normoglycaemia normoglycemia encyclopaedia
encyclopedia anaesthetise anesthetize anaesthetised anesthetized
travelled traveled travelling traveling traveller traveler travellers travelers modelled modeled modelling modeling labelled
labeled labelling labeling cancelled canceled cancelling canceling counselling counseling counsellor counselor counsellors
counselors counselled counseled signalling signaling signalled signaled fuelled fueled fuelling fueling levelled leveled
levelling leveling totalled totaled totalling totaling channelled channeled channelling channeling marvellous marvelous
jewellery jewelry enrolment enrollment enrolments enrollments fulfil fulfill fulfils fulfills fulfilment fulfillment skilful
skillful wilful willful instalment installment instalments installments distil distill instil instill
defence defense defences defenses offence offense offences offenses pretence pretense ageing aging grey gray sceptical
skeptical sceptic skeptic sceptics skeptics scepticism skepticism artefact artifact artefacts artifacts mould mold moulds
molds mouldy moldy plough plow cosy cozy pyjamas pajamas aluminium aluminum catalogue catalog catalogues catalogs catalogued
cataloged analyse analyze analysed analyzed analysing analyzing paralyse paralyze paralysed paralyzed dialyse dialyze
dialysed dialyzed catalyse catalyze catalysed catalyzed hydrolyse hydrolyze hydrolysed hydrolyzed
"""
# only toward American: British writes these two ways, American one (and "metre" is always the unit)
_TO_AMERICAN_ONLY = """
licence license licences licenses practise practice practised practiced practises practices practising practicing judgement
judgment judgements judgments acknowledgement acknowledgment acknowledgements acknowledgments metre meter metres meters
"""


def _spelling_tables():
    """(to American, to British): every pair both ways, the -ise words in all their forms, and a few toward American only"""
    am = {}
    for stem in _ISE_STEMS:
        for end in _ISE_ENDS:
            am[stem + end] = stem + end.replace("is", "iz", 1)
    words = _PAIRS.split()
    for k in range(0, len(words) - 1, 2):
        am[words[k]] = words[k + 1]
    br = {a: b for b, a in am.items()}
    only = _TO_AMERICAN_ONLY.split()
    for k in range(0, len(only) - 1, 2):
        am[only[k]] = only[k + 1]
    return am, br


TO_AMERICAN, TO_BRITISH = _spelling_tables()
_LETTERS = re.compile(r"[A-Za-z]+")


def _sentence_start(text, s):
    before = text[:s].rstrip()
    return not before or before[-1] in ".!?:\n\t"


def spelling_edits(text, style, skip=None):
    """[(start, end, new)]: the words of TEXT written in the other spelling, put in STYLE ('british' or 'american'), each
    word's capitals kept. Never a word in a quotation, a citation or an address, a word in capitals, nor a capitalised word
    inside a sentence (a name: "World Health Organization"), nor one that starts a sentence and a name ("Centers for Disease
    Control …": a capital among the next three words)."""
    table = TO_BRITISH if style == "british" else TO_AMERICAN if style == "american" else None
    if not table or not text:
        return []
    spans = protected(text) if skip is None else skip
    out = []
    for m in _LETTERS.finditer(text):
        w = m.group(0)
        new = table.get(w.lower())
        if not new:
            continue
        s, e = m.span()
        if in_protected(spans, s, e):
            continue
        if (s and text[s - 1] in "'’" and s > 1 and text[s - 2].isalpha()) or (e < len(text) and (text[e].isalnum() or text[e] == "_")):
            continue                                     # part of a longer word or a contraction
        if w.islower():
            out.append((s, e, new))
        elif w[0].isupper() and w[1:].islower() and _sentence_start(text, s):
            nxt = re.findall(r"[A-Za-z]+", text[e:e + 60])[:3]
            if any(x[0].isupper() for x in nxt):
                continue
            out.append((s, e, new[0].upper() + new[1:]))
    return out


_VARIETY_RULES = (                                       # (British form, American form) as patterns: for a fix the writer proposes
    (re.compile(r"^(\w{2,})our(s|ed|ing|able|ably|ite|ites|hood|hoods|er|ers|al|ally|ful)?$"), r"\1or\2"),
    (re.compile(r"^(\w{3,})is(e|ed|es|ing|ation|ations|ational|er|ers|able)$"), r"\1iz\2"),
    (re.compile(r"^(\w{2,})ys(e|ed|ing)$"), r"\1yz\2"),
    (re.compile(r"^(\w{3,})re(s|d)?$"), r"\1er\2"),
    (re.compile(r"^(\w*?)(?:ae|oe)(\w+)$"), r"\1e\2"),
    (re.compile(r"^(\w{2,}[aeiou])ll(ed|ing|er|ers|or|ors)$"), r"\1l\2"),
    (re.compile(r"^(\w{2,})ence(s)?$"), r"\1ense\2"),
    (re.compile(r"^(\w{3,}(?:gram|log))(?:me|ue)(s)?$"), r"\1\2"),
)


def _variety(a, b):
    """'american' when the word B is the American spelling of the British A, 'british' the other way, '' neither"""
    a, b = a.lower(), b.lower()
    if a == b:
        return ""
    if TO_AMERICAN.get(a) == b:
        return "american"
    if TO_BRITISH.get(a) == b:
        return "british"
    for rx, rep in _VARIETY_RULES:
        if len(a) >= 5 and rx.match(a) and rx.sub(rep, a) == b:
            return "american"
        if len(b) >= 5 and rx.match(b) and rx.sub(rep, b) == a:
            return "british"
    return ""


def spelling_swap(frm, to):
    """the set of directions ('american', 'british') in which TO only changes the spelling variety of FRM's words"""
    a, b = _LETTERS.findall(frm or ""), _LETTERS.findall(to or "")
    out = set()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [x.lower() for x in a], [x.lower() for x in b], autojunk=False).get_opcodes():
        if op == "replace" and i2 - i1 == j2 - j1:
            for x, y in zip(a[i1:i2], b[j1:j2]):
                d = _variety(x, y)
                if d:
                    out.add(d)
    return out


# ---------------------------------------------------------------- writing: tracked changes, notes in the margin when asked for
class Marker:
    def __init__(self, doc):
        self.doc = doc
        ids = [int(e.get(qn("w:id"))) for e in doc.element.body.iter() if e.tag in (qn("w:ins"), qn("w:del")) and (e.get(qn("w:id")) or "").isdigit()]
        self.next_id = (max(ids) + 1) if ids else 9001
        self.when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.made = 0
        self.notes = 0
        self.marks = []                                  # the w:ins and w:del made here (and only these are ever accepted)
        self.done = []                                   # what was changed: {i, s, e, old, new, why}

    def _mark(self, tag):
        el = self.doc.element.makeelement(qn(tag), {})
        el.set(qn("w:id"), str(self.next_id))
        el.set(qn("w:author"), AUTHOR)
        el.set(qn("w:date"), self.when)
        self.next_id += 1
        self.marks.append(el)
        return el

    @staticmethod
    def _split(run, t, k):
        """splits RUN (one w:t, T) at character K: returns (left run, right run); K at an end returns the run itself"""
        text = t.text or ""
        if k <= 0 or k >= len(text):
            return (None, run) if k <= 0 else (run, None)
        left = copy.deepcopy(run)
        lt = next(e for e in left if e.tag == qn("w:t"))
        lt.text = text[:k]
        lt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = text[k:]
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        run.addprevious(left)
        return left, run

    def change(self, para, edits):
        """makes EDITS [(start, end, new text[, why])] in PARA as tracked changes; returns how many were made (an edit that
        touches anything but ordinary words is left out). Each one made is kept in self.done, for the person to see."""
        segs = _segments(para["p"]._p)
        made = 0
        text0 = para.get("text") or ""
        for ed in sorted(edits, key=lambda x: (-x[0], -x[1])):
            s, e, new = ed[0], ed[1], ed[2]
            why = ed[3] if len(ed) > 3 else ""
            if s >= e and not new:
                continue
            # the pieces under [s, e) (an insertion: the piece it goes into, or the one before it)
            at, pieces = 0, []
            for seg in segs:
                a, b = at, at + len(seg[2])
                at = b
                if (s < b and e > a) or (s == e and a <= s <= b and seg[3]):
                    pieces.append((seg, a, b))
                    if s == e:
                        break
            if not pieces or not all(p[0][3] for p in pieces):
                continue
            if len({p[0][0].getparent() for p in pieces}) != 1:
                continue
            first, last = pieces[0], pieces[-1]
            if s == e:                                   # only words put in
                run, t = first[0][0], first[0][1]
                k = s - first[1]
                left, right = self._split(run, t, k)
                anchor = left if left is not None else None
                ins = self._mark("w:ins")
                nr = copy.deepcopy(run)
                for ch in list(nr):
                    if ch.tag != qn("w:rPr"):
                        nr.remove(ch)
                nt = nr.makeelement(qn("w:t"), {})
                nt.text = new
                nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                nr.append(nt)
                ins.append(nr)
                if anchor is not None:
                    anchor.addnext(ins)
                else:
                    right.addprevious(ins)
                made += 1
                self.done.append({"i": para.get("i"), "s": s, "e": e, "old": text0[s:e], "new": new, "why": why})
                segs = _segments(para["p"]._p)
                continue
            # split the first and the last run at the edges of the change
            r0, t0 = first[0][0], first[0][1]
            _l, r0b = self._split(r0, t0, s - first[1])
            if last is first:
                rl, tl = r0b, next(x for x in r0b if x.tag == qn("w:t"))
                rlb, _r = self._split(rl, tl, e - max(s, first[1]))
                runs = [rlb]
            else:
                rl, tl = last[0][0], last[0][1]
                rlb, _r = self._split(rl, tl, e - last[1])
                mids = [p[0][0] for p in pieces[1:-1]]
                runs = [r0b] + mids + [rlb]
            runs = [r for r in runs if r is not None]
            if not runs:
                continue
            dele = self._mark("w:del")
            runs[0].addprevious(dele)
            for r in runs:
                for t in r.findall(qn("w:t")):
                    t.tag = qn("w:delText")
                    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                dele.append(r)
            if new:
                ins = self._mark("w:ins")
                nr = copy.deepcopy(runs[0])
                for ch in list(nr):
                    if ch.tag != qn("w:rPr"):
                        nr.remove(ch)
                nt = nr.makeelement(qn("w:t"), {})
                nt.text = new
                nt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                nr.append(nt)
                ins.append(nr)
                dele.addnext(ins)
            made += 1
            self.done.append({"i": para.get("i"), "s": s, "e": e, "old": text0[s:e], "new": new, "why": why})
            segs = _segments(para["p"]._p)
        self.made += made
        return made

    def note(self, para, words):
        """a note in the margin on PARA (its first words), only where the person chose notes in the margin; False when the
        paragraph has no words of its own to hang it on"""
        runs = [r for r in para["p"].runs if r.text.strip()]
        if not runs:
            return False
        try:
            self.doc.add_comment(runs[:1], text=words, author=AUTHOR, initials=INITIALS)
            self.notes += 1
            return True
        except Exception:
            return False

    def accept(self):
        """makes the changes made here (a clean copy, when the person chose the changes already made): its deletions go, its
        insertions become ordinary words. The person's own tracked changes, if the file has any, stay as they were."""
        for el in self.marks:
            parent = el.getparent()
            if parent is None:
                continue
            if el.tag == qn("w:del"):
                parent.remove(el)
            elif el.tag == qn("w:ins"):
                for ch in list(el):
                    el.addprevious(ch)
                parent.remove(el)
        self.marks = []


def visible_text(para):
    """the paragraph's words as they read now (deleted words out, put-in words in): for checking what was made"""
    out = []
    for el in para["p"]._p.iter():
        if el.tag == qn("w:t"):
            anc, skip = el.getparent(), False
            while anc is not None and anc is not para["p"]._p:
                if anc.tag in (qn("w:del"), qn("w:moveFrom")):
                    skip = True
                    break
                anc = anc.getparent()
            if not skip:
                out.append(el.text or "")
        elif el.tag == qn("w:tab"):
            out.append("\t")
    return "".join(out)

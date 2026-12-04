"""Academic-Home 7.5: Finish my research (the owner, 3 Dec 2026 01:11: "I want the research to be finally cleaned and to be
automatically correct it's after it's completed for example, from future tense to past tense").

A proposal written in the app (chapters one to three, its abstract and appendices) and its results and discussion
(chapters four and five) become one final report:
  - a sentence of the proposal that tells what WILL be done is put as a completed study reports it ("Data will be collected"
    -> "Data were collected"); the writer only proposes the new wording: verbs() takes it only when every word that is not
    a verb's helping word is the same, in the same order (a verb's own form may change: "collect" -> "collected",
    "seek" -> "sought"); so no figure, name, citation or claim can change. A sentence whose new wording doesn't pass stays
    as it was and is said;
  - "Organisation of the study" is written again by code for five chapters (no fact in it);
  - the abstract: the proposal's introduction and aim, its methodology put in the past, a results part written from chapter
    four whose every figure must stand in chapter four, chapter five's conclusion;
  - one reference list (the same paper once);
  - what doesn't agree is said for the person to check (the planned sample and the people counted; the objectives; the
    title; the kind of study).
Nothing here calls the AI: the prompts and checks are here, the calls in app.py.
"""
import re

# ---------------------------------------------------------------- the words of a verb that may change
AUX = {"will", "shall", "would", "be", "been", "being", "is", "are", "was", "were", "am", "has", "have", "had", "can", "could", "may", "might",
       "going", "does", "do", "did"}
# irregular past forms and participles -> the verb itself
IRREG = {
    "sought": "seek", "gave": "give", "given": "give", "took": "take", "taken": "take", "chose": "choose", "chosen": "choose", "drew": "draw",
    "drawn": "draw", "made": "make", "sent": "send", "held": "hold", "met": "meet", "kept": "keep", "told": "tell", "found": "find", "wrote": "write",
    "written": "write", "ran": "run", "began": "begin", "begun": "begin", "became": "become", "brought": "bring", "bought": "buy", "thought": "think",
    "taught": "teach", "left": "leave", "led": "lead", "built": "build", "spent": "spend", "got": "get", "gotten": "get", "saw": "see", "seen": "see",
    "knew": "know", "known": "know", "went": "go", "gone": "go", "came": "come", "said": "say", "paid": "pay", "laid": "lay", "sat": "sit",
    "stood": "stand", "understood": "understand", "undertook": "undertake", "undertaken": "undertake", "withdrew": "withdraw",
    "withdrawn": "withdraw", "shown": "show", "showed": "show", "chosen": "choose", "spoke": "speak", "spoken": "speak", "fed": "feed",
    "felt": "feel", "heard": "hear", "lost": "lose", "meant": "mean", "read": "read", "set": "set", "put": "put", "cut": "cut", "let": "let",
    "sold": "sell", "won": "win", "wore": "wear", "worn": "wear", "drove": "drive", "driven": "drive", "rode": "ride", "rose": "rise",
    "risen": "rise", "fell": "fall", "fallen": "fall", "forgot": "forget", "forgotten": "forget", "forbade": "forbid", "forbidden": "forbid",
    "overcame": "overcome", "underwent": "undergo", "undergone": "undergo", "upheld": "uphold", "oversaw": "oversee", "overseen": "oversee",
    "foresaw": "foresee", "sped": "speed", "dealt": "deal", "sought-after": "seek-after", "was": "be", "were": "be"}
# words a final report may use where the proposal named itself
SWAP = {"proposal": "study", "report": "study", "research": "study"}
_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*|\d+(?:[.,]\d+)*%?")
FUTURE = re.compile(r"\b(?:will|shall)\b|\b(?:is|are|am)\s+going\s+to\b", re.I)


def _canon(w):
    """a word's own stem: "collected", "collecting", "collects" -> "collect"; "planned" -> "plan"; "studied" -> "study";
    "sought" -> "seek" (only for telling the same word in another tense; never shown)"""
    w = w.lower().replace("’", "'")
    if w in IRREG:
        w = IRREG[w]
    if w[:1].isdigit():
        return w
    for suf in ("ying", "ied", "ies"):
        if w.endswith(suf) and len(w) > 4:
            return w[:-len(suf)] + ("y" if suf != "ying" else "y")
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= (2 if suf == "ed" else 3):
            b = w[:-len(suf)]
            if len(b) >= 3 and b[-1] == b[-2] and b[-1] not in "ls":
                b = b[:-1]                                  # planned -> plan
            return b.rstrip("e") or b
    return w.rstrip("e") or w


def content(sentence):
    """the words of a sentence that are not a verb's helping words, as stems, in order"""
    t = re.sub(r"\b(is|are|am)\s+going\s+to\b", "will", str(sentence or ""), flags=re.I)
    out = []
    for m in _WORD.finditer(t):
        w = m.group(0)
        if w.lower() in AUX:
            continue
        c = _canon(w)
        out.append(SWAP.get(c, c))
    return out


def verbs_only(old, new):
    """True when the new wording changes nothing but tenses: every other word the same, in the same order (and nothing
    added or taken away)"""
    if not new or not str(new).strip():
        return False
    a, b = content(old), content(new)
    if a == b:
        return True
    # "to" may go with "going to" / "is to be"; nothing else
    a2, b2 = [x for x in a if x != "to"], [x for x in b if x != "to"]
    return a2 == b2 and abs(len(a) - len(b)) <= 2


# ---------------------------------------------------------------- the sentences told in the future
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(])")


def _chapter(s):
    n = str(s.get("number") or "")
    m = re.match(r"(\d+)\.", n)
    if m:
        return int(m.group(1))
    h = str(s.get("heading") or "").upper()
    for k, w in ((1, "ONE"), (2, "TWO"), (3, "THREE"), (4, "FOUR"), (5, "FIVE")):
        if h.startswith("CHAPTER " + w):
            return k
    return 0


def is_organisation(s):
    return bool(re.search(r"\borgani[sz]ation\s+of\s+the\s+(?:study|proposal|work|report)\b", str(s.get("heading") or ""), re.I))


def future_sentences(sections):
    """[(section index, paragraph index, sentence index, sentence)] for every sentence in chapters one and three that is
    told in the future (chapter two reviews other work: it stays as written; "Organisation of the study" is written again)"""
    out = []
    for si, s in enumerate(sections):
        if _chapter(s) not in (1, 3) or is_organisation(s) or s.get("kind") == "list":
            continue
        for pi, para in enumerate(str(s.get("text") or "").split("\n")):
            for ki, snt in enumerate(_SENT.split(para) if para.strip() else []):
                if FUTURE.search(snt) and len(snt) < 1200:
                    out.append((si, pi, ki, snt))
    return out


TENSE_SYSTEM = ("This research has been carried out and its results are written. You put sentences of its PROPOSAL as the "
                "FINAL REPORT of the completed study states them: what was planned and done in the past tense (\"Data will be "
                "collected\" -> \"Data were collected\"; \"The researcher will seek approval\" -> \"The researcher sought approval\"); "
                "what the study's findings may do now in the present (\"The findings will help nurses\" -> \"The findings can help "
                "nurses\"); what is still to come may stay in the future (\"The findings will be shared with the hospital\"). Change "
                "ONLY the verbs and their helping words. Keep every other word, number, name, symbol and citation exactly as it is, "
                "in the same order: do not reword, shorten, join or split sentences, and do not add anything. Reply with JSON only: "
                "{\"s\": [{\"n\": 1, \"t\": \"the sentence\"}, …]}, one item for each numbered sentence, in order.")


def tense_user(batch):
    return "SENTENCES:\n" + "\n".join("%d. %s" % (i + 1, s) for i, s in enumerate(batch))


def read_tense(raw, batch):
    """the writer's answer -> [new or None] for each sentence of the batch (None = keep the sentence as it was)"""
    import json
    t = str(raw or "")
    a, b = t.find("{"), t.rfind("}")
    try:
        obj = json.loads(t[a:b + 1]) if a >= 0 and b > a else {}
    except ValueError:
        obj = {}
    got = {}
    for it in obj.get("s") if isinstance(obj.get("s"), list) else []:
        try:
            n = int(it.get("n"))
        except (TypeError, ValueError, AttributeError):
            continue
        if 1 <= n <= len(batch) and isinstance(it.get("t"), str):
            got[n - 1] = re.sub(r"\s+", " ", it["t"]).strip()
    return [got.get(i) if got.get(i) and verbs_only(batch[i], got.get(i)) else None for i in range(len(batch))]


def put_back(sections, found, new):
    """the sections with each sentence that has a new wording put in its place"""
    out = [dict(s) for s in sections]
    by = {}
    for (si, pi, ki, _old), w in zip(found, new):
        if w:
            by.setdefault(si, {}).setdefault(pi, {})[ki] = w
    for si, paras in by.items():
        ps = str(out[si].get("text") or "").split("\n")
        for pi, sents in paras.items():
            if pi >= len(ps):
                continue
            parts = _SENT.split(ps[pi])
            for ki, w in sents.items():
                if ki < len(parts):
                    parts[ki] = w
            ps[pi] = " ".join(parts)
        out[si]["text"] = "\n".join(ps)
    return out


def organisation(kind="quant"):
    """"Organisation of the study" for a completed study of five chapters (no fact about the study: its shape only)"""
    four = ("Chapter Four presents the results, the themes found in the participants’ own words under each objective" if kind == "qual"
            else "Chapter Four presents the results, with the tables and figures of the data under each objective")
    return ("This study is organised into five chapters. Chapter One introduces the study: its background, the problem, its "
            "objectives and research questions, its significance and its scope. Chapter Two reviews the literature related to the "
            "objectives. Chapter Three describes the methods by which the study was carried out. " + four + ". Chapter Five "
            "discusses the findings beside earlier studies and gives the conclusion and the recommendations.")


# ---------------------------------------------------------------- the abstract
def abstract_results_system(kind="quant"):
    what = ("the themes found and what the participants described" if kind == "qual" else "the main findings, with their key figures")
    return ("You write the RESULTS part of the abstract of a completed study, from its CHAPTER FOUR below and nothing else: two to "
            "four sentences giving " + what + ", objective by objective, in the past tense. Every figure must be copied exactly "
            "as CHAPTER FOUR gives it (the same number, the same decimals, the same %); add no figure, test, name or claim that "
            "CHAPTER FOUR doesn't state. Formal academic English, the third person, no citations, no heading, no quotation marks. "
            "Reply with the sentences only.")


_NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")


def figures_ok(text, source):
    """every number in the text stands, as written, in the source (no figure of its own)"""
    have = set(_NUM.findall(str(source or "")))
    return all(n in have for n in _NUM.findall(str(text or "")))


# ---------------------------------------------------------------- the references, once
def _ref_key(r):
    doi = str(r.get("doi") or "").lower().strip()
    if not doi:
        m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", str(r.get("url") or "") + " " + str(r.get("text") or ""), re.I)
        doi = m.group(0).lower().rstrip(".,;)") if m else ""
    if doi:
        return "doi:" + doi
    t = re.sub(r"[^a-z0-9 ]", "", re.sub(r"[*_]", "", str(r.get("text") or "")).lower())
    return "t:" + " ".join(t.split()[:14])


def merge_refs(first, second, numbered=False):
    """the proposal's list and the results' list as one (the same paper once); author-date: by the first word, as the
    lists are; numbered: in the order first cited (the proposal's, then the ones new in chapter five)"""
    seen, out = set(), []
    for r in list(first or []) + list(second or []):
        if not isinstance(r, dict) or not (r.get("text") or "").strip():
            continue
        k = _ref_key(r)
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    if not numbered:
        out.sort(key=lambda r: re.sub(r"[^a-z]", "", re.sub(r"[*_]", "", str(r.get("text") or "")).lower())[:40])
    return out


# ---------------------------------------------------------------- what doesn't agree
_SAMPLE = re.compile(r"\b(?:sample\s+size\s+(?:of|was|will\s+be|is|=)\s*|n\s*=\s*|a\s+(?:total\s+)?(?:sample\s+)?of\s+)(\d{2,5})\b", re.I)


def planned_n(sections):
    """the sample chapter three plans (its sample size section's last "n = 150", "a sample size of 150")"""
    got = None
    for s in sections:
        if _chapter(s) == 3 and re.search(r"sample\s+size|sample\b", str(s.get("heading") or ""), re.I):
            for m in _SAMPLE.finditer(str(s.get("text") or "")):
                got = int(m.group(1))
    return got


def _norm(t):
    return re.sub(r"[^a-z0-9 ]", "", str(t or "").lower()).strip()


def consistency(plan, sections, results):
    """[note] for the person: places of the work that don't agree, said plainly (nothing is changed for them)"""
    notes = []
    n_plan, n_got = planned_n(sections), results.get("n")
    who = "participants" if results.get("kind") == "qual" else "respondents"
    if n_plan and n_got and n_plan != n_got:
        if results.get("kind") == "qual":
            notes.append("Chapter three plans %d participants and chapter four rests on %d. Say in chapter three how many took "
                         "part in the end and why (saturation, those who agreed)." % (n_plan, n_got))
        elif n_got < n_plan:
            notes.append("Chapter three plans a sample of %d and chapter four counts %d %s: give the response rate in chapter three "
                         "or at the start of chapter four (%d of %d, %.1f%%)." % (n_plan, n_got, who, n_got, n_plan, 100.0 * n_got / n_plan))
        else:
            notes.append("Chapter three plans a sample of %d but chapter four counts %d %s: check which is right and say it the "
                         "same way in both." % (n_plan, n_got, who))
    po = [_norm(x) for x in (plan.get("specific") or [])]
    ro = [_norm(x) for x in (results.get("objectives") or [])]
    if po and ro and po != ro:
        notes.append("The objectives of chapter one and those chapter four is set out by are not worded the same. Use the same "
                     "objectives, in the same order, in every chapter.")
    if plan.get("title") and results.get("title") and _norm(plan["title"]) != _norm(results["title"]):
        notes.append("The title of the proposal and the title of the results are not the same. The final report has one title: "
                     "the cover uses the proposal's.")
    design = str(plan.get("design") or "")
    if results.get("kind") == "qual" and design.startswith("quant"):
        notes.append("The proposal plans a quantitative study but the results are from interviews. Check chapter three's design.")
    if results.get("kind") != "qual" and design.startswith("qual"):
        notes.append("The proposal plans a qualitative study but the results are counted from a questionnaire. Check chapter three's design.")
    return notes

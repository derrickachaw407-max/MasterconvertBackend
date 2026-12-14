"""8.6 (the owner, 14 Dec 2026: "Make sure the AI only works at where it is needed in the app, the app itself doesn't
necessarily need AI to run everything so correct that but still maintaining it the app's function and features").

Ramz's planner, without the AI. Until 8.5 every message to Ramz that looked like a piece of work went to the AI first only to
choose a tool and its settings: a request before the real one, slower and paid for. Here the same choice is made by rules,
from the person's own words: which tool, its settings (the defaults where they didn't say), one question when the one thing
the tool needs is missing, a few ideas when they're vague. Anything that isn't plainly one of the tools goes to Ramz's chat,
where an answer needs the AI. Same answer shapes as before (the app is unchanged):
  {"do": "chat"}
  {"do": "ask", "say", "options", "free"}          one thing is missing
  {"do": "suggest", "say", "options"}              vague: a few concrete things Ramz can do
  {"do": "plan", "tool", "title", "detail", "params", "next"}

How a message is read:
- The tool is the one the person names first, in the words before the subject ("make a quiz on focus groups" is a quiz,
  not the focus timer; "make slides for my meeting" is slides). The subject is what follows on / about.
- The app sends the exchange so far (turns): Ramz's question and their answer, a plan ("Plan: ..."), and "What should be
  different?" after "Change something". The exchange is read again from its start, so an answer fills what was asked, a
  change keeps everything it doesn't change, and a new request after a plan starts afresh."""
import re

COUNTS = (5, 8, 12, 15, 25, 50)
STYLES = ("apa", "harvard", "mla", "chicago")
FOCUS = (25, 45, 60)
TOPIC_TOOLS = ("quiz", "deck", "write", "cite")

# words that tell what the person wants ------------------------------------------------------------------------------
ACT = r"(?:make|create|generate|give|prepare|build|draft|set|do|need|want|produce|design|turn|change|put|get|write|compose)"
_CHAT_ONLY = re.compile(r"\b(?:e-?mail|letter|message|text message|whatsapp|sms|cv|resume|cover letter|speech|poem|song|story|"
                        r"caption|tweet|post|bio|prayer|toast|apology|invitation|memo|minutes of)\b", re.I)
_QUESTION = re.compile(r"^\s*(?:what|why|how|who|whom|whose|when|where|which|is|are|was|were|do|does|did|should|explain|define|"
                       r"describe|tell me (?:about|what|why|how)|meaning of|difference between)\b", re.I)
# "Do a quiz on...", "Do me a summary": a request, though it starts like a question
_DO_WORK = re.compile(r"^\s*do (?:me )?(?:a |an |some |my |the |this |these )?(?:quick |short |practice |small )?(?:quiz|test|"
                      r"summary|slides?|presentation|deck|essay|report|assignment|scan|mind ?map|revision sheet|flash ?cards?)\b", re.I)
_HOW = re.compile(r"^(?:can|could|would|will) you (?:please )?(?:explain|tell me|show me how|help me understand)\b|^(?:please )?"
                  r"explain\b|\bhow (?:do|can|should|would) (?:i|we|you)\b|\bhow to\b", re.I)

_SCAN = re.compile(r"\bscan(?:ner|ning|s)?\b", re.I)
_FOCUS = re.compile(r"\b(?:focus(?: timer| mode| session| music)?|pomodoro|study timer|(?:start|set) (?:a |the )?timer|"
                    r"timer (?:for|of) \d+|concentrat(?:e|ion) (?:timer|music|sounds?))\b", re.I)
_MEET = re.compile(r"\b(?:meeting|online class|class online|video (?:call|class|lesson)|live (?:class|lesson)|"
                   r"(?:start|host|hold|run|begin) (?:a |an |my |the )?(?:class|lesson|lecture|tutorial)|lecture online|zoom call)\b", re.I)
_STUDIO = re.compile(r"\bslide studio\b|\b(?:edit|open|fix|change|redesign|update)\b[^.?!]{0,25}\b(?:my |the |these |this )"
                     r"(?:slides?|deck|presentation|pptx|powerpoint)\b|\b(?:slides?|deck|presentation)\b[^.?!]{0,12}\b(?:by hand|"
                     r"myself|on my own)\b", re.I)
_PDF_ACT = re.compile(r"\b(?:sign|fill(?:ing)? (?:in|out)|fill|protect|password|lock|unlock|compress|shrink|reduce|smaller|merge|"
                      r"combine|join|split|rotate|reorder|delete (?:a )?pages?|remove (?:a )?pages?|extract (?:the )?pages?|edit|"
                      r"annotate|highlight|watermark|number the pages|page numbers?|crop|stamp)\b", re.I)
_PDF = re.compile(r"\bpdfs?\b", re.I)
_PDF_TOOLS = re.compile(r"\bpdf (?:tools?|editor)\b", re.I)
_WORD = re.compile(r"\bword editor\b|\b(?:open|start|new|create|begin|blank)\b[^.?!]{0,20}\b(?:word (?:document|doc|file)|docx|"
                   r"document)\b|\btype (?:my|a|the) (?:document|essay|work|assignment) (?:myself|by hand|on my own)\b", re.I)
_CONVERT = re.compile(r"\bconvert(?:s|ed|ing|er)?\b|\bchange (?:the )?format\b|\bsave (?:it )?as (?:a |an )?(?:pdf|word|docx|jpe?g|png)\b", re.I)
_FORMAT = r"(?:pdf|word|docx?|pptx?|powerpoint|jpe?g|png|images?|pictures?|photos?|mp3|audio|sound|excel|xlsx|csv|txt|text|epub|mp4|video|heic|wav|m4a)"
_FMT_TO = re.compile(r"\b" + _FORMAT + r"\b[^.?!]{0,25}\b(?:to|into|as)\s+(?:an? |the )?(" + _FORMAT + r")\b", re.I)
_FMT_FROM = re.compile(r"\b(?:make|get|extract|save|pull|take)\b[^.?!]{0,12}\b(" + _FORMAT + r")\b[^.?!]{0,15}\bfrom (?:this |the |my |a |an )?("
                       + _FORMAT + r")\b", re.I)
_SUM = re.compile(r"\b(?:summari[sz](?:e|ing|ed)|summary|summaries|sum (?:it |this |these )?up|revision (?:sheet|notes)|cheat ?sheet|"
                  r"one[- ]page(?:r)?|mind ?-?maps?|concept maps?|key (?:terms|words|points|concepts)|glossary|main points|"
                  r"(?:likely|possible|probable|predicted?) (?:exam )?questions|exam questions|defen[cs]e slides|"
                  r"flash ?cards?)\b", re.I)
_QUIZ = re.compile(r"\b(?:quiz(?:zes)?|quiz me|test me|test (?:my(?:self)?|my knowledge|my understanding)|practi[cs]e "
                   r"(?:questions|test|exam|quiz)|mcqs?|multiple[- ]choice(?: questions)?|true[- ]or[- ]false|objective questions|"
                   r"past questions)\b", re.I)
_QUESTIONS_ASK = re.compile(r"\b" + ACT + r"\b[^.?!]{0,30}\bquestions\b", re.I)
_DECK = re.compile(r"\b(?:slides?|slide ?deck|deck|presentation|powerpoint|pptx|ppt)\b", re.I)
_DECK_ACT = re.compile(r"\b" + ACT + r"\b|\bslides? (?:on|about|for)\b", re.I)
_PIECE = re.compile(r"\b(essay|report|assignment|term paper|research paper|article|literature review|review of (?:the )?literature|"
                    r"introduction|background|discussion|chapter|section|paper|thesis|dissertation|proposal|position paper|"
                    r"policy brief|project work|write-?up)\b", re.I)
_WRITE_ACT = re.compile(r"\b(?:write|draft|compose|prepare|do|make|create|produce|give me|i (?:want|need)|help me (?:with|write)|"
                        r"research and write)\b", re.I)
_SOURCES = re.compile(r"\b(?:with|using|from|backed by|and) (?:real |academic |scholarly |published |peer[- ]reviewed )?"
                      r"(?:sources|references|citations|papers|evidence|studies|journals)\b|\bresearch writing\b|\bcited\b", re.I)
_CITE = re.compile(r"\b(?:help me (?:to )?(?:cite|reference)|cite (?:sources|papers|as i write|while i write|for me)|find (?:sources|papers|"
                   r"references|citations) for (?:my|what i|the things i)|manual research writing|(?:i(?:'ll| will| want to)|let me) "
                   r"write (?:it )?(?:myself|on my own)|reference my (?:work|essay|assignment)|add (?:citations|references) to my)\b", re.I)
_VAGUE = re.compile(r"^(?:please\s+)?(?:help(?: me)?(?: out)?|what (?:can|do) you do(?: for me)?|how can you help(?: me)?|"
                    r"what can i do here|help me (?:study|revise|prepare|learn|read|with my (?:studies|exams?|revision|school ?work))|"
                    r"i (?:have|got|'ve got) an? (?:exam|test|quiz|presentation|defen[cs]e|assignment|paper|seminar)\b[^.?!]{0,40}|"
                    r"i need help(?: with (?:my )?(?:studies|school|exams?|revision|studying))?|where do i start|i(?:'m| am) stuck)"
                    r"[\s.!?]*$", re.I)

_TUTOR = re.compile(r"\b(?:for (?:my|the) (?:students|class|pupils|learners|trainees)|to teach|teaching|i(?:'m| am) a (?:teacher|tutor|"
                    r"lecturer)|(?:as|for) (?:a |the )?(?:teacher|tutor|lecturer)s?|for (?:a |my )?(?:lesson|lecture)|"
                    r"to give (?:to )?my (?:students|class))\b", re.I)
_STUDENT = re.compile(r"\bfor (?:me|myself|students?|revision|self[- ]study|my (?:own )?(?:revision|exams?|studies|test))\b|"
                      r"\bi(?:'m| am) a student\b|\bas a student\b", re.I)
_DEFENCE = re.compile(r"\bdefen[cs]e\b|\bviva\b", re.I)
_OWN_WORK = re.compile(r"\b(?:my|our) (?:thesis|dissertation|proposal|project work|project|research work|final year project)\b", re.I)

_GENERIC_TOPIC = re.compile(r"^(?:it|this|that|these|those|them|my notes|the notes|these notes|my file|the file|this file|the attached"
                            r"(?: file)?|attached(?: file)?|my (?:work|document|pdf|slides|lecture notes|handout)|the (?:document|pdf|"
                            r"handout)|something|anything|a topic|any topic)$", re.I)
# where the subject starts ("on", "about"...), not the "on" of "turn on" or "switch on"
_TOPIC_START = re.compile(r"(?<!\bturn )(?<!\bswitch )(?<!\bclick )(?<!\btap )(?<!\bput )(?<!\blog )\b(?:on|about|regarding|"
                          r"covering|concerning|titled|called|entitled|named)\b", re.I)
_ON_ABOUT = re.compile(r"\b(?:on|about|regarding|covering|concerning|titled|called|entitled)\s+\S", re.I)

# after a plan or a question of Ramz's
_CHANGE_ASKED = re.compile(r"\bwhat should be different\b", re.I)
_NEW_REQUEST = re.compile(r"^(?:(?:actually|instead|no|nope|sorry|wait|rather|ok|okay|hmm|then|now)\b[,.!\s]*)*(?:please\s+|pls\s+|kindly\s+)?"
                          r"(?:(?:can|could|would|will) you\s+(?:please\s+)?|i (?:want|need|would like|'d like)\s+(?:you\s+)?(?:to\s+)?|"
                          r"let'?s\s+|just\s+)?(?:make|create|generate|give|prepare|build|draft|set|do|produce|design|turn|change|put|"
                          r"get|write|compose|convert|scan|start|open|summari[sz]e|sum up|quiz|test me|merge|compress|split|sign|host|"
                          r"begin)\b", re.I)
_INSTEAD = re.compile(r"\binstead\b|\brather\b|\bnot (?:a |an |the )?(?:quiz|slides?|deck|summary|essay)\b", re.I)

STYLE_LABEL = {"mixed": "Mixed kinds of question", "mcq": "Multiple choice", "short": "Short answers", "tf": "True or false",
               "case": "Case questions"}
LEVEL_LABEL = {"mixed": "mixed levels", "easy": "easy", "medium": "medium", "hard": "hard"}
KIND_TITLE = {"slides": "Slides", "sheet": "A one-page revision sheet", "map": "A mind map", "questions": "Likely exam questions",
              "terms": "Key terms"}
FROM_LABEL = {"docs": "a document", "slides": "slides", "pics": "pictures", "sheets": "a spreadsheet", "sound": "a sound file",
              "video": "a video"}
FMT_KIND = [(re.compile(r"^(?:pdf|word|docx?|txt|text|epub|rtf|odt)$", re.I), "docs"),
            (re.compile(r"^(?:pptx?|powerpoint|slides?|presentation)$", re.I), "slides"),
            (re.compile(r"^(?:jpe?g|png|images?|pictures?|photos?|heic|webp|gif)$", re.I), "pics"),
            (re.compile(r"^(?:excel|xlsx?|csv|spreadsheet|sheets?)$", re.I), "sheets"),
            (re.compile(r"^(?:mp3|audio|sound|wav|m4a|voice|recording)$", re.I), "sound"),
            (re.compile(r"^(?:mp4|video|mov|avi)$", re.I), "video")]
FMT_TO = {"word": "docx", "doc": "docx", "docx": "docx", "powerpoint": "pptx", "ppt": "pptx", "pptx": "pptx", "jpeg": "jpg",
          "jpg": "jpg", "image": "jpg", "images": "jpg", "picture": "jpg", "pictures": "jpg", "photo": "jpg", "photos": "jpg",
          "png": "png", "audio": "mp3", "sound": "mp3", "mp3": "mp3", "excel": "xlsx", "xlsx": "xlsx", "csv": "csv", "text": "txt",
          "txt": "txt", "pdf": "pdf", "epub": "epub", "mp4": "mp4", "video": "mp4"}


def _clean(t):
    t = str(t or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", t).strip()


def _number_before(text, nouns):
    m = re.search(r"\b(\d{1,4})\s*(?:-\s*)?(?:[a-z][a-z/-]*\s+){0,4}?(?:" + nouns + r")\b", text, re.I)
    if m:
        return int(m.group(1))
    words = {"five": 5, "six": 6, "seven": 7, "eight": 8, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20,
             "twenty-five": 25, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100}
    m = re.search(r"\b(" + "|".join(words) + r")\s+(?:[a-z][a-z/-]*\s+){0,4}?(?:" + nouns + r")\b", text, re.I)
    return words[m.group(1).lower()] if m else None


def _bare_number(low):
    """'15', 'make it 15': a number said alone (a change to a plan)"""
    m = re.match(r"^(?:make it |only |just |about |around )?(\d{1,3})[.!]?$", low.strip())
    return int(m.group(1)) if m else None


def _nearest(n, allowed):
    return min(allowed, key=lambda a: (abs(a - n), -a))


def _head(t):
    """the words before the subject: where the tool is named"""
    m = _TOPIC_START.search(t)
    return t[:m.start()] if m else t


def topic_of(text, has_file=False):
    """The subject in the person's words: what follows on / about (or for / of / from), without the settings."""
    t = _clean(text)
    t = re.sub(r"^(?:please|pls|kindly|hey|hi|hello|ramz)[,!\s]+", "", t, flags=re.I)
    # the settings first: how many, how long, which style
    t = re.sub(r"\b(?:of |with |in )?(?:about |around |roughly |at least |up to |only |just )?\d+\s*(?:[a-z][a-z/-]*\s+){0,3}?"
               r"(?:questions?|qs|mcqs?|slides?|words?|pages?|minutes?|mins?)\b", " ", t, flags=re.I)
    t = re.sub(r"\b(?:in|using|with|following) (?:the )?(?:apa|harvard|mla|chicago)(?: \d+)?(?: style| format| referencing)?\b", " ", t, flags=re.I)
    t = _clean(t)
    m = (re.search(r"\b(?:on|about|regarding|covering|concerning|titled|called|entitled)\s+(?:the (?:topic|subject) (?:of )?)?(.+)$", t, re.I)
         or re.search(r"\b(?:of|for|from)\s+(?:the (?:topic|subject) (?:of )?)?(.+)$", t, re.I))
    rest = m.group(1) if m else ""
    if not rest:
        # "a quiz photosynthesis", "slides malaria in pregnancy": what follows the tool's word
        m = re.search(r"\b(?:quiz(?:zes)?|slides?|deck|presentation|essay|report|assignment|summary|test)\s+(.+)$", t, re.I)
        rest = m.group(1) if m else ""
    rest = re.sub(r"\b(?:quiz|test) me (?:on|about)\s+", "", rest, flags=re.I)
    # what is said after the subject: who it is for, sources, a level after a comma, what to turn it into, please
    rest = re.sub(r"(?:,|\s)\s*(?:for (?:my |the |a |an )?(?:students?|class|pupils|learners|tutors?|teachers?|lecturers?|exam|test|"
                  r"revision|presentation|defen[cs]e|course|module|lesson|lecture|seminar|assignment|school|university|tomorrow|"
                  r"next week|friday|monday|tuesday|wednesday|thursday|saturday|sunday)\b|with (?:only |just )?(?:mcqs?|multiple|"
                  r"true|short|case|hard|easy|medium)\b|(?:with|using|from|backed by|and) (?:real |academic |scholarly |published |"
                  r"peer[- ]reviewed )?(?:sources|references|citations|papers|evidence|studies|journals)\b|,? ?(?:please|pls|"
                  r"thanks?|thank you)\b|\b(?:hard|difficult|easy|medium|tough)\s+(?:questions|level|ones)\b).*$", "", rest, flags=re.I)
    rest = re.sub(r",\s*(?:hard|difficult|easy|medium|tough|advanced|mixed|mcqs?|multiple[- ]choice|true or false|short answers?|"
                  r"case questions)\b.*$", "", rest, flags=re.I)
    rest = re.sub(r"\s+(?:into|as|to) (?:a |an |some |my )?(?:slides?|deck|presentation|quiz(?:zes)?|summary|revision sheet|"
                  r"mind ?-?map|flash ?cards?|essay|pdf|word)\b.*$", "", rest, flags=re.I)
    rest = re.sub(r"\s*[,;.]\s*(?:and |then |please )?(?:quiz|test|make|give|create|turn|summari[sz]e)\b.*$", "", rest, flags=re.I)
    rest = re.sub(r"(?:\s*,)?\s+(?:instead|rather|then|now)\s*[.!]*$", "", rest, flags=re.I)
    rest = re.sub(r"^(?:the |a |an |my )?(?:topic|subject|title)(?:\s+(?:is|will be|should be)|'s)?\s*[:\-]?\s*", "", rest, flags=re.I)
    rest = rest.strip(" .,:;!?\"'-")
    rest = re.sub(r"^((?:my|the|this|these) (?:notes|file|pdf|document|slides|handout|lecture notes))\s+and\b.*$", r"\1", rest, flags=re.I)
    if not rest or _GENERIC_TOPIC.match(rest):
        return "the attached file" if has_file else ""
    return rest[:200]


# settings, each only when it is said ---------------------------------------------------------------------------------
def _quiz_style(low):
    return ("tf" if re.search(r"true[- /]or[- /]false|true/false|\btf\b", low) else
            "case" if re.search(r"\bcase(?:s| study| studies| questions| based)?\b|scenario|vignette", low) else
            "short" if re.search(r"short[- ]answer|short questions|theory questions|essay questions|written answers|open[- ]ended", low) else
            "mcq" if re.search(r"\bmcqs?\b|multiple[- ]choice|objective(?:s)? questions|\bobjectives\b", low) else
            "mixed" if re.search(r"\bmix(?:ed)? (?:of )?(?:kinds|types|styles|questions)\b|\ball (?:kinds|types)\b|\bany kind\b", low) else None)


def _quiz_level(low):
    return ("hard" if re.search(r"\b(?:hard(?:er)?|difficult|tough(?:er)?|advanced|challenging|exam[- ]level|tricky)\b", low) else
            "easy" if re.search(r"\b(?:easy|easier|simple|simpler|basic|beginner)\b", low) else
            "medium" if re.search(r"\b(?:medium|moderate|intermediate|average)\b", low) else
            "mixed" if re.search(r"\bmixed (?:levels?|difficult(?:y|ies))\b|\ball levels\b", low) else None)


def _audience(text):
    return "tutor" if _TUTOR.search(text) else "student" if _STUDENT.search(text) else None


def _sum_kind(low):
    return ("map" if re.search(r"mind ?-?maps?|concept maps?", low) else
            "terms" if re.search(r"key (?:terms|words|concepts)|glossary|flash ?cards?|definitions", low) else
            "questions" if re.search(r"(?:likely|possible|probable|predicted?|exam) (?:exam )?questions", low) else
            "slides" if _DECK.search(low) or _DEFENCE.search(low) else
            "sheet" if re.search(r"revision (?:sheet|notes)|cheat ?sheet|one[- ]page|\bsheet\b", low) else None)


def _minutes(t, low):
    n = _number_before(t, r"min(?:ute)?s?|hours?|hrs?")
    if n and re.search(r"\d\s*(?:hours?|hrs?)\b", low):
        n *= 60
    return n


def _quiz_params(text, topic):
    low = text.lower()
    n = _number_before(text, r"questions?|qs|mcqs?|items|quiz questions")
    return {"topic": topic, "count": _nearest(n, COUNTS) if n else 8, "style": _quiz_style(low) or "mixed",
            "level": _quiz_level(low) or "mixed", "audience": "tutor" if _TUTOR.search(text) else "student"}


def _write_params(text, topic):
    low = text.lower()
    style = next((s for s in STYLES if re.search(r"\b" + s + r"\b", low)), "apa")
    n = _number_before(text, r"words?")
    if not n:
        p = _number_before(text, r"pages?")
        n = p * 275 if p else None
    length = max(300, min(3000, n)) if n else 800
    return {"topic": topic, "style": style, "length_words": length}


def _stated(tool, text):
    """the settings of TOOL that this message says (a change to a plan, or an answer): only what it says"""
    t = _clean(text)
    low = t.lower()
    out = {}
    if tool == "quiz":
        n = _number_before(t, r"questions?|qs|mcqs?|items|quiz questions") or _bare_number(low)
        if n:
            out["count"] = _nearest(n, COUNTS)
        for k, v in (("style", _quiz_style(low)), ("level", _quiz_level(low)), ("audience", _audience(t))):
            if v:
                out[k] = v
    elif tool == "write":
        s = next((s for s in STYLES if re.search(r"\b" + s + r"\b", low)), None)
        if s:
            out["style"] = s
        n = _number_before(t, r"words?")
        if not n:
            p = _number_before(t, r"pages?")
            n = p * 275 if p else None
        if n:
            out["length_words"] = max(300, min(3000, n))
    elif tool == "deck":
        n = _number_before(t, r"slides?") or _bare_number(low)
        if n:
            out["slides"] = n                      # put into the subject ("10 slides on ...") by the caller
        a = _audience(t)
        if a:
            out["group"] = a
    elif tool == "summarize":
        k = _sum_kind(low)
        if k:
            out["kind"] = k
        a = "defence" if _DEFENCE.search(low) else _audience(t)
        if a:
            out["audience"] = a
    elif tool == "convert":
        m = (re.search(r"\b(?:to|into|as)\s+(?:an? |the )?(" + _FORMAT + r")\b", low)
             or re.match(r"^(?:make it |as )?(?:an? )?(" + _FORMAT + r")(?: file)?(?: instead)?[.!]?$", low))
        if m and FMT_TO.get(m.group(1)):
            out["to"] = FMT_TO[m.group(1)]
    elif tool in ("focus", "meeting"):
        n = _minutes(t, low) or _bare_number(low)
        if n:
            out["minutes"] = _nearest(n, FOCUS) if tool == "focus" else max(30, min(300, n))
        m = re.search(r"\b(?:about|on|called|titled|named)\s+(.+)$", t, re.I) if tool == "meeting" else None
        if m:
            title = re.sub(r"(?:,|\s)\s*(?:for|with|at|tomorrow|today|now)\b.*$", "", m.group(1), flags=re.I).strip(" .,!?")
            if title:
                out["title"] = title[:120]
    return out


def _with_slides(topic, n):
    base = re.sub(r"^\d+ slides on ", "", topic or "")
    return f"{n} slides on {base}" if n and base else (topic or "")


# which tool -------------------------------------------------------------------------------------------------------
def _convert_params(low, file_kind):
    fm = _FMT_TO.search(low)
    ff = _FMT_FROM.search(low)
    if ff:
        src = next((kind for rx, kind in FMT_KIND if rx.match(ff.group(2))), "")
        return {"from_kind": file_kind or src, "to": FMT_TO.get(ff.group(1), "")}
    to = ""
    if fm:
        to = FMT_TO.get(fm.group(1).lower(), "")
    else:
        m = re.search(r"\b(?:to|into|as)\s+(?:an? |the )?(" + _FORMAT + r")\b", low)
        to = FMT_TO.get(m.group(1), "") if m else ""
    src = None
    for w in re.findall(r"\b" + _FORMAT + r"\b", low):
        if FMT_TO.get(w, w) == to and fm:
            break
        for rx, kind in FMT_KIND:
            if rx.match(w):
                src = kind
                break
        if src:
            break
    return {"from_kind": file_kind or src or "", "to": to}


def _named_first(w, low, has_file, every):
    """The tool named first in W (the words before the subject; or, every=False, the whole message for the tools whose
    words seldom name a subject themselves). 'chat' when an email, a letter, a speech... is named first."""
    c = []

    def put(tool, m, prio, at=None):
        if m:
            c.append((m.start() if at is None else at, prio, tool))
    quiz_or_sum = _QUIZ.search(w) or _SUM.search(w)
    if every:
        put("chat", _CHAT_ONLY.search(w), 0)
        if not _PDF_ACT.search(w):
            put("scan", _SCAN.search(w), 5)
        put("focus", _FOCUS.search(w), 5)
        put("meeting", _MEET.search(w), 5)
        if not quiz_or_sum:
            put("convert", _CONVERT.search(w), 4)
        if _PDF.search(w):
            put("pdf", _PDF_ACT.search(w), 4)
        put("pdf", _PDF_TOOLS.search(w), 4)
        if not has_file:
            put("studio", _STUDIO.search(w), 1)
        put("word", _WORD.search(w), 6)
    if not quiz_or_sum:
        put("convert", _FMT_FROM.search(w), 4)
        put("convert", _FMT_TO.search(w), 4)
    put("cite", _CITE.search(w), 2)
    put("summarize", _SUM.search(w), 2)
    put("quiz", _QUIZ.search(w), 3)
    m = _QUESTIONS_ASK.search(w)
    if m and not _PIECE.search(w):
        c.append((m.end() - len("questions"), 3, "quiz"))
    if _DECK_ACT.search(low):
        put("deck", _DECK.search(w), 3)
    if _WRITE_ACT.search(low) or _SOURCES.search(low):
        put("write", _PIECE.search(w), 3)
    return min(c)[2] if c else None


def detect(text, has_file=False, file_name=""):
    """(tool, settings) or (None, None) for Ramz's chat; ("suggest", kind) when vague."""
    ext = (re.search(r"\.([a-z0-9]{2,5})$", str(file_name or "").lower()) or [None, ""])[1]
    file_kind = next((kind for rx, kind in FMT_KIND if ext and rx.match(ext)), "")
    t = _clean(text)
    low = t.lower()
    if not t:
        return None, None
    long_text = len(t) >= 400                    # notes pasted in with the request
    if _VAGUE.match(t) and not has_file:
        kind = ("exam" if re.search(r"\b(?:exam|test|quiz|revis)", low) else
                "talk" if re.search(r"\b(?:presentation|defen[cs]e|seminar)\b", low) else
                "writing" if re.search(r"\b(?:assignment|paper|essay)\b", low) else "any")
        return "suggest", kind
    head = _head(t)
    hl = head.lower()
    # a question about something ("what is a quiz?", "how do I convert?"), unless it plainly asks for the work
    if _QUESTION.match(t) and not _DO_WORK.match(t) and not re.match(r"^\s*(?:what can you do|how can you help)", low):
        return None, None
    if _HOW.search(hl):
        return None, None
    tool = _named_first(hl, low, has_file, True)
    if tool is None and head != t:
        # the words before the subject name no tool: what follows may ("turn my notes on cells into slides")
        tool = _named_first(low, low, has_file, False)
    if tool is None and _SOURCES.search(low) and _WRITE_ACT.search(low):
        tool = "write"                          # "write about malaria with real sources"
    if tool in (None, "chat"):
        return None, None
    material = has_file or long_text
    # the person's own research work attached (a thesis, a proposal...): slides from it are for its defence
    own_file = has_file and bool(re.search(r"thesis|dissertation|proposal|project[ _-]?work|final[ _-]?year", str(file_name or ""), re.I))
    if tool == "scan":
        return "scan", {}
    if tool == "focus":
        n = _minutes(t, low)
        return "focus", {"minutes": _nearest(n, FOCUS) if n else 25}
    if tool == "meeting":
        n = _minutes(t, low)
        m = re.search(r"\b(?:about|on|called|titled|named)\s+(.+)$", t, re.I) or re.search(r"\bfor\s+(?!\d)(.+)$", t, re.I)
        title = re.sub(r"(?:,|\s)\s*(?:for|with|at|tomorrow|today|now)\b.*$", "", m.group(1), flags=re.I).strip(" .,!?") if m else ""
        return "meeting", {"title": title[:120], "minutes": max(30, min(300, n)) if n else 60}
    if tool == "convert":
        return "convert", _convert_params(low, file_kind)
    if tool in ("pdf", "studio", "word"):
        return tool, {}
    if tool == "cite":
        return "cite", {"topic": topic_of(t, has_file)}
    if tool == "summarize":
        kind = _sum_kind(low) or "sheet"
        if not material and (kind == "terms" and re.search(r"flash ?cards?", low) or kind == "questions" and topic_of(t)):
            return "quiz", _quiz_params(t, topic_of(t, has_file))      # flash cards or exam questions on a topic: a quiz
        audience = ("defence" if kind == "slides" and (_DEFENCE.search(low) or _OWN_WORK.search(low) or own_file) else
                    "tutor" if _TUTOR.search(t) else "student")
        return "summarize", {"kind": kind, "audience": audience}
    if tool == "quiz":
        return "quiz", _quiz_params(t, topic_of(t, has_file))
    if tool == "deck":
        if material or _DEFENCE.search(low):
            return "summarize", {"kind": "slides", "audience": "defence" if _DEFENCE.search(low) or _OWN_WORK.search(low) or own_file else
                                 ("tutor" if _TUTOR.search(t) else "student")}
        topic = topic_of(t, False)
        n = _number_before(t, r"slides?")
        if topic and n and not re.search(r"\b\d+\s*slides?\b", topic, re.I):
            topic = f"{n} slides on {topic}"
        return "deck", {"topic": topic, "group": "tutor" if _TUTOR.search(t) else "student"}
    return "write", _write_params(t, topic_of(t, has_file))


# the exchange so far --------------------------------------------------------------------------------------------------
SWITCH_TO = {"quiz": "Make a quiz", "deck": "Make slides", "summarize": "Summarize my notes", "write": "Write an essay",
             "cite": "Help me cite sources while I write"}


def _switch(tool, base, text, has_file, file_name):
    """another tool for the same subject ('as slides instead'): its settings from what they said now"""
    req = SWITCH_TO.get(tool, "")
    if not req:
        return detect(text, has_file, file_name)
    if base and base != "the attached file" and tool != "summarize":
        req += (" about " if tool == "cite" else " on ") + base
    new, params = detect(req, has_file, file_name)
    if new in (None, "suggest"):
        return None, None
    params = dict(params)
    st = _stated(new, text)
    n = st.pop("slides", None)
    params.update(st)
    if new == "deck" and n:
        params["topic"] = _with_slides(params.get("topic"), n)
    return new, params


def _base(params):
    return re.sub(r"^\d+ slides on ", "", (params or {}).get("topic") or "")


def _another(own, oparams, params, text, has_file, file_name):
    """a request for another tool: the subject carried over when it names none"""
    if own in TOPIC_TOOLS and not (oparams or {}).get("topic") and _base(params):
        return _switch(own, _base(params), text, has_file, file_name)
    return own, oparams


def _change(tool, params, text, has_file, file_name):
    """'What should be different?': the plan again, with only what they now say changed"""
    own, oparams = detect(text, has_file, file_name)
    if own and own not in ("suggest", tool) and (_NEW_REQUEST.match(text) or _INSTEAD.search(text)):
        return _another(own, oparams, params, text, has_file, file_name)
    if _INSTEAD.search(text):
        low = text.lower()
        named = ("summarize" if _SUM.search(low) else "quiz" if _QUIZ.search(low) else "deck" if _DECK.search(low) else
                 "write" if _PIECE.search(low) else None)
        if named and named != tool and not (named == "deck" and tool == "summarize"):
            return _switch(named, _base(params), text, has_file, file_name)
    p = dict(params or {})
    st = _stated(tool, text)
    n = st.pop("slides", None)
    p.update(st)
    if tool in TOPIC_TOOLS and _ON_ABOUT.search(text):
        tp = topic_of(text, has_file)
        if tp:
            p["topic"] = tp
    if tool == "deck" and n:
        p["topic"] = _with_slides(p.get("topic"), n)
    return tool, p


def _answer(tool, params, text, has_file, file_name):
    """their answer to Ramz's question (what it should be about; their notes)"""
    own, oparams = detect(text, has_file, file_name)
    if own and own != "suggest" and _NEW_REQUEST.match(text):
        return _another(own, oparams, params, text, has_file, file_name) if own != tool else (own, oparams)
    p = dict(params or {})
    if tool in TOPIC_TOOLS and not p.get("topic"):
        said = re.sub(r"^(?:it'?s|it is|its|the (?:topic|subject) is|topic:|subject:)\s+", "", text, flags=re.I)
        tp = topic_of(said if re.match(r"^(?:on|about|regarding|covering|concerning)\b", said, re.I) else "on " + said, has_file)
        st = _stated(tool, text)
        if not tp and not st:
            tp = text[:200]                     # their words as they are (when they only gave settings, it is asked again)
        n = st.pop("slides", None)
        p.update(st)
        p["topic"] = _with_slides(tp, n) if tool == "deck" and n and not re.search(r"\b\d+\s*slides?\b", tp, re.I) else tp
    return tool, p


def _says_a_change(text):
    """a few words of settings ("15 questions", "make it harder"), not a question"""
    return (len(text.split()) <= 10 and not text.rstrip().endswith("?") and not _HOW.search(text)
            and not (_QUESTION.match(text) and not _DO_WORK.match(text)))


def _step(state, prev, text, has_file, file_name):
    """(tool, settings) after this message, from the plan or question before it (PREV: Ramz's last words)"""
    tool, params = state
    if not tool or tool == "suggest" or not prev:
        return detect(text, has_file, file_name)
    if _CHANGE_ASKED.search(prev):
        return _change(tool, params, text, has_file, file_name)
    if prev.startswith("Plan:"):
        # a message after a plan, without "Change something": a new request, or a change said straight away ("15 questions")
        own, oparams = detect(text, has_file, file_name)
        st = _stated(tool, text) if _says_a_change(text) else {}
        if own and own != "suggest" and not (own == tool and not (oparams or {}).get("topic") and st):
            return _another(own, oparams, params, text, has_file, file_name) if own != tool else (own, oparams)
        if st:
            return _change(tool, params, text, has_file, file_name)
        return own, oparams
    return _answer(tool, params, text, has_file, file_name)


def _title(tool, p, has_file, piece=""):
    topic = p.get("topic") or ""
    on = (" from your file" if topic == "the attached file" else (" on " + topic if topic else ""))
    if tool == "quiz":
        return "A practice quiz" + on
    if tool == "deck":
        m = re.match(r"(\d+) slides on (.+)$", topic)
        return (f"{m.group(1)} slides on {m.group(2)}" if m else "Slides" + on)
    if tool == "summarize":
        if p.get("audience") == "defence":
            return "Defence slides from your work"
        return KIND_TITLE.get(p.get("kind"), "A summary") + (" from your file" if has_file else " from your notes")
    if tool == "write":
        return ("An " if piece[:1] in "aeiou" else "A ") + (piece or "essay") + on + ", with real sources"
    if tool == "cite":
        return "Your own writing" + on + ", with papers beside the page"
    if tool == "convert":
        return "Convert a file" + (" to " + p["to"].upper() if p.get("to") else "")
    if tool == "meeting":
        return "An online meeting" + (": " + p["title"] if p.get("title") else "")
    if tool == "focus":
        return f"A {p.get('minutes', 25)}-minute focus timer"
    return {"pdf": "Open PDF tools", "word": "Open the Word editor", "scan": "Scan pages into a clean PDF",
            "studio": "Open Slide Studio"}.get(tool, "Ramz will do this")


def _detail(tool, p):
    if tool == "quiz":
        return [f"{p['count']} questions", STYLE_LABEL[p["style"]] + ", " + LEVEL_LABEL[p["level"]],
                "For a tutor" if p["audience"] == "tutor" else "For students"]
    if tool == "deck":
        return ["For a tutor" if p.get("group") == "tutor" else "For students"]
    if tool == "summarize":
        return [{"defence": "For your defence", "tutor": "For a tutor"}.get(p.get("audience"), "For students")]
    if tool == "write":
        return [f"About {p['length_words']} words", {"apa": "APA style", "harvard": "Harvard style", "mla": "MLA style",
                                                     "chicago": "Chicago style"}[p["style"]]]
    if tool == "convert" and p.get("from_kind"):
        return ["From " + FROM_LABEL.get(p["from_kind"], "your file")]
    if tool == "meeting":
        return [f"{p['minutes']} minutes"]
    if tool == "focus":
        return ["With calm sounds"]
    return []


def _next(tool, p):
    topic = p.get("topic") or ""
    if topic == "the attached file":
        topic = ""
    topic = re.sub(r"^\d+ slides on ", "", topic)
    on = (" on " + topic) if topic and len(topic) <= 60 else ""
    return {"quiz": ["Make a revision sheet" + on, "Draft slides" + on],
            "deck": ["Make a quiz" + on, "Write an essay" + on + " with real sources"],
            "summarize": ["Make a quiz from my notes", "Make a mind map of my notes" if p.get("kind") != "map" else "Make a revision sheet from my notes"],
            "write": ["Draft slides" + on, "Make a quiz" + on],
            "cite": ["Make a quiz" + on, "Draft slides" + on]}.get(tool, [])


ASK = {"quiz": "What should the quiz be about? Type a topic, or tap + to attach your notes.",
       "deck": "What are the slides about?",
       "write": "What should Ramz write about?",
       "cite": "What are you writing about?",
       "summarize": "Add your notes first: tap + to attach a file, or paste them here."}

SUGGEST = {
    "exam": ("Here’s how I can help you get ready.", ["Make a practice quiz on a topic", "Make a revision sheet from my notes",
                                                     "Make likely exam questions from my notes", "Start a 25-minute focus timer"]),
    "talk": ("Here’s how I can help with your presentation.", ["Draft slides on my topic", "Make defence slides from my work",
                                                              "Open Slide Studio", "Make likely questions from my notes"]),
    "writing": ("Here’s how I can help with your writing.", ["Write an essay with real sources", "Help me cite sources while I write",
                                                            "Open the Word editor", "Make a revision sheet from my notes"]),
    "any": ("Here are a few things I can do.", ["Make a quiz from my notes", "Summarize my notes into a revision sheet",
                                               "Draft slides on a topic", "Write an essay with real sources"]),
}


def plan(text, turns=None, has_file=False, file_name=""):
    """What Ramz does with this message: the answer the app shows (see the module's note)."""
    text = _clean(text)[:1500]
    turns = [t for t in (turns or []) if isinstance(t, dict) and t.get("role") in ("user", "assistant") and _clean(t.get("content"))]
    state, prev, said = (None, None), "", []
    for t in turns:                               # the exchange so far, read again from its start
        c = _clean(t["content"])
        if t["role"] == "assistant":
            prev = c
        else:
            state = _step(state, prev, c, has_file, file_name)
            said.append(c)
            prev = ""
    tool, params = _step(state, prev, text, has_file, file_name)
    if tool is None:
        return {"do": "chat"}
    if tool == "suggest":
        say, options = SUGGEST.get(params, SUGGEST["any"])
        return {"do": "suggest", "say": say, "options": options, "free": True}
    params = dict(params or {})
    # the one thing a tool needs, when it's missing
    if tool in TOPIC_TOOLS and not params.get("topic"):
        return {"do": "ask", "say": ASK[tool], "options": [], "free": True}
    if tool == "summarize" and not has_file and len(text) < 200 and not any(len(s) >= 200 for s in said):
        say = ("Attach your work first (your proposal, project work or thesis): tap + to add the file."
               if params.get("audience") == "defence" else ASK["summarize"])
        return {"do": "ask", "say": say, "options": [], "free": True}
    piece = ""
    if tool == "write":
        m = next((m for m in (_PIECE.search(s) for s in [text] + said[::-1]) if m), None)
        piece = m.group(1).lower() if m else "essay"
    return {"do": "plan", "tool": tool, "title": _title(tool, params, has_file, piece), "detail": _detail(tool, params)[:3],
            "params": params, "next": _next(tool, params)[:3]}

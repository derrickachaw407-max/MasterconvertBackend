"""Ramz's chat as a live conversation: what an answer can hold besides its words.

The app's chat turns a few marks in Ramz's own answer into things a person can tap: the next things to ask, a question
answered with a tap, a short check with its answers marked on the screen, a text to edit and keep, things to tick off.
They come in the same answer Ramz already gives, so nothing here asks the AI service anything more. The instruction is
sent only to an app that can show them (it says "live"), so an older app's answers are as before.

take()      a finished answer -> (its words, {"next": [...], "choices": [...]})
showable()  the part of an answer still being written that is ready to be finished, and an open block kept as it is
"""
import re

ASK = (
    "THE CHAT SCREEN. The app turns the marks below into things the person can tap. Use one only where it helps, never "
    "explain or mention them, and write everything else as usual.\n"
    "- What they may want next. After your whole answer, on a last line of its own: [[NEXT: a | b | c]]. Two or three "
    "things this person is likely to ask you next, about this answer, each written as they would say it in six words or "
    "fewer. This is not an offer or a question from you, so it goes with every answer except a greeting, thanks or a "
    "goodbye, and except when you have just asked them something.\n"
    "- A question from you that has a few likely answers: ask it in one sentence, then on a last line of its own "
    "[[CHOICES: a | b | c]], two to four answers of six words or fewer.\n"
    "- A question that checks what they know, with one right answer:\n"
    "```quiz\nQ: the question\nA) first option\nB) second option\nC) third option\nAnswer: B\nWhy: one short sentence\n```\n"
    "They answer on the screen, the app marks it, and you are told how they did. Never give the answer anywhere else. "
    "When they ask to be tested in this chat, put up to five questions in one such block, an empty line between them, "
    "in place of asking one at a time.\n"
    "- Words they will use as they are (an email, a letter, a message, a post, a speech, a paragraph they asked for): "
    "```draft A short title\nonly those words\n```\n"
    "- Things to do, or the steps of a plan they will carry out: one line each, beginning \"- [ ] \"."
)
STUDY = ("In Study, write the one short question that shows whether they understood as a ```quiz block when it has a few "
         "possible answers, so they can answer with a tap.")

_MARK = re.compile(r"\[\[\s*(NEXT|CHOICES)\s*:\s*([^\]\n]{0,600})\]\]", re.I)
_OPEN = re.compile(r"\[\[\s*(?:NEXT|CHOICES)\b[^\n]*$", re.I)      # one the answer ended in the middle of (its length limit)
_FENCE = re.compile(r"(?m)^[ \t]*```")
HIDE = ("[[NEXT", "[[CHOICES", "[[ NEXT", "[[ CHOICES")               # never shown while the answer is written


_BLOCK = re.compile(r"(?ms)^([ \t]*```(?:quiz|draft)\b[^\n]*\n)(.*?)(^[ \t]*```[ \t]*$)")


def _items(raw, most, clean):
    out = []
    for x in str(raw or "").split("|"):
        x = re.sub(r"\s+", " ", clean(x) if clean else x).strip(" .;,\u2022-*\"\u201c\u201d")
        if x and len(x) <= 80 and x.lower() not in (y.lower() for y in out):
            out.append(x)
    return out[:most]


def take(text, clean=None):
    """(the answer's words without the marks, what they held). clean tidies a short text, as the rest of the answer is."""
    text = str(text or "")
    extra = {}
    for m in _MARK.finditer(text):
        kind = m.group(1).lower()
        got = _items(m.group(2), 3 if kind == "next" else 4, clean)
        if got and kind not in extra:
            extra[kind] = got
    if len(extra.get("choices") or []) == 1:
        extra.pop("choices")                       # one choice is no question
    if extra.get("choices"):
        extra.pop("next", None)                    # Ramz asked something: the answers to it, not other things to ask
    text = _OPEN.sub("", _MARK.sub("", text))
    if len(_FENCE.findall(text)) % 2:              # the answer reached its length limit inside a block: it is closed
        text = text.rstrip() + "\n```"
    if clean:                                      # a quiz's and a draft's words are tidied line by line, as every answer is
        text = _BLOCK.sub(lambda m: m.group(1) + "\n".join(clean(x) if x.strip() else "" for x in m.group(2).rstrip("\n").split("\n"))
                          + "\n" + m.group(3), text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(), extra


def showable(text):
    """(the words before a block that is still open, the open block as it is). While a block is being written its lines are
    not ordinary words: finishing them as words would take its first line off and show a quiz's answers as text."""
    at = [m.start() for m in _FENCE.finditer(text)]
    if len(at) % 2 == 0:
        return text, ""
    return text[:at[-1]], text[at[-1]:]

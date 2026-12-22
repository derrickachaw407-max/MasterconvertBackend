"""Academic-Home 11: the sentences the checks say, kept as a pattern and its values, so that the app can say them in the
reader's own language (the pattern is looked up whole; the values are put in after).

    say("{n} answers in “{q}” aren’t numbers.", one="1 answer in “{q}” isn’t a number.", n=3, q="Age")
    -> {"t": the pattern, "v": {"n": "3", "q": "Age"}, "say": the English sentence}
"""


def _v(x):
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return f"{x:,}"
    if isinstance(x, float):
        return f"{x:,.2f}".rstrip("0").rstrip(".")
    return str(x)


def say(t, /, one=None, **v):
    if one is not None and v.get("n") == 1:
        t = one
    vals = {k: _v(x) for k, x in v.items() if "{" + k + "}" in t}
    out = t
    for k, x in vals.items():
        out = out.replace("{" + k + "}", x)
    return {"t": t, "v": vals, "say": out}


def texts(items):
    return [x["say"] for x in items]

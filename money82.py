"""8.2 (the owner, 12 Dec 2026: "I want to profit 60% of the total points I buy from Anthropic ... I have run loss by
losing a 100 dollar worth of points from Anthropic. But only one monthly subscription purchased." His answers: Free is a
one-time trial of 3 points; Ramz's chat runs on Claude Sonnet 5.5; an action that costs more than its points bring in
takes more points; and at 16:04: "Make it 1 dollar for 2 dollars": $1 of AI is sold for $2). 8.3 (19:35): "Now make it 1
dollar for 5 dollars": $1 of AI is sold for $5.

What every piece of AI work really costs, what its points were sold for, and the room left for AI work nobody paid for
(free trials, gifts, invites, the owner's own tests). Numbers only: no words, no account, no email, no name is kept."""
import math
import threading
from datetime import datetime, timezone

TARGET = 5.0                    # 8.3 (the owner, 12 Dec 2026 19:35: "Now make it 1 dollar for 5 dollars"): sales are at
                                # least 5 times what the AI service is paid (8.2: 2 times, "1 dollar for 2 dollars")
PAYSTACK_FEE = 0.0195           # Paystack Ghana keeps 1.95% of each payment
CEDIS_PER_USD = 12.55           # the forex bureaus' selling rate, 7 Dec 2026 (Render: CEDIS_PER_USD changes it)
SEARCH_USD = 0.01               # one web search: $10 per 1,000
CACHE_WRITE = 1.25              # a 5-minute cache write costs 1.25 times the input price
# US dollars per million tokens: (input, output, a cache read as a share of the input price). Anthropic's price list, read
# 12 Dec 2026. A model that isn't listed is counted at the dearest rates, so a new name can never look cheap.
RATES = {
    "claude-opus-5": (5.0, 25.0, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 0.05),
    "claude-sonnet-5": (2.0, 10.0, 0.10),
    "claude-sonnet-5-5": (2.0, 10.0, 0.05),
    "claude-haiku-5-5": (0.10, 0.50, 0.10),
}
DEAREST = (5.0, 25.0, 0.10)

# Who the work was for. "paid": points of a plan or pack someone paid for. Everything else was paid by nobody.
KINDS = ("paid", "trial", "free", "gift", "invite", "owner", "other")
KIND_WORDS = {"paid": "Paying users", "trial": "Free trials", "free": "Free accounts (no points)", "gift": "Gifts",
              "invite": "Invite points", "owner": "Your own use", "other": "Other (checks, background)"}

# What each action is called in the report (the server's route for it)
ACTION_WORDS = {
    "/api/sage": "Ramz: an answer",
    "/api/remy/plan": "Ramz: choosing a tool",
    "/api/summarize": "A summary or slides from a file",
    "/api/quiz/generate": "A quiz",
    "/api/study-notes": "Study notes",
    "/api/slides/draft": "A whole deck",
    "/api/slides/assist": "Help with one slide",
    "/api/slides/assist-all": "Help with every slide",
    "/api/word/ai": "Ramz in Word",
    "/api/meet/agenda": "A meeting agenda",
    "/api/meet/<code>/notes": "Meeting notes",
    "/api/research": "Research a question",
    "/api/write": "Research writing (a part)",
    "/api/guide/outline": "Manual research writing: the plan",
    "/api/guide/statements": "Manual research writing: statements",
    "/api/cite-check": "Check my citations",
    "/api/research/finish": "Finish my research",
    "/api/research/correct": "Correct my work",
}


def usage_cost(model, usage):
    """The dollars one answer of the AI service cost, from the counts it sent back (its "usage"). input_tokens is only
    what wasn't read from or written to the cache."""
    u = usage if isinstance(usage, dict) else {}
    cin, cout, cread = RATES.get(str(model or ""), DEAREST)

    def n(k):
        try:
            return max(0, int(u.get(k) or 0))
        except (TypeError, ValueError):
            return 0
    tin, tout, cw, cr = n("input_tokens"), n("output_tokens"), n("cache_creation_input_tokens"), n("cache_read_input_tokens")
    try:
        searches = max(0, int(((u.get("server_tool_use") or {}).get("web_search_requests")) or 0))
    except (TypeError, ValueError, AttributeError):
        searches = 0
    cost = (tin * cin + cw * cin * CACHE_WRITE + cr * cin * cread + tout * cout) / 1e6 + searches * SEARCH_USD
    return {"cost": cost, "in": tin, "out": tout, "cw": cw, "cr": cr, "searches": searches}


def point_usd(price_pesewas, points, cedis_per_usd=CEDIS_PER_USD):
    """What one point of a plan was sold for, in dollars, after Paystack's fee."""
    try:
        if not points or not price_pesewas:
            return 0.0
        return float(price_pesewas) / 100.0 / float(points) * (1 - PAYSTACK_FEE) / float(cedis_per_usd or CEDIS_PER_USD)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def points_needed(cost_usd, cheapest_point_usd):
    """The fewest points whose sale covers this cost TARGET times."""
    if cheapest_point_usd <= 0:
        return 0
    return max(1, int(math.ceil(cost_usd * TARGET / cheapest_point_usd - 1e-9)))


class Meter:
    """One request's AI work: what it cost, and the points it took (after anything given back). Shared by the threads
    the request starts (they add to it under its lock)."""

    __slots__ = ("lock", "route", "cost", "calls", "tin", "tout", "cw", "cr", "searches", "models", "points", "value",
                 "kind", "plan", "features", "waits_stream")

    def __init__(self, route="-"):
        self.lock = threading.Lock()
        self.route = route
        self.cost = 0.0
        self.calls = self.tin = self.tout = self.cw = self.cr = self.searches = 0
        self.models = set()
        self.features = set()
        self.points = 0
        self.value = 0.0
        self.kind = None
        self.plan = None
        self.waits_stream = False      # an answer sent while it is written: kept when its last line has gone

    def add(self, model, used, feature=None):
        with self.lock:
            self.cost += used["cost"]
            self.calls += 1
            self.tin += used["in"]
            self.tout += used["out"]
            self.cw += used["cw"]
            self.cr += used["cr"]
            self.searches += used["searches"]
            if model:
                self.models.add(str(model)[:40])
            if feature:
                self.features.add(str(feature)[:40])

    def charge(self, points, value_each, kind, plan):
        """points taken (negative: given back) at value_each dollars a point"""
        with self.lock:
            self.points += int(points)
            self.value += int(points) * float(value_each or 0)
            if points > 0 or self.kind is None:
                self.kind, self.plan = kind, plan

    def row(self, kind=None, plan=None):
        with self.lock:
            return {"route": str(self.route or "-")[:60], "kind": self.kind or kind or "other", "plan": (self.plan or plan or "")[:20] or None,
                    "points": max(0, self.points), "value": max(0.0, self.value) if self.points > 0 else 0.0,
                    "cost": round(self.cost, 6), "calls": self.calls, "tin": self.tin, "tout": self.tout, "cw": self.cw,
                    "cr": self.cr, "searches": self.searches, "models": ",".join(sorted(self.models))[:120] or None}


TABLE = """
CREATE TABLE IF NOT EXISTS ai_ledger (
    id BIGSERIAL PRIMARY KEY,
    at TIMESTAMPTZ NOT NULL DEFAULT now(),
    route TEXT NOT NULL,
    kind TEXT NOT NULL,
    plan TEXT,
    points INTEGER NOT NULL DEFAULT 0,
    value_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    cost_usd NUMERIC(12, 6) NOT NULL DEFAULT 0,
    calls INTEGER NOT NULL DEFAULT 0,
    in_tok INTEGER NOT NULL DEFAULT 0,
    out_tok INTEGER NOT NULL DEFAULT 0,
    cache_w INTEGER NOT NULL DEFAULT 0,
    cache_r INTEGER NOT NULL DEFAULT 0,
    searches INTEGER NOT NULL DEFAULT 0,
    models TEXT
)
"""


def ensure(cur):
    cur.execute(TABLE)
    cur.execute("CREATE INDEX IF NOT EXISTS ai_ledger_at ON ai_ledger (at)")


def write(cur, r):
    cur.execute("INSERT INTO ai_ledger (route, kind, plan, points, value_usd, cost_usd, calls, in_tok, out_tok, cache_w, cache_r, searches, models) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (r["route"], r["kind"], r["plan"], r["points"], round(r["value"], 6), round(r["cost"], 6), r["calls"], r["tin"], r["tout"],
                 r["cw"], r["cr"], r["searches"], r["models"]))


def room(cur, start_usd):
    """The dollars still free for AI work nobody pays for: what paying users' points brought in above TARGET times their
    cost, less everything unpaid, plus a small start. Points not used yet, or that ran out unused, add nothing (so the room
    is never spent before it is earned)."""
    cur.execute("SELECT COALESCE(SUM(CASE WHEN kind = 'paid' THEN value_usd / %s - cost_usd ELSE -cost_usd END), 0) AS r FROM ai_ledger", (TARGET,))
    got = cur.fetchone()
    r = float((got or {}).get("r") if isinstance(got, dict) else (got[0] if got else 0) or 0)
    return float(start_usd or 0) + r


def month_bounds(year, month):
    a = datetime(year, month, 1, tzinfo=timezone.utc)
    b = datetime(year + (month == 12), 1 if month == 12 else month + 1, 1, tzinfo=timezone.utc)
    return a, b


def _f(x):
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def month_numbers(cur, year, month, cedis_per_usd=CEDIS_PER_USD):
    """Everything the monthly report says, for one calendar month (UTC = Ghana time)."""
    a, b = month_bounds(year, month)
    cur.execute("SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS pesewas FROM paystack_payments "
                "WHERE status = 'success' AND COALESCE(applied_at, created_at) >= %s AND COALESCE(applied_at, created_at) < %s", (a, b))
    s = cur.fetchone() or {}
    sales_ghs = _f(s.get("pesewas")) / 100.0
    sales_usd = sales_ghs * (1 - PAYSTACK_FEE) / float(cedis_per_usd or CEDIS_PER_USD)
    cur.execute("SELECT kind, COUNT(*) AS n, COALESCE(SUM(points), 0) AS points, COALESCE(SUM(value_usd), 0) AS value, "
                "COALESCE(SUM(cost_usd), 0) AS cost FROM ai_ledger WHERE at >= %s AND at < %s GROUP BY kind", (a, b))
    kinds = {r["kind"]: {"n": int(r["n"]), "points": int(r["points"]), "value": _f(r["value"]), "cost": _f(r["cost"])} for r in cur.fetchall()}
    cur.execute("SELECT route, COUNT(*) AS n, COALESCE(SUM(points), 0) AS points, COALESCE(SUM(value_usd), 0) AS value, "
                "COALESCE(SUM(cost_usd), 0) AS cost, COALESCE(MAX(cost_usd), 0) AS worst FROM ai_ledger "
                "WHERE at >= %s AND at < %s AND kind = 'paid' GROUP BY route ORDER BY SUM(cost_usd) DESC", (a, b))
    actions = [{"route": r["route"], "n": int(r["n"]), "points": int(r["points"]), "value": _f(r["value"]), "cost": _f(r["cost"]),
                "worst": _f(r["worst"])} for r in cur.fetchall()]
    cost = sum(k["cost"] for k in kinds.values())
    return {"year": year, "month": month, "payments": int(s.get("n") or 0), "sales_ghs": sales_ghs, "sales_usd": sales_usd,
            "kinds": kinds, "actions": actions, "cost": cost}


def report_text(num, room_usd, paused, cedis_per_usd=CEDIS_PER_USD):
    """The monthly email to the owner: plain words, short."""
    name = datetime(num["year"], num["month"], 1).strftime("%B %Y")
    k = num["kinds"]
    paid = k.get("paid", {"cost": 0.0, "value": 0.0, "points": 0, "n": 0})
    lines = [f"Academic-Home: money and AI, {name}", ""]
    lines.append(f"Money in (Paystack): GH₵{num['sales_ghs']:,.2f} from {num['payments']} payment{'s' if num['payments'] != 1 else ''}"
                 f" (about ${num['sales_usd']:,.2f} after Paystack's fee, at GH₵{cedis_per_usd:g} a dollar).")
    lines.append(f"Paid to the AI service: ${num['cost']:,.2f}.")
    if num["cost"] > 0:
        ratio = num["sales_usd"] / num["cost"]
        lines.append(f"Money in ÷ AI cost: {ratio:,.2f} (your target: {TARGET:g} or more).")
    lines.append("")
    lines.append("Where the AI cost went:")
    for kind in KINDS:
        if kind in k and k[kind]["cost"] > 0:
            lines.append(f"  {KIND_WORDS[kind]}: ${k[kind]['cost']:,.2f} ({k[kind]['n']} piece{'s' if k[kind]['n'] != 1 else ''} of work)")
    if paid["cost"] > 0:
        lines.append("")
        lines.append(f"Paying users' points used this month were sold for ${paid['value']:,.2f}; their AI cost ${paid['cost']:,.2f} "
                     f"({paid['value'] / paid['cost'] if paid['cost'] else 0:,.2f} times).")
    over = [x for x in num["actions"] if x["cost"] > 0 and x["value"] < x["cost"] * TARGET]
    if num["actions"]:
        lines.append("")
        lines.append("Each action (paying users):")
        for x in num["actions"][:14]:
            avg = x["cost"] / x["n"] if x["n"] else 0
            mark = f"  ← below {TARGET:g}" if x in over else ""
            lines.append(f"  {ACTION_WORDS.get(x['route'], x['route'])}: {x['n']} × about ${avg:,.3f}, "
                         f"{x['points']} point{'s' if x['points'] != 1 else ''} worth ${x['value']:,.2f}{mark}")
    lines.append("")
    lines.append(f"Room left for free trials: ${room_usd:,.2f}." + (" Free trials are paused until paying users' work earns more room."
                                                                     if paused else " Free trials pause when it reaches $0."))
    if over:
        lines.append("")
        lines.append(f"Actions marked ← brought in less than {TARGET:g} times their cost: ask Claude to raise their points.")
    lines.append("")
    lines.append("Paying users are never stopped. Nothing here names anyone.")
    return f"Academic-Home: money and AI, {name}", "\n".join(lines)

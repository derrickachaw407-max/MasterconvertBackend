"""11.6: accounts from sign-up to logging out. Each check is one thing an account's owner can count on.

Needs a throwaway Postgres in TEST_DATABASE_URL (default: the local test copy at /tmp:5544, database "ah"); made-up people
only, no email leaves. Run: python tests/test_accounts116.py
"""
import os, sys, json, re, time, traceback
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "postgresql://pgt@/ah?host=/tmp&port=5544"), SECRET_KEY="t" * 40,
                  EMAIL_ADDRESS="codes@example.com", BREVO_API_KEY="x", EMAIL_LOGIN_CHECK="off", PAYSTACK_SECRET_KEY="sk_test_x",
                  PAYSTACK_PUBLIC_KEY="pk_test_x", FRONTEND_URL="https://acadhome.vercel.app", ANTHROPIC_API_KEY="x", AH_NO_SWEEPER="1",
                  OWNER_EMAILS="boss@example.com", FREE_FOR_GOOD_EMAILS="friend@example.com", GIFT_PASSES="")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import app as A

sent = []
A.send_email = lambda to, subj, body, html=None: sent.append({"to": to, "subj": subj, "body": body, "html": html or ""})
A._email_paused = lambda: False
A.limiter.enabled = False                      # the counts under test are the ones kept by account, not by network
logged = []
A.logger.addFilter(lambda r: logged.append(r.getMessage()) or True)
c, FAILS, RUN = A.app.test_client(), [], str(int(time.time()))[-6:]
PW, PW2 = "violet-river-42", "amber-lantern-77"
PHONE, LAPTOP, OTHER, THIRD = ("phone-aaaaaaaaaaaaaaaa", "laptop-bbbbbbbbbbbbbbb", "stranger-cccccccccccc", "tablet-ddddddddddddddd")


def ok(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def sql(q, a=(), many=False):
    conn = A.get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(q, a)
            return (cur.fetchall() if many else cur.fetchone()) if cur.description else None
    finally:
        conn.close()


def post(path, body=None, tok=None, dev=None, method="post", **h):
    head = dict(h)
    if tok:
        head["Authorization"] = "Bearer " + tok
    if dev:
        head["X-Device"] = dev
    return getattr(c, method)(path, json=body if body is not None else {}, headers=head)


def me(tok, dev=None):
    h = {"Authorization": "Bearer " + tok}
    if dev:
        h["X-Device"] = dev
    return c.get("/api/auth/me", headers=h)


def mails(to, since=0):
    time.sleep(0.15)                            # (some go out beside the answer)
    return [m for m in sent[since:] if m["to"] == to]


def code_in(m):
    return re.search(r"\b(\d{6})\b", m["subj"]).group(1)


def not_code(x):
    return "000000" if x != "000000" else "111111"


def person(name, confirmed=True, dev=PHONE, pw=PW):
    """a made-up account, confirmed with its emailed code; returns (email, token)"""
    email = f"{name}.{RUN}@example.com"
    n = len(sent)
    r = post("/api/auth/signup", {"name": name.title() + " Test", "email": email, "password": pw}, dev=dev)
    tok = r.get_json()["token"]
    if confirmed:
        post("/api/auth/verify-email", {"code": code_in(mails(email, n)[0])}, tok)
        sql("UPDATE users SET remy_credits = 33, bonus_research = 7 WHERE email = %s", (email,))
    me(tok, dev)
    return email, tok


def login(email, pw=PW, dev=None):
    return post("/api/auth/login", {"email": email, "password": pw}, dev=dev)


def later(minutes):
    """the counts and codes as they will be MINUTES from now"""
    sql("UPDATE auth_events SET at = at - make_interval(mins => %s)", (minutes,))


def uid(email):
    return sql("SELECT id FROM users WHERE email = %s", (email,))["id"]


SECTIONS = []


def section(fn):
    SECTIONS.append(fn)
    return fn


# ------------------------------------------------------------ logging out
@section
def logging_out():
    email, tok = person("ama")
    two = login(email, dev=LAPTOP).get_json()["token"]
    ok(me(tok).status_code == 200 and me(two).status_code == 200, "two sign-ins work side by side")
    r = post("/api/auth/logout", tok=tok)
    ok(r.status_code == 200, "logging out answers")
    ok(me(tok).status_code == 401, "a token that logged out opens nothing")
    ok(me(two).status_code == 200, "the other phone stays signed in")
    ok(post("/api/auth/logout", tok=tok).status_code == 200, "logging out twice is fine")
    ok(post("/api/auth/logout", tok="nonsense").status_code == 200, "logging out with a broken token is fine")
    three = login(email, dev=PHONE).get_json()["token"]
    r = post("/api/auth/logout-everywhere", tok=three)
    ok(r.status_code == 200 and me(three).status_code == 401 and me(two).status_code == 401, "signing out everywhere ends every sign-in, this one too")
    ok(login(email, dev=PHONE).status_code == 200, "and the account signs in again")
    u = sql("SELECT remy_credits, bonus_research FROM users WHERE email = %s", (email,))
    ok(u["remy_credits"] == 33 and u["bonus_research"] == 7, "points are as they were")


@section
def signed_in_before():
    """tokens made before 11.6 name no session: they go on working, and end when their person logs out"""
    email, _ = person("abena")
    row = sql("SELECT * FROM users WHERE email = %s", (email,))
    old = A._serializer.dumps({"user_id": row["id"], "v": row["token_version"]})
    older = A._serializer.dumps({"user_id": row["id"]}) if not row["token_version"] else None
    ok(me(old).status_code == 200, "a sign-in from before still works")
    ok(older is None or me(older).status_code == 200, "one from long before too")
    r = post("/api/auth/sign-out-others", tok=old, dev=PHONE)
    new = r.get_json().get("token")
    ok(r.status_code == 200 and new and me(new).status_code == 200, "it can sign the others out and carries on")
    n = len(sent)
    ok(login(email, dev=LAPTOP).status_code == 200 and len(mails(email, n)) == 1, "a phone it was never on is new to it")
    fresh = A._serializer.dumps({"user_id": row["id"], "v": sql("SELECT token_version AS v FROM users WHERE id = %s", (row["id"],))["v"]})
    me(fresh, THIRD)
    n = len(sent)
    ok(login(email, dev=THIRD).status_code == 200 and not mails(email, n), "a phone already signed in when 11.6 came isn't")
    old2 = A._serializer.dumps({"user_id": row["id"], "v": sql("SELECT token_version AS v FROM users WHERE id = %s", (row["id"],))["v"]})
    post("/api/auth/logout", tok=old2)
    ok(me(old2).status_code == 401, "it ends when its person logs out")


@section
def signing_out_others():
    email, tok = person("kofi")
    two = login(email, dev=LAPTOP).get_json()["token"]
    r = post("/api/auth/sign-out-others", tok=tok, dev=PHONE)
    new = r.get_json()["token"]
    ok(me(two).status_code == 401, "the other sign-in ends")
    ok(me(new).status_code == 200, "this one carries on with its new token")
    ok(me(tok).status_code == 401, "a copy of the token it had opens nothing")


# ------------------------------------------------------------ passwords
@section
def new_password_ends_sign_ins():
    email, tok = person("esi")
    two = login(email, dev=LAPTOP).get_json()["token"]
    r = post("/api/auth/change-password", {"current": PW, "password": PW2}, tok, PHONE)
    ok(r.status_code == 200 and me(r.get_json()["token"]).status_code == 200, "a new password keeps this phone signed in")
    ok(me(two).status_code == 401 and me(tok).status_code == 401, "and ends the others, a copy of this phone's old token too")
    n = len(sent)
    post("/api/auth/forgot-password", {"email": email})
    link = re.search(r"reset_token=(\S+)", mails(email, n)[0]["body"]).group(1)
    r2 = post("/api/auth/reset-password", {"token": link, "password": PW})
    ok(r2.status_code == 200 and me(r.get_json()["token"]).status_code == 401, "a reset signs every phone out")
    ok(any("password was changed" in m["subj"] for m in mails(email, n)), "the account's email is told")
    ok(post("/api/auth/reset-password", {"token": link, "password": PW2}).status_code == 400, "a reset link works once")


@section
def reset_link_follows_the_address():
    email, tok = person("yaw")
    n = len(sent)
    post("/api/auth/forgot-password", {"email": email})
    link = re.search(r"reset_token=(\S+)", mails(email, n)[0]["body"]).group(1)
    new = f"yaw.new.{RUN}@example.com"
    two = login(email, dev=LAPTOP).get_json()["token"]
    n = len(sent)
    post("/api/auth/update-profile", {"name": "Yaw Test", "email": new, "password": PW}, tok)
    r = post("/api/auth/verify-email", {"code": code_in(mails(new, n)[0])}, tok, PHONE)
    ok(r.get_json().get("changed") is True, "the address changes")
    ok(me(two).status_code == 401, "other sign-ins end when the address changes")
    ok(me(tok).status_code == 200, "this one carries on")
    r = post("/api/auth/reset-password", {"token": link, "password": PW2})
    ok(r.status_code == 400, "a reset link sent to the old address opens nothing")
    ok(login(new, dev=PHONE).status_code == 200, "the password is as it was")


@section
def guessing_passwords():
    email, tok = person("akua")
    nobody = f"nobody.{RUN}@example.com"
    for _ in range(5):
        login(email, "wrong-guess-1", OTHER)
    r = login(email, PW, OTHER)
    ok(r.status_code == 428, "after wrong passwords the right one needs a code")
    later(20)
    r = login(email, PW, OTHER)
    ok(r.status_code == 428, "it still does twenty minutes later, on a phone the account doesn't know")
    later(60 * 30)
    ok(login(email, PW, OTHER).status_code == 428, "and the next day")
    ok(login(email, PW, PHONE).status_code == 200, "the owner's own phone signs in as always")
    n = len(sent)
    t = login(email, PW, OTHER).get_json()
    r = post("/api/auth/login-code", {"ticket": t["ticket"], "code": code_in(mails(email, n)[0])}, dev=OTHER)
    ok(r.status_code == 200, "with the code the owner is in on a new phone")
    ok(login(email, PW, OTHER).status_code == 200, "and the password is enough there from then on")
    # many wrong ones: none is looked at, and an address with no account answers the same
    a, b = [], []
    for _ in range(26):
        r1, r2 = login(email, "wrong-guess-2", THIRD), login(nobody, "wrong-guess-2", THIRD)
        a.append((r1.status_code, r1.get_json().get("error"))), b.append((r2.status_code, r2.get_json().get("error")))
    ok(a[-1][0] == 429 and a[0][0] == 401, "after twenty in an hour guessing stops")
    ok(a == b, "an address with no account answers the same, every time")
    ok(login(email, PW, THIRD).status_code == 429, "even the right password isn't looked at then")
    ok(login(email, PW, PHONE).status_code in (200, 428), "the owner's own phone isn't shut out")
    # slowly, all day long
    wrong = 0
    for hour in range(24):
        later(60)
        for _ in range(10):
            wrong += login(nobody, "wrong-guess-3", THIRD).status_code == 401
    ok(0 < wrong <= 70, f"guessing slowly all day stops too (got {wrong})")


@section
def while_email_is_down():
    """codes can't be sent: the person isn't kept out for longer than a day by someone else's guessing"""
    email, tok = person("akosua")
    for _ in range(5):
        login(email, "wrong-guess-1", OTHER)
    ready, A._email_ready = A._email_ready, lambda: False
    try:
        r = login(email, PW, LAPTOP)
        ok(r.status_code == 503 and "later" in r.get_json()["error"], "with no email to send a code, a new phone is asked to wait")
        later(60 * 25)
        sql("UPDATE users SET sign_in_guard = now() - interval '25 hours' WHERE email = %s", (email,))
        ok(login(email, PW, LAPTOP).status_code == 200, "and a day later the password is enough again")
    finally:
        A._email_ready = ready


@section
def common_passwords():
    for pw in ("myspace1", "pokemon123", "liverpool1", "charlie123", "1qaz2wsx"):
        r = post("/api/auth/signup", {"name": "Common Test", "email": f"common.{pw}.{RUN}@example.com", "password": pw})
        ok(r.status_code == 400 and r.get_json().get("weak") is True, f"a password many people use is refused ({pw[:3]}…)")


@section
def wrong_current_password():
    email, tok = person("efua")
    codes = [post("/api/auth/change-password", {"current": f"not-it-{i}", "password": PW2}, tok, PHONE).status_code for i in range(12)]
    ok(codes[0] == 403 and codes[-1] == 429, "wrong current passwords stop after ten in an hour")
    ok(post("/api/account", {"password": "not-it"}, tok, method="delete").status_code == 429, "counted together for every place that asks")
    later(61)
    ok(post("/api/auth/change-password", {"current": PW, "password": PW2}, tok, PHONE).status_code == 200, "an hour later the right one works")


# ------------------------------------------------------------ codes
@section
def code_answers_alike():
    email, _ = person("adjoa")
    nobody = f"noone.{RUN}@example.com"
    post("/api/auth/two-step", {"on": True, "password": PW}, _, PHONE, method="put")
    plain, _t = person("adwoa")
    got = {}
    for who in (plain, nobody, email):
        n = len(sent)
        r = post("/api/auth/email-code", {"email": who}, dev=OTHER)
        d = r.get_json()
        got[who] = (r.status_code, sorted(d), d.get("why"), d.get("minutes"), d.get("retry_after"), len(d.get("ticket") or ""))
        got[who + "mail"] = mails(who, n)
        t = d.get("ticket") or "x"
        w = [post("/api/auth/login-code", {"ticket": t, "code": "000001"}, dev=OTHER) for _ in range(6)]
        got[who + "tries"] = [(x.status_code, x.get_json().get("error")) for x in w]
        x = post("/api/auth/login-code/resend", {"ticket": t})
        got[who + "again"] = (x.status_code, sorted(x.get_json()))
    ok(got[plain][0] == 200 and got[plain] == got[nobody] == got[email], "asking for a code answers the same with an account, without one, and with two-step on")
    ok(got[plain + "tries"] == got[nobody + "tries"] == got[email + "tries"], "wrong codes answer the same too")
    ok(got[plain + "again"] == got[nobody + "again"] == got[email + "again"], "and asking for another")
    ok(len(got[plain + "mail"]) == 1 and not got[nobody + "mail"], "only the account gets a code")
    m = got[email + "mail"]
    ok(len(m) == 1 and not re.search(r"\b\d{6}\b", m[0]["subj"] + m[0]["body"]) and "password" in m[0]["body"], "with two-step on the email says to use the password")


@section
def guessing_codes():
    email, _ = person("kwame")
    wrong, n = 0, len(sent)
    for hour in range(24):
        for _ in range(6):
            r = post("/api/auth/email-code", {"email": email}, dev=OTHER)
            if r.status_code != 200:
                break
            t = r.get_json()["ticket"]
            for _ in range(5):
                x = post("/api/auth/login-code", {"ticket": t, "code": "000001"}, dev=OTHER)
                if x.status_code != 400 or "isn't right" not in x.get_json()["error"]:
                    break
                wrong += 1
        later(60)
    ok(0 < wrong <= 20, f"wrong codes for one account in a day stop at about fifteen (got {wrong})")
    ok(len(mails(email, n)) <= 20, f"and its inbox isn't flooded ({len(mails(email, n))} in a day)")


@section
def others_cannot_use_up_codes():
    email, _ = person("nana")
    n = len(sent)
    mine = post("/api/auth/email-code", {"email": email}, dev=PHONE).get_json()
    code = code_in(mails(email, n)[0])
    for _ in range(9):
        post("/api/auth/email-code", {"email": email}, dev=OTHER)
    r = post("/api/auth/login-code", {"ticket": mine["ticket"], "code": code}, dev=PHONE)
    ok(r.status_code == 200, "a code someone else asks for doesn't undo mine")
    ok(post("/api/auth/email-code", {"email": email}, dev=PHONE).status_code == 200, "nor use up the codes my own phone can ask for")
    n = len(sent)
    post("/api/auth/two-step", {"on": True, "password": PW}, r.get_json()["token"], PHONE, method="put")
    t = login(email, PW, LAPTOP).get_json()
    ok(t.get("code_needed") and t.get("ticket"), "nor the code that follows my password")


@section
def confirming_codes():
    email, tok = person("kojo", confirmed=False)
    wrong = 0
    for hour in range(12):
        for _ in range(5):
            x = post("/api/auth/verify-email", {"code": "000001"}, tok)
            wrong += "isn't right" in x.get_json().get("error", "")
        sql("UPDATE email_codes SET sent_at = now() - interval '2 hours', hour_started = now() - interval '2 hours'")
        post("/api/auth/resend-code", tok=tok)
        later(60)
    ok(0 < wrong <= 20, f"wrong confirming codes in a day stop too (got {wrong})")


# ------------------------------------------------------------ an address belongs to whoever receives its mail
@section
def someone_elses_sign_up():
    email = f"owner.{RUN}@example.com"
    t0 = post("/api/auth/signup", {"name": "Not Them", "email": email, "password": PW}, dev=OTHER).get_json()["token"]
    me(t0, OTHER)
    n = len(sent)
    d = post("/api/auth/email-code", {"email": email}, dev=PHONE).get_json()
    r = post("/api/auth/login-code", {"ticket": d["ticket"], "code": code_in(mails(email, n)[-1])}, dev=PHONE)
    j = r.get_json()
    ok(r.status_code == 200 and j["user"]["email_verified"] is True, "the address's owner signs in with a code")
    ok(me(t0).status_code == 401, "the sign-in made by whoever signed up with it ends")
    ok(login(email, PW, OTHER).status_code == 401, "and the password they chose no longer works")
    ok(j.get("notice") == "password_off", "the owner is told there is no password")
    ok(me(j["token"]).status_code == 200, "the owner is in")


@section
def my_own_sign_up():
    email, tok = person("maame", confirmed=False)
    n = len(sent)
    d = post("/api/auth/email-code", {"email": email}, dev=PHONE).get_json()
    r = post("/api/auth/login-code", {"ticket": d["ticket"], "code": code_in(mails(email, n)[-1])}, dev=PHONE)
    ok(r.status_code == 200 and not r.get_json().get("notice") and login(email, PW, PHONE).status_code == 200,
       "signing up and confirming with a code on the same phone keeps the password")


@section
def what_goes_with_an_address():
    for email, field in (("boss@example.com", "is_owner"), ("friend@example.com", "free_for_good")):
        sql("DELETE FROM users WHERE email = %s", (email,))
        n = len(sent)
        r = post("/api/auth/signup", {"name": "Some One", "email": email, "password": PW}, dev=OTHER).get_json()
        ok(r["user"][field] is False, f"{field} waits until the address is confirmed")
        ready, A._email_ready = A._email_ready, lambda: False          # (while email is paused nobody is asked for a code)
        ok(me(r["token"]).get_json()["user"][field] is False, f"{field} waits even while email is paused")
        A._email_ready = ready
        post("/api/auth/verify-email", {"code": code_in(mails(email, n)[0])}, r["token"])
        ok(me(r["token"]).get_json()["user"][field] is True, f"{field} comes with the confirmed address")
    gift = f"gift.{RUN}@example.com"
    post("/api/auth/signup", {"name": "Gift Test", "email": gift, "password": PW}, dev=OTHER)
    conn = A.get_db()
    ok(A._apply_gifts(conn, f"g{RUN} {gift} month 1") == 0, "a gift waits until its address is confirmed")
    sql("UPDATE users SET email_verified = TRUE WHERE email = %s", (gift,))
    ok(A._apply_gifts(conn, f"g{RUN} {gift} month 1") == 1, "and is given then")
    conn.close()


@section
def accounts_without_a_password():
    email, tok = person("kwesi")
    sql("UPDATE users SET password_hash = NULL WHERE email = %s", (email,))
    old = "UPDATE user_sessions SET signed_at = now() - interval '2 hours' WHERE user_id = %s"
    try:
        sql(old, (uid(email),))
    except Exception:
        pass
    r = post("/api/auth/update-profile", {"name": "Kwesi Test", "email": f"thief.{RUN}@example.com"}, tok)
    ok(r.status_code == 403, "with no password to ask for, a new address needs a sign-in made just now")
    r = post("/api/account", {"confirm": "DELETE"}, tok, method="delete")
    ok(r.status_code == 403, "and so does deleting the account")
    tok = post("/api/auth/sign-out-others", tok=tok, dev=PHONE).get_json()["token"]
    ok(post("/api/account", {"confirm": "DELETE"}, tok, method="delete").status_code == 403, "signing the others out doesn't make an old sign-in a new one")
    n = len(sent)
    d = post("/api/auth/email-code", {"email": email}, dev=PHONE).get_json()
    t2 = post("/api/auth/login-code", {"ticket": d["ticket"], "code": code_in(mails(email, n)[0])}, dev=PHONE).get_json()["token"]
    r = post("/api/account", {"confirm": "DELETE"}, t2, method="delete")
    ok(r.status_code == 200 and me(t2).status_code == 401, "right after signing in it deletes, and its sign-in ends")
    g = post("/api/auth/guest", {"name": "Guest"}, dev=PHONE).get_json()
    ok(post("/api/account", {"confirm": "DELETE"}, g["token"], method="delete").status_code == 200, "an account with no email deletes as before")


# ------------------------------------------------------------ emails, reports, headers
@section
def new_phone_is_told():
    email, tok = person("araba")
    n = len(sent)
    login(email, dev=PHONE)
    ok(not mails(email, n), "signing in on the usual phone sends nothing")
    login(email, dev=LAPTOP)
    ok([m["subj"] for m in mails(email, n)] == ["New sign-in to your Academic-Home account"], "a new one is told to the account's email")
    login(email, dev=LAPTOP)
    ok(len(mails(email, n)) == 1, "once")


@section
def names_in_emails():
    bad = ['<a/href="https://evil.example">Click</a>', "https://evil.example/pay", "evil.example", "Your account is locked: go to evil.example"]
    for i, name in enumerate(bad):
        email = f"names{i}.{RUN}@example.com"
        n = len(sent)
        post("/api/auth/signup", {"name": name, "email": email, "password": PW}, dev=OTHER)
        post("/api/auth/forgot-password", {"email": email})
        text = " ".join(m["body"] + m["html"] for m in mails(email, n))
        ok(len(mails(email, n)) == 2 and "evil.example" not in text, f"what someone types as a name stays out of the emails ({i + 1})")
    ok([A._mail_name(x) for x in ("Ama Mensah", "Nana-Yaa O.", "José", "O’Brien Kofi", "李 雷", "محمد علي", "प्रिया शर्मा", "")] ==
       ["Ama", "Nana-Yaa", "José", "O’Brien", "李", "محمد", "प्रिया", "there"], "real names are greeted as they are")


@section
def reports_and_headers():
    del logged[:]
    post("/api/client-error", {"message": "Failed for ama.secret@example.com", "where": "https://acadhome.vercel.app/?reset_token=abcdefghijklmnop.abcde.abcdefghijklmnopqrst",
                               "stack": "Bearer eyJ1c2VyX2lkIjoxMjM0NTY3fQ.aSxYzQ.abcdefghijklmnopqrstuvwxyz0 Unexpected token 'function' at p-x99.19a3cf4c7c.js:12"})
    line = " ".join(logged)
    ok("ama.secret" not in line and "abcdefghijklmnop" not in line and "eyJ1c2Vy" not in line, "a report never brings an address or a sign-in into the log")
    ok("p-x99.19a3cf4c7c.js:12" in line and "Unexpected token 'function'" in line, "and still says what went wrong")
    del logged[:]
    import smtplib
    for _ in range(3):
        A._email_send_result(False, smtplib.SMTPRecipientsRefused({"private.person@example.com": (451, b"later")}), "private.person@example.com")
    A._set_email_pause(0)
    ok("private.person" not in " ".join(logged), "a failed email never brings its address into the log")
    r = login(f"x.{RUN}@example.com")
    ok(r.headers.get("Cache-Control") == "no-store", "sign-in answers are never kept by a browser")


@section
def which_addresses_may_call():
    def allowed(o):
        return c.get("/api/health", headers={"Origin": o}).headers.get("Access-Control-Allow-Origin") == o
    for o in ("https://acadhome.vercel.app", "https://getdocente.vercel.app", "https://docently.vercel.app", "https://docently-1.vercel.app",
              "https://docente-1-dusky.vercel.app", "https://academic-home-do7l1rq11-master-mind-ideas.vercel.app",
              "https://academic-home-web-git-claude-11-5-research-master-mind-ideas.vercel.app"):
        ok(allowed(o), "the app's own address may call: " + o[8:40])
    for o in ("https://someone-else.vercel.app", "https://acadhome.vercel.app.example.com", "http://acadhome.vercel.app", "null",
              "https://academic-home-x.vercel.app"):
        ok(not allowed(o), "another may not: " + o)


@section
def whose_network():
    with A.app.test_request_context(headers={"True-Client-IP": "1.2.3.4", "CF-Connecting-IP": "9.9.9.9"}):
        ok(A._client_ip() == "9.9.9.9", "the visitor's address is the one the edge gives")


# ------------------------------------------------------------ one person's things stay theirs
@section
def one_persons_things():
    a, ta = person("one")
    b, tb = person("two")
    ia = uid(a)
    note = post("/api/memory", {"note": "I study nursing"}, ta).get_json()["notes"][0]["id"]
    ok(post(f"/api/memory/{note}", {"note": "changed"}, tb, method="patch").status_code == 404, "a note can't be changed by someone else")
    ok(post(f"/api/memory/{note}", tok=tb, method="delete").status_code == 404, "or deleted")
    sql("INSERT INTO surveys (id, user_id, form, collect_key) VALUES (%s, %s, %s, %s)", (("ab" * 13 + RUN)[:32], ia, json.dumps({"title": "T", "sections": []}), "k" * 32))
    sid = ("ab" * 13 + RUN)[:32]
    for path in (f"/api/surveys/{sid}", f"/api/surveys/{sid}/live", f"/api/surveys/{sid}/answers.csv", f"/api/surveys/{sid}/written/q1"):
        ok(c.get(path, headers={"Authorization": "Bearer " + tb}).status_code == 404, "a survey opens only for its maker: " + path.split(sid)[1])
    ok(post(f"/api/surveys/{sid}", tok=tb, method="delete").status_code == 404, "and only its maker deletes it")
    sql("INSERT INTO paystack_payments (reference, user_id, plan, amount) VALUES (%s, %s, 'month', 8000)", (f"dct_{RUN}", ia))
    ok(post("/api/paystack/verify", {"reference": f"dct_{RUN}"}, tb).status_code == 404, "a payment is checked only by whoever made it")
    ok(c.get("/api/paystack/payments", headers={"Authorization": "Bearer " + tb}).get_json()["payments"] == [], "and shown only to them")


@section
def paystack_notices():
    import hmac, hashlib
    a, ta = person("payer")
    ref = f"dct_w{RUN}"
    price = A.PAYSTACK_PLANS["month"][0]
    sql("INSERT INTO paystack_payments (reference, user_id, plan, amount, points) VALUES (%s, %s, 'month', %s, 50)", (ref, uid(a), price))

    def notice(amount, cur="GHS", key=b"sk_test_x", sig=None):
        raw = json.dumps({"event": "charge.success", "data": {"reference": ref, "amount": amount, "currency": cur}}).encode()
        s = sig if sig is not None else hmac.new(key, raw, hashlib.sha512).hexdigest()
        return c.post("/api/paystack/webhook", data=raw, headers={"x-paystack-signature": s, "Content-Type": "application/json"}).status_code
    plan = lambda: me(ta).get_json()["user"]["plan"]
    ok(notice(price, key=b"guess") == 401 and notice(price, sig="") == 401 and notice(price, sig="é") == 401 and plan() == "free", "a notice not signed by Paystack gives nothing")
    ok(notice(price - 1) == 200 and plan() == "free", "nor does a smaller amount")
    ok(notice(price, "NGN") == 200 and plan() == "free", "nor another currency")
    ok(notice(price) == 200 and plan() == "month", "the real one gives the pass")
    pts = sql("SELECT pass_points FROM users WHERE email = %s", (a,))["pass_points"]
    notice(price)
    ok(sql("SELECT pass_points FROM users WHERE email = %s", (a,))["pass_points"] == pts, "once")


only = set(sys.argv[1:])
for fn in SECTIONS:
    if only and fn.__name__ not in only:
        continue
    print("--", fn.__name__)
    try:
        fn()
    except Exception as e:
        ok(False, f"{fn.__name__} stopped: {type(e).__name__}: {str(e)[:120]} (line {traceback.extract_tb(e.__traceback__)[1].lineno if len(traceback.extract_tb(e.__traceback__)) > 1 else '?'})")
    sql("DELETE FROM auth_events")
print("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED")
sys.exit(1 if FAILS else 0)

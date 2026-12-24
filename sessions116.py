"""11.6: signed-in sessions, the devices an account knows, and the counts that guard sign-in.

Every sign-in is a row in user_sessions: the token a phone holds names its session (only a hash of that name is kept here),
so logging out ends it on the server. A session lives under its account's token_version: whatever raises that number (a new
password, a reset, "sign out the others") ends every other session at once. A token made before 11.6 has no session: it goes
on working until its 30 days are over or the person logs out with it (ended_tokens).

known_devices: a phone or computer an account has signed in on (a keyed hash of the app's own random device id). Signing in
somewhere new is told to the account's email, and an account someone is guessing at asks new devices for a code.

login_tickets: a sign-in waiting for its emailed code. Several can wait at once, so one person asking for a code never
undoes another's. Every function takes the caller's database cursor.
"""
import hashlib
import secrets

SESSION_DAYS = 31            # a day past the token's own 30
SESSIONS_MAX = 30            # the most sign-ins one account keeps; the oldest goes
KNOWN_DAYS = 180


def ensure(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_sessions (
            sid_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            tv INTEGER NOT NULL,
            device_hash TEXT,
            how TEXT NOT NULL,
            signed_at TIMESTAMPTZ NOT NULL DEFAULT now(),       -- when its person last showed who they are
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()       -- when its token was made
        )""")
    cur.execute("CREATE INDEX IF NOT EXISTS user_sessions_user ON user_sessions (user_id, created_at)")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS ended_tokens (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS known_devices (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            device_hash TEXT NOT NULL,
            first_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (user_id, device_hash)
        )""")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS login_tickets (
            ticket_hash TEXT PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            who TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            why TEXT NOT NULL,
            shown TEXT NOT NULL,
            device_hash TEXT,
            known BOOLEAN NOT NULL DEFAULT FALSE,
            expires_at TIMESTAMPTZ NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            sent_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )""")
    cur.execute("CREATE INDEX IF NOT EXISTS login_tickets_user ON login_tickets (user_id)")
    # the address a sign-in event was about (a keyed hash), so an address with no account is counted as one with
    cur.execute("ALTER TABLE auth_events ADD COLUMN IF NOT EXISTS who TEXT")
    cur.execute("CREATE INDEX IF NOT EXISTS auth_events_who_kind ON auth_events (who, kind, at)")
    # set while an account is being guessed at: a device it doesn't know needs a code as well as the password
    cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS sign_in_guard TIMESTAMPTZ")


def _h(value):
    return hashlib.sha256(str(value).encode("utf-8", "ignore")).hexdigest()


# ---------- sessions
def start(cur, user_id, tv, how, device_hash=None, signed_at=None):
    """A new session; returns its name (it goes into the token, and is never kept here as it is). SIGNED_AT: for a session
    that only carries on an earlier sign-in."""
    sid = secrets.token_urlsafe(24)
    cur.execute("INSERT INTO user_sessions (sid_hash, user_id, tv, device_hash, how, signed_at) VALUES (%s, %s, %s, %s, %s, COALESCE(%s, now()))",
                (_h(sid), user_id, int(tv or 0), device_hash, how, signed_at))
    cur.execute("DELETE FROM user_sessions WHERE user_id = %s AND sid_hash NOT IN "
                "(SELECT sid_hash FROM user_sessions WHERE user_id = %s ORDER BY created_at DESC, sid_hash LIMIT %s)",
                (user_id, user_id, SESSIONS_MAX))
    return sid


# the account and, in the same question to the database, what its token rests on
WITH_SESSION = ("SELECT u.*, s.tv AS _s_tv, s.signed_at AS _s_at, s.device_hash AS _s_device, "
                "EXISTS (SELECT 1 FROM ended_tokens e WHERE e.token_hash = %s) AS _t_ended "
                "FROM users u LEFT JOIN user_sessions s ON s.user_id = u.id AND s.sid_hash = %s WHERE u.id = %s")


def ask(cur, user_id, token, sid):
    cur.execute(WITH_SESSION, (_h(token), _h(sid) if sid else "", user_id))
    return cur.fetchone()


def alive(row, sid, version):
    """Whether the token this row was asked for still signs its account in."""
    now_v = int(row.get("token_version") or 0)
    if sid:
        return row.get("_s_tv") is not None and int(row["_s_tv"]) == now_v
    return not row.get("_t_ended") and int(version or 0) == now_v


def name_device(cur, user_id, sid, device_hash):
    cur.execute("UPDATE user_sessions SET device_hash = %s WHERE sid_hash = %s AND user_id = %s AND device_hash IS NULL RETURNING 1",
                (device_hash, _h(sid), user_id))
    if cur.fetchone():
        know_device(cur, user_id, device_hash)


def end(cur, user_id, token, sid):
    """Logging out: this sign-in stops working here, whoever still holds its token."""
    if sid:
        cur.execute("DELETE FROM user_sessions WHERE sid_hash = %s AND user_id = %s", (_h(sid), user_id))
    else:
        cur.execute("INSERT INTO ended_tokens (token_hash, user_id) VALUES (%s, %s) ON CONFLICT (token_hash) DO NOTHING", (_h(token), user_id))


def end_others(cur, user_id, sid):
    """Every sign-in but the one named by sid ends. Returns the account's row."""
    cur.execute("UPDATE users SET token_version = token_version + 1 WHERE id = %s RETURNING *", (user_id,))
    row = cur.fetchone()
    keep(cur, row, sid)
    return row


def keep(cur, row, sid):
    """After the account's token_version went up: this session moves on with it, the others go."""
    if row and sid:
        cur.execute("UPDATE user_sessions SET tv = %s WHERE user_id = %s AND sid_hash = %s", (int(row.get("token_version") or 0), row["id"], _h(sid)))
    if row:
        cur.execute("DELETE FROM user_sessions WHERE user_id = %s AND tv <> %s", (row["id"], int(row.get("token_version") or 0)))


def end_all(cur, user_id):
    cur.execute("UPDATE users SET token_version = token_version + 1 WHERE id = %s", (user_id,))
    cur.execute("DELETE FROM user_sessions WHERE user_id = %s", (user_id,))


# ---------- the devices an account knows
def device_known(cur, user_id, device_hash, device_id=None):
    if not device_hash:
        return False
    cur.execute("SELECT 1 FROM known_devices WHERE user_id = %s AND device_hash = %s AND last_at > now() - make_interval(days => %s)",
                (user_id, device_hash, KNOWN_DAYS))
    if cur.fetchone():
        return True
    # before 11.6: the phone whose first account this is (trial_devices) was signed in to it
    cur.execute("SELECT 1 FROM trial_devices WHERE device_id = %s AND user_id = %s", (str(device_id or ""), user_id))
    return cur.fetchone() is not None


def know_device(cur, user_id, device_hash):
    if device_hash:
        cur.execute("INSERT INTO known_devices (user_id, device_hash) VALUES (%s, %s) "
                    "ON CONFLICT (user_id, device_hash) DO UPDATE SET last_at = now()", (user_id, device_hash))


def forget_devices(cur, user_id, but=None):
    cur.execute("DELETE FROM known_devices WHERE user_id = %s AND device_hash IS DISTINCT FROM %s", (user_id, but))


# ---------- counts, by address
def note(cur, who, kind, user_id=None):
    cur.execute("INSERT INTO auth_events (user_id, kind, who) VALUES (%s, %s, %s)", (user_id, kind, who))


def count(cur, who, kind, minutes):
    cur.execute("SELECT count(*) AS n FROM auth_events WHERE who = %s AND kind = %s AND at > now() - make_interval(mins => %s)", (who, kind, int(minutes)))
    return int((cur.fetchone() or {}).get("n") or 0)


def tidy(cur):
    cur.execute("DELETE FROM user_sessions WHERE created_at < now() - make_interval(days => %s)", (SESSION_DAYS,))
    cur.execute("DELETE FROM ended_tokens WHERE at < now() - make_interval(days => %s)", (SESSION_DAYS,))
    cur.execute("DELETE FROM known_devices WHERE last_at < now() - make_interval(days => %s)", (KNOWN_DAYS,))
    cur.execute("DELETE FROM login_tickets WHERE expires_at < now() - interval '1 day'")

"""People who can sign in, their passwords and their sessions.

employee: sorts resumes with the shared rules, asks for a job or a change, and sends people to HR
hr:       does the same for the shared jobs, says yes or no to employees, and sends people to management
admin:    works as HR, and adds or removes people
viewer:   management. Meets the people from HR, and says yes or no to employees

Resumes, results and private try-outs belong to one person. The jobs are shared.
mail: this person may connect an Outlook mailbox. The administrator switches it on for each person.

While the app is being built, nobody signs in: see PROFILES.
"""
import hashlib
import os
import secrets
import time

ROLES = ("admin", "hr", "employee", "viewer")
HR = ("admin", "hr")
# Without sign-in, one click opens the desk of a profile. Each profile is a real person in the database, with own data.
OPEN = False  # the server sets this: nobody signs in, and every profile is there
PROFILES = {"employee": ("Employee", "employee"), "hr": ("HR", "admin"), "ceo": ("CEO", "viewer")}
HOURS = 12
TRIES, WAIT = 8, 15 * 60  # wrong passwords allowed for one email address, in this many seconds
SHORTEST = 10
COST = 2**15  # makes each password guess slow
_wrong: dict[str, list[float]] = {}

TABLES = """
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE COLLATE NOCASE, role TEXT, secret TEXT, temporary INTEGER DEFAULT 0, mail INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE, until REAL);"""


class Refused(Exception):
    """The text is safe to show to the person."""


def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=COST, r=8, p=3, maxmem=2**26).hex()


def _secret(password: str) -> str:
    if len(password) < SHORTEST:
        raise Refused(f"The password must have {SHORTEST} characters or more.")
    salt = os.urandom(16)
    return f"{salt.hex()}:{_hash(password, salt)}"


def _matches(password: str, secret: str) -> bool:
    salt, wanted = secret.split(":")
    return secrets.compare_digest(_hash(password, bytes.fromhex(salt)), wanted)


def slow_down(key: str) -> None:
    """Stop password guessing."""
    recent = _wrong[key] = [t for t in _wrong.get(key, []) if t > time.time() - WAIT]
    if len(recent) >= TRIES:
        raise Refused("Too many wrong tries. Please wait 15 minutes.")


def note_wrong(key: str) -> None:
    _wrong.setdefault(key, []).append(time.time())


def add(con, name: str, email: str, role: str, password: str, temporary: bool, mail: bool = False) -> int:
    name, email = name.strip(), email.strip()
    if not name or "@" not in email or role not in ROLES:
        raise Refused("Please fill in the name and a correct email address.")
    if con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise Refused("This email address already has an account.")
    return con.execute("INSERT INTO users(name, email, role, secret, temporary, mail) VALUES (?,?,?,?,?,?)", (name, email, role, _secret(password), temporary, mail and role != "viewer")).lastrowid


def sign_in(con, email: str, password: str) -> str:
    """Return a new session token."""
    email = email.strip().lower()
    slow_down(email)
    user = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    # The same work for an unknown address, so that the time does not show which addresses exist.
    if not _matches(password, user["secret"] if user and user["secret"] else "00:00") or not user:
        note_wrong(email)
        raise Refused("The email address or the password is not correct.")
    _wrong.pop(email, None)
    return new_session(con, user["id"])


def new_session(con, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE until < ?", (time.time(),))
    con.execute("INSERT INTO sessions VALUES (?,?,?)", (_key(token), user_id, time.time() + HOURS * 3600))
    return token


def _key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()  # a copy of the database does not hold usable tokens


def profile(con, key: str | None) -> dict | None:
    """The person behind a profile: the first one with this role. The first use makes the person."""
    if key not in PROFILES:
        return None
    name, role = PROFILES[key]
    find = lambda: con.execute("SELECT id, name, email, role, mail FROM users WHERE role = ? ORDER BY id LIMIT 1", (role,)).fetchone()
    if not (row := find()):
        with con:  # no password: this person cannot sign in before an administrator gives one
            con.execute("INSERT INTO users(name, email, role, secret, mail) VALUES (?,?,?,'',?)", (name, f"{key}@this-computer", role, role == "admin"))
        row = find()
    return {**dict(row), "temporary": 0, "profile": key}


def who(con, token: str | None) -> dict | None:
    row = con.execute("SELECT u.id, u.name, u.email, u.role, u.temporary, u.mail FROM sessions s JOIN users u ON u.id = s.user WHERE s.token = ? AND s.until > ?",
                      (_key(token), time.time())).fetchone() if token else None
    return dict(row) if row else None


def sign_out(con, token: str) -> None:
    con.execute("DELETE FROM sessions WHERE token = ?", (_key(token),))


def set_password(con, user_id: int, password: str, temporary: bool) -> None:
    """Change the password and end every session of this person."""
    con.execute("UPDATE users SET secret = ?, temporary = ? WHERE id = ?", (_secret(password), temporary, user_id))
    con.execute("DELETE FROM sessions WHERE user = ?", (user_id,))


def check_password(con, user_id: int, password: str) -> None:
    key = f"id {user_id}"
    slow_down(key)
    if not _matches(password, con.execute("SELECT secret FROM users WHERE id = ?", (user_id,)).fetchone()[0]):
        note_wrong(key)
        raise Refused("The old password is not correct.")

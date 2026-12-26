"""Web server and storage. Start: python -m app.server"""
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel

from . import ai, ask, jobs, learn, letters, login, model, outlook, pool, reader, rules, summary
from .resume import LANGUAGES, LEVELS, PLACES, Resume

ROOT = Path(__file__).parent.parent
DATA = Path(os.environ.get("HR_DATA", ROOT / "client-data" / "app"))
INBOX = Path(os.environ.get("HR_INBOX", DATA / "inbox"))  # one folder for each job; can be a synced OneDrive folder
COMPANY_FILE = Path(os.environ.get("HR_COMPANY", ROOT / "client-data" / "company.json"))
MAX_BYTES = 15 * 1024 * 1024
TIERS = {"good": "Good fit", "maybe": "Maybe", "few": "Few matches", "no": "Not a fit", "unread": "Could not read"}

DEPARTMENTS: dict[str, list[str]] = json.loads((Path(__file__).parent / "departments.json").read_text("utf-8"))

HOST = os.environ.get("HR_HOST", "127.0.0.1")
HTTPS = os.environ.get("HR_HTTPS") == "1"  # set this behind a proxy that gives https
LOCAL = ("127.0.0.1", "localhost", "::1", "[::1]")
# No sign-in while the app is being built: one click opens a profile. That is safe only when nobody else can reach the app,
# so a server always asks for the sign-in.
OPEN = login.OPEN = os.environ.get("HR_LOGIN", "off") != "on" and HOST in LOCAL and not HTTPS
COOKIE, PROFILE = "desk", "profile"
MAIL_EVERY = float(os.environ.get("HR_MAIL_EVERY", 5))  # minutes
NO_LOGIN = {"/api/me", "/api/login", "/api/setup", "/api/profile", "/api/examples"}
VIEWER_MAY_SEND = re.compile(r"/api/(?:logout|password|profile|jobs|jobs/\d+/ask|requests(?:/\d+)?|resumes/\d+/(?:opinion|decide|letter)|company|words/ask|feedback|keep)")
# Only this site and Microsoft Teams may show the app inside a page. The second host is for the Teams library.
SAFETY = {"Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
          "connect-src 'self' https://res.cdn.office.net; frame-ancestors 'self' https://teams.microsoft.com https://*.teams.microsoft.com https://*.cloud.microsoft",
          "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"))
_scan = threading.Lock()
setup_code = secrets.token_hex(4)  # shown where the app starts; needed for the first account


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DATA / "desk.db", timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")  # reading never waits for writing
    con.execute("PRAGMA secure_delete = ON")  # a deleted resume does not stay in the file
    return con


def start() -> None:
    (DATA / "files").mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    with closing(db()) as con, con:
        con.executescript(login.TABLES + outlook.TABLES + jobs.TABLES + pool.TABLE + learn.TABLES + """
            CREATE TABLE IF NOT EXISTS resumes(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
                owner INTEGER REFERENCES users(id) ON DELETE CASCADE, filename TEXT, sha TEXT, received TEXT, text TEXT, starts TEXT, vectors BLOB,
                decision TEXT, decided TEXT, said TEXT, origin TEXT, removed INTEGER DEFAULT 0, sender INTEGER REFERENCES users(id) ON DELETE SET NULL, second TEXT, UNIQUE(job, owner, sha));
            CREATE TABLE IF NOT EXISTS confirmed(resume INTEGER REFERENCES resumes(id) ON DELETE CASCADE, key TEXT, value INTEGER, PRIMARY KEY(resume, key));
            CREATE TABLE IF NOT EXISTS loose(id INTEGER PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE, filename TEXT, sha TEXT,
                origin TEXT, link TEXT, reason TEXT);
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);""")
        if "mail" not in {c["name"] for c in con.execute("PRAGMA table_info(users)")}:  # a database from an earlier version
            con.execute("ALTER TABLE users ADD COLUMN mail INTEGER DEFAULT 0")
        if "note" not in {c["name"] for c in con.execute("PRAGMA table_info(outlook)")}:
            con.execute("ALTER TABLE outlook ADD COLUMN note TEXT")
        jobs.upgrade(con)
        pool.upgrade(con)
        have = {c["name"] for c in con.execute("PRAGMA table_info(resumes)")}
        if "gemini" in have:
            con.execute("ALTER TABLE resumes RENAME COLUMN gemini TO second")
            have.add("second")
        for column in {"decision", "decided", "said", "origin", "second"} - have:
            con.execute(f"ALTER TABLE resumes ADD COLUMN {column} TEXT")
        if "sender" not in have:
            con.execute("ALTER TABLE resumes ADD COLUMN sender INTEGER REFERENCES users(id) ON DELETE SET NULL")
        if "shortlist" in have and "decision" not in have:
            con.execute("UPDATE resumes SET decision = 'shortlist' WHERE shortlist")
        if not setting(con, "words shared"):  # earlier, the words of HR worked for everybody at once
            first: dict[str, list[str]] = {}
            for (user_id,) in con.execute("SELECT id FROM users WHERE role IN ('admin', 'hr') ORDER BY id").fetchall():
                for label, words in learned(con, user_id).items():
                    first[label] = list(dict.fromkeys([*first.get(label, []), *words]))
                con.execute("DELETE FROM settings WHERE name = ?", (f"words {user_id}",))
            put(con, "words shared", first)


def setting(con, name: str) -> str | None:
    row = con.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def put(con, name: str, value) -> None:
    con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, json.dumps(value)))


def learned(con, user_id: int | None = None) -> dict[str, list[str]]:
    """The words that this person taught the app. Without a person: the words that everybody has."""
    return json.loads(setting(con, f"words {user_id or 'shared'}") or "{}")


def use_words(con, user_id: int | None = None) -> None:
    """Without a person: only the shared words, so that everybody sees the same result."""
    rules.words_in_use.set(rules.WORDS)
    extra: dict[str, list[str]] = {}
    for words in (learned(con), learned(con, user_id) if user_id else {}):
        for label, more in words.items():
            extra[label] = [*(extra.get(label) or rules.meanings(label)[1]), *more]
    rules.words_in_use.set({**rules.WORDS, **extra})


def me(request: Request, con) -> dict:
    user = request.state.user
    use_words(con, user["id"])
    return user


def company(con) -> dict:
    saved = setting(con, "company") or (COMPANY_FILE.read_text("utf-8") if COMPANY_FILE.exists() else "{}")
    return {**rules.COMPANY, **json.loads(saved)}


def shared(con) -> dict:
    """The rules that work for every job."""
    return {"company": company(con), "words": learned(con)}


def do(con, user: dict, job_id: int | None, change: dict) -> None:
    """Change the shared rules now."""
    if job_id:
        old = jobs.get_open(con, job_id)
        jobs.save(con, {**old, **change})
        if changes := jobs.difference(old, change):
            jobs.note(con, job_id, user["name"], jobs.in_words(changes))
        jobs.tidy_trials(con, job_id)
    elif "company" in change:
        put(con, "company", {**company(con), **change["company"]})
    else:
        words = learned(con)
        for label, more in change["words"].items():
            words[label] = list(dict.fromkeys([*words.get(label, []), *more]))
        for label, some in change.get("forget", {}).items():
            words[label] = [w for w in words.get(label, []) if w not in some]
        put(con, "words shared", {label: some for label, some in words.items() if some})
        for (name,) in con.execute("SELECT name FROM settings WHERE name GLOB 'words [0-9]*'").fetchall():  # what everybody has is nobody's own word any more
            own = json.loads(setting(con, name))
            put(con, name, {label: left for label, some in own.items() if (left := [w for w in some if w not in words.get(label, [])])})


def do_or_ask(con, user: dict, job_id: int | None, change: dict, note: str) -> dict:
    """HR sets the rules of a new job alone. After that, one person must say yes."""
    if jobs.alone(con, user, job_id):
        do(con, user, job_id, change)
        return {"done": True}
    return {"asked": jobs.ask(con, user["id"], job_id, change, note, shared(con)), "who": jobs.approver(con, user["role"])}


def hr_only(request: Request) -> dict:
    user = request.state.user
    if user["role"] not in login.HR:
        raise HTTPException(403, "Only HR can do this. You can ask HR for a change.")
    return user


def own_resume(con, resume_id: int, user: dict) -> sqlite3.Row:
    row = con.execute("SELECT * FROM resumes WHERE id = ? AND owner = ? AND NOT removed", (resume_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "This resume does not exist.")
    return row


def drop_files(con, shas) -> None:
    """Delete these files, if no other person or job still uses them."""
    for sha in set(shas) - {None}:
        if not con.execute("SELECT 1 FROM resumes WHERE sha = ? AND NOT removed UNION SELECT 1 FROM loose WHERE sha = ?", (sha, sha)).fetchone():
            for path in (DATA / "files").glob(sha + ".*"):
                path.unlink(missing_ok=True)


def for_model(text: str) -> tuple[str, bytes | None]:
    """The lines that the small language model compares later, and their vectors."""
    if not text or not model.ready():
        return "[]", None
    resume = Resume(text)
    starts = rules.lines_for_model(resume)
    return json.dumps(starts), model.embed([resume.line_at(s).text for s in starts]).tobytes() if starts else None


def take_in(con, job_id: int, owner: int, filename: str, data: bytes, origin: str | None = None, by_hand: bool = False) -> bool:
    """Store one resume. Return False when this person already has the same file in this job.
    A deleted resume comes back only when a person adds it by hand."""
    sha = hashlib.sha256(data).hexdigest()
    old = con.execute("SELECT id, removed FROM resumes WHERE job = ? AND owner = ? AND sha = ?", (job_id, owner, sha)).fetchone()
    if old and not (old["removed"] and by_hand):
        return False
    path = DATA / "files" / (sha + Path(filename).suffix.lower())
    path.write_bytes(data)
    text = reader.read(path) if path.suffix in reader.READABLE else ""
    starts, blob = for_model(text)
    if old:
        con.execute("DELETE FROM resumes WHERE id = ?", (old["id"],))
    con.execute("INSERT INTO resumes(job, owner, filename, sha, received, text, starts, vectors, origin) VALUES (?,?,?,?,?,?,?,?,?)",
                (job_id, owner, filename, sha, datetime.now().isoformat(timespec="seconds"), text, starts, blob, origin))
    return True


def scan(con, job: dict) -> None:
    """Take in new files from the folder of this job. They go to the person who made the job."""
    if job["creator"] is None or job["filled"]:
        return
    folder = INBOX / job["folder"]
    folder.mkdir(exist_ok=True)
    with _scan:
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix.lower() in reader.READABLE | {".doc"} and not path.name.startswith(("~", ".")) and path.stat().st_size <= MAX_BYTES:
                with con:
                    take_in(con, job["id"], job["creator"], path.name, path.read_bytes())


def check_mail(con, user_id: int) -> tuple[int, int]:
    """Take the resumes out of the Outlook folder of this person. Return how many came, and how many new emails were there."""
    came, not_used = 0, []

    def keep(message: dict, name: str, data: bytes | None) -> None:
        nonlocal came
        origin = f"{message['sender']}, “{message['subject']}”, {message['date'][:10]}"
        aside = lambda reason, sha=None: con.execute("INSERT INTO loose(user, filename, sha, origin, link, reason) VALUES (?,?,?,?,?,?)", (user_id, name, sha, origin, message["link"], reason))
        if data is None:
            return aside("I cannot read this. It is another file type, a link, an email inside an email, or larger than 15 MB.")
        sha = hashlib.sha256(data).hexdigest()
        path = DATA / "files" / (sha + Path(name).suffix.lower())
        path.write_bytes(data)
        text = reader.read(path) if path.suffix in reader.READABLE else ""
        if text and not outlook.looks_like_resume(Resume(text, name)):
            not_used.append(sha)
            return aside("This does not look like a resume.")
        jobs = [dict(j) for j in con.execute("SELECT id, title FROM jobs WHERE filled IS NULL")]
        job = jobs[0]["id"] if len(jobs) == 1 else outlook.find_job(jobs, f"{message['subject']} {Path(name).stem}", message["preview"])
        if job is None:
            return aside(None, sha)
        came += take_in(con, job, user_id, name, data, origin)

    emails = outlook.check(con, user_id, keep)
    drop_files(con, not_used)
    return came, emails


def watch_mail() -> None:
    while True:
        try:
            with closing(db()) as con:
                everyone = con.execute("SELECT o.user FROM outlook o JOIN users u ON u.id = o.user WHERE u.mail AND o.token IS NOT NULL AND o.folder IS NOT NULL").fetchall()
            for (user_id,) in everyone:
                try:
                    with closing(db()) as con:
                        check_mail(con, user_id)
                except outlook.Problem:
                    pass  # it is stored, and the person sees it
                except Exception as e:  # one mailbox must not stop the reading for everybody
                    print("Mail check failed:", type(e).__name__, flush=True)
                    with closing(db()) as con, con:
                        con.execute("UPDATE outlook SET problem = ? WHERE user = ?", ("Something went wrong in the app. I will try again.", user_id))
        except Exception as e:
            print("Mail check failed:", type(e).__name__, flush=True)
        time.sleep(MAIL_EVERY * 60)


UNREAD = {"tier": "unread", "score": None, "checks": [], "flags": [], "notes": [], "breakdown": [], "text": "", "heads": [], "trainable": "", "line": "", "strong": [], "gaps": [], "asks": [],
          "top": "", "gap": "The file cannot be read", "action": summary.ACTION["unread"], "met": 0, "musts": 0, "firm": 0, "firms": 0}


def is_open(c: dict) -> bool:
    """A need of the job that the resume does not answer clearly."""
    return c["group"] != "company" and c["kind"] != "ask" and c["status"] in ("partly", "missing")


def confirmed(con, job_id: int) -> dict[int, dict[str, bool]]:
    """{resume: {need: yes or no}}, what the owners of the resumes know."""
    marks: dict[int, dict[str, bool]] = {}
    for m in con.execute("SELECT c.* FROM confirmed c JOIN resumes r ON r.id = c.resume WHERE r.job = ?", (job_id,)):
        marks.setdefault(m["resume"], {})[m["key"]] = bool(m["value"])
    return marks


def judge(con, job: dict, rows: list, marks: dict[int, dict[str, bool]]) -> tuple[list[dict], dict[int, Resume]]:
    """Check resumes against the rules of a job. Sort the people, the best one first, with the reasons."""
    company_rules, today = company(con), datetime.now().date().isoformat()
    people, resumes = [], {}
    for row in rows:
        base = {"id": row["id"], "sha": row["sha"], "file": row["filename"], "received": row["received"], "decision": row["decision"], "origin": row["origin"], "opinions": {}, "turn": "", "by": "", "today": row["received"][:10] == today}
        if not row["text"]:
            people.append({**base, **UNREAD, "name": row["filename"],
                           "verdict": "This is an old Word file (.doc). I cannot read it. Open it, save it as PDF, and add it again." if row["filename"].lower().endswith(".doc") else
                           "I could not read this file. It can be a scan or a photo. Please open it, or ask for a Word or PDF copy."})
            continue
        r = resumes[row["id"]] = Resume(row["text"], row["filename"])
        starts = json.loads(row["starts"])
        vectors = (starts, np.frombuffer(row["vectors"], np.float32).reshape(len(starts), -1)) if row["vectors"] and model.ready() else None
        result = rules.screen(r, job["criteria"], company_rules, job["off"], marks.get(row["id"], {}), vectors, job["trainable"])
        second = json.loads(row["second"] or "{}")
        for c in result["checks"]:  # what the AI found. It changes nothing until a person says yes.
            if is_open(c) and c["key"] in second.get("points", {}):
                c["found"] = second["points"][c["key"]] or {}
        if second.get("scan"):
            result["flags"].insert(0, "The AI read this scan. Compare important lines with the original file.")
        people.append({**base, "name": r.name, "text": r.shown, "heads": [l.start for l in r.lines if l.heading], **result, **summary.about(r, result, job["place"])})
    order = list(TIERS)
    people.sort(key=lambda p: (order.index(p["tier"]), -(p["score"] or 0), p["name"]))
    for n, p in enumerate(people, 1):
        p["rank"] = n
    rules.stand_out([p for p in people if p["tier"] != "unread"])
    return people, resumes


def results(con, job: dict, owner: int, one: int | None = None) -> tuple[list[dict], dict[int, Resume]]:
    """The own desk of one person. With one: only that resume."""
    use_words(con, owner)
    rows = con.execute("SELECT * FROM resumes WHERE job = ? AND owner = ? AND NOT removed AND id = coalesce(?, id)", (job["id"], owner, one)).fetchall()
    return judge(con, job, rows, confirmed(con, job["id"]))


def shortlist(con, job: dict) -> list[dict]:
    """The shared list. The shared rules and words sort it, so that everybody sees the same. What a colleague marked in the technical check counts."""
    if job["filled"]:
        return []
    use_words(con)
    said, members, marks = pool.opinions(con, job["id"]), pool.members(con, job["id"]), confirmed(con, job["id"])
    for sha, (row, *_) in members.items():
        marks[row["id"]] = {**marks.get(row["id"], {}), **said.get(sha, {}).get("check", {}).get("marks", {})}
    people = judge(con, job, [rows[0] for rows in members.values()], marks)[0]
    for p in people:
        p["by"] = " and ".join(dict.fromkeys(row["chosen_by"] for row in members[p["sha"]]))
    return with_opinions(con, job, people)


def with_opinions(con, job: dict, people: list[dict]) -> list[dict]:
    """What the others said about the people on the shortlist, and whose turn it is."""
    said = pool.opinions(con, job["id"])
    for p in people:
        if p["decision"] == "shortlist" and not job["filled"]:
            p["opinions"] = {step: o for step, o in said.get(p["sha"], {}).items() if o["value"]}
            p["turn"] = pool.turn(said.get(p["sha"], {}))
    return people


def people_for(con, job: dict, user: dict, on_list: bool) -> list[dict]:
    """The shortlist, or the desk: the own one, and for management the people on the desks of HR."""
    if on_list:
        return shortlist(con, job)
    if user["role"] != "viewer":
        return with_opinions(con, job, results(con, job, user["id"])[0])
    if job["filled"]:  # the archive is for HR
        return []
    use_words(con)
    rows = {r["sha"]: r for r in con.execute("SELECT r.* FROM resumes r JOIN users u ON u.id = r.owner WHERE r.job = ? AND NOT r.removed AND u.role IN ('admin', 'hr') ORDER BY r.decision = 'shortlist', r.id DESC", (job["id"],))}
    return with_opinions(con, job, judge(con, job, list(rows.values()), confirmed(con, job["id"]))[0])


@app.middleware("http")
async def guard(request: Request, call_next):
    path, changes = request.url.path, request.method not in ("GET", "HEAD")
    refuse = lambda status, text: JSONResponse({"detail": text}, status, headers=SAFETY)
    if OPEN and request.headers.get("host", "").rsplit(":", 1)[0] not in LOCAL:  # another site must not get in under its own name
        return refuse(403, "Without sign-in, the app works only on this computer: http://localhost")
    if changes and (request.headers.get("origin") or "").split("//")[-1] != request.headers.get("host"):
        return refuse(403, "Blocked: the request came from another site.")
    with closing(db()) as con:
        user = request.state.user = login.profile(con, request.cookies.get(PROFILE)) if OPEN else login.who(con, request.cookies.get(COOKIE))
    if path.startswith("/api/") and path not in NO_LOGIN:
        if user and path.startswith("/api/outlook") and not user["mail"]:
            return refuse(403, "Your administrator did not allow you to connect Outlook.")
        if not user:
            return refuse(401, "Please choose a profile." if OPEN else "Please sign in.")
        if user["temporary"] and not VIEWER_MAY_SEND.fullmatch(path):
            return refuse(403, "Please choose your own password first.")
        if user["role"] == "viewer" and changes and not VIEWER_MAY_SEND.fullmatch(path):
            return refuse(403, "You can look at the shortlist, but you cannot change it.")
    response = await call_next(request)
    response.headers.update(SAFETY | {"Cache-Control": "no-store" if path.startswith("/api/") else "no-cache"})
    return response


@app.exception_handler(login.Refused)
async def refused(_, error):
    return JSONResponse({"detail": str(error)}, 400)


@app.get("/")
def page():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


# ---------- sign in ----------

class SignIn(BaseModel):
    email: str
    password: str


class FirstAccount(SignIn):
    name: str
    code: str


class NewPerson(SignIn):
    name: str
    role: str
    mail: bool = False


class Rights(BaseModel):
    role: str
    mail: bool


class NewPassword(BaseModel):
    old: str
    new: str


class Reset(BaseModel):
    password: str


def with_session(token: str) -> JSONResponse:
    response = JSONResponse({"ok": True})
    # Teams shows the app inside its own page. That needs SameSite=None, and guard() checks where each change comes from.
    response.set_cookie(COOKIE, token, max_age=login.HOURS * 3600, httponly=True, secure=HTTPS, samesite="none" if HTTPS else "lax")
    return response


def admin_only(request: Request) -> None:
    if request.state.user["role"] != "admin":
        raise HTTPException(403, "Only an administrator can do this.")


@app.get("/api/me")
def who_am_i(request: Request):
    with closing(db()) as con:
        if OPEN:
            return {"user": request.state.user, "first": False, "profiles": [{"key": key, "label": label, **what_waits(con, login.profile(con, key))} for key, (label, _) in login.PROFILES.items()],
                    "empty": not con.execute("SELECT 1 FROM jobs").fetchone()}
        return {"user": request.state.user, "first": not con.execute("SELECT 1 FROM users WHERE secret != ''").fetchone()}


def what_waits(con, user: dict) -> dict:
    """The numbers on the card of a profile."""
    todo = [j for j in with_numbers(con, all_jobs(con), user) if not j["filled"]]
    add = lambda key: sum(j[key] for j in todo)
    step = {"viewer": "ceo", "employee": "check"}.get(user["role"], "invite")
    return {"name": user["name"], "read": 0 if user["role"] == "viewer" else add("waiting"), "step": step, "people": add(step), "requests": sum(q["may"] for q in jobs.requests(con, user, shared(con)))}


class Profile(BaseModel):
    name: str


@app.post("/api/profile")
def choose_profile(body: Profile):
    if not OPEN or body.name not in login.PROFILES:
        raise HTTPException(400, "This profile does not exist.")
    response = JSONResponse({"ok": True})
    response.set_cookie(PROFILE, body.name, max_age=365 * 86400, samesite="lax")
    return response


@app.post("/api/setup")
def first_account(body: FirstAccount):
    login.slow_down("setup")
    if not secrets.compare_digest(body.code.strip().encode(), setup_code.encode()):
        login.note_wrong("setup")
        raise HTTPException(400, "The setup code is not correct. You find it in the window where the app started.")
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM users WHERE secret != ''").fetchone():
            raise HTTPException(400, "The first account already exists. Please sign in.")
        user_id = login.add(con, body.name, body.email, "admin", body.password, False, mail=True)
        if profile := con.execute("SELECT id FROM users WHERE role = 'admin' AND secret = ''").fetchone():
            # The first account takes over the desk that the profile HR had without sign-in.
            row = con.execute("SELECT name, email, secret FROM users WHERE id = ?", (user_id,)).fetchone()
            con.execute("DELETE FROM users WHERE id = ?", (user_id,))
            con.execute("UPDATE users SET name = ?, email = ?, secret = ? WHERE id = ?", (*row, profile["id"]))
            user_id = profile["id"]
        return with_session(login.new_session(con, user_id))


@app.post("/api/login")
def sign_in(body: SignIn):
    with closing(db()) as con, con:
        return with_session(login.sign_in(con, body.email, body.password))


@app.post("/api/logout")
def sign_out(request: Request):
    with closing(db()) as con, con:
        login.sign_out(con, request.cookies[COOKIE])
    return {"ok": True}


@app.post("/api/password")
def change_password(body: NewPassword, request: Request):
    user = request.state.user
    with closing(db()) as con, con:
        login.check_password(con, user["id"], body.old)
        login.set_password(con, user["id"], body.new, False)
        return with_session(login.new_session(con, user["id"]))


@app.get("/api/users")
def users(request: Request):
    admin_only(request)
    with closing(db()) as con:
        return [dict(r) for r in con.execute("""SELECT u.id, u.name, u.email, u.role, u.temporary, u.mail, o.address, o.shared, o.folder_name
            FROM users u LEFT JOIN outlook o ON o.user = u.id AND o.token IS NOT NULL ORDER BY u.name""")]


@app.post("/api/users")
def add_user(body: NewPerson, request: Request):
    admin_only(request)
    with closing(db()) as con, con:
        login.add(con, body.name, body.email, body.role, body.password, True, body.mail)
    return {"ok": True}


@app.put("/api/users/{user_id}")
def change_rights(user_id: int, body: Rights, request: Request):
    """What a person may do. It works at once, also for a person who is signed in."""
    admin_only(request)
    if body.role not in login.ROLES:
        raise HTTPException(400, "This role does not exist.")
    if user_id == request.state.user["id"] and body.role != "admin":
        raise HTTPException(400, "You cannot take your own administrator role away.")
    mail = body.mail and body.role != "viewer"
    with closing(db()) as con, con:
        con.execute("UPDATE users SET role = ?, mail = ? WHERE id = ?", (body.role, mail, user_id))
        if not mail:
            outlook.disconnect(con, user_id)
    return {"ok": True}


@app.post("/api/users/{user_id}/reset")
def reset_password(user_id: int, body: Reset, request: Request):
    admin_only(request)
    with closing(db()) as con, con:
        login.set_password(con, user_id, body.password, True)
    return {"ok": True}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, request: Request):
    """Delete the account and its private resumes. The shared jobs stay."""
    admin_only(request)
    if user_id == request.state.user["id"]:
        raise HTTPException(400, "You cannot delete your own account.")
    with closing(db()) as con, con:
        shas = [r[0] for r in con.execute("SELECT sha FROM resumes WHERE owner = ? UNION SELECT sha FROM loose WHERE user = ?", (user_id, user_id))]
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))
        con.execute("DELETE FROM settings WHERE name = ?", (f"words {user_id}",))
        drop_files(con, shas)
    return {"ok": True}


# ---------- jobs and resumes ----------

def all_jobs(con, user_id: int | None = None) -> list[dict]:
    """Every job, open ones first, with the numbers that everybody can follow. No name and no result of a person."""
    today, out = datetime.now().date(), []
    for row in con.execute("SELECT id FROM jobs ORDER BY filled IS NOT NULL, id DESC").fetchall():
        job = jobs.get(con, row["id"], user_id)
        job["described"] = bool(job.pop("description"))  # long, and the list does not show it
        job.update(pool.numbers(con, job["id"]))
        job["received"] = con.execute("SELECT count(DISTINCT sha) FROM resumes WHERE job = ? AND NOT removed", (job["id"],)).fetchone()[0]
        job["days"] = ((datetime.fromisoformat(job["filled"]).date() if job["filled"] else today) - datetime.fromisoformat(job["created"]).date()).days
        out.append(job)
    return out


def with_numbers(con, some: list[dict], user: dict) -> list[dict]:
    """The numbers of the own desk. For management: the desks of HR."""
    today = datetime.now().date().isoformat()
    for job in some:
        if user["role"] == "viewer":
            job["count"] = con.execute("SELECT count(DISTINCT r.sha) FROM resumes r JOIN users u ON u.id = r.owner WHERE r.job = ? AND NOT r.removed AND u.role IN ('admin', 'hr')", (job["id"],)).fetchone()[0]
            job["today"] = job["waiting"] = job["asking"] = 0
        else:
            job["count"], job["today"], job["waiting"], job["asking"] = con.execute("""SELECT count(*), coalesce(sum(substr(received, 1, 10) = ?), 0), coalesce(sum(decision IS NULL), 0), coalesce(sum(decision = 'ask'), 0)
                FROM resumes WHERE job = ? AND owner = ? AND NOT removed""", (today, job["id"], user["id"])).fetchone()
    return some


@app.get("/api/state")
def state(request: Request):
    with closing(db()) as con:
        user = me(request, con)
        every = jobs.requests(con, user, shared(con))
        common = {"me": user, "requests": [q for q in every if q["may"] or q["mine"]], "asks": jobs.approver(con, user["role"]), "alone": jobs.alone(con, user), "company": company(con), "offices": rules.COMPANY["offices"], "reasons": jobs.REASONS, "ai": ai.about(),
                  "places": list(PLACES), "languages": list(LANGUAGES)}
        if user["role"] == "viewer":
            return {**common, "jobs": with_numbers(con, all_jobs(con), user)}
        for row in con.execute("SELECT id FROM jobs").fetchall():
            scan(con, jobs.get(con, row["id"]))
        week = con.execute("""SELECT count(*) AS reviewed, coalesce(sum((said = 'good' AND decision = 'no') OR (said = 'no' AND decision = 'shortlist')), 0) AS differed
            FROM resumes WHERE owner = ? AND NOT removed AND decision IS NOT NULL AND decided >= ?""", (user["id"], (datetime.now() - timedelta(days=7)).isoformat())).fetchone()
        return {**common, "week": dict(week), "loose": loose(con, user["id"]), "outlook": {"ready": outlook.ready() and bool(user["mail"]), **mail_state(con, user["id"])},
                "jobs": with_numbers(con, all_jobs(con, user["id"]), user), "inbox": str(INBOX), "model": model.ready()}


def mail_state(con, user_id: int) -> dict:
    """Does the mail really work? The home page says it in one line."""
    box = con.execute("SELECT token IS NOT NULL AS live, folder, folder_name, checked, problem, note FROM outlook WHERE user = ?", (user_id,)).fetchone()
    if not box:
        return {"on": False, "say": ""}
    late = box["checked"] and datetime.now() - datetime.fromisoformat(box["checked"]) > timedelta(minutes=3 * MAIL_EVERY + 5)
    say = "ended" if not box["live"] else "folder" if not box["folder"] else "problem" if box["problem"] else "late" if late else "good"
    return {"on": bool(box["live"]), "say": say, "folder": box["folder_name"], "checked": box["checked"], "problem": box["problem"], "note": box["note"]}


def loose(con, user_id: int) -> list[dict]:
    """Resumes that came by email, but without a clear job."""
    return [dict(r) for r in con.execute("SELECT id, filename, origin, link FROM loose WHERE user = ? AND sha IS NOT NULL ORDER BY id", (user_id,))]


@app.get("/api/positions/excel")
def positions_excel():
    with closing(db()) as con:
        every = all_jobs(con)
    status = lambda j: f"Archive, {j['filled']}: {jobs.REASONS[j['reason']]}" if j["filled"] else "Open"
    rows = [["Job", "Department", "Place", "Open positions", "Filled positions", "All positions", "Status", "Opened on", "Days open", "Resumes received", "On the shortlist", "In the technical check", "Management wants to meet", "Invited"]]
    rows += [[j["title"], j["department"], j["place"], 0 if j["filled"] else j["positions"] - j["hired"], j["hired"], j["positions"], status(j), j["created"], j["days"], j["received"], j["listed"], j["check"], j["meet"], j["invited"]] for j in every]
    return workbook("open-positions.xlsx", rows, [34, 20, 14, 14, 14, 14, 34, 14, 12, 16, 16, 16, 16, 12])


@app.post("/api/jobs")
def new_job(request: Request, text: str = Form(""), title: str = Form(""), positions: int = Form(1), department: str = Form(""), place: str = Form(""), note: str = Form(""), file: UploadFile | None = File(None)):
    """HR makes a job. Everybody else asks HR for one."""
    if file and file.filename:
        path = DATA / "files" / ("jd-" + secrets.token_hex(8) + Path(file.filename).suffix.lower())
        path.write_bytes(file.file.read(MAX_BYTES))
        text = (reader.read(path) if path.suffix in reader.READABLE else "") or text
        path.unlink()
    title = title.strip()[:80]
    if not text.strip() and not title:
        raise HTTPException(400, "Please write a job title, or paste the job description.")
    with closing(db()) as con, con:
        user = me(request, con)
        read = rules.suggest(text if text.strip() else title)
        job = {"title": title or read["title"], "criteria": read["criteria"], "positions": positions, "description": text.strip(),
               "department": department.strip()[:60] or read["department"] or rules.suggest(title or read["title"])["department"], "place": place.strip()[:60] or read["place"]}
        if user["role"] not in login.HR:
            return {"asked": jobs.ask(con, user["id"], None, job, note, shared(con)), "who": "HR"}
        job_id = jobs.add(con, INBOX, job, user["id"])
        jobs.note(con, job_id, user["name"], "New job")
        return {"unused": read["unused"], **jobs.get(con, job_id)}


@app.post("/api/jobs/{job_id}/copy")
def copy_job(job_id: int, request: Request):
    user = hr_only(request)
    with closing(db()) as con, con:
        old = jobs.get(con, job_id)
        new_id = jobs.add(con, INBOX, {**{k: old[k] for k in ("criteria", "off", "trainable", "positions", "description", "department", "place")}, "title": f"{old['title']} (copy)"}, user["id"])
        jobs.note(con, new_id, user["name"], f"New job, a copy of {old['title']}")
        return jobs.get(con, new_id)


@app.get("/api/jobs/{job_id}")
def show_job(job_id: int, request: Request, which: str = ""):
    """which=shortlist: the shared list, with the shared rules."""
    with closing(db()) as con:
        user, on_list = me(request, con), which == "shortlist"
        job = jobs.get(con, job_id, None if on_list or user["role"] == "viewer" else user["id"])
        if user["role"] != "viewer":
            scan(con, job)
        people = people_for(con, job, user, on_list)
        mine, ours = learned(con, user["id"]), learned(con)
        use_words(con, user["id"])
        for c in job["criteria"]:
            req = rules.understand(c["text"])
            c["label"], c["name"], c["kind"] = req["label"], req.get("name", req["label"]), req["kind"]
            c["words"] = [*{w.lstrip("=~").lower(): w.lstrip("=~") for w in req["terms"] if w.lstrip("=~").lower() != c["name"].lower()}.values()] if req["kind"] == "skill" else None
            c["learned"], c["ours"] = mine.get(c["name"], []), ours.get(c["name"], [])
            # the word group that a person can add to by marking words in a resume
            c["teach"] = (c["name"] if req["kind"] == "skill" else req["topic"] if req["kind"] == "years" else "").split(" or ")[0]
        ideas = {**rules.ideas(job["title"], job["criteria"]), "ours": learn.from_earlier_jobs(con, job, [jobs.get(con, j["id"]) for j in con.execute("SELECT id FROM jobs")])}
        return {"job": job, "which": "shortlist" if on_list else "", "people": people, "note": summary.batch(people) if people else "", "best": summary.best(people), "ideas": ideas, "history": jobs.history(con, job_id),
                "asked": next((q for q in jobs.requests(con, user, shared(con)) if q["job"] == job_id and q["state"] == "waiting" and q["mine"]), None), "noticed": noticed(con, job_id, user)}


def noticed(con, job_id: int, user: dict) -> list[dict]:
    """What the decisions say about the shared rules of this job. Only people that this person may see are the proof: the shortlist, and the last decisions on the own desk."""
    job = jobs.get(con, job_id)
    if job["filled"]:
        return []
    on_list, own = shortlist(con, job), []
    if user["role"] != "viewer":
        rows = con.execute("SELECT * FROM resumes WHERE job = ? AND owner = ? AND NOT removed AND decision IN ('shortlist', 'no') ORDER BY decided DESC LIMIT 80", (job_id, user["id"])).fetchall()
        own = judge(con, job, rows, confirmed(con, job_id))[0]
    stopped = {p["sha"] for p in on_list if p["turn"] == "stopped"}
    refused = {p["sha"]: p for p in [*own, *on_list] if p["checks"] and (p["sha"] in stopped or p["decision"] == "no")}
    liked = {p["sha"]: p for p in [*own, *on_list] if p["checks"] and p["decision"] == "shortlist" and p["sha"] not in refused}
    kept = dict(con.execute("SELECT what, seen FROM kept WHERE user = ? AND job = ?", (user["id"], job_id)).fetchall())
    return learn.noticed(job, list(liked.values()), list(refused.values()), kept)


def read_criteria(criteria: list[dict]) -> list[dict]:
    """A new line can hold two needs: "Excel, SAP"."""
    return [{"group": "nice" if c["group"] == "nice" else "must", "text": text} for c in criteria for text in (rules.split_requirements(c["text"]) if c.get("new") else [c["text"]])]


class JobChange(BaseModel):
    title: str | None = None
    criteria: list[dict] | None = None
    off: list[str] | None = None
    trainable: bool | None = None
    positions: int | None = None
    hired: int | None = None
    description: str | None = None
    department: str | None = None
    place: str | None = None

    def fields(self) -> dict:
        """What this change names, cleaned."""
        new = {k: v.strip() if isinstance(v, str) else v for k, v in self.model_dump().items() if v is not None}
        if "criteria" in new:
            new["criteria"] = read_criteria(new["criteria"])
        if not new.get("title", "x"):
            del new["title"]
        return new


@app.put("/api/jobs/{job_id}")
def change_job(job_id: int, body: JobChange, request: Request):
    """HR changes the details of a job for everybody. The rules of a used job need a yes: see share_rules."""
    user = hr_only(request)
    with closing(db()) as con, con:
        me(request, con)
        new = body.fields()
        if any(k in new for k in jobs.RULES) and jobs.difference(jobs.get_open(con, job_id), {k: v for k, v in new.items() if k in jobs.RULES}) and not jobs.alone(con, user, job_id):
            raise HTTPException(400, "The CEO says yes or no to a change of the rules. Try the change first, then ask.")
        do(con, user, job_id, new)
    return {"ok": True}


class JobRules(BaseModel):
    criteria: list[dict] | None = None
    off: list[str] | None = None
    trainable: bool | None = None
    read_again: bool = False  # take the needs from the job description


@app.put("/api/jobs/{job_id}/rules")
def try_rules(job_id: int, body: JobRules, request: Request):
    """Each person can try other rules. Only this person sees the effect. HR sets the rules of a new job at once for everybody."""
    with closing(db()) as con, con:
        user = me(request, con)
        job, unused = jobs.get_open(con, job_id, user["id"]), []
        if body.read_again:
            again = rules.suggest(job["description"])
            job["criteria"], unused = again["criteria"], again["unused"]
        elif body.criteria is not None:
            job["criteria"] = read_criteria(body.criteria)
        for key in ("off", "trainable"):
            if getattr(body, key) is not None:
                job[key] = getattr(body, key)
        if user["role"] in login.HR and jobs.unused(con, job_id):
            do(con, user, job_id, {k: job[k] for k in jobs.RULES})
        else:
            jobs.try_rules(con, user["id"], job_id, job)
    return {"ok": True, "unused": unused}


@app.delete("/api/jobs/{job_id}/rules")
def forget_rules(job_id: int, request: Request):
    """Back to the shared rules."""
    with closing(db()) as con, con:
        con.execute("DELETE FROM trials WHERE user = ? AND job = ?", (request.state.user["id"], job_id))
    return {"ok": True}


class Note(BaseModel):
    note: str = ""


@app.post("/api/jobs/{job_id}/rules")
def share_rules(job_id: int, body: Note, request: Request):
    """The rules that this person tries shall work for everybody: ask for it."""
    with closing(db()) as con, con:
        user = me(request, con)
        return do_or_ask(con, user, job_id, {k: v for k, v in jobs.get_open(con, job_id, user["id"]).items() if k in jobs.RULES}, body.note)


class AskFor(BaseModel):
    job: int
    change: dict
    note: str = ""


@app.post("/api/requests")
def ask_for(body: AskFor, request: Request):
    """Everybody can ask for a change of a job: a rule, or a detail such as the title or the place."""
    change = JobChange(**{k: v for k, v in body.change.items() if k in (*jobs.RULES, "title", "department", "place", "positions", "description")}).fields()
    with closing(db()) as con, con:
        user = me(request, con)
        jobs.get_open(con, body.job)
        return do_or_ask(con, user, body.job, change, body.note)


class Answer(BaseModel):
    yes: bool
    text: str = ""


@app.post("/api/requests/{request_id}")
def answer_request(request_id: int, body: Answer, request: Request):
    """One person answers: HR, or the CEO when HR asks. After a yes, the change works for everybody at once."""
    with closing(db()) as con, con:
        user = me(request, con)
        if change := jobs.answer(con, INBOX, request_id, user, body.yes, body.text, shared(con)):
            do(con, user, None, change)
    return {"ok": True}


@app.delete("/api/requests/{request_id}")
def forget_request(request_id: int, request: Request):
    """Take a request back. An answered one only leaves the home page: it belongs to the knowledge of the company."""
    with closing(db()) as con, con:
        con.execute("DELETE FROM requests WHERE id = ? AND user = ? AND state = 'waiting'", (request_id, request.state.user["id"]))
        con.execute("UPDATE requests SET away = 1 WHERE id = ? AND user = ?", (request_id, request.state.user["id"]))
    return {"ok": True}


class Filled(BaseModel):
    filled: bool
    reason: str = ""


@app.post("/api/jobs/{job_id}/filled")
def archive_job(job_id: int, body: Filled, request: Request):
    """Nobody can delete a job. HR moves it to the archive when all positions are filled, or with a reason, and can open it again."""
    user = hr_only(request)
    if body.reason not in jobs.REASONS:
        raise HTTPException(400, "This reason does not exist.")
    with closing(db()) as con, con:
        job = jobs.get(con, job_id)
        still = job["positions"] - job["hired"]
        if body.filled and still and not body.reason:
            raise HTTPException(400, f"{still} position{'s are' if still > 1 else ' is'} still open. Change the number of filled positions first, or choose another reason.")
        con.execute("UPDATE jobs SET filled = ?, filled_by = ?, reason = ? WHERE id = ?",
                    (datetime.now().date().isoformat() if body.filled else None, user["name"] if body.filled else None, body.reason if body.filled else "", job_id))
        jobs.note(con, job_id, user["name"], f"To the archive: {jobs.REASONS[body.reason]}" if body.filled else "Open again")
    return {"ok": True}


@app.post("/api/jobs/{job_id}/resumes")
def add_resumes(job_id: int, files: list[UploadFile], request: Request):
    added, same, refused = 0, 0, []
    with closing(db()) as con:
        jobs.get_open(con, job_id)
        for f in files:
            data = f.file.read(MAX_BYTES + 1)
            name = Path(f.filename or "resume").name
            if len(data) > MAX_BYTES or Path(name).suffix.lower() not in reader.READABLE | {".doc"}:
                refused.append(name)
            else:
                with con:  # each file alone: other people do not wait, and nothing is lost if one file fails
                    new = take_in(con, job_id, request.state.user["id"], name, data, by_hand=True)
                added, same = added + new, same + (not new)
    return {"added": added, "same": same, "refused": refused}


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: int, request: Request):
    """Delete the content of a resume. Keep only its fingerprint, so the folder scan does not add it again."""
    with closing(db()) as con, con:
        sha = own_resume(con, resume_id, request.state.user)["sha"]
        con.execute("UPDATE resumes SET removed = 1, decision = NULL, origin = NULL, text = '', filename = '', starts = '[]', vectors = NULL, second = NULL, sender = NULL WHERE id = ?", (resume_id,))
        con.execute("DELETE FROM confirmed WHERE resume = ?", (resume_id,))
        drop_files(con, [sha])
    return {"ok": True}


def on_the_shortlist(con, resume_id: int) -> sqlite3.Row:
    """A resume that everybody may see."""
    row = con.execute("SELECT r.* FROM resumes r JOIN jobs j ON j.id = r.job WHERE r.id = ? AND r.decision = 'shortlist' AND NOT r.removed AND j.filled IS NULL", (resume_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This resume does not exist.")
    return row


def on_a_desk_of_hr(con, resume_id: int) -> sqlite3.Row | None:
    return con.execute("SELECT r.* FROM resumes r JOIN jobs j ON j.id = r.job JOIN users u ON u.id = r.owner WHERE r.id = ? AND NOT r.removed AND j.filled IS NULL AND u.role IN ('admin', 'hr')", (resume_id,)).fetchone()


@app.get("/api/resumes/{resume_id}/file")
def original(resume_id: int, request: Request):
    user = request.state.user
    with closing(db()) as con:
        row = con.execute("SELECT * FROM resumes WHERE id = ? AND owner = ? AND NOT removed", (resume_id, user["id"])).fetchone() or user["role"] == "viewer" and on_a_desk_of_hr(con, resume_id) or on_the_shortlist(con, resume_id)
    kind = Path(row["filename"]).suffix.lower()
    return FileResponse(DATA / "files" / (row["sha"] + kind), filename=row["filename"], content_disposition_type="inline" if kind == ".pdf" else "attachment")


class Confirm(BaseModel):
    key: str
    value: bool | None
    shortlist: bool = False  # a mark of the technical check: everybody sees it


@app.post("/api/resumes/{resume_id}/confirm")
def confirm(resume_id: int, body: Confirm, request: Request):
    with closing(db()) as con, con:
        if body.shortlist:
            row = on_the_shortlist(con, resume_id)
            pool.mark(con, row["job"], row["sha"], body.key, body.value, request.state.user["name"], jobs.now())
            return {"ok": True}
        own_resume(con, resume_id, request.state.user)
        con.execute("DELETE FROM confirmed WHERE resume = ? AND key = ?", (resume_id, body.key))
        if body.value is not None:
            con.execute("INSERT INTO confirmed VALUES (?,?,?)", (resume_id, body.key, int(body.value)))
    return {"ok": True}


# ---------- the AI helper ----------

@app.exception_handler(ai.Problem)
async def ai_problem(_, error):
    return JSONResponse({"detail": str(error)}, 400)


def one_person(con, resume_id: int, user: dict) -> tuple[sqlite3.Row, dict, dict, dict[int, Resume]]:
    """A resume of the own desk, or a person on the shortlist: (row, job, person, resumes)."""
    row = con.execute("SELECT * FROM resumes WHERE id = ? AND owner = ? AND NOT removed", (resume_id, user["id"])).fetchone() or on_the_shortlist(con, resume_id)
    job = jobs.get_open(con, row["job"], user["id"] if row["owner"] == user["id"] else None)  # another person must not see the try-outs of the owner
    [person], resumes = results(con, job, row["owner"], resume_id)
    return row, job, person, resumes


@app.post("/api/resumes/{resume_id}/ai")
def second_opinion(resume_id: int, request: Request):
    """The AI reads a scan, or looks for proof of the open points. A person says yes or no to each line."""
    with closing(db()) as con:
        row, job, person, resumes = one_person(con, resume_id, me(request, con))
    if not row["text"]:
        if not row["filename"].lower().endswith(".pdf"):
            raise HTTPException(400, "The AI reads only PDF files. Save this file as PDF, and add it again.")
        text = ai.read_scan((DATA / "files" / (row["sha"] + ".pdf")).read_bytes())
        with closing(db()) as con, con:
            con.execute("UPDATE resumes SET text = ?, starts = ?, vectors = ?, second = ? WHERE id = ? AND NOT removed", (text, *for_model(text), json.dumps({"scan": True}), resume_id))
        return {"read": True, "found": 0}
    points = {c["key"]: f"Speaks {c['label']}" if c["kind"] == "language" else c["label"] for c in person["checks"] if is_open(c)}
    found = ai.look(resumes[resume_id], job["title"], points) if points else {}
    keep_findings(resume_id, found)
    return {"read": False, "found": sum(f is not None for f in found.values())}


@app.delete("/api/resumes/{resume_id}/ai")
def no_proof(resume_id: int, key: str, request: Request):
    """The person says: this line proves nothing. The point stays open."""
    with closing(db()) as con:
        one_person(con, resume_id, request.state.user)
    keep_findings(resume_id, {key: None})
    return {"ok": True}


class Letter(BaseModel):
    kind: str  # invite, ask or no
    nicer: bool = False  # written by the model


@app.post("/api/resumes/{resume_id}/letter")
def letter(resume_id: int, body: Letter, request: Request):
    """A short message to the person. Nothing is sent: a person reads it, changes it and copies it."""
    if body.kind not in letters.KINDS:
        raise HTTPException(400, "This message does not exist.")
    with closing(db()) as con:
        _, job, person, _ = one_person(con, resume_id, me(request, con))
    return (letters.nicer if body.nicer else letters.plain)(body.kind, person, job)


def keep_findings(resume_id: int, found: dict) -> None:
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        saved = json.loads(con.execute("SELECT second FROM resumes WHERE id = ?", (resume_id,)).fetchone()[0] or "{}")
        con.execute("UPDATE resumes SET second = ? WHERE id = ? AND NOT removed", (json.dumps({**saved, "points": {**saved.get("points", {}), **found}}), resume_id))


class Decide(BaseModel):
    decision: str | None


@app.post("/api/resumes/{resume_id}/decide")
def decide(resume_id: int, body: Decide, request: Request):
    """The person decides: shortlist, ask or no. The app never decides. It keeps what it said, to compare later.
    "shortlist" puts the person on the shared list: the technical check starts."""
    if body.decision not in ("shortlist", "ask", "no", None):
        raise HTTPException(400, "This decision does not exist.")
    with closing(db()) as con, con:
        user, viewer = request.state.user, request.state.user["role"] == "viewer"
        row = on_a_desk_of_hr(con, resume_id) if viewer else own_resume(con, resume_id, user)
        if not row or viewer and body.decision not in ("shortlist", None):
            raise HTTPException(404, "This resume does not exist." if not row else "You can only put a person on the shortlist.")
        if viewer and body.decision is None and row["sender"] != user["id"]:
            raise HTTPException(403, "HR put this person on the shortlist. Say “Not this one”.")
        job = jobs.get_open(con, row["job"], row["owner"])
        said = results(con, job, row["owner"], resume_id)[0][0]["tier"]
        con.execute("UPDATE resumes SET decision = ?, decided = ?, said = ?, sender = ? WHERE id = ?", (body.decision, jobs.now(), said, user["id"] if viewer and body.decision else None, resume_id))
    return {"ok": True}


class Opinion(BaseModel):
    step: str  # check, ceo or hr
    value: str | None
    note: str = ""


@app.post("/api/resumes/{resume_id}/opinion")
def opinion(resume_id: int, body: Opinion, request: Request):
    """One step of a person on the shortlist. The next step starts by itself."""
    user = request.state.user
    own = {"check": user["role"] == "employee" or user["role"] in login.HR and body.value in ("skip", None), "ceo": user["role"] == "viewer", "hr": user["role"] in login.HR}
    if body.step not in pool.VALUES or body.value not in (*pool.VALUES[body.step], None):
        raise HTTPException(400, "This answer does not exist.")
    if not own[body.step]:
        raise HTTPException(403, {"check": "A technical colleague answers here.", "ceo": "Only management can answer here.", "hr": "Only HR can do this."}[body.step])
    with closing(db()) as con, con:
        row = on_the_shortlist(con, resume_id)
        pool.say(con, row["job"], row["sha"], body.step, body.value, body.note, user["name"], jobs.now())
    return {"ok": True}


@app.post("/api/examples")
def examples():
    """Invented jobs and people for an empty desk, so that each profile has something to see."""
    if not OPEN:
        raise HTTPException(403, "The examples are only for the time without sign-in.")
    data = json.loads((Path(__file__).parent / "examples.json").read_text("utf-8"))
    with closing(db()) as con, con:
        if con.execute("SELECT 1 FROM jobs").fetchone():
            raise HTTPException(400, "The desk is not empty.")
        who = {key: login.profile(con, key) for key in login.PROFILES}
        if not setting(con, "company") and not COMPANY_FILE.exists():
            put(con, "company", data["company"])
        use_words(con)
        ids = []
        for example in data["jobs"]:
            read = rules.suggest(example["text"])
            ids.append(job_id := jobs.add(con, INBOX, {**{k: read[k] for k in ("title", "criteria", "department", "place")}, "positions": example["positions"], "hired": example["hired"], "description": example["text"].strip()}, who["hr"]["id"]))
            con.execute("UPDATE jobs SET created = ? WHERE id = ?", ((datetime.now() - timedelta(days=example["days"])).date().isoformat(), job_id))
            jobs.note(con, job_id, who["hr"]["name"], "New job")
            job = jobs.get(con, job_id)
            for name, text in example["resumes"].items():
                owner, sha = who["employee" if name in example.get("employee", []) else "hr"], hashlib.sha256(text.encode()).hexdigest()
                take_in(con, job_id, owner["id"], Path(name).stem + ".txt", text.encode())
                if choice := example["decisions"].get(name):
                    row = con.execute("SELECT id FROM resumes WHERE job = ? AND sha = ?", (job_id, sha)).fetchone()
                    con.execute("UPDATE resumes SET decision = ?, decided = ?, said = ? WHERE id = ?", (choice, jobs.now(), results(con, job, owner["id"], row["id"])[0][0]["tier"], row["id"]))
                for step, (value, note) in example.get("opinions", {}).get(name, {}).items():
                    pool.say(con, job_id, sha, step, value, note, who["employee" if step == "check" else "ceo"]["name"], jobs.now())
            for name in example.get("scans", []):  # a photo has no text
                take_in(con, job_id, who["hr"]["id"], name, b"a photo of a resume")
            if example.get("closed"):
                con.execute("UPDATE jobs SET filled = ?, filled_by = ? WHERE id = ?", (datetime.now().date().isoformat(), who["hr"]["name"], job_id))
        for asked in data["requests"]:
            user = who[asked["who"]]
            if "text" in asked:
                read = rules.suggest(asked["text"])
                change, job_id = {**{k: read[k] for k in ("title", "criteria", "department", "place")}, "positions": asked["positions"], "description": asked["text"].strip()}, None
            else:
                job_id = ids[asked["job"]]
                changed = ask.answer(asked["say"], jobs.get(con, job_id), [], {})["job"]
                jobs.try_rules(con, user["id"], job_id, changed)
                change = {k: changed[k] for k in jobs.RULES}
            jobs.ask(con, user["id"], job_id, change, asked["note"], shared(con))
        for lesson in data["learned"]:
            request_id = jobs.ask(con, who[lesson["who"]]["id"], None, {"words": lesson["words"], "forget": {}}, lesson["note"], shared(con))
            do(con, who["hr"], None, jobs.answer(con, INBOX, request_id, who["hr"], True, "", shared(con)))
        for said in data["feedback"]:
            con.execute("INSERT INTO feedback(user, job, helps, note, at) VALUES (?,?,?,?,?)", (who[said["who"]]["id"], ids[said["job"]], said["helps"], said["note"], jobs.now()))
    return {"ok": True}


# ---------- Outlook ----------

class Connect(BaseModel):
    shared: str = ""
    days: int = 7


class Folder(BaseModel):
    folder: str


class Sort(BaseModel):
    ids: list[int]
    job: int | None


@app.exception_handler(outlook.Problem)
async def outlook_problem(_, error):
    return JSONResponse({"detail": str(error)}, 400)


@app.get("/api/outlook")
def outlook_state(request: Request):
    user_id = request.state.user["id"]
    with closing(db()) as con:
        box = con.execute("SELECT address, shared, folder, folder_name, checked, problem, token IS NOT NULL AS connected FROM outlook WHERE user = ?", (user_id,)).fetchone()
        skipped = [dict(r) for r in con.execute("SELECT id, filename, origin, link, reason FROM loose WHERE user = ? AND sha IS NULL ORDER BY id DESC LIMIT 30", (user_id,))]
        return {"ready": outlook.ready(), "box": dict(box) if box else None, "skipped": skipped}


@app.get("/api/outlook/folders")
def outlook_folders(request: Request):
    with closing(db()) as con:
        return outlook.folders(con, request.state.user["id"])


@app.post("/api/outlook/connect")
def outlook_connect(body: Connect, request: Request):
    if not outlook.ready():
        raise HTTPException(400, "Your IT administrator must set up Outlook first. INSTALL.md shows how.")
    shared = body.shared.strip()
    if shared and not re.fullmatch(r"[^@\s/]+@[^@\s/]+", shared):
        raise HTTPException(400, "Please check the address of the shared mailbox.")
    back = f"{'https' if HTTPS else 'http'}://{request.headers['host']}/api/outlook/back"
    return {"url": outlook.start(request.state.user["id"], back, shared, min(max(body.days, 0), 90))}


@app.get("/api/outlook/back")
def outlook_back(request: Request, state: str = "", code: str = ""):
    """Microsoft sends the person back to this address."""
    try:
        with closing(db()) as con, con:
            outlook.finish(con, request.state.user["id"], state, code)
    except outlook.Problem as e:
        return RedirectResponse("/#outlook-" + quote(str(e)), 303)
    return RedirectResponse("/#outlook", 303)


@app.put("/api/outlook/folder")
def outlook_folder(body: Folder, request: Request):
    user_id = request.state.user["id"]
    with closing(db()) as con:
        name = next((f["name"] for f in outlook.folders(con, user_id) if f["id"] == body.folder), None)
        if not name:
            raise HTTPException(400, "This folder does not exist.")
        with con:
            con.execute("UPDATE outlook SET folder = ?, folder_name = ? WHERE user = ?", (body.folder, name, user_id))
    return {"ok": True}


@app.post("/api/outlook/check")
def outlook_check(request: Request):
    user_id = request.state.user["id"]
    with closing(db()) as con:
        before = len(loose(con, user_id))
        came, emails = check_mail(con, user_id)
        problem = con.execute("SELECT problem FROM outlook WHERE user = ?", (user_id,)).fetchone()[0]
        if problem:
            raise HTTPException(400, problem)
        return {"came": came, "loose": len(loose(con, user_id)) - before, "emails": emails}


@app.delete("/api/outlook")
def outlook_disconnect(request: Request):
    """Forget the mailbox. The resumes that came already stay."""
    with closing(db()) as con, con:
        outlook.disconnect(con, request.state.user["id"])
    return {"ok": True}


@app.post("/api/loose")
def sort_loose(body: Sort, request: Request):
    """Put resumes that came by email into a job. Without a job: throw them away."""
    user_id = request.state.user["id"]
    with closing(db()) as con, con:
        if body.job is not None:
            jobs.get_open(con, body.job)
        shas = []
        for file_id in body.ids:
            row = con.execute("SELECT * FROM loose WHERE id = ? AND user = ?", (file_id, user_id)).fetchone()
            if not row:
                raise HTTPException(404, "This file does not exist.")
            if body.job is not None and row["sha"]:
                take_in(con, body.job, user_id, row["filename"], (DATA / "files" / (row["sha"] + Path(row["filename"]).suffix.lower())).read_bytes(), row["origin"], by_hand=True)
            con.execute("DELETE FROM loose WHERE id = ?", (file_id,))
            shas.append(row["sha"])
        drop_files(con, shas)
    return {"ok": True}


class Words(BaseModel):
    label: str
    word: str
    forget: bool = False


@app.post("/api/words")
def change_word(body: Words, request: Request):
    """A person teaches the app that a word means the same as a requirement, or takes that back. First it works only for this person."""
    word = body.word.strip()
    if len(word) < 2:
        raise HTTPException(400, "Please type a word.")
    with closing(db()) as con, con:
        user = me(request, con)
        if jobs.alone(con, user):
            do(con, user, None, {"words": {} if body.forget else {body.label: [word]}, "forget": {body.label: [word]} if body.forget else {}})
            return {"done": True}
        words = learned(con, user["id"])
        own = [w for w in words.get(body.label, []) if w != word]
        if not body.forget and word not in rules.words_in_use.get().get(body.label, []) or not body.forget and word in words.get(body.label, []):
            own.append(word)
        put(con, f"words {user['id']}", {k: v for k, v in {**words, body.label: own}.items() if v})
    return {"ok": True}


class ShareWords(BaseModel):
    words: dict[str, list[str]] = {}
    forget: dict[str, list[str]] = {}
    note: str = ""


@app.post("/api/words/ask")
def share_words(body: ShareWords, request: Request):
    """Everybody shall have these words, or nobody any more."""
    with closing(db()) as con, con:
        return do_or_ask(con, me(request, con), None, {"words": body.words, "forget": body.forget}, body.note)


@app.get("/api/words")
def word_guide(request: Request):
    """Every word group, by department: the English and the Chinese words, and the words that people added."""
    with closing(db()) as con:
        user = me(request, con)
        mine, ours = learned(con, user["id"]), learned(con)
    groups = {**rules.WORDS, **rules.NARROW}

    def show(name: str) -> dict:
        words = list(dict.fromkeys(w.lstrip("=~") for w in groups.get(name, []) if w.lstrip("=~").lower() != name.lower()))
        chinese = [w for w in words if re.search("[\u4e00-\u9fff]", w)]
        added = [{"word": w, "mine": w in mine.get(name, [])} for w in dict.fromkeys([*ours.get(name, []), *mine.get(name, [])])]
        return {"name": name, "english": [w for w in words if w not in chinese], "chinese": chinese, "added": added}
    own = sorted({*mine, *ours} - {*groups})
    return ([{"name": "Added by people", "groups": [show(n) for n in own]}] if own else []) + [{"name": d, "groups": [show(n) for n in names]} for d, names in DEPARTMENTS.items()]


@app.get("/api/rules")
def rules_file(request: Request):
    """The rules and the words as one text file, for Microsoft Copilot or for another AI assistant."""
    with closing(db()) as con:
        c = company(con)
    row = lambda *cells: "| " + " | ".join(cells) + " |"
    text = ["# Rules for sorting resumes", "", "Use only what the resume says. Never guess. Ignore age, gender, race, religion, marital status and photos.", "", "## Company rules", "",
            row("Rule", "What is accepted"), row(":---", ":---"),
            row("U1 Location: where the person lives now, not the nationality", ", ".join(c["places"])), row("U2 The resume is written in", " or ".join(c["written_in"])),
            row("U3 Education", f"{LEVELS[c['education']][0].upper()}{LEVELS[c['education']][1:]} or higher"), row("U4 The person speaks and writes", " and ".join(c["speaks"]) or "any language"),
            "", "## Groups", "", row("Group", "When"), row(":---", ":---"), row("Good fit", "All company rules and all must-haves are met"), row("Maybe", "Something is not clear: ask the person"),
            row("Few matches", "The resume does not mention more than half of the must-haves"), row("Not a fit", "The resume shows that a company rule or a must-have is not met"),
            "", "Points only set the order: must-haves 50, nice-to-haves 30, work background 20.", "", "## Words that mean the same"]
    for department in word_guide(request):
        text += ["", f"### {department['name']}", "", row("Need", "English", "Chinese"), row(":---", ":---", ":---")]
        text += [row(g["name"], ", ".join([*g["english"], *(a["word"] for a in g["added"])]), "、".join(g["chinese"])) for g in department["groups"]]
    return Response("\n".join(text) + "\n", media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="rules-for-resumes.md"'})


class Company(BaseModel):
    places: list[str]
    written_in: list[str]
    education: int
    speaks: list[str]


@app.put("/api/company")
def change_company(body: Company, request: Request, note: str = ""):
    with closing(db()) as con, con:
        return do_or_ask(con, me(request, con), None, {"company": body.model_dump()}, note)


# ---------- feedback, and the page of the rules ----------

class Feedback(BaseModel):
    job: int
    helps: bool
    note: str = ""
    resume: int | None = None
    change: dict | None = None  # {criteria} or {off}: what the rules must do differently
    word: dict | None = None  # {label, word}: the resume says a need with this word


@app.post("/api/feedback")
def feedback(body: Feedback, request: Request):
    """"This helps me", or "this does not help me, change the rule". The person sees the effect at once. Everybody gets it after one yes."""
    with closing(db()) as con, con:
        user = me(request, con)
        job = jobs.get_open(con, body.job, user["id"])
        row = con.execute("SELECT sha FROM resumes WHERE id = ?", (body.resume,)).fetchone()
        con.execute("INSERT INTO feedback(user, job, sha, helps, note, at) VALUES (?,?,?,?,?,?)", (user["id"], body.job, row and row["sha"], body.helps, body.note.strip()[:500], jobs.now()))
        if body.word and (word := str(body.word.get("word", "")).strip()):
            label = str(body.word.get("label", ""))
            own = learned(con, user["id"])
            put(con, f"words {user['id']}", {**own, label: [*own.get(label, []), word]})
            return do_or_ask(con, user, None, {"words": {label: [word]}, "forget": {}}, body.note)
        if body.change:
            change = {k: v for k, v in JobChange(**{k: v for k, v in body.change.items() if k in jobs.RULES}).fields().items()}
            if user["role"] != "viewer" and not jobs.alone(con, user, body.job):
                jobs.try_rules(con, user["id"], body.job, {**job, **change})
            return do_or_ask(con, user, body.job, change, body.note)
    return {"ok": True}


class Keep(BaseModel):
    job: int
    what: str
    people: int


@app.post("/api/keep")
def keep_rule(body: Keep, request: Request):
    """"Keep the rule": for this person, the proposal comes back only when more people prove it."""
    with closing(db()) as con, con:
        con.execute("INSERT OR REPLACE INTO kept VALUES (?,?,?,?)", (request.state.user["id"], body.job, body.what, body.people))
    return {"ok": True}


@app.get("/api/admin")
def admin_page(request: Request):
    """Everybody can read the rules, the requests, and what the app learned."""
    with closing(db()) as con:
        user = me(request, con)
        every = [jobs.get(con, row["id"]) for row in con.execute("SELECT id FROM jobs WHERE filled IS NULL ORDER BY id DESC").fetchall()]
        for job in every:
            use_words(con)
            job["needs"] = [{"group": c["group"], "label": rules.understand(c["text"])["label"]} for c in job["criteria"]]
        said = [dict(row) for row in con.execute("SELECT f.helps, f.note, f.at, u.name, j.title FROM feedback f JOIN users u ON u.id = f.user JOIN jobs j ON j.id = f.job ORDER BY f.id DESC LIMIT 40")]
        proposals = [{**n, "job": job["id"], "title": job["title"]} for job in every for n in noticed(con, job["id"], user)]
        return {"requests": jobs.requests(con, user, shared(con)), "jobs": [{k: job[k] for k in ("id", "title", "department", "place", "needs", "off", "trainable")} for job in every], "feedback": said, "agreement": learn.agreement(con),
                "noticed": proposals, "words": learned(con), "mine": learned(con, user["id"]), "groups": len({**rules.WORDS, **rules.NARROW})}


class Message(BaseModel):
    text: str


@app.post("/api/jobs/{job_id}/ask")
def message(job_id: int, body: Message, request: Request):
    """The quick replies. A change of the rules is a try-out of this person."""
    user = request.state.user
    with closing(db()) as con, con:
        job = jobs.get(con, job_id, user["id"])
        if user["role"] == "viewer":
            people = people_for(con, job, user, False)
            resumes = {p["id"]: Resume(p["text"], p["file"]) for p in people}
        else:
            people, resumes = results(con, job, user["id"])
        out = ask.answer(body.text, job, people, resumes)
        if changed := out.pop("job", None):
            if user["role"] == "viewer":
                return {"reply": "Ask for this change with “This does not help”, or on the page Admin."}
            jobs.get_open(con, job_id)
            if user["role"] in login.HR and jobs.unused(con, job_id):
                do(con, user, job_id, {k: changed[k] for k in jobs.RULES})
            else:
                jobs.try_rules(con, user["id"], job_id, changed)
            out["changed"] = True
        return out


@app.get("/api/jobs/{job_id}/excel")
def excel(job_id: int, request: Request, which: str = ""):
    with closing(db()) as con:
        user = me(request, con)
        on_list = which == "shortlist"
        job = jobs.get(con, job_id, None if on_list or user["role"] == "viewer" else user["id"])
        people = people_for(con, job, user, on_list)
    labels = [(c["key"], c["label"]) for c in next((p["checks"] for p in people if p["checks"]), [])]
    rows = [["No.", "Name", "Result", "Points (of 100)", "Points for must-haves", "Points for nice to have", "Points for background", "Company rules met", "Must-haves met", "Strong point", "Open point", "Suggestion", "Decision", "Technical check", "CEO", "Why",
             *[l for _, l in labels], "Questions to ask", "Notes", "File", "Received"]]
    words = {"yes": "Yes", "partly": "Check", "missing": "Not stated", "no": "No"}
    decided = {"shortlist": "Shortlist", "ask": "Ask first", "no": "Not now", None: ""}
    opinions = {"good": "Technically good", "unsure": "Not sure", "no": "Not strong enough", "skip": "Not needed", "meet": "Wants to meet", "pass": "Not this one"}
    said = lambda p, step: ". ".join(x for x in (opinions[p["opinions"][step]["value"]], p["opinions"][step]["note"]) if x) if step in p["opinions"] else ""
    for p in people:
        found, part = {c["key"]: c for c in p["checks"]}, {b["label"]: b["points"] for b in p["breakdown"]}
        rows.append([p["rank"], p["name"], TIERS[p["tier"]] + (" (can learn)" if p["trainable"] else ""), p["score"], *[part.get(k) for k in ("Must-haves", "Nice-to-haves", "Work background")],
                     f"{p['firm']} of {p['firms']}", f"{p['met']} of {p['musts']}", p["top"], p["gap"], p["action"], decided[p["decision"]], said(p, "check"), said(p, "ceo"), p["verdict"],
                     *[f"{words[found[k]['status']]}. {found[k]['why']}" if k in found else "" for k, _ in labels],
                     "\n".join(p["asks"]) if p["tier"] not in ("no", "unread") else "", "\n".join(p["flags"]), p["file"], p["received"].replace("T", " ")])
    return workbook(f"results-{job_id}.xlsx", rows, [5, 22, 12, 9, 9, 9, 9, 10, 10, 34, 34, 14, 12, 20, 20] + [34] * (len(rows[0]) - 15), range(17, 17 + len(labels)))


def workbook(name: str, rows: list[list], widths: list[int], coloured=()) -> Response:
    book = Workbook()
    sheet = book.active
    fills = {"Yes": "D5F5DA", "Check": "FFF3B0", "Not stated": "FFF3B0", "No": "FFD6DE"}
    for y, row in enumerate(rows, 1):
        for x, value in enumerate(row, 1):
            cell = sheet.cell(y, x)
            if isinstance(value, str):
                cell.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
                cell.data_type = "s"  # text only: a resume must not add a formula
            else:
                cell.value = value
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if y == 1:
                cell.font = Font(bold=True)
            elif x in coloured and value:
                cell.fill = PatternFill("solid", fgColor=fills[value.split(".")[0]])
    for x, width in enumerate(widths, 1):
        sheet.column_dimensions[sheet.cell(1, x).column_letter].width = width
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


start()

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    print(f"Open http://localhost:{port} in your browser", flush=True)
    with closing(db()) as con:
        if not OPEN and not con.execute("SELECT 1 FROM users WHERE secret != ''").fetchone():
            print(f"Setup code for the first account: {setup_code}", flush=True)
    threading.Thread(target=watch_mail, daemon=True).start()
    # Only this computer can reach the app, unless HR_HOST says otherwise. Use https then: see INSTALL.md.
    uvicorn.run(app, host=HOST, port=port, log_level="warning")

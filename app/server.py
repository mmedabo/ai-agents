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

from . import ask, login, model, outlook, reader, rules
from .resume import LANGUAGES, PLACES, Resume

ROOT = Path(__file__).parent.parent
DATA = Path(os.environ.get("HR_DATA", ROOT / "client-data" / "app"))
INBOX = Path(os.environ.get("HR_INBOX", DATA / "inbox"))  # one folder for each job; can be a synced OneDrive folder
COMPANY_FILE = Path(os.environ.get("HR_COMPANY", ROOT / "client-data" / "company.json"))
MAX_BYTES = 15 * 1024 * 1024
TIERS = {"good": "Good fit", "maybe": "Maybe", "few": "Few matches", "no": "Not a fit", "unread": "Could not read"}

HTTPS = os.environ.get("HR_HTTPS") == "1"  # set this behind a proxy that gives https
COOKIE = "desk"
MAIL_EVERY = float(os.environ.get("HR_MAIL_EVERY", 5))  # minutes
NO_LOGIN = {"/api/me", "/api/login", "/api/setup"}
VIEWER_MAY_SEND = {"/api/logout", "/api/password"}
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
        con.executescript(login.TABLES + outlook.TABLES + """
            CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, title TEXT, criteria TEXT, off TEXT DEFAULT '[]', folder TEXT UNIQUE,
                creator INTEGER REFERENCES users(id) ON DELETE SET NULL, filled TEXT, filled_by TEXT,
                positions INTEGER DEFAULT 1, hired INTEGER DEFAULT 0, created TEXT, description TEXT DEFAULT '');
            CREATE TABLE IF NOT EXISTS resumes(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
                owner INTEGER REFERENCES users(id) ON DELETE CASCADE, filename TEXT, sha TEXT, received TEXT, text TEXT, starts TEXT, vectors BLOB,
                decision TEXT, decided TEXT, said TEXT, origin TEXT, removed INTEGER DEFAULT 0, UNIQUE(job, owner, sha));
            CREATE TABLE IF NOT EXISTS confirmed(resume INTEGER REFERENCES resumes(id) ON DELETE CASCADE, key TEXT, value INTEGER, PRIMARY KEY(resume, key));
            CREATE TABLE IF NOT EXISTS loose(id INTEGER PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE, filename TEXT, sha TEXT,
                origin TEXT, link TEXT, reason TEXT);
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);""")
        if "mail" not in {c["name"] for c in con.execute("PRAGMA table_info(users)")}:  # a database from an earlier version
            con.execute("ALTER TABLE users ADD COLUMN mail INTEGER DEFAULT 0")
        if "note" not in {c["name"] for c in con.execute("PRAGMA table_info(outlook)")}:
            con.execute("ALTER TABLE outlook ADD COLUMN note TEXT")
        if "description" not in {c["name"] for c in con.execute("PRAGMA table_info(jobs)")}:
            con.execute("ALTER TABLE jobs ADD COLUMN description TEXT DEFAULT ''")
        have = {c["name"] for c in con.execute("PRAGMA table_info(resumes)")}
        for column in {"decision", "decided", "said", "origin"} - have:
            con.execute(f"ALTER TABLE resumes ADD COLUMN {column} TEXT")
        if "decision" not in have:
            con.execute("UPDATE resumes SET decision = 'shortlist' WHERE shortlist")


def setting(con, name: str) -> str | None:
    row = con.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def learned(con, user_id: int) -> dict[str, list[str]]:
    """The words that this person taught the app."""
    return json.loads(setting(con, f"words {user_id}") or "{}")


def use_words(con, user_id: int) -> None:
    rules.words_in_use.set(rules.WORDS)
    extra = {label: [*rules.meanings(label)[1], *words] for label, words in learned(con, user_id).items()}
    rules.words_in_use.set({**rules.WORDS, **extra})


def me(request: Request, con) -> dict:
    user = request.state.user
    use_words(con, user["id"])
    return user


def company(con) -> dict:
    saved = setting(con, "company") or (COMPANY_FILE.read_text("utf-8") if COMPANY_FILE.exists() else "{}")
    return {**rules.COMPANY, **json.loads(saved)}


def get_job(con, job_id: int) -> dict:
    row = con.execute("SELECT j.*, u.name AS creator_name FROM jobs j LEFT JOIN users u ON u.id = j.creator WHERE j.id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This job does not exist.")
    return {**dict(row), "criteria": json.loads(row["criteria"]), "off": json.loads(row["off"])}


def add_job(con, title: str, criteria: list, off: list, positions: int, user: dict, description: str) -> int:
    folder = re.sub(r"[^\w\- ]", "", title).strip() or "job"
    if con.execute("SELECT 1 FROM jobs WHERE folder = ?", (folder,)).fetchone():
        folder += f" {con.execute('SELECT coalesce(max(id), 0) + 1 FROM jobs').fetchone()[0]}"
    (INBOX / folder).mkdir(exist_ok=True)
    return con.execute("INSERT INTO jobs(title, criteria, off, folder, creator, positions, created, description) VALUES (?,?,?,?,?,?,?,?)",
                       (title, json.dumps(criteria), json.dumps(off), folder, user["id"], count_positions(positions, 0)[0], datetime.now().date().isoformat(), description)).lastrowid


def count_positions(positions: int, hired: int) -> tuple[int, int]:
    if not 1 <= positions <= 999 or not 0 <= hired <= positions:
        raise HTTPException(400, "Please check the numbers. A job has 1 position or more, and the filled positions cannot be more than that.")
    return positions, hired


def open_job(con, job_id: int) -> dict:
    """A job that people can still change."""
    job = get_job(con, job_id)
    if job["filled"]:
        raise HTTPException(400, "This job is in the archive. Open it again first.")
    return job


def save_job(con, job: dict) -> None:
    con.execute("UPDATE jobs SET title = ?, criteria = ?, off = ?, positions = ?, hired = ?, description = ? WHERE id = ?",
                (job["title"], json.dumps(job["criteria"]), json.dumps(job["off"]), *count_positions(job["positions"], job["hired"]), job["description"], job["id"]))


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
    starts, blob = [], None
    if text and model.ready():
        resume = Resume(text)
        starts = rules.lines_for_model(resume)
        if starts:
            blob = model.embed([resume.line_at(s).text for s in starts]).tobytes()
    if old:
        con.execute("DELETE FROM resumes WHERE id = ?", (old["id"],))
    con.execute("INSERT INTO resumes(job, owner, filename, sha, received, text, starts, vectors, origin) VALUES (?,?,?,?,?,?,?,?,?)",
                (job_id, owner, filename, sha, datetime.now().isoformat(timespec="seconds"), text, json.dumps(starts), blob, origin))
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


def results(con, job: dict, owner: int, one: int | None = None, listed: bool = False) -> tuple[list[dict], dict[int, Resume]]:
    """The people of one HR user, sorted, with the reasons. With one: only that resume."""
    use_words(con, owner)
    rows = con.execute("SELECT * FROM resumes WHERE job = ? AND owner = ? AND NOT removed AND id = coalesce(?, id) AND (NOT ? OR decision = 'shortlist')", (job["id"], owner, one, listed)).fetchall()
    marks: dict[int, dict] = {}
    for m in con.execute("SELECT c.* FROM confirmed c JOIN resumes r ON r.id = c.resume WHERE r.job = ? AND r.owner = ?", (job["id"], owner)):
        marks.setdefault(m["resume"], {})[m["key"]] = bool(m["value"])
    company_rules, today = company(con), datetime.now().date().isoformat()
    people, resumes = [], {}
    for row in rows:
        base = {"id": row["id"], "sha": row["sha"], "file": row["filename"], "received": row["received"], "decision": row["decision"], "origin": row["origin"], "today": row["received"][:10] == today}
        if not row["text"]:
            people.append({**base, "name": row["filename"], "tier": "unread", "score": None, "checks": [], "flags": [], "notes": [], "breakdown": [], "text": "", "heads": [],
                           "verdict": "This is an old Word file (.doc). I cannot read it. Open it, save it as PDF, and add it again." if row["filename"].lower().endswith(".doc") else
                           "I could not read this file. It can be a scan or a photo. Please open it, or ask for a Word or PDF copy."})
            continue
        r = resumes[row["id"]] = Resume(row["text"], row["filename"])
        starts = json.loads(row["starts"])
        vectors = (starts, np.frombuffer(row["vectors"], np.float32).reshape(len(starts), -1)) if row["vectors"] and model.ready() else None
        people.append({**base, "name": r.name, "text": r.shown, "heads": [l.start for l in r.lines if l.heading], **rules.screen(r, job["criteria"], company_rules, job["off"], marks.get(row["id"], {}), vectors)})
    order = list(TIERS)
    people.sort(key=lambda p: (order.index(p["tier"]), -(p["score"] or 0), p["name"]))
    for n, p in enumerate(people, 1):
        p["rank"] = n
    rules.stand_out([p for p in people if p["tier"] != "unread"])
    return people, resumes


def shortlist(con, job: dict) -> list[dict]:
    """The people that HR sent to the shortlist of this job."""
    out = []
    if job["filled"]:
        return []
    for owner, name in con.execute("SELECT DISTINCT u.id, u.name FROM resumes r JOIN users u ON u.id = r.owner WHERE r.job = ? AND r.decision = 'shortlist' AND NOT r.removed", (job["id"],)).fetchall():
        for p in results(con, job, owner, listed=True)[0]:
            twin = next((o for o in out if o["sha"] == p["sha"]), None)
            if twin:  # two HR people sent the same resume: show it one time, with the better result
                twin["sender"] += f" and {name}"
                if (p["score"] or 0) > (twin["score"] or 0):
                    twin.update({k: v for k, v in p.items() if k != "sender"})
            else:
                out.append({**p, "sender": name})
    order = list(TIERS)
    out.sort(key=lambda p: (order.index(p["tier"]), -(p["score"] or 0), p["name"]))
    rules.stand_out([p for p in out if p["tier"] != "unread"])
    for n, p in enumerate(out, 1):
        p["rank"] = n
    return out


def people_for(con, job: dict, user: dict) -> list[dict]:
    return shortlist(con, job) if user["role"] == "viewer" else results(con, job, user["id"])[0]


@app.middleware("http")
async def guard(request: Request, call_next):
    path, changes = request.url.path, request.method not in ("GET", "HEAD")
    refuse = lambda status, text: JSONResponse({"detail": text}, status, headers=SAFETY)
    if changes and (request.headers.get("origin") or "").split("//")[-1] != request.headers.get("host"):
        return refuse(403, "Blocked: the request came from another site.")
    with closing(db()) as con:
        user = request.state.user = login.who(con, request.cookies.get(COOKIE))
    if path.startswith("/api/") and path not in NO_LOGIN:
        if user and path.startswith("/api/outlook") and not user["mail"]:
            return refuse(403, "Your administrator did not allow you to connect Outlook.")
        if not user:
            return refuse(401, "Please sign in.")
        if user["temporary"] and path not in VIEWER_MAY_SEND:
            return refuse(403, "Please choose your own password first.")
        if user["role"] == "viewer" and changes and path not in VIEWER_MAY_SEND:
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
        return {"user": request.state.user, "first": not con.execute("SELECT 1 FROM users").fetchone()}


@app.post("/api/setup")
def first_account(body: FirstAccount):
    login.slow_down("setup")
    if not secrets.compare_digest(body.code.strip().encode(), setup_code.encode()):
        login.note_wrong("setup")
        raise HTTPException(400, "The setup code is not correct. You find it in the window where the app started.")
    with closing(db()) as con, con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(400, "The first account already exists. Please sign in.")
        return with_session(login.new_session(con, login.add(con, body.name, body.email, "admin", body.password, False, mail=True)))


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

def all_jobs(con) -> list[dict]:
    """Every job, open ones first, with the numbers that management follows. No name and no result of a person."""
    today, jobs = datetime.now().date(), []
    for row in con.execute("SELECT id FROM jobs ORDER BY filled IS NOT NULL, id DESC").fetchall():
        job = get_job(con, row["id"])
        del job["description"]  # long, and the list does not show it
        job["received"], job["listed"] = con.execute("SELECT count(*), coalesce(sum(decision = 'shortlist'), 0) FROM resumes WHERE job = ? AND NOT removed", (job["id"],)).fetchone()
        job["days"] = ((datetime.fromisoformat(job["filled"]).date() if job["filled"] else today) - datetime.fromisoformat(job["created"]).date()).days
        jobs.append(job)
    return jobs


@app.get("/api/state")
def state(request: Request):
    with closing(db()) as con:
        user, today = me(request, con), datetime.now().date().isoformat()
        if user["role"] == "viewer":
            return {"me": user, "jobs": [{**j, "count": j["listed"], "today": 0, "waiting": 0} for j in all_jobs(con)]}
        for row in con.execute("SELECT id FROM jobs").fetchall():
            scan(con, get_job(con, row["id"]))
        jobs = all_jobs(con)
        for job in jobs:
            job["count"], job["today"], job["waiting"], job["asking"] = con.execute("SELECT count(*), coalesce(sum(substr(received, 1, 10) = ?), 0), coalesce(sum(decision IS NULL), 0), coalesce(sum(decision = 'ask'), 0) FROM resumes WHERE job = ? AND owner = ? AND NOT removed", (today, job["id"], user["id"])).fetchone()
        week = con.execute("""SELECT count(*) AS reviewed, coalesce(sum((said = 'good' AND decision = 'no') OR (said = 'no' AND decision = 'shortlist')), 0) AS differed
            FROM resumes WHERE owner = ? AND NOT removed AND decision IS NOT NULL AND decided >= ?""", (user["id"], (datetime.now() - timedelta(days=7)).isoformat())).fetchone()
        return {"me": user, "week": dict(week), "loose": loose(con, user["id"]), "outlook": {"ready": outlook.ready() and bool(user["mail"]), **mail_state(con, user["id"])}, "jobs": jobs, "company": company(con), "inbox": str(INBOX), "places": list(PLACES), "languages": list(LANGUAGES), "model": model.ready()}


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
        jobs = all_jobs(con)
    rows = [["Job", "Open positions", "Filled positions", "All positions", "Status", "Opened on", "Days open", "Resumes received", "On the shortlist"]]
    rows += [[j["title"], 0 if j["filled"] else j["positions"] - j["hired"], j["hired"], j["positions"], f"Archive, {j['filled']}" if j["filled"] else "Open", j["created"], j["days"], j["received"], j["listed"]] for j in jobs]
    return workbook("open-positions.xlsx", rows, [34, 14, 14, 14, 20, 14, 12, 16, 16])


@app.post("/api/jobs")
def new_job(request: Request, text: str = Form(""), title: str = Form(""), positions: int = Form(1), file: UploadFile | None = File(None)):
    if file and file.filename:
        path = DATA / "files" / ("jd-" + secrets.token_hex(8) + Path(file.filename).suffix.lower())
        path.write_bytes(file.file.read(MAX_BYTES))
        text = (reader.read(path) if path.suffix in reader.READABLE else "") or text
        path.unlink()
    if not text.strip():
        raise HTTPException(400, "I could not find any text. Please paste the job description.")
    with closing(db()) as con, con:
        user = me(request, con)
        job = rules.suggest(text)
        return {"unused": job["unused"], **get_job(con, add_job(con, title.strip()[:80] or job["title"], job["criteria"], [], positions, user, text.strip()))}


@app.post("/api/jobs/{job_id}/copy")
def copy_job(job_id: int, request: Request):
    with closing(db()) as con, con:
        job = get_job(con, job_id)
        return get_job(con, add_job(con, f"{job['title']} (copy)", job["criteria"], job["off"], job["positions"], request.state.user, job["description"]))


@app.get("/api/jobs/{job_id}")
def show_job(job_id: int, request: Request, view: str = ""):
    with closing(db()) as con:
        user, job = me(request, con), get_job(con, job_id)
        if user["role"] != "viewer":
            scan(con, job)
        # An administrator can look at what management sees: only people that HR sent.
        people = shortlist(con, job) if view == "management" and user["role"] == "admin" else people_for(con, job, user)
        mine = learned(con, user["id"])
        use_words(con, user["id"])
        for c in job["criteria"]:
            req = rules.understand(c["text"])
            c["label"], c["name"] = req["label"], req.get("name", req["label"])
            c["words"] = list({w.lstrip("=~").lower(): w.lstrip("=~") for w in req["terms"] if w.lstrip("=~").lower() != c["name"].lower()}.values()) if req["kind"] == "skill" else None
            c["learned"] = mine.get(c["name"], [])
            # the word group that HR can add to by marking words in a resume
            c["teach"] = (c["name"] if req["kind"] == "skill" else req["topic"] if req["kind"] == "years" else "").split(" or ")[0]
        return {"job": job, "people": people}


class JobChange(BaseModel):
    title: str
    criteria: list[dict]
    off: list[str]
    positions: int
    hired: int
    description: str | None = None
    read_again: bool = False  # take the requirements from the description


@app.put("/api/jobs/{job_id}")
def change_job(job_id: int, body: JobChange, request: Request):
    with closing(db()) as con, con:
        me(request, con)
        job, unused = open_job(con, job_id), []
        criteria = []
        for c in body.criteria:
            for text in rules.split_requirements(c["text"]) if c.get("new") else [c["text"]]:
                criteria.append({"group": "nice" if c["group"] == "nice" else "must", "text": text})
        description = job["description"] if body.description is None else body.description.strip()
        if body.read_again:
            again = rules.suggest(description)
            criteria, unused = again["criteria"], again["unused"]
        save_job(con, {**job, "title": body.title.strip() or job["title"], "criteria": criteria, "off": body.off, "positions": body.positions, "hired": body.hired, "description": description})
    return {"ok": True, "unused": unused}


class Filled(BaseModel):
    filled: bool


@app.post("/api/jobs/{job_id}/filled")
def archive_job(job_id: int, body: Filled, request: Request):
    """Nobody can delete a job. HR moves it to the archive when all positions are filled, and can open it again."""
    with closing(db()) as con, con:
        job = get_job(con, job_id)
        still = job["positions"] - job["hired"]
        if body.filled and still:
            raise HTTPException(400, f"{still} position{'s are' if still > 1 else ' is'} still open. Change the number of filled positions first.")
        con.execute("UPDATE jobs SET filled = ?, filled_by = ? WHERE id = ?",
                    (datetime.now().date().isoformat() if body.filled else None, request.state.user["name"] if body.filled else None, job_id))
    return {"ok": True}


@app.post("/api/jobs/{job_id}/resumes")
def add_resumes(job_id: int, files: list[UploadFile], request: Request):
    added, same, refused = 0, 0, []
    with closing(db()) as con:
        open_job(con, job_id)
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
        con.execute("UPDATE resumes SET removed = 1, decision = NULL, origin = NULL, text = '', filename = '', starts = '[]', vectors = NULL WHERE id = ?", (resume_id,))
        con.execute("DELETE FROM confirmed WHERE resume = ?", (resume_id,))
        drop_files(con, [sha])
    return {"ok": True}


@app.get("/api/resumes/{resume_id}/file")
def original(resume_id: int, request: Request):
    with closing(db()) as con:
        row = None
        if request.state.user["role"] in ("viewer", "admin"):  # what HR sent to the shortlist
            row = con.execute("SELECT r.* FROM resumes r JOIN jobs j ON j.id = r.job WHERE r.id = ? AND r.decision = 'shortlist' AND NOT r.removed AND j.filled IS NULL", (resume_id,)).fetchone()
            if not row and request.state.user["role"] == "viewer":
                raise HTTPException(404, "This resume does not exist.")
        if not row:
            row = own_resume(con, resume_id, request.state.user)
    kind = Path(row["filename"]).suffix.lower()
    return FileResponse(DATA / "files" / (row["sha"] + kind), filename=row["filename"], content_disposition_type="inline" if kind == ".pdf" else "attachment")


class Confirm(BaseModel):
    key: str
    value: bool | None


@app.post("/api/resumes/{resume_id}/confirm")
def confirm(resume_id: int, body: Confirm, request: Request):
    with closing(db()) as con, con:
        own_resume(con, resume_id, request.state.user)
        con.execute("DELETE FROM confirmed WHERE resume = ? AND key = ?", (resume_id, body.key))
        if body.value is not None:
            con.execute("INSERT INTO confirmed VALUES (?,?,?)", (resume_id, body.key, int(body.value)))
    return {"ok": True}


class Decide(BaseModel):
    decision: str | None


@app.post("/api/resumes/{resume_id}/decide")
def decide(resume_id: int, body: Decide, request: Request):
    """HR decides: shortlist, ask or no. The app never decides. It keeps what it said, to compare later."""
    if body.decision not in ("shortlist", "ask", "no", None):
        raise HTTPException(400, "This decision does not exist.")
    with closing(db()) as con, con:
        user = request.state.user
        job = open_job(con, own_resume(con, resume_id, user)["job"])
        said = results(con, job, user["id"], resume_id)[0][0]["tier"]
        con.execute("UPDATE resumes SET decision = ?, decided = ?, said = ? WHERE id = ?", (body.decision, datetime.now().isoformat(timespec="seconds"), said, resume_id))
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
            open_job(con, body.job)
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
    """One HR user teaches the app that a word means the same as a requirement, or takes that back."""
    word = body.word.strip()
    if len(word) < 2:
        raise HTTPException(400, "Please type a word.")
    with closing(db()) as con, con:
        user = me(request, con)
        words = learned(con, user["id"])
        mine = words.setdefault(body.label, [])
        if body.forget and word in mine:
            mine.remove(word)
        elif not body.forget and word not in rules.words_in_use.get().get(body.label, []):
            mine.append(word)
        con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (f"words {user['id']}", json.dumps({k: v for k, v in words.items() if v})))
    return {"ok": True}


class Company(BaseModel):
    places: list[str]
    written_in: list[str]
    education: int
    speaks: list[str]


@app.put("/api/company")
def change_company(body: Company):
    with closing(db()) as con, con:
        con.execute("INSERT OR REPLACE INTO settings VALUES ('company', ?)", (json.dumps({**company(con), **body.model_dump()}),))
    return {"ok": True}


class Message(BaseModel):
    text: str


@app.post("/api/jobs/{job_id}/ask")
def message(job_id: int, body: Message, request: Request):
    with closing(db()) as con, con:
        job = get_job(con, job_id)
        people, resumes = results(con, job, request.state.user["id"])
        out = ask.answer(body.text, job, people, resumes)
        if changed := out.pop("job", None):
            open_job(con, job_id)
            save_job(con, changed)
            out["changed"] = True
        return out


@app.get("/api/jobs/{job_id}/excel")
def excel(job_id: int, request: Request):
    with closing(db()) as con:
        job = get_job(con, job_id)
        people = people_for(con, job, request.state.user)
    labels = [(c["key"], c["label"]) for c in next((p["checks"] for p in people if p["checks"]), [])]
    rows = [["No.", "Name", "Result", "Match (of 100)", "Why", *[l for _, l in labels], "Questions to ask", "Notes", "File", "Received"]]
    words = {"yes": "Yes", "partly": "Check", "missing": "Not stated", "no": "No"}
    for p in people:
        found = {c["key"]: c for c in p["checks"]}
        rows.append([p["rank"], p["name"], TIERS[p["tier"]], p["score"], p["verdict"],
                     *[f"{words[found[k]['status']]}. {found[k]['why']}" if k in found else "" for k, _ in labels],
                     "\n".join(c["ask"] for c in p["checks"] if c["ask"]) if p["tier"] not in ("no", "unread") else "", "\n".join(p["flags"]), p["file"], p["received"].replace("T", " ")])
    return workbook(f"results-{job_id}.xlsx", rows, [5, 22, 12, 10] + [34] * (len(rows[0]) - 4), range(6, 6 + len(labels)))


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
        if not con.execute("SELECT 1 FROM users").fetchone():
            print(f"Setup code for the first account: {setup_code}", flush=True)
    threading.Thread(target=watch_mail, daemon=True).start()
    # Only this computer can reach the app, unless HR_HOST says otherwise. Use https then: see INSTALL.md.
    uvicorn.run(app, host=os.environ.get("HR_HOST", "127.0.0.1"), port=port, log_level="warning")

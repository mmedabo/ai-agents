"""Jobs are shared. Only HR changes a job for everybody.

trials:   the rules that one person tries for one job. Only this person sees the effect.
requests: what an employee asks for: a new job, or a change of a job. HR or management says yes or no.
history:  who changed what in a job, and when. It only grows.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from . import rules

TABLES = """
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, title TEXT, criteria TEXT, off TEXT DEFAULT '[]', folder TEXT UNIQUE,
        creator INTEGER REFERENCES users(id) ON DELETE SET NULL, filled TEXT, filled_by TEXT,
        positions INTEGER DEFAULT 1, hired INTEGER DEFAULT 0, created TEXT, description TEXT DEFAULT '',
        department TEXT DEFAULT '', place TEXT DEFAULT '', trainable INTEGER DEFAULT 0, reason TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS trials(user INTEGER REFERENCES users(id) ON DELETE CASCADE, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
        rules TEXT, PRIMARY KEY(user, job));
    CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE,
        job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, change TEXT, note TEXT, made TEXT,
        state TEXT DEFAULT 'waiting', answer TEXT DEFAULT '', answered TEXT, answered_by TEXT);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, at TEXT, name TEXT, what TEXT);"""
NEWER = {"description": "TEXT DEFAULT ''", "department": "TEXT DEFAULT ''", "place": "TEXT DEFAULT ''", "trainable": "INTEGER DEFAULT 0", "reason": "TEXT DEFAULT ''"}
RULES = ("criteria", "off", "trainable")
DETAILS = {"title": "Title", "department": "Department", "place": "Place", "positions": "Positions", "hired": "Positions filled"}
REASONS = {"": "all positions are filled", "stopped": "not needed any more", "mistake": "made by mistake"}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def upgrade(con) -> None:
    """A database from an earlier version gets the newer columns."""
    have = {c["name"] for c in con.execute("PRAGMA table_info(jobs)")}
    for column, kind in NEWER.items():
        if column not in have:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {column} {kind}")


# ---------- the shared job ----------

def get(con, job_id: int, user_id: int | None = None) -> dict:
    """The job as everybody has it. With user_id: with the rules that this person tries."""
    row = con.execute("SELECT j.*, u.name AS creator_name FROM jobs j LEFT JOIN users u ON u.id = j.creator WHERE j.id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This job does not exist.")
    job = {**dict(row), "criteria": json.loads(row["criteria"]), "off": json.loads(row["off"]), "trainable": bool(row["trainable"]), "changes": []}
    if user_id and (trial := con.execute("SELECT rules FROM trials WHERE user = ? AND job = ?", (user_id, job_id)).fetchone()):
        tried = json.loads(trial[0])
        job = {**job, **tried, "changes": difference(job, tried)}
    return job


def get_open(con, job_id: int, user_id: int | None = None) -> dict:
    """A job that people can still work on."""
    job = get(con, job_id, user_id)
    if job["filled"]:
        raise HTTPException(400, "This job is in the archive. Open it again first.")
    return job


def add(con, inbox: Path, job: dict, user_id: int) -> int:
    folder = re.sub(r"[^\w\- ]", "", job["title"]).strip() or "job"
    if con.execute("SELECT 1 FROM jobs WHERE folder = ?", (folder,)).fetchone():
        folder += f" {con.execute('SELECT coalesce(max(id), 0) + 1 FROM jobs').fetchone()[0]}"
    (inbox / folder).mkdir(exist_ok=True)
    job_id = con.execute("INSERT INTO jobs(title, criteria, folder, creator, created) VALUES (?, '[]', ?, ?, ?)", (job["title"], folder, user_id, now()[:10])).lastrowid
    save(con, {**get(con, job_id), **job})
    return job_id


def in_order(criteria: list[dict]) -> list[dict]:
    """Must-haves first, as on the page. So "R2" is the second need that a person sees."""
    return sorted(({"group": c["group"], "text": c["text"]} for c in criteria), key=lambda c: c["group"] != "must")


def save(con, job: dict) -> None:
    if not 1 <= job["positions"] <= 999 or not 0 <= job["hired"] <= job["positions"]:
        raise HTTPException(400, "Please check the numbers. A job has 1 position or more, and the filled positions cannot be more than that.")
    con.execute("UPDATE jobs SET title = ?, criteria = ?, off = ?, trainable = ?, positions = ?, hired = ?, description = ?, department = ?, place = ? WHERE id = ?",
                (job["title"], json.dumps(in_order(job["criteria"])), json.dumps(job["off"]), bool(job["trainable"]), job["positions"], job["hired"], job["description"], job["department"], job["place"], job["id"]))


# ---------- what is different, in words ----------

def difference(old: dict, new: dict) -> list[dict]:
    """[{sign: + - =, text}]: what new changes in old. For a new job, old is empty."""
    out, say = [], lambda sign, text: out.append({"sign": sign, "text": text})
    for key, name in DETAILS.items():
        if key in new and new[key] != old.get(key, new[key] if key in ("title", "hired") else None) and (new[key] or old.get(key)):
            say("=", f"{name}: {old[key]} → {new[key] or 'none'}" if old.get(key) else f"{name}: {new[key]}")
    if "description" in new and new["description"] != old.get("description", ""):
        say("=", "New job description" if old.get("description") else "With a job description")
    if "criteria" in new:
        labels = lambda job: {rules.understand(c["text"])["label"]: c["group"] for c in job.get("criteria", [])}
        a, b, group = labels(old), labels(new), {"must": "Must-have", "nice": "Nice to have"}
        for label, g in b.items():
            if label not in a:
                say("+", f"{group[g]}: {label}")
            elif a[label] != g:
                say("=", f"{label}: now {'a must-have' if g == 'must' else 'only nice to have'}")
        for label, g in a.items():
            if label not in b:
                say("-", f"{group[g]}: {label}")
    for key in rules.COMPANY_LABELS:
        was, is_ = key in old.get("off", []), key in new.get("off", old.get("off", []))
        if was != is_:
            say("-" if is_ else "+", f"Company rule: {rules.COMPANY_LABELS[key]}")
    if "trainable" in new and bool(new["trainable"]) != bool(old.get("trainable")):
        say("+" if new["trainable"] else "-", "Also people we can train")
    return out


def in_words(changes: list[dict]) -> str:
    return ", ".join((c["sign"] + " " if c["sign"] != "=" else "") + c["text"] for c in changes)


def note(con, job_id: int, name: str, what: str) -> None:
    con.execute("INSERT INTO history(job, at, name, what) VALUES (?,?,?,?)", (job_id, now(), name, what))


def history(con, job_id: int) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT at, name, what FROM history WHERE job = ? ORDER BY id DESC LIMIT 50", (job_id,))]


# ---------- try alone ----------

def try_rules(con, user_id: int, job_id: int, tried: dict) -> None:
    """Keep the rules that this person tries. When they are the same as the shared rules, there is nothing to keep."""
    con.execute("DELETE FROM trials WHERE user = ? AND job = ?", (user_id, job_id))
    tried = {**{k: tried[k] for k in RULES}, "criteria": in_order(tried["criteria"])}
    if difference(get(con, job_id), tried):
        con.execute("INSERT INTO trials VALUES (?,?,?)", (user_id, job_id, json.dumps(tried)))


def tidy_trials(con, job_id: int) -> None:
    """After a change for everybody: a try-out that became the shared rule ends."""
    shared = get(con, job_id)
    for row in con.execute("SELECT user, rules FROM trials WHERE job = ?", (job_id,)).fetchall():
        if not difference(shared, json.loads(row["rules"])):
            con.execute("DELETE FROM trials WHERE user = ? AND job = ?", (row["user"], job_id))


# ---------- ask, and say yes or no ----------

def ask(con, user_id: int, job_id: int | None, change: dict, text: str) -> int:
    """Ask for a new job (no job_id) or for a change. A second request for the same job joins the first one, while that one waits."""
    if job_id:
        if first := con.execute("SELECT change, note FROM requests WHERE user = ? AND job = ? AND state = 'waiting'", (user_id, job_id)).fetchone():
            change, text = {**json.loads(first["change"]), **change}, " ".join(t for t in (first["note"], text.strip()) if t)
        change = {k: v for k, v in change.items() if difference(get(con, job_id), {k: v})}
        if not change:
            raise HTTPException(400, "Nothing is different from the shared job.")
        con.execute("DELETE FROM requests WHERE user = ? AND job = ? AND state = 'waiting'", (user_id, job_id))
    return con.execute("INSERT INTO requests(user, job, change, note, made) VALUES (?,?,?,?,?)", (user_id, job_id, json.dumps(change), text.strip()[:500], now())).lastrowid


def requests(con, user: dict) -> list[dict]:
    """For an employee: the own requests. For HR and management: everything that waits for a yes."""
    own = user["id"] if user["role"] == "employee" else None
    out = []
    for row in con.execute("""SELECT r.*, u.name FROM requests r JOIN users u ON u.id = r.user
            WHERE r.user = :own OR (:own IS NULL AND r.state = 'waiting') ORDER BY r.state = 'waiting' DESC, r.id DESC LIMIT 20""", {"own": own}).fetchall():
        change, old = json.loads(row["change"]), get(con, row["job"]) if row["job"] else {}
        out.append({**{k: row[k] for k in ("id", "job", "name", "note", "made", "state", "answer", "answered", "answered_by")},
                    "title": old.get("title") or change["title"], "changes": difference(old, change) if row["state"] == "waiting" else [], "description": change.get("description", "")})
    return out


def answer(con, inbox: Path, request_id: int, user: dict, yes: bool, text: str) -> None:
    row = con.execute("SELECT r.*, u.name FROM requests r JOIN users u ON u.id = r.user WHERE r.id = ? AND r.state = 'waiting'", (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This request does not wait any more.")
    change, job_id = json.loads(row["change"]), row["job"]
    if yes and job_id:
        old = get_open(con, job_id)
        save(con, {**old, **change})
        tidy_trials(con, job_id)
        note(con, job_id, user["name"], f"Yes to {row['name']}: {in_words(difference(old, change))}")
    elif yes:
        job_id = add(con, inbox, change, row["user"])
        note(con, job_id, user["name"], f"Yes to {row['name']}: new job")
    con.execute("UPDATE requests SET state = ?, job = ?, answer = ?, answered = ?, answered_by = ? WHERE id = ?", ("yes" if yes else "no", job_id, text.strip()[:500], now(), user["name"], request_id))
    if not yes and job_id:
        note(con, job_id, user["name"], f"No to {row['name']}" + (f": {text.strip()[:200]}" if text.strip() else ""))

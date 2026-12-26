"""Jobs are shared, and so are the rules that sort the people. Everybody can ask for a change, and one person answers: HR.
When HR asks, management answers. Only before the first resume does HR set the rules alone.

trials:   the rules that one person tries for one job. Only this person sees the effect.
requests: a new job, a change of a job, of the company rules or of the words. An answered request stays: it says who asked for which rule, why, and who said yes.
history:  who changed what in a job, and when. It only grows.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from . import login, rules
from .login import HR
from .resume import LEVELS

TABLES = """
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, title TEXT, criteria TEXT, off TEXT DEFAULT '[]', folder TEXT UNIQUE,
        creator INTEGER REFERENCES users(id) ON DELETE SET NULL, filled TEXT, filled_by TEXT,
        positions INTEGER DEFAULT 1, hired INTEGER DEFAULT 0, created TEXT, description TEXT DEFAULT '',
        department TEXT DEFAULT '', place TEXT DEFAULT '', trainable INTEGER DEFAULT 0, reason TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS trials(user INTEGER REFERENCES users(id) ON DELETE CASCADE, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
        rules TEXT, PRIMARY KEY(user, job));
    CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE,
        job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, change TEXT, note TEXT, made TEXT,
        state TEXT DEFAULT 'waiting', answer TEXT DEFAULT '', answered TEXT, answered_by TEXT, what TEXT DEFAULT '', away INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, at TEXT, name TEXT, what TEXT);"""
NEWER = {"description": "TEXT DEFAULT ''", "department": "TEXT DEFAULT ''", "place": "TEXT DEFAULT ''", "trainable": "INTEGER DEFAULT 0", "reason": "TEXT DEFAULT ''"}
RULES = ("criteria", "off", "trainable")
DETAILS = {"title": "Title", "department": "Department", "place": "Place", "positions": "Positions", "hired": "Positions filled"}
REASONS = {"": "all positions are filled", "stopped": "not needed any more", "mistake": "made by mistake"}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def upgrade(con) -> None:
    """A database from an earlier version gets the newer columns."""
    for table, columns in {"jobs": NEWER, "requests": {"what": "TEXT DEFAULT ''", "away": "INTEGER DEFAULT 0"}}.items():
        have = {c["name"] for c in con.execute(f"PRAGMA table_info({table})")}
        for column, kind in columns.items():
            if column not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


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
    if "company" in new:
        a, b = old["company"], new["company"]
        for key, name in {"places": "Lives in", "written_in": "Resume language", "speaks": "Speaks and writes"}.items():
            for sign, some, other in (("+", b, a), ("-", a, b)):
                for x in some.get(key, a[key]):
                    if x not in other.get(key, a[key]):
                        say(sign, f"{name}: {x}")
        if b.get("education", a["education"]) != a["education"]:
            say("=", f"Education: {LEVELS[a['education']]} → {LEVELS[b['education']]} or higher")
        return out
    if "words" in new:
        for sign, words in (("+", new["words"]), ("-", new.get("forget", {}))):
            for label, some in words.items():
                for w in some:
                    say(sign, f"“{w}” counts as {label}")
        return out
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

def approver(con, role: str) -> str | None:
    """Who answers a request of this role: HR. When HR asks, management answers. None: there is no management account, and HR answers for itself."""
    if role not in HR:
        return "HR"
    return "CEO" if login.OPEN or con.execute("SELECT 1 FROM users WHERE role = 'viewer' AND secret != ''").fetchone() else None


def may_answer(user: dict, who: str | None) -> bool:
    return user["role"] == "viewer" if who == "CEO" else user["role"] in HR


def unused(con, job_id: int | None = None) -> bool:
    """No resume is sorted by these rules yet."""
    return not con.execute("SELECT 1 FROM resumes WHERE NOT removed AND job = coalesce(?, job)", (job_id,)).fetchone()


def alone(con, user: dict, job_id: int | None = None) -> bool:
    """HR sets the rules of a new job alone. After the first resume, a change needs a yes. Without a management account, HR answers for itself."""
    return user["role"] in HR and (unused(con, job_id) or approver(con, user["role"]) is None)


def _kind(change: dict) -> str:
    return next((k for k in ("company", "words") if k in change), "job")


def _base(con, job_id: int | None, shared: dict) -> dict:
    """What a request changes: the shared job, or the company rules and the words."""
    return get(con, job_id) if job_id else shared


def _only_new(base: dict, change: dict) -> dict:
    """Leave out what is the same as the shared rules."""
    if "company" in change:
        return {"company": {k: v for k, v in change["company"].items() if v != base["company"].get(k)}}
    if "words" in change:
        have = lambda label, w: w in base["words"].get(label, [])
        return {"words": {label: [w for w in some if not have(label, w)] for label, some in change["words"].items()},
                "forget": {label: [w for w in some if have(label, w)] for label, some in change.get("forget", {}).items()}}
    return {k: v for k, v in change.items() if difference(base, {k: v})}


def _joined(old: dict, new: dict) -> dict:
    """Two requests of one person for the same thing become one."""
    if "company" in new:
        return {"company": {**old["company"], **new["company"]}}
    if "words" in new:
        return {k: {label: list(dict.fromkeys([*old[k].get(label, []), *new[k].get(label, [])])) for label in {**old[k], **new[k]}} for k in ("words", "forget")}
    return {**old, **new}


def ask(con, user_id: int, job_id: int | None, change: dict, text: str, shared: dict) -> int:
    """Ask for a new job (no job_id), or for a change of a job, of the company rules or of the words. shared: {company, words} as everybody has them now.
    A second request for the same thing joins the first one, while that one waits."""
    kind, base, notes = _kind(change), {}, [text.strip()]
    if job_id or kind != "job":
        base = _base(con, job_id, shared)
        change = _only_new(base, change)
        waiting = con.execute("SELECT id, change, note FROM requests WHERE user = ? AND job IS ? AND state = 'waiting'", (user_id, job_id)).fetchall()
        if first := next((r for r in waiting if _kind(json.loads(r["change"])) == kind), None):
            change, notes = _joined(json.loads(first["change"]), change), [first["note"], *notes]
        if not change or not difference(base, change):
            raise HTTPException(400, "Nothing is different from the shared rules.")
        if first:
            con.execute("DELETE FROM requests WHERE id = ?", (first["id"],))
    return con.execute("INSERT INTO requests(user, job, change, note, made, what) VALUES (?,?,?,?,?,?)",
                       (user_id, job_id, json.dumps(change), " ".join(dict.fromkeys(n for n in notes if n))[:500], now(), in_words(difference(base, change)))).lastrowid


def requests(con, user: dict, shared: dict) -> list[dict]:
    """Every request, the waiting ones first. mine: this person asked. may: this person answers."""
    out = []
    for row in con.execute("SELECT r.*, u.name, u.role FROM requests r JOIN users u ON u.id = r.user ORDER BY r.state = 'waiting' DESC, r.id DESC LIMIT 80").fetchall():
        change, waits, who = json.loads(row["change"]), row["state"] == "waiting", approver(con, row["role"])
        old = _base(con, row["job"], shared) if row["job"] or _kind(change) != "job" else {}
        out.append({**{k: row[k] for k in ("id", "job", "name", "note", "made", "state", "answer", "answered", "answered_by", "what")}, "mine": row["user"] == user["id"] and not row["away"], "may": waits and may_answer(user, who), "who": who or "HR",
                    "kind": "new" if not old else _kind(change), "title": {"company": "Company rules", "words": "Words that mean the same"}.get(_kind(change)) or old.get("title") or change["title"],
                    "changes": difference(old, change) if waits else [], "description": change.get("description", "") if waits else ""})
    return out


def answer(con, inbox: Path, request_id: int, user: dict, yes: bool, text: str, shared: dict) -> dict:
    """Say yes or no. After a yes, a change of a job works at once. Return a change of the company rules or of the words: the server keeps those."""
    row = con.execute("SELECT r.*, u.name, u.role FROM requests r JOIN users u ON u.id = r.user WHERE r.id = ? AND r.state = 'waiting'", (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This request does not wait any more.")
    who = approver(con, row["role"])
    if not may_answer(user, who):
        raise HTTPException(403, "The CEO answers this, because HR asks." if who == "CEO" else "HR answers this.")
    change, job_id, kind = json.loads(row["change"]), row["job"], _kind(json.loads(row["change"]))
    what = in_words(difference(_base(con, job_id, shared), change)) if job_id or kind != "job" else row["what"]
    if yes and job_id:
        save(con, {**get_open(con, job_id), **change})
        tidy_trials(con, job_id)
        note(con, job_id, user["name"], f"Yes to {row['name']}: {what}")
    elif yes and kind == "job":
        job_id = add(con, inbox, change, row["user"])
        note(con, job_id, user["name"], f"Yes to {row['name']}: new job")
    con.execute("UPDATE requests SET state = ?, job = ?, answer = ?, answered = ?, answered_by = ?, what = ? WHERE id = ?", ("yes" if yes else "no", job_id, text.strip()[:500], now(), user["name"], what or row["what"], request_id))
    if not yes and job_id:
        note(con, job_id, user["name"], f"No to {row['name']}" + (f": {text.strip()[:200]}" if text.strip() else ""))
    return {**change, "user": row["user"]} if yes and kind != "job" else {}

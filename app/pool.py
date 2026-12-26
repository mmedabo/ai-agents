"""The shared shortlist of a job. HR, the CEO or an employee puts a person there. After that, each step has one owner:

check   a colleague who knows the work looks at the technical details: good, unsure or no. HR can skip this step.
ceo     the CEO says who to meet: meet or pass
hr      HR invites the person, or takes the person off: invited or out

Nobody hands a person over. turn() says whose turn it is, and each home page shows it.
"""
import json
import sqlite3
from collections import Counter

TABLE = """
    CREATE TABLE IF NOT EXISTS opinions(job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, sha TEXT, step TEXT, value TEXT, note TEXT DEFAULT '', marks TEXT DEFAULT '{}',
        name TEXT, at TEXT, PRIMARY KEY(job, sha, step));"""
VALUES = {"check": ("good", "unsure", "no", "skip"), "ceo": ("meet", "pass"), "hr": ("invited", "out")}


def upgrade(con: sqlite3.Connection) -> None:
    """An earlier version had a table only for the answers of the CEO."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'answers'").fetchone():
        con.execute("INSERT OR IGNORE INTO opinions(job, sha, step, value, note, name, at) SELECT job, sha, 'ceo', value, note, name, at FROM answers")
        con.execute("DROP TABLE answers")


def members(con: sqlite3.Connection, job_id: int) -> dict[str, list[sqlite3.Row]]:
    """{file: its resumes on the list}. Two people can have the same file: the one of HR comes first."""
    out: dict[str, list[sqlite3.Row]] = {}
    for row in con.execute("""SELECT r.*, coalesce(s.name, u.name) AS chosen_by FROM resumes r JOIN users u ON u.id = r.owner LEFT JOIN users s ON s.id = r.sender AND s.role = 'viewer'
            WHERE r.job = ? AND r.decision = 'shortlist' AND NOT r.removed ORDER BY u.role IN ('admin', 'hr') DESC, r.id""", (job_id,)):
        out.setdefault(row["sha"], []).append(row)
    return out


def opinions(con: sqlite3.Connection, job_id: int) -> dict[str, dict[str, dict]]:
    """{file: {step: {value, note, marks, name, at}}}"""
    out: dict[str, dict[str, dict]] = {}
    for r in con.execute("SELECT * FROM opinions WHERE job = ?", (job_id,)):
        out.setdefault(r["sha"], {})[r["step"]] = {"value": r["value"], "note": r["note"], "marks": json.loads(r["marks"]), "name": r["name"], "at": r["at"]}
    return out


def turn(said: dict[str, dict]) -> str:
    """Whose turn is it? check, ceo or invite. Or the end: invited or stopped."""
    check, ceo, hr = ((said.get(step) or {}).get("value") for step in ("check", "ceo", "hr"))
    if hr:
        return "invited" if hr == "invited" else "stopped"
    if ceo:
        return "invite" if ceo == "meet" else "stopped"
    return "check" if not check else "stopped" if check == "no" else "ceo"


def numbers(con: sqlite3.Connection, job_id: int) -> dict[str, int]:
    """How many people are on the list, and how many wait for whom."""
    said = opinions(con, job_id)
    n = Counter(turn(said.get(sha, {})) for sha in members(con, job_id))
    return {"listed": n.total(), **{step: n[step] for step in ("check", "ceo", "invite", "invited", "stopped")}, "meet": n["invite"] + n["invited"]}


def say(con: sqlite3.Connection, job_id: int, sha: str, step: str, value: str | None, note: str, name: str, at: str) -> None:
    """Keep one opinion. No value: take it back. What the colleague marked in the resume stays."""
    con.execute("INSERT OR IGNORE INTO opinions(job, sha, step) VALUES (?,?,?)", (job_id, sha, step))
    con.execute("UPDATE opinions SET value = ?, note = ?, name = ?, at = ? WHERE job = ? AND sha = ? AND step = ?", (value, note.strip()[:500] if value else "", name, at, job_id, sha, step))
    if step == "ceo" and value == "meet":  # the CEO wants to meet a person that HR took off
        con.execute("DELETE FROM opinions WHERE job = ? AND sha = ? AND step = 'hr' AND value = 'out'", (job_id, sha))


def mark(con: sqlite3.Connection, job_id: int, sha: str, key: str, value: bool | None, name: str, at: str) -> None:
    """The colleague says about one need: it is met, or not. Everybody sees it."""
    con.execute("INSERT OR IGNORE INTO opinions(job, sha, step) VALUES (?,?,'check')", (job_id, sha))
    marks = json.loads(con.execute("SELECT marks FROM opinions WHERE job = ? AND sha = ? AND step = 'check'", (job_id, sha)).fetchone()[0])
    marks = {**marks, key: value} if value is not None else {k: v for k, v in marks.items() if k != key}
    con.execute("UPDATE opinions SET marks = ?, name = ?, at = ? WHERE job = ? AND sha = ? AND step = 'check'", (json.dumps(marks), name, at, job_id, sha))

"""Web server and storage. Start: python -m app.server"""
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel

from . import ask, model, reader, rules
from .resume import LANGUAGES, PLACES, Resume

ROOT = Path(__file__).parent.parent
DATA = Path(os.environ.get("HR_DATA", ROOT / "client-data" / "app"))
INBOX = Path(os.environ.get("HR_INBOX", DATA / "inbox"))  # one folder for each job; can be a synced OneDrive folder
COMPANY_FILE = Path(os.environ.get("HR_COMPANY", ROOT / "client-data" / "company.json"))
MAX_BYTES = 15 * 1024 * 1024
TIERS = {"good": "Good fit", "maybe": "Maybe", "no": "Not a fit", "unread": "Could not read"}

app = FastAPI(docs_url=None, redoc_url=None)
_scan = threading.Lock()


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DATA / "hr.db", timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def start() -> None:
    (DATA / "files").mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    with closing(db()) as con, con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, title TEXT, criteria TEXT, off TEXT DEFAULT '[]', folder TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS resumes(id INTEGER PRIMARY KEY, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, filename TEXT,
                sha TEXT, received TEXT, text TEXT, starts TEXT, vectors BLOB, removed INTEGER DEFAULT 0, UNIQUE(job, sha));
            CREATE TABLE IF NOT EXISTS confirmed(resume INTEGER REFERENCES resumes(id) ON DELETE CASCADE, key TEXT, value INTEGER, PRIMARY KEY(resume, key));
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);""")
        for label, words in learned(con).items():
            for word in words:
                teach(label, word)


def setting(con, name: str) -> str | None:
    row = con.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def learned(con) -> dict[str, list[str]]:
    """The words that HR taught the app."""
    return json.loads(setting(con, "words") or "{}")


def teach(label: str, word: str) -> None:
    if label not in rules.WORDS:
        rules.WORDS[label] = rules.meanings(label)[1]
    if word not in rules.WORDS[label]:
        rules.WORDS[label].append(word)


def company(con) -> dict:
    saved = setting(con, "company") or (COMPANY_FILE.read_text("utf-8") if COMPANY_FILE.exists() else "{}")
    return {**rules.COMPANY, **json.loads(saved)}


def get_job(con, job_id: int) -> dict:
    row = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This job does not exist.")
    return {"id": row["id"], "title": row["title"], "criteria": json.loads(row["criteria"]), "off": json.loads(row["off"]), "folder": row["folder"]}


def save_job(con, job: dict) -> None:
    con.execute("UPDATE jobs SET title = ?, criteria = ?, off = ? WHERE id = ?", (job["title"], json.dumps(job["criteria"]), json.dumps(job["off"]), job["id"]))


def take_in(con, job_id: int, filename: str, data: bytes) -> bool:
    """Store one resume. Return False when this job already has the same file."""
    sha = hashlib.sha256(data).hexdigest()
    if con.execute("SELECT 1 FROM resumes WHERE job = ? AND sha = ?", (job_id, sha)).fetchone():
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
    con.execute("INSERT INTO resumes(job, filename, sha, received, text, starts, vectors) VALUES (?,?,?,?,?,?,?)",
                (job_id, filename, sha, datetime.now().isoformat(timespec="seconds"), text, json.dumps(starts), blob))
    return True


def scan(con, job: dict) -> None:
    """Take in new files from the folder of this job."""
    folder = INBOX / job["folder"]
    folder.mkdir(exist_ok=True)
    with _scan, con:
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix.lower() in reader.READABLE | {".doc"} and not path.name.startswith(("~", ".")) and path.stat().st_size <= MAX_BYTES:
                take_in(con, job["id"], path.name, path.read_bytes())


def results(con, job: dict) -> tuple[list[dict], dict[int, Resume]]:
    rows = con.execute("SELECT * FROM resumes WHERE job = ? AND NOT removed", (job["id"],)).fetchall()
    marks: dict[int, dict] = {}
    for m in con.execute("SELECT c.* FROM confirmed c JOIN resumes r ON r.id = c.resume WHERE r.job = ?", (job["id"],)):
        marks.setdefault(m["resume"], {})[m["key"]] = bool(m["value"])
    company_rules, today = company(con), datetime.now().date().isoformat()
    people, resumes = [], {}
    for row in rows:
        base = {"id": row["id"], "file": row["filename"], "received": row["received"], "today": row["received"][:10] == today}
        if not row["text"]:
            people.append({**base, "name": row["filename"], "tier": "unread", "score": None, "checks": [], "flags": [], "notes": [], "breakdown": [], "text": "",
                           "verdict": "I could not read this file. It can be a scan or a photo. Please open it, or ask for a Word or PDF copy."})
            continue
        r = resumes[row["id"]] = Resume(row["text"], row["filename"])
        starts = json.loads(row["starts"])
        vectors = (starts, np.frombuffer(row["vectors"], np.float32).reshape(len(starts), -1)) if row["vectors"] and model.ready() else None
        people.append({**base, "name": r.name, "text": r.text, **rules.screen(r, job["criteria"], company_rules, job["off"], marks.get(row["id"], {}), vectors)})
    order = list(TIERS)
    people.sort(key=lambda p: (order.index(p["tier"]), -(p["score"] or 0), p["name"]))
    for n, p in enumerate(people, 1):
        p["rank"] = n
    rules.stand_out([p for p in people if p["tier"] != "unread"])
    return people, resumes


@app.middleware("http")
async def same_site_only(request: Request, call_next):
    """Other web pages must not be able to send changes to this server."""
    origin = request.headers.get("origin")
    if request.method != "GET" and origin and origin.split("//")[-1] != request.headers.get("host"):
        return JSONResponse({"detail": "Blocked: the request came from another site."}, 403)
    return await call_next(request)


@app.get("/")
def page():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/state")
def state():
    with closing(db()) as con:
        jobs = [get_job(con, r["id"]) for r in con.execute("SELECT id FROM jobs ORDER BY id DESC").fetchall()]
        today = datetime.now().date().isoformat()
        for job in jobs:
            scan(con, job)
            job["count"], job["today"] = con.execute("SELECT count(*), coalesce(sum(substr(received, 1, 10) = ?), 0) FROM resumes WHERE job = ? AND NOT removed", (today, job["id"])).fetchone()
        return {"jobs": jobs, "company": company(con), "inbox": str(INBOX), "places": list(PLACES), "languages": list(LANGUAGES), "model": model.ready()}


@app.post("/api/jobs")
def new_job(text: str = Form(""), file: UploadFile | None = File(None)):
    if file and file.filename:
        path = DATA / "files" / ("jd-" + hashlib.sha256(file.filename.encode()).hexdigest()[:12] + Path(file.filename).suffix.lower())
        path.write_bytes(file.file.read(MAX_BYTES))
        text = (reader.read(path) if path.suffix in reader.READABLE else "") or text
        path.unlink()
    if not text.strip():
        raise HTTPException(400, "I could not find any text. Please paste the job description.")
    job = rules.suggest(text)
    with closing(db()) as con, con:
        folder = re.sub(r"[^\w\- ]", "", job["title"]).strip() or "job"
        if con.execute("SELECT 1 FROM jobs WHERE folder = ?", (folder,)).fetchone():
            folder += f" {con.execute('SELECT coalesce(max(id), 0) + 1 FROM jobs').fetchone()[0]}"
        job_id = con.execute("INSERT INTO jobs(title, criteria, folder) VALUES (?,?,?)", (job["title"], json.dumps(job["criteria"]), folder)).lastrowid
        (INBOX / folder).mkdir(exist_ok=True)
        return get_job(con, job_id)


@app.get("/api/jobs/{job_id}")
def show_job(job_id: int):
    with closing(db()) as con:
        job = get_job(con, job_id)
        scan(con, job)
        people, _ = results(con, job)
        for c in job["criteria"]:
            req = rules.understand(c["text"])
            c["label"] = req["label"]
            c["name"] = req.get("name", req["label"])
            c["words"] = list({w.lstrip("=~").lower(): w.lstrip("=~") for w in req["terms"] if w.lstrip("=~").lower() != c["name"].lower()}.values()) if req["kind"] == "skill" else None
            c["learned"] = learned(con).get(c["name"], [])
        return {"job": job, "people": people}


class JobChange(BaseModel):
    title: str
    criteria: list[dict]
    off: list[str]


@app.put("/api/jobs/{job_id}")
def change_job(job_id: int, body: JobChange):
    with closing(db()) as con, con:
        job = get_job(con, job_id)
        criteria = []
        for c in body.criteria:
            for text in rules.split_requirements(c["text"]) if c.get("new") else [c["text"]]:
                criteria.append({"group": "nice" if c["group"] == "nice" else "must", "text": text})
        save_job(con, {**job, "title": body.title.strip() or job["title"], "criteria": criteria, "off": body.off})
    return {"ok": True}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int):
    """Delete the job and its stored resumes. The files in the inbox folder stay."""
    with closing(db()) as con, con:
        get_job(con, job_id)
        con.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        kept = {r[0] for r in con.execute("SELECT sha FROM resumes WHERE NOT removed")}
    for path in (DATA / "files").iterdir():
        if path.stem not in kept:
            path.unlink()
    return {"ok": True}


@app.post("/api/jobs/{job_id}/resumes")
def add_resumes(job_id: int, files: list[UploadFile]):
    added, same, refused = 0, 0, []
    with closing(db()) as con, con:
        get_job(con, job_id)
        for f in files:
            data = f.file.read(MAX_BYTES + 1)
            name = Path(f.filename or "resume").name
            if len(data) > MAX_BYTES or Path(name).suffix.lower() not in reader.READABLE | {".doc"}:
                refused.append(name)
            elif take_in(con, job_id, name, data):
                added += 1
            else:
                same += 1
    return {"added": added, "same": same, "refused": refused}


@app.delete("/api/resumes/{resume_id}")
def delete_resume(resume_id: int):
    """Delete the content of a resume. Keep only its fingerprint, so the folder scan does not add it again."""
    with closing(db()) as con, con:
        row = con.execute("SELECT * FROM resumes WHERE id = ?", (resume_id,)).fetchone()
        if not row:
            raise HTTPException(404, "This resume does not exist.")
        con.execute("UPDATE resumes SET removed = 1, text = '', filename = '', starts = '[]', vectors = NULL WHERE id = ?", (resume_id,))
        con.execute("DELETE FROM confirmed WHERE resume = ?", (resume_id,))
        if not con.execute("SELECT 1 FROM resumes WHERE sha = ? AND NOT removed", (row["sha"],)).fetchone():
            (DATA / "files" / (row["sha"] + Path(row["filename"]).suffix.lower())).unlink(missing_ok=True)
    return {"ok": True}


@app.get("/api/resumes/{resume_id}/file")
def original(resume_id: int):
    with closing(db()) as con:
        row = con.execute("SELECT * FROM resumes WHERE id = ? AND NOT removed", (resume_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This resume does not exist.")
    kind = Path(row["filename"]).suffix.lower()
    return FileResponse(DATA / "files" / (row["sha"] + kind), filename=row["filename"], content_disposition_type="inline" if kind == ".pdf" else "attachment")


class Confirm(BaseModel):
    key: str
    value: bool | None


@app.post("/api/resumes/{resume_id}/confirm")
def confirm(resume_id: int, body: Confirm):
    with closing(db()) as con, con:
        con.execute("DELETE FROM confirmed WHERE resume = ? AND key = ?", (resume_id, body.key))
        if body.value is not None:
            con.execute("INSERT INTO confirmed VALUES (?,?,?)", (resume_id, body.key, int(body.value)))
    return {"ok": True}


class Words(BaseModel):
    label: str
    word: str
    forget: bool = False


@app.post("/api/words")
def change_word(body: Words):
    """HR teaches the app that a word means the same as a requirement, or takes that back."""
    word = body.word.strip()
    if len(word) < 2:
        raise HTTPException(400, "Please type a word.")
    with closing(db()) as con, con:
        words = learned(con)
        mine = words.setdefault(body.label, [])
        if body.forget and word in mine:
            mine.remove(word)
            rules.WORDS[body.label].remove(word)
        elif not body.forget and word not in rules.WORDS.get(body.label, []):
            mine.append(word)
            teach(body.label, word)
        con.execute("INSERT OR REPLACE INTO settings VALUES ('words', ?)", (json.dumps(words),))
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
def message(job_id: int, body: Message):
    with closing(db()) as con, con:
        job = get_job(con, job_id)
        people, resumes = results(con, job)
        out = ask.answer(body.text, job, people, resumes)
        if changed := out.pop("job", None):
            save_job(con, changed)
            out["changed"] = True
        return out


@app.get("/api/jobs/{job_id}/excel")
def excel(job_id: int):
    with closing(db()) as con:
        job = get_job(con, job_id)
        people, _ = results(con, job)
    book = Workbook()
    sheet = book.active
    sheet.title = "Results"
    labels = [(c["key"], c["label"]) for c in next((p["checks"] for p in people if p["checks"]), [])]
    rows = [["No.", "Name", "Result", "Match (of 100)", "Why", *[l for _, l in labels], "Questions to ask", "Notes", "File", "Received"]]
    words = {"yes": "Yes", "partly": "Check", "missing": "Not stated", "no": "No"}
    for p in people:
        found = {c["key"]: c for c in p["checks"]}
        rows.append([p["rank"], p["name"], TIERS[p["tier"]], p["score"], p["verdict"],
                     *[f"{words[found[k]['status']]}. {found[k]['why']}" if k in found else "" for k, _ in labels],
                     "\n".join(c["ask"] for c in p["checks"] if c["ask"]) if p["tier"] != "no" else "", "\n".join(p["flags"]), p["file"], p["received"].replace("T", " ")])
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
            elif 5 < x <= 5 + len(labels) and value:
                cell.fill = PatternFill("solid", fgColor=fills[value.split(".")[0]])
    for x in range(1, len(rows[0]) + 1):
        sheet.column_dimensions[sheet.cell(1, x).column_letter].width = {1: 5, 2: 22, 3: 12, 4: 10}.get(x, 34)
    sheet.freeze_panes = "C2"
    out = io.BytesIO()
    book.save(out)
    return Response(out.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="results-{job_id}.xlsx"'})


start()

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    print(f"Open http://localhost:{port} in your browser", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")  # this computer only: there is no login yet

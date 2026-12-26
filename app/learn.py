"""What the app learns, without AI. It compares its results with what people decide.

noticed() proposes a change of the rules, with the people that prove it. Nothing changes before somebody asks for it and one person says yes.
Then the change works for everybody. The approved changes are the knowledge of the company: new jobs of the same kind start from them.
"""
import sqlite3
from functools import lru_cache

from . import rules
from .resume import find

TABLES = """
    CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, user INTEGER REFERENCES users(id) ON DELETE CASCADE, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, sha TEXT, helps INTEGER, note TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS kept(user INTEGER REFERENCES users(id) ON DELETE CASCADE, job INTEGER REFERENCES jobs(id) ON DELETE CASCADE, what TEXT, seen INTEGER, PRIMARY KEY(user, job, what));"""
ENOUGH = 2  # one person proves nothing


@lru_cache(3000)
def _names(text: str) -> frozenset[str]:
    """The word groups that a resume names. Only the words that the app has from the start: people teach words for one need, not for a new one."""
    return frozenset(name for name, terms in {**rules.WORDS, **rules.NARROW}.items() if name not in rules._VAGUE and find([name, *[t for t in terms if t[0] != "~"]], text))


def _some(people: list[dict]) -> str:
    names = [p["name"] for p in people]
    return ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")


def noticed(job: dict, liked: list[dict], refused: list[dict], kept: dict[str, int]) -> list[dict]:
    """liked: people that somebody chose. refused: people that somebody did not want. kept: {proposal: number of people when this person said "keep the rule"}.
    Return [{key, text, why, change, people}], the clearest proposal first."""
    out = []
    without = lambda i: [c for n, c in enumerate(job["criteria"]) if n != i]
    status = lambda p, key: next((c["status"] for c in p["checks"] if c["key"] == key), "yes")

    def propose(key: str, text: str, why: str, change: dict, proof: list[dict]) -> None:
        if len(proof) > kept.get(key, 0):
            out.append({"key": key, "text": text, "why": why, "change": change, "people": len(proof)})

    for i, c in enumerate(job["criteria"]):
        need = rules.understand(c["text"])
        if need["kind"] == "ask":
            continue
        open_ = [p for p in liked if status(p, c["text"]) != "yes"]
        if c["group"] == "must" and len(open_) >= ENOUGH and len(open_) * 2 >= len(liked):
            propose(f"nice {c['text']}", f"“{need['label']}” is no real must-have. Make it nice to have.", f"{len(open_)} of the {len(liked)} chosen people do not show it: {_some(open_)}.",
                    {"criteria": [*without(i), {"group": "nice", "text": c["text"]}]}, open_)
        have = [p for p in liked if status(p, c["text"]) == "yes"]
        if c["group"] == "nice" and len(have) == len(liked) > ENOUGH and len(refused) >= ENOUGH and sum(status(p, c["text"]) == "yes" for p in refused) * 3 <= len(refused):
            propose(f"must {c['text']}", f"“{need['label']}” makes the difference. Make it a must-have.", f"All {len(liked)} chosen people have it, and most of the others do not.",
                    {"criteria": [*[x for x in job["criteria"] if x["group"] == "must"], {"group": "must", "text": c["text"]}, *[x for x in without(i) if x["group"] == "nice"]]}, have)
    for key, name in rules.COMPANY_LABELS.items():
        broken = [p for p in liked if status(p, key) == "no"]
        if key not in job["off"] and len(broken) >= ENOUGH:
            propose(f"off {key}", f"The company rule “{name}” stops good people here. Switch it off for this job.", f"{len(broken)} chosen people do not meet it: {_some(broken)}.", {"off": [*job["off"], key]}, broken)
    if len(liked) > ENOUGH and len(refused) > ENOUGH:
        known = {part for c in job["criteria"] for part in rules.meanings(rules.understand(c["text"]).get("topic") or c["text"])[0].split(" or ")}
        few = lambda name: sum(name in _names(p["text"]) for p in refused)
        for name in sorted(set.union(*(set(_names(p["text"])) for p in liked)) - known):
            have = [p for p in liked if name in _names(p["text"])]
            if len(have) * 5 >= len(liked) * 4 and few(name) * 3 <= len(refused):
                propose(f"add {name}", f"“{name}” is in the resumes that you like. Add it as nice to have.", f"{len(have)} of the {len(liked)} chosen people show it, but only {few(name)} of the {len(refused)} others.",
                        {"criteria": [*job["criteria"], {"group": "nice", "text": name}]}, have)
    return sorted(out, key=lambda x: (x["key"].startswith("add"), -x["people"]))[:4]


def agreement(con: sqlite3.Connection) -> dict:
    """How often do people decide the same as the app? This number shows if the rules get better."""
    out = {"same": 0, "other": 0, "helps": 0, "not": 0}
    for said, decision, n in con.execute("SELECT said, decision, count(*) FROM resumes WHERE decision IN ('shortlist', 'no') AND said IN ('good', 'few', 'no') GROUP BY said, decision").fetchall():
        out["same" if (said == "good") == (decision == "shortlist") else "other"] += n
    for helps, n in con.execute("SELECT helps, count(*) FROM feedback GROUP BY helps").fetchall():
        out["helps" if helps else "not"] += n
    return out


def from_earlier_jobs(con: sqlite3.Connection, job: dict, all_jobs: list[dict]) -> list[dict]:
    """Needs that the company used for the same kind of job, and that this job does not have yet."""
    kind = lambda title: rules._kind_of_job(title).get("when") or title.lower()
    have = {rules.understand(c["text"])["label"] for c in job["criteria"]}
    out: dict[str, dict] = {}
    for other in all_jobs:
        if other["id"] != job["id"] and kind(other["title"]) == kind(job["title"]) and other["reason"] != "mistake":
            for c in other["criteria"]:
                label = rules.understand(c["text"])["label"]
                if label not in have:
                    out.setdefault(label, {"text": c["text"], "group": c["group"], "from": other["title"]})
    return list(out.values())[:8]

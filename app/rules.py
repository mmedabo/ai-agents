"""The rules that decide. The same resume and the same requirements always give the same result."""
import json
import re
from contextvars import ContextVar
from functools import lru_cache
from itertools import takewhile
from pathlib import Path

import numpy as np

from . import model
from .resume import LANGUAGES, LEVELS, PLACES, WEAK_LEVEL, Line, Resume, find, months, simplify

WORDS: dict[str, list[str]] = json.loads((Path(__file__).parent / "words.json").read_text("utf-8"))
# A need that is only a part of a wide group. "B2B sales" is a kind of Sales, but a shop assistant does not prove it.
NARROW: dict[str, list[str]] = json.loads((Path(__file__).parent / "narrow.json").read_text("utf-8"))
words_in_use: ContextVar[dict[str, list[str]]] = ContextVar("words", default=WORDS)  # WORDS and the words that one HR user added
COMPANY = {"places": ["Singapore", "Malaysia", "Hong Kong"], "written_in": ["English", "Chinese"], "education": 2, "speaks": ["English"], "offices": ["Singapore", "Malaysia", "Hong Kong"]}

MUST, NICE, BACKGROUND = 50, 30, 20
GOOD, MAYBE = 80, 60  # only for a job without must-haves
SIMILAR = 0.42  # how close a line must be before the model may suggest it

_NO = re.compile(r"(?:\b(?:no|without|zero|lack(?:s|ing)?|not much)\s+(?:\w+\s+){0,2}(?:experience|knowledge|exposure|background)\s+(?:in|with|of|on)\s+(?:[\w/]+[\s,]+){0,6}"
                 r"|\bnot?\s+(?:yet\s+|been\s+)?(?:familiar|experienced|proficient|trained|exposed)\s+(?:in|with|to)\s+(?:[\w/]+[\s,]+){0,6}"
                 r"|\bno\s+(?:prior\s+|formal\s+)?|\bnever\s+(?:\w+\s+){1,4}|没有\S{0,6}|无)$", re.I)
_WISH = re.compile(r"\b(?:interested in|keen to|eager to|willing to|hop(?:e|ing) to|want(?:s|ing)? to|looking to|would like to|aspir(?:e|ing) to|plan(?:s|ning)? to|seeking)\s+(?:[\w/&]+[\s,]+){0,6}$", re.I)
_BASIC = re.compile(r"\b(?:basic|beginner|elementary|limited|some exposure to|exposure to|learning|studying|familiar(?:ity)? with)\s+(?:[\w/&]+[\s,]+){0,3}$", re.I)
_BASIC_AFTER = re.compile(r"^\s*[(:\-–]\s*(?:basic|beginner|elementary|learning)", re.I)
_NO_AFTER = re.compile(r"^\s*(?:experience\s*)?[(:\-–]\s*(?:none|nil|no experience|n/a)\b", re.I)

_ELSEWHERE = re.compile(r"[^.;\n]{0,40}\boutsourced\b|\s*(?:is |was )?(?:handled|done|managed) by\b", re.I)
_NOT_DONE = re.compile(r"[^.;\n]{0,15}\b(?:in progress|not completed|exam (?:planned|pending|in)|expected|candidate)\b", re.I)


# ---------- requirements that HR types ----------

_NUMBERS = {w: str(n) for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
# Needs that no resume can answer. They give a question for the call, and no points.
_ASK = re.compile(r"\b(?:travel|shifts?|rotating|weekends?|public holidays?|overtime|on[- ]call|start immediately|immediate(?:ly)?|notice period|own (?:transport|car|vehicle)|transport|team ?player|team ?work|independent(?:ly)?|"
                  r"communication|interpersonal|positive|attitude|mentality|motivated|self[- ]starter|driven|passionate|meticulous|detail|pressure|fast[- ]paced|multi-?task(?:ing)?|flexib\w+|initiative|"
                  r"singaporeans?|citizens?|prs?|permanent residents?|work (?:pass|permit|visa)|fresh graduates?|entry[- ]level)\b|出差|轮班|吃苦|抗压|团队精神|沟通能力|责任心", re.I)
_LANGUAGE_NEED = re.compile(r"\b(?:speak\w*|spoken|written|command|bilingual|fluen\w+|convers\w+|proficien\w+|language|read|write)\b|流利|读写|口语", re.I)

_LEAD = re.compile(r"^(?:(?:must|know|have|possess|preferably|preferred|minimum|end-to-end|full cycle|full-cycle|some|good|sound|well versed|versed|deep|basic|very|strong|good|excellent|solid|proven|hands-on|practical|working|relevant|advanced|expert|proficien(?:t|cy)|experienced?|knowledge|knowledgeable|skill(?:s|ed)?|ability|familiar(?:ity)?|understanding|background)\s+(?:(?:in|of|with|using|to use)\s+)?)+", re.I)
_TAIL = re.compile(r"(?:\s+(?:experience|skills?|knowledge|background|systems?|tools?|exposure|proficiency|industry|processing|certifi(?:ed|cation|cate)|qualified|holder|field|sector|environment))+$", re.I)
ADVANCED = {"Excel": ["pivot tables", "formulas", "VLOOKUP", "XLOOKUP", "macros", "=VBA", "power query", "dashboards", "数据透视表", "函数"]}


def core(text: str) -> tuple[str, list[str]]:
    """'Advanced Excel (pivot tables, formulas)' -> 'Excel' and the details that prove the level."""
    inside = re.findall(r"\(([^)]*)\)", text)
    details = [d.strip() for i in inside if not re.match(r"(?i)\s*(?:for|to|as|preferred|required|must|nice)\b", i)
               for d in re.split(r"\s*[,;/]\s*|\s+(?:or|and)\s+", re.sub(r"(?i)\b(?:e\.?g\.?|such as|like|including|etc\.?)", "", i)) if len(d.strip()) > 1]
    plain = " ".join(re.sub(r"\([^)]*\)", " ", text).split())
    if concept(plain):
        return plain, details
    short = _TAIL.sub("", _LEAD.sub("", plain)).strip() or plain
    if not details and re.match(r"(?i)(?:advanced|expert)\b", plain) and (known := concept(short)):
        details = ADVANCED.get(known[0], [])
    return short, details


@lru_cache(20000)
def _flat(word: str) -> str:
    return re.sub(r"[\s\-]+", " ", word.lstrip("=~").lower())


_index: tuple[dict, dict] = {}, {}  # the words in use, and which group each word belongs to


def concept(text: str) -> tuple[str, list[str]] | None:
    """The word group that a text names: "sourcing" belongs to Procurement."""
    global _index
    words, groups = _index
    if words is not words_in_use.get():
        words, groups = words_in_use.get(), {}
        every = [*((n, [*t, *words.get(n, [])]) for n, t in NARROW.items()), *words.items()]
        for name, terms in every:
            for w in (name, *terms):
                groups.setdefault(_flat(w), (name, terms))
        for name, terms in reversed(every):  # the exact name wins: CCNP is CCNP, although it also proves CCNA
            groups[name.lower()] = name, terms
        _index = words, groups
    return groups.get(re.sub(r"[\s\-]+", " ", simplify(text).lower()).strip())


def meanings(text: str) -> tuple[str, list[str]]:
    """The label and every word that counts. 'SAP or Oracle' accepts either one."""
    if whole := concept(text):
        return whole[0], [whole[0], *whole[1]]
    label, terms = [], []
    for part in re.split(r"\s+or\s+|\s*/\s*", text):
        part = core(part)[0]
        known = concept(part)
        label.append(known[0] if known else part[:1].upper() + part[1:])
        terms += [known[0], *known[1]] if known else [part]
    return " or ".join(dict.fromkeys(label)), list(dict.fromkeys(terms))


def _language(text: str) -> str | None:
    words = re.sub(r"\b(fluent|fluency|spoken|written|speaks?|speaking|good|native|proficien\w+|language|skills?|and|in|read|write|able to|must)\b", " ", text.lower())
    words = re.sub(r"[()/,&]", " ", words).split()
    return next((k for k, v in LANGUAGES.items() if words and (" ".join(words) in v or all(w in (k.lower(), *v) for w in words))), None)


def understand(text: str) -> dict:
    """Work out what kind of requirement a short phrase is."""
    text = re.sub(r"(?i)\b(at least|minimum|min\.?|over|more than)\s+(" + "|".join(_NUMBERS) + r")\b", lambda m: f"{m[1]} {_NUMBERS[m[2].lower()]}", " ".join(text.split()).strip(" .,;"))
    text = re.sub(r"(\d+)\s*(?:-|–|至|到)\s*(\d+)\s*年", r"\1 to \2 years ", simplify(text))
    text = re.sub(r"(\d+)\s*年(?:以上|及以上)?", r"\1 years ", text)
    low = text.lower()
    m = re.search(r"(\d+)\s*(?:-|–|to)\s*(\d+)\s*(?:years?|yrs?|y)\b|(?:(at most|up to|max(?:imum)?|less than|under)\s*)?(\d+)\s*\+?\s*(?:years?|yrs?|y)\b", low)
    if m:
        lo, hi = (int(m[1]), int(m[2])) if m[1] else (0, int(m[4])) if m[3] else (int(m[4]), None)
        topic = (text[:m.start()] + " " + text[m.end():])
        topic = re.sub(r"(?i)['’]|\b(at least|minimum|min|of|in|with|as|an?|the|or more|or above|and above|above|over|more than|preferably|exp|working|work|relevant|related|hands-on|solid|proven|similar|role|field|experiences?)\b|\+", " ", topic)
        topic = " ".join(re.sub(r"[^\w\s/&\-]", " ", topic).split()).strip("- ")
        amount = f"{lo} to {hi} years" if hi and lo else f"up to {hi} years" if hi else f"{lo}+ years"
        topic, terms = meanings(topic) if topic else ("", [])
        return {"kind": "years", "min": lo, "max": hi, "topic": topic, "terms": terms, "label": f"{amount}{' in ' + topic if topic else ' of work'}"}
    short, details = core(text)
    named = [k for k, v in LANGUAGES.items() if find([k, *v], text)]
    if lang := _language(short) or (named[0] if len(named) == 1 and _LANGUAGE_NEED.search(text) else None):
        return {"kind": "language", "language": lang, "label": lang}
    if _ASK.search(text) and not concept(short) and not re.search(r"\bdegree\b|\bdiploma\b", low):
        return {"kind": "ask", "label": text[:1].upper() + text[1:], "terms": []}
    # The lowest level that HR names is enough: "Diploma or Degree" accepts a diploma.
    for level, rx in ((2, r"\bdiploma\b|大专"), (3, r"\bdegree\b|\bbachelor|graduate\b|本科"), (4, r"\bmaster'?s?\b(?! data)|\bmba\b|硕士"), (5, r"\bph\.?d\b|doctorate|博士")):
        if re.search(rx, low):
            subject = re.search(r"\b(?:in|of)\s+(?!science\b|arts\b)(.+)$", re.sub(r"(?i),?\s*or (?:related|equivalent|similar).*$", "", text))
            subject = re.sub(r"(?i)\b(?:diploma|degree|bachelor'?s?|master'?s?)\b(?:\s+or)?(?:\s+in)?", "", subject[1]).strip() if subject else ""
            return {"kind": "education", "level": level, "subject": subject,
                    "label": f"{LEVELS[level][0].upper() + LEVELS[level][1:]} or higher{' in ' + subject if subject else ''}"}
    if m := re.match(r"(?:must )?(?:based|lives?|living|located|residing) in (.+)|location\s*[:：]\s*(.+)|(.+?)[- ]based$", low):
        places = [p for p, names in PLACES.items() if find([p, *names], text)]
        if places:
            return {"kind": "place", "places": places, "label": "Lives in " + " or ".join(places)}
    label, terms = meanings(short)
    return {"kind": "skill", "label": label + (f" ({', '.join(d.lstrip('=') for d in details[:3])})" if details else ""), "name": label, "terms": terms, "details": details}


def split_requirements(text: str) -> list[str]:
    out = []
    if len(langs := [k for k, v in LANGUAGES.items() if find([k, *v], text)]) > 1 and _LANGUAGE_NEED.search(text) and not re.search(r"\bor\b|\d", text):
        return langs
    if re.match(r"(?i)[^,]*\b(?:degree|diploma|bachelor'?s?)\b", text) and re.search(r"(?i),.*\bor\b", text) and not re.search(r"\d|\bexcel\b", text, re.I):
        return [text]  # "Degree in Electrical, Electronic or Telecom Engineering" is one need
    for part in re.split(r"\s*[,;\n+]\s*(?![^()]*\))", text):  # not inside brackets
        both = re.split(r"\s+(?:and|&)\s+(?![^()]*\))", part)
        known = lambda p: all(concept(core(x)[0]) for x in re.split(r"\s*/\s*|\s+or\s+", p)) or understand(p)["kind"] != "skill"
        out += both if len(both) > 1 and not concept(part) and all(known(p) for p in both) else [part]
    return [re.sub(r"(?i)^and\s+", "", p).strip(" .") for p in out if p.strip(" .")]


# ---------- checks ----------

def _check(status, why, line: Line | None = None, credit=None, ask="", mark=None, end=None):
    """status: yes, partly, missing (the resume does not say) or no (the resume shows it is not met)."""
    return {"status": status, "why": why, "ask": ask, "credit": {"yes": 1, "partly": .5}.get(status, 0) if credit is None else credit,
            "start": line.start if line else None, "end": (end or line.end) if line else None,
            "quote": "", "mark": mark}


def _skill(r: Resume, req: dict, vectors) -> dict:
    strong = [t for t in req["terms"] if not t.startswith("~")]
    weak = [t for t in req["terms"] if t.startswith("~")]
    best = None
    for rank_weak, terms in ((False, strong), (True, weak)):
        for m in find(terms, r.text):
            line = r.line_at(m.start())
            if line.section == "references":
                continue
            before = re.split(r"[.;。；]", r.text[max(0, m.start() - 80):m.start()].replace("\n", " "))[-1]
            after = r.text[m.end():line.end]
            if _NO.search(before) or _NO_AFTER.search(after) or _ELSEWHERE.match(after):
                kind = 1
            elif _WISH.search(before):
                kind = 2
            elif rank_weak:
                kind = 3
            elif _BASIC.search(before) or _BASIC_AFTER.search(after) or _NOT_DONE.match(after):
                kind = 4
            else:
                kind = 6 if line.section == "experience" else 5
            if best is None or kind > best[0]:
                best = (kind, m, line)
    label = req["name"]
    ask = f"Do you have hands-on experience with {label}? Please give an example."
    if best:
        kind, m, line = best
        word, mark = r.shown[m.start():m.end()].replace("\n", " "), [m.start(), m.end()]
        same = m.group().lower() in label.lower() or label.lower() in m.group().lower()
        says = f"The resume says “{word}”" + ("" if same else f", which counts as {label}")
        end = max(line.end, r.line_at(m.end()).end)
        if kind >= 5 and req["details"] and not any(r.line_at(m.start()).section != "references" for m in find(req["details"], r.text)):
            wanted = " or ".join(d.lstrip("=") for d in req["details"][:3])
            return _check("partly", f"{says}, but it does not mention {wanted}.", line, ask=f"Have you used {wanted} at work? Please give an example.", mark=mark, end=end)
        if kind == 6:
            return _check("yes", f"{says}, in the work history.", line, mark=mark, end=end)
        if kind == 5:
            return _check("yes", f"{says}. It is listed, but there is no work example.", line, .8, f"Where did you use {label} at work?", mark, end)
        if kind == 4:
            return _check("partly", f"{says}, but only at a basic level.", line, ask=ask, mark=mark, end=end)
        if kind == 3:
            return _check("partly", f"The resume says “{word}”. This can mean {label}. Please check.", line, ask=ask, mark=mark, end=end)
        if kind == 2:
            return _check("missing", f"The person wants to learn {label}. The resume shows no experience yet.", line, ask=ask, mark=mark, end=end)
        return _check("no", f"The resume says that the person has no {label} experience.", line, mark=mark, end=end)
    if line := _similar(r, req["terms"], vectors):
        return _check("partly", f"The resume does not say {label}, but this line looks similar. Please check.", line, ask=ask)
    return _check("missing", f"The resume does not mention {label}.", ask=ask)


@lru_cache(500)
def _meaning(text: str) -> np.ndarray:
    return model.embed([text])[0]


def _similar(r: Resume, terms: list[str], vectors, sections=None) -> Line | None:
    """The line that the small model finds closest in meaning, if it is close enough."""
    if vectors is None:
        return None
    starts, matrix = vectors
    scores = matrix @ _meaning(", ".join(t.lstrip("=~") for t in terms if t.isascii()))
    for i in np.argsort(-scores):
        if scores[i] < SIMILAR:
            return None
        line = r.line_at(starts[i])
        if not sections or line.section in sections:
            return line
    return None


def _years(r: Resume, req: dict, vectors) -> dict:
    lo, hi, topic = req["min"], req["max"], req["topic"]
    jobs, subject = r.jobs, ""
    if topic:
        jobs = [j for j in r.jobs if find([t for t in req["terms"] if not t.startswith("~")], j.text)]
        subject = f" in {topic}"
    ask = f"How many years have you worked{subject or ' in total'}?"
    if not r.jobs:
        m = re.search(r"(\d{1,2})\s*\+?\s*(?:years|yrs)\b[^.\n]{0,40}\bexperience", r.text, re.I)
        if not m:
            return _check("missing", "The resume does not give clear work dates.", ask=ask)
        done, line = int(m[1]) * 12, r.line_at(m.start())
        start = f"The person states {m[1]} years. The resume does not give clear work dates."
        return _check("partly", start, line, ask=ask) if done >= lo * 12 else _check("no", start + f" You asked for {lo}+.", line)
    done, total = months(jobs), months(r.jobs)
    text = lambda n: f"{n / 12:.1f}".rstrip("0").rstrip(".") + (" year" if n == 12 else " years")
    job = max(jobs or r.jobs, key=lambda j: j.end - j.start)
    line, end = r.line_at(job.at[0]), job.at[1]
    if topic and not jobs:
        if similar := _similar(r, req["terms"], vectors, ("experience",)):
            return _check("partly", f"No job names {topic}, but this line looks similar. Total work: {text(total)}. Please check.", similar, ask=ask)
        return _check("missing", f"No job in the resume mentions {topic}. Total work: {text(total)}.", ask=ask)
    if done < lo * 12:
        why = f"The work dates add up to {text(done)}{subject}. You asked for {lo} or more."
        if done >= lo * 9 or (topic and total >= lo * 12):
            return _check("partly", why + (f" Total work: {text(total)}." if topic else ""), line, ask=ask, end=end)
        return _check("no", why, line, end=end)
    if hi and done > hi * 12 + 6:
        return _check("partly", f"The work dates add up to {text(done)}{subject}. This is more than the {hi} you asked for.", line, .7,
                      "This role asks for less experience than you have. Why does it interest you?", end=end)
    return _check("yes", f"The work dates add up to {text(done)}{subject}.", line, end=end)


def _education(r: Resume, level: int, subject="") -> dict:
    found = r.education()
    ask = f"What is your highest qualification{' and subject' if subject else ''}? Did you complete it?"
    enough = sorted((f for f in found if f[0] >= level and f[1]), key=lambda f: -f[0])
    if enough:
        if subject:
            terms = [t.lstrip("~") for t in meanings(subject)[1]]
            for f in enough:
                near = r.text[max(0, f[2].start - 80):f[2].end + 80]
                if find(terms, near):
                    return _check("yes", f"Has a {LEVELS[f[0]]} in {subject}.", f[2])
            return _check("partly", f"Has a {LEVELS[enough[0][0]]}, but the subject does not look like {subject}.", enough[0][2], ask=ask)
        return _check("yes", f"Has a {LEVELS[enough[0][0]]}.", enough[0][2])
    if open_ := [f for f in found if f[0] >= level]:
        return _check("partly", f"The {LEVELS[open_[0][0]]} looks unfinished.", open_[0][2], ask="When do you finish your studies?")
    if done := [f for f in found if f[1]]:
        top = max(done, key=lambda f: f[0])
        shown = " ".join(top[2].text.split()).strip(" -•*·")
        return _check("no", f"The highest qualification in the resume is “{shown[:70]}”. You asked for a {LEVELS[level]} or higher.", top[2])
    return _check("missing", "The resume does not state a qualification.", ask=ask)


def _place(r: Resume, allowed: list[str]) -> dict:
    found, moves = r.places()
    ask = "Where do you live now? Can you work at our location?"
    if not found:
        hint = r.phone_place()
        return _check("missing", "The resume does not state where the person lives." + (f" The phone number is from {hint}." if hint else ""), ask=ask)
    inside = [f for f in found if f[0] in allowed]
    names = " and ".join(dict.fromkeys(f[0] for f in found))
    if len(inside) == len(found):
        return _check("yes", f"Lives in {names}.", found[0][1])
    if inside:
        return _check("partly", f"The resume mentions {names}. Please confirm where the person lives.", found[0][1], ask=ask)
    return _check("no", f"Lives in {names}, which is outside your area.{' The person offers to relocate.' if moves else ''}", found[0][1])


def _speaks(r: Resume, language: str) -> dict:
    level, line = r.speaks(language)
    if level == "yes":
        return _check("yes", f"The resume states {language}.", line)
    if level == "weak":
        return _check("partly", f"The resume states only basic {language}.", line, ask=f"Can you hold a work meeting in {language}?")
    return _check("missing", f"The resume does not state how well the person speaks {language}.", ask=f"Can you hold a work meeting in {language}?")


def check(r: Resume, req: dict, vectors) -> dict:
    return {"skill": lambda: _skill(r, req, vectors), "years": lambda: _years(r, req, vectors), "language": lambda: _speaks(r, req["language"]),
            "ask": lambda: _check("missing", "A resume does not answer this. Please ask.", ask=f"This job needs: {req['label']}. Is that all right for you?"),
            "education": lambda: _education(r, req["level"], req["subject"]), "place": lambda: _place(r, req["places"])}[req["kind"]]()


COMPANY_LABELS = {"U1": "Location", "U2": "Resume language", "U3": "Education", "U4": "Spoken and written language"}


def company_check(r: Resume, key: str, rules: dict) -> dict:
    if key == "U1":
        return _place(r, rules["places"])
    if key == "U2":
        lang = r.written_in()
        ok = lang in rules["written_in"]
        return _check("yes" if ok else "no", f"The resume is in {lang}." + ("" if ok else f" You accept {' or '.join(rules['written_in'])}."))
    if key == "U3":
        return _education(r, rules["education"])
    results = [_speaks(r, lang) for lang in rules["speaks"]]
    return min(results, key=lambda c: c["credit"]) if results else _check("yes", "No language is required.")


# ---------- score ----------

def _background(r: Resume, skills: list[dict]) -> tuple[float, list[str]]:
    """0 to 1: half for skills shown at work, a quarter for results with numbers, a quarter for orderly work."""
    work = "\n".join(l.text for l in r.lines if l.section == "experience")
    shown = sum(c["credit"] == 1 for c in skills) / len(skills) if skills else float(bool(r.jobs))
    numbers = len(re.findall(r"\d+(?:\.\d+)?\s*%|[$€£¥]\s?\d|(?:SGD|USD|MYR|RM|HKD|RMB)\s?\d|\b\d+\+?\s+(?:staff|people|clients|customers|suppliers|vendors|orders|sites|projects|employees|accounts)|\d+\s*[万%]", work, re.I))
    order = len(re.findall(r"\bSOPs?\b|procedure|process|document|report|audit|policy|checklist|流程|文档|报告|制度", work, re.I))
    notes = [f"{sum(c['credit'] == 1 for c in skills)} of {len(skills)} skills shown in real work" if skills else "",
             f"{numbers} result{'s' if numbers != 1 else ''} with numbers", "Describes orderly, documented work" if order else "Does not describe process or documentation work"]
    return .5 * shown + .25 * min(numbers / 3, 1) + .25 * min(order / 2, 1), [n for n in notes if n]


def _flags(r: Resume) -> list[str]:
    jobs, out, last = sorted(r.jobs, key=lambda j: j.start), [], 0
    for j in sorted(r.jobs + r.breaks, key=lambda j: j.start):
        if last and j.start - last > 12:
            out.append(f"There is a gap of about {j.start - last} months between jobs, up to {(j.start - 1) // 12}.")
        last = max(last, j.end)
    run = longest = 0
    for j in jobs:
        run = run + 1 if j.end - j.start < 12 and not j.contract else 0
        longest = max(longest, run)
    if longest >= 3:
        out.append(f"{longest} jobs in a row lasted less than one year.")
    return out


# Signs that a person learns new work: the words of the person, a finished course, a training job.
_LEARNS = re.compile(r"\b(?:fast|quick) learner\b|\b(?:keen|eager|willing|motivated) to learn\b|\bself[- ](?:taught|study|learning)\b"
                     r"|\b(?:completed|finished|attended|passed)\b[^.;\n]{0,60}\b(?:course|workshop|training|bootcamp|certificat\w+)\b"
                     r"|\b(?:internship|trainee|apprentice\w*)\b|学习能力强|自学|培训证书|实习", re.I)


def _can_learn(r: Resume, must: list[dict], company: list[dict]) -> Line | None:
    """The line that shows it. Never when a company rule fails, when the resume says "no experience", or when nothing of the job is there."""
    if any(c["status"] == "no" for c in company) or any(c["status"] == "no" and c["kind"] != "years" for c in must) or not any(c["credit"] > 0 for c in must):
        return None
    m = _LEARNS.search(r.text)
    return r.line_at(m.start()) if m else None


def lines_for_model(r: Resume) -> list[int]:
    return [l.start for l in r.lines if l.section in ("experience", "skills", "summary", "other") and len(l.text) > 20 and l.text.isascii()][:150]


def screen(r: Resume, criteria: list[dict], company: dict, off: list[str], confirmed: dict, vectors=None, trainable=False) -> dict:
    """criteria: [{group: must|nice, text}]. confirmed: {key: bool}, the answers HR recorded by hand.
    trainable: a person who misses something, but shows that they learn, is "maybe" and not "few" or "no"."""
    checks = []
    for key in ("U1", "U2", "U3", "U4"):
        if key not in off:
            checks.append({"id": key, "key": key, "group": "company", "kind": "company", "label": " and ".join(company["speaks"]) if key == "U4" else COMPANY_LABELS[key], **company_check(r, key, company)})
    for n, c in enumerate(criteria, 1):
        req = understand(c["text"])
        checks.append({"id": f"R{n}", "key": c["text"], "group": c["group"], "kind": req["kind"], "label": req["label"], **check(r, req, vectors)})
    for c in checks:
        if c["start"] is not None:
            c["quote"] = re.sub(r"\n+", " · ", r.text[c["start"]:c["end"]]).strip(" •-*·")
        c["confirmed"] = confirmed.get(c["key"])
        if c["confirmed"] is not None:
            c.update(status="yes" if c["confirmed"] else "no", credit=float(c["confirmed"]), ask="",
                     why=f"A person says: {'yes' if c['confirmed'] else 'no'}. Before that: {c['why']}")

    by = lambda g: [c for c in checks if c["group"] == g]
    # a need that only a call can answer gives a question, and never changes the result
    must, nice, comp = [c for c in by("must") if c["kind"] != "ask"], [c for c in by("nice") if c["kind"] != "ask"], by("company")
    background, notes = _background(r, [c for c in must + nice if c["kind"] == "skill"])
    average = lambda cs: sum(c["credit"] for c in cs) / len(cs)
    parts = [(MUST, average(must))] if must else []
    parts += [(NICE, average(nice))] if nice else []
    parts.append((BACKGROUND, background))
    score = round(100 * sum(w * v for w, v in parts) / sum(w for w, _ in parts)) if must or nice else None

    failed = [c for c in comp if c["status"] == "no"]
    failed_must = [c for c in must if c["status"] == "no"]
    unsure = [c for c in comp + must if c["status"] in ("partly", "missing")]
    unknown = [c for c in must if c["status"] == "missing"]
    # A resume in good English proves written English. The question about spoken English stays, but it does not hold the person back.
    open_points = [c for c in unsure if not (c["id"] == "U4" and c["status"] == "missing" and r.written_in() == "English")]
    if failed or failed_must:
        tier = "no"  # the resume shows that a rule or a must-have is not met
    elif len(must) >= 2 and (len(unknown) >= 2 and len(unknown) * 2 > len(must) or not any(c["status"] == "yes" for c in must)):
        tier = "few"  # more than half of the must-haves are not in the resume, or none is clearly met: nothing is proved against the person
    elif must and not open_points or not must and score is not None and score >= GOOD and not open_points:
        tier = "good"
    elif not must and score is not None and score < MAYBE:
        tier = "few"
    else:
        tier = "maybe"  # information is missing: ask, do not reject. The points only give the order.
    learns = _can_learn(r, must, comp) if trainable and tier in ("no", "few") else None

    met = sum(c["status"] == "yes" for c in must)
    names = lambda cs: ", ".join(c["label"] for c in cs)
    count = f"Meets {'all' if met == len(must) else met} of {len(must)} must-haves" if met != len(must) else f"Meets all {met} must-haves" if met > 1 else "Meets the must-have"
    if failed:
        verdict = f"Company rule not met. {failed[0]['why']}"
    elif failed_must:
        verdict = f"Must-have not met: {names(failed_must)}. {failed_must[0]['why']}"
    elif score is None:
        verdict = "Add at least one requirement to get a result."
    elif tier == "good":
        verdict = count + "." + (f" Also has {names([c for c in nice if c['status'] == 'yes'])}." if any(c["status"] == "yes" for c in nice) else "") + (f" Ask about: {names(unsure)}." if unsure else "")
    elif tier == "few":
        verdict = (count + ". " if must else "") + f"Not clear: {names([c for c in must + nice if c['status'] in ('missing', 'partly')]) or 'enough proof'}."
    elif unsure:
        verdict = (count + ". " if must else "") + f"Ask about: {names(unsure)}."
    else:
        gone = names([c for c in nice if c["status"] != "yes"])
        verdict = (count + ". " if must else "") + (f"Not found: {gone}." if gone else "The work history gives little proof.")
    if learns:
        tier, verdict = "maybe", f"Can learn the job. {verdict}"
    return {"tier": tier, "trainable": r.shown[learns.start:learns.end].strip(" •-*·") if learns else "", "score": score, "verdict": verdict, "checks": checks, "notes": notes, "flags": _flags(r),
            "breakdown": [{"label": l, "points": round(100 * w * v / sum(x for x, _ in parts)), "of": round(100 * w / sum(x for x, _ in parts))}
                          for l, (w, v) in zip((["Must-haves"] if must else []) + (["Nice-to-haves"] if nice else []) + ["Work background"], parts)] if score is not None else []}


def stand_out(people: list[dict]) -> None:
    """Say how each good or possible match differs from the rest of this batch."""
    for p in people:
        p["stands_out"] = ""
        if p["tier"] in ("no", "few") or len(people) < 2:
            continue
        rare = []
        for c in p["checks"]:
            if c["group"] != "company" and c["status"] == "yes":
                others = sum(any(o["key"] == c["key"] and o["status"] == "yes" for o in q["checks"]) for q in people if q is not p)
                rare.append((others, c["label"]))
        if rare and min(rare)[0] < (len(people) - 1) / 2:
            others, label = min(rare)
            p["stands_out"] = f"{label}: {'nobody else' if not others else f'only {others} other' + ('s' if others > 1 else '')} in this list of {len(people)} {'show' if others > 1 else 'shows'} this."


# ---------- job description -> suggested requirements ----------

_NICE_CUE = re.compile(r"nice[- ]to[- ]have|preferred|preferabl|advantage|a plus|bonus|desirable|good to have|added advantage|an advantage|welcomed|bonus points|优先|加分", re.I)
_HEAD_WORDS = re.compile(r"\b(?:qualifications?|requirements?|skills?|experiences?|attributes?|criteria|competenc(?:y|ies)|the|and|but|not|would|will|are|is|be|if|you|have|has|know|points|following|other|additional|required|essential)\b", re.I)
_REQ_HEAD = re.compile(r"^\W*(?:job )?(?:requirements?|qualifications?|must[- ]haves?|what (?:we|you)[^.]{0,30}(?:need|look|bring|have).*|who you are|the person|the candidate|you (?:have|are|bring)|your profile|(?:desired )?skills.*|(?:job |person )specifications?|education|experience|other(?: requirements)?|我们希望你|(?:任职|岗位|职位)(?:要求|资格))\W*$", re.I)
_OTHER_HEAD = re.compile(r"^\W*(?:(?:key |main |job )?(?:roles? (?:and|&) )?(?:responsibilit.*|duties.*)|what you(?:.ll| will) do|you will|the role|the job|the opportunity|(?:job )?purpose|about .*|(?:additional|company|employer) (?:information|description|questions?|profile)|pay|location|job type|who we are|why join.*|benefits.*|perks.*|what we offer.*|(?:岗位|工作)?职责|(?:职位|岗位|工作)(?:描述|内容)|公司简介|福利.*)\W*$", re.I)
# Words that stand over a job text, but do not name the job.
_NO_TITLE = re.compile(r"^\W*(?:full |the )?(?:job|role|position|work)?\s*(?:descriptions?|details?|summary|overview|information|purpose|advert\w*|posting|title)\W*$|^\W*(?:about\b.*|we are hiring.*|now hiring.*|urgent.*|apply now.*|company\b.*|location\b.*|salary\b.*|职位描述|岗位描述|工作内容)$", re.I)
_VAGUE = {"Administration", "Strategy", "Stakeholder management", "Finance", "Testing", "Maintenance", "Training", "Legal", "Events"}


def _named(text: str) -> list[tuple[int, int, str]]:
    """The needs that a text names, with their places. The longest and most exact words win: "B2B sales" is not also "Sales"."""
    found = []
    for name, terms in [*NARROW.items(), *words_in_use.get().items()]:
        for m in find([name, *[t for t in terms if t[0] != "~"]], text):
            found.append((m.start(), m.end(), m.group().lower() == name.lower(), name))
    keep = [f for f in found if not any((o[0] <= f[0] and o[1] >= f[1] and (o[1] - o[0] > f[1] - f[0] or o[2] > f[2])) for o in found if o[3] != f[3])]
    return [(start, end, name) for start, end, _, name in sorted(keep) if name not in _VAGUE]


def _needs(text: str) -> list[str]:
    """The needs of one line. "CCNA or CCNP" is one need: either one is enough. "Excel and SAP" are two."""
    text = re.sub(r"(?i),?\s+or\s+(?:an?\s+)?(?:equivalent|similar|related|relevant|comparable|other|any)\b.*$", "", text)
    whole, word = core(text.strip(" .;:-•"))[0], r"[\w+#./&-]+(?: [\w+#./&-]+){0,2}"
    if re.fullmatch(rf"{word} or {word}", whole) and any(concept(p) for p in whole.split(" or ")):
        return [whole]  # "SAP or Oracle": also when the app knows only one of them
    groups, end = [], 0
    for start, stop, name in _named(text):
        if groups and re.fullmatch(r"\s*(?:,?\s*or|/|或" + ("|," if ", or " in text else "") + r")\s*(?:an?\s+|other\s+)?", text[end:start], re.I):
            groups[-1] += [name] if name not in groups[-1] else []
        elif all(name not in g for g in groups):
            groups.append([name])
        end = max(end, stop)
    return [" or ".join(g) for g in groups]


def _topic(clause: str) -> tuple[str, list[str]]:
    """What the years are about: "procurement or order management" is one topic. Other needs in the clause follow alone."""
    named = _named(clause)
    if not named:
        return "", []
    first, end = [named[0][2]], named[0][1]
    for start, stop, name in named[1:]:
        if re.fullmatch(r"\s*(?:or|and|/|或|,(?:\s*or)?)\s*" if ", or " in clause else r"\s*(?:or|and|/|或)\s*", clause[end:start]):
            first.append(name)
        elif start > end:
            break
        end = max(end, stop)
    first = list(dict.fromkeys(first))
    return " or ".join(first), [n for n in dict.fromkeys(name for *_, name in named) if n not in first]


_TITLE_LABEL = re.compile(r"(?:job title|position|role|职位|岗位|职位名称|岗位名称)\s*[:：]\s*(?=\S)", re.I)
# "We are looking for an experienced Procurement Manager to join us"
_WANTED = re.compile(r"(?i:looking for|seeking|hiring|need|require)\s+(?:an?|our next)\s+(?:[a-z][\w-]*\s+){0,4}((?:[A-Z][\w&/-]*)(?:\s+(?:[A-Z][\w&/-]*|and|of|&|\([^)]{2,40}\)))*)")
# A sentence about the daily work, the offer or the letter: not a need.
_NOT_A_NEED = re.compile(r"\W*(?:you will|the (?:successful )?candidate will|we offer|we are|we're|we provide|please|.*\b(?:welcome|encouraged) to apply|by submitting|job title|department|reports? to|location|salary)\b", re.I)
# Each part counts alone: "Good English. Mandarin is a plus" holds a must-have and a nice-to-have.
_PARTS = re.compile(r"(?<=[a-z)\]])\.\s+(?=[A-Z])|(?<=[。；])|[,，]\s*(?=[^,，]*(?:优先|加分)|(?:[^,，]*\bwelcomed|preferably)\b)|;\s*(?=[^;]*\b(?:plus|advantage|preferred|bonus)\b)", re.I)
_BULLET = re.compile(r"^(?:[-•●▪·*–]\s*|\d{1,2}(?:[.)．]\s+|、\s*))")


# "Example Networks — Optical Network Engineer (Malaysia)": this part names the job
_JOB_WORD = re.compile(r"engineer|executive|manager|officer|assistant|analyst|technician|specialist|director|\blead\b|consultant|coordinator|developer|administrator|accountant|buyer|"
                       r"planner|supervisor|representative|designer|architect|clerk|recruiter|head of|president|工程师|经理|专员|主管|助理|总监|会计", re.I)
_PLACE_LABEL = re.compile(r"\W*(?:work(?:ing)? |job )?(?:location|place(?: of work)?|based in|工作地点|地点)\s*[:：]?\s*(.+)", re.I)
_PLACE_IN_TEXT = re.compile(r"\b(?:team|office|based|role|position) in ([A-Z][\w ]{2,20})")
IDEAS = json.loads((Path(__file__).parent / "ideas.json").read_text("utf-8"))


def places_in(text: str) -> list[str]:
    return [p for p, names in PLACES.items() if find([p, *names], text)]


def _workplace(lines: list[str], text: str) -> str:
    """Where the job is. More than one place in the same line: "Regional". Not clear: nothing."""
    for part in [*(m[1] for l in lines[:15] if (m := _PLACE_LABEL.match(l))), *lines[:3], *(m[1] for m in _PLACE_IN_TEXT.finditer(text))]:
        if found := places_in(part):
            return found[0] if len(found) == 1 else "Regional"
    return ""


def _kind_of_job(title: str) -> dict:
    return next((k for k in IDEAS if re.search(k["when"], title, re.I)), {"department": "", "must": [], "nice": []})


def ideas(title: str, criteria: list[dict]) -> dict:
    """Needs that are usual for this kind of job, and that the job does not have yet."""
    known = [understand(c["text"]) for c in criteria]
    have = {k["label"] for k in known} | {part for k in known for part in (k.get("name") or k.get("topic") or "").split(" or ")}
    kinds = {k["kind"] for k in known} & {"years", "education"}  # one line about years is enough

    def fresh(phrases: list[str]) -> list[str]:
        out = []
        for p in phrases:
            u = understand(p)
            if u["kind"] not in kinds and not have & {u["label"], *(u.get("name") or u.get("topic") or u["label"]).split(" or ")}:
                out.append(p)
        return out
    kind = _kind_of_job(title)
    return {"must": fresh(kind["must"]), "nice": fresh(kind["nice"])}


def suggest(text: str) -> dict:
    """Read a job description, or one short line such as 'Buyer, Singapore, 2 to 5 years, must have Excel'."""
    text = simplify(text.strip())
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    named = next((l for l in lines[:8] if _TITLE_LABEL.match(l)), None)
    wanted = _WANTED.search(text)
    first = named or next((l for l in takewhile(lambda l: not _REQ_HEAD.match(l), lines[:8]) if len(l) <= 90 and not _BULLET.match(l) and not l.endswith((".", "。", ":", "：")) and len(l.split()) <= 12 and not _NO_TITLE.match(l) and not _OTHER_HEAD.match(l)), None)
    short = len(lines) == 1 and len(text) <= 160
    if short:
        first = lines[0]
    parts = re.split(r",|\s[|–—-]\s", first) if first and not named else []
    title = (_TITLE_LABEL.sub("", first).strip()[:80] if named else next((p for p in parts if _JOB_WORD.search(p)), parts[0]).strip()[:80] if parts and (short or len(lines) > 1) else wanted[1] if wanted else "New job")
    if named and (tail := re.match(r"(.+),\s*([^,]+)$", title)) and any(find([k, *v], tail[2]) for k, v in PLACES.items()):
        title = tail[1]  # "Sales Executive, Singapore"
    if (tail := re.match(r"(.+?)\s*[(（]([^)）]+)[)）]$", title)) and places_in(tail[2]):
        title = tail[1]  # "Optical Network Engineer (Malaysia)"
    team = re.search(r"(?im)^\W*(?:department|team|部门)\s*[:：]\s*(.{2,60})$", text)
    about = {"title": title, "place": _workplace(lines, text), "department": team[1].strip() if team else _kind_of_job(title)["department"]}
    out: list[dict] = []

    def add(group, phrase):
        label = understand(phrase)["label"]
        if all(understand(c["text"])["label"] != label for c in out):
            out.append({"group": group, "text": phrase})

    if short:
        group = "must"
        for part in re.split(r"\s*[,;]\s*", lines[0])[1:]:
            if re.search(r"(?i)nice[- ]to[- ]have|preferred|bonus", part):
                group = "nice"
            elif re.search(r"(?i)must[- ]have", part):
                group = "must"
            part = re.sub(r"(?i)(?:must|nice)[- ](?:to[- ])?haves?\s*:?|preferred|bonus", "", part).strip()
            if not part or re.fullmatch(r"(?i)top \d+", part) or any(find([p, *n], part) for p, n in PLACES.items()):
                continue
            for phrase in split_requirements(part):
                add(group, phrase)
        return {**about, "criteria": out, "unused": []}

    bare = lambda line: re.sub(r"\s*[(（][^)）]*[)）]\s*(?=[:：]?\s*$)", "", line)  # "Requirements (Must-Haves):" is a heading too
    has_req = any(_REQ_HEAD.match(bare(l)) for l in lines)
    section = None if has_req else "must"
    unused = []
    for line in [p.strip() for l in (lines[1:] if first == lines[0] else lines) for p in _PARTS.split(_BULLET.sub("", l)) if p.strip()]:
        if _NICE_CUE.search(line) and not re.search(r"\w{3,}", _HEAD_WORDS.sub(" ", _NICE_CUE.sub(" ", line))):  # a heading: "Preferred qualifications"
            section = "nice"
            continue
        elif _REQ_HEAD.match(bare(line)):
            section = "must"
            continue
        elif _OTHER_HEAD.match(bare(line)):
            section = None
            continue
        if not section or line == first or _NOT_A_NEED.match(line):
            continue
        group, before = "nice" if _NICE_CUE.search(line) else section, len(out)
        rest = line
        if m := re.search(r"(?:\d+\s*(?:-|–|to|至)\s*)?\d+\s*\+?\s*(?:years?|yrs?|年)", line, re.I):
            listed = re.match(r"[^.;；。]*?, or [^,.;]+", line[m.end():])  # "in Sales Ops, Order Administration, or Business Operations"
            clause = listed[0] if listed else re.split(r"[,;，；]", line[m.end():])[0]
            topic, more = _topic(clause)
            if not topic and (named_there := re.match(r"(?i)\s*(?:of )?(?:\w+ )?(?:experience )?in (?:an? |the )?(?!.*(?:relat|relevant|similar|field))([\w /&-]{3,30})$", clause)):
                topic = core(named_there[1])[0]
            add("nice" if group == "nice" and not has_req else group if not re.search(r"(?i)prefer\w* in\b", line) else section, understand(m.group())["label"].replace(" of work", "") + (f" in {topic}" if topic else ""))
            if more:
                add(group, " or ".join(more[:3]))
            rest = line[:m.start()] + " " + line[m.end() + len(clause):] + (" " + clause if not topic else "")
        for level, rx in ((3, r"\bdegree\b|\bbachelor|本科"), (2, r"\bdiploma\b|大专")):
            if re.search(rx, line, re.I):
                subject = re.search(r"(?i)\b(?:diploma|degree|bachelor'?s?)\b[^.;]*?\s(?:in|of)\s+(?!science\b|arts\b)([^.;()]+)", line)
                subject = re.split(r"(?i),?\s+(?:or|and)\s+(?:any |an? )?(?:equivalent|related|similar|relevant|at least|minimum|above|higher|other)\b.*|,?\s+(?:with|and)\s+(?:at least|min)?\s*\d.*|\s+(?:is|preferred|required)\b.*", subject[1])[0].strip(" ,") if subject else ""
                add(group, ("Diploma" if re.search(r"\bdiploma\b|大专", line, re.I) else "Degree") + (f" in {subject}" if subject and len(subject) < 90 else ""))
                rest = "，".join(x for x in re.split("[，,]", line) if not re.search("学历|专业|本科|大专|\\d", x)) if re.search("[\u4e00-\u9fff]", line) else ""  # the rest of an English line lists study subjects
                break
        for lang, names in LANGUAGES.items():
            if find([lang, *names], rest):
                add(group, lang)
        for name in _needs(rest):
            add(group, name)
        if len(out) == before and _ASK.search(rest) and len(rest) < 120:
            add(group, rest.strip(" -•*·●▪").rstrip("."))
        elif len(out) == before and has_req and len(line) > 3 and not any(understand(c["text"])["label"].lower() in line.lower() for c in out):
            unused.append(line.strip(" -•*·●▪"))
    # "5 years in B2B sales" already asks for B2B sales: do not count it two times
    topics = {understand(c["text"]).get("topic") for c in out} - {None, ""}
    out = [c for c in out if understand(c["text"])["label"] not in topics and not (c["text"] == "Sales" and "B2B sales" in topics)]
    must, nice = [c for c in out if c["group"] == "must"], [c for c in out if c["group"] == "nice"]
    return {**about, "criteria": must[:9] + nice[:9], "unused": unused[:12]}

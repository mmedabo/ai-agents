"""Read the facts that a resume states. Every fact keeps the place in the text that proves it.

Age, gender, race, religion, marital status, nationality and photos are never read.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path

# Traditional to simplified Chinese, one character for one, so that each place in the text stays the same.
_SIMPLE = str.maketrans(*(Path(__file__).parent / "chinese.txt").read_text("utf-8").split())
simplify = lambda text: text.translate(_SIMPLE)

HEADINGS = {
    "top": r"contacts?(?: me| details| info(?:rmation)?)?|personal (?:details|particulars|info(?:rmation)?|data)|联系方式|个人信息|基本信息",
    "experience": r"(?:work(?:ing)?|professional|employment|career|relevant|job)?\s*(?:experiences?|history)|employment|career history|工作经[历验]|工作经历|职业经历|实习经历|pengalaman(?: kerja| pekerjaan)?",
    "education": r"educations?(?:al)?(?: background| history| and (?:training|certifications?))?|academic (?:background|qualifications?|history)|qualifications?|教育背景|教育经历|学历|pendidikan",
    "skills": r"(?:key |core |top |technical |professional |other |it |computer )?(?:skills?|competenc(?:y|ies)|expertise)(?: (?:and|&) \w+)?|tools|专业技能|技能|技能特长|kemahiran|keahlian",
    "languages": r"languages?(?: skills?| proficiency)?|语言能力|语言|bahasa",
    "summary": r"(?:professional |career |executive |personal )?(?:summary|profile|objective|statement)|about me|自我评价|个人简介|求职意向",
    "other": r"(?:professional )?certifications?|certificates|awards?|achievements|projects?|volunteer(?:ing)?|interests|hobbies|activities|证书|获奖|兴趣爱好",
    "references": r"references?|referees?|推荐人",
}
_HEADING = {k: re.compile(rf"^(?:{v})\s*(?:[:：]\s*(?P<rest>.*))?$", re.I) for k, v in HEADINGS.items()}

MONTHS = {m: i % 12 + 1 for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
_M = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_D = rf"(?:{_M},?\s*['’]?(?:19|20)?\d\d|\d{{1,2}}[/.](?:19|20)\d\d|(?:19|20)\d\d[/.年-]\s?\d{{1,2}}月?|(?:19|20)\d\d年?|(?:0?[1-9]|1[0-2])/\d\d(?!\d))"
_NOW = r"(?:present|current|now|today|ongoing|to date|date|至今|现在|目前)"
RANGE = re.compile(rf"(?<![\d/])({_D})\s*(?:-|–|—|~|to|until|till|至|到)*\s*(?:-|–|—|~|to|until|till|至|到|(?={_NOW}))\s*({_D}|{_NOW})(?![\d/])", re.I)

PLACES = {
    "Singapore": ["=SG", "新加坡", "ang mo kio", "bedok", "bishan", "bukit batok", "bukit merah", "bukit panjang", "bukit timah", "choa chu kang", "clementi", "geylang", "hougang", "jurong", "pasir ris", "punggol", "sembawang", "sengkang", "serangoon", "tampines", "toa payoh", "woodlands", "yishun"],
    "Malaysia": ["kuala lumpur", "=KL", "selangor", "petaling jaya", "cyberjaya", "penang", "johor", "melaka", "sabah", "sarawak", "shah alam", "subang jaya", "klang", "kajang", "puchong", "cheras", "putrajaya", "seremban", "negeri sembilan", "ipoh", "perak", "kedah", "alor setar", "perlis", "kelantan", "kota bharu", "terengganu", "pahang", "kuantan", "malacca", "george town", "butterworth", "iskandar puteri", "kulai", "kota kinabalu", "kuching", "miri", "labuan", "=JB", "马来西亚", "吉隆坡"],
    "Indonesia": ["jakarta", "surabaya", "bandung", "batam", "bali", "tangerang", "bekasi", "medan", "yogyakarta", "semarang", "印度尼西亚"],
    "Thailand": ["bangkok", "chiang mai", "phuket", "泰国"],
    "Vietnam": ["viet nam", "ho chi minh", "hanoi", "da nang", "hai phong", "binh duong", "saigon", "越南"],
    "Philippines": ["manila", "quezon city", "makati", "cebu", "davao", "taguig", "pasig", "laguna", "cavite", "菲律宾"],
    "Brunei": ["bandar seri begawan", "文莱"],
    "Cambodia": ["phnom penh", "柬埔寨"],
    "Laos": ["vientiane", "老挝"],
    "Myanmar": ["yangon", "mandalay", "缅甸"],
    "Timor-Leste": ["east timor", "dili"],
    "China": ["beijing", "shanghai", "shenzhen", "guangzhou", "chengdu", "hangzhou", "nanjing", "wuhan", "suzhou", "xi'an", "tianjin", "chongqing", "guangdong", "fujian", "xiamen", "jiangsu", "zhejiang", "sichuan", "shandong", "qingdao", "dongguan", "foshan", "zhuhai", "hefei", "changsha", "zhengzhou", "广东", "福建", "厦门", "江苏", "浙江", "四川", "山东", "青岛", "东莞", "佛山", "珠海", "合肥", "长沙", "郑州", "中国", "北京", "上海", "深圳", "广州", "成都", "杭州", "南京", "武汉", "苏州", "西安", "天津", "重庆"],
    "Hong Kong": ["kowloon", "=HK", "=HKSAR", "=N.T.", "new territories", "shatin", "sha tin", "tsuen wan", "kwun tong", "tuen mun", "yuen long", "tseung kwan o", "tai po", "mong kok", "wan chai", "quarry bay", "causeway bay", "香港", "九龙", "新界"],
    "Macau": ["macao", "澳门"],
    "Taiwan": ["taipei", "kaohsiung", "taichung", "台湾", "台北"],
    "India": ["mumbai", "delhi", "bangalore", "bengaluru", "chennai", "hyderabad", "pune", "kolkata", "kerala"],
    "Pakistan": ["karachi", "lahore", "islamabad"], "Bangladesh": ["dhaka"], "Sri Lanka": ["colombo"], "Nepal": ["kathmandu"],
    "Japan": ["tokyo", "osaka"], "South Korea": ["seoul"], "Australia": ["sydney", "melbourne", "brisbane", "perth"],
    "New Zealand": ["auckland"], "United Kingdom": ["london", "manchester", "=UK"], "Ireland": ["dublin"],
    "United States": ["new york", "california", "texas", "=USA"], "Canada": ["toronto", "vancouver"],
    "United Arab Emirates": ["dubai", "abu dhabi", "=UAE"], "Saudi Arabia": ["riyadh"], "Qatar": ["doha"],
    "Nigeria": ["lagos"], "Kenya": ["nairobi"], "South Africa": ["johannesburg", "cape town"], "Egypt": ["cairo"],
    "Germany": ["berlin", "munich"], "France": ["paris"], "Spain": ["madrid"], "Netherlands": ["amsterdam"], "Brazil": ["sao paulo"],
}
_SG_POSTCODE = re.compile(r"(?:\bS\s?\(?\s?|\bSingapore\s*\(?)\d{6}\)?")
PHONE = {"65": "Singapore", "60": "Malaysia", "62": "Indonesia", "66": "Thailand", "84": "Vietnam", "63": "Philippines",
         "86": "China", "852": "Hong Kong", "853": "Macau", "886": "Taiwan", "91": "India", "92": "Pakistan", "880": "Bangladesh"}

LANGUAGES = {
    "English": ["英语", "英文"],
    "Mandarin": ["chinese", "putonghua", "普通话", "中文", "国语", "汉语", "华语"],
    "Cantonese": ["粤语", "广东话"], "Malay": ["bahasa melayu", "bahasa malaysia", "马来语"],
    "Indonesian": ["bahasa indonesia"], "Thai": ["泰语"], "Vietnamese": ["越南语"], "Tagalog": ["filipino"],
    "Tamil": [], "Hindi": [], "Japanese": ["日语"], "Korean": ["韩语"], "French": [], "German": [], "Spanish": [],
}
LANGUAGE_CUE = re.compile(r"fluen|native|spoken|written|proficien|lingual|speak|mother tongue|languages?\b|toefl|ielts|cet-?[46]|流利|母语|精通|熟练|语言|口语|读写", re.I)
WEAK_LEVEL = re.compile(r"\b(basic|beginner|elementary|conversational|limited|simple|learning)\b|基础|一般|入门", re.I)
_BREAK = re.compile(r"\b(?:career break|maternity|paternity|parental leave|sabbatical|care ?giv\w+|(?:care|caring) (?:of|for) (?:my |our )?(?:child\w*|famil\w+|parents?|mother|father)|home ?maker|gap year|personal leave)\b", re.I)
_FIRM = re.compile(r"\b(?:corp|inc|ltd|co|bhd|llc|limited)\.\s*$", re.I)  # this full stop ends a company name, not a sentence
PRIVATE = re.compile(r"nationality|\brace\b|ethnic|citizen|religion|marital|gender|\bsex\b|date of birth|place of birth|birthplace|国籍|民族|籍贯|性别|出生", re.I)

LEVELS = ["", "secondary school", "diploma", "degree", "master's degree", "PhD"]
_EDU = [
    (1, r"high school diploma|secondary school|high school|\bSPM\b|\bSTPM\b|(?-i:\b(?:GCE|[AON][- ]?Levels?))\b|\bnitec\b|高中|中专"),
    (5, r"\bph\.?\s?d\b|doctor(?:ate)? (?:of|in)|doctoral|博士"),
    (4, r"\bmaster(?:'s|s)?(?: degree)? (?:of|in)\b|\bmaster'?s degree|\bMBA\b|\bM\.?Sc\b|\bM\.?Eng\b|\bM\.?Com\b|(?-i:\bM\.A\.)|硕士"),
    (3, r"\bbachelor|\bB\.?Sc\b|\bB\.?Eng\b|\bBBA\b|\bB\.?Com\b|\bB\.?Acc\b|(?-i:\bB\.A\.|\bBA\b)|\bLLB\b|\bdegree (?:in|of)\b|\bhonou?rs\b|university degree|学士|本科|学位"
        r"|\bB\.\s?[SEA]\b\.?|\bB\.?\s?Tech\b|(?-i:\bB[ES]\b)(?= (?:in )?[A-Z(])|\bBAcc\b|\bbachelors\b|\bsarjana\b|\bijazah\b|engineer's degree"
        r"|\bFCCA\b|\b(?:ACCA|CIMA|ICAEW|HKICPA|CPA)\b(?=.{0,60}(?:affiliate|member|fellow|graduate|qualified|completed all))"),
    (2, r"\bdiploma\b|\bassociate(?:'s)? degree\b|大专|专科|高职"),
]
_UNFINISHED = re.compile(r"expected|pursuing|in progress|incomplete|not completed?|withdr[ae]w|dropped out|ongoing|present|current|在读|肄业", re.I)
_STOP = {
    "English": "the and of to in for with on as by from at an is".split(),
    "Malay or Indonesian": "dan yang untuk dengan di dari pada sebagai kepada bagi dalam".split(),
    "French": "et de la le les des du pour dans une avec".split(),
    "Spanish": "y de la el los las del para con una en".split(),
    "German": "und der die das mit für von zu im bei".split(),
    "Tagalog": "ng sa ang mga at para na".split(),
}


def term_regex(term: str) -> str:
    """'=Word' is case-sensitive. Short capitals such as GL are always case-sensitive."""
    term = simplify(term)
    exact = term.startswith("=") or (term.isupper() and term.isascii() and len(term) <= 4)
    term = term.lstrip("=~").strip()
    if not term.isascii():
        return re.escape(term)
    body = r"[\s\-]+".join(re.escape(p) for p in re.split(r"[\s\-]+", term))
    if term[-1:].isalpha() and not exact:
        body += "s?"
    tail = r"(?!\s+(?:in|at)\b)" if term == "Excel" else ""
    return rf"(?<![A-Za-z0-9]){body if exact else f'(?i:{body})'}(?![A-Za-z0-9]){tail}"


@lru_cache(4096)
def _pattern(terms: tuple[str, ...]) -> re.Pattern:
    return re.compile("|".join(term_regex(t) for t in terms))


def find(terms: list[str], text: str) -> list[re.Match]:
    return list(_pattern(tuple(terms)).finditer(text)) if terms else []


@dataclass
class Line:
    start: int
    end: int
    text: str
    section: str
    heading: bool = False


@dataclass
class Job:
    start: int  # month number: year * 12 + month
    end: int
    text: str
    at: tuple[int, int]
    contract: bool


@dataclass
class Resume:
    text: str
    filename: str = ""
    lines: list[Line] = field(default_factory=list)
    breaks: list[Job] = field(default_factory=list)  # time that the person explains: not a job, and no gap

    def __post_init__(self):
        self.shown = self.text  # as the person wrote it; self.text is for matching only
        self.text = simplify(self.text)
        section, at = "top", 0
        for raw in self.text.split("\n"):
            plain = raw.strip(" -–—•*|:：#_=")
            only = None
            for name, rx in _HEADING.items():
                m = rx.match(raw.strip(" -–—•*|#_=")) if len(plain) < 200 else None
                if m and (m["rest"] or len(plain) < 45):
                    section, only = name, name
                    break
            self.lines.append(Line(at, at + len(raw), raw, only or section, only is not None and not m["rest"]))
            at += len(raw) + 1
        self.linkedin = self._linkedin()
        for line in self.linkedin:
            line.section = "top"
        self.jobs = self._jobs()

    def _linkedin(self) -> list[Line]:
        """The export of LinkedIn starts with contact, skills and languages. The name, the headline and the place follow, before the summary."""
        first = [l.text.strip().lower() for l in self.lines if l.text.strip()][:8]
        if not first or first[0] != "contact" or not any("linkedin.com/in/" in t for t in first):
            return []
        stop = next((i for i, l in enumerate(self.lines) if re.fullmatch(r"\W*(?:summary|experience)\W*", l.text, re.I)), 0)
        block = []
        for line in reversed(self.lines[:stop]):
            if line.text.strip():
                block.insert(0, line)
            elif block:
                break
        return block if 1 < len(block) <= 6 else []

    # ---- places in the text ----
    def line_at(self, pos: int) -> Line:
        return next(l for l in self.lines if l.start <= pos <= l.end)

    def has(self, section: str) -> bool:
        return any(l.section == section for l in self.lines)

    @property
    def name(self) -> str:
        name = self._name()
        at = self.text.find(name)
        return self.shown[at:at + len(name)] if at >= 0 else name

    def _name(self) -> str:
        if self.linkedin:
            return self.linkedin[0].text.strip()
        for line in [l.text.strip() for l in self.lines if l.text.strip()][:5]:
            line = re.sub(r"^(?:full )?name\s*[:：]\s*|^姓名\s*[:：]\s*", "", line, flags=re.I)
            line = re.sub(r"^(?:resume|cv|curriculum vitae)\s*(?:of|[-–:])\s*", "", re.split(r"\s*[|,(（]\s*", line)[0].strip(), flags=re.I)
            plain = re.sub(r"\b(?:a/l|a/p|s/o|d/o)\b|\s@\s", " ", line, flags=re.I)  # normal parts of names in Malaysia and Singapore
            if re.search(r"[\d@:/]|resume|curriculum|\bcv\b|简历|\bapplication\b", plain, re.I) or any(r.match(line) for r in _HEADING.values()):
                continue
            words = line.split()
            sentence = len(words) > 4 and sum(w[0].isupper() for w in words) * 2 < len(words)  # "Buyer with ten years of experience"
            if re.fullmatch(r"[\u4e00-\u9fff]{2,4}|[\u4e00-\u9fff]{2,8}[·•][\u4e00-\u9fff]{2,8}", line) or (1 < len(words) <= 9 and len(line) < 60 and not sentence):
                return line.title() if line.isupper() else line
        # Some layouts put the name lower on the page. The email address then helps to find it.
        if email := re.search(r"([\w.+-]+)@", self.text):
            for line in self.lines:
                words = line.text.split()
                if 1 < len(words) <= 5 and "@" not in line.text and all(re.fullmatch(r"[^\W\d_][\w.'-]*", w) for w in words) and any(len(w) > 2 and w.lower() in email[1].lower() for w in words):
                    return line.text.strip().title() if line.text.isupper() else line.text.strip()
        stem = re.sub(r"\.\w+$", "", self.filename)
        return re.sub(r"(?i)[_\-]+|\b(resume|cv)\b", " ", stem).strip() or "Name not found"

    # ---- work history ----
    def _jobs(self) -> list[Job]:
        today = date.today()
        now = today.year * 12 + today.month
        scope = [l for l in self.lines if l.section == "experience"]
        if not scope:
            scope = [l for l in self.lines if l.section in ("top", "summary")]
        found = []
        for i, line in enumerate(scope):
            m = RANGE.search(_full_dates(line.text))
            if not m:
                continue
            start, end = _month(m[1], False), now if re.fullmatch(_NOW, m[2], re.I) else _month(m[2], True)
            if not start or not end or start > now or end < start or end - start > 600:
                continue
            first = i  # the job title and employer are often on the lines above the dates
            while first and i - first < 2:
                above = scope[first - 1].text
                if not above or above[0] in "-•*·▪" or above.rstrip()[-1:] in ".。;；" and not _FIRM.search(above) or len(above) > 80 or RANGE.search(above) or _HEADING["experience"].match(above):
                    break
                first -= 1
            found.append((first, i, start, min(end, now)))
        jobs = []
        for n, (first, i, start, end) in enumerate(found):
            last = found[n + 1][0] if n + 1 < len(found) else len(scope)
            block = scope[first:max(last, i + 1)]
            body = "\n".join(l.text for l in block)
            head = "\n".join(l.text for l in block[:i - first + 1])
            (self.breaks if _BREAK.search(head) else jobs).append(Job(start, end, body, (block[0].start, scope[i].end),
                            bool(re.search(r"intern(?:ship)?\b|contract|temporary|part-time|freelance|实习|兼职|合同工", "\n".join(l.text for l in scope[first:i + 1]), re.I))))
        return jobs

    # ---- facts ----
    def education(self) -> list[tuple[int, bool, Line]]:
        """(level, finished, line) for each qualification."""
        scope = [l for l in self.lines if l.section == "education"] or [l for l in self.lines if l.section != "references"]
        out = []
        for i, line in enumerate(scope):
            rest = line.text
            for level, rx in _EDU:
                if re.search(rx, rest, re.I):
                    near = line.text + " " + (scope[i + 1].text if i + 1 < len(scope) and RANGE.search(scope[i + 1].text) else "")
                    out.append((level, not _UNFINISHED.search(near), line))
                    rest = re.sub(rx, " ", rest, flags=re.I)
        return out

    def places(self) -> tuple[list[tuple[str, Line]], bool]:
        """Where the person says they live. Employer locations do not count. Also: do they offer to relocate?"""
        labelled, header, moves, n = [], [], False, 0
        for line in self.lines:
            n = n + 1 if line.section == "top" else 0  # only the first lines after the name, or after "Contact"
            if line.section in ("references", "education"):
                continue
            label = re.match(r"\W*(?:home |current |residential )?(?:address|location|residence|based in|lives? in|living in|现居地?|地址|所在地|居住地)", line.text, re.I)
            if not label and (line.section != "top" or n > 13 or len(line.text) > 110 or RANGE.search(line.text)):
                continue
            for part in re.split(r"[|•·;]", line.text):
                if PRIVATE.search(part):  # nationality or place of birth: never read as the home
                    continue
                if re.search(r"relocat", part, re.I):
                    moves = True
                    continue
                for place, names in PLACES.items():
                    if find([place, *names], part) or place == "Singapore" and _SG_POSTCODE.search(part):
                        (labelled if label else header).append((place, line))
        return labelled or header, moves

    def phone_place(self) -> str | None:
        m = re.search(r"\+\s?(\d{1,3})", self.text)
        digits = re.search(r"\+\s?([\d][\d\s\-()]{6,})", self.text)
        if not (m and digits):
            return None
        d = re.sub(r"\D", "", digits[1])
        return next((PHONE[d[:n]] for n in (3, 2) if d[:n] in PHONE), None)

    def speaks(self, language: str) -> tuple[str, Line | None]:
        """'yes', 'weak' or 'none'."""
        weak = None
        names = [language, *LANGUAGES[language]]
        every = [n for k, v in LANGUAGES.items() for n in (k, *v)]
        for line in self.lines:
            if PRIVATE.search(line.text) or line.section == "references":
                continue
            for m in find(names, line.text):
                several = len({x.group().lower() for x in find(every, line.text)}) > 1
                if not (line.section == "languages" or LANGUAGE_CUE.search(line.text) or (several and line.section in ("skills", "top"))):
                    continue
                # the level that belongs to this language: up to the next separator or language name
                after = line.text[m.end():]
                following = find(every, after)
                bracket = re.match(r"\s*\([^)]*\)", after)
                near = bracket.group() if bracket else re.split(r"[,;|、，；]", after[:following[0].start()] if following else after)[0]
                before = re.split(r"[,;|、，；)]", line.text[:m.start()])[-1]
                if WEAK_LEVEL.search(near) or WEAK_LEVEL.search(before):
                    weak = weak or line
                else:
                    return "yes", line
        return ("weak", weak) if weak else ("none", None)

    def written_in(self) -> str:
        letters = [c for c in self.text if c.isalpha()]
        for name, lo, hi in (("Thai", 0x0E00, 0x0E7F), ("Korean", 0xAC00, 0xD7AF), ("Japanese", 0x3040, 0x30FF), ("Tamil", 0x0B80, 0x0BFF)):
            if sum(lo <= ord(c) <= hi for c in letters) > len(letters) * 0.1:
                return name
        if sum("\u4e00" <= c <= "\u9fff" for c in letters) > len(letters) * 0.2:
            return "Chinese"
        words = re.findall(r"[^\W\d_]+", self.text.lower())
        counts = {k: sum(w in v for w in words) for k, v in _STOP.items()}
        best = max(counts, key=counts.get)
        return best if counts[best] > counts["English"] * 1.5 else "English"


def _full_dates(text: str) -> str:
    """Write short dates in full: 'Jan - Jun 2025', '2023 - 24', '01/06/2020', '1 Jan 2020'."""
    text = re.sub(r"\b\d{1,2}/(\d{1,2}/(?:19|20)\d\d)\b", r"\1", text)
    text = re.sub(rf"(?i)\b\d{{1,2}}(?:st|nd|rd|th)?\s+({_M}\s*(?:19|20)\d\d)", r"\1", text)
    text = re.sub(rf"(?i)\b({_M})\s*(-|–|—|to)\s*({_M}\s*((?:19|20)\d\d))", r"\1 \4 \2 \3", text)
    return re.sub(r"\b(20)(\d\d)\s*(?:-|–|—|/)\s*(\d\d)(?![\d./年-])",
                  lambda m: f"{m[1]}{m[2]} - 20{m[3]}" if int(m[2]) <= int(m[3]) <= int(m[2]) + 25 and int(m[3]) > 12 else m[0], text)


def _month(text: str, is_end: bool) -> int | None:
    if m := re.fullmatch(r"(\d{1,2})/(\d\d)", text):
        return (2000 if int(m[2]) < 60 else 1900) * 12 + int(m[2]) * 12 + int(m[1]) + is_end
    if m := re.match(rf"({_M}),?\s*['’]?(\d{{2,4}})", text, re.I):
        year = int(m[2]) if len(m[2]) == 4 else 2000 + int(m[2]) if int(m[2]) < 60 else 1900 + int(m[2])
        return year * 12 + MONTHS[m[1][:3].lower()] + is_end
    if m := re.match(r"(\d{1,2})[/.](\d{4})", text):
        year, month = int(m[2]), int(m[1])
    elif m := re.match(r"(\d{4})[/.年-]\s?(\d{1,2})", text):
        year, month = int(m[1]), int(m[2])
    else:
        return int(text[:4]) * 12 + 1
    return year * 12 + month + is_end if 1 <= month <= 12 else None


def months(jobs: list[Job]) -> int:
    """Total months worked. Jobs that overlap count once."""
    total, last = 0, 0
    for j in sorted(jobs, key=lambda j: j.start):
        total += max(0, j.end - max(j.start, last))
        last = max(last, j.end)
    return total

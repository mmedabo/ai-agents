"""Build docs/: the app as a page that needs no server. Run it again after each change in app/ or site/.

GitHub Pages can serve docs/ as it is. Needs: pip install -r requirements-dev.txt
"""
import importlib
import importlib.metadata
import json
import shutil
from pathlib import Path

import samples

ROOT, OUT = Path(__file__).parent, Path(__file__).parent / "docs"
LIBRARIES = {"docx": "python-docx", "openpyxl": "openpyxl", "et_xmlfile": "et-xmlfile", "pypdf": "pypdf"}
COMPANY = {"places": ["Singapore", "Malaysia", "Indonesia", "China"], "written_in": ["English", "Chinese"], "education": 2, "speaks": ["English"]}
BOOT = """<div id="boot" style="position:fixed;inset:0;z-index:50;display:grid;place-content:center;gap:14px;padding:24px;background:var(--desk)">
<h1 style="font-size:clamp(44px,8vw,96px)">Resume desk</h1><p id="bootstep" role="status" style="font-size:19px">Starting.</p></div>
<p style="background:var(--ink);color:#fff;padding:7px 28px;font-size:14.5px">Demo with invented people. Files that you add stay in this browser. When you close or reload the page, they are gone.</p>
"""


def swap(html: str, old: str, new: str) -> str:
    assert html.count(old) == 1, f"index.html changed, cannot find: {old}"
    return html.replace(old, new)


def build() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    files = [{"path": f"app/{f.name}", "text": f.read_text("utf-8")} for f in sorted((ROOT / "app").iterdir()) if f.suffix in (".py", ".json") or f.name == "chinese.txt"]
    files.append({"path": "bridge.py", "text": (ROOT / "site" / "bridge.py").read_text("utf-8")})
    licences = []
    for name, package in LIBRARIES.items():
        folder = Path(importlib.import_module(name).__file__).parent
        files += [{"path": f"{name}/{f.relative_to(folder).as_posix()}", "text": f.read_text("utf-8")} for f in sorted(folder.rglob("*")) if f.suffix in (".py", ".xml")]
        licences += [f"{package}\n\n{f.read_text()}" for f in importlib.metadata.files(package) if "LICEN" in f.name.upper()]
    (OUT / "LICENCES.txt").write_text("python.json holds copies of these libraries.\n\n" + "\n\n".join(licences), "utf-8")
    (OUT / "python.json").write_text("[\n" + ",\n".join(json.dumps(f, ensure_ascii=False) for f in files) + "\n]\n", "utf-8")

    resumes = {Path(name).stem + ".txt": text for name, text in samples.RESUMES.items()} | {"scan0001.pdf": "a scan has no text"}
    (OUT / "samples.json").write_text(json.dumps({"company": COMPANY, "job": samples.JOB, "resumes": resumes}, ensure_ascii=False, indent=1), "utf-8")

    static = ROOT / "app" / "static"
    html = (static / "index.html").read_text("utf-8")
    html = swap(html, "<body>\n", "<body>\n" + BOOT)
    html = swap(html, '<script src="static/desk.js">', '<script src="boot.js"></script>\n<script src="static/desk.js">')
    html = swap(html, "<title>Resume desk</title>\n", '<title>Resume desk</title>\n<meta name="claude:search" content="A hiring tool that sorts resumes for a job. A person writes the job needs, adds PDF or Word resumes, and reads one resume at a time with the proof highlighted, then chooses shortlist, ask first or not now. Also known as a resume screener or applicant filter.">\n')
    (OUT / "index.html").write_text(html, "utf-8")
    code = (static / "desk.js").read_text("utf-8")
    code = swap(code, "location.href = `/api/jobs/${job.id}/excel`", 'saveFile(`/api/jobs/${job.id}/excel`, "results.xlsx")')
    code = swap(code, "job.creator === S.me.id && [h", "false && [h")  # no folders in a browser
    (OUT / "static").mkdir()
    (OUT / "static" / "desk.js").write_text(code, "utf-8")
    shutil.copy(static / "desk.css", OUT / "static")
    shutil.copytree(static / "fonts", OUT / "static" / "fonts")
    shutil.copy(ROOT / "site" / "boot.js", OUT)
    (OUT / ".nojekyll").touch()
    print(f"Built {OUT}: {sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file()) / 1e6:.1f} MB")


if __name__ == "__main__":
    build()

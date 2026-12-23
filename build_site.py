"""Build docs/: the app as a page that needs no server. Run it again after each change in app/ or site/.

GitHub Pages can serve docs/ as it is. Needs: pip install -r requirements.txt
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
BOOT = """<div id="boot" style="position:fixed;inset:0;z-index:20;display:grid;place-content:center;gap:8px;padding:24px;text-align:center;background:var(--ground)">
<h1 style="font-size:26px">Resume desk</h1><p id="bootstep" role="status">Starting.</p></div>
<p style="background:var(--ink);color:#fff;padding:6px 24px;font-size:13.5px">Demo with invented people. Files that you add stay in this browser. When you close or reload the page, they are gone.</p>
"""


def swap(html: str, old: str, new: str) -> str:
    assert html.count(old) == 1, f"index.html changed, cannot find: {old}"
    return html.replace(old, new)


def build() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir()
    files = [{"path": f"app/{f.name}", "text": f.read_text("utf-8")} for f in sorted((ROOT / "app").iterdir()) if f.suffix in (".py", ".json")]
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

    html = (ROOT / "app" / "static" / "index.html").read_text("utf-8")
    html = swap(html, "<body>\n", "<body>\n" + BOOT)
    html = swap(html, "<script>\n", '<script src="boot.js"></script>\n<script>\n')
    html = swap(html, "location.href = `/api/jobs/${job.id}/excel`", 'saveFile(`/api/jobs/${job.id}/excel`, "results.xlsx")')
    html = swap(html, 'href: `/api/resumes/${p.id}/file`', 'href: `/api/resumes/${p.id}/file`, "data-name": p.file')
    html = swap(html, "<title>Resume desk</title>\n", '<title>Resume desk</title>\n<meta name="claude:search" content="A hiring tool that sorts resumes for a job. A person writes the job needs, adds PDF or Word resumes, and gets a list of good fits, possible fits and poor fits, with the proof highlighted in each resume. Also known as a resume screener or applicant filter.">\n')
    html = swap(html, "Drop the files here, or put them in the folder of this job.", "Drop the files here.")
    html = swap(html, '''    h("label.f", {}, "Resume folder"), h("p", {style: "overflow-wrap:anywhere"}, `${S.inbox}/${job.folder}`), h("p", {}, "New files in this folder show in the list by themselves."),\n''', "")
    html = swap(html, " The files in the folder stay.", "")
    (OUT / "index.html").write_text(html, "utf-8")
    shutil.copy(ROOT / "site" / "boot.js", OUT)
    (OUT / ".nojekyll").touch()
    print(f"Built {OUT}: {sum(f.stat().st_size for f in OUT.iterdir()) / 1e6:.1f} MB")


if __name__ == "__main__":
    build()

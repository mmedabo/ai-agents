"""Run app/server.py inside a browser page.

The browser has no web server. Small stand-ins take the place of FastAPI, pydantic and
pypdfium2, so that the app code itself stays the same. handle() calls the function that
the server would call for the same address.
"""
import inspect
import io
import json
import os
import re
import sys
import types
from pathlib import Path

ROUTES = []
# The page belongs to one person, so there is no sign-in here.
REQUEST = types.SimpleNamespace(state=types.SimpleNamespace(user={"id": 1, "name": "Demo", "role": "admin", "demo": True, "temporary": 0, "mail": 0}))


class HTTPException(Exception):
    def __init__(self, status, detail):
        self.status, self.detail = status, detail


class FastAPI:
    def __init__(self, **_):
        pass

    def middleware(self, _):
        return lambda f: f

    exception_handler = middleware
    mount = lambda *_: None

    def _route(self, method, path):
        pattern = re.compile(re.sub(r"\{(\w+)\}", r"(?P<\1>\\d+)", path) + "$")
        return lambda f: ROUTES.append((method, pattern, f)) or f

    get = lambda self, p: self._route("GET", p)
    post = lambda self, p: self._route("POST", p)
    put = lambda self, p: self._route("PUT", p)
    delete = lambda self, p: self._route("DELETE", p)


class BaseModel:
    def __init__(self, **values):
        for name in inspect.get_annotations(type(self)):
            setattr(self, name, values[name] if name in values else getattr(type(self), name))

    def model_dump(self):
        return dict(vars(self))


class UploadFile:
    def __init__(self, filename, data):
        self.filename, self.file = filename, io.BytesIO(data)


class Response:
    def __init__(self, content=b"", media_type="", headers=None):
        self.content, self.media_type = content, media_type


class FileResponse:
    def __init__(self, path, filename="", **_):
        self.content = Path(path).read_bytes()
        self.media_type = {".pdf": "application/pdf", ".txt": "text/plain;charset=utf-8"}.get(Path(path).suffix, "application/octet-stream")


class PdfDocument:
    def __init__(self, path):
        import pypdf
        self.pages = pypdf.PdfReader(path).pages

    def __len__(self):
        return len(self.pages)

    def __getitem__(self, n):
        page = types.SimpleNamespace(get_text_range=self.pages[n].extract_text, count_rects=lambda: 0)  # no column search
        return types.SimpleNamespace(get_textpage=lambda: page)

    def close(self):
        pass


def _module(name, **parts):
    sys.modules[name] = module = types.ModuleType(name)
    vars(module).update(parts)


_module("fastapi", FastAPI=FastAPI, HTTPException=HTTPException, UploadFile=UploadFile, Request=object, File=lambda x: x, Form=lambda x: x)
_module("fastapi.responses", FileResponse=FileResponse, JSONResponse=Response, RedirectResponse=Response, Response=Response)
_module("fastapi.staticfiles", StaticFiles=lambda **_: None)
_module("pydantic", BaseModel=BaseModel)
_module("pypdfium2", PdfDocument=PdfDocument)
os.environ.setdefault("HR_DATA", "/data")
from app import server  # noqa: E402


def handle(method, path, body="", text="", files=(), positions=1, title=""):
    """Return (status, media type, bytes)."""
    for m, pattern, function in ROUTES:
        found = pattern.match(path) if m == method else None
        if not found:
            continue
        uploads, values = [UploadFile(name, bytes(data)) for name, data in files], {}
        for name, p in inspect.signature(function).parameters.items():
            if name in found.groupdict():
                values[name] = int(found[name])
            elif isinstance(p.annotation, type) and issubclass(p.annotation, BaseModel):
                values[name] = p.annotation(**json.loads(body))
            else:
                values[name] = {"text": text, "file": uploads[0] if uploads else None, "files": uploads, "request": REQUEST, "positions": positions, "title": title, "view": ""}[name]
        try:
            out = function(**values)
        except HTTPException as e:
            return e.status, "application/json", json.dumps({"detail": e.detail}).encode()
        if isinstance(out, (Response, FileResponse)):
            return 200, out.media_type, out.content
        return 200, "application/json", json.dumps(out).encode()
    return 404, "application/json", b'{"detail": "Not found"}'


def seed(samples):
    """Open the demo with one invented job and invented resumes."""
    samples = json.loads(samples)
    with server.closing(server.db()) as con, con:
        con.execute("INSERT INTO users(id, name, role) VALUES (1, 'Demo', 'admin')")
    handle("PUT", "/api/company", json.dumps(samples["company"]))
    handle("POST", "/api/jobs", text=samples["job"])
    handle("POST", "/api/jobs/1/resumes", files=[(name, data.encode()) for name, data in samples["resumes"].items()])

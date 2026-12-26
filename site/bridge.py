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
from urllib.parse import parse_qsl

ROUTES = []
# The page belongs to one person: no sign-in, only the three profiles. The cookies are a simple list here.
REQUEST = types.SimpleNamespace(state=types.SimpleNamespace(user=None), cookies={}, headers={"host": "localhost"})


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


class JSONResponse(Response):
    def __init__(self, content, status=200, headers=None):
        super().__init__(json.dumps(content).encode(), "application/json")

    def set_cookie(self, name, value, **_):
        REQUEST.cookies[name] = value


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
_module("fastapi.responses", FileResponse=FileResponse, JSONResponse=JSONResponse, RedirectResponse=Response, Response=Response)
_module("fastapi.staticfiles", StaticFiles=lambda **_: None)
_module("pydantic", BaseModel=BaseModel)
_module("pypdfium2", PdfDocument=PdfDocument)
os.environ.setdefault("HR_DATA", "/data")
from app import server  # noqa: E402


def handle(method, path, body="", fields="{}", files=()):
    """Return (status, media type, bytes). fields: the text fields of a form, as JSON."""
    form = json.loads(fields)
    path, _, query = path.partition("?")
    with server.closing(server.db()) as con:
        REQUEST.state.user = server.login.profile(con, REQUEST.cookies.get(server.PROFILE))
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
            elif name in ("request", "files", "file"):
                values[name] = {"request": REQUEST, "files": uploads, "file": uploads[0] if uploads else None}[name]
            else:
                given = {**dict(parse_qsl(query)), **form}.get(name, p.default)
                values[name] = int(given) if p.annotation is int else given
        try:
            out = function(**values)
        except HTTPException as e:
            return e.status, "application/json", json.dumps({"detail": e.detail}).encode()
        if isinstance(out, (Response, FileResponse)):
            return 200, out.media_type, out.content
        return 200, "application/json", json.dumps(out).encode()
    return 404, "application/json", b'{"detail": "Not found"}'


def seed():
    """Open the demo with the invented jobs and people."""
    handle("POST", "/api/examples")

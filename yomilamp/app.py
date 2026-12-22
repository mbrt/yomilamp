"""The web server: pages, books, and access."""
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import db, sync
from .epub import BadBook
from .importer import import_book

MAX_UPLOAD = 200 << 20
STATIC = Path(__file__).resolve().parent / "static"
# foliate-js needs this policy: it shows a book in a frame that could otherwise run the book's scripts.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' blob: 'unsafe-inline'; img-src 'self' blob: data:; "
       "font-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob:; frame-src blob:; "
       "object-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")


def user(request: Request) -> str:
    """The Tailscale login. Only tailscale serve can reach the app, so nobody else can set the header."""
    login = request.headers.get("Tailscale-User-Login") or os.environ.get("YOMILAMP_DEV_USER")
    if not login:
        raise HTTPException(403, "Open Yomilamp through Tailscale, from a device that belongs to a user.")
    return login


app = FastAPI(title="Yomilamp", dependencies=[Depends(user)], docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Tailscale identifies the device, not the page. Without this check, any site that the
    # reader visits could delete books.
    if request.method not in ("GET", "HEAD") and request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
        return JSONResponse({"detail": "Request from another site."}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


async def read_body(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"The file is larger than {limit >> 20} MB.")
    return bytes(data)


def find(book_id: str) -> dict:
    with db.connect() as con:
        row = con.execute("SELECT id, title, author, cover_type FROM book WHERE id = ?", (book_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This book is not in the library.")
    return dict(zip(("id", "title", "author", "cover"), row))


def version(book_id: str) -> int:
    """Changes when the files of a book change, so that a browser can replace its copy."""
    try:
        return (db.book_dir(book_id) / "lexicon.json.gz").stat().st_mtime_ns // 1_000_000
    except FileNotFoundError:
        return 0


@app.get("/api/books")
def list_books():
    with db.connect() as con:
        rows = con.execute("SELECT id, title, author, cover_type IS NOT NULL, characters FROM book ORDER BY added DESC, rowid DESC")
        return [{"id": i, "title": t, "author": a, "cover": bool(c), "characters": n, "version": version(i)} for i, t, a, c, n in rows]


@app.post("/api/books", status_code=201)
async def add_book(request: Request):
    data = await read_body(request, MAX_UPLOAD)
    try:
        return {"id": await run_in_threadpool(import_book, data)}
    except BadBook as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/books/{book_id}")
def get_book(book_id: str):
    return find(book_id)


@app.delete("/api/books/{book_id}", status_code=204)
def delete_book(book_id: str):
    find(book_id)
    with db.connect() as con:
        con.execute("DELETE FROM book WHERE id = ?", (book_id,))
    shutil.rmtree(db.book_dir(book_id), ignore_errors=True)
    return Response(status_code=204)


@app.get("/api/books/{book_id}/cover")
def get_cover(book_id: str):
    book = find(book_id)
    if not book["cover"]:
        raise HTTPException(404, "This book has no cover.")
    return FileResponse(db.book_dir(book_id) / "cover", media_type=book["cover"])


@app.get("/api/books/{book_id}/book.epub")
def get_epub(book_id: str):
    find(book_id)
    return FileResponse(db.book_dir(book_id) / "annotated.epub", media_type="application/epub+zip")


@app.get("/api/books/{book_id}/lexicon")
def get_lexicon(book_id: str):
    find(book_id)
    return FileResponse(db.book_dir(book_id) / "lexicon.json.gz", media_type="application/json",
                        headers={"Content-Encoding": "gzip"})


@app.get("/api/sync")
def get_state(login: str = Depends(user)):
    with db.connect() as con:
        return sync.state(con, login)


@app.post("/api/sync", status_code=204)
def save_changes(changes: sync.Changes, login: str = Depends(user)):
    with db.connect() as con:
        sync.save(con, login, changes)


@app.post("/api/words/import")
async def import_words(request: Request, login: str = Depends(user)):
    text = (await read_body(request, 20 << 20)).decode("utf-8-sig", "replace")

    def work():
        with db.connect() as con:
            return sync.import_known(con, login, text)
    return await run_in_threadpool(work)


@app.get("/read/{book_id}")
def reader_page(book_id: str):
    if not re.fullmatch(r"[0-9a-f]{16}", book_id):
        raise HTTPException(404)
    return FileResponse(STATIC / "read.html")


@app.get("/sw.js")
def service_worker():
    files = {"/" + p.relative_to(STATIC).as_posix(): p.read_bytes() for p in sorted(STATIC.rglob("*")) if p.is_file()}
    code = files.pop("/sw.js")
    digest = hashlib.sha256(code)
    for path, data in files.items():
        digest.update(f"{path} {len(data)} ".encode() + data)
    paths = ["/" if path == "/index.html" else path for path in files]
    head = f"const VERSION = '{digest.hexdigest()[:16]}', FILES = {json.dumps(paths)}\n"
    return Response(head.encode() + code, media_type="text/javascript")


app.mount("/", StaticFiles(directory=STATIC, html=True))

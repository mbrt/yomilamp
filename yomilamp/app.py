"""The web server: pages, books, and access."""
import gzip
import hashlib
import json
import os
import re
import shutil
import threading
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import anki, db, exchange, sync, translate
from .epub import BadBook
from .importer import import_book

MAX_UPLOAD = 200 << 20
STATIC = Path(__file__).resolve().parent / "static"
# foliate-js needs this policy: it shows a book in a frame that could otherwise run the book's scripts.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' blob: 'unsafe-inline'; img-src 'self' blob: data:; "
       "font-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob:; frame-src blob:; "
       "object-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")


def user(request: Request) -> str:
    """The fixed reader, or else the Tailscale login. A client that connects directly could forge the
    header, so only a trusted proxy may reach the app when it uses the header."""
    login = os.environ.get("YOMILAMP_USER") or request.headers.get("Tailscale-User-Login")
    if not login:
        raise HTTPException(403, "Open Yomilamp through Tailscale, from a device that belongs to a user.")
    return login


@asynccontextmanager
async def lifespan(_):
    stop = threading.Event()
    worker = threading.Thread(target=translate.work, args=(stop,), daemon=True)
    worker.start()
    yield
    stop.set()
    translate.wake.set()
    await run_in_threadpool(worker.join, 5)


app = FastAPI(title="Yomilamp", lifespan=lifespan, dependencies=[Depends(user)], docs_url=None, redoc_url=None, openapi_url=None)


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
        row = con.execute("SELECT id, title, author, cover_type, language FROM book WHERE id = ?", (book_id,)).fetchone()
    if not row:
        raise HTTPException(404, "This book is not in the library.")
    return dict(zip(("id", "title", "author", "cover", "language"), row))


def version(book_id: str, translated: int) -> str:
    """Changes when the files or the translations of a book change, so that a browser can replace its copy."""
    try:
        return f"{(db.book_dir(book_id) / 'lexicon.json.gz').stat().st_mtime_ns}-{translated}"
    except FileNotFoundError:
        return ""


@app.get("/api/books")
def list_books():
    with db.connect() as con:
        rows = con.execute("SELECT id, title, author, cover_type IS NOT NULL, characters, language FROM book ORDER BY added DESC, rowid DESC").fetchall()
        none = {"done": 0, "total": 0, "state": None, "active": False, "message": None, "cost": None}
        jobs = translate.status(con)
    books = []
    for i, t, a, c, n, language in rows:
        job = jobs.get(i, none)
        books.append({"id": i, "title": t, "author": a, "cover": bool(c), "characters": n, "language": language, "translation": job,
                      "version": version(i, job["done"])})
    return books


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
        if translate.is_active(con, book_id):
            raise HTTPException(409, "Claude is translating this book. Delete it when the translation is done.")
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


@app.get("/api/books/{book_id}/translations")
def get_translations(book_id: str):
    find(book_id)
    with db.connect() as con:
        text = json.dumps(translate.for_reader(con, book_id), ensure_ascii=False, separators=(",", ":"))
    return Response(gzip.compress(text.encode(), 6), media_type="application/json", headers={"Content-Encoding": "gzip"})


@app.get("/api/books/{book_id}/translations.md")
def export_translations(book_id: str, batch: int | None = Query(None, alias="next", ge=1, le=1000)):
    """The whole book, or only the next sentences without a translation."""
    title = find(book_id)["title"]
    with db.connect() as con:
        text = exchange.next_batch(con, book_id, batch) if batch else exchange.export(con, book_id)
    return Response(text, media_type="text/markdown", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(title, safe='')}.md"})


@app.post("/api/books/{book_id}/translations.md")
async def import_translations(book_id: str, request: Request):
    find(book_id)
    data = await read_body(request, 50 << 20)

    def work():
        with db.connect() as con:
            result = exchange.load(con, book_id, data.decode("utf-8-sig"))
        if result["saved"]:
            # A corrected translation does not change their number, so change the version in another way.
            with suppress(FileNotFoundError):
                os.utime(db.book_dir(book_id) / "lexicon.json.gz")
        return result
    try:
        return await run_in_threadpool(work)
    except translate.Busy:
        raise HTTPException(409, "Claude is translating this book. Import the file when the translation is done.") from None
    except UnicodeDecodeError:
        raise HTTPException(422, "This file is not text in UTF-8.") from None
    except exchange.BadFile as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/books/{book_id}/translate")
def get_estimate(book_id: str, notes: bool = True, limit: int | None = None):
    find(book_id)
    with db.connect() as con:
        return translate.estimate(con, book_id, notes, limit)


class Order(BaseModel):
    notes: bool
    limit: int | None = Field(None, ge=1)


@app.post("/api/books/{book_id}/translate", status_code=202)
def start_translation(book_id: str, order: Order):
    if find(book_id)["language"] != "ja":  # the prompts are for Japanese
        raise HTTPException(422, "Yomilamp can translate only Japanese books so far.")
    try:
        translate.start(book_id, order.notes, order.limit)
    except translate.Busy:
        raise HTTPException(409, "Claude is already translating this book.") from None
    return Response(status_code=202)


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


@app.get("/api/words/anki")
def export_words(login: str = Depends(user)):
    with db.connect() as con:
        data = anki.deck(con, login)
    return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="yomilamp.apkg"'})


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

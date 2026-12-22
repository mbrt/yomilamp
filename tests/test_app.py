import json
import re

import pytest
from conftest import make_epub
from fastapi.testclient import TestClient

from yomilamp.app import app

ME = {"Tailscale-User-Login": "reader@example.com"}


@pytest.fixture
def client(data, monkeypatch):
    monkeypatch.delenv("YOMILAMP_DEV_USER", raising=False)
    return TestClient(app, headers=ME)


def test_upload_read_and_delete(client):
    book = client.post("/api/books", content=make_epub({"a": "<p>猫が本を読んだ。</p>"})).json()["id"]
    assert [b["title"] for b in client.get("/api/books").json()] == ["試験"]
    assert client.get(f"/api/books/{book}/lexicon").json()["words"][0]["s"] == "猫"
    assert client.get(f"/api/books/{book}/book.epub").content[:2] == b"PK"
    assert client.get(f"/read/{book}").status_code == 200
    assert client.get(f"/api/books/{book}/cover").status_code == 404
    assert client.delete(f"/api/books/{book}").status_code == 204
    assert client.get("/api/books").json() == []
    assert client.get(f"/api/books/{book}/book.epub").status_code == 404


def test_bad_file_gets_a_clear_message(client):
    r = client.post("/api/books", content=b"not a book")
    assert r.status_code == 422 and "not an EPUB" in r.json()["detail"]


@pytest.mark.parametrize("path", ["/api/books", "/", "/reader.js", "/api/books/0123456789abcdef/book.epub"])
def test_no_access_without_a_tailscale_user(data, monkeypatch, path):
    monkeypatch.delenv("YOMILAMP_DEV_USER", raising=False)
    r = TestClient(app).get(path)
    assert r.status_code == 403 or path in ("/", "/reader.js")  # static files hold no books


def test_other_sites_cannot_change_the_library(client):
    r = client.post("/api/books", content=b"x", headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_service_worker_keeps_every_file(client):
    code = client.get("/sw.js").text
    files = json.loads(re.search(r"FILES = (\[.*?\])", code)[1])
    assert {"/", "/read.html", "/reader.js", "/vendor/foliate-js/vendor/zip.js"} <= set(files) and "/sw.js" not in files
    assert all(client.get(f).status_code == 200 for f in files)


def test_pages_block_scripts_in_books(client):
    assert "script-src 'self'" in client.get("/").headers["Content-Security-Policy"]


@pytest.mark.parametrize("path", ["/api/books/..%2F..%2Fyomilamp.db/book.epub", "/read/..%2F..", "/..%2Fapp.py"])
def test_paths_cannot_leave_the_library(client, path):
    assert client.get(path).status_code == 404

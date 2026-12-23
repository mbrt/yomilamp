import json
import os
import re
import socket
import subprocess
import sys
import time

import httpx
import pytest
from conftest import make_epub
from fastapi.testclient import TestClient

from yomilamp.app import app

ME = {"Tailscale-User-Login": "reader@example.com"}


@pytest.fixture
def client(data, monkeypatch):
    monkeypatch.delenv("YOMILAMP_USER", raising=False)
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
    monkeypatch.delenv("YOMILAMP_USER", raising=False)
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


def test_fixed_reader_wins_over_the_header(client, monkeypatch):
    client.post("/api/sync", json={"words": [{"lemma": "猫", "status": "known", "time": 1}]}).raise_for_status()
    assert client.get("/api/sync").json()["words"]
    monkeypatch.setenv("YOMILAMP_USER", "someone else")
    assert not client.get("/api/sync").json()["words"]


def test_only_a_fixed_reader_can_leave_localhost(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "YOMILAMP_USER"} | {"YOMILAMP_DATA": str(tmp_path)}
    r = subprocess.run([sys.executable, "-m", "yomilamp", "serve", "--host", "0.0.0.0"], env=env, timeout=30, capture_output=True, text=True)
    assert r.returncode == 2 and "YOMILAMP_USER" in r.stderr


def test_password(data, monkeypatch):
    monkeypatch.setenv("YOMILAMP_USER", "me")
    monkeypatch.setenv("YOMILAMP_PASSWORD", "pässword")
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    r = client.get("/api/books")
    assert r.status_code == 401 and "WWW-Authenticate" not in r.headers
    assert client.post("/api/sync", json={}).status_code == 401
    assert client.get("/").status_code == client.get("/sw.js").status_code == client.get("/read/0123456789abcdef").status_code == 200
    for wrong in ({}, {"Authorization": "Basic !"}, {"Authorization": "Bearer x"}, {"Cookie": "session=x"}):
        r = client.get("/login", headers=wrong)
        assert r.status_code == 401 and r.headers["WWW-Authenticate"].startswith("Basic") and "set-cookie" not in r.headers
    assert client.get("/login", auth=("", "wrong")).status_code == 401
    r = client.get("/login", auth=("anyone", "pässword"))
    assert r.status_code == 303 and all(flag in r.headers["set-cookie"] for flag in ("Secure", "HttpOnly", "SameSite=strict"))
    assert "set-cookie" in client.get("/api/books").headers  # the cookie is enough, and its time starts again
    monkeypatch.setenv("YOMILAMP_PASSWORD", "new")
    assert client.get("/api/books").status_code == 401


def test_an_empty_password_is_refused(tmp_path):
    env = {**os.environ, "YOMILAMP_DATA": str(tmp_path), "YOMILAMP_PASSWORD": ""}
    r = subprocess.run([sys.executable, "-m", "yomilamp", "serve"], env=env, timeout=30, capture_output=True, text=True)
    assert r.returncode == 2 and "YOMILAMP_PASSWORD" in r.stderr


@pytest.mark.parametrize("level", ["info", "debug"])
def test_only_debug_logs_requests_without_an_error(tmp_path, level):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "YOMILAMP_DATA": str(tmp_path), "YOMILAMP_USER": "me"}
    command = [sys.executable, "-m", "yomilamp", "serve", "--port", str(port), "--log-level", level]
    server = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{port}/api/books").raise_for_status()
                break
            except httpx.ConnectError:
                time.sleep(.1)
        httpx.get(f"http://127.0.0.1:{port}/missing")
    finally:
        server.terminate()
        log = server.communicate(timeout=20)[0]
    assert '/missing HTTP/1.1" 404' in log
    assert ('/api/books HTTP/1.1" 200' in log) == (level == "debug")

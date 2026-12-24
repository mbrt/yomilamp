import os
import subprocess
import sys
from pathlib import Path

import pytest
from claude_stub import Stub
from conftest import make_epub
from fastapi.testclient import TestClient

from yomilamp import db, exchange, translate
from yomilamp.app import app
from yomilamp.importer import import_book

SENTENCES = [f"猫が本を{n}回読んだ。" for n in range(1, 31)]
CLIENT = Path(__file__).parent.parent / ".claude/skills/translate-book/client.py"


@pytest.fixture
def book(data):
    return import_book(make_epub({"a": f"<p>{''.join(SENTENCES[:20])}</p><p>――</p>", "b": f"<p>{''.join(SENTENCES[20:])}</p>"}))


@pytest.fixture
def client(book, monkeypatch):
    monkeypatch.setenv("YOMILAMP_USER", "me")
    monkeypatch.delenv("YOMILAMP_PASSWORD", raising=False)
    return TestClient(app)


def keys(book):
    with db.connect() as con:
        return {text: f"{s}:{a}" for s, a, text in translate._sentences(con, book)}


def load(book, body, head=None):
    with db.connect() as con:
        return exchange.load(con, book, (f"book: {book}\nmodel: m\n" if head is None else head) + body)


def export(book):
    with db.connect() as con:
        return exchange.export(con, book)


def saved(book):
    with db.connect() as con:
        return {t: (e, n, m) for t, e, n, m in con.execute("SELECT text, english, notes, model FROM translation WHERE book = ?", (book,))}


def test_export_and_import_give_the_same_book(book):
    k = keys(book)
    load(book, f"## Names\n- 猫: Cat: the First\n\n## {k[SENTENCES[0]]}\n> \"Read,\" he said: # twice.\n- 本: a: b\n- 読んだ: past\n\n## {k[SENTENCES[25]]}\n> - Two\n")
    text = export(book)
    assert f"## {k[SENTENCES[0]]}\n{SENTENCES[0]}\n> \"Read,\" he said: # twice.\n- 本: a: b\n- 読んだ: past\n" in text and SENTENCES[29] in text
    before = saved(book)
    with db.connect() as con:
        con.execute("DELETE FROM translation")
        con.execute("DELETE FROM name")
    assert load(book, text, "") == {"saved": 2, "unchanged": 0, "problems": [], "missing": 28}
    assert export(book) == text and saved(book) == before
    assert load(book, text.replace("model: m", "model: other"), "")["unchanged"] == 2 and saved(book) == before


def test_text_that_looks_like_the_format(data):
    odd = ["> 猫。", "- 本: 猫。", "# 猫。"]
    book = import_book(make_epub({"a": "".join(f"<p>{t.replace('>', '&gt;')}</p>" for t in odd)}))
    k = keys(book)
    assert list(k) == odd
    load(book, "".join(f"## {k[t]}\n> EN\n- {t[2:]}: note\n" for t in odd))
    text = export(book)
    with db.connect() as con:
        con.execute("DELETE FROM translation")
    assert load(book, text, "")["problems"] == [] and export(book) == text


def test_wrong_sentences_are_reported_and_the_others_saved(book):
    k = [keys(book)[s] for s in SENTENCES]
    result = load(book, f"## {k[0]}\n> good\n- 犬: not in the sentence\n## {k[1]}\n{SENTENCES[2]}\n> shifted\n## 99:1\n> x\n"
                        f"## {k[3]}\n> a\n## {k[3]}\n> b\n## {k[4]}\n- 猫: only a note\n## {k[5]}\n{SENTENCES[5]}\n## Names\n猫\n")
    assert [p["sentence"] for p in result["problems"]] == [k[0], k[1], "99:1", k[3], k[3], k[4], "Names"]
    assert saved(book) == {SENTENCES[0]: ("good", "[]", "m")} and result["saved"] == 1


def test_import_replaces_but_a_blank_deletes_nothing(book):
    k = keys(book)
    load(book, f"## {k[SENTENCES[0]]}\n> old\n## {k[SENTENCES[1]]}\n> kept\n")
    load(book, f"## {k[SENTENCES[0]]}\r\n> new\r\n> line\r\n## {k[SENTENCES[1]]}\r\n{SENTENCES[1]}\r\n")
    assert {t: v[0] for t, v in saved(book).items()} == {SENTENCES[0]: "new line", SENTENCES[1]: "kept"}


def test_batches_cover_the_book_with_context(book):
    k = keys(book)
    with db.connect() as con:
        first = exchange.next_batch(con, book, 10)
    assert first.count("\n## ") == 10 and f"<!-- {SENTENCES[13]} -->" in first and SENTENCES[14] not in first
    for _ in range(3):
        with db.connect() as con:
            batch = exchange.next_batch(con, book, 10)
        load(book, batch.replace("。\n", "。\n> EN\n"), "")
    assert f"<!-- {SENTENCES[19]} -->\n<!-- > EN -->" in batch  # the last chapter starts with the end of the one before
    assert set(saved(book)) == set(SENTENCES)
    with db.connect() as con:
        assert "\n## " not in exchange.next_batch(con, book, 10)
    assert k["――"] in export(book)


def test_agent_and_api_share_the_names(data):
    stub, book = Stub(), import_book(make_epub({"a": "<p>" + "金田さんが来た。" * 40 + "</p>"}))
    load(book, "## Names\n- 金田: Kanada\n")
    translate.start(book, notes=True, limit=1)
    translate.advance(stub.client(), book)
    assert not stub.names and '"金田": "Kanada"' in stub.batches["msgbatch_1"][0]["params"]["system"]
    with db.connect() as con:
        con.execute("DELETE FROM name")
        con.execute("UPDATE job SET names = NULL")
    translate.start(book, notes=True, limit=1)
    translate.advance(stub.client(), book)
    assert stub.names and "- 金田: Kaneda" in export(book)


def test_http(client, book):
    path, k = f"/api/books/{book}/translations.md", keys(book)[SENTENCES[0]]
    assert client.get(path).text == export(book) and client.get(path + "?next=1").text.count("\n## ") == 1
    versions = [client.get("/api/books").json()[0]["version"]]
    for english in ("a", "b"):  # a correction must reach the downloaded copies too
        r = client.post(path, content=f"book: {book}\n## {k}\n> {english}")
        assert r.json()["saved"] == 1
        versions.append(client.get("/api/books").json()[0]["version"])
    assert len(set(versions)) == 3
    assert client.post(path, content="book: other").status_code == 422
    assert client.post(path, content=b"\xff\xfe").status_code == 422
    assert client.post("/api/books/0123456789abcdef/translations.md", content="").status_code == 404
    translate.start(book, notes=True)
    assert client.post(path, content=f"book: {book}\n## {k}\n> c").status_code == 409


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"])
def test_agent_does_not_bill_the_api_by_accident(name):
    r = subprocess.run([sys.executable, CLIENT, "books"], env={**os.environ, name: "x"}, capture_output=True, text=True)
    assert r.returncode and name in r.stderr

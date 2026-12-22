import io
import json
import sqlite3
import zipfile

import pytest
from conftest import make_epub
from fastapi.testclient import TestClient

from yomilamp import anki, db
from yomilamp.app import app

ME = "a@example.com"


@pytest.fixture
def client(data):
    return TestClient(app, headers={"Tailscale-User-Login": ME})


@pytest.fixture
def book(client):
    return client.post("/api/books", content=make_epub({"a": "<p>猫が本を読んだ。気が付いた&amp;。</p>"})).json()["id"]


def learn(client, lemma, time=1, status="learning", **context):
    change = {"lemma": lemma, "status": status, "time": time}
    if context:
        change["context"] = {"section": 0, **context}
    assert client.post("/api/sync", json={"words": [change]}).status_code == 204


def cards(user=ME):
    with db.connect() as con:
        return anki.cards(con, user)


def test_card_has_the_sentence_translation_and_note(client, book):
    learn(client, "読む", book=book, begin=4, end=7, entries=[1])
    with db.connect() as con:  # the translation can arrive after the word was saved
        con.execute("INSERT INTO translation VALUES (?, 0, 0, '猫が本を読んだ。', 'The cat read <a> book.', ?, 'm')",
                    (book, json.dumps([["読んだ", "a plain past"]], ensure_ascii=False)))
    [card] = cards()
    assert card["Word"] == "読む" and card["Reading"] == "よむ" and "to read" in card["Meaning"]
    assert card["Sentence"] == "猫が本を<b>読んだ</b>。" and card["Source"] == "試験"
    assert card["Translation"] == "The cat read &lt;a&gt; book." and "a plain past" in card["Note"]
    assert cards("b@example.com") == []


def test_phrase_is_the_word_of_the_card(client, book):
    learn(client, "付く", book=book, begin=8, end=13, entries=[2])
    assert cards()[0]["Word"] == "気が付く" and cards()[0]["Sentence"] == "<b>気が付いた</b>&amp;。"


def test_saved_word_survives_its_book(client, book):
    learn(client, "読む", book=book, begin=4, end=7, entries=[1])
    client.delete(f"/api/books/{book}")
    assert "<b>読んだ</b>" in cards()[0]["Sentence"]


def test_only_learning_words_and_the_last_place_count(client, book):
    learn(client, "読む", 5, book=book, begin=4, end=7, entries=[1])
    learn(client, "読む", 3, book=book, begin=0, end=1, entries=[6])  # an older change arrives late
    assert "<b>読んだ</b>" in cards()[0]["Sentence"]
    learn(client, "読む", 9, status="known")
    assert cards() == []


def test_word_without_a_place_or_an_entry_still_has_a_card(client):
    learn(client, "猫")
    learn(client, "迷亭", 2)
    assert [(c["Word"], c["Sentence"], "cat" in c["Meaning"]) for c in cards()] == [("猫", "", True), ("迷亭", "", False)]


def test_deck_keeps_the_identity_of_a_card(client, book, tmp_path):
    def notes():
        r = client.get("/api/words/anki")
        assert r.status_code == 200 and "yomilamp.apkg" in r.headers["Content-Disposition"]
        (tmp_path / "c.db").write_bytes(zipfile.ZipFile(io.BytesIO(r.content)).read("collection.anki2"))
        with sqlite3.connect(tmp_path / "c.db") as con:
            return con.execute("SELECT guid, flds FROM notes").fetchall()
    learn(client, "読む")
    [(guid, before)] = notes()
    learn(client, "読む", 2, book=book, begin=4, end=7, entries=[1])
    [(same, after)] = notes()
    assert guid == same and before != after

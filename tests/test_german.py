import json
import sqlite3

import pytest
from conftest import make_epub
from fastapi.testclient import TestClient
from test_import import load

from yomilamp import anki, db, importer, sync
from yomilamp.epub import X, parse_xml
from yomilamp.german import sentences


def read(body):
    """[(text, dictionary form, first meanings)] of each word on the page, and the page."""
    lexicon, files = load(importer.import_book(make_epub({"a": body}, language="de-AT")))
    page = parse_xml(files["OPS/a.xhtml"])
    words = [lexicon["words"][int(s.get("data-w"))] for s in page.iter(X + "span") if not s.get("data-v")]
    return [(w["s"], w["l"].removeprefix("de:"), [lexicon["entries"][str(i)]["s"][0]["g"][0] for _, _, ids in w["m"] for i in ids]) for w in words], page


def word(body, surface):
    return next(w for w in read(body)[0] if w[0] == surface)


def test_separated_verb_is_one_word(data):
    words, page = read("<p>Er rief seine Mutter gestern Abend noch einmal an.</p>")
    assert ("rief … an", "anrufen", ["to call (by telephone)"]) in words
    verb, prefix = (next(s for s in page.iter(X + "span") if s.text == t) for t in ("rief", "an"))
    assert verb.get("data-w") == prefix.get("data-w")
    assert (verb.get("data-o"), prefix.get("data-o"), prefix.get("data-v")) == ("3", "47", "3")
    offsets = [int(s.get("data-o")) for s in page.iter(X + "span")]
    assert offsets == sorted(offsets)


@pytest.mark.parametrize("text,expected", [
    ("Er schlug das Haus, das man ihm machte, ohne Zögern aus.", "ausschlagen"),  # not the verb of the inner clause
    ("Er rief die Treppe hinunter.", "hinunterrufen"),  # not in the dictionary as one word
])
def test_which_verb(data, text, expected):
    assert expected in [lemma for _, lemma, _ in read(f"<p>{text}</p>")[0]]


@pytest.mark.parametrize("text", ["Er ging auf und ab.", "Das kann er gar nicht.", "Er rief: Mutter, komm an."])
def test_no_separated_verb(data, text):
    assert not [s for s, _, _ in read(f"<p>{text}</p>")[0] if "…" in s]


@pytest.mark.parametrize("text,surface,lemma,meanings", [
    ("Die Häuser sind alt.", "Häuser", "Haus", ["house"]),
    ("Du mußt gehen.", "mußt", "müssen", ["must"]),
    ("Er war im Haus.", "im", "im", ["form of in dem"]),
    ("Die vergoldeten Türen.", "vergoldeten", "vergolden", ["to gild"]),
    ("Er stand vor den Haustüren.", "Haustüren", "Haustüren", ["house", "door"]),
])
def test_lookup(data, text, surface, lemma, meanings):
    assert word(f"<p>{text}</p>", surface) == (surface, lemma, meanings)


def test_entry_has_what_a_learner_needs(data):
    lexicon, _ = load(importer.import_book(make_epub({"a": "<p>Das Haus. Er rief sie an.</p>"}, language="de")))
    assert lexicon["language"] == "de"
    assert {e["k"][0]: e["h"] for e in lexicon["entries"].values()}.items() >= {"Haus": "das, plural Häuser", "anrufen": "ruft an, rief an, angerufen"}.items()


@pytest.mark.parametrize("text,expected", [
    ("»Was ist?« dachte er. Es war kein Traum.", ["»Was ist?« dachte er.", "Es war kein Traum."]),
    ("„Nein,“ sagte K. Er ging. Dann rief K. Leni.", ["„Nein,“ sagte K.", "Er ging.", "Dann rief K. Leni."]),
    ("Am 3. Mai kam Dr. Huld.", ["Am 3. Mai kam Dr. Huld."]),
    ("Halt! Er lief – „Wohin?“", ["Halt!", "Er lief – „Wohin?“"]),
])
def test_sentence_ends(text, expected):
    nouns = ("Leni", "Mai", "Huld")
    assert [text[a:b] for a, b in sentences(text, lambda at: text.startswith(nouns, at))] == expected


def test_line_break_in_a_sentence_is_a_space(data):
    book = importer.import_book(make_epub({"a": "<p>Er rief seine\nMutter an.</p>"}, language="de"))
    with db.connect() as con:
        assert con.execute("SELECT text FROM sentence WHERE book = ?", (book,)).fetchone() == ("Er rief seine Mutter an.",)


def test_no_paid_translation_with_a_japanese_prompt(data, monkeypatch):
    from yomilamp.app import app
    monkeypatch.setenv("YOMILAMP_USER", "me")
    book = importer.import_book(make_epub({"a": "<p>Er ging.</p>"}, language="de"))
    client = TestClient(app)
    assert client.get("/api/books").json()[0]["language"] == "de"
    assert client.post(f"/api/books/{book}/translate", json={"notes": True}).status_code == 422
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM job").fetchone() == (0,)


def test_learning_words_stay_out_of_the_japanese_deck(data):
    with db.connect() as con:
        sync.save(con, "me", sync.Changes(words=[{"lemma": "de:Haus", "status": "learning", "time": 1}, {"lemma": "猫", "status": "learning", "time": 1}]))
        assert [c["lemma"] for c in anki.cards(con, "me")] == ["猫"]


def test_database_of_an_older_version(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    old = sqlite3.connect(tmp_path / "yomilamp.db")
    old.execute("CREATE TABLE book (id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL, cover_type TEXT, characters INTEGER NOT NULL, added TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
    old.execute("INSERT INTO book (id, title, author, characters) VALUES ('b', 't', 'a', 1)")
    old.commit()
    old.close()
    for _ in range(2):
        with db.connect() as con:
            assert con.execute("SELECT id, language FROM book").fetchall() == [("b", "ja")]


def test_damaged_dictionary_keeps_the_old_one(data):
    from yomilamp import wiktionary
    with pytest.raises(ValueError, match="damaged"), db.connect() as con:
        wiktionary.load(con, [(json.dumps({"k": ["x"]}), "x", "noun", set(), [])])
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM wk_form WHERE form = 'Haus'").fetchone() == (1,)

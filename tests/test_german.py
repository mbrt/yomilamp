import importlib.util
import io
import json
import sqlite3
import zipfile

import pytest
from claude_stub import Stub
from conftest import make_epub
from test_exchange import CLIENT
from test_import import load

from yomilamp import anki, db, exchange, importer, sync, translate, wiktionary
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
    ("Er stand vor den Haustüren.", "Haustüren", "Haustür", ["house", "door"]),
    ("Die Papiere sind alt.", "Papiere", "Papiere", ["documents", "paper"]),
])
def test_lookup(data, text, surface, lemma, meanings):
    assert word(f"<p>{text}</p>", surface) == (surface, lemma, meanings)


@pytest.mark.parametrize("text,step", [
    ("Die Haustüren sind alt.", ["Haus + Tür", "compound: die, plural Haustüren"]),
    ("Die Hauspapiere sind alt.", ["Haus + Papier", "compound: das, plural Hauspapiere"]),
    ("Das Tür-Haus ist alt.", ["Tür + Haus", "compound: das, plural Tür-Häuser"]),
])
def test_compound_has_the_article_of_its_last_part(data, text, step):
    lexicon, _ = load(importer.import_book(make_epub({"a": f"<p>{text}</p>"}, language="de")))
    assert [w["f"] for w in lexicon["words"] if w["f"]] == [[step]]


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


SENTENCE = "Der Mann rief seine Mutter gestern an."


@pytest.fixture
def book(data):
    # The page number in brackets needs no translation, and the license is not part of the book.
    return importer.import_book(make_epub({"a": f"<p>{SENTENCE} {'Leni ging. ' * 40}</p><p>[51]</p>",
                                           "b": '<div id="pg-footer"><p>This is a license.</p></div>'}, language="de"))


def test_translation_uses_the_german_prompt(book):
    stub = Stub()
    stub.answer = lambda n, text: {"id": n, "translation": "EN", "notes": [{"quote": "rief", "note": "a"}] if n == 1 else []}
    translate.start(book, True)
    translate.advance(stub.client(), book)
    [asked], requests = stub.names, stub.batches["msgbatch_1"]
    assert "Leni (40 times)" in asked["messages"][0]["content"] and "Mutter" not in asked["messages"][0]["content"].split("\n\n")[1].split(", for example")[0]
    assert len(requests) == 2  # 30 and 11
    system = requests[0]["params"]["system"]
    assert "the German book" in system and "CEFR level B1" in system and "Japanese" not in system and "JLPT" not in system and '"Leni"' in system
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM translation WHERE book = ?", (book,)).fetchone() == (41,)
        assert not translate._missing(con, book)
        [first, *_] = translate.for_reader(con, book)[0]
    assert first == [0, len(SENTENCE), "EN", [["rief", "a", 9]]]


def test_batch_file_of_an_agent_has_the_german_rules(book):
    spec = importlib.util.spec_from_file_location("client", CLIENT)
    client = importlib.util.module_from_spec(spec)
    with pytest.raises(SystemExit):  # it is a script, and pytest gives it no command that it knows
        spec.loader.exec_module(client)
    with db.connect() as con:
        batch = exchange.next_batch(con, book, 2)
        assert exchange.load(con, book, batch.replace(SENTENCE, f"{SENTENCE}\n> EN"))["saved"] == 1
    rules = client.rules(batch)
    assert "CEFR level B1" in rules and "German sentence" in rules
    assert not [word for word in ("JLPT", "Japanese", "{") if word in rules]


def test_a_quote_is_a_whole_word():
    assert translate.find_quote("an", SENTENCE) == SENTENCE.rindex("an")
    assert translate.find_quote("an", "Der Mann ging.") == -1
    assert translate.find_quote("本", "猫が本を読んだ。") == 2
    assert translate.find_quote("Tシャツ", "赤いTシャツを着た。") == 2


def test_first_estimate_depends_on_the_language(book):
    japanese = importer.import_book(make_epub({"a": "<p>猫が本を読んだ。</p>"}))
    with db.connect() as con:
        def dollars(b):
            e = translate.estimate(con, b, True)
            return e["low"] / sum(len(r[2]) for r in translate._missing(con, b))
        assert dollars(book) < dollars(japanese)
        # A measured Japanese job says nothing about German.
        con.execute("""INSERT INTO job (book, model, notes, state, wanted, updated, characters, input_tokens, output_tokens)
            VALUES (?, ?, 1, 'done', '[]', 1, 10, 10, 10)""", (japanese, translate.MODEL))
        assert translate.estimate(con, japanese, True)["measured"] and not translate.estimate(con, book, True)["measured"]


def learn(con, lemma, time, book=None, entries=()):
    context = {"book": book, "section": 0, "begin": 9, "end": 13, "entries": list(entries)} if book else None
    sync.save(con, "me", sync.Changes(words=[{"lemma": lemma, "status": "learning", "time": time, "context": context}]))


def test_cards(book):
    with db.connect() as con:
        dictionary = wiktionary.Dictionary(con)
        learn(con, "de:anrufen", 1, book, dictionary.find("anrufen"))
        learn(con, "de:Haustür", 2, book, [*dictionary.find("Haus"), *dictionary.find("Tür")])
        learn(con, "de:Haus", 3)
        learn(con, "猫", 4)
        con.execute("INSERT INTO translation VALUES (?, 0, 0, ?, 'The man called.', '[]', 'm')", (book, SENTENCE))
        verb, compound, noun, cat = anki.cards(con, "me")
        deck = zipfile.ZipFile(io.BytesIO(anki.deck(con, "me")))
    assert (verb["Word"], verb["Reading"], verb["Translation"]) == ("anrufen", "ruft an, rief an, angerufen", "The man called.")
    assert "Der Mann <b>rief</b> seine" in verb["Sentence"]
    assert (compound["Word"], compound["Reading"]) == ("Haustür", "die, plural Haustüren")
    assert all(x in compound["Meaning"] for x in ('<div lang="de">Haus</div>', "house", '<div lang="de">Tür</div>', "door"))
    assert noun["Reading"] == "das, plural Häuser" and "house" in noun["Meaning"]
    assert cat["Word"] == "猫" and cat["Reading"] == "ねこ"
    path = db.DATA / "cards.db"
    path.write_bytes(deck.read("collection.anki2"))
    collection = sqlite3.connect(path)
    decks = {d["name"]: int(i) for i, d in json.loads(collection.execute("SELECT decks FROM col").fetchone()[0]).items()}
    assert dict(collection.execute("SELECT did, count(*) FROM cards GROUP BY did")) == {decks["Yomilamp"]: 1, decks["Yomilamp German"]: 3}


def test_dictionary_update_keeps_the_ids_of_entries(data):
    with db.connect() as con:
        old = dict(con.execute("SELECT data, id FROM wk_entry"))
        items = list(wiktionary.parse(data / "german.jsonl.gz"))
        new = json.dumps({"k": ["Aal"], "r": [], "s": [{"p": ["noun"], "m": [], "g": ["eel"]}], "h": ""})
        wiktionary.load(con, [(new, "Aal", "noun", set(), [], True), *items], least=1)
        assert dict(con.execute("SELECT data, id FROM wk_entry")).items() > old.items()
        assert all(i < 2 ** 53 for i in old.values())  # JavaScript has no exact numbers above this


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
    with pytest.raises(ValueError, match="damaged"), db.connect() as con:
        wiktionary.load(con, [(json.dumps({"k": ["x"]}), "x", "noun", set(), [], True)])
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM wk_form WHERE form = 'Haus'").fetchone() == (1,)

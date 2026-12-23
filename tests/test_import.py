import gzip
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from conftest import make_epub

from yomilamp import db, importer
from yomilamp.annotate import furigana, remove
from yomilamp.epub import BadBook, X, parse_xml
from yomilamp.tokens import sentences


def load(book_id):
    folder = db.book_dir(book_id)
    lexicon = json.loads(gzip.decompress((folder / "lexicon.json.gz").read_bytes()))
    with zipfile.ZipFile(folder / "annotated.epub") as z:
        return lexicon, {n: z.read(n) for n in z.namelist()}


def printed(root):
    """The text and the furigana of a page, without what the import added."""
    for ruby in list(root.iter(X + "ruby")):
        if ruby.get("class") == "yl-gen":
            for rt in list(ruby):
                remove(rt)
    body = root.find(X + "body")
    return "".join(body.itertext()), ["".join(r.itertext()) for r in body.iter(X + "ruby") if r.get("class") != "yl-gen"]


def matches(lexicon, surface):
    word = next(w for w in lexicon["words"] if w["s"] == surface)
    return [[lexicon["entries"][str(i)]["s"][0]["g"][0] for i in ids] for _, _, ids in word["m"]]


def test_words_get_entries_and_furigana(data):
    lexicon, files = load(importer.import_book(make_epub({"a": "<p>猫が本を読んだ。</p>"})))
    page = files["OPS/a.xhtml"].decode()
    assert '<ruby class="yl-gen">読<rt>よ</rt></ruby>んだ</span>' in page
    assert matches(lexicon, "読んだ") == [["to read"]]
    assert lexicon["parts"] == [[0, 0]]


def test_longest_phrase_comes_first_and_shorter_ones_stay(data):
    lexicon, _ = load(importer.import_book(make_epub({"a": "<p>猫に気が付いた。</p>"})))
    assert matches(lexicon, "付いた") == [["to notice"], ["to be attached"]]
    assert matches(lexicon, "気") == [["to notice"], ["spirit"]]


def test_negative_phrase_matches_through_its_ending(data):
    lexicon, _ = load(importer.import_book(make_epub({"a": "<p>読む訳には行かなかった。</p>"})))
    assert matches(lexicon, "行かなかった")[0] == ["cannot afford to"]


def test_short_kana_do_not_match_unrelated_words(data):
    lexicon, _ = load(importer.import_book(make_epub({"a": "<p>猫がいる。</p>"})))
    assert ["harm"] not in matches(lexicon, "が")


def test_reading_chooses_between_entries(data):
    lexicon, _ = load(importer.import_book(make_epub({"a": "<p>本を開く。</p>"})))
    word = next(w for w in lexicon["words"] if w["s"] == "開く")
    first = lexicon["entries"][str(word["m"][0][2][0])]["r"][0]
    assert first == word["r"]


BODY = ('<h1 id="top">一</h1><div id="box"><p>　<ruby>吾輩<rt>わがはい</rt></ruby>は<em>猫で</em>ある。&nbsp;名前は<br/>まだ無い。</p>'
        '<p>一番<ruby>獰悪<rt>どうあく</rt></ruby>な種族であったそうだ。<img src="x.png" alt=""/></p></div><ul><li>猫<ul><li>本</li></ul>後</li></ul>') * 6 + '<p id="end">終り。</p>'


@pytest.mark.parametrize("size", [5, 20, 100, 2000])
def test_printed_text_and_furigana_never_change(data, monkeypatch, size):
    """Criterion 6, for each way to split the chapter."""
    from yomilamp.annotate import Annotator
    real = Annotator.__init__
    monkeypatch.setattr(Annotator, "__init__", lambda self, d: real(self, d, None, size))
    original = printed(parse_xml(f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{BODY}</body></html>'.encode()))
    lexicon, files = load(importer.import_book(make_epub({"a": BODY})))
    names = ["OPS/a.xhtml"] + [f"OPS/a~{n}.xhtml" for n in range(2, len(lexicon["parts"]) + 1)]
    pages = [parse_xml(files[n]) for n in names]
    texts = [printed(p) for p in pages]
    assert "".join(t for t, _ in texts) == original[0]
    assert sum((r for _, r in texts), []) == original[1]
    assert sum(len(list(p.iter(X + "img"))) for p in pages) == 6
    assert (len(pages) > 1) == (size < 2000)
    # The link in the table of contents follows its target into the last part.
    assert names[-1].split("/")[1].replace("~", "%7E") + "#end" in files["OPS/nav.xhtml"].decode().replace("~", "%7E")
    # Each word position points at the same text as in the original.
    for (_, start), page in zip(lexicon["parts"], pages):
        offsets = [int(s.get("data-o")) for s in page.iter(X + "span")]
        assert offsets == sorted(offsets) and all(o >= start for o in offsets)


def test_long_paragraph_splits_at_a_sentence(data, monkeypatch):
    from yomilamp.annotate import Annotator
    real = Annotator.__init__
    monkeypatch.setattr(Annotator, "__init__", lambda self, d: real(self, d, None, 30))
    body = '<p class="x">' + "<ruby>猫<rt>ねこ</rt></ruby>が本を読んだ。" * 30 + "</p>"
    lexicon, files = load(importer.import_book(make_epub({"a": body})))
    texts = [printed(parse_xml(v))[0] for k, v in files.items() if k.startswith("OPS/a")]
    assert len(texts) > 3 and all(t.endswith("。") for t in texts)
    assert sum(t.count("猫") for t in texts) == 30
    assert b"yl-continued" in files["OPS/a~2.xhtml"]


def test_sentences_are_stored_with_their_position(data):
    book = importer.import_book(make_epub({"a": "<p>猫が読む。本を読む。</p>", "b": "<p>気が付く。</p>"}))
    with db.connect() as con:
        assert con.execute("SELECT section, start, end, text FROM sentence WHERE book = ?", (book,)).fetchall() == [
            (0, 0, 5, "猫が読む。"), (0, 5, 10, "本を読む。"), (1, 0, 5, "気が付く。")]


@pytest.mark.parametrize("text,expected", [
    ("「行くよ。」と言った。帰る。", ["「行くよ。」と言った。", "帰る。"]),
    ("「行くよ。」彼は帰った。", ["「行くよ。」", "彼は帰った。"]),
    ("なぜ？！　分らん", ["なぜ？！", "分らん"]),
])
def test_sentence_ends(text, expected):
    assert [text[a:b] for a, b in sentences(text)] == expected


@pytest.mark.parametrize("surface,reading,expected", [
    ("読ん", "よん", [("読", "よ"), ("ん", None)]),
    ("引っ越し", "ひっこし", [("引", "ひ"), ("っ", None), ("越", "こ"), ("し", None)]),
    ("ねこ", "ねこ", None),
])
def test_furigana(surface, reading, expected):
    assert furigana(surface, reading) == expected


def test_drm_is_refused(data):
    enc = b'<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><EncryptedData xmlns="http://www.w3.org/2001/04/xmlenc#"><EncryptionMethod Algorithm="%s"/></EncryptedData></encryption>'
    with pytest.raises(BadBook, match="DRM"):
        importer.import_book(make_epub({"a": "<p>猫</p>"}, {"META-INF/encryption.xml": enc % b"http://www.w3.org/2001/04/xmlenc#aes128-cbc"}))
    importer.import_book(make_epub({"a": "<p>猫</p>"}, {"META-INF/encryption.xml": enc % b"http://www.idpf.org/2008/embedding"}))


@pytest.mark.parametrize("junk", [b"", b"hello", b"PK\x03\x04broken"])
def test_junk_is_refused(data, junk):
    with pytest.raises(BadBook):
        importer.import_book(junk)


def test_same_file_twice_is_one_book(data):
    book = make_epub({"a": "<p>猫</p>"})
    assert importer.import_book(book) == importer.import_book(book)
    with db.connect() as con:
        assert con.execute("SELECT count(*) FROM book").fetchone() == (1,)


def test_refresh_uses_the_new_dictionary_and_keeps_the_rest(data):
    from yomilamp import sync
    book = importer.import_book(make_epub({"a": "<p>猫が本を読んだ。</p>"}))
    broken = importer.import_book(make_epub({"b": "<p>本。</p>"}))
    old = (data / "books" / broken / "lexicon.json.gz").read_bytes()
    (data / "books" / broken / "original.epub").write_bytes(b"damaged")
    with db.connect() as con:
        sync.save(con, "me", sync.Changes(words=[{"lemma": "猫", "status": "known", "time": 1}],
                                          positions=[{"book": book, "section": 0, "offset": 2, "fraction": 0.5, "time": 1}]))
        con.execute("INSERT INTO translation VALUES (?, 0, 0, '猫が本を読んだ。', 'x', '[]', 'm')", (book,))
        con.execute("UPDATE jm_entry SET data = replace(data, '\"cat\"', '\"feline\"')")
        before = sync.state(con, "me"), con.execute("SELECT id, added FROM book").fetchall()
    assert [error is None for _, error in importer.refresh_books()] == [True, False]
    assert "feline" in gzip.decompress((data / "books" / book / "lexicon.json.gz").read_bytes()).decode()
    assert (data / "books" / broken / "lexicon.json.gz").read_bytes() == old
    with db.connect() as con:
        assert (sync.state(con, "me"), con.execute("SELECT id, added FROM book").fetchall()) == before
        assert con.execute("SELECT count(*) FROM sentence JOIN translation USING (book, section, start, text)").fetchone() == (1,)


def test_if_missing_keeps_an_installed_dictionary(data):
    env = {**os.environ, "YOMILAMP_DATA": str(data), "http_proxy": "http://127.0.0.1:9"}  # a download would fail
    command = [sys.executable, "-m", "yomilamp", "update-dictionary"]
    assert subprocess.run([*command, "--if-missing"], env=env, timeout=60).returncode == 0
    assert subprocess.run(command, env=env, timeout=60, capture_output=True).returncode != 0

"""Import stage 1: turn an uploaded EPUB into a readable, annotated book."""
import gzip
import hashlib
import json
import shutil

from . import db, kanji
from .annotate import Annotator
from .dictionary import Dictionary
from .epub import BadBook, Epub

POS = {"動詞": "verb", "形容詞": "adjective", "形状詞": "na-adjective", "名詞": "noun", "代名詞": "pronoun", "副詞": "adverb",
       "助詞": "particle", "助動詞": "auxiliary", "接続詞": "conjunction", "連体詞": "prenominal", "感動詞": "interjection",
       "接頭辞": "prefix", "接尾辞": "suffix", "記号": "symbol"}


def import_book(data: bytes) -> str:
    """Store the book and return its ID. The same file always gets the same ID."""
    book_id = hashlib.sha256(data).hexdigest()[:16]
    epub = Epub(data)
    with db.connect() as con:
        if not con.execute("SELECT 1 FROM jm_entry LIMIT 1").fetchone():
            raise BadBook("The dictionary is not installed. Run: uv run python -m yomilamp update-dictionary")
        dictionary = Dictionary(con)
        annotator = Annotator(dictionary)
        parts, index, sentences, characters = [], [], [], 0
        for n, section in enumerate(epub.sections):
            if section.root is None or epub.is_nav(n):
                parts.append([section.root])
                index.append([n, 0])
                continue
            chapter = annotator.chapter(section.root)
            parts.append(chapter.parts)
            index += [[n, start] for start in chapter.starts]
            sentences += [(book_id, n, a, b, text) for a, b, text in chapter.sentences]
            characters += chapter.length
        epub.replace(parts)
        entries = {i: dictionary.entry(i) for i in sorted(annotator.entries)}
        lexicon = {
            "parts": index,
            "words": [{"s": s, "r": r, "l": lemma, "p": POS.get(pos, ""), "f": steps, "m": matches}
                      for s, r, lemma, pos, steps, matches in annotator.records],
            "entries": entries,
            "kanji": kanji.explain(con, "".join([r[0] for r in annotator.records] + [k for e in entries.values() for k in e["k"]])),
        }

        target = db.book_dir(book_id)
        work = target.with_name(book_id + ".new")
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        (work / "original.epub").write_bytes(data)
        epub.write(work / "annotated.epub")
        text = json.dumps(lexicon, ensure_ascii=False, separators=(",", ":"))
        (work / "lexicon.json.gz").write_bytes(gzip.compress(text.encode(), 6))
        cover = epub.cover()
        if cover:
            (work / "cover").write_bytes(cover[1])

        con.execute("""INSERT INTO book (id, title, author, cover_type, characters) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET title = excluded.title, author = excluded.author,
            cover_type = excluded.cover_type, characters = excluded.characters""",
                    (book_id, epub.title, epub.author, cover and cover[0], characters))
        con.execute("DELETE FROM sentence WHERE book = ?", (book_id,))
        con.executemany("INSERT INTO sentence VALUES (?, ?, ?, ?, ?)", sentences)
        shutil.rmtree(target, ignore_errors=True)
        work.rename(target)
    return book_id


def refresh_books():
    """Import every book again from its original file, for example after a new dictionary.

    Yield (title, error or None) for each book. A book that fails keeps its old files.
    Positions, words, and translations do not depend on these files.
    """
    with db.connect() as con:
        books = con.execute("SELECT id, title FROM book ORDER BY added").fetchall()
    for book_id, title in books:
        try:
            import_book((db.book_dir(book_id) / "original.epub").read_bytes())
            yield title, None
        except Exception as e:  # noqa: BLE001 - one bad book must not stop the others
            yield title, e

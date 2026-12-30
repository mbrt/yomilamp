"""Import stage 1: turn an uploaded EPUB into a readable, annotated book."""
import gzip
import hashlib
import json
import shutil

from . import db, kanji, wiktionary
from .annotate import Annotator
from .dictionary import Dictionary
from .epub import BadBook, Epub
from .german import GermanAnnotator

def import_book(data: bytes) -> str:
    """Store the book and return its ID. The same file always gets the same ID."""
    book_id = hashlib.sha256(data).hexdigest()[:16]
    epub = Epub(data)
    with db.connect() as con:
        german = epub.language == "de"
        if not con.execute(f"SELECT 1 FROM {'wk_entry' if german else 'jm_entry'} LIMIT 1").fetchone():
            raise BadBook("The dictionary is not installed. Run: uv run python -m yomilamp update-dictionary")
        dictionary = wiktionary.Dictionary(con) if german else Dictionary(con)
        annotator = GermanAnnotator(dictionary) if german else Annotator(dictionary)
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
            "words": [{"s": s, "r": r, "l": lemma, "p": annotator.kinds.get(pos, ""), "f": steps, "m": matches}
                      for s, r, lemma, pos, steps, matches in annotator.records],
            "entries": entries,
            "kanji": kanji.explain(con, "".join([r[0] for r in annotator.records] + [k for e in entries.values() for k in e["k"]])),
        }
        if german:
            lexicon["language"] = "de"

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

        con.execute("""INSERT INTO book (id, title, author, cover_type, characters, language) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET title = excluded.title, author = excluded.author,
            cover_type = excluded.cover_type, characters = excluded.characters,
            language = excluded.language""",
                    (book_id, epub.title, epub.author, cover and cover[0], characters, "de" if german else "ja"))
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

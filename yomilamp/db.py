"""SQLite storage."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DATA = Path(os.environ.get("YOMILAMP_DATA", Path(__file__).resolve().parent.parent / "data"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jm_entry (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jm_form (
    form TEXT NOT NULL, entry INTEGER NOT NULL, kind INTEGER NOT NULL,
    PRIMARY KEY (form, entry)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS kanji (literal TEXT PRIMARY KEY, data TEXT NOT NULL) WITHOUT ROWID;
-- German, from Wiktionary.
CREATE TABLE IF NOT EXISTS wk_entry (id INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wk_form (
    form TEXT NOT NULL, entry INTEGER NOT NULL,
    PRIMARY KEY (form, entry)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS book (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL,
    cover_type TEXT, characters INTEGER NOT NULL, added TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    language TEXT NOT NULL DEFAULT 'ja'
);
-- section is the index of the chapter file in the original spine. start and end count
-- characters in its text without furigana, so they do not depend on how a book is split.
CREATE TABLE IF NOT EXISTS sentence (
    book TEXT NOT NULL REFERENCES book ON DELETE CASCADE,
    section INTEGER NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (book, section, start)
) WITHOUT ROWID;
-- Translations cost money. They depend on the text of the sentence and not on the book table,
-- so they survive a new import, and also deleting the book and adding it again.
CREATE TABLE IF NOT EXISTS translation (
    book TEXT NOT NULL, section INTEGER NOT NULL, start INTEGER NOT NULL, text TEXT NOT NULL,
    english TEXT NOT NULL, notes TEXT NOT NULL, model TEXT NOT NULL,
    PRIMARY KEY (book, section, start, text)
) WITHOUT ROWID;
-- The English spelling of the names in a book. It survives deleting the book, like the translations.
CREATE TABLE IF NOT EXISTS name (
    book TEXT NOT NULL, japanese TEXT NOT NULL, english TEXT NOT NULL,
    PRIMARY KEY (book, japanese)
) WITHOUT ROWID;
-- The last translation job of each book. See translate.py for the states.
CREATE TABLE IF NOT EXISTS job (
    book TEXT PRIMARY KEY REFERENCES book ON DELETE CASCADE,
    model TEXT NOT NULL, notes INTEGER NOT NULL, state TEXT NOT NULL, message TEXT,
    wanted TEXT NOT NULL, names TEXT, groups TEXT, batch TEXT, attempt INTEGER NOT NULL DEFAULT 1,
    sent INTEGER, tried INTEGER NOT NULL DEFAULT 0, updated INTEGER NOT NULL, characters INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0, output_tokens INTEGER NOT NULL DEFAULT 0,
    names_cost REAL NOT NULL DEFAULT 0 -- dollars, paid once for each book
);
-- The lemma of a German word starts with "de:", in all tables below.
-- time is when the reader made the change, in milliseconds. The latest change wins.
CREATE TABLE IF NOT EXISTS position (
    user TEXT NOT NULL, book TEXT NOT NULL REFERENCES book ON DELETE CASCADE,
    section INTEGER NOT NULL, offset INTEGER NOT NULL, fraction REAL NOT NULL, time INTEGER NOT NULL,
    PRIMARY KEY (user, book)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS word (
    user TEXT NOT NULL, lemma TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('unknown', 'learning', 'known')), time INTEGER NOT NULL,
    PRIMARY KEY (user, lemma)
) WITHOUT ROWID;
-- Where the reader marked a word as learning. It has its own copy of the title and the sentence,
-- so it survives when the book is deleted. begin and end are the place of the word.
CREATE TABLE IF NOT EXISTS saved (
    user TEXT NOT NULL, lemma TEXT NOT NULL, entries TEXT NOT NULL,
    book TEXT NOT NULL, title TEXT NOT NULL, section INTEGER NOT NULL, start INTEGER NOT NULL, text TEXT NOT NULL,
    begin INTEGER NOT NULL, end INTEGER NOT NULL,
    PRIMARY KEY (user, lemma)
) WITHOUT ROWID;
-- A word that the reader read past without a tap. Sightings in the same place count once.
CREATE TABLE IF NOT EXISTS sighting (
    user TEXT NOT NULL, lemma TEXT NOT NULL,
    book TEXT NOT NULL, section INTEGER NOT NULL, place INTEGER NOT NULL, time INTEGER NOT NULL,
    PRIMARY KEY (user, lemma, book, section, place)
) WITHOUT ROWID;
-- The last time that the reader tapped a word.
CREATE TABLE IF NOT EXISTS lookup (
    user TEXT NOT NULL, lemma TEXT NOT NULL, time INTEGER NOT NULL,
    PRIMARY KEY (user, lemma)
) WITHOUT ROWID;
"""


def _upgrade(db) -> None:
    """Add the columns that a database from an older version does not have."""
    if not any(column[1] == "language" for column in db.execute("PRAGMA table_info(book)")):
        try:
            db.execute("ALTER TABLE book ADD COLUMN language TEXT NOT NULL DEFAULT 'ja'")
        except sqlite3.OperationalError as e:
            if "duplicate column" not in str(e):  # another process was faster
                raise


@contextmanager
def connect():
    """Open the database. Commit on success, roll back on error."""
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "yomilamp.db", timeout=30)
    try:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        _upgrade(db)
        with db:
            yield db
    finally:
        db.close()


def book_dir(book_id: str) -> Path:
    return DATA / "books" / book_id

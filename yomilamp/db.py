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
CREATE TABLE IF NOT EXISTS book (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL,
    cover_type TEXT, characters INTEGER NOT NULL, added TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- section is the index of the chapter file in the original spine. start and end count
-- characters in its text without furigana, so they do not depend on how a book is split.
CREATE TABLE IF NOT EXISTS sentence (
    book TEXT NOT NULL REFERENCES book ON DELETE CASCADE,
    section INTEGER NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, text TEXT NOT NULL,
    PRIMARY KEY (book, section, start)
) WITHOUT ROWID;
"""


@contextmanager
def connect():
    """Open the database. Commit on success, roll back on error."""
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "yomilamp.db", timeout=30)
    try:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def book_dir(book_id: str) -> Path:
    return DATA / "books" / book_id

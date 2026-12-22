"""Word statuses, sightings, and positions of one user. The latest change wins.

An unknown word that the reader often passes without a tap is "probable": probably known.
This is computed from the sightings, never stored, so it cannot be mistaken for a choice of the reader.
"""
import html
import json
import re
import time
from collections import Counter
from typing import Annotated, Literal

from pydantic import BaseModel, Field

SIGHTINGS = 8  # in different places
DAYS = 3
PLACE = 1500  # characters, a few phone pages

Time = Annotated[int, Field(ge=0)]
Lemma = Annotated[str, Field(min_length=1, max_length=200)]


class Context(BaseModel):
    """Where the reader found a word, and the dictionary entries that the popup showed."""
    book: str
    section: Annotated[int, Field(ge=0)]
    begin: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=0)]
    entries: Annotated[list[int], Field(max_length=50)]


class WordChange(BaseModel):
    context: Context | None = None
    lemma: Lemma
    status: Literal["unknown", "learning", "known"]
    time: Time


class PositionChange(BaseModel):
    book: str
    section: Annotated[int, Field(ge=0)]
    offset: Annotated[int, Field(ge=0)]
    fraction: Annotated[float, Field(ge=0, le=1)]
    time: Time


class Lookup(BaseModel):
    lemma: Lemma
    time: Time


class PageRead(BaseModel):
    """A page, with the offset of each unknown word that the reader did not tap."""
    book: str
    section: Annotated[int, Field(ge=0)]
    words: Annotated[dict[Lemma, Annotated[int, Field(ge=0)]], Field(max_length=5000)]
    time: Time


class Changes(BaseModel):
    lookups: Annotated[list[Lookup], Field(max_length=200_000)] = []
    pages: Annotated[list[PageRead], Field(max_length=10_000)] = []
    words: Annotated[list[WordChange], Field(max_length=200_000)] = []
    positions: Annotated[list[PositionChange], Field(max_length=10_000)] = []


def now() -> int:
    return time.time_ns() // 1_000_000


def state(con, user: str) -> dict:
    words = con.execute("SELECT lemma, status FROM word WHERE user = ? AND status != 'unknown'", (user,))
    places = con.execute("SELECT book, section, offset, fraction, time FROM position WHERE user = ?", (user,))
    probable = con.execute("""SELECT lemma, 'probable' FROM sighting WHERE user = ?1 AND lemma NOT IN
        (SELECT lemma FROM word WHERE user = ?1 AND status != 'unknown')
        GROUP BY lemma HAVING count(*) >= ?2
        AND count(DISTINCT date(time / 1000, 'unixepoch', 'localtime')) >= ?3""", (user, SIGHTINGS, DAYS))
    return {"words": dict(words.fetchall() + probable.fetchall()),
            "positions": {b: {"section": s, "offset": o, "fraction": f, "time": t} for b, s, o, f, t in places}}


def save(con, user: str, changes: Changes) -> None:
    # A device whose clock is ahead must not win for ever.
    limit = now()
    con.executemany("""INSERT INTO word VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE
        SET status = excluded.status, time = excluded.time WHERE excluded.time >= word.time""",
                    [(user, w.lemma, w.status, min(w.time, limit)) for w in changes.words])
    # Keep the sentence only if this change won. If the import removed line breaks from the
    # sentence, the place of the word in it is unknown.
    con.executemany("""INSERT OR REPLACE INTO saved
        SELECT w.user, w.lemma, ?, s.book, b.title, s.section, s.start, s.text,
        CASE WHEN length(s.text) = s.end - s.start THEN ? ELSE s.start END, CASE WHEN length(s.text) = s.end - s.start THEN ? ELSE s.start END FROM word w, sentence s JOIN book b ON b.id = s.book
        WHERE w.user = ? AND w.lemma = ? AND w.time = ? AND s.book = ? AND s.section = ? AND s.start <= ? AND s.end > ?""",
                    [(json.dumps(c.entries), c.begin, c.end, user, w.lemma, min(w.time, limit), c.book, c.section, c.begin, c.begin)
                     for w in changes.words if w.status == "learning" and (c := w.context)])
    con.executemany("""INSERT INTO lookup VALUES (?, ?, ?)
        ON CONFLICT DO UPDATE SET time = max(time, excluded.time)""",
                    [(user, w.lemma, min(w.time, limit)) for w in changes.lookups])
    # A tap or a choice of the reader starts the count again.
    con.executemany("DELETE FROM sighting WHERE user = ? AND lemma = ? AND time <= ?",
                    [(user, w.lemma, min(w.time, limit)) for w in [*changes.words, *changes.lookups]])
    # A device can send old pages late, after a newer tap on another device.
    con.executemany("""INSERT INTO sighting SELECT ?1, ?2, ?3, ?4, ?5, ?6
        WHERE NOT EXISTS (SELECT 1 FROM lookup WHERE user = ?1 AND lemma = ?2 AND time >= ?6)
        AND NOT EXISTS (SELECT 1 FROM word WHERE user = ?1 AND lemma = ?2 AND time >= ?6)
        ON CONFLICT DO NOTHING""",
                    [(user, lemma, p.book, p.section, offset // PLACE, min(p.time, limit))
                     for p in changes.pages for lemma, offset in p.words.items()])
    # A device may send a position for a book that another device has deleted. Skip it.
    con.executemany("""INSERT INTO position SELECT ?, id, ?, ?, ?, ? FROM book WHERE id = ? ON CONFLICT DO UPDATE
        SET section = excluded.section, offset = excluded.offset, fraction = excluded.fraction, time = excluded.time
        WHERE excluded.time >= position.time""",
                    [(user, p.section, p.offset, p.fraction, min(p.time, limit), p.book) for p in changes.positions])


def _clean(field: str) -> str:
    """Remove what Anki adds: HTML, sounds, quotes, and furigana such as 読[よ]む."""
    field = html.unescape(re.sub(r"<[^>]*>|\[[^\]]*\]", "", field))
    return re.sub(r"[\s\"]", "", field)


def import_known(con, user: str, text: str) -> dict:
    """Mark the words of a list as known. Words that the reader is learning keep their status."""
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    rows = [[_clean(f) for f in re.split(r"[\t;,]", line)] for line in lines]

    def in_dictionary(word):
        return word and con.execute("SELECT 1 FROM jm_form WHERE form = ? LIMIT 1", (word,)).fetchone()

    # The word can be in any field of an export, so use the field that has the most dictionary words.
    found = [{n: f for n, f in enumerate(row) if in_dictionary(f)} for row in rows]
    votes = Counter(n for row in found for n in row)
    best = max(votes, key=lambda n: (votes[n], -n)) if votes else 0
    words = {row[best] for row in found if best in row}
    before = con.total_changes
    con.executemany("""INSERT INTO word VALUES (?, ?, 'known', ?) ON CONFLICT DO UPDATE
        SET status = 'known', time = excluded.time WHERE word.status = 'unknown'""",
                    [(user, w, now()) for w in words])
    return {"added": con.total_changes - before, "skipped": sum(best not in row for row in found)}

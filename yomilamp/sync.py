"""Word statuses and positions of one user. The latest change wins."""
import html
import re
import time
from collections import Counter
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Time = Annotated[int, Field(ge=0)]


class WordChange(BaseModel):
    lemma: Annotated[str, Field(min_length=1, max_length=200)]
    status: Literal["unknown", "learning", "known"]
    time: Time


class PositionChange(BaseModel):
    book: str
    section: Annotated[int, Field(ge=0)]
    offset: Annotated[int, Field(ge=0)]
    fraction: Annotated[float, Field(ge=0, le=1)]
    time: Time


class Changes(BaseModel):
    words: Annotated[list[WordChange], Field(max_length=200_000)] = []
    positions: Annotated[list[PositionChange], Field(max_length=10_000)] = []


def now() -> int:
    return time.time_ns() // 1_000_000


def state(con, user: str) -> dict:
    words = con.execute("SELECT lemma, status FROM word WHERE user = ? AND status != 'unknown'", (user,))
    places = con.execute("SELECT book, section, offset, fraction, time FROM position WHERE user = ?", (user,))
    return {"words": dict(words.fetchall()),
            "positions": {b: {"section": s, "offset": o, "fraction": f, "time": t} for b, s, o, f, t in places}}


def save(con, user: str, changes: Changes) -> None:
    # A device whose clock is ahead must not win for ever.
    limit = now()
    con.executemany("""INSERT INTO word VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE
        SET status = excluded.status, time = excluded.time WHERE excluded.time >= word.time""",
                    [(user, w.lemma, w.status, min(w.time, limit)) for w in changes.words])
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

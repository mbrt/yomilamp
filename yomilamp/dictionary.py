"""JMdict: download, import, and lookup.

JMdict is the property of the Electronic Dictionary Research and Development Group and is
used under its licence, CC BY-SA 4.0: https://www.edrdg.org/edrdg/licence.html
"""
import gzip
import json
import re
import urllib.request
from functools import lru_cache
from pathlib import Path

from lxml import etree

URL = "http://ftp.edrdg.org/pub/Nihongo/JMdict_e.gz"

KANJI, KANA, KANA_OF_KANJI = 0, 1, 2  # kinds of form; the last is a reading of a word usually in kanji


def download(url: str, target: Path) -> None:
    part = target.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=60) as r, part.open("wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    part.replace(target)


def parse(path: Path):
    """Yield (id, data, [(form, kind)]) for each entry."""
    with gzip.open(path, "rt", encoding="utf-8") as f:
        text = f.read()
    # Keep the short codes such as v5k. The rules use them, and the page shows its own labels.
    text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\w+);)([\w-]+);", r"\1", text[text.index("<JMdict>"):])
    for _, e in etree.iterparse(_Bytes(text), tag="entry"):
        kebs = [k.findtext("keb") for k in e.iterfind("k_ele")]
        rebs = [r.findtext("reb") for r in e.iterfind("r_ele")]
        common = e.find("k_ele/ke_pri") is not None or e.find("r_ele/re_pri") is not None
        senses, pos = [], []
        for s in e.iterfind("sense"):
            pos = [p.text for p in s.iterfind("pos")] or pos  # an empty list means "as before"
            senses.append({"p": pos, "m": [m.text for m in s.iterfind("misc")],
                           "g": [g.text for g in s.iterfind("gloss") if g.text]})
        in_kana = not kebs or "uk" in senses[0]["m"]
        forms = dict.fromkeys(rebs, KANA if in_kana else KANA_OF_KANJI) | dict.fromkeys(kebs, KANJI)
        yield int(e.findtext("ent_seq")), {"k": kebs, "r": rebs, "s": senses, "c": common}, forms.items()
        e.clear()
        while e.getprevious() is not None:
            del e.getparent()[0]


class _Bytes:
    """Feed a string to iterparse without a second full copy."""

    def __init__(self, text):
        self.text, self.pos = text, 0

    def read(self, n):
        chunk = self.text[self.pos:self.pos + n]
        self.pos += n
        return chunk.encode()


def load(db, path: Path) -> int:
    """Replace the dictionary in the database. Return the number of entries."""
    # Read the whole file first. The first change locks the database for all other writers.
    entries, rows = [], []
    for id_, data, forms in parse(path):
        entries.append((id_, json.dumps(data, ensure_ascii=False)))
        rows += [(form, id_, kind) for form, kind in forms]
    if len(entries) < 100_000:
        raise ValueError(f"JMdict has only {len(entries)} entries. The download is probably damaged.")
    rows.sort()  # the order of the table, which is much faster to write
    db.execute("DELETE FROM jm_form")
    db.execute("DELETE FROM jm_entry")
    db.executemany("INSERT INTO jm_entry VALUES (?, ?)", entries)
    db.executemany("INSERT OR IGNORE INTO jm_form VALUES (?, ?, ?)", rows)
    return len(entries)


class Dictionary:
    """Cached lookups for one import."""

    def __init__(self, db):
        self.db = db
        self.find = lru_cache(maxsize=None)(self._find)
        self.entry = lru_cache(maxsize=None)(self._entry)

    def _find(self, form: str) -> tuple[tuple[int, int], ...]:
        """Return (entry id, kind) for each entry that has this form."""
        return tuple(self.db.execute("SELECT entry, kind FROM jm_form WHERE form = ?", (form,)))

    def _entry(self, id_: int) -> dict:
        return json.loads(self.db.execute("SELECT data FROM jm_entry WHERE id = ?", (id_,)).fetchone()[0])

    def find_entry(self, id_: int) -> dict | None:
        """An entry that a newer dictionary may have removed."""
        row = self.db.execute("SELECT data FROM jm_entry WHERE id = ?", (id_,)).fetchone()
        return json.loads(row[0]) if row else None

    def pos(self, id_: int) -> set[str]:
        return {p for s in self.entry(id_)["s"] for p in s["p"]}

    def is_godan(self, form: str) -> bool:
        return any(p.startswith("v5") for i, _ in self.find(form) for p in self.pos(i))

    def is_common(self, form: str) -> bool:
        return any(self.entry(i)["c"] for i, _ in self.find(form))

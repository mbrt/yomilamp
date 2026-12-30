"""German words from the English Wiktionary: import and lookup.

Wiktextract makes the file from Wiktionary, whose text is under CC BY-SA 4.0: https://kaikki.org/dictionary/German/
"""
import gzip
import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

URL = "https://kaikki.org/dictionary/German/kaikki.org-dictionary-German.jsonl.gz"

SKIP_POS = {"character", "symbol", "punct", "suffix", "interfix", "infix", "circumfix", "romanization"}
SKIP_FORMS = {"table-tags", "inflection-template", "class", "auxiliary"}
ARTICLES = {"m": "der", "f": "die", "n": "das"}
MISC = {"archaic", "colloquial", "derogatory", "slang", "vulgar", "obsolete", "dated", "rare", "formal", "literary", "Austrian", "Switzerland", "regional"}


def _head(word: str, pos: str, entry: dict) -> str:
    """What a learner needs to use the word: the article and the plural, or the forms of a verb."""
    forms = [(f["form"], set(f.get("tags", []))) for f in entry.get("forms", []) if "source" not in f]

    def first(*tags):
        return next((form for form, has in forms if has == set(tags)), None)

    if pos == "noun":
        shown = (entry.get("head_templates") or [{}])[0].get("expansion", "")
        genders = re.match(r"((?:[mfn]\b(?: or |, )?)+)", shown.removeprefix(word).strip())
        articles = "/".join(ARTICLES[g] for g in dict.fromkeys(re.findall(r"[mfn]", genders[1]))) if genders else ""
        plural = first("plural")
        return ", ".join(filter(None, [articles, plural and plural != "-" and f"plural {plural}"]))
    if pos == "verb":
        parts = [first("present", "singular", "third-person"), first("past"), first("participle", "past")]
        return ", ".join(filter(None, parts))
    if pos == "adj":
        return ", ".join(filter(None, [first("comparative"), first("superlative")]))
    return ""


def _separated(form: str, word: str) -> bool:
    """rief an, for anrufen. Other forms of two words, such as werde anrufen, are of no use for lookup."""
    prefix = form.split(" ")[-1]
    return form.count(" ") == 1 and word.startswith(prefix) and len(word) > len(prefix) + 2


def parse(path: Path):
    """Yield (JSON for the popup, word, part of speech, forms, base words, has a meaning of its own) for each entry.

    An entry with base words says that the word is a form of them. It can also have a meaning of its own:
    Papiere is the plural of Papier, and it means documents.
    """
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            word, pos = e.get("word"), e.get("pos")
            if not word or pos in SKIP_POS:
                continue
            own, others, bases, plural_of = [], [], [], []
            for s in e.get("senses", []):
                of = (s.get("form_of") or []) + (s.get("alt_of") or [])
                bases += [b["word"] for b in of]
                if pos == "noun" and "plural" in s.get("tags", []):
                    plural_of += [b["word"] for b in s.get("form_of") or []]
                if s.get("glosses"):
                    (others if of else own).append({"p": [pos], "m": [t for t in s.get("tags", []) if t in MISC], "g": [s["glosses"][-1]]})
            if not own and not others:
                continue
            forms = {f["form"] for f in e.get("forms", []) if not SKIP_FORMS & set(f.get("tags", []))}
            forms = {f for f in forms if " " not in f or pos == "verb" and _separated(f, word)}
            data = {"k": [word], "r": [], "s": own or others, "h": _head(word, pos, e)}
            yield json.dumps(data, ensure_ascii=False), word, pos, forms, plural_of if own else bases, bool(own)


def load(db, items, least: int = 50_000) -> int:
    """Replace the dictionary in the database with these items of parse. Return the number of entries."""
    # A temporary table does not lock the database for other writers while the long file is read.
    db.execute("CREATE TEMP TABLE new_form (form TEXT NOT NULL, entry INTEGER NOT NULL)")
    entries, ids, later = [], {}, []

    def add(data, word, pos, forms):
        # Saved words keep the ID of an entry, so an update of the dictionary must not change it.
        key = f"{word} {pos} {len(ids.get((word, pos), []))}"
        id_ = int.from_bytes(hashlib.sha256(key.encode()).digest()[:6])  # small enough for JavaScript
        entries.append((id_, data))
        ids.setdefault((word, pos), []).append(id_)
        db.executemany("INSERT INTO new_form VALUES (?, ?)", [(f, id_) for f in forms | {word}])

    for data, word, pos, forms, bases, own in items:
        if own or not bases:
            add(data, word, pos, forms)
        if bases:
            later.append((data, word, pos, forms, bases, own))
    base_of = {}
    for _, word, pos, _, bases, _ in later:
        base_of.setdefault((word, pos), []).extend(bases)
    for data, word, pos, forms, bases, own in later:
        # vergoldeten is a form of vergoldet, which is a form of vergolden.
        targets = {i for base in bases for b in (base, *base_of.get((base, pos), ())) for i in ids.get((b, pos), ())}
        if targets:
            db.executemany("INSERT INTO new_form VALUES (?, ?)", [(word, i) for i in targets])
        elif not own:
            add(data, word, pos, forms)  # such as im, a form of "in dem"
    if len(entries) < least:
        raise ValueError(f"Wiktionary has only {len(entries)} German entries. The download is probably damaged.")
    db.execute("DELETE FROM wk_form")
    db.execute("DELETE FROM wk_entry")
    db.executemany("INSERT INTO wk_entry VALUES (?, ?)", entries)
    db.execute("INSERT OR IGNORE INTO wk_form SELECT form, entry FROM new_form ORDER BY form, entry")
    db.execute("DROP TABLE new_form")
    return len(entries)


class Dictionary:
    """Cached lookups for one import."""

    def __init__(self, db):
        self.db = db
        self.find = lru_cache(maxsize=None)(self._find)
        self.entry = lru_cache(maxsize=None)(self._entry)

    def _find(self, form: str) -> tuple[int, ...]:
        return tuple(i for i, in self.db.execute("SELECT entry FROM wk_form WHERE form = ?", (form,)))

    def _entry(self, id_: int) -> dict:
        return json.loads(self.db.execute("SELECT data FROM wk_entry WHERE id = ?", (id_,)).fetchone()[0])

    def find_entry(self, id_: int) -> dict | None:
        """An entry that a newer dictionary may have removed."""
        row = self.db.execute("SELECT data FROM wk_entry WHERE id = ?", (id_,)).fetchone()
        return json.loads(row[0]) if row else None

    def pos(self, id_: int) -> str:
        return self.entry(id_)["s"][0]["p"][0]

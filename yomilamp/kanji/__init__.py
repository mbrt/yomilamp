"""Kanji: meanings and readings from KANJIDIC2, parts from KanjiVG, and stories from Kanji Koohii.

KANJIDIC2 is updated with JMdict. The other two are files here, see README.md for their licences.
"""
import gzip
import json
import re
from functools import cache
from pathlib import Path

from lxml import etree

URL = "https://www.edrdg.org/kanjidic/kanjidic2.xml.gz"
STORIES = 2  # Koohii asks for at most three, with a link to the others
RADICAL = re.compile(r"^(.+?) radical\b.*\(no?\..*")  # for example "samurai radical (no. 33)"
# Parts that KANJIDIC2 does not have.
NAMES = {"㑒": "together", "戋": "small", "夗": "curl up", "桼": "lacquer", "巜": "stream", "𣶒": "abyss", "劦": "join forces", "冎": "bone",
         "𢆶": "threads", "𠂇": "left hand", "堇": "clay", "豖": "tethered pig", "壴": "drum", "𦥑": "two hands", "𢛳": "virtue", "亩": "field ridge",
         "乡": "village", "𥁕": "warm", "龰": "foot", "㐭": "granary", "⺶": "sheep", "殸": "chime stone", "甶": "ghost's head", "𣥂": "step"}


def parse(path: Path):
    """Yield (kanji, data) for each character with an English meaning."""
    with gzip.open(path) as f:
        for _, c in etree.iterparse(f, tag="character"):
            meanings = [m.text for m in c.iterfind(".//meaning") if not m.get("m_lang") and m.text]
            if meanings:
                names = [m[1] for text in meanings if (m := RADICAL.match(text))]
                meanings = list(dict.fromkeys(RADICAL.sub(r"\1", text) for text in meanings))
                readings = {kind: list(dict.fromkeys(r.text.strip("-") for r in c.iterfind(f".//reading[@r_type='{kind}']"))) for kind in ("ja_on", "ja_kun")}
                yield c.findtext("literal"), {"m": meanings, "name": names[0] if names else ", ".join(meanings[:2]),
                                              "on": readings["ja_on"], "kun": readings["ja_kun"], "strokes": int(c.findtext("misc/stroke_count"))}
            c.clear()


def load(db, path: Path) -> int:
    """Replace the kanji in the database. Return their number."""
    rows = [(kanji, json.dumps(data, ensure_ascii=False)) for kanji, data in parse(path)]
    if len(rows) < 5_000:
        raise ValueError(f"KANJIDIC2 has only {len(rows)} kanji. The download is probably damaged.")
    db.execute("DELETE FROM kanji")
    db.executemany("INSERT INTO kanji VALUES (?, ?)", rows)
    return len(rows)


@cache
def _file(name: str) -> dict:
    return json.loads((Path(__file__).parent / name).read_text("utf-8"))


def explain(db, text: str) -> dict[str, dict]:
    """What the reader can open from the kanji in the text: these kanji, their parts, the parts of those, and so on."""
    parts, stories, found, todo = _file("parts.json"), _file("stories.json"), {}, set(text)
    while todo:
        kanji = todo.pop()
        row = db.execute("SELECT data FROM kanji WHERE literal = ?", (kanji,)).fetchone()
        data = json.loads(row[0]) if row else {"name": NAMES[kanji]} if kanji in NAMES else {}
        data |= {k: v for k, v in (("parts", parts.get(kanji)), ("stories", stories.get(kanji, [])[:STORIES])) if v}
        if data:
            found[kanji] = data
            todo |= set(data.get("parts", [])) - found.keys()
    return dict(sorted(found.items()))

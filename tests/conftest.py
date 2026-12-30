import gzip
import io
import zipfile

import pytest

from yomilamp import db, wiktionary

ENTRIES = [
    # id, kanji forms, kana forms, part of speech, meaning, usually in kana
    (1, ["読む"], ["よむ"], "v5m", "to read", False),
    (2, ["気が付く", "気がつく"], ["きがつく"], "exp v5k", "to notice", False),
    (3, ["気"], ["き"], "n", "spirit", False),
    (4, ["付く"], ["つく"], "v5k", "to be attached", False),
    (5, ["本"], ["ほん"], "n", "book", False),
    (6, ["猫"], ["ねこ"], "n", "cat", False),
    (7, ["訳には行かない"], ["わけにはいかない"], "exp adj-i", "cannot afford to", True),
    (8, ["害"], ["がい"], "n", "harm", False),
    (9, ["開く"], ["あく"], "v5k", "to open (by itself)", False),
    (10, ["開く"], ["ひらく"], "v5k", "to open, to unfold", False),
    (11, [], ["が"], "prt", "subject marker", True),
]
KANJI = {
    "読": {"m": ["read"], "name": "read", "on": ["ドク", "トク"], "kun": ["よ.む"], "strokes": 14},
    "売": {"m": ["sell"], "name": "sell", "on": ["バイ"], "kun": ["う.る"], "strokes": 7},
    "士": {"m": ["gentleman", "samurai"], "name": "samurai", "on": ["シ"], "kun": ["さむらい"], "strokes": 3},
}


def verb(word, gloss, forms):
    return {"word": word, "pos": "verb", "senses": [{"glosses": [gloss]}], "forms": [{"form": f, "tags": t.split()} for f, t in forms.items()]}


def form_of(word, pos, base):
    return {"word": word, "pos": pos, "senses": [{"glosses": [f"form of {base}"], "form_of": [{"word": base}]}]}


# Lines of the file from kaikki.org, with only what the import reads.
GERMAN = [
    verb("anrufen", "to call (by telephone)", {"ruft an": "present singular third-person", "rief an": "past", "angerufen": "participle past", "werde anrufen": "future"}),
    verb("rufen", "to shout", {"ruft": "present singular third-person", "rief": "past", "gerufen": "participle past"}),
    verb("machen", "to make", {"macht": "present singular third-person", "machte": "past", "gemacht": "participle past"}),
    verb("zumachen", "to close", {"machte zu": "past"}),
    verb("ausschlagen", "to refuse", {"schlug aus": "past"}),
    verb("schlagen", "to hit", {"schlug": "past"}),
    verb("gehen", "to go", {"ging": "past"}),
    verb("müssen", "must", {"musst": "present second-person singular"}),
    verb("vergolden", "to gild", {}),
    form_of("vergoldet", "verb", "vergolden"),
    form_of("vergoldeten", "verb", "vergoldet"),
    form_of("im", "contraction", "in dem"),
    {"word": "gar nicht", "pos": "adv", "senses": [{"glosses": ["not at all"]}]},
    {"word": "Haus", "pos": "noun", "senses": [{"glosses": ["house"]}], "forms": [{"form": "Häuser", "tags": ["plural"]}, {"form": "de-ndecl", "tags": ["inflection-template"]}],
     "head_templates": [{"expansion": "Haus n (strong, genitive Hauses, plural Häuser)"}]},
    {"word": "Tür", "pos": "noun", "senses": [{"glosses": ["door"]}], "forms": [{"form": "Türen", "tags": ["plural"]}], "head_templates": [{"expansion": "Tür f (genitive Tür)"}]},
    {"word": "Papier", "pos": "noun", "senses": [{"glosses": ["paper"]}], "forms": [{"form": "Papiere", "tags": ["plural"]}], "head_templates": [{"expansion": "Papier n (strong)"}]},
    {"word": "Papiere", "pos": "noun", "senses": [{"glosses": ["documents"]}, {"glosses": ["plural of Papier"], "tags": ["form-of", "plural"], "form_of": [{"word": "Papier"}]}]},
    {"word": "Mutter", "pos": "noun", "senses": [{"glosses": ["mother"]}]},
    {"word": "hinunter", "pos": "adv", "senses": [{"glosses": ["down"]}]},
]


@pytest.fixture
def data(tmp_path, monkeypatch):
    """An empty data folder with a small dictionary."""
    import json
    monkeypatch.setattr(db, "DATA", tmp_path)
    with db.connect() as con:
        for id_, kebs, rebs, pos, gloss, uk in ENTRIES:
            entry = {"k": kebs, "r": rebs, "s": [{"p": pos.split(), "m": ["uk"] if uk else [], "g": [gloss]}], "c": True}
            con.execute("INSERT INTO jm_entry VALUES (?, ?)", (id_, json.dumps(entry, ensure_ascii=False)))
            forms = [(k, 0) for k in kebs] + [(r, 1 if uk or not kebs else 2) for r in rebs]
            con.executemany("INSERT INTO jm_form VALUES (?, ?, ?)", [(f, id_, k) for f, k in forms])
        path = tmp_path / "german.jsonl.gz"
        path.write_bytes(gzip.compress("\n".join(map(json.dumps, GERMAN)).encode()))
        wiktionary.load(con, wiktionary.parse(path), least=1)
        for literal, data in KANJI.items():
            con.execute("INSERT INTO kanji VALUES (?, ?)", (literal, json.dumps(data, ensure_ascii=False)))
    return tmp_path


def make_epub(chapters: dict[str, str], extra: dict[str, bytes] | None = None, language: str = "", cover: bytes = b"") -> bytes:
    """A small EPUB 3 with a table of contents. Keys are file names, values are body markup."""
    page = ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><head><title>t</title></head><body>%s</body></html>')
    items = "".join(f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>' for n in chapters)
    refs = "".join(f'<itemref idref="{n}"/>' for n in chapters)
    toc = "".join(f'<li><a href="{n}.xhtml#end">{n}</a></li>' for n in chapters)
    files = {
        "META-INF/container.xml": '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                                  '<rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        "OPS/book.opf": '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                        '<dc:title>試験</dc:title><dc:creator>作者</dc:creator>' + (f'<dc:language>{language}</dc:language>' if language else '') + '</metadata><manifest>'
                        f'<item id="nav" properties="nav" href="nav.xhtml" media-type="application/xhtml+xml"/>{items}'
                        + ('<item id="cover" properties="cover-image" href="cover.png" media-type="image/png"/>' if cover else '') + '</manifest>'
                        f'<spine page-progression-direction="rtl">{refs}</spine></package>',
        "OPS/nav.xhtml": page % f'<nav epub:type="toc"><ol>{toc}</ol></nav>',
        **{f"OPS/{n}.xhtml": page % body for n, body in chapters.items()},
        **({"OPS/cover.png": cover} if cover else {}),
        **(extra or {}),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        # ZipInfo has a fixed date, so the same chapters always give the same file.
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")
        for name, content in files.items():
            z.writestr(zipfile.ZipInfo(name), content)
    return out.getvalue()

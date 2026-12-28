"""Build yomilamp/kanji/parts.json and stories.json. The results are committed, so only a change of the sources needs this.

    uv run python tools/build_kanji_data.py KANJIVG RTK

KANJIVG and RTK are clones of github.com/KanjiVG/kanjivg and github.com/hanhpp/rtk.
"""
import json
import re
import sys
from pathlib import Path

from lxml import etree, html

OUT = Path(__file__).resolve().parent.parent / "yomilamp" / "kanji"
KANJI = re.compile(r"[㐀-䶿一-鿿豈-﫿𠀀-𯿿]")
# KanjiVG writes some parts with characters that KANJIDIC2 does not have.
SAME = {"⻌": "辶", "⻖": "阝", "⻏": "阝", "⺨": "犭", "⺕": "彐", "⺤": "爫", "⻞": "食", "⺌": "小", "⺍": "小", "⺦": "丬", "⺗": "心", "⺷": "羊",
        "电": "電", "习": "羽", "亚": "亜", "处": "処", "兹": "茲", "夹": "夾", "㔾": "卩", "㠯": "以", "𩵋": "魚", "閒": "間", "显": "顕"}
FULL_FORM = {"氵": "水", "亻": "人", "扌": "手", "忄": "心", "犭": "犬", "灬": "火", "礻": "示", "衤": "衣", "刂": "刀", "艹": "艸", "爫": "爪",
             "攵": "攴", "辶": "辵", "罒": "网", "耂": "老", "𤣩": "玉", "飠": "食", "糹": "糸", "訁": "言", "丬": "爿", "𠆢": "人", "㣺": "心", "氺": "水"}


def attribute(group, name):
    return next((v for k, v in group.attrib.items() if etree.QName(k).localname == name and "kanjivg" in k), None)


def parts_of(group, whole):
    """The nearest parts that have a character of their own."""
    for g in group.iterfind("{*}g"):
        element = attribute(g, "element")
        if element and len(element) == 1 and element != whole:
            yield SAME.get(element, element)
        else:
            yield from parts_of(g, whole)


def kanjivg(clone: Path) -> dict[str, list[str]]:
    parts = {}
    for path in sorted((clone / "kanji").glob("?????.svg")):  # longer names are other ways to write a kanji
        kanji = chr(int(path.stem, 16))
        if KANJI.match(kanji):
            root = etree.parse(path).getroot().find("{*}g/{*}g")
            found = [p for p in dict.fromkeys(parts_of(root, kanji)) if p != kanji]
            if found:
                parts[kanji] = found
    return parts | {short: [full] for short, full in FULL_FORM.items()}


def koohii(clone: Path) -> dict[str, list]:
    """Only the stories. The files also have keywords and passages from Heisig's book, which are not free."""
    stories = {}
    for path in sorted(clone.glob("rtk*/*.md")):
        text = path.read_text("utf-8")
        kanji = re.search(r"^kanji: *(.)", text, re.M)[1]
        stories[kanji] = [story(*m) for m in re.findall(r"^\d+\) \[<a [^>]*>(.+?)</a>\] [\d-]+\((\d*)\): (.+)$", text, re.M)]
    return stories


def story(author: str, votes: str, markup: str) -> list:
    """The text keeps <em> for parts and <strong> for the meaning, and nothing else."""
    root = html.fragment_fromstring(markup, create_parent=True)
    etree.strip_tags(root, *{e.tag for e in root.iterdescendants()} - {"em", "strong"})
    text = (root.text or "") + "".join(f"<{e.tag}>{e.text_content()}</{e.tag}>{e.tail or ''}" for e in root)
    return [text.strip(), html.fromstring(author).text_content(), int(votes or 0)]


def best(stories: list) -> list:
    """All stories with votes, or else the first one."""
    stories = sorted(stories, key=lambda s: -s[2])
    return [s for s in stories if s[2]] or stories[:1]


def write(name: str, data: dict) -> None:
    lines = [f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(data.items()) if v]
    (OUT / name).write_text("{\n" + ",\n".join(lines) + "\n}\n", "utf-8")
    print(name, len(lines))


if __name__ == "__main__":
    vg, rtk = map(Path, sys.argv[1:])
    write("parts.json", kanjivg(vg))
    write("stories.json", {k: best(v) for k, v in koohii(rtk).items()})

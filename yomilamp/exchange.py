"""Translations as a Markdown file that a person or an agent can read, write, and import.

    # 草枕
    author: 夏目 漱石
    book: 6d4d4ed5eda3f612
    model: claude-opus-5-6

    ## Names
    - 那美: Nami

    ## 3:120
    山路を登りながら、こう考えた。
    > Climbing the mountain path, I thought this.
    - ながら: Shows that the thinking happens during the climb.

3:120 is the section and the start of the sentence, as in the sentence table. The text of the book is
optional in an import, and must be right if it is there. A line that starts with <!-- is ignored.
"""
import json
import re
from collections import Counter

from . import translate

BLOCK = re.compile(r"## (Names|\d{1,9}:\d{1,9})\s*")


class BadFile(Exception):
    pass


def _line(text: str) -> str:
    return " ".join(text.split())


# --- export ---

def _head(con, book: str) -> list[str]:
    title, author, language = con.execute("SELECT title, author, language FROM book WHERE id = ?", (book,)).fetchone()
    model = con.execute("""SELECT model FROM sentence JOIN translation USING (book, section, start, text) WHERE book = ?
        GROUP BY model ORDER BY count(*) DESC, model LIMIT 1""", (book,)).fetchone()
    lines = [f"# {_line(title)}"] + ([f"author: {_line(author)}"] if author else []) + [f"book: {book}"]
    lines += [f"language: {language}"] if language != "ja" else []
    lines += [f"model: {model[0]}"] if model else []
    names = translate.names(con, book)
    if names:
        lines += ["", "## Names"] + [f"- {japanese}: {_line(english)}" for japanese, english in sorted(names.items())]
    return lines


def export(con, book: str) -> str:
    """The whole book. A sentence without a translation has only its own text."""
    lines = _head(con, book)
    for section, start, text, english, notes in con.execute("""SELECT section, start, s.text, english, notes FROM sentence s
            LEFT JOIN translation t USING (book, section, start, text) WHERE s.book = ? ORDER BY section, start""", (book,)):
        lines += ["", f"## {section}:{start}", text]
        if english:
            lines.append(f"> {_line(english)}")
            lines += [f"- {quote}: {_line(note)}" for quote, note in json.loads(notes)]
    return "\n".join(lines) + "\n"


def next_batch(con, book: str, limit: int) -> str:
    """The next sentences without a translation. The sentences around them are comments, with their
    translations, so that the wording stays the same."""
    everything = translate._sentences(con, book)
    wanted = set(translate._missing(con, book)[:limit])
    english = {(section, start, text): _line(e) for section, start, text, e in con.execute(
        "SELECT section, start, text, english FROM translation WHERE book = ?", (book,))}
    shown = set()
    for n, item in enumerate(everything):
        if item in wanted:
            shown.update(range(max(0, n - translate.BEFORE), n + 1))  # also from the chapter before
            shown.update(i for i in range(n, min(len(everything), n + translate.AFTER + 1)) if everything[i][0] == item[0])
    lines = _head(con, book)
    for n in sorted(shown):
        section, start, text = everything[n]
        if everything[n] in wanted:
            lines += ["", f"## {section}:{start}", text]
        else:
            lines += ["", f"<!-- {text} -->"] + ([f"<!-- > {english[everything[n]]} -->"] if everything[n] in english else [])
    return "\n".join(lines) + "\n"


# --- import ---

def _blocks(text: str) -> tuple[dict, list[tuple[str, list[str]]]]:
    """The fields before the first block, and the lines of each block."""
    head, blocks = [], []
    for line in text.replace("\r\n", "\n").split("\n"):
        found = BLOCK.fullmatch(line)
        if found:
            blocks.append((found[1], []))
        elif line.strip() and not line.startswith("<!--"):
            (blocks[-1][1] if blocks else head).append(line.strip())
    fields = dict(re.split(r":\s*", line, maxsplit=1) for line in head if ":" in line and not line.startswith("#"))
    return fields, blocks


def _note(line: str, text: str) -> list[str] | None:
    """[quote, note]. The quote can contain a colon too, so it ends where the rest is not in the sentence."""
    for colon in re.finditer(r":\s+", line):
        quote, note = line[:colon.start()].strip(), line[colon.end():].strip()
        if quote and note and translate.find_quote(quote, text) >= 0:
            return [quote, note]
    return None


def _read(lines: list[str], text: str) -> tuple[str, list, list[str]]:
    """The translation, the notes, and what is wrong. A wrong note does not reject the translation."""
    if lines and lines[0] == text.strip():
        lines = lines[1:]
    english, notes, problems = [], [], []
    for line in lines:
        if line.startswith(">"):
            english.append(line[1:].strip())
        elif line.startswith("- "):
            note = _note(line[2:], text)
            if note:
                notes.append(note)
            else:
                problems.append(f"Note left out, because it does not start with a quote from the sentence and a colon: {line}")
        else:
            return "", [], [f"This line is not the text of the sentence, a translation (>), or a note (-): {line}"]
    result = _line(" ".join(english))
    if lines and not result:
        return "", [], ["The translation is missing."]
    return result, notes, problems


def load(con, book: str, text: str) -> dict:
    """Save the translations and the names in a file. A sentence without a translation keeps the one it has."""
    con.execute("BEGIN IMMEDIATE")
    if translate.is_active(con, book):
        raise translate.Busy
    fields, blocks = _blocks(text)
    if fields.get("book") != book:
        raise BadFile(f"This file is not for this book. It needs the line “book: {book}” before the first sentence.")
    model = fields.get("model") or "unknown"
    sentences = {f"{section}:{start}": (section, start, text) for section, start, text in translate._sentences(con, book)}
    old = {(section, start, text): (english, json.loads(notes)) for section, start, text, english, notes in con.execute(
        "SELECT section, start, text, english, notes FROM translation WHERE book = ?", (book,))}
    times = Counter(key for key, _ in blocks)
    names, rows, unchanged, problems = {}, [], 0, []
    for key, lines in blocks:
        if key == "Names":
            for line in lines:
                japanese, colon, english = line.removeprefix("- ").partition(": ")
                if line.startswith("- ") and colon and japanese.strip() and english.strip():
                    names[japanese.strip()] = english.strip()
                else:
                    problems.append({"sentence": key, "reason": f"This line is not “- name in the book: English”: {line}"})
            continue
        if key not in sentences or times[key] > 1:
            reason = "It is in the file more than once." if key in sentences else "The book has no sentence with this number."
            problems.append({"sentence": key, "reason": reason})
            continue
        item = sentences[key]
        english, notes, wrong = _read(lines, item[2])
        problems += [{"sentence": key, "reason": reason} for reason in wrong]
        if not english:
            continue
        before = old.get(item)
        if before and (_line(before[0]), [[q, _line(n)] for q, n in before[1]]) == (english, notes):
            unchanged += 1  # keep the name of the model that wrote it
        else:
            rows.append((book, *item, english, json.dumps(notes, ensure_ascii=False), model))
    con.executemany("INSERT OR REPLACE INTO translation VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    if names:
        translate.save_names(con, book, {**translate.names(con, book), **names})
    return {"saved": len(rows), "unchanged": unchanged, "problems": problems, "missing": len(translate._missing(con, book))}

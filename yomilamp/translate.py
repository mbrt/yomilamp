"""Import stage 2: translations and grammar notes, through the Claude Batch API.

A job moves through these states, and each step is saved before the next one starts:
    new      choose the sentences, and ask for the spelling of names
    sending  the batch may or may not exist at the API
    waiting  the batch exists; wait for its results
    done, failed
"""
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass

import anthropic
import httpx2

from . import db, german, wiktionary
from .tokens import Tokenizer

MODEL = os.environ.get("YOMILAMP_MODEL", "claude-opus-5-6")
EFFORT = "medium"
# Dollars per million tokens of input and output, in a batch. Checked on 2026-12-22.
PRICES = {"claude-opus-5-6": (2, 10), "claude-sonnet-5-6": (1, 5), "claude-haiku-5-5": (0.05, 0.25)}
MAX_TOKENS = 32_000  # the answer and the thinking
GROUP = 30  # sentences in one request
BEFORE, AFTER = 8, 4  # sentences of context
ATTEMPTS = 2
ACTIVE = ("new", "sending", "waiting")
POLL = 60  # seconds

PROMPT = """You translate the {language} book {title} by {author} into English for a learner who reads the original, and you add grammar notes.

Translation:
- Translate each numbered sentence on its own. Do not merge or skip sentences.
- Be faithful and natural. The reader uses the translation to understand the {language} sentence, so do not embellish.
- Spell names as in this list: {names}
- The text before and after the numbered sentences is only context. Do not translate it.

"""
NOTES = """Notes, for a reader at about JLPT level N3:
- Most sentences need no note. Write one only when the form or the word choice carries a meaning that the translation and a dictionary entry do not show. Write at most one note for a sentence, about its most useful point.
- Explain grammar from about N3 upward, nuance, word choice, and literary forms. Skip basic forms such as the て-form and the plain passive.
- Write one to three sentences in English. Explain why the form or the word is used here, not only what it is called.
- Copy `quote` exactly from the sentence, as short as possible.
- Use an empty list when there is no note."""
NOTES_GERMAN = """Notes, for a reader at about CEFR level B1:
- Most sentences need no note. Write one only when the form or the word choice carries a meaning that the translation and a dictionary entry do not show. Write at most one note for a sentence, about its most useful point.
- Explain grammar from about B1 upward, such as Konjunktiv I and II, modal particles (doch, ja, wohl, eben), long participle phrases before a noun, and unusual word order. Also explain nuance, word choice, idioms, and literary or old forms. Skip cases, basic tenses, the normal word order of a subordinate clause, and the plain passive.
- Write one to three sentences in English. Explain why the form or the word is used here, not only what it is called.
- Copy `quote` exactly from the sentence, as short as possible, and only whole words. For a separated verb such as "rief ... an", quote only the verb: "rief".
- Use an empty list when there is no note.
A number in brackets, such as [51], is a page number of the print edition. Leave it out of the translation."""
NO_NOTES = "Do not write notes. Always use an empty list for `notes`."


def _object(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _list(item):
    return {"type": "array", "items": item}


TEXT = {"type": "string"}
# An item that ends with a long text can end its list early, so the short quote comes after the note.
SCHEMA = _object(sentences=_list(_object(id={"type": "integer"}, translation=TEXT, notes=_list(_object(note=TEXT, quote=TEXT)))))


@dataclass(frozen=True)
class Language:
    name: str
    notes: str
    group_characters: int  # in one request
    # Tokens for each character: the input, the output with notes, and the output without notes. A guess.
    tokens: tuple[float, float, float]


LANGUAGES = {"ja": Language("Japanese", NOTES, 1500, (2.2, 1.4, 1)),
             "de": Language("German", NOTES_GERMAN, 4500, (0.6, 0.75, 0.5))}


def client() -> anthropic.Anthropic:
    # The SDK would repeat a request whose answer got lost, and a repeated batch costs twice.
    return anthropic.Anthropic(max_retries=0, timeout=120)


# --- what to translate ---

PAGE = re.compile(r"\[\d+\]")  # a page number in a German book


def language(con, book: str) -> Language:
    return LANGUAGES[con.execute("SELECT language FROM book WHERE id = ?", (book,)).fetchone()[0]]


def find_quote(quote: str, text: str) -> int:
    """Where the quote is in the sentence, or -1. A word in Latin letters must be whole: an is not in Mann."""
    letter = "[^\\W\\d_\u3040-\U0003ffff]"
    before = f"(?<!{letter})" if re.match(letter, quote) else ""
    after = f"(?!{letter})" if re.search(f"{letter}$", quote) else ""
    found = re.search(before + re.escape(quote) + after, text)
    return found.start() if found else -1


def _missing(con, book: str) -> list[tuple]:
    rows = con.execute("""SELECT section, start, text FROM sentence s WHERE book = ? AND NOT EXISTS
        (SELECT 1 FROM translation t WHERE t.book = s.book AND t.section = s.section AND t.start = s.start AND t.text = s.text)
        ORDER BY section, start""", (book,))
    return [r for r in rows if any(c.isalnum() for c in PAGE.sub("", r[2]))]


def _groups(everything: list[tuple], wanted: list[tuple], characters: int) -> list[list[tuple]]:
    """Runs of neighbouring sentences from one chapter."""
    place = {(s, a): n for n, (s, a, _) in enumerate(everything)}
    groups, last, size = [], None, 0
    for item in wanted:
        n = place.get(item[:2])
        if n is None:
            continue  # a new import removed this sentence
        if last is None or n != last + 1 or item[0] != groups[-1][-1][0] or len(groups[-1]) == GROUP or size + len(item[2]) > characters:
            groups.append([])
            size = 0
        groups[-1].append(item)
        last, size = n, size + len(item[2])
    return groups


def _message(everything: list[tuple], group: list[tuple]) -> str:
    chapter = [r for r in everything if r[0] == group[0][0]]
    first = next(n for n, r in enumerate(chapter) if r[1] == group[0][1])
    before = "\n".join(r[2] for r in chapter[max(0, first - BEFORE):first])
    after = "\n".join(r[2] for r in chapter[first + len(group):first + len(group) + AFTER])
    numbered = "\n".join(f"{n}. {text}" for n, (_, _, text) in enumerate(group, 1))
    return f"<before>\n{before}\n</before>\n<sentences>\n{numbered}\n</sentences>\n<after>\n{after}\n</after>"


def _params(job: dict, message: str) -> dict:
    language = LANGUAGES[job["language"]]
    system = PROMPT.format(language=language.name, title=job["title"], author=job["author"] or "an unknown author", names=job["names"])
    return {
        "model": job["model"], "max_tokens": MAX_TOKENS, "system": system + (language.notes if job["notes"] else NO_NOTES),
        "messages": [{"role": "user", "content": message}],
        "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def _answer(message) -> dict | None:
    """The JSON of a complete answer."""
    text = [b.text for b in message.content if b.type == "text"]
    if message.stop_reason != "end_turn" or not text:
        return None
    try:
        answer = json.loads(text[-1])
    except ValueError:
        return None
    return answer if isinstance(answer, dict) else None


def _names(api, job: dict, sentences: list[tuple]) -> tuple[str, float]:
    """Ask once for the spelling of the names in the book, so that all requests use the same."""
    if job["language"] == "de":
        with db.connect() as con:
            count, example = german.names((PAGE.sub(" ", text) for _, _, text in sentences), wiktionary.Dictionary(con))
    else:
        morphs = Tokenizer().morphs
        count, example = Counter(), {}
        for _, _, text in sentences:
            for m in morphs(text):
                if m.pos[1] == "固有名詞":
                    count[m.surface] += 1
                    example.setdefault(m.surface, text)
    language = LANGUAGES[job["language"]].name
    original = language.lower()  # the field of the answer with the name as it is in the book
    schema = _object(names=_list(_object(**{"english": TEXT, original: TEXT})))
    lines = [f"{name} ({n} times), for example: {example[name][:80]}" for name, n in count.most_common(150) if n >= 3]
    if not lines:
        return "{}", 0
    message = api.messages.create(
        model=job["model"], max_tokens=16_000,
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
        messages=[{"role": "user", "content": f"A tokenizer found these possible names in the {language} book {job['title']} by {job['author']}. "
                   "Give the English spelling of each person and place that appears in the story, as a published translation would write it. "
                   "Leave out words that are not names.\n\n" + "\n".join(lines)}])
    found = (_answer(message) or {}).get("names", [])
    spelling = {n[original]: n["english"] for n in found if n[original] in count}
    # Outside a batch, a request costs twice as much.
    return json.dumps(spelling, ensure_ascii=False), 2 * (cost(job["model"], message.usage.input_tokens, message.usage.output_tokens) or 0)


def names(con, book: str) -> dict[str, str]:
    """{Japanese: English}, from a job or from an imported file."""
    found = dict(con.execute("SELECT japanese, english FROM name WHERE book = ?", (book,)))
    if not found:  # a job from before the name table has its own copy
        old = con.execute("SELECT names FROM job WHERE book = ?", (book,)).fetchone()
        found = json.loads(old and old[0] or "{}")
    return found


def save_names(con, book: str, found: dict[str, str]) -> None:
    con.executemany("INSERT OR REPLACE INTO name VALUES (?, ?, ?)", [(book, *n) for n in found.items()])


# --- cost ---

def cost(model: str, input_tokens: float, output_tokens: float) -> float | None:
    if model not in PRICES:
        return None
    price = PRICES[model]
    return (input_tokens * price[0] + output_tokens * price[1]) / 1e6


def estimate(con, book: str, notes: bool, limit: int | None = None) -> dict:
    """Dollars, from the length of the text alone, so that nothing leaves the server before the reader agrees."""
    wanted = _missing(con, book)[:limit]
    characters = sum(len(r[2]) for r in wanted)
    measured = con.execute("""SELECT 1.0 * input_tokens / job.characters, 1.0 * output_tokens / job.characters FROM job JOIN book ON book.id = job.book
        WHERE state = 'done' AND model = ? AND notes = ? AND job.characters > 0 AND output_tokens > 0
        AND language = (SELECT language FROM book WHERE id = ?) ORDER BY updated DESC LIMIT 1""", (MODEL, notes, book)).fetchone()
    if measured:
        low = high = cost(MODEL, characters * measured[0], characters * measured[1])
    else:
        # A guess until the first job is measured. The high value leaves room for thinking.
        tokens = language(con, book).tokens
        input_tokens, output_tokens = characters * tokens[0], characters * tokens[1 if notes else 2]
        low, high = cost(MODEL, input_tokens, output_tokens), cost(MODEL, input_tokens, 3 * output_tokens)
    return {"sentences": len(wanted), "low": low, "high": high, "measured": bool(measured)}


# --- jobs ---

class Busy(Exception):
    pass


wake = threading.Event()
log = logging.getLogger("uvicorn.error")


def start(book: str, notes: bool, limit: int | None = None) -> None:
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if is_active(con, book):
            raise Busy
        old = con.execute("SELECT names, batch FROM job WHERE book = ?", (book,)).fetchone()
        if old and old[1]:
            # The last job failed after its batch was sent. Its results are paid for, so collect them first.
            _save(con, book, state="waiting", message=None)
            wake.set()
            return
        wanted, known = _missing(con, book)[:limit], names(con, book)
        spelling = json.dumps(known, ensure_ascii=False) if known else old and old[0]
        con.execute("DELETE FROM job WHERE book = ?", (book,))
        con.execute("INSERT INTO job (book, model, notes, state, wanted, names, characters, updated) VALUES (?, ?, ?, 'new', ?, ?, ?, ?)",
                    (book, MODEL, notes, json.dumps(wanted, ensure_ascii=False), spelling, sum(len(r[2]) for r in wanted), _now()))
    wake.set()


def is_active(con, book: str) -> bool:
    row = con.execute("SELECT state FROM job WHERE book = ?", (book,)).fetchone()
    return bool(row) and row[0] in ACTIVE


def _now() -> int:
    return time.time_ns() // 1_000_000


def _save(con, book: str, **values) -> None:
    values["updated"] = _now()
    con.execute(f"UPDATE job SET {', '.join(f'{k} = ?' for k in values)} WHERE book = ?", (*values.values(), book))


def _load(con, book: str) -> dict:
    cursor = con.execute("SELECT job.*, title, author, language FROM job JOIN book ON book.id = job.book WHERE book = ?", (book,))
    return dict(zip([c[0] for c in cursor.description], cursor.fetchone()))


def _sentences(con, book: str) -> list[tuple]:
    return con.execute("SELECT section, start, text FROM sentence WHERE book = ? ORDER BY section, start", (book,)).fetchall()


def _prepare(api, book: str) -> None:
    """new -> sending"""
    with db.connect() as con:
        job, everything = _load(con, book), _sentences(con, book)
        missing = set(_missing(con, book))
    if job["names"] is None:
        found, names_cost = _names(api, job, everything)
        with db.connect() as con:
            save_names(con, book, json.loads(found))
            _save(con, book, names=found, names_cost=names_cost)
    wanted = [tuple(r) for r in json.loads(job["wanted"]) if tuple(r) in missing]
    groups = {uuid.uuid4().hex: g for g in _groups(everything, wanted, LANGUAGES[job["language"]].group_characters)}
    with db.connect() as con:
        if groups:
            _save(con, book, state="sending", groups=json.dumps(groups, ensure_ascii=False), sent=_now())
        else:
            _save(con, book, state="done")


def _send(api, book: str) -> None:
    """sending -> waiting"""
    with db.connect() as con:
        job, everything = _load(con, book), _sentences(con, book)
        known = {r[0] for r in con.execute("SELECT batch FROM job WHERE batch IS NOT NULL")}
    groups = json.loads(job["groups"])
    batch = None
    if job["tried"]:
        # The answer to an earlier try got lost. Look for the batch, because sending it again costs twice.
        for found in api.messages.batches.list(limit=100):
            if found.created_at.timestamp() * 1000 < job["sent"] - 60_000:
                break
            c = found.request_counts
            if found.id not in known and c.processing + c.succeeded + c.errored + c.canceled + c.expired == len(groups):
                batch = found
                break
    if batch is None:
        with db.connect() as con:
            _save(con, book, tried=1)
        batch = api.messages.batches.create(requests=[
            {"custom_id": key, "params": _params(job, _message(everything, [tuple(r) for r in group]))} for key, group in groups.items()])
    with db.connect() as con:
        _save(con, book, state="waiting", batch=batch.id, tried=0)


def _collect(api, book: str) -> None:
    """waiting -> new, for the second attempt, or done"""
    with db.connect() as con:
        job = _load(con, book)
    if api.messages.batches.retrieve(job["batch"]).processing_status != "ended":
        return
    groups, rows = json.loads(job["groups"]), []
    input_tokens, output_tokens = job["input_tokens"], job["output_tokens"]
    for result in api.messages.batches.results(job["batch"]):
        if result.result.type != "succeeded" or result.custom_id not in groups:
            continue
        message = result.result.message
        input_tokens += message.usage.input_tokens
        output_tokens += message.usage.output_tokens
        rows += _check(groups[result.custom_id], _answer(message), job["notes"])
    with db.connect() as con:  # one transaction: after a crash, the results are collected again
        con.executemany("INSERT OR REPLACE INTO translation VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(book, *item, english, json.dumps(notes, ensure_ascii=False), job["model"]) for item, english, notes in rows])
        missing = set(_missing(con, book))
        again = job["attempt"] < ATTEMPTS and any(tuple(r) in missing for r in json.loads(job["wanted"]))
        _save(con, book, state="new" if again else "done", attempt=job["attempt"] + again, batch=None, groups=None,
              input_tokens=input_tokens, output_tokens=output_tokens)
    try:
        api.messages.batches.delete(job["batch"])  # the text of the book does not stay at the API
    except anthropic.APIError:
        pass


def _check(group: list, answer: dict | None, notes: bool) -> list[tuple]:
    """The usable translations of a group. A sentence counts only if its number comes back exactly once."""
    try:
        items = answer["sentences"]
        times = Counter(i["id"] for i in items)
        good = []
        for i in items:
            if times[i["id"]] != 1 or not 1 <= i["id"] <= len(group) or not i["translation"].strip():
                continue
            item = tuple(group[i["id"] - 1])
            kept = [[n["quote"], n["note"]] for n in i["notes"] if n["quote"] and find_quote(n["quote"], item[2]) >= 0 and n["note"].strip()]
            good.append((item, i["translation"].strip(), kept[:1] if notes else []))
        return good
    except (KeyError, TypeError, AttributeError):  # no answer, or not in the shape of the schema
        return []


STEPS = {"new": _prepare, "sending": _send, "waiting": _collect}


def advance(api, book: str) -> None:
    """Take a job as far as it can go now."""
    while True:
        with db.connect() as con:
            row = con.execute("SELECT state, attempt FROM job WHERE book = ?", (book,)).fetchone()
        if not row or row[0] not in STEPS:
            return
        try:
            STEPS[row[0]](api, book)
        except (anthropic.APIConnectionError, anthropic.RateLimitError, anthropic.InternalServerError, httpx2.TransportError) as e:
            with db.connect() as con:
                _save(con, book, message=f"The Claude API does not answer. The server tries again. ({type(e).__name__})")
            return
        except sqlite3.OperationalError:
            return  # another process locks the database, for example a dictionary update; try again later
        except Exception as e:  # noqa: BLE001 - an error must not stop the jobs of other books
            with db.connect() as con:
                _save(con, book, state="failed", message=_explain(e))
                if isinstance(e, anthropic.NotFoundError):
                    _save(con, book, batch=None)  # its results no longer exist
            return
        with db.connect() as con:
            _save(con, book, message=None)
            now = con.execute("SELECT state, attempt FROM job WHERE book = ?", (book,)).fetchone()
        if now == row:
            return  # the batch is still running


def _explain(error: Exception) -> str:
    if isinstance(error, anthropic.APIStatusError):
        body = error.body if isinstance(error.body, dict) else {}
        return f"The Claude API refused the request: {(body.get('error') or {}).get('message') or error.message}"
    if "authentication" in str(error).lower() or "credentials" in str(error).lower() or "api_key" in str(error).lower():
        return "The server has no API key. Set ANTHROPIC_API_KEY and restart it."
    return f"Unexpected error: {type(error).__name__}: {error}"


def work(stop: threading.Event) -> None:
    """The thread that runs the jobs. A restart continues where the server stopped."""
    while not stop.is_set():
        wake.clear()
        try:
            with db.connect() as con:
                books = [r[0] for r in con.execute(f"SELECT book FROM job WHERE state IN {ACTIVE}")]
            for book in books:
                advance(client(), book)
        except Exception:  # noqa: BLE001 - the thread must survive, and the jobs keep their state
            log.exception("The translation jobs stopped. They continue in %s s.", POLL)
        wake.wait(POLL)


# --- for the reader ---

def status(con) -> dict[str, dict]:
    done = dict(con.execute("""SELECT s.book, count(*) FROM sentence s JOIN translation t USING (book, section, start, text) GROUP BY s.book"""))
    total = dict(con.execute("SELECT book, count(*) FROM sentence GROUP BY book"))
    jobs = {r[0]: r[1:] for r in con.execute("SELECT book, state, message, model, names_cost, input_tokens, output_tokens FROM job")}
    result = {}
    for book, count in total.items():
        state, message, model, names_cost, *tokens = jobs.get(book, (None, None, None, 0, 0, 0))
        batches = cost(model, *tokens) if model else None
        result[book] = {"done": done.get(book, 0), "total": count, "state": state, "active": state in ACTIVE, "message": message,
                        "cost": None if batches is None else batches + names_cost}
    return result


def for_reader(con, book: str) -> dict:
    """{section: [[start, end, translation, [[quote, note, start of the quote or null]]]]}. No translation is null."""
    rows = con.execute("""SELECT section, start, end, s.text, english, notes FROM sentence s
        LEFT JOIN translation t USING (book, section, start, text) WHERE s.book = ? ORDER BY section, start""", (book,)).fetchall()
    result = {}
    for section, a, b, text, english, notes in rows:
        exact = len(text) == b - a  # otherwise the import removed line breaks, and offsets do not fit
        result.setdefault(section, []).append(
            [a, b, english, [[q, n, a + max(0, find_quote(q, text)) if exact else None] for q, n in json.loads(notes or "[]")]])
    return result

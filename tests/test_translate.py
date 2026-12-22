import json
import sqlite3
import threading
import time

import httpx2
import pytest
from claude_stub import Stub
from conftest import make_epub

from yomilamp import db, translate
from yomilamp.importer import import_book

SENTENCES = [f"猫が本を{n}回読んだ。" for n in range(1, 71)]


@pytest.fixture
def stub():
    return Stub()


@pytest.fixture
def book(data):
    chapters = {"a": f"<p>{''.join(SENTENCES[:40])}</p><p>――</p>", "b": f"<p>{''.join(SENTENCES[40:])}</p>"}
    return import_book(make_epub(chapters))


def job(book):
    with db.connect() as con:
        return translate._load(con, book)


def english(book):
    with db.connect() as con:
        return {text: t for text, t in con.execute("SELECT text, english FROM translation WHERE book = ?", (book,))}


def run(stub, book, **kw):
    translate.start(book, **{"notes": True, **kw})
    translate.advance(stub.client(), book)


def sent(stub):
    return [r for b in stub.batches.values() for r in b]


def test_whole_book_once(stub, book):
    run(stub, book)
    assert job(book)["state"] == "done" and english(book) == {s: f"EN {s}" for s in SENTENCES}
    assert len(stub.batches) == 1 and [len(b) for b in stub.batches.values()] == [3]  # 30 + 10 and 30
    assert stub.deleted == ["msgbatch_1"]
    assert (job(book)["input_tokens"], job(book)["output_tokens"]) == (3000, 1500)
    run(stub, book)
    assert len(stub.batches) == 1  # nothing is missing, so nothing is paid again


def test_request_shape(stub, book):
    run(stub, book)
    second = next(r["params"] for r in sent(stub) if "1. " + SENTENCES[30] in r["params"]["messages"][0]["content"])
    text = second["messages"][0]["content"]
    assert "\n".join(SENTENCES[22:30]) in text.split("</before>")[0] and SENTENCES[21] not in text
    assert SENTENCES[40] not in text  # the next chapter is not context
    assert second["output_config"]["effort"] and second["model"] == "claude-opus-5-6"
    assert not {"thinking", "temperature", "fallbacks", "stream", "tool_choice"} & set(second)


def test_new_import_pays_only_for_changed_sentences(stub, book):
    run(stub, book)
    with db.connect() as con:
        con.execute("UPDATE sentence SET text = '新しい文。' WHERE text = ?", (SENTENCES[5],))
    run(stub, book)
    assert len(sent(stub)) == 4 and "1. 新しい文。\n</sentences>" in sent(stub)[-1]["params"]["messages"][0]["content"]


def test_trial_takes_the_next_sentences(stub, book):
    run(stub, book, limit=10)
    run(stub, book, limit=10)
    assert set(english(book)) == set(SENTENCES[:20])


@pytest.mark.parametrize("broken", [
    lambda s, r: {"type": "expired"},
    lambda s, r: {"type": "errored", "error": {"type": "error", "request_id": None, "error": {"type": "api_error", "message": "x"}}},
    lambda s, r: {"type": "succeeded", "message": s.message({}, "schema_enforcement_failed")},
    lambda s, r: {"type": "succeeded", "message": {**s.message({}, "refusal"), "content": []}},
    lambda s, r: {"type": "succeeded", "message": s.message({"sentences": "?"})},
])
def test_failed_group_is_sent_once_more(stub, book, broken):
    first = []

    def edit(key, result):
        if len(stub.batches) == 1 and (not first or key == first[0]):
            first[:] = [key]
            return broken(stub, result)
        return result
    stub.edit = edit
    run(stub, book)
    assert [len(b) for b in stub.batches.values()] == [3, 1] and len(english(book)) == 70


def test_only_missing_sentences_are_sent_again_and_then_given_up(stub, book):
    bad = {SENTENCES[3]: "", SENTENCES[4]: "duplicate"}
    good = stub.answer
    stub.answer = lambda n, t: {**good(n, t), "translation": ""} if t == SENTENCES[3] else {**good(n, t), "id": 99} if t == SENTENCES[4] else good(n, t)
    run(stub, book)
    assert len(stub.batches) == 2 and len(sent(stub)) == 4
    assert set(SENTENCES) - set(english(book)) == set(bad) and job(book)["state"] == "done"


def test_notes_need_a_quote_from_the_sentence(stub, book):
    notes = [{"note": "wrong", "quote": "犬"}, {"note": "right", "quote": "読んだ"}, {"note": "second", "quote": "猫"}]
    stub.answer = lambda n, t: {"id": n, "translation": "x", "notes": notes}
    run(stub, book, limit=1)
    with db.connect() as con:
        start, end, text, found = translate.for_reader(con, book)[0][0]
    assert [n[:2] for n in found] == [["読んだ", "right"]] and found[0][2] == SENTENCES[0].index("読んだ")


def test_names_are_the_same_in_all_requests(stub, data):
    book = import_book(make_epub({"a": "<p>" + "金田さんが来た。" * 40 + "</p>"}))
    run(stub, book)
    assert len(stub.names) == 1 and len(sent(stub)) == 2
    assert all('{"金田": "Kaneda"}' in r["params"]["system"] for r in sent(stub))
    with db.connect() as con:  # 1,000 and 500 tokens for the names at the full price, and for each of 2 requests at half of it
        assert translate.status(con)[book]["cost"] == pytest.approx(0.014 + 2 * 0.007)
        assert translate.estimate(con, book, True)["measured"]


def lost(method_wanted, path_end):
    """Lose the first answer of a request."""
    done = []

    def lose(method, path):
        if not done and method == method_wanted and path.endswith(path_end):
            done.append(1)
            raise httpx2.ReadTimeout("lost")
    return lose


def test_lost_answer_does_not_pay_twice(stub, book):
    stub.after = lost("POST", "/batches")
    run(stub, book)
    assert job(book)["state"] == "sending" and "tries again" in job(book)["message"]
    translate.advance(stub.client(), book)  # also what happens after a restart
    assert len(stub.batches) == 1 and len(english(book)) == 70 and job(book)["message"] is None


def test_request_that_never_arrived_is_sent_again(stub, book):
    stub.fail = lost("POST", "/batches")
    run(stub, book)
    assert not stub.batches
    translate.advance(stub.client(), book)
    assert len(stub.batches) == 1 and len(english(book)) == 70


def test_waits_for_the_batch(stub, book):
    stub.ended = False
    run(stub, book)
    assert job(book)["state"] == "waiting" and not english(book)
    with pytest.raises(translate.Busy):
        translate.start(book, notes=True)
    stub.ended = True
    translate.advance(stub.client(), book)
    assert len(english(book)) == 70


def test_job_that_failed_while_waiting_collects_its_paid_batch(stub, book, monkeypatch):
    check = translate._check
    monkeypatch.setattr(translate, "_check", lambda *a: 1 / 0)
    run(stub, book)
    assert job(book)["state"] == "failed"
    monkeypatch.setattr(translate, "_check", check)
    run(stub, book)
    assert len(stub.batches) == 1 and len(english(book)) == 70


def test_api_error_is_explained(stub, book):
    error = {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}}
    stub.fail = lambda method, path: httpx2.Response(400, json=error)
    run(stub, book)
    assert job(book)["state"] == "failed" and "credit balance is too low" in job(book)["message"]


def test_missing_key_is_explained(book, monkeypatch, tmp_path):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")  # never the real API
    translate.start(book, notes=True)
    translate.advance(translate.client(), book)
    assert job(book)["state"] == "failed" and "ANTHROPIC_API_KEY" in job(book)["message"]


def test_estimate_uses_the_last_job(stub, book):
    with db.connect() as con:
        guess = translate.estimate(con, book, True)
        assert guess["sentences"] == 70 and guess["low"] < guess["high"] and not guess["measured"]
    run(stub, book, limit=30)
    with db.connect() as con:
        left = translate.estimate(con, book, True)
        paid = translate.status(con)[book]["cost"]
    assert left["measured"] and left["sentences"] == 40 and left["low"] == pytest.approx(paid * 40 / 30, rel=0.1)
    assert json.loads(job(book)["wanted"])[0][2] == SENTENCES[0]


@pytest.mark.parametrize("path_end", ["/batches", "/results"])
def test_locked_database_does_not_fail_or_pay_twice(stub, book, monkeypatch, path_end):
    """A dictionary update can lock the database just after an answer from the API."""
    save, locked = translate._save, []

    def after(method, path):
        if path.endswith(path_end) and not locked:
            locked.append(1)
            monkeypatch.setattr(translate, "_save", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    stub.after = after
    run(stub, book)
    monkeypatch.setattr(translate, "_save", save)
    assert locked and job(book)["state"] in translate.ACTIVE
    translate.advance(stub.client(), book)
    assert len(stub.batches) == 1 and len(english(book)) == 70 and job(book)["input_tokens"] == 3000


def test_worker_survives_an_error(stub, book, monkeypatch):
    calls = []

    def client():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("x")
        return stub.client()
    monkeypatch.setattr(translate, "client", client)
    monkeypatch.setattr(translate, "POLL", .02)
    translate.start(book, notes=True)
    stop = threading.Event()
    thread = threading.Thread(target=translate.work, args=(stop,))
    thread.start()
    for _ in range(200):
        if job(book)["state"] == "done":
            break
        time.sleep(.02)
    stop.set()
    thread.join(5)
    assert len(english(book)) == 70 and len(calls) > 1

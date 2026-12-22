import pytest
from conftest import make_epub
from fastapi.testclient import TestClient

from yomilamp import sync
from yomilamp.app import app


@pytest.fixture
def client(data, monkeypatch):
    monkeypatch.delenv("YOMILAMP_DEV_USER", raising=False)
    return TestClient(app, headers={"Tailscale-User-Login": "a@example.com"})


def word(lemma, status, time):
    return {"lemma": lemma, "status": status, "time": time}


def words(client, **kw):
    return client.get("/api/sync", **kw).json()["words"]


def test_latest_change_wins_in_any_order(client):
    client.post("/api/sync", json={"words": [word("猫", "known", 200)]})
    client.post("/api/sync", json={"words": [word("猫", "learning", 100)]})
    assert words(client) == {"猫": "known"}
    client.post("/api/sync", json={"words": [word("猫", "unknown", 300)]})
    assert words(client) == {}
    client.post("/api/sync", json={"words": [word("猫", "known", 250)]})
    assert words(client) == {}


def test_clock_ahead_does_not_win_for_ever(client, monkeypatch):
    client.post("/api/sync", json={"words": [word("猫", "known", 10**15)]})
    later = sync.now() + 1000
    monkeypatch.setattr(sync, "now", lambda: later)
    client.post("/api/sync", json={"words": [word("猫", "learning", later)]})
    assert words(client) == {"猫": "learning"}


def test_users_do_not_share_words_or_positions(client):
    book = client.post("/api/books", content=make_epub({"a": "<p>猫</p>"})).json()["id"]
    place = {"book": book, "section": 0, "offset": 0, "fraction": 0.5, "time": 5}
    client.post("/api/sync", json={"words": [word("猫", "known", 1)], "positions": [place]})
    assert client.get("/api/sync").json()["positions"][book]["fraction"] == 0.5
    assert client.get("/api/sync", headers={"Tailscale-User-Login": "b@example.com"}).json() == {"words": {}, "positions": {}}


def test_position_of_a_deleted_book_does_not_block_other_changes(client):
    place = {"book": "gone", "section": 0, "offset": 0, "fraction": 0, "time": 5}
    r = client.post("/api/sync", json={"words": [word("猫", "known", 1)], "positions": [place]})
    assert r.status_code == 204 and client.get("/api/sync").json() == {"words": {"猫": "known"}, "positions": {}}


def test_bad_status_is_refused(client):
    assert client.post("/api/sync", json={"words": [word("猫", "x", 1)]}).status_code == 422


@pytest.mark.parametrize("text,added,skipped", [
    ("猫\n本\n\nxyz\n", {"猫", "本"}, 1),
    ("#separator:tab\n#html:true\n1\tto read\t<b>読[よ]む</b>\t[sound:x.mp3]\n2\tcat\t 猫[ねこ]\t\n", {"読む", "猫"}, 0),
    ("nothing here", set(), 1),
])
def test_known_words_from_a_list(client, text, added, skipped):
    r = client.post("/api/words/import", content=text.encode()).json()
    assert r == {"added": len(added), "skipped": skipped} and set(words(client)) == added


def test_import_keeps_learning_words(client):
    client.post("/api/sync", json={"words": [word("猫", "learning", 1)]})
    client.post("/api/words/import", content="猫\n本".encode())
    assert words(client) == {"猫": "learning", "本": "known"}


DAY = 86_400_000


def read(client, times, book="b", places=None, **kw):
    """Read past 猫 once at each time, each time in another place."""
    pages = [{"book": book, "section": 0, "words": {"猫": (places or range(99))[n] * sync.PLACE}, "time": t} for n, t in enumerate(times)]
    assert client.post("/api/sync", json={"pages": pages}, **kw).status_code == 204


START = 1_790_000_000_000
ENOUGH = [START + n % sync.DAYS * DAY + n for n in range(sync.SIGHTINGS)]


@pytest.mark.parametrize("times,places,probable", [
    (ENOUGH, None, True),
    (ENOUGH[:-1], None, False),
    ([START + n for n in range(20)], None, False),  # all on one day
    (ENOUGH, [0] * 8, False),  # all in the same place
])
def test_word_becomes_probable(client, times, places, probable):
    read(client, times, places=places)
    assert words(client) == ({"猫": "probable"} if probable else {})
    assert words(client, headers={"Tailscale-User-Login": "b@example.com"}) == {}


def test_sending_a_page_twice_counts_once(client):
    read(client, ENOUGH[:-1])
    read(client, ENOUGH[:-1])
    assert words(client) == {}


def test_lookup_starts_the_count_again(client):
    read(client, ENOUGH)
    tap = max(ENOUGH) + 1
    client.post("/api/sync", json={"lookups": [{"lemma": "猫", "time": tap}]})
    assert words(client) == {}
    read(client, ENOUGH, book="late")  # another device sends pages from before the tap
    assert words(client) == {}
    read(client, [t + 9 * DAY for t in ENOUGH])
    assert words(client) == {"猫": "probable"}


@pytest.mark.parametrize("status", ["learning", "known"])
def test_choice_of_the_reader_beats_the_guess(client, status):
    client.post("/api/sync", json={"words": [word("猫", status, START - 1)]})
    read(client, ENOUGH)
    assert words(client) == {"猫": status}
    client.post("/api/sync", json={"lookups": [{"lemma": "猫", "time": START + 1}]})
    assert words(client) == {"猫": status}


def test_reset_of_a_guess(client):
    read(client, ENOUGH)
    client.post("/api/sync", json={"words": [word("猫", "unknown", max(ENOUGH) + 1)]})
    assert words(client) == {}

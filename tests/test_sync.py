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

"""The reader in Chrome, at the size of a small phone. Skipped when Chrome is not installed."""
import base64
import shutil
import socket
import threading
import time

import pytest
import uvicorn
from claude_stub import Stub
from conftest import make_epub

CHROME = next(filter(None, map(shutil.which, ("google-chrome-stable", "google-chrome", "chromium"))), None)
pytestmark = pytest.mark.skipif(not CHROME, reason="Chrome is not installed")

TEXT = "".join(f"<p>猫が<ruby>本<rt>ほん</rt></ruby>を読んだ。気が付いた。猫が読まなければならない本を開く。{'猫' * (n % 7)}</p>" for n in range(120))
VERTICAL = {"OPS/v.css": b"html{writing-mode:vertical-rl}body{margin-left:12em}"}
WORDS = """() => { const d = document.querySelector('foliate-view').renderer.getContents()[0].doc
  const f = d.defaultView.frameElement.getBoundingClientRect()
  return [...d.querySelectorAll('[data-o]')].map(e => { const r = e.getClientRects()[0]
    return { x: f.left + r.left + r.width / 2, y: f.top + r.bottom - 5, left: f.left + r.left, text: e.textContent, o: +e.dataset.o } })
    .filter(w => w.left >= 0 && w.x < innerWidth && w.y > 20 && w.y < innerHeight - 20) }"""


@pytest.fixture
def page(data, monkeypatch):
    from playwright.sync_api import sync_playwright

    from yomilamp.app import app
    monkeypatch.setenv("YOMILAMP_USER", "reader@example.com")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def run():
        """Start the server, and return a function that stops it."""
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", timeout_graceful_shutdown=1))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(.02)

        def stop():
            server.should_exit = True
            thread.join(5)
            assert not thread.is_alive()
        return stop

    stop = run()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME)
        errors, refused = [], []

        def device():
            """A new browser that shares only the server."""
            page = browser.new_context(viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True).new_page()
            page.set_default_timeout(8000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("response", lambda r: r.status == 422 and "/api/sync" in r.url and refused.append(r.request.post_data))
            page.goto(f"http://127.0.0.1:{port}/")
            return page

        page = device()
        page.another_device = device
        page.refused = refused
        page.stop_server, page.start_server = stop, run
        yield page
        browser.close()
    stop()
    assert not errors and not refused


def wait_until(page, script, arg=None):
    """page.wait_for_function uses eval, which the content security policy of the app blocks."""
    for _ in range(160):
        if page.evaluate(script, arg):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"still false after 8 s: {script}")


def open_book(page):
    link = '<link rel="stylesheet" href="v.css"/>'
    book = make_epub({"a": link + TEXT, "b": "<p>猫</p>"}, VERTICAL)
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip", "buffer": book})
    enter(page)


def enter(page):
    page.click("#books a[href]")
    page.wait_for_selector("#message", state="hidden")
    page.wait_for_timeout(300)


def tap(page, text):
    word = next(w for w in page.evaluate(WORDS) if w["text"] == text)
    page.touchscreen.tap(word["x"], word["y"])
    page.wait_for_selector("#sheet", state="visible")
    return word


def test_popup_shows_form_and_lets_the_reader_choose(page):
    open_book(page)
    word = tap(page, "読よまなければならない")
    assert page.inner_text("#word") == "読まなければならない"
    assert "must" in page.inner_text("#steps") and "to read" in page.inner_text("#entries")
    box = page.query_selector("#sheet").bounding_box()
    assert not box["y"] <= word["y"] <= box["y"] + box["height"]
    page.keyboard.press("Escape")
    tap(page, "付ついた")
    assert "to notice" in page.inner_text("#entries")
    page.click("#choices button >> nth=1")
    assert "to be attached" in page.inner_text("#entries")
    assert "JMdict" in page.inner_text(".credit")


def test_vertical_book_is_horizontal_and_fits(page):
    open_book(page)
    mode, width = page.evaluate("""() => { const d = document.querySelector('foliate-view').renderer.getContents()[0].doc
      const p = d.querySelector('p'); return [getComputedStyle(p).writingMode, parseFloat(getComputedStyle(p).width)] }""")
    assert mode == "horizontal-tb" and width > 280
    assert page.evaluate("document.documentElement.scrollWidth") == 360


def test_book_reopens_on_the_same_page(page):
    open_book(page)
    for _ in range(6):
        page.evaluate("document.querySelector('foliate-view').next()")
        page.wait_for_timeout(450)
        before = page.evaluate(WORDS)[0]["o"]
        page.reload()
        page.wait_for_selector("#message", state="hidden")
        page.wait_for_timeout(300)
        assert page.evaluate(WORDS)[0]["o"] == before


def test_margin_tap_opens_the_menu_and_furigana_can_be_hidden(page):
    open_book(page)
    page.touchscreen.tap(180, 10)
    page.wait_for_selector("#controls", state="visible")
    shown = """() => { const d = document.querySelector('foliate-view').renderer.getContents()[0].doc
      const on = q => getComputedStyle(d.querySelector(q)).display !== 'none'
      return [on('ruby.yl-gen > rt'), on('ruby:not(.yl-gen) > rt')] }"""
    assert page.evaluate(shown) == [True, True]
    page.select_option("#furigana", "all")
    page.select_option("#furigana", "book")
    assert page.evaluate(shown) == [False, True]
    page.select_option("#furigana", "none")
    assert page.evaluate(shown) == [False, False]


def test_bad_upload_is_explained(page):
    page.set_input_files("#file", {"name": "x.epub", "mimeType": "application/epub+zip", "buffer": b"no"})
    page.wait_for_selector("#status.error")
    assert "not an EPUB" in page.inner_text("#status")


FURIGANA = """word => { const d = document.querySelector('foliate-view').renderer.getContents()[0].doc
  return [...d.querySelectorAll('[data-o]')].filter(e => e.textContent === word)
    .map(e => getComputedStyle(e.querySelector('rt')).display !== 'none') }"""


def saved(page):
    wait_until(page, "() => { const o = JSON.parse(localStorage.outbox ?? '{}'); return Object.values(o).every(kind => !Object.keys(kind).length) }")


def test_known_word_loses_furigana_everywhere(page):
    """Criterion 11."""
    open_book(page)
    assert all(page.evaluate(FURIGANA, "猫ねこ"))
    tap(page, "読よんだ")
    page.click("#status button[value=known]")
    assert not any(page.evaluate(FURIGANA, "読よまなければならない"))  # another form of the same word
    assert all(page.evaluate(FURIGANA, "猫ねこ"))
    saved(page)
    other = page.another_device()
    enter(other)
    assert not any(other.evaluate(FURIGANA, "読よんだ"))
    assert all(other.evaluate(FURIGANA, "猫ねこ"))


def test_second_device_opens_at_the_last_position(page):
    """Criterion 8."""
    open_book(page)
    for _ in range(3):
        page.evaluate("document.querySelector('foliate-view').next()")
        page.wait_for_timeout(450)
    saved(page)
    other = page.another_device()
    enter(other)
    assert other.evaluate(WORDS)[0]["o"] == page.evaluate(WORDS)[0]["o"] > 0


def test_changes_without_a_connection_arrive_later(page):
    """Criterion 12, for a book that is already open."""
    open_book(page)
    saved(page)
    page.context.set_offline(True)
    tap(page, "読よんだ")
    page.click("#status button[value=learning]")
    page.wait_for_timeout(700)
    assert "読む" in page.evaluate("localStorage.outbox")
    page.context.set_offline(False)
    saved(page)
    assert page.evaluate("fetch('/api/sync').then(r => r.json())")["words"] == {"読む": "learning"}


def test_a_refused_change_does_not_block_the_others(page):
    page.evaluate("""() => localStorage.outbox = JSON.stringify({
      words: { 猫: ['known', 1], 本: ['wrong', 1], 読む: ['learning', 1] },
      positions: { gone: { section: 0, offset: 0, fraction: null, time: 1 } } })""")
    page.reload()
    saved(page)
    assert page.evaluate("fetch('/api/sync').then(r => r.json())")["words"] == {"猫": "known", "読む": "learning"}
    assert page.refused
    page.refused.clear()


def test_change_made_during_a_slow_request_is_sent(page):
    open_book(page)
    saved(page)
    waiting = []
    page.route("**/api/sync", lambda route: route.continue_() if waiting else waiting.append(route))
    tap(page, "読よんだ")
    page.click("#status button[value=learning]")
    page.wait_for_timeout(700)
    page.click("#status button[value=known]")
    page.wait_for_timeout(700)  # the timer of the second change passes while the first request is open
    waiting[0].continue_()
    saved(page)
    assert page.evaluate("fetch('/api/sync').then(r => r.json())")["words"] == {"読む": "known"}


def test_mark_the_page_as_known_and_undo(page):
    open_book(page)
    tap(page, "猫ねこ")
    page.click("#status button[value=learning]")
    page.keyboard.press("Escape")
    page.touchscreen.tap(180, 10)
    page.click("#page-known")
    assert "words marked as known" in page.inner_text("#toast")
    assert not any(page.evaluate(FURIGANA, "読よんだ")) and all(page.evaluate(FURIGANA, "猫ねこ"))
    page.click("#toast button")
    assert all(page.evaluate(FURIGANA, "読よんだ"))


def guess(page, lemma):
    """Make a word probably known, with sightings on three days."""
    status = page.evaluate("""async lemma => { const start = Date.now() - 9 * 864e5
      const pages = [...Array(9).keys()].map(n => ({ book: 'other', section: 0, words: { [lemma]: n * 1500 }, time: start + n % 3 * 864e5 }))
      return (await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pages }) })).status }""", lemma)
    assert status == 204


def server_words(page):
    return page.evaluate("fetch('/api/sync').then(r => r.json())")["words"]


def test_probable_word_has_no_furigana_until_a_tap(page):
    guess(page, "読む")
    open_book(page)
    assert not any(page.evaluate(FURIGANA, "読よんだ")) and all(page.evaluate(FURIGANA, "猫ねこ"))
    tap(page, "読よんだ")
    assert all(page.evaluate(FURIGANA, "読よんだ"))
    saved(page)
    assert server_words(page) == {}


def test_reader_reviews_the_guesses(page):
    for lemma in ("読む", "猫", "本"):
        guess(page, lemma)
    page.reload()
    page.click("#guesses summary")
    assert "3 probably known" in page.inner_text("#guesses")
    page.click("#guesses li button:text-is('猫')")
    page.once("dialog", lambda d: d.accept())
    page.click("#all-known")
    assert "2 known" in page.inner_text("#count") and page.is_hidden("#guesses")
    saved(page)
    assert server_words(page) == {"読む": "known", "本": "known"}


def test_only_a_page_that_stays_open_counts(page):
    sent = []
    page.on("request", lambda r: r.method == "POST" and "/api/sync" in r.url and sent.extend(r.post_data_json["pages"]))
    book = make_epub({"a": "<p>猫が本を読んだ。</p>", "b": "<p>気が付いた。</p>"})
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip", "buffer": book})
    enter(page)
    tap(page, "本ほん")
    page.evaluate("document.querySelector('foliate-view').goTo(1)")  # after less than 3 s
    page.wait_for_timeout(1000)
    page.evaluate("document.querySelector('foliate-view').goTo(0)")
    page.wait_for_timeout(500)
    tap(page, "本ほん")
    page.wait_for_timeout(3600)
    assert [sorted(p["words"]) for p in sent] == [["猫", "読む"]]


def upload(page):
    book = make_epub({"a": "<p>猫が本を読んだ。</p>"})
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip", "buffer": book})
    page.wait_for_selector("#books li")


def keep(page):
    """Download the book, and wait until the browser has the app too."""
    page.click(".download")
    page.wait_for_selector(".download:has-text('On this device')")
    page.evaluate("navigator.serviceWorker.ready.then(() => 0)")


def test_downloaded_book_works_without_the_server(page):
    """Criteria 10 and 12."""
    upload(page)
    keep(page)
    page.stop_server()
    page.reload()
    page.wait_for_selector("#status:has-text('No connection')")
    enter(page)
    tap(page, "読よんだ")
    assert "to read" in page.inner_text("#entries")
    page.click("#status button[value=known]")
    page.reload()
    page.wait_for_selector("#message", state="hidden")
    page.wait_for_timeout(300)
    assert not any(page.evaluate(FURIGANA, "読よんだ"))
    stop = page.start_server()
    page.goto(page.url.split("/read")[0])
    page.wait_for_selector("#books a[href]")
    saved(page)
    assert server_words(page) == {"読む": "known"}
    stop()


def test_reader_explores_a_kanji_without_the_server(page):
    upload(page)
    keep(page)
    page.stop_server()
    page.reload()
    page.wait_for_selector("#status:has-text('No connection')")
    enter(page)
    word = tap(page, "読よんだ")
    page.click("#entries .kanji:has-text('読')")
    shown = page.inner_text("#about-kanji")
    assert "14 strokes" in shown and "ドク" in shown and "most" not in page.inner_text(".glyph")
    assert not page.is_visible("#about-word") and not page.is_visible("#status")
    story = page.query_selector(".story")
    assert story.query_selector("em") and "<em>" not in story.inner_text()
    assert story.query_selector("a").get_attribute("href") == "https://kanji.koohii.com/profile/taikura"
    assert page.get_attribute(".more", "href") == "https://kanji.koohii.com/study/kanji/読"
    assert "KANJIDIC2" in page.inner_text("#kanji-credit") and "CC BY-NC-SA" in page.inner_text("#kanji-credit")
    box = page.query_selector("#sheet").bounding_box()
    assert not box["y"] <= word["y"] <= box["y"] + box["height"]
    page.click(".parts button:has-text('sell')")
    page.click(".parts button:has-text('samurai')")
    assert page.inner_text(".glyph h2") == "士"
    page.click(".back")
    assert page.inner_text(".glyph h2") == "売"
    page.click(".back")
    page.click(".back")
    assert page.is_visible("#about-word") and page.is_visible("#status") and not page.is_visible("#about-kanji")
    page.click("#word .kanji")
    page.keyboard.press("Escape")
    tap(page, "猫ねこ")
    assert page.is_visible("#about-word") and not page.is_visible("#about-kanji")


def test_downloaded_book_opens_at_once_when_requests_hang(page):
    """Outside the tailnet, a request gets no answer and does not fail."""
    upload(page)
    keep(page)
    page.reload()  # the service worker now controls the page
    page.route("**/api/**", lambda route: None)
    page.reload(wait_until="commit")
    page.wait_for_selector("#books a[href]", timeout=1000)
    assert page.inner_text("#status") == "Connecting…" and page.is_disabled(".translate")
    page.click("#books a[href]", no_wait_after=True)
    page.wait_for_url("**/read/*", wait_until="commit")
    page.wait_for_selector("#message", state="hidden", timeout=1000)


@pytest.mark.parametrize("moves", [False, True])
def test_newer_position_that_arrives_late(page, moves):
    """The book goes there, unless the reader has moved."""
    turn = "document.querySelector('foliate-view').next()"
    open_book(page)
    for _ in range(4):
        page.evaluate(turn)
        page.wait_for_timeout(450)
    saved(page)
    newest = page.evaluate(WORDS)[0]["o"]
    other = page.another_device()
    other.wait_for_selector("#books a[href]")
    other.evaluate("localStorage.removeItem('state')")
    held, answers = [], []
    other.route("**/api/sync", lambda route: route.continue_() if answers else held.append(route))
    other.goto(page.url)
    other.wait_for_selector("#message", state="hidden")
    other.wait_for_timeout(700)
    first = other.evaluate(WORDS)[0]["o"]
    assert first < newest and not other.evaluate("localStorage.outbox")  # opening saves no position
    if moves:
        other.evaluate(turn)
        other.wait_for_timeout(200)
        here = other.evaluate(WORDS)[0]["o"]
        assert first < here < newest
    answers.append(True)
    for route in held:
        route.continue_()
    other.wait_for_timeout(700)
    assert other.evaluate(WORDS)[0]["o"] == (here if moves else newest)
    if moves:
        saved(other)
    places = other.evaluate("fetch('/api/sync').then(r => r.json())")["positions"]
    assert [p["offset"] for p in places.values()] == [here if moves else newest]


def test_word_changed_during_a_sync_keeps_its_status(page):
    open_book(page)
    saved(page)
    held = []

    def hold(route):
        if route.request.method == "GET":
            held.append((route, route.fetch()))  # the answer does not have the change below
        else:
            route.continue_()
    page.route("**/api/sync", hold)
    page.reload()
    page.wait_for_selector("#message", state="hidden")
    page.wait_for_timeout(300)
    tap(page, "読よんだ")
    page.click("#status button[value=known]")
    saved(page)
    route, answer = held[0]
    route.fulfill(response=answer)
    page.wait_for_timeout(300)
    assert not any(page.evaluate(FURIGANA, "読よんだ"))
    assert page.evaluate("JSON.parse(localStorage.state).words") == {"読む": "known"}


@pytest.mark.parametrize("returns", [False, True])
def test_library_connects_again_on_its_own(page, returns):
    upload(page)
    page.evaluate("navigator.serviceWorker.ready.then(() => 0)")
    page.clock.install()
    page.stop_server()
    page.reload()
    page.wait_for_selector("#status:has-text('No connection')")
    stop = page.start_server()
    if returns:
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    else:
        page.clock.fast_forward(16000)
    page.wait_for_selector("#books a[href]")
    assert page.inner_text("#status") == "" and page.is_enabled(".translate")
    stop()


def test_book_that_is_not_downloaded_is_disabled_without_the_server(page):
    upload(page)
    page.evaluate("navigator.serviceWorker.ready.then(() => 0)")
    page.stop_server()
    page.reload()
    page.wait_for_selector("#books li.away")
    assert not page.query_selector("#books a[href]") and page.is_disabled(".download")


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
SHOWN = "document.querySelector('#books img.cover')?.naturalWidth > 0"
KEPT_COVERS = "caches.open('books').then(c => c.keys()).then(k => k.filter(r => r.url.endsWith('/cover')).length)"


def upload_with_cover(page):
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip",
                                   "buffer": make_epub({"a": "<p>猫が本を読んだ。</p>"}, cover=PNG)})
    wait_until(page, SHOWN)
    page.evaluate("navigator.serviceWorker.ready.then(() => 0)")


@pytest.mark.parametrize("downloaded_before", [False, True])
def test_cover_works_without_the_server(page, downloaded_before):
    upload_with_cover(page)
    if downloaded_before:
        keep(page)
        page.once("dialog", lambda d: d.accept())
        page.click(".download")
        page.wait_for_selector(".download:text-is('Download')")
    page.stop_server()
    page.reload()
    page.wait_for_selector("#status:has-text('No connection')")
    page.wait_for_selector("#books li.away")
    wait_until(page, SHOWN)


def test_missing_cover_shows_the_title_until_the_server_returns(page):
    upload_with_cover(page)
    page.evaluate("caches.delete('books')")
    page.stop_server()
    page.reload()
    page.wait_for_selector("#books div.cover:has-text('試験')")
    stop = page.start_server()
    page.reload()
    wait_until(page, SHOWN)
    stop()


def test_cover_of_a_deleted_book_is_dropped(page):
    upload_with_cover(page)
    assert page.evaluate(KEPT_COVERS) == 1
    page.once("dialog", lambda d: d.accept())
    page.click(".delete")
    page.wait_for_selector("#books li", state="detached")
    wait_until(page, f"{KEPT_COVERS}.then(n => n === 0)")


def test_download_follows_the_server(page):
    copies = "caches.open('books').then(c => c.keys()).then(k => k.length)"
    version = "Object.values(JSON.parse(localStorage.downloads))[0]?.version"
    upload(page)
    keep(page)
    old = page.evaluate(version)
    assert page.evaluate(copies) == 4
    upload(page)  # the same file again: a new import
    wait_until(page, f"old => {version} > old", old)
    other = page.another_device()
    other.once("dialog", lambda d: d.accept())
    other.click(".delete")
    other.wait_for_selector("#books li", state="detached")
    page.reload()
    wait_until(page, "localStorage.downloads === '{}'")
    page.wait_for_timeout(200)
    assert page.evaluate(copies) == 0


@pytest.fixture
def stub(monkeypatch):
    from yomilamp import translate
    stub = Stub()
    monkeypatch.setattr(translate, "client", stub.client)
    monkeypatch.setattr(translate, "POLL", .1)
    return stub


def test_translate_a_book_and_read_the_notes(stub, page):
    notes = {"猫が本を読んだ。": [{"note": "a plain past", "quote": "読んだ"}]}
    stub.answer = lambda n, t: {"id": n, "translation": f"EN {t}", "notes": notes.get(t, [])}
    upload(page)
    keep(page)
    stub.ended = False
    page.click(".translate")
    page.wait_for_selector("#start:enabled")
    assert "1 sentences" in page.inner_text("#estimate") and "$" in page.inner_text("#estimate")
    page.click("#start")
    page.wait_for_selector(".translate:has-text('Translating')")
    stub.ended = True
    for _ in range(50):
        page.wait_for_timeout(100)
        page.reload()
        page.wait_for_selector(".translate")
        if "100% translated" in page.inner_text(".translate"):
            break
    wait_until(page, "caches.open('books').then(c => c.keys()).then(k => Promise.all(k.map(r => caches.match(r).then(x => x.text())))).then(t => t.some(x => x.includes('EN ')))")
    page.stop_server()  # the downloaded copy has the translation too
    page.reload()
    enter(page)
    tap(page, "猫ねこ")
    assert page.inner_text("#sentence > summary") == "Translation"
    page.click("#sentence > summary")
    assert page.inner_text("#translation") == "EN 猫が本を読んだ。"
    assert page.is_hidden("#notes .note") and "Another note" in page.inner_text("#notes")
    page.keyboard.press("Escape")
    tap(page, "読よんだ")
    assert "a note on this word" in page.inner_text("#sentence > summary") and "a plain past" in page.inner_text("#notes")


def test_sentence_is_marked_while_its_translation_is_open(page):
    marked = """() => [...document.querySelector('foliate-view').renderer.getContents()[0].doc.defaultView.CSS.highlights.get('yl-sentence') ?? []]
      .map(r => { const d = r.cloneContents(); d.querySelectorAll('rt').forEach(x => x.remove()); return d.textContent })"""
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip",
                                   "buffer": make_epub({"a": "<p>猫が本を読んだ。犬は水を飲んだ。</p>"})})
    enter(page)
    tap(page, "猫ねこ")
    assert page.evaluate(marked) == []
    page.click("#sentence > summary")
    assert "not translated yet" in page.inner_text("#translation")
    wait_until(page, f"({marked})().join() === '猫が本を読んだ'")
    tap(page, "水みず")  # it stays open, and the mark moves
    wait_until(page, f"({marked})().join() === '犬は水を飲んだ'")
    page.click("#sentence > summary")
    wait_until(page, f"({marked})().length === 0")
    page.click("#sentence > summary")
    wait_until(page, f"({marked})().length === 1")
    page.keyboard.press("Escape")
    assert page.evaluate(marked) == []


def test_failed_translation_says_why(stub, page):
    import httpx2
    stub.fail = lambda method, path: httpx2.Response(401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid key"}})
    upload(page)
    page.click(".translate")
    page.click("#start")
    for _ in range(50):
        page.wait_for_timeout(100)
        page.reload()
        page.wait_for_selector(".translate")
        if "failed" in page.inner_text(".translate"):
            break
    page.click(".translate")
    assert "invalid key" in page.inner_text("#progress")
    page.wait_for_selector("#start:enabled")


def test_learning_word_is_exported_with_its_sentence(page):
    open_book(page)
    tap(page, "付ついた")
    page.click("#status button[value=learning]")
    saved(page)
    page.goto(page.url.split("/read")[0])
    with page.expect_download() as download:
        page.click("#export a")
    assert download.value.suggested_filename == "yomilamp.apkg"
    from yomilamp import anki, db
    with db.connect() as con:
        [card] = anki.cards(con, "reader@example.com")
    assert card["Word"] == "気が付く" and card["Sentence"] == "<b>気が付いた</b>。"


def test_text_size_is_easy_to_change_and_stays(page):
    size = "parseFloat(getComputedStyle(document.querySelector('foliate-view').renderer.getContents()[0].doc.querySelector('p')).fontSize)"
    # An older version saved its default of 20 without a choice by the reader.
    page.evaluate("localStorage.setItem('reader-settings', '{\"size\": 20, \"margin\": 3}')")
    open_book(page)
    assert page.evaluate(size) == 24
    for _ in range(3):
        page.evaluate("document.querySelector('foliate-view').next()")
        page.wait_for_timeout(450)
    first = page.evaluate(WORDS)[0]["o"]
    page.touchscreen.tap(180, 10)
    for _ in range(2):
        page.click("#larger")
        page.wait_for_timeout(300)
    assert page.evaluate(size) == 28 and page.is_visible("#controls")
    assert first in [w["o"] for w in page.evaluate(WORDS)]
    page.reload()
    page.wait_for_selector("#message", state="hidden")
    assert page.evaluate(size) == 28
    # A size that the reader chose in the older version stays.
    page.evaluate("localStorage.setItem('reader-settings', '{\"size\": 16}')")
    page.reload()
    page.wait_for_selector("#message", state="hidden")
    assert page.evaluate(size) == 16


def test_refused_access_does_not_get_in_the_way_offline(page, monkeypatch):
    open_book(page)
    saved(page)
    page.goto(page.url.split("/read/")[0])
    page.click("button.download")
    page.wait_for_selector("button.download:has-text('✓')")
    wait_until(page, "() => !!navigator.serviceWorker.controller || (navigator.serviceWorker.ready.then(() => location.reload()), false)")

    monkeypatch.delenv("YOMILAMP_USER")  # no header names the reader either
    page.reload()
    page.wait_for_selector("#status:has-text('Open Yomilamp through Tailscale')")
    enter(page)  # the downloaded book still opens
    tap(page, "読よんだ")
    page.click("#status button[value=learning]")
    page.wait_for_timeout(700)
    assert "読む" in page.evaluate("localStorage.outbox")

    monkeypatch.setenv("YOMILAMP_USER", "reader@example.com")
    page.goto(page.url.split("/read/")[0])
    saved(page)
    page.wait_for_selector("#books button.translate:enabled")
    assert page.evaluate("fetch('/api/sync').then(r => r.json())")["words"] == {"読む": "learning"}


def test_translation_file_is_exported_and_imported(page):
    upload(page)
    page.click(".translate")
    with page.expect_download() as download:
        page.click("#export-file")
    text = open(download.value.path(), encoding="utf-8").read()
    assert download.value.suggested_filename == "試験.md" and "猫が本を読んだ。\n" in text
    edited = text.replace("猫が本を読んだ。\n", "猫が本を読んだ。\n> The cat read a book.\n- 読んだ: Past.\n", 1)
    page.set_input_files("#import-file", {"name": "t.md", "mimeType": "text/markdown", "buffer": edited.encode()})
    page.wait_for_selector("#status:has-text('1 translations imported.')")
    assert "translated" in page.inner_text(".translate")
    enter(page)
    tap(page, "読よんだ")
    page.click("#sentence summary")
    assert page.inner_text("#translation") == "The cat read a book."


def test_german_book(page):
    text = "<p>Er rief seine Mutter gestern an. Die Häuser waren alt.</p>"
    page.locator("#file").set_input_files({"name": "b.epub", "mimeType": "application/epub+zip", "buffer": make_epub({"a": text}, language="de")})
    page.locator("#books li a").wait_for()
    page.locator(".translate").wait_for()
    page.locator("#books li a").click()
    wait_until(page, "() => document.getElementById('message').hidden")
    at = {w["text"]: w for w in page.evaluate(WORDS)}
    for tapped in ("rief", "an"):  # both halves open the verb
        page.touchscreen.tap(at[tapped]["x"], at[tapped]["y"])
        page.locator("#sheet").wait_for()
        assert page.locator("#word").text_content() == "rief … an"
        assert page.locator("#kind").text_content() == "verb, from anrufen"
        assert page.locator("#lemma").text_content() == "anrufen"
        marked = page.evaluate("""() => [...document.querySelector('foliate-view').renderer.getContents()[0].doc.defaultView.CSS.highlights.get('yl-word')].map(String)""")
        assert marked == ["rief", "an"]
    page.locator("#sentence summary").click()
    assert "not translated yet" in page.locator("#translation").text_content()
    assert "ruft an, rief an, angerufen" in page.locator("#entries").text_content()
    assert page.locator("#german-credit").is_visible() and not page.locator("#word-credit").is_visible()
    page.locator("#status button[value=learning]").click()
    wait_until(page, """() => document.querySelector('foliate-view').renderer.getContents()[0].doc.querySelectorAll('.yl-learning').length === 2""")
    page.touchscreen.tap(at["Häuser"]["x"], at["Häuser"]["y"])
    wait_until(page, "() => document.getElementById('word').textContent === 'Häuser'")
    assert "das, plural Häuser" in page.locator("#entries").text_content()
    from yomilamp import db
    book = page.url.split("/")[-1]
    with db.connect() as con:
        con.execute("INSERT INTO translation SELECT book, section, start, text, 'He called.', '[[\"rief\", \"a note\"]]', 'm' FROM sentence WHERE book = ? AND start = 0", (book,))
    page.reload()
    wait_until(page, "() => document.getElementById('message').hidden")
    at = {w["text"]: w for w in page.evaluate(WORDS)}
    page.touchscreen.tap(at["an"]["x"], at["an"]["y"])  # the note quotes only the verb
    page.locator("#sheet").wait_for()
    assert page.locator("#sentence summary").first.text_content() == "Translation, and a note on this word"

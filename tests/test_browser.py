"""The reader in Chrome, at the size of a small phone. Skipped when Chrome is not installed."""
import shutil
import socket
import threading
import time

import pytest
import uvicorn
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
    monkeypatch.setenv("YOMILAMP_DEV_USER", "reader@example.com")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(.02)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME)
        page = browser.new_context(viewport={"width": 360, "height": 740}, has_touch=True, is_mobile=True).new_page()
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{port}/")
        yield page
        browser.close()
    server.should_exit = True
    thread.join(5)
    assert not errors


def open_book(page):
    link = '<link rel="stylesheet" href="v.css"/>'
    book = make_epub({"a": link + TEXT, "b": "<p>猫</p>"}, VERTICAL)
    page.set_input_files("#file", {"name": "book.epub", "mimeType": "application/epub+zip", "buffer": book})
    page.click("#books a")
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
    page.select_option("#furigana", "book")
    assert page.evaluate(shown) == [False, True]
    page.select_option("#furigana", "none")
    assert page.evaluate(shown) == [False, False]


def test_bad_upload_is_explained(page):
    page.set_input_files("#file", {"name": "x.epub", "mimeType": "application/epub+zip", "buffer": b"no"})
    page.wait_for_selector("#status.error")
    assert "not an EPUB" in page.inner_text("#status")

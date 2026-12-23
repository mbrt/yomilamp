"""Get sentences from a Yomilamp server and import their translations. It needs only the standard library.

    client.py books
    client.py next <book ID> <number of sentences>
    client.py import <book ID> <file>

YOMILAMP_URL is the server, by default the one on this computer. YOMILAMP_PASSWORD is its password.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("YOMILAMP_URL", "http://127.0.0.1:8770").rstrip("/")
FILES = Path(__file__).resolve().parents[3] / "data" / "translate"


def call(path: str, data: bytes | None = None) -> bytes:
    headers = {}
    password = os.environ.get("YOMILAMP_PASSWORD")
    if password:
        headers["Authorization"] = "Basic " + base64.b64encode(f":{password}".encode()).decode()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, data, headers), timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            reason = json.loads(body)["detail"]
        except (ValueError, KeyError, TypeError):
            reason = e.reason
        hint = " Set YOMILAMP_PASSWORD to the password of the server." if e.code == 401 else ""
        sys.exit(f"Error {e.code}: {reason}{hint}")
    except OSError as e:
        sys.exit(f"{URL} does not answer: {e}. Start the server, or set YOMILAMP_URL.")


def main() -> None:
    # Claude Code would bill the API instead of the subscription.
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        if os.environ.get(name):
            sys.exit(f"{name} is set, so Claude Code may bill the API and not the subscription. Start Claude Code without it.")
    match sys.argv[1:]:
        case ["books"]:
            for b in json.loads(call("/api/books")):
                print(f"{b['id']}  {b['title']}  {b['author']}  {b['translation']['done']} of {b['translation']['total']} sentences translated")
        case ["next", book, number] if number.isdigit():
            text = call(f"/api/books/{book}/translations.md?next={number}").decode()
            wanted = [line[3:] for line in text.split("\n") if line.startswith("## ") and line != "## Names"]
            if not wanted:
                print("No sentence is missing.")
                return
            FILES.mkdir(parents=True, exist_ok=True)
            name = f"{book}-{wanted[0].replace(':', '-')}"
            (FILES / f"{name}.md").write_text(text, encoding="utf-8")
            answer = next(p for n in range(1, 1000) if not (p := FILES / f"{name}.answer-{n}.md").exists())
            print(f"{len(wanted)} sentences, from {wanted[0]} to {wanted[-1]}: {FILES / f'{name}.md'}\nWrite the answer to: {answer}")
        case ["import", book, path]:
            result = json.loads(call(f"/api/books/{book}/translations.md", Path(path).read_bytes()))
            print(f"saved: {result['saved']}, unchanged: {result['unchanged']}, missing: {result['missing']}, problems: {len(result['problems'])}")
            for p in result["problems"]:
                print(f"{p['sentence']}: {p['reason']}")
        case _:
            sys.exit(__doc__)


main()

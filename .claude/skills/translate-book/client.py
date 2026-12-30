"""Get sentences from a Yomilamp server and import their translations. It needs only the standard library.

    client.py books
    client.py next <book ID> <number of sentences>
    client.py import <book ID> <file>

YOMILAMP_URL is the server, by default the one on this computer.
"""
import ast
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("YOMILAMP_URL", "http://127.0.0.1:8770").rstrip("/")
ROOT = Path(__file__).resolve().parents[3]
FILES = ROOT / "data" / "translate"


def call(path: str, data: bytes | None = None) -> bytes:
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, data), timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            reason = json.loads(body)["detail"]
        except (ValueError, KeyError, TypeError):
            reason = e.reason
        sys.exit(f"Error {e.code}: {reason}")
    except OSError as e:
        sys.exit(f"{URL} does not answer: {e}. Start the server, or set YOMILAMP_URL.")


def rules(batch: str) -> str:
    """The rules for translations and notes, as comments, which an import ignores. Every batch has them, because
    an agent forgets them when its context is summarized."""
    # Importing the module would need its dependencies.
    tree = ast.parse((ROOT / "yomilamp" / "translate.py").read_text(encoding="utf-8"))
    texts = {node.targets[0].id: node.value.value for node in tree.body if isinstance(node, ast.Assign)
             and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Constant)}
    german = "language: de" in batch.partition("\n## ")[0].split("\n")
    prompt = texts["PROMPT"].partition("\n\n")[2].replace("{names}", "`## Names` in this file").replace("{language}", "German" if german else "Japanese")
    return "".join(f"<!-- {line} -->\n" for line in (prompt + texts["NOTES_GERMAN" if german else "NOTES"]).split("\n") if line)


def main() -> None:
    # Claude Code would bill the API instead of the subscription.
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        if os.environ.get(name):
            sys.exit(f"{name} is set, so Claude Code may bill the API and not the subscription. Start Claude Code without it.")
    match sys.argv[1:]:
        case ["books"]:
            for b in json.loads(call("/api/books")):
                print(f"{b['id']}  {b['title']}  {b['author']}  {b.get('language', 'ja')}  {b['translation']['done']} of {b['translation']['total']} sentences translated")
        case ["next", book, number] if number.isdigit():
            text = call(f"/api/books/{book}/translations.md?next={number}").decode()
            wanted = [line[3:] for line in text.split("\n") if line.startswith("## ") and line != "## Names"]
            if not wanted:
                print("No sentence is missing.")
                return
            FILES.mkdir(parents=True, exist_ok=True)
            name = f"{book}-{wanted[0].replace(':', '-')}"
            (FILES / f"{name}.md").write_text(rules(text) + "\n" + text, encoding="utf-8")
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

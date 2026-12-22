"""Commands: serve (the default) and update-dictionary."""
import argparse
import sys

import uvicorn

from . import db, dictionary
from .importer import refresh_books


def main():
    parser = argparse.ArgumentParser(prog="yomilamp")
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="start the web server on localhost")
    serve.add_argument("--port", type=int, default=8770)
    commands.add_parser("update-dictionary", help="download JMdict, replace the installed copy, and refresh all books")
    args = parser.parse_args()

    if args.command == "update-dictionary":
        db.DATA.mkdir(parents=True, exist_ok=True)
        dictionary.download(db.DATA / "JMdict_e.gz")
        with db.connect() as con:
            print(f"Installed {dictionary.load(con, db.DATA / 'JMdict_e.gz')} dictionary entries.", flush=True)
        failed = False
        for title, error in refresh_books():
            print(f"Failed: {title}: {error}" if error else f"Refreshed: {title}", flush=True)
            failed |= error is not None
        sys.exit(failed)
    else:
        # Only localhost: a client that connects directly could forge the Tailscale headers.
        uvicorn.run("yomilamp.app:app", host="127.0.0.1", port=getattr(args, "port", 8770))


main()

"""Commands: serve (the default) and update-dictionary."""
import argparse
import logging
import os
import sys

import uvicorn

from . import db, dictionary, kanji, wiktionary
from .importer import refresh_books


def demote(record: logging.LogRecord) -> bool:
    """Log requests without an error at DEBUG. uvicorn logs all requests at INFO."""
    if record.args[4] < 400:  # the status
        record.levelno, record.levelname = logging.DEBUG, "DEBUG"
    return logging.getLogger(record.name).isEnabledFor(record.levelno)


def main():
    parser = argparse.ArgumentParser(prog="yomilamp")
    commands = parser.add_subparsers(dest="command")
    serve = commands.add_parser("serve", help="start the web server")
    serve.add_argument("--host", default="127.0.0.1", help="the address to listen on; other than localhost needs YOMILAMP_USER or --behind-proxy")
    serve.add_argument("--behind-proxy", action="store_true", help="trust the Tailscale-User-Login header; only the proxy that sets it may reach the server")
    serve.add_argument("--port", type=int, default=8770)
    serve.add_argument("--log-level", choices=["debug", "info", "warning"], default="info", help="debug shows every request, info only those with an error")
    update = commands.add_parser("update-dictionary", help="download JMdict, KANJIDIC2, and the German Wiktionary, replace the installed copies, and refresh all books")
    update.add_argument("--if-missing", action="store_true", help="do nothing when a dictionary is installed")
    args = parser.parse_args()

    if args.command == "update-dictionary":
        with db.connect() as con:
            if args.if_missing and all(con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() for table in ("jm_entry", "kanji", "wk_entry")):
                return
        dictionary.download(dictionary.URL, db.DATA / "JMdict_e.gz")
        dictionary.download(kanji.URL, db.DATA / "kanjidic2.xml.gz")
        with db.connect() as con:
            print(f"Installed {dictionary.load(con, db.DATA / 'JMdict_e.gz')} dictionary entries.", flush=True)
            print(f"Installed {kanji.load(con, db.DATA / 'kanjidic2.xml.gz')} kanji.", flush=True)
        failed = False
        try:  # Japanese books must get their update also when the German file is missing
            dictionary.download(wiktionary.URL, db.DATA / "wiktionary-de.jsonl.gz")
            with db.connect() as con:
                print(f"Installed {wiktionary.load(con, wiktionary.parse(db.DATA / 'wiktionary-de.jsonl.gz'))} German entries.", flush=True)
        except (OSError, ValueError) as error:
            print(f"Failed: the German dictionary: {error}", flush=True)
            failed = True
        for title, error in refresh_books():
            print(f"Failed: {title}: {error}" if error else f"Refreshed: {title}", flush=True)
            failed |= error is not None
        sys.exit(failed)
    else:
        host = getattr(args, "host", "127.0.0.1")
        if host != "127.0.0.1" and not args.behind_proxy and not os.environ.get("YOMILAMP_USER"):
            parser.error("Set YOMILAMP_USER or --behind-proxy to use --host. A client that connects directly could forge the Tailscale login.")
        logging.getLogger("uvicorn.access").addFilter(demote)
        uvicorn.run("yomilamp.app:app", host=host, port=getattr(args, "port", 8770), log_level=getattr(args, "log_level", "info"))


main()

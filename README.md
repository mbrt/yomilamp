# Yomilamp

Yomilamp is a web app for reading Japanese EPUB books. Tap a word to see its reading, its form, and its meaning. [docs/design.md](docs/design.md) explains the design and the build order. The app also tracks the words that you know, translates books with grammar notes, works offline, and exports the words that you are learning to Anki.

## Run it

You need [uv](https://docs.astral.sh/uv/).

1. Install the dictionary. This downloads about 10 MB:

   ```
   uv run python -m yomilamp update-dictionary
   ```

2. Start the server:

   ```
   YOMILAMP_DEV_USER=me uv run python -m yomilamp serve
   ```

3. Open `http://127.0.0.1:8770` and add a DRM-free EPUB.

`YOMILAMP_DEV_USER` replaces the login that Tailscale sends. Set it only on a development machine. With `tailscale serve --bg 8770`, leave it out, and the app accepts only users of the tailnet.

JMdict's license asks for an update at least monthly. Run `update-dictionary` again from a scheduled job. It also refreshes all books with the new entries, and the server can keep running. Positions, words, and translations stay.

Books and the database are in `data/`. Set `YOMILAMP_DATA` to use another folder.

## Translate books

Translation uses the [Claude API](https://platform.claude.com/docs/en/build-with-claude/batch-processing) and costs money. Create a key in the Claude Console, and start the server with it:

```
ANTHROPIC_API_KEY=... YOMILAMP_DEV_USER=me uv run python -m yomilamp serve
```

Then select **Translate** under a book. The dialog shows an estimate before anything is sent. `YOMILAMP_MODEL` selects the model. The default is `claude-opus-5-6`, which requires 30-day data retention.

## Test it

```
uv run python -m pytest
```

The browser tests need Chrome and are skipped without it. No test sends anything to the Claude API.

## Licenses

The dictionary is [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project), the property of the Electronic Dictionary Research and Development Group, used under [its license](https://www.edrdg.org/edrdg/licence.html). The reader uses [foliate-js](https://github.com/johnfactotum/foliate-js) (MIT), from the commit in `yomilamp/static/vendor/foliate-js/VERSION`.

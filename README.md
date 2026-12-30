# Yomilamp

Yomilamp is a web app for reading EPUB books in Japanese or German. Tap a word to see its reading, its form, and its meaning. [docs/design.md](docs/design.md) explains the design and the build order. The app also tracks the words that you know, translates books with grammar notes, works offline, and exports the words that you are learning to Anki. For German books, it cannot translate or export to Anki yet.

## Run it

You need [uv](https://docs.astral.sh/uv/).

1. Install the dictionaries of words and kanji. This downloads about 110 MB, of which German is 99 MB:

   ```
   uv run python -m yomilamp update-dictionary
   ```

2. Start the server:

   ```
   YOMILAMP_USER=me uv run python -m yomilamp serve
   ```

3. Open `http://127.0.0.1:8770` and add a DRM-free EPUB. [books/public-domain](books/public-domain/README.md) has one to start with.

`YOMILAMP_USER` names the reader. Everyone who can reach the server is this reader. To give each person their own words and positions, leave it out and run `tailscale serve --bg 8770`. The app then uses the login that Tailscale sends.

JMdict's license asks for an update at least monthly. Run `update-dictionary` again from a scheduled job. It also refreshes all books with the new entries, and the server can keep running. Positions, words, and translations stay.

Books and the database are in `data/`. Set `YOMILAMP_DATA` to use another folder.

## Translate books

Translation uses the [Claude API](https://platform.claude.com/docs/en/build-with-claude/batch-processing) and costs money. Create a key in the Claude Console, and start the server with it:

```
ANTHROPIC_API_KEY=... YOMILAMP_USER=me uv run python -m yomilamp serve
```

Then select **Translate** under a book. The dialog shows an estimate before anything is sent. `YOMILAMP_MODEL` selects the model. The default is `claude-opus-5-6`, which requires 30-day data retention.

### Translate with a Claude subscription

An agent in Claude Code can translate a book instead of the server. This uses the limits of your Claude plan and needs no API key.

1. Add the book to the library.
2. In this repository, start Claude Code without `ANTHROPIC_API_KEY`. If the server is on another computer, set its address, and use a device that Tailscale lets open it:

   ```
   YOMILAMP_URL=https://... claude
   ```

3. Enter `/translate-book 草枕`. To try it first, add a number of sentences: `/translate-book 草枕 100`.

The agent imports each 100 sentences when they are done. If it stops, for example at a usage limit, enter the same command again.

### Edit or move translations

Select **Translate** under a book, and then **Export**. The Markdown file has each sentence with its translation and notes. Edit it, and select **Import** in the same dialog. You can also import it on another server that has the same EPUB file. [docs/design.md](docs/design.md#translation-files) describes the format.

## Deploy it

`Dockerfile` builds the server. The container needs a volume at `/data` and a proxy with HTTPS, which browsers require for offline reading. If the proxy sets `Tailscale-User-Login`, start the server with `serve --host 0.0.0.0 --behind-proxy`, and let only the proxy connect to it. Any other client could forge the header. Without such a proxy, set `YOMILAMP_USER`.

Each push to `main` that changes more than `books/` runs the tests and then publishes two packages to GHCR: the image, and the manifests in `k8s/` that use it. The manifests contain no ingress, namespace, or secrets. The configuration of your cluster adds those, and Flux can apply the rest. The manifests start the server with `--behind-proxy`, so your cluster also needs a `NetworkPolicy` that admits only the proxy. The workflow keeps the 10 newest versions of each package. To go back to an earlier version, revert the commit and push.

## Test it

```
uv run python -m pytest
```

The browser tests need Chrome and are skipped without it. No test sends anything to the Claude API.

On each pull request, GitHub Actions runs all tests and builds the Docker image without publishing it.

## Licenses

The Japanese dictionary is [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project), the property of the Electronic Dictionary Research and Development Group, used under [its license](https://www.edrdg.org/edrdg/licence.html). So is KANJIDIC2, which has the kanji. The parts of the kanji and the stories in [yomilamp/kanji](yomilamp/kanji/README.md) have their own licenses, and the stories do not allow commercial use. The German dictionary comes from [Wiktionary](https://en.wiktionary.org/), under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), in the version that [kaikki.org](https://kaikki.org/dictionary/German/) extracts. The reader uses [foliate-js](https://github.com/johnfactotum/foliate-js) (MIT), from the commit in `yomilamp/static/vendor/foliate-js/VERSION`.

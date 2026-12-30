# Yomilamp: design

Status: main decisions agreed. All build steps work in Chrome with phone emulation, 2026-12-22. Step 4 has run only against a stand-in for the Claude API. They still need a test on a real phone and with a modern novel.

Yomilamp is a web app for reading ebooks in Japanese, and also in [German](#german). This document is about Japanese where it does not say otherwise. The name joins 読み (*yomi*, "reading") and "lamp".

## Goal

Read Japanese novels on a phone, and learn vocabulary from them, without switching to another app for help. Tapping a word shows its reading and meaning. A second tap shows the translation of the sentence, with grammar notes where the sentence needs them. The app remembers which words the reader knows and gives less help on them.

The server prepares all of this once, when a book is added. Reading then uses only saved data, so it is fast and works offline. The app runs on our own server, and only devices on our tailnet can reach it.

### Not goals

- Removing DRM. The app accepts only DRM-free files.
- Manga, scanned books, and OCR.
- Selling or finding books.
- Public access or user registration.

## Success criteria

The first criterion decides whether the project worked. The others can be tested before then.

| # | Criterion | How to check |
| --- | --- | --- |
| 1 | One full novel read on a phone without opening another dictionary or translator | Use it |
| 2 | The word popup opens in under 200 ms (95th percentile) | Browser timing over 100 taps on a phone |
| 3 | Every sentence has a saved translation within 48 hours of import (two batches at most), or is listed as failed | Automated check after each import |
| 4 | At least 98% of content words have a dictionary entry | Automated test on a fixed set of books |
| 5 | At least 95% of generated furigana is correct | 200 randomly chosen words, checked by hand |
| 6 | Furigana printed in the book is never changed | Automated test that compares the ruby before and after import |
| 7 | A novel of 160,000 characters is readable, with word lookup, within 30 s of upload | Automated test |
| 8 | A second device opens the book at the last position read on the first | Automated browser test |
| 9 | Every reading action works with one thumb on a screen 360 px wide | Manual test on a real phone |
| 10 | A downloaded book opens in airplane mode, with word lookup, translations, and grammar notes | Manual test on a real phone |
| 11 | A word marked as known loses its generated furigana in every book, on every device | Automated browser test |
| 12 | Word changes made offline reach the server after reconnection, and none is lost | Automated browser test |
| 13 | At least 27 of 30 sampled translations have no error that changes the meaning | Checked by a person who reads Japanese |
| 14 | Without a fixed reader, the app refuses to listen outside localhost | Automated test |
| 15 | At least 27 of 30 sampled grammar notes are correct and useful | Checked by a person who reads Japanese |
| 16 | The form breakdown is correct for every entry in a fixed list of verb and adjective forms | Automated test |
| 17 | Any part of a book opens in under 1 s | Browser timing on a phone |

The targets in 2, 5, 7, 13, 15, and 17 are proposals. A test page has measured 2 and 17 on a computer, see [Reader test](#reader-test). Nothing has measured the others yet.

## Features

### First version

- **Library.** Upload an EPUB from the phone or the desktop. See covers, progress, and the last book read.
- **Reader.** Horizontal text, pages or scrolling, font size, margins, and a dark theme.
- **Word lookup.** Tap a word to see its reading, dictionary form, part of speech, and English meanings.
- **Kanji details.** Tap a kanji in the popup to see its meaning, readings, parts, and stories that help to remember it. Each part opens in the same way.
- **Form breakdown.** For an inflected word, the popup lists the steps from the dictionary form, for example 読む → causative-passive → ている → past.
- **Furigana.** Four settings: unknown words only (the default), all kanji, only what the book prints, or none.
- **Sentence translation.** From the word popup, show the saved translation of the sentence.
- **Grammar notes.** Some sentences have notes that explain why the author used a form or a word. The popup marks the words that have a note.
- **Word tracking.** Each word is unknown, learning, or known. The reader can mark one word, or all remaining words on a page as known. The app also hides the furigana of words that the reader probably knows.
- **Saved words.** A word marked as learning is saved with its sentence, translation, and grammar notes. Export the saved words as an Anki deck.
- **Position sync.** The server stores the position in each book for each user.
- **Offline reading.** Download a book with its dictionary entries, translations, and grammar notes. Word tracking works offline too.

### Later, if we miss them

- Grammar explanations on request, for sentences without a note
- Hiding the notes on grammar that the reader marks as known
- Dictionary meanings chosen by the model to fit the sentence
- Review of saved words inside the app, because Anki does this already
- Vertical text, as a display setting
- Text to speech
- Pitch accent and names dictionaries
- Stroke order, other words with the same kanji, and own stories
- Formats other than EPUB
- Full-text search

## Why not an existing reader

[ッツ Ebook Reader](https://github.com/ttu-ttu/ebook-reader) is the closest. It has vertical text, furigana settings, and offline use, and we can host it ourselves. Three things are missing:

- It has no dictionary of its own and relies on a browser extension such as Yomitan.
- It keeps books in the browser. Its README warns that iOS may delete them after a period of inactivity.
- It has no sentence translation or word tracking, and the project is in maintenance mode.

Yomitan is [available in Firefox for Android](https://addons.mozilla.org/en-US/firefox/addon/yomitan). We found no confirmation that it works on iOS. On Android, ッツ with Yomitan covers word lookup today, so try that pair before building. What this project adds is translation, word tracking, server-side storage, and lookup that works in any browser.

## Measurements

We ran the proposed tokenizer and dictionary on Natsume Sōseki's *Kokoro* from Aozora Bunko, which has about 164,000 characters. It is one novel from 1914, so repeat this on modern books.

| Measurement | Result | Consequence |
| --- | --- | --- |
| Time to tokenize the novel | 0.3 s | We can process a whole book at import |
| Content words found in JMdict | 98.9% | One dictionary is enough for the first version |
| Printed furigana that the tokenizer reproduces | 71.6% of 4,427 | Printed furigana must always win |
| Sentences | 5,198, with a median of 28 characters | Translating the whole book is affordable |
| Distinct content words | 5,205, of which 2,438 appear once | Marking words one at a time is too slow, so a page action is needed |
| Dictionary entries for the book | 0.6 MB compressed | The offline download is small |
| Running text covered by the 5,000 most frequent words, as tagged in JMdict | 46% | These tags are a poor first guess of what a reader knows |

The 71.6% is not general accuracy, because authors print furigana mostly on unusual readings. For example, Sōseki reads 宅 as うち, and the tokenizer reads it as たく.

The tokenizer also reduced 読まされていた to 読ます, not to 読む. The popup must try both forms, and so must the form breakdown.

### Reader test

A test page showed two annotated books in foliate-js: *Kusamakura*, and *I Am a Cat* (吾輩は猫である) converted from Aozora Bunko. It ran in Chrome on a computer, on an emulated screen 360 px wide. Horizontal text, furigana, swipes, and word taps all worked. The timings below come from *I Am a Cat*, with the processor slowed four times to imitate a phone. A real phone may differ.

| Measurement | Result | Consequence |
| --- | --- | --- |
| Tap to popup, 95th percentile of 100 taps | 61 ms | Within the 200 ms target |
| The same, when a CSS class highlights the word | 359 ms | The highlight must not change the page |
| Opening the longest chapter, about 25,700 words | 5.9 s | Import must split long chapters |
| Opening a part of about 4,000 words | 0.9 to 1.2 s | Too close to the limit |
| Opening a part of about 2,000 words | 0.5 to 0.7 s | Use this size |
| Longest paragraph | about 5,600 words, 2.5 to 2.9 s to open | Import must also split very long paragraphs |

## Design

```
phone or desktop browser (installable web app)
    │  HTTPS, tailnet only
Traefik ingress of the cluster
    │  HTTP, inside the cluster
app server (Python)
    ├── import: EPUB → annotated EPUB
    ├── SQLite: users, books, positions, dictionary, translations, notes, word status
    ├── files: original and annotated EPUBs
    └── translation and notes → Claude Batch API, or a file from an agent
```

### Import

Import has two stages. The book is readable after the first, and translations and grammar notes appear when the second ends.

**Stage 1, on the server, in seconds.** The server keeps the original EPUB and creates an annotated copy. For each chapter it does the following:

1. It extracts the text, and leaves out the printed furigana.
2. It splits the text into words with [Sudachi](https://github.com/WorksApplications/sudachi.rs).
3. It wraps each word in a `<span>` with an ID, and adds generated furigana that CSS can hide.
4. It divides the text into sentences and gives each one an ID.
5. It works out the form breakdown of each inflected word, from the Sudachi output and a table of verb and adjective endings.
6. It splits chapters into parts of at most about 2,000 words, between paragraphs. It splits a longer paragraph at the end of a sentence, and the rest continues without an indent.
7. It stores the JMdict entries for the words in the book, and for the longer and shorter selections around each word. The reader can then change a selection offline.
8. It stores the details of each kanji in these words and entries, of the parts of each kanji, and of the parts of those.

Lookup prefers the longest run of words that is in JMdict, so that set phrases such as 気が付く get their own entry.

The form breakdown uses rules only, so it also works in books imported without translation. Some forms are ambiguous. For example, 食べられる can be passive or potential, and the popup then shows both.

Parts keep the reader fast, because the browser lays out a whole part at once. Each part starts on a new page, so the last page of a part can be partly empty. The table of contents still lists the book's own chapters. We have not tested the split inside a paragraph yet.

The annotated copy can always be created again from the original. A better tokenizer or dictionary therefore needs only a re-import. Positions refer to the original text, so they survive it. Translations and grammar notes are stored with the sentence text, so a re-import pays only for sentences that changed.

**Stage 2, through the Claude API.** The next section describes it.

### Reader

The browser displays the annotated EPUB with [foliate-js](https://github.com/johnfactotum/foliate-js) (MIT). Its README says that the API is not stable, so we pin one commit. It also requires a Content Security Policy that blocks scripts inside books.

The reader shows every book horizontally. Japanese novels are usually laid out vertically, with pages that turn from right to left. The reader therefore overrides both the text direction and the page direction that the book sets. The import does not depend on the direction, so vertical text can come later without a re-import.

The reader also resets the side margins that the book sets. In vertical text, a side margin is a gap between lines or chapters. In *Kusamakura*, one of these margins took up a third of the screen when the text was horizontal.

The reader highlights the tapped word with the [CSS Custom Highlight API](https://developer.mozilla.org/en-US/docs/Web/API/CSS_Custom_Highlight_API). A CSS class on the word makes Chrome lay out the whole part again.

The popup is a sheet at the bottom of the screen. It does not cover the tapped line, and a thumb can reach it.

### Kanji details

A tap on a kanji in the popup replaces the word with the kanji, and the back button returns one step. The data comes from three sources:

- [KANJIDIC2](https://www.edrdg.org/wiki/index.php/KANJIDIC_Project) has the meanings, readings, and stroke counts. `update-dictionary` updates it together with JMdict.
- [KanjiVG](https://kanjivg.tagaini.net/) has the parts. It nests them, so 読 has the part 売, and 売 has the part 士.
- [Kanji Koohii](https://kanji.koohii.com/) has stories that its members wrote for Heisig's *Remembering the Kanji*. The popup shows the two with the most votes. It covers 2,991 kanji, and others show no story.

The parts and the stories are files in `yomilamp/kanji/`, so they cannot disappear, and a server does not download them. The stories are CC BY-NC-SA 3.0, so the app must not be used commercially while it includes them. Each story links to its author, and each kanji to its page on Kanji Koohii. Keywords and texts from Heisig's book are not included, because they are not free.

### German

The language in the metadata of the EPUB selects the import. German books use `german.py`, and all other books count as Japanese. The splitting into parts, the sync, and the offline copy are the same for both.

- **Words.** spaCy's small German model splits the text and tags each word. We do not use its base forms, because some are wrong, such as *mitkommsen* for *mitkommst*. The base forms come from the dictionary.
- **Dictionary.** The entries come from the English Wiktionary. The popup shows the article and the plural of a noun, and the main forms of a verb. If a word has no entry, lookup tries older spellings (*mußt*), then endings, and then the two halves of a compound. A compound gets the article and the plural of its last part. If that part has two genders, the popup shows both, because the import cannot tell which one fits.
- **Separated verbs.** In *Er rief seine Mutter an*, the words *rief* and *an* are one word with two spans, and a tap on either opens *anrufen*. Wiktionary lists such pairs. If it does not list a pair, and the prefix joins with almost any verb, the popup shows the entries of both. The second span has the start of the verb in `data-v`.
- **Word status.** The key of a German word starts with `de:`, so that it can never be the key of a Japanese word. A known word looks like an unknown one, because German has no furigana. The page action and the guesses are therefore not available.

| Measurement | *Der Prozess* | *Die Verwandlung* |
| --- | --- | --- |
| Content words with an entry, without names | 99.5% | 99.5% |
| Separated verbs that open as the right verb, of 30 random ones | 28 | 29 |
| Time to import | 12 s | 3 s |

A person has not checked these results. Claude judged the samples of verbs, and nobody has counted the separated verbs that the import misses. The import of a German book needs about 450 MB of memory.

Translation works as in the next section, with these differences:

- The notes are for a reader at about CEFR level B1. They explain Konjunktiv, modal particles, and long participle phrases, and skip cases and basic tenses.
- A request has up to 4,500 characters instead of 1,500, because German sentences are longer.
- A quote must be whole words, so that *an* does not match inside *Mann*. The note on a separated verb quotes only the verb, and a tap on either half shows it.
- A possible name is a word that spaCy tags as a name, or a noun that has no dictionary entry.
- The first estimate assumes fewer tokens for each character. For *Der Prozess* with notes, it is $4 to $11 with Opus 5.6. No job has measured it yet.
- The import leaves out the English license that Project Gutenberg adds to its books.

The Anki export has a deck for each language. A German card shows the article and the plural of a noun, or the main forms of a verb. For a separated verb, the sentence marks only the verb and not its prefix.

The ID of a Wiktionary entry comes from the word and its part of speech, so a saved word keeps its entry after an update of the dictionary.

### Translation and grammar notes

The server sends the book in groups of about 30 consecutive sentences, each with its ID. Each group also carries the text before and after it, and a list of names with fixed English spellings, so that names stay the same throughout the book. The server makes this list once for each book: Sudachi finds the names that occur at least three times, and one request outside the batch asks the model for their spelling.

The same request asks for grammar notes. For each sentence, the model returns the translation and a list of notes, which is often empty. It writes a note only when the form or the word choice carries a meaning that the translation and the dictionary entry do not show. For example:

> **読まされていた**: he was being made to read. 読んでいた would only say that he was reading, without the sense that someone forced him.

The prompt sets these rules for notes:

- Explain grammar from about JLPT level N3 upward, nuance, word choice, and literary forms. Skip basic forms such as the て-form and the plain passive. The level is approximate, because the JLPT publishes no official grammar list.
- Write at most one note for a sentence, and none for most sentences. In the first comparison, without this rule, Opus 5.6 wrote 159 notes for 90 sentences.
- Write one to three sentences in English.
- Explain why the form is used. The form breakdown already says which form it is.
- Quote the words that the note explains, exactly as they appear in the sentence.

The server drops a note if its quote is not in the sentence. The quote also ties the note to its words, so the popup can mark them. Notes are collapsed under the translation, and the note for the tapped word comes first. The text of the book shows no marks.

The requests go through the [Batch API](https://platform.claude.com/docs/en/build-with-claude/batch-processing), which costs half the normal price. Most batches finish within one hour, and the limit is 24 hours. The server checks that each ID comes back exactly once. It sends the missing sentences again once, and the popup then says that they have no translation.

The server saves every step, so it continues after a restart. If the answer to a batch request gets lost, it looks for the batch in the API's list before it sends anything again, because a second batch would cost twice. Translations stay on the server when a book is deleted, so adding the same file again costs nothing.

Estimated cost for one novel the size of *Kokoro*, at [prices on 2026-12-22](https://platform.claude.com/docs/en/about-claude/pricing):

| Model | Translation only | Translation and notes |
| --- | --- | --- |
| Claude Opus 5.6 | $3.30 | $4.95 |
| Claude Sonnet 5.6 | $1.65 | $2.48 |
| Claude Haiku 5.5 | $0.08 | $0.12 |

The estimate assumes 400,000 input and 250,000 output tokens for the translation. Notes add 165,000 output tokens, if 40% of the sentences have notes of about 80 tokens in total. Nobody has measured these counts.

The real cost may be higher. Opus 5.6 and Sonnet 5.6 always think before they answer, thinking is billed as output, and the estimate does not include it. The model comparison below measures it. Before it sends a book, the server shows an estimate from the length of the text. It does not use the API to count tokens, because that would send the text before the reader agrees. After the first job, the estimate uses the measured tokens of the last job. The reader can also translate only the next 100 sentences, to measure the cost and to judge the quality.

The model is a setting, with Opus 5.6 as the default. Before the first full book, we translate the same chapter with each model and compare 30 sentences and 30 notes. The API key stays on the server.

The whole text of each book leaves our server. The Batch API stores requests and results for up to 29 days, and the server deletes each batch after it saves the results. Opus 5.6 also requires 30-day data retention. On the library page, the reader can ask for translation and notes, or for translation only, at any time after the upload. Until then, no text leaves the server.

### Translation files

The server also imports translations from a Markdown file, and exports a book in the same format. A person can edit such a file, and an agent can write one. Claude Code can therefore translate a book on a Claude subscription, without the API.

```markdown
# 草枕
author: 夏目 漱石
book: 6d4d4ed5eda3f612
model: claude-opus-5-6

## Names
- 那美: Nami

## 3:120
山路を登りながら、こう考えた。
> Climbing the mountain path, I thought this.
- ながら: Shows that the thinking happens during the climb.
```

`3:120` is the chapter file and the start of the sentence, as in the database. The `book` line is required, and its ID comes from the EPUB file. The file of a German book also has the line `language: de`, which tells the agent's client which rules to give. The Japanese text is optional in an import. If it is there, it must match the book.

- `GET /api/books/{id}/translations.md` returns the whole book. With `?next=100`, it returns the next 100 sentences without a translation, and the sentences around them as comments, with their translations.
- `POST` to the same path imports a file. It saves the valid sentences, and lists the others with a reason. A note whose quote is not in the sentence is left out.
- Imported translations replace existing ones. A sentence without a translation in the file keeps the one it has.
- The server refuses an import while a job of the Batch API runs for the book.
- Agents and jobs share the spelling of names. An agent also lists recurring words there, so that a later session translates them in the same way. A job asks the model for names only if the book has none.

The skill `translate-book` in `.claude/skills/` is the agent's side. One subagent translates the whole book, 100 sentences at a time, and imports each batch. The server knows what is missing, so the agent can stop and continue, and it loses nothing when Claude Code summarizes a long session. The agent `book-translator` in `.claude/agents/` lets that happen at 100,000 tokens, because every step reads the whole context again. A batch adds about 11,000 tokens. Each batch file starts with the translation rules from `translate.py`, so a summary cannot lose them.

### Word tracking

The word status belongs to the user and the dictionary form of the word, not to the book. Marking 読む as known therefore applies to 読んだ in every book. The status is stored apart from the annotated EPUB, and the browser applies it as CSS classes when it shows a page. A change never needs a re-import. Hiding furigana makes the browser lay out the part again. In parts of about 2,000 words, this took 21 to 134 ms in the reader test.

A new user starts in one of two ways:

- Import a word list, for example a text export from Anki.
- Start with every word unknown, and use the page action to mark the rest of a page as known.

Only the reader marks a word as learning or known. The app adds one guess of its own: an unknown word is *probably known* after 8 sightings on at least 3 days, without a tap. Its furigana disappears, as for a known word.

- Only words written with kanji count, because furigana helps only with kanji.
- Sightings within the same 1,500 characters count once, and so does reading the same place again.
- A page counts only if it stays open long enough to read at 1,200 characters per minute, and at least 3 s.
- A tap on the word brings the furigana back and starts the count again. A tap never changes the status of a learning or known word.
- The library page lists the guesses. The reader can confirm or reset them.

The server computes the guess from the stored sightings, so new limits apply at once, and sightings from all devices add up. The limits are a first choice. Without any taps, they would hide the furigana of about 1,100 of the 10,800 different kanji words in *I Am a Cat*, and 330 of the 5,200 in *Kusamakura*. A limit of 3 sightings would hide about 3,300 and 1,400.

### Saved words

When the reader marks a word as learning, the server saves the sentence, the title of the book, and the dictionary entries that the popup showed. The sentence is a copy, so it survives when the book is deleted. If the reader marks the word again in another place, the new sentence replaces the old one. If the popup showed a set phrase, the card shows the phrase.

The export is an Anki package with one card for each learning word, in a deck for each language. It reads the translation and the notes at the time of the export, so a translation that arrives later is included. A word keeps its ID in every export. Anki then updates the card and keeps its reviews. We checked this with the import code of Anki 25.09.2.

### Offline and sync

A service worker stores the app. When a file of the app changes, the browser installs the new copy in the background and uses it from the next page on. The browser stores each downloaded book with its dictionary entries, translations, grammar notes, and the user's word statuses. After a new import, the library page replaces the downloaded copy. The browser also keeps the cover of every book in the library, so the library page looks the same without a connection. Changes made offline wait in a queue with their time. When the server is reachable again, the latest change to each word or position wins.

The pages never wait for the server to show what is on the device, because outside the tailnet a request can hang instead of failing. The library shows its saved list and connects in the background. After a failure, it tries again every 15 seconds while it is visible, and when the reader returns to it. A book opens at the position saved on the device. If the server then reports a newer position, the book goes there, unless the reader has already moved. Opening a book does not save a position.

### Access

The app runs in a Kubernetes cluster, behind the same ingress as the other apps:

- Traefik provides HTTPS, which browsers require for offline support. It uses the wildcard certificate of the cluster, so the name of the app does not appear in a public log.
- Only Tailscale clients can reach the app. Traefik asks an authentication service in the cluster about each request, and the grants in the tailnet policy decide who may open the app. Everyone with a grant can also delete books and start paid translations.
- Traefik passes the login to the app in the header `Tailscale-User-Login`. Each reader has their own words and positions, and all readers share the books.
- A client that connects directly could forge the header, so the cluster must have a `NetworkPolicy` that admits only Traefik. The server refuses to listen on other addresses than localhost without `--behind-proxy` or `YOMILAMP_USER`.
- Nobody enters a password. A login page would break offline use, because a page from the service worker cannot show it. If the check refuses a request, downloaded books still open and changes wait in the queue.

Without a cluster, `tailscale serve` can set the same header. `YOMILAMP_USER` instead names one reader for all requests.

### Dictionary license

[JMdict](https://www.edrdg.org/edrdg/licence.html) is CC BY-SA 4.0. The license asks web dictionaries to show an acknowledgement on each screen that displays entries, and to update the data at least monthly. The popup carries a one-line credit. The command `update-dictionary` updates the data and then imports every book again, so that the books show the new entries. A scheduled job must run it. After an update, each device downloads its offline books again.

## Decisions taken

| Decision | Choice | Rejected alternative |
| --- | --- | --- |
| Client | Web app that installs to the home screen | Native apps: two codebases and app stores |
| Server | Python with FastAPI | Node: Sudachi's maintained binding is for Python |
| Storage | SQLite and files | PostgreSQL: a second service for a few users |
| Translation | The whole book, once, at import | On tap: needs a connection, makes the reader wait, and costs more if used often |
| Grammar notes | At import, in the translation request, only where useful | A live button: needs a connection. A note on every sentence: costs more and hides the useful ones. A separate batch: pays for the input twice |
| Form breakdown | Rules, at import | Model notes: missing from sentences without a note and from books without translation |
| Translation source | Claude Batch API | Local model: our development machine has no suitable graphics card |
| Translation files | Markdown | JSON and TOML: need escaping, and were about 20% larger for 330 saved translations. YAML: 159 of 735 texts break without quotes |
| Translation on a subscription | An agent in Claude Code, which imports a file | Claude Code on the server: needs the CLI and a personal token in the container |
| Study method | Word status in the app, reviews in Anki | Own review system: Anki already does it |
| Words never looked up | A guess, separate from known words | Mark them as known: the reader may have guessed the word or read the furigana, and could not review the mistakes |
| Word splitting | On the server, at import | In the browser: a 70 MB dictionary on the phone |
| Starting point | New app | Fork of ッツ: its storage is built around the browser |
| Text direction | Horizontal only | Vertical: the usual layout of printed novels, but harder to display with furigana on a phone, and not needed for reading or lookup |
| Formats | EPUB | PDF: its text has no reliable reading order |
| Kanji stories | Kanji Koohii, as a file in the repository | Anki decks: most copy Heisig's book. Stories from a model: no votes from learners. A download at each installation: the source may disappear |
| Parts of a kanji | KanjiVG | KRADFILE: a flat list, so parts have no parts |
| German | The same app, with one language for each book | A second app: sync, offline reading, and deployment twice. Plugins for languages: too much for two |
| Meanings | English | Other languages: the JMdict license covers only its Japanese and English parts |
| Deployment | One container | Several services |
| Access | The ingress of the cluster, which identifies each reader with Tailscale | Tailscale in the pod: adds a second container and a device to maintain. A password: one more secret, and it does not tell readers apart |

## Risks

- **foliate-js on a real phone.** The reader test passed only in Chrome on a computer. Real speed, use with one thumb, and Safari on iOS are not tested. A modern novel may also have styles that the two test books do not have. Test all of these during build step 2. If foliate-js fails, choose another renderer. The server design does not change.
- **Wrong word boundaries.** The popup shows the longest dictionary match first, and buttons for the other matches that cover the tapped word.
- **Wrong dictionary form.** The status would then attach to the wrong word, as with 読ます above. The popup lets the reader choose the right entry, and the import tests cover common verb endings.
- **Translations refused or missing.** The model can decline some passages. Word lookup still works there, and the popup says that no translation exists.
- **Wrong translations.** The popup always shows the dictionary entry too, and labels the translation as generated.
- **Wrong or unhelpful grammar notes.** The popup labels them as generated and keeps them collapsed. The form breakdown does not depend on them.
- **Wrong form breakdown.** The rules can misread a form or not recognise it. The popup shows every reading that the rules allow, and shows no breakdown when none fits.
- **Browser storage deleted on iOS.** Books can be downloaded again. Word changes that have not yet reached the server would be lost, so the app sends them as soon as it can.

## Build order

1. Test foliate-js with annotated text, shown horizontally, in Chrome with phone emulation. This is done. Compare the models on one chapter, for translations and grammar notes, and measure the tokens.
2. Build import stage 1, library, reader, and word lookup with the form breakdown. From here the app is usable. Test it on a real phone, with a modern novel.
3. Add position sync, word tracking, and furigana settings.
4. Add translation and grammar notes at import.
5. Add offline reading.
6. Add saved words and Anki export.

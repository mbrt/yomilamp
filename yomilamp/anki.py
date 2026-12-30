"""The words that a user is learning, as an Anki deck."""
import html
import io
import json

import genanki

from .dictionary import Dictionary

CSS = """.card { font: 20px/1.6 system-ui, sans-serif; text-align: center; max-width: 34rem; margin: auto }
.word { font-size: 2.2rem } .sentence { font-size: 1.3rem } .sentence b { color: #b07400 }
.meaning, .note { text-align: start } .meaning ol { margin: .2rem 0 .6rem } .source { color: #888; font-size: .75rem }"""
FRONT = '<div class="word" lang="ja">{{Word}}</div>{{#Sentence}}<p class="sentence" lang="ja">{{Sentence}}</p>{{/Sentence}}'
BACK = """{{FrontSide}}<hr id="answer"><div lang="ja">{{Reading}}</div><div class="meaning">{{Meaning}}</div>
{{#Translation}}<p>{{Translation}}</p>{{/Translation}}{{#Note}}<div class="note">{{Note}}</div>{{/Note}}
<p class="source">{{Source}}<br>Dictionary: JMdict, EDRDG, CC BY-SA 4.0</p>"""
FIELDS = ["Word", "Reading", "Meaning", "Sentence", "Translation", "Note", "Source"]
# Anki recognizes the deck and the note type by these numbers. Do not change them.
MODEL = genanki.Model(1735905201, "Yomilamp", fields=[{"name": f} for f in FIELDS],
                      templates=[{"name": "Word", "qfmt": FRONT, "afmt": BACK}], css=CSS)
DECK = 1735905202


def _meaning(entries: list[dict]) -> str:
    out = []
    for e in entries[:3]:
        head = f"<div lang=\"ja\">【{html.escape('・'.join(e['r'][:2]))}】</div>" if len(entries) > 1 else ""
        out.append(head + "<ol>" + "".join(f"<li>{html.escape('; '.join(s['g']))}</li>" for s in e["s"][:4]) + "</ol>")
    return "".join(out)


def cards(con, user: str) -> list[dict]:
    dictionary = Dictionary(con)
    # German words need a deck of their own, with the entries of Wiktionary.
    rows = con.execute("""SELECT w.lemma, entries, title, s.text, start, begin, end, english, notes FROM word w
        LEFT JOIN saved s USING (user, lemma) LEFT JOIN translation t USING (book, section, start, text)
        WHERE w.user = ? AND w.status = 'learning' AND w.lemma NOT LIKE 'de:%' ORDER BY w.time, w.lemma""", (user,)).fetchall()
    result = []
    for lemma, ids, title, text, start, begin, end, english, notes in rows:
        ids = json.loads(ids or "[]") or [i for i, _ in sorted(dictionary.find(lemma), key=lambda f: f[1])]
        entries = [e for i in ids if (e := dictionary.find_entry(i))]
        # A phrase such as やり切れない is saved under the word 切れる, but the card shows the phrase.
        word = lemma
        if entries and not any(lemma in e["k"] + e["r"] for e in entries):
            word = (entries[0]["k"] or entries[0]["r"])[0]
        sentence = ""
        if text:
            a, b = begin - start, end - start
            sentence = f"{html.escape(text[:a])}<b>{html.escape(text[a:b])}</b>{html.escape(text[b:])}"
        result.append({
            "lemma": lemma, "Word": html.escape(word), "Sentence": sentence, "Source": html.escape(title or ""),
            "Reading": html.escape("・".join(dict.fromkeys(e["r"][0] for e in entries[:3]))),
            "Meaning": _meaning(entries), "Translation": html.escape(english or ""),
            "Note": "".join(f"<p><b lang=\"ja\">{html.escape(q)}</b> {html.escape(n)}</p>" for q, n in json.loads(notes or "[]")),
        })
    return result


def deck(con, user: str) -> bytes:
    result = genanki.Deck(DECK, "Yomilamp")
    for card in cards(con, user):
        # The same word keeps its ID, so a later export updates the card and keeps its reviews.
        result.add_note(genanki.Note(MODEL, [card[f] for f in FIELDS], guid=genanki.guid_for("yomilamp", card["lemma"])))
    out = io.BytesIO()
    genanki.Package(result).write_to_file(out)
    return out.getvalue()

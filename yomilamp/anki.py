"""The words that a user is learning, as an Anki deck for each language."""
import html
import io
import json

import genanki

from . import wiktionary
from .dictionary import Dictionary
from .german import compound_forms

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
GERMAN_MODEL = genanki.Model(1735905203, "Yomilamp German", fields=[{"name": "Forms" if f == "Reading" else f} for f in FIELDS], css=CSS, templates=[{
    "name": "Word", "qfmt": FRONT.replace('lang="ja"', 'lang="de"'),
    "afmt": BACK.replace('lang="ja"', 'lang="de"').replace("{{Reading}}", "{{Forms}}").replace("JMdict, EDRDG,", "Wiktionary,")}])
GERMAN_DECK = 1735905204


def _meaning(entries: list[dict]) -> str:
    out = []
    for e in entries[:3]:
        name, lang = (f"【{'・'.join(e['r'][:2])}】", "ja") if e["r"] else (e["k"][0], "de")
        head = f"<div lang=\"{lang}\">{html.escape(name)}</div>" if len(entries) > 1 else ""
        out.append(head + "<ol>" + "".join(f"<li>{html.escape('; '.join(s['g']))}</li>" for s in e["s"][:4]) + "</ol>")
    return "".join(out)


def cards(con, user: str) -> list[dict]:
    of_japanese, of_german = Dictionary(con), wiktionary.Dictionary(con)
    rows = con.execute("""SELECT w.lemma, entries, title, s.text, start, begin, end, english, notes FROM word w
        LEFT JOIN saved s USING (user, lemma) LEFT JOIN translation t USING (book, section, start, text)
        WHERE w.user = ? AND w.status = 'learning' ORDER BY w.time, w.lemma""", (user,)).fetchall()
    result = []
    for lemma, ids, title, text, start, begin, end, english, notes in rows:
        german, ids = lemma.startswith("de:"), json.loads(ids or "[]")
        if german:
            entries = [e for i in ids or of_german.find(lemma[3:]) if (e := of_german.find_entry(i))]
        else:
            ids = ids or [i for i, _ in sorted(of_japanese.find(lemma), key=lambda f: f[1])]
            entries = [e for i in ids if (e := of_japanese.find_entry(i))]
        # A phrase such as やり切れない is saved under the word 切れる, but the card shows the phrase.
        word = lemma.removeprefix("de:")
        if entries and not german and not any(lemma in e["k"] + e["r"] for e in entries):
            word = (entries[0]["k"] or entries[0]["r"])[0]
        sentence = ""
        if text:
            a, b = begin - start, end - start
            sentence = f"{html.escape(text[:a])}<b>{html.escape(text[a:b])}</b>{html.escape(text[b:])}"
        result.append({
            "lemma": lemma, "Word": html.escape(word), "Sentence": sentence, "Source": html.escape(title or ""),
            # The article and the plural of a German noun, or the main forms of a verb.
            "Reading": html.escape(entries[0]["h"] if entries and entries[0]["k"][0] == word else compound_forms(word, entries)) if german
            else html.escape("・".join(dict.fromkeys(e["r"][0] for e in entries[:3]))),
            "Meaning": _meaning(entries), "Translation": html.escape(english or ""),
            "Note": "".join(f"<p><b lang=\"{'de' if german else 'ja'}\">{html.escape(q)}</b> {html.escape(n)}</p>" for q, n in json.loads(notes or "[]")),
        })
    return result


def deck(con, user: str) -> bytes:
    japanese, german = genanki.Deck(DECK, "Yomilamp"), genanki.Deck(GERMAN_DECK, "Yomilamp German")
    for card in cards(con, user):
        deck, model = (german, GERMAN_MODEL) if card["lemma"].startswith("de:") else (japanese, MODEL)
        # The same word keeps its ID, so a later export updates the card and keeps its reviews.
        deck.add_note(genanki.Note(model, [card[f] for f in FIELDS], guid=genanki.guid_for("yomilamp", card["lemma"])))
    out = io.BytesIO()
    genanki.Package([d for d in (japanese, german) if d.notes] or japanese).write_to_file(out)
    return out.getvalue()

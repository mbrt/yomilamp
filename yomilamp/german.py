"""German: words, sentences, separated verbs, and compounds."""
import re
from collections import Counter

from .annotate import Annotator, text_runs
from .forms import Morph, Word

# Tags of the STTS tag set that spaCy uses, and the parts of speech in Wiktionary that fit them, the best first.
FITS = [("VV", "verb"), ("VA", "verb"), ("VM", "verb"), ("NE", "name noun"), ("NN", "noun name"), ("ADJ", "adj verb adv num"), ("ADV", "adv adj particle conj"),
        ("ART", "article det num"), ("APPRART", "contraction prep"), ("AP", "prep contraction postp"), ("KO", "conj particle"), ("ITJ", "intj"),
        ("CARD", "num"), ("PTKVZ", "adv prefix prep adj particle"), ("PTK", "particle adv prep conj"), ("PWAV", "adv conj"), ("PAV", "adv"), ("PROAV", "adv"), ("P", "pron det article")]
KINDS = {"adj": "adjective", "adv": "adverb", "prep": "preposition", "conj": "conjunction", "pron": "pronoun", "det": "determiner", "intj": "interjection",
         "num": "number", "postp": "postposition", "prep_phrase": "phrase"}
# Prefixes that join with almost any verb, so that the dictionary does not list all the results.
FREE = set("""ab an auf aus auseinander aneinander beisammen bei beiseite da davon durch ein empor entgegen fort gegenüber heim her herab heran herauf heraus
    herbei herein herüber herum herunter hervor hin hinab hinauf hinaus hinein hinterher hinüber hinunter hinweg hinzu los mit nach nieder rauf raus rein rüber
    rum runter um umher unter vor voran voraus vorbei vorüber weg weiter zu zurück zusammen über überein""".split())
OPEN, CLOSE = "»«„“”\"‚‘’›‹(", "»«“”\"‘’›‹)"
_END = re.compile(rf"[.!?…]+[{CLOSE}]*(?=\s|$)")
_SHORT = re.compile(r"(?:^|[\s(»„«“])(?:\w|\d+|Dr|Prof|Hr|Hrn|Fr|Frl|St|Nr|Bd|usw|bzw|ca|vgl|geb|gest|z\.\s?B|d\.\s?h|u\.\s?a|s\.\s?o)\.$")
LINKS = ("", "s", "es", "n", "en", "er", "e", "ens")


def sentences(text: str, starts_name=lambda at: True) -> list[tuple[int, int]]:
    """Return (start, end) of each sentence. starts_name(offset) tells whether a noun or a name starts there."""
    cuts = []
    for m in _END.finditer(text):
        after = re.compile(rf"\s*[—–-]*\s*[{re.escape(OPEN)}]*").match(text, m.end()).end()
        if after == len(text):
            break
        if text[after].islower():  # »Was ist geschehen?« dachte er.
            continue
        # The full stop in K. Leni or 3. Mai ends no sentence, but the one in »sagte K. Er ging« does.
        if _SHORT.search(text, 0, m.end()) and m[0] == "." and starts_name(after):
            continue
        cuts.append(m.end())
    out, start = [], 0
    for end in [*cuts, len(text)]:
        s = text[start:end]
        if s.strip():
            out.append((start + len(s) - len(s.lstrip()), end - len(s) + len(s.rstrip())))
        start = end
    return out


def spellings(form: str) -> list[str]:
    """The form, and how it is spelled today: mußt, gesehn, höhern, Thür."""
    form = form.replace("\u00ad", "")
    found = [form]
    for old, new in ((r"ß", "ss"), (r"hn$", "hen"), (r"([^e])r([nm])$", r"\1er\2"), (r"ern$", "eren"), (r"([Tt])h", r"\1"), (r"ieng", "ing"), (r"’", "'")):
        if (changed := re.sub(old, new, form)) != form:
            found.append(changed)
    return found


class Tagger:
    """One import uses one tagger, so that its memory is free afterwards."""

    def __init__(self):
        import de_core_news_sm  # slow to load, and only German books need it
        self.nlp = de_core_news_sm.load(exclude=["ner", "parser", "lemmatizer", "morphologizer", "attribute_ruler"])

    def morphs(self, text: str) -> list[Morph]:
        # Page numbers such as [51] can touch a word. The offsets must stay the same.
        doc = self.nlp(re.sub(r"\[\d+\]|\s", lambda m: " " * len(m[0]), text))
        return [Morph(t.text, "", "", "", (t.tag_,), t.idx, t.idx + len(t.text)) for t in doc if not t.is_space]


def is_word(m: Morph) -> bool:
    return any(c.isalnum() for c in m.surface)


def is_verb(m: Morph) -> bool:
    return m.pos[0] in ("VVFIN", "VVIMP", "VAFIN", "VMFIN")


def names(texts, dictionary) -> tuple[Counter, dict[str, str]]:
    """How often each possible name occurs, and a sentence with it."""
    count, example, morphs = Counter(), {}, Tagger().morphs
    for text in texts:
        for m in morphs(text):
            # The tagger takes many names for nouns, but the dictionary does not have those.
            if is_word(m) and m.surface[0].isupper() and (m.pos[0] == "NE" or m.pos[0] == "NN" and not dictionary.find(m.surface)):
                count[m.surface] += 1
                example.setdefault(m.surface, text)
    for name in [n for n in count if n.endswith("s") and n[:-1] in count]:  # Gregors
        count[name[:-1]] += count.pop(name)
    return count, example


def compound_forms(lemma: str, entries: list[dict]) -> str:
    """The article and the plural of a compound, from the entries of its last part: das, plural Fensterbleche.

    If the last part has several genders, the result has all of them.
    """
    found = {}
    for e in entries:
        last = e["k"][0]
        if e["s"][0]["p"][0] == "noun" and e["h"] and lemma != last and lemma.lower().endswith(last.lower()):
            first, tail = lemma[:-len(last)], lemma[-len(last):]
            article, plural, form = e["h"].partition("plural ")
            found.setdefault(article.strip(", "), article + plural + (first + (form if tail[0].isupper() else form.lower()) if form else ""))
    return " or ".join(found.values())


class GermanAnnotator(Annotator):
    line_break = " "

    def __init__(self, dictionary, tokenizer: Tagger | None = None, **options):
        super().__init__(dictionary, tokenizer or Tagger(), **options)
        self.known: dict[tuple, tuple] = {}

    class kinds:  # the records already have the English name
        get = staticmethod(lambda kind, _: kind)

    def _read(self, body):
        runs = text_runs(body)
        for r in runs:
            morphs = self.tokenizer.morphs(r.text)
            nouns = {m.start for m in morphs if m.pos[0] in ("NN", "NE", "ADJA")}
            r.sentences = sentences(r.text, nouns.__contains__)
            r.pieces = sum(map(is_word, morphs))
            r.words = self._words(morphs, r.sentences)
            if any(el.get("id") in ("pg-header", "pg-footer") for el in (r.block, *r.block.iterancestors())):
                r.words, r.sentences = [], []  # the English license of Project Gutenberg
        return runs

    def _words(self, morphs: list[Morph], ends: list[tuple[int, int]]) -> list[Word]:
        words, prefix_of, used = [], {}, set()
        for a, b in ends:
            inside = [m for m in morphs if a <= m.start < b]
            for k, m in enumerate(inside):
                j = self._verb_of(inside, k)
                if j is not None and id(inside[j]) not in prefix_of:
                    prefix_of[id(inside[j])] = m
                    used.add(id(m))
        for m in morphs:
            if is_word(m) and id(m) not in used:
                prefix = prefix_of.get(id(m))
                words.append(Word([m, prefix] if prefix else [m]))
        return words

    # --- separated verbs ---

    def _verb_of(self, ms: list[Morph], k: int) -> int | None:
        """The place of the verb that the prefix at k belongs to."""
        prefix, tagged = ms[k].surface.lower(), ms[k].pos[0] == "PTKVZ"
        after = ms[k + 1] if k + 1 < len(ms) else None
        if not k or not ms[k].surface.islower() or not (tagged or after is None or not is_word(after) or after.surface in ("und", "oder")):
            return None
        if after and after.surface == "und" and k + 2 < len(ms) and ms[k + 2].surface in ("ab", "her", "nieder", "zu", "aus", "davon"):
            return None  # auf und ab, hin und her
        if ms[k - 1].surface == "und" and k > 1 and ms[k - 2].surface in ("auf", "hin", "ab", "auf-", "hin-"):
            return None
        if not tagged and not is_word(ms[k - 1]):
            return None
        for j in range(k - 1, -1, -1):
            m = ms[j]
            if m.surface in (";", ":"):
                return None
            starts_clause = j == 0 or not is_word(ms[j - 1])  # where the tagger can take a verb for a noun
            if not m.pos[0].startswith("V") and not (starts_clause and m.pos[0] in ("NN", "NE", "ADJD", "FM", "XY")):
                continue
            listed = self._separated(m.surface, prefix)
            if not listed and not is_verb(m):
                continue
            if not is_word(ms[j + 1]) and j + 1 != k and self._subordinate(ms, j):
                continue  # the verb at the end of an inner clause: das Angebot, das man ihm machte, aus
            free = prefix in FREE and m.pos[0].startswith("VV") and self._verbs(m.surface)
            return j if listed or free and (tagged or prefix not in ("mit", "da", "davon", "um", "über", "weiter", "zu", "durch")) else None
        return None

    @staticmethod
    def _subordinate(ms: list[Morph], j: int) -> bool:
        """Whether the clause that ends with the verb at j starts with a word such as das, wenn, or wie."""
        first = j
        while first and is_word(ms[first - 1]):
            first -= 1
        return any(m.pos[0] in ("KOUS", "PRELS", "PRELAT", "PWS", "PWAT", "PWAV") for m in ms[first:min(first + 3, j)])

    def _separated(self, verb: str, prefix: str) -> list[int]:
        found = [i for s in spellings(verb.lower()) for i in self.dictionary.find(f"{s} {prefix}")]
        return [i for i in found if " " not in self.dictionary.entry(i)["k"][0]]  # not a phrase such as gar nicht

    def _verbs(self, form: str) -> list[int]:
        found = [i for s in spellings(form.lower()) for i in self.dictionary.find(s) if self.dictionary.pos(i) == "verb"]
        return sorted(dict.fromkeys(found), key=lambda i: -len(self.dictionary.entry(i)["s"]))

    # --- dictionary ---

    def _entries(self, form: str, tag: str) -> list[int]:
        """Entries for one word, the most likely first."""
        fits = next((pos.split() for start, pos in FITS if tag.startswith(start)), [])
        scored = {}
        # Only the first word of a sentence has a capital that its entry lacks.
        for rank, s in enumerate(dict.fromkeys([*spellings(form), *spellings(form[0].lower() + form[1:]), *spellings(form[0].upper() + form[1:]), *spellings(form.capitalize())])):
            for i in self.dictionary.find(s):
                entry, pos = self.dictionary.entry(i), self.dictionary.pos(i)
                other = tag not in ("VVFIN", "VAFIN", "VMFIN", "VVPP") and entry["k"][0] != s
                score = (fits.index(pos) if pos in fits else 9, rank, other, -len(entry["s"]))
                scored[i] = min(score, scored.get(i, score))
        ids = sorted(scored, key=lambda i: (scored[i], i))
        good = [i for i in ids if scored[i][0] == scored[ids[0]][0]]
        return good[:6]

    def _split(self, form: str, tag: str) -> tuple[str, list[int], list[int]] | None:
        """The first half of a compound as it is written, and the entries of both halves. The second half is as long as possible."""
        form = form.replace("\u00ad", "")
        for at in range(3, len(form) - 2):
            head, tail = form[:at].rstrip("-"), form[at:].lstrip("-")
            if len(tail) < 3 or len(head) < 3:
                continue
            tails = self._entries(tail.capitalize() if form[0].isupper() else tail, tag)
            tails.sort(key=lambda i: tag[0] == "N" and not self.dictionary.entry(i)["h"])  # Freund before Freunde
            if not tails or tag[0] in "NVA" and self.dictionary.pos(tails[0]) not in ("noun", "verb", "adj", "adv"):
                continue
            for link in LINKS:
                stem = head[:len(head) - len(link)]
                if len(stem) < 3 or not head.endswith(link):
                    continue
                heads = [i for s in (stem.capitalize(), stem.lower()) for i in self.dictionary.find(s)
                         if self.dictionary.pos(i) in ("noun", "verb", "adj", "adv", "prep")]
                if heads:
                    return form[:len(form) - len(tail)], list(dict.fromkeys(heads))[:2], tails[:2]
        return None

    def _record(self, run, n, text):
        word = run.words[n]
        first, *prefix = word.morphs
        key = first.surface, first.pos[0], prefix[0].surface if prefix else None
        if key not in self.known:
            self.known[key] = self._look_up(*key)
        shown, lemma, kind, steps, ids = self.known[key]
        self.entries.update(ids)
        matches = ((0, len(first.surface), tuple(ids)),) if ids else ()
        return self.records.setdefault((shown, "", "de:" + lemma, kind, steps, matches), len(self.records))

    def _look_up(self, form: str, tag: str, prefix: str | None) -> tuple:
        """(text, dictionary form, part of speech, steps, entry IDs)"""
        def base(ids):
            return self.dictionary.entry(ids[0])["k"][0]

        if prefix:
            shown = f"{form} … {prefix}"
            if ids := list(dict.fromkeys(self._separated(form, prefix))):
                return shown, base(ids), "verb", (), ids[:6]
            verbs = self._verbs(form)
            return shown, prefix + base(verbs), "verb", ((f"{prefix} + {base(verbs)}", "separable verb"),), verbs[:2] + self._entries(prefix, "PTKVZ")[:1]
        ids = self._entries(form, tag)
        # The dictionary does not list all forms of participles and names: ausgebreiteten, Gregors.
        endings = ("s",) if tag in ("NN", "NE") else ("en", "em", "er", "es", "e", "st") if tag.startswith(("ADJ", "V")) else ()
        for ending in endings:
            if not ids and form.endswith(ending) and len(form) > len(ending) + 2:
                ids = self._entries(form[:-len(ending)], tag)
        if ids:
            pos = self.dictionary.pos(ids[0])
            return form, base(ids), KINDS.get(pos, pos), (), ids
        if halves := self._split(form, tag):
            first, heads, tails = halves
            pos, last = self.dictionary.pos(tails[0]), base(tails)
            lemma = first + (last if first.endswith("-") else last.lower())
            forms = compound_forms(lemma, [self.dictionary.entry(i) for i in tails]) if pos == "noun" else ""
            return form, lemma, KINDS.get(pos, pos), ((f"{base(heads)} + {last}", f"compound: {forms}" if forms else "compound"),), heads + tails
        return form, form, "name" if tag == "NE" else "", (), []

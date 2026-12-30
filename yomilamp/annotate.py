"""Wrap each word of a chapter in a span, add furigana, and split long chapters.

Offsets count characters in the text of the chapter without its furigana. They stay the same
however the chapter is split or tokenized.
"""
import re
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass, field

from lxml import etree

from .epub import X
from .forms import Word, group
from .tokens import KANJI, Tokenizer, hiragana, is_word, sentences

PART_WORDS = 2000
MAX_RUN = 10  # pieces in the longest set phrase that lookup tries
BLOCKS = {X + t for t in """address article aside blockquote body br caption center dd details div dl dt figcaption figure
    footer h1 h2 h3 h4 h5 h6 header hr li main nav ol p pre section table tbody td tfoot th thead tr ul""".split()}
SKIP = {X + t for t in ("rt", "rp", "script", "style", "title")}
PHRASE_POS = {"exp", "conj", "adv", "prt", "int", "cop", "aux", "aux-v", "aux-adj", "adj-pn"}
_HAN, _HAN_RUN = re.compile(f"[{KANJI}]"), re.compile(f"[{KANJI}]+|[^{KANJI}]+")


@dataclass
class Segment:
    el: etree._Element
    where: str  # "text" or "tail"
    text: str
    ruby: bool
    start: int = 0


@dataclass
class Run:
    """Text between two block boundaries."""
    block: etree._Element
    segments: list[Segment]
    only_child: bool = False  # the block holds this run and no other block
    words: list[Word] = field(default_factory=list)
    sentences: list[tuple[int, int]] = field(default_factory=list)
    pieces: int = 0

    @property
    def start(self):
        return self.segments[0].start

    @property
    def text(self):
        return "".join(s.text for s in self.segments)


@dataclass
class Chapter:
    parts: list[etree._Element]
    starts: list[int]  # offset at which each part starts
    sentences: list[tuple[int, int, str]]
    length: int
    words: int


def text_runs(body: etree._Element) -> list[Run]:
    runs, current, offset = [], [], 0

    def flush(block):
        nonlocal current
        if current:
            runs.append(Run(block, current))
        current = []

    def add(el, where, text, ruby):
        nonlocal offset
        if text:
            current.append(Segment(el, where, text, ruby, offset))
            offset += len(text)

    def walk(el, block, ruby):
        if isinstance(el.tag, str) and el.tag not in SKIP:
            ruby = ruby or el.tag == X + "ruby"
            is_block = el.tag in BLOCKS
            if is_block:
                flush(block)
            inner = el if is_block else block
            add(el, "text", el.text, ruby)
            for child in el:
                walk(child, inner, ruby)
                add(child, "tail", child.tail, ruby)
            if is_block:
                flush(el)

    walk(body, body, False)
    runs = [r for r in runs if r.text.strip()]
    for r in runs:
        r.only_child = r.block is not body and not any(d.tag in BLOCKS for d in r.block.iterdescendants())
    return runs


class Annotator:
    """Japanese. german.py changes what is different in German."""
    line_break = ""  # what a line break inside a sentence stands for
    kinds = {"動詞": "verb", "形容詞": "adjective", "形状詞": "na-adjective", "名詞": "noun", "代名詞": "pronoun", "副詞": "adverb",
             "助詞": "particle", "助動詞": "auxiliary", "接続詞": "conjunction", "連体詞": "prenominal", "感動詞": "interjection",
             "接頭辞": "prefix", "接尾辞": "suffix", "記号": "symbol"}

    def __init__(self, dictionary, tokenizer: Tokenizer | None = None, part_words: int = PART_WORDS):
        self.dictionary = dictionary
        self.tokenizer = tokenizer or Tokenizer()
        self.part_words = part_words
        self.records: dict[tuple, int] = {}
        self.entries: set[int] = set()

    # --- one chapter ---

    def chapter(self, root: etree._Element) -> Chapter:
        body = root.find(X + "body")
        if body is None:
            return Chapter([root], [0], [], 0, 0)
        runs = self._read(body)
        if self._split_long_blocks(runs):
            runs = self._read(body)
        found = [(a + r.start, b + r.start, re.sub(r"\s*\n\s*", self.line_break, r.text[a:b])) for r in runs for a, b in r.sentences]
        length = runs[-1].start + len(runs[-1].text) if runs else 0
        groups = self._parts(runs)
        for r in runs:
            self._annotate(r)
        parts = self._cut(root, groups) if len(groups) > 1 else [root]
        starts = [g[0].start for g in groups] or [0]
        return Chapter(parts, [0] + starts[1:], found, length, sum(len(r.words) for r in runs))

    def _read(self, body) -> list[Run]:
        runs = text_runs(body)
        for r in runs:
            text = r.text
            r.sentences = sentences(text)
            morphs = self.tokenizer.morphs(text)
            r.pieces = sum(map(is_word, morphs))
            stretch = []
            for m in morphs + [None]:  # punctuation separates words
                if m is not None and is_word(m):
                    stretch.append(m)
                elif stretch:
                    r.words += group(stretch, self.dictionary)
                    stretch = []
        return runs

    # --- parts ---

    def _split_long_blocks(self, runs: list[Run]) -> bool:
        """Split paragraphs that are longer than a part, at the end of a sentence."""
        changed = False
        for r in runs:
            if r.pieces <= self.part_words or not r.only_child:
                continue
            per_piece, cuts, last = len(r.text) / r.pieces, [], 0
            for a, b in r.sentences:
                if a > last and b - last > self.part_words * per_piece:
                    cuts.append(a)
                    last = a
            if cuts:
                split_block(r, cuts)
                changed = True
        return changed

    def _parts(self, runs: list[Run]) -> list[list[Run]]:
        groups, size = [[]], 0
        for r in runs:
            if groups[-1] and size + r.pieces > self.part_words:
                if groups[-1][-1].block is not r.block:  # never cut inside a block
                    groups.append([])
                    size = 0
            groups[-1].append(r)
            size += r.pieces
        return groups if groups[0] else []

    @staticmethod
    def _cut(root, groups) -> list[etree._Element]:
        """Copy the tree once for each part, and remove what belongs to the other parts."""
        first = {id(g[0].block): n for n, g in enumerate(groups)}
        order = [el for el in root.find(X + "body").iter()]
        part_of, now = [], 0
        for el in order:
            now = first.get(id(el), now)
            part_of.append(now)
        index = {id(el): i for i, el in enumerate(order)}
        last = {}  # the last part that each element reaches
        for el, p in zip(order, part_of):
            while el is not None and id(el) in index:
                last[id(el)] = max(last.get(id(el), 0), p)
                el = el.getparent()
        spans = [(part_of[i], last[id(el)]) for i, el in enumerate(order)]
        # A container starts in the part of its first text, not in the part before it.
        for i in range(len(order) - 1, -1, -1):
            children = [index[id(c)] for c in order[i]]
            if children and not (order[i].text or "").strip():
                spans[i] = (max(spans[i][0], min(spans[c][0] for c in children)), spans[i][1])
        out = []
        for n in range(len(groups)):
            copy = deepcopy(root)
            for el, (a, b) in zip(list(copy.find(X + "body").iter()), spans):
                if not a <= n <= b and el.tag != X + "body":
                    remove(el, keep_tail=False)
                elif n > a and isinstance(el.tag, str):
                    el.attrib.pop("id", None)
            out.append(copy)
        return out

    # --- words ---

    def _annotate(self, run: Run) -> None:
        text, segments = run.text, run.segments
        base = run.start
        starts = [s.start - base for s in segments]
        cuts = [[] for _ in segments]
        for n, word in enumerate(run.words):
            record = str(self._record(run, n, text))
            offset, last = word.start, None
            for m in word.morphs:
                if last and m.start != last.end:  # the prefix of a separated German verb
                    offset = m.start
                last = m
                k = bisect_right(starts, m.start) - 1
                while k < len(segments) and starts[k] < m.end:
                    a, b = max(m.start - starts[k], 0), min(m.end - starts[k], len(segments[k].text))
                    whole = m.start >= starts[k] and m.end <= starts[k] + len(segments[k].text) and not segments[k].ruby
                    if a < b:
                        kana = furigana(m.surface, m.reading) if whole else None
                        old = cuts[k][-1] if cuts[k] else None
                        piece = kana or [(segments[k].text[a:b], None)]
                        if old and old[2] == record and old[3] == base + offset and old[1] == a:
                            old[1] = b
                            old[4].extend(piece)
                        else:
                            cuts[k].append([a, b, record, base + offset, piece, base + word.start])
                    k += 1
        for segment, cs in zip(segments, cuts):
            if cs:
                wrap(segment, sorted(cs, key=lambda c: c[0]))

    def _record(self, run: Run, n: int, text: str) -> int:
        word = run.words[n]
        matches = self._matches(run.words, n, text)
        key = (word.surface, word.reading, word.lemma, word.morphs[0].pos[0],
               tuple(word.steps), tuple(matches))
        return self.records.setdefault(key, len(self.records))

    def _matches(self, words: list[Word], n: int, text: str) -> list[tuple]:
        """Dictionary matches that cover word n, longest first: (from, to, entry ids).

        from and to are relative to the start of word n. The reader can step through the
        matches, so a wrong word boundary never hides the right entry.
        """
        word, found = words[n], {}
        for s in range(n, max(-1, n - MAX_RUN), -1):
            if words[s].end != words[s + 1].start if s < n else False:
                break
            for (a, b), ids in self._from(words, s, text).items():
                if b > word.start:
                    end = next(w.end for w in words[n:] if w.end >= b)
                    found.setdefault((a - word.start, end - word.start), []).extend(i for i in ids)
        out = []
        for (a, b), ids in sorted(found.items(), key=lambda f: (f[0][0] - f[0][1], f[0][0])):
            ids = tuple(dict.fromkeys(ids))
            self.entries.update(ids)
            out.append((a, b, ids))
        return out

    def _from(self, words, s, text) -> dict:
        cached = getattr(words[s], "found", None)
        if cached is not None:
            return cached
        first, found = words[s], {}
        pieces = []
        for w in words[s:s + MAX_RUN]:
            if pieces and w.start != pieces[-1][1].end:
                break
            pieces += [(w, m) for m in w.morphs]
        for w, m in pieces[:MAX_RUN]:
            before = text[first.start:m.start]
            forms = [before + m.surface, before + m.lemma]
            if m is w.morphs[0] or (m is w.morphs[-1] and w is not first):
                forms.append(text[first.start:w.start] + w.lemma)
            if w is first and m is first.morphs[0]:
                ids = self._single(first, [first.lemma, m.lemma, m.surface, first.surface, m.normal])
                if ids:
                    found[first.start, first.end] = ids
                    continue
            ids = [i for f in dict.fromkeys(forms) for i, kind in self.dictionary.find(f) if self._phrase(f, i, kind)]
            if ids:
                key = (first.start, max(m.end, first.end if w is first else 0))
                found[key] = list(dict.fromkeys(ids + found.get(key, [])))
        first.found = found
        return found

    def _phrase(self, form, entry, kind) -> bool:
        """Kana sequences such as が + い match unrelated words, so accept only set phrases."""
        if _HAN.search(form):
            return True
        return kind == 1 and bool(self.dictionary.pos(entry) & PHRASE_POS)

    def _single(self, word: Word, forms: list[str]) -> list[int]:
        """Entries for one word, the most likely first."""
        head = word.morphs[0]
        kind_of = {"動詞": ("v",), "形容詞": ("adj-i", "adj-ix", "aux-adj"), "形状詞": ("adj-na", "adj-no", "adj-t"),
                   "副詞": ("adv",), "助詞": ("prt", "conj"), "接続詞": ("conj",), "代名詞": ("pn",), "連体詞": ("adj-pn",),
                   "感動詞": ("int",), "助動詞": ("aux", "cop"), "名詞": ("n",), "接尾辞": ("suf", "n-suf", "ctr"), "接頭辞": ("pref", "n-pref")}
        wanted = kind_of.get(head.pos[0], ())
        scored = {}
        for rank, form in enumerate(dict.fromkeys(forms)):
            for i, kind in self.dictionary.find(form):
                entry = self.dictionary.entry(i)
                stem = head.reading[:-1] or head.reading
                sounds = any(hiragana(r).startswith(stem) for r in entry["r"])
                fits = any(p.startswith(wanted) for p in self.dictionary.pos(i)) if wanted else True
                score = (not fits, not sounds, rank, kind, not entry["c"])
                scored[i] = min(score, scored.get(i, score))
        ids = sorted(scored, key=lambda i: (scored[i], i))
        good = [i for i in ids if not scored[i][0] and not scored[i][1]]
        return (good or ids)[:6]


# --- tree edits ---

def furigana(surface: str, reading: str) -> list[tuple[str, str | None]] | None:
    """Pair each run of kanji with its reading. None means that no furigana is needed."""
    if not reading or not _HAN.search(surface):
        return None
    runs = _HAN_RUN.findall(surface)
    pattern = "".join("(.+?)" if _HAN.match(r) else re.escape(hiragana(r)) for r in runs)
    m = re.fullmatch(pattern, reading)
    if not m:
        return [(surface, reading)]
    kana = iter(m.groups())
    return [(r, next(kana) if _HAN.match(r) else None) for r in runs]


def wrap(segment: Segment, cuts: list[list]) -> None:
    text, spans = segment.text, []
    for i, (a, b, record, offset, pieces, start) in enumerate(cuts):
        span = etree.Element(X + "span", {"data-w": record, "data-o": str(offset)})
        if start != offset:
            span.set("data-v", str(start))  # where the verb is that this prefix belongs to
        last = None
        for t, kana in pieces:
            if kana:
                last = etree.SubElement(span, X + "ruby", {"class": "yl-gen"})
                last.text = t
                etree.SubElement(last, X + "rt").text = kana
            elif last is None:
                span.text = (span.text or "") + t
            else:
                last.tail = (last.tail or "") + t
        span.tail = text[b:cuts[i + 1][0] if i + 1 < len(cuts) else len(text)]
        spans.append(span)
    lead, el = text[:cuts[0][0]], segment.el
    if segment.where == "text":
        el.text, parent, at = lead, el, 0
    else:
        el.tail, parent = lead, el.getparent()
        at = parent.index(el) + 1
    for i, span in enumerate(spans):
        parent.insert(at + i, span)


def remove(el, keep_tail=True) -> None:
    parent = el.getparent()
    if parent is None:
        return
    if keep_tail and el.tail:
        before = el.getprevious()
        if before is not None:
            before.tail = (before.tail or "") + el.tail
        else:
            parent.text = (parent.text or "") + el.tail
    parent.remove(el)


def split_block(run: Run, cuts: list[int]) -> None:
    """Split the block of a run into siblings at these offsets."""
    block, bounds = run.block, [0, *cuts, len(run.text)]
    copies = []
    for n, (a, b) in enumerate(zip(bounds, bounds[1:])):
        copy = deepcopy(block)
        copy.tail = None
        trim(copy, a, b, last=n == len(bounds) - 2)
        if n:
            for el in copy.iter():
                if isinstance(el.tag, str):
                    el.attrib.pop("id", None)
            copy.set("class", ((copy.get("class") or "") + " yl-continued").strip())
        copies.append(copy)
    copies[-1].tail = block.tail
    parent, at = block.getparent(), block.getparent().index(block)
    parent.remove(block)
    for i, copy in enumerate(copies):
        parent.insert(at + i, copy)


def trim(block, a: int, b: int, last: bool) -> None:
    """Keep only the text from a to b."""
    offset, ranges, texts = 0, [], []

    def take(el, where, text):
        nonlocal offset
        if text:
            start, offset = offset, offset + len(text)
            texts.append((el, where, text[max(a - start, 0):max(b - start, 0)]))

    def walk(el):
        if not isinstance(el.tag, str) or el.tag in SKIP:
            return
        start = offset
        take(el, "text", el.text)
        for child in el:
            walk(child)
            take(child, "tail", child.tail)
        if el is not block:
            ranges.append((el, start, offset))

    walk(block)
    for el, where, text in texts:
        setattr(el, where, text)
    for el, start, end in ranges:
        inside = (a <= start < b or last and start == b) if start == end else start < b and end > a
        if not inside:
            remove(el)

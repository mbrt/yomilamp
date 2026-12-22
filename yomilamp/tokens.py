"""Split Japanese text with Sudachi."""
import re

from sudachipy import Dictionary as Sudachi
from sudachipy import SplitMode

from .forms import Morph, hiragana

KANJI = r"一-鿿㐀-䶿豈-﫿々〆\U00020000-\U0003ffff"
_END = re.compile(r"[。！？!?]+[」』）)】〉》”]*")


class Tokenizer:
    """One import uses one tokenizer, because Sudachi's is not safe to share between threads."""

    def __init__(self):
        self._tagger = Sudachi().tokenizer()

    def morphs(self, text: str) -> list[Morph]:
        out, offset = [], 0
        # Sudachi accepts about 49,000 bytes at a time.
        for part in re.findall(r"[^。]{1,10000}。?|。", text, flags=re.S):
            for m in self._tagger.tokenize(part, SplitMode.C):
                out.append(Morph(m.surface(), m.dictionary_form(), m.normalized_form(), hiragana(m.reading_form()),
                                 tuple(m.part_of_speech()), offset + m.begin(), offset + m.end()))
            offset += len(part)
        return out


def is_word(m: Morph) -> bool:
    return m.pos[0] not in ("補助記号", "空白") and bool(m.surface.strip())


def sentences(text: str) -> list[tuple[int, int]]:
    """Return (start, end) of each sentence. A quotation stays with the と that follows it."""
    out, start = [], 0
    for m in _END.finditer(text):
        after = text[m.end():m.end() + 1]
        if m.end() < len(text) and m[0][-1] in "」』）)】〉》”" and after in "とっ、。":
            continue
        out.append((start, m.end()))
        start = m.end()
    out.append((start, len(text)))
    trimmed = []
    for a, b in out:
        s = text[a:b]
        if s.strip():
            trimmed.append((a + len(s) - len(s.lstrip()), b - len(s) + len(s.rstrip())))
    return trimmed

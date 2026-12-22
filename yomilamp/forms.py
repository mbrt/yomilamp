"""Group Sudachi's pieces into words, and explain inflected forms with rules."""
import re
from dataclasses import dataclass, field

A, E, U = "かがさただなばまらわ", "けげせてでねべめれえ", "くぐすつづぬぶむるう"
A_TO_U, E_TO_U = dict(zip(A, U)), dict(zip(E, U))

VERB, ADJ, NA_ADJ, NOUN, AUX = "動詞", "形容詞", "形状詞", "名詞", "助動詞"


def hiragana(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


@dataclass
class Morph:
    surface: str
    lemma: str
    normal: str
    reading: str
    pos: tuple
    start: int
    end: int

    @property
    def type(self):  # conjugation type
        return self.pos[4]

    @property
    def form(self):  # conjugation form
        return self.pos[5]


@dataclass
class Word:
    morphs: list[Morph]
    lemma: str = ""
    steps: list[tuple[str, str]] = field(default_factory=list)  # (form, explanation)

    @property
    def start(self):
        return self.morphs[0].start

    @property
    def end(self):
        return self.morphs[-1].end

    @property
    def surface(self):
        return "".join(m.surface for m in self.morphs)

    @property
    def reading(self):
        return "".join(m.reading for m in self.morphs)


# Verbs and adjectives that change the meaning of the て-form before them.
AFTER_TE = {
    "いる": "ongoing action, or a state that lasts", "ある": "a state that someone left on purpose",
    "しまう": "done completely, often with regret", "くる": "comes to do, or a change up to now",
    "いく": "goes and does, or a change from now on", "みる": "tries it to see",
    "おく": "does it in advance, or leaves it so", "くれる": "someone does it for me",
    "もらう": "has someone do it", "いただく": "has someone do it (humble)",
    "くださる": "someone does it for me (respectful)", "あげる": "does it for someone",
    "やる": "does it for someone (plain or to an inferior)", "ほしい": "wants someone to do it",
}
SPELLINGS = {"来る": "くる", "行く": "いく", "見る": "みる", "置く": "おく", "居る": "いる", "有る": "ある",
             "呉れる": "くれる", "貰う": "もらう", "下さる": "くださる", "頂く": "いただく", "上げる": "あげる",
             "遣る": "やる", "欲しい": "ほしい", "仕舞う": "しまう", "おる": "いる", "ゆく": "いく"}


def group(morphs: list[Morph], dictionary) -> list[Word]:
    words, i = [], 0
    while i < len(morphs):
        n = _length(morphs, i)
        word = Word(morphs[i:i + n])
        _explain(word, dictionary)
        words.append(word)
        i += n
    return words


def _suru(morphs, i):
    """A noun followed by する or できる makes one verb."""
    return (i + 1 < len(morphs) and morphs[i].pos[0] == NOUN and "サ変" in morphs[i].pos[2]
            and morphs[i + 1].pos[0] == VERB and morphs[i + 1].lemma in ("する", "できる"))


def _length(ms: list[Morph], i: int) -> int:
    """Count the pieces that belong to the word that starts at i."""
    j = i + 1
    if _suru(ms, i):
        j += 1
    elif ms[i].pos[0] not in (VERB, ADJ, NA_ADJ):
        return 1
    na = ms[i].pos[0] == NA_ADJ
    while j < len(ms):
        m, prev = ms[j], ms[j - 1]
        p0, p1 = m.pos[0], m.pos[1]
        if na and not (p0 == AUX and (m.type == "助動詞-ダ" or j > i + 1)):
            break
        if p0 == AUX and _aux(m, prev) is not None:
            j += 1
        elif p1 == "接続助詞" and m.surface in ("て", "で") and prev.form.startswith("連用形"):
            j += 1
        elif p1 == "接続助詞" and m.surface == "ば" and prev.form.startswith("仮定形"):
            j += 1
            if prev.type in ("助動詞-ナイ", "助動詞-ヌ") or prev.lemma == "ない":  # …なければならない
                if j + 1 < len(ms) and ms[j].lemma in ("なる", "いける") and ms[j + 1].type in ("助動詞-ナイ", "助動詞-ヌ"):
                    j += 2
        elif p1 == "接続助詞" and m.surface in ("ながら", "つつ") and prev.form.startswith("連用形"):
            j += 1
        elif p1 == "副助詞" and m.lemma in ("たり", "だり") and prev.form.startswith("連用形"):
            j += 1
        elif p0 in (VERB, ADJ) and p1 == "非自立可能" and (
                prev.surface in ("て", "で") and prev.pos[1] == "接続助詞" and _plain(m) in AFTER_TE
                or prev.surface == "つつ" and _plain(m) == "ある"
                or prev.form.startswith(("連用形", "語幹")) and prev.pos[0] in (VERB, ADJ, AUX) and _plain(m) in ("すぎる", "過ぎる", "なさる", "ない")):
            j += 1
        elif p1 == "助動詞語幹" and m.surface in ("そう", "さう") and prev.pos[0] in (VERB, ADJ, AUX):
            j += 1
        elif m.surface == "に" and prev.surface == "ず":
            j += 1
        else:
            break
    return j - i


def _plain(m: Morph) -> str:
    return SPELLINGS.get(m.lemma, m.lemma)


def _aux(m: Morph, prev: Morph):
    """Explain an auxiliary, or return None when no rule knows it. '' means nothing to explain."""
    t, f = m.type, m.form
    if t == "助動詞-タ":
        if f.startswith("仮定形"):
            return "たら", "if or when"
        if f.startswith("意志推量形"):
            return "たろう", "probably did"
        return "た", "past, or completed"
    if t == "助動詞-ナイ":
        return "ない", "negative"
    if t == "助動詞-ヌ":
        if m.surface in ("ず", "ずに"):
            return "ず", "without doing, or not (literary)"
        if m.surface in ("ざる", "ざれ"):
            return "ざる", "negative (literary)"
        return ("ん" if m.surface == "ん" else "ぬ"), "negative"
    if t == "助動詞-マス":
        return ("ましょう", "let's, or shall we (polite)") if f.startswith("意志推量形") else ("ます", "polite")
    if t == "助動詞-デス":
        return ("でしょう", "probably (polite)") if f.startswith("意志推量形") else ("です", "polite")
    if t == "助動詞-ダ":
        if f.startswith("意志推量形"):
            return "だろう", "probably"
        if prev.pos[0] in (VERB, ADJ, AUX):
            return None
        return "", ""
    if t == "助動詞-タイ":
        return "たい", "want to"
    if t == "助動詞-ラシイ":
        return "らしい", "it seems, or I hear"
    if t == "助動詞-マイ":
        return "まい", "will not, or probably not"
    if t == "助動詞-レル":
        return m.lemma, "passive"  # refined in _explain
    if t == "文語助動詞-ベシ":
        return "べし", "should, or must (literary)"
    if t.startswith("文語助動詞-リ"):
        return "り", "completed, or lasting (literary)"
    if t.startswith("文語助動詞-タリ") and prev.pos[0] in (VERB, AUX):
        return "たり", "completed, or lasting (literary)"
    return {
        "せる": ("せる", "causative: make or let do"), "させる": ("させる", "causative: make or let do"),
        "しめる": ("しめる", "causative (literary)"),
        "たがる": ("たがる", "someone else wants to"),
        "てる": ("ている", "ongoing action, or a state that lasts"), "でる": ("ている", "ongoing action, or a state that lasts"),
        "ちゃう": ("てしまう", "done completely, often with regret"), "じゃう": ("てしまう", "done completely, often with regret"),
        "ちまう": ("てしまう", "done completely, often with regret"), "じまう": ("てしまう", "done completely, often with regret"),
        "とく": ("ておく", "does it in advance, or leaves it so"), "どく": ("ておく", "does it in advance, or leaves it so"),
    }.get(m.lemma)


def _explain(word: Word, dictionary) -> None:
    ms, steps = word.morphs, word.steps
    noun = ms[0].surface if len(ms) > 1 and ms[0].pos[0] == NOUN else ""
    head, k = (ms[1], 2) if noun else (ms[0], 1)
    word.lemma = noun + head.lemma
    if head.pos[0] not in (VERB, ADJ, NA_ADJ):
        return

    contracted = False
    if head.pos[0] == VERB and not noun:
        s = head.lemma
        if s[-1] == "す" and len(s) > 2 and s[-2] in A_TO_U:
            # 読まされる: Sudachi finds 読ます, a short causative of 読む. Keep words such as 動かす.
            base = s[:-2] + A_TO_U[s[-2]]
            if dictionary.is_godan(base) and not dictionary.is_common(s):
                word.lemma, contracted = base, True
        elif head.type.startswith("下一段") and len(s) > 2 and s[-2] in E_TO_U:
            # 読める: Sudachi's normal form is 読む when the word is a potential form.
            base = s[:-2] + E_TO_U[s[-2]]
            if head.normal[-1] == base[-1] and head.normal[-2:] != s[-2:] and dictionary.find(base):
                word.lemma = base
                if head.surface == s[:-1] and k == len(ms):
                    steps.append(("命令形", "a command, or the stem of the potential form"))
                    return
                steps.append(("れる" if s[-2] == "れ" and not dictionary.is_godan(base) else "可能形", "potential: can do"))
    if head.type.startswith("文語形容詞"):
        word.lemma = head.normal
        steps.append((head.surface, "literary form of " + head.normal))

    if contracted:
        if k < len(ms) and ms[k].type == "助動詞-レル":
            steps.append(("される", "causative-passive: is made to do"))
            k += 1
        else:
            steps.append(("す", "causative: make or let do"))

    if head.form.startswith("意志推量形"):
        steps.append(("う" if head.type.startswith("五段") else "よう", "let's, will, or intends to"))
    elif head.form.startswith("命令形"):
        steps.append(("命令形", "a command"))
    elif k == len(ms) and head.form.startswith("連用形"):
        steps.append(("く", "adverb form, or links to what follows") if head.pos[0] == ADJ
                     else ("連用形", "stem: links to what follows"))

    while k < len(ms):
        m, prev = ms[k], ms[k - 1]
        nxt = ms[k + 1] if k + 1 < len(ms) else None
        if m.type == "助動詞-レル":
            if steps and steps[-1][1].startswith("causative"):
                form = steps.pop()[0]
                steps.append((form[:-1] + "られる" if form.endswith("る") else "される", "causative-passive: is made to do"))
            elif m.lemma == "られる":
                steps.append(("られる", "passive or potential, or respectful"))
            else:
                steps.append(("れる", "passive, or respectful"))
        elif m.surface == "ば":
            steps.append(("ば", "if"))
            if nxt and nxt.lemma in ("なる", "いける"):
                steps[-2:] = [("なければならない", "must")]
                k += 2
        elif m.surface in ("て", "で") and m.pos[1] == "接続助詞":
            if nxt and _plain(nxt) in AFTER_TE:
                plain = _plain(nxt)
                steps.append(("て" + plain, AFTER_TE[plain]))
                k += 1
                if ms[k].form.startswith("命令形"):
                    steps[-1] = ("てください", "please do") if plain == "くださる" else (steps[-1][0], steps[-1][1] + ", as a command")
                elif ms[k].form.startswith("意志推量形"):
                    steps.append(("う", "let's, will, or intends to"))
            else:
                steps.append(("て", "and then, because, or by doing"))
        elif m.surface == "ながら":
            steps.append(("ながら", "while, or although"))
        elif m.surface == "つつ":
            if nxt:
                steps.append(("つつある", "in the middle of a change"))
                k += 1
            else:
                steps.append(("つつ", "while, or although (literary)"))
        elif m.pos[1] == "副助詞":
            steps.append(("たり", "does things such as this"))
        elif m.pos[1] == "助動詞語幹":
            heard = prev.form.startswith(("終止形", "連体形"))
            steps.append(("そう", "I hear that") if heard else ("そう", "looks as if"))
        elif m.surface == "に":
            pass
        elif _plain(m) in ("すぎる", "過ぎる"):
            steps.append(("すぎる", "too much"))
        elif m.lemma == "なさる":
            steps.append(("なさい", "a command, firm but polite"))
        elif m.pos[0] == ADJ and m.lemma == "ない":
            steps.append(("ない", "negative"))
        else:
            step = _aux(m, prev)
            if step and step[0]:
                steps.append(step)
        k += 1

"""Criterion 16: the form breakdown is correct for every entry in this list."""
import pytest

from yomilamp.forms import group
from yomilamp.tokens import Tokenizer, is_word

tokenizer = Tokenizer()


class Words:
    """The few dictionary facts that the rules ask for."""
    godan = {"読む", "飲む", "泳ぐ", "待つ", "動く", "言う", "書く", "行く"}
    common = {"動かす"}

    def is_godan(self, form):
        return form in self.godan

    def is_common(self, form):
        return form in self.common

    def find(self, form):
        return form in self.godan | {"食べる"}


CASES = [
    # text, dictionary form, steps
    ("本を読まされていた。", "読む", "される ている た"),
    ("本を読ませられた。", "読む", "せられる た"),
    ("酒を飲まされた。", "飲む", "される た"),
    ("机が動かされた。", "動かす", "れる た"),
    ("野菜を食べさせられた。", "食べる", "させられる た"),
    ("野菜を食べさせる。", "食べる", "させる"),
    ("人を待たせる。", "待つ", "せる"),
    ("魚が食べられる。", "食べる", "られる"),
    ("よく読まれる。", "読む", "れる"),
    ("本が読める。", "読む", "可能形"),
    ("本が読めなかった。", "読む", "可能形 ない た"),
    ("本を読まなければならない。", "読む", "なければならない"),
    ("本を読まなければ、", "読む", "ない ば"),
    ("本を読めば分かる。", "読む", "ば"),
    ("本を読んだら寝る。", "読む", "たら"),
    ("本を読んだりする。", "読む", "たり"),
    ("本を読みたかった。", "読む", "たい た"),
    ("本を読みたがる。", "読む", "たがる"),
    ("本を読もう。", "読む", "う"),
    ("魚を食べよう。", "食べる", "よう"),
    ("魚を食べろ。", "食べる", "命令形"),
    ("本を読まずに寝た。", "読む", "ず"),
    ("本を読まぬ人。", "読む", "ぬ"),
    ("本は読まん。", "読む", "ん"),
    ("本を読みます。", "読む", "ます"),
    ("本を読みませんでした。", "読む", "ます ん です た"),
    ("本を読みましょう。", "読む", "ましょう"),
    ("本を読んでしまった。", "読む", "てしまう た"),
    ("本を読んじゃった。", "読む", "てしまう た"),
    ("本を読んでみる。", "読む", "てみる"),
    ("本を読んでおく。", "読む", "ておく"),
    ("本を読んどく。", "読む", "ておく"),
    ("本を読んでくれた。", "読む", "てくれる た"),
    ("本を読んでもらう。", "読む", "てもらう"),
    ("本を読んで下さい。", "読む", "てください"),
    ("本を読んでる。", "読む", "ている"),
    ("本を読んで寝た。", "読む", "て"),
    ("本を読みながら歩く。", "読む", "ながら"),
    ("本を読みつつある。", "読む", "つつある"),
    ("本を読みすぎる。", "読む", "すぎる"),
    ("本を読みそうだ。", "読む", "そう"),
    ("本を読むらしい。", "読む", "らしい"),
    ("本を読むまい。", "読む", "まい"),
    ("魚を食べなさい。", "食べる", "なさい"),
    ("手紙を書かざるを得ない。", "書く", "ざる"),
    ("東京へ行っちゃう。", "行く", "てしまう"),
    ("毎日勉強している。", "勉強する", "ている"),
    ("子供を勉強させる。", "勉強する", "せる"),
    ("山が高かった。", "高い", "た"),
    ("山が高くない。", "高い", "ない"),
    ("山が高くなかった。", "高い", "ない た"),
    ("山が高ければ登る。", "高い", "ば"),
    ("山が高くて怖い。", "高い", "て"),
    ("山が高そうだ。", "高い", "そう"),
    ("美しき人。", "美しい", "美しき"),
    ("部屋が静かだった。", "静か", "た"),
    ("本を読む。", "読む", ""),
    ("山が高い。", "高い", ""),
]


@pytest.mark.parametrize("text,lemma,steps", CASES, ids=[c[0] for c in CASES])
def test_breakdown(text, lemma, steps):
    words = group([m for m in tokenizer.morphs(text) if is_word(m)], Words())
    word = next((w for w in words if w.lemma == lemma), None)
    assert word, [(w.surface, w.lemma) for w in words]
    assert " ".join(s[0] for s in word.steps) == steps


def test_ambiguous_form_names_both_readings():
    word = group(tokenizer.morphs("食べられる"), Words())[0]
    assert "passive or potential" in word.steps[0][1]


def test_unknown_piece_is_not_guessed():
    words = group([m for m in tokenizer.morphs("猫だ。") if is_word(m)], Words())
    assert [w.surface for w in words] == ["猫", "だ"] and not words[0].steps

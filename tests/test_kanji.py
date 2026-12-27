import gzip
import json

import pytest

from yomilamp import db, kanji

XML = """<!DOCTYPE kanjidic2 [<!ELEMENT kanjidic2 ANY>]><kanjidic2>
<character><literal>士</literal><misc><stroke_count>3</stroke_count><stroke_count>4</stroke_count></misc><reading_meaning><rmgroup>
<reading r_type="pinyin">shi4</reading><reading r_type="ja_on">シ</reading><reading r_type="ja_kun">さむらい</reading><reading r_type="ja_kun">-さむらい</reading>
<meaning>gentleman</meaning><meaning>samurai</meaning><meaning>samurai radical (no. 33)</meaning><meaning m_lang="fr">homme</meaning></rmgroup></reading_meaning></character>
<character><literal>㐂</literal><misc><stroke_count>6</stroke_count></misc></character></kanjidic2>"""


@pytest.fixture
def kanjidic(tmp_path):
    path = tmp_path / "kanjidic2.xml.gz"
    path.write_bytes(gzip.compress(XML.encode()))
    return path


def test_parse_keeps_english_and_japanese(kanjidic):
    assert list(kanji.parse(kanjidic)) == [
        ("士", {"m": ["gentleman", "samurai"], "name": "samurai", "on": ["シ"], "kun": ["さむらい"], "strokes": 3})]


def test_damaged_file_keeps_the_installed_kanji(data, kanjidic):
    with db.connect() as con:
        with pytest.raises(ValueError, match="only 1 kanji"):
            kanji.load(con, kanjidic)
        assert con.execute("SELECT count(*) FROM kanji").fetchone()[0] > 1


def test_explain_includes_the_parts_of_parts(data):
    with db.connect() as con:
        found = kanji.explain(con, "読むx")
    assert found["読"]["parts"] == ["言", "売"] and found["売"]["parts"] == ["士", "冖", "儿"]
    assert found["士"]["name"] == "samurai"
    assert "む" not in found and "x" not in found
    assert len(found["読"]["stories"]) == 2


def test_variant_opens_its_full_form(data):
    with db.connect() as con:
        assert kanji.explain(con, "海")["氵"]["parts"] == ["水"]


def test_stories_file_is_complete():
    """The licence requires the author of each story."""
    stories = kanji._file("stories.json")
    assert len(stories) > 2900
    for found in stories.values():
        assert all(text and author and isinstance(votes, int) for text, author, votes in found)
        assert [s[2] for s in found] == sorted((s[2] for s in found), reverse=True)
    assert "<script" not in json.dumps(stories)

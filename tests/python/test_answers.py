"""読取値の正規化（要件 §2.1.1・F-306・F-306a）。"""

import pytest

from examcore.answers import BLANK, MULTI, UNREADABLE, label, normalize, with_kana


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("1", "1"), ("4", "4"), (" 2 ", "2"), ("３", "3"),       # 全角も半角に
        ("", BLANK), (None, BLANK), ("  ", BLANK),
        ("ア", "1"), ("イ", "2"), ("ウ", "3"), ("エ", "4"),       # カタカナは数字として採点（F-306a）
        ("23", MULTI), ("1ア", MULTI), ("複数", MULTI),             # 複数記入は誤答（F-306）
        ("5", UNREADABLE), ("0", UNREADABLE), ("7", UNREADABLE), ("オ", UNREADABLE), ("x", UNREADABLE),
    ],
)
def test_normalize(raw, expected):
    assert normalize(raw) == expected


def test_kana_can_be_rejected():
    assert normalize("ウ", accept_kana=False) == UNREADABLE
    assert normalize("1ア", accept_kana=False) == UNREADABLE


def test_label_and_kana():
    assert label(BLANK) == "無解答" and label("3") == "3"
    assert with_kana("3") == "3（ウ）" and with_kana(MULTI) == MULTI

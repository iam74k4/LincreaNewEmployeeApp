"""採点と集計（要件 F-307・F-505・F-604）。"""

import pytest

from examcore.grading import ALL, Question, grade, is_correct, key, regrade_needed

CUR = ["ストラテジ", "マネジメント", "テクノロジ"]
NEW = ["ビジネス", "テクノロジ", "セキュリティ・倫理"]


def q(no, exam, correct, cur, new):
    return Question(no, exam, correct, {"cur": cur, "new": new})


QS = [
    q(1, "IP", key(2), "ストラテジ", "セキュリティ・倫理"),
    q(2, "IP", key(3), "ストラテジ", "ビジネス"),
    q(3, "IP", key(1), "マネジメント", "ビジネス"),
    q(4, "FE", key(2, 4), "テクノロジ", "テクノロジ"),     # 複数正解
    q(5, "FE", ALL, "テクノロジ", "セキュリティ・倫理"),  # 全員正解
]


@pytest.mark.parametrize(
    "value, correct, ok",
    [
        ("2", key(2), True), ("3", key(2), False), ("", key(2), False), ("複数", key(2), False), ("?", key(2), False),
        ("2", key(2, 4), True), ("4", key(2, 4), True), ("1", key(2, 4), False),
        ("", ALL, True), ("複数", ALL, True), ("1", ALL, True),
    ],
)
def test_is_correct(value, correct, ok):
    assert is_correct(value, correct) is ok


def test_grade_counts_by_scheme_and_exam():
    g = grade(QS, {1: "2", 2: "1", 3: "ア", 4: "4", 5: ""}, "cur", CUR)
    assert (g.score, g.n) == (4, 5) and g.rate == 0.8
    assert [(c, t.correct, t.total) for c, t in g.by_category.items()] == [("ストラテジ", 1, 2), ("マネジメント", 1, 1), ("テクノロジ", 2, 2)]
    assert (g.by_exam["IP"].correct, g.by_exam["IP"].total, g.by_exam["FE"].correct, g.by_exam["FE"].total) == (2, 3, 2, 2)
    n = grade(QS, {1: "2", 2: "1", 3: "ア", 4: "4", 5: ""}, "new", NEW)
    assert n.score == g.score  # 体系を替えても点数は同じ
    assert {c: (t.correct, t.total) for c, t in n.by_category.items()} == {"ビジネス": (1, 2), "テクノロジ": (1, 1), "セキュリティ・倫理": (2, 2)}


def test_missing_answers_are_blank():
    g = grade(QS[:3], {}, "cur")
    assert g.score == 0 and all(r["value"] == "" for r in g.rows)


def test_multiple_marks_are_wrong():
    g = grade(QS[:1], {1: "23"}, "cur")
    assert g.rows[0] == {"q": 1, "value": "複数", "correct": False, "category": "ストラテジ", "exam": "IP"}


def test_categories_without_questions_are_listed_as_zero():
    g = grade(QS[:1], {1: "2"}, "cur", CUR)
    assert g.by_category["マネジメント"].total == 0 and g.by_category["マネジメント"].rate == 0.0


def test_unknown_scheme_is_an_error():
    with pytest.raises(KeyError):
        grade(QS, {}, "old")


@pytest.mark.parametrize("bad", [frozenset(), key(5), frozenset({"ア"})])
def test_invalid_answer_key(bad):
    with pytest.raises(ValueError):
        Question(1, "IP", bad, {"cur": "ストラテジ"})


def test_empty_test():
    g = grade([], {}, "cur")
    assert (g.score, g.n, g.rate) == (0, 0, 0.0)


def test_regrade_needed():
    assert regrade_needed(key(2), key(2, 4)) and regrade_needed(key(2), ALL) and not regrade_needed(key(2), key(2))

"""分野別の分析（要件 F-501〜F-513）。"""

from examcore.analytics import cohort, flagged, follow_up, reached, weakest
from examcore.grading import Question, grade, key

CUR = ["ストラテジ", "マネジメント", "テクノロジ"]
QS = [Question(i + 1, "IP", key(1), {"cur": c}) for i, c in enumerate(["ストラテジ"] * 4 + ["マネジメント"] * 3 + ["テクノロジ"] * 3)]


def g(correct_nos):
    return grade(QS, {n: "1" for n in correct_nos}, "cur", CUR)


def test_flagged_below_floor():
    r = g([1, 2, 5, 8, 9, 10])          # ストラテジ 2/4、マネジメント 1/3（33%）、テクノロジ 3/3
    assert flagged(r) == []
    r = g([1, 2, 8])                    # マネジメント 0/3、テクノロジ 1/3
    assert flagged(r) == ["マネジメント"]
    assert flagged(r, floor=0.5) == ["マネジメント", "テクノロジ"]


def test_flagged_ignores_categories_without_questions():
    r = grade(QS[:4], {}, "cur", CUR)
    assert flagged(r) == ["ストラテジ"]


def test_reached_target():
    assert reached(g(range(1, 7))) and not reached(g(range(1, 6)))


def test_cohort_average_of_individual_rates():
    a, b = g([1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), g([])
    avg = cohort([a, b])
    assert avg == {"total": 0.5, "ストラテジ": 0.5, "マネジメント": 0.5, "テクノロジ": 0.5}
    assert cohort([]) == {}


def test_weakest():
    assert weakest({"total": 0.6, "ストラテジ": 0.7, "マネジメント": 0.4, "テクノロジ": 0.4}) == "マネジメント"
    assert weakest({"total": 0.5}) is None


def test_follow_up():
    res = {"TR-1": g(range(1, 11)), "TR-2": g([1, 2, 8])}
    assert follow_up(res) == {"TR-2": ["マネジメント"]}

"""出題する問題の選択（要件 F-207・F-210〜F-212・F-602、§7.2.2）。"""

from collections import Counter

import pytest

from examcore.selection import Candidate, available, pick_balanced, remaining, select

YEARS = [2019, 2020, 2021, 2022, 2023, 2024, 2025]


def pool(per_year=10, years=YEARS, exam="IP", cat="ストラテジ"):
    return [Candidate(f"{exam}-{y}-{i:02d}", exam, y, cat, f"{exam}-{y}-{i:02d}") for y in years for i in range(per_year)]


def test_balanced_across_years():
    picked = select(pool(), {"IP": {"ストラテジ": 21}}, None, set(), seed=1).picked
    assert set(Counter(c.year for c in picked).values()) == {3}   # 7 年度 × 3 問


def test_balanced_when_not_divisible():
    picked = select(pool(), {"IP": {"ストラテジ": 10}}, None, set(), seed=2).picked
    counts = Counter(c.year for c in picked)
    assert len(picked) == 10 and max(counts.values()) - min(counts.values()) <= 1


def test_start_year_varies_between_tests():
    firsts = {select(pool(), {"IP": {"ストラテジ": 3}}, None, set(), seed=s).picked[0].year for s in range(40)}
    assert len(firsts) >= 5   # いつも同じ年度から選ばれない


def test_year_with_many_questions_does_not_dominate():
    # 旧制度の午前のように問題の多い年度があっても偏らない
    p = pool(per_year=80, years=[2019]) + pool(per_year=5, years=[2024, 2025])
    picked = select(p, {"IP": {"ストラテジ": 9}}, None, set(), seed=3).picked
    assert Counter(c.year for c in picked) == {2019: 3, 2024: 3, 2025: 3}


def test_exhausted_year_is_filled_by_others():
    p = pool(per_year=1, years=[2023]) + pool(per_year=10, years=[2024, 2025])
    picked = select(p, {"IP": {"ストラテジ": 9}}, None, set(), seed=4).picked
    c = Counter(x.year for x in picked)
    assert c[2023] == 1 and c[2024] + c[2025] == 8 and abs(c[2024] - c[2025]) <= 1


def test_year_filter():
    picked = select(pool(), {"IP": {"ストラテジ": 5}}, [2024], set(), seed=5).picked
    assert {c.year for c in picked} == {2024}


def test_excluded_groups_are_never_picked():
    p = pool()
    used = {c.group for c in p if c.year in (2024, 2025)}  # 出題済み・予約済み
    picked = select(p, {"IP": {"ストラテジ": 20}}, None, used, seed=6).picked
    assert not used & {c.group for c in picked}


def test_same_group_only_once_per_test():
    # 別の年度に同じ内容の問題（同一問題グループ）がある
    p = [Candidate(f"IP-{y}-01", "IP", y, "ストラテジ", "G-same") for y in YEARS] + pool(per_year=2)
    picked = select(p, {"IP": {"ストラテジ": 15}}, None, set(), seed=7).picked
    groups = [c.group for c in picked]
    assert len(groups) == len(set(groups)) and groups.count("G-same") <= 1


def test_same_group_across_categories_or_exams():
    a = Candidate("IP-2024-01", "IP", 2024, "ストラテジ", "G1")
    b = Candidate("FE-2023-07", "FE", 2023, "ストラテジ", "G1")   # IP と FE で同じ問題
    picked = select([a, b], {"IP": {"ストラテジ": 1}, "FE": {"ストラテジ": 1}}, None, set(), seed=8)
    assert len(picked.picked) == 1 and picked.short == {("FE", "ストラテジ"): 1}


def test_shortage_is_reported():
    s = select(pool(per_year=1, years=[2025]), {"IP": {"ストラテジ": 3}}, None, set(), seed=9)
    assert len(s.picked) == 1 and s.short == {("IP", "ストラテジ"): 2} and s.shortage == 2


def test_respects_exam_and_category():
    p = pool(exam="IP", cat="ストラテジ") + pool(exam="FE", cat="テクノロジ")
    s = select(p, {"IP": {"ストラテジ": 4}, "FE": {"テクノロジ": 6}}, None, set(), seed=10)
    assert Counter((c.exam, c.category) for c in s.picked) == {("IP", "ストラテジ"): 4, ("FE", "テクノロジ"): 6}


def test_deterministic_with_seed_and_input_order():
    p = pool()
    a = select(p, {"IP": {"ストラテジ": 8}}, None, set(), seed=11).picked
    b = select(list(reversed(p)), {"IP": {"ストラテジ": 8}}, None, set(), seed=11).picked
    assert a == b


def test_zero_requested():
    assert select(pool(), {"IP": {"ストラテジ": 0}}, None, set(), seed=1).picked == []


def test_remaining_counts_groups_once():
    p = pool(per_year=2, years=[2024, 2025]) + [Candidate("IP-2023-dup", "IP", 2023, "ストラテジ", "IP-2024-00")]
    assert remaining(p, None, set()) == {("IP", "ストラテジ"): 4}
    assert remaining(p, [2025], {"IP-2025-00"}) == {("IP", "ストラテジ"): 1}


def test_available():
    p = pool(per_year=2, years=[2024, 2025])
    assert len(available(p, [2025], set())) == 2 and len(available(p, None, {"IP-2024-00"})) == 3


@pytest.mark.parametrize("k", [0, 1, 5])
def test_pick_balanced_updates_used_groups(k):
    import random
    used: set[str] = set()
    out = pick_balanced(pool(), k, random.Random(0), used)
    assert len(out) == k and used == {c.group for c in out}

"""出題数の割り振り（最大剰余法。要件 F-202・F-206、§7.2.2）。"""

import random

import pytest

from examcore.allocation import alloc, parse_ratio, plan

CUR = {"IP": {"ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45}, "FE": {"ストラテジ": 20, "マネジメント": 15, "テクノロジ": 65}}
NEW = {"IP": {"ビジネス": 40, "テクノロジ": 35, "セキュリティ・倫理": 25}, "FE": {"ビジネス": 25, "テクノロジ": 50, "セキュリティ・倫理": 25}}


def test_documented_example_50_mix():
    # 要件 §7.2.2 の例: 50 問・混合 6:4・現行 → IP 30（11・6・13）＋FE 20（4・3・13）
    assert plan(50, "mix", "6:4", CUR) == {"IP": {"ストラテジ": 11, "マネジメント": 6, "テクノロジ": 13}, "FE": {"ストラテジ": 4, "マネジメント": 3, "テクノロジ": 13}}


def test_mock_example_20_mix():
    # モックの第3回（20 問・混合 6:4）: IP 12（4・2・6）＋FE 8（2・1・5）
    assert plan(20, "mix", "6:4", CUR) == {"IP": {"ストラテジ": 4, "マネジメント": 2, "テクノロジ": 6}, "FE": {"ストラテジ": 2, "マネジメント": 1, "テクノロジ": 5}}


def test_new_scheme_50_mix():
    p = plan(50, "mix", "6:4", NEW)
    assert p == {"IP": {"ビジネス": 12, "テクノロジ": 11, "セキュリティ・倫理": 7}, "FE": {"ビジネス": 5, "テクノロジ": 10, "セキュリティ・倫理": 5}}


@pytest.mark.parametrize("scope, n, total", [("IP", 100, 100), ("FE", 60, 60), ("mix", 20, 20), ("mix", 100, 100)])
def test_plan_totals(scope, n, total):
    p = plan(n, scope, "7:3", CUR)
    assert sum(sum(v.values()) for v in p.values()) == total


def test_fe_only_is_limited_to_60():
    with pytest.raises(ValueError):
        plan(100, "FE", "6:4", CUR)


@pytest.mark.parametrize("bad", ["6-4", "0:0", "-1:3"])
def test_bad_ratio(bad):
    with pytest.raises(ValueError):
        parse_ratio(bad)


def test_unknown_scope():
    with pytest.raises(ValueError):
        plan(20, "SG", "6:4", CUR)


def test_alloc_edge_cases():
    assert alloc(0, {"a": 1, "b": 1}) == {"a": 0, "b": 0}
    assert alloc(5, {}) == {}
    assert alloc(3, {"a": 0, "b": 0, "c": 0}) == {"a": 1, "b": 1, "c": 1}   # 比率がすべて 0 → 均等
    assert alloc(1, {"a": 1, "b": 1}) == {"a": 1, "b": 0}                   # 同点は並び順で先に
    assert alloc(4, {"a": 0, "b": 3}) == {"a": 0, "b": 4}
    with pytest.raises(ValueError):
        alloc(-1, {"a": 1})
    with pytest.raises(ValueError):
        alloc(3, {"a": -1, "b": 2})


def test_alloc_properties_random():
    rnd = random.Random(1)
    for _ in range(500):
        n = rnd.randint(0, 120)
        w = {f"k{i}": rnd.randint(0, 50) for i in range(rnd.randint(1, 5))}
        out = alloc(n, w)
        assert sum(out.values()) == n
        tot = sum(w.values()) or len(w)
        for k, v in out.items():
            ideal = n * (w[k] if sum(w.values()) else 1) / tot
            assert ideal - 1 < v < ideal + 1  # 理想の値との差は 1 未満

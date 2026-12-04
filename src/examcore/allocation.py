"""出題数の割り振り（要件 F-202・F-206、§7.2.2）。"""

from __future__ import annotations

import math


def alloc(n: int, weights: dict[str, float]) -> dict[str, int]:
    """n 問を比率で割り振る（最大剰余法）。

    端数は、小数部の大きい順に 1 問ずつ足す。小数部が同じなら weights の並び順で先のものに足す。
    比率がすべて 0 のときは、均等の比率として扱う。
    """
    if n < 0:
        raise ValueError("問題数は 0 以上")
    if not weights:
        return {}
    if any(w < 0 for w in weights.values()):
        raise ValueError("比率は 0 以上")
    total = sum(weights.values())
    w = weights if total > 0 else {k: 1 for k in weights}
    total = sum(w.values())
    raw = {k: n * v / total for k, v in w.items()}
    out = {k: math.floor(v) for k, v in raw.items()}
    left = n - sum(out.values())
    order = sorted(w, key=lambda k: -(raw[k] - out[k]))  # sorted は安定なので同点は並び順
    for k in order[:left]:
        out[k] += 1
    return out


def parse_ratio(ratio: str) -> tuple[int, int]:
    """"6:4" → (6, 4)。"""
    a, b = (int(x) for x in ratio.split(":"))
    if a < 0 or b < 0 or a + b == 0:
        raise ValueError(f"配分が不正: {ratio}")
    return a, b


def plan(n: int, scope: str, ratio: str, weights: dict[str, dict[str, float]]) -> dict[str, dict[str, int]]:
    """試験 × 分野ごとの出題数。

    scope: "mix"（IP＋FE）/ "IP" / "FE"。ratio は混合のときの IP:FE。
    weights は試験 → 分野 → 比率（試験ごとの出題傾向、または担当者の指定）。
    """
    if scope == "mix":
        a, b = parse_ratio(ratio)
        per_exam = alloc(n, {"IP": a, "FE": b})
    elif scope in ("IP", "FE"):
        per_exam = {scope: n}
    else:
        raise ValueError(f"出題する試験が不正: {scope}")
    if scope == "FE" and n > 60:
        raise ValueError("基本情報のみは 60 問まで")
    return {e: alloc(k, weights[e]) for e, k in per_exam.items()}

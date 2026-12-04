"""分野別の分析（要件 F-501〜F-513）。"""

from __future__ import annotations

from .grading import Graded

TARGET = 0.60   # 総合の目安
FLOOR = 0.30    # 分野別の下限の目安（新制度の基準は未発表のため仮に同じ値）


def flagged(g: Graded, floor: float = FLOOR) -> list[str]:
    """下限の目安を下回った分野（問題がない分野は除く）。"""
    return [c for c, t in g.by_category.items() if t.total and t.rate < floor]


def reached(g: Graded, target: float = TARGET) -> bool:
    return g.rate >= target


def cohort(results: list[Graded]) -> dict[str, float]:
    """同期の平均。総合と分野ごとに、一人ひとりの正答率の平均をとる（その分野の問題がない人は除く）。"""
    if not results:
        return {}
    out = {"total": sum(r.rate for r in results) / len(results)}
    cats = []
    for r in results:
        cats += [c for c in r.by_category if c not in cats]
    for c in cats:
        rates = [r.by_category[c].rate for r in results if c in r.by_category and r.by_category[c].total]
        if rates:
            out[c] = sum(rates) / len(rates)
    return out


def weakest(avg: dict[str, float]) -> str | None:
    """平均が最も低い分野（同点なら先の分野）。"""
    cats = [(c, v) for c, v in avg.items() if c != "total"]
    return min(cats, key=lambda cv: cv[1])[0] if cats else None


def follow_up(results: dict[str, Graded], floor: float = FLOOR) -> dict[str, list[str]]:
    """要フォロー（下限の目安を下回った分野がある受講者 → その分野）。F-512。"""
    return {tid: f for tid, g in results.items() if (f := flagged(g, floor))}

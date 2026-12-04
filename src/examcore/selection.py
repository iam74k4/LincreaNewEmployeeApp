"""出題する問題の選択（要件 F-207・F-210〜F-212・F-602、§7.2.2）。

- 対象受講者の誰かにとって出題済み・予約済みの同一問題グループは選ばない。
- 1 回のテスト回で、同じ同一問題グループから 2 問を選ばない。
- 対象とした年度の中で、年度に偏りなく選ぶ（年度へ順番に 1 問ずつ。各年度の中は無作為）。
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    qid: str
    exam: str
    year: int
    category: str   # 選んだ分野の体系での大分類
    group: str      # 同一問題グループ（同じ内容の問題は同じ値）


@dataclass
class Selection:
    picked: list[Candidate]
    short: dict[tuple[str, str], int]   # (試験, 分野) → 足りなかった数

    @property
    def shortage(self) -> int:
        return sum(self.short.values())


def available(pool: list[Candidate], years: list[int] | None, excluded_groups: set[str]) -> list[Candidate]:
    """年度の条件に合い、除外（出題済み・予約済み）に当たらない問題。"""
    ys = set(years) if years else None
    return [c for c in pool if (ys is None or c.year in ys) and c.group not in excluded_groups]


def pick_balanced(cands: list[Candidate], k: int, rng: random.Random, used_groups: set[str]) -> list[Candidate]:
    """年度に偏りなく k 問を選ぶ。used_groups は選んだグループで更新する。

    年度を順番に回して 1 問ずつ取る。回し始める年度は無作為に決める（k が年度の数より少ないときに、
    いつも同じ年度から選ばれないように）。各年度の中は無作為。ある年度が尽きたら残りの年度で埋める。
    """
    by_year: dict[int, list[Candidate]] = {}
    for c in cands:
        by_year.setdefault(c.year, []).append(c)
    years = sorted(by_year)
    if years:
        s = rng.randrange(len(years))
        years = years[s:] + years[:s]
    queues = {}
    for y in years:
        lst = sorted(by_year[y], key=lambda c: c.qid)  # 入力の順に左右されないように並べてから混ぜる
        rng.shuffle(lst)
        queues[y] = lst
    out: list[Candidate] = []
    while len(out) < k and queues:
        for y in list(queues):
            if len(out) >= k:
                break
            q = queues[y]
            while q and q[0].group in used_groups:
                q.pop(0)
            if not q:
                del queues[y]
                continue
            c = q.pop(0)
            used_groups.add(c.group)
            out.append(c)
            if not q:
                del queues[y]
    return out


def select(pool: list[Candidate], counts: dict[str, dict[str, int]], years: list[int] | None,
           excluded_groups: set[str], seed: int) -> Selection:
    """試験 × 分野ごとの出題数（allocation.plan の結果）に従って問題を選ぶ。"""
    rng = random.Random(seed)
    avail = available(pool, years, excluded_groups)
    used: set[str] = set()
    picked: list[Candidate] = []
    short: dict[tuple[str, str], int] = {}
    for exam, per_cat in counts.items():
        for cat, k in per_cat.items():
            got = pick_balanced([c for c in avail if c.exam == exam and c.category == cat], k, rng, used)
            picked += got
            if len(got) < k:
                short[(exam, cat)] = k - len(got)
    return Selection(picked, short)


def remaining(pool: list[Candidate], years: list[int] | None, excluded_groups: set[str]) -> dict[tuple[str, str], int]:
    """試験 × 分野ごとの「全員が未出題の残り数」（F-208・F-213）。同じグループは 1 と数える。"""
    out: dict[tuple[str, str], set[str]] = {}
    for c in available(pool, years, excluded_groups):
        out.setdefault((c.exam, c.category), set()).add(c.group)
    return {k: len(v) for k, v in out.items()}

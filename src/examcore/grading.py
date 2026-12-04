"""採点と分野別の集計（要件 F-307・F-505・F-604、§7.5）。

採点は「読み取った解答 ＝ 登録済みの正解」の照合だけ。OCR に正誤を判断させない（要件 §2.1-3）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .answers import BLANK, DIGITS, normalize

ALL = "ALL"  # 全員正解（IPA が全員を正解とした問題）


@dataclass(frozen=True)
class Question:
    no: int                                  # テスト回の中の問番号（1〜N）
    exam: str                                # "IP" / "FE"
    correct: frozenset[str] | str            # 正解の数字の集合、または ALL
    categories: dict[str, str] = field(default_factory=dict, hash=False)  # 分野の体系 → 大分類

    def __post_init__(self):
        if self.correct != ALL:
            bad = set(self.correct) - set(DIGITS)
            if not self.correct or bad:
                raise ValueError(f"問{self.no}: 正解は 1〜4 の集合か ALL（{self.correct!r}）")


def key(*digits: int | str) -> frozenset[str]:
    """正解の集合を作る。key(2) / key(2, 4)（複数正解）。"""
    return frozenset(str(d) for d in digits)


def is_correct(value: str, correct: frozenset[str] | str) -> bool:
    """1 欄の正誤。全員正解なら無解答でも正解。複数記入・無解答・判読不能は誤答。"""
    if correct == ALL:
        return True
    return value in DIGITS and value in correct


@dataclass
class Tally:
    correct: int = 0
    total: int = 0

    @property
    def rate(self) -> float:
        return self.correct / self.total if self.total else 0.0

    def add(self, ok: bool) -> None:
        self.total += 1
        self.correct += ok


@dataclass
class Graded:
    score: int
    n: int
    rows: list[dict]
    by_category: dict[str, Tally]
    by_exam: dict[str, Tally]

    @property
    def rate(self) -> float:
        return self.score / self.n if self.n else 0.0


def grade(questions: list[Question], answers: dict[int, str], scheme: str, categories: list[str] | None = None,
          accept_kana: bool = True) -> Graded:
    """1 人分を採点し、指定した分野の体系で集計する。

    answers は問番号 → 読取値（確定値）。ない問番号は無解答として扱う。
    categories を渡すと、その順で（問題がない分野も 0/0 で）並べる。
    """
    by_cat: dict[str, Tally] = {c: Tally() for c in (categories or [])}
    by_exam: dict[str, Tally] = {}
    rows = []
    for q in sorted(questions, key=lambda x: x.no):
        if scheme not in q.categories:
            raise KeyError(f"問{q.no}: 分野の体系 {scheme!r} の分野がない")
        v = normalize(answers.get(q.no, BLANK), accept_kana)
        ok = is_correct(v, q.correct)
        cat = q.categories[scheme]
        by_cat.setdefault(cat, Tally()).add(ok)
        by_exam.setdefault(q.exam, Tally()).add(ok)
        rows.append({"q": q.no, "value": v, "correct": ok, "category": cat, "exam": q.exam})
    return Graded(sum(r["correct"] for r in rows), len(rows), rows, by_cat, by_exam)


def regrade_needed(old: frozenset[str] | str, new: frozenset[str] | str) -> bool:
    """正解の訂正で、過去の採点のやり直しが要るか（F-604）。"""
    return old != new

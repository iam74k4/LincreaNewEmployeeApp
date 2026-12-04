"""IPA の解答例の PDF から、問番号ごとの正解（と、あれば分野・分類）を読み取る（要件 §2.4）。

解答例は「問番号・正解・分野・大分類・中分類」の表。表が左右に並んでいても、行の中の「問N 正解」を順に拾う。
正解の表記: ア〜エ（→ 1〜4）、複数正解（「ア，ウ」「ア又はウ」）、全員正解。
分野は「ストラテジ系」などの語か、「T・M・S」と分類の番号のどちらかで書かれていれば読む。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from . import pdftext

KANA = {"ア": "1", "イ": "2", "ウ": "3", "エ": "4"}
ANS = r"全員正解|[アイウエ](?:\s*(?:,|、|・|又は|または|及び|と)\s*[アイウエ])*"
ROW = re.compile(rf"問\s*(\d{{1,3}})\s*[:：]?\s*({ANS})(?![ァ-ヶ])")
NOTE_ALL = re.compile(r"問\s*(\d{1,3})\s*(?:は|については)[^。]{0,40}全員(?:を)?正解")
FIELD = {"ストラテジ": "ストラテジ", "マネジメント": "マネジメント", "テクノロジ": "テクノロジ"}
LETTER = {"S": "ストラテジ", "M": "マネジメント", "T": "テクノロジ"}
# シラバスの大分類と中分類（番号は IPA の共通キャリア・スキルフレームワークの並び）
MAJOR = ["企業と法務", "経営戦略", "システム戦略", "開発技術", "プロジェクトマネジメント", "サービスマネジメント", "基礎理論", "コンピュータシステム", "技術要素"]
MAJOR_FIELD = {m: ("ストラテジ" if i < 3 else "マネジメント" if i < 6 else "テクノロジ") for i, m in enumerate(MAJOR)}
MINOR = ["企業活動", "法務", "経営戦略マネジメント", "技術戦略マネジメント", "ビジネスインダストリ", "システム戦略", "システム企画",
         "システム開発技術", "ソフトウェア開発管理技術", "プロジェクトマネジメント", "サービスマネジメント", "システム監査", "基礎理論",
         "アルゴリズムとプログラミング", "コンピュータ構成要素", "システム構成要素", "ソフトウェア", "ハードウェア",
         "ヒューマンインタフェース", "マルチメディア", "データベース", "ネットワーク", "セキュリティ"]
MINOR_ALIAS = {"情報デザイン": "ヒューマンインタフェース", "情報メディア": "マルチメディア"}
MINOR_MAJOR = [0, 0, 1, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 6, 7, 7, 7, 7, 8, 8, 8, 8, 8]  # 中分類 → 大分類の添字


@dataclass
class AnswerRow:
    no: int
    answer: str            # "2"・"2,4"・"ALL"
    field: str = ""        # 現行の分野（ストラテジ・マネジメント・テクノロジ）。読めなければ空
    minor: str = ""        # 中分類（読めれば）


def to_answer(token: str) -> str:
    token = unicodedata.normalize("NFKC", token)
    if "全員" in token:
        return "ALL"
    return ",".join(sorted({KANA[c] for c in token if c in KANA}))


def _categories(rest: str) -> tuple[str, str]:
    """「問N 正解」に続く文字列から、分野と中分類を読む。"""
    field = next((v for k, v in FIELD.items() if k in rest), "")
    minor = next((MINOR_ALIAS.get(m, m) for m in sorted(MINOR + list(MINOR_ALIAS), key=len, reverse=True) if m in rest), "")
    if not field:
        m = re.match(r"\s*([SMT])\s+(\d{1,2})\s+(\d{1,2})", rest)   # 分野の記号と、大分類・中分類の番号
        if m:
            field = LETTER[m.group(1)]
            mi = int(m.group(3)) - 1
            if not minor and 0 <= mi < len(MINOR) and MAJOR_FIELD[MAJOR[MINOR_MAJOR[mi]]] == field:
                minor = MINOR[mi]
        else:
            m = re.match(r"\s*([SMT])(?:\s|$)", rest)
            field = LETTER[m.group(1)] if m else ""
    if not field:
        major = next((x for x in MAJOR if x in rest), "")
        field = MAJOR_FIELD.get(major, "")
    if minor and not field:
        field = MAJOR_FIELD[MAJOR[MINOR_MAJOR[MINOR.index(minor)]]]
    return field, minor


def parse_lines(lines: list[str]) -> dict[int, AnswerRow]:
    rows: dict[int, AnswerRow] = {}
    for raw in lines:
        line = unicodedata.normalize("NFKC", raw)
        ms = list(ROW.finditer(line))
        for i, m in enumerate(ms):
            rest = line[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(line)]
            no = int(m.group(1))
            field, minor = _categories(rest)
            rows.setdefault(no, AnswerRow(no, to_answer(m.group(2)), field, minor))
    text = unicodedata.normalize("NFKC", "".join(lines))
    for m in NOTE_ALL.finditer(text):  # 注記「問 23 は…全員を正解とする」
        no = int(m.group(1))
        if no in rows:
            rows[no].answer = "ALL"
    return rows


def parse(path: str | Path) -> dict[int, AnswerRow]:
    rows = parse_lines(pdftext.full_text(path))
    if not rows:
        raise ValueError("解答例の表（問番号と正解）が見つかりません（IPA の解答例の PDF か確かめてください）")
    return rows

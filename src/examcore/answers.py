"""読み取った解答の正規化（要件 §2.1.1・F-306・F-306a）。"""

from __future__ import annotations

BLANK = ""          # 無解答
MULTI = "複数"      # 複数記入（無効・誤答）
UNREADABLE = "?"    # 判読不能（AI の再判定に回す）
DIGITS = ("1", "2", "3", "4")
KANA = {"ア": "1", "イ": "2", "ウ": "3", "エ": "4"}
TO_KANA = {v: k for k, v in KANA.items()}
_WIDE = str.maketrans("１２３４", "1234")


def normalize(raw: str | None, accept_kana: bool = True) -> str:
    """読取値を 1〜4・無解答・複数・判読不能のどれかにそろえる。

    - 全角数字は半角に直す。前後の空白は無視する。
    - カタカナ（ア〜エ）は、accept_kana のとき対応する数字として扱う（F-306a。案は採点する）。
    - 1〜4 以外の文字や、2 文字以上は複数記入として扱う（複数記入は誤答。F-306）。
    """
    s = (raw or "").strip().translate(_WIDE)
    if s == "":
        return BLANK
    if s == MULTI:
        return MULTI
    if accept_kana and s in KANA:
        return KANA[s]
    if s in DIGITS:
        return s
    if len(s) >= 2 and all(c in DIGITS or (accept_kana and c in KANA) for c in s):
        return MULTI
    return UNREADABLE


def label(value: str) -> str:
    """印刷物・画面での表示。無解答は「無解答」と書く。"""
    return "無解答" if value == BLANK else value


def with_kana(digit: str) -> str:
    """「3（ウ）」の形。冊子の選択肢は IPA の表記（ア〜エ）のままなので、正解の表示に添える。"""
    return f"{digit}（{TO_KANA[digit]}）" if digit in TO_KANA else digit

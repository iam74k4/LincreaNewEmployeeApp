"""分野を付ける（要件 §2.4: 現行と新制度の両方）。

現行の分野: ①解答例に書かれた分野 ②問番号の範囲（data/ipa_rules.json）③本文の語、の順に決める。
新制度の分野（2027 年度〜。IPA の案）: 中分類と本文の語から決める。どちらも method="rule" と信頼度を記録し、
誤りは画面で個別に直す（F-601）。AI での分類（F-603）は、この関数を差し替える。
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

WORDS = {
    "ストラテジ": r"経営|企業|会社|株式|財務|会計|売上|利益|損益|原価|費用|投資|資金|在庫|マーケティング|顧客|販売|戦略|SWOT|PPM|BSC|CRM|SCM|ERP|"
                 r"著作権|特許|商標|契約|法律|法令|労働|派遣|請負|個人情報保護|コンプライアンス|ガバナンス|標準化|JIS|ISO|"
                 r"ビジネス|業務|電子商取引|EC|IoT を活用|DX|デジタルトランスフォーメーション|システム化計画|要件定義|調達|RFP|RFI",
    "マネジメント": r"プロジェクト|WBS|進捗|工数|見積|ガントチャート|アローダイアグラム|クリティカルパス|サービスマネジメント|ITIL|SLA|"
                   r"インシデント|問題管理|変更管理|サービスデスク|ファシリティ|監査|内部統制|開発プロセス|アジャイル|スクラム|"
                   r"ウォーターフォール|テスト工程|単体テスト|結合テスト|レビュー|保守|移行",
    "テクノロジ": r"CPU|メモリ|キャッシュ|2 進|2進|16 進|ビット|バイト|論理演算|アルゴリズム|プログラム|配列|スタック|キュー|"
                 r"データベース|SQL|関係|正規化|トランザクション|ネットワーク|IP アドレス|IPアドレス|TCP|LAN|プロトコル|"
                 r"OS|ファイル|ディスク|RAID|仮想化|クラウド|暗号|認証|セキュリティ|マルウェア|ウイルス|ファイアウォール|"
                 r"表計算|関数|グラフ|画像|音声|圧縮|解像度|インタフェース",
}
WORD_RE = {k: re.compile(v) for k, v in WORDS.items()}
SEC = re.compile(r"セキュリティ|暗号|署名|なりすまし|マルウェア|ウイルス|認証|不正アクセス|脆弱性|ファイアウォール|情報漏え?い|フィッシング|ランサム")
ETHICS = re.compile(r"著作権|個人情報|倫理|コンプライアンス|ハラスメント|プライバシ|不正競争|公益通報|情報モラル")
MINOR_NEW = {
    "セキュリティ": "セキュリティ・倫理",
    "システム開発技術": "テクノロジ", "ソフトウェア開発管理技術": "テクノロジ",
}


@lru_cache(maxsize=1)
def rules() -> dict:
    return json.loads((DATA / "ipa_rules.json").read_text(encoding="utf-8"))["ranges"]


def by_number(kind: str, no: int, total: int) -> str:
    """問番号の範囲で決まる分野（kind は ip・fe_am など）。問題数が想定と違えば使わない。"""
    r = rules().get(kind)
    if not r or r["total"] != total:
        return ""
    return next((cat for a, b, cat in r["ranges"] if a <= no <= b), "")


def by_words(text: str, exam: str) -> tuple[str, float]:
    """本文の語から現行の分野を推定する（信頼度 0〜1）。手がかりがなければ、その試験で最も多い分野。"""
    score = {k: len(rx.findall(text or "")) for k, rx in WORD_RE.items()}
    top = sorted(score.items(), key=lambda kv: -kv[1])
    if top[0][1] == 0:
        return ("テクノロジ", 0.2)
    margin = (top[0][1] - top[1][1]) / top[0][1]
    return (top[0][0], round(0.4 + 0.4 * margin, 2))


def current(kind: str, exam: str, no: int, total: int, answer_field: str, text: str) -> tuple[str, float]:
    if answer_field:
        return answer_field, 1.0
    cat = by_number(kind, no, total)
    if cat:
        return cat, 0.95
    return by_words(text, exam)


def new(cur: str, minor: str = "", text: str = "") -> tuple[str, float]:
    """新制度（ビジネス／テクノロジ／セキュリティ・倫理）の分野。"""
    if minor in MINOR_NEW:
        return MINOR_NEW[minor], 0.9
    if SEC.search(text or ""):
        return "セキュリティ・倫理", 0.7
    if (minor == "法務" or cur == "ストラテジ") and ETHICS.search(text or ""):
        return "セキュリティ・倫理", 0.6
    if cur == "テクノロジ":
        return "テクノロジ", 0.8
    if cur == "マネジメント":
        return ("テクノロジ", 0.6) if re.search(r"開発|テスト|アジャイル|プログラム", text or "") else ("ビジネス", 0.6)
    return "ビジネス", 0.8 if cur else 0.3

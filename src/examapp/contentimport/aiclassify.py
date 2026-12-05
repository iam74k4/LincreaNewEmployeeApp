"""外部 AI（Claude）による分野の分類（要件 §2.4・F-603）。

- 問題文（IPA が公表した文章）と出典だけを送り、分野の体系ごとの分野と、現行の中分類を答えてもらう。
- 答えは JSON スキーマで、体系の分野（と中分類）のどれかに限る。迷ったときは certain=false にしてもらい、
  画面の「分野が不確か」で担当者が確かめられるようにする。
- 体系の説明は SCHEME_GUIDE（IPA のシラバスの大分類・中分類）。新しい体系を足したときは分野名だけで分類する。
- 決め方（どの問題・どの体系を AI に回すか、規則で決めた分野をどう扱うか）は services/classify.py。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from ..secondary import ask_json

# 現行の体系（IT パスポート・基本情報の共通のシラバス）の中分類と、その中身（小分類）
MINOR_CUR = {
    "ストラテジ": {
        "企業と法務": "企業活動（経営・組織・会計・財務・業務分析）、法務（知的財産権・セキュリティ関連法規・労働関連法規・取引関連法規・標準化）",
        "経営戦略": "経営戦略マネジメント（SWOT・PPM・マーケティング）、技術戦略マネジメント、ビジネスインダストリ（e-ビジネス・IoT・AI の活用）",
        "システム戦略": "システム戦略（情報システム戦略・業務プロセス・ソリューション）、システム企画（要件定義・調達）",
    },
    "マネジメント": {
        "開発技術": "システム開発技術（要件定義・設計・テスト・保守）、ソフトウェア開発管理技術（開発プロセス・アジャイル）",
        "プロジェクトマネジメント": "プロジェクトの計画・スケジュール・コスト・リスク・品質・資源の管理",
        "サービスマネジメント": "サービスマネジメント（ITIL・SLA・インシデント・ファシリティ）、システム監査・内部統制",
    },
    "テクノロジ": {
        "基礎理論": "基礎理論（離散数学・応用数学・情報理論）、アルゴリズムとプログラミング",
        "コンピュータシステム": "コンピュータ構成要素（CPU・メモリ・入出力）、システム構成要素、ソフトウェア（OS・ファイル）、ハードウェア",
        "技術要素": "ヒューマンインタフェース、マルチメディア、データベース、ネットワーク、セキュリティ",
    },
}
MINORS = [m for d in MINOR_CUR.values() for m in d]
MINOR_OF = {m: cat for cat, d in MINOR_CUR.items() for m in d}

SCHEME_GUIDE = {
    "cur": {cat: "・".join(d) for cat, d in MINOR_CUR.items()},
    "new": {
        "ビジネス": "経営・会計・マーケティング・事業や業務の分析、法務（知的財産・セキュリティと個人情報以外の法規）、"
                    "システム戦略・企画、プロジェクトマネジメント、サービスマネジメント、システム監査",
        "テクノロジ": "基礎理論、アルゴリズムとプログラミング、コンピュータシステム、データベース、ネットワーク、"
                      "システム開発技術・ソフトウェア開発管理技術、AI・データ活用の技術",
        "セキュリティ・倫理": "情報セキュリティ（脅威・対策・暗号・認証・セキュリティ管理）、セキュリティ関連法規、"
                             "個人情報保護・プライバシー、知的財産権と情報倫理、コンプライアンス、AI の倫理・リスク",
    },
}
EXAM_NAME = {"IP": "ITパスポート", "FE": "基本情報技術者"}
MAX_TEXT = 1500


@dataclass(frozen=True)
class Item:
    id: str
    exam: str
    source: str
    text: str


@dataclass(frozen=True)
class Result:
    categories: dict          # 体系の key → 分野
    minor: str                # 現行の中分類（答えがなければ ""）
    certain: bool


class Classifier(Protocol):
    name: str

    def classify(self, items: list[Item], schemes: list[dict]) -> dict[str, Result]:
        """問題 → 体系ごとの分野。答えが出なかった問題は含めない。schemes は bank.schemes() の形。"""


def system_prompt(schemes: list[dict]) -> str:
    lines = ["あなたは、情報処理技術者試験（ITパスポート・基本情報技術者）の過去問を、IPA のシラバスに照らして分野に分類する係です。",
             "各問題について、次の分野の体系ごとに、最も当てはまる分野を 1 つ選んでください。問題が問うている知識で決め、"
             "問題文に出てくる業種や場面には引きずられないでください。"]
    for sc in schemes:
        guide = SCHEME_GUIDE.get(sc["key"], {})
        lines.append(f"\n■ 体系「{sc['name']}」（キー {sc['key']}）")
        for c in sc["categories"]:
            lines.append(f"- {c}" + (f": {guide[c]}" if c in guide else ""))
    lines.append("\n■ 現行の中分類（キー minor）")
    for cat, d in MINOR_CUR.items():
        for m, desc in d.items():
            lines.append(f"- {m}（{cat}）: {desc}")
    lines.append("\n問題文が途中で切れていたり、図だけで判断できなかったりして、分野を決めきれない問題は certain を false にしてください。")
    return "\n".join(lines)


def schema(schemes: list[dict]) -> dict:
    props = {"n": {"type": "integer"}, "minor": {"type": "string", "enum": MINORS}, "certain": {"type": "boolean"}}
    for sc in schemes:
        props[sc["key"]] = {"type": "string", "enum": list(sc["categories"])}
    item = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
    return {"type": "object", "properties": {"questions": {"type": "array", "items": item}},
            "required": ["questions"], "additionalProperties": False}


def user_content(items: list[Item]) -> list[dict]:
    parts = []
    for n, it in enumerate(items, 1):
        text = it.text.strip()
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT] + "…（以下略）"
        parts.append(f"=== 問題 {n}（{EXAM_NAME.get(it.exam, it.exam)}・{it.source.removeprefix('出典：')}）===\n{text}")
    parts.append(f"問題 1〜{len(items)} をすべて分類し、n に問題の番号を入れてください。")
    return [{"type": "text", "text": "\n\n".join(parts)}]


class ClaudeClassifier:
    def __init__(self, client, model: str):
        self.client, self.model = client, model
        self.name = f"claude:{model}"[:32]

    def classify(self, items: list[Item], schemes: list[dict]) -> dict[str, Result]:
        data = ask_json(self.client, self.model, system_prompt(schemes), user_content(items), schema(schemes), max_tokens=16000)
        out: dict[str, Result] = {}
        for row in (data or {}).get("questions", []):
            n = row.get("n")
            if not isinstance(n, int) or not 1 <= n <= len(items):
                continue
            cats = {sc["key"]: row.get(sc["key"]) for sc in schemes if row.get(sc["key"]) in sc["categories"]}
            if len(cats) != len(schemes):
                continue
            minor = row.get("minor") if row.get("minor") in MINOR_OF else ""
            out[items[n - 1].id] = Result(cats, minor, bool(row.get("certain")))
        return out

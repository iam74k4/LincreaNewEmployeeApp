"""問題（要件 F-600〜F-605）。分野の体系、問題の一覧、正解・分野の訂正。"""

from __future__ import annotations

import re

from sqlalchemy import func, select

from ..db import CategoryScheme, ExamSet, Question, QuestionCategory
from .context import Context, UserError

SCHEMES = [
    {"key": "new", "name": "新制度", "categories": ["ビジネス", "テクノロジ", "セキュリティ・倫理"], "sort": 0, "version": "2027-draft",
     # 新制度の比率は IPA の発表前の仮の値（要件 §12.2-N）
     "weights": {"IP": {"ビジネス": 40, "テクノロジ": 35, "セキュリティ・倫理": 25}, "FE": {"ビジネス": 25, "テクノロジ": 50, "セキュリティ・倫理": 25}}},
    {"key": "cur", "name": "現行", "categories": ["ストラテジ", "マネジメント", "テクノロジ"], "sort": 1, "version": "2026",
     "weights": {"IP": {"ストラテジ": 35, "マネジメント": 20, "テクノロジ": 45}, "FE": {"ストラテジ": 20, "マネジメント": 15, "テクノロジ": 65}}},
]
UNSURE = 0.7   # これ未満の分野（規則の推定・AI が決めきれなかったもの）は「分野が不確か」に出す
SEC = re.compile(r"セキュリティ|暗号|署名|なりすまし|マルウェア|ウイルス|認証|不正アクセス|脆弱性|ファイアウォール|情報漏え?い")
ETHICS = re.compile(r"著作権|個人情報|法|倫理|コンプライアンス|ハラスメント")


def ensure_schemes(ctx: Context) -> None:
    with ctx.db.session() as s:
        for sc in SCHEMES:
            if not s.get(CategoryScheme, sc["key"]):
                s.add(CategoryScheme(**sc))


def schemes(ctx: Context) -> list[dict]:
    with ctx.db.session() as s:
        return [{"key": x.key, "name": x.name, "categories": x.categories, "weights": x.weights, "version": x.version}
                for x in s.scalars(select(CategoryScheme).order_by(CategoryScheme.sort))]


def scheme(ctx: Context, key: str) -> dict:
    for sc in schemes(ctx):
        if sc["key"] == key:
            return sc
    raise UserError(f"分野の体系 {key} がありません")


def rule_new_category(cur: str, subcategory: str = "", text: str = "") -> str:
    """現行の分野から新制度の分野を仮に決める（AI を使わない場合。画面で直せる）。"""
    blob = f"{subcategory} {text}"
    if SEC.search(blob) or (cur == "ストラテジ" and subcategory == "企業と法務" and ETHICS.search(text)):
        return "セキュリティ・倫理"
    if cur == "テクノロジ" or subcategory == "開発技術":
        return "テクノロジ"
    return "ビジネス"


def normalize_answer(ans) -> str:
    """正解の表記をそろえる。2 → "2"、[2, 4] → "2,4"、"全員正解"・"ALL" → "ALL"。"""
    if isinstance(ans, (list, tuple, set)):
        parts = sorted({str(a).strip() for a in ans})
    else:
        a = str(ans).strip().upper()
        if a in ("ALL", "全員正解", "*"):
            return "ALL"
        kana = {"ア": "1", "イ": "2", "ウ": "3", "エ": "4"}
        parts = sorted({kana.get(p.strip(), p.strip()) for p in re.split(r"[,、・ ]+", a) if p.strip()})
    if not parts or any(p not in {"1", "2", "3", "4"} for p in parts):
        raise UserError(f"正解は 1〜4（複数はカンマ区切り）か「全員正解」です: {ans}")
    return ",".join(parts)


def answer_label(ans: str) -> str:
    return "全員正解" if ans == "ALL" else ans.replace(",", "・")


def _qdict(q: Question, scheme_keys: list[str]) -> dict:
    return {"id": q.id, "exam": q.exam, "year": q.year, "no": q.no, "source": q.source, "answer": q.answer,
            "answer_label": answer_label(q.answer), "group": q.group_id, "subcategory": q.subcategory,
            "text": q.text, "choices": q.choices, "has_pdf": bool(q.region), "active": q.active, "issue": q.import_issue,
            "set": q.set_key, "categories": {k: q.category(k) for k in scheme_keys},
            "methods": {c.scheme_key: c.method for c in q.categories},
            "unsure": {c.scheme_key: c.method != "manual" and (c.confidence or 0) < UNSURE for c in q.categories}}


def import_pack(ctx: Context, pack: dict) -> dict:
    """問題のまとまり（JSON）を取り込む。見本の問題・手入力の問題用。

    形: {"questions": [{"id","exam","year","category"（現行）,"categories"?（体系→分野）,"subcategory","text","choices","answer","source"?,"no"?,"group"?}]}
    """
    keys = [sc["key"] for sc in schemes(ctx)]
    added = updated = 0
    with ctx.db.session() as s:
        for d in pack.get("questions", []):
            cats = dict(d.get("categories") or {})
            if "category" in d:
                cats.setdefault("cur", d["category"])
            conf = {k: 1.0 for k in cats}                 # まとまりに書かれた分野は確か
            if "cur" in cats and "new" not in cats:       # 新制度の分野は規則で仮に決める（AI で付け直せる）
                cats["new"], conf["new"] = rule_new_category(cats["cur"], d.get("subcategory", ""), d.get("text", "")), 0.8
            if set(cats) - set(keys):
                raise UserError(f"{d['id']}: 不明な分野の体系")
            q = s.get(Question, d["id"])
            if q is None:
                q = Question(id=d["id"])
                s.add(q)
                added += 1
            else:
                updated += 1
            q.exam, q.year = d["exam"], int(d["year"])
            q.no = int(d.get("no", 0) or 0)
            q.answer = normalize_answer(d["answer"])
            q.group_id = d.get("group") or d["id"]
            q.subcategory = d.get("subcategory", "")
            q.text, q.choices = d.get("text"), d.get("choices")
            q.source = d.get("source") or f"出典：見本の問題（{d['id']}）"
            q.region = d.get("region")
            s.flush()
            have = {c.scheme_key: c for c in q.categories}
            for k, cat in cats.items():
                if k in have:
                    # 担当者が直した分野は上書きしない。AI が付けた分野は、まとまりに書かれた分野でだけ上書きする
                    if have[k].method == "rule" or (have[k].method == "ai" and conf[k] >= 1.0):
                        have[k].category, have[k].method, have[k].confidence = cat, "rule", conf[k]
                else:
                    q.categories.append(QuestionCategory(scheme_key=k, category=cat, method="rule", confidence=conf[k]))
        ctx.audit(s, "question.import", "pack", added=added, updated=updated)
    return {"added": added, "updated": updated}


def list_questions(ctx: Context, exam: str = "", year: int | None = None, scheme_key: str = "new", category: str = "",
                   text: str = "", limit: int = 200, offset: int = 0, status: str = "") -> dict:
    """status: ""（出題の対象）・"issues"（取込で確かめが必要）・"inactive"（出題の対象外）・"unsure"（その体系の分野が不確か）。"""
    keys = [sc["key"] for sc in schemes(ctx)]
    with ctx.db.session() as s:
        if status == "issues":
            q = select(Question).where(Question.import_issue != "")
        elif status == "inactive":
            q = select(Question).where(Question.active.is_(False))
        elif status == "unsure":
            q = select(Question).where(Question.active.is_(True), Question.id.in_(_unsure_ids(scheme_key)))
        else:
            q = select(Question).where(Question.active.is_(True))
        if exam:
            q = q.where(Question.exam == exam)
        if year:
            q = q.where(Question.year == int(year))
        if category:
            q = q.join(QuestionCategory).where(QuestionCategory.scheme_key == scheme_key, QuestionCategory.category == category)
        if text:
            like = f"%{text}%"
            q = q.where(Question.text.like(like) | Question.source.like(like) | Question.id.like(like))
        total = s.scalar(select(func.count()).select_from(q.subquery()))
        rows = s.scalars(q.order_by(Question.year.desc(), Question.exam, Question.no, Question.id).limit(limit).offset(offset)).all()
        return {"total": total, "items": [_qdict(x, keys) for x in rows]}


def _unsure_ids(scheme_key: str | None = None):
    q = select(QuestionCategory.question_id).where(QuestionCategory.method != "manual",
                                                   func.coalesce(QuestionCategory.confidence, 0) < UNSURE)
    return q.where(QuestionCategory.scheme_key == scheme_key) if scheme_key else q


def get_question(ctx: Context, qid: str) -> dict:
    keys = [sc["key"] for sc in schemes(ctx)]
    with ctx.db.session() as s:
        q = s.get(Question, qid)
        if not q:
            raise UserError("問題が見つかりません")
        return _qdict(q, keys)


def set_answer(ctx: Context, qid: str, answer) -> dict:
    """正解の訂正（F-604）。点数は保存していないので、次に結果を開いたときに自動で採点し直される。"""
    with ctx.db.session() as s:
        q = s.get(Question, qid)
        if not q:
            raise UserError("問題が見つかりません")
        before, q.answer = q.answer, normalize_answer(answer)
        ctx.audit(s, "question.answer", qid, before=before, after=q.answer)
    return get_question(ctx, qid)


def set_category(ctx: Context, qid: str, scheme_key: str, category: str) -> dict:
    sc = scheme(ctx, scheme_key)
    if category not in sc["categories"]:
        raise UserError(f"{sc['name']}の分野ではありません: {category}")
    with ctx.db.session() as s:
        q = s.get(Question, qid)
        if not q:
            raise UserError("問題が見つかりません")
        row = next((c for c in q.categories if c.scheme_key == scheme_key), None)
        before = row.category if row else None
        if row:
            row.category, row.method, row.confidence = category, "manual", None
        else:
            q.categories.append(QuestionCategory(scheme_key=scheme_key, category=category, method="manual"))
        ctx.audit(s, "question.category", qid, scheme=scheme_key, before=before, after=category)
    return get_question(ctx, qid)


def stats(ctx: Context) -> dict:
    """問題の数（試験 × 年度 × 体系ごとの分野）と、最新の回。"""
    with ctx.db.session() as s:
        rows = s.execute(select(Question.exam, Question.year, QuestionCategory.scheme_key, QuestionCategory.category, func.count())
                         .join(QuestionCategory).where(Question.active.is_(True))
                         .group_by(Question.exam, Question.year, QuestionCategory.scheme_key, QuestionCategory.category)).all()
        latest = s.scalars(select(ExamSet).order_by(ExamSet.year.desc(), ExamSet.key.desc()).limit(3)).all()
        total = s.scalar(select(func.count()).select_from(Question).where(Question.active.is_(True)))
        issues = s.scalar(select(func.count()).select_from(Question).where(Question.import_issue != ""))
        inactive = s.scalar(select(func.count()).select_from(Question).where(Question.active.is_(False)))
        unsure = {sk: s.scalar(select(func.count()).select_from(Question).where(Question.active.is_(True), Question.id.in_(_unsure_ids(sk))))
                  for sk in s.scalars(select(CategoryScheme.key))}
    counts: dict = {}
    years: set[int] = set()
    for exam, year, sk, cat, n in rows:
        counts.setdefault(sk, {}).setdefault(exam, {}).setdefault(str(year), {})[cat] = n
        years.add(year)
    return {"total": total, "issues": issues, "inactive": inactive, "unsure": unsure, "years": sorted(years), "counts": counts,
            "latest": [{"key": e.key, "label": e.label, "imported_at": e.imported_at.isoformat(timespec="minutes")} for e in latest]}

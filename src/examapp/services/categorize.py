"""分野を外部 AI で付ける（要件 §2.4・F-601・F-603）。分類そのものは contentimport/aiclassify.py。

どの分野を AI に任せるか:
- 担当者が手で直した分野（method=manual）は、どんな場合も変えない。
- 規則で確かに決まる分野（解答例に書かれた分野 1.0・問番号の範囲 0.95）は、そのまま使う。
- それ以外（本文の語で推定した現行の分野、新制度の分野、中分類が空の問題）を AI に回す。
- 体系を足した・見直したとき（F-603）は、その体系を手で直したもの以外すべて付け直せる（redo）。
AI の答え: 確か → method=ai・信頼度 0.9。certain=false → 信頼度 0.6 で「分野が不確か」に出す。
中分類は、空のときだけ、決まった現行の分野と食い違わない場合に入れる。
送るのは問題文と出典だけ（IPA の公表文。受講者の情報は含まない）。
"""

from __future__ import annotations

import logging
import threading

from sqlalchemy import select

from .. import secondary
from ..contentimport import aiclassify
from ..db import Question, QuestionCategory
from .bank import schemes as all_schemes
from .context import Context, UserError
from .settings import get_all

log = logging.getLogger("examapp")

RULE_SURE = 0.95     # これ以上の規則の分野は AI に回さない
CERTAIN, UNSURE = 0.9, 0.6
CHUNK = 20
_lock = threading.Lock()


def classifier(ctx: Context):
    """設定で選んだ分類。使わない設定なら None。鍵がないなどで使えなければ SecondaryUnavailable。"""
    if ctx.classify_override is not None:   # テスト用
        return ctx.classify_override
    st = get_all(ctx)
    if st["classify_ai"] != "claude":
        return None
    return aiclassify.ClaudeClassifier(secondary.make_client(timeout=180.0), st["secondary_model"] or secondary.DEFAULT_MODEL)


def enabled(ctx: Context) -> bool:
    return ctx.classify_override is not None or get_all(ctx)["classify_ai"] != "off"


def _needs(q: Question, scheme_keys: list[str], only: str | None, redo: bool) -> list[str]:
    have = {c.scheme_key: c for c in q.categories}
    out = []
    for k in scheme_keys:
        if only and k != only:
            continue
        row = have.get(k)
        if row is not None and row.method == "manual":
            continue
        if redo or row is None or (row.method == "rule" and (row.confidence or 0) < RULE_SURE):
            out.append(k)
    return out


def pending(ctx: Context, set_key: str | None = None, scheme_key: str | None = None, redo: bool = False) -> list[tuple[str, list[str], bool]]:
    """AI に回す問題: (問題 ID, 付ける体系, 中分類も付けるか)。本文のない問題（図だけ・見本の PDF 問題）は回さない。"""
    keys = [sc["key"] for sc in all_schemes(ctx)]
    if scheme_key and scheme_key not in keys:
        raise UserError(f"分野の体系 {scheme_key} がありません")
    out = []
    with ctx.db.session() as s:
        q = select(Question).where(Question.active.is_(True), Question.text.is_not(None), Question.text != "")
        if set_key:
            q = q.where(Question.set_key == set_key)
        for x in s.scalars(q.order_by(Question.id)):
            need = _needs(x, keys, scheme_key, redo)
            # 中分類だけが空の問題は、まだ AI に回していないときだけ（AI の中分類が分野と食い違って入らなかった問題を繰り返さない）
            minor = not x.subcategory and not scheme_key and not any(c.method == "ai" for c in x.categories)
            if need or minor:
                out.append((x.id, need, minor))
    return out


def status(ctx: Context) -> dict:
    st = get_all(ctx)
    return {"mode": st["classify_ai"], "enabled": enabled(ctx), "pending": len(pending(ctx)) if enabled(ctx) else None}


def run(ctx: Context, set_key: str | None = None, scheme_key: str | None = None, redo: bool = False, progress=None) -> dict:
    """AI で分野を付ける。戻り値: {n, changed, unsure, failed, error}。途中で失敗しても、それまでの分は残す。"""
    if not _lock.acquire(blocking=False):
        raise UserError("分野の分類を実行中です。終わってからやり直してください")
    try:
        return _run(ctx, set_key, scheme_key, redo, progress)
    finally:
        _lock.release()


def _run(ctx, set_key, scheme_key, redo, progress) -> dict:
    out = {"n": 0, "changed": 0, "unsure": 0, "failed": 0, "error": ""}
    todo = pending(ctx, set_key, scheme_key, redo)
    if not todo:
        return out
    try:
        clf = classifier(ctx)
    except secondary.SecondaryUnavailable as e:
        return {**out, "error": str(e)}
    if clf is None:
        raise UserError("分野の分類に外部 AI を使う設定になっていません（設定の画面で選んでください）")
    scs = all_schemes(ctx)
    plan = {qid: (need, minor) for qid, need, minor in todo}
    with ctx.db.session() as s:
        items = {x.id: aiclassify.Item(x.id, x.exam, x.source, x.text or "") for x in s.scalars(select(Question).where(Question.id.in_(plan)))}
    ids = sorted(items)
    for i in range(0, len(ids), CHUNK):
        part = [items[k] for k in ids[i:i + CHUNK]]
        if progress:
            progress(i, len(ids))
        try:
            got = clf.classify(part, scs)
        except secondary.SecondaryUnavailable as e:
            out["error"] = str(e)
            break
        except Exception as e:  # noqa: BLE001  分類の不具合で、それまでの分を失わない
            log.exception("分野の分類に失敗")
            out["error"] = f"分野の分類に失敗しました（{type(e).__name__}）"
            break
        out["failed"] += len(part) - len(got)
        with ctx.db.session() as s:
            for qid, r in got.items():
                q = s.get(Question, qid)
                need, minor = plan[qid]
                have = {c.scheme_key: c for c in q.categories}
                conf = CERTAIN if r.certain else UNSURE
                for k in need:
                    row = have.get(k)
                    if row is not None and row.method == "manual":   # 実行中に担当者が直した
                        continue
                    if row is None:
                        q.categories.append(QuestionCategory(scheme_key=k, category=r.categories[k], method="ai", confidence=conf))
                        out["changed"] += 1
                    else:
                        out["changed"] += row.category != r.categories[k]
                        row.category, row.method, row.confidence = r.categories[k], "ai", conf
                cur = q.category("cur")
                if minor and not q.subcategory and r.minor and aiclassify.MINOR_OF[r.minor] == cur:
                    q.subcategory = r.minor
                out["n"] += 1
                out["unsure"] += not r.certain
    if progress:
        progress(len(ids), len(ids))
    with ctx.db.session() as s:
        ctx.audit(s, "question.classify", set_key or "all", scheme=scheme_key, redo=redo, engine=getattr(clf, "name", ""),
                  **{k: out[k] for k in ("n", "changed", "unsure", "failed")}, error=out["error"])
    return out

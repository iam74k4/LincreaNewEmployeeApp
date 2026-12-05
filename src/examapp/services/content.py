"""IPA の過去問の取込と年次更新（要件 §2.4・§2.5、F-600・F-602・F-606〜F-611）。

流れ: 回を見つける（IPA のページか、手元の PDF のファイル名）→ 仮置き（staging）→ 読み取って内容を確かめる（preview）
→ 取り込む（import_staged）。取り込み済みの回をもう一度取り込むときは、差（正解・問題数）を示し、確認してから反映する。

取り込んだ PDF は files/ipa/<回>/ に保存する（冊子はここから問題をベクターのまま切り出す）。
"""

from __future__ import annotations

import base64
import io
import json
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select

from ..contentimport import answers as ans_mod
from ..contentimport import catalog, classify, dedupe, render
from ..contentimport import questions as q_mod
from ..contentimport.pdftext import NoTextError
from ..db import ExamSet, Question, QuestionCategory
from . import bank, settings
from .context import Context, UserError

DATA = Path(__file__).resolve().parent.parent / "data"
ALLOWED_HOSTS = ("ipa.go.jp",)   # ダウンロードは IPA のサイトからだけ


def sources(ctx: Context) -> dict:
    """取り込み元の一覧。データフォルダに ipa_sources.json を置くと、そちらを使う（アプリを更新せずに差し替え。F-609）。"""
    for p in (ctx.paths.home / "ipa_sources.json", DATA / "ipa_sources.json"):
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return {"sources": []}


def _staging(ctx: Context, key: str) -> Path:
    return ctx.paths.dir("ipa", "_staging", key)


def _kind(ref: catalog.PdfRef) -> str:
    return ref.exam + (f"_{ref.part}" if ref.part else "")


def _ref(key: str) -> catalog.PdfRef:
    ref = catalog.ref_for_file(f"{key}_qs.pdf")
    if not ref:
        raise UserError(f"回を判別できません: {key}")
    return ref


# --- 回を見つける ---------------------------------------------------------------

def imported_keys(ctx: Context) -> set[str]:
    with ctx.db.session() as s:
        return set(s.scalars(select(ExamSet.key)))


def check_updates(ctx: Context, get=None) -> dict:
    """IPA のページを見て、まだ取り込んでいない回を返す（F-606）。通信の失敗は回ごとの注記にする。"""
    found = catalog.check_sources(sources(ctx)["sources"], imported_keys(ctx), get=get)
    settings.update(ctx, {"last_update_check": datetime.now().isoformat(timespec="minutes")})
    out = []
    for s in found:
        if s.key.startswith("!"):
            out.append({"key": "", "label": s.label, "ready": False, "notes": s.notes})
        else:
            out.append({"key": s.key, "label": s.label, "qs": s.qs, "ans": s.ans, "ready": s.complete, "notes": s.notes})
    return {"sets": out, "checked_at": settings.get(ctx, "last_update_check")}


def update_hint(ctx: Context, today: date | None = None) -> str:
    """公開の時期を過ぎても今年の確認をしていなければ、更新を勧める文（F-610）。"""
    today = today or date.today()
    months = {m for ms in sources(ctx).get("publish_months", {}).values() for m in ms}
    if not months or today.month < min(months):
        return ""
    last = settings.get(ctx, "last_update_check")
    if last and last[:4] == str(today.year) and int(last[5:7]) >= min(months):
        return ""
    return "新しい過去問が IPA から公開されている可能性があります。「過去問を更新」で確認してください。"


def download(ctx: Context, key: str, qs_url: str, ans_url: str, fetch=None) -> dict:
    """IPA のサイトから 1 回分の PDF を仮置きにダウンロードして、内容を確かめる。"""
    for u in (qs_url, ans_url):
        host = urlparse(u or "").hostname or ""
        if urlparse(u or "").scheme != "https" or not any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS):
            raise UserError(f"IPA のサイトの PDF ではありません: {u}")
    _ref(key)
    fetch = fetch or catalog.download
    d = _staging(ctx, key)
    fetch(qs_url, d / "qs.pdf")
    fetch(ans_url, d / "ans.pdf")
    return preview(ctx, key)


def stage_files(ctx: Context, files: list[tuple[str, bytes]]) -> dict:
    """手元の PDF（IPA の公開ファイル名のまま）を仮置きにする（F-607）。問題冊子と解答例の組で回ごとにまとめる。"""
    keys, errors = [], []
    for name, data in files:
        ref = catalog.ref_for_file(Path(name).name)
        if not ref:
            errors.append(f"{name}: ファイル名から回を判別できません（IPA の公開ファイル名のまま置いてください。例 2025r07_ip_qs.pdf・2025r07_ip_ans.pdf）")
            continue
        if not data.startswith(b"%PDF"):
            errors.append(f"{name}: PDF ではありません")
            continue
        (_staging(ctx, ref.key) / f"{ref.kind}.pdf").write_bytes(data)
        if ref.key not in keys:
            keys.append(ref.key)
    out = []
    for k in keys:
        d = _staging(ctx, k)
        if not (d / "qs.pdf").exists() or not (d / "ans.pdf").exists():
            miss = "解答例" if (d / "qs.pdf").exists() else "問題冊子"
            out.append({"key": k, "label": catalog.label(_ref(k)), "ready": False, "error": f"{miss}の PDF がありません。問題冊子と解答例を一緒に選んでください"})
            continue
        try:
            out.append(preview(ctx, k))
        except UserError as e:
            out.append({"key": k, "label": catalog.label(_ref(k)), "ready": False, "error": str(e)})
    return {"sets": out, "errors": errors}


# --- 読み取り ---------------------------------------------------------------------

@dataclass
class Parsed:
    key: str
    label: str
    exam: str
    year: int
    records: list[dict]
    warnings: list[str]
    columns: int


def _parse(ctx: Context, key: str, folder: Path) -> Parsed:
    ref = _ref(key)
    label = catalog.label(ref)
    try:
        split = q_mod.split(folder / "qs.pdf")
    except NoTextError as e:
        raise UserError(f"問題冊子: {e}") from e
    except ValueError as e:
        raise UserError(f"問題冊子: {e}") from e
    except Exception as e:  # noqa: BLE001  壊れた PDF など
        raise UserError(f"問題冊子を読めません（{type(e).__name__}）") from e
    try:
        rows = ans_mod.parse(folder / "ans.pdf")
    except NoTextError as e:
        raise UserError(f"解答例: {e}") from e
    except ValueError as e:
        raise UserError(f"解答例: {e}") from e
    except Exception as e:  # noqa: BLE001
        raise UserError(f"解答例を読めません（{type(e).__name__}）") from e
    exam = catalog.APP_EXAM[ref.exam]
    total = len(split.questions)
    warnings = list(split.warnings)
    missing = sorted(set(rows) - {q.no for q in split.questions})
    if missing:
        warnings.append("解答例にあるが冊子で見つからない問題: " + "・".join(f"問{n}" for n in missing[:20]))
    records = []
    for q in split.questions:
        row = rows.get(q.no)
        issues = list(q.issues)
        if not row:
            issues.insert(0, "解答例に正解が見つかりません")
        cur, cur_conf = classify.current(_kind(ref), exam, q.no, total, row.field if row else "", q.text)
        minor = row.minor if row else ""
        new, new_conf = classify.new(cur, minor, q.text)
        records.append({
            "id": f"{key}-{q.no:03d}", "no": q.no, "exam": exam, "year": ref.year, "set_key": key,
            "source": catalog.source_text(label, q.no), "answer": row.answer if row else None,
            "region": q.region(), "text": q.text, "subcategory": minor,
            "categories": {"cur": (cur, cur_conf), "new": (new, new_conf)},
            "issue": "・".join(issues), "active": bool(row) and bool(q.parts),
        })
    return Parsed(key, label, exam, ref.year, records, warnings, split.columns)


def preview(ctx: Context, key: str) -> dict:
    """仮置きの PDF を読み取った結果。取り込み済みの回なら、前回との差も示す（F-608）。"""
    p = _parse(ctx, key, _staging(ctx, key))
    diff = _diff(ctx, p)
    return {"key": key, "label": p.label, "exam": p.exam, "year": p.year, "ready": True, "n": len(p.records),
            "inactive": sum(not r["active"] for r in p.records), "issues": sum(bool(r["issue"]) for r in p.records),
            "warnings": p.warnings, "columns": p.columns, "existing": diff is not None, "diff": diff,
            "needs_confirm": bool(diff and (diff["answers"] or diff["added"] or diff["removed"]))}


def _diff(ctx: Context, p: Parsed) -> dict | None:
    with ctx.db.session() as s:
        if not s.get(ExamSet, p.key):
            return None
        old = {q.no: q for q in s.scalars(select(Question).where(Question.set_key == p.key))}
        new = {r["no"]: r for r in p.records}
        changed = [{"no": n, "before": bank.answer_label(old[n].answer), "after": bank.answer_label(new[n]["answer"])}
                   for n in sorted(set(old) & set(new)) if new[n]["answer"] and old[n].answer != new[n]["answer"]]
        return {"answers": changed, "added": sorted(set(new) - set(old)), "removed": sorted(set(old) - set(new))}


# --- 取り込み ---------------------------------------------------------------------

def import_staged(ctx: Context, key: str, confirm: bool = False) -> dict:
    """仮置きの回を取り込む。取り込み済みの回で差があるときは confirm=True が必要（F-608）。"""
    folder = _staging(ctx, key)
    if not (folder / "qs.pdf").exists() or not (folder / "ans.pdf").exists():
        raise UserError("取り込む PDF がありません。もう一度選んでください")
    p = _parse(ctx, key, folder)
    diff = _diff(ctx, p)
    if diff and (diff["answers"] or diff["added"] or diff["removed"]) and not confirm:
        return {**preview(ctx, key), "imported": False}
    dest = ctx.paths.dir("ipa", key)
    for k in ("qs", "ans"):
        shutil.copy2(folder / f"{k}.pdf", dest / f"{key}_{k}.pdf")
    with ctx.db.session() as s:
        es = s.get(ExamSet, key)
        if es is None:
            es = ExamSet(key=key)
            s.add(es)
            es.import_version = 1
        else:
            es.import_version += 1
        es.label, es.exam, es.year = p.label, p.exam, p.year
        es.qs_path, es.ans_path = ctx.paths.rel(dest / f"{key}_qs.pdf"), ctx.paths.rel(dest / f"{key}_ans.pdf")
        es.imported_at, es.note = datetime.now(), "・".join(p.warnings)[:500]
        s.flush()
        seen = set()
        for r in p.records:
            q = s.get(Question, r["id"])
            if q is None:
                q = Question(id=r["id"], group_id=r["id"])
                s.add(q)
            elif r["answer"] and q.answer != r["answer"]:
                ctx.audit(s, "question.answer", q.id, before=q.answer, after=r["answer"], by="import")
            q.exam, q.year, q.set_key, q.no, q.source = r["exam"], r["year"], key, r["no"], r["source"]
            q.answer = r["answer"] or q.answer or "ALL"
            q.region, q.text, q.choices, q.subcategory = r["region"], r["text"], None, r["subcategory"]
            q.import_issue, q.active = r["issue"][:300], r["active"]
            s.flush()
            have = {c.scheme_key: c for c in q.categories}
            for sk, (cat, conf) in r["categories"].items():
                row = have.get(sk)
                if row is None:
                    q.categories.append(QuestionCategory(scheme_key=sk, category=cat, method="rule", confidence=conf))
                # 担当者が直した分野は上書きしない。AI が付けた分野は、規則で確かに決まる場合（解答例・問番号の範囲）だけ上書きする
                elif row.method == "rule" or (row.method == "ai" and conf >= 0.95):
                    row.category, row.method, row.confidence = cat, "rule", conf
            seen.add(q.id)
        for q in s.scalars(select(Question).where(Question.set_key == key)):
            if q.id not in seen:
                q.active, q.import_issue = False, "もう一度取り込んだ冊子に見つかりません"
        ctx.audit(s, "content.import", key, n=len(p.records), version=es.import_version, diff=diff)
    shutil.rmtree(folder, ignore_errors=True)
    regroup(ctx)
    with ctx.db.session() as s:
        qs = s.scalars(select(Question).where(Question.set_key == key)).all()
        dup = sum(q.group_id != q.id for q in qs)
    return {"key": key, "label": p.label, "imported": True, "n": len(p.records), "inactive": sum(not r["active"] for r in p.records),
            "issues": sum(bool(r["issue"]) for r in p.records), "duplicates": dup, "warnings": p.warnings, "diff": diff}


def regroup(ctx: Context) -> int:
    """全問題の同一問題グループを作り直す（F-602）。変わった数を返す。"""
    with ctx.db.session() as s:
        qs = s.scalars(select(Question).order_by(Question.year, Question.id)).all()
        g = dedupe.groups([(q.id, q.text or "") for q in qs], order=[q.id for q in qs])
        changed = 0
        for q in qs:
            new = g[q.id] if (q.text and q.set_key) else q.group_id
            if q.set_key and q.group_id != new:
                q.group_id = new
                changed += 1
    return changed


# --- 一覧・確認 --------------------------------------------------------------------

def exam_sets(ctx: Context) -> list[dict]:
    with ctx.db.session() as s:
        out = []
        for e in s.scalars(select(ExamSet).order_by(ExamSet.year.desc(), ExamSet.key.desc())):
            qs = s.scalars(select(Question).where(Question.set_key == e.key)).all()
            out.append({"key": e.key, "label": e.label, "exam": e.exam, "year": e.year, "n": len(qs),
                        "active": sum(q.active for q in qs), "issues": sum(bool(q.import_issue) for q in qs),
                        "duplicates": sum(q.group_id != q.id for q in qs), "version": e.import_version,
                        "imported_at": e.imported_at.isoformat(timespec="minutes"), "note": e.note})
        return out


def question_image(ctx: Context, qid: str, dpi: int = 110) -> str:
    """切り出した範囲の画像（画面での確認用、data URL）。中問の文章があれば上に付ける。"""
    with ctx.db.session() as s:
        q = s.get(Question, qid)
        if not q or not q.region or not q.exam_set or not q.exam_set.qs_path:
            raise UserError("切り出した画像がありません")
        parts = (q.region.get("intro") or {}).get("pages", []) + q.region.get("pages", [])
        pdf = ctx.paths.abs(q.exam_set.qs_path)
    img = render.region_image(pdf, parts, dpi=dpi)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def set_active(ctx: Context, qid: str, active: bool) -> dict:
    """出題の対象にする・外す（取込で確かめが必要になった問題を、確かめた後に戻すなど）。"""
    with ctx.db.session() as s:
        q = s.get(Question, qid)
        if not q:
            raise UserError("問題が見つかりません")
        if active and not q.answer:
            raise UserError("正解がない問題は出題できません")
        q.active = bool(active)
        if active:
            q.import_issue = ""
        ctx.audit(s, "question.active", qid, active=bool(active))
    return bank.get_question(ctx, qid)

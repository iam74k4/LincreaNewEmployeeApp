"""テスト回（要件 F-201〜F-217）。出題の計画、作成（問題の選択・予約・冊子と解答用紙）、一覧。"""

from __future__ import annotations


import secrets
from datetime import date as Date
from pathlib import Path

from sqlalchemy import func, select

from examcore.allocation import plan as alloc_plan
from examcore.selection import Candidate, remaining, select as select_questions

from .. import booklet, sheets
from ..db import Question, ScanPage, SessionQuestion, SessionTarget, Sheet, TestSession, Trainee
from .bank import scheme as get_scheme
from .context import Context, UserError

SCOPE_NAME = {"mix": "IT パスポート・基本情報 混合テスト", "IP": "IT パスポート テスト", "FE": "基本情報 テスト"}
EXAM_ORDER = {"IP": 0, "FE": 1}
N_CHOICES = (20, 50, 100)


def _targets(s, ids: list[str] | None) -> list[Trainee]:
    q = select(Trainee).order_by(Trainee.employee_no)
    rows = s.scalars(q.where(Trainee.id.in_(ids)) if ids else q.where(Trainee.active.is_(True))).all()
    return rows


def _excluded_groups(s, trainee_ids: list[str]) -> set[str]:
    """対象者のだれかに出題済み・予約済み（作成済みのテスト回）の問題のグループ。"""
    if not trainee_ids:
        return set()
    sids = select(SessionTarget.session_id).where(SessionTarget.trainee_id.in_(trainee_ids))
    q = (select(Question.group_id).join(SessionQuestion, SessionQuestion.question_id == Question.id)
         .join(TestSession, TestSession.id == SessionQuestion.session_id)
         .where(SessionQuestion.session_id.in_(sids), TestSession.cancelled.is_(False)))
    return set(s.scalars(q))


def _pool(s, scheme_key: str) -> list[Candidate]:
    out = []
    for q in s.scalars(select(Question).where(Question.active.is_(True))):
        cat = q.category(scheme_key)
        if cat:
            out.append(Candidate(q.id, q.exam, q.year, cat, q.group_id))
    return out


def _weights(sc: dict, form: dict) -> dict:
    custom = form.get("weights")
    return {e: (custom if custom else sc["weights"][e]) for e in ("IP", "FE")}


def _check(form: dict) -> dict:
    f = {"scope": "mix", "ratio": "6:4", "years": None, "n": 50, "scheme": "new", **form}
    if f["scope"] not in SCOPE_NAME:
        raise UserError("出題範囲を選んでください")
    if int(f["n"]) <= 0 or int(f["n"]) > 100:
        raise UserError("問題数は 1〜100 です")
    if f["scope"] == "FE" and int(f["n"]) > 60:
        raise UserError("基本情報のみは 60 問までです（科目A の本番と同じ）")
    if f["years"] is not None and not f["years"]:
        raise UserError("年度を選んでください")
    if f.get("weights") and sum(f["weights"].values()) != 100:
        raise UserError("分野の比率は合計 100 にしてください")
    f["n"] = int(f["n"])
    return f


def plan(ctx: Context, form: dict) -> dict:
    """出題の計画（試験 × 分野の問題数と、選べる問題の残り）。画面で条件を変えるたびに呼ぶ。"""
    f = _check(form)
    sc = get_scheme(ctx, f["scheme"])
    counts = alloc_plan(f["n"], f["scope"], f["ratio"], _weights(sc, f))
    with ctx.db.session() as s:
        targets = _targets(s, f.get("targets"))
        left = remaining(_pool(s, f["scheme"]), f["years"], _excluded_groups(s, [t.id for t in targets]))
    rows, can = [], 0
    for exam, per in counts.items():
        cats = {c: {"n": per.get(c, 0), "avail": left.get((exam, c), 0)} for c in sc["categories"]}
        can += sum(min(v["n"], v["avail"]) for v in cats.values())
        rows.append({"exam": exam, "n": sum(per.values()), "cats": cats})
    return {"rows": rows, "n": f["n"], "can": can, "short": can < f["n"], "targets": len(targets), "categories": sc["categories"]}


def create(ctx: Context, form: dict) -> dict:
    """テスト回を作る。足りない分野があるときは allow_short が真のときだけ、選べた数で作る。"""
    f = _check(form)
    sc = get_scheme(ctx, f["scheme"])
    counts = alloc_plan(f["n"], f["scope"], f["ratio"], _weights(sc, f))
    seed = int(f.get("seed") or secrets.randbits(31))
    with ctx.db.session() as s:
        targets = _targets(s, f.get("targets"))
        if not targets:
            raise UserError("対象者がいません（名簿で有効な受講者を登録してください）")
        pool = _pool(s, f["scheme"])
        res = select_questions(pool, counts, f["years"], _excluded_groups(s, [t.id for t in targets]), seed)
        if res.shortage and not f.get("allow_short"):
            raise UserError(f"選べる問題が {res.shortage} 問足りません")
        if not res.picked:
            raise UserError("選べる問題がありません")
        cat_index = {c: i for i, c in enumerate(sc["categories"])}
        picked = sorted(res.picked, key=lambda c: (EXAM_ORDER.get(c.exam, 9), cat_index.get(c.category, 9), c.year, c.qid))
        seq = (s.scalar(select(func.max(TestSession.seq))) or 0) + 1
        sid = f"TS-{seq:04d}"
        title = (f.get("title") or "").strip() or f"{SCOPE_NAME[f['scope']]} 第{seq}回"
        ts = TestSession(id=sid, seq=seq, title=title, date=f.get("date") or Date.today().isoformat(), scope=f["scope"],
                         ratio=f["ratio"], years=f["years"], n=len(picked), scheme=f["scheme"], time_limit=int(f.get("time_limit") or 0),
                         layout_version=sheets.LAYOUT_VERSION, seed=seed)
        ts.questions = [SessionQuestion(no=i, question_id=c.qid) for i, c in enumerate(picked, 1)]
        ts.targets = [SessionTarget(trainee_id=t.id) for t in targets]
        s.add(ts)
        ctx.audit(s, "session.create", sid, n=len(picked), shortage=res.shortage, seed=seed)
    docs = build_documents(ctx, sid)
    return {**session_info(ctx, sid), "shortage": res.shortage, "documents": docs}


def _booklet_questions(ctx: Context, ts: TestSession) -> list[booklet.BookletQuestion]:
    out = []
    for sq in ts.questions:
        q = sq.question
        pdf, pages, label, intro = None, [], None, None
        if q.region and q.exam_set and q.exam_set.qs_path:
            pdf, pages = ctx.paths.abs(q.exam_set.qs_path), q.region.get("pages", [])
            label, intro = q.region.get("label") or None, q.region.get("intro") or None
            if intro:
                intro = {**intro, "id": f"{q.set_key}:{intro['id']}"}
        out.append(booklet.BookletQuestion(sq.no, q.exam, q.source, q.text, q.choices, pdf, pages, q.modified_note, label, intro))
    return out


def doc_dir(ctx: Context, sid: str) -> Path:
    return ctx.paths.dir("documents", sid)


def build_documents(ctx: Context, sid: str) -> dict:
    """問題冊子と解答用紙（対象者全員分）を作る。"""
    with ctx.db.session() as s:
        ts = s.get(TestSession, sid)
        info = {"id": ts.id, "title": ts.title, "date": ts.date}
        qs = _booklet_questions(ctx, ts)
        trainees = [{"id": t.id, "name": t.name, "employee_no": t.employee_no} for t in _targets(s, [x.trainee_id for x in ts.targets])]
        n, limit = ts.n, ts.time_limit
    d = doc_dir(ctx, sid)
    booklet.build(d / "booklet.pdf", booklet.BookletInfo(sid, info["title"], info["date"], limit), qs)
    sheets.build_sheets(d / "sheets.pdf", info, trainees, n)
    return {"booklet": ctx.paths.rel(d / "booklet.pdf"), "sheets": ctx.paths.rel(d / "sheets.pdf")}


def sheet_for(ctx: Context, sid: str, trainee_id: str) -> str:
    """1 人分の解答用紙を作り直す（未回収・汚損のとき）。"""
    with ctx.db.session() as s:
        ts = s.get(TestSession, sid)
        t = s.get(Trainee, trainee_id)
        if not ts or not t or trainee_id not in {x.trainee_id for x in ts.targets}:
            raise UserError("このテスト回の対象者ではありません")
        info = {"id": ts.id, "title": ts.title, "date": ts.date}
        p = doc_dir(ctx, sid) / f"sheet-{trainee_id}.pdf"
        sheets.build_sheets(p, info, [{"id": t.id, "name": t.name, "employee_no": t.employee_no}], ts.n)
    return ctx.paths.rel(p)


def layout_for(ctx: Context, s, sheet_id: str) -> dict | None:
    """用紙ID → レイアウト（テスト回の対象者のものだけ）。"""
    for ts in s.scalars(select(TestSession).where(TestSession.cancelled.is_(False))):
        if sheet_id.startswith(ts.id + "-"):
            tid = sheet_id[len(ts.id) + 1:]
            if tid in {x.trainee_id for x in ts.targets}:
                return sheets.layout(ts.id, tid, ts.n)
    return None


def session_info(ctx: Context, sid: str) -> dict:
    with ctx.db.session() as s:
        ts = s.get(TestSession, sid)
        if not ts:
            raise UserError("テスト回が見つかりません")
        scanned = s.scalar(select(func.count()).select_from(Sheet).where(Sheet.session_id == sid))
        exams: dict[str, int] = {}
        for sq in ts.questions:
            exams[sq.question.exam] = exams.get(sq.question.exam, 0) + 1
        d = doc_dir(ctx, sid)
        return {"id": ts.id, "seq": ts.seq, "label": f"第{ts.seq}回", "title": ts.title, "date": ts.date, "scope": ts.scope,
                "ratio": ts.ratio, "years": ts.years, "n": ts.n, "scheme": ts.scheme, "time_limit": ts.time_limit,
                "targets": len(ts.targets), "scanned": scanned, "exams": exams, "cancelled": ts.cancelled,
                "documents": {k: ctx.paths.rel(d / f"{k}.pdf") for k in ("booklet", "sheets") if (d / f"{k}.pdf").exists()},
                "status": "未取込" if scanned == 0 else ("採点済み" if scanned >= len(ts.targets) else "一部取込")}


def list_sessions(ctx: Context) -> list[dict]:
    with ctx.db.session() as s:
        ids = s.scalars(select(TestSession.id).where(TestSession.cancelled.is_(False)).order_by(TestSession.seq.desc())).all()
    return [session_info(ctx, i) for i in ids]


def cancel(ctx: Context, sid: str) -> dict:
    """作成を取り消す（まだ取り込んでいない回だけ）。予約が外れ、問題がまた選べるようになる。"""
    with ctx.db.session() as s:
        ts = s.get(TestSession, sid)
        if not ts:
            raise UserError("テスト回が見つかりません")
        if s.scalar(select(func.count()).select_from(Sheet).where(Sheet.session_id == sid)):
            raise UserError("答案を取り込んだテスト回は取り消せません")
        ts.cancelled = True
        ctx.audit(s, "session.cancel", sid)
    return {"ok": True}


def unresolved_pages(ctx: Context) -> int:
    with ctx.db.session() as s:
        return s.scalar(select(func.count()).select_from(ScanPage).where(ScanPage.status != "ok", ScanPage.resolved.is_(False)))



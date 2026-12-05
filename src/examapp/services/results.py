"""結果（要件 F-320〜F-322・F-401〜F-404・F-501〜F-516）。

点数は保存しない。読取（採用したページの最新）に担当者の修正を重ね、examcore で毎回採点する。
正解の訂正・分野の付け直し・体系の切り替えは、次に開いたときにそのまま反映される。
"""

from __future__ import annotations

import base64
from pathlib import Path

from sqlalchemy import select

from examcore import analytics
from examcore.answers import normalize
from examcore.grading import ALL, Graded, Question as CoreQ, grade, key

from .. import reports, sheets
from ..db import Correction, Reading, Sheet, TestSession, Trainee
from ..recognize import LOW_CONFIDENCE
from .bank import answer_label, scheme as get_scheme
from .context import Context, UserError
from .settings import get as setting


def _core_questions(ts: TestSession, scheme_key: str) -> list[CoreQ]:
    out = []
    for sq in ts.questions:
        q = sq.question
        corr = ALL if q.answer == "ALL" else key(*q.answer.split(","))
        out.append(CoreQ(sq.no, q.exam, corr, {scheme_key: q.category(scheme_key) or "（未分類）"}))
    return out


def _cells(s, sh: Sheet) -> dict[int, dict]:
    """問番号 → {value, confidence, kind, read, corrected}。読取に修正を重ねたもの。"""
    cells: dict[int, dict] = {}
    if sh.scan_page_id is not None:
        for r in s.scalars(select(Reading).where(Reading.sheet_id == sh.id, Reading.scan_page_id == sh.scan_page_id).order_by(Reading.id)):
            prev = cells.get(r.question_no)
            cells[r.question_no] = {"value": r.value, "confidence": r.confidence, "kind": r.kind, "read": r.value, "corrected": False,
                                    "stage": r.stage, "agreed": r.agreed, "second": r.second,
                                    "first": prev["read"] if prev and r.stage == 2 else None}
    for c in s.scalars(select(Correction).where(Correction.sheet_id == sh.id).order_by(Correction.id)):
        cell = cells.setdefault(c.question_no, {"value": "", "confidence": 0.0, "kind": "unread", "read": "", "corrected": False})
        cell["value"], cell["corrected"] = c.after, True
    return cells


def needs_check(cell: dict) -> bool:
    """担当者が確かめる欄。二次判定が一次判定と同じ読みで確定した欄は、確信度にかかわらず確かめなくてよい。"""
    if cell["corrected"]:
        return False
    if cell.get("stage") == 2:
        return not cell.get("agreed")
    return cell["kind"] in ("multiple", "other", "unread") or cell["confidence"] < LOW_CONFIDENCE


def _grade_sheet(s, ts: TestSession, sh: Sheet, scheme_key: str, cats: list[str], accept_kana: bool) -> tuple[Graded, dict]:
    cells = _cells(s, sh)
    g = grade(_core_questions(ts, scheme_key), {q: c["value"] for q, c in cells.items()}, scheme_key, cats, accept_kana)
    return g, cells


def _tally(g: Graded, cats: list[str]) -> dict:
    return {"score": g.score, "n": g.n, "rate": g.rate,
            "by_category": {c: {"c": g.by_category[c].correct, "t": g.by_category[c].total} for c in cats},
            "by_exam": {e: {"c": t.correct, "t": t.total} for e, t in g.by_exam.items()}}


def _session(s, sid: str) -> TestSession:
    ts = s.get(TestSession, sid)
    if not ts:
        raise UserError("テスト回が見つかりません")
    return ts


def session_results(ctx: Context, sid: str, scheme_key: str) -> dict:
    sc = get_scheme(ctx, scheme_key)
    cats, kana = sc["categories"], setting(ctx, "accept_kana")
    with ctx.db.session() as s:
        ts = _session(s, sid)
        sheets_by_t = {x.trainee_id: x for x in s.scalars(select(Sheet).where(Sheet.session_id == sid, Sheet.scan_page_id.is_not(None)))}
        people, absent, graded = [], [], []
        for t in sorted((s.get(Trainee, x.trainee_id) for x in ts.targets), key=lambda t: t.employee_no):
            sh = sheets_by_t.get(t.id)
            if not sh:
                absent.append({"id": t.id, "name": t.name, "employee_no": t.employee_no})
                continue
            g, cells = _grade_sheet(s, ts, sh, scheme_key, cats, kana)
            graded.append(g)
            people.append({"trainee": {"id": t.id, "name": t.name, "employee_no": t.employee_no}, "sheet_id": sh.id,
                           **_tally(g, cats), "flagged": analytics.flagged(g), "check": sum(needs_check(c) for c in cells.values()),
                           "corrected": sum(c["corrected"] for c in cells.values())})
        avg = analytics.cohort(graded)
        return {"session": {"id": ts.id, "label": f"第{ts.seq}回", "title": ts.title, "date": ts.date, "n": ts.n, "scope": ts.scope},
                "scheme": scheme_key, "categories": cats, "people": people, "absent": absent, "average": avg,
                "weakest": analytics.weakest(avg) if avg else None}


def sheet_detail(ctx: Context, sheet_id: str, scheme_key: str) -> dict:
    sc = get_scheme(ctx, scheme_key)
    cats, kana = sc["categories"], setting(ctx, "accept_kana")
    with ctx.db.session() as s:
        sh = s.get(Sheet, sheet_id)
        if not sh:
            raise UserError("答案が見つかりません")
        ts = _session(s, sh.session_id)
        t = s.get(Trainee, sh.trainee_id)
        g, cells = _grade_sheet(s, ts, sh, scheme_key, cats, kana)
        qmap = {sq.no: sq.question for sq in ts.questions}
        answers = []
        for row in g.rows:
            q, c = qmap[row["q"]], cells.get(row["q"], {"read": "", "confidence": 0.0, "kind": "unread", "corrected": False, "value": ""})
            answers.append({"q": row["q"], "value": row["value"], "read": c["read"], "confidence": c["confidence"], "kind": c["kind"],
                            "corrected": c["corrected"], "check": needs_check(c), "correct": row["correct"],
                            "stage": c.get("stage", 1), "agreed": c.get("agreed"), "second": c.get("second"), "first": c.get("first"),
                            "answer": answer_label(q.answer), "category": row["category"], "exam": q.exam, "source": q.source,
                            "question_id": q.id, "text": q.text})
        log = [{"q": c.question_no, "before": c.before, "after": c.after, "at": c.created_at.isoformat(timespec="seconds")}
               for c in s.scalars(select(Correction).where(Correction.sheet_id == sheet_id).order_by(Correction.id.desc()))]
        lay = sheets.layout(ts.id, t.id, ts.n)
        order = [x.trainee_id for x in sorted(s.scalars(select(Sheet).where(Sheet.session_id == ts.id, Sheet.scan_page_id.is_not(None))),
                                              key=lambda x: s.get(Trainee, x.trainee_id).employee_no)]
        i = order.index(t.id)
        return {"sheet_id": sh.id, "session": {"id": ts.id, "label": f"第{ts.seq}回", "title": ts.title},
                "trainee": {"id": t.id, "name": t.name, "employee_no": t.employee_no}, "categories": cats,
                **_tally(g, cats), "answers": answers, "log": log, "image": _data_url(ctx, sh.image_path),
                "boxes": lay["answer_boxes"], "page": lay["page"],
                "prev": sheets.sheet_id(ts.id, order[i - 1]) if i > 0 else None,
                "next": sheets.sheet_id(ts.id, order[i + 1]) if i + 1 < len(order) else None}


def _data_url(ctx: Context, rel: str | None) -> str | None:
    if not rel:
        return None
    p = ctx.paths.abs(rel)
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode() if p.exists() else None


def correct(ctx: Context, sheet_id: str, q: int, value: str) -> dict:
    """担当者の修正（追記）。value は 1〜4・ア〜エ・空（無解答）・「複数」。"""
    v = normalize(value)
    if v == "?":
        raise UserError("1〜4、ア〜エ、無解答、複数のどれかにしてください")
    with ctx.db.session() as s:
        sh = s.get(Sheet, sheet_id)
        if not sh:
            raise UserError("答案が見つかりません")
        ts = _session(s, sh.session_id)
        if not 1 <= int(q) <= ts.n:
            raise UserError("問番号が範囲外です")
        before = _cells(s, sh).get(int(q), {"value": ""})["value"]
        if before == v:
            return {"changed": False}
        s.add(Correction(sheet_id=sheet_id, question_no=int(q), before=before, after=v))
        ctx.audit(s, "sheet.correct", sheet_id, q=int(q), before=before, after=v)
    return {"changed": True}


def _history(s, trainee_id: str, before_seq: int, scheme_key: str, cats: list[str], kana: bool, limit: int = 5) -> list[dict]:
    rows = []
    q = (select(Sheet, TestSession).join(TestSession, TestSession.id == Sheet.session_id)
         .where(Sheet.trainee_id == trainee_id, Sheet.scan_page_id.is_not(None), TestSession.seq < before_seq, TestSession.cancelled.is_(False))
         .order_by(TestSession.seq.desc()).limit(limit))
    for sh, ts in s.execute(q).all():
        g, _ = _grade_sheet(s, ts, sh, scheme_key, cats, kana)
        rows.append({"session": f"第{ts.seq}回", **{c: (g.by_category[c].rate if g.by_category[c].total else None) for c in cats}})
    return rows[::-1]


def graded_pdf(ctx: Context, sid: str, scheme_key: str, trainee_ids: list[str] | None = None) -> str:
    """丸つけ済み答案と個人成績表（両面）。trainee_ids を指定すると、その人だけ。"""
    sc = get_scheme(ctx, scheme_key)
    cats, kana = sc["categories"], setting(ctx, "accept_kana")
    items = []
    with ctx.db.session() as s:
        ts = _session(s, sid)
        qmap = {sq.no: sq.question for sq in ts.questions}
        q = select(Sheet).where(Sheet.session_id == sid, Sheet.scan_page_id.is_not(None))
        for sh in sorted(s.scalars(q), key=lambda x: s.get(Trainee, x.trainee_id).employee_no):
            if trainee_ids and sh.trainee_id not in trainee_ids:
                continue
            t = s.get(Trainee, sh.trainee_id)
            g, _ = _grade_sheet(s, ts, sh, scheme_key, cats, kana)
            rows = [reports.ReportRow(r["q"], r["value"], r["correct"], answer_label(qmap[r["q"]].answer), r["category"],
                                      qmap[r["q"]].source.removeprefix("出典："), (qmap[r["q"]].text or "").split("\n")[0]) for r in g.rows]
            items.append({"image": ctx.paths.abs(sh.image_path) if sh.image_path else None, "layout": sheets.layout(ts.id, t.id, ts.n),
                          "graded": g, "rows": rows, "cats": cats,
                          "trainee": {"name": t.name, "employee_no": t.employee_no, "cohort": t.cohort},
                          "session": {"title": ts.title, "date": ts.date},
                          "history": _history(s, t.id, ts.seq, scheme_key, cats, kana)})
    if not items:
        raise UserError("取り込んだ答案がありません")
    name = f"graded-{scheme_key}" + (f"-{trainee_ids[0]}" if trainee_ids and len(trainee_ids) == 1 else "") + ".pdf"
    path = ctx.paths.dir("documents", sid) / name
    reports.build(path, items)
    return ctx.paths.rel(path)


def analysis(ctx: Context, sid: str, scheme_key: str) -> dict:
    """テスト回の分析: 要フォロー、問題ごとの正答率、同期の推移。"""
    sc = get_scheme(ctx, scheme_key)
    cats, kana = sc["categories"], setting(ctx, "accept_kana")
    res = session_results(ctx, sid, scheme_key)
    with ctx.db.session() as s:
        ts = _session(s, sid)
        stats = {sq.no: {"q": sq.no, "source": sq.question.source, "category": sq.question.category(scheme_key) or "",
                         "exam": sq.question.exam, "answer": answer_label(sq.question.answer), "correct": 0, "total": 0,
                         "choices": {"1": 0, "2": 0, "3": 0, "4": 0, "": 0, "複数": 0}} for sq in ts.questions}
        for sh in s.scalars(select(Sheet).where(Sheet.session_id == sid, Sheet.scan_page_id.is_not(None))):
            g, _ = _grade_sheet(s, ts, sh, scheme_key, cats, kana)
            for r in g.rows:
                st = stats[r["q"]]
                st["total"] += 1
                st["correct"] += r["correct"]
                st["choices"][r["value"] if r["value"] in st["choices"] else ""] += 1
        trend = []
        for other in s.scalars(select(TestSession).where(TestSession.cancelled.is_(False), TestSession.seq <= ts.seq).order_by(TestSession.seq)):
            gs = [_grade_sheet(s, other, sh, scheme_key, cats, kana)[0]
                  for sh in s.scalars(select(Sheet).where(Sheet.session_id == other.id, Sheet.scan_page_id.is_not(None)))]
            if gs:
                trend.append({"session": f"第{other.seq}回", "id": other.id, **analytics.cohort(gs)})
    follow = [p for p in res["people"] if p["flagged"] or p["rate"] < analytics.TARGET]
    return {**res, "questions": sorted(stats.values(), key=lambda x: x["q"]), "trend": trend,
            "follow": sorted(follow, key=lambda p: (-len(p["flagged"]), p["rate"]))}


def document_path(ctx: Context, rel: str) -> Path:
    p = ctx.paths.abs(rel)
    if not p.exists():
        raise UserError("ファイルが見つかりません")
    return p

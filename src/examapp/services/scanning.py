"""スキャンの取込（要件 F-301〜F-315）。

1 つのファイル（複合機の PDF・写真）を取り込み、ページごとに 補正 → QR で特定 → 欄の読取 をする。
- 同じファイルは 2 回取り込まない（sha256）
- 同じ用紙の 2 枚目（二重スキャン）は採用せず「二重」として残す。担当者が差し替えられる
- 読めないページ・このアプリの用紙でないページは、元の画像を残して担当者に回す（割り当て・破棄）
- QR がテスト回を示すので、どのテスト回の用紙が混ざっていても、それぞれの回に入る
"""

from __future__ import annotations

import hashlib
import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

from sqlalchemy import select

from .. import recognize, secondary, sheets
from ..db import Reading, ScanBatch, ScanPage, Sheet, TestSession
from .context import Context, UserError, log
from . import second
from .sessions import layout_for

SUPPORTED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _summary(b: ScanBatch, already: bool = False) -> dict:
    pages = [{"id": p.id, "page": p.page_no, "status": p.status, "sheet_id": p.sheet_id, "rotated180": p.rotated180,
              "reason": p.reason, "resolved": p.resolved, "image": p.image_path} for p in b.page_rows]
    count = lambda st: sum(1 for p in b.page_rows if p.status == st)  # noqa: E731
    return {"batch": b.id, "file": b.file_name, "status": b.status, "error": b.error, "pages": len(b.page_rows), "already": already,
            "ok": count("ok"), "duplicate": count("duplicate"), "unreadable": count("unreadable"), "unknown": count("unknown"),
            "rotated180": sum(1 for p in b.page_rows if p.status == "ok" and p.rotated180),
            "sessions": sorted({p.sheet_id.rsplit("-TR-", 1)[0] for p in b.page_rows if p.status == "ok" and p.sheet_id}),
            "page_list": pages}


def ingest(ctx: Context, path: str | Path, source: str = "manual", progress: Callable[[int, int], None] | None = None) -> dict:
    src = Path(path)
    if not src.exists():
        raise UserError("ファイルが見つかりません")
    if src.suffix.lower() not in SUPPORTED:
        raise UserError("PDF か画像（JPEG・PNG・TIFF）を選んでください")
    digest = sha256(src)
    with ctx.db.session() as s:
        old = s.scalar(select(ScanBatch).where(ScanBatch.sha256 == digest))
        if old and old.status == "done":
            return _summary(old, already=True)
        if old:  # 途中で止まった取込は、やり直す
            s.delete(old)
            s.flush()
        dest = ctx.paths.dir("scans", datetime.now().strftime("%Y%m")) / f"{digest[:12]}{src.suffix.lower()}"
        if not dest.exists():
            shutil.copy2(src, dest)
        b = ScanBatch(file_name=src.name, stored_path=ctx.paths.rel(dest), sha256=digest, source=source)
        s.add(b)
        s.flush()
        bid = b.id
    sec = {"sent": 0, "agreed": 0, "error": ""}
    try:
        sec = _process(ctx, bid, dest, progress)
    except Exception as e:  # noqa: BLE001  ファイル単位の失敗は記録して画面に出す
        log.exception("取込に失敗: %s", src.name)
        with ctx.db.session() as s:
            b = s.get(ScanBatch, bid)
            b.status, b.error = "failed", f"{type(e).__name__}: {e}"[:500]
    with ctx.db.session() as s:
        return {**_summary(s.get(ScanBatch, bid)), "secondary": sec}


def _process(ctx: Context, bid: int, file: Path, progress) -> dict:
    reader = ctx.reader()
    pages = list(recognize.load_pages(file))
    total = len(pages)
    pending: list[second.Item] = []   # 二次判定にかける欄（一次判定で確信が持てなかった欄）
    use_second = second.enabled(ctx)
    for i, gray in enumerate(pages, 1):
        with ctx.db.session() as s:
            lay: dict = {}

            def find(sid: str, s=s, lay=lay):
                lay["v"] = layout_for(ctx, s, sid)
                return lay["v"]
            res = recognize.process_page(gray, find, reader)
            p = _store_page(ctx, s, bid, i, res, reader.name)
            if use_second and p.status == "ok":
                boxes = {b["question"]: b for b in lay["v"]["answer_boxes"]}
                pending += [second.Item(p.sheet_id, p.id, q, c, recognize.cell_image(res.image, boxes[q], recognize.DPI))
                            for q, c in res.cells.items() if secondary.needs_second(c)]
        if progress:
            progress(i, total)
    with ctx.db.session() as s:
        b = s.get(ScanBatch, bid)
        b.pages, b.status = total, "done"
        ctx.audit(s, "scan.ingest", b.file_name, batch=bid, pages=total)
    return second.run(ctx, pending, f"batch {bid}") if pending else {"sent": 0, "agreed": 0, "error": ""}


def _store_page(ctx: Context, s, bid: int, page_no: int, res: recognize.PageResult, engine: str) -> ScanPage:
    p = ScanPage(batch_id=bid, page_no=page_no, status=res.status, markers=res.markers, frame=res.frame,
                 rotated180=res.rotated180, reason=res.reason, sheet_id=res.sheet[2] if res.sheet else None)
    s.add(p)
    s.flush()
    if res.status != "ok":
        img = ctx.paths.dir("scans", "pages") / f"{bid}-{page_no}.jpg"
        recognize.save_jpeg(res.image, img)
        p.image_path = ctx.paths.rel(img)
        return p
    sid, tid, sheet_id = res.sheet
    img = ctx.paths.dir("sheets", sid) / f"{sheet_id}-p{p.id}.jpg"
    recognize.save_jpeg(res.image, img)
    p.image_path = ctx.paths.rel(img)
    sh = s.get(Sheet, sheet_id)
    if sh and sh.scan_page_id is not None:
        p.status, p.reason = "duplicate", "同じ用紙をすでに取り込み済み（二重スキャン）"
        _save_cells(s, sheet_id, p.id, res.cells, engine)  # 差し替えに備えて読んでおく
        return p
    if not sh:
        sh = Sheet(id=sheet_id, session_id=sid, trainee_id=tid)
        s.add(sh)
    sh.scan_page_id, sh.image_path = p.id, p.image_path
    s.flush()
    _save_cells(s, sheet_id, p.id, res.cells, engine)
    return p


def _save_cells(s, sheet_id: str, page_id: int, cells: dict, engine: str) -> None:
    """読取はページごとに残す。答案で有効なのは、採用したページ（Sheet.scan_page_id）の読取。"""
    for q, c in cells.items():
        s.add(Reading(sheet_id=sheet_id, question_no=q, value=c.value, confidence=c.confidence, kind=c.kind,
                      engine=engine, scan_page_id=page_id))


def replace_with_duplicate(ctx: Context, page_id: int) -> dict:
    """二重スキャンの 2 枚目を採用する（1 枚目が汚れていた場合など）。読取は 2 枚目のものが有効になる。"""
    with ctx.db.session() as s:
        p = s.get(ScanPage, page_id)
        if not p or p.status != "duplicate":
            raise UserError("二重スキャンのページではありません")
        sh = s.get(Sheet, p.sheet_id)
        old = s.get(ScanPage, sh.scan_page_id)
        old.status, old.reason, old.resolved = "duplicate", "差し替えた（2 枚目を採用）", True
        p.status, p.reason, p.resolved = "ok", "", True
        sh.scan_page_id, sh.image_path = p.id, p.image_path
        ctx.audit(s, "scan.replace", sh.id, old=old.id, new=p.id)
        return {"sheet_id": sh.id}


def assign_page(ctx: Context, page_id: int, sheet_id: str) -> dict:
    """読めないページを担当者が受講者に割り当てる。欄は読めていないので、答案の画面で手入力する。"""
    with ctx.db.session() as s:
        p = s.get(ScanPage, page_id)
        if not p or p.status not in ("unreadable", "unknown"):
            raise UserError("割り当てられるページではありません")
        lay = layout_for(ctx, s, sheet_id)
        if lay is None:
            raise UserError("用紙が見つかりません")
        sh = s.get(Sheet, sheet_id)
        if sh and sh.scan_page_id is not None:
            raise UserError("この受講者の答案はすでに取り込み済みです")
        sid = sheet_id.rsplit("-TR-", 1)[0]
        tid = sheet_id[len(sid) + 1:]
        if not sh:
            sh = Sheet(id=sheet_id, session_id=sid, trainee_id=tid)
            s.add(sh)
        sh.scan_page_id, sh.image_path = p.id, p.image_path
        s.flush()
        for b in lay["answer_boxes"]:
            s.add(Reading(sheet_id=sheet_id, question_no=b["question"], value="", confidence=0.0, kind="unread",
                          engine="manual", scan_page_id=p.id))
        p.resolved, p.sheet_id = True, sheet_id
        ctx.audit(s, "scan.assign", sheet_id, page=p.id)
        return {"sheet_id": sheet_id}


def discard_page(ctx: Context, page_id: int) -> dict:
    with ctx.db.session() as s:
        p = s.get(ScanPage, page_id)
        if not p or p.status == "ok":
            raise UserError("破棄できるページではありません")
        p.resolved = True
        ctx.audit(s, "scan.discard", str(page_id))
    return {"ok": True}


def issues(ctx: Context) -> list[dict]:
    """担当者の対応が要るページ（読取不能・別の用紙・二重）。"""
    with ctx.db.session() as s:
        rows = s.scalars(select(ScanPage).where(ScanPage.status != "ok", ScanPage.resolved.is_(False)).order_by(ScanPage.id)).all()
        out = []
        for p in rows:
            b = s.get(ScanBatch, p.batch_id)
            out.append({"id": p.id, "batch": p.batch_id, "file": b.file_name, "page": p.page_no, "status": p.status,
                        "reason": p.reason, "sheet_id": p.sheet_id, "image": p.image_path,
                        "session_id": p.sheet_id.rsplit("-TR-", 1)[0] if p.sheet_id else None})
        return out


def batches(ctx: Context, limit: int = 20) -> list[dict]:
    with ctx.db.session() as s:
        return [_summary(b) for b in s.scalars(select(ScanBatch).order_by(ScanBatch.id.desc()).limit(limit))]


def assignable(ctx: Context, session_id: str) -> list[dict]:
    """割り当て先の候補（答案がまだない対象者）。"""
    from ..db import Trainee
    with ctx.db.session() as s:
        ts = s.get(TestSession, session_id)
        if not ts:
            raise UserError("テスト回が見つかりません")
        have = {x.trainee_id for x in s.scalars(select(Sheet).where(Sheet.session_id == session_id, Sheet.scan_page_id.is_not(None)))}
        out = []
        for t in ts.targets:
            if t.trainee_id not in have:
                tr = s.get(Trainee, t.trainee_id)
                out.append({"sheet_id": sheets.sheet_id(session_id, tr.id), "name": tr.name, "employee_no": tr.employee_no})
        return sorted(out, key=lambda x: x["employee_no"])


def assignable_all(ctx: Context) -> list[dict]:
    """QR を読めずテスト回がわからないページの割り当て先: 答案がまだない対象者（新しい回から）。"""
    with ctx.db.session() as s:
        ids = s.scalars(select(TestSession.id).where(TestSession.cancelled.is_(False)).order_by(TestSession.seq.desc())).all()
        labels = {i: f"第{s.get(TestSession, i).seq}回" for i in ids}
    out = []
    for sid in ids:
        out += [{**x, "session": labels[sid]} for x in assignable(ctx, sid)]
    return out

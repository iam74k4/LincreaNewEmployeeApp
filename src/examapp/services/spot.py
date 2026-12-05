"""抜き取り確認（要件 F-314・技術検討書 §4.7）。

- 自動で確定した欄（要確認にならなかった欄。二次判定で確定した欄を含む）から無作為に選び、担当者が答案の画像と
  見比べて正しい値を付ける。要確認の欄は担当者がどのみち見るので、測りたいのは「誰も見ない欄」の誤読。
- 受講者からの申し出は ○→× の向きに偏る（×→○ はまず申し出ない）ので、本番の誤読率はこの結果で測る。
- 誤読が見つかったら、その場で答案を直す（修正として記録）。結果は積み上げて、誤読率と 95% の上限、
  ×→○ / ○→× の向きの件数を出す。
- 確かめた欄は、正しいラベル付きのデータとして書き出せる（読取モデルの学習し直し・評価に使う。tools/handwriting）。
"""

from __future__ import annotations

import csv
import hashlib
import math
import random
from datetime import datetime

import cv2
import numpy as np
from sqlalchemy import func, select

from examcore.answers import normalize
from examcore.grading import ALL, is_correct, key

from ..db import Correction, Sheet, SpotCheck, TestSession
from .context import Context, UserError
from .settings import get as setting

DEFAULT_SIZE = 40
TARGET = 0.001     # 自動確定の誤読率の目標（技術検討書 §4.5: 誤読 0.1% 以下）
KIND_LABEL = {"blank": "無解答", "digit": "数字", "kana": "カタカナ"}


def upper95(errors: int, n: int) -> float | None:
    """誤読率の片側 95% 上限（Clopper-Pearson）。n=0 なら None。"""
    if n <= 0:
        return None
    if errors >= n:
        return 1.0

    def cdf(p: float) -> float:
        return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(errors + 1))
    lo, hi = errors / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > 0.05 else (lo, mid)
    return hi


def _session(s, sid: str) -> TestSession:
    ts = s.get(TestSession, sid)
    if not ts:
        raise UserError("テスト回が見つかりません")
    return ts


def _candidates(s, ts: TestSession) -> list[tuple[Sheet, int, dict]]:
    """自動で確定し、担当者が直していない欄のうち、まだ抜き取っていない欄。"""
    from .results import _cells, needs_check
    done = set(s.execute(select(SpotCheck.sheet_id, SpotCheck.question_no).where(SpotCheck.session_id == ts.id)).all())
    out = []
    for sh in s.scalars(select(Sheet).where(Sheet.session_id == ts.id, Sheet.scan_page_id.is_not(None)).order_by(Sheet.id)):
        if not sh.image_path:
            continue
        for q, c in sorted(_cells(s, sh).items()):
            if c["corrected"] or c["kind"] == "unread" or needs_check(c) or (sh.id, q) in done:
                continue
            out.append((sh, q, c))
    return out


def _latest_round(s, sid: str) -> int:
    return s.scalar(select(func.max(SpotCheck.round)).where(SpotCheck.session_id == sid)) or 0


def start(ctx: Context, sid: str, size: int | None = None, rng: random.Random | None = None) -> dict:
    """抜き取る。確かめ終わっていない回があれば、それをそのまま返す（選び直さない）。"""
    size = int(size or setting(ctx, "spot_size") or DEFAULT_SIZE)
    with ctx.db.session() as s:
        ts = _session(s, sid)
        r = _latest_round(s, sid)
        open_ = r and s.scalar(select(func.count()).select_from(SpotCheck)
                               .where(SpotCheck.session_id == sid, SpotCheck.round == r, SpotCheck.truth.is_(None)))
        if not open_:
            cands = _candidates(s, ts)
            if not cands:
                raise UserError("抜き取る欄がありません（自動で確定した欄をすべて確かめたか、答案がありません）")
            pick = (rng or random.SystemRandom()).sample(cands, min(size, len(cands)))
            r += 1
            for sh, q, c in sorted(pick, key=lambda x: (x[0].id, x[1])):
                s.add(SpotCheck(session_id=sid, round=r, sheet_id=sh.id, question_no=q, scan_page_id=sh.scan_page_id,
                                read=c["value"], kind=c["kind"], confidence=c["confidence"], stage=c.get("stage", 1)))
            ctx.audit(s, "spot.start", sid, round=r, n=len(pick), population=len(cands))
    return view(ctx, sid)


def view(ctx: Context, sid: str) -> dict:
    """テスト回の抜き取り確認の画面: いちばん新しい回の欄（切り抜き付き）と、集計。"""
    from .second import saved_crops
    with ctx.db.session() as s:
        ts = _session(s, sid)
        r = _latest_round(s, sid)
        rows = list(s.scalars(select(SpotCheck).where(SpotCheck.session_id == sid, SpotCheck.round == r).order_by(SpotCheck.id))) if r else []
        items, by_sheet = [], {}
        for x in rows:
            by_sheet.setdefault(x.sheet_id, []).append(x.question_no)
        crops = {}
        for sheet_id, qs in by_sheet.items():
            sh = s.get(Sheet, sheet_id)
            if sh:
                for q, img in saved_crops(ctx, s, sh, qs, inset=-1.5).items():
                    crops[(sheet_id, q)] = img
        for x in rows:
            img = crops.get((x.sheet_id, x.question_no))
            items.append({"id": x.id, "sheet_id": x.sheet_id, "q": x.question_no, "read": x.read, "kind": x.kind,
                          "stage": x.stage, "truth": x.truth, "image": _png_url(img) if img is not None else None})
        remaining = len(_candidates(s, ts))
        return {"session": {"id": ts.id, "label": f"第{ts.seq}回", "title": ts.title}, "round": r, "items": items,
                "remaining": remaining, "size": int(setting(ctx, "spot_size") or DEFAULT_SIZE),
                "stats": _stats(s, ctx, sid), "overall": _stats(s, ctx)}


def _png_url(img: np.ndarray) -> str:
    import base64
    ok, buf = cv2.imencode(".png", img)
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()


def mark(ctx: Context, item_id: int, truth: str) -> dict:
    """担当者が確かめた正しい値を付ける。読取と違えば、答案もその値に直す（修正として記録）。"""
    v = normalize(truth)
    if v == "?":
        raise UserError("1〜4、ア〜エ、無解答、複数のどれかにしてください")
    from .results import _cells
    with ctx.db.session() as s:
        x = s.get(SpotCheck, int(item_id))
        if not x:
            raise UserError("抜き取った欄が見つかりません")
        sh = s.get(Sheet, x.sheet_id)
        x.truth, x.checked_at = v, datetime.now()
        current = _cells(s, sh).get(x.question_no, {"value": ""})["value"] if sh else None
        if sh and current != v:
            s.add(Correction(sheet_id=sh.id, question_no=x.question_no, before=current, after=v))
            ctx.audit(s, "sheet.correct", sh.id, q=x.question_no, before=current, after=v, by="spot")
        ctx.audit(s, "spot.mark", x.session_id, item=x.id, ok=v == x.read)
        sid = x.session_id
        s.flush()
        return {"id": x.id, "truth": v, "ok": v == x.read, "stats": _stats(s, ctx, sid), "overall": _stats(s, ctx)}


def _stats(s, ctx: Context, sid: str | None = None) -> dict:
    """確かめた欄の集計。sid を省くと、全テスト回の累計。"""
    kana = setting(ctx, "accept_kana")
    q = select(SpotCheck).where(SpotCheck.truth.is_not(None))
    if sid:
        q = q.where(SpotCheck.session_id == sid)
    answers: dict[str, dict[int, str]] = {}
    n = errors = fav = unfav = 0
    kinds: dict[str, dict] = {}
    last = None
    for x in s.scalars(q):
        if x.session_id not in answers:
            ts = s.get(TestSession, x.session_id)
            answers[x.session_id] = {sq.no: sq.question.answer for sq in ts.questions} if ts else {}
        n += 1
        last = max(last, x.checked_at) if last else x.checked_at
        k = kinds.setdefault(KIND_LABEL.get(x.kind, x.kind), {"n": 0, "errors": 0})
        k["n"] += 1
        if x.truth == x.read:
            continue
        errors += 1
        k["errors"] += 1
        a = answers[x.session_id].get(x.question_no)
        if a:
            corr = ALL if a == "ALL" else key(*a.split(","))
            got, real = is_correct(normalize(x.read, kana), corr), is_correct(normalize(x.truth, kana), corr)
            fav += got and not real      # ×→○: 誤答が正解として採点されていた（申し出られない向き）
            unfav += real and not got    # ○→×
    up = upper95(errors, n)
    return {"n": n, "errors": errors, "rate": errors / n if n else None, "upper95": up, "favorable": fav, "unfavorable": unfav,
            "by_kind": kinds, "last": last.isoformat(timespec="seconds") if last else None, "target": TARGET,
            "alert": errors > 0}


def stats(ctx: Context, sid: str | None = None) -> dict:
    with ctx.db.session() as s:
        return _stats(s, ctx, sid)


def export(ctx: Context) -> str:
    """確かめた欄を、読取モデルの学習・評価の形（labels.csv: file, label, writer, box_mm）で書き出す。

    書いた人は受講者 ID のハッシュ（氏名・社員番号は書かない）。筆跡を学習に使う同意を取ってから使うこと。
    切り抜きは保存した答案の画像（150dpi）から取る。取込のとき（300dpi）より粗い。
    """
    from .second import saved_crops
    from .. import sheets
    folder = ctx.paths.dir("exports", "spot-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    rows = []
    with ctx.db.session() as s:
        items = list(s.scalars(select(SpotCheck).where(SpotCheck.truth.is_not(None)).order_by(SpotCheck.id)))
        if not items:
            raise UserError("確かめた欄がまだありません")
        by_sheet: dict[str, list[SpotCheck]] = {}
        for x in items:
            by_sheet.setdefault(x.sheet_id, []).append(x)
        for sheet_id, xs in by_sheet.items():
            sh = s.get(Sheet, sheet_id)
            if not sh:
                continue
            ts = s.get(TestSession, sh.session_id)
            box_mm = round(sheets.answer_boxes(ts.n)[0]["w"], 1)
            writer = hashlib.sha256(sh.trainee_id.encode()).hexdigest()[:12]
            crops = saved_crops(ctx, s, sh, [x.question_no for x in xs])
            for x in xs:
                img = crops.get(x.question_no)
                if img is None:
                    continue
                name = f"{x.id:06d}.png"
                cv2.imencode(".png", img)[1].tofile(str(folder / name))
                rows.append({"file": name, "label": x.truth, "writer": writer, "box_mm": box_mm})
    with open(folder / "labels.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "label", "writer", "box_mm"])
        w.writeheader()
        w.writerows(rows)
    with ctx.db.session() as s:
        ctx.audit(s, "spot.export", ctx.paths.rel(folder), n=len(rows))
    return ctx.paths.rel(folder)

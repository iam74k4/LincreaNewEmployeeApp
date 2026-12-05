"""二次判定の実行（取込のとき・後から読み直すとき）。決め方は examapp.secondary。

- 取込のとき: 一次判定で確信が持てなかった欄を、ファイルごとにまとめて二次判定にかける。
- 後から: 設定を入れた後や、外部 AI につながらなかった後に、テスト回の要確認の欄を読み直す。
- どちらも、外部 AI につながらない・鍵がないなどで失敗しても、取込や画面は止めない（欄は要確認のまま）。
- 送った欄の数と結果だけを操作の記録に残す（画像や読みは残さない）。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from sqlalchemy import select

from .. import secondary
from ..db import Reading, Sheet, TestSession
from ..recognize import CellRead, cell_image
from .context import Context, UserError, log
from .settings import get_all

SAVED_DPI = 150   # 答案の画像（recognize.save_jpeg）の解像度


@dataclass
class Item:
    sheet_id: str
    page_id: int
    question: int
    first: CellRead
    crop: np.ndarray


def reader(ctx: Context):
    """設定で選んだ二次判定。使わない設定なら None。鍵がないなどで使えなければ SecondaryUnavailable。"""
    if ctx.second_override is not None:   # テスト用
        return ctx.second_override
    st = get_all(ctx)
    if st["secondary"] != "claude":
        return None
    return secondary.claude_reader(st["secondary_model"] or secondary.DEFAULT_MODEL)


def status(ctx: Context) -> dict:
    st = get_all(ctx)
    return {"mode": st["secondary"], "model": st["secondary_model"], "has_key": secondary.has_key(), "enabled": enabled(ctx)}


def run(ctx: Context, items: list[Item], target: str) -> dict:
    """items を二次判定にかけ、結果を読取（段階 2）として追記する。戻り値: {sent, agreed, error}。"""
    out = {"sent": 0, "agreed": 0, "error": ""}
    if not items:
        return out
    try:
        r = reader(ctx)
        if r is None:
            return out
        labels = r.read_many([it.crop for it in items])
    except secondary.SecondaryUnavailable as e:
        log.warning("二次判定を使えない: %s", e)
        return {**out, "error": str(e)}
    except Exception as e:  # noqa: BLE001  二次判定の不具合で取込を止めない
        log.exception("二次判定に失敗")
        return {**out, "error": f"二次判定に失敗しました（{type(e).__name__}）"}
    with ctx.db.session() as s:
        for it, lab in zip(items, labels):
            o = secondary.decide(it.first, lab)
            s.add(Reading(sheet_id=it.sheet_id, question_no=it.question, value=o.value, confidence=o.confidence, kind=o.kind,
                          engine=r.name, scan_page_id=it.page_id, stage=2, agreed=o.agreed, second=o.second))
            out["agreed"] += o.agreed
        out["sent"] = len(items)
        ctx.audit(s, "scan.secondary", target, engine=r.name, sent=out["sent"], agreed=out["agreed"])
    return out


def recheck_session(ctx: Context, sid: str) -> dict:
    """テスト回の要確認の欄のうち、まだ二次判定をしていない欄を読み直す（答案の保存画像から切り抜く）。"""
    from .results import _cells, needs_check
    items: list[Item] = []
    with ctx.db.session() as s:
        ts = s.get(TestSession, sid)
        if not ts:
            raise UserError("テスト回が見つかりません")
        for sh in s.scalars(select(Sheet).where(Sheet.session_id == sid, Sheet.scan_page_id.is_not(None))):
            cells = _cells(s, sh)
            todo = [q for q, c in cells.items() if needs_check(c) and c.get("stage", 1) == 1 and c["kind"] != "unread"]
            if not todo:
                continue
            crops = saved_crops(ctx, s, sh, todo)
            for q in sorted(crops):
                c = cells[q]
                items.append(Item(sh.id, sh.scan_page_id, q, CellRead(c["read"], c["confidence"], c["kind"]), crops[q]))
    if not enabled(ctx):
        raise UserError("二次判定を使う設定になっていません（設定の画面で選んでください）")
    if not items:
        return {"sent": 0, "agreed": 0, "error": ""}
    return run(ctx, items, sid)


def saved_crops(ctx: Context, s, sh: Sheet, questions, inset: float = 1.0) -> dict[int, np.ndarray]:
    """保存した答案の画像（150dpi）から、問番号ごとに解答欄を切り抜く。inset が負なら枠の外側も含める。"""
    from .sessions import layout_for
    lay = layout_for(ctx, s, sh.id)
    if lay is None or not sh.image_path:
        return {}
    img = cv2.imdecode(np.fromfile(str(ctx.paths.abs(sh.image_path)), np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        return {}
    boxes = {b["question"]: b for b in lay["answer_boxes"]}
    out = {}
    for q in questions:
        if q in boxes:
            c = cell_image(img, boxes[q], SAVED_DPI, inset)
            if c.size:
                out[q] = c
    return out


def enabled(ctx: Context) -> bool:
    return ctx.second_override is not None or get_all(ctx)["secondary"] != "off"


def test_connection(ctx: Context) -> dict:
    """印字した「3」の欄を 1 つ送って、外部 AI が読めるかを確かめる（設定の画面の「接続を試す」）。"""
    from PIL import Image, ImageDraw, ImageFont

    from ..fonts import path_for_pillow
    img = Image.new("L", (72, 72), 245)
    ImageDraw.Draw(img).text((36, 36), "3", font=ImageFont.truetype(path_for_pillow(), 46), fill=30, anchor="mm")
    try:
        # 二次判定・分野の分類のどちらで使う場合も、鍵とモデルを確かめられるようにする（使う設定でなくても試せる）
        r = ctx.second_override or secondary.claude_reader(get_all(ctx)["secondary_model"] or secondary.DEFAULT_MODEL)
        got = r.read_many([np.asarray(img)])[0]
    except secondary.SecondaryUnavailable as e:
        raise UserError(str(e)) from e
    if got != "3":
        raise UserError(f"つながりましたが、見本の「3」を読めませんでした（答え: {got or 'なし'}）")
    return {"ok": True, "engine": r.name}


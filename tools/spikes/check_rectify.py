"""補正の検証（レビュー指摘 T-B6）: マーカーが欠けた・汚れたページで、補正が誤って「成功」しないことを確かめる。

使い方（先に simulate_scan_and_grade.py を実行しておく）:
    python3 tools/spikes/check_rectify.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import simulate_scan_and_grade as S  # noqa: E402

DPI = 200


def main() -> None:
    layout = json.loads((ROOT / "samples/output/answer_sheet_layout_20q.json").read_text(encoding="utf-8"))[0]
    pdf = pdfium.PdfDocument(str(ROOT / "samples/output/scan/scanned_batch.pdf"))
    pages = [np.array(pdf[i].render(scale=DPI / 72, grayscale=True).to_pil()) for i in range(len(pdf))]
    rows, bad = [], 0

    def check(label, img, expect_ok, ref=None):
        nonlocal bad
        rect, info = S.rectify_checked(img, layout, DPI)
        ok = rect is not None
        # 成功した場合は、正しい補正（基準の補正結果）と画素がほぼ一致するかも見る
        if ok and ref is not None:
            diff = min(np.abs(rect.astype(int) - ref.astype(int)).mean(),
                       np.abs(cv2.rotate(rect, cv2.ROTATE_180).astype(int) - ref.astype(int)).mean())
            ok = diff < 8
            info["diff"] = round(float(diff), 1)
        # expect_ok=None は「正しく補正するか、失敗するか」のどちらでもよい（誤った成功だけがだめ）
        wrong = (expect_ok is True and not ok) or (expect_ok is False and rect is not None) \
            or (expect_ok is None and rect is not None and not ok)
        verdict = "NG" if wrong else "OK"
        bad += verdict == "NG"
        rows.append(f"{verdict}  {label:<34} {'成功' if rect is not None else '失敗'}  {info}")

    for i, g in enumerate(pages, 1):
        check(f"{i} ページ目（そのまま）", g, True)
    g = pages[0]
    ref, _ = S.rectify_checked(g, layout, DPI)
    found = S.find_markers(g, DPI)
    r = int(S.mm2px(6, DPI))
    for name, (x, y) in found.items():  # マーカーを 1 つ消す → 3 点で正しく補正できるか、失敗するか（誤った成功はだめ）
        h = g.copy()
        h[int(y) - r:int(y) + r, int(x) - r:int(x) + r] = 255
        check(f"1 ページ目・{name} を消す", h, None, ref)
    h = g.copy()
    for name in ("top_left", "top_right"):
        x, y = found[name]
        h[int(y) - r:int(y) + r, int(x) - r:int(x) + r] = 255
    check("1 ページ目・上の 2 つを消す", h, False)
    h = g.copy()  # 偽のマーカー（汚れ）を角の近くに置く
    x, y = found["top_left"]
    h[int(y) - r:int(y) + r, int(x) - r:int(x) + r] = 255
    k = int(S.mm2px(7, DPI)) // 2
    cx, cy = int(x + S.mm2px(14, DPI)), int(y + S.mm2px(18, DPI))
    h[cy - k:cy + k, cx - k:cx + k] = 0
    check("1 ページ目・左上を消して近くに黒い汚れ", h, None, ref)
    h = g.copy()  # 右下のマーカーを 10mm ずらした位置に見誤った場合（4 点の形が合わない → 残りの 3 点で補正）
    x, y = found["bottom_right"]
    blk = h[int(y) - r:int(y) + r, int(x) - r:int(x) + r].copy()
    h[int(y) - r:int(y) + r, int(x) - r:int(x) + r] = 255
    d = int(S.mm2px(10, DPI))
    h[int(y) - r - d:int(y) + r - d, int(x) - r - d:int(x) + r - d] = blk
    check("1 ページ目・右下のマーカーが 10mm ずれた", h, None, ref)
    bl = pdfium.PdfDocument(str(ROOT / "samples/output/question_booklet.pdf"))
    check("問題冊子のページ（マーカーなし）", np.array(bl[1].render(scale=DPI / 72, grayscale=True).to_pil()), False)
    h = cv2.resize(g, None, fx=0.94, fy=0.94, interpolation=cv2.INTER_AREA)  # 「用紙に合わせる」で縮小印刷
    pad = np.full_like(g, 255)
    pad[40:40 + h.shape[0], 30:30 + h.shape[1]] = h
    check("1 ページ目・94% に縮小して印刷", pad, True)
    print("\n".join(rows))
    print(f"\n誤り: {bad} 件")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

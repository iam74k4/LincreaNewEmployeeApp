"""スマホで撮影した解答用紙を読めるかの試算（要件 F-315）。

複合機のスキャンと違い、スマホの写真は
  - 用紙が斜めに写る（台形にゆがむ）
  - 写真ごとに大きさ（解像度）が違う
  - 照明のムラ・影・手ぶれがある
ため、今の取込（マーカーの大きさを dpi から決め打ちし、点どうしの距離の比が 2% 以内かを見る）は使えない。
ここでは写真用の前処理（照明ムラの補正 → 大きさを決め打ちしないマーカー探し → 射影変換）を試し、
補正後は複合機の取込と同じ検証（枠線の一致度）・QR・読取をそのまま使う。

使い方（先に generate_sample_pdfs.py を実行しておく）:
    python3 tools/spikes/photo_spike.py
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import simulate_scan_and_grade as S  # noqa: E402

SRC_DPI = 300   # 撮影する「本物の紙」の解像度
WORK_DPI = 200  # 補正後に読む解像度（複合機の取込と同じ）


# ---------------------------------------------------------------------------
# 1. スマホで撮ったような写真を作る
# ---------------------------------------------------------------------------

def phone_photo(page: np.ndarray, rng: random.Random, *, keystone=0.04, rot=3.0, light=0.9, shadow=False,
                blur=0.6, motion=0, long_edge=4032, cut_corner=False) -> np.ndarray:
    """机に置いた用紙を、斜め上から撮ったような写真にする（縦向き 3:4）。"""
    H0, W0 = 4032, 3024
    desk = np.full((H0, W0), 105, np.float32) + np.random.default_rng(rng.randint(0, 9999)).normal(0, 6, (H0, W0))
    ph, pw = page.shape
    # 用紙が画面の 8 割ほどに写るように置き、上辺を縮めて台形に（手前から斜めに撮った形）
    w, h = W0 * 0.80, W0 * 0.80 * ph / pw
    if h > H0 * 0.88:
        h = H0 * 0.88
        w = h * pw / ph
    cx, cy = W0 / 2 + rng.uniform(-60, 60), H0 / 2 + rng.uniform(-60, 60)
    k = keystone * w
    quad = np.float32([[cx - w / 2 + k, cy - h / 2], [cx + w / 2 - k, cy - h / 2],
                       [cx + w / 2, cy + h / 2], [cx - w / 2, cy + h / 2]])
    if cut_corner:  # 右上の角が画面からはみ出す
        quad += np.float32([700, -500])
    a = np.deg2rad(rot)
    R = np.float32([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    quad = (quad - [cx, cy]) @ R.T + [cx, cy]
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [pw, 0], [pw, ph], [0, ph]]), quad.astype(np.float32))
    paper = cv2.warpPerspective(page.astype(np.float32), M, (W0, H0), flags=cv2.INTER_AREA, borderValue=0)
    mask = cv2.warpPerspective(np.ones_like(page, np.float32), M, (W0, H0), borderValue=0)
    img = desk * (1 - mask) + paper * mask
    # 照明: 斜めのグラデーション（light は暗い側の明るさ）と、手や体の影
    yy, xx = np.mgrid[0:H0, 0:W0].astype(np.float32)
    grad = light + (1 - light) * (xx / W0 * 0.4 + yy / H0 * 0.6)
    img *= grad
    if shadow:
        sh = np.exp(-(((xx - W0 * 0.75) / (W0 * 0.28)) ** 2 + ((yy - H0 * 0.62) / (H0 * 0.22)) ** 2))
        img *= 1 - 0.45 * sh
    img = cv2.GaussianBlur(img, (0, 0), blur)
    if motion:
        ker = np.zeros((motion, motion), np.float32)
        ker[motion // 2, :] = 1 / motion
        img = cv2.filter2D(img, -1, ker)
    img += np.random.default_rng(rng.randint(0, 9999)).normal(0, 3, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    s = long_edge / H0
    if s != 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])  # スマホの JPEG 圧縮
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)


# ---------------------------------------------------------------------------
# 2. 写真用の前処理
# ---------------------------------------------------------------------------

def flatten_light(gray: np.ndarray) -> np.ndarray:
    """照明のムラと影をならす（文字を消した「背景」で割る）。"""
    k = max(15, int(min(gray.shape) / 40) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 2)
    return np.clip(gray.astype(np.float32) / np.maximum(bg, 1) * 240, 0, 255).astype(np.uint8)


def find_markers_photo(flat: np.ndarray):
    """大きさを決め打ちせずに、四隅の黒い正方形を探す。

    塗りつぶされた四角形（中まで黒い）で、ほぼ同じ大きさのものを 4 つ選び、位置で四隅に割り当てる。
    QR の位置検出パターンと解答欄は中が白いので除かれる。戻り値: ({角: (x, y)}, 一辺の画素数)"""
    th = cv2.adaptiveThreshold(flat, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                               max(31, int(min(flat.shape) / 30) | 1), 25)
    # 用紙のふちが外側の輪郭になるので、内側の輪郭も含めて探す
    cnts, _ = cv2.findContours(th, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    min_side = min(flat.shape) / 120
    cands = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area < min_side ** 2:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
        if not 0.7 < rw / max(rh, 1) < 1.43:
            continue
        hull = cv2.convexHull(c)
        if area / max(cv2.contourArea(hull), 1) < 0.9:      # 凹みがない
            continue
        m = np.zeros(th.shape, np.uint8)
        cv2.drawContours(m, [c], -1, 255, -1)
        if cv2.mean(th, mask=m)[0] / 255 < 0.85:              # 中まで黒い
            continue
        approx = cv2.approxPolyDP(hull, 0.08 * cv2.arcLength(hull, True), True)
        if len(approx) != 4:
            continue
        cands.append((cx, cy, np.sqrt(area)))
    if len(cands) < 4:
        return {}, 0.0
    # 一番大きい 4 つに近い大きさのものだけを残す（汚れや文字を除く）
    sides = sorted(s for *_, s in cands)[-4:]
    ref = float(np.median(sides))
    cands = [p for p in cands if 0.7 * ref < p[2] < 1.4 * ref]
    pts = np.float32([(x, y) for x, y, _ in cands])
    s, d = pts.sum(1), pts[:, 0] - pts[:, 1]
    found = {"top_left": pts[s.argmin()], "bottom_right": pts[s.argmax()],
             "top_right": pts[d.argmax()], "bottom_left": pts[d.argmin()]}
    if len({tuple(v) for v in found.values()}) < 4:
        return {}, ref
    return {k: tuple(map(float, v)) for k, v in found.items()}, ref


def blur_score(flat: np.ndarray, found: dict, side: float) -> float:
    """マーカーの縁のくっきり度（0〜1。1 に近いほどくっきり）。手ぶれ・ピンぼけの判定に使う。"""
    vals = []
    for x, y in found.values():
        r = int(side)
        crop = flat[max(0, int(y) - r):int(y) + r, max(0, int(x) - r):int(x) + r].astype(np.float32)
        if crop.size == 0:
            continue
        g = np.abs(np.diff(crop, axis=1)).max() / 255
        vals.append(g)
    return float(np.median(vals)) if vals else 0.0


def rectify_photo(gray: np.ndarray, layout: dict):
    flat = flatten_light(gray)
    found, side = find_markers_photo(flat)
    info = {"markers": len(found), "dpi": round(side / 7 * 25.4), "sharp": 0.0, "frame": 0.0, "reason": ""}
    if len(found) < 4:
        info["reason"] = "四隅のマーカーが写っていない"
        return None, info
    info["sharp"] = round(blur_score(flat, found, side), 2)
    dst = S._marker_targets(layout, WORK_DPI)
    W, H = int(S.mm2px(layout["page"]["w"], WORK_DPI)), int(S.mm2px(layout["page"]["h"], WORK_DPI))
    names = S.CORNERS
    Mx = cv2.getPerspectiveTransform(np.float32([found[n] for n in names]), np.float32([dst[n] for n in names]))
    rect = cv2.warpPerspective(flat, Mx, (W, H), flags=cv2.INTER_AREA, borderValue=255)
    score = max(S.frame_score(rect, layout, WORK_DPI), S.frame_score(cv2.rotate(rect, cv2.ROTATE_180), layout, WORK_DPI))
    info["frame"] = round(score, 3)
    if score < S.FRAME_MIN:
        info["reason"] = "補正後の枠線の位置が合わない"
        return None, info
    return rect, info


# ---------------------------------------------------------------------------
# 3. 条件ごとに試す
# ---------------------------------------------------------------------------

CONDITIONS = [
    ("よい条件（真上から・明るい）", dict(keystone=0.02, rot=2, light=0.95)),
    ("斜めから撮影（台形 12%・回転 8°）", dict(keystone=0.12, rot=8, light=0.9)),
    ("照明ムラ＋手の影", dict(keystone=0.05, rot=3, light=0.6, shadow=True)),
    ("解像度 3000px（約 900 万画素）", dict(keystone=0.05, rot=3, light=0.9, long_edge=3000)),
    ("解像度 2000px（約 400 万画素）", dict(keystone=0.05, rot=3, light=0.9, long_edge=2000)),
    ("解像度 1400px（約 200 万画素）", dict(keystone=0.05, rot=3, light=0.9, long_edge=1400)),
    ("手ぶれ（横に 15px）", dict(keystone=0.05, rot=3, light=0.9, motion=15)),
    ("角が画面からはみ出す", dict(keystone=0.05, rot=3, light=0.9, cut_corner=True)),
]


def main() -> None:
    layouts = json.loads((ROOT / "samples/output/answer_sheet_layout_20q.json").read_text(encoding="utf-8"))
    rng = random.Random(20261204)
    temps = S.make_templates(int(S.mm2px(11, WORK_DPI)))
    n_pages = 6
    pages = []
    for i in range(n_pages):
        layout = layouts[i]
        ans = {b["question"]: rng.choice("1234") if rng.random() > 0.05 else "" for b in layout["answer_boxes"]}
        img = S.render_page(ROOT / "samples/output/answer_sheets.pdf", i + 1, SRC_DPI)
        img = S.write_digits(img, layout, ans, SRC_DPI, rng)
        pages.append((layout, ans, np.asarray(img)))

    print(f"{'条件':<30} 補正  QR   読取の誤り  実効dpi  くっきり度  1枚の処理  今の取込（複合機用）")
    for label, kw in CONDITIONS:
        ok = qr = wrong = cells = 0
        dpis, sharp, ms, old = [], [], [], 0
        reasons = set()
        for layout, ans, page in pages:
            photo = phone_photo(page, rng, **kw)
            t0 = time.perf_counter()
            rect, info = rectify_photo(photo, layout)
            ms.append((time.perf_counter() - t0) * 1000)
            dpis.append(info["dpi"])
            sharp.append(info["sharp"])
            # 比較: 今の取込（写真を 200dpi 相当とみなす）
            old += S.rectify_checked(photo, layout, WORK_DPI)[0] is not None
            if rect is None:
                reasons.add(info["reason"])
                continue
            ok += 1
            text, flipped = S.read_qr_region(rect, layout, WORK_DPI)
            if flipped:
                rect = cv2.rotate(rect, cv2.ROTATE_180)
            qr += text == layout["qr_payload"]
            for b in layout["answer_boxes"]:
                x0, x1 = int(S.mm2px(b["x"] + 1, WORK_DPI)), int(S.mm2px(b["x"] + b["w"] - 1, WORK_DPI))
                y0 = int(rect.shape[0] - S.mm2px(b["y"] + b["h"] - 1, WORK_DPI))
                y1 = int(rect.shape[0] - S.mm2px(b["y"] + 1, WORK_DPI))
                v, _, _ = S.read_cell(rect[y0:y1, x0:x1], temps)
                cells += 1
                wrong += v != ans[b["question"]]
        n = len(pages)
        print(f"{label:<30} {ok}/{n}  {qr}/{n}  {wrong}/{cells:<8}  {int(np.median(dpis)):>5}  {np.median(sharp):>8.2f}"
              f"  {np.median(ms):>6.0f}ms  {old}/{n}" + (f"  （{'・'.join(sorted(reasons))}）" if reasons else ""))


if __name__ == "__main__":
    main()

"""見本: 記入 → スキャン → 読取 → 採点 → 丸つけ済み答案＋個人成績表 を一通り実行する。

使い方（先に tools/generate_sample_pdfs.py を実行しておく）:
    python3 tools/simulate_scan_and_grade.py

見本としての簡略化（本番との違い）:
  - 手書きの代わりに、フォントの数字を少し傾けて記入している。
  - 読取は、数字 1〜4 の字形との照合（テンプレート照合）で行う。本番の手書きには、
    手書き数字で学習した分類モデルが必要。
  - 信頼度の低い欄の「AI 再判定」は行わず、照合の第一候補をそのまま採用する。
一方、位置合わせマーカーによる傾き・向きの補正、QR による受講者の特定、
二重スキャン・未回収の検出、採点、集計、印刷物の生成は本番と同じ考え方で動く。

出力（samples/output/）:
  scan/scanned_batch.pdf     複合機でまとめてスキャンした PDF の見本（順不同・上下逆・二重スキャンを含む）
  scan/rectified/*.jpg       補正後の答案画像（受講者ごと）
  results.json               読取・採点・集計の結果
  graded_results.pdf         丸つけ済み答案＋個人成績表（1 人 2 ページ、名簿順）
"""

from __future__ import annotations

import json
import random
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "samples" / "data"
OUT = ROOT / "samples" / "output"
SCAN = OUT / "scan"
RECT = SCAN / "rectified"

FONT_PATH = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
FONT = "IPAGothic"
pdfmetrics.registerFont(TTFont(FONT, FONT_PATH))

CATS = ["ストラテジ", "マネジメント", "テクノロジ"]
# 3 分野の色（dataviz の既定カテゴリ色の 1〜3 番。全組合せで色覚多様性の検証済み）
CAT_COLOR = {"ストラテジ": "#257de0", "マネジメント": "#e0601c", "テクノロジ": "#009878"}  # 白地で 3:1 以上
# 線種と点の形でも区別する（モノクロ印刷対策）
CAT_DASH = {"ストラテジ": None, "マネジメント": (4, 2), "テクノロジ": (1, 1.6)}
CAT_MARK = {"ストラテジ": "circle", "マネジメント": "square", "テクノロジ": "triangle"}
RED = colors.HexColor("#d0312d")
INK = colors.HexColor("#191919")
SUB = colors.HexColor("#5c5c5c")
RULE = colors.HexColor("#c8c8c8")
GOOD = colors.HexColor("#0a7d1e")
CRIT = colors.HexColor("#c62828")

EXAM = {"IP": "ITパスポート", "FE": "基本情報"}
OVERALL_TARGET = 0.60   # 総合の目安（1000 点中 600 点相当）
CATEGORY_FLOOR = 0.30   # 分野別の下限の目安（1000 点中 300 点相当）


def mm2px(v: float, dpi: int) -> float:
    return v * dpi / 25.4


# ---------------------------------------------------------------------------
# 1. 記入とスキャンのシミュレーション
# ---------------------------------------------------------------------------

def simulate_answers(test, trainees, sim, rng):
    """受講者ごとの記入内容を決める（見本用）。"""
    written = {}
    for tr in trainees:
        if tr["id"] in sim["absent"]:
            continue
        prof = sim["profiles"][tr["id"]]
        ans = {}
        for q in test["questions"]:
            r = rng.random()
            if r < sim["blank_rate"]:
                ans[q["no"]] = ""
            elif rng.random() < prof[q["category"]] * (0.85 if q["exam"] == "FE" else 1.0):  # 基本情報はやや難しい想定
                ans[q["no"]] = str(q["answer"])
            else:
                ans[q["no"]] = str(rng.choice([c for c in (1, 2, 3, 4) if c != q["answer"]]))
        dq = sim.get("double_write", {}).get(tr["id"])
        if dq:
            ans[dq] = "23"
        written[tr["id"]] = ans
    return written


def render_page(pdf: Path, page: int, dpi: int) -> Image.Image:
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-gray", "-r", str(dpi), "-f", str(page), "-l", str(page),
                        "-png", str(pdf), f"{td}/p"], check=True)
        f = next(Path(td).glob("p*.png"))
        return Image.open(f).convert("L").copy()


def write_digits(img: Image.Image, layout: dict, answers: dict, dpi: int, rng) -> Image.Image:
    """解答欄に、鉛筆で書いたような数字を描く。"""
    img = img.copy()
    H = img.height
    for b in layout["answer_boxes"]:
        text = answers.get(b["question"], "")
        if not text:
            continue
        bs = mm2px(b["w"], dpi)
        size = int(bs * (0.62 if len(text) == 1 else 0.5))
        font = ImageFont.truetype(FONT_PATH, size)
        tile = Image.new("LA", (int(bs * 1.6), int(bs * 1.6)), (255, 0))
        d = ImageDraw.Draw(tile)
        shade = rng.randint(45, 85)
        d.text((tile.width / 2, tile.height / 2), text, font=font, fill=(shade, 255),
               anchor="mm", stroke_width=1, stroke_fill=(shade, 255))
        tile = tile.rotate(rng.uniform(-9, 9), resample=Image.BICUBIC)
        cx = mm2px(b["x"] + b["w"] / 2, dpi) + rng.uniform(-0.08, 0.08) * bs
        cy = H - mm2px(b["y"] + b["h"] / 2, dpi) + rng.uniform(-0.08, 0.08) * bs
        img.paste(tile.convert("L"), (int(cx - tile.width / 2), int(cy - tile.height / 2)), tile.split()[1])
    return img


def scan_effect(img: Image.Image, rng, upside_down: bool) -> Image.Image:
    """複合機スキャンらしさ（傾き・ずれ・ノイズ・にじみ）を加える。"""
    angle = rng.uniform(-1.8, 1.8) + (180 if upside_down else 0)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=255,
                     translate=(rng.uniform(-12, 12), rng.uniform(-12, 12)))
    arr = np.asarray(img, dtype=np.float32)
    arr = arr * rng.uniform(0.95, 1.0) + np.random.default_rng(rng.randint(0, 9999)).normal(0, 5, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    return img.filter(ImageFilter.GaussianBlur(0.45))


# ---------------------------------------------------------------------------
# 2. 取込処理（補正・特定・読取）
# ---------------------------------------------------------------------------

CORNERS = ("top_left", "top_right", "bottom_right", "bottom_left")


def find_markers(gray: np.ndarray, dpi: int) -> dict:
    """四隅の位置合わせマーカー（黒く塗りつぶした 7mm の正方形）の中心を探す。

    戻り値: {角の名前: (x, y)}。見つからない角は含めない。
    QR の位置検出パターン（約 4.6mm・中が白抜き）や汚れを拾わないよう、
    大きさ・塗りつぶしの割合・角からの距離で絞り込む。"""
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    expect = mm2px(7, dpi)
    cands = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if not (0.8 * expect < w < 1.25 * expect and 0.8 * expect < h < 1.25 * expect):
            continue
        if th[y:y + h, x:x + w].mean() / 255 < 0.85:  # 実際に黒い画素の割合（白抜きの模様を除く）
            continue
        cands.append((x + w / 2, y + h / 2))
    Hh, Ww = gray.shape
    reach = mm2px(40, dpi)  # 角から 40mm 以内（マーカーの中心は本来 11.5mm）
    corner_xy = {"top_left": (0, 0), "top_right": (Ww, 0), "bottom_right": (Ww, Hh), "bottom_left": (0, Hh)}
    found = {}
    for name, (cx, cy) in corner_xy.items():
        near = [p for p in cands if abs(p[0] - cx) < reach and abs(p[1] - cy) < reach]
        if near:
            found[name] = min(near, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    return found


def _marker_targets(layout: dict, dpi: int) -> dict:
    H = mm2px(layout["page"]["h"], dpi)
    return {mk["name"]: (mm2px(mk["x"] + mk["size"] / 2, dpi), H - mm2px(mk["y"] + mk["size"] / 2, dpi))
            for mk in layout["markers"]}


def _shape_ok(src: dict, dst: dict, names) -> bool:
    """見つけた点の並びが、印刷したマーカーの並びと同じ形か（拡大縮小・回転・少しの傾きは許す）。"""
    ps = [np.float64(src[n]) for n in names]
    pd = [np.float64(dst[n]) for n in names]
    scales = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ds = np.linalg.norm(ps[i] - ps[j])
            dd = np.linalg.norm(pd[i] - pd[j])
            if ds < 1:
                return False  # 同じ点を 2 回使っている
            scales.append(ds / dd)
    s = np.median(scales)
    # 印刷の拡大縮小（「用紙に合わせる」など）は 0.85〜1.15 倍まで。点どうしの距離の比が 2% 以上ずれたら形が違う
    return 0.85 < s < 1.15 and all(abs(x / s - 1) < 0.02 for x in scales)


def frame_score(rect: np.ndarray, layout: dict, dpi: int) -> float:
    """補正後の画像で、印刷した解答欄の枠線が予定の位置にあるかを測る（0〜1）。"""
    H = rect.shape[0]
    band = max(2, int(mm2px(0.4, dpi)))
    scores = []
    for b in layout["answer_boxes"]:
        x0, x1 = int(mm2px(b["x"], dpi)), int(mm2px(b["x"] + b["w"], dpi))
        y0, y1 = int(H - mm2px(b["y"] + b["h"], dpi)), int(H - mm2px(b["y"], dpi))
        edges = [rect[max(0, y0 - band):y0 + band + 1, x0:x1].min(axis=0),   # 上
                 rect[max(0, y1 - band):y1 + band + 1, x0:x1].min(axis=0),   # 下
                 rect[y0:y1, max(0, x0 - band):x0 + band + 1].min(axis=1),   # 左
                 rect[y0:y1, max(0, x1 - band):x1 + band + 1].min(axis=1)]   # 右
        scores.append(float(np.mean([(e < 128).mean() for e in edges])))
    return float(np.median(scores))


FRAME_MIN = 0.8  # 枠線の一致度がこれ未満なら補正に失敗したとみなす


def rectify_checked(gray: np.ndarray, layout: dict, dpi: int):
    """マーカーで用紙の座標にそろえ、結果を検証する。

    戻り値: (補正後の画像 または None, 情報 dict)。
    情報: markers（使ったマーカーの数）、frame（枠線の一致度）、reason（失敗の理由）。
    4 点の形が合わなければ、形の合う 3 点でアフィン変換を試す。
    補正後に枠線が予定の位置になければ失敗とし、読取不能ページとして担当者に回す。"""
    found = find_markers(gray, dpi)
    dst = _marker_targets(layout, dpi)
    W, H = int(mm2px(layout["page"]["w"], dpi)), int(mm2px(layout["page"]["h"], dpi))
    tries = []
    if len(found) == 4 and _shape_ok(found, dst, CORNERS):
        tries.append(CORNERS)
    if len(found) >= 3:
        tries += [t for t in ((a, b, c) for a, b, c in
                              [CORNERS[:3], CORNERS[1:], (CORNERS[2], CORNERS[3], CORNERS[0]), (CORNERS[3], CORNERS[0], CORNERS[1])])
                  if all(n in found for n in t) and _shape_ok(found, dst, t)]
    best = (None, {"markers": len(found), "frame": 0.0, "reason": "マーカーが 3 つ未満、または配置が用紙と合わない"})
    for names in tries:
        src = np.float32([found[n] for n in names])
        dpts = np.float32([dst[n] for n in names])
        if len(names) == 4:
            img = cv2.warpPerspective(gray, cv2.getPerspectiveTransform(src, dpts), (W, H), borderValue=255)
        else:
            img = cv2.warpAffine(gray, cv2.getAffineTransform(src, dpts), (W, H), borderValue=255)
        # 上下逆のページは、マーカーの配置が対称なので逆さのまま補正される。枠線は両方の向きで確かめる
        score = max(frame_score(img, layout, dpi), frame_score(cv2.rotate(img, cv2.ROTATE_180), layout, dpi))
        if score >= FRAME_MIN:
            return img, {"markers": len(names), "frame": round(score, 3), "reason": ""}
        if score > best[1]["frame"]:
            best = (None, {"markers": len(names), "frame": round(score, 3), "reason": "補正後の枠線の位置が合わない"})
    return best


def rectify(gray: np.ndarray, layout: dict, dpi: int):
    return rectify_checked(gray, layout, dpi)[0]


def read_qr(img: np.ndarray):
    det = cv2.QRCodeDetector()
    text, pts, _ = det.detectAndDecode(img)
    return (text or None), pts


def read_qr_region(rect: np.ndarray, layout: dict, dpi: int):
    """補正後の画像から、QR があるはずの位置だけを切り出して読む。
    戻り値: (QR の内容, 上下逆か)。正位置なら右上、上下逆なら左下に QR がある。"""
    H, W = rect.shape
    q, pad = layout["qr"], 5
    x0, x1 = mm2px(q["x"] - pad, dpi), mm2px(q["x"] + q["size"] + pad, dpi)
    y0, y1 = H - mm2px(q["y"] + q["size"] + pad, dpi), H - mm2px(q["y"] - pad, dpi)
    regions = [(False, rect[int(y0):int(y1), int(x0):int(x1)]),
               (True, cv2.rotate(rect, cv2.ROTATE_180)[int(y0):int(y1), int(x0):int(x1)])]
    for flipped, crop in regions:
        big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        _, bw = cv2.threshold(big, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        for cand in (crop, big, bw):
            text, _ = read_qr(cand)
            if text:
                return text, flipped
    return None, False


def make_templates(box_px: int):
    font = ImageFont.truetype(FONT_PATH, int(box_px * 0.62))
    temps = {}
    for dgt in "1234":
        arr = []
        for ang in range(-10, 11, 2):
            t = Image.new("L", (box_px * 2, box_px * 2), 255)
            ImageDraw.Draw(t).text((box_px, box_px), dgt, font=font, fill=0, anchor="mm", stroke_width=1, stroke_fill=0)
            t = t.rotate(ang, resample=Image.BICUBIC, fillcolor=255)
            arr.append(normalize_glyph(np.asarray(t)))
        temps[dgt] = [a for a in arr if a is not None]
    return temps


def normalize_glyph(cell: np.ndarray):
    _, th = cv2.threshold(cell, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    ys, xs = np.nonzero(th)
    if len(xs) == 0:
        return None
    g = th[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = g.shape
    s = max(h, w)
    pad = np.zeros((s, s), np.uint8)
    pad[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = g
    return cv2.resize(pad, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)


def read_cell(cell: np.ndarray, temps):
    """1 欄を読む。戻り値: (読取値, 信頼度, 種別)。種別は blank / digit / multiple。"""
    _, th = cv2.threshold(cell, 160, 255, cv2.THRESH_BINARY_INV)
    ink = th.mean() / 255
    if ink < 0.008:
        return "", 0.99, "blank"
    ys, xs = np.nonzero(th)
    w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    # 大きなインクの塊が横に 2 つ以上ある、または横長 → 複数の数字が書かれている
    n, _, stats, _ = cv2.connectedComponentsWithStats(th)
    big = [st for st in stats[1:] if st[cv2.CC_STAT_AREA] > 0.15 * th.sum() / 255]
    if len(big) >= 2 or w > h * 1.25:
        return "複数", 0.55, "multiple"
    g = normalize_glyph(cell)
    scores = {}
    for dgt, ts in temps.items():
        scores[dgt] = max(float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0][0]) for t in ts)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    (best, s1), (_, s2) = ranked[0], ranked[1]
    conf = max(0.0, min(0.999, s1 - max(0.0, s2 - 0.5) * 0.5))
    return best, round(conf, 3), "digit"


# ---------------------------------------------------------------------------
# 3. 採点・集計
# ---------------------------------------------------------------------------

def grade(test, answers):
    by_cat = {c: {"correct": 0, "total": 0} for c in CATS}
    by_sub = {}
    by_exam = {}
    rows = []
    for q in test["questions"]:
        a = answers[q["no"]]
        ok = a["value"] == str(q["answer"])
        rows.append({**a, "q": q["no"], "answer": q["answer"], "correct": ok,
                     "category": q["category"], "subcategory": q["subcategory"], "exam": q["exam"]})
        by_exam.setdefault(q["exam"], {"correct": 0, "total": 0})
        by_exam[q["exam"]]["total"] += 1
        by_exam[q["exam"]]["correct"] += ok
        by_cat[q["category"]]["total"] += 1
        by_cat[q["category"]]["correct"] += ok
        key = f"{q['category']}|{q['subcategory']}"
        by_sub.setdefault(key, {"category": q["category"], "subcategory": q["subcategory"], "correct": 0, "total": 0})
        by_sub[key]["total"] += 1
        by_sub[key]["correct"] += ok
    total = sum(r["correct"] for r in rows)
    return {"answers": rows, "score": total, "n": len(rows),
            "by_category": by_cat, "by_subcategory": list(by_sub.values()), "by_exam": by_exam}


def fake_history(trainee_id, profile, sessions, rng):
    """過去のテスト回の分野別正答率（見本用）。今回より少し低めから徐々に近づける。"""
    out = []
    for i, name in enumerate(sessions):
        lag = (len(sessions) - i) * 0.07
        out.append({"session": name, **{c: round(max(0.05, min(1, profile[c] - lag + rng.uniform(-0.1, 0.1))), 2) for c in CATS}})
    return out


# ---------------------------------------------------------------------------
# 4. 印刷物（丸つけ済み答案＋個人成績表）
# ---------------------------------------------------------------------------

def fit(text: str, width: float, size: float) -> str:
    """幅に収まるように末尾を「…」で切る。"""
    if pdfmetrics.stringWidth(text, FONT, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", FONT, size) > width:
        text = text[:-1]
    return text + "…"


def pct(c, n):
    return 0 if n == 0 else round(100 * c / n)


def draw_graded_sheet(c: canvas.Canvas, img_path: Path, layout: dict, res: dict, trainee: dict, ts: dict):
    c.drawImage(ImageReader(str(img_path)), 0, 0, width=210 * mm, height=297 * mm)

    # 記入方法の枠の上に採点結果を重ねる
    c.setFillColor(colors.white)
    c.setStrokeColor(RED)
    c.setLineWidth(1.2)
    c.rect(20 * mm, 199 * mm, 170 * mm, 30 * mm, stroke=1, fill=1)
    c.setFillColor(RED)
    c.setFont(FONT, 9)
    c.drawString(24 * mm, 223 * mm, "採点結果")
    c.setFont(FONT, 26)
    c.drawString(24 * mm, 209 * mm, f"{res['score']}")
    sw = pdfmetrics.stringWidth(f"{res['score']}", FONT, 26)
    c.setFont(FONT, 12)
    c.drawString(24 * mm + sw + 2, 209 * mm, f"/ {res['n']} 問")
    c.setFont(FONT, 9)
    c.drawString(24 * mm, 203 * mm, f"正答率 {pct(res['score'], res['n'])}%")
    c.setFillColor(INK)
    c.setFont(FONT, 9)
    for i, cat in enumerate(CATS):
        v = res["by_category"][cat]
        y = (222 - i * 6.5) * mm
        c.drawString(72 * mm, y, cat)
        c.drawRightString(118 * mm, y, f"{v['correct']} / {v['total']}　{pct(v['correct'], v['total'])}%")
    c.setFillColor(SUB)
    c.setFont(FONT, 7.5)
    c.drawString(72 * mm, 202.5 * mm, "　".join(f"{EXAM[k]} {v['correct']}/{v['total']}" for k, v in res["by_exam"].items()))
    c.setFont(FONT, 7.5)
    c.drawString(128 * mm, 222 * mm, "○ 正解　× 不正解（赤い札が正解）")
    c.drawString(128 * mm, 217.5 * mm, "「読取」はアプリが読み取った解答です。")
    c.drawString(128 * mm, 211 * mm, "丸つけが違っていたら")
    c.drawString(128 * mm, 206.5 * mm, "担当者に申し出てください。")
    c.drawString(128 * mm, 201.5 * mm, "詳しい分析は裏面の成績表へ")

    boxes = {b["question"]: b for b in layout["answer_boxes"]}
    for a in res["answers"]:
        b = boxes[a["q"]]
        x, y, w, h = b["x"], b["y"], b["w"], b["h"]
        cx, cy = (x + w / 2) * mm, (y + h / 2) * mm
        gap = (b.get("cell_h", h + 5) - h) / 2  # 上下の欄との間隔
        out = min(2.2, gap + 0.3)  # 100 問用の小さな枠では ○× を小さくし、上下の欄と重ねない
        c.setStrokeColor(RED)
        if a["correct"]:
            c.setLineWidth(1.6 if w >= 9 else 1.2)
            c.circle(cx, cy, min(w * 0.64, h / 2 + gap - 0.3) * mm, stroke=1, fill=0)
        else:
            # × は中央を空けて四隅だけに描き、本人の筆跡（枠の中央）を隠さない（レビュー指摘 D-3）
            c.setLineWidth(1.8 if w >= 9 else 1.3)
            for (x0, y0, x1, y1) in x_mark_segments(x, y, w, h, out=out):
                c.line(x0 * mm, y0 * mm, x1 * mm, y1 * mm)
        draw_note(c, x + w + out + 0.6, cy, a, small=w < 9)


def draw_note(c: canvas.Canvas, x: float, cy: float, a: dict, small: bool):
    """枠の右隣に、読み取った解答（灰色の文字）と正解（赤の札）を書く。白黒で印刷しても形で区別できる。"""
    fs = 5.8 if small else 7
    read = {"": "無解答"}.get(a["value"], a["value"])
    c.setFillColor(SUB)
    c.setFont(FONT, fs)
    if a["correct"]:
        c.drawString(x * mm, cy - fs * 0.35, f"読取 {read}")
        return
    c.drawString(x * mm, cy + 0.5 * mm, f"読取 {read}")
    label = f"正解 {a['answer']}"
    tw = pdfmetrics.stringWidth(label, FONT, fs)
    th = fs * 1.25
    top = cy - 0.3 * mm
    c.setFillColor(RED)
    c.roundRect(x * mm - 0.8, top - th, tw + 2.4, th, 1.2, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.drawString(x * mm + 0.4, top - th + fs * 0.28, label)


def x_mark_segments(x: float, y: float, w: float, h: float, out: float = 2.2, inner: float = 0.24):
    """中央を空けた × の 4 本の線分（mm）。枠の角の外側 out mm から、枠の内側 inner の割合までを結ぶ。"""
    segs = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        ox = x - out if sx < 0 else x + w + out
        oy = y - out if sy < 0 else y + h + out
        ix = x + w * inner if sx < 0 else x + w * (1 - inner)
        iy = y + h * inner if sy < 0 else y + h * (1 - inner)
        segs.append((ox, oy, ix, iy))
    return segs


def marker(c, kind, x, y, r=1.5 * mm):
    if kind == "circle":
        c.circle(x, y, r, stroke=1, fill=1)
    elif kind == "square":
        c.rect(x - r, y - r, 2 * r, 2 * r, stroke=1, fill=1)
    else:
        p = c.beginPath()
        p.moveTo(x, y + r * 1.15)
        p.lineTo(x - r * 1.1, y - r * 0.8)
        p.lineTo(x + r * 1.1, y - r * 0.8)
        p.close()
        c.drawPath(p, stroke=1, fill=1)


def draw_report(c: canvas.Canvas, res: dict, trainee: dict, ts: dict, test: dict, history: list):
    L, R = 18 * mm, 192 * mm
    # --- 見出し ---
    c.setFillColor(INK)
    c.setFont(FONT, 18)
    c.drawString(L, 278 * mm, "個人成績表")
    c.setFont(FONT, 9)
    c.setFillColor(SUB)
    c.drawString(L, 271.5 * mm, f"{ts['title']}　実施日 {ts['date']}")
    c.setFillColor(INK)
    c.setFont(FONT, 13)
    c.drawRightString(R, 278 * mm, trainee["name"])
    c.setFont(FONT, 8.5)
    c.setFillColor(SUB)
    c.drawRightString(R, 271.5 * mm, f"社員番号 {trainee['employee_no']}　{trainee['cohort']}")
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.line(L, 268 * mm, R, 268 * mm)

    # --- 総合 ---
    rate = res["score"] / res["n"]
    c.setFillColor(SUB)
    c.setFont(FONT, 9)
    c.drawString(L, 261 * mm, "総合")
    c.setFillColor(INK)
    c.setFont(FONT, 30)
    c.drawString(L, 248 * mm, f"{round(rate * 100)}%")
    c.setFont(FONT, 10)
    c.drawString(L, 242 * mm, f"{res['score']} / {res['n']} 問 正解")
    ok = rate >= OVERALL_TARGET
    c.setFillColor(GOOD if ok else CRIT)
    c.setFont(FONT, 8.5)
    c.drawString(L, 236 * mm, "● 総合の目安 60% に到達" if ok else "▲ 総合の目安 60% 未満")
    if not ok:
        c.drawString(L + 3.5 * mm, 231.5 * mm, f"あと {max(0, round(OVERALL_TARGET * res['n']) - res['score'])} 問で到達")
    # 試験別（混合出題のとき）
    c.setFont(FONT, 8.5)
    for i, (k, v) in enumerate(res["by_exam"].items()):
        y = (224.5 - i * 4.6) * mm
        c.setFillColor(SUB)
        c.drawString(L, y, EXAM[k])
        c.setFillColor(INK)
        c.drawRightString(L + 44 * mm, y, f"{pct(v['correct'], v['total'])}%（{v['correct']}/{v['total']}）")

    # --- 3 分野の棒グラフ（横棒、目安の線つき） ---
    gx0, gx1 = 90 * mm, 158 * mm
    c.setFillColor(INK)
    c.setFont(FONT, 10)
    c.drawString(66 * mm, 261 * mm, "分野別の正答率")
    rows_y = [252, 244, 236]
    for cat, yy in zip(CATS, rows_y):
        v = res["by_category"][cat]
        r_ = v["correct"] / v["total"] if v["total"] else 0
        y = yy * mm
        c.setFillColor(INK)
        c.setFont(FONT, 9)
        c.drawString(66 * mm, y + 0.8 * mm, cat)
        c.setFillColor(colors.HexColor("#eeeeee"))
        c.rect(gx0, y - 0.5 * mm, gx1 - gx0, 4 * mm, stroke=0, fill=1)
        if r_ > 0:
            c.setFillColor(colors.HexColor(CAT_COLOR[cat]))
            c.roundRect(gx0, y - 0.5 * mm, (gx1 - gx0) * r_, 4 * mm, 1 * mm, stroke=0, fill=1)
        low = r_ < CATEGORY_FLOOR
        c.setFillColor(CRIT if low else INK)
        c.setFont(FONT, 9)
        c.drawRightString(R - 14 * mm, y + 0.8 * mm, f"{'▲ ' if low else ''}{round(r_ * 100)}%")
        c.setFillColor(SUB)
        c.setFont(FONT, 7.5)
        c.drawRightString(R, y + 0.8 * mm, f"{v['correct']}/{v['total']} 問")
    # 分野には下限の目安（30%）の線だけを引く（60% の線は「各分野 60% が必要」と誤解されるため）
    for th, lab in ((CATEGORY_FLOOR, "下限の目安 30%"),):
        x = gx0 + (gx1 - gx0) * th
        c.setStrokeColor(INK)
        c.setLineWidth(0.6)
        c.setDash(2, 1.5)
        c.line(x, 233.5 * mm, x, 257.5 * mm)
        c.setDash()
        c.setFillColor(SUB)
        c.setFont(FONT, 6.5)
        c.drawCentredString(x, 230.5 * mm, lab)
    c.setFillColor(CRIT)
    c.setFont(FONT, 6.5)
    c.drawRightString(R, 230.5 * mm, "▲ 下限の目安未満")

    # --- 推移（折れ線） ---
    top = 211
    c.setFillColor(INK)
    c.setFont(FONT, 10)
    c.drawString(L, top * mm, "分野別の正答率の推移")
    px0, px1, py0, py1 = L + 10 * mm, 150 * mm, (top - 52) * mm, (top - 6) * mm
    series = history + [{"session": "今回", **{cat: res["by_category"][cat]["correct"] / res["by_category"][cat]["total"] for cat in CATS}}]
    n = len(series)
    c.setLineWidth(0.4)
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        y = py0 + (py1 - py0) * t
        c.setStrokeColor(RULE)
        c.line(px0, y, px1, y)
        c.setFillColor(SUB)
        c.setFont(FONT, 7)
        c.drawRightString(px0 - 2 * mm, y - 1 * mm, f"{int(t * 100)}%")
    yfl = py0 + (py1 - py0) * CATEGORY_FLOOR
    c.setStrokeColor(INK)
    c.setDash(2, 1.5)
    c.setLineWidth(0.6)
    c.line(px0, yfl, px1, yfl)
    c.setDash()
    c.setFillColor(SUB)
    c.setFont(FONT, 6.5)
    c.drawString(px0 + 1 * mm, yfl + 1 * mm, "下限の目安 30%")
    xs = [px0 + (px1 - px0) * (i + 0.5) / n for i in range(n)]
    for i, s in enumerate(series):
        c.setFillColor(SUB)
        c.setFont(FONT, 7.5)
        c.drawCentredString(xs[i], py0 - 5 * mm, s["session"])
    ends = []
    for cat in CATS:
        col = colors.HexColor(CAT_COLOR[cat])
        ys = [py0 + (py1 - py0) * s[cat] for s in series]
        c.setStrokeColor(col)
        c.setLineWidth(1.6)
        if CAT_DASH[cat]:
            c.setDash(*CAT_DASH[cat])
        p = c.beginPath()
        p.moveTo(xs[0], ys[0])
        for x, y in zip(xs[1:], ys[1:]):
            p.lineTo(x, y)
        c.drawPath(p, stroke=1, fill=0)
        c.setDash()
        c.setFillColor(col)
        c.setStrokeColor(colors.white)
        c.setLineWidth(0.8)
        for x, y in zip(xs, ys):
            marker(c, CAT_MARK[cat], x, y)
        ends.append([ys[-1], cat])
    # 線の右端に分野名を直接ラベル（重ならないように間隔を空ける）
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 4 * mm)
    for y, cat in ends:
        last = series[-1][cat]
        c.setFillColor(INK)
        c.setFont(FONT, 8)
        c.drawString(xs[-1] + 4 * mm, y - 1 * mm, f"{cat} {round(last * 100)}%")
    # 凡例
    lx = 158 * mm
    for i, cat in enumerate(CATS):
        y = (top - 12 - i * 6) * mm
        c.setStrokeColor(colors.HexColor(CAT_COLOR[cat]))
        c.setLineWidth(1.6)
        if CAT_DASH[cat]:
            c.setDash(*CAT_DASH[cat])
        c.line(lx, y + 1 * mm, lx + 8 * mm, y + 1 * mm)
        c.setDash()
        c.setFillColor(colors.HexColor(CAT_COLOR[cat]))
        c.setStrokeColor(colors.white)
        marker(c, CAT_MARK[cat], lx + 4 * mm, y + 1 * mm, 1.2 * mm)
        c.setFillColor(INK)
        c.setFont(FONT, 8)
        c.drawString(lx + 10 * mm, y, cat)

    # --- 中分類別 ---
    top2 = 145
    c.setFillColor(INK)
    c.setFont(FONT, 10)
    c.drawString(L, top2 * mm, "中分類別の正答数")
    c.setFillColor(SUB)
    c.setFont(FONT, 7)
    c.drawRightString(R, top2 * mm, "▲ 最も正答率の低い中分類")
    subs = sorted(res["by_subcategory"], key=lambda s: (CATS.index(s["category"]), s["subcategory"]))
    weakest = min(subs, key=lambda s: (s["correct"] / s["total"], -s["total"]))
    y = (top2 - 7) * mm
    half = (len(subs) + 1) // 2
    for i, s in enumerate(subs):
        col = 0 if i < half else 1
        yy = y - (i % half) * 5.2 * mm
        x0 = L + col * 88 * mm
        is_weak = s is weakest
        c.setFillColor(CRIT if is_weak else INK)
        c.setFont(FONT, 8.5)
        name = f"{'▲ ' if is_weak else ''}{s['category']}／{s['subcategory']}"
        c.drawString(x0, yy, fit(name, 68 * mm, 8.5))
        c.drawRightString(x0 + 80 * mm, yy, f"{s['correct']} / {s['total']}")
    y_after = y - half * 5.2 * mm

    # --- 次に学ぶこと ---
    yb = y_after - 4 * mm
    weak_cat = min(CATS, key=lambda cat: res["by_category"][cat]["correct"] / res["by_category"][cat]["total"])
    c.setFillColor(colors.HexColor("#f2f2f2"))
    c.rect(L, yb - 13 * mm, R - L, 13 * mm, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont(FONT, 9.5)
    c.drawString(L + 3 * mm, yb - 5 * mm, "次に重点的に学ぶこと")
    c.setFont(FONT, 9)
    c.drawString(L + 3 * mm, yb - 10.5 * mm,
                 f"{weak_cat}（特に「{weakest['subcategory']}」）。間違えた問題を解き直し、同じ分野の問題を続けて解きましょう。")

    # --- 誤答一覧 ---
    yt = yb - 21 * mm
    wrong = [a for a in res["answers"] if not a["correct"]]
    c.setFillColor(INK)
    c.setFont(FONT, 10)
    c.drawString(L, yt, f"間違えた問題（{len(wrong)} 問）")
    c.setFillColor(SUB)
    c.setFont(FONT, 7)
    c.drawRightString(R, yt, "IP＝ITパスポート　FE＝基本情報")
    cols_x = [L, L + 10 * mm, L + 25 * mm, L + 44 * mm, L + 84 * mm, L + 96 * mm, L + 107 * mm]
    heads = ["問", "試験・年度", "分野", "中分類", "あなた", "正解", "問題の要旨"]
    yy = yt - 6 * mm
    c.setFont(FONT, 7.5)
    c.setFillColor(SUB)
    for x, h in zip(cols_x, heads):
        c.drawString(x, yy, h)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.4)
    c.line(L, yy - 1.5 * mm, R, yy - 1.5 * mm)
    qmap = {q["no"]: q for q in test["questions"]}
    room = int((yy - 26 * mm) / (5.2 * mm))  # 注記の上までに入る行数
    shown = wrong if len(wrong) <= room else wrong[:room - 1]
    for a in shown:
        yy -= 5.2 * mm
        q = qmap[a["q"]]
        mine = {"": "無解答", "複数": "複数"}.get(a["value"], a["value"])
        summary = fit(q["text"].split("\n")[0], R - cols_x[6], 8)
        sub = fit(q["subcategory"], cols_x[4] - cols_x[3] - 2 * mm, 8)
        c.setFillColor(INK)
        c.setFont(FONT, 8)
        for x, v in zip(cols_x, [f"問{a['q']}", f"{q['exam']}・{q['year']}", q["category"], sub, mine, str(q["answer"]), summary]):
            c.drawString(x, yy, v)
    if len(shown) < len(wrong):
        c.setFillColor(SUB)
        c.setFont(FONT, 8)
        c.drawString(L, yy - 5.2 * mm, f"ほか {len(wrong) - len(shown)} 問。すべての問題の正誤は、表面の丸つけ済み答案で確認できます。")

    # --- 注記 ---
    c.setFillColor(SUB)
    c.setFont(FONT, 6.8)
    c.drawString(L, 17.5 * mm, "※ 目安は IT パスポート試験の合格基準（総合 600 点、分野別 300 点／各 1000 点満点）を正答率に置き換えた参考値です。")
    c.drawString(L, 14 * mm, "　 本番は IRT 方式のため、正答率と得点は一致しません。")
    c.drawString(L, 10.5 * mm, "※ 見本データです（オリジナル問題・架空の受講者）。前回までの推移は見本用に作成した値です。")


# ---------------------------------------------------------------------------

def main():
    test = json.loads((DATA / "sample_test.json").read_text(encoding="utf-8"))
    trainees = json.loads((DATA / "trainees.json").read_text(encoding="utf-8"))
    sim = json.loads((DATA / "simulation.json").read_text(encoding="utf-8"))
    layouts = {l["sheet_id"]: l for l in json.loads((OUT / "answer_sheet_layout_20q.json").read_text(encoding="utf-8"))}
    ts = test["test_session"]
    dpi = sim["dpi"]
    rng = random.Random(sim["seed"])
    RECT.mkdir(parents=True, exist_ok=True)
    trainee_by_id = {t["id"]: t for t in trainees}

    # --- 記入 → スキャン ---
    written = simulate_answers(test, trainees, sim, rng)
    pages = []
    for idx, tr in enumerate(trainees, 1):
        if tr["id"] not in written:
            continue
        sheet_id = f"{ts['id']}-{tr['id']}"
        img = render_page(OUT / "answer_sheets.pdf", idx, dpi)
        img = write_digits(img, layouts[sheet_id], written[tr["id"]], dpi, rng)
        copies = 2 if tr["id"] in sim["scanned_twice"] else 1
        for _ in range(copies):
            pages.append(scan_effect(img, rng, tr["id"] in sim["upside_down"]))
    rng.shuffle(pages)
    batch = SCAN / "scanned_batch.pdf"
    bc = canvas.Canvas(str(batch), pagesize=A4)
    bc.setTitle("複合機でまとめてスキャンした PDF（見本）")
    with tempfile.TemporaryDirectory() as td:
        for i, pg in enumerate(pages):
            f = Path(td) / f"{i}.jpg"
            pg.save(f, quality=65)
            bc.drawImage(str(f), 0, 0, width=210 * mm, height=297 * mm)
            bc.showPage()
        bc.save()

    # --- 取込処理 ---
    box_px = int(mm2px(11, dpi))
    temps = make_templates(box_px)
    any_layout = next(iter(layouts.values()))
    seen, sheets, log = {}, {}, []
    for pno, page in enumerate(pages, 1):
        gray = np.asarray(page)
        rect, info = rectify_checked(gray, any_layout, dpi)
        entry = {"page": pno, "status": "", "rotated180": False, "markers": info["markers"], "frame": info["frame"]}
        if rect is None:
            entry["status"] = "unreadable"
            entry["reason"] = info["reason"]
            log.append(entry)
            continue
        text, flipped = read_qr_region(rect, any_layout, dpi)
        if flipped:
            rect = cv2.rotate(rect, cv2.ROTATE_180)
            entry["rotated180"] = True
        if not text:
            entry["status"] = "unreadable"
            log.append(entry)
            continue
        _, ts_id, tr_id, sheet_id = text.split("|")
        entry.update({"sheet_id": sheet_id, "trainee_id": tr_id})
        if sheet_id in seen:
            entry["status"] = "duplicate"
            entry["duplicate_of_page"] = seen[sheet_id]
            log.append(entry)
            continue
        seen[sheet_id] = pno
        entry["status"] = "ok"
        log.append(entry)
        out_png = RECT / f"{sheet_id}.jpg"
        # 印刷・画面表示用には 150dpi に縮小して保存（読取は元の解像度で行う）
        small = cv2.resize(rect, None, fx=150 / dpi, fy=150 / dpi, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(out_png), small, [cv2.IMWRITE_JPEG_QUALITY, 75])
        layout = layouts[sheet_id]
        answers = {}
        for b in layout["answer_boxes"]:
            inset = 1.0
            x0 = int(mm2px(b["x"] + inset, dpi))
            x1 = int(mm2px(b["x"] + b["w"] - inset, dpi))
            y0 = int(rect.shape[0] - mm2px(b["y"] + b["h"] - inset, dpi))
            y1 = int(rect.shape[0] - mm2px(b["y"] + inset, dpi))
            value, conf, kind = read_cell(rect[y0:y1, x0:x1], temps)
            low = kind == "multiple" or conf < 0.80
            answers[b["question"]] = {"value": value, "confidence": conf, "kind": kind,
                                      "method": "low_confidence" if low else "auto",
                                      "written": written[tr_id][b["question"]]}
        sheets[tr_id] = {"trainee_id": tr_id, "sheet_id": sheet_id, "scan_page": pno,
                         "rotated180": entry["rotated180"], "image": str(out_png.relative_to(OUT)),
                         **grade(test, answers)}

    absent = [t["id"] for t in trainees if t["id"] not in sheets]
    history = {t["id"]: fake_history(t["id"], sim["profiles"][t["id"]], sim["past_sessions"], rng) for t in trainees}

    # 読取精度（見本の記入内容と比較）
    cells = [a for s in sheets.values() for a in s["answers"]]
    misread = [a for a in cells if a["value"] != (a["written"] if a["written"] != "23" else "複数")]
    results = {
        "test_session": ts,
        "questions": test["questions"],
        "trainees": trainees,
        "scan_batch": {"file": "scan/scanned_batch.pdf", "pages": len(pages), "log": log,
                       "recognized": len(sheets), "absent": absent,
                       "duplicates": [e for e in log if e["status"] == "duplicate"],
                       "unreadable": [e for e in log if e["status"] == "unreadable"],
                       "rotated180": sum(1 for e in log if e.get("rotated180") and e["status"] == "ok")},
        "ocr_check": {"cells": len(cells), "misread": len(misread),
                      "low_confidence": sum(1 for a in cells if a["method"] == "low_confidence")},
        "history": history,
        "sheets": [sheets[t["id"]] for t in trainees if t["id"] in sheets],
    }
    (OUT / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    # --- 印刷物（名簿順、1 人 2 ページ） ---
    c = canvas.Canvas(str(OUT / "graded_results.pdf"), pagesize=A4)
    c.setTitle(f"{ts['title']} 丸つけ済み答案・個人成績表")
    for t in trainees:
        if t["id"] not in sheets:
            continue
        s = sheets[t["id"]]
        draw_graded_sheet(c, OUT / s["image"], layouts[s["sheet_id"]], s, t, ts)
        c.showPage()
        draw_report(c, s, t, ts, test, history[t["id"]])
        c.showPage()
    c.save()

    sample_100q(test, trainees[0], sim, history[trainees[0]["id"]], dpi)

    print(f"pages scanned: {len(pages)}  recognized: {len(sheets)}  absent: {absent}")
    print("duplicates:", [(e['page'], e['sheet_id']) for e in results['scan_batch']['duplicates']])
    print("rotated180:", results["scan_batch"]["rotated180"], " unreadable:", len(results["scan_batch"]["unreadable"]))
    print("ocr:", results["ocr_check"])
    for s in results["sheets"]:
        bc = s["by_category"]
        print(trainee_by_id[s["trainee_id"]]["name"], s["score"], {k: f"{v['correct']}/{v['total']}" for k, v in bc.items()})


def sample_100q(test, trainee, sim, history, dpi):
    """100 問用の丸つけ見本（1 人分）。小さな枠（6.7mm）でも ○×・注記が隣と重ならないかを確かめる。
    問題は見本の問題を繰り返して 100 問にしたもの（レイアウト確認用）。"""
    rng = random.Random(sim["seed"] + 100)
    base = test["questions"]
    qs = [{**base[i % len(base)], "no": i + 1, "answer": rng.randint(1, 4)} for i in range(100)]
    t100 = {**test, "questions": qs}
    layout = json.loads((OUT / "answer_sheet_layout_100q.json").read_text(encoding="utf-8"))[0]
    prof = sim["profiles"][trainee["id"]]
    written = {}
    for q in qs:
        r = rng.random()
        written[q["no"]] = ("" if r < 0.04 else str(q["answer"]) if rng.random() < prof[q["category"]]
                            else str(rng.choice([c for c in (1, 2, 3, 4) if c != q["answer"]])))
    written[37] = "23"
    img = write_digits(render_page(OUT / "answer_sheet_100q.pdf", 1, dpi), layout, written, dpi, rng)
    gray = np.asarray(scan_effect(img, rng, False))
    rect, info = rectify_checked(gray, layout, dpi)
    if rect is None:
        print("100q sample: rectify failed", info)
        return
    temps = make_templates(int(mm2px(layout["answer_boxes"][0]["w"], dpi)))
    answers = {}
    for b in layout["answer_boxes"]:
        inset = 0.7
        x0, x1 = int(mm2px(b["x"] + inset, dpi)), int(mm2px(b["x"] + b["w"] - inset, dpi))
        y0 = int(rect.shape[0] - mm2px(b["y"] + b["h"] - inset, dpi))
        y1 = int(rect.shape[0] - mm2px(b["y"] + inset, dpi))
        value, conf, kind = read_cell(rect[y0:y1, x0:x1], temps)
        answers[b["question"]] = {"value": value, "confidence": conf, "kind": kind,
                                  "method": "low_confidence" if kind == "multiple" or conf < 0.8 else "auto",
                                  "written": written[b["question"]]}
    res = grade(t100, answers)
    out_img = SCAN / "rectified_100q.jpg"
    cv2.imwrite(str(out_img), cv2.resize(rect, None, fx=150 / dpi, fy=150 / dpi, interpolation=cv2.INTER_AREA),
                [cv2.IMWRITE_JPEG_QUALITY, 75])
    ts = {**test["test_session"], "title": "IT パスポート・基本情報 混合テスト（100 問・レイアウト見本）"}
    c = canvas.Canvas(str(OUT / "graded_sample_100q.pdf"), pagesize=A4)
    c.setTitle("丸つけ済み答案（100 問の見本）")
    draw_graded_sheet(c, out_img, layout, res, trainee, ts)
    c.showPage()
    draw_report(c, res, trainee, ts, t100, history)
    c.showPage()
    c.save()
    mis = sum(1 for a in res["answers"] if a["value"] != (a["written"] if a["written"] != "23" else "複数"))
    print(f"100q sample: score {res['score']}/100  misread {mis}  frame {info['frame']}")


if __name__ == "__main__":
    main()

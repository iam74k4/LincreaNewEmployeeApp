"""丸つけ済み答案（表）と個人成績表（裏）。両面印刷で 1 人 1 枚。

分野は、テスト回で選んだ体系（現行・新制度）のものを使う。色だけに頼らず、線の形と印の形でも区別する。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from examcore.analytics import FLOOR, TARGET
from examcore.grading import Graded

from .fonts import register

RED = colors.HexColor("#d0312d")
INK = colors.HexColor("#191919")
SUB = colors.HexColor("#5c5c5c")
RULE = colors.HexColor("#c8c8c8")
GOOD = colors.HexColor("#0a7d1e")
CRIT = colors.HexColor("#c62828")
PALETTE = ["#257de0", "#e0601c", "#009878", "#8a4fd0"]  # 白地で 3:1 以上
DASHES = [None, (4, 2), (1, 1.6), (6, 2, 1, 2)]
MARKS = ["circle", "square", "triangle", "circle"]
EXAM = {"IP": "ITパスポート", "FE": "基本情報"}


@dataclass
class ReportRow:
    """成績表の 1 問分。"""
    q: int
    value: str
    correct: bool
    answer: str     # 表示用（"2"、"2,4"、"全員正解"）
    category: str
    source: str     # 出典（短い形）
    summary: str    # 問題の要旨（本文がない IPA の問題は空）


def pct(c: int, n: int) -> int:
    return 0 if n == 0 else round(100 * c / n)


def _fit(text: str, width: float, font: str, size: float) -> str:
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text + "…"


def x_mark_segments(x, y, w, h, out=2.2, inner=0.24):
    segs = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        ox = x - out if sx < 0 else x + w + out
        oy = y - out if sy < 0 else y + h + out
        ix = x + w * inner if sx < 0 else x + w * (1 - inner)
        iy = y + h * inner if sy < 0 else y + h * (1 - inner)
        segs.append((ox, oy, ix, iy))
    return segs


def _marker(c, kind, x, y, r=1.5 * mm):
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


def draw_graded_sheet(c, image: Path | None, layout: dict, g: Graded, rows: list[ReportRow], cats: list[str]) -> None:
    font, _ = register()
    if image:
        c.drawImage(ImageReader(str(image)), 0, 0, width=210 * mm, height=297 * mm)
    c.setFillColor(colors.white)
    c.setStrokeColor(RED)
    c.setLineWidth(1.2)
    c.rect(20 * mm, 199 * mm, 170 * mm, 30 * mm, stroke=1, fill=1)
    c.setFillColor(RED)
    c.setFont(font, 9)
    c.drawString(24 * mm, 223 * mm, "採点結果")
    c.setFont(font, 26)
    c.drawString(24 * mm, 209 * mm, str(g.score))
    sw = pdfmetrics.stringWidth(str(g.score), font, 26)
    c.setFont(font, 12)
    c.drawString(24 * mm + sw + 2, 209 * mm, f"/ {g.n} 問")
    c.setFont(font, 9)
    c.drawString(24 * mm, 203 * mm, f"正答率 {pct(g.score, g.n)}%")
    c.setFillColor(INK)
    for i, cat in enumerate(cats[:4]):
        t = g.by_category[cat]
        y = (222 - i * 6.5) * mm
        c.drawString(72 * mm, y, _fit(cat, 26 * mm, font, 9))
        c.drawRightString(118 * mm, y, f"{t.correct} / {t.total}　{pct(t.correct, t.total)}%")
    c.setFillColor(SUB)
    c.setFont(font, 7.5)
    c.drawString(72 * mm, 202.5 * mm, "　".join(f"{EXAM.get(k, k)} {t.correct}/{t.total}" for k, t in g.by_exam.items()))
    for i, line in enumerate(["○ 正解　× 不正解（赤い札が正解）", "「読取」はアプリが読み取った解答です。", "丸つけが違っていたら",
                              "担当者に申し出てください。", "詳しい分析は裏面の成績表へ"]):
        c.drawString(128 * mm, (222 - i * 4.8) * mm, line)

    boxes = {b["question"]: b for b in layout["answer_boxes"]}
    for r in rows:
        b = boxes.get(r.q)
        if not b:
            continue
        x, y, w, h = b["x"], b["y"], b["w"], b["h"]
        cx, cy = (x + w / 2) * mm, (y + h / 2) * mm
        gap = (b.get("cell_h", h + 5) - h) / 2
        out = min(2.2, gap + 0.3)
        c.setStrokeColor(RED)
        if r.correct:
            c.setLineWidth(1.6 if w >= 9 else 1.2)
            c.circle(cx, cy, min(w * 0.64, h / 2 + gap - 0.3) * mm, stroke=1, fill=0)
        else:
            c.setLineWidth(1.8 if w >= 9 else 1.3)  # × は中央を空け、本人の筆跡を隠さない
            for x0, y0, x1, y1 in x_mark_segments(x, y, w, h, out=out):
                c.line(x0 * mm, y0 * mm, x1 * mm, y1 * mm)
        _note(c, font, x + w + out + 0.6, cy, r, small=w < 9)


def _note(c, font, x, cy, r: ReportRow, small: bool):
    fs = 5.8 if small else 7
    read = {"": "無解答"}.get(r.value, r.value)
    c.setFillColor(SUB)
    c.setFont(font, fs)
    if r.correct:
        c.drawString(x * mm, cy - fs * 0.35, f"読取 {read}")
        return
    c.drawString(x * mm, cy + 0.5 * mm, f"読取 {read}")
    label = f"正解 {r.answer}"
    tw, th = pdfmetrics.stringWidth(label, font, fs), fs * 1.25
    top = cy - 0.3 * mm
    c.setFillColor(RED)
    c.roundRect(x * mm - 0.8, top - th, tw + 2.4, th, 1.2, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.drawString(x * mm + 0.4, top - th + fs * 0.28, label)


def draw_report(c, g: Graded, rows: list[ReportRow], cats: list[str], trainee: dict, session: dict, history: list[dict]) -> None:
    """history: 前回までの [{"session": "第1回", 分野: 正答率, ...}]（古い順）。"""
    font, _ = register()
    L, R = 18 * mm, 192 * mm
    c.setFillColor(INK)
    c.setFont(font, 18)
    c.drawString(L, 278 * mm, "個人成績表")
    c.setFont(font, 9)
    c.setFillColor(SUB)
    c.drawString(L, 271.5 * mm, _fit(f"{session['title']}　実施日 {session['date']}", 120 * mm, font, 9))
    c.setFillColor(INK)
    c.setFont(font, 13)
    c.drawRightString(R, 278 * mm, trainee["name"])
    c.setFont(font, 8.5)
    c.setFillColor(SUB)
    c.drawRightString(R, 271.5 * mm, f"社員番号 {trainee['employee_no']}　{trainee.get('cohort', '')}")
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.line(L, 268 * mm, R, 268 * mm)

    rate = g.rate
    c.setFillColor(SUB)
    c.setFont(font, 9)
    c.drawString(L, 261 * mm, "総合")
    c.setFillColor(INK)
    c.setFont(font, 30)
    c.drawString(L, 248 * mm, f"{round(rate * 100)}%")
    c.setFont(font, 10)
    c.drawString(L, 242 * mm, f"{g.score} / {g.n} 問 正解")
    ok = rate >= TARGET
    c.setFillColor(GOOD if ok else CRIT)
    c.setFont(font, 8.5)
    c.drawString(L, 236 * mm, "● 総合の目安 60% に到達" if ok else "▲ 総合の目安 60% 未満")
    if not ok:
        import math
        c.drawString(L + 3.5 * mm, 231.5 * mm, f"あと {max(0, math.ceil(TARGET * g.n) - g.score)} 問で到達")
    for i, (k, t) in enumerate(g.by_exam.items()):
        y = (224.5 - i * 4.6) * mm
        c.setFillColor(SUB)
        c.drawString(L, y, EXAM.get(k, k))
        c.setFillColor(INK)
        c.drawRightString(L + 44 * mm, y, f"{pct(t.correct, t.total)}%（{t.correct}/{t.total}）")

    gx0, gx1 = 100 * mm, 158 * mm
    c.setFont(font, 10)
    c.drawString(66 * mm, 261 * mm, "分野別の正答率")
    for i, cat in enumerate(cats[:4]):
        t = g.by_category[cat]
        r_ = t.rate
        y = (252 - i * 8) * mm
        c.setFillColor(INK)
        c.setFont(font, 9)
        c.drawString(66 * mm, y + 0.8 * mm, _fit(cat, 33 * mm, font, 9))
        c.setFillColor(colors.HexColor("#eeeeee"))
        c.rect(gx0, y - 0.5 * mm, gx1 - gx0, 4 * mm, stroke=0, fill=1)
        if r_ > 0:
            c.setFillColor(colors.HexColor(PALETTE[i]))
            c.roundRect(gx0, y - 0.5 * mm, (gx1 - gx0) * r_, 4 * mm, 1 * mm, stroke=0, fill=1)
        low = t.total > 0 and r_ < FLOOR
        c.setFillColor(CRIT if low else INK)
        c.drawRightString(R - 14 * mm, y + 0.8 * mm, f"{'▲ ' if low else ''}{round(r_ * 100)}%" if t.total else "—")
        c.setFillColor(SUB)
        c.setFont(font, 7.5)
        c.drawRightString(R, y + 0.8 * mm, f"{t.correct}/{t.total} 問")
    x = gx0 + (gx1 - gx0) * FLOOR
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.setDash(2, 1.5)
    c.line(x, (252 - 8 * (len(cats[:4]) - 1) - 3) * mm, x, 257.5 * mm)
    c.setDash()
    c.setFillColor(SUB)
    c.setFont(font, 6.5)
    c.drawCentredString(x, (252 - 8 * (len(cats[:4]) - 1) - 6) * mm, "下限の目安 30%")

    # 推移
    top = 211
    c.setFillColor(INK)
    c.setFont(font, 10)
    c.drawString(L, top * mm, "分野別の正答率の推移")
    px0, px1, py0, py1 = L + 10 * mm, 150 * mm, (top - 52) * mm, (top - 6) * mm
    series = history + [{"session": "今回", **{cat: g.by_category[cat].rate for cat in cats}}]
    n = len(series)
    c.setLineWidth(0.4)
    for tk in (0, 0.25, 0.5, 0.75, 1.0):
        y = py0 + (py1 - py0) * tk
        c.setStrokeColor(RULE)
        c.line(px0, y, px1, y)
        c.setFillColor(SUB)
        c.setFont(font, 7)
        c.drawRightString(px0 - 2 * mm, y - 1 * mm, f"{int(tk * 100)}%")
    xs = [px0 + (px1 - px0) * (i + 0.5) / n for i in range(n)]
    for i, s in enumerate(series):
        c.setFillColor(SUB)
        c.setFont(font, 7.5)
        c.drawCentredString(xs[i], py0 - 5 * mm, s["session"])
    for i, cat in enumerate(cats[:4]):
        col = colors.HexColor(PALETTE[i])
        pts = [(x_, py0 + (py1 - py0) * s[cat]) for x_, s in zip(xs, series) if s.get(cat) is not None]
        if not pts:
            continue
        c.setStrokeColor(col)
        c.setLineWidth(1.6)
        if DASHES[i]:
            c.setDash(*DASHES[i])
        p = c.beginPath()
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)
        c.drawPath(p, stroke=1, fill=0)
        c.setDash()
        c.setFillColor(col)
        c.setStrokeColor(colors.white)
        c.setLineWidth(0.8)
        for pt in pts:
            _marker(c, MARKS[i], *pt)
        ly = (top - 12 - i * 6) * mm
        c.setStrokeColor(col)
        c.setLineWidth(1.6)
        if DASHES[i]:
            c.setDash(*DASHES[i])
        c.line(158 * mm, ly + 1 * mm, 166 * mm, ly + 1 * mm)
        c.setDash()
        c.setFillColor(col)
        c.setStrokeColor(colors.white)
        _marker(c, MARKS[i], 162 * mm, ly + 1 * mm, 1.2 * mm)
        c.setFillColor(INK)
        c.setFont(font, 8)
        c.drawString(168 * mm, ly, _fit(cat, 24 * mm, font, 8))

    # 次に学ぶこと・誤答一覧
    scored = [c_ for c_ in cats if g.by_category[c_].total]
    yb = 145 * mm
    if scored:
        weak = min(scored, key=lambda c_: g.by_category[c_].rate)
        c.setFillColor(colors.HexColor("#f2f2f2"))
        c.rect(L, yb - 13 * mm, R - L, 13 * mm, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont(font, 9.5)
        c.drawString(L + 3 * mm, yb - 5 * mm, "次に重点的に学ぶこと")
        c.setFont(font, 9)
        c.drawString(L + 3 * mm, yb - 10.5 * mm, f"{weak}。間違えた問題を解き直し、同じ分野の問題を続けて解きましょう。")
    yt = yb - 21 * mm
    wrong = [r for r in rows if not r.correct]
    c.setFillColor(INK)
    c.setFont(font, 10)
    c.drawString(L, yt, f"間違えた問題（{len(wrong)} 問）")
    cols_x = [L, L + 11 * mm, L + 37 * mm, L + 51 * mm, L + 62 * mm]
    yy = yt - 6 * mm
    c.setFont(font, 7.5)
    c.setFillColor(SUB)
    for x_, h in zip(cols_x, ["問", "分野", "あなた", "正解", "出典・問題の要旨"]):
        c.drawString(x_, yy, h)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.4)
    c.line(L, yy - 1.5 * mm, R, yy - 1.5 * mm)
    room = int((yy - 26 * mm) / (5.2 * mm))
    shown = wrong if len(wrong) <= room else wrong[:room - 1]
    for r in shown:
        yy -= 5.2 * mm
        mine = {"": "無解答"}.get(r.value, r.value)
        desc = r.summary or r.source
        c.setFillColor(INK)
        c.setFont(font, 8)
        for x_, v in zip(cols_x, [f"問{r.q}", _fit(r.category, 25 * mm, font, 8), mine, r.answer, _fit(desc, R - cols_x[4], font, 8)]):
            c.drawString(x_, yy, v)
    if len(shown) < len(wrong):
        c.setFillColor(SUB)
        c.drawString(L, yy - 5.2 * mm, f"ほか {len(wrong) - len(shown)} 問。すべての問題の正誤は、表面の丸つけ済み答案で確認できます。")
    c.setFillColor(SUB)
    c.setFont(font, 6.8)
    c.drawString(L, 17.5 * mm, "※ 目安は IT パスポート試験の合格基準（総合 600 点、分野別 300 点／各 1000 点満点）を正答率に置き換えた参考値です。")
    c.drawString(L, 14 * mm, "　 本番は IRT 方式のため、正答率と得点は一致しません。")


def build(path: Path, items: list[dict]) -> Path:
    """items: [{image, layout, graded, rows, cats, trainee, session, history}]。1 人 2 ページ（表・裏）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle("丸つけ済み答案と個人成績表")
    for it in items:
        draw_graded_sheet(c, it["image"], it["layout"], it["graded"], it["rows"], it["cats"])
        c.showPage()
        draw_report(c, it["graded"], it["rows"], it["cats"], it["trainee"], it["session"], it["history"])
        c.showPage()
    c.save()
    return path

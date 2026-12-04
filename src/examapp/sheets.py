"""解答用紙（受講者ごと・QR 付き）と、その座標データ（レイアウト）。

レイアウトの版 v1。マーカー・QR の位置はどの問題数でも同じで、解答欄の位置だけが問題数で変わる。
読取（recognize.py）は、この座標データだけを頼りに用紙をそろえて欄を切り出す。
"""

from __future__ import annotations

import math
from pathlib import Path

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .fonts import register

LAYOUT_VERSION = "v1"
MAGIC = "LNEA1"
PAGE = {"w": 210, "h": 297}
MARKER_SIZE, MARKER_MARGIN = 7, 8
QR = {"x": 165, "y": 236, "size": 26}
LABELS = {"1": "ア", "2": "イ", "3": "ウ", "4": "エ"}
GRAY = colors.HexColor("#555555")
LIGHT = colors.HexColor("#BBBBBB")


def sheet_id(session_id: str, trainee_id: str) -> str:
    return f"{session_id}-{trainee_id}"


def qr_payload(session_id: str, trainee_id: str) -> str:
    # QR には個人名を入れず、ID だけを入れる
    return f"{MAGIC}|{session_id}|{trainee_id}|{sheet_id(session_id, trainee_id)}"


def parse_payload(text: str) -> tuple[str, str, str] | None:
    """QR の中身 → (テスト回, 受講者, 用紙ID)。形が違えば None（別のアプリの QR など）。"""
    parts = (text or "").split("|")
    if len(parts) != 4 or parts[0] != MAGIC or parts[3] != sheet_id(parts[1], parts[2]):
        return None
    return parts[1], parts[2], parts[3]


def markers() -> list[dict]:
    s, m = MARKER_SIZE, MARKER_MARGIN
    pos = {"top_left": (m, 297 - m - s), "top_right": (210 - m - s, 297 - m - s),
           "bottom_left": (m, m), "bottom_right": (210 - m - s, m)}
    return [{"name": k, "x": x, "y": y, "size": s} for k, (x, y) in pos.items()]


def answer_boxes(n: int) -> list[dict]:
    grid_top, grid_bottom = 190, 24
    cols = 5 if n > 40 else 4
    rows = math.ceil(n / cols)
    col_w = 170 / cols
    cell_h = min(16.0, (grid_top - grid_bottom) / rows)
    box = min(11.0, cell_h - 1.6)
    out = []
    for i in range(n):
        col, row = divmod(i, rows)
        x0 = 20 + col * col_w
        y_top = grid_top - row * cell_h
        out.append({"question": i + 1, "x": round(x0 + 10.5, 2), "y": round(y_top - (cell_h + box) / 2, 2), "w": box, "h": box,
                    "col_x": round(x0, 2), "cell_h": round(cell_h, 2), "row": row, "rows": rows, "col_w": col_w})
    return out


def layout(session_id: str, trainee_id: str, n: int) -> dict:
    return {"version": LAYOUT_VERSION, "sheet_id": sheet_id(session_id, trainee_id), "qr_payload": qr_payload(session_id, trainee_id),
            "unit": "mm", "origin": "bottom-left", "page": PAGE, "markers": markers(), "qr": QR,
            "answer_boxes": [{k: b[k] for k in ("question", "x", "y", "w", "h", "col_x", "cell_h")} for b in answer_boxes(n)]}


def generic_layout(n: int = 20) -> dict:
    """QR を読む前の補正に使う（マーカーと QR の位置はどの用紙も同じ）。"""
    return layout("TS-0000", "TR-0000", n)


def _box(c, x, y, s, text=None, size=14, font="AppMono"):
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(x * mm, y * mm, s * mm, s * mm, stroke=1, fill=0)
    if text:
        c.setFont(font, size)
        c.setFillColor(colors.black)
        c.drawCentredString((x + s / 2) * mm, (y + s / 2) * mm - size * 0.35, text)


def draw_qr(c, payload: str, x: float, y: float, size: float) -> None:
    w = QrCodeWidget(payload, barLevel="M")
    x1, y1, x2, y2 = w.getBounds()
    d = Drawing(size * mm, size * mm, transform=[size * mm / (x2 - x1), 0, 0, size * mm / (y2 - y1), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x * mm, y * mm)


def draw_sheet(c: canvas.Canvas, session: dict, trainee: dict, n: int) -> dict:
    """1 枚を描いてレイアウトを返す。session: id・title・date、trainee: id・name・employee_no。"""
    font, _ = register()
    lay = layout(session["id"], trainee["id"], n)
    c.setFillColor(colors.black)
    for mk in lay["markers"]:
        c.rect(mk["x"] * mm, mk["y"] * mm, mk["size"] * mm, mk["size"] * mm, stroke=0, fill=1)

    c.setFont(font, 20)
    c.drawString(20 * mm, 270 * mm, "解 答 用 紙")
    c.setFont(font, 10)
    c.drawString(20 * mm, 263 * mm, session["title"][:60])
    c.setFillColor(GRAY)
    c.setFont(font, 8.5)
    c.drawString(20 * mm, 258 * mm, f"実施日 {session['date']}　／　問題数 {n} 問　／　問題は別紙の「問題冊子」を見てください")

    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(20 * mm, 238 * mm, 135 * mm, 16 * mm, stroke=1, fill=0)
    for x in (42, 105, 122):
        c.line(x * mm, 238 * mm, x * mm, 254 * mm)
    c.setFillColor(colors.black)
    c.setFont(font, 9)
    c.drawCentredString(31 * mm, 244.5 * mm, "氏　名")
    c.drawCentredString(113.5 * mm, 244.5 * mm, "社員番号")
    c.setFont(font, 16)
    c.drawString(46 * mm, 243 * mm, trainee["name"][:14])
    c.setFont(font, 12)
    c.drawString(125 * mm, 243.5 * mm, trainee["employee_no"])
    c.setFont(font, 7.5)
    c.setFillColor(GRAY)
    c.drawString(20 * mm, 234.5 * mm, "※ 氏名が自分と違う場合は、記入する前に申し出てください。")

    draw_qr(c, lay["qr_payload"], QR["x"], QR["y"], QR["size"])
    c.setFont(font, 6.5)
    c.drawCentredString((QR["x"] + QR["size"] / 2) * mm, (QR["y"] - 2.5) * mm, lay["sheet_id"])

    top = 229
    c.setLineWidth(0.5)
    c.rect(20 * mm, (top - 30) * mm, 170 * mm, 30 * mm, stroke=1, fill=0)
    c.setFillColor(colors.black)
    c.setFont(font, 9.5)
    c.drawString(23 * mm, (top - 5.5) * mm, "記入方法")
    c.setFont(font, 8.5)
    for i, line in enumerate(["・選んだ選択肢の番号を、枠の中に数字（1〜4）で 1 つだけ書く",
                              "・HB 以上の鉛筆またはシャープペンシルを使う",
                              "・訂正は消しゴムできれいに消す（二重線は使わない）",
                              "・枠からはみ出さない。この用紙は折り曲げない"]):
        c.drawString(23 * mm, (top - 11 - i * 4.6) * mm, line)
    c.drawString(118 * mm, (top - 5.5) * mm, "番号の対応　" + "　".join(f"{k}＝{v}" for k, v in LABELS.items()))
    ex_y = top - 24
    for i, (txt, cap, fs) in enumerate([("3", "良い例", 13), ("23", "2 つ書くと無効", 11), ("ウ", "カナで書かない", 13)]):
        bx = 120 + i * 22
        _box(c, bx, ex_y, 9, txt, fs, font)
        c.setFont(font, 7)
        c.setFillColor(colors.black if i == 0 else GRAY)
        c.drawCentredString((bx + 4.5) * mm, (ex_y - 3.5) * mm, cap)
        if i:
            c.setStrokeColor(GRAY)
            c.setLineWidth(0.6)
            c.line((bx + 10) * mm, (ex_y + 6) * mm, (bx + 13) * mm, (ex_y + 9) * mm)
            c.line((bx + 10) * mm, (ex_y + 9) * mm, (bx + 13) * mm, (ex_y + 6) * mm)

    grid_top = 190
    c.setFillColor(colors.black)
    c.setFont(font, 9.5)
    c.drawString(20 * mm, (grid_top + 3) * mm, "解答欄（数字 1〜4 を記入）")
    boxes = answer_boxes(n)
    for b in boxes:
        y_top = grid_top - b["row"] * b["cell_h"]
        if b["row"] % 5 == 0 and b["row"] > 0:
            c.setStrokeColor(LIGHT)
            c.setLineWidth(0.4)
            c.line(b["col_x"] * mm, y_top * mm, (b["col_x"] + b["col_w"] - 3) * mm, y_top * mm)
        c.setFillColor(colors.black)
        c.setFont(font, 10 if b["w"] >= 9 else 8.5)
        c.drawRightString((b["x"] - 2.5) * mm, (b["y"] + b["w"] / 2 - 1.3) * mm, f"問{b['question']}")
        _box(c, b["x"], b["y"], b["w"])
    if boxes:
        c.setStrokeColor(LIGHT)
        c.setLineWidth(0.4)
        rows, col_w = boxes[0]["rows"], boxes[0]["col_w"]
        bottom = grid_top - rows * boxes[0]["cell_h"]
        for col in range(1, math.ceil(n / rows)):
            x = 20 + col * col_w - 1.5
            c.line(x * mm, bottom * mm, x * mm, grid_top * mm)

    c.setFillColor(GRAY)
    c.setFont(font, 7.5)
    c.drawString(20 * mm, 17 * mm, "この用紙はスキャンして採点します。折り曲げたり、汚したり、枠外に書き込んだりしないでください。")
    c.drawRightString(190 * mm, 17 * mm, f"用紙ID {lay['sheet_id']}")
    return lay


def build_sheets(path: Path, session: dict, trainees: list[dict], n: int) -> list[dict]:
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"{session['title']} 解答用紙")
    layouts = []
    for t in trainees:
        layouts.append(draw_sheet(c, session, t, n))
        c.showPage()
    c.save()
    return layouts

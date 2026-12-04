"""問題冊子と解答用紙（別々の PDF）の見本を生成する。

使い方:
    python3 tools/generate_sample_pdfs.py

入力:  samples/data/sample_test.json, samples/data/trainees.json
出力:  samples/output/
  - question_booklet.pdf        問題冊子（全員共通・個人情報なし）
  - answer_sheets.pdf           解答用紙（受講者ごとに氏名・QR を印字。名簿の全員分を 1 ファイル）
  - answer_sheet_100q.pdf       100 問（IP 本番形式）の解答用紙のレイアウト見本
  - answer_sheet_layout_*.json  OCR 用の座標データ（マーカー・QR・解答欄の位置）
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "samples" / "data"
OUT = ROOT / "samples" / "output"

FONT = "IPAGothic"
pdfmetrics.registerFont(TTFont(FONT, "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"))
# 問題冊子の本文はプロポーショナルのゴシック体で組む（等幅だと英数字の間が空いて読みにくい）
BOOK_FONT = "IPAPGothic"
pdfmetrics.registerFont(TTFont(BOOK_FONT, "/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf"))

PAGE_W, PAGE_H = A4  # 210 x 297 mm
GRAY = colors.HexColor("#555555")
LIGHT = colors.HexColor("#BBBBBB")

# 用紙の四隅の位置合わせマーカー（左下原点, mm）
MARKER_SIZE = 7
MARKER_MARGIN = 8


# ---------------------------------------------------------------------------
# 問題冊子
# ---------------------------------------------------------------------------

def exam_mix_text(test: dict) -> str:
    """表紙に載せる出題範囲（例: ITパスポート 12 問・基本情報 8 問）。"""
    counts: dict[str, int] = {}
    for q in test["questions"]:
        counts[q["exam"]] = counts.get(q["exam"], 0) + 1
    return "　".join(f"{test['exam_labels'][k]} {v} 問" for k, v in counts.items())


def build_booklet(test: dict, path: Path) -> None:
    ts = test["test_session"]
    labels = test["choice_labels"]
    questions = test["questions"]

    title_style = ParagraphStyle("title", fontName=BOOK_FONT, fontSize=22, leading=30, alignment=TA_CENTER)
    sub_style = ParagraphStyle("sub", fontName=BOOK_FONT, fontSize=13, leading=20, alignment=TA_CENTER)
    body = ParagraphStyle("body", fontName=BOOK_FONT, fontSize=10.5, leading=17, wordWrap="CJK")
    note = ParagraphStyle("note", parent=body, fontSize=9, leading=14, textColor=GRAY)
    q_head = ParagraphStyle("qh", fontName=BOOK_FONT, fontSize=11.5, leading=18)
    choice = ParagraphStyle("ch", parent=body, leftIndent=0)

    story = []

    # --- 表紙 ---
    story += [
        Spacer(1, 35 * mm),
        Paragraph("問 題 冊 子", title_style),
        Spacer(1, 6 * mm),
        Paragraph(ts["title"], sub_style),
        Spacer(1, 3 * mm),
        Paragraph(f"実施日 {ts['date']}　／　問題数 {len(questions)} 問　／　制限時間 {ts['time_limit_minutes']} 分", sub_style),
        Spacer(1, 3 * mm),
        Paragraph(exam_mix_text(test), sub_style),
        Spacer(1, 15 * mm),
    ]

    notes = [
        "この冊子は<b>問題冊子</b>です。解答は、<b>別紙の「解答用紙」</b>に記入してください。この冊子に書いた解答は採点されません。",
        "解答は、選んだ選択肢の<b>番号（1〜4）を数字で</b>、解答用紙の枠に 1 つだけ記入してください。",
        "選択肢は「1（ア）」のように、番号とア〜エを併記しています。<b>解答用紙には番号（数字）を記入</b>してください。",
        "解答用紙には、HB 以上の鉛筆またはシャープペンシルを使ってください。訂正するときは消しゴムできれいに消してください。",
        "この冊子は、計算やメモに自由に使ってかまいません。",
        "試験終了後は、問題冊子と解答用紙の両方を提出してください。",
    ]
    rows = [[Paragraph(f"{i}.", body), Paragraph(t, body)] for i, t in enumerate(notes, 1)]
    t = Table(rows, colWidths=[8 * mm, 142 * mm])
    t.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.8, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [Paragraph("注意事項", q_head), Spacer(1, 2 * mm), t, Spacer(1, 14 * mm)]
    story += [Paragraph(f"※ {ts['note']}", note)]
    story.append(PageBreak())

    # --- 問題 ---
    for q in questions:
        text = q["text"].replace("\n", "<br/>")
        rows = [
            [Paragraph(f"{n}（{labels[str(n)]}）", choice), Paragraph(c, choice)]
            for n, c in enumerate(q["choices"], 1)
        ]
        ct = Table(rows, colWidths=[16 * mm, 140 * mm])
        ct.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        block = [
            Paragraph(f"<b>問{q['no']}</b>　<font size=8.5 color='#666666'>{test['exam_labels'][q['exam']]}・{q['year']}年度</font>", q_head),
            Spacer(1, 1 * mm),
            Paragraph(text, body),
            Spacer(1, 2 * mm),
            ct,
            Spacer(1, 7 * mm),
        ]
        story.append(KeepTogether(block))

    def on_page(c: canvas.Canvas, doc) -> None:
        c.saveState()
        c.setFont(FONT, 8)
        c.setFillColor(GRAY)
        c.drawString(20 * mm, 287 * mm, f"{ts['title']}　問題冊子")
        c.drawRightString(190 * mm, 287 * mm, ts["id"])
        if doc.page > 1:
            c.drawCentredString(PAGE_W / 2, 10 * mm, f"- {doc.page - 1} -")
        c.restoreState()

    doc = SimpleDocTemplate(
        str(path), pagesize=A4,
        leftMargin=25 * mm, rightMargin=25 * mm, topMargin=20 * mm, bottomMargin=18 * mm,
        title=f"{ts['title']} 問題冊子", author="LincreaNewEmployeeApp",
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)


# ---------------------------------------------------------------------------
# 解答用紙
# ---------------------------------------------------------------------------

def draw_markers(c: canvas.Canvas) -> list[dict]:
    """四隅に位置合わせマーカー（黒い正方形）を描く。"""
    s, m = MARKER_SIZE, MARKER_MARGIN
    pos = {
        "top_left": (m, 297 - m - s),
        "top_right": (210 - m - s, 297 - m - s),
        "bottom_left": (m, m),
        "bottom_right": (210 - m - s, m),
    }
    c.setFillColor(colors.black)
    out = []
    for name, (x, y) in pos.items():
        c.rect(x * mm, y * mm, s * mm, s * mm, stroke=0, fill=1)
        out.append({"name": name, "x": x, "y": y, "size": s})
    return out


def draw_qr(c: canvas.Canvas, payload: str, x: float, y: float, size: float) -> None:
    w = QrCodeWidget(payload, barLevel="M")
    x1, y1, x2, y2 = w.getBounds()
    d = Drawing(size * mm, size * mm, transform=[size * mm / (x2 - x1), 0, 0, size * mm / (y2 - y1), 0, 0])
    d.add(w)
    renderPDF.draw(d, c, x * mm, y * mm)


def draw_box(c: canvas.Canvas, x: float, y: float, s: float, text: str | None = None, font_size: float = 14) -> None:
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(x * mm, y * mm, s * mm, s * mm, stroke=1, fill=0)
    if text:
        c.setFont(FONT, font_size)
        c.setFillColor(colors.black)
        c.drawCentredString((x + s / 2) * mm, (y + s / 2) * mm - font_size * 0.35, text)


def draw_answer_sheet(c: canvas.Canvas, ts: dict, trainee: dict, n_questions: int, labels: dict) -> dict:
    """解答用紙 1 枚を描き、OCR 用の座標データを返す（単位 mm、左下原点）。"""
    sheet_id = f"{ts['id']}-{trainee['id']}"
    # QR には個人名を入れず、ID だけを入れる
    payload = f"LNEA1|{ts['id']}|{trainee['id']}|{sheet_id}"

    markers = draw_markers(c)

    # --- ヘッダー ---
    c.setFillColor(colors.black)
    c.setFont(FONT, 20)
    c.drawString(20 * mm, 270 * mm, "解 答 用 紙")
    c.setFont(FONT, 10)
    c.drawString(20 * mm, 263 * mm, ts["title"])
    c.setFillColor(GRAY)
    c.setFont(FONT, 8.5)
    c.drawString(20 * mm, 258 * mm, f"実施日 {ts['date']}　／　問題数 {n_questions} 問　／　問題は別紙の「問題冊子」を見てください")

    # 氏名欄（印字済み）
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.8)
    c.rect(20 * mm, 238 * mm, 135 * mm, 16 * mm, stroke=1, fill=0)
    c.line(42 * mm, 238 * mm, 42 * mm, 254 * mm)
    c.line(105 * mm, 238 * mm, 105 * mm, 254 * mm)
    c.line(122 * mm, 238 * mm, 122 * mm, 254 * mm)
    c.setFillColor(colors.black)
    c.setFont(FONT, 9)
    c.drawCentredString(31 * mm, 244.5 * mm, "氏　名")
    c.drawCentredString(113.5 * mm, 244.5 * mm, "社員番号")
    c.setFont(FONT, 16)
    c.drawString(46 * mm, 243 * mm, trainee["name"])
    c.setFont(FONT, 12)
    c.drawString(125 * mm, 243.5 * mm, trainee["employee_no"])
    c.setFont(FONT, 7.5)
    c.setFillColor(GRAY)
    c.drawString(20 * mm, 234.5 * mm, "※ 氏名が自分と違う場合は、記入する前に申し出てください。")

    # QR（受講者・テスト回の特定用）
    qr_x, qr_y, qr_s = 165, 236, 26
    draw_qr(c, payload, qr_x, qr_y, qr_s)
    c.setFont(FONT, 6.5)
    c.setFillColor(GRAY)
    c.drawCentredString((qr_x + qr_s / 2) * mm, (qr_y - 2.5) * mm, sheet_id)

    # --- 記入方法と記入例 ---
    top = 229
    c.setStrokeColor(colors.black)
    c.setLineWidth(0.5)
    c.rect(20 * mm, (top - 30) * mm, 170 * mm, 30 * mm, stroke=1, fill=0)
    c.setFillColor(colors.black)
    c.setFont(FONT, 9.5)
    c.drawString(23 * mm, (top - 5.5) * mm, "記入方法")
    c.setFont(FONT, 8.5)
    lines = [
        "・選んだ選択肢の番号を、枠の中に数字（1〜4）で 1 つだけ書く",
        "・HB 以上の鉛筆またはシャープペンシルを使う",
        "・訂正は消しゴムできれいに消す（二重線は使わない）",
        "・枠からはみ出さない。この用紙は折り曲げない",
    ]
    for i, line in enumerate(lines):
        c.drawString(23 * mm, (top - 11 - i * 4.6) * mm, line)

    # 番号とア〜エの対応表
    corr = "　".join(f"{k}＝{v}" for k, v in labels.items())
    c.setFont(FONT, 8.5)
    c.drawString(118 * mm, (top - 5.5) * mm, f"番号の対応　{corr}")

    # 記入例
    ex_y = top - 24
    examples = [("3", "良い例", 13), ("23", "2 つ書くと無効", 11), ("ウ", "カナで書かない", 13)]
    for i, (txt, cap, fs) in enumerate(examples):
        bx = 120 + i * 22
        draw_box(c, bx, ex_y, 9, txt, fs)
        c.setFont(FONT, 7)
        c.setFillColor(colors.black if i == 0 else GRAY)
        c.drawCentredString((bx + 4.5) * mm, (ex_y - 3.5) * mm, cap)
        if i > 0:  # 悪い例に × を付ける
            c.setStrokeColor(GRAY)
            c.setLineWidth(0.6)
            c.line((bx + 10) * mm, (ex_y + 6) * mm, (bx + 13) * mm, (ex_y + 9) * mm)
            c.line((bx + 10) * mm, (ex_y + 9) * mm, (bx + 13) * mm, (ex_y + 6) * mm)

    # --- 解答欄 ---
    grid_top, grid_bottom = 190, 24
    cols = 5 if n_questions > 40 else 4
    rows = math.ceil(n_questions / cols)
    col_w = 170 / cols
    cell_h = min(16.0, (grid_top - grid_bottom) / rows)
    box = min(11.0, cell_h - 1.6)

    c.setFillColor(colors.black)
    c.setFont(FONT, 9.5)
    c.drawString(20 * mm, (grid_top + 3) * mm, "解答欄（数字 1〜4 を記入）")

    boxes = []
    for i in range(n_questions):
        q = i + 1
        col, row = divmod(i, rows)
        x0 = 20 + col * col_w
        y_cell_top = grid_top - row * cell_h
        by = y_cell_top - (cell_h + box) / 2
        # 枠は問番号のすぐ右に置き、枠の右側を空けておく（丸つけ済み答案で「読取」「正解」を書く場所）
        bx = x0 + 10.5
        # 5 問ごとに薄い区切り線
        if row % 5 == 0 and row > 0:
            c.setStrokeColor(LIGHT)
            c.setLineWidth(0.4)
            c.line(x0 * mm, y_cell_top * mm, (x0 + col_w - 3) * mm, y_cell_top * mm)
        c.setFillColor(colors.black)
        c.setFont(FONT, 10 if box >= 9 else 8.5)
        c.drawRightString((bx - 2.5) * mm, (by + box / 2 - 1.3) * mm, f"問{q}")
        draw_box(c, bx, by, box)
        boxes.append({"question": q, "x": round(bx, 2), "y": round(by, 2), "w": box, "h": box,
                      "col_x": round(x0, 2), "cell_h": round(cell_h, 2)})

    # 列の区切り
    c.setStrokeColor(LIGHT)
    c.setLineWidth(0.4)
    used_bottom = grid_top - rows * cell_h
    for col in range(1, cols):
        x = 20 + col * col_w - 1.5
        c.line(x * mm, used_bottom * mm, x * mm, grid_top * mm)

    # --- フッター ---
    c.setFillColor(GRAY)
    c.setFont(FONT, 7.5)
    c.drawString(20 * mm, 17 * mm, "この用紙はスキャンして採点します。折り曲げたり、汚したり、枠外に書き込んだりしないでください。")
    c.drawRightString(190 * mm, 17 * mm, f"用紙ID {sheet_id}")

    return {
        "sheet_id": sheet_id,
        "qr_payload": payload,
        "unit": "mm",
        "origin": "bottom-left",
        "page": {"w": 210, "h": 297},
        "markers": markers,
        "qr": {"x": qr_x, "y": qr_y, "size": qr_s},
        "answer_boxes": boxes,
    }


def build_answer_sheets(ts: dict, trainees: list[dict], n_questions: int, labels: dict, path: Path, layout_path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setTitle(f"{ts['title']} 解答用紙")
    c.setAuthor("LincreaNewEmployeeApp")
    layouts = []
    for tr in trainees:
        layouts.append(draw_answer_sheet(c, ts, tr, n_questions, labels))
        c.showPage()
    c.save()
    layout_path.write_text(json.dumps(layouts, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    test = json.loads((DATA / "sample_test.json").read_text(encoding="utf-8"))
    trainees = json.loads((DATA / "trainees.json").read_text(encoding="utf-8"))
    ts, labels = test["test_session"], test["choice_labels"]

    build_booklet(test, OUT / "question_booklet.pdf")
    build_answer_sheets(
        ts, trainees, len(test["questions"]), labels,
        OUT / "answer_sheets.pdf", OUT / "answer_sheet_layout_20q.json",
    )

    # IP 本番形式（100 問）のレイアウト見本
    ts100 = {**ts, "id": "TS-SAMPLE-100", "title": "IT パスポート 模擬テスト（本番形式 100 問・レイアウト見本）"}
    build_answer_sheets(
        ts100, trainees[:1], 100, labels,
        OUT / "answer_sheet_100q.pdf", OUT / "answer_sheet_layout_100q.json",
    )
    print("generated:", *sorted(p.name for p in OUT.iterdir()), sep="\n  ")


if __name__ == "__main__":
    main()

"""問題冊子（全員共通・個人情報なし）。

問題は 2 種類:
- 本文を持つ問題（見本・手入力）: 文字で組む
- IPA の PDF の範囲を持つ問題: 範囲を画像にせず PDF のまま切り出して置く（文字や図がにじまない）。
  元の問番号（「問12」）は白で隠し、この冊子の番号（「問3」）を同じ位置に印字する（解答用紙の番号と合わせるため）。
  中問の文章は、続けて出す問題には 1 回だけ置き、どの問題で使うかを書き添える。
各問に出典を印字する（要件 F-605。IPA の条件）。元の問番号は出典に残る。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pypdf
from pypdf import Transformation
from pypdf.generic import RectangleObject
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .fonts import register
from .sheets import LABELS

PAGE_W, PAGE_H = A4
GRAY = colors.HexColor("#555555")
EXAM_NAME = {"IP": "ITパスポート", "FE": "基本情報"}
FRAME_W = PAGE_W - 50 * mm
MAX_H = PAGE_H - 38 * mm - 30 * mm   # 1 つの範囲の高さの上限（見出し・出典の分を残す）


@dataclass
class BookletQuestion:
    no: int                     # 冊子での問番号
    exam: str
    source: str                 # 出典の文字列（「出典：…」まで含む）
    text: str | None = None
    choices: list[str] | None = None
    pdf: Path | None = None     # IPA の問題冊子
    pages: list[dict] = field(default_factory=list)  # [{"page": 0 始まり, "bbox": [x0,y0,x1,y1]}]
    modified_note: str = ""
    label: dict | None = None   # 元の「問N」の位置 {"part": 0, "bbox": [...]}
    intro: dict | None = None   # 中問の文章 {"id": 同じ文章で共通, "pages": [...]}


@dataclass
class BookletInfo:
    session_id: str
    title: str
    date: str
    time_limit: int = 0


class _Region(Flowable):
    """PDF の範囲を置く場所を空けておき、組んだ後で pypdf で重ねる。"""

    def __init__(self, src: Path, page: int, bbox: list[float], placed: list, label: list[float] | None = None, no: int = 0):
        super().__init__()
        self.src, self.page, self.bbox, self.placed = src, page, bbox, placed
        self.label, self.no = label, no
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        self.scale = min(1.0, FRAME_W / w, MAX_H / h)  # 枠に収まるように（ページより高い範囲は縮める）
        self.width, self.height = w * self.scale, h * self.scale

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        x, y = self.canv.absolutePosition(0, 0)
        self.placed.append((self.canv.getPageNumber() - 1, x, y, self))


def _mix_text(qs: list[BookletQuestion]) -> str:
    counts: dict[str, int] = {}
    for q in qs:
        counts[q.exam] = counts.get(q.exam, 0) + 1
    return "　".join(f"{EXAM_NAME.get(k, k)} {v} 問" for k, v in counts.items())


def build(path: Path, info: BookletInfo, questions: list[BookletQuestion]) -> Path:
    mono, prop = register()
    title = ParagraphStyle("t", fontName=prop, fontSize=22, leading=30, alignment=TA_CENTER)
    sub = ParagraphStyle("s", fontName=prop, fontSize=13, leading=20, alignment=TA_CENTER)
    body = ParagraphStyle("b", fontName=prop, fontSize=10.5, leading=17, wordWrap="CJK")
    note = ParagraphStyle("n", parent=body, fontSize=8.5, leading=13, textColor=GRAY)
    head = ParagraphStyle("h", fontName=prop, fontSize=11.5, leading=18)

    limit = f"　／　制限時間 {info.time_limit} 分" if info.time_limit else ""
    story = [Spacer(1, 35 * mm), Paragraph("問 題 冊 子", title), Spacer(1, 6 * mm), Paragraph(info.title, sub), Spacer(1, 3 * mm),
             Paragraph(f"実施日 {info.date}　／　問題数 {len(questions)} 問{limit}", sub), Spacer(1, 3 * mm),
             Paragraph(_mix_text(questions), sub), Spacer(1, 15 * mm)]
    notes = [
        "この冊子は<b>問題冊子</b>です。解答は、<b>別紙の「解答用紙」</b>に記入してください。この冊子に書いた解答は採点されません。",
        "解答は、選んだ選択肢の<b>番号（1〜4）を数字で</b>、解答用紙の枠に 1 つだけ記入してください（ア＝1、イ＝2、ウ＝3、エ＝4）。",
        "解答用紙には、HB 以上の鉛筆またはシャープペンシルを使ってください。訂正するときは消しゴムできれいに消してください。",
        "この冊子は、計算やメモに自由に使ってかまいません。試験終了後は、問題冊子と解答用紙の両方を提出してください。",
    ]
    t = Table([[Paragraph(f"{i}.", body), Paragraph(s, body)] for i, s in enumerate(notes, 1)], colWidths=[8 * mm, 142 * mm])
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story += [Paragraph("注意事項", head), Spacer(1, 2 * mm), t, Spacer(1, 10 * mm)]
    if any(q.pdf for q in questions):
        story.append(Paragraph("この冊子の問題は、独立行政法人情報処理推進機構（IPA）が公表した過去の試験問題です。"
                               "各問の下に出典（元の試験と問番号）を示します。問番号はこの冊子の通し番号に付け直しています。"
                               "選択肢の記号を解答用紙の番号と対応させるため、番号の対応表を付けています。", note))
    story.append(PageBreak())

    placed: list = []
    # 中問の文章: 続けて並ぶ問題で同じ文章を使うなら、最初の問題の前に 1 回だけ置く
    runs: dict[int, list[int]] = {}
    for i, q in enumerate(questions):
        if q.intro and q.pdf:
            prev = questions[i - 1] if i else None
            if prev and prev.intro and prev.intro.get("id") == q.intro.get("id") and prev.pdf == q.pdf:
                runs[next(k for k in sorted(runs, reverse=True) if k < i)].append(q.no)
            else:
                runs[i] = [q.no]
    for i, q in enumerate(questions):
        block = []
        if i in runs:
            nos = runs[i]
            which = f"問{nos[0]}" if len(nos) == 1 else f"問{nos[0]}〜問{nos[-1]}"
            # 文章と最初の問題は同じページに置く（KeepTogether）
            block += [Paragraph(f"次の文章は {which} で使います（文中の問番号は元の試験の番号です）。", note), Spacer(1, 1 * mm)]
            block += [_Region(Path(q.pdf), p["page"], p["bbox"], placed) for p in q.intro["pages"]]
            block.append(Spacer(1, 3 * mm))
        if q.pdf and q.pages:
            lab = q.label or {}
            if not lab.get("bbox"):
                block += [Paragraph(f"<b>問{q.no}</b>", head), Spacer(1, 1 * mm)]
            block += [_Region(Path(q.pdf), p["page"], p["bbox"], placed, lab.get("bbox") if k == lab.get("part", 0) else None, q.no)
                      for k, p in enumerate(q.pages)]
        else:
            block += [Paragraph(f"<b>問{q.no}</b>", head), Spacer(1, 1 * mm)]
            block += [Paragraph((q.text or "").replace("\n", "<br/>"), body), Spacer(1, 2 * mm)]
            rows = [[Paragraph(f"{n}（{LABELS[str(n)]}）", body), Paragraph(c, body)] for n, c in enumerate(q.choices or [], 1)]
            if rows:
                ct = Table(rows, colWidths=[16 * mm, FRAME_W - 16 * mm])
                ct.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 2),
                                        ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
                block.append(ct)
        src = q.source + (f"（{q.modified_note}）" if q.modified_note else "")
        block += [Spacer(1, 1.5 * mm), Paragraph(src, note), Spacer(1, 6 * mm)]
        story.append(KeepTogether(block))  # 1 ページに収まらない問題は reportlab が分けて置く

    def on_page(c, doc):
        c.saveState()
        c.setFont(mono, 8)
        c.setFillColor(GRAY)
        c.drawString(20 * mm, 287 * mm, f"{info.title}　問題冊子"[:70])
        c.drawRightString(190 * mm, 287 * mm, info.session_id)
        if doc.page > 1:
            c.drawCentredString(PAGE_W / 2, 10 * mm, f"- {doc.page - 1} -")
        c.restoreState()

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.pdf")
    doc = SimpleDocTemplate(str(tmp), pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=20 * mm, bottomMargin=18 * mm,
                            title=f"{info.title} 問題冊子", author="過去問テスト採点")
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    if placed:
        _overlay(tmp, placed)
    tmp.replace(path)
    return path


def _reader(path: Path) -> pypdf.PdfReader:
    r = pypdf.PdfReader(str(path))
    if r.is_encrypted:  # IPA の PDF は印刷・抽出の制限付きのことがある（開くパスワードはない）
        r.decrypt("")
    return r


def _overlay(pdf: Path, placed: list) -> None:
    from reportlab.pdfgen import canvas as rl_canvas
    out = pypdf.PdfReader(str(pdf))
    w = pypdf.PdfWriter(clone_from=out)
    readers: dict[Path, pypdf.PdfReader] = {}
    stamps: dict[int, list] = {}
    for page_no, x, y, f in placed:
        r = readers.setdefault(f.src, _reader(f.src))
        one = pypdf.PdfWriter()
        src = one.add_page(r.pages[f.page])  # 元を書き換えないよう、そのページだけの写しを使う
        x0, y0, x1, y1 = f.bbox
        src.mediabox = RectangleObject([x0, y0, x1, y1])
        src.cropbox = RectangleObject([x0, y0, x1, y1])
        w.pages[page_no].merge_transformed_page(src, Transformation().translate(-x0, -y0).scale(f.scale).translate(x, y))
        if f.label:
            lx0, ly0, lx1, ly1 = f.label
            stamps.setdefault(page_no, []).append((x + (lx0 - x0) * f.scale, y + (ly0 - y0) * f.scale, (lx1 - lx0) * f.scale,
                                                   (ly1 - ly0) * f.scale, f.no))
    if stamps:
        # 元の問番号を白で隠し、この冊子の番号を書く（範囲を重ねた後に、いちばん上に重ねる）
        mono, prop = register()
        buf = pdf.with_suffix(".stamp.pdf")
        c = rl_canvas.Canvas(str(buf), pagesize=A4)
        for page_no in range(len(w.pages)):
            for sx, sy, sw, sh, no in stamps.get(page_no, []):
                c.setFillColor(colors.white)
                c.rect(sx - 0.5, sy - 0.5, sw + 1, sh + 1, stroke=0, fill=1)
                c.setFillColor(colors.black)
                size = min(sh * 0.9, 11)
                while size > 5 and pdfmetrics.stringWidth(f"問{no}", prop, size) > sw + 4:  # 元の番号より長い番号は小さく
                    size -= 0.5
                c.setFont(prop, size)
                c.drawString(sx, sy + (sh - size) / 2 + size * 0.15, f"問{no}")
            c.showPage()
        c.save()
        st = pypdf.PdfReader(str(buf))
        for page_no in stamps:
            w.pages[page_no].merge_page(st.pages[page_no])
        buf.unlink()
    w.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)  # 同じページの写しのフォントなどを 1 つにまとめる
    w.write(str(pdf))

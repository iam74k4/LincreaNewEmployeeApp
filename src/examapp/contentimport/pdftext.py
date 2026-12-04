"""PDF のページから、文字の行と図（線・画像）の位置を取り出す（pypdfium2）。

座標は PDF の座標（pt、左下が原点、y は上に向かって増える）。IPA の PDF は内容の抽出に制限があっても、
表示用の文字情報は読めるので、そのまま位置を使う（本文を書き換えたり配ったりはしない。要件 §2.4）。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium


@dataclass
class Line:
    page: int
    x0: float
    y0: float   # 下
    x1: float
    y1: float   # 上
    text: str
    chars: list[tuple[str, tuple[float, float, float, float]]] = field(default_factory=list, repr=False)

    @property
    def norm(self) -> str:
        """全角の数字・英字をそろえ、空白を除いた文字列（判定用）。"""
        return unicodedata.normalize("NFKC", self.text).replace(" ", "").replace("　", "")

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Box:
    """図など、文字以外の描画（線・塗り・画像）の範囲。"""
    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class PageInfo:
    index: int
    width: float
    height: float
    lines: list[Line]
    boxes: list[Box]


class NoTextError(ValueError):
    """文字の情報がない PDF（スキャンした画像だけの PDF など）。"""


def _lines(tp, page: int, split_gap: float | None = None) -> list[Line]:
    """文字を行にまとめる。split_gap（文字の高さの何倍）を超える横のすき間では、別の行に分ける（2 段組みの左右の段など）。"""
    n = tp.count_chars()
    chars = []
    for i in range(n):
        ch = tp.get_text_range(i, 1)
        if not ch or ch in "\r\n":
            continue
        x0, y0, x1, y1 = tp.get_charbox(i, loose=True)  # 字形でなく字の枠（同じ行で高さがそろう）
        if x1 <= x0 and y1 <= y0 and not ch.strip():
            continue
        chars.append((ch, (x0, y0, x1, y1)))
    # 文字の高さの中心で行にまとめる（同じ行は中心の差が文字の高さの半分以内）
    rows: list[list] = []
    for ch, b in sorted(chars, key=lambda c: (-(c[1][1] + c[1][3]) / 2, c[1][0])):
        cy, h = (b[1] + b[3]) / 2, max(b[3] - b[1], 1.0)
        if rows and abs(rows[-1][0] - cy) <= max(h, rows[-1][1]) * 0.5:
            rows[-1][2].append((ch, b))
        else:
            rows.append([cy, h, [(ch, b)]])
    pieces = []
    for _, _, cs in rows:
        cs.sort(key=lambda c: c[1][0])
        cur = []
        for ch, b in cs:
            if split_gap and cur and ch.strip():
                last = next((bb for c2, bb in reversed(cur) if c2.strip()), None)
                if last and b[0] - last[2] > split_gap * max(b[3] - b[1], last[3] - last[1], 4):
                    pieces.append(cur)
                    cur = []
            cur.append((ch, b))
        pieces.append(cur)
    out = []
    for cs in pieces:
        text, prev = "", None
        for ch, b in cs:
            if prev is not None and b[0] - prev > max(b[3] - b[1], 4) * 0.6 and not ch.isspace() and not text.endswith(" "):
                text += " "  # 離れた文字の間は空白で区切る（表の列など）
            text += ch
            prev = b[2]
        real = [b for ch, b in cs if ch.strip()]
        if not real:
            continue
        out.append(Line(page, min(b[0] for b in real), min(b[1] for b in real), max(b[2] for b in real), max(b[3] for b in real),
                        text.strip(), [(ch, b) for ch, b in cs if ch.strip()]))
    return out


def _boxes(pg, page: int, w: float, h: float) -> list[Box]:
    out = []

    def add(x0, y0, x1, y1):
        if x1 - x0 > w * 0.9 and y1 - y0 > h * 0.8:  # ページ全体の枠・背景は除く
            return
        if x1 - x0 < 0.3 and y1 - y0 < 0.3:
            return
        out.append(Box(page, max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)))

    def walk(objs, matrix=None, depth=0):
        for obj in objs:
            if obj.type == 1:  # 文字は行として扱う
                continue
            b = obj.get_bounds()
            if matrix is not None:
                b = matrix.on_rect(*b)
            if obj.type == 5 and depth < 3 and (b[2] - b[0] > w * 0.5 or b[3] - b[1] > h * 0.5):
                # ページの大部分を包むフォーム（XObject）は、中の描画を見る
                m = obj.get_matrix() if matrix is None else obj.get_matrix().multiply(matrix)
                walk(pg.get_objects(form=obj, max_depth=1, level=depth + 1), m, depth + 1)
                continue
            add(*b)

    walk(pg.get_objects(max_depth=1))
    return out


def read(path: str | Path, split_gap: float | None = None) -> list[PageInfo]:
    """PDF の全ページの行と図の位置。文字がまったくなければ NoTextError。"""
    doc = pdfium.PdfDocument(str(path))
    try:
        pages = []
        for i in range(len(doc)):
            pg = doc[i]
            w, h = pg.get_size()
            tp = pg.get_textpage()
            pages.append(PageInfo(i, w, h, _lines(tp, i, split_gap), _boxes(pg, i, w, h)))
            tp.close()
            pg.close()
    finally:
        doc.close()
    if not any(p.lines for p in pages):
        raise NoTextError("文字の情報がない PDF です（スキャンした画像の PDF は取り込めません。IPA の公開 PDF をそのまま使ってください）")
    return pages


def full_text(path: str | Path) -> list[str]:
    """ページを上から順に読んだ行の文字列（解答例の表の読み取り用）。"""
    return [ln.text for p in read(path) for ln in p.lines]

"""IPA の問題冊子の PDF を、問題ごとの範囲（切り出す領域）に分ける（要件 §2.4・F-600）。

やり方:
1. 各ページの文字の行と図の位置を読む（pdftext）。上下の余白にあるページ番号・柱は除く。
2. 行頭の「問N」を探し、1 から順に続く並び（最も長い並び）を問題の始まりとする。表紙の「問1〜問100」などは
   左端の位置と並びで除かれる。2 段組みのページは、左の段 → 右の段の順に読む。
3. 問N の始まりから問N+1 の始まりの直前までが問N。ページや段をまたぐ場合は、部分ごとの領域にする。
4. 「〔中問A〕次の文章を読んで，問86〜89 に答えよ」のような文章（中問）は、その前の問題から外し、
   参照される問題の前に付ける（冊子では同じ文章を続けて 2 回は置かない）。
5. 最後の問題は、選択肢（ア〜エ）がそろうところまで。「問題は終わり」などの行で止める。

領域は PDF の座標（pt）。冊子ではこの範囲をベクターのまま重ねる（booklet.py）。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import pdftext
from .pdftext import Box, Line, PageInfo

START = re.compile(r"^問\s?(\d{1,3})(?!\d)(?!\s*(?:[～〜~ー－\-]|から|まで|及び|と|,|、)\s*(?:問\s*)?\d?)(?!\s*(?:から|まで|は|の|を|に)\s)")
INTRO = re.compile(r"中問|次の.{0,60}(?:読んで|基づいて|もとに|参照して).{0,40}問\s*\d+|問\s*(\d+)\s*[～〜~ー－\-]\s*(?:問\s*)?(\d+)\s*(?:は|に|の|まで)")
RANGE = re.compile(r"問\s*(\d+)\s*(?:[～〜~ー－\-]|から)\s*(?:問\s*)?(\d+)")
END = re.compile(r"問題は(?:これで)?終わり|以上で問題は終わり|^\(?以下余白\)?$|^メモ用紙$|^〔?メモ用紙〕?$")
PAGE_NO = re.compile(r"^[-－―‐−ー—(（\s]*\d{1,3}[-－―‐−ー—)）\s]*$")
CHOICE = {k: re.compile(rf"(?:^|\s){k}(?:\s|$)") for k in "アイウエ"}
BAND = 0.06   # 上下の余白（ページの高さに対する割合）
PAD = 2.0     # 領域の上下に足す余白（pt）


@dataclass
class Part:
    page: int
    bbox: tuple[float, float, float, float]  # x0, y0, x1, y1（PDF の座標）

    def as_dict(self) -> dict:
        return {"page": self.page, "bbox": [round(v, 2) for v in self.bbox]}


@dataclass
class SplitQuestion:
    no: int
    parts: list[Part]
    label: dict                       # {"part": 0, "bbox": [...]}（元の「問N」の位置。冊子で番号を付け直す）
    text: str
    intro: list[Part] = field(default_factory=list)  # 中問の文章（参照される問題の前に置く）
    intro_id: str = ""
    issues: list[str] = field(default_factory=list)

    def region(self) -> dict:
        r = {"pages": [p.as_dict() for p in self.parts], "label": self.label}
        if self.intro:
            r["intro"] = {"id": self.intro_id, "pages": [p.as_dict() for p in self.intro]}
        return r


@dataclass
class SplitResult:
    questions: list[SplitQuestion]
    pages: int
    columns: int
    warnings: list[str] = field(default_factory=list)


def _nfkc(s: str) -> str:
    return unicodedata.normalize("NFKC", s)


def _margins(pages: list[PageInfo]) -> set[int]:
    """上下の余白にある、ページ番号・柱（どのページにもある行）の id。"""
    counts: dict[str, int] = {}
    banded = []
    for p in pages:
        for ln in p.lines:
            if ln.y0 > p.height * (1 - BAND) - 4 or ln.y1 < p.height * BAND + 4:
                key = re.sub(r"\d+", "#", ln.norm)
                banded.append((ln, key))
                counts[key] = counts.get(key, 0) + 1
    need = max(3, len(pages) * 0.4)
    return {id(ln) for ln, key in banded if PAGE_NO.match(_nfkc(ln.text)) or counts[key] >= need}


def _content(p: PageInfo, skip: set[int]) -> tuple[list[Line], list[Box]]:
    lines = [ln for ln in p.lines if id(ln) not in skip]
    boxes = [b for b in p.boxes
             if not ((b.cy > p.height * (1 - BAND) or b.cy < p.height * BAND) and b.y1 - b.y0 < 3)  # 柱の罫線
             and not (b.y1 - b.y0 > p.height * 0.5 and b.x1 - b.x0 < 3)]                          # 段の区切り線
    return lines, boxes


def _pct(vals: list[float], q: float) -> float:
    v = sorted(vals)
    return v[min(len(v) - 1, max(0, int(len(v) * q)))]


def _chain(cands: list[tuple[int, Line]], dev_of) -> list[tuple[int, Line]]:
    """1, 2, 3, … と続く最も長い並び。同じ長さなら左端がそろっている方（dev_of は左端のずれ）。"""
    best: list[tuple[int, float, int]] = []  # (長さ, ずれの合計, 前の添字)
    for i, (n, ln) in enumerate(cands):
        dev = dev_of(ln)
        cur = (1 if n == 1 else 0, dev, -1)
        for j in range(i):
            if cands[j][0] == n - 1 and best[j][0] > 0:
                cand = (best[j][0] + 1, best[j][1] + dev, j)
                if cand[0] > cur[0] or (cand[0] == cur[0] and cand[1] <= cur[1]):  # 同じなら近い方（後ろ）
                    cur = cand
        best.append(cur)
    if not best or max(b[0] for b in best) == 0:
        return []
    i = max(range(len(best)), key=lambda k: (best[k][0], -best[k][1]))
    out = []
    while i >= 0:
        out.append(cands[i])
        i = best[i][2]
    return out[::-1]


def _has_choices(text: str) -> bool:
    lines = _nfkc(text).splitlines()
    return all(any(CHOICE[k].search(ln) for ln in lines) for k in "アイウエ")


def split(path: str | Path) -> SplitResult:
    pages = pdftext.read(path, split_gap=2.5)
    skip = _margins(pages)
    content = {p.index: _content(p, skip) for p in pages}

    # 問題の始まりの候補（行頭の「問N」）
    cands = []
    for p in pages:
        for ln in content[p.index][0]:
            m = START.match(_nfkc(ln.text))
            if m:
                cands.append((int(m.group(1)), ln))
    if not cands:
        raise ValueError("「問1」などの問題の始まりが見つかりません（IPA の問題冊子の PDF か確かめてください）")

    # 2 段組みかどうか: 始まりがページの左側と中央より右の両方にある
    w = pages[0].width
    left = [ln for _, ln in cands if ln.x0 < w * 0.3]
    right = [ln for _, ln in cands if ln.x0 > w * 0.45]
    columns = 2 if len(right) >= 3 and len(left) >= 3 else 1

    def col_of(x: float, page_w: float) -> int:
        return 0 if columns == 1 or x < page_w / 2 else 1

    def order(ln: Line) -> tuple:
        return (ln.page, col_of(ln.cx, pages[ln.page].width), -ln.y1)

    cands.sort(key=lambda c: order(c[1]))
    mode_x: dict[int, float] = {}  # 段ごとの「問N」の左端（最も多い位置）
    for col in range(columns):
        xs = [round(ln.x0) for _, ln in cands if col_of(ln.cx, pages[ln.page].width) == col]
        if xs:
            mode_x[col] = max(set(xs), key=xs.count)
    starts = _chain(cands, lambda ln: abs(ln.x0 - mode_x.get(col_of(ln.cx, pages[ln.page].width), ln.x0)))
    if not starts:
        raise ValueError("問1 から始まる問題の並びが見つかりません")

    # 段ごとの本文の左右の端（文書全体で。区切り線などは外れ値として除く）
    first_page = starts[0][1].page
    col_x = []
    for col in range(columns):
        its = [it for i in range(first_page, len(pages)) for it in content[i][0] + content[i][1] if col_of(it.cx, pages[i].width) == col]
        lo, hi = (_pct([it.x0 for it in its], 0.01), _pct([it.x1 for it in its], 0.99)) if its else (0, w)
        if columns == 2:  # 段の境（ページの中央）は越えない
            lo, hi = (lo, min(hi, w / 2 - 1)) if col == 0 else (max(lo, w / 2 + 1), hi)
        col_x.append((lo, hi))

    # 読む順の「流れ」（ページ × 段）と、その中の要素
    flows: list[tuple[int, int]] = [(pg, c) for pg in range(first_page, len(pages)) for c in range(columns)]
    findex = {f: i for i, f in enumerate(flows)}
    items: dict[int, list] = {i: [] for i in range(len(flows))}
    for pg in range(first_page, len(pages)):
        for it in content[pg][0] + content[pg][1]:
            items[findex[(pg, col_of(it.cx, pages[pg].width))]].append(it)

    def flow_of(ln: Line) -> int:
        return findex[(ln.page, col_of(ln.cx, pages[ln.page].width))]

    def slice_items(f: int, top: float | None, bottom: float | None) -> list:
        return [it for it in items[f] if (top is None or it.cy <= top) and (bottom is None or it.cy > bottom)]

    def span(a: tuple[int, float], b: tuple[int, float] | None, max_flows: int | None = None) -> list[tuple[int, list]]:
        """位置 a（流れ, 上端）から b の直前まで。b がなければ max_flows 個の流れまで。"""
        out = []
        last = b[0] if b else min(len(flows) - 1, a[0] + (max_flows or 0))
        for f in range(a[0], last + 1):
            top = a[1] if f == a[0] else None
            bottom = b[1] if b and f == b[0] else None
            its = slice_items(f, top, bottom)
            if its:
                out.append((f, its))
        return out

    def to_parts(segs: list[tuple[int, list]]) -> list[Part]:
        parts = []
        for f, its in segs:
            pg, c = flows[f]
            x0, x1 = col_x[c]
            x0, x1 = min(x0, min(i.x0 for i in its)), max(x1, max(i.x1 for i in its))
            y0, y1 = min(i.y0 for i in its) - PAD, max(i.y1 for i in its) + PAD
            parts.append(Part(pg, (max(0, x0 - PAD), max(0, y0), min(pages[pg].width, x1 + PAD), min(pages[pg].height, y1))))
        return parts

    def text_of(segs: list[tuple[int, list]]) -> str:
        return "\n".join(it.text for _, its in segs for it in sorted((i for i in its if isinstance(i, Line)), key=lambda i: (-round(i.y1 / 3), i.x0)))

    out: list[SplitQuestion] = []
    intros: dict[int, tuple[str, list[Part]]] = {}
    warnings: list[str] = []
    for k, (no, ln) in enumerate(starts):
        a = (flow_of(ln), ln.y1 + 1)
        if k + 1 < len(starts):
            nxt = starts[k + 1][1]
            segs = span(a, (flow_of(nxt), nxt.y1))
        else:
            segs = []
            for f, its in span(a, None, max_flows=2 * columns):
                cut = [i for i in its if isinstance(i, Line) and END.search(_nfkc(i.text).strip())]
                if cut:
                    top_cut = max(i.y1 for i in cut)
                    its = [i for i in its if i.cy > top_cut]
                if its:
                    segs.append((f, its))
                if cut or _has_choices(text_of(segs)):
                    break
        # 中問の文章: 問題の後ろにある「中問」「次の…問N〜M に答えよ」から後ろを切り離す
        intro_at = None
        for si, (f, its) in enumerate(segs):
            for it in sorted((i for i in its if isinstance(i, Line) and i is not ln), key=lambda i: -i.y1):
                if INTRO.search(_nfkc(it.text)) and _has_choices(text_of(segs[:si] + [(f, [i for i in its if i.cy > it.y1])])):
                    intro_at = (si, it)
                    break
            if intro_at:
                break
        if intro_at:
            si, it = intro_at
            f, its = segs[si]
            mine = segs[:si] + ([(f, [i for i in its if i.cy > it.y1])] if any(i.cy > it.y1 for i in its) else [])
            rest = [(f, [i for i in its if i.cy <= it.y1])] + segs[si + 1:]
            rng = RANGE.search(_nfkc(" ".join(i.text for _, s in rest for i in s if isinstance(i, Line))[:300]))
            nums = range(int(rng.group(1)), int(rng.group(2)) + 1) if rng else range(no + 1, no + 2)
            if not rng:
                warnings.append(f"問{no} の後ろの文章（中問）がどの問題のものか読み取れません。問{no + 1} に付けました")
            parts = to_parts(rest)
            for n in nums:
                intros[n] = (f"intro-{no + 1}", parts)
            segs = mine
        q = SplitQuestion(no, to_parts(segs), {}, text_of(segs))
        # 元の「問N」の位置（冊子で番号を付け直すときに隠す）
        lab = []
        for ch, b in ln.chars:
            if _nfkc(ch) == "問" or (_nfkc(ch).isdigit() and lab):
                lab.append(b)
            elif lab:
                break
        if lab and q.parts:
            q.label = {"part": 0, "bbox": [round(min(b[0] for b in lab) - 0.5, 2), round(min(b[1] for b in lab) - 0.5, 2),
                                           round(max(b[2] for b in lab) + 0.5, 2), round(max(b[3] for b in lab) + 0.5, 2)]}
        if not q.parts:
            q.issues.append("問題の範囲が空です")
        elif not _has_choices(q.text):
            q.issues.append("選択肢（ア〜エ）が見つかりません。切り出しを確かめてください")
        if len(q.parts) > 2 * columns:
            q.issues.append("問題の範囲が長すぎます（ページの区切りを読み違えた可能性）")
        out.append(q)
    for q in out:
        if q.no in intros:
            q.intro_id, q.intro = intros[q.no]  # 本文（text）には中問の文章を含めない（同一問題の判定は問題ごと）
    return SplitResult(out, len(pages), columns, warnings)

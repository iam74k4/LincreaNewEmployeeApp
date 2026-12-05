"""スキャンした答案の読取（補正・特定・欄の読取）。

処理の順: ページの画像 → 四隅のマーカーで用紙の座標にそろえる（候補を順に試す）→ QR で用紙を特定 →
その用紙のレイアウトで枠線の位置を検証 → 欄を切り出して読む。
欄の読取は差し替え口（CellReader）にしてある。本番は手書きで学習したモデル（handwriting.ModelReader・ONNX）で読む。
字形の照合（TemplateReader）は、モデルが使えないときの予備と、見本の作成用（技術検討書 §4・要件 §8）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Protocol

import cv2
import numpy as np

from . import sheets
from .fonts import path_for_pillow

DPI = 200
CORNERS = ("top_left", "top_right", "bottom_right", "bottom_left")
FRAME_MIN = 0.8   # 枠線の一致度がこれ未満なら補正に失敗したとみなす
LOW_CONFIDENCE = 0.80


def mm2px(v: float, dpi: int) -> float:
    return v * dpi / 25.4


# ---------------------------------------------------------------------------
# ページの画像
# ---------------------------------------------------------------------------

def load_pages(path: Path, dpi: int = DPI) -> Iterator[np.ndarray]:
    """PDF は各ページを画像に、画像ファイルはそのまま（グレー）。日本語のパスでも読めるようにする。"""
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(path))
        try:
            for i in range(len(doc)):
                yield np.asarray(doc[i].render(scale=dpi / 72, grayscale=True).to_pil().convert("L"))
        finally:
            doc.close()
        return
    data = np.fromfile(str(path), np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError("画像として読めないファイルです")
    yield normalize_scale(img, dpi)


def normalize_scale(img: np.ndarray, dpi: int = DPI) -> np.ndarray:
    """画像の大きさを、A4 を dpi で読んだときの大きさに合わせる（写真や解像度の違うスキャン）。"""
    h, w = img.shape
    want = mm2px(210, dpi) if h >= w else mm2px(297, dpi)
    s = want / w
    if abs(s - 1) < 0.03:
        return img
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)


# ---------------------------------------------------------------------------
# 補正
# ---------------------------------------------------------------------------

def find_markers(gray: np.ndarray, dpi: int) -> dict:
    """四隅の位置合わせマーカー（黒く塗りつぶした 7mm の正方形）の中心を探す。"""
    _, th = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    expect = mm2px(sheets.MARKER_SIZE, dpi)
    cands = []
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if not (0.8 * expect < w < 1.25 * expect and 0.8 * expect < h < 1.25 * expect):
            continue
        if th[y:y + h, x:x + w].mean() / 255 < 0.85:  # QR の位置検出パターンなど白抜きの模様を除く
            continue
        cands.append((x + w / 2, y + h / 2))
    H, W = gray.shape
    reach = mm2px(40, dpi)
    corner_xy = {"top_left": (0, 0), "top_right": (W, 0), "bottom_right": (W, H), "bottom_left": (0, H)}
    found = {}
    for name, (cx, cy) in corner_xy.items():
        near = [p for p in cands if abs(p[0] - cx) < reach and abs(p[1] - cy) < reach]
        if near:
            found[name] = min(near, key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
    return found


def _targets(dpi: int) -> dict:
    H = mm2px(sheets.PAGE["h"], dpi)
    return {m["name"]: (mm2px(m["x"] + m["size"] / 2, dpi), H - mm2px(m["y"] + m["size"] / 2, dpi)) for m in sheets.markers()}


def _shape_ok(src: dict, dst: dict, names) -> bool:
    ps = [np.float64(src[n]) for n in names]
    pd = [np.float64(dst[n]) for n in names]
    scales = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            ds, dd = np.linalg.norm(ps[i] - ps[j]), np.linalg.norm(pd[i] - pd[j])
            if ds < 1:
                return False
            scales.append(ds / dd)
    s = np.median(scales)
    return 0.85 < s < 1.15 and all(abs(x / s - 1) < 0.02 for x in scales)


def candidates(gray: np.ndarray, dpi: int) -> tuple[list[np.ndarray], int]:
    """マーカーから作った補正の候補（4 点の射影変換、だめなら 3 点のアフィン変換）。"""
    found = find_markers(gray, dpi)
    dst = _targets(dpi)
    W, H = int(mm2px(sheets.PAGE["w"], dpi)), int(mm2px(sheets.PAGE["h"], dpi))
    tries = []
    if len(found) == 4 and _shape_ok(found, dst, CORNERS):
        tries.append(CORNERS)
    if len(found) >= 3:
        for t in [CORNERS[:3], CORNERS[1:], (CORNERS[2], CORNERS[3], CORNERS[0]), (CORNERS[3], CORNERS[0], CORNERS[1])]:
            if all(n in found for n in t) and _shape_ok(found, dst, t):
                tries.append(t)
    out = []
    for names in tries:
        src = np.float32([found[n] for n in names])
        d = np.float32([dst[n] for n in names])
        if len(names) == 4:
            out.append(cv2.warpPerspective(gray, cv2.getPerspectiveTransform(src, d), (W, H), borderValue=255))
        else:
            out.append(cv2.warpAffine(gray, cv2.getAffineTransform(src, d), (W, H), borderValue=255))
    return out, len(found)


def frame_score(rect: np.ndarray, layout: dict, dpi: int) -> float:
    """補正後の画像で、解答欄の枠線が予定の位置にあるか（0〜1）。"""
    H = rect.shape[0]
    band = max(2, int(mm2px(0.4, dpi)))
    scores = []
    for b in layout["answer_boxes"]:
        x0, x1 = int(mm2px(b["x"], dpi)), int(mm2px(b["x"] + b["w"], dpi))
        y0, y1 = int(H - mm2px(b["y"] + b["h"], dpi)), int(H - mm2px(b["y"], dpi))
        edges = [rect[max(0, y0 - band):y0 + band + 1, x0:x1].min(axis=0), rect[max(0, y1 - band):y1 + band + 1, x0:x1].min(axis=0),
                 rect[y0:y1, max(0, x0 - band):x0 + band + 1].min(axis=1), rect[y0:y1, max(0, x1 - band):x1 + band + 1].min(axis=1)]
        scores.append(float(np.mean([(e < 128).mean() for e in edges])))
    return float(np.median(scores)) if scores else 0.0


# ---------------------------------------------------------------------------
# QR
# ---------------------------------------------------------------------------

def read_qr(img: np.ndarray) -> str | None:
    try:
        import zxingcpp
        for r in zxingcpp.read_barcodes(img):
            if r.text:
                return r.text
    except ImportError:  # pragma: no cover
        pass
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
    return text or None


def read_qr_region(rect: np.ndarray, dpi: int) -> tuple[str | None, bool]:
    """QR があるはずの位置だけを読む。戻り値: (内容, 上下逆か)。"""
    H = rect.shape[0]
    q, pad = sheets.QR, 5
    x0, x1 = int(mm2px(q["x"] - pad, dpi)), int(mm2px(q["x"] + q["size"] + pad, dpi))
    y0, y1 = int(H - mm2px(q["y"] + q["size"] + pad, dpi)), int(H - mm2px(q["y"] - pad, dpi))
    for flipped, img in ((False, rect), (True, cv2.rotate(rect, cv2.ROTATE_180))):
        crop = img[y0:y1, x0:x1]
        big = cv2.resize(crop, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        _, bw = cv2.threshold(big, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        for cand in (crop, big, bw):
            text = read_qr(cand)
            if text:
                return text, flipped
    return None, False


# ---------------------------------------------------------------------------
# 欄の読取
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CellRead:
    value: str        # "1"〜"4"、"" は無解答、"複数"
    confidence: float
    kind: str         # blank / digit / kana（ア〜エで記入）/ multiple / other（読めない字。value は仮の値）


class CellReader(Protocol):
    name: str

    def read(self, cell: np.ndarray) -> CellRead: ...


def _normalize_glyph(cell: np.ndarray):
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


class TemplateReader:
    """字形の照合で読む（見本・試作用）。手書きには学習済みモデルが必要。"""
    name = "template-v1"

    def __init__(self, box_px: int = int(mm2px(11, DPI))):
        from PIL import Image, ImageDraw, ImageFont
        font = ImageFont.truetype(path_for_pillow(), int(box_px * 0.62))
        self.temps = {}
        for d in "1234":
            arr = []
            for ang in range(-10, 11, 2):
                t = Image.new("L", (box_px * 2, box_px * 2), 255)
                ImageDraw.Draw(t).text((box_px, box_px), d, font=font, fill=0, anchor="mm", stroke_width=1, stroke_fill=0)
                g = _normalize_glyph(np.asarray(t.rotate(ang, resample=Image.BICUBIC, fillcolor=255)))
                if g is not None:
                    arr.append(g)
            self.temps[d] = arr

    def read(self, cell: np.ndarray) -> CellRead:
        _, th = cv2.threshold(cell, 160, 255, cv2.THRESH_BINARY_INV)
        if th.mean() / 255 < 0.008:
            return CellRead("", 0.99, "blank")
        ys, xs = np.nonzero(th)
        w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        _, _, stats, _ = cv2.connectedComponentsWithStats(th)
        big = [st for st in stats[1:] if st[cv2.CC_STAT_AREA] > 0.15 * th.sum() / 255]
        if len(big) >= 2 or w > h * 1.25:
            return CellRead("複数", 0.55, "multiple")
        g = _normalize_glyph(cell)
        scores = {d: max(float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED)[0][0]) for t in ts) for d, ts in self.temps.items()}
        (best, s1), (_, s2) = sorted(scores.items(), key=lambda kv: -kv[1])[:2]
        conf = max(0.0, min(0.999, s1 - max(0.0, s2 - 0.5) * 0.5))
        return CellRead(best, round(conf, 3), "digit")


def cell_image(rect: np.ndarray, box: dict, dpi: int, inset: float = 1.0) -> np.ndarray:
    H = rect.shape[0]
    x0, x1 = int(mm2px(box["x"] + inset, dpi)), int(mm2px(box["x"] + box["w"] - inset, dpi))
    y0, y1 = int(H - mm2px(box["y"] + box["h"] - inset, dpi)), int(H - mm2px(box["y"] + inset, dpi))
    return rect[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]   # 枠の外側まで切るとき（inset < 0）も、画像の端で止める


# ---------------------------------------------------------------------------
# 1 ページの処理
# ---------------------------------------------------------------------------

@dataclass
class PageResult:
    status: str                    # ok / unreadable / unknown
    markers: int = 0
    frame: float = 0.0
    rotated180: bool = False
    payload: str | None = None
    sheet: tuple[str, str, str] | None = None  # (テスト回, 受講者, 用紙ID)
    reason: str = ""
    image: np.ndarray | None = None            # ok なら補正後、それ以外は元の画像
    cells: dict[int, CellRead] = field(default_factory=dict)


def process_page(gray: np.ndarray, layout_for: Callable[[str], dict | None], reader: CellReader, dpi: int = DPI) -> PageResult:
    """1 ページを補正・特定・読取する。layout_for(用紙ID) は、その用紙のレイアウト（なければ None）。"""
    cands, n_markers = candidates(gray, dpi)
    if not cands:
        return PageResult("unreadable", n_markers, reason="四隅のマーカーが見つからない（3 つ未満、または配置が用紙と合わない）", image=gray)
    best = PageResult("unreadable", n_markers, reason="QR を読めない", image=gray)
    for img in cands:
        text, flipped = read_qr_region(img, dpi)
        if not text:
            continue
        parsed = sheets.parse_payload(text)
        if not parsed:
            return PageResult("unknown", n_markers, payload=text, reason="このアプリの解答用紙ではない QR", image=gray)
        lay = layout_for(parsed[2])
        if lay is None:
            return PageResult("unknown", n_markers, payload=text, sheet=parsed, reason="登録されていない用紙（削除したテスト回など）", image=gray)
        if flipped:
            img = cv2.rotate(img, cv2.ROTATE_180)
        score = frame_score(img, lay, dpi)
        if score < FRAME_MIN:
            best = PageResult("unreadable", n_markers, round(score, 3), flipped, text, parsed, "補正後の枠線の位置が合わない", gray)
            continue
        crops = [cell_image(img, b, dpi) for b in lay["answer_boxes"]]
        reads = reader.read_batch(crops) if hasattr(reader, "read_batch") else [reader.read(c) for c in crops]
        cells = {b["question"]: r for b, r in zip(lay["answer_boxes"], reads)}
        return PageResult("ok", n_markers, round(score, 3), flipped, text, parsed, "", img, cells)
    return best


def save_jpeg(img: np.ndarray, path: Path, dpi_from: int = DPI, dpi_to: int = 150, quality: int = 80) -> None:
    """画面・印刷用に縮小して保存する（読取は元の解像度で済ませてある）。"""
    small = cv2.resize(img, None, fx=dpi_to / dpi_from, fy=dpi_to / dpi_from, interpolation=cv2.INTER_AREA) if dpi_to != dpi_from else img
    ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("画像を保存できない")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    buf.tofile(str(path))

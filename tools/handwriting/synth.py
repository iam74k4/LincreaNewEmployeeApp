"""学習用の欄の画像を作る（スキャンした解答欄に似せる）。

字の出どころは 3 つ:
- MNIST（手書き数字の公開データ。CC BY-SA 3.0）の 1〜4、それ以外の数字は「その他」に使う
- 線で描いた字（1〜4・ア〜エ。日本の書き方の違い: 「1」のひげと下線、「4」の閉じ・開き、「3」の平らな頭など）
- フォント（印字に近い字と、カタカナの形を増やすため）

これに、紙の色・鉛筆の濃さとかすれ・枠線の残り・消し跡・ごみ・スキャンのぼけ・白黒二値・JPEG・解像度の低さを加える。
作った画像は、アプリと同じ前処理（examapp.handwriting.prepare）を通してから学習に使う。
"""

from __future__ import annotations

import glob
import gzip
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from examapp.handwriting import CLASSES, KANA

DIGITS = ("1", "2", "3", "4")
# 分類ごとの割合（学習データ）。本番は数字が大半だが、空欄・複数・その他を見分ける力を付けるため多めに入れる
MIX = {"blank": 0.10, "1": 0.13, "2": 0.13, "3": 0.13, "4": 0.13, "ア": 0.03, "イ": 0.03, "ウ": 0.03, "エ": 0.03,
       "multiple": 0.12, "other": 0.14}


# ---------------------------------------------------------------------------
# MNIST
# ---------------------------------------------------------------------------

MNIST_FILES = {"train": ("train-images-idx3-ubyte.gz", "train-labels-idx1-ubyte.gz"),
               "test": ("t10k-images-idx3-ubyte.gz", "t10k-labels-idx1-ubyte.gz")}
MNIST_URL = "https://ossci-datasets.s3.amazonaws.com/mnist/"


def load_mnist(folder: Path, split: str) -> tuple[np.ndarray, np.ndarray]:
    """MNIST の画像（N, 28, 28）とラベル。train と test は書いた人が分かれている。"""
    imgs, labs = (Path(folder) / f for f in MNIST_FILES[split])
    with gzip.open(imgs) as f:
        x = np.frombuffer(f.read(), np.uint8, offset=16).reshape(-1, 28, 28)
    with gzip.open(labs) as f:
        y = np.frombuffer(f.read(), np.uint8, offset=8)
    return x, y


def download_mnist(folder: Path) -> None:
    import urllib.request
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for names in MNIST_FILES.values():
        for n in names:
            if not (folder / n).exists():
                urllib.request.urlretrieve(MNIST_URL + n, folder / n)


# ---------------------------------------------------------------------------
# フォント
# ---------------------------------------------------------------------------

FONT_DIRS = ["/usr/share/fonts", os.path.expanduser("~/.fonts"), "C:/Windows/Fonts", os.path.expandvars("%LOCALAPPDATA%/Microsoft/Windows/Fonts")]


def _renders(font: ImageFont.FreeTypeFont, ch: str) -> bool:
    m, z = font.getmask(ch), font.getmask("\uffff")
    return m.getbbox() is not None and (m.size != z.size or bytes(m) != bytes(z))


@lru_cache(maxsize=1)
def fonts() -> tuple[list[str], list[str]]:
    """(数字を描けるフォント, カタカナも描けるフォント)。"""
    files = sorted({f for d in FONT_DIRS for pat in ("**/*.ttf", "**/*.ttc", "**/*.otf") for f in glob.glob(os.path.join(d, pat), recursive=True)})
    digit, kana = [], []
    for f in files:
        if "emoji" in f.lower():
            continue
        try:
            ft = ImageFont.truetype(f, 40)
        except Exception:  # noqa: BLE001
            continue
        if all(_renders(ft, c) for c in "1234"):
            digit.append(f)
            if all(_renders(ft, c) for c in KANA):
                kana.append(f)
    return digit, kana


def font_glyph(rng: np.random.Generator, ch: str, pool: list[str]) -> np.ndarray | None:
    if not pool:
        return None
    ft = ImageFont.truetype(pool[rng.integers(len(pool))], 64)
    img = Image.new("L", (110, 110), 0)
    ImageDraw.Draw(img).text((55, 55), ch, font=ft, fill=255, anchor="mm")
    g = np.asarray(img, np.float32) / 255
    return _thickness(rng, g, 64)


# ---------------------------------------------------------------------------
# 線で描く字
# ---------------------------------------------------------------------------

# 単位正方形（x 右・y 下）の折れ線。smooth は角を丸めるか
STROKES: dict[str, list[tuple[list[list[tuple[float, float]]], bool]]] = {
    "1": [([[(0.5, 0.05), (0.5, 0.95)]], False),
          ([[(0.3, 0.25), (0.52, 0.05), (0.5, 0.95)]], False),
          ([[(0.3, 0.25), (0.52, 0.05), (0.5, 0.95)], [(0.28, 0.95), (0.72, 0.95)]], False)],
    "2": [([[(0.2, 0.25), (0.35, 0.08), (0.6, 0.05), (0.8, 0.2), (0.75, 0.45), (0.5, 0.7), (0.2, 0.95), (0.85, 0.95)]], True),
          ([[(0.18, 0.3), (0.3, 0.1), (0.55, 0.04), (0.78, 0.15), (0.78, 0.38), (0.2, 0.95), (0.4, 0.88), (0.85, 0.92)]], True)],
    "3": [([[(0.2, 0.15), (0.45, 0.05), (0.75, 0.12), (0.75, 0.35), (0.45, 0.48), (0.8, 0.6), (0.8, 0.85), (0.5, 0.97), (0.2, 0.88)]], True),
          ([[(0.2, 0.05), (0.8, 0.05), (0.45, 0.42), (0.8, 0.58), (0.82, 0.82), (0.5, 0.97), (0.18, 0.88)]], True)],
    "4": [([[(0.62, 0.95), (0.62, 0.05), (0.12, 0.66), (0.9, 0.66)]], False),
          ([[(0.42, 0.05), (0.18, 0.64), (0.9, 0.64)], [(0.66, 0.3), (0.66, 0.97)]], False),
          ([[(0.45, 0.05), (0.2, 0.6), (0.6, 0.62), (0.9, 0.6)], [(0.65, 0.35), (0.62, 0.97)]], True)],
    "ア": [([[(0.15, 0.15), (0.85, 0.15), (0.75, 0.35), (0.55, 0.5)], [(0.5, 0.35), (0.5, 0.6), (0.4, 0.85), (0.2, 0.97)]], True)],
    "イ": [([[(0.8, 0.05), (0.5, 0.4), (0.15, 0.6)], [(0.55, 0.35), (0.55, 0.97)]], True)],
    "ウ": [([[(0.5, 0.02), (0.5, 0.18)], [(0.2, 0.22), (0.2, 0.42)], [(0.2, 0.22), (0.8, 0.22), (0.76, 0.55), (0.55, 0.8), (0.3, 0.97)]], True)],
    "エ": [([[(0.2, 0.1), (0.8, 0.1)], [(0.5, 0.1), (0.5, 0.9)], [(0.1, 0.9), (0.9, 0.9)]], False)],
}


def _chaikin(pts: np.ndarray, n: int = 2) -> np.ndarray:
    for _ in range(n):
        q = 0.75 * pts[:-1] + 0.25 * pts[1:]
        r = 0.25 * pts[:-1] + 0.75 * pts[1:]
        pts = np.vstack([pts[:1], np.column_stack([q, r]).reshape(-1, 2), pts[-1:]])
    return pts


def draw_strokes(rng: np.random.Generator, strokes, smooth: bool, size: int = 96) -> np.ndarray:
    img = np.zeros((size, size), np.uint8)
    jit = rng.uniform(0.02, 0.06)
    th = int(rng.integers(3, 10))
    m = size * 0.12
    for st in strokes:
        p = np.array(st, np.float64) + rng.normal(0, jit, (len(st), 2))
        if smooth:
            p = _chaikin(p, 3)
        p = (m + p * (size - 2 * m) * 16).astype(np.int32)  # 小数点以下 4 ビット（滑らかに描く）
        cv2.polylines(img, [p], False, 255, th, cv2.LINE_AA, shift=4)
    return img.astype(np.float32) / 255


def stroke_glyph(rng: np.random.Generator, ch: str) -> np.ndarray:
    variants = STROKES[ch]
    strokes, smooth = variants[rng.integers(len(variants))]
    return draw_strokes(rng, strokes, smooth)


# ---------------------------------------------------------------------------
# その他（数字・カナ以外の書き込み）
# ---------------------------------------------------------------------------

def other_shape(rng: np.random.Generator) -> np.ndarray:
    size = 96
    img = np.zeros((size, size), np.uint8)
    th = int(rng.integers(3, 9))
    k = rng.integers(6)
    r = lambda a, b: int(rng.uniform(a, b) * size)  # noqa: E731
    if k == 0:    # ×
        cv2.line(img, (r(.1, .3), r(.1, .3)), (r(.7, .9), r(.7, .9)), 255, th, cv2.LINE_AA)
        cv2.line(img, (r(.7, .9), r(.1, .3)), (r(.1, .3), r(.7, .9)), 255, th, cv2.LINE_AA)
    elif k == 1:  # ✓
        a, b, c = (r(.1, .25), r(.45, .6)), (r(.35, .5), r(.75, .9)), (r(.75, .95), r(.05, .25))
        cv2.polylines(img, [np.array([a, b, c])], False, 255, th, cv2.LINE_AA)
    elif k == 2:  # ○
        cv2.ellipse(img, (size // 2, size // 2), (r(.25, .42), r(.25, .42)), int(rng.uniform(0, 180)), 0, int(rng.uniform(300, 360)), 255, th, cv2.LINE_AA)
    elif k == 3:  # 横線・斜めの短い線（縦に近い線は「1」と紛れるので作らない）
        y0 = r(.3, .7)
        cv2.line(img, (r(.05, .3), y0), (r(.7, .95), y0 + r(-.2, .2)), 255, th, cv2.LINE_AA)
    elif k == 4:  # ぐるぐる・なぐり書き
        p = np.cumsum(rng.normal(0, 0.12, (int(rng.integers(8, 25)), 2)), axis=0)
        p = (p - p.min(0)) / max(1e-6, np.ptp(p, 0).max())
        p = (0.15 * size + p * 0.7 * size).astype(np.int32)
        cv2.polylines(img, [p], False, 255, th, cv2.LINE_AA)
    else:         # 塗りつぶし
        cv2.ellipse(img, (size // 2, size // 2), (r(.15, .35), r(.12, .3)), int(rng.uniform(0, 180)), 0, 360, 255, -1, cv2.LINE_AA)
    return img.astype(np.float32) / 255


OTHER_CHARS = "05678９?ABCDEFGHKLMNPRSTUVWXYZabdefghkmnqrstuvwxyzオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモ"


# ---------------------------------------------------------------------------
# 欄に置く
# ---------------------------------------------------------------------------

def _thickness(rng: np.random.Generator, g: np.ndarray, ref: int) -> np.ndarray:
    k = int(rng.integers(-1, 3)) * max(1, ref // 32)
    if k > 0:
        g = cv2.dilate(g, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    elif k < 0:
        e = cv2.erode(g, np.ones((2, 2), np.uint8))
        g = e if e.max() > 0.5 else g
    return g


def _crop(g: np.ndarray) -> np.ndarray | None:
    ys, xs = np.nonzero(g > 0.1)
    if len(xs) == 0:
        return None
    return g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def place(canvas: np.ndarray, glyph: np.ndarray, rng: np.random.Generator, height: float, center: tuple[float, float],
          strength: float = 1.0, max_w: float | None = None) -> None:
    """字（インク 0〜1、任意の大きさ）を、高さ height（欄に対する割合）で center に置く。canvas に最大値で重ねる。"""
    g = _crop(glyph)
    if g is None:
        return
    S = canvas.shape[0]
    # 回転・せん断
    ang, sh = rng.uniform(-12, 12), rng.uniform(-0.25, 0.25)
    h, w = g.shape
    pad = int(max(h, w) * 0.4) + 2
    g = cv2.copyMakeBorder(g, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
    M = cv2.getRotationMatrix2D((g.shape[1] / 2, g.shape[0] / 2), ang, 1.0)
    M[0, 1] += sh
    M[0, 2] -= sh * g.shape[0] / 2
    g = _crop(cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), flags=cv2.INTER_LINEAR))
    if g is None:
        return
    h, w = g.shape
    th = max(3.0, height * S)
    tw = w * th / h * rng.uniform(0.8, 1.2)
    if max_w is not None and tw > max_w * S:
        th, tw = th * max_w * S / tw, max_w * S
    th, tw = max(2, int(round(th))), max(1, int(round(tw)))
    g = cv2.resize(g, (tw, th), interpolation=cv2.INTER_AREA)
    cx, cy = center[0] * S, center[1] * S
    x0, y0 = int(round(cx - tw / 2)), int(round(cy - th / 2))
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    ww, hh = min(tw - sx0, S - dx0), min(th - sy0, S - dy0)
    if ww > 0 and hh > 0:
        region = canvas[dy0:dy0 + hh, dx0:dx0 + ww]
        np.maximum(region, g[sy0:sy0 + hh, sx0:sx0 + ww] * strength, out=region)


@dataclass
class Sources:
    mnist_x: np.ndarray
    mnist_y: np.ndarray
    digit_fonts: list[str]
    kana_fonts: list[str]

    def __post_init__(self):
        self.by_digit = {d: np.nonzero(self.mnist_y == d)[0] for d in range(10)}

    def mnist(self, rng: np.random.Generator, d: int) -> np.ndarray:
        idx = self.by_digit[d]
        g = self.mnist_x[idx[rng.integers(len(idx))]].astype(np.float32) / 255
        g = cv2.resize(g, (84, 84), interpolation=cv2.INTER_CUBIC)
        return _thickness(rng, np.clip(g, 0, 1), 84)

    def glyph(self, rng: np.random.Generator, ch: str) -> np.ndarray:
        """1〜4・ア〜エの字。数字は MNIST 5 割・線 2.5 割・フォント 2.5 割、カナは線 6 割・フォント 4 割。"""
        u = rng.random()
        if ch in DIGITS:
            if u < 0.5 and len(self.mnist_x):
                return self.mnist(rng, int(ch))
            if u < 0.75:
                return stroke_glyph(rng, ch)
            return font_glyph(rng, ch, self.digit_fonts) if self.digit_fonts else stroke_glyph(rng, ch)
        if u < 0.6 or not self.kana_fonts:
            return stroke_glyph(rng, ch)
        return font_glyph(rng, ch, self.kana_fonts)

    def other(self, rng: np.random.Generator) -> np.ndarray:
        u = rng.random()
        if u < 0.35 and len(self.mnist_x):
            return self.mnist(rng, int(rng.choice([0, 5, 6, 7, 8, 9])))
        if u < 0.75:
            return other_shape(rng)
        ch = OTHER_CHARS[rng.integers(len(OTHER_CHARS))]
        pool = self.kana_fonts if ord(ch) > 0x3000 else self.digit_fonts
        return font_glyph(rng, ch, pool) if pool else other_shape(rng)


def _noise_field(rng: np.random.Generator, S: int, sigma: float) -> np.ndarray:
    n = rng.random((S, S)).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), sigma)
    return (n - n.min()) / max(1e-6, np.ptp(n))


def render_cell(rng: np.random.Generator, label: str, src: Sources, size: int | None = None) -> np.ndarray:
    """1 つの欄（グレー、uint8）。大きさは 200dpi で 6.7〜11mm の枠から 1mm 内側を切り抜いたくらい（約 37〜71 画素）。"""
    S = int(size or rng.integers(34, 78))
    ink = np.zeros((S, S), np.float32)
    main_h = rng.uniform(0.25, 0.42) if rng.random() < 0.1 else rng.uniform(0.42, 0.88)
    center = (0.5 + rng.uniform(-0.12, 0.12), 0.5 + rng.uniform(-0.12, 0.12))
    if label in DIGITS or label in KANA:
        place(ink, src.glyph(rng, label), rng, main_h, center, max_w=0.95)
    elif label == "multiple":
        n = 3 if rng.random() < 0.15 else 2
        chars = [str(rng.choice(list(DIGITS) + (list(KANA) if rng.random() < 0.15 else []))) for _ in range(n)]
        if n == 2 and chars[0] == chars[1] and rng.random() < 0.5:
            chars[1] = str(rng.choice([d for d in DIGITS if d != chars[0]]))
        mode = rng.random()
        h = rng.uniform(0.4, 0.75)
        for i, ch in enumerate(chars):
            if mode < 0.75:   # 横に並べる（いちばん多い）
                c = ((i + 0.5) / n + rng.uniform(-0.05, 0.05), 0.5 + rng.uniform(-0.1, 0.1))
                place(ink, src.glyph(rng, ch), rng, h, c, max_w=0.95 / n)
            elif mode < 0.9:  # 斜め・上下
                c = (0.3 + 0.4 * i / max(1, n - 1), (i + 0.5) / n)
                place(ink, src.glyph(rng, ch), rng, h * 0.8, c, max_w=0.6)
            else:             # 重ね書き
                place(ink, src.glyph(rng, ch), rng, h * 1.15, (0.5 + rng.uniform(-0.12, 0.12), 0.5), max_w=0.9)
    elif label == "other":
        place(ink, src.other(rng), rng, main_h, center, max_w=0.95)
    # 消し跡（消しゴムで消した字の薄い残り）。空欄に多い
    if rng.random() < (0.45 if label == "blank" else 0.2):
        res = np.zeros_like(ink)
        ch = str(rng.choice(DIGITS))
        place(res, src.glyph(rng, ch), rng, rng.uniform(0.4, 0.85), (0.5 + rng.uniform(-0.15, 0.15), 0.5 + rng.uniform(-0.15, 0.15)))
        res = cv2.GaussianBlur(res, (0, 0), rng.uniform(0.8, 2.0)) * rng.uniform(0.08, 0.32)
        ink = np.maximum(ink, res)
    # ごみ・紙の繊維
    if rng.random() < 0.3:
        for _ in range(int(rng.integers(1, 4))):
            cv2.circle(ink, (int(rng.integers(S)), int(rng.integers(S))), int(rng.integers(0, 2)), float(rng.uniform(0.3, 1.0)), -1)
    # 鉛筆のかすれ（線の中の濃さのむら）
    dark = rng.uniform(0.55, 1.0)
    ink = ink * dark * (1 - rng.uniform(0, 0.35) * _noise_field(rng, S, rng.uniform(0.6, 2.0)))
    # 紙とインクの色
    paper = rng.uniform(212, 252)
    black = rng.uniform(15, 80)
    grad = np.linspace(0, rng.uniform(-8, 8), S, dtype=np.float32)[None, :] if rng.random() < 0.3 else 0.0
    img = paper + grad - ink * (paper - black)
    # 枠線の残り（位置合わせの誤差で切り抜きに入った枠）
    if rng.random() < 0.35:
        for _ in range(int(rng.integers(1, 3))):
            t = int(rng.integers(1, 4))
            off = int(rng.integers(0, 3))
            v = paper - rng.uniform(0.6, 1.0) * (paper - black)
            a = 0 if rng.random() < 0.7 else int(rng.integers(0, S // 3))
            b = S - (0 if rng.random() < 0.7 else int(rng.integers(0, S // 3)))
            side = rng.integers(4)
            if side == 0:
                img[off:off + t, a:b] = v
            elif side == 1:
                img[S - off - t:S - off, a:b] = v
            elif side == 2:
                img[a:b, off:off + t] = v
            else:
                img[a:b, S - off - t:S - off] = v
    img = img + rng.normal(0, rng.uniform(0.5, 4.0), img.shape)
    # スキャン
    if rng.random() < 0.2:  # 解像度が低い（写真・低い dpi）
        f = rng.uniform(0.45, 0.8)
        img = cv2.resize(cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), (S, S), interpolation=cv2.INTER_LINEAR)
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.3, 1.0))
    img = np.clip(img, 0, 255).astype(np.uint8)
    if rng.random() < 0.12:  # 白黒二値のスキャン（複合機は紙と字の間でしきい値を決める）
        img = np.where(img < paper - max(40.0, rng.uniform(0.3, 0.6) * (paper - float(img.min()))), 0, 255).astype(np.uint8)
    elif rng.random() < 0.2:
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(35, 90))])
        img = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    return img


def sample_labels(rng: np.random.Generator, n: int) -> list[str]:
    keys = list(MIX)
    p = np.array([MIX[k] for k in keys])
    return [keys[i] for i in rng.choice(len(keys), n, p=p / p.sum())]


assert set(MIX) == set(CLASSES)

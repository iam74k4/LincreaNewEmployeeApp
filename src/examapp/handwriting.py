"""手書きの解答欄を読む学習済みモデル（ONNX Runtime・CPU）。技術検討書 §4・要件 §8。

- 欄の切り抜き → 前処理（枠線の残りを消す・インクの濃さをそろえる・32×32 に正規化）→ 小さな CNN で分類。
- 分類: 空欄・1〜4・カタカナ（ア〜エ）・複数記入・その他。ルールは「明らかな空欄」を早く見分けるふるいだけ。
- 前処理（prepare）は学習（tools/handwriting）と同じ関数を使う。学習と本番で前処理がずれると精度が落ちるため。
- モデルは、アプリに同梱したもの（examapp/models/digits.onnx）より、データフォルダの models/digits.onnx を優先する。
  社内の筆跡で学習し直したモデルを、アプリを更新せずに差し替えられる。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("examapp")

SIZE = 32                 # モデルの入力（32×32、インク = 1）
BOX = 24                  # 字の長い辺をこの大きさにそろえる（MNIST と同じ考え方で、周りに余白を残す）
CLASSES = ("blank", "1", "2", "3", "4", "ア", "イ", "ウ", "エ", "multiple", "other")
KANA = ("ア", "イ", "ウ", "エ")
INKED_BLANK = 0.5         # インクが残っているのに空欄と読んだ欄の信頼度の上限（必ず要確認にする）
PACKAGED = Path(__file__).with_name("models") / "digits.onnx"
MODEL_FILE = "digits.onnx"


# ---------------------------------------------------------------------------
# 前処理
# ---------------------------------------------------------------------------

def _drop_frame(g: np.ndarray, bg: float) -> np.ndarray:
    """欄の端に残った枠線（位置合わせの誤差で切り抜きに入ったもの）を紙の色で消す。

    端から 10% の帯の中で、行（列）の半分以上が濃い線を枠線とみなし、ぼけた両隣の 1 画素も消す。
    字の線は、端の帯の中でそこまで長く続かない。
    """
    g = g.copy()
    h, w = g.shape
    dark = g < bg - 70
    bh, bw = max(2, int(round(h * 0.1))), max(2, int(round(w * 0.1)))
    rows = [r for r in list(range(bh)) + list(range(h - bh, h)) if dark[r].mean() > 0.5]
    cols = [c for c in list(range(bw)) + list(range(w - bw, w)) if dark[:, c].mean() > 0.5]
    for r in rows:
        g[max(0, r - 1):r + 2] = bg
    for c in cols:
        g[:, max(0, c - 1):c + 2] = bg
    return g


def ink_map(cell: np.ndarray) -> np.ndarray:
    """グレーの欄 → インクの濃さ（0〜1）。紙の明るさとスキャンの濃さの違いをならす。

    濃さの基準は欄でいちばん濃い所から決めるが、下限を設ける。消し跡しかない欄を、濃い字と同じ濃さに
    引き上げないため（消し跡は薄いまま残し、モデルが空欄と見分けられるようにする）。
    """
    g = cell.astype(np.float32)
    if g.ndim == 3:
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
    bg = float(np.percentile(g, 90))
    g = _drop_frame(g, bg)
    low = float(np.percentile(g, 0.3))
    scale = float(np.clip(bg - low, 110.0, 200.0))
    ink = np.clip((bg - g) / scale, 0.0, 1.0)
    ink[ink < 0.12] = 0.0
    return ink


def _strong_mask(ink: np.ndarray, level: float = 0.3) -> np.ndarray:
    """level 以上のインクのうち、小さな点（ごみ・紙の繊維）を除いたもの。"""
    m = (ink >= level).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    min_area = max(3, int(ink.size * 0.0015))
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    return keep[lab]


def is_obviously_blank(ink: np.ndarray) -> bool:
    """粗いふるい: インクがほとんどなければ空欄。それ以外はすべてモデルに回す。

    薄く書いた字を空欄にしないよう、ふるいの基準は低め（0.2）にする。消し跡などはモデルが空欄と判定する。
    """
    return int(_strong_mask(ink, 0.2).sum()) < max(4, int(ink.size * 0.003))


def normalize(ink: np.ndarray) -> np.ndarray:
    """インクの濃さ → 32×32。字の外接矩形の長い辺を 24 にそろえ、重心を中央に置く。

    拡大は「欄全体を 32 に縮めたときの 2 倍」までにする。小さな点やはねを、字と同じ大きさに拡大しないため。
    """
    strong = _strong_mask(ink)
    ys, xs = np.nonzero(strong if strong.any() else ink > 0)
    out = np.zeros((SIZE, SIZE), np.float32)
    if len(xs) == 0:
        return out
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    pad = 1
    y0, x0 = max(0, y0 - pad), max(0, x0 - pad)
    y1, x1 = min(ink.shape[0], y1 + pad), min(ink.shape[1], x1 + pad)
    crop = ink[y0:y1, x0:x1]
    h, w = crop.shape
    f = min(BOX / max(h, w), 2.0 * SIZE / max(ink.shape))
    nh, nw = max(1, round(h * f)), max(1, round(w * f))
    small = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
    m = small.sum()
    if m <= 0:
        return out
    cy = (small.sum(axis=1) * np.arange(nh)).sum() / m
    cx = (small.sum(axis=0) * np.arange(nw)).sum() / m
    oy, ox = int(round(SIZE / 2 - cy)), int(round(SIZE / 2 - cx))
    sy0, sx0 = max(0, -oy), max(0, -ox)
    dy0, dx0 = max(0, oy), max(0, ox)
    hh, ww = min(nh - sy0, SIZE - dy0), min(nw - sx0, SIZE - dx0)
    if hh > 0 and ww > 0:
        out[dy0:dy0 + hh, dx0:dx0 + ww] = small[sy0:sy0 + hh, sx0:sx0 + ww]
    return np.clip(out, 0.0, 1.0)


def prepare(cell: np.ndarray) -> tuple[np.ndarray, bool]:
    """欄の切り抜き（グレー）→ (モデルの入力 32×32, 明らかな空欄か)。"""
    ink = ink_map(cell)
    return normalize(ink), is_obviously_blank(ink)


# ---------------------------------------------------------------------------
# 読取
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ModelInfo:
    version: str
    classes: tuple[str, ...]
    path: Path
    sha: str
    trained_on: str = ""


def model_candidates(home: Path | None) -> list[Path]:
    """データフォルダの models/digits.onnx（学習し直したもの）→ 同梱のもの、の順。"""
    out = []
    if home is not None and (p := Path(home) / "models" / MODEL_FILE).exists():
        out.append(p)
    if PACKAGED.exists():
        out.append(PACKAGED)
    return out


def find_model(home: Path | None) -> Path | None:
    c = model_candidates(home)
    return c[0] if c else None


class ModelReader:
    """学習済みモデルで欄を読む。recognize.CellReader と同じ形（read）に、ページ単位の read_batch を足したもの。"""

    def __init__(self, path: Path, threads: int = 2):
        import hashlib

        import onnxruntime as ort
        path = Path(path)
        data = path.read_bytes()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        opts.log_severity_level = 3
        self.session = ort.InferenceSession(data, opts, providers=["CPUExecutionProvider"])
        meta = self.session.get_modelmeta().custom_metadata_map
        classes = tuple(json.loads(meta.get("classes", "[]"))) or CLASSES
        if classes != CLASSES:
            raise ValueError(f"モデルの分類が、このアプリと合いません: {classes}")
        self.info = ModelInfo(meta.get("version", "0"), classes, path, hashlib.sha256(data).hexdigest()[:8], meta.get("trained_on", ""))
        self.input = self.session.get_inputs()[0].name
        self.name = f"digits-{self.info.version}-{self.info.sha}"[:32]

    def probabilities(self, xs: np.ndarray) -> np.ndarray:
        """(N, 32, 32) → (N, 分類の数) の確率。"""
        if len(xs) == 0:
            return np.zeros((0, len(CLASSES)), np.float32)
        return self.session.run(None, {self.input: xs.reshape(-1, 1, SIZE, SIZE).astype(np.float32)})[0]

    def read(self, cell: np.ndarray):
        return self.read_batch([cell])[0]

    def read_batch(self, cells: list[np.ndarray]):
        prepared = [prepare(c) for c in cells]
        idx = [i for i, (_, blank) in enumerate(prepared) if not blank]
        probs = self.probabilities(np.stack([prepared[i][0] for i in idx])) if idx else np.zeros((0, len(CLASSES)))
        out = [cell_read_blank()] * len(cells)
        for k, i in enumerate(idx):
            out[i] = to_cell_read(probs[k])
        return out


def cell_read_blank():
    from .recognize import CellRead
    return CellRead("", 0.99, "blank")


def to_cell_read(p: np.ndarray):
    """確率 → 読取の結果。

    - 空欄は、インクが残っている欄（ふるいを通った欄）なので信頼度を INKED_BLANK までに抑えて要確認にする。
      薄く書いた数字を消し跡と取り違えて無解答にすると、正しく書いた人が × になるため。
    - 1〜4・複数記入はそのまま。カタカナは文字のまま残し、採点の設定（F-306a）で数字に読み替える。
    - 「その他」は、次に確率の高い答えを仮の値にして信頼度を低くする（技術検討書 §4.6 の案 ①）。
      修正画面で確認が必要な欄として先頭に出る。
    """
    from .recognize import CellRead
    order = np.argsort(-p)
    best = CLASSES[order[0]]
    conf = round(float(p[order[0]]), 3)
    if best == "blank":
        return CellRead("", min(conf, INKED_BLANK), "blank")
    if best == "multiple":
        return CellRead("複数", conf, "multiple")
    if best in KANA:
        return CellRead(best, conf, "kana")
    if best == "other":
        alt = next(CLASSES[i] for i in order[1:] if CLASSES[i] != "other")
        guess = {"blank": "", "multiple": "複数"}.get(alt, alt)
        return CellRead(guess if p[CLASSES.index(alt)] >= 0.2 else "?", min(0.5, round(float(p[CLASSES.index(alt)]), 3)), "other")
    return CellRead(best, conf, "digit")


def load_reader(home: Path | None = None):
    """使える読取を返す。学習し直したモデル → 同梱のモデル → 字形の照合（試作の方式）の順に試す。"""
    for path in model_candidates(home):
        try:
            return ModelReader(path)
        except Exception:  # noqa: BLE001  モデルが壊れている・合わない場合でも、取込自体は止めない
            log.exception("読取モデルを読み込めない: %s", path)
    log.warning("使える読取モデルがない。字形の照合で読む")
    from .recognize import TemplateReader
    return TemplateReader()

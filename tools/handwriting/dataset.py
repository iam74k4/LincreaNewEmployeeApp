"""学習・評価用のデータ（前処理済みの 32×32）を作る・読む。

- 合成: synth.render_cell で欄の画像を作り、アプリと同じ前処理（prepare）を通す。
- 社内の実データ: collect.py が書き出したフォルダ（cells/*.png と labels.csv）。書いた人（writer）で分ける。
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np

from examapp.handwriting import CLASSES, prepare

from . import synth

_SRC = None


@dataclass
class Data:
    x: np.ndarray          # (N, 32, 32) uint8（インク 255）
    y: np.ndarray          # (N,) 分類の番号
    writer: np.ndarray     # (N,) 書いた人（合成は ""）
    sieved: np.ndarray     # (N,) 前処理のふるいで空欄にした（モデルには回らない）

    def __len__(self):
        return len(self.y)

    def model_part(self) -> "Data":
        """モデルに回る分（ふるいで空欄になったものを除く）。"""
        k = ~self.sieved
        return Data(self.x[k], self.y[k], self.writer[k], self.sieved[k])

    def save(self, path: Path) -> None:
        np.savez_compressed(path, x=self.x, y=self.y, writer=self.writer, sieved=self.sieved)

    @staticmethod
    def load(path: Path) -> "Data":
        z = np.load(path, allow_pickle=False)
        return Data(z["x"], z["y"], z["writer"], z["sieved"])

    @staticmethod
    def concat(parts: list["Data"]) -> "Data":
        return Data(*(np.concatenate([getattr(p, f) for p in parts]) for f in ("x", "y", "writer", "sieved")))


def _init(mnist_dir: str, split: str) -> None:
    global _SRC
    x, y = synth.load_mnist(Path(mnist_dir), split) if mnist_dir else (np.zeros((0, 28, 28), np.uint8), np.zeros(0, np.uint8))
    digit, kana = synth.fonts()
    _SRC = synth.Sources(x, y, digit, kana)


def _work(args) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    seed, labels = args
    rng = np.random.default_rng(seed)
    xs, ys, sv = [], [], []
    for lab in labels:
        img = synth.render_cell(rng, lab, _SRC)
        p, blank = prepare(img)
        xs.append((p * 255).round().astype(np.uint8))
        ys.append(CLASSES.index(lab))
        sv.append(blank)
    return np.stack(xs), np.array(ys, np.int64), np.array(sv, bool)


def synthetic(n: int, seed: int, mnist_dir: Path | None, split: str = "train", workers: int = 4, chunk: int = 2000) -> Data:
    """合成データを n 件。MNIST は split（train / test）の側だけを使う（学習と評価で書いた人を分ける）。"""
    rng = np.random.default_rng(seed)
    labels = synth.sample_labels(rng, n)
    jobs = [(seed * 100_003 + i, labels[i:i + chunk]) for i in range(0, n, chunk)]
    with get_context("spawn").Pool(workers, initializer=_init, initargs=(str(mnist_dir) if mnist_dir else "", split)) as pool:
        parts = pool.map(_work, jobs)
    x = np.concatenate([p[0] for p in parts])
    y = np.concatenate([p[1] for p in parts])
    s = np.concatenate([p[2] for p in parts])
    return Data(x, y, np.array([""] * len(y)), s)


# ---------------------------------------------------------------------------
# 社内の実データ
# ---------------------------------------------------------------------------

LABEL_ALIASES = {"": "blank", "空欄": "blank", "blank": "blank", "複数": "multiple", "multiple": "multiple", "その他": "other", "other": "other"}


def to_class(label: str) -> str:
    s = label.strip().translate(str.maketrans("１２３４", "1234"))
    return LABEL_ALIASES.get(s, s)


def real(folder: Path) -> Data:
    """collect.py の書き出し（labels.csv: file, label, writer, box_mm）を読む。ラベルが分類にない行は飛ばす。"""
    folder = Path(folder)
    xs, ys, ws, sv = [], [], [], []
    with open(folder / "labels.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cls = to_class(row["label"])
            if cls not in CLASSES:
                continue
            img = cv2.imdecode(np.fromfile(str(folder / row["file"]), np.uint8), cv2.IMREAD_GRAYSCALE)
            if img is None:
                continue
            p, blank = prepare(img)
            xs.append((p * 255).round().astype(np.uint8))
            ys.append(CLASSES.index(cls))
            ws.append(row.get("writer", ""))
            sv.append(blank)
    if not xs:
        return Data(np.zeros((0, 32, 32), np.uint8), np.zeros(0, np.int64), np.array([], str), np.zeros(0, bool))
    return Data(np.stack(xs), np.array(ys, np.int64), np.array(ws), np.array(sv, bool))


def writer_split(d: Data, fractions=(0.7, 0.15, 0.15)) -> tuple[Data, Data, Data]:
    """書いた人の単位で 学習・しきい値の調整・評価 に分ける（同じ人が 2 つに入らない。技術検討書 §4.5）。

    分け方は書いた人の ID のハッシュで決まる（何度やっても同じ）。
    """
    def bucket(w: str) -> int:
        u = int(hashlib.sha256(w.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return 0 if u < fractions[0] else 1 if u < fractions[0] + fractions[1] else 2
    b = np.array([bucket(w) for w in d.writer]) if len(d) else np.zeros(0, int)
    return tuple(Data(d.x[b == k], d.y[b == k], d.writer[b == k], d.sieved[b == k]) for k in range(3))

"""読取モデルの評価（技術検討書 §4.5・§4.6）。

アプリと同じ流れ（ふるい → モデル → 確認が要るかの判定）で、欄ごとの結果を数える。
- 誤読: 読んだ値が正しい分類と違う
- 自動確定: 確認が要らないと判定した欄（確信度がしきい値以上で、複数記入・その他でない）
- 自動確定の誤読: いちばん避けたい誤り。担当者も新人も気付かない
- 数字どうしの取り違え（自動確定の中）: ×→○ になりうる向き

使い方:
    python -m handwriting.evaluate モデル.onnx 実データのフォルダ [--threshold 0.8]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from examapp.handwriting import CLASSES, INKED_BLANK

from .dataset import Data, real

DIGIT_IDX = [CLASSES.index(d) for d in "1234"]
CHECK_KINDS = {CLASSES.index("multiple"), CLASSES.index("other")}
BLANK = CLASSES.index("blank")


def predict(model, d: Data) -> tuple[np.ndarray, np.ndarray]:
    """(予測した分類, 確信度)。ふるいで空欄にした欄は 空欄・0.99（アプリと同じ）。model は ModelReader か (N,32,32)→確率 の関数。"""
    pred = np.full(len(d), BLANK)
    conf = np.full(len(d), 0.99)
    k = ~d.sieved
    if k.any():
        fn = model.probabilities if hasattr(model, "probabilities") else model
        p = np.concatenate([fn(d.x[k][i:i + 4096].astype(np.float32) / 255) for i in range(0, int(k.sum()), 4096)])
        pred[k], conf[k] = p.argmax(1), p.max(1)
        inked_blank = k & (pred == BLANK)
        conf[inked_blank] = np.minimum(conf[inked_blank], INKED_BLANK)   # アプリと同じ（to_cell_read）
    return pred, conf


@dataclass
class Report:
    n: int
    accuracy: float
    auto_rate: float
    auto_error: float
    auto_errors: int
    digit_swaps: int
    check_rate: float
    confusion: list[list[int]]
    threshold: float
    upper95: float | None = None

    def as_dict(self) -> dict:
        return self.__dict__

    def text(self, title: str = "") -> str:
        lines = [f"■ {title}（{self.n} 欄、しきい値 {self.threshold}）" if title else f"■ {self.n} 欄、しきい値 {self.threshold}",
                 f"  正しく読んだ割合        {self.accuracy:.4%}",
                 f"  自動確定の割合          {self.auto_rate:.2%}（確認に回る {self.check_rate:.2%}）",
                 f"  自動確定の誤読          {self.auto_errors} 欄（{self.auto_error:.4%}）" + (f"  95% 上限 {self.upper95:.4%}" if self.upper95 is not None else ""),
                 f"  そのうち数字の取り違え  {self.digit_swaps} 欄",
                 "  混同行列（行 = 正解、列 = 読取）",
                 "        " + " ".join(f"{c[:4]:>5}" for c in CLASSES)]
        for i, row in enumerate(self.confusion):
            if sum(row):
                lines.append(f"  {CLASSES[i][:4]:>5} " + " ".join(f"{v:>5}" for v in row))
        return "\n".join(lines)


def report(y: np.ndarray, pred: np.ndarray, conf: np.ndarray, threshold: float, writer: np.ndarray | None = None,
           boot: int = 1000, seed: int = 0) -> Report:
    n = len(y)
    auto = (conf >= threshold) & ~np.isin(pred, list(CHECK_KINDS))
    wrong = pred != y
    swaps = auto & wrong & np.isin(y, DIGIT_IDX) & np.isin(pred, DIGIT_IDX)
    cm = np.zeros((len(CLASSES), len(CLASSES)), int)
    np.add.at(cm, (y, pred), 1)
    upper = None
    if writer is not None and len(set(writer.tolist())) > 1:  # 書いた人の単位のブートストラップ（同じ人の字は似ているため）
        rng = np.random.default_rng(seed)
        ws = np.array(sorted(set(writer.tolist())))
        idx = {w: np.nonzero(writer == w)[0] for w in ws}
        rates = []
        for _ in range(boot):
            pick = np.concatenate([idx[w] for w in rng.choice(ws, len(ws))])
            rates.append((auto[pick] & wrong[pick]).sum() / max(1, len(pick)))
        upper = float(np.percentile(rates, 95))
    return Report(n, float((~wrong).mean()) if n else 0.0, float(auto.mean()) if n else 0.0,
                  float((auto & wrong).sum() / max(1, n)), int((auto & wrong).sum()), int(swaps.sum()),
                  float((~auto).mean()) if n else 0.0, cm.tolist(), threshold, upper)


def choose_threshold(y: np.ndarray, pred: np.ndarray, conf: np.ndarray, target: float = 0.001) -> float:
    """自動確定の誤読（全欄に対する割合）が target 以下になる、いちばん低いしきい値（調整用のデータで選ぶ。§4.6）。"""
    for t in np.round(np.arange(0.5, 1.0, 0.01), 2):
        if report(y, pred, conf, float(t)).auto_error <= target:
            return float(t)
    return 0.99


def main(argv=None) -> None:
    from examapp.handwriting import ModelReader
    ap = argparse.ArgumentParser(description="読取モデルを、ラベル付きの欄で評価する")
    ap.add_argument("model")
    ap.add_argument("data", help="collect.py で書き出したフォルダ")
    ap.add_argument("--threshold", type=float, default=0.80)
    ap.add_argument("--json", help="結果を JSON で書き出す")
    a = ap.parse_args(argv)
    d = real(Path(a.data))
    pred, conf = predict(ModelReader(Path(a.model)), d)
    r = report(d.y, pred, conf, a.threshold, d.writer)
    print(r.text(Path(a.data).name))
    print(f"  誤読 0.1% 以下になるしきい値: {choose_threshold(d.y, pred, conf)}")
    if a.json:
        Path(a.json).write_text(json.dumps(r.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()

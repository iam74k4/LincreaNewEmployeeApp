"""読取モデルの学習と ONNX への書き出し（開発・学習用。アプリには PyTorch を入れない）。

    pip install torch onnx onnxscript
    python -m handwriting.train --out src/examapp/models/digits.onnx                 # 合成 + MNIST だけで学習
    python -m handwriting.train --real 集めた筆跡のフォルダ --out digits.onnx         # 社内の筆跡を足して学習し直す

社内の筆跡は書いた人の単位で 学習 7・調整 1.5・評価 1.5 に分け、評価の結果を出す（技術検討書 §4.5）。
学習し直したモデルは、アプリのデータフォルダの models/digits.onnx に置くと、次の取込から使われる。
入れ替える前に、同じ評価データで前のモデルより悪くないことを evaluate.py で確かめる（§4.4）。
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path

import numpy as np

from examapp.handwriting import CLASSES, SIZE

from . import dataset, evaluate
from .dataset import Data

VERSION = "1"


def build_model():
    import torch.nn as nn

    def block(i, o):
        return [nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True)]
    return nn.Sequential(
        *block(1, 32), *block(32, 32), nn.MaxPool2d(2),          # 16×16
        *block(32, 64), *block(64, 64), nn.MaxPool2d(2),         # 8×8
        *block(64, 96), nn.MaxPool2d(2),                         # 4×4
        nn.Flatten(), nn.Dropout(0.3), nn.Linear(96 * 16, 128), nn.ReLU(inplace=True), nn.Dropout(0.2),
        nn.Linear(128, len(CLASSES)))


def _shift(xb, max_shift: int = 2):
    """学習中に 1〜2 画素ずらす（重心合わせの誤差に強くする）。"""
    import torch
    n = xb.shape[0]
    p = torch.nn.functional.pad(xb, (max_shift,) * 4)
    dx, dy = np.random.randint(0, 2 * max_shift + 1, 2)
    return p[:, :, dy:dy + SIZE, dx:dx + SIZE] if n else xb


def train(tr: Data, va: Data, epochs: int = 8, batch: int = 256, lr: float = 3e-3, weights: np.ndarray | None = None, seed: int = 0, log=print):
    import torch
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = build_model()
    x = torch.from_numpy(tr.x).float().div_(255).unsqueeze(1)
    y = torch.from_numpy(tr.y)
    w = torch.from_numpy(weights if weights is not None else np.ones(len(tr), np.float32)).float()
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    steps = epochs * ((len(tr) + batch - 1) // batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps, pct_start=0.15)
    lossf = torch.nn.CrossEntropyLoss(reduction="none", label_smoothing=0.02)
    for ep in range(epochs):
        model.train()
        t0, tot = time.time(), 0.0
        order = torch.multinomial(w, len(tr), replacement=True) if weights is not None else torch.randperm(len(tr))
        for i in range(0, len(tr), batch):
            b = order[i:i + batch]
            out = model(_shift(x[b]))
            loss = lossf(out, y[b]).mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tot += loss.item() * len(b)
        acc = (logits(model, va).argmax(1) == va.y).mean() if len(va) else float("nan")
        log(f"  epoch {ep + 1}/{epochs}  loss {tot / len(tr):.4f}  検証の正解率 {acc:.4%}  {time.time() - t0:.0f} 秒")
    return model


def logits(model, d: Data) -> np.ndarray:
    import torch
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(d), 4096):
            out.append(model(torch.from_numpy(d.x[i:i + 4096]).float().div_(255).unsqueeze(1)).numpy())
    return np.concatenate(out) if out else np.zeros((0, len(CLASSES)), np.float32)


def fit_temperature(z: np.ndarray, y: np.ndarray) -> float:
    """確信度を実際の正解率に合わせる温度（検証データの対数尤度が最大になる値を探す）。"""
    best, bt = 1e9, 1.0
    for t in np.arange(0.5, 3.01, 0.05):
        s = z / t
        s = s - s.max(1, keepdims=True)
        nll = -(s[np.arange(len(y)), y] - np.log(np.exp(s).sum(1))).mean()
        if nll < best:
            best, bt = nll, float(t)
    return round(bt, 2)


def export(model, temperature: float, path: Path, meta: dict) -> None:
    """確率（温度で割った softmax）を出す ONNX に書き出し、分類・版などを書き込む。"""
    import onnx
    import torch

    class WithSoftmax(torch.nn.Module):
        def __init__(self, m, t):
            super().__init__()
            self.m, self.t = m, t

        def forward(self, x):
            return torch.softmax(self.m(x) / self.t, dim=1)

    import warnings
    model.eval()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():  # 小さな CNN なので、従来の書き出し（TorchScript 経由）で足りる
        warnings.simplefilter("ignore")
        torch.onnx.export(WithSoftmax(model, temperature), torch.zeros(1, 1, SIZE, SIZE), str(path), input_names=["cell"], output_names=["probs"],
                          dynamic_axes={"cell": {0: "n"}, "probs": {0: "n"}}, opset_version=17, dynamo=False)
    m = onnx.load(str(path))
    for k, v in {**meta, "classes": json.dumps(list(CLASSES), ensure_ascii=False), "temperature": str(temperature)}.items():
        p = m.metadata_props.add()
        p.key, p.value = k, str(v)
    m.doc_string = "手書きの解答欄（空欄・1〜4・ア〜エ・複数記入・その他）の分類"
    onnx.save(m, str(path))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="手書きの解答欄の読取モデルを学習し、ONNX に書き出す")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mnist", default="", help="MNIST のフォルダ（なければダウンロードする）")
    ap.add_argument("--work", default="handwriting-work", help="作ったデータを置くフォルダ（2 回目からは使い回す）")
    ap.add_argument("--n-train", type=int, default=300_000)
    ap.add_argument("--n-val", type=int, default=30_000)
    ap.add_argument("--n-test", type=int, default=30_000)
    ap.add_argument("--real", default="", help="社内の筆跡（collect.py の書き出し）")
    ap.add_argument("--real-weight", type=float, default=5.0, help="社内の筆跡を合成データの何倍の重みで学習に使うか")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--threshold", type=float, default=0.80, help="評価に使う、確認に回すしきい値（アプリの LOW_CONFIDENCE）")
    ap.add_argument("--version", default=f"{date.today():%Y.%m}.{VERSION}")
    a = ap.parse_args(argv)

    from . import synth
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    mnist = Path(a.mnist) if a.mnist else work / "mnist"
    synth.download_mnist(mnist)

    def cached(name, n, seed, split):
        f = work / f"{name}-{n}-{seed}.npz"
        if f.exists():
            return Data.load(f)
        t0 = time.time()
        d = dataset.synthetic(n, seed, mnist, split, workers=a.workers)
        d.save(f)
        print(f"{name}: {n} 件を作成（{time.time() - t0:.0f} 秒）")
        return d

    tr = cached("train", a.n_train, 1, "train")
    va = cached("val", a.n_val, 2, "train")      # 温度の調整用（MNIST は学習側の人。合成の乱数は別）
    te = cached("test", a.n_test, 3, "test")     # 評価用（MNIST は学習に使っていない人）
    parts, weights = [tr.model_part()], [np.ones(int((~tr.sieved).sum()), np.float32)]
    rtr = rva = rte = None
    if a.real:
        rtr, rva, rte = dataset.writer_split(dataset.real(Path(a.real)))
        print(f"社内の筆跡: 学習 {len(rtr)}・調整 {len(rva)}・評価 {len(rte)} 欄（書いた人 {len(set(rtr.writer))}/{len(set(rva.writer))}/{len(set(rte.writer))} 人）")
        parts.append(rtr.model_part())
        weights.append(np.full(int((~rtr.sieved).sum()), a.real_weight, np.float32))
    train_set = Data.concat(parts)
    w = np.concatenate(weights) if a.real else None
    print(f"学習: {len(train_set)} 件（ふるいで空欄になった {int(tr.sieved.sum())} 件を除く）")
    model = train(train_set, va.model_part(), epochs=a.epochs, weights=w)

    calib = Data.concat([va.model_part()] + ([rva.model_part()] if rva is not None and len(rva) else []))
    temp = fit_temperature(logits(model, calib), calib.y)
    print(f"温度: {temp}")

    def probs(xs):
        import torch
        with torch.no_grad():
            return torch.softmax(model(torch.from_numpy(xs).unsqueeze(1)) / temp, 1).numpy()

    results = {}
    for name, d in [("合成 + MNIST（評価用。MNIST は学習に使っていない人）", te)] + ([("社内の筆跡（評価用）", rte)] if rte is not None and len(rte) else []):
        pred, conf = evaluate.predict(probs, d)
        r = evaluate.report(d.y, pred, conf, a.threshold, d.writer if d is rte else None)
        print(r.text(name))
        results[name] = {k: v for k, v in r.as_dict().items() if k != "confusion"}
    if rva is not None and len(rva):
        pred, conf = evaluate.predict(probs, rva)
        print(f"社内の筆跡（調整用）で、自動確定の誤読が 0.1% 以下になるしきい値: {evaluate.choose_threshold(rva.y, pred, conf)}")
    trained_on = "synthetic+MNIST" + ("+real" if a.real else "")
    export(model, temp, Path(a.out), {"version": a.version, "trained_on": trained_on, "created": date.today().isoformat(),
                                       "evaluation": json.dumps(results, ensure_ascii=False)})
    print(f"書き出し: {a.out}（{Path(a.out).stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()

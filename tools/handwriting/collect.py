"""社内の筆跡を集める（技術検討書 §4.4・§4.5・§13 の PoC）。

1. 用紙を作る: 解答用紙と同じ枠・マーカー・QR で、枠ごとに「書く字」を指定した用紙（書いた人ごとに並びを変える）。
       python -m handwriting.collect sheets --writers 120 --boxes 50 --out 筆跡用紙.pdf
   100 問用の小さな枠（6.7mm）も測るため、--boxes 100 の用紙も作って半分の人に書いてもらう。
   用紙には氏名を書かない（書いた人の番号だけ）。筆跡を学習に使うことへの同意を先に取る（§14 T-7）。
2. 書いてもらった用紙を複合機でスキャンし、欄を切り出してラベルを付ける:
       python -m handwriting.collect read 筆跡用紙.json スキャン1.pdf スキャン2.pdf --out 筆跡データ
   出力: cells/*.png（アプリと同じ切り抜き）、labels.csv（file, label, writer, box_mm, model, confidence）、
   review.html（指定の字とモデルの読みが違う欄の一覧。書き間違いを 2 人で確かめ、labels.csv を直す）。
3. 学習し直す・評価する: train.py --real 筆跡データ / evaluate.py モデル 筆跡データ
"""

from __future__ import annotations

import argparse
import base64
import csv
import html
import json
import random
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from examapp import recognize, sheets
from examapp.fonts import register

PLAN = {50: {"digit": 40, "kana": 4, "blank": 3, "multiple": 3}, 100: {"digit": 80, "kana": 8, "blank": 6, "multiple": 6}}
SHOW = {"blank": "空ける", "multiple": "「24」"}
KANA = "アイウエ"


def prompts(writer: str, boxes: int, seed: str = "") -> list[str]:
    """書いた人ごとの「書く字」の並び（人によって順番を変える。同じ人・同じ seed なら同じ並び）。"""
    p = PLAN[boxes]
    labels = [d for d in "1234" for _ in range(p["digit"] // 4)] + [KANA[i % 4] for i in range(p["kana"])]
    labels += ["blank"] * p["blank"] + ["multiple"] * p["multiple"]
    random.Random(f"{seed}{writer}").shuffle(labels)
    return labels


def writer_id(k: int) -> str:
    return f"W{k:03d}"


def draw_sheet(c: canvas.Canvas, set_id: str, writer: str, labels: list[str]) -> None:
    mono, prop = register()
    n = len(labels)
    lay = sheets.layout(set_id, writer, n)
    c.setFillColor(colors.black)
    for mk in sheets.markers():
        c.rect(mk["x"] * mm, mk["y"] * mm, mk["size"] * mm, mk["size"] * mm, stroke=0, fill=1)
    c.setFont(prop, 16)
    c.drawString(20 * mm, 270 * mm, "筆跡の収集（解答欄の読取の精度を確かめるため）")
    c.setFont(prop, 10)
    c.drawString(20 * mm, 262 * mm, f"番号 {writer}　／　枠 {n} 個　／　氏名は書かないでください")
    q = sheets.QR
    sheets.draw_qr(c, sheets.qr_payload(set_id, writer), q["x"], q["y"], q["size"])
    c.setFont(prop, 9)
    for i, line in enumerate(["・各枠の左に書いてある字を、テストのときと同じように枠の中に書いてください。",
                              "・HB 以上の鉛筆かシャープペンシルで。消すときは消しゴムで。",
                              "・「空ける」の枠には何も書かず、「24」の枠には 2 と 4 を横に並べて書いてください。",
                              "・書いた字は、読取の学習と精度の確認だけに使い、氏名とは結び付けません。"]):
        c.drawString(20 * mm, (250 - i * 5) * mm, line)
    for b, lab in zip(lay["answer_boxes"], labels):
        c.setFillColor(colors.HexColor("#444444"))
        size = 8 if b["w"] > 9 else 6.5
        c.setFont(prop, size)
        text = SHOW.get(lab, lab)
        c.drawRightString((b["x"] - 1.5) * mm, (b["y"] + b["h"] / 2 - 1.2) * mm, text)
        c.setStrokeColor(colors.black)
        c.setLineWidth(0.6)
        c.rect(b["x"] * mm, b["y"] * mm, b["w"] * mm, b["h"] * mm, stroke=1, fill=0)
    c.setFillColor(colors.black)
    c.setFont(prop, 8)
    c.drawRightString(190 * mm, 17 * mm, f"用紙ID {lay['sheet_id']}")


def make_sheets(out: Path, writers: int, boxes: int, set_id: str = "HW1", start: int = 1, seed: str = "") -> Path:
    """用紙の PDF と、並びを書いた JSON（out と同じ名前の .json）を作る。"""
    out = Path(out)
    c = canvas.Canvas(str(out), pagesize=A4)
    plan = {"set": set_id, "boxes": boxes, "seed": seed, "writers": {}}
    for k in range(start, start + writers):
        w = writer_id(k)
        labels = prompts(w, boxes, seed)
        plan["writers"][w] = labels
        draw_sheet(c, set_id, w, labels)
        c.showPage()
    c.save()
    out.with_suffix(".json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


class _Crops:
    """process_page から欄の切り抜きだけを受け取る読取（値は読まない）。"""
    name = "crops"

    def __init__(self):
        self.crops: list[np.ndarray] = []

    def read_batch(self, crops):
        self.crops = list(crops)
        return [recognize.CellRead("", 0.0, "blank")] * len(crops)


def read_scans(plan_path: Path, scans: list[Path], out: Path, model: Path | None = None) -> dict:
    """スキャンから欄を切り出し、指定した字をラベルにして書き出す。戻り値は件数のまとめ。"""
    from examapp.handwriting import CLASSES, ModelReader, find_model, prepare
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    set_id, boxes = plan["set"], plan["boxes"]
    out = Path(out)
    (out / "cells").mkdir(parents=True, exist_ok=True)
    mpath = model or find_model(None)
    reader = ModelReader(mpath) if mpath else None
    labels_csv = out / "labels.csv"
    known = set()
    if labels_csv.exists():
        with open(labels_csv, encoding="utf-8-sig", newline="") as f:
            known = {r["file"] for r in csv.DictReader(f)}
    rows, summary = [], {"pages": 0, "sheets": 0, "cells": 0, "skipped": [], "disagree": 0}

    def layout_for(sid: str):
        parsed = sid.rsplit("-", 1)
        if len(parsed) == 2 and parsed[0] == set_id and parsed[1] in plan["writers"]:
            return sheets.layout(set_id, parsed[1], boxes)
        return None

    for scan in scans:
        for i, gray in enumerate(recognize.load_pages(Path(scan)), 1):
            summary["pages"] += 1
            cap = _Crops()
            res = recognize.process_page(gray, layout_for, cap)
            if res.status != "ok":
                summary["skipped"].append(f"{Path(scan).name} {i} ページ: {res.reason}")
                continue
            writer = res.sheet[1]
            summary["sheets"] += 1
            lay = layout_for(res.sheet[2])
            probs = reader.probabilities(np.stack([prepare(c)[0] for c in cap.crops])) if reader else None
            for k, (b, crop, lab) in enumerate(zip(lay["answer_boxes"], cap.crops, plan["writers"][writer])):
                name = f"cells/{set_id}-{writer}-{b['question']:03d}.png"
                if name in known:
                    continue
                ok, buf = cv2.imencode(".png", crop)
                buf.tofile(str(out / name))
                pred, conf = ("", "")
                if probs is not None:
                    pred, conf = CLASSES[int(probs[k].argmax())], f"{float(probs[k].max()):.3f}"
                    summary["disagree"] += pred != lab
                rows.append({"file": name, "label": lab, "writer": f"{set_id}-{writer}", "box_mm": b["w"], "model": pred, "confidence": conf})
                summary["cells"] += 1
    new = not labels_csv.exists()
    with open(labels_csv, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "label", "writer", "box_mm", "model", "confidence"])
        if new:
            w.writeheader()
        w.writerows(rows)
    write_review(out)
    return summary


def write_review(folder: Path) -> Path:
    """指定の字とモデルの読みが違う欄を並べた確認用のページ。書き間違い（ラベルの誤り）を探すのに使う。"""
    folder = Path(folder)
    with open(folder / "labels.csv", encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r.get("model") and r["model"] != r["label"]]
    cells = []
    for r in rows:
        data = base64.b64encode((folder / r["file"]).read_bytes()).decode()
        cells.append(f'<figure><img src="data:image/png;base64,{data}"><figcaption>{html.escape(r["file"].split("/")[-1])}<br>'
                     f'指定 <b>{html.escape(r["label"])}</b>・読取 {html.escape(r["model"])}（{html.escape(r["confidence"])}）</figcaption></figure>')
    page = folder / "review.html"
    page.write_text("<!doctype html><meta charset='utf-8'><title>筆跡の確認</title><style>body{font-family:sans-serif}figure{display:inline-block;"
                    "margin:6px;text-align:center;font-size:12px}img{width:96px;height:96px;image-rendering:pixelated;border:1px solid #ccc}</style>"
                    f"<h1>指定の字と読取が違う欄（{len(rows)} 件）</h1><p>書き間違いなら labels.csv の label を、実際に書かれた字"
                    "（1〜4・ア〜エ・blank・multiple・other）に直してください。2 人が別々に確かめ、意見が分かれたら 3 人目が決めます。</p>"
                    + "".join(cells), encoding="utf-8")
    return page


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="社内の筆跡を集める（用紙の作成・スキャンの切り出し）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheets", help="筆跡を集める用紙を作る")
    s.add_argument("--writers", type=int, default=100)
    s.add_argument("--boxes", type=int, choices=sorted(PLAN), default=50)
    s.add_argument("--set", default="HW1", help="用紙の組の名前（組ごとに変える）")
    s.add_argument("--start", type=int, default=1, help="書いた人の番号の始まり")
    s.add_argument("--out", required=True)
    r = sub.add_parser("read", help="スキャンから欄を切り出してラベルを付ける")
    r.add_argument("plan", help="用紙と一緒に作った .json")
    r.add_argument("scans", nargs="+")
    r.add_argument("--out", required=True)
    r.add_argument("--model", default="", help="確認用に読むモデル（省略すると同梱のもの）")
    a = ap.parse_args(argv)
    if a.cmd == "sheets":
        print(make_sheets(Path(a.out), a.writers, a.boxes, a.set, a.start))
    else:
        res = read_scans(Path(a.plan), [Path(p) for p in a.scans], Path(a.out), Path(a.model) if a.model else None)
        print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

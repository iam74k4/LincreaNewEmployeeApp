"""技術検討のスパイク: スキャン PDF のラスタライズ・QR 読取・射影補正の速度と成功率を測る。

使い方（先に simulate_scan_and_grade.py を実行しておく）:
    pip install pypdfium2 zxing-cpp
    python3 tools/spikes/bench_ingest.py samples/output/scan/scanned_batch.pdf

比べるもの:
    ラスタライズ  pypdfium2（Apache-2.0 / BSD-3-Clause）
    QR 読取       zxing-cpp（Apache-2.0） と OpenCV の QRCodeDetector（ページ全体を 1 回で読む）
    射影補正      tools/simulate_scan_and_grade.py の rectify（四隅のマーカー → 射影変換）
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pypdfium2 as pdfium
import zxingcpp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import simulate_scan_and_grade as S  # noqa: E402


def main(pdf_path: str) -> None:
    layout = json.loads((ROOT / "samples/output/answer_sheet_layout_20q.json").read_text(encoding="utf-8"))[0]
    pdf = pdfium.PdfDocument(pdf_path)
    n = len(pdf)
    print(f"{pdf_path}: {n} ページ")
    print("dpi | 描画 ms/頁 | zxing-cpp 成功 | zxing ms/頁 | OpenCV 成功 | OpenCV ms/頁 | 補正 ms/頁 | 補正 成功")
    for dpi in (150, 200, 300):
        t = {"render": 0.0, "zx": 0.0, "cv": 0.0, "rect": 0.0}
        ok = {"zx": 0, "cv": 0, "rect": 0}
        for i in range(n):
            a = time.perf_counter()
            img = np.array(pdf[i].render(scale=dpi / 72, grayscale=True).to_pil())
            b = time.perf_counter()
            r = zxingcpp.read_barcodes(img, formats=zxingcpp.BarcodeFormat.QRCode)
            c = time.perf_counter()
            s, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
            d = time.perf_counter()
            rect = S.rectify(img, layout, dpi)
            e = time.perf_counter()
            t["render"] += b - a
            t["zx"] += c - b
            t["cv"] += d - c
            t["rect"] += e - d
            ok["zx"] += bool(r and r[0].text.startswith("LNEA1"))
            ok["cv"] += s.startswith("LNEA1")
            ok["rect"] += rect is not None
        ms = {k: round(v / n * 1000) for k, v in t.items()}
        print(f"{dpi} | {ms['render']} | {ok['zx']}/{n} | {ms['zx']} | {ok['cv']}/{n} | {ms['cv']} | {ms['rect']} | {ok['rect']}/{n}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "samples/output/scan/scanned_batch.pdf"))

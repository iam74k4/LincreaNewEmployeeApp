"""切り出した範囲を画像にする（画面での確認用。冊子の印刷はベクターのまま重ねる）。"""

from __future__ import annotations

from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image


def region_image(pdf: str | Path, parts: list[dict], dpi: int = 110, gap: int = 6) -> Image.Image:
    """範囲（{"page","bbox"} の並び）を描いて、縦に並べた 1 枚の画像にする。"""
    doc = pdfium.PdfDocument(str(pdf))
    try:
        imgs = []
        for p in parts:
            pg = doc[p["page"]]
            w, h = pg.get_size()
            x0, y0, x1, y1 = p["bbox"]
            imgs.append(pg.render(scale=dpi / 72, crop=(max(0, x0), max(0, y0), max(0, w - x1), max(0, h - y1))).to_pil().convert("RGB"))
            pg.close()
    finally:
        doc.close()
    if not imgs:
        return Image.new("RGB", (10, 10), "white")
    out = Image.new("RGB", (max(i.width for i in imgs), sum(i.height for i in imgs) + gap * (len(imgs) - 1)), "white")
    y = 0
    for i in imgs:
        out.paste(i, (0, y))
        y += i.height + gap
    return out

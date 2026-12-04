"""テスト用: 解答用紙の PDF に数字を書き込み、スキャンしたような PDF を作る。"""

from __future__ import annotations

import io
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from examapp.fonts import path_for_pillow
from examapp.recognize import DPI, load_pages, mm2px


def fill(page: np.ndarray, layout: dict, answers: dict[int, str], rng: random.Random, dpi: int = DPI) -> Image.Image:
    img = Image.fromarray(page).convert("L")
    d = ImageDraw.Draw(img)
    H = img.height
    for b in layout["answer_boxes"]:
        v = answers.get(b["question"], "")
        if not v:
            continue
        size = int(mm2px(b["h"] * (0.55 if len(v) > 1 else 0.7), dpi))
        font = ImageFont.truetype(path_for_pillow(), size)
        cx = mm2px(b["x"] + b["w"] / 2, dpi) + rng.uniform(-3, 3)
        cy = H - mm2px(b["y"] + b["h"] / 2, dpi) + rng.uniform(-3, 3)
        d.text((cx, cy), v, font=font, fill=20, anchor="mm", stroke_width=1, stroke_fill=20)
    return img


def scan_effect(img: Image.Image, rng: random.Random, upside_down: bool = False, angle: float | None = None) -> Image.Image:
    a = rng.uniform(-1.2, 1.2) if angle is None else angle
    img = img.rotate(a, resample=Image.BICUBIC, fillcolor=245, translate=(rng.uniform(-15, 15), rng.uniform(-15, 15)))
    if upside_down:
        img = img.rotate(180)
    return img.filter(ImageFilter.GaussianBlur(0.4))


def to_pdf(images: list[Image.Image], path: Path) -> Path:
    path = Path(path)
    rgb = [im.convert("RGB") for im in images]
    rgb[0].save(path, "PDF", resolution=DPI, save_all=True, append_images=rgb[1:])
    return path


def blank_page() -> Image.Image:
    return Image.new("L", (int(mm2px(210, DPI)), int(mm2px(297, DPI))), 250)


def sheet_pages(pdf: Path) -> list[np.ndarray]:
    return list(load_pages(pdf))


def make_scan(ctx, session_id: str, out: Path, seed: int = 1, absent: int = 1, duplicate: bool = True, blank: bool = True,
              upside_down: int = 1) -> dict:
    """テスト回の解答用紙に記入してスキャンした PDF を作る。戻り値は {受講者: {問: 記入}}（正解の確かめ用）。"""
    from examapp import sheets
    from examapp.services import sessions
    info = sessions.session_info(ctx, session_id)
    with ctx.db.session() as s:
        from examapp.db import TestSession, Trainee
        ts = s.get(TestSession, session_id)
        trainees = sorted((s.get(Trainee, t.trainee_id) for t in ts.targets), key=lambda t: t.employee_no)
        tids = [t.id for t in trainees]
    pages = sheet_pages(ctx.paths.abs(info["documents"]["sheets"]))
    rng = random.Random(seed)
    truth, imgs = {}, []
    for k, (tid, pg) in enumerate(zip(tids, pages)):
        if k >= len(tids) - absent:
            break
        ans = {q: rng.choice("1234") for q in range(1, info["n"] + 1)}
        ans[min(3, info["n"])] = ""
        if info["n"] >= 5:
            ans[5] = "23"
        truth[tid] = ans
        lay = sheets.layout(session_id, tid, info["n"])
        imgs.append(scan_effect(fill(pg, lay, ans, rng), rng, upside_down=k < upside_down))
    if duplicate and len(imgs) > 1:
        imgs.append(imgs[1].copy())
    if blank:
        imgs.append(blank_page())
    to_pdf(imgs, out)
    return truth


if __name__ == "__main__":  # 画面テスト（tests/e2e）から使う: python3 fakescan.py HOME SESSION OUT
    import json
    import sys
    from examapp.services import open_context
    c = open_context(Path(sys.argv[1]))
    t = make_scan(c, sys.argv[2], Path(sys.argv[3]))
    print(json.dumps({"trainees": len(t)}))

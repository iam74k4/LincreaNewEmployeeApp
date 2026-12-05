"""手書きの解答欄の読取モデル（examapp.handwriting）と、学習用の道具（tools/handwriting）のテスト。

同梱のモデルは合成データと MNIST で学習したもの。ここでは、前処理・分類の扱い・アプリへの組み込み・
道具の流れ（筆跡の用紙 → スキャン → ラベル付きの欄 → 評価）を確かめる。社内の筆跡での精度は PoC で測る。
"""

from __future__ import annotations

import csv
import json
import random
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from examapp import handwriting as hw
from examapp.fonts import path_for_pillow
from examapp.recognize import DPI, CellRead, TemplateReader, load_pages, mm2px
from fakescan import scan_effect, to_pdf
from handwriting import collect, dataset, evaluate, synth


def cell(text: str = "", box_mm: float = 11.0, size: float = 0.7, frame: bool = False, angle: float = 0.0, ink: int = 25) -> np.ndarray:
    """枠の 1mm 内側を切り抜いた欄（200dpi）。text をフォントで書く。"""
    s = int(mm2px(box_mm - 2, DPI))
    img = Image.new("L", (s * 3, s * 3), 245)
    if text:
        font = ImageFont.truetype(path_for_pillow(), int(s * size * (0.6 if len(text) > 1 else 1)))
        ImageDraw.Draw(img).text((s * 1.5, s * 1.5), text, font=font, fill=ink, anchor="mm", stroke_width=1, stroke_fill=ink)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=245).crop((s, s, 2 * s, 2 * s))
    a = np.asarray(img).copy()
    if frame:
        a[:2, :] = 30
        a[:, :2] = 30
    return cv2.GaussianBlur(a, (0, 0), 0.5)


@pytest.fixture(scope="module")
def reader():
    assert hw.PACKAGED.exists(), "同梱のモデルがない（tools/handwriting/train.py で作る）"
    return hw.ModelReader(hw.PACKAGED)


# ---------------------------------------------------------------------------
# 前処理
# ---------------------------------------------------------------------------

def test_prepare_blank_and_frame_only_cells_are_obviously_blank():
    assert hw.prepare(cell())[1]
    assert hw.prepare(cell(frame=True))[1]           # 切り抜きに入った枠線は消す


def test_prepare_centers_glyph_and_ignores_frame():
    x, blank = hw.prepare(cell("3"))
    xf, _ = hw.prepare(cell("3", frame=True))
    assert not blank and x.shape == (hw.SIZE, hw.SIZE)
    ys, xs = np.nonzero(x > 0.2)
    assert max(ys.max() - ys.min(), xs.max() - xs.min()) in range(20, 27)        # 長い辺を 24 にそろえる
    m = x.sum()
    cy, cx = (x.sum(1) * np.arange(32)).sum() / m, (x.sum(0) * np.arange(32)).sum() / m
    assert abs(cy - 16) < 1.5 and abs(cx - 16) < 1.5
    assert np.corrcoef(x.ravel(), xf.ravel())[0, 1] > 0.95                        # 枠線があっても同じ入力になる


def test_prepare_keeps_faint_erasure_faint():
    x, blank = hw.prepare(cell("2", ink=200))           # 消し跡のような薄い字
    assert blank or x.max() < 0.5


def test_prepare_does_not_blow_up_specks():
    a = cell()
    a[30:32, 40:42] = 40                                 # 2×2 画素の点
    x, blank = hw.prepare(a)
    assert blank or (x > 0.3).sum() < 20


def test_small_box_is_prepared_like_large_box():
    big, _ = hw.prepare(cell("4", 11.0))
    small, _ = hw.prepare(cell("4", 6.7))
    assert np.corrcoef(big.ravel(), small.ravel())[0, 1] > 0.85


# ---------------------------------------------------------------------------
# 分類の扱い
# ---------------------------------------------------------------------------

def _p(**kv) -> np.ndarray:
    p = np.full(len(hw.CLASSES), 0.0, np.float32)
    for k, v in kv.items():
        p[hw.CLASSES.index({"blank_": "blank", "k": "ウ", "multi": "multiple", "other": "other"}.get(k, k.lstrip("d")))] = v
    return p


def test_to_cell_read_maps_each_kind():
    assert hw.to_cell_read(_p(blank_=0.97, d1=0.03)) == CellRead("", hw.INKED_BLANK, "blank")     # インクがある欄の空欄は要確認
    assert hw.to_cell_read(_p(d3=0.9, d2=0.1)) == CellRead("3", 0.9, "digit")
    assert hw.to_cell_read(_p(k=0.8, d3=0.2)) == CellRead("ウ", 0.8, "kana")       # 採点の設定でウ→3 に読み替える
    assert hw.to_cell_read(_p(multi=0.95, d2=0.05)) == CellRead("複数", 0.95, "multiple")


def test_other_keeps_best_guess_with_low_confidence():
    r = hw.to_cell_read(_p(other=0.6, d4=0.35, d1=0.05))
    assert (r.value, r.kind) == ("4", "other") and r.confidence <= 0.5
    r = hw.to_cell_read(_p(other=0.9, d4=0.05, d1=0.05))
    assert r.value == "?"                                                            # 仮の値も立たないときは判読不能


def test_other_kind_needs_check():
    from examapp.services.results import needs_check
    assert needs_check({"corrected": False, "kind": "other", "confidence": 0.99})
    assert not needs_check({"corrected": True, "kind": "other", "confidence": 0.3})
    assert not needs_check({"corrected": False, "kind": "kana", "confidence": 0.95})


# ---------------------------------------------------------------------------
# 同梱のモデル
# ---------------------------------------------------------------------------

def test_model_metadata(reader):
    assert reader.info.classes == hw.CLASSES
    assert reader.name.startswith("digits-") and len(reader.name) <= 32
    assert "synthetic" in reader.info.trained_on


@pytest.mark.parametrize("box", [11.0, 6.7])
@pytest.mark.parametrize("digit", list("1234"))
def test_model_reads_printed_digits(reader, digit, box):
    for angle in (-6, 0, 6):
        r = reader.read(cell(digit, box, angle=angle))
        assert (r.value, r.kind) == (digit, "digit"), (angle, r)
        assert r.confidence >= hw_low()


def hw_low():
    from examapp.recognize import LOW_CONFIDENCE
    return LOW_CONFIDENCE


def test_model_reads_blank_multiple_and_kana(reader):
    rs = reader.read_batch([cell(), cell("24"), cell("13"), cell("ウ"), cell("ア")])
    assert rs[0].kind == "blank"
    assert rs[1].kind == "multiple" and rs[2].kind == "multiple"
    assert (rs[3].value, rs[3].kind) == ("ウ", "kana")
    assert (rs[4].value, rs[4].kind) == ("ア", "kana")


def test_model_on_held_out_synthetic_cells(reader):
    """学習に使っていない乱数の合成データ（MNIST なし: 線で描いた字とフォント）で、大きく外れていないこと。"""
    digit, kana = synth.fonts()
    src = synth.Sources(np.zeros((0, 28, 28), np.uint8), np.zeros(0, np.uint8), digit, kana)
    rng = np.random.default_rng(12345)
    labels = synth.sample_labels(rng, 600)
    xs, ys, sv = [], [], []
    for lab in labels:
        x, b = hw.prepare(synth.render_cell(rng, lab, src))
        xs.append((x * 255).astype(np.uint8))
        ys.append(hw.CLASSES.index(lab))
        sv.append(b)
    d = dataset.Data(np.stack(xs), np.array(ys), np.array([""] * len(ys)), np.array(sv))
    pred, conf = evaluate.predict(reader, d)
    r = evaluate.report(d.y, pred, conf, hw_low())
    assert r.accuracy > 0.93, r.text()
    assert r.auto_error < 0.01, r.text()


def test_read_batch_is_fast(reader):
    import time
    cells = [cell(str(1 + i % 4)) for i in range(100)]
    t = time.perf_counter()
    reader.read_batch(cells)
    assert time.perf_counter() - t < 2.0          # 100 欄（IP 1 枚分）で 2 秒以内（実際は 0.1 秒前後）


# ---------------------------------------------------------------------------
# アプリへの組み込み
# ---------------------------------------------------------------------------

def test_load_reader_prefers_model_in_data_folder(tmp_path, caplog):
    (tmp_path / "models").mkdir()
    shutil.copy(hw.PACKAGED, tmp_path / "models" / hw.MODEL_FILE)
    r = hw.load_reader(tmp_path)
    assert isinstance(r, hw.ModelReader) and r.info.path.parent == tmp_path / "models"
    (tmp_path / "models" / hw.MODEL_FILE).write_bytes(b"broken")             # 壊れていたら同梱のものに戻る
    r = hw.load_reader(tmp_path)
    assert isinstance(r, hw.ModelReader) and r.info.path == hw.PACKAGED
    assert "読取モデルを読み込めない" in caplog.text


def test_load_reader_falls_back_to_template(tmp_path, monkeypatch):
    monkeypatch.setattr(hw, "PACKAGED", tmp_path / "none.onnx")
    assert isinstance(hw.load_reader(tmp_path), TemplateReader)


def test_context_uses_model_and_reports_it(tmp_path):
    from examapp.services import open_context
    ctx = open_context(tmp_path / "home")
    try:
        info = ctx.reader_info()
        assert info["model"] and not info["custom"] and info["name"] == ctx.reader().name
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# 学習用の道具
# ---------------------------------------------------------------------------

def test_synth_renders_every_class():
    digit, kana = synth.fonts()
    src = synth.Sources(np.zeros((0, 28, 28), np.uint8), np.zeros(0, np.uint8), digit, kana)
    rng = np.random.default_rng(0)
    for lab in hw.CLASSES:
        img = synth.render_cell(rng, lab, src, size=50)
        assert img.shape == (50, 50) and img.dtype == np.uint8
    assert set(synth.MIX) == set(hw.CLASSES) and abs(sum(synth.MIX.values()) - 1) < 1e-9


def test_writer_split_is_by_writer_and_stable():
    ws = np.array([f"W{i % 40:03d}" for i in range(400)])
    d = dataset.Data(np.zeros((400, 32, 32), np.uint8), np.zeros(400, np.int64), ws, np.zeros(400, bool))
    a = dataset.writer_split(d)
    b = dataset.writer_split(d)
    sets = [set(p.writer.tolist()) for p in a]
    assert sum(len(p) for p in a) == 400
    assert not (sets[0] & sets[1]) and not (sets[0] & sets[2]) and not (sets[1] & sets[2])
    assert all((p.writer == q.writer).all() for p, q in zip(a, b))


def test_report_counts_auto_errors_and_digit_swaps():
    C = hw.CLASSES.index
    y = np.array([C("1"), C("2"), C("3"), C("blank"), C("multiple")])
    pred = np.array([C("1"), C("3"), C("3"), C("1"), C("multiple")])
    conf = np.array([0.99, 0.95, 0.5, 0.9, 0.99])
    r = evaluate.report(y, pred, conf, 0.8)
    assert r.auto_errors == 2 and r.digit_swaps == 1          # 2→3（数字の取り違え）と 空欄→1
    assert r.auto_rate == pytest.approx(0.6) and r.accuracy == pytest.approx(0.6)
    assert evaluate.choose_threshold(y, pred, conf, target=0.0) == 0.96


def test_real_data_folder_round_trip(tmp_path):
    (tmp_path / "cells").mkdir()
    rows = [("1", "W1"), ("空欄", "W1"), ("複数", "W2"), ("ウ", "W2"), ("7", "W3")]
    with open(tmp_path / "labels.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "label", "writer", "box_mm"])
        for i, (lab, wr) in enumerate(rows):
            cv2.imwrite(str(tmp_path / "cells" / f"{i}.png"), cell("" if lab == "空欄" else lab))
            w.writerow([f"cells/{i}.png", lab, wr, 11])
    d = dataset.real(tmp_path)
    assert [hw.CLASSES[i] for i in d.y] == ["1", "blank", "multiple", "ウ"]       # 分類にない「7」は飛ばす
    assert d.writer.tolist() == ["W1", "W1", "W2", "W2"]


def test_collect_sheets_scan_and_label(tmp_path, reader):
    """筆跡の用紙を作り、指定どおりに書いてスキャンし、欄をラベル付きで切り出す。"""
    pdf = collect.make_sheets(tmp_path / "hw.pdf", writers=2, boxes=50, set_id="HWT")
    plan = json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
    assert list(plan["writers"]) == ["W001", "W002"] and len(plan["writers"]["W001"]) == 50
    assert plan["writers"]["W001"] != plan["writers"]["W002"]                    # 人ごとに並びが違う
    from examapp import sheets
    rng = random.Random(3)
    imgs = []
    for (w, labels), page in zip(plan["writers"].items(), load_pages(pdf)):
        img = Image.fromarray(page)
        d = ImageDraw.Draw(img)
        for b, lab in zip(sheets.answer_boxes(50), labels):
            text = {"blank": "", "multiple": "24"}.get(lab, lab)
            if text:
                font = ImageFont.truetype(path_for_pillow(), int(mm2px(b["h"] * (0.5 if len(text) > 1 else 0.68), DPI)))
                d.text((mm2px(b["x"] + b["w"] / 2, DPI), img.height - mm2px(b["y"] + b["h"] / 2, DPI)), text, font=font, fill=30, anchor="mm",
                       stroke_width=1, stroke_fill=30)
        imgs.append(scan_effect(img, rng, upside_down=(w == "W002")))
    scan = to_pdf(imgs, tmp_path / "scan.pdf")
    out = tmp_path / "data"
    res = collect.read_scans(pdf.with_suffix(".json"), [scan], out, hw.PACKAGED)
    assert res["sheets"] == 2 and res["cells"] == 100 and not res["skipped"]
    assert res["disagree"] <= 2, res
    d = dataset.real(out)
    assert len(d) == 100 and set(d.writer.tolist()) == {"HWT-W001", "HWT-W002"}
    assert (out / "review.html").exists()
    again = collect.read_scans(pdf.with_suffix(".json"), [scan], out, hw.PACKAGED)    # 同じスキャンをもう一度読んでも重ならない
    assert again["cells"] == 0 and len(dataset.real(out)) == 100


def test_train_export_and_load(tmp_path):
    """学習 → ONNX の書き出し → アプリの読取で読み込める（少ないデータで流れだけを確かめる）。"""
    pytest.importorskip("torch")
    pytest.importorskip("onnx")
    from handwriting import train
    digit, kana = synth.fonts()
    src = synth.Sources(np.zeros((0, 28, 28), np.uint8), np.zeros(0, np.uint8), digit, kana)
    rng = np.random.default_rng(1)
    labels = synth.sample_labels(rng, 400)
    xs = [(hw.prepare(synth.render_cell(rng, lab, src))[0] * 255).astype(np.uint8) for lab in labels]
    d = dataset.Data(np.stack(xs), np.array([hw.CLASSES.index(lab) for lab in labels]), np.array([""] * 400), np.zeros(400, bool))
    model = train.train(d, d, epochs=1, log=lambda *_: None)
    t = train.fit_temperature(train.logits(model, d), d.y)
    out = tmp_path / "m.onnx"
    train.export(model, t, out, {"version": "test", "trained_on": "synthetic"})
    r = hw.ModelReader(out)
    assert r.info.version == "test" and r.probabilities(d.x[:5].astype(np.float32) / 255).shape == (5, len(hw.CLASSES))

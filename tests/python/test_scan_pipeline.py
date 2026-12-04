"""見本ツール（tools/simulate_scan_and_grade.py）の回帰テスト。

samples/output にある見本の答案レイアウト・スキャン PDF・取込結果を使う。
- レイアウトの形（QR の中身・欄の位置）
- 取込結果の整合（点数・分野別の集計が examcore の採点と一致するか）
- スキャン PDF の各ページを補正・特定し直して、取込結果と同じになるか（slow）
"""

import json
from pathlib import Path

import numpy as np
import pytest

from examcore.grading import Question, grade, key

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "samples" / "output"
LAYOUTS = json.loads((OUT / "answer_sheet_layout_20q.json").read_text(encoding="utf-8"))
LAYOUT_100 = json.loads((OUT / "answer_sheet_layout_100q.json").read_text(encoding="utf-8"))
RESULTS = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
DPI = json.loads((ROOT / "samples" / "data" / "simulation.json").read_text(encoding="utf-8"))["dpi"]

S = pytest.importorskip("simulate_scan_and_grade", reason="OpenCV・reportlab などが入っていない")


def _all_layouts():
    return LAYOUTS + (LAYOUT_100 if isinstance(LAYOUT_100, list) else [LAYOUT_100])


# --- レイアウト ---------------------------------------------------------------

def test_layout_ids_and_qr_payload():
    ids = [l["sheet_id"] for l in LAYOUTS]
    assert len(ids) == len(set(ids)) == len(RESULTS["trainees"])
    for l in LAYOUTS:
        magic, ts, tr, sheet = l["qr_payload"].split("|")
        assert magic == "LNEA1" and sheet == l["sheet_id"] == f"{ts}-{tr}"


@pytest.mark.parametrize("layout", _all_layouts(), ids=lambda l: f"{l['sheet_id']}-{len(l['answer_boxes'])}q")
def test_layout_boxes_inside_page_and_not_overlapping(layout):
    W, H = layout["page"]["w"], layout["page"]["h"]
    boxes = layout["answer_boxes"]
    assert sorted(b["question"] for b in boxes) == list(range(1, len(boxes) + 1))
    for b in boxes:
        assert 0 <= b["x"] and b["x"] + b["w"] <= W and 0 <= b["y"] and b["y"] + b["h"] <= H
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            apart = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
            assert apart, (a["question"], b["question"])
    assert {m["name"] for m in layout["markers"]} == set(S.CORNERS)
    q = layout["qr"]
    assert q["x"] + q["size"] <= W and q["y"] + q["size"] <= H


# --- 取込結果の整合 -----------------------------------------------------------

QUESTIONS = [Question(q["no"], q["exam"], key(str(q["answer"])), {"cur": q["category"]}) for q in RESULTS["questions"]]
SHEETS = RESULTS["sheets"]


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda s: s["trainee_id"])
def test_results_match_examcore_grading(sheet):
    g = grade(QUESTIONS, {a["q"]: a["value"] for a in sheet["answers"]}, "cur", S.CATS)
    assert (g.score, g.n) == (sheet["score"], sheet["n"])
    assert {c: (t.correct, t.total) for c, t in g.by_category.items()} == {c: (v["correct"], v["total"]) for c, v in sheet["by_category"].items()}
    assert {e: (t.correct, t.total) for e, t in g.by_exam.items()} == {e: (v["correct"], v["total"]) for e, v in sheet["by_exam"].items()}


def test_scan_batch_log_is_consistent():
    b = RESULTS["scan_batch"]
    log = b["log"]
    assert b["pages"] == len(log) == len({e["page"] for e in log})
    ok = [e for e in log if e["status"] == "ok"]
    assert len(ok) == b["recognized"] == len(SHEETS)
    assert sorted(e["trainee_id"] for e in ok) == sorted(s["trainee_id"] for s in SHEETS)
    everyone = {t["id"] for t in RESULTS["trainees"]}
    assert set(b["absent"]) == everyone - {s["trainee_id"] for s in SHEETS}
    for d in b["duplicates"]:
        first = next(e for e in log if e["page"] == d["duplicate_of_page"])
        assert first["status"] == "ok" and first["sheet_id"] == d["sheet_id"]
    assert b["rotated180"] == sum(1 for e in ok if e["rotated180"])


def test_ocr_check_counts():
    cells = [a for s in SHEETS for a in s["answers"]]
    c = RESULTS["ocr_check"]
    assert c["cells"] == len(cells)
    assert c["misread"] == sum(1 for a in cells if a["value"] != ("複数" if a["written"] == "23" else a["written"]))
    assert c["misread"] == 0


# --- 画像処理の単体 -----------------------------------------------------------

LAYOUT = LAYOUTS[0]


def _page_size():
    return int(S.mm2px(LAYOUT["page"]["h"], DPI)), int(S.mm2px(LAYOUT["page"]["w"], DPI))


def test_blank_page_is_rejected():
    rect, info = S.rectify_checked(np.full(_page_size(), 255, np.uint8), LAYOUT, DPI)
    assert rect is None and info["markers"] == 0 and info["reason"]


def test_page_with_markers_only_is_rejected():
    # マーカーだけあって解答欄の枠がない紙（別の用紙）は、枠線の検証で落とす
    H, W = _page_size()
    img = np.full((H, W), 255, np.uint8)
    for m in LAYOUT["markers"]:
        x0, y0 = int(S.mm2px(m["x"], DPI)), int(H - S.mm2px(m["y"] + m["size"], DPI))
        s = int(S.mm2px(m["size"], DPI))
        img[y0:y0 + s, x0:x0 + s] = 0
    rect, info = S.rectify_checked(img, LAYOUT, DPI)
    assert rect is None and info["markers"] == 4 and info["frame"] < S.FRAME_MIN


@pytest.fixture(scope="module")
def temps():
    return S.make_templates(int(S.mm2px(11, DPI)))


def test_read_cell_blank(temps):
    assert S.read_cell(np.full((80, 80), 255, np.uint8), temps)[2] == "blank"


@pytest.mark.parametrize("digit", list("1234"))
def test_read_cell_printed_digit(temps, digit):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (80, 80), 255)
    ImageDraw.Draw(img).text((40, 40), digit, font=ImageFont.truetype(S.FONT_PATH, 48), fill=0, anchor="mm")
    value, conf, kind = S.read_cell(np.asarray(img), temps)
    assert (value, kind) == (digit, "digit") and conf >= 0.8


def test_read_cell_two_digits_is_multiple(temps):
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("L", (120, 80), 255)
    ImageDraw.Draw(img).text((60, 40), "2 3", font=ImageFont.truetype(S.FONT_PATH, 44), fill=0, anchor="mm")
    assert S.read_cell(np.asarray(img), temps)[2] == "multiple"


# --- スキャン PDF の読み直し（slow） -------------------------------------------

@pytest.fixture(scope="module")
def scanned_pages():
    pdfium = pytest.importorskip("pypdfium2")
    doc = pdfium.PdfDocument(str(OUT / "scan" / "scanned_batch.pdf"))
    return [np.asarray(doc[i].render(scale=DPI / 72, grayscale=True).to_pil().convert("L")) for i in range(len(doc))]


@pytest.mark.slow
def test_rescan_identifies_every_page(scanned_pages):
    log = RESULTS["scan_batch"]["log"]
    assert len(scanned_pages) == len(log)
    for gray, e in zip(scanned_pages, log):
        rect, info = S.rectify_checked(gray, LAYOUT, DPI)
        assert rect is not None, (e["page"], info)
        text, flipped = S.read_qr_region(rect, LAYOUT, DPI)
        assert text and text.split("|")[3] == e["sheet_id"] and flipped == e["rotated180"], e["page"]


@pytest.mark.slow
def test_rescan_reads_same_answers(scanned_pages, temps):
    layouts = {l["sheet_id"]: l for l in LAYOUTS}
    diffs = 0
    for s in SHEETS:
        rect, _ = S.rectify_checked(scanned_pages[s["scan_page"] - 1], LAYOUT, DPI)
        _, flipped = S.read_qr_region(rect, LAYOUT, DPI)
        if flipped:
            rect = S.cv2.rotate(rect, S.cv2.ROTATE_180)
        want = {a["q"]: a["value"] for a in s["answers"]}
        for b in layouts[s["sheet_id"]]["answer_boxes"]:
            x0, x1 = int(S.mm2px(b["x"] + 1, DPI)), int(S.mm2px(b["x"] + b["w"] - 1, DPI))
            y0, y1 = int(rect.shape[0] - S.mm2px(b["y"] + b["h"] - 1, DPI)), int(rect.shape[0] - S.mm2px(b["y"] + 1, DPI))
            diffs += S.read_cell(rect[y0:y1, x0:x1], temps)[0] != want[b["question"]]
    assert diffs == 0

"""モックアプリ（mock/）用の画像とデータを、見本の出力から作る。

使い方（先に generate_sample_pdfs.py と simulate_scan_and_grade.py を実行しておく）:
    python3 tools/build_mock.py
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "output"
MOCK = ROOT / "mock"
ASSETS = MOCK / "assets"


def render(pdf: Path, dpi: int, dest: Path, prefix: str, quality: int = 72) -> list[str]:
    dest.mkdir(parents=True, exist_ok=True)
    names = []
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), f"{td}/p"], check=True)
        for i, f in enumerate(sorted(Path(td).glob("p*.png")), 1):
            name = f"{prefix}-{i:02d}.jpg"
            Image.open(f).convert("RGB").save(dest / name, quality=quality, optimize=True)
            names.append(f"assets/{dest.name}/{name}")
    return names


def main() -> None:
    res = json.loads((OUT / "results.json").read_text(encoding="utf-8"))
    bank = json.loads((ROOT / "samples" / "data" / "question_bank.json").read_text(encoding="utf-8"))
    layout = json.loads((OUT / "answer_sheet_layout_20q.json").read_text(encoding="utf-8"))[0]

    # 補正後の答案画像（画面表示・修正画面用）
    sheets_dir = ASSETS / "sheets"
    sheets_dir.mkdir(parents=True, exist_ok=True)
    for s in res["sheets"]:
        im = Image.open(OUT / s["image"]).convert("L")
        im = im.resize((900, round(900 * 297 / 210)), Image.LANCZOS)
        name = f"{s['sheet_id']}.jpg"
        im.save(sheets_dir / name, quality=74, optimize=True)
        s["image"] = f"assets/sheets/{name}"

    print_pages = render(OUT / "graded_results.pdf", 72, ASSETS / "print", "graded")
    booklet = render(OUT / "question_booklet.pdf", 60, ASSETS / "booklet", "booklet")
    blank = render(OUT / "answer_sheets.pdf", 60, ASSETS / "blank", "sheet")
    scans = render(OUT / "scan" / "scanned_batch.pdf", 30, ASSETS / "scan", "scan", 65)
    sample100 = render(OUT / "graded_sample_100q.pdf", 90, ASSETS / "print100", "graded100")

    data = {
        "testSession": res["test_session"],
        "questions": [{k: q[k] for k in ("no", "id", "exam", "year", "category", "subcategory", "text", "answer")}
                      for q in res["questions"]],
        "bank": [{k: q[k] for k in ("id", "exam", "year", "category", "subcategory", "text", "answer")}
                 for q in bank["questions"]],
        "trainees": res["trainees"],
        "history": res["history"],
        "scanBatch": {**res["scan_batch"], "thumbs": scans},
        "ocrCheck": res["ocr_check"],
        "sheets": [{
            "traineeId": s["trainee_id"], "sheetId": s["sheet_id"], "scanPage": s["scan_page"],
            "rotated180": s["rotated180"], "image": s["image"],
            "answers": [{"q": a["q"], "value": a["value"], "confidence": a["confidence"],
                         "method": a["method"]} for a in s["answers"]],
        } for s in res["sheets"]],
        "layout": {"boxes": layout["answer_boxes"], "page": layout["page"]},
        "printPages": print_pages,
        "bookletPages": booklet,
        "blankSheets": blank,
        "sample100": sample100,
    }
    js = "// tools/build_mock.py が生成（見本データ。実在の人物・成績ではありません）\n"
    js += "window.MOCK = " + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    (MOCK / "data.js").write_text(js, encoding="utf-8")
    print("data.js", len(js) // 1024, "KB;", len(print_pages), "print pages;", len(scans), "scan pages")


if __name__ == "__main__":
    main()

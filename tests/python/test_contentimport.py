"""IPA の PDF の取込（examapp.contentimport と services.content）のテスト。

本物の IPA の PDF は使わず、tests/python/ipafake.py で IPA の冊子に似せた PDF を作って確かめる。
"""

import base64
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

import pypdf
import pytest
from PIL import Image
from reportlab.pdfgen import canvas

import ipafake as F
from examapp.contentimport import answers, classify, dedupe, questions
from examapp.contentimport.pdftext import NoTextError
from examapp.db import AuditLog, Question
from examapp.services import bank, content, open_context, roster, sessions
from examapp.services.context import UserError

TITLE = "令和6年度 ITパスポート試験 公開問題"


def nfkc(s):
    return unicodedata.normalize("NFKC", s).replace(" ", "")


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    d = tmp_path_factory.mktemp("ipa")
    qs = F.make_questions(14)
    one = F.build_booklet(F.FakeBooklet(TITLE, qs, intro=(9, 11)), d / "one.pdf")
    two = F.build_booklet(F.FakeBooklet(TITLE, qs, intro=(9, 11), columns=2, encrypt=True), d / "two.pdf")
    return {"dir": d, "qs": qs, "one": one, "two": two}


# --- 切り出し ---------------------------------------------------------------------

@pytest.mark.parametrize("which", ["one", "two"])
def test_split_finds_every_question_with_its_own_text(pdfs, which):
    r = questions.split(pdfs[which])
    assert [q.no for q in r.questions] == list(range(1, 15))
    assert r.columns == (1 if which == "one" else 2)
    for q, fq in zip(r.questions, pdfs["qs"]):
        t = nfkc(q.text)
        assert t.startswith(f"問{fq.no}"), q.no
        assert nfkc(fq.text[:15]) in t, q.no
        for c in fq.choices:  # 自分の選択肢はすべて入り、
            assert nfkc(c[:6]) in t, (q.no, c)
        others = [o for o in pdfs["qs"] if o.no != fq.no]
        assert not any(nfkc(o.text[:20]) in t for o in others), q.no  # ほかの問題の本文は入らない
        assert "公開問題" not in q.text and "－" not in q.text      # 柱・ページ番号は入らない
        assert not q.issues, (q.no, q.issues)
        assert q.label and q.label["bbox"][2] - q.label["bbox"][0] < 40


def test_split_page_spanning_intro_and_last(pdfs):
    r = questions.split(pdfs["one"])
    by = {q.no: q for q in r.questions}
    assert len(by[9].parts) == 2 and by[9].parts[0].page + 1 == by[9].parts[1].page  # ページをまたぐ
    assert [n for n, q in by.items() if q.intro] == [9, 10, 11]                      # 中問の文章
    assert by[9].intro_id == by[11].intro_id and by[9].intro[0].bbox == by[11].intro[0].bbox
    assert "中問" not in by[8].text and "中問" not in by[9].text
    last = by[14]
    assert "終わり" not in last.text and "メモ" not in last.text
    assert max(p.page for p in last.parts) < r.pages - 1   # メモ用紙のページは含めない


def test_two_column_parts_stay_in_their_column(pdfs):
    r = questions.split(pdfs["two"])
    w = 595.27
    for q in r.questions:
        for p in q.parts:
            assert p.bbox[2] <= w / 2 + 3 or p.bbox[0] >= w / 2 - 3, (q.no, p.bbox)


def test_scanned_pdf_is_rejected(tmp_path):
    img = tmp_path / "scan.png"
    Image.new("L", (400, 560), 255).save(img)
    pdf = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawImage(str(img), 0, 0, 595, 842)
    c.save()
    with pytest.raises(NoTextError):
        questions.split(pdf)


def test_not_a_booklet(tmp_path):
    pdf = tmp_path / "memo.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawString(100, 700, "hello")
    c.save()
    with pytest.raises(ValueError):
        questions.split(pdf)


# --- 解答例 -----------------------------------------------------------------------

def test_answers_with_category_words(tmp_path):
    rows = F.answer_rows(14)
    rs = answers.parse(F.build_answers(tmp_path / "a.pdf", TITLE, rows))
    assert sorted(rs) == list(range(1, 15))
    for no, ans, fld, minor in rows:
        want = "ALL" if no == 3 else answers.to_answer(ans)  # 問3 は注記で全員正解
        assert (rs[no].answer, rs[no].field, rs[no].minor) == (want, fld, minor), no
    assert rs[5].answer == "1,3"


def test_answers_with_letters_and_numbers(tmp_path):
    rows = F.answer_rows(80, ranges=((1, 50, "テクノロジ"), (51, 60, "マネジメント"), (61, 80, "ストラテジ")))
    rs = answers.parse(F.build_answers(tmp_path / "a.pdf", "平成31年度 春期 基本情報技術者試験 午前", rows, letters=True))
    assert len(rs) == 80
    assert all((rs[no].field, rs[no].minor) == (fld, minor) for no, _, fld, minor in rows)


def test_answers_without_categories(tmp_path):
    rs = answers.parse(F.build_answers(tmp_path / "a.pdf", TITLE, F.answer_rows(10), categories=False))
    assert len(rs) == 10 and all(r.field == "" for r in rs.values())


@pytest.mark.parametrize("line, want", [("問1 ア 問2 イ", {1: "1", 2: "2"}), ("問 12 ア又はウ", {12: "1,3"}), ("問３ 全員正解", {3: "ALL"}),
                                        ("問4 エ，イ ストラテジ系", {4: "2,4"}), ("問番号 正解 分野", {})])
def test_answer_lines(line, want):
    assert {k: v.answer for k, v in answers.parse_lines([line]).items()} == want


# --- 分野 -------------------------------------------------------------------------

def test_categories_by_number_and_words():
    assert classify.by_number("ip", 30, 100) == "ストラテジ" and classify.by_number("ip", 60, 100) == "テクノロジ"
    assert classify.by_number("fe_am", 55, 80) == "マネジメント"
    assert classify.by_number("ip", 30, 14) == ""  # 問題数が違えば使わない
    assert classify.current("ip", "IP", 30, 100, "テクノロジ", "") == ("テクノロジ", 1.0)  # 解答例の分野が優先
    assert classify.by_words("プロジェクトの WBS と進捗の管理", "IP")[0] == "マネジメント"
    assert classify.by_words("株式会社の損益計算書と売上", "IP")[0] == "ストラテジ"
    assert classify.new("テクノロジ", "セキュリティ", "")[0] == "セキュリティ・倫理"
    assert classify.new("ストラテジ", "法務", "著作権の保護期間")[0] == "セキュリティ・倫理"
    assert classify.new("ストラテジ", "企業活動", "売上の分析")[0] == "ビジネス"


# --- 同一問題 ---------------------------------------------------------------------

def test_dedupe_groups_same_question_across_years():
    base = "ある企業の売上と費用の関係を表す損益分岐点の説明として、最も適切なものはどれか。ア 固定費 イ 変動費 ウ 限界利益 エ 売上高"
    items = [("2024-001", base), ("2023-010", "問10 " + base.replace("、", "，")), ("2022-003", base.replace("固定費", "1,200 万円"))]
    g = dedupe.groups(items, order=["2022-003", "2023-010", "2024-001"])
    assert g["2024-001"] == g["2023-010"] == "2023-010"
    assert g["2022-003"] == "2022-003"
    assert dedupe.groups([("a", "図の値"), ("b", "図の値")]) == {"a": "a", "b": "b"}  # 短すぎる本文は判定しない


# --- 取込（サービス）--------------------------------------------------------------

@pytest.fixture
def ctx(tmp_path):
    c = open_context(tmp_path / "home")
    for i in range(3):
        roster.add(c, f"受講 {i}", str(i))
    yield c
    c.close()


def files_for(d: Path, key: str, qs: list, rows=None, title=TITLE, **kw) -> list[tuple[str, bytes]]:
    q = F.build_booklet(F.FakeBooklet(title, qs, **kw), d / f"{key}_qs.pdf")
    a = F.build_answers(d / f"{key}_ans.pdf", title, rows or F.answer_rows(len(qs)))
    return [(q.name, q.read_bytes()), (a.name, a.read_bytes())]


def test_import_local_pdfs(ctx, tmp_path):
    st = content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", F.make_questions(14), intro=(9, 11)))
    assert st["errors"] == [] and st["sets"][0]["n"] == 14 and not st["sets"][0]["existing"]
    r = content.import_staged(ctx, "2024r06_ip")
    assert (r["imported"], r["n"], r["inactive"], r["issues"]) == (True, 14, 0, 0)
    q = bank.get_question(ctx, "2024r06_ip-007")
    assert q["source"] == "出典：令和6年度 ITパスポート試験 公開問題 問7" and q["has_pdf"]
    assert q["categories"]["cur"] == "ストラテジ" and q["subcategory"]
    assert bank.get_question(ctx, "2024r06_ip-003")["answer"] == "ALL"
    assert bank.get_question(ctx, "2024r06_ip-005")["answer"] == "1,3"
    img = content.question_image(ctx, "2024r06_ip-010")
    assert img.startswith("data:image/png;base64,")
    im = Image.open(__import__("io").BytesIO(base64.b64decode(img.split(",", 1)[1])))
    assert im.width > 300 and im.height > 100
    sets = content.exam_sets(ctx)
    assert sets[0]["key"] == "2024r06_ip" and sets[0]["n"] == 14
    assert (ctx.paths.files / "ipa" / "2024r06_ip" / "2024r06_ip_qs.pdf").exists()
    assert not (ctx.paths.files / "ipa" / "_staging" / "2024r06_ip").exists()
    assert bank.stats(ctx)["latest"][0]["label"] == TITLE


def test_stage_file_errors(ctx, tmp_path):
    fs = files_for(tmp_path, "2024r06_ip", F.make_questions(4))
    r = content.stage_files(ctx, [("問題.pdf", fs[0][1]), ("2024r06_ip_ans.pdf", b"<html>"), ("2024r06_ip_qs.pdf", fs[0][1]),
                                  ("2024r06h_st_am2_qs.pdf", fs[0][1])])
    assert len(r["errors"]) == 3  # 名前が違う・PDF でない・対象外の試験
    assert r["sets"][0]["ready"] is False and "解答例" in r["sets"][0]["error"]
    with pytest.raises(UserError):
        content.import_staged(ctx, "2024r06_ip")


def test_reimport_shows_diff_and_needs_confirm(ctx, tmp_path):
    qs = F.make_questions(14)
    rows = F.answer_rows(14)
    content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", qs, rows))
    content.import_staged(ctx, "2024r06_ip")
    bank.set_category(ctx, "2024r06_ip-002", "new", "テクノロジ")   # 手で直した分野
    rows2 = [(n, "エ" if n == 2 else a, f, m) for n, a, f, m in rows if n != 14]
    p = content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", qs[:13], rows2, memo_page=True))["sets"][0]
    assert p["existing"] and p["needs_confirm"]
    assert p["diff"]["removed"] == [14] and p["diff"]["answers"][0]["no"] == 2
    r = content.import_staged(ctx, "2024r06_ip")
    assert r["imported"] is False  # 確認なしでは反映しない
    assert bank.get_question(ctx, "2024r06_ip-002")["answer"] != "4" or rows[1][1] == "エ"
    r = content.import_staged(ctx, "2024r06_ip", confirm=True)
    assert r["imported"]
    q2 = bank.get_question(ctx, "2024r06_ip-002")
    assert q2["answer"] == "4" and q2["categories"]["new"] == "テクノロジ" and q2["methods"]["new"] == "manual"
    q14 = bank.get_question(ctx, "2024r06_ip-014")
    assert not q14["active"] and q14["issue"]
    with ctx.db.session() as s:
        assert s.query(AuditLog).filter_by(action="question.answer", target="2024r06_ip-002").count() == 1


def test_same_question_in_another_year_is_grouped_and_not_repeated(ctx, tmp_path):
    a = F.make_questions(14, seed=1)
    b = F.make_questions(14, seed=2)
    b[3] = F.FakeQ(4, a[0].text, a[0].choices)  # 2023 年度の問4 は 2024 年度の問1 と同じ
    content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", a))
    content.import_staged(ctx, "2024r06_ip")
    content.stage_files(ctx, files_for(tmp_path, "2023r05_ip", b, title="令和5年度 ITパスポート試験 公開問題"))
    r = content.import_staged(ctx, "2023r05_ip")
    assert r["duplicates"] == 0  # 古い年度の方がグループの代表
    g = {q["id"]: q["group"] for q in bank.list_questions(ctx, limit=100)["items"]}
    assert g["2024r06_ip-001"] == g["2023r05_ip-004"] == "2023r05_ip-004"
    assert len(set(g.values())) == 27
    s = sessions.create(ctx, {"n": 27, "scope": "IP", "scheme": "cur", "seed": 1, "allow_short": True})
    with ctx.db.session() as ss:
        from examapp.db import TestSession
        picked = {x.question_id for x in ss.get(TestSession, s["id"]).questions}
    assert not {"2024r06_ip-001", "2023r05_ip-004"} <= picked  # 同じ問題を 1 回に 2 つ出さない


def test_inactive_and_issue_filters(ctx, tmp_path):
    rows = [r for r in F.answer_rows(14) if r[0] != 6]  # 問6 の正解がない
    content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", F.make_questions(14), rows))
    r = content.import_staged(ctx, "2024r06_ip")
    assert (r["inactive"], r["issues"]) == (1, 1)
    assert [q["id"] for q in bank.list_questions(ctx, status="inactive")["items"]] == ["2024r06_ip-006"]
    assert "正解" in bank.list_questions(ctx, status="issues")["items"][0]["issue"]
    assert bank.list_questions(ctx)["total"] == 13
    st = bank.stats(ctx)
    assert (st["total"], st["issues"], st["inactive"]) == (13, 1, 1)
    bank.set_answer(ctx, "2024r06_ip-006", "ウ")
    q = content.set_active(ctx, "2024r06_ip-006", True)
    assert q["active"] and not q["issue"]
    content.set_active(ctx, "2024r06_ip-001", False)
    assert bank.list_questions(ctx)["total"] == 13


def test_booklet_renumbers_and_keeps_source(ctx, tmp_path):
    qs = F.make_questions(14)
    rows = [(n, a, "ストラテジ", m) for n, a, _, m in F.answer_rows(14)]
    content.stage_files(ctx, files_for(tmp_path, "2024r06_ip", qs, rows, intro=(9, 11), encrypt=True))
    content.import_staged(ctx, "2024r06_ip")
    s = sessions.create(ctx, {"n": 14, "scope": "IP", "scheme": "cur", "weights": {"ストラテジ": 100, "マネジメント": 0, "テクノロジ": 0}, "seed": 3})
    assert s["n"] == 14
    pdf = pypdf.PdfReader(ctx.paths.abs(s["documents"]["booklet"]))
    text = "".join(p.extract_text() for p in pdf.pages[1:])
    for k in range(1, 15):
        assert f"公開問題 問{k}" in text  # 出典には元の問番号が残る
    assert text.count("次の文章は") == 1 and "問9〜問11で使います" in text.replace(" ", "")
    for q in qs:
        assert nfkc(q.choices[0][:5]) in nfkc(text)


def test_download_only_from_ipa(ctx, tmp_path):
    with pytest.raises(UserError):
        content.download(ctx, "2024r06_ip", "https://example.com/a.pdf", "https://www.ipa.go.jp/b.pdf")
    with pytest.raises(UserError):
        content.download(ctx, "2024r06_ip", "http://www.ipa.go.jp/a.pdf", "https://www.ipa.go.jp/b.pdf")
    src = dict(files_for(tmp_path, "2024r06_ip", F.make_questions(6)))

    def fake(url, dest):
        Path(dest).write_bytes(src["2024r06_ip_" + ("qs" if "qs" in url else "ans") + ".pdf"])

    p = content.download(ctx, "2024r06_ip", "https://www3.jitec.ipa.go.jp/x/2024r06_ip_qs.pdf",
                         "https://www3.jitec.ipa.go.jp/x/2024r06_ip_ans.pdf", fetch=fake)
    assert p["ready"] and p["n"] == 6
    assert content.import_staged(ctx, "2024r06_ip")["imported"]


def test_check_updates_and_hint(ctx):
    page = ('<a href="pdf/2025r07_ip_qs.pdf">問</a><a href="pdf/2025r07_ip_ans.pdf">解</a>'
            '<a href="pdf/2024r06_ip_qs.pdf">問</a>')
    srcs = {"sources": [{"name": "IP", "page": "https://www3.jitec.ipa.go.jp/q.html"}], "publish_months": {"IP": [4, 5]}}
    (ctx.paths.home / "ipa_sources.json").write_text(json.dumps(srcs), encoding="utf-8")  # データフォルダの一覧が優先
    assert content.update_hint(ctx, date(2027, 5, 1))
    assert content.update_hint(ctx, date(2027, 3, 1)) == ""
    r = content.check_updates(ctx, get=lambda url: page)
    keys = {s["key"]: s for s in r["sets"]}
    assert keys["2025r07_ip"]["ready"] and not keys["2024r06_ip"]["ready"]
    assert keys["2025r07_ip"]["qs"] == "https://www3.jitec.ipa.go.jp/pdf/2025r07_ip_qs.pdf"
    assert r["checked_at"]
    assert content.update_hint(ctx, date.today().replace(month=5)) == "" or date.today().month < 4

    def down(url):
        raise OSError("つながらない")

    r = content.check_updates(ctx, get=down)
    assert r["sets"][0]["key"] == "" and "取得できない" in r["sets"][0]["notes"][0]

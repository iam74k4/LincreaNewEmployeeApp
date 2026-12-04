"""本番のアプリ（examapp）の結合テスト。一時フォルダに SQLite を作り、作成 → 印刷 → 記入 → スキャン → 採点 を通す。"""

import base64
import json
import threading
import time
import urllib.request
from pathlib import Path

import pypdf
import pytest

from examcore.answers import normalize
from examcore.grading import ALL, Question as CoreQ, grade, key

import fakescan
from examapp import sheets
from examapp.db import AuditLog
from examapp.db import TestSession as Session_
from examapp.desktop.api import Api, api_methods
from examapp.desktop.lock import AlreadyRunning, InstanceLock
from examapp.desktop.server import DevShell, serve_in_thread
from examapp.desktop.watcher import FolderWatcher, wait_stable
from examapp.services import backup, bank, open_context, results, roster, scanning, sessions, settings
from examapp.services.context import UserError

ROOT = Path(__file__).resolve().parents[2]
TRAINEES = json.loads((ROOT / "samples/data/trainees.json").read_text(encoding="utf-8"))
PACK = json.loads((ROOT / "samples/data/question_bank.json").read_text(encoding="utf-8"))


def seeded(home: Path):
    ctx = open_context(home)
    for t in TRAINEES:
        roster.add(ctx, t["name"], t["employee_no"], t["cohort"])
    bank.import_pack(ctx, PACK)
    return ctx


@pytest.fixture
def ctx(tmp_path):
    c = seeded(tmp_path / "home")
    yield c
    c.close()


@pytest.fixture(scope="module")
def scanned(tmp_path_factory):
    """1 回分を作って取り込んだ状態（12 名中 11 名・1 名上下逆・二重 1・白紙 1）。"""
    d = tmp_path_factory.mktemp("scanned")
    c = seeded(d / "home")
    info = sessions.create(c, {"n": 20, "scheme": "cur", "date": "2027-01-14", "seed": 3})
    truth = fakescan.make_scan(c, info["id"], d / "scan.pdf")
    summary = scanning.ingest(c, d / "scan.pdf")
    yield {"ctx": c, "info": info, "truth": truth, "summary": summary, "pdf": d / "scan.pdf"}
    c.close()


# --- DB ---------------------------------------------------------------------------

def test_database_is_created_at_head_and_reopens_without_backup(tmp_path):
    c = open_context(tmp_path / "h")
    assert c.db.current_revision() == c.db.head_revision()
    c.close()
    c = open_context(tmp_path / "h")
    assert not list((tmp_path / "h" / "backups").glob("*"))
    with c.db.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
    c.close()


def test_upgrade_takes_a_backup_first(tmp_path):
    """版が古い DB を開くと、更新の前にバックアップを取ってから最新にする。"""
    c = open_context(tmp_path / "h")
    roster.add(c, "見本 太郎", "1")
    c.close()
    from examapp.db.session import Database
    db = Database(tmp_path / "h" / "data.sqlite3")
    with db.engine.begin() as conn:
        conn.exec_driver_sql("UPDATE alembic_version SET version_num='0000_fake'")
    db.dispose()
    # 0000_fake は存在しない版なので、更新は失敗する。そのときも先にバックアップができている
    with pytest.raises(Exception):
        open_context(tmp_path / "h")
    bk = list((tmp_path / "h" / "backups").glob("*.sqlite3"))
    assert len(bk) == 1
    import sqlite3
    assert sqlite3.connect(bk[0]).execute("select count(*) from trainee").fetchone()[0] == 1


# --- 名簿 -------------------------------------------------------------------------

def test_roster_add_update_and_duplicates(ctx):
    t = roster.add(ctx, "新人 一郎", "2026999", "2026年度入社")
    assert t["id"].startswith("TR-") and t["active"]
    with pytest.raises(UserError):
        roster.add(ctx, "別の人", "2026999")
    with pytest.raises(UserError):
        roster.add(ctx, "", "1")
    assert roster.update(ctx, t["id"], name="新人 一朗", active=False) == {**t, "name": "新人 一朗", "active": False}
    assert t["id"] not in {x["id"] for x in roster.list_trainees(ctx, active_only=True)}


@pytest.mark.parametrize("enc", ["utf-8-sig", "cp932"])
def test_roster_csv_import(ctx, enc):
    csv = "社員番号,氏名,入社年度\n2026001,見本 太郎（改）,2026年度入社\n2027001,新人 二郎,2027年度入社\n,名前だけ,\n2027001,重複,\n"
    r = roster.import_csv(ctx, roster.decode(csv.encode(enc)))
    assert (r["added"], r["updated"], len(r["errors"])) == (1, 1, 2)
    names = {t["employee_no"]: t["name"] for t in roster.list_trainees(ctx)}
    assert names["2026001"] == "見本 太郎（改）" and names["2027001"] == "新人 二郎"


def test_roster_csv_requires_headers(ctx):
    with pytest.raises(UserError):
        roster.import_csv(ctx, "a,b\n1,2\n")


# --- 問題 -------------------------------------------------------------------------

def test_pack_gets_both_schemes(ctx):
    q = bank.get_question(ctx, "IP-01")
    assert q["categories"]["cur"] == "ストラテジ" and q["categories"]["new"] in ("ビジネス", "セキュリティ・倫理")
    st = bank.stats(ctx)
    assert st["total"] == 30 and st["years"] == [2023, 2024, 2025]
    assert sum(sum(y.values()) for e in st["counts"]["new"].values() for y in e.values()) == 30


@pytest.mark.parametrize("raw, want", [(2, "2"), ("ウ", "3"), ("2,4", "2,4"), ([4, 2], "2,4"), ("全員正解", "ALL"), ("イ・エ", "2,4")])
def test_normalize_answer(raw, want):
    assert bank.normalize_answer(raw) == want


@pytest.mark.parametrize("bad", ["5", "", "x"])
def test_normalize_answer_rejects(bad):
    with pytest.raises(UserError):
        bank.normalize_answer(bad)


def test_manual_category_survives_reimport(ctx):
    bank.set_category(ctx, "IP-01", "new", "テクノロジ")
    bank.import_pack(ctx, PACK)
    q = bank.get_question(ctx, "IP-01")
    assert q["categories"]["new"] == "テクノロジ" and q["methods"]["new"] == "manual"
    with pytest.raises(UserError):
        bank.set_category(ctx, "IP-01", "new", "ストラテジ")  # 新制度の分野ではない


def test_list_questions_filters(ctx):
    assert bank.list_questions(ctx, exam="FE")["total"] == 10
    assert bank.list_questions(ctx, scheme_key="cur", category="マネジメント")["total"] == 6
    assert bank.list_questions(ctx, text="SWOT")["total"] == 1


# --- テスト回 ---------------------------------------------------------------------

def test_plan_matches_core_allocation(ctx):
    p = sessions.plan(ctx, {"n": 20, "scheme": "cur", "scope": "mix", "ratio": "6:4"})
    got = {r["exam"]: {c: v["n"] for c, v in r["cats"].items()} for r in p["rows"]}
    assert got == {"IP": {"ストラテジ": 4, "マネジメント": 2, "テクノロジ": 6}, "FE": {"ストラテジ": 2, "マネジメント": 1, "テクノロジ": 5}}
    assert p["targets"] == 12 and not p["short"]


def test_create_builds_documents(ctx):
    s = sessions.create(ctx, {"n": 20, "scheme": "cur", "seed": 1, "title": "第1回 確認テスト", "date": "2027-01-14"})
    assert (s["id"], s["label"], s["n"], s["targets"]) == ("TS-0001", "第1回", 20, 12)
    sheets_pdf = pypdf.PdfReader(ctx.paths.abs(s["documents"]["sheets"]))
    assert len(sheets_pdf.pages) == 12
    text = "".join(p.extract_text() for p in pypdf.PdfReader(ctx.paths.abs(s["documents"]["booklet"])).pages)
    assert "出典" in text and "問20" in text


def test_second_session_does_not_repeat_questions(ctx):
    a = sessions.create(ctx, {"n": 12, "scope": "IP", "scheme": "cur", "seed": 1, "allow_short": True})
    p = sessions.plan(ctx, {"n": 20, "scope": "IP", "scheme": "cur"})
    assert p["short"] and p["can"] == 20 - 12 - (20 - 20)  # IP は 20 問。12 問は予約済み
    b = sessions.create(ctx, {"n": 20, "scope": "IP", "scheme": "cur", "seed": 2, "allow_short": True})
    with ctx.db.session() as s:
        qa = {x.question_id for x in s.get(Session_, a["id"]).questions}
        qb = {x.question_id for x in s.get(Session_, b["id"]).questions}
    assert not qa & qb and b["n"] == 8 and b["shortage"] == 12


def test_shortage_needs_permission(ctx):
    with pytest.raises(UserError, match="足りません"):
        sessions.create(ctx, {"n": 50, "scheme": "cur"})


def test_other_trainees_can_get_the_same_questions(ctx):
    ids = [t["id"] for t in roster.list_trainees(ctx)]
    a = sessions.create(ctx, {"n": 20, "scope": "IP", "scheme": "cur", "targets": ids[:6], "seed": 1})
    b = sessions.create(ctx, {"n": 20, "scope": "IP", "scheme": "cur", "targets": ids[6:], "seed": 1})
    assert a["targets"] == b["targets"] == 6 and b["n"] == 20


def test_cancel_releases_questions(ctx):
    a = sessions.create(ctx, {"n": 20, "scope": "IP", "scheme": "cur", "seed": 1})
    assert sessions.plan(ctx, {"n": 20, "scope": "IP", "scheme": "cur"})["can"] == 0
    sessions.cancel(ctx, a["id"])
    assert sessions.plan(ctx, {"n": 20, "scope": "IP", "scheme": "cur"})["can"] == 20
    assert [s["id"] for s in sessions.list_sessions(ctx)] == []


@pytest.mark.parametrize("form, msg", [({"scope": "FE", "n": 100}, "60 問"), ({"years": []}, "年度"), ({"scope": "SG"}, "出題範囲"),
                                       ({"weights": {"ビジネス": 50, "テクノロジ": 30, "セキュリティ・倫理": 10}}, "100")])
def test_create_validates_form(ctx, form, msg):
    with pytest.raises(UserError, match=msg):
        sessions.plan(ctx, form)


def test_no_targets(ctx):
    for t in roster.list_trainees(ctx):
        roster.update(ctx, t["id"], active=False)
    with pytest.raises(UserError, match="対象者"):
        sessions.create(ctx, {"n": 20})


# --- 取込・採点 ------------------------------------------------------------------

def test_ingest_summary(scanned):
    s = scanned["summary"]
    assert (s["pages"], s["ok"], s["duplicate"], s["unreadable"], s["rotated180"]) == (13, 11, 1, 1, 1)
    assert s["sessions"] == [scanned["info"]["id"]]


def test_reads_every_cell_correctly(scanned):
    c, sid = scanned["ctx"], scanned["info"]["id"]
    for tid, ans in scanned["truth"].items():
        d = results.sheet_detail(c, sheets.sheet_id(sid, tid), "cur")
        assert [a["read"] for a in d["answers"]] == [normalize(ans[q]) for q in range(1, 21)], tid


def test_scores_match_core_grading(scanned):
    c, sid = scanned["ctx"], scanned["info"]["id"]
    r = results.session_results(c, sid, "cur")
    with c.db.session() as s:
        ts = s.get(Session_, sid)
        qs = [CoreQ(x.no, x.question.exam, ALL if x.question.answer == "ALL" else key(*x.question.answer.split(",")),
                    {"cur": x.question.category("cur")}) for x in ts.questions]
    for p in r["people"]:
        g = grade(qs, scanned["truth"][p["trainee"]["id"]], "cur")
        assert (p["score"], p["n"]) == (g.score, g.n)
    assert [a["employee_no"] for a in r["absent"]] == ["2026012"]
    assert all(p["check"] >= 1 for p in r["people"])  # 問5 の複数記入は要確認


def test_scheme_switch_keeps_score(scanned):
    c, sid = scanned["ctx"], scanned["info"]["id"]
    cur, new = results.session_results(c, sid, "cur"), results.session_results(c, sid, "new")
    assert [p["score"] for p in cur["people"]] == [p["score"] for p in new["people"]]
    assert new["categories"] == ["ビジネス", "テクノロジ", "セキュリティ・倫理"]


def test_same_file_is_not_ingested_twice(scanned):
    r = scanning.ingest(scanned["ctx"], scanned["pdf"])
    assert r["already"] and r["ok"] == 11


def test_graded_pdf_has_two_pages_per_person(scanned):
    c, sid = scanned["ctx"], scanned["info"]["id"]
    assert len(pypdf.PdfReader(c.paths.abs(results.graded_pdf(c, sid, "cur"))).pages) == 22
    one = results.graded_pdf(c, sid, "new", ["TR-0001"])
    assert len(pypdf.PdfReader(c.paths.abs(one)).pages) == 2


def test_analysis(scanned):
    a = results.analysis(scanned["ctx"], scanned["info"]["id"], "cur")
    assert len(a["questions"]) == 20 and all(q["total"] == 11 for q in a["questions"])
    assert a["trend"][-1]["session"] == "第1回"
    assert {p["trainee"]["id"] for p in a["follow"]} <= {p["trainee"]["id"] for p in a["people"]}


def test_correction_and_answer_change_regrade(tmp_path):
    c = seeded(tmp_path / "home")
    info = sessions.create(c, {"n": 20, "scheme": "cur", "seed": 3})
    fakescan.make_scan(c, info["id"], tmp_path / "scan.pdf", duplicate=False, blank=False)
    scanning.ingest(c, tmp_path / "scan.pdf")
    sid = sheets.sheet_id(info["id"], "TR-0001")
    before = results.sheet_detail(c, sid, "cur")
    a = before["answers"][0]
    other = next(v for v in "1234" if v != a["value"])
    want = a["answer"] if not a["correct"] else other
    assert results.correct(c, sid, 1, want)["changed"]
    after = results.sheet_detail(c, sid, "cur")
    assert after["answers"][0]["value"] == want and after["answers"][0]["corrected"] and after["answers"][0]["read"] == a["read"]
    assert after["score"] == before["score"] + (1 if not a["correct"] else -1)
    assert after["log"][0]["after"] == want
    assert results.correct(c, sid, 1, "ア" if want != "1" else "イ")["changed"]  # カタカナで入れても数字になる
    with pytest.raises(UserError):
        results.correct(c, sid, 1, "5")
    # 正解の訂正: 問2 を全員正解にすると、全員の点数が上がる（下がらない）
    r0 = results.session_results(c, info["id"], "cur")
    with c.db.session() as s:
        qid = s.get(Session_, info["id"]).questions[1].question_id
    bank.set_answer(c, qid, "全員正解")
    r1 = results.session_results(c, info["id"], "cur")
    assert all(b["score"] >= a_["score"] for a_, b in zip(r0["people"], r1["people"]))
    assert any(b["score"] > a_["score"] for a_, b in zip(r0["people"], r1["people"]))
    with c.db.session() as s:
        actions = {x.action for x in s.query(AuditLog).all()}
    assert {"sheet.correct", "question.answer", "scan.ingest", "session.create"} <= actions
    c.close()


def test_duplicate_assign_and_discard(tmp_path):
    c = seeded(tmp_path / "home")
    info = sessions.create(c, {"n": 20, "scheme": "cur", "seed": 3})
    fakescan.make_scan(c, info["id"], tmp_path / "scan.pdf", absent=2)
    scanning.ingest(c, tmp_path / "scan.pdf")
    iss = {i["status"]: i for i in scanning.issues(c)}
    assert set(iss) == {"duplicate", "unreadable"}
    # 二重: 2 枚目を採用すると、その用紙の画像が 2 枚目になる
    dup = iss["duplicate"]
    scanning.replace_with_duplicate(c, dup["id"])
    d = results.sheet_detail(c, dup["sheet_id"], "cur")
    assert d["image"] and d["n"] == 20
    # 読めないページ: 未回収の人に割り当てると、全欄が要確認の答案になる
    cands = scanning.assignable_all(c)
    assert len(cands) == 2 and cands[0]["session"] == "第1回"
    scanning.assign_page(c, iss["unreadable"]["id"], cands[0]["sheet_id"])
    d = results.sheet_detail(c, cands[0]["sheet_id"], "cur")
    assert all(a["check"] and a["value"] == "" for a in d["answers"])
    with pytest.raises(UserError):
        scanning.assign_page(c, iss["unreadable"]["id"], cands[0]["sheet_id"])
    assert scanning.issues(c) == []
    assert len(scanning.assignable(c, info["id"])) == 1
    c.close()


def test_foreign_qr_and_unknown_sheet(tmp_path):
    """別のアプリの QR・取り消したテスト回の用紙は「別の用紙」として残す。"""
    c = seeded(tmp_path / "home")
    info = sessions.create(c, {"n": 20, "scheme": "cur", "seed": 3})
    fakescan.make_scan(c, info["id"], tmp_path / "scan.pdf", absent=11, duplicate=False, blank=False)
    with c.db.session() as s:
        s.get(Session_, info["id"]).cancelled = True
    r = scanning.ingest(c, tmp_path / "scan.pdf")
    assert (r["ok"], r["unknown"]) == (0, 1)
    assert "登録されていない" in scanning.issues(c)[0]["reason"]
    c.close()


def test_unsupported_file(ctx, tmp_path):
    p = tmp_path / "名簿.xlsx"
    p.write_bytes(b"x")
    with pytest.raises(UserError):
        scanning.ingest(ctx, p)
    bad = tmp_path / "壊れた.pdf"
    bad.write_bytes(b"%PDF-1.4 broken")
    r = scanning.ingest(ctx, bad)
    assert r["status"] == "failed" and r["error"]


def test_image_file_is_accepted(scanned, tmp_path):
    """写真や画像で保存したスキャンも取り込める（大きさは A4 に合わせる）。"""
    c, sid = scanned["ctx"], scanned["info"]["id"]
    import pypdfium2 as pdfium
    page = pdfium.PdfDocument(str(scanned["pdf"]))[0].render(scale=300 / 72, grayscale=True).to_pil()
    p = tmp_path / "スキャン 1.jpg"
    page.save(p, quality=85)
    r = scanning.ingest(c, p)
    assert r["duplicate"] == 1  # すでに取り込んだ人の用紙なので二重


# --- 設定・バックアップ ------------------------------------------------------------

def test_settings(ctx):
    assert settings.get(ctx, "accept_kana") is True
    settings.update(ctx, {"accept_kana": False, "backup_keep": 3})
    assert settings.get_all(ctx)["backup_keep"] == 3
    with pytest.raises(KeyError):
        settings.update(ctx, {"unknown": 1})


def test_backup_rotation_and_restore(ctx, tmp_path):
    sessions.create(ctx, {"n": 20, "scheme": "cur", "seed": 1})
    settings.update(ctx, {"backup_folder": str(tmp_path / "bk"), "backup_keep": 2})
    for _ in range(3):
        backup.backup_now(ctx)
        time.sleep(1.05)
    zips = sorted((tmp_path / "bk").glob("*.zip"))
    assert len(zips) == 2 and backup.last_backup(ctx)
    backup.restore(zips[-1], tmp_path / "restored")
    c2 = open_context(tmp_path / "restored")
    assert [s["id"] for s in sessions.list_sessions(c2)] == ["TS-0001"]
    assert c2.paths.abs("documents/TS-0001/booklet.pdf").exists()
    c2.close()
    with pytest.raises(UserError):
        backup.restore(zips[-1], tmp_path / "restored")


# --- 外枠 -------------------------------------------------------------------------

def test_instance_lock(tmp_path):
    with InstanceLock(tmp_path / "a.lock"):
        with pytest.raises(AlreadyRunning):
            InstanceLock(tmp_path / "a.lock").acquire()
    InstanceLock(tmp_path / "a.lock").acquire().release()


def test_watcher_picks_up_existing_and_new_files(tmp_path):
    got = []
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "old.pdf").write_bytes(b"1")
    (tmp_path / "w" / "~temp.pdf").write_bytes(b"1")
    (tmp_path / "w" / "memo.txt").write_bytes(b"1")
    w = FolderWatcher(tmp_path / "w", got.append, quiet=0.3).start()
    try:
        time.sleep(0.2)
        (tmp_path / "w" / "new.pdf").write_bytes(b"12")
        deadline = time.time() + 10
        while len(got) < 2 and time.time() < deadline:
            time.sleep(0.1)
    finally:
        w.stop()
    assert sorted(Path(p).name for p in got) == ["new.pdf", "old.pdf"]


def test_wait_stable_missing_file(tmp_path):
    assert not wait_stable(tmp_path / "none.pdf", quiet=0.1, timeout=0.5)


def test_api_wraps_errors(ctx):
    api = Api(ctx, DevShell(ctx))
    assert api.add_trainee("", "")["ok"] is False
    r = api.bootstrap()
    assert r["ok"] and r["data"]["trainees"] == 12 and [s["key"] for s in r["data"]["schemes"]] == ["new", "cur"]
    assert "bootstrap" in api_methods(api) and "_ingest" not in api_methods(api)


def test_dev_server(ctx):
    srv, url = serve_in_thread(ctx)
    try:
        def post(name, *args):
            req = urllib.request.Request(url + "api/" + name, json.dumps(args).encode(), {"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req).read())
        assert post("bootstrap")["data"]["stats"]["total"] == 30
        assert urllib.request.urlopen(url).read().startswith(b"<!DOCTYPE html>")
        csv = base64.b64encode("社員番号,氏名\n9,テスト 花子\n".encode("cp932")).decode()
        assert post("import_roster", csv)["data"]["added"] == 1
        s = post("create_session", {"n": 20, "scheme": "cur", "seed": 1})["data"]
        doc = post("open_document", s["documents"]["booklet"])["data"]
        assert urllib.request.urlopen(url.rstrip("/") + doc["url"]).read().startswith(b"%PDF")
        for bad in ("files/../data.sqlite3", "files/%2E%2E/data.sqlite3", "../../etc/passwd"):
            with pytest.raises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + bad)
            assert e.value.code in (403, 404)
        with pytest.raises(urllib.error.HTTPError) as e:
            post("nope")
        assert e.value.code == 404
    finally:
        srv.shutdown()


def test_upgrade_from_first_version_keeps_questions(tmp_path):
    """0001（最初の形）の DB を開くと、バックアップを取ってから最新にし、問題はそのまま残る。"""
    from alembic import command
    from examapp.db.session import Database, _alembic_config
    home = tmp_path / "h"
    home.mkdir()
    db = Database(home / "data.sqlite3")
    with db.engine.begin() as conn:
        cfg = _alembic_config(db.url)
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        conn.exec_driver_sql("INSERT INTO question (id, exam, year, no, source, answer, group_id, subcategory, modified_note, active) "
                             "VALUES ('Q1', 'IP', 2024, 1, '', '2', 'Q1', '', '', 1)")
    db.dispose()
    c = open_context(home)
    assert c.db.current_revision() == c.db.head_revision()
    assert len(list((home / "backups").glob("before-upgrade-*.sqlite3"))) == 1
    q = bank.get_question(c, "Q1")
    assert q["answer"] == "2" and q["issue"] == ""
    c.close()

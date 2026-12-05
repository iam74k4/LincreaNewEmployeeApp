"""外部 AI による分野の分類（contentimport.aiclassify・services.categorize）のテスト。外部には送らない。"""

from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

import ipafake as F
from examapp import secondary
from examapp.contentimport import aiclassify
from examapp.db import AuditLog, Question
from examapp.desktop.api import Api
from examapp.services import bank, categorize, content, open_context, settings
from examapp.services.context import UserError
from test_app import seeded
from test_contentimport import TITLE, files_for

SCHEMES = bank.SCHEMES


# ---------------------------------------------------------------------------
# 問い合わせの形（偽のクライアント）
# ---------------------------------------------------------------------------

class FakeMessages:
    def __init__(self, rows, stop_reason="end_turn"):
        self.rows, self.stop_reason, self.calls = rows, stop_reason, []

    def create(self, **kw):
        self.calls.append(kw)
        text = json.dumps({"questions": self.rows})
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=text)])


def test_claude_request_and_answer():
    rows = [{"n": 1, "new": "セキュリティ・倫理", "cur": "テクノロジ", "minor": "技術要素", "certain": True},
            {"n": 2, "new": "ビジネス", "cur": "ストラテジ", "minor": "経営戦略", "certain": False},
            {"n": 3, "new": "宇宙", "cur": "ストラテジ", "minor": "経営戦略", "certain": True},     # 分野にない答えは捨てる
            {"n": 9, "new": "ビジネス", "cur": "ストラテジ", "minor": "経営戦略", "certain": True}]  # 番号が範囲外
    m = FakeMessages(rows)
    clf = aiclassify.ClaudeClassifier(SimpleNamespace(beta=SimpleNamespace(messages=m)), "claude-opus-5-5")
    items = [aiclassify.Item("a", "IP", "出典：令和6年度 問1", "公開鍵暗号方式で、送信者が使う鍵はどれか。"),
             aiclassify.Item("b", "FE", "出典：令和5年度 問2", "SWOT 分析" * 1000),
             aiclassify.Item("c", "IP", "出典：令和6年度 問3", "PPM の説明はどれか。")]
    got = clf.classify(items, SCHEMES)
    assert set(got) == {"a", "b"}
    assert got["a"] == aiclassify.Result({"new": "セキュリティ・倫理", "cur": "テクノロジ"}, "技術要素", True)
    assert not got["b"].certain
    kw = m.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    sch = kw["output_config"]["format"]["schema"]["properties"]["questions"]["items"]
    assert sch["properties"]["cur"]["enum"] == ["ストラテジ", "マネジメント", "テクノロジ"]
    assert sch["properties"]["new"]["enum"] == ["ビジネス", "テクノロジ", "セキュリティ・倫理"]
    assert set(sch["required"]) == {"n", "new", "cur", "minor", "certain"}
    text = kw["messages"][0]["content"][0]["text"]
    assert "問題 1（ITパスポート・令和6年度 問1）" in text and "（以下略）" in text and len(text) < 6000
    assert "セキュリティ・倫理" in kw["system"] and "技術要素" in kw["system"]


def test_new_scheme_is_described_by_name_only():
    extra = {"key": "x27", "name": "改訂案", "categories": ["A 分野", "B 分野"]}
    p = aiclassify.system_prompt([*SCHEMES, extra])
    assert "体系「改訂案」（キー x27）" in p and "- A 分野\n" in p


def test_refusal_gives_nothing():
    m = FakeMessages([{"n": 1, "new": "ビジネス", "cur": "ストラテジ", "minor": "経営戦略", "certain": True}], stop_reason="refusal")
    clf = aiclassify.ClaudeClassifier(SimpleNamespace(beta=SimpleNamespace(messages=m)), "m")
    assert clf.classify([aiclassify.Item("a", "IP", "", "x")], SCHEMES) == {}


# ---------------------------------------------------------------------------
# どの分野を AI に回し、どう書き込むか
# ---------------------------------------------------------------------------

class Fake:
    """決まった答えを返す分類（テスト用）。"""
    name = "fake"

    def __init__(self, answer=None, fail_after=None):
        self.answer = answer or (lambda it: aiclassify.Result({"new": "セキュリティ・倫理", "cur": "テクノロジ"}, "技術要素", True))
        self.fail_after, self.seen, self.calls = fail_after, [], 0

    def classify(self, items, schemes):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise secondary.SecondaryUnavailable("外部 AI につながりません")
        self.seen += [it.id for it in items]
        return {it.id: self.answer(it) for it in items}


@pytest.fixture
def imported(tmp_path):
    c = open_context(tmp_path / "home")
    content.stage_files(c, files_for(tmp_path, "2024r06_ip", F.make_questions(14)))
    content.import_staged(c, "2024r06_ip")
    yield c
    c.close()


def test_pending_skips_sure_rules_and_manual(imported):
    c = imported
    todo = {qid: (need, minor) for qid, need, minor in categorize.pending(c)}
    assert len(todo) == 14
    q = bank.get_question(c, "2024r06_ip-007")
    assert q["methods"]["cur"] == "rule"
    with c.db.session() as s:
        conf = {x.scheme_key: x.confidence for x in s.get(Question, "2024r06_ip-007").categories}
    assert conf["cur"] == 1.0 and "cur" not in todo["2024r06_ip-007"][0]     # 解答例に書かれた分野は AI に回さない
    assert "new" in todo["2024r06_ip-007"][0]
    bank.set_category(c, "2024r06_ip-007", "new", "ビジネス")
    todo = {qid: need for qid, need, _ in categorize.pending(c)}
    assert "new" not in todo.get("2024r06_ip-007", [])                       # 手で直した分野は回さない
    assert {k for qid, need, _ in categorize.pending(c, redo=True) if qid == "2024r06_ip-007" for k in need} == {"cur"}


def test_run_writes_ai_categories(imported):
    c = imported
    bank.set_category(c, "2024r06_ip-002", "new", "ビジネス")
    with pytest.raises(UserError, match="設定になっていません"):
        categorize.run(c)
    c.classify_override = fake = Fake(lambda it: aiclassify.Result({"new": "セキュリティ・倫理", "cur": "テクノロジ"}, "技術要素",
                                                                   it.id != "2024r06_ip-004"))
    calls = []
    r = categorize.run(c, progress=lambda i, n: calls.append((i, n)))
    assert r["n"] == 13 and r["unsure"] == 1 and r["error"] == "" and calls[-1] == (13, 13)   # 問2 は回すものがない
    q2 = bank.get_question(c, "2024r06_ip-002")
    assert q2["categories"]["new"] == "ビジネス" and q2["methods"]["new"] == "manual"   # 手で直した分野はそのまま
    q4 = bank.get_question(c, "2024r06_ip-004")
    assert q4["methods"]["new"] == "ai" and q4["unsure"]["new"]
    q7 = bank.get_question(c, "2024r06_ip-007")
    assert q7["categories"]["new"] == "セキュリティ・倫理" and not q7["unsure"]["new"]
    assert q7["categories"]["cur"] == "ストラテジ" and q7["methods"]["cur"] == "rule"   # 解答例の分野は変えない
    assert bank.list_questions(c, status="unsure", scheme_key="new")["total"] >= 1
    assert "2024r06_ip-004" in [x["id"] for x in bank.list_questions(c, status="unsure", scheme_key="new")["items"]]
    with c.db.session() as s:
        log = s.query(AuditLog).filter(AuditLog.action == "question.classify").one()
        assert log.detail["n"] == 13 and log.detail["engine"] == "fake"
    assert categorize.pending(c) == []                                       # 済んだ問題は回さない
    assert categorize.run(c)["n"] == 0


def test_minor_only_when_consistent(imported):
    c = imported
    with c.db.session() as s:
        for q in s.query(Question).all():
            q.subcategory = ""
    c.classify_override = Fake(lambda it: aiclassify.Result({"new": "ビジネス", "cur": "ストラテジ"}, "技術要素", True))
    categorize.run(c)
    q = bank.get_question(c, "2024r06_ip-001")
    assert q["subcategory"] == ""                                            # 現行の分野と食い違う中分類は入れない
    assert all(qid != "2024r06_ip-001" for qid, *_ in categorize.pending(c))  # 繰り返し回さない
    c.classify_override = Fake(lambda it: aiclassify.Result({"new": "ビジネス", "cur": "ストラテジ"}, "経営戦略", True))
    categorize.run(c, redo=True)
    assert bank.get_question(c, "2024r06_ip-001")["subcategory"] == ""     # redo でも中分類は空のときだけ（ここは pending から外れている）


def test_failure_keeps_finished_chunks(imported, monkeypatch):
    c = imported
    monkeypatch.setattr(categorize, "CHUNK", 5)
    c.classify_override = Fake(fail_after=1)
    r = categorize.run(c)
    assert r["n"] == 5 and "つながりません" in r["error"]
    assert len(categorize.pending(c)) == 9


def test_reimport_keeps_ai_categories(imported, tmp_path):
    c = imported
    c.classify_override = Fake()
    categorize.run(c)
    (tmp_path / "again").mkdir()
    content.stage_files(c, files_for(tmp_path / "again", "2024r06_ip", F.make_questions(14)))
    content.import_staged(c, "2024r06_ip", confirm=True)
    q = bank.get_question(c, "2024r06_ip-007")
    assert q["methods"]["new"] == "ai" and q["categories"]["new"] == "セキュリティ・倫理"   # 規則の推定で戻さない
    assert q["methods"]["cur"] == "rule"


def test_redo_one_scheme_for_new_syllabus(tmp_path):
    """体系を見直したとき（F-603）: その体系を、手で直したもの以外すべて付け直す。"""
    c = seeded(tmp_path / "home")
    first = bank.list_questions(c, limit=1000)["items"]
    bank.set_category(c, first[0]["id"], "new", "テクノロジ")
    c.classify_override = fake = Fake(lambda it: aiclassify.Result({"new": "ビジネス", "cur": "テクノロジ"}, "", True))
    r = categorize.run(c, scheme_key="new", redo=True)
    with_text = [q for q in first if q["text"]]
    assert r["n"] == len(with_text) - 1 and len(fake.seen) == len(with_text) - 1
    q0 = bank.get_question(c, first[0]["id"])
    assert q0["categories"]["new"] == "テクノロジ"
    q1 = bank.get_question(c, first[1]["id"])
    assert q1["categories"]["new"] == "ビジネス" and q1["methods"]["new"] == "ai"
    assert q1["methods"]["cur"] == "rule"                                     # ほかの体系は変えない
    with pytest.raises(UserError):
        categorize.pending(c, scheme_key="nope")
    c.close()


def test_pack_categories_are_sure_and_new_is_estimated(tmp_path):
    c = seeded(tmp_path / "home")
    st = bank.stats(c)
    assert st["unsure"]["cur"] == 0                                           # まとまりに書かれた分野は確か
    todo = categorize.pending(c)
    assert todo and all(need == ["new"] for _, need, _ in todo)
    c.close()


def test_api_runs_in_background_and_after_import(imported, tmp_path):
    c = imported

    class Shell:
        native = False
    api = Api(c, Shell())
    assert api.bootstrap()["data"]["classify"] == {"mode": "off", "enabled": False, "pending": None}
    assert not api.classify_start({})["ok"]
    settings.update(c, {"classify_ai": "claude"})
    gate = threading.Event()

    class Slow(Fake):
        def classify(self, items, schemes):
            gate.wait(5)
            return super().classify(items, schemes)
    c.classify_override = Slow()
    r = api.classify_start({})["data"]
    assert r == {"started": True, "pending": 14}
    assert api.classify_start({})["data"]["running"]
    gate.set()
    for _ in range(100):
        if not api.classify_progress()["data"]["running"]:
            break
        time.sleep(0.05)
    assert api.classify_progress()["data"]["result"]["n"] == 14
    ev = [e for e in api.events(0)["data"] if e["kind"] == "classify"]
    assert ev and ev[0]["n"] == 14
    # PDF の取込の後は、その回だけ裏で付ける
    c.classify_override = Fake()
    content.stage_files(c, files_for(tmp_path, "2023r05_ip", F.make_questions(6, seed=5), title=TITLE.replace("令和6年度", "令和5年度")))
    r = api.content_import("2023r05_ip")["data"]
    assert r["imported"] and r["classify"] == {"started": True, "pending": 6}
    for _ in range(100):
        if not api.classify_progress()["data"]["running"]:
            break
        time.sleep(0.05)
    assert all(bank.get_question(c, f"2023r05_ip-{i:03d}")["methods"]["new"] == "ai" for i in range(1, 7))


def test_real_reader_needs_key(imported, monkeypatch):
    c = imported
    settings.update(c, {"classify_ai": "claude"})
    monkeypatch.setattr(secondary, "get_key", lambda: None)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = categorize.run(c)
    assert "設定されていません" in r["error"] and r["n"] == 0

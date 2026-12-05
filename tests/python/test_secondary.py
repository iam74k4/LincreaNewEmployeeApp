"""二次判定（examapp.secondary・services.second）のテスト。外部 AI には実際には送らず、差し替えた読取や偽のクライアントで確かめる。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

import fakescan
from examapp import secondary
from examapp.db import AuditLog, Reading
from examapp.desktop.api import Api
from examapp.recognize import CellRead
from examapp.services import results, scanning, second, sessions, settings
from test_app import seeded
from test_handwriting import cell


# ---------------------------------------------------------------------------
# 決め方
# ---------------------------------------------------------------------------

def test_decide_confirms_only_when_both_agree():
    o = secondary.decide(CellRead("3", 0.62, "digit"), "3")
    assert (o.value, o.agreed, o.second) == ("3", True, "3")
    o = secondary.decide(CellRead("3", 0.62, "digit"), "2")
    assert (o.value, o.agreed, o.second) == ("3", False, "2")          # 違えば一次の値のまま要確認
    o = secondary.decide(CellRead("複数", 0.9, "multiple"), "multiple")
    assert (o.value, o.kind, o.agreed) == ("複数", "multiple", True)
    o = secondary.decide(CellRead("", 0.5, "blank"), "blank")
    assert (o.value, o.agreed) == ("", True)                            # インクのある空欄も、二次が空欄と読めば確定
    o = secondary.decide(CellRead("3", 0.6, "digit"), None)
    assert (o.agreed, o.second) == (False, None)


def test_decide_with_unreadable_first():
    o = secondary.decide(CellRead("4", 0.3, "other"), "4")
    assert (o.value, o.kind, o.agreed) == ("4", "digit", True)         # 仮の値と同じ読み → 確定
    o = secondary.decide(CellRead("?", 0.2, "other"), "2")
    assert (o.value, o.kind, o.agreed) == ("2", "digit", False)        # 仮の値もなければ、二次の読みを仮の値に
    o = secondary.decide(CellRead("?", 0.2, "other"), "ウ")
    assert (o.value, o.kind) == ("ウ", "kana")


def test_needs_second():
    assert secondary.needs_second(CellRead("3", 0.5, "digit"))
    assert secondary.needs_second(CellRead("複数", 0.99, "multiple"))
    assert secondary.needs_second(CellRead("?", 0.99, "other"))
    assert not secondary.needs_second(CellRead("3", 0.95, "digit"))
    assert not secondary.needs_second(CellRead("", 0.99, "blank"))


# ---------------------------------------------------------------------------
# Claude への問い合わせ（偽のクライアント）
# ---------------------------------------------------------------------------

class FakeMessages:
    def __init__(self, answer, stop_reason="end_turn", error=None):
        self.answer, self.stop_reason, self.error, self.calls = answer, stop_reason, error, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        n = sum(1 for b in kw["messages"][0]["content"] if b["type"] == "image")
        labels = self.answer(len(self.calls), n)
        text = json.dumps({"cells": [{"id": i + 1, "label": lab} for i, lab in enumerate(labels)]})
        return SimpleNamespace(stop_reason=self.stop_reason, content=[SimpleNamespace(type="text", text=text)])


def fake_client(answer, **kw):
    m = FakeMessages(answer, **kw)
    return SimpleNamespace(beta=SimpleNamespace(messages=m)), m


def test_claude_request_shape_and_votes():
    client, m = fake_client(lambda call, n: ["3"] * n)
    r = secondary.ClaudeReader(client, votes=2)
    got = r.read_many([cell("3"), cell("3", 6.7)])
    assert got == ["3", "3"] and len(m.calls) == 2                      # 順番を変えて 2 回聞く
    kw = m.calls[0]
    assert kw["model"] == "claude-opus-5-5" and r.name == "claude:claude-opus-5-5"
    assert kw["fallbacks"] == "default" and kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["output_config"]["format"]["type"] == "json_schema" and kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"]["schema"]["properties"]["cells"]["items"]["properties"]["label"]["enum"] == list(secondary.CLASSES)
    blocks = kw["messages"][0]["content"]
    assert [b["type"] for b in blocks].count("image") == 2
    assert all(b["source"]["media_type"] == "image/png" for b in blocks if b["type"] == "image")
    texts = " ".join(b["text"] for b in blocks if b["type"] == "text")
    assert "欄 1" in texts and "欄 2" in texts                          # 送るのは欄の番号と画像だけ


def test_claude_votes_must_agree():
    # 1 回目は [3, 2]、2 回目（逆順）は [2→欄1?] …: 欄 1 だけ 2 回とも同じ答えになるようにする
    def answer(call, n):
        return ["3", "1"] if call == 1 else ["4", "3"]     # 2 回目は順番が逆: 欄 2 → "4"、欄 1 → "3"
    client, _ = fake_client(answer)
    assert secondary.ClaudeReader(client).read_many([cell("3"), cell("1")]) == ["3", None]


def test_claude_chunks_large_requests():
    client, m = fake_client(lambda call, n: ["2"] * n)
    got = secondary.ClaudeReader(client, votes=1, chunk=3).read_many([cell("2")] * 7)
    assert got == ["2"] * 7 and len(m.calls) == 3


def test_claude_refusal_or_bad_json_gives_no_answer():
    client, _ = fake_client(lambda call, n: ["3"] * n, stop_reason="refusal")
    assert secondary.ClaudeReader(client).read_many([cell("3")]) == [None]
    client, m = fake_client(lambda call, n: ["3"] * n)
    m.create = lambda **kw: SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")])
    assert secondary.ClaudeReader(client).read_many([cell("3")]) == [None]


def test_claude_errors_become_unavailable():
    import anthropic
    import httpx2
    req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    client, _ = fake_client(None, error=anthropic.APIConnectionError(request=req))
    with pytest.raises(secondary.SecondaryUnavailable, match="つながりません"):
        secondary.ClaudeReader(client).read_many([cell("3")])
    resp = httpx2.Response(401, request=req)
    client, _ = fake_client(None, error=anthropic.AuthenticationError("bad key", response=resp, body=None))
    with pytest.raises(secondary.SecondaryUnavailable, match="API キー"):
        secondary.ClaudeReader(client).read_many([cell("3")])


def test_claude_reader_needs_a_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(secondary, "get_key", lambda: None)
    with pytest.raises(secondary.SecondaryUnavailable, match="設定されていません"):
        secondary.claude_reader()
    monkeypatch.setattr(secondary, "get_key", lambda: "sk-ant-test")
    assert secondary.claude_reader("claude-sonnet-5-5").model == "claude-sonnet-5-5"


# ---------------------------------------------------------------------------
# 取込・読み直し
# ---------------------------------------------------------------------------

class Echo:
    """一次判定と同じ読みを返す二次判定（テスト用）。呼ばれた欄の数を数える。"""
    name = "echo"

    def __init__(self, label=None, fail=None):
        self.label, self.fail, self.seen = label, fail, 0

    def read_many(self, cells):
        if self.fail:
            raise secondary.SecondaryUnavailable(self.fail)
        self.seen += len(cells)
        return [self.label or "multiple" for _ in cells]


@pytest.fixture
def session(tmp_path):
    c = seeded(tmp_path / "home")
    info = sessions.create(c, {"n": 20, "scheme": "cur", "date": "2027-01-14", "seed": 3})
    fakescan.make_scan(c, info["id"], tmp_path / "scan.pdf", duplicate=False, blank=False)
    yield c, info["id"], tmp_path / "scan.pdf"
    c.close()


def _checks(c, sid):
    return sum(p["check"] for p in results.session_results(c, sid, "cur")["people"])


def test_ingest_without_secondary_leaves_checks(session):
    c, sid, pdf = session
    r = scanning.ingest(c, pdf)
    assert r["secondary"] == {"sent": 0, "agreed": 0, "error": ""}
    assert _checks(c, sid) >= r["ok"]                              # 問5 の複数記入は全員要確認


def test_ingest_with_secondary_confirms_agreeing_cells(session):
    c, sid, pdf = session
    c.second_override = echo = Echo("multiple")
    r = scanning.ingest(c, pdf)
    assert r["secondary"]["sent"] == echo.seen >= r["ok"] and r["secondary"]["agreed"] >= r["ok"]
    assert _checks(c, sid) == r["secondary"]["sent"] - r["secondary"]["agreed"]
    sheet_id = results.session_results(c, sid, "cur")["people"][0]["sheet_id"]
    a5 = next(a for a in results.sheet_detail(c, sheet_id, "cur")["answers"] if a["q"] == 5)
    assert (a5["value"], a5["stage"], a5["agreed"], a5["check"]) == ("複数", 2, True, False)
    with c.db.session() as s:
        log = s.query(AuditLog).filter(AuditLog.action == "scan.secondary").one()
        assert log.detail["sent"] == r["secondary"]["sent"] and "image" not in json.dumps(log.detail)


def test_disagreeing_second_keeps_check_and_shows_both(session):
    c, sid, pdf = session
    c.second_override = Echo("4")
    r = scanning.ingest(c, pdf)
    assert r["secondary"]["agreed"] == 0
    sheet_id = results.session_results(c, sid, "cur")["people"][0]["sheet_id"]
    a5 = next(a for a in results.sheet_detail(c, sheet_id, "cur")["answers"] if a["q"] == 5)
    assert (a5["value"], a5["second"], a5["first"], a5["check"]) == ("複数", "4", "複数", True)
    results.correct(c, sheet_id, 5, "")                              # 担当者が直せば要確認は外れる
    a5 = next(a for a in results.sheet_detail(c, sheet_id, "cur")["answers"] if a["q"] == 5)
    assert not a5["check"] and a5["value"] == ""


def test_secondary_failure_does_not_stop_ingest(session):
    c, sid, pdf = session
    c.second_override = Echo(fail="外部 AI につながりません")
    r = scanning.ingest(c, pdf)
    assert r["status"] == "done" and r["ok"] > 0
    assert r["secondary"]["error"] == "外部 AI につながりません" and r["secondary"]["sent"] == 0
    with c.db.session() as s:
        assert s.query(Reading).filter(Reading.stage == 2).count() == 0


def test_recheck_session_later(session):
    c, sid, pdf = session
    scanning.ingest(c, pdf)
    before = _checks(c, sid)
    with pytest.raises(Exception, match="設定になっていません"):
        second.recheck_session(c, sid)
    c.second_override = Echo("multiple")
    r = second.recheck_session(c, sid)                               # 保存した答案の画像（150dpi）から切り抜く
    assert r["sent"] == before and r["agreed"] >= 1
    assert _checks(c, sid) == before - r["agreed"]
    again = second.recheck_session(c, sid)                           # 二次判定を済ませた欄は送り直さない
    assert again["sent"] == 0


def test_settings_and_api(session, monkeypatch):
    c, sid, _ = session
    assert settings.get(c, "secondary") == "off" and settings.get(c, "secondary_model") == "claude-opus-5-5"
    stored = {}
    monkeypatch.setattr(secondary, "set_key", lambda k: stored.__setitem__("k", k))
    monkeypatch.setattr(secondary, "get_key", lambda: stored.get("k"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    class Shell:
        native = False
    api = Api(c, Shell())
    assert api.bootstrap()["data"]["secondary"] == {"mode": "off", "model": "claude-opus-5-5", "has_key": False, "enabled": False}
    assert api.secondary_set_key(" sk-ant-x ")["data"]["has_key"] and stored["k"] == "sk-ant-x"
    assert not api.recheck(sid)["ok"]                                  # 使う設定でなければ断る
    api.update_settings({"secondary": "claude"})
    c.second_override = Echo("3")
    t = api.secondary_test()
    assert t["ok"] and t["data"]["engine"] == "echo"
    c.second_override = Echo("2")
    assert "読めませんでした" in api.secondary_test()["error"]


def test_upgrade_adds_second_columns(tmp_path):
    from alembic import command

    from examapp.db.session import Database, _alembic_config
    from examapp.services import open_context
    home = tmp_path / "h"
    home.mkdir()
    db = Database(home / "data.sqlite3")
    with db.engine.begin() as conn:
        cfg = _alembic_config(db.url)
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0002")
    db.dispose()
    c = open_context(home)
    with c.db.engine.connect() as conn:
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(reading)")}
    assert {"stage", "agreed", "second"} <= cols
    c.close()


def test_png_keeps_cell_visible():
    import base64

    import cv2
    data = base64.standard_b64decode(secondary._png(cell("3", 6.7)))
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    assert img.shape == (112, 112) and img.min() < 100 and img.max() > 200

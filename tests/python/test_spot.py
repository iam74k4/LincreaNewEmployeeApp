"""抜き取り確認（services.spot・要件 F-314）のテスト。"""

from __future__ import annotations

import csv
import random

import pytest

import fakescan
from examapp.db import AuditLog, Correction, SpotCheck
from examapp.desktop.api import Api
from examapp.services import results, scanning, sessions, settings, spot
from examapp.services.context import UserError
from test_app import seeded


@pytest.fixture
def scanned(tmp_path):
    c = seeded(tmp_path / "home")
    sid = sessions.create(c, {"n": 20, "scheme": "cur", "date": "2027-01-14", "seed": 3})["id"]
    fakescan.make_scan(c, sid, tmp_path / "scan.pdf", duplicate=False, blank=False)
    scanning.ingest(c, tmp_path / "scan.pdf")
    yield c, sid
    c.close()


def _auto_cells(c, sid):
    n = 0
    for p in results.session_results(c, sid, "cur")["people"]:
        n += sum(not a["check"] and not a["corrected"] and a["kind"] != "unread"
                 for a in results.sheet_detail(c, p["sheet_id"], "cur")["answers"])
    return n


def test_upper95():
    assert spot.upper95(0, 0) is None
    assert spot.upper95(0, 40) == pytest.approx(1 - 0.05 ** (1 / 40), abs=1e-6)   # 0 件なら 1-0.05^(1/n)（約 3/n）
    assert spot.upper95(1, 100) == pytest.approx(0.0466, abs=5e-4)
    assert spot.upper95(5, 5) == 1.0
    assert spot.upper95(2, 1000) > 0.002


def test_start_samples_only_auto_confirmed_cells(scanned):
    c, sid = scanned
    population = _auto_cells(c, sid)
    d = spot.start(c, sid, rng=random.Random(1))
    assert d["round"] == 1 and len(d["items"]) == 40 and d["remaining"] == population - 40
    assert all(x["image"].startswith("data:image/png;base64,") for x in d["items"])
    assert all(x["truth"] is None for x in d["items"])
    sheets = {p["sheet_id"]: {a["q"]: a for a in results.sheet_detail(c, p["sheet_id"], "cur")["answers"]}
              for p in results.session_results(c, sid, "cur")["people"]}
    for x in d["items"]:
        a = sheets[x["sheet_id"]][x["q"]]
        assert not a["check"] and x["read"] == a["value"]                   # 要確認の欄は選ばない
    again = spot.start(c, sid)                                              # 確かめ終わるまでは選び直さない
    assert again["round"] == 1 and [x["id"] for x in again["items"]] == [x["id"] for x in d["items"]]
    with c.db.session() as s:
        log = s.query(AuditLog).filter(AuditLog.action == "spot.start").one()
        assert log.detail == {"round": 1, "n": 40, "population": population}


def test_mark_ok_and_misread(scanned):
    c, sid = scanned
    d = spot.start(c, sid, size=5, rng=random.Random(2))
    a, b = d["items"][0], d["items"][1]
    r = spot.mark(c, a["id"], a["read"])
    assert r["ok"] and r["stats"]["n"] == 1 and r["stats"]["errors"] == 0
    with c.db.session() as s:
        assert s.query(Correction).count() == 0                           # 合っていれば答案は変えない
    wrong = next(v for v in ("1", "2", "3", "4") if v != b["read"])
    r = spot.mark(c, b["id"], wrong)
    assert not r["ok"] and r["stats"]["errors"] == 1 and r["overall"]["n"] == 2
    ans = {x["q"]: x for x in results.sheet_detail(c, b["sheet_id"], "cur")["answers"]}[b["q"]]
    assert ans["value"] == wrong and ans["corrected"]                      # 誤読はその場で答案を直す
    assert r["stats"]["favorable"] + r["stats"]["unfavorable"] <= 1
    r = spot.mark(c, b["id"], b["read"])                                   # 付け間違いを戻すと、答案も戻る
    assert r["ok"] and r["stats"]["errors"] == 0
    ans = {x["q"]: x for x in results.sheet_detail(c, b["sheet_id"], "cur")["answers"]}[b["q"]]
    assert ans["value"] == b["read"]
    with pytest.raises(UserError):
        spot.mark(c, a["id"], "5")


def test_direction_of_misread(scanned):
    """×→○（誤答が正解として採点されていた）と ○→× を数え分ける。"""
    c, sid = scanned
    d = spot.start(c, sid, size=40, rng=random.Random(3))
    with c.db.session() as s:
        from examapp.db import TestSession
        ts = s.get(TestSession, sid)
        answer = {sq.no: sq.question.answer for sq in ts.questions}
    right = next(x for x in d["items"] if x["read"] == answer[x["q"]])     # 正解として採点された欄
    wrong_digit = next(v for v in "1234" if v not in answer[right["q"]].split(","))
    st = spot.mark(c, right["id"], wrong_digit)["stats"]
    assert (st["favorable"], st["unfavorable"]) == (1, 0)
    other = next(x for x in d["items"] if x["read"] != answer[x["q"]] and x["id"] != right["id"] and answer[x["q"]] != "ALL")
    st = spot.mark(c, other["id"], answer[other["q"]].split(",")[0])["stats"]
    assert (st["favorable"], st["unfavorable"], st["errors"]) == (1, 1, 2)
    assert st["alert"]


def test_rounds_until_everything_is_checked(scanned):
    c, sid = scanned
    total = _auto_cells(c, sid)
    seen = set()
    rnd = 0
    while True:
        try:
            d = spot.start(c, sid, size=80, rng=random.Random(rnd))
        except UserError as e:
            assert "抜き取る欄がありません" in str(e)
            break
        rnd += 1
        assert d["round"] == rnd
        for x in d["items"]:
            assert (x["sheet_id"], x["q"]) not in seen                      # 同じ欄を 2 回選ばない
            seen.add((x["sheet_id"], x["q"]))
            spot.mark(c, x["id"], x["read"])
    assert len(seen) == total and spot.stats(c, sid)["n"] == total and spot.view(c, sid)["remaining"] == 0


def test_size_setting_and_no_answers(tmp_path):
    c = seeded(tmp_path / "home")
    sid = sessions.create(c, {"n": 20, "scheme": "cur", "date": "2027-01-14", "seed": 3})["id"]
    with pytest.raises(UserError, match="抜き取る欄がありません"):
        spot.start(c, sid)
    assert spot.view(c, sid)["round"] == 0
    settings.update(c, {"spot_size": 7})
    fakescan.make_scan(c, sid, tmp_path / "scan.pdf", duplicate=False, blank=False)
    scanning.ingest(c, tmp_path / "scan.pdf")
    assert len(spot.start(c, sid)["items"]) == 7
    c.close()


def test_export_for_training(scanned):
    c, sid = scanned
    d = spot.start(c, sid, size=6, rng=random.Random(4))
    with pytest.raises(UserError):
        spot.export(c)
    for x in d["items"]:
        spot.mark(c, x["id"], x["read"])
    folder = c.paths.abs(spot.export(c))
    rows = list(csv.DictReader(open(folder / "labels.csv", encoding="utf-8-sig")))
    assert len(rows) == 6 and all((folder / r["file"]).exists() for r in rows)
    assert {r["label"] for r in rows} <= {"", "1", "2", "3", "4", "複数", "ア", "イ", "ウ", "エ"}
    text = (folder / "labels.csv").read_text(encoding="utf-8-sig")
    assert "TR-" not in text and "見本" not in text                       # 受講者 ID・氏名は書かない
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from handwriting.dataset import real                                    # 学習の道具でそのまま読める
    assert len(real(folder)) == 6


def test_api_and_bootstrap(scanned):
    c, sid = scanned

    class Shell:
        native = False
        opened = None

        def open_document(self, path):
            Shell.opened = path
            return {"opened": str(path)}
    api = Api(c, Shell())
    assert api.bootstrap()["data"]["spot"]["n"] == 0
    d = api.spot_start(sid)["data"]
    x = d["items"][0]
    r = api.spot_mark(x["id"], x["read"])["data"]
    assert r["ok"] and r["overall"]["n"] == 1
    assert api.bootstrap()["data"]["spot"]["n"] == 1
    assert not api.spot_mark(x["id"], "?")["ok"]
    assert api.spot(sid)["data"]["items"][0]["truth"] == x["read"]
    assert api.spot_export()["ok"] and Shell.opened.name.startswith("spot-")
    with c.db.session() as s:
        assert s.query(SpotCheck).filter(SpotCheck.truth.is_not(None)).count() == 1


def test_migrations_match_models(tmp_path):
    """移行（migrations）を最後まで当てた DB が、models.py の定義と同じ形になっている。"""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from examapp.db.models import Base
    from examapp.services import open_context
    c = open_context(tmp_path / "h")
    with c.db.engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    c.close()
    assert diff == []

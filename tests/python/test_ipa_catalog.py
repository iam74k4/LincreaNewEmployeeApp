"""tools/ipa_catalog.py のテスト（通信なし）。"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import ipa_catalog as C  # noqa: E402

BASE = "https://www.ipa.go.jp/shiken/mondai-kaiotu/sg_fe/koukai/"

PAGE = """
<html><body>
<a href="https://www3.jitec.ipa.go.jp/JitesCbt/html/openinfo/pdf/questions/2026r08_ip_qs.pdf">問題冊子</a>
<a href="https://www3.jitec.ipa.go.jp/JitesCbt/html/openinfo/pdf/questions/2026r08_ip_ans.pdf">解答例</a>
<a href="https://www3.jitec.ipa.go.jp/JitesCbt/html/openinfo/pdf/questions/2025r07_ip_qs.pdf">問題冊子</a>
<a href="https://www3.jitec.ipa.go.jp/JitesCbt/html/openinfo/pdf/questions/2025r07_ip_ans.pdf">解答例</a>
<a href="rcu1hd0000012qj6-att/2026r08_fe_kamoku_a_qs.pdf">科目A 問題冊子</a>
<a href="rcu1hd0000012qj6-att/2026r08_fe_kamoku_a_ans.pdf">科目A 解答例</a>
<a href="rcu1hd0000012qj6-att/2026r08_fe_kamoku_b_qs.pdf">科目B（対象外）</a>
<a href="/shiken/mondai-kaiotu/2019h31h_fe_am_qs.pdf">平成31年春 午前</a>
<a href="/shiken/mondai-kaiotu/2019h31h_fe_am_ans.pdf">平成31年春 午前 解答</a>
<a href="/shiken/mondai-kaiotu/2019h31h_fe_pm_qs.pdf">午後（対象外）</a>
<a href="/shiken/mondai-kaiotu/2019r01a_fe_am_qs.pdf">令和元年秋 午前（解答なし）</a>
<a href="/shiken/mondai-kaiotu/2024r06h_st_am2_ans.pdf">IT ストラテジスト（対象外）</a>
<a href="fe_kamoku_a_set_sample_qs.pdf">サンプル（年度なし）</a>
<a href="2025r06_ip_qs.pdf">元号と西暦が合わない</a>
<a href="2026r08_ip_qs.pdf">重複リンク</a>
<a href="/index.html">ほかのページ</a>
</body></html>
"""


@pytest.mark.parametrize(
    "name, key, kind",
    [
        ("2025r07_ip_ans.pdf", "2025r07_ip", "ans"),
        ("2026r08_fe_kamoku_a_qs.pdf", "2026r08_fe_kamoku_a", "qs"),
        ("2019h31h_fe_am_qs.pdf", "2019h31h_fe_am", "qs"),
        ("2019r01a_fe_am_ans.pdf", "2019r01a_fe_am", "ans"),
        ("2024r06h_st_am2_ans.pdf", "2024r06h_st_am2", "ans"),
        ("2026R08_IP_QS.PDF", "2026r08_ip", "qs"),
    ],
)
def test_parse_name(name, key, kind):
    ref = C.parse_name(BASE + name)
    assert ref is not None and ref.key == key and ref.kind == kind


@pytest.mark.parametrize("name", ["fe_kamoku_a_set_sample_qs.pdf", "2025r06_ip_qs.pdf", "2025r07_ip.pdf", "index.html", "2019h31_fe_am_qs.doc"])
def test_parse_name_rejects(name):
    assert C.parse_name(BASE + name) is None


@pytest.mark.parametrize(
    "name, text",
    [
        ("2025r07_ip_qs.pdf", "令和7年度 ITパスポート試験 公開問題"),
        ("2026r08_fe_kamoku_a_qs.pdf", "令和8年度 基本情報技術者試験 科目A 公開問題"),
        ("2019h31h_fe_am_qs.pdf", "平成31年度 春期 基本情報技術者試験 午前"),
        ("2019r01a_fe_am_qs.pdf", "令和元年度 秋期 基本情報技術者試験 午前"),
    ],
)
def test_label(name, text):
    assert C.label(C.parse_name(BASE + name)) == text


def test_source_text_matches_ipa_format():
    assert C.source_text("平成31年度 春期 基本情報技術者試験 午前", 1) == "出典：平成31年度 春期 基本情報技術者試験 午前 問1"


def test_discover_groups_targets_newest_first():
    found = C.discover(PAGE, BASE)
    assert [s.key for s in found] == ["2026r08_ip", "2026r08_fe_kamoku_a", "2025r07_ip", "2019r01a_fe_am", "2019h31h_fe_am"]
    ip = found[0]
    assert ip.complete and ip.qs.endswith("2026r08_ip_qs.pdf") and ip.ans.endswith("2026r08_ip_ans.pdf")
    fe = found[1]
    assert fe.qs == BASE + "rcu1hd0000012qj6-att/2026r08_fe_kamoku_a_qs.pdf"  # 相対リンクを絶対 URL に
    assert found[-1].qs == "https://www.ipa.go.jp/shiken/mondai-kaiotu/2019h31h_fe_am_qs.pdf"


def test_discover_keeps_first_link_on_duplicates():
    ip = C.discover(PAGE, BASE)[0]
    assert ip.qs.startswith("https://www3.jitec.ipa.go.jp/")


def test_discover_flags_missing_answers():
    s = next(x for x in C.discover(PAGE, BASE) if x.key == "2019r01a_fe_am")
    assert not s.complete and s.notes == ["解答例の PDF がない"]


def test_discover_excludes_out_of_scope():
    keys = {s.key for s in C.discover(PAGE, BASE)}
    assert not any(k.endswith(("_pm", "_kamoku_b", "_st_am2")) for k in keys)


def test_new_sets_skips_imported():
    found = C.discover(PAGE, BASE)
    assert [s.key for s in C.new_sets(found, {"2025r07_ip", "2019h31h_fe_am"})] == ["2026r08_ip", "2026r08_fe_kamoku_a", "2019r01a_fe_am"]


def test_discover_empty_page():
    assert C.discover("<html></html>", BASE) == []


INDEX = """
<a href="2019h31.html">2019年度</a><a href="/shiken/mondai-kaiotu/2023r05.html#ip">2023年度</a>
<a href="2023r05.html">重複</a><a href="sg_fe/koukai/index.html">公開問題</a><a href="faq.html">FAQ</a>
"""


def test_year_pages():
    base = "https://www.ipa.go.jp/shiken/mondai-kaiotu/index.html"
    assert C.year_pages(INDEX, base) == [
        "https://www.ipa.go.jp/shiken/mondai-kaiotu/2019h31.html",
        "https://www.ipa.go.jp/shiken/mondai-kaiotu/2023r05.html",
    ]


def test_check_sources_follows_year_pages_and_merges():
    idx = "https://www.ipa.go.jp/shiken/mondai-kaiotu/index.html"
    pages = {
        idx: '<a href="2019h31.html">2019</a><a href="2019h31h_fe_am_qs.pdf">冊子だけ一覧にある</a>',
        "https://www.ipa.go.jp/shiken/mondai-kaiotu/2019h31.html": '<a href="2019h31h_fe_am_ans.pdf">解答</a>',
        BASE: PAGE,
    }
    sources = [{"name": "過去問題", "page": idx, "follow_year_pages": True}, {"name": "公開問題", "page": BASE}]
    out = C.check_sources(sources, {"2026r08_ip"}, get=pages.__getitem__)
    keys = [s.key for s in out]
    assert "2026r08_ip" not in keys
    fe = next(s for s in out if s.key == "2019h31h_fe_am")
    assert fe.complete and fe.notes == []  # 一覧ページの冊子と年度ページの解答を 1 つの回にまとめる


def test_check_sources_reports_unreachable_page_and_continues():
    def get(url):
        if url == "https://example.invalid/":
            raise OSError("timeout")
        return PAGE
    out = C.check_sources([{"name": "壊れたページ", "page": "https://example.invalid/"}, {"name": "公開問題", "page": BASE}], set(), get=get)
    bad = [s for s in out if s.key.startswith("!")]
    assert len(bad) == 1 and bad[0].notes[0].startswith("取得できない")
    assert any(s.key == "2026r08_ip" for s in out)

"""IPA の過去問ページから、問題冊子と解答例の PDF を見つけて「回」ごとにまとめる。

年に 1 回の更新で、まだ取り込んでいない回だけを見つけるための部品。
ページの取得（fetch）と、ページの解析（discover）を分けてあり、解析は通信なしでテストできる。

使い方（アプリの「過去問を更新」と同じ処理を手で試す）:
    python3 -m examapp.contentimport.catalog page.html --base https://www.ipa.go.jp/shiken/mondai-kaiotu/sg_fe/koukai/
    python3 -m examapp.contentimport.catalog --url https://www.ipa.go.jp/... --imported imported.json
    python3 -m examapp.contentimport.catalog --sources src/examapp/data/ipa_sources.json --imported imported.json

ファイル名の形（IPA の公開ファイルで確認したもの。例）:
    2025r07_ip_ans.pdf              令和7年度 IT パスポート 公開問題の解答例
    2026r08_fe_kamoku_a_qs.pdf      令和8年度 基本情報 科目A 公開問題の問題冊子
    2024r06h_st_am2_ans.pdf         令和6年度 春期 IT ストラテジスト 午前II の解答例（対象外の試験）
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

# 年度（西暦）＋元号＋元号の年＋期（h=春期, a=秋期, なし）＋試験＋区分＋種類
NAME_RE = re.compile(
    r"^(?P<year>\d{4})(?P<era>[rh])(?P<ey>\d{2})(?P<season>[ha])?"
    r"_(?P<exam>[a-z]+)(?:_(?P<part>[a-z0-9_]+?))?_(?P<kind>qs|ans)\.pdf$"
)
ERA = {"r": ("令和", 2018), "h": ("平成", 1988)}
SEASON = {"h": "春期", "a": "秋期"}
EXAM = {"ip": "ITパスポート試験", "fe": "基本情報技術者試験"}
PART = {None: "", "kamoku_a": "科目A", "am": "午前"}
# このアプリで使うもの: IP（区分なし）と FE の科目A・旧制度の午前。午後・科目B は対象外
TARGET = {("ip", None), ("fe", "kamoku_a"), ("fe", "am")}


@dataclass(frozen=True)
class PdfRef:
    year: int
    era: str
    era_year: int
    season: str | None
    exam: str
    part: str | None
    kind: str  # "qs"（問題冊子）か "ans"（解答例）
    url: str

    @property
    def key(self) -> str:
        """同じ回の問題冊子と解答例で共通になる識別子。例: 2025r07_ip、2019h31h_fe_am"""
        s = f"{self.year}{self.era}{self.era_year:02d}{self.season or ''}_{self.exam}"
        return s + (f"_{self.part}" if self.part else "")


@dataclass
class ExamSet:
    key: str
    label: str
    qs: str | None = None
    ans: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return bool(self.qs and self.ans)


def parse_name(url: str) -> PdfRef | None:
    """URL のファイル名を読み取る。形が合わない、元号と西暦が食い違う場合は None。"""
    name = Path(urlparse(url).path).name.lower()
    m = NAME_RE.match(name)
    if not m:
        return None
    era, ey, year = m["era"], int(m["ey"]), int(m["year"])
    if ERA[era][1] + ey != year:
        return None
    return PdfRef(year, era, ey, m["season"], m["exam"], m["part"], m["kind"], url)


APP_EXAM = {"ip": "IP", "fe": "FE"}


def ref_for_file(name: str) -> PdfRef | None:
    """手元の PDF のファイル名（IPA の公開ファイル名のまま）から回を読み取る。対象外の試験は None。"""
    ref = parse_name(name)
    return ref if ref and (ref.exam, ref.part) in TARGET else None


def is_public_cbt(ref: PdfRef) -> bool:
    """CBT 方式の公開問題か（期がない形）。"""
    return ref.season is None


def label(ref: PdfRef) -> str:
    """回の名前。例: 令和7年度 ITパスポート試験 公開問題 / 平成31年度 春期 基本情報技術者試験 午前"""
    era_name = ERA[ref.era][0]
    year = f"{era_name}{'元' if ref.era_year == 1 else ref.era_year}年度"
    parts = [year]
    if ref.season:
        parts.append(SEASON[ref.season])
    parts.append(EXAM.get(ref.exam, ref.exam))
    if PART.get(ref.part):
        parts.append(PART[ref.part])
    if is_public_cbt(ref):
        parts.append("公開問題")
    return " ".join(parts)


def source_text(set_label: str, no: int) -> str:
    """問題冊子の各問に印字する出典。IPA の求める形（年度・期・試験区分・時間区分・問番号）。"""
    return f"出典：{set_label} 問{no}"


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href)


def discover(html: str, base_url: str) -> list[ExamSet]:
    """ページの中の PDF へのリンクから、対象の試験の回を集める（新しい順）。"""
    p = _Links()
    p.feed(html)
    sets: dict[str, ExamSet] = {}
    for href in p.hrefs:
        ref = parse_name(urljoin(base_url, href))
        if not ref or (ref.exam, ref.part) not in TARGET:
            continue
        s = sets.setdefault(ref.key, ExamSet(ref.key, label(ref)))
        setattr(s, ref.kind, getattr(s, ref.kind) or ref.url)
    for s in sets.values():
        if not s.qs:
            s.notes.append("問題冊子の PDF がない")
        if not s.ans:
            s.notes.append("解答例の PDF がない")
    return sorted(sets.values(), key=lambda s: s.key, reverse=True)


YEAR_PAGE_RE = re.compile(r"/\d{4}[rh]\d{2}\.html$")


def year_pages(html: str, base_url: str) -> list[str]:
    """一覧ページから、年度ごとのページ（例: 2019h31.html、2024r06.html）への URL を集める。"""
    p = _Links()
    p.feed(html)
    out: list[str] = []
    for href in p.hrefs:
        u = urljoin(base_url, href).split("#")[0]
        if YEAR_PAGE_RE.search(urlparse(u).path) and u not in out:
            out.append(u)
    return out


def check_sources(sources: list[dict], imported: set[str], get=None) -> list[ExamSet]:
    """取り込み元の一覧（src/examapp/data/ipa_sources.json の形）を順に見て、まだ取り込んでいない回を返す。

    get はページを取得する関数（テストでは差し替える）。1 つのページの失敗で全体を止めない。
    """
    get = get or fetch
    found: dict[str, ExamSet] = {}
    for src in sources:
        try:
            html = get(src["page"])
            pages = [(src["page"], html)]
            if src.get("follow_year_pages"):
                pages += [(u, get(u)) for u in year_pages(html, src["page"])]
        except Exception as e:  # noqa: BLE001  通信の失敗は回の一覧に残して先へ進む
            found[f"!{src['page']}"] = ExamSet(f"!{src['page']}", src.get("name", src["page"]), notes=[f"取得できない: {e}"])
            continue
        for url, h in pages:
            for s in discover(h, url):
                cur = found.setdefault(s.key, s)
                cur.qs, cur.ans = cur.qs or s.qs, cur.ans or s.ans
    for s in found.values():
        if not s.key.startswith("!"):
            s.notes = [n for n in s.notes if not ((n.startswith("問題冊子") and s.qs) or (n.startswith("解答例") and s.ans))]
    return sorted(new_sets(list(found.values()), imported), key=lambda s: s.key, reverse=True)


def new_sets(found: list[ExamSet], imported: set[str]) -> list[ExamSet]:
    """まだ取り込んでいない回だけを返す。"""
    return [s for s in found if s.key not in imported]


def fetch(url: str, timeout: float = 30) -> str:
    """ページを取得する。アクセスは更新の確認のときだけ（年に数回）にとどめる。"""
    req = urllib.request.Request(url, headers={"User-Agent": "past-exam-trainer/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def download(url: str, dest: Path, timeout: float = 60) -> Path:
    """PDF をダウンロードする。PDF でないもの（エラーページなど）は保存しない。"""
    req = urllib.request.Request(url, headers={"User-Agent": "past-exam-trainer/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    if not data.startswith(b"%PDF"):
        raise ValueError(f"PDF ではありません: {url}")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description="IPA の過去問ページから、まだ取り込んでいない回を探す")
    ap.add_argument("html", nargs="?", help="保存したページの HTML（--url の代わり）")
    ap.add_argument("--url", help="IPA のページの URL（取得する）")
    ap.add_argument("--base", help="HTML ファイルを使う場合の、ページの URL")
    ap.add_argument("--imported", help="取り込み済みの回の key の一覧（JSON 配列）")
    ap.add_argument("--sources", help="取り込み元の一覧（src/examapp/data/ipa_sources.json）。指定するとすべてのページを確認する")
    a = ap.parse_args()
    done = set(json.loads(Path(a.imported).read_text(encoding="utf-8"))) if a.imported else set()
    if a.sources:
        for s in check_sources(json.loads(Path(a.sources).read_text(encoding="utf-8"))["sources"], done):
            print(f"{s.key}\t{s.label}\t{'取り込める' if s.complete else '▲ ' + '・'.join(s.notes)}")
        return 0
    if a.url:
        html, base = fetch(a.url), a.url
    elif a.html:
        html, base = Path(a.html).read_text(encoding="utf-8"), a.base or ""
    else:
        ap.error("html・--url・--sources のどれかを指定してください")
    for s in new_sets(discover(html, base), done):
        state = "取り込める" if s.complete else "▲ " + "・".join(s.notes)
        print(f"{s.key}\t{s.label}\t{state}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

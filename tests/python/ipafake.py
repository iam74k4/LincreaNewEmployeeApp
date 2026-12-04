"""テスト用に、IPA の問題冊子・解答例に似た PDF を作る（本物の PDF はテストに入れない）。

IPA の冊子の特徴をまねる: 表紙と注意事項（「問1〜問N」の記述を含む）、ページ番号と柱、
行頭の「問N」と字下げした本文、ア〜エの選択肢（縦並び・横並び・表）、図、ページをまたぐ問題、
中問（「次の文章を読んで，問9〜11 に答えよ」）、最後のメモ用紙、2 段組み、印刷・抽出の制限（暗号化）。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

import pypdf
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from examapp.fonts import register

W, H = A4
KANA = "アイウエ"
WORDS = ["企業", "システム", "データ", "ネットワーク", "利益", "プロジェクト", "顧客", "情報", "処理", "管理", "装置", "方式", "計画", "記録",
         "通信", "費用", "品質", "工程", "資産", "要件", "評価", "設計", "運用", "契約", "暗号", "認証", "命令", "演算", "記憶", "検索"]


@dataclass
class FakeQ:
    no: int
    text: str
    choices: list[str]
    style: str = "list"         # list（縦）・grid（2×2）・table（表）
    figure: bool = False
    long: int = 0               # 本文を何行ふやすか（ページをまたがせる）


@dataclass
class FakeBooklet:
    title: str
    questions: list[FakeQ]
    intro: tuple[int, int] | None = None      # 中問が受け持つ問題の範囲
    intro_text: str = "A 社は、社内の業務を見直すために、新しいシステムの導入を計画している。導入にあたっては、費用と効果を比較する。"
    columns: int = 1
    encrypt: bool = False
    memo_page: bool = True
    extra: dict = field(default_factory=dict)


def sentence(rng: random.Random, n: int) -> str:
    return "".join(rng.choice(WORDS) + rng.choice(["の", "を", "に", "と", "は"]) for _ in range(n)).rstrip("のをにとは") + "。"


def make_questions(n: int, seed: int = 1, figure_every: int = 4, long_at: tuple[int, ...] = (6,)) -> list[FakeQ]:
    rng = random.Random(seed)
    out = []
    for i in range(1, n + 1):
        text = f"{sentence(rng, 9)}{sentence(rng, 6)}次のうち、最も適切なものはどれか。"
        choices = [sentence(rng, 3) for _ in range(4)]
        style = ["list", "grid", "table", "list"][i % 4]
        out.append(FakeQ(i, text, choices, style, figure=(i % figure_every == 0), long=12 if i in long_at else 0))
    return out


def _wrap(text: str, width: int) -> list[str]:
    return [text[i:i + width] for i in range(0, len(text), width)] or [""]


class _Writer:
    def __init__(self, c: canvas.Canvas, b: FakeBooklet):
        self.c, self.b = c, b
        self.mono, self.prop = register()
        self.page = 1
        self.col = 0
        if b.columns == 1:
            self.cols = [(22 * mm, 188 * mm)]
        else:
            self.cols = [(15 * mm, 100 * mm), (110 * mm, 195 * mm)]
        self.top, self.bottom = 272 * mm, 22 * mm
        self.y = self.top

    @property
    def x0(self):
        return self.cols[self.col][0]

    @property
    def chars(self):  # 1 行の文字数
        return int((self.cols[self.col][1] - self.x0 - 12 * mm) / (10.5 * 0.98))

    def furniture(self):
        c = self.c
        c.setFont(self.prop, 8)
        c.drawString(20 * mm, 287 * mm, self.b.title)         # 柱（どのページにもある）
        c.setFont(self.prop, 10)
        c.drawCentredString(W / 2, 10 * mm, f"－ {self.page} －")  # ページ番号
        if self.b.columns == 2:
            c.setLineWidth(0.3)
            c.line(W / 2 + 2, self.bottom, W / 2 + 2, self.top)  # 段の区切り線

    def new_page(self):
        self.c.showPage()
        self.page += 1
        self.col = 0
        self.y = self.top
        self.furniture()

    def need(self, h):
        if self.y - h < self.bottom:
            if self.col + 1 < len(self.cols):
                self.col += 1
                self.y = self.top
            else:
                self.new_page()

    def line(self, text, x_off=12 * mm, size=10.5, font=None):
        self.need(size * 1.7)
        self.c.setFont(font or self.prop, size)
        self.c.drawString(self.x0 + x_off, self.y - size, text)
        self.y -= size * 1.7

    def question(self, q: FakeQ):
        c = self.c
        body = _wrap(q.text + ("この問題の条件を詳しく述べる。" * q.long), self.chars)
        self.need(10.5 * 1.7 * min(3, len(body)))
        c.setFont(self.mono, 10.5)
        c.drawString(self.x0, self.y - 10.5, f"問{q.no}")   # 行頭の問番号（本文と同じ行）
        for i, ln in enumerate(body):
            if i == 0:
                c.setFont(self.prop, 10.5)
                c.drawString(self.x0 + 12 * mm, self.y - 10.5, ln)
                self.y -= 10.5 * 1.7
            else:
                self.line(ln)
        if q.figure:
            self.need(32 * mm)
            x, y = self.x0 + 20 * mm, self.y - 30 * mm
            c.setLineWidth(0.8)
            c.rect(x, y, 50 * mm, 26 * mm)
            c.line(x, y, x + 50 * mm, y + 26 * mm)
            c.circle(x + 70 * mm if self.b.columns == 1 else x + 40 * mm, y + 13 * mm, 8 * mm)
            self.y -= 32 * mm
        if q.style == "grid" and self.b.columns == 1:
            for k in (0, 2):
                self.line(f"{KANA[k]}  {q.choices[k]}", 16 * mm)
                self.y += 10.5 * 1.7
                self.c.drawString(self.x0 + 16 * mm + (self.cols[self.col][1] - self.x0) / 2, self.y - 10.5, f"{KANA[k + 1]}  {q.choices[k + 1]}")
                self.y -= 10.5 * 1.7
        elif q.style == "table":
            self.need(10.5 * 1.7 * 5)  # 表はページをまたがない
            self.line("      a          b", 16 * mm)
            for k in range(4):
                self.line(f"{KANA[k]}   {q.choices[k][:6]}   {q.choices[k][6:12] or 'なし'}", 16 * mm)
            c.setLineWidth(0.4)
            c.rect(self.x0 + 15 * mm, self.y + 2, 60 * mm, 10.5 * 1.7 * 5)
        else:
            for k in range(4):
                self.line(f"{KANA[k]}  {q.choices[k]}", 16 * mm)
        self.y -= 8 * mm


def build_booklet(b: FakeBooklet, path: Path) -> Path:
    path = Path(path)
    c = canvas.Canvas(str(path), pagesize=A4)
    w = _Writer(c, b)
    mono, prop = w.mono, w.prop
    n = len(b.questions)
    # 表紙・注意事項（「問1〜問N」を含むが、問題の始まりではない）
    c.setFont(prop, 20)
    c.drawCentredString(W / 2, 230 * mm, b.title)
    c.setFont(prop, 11)
    c.drawString(22 * mm, 190 * mm, f"問1 から 問{n} まで、すべての問題に解答してください。")
    c.drawString(22 * mm, 182 * mm, "問1～問5 は小問です。解答は解答用紙に記入してください。")
    c.drawCentredString(W / 2, 10 * mm, "－ 1 －")
    c.showPage()
    w.page = 2
    w.furniture()
    for q in b.questions:
        if b.intro and q.no == b.intro[0]:
            a, z = b.intro
            w.need(10.5 * 1.7 * 4)
            for ln in _wrap(f"〔中問A〕 次の文章を読んで，問{a}～{z} に答えよ。", w.chars + 4):
                w.line(ln, 0, font=mono)
            for ln in _wrap(b.intro_text * 2, w.chars):
                w.line(ln, 4 * mm)
            w.y -= 4 * mm
        w.question(q)
    w.line("これで問題は終わりです。", 50 * mm)
    if b.memo_page:
        w.new_page()
        c.setFont(prop, 14)
        c.drawCentredString(W / 2, 260 * mm, "メモ用紙")
    c.save()
    if b.encrypt:
        r = pypdf.PdfReader(str(path))
        wr = pypdf.PdfWriter(clone_from=r)
        wr.encrypt(user_password="", owner_password="owner-secret", permissions_flag=pypdf.constants.UserAccessPermissions.PRINT,
                   algorithm="AES-128")
        wr.write(str(path))
    return path


def build_answers(path: Path, title: str, rows: list[tuple[int, str, str, str]], categories: bool = True, letters: bool = False) -> Path:
    """解答例。rows は (問番号, 正解の表記, 分野, 中分類)。表を左右 2 つに分けて並べる。"""
    from examapp.contentimport.answers import MAJOR, MINOR, MINOR_MAJOR
    path = Path(path)
    c = canvas.Canvas(str(path), pagesize=A4)
    mono, prop = register()
    c.setFont(prop, 14)
    c.drawCentredString(W / 2, 275 * mm, f"{title} 解答例")
    half = (len(rows) + 1) // 2
    for side, part in enumerate((rows[:half], rows[half:])):
        x = 15 * mm + side * 95 * mm
        y = 255 * mm
        c.setFont(prop, 8.5)
        c.drawString(x, y, "問番号   正解" + ("   分野   大分類   中分類" if categories else ""))
        for no, ans, fld, minor in part:
            y -= 5.2 * mm
            if y < 20 * mm:
                c.showPage()
                c.setFont(prop, 8.5)
                y = 270 * mm
            cells = [f"問{no}", ans]
            if categories and letters:
                mi = MINOR.index(minor)
                cells += [{"ストラテジ": "S", "マネジメント": "M", "テクノロジ": "T"}[fld], str(MINOR_MAJOR[mi] + 1), str(mi + 1)]
            elif categories:
                cells += [f"{fld}系", MAJOR[MINOR_MAJOR[MINOR.index(minor)]], minor]
            for k, cell in enumerate(cells):
                c.drawString(x + [0, 14, 26, 44, 62][k] * mm, y, cell)
    c.drawString(15 * mm, 15 * mm, "注記 問3 は、出題に誤りがあったため全員を正解とします。" if any(r[0] == 3 for r in rows) else "")
    c.save()
    return path


def answer_rows(n: int, seed: int = 1, ranges=((1, 35, "ストラテジ"), (36, 55, "マネジメント"), (56, 100, "テクノロジ"))) -> list[tuple[int, str, str, str]]:
    rng = random.Random(seed)
    minors = {"ストラテジ": ["企業活動", "法務", "システム戦略"], "マネジメント": ["プロジェクトマネジメント", "サービスマネジメント"],
              "テクノロジ": ["基礎理論", "ネットワーク", "セキュリティ"]}
    rows = []
    for no in range(1, n + 1):
        fld = next((c for a, b, c in ranges if a <= no <= b), "テクノロジ")
        ans = rng.choice(KANA)
        if no == 5:
            ans = "ア，ウ"
        rows.append((no, ans, fld, rng.choice(minors[fld])))
    return rows


if __name__ == "__main__":  # 画面テスト（tests/e2e）から使う: python3 ipafake.py 出力フォルダ [正解を変える問番号]
    import sys
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    change = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    title = "令和6年度 ITパスポート試験 公開問題"
    build_booklet(FakeBooklet(title, make_questions(14), intro=(9, 11)), out / "2024r06_ip_qs.pdf")
    rows = [(n, ("エ" if a != "エ" else "ア") if n == change else a, f, m) for n, a, f, m in answer_rows(14) if n != 6]  # 問6 は正解なし
    build_answers(out / "2024r06_ip_ans.pdf", title, rows)

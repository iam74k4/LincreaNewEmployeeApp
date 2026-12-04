"""PDF に使う日本語フォント。

同梱のフォント（assets/fonts）→ Windows の標準フォント → Linux の IPA フォント の順に探す。
同梱する場合は IPAex フォントなど再配布できるものに限る（IPA フォントライセンス）。
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = Path(__file__).resolve().parent
# (ファイル, TTC の中の番号)。等幅（解答用紙）とプロポーショナル（問題冊子）
MONO = [(HERE / "assets/fonts/ipaexg.ttf", 0), (Path("C:/Windows/Fonts/msgothic.ttc"), 0),
        (Path("/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"), 0),
        (Path("/usr/share/fonts/truetype/fonts-japanese-gothic.ttf"), 0)]
PROP = [(HERE / "assets/fonts/ipaexg.ttf", 0), (Path("C:/Windows/Fonts/YuGothM.ttc"), 0),
        (Path("C:/Windows/Fonts/meiryo.ttc"), 0), (Path("C:/Windows/Fonts/msgothic.ttc"), 1),
        (Path("/usr/share/fonts/opentype/ipafont-gothic/ipagp.ttf"), 0)] + MONO


def _find(cands) -> tuple[Path, int]:
    for p, i in cands:
        if p.exists():
            return p, i
    raise FileNotFoundError("日本語フォントが見つかりません（assets/fonts に IPAex ゴシックを置いてください）")


@cache
def register() -> tuple[str, str]:
    """(等幅の名前, プロポーショナルの名前) を返す。"""
    names = []
    for name, cands in (("AppMono", MONO), ("AppProp", PROP)):
        path, idx = _find(cands)
        pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=idx))
        names.append(name)
    return names[0], names[1]


def path_for_pillow() -> str:
    return str(_find(MONO)[0])

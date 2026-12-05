"""設定（監視フォルダ・バックアップ先など）。DB の setting に JSON で持つ。"""

from __future__ import annotations

from ..db import Setting
from .context import Context

DEFAULTS = {
    "watch_folder": "",        # 複合機の「スキャン to フォルダ」の保存先
    "backup_folder": "",       # 毎日のバックアップ先（社内ファイルサーバーなど）
    "backup_keep": 30,         # バックアップの世代
    "scheme": "new",           # 画面の既定の分野の体系
    "accept_kana": True,       # 解答欄のカタカナ（ア〜エ）を数字として採点する（F-306a）
    "time_limit": 0,           # 既定の制限時間（分。0 は書かない）
    "last_update_check": "",   # 過去問の更新を最後に確認した日時（F-611）
    "secondary": "off",        # 二次判定: off（使わない）/ claude（外部 AI。欄の切り抜きだけを送る）
    "secondary_model": "claude-opus-5-5",
    "classify_ai": "off",      # 分野の分類: off（規則だけ）/ claude（規則で決まらない分野と中分類を外部 AI で。問題文を送る）
    "spot_size": 40,           # 抜き取り確認で 1 回に選ぶ欄の数（F-314）
}


def get_all(ctx: Context) -> dict:
    with ctx.db.session() as s:
        stored = {r.key: r.value.get("v") for r in s.query(Setting).all()}
    return {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}


def get(ctx: Context, key: str):
    return get_all(ctx)[key]


def update(ctx: Context, values: dict) -> dict:
    unknown = set(values) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"不明な設定: {', '.join(sorted(unknown))}")
    with ctx.db.session() as s:
        for k, v in values.items():
            row = s.get(Setting, k)
            if row:
                row.value = {"v": v}
            else:
                s.add(Setting(key=k, value={"v": v}))
        ctx.audit(s, "settings", "app", **values)
    return get_all(ctx)

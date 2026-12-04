"""データの置き場所。

Windows: %LOCALAPPDATA%\\過去問テスト採点\\ 、それ以外: ~/.local/share/past-exam-trainer/
環境変数 EXAMAPP_HOME で差し替えられる（テスト・持ち運び用）。
DB はネットワークドライブに置かない（SQLite は共有フォルダ上で壊れやすい）。
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from . import APP_ID, APP_NAME


def default_home() -> Path:
    if env := os.environ.get("EXAMAPP_HOME"):
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_ID


@dataclass(frozen=True)
class AppPaths:
    home: Path

    @property
    def db(self) -> Path:
        return self.home / "data.sqlite3"

    @property
    def files(self) -> Path:
        return self.home / "files"

    def dir(self, *parts: str) -> Path:
        """files の下のフォルダ（なければ作る）。scans・sheets・documents・questions など。"""
        p = self.files.joinpath(*parts)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def backups(self) -> Path:
        return self.home / "backups"

    @property
    def logs(self) -> Path:
        return self.home / "logs"

    @property
    def lock(self) -> Path:
        return self.home / "app.lock"

    def ensure(self) -> "AppPaths":
        for p in (self.home, self.files, self.backups, self.logs):
            p.mkdir(parents=True, exist_ok=True)
        return self

    def rel(self, p: Path) -> str:
        """files からの相対パス（DB にはこの形で保存し、データフォルダを移しても壊れないようにする）。"""
        return Path(p).resolve().relative_to(self.files.resolve()).as_posix()

    def abs(self, rel: str) -> Path:
        p = (self.files / rel).resolve()
        if not p.is_relative_to(self.files.resolve()):
            raise ValueError("データフォルダの外は指せません")
        return p

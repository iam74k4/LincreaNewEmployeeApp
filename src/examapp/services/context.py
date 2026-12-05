from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

from ..db import AuditLog, Database, open_database
from ..paths import AppPaths, default_home

log = logging.getLogger("examapp")


class UserError(Exception):
    """担当者に見せるエラー（操作の誤り・データの不足）。画面にそのまま出す。"""


@dataclass
class Context:
    paths: AppPaths
    db: Database
    _reader: object | None = None
    second_override: object | None = None     # テスト用: 二次判定の差し替え（services.second.reader）
    classify_override: object | None = None   # テスト用: 分野の分類の差し替え（services.categorize.classifier）
    _lock: Lock = field(default_factory=Lock)

    def reader(self):
        """欄の読取。学習済みモデル（データフォルダの models/digits.onnx → 同梱）、なければ字形の照合。"""
        with self._lock:
            if self._reader is None:
                from ..handwriting import load_reader
                self._reader = load_reader(self.paths.home)
            return self._reader

    def reader_info(self) -> dict:
        r = self.reader()
        info = getattr(r, "info", None)
        return {"name": r.name, "model": bool(info), "custom": bool(info) and info.path.parent == self.paths.home / "models",
                "trained_on": info.trained_on if info else ""}

    @staticmethod
    def audit(s, action: str, target: str, **detail) -> None:
        s.add(AuditLog(action=action, target=target, detail=detail))

    def close(self) -> None:
        self.db.dispose()


def open_context(home: Path | None = None) -> Context:
    paths = AppPaths(Path(home) if home else default_home()).ensure()
    db = open_database(paths.db, paths.backups)
    ctx = Context(paths, db)
    from .bank import ensure_schemes
    ensure_schemes(ctx)
    return ctx

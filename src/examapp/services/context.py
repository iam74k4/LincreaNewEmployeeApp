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
    _lock: Lock = field(default_factory=Lock)

    def reader(self):
        with self._lock:
            if self._reader is None:
                from ..recognize import TemplateReader
                self._reader = TemplateReader()
            return self._reader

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

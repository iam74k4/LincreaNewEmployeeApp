"""DB への接続と、起動時の DB の更新（Alembic）。"""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def _alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.url = f"sqlite:///{self.path.as_posix()}"
        self.engine = create_engine(self.url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(self.engine, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        self._factory = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def session(self):
        s: Session = self._factory()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    # --- DB の更新 ---
    def current_revision(self) -> str | None:
        with self.engine.connect() as c:
            return MigrationContext.configure(c).get_current_revision()

    def head_revision(self) -> str:
        return ScriptDirectory.from_config(_alembic_config(self.url)).get_current_head()

    def upgrade(self, backup_dir: Path | None = None) -> Path | None:
        """DB を最新の形にする。既存の DB を変えるときは、先にバックアップを取る（要件 F-703）。"""
        cur, head = self.current_revision(), self.head_revision()
        if cur == head:
            return None
        saved = None
        if cur is not None and backup_dir is not None:
            saved = self.backup(Path(backup_dir) / f"before-upgrade-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
        with self.engine.begin() as conn:
            cfg = _alembic_config(self.url)
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        return saved

    def backup(self, dest: Path) -> Path:
        """SQLite のオンラインバックアップ（使用中でも整合のとれた写しを作る）。"""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        src = sqlite3.connect(self.path)
        try:
            dst = sqlite3.connect(dest)
            with dst:
                src.backup(dst)
            dst.close()
        finally:
            src.close()
        return dest

    def dispose(self) -> None:
        self.engine.dispose()


def open_database(path: Path, backup_dir: Path | None = None) -> Database:
    db = Database(path)
    db.upgrade(backup_dir)
    return db


def copy_file_db(src: Path, dest: Path) -> None:
    shutil.copy2(src, dest)

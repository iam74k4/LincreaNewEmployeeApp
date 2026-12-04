"""バックアップ（要件 F-701）と、すべての書き出し（引き継ぎ用。F-702）。

1 つの zip に、DB（SQLite のオンラインバックアップ）とファイル（スキャン・答案・冊子）をまとめる。
"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path

from .. import __version__
from .context import Context, UserError
from .settings import get as setting


def export_all(ctx: Context, dest: Path) -> Path:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = ctx.paths.home / "export-tmp.sqlite3"
    ctx.db.backup(tmp_db)
    try:
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps({"app_version": __version__, "db_revision": ctx.db.current_revision(),
                                                    "created_at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False))
            z.write(tmp_db, "data.sqlite3")
            for p in sorted(ctx.paths.files.rglob("*")):
                if p.is_file():
                    z.write(p, "files/" + p.relative_to(ctx.paths.files).as_posix())
    finally:
        tmp_db.unlink(missing_ok=True)
    with ctx.db.session() as s:
        ctx.audit(s, "export", dest.name)
    return dest


def backup_now(ctx: Context, folder: str | None = None) -> dict:
    folder = folder or setting(ctx, "backup_folder")
    if not folder:
        raise UserError("バックアップ先のフォルダを設定してください")
    d = Path(folder)
    path = export_all(ctx, d / f"過去問テスト採点-{datetime.now():%Y%m%d-%H%M%S}.zip")
    keep = int(setting(ctx, "backup_keep") or 30)
    olds = sorted(d.glob("過去問テスト採点-*.zip"))
    for p in olds[:-keep]:
        p.unlink(missing_ok=True)
    return {"path": str(path), "size": path.stat().st_size}


def last_backup(ctx: Context) -> str | None:
    folder = setting(ctx, "backup_folder")
    if not folder or not Path(folder).exists():
        return None
    files = sorted(Path(folder).glob("過去問テスト採点-*.zip"))
    return datetime.fromtimestamp(files[-1].stat().st_mtime).isoformat(timespec="minutes") if files else None


def restore(zip_path: Path, home: Path) -> None:
    """書き出したファイルから、空のデータフォルダに戻す（アプリを起動する前に使う）。"""
    home = Path(home)
    if (home / "data.sqlite3").exists():
        raise UserError("データフォルダが空ではありません")
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if n.startswith("/") or ".." in Path(n).parts:
                raise UserError("壊れたファイルです")
        home.mkdir(parents=True, exist_ok=True)
        z.extract("data.sqlite3", home)
        for n in z.namelist():
            if n.startswith("files/"):
                z.extract(n, home)

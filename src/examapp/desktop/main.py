"""Windows アプリとしての起動（pywebview・WebView2）。"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .. import APP_NAME
from ..services import backup, open_context, settings
from ..services.context import Context
from .api import Api
from .lock import AlreadyRunning, InstanceLock
from .watcher import FolderWatcher

UI = Path(__file__).resolve().parent.parent / "ui"


def setup_logging(logs: Path) -> None:
    logs.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.TimedRotatingFileHandler(logs / "app.log", when="midnight", backupCount=30, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)


class DesktopShell:
    native = True

    def __init__(self):
        self.window = None

    def open_document(self, path: Path) -> dict:
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606  既定のアプリ（PDF ビューアー）で開いて印刷する
        else:
            import subprocess
            subprocess.Popen(["xdg-open", str(path)])
        return {"opened": str(path)}

    def pick_files(self, pdf_only: bool = False) -> list[str]:
        import webview
        types = ("PDF (*.pdf)",) if pdf_only else ("スキャン (*.pdf;*.jpg;*.jpeg;*.png;*.tif;*.tiff)", "すべて (*.*)")
        res = self.window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True, file_types=types)
        return list(res or [])

    def pick_folder(self) -> str | None:
        import webview
        res = self.window.create_file_dialog(webview.FOLDER_DIALOG)
        return res[0] if res else None


def _daily_backup(ctx: Context) -> None:
    last = backup.last_backup(ctx)
    if settings.get(ctx, "backup_folder") and (not last or datetime.fromisoformat(last) < datetime.now() - timedelta(hours=24)):
        try:
            backup.backup_now(ctx)
        except Exception:  # noqa: BLE001
            logging.getLogger("examapp").exception("バックアップに失敗")


def run(home: Path | None = None, debug: bool = False) -> int:
    import webview
    ctx = open_context(home)
    setup_logging(ctx.paths.logs)
    try:
        lock = InstanceLock(ctx.paths.lock).acquire()
    except AlreadyRunning:
        webview.create_window(APP_NAME, html="<p style='font:16px sans-serif;padding:24px'>アプリはすでに起動しています。</p>", width=420, height=160)
        webview.start()
        return 1
    shell = DesktopShell()
    api = Api(ctx, shell)
    watcher = None
    folder = settings.get(ctx, "watch_folder")
    if folder:
        watcher = FolderWatcher(Path(folder), api.ingest_from_watch).start()
    threading.Thread(target=_daily_backup, args=(ctx,), daemon=True).start()
    shell.window = webview.create_window(APP_NAME, str(UI / "index.html"), js_api=api, width=1280, height=860, min_size=(900, 640))
    try:
        webview.start(debug=debug)
    finally:
        if watcher:
            watcher.stop()
        lock.release()
        ctx.close()
    return 0

"""監視フォルダ（複合機の「スキャン to フォルダ」の保存先）を見て、新しいファイルを取り込む（要件 F-311）。

- 書き込みが終わるまで待つ（大きさが一定時間変わらなくなってから）
- アプリを閉じている間に置かれたファイルも、起動時に取り込む（取り込み済みは sha256 で飛ばす）
- 取り込んだファイルは監視フォルダに残す（消さない。複合機側の運用に任せる）
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from ..services.scanning import SUPPORTED

log = logging.getLogger("examapp.watch")


def wait_stable(path: Path, quiet: float = 2.0, timeout: float = 300.0, step: float = 0.5) -> bool:
    """ファイルの大きさが quiet 秒変わらなくなるまで待つ。"""
    last, since, start = -1, time.monotonic(), time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            return False
        if size != last:
            last, since = size, time.monotonic()
        elif size > 0 and time.monotonic() - since >= quiet:
            return True
        time.sleep(step)
    return False


class FolderWatcher:
    def __init__(self, folder: Path, handle: Callable[[str], object], quiet: float = 2.0):
        self.folder, self.handle, self.quiet = Path(folder), handle, quiet
        self._observer = None
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def _want(self, p: Path) -> bool:
        return p.suffix.lower() in SUPPORTED and not p.name.startswith(("~", "."))

    def _process(self, p: Path) -> None:
        key = str(p)
        with self._lock:
            if key in self._seen:
                return
            self._seen.add(key)
        try:
            if wait_stable(p, self.quiet):
                self.handle(key)
        except Exception:  # noqa: BLE001
            log.exception("監視フォルダの取込に失敗: %s", p.name)
        finally:
            with self._lock:
                self._seen.discard(key)

    def scan_existing(self) -> None:
        for p in sorted(self.folder.glob("*")):
            if p.is_file() and self._want(p):
                self._process(p)

    def start(self) -> "FolderWatcher":
        from watchdog.events import FileSystemEventHandler
        from watchdog.observers import Observer
        watcher = self

        class H(FileSystemEventHandler):
            def on_created(self, e):
                self._go(e.src_path, e.is_directory)

            def on_moved(self, e):
                self._go(e.dest_path, e.is_directory)

            def _go(self, path, is_dir):
                p = Path(path)
                if not is_dir and watcher._want(p):
                    threading.Thread(target=watcher._process, args=(p,), daemon=True).start()

        self.folder.mkdir(parents=True, exist_ok=True)
        self._observer = Observer()
        self._observer.schedule(H(), str(self.folder), recursive=False)
        self._observer.start()
        threading.Thread(target=self.scan_existing, daemon=True).start()
        return self

    def stop(self) -> None:
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None

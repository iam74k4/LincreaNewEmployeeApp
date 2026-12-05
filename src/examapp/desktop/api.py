"""画面（JS）から呼ぶ関数の一覧。画面はこの関数だけを使う（コアは画面のことを知らない）。

戻り値は {"ok": true, "data": ...} か {"ok": false, "error": "担当者に見せる文"}。
pywebview（js_api）でも、開発用の HTTP サーバーでも、同じ Api をそのまま使う。
"""

from __future__ import annotations

import base64
import functools
import inspect
import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Protocol

from .. import APP_NAME, __version__
from ..services import backup, bank, categorize, content, results, roster, scanning, second, sessions, settings, spot
from ..services.context import Context, UserError

log = logging.getLogger("examapp.api")


class Shell(Protocol):
    """外枠（Windows アプリ・開発用サーバー）ごとに違う処理。"""
    native: bool

    def open_document(self, path: Path) -> dict: ...
    def pick_files(self, pdf_only: bool = False) -> list[str]: ...
    def pick_folder(self) -> str | None: ...


def _wrap(fn):
    @functools.wraps(fn)
    def inner(*a, **kw):
        try:
            return {"ok": True, "data": fn(*a, **kw)}
        except UserError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:  # noqa: BLE001
            log.exception("API %s", fn.__name__)
            return {"ok": False, "error": f"予期しないエラーです（{type(e).__name__}）。診断情報を書き出して担当窓口に渡してください。"}
    inner._api = True
    return inner


class Api:
    def __init__(self, ctx: Context, shell: Shell):
        self._ctx, self._shell = ctx, shell
        self._progress = {"running": False, "done": 0, "total": 0, "file": ""}
        self._events: list[dict] = []
        self._cls = {"running": False, "done": 0, "total": 0, "result": None}
        self._ev_lock = threading.Lock()

    # --- 共通 ---
    def _emit(self, kind: str, **data) -> None:
        with self._ev_lock:
            self._events.append({"seq": len(self._events) + 1, "kind": kind, "at": time.time(), **data})

    @_wrap
    def events(self, since: int = 0):
        with self._ev_lock:
            return [e for e in self._events if e["seq"] > since]

    @_wrap
    def bootstrap(self):
        c = self._ctx
        return {"app": APP_NAME, "version": __version__, "native": self._shell.native, "settings": settings.get_all(c),
                "schemes": bank.schemes(c), "stats": bank.stats(c), "issues": len(scanning.issues(c)),
                "trainees": len(roster.list_trainees(c, active_only=True)), "home": str(c.paths.home),
                "last_backup": backup.last_backup(c), "update_hint": content.update_hint(c), "reader": c.reader_info(),
                "secondary": second.status(c), "spot": spot.stats(c), "classify": categorize.status(c)}

    # --- テスト回 ---
    @_wrap
    def sessions(self):
        out = sessions.list_sessions(self._ctx)
        scheme = settings.get(self._ctx, "scheme")
        for s in out:  # 一覧の平均正答率（取り込んだ回だけ）
            s["average"] = results.session_results(self._ctx, s["id"], scheme)["average"].get("total") if s["scanned"] else None
        return out

    @_wrap
    def session(self, sid: str):
        return sessions.session_info(self._ctx, sid)

    @_wrap
    def plan(self, form: dict):
        return sessions.plan(self._ctx, form)

    @_wrap
    def create_session(self, form: dict):
        return sessions.create(self._ctx, form)

    @_wrap
    def cancel_session(self, sid: str):
        return sessions.cancel(self._ctx, sid)

    @_wrap
    def reprint_sheet(self, sid: str, trainee_id: str):
        return self._shell.open_document(self._ctx.paths.abs(sessions.sheet_for(self._ctx, sid, trainee_id)))

    @_wrap
    def open_document(self, rel: str):
        return self._shell.open_document(results.document_path(self._ctx, rel))

    # --- 結果 ---
    @_wrap
    def results(self, sid: str, scheme: str):
        return results.session_results(self._ctx, sid, scheme)

    @_wrap
    def sheet(self, sheet_id: str, scheme: str):
        return results.sheet_detail(self._ctx, sheet_id, scheme)

    @_wrap
    def correct(self, sheet_id: str, q: int, value: str):
        return results.correct(self._ctx, sheet_id, q, value)

    @_wrap
    def recheck(self, sid: str):
        """テスト回の要確認の欄を、二次判定で読み直す。"""
        return second.recheck_session(self._ctx, sid)

    # --- 抜き取り確認（F-314） ---
    @_wrap
    def spot(self, sid: str):
        return spot.view(self._ctx, sid)

    @_wrap
    def spot_start(self, sid: str):
        return spot.start(self._ctx, sid)

    @_wrap
    def spot_mark(self, item_id: int, truth: str):
        return spot.mark(self._ctx, item_id, truth)

    @_wrap
    def spot_export(self):
        folder = self._ctx.paths.abs(spot.export(self._ctx))
        self._shell.open_document(folder)
        return {"folder": str(folder)}

    @_wrap
    def print_graded(self, sid: str, scheme: str, trainee_ids: list | None = None):
        return self._shell.open_document(self._ctx.paths.abs(results.graded_pdf(self._ctx, sid, scheme, trainee_ids)))

    @_wrap
    def analysis(self, sid: str, scheme: str):
        return results.analysis(self._ctx, sid, scheme)

    # --- 取込 ---
    def _ingest(self, paths: list[str], source: str = "manual") -> list[dict]:
        out = []
        self._progress = {"running": True, "done": 0, "total": 0, "file": ""}
        try:
            for p in paths:
                self._progress["file"] = Path(p).name

                def prog(i, n):
                    self._progress.update(done=i, total=n)
                out.append(scanning.ingest(self._ctx, p, source=source, progress=prog))
        finally:
            self._progress = {**self._progress, "running": False}
        for r in out if source == "watch" else []:  # 画面から取り込んだものは、画面がその場で結果を出す
            self._emit("scan", batch=r["batch"], file=r["file"], ok=r["ok"], issues=r["duplicate"] + r["unreadable"] + r["unknown"])
        return out

    def ingest_from_watch(self, path: str) -> list[dict]:
        """監視フォルダから（画面を通さず）取り込む。"""
        return self._ingest([path], source="watch")

    @_wrap
    def scan_pick(self):
        paths = self._shell.pick_files()
        return self._ingest(paths) if paths else []

    @_wrap
    def scan_upload(self, name: str, data_b64: str):
        suffix = Path(name).suffix.lower()
        if suffix not in scanning.SUPPORTED:
            raise UserError("PDF か画像（JPEG・PNG・TIFF）を選んでください")
        # 取込の記録と画面に元のファイル名が残るよう、一時フォルダに同じ名前で置く
        folder = Path(tempfile.mkdtemp(dir=self._ctx.paths.dir("inbox"), prefix="upload-"))
        tmp = folder / (Path(name).name or f"upload{suffix}")
        tmp.write_bytes(base64.b64decode(data_b64))
        try:
            return self._ingest([str(tmp)])
        finally:
            tmp.unlink(missing_ok=True)
            folder.rmdir()

    @_wrap
    def scan_progress(self):
        return self._progress

    @_wrap
    def scan_issues(self):
        return scanning.issues(self._ctx)

    @_wrap
    def scan_batches(self):
        return scanning.batches(self._ctx)

    @_wrap
    def scan_assignable(self, sid: str):
        return scanning.assignable(self._ctx, sid)

    @_wrap
    def scan_assignable_all(self):
        return scanning.assignable_all(self._ctx)

    @_wrap
    def scan_assign(self, page_id: int, sheet_id: str):
        return scanning.assign_page(self._ctx, page_id, sheet_id)

    @_wrap
    def scan_discard(self, page_id: int):
        return scanning.discard_page(self._ctx, page_id)

    @_wrap
    def scan_replace(self, page_id: int):
        return scanning.replace_with_duplicate(self._ctx, page_id)

    @_wrap
    def image(self, rel: str):
        return results._data_url(self._ctx, rel)

    # --- 名簿 ---
    @_wrap
    def trainees(self):
        return roster.list_trainees(self._ctx)

    @_wrap
    def add_trainee(self, name: str, employee_no: str, cohort: str = ""):
        return roster.add(self._ctx, name, employee_no, cohort)

    @_wrap
    def update_trainee(self, trainee_id: str, fields: dict):
        return roster.update(self._ctx, trainee_id, **fields)

    @_wrap
    def import_roster(self, data_b64: str):
        return roster.import_csv(self._ctx, roster.decode(base64.b64decode(data_b64)))

    # --- 問題 ---
    @_wrap
    def questions(self, filters: dict):
        f = {k: v for k, v in (filters or {}).items() if k in ("exam", "year", "scheme_key", "category", "text", "limit", "offset", "status") and v not in ("", None)}
        return bank.list_questions(self._ctx, **f)

    @_wrap
    def question(self, qid: str):
        return bank.get_question(self._ctx, qid)

    @_wrap
    def set_answer(self, qid: str, answer: str):
        return bank.set_answer(self._ctx, qid, answer)

    @_wrap
    def set_category(self, qid: str, scheme: str, category: str):
        return bank.set_category(self._ctx, qid, scheme, category)

    @_wrap
    def bank_stats(self):
        return bank.stats(self._ctx)

    @_wrap
    def question_image(self, qid: str):
        return content.question_image(self._ctx, qid)

    @_wrap
    def set_question_active(self, qid: str, active: bool):
        return content.set_active(self._ctx, qid, active)

    # --- 過去問の取込・年次更新 ---
    @_wrap
    def content_sets(self):
        return content.exam_sets(self._ctx)

    @_wrap
    def content_check(self):
        return content.check_updates(self._ctx)

    @_wrap
    def content_download(self, key: str, qs_url: str, ans_url: str):
        return content.download(self._ctx, key, qs_url, ans_url)

    @_wrap
    def content_upload(self, files: list[dict]):
        return content.stage_files(self._ctx, [(f["name"], base64.b64decode(f["b64"])) for f in files])

    @_wrap
    def content_pick(self):
        paths = self._shell.pick_files(pdf_only=True)
        return content.stage_files(self._ctx, [(Path(p).name, Path(p).read_bytes()) for p in paths]) if paths else {"sets": [], "errors": []}

    @_wrap
    def content_import(self, key: str, confirm: bool = False):
        r = content.import_staged(self._ctx, key, confirm)
        if r.get("imported") and categorize.enabled(self._ctx):   # 規則で決まらない分野を、裏で AI に付けてもらう
            r["classify"] = self._start_classify({"set_key": key})
        return r

    # --- 分野の分類（外部 AI。F-603） ---
    def _start_classify(self, opts: dict) -> dict:
        if self._cls["running"]:
            return {"started": False, "running": True}
        opts = {k: v for k, v in (opts or {}).items() if k in ("set_key", "scheme_key", "redo") and v not in ("", None)}
        n = len(categorize.pending(self._ctx, **opts))
        if not n:
            return {"started": False, "pending": 0}
        self._cls = {"running": True, "done": 0, "total": n, "result": None}

        def work():
            def prog(i, total):
                self._cls.update(done=i, total=total)
            try:
                res = categorize.run(self._ctx, progress=prog, **opts)
            except UserError as e:
                res = {"n": 0, "changed": 0, "unsure": 0, "failed": 0, "error": str(e)}
            except Exception as e:  # noqa: BLE001
                log.exception("分野の分類")
                res = {"n": 0, "changed": 0, "unsure": 0, "failed": 0, "error": f"分野の分類に失敗しました（{type(e).__name__}）"}
            self._cls = {**self._cls, "running": False, "result": res}
            self._emit("classify", **res)
        threading.Thread(target=work, daemon=True, name="classify").start()
        return {"started": True, "pending": n}

    @_wrap
    def classify_start(self, opts: dict | None = None):
        if not categorize.enabled(self._ctx):
            raise UserError("分野の分類に外部 AI を使う設定になっていません（設定の画面で選んでください）")
        return self._start_classify(opts or {})

    @_wrap
    def classify_progress(self):
        return self._cls

    # --- 設定・保守 ---
    @_wrap
    def update_settings(self, values: dict):
        return settings.update(self._ctx, values)

    @_wrap
    def secondary_status(self):
        return second.status(self._ctx)

    @_wrap
    def secondary_set_key(self, key: str):
        """外部 AI の API キーを Windows の資格情報マネージャーに保存する（空なら消す）。"""
        from .. import secondary
        try:
            secondary.set_key((key or "").strip())
        except Exception as e:  # noqa: BLE001
            log.warning("API キーを保存できない: %s", e)
            raise UserError("API キーを保存できません（この PC の資格情報マネージャーを使えません）") from e
        return second.status(self._ctx)

    @_wrap
    def secondary_test(self):
        return second.test_connection(self._ctx)

    @_wrap
    def pick_folder(self):
        return self._shell.pick_folder()

    @_wrap
    def backup_now(self):
        return backup.backup_now(self._ctx)


def api_methods(api: Api) -> dict:
    return {n: getattr(api, n) for n, f in inspect.getmembers(type(api), inspect.isfunction) if getattr(f, "_api", False)}

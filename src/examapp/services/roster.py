"""名簿（要件 F-103）。CSV の取り込み、追加、名前・所属の変更、有効・無効。"""

from __future__ import annotations

import csv
import io

from sqlalchemy import func, select

from ..db import Trainee
from .context import Context, UserError

HEADERS = {"employee_no": ["社員番号", "employee_no", "番号"], "name": ["氏名", "名前", "name"],
           "cohort": ["入社年度", "所属", "期", "cohort"]}


def _dict(t: Trainee) -> dict:
    return {"id": t.id, "name": t.name, "employee_no": t.employee_no, "cohort": t.cohort, "active": t.active}


def list_trainees(ctx: Context, active_only: bool = False) -> list[dict]:
    with ctx.db.session() as s:
        q = select(Trainee).order_by(Trainee.employee_no)
        if active_only:
            q = q.where(Trainee.active.is_(True))
        return [_dict(t) for t in s.scalars(q)]


def _next_id(s) -> str:
    n = s.scalar(select(func.count()).select_from(Trainee)) or 0
    while True:
        n += 1
        tid = f"TR-{n:04d}"
        if not s.get(Trainee, tid):
            return tid


def add(ctx: Context, name: str, employee_no: str, cohort: str = "") -> dict:
    name, employee_no = (name or "").strip(), (employee_no or "").strip()
    if not name or not employee_no:
        raise UserError("氏名と社員番号を入れてください")
    with ctx.db.session() as s:
        if s.scalar(select(Trainee).where(Trainee.employee_no == employee_no)):
            raise UserError(f"社員番号 {employee_no} はすでに登録されています")
        t = Trainee(id=_next_id(s), name=name, employee_no=employee_no, cohort=cohort.strip())
        s.add(t)
        ctx.audit(s, "trainee.add", t.id)
        s.flush()
        return _dict(t)


def update(ctx: Context, trainee_id: str, **fields) -> dict:
    allowed = {"name", "cohort", "active"}
    if set(fields) - allowed:
        raise UserError("変更できない項目です")
    with ctx.db.session() as s:
        t = s.get(Trainee, trainee_id)
        if not t:
            raise UserError("受講者が見つかりません")
        if "name" in fields and not str(fields["name"]).strip():
            raise UserError("氏名を入れてください")
        for k, v in fields.items():
            setattr(t, k, v.strip() if isinstance(v, str) else bool(v))
        ctx.audit(s, "trainee.update", trainee_id, fields=sorted(fields))
        return _dict(t)


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UserError("CSV の文字コードを読めません（UTF-8 か Shift_JIS で保存してください）")


def import_csv(ctx: Context, text: str) -> dict:
    """1 行目は見出し（社員番号・氏名・入社年度）。社員番号が同じ人は氏名・所属を更新する。"""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise UserError("CSV が空です")
    head = [h.strip() for h in rows[0]]
    col = {}
    for key, names in HEADERS.items():
        col[key] = next((i for i, h in enumerate(head) if h in names), None)
    if col["employee_no"] is None or col["name"] is None:
        raise UserError("見出しに「社員番号」と「氏名」が必要です")
    added = updated = 0
    errors: list[str] = []
    with ctx.db.session() as s:
        seen = set()
        for line, r in enumerate(rows[1:], start=2):
            if not any(x.strip() for x in r):
                continue
            get = lambda k: (r[col[k]].strip() if col[k] is not None and col[k] < len(r) else "")  # noqa: E731
            no, name, cohort = get("employee_no"), get("name"), get("cohort")
            if not no or not name:
                errors.append(f"{line} 行目: 社員番号か氏名がない")
                continue
            if no in seen:
                errors.append(f"{line} 行目: 社員番号 {no} が重複")
                continue
            seen.add(no)
            t = s.scalar(select(Trainee).where(Trainee.employee_no == no))
            if t:
                if (t.name, t.cohort) != (name, cohort or t.cohort):
                    t.name, t.cohort = name, cohort or t.cohort
                    updated += 1
            else:
                s.add(Trainee(id=_next_id(s), name=name, employee_no=no, cohort=cohort))
                s.flush()
                added += 1
        ctx.audit(s, "trainee.import", "csv", added=added, updated=updated, errors=len(errors))
    return {"added": added, "updated": updated, "errors": errors}

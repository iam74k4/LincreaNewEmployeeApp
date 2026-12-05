"""データの形（要件 §9）。

- 事実は消さない: 読取（Reading）・修正（Correction）・監査（AuditLog）は追記だけ。
  点数や分野別の集計は保存せず、毎回 examcore で計算する（正解の訂正・体系の追加に強い）。
- 問題には分野の体系ごとに分野を付ける（QuestionCategory）。体系はデータ（CategoryScheme）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now()


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class Trainee(Base):
    __tablename__ = "trainee"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # TR-0001
    name: Mapped[str] = mapped_column(String(100))
    employee_no: Mapped[str] = mapped_column(String(32), unique=True)
    cohort: Mapped[str] = mapped_column(String(50), default="")
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class CategoryScheme(Base):
    """分野の体系。cur（現行）・new（新制度・2027 年度〜）。比率は出題の既定（試験ごと）。"""
    __tablename__ = "category_scheme"
    key: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    categories: Mapped[list] = mapped_column(JSON)
    weights: Mapped[dict] = mapped_column(JSON)  # {"IP": {分野: 比率}, "FE": {...}}
    version: Mapped[str] = mapped_column(String(32), default="1")
    sort: Mapped[int] = mapped_column(default=0)


class ExamSet(Base):
    """取り込んだ回（IPA の 1 回分の問題冊子と解答例）。"""
    __tablename__ = "exam_set"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # 2025r07_ip
    label: Mapped[str] = mapped_column(String(200))                 # 令和7年度 ITパスポート試験 公開問題
    exam: Mapped[str] = mapped_column(String(8))
    year: Mapped[int]
    qs_path: Mapped[str | None] = mapped_column(String(300))
    ans_path: Mapped[str | None] = mapped_column(String(300))
    import_version: Mapped[int] = mapped_column(default=1)
    imported_at: Mapped[datetime] = mapped_column(default=now)
    note: Mapped[str] = mapped_column(String(500), default="")


class Question(Base):
    """1 問。本文（見本・手入力）か、IPA の PDF の範囲（region）のどちらかを持つ。"""
    __tablename__ = "question"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # 2025r07_ip-001
    exam: Mapped[str] = mapped_column(String(8), index=True)       # IP / FE
    year: Mapped[int] = mapped_column(index=True)                  # 年度（西暦）
    set_key: Mapped[str | None] = mapped_column(ForeignKey("exam_set.key"))
    no: Mapped[int] = mapped_column(default=0)                      # 元の回での問番号
    source: Mapped[str] = mapped_column(String(200), default="")   # 出典の文字列
    answer: Mapped[str] = mapped_column(String(16))                 # "2"・"2,4"・"ALL"
    group_id: Mapped[str] = mapped_column(String(64), index=True)  # 同一問題のグループ
    subcategory: Mapped[str] = mapped_column(String(50), default="")
    text: Mapped[str | None] = mapped_column(default=None)
    choices: Mapped[list | None] = mapped_column(JSON, default=None)
    region: Mapped[dict | None] = mapped_column(JSON, default=None)  # {"pages": [{"page": 3, "bbox": [x0,y0,x1,y1]}]}（pt・PDF 座標）
    modified_note: Mapped[str] = mapped_column(String(200), default="")  # 改変した場合の明記
    active: Mapped[bool] = mapped_column(default=True)
    import_issue: Mapped[str] = mapped_column(String(300), default="")  # 取込で確かめが必要になった理由（切り出し・正解）
    categories: Mapped[list["QuestionCategory"]] = relationship(back_populates="question", cascade="all, delete-orphan", lazy="selectin")
    exam_set: Mapped[ExamSet | None] = relationship(lazy="joined")

    def category(self, scheme: str) -> str | None:
        return next((c.category for c in self.categories if c.scheme_key == scheme), None)


class QuestionCategory(Base):
    __tablename__ = "question_category"
    question_id: Mapped[str] = mapped_column(ForeignKey("question.id", ondelete="CASCADE"), primary_key=True)
    scheme_key: Mapped[str] = mapped_column(ForeignKey("category_scheme.key"), primary_key=True)
    category: Mapped[str] = mapped_column(String(50))
    method: Mapped[str] = mapped_column(String(16), default="rule")  # rule / ai / manual
    confidence: Mapped[float | None] = mapped_column(default=None)
    question: Mapped[Question] = relationship(back_populates="categories")


class TestSession(Base):
    """テスト回。"""
    __tablename__ = "test_session"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # TS-0001
    seq: Mapped[int] = mapped_column(unique=True)                   # 第 N 回
    title: Mapped[str] = mapped_column(String(200))
    date: Mapped[str] = mapped_column(String(10))
    scope: Mapped[str] = mapped_column(String(8))                   # mix / IP / FE
    ratio: Mapped[str] = mapped_column(String(16), default="6:4")
    years: Mapped[list | None] = mapped_column(JSON, default=None)  # None は全年度
    n: Mapped[int]
    scheme: Mapped[str] = mapped_column(String(16))                 # 割り振りに使った体系
    time_limit: Mapped[int] = mapped_column(default=0)
    layout_version: Mapped[str] = mapped_column(String(16), default="v1")
    seed: Mapped[int] = mapped_column(default=0)
    cancelled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=now)
    questions: Mapped[list["SessionQuestion"]] = relationship(order_by="SessionQuestion.no", cascade="all, delete-orphan", lazy="selectin")
    targets: Mapped[list["SessionTarget"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class SessionQuestion(Base):
    __tablename__ = "session_question"
    session_id: Mapped[str] = mapped_column(ForeignKey("test_session.id", ondelete="CASCADE"), primary_key=True)
    no: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[str] = mapped_column(ForeignKey("question.id"))
    question: Mapped[Question] = relationship(lazy="joined")


class SessionTarget(Base):
    """対象者（解答用紙を作る人）。出題済み・予約の判定に使う。"""
    __tablename__ = "session_target"
    session_id: Mapped[str] = mapped_column(ForeignKey("test_session.id", ondelete="CASCADE"), primary_key=True)
    trainee_id: Mapped[str] = mapped_column(ForeignKey("trainee.id"), primary_key=True)


class ScanBatch(Base):
    """取り込んだファイル 1 つ（複合機の PDF・写真）。同じファイルは 2 回取り込まない（sha256）。"""
    __tablename__ = "scan_batch"
    id: Mapped[int] = mapped_column(primary_key=True)
    file_name: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    pages: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending / done / failed
    error: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual / watch
    imported_at: Mapped[datetime] = mapped_column(default=now)
    page_rows: Mapped[list["ScanPage"]] = relationship(order_by="ScanPage.page_no", cascade="all, delete-orphan", lazy="selectin")


class ScanPage(Base):
    __tablename__ = "scan_page"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("scan_batch.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))  # ok / duplicate / unreadable / unknown
    sheet_id: Mapped[str | None] = mapped_column(String(64), default=None)
    rotated180: Mapped[bool] = mapped_column(default=False)
    markers: Mapped[int] = mapped_column(default=0)
    frame: Mapped[float] = mapped_column(default=0.0)
    reason: Mapped[str] = mapped_column(String(300), default="")
    image_path: Mapped[str | None] = mapped_column(String(300), default=None)  # 補正後（ok）または元のページ（それ以外）
    resolved: Mapped[bool] = mapped_column(default=False)  # 担当者が対応した（割り当て・破棄）


class Sheet(Base):
    """受講者 1 人の答案（採用したスキャン）。"""
    __tablename__ = "sheet"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # TS-0001-TR-0001
    session_id: Mapped[str] = mapped_column(ForeignKey("test_session.id"), index=True)
    trainee_id: Mapped[str] = mapped_column(ForeignKey("trainee.id"))
    scan_page_id: Mapped[int | None] = mapped_column(ForeignKey("scan_page.id"), default=None)
    image_path: Mapped[str | None] = mapped_column(String(300), default=None)
    created_at: Mapped[datetime] = mapped_column(default=now)
    __table_args__ = (UniqueConstraint("session_id", "trainee_id"),)


class Reading(Base):
    """読取の結果（追記だけ）。同じ欄の最新が有効。"""
    __tablename__ = "reading"
    id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[str] = mapped_column(ForeignKey("sheet.id", ondelete="CASCADE"))
    question_no: Mapped[int]
    value: Mapped[str] = mapped_column(String(8))
    confidence: Mapped[float]
    kind: Mapped[str] = mapped_column(String(16))     # blank / digit / kana / multiple / other / unread
    engine: Mapped[str] = mapped_column(String(32), default="template-v1")
    scan_page_id: Mapped[int | None] = mapped_column(ForeignKey("scan_page.id"), default=None)
    stage: Mapped[int] = mapped_column(default=1, server_default="1")   # 1: 一次判定（自前のモデル）、2: 二次判定
    agreed: Mapped[bool | None] = mapped_column(default=None)           # 二次判定: 一次と同じ読みで確定したか
    second: Mapped[str | None] = mapped_column(String(8), default=None)  # 二次判定の読み（答えが出なければ None）
    created_at: Mapped[datetime] = mapped_column(default=now)
    __table_args__ = (Index("ix_reading_sheet_q", "sheet_id", "question_no"),)


class Correction(Base):
    """担当者の修正（追記だけ）。読取より優先する。"""
    __tablename__ = "correction"
    id: Mapped[int] = mapped_column(primary_key=True)
    sheet_id: Mapped[str] = mapped_column(ForeignKey("sheet.id", ondelete="CASCADE"))
    question_no: Mapped[int]
    before: Mapped[str] = mapped_column(String(8))
    after: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime] = mapped_column(default=now)
    __table_args__ = (Index("ix_correction_sheet_q", "sheet_id", "question_no"),)


class SpotCheck(Base):
    """抜き取り確認の 1 欄（要件 F-314）。自動で確定した欄から無作為に選び、担当者が答案の画像と見比べた正しい値を残す。"""
    __tablename__ = "spot_check"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("test_session.id"), index=True)
    round: Mapped[int]                                   # テスト回の中で何回目の抜き取りか
    sheet_id: Mapped[str] = mapped_column(ForeignKey("sheet.id", ondelete="CASCADE"))
    question_no: Mapped[int]
    scan_page_id: Mapped[int | None] = mapped_column(default=None)
    read: Mapped[str] = mapped_column(String(8))        # 抜き取ったときの読取値（自動で確定した値）
    kind: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float]
    stage: Mapped[int] = mapped_column(default=1)      # 1: 自前の読取で確定、2: 二次判定で確定
    truth: Mapped[str | None] = mapped_column(String(8), default=None)   # 担当者が確かめた正しい値（未確認は None）
    checked_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(default=now)
    action: Mapped[str] = mapped_column(String(32))
    target: Mapped[str] = mapped_column(String(100))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


__all__ = [n for n in dir() if n[0].isupper() and n not in ("JSON", "String", "ForeignKey", "Index", "UniqueConstraint", "Mapped", "DeclarativeBase")] + ["now"]

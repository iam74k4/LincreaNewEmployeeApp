"""過去問テスト採点アプリ（Windows のスタンドアロン）。

層の分け方（docs/architecture-proposal.md §3）:
- examcore（別パッケージ）: 採点・割り振り・選択・分析の純粋な関数
- examapp.db: SQLite のデータ（SQLAlchemy）と DB の変更管理（Alembic）
- examapp.sheets / booklet / recognize / reports: 用紙の作成と読取
- examapp.services: 画面からの操作の単位（名簿・問題・テスト回・取込・結果）
- examapp.desktop: 画面との橋渡し（pywebview・開発用の HTTP サーバー）
"""

APP_NAME = "過去問テスト採点"
APP_ID = "past-exam-trainer"
__version__ = "0.1.0"

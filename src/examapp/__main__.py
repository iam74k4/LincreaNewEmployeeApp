"""起動: python -m examapp [--home DIR] [--dev [--port N]] [--seed-demo]

--dev は開発用: 画面をブラウザで開く（http://127.0.0.1:PORT/）。Windows アプリは引数なしで起動する。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def seed_demo(home: Path | None) -> None:
    """見本の名簿と問題を入れる（オリジナル問題。IPA の過去問ではない）。"""
    from .services import bank, open_context, roster
    ctx = open_context(home)
    data = ROOT / "samples" / "data"
    if not roster.list_trainees(ctx):
        for t in json.loads((data / "trainees.json").read_text(encoding="utf-8")):
            roster.add(ctx, t["name"], t["employee_no"], t["cohort"])
    print(bank.import_pack(ctx, json.loads((data / "question_bank.json").read_text(encoding="utf-8"))))
    ctx.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="examapp")
    ap.add_argument("--home", type=Path, help="データフォルダ（既定: %%LOCALAPPDATA%%\\過去問テスト採点）")
    ap.add_argument("--dev", action="store_true", help="開発用サーバーで起動する")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--seed-demo", action="store_true", help="見本の名簿と問題を入れる")
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args(argv)
    if a.seed_demo:
        seed_demo(a.home)
        return 0
    if a.dev:
        from .desktop.server import make_server
        from .services import open_context
        srv = make_server(open_context(a.home), a.port)
        print(f"http://127.0.0.1:{srv.server_address[1]}/", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    from .desktop.main import run
    return run(a.home, a.debug)


if __name__ == "__main__":
    sys.exit(main())

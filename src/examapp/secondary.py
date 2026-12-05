"""二次判定: 一次判定（自前のモデル）で確信が持てない欄だけを、別の方式で読み直す（技術検討書 §4.3・要件 F-306）。

- 対象: 確信度が LOW_CONFIDENCE 未満の欄、複数記入、読めない字（その他）。インクのある空欄もここに入る。
- 決め方: 二次判定が一次判定と同じ読みなら確定（要確認を外す）。違う・答えが出ないときは要確認のまま残し、
  二次判定の読みも記録して修正画面に出す（技術検討書 §4.6 の案 ①）。一次判定が「読めない」だけのときは、
  二次判定の読みを仮の値にする。
- 方式は差し替え口（SecondReader）にしてある。いまは Claude（Anthropic API）の画像入力。外部に送るのは
  欄の切り抜きだけで、氏名・QR・社員番号は含まない。使うかどうかは設定で決める（既定は使わない）。
- 同じ欄を順番を変えて 2 回聞き、2 回とも同じ答えのときだけ採用する（出力のゆらぎを確信度の代わりにする）。
"""

from __future__ import annotations

import base64
import json
import logging
import os
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np

from .handwriting import CLASSES
from .recognize import LOW_CONFIDENCE, CellRead

log = logging.getLogger("examapp")

DEFAULT_MODEL = "claude-opus-5-5"
KEY_SERVICE = "過去問テスト採点"
KEY_USER = "anthropic-api-key"
VALUE = {"blank": "", "multiple": "複数", "other": "?"}       # 分類 → 読取値
KIND = {"blank": "blank", "multiple": "multiple", "other": "other", "ア": "kana", "イ": "kana", "ウ": "kana", "エ": "kana"}


class SecondaryUnavailable(Exception):
    """二次判定を使えない（鍵がない・つながらない・外部 AI のエラー）。取込は止めず、欄は要確認のまま残す。"""


class SecondReader(Protocol):
    name: str

    def read_many(self, cells: list[np.ndarray]) -> list[str | None]:
        """欄の切り抜き → 分類（CLASSES のどれか）。確信が持てない欄は None。"""


def needs_second(c: CellRead) -> bool:
    return c.kind in ("multiple", "other") or c.confidence < LOW_CONFIDENCE


@dataclass(frozen=True)
class Outcome:
    value: str
    kind: str
    confidence: float
    agreed: bool
    second: str | None       # 二次判定の読み（読取値の形）。答えが出なければ None


def to_value(label: str) -> str:
    return VALUE.get(label, label)


def decide(first: CellRead, second_label: str | None) -> Outcome:
    if second_label is None:
        return Outcome(first.value, first.kind, first.confidence, False, None)
    second = to_value(second_label)
    kind = KIND.get(second_label, "digit")
    if second == first.value:
        return Outcome(first.value, first.kind if first.kind != "other" else kind, first.confidence, True, second)
    if first.value == "?":   # 一次判定に仮の値もないときは、二次判定の読みを仮の値にする（要確認のまま）
        return Outcome(second, kind, first.confidence, False, second)
    return Outcome(first.value, first.kind, first.confidence, False, second)


# ---------------------------------------------------------------------------
# Claude（Anthropic API）
# ---------------------------------------------------------------------------

SYSTEM = """あなたは、紙の解答用紙をスキャンした画像から、手書きの解答を読み取る係です。
各画像は、解答欄の枠の内側を 1 つだけ切り抜いたものです。受講者は、選んだ選択肢の番号を数字（1〜4）で 1 つだけ書くよう指示されています。
各欄を、次のどれか 1 つに分類してください。
- "1" "2" "3" "4": その数字が 1 つだけ書かれている
- "ア" "イ" "ウ" "エ": 数字の代わりにカタカナが 1 つ書かれている
- "blank": 何も書かれていない（消しゴムで消した薄い跡・汚れ・小さな点・枠線の残りだけの欄も含む）
- "multiple": 2 つ以上の字が書かれている（訂正の跡が残って 2 つに見える場合も含む）
- "other": 上のどれでもない字や記号、またはどれか決められない
推測で決めないでください。迷ったら "other" にします。"""

SCHEMA = {
    "type": "object",
    "properties": {"cells": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "label": {"type": "string", "enum": list(CLASSES)}},
        "required": ["id", "label"], "additionalProperties": False}}},
    "required": ["cells"], "additionalProperties": False,
}


def _png(cell: np.ndarray, size: int = 96) -> str:
    """欄の切り抜きを、白い余白を付けて size 画素の PNG（base64）にする。"""
    g = cell if cell.ndim == 2 else cv2.cvtColor(cell, cv2.COLOR_BGR2GRAY)
    h, w = g.shape
    s = size / max(h, w)
    g = cv2.resize(g, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    pad = np.full((size + 16, size + 16), 255, np.uint8)
    y, x = (pad.shape[0] - g.shape[0]) // 2, (pad.shape[1] - g.shape[1]) // 2
    pad[y:y + g.shape[0], x:x + g.shape[1]] = g
    ok, buf = cv2.imencode(".png", pad)
    return base64.standard_b64encode(buf.tobytes()).decode()


def ask_json(client, model: str, system: str, content: list, schema: dict, max_tokens: int = 8000) -> dict | None:
    """Claude に聞いて、JSON スキーマどおりの答えを返す（二次判定・問題の分類で共用）。

    断られた・途中で切れた・JSON でない答えは None。鍵・つながらない・混雑などは SecondaryUnavailable にまとめる。
    """
    import anthropic
    try:
        resp = client.beta.messages.create(
            model=model,
            max_tokens=max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",   # 安全上の判定で断られたとき、別のモデルで続ける
            system=system,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError as e:
        raise SecondaryUnavailable("外部 AI の API キーが正しくありません。設定で入れ直してください") from e
    except anthropic.PermissionDeniedError as e:
        raise SecondaryUnavailable("この API キーでは外部 AI を使えません（権限）") from e
    except anthropic.NotFoundError as e:
        raise SecondaryUnavailable(f"外部 AI のモデル {model} が見つかりません。設定のモデル名を確かめてください") from e
    except anthropic.RateLimitError as e:
        raise SecondaryUnavailable("外部 AI が混み合っています。しばらくしてからやり直してください") from e
    except anthropic.APIStatusError as e:
        raise SecondaryUnavailable(f"外部 AI がエラーを返しました（{e.status_code}）") from e
    except anthropic.APIConnectionError as e:
        raise SecondaryUnavailable("外部 AI につながりません（ネットワーク・プロキシの設定を確かめてください）") from e
    if resp.stop_reason != "end_turn":   # 断られた・途中で切れた: この回の答えは使わない
        log.warning("外部 AI の答えを使わない: stop_reason=%s", resp.stop_reason)
        return None
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        log.warning("外部 AI の答えが JSON でない")
        return None


class ClaudeReader:
    """Claude の画像入力で読む。1 回の問い合わせに最大 chunk 欄。順番を変えて votes 回聞き、すべて同じ答えの欄だけ採用する。"""

    def __init__(self, client, model: str = DEFAULT_MODEL, votes: int = 2, chunk: int = 40):
        self.client, self.model, self.votes, self.chunk = client, model, votes, chunk
        self.name = f"claude:{model}"[:32]

    def read_many(self, cells: list[np.ndarray]) -> list[str | None]:
        out: list[str | None] = []
        for i in range(0, len(cells), self.chunk):
            part = cells[i:i + self.chunk]
            images = [_png(c) for c in part]
            answers = []
            for v in range(self.votes):
                order = list(range(len(part)))
                if v % 2:
                    order.reverse()   # 2 回目は順番を変える（前後の欄に引きずられた答えを弾く）
                got = self._ask([images[k] for k in order])
                answers.append({order[n]: lab for n, lab in got.items()})
            for k in range(len(part)):
                labs = {a.get(k) for a in answers}
                out.append(labs.pop() if len(labs) == 1 and None not in labs else None)
        return out

    def _ask(self, images: list[str]) -> dict[int, str]:
        """欄の画像の並び → {並びの番号: 分類}。答えが不完全なら、その欄は含めない。"""
        content = []
        for n, img in enumerate(images, 1):
            content.append({"type": "text", "text": f"欄 {n}"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img}})
        content.append({"type": "text", "text": f"欄 1〜{len(images)} をすべて分類し、id に欄の番号を入れてください。"})
        data = ask_json(self.client, self.model, SYSTEM, content, SCHEMA)
        if data is None:
            return {}
        got = {}
        for c in data.get("cells", []):
            n, lab = c.get("id"), c.get("label")
            if isinstance(n, int) and 1 <= n <= len(images) and lab in CLASSES:
                got[n - 1] = lab
        return got


# ---------------------------------------------------------------------------
# 鍵（Windows の資格情報マネージャー）と、読取の用意
# ---------------------------------------------------------------------------

def get_key() -> str | None:
    try:
        import keyring
        return keyring.get_password(KEY_SERVICE, KEY_USER)
    except Exception:  # noqa: BLE001  資格情報マネージャーがない環境（開発用の Linux など）
        return None


def set_key(key: str) -> None:
    """API キーを資格情報マネージャーに保存する（空なら消す）。DB や設定ファイルには書かない。"""
    import keyring
    if key:
        keyring.set_password(KEY_SERVICE, KEY_USER, key)
    else:
        try:
            keyring.delete_password(KEY_SERVICE, KEY_USER)
        except keyring.errors.PasswordDeleteError:
            pass


def has_key() -> bool:
    return bool(get_key() or os.environ.get("ANTHROPIC_API_KEY"))


def make_client(timeout: float = 60.0):
    """Anthropic のクライアント。鍵は資格情報マネージャー、なければ環境変数 ANTHROPIC_API_KEY。"""
    import anthropic
    key = get_key()
    if not key and not os.environ.get("ANTHROPIC_API_KEY"):
        raise SecondaryUnavailable("外部 AI の API キーが設定されていません")
    return anthropic.Anthropic(api_key=key, timeout=timeout, max_retries=2) if key else anthropic.Anthropic(timeout=timeout, max_retries=2)


def claude_reader(model: str = DEFAULT_MODEL) -> ClaudeReader:
    return ClaudeReader(make_client(), model)

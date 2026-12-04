"""同一問題のグループ（要件 F-602）。年度をまたいで同じ内容の問題を、本文の文字の並びの近さで見つける。

本文（問題文と選択肢）を正規化して 4 文字ずつの集合にし、MinHash で候補を絞ってから、
集合の重なり（Jaccard 係数）が THRESHOLD 以上なら同じグループにする。数値だけを変えた類題は
選択肢の数値も変わるので、重なりが下がって別のグループになる。
"""

from __future__ import annotations

import re
import unicodedata
import zlib

import numpy as np

THRESHOLD = 0.8
MIN_CHARS = 30          # これより短い本文（図だけの問題など）は判定しない
N_HASH, BANDS = 64, 16  # 64 個のハッシュを 16 組 × 4 に分けて候補を探す
_P = (1 << 61) - 1
_rng = np.random.default_rng(20261204)
_A = _rng.integers(1, _P, N_HASH, dtype=np.uint64)
_B = _rng.integers(0, _P, N_HASH, dtype=np.uint64)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"^\s*問\s*\d+", "", t)            # 問番号は除く
    return re.sub(r"[\s、。，．,.・「」『』（）()〔〕\[\]:：;；]", "", t)


def shingles(text: str, k: int = 4) -> set[str]:
    t = normalize(text)
    return {t[i:i + k] for i in range(max(0, len(t) - k + 1))} if len(t) >= MIN_CHARS else set()


def signature(sh: set[str]) -> np.ndarray:
    h = np.array([zlib.crc32(s.encode()) for s in sh], dtype=np.uint64)
    # (a*h + b) mod p を各ハッシュについて計算し、最小値をとる（オーバーフローを避けるため 32bit に落とす）
    v = (np.outer(_A & 0xFFFFFFFF, h) + (_B & 0xFFFFFFFF)[:, None]) % np.uint64(4294967311)
    return v.min(axis=1)


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def groups(items: list[tuple[str, str]], order: list[str] | None = None) -> dict[str, str]:
    """[(id, 本文)] → {id: グループ id}。グループ id はグループの中で order の最初（古い年度）の id。"""
    rank = {qid: i for i, qid in enumerate(order or [i for i, _ in items])}
    sh = {qid: shingles(text) for qid, text in items}
    parent = {qid: qid for qid, _ in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    buckets: dict[tuple, list[str]] = {}
    rows = N_HASH // BANDS
    for qid, s in sh.items():
        if not s:
            continue
        sig = signature(s)
        for b in range(BANDS):
            buckets.setdefault((b, tuple(sig[b * rows:(b + 1) * rows].tolist())), []).append(qid)
    seen = set()
    for ids in buckets.values():
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = ids[i], ids[j]
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                if find(a) != find(b) and jaccard(sh[a], sh[b]) >= THRESHOLD:
                    ra, rb = find(a), find(b)
                    if rank.get(ra, 0) <= rank.get(rb, 0):
                        parent[rb] = ra
                    else:
                        parent[ra] = rb
    return {qid: find(qid) for qid, _ in items}

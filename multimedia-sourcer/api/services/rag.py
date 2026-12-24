import hashlib
import re
from typing import List, Tuple

EMBED_DIM = 8


def _vec(t: str) -> List[float]:
    """Placeholder embedding: a hash, so it matches identical text only, not meaning."""
    h = hashlib.sha256(t.encode()).digest()
    vals = [h[i] / 255.0 for i in range(EMBED_DIM)]
    s = sum(vals) or 1.0
    return [v / s for v in vals]


def _units(text: str, max_chars: int):
    """Sentences and lines, with anything longer than max_chars split at spaces."""
    for unit in re.split(r"(?<=[.!?])\s+|\s*[\r\n]+\s*", text.strip()):
        while len(unit) > max_chars:
            cut = unit.rfind(" ", 1, max_chars)
            cut = cut if cut > 0 else max_chars
            yield unit[:cut].strip()
            unit = unit[cut:].strip()
        if unit:
            yield unit


def chunk_text(text: str, max_chars: int = 300) -> List[str]:
    """Pack whole sentences into chunks, one per line, so a claim never spans two chunks."""
    chunks, cur = [], ""
    for unit in _units(text or "", max_chars):
        if cur and len(cur) + 1 + len(unit) > max_chars:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n{unit}" if cur else unit
    if cur:
        chunks.append(cur)
    return chunks


def embed_chunks(chunks: List[str]) -> List[List[float]]:
    return [_vec(c) for c in chunks]


def nearest_k(q: str, items: List[Tuple[str, List[float]]], k: int = 3):
    v = _vec(q)
    scored = [(t, sum(a * b for a, b in zip(v, x))) for t, x in items]
    return sorted(scored, key=lambda x: x[1], reverse=True)[:k]

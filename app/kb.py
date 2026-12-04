"""Policy knowledge base: markdown docs split into sections, searched with BM25."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"

STOP = set("a an the is are was be to of in on for and or with my i me can do does what how when it this that you your we our".split())
WORD_RE = re.compile(r"[a-z0-9$]+")


def tokenize(text: str) -> list[str]:
    out = []
    for w in WORD_RE.findall(text.lower()):
        if w in STOP:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


@dataclass
class Chunk:
    id: str  # e.g. "returns-and-refunds#refund-window"
    title: str
    text: str


def load_chunks(directory: Path = KNOWLEDGE_DIR) -> list[Chunk]:
    chunks = []
    for path in sorted(directory.glob("*.md")):
        doc = path.stem
        doc_title = ""
        section, lines = None, []

        def flush():
            if section and lines:
                slug = re.sub(r"[^a-z0-9]+", "-", section.lower()).strip("-")
                chunks.append(Chunk(f"{doc}#{slug}", f"{doc_title}: {section}", " ".join(lines).strip()))

        for line in path.read_text().splitlines():
            if line.startswith("# "):
                doc_title = line[2:].strip()
            elif line.startswith("## "):
                flush()
                section, lines = line[3:].strip(), []
            elif line.strip():
                lines.append(line.strip())
        flush()
    return chunks


class BM25:
    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(c.title + " " + c.text)) for c in chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg_len = sum(self.lengths) / max(1, len(self.lengths))
        df = Counter(term for d in self.docs for term in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def search(self, query: str, k: int = 3) -> list[tuple[Chunk, float]]:
        terms = tokenize(query)
        scored = []
        for chunk, tf, length in zip(self.chunks, self.docs, self.lengths):
            score = 0.0
            for t in terms:
                if t not in tf:
                    continue
                f = tf[t]
                score += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg_len))
            if score > 0:
                scored.append((chunk, score))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:k]


_index: BM25 | None = None


def index() -> BM25:
    global _index
    if _index is None:
        _index = BM25(load_chunks())
    return _index


def format_sources(results: list[tuple[Chunk, float]]) -> str:
    return "\n\n".join(f"[{c.id}] {c.title}\n{c.text}" for c, _ in results)

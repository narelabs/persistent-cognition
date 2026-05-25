from __future__ import annotations

import math
from collections import Counter

from persistent_cognition.embedding import cosine, tokenize
from persistent_cognition.models import MemorySegment


class BM25Index:
    """Pure-Python BM25 over segment text. Lexical recall channel for hybrid search."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._ids: list[str] = []
        self._docs: list[list[str]] = []
        self._doc_len: list[int] = []
        self._avg_len: float = 0.0
        self._df: Counter[str] = Counter()
        self._tf: list[Counter[str]] = []
        self._n: int = 0

    def rebuild(self, segments: dict[str, MemorySegment]) -> None:
        self._ids = []
        self._docs = []
        self._doc_len = []
        self._tf = []
        self._df = Counter()

        for seg_id, seg in segments.items():
            tokens = tokenize(f"{seg.description}\n{seg.text}")
            self._ids.append(seg_id)
            self._docs.append(tokens)
            self._doc_len.append(len(tokens))
            tf = Counter(tokens)
            self._tf.append(tf)
            for term in tf.keys():
                self._df[term] += 1

        self._n = len(self._ids)
        self._avg_len = (sum(self._doc_len) / self._n) if self._n else 0.0

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        if self._n == 0:
            return []
        q_tokens = [t for t in tokenize(query) if t]
        if not q_tokens:
            return []
        scores: list[float] = [0.0] * self._n
        for term in q_tokens:
            df = self._df.get(term, 0)
            if df == 0:
                continue
            idf = math.log(1 + (self._n - df + 0.5) / (df + 0.5))
            for i, tf in enumerate(self._tf):
                f = tf.get(term, 0)
                if f == 0:
                    continue
                dl = self._doc_len[i] or 1
                norm = 1 - self.b + self.b * (dl / (self._avg_len or 1))
                scores[i] += idf * (f * (self.k1 + 1)) / (f + self.k1 * norm)

        ranked = sorted(zip(self._ids, scores), key=lambda x: x[1], reverse=True)
        # normalize to [0, 1] using max for fusion
        top = ranked[: max(0, k)]
        if not top:
            return []
        max_score = max(s for _, s in top) or 1.0
        return [(sid, s / max_score) for sid, s in top if s > 0]

    @property
    def size(self) -> int:
        return self._n


class SegmentIndex:
    """Hybrid recall: dense cosine over embeddings + sparse BM25 over text.

    Uses numpy for batched cosine when available; falls back to pure python.
    """

    def __init__(self) -> None:
        self._ids: list[str] = []
        self._vectors: list[list[float]] = []
        self._matrix = None  # numpy array if numpy is available
        self._np = None
        try:
            import numpy as np  # type: ignore
            self._np = np
        except ImportError:
            self._np = None
        self.bm25 = BM25Index()

    def rebuild(self, segments: dict[str, MemorySegment]) -> None:
        self._ids = list(segments.keys())
        self._vectors = [segments[i].embedding for i in self._ids]
        if self._np is not None and self._vectors:
            self._matrix = self._np.asarray(self._vectors, dtype="float32")
        else:
            self._matrix = None
        self.bm25.rebuild(segments)

    def search_dense(self, query_embedding: list[float], k: int) -> list[tuple[str, float]]:
        if not self._ids:
            return []
        if self._np is not None and self._matrix is not None:
            q = self._np.asarray(query_embedding, dtype="float32")
            if q.shape[0] != self._matrix.shape[1]:
                # dim mismatch — fall back to scalar
                return self._search_dense_scalar(query_embedding, k)
            scores = self._matrix @ q
            idx = self._np.argsort(-scores)[: max(0, k)]
            return [(self._ids[int(i)], float(scores[int(i)])) for i in idx]
        return self._search_dense_scalar(query_embedding, k)

    def _search_dense_scalar(self, query_embedding: list[float], k: int) -> list[tuple[str, float]]:
        scored = [
            (sid, cosine(query_embedding, emb))
            for sid, emb in zip(self._ids, self._vectors)
        ]
        scored.sort(reverse=True, key=lambda item: item[1])
        return scored[: max(0, k)]

    def search(self, query_embedding: list[float], k: int) -> list[tuple[str, float]]:
        # backward-compatible: dense only
        return self.search_dense(query_embedding, k)

    def search_hybrid(
        self,
        query: str,
        query_embedding: list[float],
        k: int,
        alpha: float = 0.6,
    ) -> list[tuple[str, float]]:
        """Reciprocal rank + score fusion of dense and BM25.

        alpha weights dense (semantic) vs sparse (lexical). 0.6 tilts toward semantic.
        """
        pool = max(k * 4, 32)
        dense = self.search_dense(query_embedding, pool)
        sparse = self.bm25.search(query, pool)

        scores: dict[str, float] = {}
        # normalize dense to [0,1] using top score
        if dense:
            dmax = max(s for _, s in dense) or 1.0
            for sid, s in dense:
                scores[sid] = scores.get(sid, 0.0) + alpha * (s / dmax if dmax > 0 else 0.0)
        for sid, s in sparse:
            scores[sid] = scores.get(sid, 0.0) + (1 - alpha) * s

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        return ranked[: max(0, k)]

    @property
    def size(self) -> int:
        return len(self._ids)

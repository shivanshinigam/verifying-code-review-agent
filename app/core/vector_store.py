"""Hybrid retrieval: dense vector search (semantic) + BM25 (keyword/exact-term match),
merged with reciprocal rank fusion, then re-ranked with a cross-encoder for precision.
Generic over any object with `chunk_id` and `text` attributes plus a `metadata` dict —
used here for CodeChunk (function/class-level code units) instead of document clauses."""
from __future__ import annotations
import os
from typing import Any, Protocol

import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder, SentenceTransformer

_embedder = None
_reranker = None


class IndexableChunk(Protocol):
    chunk_id: str
    text: str


def get_embedder() -> SentenceTransformer:
    global _embedder
    if _embedder is None:
        model_name = os.environ.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
        _embedder = SentenceTransformer(model_name)
    return _embedder


def get_reranker() -> CrossEncoder:
    # Cross-encoders score a (query, passage) pair directly instead of comparing two
    # independently-embedded vectors, so they catch relevance that bi-encoder cosine
    # similarity misses (e.g. a query about "input validation" matching a function
    # named `sanitize_user_payload` with no literal word overlap).
    global _reranker
    if _reranker is None:
        model_name = os.environ.get("RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        _reranker = CrossEncoder(model_name)
    return _reranker


class CodeIndex:
    """One index per repo/PR review session."""

    def __init__(self, collection_name: str, persist_dir: str = "chroma_db"):
        self.client = chromadb.PersistentClient(path=persist_dir)
        if collection_name in [c.name for c in self.client.list_collections()]:
            self.client.delete_collection(collection_name)
        self.collection = self.client.create_collection(collection_name)
        self.chunks: list[IndexableChunk] = []
        self._bm25: BM25Okapi | None = None

    def add_chunks(self, chunks: list[IndexableChunk]):
        self.chunks = chunks
        if not chunks:
            return
        embedder = get_embedder()
        embeddings = embedder.encode([c.text for c in chunks]).tolist()
        self.collection.add(
            ids=[c.chunk_id for c in chunks],
            embeddings=embeddings,
            documents=[c.text for c in chunks],
        )
        tokenized = [c.text.lower().split() for c in chunks]
        self._bm25 = BM25Okapi(tokenized)

    def search(self, query: str, top_k: int = 6) -> list[dict[str, Any]]:
        if not self.chunks:
            return []

        embedder = get_embedder()
        query_emb = embedder.encode([query]).tolist()
        vector_results = self.collection.query(query_embeddings=query_emb, n_results=min(top_k * 3, len(self.chunks)))
        vector_ids = vector_results["ids"][0]
        vector_ranks = {cid: rank for rank, cid in enumerate(vector_ids)}

        bm25_scores = self._bm25.get_scores(query.lower().split())
        # A BM25 score of 0 means none of the query terms appear in that chunk at all —
        # ranking it anyway would let keyword noise outvote a correct semantic match.
        bm25_ranked = [
            i for i in sorted(range(len(self.chunks)), key=lambda i: bm25_scores[i], reverse=True)
            if bm25_scores[i] > 0
        ][: top_k * 3]
        bm25_ids = [self.chunks[i].chunk_id for i in bm25_ranked]
        bm25_ranks = {cid: rank for rank, cid in enumerate(bm25_ids)}

        # Reciprocal rank fusion. Vector search is weighted higher than BM25 because on
        # small per-repo corpora BM25's IDF statistics are unreliable — it exists mainly
        # to rescue exact-term matches (a specific variable/function name) that embeddings
        # sometimes miss, not to compete with semantic search on every query.
        all_ids = set(vector_ranks) | set(bm25_ranks)
        fused_scores = {}
        k = 60
        vector_weight, bm25_weight = 1.0, 0.4
        for cid in all_ids:
            score = 0.0
            if cid in vector_ranks:
                score += vector_weight / (k + vector_ranks[cid])
            if cid in bm25_ranks:
                score += bm25_weight / (k + bm25_ranks[cid])
            fused_scores[cid] = score

        # Fusion gives a broad, recall-oriented candidate pool; the cross-encoder then
        # re-ranks those candidates for precision before truncating to top_k.
        candidate_ids = sorted(fused_scores, key=fused_scores.get, reverse=True)[: max(top_k * 3, 10)]
        chunk_by_id = {c.chunk_id: c for c in self.chunks}
        candidates = [chunk_by_id[cid] for cid in candidate_ids if cid in chunk_by_id]
        if not candidates:
            return []

        reranker = get_reranker()
        pairs = [[query, c.text] for c in candidates]
        rerank_scores = reranker.predict(pairs)
        ranked = sorted(zip(candidates, rerank_scores), key=lambda x: x[1], reverse=True)[:top_k]

        return [{"chunk": c, "score": float(score)} for c, score in ranked]

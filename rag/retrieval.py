"""Semantic retrieval with metadata filtering and a similarity threshold.

The vector index is stored in the database as JSON embeddings and scored with
numpy.  This is suitable for the small, curated knowledge base of this
project; the module boundary makes it replaceable with FAISS/Chroma/pgvector
without touching the answer service.
"""

from dataclasses import dataclass

import numpy as np
from django.conf import settings

from .embeddings import embed_query
from .models import KnowledgeChunk


@dataclass
class RetrievedPassage:
    chunk: KnowledgeChunk
    score: float

    @property
    def title(self):
        return self.chunk.document.title

    @property
    def version(self):
        return self.chunk.version.version

    @property
    def source(self):
        return self.chunk.document.source

    def to_source(self):
        return {
            'document_id': self.chunk.document_id,
            'title': self.title,
            'version': self.version,
            'source': self.source,
            'passage': self.chunk.text[:700],
            'score': round(self.score, 4),
        }


def retrieve(question, *, top_k=None, doc_types=None, min_score=None):
    """Return the best matching passages, best first."""
    question = (question or '').strip()
    if not question:
        return []

    top_k = top_k or settings.RAG_TOP_K
    min_score = settings.RAG_MIN_SCORE if min_score is None else min_score

    query = np.asarray(embed_query(question), dtype=np.float32)
    if not query.any():
        return []

    chunks = KnowledgeChunk.objects.filter(
        document__is_active=True, version__is_current=True
    ).select_related('document', 'version')
    if doc_types:
        chunks = chunks.filter(document__doc_type__in=doc_types)

    scored = []
    for chunk in chunks.iterator():
        if not chunk.embedding:
            continue
        vector = np.asarray(chunk.embedding, dtype=np.float32)
        if vector.shape != query.shape:
            continue
        score = float(np.dot(query, vector))
        if score >= min_score:
            scored.append(RetrievedPassage(chunk=chunk, score=score))

    scored.sort(key=lambda passage: passage.score, reverse=True)
    return scored[:top_k]


def knowledge_summary():
    return {
        'documents': KnowledgeChunk.objects.filter(
            document__is_active=True, version__is_current=True
        ).values('document').distinct().count(),
        'chunks': KnowledgeChunk.objects.filter(
            document__is_active=True, version__is_current=True
        ).count(),
    }

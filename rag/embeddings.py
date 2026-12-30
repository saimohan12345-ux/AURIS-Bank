"""Replaceable embedding providers.

Default: a deterministic hashing vectoriser (no model download, no API key).
Optional: ``sentence-transformers`` when installed and configured.  Swap the
provider in settings and re-run the ingestion command.
"""

import hashlib
import math
import re
from collections import Counter
from functools import lru_cache

import numpy as np
from django.conf import settings

STOPWORDS = {
    'a', 'an', 'the', 'and', 'or', 'but', 'if', 'then', 'than', 'so', 'to', 'of',
    'in', 'on', 'for', 'with', 'at', 'by', 'from', 'as', 'is', 'are', 'was',
    'were', 'be', 'been', 'being', 'do', 'does', 'did', 'have', 'has', 'had',
    'i', 'me', 'my', 'we', 'our', 'you', 'your', 'he', 'she', 'it', 'they',
    'this', 'that', 'these', 'those', 'what', 'which', 'who', 'whom', 'how',
    'when', 'where', 'why', 'can', 'could', 'will', 'would', 'should', 'may',
    'might', 'must', 'about', 'into', 'over', 'under', 'there', 'their', 'am',
}


def tokenize(text):
    words = re.findall(r'[a-z0-9]+', str(text or '').lower())
    tokens = [word for word in words if word not in STOPWORDS and len(word) > 1]
    bigrams = [f'{first}~{second}' for first, second in zip(tokens, tokens[1:])]
    return tokens + bigrams


class HashingEmbedder:
    """Signed feature hashing over unigrams and bigrams."""

    name = 'hashing'

    def __init__(self, dim=None):
        self.dim = int(dim or settings.EMBEDDING_DIM)

    def embed(self, texts):
        vectors = []
        for text in texts:
            counts = Counter(tokenize(text))
            vector = np.zeros(self.dim, dtype=np.float32)
            for token, count in counts.items():
                digest = hashlib.md5(token.encode('utf-8')).digest()
                index = int.from_bytes(digest[:4], 'little') % self.dim
                sign = 1.0 if digest[4] % 2 == 0 else -1.0
                vector[index] += sign * (1.0 + math.log(count))
            norm = float(np.linalg.norm(vector))
            if norm:
                vector /= norm
            vectors.append(vector.tolist())
        return vectors


class SentenceTransformerEmbedder:
    name = 'sentence-transformers'

    def __init__(self, model_name):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.dim = int(self.model.get_sentence_embedding_dimension())

    def embed(self, texts):
        vectors = self.model.encode(list(texts), normalize_embeddings=True)
        return [vector.tolist() for vector in vectors]


@lru_cache(maxsize=4)
def _build_embedder(provider, model_name, dim):
    if provider == 'sentence-transformers' and model_name:
        try:
            return SentenceTransformerEmbedder(model_name)
        except Exception:
            # Fall back safely rather than breaking the assistant.
            return HashingEmbedder(dim)
    return HashingEmbedder(dim)


def get_embedder():
    return _build_embedder(
        settings.EMBEDDING_PROVIDER, settings.EMBEDDING_MODEL, settings.EMBEDDING_DIM
    )


def embed_texts(texts):
    return get_embedder().embed(list(texts))


def embed_query(text):
    return get_embedder().embed([text])[0]

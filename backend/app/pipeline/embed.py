"""
Embedding generation for reference chunks.

Uses local FastEmbed (BAAI/bge-small-en-v1.5, 384-d) so RAG works without a paid
embedding API. Documented as an intentional stack tradeoff vs OpenAI text-embedding-3-small.
"""

from __future__ import annotations

import logging
from functools import lru_cache

logger = logging.getLogger(__name__)

# Must match Vector() dimension on reference_chunks.embedding
EMBEDDING_DIM = 384
FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    logger.info("Loading FastEmbed model %s", FASTEMBED_MODEL)
    return TextEmbedding(model_name=FASTEMBED_MODEL)


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model = _model()
    vectors = list(model.embed(texts))
    out: list[list[float]] = []
    for vec in vectors:
        arr = list(map(float, vec))
        if len(arr) != EMBEDDING_DIM:
            raise RuntimeError(
                f"Unexpected embedding dim {len(arr)}; expected {EMBEDDING_DIM}"
            )
        out.append(arr)
    return out


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]

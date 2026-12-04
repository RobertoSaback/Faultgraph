"""Embedding and reranking models that run on the local CPU.

Needs the optional `models` extra. Import this module only where models are wanted.
"""

import threading

import numpy as np
from sentence_transformers import CrossEncoder, SentenceTransformer

from faultgraph.retrieval.contracts import Vector

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

# One inference at a time per process. Each call already uses every thread the process is
# allowed, so concurrent calls only fight over the same cores: measured on two cores, four
# concurrent searches took 9 s each instead of 0.5 s. Waiting in line is faster.
_INFERENCE = threading.Lock()


class SentenceTransformerEmbedder:
    def __init__(self, model_id: str, revision: str, query_prefix: str = "") -> None:
        self.model_id = model_id
        self.revision = revision
        self.query_prefix = query_prefix
        self._model = SentenceTransformer(
            model_id, revision=revision, device="cpu", trust_remote_code=False
        )
        self.dimension = int(self._model.get_embedding_dimension() or 0)
        self.max_tokens = int(self._model.max_seq_length or 0)

    def encode_documents(self, texts: list[str]) -> Vector:
        with _INFERENCE:
            vectors = self._model.encode(
                texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False
            )
        return np.asarray(vectors, dtype=np.float32)

    def encode_query(self, text: str) -> Vector:
        with _INFERENCE:
            vector = self._model.encode(
                [self.query_prefix + text], normalize_embeddings=True, show_progress_bar=False
            )
        return np.asarray(vector[0], dtype=np.float32)

    def count_tokens(self, text: str) -> int:
        return len(self._model.tokenizer(text, truncation=False)["input_ids"])


class CrossEncoderReranker:
    def __init__(self, model_id: str, revision: str) -> None:
        self.model_id = model_id
        self.revision = revision
        self._model = CrossEncoder(
            model_id, revision=revision, device="cpu", trust_remote_code=False
        )

    def score(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        with _INFERENCE:
            scores = self._model.predict(
                [(query, text) for text in texts], batch_size=8, show_progress_bar=False
            )
        return [float(score) for score in scores]

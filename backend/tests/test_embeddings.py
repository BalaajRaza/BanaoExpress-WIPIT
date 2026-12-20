import pytest
import numpy as np
from app.core.embeddings import (
    vector_to_blob,
    blob_to_vector,
    cosine_similarity,
    CandidateTask,
    EmbeddingEngine,
    ScoredCandidate
)


def test_vector_blob_roundtrip():
    original = [0.123, -0.456, 0.789, 0.0]
    blob = vector_to_blob(original)
    recovered = blob_to_vector(blob)

    assert recovered.shape == (4,)
    assert np.allclose(original, recovered, atol=1e-5)


def test_cosine_similarity_identical():
    v1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    v2 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    assert pytest.approx(cosine_similarity(v1, v2), 0.001) == 1.0


def test_cosine_similarity_orthogonal():
    v1 = np.array([1.0, 0.0], dtype=np.float32)
    v2 = np.array([0.0, 1.0], dtype=np.float32)
    assert pytest.approx(cosine_similarity(v1, v2), 0.001) == 0.0


def test_cosine_similarity_opposite():
    v1 = np.array([1.0, 2.0], dtype=np.float32)
    v2 = np.array([-1.0, -2.0], dtype=np.float32)
    assert pytest.approx(cosine_similarity(v1, v2), 0.001) == -1.0


def test_cosine_similarity_empty():
    v1 = np.array([], dtype=np.float32)
    v2 = np.array([1.0], dtype=np.float32)
    assert cosine_similarity(v1, v2) == 0.0


class DummyEmbeddingEngine(EmbeddingEngine):
    """Subclass that generates deterministic mock embeddings for testing ranking logic."""
    def embed_text(self, text: str) -> np.ndarray:
        text_lower = text.lower()
        if "auth" in text_lower or "jwt" in text_lower:
            return np.array([1.0, 0.0, 0.0], dtype=np.float32)
        elif "ui" in text_lower or "login form" in text_lower or "react" in text_lower:
            return np.array([0.0, 1.0, 0.0], dtype=np.float32)
        elif "database" in text_lower or "sql" in text_lower:
            return np.array([0.0, 0.0, 1.0], dtype=np.float32)
        return np.array([0.5, 0.5, 0.5], dtype=np.float32)


def test_rank_candidates_semantic_matching():
    engine = DummyEmbeddingEngine()
    tasks = [
        CandidateTask(
            id="T1",
            title="Implement User API Authentication",
            description="JWT backend endpoints",
            assigned_to_email="david@team.com",
            embedding=vector_to_blob([1.0, 0.0, 0.0])
        ),
        CandidateTask(
            id="T2",
            title="Design React Login Page UI",
            description="Frontend form",
            assigned_to_email="ali@team.com",
            embedding=vector_to_blob([0.0, 1.0, 0.0])
        ),
        CandidateTask(
            id="T3",
            title="Database Schema Migration",
            description="PostgreSQL tables",
            assigned_to_email="david@team.com",
            embedding=vector_to_blob([0.0, 0.0, 1.0])
        ),
    ]

    # Query about JWT authentication by David
    ranked = engine.rank_candidates(
        query_text="Added JWT token verification logic",
        tasks=tasks,
        author_email="david@team.com",
        author_affinity_boost=0.10,
        top_k=3
    )

    assert len(ranked) >= 1
    assert ranked[0].task.id == "T1"
    assert ranked[0].author_boost_applied is True
    assert ranked[0].similarity_score == 1.0


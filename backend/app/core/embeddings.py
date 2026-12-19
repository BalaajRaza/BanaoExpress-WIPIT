import re
import logging
from typing import List, Tuple, Optional, Any, Dict
import numpy as np
from pydantic import BaseModel

from app.core.llm_client import OllamaClient, OllamaClientError

logger = logging.getLogger("wipit.embeddings")


class CandidateTask(BaseModel):
    id: str
    title: str
    description: Optional[str] = ""
    acceptance_criteria: List[str] = []
    status: str = "TO_DO"
    assigned_to_email: Optional[str] = None
    assigned_to_user_id: Optional[str] = None
    embedding: Optional[bytes] = None  # Stored float32 bytes in DB
    key: Optional[str] = None                      # "PAY-12" (explicit references in branch/message)
    expected_paths: List[str] = []                 # code areas the task is expected to touch
    ownership_paths: List[str] = []                # assignee's owned code areas (fallback for expected_paths)


class ScoredCandidate(BaseModel):
    task: CandidateTask
    similarity_score: float
    author_boost_applied: bool = False


def vector_to_blob(vector: List[float] | np.ndarray) -> bytes:
    """Serialize a vector of floats into raw binary bytes for SQLite BLOB storage."""
    arr = np.asarray(vector, dtype=np.float32)
    return arr.tobytes()


def blob_to_vector(blob: bytes) -> np.ndarray:
    """Deserialize binary bytes back into a 1D NumPy float32 vector."""
    if not blob:
        return np.array([], dtype=np.float32)
    return np.frombuffer(blob, dtype=np.float32)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Compute cosine similarity between two 1D NumPy vectors."""
    if a.size == 0 or b.size == 0 or a.shape != b.shape:
        return 0.0

    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    sim = float(np.dot(a, b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, sim))


class EmbeddingEngine:
    def __init__(self, llm_client: Optional[OllamaClient] = None):
        self.llm_client = llm_client or OllamaClient()

    def embed_text(self, text: str) -> np.ndarray:
        """Generate a normalized embedding vector for the given text."""
        raw_vec = self.llm_client.get_embedding(text)
        arr = np.asarray(raw_vec, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm > 0:
            arr = arr / norm
        return arr

    def embed_task(self, title: str, description: Optional[str] = "", criteria: Optional[List[str]] = None) -> bytes:
        """
        Generate embedding for a task representation (Title + Description + Criteria)
        and return as serialized binary BLOB for database storage.
        """
        crit_str = "; ".join(criteria) if criteria else ""
        text = f"{title}. {description or ''} {crit_str}".strip()
        vec = self.embed_text(text)
        return vector_to_blob(vec)

    def embed_tasks_batch(self, task_items: List[Dict[str, Any]]) -> List[bytes]:
        """
        Generate vector embeddings in batch for multiple tasks.
        Each item is expected to have 'title', optional 'description', and optional 'acceptance_criteria'.
        """
        if not task_items:
            return []

        texts = []
        for item in task_items:
            crit = item.get("acceptance_criteria") or []
            crit_str = "; ".join(crit) if isinstance(crit, list) else str(crit)
            t = f"{item.get('title', '')}. {item.get('description', '')} {crit_str}".strip()
            texts.append(t)

        try:
            raw_vecs = self.llm_client.get_embeddings_batch(texts)
            blobs = []
            for vec in raw_vecs:
                arr = np.asarray(vec, dtype=np.float32)
                norm = np.linalg.norm(arr)
                if norm > 0:
                    arr = arr / norm
                blobs.append(vector_to_blob(arr))
            return blobs
        except Exception as e:
            logger.warning(f"Batch embedding generation failed: {e}. Falling back to individual or deterministic pseudo-embeddings.")
            blobs = []
            for item in task_items:
                try:
                    blobs.append(
                        self.embed_task(
                            item.get("title", ""),
                            item.get("description", ""),
                            item.get("acceptance_criteria")
                        )
                    )
                except Exception:
                    words = (item.get("title", "") or "task").split()
                    h = [float(abs(hash(w)) % 1000) / 1000.0 for w in words] or [0.1]
                    vec = np.pad(np.asarray(h, dtype=np.float32), (0, max(0, 128 - len(h))))[:128]
                    norm = np.linalg.norm(vec)
                    if norm > 0:
                        vec = vec / norm
                    blobs.append(vector_to_blob(vec))
            return blobs

    def rank_candidates(
        self,
        query_text: str,
        tasks: List[CandidateTask],
        author_email: Optional[str] = None,
        author_affinity_boost: float = 0.10,
        top_k: int = 3,
        min_threshold: float = 0.30,
        author_user_id: Optional[str] = None
    ) -> List[ScoredCandidate]:
        """
        Stage 1 Vector Pre-filter:
        Computes cosine similarity between query text (diff intent summary) and active tasks.
        Applies author affinity boost if task is assigned to the commit's author.
        Returns top-K candidate tasks exceeding min_threshold.
        """
        if not tasks:
            return []

        try:
            query_vec = self.embed_text(query_text)
        except (OllamaClientError, Exception) as e:
            logger.warning(f"Embedding generation failed: {e}. Falling back to lexical keyword matching.")
            return self._lexical_fallback(query_text, tasks, author_email, author_affinity_boost, top_k, author_user_id=author_user_id)

        scored: List[ScoredCandidate] = []

        for task in tasks:
            if not task.embedding:
                # If task doesn't have an embedding cached, generate and cache in memory
                task_vec = self.embed_text(f"{task.title}. {task.description or ''}")
            else:
                task_vec = blob_to_vector(task.embedding)

            sim = cosine_similarity(query_vec, task_vec)

            # Apply author affinity boost (matched by resolved user_id or email)
            author_boost = False
            matches_user = bool(author_user_id and task.assigned_to_user_id and author_user_id == task.assigned_to_user_id)
            matches_email = bool(author_email and task.assigned_to_email and author_email.lower().strip() == task.assigned_to_email.lower().strip())
            if matches_user or matches_email:
                sim = min(1.0, sim + author_affinity_boost)
                author_boost = True

            if sim >= min_threshold:
                scored.append(
                    ScoredCandidate(
                        task=task,
                        similarity_score=round(sim, 4),
                        author_boost_applied=author_boost
                    )
                )

        scored.sort(key=lambda x: x.similarity_score, reverse=True)
        return scored[:top_k]

    def _lexical_fallback(
        self,
        query_text: str,
        tasks: List[CandidateTask],
        author_email: Optional[str],
        author_affinity_boost: float,
        top_k: int,
        author_user_id: Optional[str] = None
    ) -> List[ScoredCandidate]:
        """
        Robust domain-aware lexical keyword fallback when local embedding model is unavailable.
        Uses stopword-filtered token overlap, domain key weighting, and author affinity.
        """
        stopwords = {
            "and", "the", "a", "an", "in", "on", "at", "to", "for", "of", "with",
            "is", "as", "by", "from", "scope", "tags", "entities", "intent", "touches",
            "files", "including", "add", "added", "update", "part"
        }
        query_tokens = set(re.findall(r"[a-z0-9_\-]+", query_text.lower())) - stopwords

        scored: List[ScoredCandidate] = []
        for task in tasks:
            crit_text = " ".join(task.acceptance_criteria)
            task_full = f"{task.title} {task.description} {crit_text}".lower()
            task_tokens = set(re.findall(r"[a-z0-9_\-]+", task_full)) - stopwords

            intersection = query_tokens.intersection(task_tokens)
            if not query_tokens or not task_tokens:
                sim = 0.0
            else:
                # Dice similarity coefficient
                dice = (2.0 * len(intersection)) / (len(query_tokens) + len(task_tokens))
                # Ratio of query tokens captured by this task
                query_capture = len(intersection) / len(query_tokens)
                sim = max(dice * 1.2, query_capture)
                sim = min(0.95, sim)

            author_boost = False
            matches_user = bool(author_user_id and task.assigned_to_user_id and author_user_id == task.assigned_to_user_id)
            matches_email = bool(author_email and task.assigned_to_email and author_email.lower().strip() == task.assigned_to_email.lower().strip())
            if matches_user or matches_email:
                sim = min(1.0, sim + author_affinity_boost)
                author_boost = True

            scored.append(
                ScoredCandidate(
                    task=task,
                    similarity_score=round(sim, 4),
                    author_boost_applied=author_boost
                )
            )

        scored.sort(key=lambda x: x.similarity_score, reverse=True)
        return scored[:top_k]


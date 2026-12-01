"""Permission-aware semantic index over normalized records (Qdrant local mode)."""

import hashlib
import json
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointIdsList,
    PointStruct,
    VectorParams,
)
from sentence_transformers import SentenceTransformer

from company_assistant.models import CompanyDocument, EmployeeContext, SearchResult
from company_assistant.retrieval import lexical_search
from company_assistant.security import filter_permitted

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
VECTOR_SIZE = 384
COLLECTION = "company"
INDEX_PATH = Path("data/index")
# Below this cosine score a hit is not evidence (Mars scored 0.09, real answers 0.47+).
MIN_SCORE = 0.3


@lru_cache(maxsize=1)
def _model() -> SentenceTransformer:
    return SentenceTransformer(EMBEDDING_MODEL)


def _embed(texts: list[str]) -> list[list[float]]:
    return _model().encode(texts, normalize_embeddings=True).tolist()


def _point_id(source_id: str) -> str:
    """Stable point ID: the same source always maps to the same point."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, source_id))


def _fingerprint(document: CompanyDocument) -> str:
    """Content hash: any change to text, roles or metadata changes it."""
    return hashlib.sha256(document.model_dump_json().encode()).hexdigest()


class SemanticIndex:
    """One Qdrant collection; one point per record (records are short, so no chunking)."""

    def __init__(self, path: Path = INDEX_PATH) -> None:
        self.manifest_path = path / "manifest.json"
        self.client = QdrantClient(path=str(path))  # local mode: files on disk, no server
        self._create_collection()

    def _create_collection(self) -> None:
        if not self.client.collection_exists(COLLECTION):
            self.client.create_collection(
                COLLECTION, vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE)
            )

    def _indexed_fingerprints(self) -> dict[str, str]:
        fingerprints: dict[str, str] = {}
        offset = None
        while True:
            points, offset = self.client.scroll(
                COLLECTION, with_payload=["fingerprint"], limit=256, offset=offset
            )
            fingerprints.update({str(p.id): p.payload["fingerprint"] for p in points})
            if offset is None:
                return fingerprints

    def sync(self, documents: Iterable[CompanyDocument]) -> dict[str, object]:
        """Add new, update changed and remove deleted records; rebuild fully if that fails."""

        documents = list(documents)
        try:
            indexed = self._indexed_fingerprints()
            current = {_point_id(d.source_id): d for d in documents}
            changed = [d for pid, d in current.items() if indexed.get(pid) != _fingerprint(d)]
            deleted = [pid for pid in indexed if pid not in current]
            self.upsert(changed)
            if deleted:
                self.client.delete(COLLECTION, points_selector=PointIdsList(points=deleted))
            added = sum(_point_id(d.source_id) not in indexed for d in changed)
            report: dict[str, object] = {
                "added": added,
                "updated": len(changed) - added,
                "deleted": len(deleted),
                "unchanged": len(documents) - len(changed),
            }
        except Exception as error:  # incremental sync broke: start again from the sources
            self.client.delete_collection(COLLECTION)
            self._create_collection()
            self.upsert(documents)
            report = {"rebuilt": True, "reason": type(error).__name__, "indexed": len(documents)}
        report["last_indexed"] = datetime.now(UTC).isoformat(timespec="seconds")
        self.manifest_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report

    def last_indexed(self) -> str | None:
        """When the index was last synchronized, for display in the interface."""
        if not self.manifest_path.exists():
            return None
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))["last_indexed"]

    def upsert(self, documents: Iterable[CompanyDocument]) -> None:
        documents = list(documents)
        if not documents:
            return
        vectors = _embed([f"{d.title}\n{d.content}" for d in documents])
        self.client.upsert(
            COLLECTION,
            points=[
                PointStruct(
                    id=_point_id(d.source_id),
                    vector=vector,
                    payload={
                        "source_id": d.source_id,
                        "roles": sorted(d.allowed_roles),
                        "status": str(d.metadata.get("status") or "current"),
                        "fingerprint": _fingerprint(d),
                        "document": d.model_dump(mode="json"),
                    },
                )
                for d, vector in zip(documents, vectors, strict=True)
            ],
        )

    def search(
        self,
        query: str,
        employee: EmployeeContext,
        limit: int = 4,
        min_score: float = MIN_SCORE,
        include_archived: bool = False,
    ) -> list[SearchResult]:
        # The role filter runs inside the query, so forbidden records never become candidates.
        must_not = [] if include_archived else [
            FieldCondition(key="status", match=MatchValue(value="archived"))
        ]
        hits = self.client.query_points(
            COLLECTION,
            query=_embed([query])[0],
            query_filter=Filter(
                must=[FieldCondition(key="roles", match=MatchAny(any=[employee.role]))],
                must_not=must_not,
            ),
            limit=limit,
            score_threshold=min_score,
        ).points
        documents = [CompanyDocument.model_validate(hit.payload["document"]) for hit in hits]
        # Recheck against the full record, so malformed payload metadata cannot bypass the filter.
        permitted = {d.source_id for d in filter_permitted(documents, employee)}
        return [
            SearchResult(document=document, score=hit.score)
            for hit, document in zip(hits, documents, strict=True)
            if document.source_id in permitted
        ]


# Hybrid: each side must pass its own evidence threshold, then ranks are fused (RRF).
LEXICAL_MIN_SCORE = 0.5  # at least half of the question's words; "Mars" matches only "the" (0.2)
RRF_K = 60  # common reciprocal-rank-fusion constant; dampens rank differences


def hybrid_search(
    query: str,
    documents: Iterable[CompanyDocument],
    employee: EmployeeContext,
    index: SemanticIndex,
    limit: int = 4,
) -> list[SearchResult]:
    """Fuse lexical and semantic results by rank, so different score scales never mix."""

    lexical = [
        result
        for result in lexical_search(query, documents, employee, limit=10)
        if result.score >= LEXICAL_MIN_SCORE and result.document.metadata.get("status") != "archived"
    ]
    semantic = index.search(query, employee, limit=10)
    fused: dict[str, tuple[CompanyDocument, float]] = {}
    for results in (lexical, semantic):
        for rank, result in enumerate(results, start=1):
            document, score = fused.get(result.document.source_id, (result.document, 0.0))
            fused[result.document.source_id] = (document, score + 1 / (RRF_K + rank))
    ranked = sorted(fused.values(), key=lambda pair: pair[1], reverse=True)[:limit]
    return [SearchResult(document=document, score=score) for document, score in ranked]

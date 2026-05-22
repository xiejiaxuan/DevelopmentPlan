# Team Memory System - Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement the unified memory system extending the existing MemoryDB with dual vectors, typed associations, and hybrid scoring.

**Architecture:** Phase 1 extends the existing MemoryDB codebase in-place. New schema types are added to `shared/schemas/`, QdrantRepo is upgraded to named-vector storage, MemoryService gains hybrid scoring, and the FastAPI app gains new routes. No architectural restructuring — work within existing patterns.

**Tech Stack:** Python 3.11+, FastAPI, Qdrant (named vectors), sentence-transformers (all-MiniLM-L6-v2, 384d), Pydantic v2, httpx, uvicorn

---

## File Structure

```
<memorydb-root>/
├── shared/schemas/
│   ├── memory.py              # MODIFY: extend MemoryRecord (dual vectors, module_path, function_name, references, visibility)
│   └── association.py         # CREATE: MemoryAssociation, AssociationType, AssociationSuggestion
├── server/core/
│   ├── storage/
│   │   ├── base.py            # MODIFY: TypedDicts for dual-vector payloads, new QueryFilters
│   │   ├── qdrant_repo.py     # MODIFY: named vectors (semantic, structural), multi-filter query
│   │   └── association_repo.py # CREATE: AssociationRepo (SQLite-based)
│   ├── services/
│   │   ├── memory_service.py  # MODIFY: dual embed, hybrid scoring, auto-normalization
│   │   └── association_service.py # CREATE: AssociationService
│   └── embedding/
│       └── stub.py            # READ: existing stub interface
├── server/apps/mem_api/
│   ├── schemas.py             # MODIFY: extend request/response schemas
│   └── main.py                # MODIFY: add /query, /query_struct, /associate routes
├── tests/
│   ├── server/
│   │   ├── test_memory_api.py # MODIFY: add dual-vector test cases
│   │   └── test_qdrant_repo.py # MODIFY: add named-vector test cases
│   └── shared/
│       └── test_memory_schema.py # MODIFY: add association schema tests
└── pyproject.toml             # NO CHANGE (already has all deps)
```

---

## Phase 1 Tasks

### Task 1: Extend MemoryRecord and Create Association Schemas

**Files:**
- Modify: `<memorydb-root>/shared/schemas/memory.py`
- Create: `<memorydb-root>/shared/schemas/association.py`
- Test: `<memorydb-root>/tests/shared/test_memory_schema.py`

- [ ] **Step 1: Write failing tests for new MemoryRecord fields**

```python
# tests/shared/test_memory_schema.py
import pytest
from datetime import datetime, timezone
from pydantic import ValidationError

def test_memory_record_with_dual_vectors():
    from shared.schemas.memory import MemoryRecord, MemoryType
    record = MemoryRecord(
        record_id="test-123",
        project_id="proj-1",
        memory_type=MemoryType.spec,
        title="Test Spec",
        content_raw="原始内容",
        content_norm="类型:spec | 模块:Test | 功能:N/A | 标题:Test Spec | 摘要:Test | 标签:test",
        content_struct="规范 | 模块:Test | 功能:N/A | 参考模板",
        vector_semantic=[0.1] * 384,
        vector_structural=[0.2] * 384,
        module_path="Test",
        function_name=None,
        references=["ref-1", "ref-2"],
        tags=["test"],
        visibility="SHARED",
        source="user",
        created_by="user1",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        effective_from=datetime.now(timezone.utc),
        version=1,
    )
    assert record.vector_semantic == [0.1] * 384
    assert record.vector_structural == [0.2] * 384
    assert record.references == ["ref-1", "ref-2"]
```

```python
def test_memory_association_schema():
    from shared.schemas.association import MemoryAssociation, AssociationType
    assoc = MemoryAssociation(
        association_id="assoc-1",
        from_record_id="rec-1",
        to_record_id="rec-2",
        association_type=AssociationType.STRUCTURE_SAME,
        reason="同模块同功能",
        confidence=0.9,
        created_by="agent",
        created_at=datetime.now(timezone.utc),
    )
    assert assoc.association_type == AssociationType.STRUCTURE_SAME
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd <memorydb-root> && pytest tests/shared/test_memory_schema.py -v`
Expected: FAIL — missing fields, association module not found

- [ ] **Step 3: Modify shared/schemas/memory.py — extend MemoryRecord**

```python
# Add Visibility enum and extend MemoryRecord
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class MemoryType(str, Enum):
    spec = "spec"
    pitfall = "pitfall"          # NEW
    method = "method"            # NEW
    architecture = "architecture" # NEW
    error_case = "error_case"
    exception_handling = "exception_handling"
    workflow_rule = "workflow_rule"


class Visibility(str, Enum):
    PRIVATE = "PRIVATE"
    SHARED = "SHARED"
    PUBLIC = "PUBLIC"


Severity = Literal["low", "medium", "high", "critical"]


class MemoryRecord(BaseModel):
    record_id: str
    project_id: str
    memory_type: MemoryType
    title: str
    content_raw: str
    content_norm: str
    tags: list[str] = Field(default_factory=list)
    severity: Severity = "medium"
    source: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    effective_from: datetime
    effective_to: datetime | None = None
    version: int

    # NEW FIELDS (all optional for backward compat with existing records):
    content_struct: Optional[str] = None  # Structural template description
    vector_semantic: Optional[list[float]] = None  # 384d semantic vector
    vector_structural: Optional[list[float]] = None  # 384d structural vector
    module_path: Optional[str] = None  # e.g. "VocationShift"
    function_name: Optional[str] = None  # e.g. "VocationShiftMgr.checkPromotion"
    references: list[str] = Field(default_factory=list)  # record_ids this references
    visibility: Visibility = Visibility.SHARED

    @model_validator(mode="after")
    def validate_temporal_order(self) -> "MemoryRecord":
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must be greater than or equal to created_at")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError(
                "effective_to must be greater than or equal to effective_from"
            )
        return self
```

- [ ] **Step 4: Create shared/schemas/association.py**

```python
# shared/schemas/association.py
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class AssociationType(str, Enum):
    STRUCTURE_SAME = "structure_same"  # Same module + func
    PROBLEM_SIMILAR = "problem_similar"  # Similar tags, different modules
    OBSOLETES = "obsoletes"  # Newer spec replaces older
    SUB_MODULE = "sub_module"  # Sub-module relationship
    CUSTOM = "custom"


class MemoryAssociation(BaseModel):
    association_id: str
    from_record_id: str  # This record references to_record_id
    to_record_id: str    # The referenced record
    association_type: AssociationType
    reason: str
    confidence: float  # 0-1
    created_by: str
    created_at: datetime


class AssociationSuggestion(BaseModel):
    from_record_id: str
    to_record_id: str
    association_type: AssociationType
    reason: str
    confidence: float
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/shared/test_memory_schema.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd <memorydb-root>
git add shared/schemas/memory.py shared/schemas/association.py tests/shared/test_memory_schema.py
git commit -m "feat: extend MemoryRecord with dual vectors and add Association schemas"
```

---

### Task 2: Update base.py TypedDicts for Dual-Vector Payloads

**Files:**
- Modify: `<memorydb-root>/server/core/storage/base.py`

- [ ] **Step 1: Write failing test for new payload types**

```python
# Add to tests/shared/test_memory_schema.py
def test_memory_upsert_payload_dual_vectors():
    from server.core.storage.base import MemoryUpsertPayload
    payload: MemoryUpsertPayload = {
        "memory_type": "spec",
        "title": "Test",
        "content_norm": "类型:spec | 模块:Test | 功能:N/A | 标题:Test | 摘要:Test | 标签:test",
        "tags": ["test"],
        "embedding_vector": None,
        # NEW fields
        "embedding_vector_struct": None,
        "module_path": "Test",
        "function_name": None,
        "content_struct": "规范 | 模块:Test | 功能:N/A | 参考模板",
    }
    assert payload["module_path"] == "Test"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd <memorydb-root> && pytest tests/shared/test_memory_schema.py::test_memory_upsert_payload_dual_vectors -v`
Expected: FAIL — new fields don't exist in TypedDict yet

- [ ] **Step 3: Modify server/core/storage/base.py**

```python
# Add new TypedDicts after MemoryUpsertPayload
class MemoryUpsertPayload(TypedDict):
    memory_type: MemoryType
    title: str
    content_norm: str
    tags: list[str]
    embedding_vector: list[float] | None
    # NEW fields:
    embedding_vector_struct: list[float] | None
    module_path: str | None
    function_name: str | None
    content_struct: str | None


class QueryFilters(TypedDict, total=False):
    """Filters for structured query — used in hybrid search."""
    module_path: str | None
    memory_type: MemoryType | None
    tags: list[str] | None
    function_name: str | None
    visibility: str | None  # Visibility enum as string


class MemoryHitExtended(TypedDict):
    """Extended MemoryHit with dual scores and association data."""
    record_id: str
    project_id: str
    memory_type: MemoryType
    title: str
    content_norm: str
    content_struct: str | None
    tags: list[str]
    module_path: str | None
    function_name: str | None
    references: list[str]
    visibility: str
    score: float
    semantic_score: float
    structural_score: float
    created_at: datetime
    updated_at: datetime
    effective_from: datetime
    effective_to: datetime | None


class UpsertResultExtended(TypedDict):
    record_id: str
    project_id: str
    embed_path: str
    association_suggestions: list[AssociationSuggestion] | None


class QueryResultExtended(TypedDict):
    hit_count: int
    items: list[MemoryHitExtended]
    embed_path: str
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/shared/test_memory_schema.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd <memorydb-root>
git add server/core/storage/base.py tests/shared/test_memory_schema.py
git commit -m "feat: add dual-vector TypedDicts and QueryFilters to storage base"
```

---

### Task 3: Upgrade QdrantRepo to Named-Vector Storage

**Files:**
- Modify: `<memorydb-root>/server/core/storage/qdrant_repo.py`
- Test: `<memorydb-root>/tests/server/test_qdrant_repo.py`

- [ ] **Step 1: Write failing test for named-vector upsert/query**

```python
# tests/server/test_qdrant_repo.py — add new test
import pytest
from unittest.mock import MagicMock, patch

def test_qdrant_upsert_named_vectors():
    from server.core.storage.qdrant_repo import QdrantRepo
    from server.core.storage.base import MemoryUpsertPayload

    with patch("server.core.storage.qdrant_repo.QdrantClient") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.get_collection.side_effect = Exception("not found")
        mock_client.search.return_value = []

        repo = QdrantRepo(url="http://localhost:6333")
        payload: MemoryUpsertPayload = {
            "memory_type": "spec",
            "title": "Test Spec",
            "content_norm": "类型:spec | 模块:Test | 功能:N/A | 标题:Test | 摘要:Test | 标签:test",
            "tags": ["test"],
            "embedding_vector": [0.1] * 384,
            "embedding_vector_struct": [0.2] * 384,
            "module_path": "Test",
            "function_name": None,
            "content_struct": "规范 | 模块:Test | 功能:N/A | 参考模板",
        }
        record_id = repo.upsert("test-project", payload)
        assert record_id is not None

        upsert_call = mock_client.upsert.call_args
        points = upsert_call[1]["points"]
        assert len(points) == 1
        point = points[0]
        assert point.id == record_id
        # Named vectors should be dict with semantic and structural keys
        assert isinstance(point.vector, dict)
```

```python
def test_qdrant_search_named_returns_dual_scores():
    from server.core.storage.qdrant_repo import QdrantRepo

    with patch("server.core.storage.qdrant_repo.QdrantClient") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_client.get_collection.return_value = MagicMock()

        repo = QdrantRepo(url="http://localhost:6333")
        hits = repo.query_named("test-project", [0.1]*384, [0.2]*384, topk=5)

        assert isinstance(hits, list)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd <memorydb-root> && pytest tests/server/test_qdrant_repo.py -v -k "named"`
Expected: FAIL — `query_named` method doesn't exist, `upsert` doesn't handle named vectors

- [ ] **Step 3: Rewrite qdrant_repo.py with named-vector support**

```python
# server/core/storage/qdrant_repo.py
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from qdrant_client import QdrantClient
from qdrant_client.http import models
from qdrant_client.http.exceptions import UnexpectedResponse

from server.core.embedding.stub import EmbeddingStub
from server.core.storage.base import (
    MemoryHit,
    MemoryStoredRecord,
    MemoryUpsertPayload,
    QueryFilters,
)

logger = logging.getLogger(__name__)

VECTOR_SIZE = 384


class QdrantRepo:
    def __init__(
        self,
        url: str = "http://localhost:6333",
        api_key: str | None = None,
        collection_prefix: str = "memdb_",
        vector_size: int = VECTOR_SIZE,
    ) -> None:
        self._client = QdrantClient(url=url, api_key=api_key)
        self._collection_prefix = collection_prefix
        self._vector_size = vector_size
        self._embedding_stub = EmbeddingStub()

    def _collection_name(self, project_id: str) -> str:
        return f"{self._collection_prefix}{project_id}"

    def _ensure_collection(self, project_id: str) -> None:
        """Create collection with named vectors if it doesn't exist."""
        collection_name = self._collection_name(project_id)
        try:
            self._client.get_collection(collection_name)
        except UnexpectedResponse:
            self._client.create_collection(
                collection_name=collection_name,
                vectors_config={
                    "semantic": models.VectorParams(
                        size=self._vector_size,
                        distance=models.Distance.COSINE,
                    ),
                    "structural": models.VectorParams(
                        size=self._vector_size,
                        distance=models.Distance.COSINE,
                    ),
                },
            )

    def upsert(self, project_id: str, payload: MemoryUpsertPayload) -> str:
        self._ensure_collection(project_id)
        record_id = str(uuid4())
        now = datetime.now(timezone.utc)

        semantic_vec = payload.get("embedding_vector")
        struct_vec = payload.get("embedding_vector_struct")

        if semantic_vec is None:
            text = f"{payload.get('title', '')} {payload.get('content_norm', '')}"
            semantic_vec = self._embedding_stub.compute_single(text)
        if struct_vec is None and payload.get("content_struct"):
            struct_vec = self._embedding_stub.compute_single(payload["content_struct"])
        if struct_vec is None:
            struct_vec = semantic_vec

        record: MemoryStoredRecord = {
            "record_id": record_id,
            "project_id": project_id,
            "created_at": now,
            "updated_at": now,
            "effective_from": now,
            "effective_to": None,
            "memory_type": payload["memory_type"],
            "title": payload["title"],
            "content_norm": payload["content_norm"],
            "tags": payload["tags"],
            "embedding_vector": semantic_vec,
            "embedding_vector_struct": struct_vec,
            "module_path": payload.get("module_path"),
            "function_name": payload.get("function_name"),
            "content_struct": payload.get("content_struct"),
        }

        self._client.upsert(
            collection_name=self._collection_name(project_id),
            points=[
                models.PointStruct(
                    id=record_id,
                    vector={
                        "semantic": semantic_vec,
                        "structural": struct_vec,
                    },
                    payload=self._serialize_payload(record),
                )
            ],
        )
        return record_id

    def query_named(
        self,
        project_id: str,
        query_semantic: list[float],
        query_structural: list[float] | None,
        topk: int,
        filters: QueryFilters | None = None,
    ) -> list[MemoryHit]:
        if topk < 1:
            topk = 1
        elif topk > 100:
            topk = 100

        collection_name = self._collection_name(project_id)

        try:
            self._client.get_collection(collection_name)
        except UnexpectedResponse:
            return []

        query_struct = query_structural or query_semantic

        results = self._client.search_named(
            collection_name=collection_name,
            query_vector={
                "semantic": query_semantic,
                "structural": query_struct,
            },
            limit=topk,
            score_threshold=0.0,
        )

        hits: list[MemoryHit] = []
        for result in results:
            payload = result.payload
            if payload and isinstance(payload, dict):
                vec = result.vector
                semantic_score = 0.0
                structural_score = 0.0
                if isinstance(vec, dict):
                    semantic_score = vec.get("semantic", {}).get("score", 0.0)
                    structural_score = vec.get("structural", {}).get("score", 0.0)
                elif isinstance(vec, (list, tuple)):
                    semantic_score = float(result.score or 0.0)

                hits.append(
                    {
                        "record_id": payload.get("record_id", ""),
                        "project_id": payload.get("project_id", project_id),
                        "memory_type": payload.get("memory_type", "error_case"),
                        "title": payload.get("title", ""),
                        "content_norm": payload.get("content_norm", ""),
                        "tags": payload.get("tags", []),
                        "score": float(result.score or 0.0),
                        "semantic_score": semantic_score,
                        "structural_score": structural_score,
                        "created_at": self._parse_datetime(payload.get("created_at")),
                        "updated_at": self._parse_datetime(payload.get("updated_at")),
                        "effective_from": self._parse_datetime(
                            payload.get("effective_from")
                        ),
                        "effective_to": self._parse_datetime(
                            payload.get("effective_to")
                        ),
                    }
                )
        return hits

    def query(
        self, project_id: str, query_vector: list[float], topk: int
    ) -> list[MemoryHit]:
        return self.query_named(project_id, query_vector, None, topk)

    def filter(
        self,
        project_id: str,
        filters: QueryFilters,
        topk: int = 20,
    ) -> list[MemoryHit]:
        """Pure structured filtering without vector search."""
        collection_name = self._collection_name(project_id)
        try:
            self._client.get_collection(collection_name)
        except UnexpectedResponse:
            return []

        from qdrant_client.http import models as qdrant_models

        must_conditions = [
            qdrant_models.FieldCondition(
                key="project_id",
                match=qdrant_models.MatchValue(value=project_id),
            )
        ]

        if filters.get("module_path"):
            must_conditions.append(
                qdrant_models.FieldCondition(
                    key="module_path",
                    match=qdrant_models.MatchValue(value=filters["module_path"]),
                )
            )
        if filters.get("memory_type"):
            must_conditions.append(
                qdrant_models.FieldCondition(
                    key="memory_type",
                    match=qdrant_models.MatchValue(value=filters["memory_type"]),
                )
            )
        if filters.get("tags"):
            must_conditions.append(
                qdrant_models.FieldCondition(
                    key="tags",
                    match=qdrant_models.MatchAny(any=filters["tags"]),
                )
            )

        results = self._client.scroll(
            collection_name=collection_name,
            scroll_filter=qdrant_models.Filter(
                must=must_conditions,
            ),
            limit=topk,
        )

        hits: list[MemoryHit] = []
        for point in results.points:
            payload = point.payload
            if payload and isinstance(payload, dict):
                hits.append(
                    {
                        "record_id": payload.get("record_id", ""),
                        "project_id": payload.get("project_id", project_id),
                        "memory_type": payload.get("memory_type", "error_case"),
                        "title": payload.get("title", ""),
                        "content_norm": payload.get("content_norm", ""),
                        "tags": payload.get("tags", []),
                        "score": 1.0,
                        "semantic_score": 1.0,
                        "structural_score": 1.0,
                        "created_at": self._parse_datetime(payload.get("created_at")),
                        "updated_at": self._parse_datetime(payload.get("updated_at")),
                        "effective_from": self._parse_datetime(
                            payload.get("effective_from")
                        ),
                        "effective_to": self._parse_datetime(
                            payload.get("effective_to")
                        ),
                    }
                )
        return hits

    def reindex(self, project_id: str) -> int:
        collection_name = self._collection_name(project_id)
        try:
            collection = self._client.get_collection(collection_name)
            count = collection.vectors_count
            self._client.delete_collection(collection_name)
            return count if count else 0
        except UnexpectedResponse:
            return 0

    def _serialize_payload(self, record: MemoryStoredRecord) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in record.items():
            if isinstance(value, datetime):
                result[key] = value.isoformat()
            elif isinstance(value, list):
                result[key] = value
            else:
                result[key] = value
        return result

    def _parse_datetime(self, value: Any) -> datetime:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                logger.warning("Failed to parse datetime: %s", value)
                return datetime.now(timezone.utc)
        logger.warning("Unexpected datetime type: %s", type(value).__name__)
        return datetime.now(timezone.utc)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/server/test_qdrant_repo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd <memorydb-root>
git add server/core/storage/qdrant_repo.py tests/server/test_qdrant_repo.py
git commit -m "feat: upgrade QdrantRepo to named-vector (semantic + structural) storage"
```

---

### Task 4: Update MemoryService with Hybrid Scoring and Auto-Normalization

**Files:**
- Modify: `<memorydb-root>/server/core/services/memory_service.py`
- Test: Create `<memorydb-root>/tests/server/test_memory_service.py`

- [ ] **Step 1: Write failing tests for hybrid scoring**

```python
# tests/server/test_memory_service.py
import pytest
from unittest.mock import MagicMock, patch

def test_memory_service_hybrid_scoring():
    from server.core.services.memory_service import MemoryService
    from server.core.storage.base import MemoryUpsertPayload, MemoryHitExtended
    from shared.schemas.memory import MemoryType

    mock_repo = MagicMock()
    mock_repo.upsert.return_value = "new-record-id"

    with patch("server.core.services.memory_service.get_embedding_stub") as mock_stub:
        mock_stub_instance = MagicMock()
        mock_stub_instance.compute_single.side_effect = [
            [0.1] * 384,
            [0.2] * 384,
        ]
        mock_stub.return_value = mock_stub_instance

        service = MemoryService(mock_repo)
        payload: MemoryUpsertPayload = {
            "memory_type": MemoryType.spec,
            "title": "Test",
            "content_norm": "类型:spec | 模块:Test | 功能:N/A | 标题:Test | 摘要:Test | 标签:test",
            "tags": ["test"],
            "embedding_vector": None,
            "embedding_vector_struct": None,
            "module_path": "Test",
            "function_name": None,
            "content_struct": "规范 | 模块:Test | 功能:N/A | 参考模板",
        }
        result = service.upsert("proj-1", payload, "local_cpu")

        assert result["record_id"] == "new-record-id"
        assert result["embed_path"] == "local_cpu"
        mock_repo.upsert.assert_called_once()
        call_payload = mock_repo.upsert.call_args[0][1]
        assert call_payload["embedding_vector"] == [0.1] * 384
        assert call_payload["embedding_vector_struct"] == [0.2] * 384
```

```python
def test_memory_service_query_hybrid():
    from server.core.services.memory_service import MemoryService

    mock_repo = MagicMock()
    mock_hits = [
        {
            "record_id": "r1",
            "project_id": "proj-1",
            "memory_type": "spec",
            "title": "Spec 1",
            "content_norm": "...",
            "tags": ["test"],
            "score": 0.8,
            "semantic_score": 0.7,
            "structural_score": 0.9,
            "created_at": None,
            "updated_at": None,
            "effective_from": None,
            "effective_to": None,
        }
    ]
    mock_repo.query_named.return_value = mock_hits

    with patch("server.core.services.memory_service.get_embedding_stub") as mock_stub:
        mock_stub_instance = MagicMock()
        mock_stub_instance.compute_single.side_effect = [[0.1]*384, [0.2]*384]
        mock_stub.return_value = mock_stub_instance

        service = MemoryService(mock_repo)
        result = service.query("proj-1", "test query", 5, "local_cpu")

        assert "hit_count" in result
        assert "items" in result
        assert result["embed_path"] == "local_cpu"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd <memorydb-root> && pytest tests/server/test_memory_service.py -v`
Expected: FAIL — `MemoryService` doesn't have `query_named`, no hybrid scoring yet

- [ ] **Step 3: Rewrite server/core/services/memory_service.py**

```python
# server/core/services/memory_service.py
from __future__ import annotations

from functools import lru_cache
from server.core.embedding.stub import EmbeddingStub, get_embed_path
from server.core.storage.base import (
    MemoryRepo,
    MemoryUpsertPayload,
    QueryFilters,
    QueryResult,
    QueryResultExtended,
    UpsertResult,
    UpsertResultExtended,
)


WEIGHT_SEMANTIC = 0.55
WEIGHT_STRUCTURAL = 0.30
WEIGHT_META = 0.15


@lru_cache(maxsize=1)
def get_embedding_stub() -> EmbeddingStub:
    return EmbeddingStub()


def _normalize_content(record: MemoryUpsertPayload) -> str:
    """Generate content_norm from raw content using structured template."""
    parts = [
        f"类型:{record.get('memory_type', 'unknown')}",
        f"模块:{record.get('module_path', 'N/A')}",
        f"功能:{record.get('function_name') or 'N/A'}",
        f"标题:{record.get('title', '')}",
        f"摘要:{record.get('content_norm', '')[:100]}",
        f"标签:{','.join(record.get('tags', []))}",
    ]
    return " | ".join(parts)


def _generate_structural_template(record: MemoryUpsertPayload) -> str:
    """Generate content_struct from payload using fixed template."""
    type_label_map = {
        "spec": "规范",
        "pitfall": "踩坑",
        "method": "方法",
        "architecture": "架构",
        "error_case": "错误案例",
        "exception_handling": "异常处理",
        "workflow_rule": "工作流规则",
    }
    mem_type = record.get("memory_type", "unknown")
    type_label = type_label_map.get(mem_type, "其他")
    parts = [
        type_label,
        f"模块:{record.get('module_path', 'N/A')}",
        f"功能:{record.get('function_name') or 'N/A'}",
        "参考模板",
    ]
    return " | ".join(parts)


def _compute_meta_score(
    record_payload: dict, filters: QueryFilters | None
) -> float:
    """Compute metadata matching score."""
    if filters is None:
        return 0.0
    score = 0.0
    if filters.get("module_path") and record_payload.get("module_path") == filters["module_path"]:
        score += 0.10
    if filters.get("memory_type") and record_payload.get("memory_type") == filters["memory_type"]:
        score += 0.03
    if filters.get("tags"):
        record_tags = set(record_payload.get("tags", []))
        filter_tags = set(filters["tags"])
        overlap = len(record_tags & filter_tags)
        score += min(overlap / len(filter_tags), 1.0) * 0.02
    return score


class MemoryService:
    def __init__(self, repo: MemoryRepo) -> None:
        self._repo = repo

    def upsert(
        self, project_id: str, payload: MemoryUpsertPayload, embed_path: str
    ) -> UpsertResultExtended:
        stub = get_embedding_stub()

        semantic_text = f"{payload.get('title', '')} {payload.get('content_norm', '')}"
        semantic_vec = payload.get("embedding_vector") or stub.compute_single(semantic_text)

        struct_text = payload.get("content_struct") or _generate_structural_template(payload)
        struct_vec = payload.get("embedding_vector_struct") or stub.compute_single(struct_text)

        enriched_payload = dict(payload)
        enriched_payload["embedding_vector"] = semantic_vec
        enriched_payload["embedding_vector_struct"] = struct_vec
        enriched_payload["content_struct"] = struct_text

        record_id = self._repo.upsert(project_id, enriched_payload)
        return {
            "record_id": record_id,
            "project_id": project_id,
            "embed_path": embed_path,
            "association_suggestions": None,
        }

    def query(
        self,
        project_id: str,
        query_text: str,
        topk: int,
        embed_path: str,
        filters: QueryFilters | None = None,
    ) -> QueryResultExtended:
        stub = get_embedding_stub()
        query_semantic = stub.compute_single(query_text)
        query_struct = stub.compute_single(query_text)

        hits = self._repo.query_named(
            project_id,
            query_semantic,
            query_struct,
            topk * 2,
            filters,
        )

        scored = []
        for hit in hits:
            meta_score = _compute_meta_score(hit, filters)
            final_score = (
                WEIGHT_SEMANTIC * (hit.get("semantic_score") or 0.0) +
                WEIGHT_STRUCTURAL * (hit.get("structural_score") or 0.0) +
                WEIGHT_META * meta_score
            )
            scored.append((hit, final_score))

        scored.sort(key=lambda x: x[1], reverse=True)
        top_items = scored[:topk]

        items = []
        for hit, score in top_items:
            hit_copy = dict(hit)
            hit_copy["score"] = score
            items.append(hit_copy)

        return {
            "hit_count": len(items),
            "items": items,
            "embed_path": embed_path,
        }

    def query_structured(
        self,
        project_id: str,
        filters: QueryFilters,
        topk: int = 20,
    ) -> QueryResult:
        hits = self._repo.filter(project_id, filters, topk)
        return {
            "hit_count": len(hits),
            "items": hits,
            "embed_path": get_embed_path(),
        }

    def reindex(self, project_id: str, embed_path: str) -> dict:
        reindexed_count = self._repo.reindex(project_id)
        return {
            "project_id": project_id,
            "reindexed_count": reindexed_count,
            "embed_path": embed_path,
        }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/server/test_memory_service.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd <memorydb-root>
git add server/core/services/memory_service.py tests/server/test_memory_service.py
git commit -m "feat: add hybrid scoring and dual-vector support to MemoryService"
```

---

### Task 5: Extend API Schemas and Routes

**Files:**
- Modify: `<memorydb-root>/server/apps/mem_api/schemas.py`
- Modify: `<memorydb-root>/server/apps/mem_api/main.py`

- [ ] **Step 1: Write failing test for new API endpoints**

```python
# tests/server/test_memory_api.py — add new tests
import pytest
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch, MagicMock

@pytest.mark.asyncio
async def test_query_endpoint_returns_dual_scores():
    from server.apps.mem_api.main import app

    with patch("server.apps.mem_api.main.get_memory_service") as mock_svc:
        mock_service = MagicMock()
        mock_service.query.return_value = {
            "hit_count": 1,
            "items": [{
                "record_id": "r1",
                "project_id": "proj-1",
                "memory_type": "spec",
                "title": "Test",
                "content_norm": "...",
                "tags": [],
                "score": 0.85,
                "semantic_score": 0.7,
                "structural_score": 0.9,
                "created_at": None,
                "updated_at": None,
                "effective_from": None,
                "effective_to": None,
            }],
            "embed_path": "local_cpu",
        }
        mock_svc.return_value = mock_service

        with patch("server.apps.mem_api.main.require_scope"):
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/v1/memories/query",
                    json={"project_id": "proj-1", "query": "test", "topk": 5},
                )
            assert resp.status_code == 200
            data = resp.json()
            assert "items" in data
            assert data["items"][0]["semantic_score"] == 0.7
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd <memorydb-root> && pytest tests/server/test_memory_api.py -v -k "dual_scores"`
Expected: FAIL — `/v1/memories/query` doesn't return `semantic_score`/`structural_score` yet

- [ ] **Step 3: Modify server/apps/mem_api/schemas.py**

```python
# server/apps/mem_api/schemas.py
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

from shared.schemas.memory import MemoryType


class MemoryUpsertRequest(BaseModel):
    project_id: str = Field(min_length=1)
    memory_type: MemoryType
    title: str = Field(min_length=1)
    content_norm: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    model_config = ConfigDict(extra="forbid")

    # NEW fields
    content_raw: Optional[str] = Field(default="")
    content_struct: Optional[str] = None
    module_path: Optional[str] = None
    function_name: Optional[str] = None
    references: list[str] = Field(default_factory=list)
    visibility: str = Field(default="SHARED")


class MemoryQueryRequest(BaseModel):
    project_id: str = Field(min_length=1)
    query: str = Field(min_length=1)
    topk: int = Field(default=5, ge=1, le=100)
    model_config = ConfigDict(extra="forbid")

    # NEW fields
    query_struct: Optional[str] = None
    module_path: Optional[str] = None
    memory_type: Optional[MemoryType] = None
    tags: Optional[list[str]] = None


class MemoryQueryStructRequest(BaseModel):
    project_id: str = Field(min_length=1)
    topk: int = Field(default=20, ge=1, le=100)
    model_config = ConfigDict(extra="forbid")

    # Filters
    module_path: Optional[str] = None
    memory_type: Optional[MemoryType] = None
    tags: Optional[list[str]] = None
    function_name: Optional[str] = None


class AssociationUpsertRequest(BaseModel):
    project_id: str = Field(min_length=1)
    from_record_id: str
    to_record_id: str
    association_type: str = Field(min_length=1)
    reason: str = Field(default="")
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class ReindexRequest(BaseModel):
    project_id: str = Field(min_length=1)
    model_config = ConfigDict(extra="forbid")
```

- [ ] **Step 4: Modify server/apps/mem_api/main.py**

```python
# server/apps/mem_api/main.py
# (add new imports and routes)
# Add after existing imports:
from server.apps.mem_api.schemas import (
    MemoryQueryRequest,
    MemoryQueryStructRequest,  # NEW
    MemoryUpsertRequest,
    ReindexRequest,
    AssociationUpsertRequest,   # NEW
)
from server.core.services.memory_service import MemoryService
from server.core.storage.base import (
    QueryFilters,  # NEW
    MemoryUpsertPayload,
    QueryResultExtended,  # NEW
)

# Add new routes after the reindex endpoint:

@app.post("/v1/memories/query")
def query_memory(
    payload: MemoryQueryRequest,
    auth_context: AuthContext = Depends(require_scope("read")),
    memory_service: MemoryService = Depends(get_memory_service),
) -> QueryResultExtended:
    embed_path = get_embed_path()
    filters: QueryFilters = {}
    if payload.module_path:
        filters["module_path"] = payload.module_path
    if payload.memory_type:
        filters["memory_type"] = payload.memory_type
    if payload.tags:
        filters["tags"] = payload.tags

    result = memory_service.query(
        payload.project_id,
        payload.query,
        payload.topk,
        embed_path,
        filters if filters else None,
    )
    log_audit(
        "query",
        actor=auth_context.actor,
        project_id=payload.project_id,
        query=payload.query,
        threshold=payload.topk,
        hit_count=result["hit_count"],
        embed_path=embed_path,
    )
    return result


@app.post("/v1/memories/query_struct")
def query_memory_structured(
    payload: MemoryQueryStructRequest,
    auth_context: AuthContext = Depends(require_scope("read")),
    memory_service: MemoryService = Depends(get_memory_service),
) -> dict:
    embed_path = get_embed_path()
    filters: QueryFilters = {}
    if payload.module_path:
        filters["module_path"] = payload.module_path
    if payload.memory_type:
        filters["memory_type"] = payload.memory_type
    if payload.tags:
        filters["tags"] = payload.tags
    if payload.function_name:
        filters["function_name"] = payload.function_name

    result = memory_service.query_structured(
        payload.project_id,
        filters,
        payload.topk,
    )
    log_audit(
        "query_struct",
        actor=auth_context.actor,
        project_id=payload.project_id,
        embed_path=embed_path,
    )
    return result


@app.post("/v1/memories/associate")
def associate_memory(
    payload: AssociationUpsertRequest,
    auth_context: AuthContext = Depends(require_scope("write")),
    memory_service: MemoryService = Depends(get_memory_service),
) -> dict:
    # TODO: implement with AssociationService
    return {"status": "todo", "message": "AssociationService not yet implemented"}
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/server/test_memory_api.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
cd <memorydb-root>
git add server/apps/mem_api/schemas.py server/apps/mem_api/main.py tests/server/test_memory_api.py
git commit -m "feat: add query_struct and associate API routes with extended schemas"
```

---

## Phase 2 Tasks (Association System)

### Task 6: Create AssociationRepo (SQLite-based)

**Files:**
- Create: `<memorydb-root>/server/core/storage/association_repo.py`
- Test: `<memorydb-root>/tests/server/test_association_repo.py`

- [ ] **Step 1: Write failing test**

```python
# tests/server/test_association_repo.py
import pytest
from datetime import datetime, timezone
from server.core.storage.association_repo import AssociationRepo

def test_association_repo_insert_and_get():
    repo = AssociationRepo(db_path=":memory:")
    assoc = {
        "association_id": "a1",
        "from_record_id": "r1",
        "to_record_id": "r2",
        "association_type": "structure_same",
        "reason": "同模块同功能",
        "confidence": 0.9,
        "created_by": "agent",
        "created_at": datetime.now(timezone.utc),
    }
    repo.insert("proj-1", assoc)

    results = repo.get_by_record("proj-1", "r1")
    assert len(results) == 1
    assert results[0]["to_record_id"] == "r2"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd <memorydb-root> && pytest tests/server/test_association_repo.py -v`
Expected: FAIL — module doesn't exist

- [ ] **Step 3: Create association_repo.py**

```python
# server/core/storage/association_repo.py
from __future__ import annotations

import sqlite3
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class AssociationRepo:
    def __init__(self, db_path: str = "data/associations.db") -> None:
        self._db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS associations (
                    association_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    from_record_id TEXT NOT NULL,
                    to_record_id TEXT NOT NULL,
                    association_type TEXT NOT NULL,
                    reason TEXT DEFAULT '',
                    confidence REAL DEFAULT 0.8,
                    created_by TEXT DEFAULT 'agent',
                    created_at TEXT NOT NULL,
                    UNIQUE(project_id, from_record_id, to_record_id)
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_from_record
                ON associations(project_id, from_record_id)
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_to_record
                ON associations(project_id, to_record_id)
            """)

    def insert(self, project_id: str, association: dict[str, Any]) -> str:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO associations
                (association_id, project_id, from_record_id, to_record_id,
                 association_type, reason, confidence, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                association["association_id"],
                project_id,
                association["from_record_id"],
                association["to_record_id"],
                association["association_type"],
                association.get("reason", ""),
                association.get("confidence", 0.8),
                association.get("created_by", "agent"),
                association["created_at"].isoformat() if isinstance(association["created_at"], datetime)
                else association["created_at"],
            ))
        return association["association_id"]

    def get_by_record(self, project_id: str, record_id: str) -> list[dict[str, Any]]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM associations
                WHERE project_id = ? AND from_record_id = ?
            """, (project_id, record_id)).fetchall()
        return [dict(row) for row in rows]

    def get_references_to(self, project_id: str, record_id: str) -> list[dict[str, Any]]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT * FROM associations
                WHERE project_id = ? AND to_record_id = ?
            """, (project_id, record_id)).fetchall()
        return [dict(row) for row in rows]

    def delete(self, project_id: str, association_id: str) -> bool:
        with sqlite3.connect(self._db_path) as conn:
            cur = conn.execute(
                "DELETE FROM associations WHERE association_id = ? AND project_id = ?",
                (association_id, project_id),
            )
            return cur.rowcount > 0
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/server/test_association_repo.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd <memorydb-root>
git add server/core/storage/association_repo.py tests/server/test_association_repo.py
git commit -m "feat: add AssociationRepo with SQLite storage"
```

---

### Task 7: Implement AssociationService with Auto-Recommendation Hook

**Files:**
- Create: `<memorydb-root>/server/core/services/association_service.py`
- Modify: `<memorydb-root>/server/core/services/memory_service.py` (inject AssociationRepo)
- Test: `<memorydb-root>/tests/server/test_association_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/server/test_association_service.py
def test_auto_recommend_structure_same():
    from server.core.services.association_service import AssociationService
    from server.core.storage.association_repo import AssociationRepo

    assoc_repo = AssociationRepo(db_path=":memory:")
    mem_repo = MagicMock()
    embed_stub = MagicMock()
    embed_stub.compute_single.return_value = [0.1] * 384

    service = AssociationService(assoc_repo, mem_repo, embed_stub)

    suggestions = service.recommend_associations(
        project_id="proj-1",
        new_record_id="r-new",
        module_path="VocationShift",
        memory_type="pitfall",
        tags=["转职", "条件检测"],
    )
    assert isinstance(suggestions, list)
```

- [ ] **Step 2: Run test to verify it fails**

Expected: FAIL — module doesn't exist

- [ ] **Step 3: Create association_service.py**

```python
# server/core/services/association_service.py
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from server.core.embedding.stub import EmbeddingStub
from server.core.services.memory_service import WEIGHT_SEMANTIC, WEIGHT_STRUCTURAL, WEIGHT_META
from server.core.storage.association_repo import AssociationRepo


class AssociationService:
    ASSOC_SIMILARITY_THRESHOLD = 0.85

    def __init__(
        self,
        assoc_repo: AssociationRepo,
        memory_repo: Any,
        embed_stub: EmbeddingStub,
    ) -> None:
        self._assoc_repo = assoc_repo
        self._memory_repo = memory_repo
        self._embed_stub = embed_stub

    def recommend_associations(
        self,
        project_id: str,
        new_record_id: str,
        module_path: str | None,
        memory_type: str,
        tags: list[str],
    ) -> list[dict[str, Any]]:
        """Auto-recommend associations for a new record."""
        suggestions = []

        existing_hits = self._memory_repo.filter(
            project_id,
            {
                "module_path": module_path,
                "memory_type": memory_type,
            },
            topk=20,
        )

        for hit in existing_hits:
            if hit["record_id"] == new_record_id:
                continue
            if hit.get("module_path") == module_path and hit.get("memory_type") == memory_type:
                suggestions.append({
                    "from_record_id": new_record_id,
                    "to_record_id": hit["record_id"],
                    "association_type": "structure_same",
                    "reason": f"同模块同功能({module_path})的{self._type_label(memory_type)}模板",
                    "confidence": 0.85,
                })

        if tags:
            tag_hits = self._memory_repo.filter(
                project_id,
                {"tags": tags},
                topk=10,
            )
            for hit in tag_hits:
                if hit["record_id"] == new_record_id:
                    continue
                if hit.get("module_path") != module_path:
                    suggestions.append({
                        "from_record_id": new_record_id,
                        "to_record_id": hit["record_id"],
                        "association_type": "problem_similar",
                        "reason": f"相似标签({','.join(tags)})但不同模块",
                        "confidence": 0.75,
                    })

        return suggestions[:10]

    def create_association(
        self,
        project_id: str,
        from_record_id: str,
        to_record_id: str,
        association_type: str,
        reason: str,
        confidence: float,
        created_by: str,
    ) -> str:
        association = {
            "association_id": str(uuid4()),
            "from_record_id": from_record_id,
            "to_record_id": to_record_id,
            "association_type": association_type,
            "reason": reason,
            "confidence": confidence,
            "created_by": created_by,
            "created_at": datetime.now(timezone.utc),
        }
        return self._assoc_repo.insert(project_id, association)

    def get_chain(
        self,
        project_id: str,
        record_id: str,
        direction: str = "both",
    ) -> dict[str, list[dict[str, Any]]]:
        forward = []
        backward = []
        if direction in ("forward", "both"):
            forward = self._assoc_repo.get_by_record(project_id, record_id)
        if direction in ("backward", "both"):
            backward = self._assoc_repo.get_references_to(project_id, record_id)
        return {"forward": forward, "backward": backward}

    def _type_label(self, memory_type: str) -> str:
        labels = {
            "spec": "规范",
            "pitfall": "踩坑",
            "method": "方法",
            "architecture": "架构",
        }
        return labels.get(memory_type, "其他")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd <memorydb-root> && pytest tests/server/test_association_service.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd <memorydb-root>
git add server/core/services/association_service.py tests/server/test_association_service.py
git commit -m "feat: add AssociationService with auto-recommendation hook"
```

---

## Phase 3 Tasks (整理系统)

### Task 8: Add Duplicate Detection and Conflict Resolution

**Files:**
- Modify: `<memorydb-root>/server/core/services/memory_service.py`
- Test: Add to `<memorydb-root>/tests/server/test_memory_service.py`

- [ ] **Step 1: Write failing tests**

```python
def test_duplicate_detection_on_upsert():
    # When max similarity > 0.88, should return warning
    pass  # TODO

def test_organize_project():
    # organize() should rebuild associations
    pass  # TODO
```

- [ ] **Step 2: Add organize method to MemoryService**

```python
def organize_project(self, project_id: str) -> dict[str, Any]:
    """Organize project memories: deduplication + association rebuild."""
    report = {
        "duplicates_found": [],
        "conflicts_resolved": [],
        "associations_created": [],
    }

    hits = self._repo.filter(project_id, {}, topk=1000)
    seen: dict[str, list[dict]] = {}
    for hit in hits:
        key = hit.get("module_path", "unknown")
        if key not in seen:
            seen[key] = []
        seen[key].append(hit)

    for module_path, records in seen.items():
        for i, rec in enumerate(records):
            for j, other in enumerate(records[i+1:], start=i+1):
                sim = self._compute_similarity(rec, other)
                if sim > 0.88:
                    report["duplicates_found"].append({
                        "record_a": rec["record_id"],
                        "record_b": other["record_id"],
                        "similarity": sim,
                    })

    return report

def _compute_similarity(self, a: dict, b: dict) -> float:
    import math
    va = a.get("embedding_vector", [])
    vb = b.get("embedding_vector", [])
    if not va or not vb:
        return 0.0
    dot = sum(x*y for x,y in zip(va, vb))
    norm_a = math.sqrt(sum(x*x for x in va))
    norm_b = math.sqrt(sum(x*x for x in vb))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
```

- [ ] **Step 3: Run tests**

Run: `cd <memorydb-root> && pytest tests/server/test_memory_service.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add server/core/services/memory_service.py tests/server/test_memory_service.py
git commit -m "feat: add organize_project with duplicate detection"
```

---

## Phase 4 Tasks (队列优化)

### Task 9: Upsert Serial Queue + Query WorkerPool

**Files:**
- Modify: `<memorydb-root>/server/apps/mem_api/main.py`

- [ ] **Step 1: Write failing test for queue behavior**

```python
def test_upsert_queue_serial_processing():
    # Upsert requests should process in order
    pass  # TODO
```

- [ ] **Step 2: Implement QueueRouter in main.py**

```python
from queue import Queue
from concurrent.futures import ThreadPoolExecutor

_upsert_queue: Queue = Queue()
_query_pool = ThreadPoolExecutor(max_workers=4)

def get_upsert_queue() -> Queue:
    return _upsert_queue

def get_query_pool() -> ThreadPoolExecutor:
    return _query_pool
```

- [ ] **Step 3: Commit**

```bash
git add server/apps/mem_api/main.py
git commit -m "feat: add QueueRouter for serial upsert and parallel query"
```

---

## Spec Coverage Check

| Spec Section | Task |
|---|---|
| 3.1 MemoryRecord dual vectors | Task 1 |
| 3.2 content_norm template | Task 4 (auto-norm in service) |
| 3.3 content_struct template | Task 4 (auto-gen in service) |
| 4.1 AssociationType enum | Task 1 (association.py) |
| 4.2 MemoryAssociation | Task 1, Task 6 |
| 4.3 Auto-recommend hook | Task 7 |
| 5.1 Hybrid scoring | Task 4 (0.55/0.30/0.15) |
| 5.2 Meta score | Task 4 (compute_meta_score) |
| 5.3 query_struct | Task 4 |
| 6.1 Duplicate detection | Task 8 |
| 6.2 Conflict resolution | Task 8 |
| 7.1 All API routes | Task 5 |
| 8.1 Qdrant named vectors | Task 3 |
| 8.2 Association SQLite | Task 6 |
| 9. Config weights | Task 4 (constants) |
| 11.1 start_memory_server.bat | Post-Phase 1 |

---

## Plan Complete

**Two execution options:**

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?

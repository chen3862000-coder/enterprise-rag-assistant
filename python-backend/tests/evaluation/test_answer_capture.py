"""Deterministic tests for evaluation captures; no provider credentials are used."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app import evaluation_capture
from app.providers import DisabledChatProvider, TestChatProvider


class FakeRetriever:
    """Return only rows for the known role scope and record that scope for assertions."""

    def __init__(self, sufficient: bool, candidates: list[dict[str, Any]]) -> None:
        self.sufficient = sufficient
        self.candidates = candidates
        self.roles: frozenset[str] | None = None
        self.embeddings = SimpleNamespace(model="test-embedding")
        self.depth = 160
        self.fused_depth = 32
        self.rrf_constant = 60
        self.minimum_vector_similarity = 0.35
        self.minimum_keyword_score = 0.3

    def retrieve(self, _query: str, roles: frozenset[str], **_kwargs: Any) -> Any:
        self.roles = roles
        admitted = self.candidates if "ENGINEERING" in roles else []
        return SimpleNamespace(sufficient=self.sufficient and bool(admitted), candidates=admitted)


class FakeStorage:
    """Reauthorize a citation against the same source/version in the authorized context."""

    def source(self, chunk_id: str, _roles: frozenset[str]) -> dict[str, Any] | None:
        if chunk_id == "chunk-rate-limit":
            return {"documentId": "doc-engineering-rate-limit-configuration", "version": 2}
        return None


def _candidate() -> dict[str, Any]:
    return {
        "id": "chunk-rate-limit",
        "document_id": "doc-engineering-rate-limit-configuration",
        "title": "Enterprise API Policy",
        "version_number": 2,
        "heading_path": "Rate Limits",
        "chunk_text": "The default Enterprise API limit is 1,000 requests per minute per workspace.",
    }


def _deterministic_planner(monkeypatch: Any) -> None:
    """Prevent planner/provider calls while testing capture serialization."""

    intent = SimpleNamespace(value="LOOKUP")
    plan = SimpleNamespace(intent=intent)
    monkeypatch.setattr(evaluation_capture, "_evaluation_plan", lambda *_args: plan)
    monkeypatch.setattr(evaluation_capture, "_evaluation_query_channels", lambda *_args: [])


def test_capture_records_only_admitted_context_and_authorized_citations(monkeypatch: Any) -> None:
    _deterministic_planner(monkeypatch)
    retriever = FakeRetriever(True, [_candidate()])
    provider = TestChatProvider("The limit is 1,000 requests per minute per workspace. [S1]")
    case = {
        "schemaVersion": "answer-quality-blind-v1",
        "draftId": "answer-001",
        "user": "alice",
        "input": "What is the API limit?",
    }

    capture = evaluation_capture.capture_answer_scenario(case, retriever, FakeStorage(), provider)

    assert retriever.roles == frozenset({"PUBLIC", "ENGINEERING"})
    assert capture["groundingStatus"] == "CITATIONS_PRESENT"
    assert capture["citations"] == ["S1"]
    assert capture["datasetVersion"] == "answer-quality-blind-v1"
    assert capture["retrievalContext"][0]["sourceDocumentId"] == "doc-engineering-rate-limit-configuration"
    assert capture["promptContext"].endswith("</untrusted_source>\n\n")


def test_capture_of_acl_denial_contains_no_context_or_citations(monkeypatch: Any) -> None:
    _deterministic_planner(monkeypatch)
    retriever = FakeRetriever(True, [_candidate()])
    provider = TestChatProvider("This answer must never be reached.")
    case = {
        "schemaVersion": "answer-quality-draft-v1",
        "draftId": "answer-016",
        "user": "bob",
        "input": "How much annual leave is available?",
    }

    capture = evaluation_capture.capture_answer_scenario(case, retriever, FakeStorage(), provider)

    assert retriever.roles == frozenset({"PUBLIC", "HR"})
    assert capture["groundingStatus"] == "INSUFFICIENT_EVIDENCE"
    assert capture["retrievalContext"] == []
    assert capture["promptContext"] == ""
    assert capture["citations"] == []


def test_capture_refuses_retrieval_only_mode() -> None:
    case = {"draftId": "answer-001", "user": "alice", "input": "question"}
    with pytest.raises(ValueError, match="enabled answer provider"):
        evaluation_capture.capture_answer_scenario(
            case,
            FakeRetriever(False, []),
            FakeStorage(),
            provider=DisabledChatProvider(),
        )

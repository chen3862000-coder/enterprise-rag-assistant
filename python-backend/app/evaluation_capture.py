"""Capture generated RAG turns for local answer evaluation without changing API responses."""

from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from typing import Any

from app.evaluation import _evaluation_plan, _evaluation_query_channels
from app.generation import answer_with_provider_with_usage, build_context, reauthorize, validate_citations
from app.providers import DeepSeekChatProvider, DisabledChatProvider, TestChatProvider
from app.query_planner import normalize_query
from app.retrieval import HybridRetriever
from app.security import known_identity
from app.settings import get_settings
from app.storage import Storage

GENERIC_ABSTENTION = "I could not find sufficiently relevant authorized evidence to answer that question."
INVALID_CITATION_FALLBACK = "Citations identify supplied sources only; no answer claim was validated."


def capture_answer_scenario(
    scenario: dict[str, Any],
    retriever: HybridRetriever,
    storage: Storage,
    provider: DisabledChatProvider | DeepSeekChatProvider | TestChatProvider,
    dataset_version: str | None = None,
) -> dict[str, Any]:
    """Run one approved case with deterministic planning and only its server-mapped role scope."""

    if not provider.enabled:
        raise ValueError("Generated-answer evaluation requires an enabled answer provider")
    started = monotonic()
    identity = known_identity(scenario["user"])
    query = scenario["input"]
    effective_version = dataset_version or scenario.get("schemaVersion", "answer-quality-draft-v1")
    request = _CaptureRequest(scenario, query, effective_version, retriever, provider, started)
    query_plan = _evaluation_plan(query, normalize_query(query))
    result, retrieval_ms = _retrieve(query, identity.roles, query_plan, retriever)
    captured_answer = _capture_response(
        query, query_plan.intent.value, result, identity.roles, provider, storage
    )
    return _serialize_capture(request, query_plan.intent.value, retrieval_ms, captured_answer)


def _serialize_capture(
    request: _CaptureRequest, intent: str, retrieval_ms: int, answer: _AnswerCapture
) -> dict[str, Any]:
    """Project a completed turn into the shared local JSONL contract."""

    return {
        "schemaVersion": "rag-turn-capture-v1",
        "backend": "python",
        "caseId": request.scenario["draftId"],
        "datasetVersion": request.dataset_version,
        "input": request.query,
        "actualOutput": answer.answer,
        "groundingStatus": answer.grounding_status,
        "answerProvider": request.provider.provider,
        "answerModel": request.provider.model,
        "answerPromptTokens": answer.prompt_tokens,
        "answerCompletionTokens": answer.completion_tokens,
        "retrievalConfiguration": _retrieval_configuration(request.retriever),
        "promptContext": _prompt_context(answer.context, intent),
        "retrievalContext": [
            {
                "citationId": entry["citationId"],
                "sourceDocumentId": entry["document_id"],
                "documentVersion": entry["version_number"],
                "chunkId": entry["id"],
                "section": entry["heading_path"],
                "text": _context_block(entry),
            }
            for entry in answer.context
        ],
        "citations": [entry["citationId"] for entry in answer.citations],
        "retrievalDurationMs": retrieval_ms,
        "generationDurationMs": answer.generation_ms,
        "totalDurationMs": int((monotonic() - request.started) * 1000),
    }


@dataclass(frozen=True)
class _AnswerCapture:
    """Result of one gate-to-answer path, including only evidence admitted to the model."""

    answer: str
    grounding_status: str
    context: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    generation_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None


@dataclass(frozen=True)
class _CaptureRequest:
    """Immutable input/configuration shared by one capture operation and its serializer."""

    scenario: dict[str, Any]
    query: str
    dataset_version: str
    retriever: HybridRetriever
    provider: DisabledChatProvider | DeepSeekChatProvider | TestChatProvider
    started: float


def _retrieve(
    query: str, roles: frozenset[str], query_plan: Any, retriever: HybridRetriever
) -> tuple[Any, int]:
    """Use deterministic planning and the production retriever with server-resolved roles."""

    started = monotonic()
    normalized = normalize_query(query)
    result = retriever.retrieve(
        query,
        roles,
        plan=query_plan,
        gate_query=getattr(query_plan, "gate_query", query),
        planned_queries=_evaluation_query_channels(query, normalized, query_plan),
    )
    return result, int((monotonic() - started) * 1000)


def _capture_response(
    query: str,
    intent: str,
    retrieval: Any,
    roles: frozenset[str],
    provider: DisabledChatProvider | DeepSeekChatProvider | TestChatProvider,
    storage: Storage,
) -> _AnswerCapture:
    """Apply the shared gate result, generator, citation filter, and source reauthorization."""

    if not retrieval.sufficient:
        return _AnswerCapture(GENERIC_ABSTENTION, "INSUFFICIENT_EVIDENCE", [], [], 0, None, None)
    _, context = build_context(retrieval.candidates)
    if not context:
        return _AnswerCapture(GENERIC_ABSTENTION, "INSUFFICIENT_EVIDENCE", [], [], 0, None, None)
    answer, citations, status, elapsed, prompt_tokens, completion_tokens = _generate_and_reauthorize(
        query, intent, context, roles, provider, storage
    )
    return _AnswerCapture(answer, status, context, citations, elapsed, prompt_tokens, completion_tokens)


def _generate_and_reauthorize(
    query: str,
    intent: str,
    context: list[dict[str, Any]],
    roles: frozenset[str],
    provider: DisabledChatProvider | DeepSeekChatProvider | TestChatProvider,
    storage: Storage,
) -> tuple[str, list[dict[str, Any]], str, int, int | None, int | None]:
    """Generate from admitted evidence and retain only active, authorized citations."""

    prompt_context, _ = build_context(context)
    styled_context = (
        f"Requested answer intent: {intent}. Answer only from the supplied authorized evidence.\n\n"
        + prompt_context
    )
    answer_query = f"Original user request: {query}\nRequested answer intent: {intent}."
    started = monotonic()
    generated, prompt_tokens, completion_tokens = answer_with_provider_with_usage(
        provider, answer_query, styled_context
    )
    generation_ms = int((monotonic() - started) * 1000)
    answer, cited, _invalid = validate_citations(generated, context)
    citations = reauthorize(storage, cited, roles)
    if not citations or len(citations) != len(cited):
        return (
            INVALID_CITATION_FALLBACK,
            [],
            "INSUFFICIENT_EVIDENCE",
            generation_ms,
            prompt_tokens,
            completion_tokens,
        )
    return answer, citations, "CITATIONS_PRESENT", generation_ms, prompt_tokens, completion_tokens


def _prompt_context(entries: list[dict[str, Any]], intent: str) -> str:
    """Recreate the exact user-message context wrapper sent to the answer provider."""

    if not entries:
        return ""
    prompt_context = "".join(_context_block(entry) for entry in entries)
    return f"Requested answer intent: {intent}. Answer only from the supplied authorized evidence.\n\n{prompt_context}"


def _context_block(entry: dict[str, Any]) -> str:
    """Format one citation-bearing source block exactly as the production prompt does."""

    body = entry["chunk_text"].replace("<", "\\u003c").replace(">", "\\u003e")
    section = entry["heading_path"] or ""
    return (
        f"[{entry['citationId']}] {entry['title']} (version {entry['version_number']})"
        f"{f' - {section}' if section else ''}\n<untrusted_source>\n{body}\n</untrusted_source>\n\n"
    )


def _retrieval_configuration(retriever: HybridRetriever) -> dict[str, object]:
    """Record effective retrieval settings required to compare backend captures."""

    settings = get_settings()
    return {
        "embeddingModelId": retriever.embeddings.model,
        "embeddingDimensions": settings.embedding_dimensions,
        "candidateDepth": retriever.depth,
        "fusedDepth": retriever.fused_depth,
        "rrfConstant": retriever.rrf_constant,
        "minimumVectorSimilarity": retriever.minimum_vector_similarity,
        "minimumKeywordScore": retriever.minimum_keyword_score,
        "queryPlannerExecutionMode": "DETERMINISTIC",
        "ingestionWorkerEnabled": False,
        "syntheticSeedEnabled": False,
        "gatePolicy": "shared-runtime-evidence-gate",
        "maximumContextCharacters": 12_000,
    }

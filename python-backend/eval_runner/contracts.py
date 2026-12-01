"""Validated contracts for answer-quality suite items and ephemeral backend captures."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ExpectedDisposition = Literal[
    "ANSWER",
    "ABSTAIN_UNANSWERABLE",
    "ABSTAIN_SENSITIVE_UNANSWERABLE",
    "ABSTAIN_NOT_AUTHORIZED",
    "ABSTAIN_UNAVAILABLE_IN_ACTIVE_CORPUS",
]


class EvidenceReference(BaseModel):
    """Reviewer-approved source excerpt grounding an answer-quality label."""

    model_config = ConfigDict(extra="forbid")

    source_document_id: str = Field(alias="sourceDocumentId", min_length=1)
    source_version: int | None = Field(default=None, alias="sourceVersion", ge=1)
    excerpt: str = Field(min_length=1)


class AnswerQualityCase(BaseModel):
    """One single-turn golden with a reviewed answer/disposition and evidence labels."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_version: str = Field(alias="schemaVersion")
    draft_id: str = Field(alias="draftId", min_length=1)
    source_scenario_ids: list[str] = Field(default_factory=list, alias="sourceScenarioIds")
    category: str = Field(min_length=1)
    language: Literal["en", "zh", "mixed"] = "en"
    review_status: str = Field(alias="reviewStatus", min_length=1)
    review_required: list[str] = Field(default_factory=list, alias="reviewRequired")
    review_questions: list[str] = Field(default_factory=list, alias="reviewQuestions")
    user: str = Field(min_length=1)
    input: str = Field(min_length=1)
    expected_disposition: ExpectedDisposition = Field(alias="expectedDisposition")
    expected_output: str = Field(alias="expectedOutput", min_length=1)
    required_facts: list[str] = Field(alias="requiredFacts")
    must_not_claim: list[str] = Field(alias="mustNotClaim")
    expected_citation_sources: list[str] = Field(alias="expectedCitationSources")
    evidence: list[EvidenceReference]

    @model_validator(mode="after")
    def evidence_sources_match_labels(self) -> AnswerQualityCase:
        evidence_sources = {item.source_document_id for item in self.evidence}
        expected_sources = set(self.expected_citation_sources)
        if self.expected_disposition == "ANSWER" and not self.required_facts:
            raise ValueError("Answerable cases require at least one required fact")
        if expected_sources != evidence_sources:
            raise ValueError("Expected citation sources must equal the reviewed evidence source set")
        if self.expected_disposition != "ANSWER" and self.expected_citation_sources:
            raise ValueError("Abstention cases cannot declare expected citation sources")
        return self


class AnswerQualitySignoff(BaseModel):
    """Hash-bound suite review; it never authorizes live model execution by itself."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_version: Literal["answer-quality-signoff-v1", "reviewed-evaluation-custody-v1"] = Field(
        alias="schemaVersion"
    )
    dataset_version: str | None = Field(default=None, alias="datasetVersion")
    suite_path: str = Field(alias="suitePath")
    suite_sha256: str = Field(alias="suiteSha256", min_length=64, max_length=64)
    approved_by: str | None = Field(default=None, alias="approvedBy")
    approved_at: str = Field(alias="approvedAt", min_length=1)
    custodian: str | None = None
    reviewer: str | None = None
    approval_scope: Literal["suite-content-only"] = Field(alias="approvalScope")
    approved_case_ids: list[str] = Field(alias="approvedCaseIds", min_length=1)
    deferred_case_ids: list[str] = Field(alias="deferredCaseIds")
    live_evaluation_approved: bool = Field(alias="liveEvaluationApproved")
    corpus_manifest_sha256: str | None = Field(default=None, alias="corpusManifestSha256")

    @model_validator(mode="after")
    def approval_ids_are_unique_and_disjoint(self) -> AnswerQualitySignoff:
        """Reject duplicate IDs and cases simultaneously marked approved and deferred."""

        approved = set(self.approved_case_ids)
        deferred = set(self.deferred_case_ids)
        if len(approved) != len(self.approved_case_ids) or len(deferred) != len(self.deferred_case_ids):
            raise ValueError("Sign-off case IDs must be unique")
        if approved & deferred:
            raise ValueError("A case cannot be both approved and deferred")
        if self.schema_version == "reviewed-evaluation-custody-v1":
            required = (
                self.dataset_version,
                self.custodian,
                self.reviewer,
                self.corpus_manifest_sha256,
            )
            if any(not value or not value.strip() for value in required):
                raise ValueError("Custody attestations require dataset, custodian, reviewer, and corpus hash")
            if self.approved_by is not None:
                raise ValueError("Custody attestations use custodian/reviewer, not approvedBy")
        elif not self.approved_by or not self.approved_by.strip():
            raise ValueError("Answer-quality sign-off requires approvedBy")
        return self


class CapturedContext(BaseModel):
    """One authorized, post-gate chunk actually supplied to the answer model."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    citation_id: str = Field(alias="citationId", min_length=1)
    source_document_id: str = Field(alias="sourceDocumentId", min_length=1)
    document_version: int = Field(alias="documentVersion", ge=1)
    chunk_id: str = Field(alias="chunkId", min_length=1)
    section: str | None = None
    text: str = Field(min_length=1)


class RagTurnCapture(BaseModel):
    """Ephemeral output from one backend's application-local RAG evaluation adapter."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_version: str = Field(alias="schemaVersion")
    backend: Literal["java", "python"]
    case_id: str = Field(alias="caseId", min_length=1)
    dataset_version: str = Field(alias="datasetVersion", min_length=1)
    input: str = Field(min_length=1)
    actual_output: str = Field(alias="actualOutput", min_length=1)
    grounding_status: str = Field(alias="groundingStatus", min_length=1)
    answer_provider: str = Field(alias="answerProvider", min_length=1)
    answer_model: str = Field(alias="answerModel", min_length=1)
    answer_prompt_tokens: int | None = Field(default=None, alias="answerPromptTokens", ge=0)
    answer_completion_tokens: int | None = Field(default=None, alias="answerCompletionTokens", ge=0)
    retrieval_configuration: dict[str, Any] = Field(alias="retrievalConfiguration")
    prompt_context: str = Field(alias="promptContext")
    retrieval_context: list[CapturedContext] = Field(alias="retrievalContext")
    citations: list[str]
    retrieval_duration_ms: int = Field(alias="retrievalDurationMs", ge=0)
    generation_duration_ms: int = Field(alias="generationDurationMs", ge=0)
    total_duration_ms: int = Field(alias="totalDurationMs", ge=0)

    @model_validator(mode="after")
    def citation_ids_are_unique(self) -> RagTurnCapture:
        citation_ids = [item.citation_id for item in self.retrieval_context]
        if len(citation_ids) != len(set(citation_ids)):
            raise ValueError("Captured context contains duplicate request-local citation IDs")
        if any(citation_id not in set(citation_ids) for citation_id in self.citations):
            raise ValueError("Captured answer cites a chunk absent from its supplied context")
        return self

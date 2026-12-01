"""Offline contract tests for DeepEval profiles; no network judge calls are made."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError
from sqlalchemy.engine import make_url

import eval_runner.judge as judge_module
import eval_runner.scoring as scoring_module
from eval_runner.artifacts import write_jsonl_private
from eval_runner.contracts import AnswerQualityCase, RagTurnCapture
from eval_runner.judge import JudgeBudgetExceeded, OpenAICompatibleJudge
from eval_runner.judge_config import JudgeProfileSettings, ResolvedJudgeProfile, load_judge_configuration
from eval_runner.local_env import load_deepseek_api_key
from eval_runner.suite import SuiteApprovalRequired, load_approved_suite, load_captures


class Verdict(BaseModel):
    """Minimal JSON result schema used to test structured judge output parsing."""

    verdict: str


class FakeClient:
    """OpenAI-compatible client stub that records request arguments without network I/O."""

    def __init__(self) -> None:
        self.request: dict[str, Any] | None = None
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs: Any) -> Any:
        self.calls += 1
        self.request = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"verdict":"supported"}'))],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=12),
        )


def _resolved_profile() -> ResolvedJudgeProfile:
    settings = JudgeProfileSettings.model_validate(
        {
            "enabled": True,
            "adapter": "openai-chat-completions",
            "modelIdEnv": "EVAL_MODEL",
            "baseUrlEnv": "EVAL_BASE_URL",
            "apiKeyEnv": "EVAL_API_KEY",
            "apiMode": "chat_completions",
            "structuredOutput": "json_schema",
            "maxTokensField": "max_completion_tokens",
            "temperature": 0,
            "timeoutSeconds": 12,
            "maxRetries": 0,
            "maxConcurrency": 1,
            "maxOutputTokens": 256,
            "inputCostPerMillionUsd": 2.0,
            "outputCostPerMillionUsd": 8.0,
        }
    )
    return ResolvedJudgeProfile(
        name="gpt", settings=settings, model_id="test-model", api_key="not-a-real-key", base_url=None
    )


def test_judge_uses_configured_json_schema_and_records_usage(monkeypatch: Any) -> None:
    client = FakeClient()
    monkeypatch.setattr(judge_module, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setattr(judge_module, "AsyncOpenAI", lambda **_kwargs: client)
    judge = OpenAICompatibleJudge(_resolved_profile(), maximum_cost_usd=1.0)

    output = judge.generate("Judge the answer", schema=Verdict)

    assert output == Verdict(verdict="supported")
    assert client.request is not None
    assert client.request["response_format"]["type"] == "json_schema"
    assert client.request["model"] == "test-model"
    assert client.request["max_completion_tokens"] == 256
    assert "extra_body" not in client.request
    assert judge.prompt_tokens == 100
    assert judge.completion_tokens == 12
    assert judge.cost_usd == pytest.approx((100 * 2 + 12 * 8) / 1_000_000)


def test_judge_budget_blocks_next_external_call(monkeypatch: Any) -> None:
    client = FakeClient()
    monkeypatch.setattr(judge_module, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setattr(judge_module, "AsyncOpenAI", lambda **_kwargs: client)
    judge = OpenAICompatibleJudge(_resolved_profile(), maximum_cost_usd=0.01)
    judge.cost_usd = 0.01

    with pytest.raises(JudgeBudgetExceeded):
        judge.generate("Do not send")
    assert client.calls == 0


def test_explicit_unlimited_judge_mode_does_not_apply_spend_ceiling(monkeypatch: Any) -> None:
    client = FakeClient()
    monkeypatch.setattr(judge_module, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setattr(judge_module, "AsyncOpenAI", lambda **_kwargs: client)
    judge = OpenAICompatibleJudge(_resolved_profile(), maximum_cost_usd=None)
    judge.generate("Uncapped test request", schema=Verdict)

    assert client.calls == 1
    assert judge.cost_usd is not None


def test_judge_stops_if_provider_omits_cost_usage(monkeypatch: Any) -> None:
    client = FakeClient()
    original_create = client.create

    def create_without_usage(**kwargs: Any) -> Any:
        response = original_create(**kwargs)
        response.usage = None
        return response

    client.chat.completions.create = create_without_usage
    monkeypatch.setattr(judge_module, "OpenAI", lambda **_kwargs: client)
    monkeypatch.setattr(judge_module, "AsyncOpenAI", lambda **_kwargs: client)
    judge = OpenAICompatibleJudge(_resolved_profile(), maximum_cost_usd=1.0)
    judge.generate("First request")

    with pytest.raises(JudgeBudgetExceeded, match="usage unavailable"):
        judge.generate("Would be unbudgeted")
    assert client.calls == 1


def test_default_deepseek_profile_uses_environment_key_and_configured_model(monkeypatch: Any) -> None:
    from pathlib import Path

    config_path = Path(__file__).resolve().parents[3] / "evals" / "judge-config.example.yaml"
    config = load_judge_configuration(config_path)
    monkeypatch.delenv("EVAL_DEEPSEEK_MODEL_ID", raising=False)
    monkeypatch.delenv("EVAL_DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-secret")

    profile = config.select()

    assert profile.name == "deepseek"
    assert profile.model_id == "deepseek-flash"
    assert profile.base_url == "https://api.deepseek.com"
    assert profile.settings.extra_body == {"thinking": {"type": "disabled"}}
    assert "test-secret" not in str(profile.manifest())
    assert profile.manifest()["profile"] == "deepseek"


def test_deepseek_profile_allows_model_and_endpoint_environment_overrides(monkeypatch: Any) -> None:
    from pathlib import Path

    config_path = Path(__file__).resolve().parents[3] / "evals" / "judge-config.example.yaml"
    config = load_judge_configuration(config_path)
    monkeypatch.setenv("EVAL_DEEPSEEK_MODEL_ID", "deepseek-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-secret")
    monkeypatch.setenv("EVAL_DEEPSEEK_BASE_URL", "https://deepseek.example/v1")
    assert config.select("deepseek").base_url == "https://deepseek.example/v1"
    assert config.select("deepseek").model_id == "deepseek-test"


def test_local_env_loader_imports_only_existing_shared_key(tmp_path: Any, monkeypatch: Any) -> None:
    local_env = tmp_path / ".env"
    local_env.write_text(
        "DEEPSEEK_API_KEY=local-test-key\nCHAT_MODEL_PROVIDER=deepseek\n"
        "DEEPSEEK_MODEL=deepseek-flash\nUNRELATED_SECRET=do-not-load\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("CHAT_MODEL_PROVIDER", raising=False)
    monkeypatch.delenv("DEEPSEEK_MODEL", raising=False)
    monkeypatch.delenv("UNRELATED_SECRET", raising=False)

    load_deepseek_api_key(local_env)

    assert os.environ["DEEPSEEK_API_KEY"] == "local-test-key"
    assert os.environ["CHAT_MODEL_PROVIDER"] == "deepseek"
    assert os.environ["DEEPSEEK_MODEL"] == "deepseek-flash"
    assert "UNRELATED_SECRET" not in os.environ


def test_local_env_loader_preserves_process_key(tmp_path: Any, monkeypatch: Any) -> None:
    local_env = tmp_path / ".env"
    local_env.write_text("DEEPSEEK_API_KEY=file-key\n", encoding="utf-8")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "process-key")

    load_deepseek_api_key(local_env)

    assert os.environ["DEEPSEEK_API_KEY"] == "process-key"


def test_local_env_loader_builds_python_database_url_without_jdbc_confusion(
    tmp_path: Any, monkeypatch: Any
) -> None:
    local_env = tmp_path / ".env"
    local_env.write_text(
        "POSTGRES_USER=rag-user\nPOSTGRES_PASSWORD=local-db-secret\nPOSTGRES_DB=rag-db\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DATABASE_URL", raising=False)

    load_deepseek_api_key(local_env, include_database=True)

    database_url = make_url(os.environ["DATABASE_URL"])
    assert database_url.drivername == "postgresql+psycopg"
    assert database_url.username == "rag-user"
    assert database_url.database == "rag-db"
    assert database_url.host == "127.0.0.1"
    assert database_url.port == 5432


def test_hash_signed_suite_content_is_approved_without_approving_live_execution() -> None:
    from pathlib import Path

    suite_path = Path(__file__).resolve().parents[3] / "evals" / "answer-quality-draft-v1.jsonl"
    cases = load_approved_suite(suite_path)

    assert len(cases) == 15
    assert all(case.language == "en" for case in cases)


def test_custody_attestation_binds_reviewed_suite_and_verified_corpus(tmp_path: Any) -> None:
    suite_path = tmp_path / "holdout.jsonl"
    manifest_path = tmp_path / "corpus-manifest.json"
    signoff_path = tmp_path / "holdout-signoff.json"
    case = _approved_case("reviewed-001", "ANSWER").model_dump(by_alias=True)
    suite_bytes = (json.dumps(case, sort_keys=True) + "\n").encode("utf-8")
    suite_path.write_bytes(suite_bytes)
    manifest_path.write_text(
        json.dumps(
            {
                "datasetVersion": "answer-quality-draft-v1",
                "runtimeSnapshotVerified": True,
                "deepSeekProcessingApproved": True,
            }
        ),
        encoding="utf-8",
    )
    signoff = {
        "schemaVersion": "reviewed-evaluation-custody-v1",
        "datasetVersion": "answer-quality-draft-v1",
        "suitePath": suite_path.name,
        "suiteSha256": hashlib.sha256(suite_bytes).hexdigest(),
        "custodian": "repository owner",
        "reviewer": "repository owner",
        "approvedAt": "2026-12-01",
        "approvedCaseIds": ["reviewed-001"],
        "deferredCaseIds": [],
        "approvalScope": "suite-content-only",
        "liveEvaluationApproved": False,
        "corpusManifestSha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
    }
    signoff_path.write_text(json.dumps(signoff), encoding="utf-8")

    assert len(load_approved_suite(suite_path, signoff_path, manifest_path)) == 1

    manifest_path.write_text('{"runtimeSnapshotVerified": false}', encoding="utf-8")
    with pytest.raises(SuiteApprovalRequired, match="changed after custodian attestation"):
        load_approved_suite(suite_path, signoff_path, manifest_path)


def test_capture_rejects_answer_citation_outside_supplied_context() -> None:
    capture = {
        "schemaVersion": "rag-turn-capture-v1",
        "backend": "java",
        "caseId": "example-001",
        "datasetVersion": "answer-quality-draft-v1",
        "input": "Question",
        "actualOutput": "Answer",
        "groundingStatus": "CITATIONS_PRESENT",
        "answerProvider": "test",
        "answerModel": "fixed",
        "retrievalConfiguration": {"queryPlannerExecutionMode": "DETERMINISTIC"},
        "promptContext": "",
        "retrievalContext": [],
        "citations": ["S1"],
        "retrievalDurationMs": 0,
        "generationDurationMs": 0,
        "totalDurationMs": 0,
    }
    with pytest.raises(ValidationError, match="absent from its supplied context"):
        RagTurnCapture.model_validate(capture)


def test_capture_loader_rejects_mixed_backend_and_duplicate_ids(tmp_path: Any) -> None:
    capture = {
        "schemaVersion": "rag-turn-capture-v1",
        "backend": "java",
        "caseId": "example-001",
        "datasetVersion": "answer-quality-draft-v1",
        "input": "Question",
        "actualOutput": "Answer",
        "groundingStatus": "CITATIONS_PRESENT",
        "answerProvider": "test",
        "answerModel": "fixed",
        "retrievalConfiguration": {"queryPlannerExecutionMode": "DETERMINISTIC"},
        "promptContext": "context",
        "retrievalContext": [
            {
                "citationId": "S1",
                "sourceDocumentId": "doc-public-sample",
                "documentVersion": 1,
                "chunkId": "chunk-1",
                "section": None,
                "text": "source text",
            }
        ],
        "citations": ["S1"],
        "retrievalDurationMs": 1,
        "generationDurationMs": 2,
        "totalDurationMs": 3,
    }
    path = tmp_path / "captures.jsonl"
    path.write_text(json.dumps(capture) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="backend other than python"):
        load_captures(path, "python", {"example-001"})

    capture["backend"] = "python"
    path.write_text(json.dumps(capture) + "\n" + json.dumps(capture) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate case IDs"):
        load_captures(path, "python", {"example-001"})


def test_scoring_uses_canned_metrics_and_checks_abstention_deterministically(monkeypatch: Any) -> None:
    class CannedMetric:
        """Offline stand-in for a DeepEval metric; it never creates an API client."""

        score = None
        reason = None

        def measure(self, _test_case: Any) -> None:
            self.score = 0.8
            self.reason = "canned metric result"

    class CannedJudge:
        prompt_tokens = 0
        completion_tokens = 0
        cost_usd = 0.0
        maximum_cost_usd = 1.0

    monkeypatch.setattr(scoring_module, "_metrics", lambda _judge: [CannedMetric()])
    answer_case = _approved_case("answer-case", "ANSWER")
    abstain_case = _approved_case("abstain-case", "ABSTAIN_UNANSWERABLE")
    answer_capture = _capture("answer-case", "CITATIONS_PRESENT", ["S1"])
    abstain_capture = _capture("abstain-case", "INSUFFICIENT_EVIDENCE", [])
    profile = _resolved_profile()

    report = scoring_module.score_captures(
        [answer_case, abstain_case],
        {"answer-case": answer_capture, "abstain-case": abstain_capture},
        profile,
        cast(OpenAICompatibleJudge, CannedJudge()),
    )

    assert report["status"] == "SUCCEEDED"
    assert report["deterministicDisposition"] == {"correct": 2, "count": 2, "accuracy": 1.0}
    assert report["metricResults"] == [
        {
            "caseId": "answer-case",
            "metric": "CannedMetric",
            "status": "SCORED",
            "score": 0.8,
            "reason": "canned metric result",
        }
    ]


def test_capture_artifact_is_private_and_never_written_into_repository(tmp_path: Any) -> None:
    output = tmp_path / "private" / "capture.jsonl"
    write_jsonl_private(output, [{"source": "synthetic text"}])

    assert output.exists()
    assert output.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="outside the repository"):
        write_jsonl_private(Path(__file__).resolve().parents[3] / "evals" / "unsafe.jsonl", [])


def _approved_case(case_id: str, disposition: str) -> AnswerQualityCase:
    return AnswerQualityCase.model_validate(
        {
            "schemaVersion": "answer-quality-draft-v1",
            "draftId": case_id,
            "sourceScenarioIds": ["test-source"],
            "category": "FACT_LOOKUP",
            "reviewStatus": "APPROVED",
            "user": "alice",
            "input": "Question",
            "expectedDisposition": disposition,
            "expectedOutput": "Expected answer",
            "requiredFacts": ["fact"] if disposition == "ANSWER" else [],
            "mustNotClaim": [],
            "expectedCitationSources": ["doc-source"] if disposition == "ANSWER" else [],
            "evidence": [{"sourceDocumentId": "doc-source", "excerpt": "source text"}]
            if disposition == "ANSWER"
            else [],
        }
    )


def _capture(case_id: str, status: str, citations: list[str]) -> RagTurnCapture:
    context = (
        [
            {
                "citationId": "S1",
                "sourceDocumentId": "doc-source",
                "documentVersion": 1,
                "chunkId": "chunk-1",
                "section": None,
                "text": "source text",
            }
        ]
        if status == "CITATIONS_PRESENT"
        else []
    )
    return RagTurnCapture.model_validate(
        {
            "schemaVersion": "rag-turn-capture-v1",
            "backend": "python",
            "caseId": case_id,
            "datasetVersion": "answer-quality-draft-v1",
            "input": "Question",
            "actualOutput": "Answer [S1]" if citations else "I could not find sufficient evidence.",
            "groundingStatus": status,
            "answerProvider": "test",
            "answerModel": "fixed",
            "retrievalConfiguration": {"queryPlannerExecutionMode": "DETERMINISTIC"},
            "promptContext": "source text" if context else "",
            "retrievalContext": context,
            "citations": citations,
            "retrievalDurationMs": 1,
            "generationDurationMs": 2,
            "totalDurationMs": 3,
        }
    )

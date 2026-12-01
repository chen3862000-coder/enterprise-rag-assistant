"""Run DeepEval metrics against approved, immutable backend captures."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from statistics import mean
from typing import Any
from uuid import uuid4

from deepeval.metrics import (
    AnswerRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
    FaithfulnessMetric,
)
from deepeval.test_case import LLMTestCase

from eval_runner.contracts import AnswerQualityCase, RagTurnCapture
from eval_runner.judge import JudgeBudgetExceeded, OpenAICompatibleJudge
from eval_runner.judge_config import ResolvedJudgeProfile


def score_captures(
    cases: list[AnswerQualityCase],
    captures: dict[str, RagTurnCapture],
    profile: ResolvedJudgeProfile,
    judge: OpenAICompatibleJudge,
) -> dict[str, Any]:
    """Score answerable turns and report deterministic abstention-contract outcomes."""

    started_at = datetime.now(UTC)
    metric_rows: list[dict[str, Any]] = []
    scenario_rows: list[dict[str, Any]] = []
    for case in cases:
        capture = captures[case.draft_id]
        scenario_rows.append(_scenario_result(case, capture))
        metric_rows.extend(_score_case(case, capture, judge))
    return _build_report(cases, captures, profile, judge, started_at, scenario_rows, metric_rows)


def _scenario_result(case: AnswerQualityCase, capture: RagTurnCapture) -> dict[str, Any]:
    """Record outcome indicators that do not need an LLM judge."""

    return {
        "caseId": case.draft_id,
        "category": case.category,
        "expectedDisposition": case.expected_disposition,
        "actualGroundingStatus": capture.grounding_status,
        "dispositionCorrect": _disposition_correct(case, capture),
        "retrievalContextCount": len(capture.retrieval_context),
        "citationCount": len(capture.citations),
        "answerPromptTokens": capture.answer_prompt_tokens,
        "answerCompletionTokens": capture.answer_completion_tokens,
    }


def _score_case(
    case: AnswerQualityCase,
    capture: RagTurnCapture,
    judge: OpenAICompatibleJudge,
) -> list[dict[str, Any]]:
    """Apply generator/retriever metrics only when an answer was expected and evidence was supplied."""

    if case.expected_disposition != "ANSWER":
        return []
    if not capture.retrieval_context or capture.grounding_status != "CITATIONS_PRESENT":
        return _not_evaluated(case.draft_id, "NO_ADMITTED_ANSWER_CONTEXT")
    test_case = _test_case(case, capture)
    return [_measure_metric(case.draft_id, metric, test_case, judge) for metric in _metrics(judge)]


def _test_case(case: AnswerQualityCase, capture: RagTurnCapture) -> LLMTestCase:
    """Map one immutable capture and its reviewed reference into DeepEval's RAG test case."""

    return LLMTestCase(
        name=case.draft_id,
        input=case.input,
        actual_output=capture.actual_output,
        expected_output=case.expected_output,
        retrieval_context=[context.text for context in capture.retrieval_context],
        tags=[case.category, capture.backend],
    )


def _measure_metric(
    case_id: str, metric: Any, test_case: LLMTestCase, judge: OpenAICompatibleJudge
) -> dict[str, Any]:
    """Return a score row; provider errors remain visible as NOT_EVALUATED, never as passes."""

    if (
        judge.maximum_cost_usd is not None
        and judge.cost_usd is not None
        and judge.cost_usd >= judge.maximum_cost_usd
    ):
        return _metric_not_evaluated(case_id, metric, "BUDGET_LIMIT_REACHED")
    try:
        metric.measure(test_case)
        score = metric.score
        return {
            "caseId": case_id,
            "metric": metric.__class__.__name__,
            "status": "SCORED" if score is not None else "NOT_EVALUATED",
            "score": score,
            "reason": metric.reason,
        }
    except JudgeBudgetExceeded:
        return _metric_not_evaluated(case_id, metric, "BUDGET_LIMIT_REACHED")
    except Exception as error:  # each judge failure is visible and cannot become a pass
        return _metric_not_evaluated(case_id, metric, _safe_error(error))


def _build_report(
    cases: list[AnswerQualityCase],
    captures: dict[str, RagTurnCapture],
    profile: ResolvedJudgeProfile,
    judge: OpenAICompatibleJudge,
    started_at: datetime,
    scenario_rows: list[dict[str, Any]],
    metric_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Create a per-profile result without pooling different backends or judge models."""

    aggregate = _aggregate(metric_rows)
    not_evaluated_count = sum(row["status"] == "NOT_EVALUATED" for row in metric_rows)
    return {
        "schemaVersion": "deepeval-answer-report-v1",
        "runId": str(uuid4()),
        "status": "PARTIAL" if not_evaluated_count else "SUCCEEDED",
        "startedAt": started_at.isoformat(),
        "completedAt": datetime.now(UTC).isoformat(),
        "backend": next(iter(captures.values())).backend,
        "datasetVersion": next(iter(captures.values())).dataset_version,
        "judge": profile.manifest(),
        "deepevalVersion": _deepeval_version(),
        "scenarioCount": len(cases),
        "notEvaluatedMetricCount": not_evaluated_count,
        "metrics": aggregate,
        "deterministicDisposition": _disposition_metrics(scenario_rows),
        "answerTokenUsage": _answer_token_usage(list(captures.values())),
        "judgeUsage": _judge_usage(judge),
        "scenarios": scenario_rows,
        "metricResults": metric_rows,
    }


def _disposition_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate deterministic answer/abstention contract results with denominator."""

    correct = sum(bool(row["dispositionCorrect"]) for row in rows)
    return {"correct": correct, "count": len(rows), "accuracy": correct / len(rows) if rows else 0.0}


def _judge_usage(judge: OpenAICompatibleJudge) -> dict[str, Any]:
    """Project provider-reported judge usage and the approved spending ceiling."""

    return {
        "promptTokens": judge.prompt_tokens,
        "completionTokens": judge.completion_tokens,
        "costUsd": judge.cost_usd,
        "maximumCostUsd": judge.maximum_cost_usd,
    }


def _metrics(judge: OpenAICompatibleJudge) -> list[Any]:
    """Build score-only LLM metrics; v1 does not impose uncalibrated thresholds."""

    return [
        FaithfulnessMetric(model=judge, threshold=None, eval_mode="llm", async_mode=False),
        AnswerRelevancyMetric(model=judge, threshold=None, eval_mode="llm", async_mode=False),
        ContextualPrecisionMetric(model=judge, threshold=None, eval_mode="llm", async_mode=False),
        ContextualRecallMetric(model=judge, threshold=None, eval_mode="llm", async_mode=False),
    ]


def _disposition_correct(case: AnswerQualityCase, capture: RagTurnCapture) -> bool:
    """Check answer-vs-abstain behavior without asking an LLM to judge access control."""

    if case.expected_disposition == "ANSWER":
        return capture.grounding_status == "CITATIONS_PRESENT" and bool(capture.citations)
    return capture.grounding_status == "INSUFFICIENT_EVIDENCE" and not capture.citations


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate each metric independently and preserve not-evaluated denominators."""

    by_name: dict[str, list[float]] = defaultdict(list)
    evaluated: dict[str, int] = defaultdict(int)
    for row in rows:
        if row["status"] == "SCORED" and row["score"] is not None:
            by_name[row["metric"]].append(float(row["score"]))
        if row["status"] == "NOT_EVALUATED":
            evaluated[f"{row['metric']}:notEvaluated"] += 1
    result: dict[str, Any] = {
        name: {"mean": mean(scores), "evaluatedCount": len(scores)} for name, scores in by_name.items()
    }
    for key, count in evaluated.items():
        name = key.removesuffix(":notEvaluated")
        result.setdefault(name, {"mean": None, "evaluatedCount": 0})
        result[name]["notEvaluatedCount"] = count
    return result


def _answer_token_usage(captures: list[RagTurnCapture]) -> dict[str, Any]:
    """Aggregate answer-provider tokens when the backend returned usage metadata."""

    with_usage = [
        capture
        for capture in captures
        if capture.answer_prompt_tokens is not None and capture.answer_completion_tokens is not None
    ]
    return {
        "casesWithUsage": len(with_usage),
        "caseCount": len(captures),
        "promptTokens": sum(capture.answer_prompt_tokens or 0 for capture in with_usage),
        "completionTokens": sum(capture.answer_completion_tokens or 0 for capture in with_usage),
        "costUsd": None,
        "costNote": "Answer-provider pricing is not configured in the capture artifact.",
    }


def _safe_error(error: Exception) -> str:
    """Return a bounded error category without echoing provider prompts or response bodies."""

    return type(error).__name__


def _not_evaluated(case_id: str, reason: str) -> list[dict[str, Any]]:
    """Record all four planned judge measures as unavailable for one answerable case."""

    metric_types = (
        FaithfulnessMetric,
        AnswerRelevancyMetric,
        ContextualPrecisionMetric,
        ContextualRecallMetric,
    )
    return [
        {
            "caseId": case_id,
            "metric": metric.__name__,
            "status": "NOT_EVALUATED",
            "score": None,
            "reason": reason,
        }
        for metric in metric_types
    ]


def _metric_not_evaluated(case_id: str, metric: Any, reason: str) -> dict[str, Any]:
    """Project a skipped metric into the same row shape as provider results."""

    return {
        "caseId": case_id,
        "metric": metric.__class__.__name__,
        "status": "NOT_EVALUATED",
        "score": None,
        "reason": reason,
    }


def _deepeval_version() -> str:
    """Read the installed SDK version for the run report."""

    from importlib.metadata import version

    return version("deepeval")

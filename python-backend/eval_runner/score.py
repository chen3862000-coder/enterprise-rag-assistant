"""Score approved backend captures; real judge calls require an exact run approval."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from eval_runner.artifacts import write_json_private
from eval_runner.judge import OpenAICompatibleJudge
from eval_runner.judge_config import JudgeConfiguration, load_judge_configuration
from eval_runner.local_env import load_deepseek_api_key
from eval_runner.scoring import score_captures
from eval_runner.suite import (
    load_approved_suite,
    load_captures,
    sha256_file,
    validate_corpus_manifest,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SUITE = REPOSITORY_ROOT / "evals" / "answer-quality-draft-v1.jsonl"
DEFAULT_CONFIG = REPOSITORY_ROOT / "evals" / "judge-config.example.yaml"
DEFAULT_OUTPUT = Path.home() / ".cache" / "enterprise-rag-assistant" / "evals" / "reports"


@dataclass(frozen=True)
class PreparedScoreRun:
    """Validated signed-off cases, backend captures, selected judge profile, and approval hash."""

    cases: list[Any]
    captures: dict[str, Any]
    configuration: JudgeConfiguration
    profile_name: str
    profile_settings: Any
    manifest: dict[str, Any]
    fingerprint: str


def main() -> int:
    """Run a dry-run plan or an explicitly approved DeepEval profile against captures."""

    arguments = _parser().parse_args()
    if arguments.unlimited_cost and arguments.maximum_cost_usd is not None:
        raise ValueError("Choose either --unlimited-cost or --maximum-cost-usd, not both")
    if not arguments.unlimited_cost and (
        arguments.maximum_cost_usd is None or arguments.maximum_cost_usd <= 0
    ):
        raise ValueError("Select a positive --maximum-cost-usd or explicitly pass --unlimited-cost")
    load_deepseek_api_key()
    prepared = _prepare_run(arguments)
    plan = {
        "runPlan": prepared.manifest,
        "approvalFingerprint": prepared.fingerprint,
        "requiresUserApproval": True,
    }
    if not arguments.execute:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return 0
    return _execute_run(arguments, prepared)


def _prepare_run(arguments: argparse.Namespace) -> PreparedScoreRun:
    """Validate suite/captures and compute the non-secret run fingerprint."""

    suite_path = arguments.suite.resolve()
    capture_path = arguments.captures.resolve()
    config_path = arguments.judge_config.resolve()
    signoff_path = arguments.signoff.resolve() if arguments.signoff else None
    corpus_manifest_path = (
        arguments.corpus_manifest.resolve()
        if arguments.corpus_manifest
        else suite_path.with_name("corpus-manifest-candidate.json")
    )
    cases = load_approved_suite(suite_path, signoff_path, corpus_manifest_path)
    profile_config: JudgeConfiguration = load_judge_configuration(config_path)
    profile_settings = _profile_settings(profile_config, arguments.profile)
    profile_name = arguments.profile or profile_config.default_profile
    if not profile_name:
        raise ValueError("Select a configured judge profile")
    configured_model_id = os.environ.get(profile_settings.model_id_env, "").strip()
    if not configured_model_id:
        configured_model_id = profile_settings.model_id_default or f"<set {profile_settings.model_id_env}>"
    captures = load_captures(capture_path, arguments.backend, {case.draft_id for case in cases})
    manifest = _manifest(
        suite_path,
        capture_path,
        config_path,
        signoff_path or _default_signoff_path(suite_path),
        corpus_manifest_path,
        arguments.backend,
        profile_name,
        configured_model_id,
        arguments.maximum_cost_usd,
        profile_settings,
        captures,
    )
    fingerprint = _fingerprint(manifest)
    return PreparedScoreRun(
        cases,
        captures,
        profile_config,
        profile_name,
        profile_settings,
        manifest,
        fingerprint,
    )


def _execute_run(arguments: argparse.Namespace, prepared: PreparedScoreRun) -> int:
    """Make sequential external judge calls only after approval and budget validation."""

    if arguments.approval_fingerprint != prepared.fingerprint:
        raise ValueError("Approval fingerprint does not match the current dataset/configuration/run plan")
    _confirm_interactively(prepared.fingerprint, arguments.confirmation_fingerprint)
    profile = prepared.configuration.select(prepared.profile_name)
    maximum_cost = None if arguments.unlimited_cost else arguments.maximum_cost_usd
    _require_budget(profile, maximum_cost)
    judge = OpenAICompatibleJudge(profile, maximum_cost_usd=maximum_cost)
    report = score_captures(prepared.cases, prepared.captures, profile, judge)
    report["approvalFingerprint"] = prepared.fingerprint
    report["manifest"] = prepared.manifest
    output_path = (
        arguments.output.resolve()
        if arguments.output
        else DEFAULT_OUTPUT / (f"{arguments.backend}-{profile.name}-{prepared.fingerprint[:12]}.json")
    )
    write_json_private(output_path, report)
    print(f"Saved score-only report: {output_path}")
    return 0


def _parser() -> argparse.ArgumentParser:
    """Define explicit backend, profile, budget, and user-approval inputs."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("java", "python"), required=True)
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE)
    parser.add_argument("--signoff", type=Path)
    parser.add_argument("--corpus-manifest", type=Path)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument("--judge-config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--profile", help="Judge profile key from the selected YAML configuration")
    budget = parser.add_mutually_exclusive_group()
    budget.add_argument("--maximum-cost-usd", type=float)
    budget.add_argument("--unlimited-cost", action="store_true", help="Disable the judge spend ceiling")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--execute", action="store_true", help="Make real external judge calls")
    parser.add_argument("--approval-fingerprint")
    parser.add_argument("--confirmation-fingerprint")
    return parser


def _profile_settings(config: JudgeConfiguration, profile_name: str | None) -> Any:
    """Return a configured profile without resolving or displaying credentials."""

    selected = profile_name or config.default_profile
    if not selected or selected not in config.profiles:
        raise ValueError("Select a configured judge profile")
    profile = config.profiles[selected]
    if not profile.enabled:
        raise ValueError(f"Judge profile is disabled: {selected}")
    return profile


def _manifest(
    suite_path: Path,
    capture_path: Path,
    config_path: Path,
    signoff_path: Path,
    corpus_manifest_path: Path,
    backend: str,
    profile_name: str | None,
    model_id: str,
    maximum_cost_usd: float,
    profile_settings: Any,
    captures: dict[str, Any],
) -> dict[str, Any]:
    """Bind approval to exact dataset/capture/config bytes and provider budget."""

    capture_metadata = _capture_metadata(captures)
    judge_metadata = _judge_metadata(profile_settings, model_id)

    signoff = json.loads(signoff_path.read_text(encoding="utf-8"))
    corpus_binding = {}
    if signoff.get("schemaVersion") == "reviewed-evaluation-custody-v1":
        corpus_binding = {
            "corpusManifestPath": str(corpus_manifest_path),
            "corpusManifestSha256": validate_corpus_manifest(
                corpus_manifest_path,
                signoff["corpusManifestSha256"],
                signoff.get("datasetVersion"),
            ),
        }

    return {
        "backend": backend,
        "codeRevision": os.environ.get("EVAL_CODE_REVISION") or _git_revision(),
        **capture_metadata,
        "suitePath": str(suite_path),
        "suiteSha256": sha256_file(suite_path),
        "signoffPath": str(signoff_path),
        "signoffSha256": sha256_file(signoff_path),
        **corpus_binding,
        "capturePath": str(capture_path),
        "captureSha256": sha256_file(capture_path),
        "judgeConfigSha256": sha256_file(config_path),
        "profile": profile_name,
        **judge_metadata,
        "evalMode": "llm",
        "metrics": [
            "FaithfulnessMetric",
            "AnswerRelevancyMetric",
            "ContextualPrecisionMetric",
            "ContextualRecallMetric",
        ],
        "maximumCostUsd": maximum_cost_usd,
        "budgetMode": "UNCAPPED" if maximum_cost_usd is None else "CAPPED",
        "credentialValuesIncluded": False,
    }


def _default_signoff_path(suite_path: Path) -> Path:
    """Resolve the default sidecar name for the approved development suite or a new suite."""

    if suite_path.name == "answer-quality-draft-v1.jsonl":
        return suite_path.with_name("answer-quality-signoff-v1.json")
    return suite_path.with_name(f"{suite_path.stem}-signoff.json")


def _capture_metadata(captures: dict[str, Any]) -> dict[str, Any]:
    """Require matching dataset/model/retrieval settings across one backend capture file."""

    retrieval_configs = {
        json.dumps(item.retrieval_configuration, sort_keys=True) for item in captures.values()
    }
    answer_models = {(item.answer_provider, item.answer_model) for item in captures.values()}
    dataset_versions = {item.dataset_version for item in captures.values()}
    if len(retrieval_configs) != 1 or len(answer_models) != 1 or len(dataset_versions) != 1:
        raise ValueError("Captures must share one dataset version, answer model, and retrieval configuration")
    provider, model = next(iter(answer_models))
    return {
        "datasetVersion": next(iter(dataset_versions)),
        "answerProvider": provider,
        "answerModel": model,
        "retrievalConfiguration": json.loads(next(iter(retrieval_configs))),
    }


def _judge_metadata(profile_settings: Any, model_id: str) -> dict[str, Any]:
    """Record judge settings and endpoint host without serializing credentials."""

    configured_url = (
        os.environ.get(profile_settings.base_url_env, "").strip() if profile_settings.base_url_env else ""
    )
    base_url = configured_url or profile_settings.base_url_default or ""
    return {
        "modelId": model_id,
        "endpointHost": urlparse(base_url).hostname if base_url else "api.openai.com",
        "judgeStructuredOutput": profile_settings.structured_output,
        "judgeTemperature": profile_settings.temperature,
        "judgeInputCostPerMillionUsd": profile_settings.input_cost_per_million_usd,
        "judgeOutputCostPerMillionUsd": profile_settings.output_cost_per_million_usd,
    }


def _fingerprint(manifest: dict[str, Any]) -> str:
    """Create a stable approval token from canonical manifest JSON."""

    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _git_revision() -> str:
    """Record the checkout revision when available without failing offline reports."""

    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPOSITORY_ROOT,
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return "unknown"
    return completed.stdout.strip() or "unknown"


def _confirm_interactively(fingerprint: str, confirmation_fingerprint: str | None) -> None:
    """Require interactive or exact-token confirmation after reviewing the run plan."""

    if not sys.stdin.isatty():
        if confirmation_fingerprint != fingerprint:
            raise ValueError("Non-interactive judge execution requires the exact confirmation fingerprint")
        return
    confirmation = input(f"Type RUN {fingerprint[:12]} to send approved synthetic data to the judge: ")
    if confirmation.strip() != f"RUN {fingerprint[:12]}":
        raise ValueError("Judge run was not confirmed")


def _require_budget(profile: Any, maximum_cost_usd: float | None) -> None:
    """Require price metadata; an explicit uncapped run may omit the spend ceiling."""

    settings = profile.settings
    if settings.input_cost_per_million_usd is None or settings.output_cost_per_million_usd is None:
        raise ValueError("Configure judge input/output prices before executing a real run")


if __name__ == "__main__":
    raise SystemExit(main())

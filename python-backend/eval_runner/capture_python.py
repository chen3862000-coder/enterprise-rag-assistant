"""Capture generated turns from the Python backend after an explicit run-plan approval."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from eval_runner.artifacts import write_jsonl_private
from eval_runner.local_env import load_deepseek_api_key
from eval_runner.suite import load_approved_suite, sha256_file, validate_corpus_manifest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SUITE = REPOSITORY_ROOT / "evals" / "answer-quality-draft-v1.jsonl"
DEFAULT_ARTIFACTS = Path.home() / ".cache" / "enterprise-rag-assistant" / "evals"


def main() -> int:
    """Run answer generation only after matching the reviewed plan fingerprint."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE)
    parser.add_argument("--signoff", type=Path)
    parser.add_argument("--corpus-manifest", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--execute", action="store_true", help="Call the configured answer model")
    parser.add_argument("--approval-fingerprint")
    parser.add_argument("--confirmation-fingerprint")
    return _run_capture(parser.parse_args())


def _run_capture(args: argparse.Namespace) -> int:
    """Resolve and approve the plan before opening storage or calling answer generation."""

    load_deepseek_api_key(include_database=True)
    suite_path = args.suite.resolve()
    from app.settings import get_settings

    settings = get_settings()
    signoff_path = args.signoff.resolve() if args.signoff else None
    corpus_manifest_path = (
        args.corpus_manifest.resolve()
        if args.corpus_manifest
        else suite_path.with_name("corpus-manifest-candidate.json")
    )
    cases = _approved_cases(suite_path, signoff_path, corpus_manifest_path)
    provider_name, model_id = _answer_model(settings)
    if provider_name == "none":
        raise ValueError("Set CHAT_MODEL_PROVIDER to an answer provider before capturing generated turns")
    output = (
        args.output.resolve()
        if args.output
        else DEFAULT_ARTIFACTS / (f"python-captures-{sha256_file(suite_path)[:12]}.jsonl")
    )
    plan = _plan(
        suite_path,
        signoff_path,
        corpus_manifest_path,
        output,
        cases,
        provider_name,
        model_id,
        settings,
    )
    fingerprint = _fingerprint(plan)
    print(json.dumps({"capturePlan": plan, "approvalFingerprint": fingerprint}, indent=2, sort_keys=True))
    if not args.execute:
        print("Dry run only. No database, embedding, or answer-provider calls were made.")
        return 0
    if args.approval_fingerprint != fingerprint:
        raise ValueError("Approval fingerprint does not match the answer capture plan")
    _confirm(fingerprint, args.confirmation_fingerprint)

    captures = _capture_all(cases, settings)
    write_jsonl_private(output, captures)
    print(f"Captured {len(captures)} Python backend turns to {output}")
    return 0


def _capture_all(cases: list[dict[str, Any]], settings: Any) -> list[dict[str, Any]]:
    """Use local embeddings/storage and the configured answer provider after user confirmation."""

    from app.evaluation_capture import capture_answer_scenario
    from app.providers import OllamaEmbeddingProvider, chat_provider
    from app.retrieval import HybridRetriever
    from app.storage import Storage

    storage = Storage()
    embeddings = OllamaEmbeddingProvider()
    retriever = HybridRetriever(storage, embeddings)
    provider = chat_provider()
    return [capture_answer_scenario(case, retriever, storage, provider) for case in cases]


def _approved_cases(
    path: Path,
    signoff_path: Path | None,
    corpus_manifest_path: Path,
) -> list[dict[str, Any]]:
    """Load only signed-off English v1 cases; drafts/deferred cases cannot execute."""

    cases = load_approved_suite(path, signoff_path, corpus_manifest_path)
    return [case.model_dump(by_alias=True) for case in cases]


def _answer_model(settings: Any) -> tuple[str, str]:
    """Describe configured answer generation without resolving or exposing credentials."""

    provider = settings.chat_model_provider.lower()
    if provider == "deepseek":
        return provider, settings.deepseek_model
    return provider, "unresolved"


def _plan(
    suite_path: Path,
    signoff_path: Path | None,
    corpus_manifest_path: Path,
    output_path: Path,
    cases: list[dict[str, Any]],
    provider: str,
    model: str,
    settings: Any,
) -> dict[str, Any]:
    """Bind human approval to dataset, answer model, backend, and retrieval settings."""

    actual_signoff_path = signoff_path or _default_signoff_path(suite_path)
    signoff = json.loads(actual_signoff_path.read_text(encoding="utf-8"))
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
        "backend": "python",
        "suiteSha256": sha256_file(suite_path),
        "signoffPath": str(actual_signoff_path),
        "signoffSha256": sha256_file(actual_signoff_path),
        **corpus_binding,
        "caseCount": len(cases),
        "answerProvider": provider,
        "answerModel": model,
        "embeddingModel": settings.embedding_model,
        "candidateDepth": settings.candidate_depth,
        "fusedDepth": settings.fused_depth,
        "rrfConstant": settings.rrf_constant,
        "outputPath": str(output_path),
        "sourceTextIsSynthetic": True,
    }


def _default_signoff_path(suite_path: Path) -> Path:
    """Resolve sidecar naming for the signed development suite and other sealed suites."""

    if suite_path.name == "answer-quality-draft-v1.jsonl":
        return suite_path.with_name("answer-quality-signoff-v1.json")
    return suite_path.with_name(f"{suite_path.stem}-signoff.json")


def _fingerprint(plan: dict[str, Any]) -> str:
    """Hash canonical non-secret run-plan JSON for the explicit approval checkpoint."""

    data = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _confirm(fingerprint: str, confirmation_fingerprint: str | None) -> None:
    """Require interactive or exact-token approval of the output-producing run plan."""

    if not sys.stdin.isatty():
        if confirmation_fingerprint != fingerprint:
            raise ValueError("Non-interactive capture requires the exact confirmation fingerprint")
        return
    typed = input(f"Type CAPTURE {fingerprint[:12]} after approving this plan: ")
    if typed.strip() != f"CAPTURE {fingerprint[:12]}":
        raise ValueError("Answer capture was not confirmed")


if __name__ == "__main__":
    raise SystemExit(main())

"""Load signed-off answer-quality data and exact backend capture artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel

from eval_runner.contracts import AnswerQualityCase, AnswerQualitySignoff, RagTurnCapture


class SuiteApprovalRequired(ValueError):
    """Raised when draft/deferred labels are requested for a real judge run."""


def sha256_file(path: Path) -> str:
    """Hash the exact input file bytes for a reproducible manifest."""

    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_approved_suite(
    path: Path,
    signoff_path: Path | None = None,
    corpus_manifest_path: Path | None = None,
) -> list[AnswerQualityCase]:
    """Load the exact hash-signed English suite; suite sign-off does not authorize a live run."""

    cases = _read_jsonl(path, AnswerQualityCase)
    signoff_path = signoff_path or _default_signoff_path(path)
    try:
        signoff_data = json.loads(signoff_path.read_text(encoding="utf-8"))
        signoff = AnswerQualitySignoff.model_validate(signoff_data)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        raise SuiteApprovalRequired("A valid answer-quality sign-off manifest is required") from error
    if signoff.suite_sha256 != sha256_file(path):
        raise SuiteApprovalRequired("Suite changed after sign-off; request review and approval again")
    if Path(signoff.suite_path).name != path.name:
        raise SuiteApprovalRequired("Sign-off manifest does not name this answer-quality suite")
    if signoff.live_evaluation_approved:
        raise SuiteApprovalRequired("Suite-content approval cannot authorize a live evaluation run")
    if signoff.schema_version == "reviewed-evaluation-custody-v1":
        if corpus_manifest_path is None:
            raise SuiteApprovalRequired("A hash-bound corpus manifest is required for a custody attestation")
        validate_corpus_manifest(
            corpus_manifest_path,
            signoff.corpus_manifest_sha256 or "",
            signoff.dataset_version,
        )
    case_ids = {case.draft_id for case in cases}
    approved_case_ids = set(signoff.approved_case_ids)
    if len(case_ids) != len(cases):
        raise ValueError("Answer-quality suite contains duplicate case IDs")
    active = [case for case in cases if case.draft_id in approved_case_ids]
    deferred = set(signoff.deferred_case_ids)
    if approved_case_ids | deferred != case_ids:
        raise SuiteApprovalRequired("Sign-off case IDs do not exactly match the suite")
    dataset_deferred = {case.draft_id for case in cases if case.review_status == "DEFERRED_NOT_ENGLISH_V1"}
    if deferred != dataset_deferred:
        raise SuiteApprovalRequired("Deferred case IDs do not match the suite review statuses")
    if not active:
        raise ValueError("The approved answer-quality suite is empty")
    non_english = [case.draft_id for case in active if case.language != "en"]
    if non_english:
        raise ValueError(
            f"English-first evaluation cannot include non-English cases: {', '.join(non_english)}"
        )
    identifiers = [case.draft_id for case in active]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Answer-quality suite contains duplicate draft IDs")
    return active


def validate_corpus_manifest(
    path: Path,
    expected_sha256: str,
    expected_dataset_version: str | None = None,
) -> str:
    """Require the attested manifest to pin a verified runtime snapshot approved for DeepSeek."""

    actual_sha256 = sha256_file(path)
    if actual_sha256 != expected_sha256:
        raise SuiteApprovalRequired("Corpus manifest changed after custodian attestation")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SuiteApprovalRequired("A valid corpus manifest is required") from error
    if manifest.get("runtimeSnapshotVerified") is not True:
        raise SuiteApprovalRequired("Corpus runtime snapshot has not been verified")
    if manifest.get("deepSeekProcessingApproved") is not True:
        raise SuiteApprovalRequired("Corpus manifest does not approve DeepSeek processing")
    if expected_dataset_version and manifest.get("datasetVersion") != expected_dataset_version:
        raise SuiteApprovalRequired("Corpus manifest dataset version does not match custody attestation")
    return actual_sha256


def _default_signoff_path(suite_path: Path) -> Path:
    """Use the approved development signoff by default and a named sidecar for other suites."""

    if suite_path.name == "answer-quality-draft-v1.jsonl":
        return suite_path.with_name("answer-quality-signoff-v1.json")
    return suite_path.with_name(f"{suite_path.stem}-signoff.json")


def load_captures(path: Path, backend: str, expected_case_ids: set[str]) -> dict[str, RagTurnCapture]:
    """Validate complete, single-backend captures and reject stale/extra cases."""

    captures = _read_jsonl(path, RagTurnCapture)
    if any(capture.backend != backend for capture in captures):
        raise ValueError(f"Capture artifact contains a backend other than {backend}")
    by_id = {capture.case_id: capture for capture in captures}
    if len(by_id) != len(captures):
        raise ValueError("Capture artifact contains duplicate case IDs")
    missing = expected_case_ids - by_id.keys()
    unexpected = by_id.keys() - expected_case_ids
    if missing or unexpected:
        raise ValueError(
            f"Capture/suite mismatch; missing={sorted(missing)}, unexpected={sorted(unexpected)}"
        )
    return by_id


def _read_jsonl[ModelT: BaseModel](path: Path, model: type[ModelT]) -> list[ModelT]:
    """Read nonblank UTF-8 JSONL rows with line-numbered validation errors."""

    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            rows.append(model.model_validate(data))
        except (json.JSONDecodeError, ValueError) as error:
            raise ValueError(f"Invalid evaluation JSONL at {path}:{line_number}: {error}") from error
    return rows

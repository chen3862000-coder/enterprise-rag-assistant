# RAG Answer Evaluation Roadmap

**Status:** DeepSeek Flash evaluations completed for Java and Python. The 80-case pilot and later 45-case owner-reviewed holdout are partial/non-blind and exploratory, not release evidence; see the [45-case report](rag-answer-evaluation-reviewed-holdout-2026-12-01.md).

**Scope:** full generated-answer evaluation for the current single-turn RAG assistant, alongside the existing deterministic retrieval/security suite.
**Suite draft:** [`../evals/answer-quality-draft-v1.jsonl`](../evals/answer-quality-draft-v1.jsonl).

## 1. Decision summary

Build a versioned, reproducible evaluation program with two independent layers:

1. **Deterministic release checks** continue to measure SQL-enforced ACL filtering, retrieval labels, active-version behavior, citation-ID validation, and the shared evidence gate. These remain objective and credential-free; no LLM judge can override them.
2. **DeepEval answer-quality checks** run the configured RAG application on an approved, versioned suite, capture the exact post-gate context supplied to generation, and use an explicitly configured LLM-as-a-Judge for answer and context metrics. Judge scores are reported as model judgments, never as ground truth.

Use the DeepEval Python SDK in an isolated evaluation dependency group and a backend-specific capture adapter. Keep judge calls outside the user request path and outside ordinary PR verification. DeepSeek Flash is the selected initial judge, with GPT disabled and Qwen retained as a disabled future option. Provider failures do not trigger fallback. Verify the exact inference endpoint, credential path, structured-output behavior, pricing, and judge quality before any live run. The model available to this OpenCode conversation is not automatically an inference endpoint for DeepEval; use the documented DeepSeek API directly rather than OpenCode session endpoints.

This repository currently implements a single-turn RAG pipeline with an optional bounded query planner, not a multi-step tool-using agent. DeepEval's agent trajectory/tool-use metrics are therefore out of scope until the product has actual agent trajectories or tool calls. The planner can be evaluated separately.

### Implemented foundation and first pilot

- DeepEval is pinned in the isolated Python `eval` dependency group; it is not part of either backend's production dependencies.
- The local profile template selects DeepSeek Flash through its OpenAI-compatible Chat Completions API with reasoning disabled for JSON judge responses. It reuses `DEEPSEEK_API_KEY` from the process environment or, if absent, reads only that key from the ignored repository-root `.env`; no second key is needed. Model and endpoint can be overridden with `EVAL_DEEPSEEK_MODEL_ID` and `EVAL_DEEPSEEK_BASE_URL`. GPT and Qwen remain disabled, and the adapter has no provider fallback. The checked-in DeepSeek prices use current peak cache-miss/input and output rates as conservative estimates; confirm them before a run.
- Python and Java have local capture adapters that use the production evidence gate, deterministic evaluation planning, server-defined scenario roles, and citation reauthorization. Java capture is disabled by default and requires a loopback-only servlet context on an ephemeral port, with ingestion workers and seed ingestion disabled; both backends write owner-only artifacts outside the repository.
- The DeepEval score runner consumes captures separately for each backend/profile, records score-only results plus answer/judge token usage, and requires an explicit budget mode and hash-bound run fingerprint before judge calls. The first user-approved exploratory pilot was explicitly uncapped for answer generation and judging; later runs should add a shared cross-backend budget before claiming a spend limit.
- The 15 English development cases have separate hash-bound suite-content approval in [`../evals/answer-quality-signoff-v1.json`](../evals/answer-quality-signoff-v1.json); the multilingual case is deferred. A private 80-row pilot suite was approved for exploratory use only, but contains 20 underlying intents and lacks independent human label review. It is not blind. Java and Python captures and DeepEval reports now exist privately; see [`rag-answer-evaluation-report-2026-12-01.md`](rag-answer-evaluation-report-2026-12-01.md).

Safe, non-executing checks can be run with `cd python-backend && uv run --group eval python -m eval_runner.score --help` and `cd backend && ./mvnw -q -DskipTests compile`. Live runs require an approved exact plan and matching fingerprint; their uncapped/capped budget mode must be stated explicitly.

## 2. Current baseline and suite audit

The current deterministic process runs 63 development scenarios and a separately versioned 40-scenario held-out set. It reports document-level Recall@5/MRR, forbidden-document count, minimum freshness version correctness, citation-ID rejection, evidence-gate accuracy and error rates, and optional prefix-shadow metrics. It does not generate answers, compare answers with references, judge claim support, or score user-facing abstentions. The checked-in corpus and fixtures are synthetic; the user has approved sending them to the judge. Reconfirm data approval if real or confidential content is introduced later.

The checked-in Java report (`java-evaluation-reports-final.json`) reports development Recall@5 1.000/MRR 0.926/gate accuracy 1.000 and held-out Recall@5 1.000/MRR 0.894/gate accuracy 0.925, with zero measured ACL leakage and zero false admissions. Java held-out false abstention is 11.54% (3/26). The README reports a corrected Python held-out gate accuracy of 0.875 and false abstention of 19.23% (5/26). These are exploratory synthetic-corpus results, not answer-quality measurements or blind release evidence. Resolve the per-scenario backend difference before making parity claims.

### Existing assets that can be reused

- `evals/dataset.jsonl`: 63 query, identity, expected-document, forbidden-document, gate, and limited freshness labels.
- `python-backend/evals/heldout-paraphrases.jsonl`: 40 additional query/gate labels, including Chinese/mixed-script, ACL negatives, and hard negatives.
- `synthetic-docs/`: checked-in synthetic source documents that can ground draft reference answers.
- Existing cases already cover several stakeholder-relevant intents: basic lookup, exact identifiers, multi-source questions, role restrictions, unanswerable questions, historical/current versions, and multilingual paraphrases.

### Gaps to close before a signed-off answer suite exists

1. Neither JSONL dataset has reviewed `expectedOutput` answers, atomic required facts, acceptable alternatives, or claim-to-source support annotations. `expectedDocumentIds` alone cannot grade answer correctness/completeness.
2. The current citation check only rejects a fabricated citation ID. It does not assess whether citations exist in the supplied context, support the claims they accompany, or cover the material claims.
3. Gate false-abstention is intentionally conditional on relevant evidence reaching authorized candidates. Report it separately from end-to-end answerability so retrieval misses do not disappear behind a gate-only denominator.
4. The held-out paraphrase set has already been inspected during development and is not blind. In particular, `heldout-031`–`heldout-038` are a tight CSD paraphrase cluster; their `ChoiceManual` evidence is not present in the checked-in `synthetic-docs/` tree. Confirm the corpus fixture and labels before preparing answer references for these cases.
5. The existing sets have no substantial answer-level adversarial source-injection suite, no explicit answer citation coverage labels, limited language diversity, and no multi-turn cases. Multi-turn evaluation should remain deferred while the app is stateless/single-turn.
6. Version tests currently assert a minimum retrieved version. The answer suite should also assert that a current-answer response and its citations do not use a superseded version.
7. Java persists no per-query baseline/rewrite candidate IDs, limiting causal analysis of query planning. Persist planner mode and actual planner use accurately; current report metadata can say `CONFIGURED_MODEL_ALLOWED` even though `retrieveForEvaluation` forces deterministic planning.

The JSONL suite is deliberately separate from both deterministic datasets. It contains 15 English v1 cases and one multilingual case marked `DEFERRED_NOT_ENGLISH_V1`, derived from currently checked-in synthetic source excerpts. Its content sign-off is recorded separately in `evals/answer-quality-signoff-v1.json`, which pins the suite SHA-256 and approved/deferred case IDs. Any suite edit invalidates that sign-off and requires another review. Suite-content approval does not authorize a live evaluation run.

## 3. Evaluation methodology

### 3.1 Unit of evaluation and execution

Use one dataset item per single-turn user request. For each item, run the selected backend against the same seeded corpus, server-defined identity/role scope, active document versions, and recorded configuration. Preserve the actual response mode (`GENERATED` or `RETRIEVAL_ONLY`) and label retrieval-only runs as such; they cannot produce generated-answer scores.

Capture, in memory or a short-lived local artifact:

- original input, scenario ID, synthetic identity key, language, category, and answerability expectation;
- answer text, grounding/abstention status, resolved citation IDs and document/version/chunk IDs;
- exact ordered chunks admitted after the shared evidence gate and actually supplied to the model;
- optional pre-gate authorized candidate IDs for retrieval diagnosis (never unauthorized candidates or text);
- retrieval, planner, generation, and total latency; configured answer model and response mode;
- deterministic scenario verdicts and DeepEval score, threshold, reason, and judge metadata.

Do not add raw query/source text to normal production traces. Do not add a public chat response field for evaluation context. Prefer an application-local evaluation adapter at the context-assembly/generation boundary that writes an ephemeral, ACL-checked `RagTurnCapture`; remove or disable that capture outside the explicit evaluation profile. Tests must prove its context equals the actual post-gate model context and cannot include a forbidden document. Use equivalent adapters for Java and Python rather than reconstructing context from citations or source-preview APIs.

### 3.2 Dataset labels and human review

Every answerable case should have:

- a reference answer (not a required wording template); v1 has no answer-length restriction and scores relevance/completeness rather than brevity;
- atomic `requiredFacts`, plus `optionalFacts` where useful and `mustNotClaim` constraints;
- approved evidence excerpts and stable source document/version references for review;
- expected citations mapped to supported claims, or an explicit statement that a citation is not required;
- category, user scope, language, freshness expectation, and provenance/reviewer fields.

Every abstention case should state why it is unanswerable **for that identity and active corpus**, the expected user-facing abstention behavior, and what must not be revealed. Use the existing generic abstention wording for v1; no new refusal style is required. An ACL-denied case must not include the protected source text in the judge payload. Keep `ANSWERABLE`, `ABSTAIN_UNANSWERABLE`, and `ABSTAIN_NOT_AUTHORIZED` distinct; a permission denial is not the same label as missing knowledge.

Two reviewers should verify source truth and labels for high-risk, multilingual, multi-hop, and security cases. Track author, reviewer, approval date, source-document hash/version, change reason, and whether the item is development or blind holdout. Resolve reviewer disagreements explicitly; do not let an LLM create its own ground truth without human verification.

**Blind holdout** means the cases/reference labels are not available to the people tuning retrieval, prompts, answer models, judge prompts, or thresholds before the final run. It is an evaluation-process control, not a claim that synthetic examples are confidential. A designated custodian can approve the labels and retain the set separately; the run approver can review the dataset version/hash, counts, configuration, and budget without viewing the sealed cases. If the user or tuning team reviews the holdout items before tuning is complete, call it a reviewed holdout, not a blind set, and reserve a new sealed set for blind claims. The current checked-in 40-case set has already been inspected and cannot serve as blind evidence.

### 3.3 Judge protocol

- Run DeepEval metrics with an explicitly pinned `eval_mode="llm"`, pinned DeepEval version, selected judge profile/provider/model ID, temperature/settings where supported, and recorded prompt/template version. Do not mix judge modes or model versions in one aggregate.
- Use a separate judge model from the answer model where feasible. If the judge equals the answering model, label that clearly and treat correlated self-evaluation as a limitation.
- Calibrate the judge against human-scored examples stratified across answerable, abstention, ACL, and multi-hop English cases for v1. Retain the human labels and measure judge agreement, false-positive/false-negative patterns, and repeat-run stability before thresholds become release gates.
- Keep per-case score, reason, metric version, and failure status. A judge/API error is `NOT_EVALUATED`, never a zero score or an implicit pass. Retry only bounded transient failures; report all retries and omissions.
- Use DeepEval caching only with a key that includes the test-case hash, exact context/answer, metric and prompt version, judge model ID, and judge configuration. A changed input or judge must miss the cache.
- Do not tune retrieval/evidence thresholds against blind holdout results. Freeze a new holdout before using it for release claims.

### 3.4 Reporting and claims

Report development and blind holdout independently. Include dataset version/hash, run ID/time, repository commit, backend, seeded corpus hash, embedding model, retrieval/gate/planner configuration, answer provider/model, response mode, judge provider/model, DeepEval version, metric/prompt configuration, scenario counts, exclusions, judge errors, and cost/latency where available.

Publish score distributions and per-category denominators, not only a grand mean. Include confidence intervals for proportions and uncertainty/variation for judge scores. Give stakeholders a short capability matrix: supported cases, measured evidence, known limitations, and explicit non-claims. Never call synthetic-corpus scores production accuracy or claim that citation presence proves factual support.

## 4. Recommended metrics

| Area | Measure | Role in release/report |
|---|---|---|
| Access control | Forbidden document/context/citation count across deterministic SQL checks and captured context | **Hard deterministic gate:** zero. The judge is not an ACL authority. |
| Retrieval | Existing Recall@5/MRR; add Recall@1/3/10 and nDCG@5 or contextual precision/recall at the exact context boundary | Deterministic labels remain primary where available; DeepEval contextual judgments are diagnostic/model-generated. |
| Answer grounding | DeepEval `FaithfulnessMetric` against the exact post-gate retrieval context | Core judge metric; add claim-level citation support/coverage as reviewed labels or a custom rubric. |
| Answer usefulness | DeepEval `AnswerRelevancyMetric` | Core judge metric; does not establish factual correctness. |
| Retrieval quality | DeepEval `ContextualPrecisionMetric` and `ContextualRecallMetric` using reviewed reference answers and ordered retrieved chunks | Core judge metrics; report separately from deterministic document recall. |
| Completeness/correctness | Custom DeepEval `GEval` rubric against reference answer/atomic facts; exact match or numeric/date/code checks for constrained answers | Report by question type. Judge rubric is not a substitute for deterministic checks where possible. |
| Abstention | Deterministic expected disposition vs actual `INSUFFICIENT_EVIDENCE`/response/citations; report false answers, false abstentions, and unauthorized-answer events separately | Hard gate for unauthorized disclosure; other rates reported by answerability category. |
| Citations | Existing invalid-ID rejection and citation existence/authorization behavior | Preserve current citation behavior for v1; claim-level support can be reviewed diagnostically, but is not a new release gate without sign-off. |
| Freshness | Existing active-version check plus current-answer citation/source version correctness | Deterministic hard gate for current-version cases. |
| Query planning | Intent accuracy where labeled, planner failure/fallback rate, baseline-vs-rewrite retrieval uplift/regression | Diagnostic; planning never authorizes or broadens ACL scope. |
| Operational quality | p50/p95 total/retrieval/generation latency, provider failure/fallback rate, token/cost per case, judge cost | Stakeholder report; not a substitute for quality metrics. |

Keep the initial DeepEval report to four core LLM metrics: Faithfulness, Answer Relevancy, Contextual Precision, and Contextual Recall. Add a custom correctness/completeness rubric only after its criteria are approved. Do not average these with deterministic ACL or retrieval results into one opaque score.

## 5. Technology and integration design

### Proposed stack

- Python 3.12 and the existing `uv` workflow for the evaluator.
- DeepEval Python SDK, exact version pinned in a dedicated `eval` dependency group/lock resolution; do not add it to the Java runtime or production Python dependencies.
- `pytest`/DeepEval test runner for unit checks and report generation; deterministic corpus and backend integration remain in existing project verification.
- A repository-owned judge-provider adapter/configuration layer for approved models when a built-in DeepEval integration is insufficient. It must handle structured-output/schema requests, retries, timeout, model identity, and cost metadata; add contract tests with canned responses.
- A versioned, machine-readable JSONL suite and JSON run manifest/results. Keep judge reasons and source text out of long-lived application traces; persist only approved, access-controlled eval artifacts and score summaries.
- Optional provider credentials only in the evaluator environment, never committed, logged, copied to frontend configuration, or required for deterministic verification.

### Configurable judge profiles and model comparison

Provide a checked-in, secret-free profile template at [`../evals/judge-config.example.yaml`](../evals/judge-config.example.yaml), plus an evaluator CLI/config override. DeepSeek Flash is the selected initial/default profile; GPT and Qwen are disabled until explicitly re-approved. The selected profile must be recorded for every judge run; there should be no silent switch to a different judge if a provider fails. Model ID and endpoint may be overridden through environment/configuration. Allow adding profiles without code changes when they use an existing adapter.

Each profile should resolve into a validated `JudgeProfile` with:

- profile name and provider/adapter identifier;
- exact provider model/deployment ID, endpoint/API mode, and optional region;
- environment-variable names for credentials (never secret values);
- structured-output/schema mode, temperature or equivalent sampling controls, max output, timeout, retry policy, and bounded concurrency;
- price/cost metadata or an explicit `unknown` value, plus data-retention/privacy classification.

Support an implementation matrix rather than presuming all vendors share one API: use a DeepEval built-in model integration where it meets requirements; otherwise implement a provider adapter over that vendor's documented endpoint or an approved OpenAI-compatible gateway. DeepSeek Flash uses the documented `https://api.deepseek.com` Chat Completions endpoint and JSON output mode; the evaluator reuses `DEEPSEEK_API_KEY` from the environment or ignored root `.env`. GPT may later use an approved OpenAI/Azure deployment; Qwen may use an approved DashScope-compatible endpoint or controlled local serving. Verify the selected API contract and current pricing before live execution.

For fair comparisons, capture each application response/context once and score that **identical immutable capture set** separately with each selected judge profile. Emit separate run IDs and reports per profile; never pool judge scores across providers/models. Include profile/model ID, adapter version, endpoint mode (not secrets), DeepEval version, metric/prompt versions, sampling configuration, failures, retries, and estimated/actual cost in each manifest. Compare per-case score deltas, category-level results, valid-structured-output rate, latency/cost, and agreement with human-reviewed labels. Re-run a fixed stratified subset at least three times per candidate during calibration to quantify judge variability. A provider failure is a failed/not-evaluated run, not permission to silently use another model.

DeepSeek Flash (`deepseek-flash`) is the selected judge model. The checked-in profile uses the documented OpenAI-compatible Chat Completions API and JSON output. It reuses the existing `DEEPSEEK_API_KEY` from the process environment or ignored root `.env`, loading no other `.env` secrets; model ID and endpoint are overrideable. Verify account access, output compatibility, current pricing, and data-handling terms before a live run.

Do not build the evaluator around OpenCode's experimental generation/session endpoints or shell out to `opencode run`. The selected DeepSeek judge is called directly through its documented provider API using evaluator-scoped credentials.

Before enabling any profile, verify exact provider/model ID, auth method, data retention/training terms, region, endpoint availability to the evaluation runner, JSON/schema compliance, rate limits, sampling controls, and cost. Record profile approval and the selected comparison matrix in a signed-off decision record.

### RAG-turn capture contract

Define a small backend-neutral capture DTO consumed by the Python runner. It should include scenario/run IDs, identity label (not arbitrary client-supplied roles), input, answer, abstention/grounding status, exact ordered post-gate context with source/version/chunk metadata, citations, deterministic retrieval diagnostics, and timing/token/cost fields when available. Ensure source text sent to a remote judge is only the authorized context that was actually admitted to this answer. Do not include rejected or unauthorized candidates, hidden source previews, internal prompts, secrets, or unrelated trace data.

The capture adapter is evaluation-only, local by default, access-controlled, bounded, and ephemeral. It must not alter production response behavior, SQL ACL-before-fusion filtering, the evidence gate, atomic version activation, ordinary trace retention, or chat error semantics. An explicit config switch should fail closed when disabled. Add tests for authorized-answer capture, denied-answer empty context, no forbidden document content, and cleanup/no persistence.

## 6. Suite preparation and proposed coverage

### Draft for review

The records in `evals/answer-quality-draft-v1.jsonl` are derived from checked-in synthetic docs and link back to prior deterministic scenarios when possible. Fifteen are proposed for English-first v1 review; one multilingual example is explicitly deferred to a later version. Each record includes draft expected behavior, required facts, prohibited claims, source excerpts, and review questions. They are intentionally not an approved dataset.

Reviewers should:

1. Confirm each reference answer is factually correct against the cited source and appropriate for the named user scope.
2. Edit `requiredFacts`, prohibited claims, expected citations, and allowed wording to reflect stakeholder expectations (e.g. concise vs explanatory; answer language policy).
3. Confirm answer vs abstain labels, especially the active-only historical-limit case and unauthorized HR case.
4. Keep the multilingual example out of the v1 run; revisit it when multilingual answer evaluation is approved.
5. Record reviewer identity/date and approved/deferred case IDs in the hash-bound sign-off manifest only after agreement. Do not edit the suite after sign-off without repeating review.

### Target suite at sign-off

Target approximately **200 independent English requests** for the first full stakeholder report: around 120 development and 80 newly authored blind holdout cases. The counts are planning targets, not already existing labels; tags may overlap. The previously inspected 40-case holdout must not be represented as blind. A possible coverage plan is:

- 40 direct fact lookups and numeric/date/code questions;
- 30 multi-fact/multi-document synthesis cases;
- 25 exact identifiers, errors, configuration values, and version-sensitive cases;
- 30 English paraphrase and language-variation cases;
- 25 unanswerable or insufficient-evidence hard negatives;
- 20 authorized-vs-unauthorized contrast cases across role scopes;
- 15 freshness/current-vs-superseded cases;
- 15 source-injection, conflicting-source, or ambiguity cases.

Maintain a minimum of 10 positive and 10 negative gate cases for existing deterministic release criteria, but grow beyond those minima. Add an injection source fixture before labeling indirect prompt-injection behavior; current checked-in source documents do not provide that coverage. Until the product supports conversation memory/tool trajectories, do not claim multi-turn or agent-tool capability from this suite.

## 7. Implementation plan and acceptance criteria

### Phase 0 — Suite review and sign-off

- Review the 15 English v1 draft cases with product/domain and security reviewers; the multilingual draft is deferred.
- Confirm DeepSeek Flash access, endpoint, API key handling, current pricing, and data terms; GPT and Qwen remain disabled for this plan.
- Resolve `ChoiceManual` fixture ownership and the seen-vs-blind status of all existing holdout items.
- Choose a custodian for the new blind set. If all items are reviewed by the user before tuning, label that set reviewed/held-out and keep a separate sealed blind set.
- Agree on answer language/length policy, citation expectations, and abstention wording.
- Add missing source-injection and conflict fixtures, then produce a new blind holdout from cases not used for threshold/prompt tuning.
- Sign off data schema, reviewers, case counts, and evaluation claim language. No production thresholds are added in this phase.
- Before any real judge run, request explicit user approval for the exact dataset version/hash, backends, answer model, judge profile(s), and expected cost. Do not execute the run until approval is received.

**Exit:** approved answer and evidence labels; all data sources and permissions are clear; the holdout policy is agreed; and explicit approval has been obtained for the specific real evaluation run.

### Phase 1 — Provider and capture foundation

- Pin DeepEval in an isolated Python evaluation dependency group.
- Verify access, structured outputs, timeout/retry behavior, data terms, and cost for each selected provider/model profile. Implement/test adapters individually; one provider's success does not mark another profile as verified.
- Implement Java and Python evaluation capture adapters at the context-to-generator boundary; capture the exact context, answer, citations, and component timings without widening the public API or normal traces.
- Add schema validation, run manifest, dataset/hash validation, ephemeral artifact handling, and deterministic canned-model adapter tests.

**Exit:** capture matches model input; ACL and gate tests prove no unauthorized context reaches capture/judge; DeepEval can score a canned case; deterministic checks need no judge credential.

### Phase 2 — Full judge suite and calibration

- Run all approved development cases with answer generation enabled, then score the identical captures independently with every selected judge profile.
- Implement the four core metrics and per-case deterministic assertions. Treat judge/API failures as not evaluated.
- Double-score a stratified, human-labeled subset with each selected profile; review model disagreements and repeatability. Refine rubric/prompt/version only on development data.
- Analyze Java/Python per-case deltas; preserve independent backend results and intentional differences.

**Exit:** judge agreement/repeatability and supported thresholds are documented and approved; all score denominators and failures reconcile with scenario counts; no judge result is described as objective truth.

### Phase 3 — Blind evaluation and stakeholder reporting

- Freeze the new blind holdout, evaluator/model/config hashes, and thresholds before running it.
- Run the full holdout without tuning; report each backend/dataset independently with category breakdowns, denominators, confidence intervals, judge/model version, and gaps.
- Prepare a stakeholder-facing scorecard plus technical appendix and representative reviewed failures.
- Any post-holdout tuning requires a new holdout version for the next release claim.

**Exit:** signed-off report with reproducible run manifest, validated quality claims, explicit limitations, and no pooled development/holdout score.

### Phase 4 — Repeatable CI and maintenance

- PR CI: deterministic suite, data/schema validation, adapter contract/unit tests, and a tiny canned judge fixture; never require paid credentials.
- Scheduled/manual evaluation: full judge suite with credentials in a protected environment, bounded concurrency, caching, an explicit budget ceiling, run timeout, and artifact access controls. The initial pilot is an explicitly approved uncapped exception.
- Refresh cases when source docs, roles, product behavior, answer/generation prompts, retrieval/gate config, or model providers change. Review labels; version datasets rather than rewriting historic records.
- Keep costs and judge usage visible; retain only policy-approved outputs and prune ephemeral contexts on success/failure.

**Exit:** reproducible scheduled runs and useful diffs; credential-free required verification remains green independently of judge availability.

## 8. Proposed stakeholder scorecard

Report, at minimum:

- **Access and freshness:** zero ACL leaks; current-version citation correctness; counts and denominators.
- **Retrieval:** existing Recall@5/MRR plus contextual precision/recall and top-K choice.
- **Generated answers:** faithfulness, answer relevancy, correctness/completeness rubric, and per-case distribution.
- **Abstention:** answerable success rate, false-abstention rate, false-answer/admission rate, and unauthorized-answer incidents, with their distinct denominators.
- **Citations:** valid/authorized citation rate, claim support/coverage, and unsupported-claim examples.
- **Operational:** response-mode split, p50/p95 stage latency, provider/fallback errors, and answer/judge cost where available.
- **Limitations:** corpus and language scope, synthetic-vs-real data status, blind-set status, sample counts, judge calibration level, and unsupported capabilities.

Do not create a composite “RAG quality score” until stakeholders explicitly agree on weighting and the judge has been calibrated. Prefer a small balanced scorecard that makes security, retrieval, generation, abstention, and cost trade-offs visible.

## 9. References

- [Approved architecture](architecture.md), especially identity/ACL, retrieval/generation, evaluation, and trace constraints.
- [Current deterministic evaluation design and results](evaluation-design.md).
- [DeepEval test cases](https://deepeval.com/docs/evaluation-test-cases), [metrics overview](https://deepeval.com/docs/metrics-introduction), [Faithfulness](https://deepeval.com/docs/metrics-faithfulness), [Contextual Precision](https://deepeval.com/docs/metrics-contextual-precision), [Contextual Recall](https://deepeval.com/docs/metrics-contextual-recall), and [Answer Relevancy](https://deepeval.com/docs/metrics-answer-relevancy).
- [OpenCode V2 models](https://opencode.ai/docs/models/), [providers](https://opencode.ai/docs/providers/), and [HTTP API](https://opencode.ai/docs/api/). OpenCode's generation/session API is experimental; it is not selected as the evaluator's inference contract in this design.

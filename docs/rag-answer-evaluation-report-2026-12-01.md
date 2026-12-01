# RAG Answer-Quality Pilot — 2026-12-01

**Status: post-fix pilot completed; exploratory and non-blind. Do not treat these results as independent release evidence or production-quality estimates.**

## Run scope and provenance

- **Dataset:** private `answer-quality-blind-v1` JSONL, 80 rows, SHA-256 `db60dfaf7e800d0b5052e277e4221da5b9414b3e6339b47550ee895a67999c14`.
- **Independence:** the 80 rows are four prompt formulations of 20 underlying intents. The labels did not receive independent human review. The suite was not blind and must not be described as a blind holdout.
- **Corpus:** synthetic Acme sources plus the manually updated `build-vs-buy` document in the local database. The repository owner confirmed that document was synthetic/non-sensitive and approved it for this pilot and DeepSeek processing.
- **Models:** DeepSeek Flash (`deepseek-flash`) generated answers and served as the judge for both backends. Shared answer/judge model introduces correlated self-evaluation; judge scores are not ground truth.
- **Runs:** Java and Python were captured and scored independently. No cross-backend pooling was performed.
- **Budget:** uncapped, as explicitly approved for this first pilot. Do not infer a maximum spend from these reports.
- **Judge:** DeepEval LLM mode; Faithfulness, Answer Relevancy, Contextual Precision, and Contextual Recall. Stored judge costs are estimates from token usage and configured published peak rates, not provider invoices.

## Post-fix results

| Measure | Python | Java |
|---|---:|---:|
| Report status | `SUCCEEDED` | `SUCCEEDED` |
| Scenarios | 80 | 80 |
| Deterministic disposition matches | 80/80 (100%) | 80/80 (100%) |
| Planned answer-metric rows | 224 | 224 |
| Scored metric rows | 224 | 224 |
| Not-evaluated metric rows | 0 | 0 |

The disposition check only verifies answer-vs-abstain behavior and citation/grounding status. **It does not check factual correctness or entailment.**

| Expected behavior slice | Python correct / total | Java correct / total |
|---|---:|---:|
| Answer expected (citation/grounding present) | 56 / 56 | 56 / 56 |
| Abstain: unanswerable | 12 / 12 | 12 / 12 |
| Abstain: not authorized | 12 / 12 | 12 / 12 |

| LLM judge metric | Python mean (evaluated) | Java mean (evaluated) |
|---|---:|---:|
| Faithfulness | 1.000 (56) | 1.000 (56) |
| Answer Relevancy | 0.984 (56) | 0.976 (56) |
| Contextual Precision | 0.991 (56) | 1.000 (56) |
| Contextual Recall | 1.000 (56) | 1.000 (56) |

All 224 planned metric rows scored in each post-fix report. The post-fix changes were developed against this same non-blind pilot set, so these are tuned-pilot results rather than independent validation.

## Pre-fix baseline

The original reports were partial: Python matched the disposition contract on 68/80 cases and scored 178/224 metric rows; Java matched 69/80 and scored 182/224. Each backend had nine answerable-labelled cases with no admitted context. Faithfulness rows also had `ValidationError` (2 per backend) and `ValueError` (8 Python, 4 Java) failures. These reports remain private as the pre-fix baseline.

Offline triage found the expected source excerpts for the nine no-context cases in the checked-in fixtures. Python capture/evaluation had passed conversational wrappers into the gate coverage query instead of the planner's normalized subject; the sensitive-query guard also rejected authorized credential-exposure response guidance. Separately, three hard-negative captures had admitted unrelated evidence. The fixes normalize the gate query, add a narrow safe incident-guidance exception while preserving explicit secret-value rejection, and raise the long-query coverage floor from 0.40 to 0.45. An offline deterministic pass of the 80 cases then matched all expected answer/abstain outcomes in both backends. DeepSeek reasoning was disabled for JSON judge requests; post-fix runs had no evaluator errors. The pre-fix Python denial case that cited `build-vs-buy` was a disposition mismatch against a source retrievable for Alice, not evidence by itself of a protected-source ACL leak.

## Token use and report artifacts

| Backend | Answer tokens (prompt / completion) | Judge tokens (prompt / completion) | Estimated judge cost | Estimated answer-generation cost |
|---|---:|---:|---:|---:|
| Python post-fix | 35,664 / 7,317 (56/80 captures reported usage) | 372,754 / 39,384 | $0.1591 | $0.0195 |
| Java post-fix | 23,579 / 6,231 (56/80 captures reported usage) | 332,708 / 35,162 | $0.1420 | $0.0146 |
| Python pre-fix | 28,883 / 6,864 (50/80 captures reported usage) | 288,978 / 106,500 | $0.2145 | $0.0169 |
| Java pre-fix | 19,064 / 5,906 (49/80 captures reported usage) | 271,674 / 96,877 | $0.1978 | $0.0128 |

Answer-generation estimates apply configured DeepSeek peak-rate estimates to reported tokens; actual billing can differ. The first pre-fix Python judge attempt completed scoring but failed to save its report because its output path was inside the repository. It was rerun successfully; the failed attempt's usage was not retained, so total pilot spend cannot be reconstructed and may be higher than the table estimates. The pilot was explicitly uncapped.

The private mode-0600 reports are in `~/.cache/enterprise-rag-assistant/evals/reports/`:

- Python post-fix: run `0d8bbf97-510f-48f3-baf0-6c95181e532f`, report `python-deepseek-09bf83e11fa3.json`.
- Java post-fix: run `8fbcae67-3713-4bb5-a14b-3dd2199cc20c`, report `java-deepseek-8ab1aa9f50a8.json`.
- Pre-fix baseline reports remain as `python-deepseek-39e4843bad98.json` and `java-deepseek-c0e6a18c7c0d.json`.

No raw answers, source excerpts, or per-case judge reasons are published in this document.

## Interpretation and limitations

- The post-fix reports have complete metric denominators for answerable cases in this suite, but the suite itself remains small and non-independent.
- The pre-fix baseline had nine answerable-labelled cases per backend with no admitted context. The post-fix capture supplied context for all 56 answerable pilot cases; this is specific to the tuned pilot corpus, not evidence that the gate is broadly calibrated.
- The non-blind, 20-intent set is not an independent 80-question benchmark. Labels are not independently reviewed.
- Answer generation and judging used the same model/provider; this can bias agreement and scores.
- A manually updated local document was included. Its provenance was confirmed by the repository owner for this pilot, but the local corpus was not limited to checked-in fixtures.
- These results do not establish production answer accuracy, faithfulness, ACL security, or Java/Python parity. Preserve the deterministic retrieval/security suite as the security authority.

## Verification

The implementation was verified with Java 21 `./mvnw verify` (113 unit tests, 44 PostgreSQL/pgvector integration tests, JaCoCo, PMD, SpotBugs, and architecture checks), Python tests (97 passed, 75.44% coverage), and 15 offline evaluation-runner tests plus Ruff, mypy, `pip-audit`, and `uv lock --check`. No credentials or raw captures are stored in the repository.

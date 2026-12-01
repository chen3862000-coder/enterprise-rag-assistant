# Reviewed RAG Answer-Quality Holdout — 2026-12-01

**Status: completed exploratory reviewed holdout; not blind, not independently reviewed, and not release evidence.** The owner reviewed/sign-off applied to this suite in conversation. The holdout was derived from the repository's already-known synthetic corpus, so it must not be described as a blind benchmark.

## Scope and reproducibility

- **Suite:** 45 English single-turn cases, version `answer-quality-holdout-candidate-v1`, SHA-256 `9719ac90ce3ac2534d86b074e55bc30a8790a2d1fd8ec5e70daefa3dca6de7cc`.
- **Review:** all 45 cases were approved by the repository owner on 2026-12-01; no separate second reviewer. The private sign-off is `answer-quality-holdout-candidate-v1-signoff.json`.
- **Corpus:** isolated PostgreSQL 17/pgvector database seeded from the checked-in synthetic fixtures, 20 logical documents and 21 manifested versions. Fixture content hashes, active-version state, ACL roles, identity mappings, and answer-evidence versions matched. Corpus manifest SHA-256: `da2239d0e097b3d110ea7c3553395d121b3a5403067af19149097adc652ac533`; runtime metadata fingerprint: `9a384753959144b7441751ca6f11db51730d6e8278de14b142467d5fe057ea2f`.
- **Models:** DeepSeek Flash generated answers and judged them, so correlated self-evaluation is a limitation. DeepSeek reasoning was disabled for JSON judge responses.
- **Backends:** Java and Python were captured and scored independently; metrics are not pooled.
- **Budget:** judge scoring had a $1.00 ceiling per backend; reported judge usage was below the cap. Answer-generation captures had no hard spend ceiling. Pricing was not configured in capture artifacts and usage was reported for only 26/45 turns per backend, so answer-generation cost is unknown.
- **Source snapshot:** execution reports record commit `eb4f61f4e257da704448ffb0353f271bffe2a797`. The worktree was dirty; supplementary SHA-256 over the relevant Java/Python source, resources, and dependency/config files was `485b9a9c9241b8d3e1d0f545cd0742282142265ae94da0d1176bab60b606dd2c`.

## Results

| Measure | Python | Java |
|---|---:|---:|
| Report status | `PARTIAL` | `PARTIAL` |
| Scenarios captured | 45 | 45 |
| Deterministic disposition matches | 37/45 (82.22%) | 37/45 (82.22%) |
| Expected-answer cases matched | 25/32 | 25/32 |
| Expected-abstention cases matched | 12/13 | 12/13 |
| Planned judge rows for answerable cases | 128 | 128 |
| Scored judge rows | 100 | 100 |
| Not evaluated: `NO_ADMITTED_ANSWER_CONTEXT` | 28 | 28 |
| Other judge errors | 0 | 0 |

Each backend had seven expected-answer cases without admitted context and one false answer on an unanswerable case. These deterministic mismatches remain failures; they were not used to tune the system. The 13 expected-abstention cases were checked deterministically and not sent for answer-quality judging.

| LLM judge metric (25 evaluated answers each) | Python mean | Java mean |
|---|---:|---:|
| Faithfulness | 1.000 | 1.000 |
| Answer Relevancy | 0.942 | 1.000 |
| Contextual Precision | 0.980 | 1.000 |
| Contextual Recall | 0.920 | 0.860 |

There were no unauthorized or unmanifested source documents in either capture, and no captured citation pointed outside supplied context. These capture checks are not a security certification or proof of ACL behavior beyond these cases. Judge scores are model-generated diagnostics, not factual-accuracy ground truth. Citation presence and disposition agreement do not establish claim entailment.

## Usage and private artifacts

| Backend | Answer tokens (prompt / completion; usage reported for 26/45 captures) | Judge tokens (prompt / completion) | Estimated judge cost |
|---|---:|---:|---:|
| Python | 6,086 / 2,919 | 128,940 / 12,864 | $0.0541 |
| Java | 5,748 / 2,843 | 128,925 / 12,504 | $0.0537 |

Answer-generation cost is unavailable because pricing was not configured; totals are not invoices. The judge costs are provider-reported token usage priced using the configured estimate.

Private reports are stored in `~/.cache/enterprise-rag-assistant/evals/reports/`:

- Python: run `54076ee1-b048-4c61-ae97-01d065c5dc84`, report `python-deepseek-f1e15504d3ce.json`.
- Java: run `dc701e8b-6566-4737-b1a3-3ee464886d49`, report `java-deepseek-33efe62303a4.json`.

Captures and the reviewed suite remain under `~/.cache/enterprise-rag-assistant/evals/blind-v1/`; raw answers, source excerpts, and per-case judge reasons are not published in the repository.

## Limitations

- This is a **reviewed holdout, not a blind set**: the source corpus and candidate-generation process were known to the tuning context, and one person reviewed the cases.
- The 45-case synthetic suite is small and not representative of production traffic.
- Seven answerable cases were not judged because no answer context was admitted. Their absence is a retrieval/gating failure, not a zero judge score.
- Shared answer/judge model, non-independent reviewer, lack of human factuality scoring, and unknown answer-generation cost limit interpretation.
- These results do not establish production answer quality, security, general ACL correctness, or release readiness.

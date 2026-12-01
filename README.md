# Enterprise RAG Assistant

[![Verify](https://github.com/chen3862000-coder/enterprise-rag-assistant/actions/workflows/verify.yml/badge.svg)](https://github.com/chen3862000-coder/enterprise-rag-assistant/actions/workflows/verify.yml)

**Enterprise knowledge. Authorized retrieval. Inspectable sources.**

A portfolio MVP showing document-level authorization, active document versions, hybrid retrieval, source-authorized citations, deterministic evidence sufficiency, offline evaluation, and safe bounded traces. Citation IDs are source references, not claim-level verification. It demonstrates architecture patterns; it is **not a production-ready SaaS service**.

All Acme Enterprise documents are synthetic and safe to publish.

![Knowledge workspace showing the local synthetic-document index](frontend/docs/media/knowledge-workspace.png)

## What Is Implemented

- Markdown, text, extractable-PDF, and bounded CHM HTML ingestion; scanned PDFs/OCR are unsupported.
- Local Ollama embeddings with `nomic-embed-text` and PostgreSQL/pgvector persistence.
- Optional DeepSeek-backed answer generation, configured independently from embeddings.
- ACL-constrained vector, English full-text, multilingual Latin/CJK lexical-term, and exact-identifier retrieval, fused with RRF.
- Optional LLM query understanding and bounded multilingual rewrites, with deterministic timeout/failure fallback and original-query baseline preservation.
- Server-issued demo sessions, role-scoped SQL retrieval, authorized source previews, and citations.
- Durable asynchronous ingestion jobs with bounded batch progress/checkpoints and transactionally activated chunks/version permissions; prior active versions survive failures.
- Explicit restore for disabled/deleted documents; uploads cannot silently reactivate an inactive logical document.
- Separate 63-scenario development and 40-scenario held-out offline retrieval/security reports. Java persists them independently; Python retains separate metrics in its compatibility run. Neither measures generated-answer correctness.
- An exploratory DeepSeek Flash generated-answer pilot with separate Java/Python reports; results are partial and explicitly non-blind. See the [pilot report](docs/rag-answer-evaluation-report-2026-12-01.md) and [methodology](docs/rag-answer-evaluation-roadmap.md).
- Bounded RAG traces, role-scoped trace APIs, 30-day default retention, and low-cardinality metrics.
- React chat, knowledge-management, and evaluation workspaces.

## Architecture

Two independently runnable backend implementations are available: Java/Spring Boot is the default, and Python/FastAPI is selected with the Compose override described in [`docs/python-backend.md`](docs/python-backend.md). Both implement durable ingestion, bounded CHM extraction, multilingual lexical retrieval, a bounded query planner with deterministic fallback, SQL ACL-before-fusion filtering, and the same evidence-gate contract. Session cookies, parser limits/PDF libraries, prefix-shadow support, and evaluation persistence differ. Exact per-scenario equivalence is not yet established; see [`docs/backend-parity.md`](docs/backend-parity.md).

```mermaid
flowchart LR
  UI[React + Vite] -->|same-origin session REST| API[Selected backend: Spring Boot or FastAPI]
  API --> SEC[Demo identity + CSRF]
  API --> ING[Durable ingestion job API]
  ING --> JOB[Worker + checkpoints + atomic versions]
  JOB --> DB
  JOB --> CHM[Bounded CHM HTML parser]
  API --> PLAN[Query-only LLM planner / deterministic fallback]
  PLAN --> RET[Original + bounded variants]
  RET --> ACL[ACL SQL: vector / FTS / multilingual lexical / exact]
  ACL --> RET
  API --> GEN[Optional DeepSeek generation + source-ID checks]
  API --> OBS[Evaluation + traces + metrics]
  ING --> DB[(PostgreSQL + pgvector)]
  RET --> DB
  OBS --> DB
  ING --> OLLAMA[Ollama embeddings]
  JOB --> OLLAMA
  RET --> OLLAMA
  PLAN -. optional bounded call .-> DEEPSEEK[DeepSeek]
  GEN --> DEEPSEEK[DeepSeek ChatModel]
```

More detail is in [`docs/architecture.md`](docs/architecture.md), the [DDD system design](docs/ddd-system-design.md), [`docs/security-design.md`](docs/security-design.md), [`docs/retrieval-design.md`](docs/retrieval-design.md), [`docs/evaluation-design.md`](docs/evaluation-design.md), the [RAG answer evaluation roadmap](docs/rag-answer-evaluation-roadmap.md), and [`docs/local-cluster.md`](docs/local-cluster.md).

## Quick Start

Requirements: Docker Desktop with Compose, a supported JDK 21 for local Java checks, and a DeepSeek API key to generate answers. The first startup downloads the Ollama image/model and may take several minutes.

```bash
cp .env.example .env
# Edit .env and set DEEPSEEK_API_KEY for generated answers.
docker compose up --build -d
```

Open `http://localhost:3000`. The Compose stack runs PostgreSQL/pgvector, Ollama, one-time embedding-model setup, the Spring backend, and the React/Nginx frontend. Synthetic docs seed at backend startup. Ollama pulls `${EMBEDDING_MODEL:-nomic-embed-text}` into its persistent volume.

To select the separate Python implementation without frontend source changes:

```bash
docker compose -f compose.yaml -f compose.python.yaml up --build --wait
```

Use the same Compose files with `down` to stop that selected project. Only one backend service is selected at a time; switching implementations requires a fresh demo login because each backend owns its own session cookie. Python-specific commands and limitations are documented in [`docs/python-backend.md`](docs/python-backend.md).

### Local Cluster Control

For a checked host-level workflow that builds, starts, waits for readiness, and stops the local Compose cluster:

```bash
./scripts/start-cluster.sh
./scripts/start-cluster.sh --backend python
./scripts/stop-cluster.sh
```

Use `--project` and `--port` to isolate a second stack, and `--volumes` on shutdown only when you intend to delete local PostgreSQL/Ollama data. The scripts preserve volumes by default, refuse backend changes within an existing project, and do not prune unrelated Docker resources. See [`docs/local-cluster.md`](docs/local-cluster.md) for prerequisites, switching backends, status/log commands, and troubleshooting.

The app login is a demo identity selector, not password authentication. Compose defaults `CHAT_MODEL_PROVIDER=none`, so generated prose is disabled; retrieval remains available. Query planning is separate: Java defaults to the optional DeepSeek planner (`QUERY_PLANNER_PROVIDER=deepseek`, 5-second timeout) and falls back deterministically when disabled, unconfigured, invalid, or timed out. Offline Java evaluation forces deterministic planning. Set `DEEPSEEK_API_KEY` and `CHAT_MODEL_PROVIDER=deepseek` independently to enable answer generation. Planner calls send the user query to DeepSeek and may incur latency/cost.

### Local Backend Development

With PostgreSQL and Ollama available at the configured URLs:

```bash
cd backend
./mvnw spring-boot:run
```

The default seed path is `../synthetic-docs`; set `APP_SEED_ENABLED=true` and `APP_SEED_PATH` as needed. Pull the local embedding model once with `ollama pull nomic-embed-text` if Ollama does not already have it.

## Developer Commands

| Command | Purpose |
|---|---|
| `make up` | Build and start the Compose stack |
| `make down` | Stop the stack (preserves named volumes) |
| `make logs` | Follow service logs |
| `make seed` | Start/rebuild the backend with startup seeding enabled |
| `make test` | Run backend tests, Testcontainers, analysis, and coverage gates |
| `make frontend-test` | Run React component tests |
| `make eval` | Sign in as Carol and run separate development/held-out reports (requires `jq`) |
| `./scripts/start-cluster.sh` | Build, start, and health-check the local Java cluster |
| `./scripts/start-cluster.sh --backend python` | Start the Python cluster |
| `./scripts/stop-cluster.sh` | Stop the selected project; preserve volumes |
| `make cluster-start ARGS="--backend python"` | Start through the Make wrapper |
| `make cluster-stop ARGS="--project NAME"` | Stop a specific project |

Backend quality gate, on Java 21:

```bash
cd backend && ./mvnw verify
```

This runs unit tests, PostgreSQL/pgvector Testcontainers integration tests, PMD, SpotBugs, ArchUnit, and JaCoCo class/method coverage thresholds. JaCoCo reports are written under `backend/target/site/jacoco/`. Frontend checks:

```bash
cd frontend && npm ci && npm run build && npm test -- --run && npm audit --audit-level=moderate
```

## Demo Identities

| Identity | Retrieval roles | Management/evaluation |
|---|---|---|
| Alice | Public, Engineering | No |
| Bob | Public, HR | No |
| Carol | Public, Security | Explicit document admin |

Carol’s document-management capability is separate from her retrieval scope. She can manage document metadata and evaluations, but only public/security evidence is eligible for her chat. Changing client-side role fields cannot grant access.

## Demo Scenarios

1. **Authorized evidence retrieval:** ask “What is the Enterprise API rate limit, and how should clients handle HTTP 429?” Inspect the gate reason, source references, and trace. Source IDs do not prove factual entailment.
2. **Permission isolation:** compare Alice and Bob on an HR-only policy. Alice should not receive HR evidence; direct source resolution independently applies access checks.
3. **Freshness/evaluation:** sign in as Carol, upload a newer policy under its logical document ID, then query again and run the offline evaluation. Inspect the active version and actual persisted results.

## API Overview

- `GET /api/auth/csrf`, `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/logout`
- `POST /api/chat` (bounded structured query planning may run before retrieval)
- `GET /api/sources/{chunkId}`
- `GET /api/documents`, `POST /api/documents` (`202` + job ID), `POST /api/documents/{id}/reindex` (`202` + job ID), `GET /api/ingestions/{jobId}`, `GET /api/documents/{id}/ingestions`, `GET /api/documents/{id}/versions`, `POST /api/documents/{id}/disable`, `POST /api/documents/{id}/restore`, `DELETE /api/documents/{id}` (soft delete)
- `POST /api/evaluations/run`, `GET /api/evaluations`, `GET /api/evaluations/{runId}`
- `GET /api/traces/{traceId}`

Mutating browser requests require the session CSRF token. Document mutation and evaluation endpoints require Carol’s explicit admin capability. Ordinary document list/version metadata is role filtered; trace detail is owner/admin scoped.

Example chat request after login:

```json
{"message":"What is the Enterprise API rate limit?"}
```

Example response fields include `answer`, resolvable `citations`, `traceId`, and `groundingStatus`. `CITATIONS_PRESENT` means authorized source IDs were attached; it does not mean claims were independently verified. The deterministic evidence gate returns `INSUFFICIENT_EVIDENCE` and no citations for weak/unsupported evidence.

## Evaluation and Observability

Offline evaluation persists independent development (`2026-10-p1-v5`, 63 scenarios) and held-out (`heldout-paraphrases-v3`, 40 scenarios) reports; datasets are never pooled for reporting or threshold tuning. Evaluation does not call answer generation or an LLM judge. Java forces deterministic query planning by default; explicitly configured planner calls are bounded. Evaluation measures relevance from pre-gate authorized candidates and records the gate separately. Latest corrected exploratory held-out runs show gate accuracy 0.875 in Python and 0.925 in Java; false-abstention/false-admission are 19.23%/0% and 11.54%/0%, respectively, with zero ACL leakage. Java's remaining abstentions are request-ID/CSD paraphrases where no single candidate met all joint gate signals. The inspected synthetic held-out set is not blind release evidence, and aggregate results do not prove full per-query parity.

The generated-answer pilot uses DeepEval with DeepSeek Flash for answer generation and judging and separate Java/Python captures. The original 80-row pilot and the later 45-case owner-reviewed holdout are both non-blind, exploratory, and not release evidence. The reviewed holdout was derived from the known synthetic corpus and must not be described as a blind benchmark. Its deterministic disposition and judge results are:

| Measure | Python | Java |
|---|---:|---:|
| Expected disposition matches | 37/45 (82.22%) | 37/45 (82.22%) |
| Expected answers matched | 25/32 | 25/32 |
| Expected abstentions matched | 12/13 | 12/13 |
| Faithfulness (n=25) | 1.000 | 1.000 |
| Answer Relevancy (n=25) | 0.942 | 1.000 |
| Contextual Precision (n=25) | 0.980 | 1.000 |
| Contextual Recall (n=25) | 0.920 | 0.860 |
| Judge metric rows scored / not evaluated | 100 / 28 | 100 / 28 |

Both reports are `PARTIAL`: seven expected-answer cases per backend had no admitted context, so their 28 metric rows were not evaluated; one unanswerable case per backend was answered instead of abstaining. DeepSeek Flash generated and judged the answers, so scores are correlated model judgments, not factual-accuracy ground truth. These runs do not establish production quality or ACL/security correctness. See the [80-case pilot report](docs/rag-answer-evaluation-report-2026-12-01.md), [45-case reviewed holdout report](docs/rag-answer-evaluation-reviewed-holdout-2026-12-01.md), and [methodology](docs/rag-answer-evaluation-roadmap.md).

Earlier Java and Python retrieval measurements in the implementation history used pre-parity behavior and are historical only. The current backends support separate 63-case development and 40-case held-out retrieval reports; the held-out set has been inspected during development and is exploratory, not blind release evidence. No current paired retrieval/gate parity claim is made until those offline suites are rerun against the same seeded corpus and planner mode. Those deterministic reports measure retrieval and gate behavior, not generated-answer correctness or faithfulness; the separate answer-quality pilot and its limitations are documented above.

Traces store a query hash and bounded timing/count/provider/status fields, not raw queries or retrieved text. Trace retention defaults to 30 days. Micrometer metrics avoid user/document/query labels. Chat persistence of a trace is best-effort so a telemetry write issue does not replace a successful answer with a failed request.

## Verification Status

Latest backend verification on 2026-12-01: Java 21 `cd backend && ./mvnw verify` passed (113 unit tests, 44 PostgreSQL/pgvector integration tests, JaCoCo thresholds, PMD, SpotBugs, and architecture tests). Python checks passed (97 tests, 75.44% coverage, Ruff, and mypy); evaluation-runner checks passed (15 tests, Ruff, mypy, `pip-audit`, and `uv lock --check`). These outcomes describe the checked worktree, not a permanent guarantee. Frontend/browser results listed in the earlier verification history remain from 2026-10-29 and were not rerun with these evaluations. Both answer-quality reports are exploratory; the 45-case suite is a reviewed holdout, not blind evidence.

The Python implementation stores its Java-compatible combined run with separate metric groups; Java stores separate development and held-out run records. Always report each dataset independently. Evaluation measures retrieval/evidence-gate behavior, not generated-answer quality.

Playwright browser workflows run with `cd frontend && npm run test:e2e`. The checked Compose stack uses `CHAT_MODEL_PROVIDER=none`; live DeepSeek generation remains unverified unless an owner supplies an external API key for a smoke test. Do not infer generated-answer benchmark results from the offline suite.

## Limitations

- Demo login is an identity selector without passwords or SSO.
- ACLs are enforced in application SQL; PostgreSQL RLS is not configured.
- Local demo defaults, Compose credentials, prompt text, and citation validation are not a production security boundary.
- No DLP, OCR, connectors, external broker/distributed orchestration platform, approximate-vector index, or Kubernetes. Durable database-backed ingestion workers are implemented. The generated-answer pilot is exploratory only; it is not a blind benchmark or production quality claim. Gate thresholds are MVP heuristics calibrated on this small corpus; they can false-abstain or admit coincidental term/vector matches on other corpora.
- Structured JSON logging and full request-stage trace spans are not implemented.
- Java and Python use backend-specific session cookies and stores; switching implementations requires signing in again.
- Python PDF extraction uses `pypdf` and may differ from Java's PDFBox output. Python does not implement the prefix-shadow evaluation used by the Java experiment and reports those metrics as unavailable.
- Both backends implement the same planned retrieval/gate inputs and separately defined datasets, but complete per-scenario behavioral parity and a blind held-out result are not yet established. Python currently reports intent `UNKNOWN` in deterministic fallback; semantic intent requires its configured LLM planner.
- Docker Hub availability and first-time model downloads are external setup dependencies.

## Portfolio Case Study

See [`docs/portfolio-case-study.md`](docs/portfolio-case-study.md). Genuine local UI captures are available for the [knowledge workspace](frontend/docs/media/knowledge-workspace.png), [persisted evaluation](frontend/docs/media/evaluation-workspace.png), and [chat with authorized source preview](frontend/docs/media/chat-source.png). No demo video has been recorded yet.

## Future Work

- Freeze a new uncontaminated held-out paraphrase set and report development and held-out results separately.
- Run a direct Java/Python per-scenario contract and evaluation comparison, including intentional differences.
- Decide whether to implement Python prefix-shadow evaluation or formally waive it; compare PDF extraction across `pypdf` and PDFBox.
- Complete and verify the [RAG answer evaluation roadmap](docs/rag-answer-evaluation-roadmap.md): independently review a larger, truly blind dataset, investigate not-evaluated judge rows, calibrate the judge, and rerun after fixing capture/report issues before making stronger quality claims.
- Verify Python startup against a persistent Java-created database and a fresh registry-dependent Compose cold start.
- For production use, add real identity integration, operational hardening, security review, and deployment-specific controls.

# Testing Strategy

## Purpose

Testing must demonstrate the PRD's acceptance criteria and the approved hybrid architecture's module and deployment boundaries. Tests should be added with implementation milestones; this document defines the plan and does not claim tests have been run.

## Test levels

| Level | What it covers | Typical boundary |
|---|---|---|
| Unit | Deterministic logic: schemas, chunking, config diff, filtering, cost arithmetic, compatibility checks | One function/class; no external service |
| Module contract | Inputs, outputs, errors, ownership context, metadata, capability declarations | Logical module interface |
| Adapter contract | Consistent behavior and error normalization across provider/storage implementations | Embedding, generation, vector-store, parser, evaluator adapters |
| Integration | Persistence, migrations, object storage, ChromaDB, broker delivery, worker state, telemetry propagation | Real local dependencies or controlled test doubles |
| End-to-end | User journey through Streamlit/API/worker/storage/provider boundary and back | Deployed local application set |
| Security and resilience | Authorization, secret redaction, invalid uploads, retries/idempotency, timeouts, deletion and partial failure | Cross-module and deployment boundaries |

Unit and contract tests should be fast and deterministic. Live provider API tests should be a separately controlled suite because they may incur cost, be rate-limited, and vary over time.

## Cross-cutting test requirements

- Verify workspace/project scoping for every API and worker operation. Workspace A must be unable to upload/read/preview/download/replace/delete Workspace B documents; access B's object content or chunks; build/query/delete B's index; receive B retrieval text/citations; or read B's job, execution, or trace records. Include forged identifiers and replayed task messages.
- Verify credentials do not appear in API results, logs, task messages, exception details, traces, or exports.
- Verify validation failures are not retried, transient failures receive bounded retries, and task replay is idempotent.
- Verify the transactional outbox writes JobRecord and OutboxEvent atomically; DB rollback creates neither, a publish failure leaves a recoverable event, stale leases are reclaimed, a relay crash after publish may redeliver, and duplicate delivery causes no duplicate side effect. Verify dispatch failure/status is visible through FastAPI.
- Verify a failed replacement index leaves the previous active index intact.
- Verify Pipeline Versions and Dataset Revisions are immutable references for executions/experiments.
- Verify schemas reject invalid or incompatible provider/component configurations and retain compatibility with supported historical versions.
- Verify correlation IDs and execution/job IDs flow across API-to-worker-to-stage records.
- Verify provider/storage operations used by FastAPI do not block the event loop: async client paths remain responsive, blocking clients are bounded/isolated, and timeout/concurrency limits are enforced.
- Verify stage metadata is always persisted, provider/model identifiers and usage fields are captured when available, secrets/sensitive values are redacted, and configurable content capture independently includes/excludes prompts, retrieved chunks, and generated answers.
- Verify missing usage or pricing data is marked unavailable and estimates identify their pricing basis.
- Verify deletion behavior across PostgreSQL, object storage, ChromaDB, queued jobs, traces, and retained artifacts once the policy is approved.

## Milestone test matrix

### Initial vertical slice

| Capability | Acceptance evidence |
|---|---|
| Project creation and ownership | Create project; authorized owner can access it; another workspace cannot access its project, documents, object data, chunks, index, retrieval results, executions, or traces. |
| Upload and parse/preview | Valid supported fixture parses and preview is available; corrupt/unsupported inputs produce meaningful terminal errors. |
| Chunking | Output is deterministic for fixed fixture/config and carries stable source/document references. |
| Gemini embedding adapter | Contract tests validate batch handling, dimensions, normalized metadata, and sanitized error behavior; ordinary suite uses fake provider. |
| ChromaDB indexing | Build, query, persistence/reopen, logical ownership isolation, and safe failed replacement are verified. Cross-workspace tests do not assume a particular ChromaDB collection/tenant design. |
| Dense retrieval | Known fixture query returns expected relevant chunk/source ordering within documented score behavior. |
| Groq generation | Prompt/context construction is tested; fake provider returns normalized answer/usage; failures and timeouts are handled. |
| Citations | Answer/source references resolve to retrieved chunk and document revision; unavailable source locations are represented honestly. |
| Execution/stage metadata | Unique execution and stage IDs, status, latency, provider/model identity, available usage, and correlation are queryable; credentials/sensitive information are redacted; prompt/chunk/answer capture is disabled by default and configurable per workspace/project; when disabled, detailed content inspection is clearly reported unavailable; enabling capture is blocked until access and retention policies are approved. |
| Reliable job dispatch | Job and outbox intent commit atomically; failed dispatch is recoverable; duplicate delivery is idempotent; Streamlit can read durable status through FastAPI. |
| End-to-end | A project owner uploads a fixture, indexes it, asks a known question, and receives a cited answer with inspectable stage status. |

### Remaining Release 1

- Ingestion: single/multiple PDF and text, direct input, replacement/removal, size/type/status, scanned-PDF detection, parser edge cases, batch/per-document progress and outcomes, mixed item failures, and protection of active indexes during partial batch failure.
- Chunking/metadata: fixed, recursive, semantic, custom settings; min/max/overlap/separators; metadata assignment, preview, regeneration, and filter correctness.
- Embeddings/indexes: adapter contract for each named provider; supported dimensions/model settings; FAISS and ChromaDB behavior; re-embedding and compatibility validation.
- Registry: provider connection tests, model capability/availability display, stage compatibility, secret lifecycle/redaction, and fallback model configuration/validation for supported stages.
- Retrieval: dense, BM25, hybrid, MMR, metadata filters, thresholds, weights, Top-K, scores, and cross-configuration comparison.
- Reranking: optional path, supported adapters, initial/final Top-K, threshold, original-versus-reranked inspection.
- Generation: provider adapter suite, prompt/context parameters, output format, citations, response inspection.
- Grounding: supported/unsupported/insufficient-evidence cases, independently configured LLM evaluators and compatible NLI/classification models by validation task, thresholds where applicable, citation traceability, and abstention behavior.
- Release integration: provider outages, rate limits, stage retries, partial failures, project deletion and isolation.

### Release 2

- Dataset creation/import/schema validation, revisioning, manual questions, expected answers/relevant sources, and reuse.
- Ragas/DeepEval adapter contracts, metric normalization, evaluator configuration and per-case outcomes.
- Evaluation worker durable status, retries, idempotency, partial-case failures, and safe result persistence.
- Experiment compatibility requiring same dataset revision and compatible evaluation settings.
- Comparison calculations, historical run inspection, consistent display, and reproducibility references.
- Query trace completeness for transformed query, retrieved/reranked chunks, final context/prompt, answer/citations, validation, latency, token usage, and estimated cost where available.

### Release 3

- Pipeline version history, immutable snapshots, diff, restore-as-new-version, and execution replay.
- Query rewrite/expansion/decomposition and context compression contracts and provenance.
- Advanced fallback selection, execution, only-eligible error recovery, and observability; Release 1 fallback configuration/validation is covered in the Release 1 matrix.
- Advanced grounding/analytics/recommendations with metric provenance.
- Python export mappings, dependency manifest, readable output, configuration coverage, and secret exclusion.
- Reusable pipeline template fidelity and ownership rules.

## Provider and external integration policy

Default automated tests must not require external credentials or incur provider costs. Use fake adapters implementing the same contract. Maintain opt-in smoke tests for Gemini, Groq, and future providers in controlled environments with secret injection and explicit cost awareness. Avoid asserting unstable provider prose or exact hosted-model output; assert normalized contract, provenance, error handling, and supported metadata.

## Release acceptance

A milestone is complete only when its acceptance evidence passes, relevant documentation is updated, security/isolation behavior is covered, and failures are inspectable. Release gates and exact capabilities are listed in `IMPLEMENTATION_ROADMAP.md`; this strategy must not be used to reduce PRD scope.

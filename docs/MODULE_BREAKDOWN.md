# Module Breakdown

## How to read this document

Modules are logical units with explicit contracts. Deployment placement is listed separately: many modules run inside the FastAPI application and do not make network calls to one another. The ingestion/indexing worker and, in Release 2, evaluation worker are separately deployed. A future microservice candidate is not an initial microservice.

Every interface below is a conceptual contract, not an application-code API definition. Shared request/response envelopes should carry schema version, workspace/project ownership context, correlation ID, and execution/job ID where applicable. Do not pass credentials in ordinary requests or task payloads.

## Common contract and failure expectations

Common successful results carry a typed result, warnings, component identity/version, and usage/latency metadata where available. Errors are structured with `code`, `stage`, `message`, `retryable`, `correlation_id`, and safe diagnostic details. Do not expose secret values, stack traces, or sensitive document content to the UI. Validation/configuration errors are terminal; transient network/rate-limit failures may retry with bounded backoff; authorization, unsupported capability, and malformed input failures do not retry. Worker jobs must be idempotent and report state transitions.

## Logical module catalog

| Module | Responsibility | Public interface | Input → output | Dependencies | Error handling | Deployment | Future extraction path |
|---|---|---|---|---|---|---|---|
| Workspace and project management | Create/list/rename/delete projects and enforce workspace ownership | Project API and project authorization service | Project command/query → project view or structured error | Auth context, PostgreSQL | Reject unauthorized or invalid operations without revealing whether another workspace's project exists; surface deletion as a tracked lifecycle when asynchronous. | FastAPI | Extract only if org/project management becomes independently operated; retain ownership contract and migrate data deliberately |
| Document ingestion and management | Validate uploads/text, track documents/revisions, preview extracted content, remove/replace | Document API; enqueue ingestion job; status query | Upload reference → document/job IDs; completed parse → preview metadata/content reference | Object storage, parser, worker queue, PostgreSQL | Reject invalid type/size/corruption clearly; retain partial status; retries must not duplicate revisions; removal/replacement follows retention policy. | API endpoints in FastAPI; processing in ingestion/indexing worker | Candidate ingestion service; own job lifecycle and document processing contracts, keep authorization at platform boundary |
| Parsing | Extract normalized text/structure and detect scanned PDFs | `DocumentParser.parse` capability | File reference/media metadata → extracted text/artifact, source locations, warnings or typed error | Object storage, parser adapters | Return typed unsupported/corrupt/password-protected/OCR-required outcomes; retry only transient storage/parser failures. | Ingestion/indexing worker module | Could extract with ingestion service; independent only if parser workload/ops justify it |
| Chunking and metadata | Apply fixed, recursive, semantic, or custom settings; attach document/chunk metadata | `Chunker.create_chunks`; metadata validation/query | Parsed content + versioned settings → chunk set and metadata | Parsing output, config schemas, PostgreSQL/object storage | Reject invalid settings/metadata schema; report empty or oversized output; preserve prior valid chunk set if regeneration fails. | Ingestion/indexing worker; configuration APIs in FastAPI | Could extract with ingestion or separately if workload and versioned chunk contract justify it |
| Model/provider registry | Catalog providers/models/capabilities, validate assignments, test availability, resolve safe credentials | Registry API and capability resolver | Provider/model request + authorized connection → capability descriptor or connection test result | Credential protection, adapters, PostgreSQL | Distinguish unknown model, unsupported capability, invalid credentials, and temporary unavailability; never return credential material. | FastAPI module; provider adapter code used by API and workers | Usually remains platform control plane; shared catalog service only if multiple independent applications need it |
| Embedding | Embed chunks and queries through interchangeable providers | `EmbeddingProvider.embed_documents`, `embed_query` | Text batch + model/settings → vectors, dimension, usage and provider metadata | Gemini adapter initially, model registry, credential resolver | Validate batch response count and dimensions; classify auth/quota/timeout errors; retry only transient failures and preserve build idempotency. | Ingestion/indexing worker for documents; FastAPI query path for query embeddings initially | Candidate embedding service; extract behind same contract if throughput/provider isolation warrants it |
| Vector indexing | Create, persist, validate, replace, and delete logical indexes | `VectorStore.build/upsert/query/delete` plus index lifecycle API | Chunk/vector batch + index config → index build reference/status; query vector → ranked raw candidates | ChromaDB adapter initially, PostgreSQL index metadata, embeddings | Reject incompatible dimensions/metrics; isolate failed builds; never switch active index before validation; return typed missing/deleted index errors. | Ingestion/indexing worker builds; FastAPI retrieval uses adapter initially | Candidate vector indexing service; define physical-index ownership and migration before extraction |
| Retrieval configuration and execution | Run dense, sparse BM25, hybrid, MMR, metadata-filtered strategies; expose scores where available | Retrieval service interface | Query + Pipeline Version settings + index reference → ranked chunk/source references and scores | Embedding query, vector store, sparse index capability, metadata | Reject unsupported strategy/filter combinations; distinguish no results from backend failure; validate Top-K/threshold ranges. | FastAPI module initially | Candidate retrieval service; extract if independent scaling or isolation is justified |
| Query transformation | Optionally rewrite, expand, or decompose queries independently | Transformation interface | Original query + config/model → one or more transformed queries and provenance | Model registry/provider, prompts | Preserve original query on configured fallback behavior; surface model errors and invalid empty transformations; do not silently transform when disabled. | FastAPI module; advanced capabilities in Release 3 | Candidate submodule of retrieval/query service, not separate by default |
| Reranking | Optionally reorder candidates via cross-encoder/Cohere/Hugging Face/custom endpoint | `Reranker.rerank` | Query + candidate chunks + settings → final ranked chunks and available scores | Registry, provider adapters, retrieval output | Disabled path passes candidates through; validate returned candidate mapping and Top-K; identify unavailable scores. | FastAPI module initially; PRD Release 1 capability | Could extract with retrieval if workload/scaling boundary supports it |
| Generation | Generate response from query and retrieved context; preserve source references and usage | `GenerationProvider.generate` | Normalized messages/context + model/settings → answer, citations/structured output, usage/metadata | Groq adapter initially, registry, retrieved context | Enforce timeout/output limits; distinguish auth, quota, provider, and malformed response errors; never fabricate citations or usage. | FastAPI module initially | Candidate generation service; extract for provider isolation/scaling while retaining execution contract |
| Grounding and validation | Check faithfulness, answer/context relevance, citations, hallucination signals, abstention, and grounding | Validator interface | Answer + context + citations + per-task check/model/threshold config → structured findings/scores/evidence | Generation output, independently assigned LLM evaluator and compatible NLI/classification models, registry | Support independently configurable models for validation tasks and thresholds where applicable; mark unsupported/unavailable checks explicitly; retain evidence linkage; validator failure must not masquerade as a passing answer. Basic configured checks and model assignment are Release 1; advanced checks are Release 3. | FastAPI module initially | Candidate validation service; extract only if independent model workload justifies it |
| Pipeline configuration and versioning | Save pipeline definitions, immutable versions, duplicate/compare/restore per release | Pipeline API and configuration validator | User changes + current snapshot → new validated version/diff; version ID → resolved immutable config | PostgreSQL, JSONB schemas, registry capability validation | Reject invalid/incompatible configurations before save/run; preserve old versions; report unsupported schema versions rather than silently coercing. | FastAPI module | Control-plane module; service extraction only if configuration lifecycle becomes independently managed |
| Pipeline execution and orchestration | Resolve immutable version, run synchronous query stages, assemble context (with context compression introduced in Release 3), create execution/trace, return status/result | Query API and internal execution coordinator | Query + pipeline version ID → execution ID and answer/trace summary | Retrieval, context assembly/compression, generation, validator, persistence, telemetry | Persist terminal or partial stage failure; attach correlation IDs; enforce stage timeouts; preserve source provenance through context assembly/compression; prevent duplicate execution side effects where applicable. | FastAPI module initially | Candidate orchestration service if run volume or ownership needs justify it |
| Background job coordination | Submit, track, retry, and report asynchronous ingestion/evaluation work | Job API, task envelopes, status API | Validated job request → durable job ID/status; worker result → terminal state | Celery, durable broker, PostgreSQL | Retry bounded transient failures only; use idempotency keys; expose failed/retrying states and safe diagnostics; handle duplicate delivery. | API submission in FastAPI; independent workers execute | Broker/task boundary already permits worker deployment scaling; extraction is deployment evolution, not per-stage services |
| Evaluation datasets | Create/import/reuse datasets and immutable revisions/cases | Dataset API | Dataset cases/import → dataset revision ID and validation report | PostgreSQL, object storage for imports/artifacts | Validate required columns/types and malformed imports; do not mutate a revision already referenced by an experiment. | FastAPI module | Could be extracted with evaluation platform only if independent ownership is required |
| Evaluation | Run Ragas/DeepEval metrics over pipeline executions and cases | Evaluation framework adapter and job contract | Dataset revision + pipeline version + evaluator config → metric/case results | Dataset service, execution engine, judge/embedding models, registry | Isolate per-case and per-metric failures; report unsupported metrics and partial completion; retry transient provider errors idempotently. | Dedicated Celery evaluation worker introduced Release 2; APIs in FastAPI | Candidate evaluation service; clear dataset/result ownership and async contract first |
| Experimentation and comparison | Group multiple pipeline versions against same dataset/settings; compare and identify metric leaders | Experiment API and comparison query | Compatible config set + dataset revision → experiment ID and normalized comparison result | Pipeline versions, datasets, evaluation, results | Reject incompatible dataset/evaluator settings; represent missing/failed results explicitly rather than treating them as zero. | FastAPI module; long runs in evaluation worker | Could extract experiment coordination, but not required to separate it from API initially |
| Analytics and observability | Capture execution/stage metadata, latency, token/cost estimates, metrics and query inspection | Telemetry/event contract; analytics API | Execution/stage events → trace records and aggregates/views | All runtime modules, telemetry backend, PostgreSQL | Telemetry failure should not silently corrupt business results; redact sensitive fields; mark missing usage/cost as unavailable. | Shared observability infrastructure; record/query modules in FastAPI/workers | Candidate analytics service when telemetry volume/retention/querying warrants separate ownership |
| Pipeline export | Generate readable Python representation and dependency information without secrets | Export API | Pipeline Version ID → export artifact/code and dependency manifest | Versioned config schema, supported component mappings | Reject unsupported/unmapped components with explicit reasons; verify secrets are excluded; never emit partial code as valid export. | FastAPI module; artifact storage as needed | Could be extracted with portability tooling if independently useful |

## Deployment grouping

```mermaid
flowchart TB
  subgraph UI[Separate frontend deployment]
    ST[Streamlit]
  end
  subgraph API[FastAPI deployment]
    AUTH[Auth and project APIs]
    CFG[Pipeline and registry APIs]
    ORCH[Query orchestration]
    RET[Retrieval]
    GEN[Generation]
    VAL[Grounding and validation]
    TRACE[Execution tracking]
  end
  subgraph ING[Ingestion/indexing Celery worker]
    PARSE[Parsing]
    CHUNK[Chunking and metadata]
    EMB[Embedding]
    INDEX[Indexing]
  end
  subgraph EVAL[Evaluation Celery worker - Release 2]
    DATA[Dataset case execution]
    FRAME[Framework and metrics]
  end
  ST --> AUTH
  AUTH --> CFG
  CFG --> ING
  ORCH --> RET --> GEN --> VAL --> TRACE
  ING --> DB[(PostgreSQL / Object storage / ChromaDB)]
  API --> DB
  EVAL --> DB
```

**Embedding timing distinction:** document/chunk embeddings are generated by the ingestion/indexing worker during index construction. Query embeddings are generated by the FastAPI query path for each query before dense search. They use the same provider-neutral contract and model compatibility rules, but query embedding does not rebuild the document index.

## Synchronous requests and asynchronous jobs

FastAPI handles short API operations and the initial query as synchronous request/response operations. Parsing/chunking/embedding/indexing and Release 2 evaluation are asynchronous jobs. FastAPI persists a JobRecord and OutboxEvent in one PostgreSQL transaction; an outbox relay module inside the FastAPI deployment publishes to Celery and marks dispatch only after broker acceptance. Failed publishes remain recoverable; a crash after publish may duplicate delivery, so worker effects are idempotent by job ID. This adds no deployment unit.

Workers report progress, stage/status changes, safe errors, and stable result/artifact references through the job/document/index/evaluation persistence interfaces. PostgreSQL status records, not Celery callback state, are the user-facing source of truth. Streamlit reads status and results from authorized FastAPI endpoints (polling initially). Provider and storage operations in FastAPI must use non-blocking async clients or bounded thread-pool isolation with timeouts so the event loop remains responsive.

## Shared database ownership and access rule

PostgreSQL is initially shared. Entity ownership remains logical and explicit: the workspace/project module owns ownership records; document management owns documents/revisions; chunking owns chunks; registry owns provider/model records; configuration owns pipelines/versions; indexing owns index-build metadata; dataset/evaluation modules own their data/results; job coordination owns JobRecord/OutboxEvent; execution/observability owns executions/stages/traces. Each module exposes repository/persistence interfaces for its records. Other modules call those interfaces and must not query or mutate another module's private tables directly. No module receives a separate database in the initial architecture.

Authorization is enforced for document upload/preview/download/replacement/deletion; object references; chunk text; index construction/query/deletion; retrieval outputs; and execution/job/trace inspection. Worker task IDs are not authorization credentials: workers validate owner/project scope and the associated record before acting. Returned chunk and source references are checked against the authorized project. ChromaDB's physical collection/tenant layout is intentionally unresolved; logical isolation requirements do not depend on that decision.

## Query execution contract

The FastAPI execution coordinator loads the immutable Pipeline Version and active project-scoped index; creates an Execution/trace; embeds the query with Gemini; retrieves dense candidates from ChromaDB; optionally reranks; assembles bounded context and source references; generates with Groq; optionally runs grounding/validation; persists final outcome and stage metadata; then returns answer, citations, validation summary when configured, and execution ID to Streamlit. Every configured stage reports start/end/status, latency/error category, and provider/model/usage fields when available. Prompt, retrieved chunk, and answer content capture is configurable and redacted; content retention duration and access policy remain open in `DECISIONS.md`.

## Module dependencies and sequencing

1. Ownership/auth context and configuration schemas underpin every module.
2. Document records and object storage precede parsing; parsing precedes chunking; chunk sets precede embeddings and index builds.
3. Provider registry and capability adapters precede model selection and execution.
4. Index lifecycle precedes retrieval; retrieval precedes generation; generation precedes citation/validation inspection.
5. Pipeline Version and execution/trace contracts should exist before the first full query path to protect reproducibility.
6. Dataset revision and run snapshots precede Release 2 evaluation and comparison.

The first end-to-end vertical slice is specified in `IMPLEMENTATION_ROADMAP.md`. It uses only project creation, upload, parse/preview, chunking, Gemini embeddings, ChromaDB indexing, dense retrieval, Groq generation, source citations, and basic execution/stage metadata.

## Module-wide acceptance and tests

Every module must validate its contract inputs, return typed success/error results, preserve ownership context, redact secrets, and emit correlation/stage metadata. Isolation tests must demonstrate that a workspace cannot access another workspace's documents, object content, chunks, logical/physical indexes, retrieval results, jobs, executions, or traces through either API or worker paths, including forged IDs and replayed messages. Test modules with unit/contract tests and provider/storage boundaries with fakes; use integration tests for PostgreSQL, broker, object storage, and ChromaDB. Test outbox rollback, failed publish recovery, stale lease recovery, duplicate delivery, idempotent worker completion, and dispatch status visibility. Release-level end-to-end acceptance is in `IMPLEMENTATION_ROADMAP.md` and `TESTING_STRATEGY.md`.

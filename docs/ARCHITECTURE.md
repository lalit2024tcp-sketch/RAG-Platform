# Architecture

## Purpose and authority

This document describes the approved engineering architecture for the Configurable RAG Platform. The user-provided PRD remains authoritative for product scope and acceptance criteria. The approved hybrid architecture determines deployment boundaries. This document does not authorize application implementation or alter the PRD's three releases.

## Architectural decisions

- Use a **hybrid architecture**: a separately deployed Streamlit UI, a modular FastAPI application, and independent Celery worker deployments.
- Keep logical RAG modules separately defined and contract-driven. A logical module is not automatically a separately deployed service.
- Initially group parsing, chunking, embedding, and indexing in an ingestion/indexing worker deployment.
- Initially keep project/pipeline management, retrieval, query orchestration, generation, grounding/validation, and execution coordination within FastAPI.
- Introduce a separate evaluation worker with Release 2.
- Use PostgreSQL for structured application data and JSONB for appropriate versioned component settings; an S3-compatible abstraction for source files/artifacts; ChromaDB initially for vectors; Celery with a durable broker for background jobs.
- Use Google Gemini for initial embeddings and Groq for initial generation. Both, and ChromaDB, must be replaceable through interfaces.
- Begin with local development, workspace-scoped ownership, and FastAPI-managed email/password authentication with opaque server-side sessions. The same authentication flow applies in local development; no authentication bypass is allowed.
- Do not introduce Kubernetes, a service mesh, a service registry, or one deployment per RAG stage as part of the initial architecture.

## System context

```mermaid
flowchart LR
  U[User] --> UI[Streamlit frontend<br/>separate application]
  UI -->|HTTP API| API[FastAPI modular application]
  API --> PG[(Shared PostgreSQL<br/>module-owned entities)]
  API --> OBJ[(S3-compatible object storage<br/>documents and artifacts)]
  API --> VDB[(ChromaDB<br/>initial vector store)]
  API -->|transaction: JobRecord + OutboxEvent| PG
  API -->|outbox relay publishes| Q[Durable Celery broker]
  Q --> IW[Ingestion/indexing worker]
  IW --> PG
  IW --> OBJ
  IW --> VDB
  API -->|provider adapters| EMB[Gemini embeddings]
  API -->|provider adapters| GEN[Groq generation]
  IW -->|provider adapters| EMB
  API --> OBS[Structured logs / telemetry]
  IW --> OBS
```

The diagram indicates initial deployment boundaries, not every runtime call. PostgreSQL is initially shared across logical modules, with explicit entity ownership and module-owned persistence interfaces described below. Long-running document processing is asynchronous. The exact broker and ChromaDB collection/tenant strategy remain unresolved; the vector-store abstraction is required either way.

## Deployment units and responsibilities

| Deployment unit | Initial responsibilities | Runs in |
|---|---|---|
| Streamlit frontend | Workspace/project screens, document upload and preview, pipeline configuration, query interface, execution status, evaluation and comparison views as releases introduce them | Separate Streamlit application |
| FastAPI application | Authentication/authorization boundary, project and pipeline APIs, registry-facing APIs, query orchestration, retrieval, generation coordination, grounding/validation coordination, execution records and traces | Modular API application |
| Ingestion/indexing worker | Document parsing, scanned-PDF detection, chunking, metadata processing, embedding, index creation/rebuild and job status updates | Independent Celery worker deployment; stages remain together initially |
| Evaluation worker | Dataset evaluation and experiment jobs | Independent Celery worker deployment introduced in Release 2 |
| PostgreSQL | Durable structured records, ownership, configuration snapshots, dataset/run metadata | Data service |
| S3-compatible storage | Original documents and larger retained artifacts | Object storage service behind a storage interface |
| ChromaDB | Initial vector index and retrieval data | Vector store behind a vector-store interface |
| Broker | Celery task delivery | Durable message broker; product decision on implementation remains open |

### Authentication and session flow

FastAPI is the authentication authority. It manages independent email/password registration and sign-in, verifies passwords against Argon2id hashes, and issues opaque revocable server-side sessions only for active accounts. Registration creates an unverified account; successful email verification activates the account before protected platform functionality is available. Password recovery/reset is included initially; reset tokens are time-limited and single-use, and a successful reset revokes the user's existing sessions. Registration, authentication, and recovery responses do not reveal whether an email address is registered. The configurable initial session defaults are a 30-minute idle timeout and a 12-hour absolute timeout. FastAPI validates the session on protected requests and derives the authenticated `user_id`; client-supplied actor IDs are not trusted.

Streamlit uses the same registration, verification, sign-in, and recovery flow locally and in other environments. Local development delivers verification and password-reset messages through the approved local email sink; it does not bypass account verification or authentication. Streamlit keeps the opaque session token in server-side session state and forwards it to FastAPI in an `Authorization: Bearer` header. Do not store the token in browser local storage, URLs, or logs. Logout, password reset, and server-side expiry revoke sessions as specified above. External identity providers and enterprise SSO remain possible future extensions to the authentication boundary.

## Logical modules and communication

The logical modules and their contracts are catalogued in `MODULE_BREAKDOWN.md`. FastAPI modules call one another through Python interfaces and application services; they do not make HTTP calls to modules in the same deployment. The ingestion and evaluation workers consume explicit task contracts and use application-owned interfaces for persistence and providers. Long-running work crosses deployment boundaries through the broker. User-facing and status operations use FastAPI APIs.

Avoid direct imports across module internals, circular dependencies, and undocumented access to another module's tables. Shared contracts should be small and versioned. Correlation IDs and execution/job IDs follow work from API request to task, stages, provider calls, and persisted results.

### Shared PostgreSQL and logical ownership

PostgreSQL is initially one shared database, not a database-per-module design. Each logical module owns its entity definitions and invariants; it exposes persistence/repository interfaces for other modules to request supported operations. The owning module may access its tables through its own repository. Other modules must not query or mutate those internal tables directly; they use the owner's public application interface or a documented read contract. Schema migrations must respect module ownership and avoid cross-module business logic in database triggers.

| Entity group | Logical owner | Permitted access by other modules |
|---|---|---|
| Workspace, membership, project | Workspace/project module | Authorization service exposes scoped identity and project checks; modules do not alter ownership records directly. |
| Document, revision, upload state, object reference | Document management | Ingestion worker receives authorized document/revision references and uses document repository operations to report progress/results. |
| Chunk set and chunk metadata | Chunking/metadata module | Indexing and retrieval receive stable chunk IDs and approved content/source references through interfaces. |
| Provider connections, model descriptors | Model registry | Runtime modules request capability validation and credential resolution; they never read secret tables directly. |
| Pipeline and Pipeline Version | Pipeline configuration/versioning | Execution receives immutable version snapshots through a configuration resolver. |
| Index build and logical index reference | Indexing module | Retrieval asks the index interface for a validated project-scoped index; it does not manipulate index metadata tables. |
| Dataset revisions and cases | Evaluation dataset module | Evaluation workers receive immutable revision references and read through the dataset contract. |
| Job and outbox records | Job coordination module in FastAPI | Workers report state through job status/result interfaces; only the outbox relay owns dispatch state transitions. |
| Execution, stage trace, retrieval/citation/validation results | Execution/observability module | Pipeline stages append metadata through trace interfaces; UI queries use authorized execution APIs. |
| Evaluation results and experiment membership | Evaluation/experimentation modules | Comparison queries use normalized result interfaces, not private table joins from unrelated modules. |

Repository boundaries are logical and enforced by code ownership, dependency rules, and tests initially. Physical schemas or separate databases are not introduced for every module at this stage. Any later service extraction must define authoritative data ownership and a migration plan.

### Reliable job submission and dispatch

FastAPI must not commit a PostgreSQL job record and then make an unprotected best-effort Celery publish. Use a **transactional outbox** in the shared PostgreSQL database:

1. In one database transaction, FastAPI creates/updates the `JobRecord` and inserts an `OutboxEvent` with the job ID, task type, schema version, ownership scope, and safe references. If the transaction fails, neither is visible; if it commits, the dispatch intent is durable.
2. An outbox relay running inside the FastAPI deployment claims pending/expired-lease rows and publishes them to the durable Celery broker. This is a module in the existing API deployment, not a new deployment unit.
3. The relay marks an event dispatched only after broker acceptance is confirmed. If publishing fails or the relay stops first, the row remains pending or its lease expires and a later relay pass retries it. Startup recovery and periodic polling revisit pending events.
4. A crash after broker acceptance but before the database marks the event dispatched can produce duplicate delivery. Therefore delivery is **at least once**, not exactly once: the message carries a stable job/idempotency ID, and workers must make task effects idempotent and safely recognize already completed/in-progress jobs.
5. Exhausted dispatch attempts remain visible as dispatch failures for recovery/operator action; they must not silently delete the job or outbox event. FastAPI status APIs expose the job as queued/dispatching/dispatch-failed/retrying/running/succeeded/failed as appropriate.

This pattern closes the database/broker dual-write gap without adding deployment units or technologies. The broker's durability and publisher-confirm semantics, lease/poll intervals, and operational recovery policy remain configuration decisions to finalize before worker implementation. If a selected broker cannot confirm acceptance, the relay's confirmation/duplicate strategy must be revisited explicitly.

## Configuration and execution

A Pipeline is a project-level name. A Pipeline Version is an immutable, schema-versioned configuration snapshot. An Execution is one query, index operation, or evaluation attempt against a specific version. An Execution Trace contains stage-level lifecycle and metadata. These concepts and their relationships are specified in `DATABASE_DESIGN.md`.

Pipeline configuration chooses one implementation per stage through capability-specific interfaces. A component change creates a new Pipeline Version. Derived artifacts are rebuilt only when affected: changing chunking invalidates chunks and indexes; changing embedding model/dimension invalidates embeddings/indexes; changing generation settings does not invalidate the vector index. The previous validated index remains usable until a replacement is ready.

Release 1 supports configuring a fallback model for a stage where the selected provider/capability supports it. Advanced fallback selection policies, runtime execution, recovery behavior, and observability are Release 3 capabilities. Grounding/validation configuration may assign LLM evaluators or compatible NLI/classification models independently by validation task, with thresholds where applicable. Context compression belongs to query orchestration/context assembly and is introduced in Release 3; it must preserve source provenance needed for citations.

### RAG query execution flow

Ingestion-time document embeddings and query-time embeddings are separate executions of the same embedding capability: documents are embedded in the ingestion/indexing worker when an index is built; each query is embedded by the FastAPI query path to search that existing index. Query-time embedding does not rebuild or mutate the document index.

```mermaid
sequenceDiagram
  actor User
  participant UI as Streamlit
  participant API as FastAPI query orchestration
  participant PG as Shared PostgreSQL
  participant Gemini as Gemini adapter/provider
  participant Chroma as ChromaDB adapter/store
  participant Rank as Optional reranker
  participant Groq as Groq adapter/provider
  participant Valid as Optional grounding/validation

  User->>UI: Submit query and Pipeline Version
  UI->>API: Query request + auth context
  API->>PG: Authorize workspace/project; load immutable version and active index reference
  API->>PG: Create Execution and begin stage metadata
  API->>Gemini: Embed query (query-time embedding)
  Gemini-->>API: Query vector + provider/usage metadata
  API->>Chroma: Dense search with project-scoped index and filters
  Chroma-->>API: Ranked chunk IDs, source references, scores
  opt Reranking enabled
    API->>Rank: Rerank query and retrieved candidates
    Rank-->>API: Reranked candidates and scores where available
  end
  API->>API: Assemble bounded context and citation/source map (optional context compression in Release 3)
  API->>Groq: Generate answer from query, context, and configured prompt
  Groq-->>API: Answer + provider/model/usage metadata
  opt Grounding/validation configured
    API->>Valid: Validate answer, context, and citations
    Valid-->>API: Findings, scores, explanations/evidence where supported
  end
  API->>PG: Persist stage completion, trace metadata, citations, results, and final status
  API-->>UI: Answer, source references, validation summary, execution ID
  UI-->>User: Display answer and inspectable execution
```

The FastAPI query path is synchronous request/response from Streamlit's perspective: it returns the answer and execution ID when the configured query stages finish or a request timeout/error occurs. It is not an ingestion/indexing job. If a future execution becomes too long for the synchronous contract, changing that behavior requires a documented API decision; do not silently convert it to a job.

In ordered terms, the request is received; its immutable Pipeline Version is loaded; Gemini generates the query embedding; ChromaDB returns relevant chunks; configured reranking runs if enabled; context and source mappings are assembled; Groq generates the answer; configured grounding/validation runs; the answer/citation response payload is prepared; and execution plus stage metadata is finalized in PostgreSQL before FastAPI returns that payload and execution ID. Stage metadata is written as stages complete as well as finalized at the end, so a failed request still has a trace.

## API and worker communication

**Synchronous API operations** include project and pipeline CRUD, configuration validation/version creation, upload initiation/metadata, status reads, and the initial RAG query request/response. They return a result or a request-scoped error. Upload initiation may return a job ID when processing continues asynchronously.

**Asynchronous jobs** include parsing/chunking/embedding/indexing and, from Release 2, evaluation. FastAPI validates and persists the job/outbox intent, returns a job ID, and exposes status/result endpoints. Streamlit polls those endpoints initially; no additional realtime transport is assumed.

Workers update durable progress/status through the job and document/index/execution interfaces. Before acting, a worker loads the durable job and validates its workspace, project, and resource references against authoritative records through the owning interfaces. An actor ID carried for audit is not authorization, and workers do not rely on a user's session token. Status includes queued, running, progress stage/percent when available, retrying, succeeded, failed, timestamps, and a safe error summary. Results are referenced by stable IDs/artifact references; task messages should not carry provider credentials or unnecessary document contents. Celery completion callbacks alone are not the system of record: worker status and results must be persisted in PostgreSQL.

Provider and storage operations must not block the FastAPI event loop. Prefer asynchronous client operations when supported. For blocking SDKs or filesystem/object-store calls, isolate them in a bounded thread pool or run the work in the appropriate background worker, with explicit timeouts and concurrency limits. Query-time provider calls remain within the query's synchronous response path but must be non-blocking to the event loop. A timeout/provider failure is recorded against its stage and surfaced through the API contract.

## Data and security boundaries

Workspace ownership scopes projects and their documents, document revisions, extracted content, chunks, indexes, pipeline versions, datasets, executions, traces, and artifacts. For API requests, FastAPI derives the actor from a validated session, checks that the user is the active owner of the requested workspace, and verifies that the project/resource belongs to that workspace. Every worker independently validates the durable job and referenced records through owning interfaces before reading or mutating data. Authorization applies to document upload/download/preview/removal, object-storage key resolution, chunk reads, index build/delete/query, retrieval results, and execution/trace reads. An identifier supplied by a client or task is never sufficient proof of access.

Object storage access is mediated by an ownership-aware interface: validate the document/project first, then resolve an object reference scoped to that owner. Vector-store operations receive a validated logical index reference and workspace/project scope; retrieval must not search a collection/index outside that scope, and returned chunk IDs must be revalidated against authorized chunk/document records before exposure. The physical ChromaDB collection/tenant strategy remains open in `DECISIONS.md`.

Provider credentials must be encrypted at rest. They are resolved through protected references, never placed in pipeline snapshot values or trace output. The exact encryption/key-management and secret-storage mechanism remains open under O-005. Stage metadata is always recorded, including stage identity, status, latency, provider/model identifiers, and usage metadata when available. Credentials and sensitive values are redacted. Prompt, retrieved-chunk, and answer content capture is configurable at workspace/project level and is disabled by default. When capture is disabled, the UI/API must clearly indicate that detailed content inspection is unavailable. Define access controls and retention before enabling content capture; these remain open under O-008.

Content-bearing traces (prompts, retrieved text, answers) require a documented retention and access policy. File validation, secure project deletion, and cleanup across database, object storage, vector store, jobs, traces, and backups must be designed consistently. These details are unresolved and tracked in `DECISIONS.md`.

## Reliability and observability

- Submit ingestion and evaluation through asynchronous jobs; return a durable job/execution ID and current state.
- Classify failures as validation, permanent provider/configuration, or transient. Retry only transient failures with bounded backoff and jitter.
- Make worker tasks idempotent. A retry must not create duplicate chunks/indexes or mark a partial index active.
- Build replacement artifacts separately, validate them, then switch the active reference atomically.
- Apply explicit timeouts to provider and storage operations. Preserve actionable stage-level errors while redacting credentials and sensitive payloads.
- Always record stage start/end, status, latency, and error category; record provider/model identifiers and usage metadata when available. Prompt, retrieved-chunk, and answer content capture is configurable at workspace/project level, disabled by default, and cannot be enabled until access and retention policies are defined. Show when detailed content inspection is unavailable because capture is disabled.
- Identify estimated costs as estimates and retain the pricing basis used.

## Future extraction strategy

Extraction is a deployment change, not an excuse to create microservices now. Candidate services and detailed interface/data ownership considerations are in `MODULE_BREAKDOWN.md`.

1. Keep the module contract stable and test it independently in process.
2. Define the module's owned data and migration boundary; remove other modules' direct table access.
3. Introduce a transport adapter for the contract (HTTP or asynchronous messaging according to workload) while retaining the in-process adapter.
4. Add contract, compatibility, authorization, timeout, retry, and idempotency tests for remote operation.
5. Move deployment and data ownership only when a measurable scaling, reliability, release-independence, or security need justifies the operational cost.
6. Roll out behind configuration, observe behavior, and retain a rollback path.

Potential extraction candidates are ingestion, embedding, vector indexing, retrieval, generation, evaluation, and observability/analytics. Their current responsibilities and extraction triggers are documented in `MODULE_BREAKDOWN.md`; none is an initial standalone microservice.

## Scope boundary

The PRD explicitly excludes public API deployment of configured pipelines, production hosting of user-created RAG applications, multi-tenant API serving for exported pipelines, native mobile applications, arbitrary document formats, continuous external-source ingestion, autonomous agentic RAG, fine-tuning, and custom model-training infrastructure. This architecture does not add those capabilities.

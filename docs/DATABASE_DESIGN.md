# Database Design

## Design goals

PostgreSQL is initially a **shared database** and the system of record for structured ownership, configuration, job/execution metadata, evaluation datasets, and results. Logical modules own their entity groups and access them through module-owned repository/persistence interfaces; this is not a database-per-module design. Object storage holds source files and larger retained artifacts. ChromaDB holds vector indexes. The design preserves workspace isolation, immutable pipeline versions, traceability, and future service extraction without prematurely assigning separate databases.

Table and field names below are conceptual, not a migration specification. Final constraints and deletion behavior depend on decisions recorded in `DECISIONS.md`.

## Ownership hierarchy

```mermaid
erDiagram
  USER ||--o{ AUTH_SESSION : authenticates
  USER ||--o{ ACCOUNT_VERIFICATION_TOKEN : verifies
  USER ||--o{ PASSWORD_RESET_TOKEN : recovers
  USER ||--o{ WORKSPACE_MEMBER : belongs_to
  WORKSPACE ||--o{ WORKSPACE_MEMBER : has
  WORKSPACE ||--o{ PROJECT : owns
  PROJECT ||--o{ DOCUMENT : contains
  DOCUMENT ||--o{ DOCUMENT_REVISION : versions
  DOCUMENT_REVISION ||--o{ CHUNK_SET : produces
  CHUNK_SET ||--o{ CHUNK : contains
  PROJECT ||--o{ PIPELINE : contains
  PIPELINE ||--o{ PIPELINE_VERSION : versions
  PROJECT ||--o{ EVALUATION_DATASET : contains
  EVALUATION_DATASET ||--o{ DATASET_REVISION : versions
  DATASET_REVISION ||--o{ EVALUATION_CASE : contains
  PIPELINE_VERSION ||--o{ PIPELINE_EXECUTION : executed_as
  PIPELINE_EXECUTION ||--o{ EXECUTION_STAGE : traces
  PIPELINE_EXECUTION ||--o{ EXPERIMENT_RESULT : contributes
  EXPERIMENT ||--o{ EXPERIMENT_RESULT : groups
  PROJECT ||--o{ PROVIDER_CONNECTION : configures
```

The diagram is conceptual. Whether provider connections are workspace- or project-scoped is unresolved; the relation is shown at project scope only as a candidate. Authorization must verify the actual owning workspace/project at each access boundary.

## Core entities

| Entity | Important attributes and relationships |
|---|---|
| User | Stable ID, unique normalized email, Argon2id password hash, account status, email verification/activation status, timestamps. Registration creates an unverified account; successful email verification activates it before protected platform access. A user registers independently and may own multiple workspaces. |
| AuthSession | User ID, hash/verifier of opaque session token, issued/last-seen/idle-expiry/absolute-expiry timestamps, revoked timestamp. Supports server-side revocation; initial configurable defaults are 30 minutes idle and 12 hours absolute. |
| AccountVerificationToken | User ID, token verifier, expiry, consumed/verification timestamp. Supports email verification that activates the associated account. |
| PasswordResetToken | User ID, token verifier, issue/expiry/consumed timestamps. Reset tokens are time-limited and single-use; successful password reset revokes the user's existing AuthSessions. |
| Workspace | Stable ID, display name, timestamps, lifecycle status. Root ownership boundary. |
| WorkspaceMember | Workspace ID, User ID, role/status, timestamps. Initial policy: exactly one active owner per workspace; owner is the only role, and users cannot join another user's workspace. A user may own multiple workspaces. |
| Project | Workspace ID, unique name within the selected scope, description, timestamps, lifecycle/deletion state. |
| Document | Project ID, display name, media type, byte size, content hash, storage key, upload/processing state, metadata, timestamps. |
| DocumentRevision | Document ID, revision number, source object key/hash, parser identity/configuration, extraction status and result reference. Supports replacement and historical provenance if retention allows. |
| ChunkingProfile | Project or pipeline association, strategy, validated parameters, schema version. Configuration should be snapshotted in the Pipeline Version. |
| ChunkSet | DocumentRevision ID, chunking configuration fingerprint, status, creation time. Identifies the output of a particular chunking run. |
| Chunk | ChunkSet ID, ordinal, text or artifact reference, size, source offsets/page where available, metadata. Stable chunk identity is needed for citations and indexes. |
| ProviderConnection | Owning scope, provider key, credential reference, endpoint/options, status, timestamps. Secret value is held outside ordinary application rows or encrypted under an approved key design. |
| ModelDescriptor | Provider/model key, capability declarations, limits/dimensions if known, catalog version, availability observation. Provider metadata may be stale. |
| Pipeline | Project ID, logical name/description, current-version reference, timestamps. |
| PipelineVersion | Pipeline ID, monotonically assigned version, immutable configuration JSON, schema version, human description, creation identity/time, configuration fingerprint. |
| IndexBuild | Project ID, PipelineVersion ID or index config fingerprint, chunk-set IDs, embedding provider/model/dimension fingerprint, vector-store type, physical index/collection reference, metric, status, timestamps. |
| EvaluationDataset | Project ID, name/description, lifecycle metadata. |
| DatasetRevision | Dataset ID, revision, immutable cases/configuration reference, import provenance and timestamp. |
| EvaluationCase | DatasetRevision ID, question, optional expected answer, relevant source/chunk/context references, metadata. |
| Experiment | Project ID, selected dataset revision, evaluation settings, status, creation time. |
| ExperimentConfiguration | Experiment ID and PipelineVersion ID; ensures each comparison member is explicit. |
| PipelineExecution | Project ID, PipelineVersion ID, execution kind (query/index/evaluation case as appropriate), safe input reference/hash, status, correlation ID, timestamps, aggregate usage/latency, failure category. |
| ExecutionStage | Execution ID, stage key/ordinal, component/provider/model identifiers, status, timestamps/latency, safe input/output references, token/cost metadata, error category/details with redaction. |
| RetrievedChunk | Execution/stage ID, chunk ID, original/reranked rank and available score. |
| Citation | Execution ID, answer span/reference, document/revision/chunk/source location. Exact citation granularity is unresolved. |
| ValidationResult | Execution ID, check type, score/status, threshold, explanation/evidence reference, validator identity/version. |
| MetricResult | Execution or experiment/case ID, framework/metric key, score, evaluator configuration/version, explanation/evidence reference. |
| Artifact | Owner/project, artifact type, object key, content hash, size, retention metadata. Used only for large retained files/results. |
| JobRecord | Job type, owner/project, idempotency key, status, retry count, correlation ID, timestamps, safe error details, progress/result references. Owned by job coordination. |
| OutboxEvent | Job/event ID, owner/project, event type/schema version, safe payload/reference, created time, dispatch attempts, lease/next-attempt time, dispatched time, last safe error. Owned exclusively by the outbox relay/job coordination module. |

## Relationships and integrity

- Each AuthSession belongs to one User. Store only a verifier/hash of the opaque session token; never persist the raw token. FastAPI validates session state and expiry on protected requests.
- Account verification and password-reset token records belong to one User. Store token verifiers rather than raw tokens. A verification event activates the account; a reset token expires and can be consumed only once. Registration, authentication, and recovery responses must not disclose whether an email is registered.
- Only verified, active accounts may use protected platform functionality. A successful password reset revokes the user's existing sessions.
- WorkspaceMember links User and Workspace. Enforce exactly one active owner for every active workspace and a unique user/workspace membership. Only the owner membership is allowed initially; invitations and additional members/roles are deferred.
- Projects belong to one Workspace. Project-owned documents, pipelines, indexes, datasets, jobs, executions, and traces are authorized through that workspace ownership path; a resource ID alone is never proof of access.
- Every project-owned entity has an explicit project/workspace ownership path; queries must scope by authorized ownership.
- Pipeline versions are immutable snapshots. Edits create a new version; restore creates a new version derived from the selected historical snapshot.
- Each execution references one exact Pipeline Version. Evaluation executions also reference the exact Dataset Revision, evaluation framework/metric configuration, and evaluator configuration.
- Index builds record the chunk-set identity and embedding model/dimension fingerprint. A query must not use an index built with incompatible settings.
- Chunk references retain document revision and source location so retrieved passages and citations can be traced.
- Provider connections and secret references are separate from Pipeline Version JSON and run traces.
- Use foreign keys and uniqueness constraints for ownership/version identity where practical. Avoid deleting referenced history silently; lifecycle and cascade/retention rules must be approved.

## Logical entity ownership and access

All modules initially use the same PostgreSQL database. The following logical ownership boundaries govern access even though tables may share a database/schema:

| Entity group | Owner | Permitted access |
|---|---|---|
| User accounts and authentication tokens/sessions | FastAPI authentication boundary | Other modules receive the authenticated actor context through application interfaces; they do not inspect or change credential, verification, reset-token, or session records directly. |
| Workspace, membership, project | Workspace/project module | Other modules call ownership/auth interfaces; they do not directly change workspace/project rows. |
| Document, revision, object reference | Document management | Ingestion workers receive authorized references and report processing through document interfaces. |
| Chunk set and chunk metadata | Chunking/metadata | Indexing and retrieval use stable chunk/source contracts; no direct internal table joins from unrelated modules. |
| Provider connections and descriptors | Model registry | Runtime modules request capability resolution and secret access via interfaces. |
| Pipeline and PipelineVersion | Pipeline configuration/versioning | Execution uses immutable snapshots through the configuration resolver. |
| IndexBuild and logical index reference | Indexing | Retrieval uses the validated logical index interface; it does not mutate index metadata. |
| Dataset revisions/cases | Dataset module | Evaluation reads an immutable revision through the dataset contract. |
| JobRecord and OutboxEvent | Job coordination | Workers report job state through the status/result contract; only the relay updates dispatch state. |
| PipelineExecution, ExecutionStage, citations, validation/trace metadata | Execution/observability | Stages append through trace interfaces; Streamlit accesses via authorized FastAPI APIs. |
| MetricResult and Experiment membership | Evaluation/experimentation | Comparison uses normalized result interfaces rather than private cross-module table access. |

Each owning module defines repository/persistence interfaces for its records and invariants. Other modules may invoke those interfaces, but must not query or mutate the owner's internal tables directly. Database migrations are coordinated centrally but reviewed by the entity owner. Shared PostgreSQL reduces initial operational overhead; it does not make module internals a shared API.

## Reliable asynchronous dispatch

FastAPI creates a JobRecord and OutboxEvent in one PostgreSQL transaction. A relay within the existing FastAPI deployment claims pending or expired-lease events, publishes a stable job ID and safe references to Celery, then marks the event dispatched only after broker acceptance is confirmed. A failed publish leaves the event pending for retry; a process crash after publish but before the dispatched mark may cause duplicate delivery. Thus delivery is at least once: workers use the stable idempotency/job ID, persist progress/results, and safely ignore or resume duplicate work. Stale pending/leased records are recoverable on startup and periodic relay passes. Dispatch exhaustion remains visible for recovery; records are not discarded.

The outbox and JobRecord are not dual writes: they are committed together. PostgreSQL remains the source of truth for job status; broker state or a Celery callback alone is insufficient. Exact broker confirmation semantics, retry/lease schedule, and recovery operations remain open in `DECISIONS.md`.

## JSONB and schema versioning

Use JSONB for versioned, validated component payloads that vary by provider or stage: chunker parameters, embedding/generation settings, retrieval options, prompts, validation settings, and evaluator settings. Keep IDs, ownership, status, timestamps, frequently queried dimensions, and important references as relational columns. Store a `schema_version` with every persisted configuration snapshot. Migrations or explicit upcasters must define how older snapshots are read; never silently reinterpret them using a new default.

Configuration payloads must be validated at write time and execution time. Unknown fields should follow an explicit compatibility policy. Credentials and raw secret material are prohibited from JSONB snapshots.

## Storage boundaries and service extraction

In the initial hybrid deployment, PostgreSQL may host tables owned by multiple logical modules, but each module accesses its data through its persistence interface/repository contract. Do not use shared tables as an undocumented cross-module API. This allows extraction to begin with an API/message boundary while preserving the database, then move owned data only when justified.

Workspace/project authorization is required for reads and writes across PostgreSQL, object storage, and ChromaDB. Validate ownership before resolving a document object key or returning a preview; worker messages carry authorized owner/project/document references; index operations are scoped to validated logical index references; retrieval verifies candidate chunk/document ownership before returning text/citations; execution and trace reads are scoped to the owning project. The physical ChromaDB collection/tenant isolation strategy remains open, but logical authorization and cross-workspace isolation are mandatory regardless of that choice.

Future extraction considerations:

- **Ingestion/indexing:** owns processing job lifecycle and artifact/index-build metadata; consumes document references and writes chunk/index references.
- **Embedding:** should not own project authorization; operates on authorized, explicit requests and returns vectors/usage metadata or writes through the indexing contract.
- **Vector indexing:** owns physical index lifecycle and maps logical index IDs to ChromaDB resources; project ownership remains enforced by the platform.
- **Retrieval:** reads index/chunk references and returns ranked chunk IDs, scores, and safe source references.
- **Generation:** receives a versioned request and authorized context; returns answer/usage metadata. Execution persistence remains coordinated by the platform initially.
- **Evaluation:** owns evaluation job and metric-result lifecycle, referencing immutable dataset and pipeline versions.
- **Observability/analytics:** consumes execution/stage events; must preserve workspace authorization and retention rules.

Before an extraction, define the module's authoritative records, migration strategy, transaction boundary, event contract, and deletion behavior. Avoid dual writes without an outbox or equivalent consistency plan.

## Index lifecycle and rebuild safety

An index build is a separate lifecycle from Pipeline Version editing. Build into a new physical collection/index reference, validate expected dimensions/counts, then atomically update the project's active index reference. Keep the old validated index until the new index is active and retention permits deletion. Failed builds must not corrupt the existing index. Idempotency keys should include the source revision/chunk set, embedding fingerprint, and index configuration.

## Security, retention, and deletion

The data model must support project/workspace authorization, credential secrecy, upload validation, and secure deletion required by the PRD. Always persist stage-level execution metadata, provider/model identifiers and usage metadata when available, while redacting credentials and sensitive information. Content fields (prompts, retrieved chunks, generated answers) are configurable for capture. Retention duration and content-access policy are unresolved. A deletion workflow must account for PostgreSQL rows, object versions, ChromaDB collections, queued/retrying jobs and outbox events, traces, exports, and backups. Whether history is soft-deleted, scheduled for removal, or immediately purged is unresolved.

Isolation tests must prove that an identity in Workspace A cannot upload, preview, download, replace, delete, or otherwise access Workspace B documents; read B's chunks; build, query, or delete B's logical/physical index; retrieve B's text/citations; or inspect B's execution/job/trace records. Include API and worker paths, including forged IDs and replayed task messages. Tests must not depend on a particular ChromaDB collection/tenant strategy.

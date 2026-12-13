# Shared Contracts

## Purpose and boundaries

This document defines shared communication conventions for logical modules and deployment boundaries. It is a conceptual specification, not an implementation API, schema library, or task catalogue. Module-specific operations and payloads remain with their owning modules in `MODULE_BREAKDOWN.md` and the relevant design documents.

The approved deployment model is unchanged: Streamlit communicates with FastAPI; modules within FastAPI use in-process interfaces; ingestion/indexing and, from Release 2, evaluation run in independent Celery workers. Cross-deployment asynchronous work uses durable job state and the transactional outbox described in `ARCHITECTURE.md`. Shared contracts do not permit direct access to another module's internals or tables.

## 1. Contract principles

- Contracts are typed, documented, small, and explicitly versioned. A logical module depends on a public contract rather than another module's implementation.
- Keep co-deployed FastAPI module calls in-process through application/service interfaces. Do not add internal HTTP calls between those modules.
- Use API request/response contracts for user-facing synchronous work. Use versioned asynchronous task contracts across the broker boundary for long-running ingestion/indexing and Release 2 evaluation.
- Prefer compatible additive evolution: optional fields may be added without changing existing meaning; existing required fields and semantics remain stable within a supported schema version. A change that removes or changes meaning, or requires new data to be interpreted, needs an explicitly versioned schema/migration path.
- Consumers must identify the schema version they support. Reject unsupported incompatible versions with a safe, structured error. Persisted pipeline/configuration snapshots must be validated and read according to their recorded schema version; never silently reinterpret an old snapshot using new defaults.
- Exact version numbering and compatibility windows are implementation choices. These conventions do not select a serialization library or transport beyond the approved architecture.

## 2. Common context

Include only identifiers relevant to the operation. The common context can carry:

| Identifier | Use |
|---|---|
| `workspace_id` | Ownership scope when work belongs to a workspace. |
| `project_id` | Project scope when the operation concerns a project resource. |
| Actor/user identity | For protected user operations, FastAPI derives the stable `user_id` from a validated opaque server-side session for an active, email-verified account. A client-supplied actor ID is never trusted. Worker task context may preserve the initiating user ID for audit, but that ID does not authorize worker access. |
| `correlation_id` | Links the originating request and its downstream work, stages, and diagnostics. Create or validate it at the trusted ingress boundary and propagate it unchanged through the operation. |
| `execution_id` | Identifies a query, index operation, or evaluation execution when one exists. |
| `job_id` | Identifies durable asynchronous work. It remains stable through dispatch, retry, and redelivery. |
| `pipeline_version_id` | Identifies the immutable pipeline snapshot used by an operation, when applicable. |
| Document/revision references | Identify authorized source documents or immutable revisions when applicable. Pass stable IDs/references, not an assumption that the receiver may access their contents. |

**Trust and authorization:** workspace, project, actor, and resource IDs supplied by a client or present in a message are identifiers, not proof of permission. FastAPI establishes the actor from a validated session for an active, email-verified account and verifies that the user is the active owner of the selected workspace before authorizing the operation. A selected `workspace_id` is request context, not authority; verify the project's and resource's ownership through the owning service/repository interface on each operation. A worker loads the durable job and referenced resource records through their owning interfaces, validates that job, workspace, project, and resource ownership relationships agree, and confirms the operation is still permitted before acting. A task ID, audit actor ID, or replayed message never grants access by itself. Do not infer workspace ownership from an unvalidated object key, document ID, index ID, or client-supplied scope.

## 3. Request and result envelopes

Envelope names below are descriptive only; this document does not prescribe field names for every module.

### Requests

A request carries:

- The operation-specific, typed input or safe resource references.
- A schema version for the envelope and, where separately versioned, the configuration payload.
- The applicable common context: ownership scope, correlation ID, and execution/job/pipeline/document identifiers only when relevant.
- An idempotency identifier when the operation has repeatable side effects and needs deduplication.

Actor identity is established by FastAPI from the validated session, not accepted from the request body. Do not require every possible context identifier on every request. Avoid duplicating scope fields inside a payload when the envelope already provides them; if an operation needs both, validation must ensure they agree.

### Results

A result carries:

- A schema version and a typed operation result, status, or stable resource/result reference.
- Applicable correlation, execution, job, and ownership context needed to trace or authorize follow-up reads.
- Warnings, component identity/version, latency, or usage metadata when relevant and available.

Do not fabricate unavailable usage, scores, or pricing metadata. Large or separately retained outputs should be returned by stable authorized references rather than copied into unrelated envelopes. Keep result fields operation-specific; a health check, project read, and worker result do not need the same fields.

### Validation and payload conventions

Validate the envelope, schema version, required operation fields, identifiers, configuration, and capability compatibility at the receiving boundary. Reject malformed, unauthorized, or unsupported requests before side effects. Return a structured error and do not silently drop unknown fields when they may affect meaning. Versioned configuration values remain non-secret.

Keep synchronous request payloads limited to the data needed for that operation. Use object/document/revision or artifact references for large or persisted content. Asynchronous task payloads follow the stricter safe-reference rules in section 4. Credentials are never part of a request or result envelope.

## 4. Asynchronous task contracts

An asynchronous task message identifies durable work and tells a worker how to resolve its inputs for authorization. Ownership fields and an initiating `user_id` may be carried as context/audit data, but are not themselves authorization. The worker validates the durable job, active workspace owner, and resource relationships against authoritative records before acting. A task does not carry or depend on the user's session token. It carries:

- Stable `job_id` and task type.
- Task schema version (and a separate configuration schema version if needed).
- Trusted-origin ownership context, including workspace/project scope as applicable.
- `correlation_id` and a stable idempotency identifier for side-effecting work.
- Only the resource IDs/references and small task settings required to perform the work. Include execution, pipeline-version, document/revision, dataset-revision, or artifact references only where applicable.

Do not put provider credentials, raw uploaded documents, unnecessary document text, prompts, retrieved chunks, or generated answers in broker task payloads. Resolve approved content and secrets at runtime through their owning interfaces and authorized references.

FastAPI first commits the `JobRecord` and `OutboxEvent` atomically; the outbox relay in FastAPI publishes to the durable Celery broker and marks dispatch only after broker acceptance is confirmed. The exact broker, confirmation semantics, and relay policy remain open in `DECISIONS.md`. The database job record is the source of truth; a broker callback alone is not.

Workers report progress, safe status/error summaries, and stable result references through the job and owning-module interfaces. Report stage/progress details when available without making optional percentages or stage counts mandatory for every task. Persist results before marking a job successful.

Delivery is at least once. A redelivered message keeps the same job/idempotency identity. A worker must safely recognize completed or in-progress work, avoid duplicate side effects, and resume or return the durable result according to the task's idempotency behavior. Do not claim exactly-once delivery.

Illustrative task shape (field names are not an implementation requirement):

```text
task type: document.index
schema version: supported task contract version
job ID / idempotency ID / correlation ID: stable identifiers
ownership: workspace and project references
resources: authorized document revision and pipeline version references
settings: small, validated, non-secret task configuration
```

## 5. Standard error contract

Errors use a normalized structure with these applicable fields:

| Field | Meaning |
|---|---|
| Category | Stable classification for handling: validation/input/configuration, authentication/authorization, unsupported capability, provider, storage/persistence, or internal failure. |
| Code | Safe, stable machine-readable identifier for the specific failure. |
| Message | Short, actionable explanation suitable for the receiving caller; do not reveal protected resource existence or sensitive content. |
| Retryability | Whether this failure is eligible for retry. Validation, authorization, unsupported capability, and malformed-input failures are terminal; only eligible transient failures may retry. |
| Correlation ID | Connects the error to the request/task and its diagnostic records. |
| Stage/component | Identifies the originating stage or component when applicable. |
| Retry metadata | Attempt/limit or next-retry information when applicable and known; do not require it for non-retryable errors. |
| Safe diagnostics | Sanitized context useful for diagnosis without credentials, raw provider responses, stack traces to users, or sensitive document/prompt/answer content. |

Retry only transient failures, with bounded backoff and jitter as specified by the architecture. A retry does not change the job's idempotency identity. Normalize adapter-specific failures at the adapter boundary while retaining safe provider/component identity and the originating stage.

## 6. Lifecycle and status conventions

Asynchronous job state is persisted and exposed through authorized FastAPI status/result APIs. Use the applicable states:

- `queued`: durable job exists and awaits dispatch or execution.
- `running`: a worker has started the work.
- `succeeded`: required work completed and its result/reference is durable.
- `failed`: work reached a terminal failure; expose a safe error summary.
- `cancelled`: terminal only for operations that explicitly support cancellation and have recorded its outcome.

Dispatch may also be represented as `dispatching`, `dispatch-failed`, or `retrying`, as described in the architecture. Optional progress/stage detail does not replace the overall job state. State transitions and timestamps should be persisted through the owning job interface; stale or duplicate worker reports must not move a terminal job backward or overwrite a newer result.

An execution or pipeline stage can have partial results when later work fails. Preserve completed stage outcomes and record the failing stage/error; a partial execution is not reported as a successful complete answer. Distinguish an empty successful result from an error. Exact status enums beyond these shared meanings may be operation-specific and must be documented by the owning module.

## 7. Security and observability

- Registration creates an unverified account; successful email verification activates it before protected functionality is available. Password-reset tokens are time-limited and single-use; a successful reset revokes the user's existing sessions. Registration, authentication, and recovery responses must not reveal whether an email address is registered. Local development uses the approved local email sink and the same flow, without an authentication bypass.
- Propagate trusted workspace/project authorization context across in-process calls and task boundaries. Revalidate resource ownership at the owning module; never rely on UI filtering or a task ID alone.
- Exclude credentials from requests, results, tasks, logs, traces, metrics, and errors. Resolve credentials only through the approved registry/secret interface. Credentials must be encrypted at rest; O-005 leaves the protection mechanism open.
- Redact sensitive values and avoid copying document, prompt, retrieved-chunk, or answer content into diagnostics or asynchronous messages.
- Propagate one correlation ID across API ingress, outbox/broker dispatch, worker execution, provider calls, and stages. Keep job and execution IDs stable and distinct from the correlation ID.
- Always persist stage identity, status, latency, error category, and provider/model identifiers and usage metadata when available. Missing metadata is represented as unavailable, not invented.
- Prompt, retrieved-chunk, and answer capture is configurable at workspace/project level and disabled by default. When disabled, indicate that detailed content inspection is unavailable. Do not enable capture until access controls and retention are defined under O-008. Captured content remains subject to authorization, redaction, and the approved policy.

## 8. Testing expectations

For each public contract and deployment boundary, tests should verify:

- Valid and invalid envelope/payload validation, applicable required fields, and safe errors for unsupported schema versions.
- Backward compatibility for supported schema versions and explicit handling/migration for incompatible changes and persisted configuration snapshots.
- Stable identifier propagation, including correlation, job, execution, pipeline-version, and ownership context where applicable.
- Idempotent effects under retries and duplicate task delivery, including safe handling of already completed/in-progress work and preservation of durable results.
- Error normalization, retryability classification, bounded retry behavior, and secret/sensitive-data redaction.
- Ownership isolation for API and worker paths, including forged resource IDs and replayed messages that reference another workspace/project.
- Durable status/progress/result visibility through FastAPI for asynchronous work, including partial failures and terminal state behavior.

Use deterministic contract tests and fakes by default; integration tests exercise PostgreSQL/outbox, broker delivery, worker state, and authorization boundaries according to `TESTING_STRATEGY.md`. This specification defines expectations only and does not claim tests or application contracts have been implemented.

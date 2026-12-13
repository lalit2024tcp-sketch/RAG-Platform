# Coding Guidelines

## Scope

These guidelines implement the approved hybrid architecture: separately deployed Streamlit UI, modular FastAPI application, independent Celery workers, and explicit boundaries that permit future extraction. They do not authorize application implementation. Product requirements remain in the PRD; deployment responsibilities are in `ARCHITECTURE.md` and `MODULE_BREAKDOWN.md`.

## Module boundaries

1. Each logical module owns one responsibility and exposes a documented public interface.
2. Modules depend on contracts, not concrete implementations of other modules. Avoid circular imports and direct calls into another module's internal functions.
3. Modules in the same FastAPI deployment communicate through in-process application/service interfaces. Do not add network calls between co-deployed modules.
4. Cross-deployment work uses FastAPI APIs or versioned asynchronous task/message contracts. Long-running ingestion/indexing and Release 2 evaluation run as Celery jobs.
5. Persistence access goes through module-owned repositories/interfaces. Do not let a module casually mutate another module's tables. Shared PostgreSQL does not imply shared ownership.
6. Shared code should contain stable contracts and utilities, not become a place for unrelated business logic.
7. Do not create a separate deployed service for each RAG stage. Extraction requires an explicit decision, ownership boundary, contract, and operational justification.

## Configuration and provider adapters

- Represent every pipeline component selection and parameter set in typed, versioned configuration schemas.
- Validate configurations when saved and before execution; report incompatible capabilities with actionable errors.
- Store provider-specific settings in namespaced schema-validated extensions where needed. Never place credentials in a pipeline configuration.
- Keep provider SDK calls inside adapters. Normalize inputs/results, usage metadata, failures, and capability declarations.
- Keep Gemini, Groq, and ChromaDB replaceable through the same interfaces used by future implementations.
- Treat Pipeline Versions as immutable. Configuration edits produce a new version; never silently reinterpret old snapshots with new defaults.
- Fingerprint index inputs/settings. Rebuild derived artifacts only when dependencies change and switch active indexes only after validation.

## API and task contracts

- Define request/response schemas, ownership scope, schema version, and error behavior before implementation.
- Use stable IDs for workspace, project, pipeline version, document, job, execution, and trace correlation.
- Keep task payloads small and safe: use identifiers/object references instead of raw documents, prompts, or credentials where practical.
- Create JobRecord and OutboxEvent in the same PostgreSQL transaction. Publish through an outbox relay in the existing FastAPI deployment; do not treat a direct post-commit Celery publish as reliable dispatch.
- Assume at-least-once delivery. Give side-effecting jobs stable IDs/idempotency keys, persist worker progress/results, and make duplicate delivery safe. A publish accepted before a relay crash may be sent again.
- Return job/execution IDs for long-running work; expose state and terminal outcome through a documented status contract.
- Add explicit timeouts for provider, storage, and external operations.
- Keep provider and storage calls off the FastAPI event loop: prefer async clients or use bounded thread-pool isolation for blocking SDK/client calls. Do not create a new deployment unit to achieve this.
- Make retries bounded, observable, and limited to retryable failures. Use idempotency keys for side-effecting tasks.

## Data, security, and privacy

- Enforce workspace/project authorization in application and worker paths, not only in the UI.
- Validate uploads and constrain file handling according to approved limits.
- Protect provider credentials at rest and resolve them only when needed. Redact them from logs, task payloads, errors, traces, metrics, and exports.
- Avoid recording document content, prompts, retrieved chunks, or answers unless needed and permitted by the approved retention policy.
- Always record stage-level execution metadata and provider/model identifiers and usage metadata when available. Content capture for prompts, retrieved chunks, and generated answers is configurable; redact credentials and sensitive values. Retention duration and content-access policy remain unresolved in `DECISIONS.md`.
- Enforce ownership before object-key resolution, chunk text access, vector index operations, retrieval result return, and execution/trace reads. Worker task identifiers do not grant authorization.
- Preserve provenance from answer/citation to chunk, document revision, and source location when available.
- Implement deletion through all owned stores and queued work according to the approved policy.
- Treat cost as estimated when based on configured pricing; persist the pricing basis.

## Errors and observability

- Use typed error categories for invalid input/configuration, authorization, unsupported capability, provider failure, storage failure, and internal failure.
- Include safe component/stage identity, retryability, correlation ID, and actionable context.
- Do not show raw stack traces or provider responses to end users; retain sanitized diagnostics for operators.
- Emit structured logs and OpenTelemetry-compatible trace/metric context across API requests, broker tasks, workers, provider calls, and stages.
- Record stage lifecycle, latency, status, and token/cost data where available. Missing provider data must be represented as unavailable, not fabricated.

## Testing and change control

- Test public module contracts independently and provider adapters against shared contract suites.
- Use deterministic fakes/mocks for unit and standard integration tests; keep live provider tests controlled and opt-in.
- Test workspace isolation, secret redaction, idempotency/retry, index replacement safety, and version snapshot integrity.
- Preserve PRD requirements and release ordering. Any scope or architecture proposal must be explicitly labeled and approved before implementation.
- Update the relevant documentation when a contract, schema, deployment boundary, provider capability, or decision changes.
- Keep implementation steps small and reviewable. Do not combine unrelated features or optimize prematurely.
- Do not commit without explicit user approval.

## Future service extraction checklist

Before extracting a module, confirm: stable versioned contract; explicit data ownership; no hidden cross-module table access; auth propagation; timeouts; retry and idempotency semantics; correlation tracing; contract/integration tests; migration and rollback plan; measurable reason for extraction. Until then, use in-process interfaces for co-deployed FastAPI modules.

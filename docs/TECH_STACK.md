# Technology Stack

## Approved stack

This document records the approved initial technology choices. Specific package versions and service products not stated here must be selected during the relevant implementation step and recorded in `DECISIONS.md`; this document does not pin versions prematurely.

| Area | Approved choice | Role and trade-off |
|---|---|---|
| Frontend | Streamlit, separately deployed | Python-based interactive configuration and results UI. Fast to build for an engineering workbench; complex multi-user interaction and fine-grained client state may require careful design. React/Next.js are not selected. |
| Backend | Python + FastAPI, modular application | Typed API and application boundary for project/pipeline management and online RAG query orchestration. Python aligns with the RAG/evaluation ecosystem; internal boundaries must be enforced to prevent coupling. |
| Background processing | Celery with a durable message broker | Independent workers for ingestion/indexing; evaluation workers enter in Release 2. FastAPI persists JobRecord and OutboxEvent atomically in PostgreSQL before an in-process outbox relay publishes to Celery. Broker product, confirmation semantics, and local setup remain open. Delivery is at least once, so worker effects must be idempotent. |
| Structured data | PostgreSQL | System of record for workspace/project ownership, pipeline versions, datasets, executions, traces/metrics, and job state references. |
| Flexible configuration | PostgreSQL JSONB where appropriate | Stores schema-versioned stage/provider settings alongside relational identity, ownership, and constraints. JSONB does not replace relational relationships or typed validation. |
| Document/artifact storage | S3-compatible abstraction | Keeps document bytes and large artifacts outside relational rows and allows storage implementations to change. Exact local/deployed service is undecided. |
| Initial vector store | ChromaDB | Stores vectors and chunk references behind a vector-store contract. Persistence/deployment mode and collection isolation details remain to be decided. |
| Initial embeddings | Google Gemini | Initial embedding provider behind a provider-neutral embeddings interface. Model identifier, dimensions, and supported settings must be validated and snapshotted. |
| Initial generation | Groq | Initial generation provider behind a generation interface. Provider/model identifiers, response metadata, usage, errors, and timeout behavior are normalized. |
| Observability | Structured logging plus OpenTelemetry-compatible traces and metrics | Correlates API requests, jobs, executions, and stages. Telemetry backend and content retention policy remain open. |
| Initial development | Local development | Keeps the first workflow straightforward. Exact container/broker/storage local setup remains a decision. |
| Ownership/authentication | Workspace-scoped data ownership; minimal initial authentication | Workspace/project boundaries are foundational. The concrete auth mechanism, membership model, and credential scope are unresolved. |

## Provider and component abstractions

Provider adapters hide vendor-specific APIs. Stage contracts remain independent from provider SDKs:

- `EmbeddingProvider`: embeds text and reports dimensions/usage where available.
- `GenerationProvider`: accepts normalized messages/context and returns generated content, usage, and provider metadata.
- Future capability contracts: reranking, grounding/validation, and evaluation, added according to the PRD roadmap.
- `VectorStore`: creates, queries, filters, persists, and deletes indexes/collections through normalized operations.
- `DocumentParser` and `Chunker`: return normalized content, chunks, metadata, source locations where available, and typed failures.

The initial Gemini, Groq, and ChromaDB adapters are the first implementations of these contracts, not special cases in orchestration logic. New providers and stores must pass the same adapter contract suite and declare supported capabilities and constraints.

## Configuration and environment handling

Configuration is separated into:

1. **Application configuration:** environment-specific service URLs, database connection, broker connection, storage endpoint, and telemetry settings.
2. **Pipeline configuration:** versioned, non-secret stage settings persisted with the Pipeline Version.
3. **Provider connection secrets:** credentials must be encrypted at rest and resolved through protected values or references. Their workspace/project scope and the exact secret-storage, encryption, and key-management mechanism remain open under `DECISIONS.md` O-005.

Never commit secrets or place them in pipeline exports, logs, traces, task payloads, or API responses. Task messages should carry identifiers and safe configuration references rather than raw credentials or document content where possible. Local secret handling must be documented before provider integration begins.

## Trade-offs and constraints

- Separate Streamlit and FastAPI deployments allow independent UI/API processes but require an explicit API contract and authentication flow.
- Separate Celery workers isolate long-running resource use; broker failures and duplicate delivery require durable task state, idempotency, and operational visibility.
- PostgreSQL JSONB supports provider-specific settings but requires schema versioning and application validation to avoid unstructured configuration drift.
- S3-compatible storage provides a portable boundary but does not decide local emulator, production provider, lifecycle, or encryption policy.
- ChromaDB is the initial approved store; alternate stores remain possible through the adapter, subject to capability differences.
- Gemini and Groq are initial providers only. Availability, model aliases, pricing, rate limits, and licensing can change and must be treated as runtime/configuration data rather than hard-coded assumptions.

## Deferred stack choices

The broker product, local object-storage implementation, secret manager, authentication library/provider, telemetry backend, SQL access library/migration tool, dependency manager, and exact model identifiers are intentionally not selected here. See `DECISIONS.md` for available options, implications, and the point at which each choice must be finalized.

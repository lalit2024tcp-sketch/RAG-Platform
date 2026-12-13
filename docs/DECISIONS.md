# Architecture and Engineering Decisions

## How to use this register

This register separates **approved decisions** from **open decisions**. Open decisions are recorded for visibility and do not block the approved documentation work. Before an implementation step depends on an open item, finalize it with the user and update this register. No recommendation below silently settles an open question.

## Approved decisions

### ADR-001 — Hybrid architecture

- **Status:** Approved.
- **Decision:** Use a separately deployed Streamlit frontend, modular FastAPI application, and independently running Celery workers. Keep explicit module and service boundaries and future extraction paths. Do not deploy every RAG stage as its own microservice.
- **Initial grouping:** project/pipeline APIs, retrieval, query orchestration, generation, validation, and execution tracking in FastAPI; parsing, chunking, embedding, and indexing together in an ingestion/indexing worker; evaluation worker introduced in Release 2.
- **Persistence ownership:** PostgreSQL is initially shared by logical modules with explicit entity ownership and module-owned repository/persistence interfaces; no database-per-module deployment is introduced.
- **Reliable dispatch:** FastAPI writes the job record and transactional outbox event in one PostgreSQL transaction. An outbox relay within the FastAPI deployment publishes to Celery; workers are idempotent because delivery may be at least once.
- **Execution observability:** Always record stage metadata, provider/model identifiers, status, latency, and usage metadata when available. Redact credentials/sensitive values. Prompt, retrieved-chunk, and answer content capture is configurable at workspace/project level and disabled by default. When disabled, clearly indicate that detailed content inspection is unavailable. Access controls and retention must be defined before content capture is enabled.
- **Rationale:** Supports modularity and independent scaling of UI/background work without premature distributed-system complexity.
- **Implication:** Supersedes the earlier recommendation of a purely modular-monolith deployment. FastAPI remains modular internally; it is not a monolithic deployment of the entire product.

### ADR-002 — Approved initial technology choices

- **Status:** Approved.
- **Decision:** Streamlit; Python + FastAPI; PostgreSQL with JSONB where appropriate; S3-compatible object storage abstraction; ChromaDB initially; Google Gemini embeddings initially; Groq generation initially; Celery with durable broker; structured logs plus OpenTelemetry-compatible tracing/metrics; local development initially.
- **Implication:** Gemini, Groq, and ChromaDB must remain replaceable via stable capability interfaces and adapters. Do not use React or Next.js.
- **Still open within this decision:** exact model identifiers, broker product, local object storage, and observability backend.

### ADR-003 — Workspace-scoped ownership

- **Status:** Approved.
- **Decision:** Scope data ownership through workspaces and projects. A user may own multiple workspaces; each workspace has exactly one active owner initially.
- **Implication:** API and worker access must enforce workspace/project authorization. Workspace invitations, sharing, and additional roles are deferred.

### ADR-004 — FastAPI-managed authentication and sessions

- **Status:** Approved.
- **Decision:** FastAPI manages independent email/password registration and sign-in. Registration creates an unverified account; successful email verification activates it before protected platform access is allowed. Passwords are stored as Argon2id hashes. FastAPI issues opaque, revocable server-side sessions; the initial configurable defaults are a 30-minute idle timeout and a 12-hour absolute timeout.
- **Recovery and responses:** Password recovery/reset is included in the initial release. Reset tokens are time-limited and single-use; successful reset revokes the user's existing sessions. Registration, authentication, and recovery responses do not reveal whether an email address is registered.
- **Session flow:** Streamlit uses the same authentication flow in local development, keeps the session token in server-side session state, and forwards it to FastAPI as a bearer token. Local development delivers verification and password-reset messages through the approved local email sink. No authentication bypass is allowed. Logout and expiry invalidate the server-side session.
- **Implication:** FastAPI is the authentication authority and derives user identity from a validated session. External identity providers and enterprise SSO remain future evolution paths, not initial-release requirements.

### ADR-005 — PRD and release scope preservation

- **Status:** Approved governing constraint.
- **Decision:** The user-provided PRD remains the source of product requirements; preserve Release 1, Release 2, and Release 3 scope. The vertical slice is a narrow early milestone inside Release 1, not a scope replacement.

### ADR-006 — Fallback model release placement

- **Status:** Approved.
- **Decision:** Release 1 lets users configure and validate a fallback model for a pipeline stage where supported. Release 3 adds advanced fallback selection policies, execution, recovery behavior, and observability.
- **Implication:** Release 1 configuration does not imply the advanced runtime fallback behavior scheduled for Release 3.

### ADR-007 — Initial workspace membership

- **Status:** Approved.
- **Decision:** Users register independently and may own multiple workspaces. Each workspace has exactly one active owner initially. Users cannot join another user's workspace in the initial release; invitations, workspace sharing, and additional roles are deferred.
- **Implication:** Retain `WorkspaceMember` as the user/workspace relationship, with the owner role as the only initial role, so collaboration can be added later without changing the ownership model.

## Open decisions

| ID | Decision/question | Available options | Recommendation (not a decision) | Implications | Must finalize by |
|---|---|---|---|---|---|
| O-003 | Which Celery broker is the durable broker, and what publisher confirmation semantics are available? | Redis; RabbitMQ; another supported broker; broker-specific publish confirmation options | Select based on durability, confirm support, operations familiarity, and deployment target; validate the outbox relay against the selected broker. | Impacts dispatch confirmation, recovery, retry/redelivery behavior, local setup, and operations. At-least-once delivery and idempotent consumers are assumed; exactly-once delivery is not. | Before worker implementation/local workflow is finalized. |
| O-004 | How will object storage work locally and in later deployment? | Local filesystem adapter; S3-compatible local service; cloud S3-compatible provider | Keep the object-store interface stable and choose the lightest local option that exercises production-like semantics. | Affects upload/download tests, lifecycle, URL handling, and portability. | Before first document upload milestone. |
| O-005 | Which mechanism and scope protect provider credentials? | Workspace-scoped connection; project-scoped connection; local environment secret for initial development; managed secret store; encrypted database value | Provider credentials must be encrypted at rest. Select a protected secret reference with clear scope and runtime resolution; the exact encryption, key-management, and storage mechanism remains open. | Affects registry schema, auth, worker access, rotation, and security controls. | Before first live Gemini/Groq integration. |
| O-006 | Which exact Gemini embedding model and Groq generation model are initial? | Choose from currently supported models and available account capabilities; identifiers may be stable versions or provider aliases | Select only after verifying supported APIs, dimensions/limits, pricing/usage fields, and credentials in the implementation environment. | Affects dimensions, index compatibility, request schemas, costs, availability, and reproducibility. | Before provider adapter acceptance. |
| O-007 | Which ChromaDB mode/version and isolation mechanism? | Embedded/persistent local; client/server; separate collections per project; another namespace strategy | Use a project-scoped logical index abstraction and test isolation; select physical mode based on the approved runtime. | Affects persistence, concurrency, deletion, backups, and future extraction. | Before index implementation. |
| O-008 | What access controls and retention policy apply to captured execution trace content? | Retention by data class or fixed duration; project/workspace owner only or role-based access | Approved capture behavior: always persist stage metadata, provider/model identifiers, status, latency, and usage metadata when available; prompt/retrieved-chunk/answer content capture is configurable at workspace/project level and disabled by default. When disabled, indicate that detailed content inspection is unavailable. Define access controls and retention before enabling content capture. | Capture behavior is approved; access and retention remain open because trace content may be sensitive. These details affect storage, authorization, deletion, and inspection UI. | Before content capture can be enabled. |
| O-009 | What are retention and secure deletion semantics? | Immediate purge; scheduled deletion; soft deletion then purge; policy by data class | Define lifecycle across PostgreSQL, object versions, ChromaDB, queued jobs, traces, exports, and backups. | Required by PRD; affects data model, worker cleanup, user messaging, and compliance posture. | Before deletion/project management acceptance. |
| O-010 | Is OCR performed or only detected in Release 1? | Detection and indicate OCR required/unavailable; integrate OCR provider; local OCR library | Preserve the PRD minimum detection/indication behavior; decide additional OCR processing only if explicitly desired and scoped. | Affects parser dependencies, quality, language support, processing time, and sensitive content handling. | Before scanned-PDF acceptance is finalized. |
| O-011 | What are upload/file and concurrency limits? | Set initial bounded limits; leave limits configurable by deployment; define quantitative service targets later | Choose safe configurable limits before production-like use; no quantitative targets are specified in PRD. | Affects validation, worker sizing, storage, performance tests, and user errors. | Before ingestion release acceptance. |
| O-012 | Which local service orchestration workflow is required? | Direct processes/venv; Docker Compose; mixed approach | Keep local startup straightforward and document prerequisites; decide from team environment. | Affects developer onboarding, service health checks, and reproducible tests. | Foundation milestone. |
| O-013 | Which SQL access and migration tools are used? | SQLAlchemy/Alembic; SQLModel/Alembic; direct SQL plus migration tool; alternatives | Choose a mature migration-backed approach compatible with modular data ownership and testability. | Affects transaction boundaries, JSONB validation, migrations, and extraction. | Before database implementation. |
| O-014 | Which telemetry backend and retention? | Local collector/backend; managed OpenTelemetry-compatible backend; logs/metrics provider | Keep instrumentation exporter-neutral; select backend for local and target deployment needs. | Affects visibility, cost, sensitive-data controls, and operations. | Before end-to-end execution observability acceptance. |
| O-015 | What is the citation location granularity/format? | Document only; page; chunk; page and chunk/source offsets; provider-specific references normalized | Preserve document and chunk references at minimum; define visible format based on parser capabilities. | Impacts parser output, chunk schema, citation UI, grounding checks, and export. | Before source citation acceptance. |
| O-016 | How is provider pricing maintained for estimates? | Versioned manual pricing config; provider catalog/API where available; report unavailable when unknown | Store a versioned pricing basis and label estimates; do not fabricate cost when inputs are missing. | Affects analytics correctness, stale pricing, historical comparisons, and reporting. | Before Release 2 cost reporting. |
| O-017 | How is the provider/model catalog maintained? | Curated catalog; provider discovery; hybrid curated plus periodic discovery | Start curated for supported capabilities and expose availability timestamps; use discovery only where provider metadata is reliable. | Affects registry correctness, capability validation, and maintenance burden. | Before model registry is accepted in Release 1. |
| O-018 | What are custom chunking and custom endpoint extension mechanisms? | Configuration-only templates; registered plugin/adapter; compatible HTTP endpoint contract | Do not execute arbitrary user code in the initial scope; define a safe endpoint contract if needed. | PRD names custom chunking and compatible custom reranking endpoints but does not define extension mechanics. | Before those specific integrations are implemented. |
| O-019 | How is service data ownership changed during future extraction? | Shared PostgreSQL with strict module-owned tables; database/schema per service; staged migration | Use shared PostgreSQL initially with explicit logical ownership, module-owned repositories, and no direct access to another module's internal tables. Do not introduce a database per module now; defer physical separation until extraction is justified and migration is designed. | Affects transaction handling, event consistency, migrations, and operations. | Before any service extraction. |
| O-020 | Which exact boundaries/targets define service extraction? | Workload threshold; independent release cadence; fault/security isolation; operational ownership | Require measurable scaling, reliability, release-independence, or security need plus a cost/rollback plan. | Prevents premature services; exact quantitative thresholds depend on observed workloads. | Before the first proposed extraction. |
| O-021 | What are the outbox relay lease/poll/recovery and exhausted-dispatch operational policies? | Startup plus periodic polling; lease expiration; operator retry/requeue; configured bounded retry window | Keep outbox events durable and visible; recover pending/stale leases; never drop a job silently. Choose timings and operator workflow after the broker's confirmation behavior is known. | Affects dispatch latency, duplicate delivery window, operational recovery, and monitoring thresholds without changing deployment topology. | Before worker implementation is accepted. |

## Decision review cadence

Review unresolved items at the milestone that first depends on them. Update this document with status, decision owner/approval, date, rationale, and consequences. Do not treat a recommendation in an architecture document as approval of an open item. No implementation or Git commit is authorized by this register alone.

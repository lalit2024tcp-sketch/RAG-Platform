# Implementation Roadmap

## Authority and sequencing

This roadmap preserves the PRD's three releases and all listed scope. It adds a narrowly bounded initial vertical slice ahead of the remaining Release 1 work to validate the end-to-end architecture. The vertical slice is a milestone within Release 1, not a replacement for Release 1. No schedule or owner is implied.

The approved hybrid deployment model applies throughout: Streamlit UI, FastAPI modular application, ingestion/indexing Celery worker, and evaluation worker beginning in Release 2. See `ARCHITECTURE.md` and `MODULE_BREAKDOWN.md` for boundaries and contracts.

## Milestone 0 — Foundation decisions and contracts

**Purpose:** make the first implementation step reviewable and establish cross-cutting contracts without broadening the first feature slice.

1. Confirm the minimal authentication interpretation, workspace ownership model, provider credential handling, trace retention, and local broker/storage setup. Unresolved items are tracked in `DECISIONS.md`; documentation creation is not blocked by them.
2. Define versioned configuration and stage request/response/error envelopes, ownership context, correlation/execution/job IDs, and idempotency behavior.
3. Define conceptual persistence entities and migrations for workspace/project, document/job, pipeline/version, index reference, execution, and stage metadata.
4. Establish local development startup for Streamlit, FastAPI, PostgreSQL, broker, worker, storage abstraction, and ChromaDB. Select actual local service implementations through recorded decisions.

**Acceptance:** boundaries and interface contracts are documented; local services can be started and health-checked; no product component is implemented beyond foundation needed for the next approved step.

## Milestone 1 — Initial vertical slice: one complete RAG pipeline

**Scope (deliberately limited to these capabilities):**

1. Project creation.
2. Document upload.
3. Document parsing and preview.
4. One chunking strategy/configuration sufficient for the slice.
5. Gemini embeddings.
6. ChromaDB indexing.
7. Dense retrieval.
8. Groq generation.
9. Source citations.
10. Basic execution tracking and stage-level metadata.

**Sequence:**

1. Create a workspace/project and verify project-scoped authorization.
2. Upload one supported document, persist its object reference and status, and return a document/job ID.
3. Process the document in the ingestion/indexing worker; extract text and provide a preview.
4. Apply the selected initial chunker and persist chunk identity/source metadata.
5. Generate vectors through the Gemini adapter and validate dimensions.
6. Build a ChromaDB index under a project-scoped logical index reference.
7. Submit a natural-language query to FastAPI; embed query, retrieve dense results, and pass retrieved context to Groq.
8. Return answer and source references; persist execution/stage status, timings, component IDs, and usage metadata where available.

**Acceptance criteria:** a user can complete the path from project creation through a cited answer; the answer is linked to retrieved source chunks; the ingestion job and query execution expose status; stage metadata is traceable by execution ID; provider/storage errors are actionable and secrets are redacted; project ownership is enforced; retrying a job does not create duplicate active indexes or corrupt an existing one.

**Testing:** unit/contract tests for parser, chunker, embedding, vector-store, and generation interfaces; integration tests for database, transactional outbox, object storage, broker/worker, and ChromaDB; verify atomic job/outbox persistence, failed dispatch recovery, stale lease reclaim, duplicate delivery, and idempotent effects; provider calls mocked for deterministic tests with separately controlled live smoke checks; end-to-end test using a small fixture document and known query; cross-workspace tests for documents, object content, chunks, indexes, retrieval, executions, and traces; event-loop responsiveness, error redaction, and citation traceability tests.

**Explicitly deferred from this slice:** other providers/stores, additional chunking/retrieval strategies, reranking, metadata filtering, advanced validation, evaluation, experiments/comparison, dashboards, fallback configuration, fallback execution/recovery, export, and query transformations. These remain in their PRD releases below.

## Remaining Release 1 — Core RAG Builder

**PRD outcome:** users can independently configure and execute working RAG pipelines.

1. **Complete ingestion and management:** single/multiple PDF and plain text uploads, direct text input, name/format/size/status, parse extraction, scanned-PDF detection and clear OCR-required/unavailable behavior, preview, remove/replace, document metadata, unique IDs, meaningful unsupported/corrupt errors. Batch ingestion/indexing must accept multiple documents as a batch, expose batch and per-document progress/outcomes, and isolate item failures so successful items and existing active indexes are not corrupted by another item's failure.
2. **Complete chunking and metadata:** fixed-size, recursive, semantic, and custom chunking; size/overlap/separators/semantic thresholds/min/max; document-level extraction; custom metadata fields and assignment at document/chunk levels; chunk preview including text/size/metadata; regeneration after configuration changes; filters for downstream retrieval.
3. **Complete embeddings and indexing:** provider selection across OpenAI, Hugging Face, Sentence Transformers, Google, and Cohere; model dimensions, batch size and supported model settings; FAISS and ChromaDB; similarity metric, index config, persistence, naming, document/chunk associations; dimensionality/compatibility checks; safe re-embedding/rebuild on relevant changes.
4. **Complete model registry:** provider registration and credential configuration, model selection, independent stage assignments, model settings, connectivity tests, availability/capabilities, stage defaults, compatibility validation, and capability-based extensibility. In Release 1, users can configure and validate a fallback model for a stage where supported. Release 3 adds advanced fallback selection policies, execution, recovery behavior, and observability.
5. **Complete retrieval:** dense/semantic, BM25 sparse, hybrid, MMR, metadata filtering; Top-K, threshold, filters, dense/sparse weights, MMR diversity; inspect chunks, sources, scores, compare retrieval configurations. Query rewriting, expansion, and decomposition are in Release 3 per release prioritization, although named in the overall functional requirements.
6. **Complete reranking:** optional none/cross-encoder/Cohere/Hugging Face/compatible custom endpoint; initial and final Top-K, supported threshold; inspect original and reranked rankings and scores.
7. **Complete generation:** OpenAI, Google Gemini, Anthropic Claude, Hugging Face-hosted, and compatible providers; independent selection; temperature, output tokens, system/user templates, context formatting, response format; query testing; prompt/context inspection; citations and supporting source display.
8. **Basic grounding and validation:** configured faithfulness, answer/context relevance, citation verification, hallucination/grounding checks and abstention handling; support selectable LLM evaluators and compatible NLI/classification models, independently configurable by validation task, with thresholds where applicable; show unsupported claims, trace citations, expose supported scores/explanations.
9. **Release 1 integration and acceptance:** independent project configuration; full query path; stage errors/status/latency; retry transient provider failures; no partial failure corruption; verify all module acceptance criteria in the PRD.

**Testing and release gate:** adapter contract suite for every supported provider/store; compatibility matrix tests; document and metadata fixtures; batch upload/index tests covering per-document progress, mixed success/failure, and preservation of valid active indexes; retrieval ranking/filter cases; reranking order/Top-K; generation prompt/context/citation tests; grounding golden cases covering task-specific LLM/NLI/classification model assignments, applicable thresholds, and unsupported checks; fallback configuration validation for supported stages; security/isolation and deletion checks; full regression of the vertical slice. Release 1 is complete only when the listed remaining capabilities and corresponding PRD criteria pass.

## Release 2 — Evaluation and Experimentation

**PRD outcome:** users benchmark different RAG architectures and identify suitable configurations.

1. Evaluation dataset management: create datasets, add questions and expected answers/relevant sources/context, import data, reuse datasets, preserve dataset revisions.
2. Evaluation framework adapters: Ragas and DeepEval; standardized metric identifiers and framework-specific settings.
3. Metrics: Context Precision/Recall, Hit Rate, MRR, NDCG; Faithfulness, Answer Relevance, Answer Correctness, Context Relevance, hallucination-related metrics; judge and embedding model configuration.
4. Evaluation worker deployment: asynchronous dataset execution, status/retry/error handling, case-level and metric-wise results.
5. Pipeline duplication and experiment tracking: multiple configurations executed against the same dataset and compatible evaluation settings; immutable run snapshots.
6. Comparison UI/API: side-by-side normalized results, differences, historical results, and identification of best configuration by selected metrics.
7. Query-level observability and analytics: original/transformed query, retrieved chunks/scores, reranking, final context/prompt, answer/citations, validation, tokens, latency, estimated cost, total/success/failure queries, average stage latency, evaluation/retrieval results.

**Testing and release gate:** dataset import/validation and revision tests; framework adapter contracts; metric mapping and per-case result tests; job idempotency and partial failure; comparison compatibility and normalization; repeat-run configuration provenance; latency/token/cost capture and estimate labeling; query inspection authorization. A comparison must use the same dataset revision and compatible evaluation settings as required by the PRD.

## Release 3 — Advanced Optimization and Portability

**PRD outcome:** users manage, optimize, reproduce, and export sophisticated RAG architectures.

1. Pipeline version history, duplicate versions, compare configuration changes, and restore a prior configuration as a new executable version.
2. Advanced query transformation: rewriting, expansion, and decomposition as independently configurable capabilities.
3. Context compression in query orchestration/context assembly, preserving source provenance.
4. Advanced fallback selection policies, execution, recovery behavior, and observability for supported stages. Release 1's basic fallback model configuration remains available.
5. Advanced grounding and validation.
6. Advanced analytics and optimization recommendations, with metric evidence and scope made clear.
7. Python code export with component settings, model assignments, dependency information, readable code, and no credentials.
8. Reusable pipeline templates.

**Testing and release gate:** historical snapshot and schema compatibility tests; version diff/restore tests; transformation contract tests; fallback behavior tests for provider error classes; advanced validation evidence tests; recommendation metric provenance; export mapping and secret-exclusion tests; template reuse tests. Export must represent the selected version and preserve supported component configuration.

## Cross-cutting acceptance criteria

- Every execution has a unique identifier and stage status/timing; errors identify their originating component.
- API and worker operations enforce workspace/project authorization.
- Credentials are encrypted at rest and never appear in logs or exported code.
- Uploads are validated; project data can be securely deleted according to the approved retention policy.
- Config schemas are versioned; provider/model integrations use standardized interfaces.
- Retries are bounded and limited to transient failures; processing is idempotent.
- Partial failures do not corrupt existing pipeline configurations or active indexes.
- Cost values use configured provider pricing and are explicitly identified as estimates.

## First implementation milestone recommendation

Start only after the architecture documentation review and required foundation decisions for the chosen step. The recommended first feature milestone is **Milestone 1, the narrow initial vertical slice**, because it validates project isolation, asynchronous ingestion, provider adapters, index lifecycle, query orchestration, citations, and observability in one coherent path. Select only one supported chunking option and the approved initial Gemini/Groq/ChromaDB integrations for that slice; do not pull Release 1's broader provider/strategy matrix into it.

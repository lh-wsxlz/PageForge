# PageForge Agent Delivery Plan

## Product boundary

The first release targets Vue 3 and one project-level framework. The agent operates on a framework-neutral page IR and a separate behavior model. Raw generated Vue code is an output and escape hatch, not the primary editing source.

The first release deliberately excludes React support, real-time collaboration, arbitrary npm packages, and bidirectional source-code/AST editing.

## Architecture decisions

1. The page document is the canonical editing model.
2. Components expose manifests with props, events, slots, and child constraints.
3. Agent changes use validated patches instead of regenerating whole pages.
4. Visual editing and agent editing write to the same semantic model.
5. Behavior is declarative for common cases and uses an isolated code escape hatch for advanced cases.
6. A single LangGraph workflow owns orchestration. Multi-agent collaboration is deferred until a measured subproblem justifies it.

## Milestones

### M0: Contracts and renderer — complete

- [x] Shared component manifests.
- [x] Page, behavior, condition, and repeat contracts.
- [x] Recursive Vue renderer.
- [x] Example page consumed by frontend and backend.
- [x] FastAPI component and validation APIs.
- [x] Backend tests and frontend build verification.

Acceptance: the sample page renders from JSON and invalid pages are rejected with node-level errors.

### M1: Visual editor

- [ ] Catalog, canvas, and inspector shell.
- [ ] Insert, move, nest, duplicate, and delete nodes.
- [ ] Property editing generated from component manifests.
- [ ] Undo, redo, autosave, and page snapshots.

Acceptance: a user can create and edit a complete page without writing code, then reload it without data loss.

### M2: Behavior runtime

- [ ] Page state and data bindings.
- [ ] `setState`, `request`, `navigate`, `showToast`, and `openModal`.
- [ ] Conditions, repeat bindings, and transition presets.
- [ ] Event and execution log inspector.

Acceptance: the sample search form updates state, performs a mocked request, and displays filtered results.

### M3: Agent generation

- [ ] LangGraph orchestration with component-search tools.
- [ ] Page planning and patch generation.
- [ ] Schema validation and bounded automatic repair.
- [ ] Diff preview and human approval.
- [ ] Run streaming through SSE.

Acceptance: natural-language changes produce minimal patches that apply without changing unrelated nodes.

### M4: Persistence

- [ ] MySQL projects, pages, component versions, and run records.
- [ ] Redis run state, cancellation, idempotency, and stream delivery.
- [ ] Version history and rollback.

Acceptance: interrupted runs are visible and recoverable, and every applied page change has a durable version.

### M5: Code output and custom components

- [ ] Deterministic Vue project export.
- [ ] Generated custom Vue component workflow.
- [ ] Dependency allowlist, Vue compilation, and type/build validation.
- [ ] Isolated preview execution.

Acceptance: an exported project builds and runs; generated custom components cannot access host credentials or arbitrary network APIs.

### M6: Memory and evaluation

- [ ] Project-scoped task summaries and user preferences.
- [ ] Memory retrieval, deduplication, compression, and expiry.
- [ ] Golden prompt set and generation metrics.
- [ ] Failure and regression reports.

Acceptance: memory improves repeat-task success without overriding current constraints, and the golden set can detect regressions.

### M7: Optional multi-agent review

- [ ] Custom-component generation subgraph.
- [ ] Screenshot-based visual reviewer.
- [ ] Measure quality, latency, and cost against the single-agent baseline.

Entry condition: deterministic validation and the single-graph workflow are already stable.

## Working rules

- Every milestone ends with automated checks and a manual acceptance path.
- Agent output is untrusted until schema, component, and build validation pass.
- New abstractions require a current caller and a measured problem.
- Security boundaries are not deferred until after code execution works.


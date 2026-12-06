# PageForge Agent Delivery Plan

## 产品边界

首个版本面向 Vue 3 和单一的、项目级框架。Agent 在一个框架无关的页面 IR（中间表示）和独立的行为模型上操作。生成的原始 Vue 代码是输出和逃生通道（escape hatch），而非主要的编辑来源。

首个版本有意不支持 React、实时协作、任意 npm 包，以及双向的源码/AST 编辑。

## 架构决策

页面文档是权威的编辑模型。

组件暴露清单（manifest），其中包含 props、events、slots 和子节点约束。

Agent 的变更使用经过校验的补丁（patch），而不是重新生成整个页面。

可视化编辑和 Agent 编辑写入同一个语义模型。

行为在常见场景下是声明式的，并对高级场景使用隔离的代码逃生通道。

由单个 LangGraph 工作流负责编排。多 Agent 协作推迟到出现可度量的子问题、且该子问题足以证明其必要性时再引入。

## Milestones

### M0：契约与渲染器 —— 已完成

- [x] 共享组件清单。
- [x] 页面、行为、条件和重复契约。
- [x] 递归 Vue 渲染器。
- [x] 前端和后端共同消费的示例页面。
- [x] FastAPI 组件与校验 API。
- [x] 后端测试和前端构建验证。

验收：示例页面能从 JSON 渲染，且非法页面会被拒绝并给出节点级错误。

### M1: 可视化编辑器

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

### M7: 可选的多 Agent 评审
- [ ] 自定义组件生成子图。
- [ ] 基于截图的视觉评审器。
- [ ] 对照单 Agent 基线，度量质量、延迟和成本。

Entry condition: deterministic validation and the single-graph workflow are already stable.

## Working rules

- Every milestone ends with automated checks and a manual acceptance path.
- Agent output is untrusted until schema, component, and build validation pass.
- New abstractions require a current caller and a measured problem.
- Security boundaries are not deferred until after code execution works.


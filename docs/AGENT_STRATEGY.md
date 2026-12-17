# PageForge Agent 策略草案

状态：核心策略已确认并落地。M3 页面 Agent、M4 持久化与运行状态、M5 受控组件/CodePatch/导出、M6 记忆与评测已经实现。页面 Agent 已升级为 Planner、Executor、Reviewer 的顺序多角色工作流；M6.5 通过统一 ChangeSet 将页面、组件、脚本和接口草稿作为一次确认与事务应用，并补充运行超时、重试、审计和 Agent 记忆运营界面。并行写页面和基于截图的视觉评审仍保留为可选实验。

M5 没有突破 M3 的安全边界。页面修改仍输出领域 `PagePatch`；M6.5 允许同一任务在受控 `resourceDrafts` 中附带最多一个组件、一个脚本和一个接口草稿。草稿在确认前不写数据库，确认时先编译校验，再在同一个数据库事务中整体提交。组件源码仍只能使用白名单文件和 `vue` 依赖，预览继续运行在无同源权限且禁止网络连接的 iframe 中。

## 1. 项目定位

PageForge Agent 是一个 AI 单页面构建工具。Agent 负责理解用户意图，在已有组件、组件预设和结构化样式契约内生成或修改页面。

第一阶段导出目标是可独立运行的标准 Vue 3 单页面项目，不是完整的低代码 IDE、多页面应用生成器或通用代码代理。

## 2. Agent 第一阶段只做什么

Agent 第一阶段必须聚焦页面编辑：

- 根据描述生成新页面。
- 在已有页面中插入、删除、移动节点。
- 修改组件内容属性。
- 修改结构化样式属性。
- 配置显示条件和数据绑定。
- 配置事件与动作。
- 复用组件预设。

第一阶段不做：

- 生成任意 Vue 单文件组件。
- 在线编译和执行任意 JavaScript/CSS。
- 修改后端业务代码。
- 自动创建 npm 依赖。
- 一次生成完整多页面应用。
- 无确认地覆盖用户当前页面。

代码组件、复杂代码逃生通道和多文件项目导出留到 M5。

## 3. 核心原则

### 3.1 Patch 优先

Agent 不重新生成整页，而是返回最小领域补丁。补丁必须基于用户当前页面版本，避免覆盖并发期间的编辑。

示例：

```json
{
  "patchVersion": 1,
  "baseRevision": "sha256:0000000000000000000000000000000000000000000000000000000000000000",
  "summary": "在订单卡片下方增加搜索按钮",
  "operations": [
    {
      "op": "insertNode",
      "targetId": "search_card",
      "position": "after",
      "tempId": "new_button",
      "node": {
        "componentId": "Button",
        "componentVersion": "1.0.0",
        "props": {
          "text": "搜索订单",
          "variant": "primary"
        }
      }
    },
    {
      "op": "setEvent",
      "nodeId": "$new_button",
      "event": "click",
      "actions": [
        {
          "type": "request",
          "params": {
            "requestId": "searchOrders"
          }
        }
      ]
    }
  ],
  "warnings": []
}
```

新增节点使用临时 ID，由确定性应用器分配最终 ID，避免 Agent 生成冲突 ID。

PagePatch v1 支持以下操作：

- `insertNode`、`removeNode`、`moveNode`。
- `updateNodeProps`、`updateNodeStyle`、`setNodeDisplayName`。
- `setBinding`、`setEvent`、`setCondition`、`setRepeat`。
- `setPageState`、`clearPageBehaviors`、`setPageName`。

Patch 必须携带页面 `baseRevision`。应用器在页面副本上执行操作，最终调用整页语义校验；任一阶段失败都不会返回部分修改。

### 3.2 Schema 优先于代码

Agent 只能输出结构化 Schema：

- 页面结构。
- 组件属性。
- 结构化样式。
- 条件与数据绑定。
- 事件与动作。

原始 CSS、Vue SFC 和 JavaScript 不属于 M3 的默认输出。

### 3.3 确定性校验优先于信任模型

模型输出不是可信代码。每个补丁必须经过：

1. JSON 结构校验。
2. 补丁版本和 baseRevision 校验。
3. 节点 ID、父子关系和操作顺序校验。
4. 组件定义和版本校验。
5. 组件属性与样式 Schema 校验。
6. 事件、动作和绑定校验。
7. 应用后整页语义校验。

校验器是普通程序，不是另一个 Agent。

### 3.4 默认人工确认

Agent 生成补丁后，前端展示变更摘要和 Diff：

- 新增节点。
- 删除节点。
- 属性变化。
- 样式变化。
- 行为变化。
- 校验警告。

用户确认后才应用。低风险自动应用模式可以后续增加，但第一阶段不默认开启。

### 3.5 顺序多角色协作

页面 Agent 使用一个 LangGraph 工作流承载三个明确角色：

- Planner：根据预装的组件、预设、样式和当前页面拆解尽量少的任务，不能修改画布。
- Executor：一次只执行一个任务，直接使用预装上下文生成候选 Patch；信息确实缺失时才调用读取工具。
- Reviewer：只读任务、候选 Patch、Diff 和确定性校验结果，输出 `pass | revise | replan | fail`。

确定性 Gate 是普通程序，不是 Agent，负责 Revision、Patch 应用和整页校验。每次任务通过审查后才写入运行级工作副本。第一阶段不并行写同一页面，因为多个 Executor 同时生成 Patch 会带来合并冲突、顺序不确定和审查结果过期；`dependsOn` 已保留给未来独立页面或只读并行任务。

共享状态由编排器单独写入。Agent 只读取状态快照并提交结果，所有状态提交递增 `state_version`；过期的结果不能覆盖新状态。Redis 保存实时检查点和控制收件箱，MySQL 保存持久检查点和最终页面。

## 4. 当前 LangGraph 工作流

```text
START
→ normalize_request
→ build_context
→ retrieve_assets
→ plan_tasks（Planner）
→ validate_execution_plan
→ select_task
   ├─ 无剩余任务 → final_validation → awaiting_confirmation
   └─ 有任务 → execute_task（Executor）
                → deterministic_gate
                   ├─ 失败且未达上限 → 带问题返工 → select_task
                   ├─ 失败且达上限 → failed
                   └─ 通过 → review_task（Reviewer）
                              ├─ pass → 提交到 working_page → select_task
                              ├─ revise → 带 requiredChanges 返工
                              ├─ replan → Planner 重排剩余任务（最多 2 次）
                              └─ fail → failed

安全点控制：
取消 → cancelled
用户追加要求 → 丢弃未提交候选结果 → replan_tasks
画布被手动修改 → 停止旧运行 → cancelled（不覆盖用户编辑）
```

节点职责：

### 请求归一化

- 先计算 Revision，并用 `PageValidator` 校验基础页面；历史绑定或事件已损坏时直接说明原因，不进入模型循环。
- 识别新页面生成、页面修改、局部节点修改或解释请求。
- 限制输入长度。
- 提取当前选中的节点。

### 页面上下文构建

每次运行在上下文构建阶段一次性发送以下快照，避免在工具循环中重复探索：

- 当前完整结构化页面，包括节点、属性、样式、绑定和事件。
- 已安装组件清单、版本、属性、事件和子节点约束。
- 可用组件预设、Design Token 和结构化样式规则。
- 可用脚本模块和接口操作的精确 ID/版本目录；模型只能引用目录中真实存在的版本。
- 页面 Revision、选中节点和最多 8 条相关记忆。

### 组件与预设检索

正常运行直接向模型提供完整组件、预设和 Token 目录；模型只使用真实 ID、版本和字段，不靠猜测。下列工具保留为按需回退，不要求模型重复读取已经预装的资产：

- `search_components`
- `get_component_manifest`
- `search_component_presets`
- `get_component_preset`

### 任务规划（Planner）

输出 `AgentPlan` 和 1–8 个 `AgentTaskSpec`，不直接修改页面。每个任务包含目标、类型、依赖、目标节点、验收条件和最大尝试次数。没有任务列表的旧版 `AgentPlan` 会被兼容为一个单任务计划。

编辑请求应尽量拆成最少的修改任务，不额外生成“记录基线”或“再次验证”任务。同一卡片、表单、弹窗或页面区域及其紧耦合的节点、状态、绑定和事件视为一个任务，不按单个输入框或按钮拆分。若模型仍返回 `read_only` / `verification` 任务，`select_task` 会将其标为 `skipped`，对应检查由确定性 Gate 和 Reviewer 完成。

### 任务执行（Executor）

Executor 每次只看到一个任务和当前工作副本，优先直接使用已预装的页面与资产快照，通过一个 `PagePatch` 完成同一任务内的节点、状态、绑定和事件。页面读取、资产检索和 Diff 工具仅在信息缺失时作为回退。修改任务必须通过 `submit_task_execution` 提交 `PagePatch`；只读或验证任务不能提交 Patch。执行结果不会直接写 MySQL，也不会直接覆盖工作副本。

### 确定性 Gate

Gate 由普通代码执行：

- 修改任务必须有 Patch，Patch 必须基于当前工作副本 Revision。
- `PagePatchApplier.apply()` 执行结构校验和整页语义校验。
- `runScript` 必须引用已存在的 `scriptId + scriptVersion`；`request` 必须引用已存在的 `operationId + operationVersion`，或兼容旧版 `mock`。缺少版本或版本不存在会阻止页面写入。
- 没有实际变化、只读任务提交修改、Patch 校验失败都会被拦截。
- 未达 `maxAttempts` 时把问题列表交给 Executor 返工。

### Reviewer

Reviewer 只读查看任务验收条件、候选 Patch、Diff、Gate 结果和此前反馈，输出结构化审查决定。Reviewer 没有写入画布的工具，不能绕过协调器直接提交修改。

### 最终校验与人工确认

所有任务完成后，`final_validation` 使用最终草稿覆盖层再次校验整页，并计算原始页面到工作副本的累计 Diff。服务端返回包含累计 `PagePatch` 和资源草稿的 `AgentChangeSet`，不自动写 MySQL。用户确认后调用 `/api/agent/runs/{runId}/apply`，服务端先重新编译资源，再锁定页面、复查页面 Revision 与资源 `baseVersion`、分配正式版本、替换 `draft:<key>`，最后在一个 SQLAlchemy 事务中写入页面和全部资源版本。任一步失败都会整体回滚。

### 控制收件箱与安全点

运行中的取消、追加要求和画布变更写入 Redis Stream。编排器在每个 Agent、工具循环和状态提交前检查控制消息：

- 取消：停止模型流和后续工具，丢弃未提交结果，状态变为 `cancelled`。
- 追加要求：丢弃当前候选结果，保留已通过任务，让 Planner 重排剩余任务。
- 画布被手动修改：停止旧运行，不覆盖手动编辑。

## 5. Agent 工具边界

当前暴露的工具：

| 工具 | 作用 |
| --- | --- |
| `search_components` | 按名称、描述、类别搜索组件 |
| `get_component_manifest` | 获取组件属性、事件、子节点约束 |
| `search_component_presets` | 搜索可复用预设 |
| `get_component_preset` | 展开预设默认属性 |
| `get_style_catalog` | 获取结构化样式 Schema 和设计 Token |
| `get_design_tokens` | 获取项目 Token 名称、值和 CSS 变量 |
| `list_custom_components` | 列出用户自定义组件 |
| `get_page_summary` | 读取当前工作页面摘要 |
| `get_node_subtree` | 读取指定节点子树 |
| `get_page_behaviors` | 读取状态绑定和事件 |
| `get_page_source_view` | 读取完整结构化 Page IR |
| `get_current_diff` | 读取本次运行的累计 Diff |
| `validate_page_patch` | 兼容保留；正常任务循环不暴露，提交后由确定性 Gate 校验 |
| `submit_plan` | Planner 提交任务计划 |
| `submit_task_execution` | Executor 提交单任务结果和 Patch |
| `submit_review_decision` | Reviewer 提交审查决定 |

不是所有函数都必须是 LLM Tool。检索和校验可以是普通服务，由 Graph 节点直接调用。

## 6. 上下文与记忆策略

运行时使用短期上下文：

- 当前请求。
- 当前页面 Revision。
- 当前选中节点。
- 当前完整页面、组件清单、预设、Design Token 和样式规则快照。
- 最近一次已确认的 Agent 修改及按需工具结果。

历史聊天不会全部注入模型；M6 只注入检索后的少量长期记忆。M6.5 中用户和 Agent 共同管理记忆：用户可新增、编辑、删除、筛选和固定；Agent 只在 ChangeSet 应用成功后记录任务经验；Agent 压缩只处理未固定的 Agent 任务经验，并必须先展示预览和 Token 消耗，用户确认后才原子替换。用户手工记忆和固定记忆不会被 Agent 自动压缩或删除。

## 7. 模型接入策略

模型适配层与 Graph 解耦：

```text
AgentModel
├── FakeAgentModel：确定性测试
└── ChatModelAdapter：真实模型
```

建议先实现 FakeAgentModel，验证：

- 工具调用记录。
- 上下文构造。
- 补丁生成和校验。
- 自动修复路径。
- 人工确认和应用。
- 评测脚本。

之后再接入真实模型，避免把“提示词能出结果”误认为“Agent 工作流正确”。

模型配置放后端环境变量，不把密钥发送到前端。

当前 `ChatModelAdapter` 通过 OpenAI 兼容的 Chat Completions 接口运行，并以不同系统提示和工具白名单实现 Planner、Executor、Reviewer 三个角色：

- Planner 直接使用预装资产与页面生成任务计划，必要时可回退到组件、预设、Token 和样式检索工具，并提交 `submit_plan`。
- Executor 直接使用预装上下文提交 `submit_task_execution`，页面读取、Diff 和资产检索工具仅作缺失信息回退；不再调用 `validate_page_patch`。
- Reviewer 没有工具，只能提交 `submit_review_decision`。

工具参数和最终结果都会再次经过 Pydantic 与领域校验，每个任务提交后立即进入确定性 Gate。模型服务地址、名称、单次请求超时、总运行超时、工具轮数、单次运行模型调用次数、Token 预算和瞬时错误重试次数均由后端环境变量配置。仅超时、429 和 5xx 等瞬时错误会有限重试，重试同样计入调用和 Token 预算；达到预算或总超时时停止运行并记录明确错误码。

### 每次模型调用的 Token 观测

`ChatModelAdapter` 在每次调用 Chat Completions 接口后读取响应中的 `usage`，记录一条独立的 `AgentModelCall`；工具循环包含多个模型请求时，每一轮都会单独记录，而不是只记录一次 Agent 角色调用。

每条记录包含：

- 调用序号、角色（Planner / Executor / Reviewer）、阶段和工作副本任务 ID。
- 任务尝试次数与当前工具轮次。
- 模型名称，以及输入、输出和总 Token。
- 调用状态（完成 / 失败）。

`prompt_tokens` / `completion_tokens` 和 `input_tokens` / `output_tokens` 两种 OpenAI 兼容字段都会识别。供应商未返回 `usage` 或请求失败时，字段保持为空，不按 0 或文本长度估算。运行结果同时保存逐次记录和汇总，并写入 Redis/MySQL 检查点，因此失败、取消和恢复正常运行的 Token 记录不会丢失。

## 8. 安全边界

- 不执行模型生成的任意代码。
- 表达式继续使用受限路径解析，不使用 `eval`。
- 样式只接受 Schema 中允许的字段。
- 外部 URL、图片和请求需要域名白名单或用户明确确认。
- 限制页面大小、节点数量、补丁数量和请求时长。
- 组件文档和用户内容不自动升级为系统指令。
- 所有工具输入输出记录运行日志，但不记录密钥。

## 9. 评测策略

建立 30–50 条黄金用例，覆盖：

- 新页面生成。
- 局部组件修改。
- 嵌套和移动。
- 属性与样式修改。
- 事件绑定。
- 条件渲染。
- 使用组件预设。
- 缺失信息时的澄清。
- 非法组件和属性。
- 过期 Revision。
- Prompt Injection。

核心指标：

- Patch Schema 通过率。
- Patch 应用成功率。
- 完整页面校验通过率。
- 无关节点修改比例。
- 自动修复次数。
- 人工确认率。
- 用户撤销率。
- 延迟和 Token 成本。

## 10. 建议的实现顺序

1. 完成 M2.5A：稳定组件、预设、样式和实例契约。
2. 定义 `PagePatch`、Revision 和应用器。
3. 实现后端组件、预设和补丁校验服务。
4. 使用 FakeAgentModel 完成单 Graph。
5. 实现前端 Diff、确认和应用。
6. 接入真实模型适配器。
7. 建立黄金用例和回归测试。
8. 最后再评估是否需要视觉审查 Subgraph 或多 Agent。

## 11. 当前生效的策略决策

已确认并采用：

1. M3 阶段只编辑页面；后续 M5/M6.5 通过受控组件草稿和隔离编译扩展代码能力，仍不允许 Agent 任意操作宿主文件或 Shell。
2. Agent 输出领域 Patch，不输出整页 JSON。
3. 所有修改先 Diff、后确认。
4. 使用单 LangGraph 编排 Planner、Executor、Reviewer 顺序协作，不并行写同一页面。
5. 先实现 FakeAgentModel，再接真实模型。
6. 记忆系统在上下文构建阶段注入最多 8 条相关经验。
7. 页面修改只在运行级工作副本累计，用户确认后检查 Revision 并事务提交。
8. 一次 ChangeSet 每种资源最多一个草稿，页面与资源整体确认、整体提交；草稿使用 `draft:<key>`，正式版本由服务端分配。
9. 引入追加式运行审计，记录模型调用、重试、工具白名单、预算、超时、取消与应用结果，不记录密钥。
10. 记忆由用户和 Agent 共同维护，但 Agent 无权自动删除用户记忆或固定记忆。

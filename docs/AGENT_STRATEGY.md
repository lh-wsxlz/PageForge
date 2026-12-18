# PageForge Agent 策略草案

状态：核心策略已确认并落地。M3 页面 Agent、M4 持久化与运行状态、M5 受控组件/CodePatch/导出、M6 记忆与评测已经实现。页面 Agent 已升级为 Planner、Executor、Reviewer 的顺序多角色工作流；M6.5 通过统一 ChangeSet 将页面、组件、脚本和接口草稿作为一次确认与事务应用，并补充运行超时、重试、审计和 Agent 记忆运营界面；M6.6 增加用户反馈驱动的偏好学习、单次任务澄清和导出前固定模板构建验证；M6.7 增加成功任务自动沉淀的可复用模块、轻量资产索引、按需详情读取与确定性 `insertModule`。并行写页面和基于截图的视觉评审仍保留为可选实验。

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
- 已安装组件的轻量索引，包括 ID、版本、名称、描述、属性名、事件名和子节点约束；完整 Manifest 按需读取。
- 组件预设摘要、可复用页面模块摘要、Design Token 和结构化样式规则。
- 可用脚本模块和接口操作的精确 ID/版本目录；模型只能引用目录中真实存在的版本。
- 页面 Revision、选中节点、最多 6 条活跃用户偏好及其余相关记忆，总计最多 8 条。偏好不依赖关键词命中，避免“圆角过多、颜色太杂”在后续“生成登录页”请求中漏检。

### 组件与预设检索

正常运行只向模型提供轻量资产索引，避免组件增多后每次调用都重复携带全部 Manifest 和源码。Planner 从索引选择候选，Executor 在真正使用前读取精确契约：

- `search_components`
- `get_component_manifest`
- `search_component_presets`
- `get_component_preset`
- `search_reusable_modules`
- `get_reusable_module`

成功应用 Agent 修改后，系统从本次新增子树自动提取最多两个模块候选。候选只有在用户保存后才进入正式资源表；保存模块保留本地节点 ID 映射、结构、样式、绑定和事件。后续任务使用 `insertModule` 精确引用 `moduleId/moduleVersion`，由确定性 Patch 应用器重新生成节点 ID 并重映射行为引用，避免 Agent 重新编写同类页面结构。

### 任务规划（Planner）

输出 `AgentPlan` 和 1–8 个 `AgentTaskSpec`，不直接修改页面。每个任务包含目标、类型、依赖、目标节点、验收条件和最大尝试次数。没有任务列表的旧版 `AgentPlan` 会被兼容为一个单任务计划。

当 `allowClarification=true` 且关键缺失信息会实质改变页面结果时，Planner 可以返回一个问题、最多 5 条默认假设和空任务列表，Graph 以 `needs_clarification` 结束本次调用。用户补充后，前端把原始需求、问题和回答组合为新的明确请求，并设置 `allowClarification=false`；服务端即使收到澄清字段也会忽略，保证每次任务最多追问一次。

编辑请求应尽量拆成最少的修改任务，不额外生成“记录基线”或“再次验证”任务。同一卡片、表单、弹窗或页面区域及其紧耦合的节点、状态、绑定和事件视为一个任务，不按单个输入框或按钮拆分。若模型仍返回 `read_only` / `verification` 任务，`select_task` 会将其标为 `skipped`，对应检查由确定性 Gate 和 Reviewer 完成。

`artifactKinds` 表示本任务必须新建或更新的资源，不表示任务可以使用哪些资源。若组件目录中已有满足需求的 `custom.*@version`，Planner 应直接复用精确版本并使用 `artifactKinds=["page"]`；只有不存在合适组件或用户要求修改组件时才声明 `component`。这样既避免无意义重写，也避免确定性 Gate 把合理的已发布组件复用误判成缺少草稿。

### 任务执行（Executor）

Executor 每次只看到一个任务和当前工作副本，通过一个 `PagePatch` 完成同一任务内的节点、状态、绑定和事件。需要完整组件契约、预设或可复用模块时按需调用工具，不把整个资源库塞入每次提示。修改任务必须通过 `submit_task_execution` 提交 `PagePatch`；只读或验证任务不能提交 Patch。执行结果不会直接写 MySQL，也不会直接覆盖工作副本。

### 确定性 Gate

Gate 由普通代码执行：

- 修改任务必须有 Patch，Patch 必须基于当前工作副本 Revision。
- `PagePatchApplier.apply()` 执行结构校验和整页语义校验。
- `runScript` 必须引用已存在的 `scriptId + scriptVersion`；`request` 必须引用已存在的 `operationId + operationVersion`，或兼容旧版 `mock`。缺少版本或版本不存在会阻止页面写入。
- 没有实际变化、只读任务提交修改、Patch 校验失败都会被拦截。
- 未达 `maxAttempts` 时把问题列表交给 Executor 返工。

### Reviewer

Reviewer 只读查看任务验收条件、候选 Patch、Diff、Gate 结果和此前反馈，输出结构化审查决定。Reviewer 没有写入画布的工具，不能绕过协调器直接提交修改。

Reviewer 的输入不携带资源草稿的完整源码，以控制上下文成本；Gate 已经完成源码白名单、编译和草稿引用校验。Reviewer 会收到草稿文件数、路径长度、入口文件和 `gateVerified` 等元数据，因此不能仅因上下文中没有源码而判定实现缺失。`draft:<key>` 是确认前合法引用，服务端会在事务应用时分配并解析正式版本；只有当任务明确要求复用未修改的发布版本、Executor 却无故改写组件时，才应据此判定版本策略错误。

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
| `get_custom_component_source` | 按精确版本读取自定义组件文件；Executor 更新已有组件前必须调用 |
| `search_reusable_modules` | 搜索自动沉淀的页面模块摘要 |
| `get_reusable_module` | 按精确版本读取可复用模块的结构和行为 |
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
- 当前完整页面、轻量资产索引、可复用模块摘要、Design Token 和样式规则。
- 最近一次已确认的 Agent 修改及按需工具结果。

历史聊天不会全部注入模型；M6 只注入检索后的少量长期记忆。M6.5 中用户和 Agent 共同管理记忆：用户可新增、编辑、删除、筛选和固定；Agent 只在 ChangeSet 应用成功后记录任务经验；Agent 压缩只处理未固定的 Agent 任务经验，并必须先展示预览和 Token 消耗，用户确认后才原子替换。用户手工记忆和固定记忆不会被 Agent 自动压缩或删除。

用户指令与 Agent 结果摘要会持久化为对话记录，支持在界面中查看、切换和删除；当前页面仍然是连续编辑的状态事实源。对话记录不会整段自动注入模型，避免历史消息重复占用上下文。需要影响后续任务的经验只通过受控项目记忆进入模型。

M6.6 增加反馈偏好闭环：只有已应用的运行可以提交纠偏反馈；用户手动确认“记住”后，标签和反馈内容直接保存为 `source=feedback`、`kind=preference` 的高优先级记忆，不调用模型改写，避免 Token 消耗与语义漂移。后续上下文构建优先加载最多 6 条活跃偏好，Executor 按偏好执行，Reviewer 将明确违反偏好的结果退回。当前用户明确指令仅对本次任务覆盖偏好，不静默删除长期记忆；长期偏好继续由用户和 Agent 在记忆管理界面共同维护。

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

- Planner 使用轻量资产索引和页面生成任务计划，并可按需检索组件、预设和可复用模块，再提交 `submit_plan`。
- Executor 按需读取完整 Manifest、Preset 或模块结构，提交 `submit_task_execution`；不再调用 `validate_page_patch`。
- Reviewer 没有工具，只能提交 `submit_review_decision`。

工具参数和最终结果都会再次经过 Pydantic 与领域校验，每个任务提交后立即进入确定性 Gate。模型服务地址、名称、单次请求超时、总运行超时、工具轮数、单次运行模型调用次数、Token 预算和瞬时错误重试次数均由后端环境变量配置。仅超时、429 和 5xx 等瞬时错误会有限重试，重试同样计入调用和 Token 预算；达到预算或总超时时停止运行并记录明确错误码。

结构化提交未通过 Schema 校验时，修复轮次只保留精简的字段路径、错误类型和提示，不重复发送无效的大段组件源码或 Patch。这可以避免一次错误提交在后续每轮请求中持续放大输入 Token。对于游戏、Canvas、图表和持续动画等普通低代码组件无法可靠表达的交互，若已有合适的已发布组件，Planner 应复用精确版本；只有需要新建或更新时才声明 `component` 资源草稿，由 Executor 在一个自包含 Vue 组件内完成渲染、输入、循环和清理，而不是用表格或静态节点模拟。

### 每次模型调用的 Token 观测

`HttpChatCompletionClient` 使用 OpenAI 兼容的 `stream: true` 请求并逐块解析 SSE。文本、`reasoning_content` 与 `tool_calls[].function.arguments` 都按增量拼接；读超时作用于相邻数据块之间的等待时间，因此长 Vue 文件或长 Tool Call JSON 只要持续输出，就不会因总生成时长超过 90 秒而失败。优先请求 `stream_options.include_usage`，供应商不接受该字段时自动降级为普通流式请求；若网关忽略 stream 参数并直接返回 JSON，也保持兼容。

更新已有自定义组件时，Executor 先调用 `get_custom_component_source(componentId, version)` 获取完整源码，再优先提交基于 `baseVersion` 的局部 `edits: [{find, replace, replaceAll}]`，不需要回传 `content`。后端从精确旧版本读取原文件，依次应用替换并验证每个 `find` 存在且唯一；编译、安全扫描、版本冲突检查和事务应用仍作用于还原后的完整文件。该机制避免仅凭 Manifest 盲写组件，也避免整份 Vue 文件作为嵌套 JSON 字符串触发单次输出长度上限。

若供应商返回 `finish_reason=length` 或 `max_tokens`，客户端将其记录为 `model_output_truncated` 并立即终止，而不是继续解析截断的 Tool Call JSON。流式参数只按 OpenAI 标准增量直接拼接，不再根据字符串末尾做启发式去重。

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
11. 已应用任务允许用户提交反馈并显式保存为偏好；活跃偏好稳定注入上下文，并由 Reviewer 检查。
12. 澄清由 Planner 发起、用户回答、服务端强制最多一次；后续运行不允许继续追问。
13. 导出在下载已验证工程前执行结构校验和固定 Vue 模板构建，不运行任意安装脚本。

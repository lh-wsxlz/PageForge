# PageForge Agent 策略草案

状态：核心策略已确认并落地。M3 页面 Agent、M4 持久化与运行状态、M5 受控组件/CodePatch/导出、M6 记忆与评测已经实现；M7 多 Agent 视觉评审保留为可选实验，当前没有可度量的独立子问题支持引入多 Agent。

M5 没有突破 M3 的安全边界：页面 Agent 仍只输出 `PagePatch`；源码只能通过独立 `CodePatch` 进入白名单文件与隔离目录，导入只允许 `vue` 和同一补丁内的相对文件，保存前必须通过 Vue 类型检查与 Vite 构建，预览运行在无同源权限且禁止网络连接的 iframe 中。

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

### 3.5 单 Graph 优先

M3 使用一个 LangGraph 工作流和多个专用节点，不使用多 Agent 协作。

多 Agent 会提高成本、延迟和状态一致性难度。只有当自定义组件生成或视觉审查被证明是独立、可度量的子问题时，才引入 Subgraph 或多 Agent。

## 4. 建议的 LangGraph 工作流

```text
请求归一化
  ↓
页面上下文构建
  ↓
组件与预设检索
  ↓
任务规划
  ↓
补丁生成
  ↓
确定性校验
  ├── 通过 → 生成 Diff → 等待用户确认
  └── 失败 → 自动修复（最多 2 次）→ 再校验
```

节点职责：

### 请求归一化

- 识别新页面生成、页面修改、局部节点修改或解释请求。
- 限制输入长度。
- 提取当前选中的节点。

### 页面上下文构建

避免把完整项目无限塞入上下文，建议发送：

- 当前页面树摘要：节点 ID、组件、父子关系。
- 选中节点的完整子树。
- 相关节点的完整属性和样式。
- 与任务有关的绑定和事件。
- 页面 Revision。

### 组件与预设检索

由工具按关键词检索，不让模型直接假设组件名称。

- `search_components`
- `get_component_manifest`
- `search_component_presets`
- `get_component_preset`

### 任务规划

输出高层计划，不直接修改页面：

- 需要哪些组件。
- 是新增、删除还是修改。
- 是否需要新增状态。
- 是否需要事件或数据绑定。
- 是否存在信息缺失。

### 补丁生成

输出结构化 `PagePatch`。补丁必须引用真实组件 ID、版本和合法属性。

### 确定性校验

不调用 LLM。使用 Pydantic、JSON Schema 和领域校验器完成。

### 自动修复

只把校验错误和原始请求重新交给模型，最多修复 2 次。连续失败则中止并说明原因。

### 人工确认

使用 LangGraph `interrupt` 或等价机制暂停。前端确认后继续应用。

## 5. Agent 工具边界

第一版建议暴露以下工具：

| 工具 | 作用 |
| --- | --- |
| `search_components` | 按名称、描述、类别搜索组件 |
| `get_component_manifest` | 获取组件属性、事件、子节点约束 |
| `search_component_presets` | 搜索可复用预设 |
| `get_component_preset` | 展开预设默认属性 |
| `validate_page_patch` | 校验补丁 |
| `submit_page_patch` | 提交补丁供人工确认 |

不是所有函数都必须是 LLM Tool。检索和校验可以是普通服务，由 Graph 节点直接调用。

## 6. 上下文与记忆策略

M3 使用短期上下文：

- 当前请求。
- 当前页面 Revision。
- 当前选中节点。
- 最近一次已确认的 Agent 修改。
- 工具检索结果。

长期记忆推迟到 M6。M3 不把历史聊天全部注入模型。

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

当前 `ChatModelAdapter` 通过 OpenAI 兼容的 Chat Completions 接口运行，模型可调用组件、预设、样式和 Patch 校验工具。适配器只接受通过 `submit_plan` 或 `submit_page_patch` 工具提交的结构化结果；工具参数和最终结果都会再次经过 Pydantic 与领域校验。模型服务地址、名称、超时和工具轮数均由后端环境变量配置。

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

## 11. 需要确认的策略决策

建议默认值：

1. M3 只编辑页面，不生成代码组件。
2. Agent 输出领域 Patch，不输出整页 JSON。
3. 所有修改先 Diff、后确认。
4. 使用单 LangGraph，不采用多 Agent。
5. 先实现 FakeAgentModel，再接真实模型。
6. 记忆系统到 M6，不进入 M3 主流程。

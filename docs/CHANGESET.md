# 统一 Agent ChangeSet

## 目标

一次 Agent 任务不再只提交 `PagePatch`。页面和它依赖的新资源会组成一个
`AgentChangeSet`，用户整体确认，服务端整体应用。

首版支持：

- 一个或多个累计页面补丁 `PagePatch`。
- 最多一个自定义组件新版本。
- 最多一个脚本模块新版本。
- 最多一个接口操作新版本。
- 事件和动作链属于 `PagePatch`，不额外创建资源类型。

首版不通过 ChangeSet 生成组件预设，也不删除组件、脚本或接口。

## 草稿引用

Agent 生成的组件、脚本和接口在运行期间只存在于 Graph 状态和检查点中，
不会提前写入 MySQL。

资源草稿使用唯一的 `key`，页面通过保留前缀引用：

- 组件：`componentVersion: "draft:<key>"`
- 脚本：`scriptVersion: "draft:<key>"`
- 接口：`operationVersion: "draft:<key>"`

示例：

```json
{
  "resources": [
    {
      "key": "login_card",
      "kind": "component",
      "id": "custom.login-card",
      "mode": "create",
      "baseVersion": null
    },
    {
      "key": "validate_login",
      "kind": "script",
      "id": "script.login-validate",
      "mode": "create",
      "baseVersion": null
    }
  ],
  "pageNodes": [
    {
      "componentId": "custom.login-card",
      "componentVersion": "draft:login_card"
    }
  ]
}
```

最终版本不由 Agent 猜测：

- 新建资源由服务端分配 `1.0.0`。
- 更新资源必须提供当前 `baseVersion`，服务端递增补丁版本。
- 旧页面继续固定引用原版本，不自动跟随更新。

每个草稿必须被最终页面实际引用。未被引用的草稿会被确定性校验拒绝。

## 工作流变化

仍然使用单一的 `Planner → Executor → 确定性 Gate → Reviewer` 流程，不增加
新的 Agent 角色。

- Planner 在任务中声明 `artifactKinds`：`page`、`component`、`script`、`api`。
- Executor 在同一个 `submit_task_execution` 中提交 `PagePatch` 和资源草稿。
- 确定性 Gate 编译草稿，并构建“正式资产 + 当前草稿”的只读覆盖层校验页面。
- Reviewer 查看页面 Diff、资源摘要和校验结果，不把完整源码重复塞入上下文。
- 通过的任务只写入运行级工作副本和检查点。

## 校验顺序

1. 校验 ChangeSet 结构、资源 key、资源类型和数量限制。
2. 组件在临时目录中执行 Vue 类型检查与 Vite 构建。
3. 脚本在隔离编译器中进行语法与安全规则校验。
4. 执行页面补丁，使用覆盖层校验组件、事件、脚本和接口的精确引用。
5. 校验每个新草稿都被候选页面引用。
6. Reviewer 只在确定性校验全部通过后审查任务目标。

覆盖层不修改全局资产仓库，因此并发运行不会互相污染。

## 确认与事务边界

用户确认应用时：

1. 在数据库事务外重新编译组件并校验脚本，避免长时间占用数据库连接。
2. 开启短 SQLAlchemy 事务并锁定页面记录。
3. 再次检查页面 Revision。
4. 再次检查资源的 `baseVersion`、归档状态和新建 ID 冲突。
5. 分配正式版本并替换 `draft:<key>`。
6. 使用最终版本目录再次校验整个页面。
7. 在同一事务中写入组件版本与文件、脚本、接口、页面版本和运行状态。
8. 任一步失败时全部回滚。

并发冲突统一返回 HTTP 409，不会产生部分应用。

## 审计和运行保障

`agent_audit_events` 是追加式 SQLAlchemy 记录，包含：

- 运行开始和结束。
- Graph 节点轨迹。
- 每次模型调用、重试、状态和 Token。
- 每次工具调用、角色白名单判定、参数大小和耗时。
- 预算、超时、取消、版本冲突和最终应用结果。

审计不记录 API Key、认证 Header 或原始秘密。

运行限制：

- 单次 HTTP 模型超时。
- 单次 Agent 运行总超时。
- 单次运行模型调用次数与 Token 预算。
- 只对超时、429 和 5xx 等瞬时错误做有限重试。
- 每次重试都计入调用次数与 Token 预算。
- 各 Agent 角色继续使用固定工具白名单，Reviewer 保持只读。

## 记忆与评测

记忆记录包含 `source` 和 `pinned`：

- 用户可手动新增、编辑、删除、筛选和固定记忆。
- Agent 只在 ChangeSet 已确认应用后记录任务经验。
- Agent 压缩只处理未固定的 Agent 任务经验。
- Agent 压缩先生成预览和 Token 用量，用户确认后才原子替换。
- 用户记忆和固定记忆不会被 Agent 自动删除或合并。
- 注入上下文仍最多 8 条，并限制每条内容长度。

“Agent 记忆与评测”界面展示运行统计、最近执行、审计事件、黄金用例和离线
回归结果。离线回归固定使用 `FakeAgentModel`，不调用真实模型。真实模型评测
继续通过命令行显式执行，避免界面误操作产生大量 Token 消耗。

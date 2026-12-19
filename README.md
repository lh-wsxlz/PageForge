# PageForge Agent

**帮助需要快速构建业务页面和复杂 Vue 交互的开发者，用自然语言生成经过规划、校验和人工确认的页面与组件代码。**

PageForge Agent 是一个面向 Vue 3 的受控 Coding Agent。它不只生成页面结构，还能创建和修改自定义 Vue 组件、脚本与接口草稿，并通过确定性校验、版本并发控制和 ChangeSet 事务保证结果可审查、可回滚。

![PageForge Agent 工作台](docs/screenshots/frontend-workbench.png)

## 技术栈

| 层级 | 技术 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite |
| 后端 | Python 3.11+、FastAPI、Pydantic、httpx、SSE |
| Agent | LangGraph、Planner → Executor → Reviewer 多角色工作流、OpenAI 兼容 Function Calling |
| 数据与状态 | SQLAlchemy、MySQL / SQLite、Redis / 内存运行存储 |
| 代码生成 | 自定义 Vue 组件、受控 CodePatch、局部源码编辑、Vite / vue-tsc 构建校验 |
| 存储与交付 | 页面版本、组件/脚本/接口版本、ChangeSet 事务、Vue 3 工程导出 |

## 核心流程

```text
自然语言需求
  → Planner 拆解任务
  → Executor 调用工具并生成 PagePatch / 资源草稿
  → 确定性 Gate 校验
  → Reviewer 审查任务完成度
  → 用户确认
  → 版本复查并在数据库事务中统一应用
```

详细设计见 [Agent 策略](docs/AGENT_STRATEGY.md)、[ChangeSet 设计](docs/CHANGESET.md) 和 [状态与数据流图](docs/diagrams/agent-state-and-data-flow.drawio)。

## 安装与运行

环境要求：Python 3.11+、Node.js 20+、npm；MySQL 和 Redis 可选，未配置时自动使用本地 SQLite 与进程内运行存储。

```bash
git clone https://github.com/lh-wsxlz/CodingAgent.git
cd CodingAgent
conda create -n pageforge python=3.12 -y
conda activate pageforge
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e ./backend
```

Windows PowerShell 创建配置文件：

```powershell
Copy-Item .env.example .env
```

macOS / Linux 使用：

```bash
cp .env.example .env
```

在根目录 `.env` 中配置 OpenAI 兼容模型：

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model-name
```

没有 API Key 时可设置 `AGENT_MODEL_PROVIDER=fake`，使用内置离线 Fake 模型体验固定示例。

启动后端（项目根目录）：

```bash
conda activate pageforge
python -m uvicorn app.main:app --reload --app-dir backend
```

另开一个终端启动前端（项目根目录）：

```bash
cd frontend
npm install
npm run dev
```

访问 <http://localhost:5173>，后端接口文档位于 <http://localhost:8000/docs>。

## 最小可用示例

1. 在左侧 Page Agent 输入：`用现有组件做一个登录页面，以蓝色和白色为主。`
2. 展开执行详情，查看 Planner 任务、工具调用、Token 用量和 Reviewer 结论。
3. 检查 Diff 中的新增节点、属性、样式和事件。
4. 点击“应用修改”，通过 Revision 与资源版本检查后统一写入页面。

对于实时动画、游戏或复杂交互，Agent 会创建自定义 Vue 组件草稿，并在沙箱构建通过后引用 `draft:<key>`，确认应用时再分配正式版本。

## 功能清单

| 能力 | 说明 |
| --- | --- |
| 多角色 Agent 工作流 | Planner 拆解任务，Executor 按任务调用工具，Reviewer 以只读方式审查结果；确定性 Gate 在写入前校验 Patch、页面语义和版本引用。 |
| 有界循环与恢复 | 支持任务依赖、有限返工、最多两次重规划、调用次数与 Token 预算、总超时和瞬时错误重试，失败时返回明确阻塞原因。 |
| 共享状态与控制 | 协调器单一写入版本化状态，Redis/MySQL 保存检查点；支持暂停/继续、追加需求和画布变更处理，避免旧结果覆盖用户编辑。 |
| 乐观并发控制 | 页面使用内容 Revision，组件、脚本和接口使用不可变版本与 `baseVersion`；应用时复查版本并在 MySQL 下结合行锁阻止并发覆盖。 |
| 上下文工程 | 默认只注入轻量资产索引、当前页面和偏好，完整 Manifest、组件源码与可复用模块按需读取，减少重复上下文与 Token 消耗。 |
| 受控代码生成 | 支持创建或局部修改 Vue 组件、脚本和接口草稿；代码经过安全扫描、类型检查和 Vite 构建，模型不能直接访问宿主文件系统或 Shell。 |
| ChangeSet 事务 | 页面 Patch 与组件、脚本、接口草稿聚合为一次确认；应用时重新校验并事务提交，任一步失败整体回滚。 |
| 记忆与反馈 | 用户和 Agent 共同管理项目记忆，支持任务检索、反馈偏好学习、压缩预览确认和 `updatedAt` 并发校验。 |
| 多会话与审计 | 对话记录独立管理，展示逐次模型调用的输入/输出/总 Token；追加式审计记录工具白名单、预算、超时、失败与应用结果。 |
| 预览与导出 | 支持可调整尺寸的设备预览、沙箱组件预览和 Vue 3 工程导出；导出前执行结构校验及固定模板构建验证。 |

典型登录页生成任务的项目运行记录：

| 阶段 | 模型调用 | Token | 结果 |
| --- | ---: | ---: | --- |
| 优化前 | 16 次 | 187,163 | 因页面引用校验失败，未形成可应用修改 |
| 优化后 | 4 次 | 27,773 | 生成完整页面并成功应用 |
| 变化 | 减少 75% | 减少约 85% | 减少无效循环与重复上下文注入 |

该数据来自同类登录页任务的前后端运行记录，是端到端优化样本，并非严格控制变量的单独消融实验。

## 项目结构

```text
CodingAgent/
├─ backend/
│  ├─ app/
│  │  ├─ agent/            # LangGraph、角色模型、工具、预算与审计
│  │  ├─ schemas/          # 页面、Patch、ChangeSet、记忆等契约
│  │  ├─ services/         # Patch 应用、语义校验、代码沙箱、资源编译
│  │  ├─ workspace_repository.py
│  │  ├─ memory_service.py
│  │  ├─ run_store.py      # Redis / 内存运行状态与控制收件箱
│  │  └─ main.py           # FastAPI 接口与 Agent 应用流程
│  └─ tests/
├─ contracts/              # 前后端共享组件与页面契约
├─ frontend/
│  ├─ src/                 # Vue 3 工作台、Agent 面板与行为运行时
│  ├─ public/
│  └─ scripts/
├─ docs/
│  ├─ screenshots/
│  ├─ diagrams/
│  ├─ AGENT_STRATEGY.md
│  ├─ CHANGESET.md
│  └─ ROADMAP.md
├─ .env.example
├─ requirements.txt
└─ README.md
```

## 配置说明

| 变量名 | 是否必填 | 说明 |
| --- | --- | --- |
| `OPENAI_API_KEY` | 使用真实模型时必填 | OpenAI 兼容服务密钥，仅后端读取，不发送到浏览器。 |
| `OPENAI_BASE_URL` | 否 | Chat Completions 接口地址，默认 `https://api.openai.com/v1`。 |
| `OPENAI_MODEL` | 使用真实模型时必填 | 模型名称；未配置模型时默认启用 `FakeAgentModel`。 |
| `AGENT_MODEL_PROVIDER` | 否 | `openai-compatible` 或 `fake`；强制离线示例时设为 `fake`。 |
| `AGENT_MODEL_TIMEOUT_SECONDS` | 否 | 流式响应相邻数据块的最大等待时间，默认 `90` 秒。 |
| `AGENT_MODEL_MAX_TOOL_ROUNDS` | 否 | 单个角色工具循环上限，默认 `4`。 |
| `AGENT_MODEL_MAX_CONTEXT_CHARS` | 否 | 单次模型输入上下文长度保护，默认 `180000` 字符。 |
| `AGENT_MODEL_MAX_CALLS_PER_RUN` | 否 | 单次运行模型调用上限，默认 `24`；设为 `0` 关闭限制。 |
| `AGENT_MODEL_MAX_TOTAL_TOKENS_PER_RUN` | 否 | 单次运行 Token 预算，默认 `200000`；设为 `0` 关闭限制。 |
| `AGENT_MODEL_MAX_RETRIES` | 否 | 超时、429 和 5xx 等瞬时错误的有限重试次数，默认 `1`。 |
| `AGENT_MODEL_RETRY_BACKOFF_SECONDS` | 否 | 重试退避基数，默认 `0.5` 秒。 |
| `AGENT_RUN_TIMEOUT_SECONDS` | 否 | 单次运行总时限，默认 `600` 秒。 |
| `DATABASE_URL` | 否 | SQLAlchemy 数据库地址；未配置时使用 `data/pageforge.db` SQLite。 |
| `REDIS_URL` | 否 | Redis 地址；未配置时使用进程内运行存储。 |
| `CODE_SANDBOX_ROOT` | 否 | 自定义组件沙箱构建目录，默认 `frontend/.code-sandbox`。 |
| `VITE_API_BASE` | 否 | 前端 API 基地址；留空时使用 Vite `/api` 代理。 |
| `VITE_PAGE_API_BASE` | 否 | 页面动作 `request` 的默认基地址；留空时使用同源 `/api`。 |

MySQL 与 Redis 示例：

```dotenv
DATABASE_URL=mysql+pymysql://pageforge:password@127.0.0.1:3306/pageforge?charset=utf8mb4
REDIS_URL=redis://127.0.0.1:6379/0
```

## 路线图

- [x] Planner → Executor → Reviewer 多角色工作流与确定性 Gate
- [x] 版本化状态、Redis/MySQL 检查点、暂停恢复与控制收件箱
- [x] 页面、组件、脚本和接口统一 ChangeSet 事务
- [x] 用户反馈偏好、项目记忆压缩与运行审计
- [x] 受控自定义组件生成、代码沙箱与导出构建验证
- [ ] 独立组件的受控并行生成与协调器合并
- [ ] 基于 Embedding 的项目记忆召回与效果对比
- [ ] 可选的只读 MCP 工具适配

## License

[MIT](LICENSE)

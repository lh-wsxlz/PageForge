# PageForge Agent

PageForge Agent 是一个面向 Vue 3 的 AI 原生页面生成工作台。Agent 通过修改结构化页面模型生成页面，用户可以通过页面预览、组件树和检查器审查并局部调整同一份模型。

## 当前进度

M0–M6.6 已经完成，并已加入 Planner、Executor、Reviewer 三个 Agent 角色的顺序协作。三个角色共享由编排器维护的版本化会话状态；页面写入仍保持单写入者，不并行修改同一页面。当前版本已经形成从页面编辑、Agent 生成、持久化、代码导出、自定义组件到反馈偏好、审计和评测的完整闭环：

- Vue 3 组件注册表与递归页面渲染器。
- 组件定义、组件预设与页面实例分离，使用稳定 ID 和版本引用。
- 预设直接收在各组件下方，点击组件即可展开；可从当前实例或节点右键菜单创建，默认预设不可删除但可修改和恢复。
- 结构化样式 Schema，覆盖布局方式、排列方向、主/交叉轴对齐、换行、网格列、内边距、背景、边框、阴影、排版、尺寸、透明度和动画。
- 右侧组件树与常用样式检查器，尺寸通过结构化字段配置。
- Schema v1 本地页面自动迁移到 v2。
- `PagePatch` v1、页面 Revision、确定性应用器和结构化 Diff。
- Agent 可以删除现有节点或使用 `clearPageContent` 清空整页后重做；整页清空、大范围删除节点、重置页面状态或移除大量绑定/事件会被确定性判定为高风险操作，应用时必须二次确认，后端也会拒绝未经确认的高风险请求。
- 统一 `AgentChangeSet`：累计页面补丁与最多一个组件、一个脚本和一个接口草稿一起校验、确认和事务应用；草稿使用 `draft:<key>`，正式版本由服务端分配。
- LangGraph 多角色工作流：Planner 拆解任务，Executor 逐项调用工具和提交 Patch，Reviewer 审查结果，确定性 Gate 校验结构与 Patch。
- `AgentModel` 接口、确定性 `FakeAgentModel` 与真实模型适配器；每个任务支持带问题返工和最多两次重规划。
- 版本化会话状态、Redis 实时检查点、MySQL 持久化检查点、控制收件箱和取消检查。
- OpenAI 兼容模型的流式 Function Calling 循环；持续接收 SSE 增量并拼接文本、推理内容和 Tool Call 参数，长组件代码生成不再受“完整响应必须在一个读超时内返回”的限制。模型默认只接收组件、预设和可复用模块的轻量摘要，需要时再读取完整 Manifest、Preset、组件源码或模块结构，Patch 统一交给确定性 Gate 校验。
- 单次运行总超时、瞬时模型错误有限重试、调用次数与 Token 预算、固定角色工具白名单和追加式运行审计；审计不记录密钥或认证 Header。
- 画布内 Agent 指令台、结构化 Diff、Graph 轨迹和人工确认应用。
- Agent 对话记录：每次输入都会创建或追加到持久化会话，支持查看历史消息、切换对话、删除对话和回看执行详情；会话记录保存在 MySQL，聊天历史不会整段重复注入模型以控制 Token。
- Agent ChangeSet 成功应用后会重新加载新提交的自定义组件、脚本和接口目录，再渲染新页面；刷新页面时以服务端页面为准，本地旧副本保留为快照，不能反向覆盖已提交的 Agent 结果。
- Agent 指令台会同时展示 ChangeSet 资源草稿、计划版本和校验问题。
- Agent 执行过程的 SSE 实时推送，生成期间可查看每个 Graph 节点进度、任务尝试和 Reviewer 结论。
- 用户可在运行中取消、追加要求，手动编辑画布会在下一个安全点停止旧运行，避免覆盖编辑。
- SQLAlchemy 数据模型与仓储，支持页面版本、回滚、组件版本、预设、Design Token、运行记录和记忆。
- Redis 运行状态接口，支持运行查询、事件回放、实时检查点、控制消息、幂等、取消和中断恢复；未配置 Redis 时使用内存实现。
- 样式变量（Design Token）管理面板，颜色与边框样式可通过 `var(--pf-...)` 引用全局变量；它与模型计费的 Token 数量无关。
- 自定义组件工坊：Agent 生成或手动编辑受控 `CodePatch`，经过安全扫描、Vue 类型检查和 Vite 构建后保存版本。
- 主页面画布支持直接渲染已发布自定义组件：按“组件 ID + 精确版本”懒编译并缓存隔离预览，通过 iframe 沙箱挂载，动态绑定属性经受限 `postMessage` 同步；导出的 Vue 工程仍直接引用组件源码模块。
- 版本化脚本模块与接口操作：模块版本不可修改，页面事件固定引用“ID + 精确版本”，旧页面不会跟随最新实现漂移。
- 脚本在后端编译、浏览器隔离 iframe 中执行；接口由统一运行时处理路径参数、查询参数、超时、取消、Cookie/Bearer 认证和错误状态。
- 隔离 iframe 预览，使用无同源权限和 CSP `connect-src 'none'` 阻止访问宿主数据与外部网络。
- 确定性 Vue 3 工程导出，包含页面 Schema、运行时、组件、样式变量、精确版本的脚本、接口和自定义组件源码；导出前执行关键文件、JSON、本地导入检查，并在隔离临时目录中运行固定模板的 `vue-tsc` 和 Vite 构建。
- 用户与 Agent 共同管理的项目记忆：来源、固定、增删改查、检索、过期清理、Agent 压缩预览和确认合并；用户记忆与固定记忆不会被 Agent 自动删除。
- 用户可在已应用结果上提交带标签的纠偏反馈并保存为高优先级偏好；偏好不依赖关键词命中，会稳定进入 Planner、Executor 和 Reviewer 上下文，并在当前指令明确覆盖时仅对当次任务例外。
- 需求存在关键歧义时，Planner 可以返回一次结构化澄清问题与默认假设；用户补充后新运行禁用再次澄清，避免连续追问。
- “Agent 记忆与评测”界面展示运行统计、最近执行、模型与工具审计、黄金用例和离线回归结果；离线回归使用 Fake 模型，不消耗真实 AI Token。
- Agent 成功应用多节点修改后会自动发现可复用模块候选，用户可一键保存；后续任务按精确版本检索和插入，降低重复生成与上下文占用。
- 根据组件 Manifest 自动生成属性编辑控件。
- 通过右键菜单复制、上移、下移或删除节点。
- “更多 → 清空页面”可移除全部组件、页面状态、绑定和事件；清空前会显示数量确认，并写入撤销栈和页面快照。
- 撤销、重做、浏览器自动保存和页面快照。
- 页面状态、组件属性绑定、条件渲染、循环数据和过渡预设。
- 前后端共享事件与动作契约；右侧可视化编辑器支持状态、接口、脚本、提示、弹窗、顺序动作和条件分支。
- 事件键、表达式、结果传递、嵌套限制和认证边界见 `docs/BEHAVIOR_MODEL.md`。
- `setState`、`request`、`runScript`、`navigate`、`showToast`、`openModal`、`sequence` 和 `condition` 动作。
- 模拟请求、Toast、弹窗和实时执行日志。
- FastAPI 组件查询、示例页面与页面语义校验接口。

未配置模型名时默认使用 `FakeAgentModel`，确定性地支持“页面改名”“新增按钮”和“登录页演示”三种请求，适合无密钥演示和回归测试。配置 `OPENAI_MODEL` 后，`/api/agent/generate` 会自动切换到真实模型；所有模型输出仍必须经过同一套 PagePatch、整页语义和 Revision 校验。

真实模型通过 OpenAI 兼容的 `/chat/completions` 接口接入，当前暴露以下工具：

- `search_components`：检索组件。
- `get_component_manifest`：读取组件属性、事件和版本。
- `search_component_presets`：检索组件预设。
- `get_component_preset`：展开预设属性和样式。
- `get_custom_component_source`：按精确版本读取自定义组件的全部 `.vue`、`.ts`、`.css` 源码，更新已有组件前必须先读取；随后优先用 `find / replace` 局部编辑，避免重复输出整份文件。
- `search_reusable_modules`：检索自动沉淀的页面模块摘要。
- `get_reusable_module`：按精确模块版本读取结构、绑定和事件。
- `get_style_catalog`：读取结构化样式 Schema、阴影和动画枚举。
- `get_design_tokens`：读取项目 Design Token 和 CSS 变量引用。
- `list_custom_components`：查看当前可用的自定义组件。
- `get_page_summary`：读取当前工作页面的版本、节点数量、状态键和组件使用情况。
- `get_node_subtree`：按深度读取当前工作页面中的节点子树。
- `get_page_behaviors`：读取页面数据绑定和事件动作。
- `get_page_source_view`：读取当前结构化 Page IR。
- `get_current_diff`：读取本次运行累计修改。

Planner 和 Executor 默认使用轻量资产索引与当前页面，完整 Manifest、Preset、组件源码和可复用模块按需读取。只有声明了 `component` 工件的任务才暴露 `get_custom_component_source`，页面级清理和布局修复不会无必要地把整份组件源码带入后续每轮上下文。`submit_task_execution` 使用精简但精确的工具 Schema，对操作类型、结构样式和资源草稿使用可判别联合约束，同时服务端仍用完整 Pydantic 契约校验。工具参数进入校验前会确定性解包常见的 `execution/pagePatch` 外壳，并用当前任务 ID 与 patch 摘要补齐顶层 `taskId`、`summary`；PagePatch 和资源草稿本身不会被放宽或自动修复。连续 3 次提交仍不符合契约时会提前终止，审计记录只保存脱敏后的错误路径与类型，不记录模型大段无效参数。`validate_page_patch` 只保留为兼容能力，不再暴露给正常任务循环，因为 Executor 提交后确定性 Gate 会立即执行同样的 Patch 和整页语义校验。`submit_task_execution` 还执行任务级协议校验：修改任务只写摘要而不提交 PagePatch、声明的组件/脚本/接口草稿缺失、提交未声明资源，或只读任务夹带写操作时，会在工具循环内立即丢弃并要求模型重新提交，不再等到 Gate 才失败。Reviewer 没有写入工具，只提交 `pass | revise | replan | fail` 决策。模型不能直接访问宿主文件系统、Shell、任意源码执行或密钥。源码组件只能通过受控 `CodePatch` 与隔离沙箱进入项目；已有组件支持基于 `baseVersion` 的局部文本替换，后端还原完整文件后再统一安全扫描与构建。模型如果返回 `finish_reason=length`，运行会明确失败为 `model_output_truncated`，不会把截断内容误报为普通 JSON 错误。

组件资产接口：

- `GET /api/components`：获取组件定义和预设文档。
- `GET /api/components/{componentId}`：获取单个组件定义。
- `GET /api/component-presets?q=搜索词`：按名称、描述、标签和适用场景检索预设。
- `GET /api/component-presets/{presetId}`：获取单个组件预设。
- `GET/PATCH/DELETE /api/reusable-modules...`：查看、启停、重命名和删除可复用页面模块。
- `POST /api/agent/runs/{runId}/reuse-candidates/{candidateId}/save`：将 Agent 完成结果中的模块候选保存为可复用模块。
- `POST /api/pages/revision`：计算页面 Revision。
- `POST /api/page-patches/apply`：在页面副本上校验并应用 Patch，返回新页面和 Diff。
- `POST /api/agent/generate`：运行多角色 LangGraph，返回待确认的任务计划、Patch 列表、Diff、任务进度、Reviewer 结论、执行轨迹和逐次模型调用的 Token 用量。
- `GET /api/agent/runs/{runId}/changeset`：补充 ChangeSet 资源的计划版本与冲突预览。
- `POST /api/agent/generate/stream`：使用 SSE 逐节点返回 Planner、Validator、Executor、Reviewer 和协调器轨迹，最后返回完整 Agent 结果。

页面应用、手动编辑和 Agent 应用都会写入 SQLAlchemy 仓储；每次 Revision 变化生成页面版本，用户可以在版本面板恢复云端历史或本地快照。

更多持久化与运行接口：

- `GET /api/workspace`：读取当前项目页面、版本、预设和 Design Token。
- `POST /api/pages/save`：保存页面，Revision 变化时生成版本。
- `GET /api/pages/{pageId}/versions`、`POST /api/pages/{pageId}/rollback`：查询与回滚页面版本。
- `POST /api/assets/presets/sync`、`POST /api/assets/tokens/sync`：同步浏览器资产到后端。
- `GET /api/agent/runs/{runId}`、`GET /api/agent/runs/{runId}/events`：查看运行和 SSE 事件。
- `GET /api/agent/runs/{runId}/checkpoint`：读取当前运行的最新版本化检查点。
- `GET/POST /api/agent/conversations`、`GET/PATCH/DELETE /api/agent/conversations/{conversationId}`：查询、新建、查看、重命名和删除持久化对话记录。
- `GET /api/agent/runs/{runId}/audit`：读取模型调用、工具白名单、预算、超时和应用审计。
- `POST /api/agent/runs/{runId}/cancel`、`POST /api/agent/runs/{runId}/resume`、`POST /api/agent/runs/{runId}/resume/stream`：取消运行，或从最新检查点恢复并流式推送后续节点。
- `POST /api/agent/runs/{runId}/instructions`：向运行中的控制收件箱追加要求，在当前任务的安全点触发重规划。
- `POST /api/agent/runs/{runId}/page-changed`：通知 Agent 画布已被手动修改，停止旧运行并丢弃未提交结果。
- `POST /api/agent/runs/{runId}/apply`：重新编译资源，复查页面 Revision 与资源 `baseVersion`，在一个事务中应用页面和全部资源版本；高风险删除或清空必须携带 `{"confirmHighRisk":true}`。
- `POST /api/export/verify`：检查导出结构并在隔离目录运行固定 Vue 模板构建；`POST /api/export` 下载通过验证的工程 ZIP。
- `GET/POST/DELETE /api/custom-components...`：自定义组件版本、CodePatch 校验和删除。
- `GET/POST/DELETE /api/script-modules...`：脚本模块、不可变版本与引用保护归档。
- `GET/POST/DELETE /api/api-operations...`：接口操作、固定路径/认证模式和版本管理。
- `POST /api/agent/script/generate`、`POST /api/agent/api-operation/generate`：生成待人工确认的版本化草稿。
- `POST /api/agent/component/generate`：生成待确认的组件 CodePatch。
- `GET/POST/PATCH/DELETE /api/memory`：用户新增、编辑、固定、筛选和删除记忆。
- `POST /api/agent/feedback`：为已应用的 Agent 运行提交用户反馈，并可选写入来源为 `feedback` 的长期偏好。
- `POST /api/memory/compress/preview`、`POST /api/memory/compress/apply`：Agent 压缩预览、Token 用量和确认合并。
- `GET /api/agent/insights`、`GET/POST /api/agent/evaluations...`：运行指标、黄金用例和离线回归报告。

前端开发服务器会把 `/api` 代理到 `http://127.0.0.1:8000`。启动前后端后，可以直接在左侧固定的 Page Agent 中输入“在这里添加一个按钮”“把页面改名为订单中心”或“用现有组件做一个登录页面”，检查结果后应用修改。右键节点可选择“让 Agent 修改”；组件、预设、可复用模块和样式变量统一收在“更多 → 资源管理”中。

画布预览窗口支持桌面、笔记本、平板和手机预设，也可以拖动右边、下边、右下角或直接输入宽高调整尺寸。预览尺寸仅作为当前页面的本地视图偏好保存，不写入页面 Schema、不产生版本，也不触发后端自动保存。

## 项目结构

```text
contracts/          共享组件 Manifest 与示例页面
backend/            FastAPI 后端
frontend/           Vue 3 + TypeScript 前端与行为运行时
docs/               架构、路线图和界面截图
```

## 环境准备

后端使用 Miniconda 创建独立环境：

```powershell
conda create --name pageforge python=3.12 --yes
conda activate pageforge
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install --editable ".\backend"
```

## 启动后端

```powershell
conda activate pageforge
cd D:\.myapps\zcodecodebug\CodingAgent
uvicorn app.main:app --reload --app-dir backend
```

后端默认地址为 `http://localhost:8000`，接口文档位于 `http://localhost:8000/docs`。

如果启动时报 `ModuleNotFoundError: No module named 'langgraph'`，通常是终端或编辑器仍在使用 Miniconda 的 `base` 解释器。`langgraph` 安装在项目的 `pageforge` 环境中，可以执行下面的命令固定解释器，无需把项目依赖安装到 `base`：

```powershell
D:\miniconda\envs\pageforge\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

也可以在 VS Code 中重新选择 `Python: D:\miniconda\envs\pageforge\python.exe`。项目本地的 `.vscode/settings.json` 已将该解释器设为默认值；已经打开的旧终端仍需重新打开。

### 接入真实模型

任意兼容 OpenAI Chat Completions 与 Function Calling 的服务均可接入。后端启动时会读取项目根目录的 `.env`，系统环境变量优先于 `.env`。密钥只在后端进程中读取，不会发送到浏览器。`.env` 示例：

```dotenv
OPENAI_API_KEY=replace-with-your-key
OPENAI_BASE_URL=https://ws-13a0yao6265rtqe9.cn-beijing.maas.aliyuncs.com/compatible-mode/v1
OPENAI_MODEL=deepseek-v4.1-flash
```

也可以使用 `AGENT_MODEL_API_KEY`、`AGENT_MODEL_BASE_URL`、`AGENT_MODEL_NAME` 覆盖对应配置。修改配置后需要重启后端。`GET /api/health` 会返回当前模型名称；需要强制离线演示时设置 `AGENT_MODEL_PROVIDER=fake`。

为避免复杂页面或校验返工无限消耗额度，真实模型默认限制单次 Agent 运行最多 24 次模型调用、200,000 Token（以服务端返回的 `usage` 为准），并设置 600 秒总运行超时和 1 次瞬时错误重试。可通过 `AGENT_MODEL_MAX_CALLS_PER_RUN`、`AGENT_MODEL_MAX_TOTAL_TOKENS_PER_RUN`、`AGENT_RUN_TIMEOUT_SECONDS`、`AGENT_MODEL_MAX_RETRIES` 和 `AGENT_MODEL_RETRY_BACKOFF_SECONDS` 调整；重试仍计入调用和 Token 预算。模型 HTTP 请求默认启用流式输出，`AGENT_MODEL_TIMEOUT_SECONDS=90` 表示连续 90 秒没有收到任何流式数据才判定超时，而不是限制完整生成总时长。当前页面、轻量资产索引和可复用模块摘要会预装到上下文，完整组件、预设、组件源码和模块结构只有需要时才读取，提交后的 Patch 仍统一由确定性 Gate 校验。

当运行因 Token 预算、总时限或用户停止而中断时，后端会把执行计划、当前任务、已完成步骤、工作副本和累计用量写入 MySQL/Redis 检查点。前端会提供“从检查点继续运行”，恢复时从失败节点接着执行，不重新规划已完成任务；每轮继续会获得一份新的预算，但 Token 统计继续累计。若画布在中断后被手动改动，系统会拒绝恢复旧检查点，避免覆盖用户编辑。

对于跳一跳这类实时游戏、Canvas 渲染、图表或复杂拖拽交互，Planner 会声明自定义组件草稿。执行阶段先由专用组件生成步骤基于现有源码生成自包含 Vue 组件草稿，再由页面 Executor 生成引用 `draft:<key>` 的 PagePatch，二者作为同一 ChangeSet 提交。这样可避免一次工具调用同时承担整份组件源码与页面 Patch 而触发输出截断或无意义阻塞。若结构化提交未通过 Schema 校验，下一轮只回传错误路径和原因，不重复携带大段无效组件源码，以减少修复轮次的 Token 膨胀。

### MySQL 与 Redis

数据库层统一使用 SQLAlchemy。开发环境未配置数据库时自动使用 `data/pageforge.db` 的 SQLite；MySQL 通过 `DATABASE_URL` 切换，不需要修改仓储代码：

```dotenv
DATABASE_URL=mysql+pymysql://pageforge:password@127.0.0.1:3306/pageforge?charset=utf8mb4
REDIS_URL=redis://127.0.0.1:6379/0
```

未配置 `REDIS_URL` 时，运行状态、取消、幂等和事件流使用进程内实现；多进程部署应配置真实 Redis。数据库表在应用启动时由 SQLAlchemy 元数据创建；已有数据库通过 `schema_migrations` 记录执行幂等结构迁移，因此新增字段不会要求删除现有数据。

切换真实 MySQL/Redis 后可运行存储往返检查，脚本会临时写入并清理验证数据：

```powershell
python backend\scripts\verify_storage.py
```

### 数据一致性规则

- 页面文档是布局、样式、绑定和事件动作的唯一事实源，脚本和接口定义不重复写入 `page.json`。
- 页面保存与 Agent 确认应用使用 Revision 校验；画布被手动修改后，旧 Patch 会因 Revision 过期而被拒绝。
- 页面加载成功时 SQLAlchemy 中的页面是事实源；浏览器副本只作为离线回退和历史快照保存。
- 脚本、接口和自定义组件都按精确版本被页面引用，新版本不会改变旧页面；删除只归档可恢复的版本记录。
- 预设和样式变量在成功连接后端后以后端数据为准，本地存储只作为离线回退。
- 数据库结构升级由启动时的幂等迁移完成，迁移版本写入 `schema_migrations`。

## 导出与组件工坊

工作台工具栏的“校验并导出”会先检查关键文件、JSON 和本地导入，再在独立临时目录执行固定模板的 `vue-tsc` 与 Vite 构建；通过后按钮变为“下载已验证 ZIP”。构建验证不执行 npm 安装，也不运行模型生成的任意安装脚本。

“组件工坊”支持：

- 输入描述，由 Agent 生成待确认的 `CodePatch`。
- 手动新增文件并直接编辑 `.vue`、`.ts`、`.css` 源码。
- 只允许 `vue` 与同一 Patch 内的相对导入，禁止网络、存储、Cookie、动态代码、Node API、Shell 和外部 URL。
- 保存前在独立目录执行 `vue-tsc` 与 Vite 构建。
- 通过无同源权限的隔离 iframe 预览编译结果。
- 管理组件版本、更新与删除；保存后的组件会进入页面组件库和 Agent 检索目录。
- 页面节点固定引用“组件 ID + 精确版本”。更新或删除组件只影响组件目录，不会让旧页面失效：删除采用版本归档，旧页面与历史版本仍可校验、回滚和导出，导出只收集当前页面实际引用的精确版本。

### 脚本与接口的一致性约束

工具栏“代码与接口”用于维护两类独立集成资源：

- 脚本模块 `script.*`：导出 `run(input)`，只做确定性计算和数据转换。源码由后端 TypeScript 编译，编辑器与导出工程使用同一份编译结果；执行时放入无同源权限的沙箱 iframe。
- 接口操作 `api.*`：保存方法、相对路径、超时、响应类型、固定公开请求头和认证方式。永久 Token 和密钥不能写入模块；Bearer Token 通过页面动作中的运行时表达式传入。

版本号由服务端递增。更新模块只会创建新版本，不会改动旧版本；页面事件中的 `scriptId + scriptVersion` 或 `operationId + operationVersion` 决定实际运行和导出的实现。只要当前页面或任一历史页面版本仍然引用某个模块，删除操作就会被拒绝；无引用删除采用归档，版本记录永久保留，避免并发保存产生悬空引用并保证页面回滚与导出始终可解析。

“Agent 生成草稿”只填充待确认内容，不会直接写数据库或覆盖模块。只有点击“校验并保存”后，服务端才会执行语法/领域校验、分配新版本并允许页面引用。

接口域名由 `frontend/.env` 中的 `VITE_PAGE_API_BASE` 提供；未设置时使用当前站点同源地址。导出工程也包含同名 `.env.example` 配置。

完整的一致性约束、Action 参数和并发规则见 `docs/INTEGRATION_MODULES.md`。

## 启动前端

```powershell
cd D:\.myapps\zcodecodebug\CodingAgent\frontend
npm install
npm run dev
```

前端默认地址为 `http://localhost:5173`。

## 页面编辑

- 主要通过 Page Agent 描述目标，由 Agent 生成页面修改并展示 Diff。
- 页面预览中的节点可以点击选中，用于检查模型和行为。
- 点击节点后，在右侧检查器中修改属性、样式和事件动作。
- 右键节点可以编辑、上移、下移、复制或删除。
- “更多 → 资源管理”用于审核自动沉淀的可复用模块，并维护组件、预设与设计 Token；组件工坊负责自定义组件源码和预览。
- `Ctrl+Z` 撤销，`Ctrl+Shift+Z` 或 `Ctrl+Y` 重做。
- 页面会在编辑后自动保存到浏览器 `localStorage`。
- 工具栏的“版本”面板可以查看并恢复最近 12 个页面快照。

## 运行页面

切换到工具栏的“运行”视图后：

- 输入客户名称并点击“查询订单”，示例页面会执行模拟请求。
- 表格数据通过 `$state.filteredOrders` 绑定自动更新。
- 没有匹配数据时，条件渲染会显示空状态提示。
- 请求完成后显示 Toast。
- 右侧“执行日志”会记录事件触发、状态修改、请求结果和提示信息。

## 验证

后端测试：

```powershell
conda activate pageforge
cd D:\.myapps\zcodecodebug\CodingAgent
python -m pytest backend
```

前端单元测试、类型检查与生产构建：

```powershell
cd D:\.myapps\zcodecodebug\CodingAgent\frontend
npm run test
npm run typecheck
npm run build
```

浏览器交互测试使用本机安装的 Microsoft Edge。先启动前端开发服务器，再执行：

```powershell
cd D:\.myapps\zcodecodebug\CodingAgent\frontend
$env:BASE_URL="http://127.0.0.1:5173"
npm run test:e2e
```

端到端测试覆盖页面预览、右键 Agent 修改、运行日志、页面快照、Design Token、预设同步、组件工坊 CodePatch、沙箱构建预览、Agent Patch、登录页生成、可复用模块候选保存、会话记录、反馈偏好、导出构建校验、记忆管理、Agent 压缩以及离线评测。

## Agent 评测

`backend/evals/agent_cases.json` 包含 38 条中文黄金用例，覆盖页面改名、局部插入与更新、登录页、结构化样式、树结构、行为、预设复用、多操作和安全边界。评测器会实际应用模型返回的 Patch，并与原始页面和受保护节点比较。

运行确定性假模型基线：

```powershell
python backend\scripts\evaluate_agent.py --model fake
```

配额和密钥可用后运行真实模型：

```powershell
python backend\scripts\evaluate_agent.py --model configured --output backend\evals\configured-latest.json
```

报告包括整组通过率、Patch Schema 通过率、Patch 应用率、受保护节点误改率、平均修复次数以及 P50/P95 延迟。当前假模型仅用于测量工作流和回归基线，不代表真实模型的生成质量。

故障注入评测包含 10 条非法 Patch、过期 Revision、非法树操作、未知组件/预设和错误绑定案例：

```powershell
python backend\scripts\evaluate_faults.py
```

当前确定性故障集检测率为 `10/10`。自动化测试覆盖 SQLAlchemy 持久化、Redis 适配器、导出构建、代码沙箱、记忆压缩和故障回归。


# PageForge Agent

PageForge Agent 是一个面向 Vue 3 的 AI 原生页面生成工作台。Agent 通过修改结构化页面模型生成页面，用户可以通过可视化编辑器检查、拖拽并继续编辑同一份模型。

## 当前进度

M0–M2.5A 已经完成，M3.1 的确定性 Agent 基础已经接入。当前版本提供可视化编辑器、页面行为运行时、稳定的组件和样式契约，以及可由 LangGraph 编排的 PagePatch 应用层：

- Vue 3 组件注册表与递归页面渲染器。
- 组件定义、组件预设与页面实例分离，使用稳定 ID 和版本引用。
- 可检索、创建、编辑、删除和拖入的组件预设，以及实例显示名称和稀疏属性覆盖。
- 结构化样式 Schema，覆盖背景、边框、阴影、间距、排版、尺寸、透明度和动画预设。
- 右侧常用样式检查器和画布尺寸拖拽。
- Schema v1 本地页面自动迁移到 v2。
- `PagePatch` v1、页面 Revision、确定性应用器和结构化 Diff。
- 单 LangGraph 工作流、`AgentModel` 接口、确定性 `FakeAgentModel` 与真实模型适配器。
- 组件/预设检索、页面上下文、规划和最多两次自动修复。
- OpenAI 兼容模型的 Function Calling 工具循环，可检索组件、预设和样式，并预校验 Patch。
- 画布内 Agent 指令台、结构化 Diff、Graph 轨迹和人工确认应用。
- Agent 执行过程的 SSE 实时推送，生成期间可查看每个 Graph 节点进度。
- 从组件库向画布拖入组件，支持嵌套、移动和排序。
- 根据组件 Manifest 自动生成属性编辑控件。
- 通过右键菜单复制、上移、下移或删除节点。
- 撤销、重做、浏览器自动保存和页面快照。
- 页面状态、组件属性绑定、条件渲染、循环数据和过渡预设。
- `setState`、`request`、`navigate`、`showToast` 和 `openModal` 动作。
- 模拟请求、Toast、弹窗和实时执行日志。
- FastAPI 组件查询、示例页面与页面语义校验接口。

未配置模型名时默认使用 `FakeAgentModel`，确定性地支持“页面改名”“新增按钮”和“登录页演示”三种请求，适合无密钥演示和回归测试。配置 `OPENAI_MODEL` 后，`/api/agent/generate` 会自动切换到真实模型；所有模型输出仍必须经过同一套 PagePatch、整页语义和 Revision 校验。

真实模型通过 OpenAI 兼容的 `/chat/completions` 接口接入，当前暴露以下工具：

- `search_components`：检索组件。
- `get_component_manifest`：读取组件属性、事件和版本。
- `search_component_presets`：检索组件预设。
- `get_component_preset`：展开预设属性和样式。
- `get_style_catalog`：读取结构化样式 Schema、阴影和动画枚举。
- `validate_page_patch`：在提交前校验 Patch 和整页语义。

模型不能直接访问宿主文件系统、Shell、任意源码执行或密钥。后续自定义代码组件仍按 M5 的隔离沙箱和 `CodePatch` 路线实现。

组件资产接口：

- `GET /api/components`：获取组件定义和预设文档。
- `GET /api/components/{componentId}`：获取单个组件定义。
- `GET /api/component-presets?q=搜索词`：按名称、描述、标签和适用场景检索预设。
- `GET /api/component-presets/{presetId}`：获取单个组件预设。
- `POST /api/pages/revision`：计算页面 Revision。
- `POST /api/page-patches/apply`：在页面副本上校验并应用 Patch，返回新页面和 Diff。
- `POST /api/agent/generate`：运行单 LangGraph，返回待确认的 Patch、Diff、执行轨迹和修复次数。
- `POST /api/agent/generate/stream`：使用 SSE 逐节点返回执行轨迹，最后返回完整 Agent 结果。

M3.1 的“应用”是确定性语义应用，不会写入数据库；前端在用户确认后使用返回的新页面替换当前页面。持久化和版本历史在 M4 接入。

前端开发服务器会把 `/api` 代理到 `http://127.0.0.1:8000`。启动前后端后，可以直接在画布底部的 Page Agent 中输入“在这里添加一个按钮”“把页面改名为订单中心”或“用现有组件做一个登录页面”，检查 Diff 后应用修改。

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

## 启动前端

```powershell
cd D:\.myapps\zcodecodebug\CodingAgent\frontend
npm install
npm run dev
```

前端默认地址为 `http://localhost:5173`。

## 页面编辑

- 从左侧组件库拖动组件到画布。
- 拖到容器中部时放入容器，拖到节点边缘时调整前后顺序。
- 点击节点后，在右侧检查器中修改属性。
- 右键节点可以编辑、上移、下移、复制或删除。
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

端到端测试覆盖拖入组件、属性编辑、撤销、重做、右键复制、页面快照和自动保存刷新。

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


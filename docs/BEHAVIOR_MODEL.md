# 事件与动作模型

PageForge 把交互逻辑放在 `PageDocument.behaviors` 中，而不是写进组件模板。可视化和 Agent 修改同一份结构化模型。

## 数据结构

```json
{
  "behaviors": {
    "events": {
      "login_button.click": [
        {
          "type": "setState",
          "params": {
            "path": "loading",
            "mode": "set",
            "value": true
          }
        },
        {
          "type": "request",
          "params": {
            "operationId": "api.login",
            "operationVersion": "1.0.0",
            "body": {
              "username": "$state.username",
              "password": "$state.password"
            },
            "resultPath": "loginResult",
            "errorPath": "errorMessage"
          }
        }
      ]
    }
  }
}
```

事件键采用 `<nodeId>.<eventName>`。每个事件保存一个有序的 `ActionSpec` 列表，任一动作失败后停止执行后续动作。

## 共享动作目录

前后端共同读取 `contracts/actions.json`：

- 后端用于向真实模型预装动作规则，并在保存前验证参数。
- 前端用于动作选择器、默认参数和编辑器。
- 运行时负责执行同一组动作。

当前支持：

| 类型 | 用途 | 关键参数 |
| --- | --- | --- |
| `setState` | 修改页面状态 | `path`、`mode`、`value` |
| `request` | 调用精确版本的接口 | `operationId`、`operationVersion`、`body`、`query`、`resultPath` |
| `runScript` | 在沙箱运行精确版本的脚本 | `scriptId`、`scriptVersion`、`input`、`resultPath` |
| `navigate` | 页面跳转 | `to` |
| `showToast` | 显示短暂提示 | `message` |
| `openModal` | 打开提示弹窗 | `title`、`message` |
| `sequence` | 顺序执行一组动作 | `actions` |
| `condition` | 根据表达式执行分支 | `condition`、`then`、`else` |

`setState.mode` 支持：

- `set`：直接写入。
- `toggle`：布尔值取反。
- `increment`：转换为数字后累加。
- `append`：追加到数组；当前值不是数组时创建单元素数组。

## 表达式与数据流

动作参数中的表达式使用受限语法：

- `$state.query`：读取页面状态。
- `$event.target.value`：读取当前事件数据。
- `$event.row.id`：读取表格行点击事件中的字段。

普通文本不需要引号；如果想表示以 `$` 开头的普通字符串，可使用 JSON 字符串。数字、布尔值、数组和对象直接在编辑器中以 JSON 表示。

动作链通过页面状态传递数据：

1. 接口或脚本把结果写入 `resultPath`。
2. 后续动作使用 `$state.<resultPath>` 读取结果。
3. `loadingPath` 和 `errorPath` 同样绑定到页面状态。
4. `condition` 可基于状态或事件数据选择 `then` 或 `else`。

这种设计避免在主编辑器里执行任意 JavaScript，同时可以表达能力较强的业务流程。

## 引用和一致性

- `request` 和 `runScript` 固定引用模块 ID 与精确版本，不会自动跟随最新版本。
- 保存页面、应用 Agent Patch 和最终导出都会重新验证所有引用。
- `sequence` 和 `condition` 最多嵌套 6 层，防止过深结构和递归校验问题。
- 状态路径禁止 `__proto__`、`constructor`、`prototype` 等原型污染路径。
- Bearer Token 只能来自 `$state.*` 或 `$event.*`，不能把永久密钥写入页面。
- 认证 Header 由接口运行时管理，事件动作不能覆盖 `Authorization`、`Cookie` 等受保护头。

## 可视化编辑器

右侧“事件与动作”面板支持：

- 从组件 Manifest 声明的触发器中选择事件。
- 添加、更换、复制、排序和删除动作。
- 在接口和脚本目录中选择精确版本。
- 编辑查询参数、路径参数、请求正文、输入参数和结果状态路径。
- 编辑嵌套 `sequence` 与 `condition` 分支。

页面状态、动作参数和历史修订共用同一份 `PageDocument`，因此手工编辑、撤销重做和 Agent Patch 不会形成两套事实源。

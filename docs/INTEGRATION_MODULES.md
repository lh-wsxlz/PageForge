# 脚本与接口的一致性设计

## 单一事实源

- `PageDocument` 只保存布局、样式、绑定和事件动作。
- 脚本源码保存在 `integration_module_versions`，类型为 `script`。
- 接口定义保存在同一版本的 `api` 记录中。
- 生成的 `App.vue`、导出工程和编辑器运行时不反向成为编辑入口。
- 页面不会保存脚本源码、接口 URL 或永久密钥，只保存精确版本引用。

页面中的动作格式：

```json
{
  "type": "runScript",
  "params": {
    "scriptId": "script.login-validation",
    "scriptVersion": "1.0.0",
    "input": { "username": "$state.username" },
    "resultPath": "validation",
    "errorPath": "validationError"
  }
}
```

```json
{
  "type": "request",
  "params": {
    "operationId": "api.login",
    "operationVersion": "1.0.0",
    "body": {
      "username": "$state.username",
      "password": "$state.password"
    },
    "resultPath": "session",
    "errorPath": "requestError"
  }
}
```

## 不可变版本

1. 模块 ID 固定，版本号由服务端按 `major.minor.patch` 递增。
2. 相同 ID 和版本写入后不再更新；修改必须基于 `baseVersion` 创建新版本。
3. 并发修改同一基础版本时，只会有一个请求成功，另一个返回 `409`。
4. 页面 Revision 包含动作中的模块 ID 和版本。升级引用会修改页面并产生新的页面版本。
5. 更新模块不会改变旧页面行为，也不会改变历史页面的导出结果。
6. Agent 生成的脚本/接口只返回未保存草稿；用户确认后由服务端校验并分配版本，模型不能直接覆盖已有版本。

## 引用保护

- 保存页面、应用 `PagePatch`、Agent 最终 Gate 和导出前都会校验模块 ID 与版本存在。
- 校验覆盖嵌套的 `sequence` 动作。
- 删除模块时扫描当前页面和历史页面版本；只要仍有引用就拒绝删除。
- 无引用删除只标记归档，不物理删除版本；即使与页面保存并发，旧页面引用也不会悬空。
- 导出只收集当前页面实际引用的模块版本，不自动附带其他最新版本。

## 脚本执行

- 后端使用 TypeScript 将源码转换为 CommonJS，但不执行源码。
- 编译器要求导出 `run` 函数，并阻止网络、DOM、Cookie、存储、Node API 和动态代码。
- 编辑器与导出工程使用数据库中同一份 `compiledSource`。
- 浏览器把编译结果发送给 `sandbox="allow-scripts"` 且无同源权限的 iframe。
- 每次执行创建新的 iframe；执行结束或超时后销毁，避免脚本之间共享状态。
- 返回值必须可以序列化为 JSON，写入页面状态前会去除不可序列化值。

## 接口执行

- 接口路径只能是相对路径，域名由部署环境的 `VITE_PAGE_API_BASE` 提供。
- 统一运行时处理路径参数、查询参数、JSON 请求体、超时和取消。
- Cookie 认证使用浏览器凭据；Bearer Token 必须来自运行时表达式，不能写入页面 JSON。
- 认证相关请求头由运行时管理，动作和接口定义都不能覆盖。
- 请求失败会写入 `errorPath` 并终止当前 `sequence`，成功结果才写入 `resultPath`。
- 重置运行视图会取消在途请求并递增运行代次，旧响应不能覆盖新状态。

import { chromium } from "playwright-core";

const edgePath =
  process.env.EDGE_PATH ??
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const baseUrl = process.env.BASE_URL ?? "http://127.0.0.1:5173";

function assert(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

const browser = await chromium.launch({
  executablePath: edgePath,
  headless: true,
});

try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1000 },
  });
  page.on("pageerror", (error) => {
    console.error("Page error:", error.message);
  });
  await page.goto(baseUrl, { waitUntil: "networkidle" });
  await page.evaluate(() => localStorage.clear());
  await page.reload({ waitUntil: "networkidle" });

  const selectedButton = page.locator('[data-node-id="search_button"]');
  await selectedButton.click();
  await page
    .locator(".node--selected[data-component='action.button']")
    .waitFor({ timeout: 5000 });
  assert(
    (await page.locator('[data-component="action.button"]').count()) === 1,
    "The sample page should start with one action button.",
  );
  assert(
    (await page.getByRole("button", { name: "节点详情" }).count()) === 0,
    "The node inspector should not be part of the main workspace.",
  );

  await page
    .locator('[data-node-id="search_button"]')
    .click({ button: "right" });
  await page.getByRole("menuitem", { name: "复制节点" }).click();
  assert(
    (await page.locator('[data-component="action.button"]').count()) === 2,
    "Duplicating a node did not add a second copy.",
  );
  await page
    .locator(".node--selected[data-component='action.button']")
    .click({ button: "right" });
  await page.getByRole("menuitem", { name: "删除节点" }).click();
  assert(
    (await page.locator('[data-component="action.button"]').count()) === 1,
    "Deleting the duplicated node did not restore the original page.",
  );
  await page
    .locator('[data-node-id="search_button"]')
    .click({ button: "right" });
  await page.getByRole("menuitem", { name: "让 Agent 修改" }).click();
  assert(
    await page.evaluate(
      () => document.activeElement?.id === "agent-instruction",
    ),
    "The context action did not focus the Agent composer.",
  );

  await page.getByRole("button", { name: /版本/ }).click();
  await page.locator(".snapshot-item").first().waitFor();
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "运行", exact: true }).click();
  const runtimeInput = page.getByPlaceholder("搜索订单号或客户");
  await runtimeInput.fill("北岸");
  await page.getByRole("button", { name: "查询订单", exact: true }).click();
  await page.locator(".runtime-toast").waitFor();
  await page.waitForTimeout(450);
  await page.locator(".runtime-console-toggle").click();
  await page.locator(".runtime-console").waitFor();

  const tableBody = page.locator(".node--table tbody");
  const filteredTable = await tableBody.innerText();
  assert(
    filteredTable.includes("北岸科技") && !filteredTable.includes("青禾工作室"),
    "The mocked request did not update the bound table data.",
  );
  await page
    .locator(".runtime-log")
    .getByText(/searchOrders 返回 1 条数据/)
    .waitFor();

  await runtimeInput.fill("不存在的客户");
  await page.getByRole("button", { name: "查询订单", exact: true }).click();
  await page.waitForTimeout(500);
  assert(
    (await tableBody.locator("tr").count()) === 0,
    "The mocked request did not clear the table for an empty result.",
  );
  await page
    .locator(".runtime-console")
    .getByRole("button", { name: "收起执行日志" })
    .click();

  await page.getByRole("button", { name: "页面预览" }).click();
  await page.locator('[data-node-id="search_input"]').click();
  await page.getByRole("button", { name: "更多" }).click();
  await page.getByRole("button", { name: "资源管理" }).click();
  const resourceLibrary = page.getByRole("dialog", { name: "资源管理" });
  await page
    .locator(".resource-library")
    .locator(".catalog-component")
    .filter({ hasText: "输入框" })
    .first()
    .locator(".catalog-item")
    .click();

  await page
    .locator(".resource-library")
    .locator(".catalog-component")
    .filter({ hasText: "输入框" })
    .first()
    .getByRole("button", { name: "从当前实例添加" })
    .click();
  await page.getByPlaceholder("例如：订单筛选栏").fill("E2E 搜索框");
  await page.getByRole("button", { name: "创建预设" }).click();
  const createdPreset = page
    .locator(".preset-card")
    .filter({ hasText: "E2E 搜索框" });
  await createdPreset.waitFor();
  await createdPreset.getByRole("button", { name: "编辑" }).click();
  await page
    .getByPlaceholder("说明这个预设适合表达什么内容")
    .fill("更新后的 E2E 预设说明");
  await page.getByRole("button", { name: "保存预设" }).click();
  await page.getByText("更新后的 E2E 预设说明").waitFor();
  await resourceLibrary
    .getByRole("button", { name: "关闭资源管理" })
    .click();

  assert(
    await page
      .getByRole("button", { name: "校验并导出" })
      .isVisible(),
    "The Vue export action is not visible.",
  );

  await page.getByRole("button", { name: "更多" }).click();
  await page.getByRole("button", { name: "资源管理" }).click();
  await page.getByRole("tab", { name: "样式变量" }).click();
  await page.getByLabel("样式变量名称").fill("E2E 强调色");
  await page.getByLabel("样式变量 ID").fill("color.e2e");
  await page.getByLabel("样式变量值").fill("#ff6a3d");
  await page.getByRole("button", { name: "添加", exact: true }).click();
  await page.getByText("E2E 强调色", { exact: true }).waitFor();
  await resourceLibrary
    .getByRole("button", { name: "关闭资源管理" })
    .click();

  await page.getByRole("button", { name: "更多" }).click();
  await page.getByRole("button", { name: "组件工坊" }).click();
  const componentStudio = page.getByRole("dialog", { name: "组件工坊" });
  await componentStudio
    .getByLabel("描述要生成的自定义组件")
    .fill("生成一个登录卡片组件");
  await componentStudio
    .getByRole("button", { name: "Agent 生成 CodePatch" })
    .click();
  await componentStudio
    .getByText("Agent 已返回待确认 CodePatch，请检查后验证并保存。")
    .waitFor({ timeout: 10000 });
  await componentStudio
    .getByRole("button", { name: "确认并保存" })
    .click();
  await componentStudio
    .getByText(/已保存 custom\.login-panel/)
    .waitFor({ timeout: 60000 });
  await componentStudio
    .locator("iframe.component-preview-frame")
    .waitFor({ timeout: 10000 });
  await componentStudio.getByRole("button", { name: "关闭" }).click();

  const buttonsBeforeAgent = await page
    .locator('[data-component="action.button"]')
    .count();
  await page
    .getByLabel("描述你希望如何修改当前页面")
    .fill("在这里添加一个按钮");
  await page.getByRole("button", { name: "生成修改" }).click();
  await page
    .locator(".agent-dock__status")
    .getByText("待确认", { exact: true })
    .waitFor();
  await page.getByText("新增", { exact: true }).waitFor();
  await page.getByRole("button", { name: "应用修改" }).click();
  await page.locator(".agent-message--notice").waitFor();
  await page.locator(".agent-dock__history-toggle").click();
  await page
    .locator(".agent-history__item.is-active")
    .getByText("在这里添加一个按钮", { exact: true })
    .first()
    .waitFor();
  await page.locator(".agent-dock__history-toggle").click();
  await page.locator(".agent-chat").waitFor();
  await page
    .locator(".agent-chat__message--user")
    .filter({ hasText: "在这里添加一个按钮" })
    .waitFor();
  await page
    .getByRole("button", { name: "反馈偏好" })
    .last()
    .click();
  const feedbackForm = page.locator(".agent-feedback").last();
  await feedbackForm.getByRole("button", { name: "圆角" }).click();
  await feedbackForm.getByRole("button", { name: "配色" }).click();
  await feedbackForm
    .locator("textarea")
    .fill("圆角太多，颜色太杂，后续设计保持克制。");
  await feedbackForm
    .getByRole("button", { name: "保存反馈" })
    .click();
  await page
    .getByText("已记住该偏好，后续页面设计会自动加载。")
    .first()
    .waitFor();
  assert(
    (await page.locator('[data-component="action.button"]').count()) ===
      buttonsBeforeAgent + 1,
    "Confirming the Agent patch did not apply the new button.",
  );
  await page.getByRole("button", { name: "撤销" }).click();
  assert(
    (await page.locator('[data-component="action.button"]').count()) ===
      buttonsBeforeAgent,
    "Undo did not revert the confirmed Agent patch.",
  );

  await page
    .getByLabel("描述你希望如何修改当前页面")
    .fill("给查询按钮添加校验脚本");
  await page.getByRole("button", { name: "生成修改" }).click();
  await page
    .locator(".agent-dock__status")
    .getByText("待确认", { exact: true })
    .waitFor();
  const changeSetPanel = page.locator(".agent-changeset");
  await changeSetPanel.waitFor();
  await changeSetPanel
    .getByText("查询条件校验", { exact: true })
    .waitFor();
  await changeSetPanel
    .getByText(/新建 · v1\.0\.0/)
    .waitFor();
  await page.getByRole("button", { name: "应用修改" }).click();
  await page.locator(".agent-message--notice").waitFor();

  await page
    .getByLabel("描述你希望如何修改当前页面")
    .fill("用现有组件做一个登录页面");
  await page.getByRole("button", { name: "生成修改" }).click();
  await page
    .locator(".agent-dock__status")
    .getByText("待确认", { exact: true })
    .waitFor();
  await page.getByRole("button", { name: "应用修改" }).click();
  await page.locator('input[type="password"]').waitFor();
  await page.getByRole("button", { name: "登录", exact: true }).waitFor();
  assert(
    (await page.getByText("订单概览", { exact: true }).count()) === 0,
    "The generated login page did not replace the previous page content.",
  );
  const reuseCandidates = page.locator(".agent-reuse-candidates");
  await reuseCandidates.waitFor();
  await reuseCandidates
    .getByRole("button", { name: "保存为复用模块" })
    .first()
    .click();
  await page
    .getByText(/已保存为可复用模块|该模块已存在/)
    .first()
    .waitFor();

  await page
    .getByRole("button", { name: "校验并导出" })
    .click();
  await page
    .getByRole("button", { name: "下载已验证 ZIP" })
    .waitFor({ timeout: 30000 });
  const downloadPromise = page.waitForEvent("download", {
    timeout: 15000,
  });
  await page
    .getByRole("button", { name: "下载已验证 ZIP" })
    .click();
  const exportDownload = await downloadPromise;
  assert(
    exportDownload.suggestedFilename().endsWith(".zip"),
    "The verified export did not produce a Vue project archive.",
  );

  await page.getByRole("button", { name: "更多" }).click();
  await page.getByRole("button", { name: "资源管理" }).click();
  const moduleManager = page.getByRole("dialog", { name: "资源管理" });
  await moduleManager.getByRole("tab", { name: "可复用模块" }).click();
  await moduleManager.locator(".reusable-module-card").first().waitFor();
  await moduleManager
    .getByRole("button", { name: "关闭资源管理" })
    .click();

  await page.getByRole("button", { name: "更多" }).click();
  await page.getByRole("button", { name: "Agent 记忆与评测" }).click();
  const operations = page.getByRole("dialog", {
    name: "Agent 记忆与评测",
  });
  await operations.getByText("运行与评测").waitFor();
  await operations
    .getByRole("button", { name: "运行离线回归" })
    .click();
  await operations
    .getByText("离线回归已完成，本次使用 Fake 模型，不消耗 AI Token。")
    .waitFor({ timeout: 15000 });
  await operations.getByText("最近结果").waitFor();

  await operations.getByRole("button", { name: /记忆管理/ }).click();
  const feedbackMemory = operations
    .locator(".memory-card")
    .filter({ hasText: "圆角太多，颜色太杂" });
  await feedbackMemory.waitFor();
  assert(
    (await feedbackMemory.getByText("用户反馈", { exact: true }).count()) >
      0,
    "The feedback preference was not shown as user feedback memory.",
  );
  const memoryForm = operations.locator(".memory-create");
  await memoryForm
    .locator("textarea")
    .fill("这是由用户维护的 E2E 项目记忆");
  await memoryForm
    .getByRole("button", { name: "添加", exact: true })
    .click();
  const createdMemory = operations
    .locator(".memory-card")
    .filter({ hasText: "这是由用户维护的 E2E 项目记忆" });
  await createdMemory.waitFor();
  await createdMemory.getByRole("button", { name: "固定" }).click();
  await createdMemory
    .getByRole("button", { name: "取消固定" })
    .waitFor();

  await operations
    .getByRole("button", { name: "由 Agent 压缩" })
    .click();
  const compressionPreview = operations.locator(
    ".memory-compression-preview",
  );
  await compressionPreview.waitFor({ timeout: 10000 });
  if (
    await compressionPreview
      .getByRole("button", { name: "确认合并" })
      .isVisible()
  ) {
    await compressionPreview
      .getByRole("button", { name: "确认合并" })
      .click();
    await operations
      .getByText(/Agent 已将/, { exact: false })
      .waitFor();
  }

  page.once("dialog", (dialog) => dialog.accept());
  await createdMemory.getByRole("button", { name: "删除" }).click();
  await createdMemory.waitFor({ state: "detached" });
  await operations.getByRole("button", { name: "关闭" }).click();

  console.log(
  "E2E smoke passed: preview, presets, tokens, component studio, styles, runtime, Agent patch, login generation, memory and evaluation.",
  );
} finally {
  await browser.close();
}


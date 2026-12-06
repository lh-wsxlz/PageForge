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

  const card = page.locator('[data-node-id="search_card"]');
  const buttonAsset = page
    .locator(".catalog-item")
    .filter({ hasText: "按钮" })
    .first();
  await buttonAsset.dragTo(card);
  await page.waitForTimeout(500);

  const selectedButton = page.locator(".node--selected[data-component='Button']");
  await selectedButton.waitFor({ timeout: 5000 });
  assert(
    (await page.locator('[data-component="Button"]').count()) >= 2,
    "Dragging a Button into the page did not add a node.",
  );

  const textField = page
    .locator(".property-field")
    .filter({ hasText: "按钮文字" })
    .locator("input");
  await textField.fill("新按钮");
  await page.getByText("新按钮", { exact: true }).waitFor();

  await page.getByRole("button", { name: "撤销" }).click();
  assert(
    (await page.getByText("新按钮", { exact: true }).count()) === 0,
    "Undo did not revert the property edit.",
  );

  await page.getByRole("button", { name: "重做" }).click();
  await page.getByText("新按钮", { exact: true }).waitFor();

  await selectedButton.click({ button: "right" });
  await page.getByRole("menuitem", { name: "复制节点" }).click();
  assert(
    (await page.locator('[data-component="Button"]').count()) >= 3,
    "Duplicating a node did not add a second copy.",
  );

  await page.getByRole("button", { name: /版本/ }).click();
  await page.locator(".snapshot-item").first().waitFor();
  await page.keyboard.press("Escape");

  await page.waitForTimeout(500);
  await page.reload({ waitUntil: "networkidle" });
  assert(
    (await page.getByText("新按钮", { exact: true }).count()) >= 2,
    "Autosave did not preserve the edited and duplicated buttons.",
  );

  await page.getByRole("button", { name: "运行", exact: true }).click();
  const runtimeInput = page.getByPlaceholder("搜索订单号或客户");
  await runtimeInput.fill("北岸");
  await page.getByRole("button", { name: "查询订单", exact: true }).click();
  await page.locator(".runtime-toast").waitFor();
  await page.waitForTimeout(450);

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
  await page.getByText("没有找到匹配的订单", { exact: false }).waitFor();
  assert(
    (await tableBody.locator("tr").count()) === 0,
    "The empty-result condition did not replace the table rows.",
  );

  console.log(
    "E2E smoke passed: editor operations, autosave reload, runtime search, binding and condition rendering.",
  );
} finally {
  await browser.close();
}


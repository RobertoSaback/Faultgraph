import { expect, test } from "@playwright/test";

const shots = process.env.SHOTS;

test("a visitor runs an incident, asks about it and opens the evidence", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(String(error)));

  await page.goto("/");
  await page.getByRole("link", { name: "Run your first incident" }).first().click();
  await expect(page.getByRole("heading", { name: "Scenario Lab" })).toBeVisible();
  await page.getByRole("radio", { name: /Lambda timeout/ }).check();
  await page.getByRole("button", { name: "Run scenario" }).click();

  // Back on the overview, with the clock running.
  await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible();
  const clock = page.getByRole("progressbar", { name: "Position of the virtual clock" });
  await expect(clock).toBeVisible();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();

  // The state of the worker comes from its metrics.
  const worker = page.getByRole("button", { name: /order-worker/ });
  await expect(worker).toContainText("Failing");
  await expect(page.getByText("TASK_TIMEOUT").first()).toBeVisible();
  await worker.click();
  await expect(page.getByRole("button", { name: /Only order-worker/ })).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/overview.png`, fullPage: true });

  // Ask a question and follow it to its evidence.
  await page.getByRole("button", { name: "Ask the investigator" }).click();
  await page.getByLabel(/Asks about Lambda timeout/).fill("Why are customer orders not being processed?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  const answer = page.getByRole("complementary", { name: "Investigator" });
  await expect(answer.getByText("Answered")).toBeVisible({ timeout: 60_000 });
  await expect(answer.getByRole("heading", { name: /Findings/ })).toBeVisible();
  await expect(answer).toContainText("Simulated data, observed up to T+0");
  if (shots) await page.screenshot({ path: `${shots}/answer.png` });

  await answer.getByRole("button", { name: "Evidence 1", exact: true }).first().click();
  const evidence = page.getByRole("dialog");
  await expect(evidence).toContainText("Simulated telemetry");
  if (shots) await page.screenshot({ path: `${shots}/evidence.png` });
  await evidence.getByRole("button", { name: "Close" }).click();

  // The trace of the same investigation.
  await answer.getByRole("link", { name: "Inspect the trace" }).click();
  await expect(page.getByRole("heading", { name: "Agent Traces" })).toBeVisible();
  await expect(page.getByText(/Quality gate: sufficient/)).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/trace.png`, fullPage: true });

  // The answer survives a reload, and the clock is where it was left.
  await page.reload();
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();

  // Retrieval runs for real and shows each stage.
  await page.getByRole("link", { name: "Retrieval Lab" }).click();
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: /^BM25/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /^Final/ })).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/retrieval.png`, fullPage: true });

  await page.getByRole("link", { name: "Knowledge Base" }).click();
  await expect(page.getByRole("heading", { name: "Knowledge Base" })).toBeVisible();
  await page.getByRole("button", { name: "Runbook: order worker timeouts", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Evidence required" })).toBeVisible();

  expect(errors).toEqual([]);
});

test("a custom incident produces the backlog its numbers imply", async ({ page }) => {
  await page.goto("/scenarios");
  await page.getByRole("spinbutton", { name: "Incoming orders" }).fill("700");
  await page.getByRole("spinbutton", { name: "Workers" }).fill("5");

  // A visibility timeout below the worker timeout is refused before anything is sent.
  await page.getByRole("spinbutton", { name: "Visibility timeout" }).fill("10");
  await expect(page.getByRole("button", { name: "Run simulation" })).toBeDisabled();
  await expect(page.getByText(/Raise this to at least the worker timeout/)).toBeVisible();
  await page.getByRole("spinbutton", { name: "Visibility timeout" }).fill("60");
  if (shots) await page.screenshot({ path: `${shots}/lab.png` });
  await page.getByRole("button", { name: "Run simulation" }).click();

  await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: /order-queue/ })).toContainText("Backing up");
  await expect(page.getByRole("button", { name: /order-worker/ })).toContainText("Healthy");
  await expect(page.getByText("Custom scenario")).toBeVisible();

  // A reset starts a fresh run of the same configuration at the beginning.
  await page.getByRole("button", { name: "Reset" }).click();
  await expect(page.getByRole("button", { name: "Pause" })).toBeEnabled();
  await page.getByRole("link", { name: "Scenario Lab" }).click();
  await expect(page.getByText("700 per minute")).toBeVisible();
});

test("withheld telemetry is shown as unavailable, on a phone as well", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/scenarios");
  await page.getByRole("radio", { name: /Insufficient evidence/ }).check();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Pause" }).click();

  await expect(page.getByText("This metric is not available in this scenario run.")).toBeVisible();
  await expect(page.getByText("Logs of order-worker are not available")).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/phone.png`, fullPage: true });

  await page.getByRole("button", { name: "Ask the investigator" }).click();
  await page.getByLabel(/Asks about Insufficient evidence/).fill("Why are orders failing?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  const answer = page.getByRole("complementary", { name: "Investigator" });
  await expect(answer.getByText("Partial answer")).toBeVisible({ timeout: 60_000 });
  await expect(answer.getByRole("heading", { name: "What this answer cannot say" })).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/phone-answer.png` });
});

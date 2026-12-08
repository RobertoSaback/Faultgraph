import { expect, test } from "@playwright/test";

test("a visitor clears their questions, then their scenario runs", async ({ page }) => {
  await page.goto("/scenarios");
  await page.getByRole("radio", { name: /Lambda timeout/ }).check();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.getByRole("heading", { name: "Metrics" })).toBeVisible();
  await page.getByRole("button", { name: "Skip 30 s" }).click();
  await page.getByRole("button", { name: "Pause" }).click();

  await page.getByRole("button", { name: "Ask the investigator" }).click();
  await page.getByLabel(/Asks about Lambda timeout/).fill("Why are customer orders not being processed?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  const investigator = page.getByRole("complementary", { name: "Investigator" });
  await expect(investigator.getByText("Inspect the trace")).toBeVisible({ timeout: 60_000 });

  // Questions and traces go, the scenario run stays.
  await page.getByRole("link", { name: "Agent Traces" }).click();
  const traces = page.getByRole("navigation", { name: "Investigations of this session" });
  await expect(traces.getByText("Why are customer orders not being processed?")).toBeVisible();
  await page.getByRole("button", { name: "Clear my questions and traces" }).click();
  await page.getByRole("button", { name: "Keep" }).click();
  await expect(traces.getByText("Why are customer orders not being processed?")).toBeVisible();
  await page.getByRole("button", { name: "Clear my questions and traces" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("No investigation yet in this session.")).toBeVisible();
  // The chat is empty again: the question is only there as a suggestion.
  await expect(investigator.getByText("Inspect the trace")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();

  // After a reload nothing comes back.
  await page.reload();
  await expect(page.getByText("No investigation yet in this session.")).toBeVisible();

  await page.getByRole("link", { name: "Scenario Lab" }).click();
  await page.getByRole("button", { name: "Clear my scenario runs" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("No scenario running").first()).toBeVisible();
  await page.reload();
  await expect(page.getByText("No scenario running").first()).toBeVisible();
});

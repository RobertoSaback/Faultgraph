import { expect, test } from "@playwright/test";

// Needs a Replay in the API's replays directory. Without one the test is skipped.
test("a recorded incident is replayed and labelled as a replay", async ({ page, request }) => {
  const api = process.env.API_URL ?? "http://127.0.0.1:8000";
  const catalogue = await (await request.get(`${api}/api/v1/scenarios/presets`)).json();
  test.skip(!catalogue.replays?.length, "no Replay is installed");

  await page.goto("/scenarios");
  await expect(page.getByRole("heading", { name: "Recorded incidents" })).toBeVisible();
  await expect(page.getByText(catalogue.replays[0].title)).toBeVisible();
  await page.getByRole("button", { name: "Replay incident" }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("Replay of recorded data")).toBeVisible();
  await expect(page.getByRole("banner").getByText(catalogue.replays[0].title)).toBeVisible();
  await page.getByRole("button", { name: /skip/i }).first().click().catch(() => undefined);
  await page.waitForTimeout(4000);
  await page.screenshot({ path: "e2e/.output/replay-overview.png", fullPage: true });
});

import { expect, test } from "@playwright/test";

const shots = process.env.SHOTS;

test("stored evaluation results are shown with where they came from", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(String(error)));

  await page.goto("/evaluations");
  await expect(page.getByRole("heading", { name: "Evaluations" })).toBeVisible();

  // The holdout run of retrieval opens first.
  const retrieval = page.getByRole("tab", { name: "Retrieval, holdout set" });
  await expect(retrieval).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { name: "Configurations" })).toBeVisible();
  await expect(page.getByRole("cell", { name: /BM25 only/ })).toBeVisible();
  await expect(page.getByText("retrieval-holdout-v1")).toBeVisible();
  await expect(page.getByRole("img", { name: /E3 0\.\d\d, from/ })).toBeVisible();
  if (shots) await page.screenshot({ path: `${shots}/evaluations-retrieval.png`, fullPage: true });

  // A development run says that it is optimistic.
  await page.getByRole("tab", { name: "Retrieval, development set" }).click();
  await expect(page.getByText("The system was tuned on this set")).toBeVisible();

  await page.getByRole("tab", { name: "Investigator, holdout set" }).click();
  await expect(page.getByRole("heading", { name: "Behaviour" })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: "Expected facts stated" })).toBeVisible();
  if (shots)
    await page.screenshot({ path: `${shots}/evaluations-investigator.png`, fullPage: true });

  expect(errors).toEqual([]);
});

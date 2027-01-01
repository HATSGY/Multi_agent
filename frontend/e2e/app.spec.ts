import { expect, test } from "@playwright/test";

const password = "password123";

test("sign up, upload, run, approve, delete and sign out", async ({ page, context }) => {
  const name = `e2e-${Date.now()}`;
  await page.goto("/");
  await page.getByPlaceholder("Username").fill(name);
  await page.getByPlaceholder("Password (8+ characters)").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("link", { name: "New analysis" })).toBeVisible();

  // the login token must be out of reach of scripts
  const session = (await context.cookies()).find((c) => c.name === "session");
  expect(session?.httpOnly).toBe(true);
  expect(await page.evaluate(() => document.cookie)).not.toContain("session=");
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);

  await page.getByRole("link", { name: "New analysis" }).click();
  await page.getByLabel("Sales file").setInputFiles("../data/sample.csv");
  await page.getByRole("button", { name: "Run agents" }).click();
  await expect(page.getByRole("heading", { name: "Recommendations" })).toBeVisible();

  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText("Approved by an admin")).toBeVisible();

  await page.reload(); // still signed in after a reload
  await expect(page.getByText("Approved by an admin")).toBeVisible();

  await page.getByRole("link", { name: "Account" }).click();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("cell", { name: "sample.csv" })).toHaveCount(0);

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();

  await page.getByPlaceholder("Username").fill(name);
  await page.getByPlaceholder("Password (8+ characters)").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("link", { name: "New analysis" })).toBeVisible();
});

test("a phone screen does not scroll sideways", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  const name = `phone-${Date.now()}`;
  await page.goto("/");
  await page.getByPlaceholder("Username").fill(name);
  await page.getByPlaceholder("Password (8+ characters)").fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("link", { name: "New analysis" }).click();
  await page.getByLabel("Sales file").setInputFiles("../data/sample.csv");
  await page.getByRole("button", { name: "Run agents" }).click();
  await expect(page.getByRole("heading", { name: "Recommendations" })).toBeVisible();
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

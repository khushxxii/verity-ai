import { join } from "node:path";

import { type Browser, expect, type Page, test } from "@playwright/test";

const HANDBOOK = join(__dirname, "fixtures", "service-handbook.pdf");
const PASSWORD = "correct horse battery staple";
const QUESTION = "What value of spare parts can engineers order without approval?";

function uniqueEmail(name: string) {
  return `${name}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
}

async function register(page: Page, name: string, organisation: string) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill(name);
  await page.getByLabel("Work email").fill(uniqueEmail(name.toLowerCase()));
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByLabel("Organisation name").fill(organisation);
  await page.getByRole("button", { name: "Create organisation" }).click();
  await expect(page.getByRole("heading", { name: `Welcome, ${name}` })).toBeVisible();
}

/** Each person gets a separate browser context, so no cookie or cache is shared. */
async function newPerson(browser: Browser) {
  const context = await browser.newContext();
  return context.newPage();
}

async function uploadHandbook(page: Page, collection: string) {
  await page.goto("/documents/upload");
  await page.getByLabel("Collection").selectOption({ label: collection });
  await page.getByLabel("Files to upload").setInputFiles(HANDBOOK);
  // The worker has to pick the file up, read it and index it.
  await expect(page.getByText("Indexed", { exact: true })).toBeVisible({ timeout: 60_000 });
}

async function ask(page: Page, question: string) {
  await page.goto("/assistant");
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await page.waitForURL(/\/assistant\/.+/);
}

test("an organisation gets cited answers that nobody outside it can reach", async ({
  page,
  browser,
}) => {
  await test.step("register and create an organisation", () =>
    register(page, "Avery", "Kestrel Pumps"));

  await test.step("upload a PDF and wait until it is indexed", () =>
    uploadHandbook(page, "General"));

  await test.step("ask, and get an answer grounded in the PDF", async () => {
    await ask(page, QUESTION);
    await expect(page.getByRole("article", { name: "Answer" })).toContainText("740 euros");
  });
  const conversationUrl = page.url();

  await test.step("inspect the citation", async () => {
    await page.getByRole("button", { name: "Source 1: Service handbook" }).first().click();
    const source = page.getByRole("complementary", { name: "Source" }).or(page.getByRole("dialog"));
    await expect(source).toContainText("Page 2");
    await expect(source.locator("mark")).toContainText("740 euros");

    const original = await source.getByRole("link", { name: "Original" }).getAttribute("href");
    const file = await page.request.get(original!);
    expect(file.headers()["content-type"]).toBe("application/pdf");

    await source.getByRole("link", { name: "Show in document" }).click();
    await expect(page.getByRole("heading", { name: "Service handbook", level: 1 })).toBeVisible();
    await expect(page.locator("mark").first()).toBeInViewport();
  });
  const documentPath = new URL(page.url()).pathname;

  await test.step("someone in another organisation reaches none of it", async () => {
    const outsider = await newPerson(browser);
    await register(outsider, "Robin", "Unrelated Ltd");

    await outsider.goto(documentPath);
    await expect(outsider.getByText(/not found/i).first()).toBeVisible();
    await outsider.goto(conversationUrl);
    await expect(outsider.getByText(/not found/i).first()).toBeVisible();
    for (const path of ["", "/file", "/content"]) {
      const response = await outsider.request.get(`/api/v1${documentPath}${path}`);
      expect(response.status()).toBe(404);
    }

    await ask(outsider, QUESTION);
    await expect(outsider.getByText(/could not find anything/)).toBeVisible();
    await expect(outsider.getByText("740")).toHaveCount(0);
    await outsider.context().close();
  });

  await test.step("after signing out, the document needs a new sign-in", async () => {
    await page.getByRole("button", { name: /Avery/ }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await page.waitForURL("**/login");
    await page.goto(documentPath);
    await page.waitForURL("**/login?next=*");
  });
});

test("a viewer sees a restricted collection only after an admin gives access", async ({
  page,
  browser,
}) => {
  await register(page, "Avery", "Kestrel Pumps");
  await page.goto("/settings/collections");
  await page.getByRole("button", { name: "New collection" }).click();
  await page.getByLabel("Name").fill("Service only");
  await page.getByLabel("Who can read it").selectOption("restricted");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: "Manage access" })).toBeVisible();
  await uploadHandbook(page, "Service only (restricted)");

  await page.goto("/settings/members");
  await page.getByRole("button", { name: "Invite" }).click();
  await page.getByLabel("Email").fill(uniqueEmail("sam"));
  await page.getByRole("button", { name: "Create invitation" }).click();
  const link = await page.getByLabel("Invitation link").inputValue();

  const viewer = await newPerson(browser);
  await viewer.goto(new URL(link).pathname);
  await viewer.getByLabel("Full name").fill("Sam");
  await viewer.getByLabel("Password").fill(PASSWORD);
  await viewer.getByRole("button", { name: "Create account" }).click();
  await expect(viewer.getByRole("heading", { name: "Welcome, Sam" })).toBeVisible();

  await viewer.goto("/documents");
  await expect(viewer.getByText("Service handbook")).toHaveCount(0);
  await ask(viewer, QUESTION);
  await expect(viewer.getByText(/could not find anything/)).toBeVisible();

  await page.goto("/settings/collections");
  await page.getByRole("button", { name: "Manage access" }).click();
  await page.getByLabel("Access for Sam").selectOption("read");
  await expect(page.getByLabel("Access for Sam")).toHaveValue("read");

  await ask(viewer, QUESTION);
  await expect(viewer.getByRole("article", { name: "Answer" })).toContainText("740 euros");
  await viewer.goto("/settings/members");
  await expect(viewer.getByText("Only admins can change this")).toBeVisible();

  // Taking the access away also hides the answer that was given with it.
  await page.getByLabel("Access for Sam").selectOption("");
  await expect(page.getByLabel("Access for Sam")).toHaveValue("");
  await viewer.goto("/conversations");
  await viewer.getByRole("link", { name: QUESTION }).first().click();
  await expect(viewer.getByLabel("Your question")).toBeVisible();
  await expect(viewer.getByText("740 euros")).toHaveCount(0);
});

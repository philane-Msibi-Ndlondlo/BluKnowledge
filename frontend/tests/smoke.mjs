import { mkdir } from "node:fs/promises";
import puppeteer from "puppeteer-core";

const executablePath = process.env.CHROME_PATH;
if (!executablePath) throw new Error("CHROME_PATH is required for UI smoke tests.");
const baseUrl = process.env.SMOKE_BASE_URL ?? "http://127.0.0.1:3000";
const shots = new URL("../artifacts/", import.meta.url);
await mkdir(shots, { recursive: true });
const browser = await puppeteer.launch({ executablePath, headless: true });

try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });
  page.setDefaultNavigationTimeout(60_000);
  const response = await page.goto(`${baseUrl}/dashboard`, { waitUntil: "domcontentloaded" });
  if (!response?.ok()) throw new Error(`Protected route returned ${response?.status()}`);
  if (!page.url().includes("/sign-in")) throw new Error("Signed-out visitor was not redirected to sign in.");
  await page.waitForFunction(() => document.body.textContent?.includes("Sign in to BluKnowledge"));
  const copy = await page.$eval("body", (node) => node.textContent ?? "");
  if (!copy.includes("Sign in to BluKnowledge") || !copy.includes("invited members")) throw new Error("Invitation-only sign-in state did not render.");
  await page.screenshot({ path: new URL("phase-4-2-sign-in-desktop.png", shots).pathname, fullPage: true });

  await page.setViewport({ width: 375, height: 812, deviceScaleFactor: 1 });
  await page.goto(`${baseUrl}/dashboard`, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => document.body.textContent?.includes("Sign in to BluKnowledge"));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
  if (overflow) throw new Error("Sign-in screen overflows horizontally at 375px.");
  await page.screenshot({ path: new URL("phase-4-2-sign-in-mobile.png", shots).pathname, fullPage: true });

  await page.goto(`${baseUrl}/unauthorized`, { waitUntil: "domcontentloaded" });
  const denied = await page.$eval("body", (node) => node.textContent?.includes("Workspace access denied"));
  if (!denied) throw new Error("Unauthorised organisation state did not render.");
  console.log("UI smoke passed: protected redirect, invitation-only sign-in, unauthorised state, and 375px responsive layout.");
} finally {
  await browser.close();
}

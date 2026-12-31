import { chromium } from "@playwright/test";

const [url, output, widthArg, heightArg] = process.argv.slice(2);
if (!url || !output) {
  console.error("usage: capture-screenshot.mjs <url> <output.png> [width] [height]");
  process.exit(2);
}
const width = Number(widthArg ?? 1280);
const height = Number(heightArg ?? 800);
const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width, height } });
  await page.goto(url, { waitUntil: "load", timeout: 30000 });
  await page.waitForTimeout(150);
  await page.screenshot({ path: output, fullPage: false });
} finally {
  await browser.close();
}

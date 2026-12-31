// Opens the built site in a real browser: makes each report, and looks for parts that overflow.
// Usage: node check.mjs [address]. Without an address it serves ../web itself.

import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const { chromium } = createRequire(import.meta.url)("playwright");
const web = fileURLToPath(new URL("../web", import.meta.url));
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".json": "application/json" };
const server = createServer(async (request, response) => {
  const asked = new URL(request.url, "http://x").pathname;
  const path = asked === "/" ? "/index.html" : asked;
  try {
    const body = await readFile(join(web, path));
    response.writeHead(200, { "content-type": TYPES[extname(path)] ?? "application/octet-stream" });
    response.end(body);
  } catch {
    response.writeHead(404).end();
  }
});
let address = process.argv[2];
if (!address) {
  await new Promise((resolve) => server.listen(0, resolve));
  address = `http://localhost:${server.address().port}/`;
}
const shots = process.env.SHOTS;
const problems = [];
const expect = (ok, words) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${words}`);
  if (!ok) problems.push(words);
};

const browser = await chromium.launch();
for (const width of [320, 390, 768, 1024, 1440]) {
  const page = await browser.newPage({ viewport: { width, height: 844 } });
  page.on("pageerror", (error) => expect(false, `page error: ${error.message}`));
  await page.goto(address);
  for (const i of [0, 1, 2, 3]) {
    await page.click(`#tab-${i}`);
    const over = await page.evaluate(() =>
      [...document.querySelectorAll("body, .pages, .tabs, pre, .verdict, .checks, form")]
        .filter((e) => e.scrollWidth > e.clientWidth + 1)
        .map((e) => e.className || e.tagName),
    );
    expect(!over.length, `${width} px, sheet ${i + 1}: nothing overflows ${over}`);
  }
  await page.click("#tab-0");
  if (shots) await page.screenshot({ path: `${shots}/${width}.png`, fullPage: true });
  await page.close();
}

const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
page.on("pageerror", (error) => expect(false, `page error: ${error.message}`));
await page.goto(address);
async function make(scenario) {
  if (scenario) await page.check(`[value=${scenario}]`);
  await page.evaluate(() => (document.querySelector("#result").innerHTML = ""));
  await page.click("#demo [type=submit]");
  await page.waitForSelector("#result h3", { timeout: 20_000 });
  if (shots) await page.locator("#result").screenshot({ path: `${shots}/${scenario ?? "edited"}.png` });
  return page.innerText("#result");
}
const began = Date.now();
let text = await make("fine");
console.log(`     first report took ${Date.now() - began} ms`);
expect(text.includes("All 8 checks passed") && text.includes("₹7,36,040"), "a normal month passes");
const [download] = await Promise.all([page.waitForEvent("download"), page.click("#download")]);
const bytes = await readFile(await download.path());
expect(download.suggestedFilename() === "chai-junction-2026-12.xlsx", "the file has the right name");
expect(bytes.subarray(0, 2).toString() === "PK" && bytes.length > 10_000, "the download is a workbook");
text = await make("managers");
expect(text.includes("No file was made") && text.includes("₹9,11,725") && text.includes("175,685 too much"), "a doubled store is stopped");
expect(!(await page.$("#download")), "a stopped report has no download");
text = await make("missing");
expect(text.includes("No file was made") && text.includes("Found 24 rows"), "a missing week is stopped");
text = await make("slow");
expect(text.includes("1 warning"), "a bad month is made with a warning");
await page.click("summary");
await page.fill("#editor", (await page.inputValue("#editor")).replace('format = "inr"', 'format = "inrr"'));
await page.check("[value=fine]");
text = await make();
expect(text.includes("Did you mean 'inr'?"), "a spelling mistake is explained");
await page.click("#reset");
await page.click("[data-file='queries/daily.sql']");
await page.fill("#editor", "SELECT 1 AS day, 2 AS orders, 3 AS sales, '<img src=x onerror=alert(1)>' AS x");
text = await make();
expect(!(await page.$("#result img")), "HTML in the data is shown as text");
await page.click("#reset");
await page.selectOption("#month", "2026-10-01");
text = await make("fine");
expect(text.includes("chai-junction-2026-09.xlsx"), "an earlier month can be made");

await browser.close();
server.close();
if (problems.length) {
  console.error(`${problems.length} problems`);
  process.exit(1);
}

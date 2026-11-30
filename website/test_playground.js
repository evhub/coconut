// Checks that the website's playground loads Coconut in the browser and runs code.
//
// Usage: node test_playground.js <url of the built site>
// (needs Playwright: npm install playwright && npx playwright install chromium)
//
// Set PLAYGROUND_LOCAL_BASE to a URL serving pyodide/ (the pyodide npm package) and wheels/ (wheels for
// pyparsing 2.4.7 and Coconut) to test without the network, e.g. behind a proxy that blocks workers.

const { chromium } = require("playwright");

(async () => {
  const url = process.argv[2] || "http://localhost:8000/";
  const browser = await chromium.launch();
  const context = await browser.newContext();

  const localBase = process.env.PLAYGROUND_LOCAL_BASE;
  if (localBase) {
    const fs = require("fs");
    const path = require("path");
    const wheels = fs.readdirSync(process.env.PLAYGROUND_LOCAL_WHEELS);
    const wheel = (prefix) => localBase + "/wheels/" + wheels.find((name) => name.startsWith(prefix));
    const worker = fs.readFileSync(path.join(__dirname, "scripts", "playground-worker.js"), "utf8")
      .replace(/https:\/\/cdn\.jsdelivr\.net\/pyodide\/v[^/]+\/full\/pyodide\.mjs/, localBase + "/pyodide/pyodide.mjs")
      .replace('micropip.install("pyparsing==2.4.7")', 'micropip.install("' + wheel("pyparsing-2.4.7") + '")')
      .replace('micropip.install("coconut", deps=False)', 'micropip.install("' + wheel("coconut") + '", deps=False)');
    await context.route("**/scripts/playground-worker.js", (route) => route.fulfill({ body: worker, contentType: "application/javascript" }));
  }

  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (err) => errors.push(String(err)));
  page.on("worker", (worker) => worker.on("console", (msg) => {
    if (/warn|error/i.test(msg.type()) || /Warning/.test(msg.text())) {
      errors.push("worker: " + msg.text());
    }
  }));

  async function run() {
    await page.click("#run");
    await page.waitForFunction(() => /Done|error/.test(document.getElementById("status").textContent), null, { timeout: 60000 });
    return page.textContent("#output");
  }

  try {
    await page.goto(url, { waitUntil: "load" });
    await page.locator("#playground").scrollIntoViewIfNeeded();
    await page.waitForFunction(() => !document.getElementById("run").disabled, null, { timeout: 180000 });
    console.log(await page.textContent("#status"));

    const output = await run();
    if (!output.includes("Hello, World!")) {
      throw new Error("unexpected output from the default code: " + JSON.stringify(output));
    }

    // every example with a Try it button runs without errors
    for (const button of await page.locator(".try-it").all()) {
      const name = await button.getAttribute("data-example");
      await page.selectOption("#example-select", name);
      const exampleOutput = await run();
      const status = await page.textContent("#status");
      if (status.includes("error")) {
        throw new Error("example " + name + " failed: " + exampleOutput);
      }
      console.log("ran", name);
    }

    // compile errors are shown
    await page.fill("#editor", "x = (1 +\n");
    const errorOutput = await run();
    if (!errorOutput.includes("unclosed open")) {
      throw new Error("expected a syntax error, got: " + JSON.stringify(errorOutput));
    }

    if (errors.length) {
      throw new Error("errors: " + errors.join("\n"));
    }
    console.log("playground OK");
  } finally {
    await browser.close();
  }
})().catch((err) => {
  console.error(err);
  process.exit(1);
});

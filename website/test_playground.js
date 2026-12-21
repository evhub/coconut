// Checks that the website's playground highlights code like the examples, loads Coconut in the browser, and runs code.
//
// Usage: node test_playground.js <url of the built site>
// (needs Playwright: npm install playwright && npx playwright install chromium)
//
// Set PLAYGROUND_LOCAL_BASE to a URL serving pyodide/ (the pyodide npm package) and wheels/ (wheels for Coconut,
// pyparsing 2.4.7, and cPyparsing for that Pyodide, if there is one), and PLAYGROUND_LOCAL_WHEELS to the directory
// that wheels/ serves, to test without the network, e.g. behind a proxy that blocks workers.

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
    // (cPyparsing's wheels are each for one Python version, so this picks the one for the Pyodide's Python, if any)
    const cpyparsingWheels = wheels.filter((name) => name.startsWith("cpyparsing-")).map((name) => localBase + "/wheels/" + name);
    const cpyparsingWheel = "next(url for url in " + JSON.stringify(cpyparsingWheels) + ' if "-cp%d%d-" % __import__("sys").version_info[:2] in url)';
    const worker = fs.readFileSync(path.join(__dirname, "scripts", "playground-worker.js"), "utf8")
      .replace(/https:\/\/cdn\.jsdelivr\.net\/pyodide\/v[^/]+\/full\/pyodide\.mjs/, localBase + "/pyodide/pyodide.mjs")
      .replace('micropip.install("cpyparsing")', "micropip.install(" + cpyparsingWheel + ")")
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

  // checks that the editor's highlighting (by scripts/highlight.js) shows the editor's text and, if example is given,
  // gives each character the same class as the example's code on the page (highlighted by Pygments)
  async function checkHighlighting(what, example) {
    const problem = await page.evaluate((example) => {
      function charClasses(root) {
        const result = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let node; (node = walker.nextNode()); ) {
          const span = node.parentNode.closest("span");
          for (const char of node.data) {
            result.push([char, span && root.contains(span) ? span.className : ""]);
          }
        }
        return result;
      }
      const editor = document.getElementById("editor");
      const highlight = document.getElementById("editor-highlight");
      if (!editor.parentNode.classList.contains("highlighted")) {
        return "the editor isn't highlighted";
      }
      if (highlight.textContent !== editor.value + "\n") {
        return "the highlighting shows " + JSON.stringify(highlight.textContent) + " for " + JSON.stringify(editor.value);
      }
      if (!highlight.querySelector("span[class]")) {
        return "nothing is highlighted";
      }
      if (example) {
        const expected = charClasses(document.getElementById(example).querySelector("pre.code"));
        const actual = charClasses(highlight);
        for (let i = 0; i < expected.length; i++) {
          // (whitespace looks the same whatever its class)
          if (!actual[i] || actual[i][0] !== expected[i][0] || (actual[i][1] !== expected[i][1] && /\S/.test(expected[i][0]))) {
            const line = editor.value.slice(0, i).split("\n").length;
            return "character " + i + " (line " + line + ") is " + JSON.stringify(actual[i]) + " rather than " + JSON.stringify(expected[i]);
          }
        }
      }
      return null;
    }, example);
    if (problem) {
      throw new Error("highlighting " + what + ": " + problem);
    }
  }

  async function run() {
    await page.click("#run");
    await page.waitForFunction(() => /Done|error/.test(document.getElementById("status").textContent), null, { timeout: 60000 });
    return page.textContent("#output");
  }

  try {
    await page.goto(url, { waitUntil: "load" });
    await page.locator("#playground").scrollIntoViewIfNeeded();

    // the editor is highlighted like the examples, as it's loaded and as it's edited (which doesn't need Python)
    await checkHighlighting("the default code");
    for (const button of await page.locator(".try-it").all()) {
      const name = await button.getAttribute("data-example");
      await page.selectOption("#example-select", name);
      await checkHighlighting(name, name);
    }
    await page.fill("#editor", 'def f(x) = x |> print  # a comment\n');
    await checkHighlighting("typed code");
    await page.click("#editor");
    await page.keyboard.press("Control+End");
    await page.keyboard.type("if True:");
    await page.keyboard.press("Enter");
    await page.keyboard.press("Tab");
    await page.keyboard.type('f"{1}"');
    await checkHighlighting("code typed with indentation");
    await page.selectOption("#example-select", "");

    await page.waitForFunction(() => !document.getElementById("run").disabled, null, { timeout: 180000 });
    console.log(await page.textContent("#status"));

    const output = await run();
    if (!output.includes("Hello, World!")) {
      throw new Error("unexpected output from the default code: " + JSON.stringify(output));
    }

    // (Coconut uses cPyparsing if there's a wheel of it for this Pyodide, and pure-Python pyparsing otherwise)
    await page.fill("#editor", "from coconut._pyparsing import PYPARSING_INFO\nprint(PYPARSING_INFO)\n");
    console.log("using", (await run()).trim());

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

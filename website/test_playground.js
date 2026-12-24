// Checks that the website's playground highlights code like the examples, loads Coconut in the browser, and runs code,
// showing its output, warnings, and errors, and that its editor, menu of examples, and links to code work. Also checks
// that the examples give the output that the page shows, and that the page never scrolls sideways.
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
  const context = await browser.newContext({ permissions: ["clipboard-read", "clipboard-write"] });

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
      .replace(/micropip\.install\(\[req.*?\]\)/, "micropip.install(" + cpyparsingWheel + ")")
      .replace('micropip.install("pyparsing==2.4.7")', 'micropip.install("' + wheel("pyparsing-2.4.7") + '")')
      .replace('micropip.install("${coconutPackage}", deps=False)', 'micropip.install("' + wheel("coconut") + '", deps=False)');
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

  async function waitForStatus(regex) {
    await page.waitForFunction((regex) => regex.test(document.getElementById("status").textContent), regex, { timeout: 180000 });
  }

  async function run() {
    await page.click("#run");
    await waitForStatus(/^Done|error/);
    return page.textContent("#output");
  }

  function checkEqual(what, actual, expected) {
    if (actual !== expected) {
      throw new Error(what + ": expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual));
    }
  }

  // checks that running code shows exactly the given output and status
  async function checkRun(code, expected, status) {
    await page.fill("#editor", code);
    checkEqual("the output of " + JSON.stringify(code), await run(), expected);
    checkEqual("the status of " + JSON.stringify(code), await page.textContent("#status"), status || "Done.");
  }

  async function checkEditor(what, expected) {
    checkEqual("the editor after " + what, await page.inputValue("#editor"), expected);
    await checkHighlighting("the editor after " + what);
  }

  try {
    await page.goto(url, { waitUntil: "load" });
    await page.locator("#playground").scrollIntoViewIfNeeded();

    // the playground opens with the example at the top of the page, and each example has a button
    const examples = await page.locator(".try-it").evaluateAll((buttons) => buttons.map((button) => button.dataset.example));
    checkEqual("the examples in the menu", (await page.locator("#example-select option").evaluateAll((options) => options.map((option) => option.value))).join(), examples.join());
    checkEqual("the example at first", await page.inputValue("#example-select"), examples[0]);

    // the editor is highlighted like the examples, as it's loaded and as it's edited (which doesn't need Python)
    await checkHighlighting("the code at first", examples[0]);
    for (const name of examples) {
      await page.selectOption("#example-select", name);
      await checkHighlighting(name, name);
    }
    await page.fill("#editor", 'def f(x) = x |> print  # a comment\n');
    await checkHighlighting("typed code");

    // Enter indents after what starts a block, Backspace unindents, Tab indents (unless it follows Escape), and Ctrl+Z works
    await page.fill("#editor", "");
    await page.click("#editor");
    await page.keyboard.type("case def f:  # comment\ncase(0) = 1\ncase(n) =\nn == \n1\n");
    await page.keyboard.press("Backspace");
    await page.keyboard.type("case(x, y) = [\nx,\n");
    await page.keyboard.press("Backspace");
    await page.keyboard.type("]");
    const typed = "case def f:  # comment\n    case(0) = 1\n    case(n) =\n        n == \n        1\n    case(x, y) = [\n        x,\n    ]";
    await checkEditor("typing", typed);
    checkEqual("the line numbers", await page.textContent("#editor-lines"), "1\n2\n3\n4\n5\n6\n7\n8");
    await page.keyboard.press("Control+A");
    await page.keyboard.press("Tab");
    await checkEditor("Tab", typed.replace(/^/gm, "    "));
    await page.keyboard.press("Control+Z");
    await checkEditor("Ctrl+Z", typed);
    await page.keyboard.press("Control+A");
    await page.keyboard.press("Shift+Tab");
    await checkEditor("Shift+Tab", typed.replace(/^ {4}/gm, ""));
    await page.keyboard.press("Escape");
    await page.keyboard.press("Tab");
    checkEqual("whether the editor has the focus after Escape and Tab", await page.evaluate(() => document.activeElement.id === "editor"), false);

    // what's been typed stays in the menu, including after reloading the page
    const own = await page.inputValue("#editor");
    await page.selectOption("#example-select", examples[0]);
    await page.selectOption("#example-select", { label: "Your code" });
    await checkEditor("going back to your code", own);
    await page.reload({ waitUntil: "load" });
    await checkEditor("reloading", own);

    // a link to code opens it, without running it
    const code = "# \u00e9 \ud83e\udd65\n" + "1 |> print  # ???>>>\n".repeat(3);
    await page.fill("#editor", code);
    await page.click("#share");
    const link = await page.waitForFunction(() => document.getElementById("share").textContent === "Link copied!" && navigator.clipboard.readText());
    const sharedPage = await context.newPage();
    await sharedPage.goto(await link.jsonValue(), { waitUntil: "load" });
    checkEqual("the shared code", await sharedPage.inputValue("#editor"), code);
    checkEqual("the shared code's name", await sharedPage.evaluate(() => document.getElementById("example-select").selectedOptions[0].textContent), "Shared code");
    checkEqual("the shared code's output", await sharedPage.textContent("#output"), "");
    await sharedPage.close();
    await page.fill("#editor", own);
    checkEqual("whether the URL still has the code after editing it", page.url().includes("#code="), false);

    // the page never scrolls sideways, and nothing in the toolbar gets cut off, however narrow the window is
    for (const width of [320, 390, 600, 800, 1280]) {
      await page.setViewportSize({ width: width, height: 800 });
      checkEqual("how wide the page is in a window " + width + " pixels wide", await page.evaluate(() => document.documentElement.scrollWidth), width);
      const cutOff = await page.evaluate(() => {
        const toolbar = document.querySelector(".playground-toolbar").getBoundingClientRect();
        return Array.from(document.querySelectorAll(".playground-toolbar *")).filter((element) => {
          const rect = element.getBoundingClientRect();
          return rect.width && (rect.left < toolbar.left || rect.right > toolbar.right);
        }).map((element) => element.id || element.tagName).join(", ");
      });
      checkEqual("what's cut off in a window " + width + " pixels wide", cutOff, "");
    }

    // examples' buttons run them in the playground, even before Python has loaded, giving the output that the page shows
    async function checkExample(name) {
      checkEqual("the example in the editor", await page.inputValue("#example-select"), name);
      checkEqual("the output of " + name, (await page.textContent("#output")).trimEnd(), await page.textContent('[id="' + name + '"] .output'));
      checkEqual("the status of " + name, await page.textContent("#status"), "Done.");
      console.log("ran", name);
    }
    await page.evaluate(() => sessionStorage.clear());
    await page.reload({ waitUntil: "load" });
    await page.click(".try-it");
    await waitForStatus(/^Done|error|Couldn't/);
    await checkExample(examples[0]);

    // (Coconut uses cPyparsing if there's a wheel of it for this Pyodide, and pure-Python pyparsing otherwise)
    await page.fill("#editor", "from coconut._pyparsing import PYPARSING_INFO\nprint(PYPARSING_INFO)\n");
    console.log("using", (await run()).trim());

    for (const name of examples.slice(1)) {
      await page.selectOption("#example-select", name);
      await run();
      await checkExample(name);
    }

    // errors and warnings are shown as Coconut's own are, with the lines of the Coconut code
    const failed = "Finished with an error.";
    await checkRun("x = (1 +\n", "CoconutSyntaxError: unclosed open '(' (line 1)\n  x = (1 +\n      ^\n", failed);
    await checkRun("def f(x) =\n    1 / x\n\n[1, 0] |> map$(f) |> list\n", `Traceback (most recent call last):
  File "playground.coco", line 4, in <module>
    [1, 0] |> map$(f) |> list
  File "playground.coco", line 2, in f
    1 / x
ZeroDivisionError: division by zero
`, failed);
    await checkRun("data A(x)\ntry:\n    A(1).y\nexcept AttributeError as err:\n    raise ValueError from err\n", `Traceback (most recent call last):
  File "playground.coco", line 3, in <module>
    A(1).y
AttributeError: 'A' object has no attribute 'y'

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "playground.coco", line 5, in <module>
    raise ValueError from err
ValueError
`, failed);
    await checkRun("import warnings\nprint('a', end='')\nwarnings.warn('b')\n", "a\nplayground.coco:3: UserWarning: b\n  warnings.warn('b')\n");
    await page.fill("#editor", "f = (.%2==0)\n");
    const warningOutput = await run();
    if (!/^CoconutSyntaxWarning: .*\(line 1\)\n  f = \(\.%2==0\)\n/.test(warningOutput)) {
      throw new Error("expected a warning, got: " + JSON.stringify(warningOutput));
    }
    checkEqual("the class of a warning", await page.locator("#output span").first().getAttribute("class"), "warning");

    // the value of an expression at the end is shown, but not None
    await checkRun("5 |> (.+1)", "6\n");
    await checkRun("None", "(no output: print something, or end with an expression, to see its value)\n");
    await checkRun("(1, 2) |> map$(.+1)", "map(<built-in function add>$(?, 1), (1, 2))\n(this is lazy: add '|> list' to see its items, or '$[:10] |> list' if it's infinite)\n");

    // exiting isn't an error, unless it's with an error code
    await checkRun("import sys\nprint(1)\nsys.exit(0)\n", "1\n");
    await checkRun("import sys\nsys.exit(2)\n", "exited with code 2\n", failed);

    // code can wait for things
    await checkRun("import asyncio\nawait asyncio.sleep(0, 'a')\n", "'a'\n");
    await checkRun("import asyncio\nasync def f() = await asyncio.sleep(0, 'a')\nasyncio.run(f())\n", "'a'\n");
    await checkRun("import asyncio\nasync def f() = 1 / 0\nasyncio.run(f())\n", `Traceback (most recent call last):
  File "playground.coco", line 3, in <module>
    asyncio.run(f())
  File "playground.coco", line 2, in f
    async def f() = 1 / 0
ZeroDivisionError: division by zero
`, failed);

    // code can ask for input
    await page.fill("#editor", "name = input('Name? ')\nf'Hi, {name}!' |> print\n");
    await page.click("#run");
    await page.waitForSelector("#output input:focus");
    await page.keyboard.type("Ada");
    await page.keyboard.press("Enter");
    await waitForStatus(/^Done|error/);
    checkEqual("the output of code that asks for input", await page.textContent("#output"), "Name? Ada\nHi, Ada!\n");

    // importing Pyodide's packages loads them (which needs the network)
    if (!localBase) {
      await checkRun("import numpy as np\nnp.array([1, 2]) + 1 |> print\n", "[2 3]\n");
    }
    await checkRun("import nonexistent  # NOQA\n", `Traceback (most recent call last):
  File "playground.coco", line 1, in <module>
    import nonexistent  # NOQA
ModuleNotFoundError: No module named 'nonexistent'
(The playground only has the standard library and the packages that come with Pyodide.)
`, failed);

    // the compiled code can be shown, without running the code again
    await checkRun("5 |> print", "5\n");
    checkEqual("whether compiled code is shown", await page.isVisible("#compiled"), false);
    await page.check("#show-python");
    checkEqual("whether compiled code is shown", await page.isVisible("#compiled"), true);
    checkEqual("the compiled code", await page.textContent("#compiled"), "(print)(5)");
    await page.uncheck("#show-python");

    // code can be stopped, keeping what it's printed (up to a limit, so that it can't slow down the page)
    await page.fill("#editor", "while True: print('spam')\n");
    await page.click("#run");
    await page.waitForFunction(() => /only the first/.test(document.getElementById("output").textContent));
    checkEqual("the button while code is running", await page.textContent("#run"), "Stop");
    await page.click("#run");
    const stoppedOutput = await page.textContent("#output");
    if (!/^(spam\n){20000}\(only the first 100,000 characters.*\)\nStopped\.\n$/.test(stoppedOutput)) {
      throw new Error("unexpected output from stopped code: " + JSON.stringify(stoppedOutput.slice(-200)));
    }
    await page.fill("#editor", "input()\n");
    await page.click("#run");
    await page.waitForSelector("#output input");
    await page.click("#run");
    checkEqual("the output after stopping code that's asked for input", await page.textContent("#output"), "Stopped.\n");
    checkEqual("how many inputs are left", await page.locator("#output input").count(), 0);
    await checkRun("1", "1\n");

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

// The Coconut website's playground and small conveniences.

(function () {
  "use strict";

  // makes a button copy what getText returns, showing that it was copied on the button
  function makeCopyButton(button, getText, copied) {
    var label = button.textContent;
    function show(text) {
      button.textContent = text;
      setTimeout(function () { button.textContent = label; }, 1500);
    }
    button.addEventListener("click", function () {
      navigator.clipboard.writeText(getText()).then(function () { show(copied); }, function () { show("Couldn't copy"); });
    });
  }

  document.querySelectorAll("[data-copy]").forEach(function (button) {
    makeCopyButton(button, function () { return document.getElementById(button.dataset.copy).textContent; }, "Copied!");
  });

  var editor = document.getElementById("editor");
  var editorLines = document.getElementById("editor-lines");
  var results = document.getElementById("results");
  var output = document.getElementById("output");
  var compiled = document.getElementById("compiled");
  var runButton = document.getElementById("run");
  var statusLine = document.getElementById("status");
  var showPython = document.getElementById("show-python");
  var select = document.getElementById("example-select");
  var examples = JSON.parse(document.getElementById("examples-data").textContent) || {};

  // ---------------------------------------------------------------- highlighting

  var editorHighlight = document.getElementById("editor-highlight");
  var highlighter = null;
  try {
    highlighter = window.makeCoconutHighlighter(JSON.parse(document.getElementById("highlight-data").textContent));
  } catch (err) {
    // (without highlighting, the editor still works, showing the textarea's own text)
    console.error("couldn't set up highlighting:", err);
  }

  function updateHighlight() {
    editorLines.textContent = editor.value.split("\n").map(function (_, i) { return i + 1; }).join("\n");
    if (highlighter) {
      // (the newline gives a final empty line something to take up a line with, as in the textarea)
      editorHighlight.innerHTML = highlighter.highlight(editor.value) + "\n";
    }
    syncScroll();
  }

  function syncScroll() {
    editorHighlight.style.transform = "translate(" + -editor.scrollLeft + "px, " + -editor.scrollTop + "px)";
    editorLines.style.transform = "translateY(" + -editor.scrollTop + "px)";
  }

  editor.addEventListener("scroll", syncScroll);

  // ---------------------------------------------------------------- examples

  // the visitor's own code: once they edit an example, it becomes a new item in the menu, so that looking at another
  // example doesn't lose it (it's also kept in the tab's storage, for when they come back from e.g. reading the docs)
  var ownCode = [];
  var defaultCode = editor.value.replace(/^\n/, "");

  function addOption(value, title) {
    var option = document.createElement("option");
    option.value = value;
    option.textContent = title;
    select.appendChild(option);
  }

  // adds code to the menu, returning the name to load it by
  function addOwnCode(title, code) {
    var name = "own-" + ownCode.length;
    ownCode.push({ title: title, code: code });
    addOption(name, title);
    return name;
  }

  function getOwnCode(name) {
    return name.indexOf("own-") === 0 ? ownCode[name.slice("own-".length)] : null;
  }

  function saveOwnCode() {
    try {
      sessionStorage.setItem("playground", JSON.stringify({ ownCode: ownCode, selected: select.value }));
    } catch (err) { /* (storage can be full or turned off) */ }
  }

  function loadExample(name) {
    stopRunning();
    editor.value = !name ? defaultCode : (getOwnCode(name) || examples[name]).code;
    updateHighlight();
    editor.scrollTop = editor.scrollLeft = 0;
    select.value = name;
    saveOwnCode();
    clearResults();
  }

  editor.addEventListener("input", function () {
    updateHighlight();
    clearLink();
    var own = getOwnCode(select.value);
    if (own) {
      own.code = editor.value;
    } else {
      select.value = addOwnCode("Your code" + (ownCode.length ? " " + (ownCode.length + 1) : ""), editor.value);
    }
    saveOwnCode();
  });

  select.addEventListener("change", function () {
    clearLink();
    loadExample(select.value);
  });

  document.querySelectorAll(".try-it").forEach(function (button) {
    button.addEventListener("click", function () {
      clearLink();
      loadExample(button.dataset.example);
      document.getElementById("playground").scrollIntoView({ behavior: "smooth" });
      run();
    });
  });

  // links to code are to #code= and then the code's UTF-8, in URL-safe base64

  makeCopyButton(document.getElementById("share"), function () {
    var bytes = Array.from(new TextEncoder().encode(editor.value), function (byte) { return String.fromCharCode(byte); });
    history.replaceState(null, "", "#code=" + btoa(bytes.join("")).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, ""));
    return location.href;
  }, "Link copied!");

  // once the editor has something else in it, reloading the page mustn't bring back what the link was to
  function clearLink() {
    if (location.hash.indexOf("#code=") === 0) {
      history.replaceState(null, "", "#playground");
    }
  }

  function loadSharedCode() {
    if (location.hash.indexOf("#code=") !== 0) {
      return;
    }
    var code;
    try {
      var bytes = atob(location.hash.slice("#code=".length).replace(/-/g, "+").replace(/_/g, "/"));
      code = new TextDecoder().decode(Uint8Array.from(bytes, function (char) { return char.charCodeAt(0); }));
    } catch (err) {
      showOutput("error", "The link to this code is broken.");
      return;
    }
    // (reloading the page mustn't add it again)
    var index = ownCode.findIndex(function (own) { return own.code === code; });
    loadExample(index === -1 ? addOwnCode("Shared code", code) : "own-" + index);
    document.getElementById("playground").scrollIntoView();
  }

  // ---------------------------------------------------------------- editor

  // (Tab indents, so pressing Escape first makes it move the focus instead, for those who use only the keyboard)
  var tabMovesFocus = false;

  editor.addEventListener("keydown", function (event) {
    var start = editor.selectionStart;
    var end = editor.selectionEnd;
    var before = editor.value.slice(0, start);
    var line = before.slice(before.lastIndexOf("\n") + 1);
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      run();
    } else if (event.key === "Escape") {
      tabMovesFocus = true;
      return;
    } else if (event.key === "Tab" && !tabMovesFocus) {
      event.preventDefault();
      if (event.shiftKey || start !== end) {
        indentLines(start - line.length, end, event.shiftKey);
      } else {
        replaceText(start, end, "    ");
      }
    } else if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      // keep the current line's indentation, indenting after a line that starts a block or that isn't finished
      var code = line.replace(/\s*(#[^'"]*)?$/, "");
      var indent = line.match(/^\s*/)[0];
      if (/[:([{]$|(^|[^=!<>])=$/.test(code)) {
        indent += "    ";
      }
      event.preventDefault();
      replaceText(start, end, "\n" + indent);
    } else if (event.key === "Backspace" && start === end && /^( {4})+$/.test(line)) {
      event.preventDefault();
      replaceText(start - 4, end, "");
    }
    if (event.key !== "Shift") {
      tabMovesFocus = false;
    }
  });

  function replaceText(start, end, text) {
    editor.setSelectionRange(start, end);
    // (unlike setRangeText, this can be undone with Ctrl+Z, but not every browser supports it)
    if (!document.execCommand(text ? "insertText" : "delete", false, text)) {
      editor.setRangeText(text, start, end, "end");
      editor.dispatchEvent(new Event("input"));
    }
  }

  function indentLines(start, end, dedent) {
    var selected = editor.selectionStart !== editor.selectionEnd;
    var old = editor.value.slice(start, end);
    var text = dedent ? old.replace(/^ {1,4}/gm, "") : old.replace(/^(?=.)/gm, "    ");
    if (text !== old) {
      replaceText(start, end, text);
      if (selected) {
        editor.setSelectionRange(start, start + text.length);
      }
    }
  }

  // ---------------------------------------------------------------- running

  var worker = null;
  var ready = false;
  var nextId = 0;
  var runningId = null;
  var queuedRun = false;
  var stopTimer = null;
  var RUN_TIMEOUT_MS = 30000;

  function setStatus(text, isError) {
    statusLine.textContent = text;
    statusLine.classList.toggle("error", !!isError);
  }

  function startWorker() {
    if (worker) {
      return;
    }
    ready = false;
    worker = new Worker("scripts/playground-worker.js", { type: "module" });
    worker.onerror = function (event) {
      loadingFailed(event.message);
    };
    worker.onmessage = function (event) {
      var message = event.data;
      if (message.type === "status") {
        setStatus(message.text + (queuedRun ? " Then your code will run." : ""));
      } else if (message.type === "ready") {
        ready = true;
        setStatus("Ready: Coconut v" + message.version + " running in your browser.");
        if (queuedRun) {
          run();
        }
      } else if (message.type === "failed") {
        loadingFailed(message.error);
      } else if (message.id === runningId) {
        handleRunMessage(message);
      }
    };
  }

  function loadingFailed(error) {
    stopWorker();
    queuedRun = false;
    // (the last line of a Python error says what went wrong)
    var reason = (error || "").trim().split("\n").pop().replace(/\.$/, "");
    console.error(error);
    setStatus("Couldn't load Python" + (reason ? ": " + reason : "") + ". Press Run to try again.", true);
  }

  function stopWorker() {
    if (worker) {
      worker.terminate();
      worker = null;
      ready = false;
    }
  }

  function run() {
    if (runningId !== null) {
      return;
    }
    queuedRun = !ready;
    if (queuedRun) {
      if (worker) {
        setStatus("Your code will run once Python has loaded.");
      }
      startWorker();
      return;
    }
    runningId = nextId++;
    runButton.textContent = "Stop";
    clearResults();
    worker.postMessage({ type: "run", id: runningId, code: editor.value });
    setRunning();
  }

  function setRunning() {
    setStatus("Running...");
    clearTimeout(stopTimer);
    stopTimer = setTimeout(function () {
      // probably an infinite loop
      stopRunning("Stopped after " + (RUN_TIMEOUT_MS / 1000) + " seconds.");
    }, RUN_TIMEOUT_MS);
  }

  // when code is waiting for something else, rather than running
  function setWaiting(text) {
    setStatus(text);
    clearTimeout(stopTimer);
  }

  function handleRunMessage(message) {
    if (message.type === "output" && message.kind === "python") {
      showCompiled(message.text);
    } else if (message.type === "output") {
      showOutput(message.kind, message.text);
    } else if (message.type === "loading") {
      setWaiting(message.text + "...");
    } else if (message.type === "loaded") {
      setRunning();
    } else if (message.type === "input") {
      askForInput();
    } else if (message.type === "result") {
      flushOutput();
      if (message.ok && !output.textContent) {
        showOutput("note", "(no output: print something, or end with an expression, to see its value)");
      }
      finishRunning();
      setStatus(message.ok ? "Done." : "Finished with an error.", !message.ok);
    } else if (message.type === "crashed") {
      stopRunning("Python crashed: " + message.error);
    }
  }

  function finishRunning() {
    clearTimeout(stopTimer);
    runningId = null;
    runButton.textContent = "Run";
    var input = output.querySelector("input");
    if (input) {
      input.remove();
    }
    flushOutput();
    showResults();
  }

  // stops the code that's running, which takes starting over with a fresh Python
  function stopRunning(reason) {
    if (runningId === null) {
      return;
    }
    if (reason) {
      showOutput("error", reason);
    }
    finishRunning();
    stopWorker();
    setStatus("Restarting Python...");
    startWorker();
  }

  runButton.addEventListener("click", function () {
    if (runningId === null) {
      run();
    } else {
      stopRunning("Stopped.");
    }
  });

  // ---------------------------------------------------------------- results

  function clearResults() {
    newOutput = [];
    output.textContent = "";
    compiled.textContent = "";
    updateCompiled();
  }

  function updateCompiled() {
    compiled.parentNode.hidden = !(showPython.checked && compiled.textContent);
  }

  showPython.addEventListener("change", function () {
    updateCompiled();
    if (showPython.checked && !compiled.textContent) {
      run();
    }
  });

  function showCompiled(text) {
    if (highlighter) {
      compiled.innerHTML = highlighter.highlight(text);
    } else {
      compiled.textContent = text;
    }
    updateCompiled();
  }

  // (code can print a lot, so what it prints is only added to the page once per frame)
  var newOutput = [];

  function showOutput(kind, text) {
    if (!newOutput.length) {
      requestAnimationFrame(flushOutput);
    }
    newOutput.push([kind, text]);
  }

  function flushOutput() {
    if (!newOutput.length) {
      return;
    }
    // (the compiled code, if it's shown, comes after the output)
    var atEnd = compiled.parentNode.hidden && results.scrollTop + results.clientHeight >= results.scrollHeight - 5;
    var spans = [];
    var text = output.textContent;
    newOutput.forEach(function (item) {
      var kind = item[0];
      var newText = item[1];
      if (kind === "warning" || kind === "error" || kind === "note") {
        // (what the code printed before this might not end with a newline)
        newText = (/[^\n]$/.test(text) ? "\n" : "") + newText.replace(/\n*$/, "\n");
      }
      if (!spans.length || spans[spans.length - 1].kind !== kind) {
        spans.push({ kind: kind, text: "" });
      }
      spans[spans.length - 1].text += newText;
      text = newText;
    });
    newOutput = [];
    spans.forEach(function (item) {
      var span = document.createElement("span");
      span.className = item.kind;
      span.textContent = item.text;
      output.appendChild(span);
    });
    if (atEnd) {
      results.scrollTop = results.scrollHeight;
    }
  }

  // shows the results, if they're below the editor (as they are on a phone)
  function showResults() {
    if (results.offsetTop > editor.parentNode.offsetTop) {
      results.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function askForInput() {
    var input = document.createElement("input");
    input.setAttribute("aria-label", "Input for your code");
    input.autocapitalize = "off";
    input.autocomplete = "off";
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        input.remove();
        showOutput("stdin", input.value + "\n");
        flushOutput();
        setRunning();
        worker.postMessage({ type: "input", text: input.value });
      }
    });
    flushOutput();
    output.appendChild(input);
    setWaiting("Waiting for input: type it in the output, then press Enter.");
    showResults();
    input.focus();
  }

  // ---------------------------------------------------------------- loading

  addOption("", "Welcome");
  Object.keys(examples).forEach(function (name) { addOption(name, examples[name].title); });

  var saved = null;
  try {
    saved = JSON.parse(sessionStorage.getItem("playground"));
  } catch (err) { /* (storage can be turned off) */ }
  if (saved) {
    saved.ownCode.forEach(function (own) { addOwnCode(own.title, own.code); });
  }
  loadExample(saved && getOwnCode(saved.selected) ? saved.selected : "");
  loadSharedCode();
  window.addEventListener("hashchange", loadSharedCode);
  if (highlighter) {
    editor.parentNode.classList.add("highlighted");
  }

  // only download Python once someone scrolls to the playground
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries, observer) {
      if (entries.some(function (entry) { return entry.isIntersecting; })) {
        observer.disconnect();
        startWorker();
      }
    }, { rootMargin: "200px" }).observe(document.getElementById("playground"));
  } else {
    startWorker();
  }
  editor.addEventListener("focus", startWorker);
})();

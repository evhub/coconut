// The Coconut website's playground and small conveniences.

(function () {
  "use strict";

  // copy buttons
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var text = document.getElementById(button.dataset.copy).textContent;
      navigator.clipboard.writeText(text).then(function () {
        var old = button.textContent;
        button.textContent = "Copied!";
        setTimeout(function () { button.textContent = old; }, 1500);
      });
    });
  });

  var editor = document.getElementById("editor");
  var output = document.getElementById("output");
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
    if (!highlighter) {
      return;
    }
    // (the newline gives a final empty line something to take up a line with, as in the textarea)
    editorHighlight.innerHTML = highlighter.highlight(editor.value) + "\n";
    syncScroll();
  }

  function syncScroll() {
    editorHighlight.style.transform = "translate(" + -editor.scrollLeft + "px, " + -editor.scrollTop + "px)";
  }

  editor.addEventListener("input", updateHighlight);
  editor.addEventListener("scroll", syncScroll);

  // ---------------------------------------------------------------- examples

  var defaultOption = document.createElement("option");
  defaultOption.value = "";
  defaultOption.textContent = "Welcome";
  select.appendChild(defaultOption);
  var defaultCode = editor.value.replace(/^\n/, "");
  editor.value = defaultCode;
  updateHighlight();
  if (highlighter) {
    editor.parentNode.classList.add("highlighted");
  }
  Object.keys(examples).forEach(function (name) {
    var option = document.createElement("option");
    option.value = name;
    option.textContent = examples[name].title;
    select.appendChild(option);
  });

  function loadExample(name) {
    editor.value = name ? examples[name].code : defaultCode;
    updateHighlight();
    select.value = name;
    output.textContent = "";
  }

  select.addEventListener("change", function () { loadExample(select.value); });

  document.querySelectorAll(".try-it").forEach(function (button) {
    button.addEventListener("click", function () {
      loadExample(button.dataset.example);
      document.getElementById("playground").scrollIntoView({ behavior: "smooth" });
      startWorker();
      run();
    });
  });

  // ---------------------------------------------------------------- editor

  editor.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      run();
    } else if (event.key === "Tab" && !event.shiftKey) {
      event.preventDefault();
      insertText("    ");
    } else if (event.key === "Enter" && !event.shiftKey) {
      // keep the current line's indentation, indenting after a ':'
      var before = editor.value.slice(0, editor.selectionStart);
      var line = before.slice(before.lastIndexOf("\n") + 1);
      var indent = line.match(/^\s*/)[0];
      if (/:\s*$/.test(line)) {
        indent += "    ";
      }
      event.preventDefault();
      insertText("\n" + indent);
    }
  });

  function insertText(text) {
    var start = editor.selectionStart;
    var end = editor.selectionEnd;
    editor.setRangeText(text, start, end, "end");
    updateHighlight();
  }

  // ---------------------------------------------------------------- running

  var worker = null;
  var ready = false;
  var nextId = 0;
  var pendingId = null;
  var pendingTimer = null;
  var queuedRun = false;
  var RUN_TIMEOUT_MS = 15000;

  function setStatus(text, isError) {
    statusLine.textContent = text;
    statusLine.classList.toggle("error", !!isError);
  }

  function startWorker() {
    if (worker) {
      return;
    }
    ready = false;
    runButton.disabled = true;
    worker = new Worker("scripts/playground-worker.js", { type: "module" });
    worker.onerror = function (event) {
      setStatus("Couldn't load Python" + (event.message ? ": " + event.message.replace(/\.$/, "") : "") + ". Try reloading the page.", true);
    };
    worker.onmessage = function (event) {
      var message = event.data;
      if (message.type === "status") {
        setStatus(message.text);
      } else if (message.type === "ready") {
        ready = true;
        runButton.disabled = false;
        setStatus("Ready: Coconut v" + message.version + " running in your browser.");
        if (queuedRun) {
          queuedRun = false;
          run();
        }
      } else if (message.type === "failed") {
        setStatus("Couldn't load Python: " + message.error, true);
      } else if (message.type === "result" && message.id === pendingId) {
        finishRun(message.result);
      }
    };
  }

  function stopWorker() {
    if (worker) {
      worker.terminate();
      worker = null;
    }
  }

  function run() {
    if (!ready) {
      queuedRun = true;
      startWorker();
      return;
    }
    if (pendingId !== null) {
      return;
    }
    pendingId = nextId++;
    runButton.disabled = true;
    setStatus("Running...");
    output.textContent = "";
    worker.postMessage({ id: pendingId, code: editor.value });
    pendingTimer = setTimeout(function () {
      // probably an infinite loop: start over with a fresh Python
      pendingId = null;
      stopWorker();
      appendOutput("Stopped after " + (RUN_TIMEOUT_MS / 1000) + " seconds.\n", "stderr");
      startWorker();
    }, RUN_TIMEOUT_MS);
  }

  function appendOutput(text, className) {
    var span = document.createElement("span");
    if (className) {
      span.className = className;
    }
    span.textContent = text;
    output.appendChild(span);
  }

  function finishRun(result) {
    clearTimeout(pendingTimer);
    pendingId = null;
    runButton.disabled = false;
    output.textContent = "";
    if (showPython.checked && result.compiled !== null) {
      appendOutput("# compiled Python:\n", "note");
      appendOutput(result.compiled + "\n\n");
      appendOutput("# output:\n", "note");
    }
    appendOutput(result.stdout);
    if (result.error) {
      appendOutput(result.error, "stderr");
    }
    if (!result.stdout && !result.error) {
      appendOutput("(no output)", "note");
    }
    setStatus(result.error ? "Finished with an error." : "Done.", !!result.error);
  }

  runButton.addEventListener("click", run);
  showPython.addEventListener("change", function () {
    if (ready && output.textContent) {
      run();
    }
  });

  // only download Python (~15MB) once someone scrolls to the playground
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

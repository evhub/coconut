// Runs Coconut in the browser: loads Pyodide, installs Coconut from PyPI, then compiles and runs code it's sent (see
// playground.py).
//
// It's sent {type: "run", id, code} to run code and {type: "input", text} to answer an "input" message, and sends:
// - {type: "status", text}: what it's doing while loading
// - {type: "ready", version} once it can run code, or {type: "failed", error} if it couldn't load
// - {type: "output", id, kind, text}: something to show, where kind is "python" for the compiled code, "stdout", "stderr",
//   "warning", "error", or "note"
// - {type: "loading", id, text} and {type: "loaded", id} when it starts and finishes downloading packages the code imports
// - {type: "input", id} when the code asks for a line of input
// - {type: "result", id, ok} once the code has finished, or {type: "crashed", id, error} if Python itself crashed

// (this is a module worker, since Pyodide doesn't support classic workers)
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

// (coconut-develop works too)
const coconutPackage = "coconut";

let currentId = null;
let resolveInput = null;

function send(type, data) {
  self.postMessage(Object.assign({ type: type, id: currentId }, data));
}

const ready = (async () => {
  send("status", { text: "Loading Python (about 10 MB the first time)..." });
  const source = fetch(new URL("playground.py", import.meta.url)).then((response) => response.text());
  const pyodide = await loadPyodide({ packages: ["micropip", "typing-extensions", "pygments", "prompt-toolkit"] });
  send("status", { text: "Installing Coconut..." });
  // Coconut uses its faster parser, cPyparsing, if there's a wheel of the version it needs for this Pyodide,
  //  and otherwise pure-Python pyparsing 2.4.7
  await pyodide.runPythonAsync(`
import os, micropip
from importlib.metadata import requires
await micropip.install("${coconutPackage}", deps=False)
try:
    await micropip.install([req.split(";")[0] for req in requires("${coconutPackage}") if req.startswith("cPyparsing")])
    import cPyparsing
except Exception:
    await micropip.install("pyparsing==2.4.7")
    os.environ["COCONUT_PURE_PYTHON"] = "TRUE"
`);
  send("status", { text: "Preparing the compiler..." });
  pyodide.runPython(`
import operator

# Pyodide crashes when garbage collection finds an operator.methodcaller in a reference cycle
#  (which Coconut's .method(args) sections compile to), so this replaces it with the pure-Python version
class methodcaller:
    """Return a callable object that calls the given method on its operand."""
    __slots__ = ("_name", "_args", "_kwargs")

    def __init__(self, name, /, *args, **kwargs):
        if not isinstance(name, str):
            raise TypeError("method name must be a string")
        self._name = name
        self._args = args
        self._kwargs = kwargs

    def __call__(self, obj):
        return getattr(obj, self._name)(*self._args, **self._kwargs)

    def __repr__(self):
        args = [repr(self._name)] + [repr(arg) for arg in self._args] + ["%s=%r" % kv for kv in self._kwargs.items()]
        return "operator.methodcaller(%s)" % ", ".join(args)

    def __reduce__(self):
        if not self._kwargs:
            return self.__class__, (self._name,) + self._args
        from functools import partial
        return partial(self.__class__, self._name, **self._kwargs), self._args

methodcaller.__module__ = "operator"
operator.methodcaller = methodcaller
`);
  // what playground.py uses to talk to the page
  pyodide.registerJsModule("playground_page", {
    send: (kind, text) => send("output", { kind: kind, text: text }),
    askForInput: () => new Promise((resolve) => {
      resolveInput = resolve;
      send("input");
    }),
    loadPackages: async (code) => {
      let loading = false;
      try {
        await pyodide.loadPackagesFromImports(code, {
          messageCallback: (text) => {
            loading = true;
            send("loading", { text: text });
          },
        });
      } catch (err) {
        // (importing them will raise an error)
        console.error(err);
      }
      if (loading) {
        send("loaded");
      }
    },
  });
  pyodide.runPython(await source, { filename: "playground.py" });
  send("ready", { version: pyodide.runPython('__import__("coconut.api").api.version("num")') });
  return pyodide.globals.get("run_coconut");
})();

ready.catch((err) => send("failed", { error: String(err && err.message || err) }));

// (Python runs the code in a callback, so when Python itself crashes, the promise for the result doesn't finish)
function checkForCrash(err) {
  if (err && err.pyodide_fatal_error) {
    const reason = err instanceof RangeError ? " (the code probably recurses too deeply)" : "";
    send("crashed", { error: String(err.message || err) + reason });
  }
}

self.addEventListener("error", (event) => checkForCrash(event.error));
self.addEventListener("unhandledrejection", (event) => checkForCrash(event.reason));

self.onmessage = async (event) => {
  const message = event.data;
  if (message.type === "input") {
    resolveInput(message.text);
    return;
  }
  const runCoconut = await ready;
  currentId = message.id;
  send("result", { ok: await runCoconut(message.code) });
};

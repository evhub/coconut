// Runs Coconut in the browser: loads Pyodide, installs Coconut from PyPI, then compiles and runs code it's sent.

// (this is a module worker, since Pyodide doesn't support classic workers)
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

function status(text) {
  self.postMessage({ type: "status", text: text });
}

const ready = (async () => {
  status("Loading Python...");
  const pyodide = await loadPyodide();
  status("Installing Coconut...");
  // Coconut uses its faster parser, cPyparsing, if there's a wheel of it for this Pyodide (having its own name, it doesn't
  //  conflict with the newer pyparsing that Pyodide's packages use), and otherwise pure-Python pyparsing 2.4.7,
  //  which has to be installed before any of Pyodide's packages pull in their own (newer) pyparsing
  await pyodide.loadPackage("micropip");
  await pyodide.runPythonAsync(`
import os, micropip
try:
    await micropip.install("cpyparsing")
    import cPyparsing
except Exception:
    await micropip.install("pyparsing==2.4.7")
    os.environ["COCONUT_PURE_PYTHON"] = "TRUE"
`);
  await pyodide.loadPackage(["setuptools", "typing-extensions", "pygments", "prompt-toolkit"]);
  await pyodide.runPythonAsync('import micropip; await micropip.install("coconut", deps=False)');
  status("Preparing the compiler...");
  pyodide.runPython(`
import sys, io, traceback, operator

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

from coconut.api import parse, setup, version
from coconut.exceptions import CoconutException

setup(target="sys", line_numbers=False)
parse("")  # builds the grammar now, rather than on the first run

HEADER_END = "# Compiled Coconut: "

def run_coconut(code):
    try:
        compiled = parse(code, "exec")
    except CoconutException as err:
        return {"compiled": None, "stdout": "", "error": str(err)}
    python = compiled.split(HEADER_END, 1)[-1].split("\\n", 2)[-1] if HEADER_END in compiled else compiled
    out = io.StringIO()
    old = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = out
    error = None
    try:
        exec(compiled, {"__name__": "__main__"})
    except BaseException:
        error = traceback.format_exc()
    finally:
        sys.stdout, sys.stderr = old
    return {"compiled": python.strip("\\n"), "stdout": out.getvalue(), "error": error}
`);
  const coconutVersion = pyodide.runPython("version('num')");
  self.postMessage({ type: "ready", version: coconutVersion });
  return pyodide;
})();

ready.catch((err) => {
  self.postMessage({ type: "failed", error: String(err && err.message || err) });
});

self.onmessage = async (event) => {
  const { id, code } = event.data;
  const pyodide = await ready;
  const runCoconut = pyodide.globals.get("run_coconut");
  const result = runCoconut(code).toJs({ dict_converter: Object.fromEntries });
  runCoconut.destroy();
  self.postMessage({ type: "result", id: id, result: result });
};

// Checks that Coconut installs and works in the browser's Python, Pyodide (WebAssembly), using Node.
//
// Usage: node --experimental-wasm-jspi pyodide_test.mjs <directory with Coconut's wheel> [<directory of compiled tests to run>]
// (needs the pyodide npm package; make test-pyodide does all of this)
//
// The wheel is installed with micropip, as on a web page, which checks that all of Coconut's requirements
// can be installed there, then the compiler and the features that work differently without processes and
// threads are tried out, both with cPyparsing installed first, as the docs recommend (which needs a Pyodide
// that cPyparsing has a wheel for), and with just Coconut's requirements, which install pure-Python pyparsing.
// If given, the compiled tests (coconut/tests/dest) are then run too, which have to have been compiled by the
// Python version that Pyodide runs. Running an asyncio event loop, as the compiled tests do, needs WebAssembly
// stack switching, which is what the flag turns on in Node 22.

import { loadPyodide } from "pyodide";
import fs from "fs";
import path from "path";

const [wheelDir, testsDir] = process.argv.slice(2);
if (!wheelDir) {
  console.error("usage: node pyodide_test.mjs <directory with Coconut's wheel> [<directory of compiled tests>]");
  process.exit(2);
}
const wheelName = fs.readdirSync(wheelDir).find((name) => /^coconut.*\.whl$/.test(name));
if (!wheelName) {
  console.error("no Coconut wheel found in " + wheelDir);
  process.exit(2);
}

async function setUpPyodide(useCPyparsing) {
  const pyodide = await loadPyodide();
  await pyodide.loadPackage("micropip");
  pyodide.FS.mkdirTree("/wheels");
  pyodide.FS.writeFile("/wheels/" + wheelName, fs.readFileSync(path.join(wheelDir, wheelName)));
  pyodide.globals.set("coconut_wheel", "emfs:/wheels/" + wheelName);
  pyodide.globals.set("use_cpyparsing", useCPyparsing);
  return pyodide;
}

const compilerTest = `
import asyncio
import gc
import os
import sys
import operator

import micropip

async def install(package, tries=4):
    for tries_left in reversed(range(tries)):
        try:
            return await micropip.install(package)
        except Exception as err:
            # (which is also what happens when a single request to PyPI fails)
            if not tries_left:
                raise
            print("Trying to install", package, "again after", repr(err))
            await asyncio.sleep(5)

if use_cpyparsing:
    await install("cpyparsing")
await install(coconut_wheel)

from coconut.api import cmd, coconut_eval, coconut_exec, parse, setup, version
from coconut._pyparsing import CPYPARSING, PYPARSING_INFO
print("Python", sys.version.split()[0], "on", sys.platform, "with Coconut", version("num"), "using", PYPARSING_INFO)
assert sys.platform == "emscripten", sys.platform
assert CPYPARSING == use_cpyparsing, PYPARSING_INFO
setup(target="sys")

# compiling and running code
namespace = {"__name__": "__main__"}
coconut_exec('''
data Point(x, y)
match def dist(Point(x, y)) = (x**2 + y**2)**0.5
dists = [Point(3, 4), Point(6, 8)] |> map$(dist) |> list
''', namespace)
assert namespace["dists"] == [5.0, 10.0], namespace["dists"]
assert coconut_eval("range(10) |> filter$(x => x % 2 == 0) |> map$(.**2) |> sum") == 120
assert "print" in parse("1 |> print", "block")

# method implicit partials in a reference cycle that gets garbage collected, which crashes
#  WebAssembly builds of Python 3.13.0-3.14.7 if they're the built-in operator.methodcaller
coconut_exec('''
calls = [.upper(), .split(","), .format(1, x=2)]
calls.append(calls)
assert calls[0]("a") == "A" and calls[1]("a,b") == ["a", "b"] and calls[2]("{} {x}") == "1 2"
del calls
''', {})
gc.collect()
if (3, 13) <= sys.version_info < (3, 14, 8):
    assert hasattr(operator.methodcaller.__call__, "__code__"), operator.methodcaller

# there are no processes or threads, so these run in the calling thread
#  (including for functions that can't be pickled or found by a worker process)
coconut_exec('''
def double(x) = x * 2
assert process_map(double, range(4)) |> list == [0, 2, 4, 6]
assert process_map(x => x + 1, [1, 2]) |> list == [2, 3]
assert thread_map((+), [1, 2], [10, 20]) |> list == [11, 22]
with process_map.multiple_sequential_calls(max_workers=2):
    assert process_map(abs, [-1, -2], stream=True) |> list == [1, 2]
assert collectby.using_threads(len, ["a", "bb", "c"]) |> dict == {1: ["a", "c"], 2: ["bb"]}
assert mapreduce.using_processes(x => (x % 2, x), range(6), reduce_func=(+)) == {0: 6, 1: 9}
async def async_double(x) = x * 2
async def use_async_map() = await async_map(async_double, [1, 2, 3])
''', namespace)
assert await namespace["use_async_map"]() == [2, 4, 6]

# compiling files (which normally uses multiple processes) and importing the result
os.makedirs("/project/src")
with open("/project/src/__init__.coco", "w") as init_file:
    init_file.write("")
with open("/project/src/first.coco", "w") as first_file:
    first_file.write("def add_one(x) = x |> (.+1)\\n")
with open("/project/src/second.coco", "w") as second_file:
    second_file.write("from .first import add_one\\nvalue = add_one(1)\\n")
cmd(["/project/src", "/project/compiled", "--quiet", "--jobs", "2"])
assert sorted(os.listdir("/project/compiled")) == ["__coconut__.py", "__init__.py", "first.py", "second.py"], os.listdir("/project/compiled")
sys.path.insert(0, "/project")
import compiled.second
assert compiled.second.value == 2

# automatic compilation
with open("/project/auto_compiled.coco", "w") as auto_file:
    auto_file.write("value = [1, 2] |> map$(.*2) |> list\\n")
import coconut.api
import auto_compiled
assert auto_compiled.value == [2, 4]

print("<success>")
`;

const runCompiledTests = `
import runpy
import sys
sys.path.insert(0, "/compiled_tests")
sys.argv = ["/compiled_tests/runner.py"]
runpy.run_path("/compiled_tests/runner.py", run_name="__main__")
`;

try {
  // (first with cPyparsing, then with pure-Python pyparsing, in which the compiled tests are run too)
  await (await setUpPyodide(true)).runPythonAsync(compilerTest);
  const pyodide = await setUpPyodide(false);
  await pyodide.runPythonAsync(compilerTest);
  if (testsDir) {
    // (the tests' runner uses pytest, which comes with Pyodide)
    await pyodide.loadPackage("pytest");
    pyodide.FS.mkdirTree("/compiled_tests");
    pyodide.FS.mount(pyodide.FS.filesystems.NODEFS, { root: path.resolve(testsDir) }, "/compiled_tests");
    await pyodide.runPythonAsync(runCompiledTests);
  }
} catch (err) {
  console.error(String(err));
  process.exit(1);
}
// (exit explicitly, since Pyodide's event loop can keep Node alive)
process.exit(0);

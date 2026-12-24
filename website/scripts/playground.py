"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Compiles and runs Coconut code in the browser for the website's playground.

playground-worker.js runs this in Pyodide, giving it the playground_page module, whose functions send things to the page.
"""

import ast
import inspect
import io
import linecache
import os
import sys
import traceback
import types
import warnings
from collections.abc import Iterable, Iterator

import coconut
from coconut.api import collect_warnings, get_state, setup
from coconut.command.util import ignoring_compile_warnings
from coconut.tracebacks import get_coconut_source_line, line_number_comment_regex, register_coconut_source

import playground_page
from pyodide.ffi import run_sync

# what tracebacks call the code in the editor, and the names that its compiled code and the header are run under
SOURCE_NAME = "playground.coco"
COMPILED_NAME = "<compiled playground.coco>"
HEADER_NAME = "<Coconut header>"

# how many characters a run can print
MAX_OUTPUT = 100000

# how many calls tracebacks show at most at their start and at their end
MAX_CALLS = 10


class Stream(io.TextIOBase):
    """Base class for what stands in for sys.stdin, sys.stdout, and sys.stderr."""
    encoding = "utf-8"

    def close(self):
        """Does nothing, since the next code that's run needs the stream too (and exit() closes sys.stdin)."""


class Output(Stream):
    """Stands in for sys.stdout or sys.stderr, sending each line that's written to it to the page."""
    chars_left = MAX_OUTPUT  # (shared by stdout and stderr)

    def __init__(self, kind):
        self.kind = kind
        self.unsent = ""

    def writable(self):
        return True

    def write(self, text):
        if not isinstance(text, str):
            raise TypeError("write() argument must be str, not " + type(text).__name__)
        self.unsent += text
        if "\n" in text:
            self.flush()
        return len(text)

    def flush(self):
        text, self.unsent = self.unsent[:Output.chars_left], ""
        if text:
            playground_page.send(self.kind, text)
            Output.chars_left -= len(text)
            if not Output.chars_left:
                playground_page.send("note", "(only the first {:,} characters that are printed are shown)".format(MAX_OUTPUT))


class Input(Stream):
    """Stands in for sys.stdin, asking for each line on the page."""

    def readable(self):
        return True

    def readline(self, size=-1):
        flush_output()
        return run_sync(playground_page.askForInput()) + "\n"


def flush_output():
    """Send anything that was printed without a newline at the end to the page."""
    for stream in streams[1:]:
        stream.flush()


class ShortStack(traceback.StackSummary):
    """The calls in a traceback, only showing the first and last ones if there are a lot of them (e.g. in a RecursionError)."""

    def format(self, **kwargs):
        calls = super().format(**kwargs)
        if len(calls) > 2 * MAX_CALLS:
            calls[MAX_CALLS:-MAX_CALLS] = ["  [{} more calls]\n".format(len(calls) - 2 * MAX_CALLS)]
        return calls


def get_source_line(compiled_ln):
    """Get (line number, line) for where in the Coconut code the given line of the compiled code came from."""
    # (a line without a line number is in a statement with a multi-line string in it, which has one on its last line)
    for ln in range(compiled_ln, len(linecache.getlines(COMPILED_NAME)) + 1):
        source_info = get_coconut_source_line(COMPILED_NAME, ln)
        if source_info is not None:
            _, source_ln, source_line = source_info
            return source_ln, source_line or ""
    return None


def is_internal(filename):
    """Whether the given file is part of Coconut, Pyodide, or the playground, rather than of the code being run."""
    return filename in (HEADER_NAME, run_coconut.__code__.co_filename) or filename.startswith(os.path.dirname(coconut.__file__)) or "/pyodide/" in filename


def show_coconut_source(traceback_exc):
    """Make a TracebackException show the Coconut code that compiled code came from, without anything internal."""
    frames = []
    for frame in traceback_exc.stack:
        if frame.filename == COMPILED_NAME:
            source_info = get_source_line(frame.lineno or 1)
            if source_info is not None:
                name = "<lambda>" if frame.name.startswith("_coconut_lambda_") else frame.name
                frames.append(traceback.FrameSummary(SOURCE_NAME, source_info[0], name, line=source_info[1]))
        elif not is_internal(frame.filename):
            frames.append(frame)
    traceback_exc.stack = ShortStack(frames)
    for other_exc in [traceback_exc.__cause__, traceback_exc.__context__] + (traceback_exc.exceptions or []):
        if other_exc is not None:
            show_coconut_source(other_exc)


def format_error(err):
    """Format an error that was raised by running code."""
    traceback_exc = traceback.TracebackException.from_exception(err)
    show_coconut_source(traceback_exc)
    error = "".join(traceback_exc.format())
    if isinstance(err, ModuleNotFoundError):
        error += "(The playground only has the standard library and the packages that come with Pyodide.)\n"
    elif isinstance(err, RuntimeError) and "stack switching" in str(err):
        # (they need JavaScript Promise Integration, which older browsers don't have)
        error += "(input() and asyncio.run() don't work in this browser, but 'await main()' does.)\n"
    return error


def show_warning(message, category, filename, lineno, file=None, line=None):
    """Version of warnings.showwarning that shows warnings from running code on the page."""
    source_info = get_source_line(lineno) if filename == COMPILED_NAME else None
    if source_info is not None:
        filename, (lineno, line) = SOURCE_NAME, source_info
    if is_internal(filename):
        warning = category.__name__ + ": " + str(message)
    else:
        warning = warnings.formatwarning(message, category, filename, lineno, line)
    flush_output()
    playground_page.send("warning", warning)


def compile_coconut(code):
    """Compile Coconut code, returning the compiled Python, or None if there's an error in it."""
    compiled = error = None
    with collect_warnings() as found_warnings:
        try:
            compiled = compiler.parse_block(code, python_check=True)
        except Exception as err:  # (normally a CoconutException)
            error = err
    for warning in found_warnings:
        playground_page.send("warning", type(warning).__name__ + ": " + str(warning))
    if error is not None:
        playground_page.send("error", type(error).__name__ + ": " + str(error))
        return None
    lines = [line_number_comment_regex.sub("", line).rstrip() for line in compiled.split("\n")]
    playground_page.send("python", "\n".join(lines).strip("\n"))
    return compiled


def is_lazy(value):
    """Whether the given value is an iterator, or one of Coconut's lazy iterables."""
    cls = type(value)
    is_coconut_iterable = header_vars.get(cls.__name__) is cls and cls.__module__ == "__main__" and isinstance(value, Iterable)
    return isinstance(value, Iterator) or is_coconut_iterable and cls.__name__ != "multiset"


async def run_compiled(compiled, main_vars):
    """Run compiled Coconut code, returning the value of the expression it ends with, if any, as in a notebook."""
    # (lets tracebacks look up lines of the compiled code)
    linecache.cache[COMPILED_NAME] = (len(compiled), None, compiled.splitlines(True), COMPILED_NAME)
    with ignoring_compile_warnings():
        body = ast.parse(compiled, COMPILED_NAME)
        last = ast.Expression(body.body.pop().value) if body.body and isinstance(body.body[-1], ast.Expr) else None
        code_objects = [
            compile(part, COMPILED_NAME, mode, flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
            for part, mode in [(body, "exec"), (last, "eval")] if part is not None
        ]
    for code_object in code_objects:
        result = eval(code_object, main_vars)
        if code_object.co_flags & inspect.CO_COROUTINE:
            result = await result
    return result


async def run_coconut(code):
    """Compile and run Coconut code, sending its output to the page, and returning whether it worked."""
    compiled = compile_coconut(code)
    if compiled is None:
        return False
    register_coconut_source(COMPILED_NAME, source=code, source_path=SOURCE_NAME)
    # (loads any of Pyodide's packages that the code imports)
    await playground_page.loadPackages(compiled)

    # the code runs in a real __main__ module, so that e.g. pickling what's defined in it works
    main = types.ModuleType("__main__")
    main.__dict__.update(header_vars)
    old_streams, old_main = (sys.stdin, sys.stdout, sys.stderr), sys.modules["__main__"]
    Output.chars_left = MAX_OUTPUT
    sys.stdin, sys.stdout, sys.stderr = streams
    sys.modules["__main__"] = main
    try:
        result = await run_compiled(compiled, main.__dict__)
        if result is not None:
            print(repr(result))
            if is_lazy(result):
                playground_page.send("note", "(this is lazy: add '|> list' to see its items, or '$[:10] |> list' if it's infinite)")
        error = None
    except SystemExit as err:
        if not err.code:
            error = None
        elif isinstance(err.code, int):
            error = "exited with code {}".format(err.code)
        else:
            error = str(err.code)
    except BaseException as err:
        error = format_error(err)
    finally:
        flush_output()
        sys.stdin, sys.stdout, sys.stderr = old_streams
        sys.modules["__main__"] = old_main
    if error is not None:
        playground_page.send("error", error)
    return error is None


streams = Input(), Output("stdout"), Output("stderr")
warnings.showwarning = show_warning
# (Pyodide's asyncio.run prints errors with sys.excepthook, as well as raising them)
sys.excepthook = lambda *exc_info: None
# (by default, matplotlib uses a backend that needs the page, which a worker can't use)
os.environ["MPLBACKEND"] = "agg"

setup(target="sys", line_numbers=True)
compiler = get_state(False).comp
compiler.warm_up()

# running the header once here, rather than each time code is run, makes running code a lot faster
header_vars = {"__name__": "__main__"}
exec(compile(compiler.getheader("code"), HEADER_NAME, "exec"), header_vars)

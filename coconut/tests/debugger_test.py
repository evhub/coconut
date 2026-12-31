#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Tests for the Coconut debugger (coconut.debugger), in pdb and in debugpy.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

import pytest

from coconut.constants import CPYTHON, WINDOWS
from coconut.debugger import get_source_file, is_internal_frame
from coconut.integrations import is_coconut_header_frame
from coconut.util import univ_open

try:
    import debugpy  # noqa: F401
except Exception:  # (older versions of debugpy can fail to be imported on newer versions of Python)
    HAS_DEBUGPY = False
else:
    HAS_DEBUGPY = CPYTHON

# -----------------------------------------------------------------------------------------------------------------------
# CODE:
# -----------------------------------------------------------------------------------------------------------------------

# whether each line of an expression that does something has a line number of its own, rather than that of its statement
has_expr_line_numbers = CPYTHON and sys.version_info >= (3, 8)
needs_expr_line_numbers = pytest.mark.skipif(not has_expr_line_numbers, reason="needs CPython 3.8+")

# (the tests below refer to the line numbers in all of these)

helper_code = '''"""Imported by main.coco."""

def shout(text) = text.upper() + "!"

class Greeter:
    def greet(self, name):
        greeting = "hello " + name
        return greeting |> shout
'''

main_code = '''import sys
from helper import Greeter

data Shape
data Circle(r) from Shape
data Rect(w, h) from Shape

case def area:
    case(Circle(r)) =
        3 * r ** 2
    case(Rect(w, h)):
        size = w * h
        return size

shapes = [Circle(1), Rect(2, 3), Rect(3, 4)]
total = (
    shapes
    |> map$(area)
    |> map$(.*2)
    |> iter |> sum
)
[first] + rest = shapes
case total:  # NOQA
    case 0:
        print("zero")
    case 42:
        print("forty-two")
    case _ if total > 0:
        print("other")
print("after the cases")

text = """multi
line"""; num_lines = len(text.splitlines())
print(Greeter().greet("world"), num_lines)

def countdown(n):
    if n == 0:
        return "liftoff"
    return other(n - 1)

def other(n):
    return countdown(n)

result = countdown(3)
print(result, sys.argv[1:])
'''

# (iter keeps the maps here and above from being turned into comprehensions, unlike the ones in this)
eager_calls_code = '''def double(x) =
    x * 2

def main(xs):
    ys = (
        xs
        |> map$(x => double(x))
        |> filter$(. > 2)
        |> list
    )
    total = (
        ys
        |> map$(1 / .)
        |> sum
    )
    return ys, total

print(main([1, 2]))
'''

failing_code = '''from helper import shout

def inverses(xs) = (
    xs
    |> map$(1 / .)
    |> iter |> list
)

def main(xs):
    """Fails if there's a 0 in xs."""
    num_xs = len(xs)
    return inverses(xs)

print(shout("ok"))
main([1, 0])
'''

# (with --no-tco)
failing_traceback = [
    ("failing.coco", "15", "<module>", "main([1, 0])"),
    ("failing.coco", "12", "main", "return inverses(xs)"),
    ("failing.coco", "6", "inverses", "|> iter |> list"),
]

breakpoint_code = '''from coconut.debugger import set_trace, post_mortem

def f(x):
    breakpoint()
    y = (x
        |> (.+1)
        |> (.*2))
    set_trace("the header")
    return y

print(f(1))
try:
    f("a")
except TypeError:
    post_mortem()
print("done")
'''

package_main_code = '''from .helper import shout

print(
    "a"
    |> shout
)
'''

set_trace_code = '''from coconut.debugger import set_trace

def f(x):
    set_trace()
    y = (x
        |> (.+1)
        |> (.*2))
    return y

print("f:", f(1))
'''

multi_line_code = '''def area((w, h)) = w * h

report = [
    area((1, 2)),
    # (this only makes a function)
    [area$((3, 4)), "constant"],
    {
        "nested": area(
            (5, 6)
        ),
    },
    " text "
    .strip()
    .upper(),
    [
        num + 1
        for num in range(2)
        if area((num, 1)) > 0
    ],
]
double = (
    x =>
    area((x, 2))
)
if (
    report
    and len(report) == 5
):
    print(
        "doubled:",
        double(3),
    )
'''

patterns_code = '''match def scale(x, by=2) =
    result = x * by
    result

print(scale(x=3))
print(scale(3, by=4))
'''

pattern_methods_code = '''class Square:
    match def __init__(self, int(side)):
        self.side = side

    @classmethod
    match def of(cls, int(side)) =
        square = cls(side)
        square

    def __repr__(self) = "Square"

print(Square.of(3))
'''

multi_line_params_code = '''match def area(
    int(width),
    int(height) = 2,
) =
    result = width * height
    result

print(area(3))
print(area(3, "4"))
'''

# (with short names, since pdb cuts return values short at 20 characters on Python 2)
tail_calls_code = '''def g(0) = 0
addpattern def g(n) = call(g, n - 1)

def call(func, arg) = func(arg)

class Counter:
    def count(self, n) = call(self.f, n)
    def f(self, n) = g(n)

print(Counter().count(1))
'''

replaces_import_code = '''from textwrap import dedent, fill
print(dedent("  1"))
def dedent(x) =
    x + 1
print(dedent(1))
class Page:
    def fill(self) = self
'''

generators_code = '''def numbers():
    yield 1
    yield 2

def delegating():
    yield from numbers()

def outer():
    xs = sum(delegating())
    ys = list(delegating())
    yield xs, ys
    yield 3

print(list(outer()))
'''

coroutines_code = '''import asyncio

async def increment(n):
    await asyncio.sleep(0)
    return n + 1

async def main():
    x = await increment(1)
    y = await increment(x)
    return x * y

print(asyncio.run(main()))
'''

except_guard_code = '''def handle(err):
    try:
        raise err
    except KeyError:
        return "missing"
    except ValueError as err if err.args[0] > 5:
        return "big"
    except (ValueError, TypeError) as err if (
        err.args[0] > 1
    ):
        return "small"

print(handle(ValueError(3)))
'''

# (fakes a version of debugpy whose internals aren't what we expect them to be)
unsupported_debugpy_code = '''
import sys
import types

class FilesFiltering(object):
    def _get_library_roots(self):
        return []
    def set_library_roots(self, roots):
        pass

class Debugger(object):
    if sys.argv.pop() == "changed-params":
        _files_filtering = FilesFiltering()
        def get_use_libraries_filter(self):
            return True
        def set_use_libraries_filter(self, use_libraries_filter):
            pass

class PyDevdAPI(object):
    def add_breakpoint(self, py_db, path, line):
        print("added breakpoint", line)

class FrameVariable(object):
    def _group_entries(self, entries):
        return entries

def fake_module(name, **attrs):
    module = sys.modules[name] = types.ModuleType(name)
    module.__dict__.update(attrs)
    parent = name.rpartition(".")[0]
    if parent:
        setattr(sys.modules[parent], name.rpartition(".")[-1], module)

fake_debugger = Debugger()
fake_module("pydevd")
fake_module("_pydevd_bundle")
fake_module("_pydevd_bundle.pydevd_constants", get_global_debugger=lambda: fake_debugger)
fake_module("_pydevd_bundle.pydevd_vars", compile_as_eval=None, _compile_as_exec=None)
fake_module("_pydevd_bundle.pydevd_api", PyDevdAPI=PyDevdAPI)
fake_module("_pydevd_bundle.pydevd_suspended_frames", _FrameVariable=FrameVariable)

from coconut import debugger
retcode = debugger.main(sys.argv[1:])
PyDevdAPI().add_breakpoint(fake_debugger, "helper.coco", 3)
sys.exit(retcode)
'''

# (whether set_trace and breakpoint stop at the call itself rather than on the line after it)
stops_at_set_trace = sys.version_info >= (3, 13)

all_code = {
    "helper.coco": helper_code,
    "main.coco": main_code,
    "eager_calls.coco": eager_calls_code,
    "failing.coco": failing_code,
    "breakpoints.coco": breakpoint_code,
    "set_trace.coco": set_trace_code,
    "multi_line.coco": multi_line_code,
    "patterns.coco": patterns_code,
    "pattern_methods.coco": pattern_methods_code,
    "multi_line_params.coco": multi_line_params_code,
    "except_guards.coco": except_guard_code,
    "generators.coco": generators_code,
    "coroutines.coco": coroutines_code,
    "tail_calls.coco": tail_calls_code,
    "replaces_import.coco": replaces_import_code,
}

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

debugger_cmd = [sys.executable, "-m", "coconut.debugger"]
timeout = 300


@pytest.fixture
def code_dir():
    """A temporary directory with the files in all_code in it."""
    temp_dir = os.path.realpath(tempfile.mkdtemp())
    try:
        for name, code in all_code.items():
            with univ_open(os.path.join(temp_dir, name), "w") as opened:
                opened.write(code)
        yield temp_dir
    finally:
        # (on Windows, this fails until the process that debugpy starts, which takes a moment to notice that we're done, exits)
        for attempts_left in reversed(range(100 if WINDOWS else 1)):
            try:
                shutil.rmtree(temp_dir)
                break
            except OSError:
                if not attempts_left:
                    raise
                time.sleep(0.1)


@contextlib.contextmanager
def killing_after_timeout(proc):
    """Kill the given process if it's still running after the timeout, or after a with block on this."""
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def run_cmd(cmd, cwd, stdin="", expected_retcode=0):
    """Run the given command and get its output (stdout and stderr together)."""
    env = os.environ.copy()
    env[py_str("PYTHONIOENCODING")] = py_str("utf-8")
    proc = subprocess.Popen(
        [py_str(arg) for arg in cmd],
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    with killing_after_timeout(proc):
        output = proc.communicate(stdin.encode("utf-8"))[0].decode("utf-8").replace("\r\n", "\n")
    assert proc.returncode == expected_retcode, output
    return output


def get_traceback(output):
    """Get (filename, line number, function, source line) for each entry of the traceback in the given output."""
    entries = re.findall(r'File ".*?([^/\\"]+)", line (\d+), in (\S+)\n +(.*)', output)
    # (PyPy's functools.partial, which compiled code uses, is written in Python, so PyPy shows it in tracebacks, even in Python code)
    return [entry for entry in entries if entry[0] != "_functools.py"]


def debug(args, cwd, steps, cmd=debugger_cmd, expected_retcode=0):
    """Run the given debugger command with the given args, with steps being a list of (pdb command, what its output should contain)
    with None as the first command for what's shown on starting. Returns all of the output."""
    commands = [command for command, _ in steps if command is not None]
    output = run_cmd(cmd + args, cwd, "".join(command + "\n" for command in commands), expected_retcode)
    outputs = output.split("(Pdb) ")
    if steps[0][0] is not None:
        outputs = outputs[1:]
    for i, (command, expected) in enumerate(steps):
        assert i < len(outputs), output
        assert expected in outputs[i], "expected " + repr(expected) + " from " + repr(command) + " in:\n" + output
    # nothing that Coconut generates should ever be shown
    assert "_coconut" not in output.replace("__coconut_cache__", ""), output
    return output


# -----------------------------------------------------------------------------------------------------------------------
# PDB TESTS:
# -----------------------------------------------------------------------------------------------------------------------


def test_breakpoints(code_dir):
    # (each item is only gone through by sum)
    in_total = "20)<module>()\n-> |> iter |> sum" if has_expr_line_numbers else "16)<module>()\n-> total = ("
    debug(["main.coco"], code_dir, [
        (None, "main.coco(1)<module>()\n-> import sys"),
        ("break 16", "main.coco:16"),
        ("break 12", "main.coco:12"),
        ("break 9999", "End of file"),
        ("continue", "main.coco(16)<module>()\n-> total = ("),
        ("continue", "main.coco(12)area()\n-> size = w * h"),
        ("p h", "3"),
        ("where", "main.coco(" + in_total + "\n> "),
        ("continue", "main.coco(12)area()\n-> size = w * h"),
        ("p h", "4"),
        ("up", "main.coco(" + in_total),
        ("p len(shapes)", "3"),
        ("list", " 20  ->\t    |> iter |> sum" if has_expr_line_numbers else " 16 B->\ttotal = ("),
        ("clear 1 2", ""),
        # (after a multi-line string)
        ("tbreak 34", "main.coco:34"),
        ("continue", "main.coco(34)<module>()\n-> print(Greeter()"),
        ("quit", ""),
    ])


@needs_expr_line_numbers
def test_breakpoints_in_expressions(code_dir):
    debug(["multi_line.coco"], code_dir, [
        # (anything that doesn't do anything itself goes with what comes before it)
        ("break 3", "multi_line.coco:3"),
        ("break 4", "multi_line.coco:4"),
        ("break 7", "multi_line.coco:6"),
        ("break 9", "multi_line.coco:8"),
        ("break 13", "multi_line.coco:13"),
        ("tbreak 18", "multi_line.coco:18"),
        ("break 23", "multi_line.coco:23"),
        ("break 27", "multi_line.coco:27"),
        ("break 31", "multi_line.coco:31"),
        ("continue", "multi_line.coco(3)<module>()\n-> report = ["),
        ("continue", "multi_line.coco(4)<module>()\n-> area((1, 2)),"),
        ("continue", "multi_line.coco(6)<module>()\n-> [area$((3, 4)), \"constant\"],"),
        ("continue", "multi_line.coco(8)<module>()\n-> \"nested\": area("),
        ("continue", "multi_line.coco(13)<module>()\n-> .strip()"),
        ("continue", "multi_line.coco(18)"),
        ("p num", "0"),
        ("continue", "multi_line.coco(27)<module>()\n-> and len(report) == 5"),
        ("continue", "multi_line.coco(31)<module>()\n-> double(3),"),
        # (inside of the lambda)
        ("continue", "multi_line.coco(23)<lambda>()\n-> area((x, 2))"),
        ("p x", "3"),
        ("continue", "doubled: 6"),
        ("quit", ""),
    ])


@needs_expr_line_numbers
def test_stepping_through_expressions(code_dir):
    debug(["multi_line.coco"], code_dir, [
        ("tbreak 3", "multi_line.coco:3"),
        ("continue", "multi_line.coco(3)<module>()\n-> report = ["),
        ("next", "multi_line.coco(4)<module>()\n-> area((1, 2)),"),
        ("next", "multi_line.coco(6)<module>()\n-> [area$((3, 4)), \"constant\"],"),
        ("next", "multi_line.coco(8)<module>()\n-> \"nested\": area("),
        ("next", "multi_line.coco(13)<module>()\n-> .strip()"),
        ("step", "multi_line.coco(14)<module>()\n-> .upper(),"),
        ("tbreak 21", "multi_line.coco:21"),
        ("continue", "multi_line.coco(21)<module>()\n-> double = ("),
        ("next", "multi_line.coco(25)<module>()\n-> if ("),
        # (before Python 3.12, this goes back to the first line after each part of the condition)
        ("tbreak 27", "multi_line.coco:27"),
        ("next", "multi_line.coco(27)<module>()\n-> and len(report) == 5"),
        ("tbreak 29", "multi_line.coco:29"),
        ("continue", "multi_line.coco(29)<module>()\n-> print("),
        ("next", "multi_line.coco(31)<module>()\n-> double(3),"),
        ("quit", ""),
    ])
    # (a pipeline goes in the order that it's written in)
    debug(["main.coco"], code_dir, [
        ("tbreak 16", "main.coco:16"),
        ("continue", "main.coco(16)<module>()\n-> total = ("),
        ("next", "main.coco(18)<module>()\n-> |> map$(area)"),
        ("next", "main.coco(19)<module>()\n-> |> map$(.*2)"),
        ("next", "main.coco(20)<module>()\n-> |> iter |> sum"),
        ("next", "main.coco(22)<module>()\n-> [first] + rest = shapes"),
        ("quit", ""),
    ])
    # (even when it's all that a function returns)
    debug(["failing.coco"], code_dir, [
        ("tbreak 15", "failing.coco:15"),
        ("continue", "failing.coco(15)<module>()\n-> main([1, 0])"),
        ("tbreak inverses", "failing.coco:"),
        ("continue", "failing.coco(5)inverses()\n-> |> map$(1 / .)"),
        ("next", "failing.coco(6)inverses()\n-> |> iter |> list"),
        ("next", "ZeroDivisionError"),
        ("quit", ""),
    ])


@needs_expr_line_numbers
def test_eager_calls(code_dir):
    debug(["eager_calls.coco"], code_dir, [
        ("tbreak 2", "eager_calls.coco:2"),
        ("continue", "eager_calls.coco(2)double()\n-> x * 2"),
        ("up", "eager_calls.coco(7)"),
        # (Python 3.12 itself loses the variables of comprehensions that aren't in a function when they're debugged)
        # (generator expressions are functions of their own, and so are list comprehensions before Python 3.12)
        ("break 13", "eager_calls.coco:13"),
        ("continue", "eager_calls.coco(13)main()\n-> |> map$(1 / .)"),
        ("continue", "eager_calls.coco(13)<genexpr>()\n-> |> map$(1 / .)"),
        ("up", "eager_calls.coco(14)main()\n-> |> sum"),
        ("clear 2", ""),
        ("continue", "([4], 0.25)"),
        ("quit", ""),
    ])


def test_lines_with_code(code_dir):
    lines = get_source_file(os.path.join(code_dir, "main.coco")).lines
    source_lines = main_code.splitlines()
    assert all(ln <= len(source_lines) and source_lines[ln - 1] for ln in lines), sorted(lines)
    # (the only things that aren't statements of their own are in total, the blocks of a match, and the string)
    assert {1, 2, 4, 5, 6, 8, 9, 10, 11, 12, 13, 15, 16, 22, 23, 30, 33, 45} <= lines, sorted(lines)


def test_odd_module_names():
    # code can set __name__ to anything, which shouldn't break debugging it or showing its tracebacks
    for module_name in ("some_module", b"some_module", 5, None):
        namespace = {"sys": sys, "__name__": module_name}
        exec("frame = sys._getframe()", namespace)
        assert not is_internal_frame(namespace["frame"]), module_name
        assert not is_coconut_header_frame(namespace["frame"]), module_name


def test_breakpoints_on_functions(code_dir):
    debug(["main.coco"], code_dir, [
        ("break area", "main.coco:8"),
        ("tbreak helper:Greeter.greet", "helper.coco:6"),
        ("continue", "main.coco(8)area()\n-> case def area:"),
        ("args", "(Circle(r=1),)"),
        ("clear 1", ""),
        ("continue", "helper.coco(7)greet()\n-> greeting = "),
        ("args", "name = 'world'" if not PY2 else "name = "),
        ("up", "main.coco(34)<module>()\n-> print(Greeter()"),
        ("tbreak shapes", "***"),
        ("quit", ""),
    ])


def test_arguments_of_pattern_matching_functions(code_dir):
    debug(["patterns.coco"], code_dir, [
        ("break scale", "patterns.coco:1"),
        ("continue", "patterns.coco(1)scale()\n-> match def scale(x, by=2) ="),
        ("args", "*args = ()\n**kwargs = {'x': 3}" if not PY2 else "*args = ()\n**kwargs = {"),
        ("continue", "patterns.coco(1)scale()\n-> match def scale(x, by=2) ="),
        ("args", "*args = (3,)\n**kwargs = {'by': 4}" if not PY2 else "*args = (3,)\n**kwargs = {"),
        ("tbreak 3", "patterns.coco:3"),
        ("continue", "patterns.coco(3)scale()\n-> result"),
        ("p result", "12"),
        ("quit", ""),
    ])
    # (methods have a parameter other than *args for their first argument, which goes with the others, even before the function has
    #  put it there itself, and which is only shown once)
    class_repr = "<class '__main__.Square'>"
    debug(["pattern_methods.coco"], code_dir, [
        ("tbreak 12", "pattern_methods.coco:12"),
        ("continue", "pattern_methods.coco(12)<module>()"),
        ("break 6", "pattern_methods.coco:6"),
        ("break 2", "pattern_methods.coco:2"),
        ("tbreak 8", "pattern_methods.coco:8"),
        ("continue", "pattern_methods.coco(6)of()\n-> match def of(cls, int(side)) ="),
        ("args", "*args = (" + class_repr + ", 3)\n**kwargs = {}"),
        ("continue", "pattern_methods.coco(2)__init__()\n-> match def __init__(self, int(side)):"),
        ("args", "*args = (Square, 3)\n**kwargs = {}"),
        ("continue", "pattern_methods.coco(8)of()\n-> square"),
        ("args", "*args = (" + class_repr + ", 3)\n**kwargs = {}"),
        ("quit", ""),
    ])


def test_multi_line_parameters(code_dir):
    debug(["multi_line_params.coco"], code_dir, [
        ("break area", "multi_line_params.coco:1"),
        ("continue", "multi_line_params.coco(1)area()\n-> match def area("),
        # (the lines that the parameters are on aren't lines to step through)
        ("next", "multi_line_params.coco(5)area()\n-> result = width * height"),
        ("continue", "multi_line_params.coco(1)area()\n-> match def area("),
        # (but the line of the one that didn't match is where the error is, as long as line numbers can go down again after it)
        ("continue", "multi_line_params.coco(3)area()\n-> int(height) = 2," if not PY2 else "multi_line_params.coco(1)area()\n-> match def area("),
        ("quit", ""),
    ])


def test_stepping(code_dir):
    debug(["main.coco"], code_dir, [
        (None, "main.coco(1)<module>()\n-> import sys"),
        ("next", "main.coco(2)<module>()\n-> from helper import Greeter"),
        ("next", "main.coco(4)<module>()\n-> data Shape"),
        ("next", "main.coco(5)<module>()\n-> data Circle(r) from Shape"),
        ("next", "main.coco(6)<module>()\n-> data Rect(w, h) from Shape"),
        ("next", "main.coco(8)<module>()\n-> case def area:"),
        ("next", "main.coco(15)<module>()\n-> shapes = "),
        ("next", "main.coco(16)<module>()\n-> total = ("),
        ("tbreak 22", "main.coco:22"),
        # (each of these is a single step, however many lines of Python it's compiled to)
        ("continue", "main.coco(22)<module>()\n-> [first] + rest = shapes"),
        ("next", "main.coco(23)<module>()\n-> case total:"),
        ("p rest", "[Rect(w=2, h=3), Rect(w=3, h=4)]"),
        ("next", "main.coco(24)<module>()\n-> case 0:"),
        ("next", "main.coco(26)<module>()\n-> case 42:"),
        ("next", "main.coco(27)<module>()\n-> print(\"forty-two\")"),
        # (this doesn't go to the case after the one that matched)
        ("next", "main.coco(30)<module>()\n-> print(\"after the cases\")"),
        ("next", "main.coco(32)<module>()\n-> text = \"\"\"multi"),
        ("next", "main.coco(33)<module>()\n-> line\"\"\"; num_lines = "),
        ("next", "main.coco(34)<module>()\n-> print(Greeter()"),
        ("p num_lines", "2"),
        ("next", "HELLO WORLD! 2\n> "),
        ("next", "main.coco(41)<module>()\n-> def other(n):"),
        ("step", "main.coco(44)<module>()\n-> result = countdown(3)"),
        ("quit", ""),
    ])


def test_stepping_into_functions(code_dir):
    # (pdb shows paths in lowercase on Windows)
    debug(["main.coco"], code_dir, [
        ("tbreak 16", "main.coco:16"),
        ("continue", "main.coco(16)<module>()"),
    ] + [
        ("tbreak 20", "main.coco:20"),
        ("continue", "main.coco(20)<module>()\n-> |> iter |> sum"),
    ] * has_expr_line_numbers + [
        # (this skips the code of map and |>)
        ("step", "--Call--\n> " + os.path.normcase(os.path.join(code_dir, "main.coco")) + "(8)area()\n-> case def area:"),
        ("tbreak 10", "main.coco:10"),
        ("continue", "main.coco(10)area()\n-> 3 * r ** 2"),
        ("next", "--Return--\n> " + os.path.normcase(os.path.join(code_dir, "main.coco")) + "(10)area()->3\n"),
        ("tbreak 13", "main.coco:13"),
        ("continue", "main.coco(13)area()\n-> return size"),
        ("quit", ""),
    ])


def test_stepping_through_except_guards(code_dir):
    debug(["except_guards.coco"], code_dir, [
        ("tbreak 4", "except_guards.coco:4"),
        ("continue", "except_guards.coco(4)handle()\n-> except KeyError:"),
        ("next", "except_guards.coco(6)handle()\n-> except ValueError as err if err.args[0] > 5:"),
        ("next", "except_guards.coco(8)handle()\n-> except (ValueError, TypeError) as err if ("),
    ] + [
        # (guards are compiled to comprehensions, which are functions of their own before Python 3.12)
        ("next", "except_guards.coco(9)handle()\n-> err.args[0] > 1"),
        ("next", "except_guards.coco(8)handle()\n-> except (ValueError, TypeError) as err if ("),
    ] * (has_expr_line_numbers and sys.version_info >= (3, 12)) + [
        ("next", "except_guards.coco(11)handle()\n-> return \"small\""),
        ("quit", ""),
    ])


def test_stepping_over_generators(code_dir):
    # (when there's a breakpoint in the file, pdb stops in delegating here, since numbers finishing gives it a StopIteration)
    debug(["generators.coco"], code_dir, [
        ("break 9", "generators.coco:9"),
        ("continue", "generators.coco(9)outer()\n-> xs = sum(delegating())"),
        ("next", "generators.coco(10)outer()\n-> ys = list(delegating())"),
        ("next", "generators.coco(11)outer()\n-> yield xs, ys"),
        # (Python 2's pdb stops at what a generator yields as if the generator returned it)
        ("next", "generators.coco(12)outer()\n-> yield 3" if not PY2 else "--Return--\n"),
        ("quit", ""),
    ])


@pytest.mark.skipif(not CPYTHON or sys.version_info < (3, 7), reason="needs CPython 3.7+")
def test_stepping_over_coroutines(code_dir):
    output = debug(["coroutines.coco"], code_dir, [
        ("break 8", "coroutines.coco:8"),
        ("continue", "coroutines.coco(8)main()\n-> x = await increment(1)"),
        # (pdb stops in increment here, once it's done waiting for asyncio.sleep)
        ("next", "coroutines.coco(9)main()\n-> y = await increment(x)"),
        ("next", "coroutines.coco(10)main()\n-> return x * y"),
        ("quit", ""),
    ])
    assert "StopIteration" not in output, output
    # once what's being stepped through finishes, it still goes to what was waiting for it
    debug(["coroutines.coco"], code_dir, [
        ("break 5", "coroutines.coco:5"),
        ("continue", "coroutines.coco(5)increment()\n-> return n + 1"),
        ("next", "coroutines.coco(8)main()\n-> x = await increment(1)"),
        ("quit", ""),
    ])


def test_tail_calls(code_dir):
    debug(["main.coco"], code_dir, [
        ("break 37", "main.coco:37"),
        ("continue", "main.coco(37)countdown()\n-> if n == 0:"),
        ("clear 1", ""),
        ("next", "main.coco(39)countdown()\n-> return other(n - 1)"),
        ("step", "main.coco(41)other()\n-> def other(n):"),
        ("args", "n = 2"),
        # (this runs everything that other calls, since other has already returned by the time that it's called)
        ("tbreak 42", "main.coco:42"),
        ("continue", "main.coco(42)other()\n-> return countdown(n)"),
        ("next", "main.coco(45)<module>()\n-> print(result, sys.argv[1:])"),
        ("p result", "liftoff"),
        ("tbreak 41", "main.coco:41"),
        ("quit", ""),
    ])


def test_break_function_replacing_import(code_dir):
    debug(["replaces_import.coco"], code_dir, [
        ("next", "replaces_import.coco(2)"),
        ("break dedent", "replaces_import.coco:3"),  # (not the one that was imported, though it's the only one so far)
        ("break fill", "textwrap.py:"),  # (not the method of the same name)
        ("continue", "replaces_import.coco(4)dedent()\n-> x + 1"),
        ("quit", ""),
    ])


def test_showing_tail_calls(code_dir):
    debug(["tail_calls.coco"], code_dir, [
        ("break call", "tail_calls.coco:4"),
        ("continue", "tail_calls.coco(4)call()\n-> def call(func, arg) = func(arg)"),
        ("return", "tail_calls.coco(4)call()-><tail call of f(1)>"),
        ("continue", "tail_calls.coco(4)call()\n-> def call(func, arg) = func(arg)"),
        ("return", "tail_calls.coco(4)call()-><tail call of g(0)>"),
        ("quit", ""),
    ])


def test_running_coconut(code_dir):
    debug(["main.coco"], code_dir, [
        ("break 13, size |> (.== 12)", "main.coco:13"),
        ("continue", "main.coco(13)area()\n-> return size"),
        ("p size |> (.+1)", "13"),
        ("p [1, 2] |> map$((x) => x + size) |> list", "[13, 14]"),
        ("doubled = [w, h] |> map$(.*2) |> list", ""),
        ("p doubled", "[6, 8]"),
        ("[a, b] = doubled", ""),
        ("p a - b", "-2"),
        ("a |> print", "6"),
        ("p doubled |> undefined_name", "NameError"),
        ("p size |>", "*** Coconut"),
        ("p w = 5", "***"),
        ("p w", "3"),
        ("break 9, size |>", "*** Invalid condition size |>"),
        ("condition 1 size |> (.== 6)", "New condition set for breakpoint 1." if not PY2 else ""),
        ("break", "stop only if size |> (.== 6)"),
        ("quit", ""),
    ])


@pytest.mark.skipif(PY2, reason="pdb only has these commands on Python 3")
def test_showing_source(code_dir):
    output = debug(["main.coco"], code_dir, [
        ("break 12", "main.coco:12"),
        ("continue", "main.coco(12)area()\n-> size = w * h"),
        ("longlist", "  8  \tcase def area:"),
        ("source area", " 10  \t        3 * r ** 2"),
        ("display h |> (.+1)", "4"),
        ("quit", ""),
    ])
    assert " 13  \t        return size" in output and "shapes =" not in output, output


def test_post_mortem(code_dir):
    output = debug(["failing.coco"], code_dir, [
        ("continue", "Uncaught exception. Entering post mortem debugging"),
        ("p xs", "[1, 0]"),
        ("up", "failing.coco(12)main()\n-> return inverses(xs)"),
        ("p num_xs |> (.*2)", "4"),
        ("quit", ""),
    ], cmd=debugger_cmd + ["--no-tco"])
    # (this only has Coconut code in it)
    assert "OK!\nTraceback (most recent call last):\n" in output, output
    assert get_traceback(output) == failing_traceback, output
    assert "ZeroDivisionError" in output, output


def test_calling_the_debugger(code_dir):
    first_stop = "breakpoints.coco(4)f()\n-> breakpoint()" if stops_at_set_trace else "breakpoints.coco(5)f()\n-> y = (x"
    debug(["breakpoints.coco"], code_dir, [
        ("continue", first_stop),
        ("p x", "1"),
        ("continue", "the header\n> "),
        ("p y", "4"),
        ("continue", "4\n> "),
        ("p x", "a"),
        ("continue", "breakpoints.coco(5)f()\n-> y = (x"),
        ("p x + '|>'", "a|>"),
        ("up", "breakpoints.coco(13)<module>()\n-> f("),
        ("quit", ""),
    ])


def test_set_trace_without_debugging(code_dir):
    # (without the debugger, the compiled file is what's run, so it's shown along with the Coconut source that it came from)
    output = debug(["set_trace.coco"], code_dir, [
        (None, 'set_trace.coco", line ' + ("4:\n      set_trace()" if stops_at_set_trace else "5")),
        ("p x |> (.+1)", "2"),
        ("return", "--Return--"),
        ("continue", "f: 4"),
    ], cmd=[sys.executable, "-m", "coconut", "--quiet", "--run"])
    assert "set_trace.py(" in output, output


def test_pm(code_dir):
    # (this is how the interpreter runs what's typed into it)
    code = """
from coconut.command.util import Runner
runner = Runner()
runner.run("def inverse(x): return 1 / x")
runner.run("inverse(0)")
runner.run("from coconut.debugger import pm")
runner.run("pm()")
"""
    debug([code], code_dir, [
        (None, "ZeroDivisionError"),
        ("p x |> (.+1)", "1"),
        ("up", ""),
        ("p x", "NameError"),
        ("quit", ""),
    ], cmd=[sys.executable, "-c"])


def test_modules_and_compiled_files(code_dir):
    src_dir = os.path.join(code_dir, "src")
    package_dir = os.path.join(src_dir, "pkg")
    os.makedirs(package_dir)
    for name, code in (
        ("__init__.coco", ""),
        ("__main__.coco", package_main_code),
        ("helper.coco", helper_code),
    ):
        with univ_open(os.path.join(package_dir, name), "w") as opened:
            opened.write(code)

    steps = [
        ("tbreak helper.coco:3", "helper.coco:3"),
        ("tbreak 5", "__main__.coco:5" if has_expr_line_numbers else "__main__.coco:3"),
        ("continue", "helper.coco(3)<module>()\n-> def shout(text) = "),
        ("continue", "__main__.coco(5)<module>()\n-> |> shout" if has_expr_line_numbers else "__main__.coco(3)<module>()\n-> print("),
        ("step", "helper.coco(3)shout()\n-> def shout(text) = "),
        ("quit", ""),
    ]
    # (this compiles the package, since it hasn't been compiled yet)
    debug(["-m", "pkg"], src_dir, steps)

    # compiled files are also debugged by the lines of their Coconut source
    run_cmd([sys.executable, "-m", "coconut", "--quiet", "src", "dest"], code_dir)
    debug(["-m", "pkg"], os.path.join(code_dir, "dest"), steps)


def test_running(code_dir):
    output = run_cmd(debugger_cmd + ["--run", "main.coco", "a", "--flag"], code_dir)
    assert output == "forty-two\nafter the cases\nHELLO WORLD! 2\nliftoff " + str([py_str("a"), py_str("--flag")]) + "\n"
    output = run_cmd(debugger_cmd + ["--run", "--no-tco", "failing.coco"], code_dir, expected_retcode=1)
    assert "OK!\nTraceback (most recent call last):\n" in output, output
    assert get_traceback(output) == failing_traceback, output


def test_without_line_numbers(code_dir):
    output = run_cmd(debugger_cmd + ["--no-line-numbers", "patterns.coco"], code_dir, "break 5\nquit\n")
    assert "since it was compiled without line numbers" in output and "patterns.py(" in output, output


def test_errors(code_dir):
    assert "usage: " in run_cmd(debugger_cmd, code_dir, expected_retcode=2)
    assert "usage: " in run_cmd(debugger_cmd + ["--help"], code_dir)
    assert "missing.coco does not exist" in run_cmd(debugger_cmd + ["missing.coco"], code_dir, expected_retcode=1)
    assert "CoconutException: could not find module" in run_cmd(debugger_cmd + ["-m", "missing"], code_dir, expected_retcode=1)
    with univ_open(os.path.join(code_dir, "invalid.coco"), "w") as opened:
        opened.write("x = 1\ny = (\n")
    output = run_cmd(debugger_cmd + ["invalid.coco"], code_dir, expected_retcode=1)
    assert "Error: " in output and "(line 2 in " in output and "Traceback" not in output, output
    # a file that doesn't compile only matters if it's what's being run or something imports it
    package_dir = os.path.join(code_dir, "pkg")
    os.makedirs(package_dir)
    for name, code in (("__init__.coco", ""), ("__main__.coco", "print('ran')\n"), ("invalid.coco", "x = 1\ny = (\n")):
        with univ_open(os.path.join(package_dir, name), "w") as opened:
            opened.write(code)
    for args in ["pkg"], ["-m", "pkg"]:
        assert "ran" in run_cmd(debugger_cmd + args, code_dir, "continue\nquit\n")
    output = run_cmd(debugger_cmd + ["-m", "pkg.invalid"], code_dir, expected_retcode=1)
    # (Python 2's traceback module puts it after the message instead)
    assert ("(invalid.coco, line 2)" if PY2 else "invalid.coco\", line 2") in output and "SyntaxError: " in output and "Traceback" not in output, output


# -----------------------------------------------------------------------------------------------------------------------
# DEBUGPY TESTS:
# -----------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("what_changed", ["everything", "changed-params"])
def test_unsupported_debugpy(code_dir, what_changed):
    # (the program still runs and breakpoints still get to debugpy, with a single warning)
    output = run_cmd([sys.executable, "-c", unsupported_debugpy_code, "--run", "main.coco", "a", what_changed], code_dir)
    assert "HELLO WORLD! 2\nliftoff " + str([py_str("a")]) + "\n" in output, output
    assert "added breakpoint 3\n" in output.replace("('added breakpoint', 3)", "added breakpoint 3"), output
    assert output.count("this version of debugpy isn't fully supported") == 1, output


class DapClient(object):
    """Debugs a command that debugpy runs the way that an editor does, using the Debug Adapter Protocol."""

    def __init__(self, args, cwd):
        with contextlib.closing(socket.socket()) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "debugpy", "--listen", "127.0.0.1:" + str(port), "--wait-for-client"] + args,
            cwd=cwd,
        )
        self.timer = threading.Timer(timeout, self.proc.kill)
        self.timer.start()
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port))
            except (IOError, OSError):
                assert self.proc.poll() is None, "debugpy didn't start"
                time.sleep(0.1)
            else:
                break
        self.sock.settimeout(timeout)
        self.reader = self.sock.makefile("rb")
        self.num_requests = 0
        self.responses = {}
        self.events = []

    def close(self):
        """Stop debugging."""
        self.timer.cancel()
        self.reader.close()
        self.sock.close()
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()

    def send(self, command, **arguments):
        """Send a request, and return its number."""
        self.num_requests += 1
        message = json.dumps({"seq": self.num_requests, "type": "request", "command": command, "arguments": arguments}).encode("utf-8")
        self.sock.sendall("Content-Length: {n}\r\n\r\n".format(n=len(message)).encode("utf-8") + message)
        return self.num_requests

    def receive(self):
        """Receive one message."""
        length = None
        while True:
            line = self.reader.readline().decode("utf-8")
            assert line, "debugpy closed the connection"
            if not line.strip():
                break
            name, _, value = line.partition(":")
            if name.lower() == "content-length":
                length = int(value)
        message = json.loads(self.reader.read(length).decode("utf-8"))
        if message["type"] == "response":
            self.responses[message["request_seq"]] = message
        elif message["type"] == "event":
            self.events.append(message)

    def get_response(self, num):
        """Wait for the response to the request with the given number."""
        while num not in self.responses:
            self.receive()
        response = self.responses.pop(num)
        assert response["success"], response
        return response.get("body")

    def request(self, command, **arguments):
        """Send a request and wait for the response to it."""
        return self.get_response(self.send(command, **arguments))

    def wait_for_event(self, *names):
        """Wait for the next event with one of the given names."""
        while True:
            while self.events:
                event = self.events.pop(0)
                if event["event"] in names:
                    return event
            self.receive()

    def start(self, breakpoints):
        """Start running the program, with the given {path: breakpoints} (as {"line": ..., ...}). Returns the lines they were put on."""
        self.request("initialize", adapterID="debugpy", pathFormat="path", linesStartAt1=True, columnsStartAt1=True)
        attach_num = self.send("attach", name="test", type="debugpy", request="attach")
        self.wait_for_event("initialized")
        lines = [
            [breakpoint_["line"] for breakpoint_ in self.set_breakpoints(path, path_breakpoints) if breakpoint_["verified"]]
            for path, path_breakpoints in breakpoints
        ]
        self.request("setExceptionBreakpoints", filters=["uncaught"])
        self.request("configurationDone")
        self.get_response(attach_num)
        return lines

    def set_breakpoints(self, path, breakpoints):
        """Set all of the breakpoints in the given file."""
        return self.request("setBreakpoints", source={"path": path}, breakpoints=breakpoints)["breakpoints"]

    def run(self, command=None):
        """Run the given command (e.g. "next"), if any, wait for the program to stop, and return its stack as
        [(function, filename, line), ...], or None if it finished instead."""
        if command is not None:
            self.request(command, threadId=self.thread)
        event = self.wait_for_event("stopped", "terminated")
        if event["event"] == "terminated":
            return None
        self.stop_reason = event["body"]["reason"]
        self.thread = event["body"]["threadId"]
        frames = self.request("stackTrace", threadId=self.thread)["stackFrames"]
        self.frame = frames[0]["id"]
        return [(frame["name"], os.path.basename(frame["source"]["path"]), frame["line"]) for frame in frames]

    def evaluate(self, expression, context="watch"):
        """Evaluate the given expression where the program is stopped."""
        return self.request("evaluate", expression=expression, frameId=self.frame, context=context)["result"]

    def get_variables(self):
        """Get the local variables where the program is stopped."""
        scope = self.request("scopes", frameId=self.frame)["scopes"][0]
        return dict(
            (var["name"], var["value"])
            for var in self.request("variables", variablesReference=scope["variablesReference"])["variables"]
        )


@contextlib.contextmanager
def debugpy_client(args, cwd):
    """Get a DapClient for debugging the given args for coconut.debugger, in the given directory."""
    client = DapClient(["-m", "coconut.debugger"] + args, cwd)
    try:
        yield client
    finally:
        client.close()


needs_debugpy = pytest.mark.skipif(not HAS_DEBUGPY, reason="needs debugpy")


@needs_debugpy
def test_debugpy(code_dir):
    main_path = os.path.join(code_dir, "main.coco")
    helper_path = os.path.join(code_dir, "helper.coco")
    with debugpy_client(["--run", main_path], code_dir) as client:
        client.start([
            (main_path, [
                {"line": 19},
                {"line": 10, "condition": "r > 100"},
                {"line": 13, "condition": "size |> (.== 12)"},
            ]),
            (helper_path, [{"line": 8}]),
        ])
        # (the breakpoint is inside of the pipeline)
        assert client.run() == [("<module>", "main.coco", 19 if has_expr_line_numbers else 16)]
        # (this skips Circle(1) and Rect(2, 3) because of the conditions)
        assert client.run("continue") == [("area", "main.coco", 13), ("<module>", "main.coco", 20 if has_expr_line_numbers else 16)]
        # (Coconut's own variables aren't shown)
        assert client.get_variables() == {"*args": "(Rect(w=3, h=4),)", "**kwargs": "{}", "w": "3", "h": "4", "size": "12"}
        assert client.evaluate("[w, h] |> map$(.+size) |> list") == "[15, 16]"
        client.evaluate("doubled = size |> (.*2)", "repl")
        assert client.evaluate("doubled", "repl") == "24"

        breakpoints = client.set_breakpoints(main_path, [{"line": 25}, {"line": 26}, {"line": 45}])
        assert [breakpoint_["line"] for breakpoint_ in breakpoints] == [25, 26, 45]
        assert client.run("continue") == [("<module>", "main.coco", 26)]
        assert client.run("next") == [("<module>", "main.coco", 27)]
        # (this doesn't go to the case after the one that matched)
        assert client.run("next") == [("<module>", "main.coco", 30)]

        # in a module that was imported
        assert client.run("continue") == [("greet", "helper.coco", 8), ("<module>", "main.coco", 34)]
        assert client.evaluate("greeting") == "'hello world'"
        assert client.run("stepOut") == [("<module>", "main.coco", 34)]
        assert client.run("continue") == [("<module>", "main.coco", 45)]
        assert client.run("continue") is None


@needs_debugpy
def test_debugpy_pattern_methods(code_dir):
    path = os.path.join(code_dir, "pattern_methods.coco")
    with debugpy_client(["--run", path], code_dir) as client:
        client.start([(path, [{"line": 3}, {"line": 8}])])
        assert client.run() == [("__init__", "pattern_methods.coco", 3), ("of", "pattern_methods.coco", 7), ("<module>", "pattern_methods.coco", 12)]
        assert client.get_variables() == {"*args": "(Square, 3)", "**kwargs": "{}", "self": "Square", "side": "3"}
        assert client.run("continue")[0] == ("of", "pattern_methods.coco", 8)
        # (the function's own parameter for the class isn't shown)
        assert client.get_variables() == {
            "*args": "(<class '__main__.Square'>, 3)", "**kwargs": "{}", "class variables": "", "side": "3", "square": "Square",
        }


@needs_debugpy
def test_debugpy_exceptions_and_breakpoint(code_dir):
    with debugpy_client(["--run", "--no-tco", "failing.coco"], code_dir) as client:
        client.start([])
        assert client.run() == [("inverses", "failing.coco", 6), ("main", "failing.coco", 12), ("<module>", "failing.coco", 15)]
        assert client.stop_reason == "exception"
        assert client.evaluate("xs") == "[1, 0]"
        assert client.run("continue") is None

    # (without --run, the program is still only run, since debugpy is already debugging it)
    with debugpy_client(["breakpoints.coco"], code_dir) as client:
        client.start([])
        stack = client.run()
        assert stack in ([("f", "breakpoints.coco", ln), ("<module>", "breakpoints.coco", 11)] for ln in (4, 5)), stack
        assert client.evaluate("x |> (.+1)") == "2"

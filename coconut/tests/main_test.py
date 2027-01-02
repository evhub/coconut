#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Claude
License: Apache 2.0
Description: Main Coconut tests.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import unittest
import sys
import errno
import os
import re
import shutil
import functools
import signal
import stat
import subprocess
import tempfile
import threading
import time
import json
from io import StringIO
from contextlib import contextmanager
if sys.version_info >= (3,):
    import queue
else:
    import Queue as queue
if sys.version_info >= (2, 7):
    import importlib
else:
    import imp

import pytest

# (coverage.py only supports plugins with its C tracer)
try:
    from coverage.tracer import CTracer  # NOQA
except ImportError:
    coverage_ctracer_installed = False
else:
    coverage_ctracer_installed = True

from coconut.util import (
    relative_path,
    noop_ctx,
    get_target_info,
    univ_open,
    get_kernel_argv,
    get_kernel_dict,
    update_old_kernel_file,
    get_ai_docs,
    ver_str_to_tuple,
    retry_if_in_use,
)
from coconut._pyparsing import USE_COMPUTATION_GRAPH
from coconut.terminal import (
    logger,
    LoggingStringIO,
)
from coconut.command.util import (
    call_output,
    kill_children,
    reload,
    run_cmd,
    run_file,
    run_until,
)
from coconut.compiler.util import (
    get_psf_target,
)
from coconut.constants import (
    base_stub_dir,
    ai_docs_file,
    ai_docs_newest_python_marker,
    LSP,
    WINDOWS,
    PYPY,
    IPY,
    XONSH,
    MYPY,
    PYRIGHT,
    PY26,
    PY34,
    PY35,
    PY36,
    PY37,
    PY38,
    PY39,
    PY310,
    PY312,
    CPYTHON,
    adaptive_any_of_env_var,
    incremental_parsing_env_var,
    home_env_var,
    pyright_config_file,
    pyright_cache_dir,
    extra_pyright_args,
    reverse_any_of_env_var,
    supported_py2_vers,
    supported_py3_vers,
    coconut_specific_builtins,
    coconut_exceptions,
    magic_methods,
    icoconut_default_kernel_names,
    icoconut_default_kernel_dirs,
    icoconut_custom_kernel_name,
    mypy_err_infixes,
    get_bool_env_var,
    coconut_cache_dir,
    default_use_cache_dir,
    base_dir,
    fixpath,
    info_tabulation,
    papermill_engines,
)

from coconut.api import (
    auto_compilation,
    setup,
)
from coconut.tests.run_without_packages import get_external_modules


# -----------------------------------------------------------------------------------------------------------------------
# SETUP:
# -----------------------------------------------------------------------------------------------------------------------


auto_compilation(False)

logger.verbose = property(lambda self: True, lambda self, value: print("WARNING: ignoring attempt to set logger.verbose = {value}".format(value=value)))

os.environ["PYDEVD_DISABLE_FILE_VALIDATION"] = "1"

# the pytests that these tests start only use the options that the tests give them, whatever the ones for running the tests are
#  (a faulthandler_timeout would even replace the time limit that run_external_tests sets, since there's only one such timer)
os.environ.pop("PYTEST_ADDOPTS", None)

TEST_ALL = get_bool_env_var("COCONUT_TEST_ALL", True)


# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------


default_recursion_limit = "6144"
default_stack_size = "6144"
default_jobs = (
    # (each PyPy process takes much more memory than a CPython one, and using all of the cores ran out of it on GitHub Actions)
    "2" if PYPY
    else None
)


def pexpect(p, out):
    """p.expect(out) with timeout"""
    p.expect(out, timeout=120)


tests_dir = os.path.dirname(os.path.relpath(__file__))
src = os.path.join(tests_dir, "src")
dest = os.path.join(tests_dir, "dest")
additional_dest = os.path.join(tests_dir, "dest", "additional_dest")

src_cache_dir = os.path.join(src, coconut_cache_dir)
cocotest_dir = os.path.join(src, "cocotest")

runnable_coco = os.path.join(src, "runnable.coco")
runnable_py = os.path.join(src, "runnable.py")
runnable_compiled_loc = src_cache_dir if default_use_cache_dir else runnable_py

no_site_packages_coco = os.path.join(src, "no_site_packages.coco")

importable_coco = os.path.join(src, "importable.coco")
importable_py = os.path.join(src, "importable.py")
importable_compiled_loc = src_cache_dir if default_use_cache_dir else importable_py

cpython = os.path.join(os.curdir, "cpython")
pyprover = os.path.join(os.curdir, "pyprover")
prelude = os.path.join(os.curdir, "coconut-prelude")
bbopt = os.path.join(os.curdir, "bbopt")
imp_issue_dir = os.path.join(os.curdir, "coconut-issue")

cpython_git = "https://github.com/python/cpython.git"
cpython_test_dir = os.path.join(cpython, "Lib", "test")

# tests from the newest Python's test suite of Python's syntax and core semantics, which test_cpython compiles
#  as Coconut, to test that Coconut supports the newest Python's syntax: on the newest Python, it also runs them,
#  to test that compiling them as Coconut doesn't change what they do, and on older versions of Python, it
#  checks that they can be backported (except for syntax that requires a newer target)
cpython_test_modules = (
    "test_augassign",
    "test_binop",
    "test_bool",
    "test_class",
    "test_compare",
    "test_coroutines",
    "test_dataclasses",
    "test_decorators",
    "test_descr",
    "test_dict",
    "test_dictcomps",
    "test_except_star",
    "test_exception_group",
    "test_format",
    "test_fstring",
    "test_generators",
    "test_genexps",
    "test_global",
    "test_grammar",
    "test_int",
    "test_iter",
    "test_keywordonlyarg",
    "test_list",
    "test_listcomps",
    "test_long",
    "test_named_expressions",
    "test_opcodes",
    "test_patma",
    "test_peepholer",
    "test_positional_only_arg",
    "test_print",
    "test_property",
    "test_raise",
    "test_scope",
    "test_setcomps",
    "test_slice",
    "test_string",
    "test_string_literals",
    "test_super",
    "test_syntax",
    "test_tuple",
    "test_type_params",
    "test_unpack",
    "test_unpack_ex",
    "test_with",
)

# the parts of CPython's test suite that the tests above use (which aren't compiled as Coconut)
cpython_test_support = (
    "__init__.py",
    "support/",
    "typinganndata/",
    "list_tests.py",
    "mapping_tests.py",
    "seq_tests.py",
)

# tests above that are skipped (by test id prefix), since they test things Coconut intentionally does differently
cpython_tests_not_run = (
    # Coconut's reversed returns a reversible, reiterable view rather than an iterator, and
    #  doesn't look up __reversed__ on the type the way CPython's special method lookup does
    "test.test_descr.ClassPropertiesAndMethods.test_special_method_lookup",
    "test.test_list.ListTest.test_free_after_iterating",
    "test.test_list.ListTest.test_reversed",
    "test.test_tuple.TupleTest.test_free_after_iterating",
    "test.test_tuple.TupleTest.test_reversed_pickle",
    # (iterating over a Coconut reversed object always starts again from the end of the iterable as it is
    #  then, even after next() or after being pickled, which pickles a copy of the iterable it was given)
    "test.test_dict.DictTest.test_reversed",
    "test.test_dict.DictTest.test_reversed_dict_after_clear_and_restore",
    "test.test_dict.DictTest.test_reversed_dict_keys_changed_during_iteration",
    "test.test_dict.DictTest.test_reverseiterator_pickling",
    "test.test_dict.DictTest.test_reverseitemiterator_pickling",
    "test.test_dict.DictTest.test_reversevaluesiterator_pickling",
    # importing typing gives Coconut's version of typing, which uses typing_extensions where possible,
    #  so it isn't the typing module (which dataclasses checks for in string annotations like "typing.ClassVar"),
    #  and some of its contents are typing_extensions' versions (e.g. TypeAliasType, which lacks evaluate_value)
    "test.test_dataclasses.TestStringAnnotations.test_classvar",
    "test.test_type_params.TestEvaluateFunctions.test_general",
    # Coconut's sequence patterns match strings and iterators until Coconut v4 (#911)
    "test.test_patma",
)

# bugs in older versions of CPython's compiler that make valid code from the newest Python's tests fail to compile
#  (other than those that crash it with a SystemError) as (test file, version it was fixed in, error message)
cpython_compiler_bugs = (
    # assignment expressions in comprehensions that assign to mangled names declared global
    ("test_named_expressions.py", (3, 11), "no binding for nonlocal"),
)

# runs the given tests (sys.argv[2:]) other than those whose ids start with the comma-separated prefixes in sys.argv[1]
cpython_test_runner = """
import sys
import unittest
skip_prefixes = tuple(prefix for prefix in sys.argv[1].split(",") if prefix)
def skip_tests(suite):
    kept = []
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            kept.append(skip_tests(test))
        elif not test.id().startswith(skip_prefixes):
            kept.append(test)
    return unittest.TestSuite(kept)
suite = skip_tests(unittest.defaultTestLoader.loadTestsFromNames(sys.argv[2:]))
sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())
"""
pyprover_git = "https://github.com/evhub/pyprover.git"
prelude_git = "https://github.com/evhub/coconut-prelude"
bbopt_git = "https://github.com/evhub/bbopt.git"
imp_issue_git = "https://github.com/evhub/coconut-issue.git"

coconut_snip = "msg = '<success>'; pmsg = print$(msg); `pmsg`"
# (double compiles to more than one line, so the commands after it are on different lines in the compiled code,
#  and the echo at the end of the for block is followed by a dedent)
xonsh_script_snip = """
def double(x) = x * 2
echo @(1 |> double |> str)
for i in range(2):
    echo @(i |> double |> str)
echo done
[1, 2] |> map$(double) |> list |> print
match data Point(int(x), int(y))
def norm(Point(x, y)) = abs(x) + abs(y)
Point(3, -4) |> norm |> print
"""
coverage_snip = """
def safe_div(a, b):
    if b == 0:
        return None
    return a / b

match def fact(0) = 1
addpattern def fact(n is int if n > 0) = n * fact(n - 1)

def unused(x):
    y = (
        x
        |> (.+1)
    )
    return y

def excluded(x):  # pragma: no cover
    return x
"""

coverage_branches_snip = """
def clamp(x):
    if x > 10:
        x = 10
    return x

def describe(p):
    match p:
        case (0, 0):
            return "origin"
        case (x, 0):
            return "x-axis"
        case _:
            return "other"

def total(n, acc=0):
    if n == 0:
        return acc
    return total(n - 1, acc + n)

data Point(x, y)

def get_x(d):
    {"x": x} = d
    return x

def scale(xs, by):
    if (
        by
        and len(xs)
        > 0
    ):
        return (
            xs
            |> map$(
                (x) =>
                    x * by
            )
            |> list
        )
    return xs

match def join(
    str(x),
    {"y": str(y)} or str(y),
    sep="-",
    *,
    end=""
    if sep
) =
    x + sep + y + end
"""

pickle_main_snip = """
import pickle
class PickleMainC:
    pass
assert pickle.loads(pickle.dumps(PickleMainC())).__class__.__name__ == "PickleMainC"
def pickle_main_sq(x) = x * x
assert process_map(pickle_main_sq, range(3)) |> list == [0, 1, 4]
print("<success>")
"""
target_3_snip = "assert super is py_super; print('<success>')"
# (has things that need external packages, but doesn't do anything with them that does)
unneeded_packages_snip = """
data Point(x: int, y: int = 0)

def handle(exc):
    try:
        raise exc
    except ValueError:
        return "value error"
    except ExceptionGroup:
        return "group"

def handle_star(exc):
    handled = "nothing"
    try:
        if exc is not None:
            raise exc
    except* ValueError:
        handled = "value error"
    return handled

def total(xs: int[], f: int -> int = ident) -> (int; str)? =
    (xs |> map$(f) |> sum, "total")

def template(name) = t"Hello, {name}!"

def main():
    assert Point(1) == Point(1, 0)
    assert handle(ValueError()) == "value error"
    assert handle_star(None) == "nothing"
    assert total([1, 2]) == (3, "total")
    assert [1, 2 ;; 3, 4] == [[1, 2], [3, 4]]
    print("<success>")
"""

always_err_strs = (
    "CoconutInternalException",
    "<unprintable",
    "*** glibc detected ***",
    "INTERNAL ERROR",
)
# progress messages like "Compiling         <path> ...", whose paths can contain anything (like coconut-prelude's Control/Exception.coco)
progress_line_starts = tuple(
    label + " " * (info_tabulation - len(label))
    for label in ("Compiling", "Compiled", "Compiled to", "Left unchanged")
)

ignore_error_lines_with = (
    # ignore SyntaxWarnings containing assert_raises or raise
    "raise",
    # ignore type checker errors (which are checked separately with check_type_errors),
    #  both in Pyright's own format and in the file:line: error: format Coconut reports them in
    " - error: ",
    ": error: ",
    # ignore the types that MyPy shows for reveal_type, which can have exceptions in them
    ": note: Revealed type is ",
)

mypy_snip = "a: str = count()[0]"

repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
tutorial_file = os.path.join(repo_root, "HELP.md")
tutorial_exceptions = ("TypeError", "MatchError", "ValueError", "AttributeError", "NameError")


def tutorial_statements(block):
    """Split a tutorial code block into the statements one would enter into the interpreter."""
    out, cur = [], []
    for line in block.splitlines():
        if (
            line and not line[0].isspace() and cur
            and not cur[-1].rstrip().endswith(("=", "(", ",", "\\"))
            and not cur[-1].startswith("@")
            and not line.startswith((")", "else", "except", "elif", "finally"))
        ):
            out.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return [stmt for stmt in out if stmt.strip()]


def check_tutorial(tutorial):
    """Run the tutorial's examples in order, as if entered into the interpreter, checking that each
    line ending in "|> print  # <output>" prints that output and each "# <Exception>" line raises it.
    Returns a list of failures. Exercise tests (blocks followed by a solution) are rerun after later
    blocks until they pass, since they're meant to be run with the reader's solution."""
    from coconut.api import parse
    # (use the same examples as the interactive tutorial does)
    sys.path.insert(0, repo_root)
    try:
        from interactive_tutorial import is_example
    finally:
        sys.path.pop(0)
    fence = "`" * 3
    blocks = []
    exercise_tests = set()
    for match in re.finditer(fence + r"coconut\n(.*?)" + fence, tutorial, re.DOTALL):
        rest = tutorial[match.end():]
        next_block, next_solution = rest.find(fence + "coconut"), rest.find("<details>")
        if next_solution != -1 and (next_block == -1 or next_solution < next_block):
            exercise_tests.add(len(blocks))
        blocks.append(match.group(1))

    namespace = {}
    exec(parse("pass", "sys"), namespace)

    def run(stmt):
        first_line = stmt.splitlines()[0]
        comment_match = re.search(r"#\s*(.*)$", first_line) if "|> print" in first_line or any(exc in first_line for exc in tutorial_exceptions) else None
        comment = comment_match.group(1).strip() if comment_match else None
        expected_exc = next((exc for exc in tutorial_exceptions if comment and exc in comment), None)
        stdout = StringIO()
        old_stdout, sys.stdout = sys.stdout, stdout
        try:
            exec(parse(stmt, "block"), namespace)
        except Exception as err:
            if expected_exc and expected_exc in type(err).__name__:
                return None
            if isinstance(err, NameError):
                return "undefined"
            return "raised {exc}: {err}".format(exc=type(err).__name__, err=err)
        finally:
            sys.stdout = old_stdout
        if expected_exc:
            return "expected {exc}, but printed {out!r}".format(exc=expected_exc, out=stdout.getvalue())
        if comment is not None and "|> print" in first_line and "should be the same" not in comment:
            printed, expected = stdout.getvalue().strip(), comment.split(" (should")[0].strip()
            if printed != expected:
                return "printed {printed!r}, but the comment says {expected!r}".format(printed=printed, expected=expected)
        return None

    failures, pending = [], []
    for i, block in enumerate(blocks):
        if not is_example(block):
            continue
        to_run = [(i, stmt) for stmt in tutorial_statements(block)] + pending
        pending = []
        for j, stmt in to_run:
            failure = run(stmt)
            if failure is not None and (failure == "undefined" or j in exercise_tests):
                pending.append((j, stmt))
            elif failure is not None:
                failures.append((stmt.splitlines()[0], failure))
    failures += [(stmt.splitlines()[0], "never ran successfully") for _, stmt in pending]
    return failures


exhaustiveness_snip = """
from typing import Any, assert_never

union Shape:
    data Circle(r: float)
    data Square(side: float)

union Tree:
    data Leaf(value: int)
    data Node(left: Tree, right: Tree)

union Expr:
    data Num(n: int)
    union Op:
        data Add(l: Expr, r: Expr)
        data Neg(e: Expr)
    class Hole

def shape_missing(shape: Shape) -> None:
    match shape:  # ERR
        case Circle(r):
            pass

def shape_complete(shape: Shape) -> None:
    match shape:
        case Circle(r):
            pass
        case Square(s):
            pass

def shape_guarded(shape: Shape) -> None:
    match shape:  # ERR
        case Circle(r) if r > 0:
            pass
        case Square(s):
            pass

def shape_ignored(shape: Shape) -> None:
    match shape:  # type: ignore
        case Circle(r):
            pass

def tree_missing(t: Tree) -> None:
    match t:  # ERR
        case Leaf(_):
            pass
        case Node(Leaf(_), _):
            pass

def tree_complete(t: Tree) -> None:
    match t:
        case Leaf(_):
            pass
        case Node(Leaf(_), _) | Node(_, Leaf(_)):
            pass
        case Node(Node(_, _), _):
            pass

# (a case that binds the same name twice only matches when the values it binds are equal, like one with a guard)
def tree_same_missing(t: Tree) -> None:
    match t:  # ERR
        case Leaf(_):
            pass
        case Node(x, x):
            pass

# (a nested union's pattern handles all of its variants)
def expr_missing(e: Expr) -> None:
    match e:  # ERR
        case Num(_):
            pass
        case Add(_, _):
            pass
        case Hole():
            pass

def expr_complete(e: Expr) -> None:
    match e:
        case Num(_):
            pass
        case Op():
            pass
        case Hole():
            pass

def expr_missing_class_variant(e: Expr) -> None:
    match e:  # ERR
        case Num(_) | Add(_, _) | Neg(_):
            pass

def op_complete(o: Op) -> int = match o:
    case Add(_, _) = 1
    case Neg(_) = 2

def op_missing(o: Op) -> int = match o:  # ERR
    case Add(_, _) = 1

def int_partial(x: int | str) -> None:
    match x:  # PURE
        case int(_):
            pass

# (data patterns only match if the fields that they leave out have their defaults)
union Opts:
    data Named(name: str, size: int = 1)
    data Flag(on: bool = False)
def opts_missing(o: Opts) -> int = match o:  # ERR
    case Named(name) = len(name)
    case Flag(_) = 1
def opts_missing_field(o: Opts) -> int = match o:  # ERR
    case Named(name=_, size=_) = 0
    case Flag() = 1
def opts_complete(o: Opts) -> int = match o:
    case Named(name, *_) = len(name)
    case Named(name="", size=n) = n
    case Flag(**_) = 1
def opts_types_complete(o: Opts) -> int = match o:
    case class Named() = 0
    case Flag(on=_) = 1

def int_total_missing(x: int | str) -> None:
    match x:  # ERR
        case int(_):
            pass
        case _:
            assert_never(x)

def int_total_complete(x: int | str) -> None:
    match x:
        case int(_):
            pass
        case str(_):
            pass
        case _:
            assert_never(x)

def sequence(x: Shape | list[int]) -> None:
    match x:
        case [_]:
            pass
        case Circle(_):
            pass

# (sequence patterns that only match one length are understood for tuples)
union Either[A, B]:
    data Left(l: A)
    data Right(r: B)

def elems_missing_variant(e: Either[str, (int; int)]) -> None:
    match e:  # ERR
        case Right((a, b)):
            pass

def elems_missing_nested(pair: (Shape; Shape)) -> None:
    match pair:  # ERR
        case (Circle(_), _):
            pass
        case [_, Circle(_)]:
            pass

def elems_missing_equal(e: Either[str, (int; int)]) -> None:
    match e:  # ERR
        case Left(_):
            pass
        case Right((a, a)):
            pass

def elems_complete(e: Either[str, (int; (int; str))], pair: (Shape; Shape)) -> None:
    match e:
        case Left(_):
            pass
        case Right((0, _)) | Right((_, [_, _])):
            pass
    match pair:
        case Circle(_), _:
            pass
        case _, Circle(_):
            pass
        case (Square(_), Square(_)):
            pass

def elems_lengths_complete(t: tuple[int] | tuple[int, int] | tuple[()] | None) -> None:
    match t:
        case (_,) | ():
            pass
        case [_, _] | None:
            pass
        case _:
            assert_never(t)

# (something that could be anything is never left over, and neither are the tuples that checking its length narrows it to)
def any_lengths(x: Any, y: Any | None, e: Either[Any, Any], untyped) -> None:
    match x:
        case () | (_,):
            pass
        case (_, _):
            pass
        case (_, _, _):
            pass
    match y:
        case (_, _):
            pass
        case () | None:
            pass
        case _:
            assert_never(y)
    match e:
        case Left((_, (_, _))):
            pass
        case Right([]):
            pass
    match untyped:
        case ():
            pass
        case (_, _):
            pass
        case _:
            assert_never(untyped)

# (Pyright never sees isinstance as ruling out a generic class with a base class that it doesn't know anything about, as from
#  a library without types, but that shouldn't make matches that handle it into errors)
untyped_base: Any = object

union UntypedOr[T]:
    class IsUntyped(untyped_base)
    data NotUntyped(value: T)

def untyped_or(x: UntypedOr[UntypedOr[int]]) -> None:
    match x:
        case IsUntyped():
            pass
        case NotUntyped(IsUntyped()):
            pass
        case NotUntyped(NotUntyped(_)):
            pass

def untyped_or_returning(x: UntypedOr[UntypedOr[int]]) -> int:
    match x:
        case IsUntyped():
            return 1
        case NotUntyped(IsUntyped()):
            return 2
        case NotUntyped(NotUntyped(n)):
            return n

# (where, as far as type checkers know, any variant could also be any other one)
union FromUntyped[T] from untyped_base:
    data OneField(x: T)
    data TwoFields(x: T, y: int)

def from_untyped(x: FromUntyped[int]) -> int:
    match x:
        case OneField(a):
            return a
        case TwoFields(a, b):
            return a + b

case def any_lengths_def:
    type(x: Any, y: Any | None) -> int
    case((_, _), _) = 1
    case(_, (_, _) | () | None) = 2

def tuple_lengths(xs: tuple[Any, ...], e: Either[tuple[int, ...], str]) -> None:
    match xs:  # PURE
        case ():
            pass
        case (_, _):
            pass
    match e:  # PURE
        case Left((_, _) | ()) | Right(_):
            pass

def tuple_lengths_total_missing(xs: tuple[str, ...] | None) -> None:
    match xs:  # ERR
        case (_, _) | () | None:
            pass
        case _:
            assert_never(xs)

case def tuple_lengths_def:  # PURE
    type(xs: tuple[str, ...]) -> int
    case((_, _)) = 1
    case(()) = 2

# (type checkers don't know the length of a list)
def list_elems(xs: list[int]) -> None:
    match xs:  # PURE
        case [_]:
            pass
        case [_, _]:
            pass

# (other sequence patterns aren't understood)
def star_elems(e: Either[list[int], (int; int)]) -> None:
    match e:
        case Left([_, *_]):
            pass

def one_line(x: int | str) -> None:
    match int(_) in x:
        pass

case def area_missing:  # ERR
    type(shape: Shape) -> float
    case(Circle(r)) = r

case def area_complete:
    type(shape: Shape) -> float
    case(Circle(r)) = r
    case(Square(s)) = s

case def area_ignored:  # type: ignore
    type(shape: Shape) -> float
    case(Circle(r)) = r

case def eval_missing:  # ERR
    type(e: Expr) -> int
    case(Num(n)) = n
    case(Op()) = 0

case def int_missing:  # PURE
    type(x: int) -> int
    type(x: str) -> int
    case(int(n)) = n

case def same_missing:  # ERR
    type(t: Tree, u: Tree) -> bool
    case(x, x) = True

# (in the methods of a union's with: block, self is the union, including in the type signatures of typed case defs)
union Polygon:
    data Tri(base: float, height: float)
    data Quad(w: float, h: float)
    with:
        case def poly_area_complete:
            type(self) -> float
            case(Tri(b, h)) = b * h / 2
            case(Quad(w, h)) = w * h

        case def poly_area_missing:  # ERR
            type(self) -> float
            case(Quad(w, h)) = w * h

        case def poly_scaled_complete:
            type(self: Polygon, k: float) -> float
            type(self, k: float, extra: float) -> float
            case(Tri(b, h), k) = k * b * h / 2
            case(Quad(w, h), k) = k * w * h
            case(p, k, extra) = p.poly_scaled_complete(k) + extra

        case def poly_scaled_missing:  # ERR
            type(self, k: float) -> float
            case(Tri(b, h), k) = k * b * h / 2

        case def poly_untyped:
            case(Tri(b, h)) = b * h

        def poly_sides(self) -> int = match self:
            case Tri(_, _) = 3
            case Quad(_, _) = 4

# (a union's variants can be pattern-matching data types)
union Measure:
    match data Meters(float(m) if m >= 0)
    match data Items(int(n))
    data Ratio(p: float)
    with:
        case def measure_unit:
            type(self) -> str
            case(Meters(_)) = "m"
            case(Items(_)) = ""
            case(Ratio(_)) = "%"

        case def measure_unit_missing:  # ERR
            type(self) -> str
            case(Meters(_)) = "m"
            case(Ratio(_)) = "%"

def measure_size_missing(x: Measure) -> float = match x:  # ERR
    case Meters(m) = m
    case Ratio(p) = p

def measure_size_complete(x: Measure) -> float = match x:
    case Meters(m) = m
    case Items(n) = n
    case Ratio(p) = p

def area_expr_missing(shape: Shape) -> float = match shape:  # ERR
    case Circle(r) = r

def area_expr_complete(shape: Shape) -> float = match shape:
    case Circle(r) = r
    case Square(s) = s

def area_expr_guarded(shape: Shape) -> float = match shape:  # ERR
    case Circle(r) if r > 0 = r
    case Square(s) = s

def area_expr_else(shape: Shape) -> float = match shape:
    case Circle(r) = r
    case _ = 0.0

def assign_expr_missing(shape: Shape) -> float:
    area = match shape:  # ERR
        case Square(s) = s
    return area

def assign_expr_complete(shape: Shape) -> float:
    area = match shape:
        case Circle(r) =
            r_squared = r * r
            r_squared
        case Square(s) = s
    return area

def return_expr_missing(t: Tree) -> int:
    return match t:  # ERR
        case Leaf(v) = v
        case Node(Leaf(lv), _) = lv

def int_expr_guarded(x: int) -> str = match x:  # PURE
    case pos if pos > 0 = "positive"
    case nonpos if nonpos <= 0 = "nonpositive"

def int_expr_total(x: int) -> str = match x:
    case pos if pos > 0 = "positive"
    case _ = "nonpositive"

def int_expr_partial(x: int | str) -> int = match x:  # PURE
    case int(n) = n

def int_expr_total_missing(x: int | str) -> int = match x:  # ERR
    case int(n) = n
    case _ = assert_never(x)

def int_expr_total_complete(x: int | str) -> int:
    y = match x:
        case int(n) = n
        case str(s) = len(s)
        case _ = assert_never(x)
    return y

def int_named_total_missing(x: int | str) -> None:
    match x:  # ERR
        case int(_):
            pass
        case unreachable:
            assert_never(unreachable)

def int_named_total_complete(x: int | str) -> int = match x:
    case int(n) = n
    case str(s) = len(s)
    case _ as unreachable = assert_never(unreachable)

# (the result of an Expected is None if and only if it has an error, unless its type allows that)
def expected_missing_result(x: Expected[int, ValueError]) -> int = match x:  # ERR
    case Expected(None) = 1
    case Expected(error=err) = len(err.args)
    case _ = assert_never(x)

def expected_only_error(x: Expected[int, ValueError]) -> int = match x:  # ERR
    case Expected(error=err) = 1
    case _ = assert_never(x)

def expected_missing_type_of_result(x: Expected[int | str, ValueError]) -> int = match x:  # ERR
    case Expected(int(n)) = n
    case Expected(error=err) = 1
    case _ = assert_never(x)

def expected_missing_type_of_error(x: Expected[int, KeyError | ValueError]) -> int = match x:  # ERR
    case Expected(int(n), None) = n
    case Expected(None, KeyError()) = 1
    case _ = assert_never(x)

def expected_complete(x: Expected[int, KeyError | ValueError]) -> int = match x:
    case Expected(int(n)) = n
    case Expected(error=KeyError() | ValueError()) = 1
    case _ = assert_never(x)

def expected_complete_positional(x: Expected[int, ValueError]) -> int:
    match x:
        case Expected(int(n), None):
            return n
        case Expected(None, ValueError()):
            return 1

def expected_complete_named(x: Expected[int, ValueError] | str) -> int:
    match x:
        case Expected(error=err, result=None):
            return 1
        case Expected(result=n):
            return n
        case str(s):
            return len(s)

def expected_complete_optional(x: Expected[int?, ValueError]) -> int = match x:
    case Expected(int(n)) = n
    case Expected(None, err) = 1
    case _ = assert_never(x)

def nested_expected_missing(x: Expected[Expected[Shape, KeyError], ValueError]) -> int = match x:  # ERR
    case Expected(Expected(Circle(r))) = 1
    case Expected(Expected(error=err)) = 2
    case Expected(error=err) = 3

def nested_expected_complete(x: Expected[Expected[Shape, KeyError], ValueError]) -> int = match x:
    case Expected(Expected(Circle(r))) = 1
    case Expected(Expected(error=err)) = 2
    case Expected(error=err) = 3
    case Expected(Expected(Square(s))) = 4

# (match expressions in the cases of others get checks of their own)
def nested_expr_missing(a: Shape, b: Shape) -> float = match a:
    case Circle(r) = match b:  # ERR
        case Circle(s) = r * s
    case Square(s) =
        t = s
        match b:  # ERR
            case Square(s) = s * t

def nested_expr_complete(a: Shape, b: Shape) -> float = match a:
    case Circle(r) = match b:
        case Circle(s) = r * s * k
        case Square(s) = r * s * k
    case Square(s) =
        t = s
        match b:
            case Circle(r) = r * t * k
            case Square(s) = s * t * k
        where:
            k = 1.5
where:
    k = 2.5

def nested_expr_outer_missing(a: Shape, b: Shape) -> float = match a:  # ERR
    case Circle(r) = match b:
        case Circle(s) = r * s
        case Square(s) = r * s
where:
    unused = 1

# (what the checks of the earlier cases narrowed something that could be anything to, such as a Circle | Any after one
#  checked for a Circle, isn't something left over, so only a match whose own type has variants can leave any over)
def any_guarded(shape: Any) -> None:
    match shape:
        case Circle(r) if r > 0:
            pass
        case Square(s):
            pass

def untyped_guarded(shape) -> None:
    match shape:
        case Circle(r) if r > 0:
            pass

def any_or_shape_missing(shape: Shape | Any) -> None:
    match shape:  # ERR
        case Circle(r):
            pass
"""

# (matches on classes from another file, where Coconut can't tell what each class is, or whether any of them overlap)
imported_exhaustiveness_defs_snip = """
from typing import Iterator, NamedTuple, Optional, Protocol, runtime_checkable
from dataclasses import dataclass
from enum import Enum

union Either[A, B]:
    data Left(l: A)
    data Right(r: B)

union Tree:
    data Leaf(value: int)
    data Node(left: Tree, right: Tree)

union Expr:
    data Num(n: int | str)
    union Op:
        data Add(l: Expr, r: Expr)
        data Neg(e: Expr)
    class Hole

union Lst[A]:
    data Nil()
    data Cons(head: A, tail: Lst[A])

union Chain[A]:
    data Link(item: A, after: Chain[A])
    data End()
    with:
        def __iter__(self) -> Iterator[A]:
            match self:
                case Link(item, after):
                    yield item
                    yield from after
                case End():
                    pass

# (with enough variants that MyPy would never finish checking this or anything that matches it if it had to compare them all to each
#  other as often as it does for generic NamedTuples in Python, including variants with starred fields, which it sees differently)
union Doc[T]:
    data Text(text: str)
    data Noted(note: T, doc: Doc[T])
    data Bold(doc: Doc[T])
    data Italic(doc: Doc[T])
    data Beside(left: Doc[T], right: Doc[T])
    data Above(top: Doc[T], bottom: Doc[T])
    data Titled(title: Doc[T], body: Doc[T])
    data Items(first: Doc[T], *rest: Doc[T])
    data Row(first: Doc[T], *rest: Doc[T])
    data Table(caption: T, *rows: Doc[T])
    data Folded(docs: Doc[T][])
    data Empty()

data Starred(x: int | None, *rest: int)
data Defaults(x: int | None, y: int = 0)
data Untyped(x, y)
class SubUntyped(Untyped)

class Animal:
    __match_args__ = ("name",)
    def __init__(self, name: str | None, age: int):
        self.name = name
        self.age = age
class Dog(Animal):
    breed: str | None = None
class Cat(Animal)
animals = (Dog, Cat)

@runtime_checkable
class Named(Protocol):
    @property
    def name(self) -> str | None:
        raise NotImplementedError

Pair = NamedTuple("Pair", [("a", Optional[int]), ("b", Optional[int])])

@dataclass
class Point:
    x: int | None
    y: int | None

class Subint(int)

class Color(Enum):
    RED = 1
    BLUE = 2
"""

imported_exhaustiveness_snip = """
from typing import Any, Iterator

from .defs import Either, Left, Right, Tree, Leaf, Node, Expr, Num, Op, Add, Neg, Hole, Lst, Nil, Cons, Chain, Link, End
from .defs import Leaf as L, Node as N
from .defs import Doc, Text, Noted, Bold, Italic, Beside, Above, Titled, Items, Row, Table, Folded, Empty
from .defs import Starred, Defaults, Untyped, SubUntyped, Animal, Dog, Cat, animals, Named, Pair, Point, Subint, Color
from . import defs

# (returning from every case needs no return after them only if type checkers can tell that some case always matches)
def either_complete(e: Either[int, (int; str)]) -> int:
    match e:
        case Left(n):
            return n
        case Right((x, y)):
            return x

def either_missing(e: Either[int, (int; str)]) -> None:
    match e:  # ERR
        case Right((x, y)):
            pass

def either_missing_nested(e: Either[int, (int; str)]) -> None:
    match e:  # PURE
        case Left(n):
            pass
        case Right((x, "")):
            pass

def tree_complete(t: Tree) -> int:
    match t:
        case L(int(n)):
            return n
        case N(L(_), _) | defs.Node(_, defs.Leaf(_)):
            return 1
        case Node(Node(_, _), Node(_, _)):
            return 2

def tree_missing(t: Tree) -> None:
    match t:  # ERR
        case L(_):
            pass
        case N(L(_), _):
            pass

def tree_named_complete(t: Tree) -> int = match t:
    case Leaf(value=int(n)) = n
    case Node(left=Leaf(n), **_) = n
    case Node(Leaf(n), right=Leaf(_)) = n
    case Node(left=Node(_, _), **_) = 0

def tree_named_missing(t: Tree) -> int = match t:  # ERR
    case Leaf(value=n) = n
    case Node(left=Leaf(_), right=Node(_, _)) = 1
    case Node(left=Node(_, _), **_) = 2

def doc_complete[T](doc: Doc[T]) -> T[] = match doc:
    case Text(_) | Empty() = []
    case Noted(note, inner) = [note, *doc_complete(inner)]
    case Bold(inner) | Italic(inner) = doc_complete(inner)
    case Beside(first, second) | Above(first, second) = [*doc_complete(first), *doc_complete(second)]
    case Titled(title=title, body=body) = [*doc_complete(title), *doc_complete(body)]
    case Items(first, *rest) | Row(first, *rest) = [note for inner in (first, *rest) for note in doc_complete(inner)]
    case Table(caption, *_) = [caption]
    case Folded(docs) = [note for inner in docs for note in doc_complete(inner)]

def doc_missing(doc: Doc[int]) -> int:
    match doc:  # ERR
        case Text(_) | Empty():
            return 0
        case Noted(note, inner):
            return note + doc_missing(inner)
        case Bold(inner) | Italic(inner) | Beside(inner, _) | Above(inner, _):
            return doc_missing(inner)
        case Items(_, *rest) | Row(_, *rest) | Table(_, *rest) | Folded(rest):
            return len(rest)
    return 0

def expr_complete(e: Expr) -> int = match e:
    case Num(int(_)) | Num(str(_)) = 1
    case Add(Num(_), _) = 2
    case Add(Op(), _) = 3
    case Neg(Num(_) | Op() | Hole()) = 4
    case Add(Hole(), _) = 5
    case Hole() = 6

def expr_missing(e: Expr) -> int = match e:  # ERR
    case Num(int(_)) | Num(str(_)) = 1
    case Add(Num(_), _) = 2
    case Add(Op(), _) = 3
    case Neg(Num(_) | Op()) = 4
    case Add(Hole(), _) = 5
    case Hole() = 6

case def zip_lengths_complete[A, B]:
    type(xs: Lst[A], ys: Lst[B]) -> int
    case(Cons(_, xs), Cons(_, ys)) = 1 + zip_lengths_complete(xs, ys)
    case(Nil(), _) = 0
    case(_, Nil()) = 0

case def zip_lengths_missing[A, B]:  # ERR
    type(xs: Lst[A], ys: Lst[B]) -> int
    case(Cons(_, xs), Cons(_, ys)) = 1 + zip_lengths_missing(xs, ys)
    case(Nil(), _) = 0

def lists_complete(xs: Lst[Either[int, str] | None]) -> int = match xs:
    case Nil() = 0
    case Cons(None, _) = 1
    case Cons(Left(int(_)) | Right(_), Nil()) = 2
    case Cons(Left(_), _) = 3
    case Cons(Right(_), Cons(None | Left(_) | Right(_), rest)) = lists_complete(rest)

# (what one class's patterns don't handle can be handled by another's)
def base_after_complete(a: Animal, b: Dog | Cat) -> int:
    match a:
        case Dog(name="x"):
            return 1
        case Cat(age=5):
            return 2
        case Named(name="z"):
            return 3
        case Animal(name=str(_)):
            return 4
        case Animal():
            return 5

def both_partial_complete(a: Dog | Cat) -> int:
    match a:
        case Animal(name=str(_)):
            return 1
        case Dog():
            return 2
        case Cat(name=None):
            return 3
        case Cat():
            return 4

case def two_args_complete:
    type(a: Dog | Cat, n: int | None) -> int
    case(Dog(), int(_)) = 1
    case(Animal(), None) = 2
    case(Cat(), int(_)) = 3

case def two_args_base_complete:
    type(a: Dog | Cat, n: int) -> int
    case(Dog(), 5) = 1
    case(Animal(), _) = 2

case def literals_complete:
    type(n: int, c: Color, x: int) -> int
    case(0, _, 5) = 1
    case(_, Color.RED, 5) = 2
    case(_, Color(value=5), _) = 3
    case(_, Color.BLUE | Color.RED, _) = 4

case def two_args_missing:  # PURE
    type(a: Dog | Cat, n: int) -> int
    case(Dog(), 5) = 1
    case(Cat(), _) = 2

# (type checkers can't tell what the patterns of these match, so nothing that's left over counts)
def starred(x: Starred) -> None:
    match x:
        case Starred(5, *_):
            pass
        case Starred(None, 1, 2):
            pass

def untyped(x: Untyped, y) -> None:
    match x:
        case Untyped(5, 6):
            pass
        case SubUntyped(int(_), _):
            pass
    match y:
        case SubUntyped(int(_), _):
            pass
        case Untyped((_, _), str(_)):
            pass

def classes(x: Animal | Pair | Point | Subint) -> None:
    match x:
        case Animal("x", age=int(_)):
            pass
        case Animal(str(_), nonexistent=5) | Pair(5, None) | Pair(a=None):
            pass
        case Point(5, None) | Point(x=None) | Subint(5):
            pass

def tuple_of_classes(x: Dog | Cat) -> None:
    match x:
        case animals("x"):
            pass
        case Dog(name=5):
            pass
        case animals(age=5):
            pass

def class_missing(x: Animal | Pair) -> None:
    match x:  # PURE
        case Animal("x"):
            pass

def defaults_complete(d: Defaults) -> int:
    match d:
        case Defaults(None) | Defaults(None, 5):
            return 0
        case Defaults(int(n), int(_)):
            return n
        case Defaults(None, int(_)):
            return 1

def defaults_missing(d: Defaults) -> None:
    match d:  # PURE
        case Defaults(int(n), _):
            pass

# (a data pattern that leaves out some fields only matches if they have their defaults, and never does if they don't have any,
#  which Coconut can only warn about itself for a data type defined in the same file)
def fields_left_out(e: Either[int, str]) -> int:
    match e:  # ERR
        case Left():  # NEVER Left
            return 1
        case Right(_):
            return 2
    return 3

def some_fields_left_out(t: Tree) -> int = match t:  # ERR
    case Leaf(n) = n
    case defs.Node(Leaf(n)) = n  # NEVER Node
    case N(Node(_, _)) = 0  # NEVER Node

def named_fields_left_out(t: Tree) -> int = match t:
    case defs.Leaf(value=n) = n
    case Node(left=Leaf(n)) = n  # NEVER Node
    case Node(left=Leaf(n), **_) = n
    case Node(left=_, right=_) = 0

case def named_fields_left_out_case_def:
    type(t: Tree) -> int
    case(Node(right=Leaf(n))) = n  # NEVER Node
    case(Leaf(value=n)) = n
    case(Node(right=_, left=_)) = 0

def too_many_fields(t: Tree) -> int = match t:  # ERR
    case Leaf(_, _) = 1  # NEVER Leaf
    case Node(_, _) = 2

def nested_fields_left_out(e: Either[Tree, int]) -> int = match e:  # ERR
    case Left(Leaf(n)) | Right(n) = n
    case Left(Node()) = 0  # NEVER Node

def default_left_out(d: Defaults) -> int:
    match d:  # PURE
        case Defaults(_):
            return 1
    return 2

def built_in_fields(x: Expected[int]) -> int:
    match x:  # PURE
        case Expected():
            return 0
        case Expected(1, None, None):  # NEVER Expected
            return 1
        case Expected(1) | Expected(_, ValueError()):
            return 2
    return 3

def error_types(x: Expected[int, KeyError | ValueError]) -> int:
    match x:
        case Expected(n):
            return n
        case Expected(error=KeyError()):
            return 1
        case Expected(_, ValueError()):
            return 2

def error_type_left_out(x: Expected[int, KeyError | ValueError]) -> int:
    match x:  # PURE
        case Expected(n):
            return n
        case Expected(error=KeyError()):
            return 1
    return 2

def starred_field_left_out(x: Starred) -> int:
    match x:  # PURE
        case Starred(_) | Starred(_, _):
            return 1
        case Starred():  # NEVER Starred
            return 2
    return 3

def left_out_of_any(x, y: Any) -> None:
    match x:
        case Left(_) | Defaults(_) | Starred(_) | Expected() | Expected(_):
            pass
        case Untyped(_):  # NEVER Untyped
            pass
        case SubUntyped():  # NEVER SubUntyped
            pass
    match y:
        case (Left(_) | Defaults(5)) as z if z:
            pass
        case [Left(Leaf(n)), *_] | (Right(n), Nil()):
            pass

# (leaving out fields that have defaults isn't an error, whatever the type of what's matched)
def left_out_of_object(x: object, y: object | int) -> None:
    match x:  # PURE
        case Defaults(5) | Defaults(None, 5) | Expected(5) | Starred(5):
            pass
    match y:  # PURE
        case Expected(1, 2, 3):  # NEVER Expected
            pass
        case Defaults(5):
            pass
    match y:  # PURE
        case Node(1):  # NEVER Node
            pass
        case Defaults(1, 2, 3):  # NEVER Defaults
            pass

def left_out_of_destructured(x, y) -> None:
    Left(_) = x
    Node(_) = y  # NEVER Node

# (each of these is only reported once, whichever signatures the case is for)
case def left_out_of_case:
    type(x: Tree, y: int) -> int
    type(x: Defaults | object[], y: str) -> str
    case(Leaf() as leaf, _) = leaf.value  # NEVER Leaf
    case(Node(_), y) = y  # NEVER Node
    case(Defaults(5) | Defaults(None, 5), y) = y
    case(Defaults(1, 2, 3), y) = y  # NEVER Defaults
    case([Left(_), Node(Leaf(_))], y) = y  # NEVER Node
    case(Expected(1, 2, 3), y) = y  # NEVER Expected
    case(_, y) = y
    case(data Leaf(1, 2), y) = y  # NEVER Leaf
yield case def left_out_of_params:
    type(Left: object, *Node: int) -> Iterator[int]
    case(Left(_)):
        yield 1
    case(Leaf, *Node):
        yield 2
    case(Leaf(), _):  # NEVER Leaf
        yield 3

def type_only_complete(t: Tree) -> int:
    match t:
        case class Leaf():
            return 1
        case Node(*_):
            return 2

# (type checkers don't see a data type with an __iter__ of its own as the tuple of its fields)
def own_iter_complete(c: Chain[int | None]) -> int:
    match c:
        case Link(item=None, after=_):
            return 1
        case Link(int(n), Link(_, _) | End()):
            return n
        case End():
            return 2

def own_iter_missing(c: Chain[int]) -> None:
    match c:  # ERR
        case Link(_, End()) | End():
            pass

def own_iter_missing_keywords(c: Chain[int]) -> None:
    match c:  # ERR
        case Link(item=_, after=End()) | End():
            pass

def type_only_keywords_complete(t: Tree) -> int:
    match t:
        case Leaf(**_):
            return 1
        case Node(left=_, right=_):
            return 2

def classes_complete(x: Tree | Op | Dog | Cat | Pair | Point | Named | Color | Subint | Hole | None) -> int:
    match x:
        case Tree() | Op() | animals():
            return 1
        case Pair() | Point() | Color() | Subint() | Hole():
            return 2
        case Named():
            return 3
        case None:
            return 4

def any_class_complete(cls: Any, t: Tree) -> int:
    match t:
        case cls():
            return 1
        case Leaf(_) | Node(_, _):
            return 2
"""

# (calls that pass or omit optional arguments are checked separately, against the cases that take what they pass)
match_narrowing_defs_snip = """
union Shape:
    data Circle(r: int)
    data Square(s: int)
    data Tri(b: int, h: int)

union Size:
    data Sized(w: int, h: int = 1)
    data Unsized(v: int = 0)
class Plain:
    v: int = 1
class Other:
    w: str = "w"
def make_plain(x: object) -> Plain = Plain()
"""

match_narrowing_snip = """
import enum  # NOQA
from typing import Any, Callable, Dict, Iterator, List, Mapping, Sequence, TypeVar
from typing_extensions import Final, Literal, Protocol, TypedDict  # NOQA

from .defs import Shape, Circle, Square, Tri, Size, Sized, Unsized, Plain, Other
from . import defs
from untyped_module import Untyped  # type: ignore

# imported unions and classes, and their attributes
def imported_union(shape: Shape) -> int:
    match shape:
        case Circle(_) if shape.r > 1:
            return shape.r
        case defs.Square(_):
            return shape.s
        case _:
            return shape.h  # ERR
def imported_union_left(shape: Shape) -> int:
    match shape:
        case Circle(_) | Square(_):
            return 0
        case _:
            return shape.h
def imported_class(obj: Plain | Other | None) -> int:
    match obj:
        case Plain(v=1):
            return obj.v
        case Plain():
            return obj.v
        case None:
            return 0
        case _:
            return len(obj.w)
def untyped_class(obj: Plain | Other) -> int:
    match obj:
        case Untyped():
            return len(str(obj))
        case Plain():
            return obj.v
    return len(obj.w)
def fields_missing(obj: Plain | Other) -> int:
    match obj:
        case Plain(v=1):
            return obj.v
        case _:
            return len(obj.w)  # ERR

# code after a match, and in an else
def after(obj: Plain | Other | None, other: Plain | Other) -> str:
    match None in obj:
        return ""
    match Plain() in other:
        print(other.v)
    else:
        print(other.w)
    match obj:
        case Plain():
            obj = Other()
        case Other():
            print("other")
    return obj.w
def after_all_return(shape: Shape) -> int:
    match shape:
        case Circle(r):
            return r
        case Square(s):
            return s
        case Tri(_, _):
            return shape.b
def destructured(obj: Plain | Other | None) -> int:
    Plain(v=_) = obj
    return obj.v

# nothing gets reported about any of these, or gets reported as unreachable
def in_loop(shapes: List[Shape]) -> Iterator[int]:
    while shapes:
        shape = shapes.pop()
        for _ in range(2):
            match shape:
                case Circle(0):
                    break
                case Circle(r):
                    shape = Square(r)
                    continue
                case Square(_):
                    yield shape.s
                case Tri(_, _):
                    yield shape.b
                    del shape
                    break
def in_try(obj: Any) -> int:
    try:
        match obj:
            case Plain():
                return obj.v
            case (a, b):
                obj.append(a)
            case {"a": 1, **rest}:
                obj.update(rest)
            case "a" | 1:
                return obj.count("a")
            case _:
                obj.anything()
    except AttributeError:
        return obj.anything
    return obj.anything if obj else 1
# (which MyPy 2.3 can't narrow)
def of_letters(letter: Literal["a", "b", "c", "d"]) -> Literal["b", "c"]:
    match letter:
        case "a" | "d":
            return "b"
        case "b":
            print(letter)
        case _:
            return letter
    return letter
CONST: Final = Circle(1)
current: Shape = Circle(1)
def of_globals() -> int:
    global current
    match CONST:
        case Circle(1):
            print(CONST.r)
    match current:
        case Circle(_):
            current = Square(current.r)
        case Square(_):
            return current.s
        case _:
            pass
    counted: int | str = 1
    def get_b() -> int:
        shape = current
        match shape:
            case Tri(_, _):
                return (() => shape.b)()
            case _:
                return 0
    match counted:
        case int():
            counted += 1
        case _:
            counted = len(counted)
    return counted + get_b()

class Props:
    @property
    def shape(self) -> Shape = Tri(1, 2)
    def get(self) -> int:
        match self.shape:
            case Tri(_, _):
                return self.shape.h
            case _:
                return 0
def of_func(func: Callable[[], int] | Plain) -> int:
    match func:
        case Plain():
            return func.v
        case _:
            return func()
T = TypeVar("T")
def of_type_var(x: T, xs: List[T]) -> T:
    match x:
        case int():
            print(x + 1)
        case _:
            xs.append(x)
    match xs:
        case [first, *_]:
            return xs[0]
        case list(_):
            xs.append(x)
    return x
def of_containers(mapping: Mapping[str, int] | Sequence[int], nested: Dict[str, List[int]]) -> int:
    match mapping:
        case dict(_):
            return mapping["a"]
        case [_, *_]:
            print(len(mapping))
        case _:
            print(len(mapping))
    match nested["a"]:
        case []:
            nested["a"].append(1)
        case _:
            nested["a"] = []
    return len(nested["a"])
def nested(shape: Shape, other: Shape) -> int:
    match shape:
        case Circle(_):
            match other:
                case Circle(_):
                    return shape.r + other.r
                case Square(_):
                    print(shape.r + other.s)
                case _:
                    print(shape.r + other.h)
        case Square(_):
            match shape:
                case Square(0):
                    print(shape.s)
                case _:
                    print(shape.s)
        case Tri(_, _):
            print(shape.b)
    return shape.b if isinstance(shape, Tri) else 0

# names that cases bind to what the cases before them leave
def captured(shape: Shape | None) -> int:
    match shape:
        case None:
            return 0
        case Circle(_):
            return 1
        case not_square if not isinstance(not_square, Square):
            return not_square.b
        case Square(s) as square if s > 1:
            return square.s
        case rest:
            return rest.s if isinstance(rest, Square) else rest.b
    return 0
def maybe_num() -> int | str | None = None
def captured_result(letter: Literal["a", "b"]) -> int:
    match maybe_num():
        case None:
            num = 0
        case str(s):
            num = len(s)
        case other:
            num = other + 1
    more = match maybe_num():
        case str() = 0
        case None = 1
        case n = n + 1
    match letter:
        case "a" if num:
            return num
        case left:
            known: Literal["a"] = left  # ERR
    return num + more
def captured_elems(elems: List[int] | Dict[str, int] | Circle) -> int:
    match elems:
        case Circle(_) | dict(_):
            return 0
        case [first, *rest]:
            return first + len(rest)
        case empty:
            return empty.count(1)
# (data patterns that leave out fields don't rule anything out, except for the ones that have their defaults)
def fields_left_out(shape: Shape) -> int:
    match shape:
        case Tri(5, _) | Circle(*_):
            return 0
        case defs.Square(s):
            return s
        case rest:
            return rest.h + shape.h
def default_left_out(size: Size) -> int:
    match size:
        case Sized(_):
            return 0
        case Unsized():
            return 1
        case left:
            return left.h + size.h  # ERR
def default_not_left_out(size: Size) -> int:
    match size:
        case Sized(_, _):
            return 0
        case left:
            return left.v + size.v
# (which don't get a narrower type that they then can't be assigned anything else)
def captured_again(num: int | None, other: int | None) -> int:
    match num:
        case None:
            return 0
        case n:
            print(n + 1)
    match other:
        case 1:
            print("one")
        case n:
            print(n is None)
    n = other
    match num:
        case 1:
            return 1
        case n if n is None:
            n = None
        case n:
            n = other
    return n or 0
# (match expressions inside of other ones, whose cases know what the ones that they're in rule out)
def nested_matches(shape: Shape, other: Shape | None) -> int = match shape:
    case Circle(_) = match other:
        case None = shape.r
        case Tri(_, _) = shape.r + other.h
        case Square(_) = shape.r + other.s
        case _ = shape.r + other.r
    case Square(_) if shape.s > 1 = shape.s
    case rest = match rest:
        case Square(_) = rest.s + shape.b  # ERR
        case left = left.h
# (the names that a where: binds aren't the ones that are matched, unless what's matched is one of them)
def match_where(num: int | None, shape: Shape) -> int = match shape:
    case Circle(_) = match num:
        case str() = shape.r + len(num)
        case left = shape.r + left
    where:
        num: str | int = str(shape.r) if shape.r else 2
    case Square(_) if num is None = shape.s
    case _ if num is not None = num + shape.s  # ERR
    case shape = left
where:
    left = 1
def where_matched(num: int) -> int = match shape:
    case Circle(_) = shape.r
    case Square(num) = shape.s + num
    case _ = shape.h + num
where:
    shape: Shape = Circle(num) if num else Tri(1, 2)
# (something without a type that a pattern doesn't match isn't any more likely to be None, or any one thing, than it was)
class Attrs:
    def __init__(self, v, num_vs: int = 1) -> None:
        self.v = v
        self.vs = [v] * num_vs
    def minus_1(self):
        if self.v matches 0 or self.vs[0] matches (1, _):
            return self.v
        return self.v - self.vs[0]
some_attrs = Attrs(1)
def untyped(num, nums, default=1, maybe=None):
    if num matches 0 or default matches 0 or maybe matches 0:
        return num + default
    if num not matches (_, _):
        print(num - 1)
    if some_attrs.v matches {"a": _}:
        return some_attrs.v["a"]
    if maybe matches [_, *_]:
        return maybe[0] + num[0]
    while num matches "a" | "b":
        num = num.upper()
    return num - 1 - some_attrs.v if num matches 1 else num - some_attrs.v - [n - 1 for n in nums if n not matches 2][0]
def untyped_match(num):
    match num:
        case 0:
            print(num + 1)
        case (_, _):
            return num[0]
        case "a":
            print(num.upper())
    match {"a": _} in num:
        print(num["a"])
    return num - 1
case def untyped_guards:
    case(num if num matches 0) = num + 1
    case(num if num not matches 1) = num - 1
    case(num) = untyped_guards(num - 1)
print(untyped(5, [1]), untyped((1, 2), [], 0), untyped("a", [1]), untyped_match(5), untyped_guards(5))
def optional(num: int | None, nums: List[int | None]) -> int:
    if num not matches 0:
        return 0 if num is None else num
    if nums[0] matches 1:
        return nums[0] + num
    return nums[0]  # ERR
"""

# (type checkers don't understand what variable annotations compile to without a Python 3 target)
match_narrowing_py3_snip = """
class HasV(Protocol):
    v: int
def of_protocol(has_v: HasV | None) -> int:
    match has_v:
        case None:
            return 0
        case Plain():
            print(has_v.v)
        case _:
            print(has_v.v)
    return has_v.v
class Keyed(TypedDict):
    key: int
def of_typed_dict(keyed: Keyed | int) -> int:
    match keyed:
        case {"key": 1}:
            print(keyed)
        case int():
            return keyed + 1
        case _:
            return keyed["key"]
    return 0
# (an Any that's equal to something can still be anything, but something that isn't an Any can be only what it's equal to)
class Color(enum.Enum):
    RED = 1
    BLUE = 2
def of_any_color(color: Any, maybe_color: Color | None) -> int:
    match color:
        case Color.RED:
            return color["key"] + color.key
        case _:
            print(color.key)
    match maybe_color:
        case Color.RED | None:
            return 0
        case _:
            pass
    blue: Literal[Color.BLUE] = maybe_color
    red: Literal[Color.RED] = maybe_color  # ERR
    return blue.value + red.value
"""

# (each "# TYPE" is what Pyright should say that what's revealed on that line is, with the types of a union in alphabetical order)
pattern_types_snip = """
from typing import Any, Callable  # NOQA

union Shape:
    data Circle(r: int)
    data Square(s: str)
    data Pair(a: Shape, b: Shape)

union Tree[T]:
    data Leaf(x: T)
    data Node(l: Tree[T], x: T, r: Tree[T])

class Plain:
    v: int = 1

# nested matches are exhaustive, so there's nothing after them that returns None
def leftmost(tree: Tree[int]) -> int:
    match tree:
        case Leaf(x):
            reveal_type(x)  # TYPE int
            return x
        case Node(l, x, _):
            reveal_type(x)  # TYPE int
            match l:
                case Leaf(y):
                    return y
                case Node(l2, _, _):
                    return leftmost(l2)
def missing_case(tree: Tree[int]) -> int:
    match tree:
        case Leaf(x):
            return x
        case Node(l, x, _):
            match l:  # ERR
                case Leaf(y):
                    return y
            return x
def wrong_type(tree: Tree[int]) -> str:
    match tree:
        case Leaf(x):
            return x  # ERR
        case Node(_, x, _):
            x.upper()  # ERR
            return ""

# what names are bound to in all kinds of statements
def in_statements(shape: Shape, whole: Shape, shapes: Shape[], nums: int[], obj: object, opt: int | str | None):
    Pair(a, _) = whole
    reveal_type(a)  # TYPE Circle | Pair | Square
    match Circle(r) in shape:
        reveal_type(r)  # TYPE int
    match Square(s) not in shape:
        return
    reveal_type(s)  # TYPE str
    for Circle(n) in shapes:
        reveal_type(n)  # TYPE int
    radii = [n match for Circle(n) in shapes]
    reveal_type(radii)  # TYPE list[int]
    [first, *rest] = nums
    reveal_type(first)  # TYPE int
    reveal_type(rest)  # TYPE list[int]
    match obj:
        case int(i) if i > 0:
            reveal_type(i)  # TYPE int
        case str(t) or [str(t), *_]:
            reveal_type(t)  # TYPE str
        case "a" + other:
            reveal_type(other)  # TYPE str
    match opt:
        case not (str() | None) as num:
            reveal_type(num)  # TYPE int
    1 + ""  # ERR

# what another pattern matches the same thing as
def as_names(shape: Shape, opts: (int?; int | str)) -> int:
    match shape:
        case Pair(Circle(_) as c, Square(_) | Circle(_) as d):
            reveal_type(c)  # TYPE Circle
            reveal_type(d)  # TYPE Circle | Square
            match c:
                case Circle(r):
                    return r
        case Pair(Square(_) as e, Pair(_, _)) | Pair(Pair(_, _), Square(_) as e):
            reveal_type(e)  # TYPE Square
        case Pair(_, Pair(_, _) as f) if f.nope:  # ERR
            reveal_type(f)  # TYPE Pair
        case _:
            pass
    for Pair(_, Circle(_) as g) in [shape]:
        reveal_type(g)  # TYPE Circle
    Pair(_, Circle(_) as h) = shape
    reveal_type(h)  # TYPE Circle
    (not None as i, not str() as j) = opts
    reveal_type(i)  # TYPE int
    reveal_type(j)  # TYPE int
    return ""  # ERR

# names that something else might have bound before are still that where the pattern doesn't match
def bound_before(shape: Shape, tree: Tree[str], last: str | None) -> int:
    found = None
    match shape:
        case Circle(found):
            reveal_type(found)  # TYPE int
        case Pair(_, _):
            if found is None:
                1 + ""  # ERR
        case _:
            if found is None:
                1 + ""  # ERR
    if found is None:
        1 + ""  # ERR
    text = "a"
    match Circle(text) in shape:
        reveal_type(text)  # TYPE int
    else:
        text.upper()
    match shape:
        case Circle(k) if k > 1:
            return ""  # ERR
        case Square(k):
            reveal_type(k)  # TYPE str
        case _:
            if isinstance(k, int):
                1 + ""  # ERR
    match tree:
        case Leaf(k):
            pass
        case Node(_, k, _):
            pass
    reveal_type(k)  # TYPE str
    return last  # ERR
def bound_in_loop(shapes: Shape[]) -> None:
    for shape in shapes:
        match shape:
            case Circle(x):
                reveal_type(x)  # TYPE int
            case Square(y):
                reveal_type(y)  # TYPE str
                if x is None:
                    1 + ""  # ERR
            case Pair(_, _):
                if isinstance(y, int):
                    1 + ""  # ERR
        x = None
        y = 1
def bound_in_some_alternatives(digit: str, num: int | str, unknown: object) -> None:
    other = None
    "1" as one or "2" as other = "1"
    reveal_type(one)  # TYPE Literal['1']
    if other is None:
        1 + ""  # ERR
    text = None
    match num:
        case int(n) or str(text):
            reveal_type(n)  # TYPE int
            if text is None:
                1 + ""  # ERR
    match unknown:
        case [int(item), _] or str(text) or not int(item):
            if text is None:
                1 + ""  # ERR
            if item is None:
                1 + ""  # ERR
def bound_outside(shape: Shape) -> None:
    global level
    match shape:
        case Circle(level):
            pass
        case _:
            if level is None:
                1 + ""  # ERR
level = None
def bound_in_try(shape: Shape) -> None:
    last = None
    try:
        Circle(last) = shape
    except MatchError:
        if last is None:
            1 + ""  # ERR
        return
    reveal_type(last)  # TYPE int

# nothing else becomes unreachable
def no_match(num: int, plain: Plain, unknown: Any) -> int:
    match num:
        case str(s):
            1 + ""  # ERR
        case Circle(r):
            1 + ""  # ERR
        case _:
            1 + ""  # ERR
    match plain:
        case Plain(v=v):
            1 + ""  # ERR
        case _:
            1 + ""  # ERR
    match Circle(r) in unknown:
        1 + ""  # ERR
    else:
        1 + ""  # ERR
    match (str -> viewed) in num:
        viewed.upper()
    return ""  # ERR

# what view patterns' functions return
def parsed(text: str) -> int? = int(text) if text else None
def viewed_arg((len) -> size) -> int:
    reveal_type(size)  # TYPE int
    return size
def viewed_names(text: str, nums: int[]) -> int:
    match text:
        case (parsed) -> num:
            reveal_type(num)  # TYPE None | int
        case _:
            1 + ""  # ERR
    match nums:
        case [_, (str) -> shown]:
            reveal_type(shown)  # TYPE str
            return shown  # ERR
    (str.split) -> [word, *_] = text
    reveal_type(word)  # TYPE str
    return 1 + ""  # ERR

# a name for what matched any of several alternatives
union Option:
    data Flag(name: str)
    data Setting(name: str, value: str)
    data Argument(value: str)
def alternatives(option: Option, num: int | str | None) -> int:
    match option:
        case Flag(_) | Setting(_, _) as named:
            reveal_type(named)  # TYPE Flag | Setting
            return len(named.name)
        case Argument(_) and argument:
            reveal_type(argument)  # TYPE Argument
    match num:
        case (int() or None) as i:
            reveal_type(i)  # TYPE None | int
        case s:
            return len(s)
    return 0

# other scopes see just what the patterns bind too
def captured(tree: Tree[int]) -> Callable[[], str]:
    match tree:
        case Leaf(x):
            return () => x  # ERR
        case Node(_, x, _):
            def get_x() -> str:
                return x  # ERR
            return get_x
match (1, "a"):
    case (top, _):
        pass
class HasNames:
    (Circle(r), s) = (Circle(1), "a")
def use_names() -> int:
    reveal_type(HasNames.r)  # TYPE int
    return top.upper()  # ERR
"""

match_narrowing_redundancy_snip = """
from .defs import Shape, Circle, Square, Plain, Other
def imported_classes(shape: Shape | Plain | Other) -> int:
    match shape:
        case Circle(_):
            return shape.r
        case Square(s) | Plain(v=s):
            return s
        case Other():
            return len(shape.w)
        case _:
            return shape.h
"""

case_def_exhaustiveness_snip = """
union Shape:
    data Circle(r: float)
    data Square(side: float)

case def area_default_missing:  # ERR
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r), scale=1.0) = scale * r

case def area_default_complete:
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r), scale=1.0) = scale * r
    case(Square(a), scale=1.0) = scale * a

# (a case that takes an optional argument without a default doesn't handle the calls that omit it)
case def area_default_required:  # ERR
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r), scale) = scale * r
    case(Square(a), scale=1.0) = scale * a

# (and one that doesn't take it doesn't handle the calls that pass it)
case def area_only_omitted:  # ERR
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r)) = r
    case(Square(a), scale=1.0) = scale * a

case def area_split_complete:
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r)) = r
    case(Circle(r), scale) = scale * r
    case(Square(a), scale=1.0) = scale * a

case def area_optional_shape_missing:  # ERR
    type(scale: float, s: Shape = ...) -> float
    case(scale, Circle(r)) = scale * r
    case(scale) = scale

case def area_optional_shape_complete:
    type(scale: float, s: Shape = ...) -> float
    case(scale, Circle(r)) = scale * r
    case(scale, Square(a)) = scale * a
    case(scale) = scale

# (a call that passes no arguments isn't handled, but it passes no union variants either)
case def area_no_args_partial:  # PURE
    type(s: Shape = ...) -> float
    case(Circle(r)) = r
    case(Square(a)) = a

case def area_no_args_complete:
    type(s: Shape = ...) -> float
    case(Circle(r)) = r
    case(Square(a)) = a
    case() = 0.0

case def no_params_partial:  # PURE
    type() -> int
    case(x) = x

case def area_kwd_case_complete:
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r), *, scale=1.0) = scale * r
    case(Square(a), *, scale=1.0) = scale * a
    case(s, scale) = 0.0

case def area_guarded_default_missing:  # ERR
    type(s: Shape, scale: float = ...) -> float
    case(Circle(r), scale=1.0 if scale > 0) = scale * r
    case(Square(a), scale=1.0) = scale * a

case def total_area_complete:
    type(*shapes: Shape) -> float
    case() = 0.0
    case(Circle(r), *rest) = r + total_area_complete(*rest)
    case(Square(a), *rest) = a + total_area_complete(*rest)

case def total_area_missing:  # ERR
    type(*shapes: Shape) -> float
    case() = 0.0
    case(Circle(r), *rest) = r + total_area_missing(*rest)

case def second_area_missing:  # ERR
    type(*shapes: Shape) -> float
    case() = 0.0
    case(_) = 0.0
    case(_, Circle(r), *rest) = r

case def area_star_case_complete:
    type(s: Shape) -> float
    case(Circle(r), *_) = r
    case(Square(a), *_) = a

case def area_star_case_missing:  # ERR
    type(s: Shape) -> float
    case(Circle(r), *_) = r

case def area_dubstar_case_complete:
    type(s: Shape) -> float
    case(Circle(r), **_) = r
    case(Square(a), **_) = a

case def area_dubstar_sig_complete:
    type(s: Shape, **opts: int) -> float
    case(Circle(r), **opts) = r
    case(Square(a), **opts) = a

# (a case without **kwargs doesn't handle calls that pass extra keyword arguments)
case def area_dubstar_sig_missing:  # ERR
    type(s: Shape, **opts: int) -> float
    case(Circle(r), **opts) = r
    case(Square(a)) = a

data Canvas(name: str):
    case def paint_complete:
        type(self, s: Shape, scale: float = ...) -> float
        case(self, Circle(r), scale=1.0) = scale * r
        case(self, Square(a), scale=1.0) = scale * a

    case def paint_missing:  # ERR
        type(self, s: Shape, scale: float = ...) -> float
        case(self, Circle(r), scale=1.0) = scale * r
        case(self, Square(a), scale) = scale * a

case def area_kwd_complete:
    type(s: Shape, *, scale: float = ...) -> float
    case(Circle(r), *, scale=1.0) = scale * r
    case(Square(a), *, scale=1.0) = scale * a

case def area_kwd_missing:  # ERR
    type(s: Shape, *, scale: float = ...) -> float
    case(Circle(r), *, scale=1.0) = scale * r
    case(Square(a), *, scale) = scale * a

# (a positional pattern with the name of a keyword-only parameter takes it)
case def area_kwd_positional_complete:
    type(s: Shape, *, scale: float = ...) -> float
    case(Circle(r), scale=1.0) = scale * r
    case(Square(a), scale=1.0) = scale * a

case def area_kwd_required_complete:
    type(s: Shape, *, scale: float) -> float
    case(Circle(r), *, scale) = scale * r
    case(Square(a), scale) = scale * a

case def area_kwd_shape_missing:  # ERR
    type(x: float, *, shape: Shape) -> float
    case(x, *, Circle(r) as shape) = x * r

case def area_kwd_shape_complete:
    type(x: float, *, shape: Shape) -> float
    case(x, *, Circle(r) as shape) = x * r
    case(x, *, Square(a) as shape) = x * a

case def area_dubstar_kwd_missing:  # ERR
    type(s: Shape, *, scale: float = ...) -> float
    case(Circle(r), **kwargs) = r
    case(Square(a)) = a

case def area_dubstar_kwd_complete:
    type(s: Shape, *, scale: float = ...) -> float
    case(Circle(r), **kwargs) = r
    case(Square(a), **kwargs) = a
"""

# (the self of a union's methods, which MyPy below Python 3 sees as the base class, on Python 3)
case_def_exhaustiveness_py3_snip = """
union Polygon:
    data Tri(base: float, height: float)
    data Quad(w: float, h: float)
    with:
        case def scaled_area_complete:
            type(self, k: float = ...) -> float
            case(Tri(b, h), k=1.0) = k * b * h / 2
            case(Quad(w, h), k=1.0) = k * w * h

        case def scaled_area_missing:  # ERR
            type(self, k: float = ...) -> float
            case(Tri(b, h), k=1.0) = k * b * h / 2
            case(Quad(w, h), k) = k * w * h

        case def kwd_area_complete:
            type(self, *, k: float = ...) -> float
            case(Tri(b, h), *, k=1.0) = k * b * h / 2
            case(Quad(w, h), *, k=1.0) = k * w * h

        case def kwd_area_missing:  # ERR
            type(self, *, k: float = ...) -> float
            case(Tri(b, h), *, k=1.0) = k * b * h / 2
            case(Quad(w, h), *, k) = k * w * h

        case def star_area_missing:  # ERR
            type(self, *ks: float) -> float
            case(Tri(b, h), *ks) = b * h / 2
            case(Quad(w, h)) = w * h
"""

addpattern_snip = '''
def factorial(0) = 1

addpattern def factorial(int() as n if n > 0) =
    """Compute n! where n is an integer >= 0."""
    n * factorial(n - 1)

match def typed_f(int(x)) -> int = x
addpattern def typed_f(str(s)) -> int = len(s)
addpattern def typed_f([]) -> int = 0
x: int = typed_f("abc")
y: str = typed_f(1)  # ERR

class A:
    def meth(self, 0) = 0
    addpattern def meth(self, n) = n

class B:
    def bmeth(self, 0) = 0
addpattern def B.bmeth(self, n) = n

def cc(0) = 0
copyclosure addpattern def cc(n) = n

def outer() -> None:
    def g(0) = 1
    addpattern def g(n) = n

def incompat(0) -> int = 0
addpattern def incompat(str(s)) -> str = s  # MYPY

def typed_normal(n: int, acc: int = 1) -> int:
    if n <= 1:
        return acc
    return typed_normal(n - 1, acc * n)
addpattern def typed_normal(0, acc=1) = acc

# (this used to crash MyPy's overload merging)
def redefined(0) = 0
addpattern def redefined(n) = n
assert redefined(1) == 1
def redefined(0) = 1  # MYPY
addpattern def redefined(n) = n + 1
'''

# (Coconut's generated code for all of these should type check cleanly, with no unused type: ignore comments)
match_signature_snip = '''
match def f(int(x)) = x
match def g(int(x), str(s), y=1) = s * x
match def h([a, b], *rest, flag=False) = a
match def num(int(n) or float(n)) = n
data Point(x, y)
match def area(Point(x, y)) = x * y

a: int = f(1)
b: str = g(1, "a", y=2)
c: str = g(s="a", x=1)
d: int | float = num(1.5)
f("a")  # ERR
g(1, 2)  # ERR
h([1, 2], 3, 4, flag=True)
h(a=[1, 2])  # ERR
num("1")  # ERR
area((1, 2))  # ERR
area(Point(1, 2))
# (a view pattern that applies one to something it doesn't match just doesn't match)
match f -> n in "abc":
    assert False
f -> n = 2
k: int = n
area(1, 2)  # ERR

def wrapper() -> None:
    match def inner(str(s)) = s
    inner(1)  # ERR

# (the function that addpattern def makes takes anything, as do methods and decorated functions)
match def multi(int(x)) = x
addpattern def multi(str(s)) = len(s)
multi("a")

class C:
    match def m(self, int(x)) = x
C().m("a")

@(f => f)
match def decorated(int(x)) = x
decorated("a")
'''

# (lines marked "# ERR" should get errors from both type checkers)
sentinel_snip = '''
MISSING = sentinel("MISSING")

def lookup(table: dict[str, int], key: str, default: int | MISSING = MISSING) -> int:
    if key in table:
        return table[key]
    if default is MISSING:
        raise KeyError(key)
    return default

def show(value: int | None | MISSING) -> str = match value:
    case is MISSING = "missing"
    case None = "none"
    case int(n) = str(n + 1)

def not_narrowed(value: int | MISSING) -> int = value  # ERR

assert lookup({"a": 1}, "a") + lookup({}, "a", 2) == 3
assert [MISSING, None, 1] |> map$(show) |> list == ["missing", "none", "2"]
lookup({}, "a", None)  # ERR
lookup({}, "a", "b")  # ERR
'''.lstrip()

clean_code_snip = '''
import xml.dom

x: int = 1
print(x)
match [first, *_] in [x, "a".nothing]:  # type: ignore
    print(first)
handler = missing_module.sub.Handler where:
    import missing_module.sub  # type: ignore
print(handler)
case def missing_submodule:
    type(n: int) -> object
    case(0):
        import xml.missing_submodule  # type: ignore
        return xml.missing_submodule
    case(_) = xml.dom.Node
print(missing_submodule(1))
y: int = match x:
    case 1 = 2
    case n = n + 1
class C:
    z: list[int] = match y:
        case 1 = []
        case n = [n]
    def __init__(self) -> None:
        self.x: str? = match C.z:
            case [n, *_] = str(n)
            case _ = None
print(C().x, y)
'''.lstrip()

generated_code_snip = '''
import typing

data Point(x: int, y: int)
data Star(a: int, *bs: int)
data OnlyStar(*cs: str)
data Defaults(a: int, b: int = 1)
data Vec(*pts: int):
    def __new__(cls, *pts: int) -> Vec = makedata(cls, *pts)
    def __eq__(self, other: object) -> bool = isinstance(other, Vec) and self.pts == other.pts
    def __hash__(self) -> int = hash(self.pts)
data Positive(n `isinstance` int if n > 0)
match data MPoint(int(x), int(y))
match data MRest(int(x), *rest)
match data MLeaf(int(v))
match data MTree(l `isinstance` MLeaf, v)

union Shape:
    data Circle(r: float)
    data Square(s: float)

def area(shape: Shape) -> float = match shape:
    case Circle(r) = 3 * r * r
    case Square(s) = s * s

union Expr:
    data Num(n: int)
    union Op:
        data Add(l: Expr, r: Expr)
        data Neg(e: Expr)

# (a '...' default in a case def's type(...) signature is fine for a parameter of any type)
case def scale_by:
    type(x: float, factor: float = ...) -> float
    case(x, factor=2.0) = x * factor
case def repeat_by:
    type(x: int, times: int = ...) -> int
    type(x: str, times: int = ...) -> str
    case(int(x), times=2) = x * times
    case(str(x), times=2) = x * times

# returning from every case of an exhaustive match shouldn't need a return after
#  it, and the names that patterns capture should get the types they match
def exhaustive(x: int | str) -> int:
    match x:
        case int(n):
            return n
        case str(s):
            return len(s)
union Either[A, B]:
    data Left(l: A)
    data Right(r: B)
def exhaustive_elems(e: Either[str, (int; int)], pair: (Shape; Shape)) -> int:
    match pair:
        case Circle(_), _:
            pass
        case [_, Circle(_)]:
            return 1
        case (Square(_), Square(_)):
            return 2
    match e:
        case Left(s):
            return len(s)
        case Right((a, b)):
            return a + b
def last_catch_all(x: int | str) -> int:
    match x:
        case int(n) if n > 0:
            return n
        case y:
            return len(str(y))
def captures(xs: typing.List[int], d: typing.Dict[str, float], pt: Point | None) -> float:
    match [a, b] + _ in xs:
        return a + b
    match {"k": v, **rest} in d:
        rest_d: typing.Dict[str, float] = rest
        return v + len(rest_d)
    match Point(x=px) or (px is int) in pt:
        return px
    return 0.0

class Box:
    __match_args__ = ("item",)
    def __init__(self, item: int) -> None:
        self.item = item
def classes(b: Box, v: int | str, clss: typing.Tuple[typing.Type[int], typing.Type[str]], cls: typing.Type[int] | typing.Type[str]) -> int:
    match Box(n) in b:
        return n + 1
    match m `isinstance` clss in v:
        return len(str(m))
    match k `isinstance` cls in v:
        return len(str(k))
    return 0

match def fact(0, acc) = acc
addpattern match def fact(n, acc) = fact(n - 1, acc * n)

class Holder:
    method: typing.ClassVar[typing.Callable[[Holder, int], int]]
def Holder.method(self, x: int) -> int = x
def Holder.undeclared(self) -> int = 1  # type: ignore

class Pairs:
    def pair(self, (int(i), str(s))) = i + len(s)
    match def first(self, [x] + _) = x
    @staticmethod
    def spair((int(i), str(s))) = i + len(s)
lazy import json

p: Point = Point(1, 2)
match p:
    case Point(x, y):
        q: Point = Point(x, y)
s = Star(1, 2, 3)
bs: typing.Tuple[int, ...] = s.bs
s2: Star = s._replace(a=5)
cs: typing.Tuple[str, ...] = OnlyStar("a", "b").cs
d: Defaults = Defaults(1)
v: Vec = Vec(1, 2)
pos: Positive = Positive(1)._replace(n=2)
a: float = area(Circle(1.0))
h: int = Holder().method(1)
j: str = json.dumps(1)
pr: int = Pairs().pair((1, "a")) + Pairs.spair((2, "b")) + Pairs().first([3])
mp: int = MPoint(1, 2).x + Positive(1).n
mr: typing.Tuple[typing.Any, ...] = MRest(1, 2).rest
ml: MLeaf = MTree(MLeaf(1), 2).l
ops: int = (-)(10, 3) + (//)(7, 2) + (&)(6, 3)
cmp: bool = (<)(1, 2) and (==)(1, 2)
div: float = (/)(1, 2)
scaled: float = scale_by(1.0) + scale_by(1.0, 3.0)
repeated: str = repeat_by("a") + repeat_by("b", 3) + str(repeat_by(1, times=2))
shape_variants: typing.Tuple[typing.Type[Circle] | typing.Type[Square], ...] = type(Circle(1.0)).__union__.__union_variants__
op_variants: typing.Tuple[typing.Type[Add] | typing.Type[Neg], ...] = Add.__union__.__union_variants__ + type(Neg(Num(1))).__union__.__union_variants__
expr_variants: typing.Tuple[typing.Type[Num] | typing.Type[Add] | typing.Type[Neg], ...] = Num.__union__.__union_variants__
wrong_union: typing.Type[Circle] = Circle.__union__  # ERR
wrong_op_variants: typing.Tuple[typing.Type[Add], ...] = Neg.__union__.__union_variants__  # ERR
wrong_field: str = MPoint(1, 2).x  # ERR
wrong_div: int = (/)(1, 2)  # ERR
wrong: str = Point(1, 2).x  # ERR
# (every case of a match expression that's assigned to something with a type annotation has to give that type)
def typed_matches(x: int | str, y: bool) -> typing.List[int]:
    name: str = match x:
        case int() = 1  # ERR
        case str(s) =
            up = s.upper()
            up
    sizes: typing.List[int] = match x:
        case int() = match y:
            case True = []
            case _ = [extra]  # ERR
        case str(s) =
            size = len(s + name)
            [size]
    where:
        extra = "1"
    size_type: typing.Final = match x:
        case 1 = 1
        case _ = 2
    wrong_size: str = size_type  # ERR
    return sizes
class TypedMatches:
    limit: typing.ClassVar[int] = match len("a"):
        case 1 = "one"  # ERR
        case n = n
    fin: typing.Final[typing.List[int]] = match len("a"):
        case 1 = []
        case n = [str(n)]  # ERR
    def __init__(self, x: int | str) -> None:
        self.fin = []  # ERR
        self.size: int = match x:
            case int(n) = n
            case _ = x  # ERR
shape_name: str = match type(Circle(1.0)).__name__:
    case "Circle" = 1  # ERR
    case other = other
unused: int = 1  # type: ignore  # ERR
class UnneededIgnores:
    field: int = 1  # type: ignore  # ERR
    def method(self, x: int) -> int = x  # type: ignore  # ERR
data UnneededIgnore(x: int)  # type: ignore  # ERR
'''
# (none of the names that compiled pattern-matching code defines for itself should ever be possibly unbound, which Pyright
#  reports by default, even though Coconut's own Pyright configuration doesn't, since names in a user's code can be)
generated_names_snip = '''
from typing import Optional

data Pair(a, b)

class Box:
    __match_args__ = ("item",)
    def __init__(self, item) -> None:
        self.item = item

def neg(x: Optional[int]) -> int:
    match x:
        case int(n) if n < 0:
            return -n
        case _:
            return 0

def neg_expr(x: Optional[int]) -> int = match x:
    case int(n) if n < 0 = -n
    case _ = 0

def same_boxes(x) -> bool:
    match x:
        case [Box(a), Box(a)]:
            return True
    return False

def unpair(x) -> int:
    match x:
        case Pair(Pair(a, _), b):
            return a + b
    return 0

match def make(klass, arg=None) = klass(arg)

case def describe:
    case(Pair(a, b), key=1) = (a, b, key)
    case(int() as n, *, flag=False) = (n, flag)

# names that every case that doesn't return assigns
union Opt:
    data Some(n: int)
    data Non()
def get_opt(n: int) -> Opt = Some(n) if n else Non()
def assign_in_all(opt: Opt, n: int | str | None) -> int:
    match opt:
        case Some(n):
            width = n
        case Non():
            width = 0
    match n:
        case int():
            (height, depth) = (1, 1)
        case str(s):
            depth = height = len(s)
        case _:
            height: int = 0
            if width:
                depth = 1
            else:
                depth = 2
    match get_opt(1):
        case Some(0):
            raise ValueError()
        case Some(n):
            for i in range(n):
                match get_opt(i):
                    case Some(m) if m > 1:
                        area = m
                    case Some(_):
                        break
                    case Non():
                        area = i
                print(area)
            volume = 1
    else:
        volume = 0
    match opt:
        case Non():
            return 0
        case Some(n):
            mass = n
    total = match get_opt(1):
        case Some(n) = n
        case Non() = 0
    return width + height + depth + volume + mass + total
'''
# (Pyright should see the types that the patterns in pattern-matching functions match, and so what they return)
pyright_match_funcs_snip = '''
def pair((int(i), str(s))) = i + len(s)
class C:
    def pair(self, (int(i), str(s))) = i + len(s)
a: str = pair((1, "a"))  # ERR
b: str = C().pair((1, "a"))  # ERR
c: int = pair((1, "a")) + C().pair((1, "a"))
'''

# (lines marked "# ERR" should get Pyright errors, which shows that Pyright knows the types of the names that the patterns bind)
pyright_match_comps_snip = '''
from typing import Dict, List, Tuple
data Pt(x: int, name: str)
dicts: List[Dict[str, int]] = [{"k": 1}]
pairs: List[Tuple[int, List[str]]] = [(1, ["a", "b"])]
pt_lists: List[List[Pt]] = [[Pt(1, "a")]]
a: List[int] = [v for {"k": v} in dicts]
b: List[str] = [v for {"k": v} in dicts]  # ERR
c: List[Tuple[int, str]] = [(i, s) for (i, [s] + _) in pairs]
d: List[Tuple[str, int]] = [(i, s) for (i, [s] + _) in pairs]  # ERR
e: List[List[str]] = [ss for (_, [_] + ss) in pairs]
f: List[List[int]] = [ss for (_, [_] + ss) in pairs]  # ERR
g: List[List[Pt]] = [rest for [Pt(_, _), *rest] in pt_lists]
h: List[List[int]] = [rest for [Pt(_, _), *rest] in pt_lists]  # ERR
i: List[int] = [x for [Pt(x, _)] + _ in pt_lists]
j: List[str] = [x for [Pt(x, _)] + _ in pt_lists]  # ERR
k: Dict[int, List[str]] = {n: ss for (n, [_, *ss]) in pairs}
l: Dict[str, List[str]] = {n: ss for (n, [_, *ss]) in pairs}  # ERR
m: List[int] = [n for (int() as n, _) in pairs if n > 0]
n: List[str] = [x.name for Pt(_, _) as x in pt_lists[0]]
o: List[int] = [x.name for Pt(_, _) as x in pt_lists[0]]  # ERR
def first_name_and_rest(pts: List[Pt]) -> Tuple[str, List[Pt]]:
    match [Pt(_, name), *rest] in pts:
        return name, rest
    return "", []
def first_x_and_rest(pts: List[Pt]) -> Tuple[str, List[str]]:
    match [Pt(x, _)] + rest in pts:
        return x, rest  # ERR
    return "", []
'''

pyright_match_cases_snip = '''
from typing import List, NamedTuple, Tuple
data Pair(x: int, y: int)
data Triple(x: int, y: int, z: int)
def total(xs: Tuple[int, ...]) -> int:
    match xs:
        case (a,):
            return a
        case (a, b):
            return a + b
        case (a, b, c):
            s: str = c  # ERR
            return a + b + c
        case other:
            o: Tuple[str, ...] = other  # ERR
            return len(other)
def total_str(xs: Tuple[int, ...]) -> str = match xs:
    case (a,) = str(a)
    case (a, b) = str(a + b)
    case (a, b, c) = c  # ERR
    case _ = ""
def scaled(pair: (Pair | Triple; Tuple[int, ...])) -> int:
    match pair:
        case (Pair(x, y), (n,)):
            return x * n
        case (Triple(x, y, z), (n, m)):
            s: str = z  # ERR
            return z * m
        case (Pair(x, y), (n, m, k)):
            t: str = k  # ERR
            return y * k
    return 0
case def pair_or_seq_total:
    case(Pair(x, y)) = x + y
    case((a, b, c)) = a + b + c
    case((a, b, c, d)) = a + b + c + d
    case(_) = 0
class Token(NamedTuple):
    kind: str
    pos: int
def number(tokens: List[Token]) -> int = match tokens:
    case [Token("num", pos), *_] = pos.end  # ERR
    case [Token(kind, pos=pos)] = pos + kind  # ERR
    case _ = 0
'''

# (type checkers' errors about these should be in terms of the Coconut code)
type_checker_messages_snip = '''
union Shape:
    data Circle(r: float)
    data Square(s: float)

def add(x: int, y: int) -> int = x + y
case def area:
    type(shape: Shape) -> float
    case(Circle(r)) = r
a: int = (.+1)
b: int = (a=1, b="x")
c: int = add$(?, 1)
def sign(x: int | str) -> int:
    match x:
        case int(): return x
def fact(n: int, acc: int) -> int:
    match 0 in n:
        return acc
    match int() in n if n > 0:
        return fact(n - 1, acc * n)
'''

# (type checkers should report the sequence patterns that only match strings under Coconut's old rules, but no others)
string_patterns_snip = '''
from typing import Any, Dict, Iterable, List, Sequence, Tuple, Union
from typing_extensions import Literal
data Token(text: str)
data Tokens(texts: List[str])
data Box[T](item: T)
def tokenize(source: str) -> List[str] = match source:
    case "" = []
    case [c] + rest = [c] + tokenize(rest)  # ERR
def stmts(source: str, data_: bytes, letter: Literal["a", "b"], sources: List[str]) -> int:
    match source:
        case "":
            return 0
        case [_, _]:  # ERR
            return 2
        case "a" + rest:
            return len(rest)
    [first] + rest = source  # ERR
    :match [_, *_] = data_  # ERR
    match [_] in letter:  # ERR
        return 1
    match (a, b) not in source:  # ERR
        return 3
    for [x] + y in sources:  # ERR
        print(x, y)
    if source matches [_, _]:  # ERR
        return 4
    return 5 if source not matches [_] + _ else 6  # ERR
case def count:
    type (source: str) -> int
    case("") = 0
    case([_] + rest) = 1 + count(rest)  # ERR
def ignored(source: str) -> bool:
    match source:
        case [c] + rest:  # type: ignore
            print(c, rest)
    return source matches [_]  # type: ignore
def not_strings(
    anything: Any,
    obj: object,
    either: Union[str, List[str]],
    maybe: Union[str, Any],
    seq: Sequence[str],
    it: Iterable[str],
    pair: Tuple[str, str],
    untyped,
):
    match anything:
        case [x] + _: print(x)
    match obj:
        case [x] + _: print(x)
    match either:
        case [x] + _: print(x)
    match either:
        case str(): print("string")
        case [_, _]: print("list")
    match maybe:
        case [x] + _: print(x)
    match seq:
        case [x] + _: print(x)
    match it:
        case [x] + _: print(x)
    match pair:
        case (x, y): print(x, y)
    match untyped:
        case [x] + _: print(x)
    print(anything matches [_], obj matches [_], either matches [_], maybe matches [_], seq matches [_], it matches [_])
case def either_way:
    type (source: str, n: int) -> int
    type (source: List[str], n: int) -> int
    case("", _) = 0
    case([_] + _, _) = 1
    case(_, n) = n
def nested_token(token: Token) -> str = match token:
    case Token([c] + _) = c  # ERR (nested)
    case _ = ""
def nested_box(box: Box[str]) -> int = match box:
    case Box([c]) or Box(["a", c]) = len(c)  # ERR (nested)
    case _ = 0
def nested_items(sources: List[str]) -> int = match sources:
    case [[c, _], _] = len(c)  # ERR (nested)
    case _ = 0
def nested_values(sources: Dict[str, str]) -> int = match sources:
    case {"a": [c, _]} = len(c)  # ERR (nested)
    case _ = 0
def not_none(maybe_strs: Union[List[str], None], both: Union[List[str], int, None]) -> int:
    if both not matches [_, *_] or int():
        return 0
    strs_len = len(maybe_strs) if maybe_strs matches [_, *_] else 0
    return strs_len + (both if both matches int() else len(both))
def nested_not_strings(tokens: Tokens, box: Box[List[str]], either: Box[Union[str, List[str]]], anything: Any):
    match tokens:
        case Tokens([c] + _): print(c)
    match box:
        case Box([c] + _): print(c)
    match either:
        case Box([c] + _): print(c)
    match anything:
        case Box([c] + _): print(c)
        case [[c], _]: print(c)
'''

pyright_sections_snip = '''
from typing import Awaitable, Dict, List, NamedTuple, Tuple
class P(NamedTuple):
    x: int
    name: str
ps = [P(1, "a")]
a: List[int] = ps |> map$(.x) |> list
b: List[str] = ps |> map$(.x) |> list  # ERR
c: List[List[str]] = ["a,b"] |> map$(.split(",")) |> list
d: List[str] = ["a,b"] |> map$(.split(",")) |> list  # ERR
e: List[str] = ps |> map$(.name.upper()) |> list
f: P = max(ps, key=.x)
g = ps |> map$(.y) |> list  # ERR
h = map$(.name) ..> list
i = map$(x => x + 1) ..> list
j = sorted$(key=x => x.real)
k = collectby$(.name, value_func=.x)
l = map$(.split() ..*> (def (a, *_) => a))
class C:
    sep = ","
    split_on_sep = (.split(sep))
class Q(NamedTuple):
    ps: List[P]
qs = [Q([P(1, "a")])]
m: List[P] = qs |> map$(.ps[0]) |> list
n: List[int] = qs |> map$(.ps[0]) |> list  # ERR
o: List[List[P]] = qs |> map$(.ps[1:]) |> list
r: List[str] = [[1, 2]] |> map$(.$[0]) |> list  # ERR
s: List[P] = qs |> map$(.ps$[0]) |> list
t: List[int] = [1, 2] |> filter$(. > 1) |> list
u: List[str] = [1, 2] |> filter$(. > 1) |> list  # ERR
v: List[str] = ["a"] |> enumerate |> map$(.[1]) |> list
w: List[int] = ["a"] |> enumerate |> map$(.[1]) |> list  # ERR
x: List[int] = [1, 2] |> filter$(1 < .) |> list
y: List[str] = [1, 2] |> filter$(1 < .) |> list  # ERR
z: List[P] = ps |> map$(.x -= 1) |> list
aa = ps |> map$(.x = "a") |> list  # ERR
ab: P = ps[0] |> (.name = "b") |> (.x += 1)
ac = ps[0] |> (.nope = 1)  # ERR
ad = ps[0] |> (.name = "b") |> (.x *= 2.5)  # ERR
class D:
    amt = 1
    ae = ps |> map$(.x -= amt) |> list
    af = ps[0] |> (.x -= amt)
ag: List[int] = ["a"] |> enumerate |> map$(def ((i, s)) => i) |> list
ah: List[str] = ["a"] |> enumerate |> map$(def ((i, s)) => i) |> list  # ERR
ai: List[str] = {"a": 1}.items() |> map$(def ([k, _]) => k) |> list
aj: List[int] = [1, 2] |> map$(def (x) => x + 1) |> list
ak: List[str] = [1, 2] |> map$(def (x) => x + 1) |> list  # ERR
al: List[P] = sorted(ps, key=(def (p) => p.x))
am = ps |> map$(def (p) => p.y) |> list  # ERR
an = def (x) => x + 1
ao: int = an(1)
ap = [1] |> map$(def (x) => x + undefined_name) |> list  # ERR  # NOQA
class E:
    f = def (x) => x * 2
    swap = def ((a, b)) => (b, a)
    __repr__ = def (self) => "E()"
    ys: List[int] = [1, 2] |> map$(def (x) => x + 1) |> list
aq = E.f(1)
ar: str = repr(E())
as_ = E().f(1)  # ERR
at: List[str] = map$(str)([1]) |> list
au: List[int] = map$(.+1)([1]) |> list
av: List[str] = map$(.+1)([1]) |> list  # ERR
aw: List[int] = (map$(.[0]) ..> list)(ps)
ax: List[int] = map$((+))([1], [2]) |> list
ay = map$(len)([1])  # ERR
az: List[int] = (filter$(. > 0) ..> list)([1])
ba: List[int] = filter$(bool)([1]) |> list
bb: List[int] = starmap$((+))([(1, 2)]) |> list
bc: List[int] = scan$((+))([1, 2]) |> list
bd: int = (range ..> filter$((.%2) ..> (.==0)) ..> sum)(0, 5)
be: List[str] = (filter$(len) ..> list)(["a"])
bf: List[Dict[str, int]] = [[1]] |> fmap$(zip$(["a"]) ..> dict)
bg: List[Dict[int, str]] = [[1]] |> fmap$(zip$(["a"]) ..> dict)  # ERR
bh: List[Tuple[str, float, int]] = zip$(["a"], [2.5], strict=True)([1]) |> list
bi: List[Tuple[str, int, float]] = zip$(["a"])([1], [2.5]) |> list
bj: List[Tuple[str, int]] = zip$(["a"], [2.5])([1]) |> list  # ERR
bk = zip$(["a"])(1)  # ERR
bl = zip$(1)(["a"])  # ERR
bm: List[Awaitable[int]] = [1] |> map$(async def (x) => x + 1) |> list
bn: List[int] = [1] |> map$(async def (x) => x + 1) |> list  # ERR
'''

pyright_dict_literals_snip = '''
from typing import Dict
counts = {"a": 1}
counts["b"] = 2
counts["a"] += 1
zeros = {k: 0 for k in ("x", "y")}
zeros["z"] = 1
merged = {**counts, "c": 3}
merged["d"] = 4
nested = {"p": {"q": 1}}
nested["r"] = {"s": 2}
counts[1] = 2  # ERR
wrong: Dict[str, int] = {"a": "b"}  # ERR
wrong_comp: Dict[str, int] = {k: "v" for k in "ab"}  # ERR
'''

lazy_lists_snip = '''
from typing import List, Optional
def f(opt: Optional[List[int]]) -> None:
    chain = [1] :: (opt?[0] ?? 2,) :: [opt?[1] ?? 3] :: (opt?[2] ?? 4, 5)
    lists = (| (opt?[0] ?? 1,), [opt?[1] ?? 2], (opt?[2] ?? 3,), (4,) |)
    items = (| opt?[0] ?? 1, *(opt?[1:] ?? []), *(| opt?[1] ?? 2, *(| opt?[2] ?? 3 |) |) |)
    none_aware = [opt?[0] ?? 1] :: ([opt?[1] ?? 2] :: ([opt?[2] ?? 3] :: ([opt?[3] ?? 4] :: (opt?[4] ?? 5,))))
    nested = [1] :: ([2] :: ([3] :: ([4] :: ([5] :: ([6] :: ([7] :: ([8] :: ([9] :: (10,)))))))))
    lists_nested = (| 1, (| 2, (| 3, (| 4, (| 5, (| 6, (| 7, (| 8, (| 9, (| 10 |) |) |) |) |) |) |) |) |) |)
    indexed = (| (| (| (| (| (| (| 1 |)$[0] |)$[0] |)$[0] |)$[0] |)$[0] |)$[0] |)$[0]
    right: List[List[int]] = [[indexed], list(chain), [x for xs in lists for x in xs], list(items), list(none_aware), list(nested), [len(list(lists_nested))]]
    chain_wrong: List[str] = list(chain)  # ERR
    lists_wrong: List[str] = [x for xs in lists for x in xs]  # ERR
    items_wrong: List[str] = list(items)  # ERR
    none_aware_wrong: List[str] = list(none_aware)  # ERR
    nested_wrong: List[str] = list(nested)  # ERR
    indexed_wrong: str = indexed  # ERR
'''

class_kwargs_snip = '''
from abc import ABCMeta
class Base:
    def __init_subclass__(cls, flag: bool = False, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
    def m(self) -> int:
        return 1
class Mixin:
    def n(self) -> str:
        return ""
class Sub(Base, Mixin, metaclass=ABCMeta, flag=True):
    pass
x: int = Sub().m()
s: str = Sub().n()
b: Base = Sub()
class Gen[T](Base, metaclass=ABCMeta):
    def get(self, t: T) -> T:
        return t
g: int = Gen[int]().get(1)
class NoBases(metaclass=ABCMeta):
    pass
nb: NoBases = NoBases()
y: str = Sub().m()  # ERR
z = Sub().nope  # ERR
w: str = Gen[int]().get(1)  # ERR
'''

imported_bases_defs_snip = """
from typing import NamedTuple, TypedDict
class HasX(TypedDict):
    x: int
class Point(NamedTuple):
    x: int
class Plain:
    x: int = 1
"""

# (type checkers only allow annotations in the bodies of classes that inherit from a TypedDict, wherever that's from)
imported_bases_snip = """
from imported_bases_defs import HasX, Point, Plain
class HasY(HasX):
    y: int
class HasZ[T](HasY, total=False):
    z: T
class SubPoint(Point):
    y: int = 2
class SubPlain(Plain):
    y: int = 2
xy: HasX = HasY(x=1, y=2)
xyz: HasZ[str] = HasZ(x=1, y=2, z="a")
no_y = HasY(x=1)  # ERR
wrong_x = HasY(x="a", y=2)  # ERR
total: int = xyz["x"] + SubPoint(1).y + SubPlain().x
"""

# (what Coconut generates in the body of a class isn't a member of it for type checkers, so a class implements a Protocol
#  whenever it has what the Protocol's source says that it does)
protocol_members_snip = '''
from typing import List, Protocol
one: int = 1
things: List[object] = [1]
class HasAll(Protocol):
    is_int: bool = things[0] matches int(_)
    ints: List[int] = [x for int(x) in things]
    total: int = [1, 2] |> map$(def (x: int) => x + one) |> sum
    fallback: int = match things[0]:
        case int(x) = x
        case _ = 2
    called: int = (def (x) => y = x; y + one)(2)
    pair_called: int = (def ((x, y)) => z = x; z + y)((1, 2))
    copyclosure def plus_one(self, x: int) -> int = x + one
    def countdown(self, n: int) -> int = self.countdown(n - 1) if n else 0
    def call(self, func: int -> int = (def (x) => x), flag: bool = one matches 1 | 2) -> int = func(1)
    case def show:
        type(self, x: int) -> str
        type(self, x: str) -> str
        case(self, int(x)) = str(x)
        case(self, str(x)) = x
    def stub(self, x: int) -> int: ...
    @property
    def stub_prop(self) -> str:
        """Doc."""
        ...
class ImplementsAll:
    is_int: bool
    ints: List[int]
    total: int
    fallback: int
    called: int
    pair_called: int
    def __init__(self):
        self.is_int = True
        self.ints = []
        self.total = self.fallback = self.called = self.pair_called = 1
    def plus_one(self, x: int) -> int = x + 1
    def countdown(self, n: int) -> int = 0
    def call(self, func: int -> int = x => x, flag: bool = True) -> int = 1
    case def show:
        type(self, x: int) -> str
        type(self, x: str) -> str
        case(self, x) = str(x)
    def stub(self, x: int) -> int = x
    @property
    def stub_prop(self) -> str = "a"
class NoTotal(ImplementsAll):
    total: str  # type: ignore
has_all: HasAll = ImplementsAll()
no_total: HasAll = NoTotal()  # ERR
# (statement lambdas in the body of a class aren't methods, so their first parameters aren't self, except to those named so)
class HasLambdas:
    n: int = 1
    add: int -> int = def (x) => y = x; y + one
    typed = def (x: int) -> int => y = x; y + one
    adders: List[int -> int] = [def (x) => y = x + n; y for n in range(2)]
    get_n = def (self) => n = self.n; n + 1
    wrong: int -> int = def (x: int) -> int => y = x; y.nope  # ERR
assert ImplementsAll().total == 1 == HasLambdas().get_n() - 1
'''

# (lines marked "# ERR" should get errors from both type checkers on every target, and lines marked "# MYPY" only
#  from MyPy, which doesn't infer the variance of a data type's type parameters, and so treats them all as invariant)
# (what's wrong here has to be an error, and nothing else)
type_unions_snip = r"""
import re
from typing import Any, List, cast
from typing_extensions import Annotated, Annotated as An, assert_type

class A
class B
class C

def narrow(x: A | B | int | None, y: object, cls: type[A], any_cls: Any) -> None:
    if isinstance(x, A | B):
        assert_type(x, A | B)
    else:
        assert_type(x, int | None)
    if x `isinstance` (B | None):
        assert_type(x, B | None)
    if x |> isinstance$(?, int | None):
        assert_type(x, int | None)
    if isinstance(y, A | (B | C)):
        assert_type(y, A | B | C)
    if isinstance(y, cls | None):
        assert_type(y, A | None)
    if isinstance(y, list | any_cls):
        print(y)
    if issubclass(cls, B | C):
        print(cls)

def casts(x: object) -> None:
    assert_type(cast(A | B, x), A | B)
    assert_type(cast(List[int | None] | None, x), List[int | None] | None)
    assert_type(x |> cast$(A | B), A | B)
    if TYPE_CHECKING:
        cast(A | B, x).upper()  # ERR

# '|' in an annotation can also be between things that aren't types
class Note[T]:
    def __init__(self, flags: T, *rest: object) -> None: ...

flags = re.I

def annotated(
    x: Annotated[int | None, flags | re.M, Note(re.I | re.M, int, {1} | {2})],
    y: Annotated[Note[A | B], Note(Note[A | None])],
    z: An[int, flags | re.M, lambda x: isinstance(x, A | B)],
) -> None:
    assert_type(x, int | None)
    assert_type(y, Note[A | B])
    assert_type(z, int)
    if TYPE_CHECKING:
        z.upper()  # ERR
"""

unpacking_comprehensions_snip = """
from typing import Dict, Generator, Iterator, List, Set, assert_type
def f(xs: List[int], it: Iterator[str], ds: List[Dict[str, int]]) -> None:
    lazy_xs = (| x for x in xs |)
    assert_type((| *lazy_xs for _ in range(2) |), reiterable[int])
    assert_type((| *it for _ in range(2) |), reiterable[str])
    assert_type([*lazy_xs for _ in range(2)], List[int])
    assert_type({*it for _ in range(2)}, Set[str])
    assert_type((*xs for _ in range(2)), Generator[int, None, None])
    assert_type({**d for d in ds}, Dict[str, int])
"""

# (nothing that Coconut generates for a data type is an error for MyPy's --strict)
strict_data_snip = '''
data Plain(x: int, y: str = "a")
data Generic[T](x: T)
data Starred(x: int, *xs: int)
data GenericStarred[T](x: T, *xs: T)
data Untyped(x, y)
data Empty()
class Base: pass
data FromBase(x: int) from Base
match data Matched(int(x), str(y))
union Shape:
    data Circle(r: int)
    data Shared(r: int, *rs: int):
        def __add__(self, other: object) -> int = 1
    match data MatchedVariant(int(z))
    class ClassVariant
    with:
        def total(self) -> int = 1
        def __hash__(self) -> int = 1
        def __repr__(self) -> str = "a"
class Outer:
    data Inner(x: int, inner: Inner?)
class SubPlain(Plain): pass
sub: SubPlain = SubPlain(1)
x: int = sub.x + Generic(1).x + Starred(1, 2).xs[0] + GenericStarred(1, 2).x + hash(Plain(1))
same: bool = Plain(1) == Plain(1, "a") and Plain(1) != Plain(2)
wrong: str = Plain(1).x  # ERR
'''

generic_data_snip = '''
import typing
data Pair[A, B](x: A, y: B)
union Maybe[A]:
    data Nothing()
    data Just(x: A)
union Either[A, B]:
    data Left(a: A)
    data Right(b: B)
    with:
        def is_left(self) -> bool = self `isinstance` Left
union Num[N <: int]:
    data Zero()
    data Some(n: N, label: str)
data WithDefault[A](x: A, n: int = 0):
    def get(self) -> A = self.x
data Starred[A](first: int, *rest: A)
data Partly[A](x: A, untyped)
data Odd[T](cls: T, count: int, index: str)
union Tree[A]:
    data Leaf(value: A)
    data Node(left: Tree[A], right: Tree[A])
    with:
        def first(self) -> A:
            match self:
                case Leaf(value):
                    return value
                case Node(left, _):
                    return left.first()
        def depth(self, /, start: int = 0, *, step: int = 1) -> int:
            match self:
                case Leaf(_):
                    return start
                case Node(left, _):
                    return left.depth(start + step, step=step)
def tree_sum(t: Tree[int]) -> int:
    match t:
        case Leaf(v):
            return v
        case Node(l, r):
            return tree_sum(l) + tree_sum(r)
    raise TypeError(t)
def maybe_get(m: Maybe[int]) -> int:
    match m:
        case Just(x):
            return x
        case Nothing():
            return 0
    raise TypeError(m)
def left_or(e: Either[int, str], default: int) -> int:
    match e:
        case Left(a):
            return a
        case Right(_):
            return default
    raise TypeError(e)
p = Pair(1, "a")
p_typed: Pair[int, str] = p
px: int = p.x
py: str = p.y
p0: int = p[0]
unpacked_x, unpacked_y = p
unpacked: str = unpacked_y
replaced: Pair[int, str] = p._replace(x=2)
as_dict: typing.Dict[str, typing.Any] = p._asdict()
fields: typing.Tuple[str, ...] = Pair._fields
as_tuple: typing.Tuple[int, str] = p
j = Just(1)
j_typed: Just[int] = j
jx: int = j.x
m1: Maybe[int] = Just(1)
m2: Maybe[int] = Nothing()
e1: Either[int, str] = Left(1)
e2: Either[int, str] = Right("a")
is_left: bool = e1.is_left()
s = Some(True, "one")
s_typed: Some[bool] = s
sn: bool = s.n
z: Num[bool] = Zero()
w = WithDefault("a")
w_typed: WithDefault[str] = w
wx: str = w.get()
wn: int = w.n
st = Starred(1, "a", "b")
st_rest: typing.Tuple[str, ...] = st.rest
st_first: int = st.first
pt = Partly(1, 2)
ptx: int = pt.x
pt_untyped: str = pt.untyped
odd = Odd([1], 2, "3")
odd_cls: typing.List[int] = odd.cls
odd_count: int = odd.count
odd_index: str = odd.index
tr: Tree[int] = Node(Leaf(1), Node(Leaf(2), Leaf(3)))
first: int = tr.first()
depth: int = tr.depth(1, step=2)
bad_first: str = tr.first()  # ERR
total: int = tree_sum(tr) + maybe_get(m1) + maybe_get(m2) + left_or(e1, 0) + left_or(e2, 5)
bad1: Maybe[int] = Just("a")  # ERR
bad2: Num[int] = Some("a", "b")  # ERR
bad3: Pair[int, str] = Pair("a", "b")  # ERR
bad4 = Pair(1)  # ERR
p.x = 3  # ERR
bad5: Tree[int] = Node(Leaf("a"), Leaf(1))  # ERR
bad6 = Some(1, 2)  # ERR
bad7: str = p.x  # ERR
bad8: int = p[1]  # ERR
bad9: str = j.x  # ERR
bad10: int = w.get()  # ERR
bad11: str = odd.count  # ERR
bad12: typing.Tuple[int, ...] = st.rest  # ERR
bad13: str = maybe_get(Just("a"))  # ERR
bad14: Either[int, str] = Left("a")  # ERR
# (a union's __union__ is the class that its variants inherit from, generic in Any, which has its __union_variants__)
maybe_variants: typing.Tuple[type, ...] = type(m1).__union__.__union_variants__ + Just.__union__.__union_variants__
either_union: type = Left(1).__union__
bad15: typing.Type[Just[int]] = Just.__union__  # ERR
bad16: int = type(e2).__union__.__union_variants__  # ERR
data Box[A](x: A):
    def has(self, y: A) -> bool = self.x == y
data Handler[A](f: A -> None)
data Out[A](x: A):
    def get(self) -> A = self.x
    def map[B](self, f: A -> B) -> Out[B] = Out(f(self.x))
nothing: Maybe[typing.Never] = Nothing()
box_has: bool = Box(1).has(2)
mapped: Out[str] = Out(1).map(str)
def never_as_int() -> Maybe[int] = nothing  # MYPY
def bool_as_int(m: Maybe[bool]) -> Maybe[int] = m  # MYPY
def just_bool_as_int(j: Just[bool]) -> Just[int] = j  # MYPY
def pair_up(p: Pair[bool, bool]) -> Pair[int, object] = p  # MYPY
def out_up(o: Out[bool]) -> Out[int] = o  # MYPY
def handler_down(h: Handler[int]) -> Handler[bool] = h  # MYPY
def bad_maybe(m: Maybe[object]) -> Maybe[int] = m  # ERR
def bad_just(j: Just[object]) -> Just[int] = j  # ERR
def bad_pair(p: Pair[int, object]) -> Pair[int, int] = p  # ERR
def bad_box_up(b: Box[bool]) -> Box[int] = b  # ERR
def bad_box_down(b: Box[int]) -> Box[bool] = b  # ERR
def bad_handler_up(h: Handler[bool]) -> Handler[int] = h  # ERR
'''

# (with enough variants that MyPy would never finish if it compared the fields of each one with those of all of the others)
large_unions_snip = '''
union Doc[T]:
    data Leaf(x: T)
    data Leaf2(x: T, name: str)
{doc_variants}    with:
        def chain[U](self, func: T -> Doc[U]) -> Doc[U] = bind(self, func)
        def transform[U](self, func: T -> U) -> Doc[U] = bind(self, x => Leaf(func(x)))
def bind[T, U](doc: Doc[T], func: T -> Doc[U]) -> Doc[U]:
    match doc:
        case Leaf(x):
            return func(x)
        case _:
            return Many0(())
def all_of[T](doc: Doc[T]) -> Doc[T]:
    match doc:
        case Leaf(x):
            return Leaf(x)
        case Leaf2(x, name):
            return Leaf2(x, name)
{doc_cases}case def leaves:
    type(doc: Doc[int]) -> int
    case(Leaf(x)) = x
    case(Leaf2(_, name)) = name  # ERR
    case(Same0(Leaf(x))) = x
    case(Same0(doc)) = leaves(doc)
    case(Pair0((doc, x))) = leaves(doc) + x
    case(Many0(docs)) = sum(map(leaves, docs))
    case(Func0(func)) = func("a") |> leaves  # ERR
    case(Two0(left, right)) = leaves(left) + right  # ERR
    case(_) = 0
def unhandled(doc: Doc[int]) -> int:  # ERR
    match doc:  # ERR
        case Leaf(x):
            return x
        case Same0(Leaf(x)):
            return x
nested: Doc[int] = Two0(Same0(Same1(Two1(Leaf(1), Same0(Leaf(2))))), Two0(Leaf(3), Same1(Leaf(4))))
nested_err: Doc[int] = Two0(Same0(Same1(Two1(Leaf(1), Same0(Leaf("a"))))), Leaf(3))  # ERR
def chained(a: Doc[int], b: Doc[str], c: Doc[int]) -> Doc[str] =
    a.chain(x => b.chain(y => c.chain(z => b.transform(_ => y + str(x + z)))))
def chained_err(a: Doc[int], b: Doc[str], c: Doc[int]) -> Doc[str] =
    a.chain(x => b.chain(y => c.chain(z => a)))  # ERR
union Expr:
    data Num(n: int)
    data Name(name: str)
{expr_variants}case def value:
    type(expr: Expr) -> int
    case(Num(n)) = n
    case(Name(name)) = name  # ERR
{expr_cases}def fields(two: Two0[int], many: Many0[int], add: Add0) -> Doc[int]:
    left, right = two
    add.left.nope  # ERR
    many.docs[0].nope  # ERR
    left.nope  # ERR
    return left
'''.format(
    doc_variants="".join(
        """
    data Same{i}(doc: Doc[T])
    data Many{i}(docs: tuple[Doc[T], ...])
    data Pair{i}(pair: (Doc[T]; T))
    data Func{i}(func: T -> Doc[T])
    data Two{i}(left: Doc[T], right: Doc[T])
""".format(i=i)[1:] for i in range(4)
    ),
    doc_cases="".join(
        """
        case Same{i}(doc):
            return Same{i}(doc)
        case Many{i}(docs):
            return Many{i}(docs)
        case Pair{i}(pair):
            return Pair{i}(pair)
        case Func{i}(func):
            return Func{i}(func)
        case Two{i}(left, right):
            return Two{i}(left, right)
""".format(i=i)[1:] for i in range(4)
    ),
    expr_variants="".join(
        """
    data Add{i}(left: Expr, right: Expr)
    data Neg{i}(expr: Expr)
    data Call{i}(name: str, args: tuple[Expr, ...])
""".format(i=i)[1:] for i in range(6)
    ),
    expr_cases="".join(
        """
    case(Add{i}(Num(n), Num(m))) = n + m
    case(Add{i}(left, right)) = value(left) + value(right)
    case(Neg{i}(expr)) = -value(expr)
    case(Call{i}(_, args)) = sum(map(value, args))
""".format(i=i)[1:] for i in range(6)
    ),
)

# (FIRST is replaced with the type that Pyright looks at before any of the unions, since what it makes of them can depend on that;
#  this is just for Pyright, since to MyPy, the type parameters of anything that inherits from a tuple of them are invariant, as for
#  any generic NamedTuple, which is because of what it thinks of tuple.__lt__ and NamedTuple._replace)
recursive_unions_snip = '''
import typing as T
def first(x: FIRST) -> int = 1
union Parser[A]:
    data Pure(x: A)
    data Lazy(thunk: () -> Parser[A])
    data Alt(left: Parser[A], right: Parser[A])
    data Many(parsers: T.Sequence[Parser[A]], label: str)
    data Choice(*parsers: Parser[A])
    with:
        @staticmethod
        def of(x: int) -> Parser[int] = Pure(x)
        def me(self) -> Parser[A] = self
        def map[B](self, f: A -> B) -> Parser[B] = Lazy(() => Alt(self.map(f), self.map(f)))
union Bare[A]:
    data Opaque(x: T.Any)
    data Both(l: Bare, r: Bare)
union Stmt[A]:
    data Ex(e: Expr[A])
    data Then(s: Stmt[A], t: Stmt[A])
union Expr[A]:
    data Lit(x: A)
    data Do(s: Stmt[A])
    union Binary:
        data Add(l: Expr[A], r: Expr[A])
        data Neg(x: Binary[A])
class Base
class Outer:
    union Tree[K, V] from Base:
        data Leaf()
        data Fork(l: Tree[K, V], item: (K; V), r: Tree[K, V])
        data Indexed(trees: T.Sequence[Tree[K, V]]):
            def __getitem__(self, i: int) -> Outer.Tree[K, V] = self.trees[i]
            def __len__(self) -> int = 1
            def __iter__(self) -> T.Iterator[Outer.Tree[K, V]] = iter(self.trees)
union Sink[A]:
    data Each(f: A -> None)
    data Tee(a: Sink[A], b: Sink[A])
union Cell[A]:
    data Empty(x: A)
    data Next(c: Cell[A], d: Cell[A])
    with:
        def put(self, x: A) -> Cell[A] = self
def parser_up(p: Parser[int]) -> Parser[int | str] = p
def parser_down(p: Parser[int | str]) -> Parser[int] = p  # ERR
def alt_up(p: Alt[int]) -> Alt[int | str] = p
def bare_up(b: Bare[int]) -> Bare[int | str] = b
def stmt_up(s: Stmt[int]) -> Stmt[int | str] = s
def stmt_down(s: Stmt[int | str]) -> Stmt[int] = s  # ERR
def expr_up(e: Expr[int]) -> Expr[int | str] = e
def expr_down(e: Expr[int | str]) -> Expr[int] = e  # ERR
def binary_up(b: Binary[int]) -> Expr[int | str] = b
def tree_up(t: Outer.Tree[int, int]) -> Outer.Tree[int | str, int?] = t
def tree_down(t: Outer.Tree[int, int?]) -> Outer.Tree[int, int] = t  # ERR
def sink_down(s: Sink[int | str]) -> Sink[int] = s
def sink_up(s: Sink[int]) -> Sink[int | str] = s  # ERR
def cell_up(c: Cell[int]) -> Cell[int | str] = c  # ERR
def cell_down(c: Cell[int | str]) -> Cell[int] = c  # ERR
def unpacked(p: Alt[int]) -> Parser[int]:
    a, b = p
    return b if a is b else a
def unpacked_wrong(p: Alt[int]) -> Parser[str]:
    a, b = p
    return a  # ERR
def indexed(p: Alt[int]) -> Parser[int] = p[0].me()
def indexed_wrong(p: Alt[int]) -> Parser[str] = p[0]  # ERR
def indexed_attr(p: Alt[int]) -> int = p[0].nope  # ERR
def field_wrong(p: Alt[int]) -> Parser[str] = p.left  # ERR
def starred(p: Choice[int]) -> Parser[int] = p[0]
def starred_wrong(p: Choice[int]) -> Parser[str] = p[0]  # ERR
def iterated(p: Alt[int]) -> Parser[int][] = [q for q in p]
def iterated_wrong(p: Alt[int]) -> Parser[str][] = [q for q in p]  # ERR
def own_item(t: Outer.Indexed[int, str]) -> Outer.Tree[int, str] = t[0]
def own_item_wrong(t: Outer.Indexed[int, str]) -> Outer.Tree[int, int] = t[0]  # ERR
def neg_wrong(e: Neg[int]) -> Binary[str] = e[0]  # ERR
def matched(p: Parser[int]) -> int:
    match p:
        case Pure(x):
            return x
        case Lazy(thunk):
            return matched(thunk())
        case Alt(a, b):
            return matched(a) + matched(b)
        case Many(ps, label):
            return matched(ps[0]) + len(label)
        case Choice(*ps):
            return matched(ps[0])
def matched_item(p: Alt[int]) -> int:
    match p[0]:
        case Pure(x):
            return x
        case Lazy(*_) | Alt(*_) | Many(*_) | Choice(*_):
            return 1
def unhandled(p: Parser[int]) -> int:
    case p:  # ERR
        match Pure(x):
            return x
    return 0
'''

# (lines marked "# ERR" should get errors from both type checkers on every target, except that Pyright doesn't check what a
#  generator yields against a return type that's in a type comment, as it is on the default target ("# ERR-TYPED-YIELD"), and
#  that cases with functions in them that could be for several type signatures aren't checked for Pyright below 3.10
#  ("# ERR-IN-FUNC"))
case_def_types_snip = '''
from typing import Any, Callable, Dict, Iterator, List, Literal, Mapping, Optional, Sequence, TypeVar, Union
import contextlib

data Leaf(n: int)
data Node(l: "Tree", r: "Tree")
type Tree = Leaf | Node
class Box:
    def __init__(self, val: int) -> None:
        self.val = val
data Wrap[T](val: T)
data Empty()
union Shape:
    data Circle(r: int)
    data Square(s: int)
union Opt[T]:
    data Some(val: T)
    data Nil()
numbers = (int, float)

# results
case def result:
    """Docstring."""
    type(x: int) -> int
    case(0) = "a"  # ERR
    case(n) = n + 1
case def falls_through:
    type(x: int) -> int
    case(0):  # ERR
        pass
    case(x):
        if x > 3:
            return x
        else:
            return -x
case def checks_everything:
    type(x: Union[int, str]) -> int
    case(y):
        if isinstance(y, int):
            return y
        elif isinstance(y, str):
            return len(y)
case def ignored:
    type(x: int) -> int
    case(0) = "a"  # type: ignore
    case(n) = n + 1
reveal: int = result(3) + falls_through(3) + ignored(3)

# what the patterns bind
case def tree_sum:
    type(t: Tree, k: int) -> int
    case(Leaf(n), k) = n + k
    case(Node(l, r), k if k > 0) = tree_sum(l, k) + tree_sum(r, k)
    case(Node(l, r), k) = l  # ERR
case def narrows:
    type(t: Tree) -> Tree
    case(Leaf(n)) = Leaf(-n)
    case(t) = t.r
case def narrows_err:
    type(t: Tree) -> int
    case(Node(_, _)) = 0
    case(t) = t.n + t.r  # ERR
case def guard_narrows:
    type(x: Optional[int], y: Optional[int]) -> int
    case(n, _ if n is None) = 0
    case(_, None) = 0
    case(n, k) = n + k
case def guard_doesnt_narrow:
    type(x: Optional[int], y: int) -> int
    case(n, k if n is None and k > 0) = 0
    case(n, k) = n + k  # ERR
case def sequences:
    type(xs: List[int]) -> int
    case([]) = 0
    case([x] + xs) = x + sequences(xs)
case def sequences_err:
    type(xs: List[int]) -> int
    case([]) = 0
    case([x] + xs) = xs  # ERR
case def reassigned:
    type(x: Union[int, str]) -> str
    case(int(x)):
        y = x + 1
        return str(y)
    case(x):
        y = x + "a"
        x = 1
        return x  # ERR
case def unknown:
    type(x: Any, d: Mapping[str, Any]) -> int
    case({"a": a, **rest}, {"b": [b]}) = a.b + b.c + sum(rest)
    case((.a) -> y, _) = y.whatever

# what the earlier cases already handled
data Cons(head: int, tail: Optional["Cons"])
case def length:
    type(l: Cons) -> int
    case(Cons(_, None)) = 1
    case(Cons(_, rest)) = 1 + length(rest)
case def length_err:
    type(l: Cons) -> int
    case(Cons(0, None)) = 1
    case(Cons(_, rest)) = 1 + length(rest)  # ERR
case def both_none:
    type(x: Optional[int], y: Optional[int]) -> int
    case(None, None) = 0
    case(None, y) = y
    case(x, None) = x
    case(x, y) = x + y
case def both_none_err:
    type(x: Optional[int], y: Optional[int]) -> int
    case(None, None) = 0
    case(x, _) = x + 1  # ERR
def is_none(x: Any) -> bool = x is None
case def none_by_func:
    type(x: Optional[int]) -> int
    case(x if is_none(x)) = 0
    case(x) = x + 1
case def anything:
    type(x: Any, func: Any) -> int
    case(Leaf(n), func if func is None) = n
    case(Leaf(_), Leaf(_)) = 0
    case(x, func `isinstance` int if func > 0) = func
    case(x, func) = func(x.attr)

# arguments
case def defaults:
    type(x: int, y: Optional[int] = ...) -> int
    case(x, y=None if y is None) = x
    case(x, y) = x + y
case def star_args:
    type(func: (...) -> int, *args: int, **kwargs: str) -> int
    case(func, *args) = func(*args) + sum(args)
    case(func, x, *args, **kwargs) = func(x) + kwargs  # ERR
case def generic[T]:
    type(x: T, func: T -> T, n: int) -> T
    case(x, _, 0) = x
    case(x, func, n) = generic(func(x), func, n - 1)
case def generic_err[T, U]:
    type(x: T, y: List[U]) -> U
    case(x, [y]) = y
    case(x, _) = x  # ERR
case def generic_body[T, K, V]:
    type(x: List[T], func: T -> str) -> List[str]
    type(x: Dict[K, V], func: V -> str) -> Dict[K, str]
    case(dict(d), func):
        d2: Dict[K, V] = d
        return {k: func(v) for k, v in d2.items()}
    case(xs, func):
        def apply(x: T) -> str = func(x)
        ys: List[T] = xs
        return [apply(x) for x in ys]
case def fields_of_some:
    type(x: Empty | Leaf | Node | List[int] | (int; str)) -> object
    case([a, b, *_]) = (a, b)
    case([a] + rest) = (a, rest)
    case(x) = x
def is_leaf(x: object) -> bool = isinstance(x, Leaf)
a_str = "a"
case def checked_some_other_way:
    type(x: Union[Tree, str, None], y: str) -> object
    case(x `is_leaf`, _) = x.n
    case((is_leaf -> True) as x, "a") = x.n
    case(("a" + _) as x, _) = x.upper()
    case(== a_str as x, _) = x.upper()
    case(y, y) = y.upper()
    case(x `isinstance` (Leaf, str), _) = x.n if isinstance(x, Leaf) else x.upper()
    case(Node(_ `is_leaf`, _) as x, _) = x.l.n
    case((class Leaf() or Node(*_)) as x, _) = len(x)
    case((None or (is_leaf -> True)) as x, _) = x and x.n
    case(x, _) = x
case def checked_some_other_way_err:
    type(x: Any, y: int) -> object
    case(int(x) `is_leaf`, _) = x.missing  # ERR
    case(_, y `is_leaf`) = y.missing  # ERR
    case(_, _) = 1
case def left_after_union:
    type(x: Union[Shape, int, str]) -> int
    case(Shape() as s) = s[0]
    case(str()) = 1
    case(x) = x + 1
case def left_after_union_err:
    type(x: Union[Shape, int, str]) -> int
    case(x `isinstance` Shape) = x.r  # ERR
    case(x) = x + 1  # ERR
case def left_after_generic_union:
    type(x: Union[Opt[int], str]) -> int
    case(Opt() as opt) = len(opt)
    case(x) = len(x.upper())
case def left_after_classes:
    type(x: Union[int, str]) -> str
    case(x `isinstance` numbers) = str(x + 1)
    case(x) = x.upper()
case def left_after_classes_err:
    type(x: Union[int, str]) -> str
    case(x `isinstance` numbers) = x.upper()  # ERR
    case(x) = x + 1  # ERR
case def left_after_fields:
    type(x: Union[Leaf, (int; str), Wrap[Leaf], int]) -> int
    case(Leaf(int(n))) = n
    case(Wrap(Leaf(n))) = n
    case((int(n), _)) = n
    case(x) = x + 1
case def left_after_length:
    type(x: Union[(int; str), int]) -> int
    case([n, *_]) = 1
    case(x) = x + 1
case def left_after_length_err:
    type(x: Union[List[int], int]) -> int
    case([n, *_]) = n
    case(x) = x + 1  # ERR
data Triple(a: int, b: str, c: int)
case def always_matches:
    type(x: int, y: Union[(int; str), int]) -> int
    case(int() as x, (v, _)) = v
    case(x, y) = y
case def always_matches_err:
    type(x: int, y: Union[(int; str), int]) -> str
    case(int() as x, (v, _)) = v  # ERR
    case(x, str()) = "a"
    case(x, y) = x  # ERR
case def handled_by_several:
    type(x: Optional[int], y: Optional[int]) -> int
    case(None, None) = 0
    case(None, int(y)) = y
    case(x, y) = x + 1
case def handled_by_several_err:
    type(x: Optional[int], y: Union[int, str, None]) -> int
    case(None, None) = 0
    case(None, int(y)) = y
    case(x, y) = x + 1  # ERR
case def handled_in_rest:
    type(x: int, *rest: Union[Leaf, (int; str)]) -> int
    case(x) = x
    case(x, (y, _)) = x + y
    case(x, y) = x + y.n
    case(x, *rest) = x + len(rest)
case def handled_in_rest_err:
    type(x: int, *rest: Union[Leaf, (int; str)]) -> int
    case(x, (y, _) if y > x) = x + y
    case(x, y) = x + y.n  # ERR
    case(x, *rest) = x + rest  # ERR
case def handled_around:
    type(x: Union[Wrap[Leaf], (Union[Leaf, None]; int)], y: int) -> int
    case(Wrap(_), int(y)) = y
    case((leaf, y), _) = 0 if leaf is None else leaf.n
    case(x, y) = x[1]
case def by_position:
    type(x: Union[Leaf, int], y: int) -> int
    case(Leaf(_) as y, n) = y.n + n
    case(y, n) = y + n
case def by_position_err:
    type(x: Union[Leaf, int], y: int) -> int
    case(Leaf(_) as y, n) = y  # ERR
    case(y, n) = y.n + n  # ERR
case def by_optional:
    type(x: Optional[int], y: int = ...) -> int
    case(x, y) = y
    case(None) = 0
    case(x) = x + 1
case def by_optional_err:
    type(x: Optional[int], y: int = ...) -> int
    case(None, y) = y
    case(x, y) = x + y
    case(x) = x + 1  # ERR
case def optional_only_err:
    type(x: int = ...) -> int
    case(x) = x
    case() = "a"  # ERR
case def by_items_of_one:
    type(x: Union[Node, (int; str), List[Optional[Leaf]], None]) -> int
    case([None, *rest]) = len([leaf.n for leaf in rest if leaf is not None])
    case((n, str(_)) as pair) = n + pair[0]
    case(_) = 0
case def by_num_fields:
    type(x: Union[(int; str), Triple]) -> int
    case((n, _)) = n
    case(x) = x.c
case def by_num_fields_as:
    type(x: Union[(int; str), Triple]) -> str
    case((n, _) as pair) = pair[1].upper() + str(n + 1)
    case(_) = ""
case def by_num_fields_err:
    type(x: Union[(int; str), Triple]) -> int
    case(Triple(a, b, _)) = b  # ERR
    case((n, _)) = n
case def by_literal:
    type(x: Union[Leaf, int, None]) -> int
    case((0 | 1) as x) = x + 1
    case(2 as x) = x + 1
    case(Leaf(_) as x) = x.n
    case(x) = x or 0
case def by_literal_err:
    type(x: Union[Leaf, int]) -> int
    case((0 | 1) as x) = "a"  # ERR
    case(x) = x.n  # ERR
case def by_mapping_value:
    type(x: Union[str, int, Dict[str, int]]) -> int
    case({"a": n, **_}) = n + 1
    case(_) = 0
case def by_guard_as:
    type(x: Shape, y: int) -> int
    case((_ as x) and shape, _ if isinstance(shape, Circle)) = x.r
    case(_, y) = y
case def by_guard_as_err:
    type(x: Shape, y: int) -> int
    case(shape, _ if isinstance(shape, Circle)) = shape.s  # ERR
    case(_, y) = y
case def by_whole_generic_union:
    type(x: Union[Opt[int], str]) -> int
    case(Opt()) = 1
    case(str(x)) = len(x)
case def by_what_isnt:
    type(x: Optional[int], y: Union[Leaf, str]) -> int
    case(None, Leaf(_)) = 0
    case(_, y if not isinstance(y, Leaf)) = len(y)
    case(x, y) = x + y.n
case def by_what_isnt_err:
    type(x: Optional[int], y: Optional[str]) -> int
    case(x, y if x is not None and y is not None) = x + len(y)
    case(_, y if y is not None) = len(y)
    case(x, y) = x + 1  # ERR
case def item_that_isnt:
    type(x: Union[List[Optional[int]], Leaf]) -> int
    case([n] if n is not None) = n
    case(xs) = xs[0] or 1
case def item_that_isnt_err:
    type(x: Union[List[Optional[int]], Leaf]) -> int
    case([n, *_] if n is not None) = n
    case(Leaf(_)) = 0
    case(xs) = xs + 1  # ERR
case def by_item_types:
    type(x: Union[(int; str), (str; int)]) -> int
    case((a, b) if isinstance(a, int)) = a + len(b)
    case((a, b) if not isinstance(a, int)) = len(a) + b
    case(_) = 0
case def by_item_types_err:
    type(x: (int; str)) -> int
    case((a, b) if isinstance(a, int)) = a + b  # ERR
    case(_) = 0
case def any_sequence:
    type(x: Any, y: Wrap[Any]) -> int
    case([n, *_] as xs, Wrap([_, *_] as ys)):
        xs.append(n)
        ys.append(n)
        return 1
    case(_, _) = 0
case def of_type_args:
    type(x: Union[Wrap[Optional[int]], Leaf], y: Union[int, str]) -> int
    case(Wrap(None), int(y)) = y
    case(Wrap(None), y) = len(y)
    case(Wrap(n), _) = n + 1
    case(_, _) = 0
case def by_name_or_position:
    type(x: Leaf, y: List[int] = ...) -> int
    case(Leaf(_)) = 1
    case(Leaf(_), [n, *_] as x):
        x.append(n)
        return x[0]
    case(_, _) = 0
case def by_name_or_position_err:
    type(x: Leaf, y: List[int] = ...) -> str
    case(Leaf(_)) = "a"
    case(Leaf(_), [_, *_] as x) = x[0]  # ERR
    case(_, _) = "b"
case def after_view:
    type(x: Shape, y: int = ...) -> int
    case(ident -> Square(_)) = 1
    case(x) = x.r
    case(_, y) = y
case def rest_that_isnt:
    type(x: Optional[int], *rest: Optional[str]) -> int
    case(x, y if y is None) = 0 if x is None else x
    case(_, y) = len(y)
    case(x if x is None) = 0
    case(x) = x + 1
    case(*rest) = len(rest)
case def by_string_item:
    type(x: Union[(int; str), List[Optional[int]]]) -> int
    case((n, "a" + s)) = n + len(s)
    case(_) = 0
case def not_by_other_class:
    type(x: Union[Dict[str, int], Leaf, Box], y: int) -> int
    case({"a": _, **_} or Leaf(_), y) = y
    case(Box(val=_), y) = y
    case(x, _) = x["b"]
case def not_by_other_class_err:
    type(x: Union[Leaf, Box], y: int) -> int
    case(Leaf(0), _) = 0
    case(Box(val=_), _) = 1
    case(x, _) = x.val  # ERR
data Named(name: Optional[str], n: int)
# (names next to what an infix check or view pattern checks, or that one checks, keep their types if what they're in says what those are)
def is_even(n: int) -> bool = n % 2 == 0
def is_text(x: str) -> bool = bool(x)
def is_no_text(x: Optional[str]) -> bool = not x
case def beside_checks:
    type(xs: Sequence[int], x: (int; str), w: List[Named]) -> int
    case([n `is_even`, *_], _, _) = n.missing  # ERR
    case(_, (n, s `is_text`), _) = n if n else s  # ERR
    case(_, (_, s) and (n `is_even`, _), _) = s  # ERR
    case(_, _, [Named(name, n `is_even`), *_]) = n.missing  # ERR
    case(_, _, [Named(name `is_no_text`, _), *_]) = name.missing
    case(_, _, _) = 0
case def by_named_field:
    type(x: Named) -> int
    case(x if x.name is None) = x.n
    case(Named(name, n)) = len(name) + n
case def by_field_err:
    type(x: Named) -> int
    case(x if x.n > 3) = x.n
    case(Named(name, n)) = len(name) + n  # ERR
case def by_field_that_isnt:
    type(x: Named, y: Optional[int]) -> int
    case(x, None if x.name is not None) = len(x.name)
    case(Named(None, _), _) = 0
    case(_, y) = y
case def from_the_end:
    type(x: List[Optional[int]], y: List[int]) -> int
    case([*_, None], _) = 0
    case([n], _) = n
    case([_, n, *_], [m]) = m if n is None else n + m
    case([n, _], _) = 0 if n is None else n
    case(_, _) = 1
case def from_the_end_err:
    type(x: List[Optional[int]]) -> int
    case([*_, None]) = 0
    case([n, _]) = n  # ERR
    case(_) = 1
case def by_string:
    type(x: Optional[str]) -> int
    case(("a" + _) as x) = len(x)
    case(_) = 0
case def after_empty:
    type(x: Union[List[int], Leaf]) -> int
    case(Leaf(_)) = 1
    case([]) = 0
    case(xs) = xs.copy()[0]
case def after_empty_err:
    type(x: Union[List[int], int]) -> int
    case([]) = 0
    case(xs) = xs[0]  # ERR
case def matched_node:
    type(x: Node) -> Tree
    case((Leaf(_), _) as x) = x.l
    case((_, _) as x) = x.r
case def all_of_union:
    type(x: Optional[Shape], y: int) -> int
    case((Shape() as shape) and x, _) = 0 if x is shape else 1
    case(x, y) = 0 if x is None else x.missing
case def all_of_union_err:
    type(x: Union[Shape, int], y: int) -> int
    case((Shape() as shape) and x, _) = x  # ERR
    case(x, y) = x
case def with_default:
    type(x: Optional[int], y: int = ...) -> int
    case(None, y=0) = y
    case(x) = x + 1
    case(x, _) = x + 1
case def with_default_err:
    type(x: Optional[int], y: int = ...) -> int
    case(None, 0 as y = 0) = y
    case(x) = x + 1
    case(x, _) = x + 1  # ERR
case def with_default_in_rest:
    type(x: Optional[int], *rest: int) -> int
    case(None, y=0) = y
    case(x) = x + 1
    case(x, _) = x + 1
    case(*rest) = len(rest)
case def either_pair:
    type(x: (int; str) | int) -> (int; str)
    case(((_, "a") or (0, _)) as x) = x
    case((_, y)) = (0, y)
    case(n) = (n, "")
def id_(x: Any) -> Any = x
case def by_view_name:
    type(x: Optional[int], y: Leaf) -> int
    case(id_ -> v, Leaf(n) if v is None) = n
    case(x, _) = x + 1
case def rest_after_pair:
    type(x: Union[(int; str), List[int]]) -> int
    case((_, _)) = 0
    case([_] + rest) = rest[0] + 1
    case(_) = 1

# kinds of functions
case def gen:
    type(t: Tree) -> Iterator[int]
    case(Leaf(n)):
        yield n
    case(Node(l, r)):
        yield from gen(l)
        yield "a"  # ERR-TYPED-YIELD
case def gen_rest:
    type(xs: Optional[List[int]]) -> Iterator[int]
    case(list(xs)):
        yield len(xs)
    case(nothing):
        none: None = nothing
@contextlib.contextmanager
case def context:
    type(x: int) -> Iterator[int]
    case(0):
        yield 0
    case(x):
        with context(x - 1) as y:
            yield x + y
class Methods:
    attr: int = 1
    case def method:
        type(self, x: int) -> int
        case(self, 0) = self.attr
        case(self, x) = self.method(x - 1) + self.missing  # ERR
    @classmethod
    case def cls_method:
        type(cls, x: int) -> "Methods"
        case(cls, 0) = cls()
        case(cls, _) = 0  # ERR
    @staticmethod
    case def static:
        type(x: int) -> int
        case(0) = 1
        case(x) = [x]  # ERR
    @property
    case def prop:
        type(self) -> int
        case(self) = "a"  # ERR
case def where_block:
    type(x: int) -> int
    case(0) = y where:
        y = 1
    case(x) = y where:  # ERR
        y = str(x)
def nested(k: int) -> int:
    case def inner:
        type(x: int) -> int
        case(0) = k
        case(x):
            case def innermost:
                type(y: int) -> int
                case(0) = "a"  # ERR
                case(y) = x + y + k
            return innermost(x)
    return inner(k)

# several signatures
case def by_class:
    type(x: int) -> str
    type(x: str) -> int
    type(x: Tree) -> Tree
    case(int(x)) = str(x)
    case(str(x)) = x  # ERR
    case(Leaf(_) as x) = x
    case(Node(l, _)) = l
case def by_const:
    type(x: None) -> None
    type(x: Literal["a"]) -> int
    type(x: Literal["b"]) -> str
    case(None) = None
    case("a") = 1
    case(x) = x + "a"
case def by_guard:
    type(x: int) -> str
    type(x: str) -> int
    case(x if isinstance(x, int)) = str(x)
    case(x) = len(x)
case def by_isinstance_inside:
    type(x: int) -> str
    type(x: str) -> int
    case(x) = str(x) if isinstance(x, int) else len(x)
case def by_num_args:
    type(x: int) -> int
    type(x: int, y: str) -> str
    case(x) = x + 1
    case(x, y) = x  # ERR
case def by_generic:
    type(x: List[int]) -> int
    type(x: Dict[str, int]) -> str
    case([x]) = x
    case([x] + xs) = x + by_generic(xs)
    case({"a": _}) = "a"
    case(x) = "b" if isinstance(x, dict) else 0
case def by_length:
    type(x: List[int]) -> int
    type(x: int) -> str
    case([]) = 0
    case([x] + _) = x
    case(x) = str(x + 1)
case def with_funcs:
    type(x: int, ys: List[int]) -> List[int]
    type(x: str, ys: List[str]) -> List[str]
    case(x, ys if isinstance(x, int)) = ys |> map$(y => y - x) |> list
    case(x, ys):
        for y in ys:
            print(y.upper())
        return ys |> map$(y => y.upper() + x.upper()) |> list
case def with_funcs_err:
    type(x: int) -> int
    type(x: str) -> str
    case(int(x)):
        def func(y: int) -> int = y.missing + x  # ERR-IN-FUNC
        return func(x)
    case(x) = x
def is_index(x: Any) -> bool = isinstance(x, int)
case def by_func[T]:
    type(x: Callable[[], T], xs: List[T]) -> T
    type(x: int, xs: Dict[int, T]) -> T
    case(x, xs if is_index(x)) = xs[x]
    case(x, _) = x()
case def earlier_first:
    type(x: Box) -> int
    type(x: object) -> object
    case(Box() as box) = box.val
    case(x) = x
case def by_items:
    type(x: List[int]) -> int
    type(x: List[str]) -> str
    type(x: List[Leaf]) -> Leaf
    case([0, *_]) = 1
    case(["a", x]) = x
    case([Leaf(1) as x] + _) = x
    case([x] + _) = x
case def by_items_left:
    type(x: Optional[List[int]]) -> str
    type(x: List[str]) -> bytes
    case([int(_), *_]) = "a"
    case([_, *_]) = b"b"
case def by_field:
    type(x: Wrap[str]) -> str
    type(x: Wrap[int]) -> int
    case(Wrap(str(x))) = x
    case(Wrap(x)) = x
case def by_mapping:
    type(x: Dict[str, int]) -> str
    type(x: Dict[str, str] | None) -> bytes
    case({"a": int(_), **_}) = "a"
    case({"a": _, **_}) = b"b"
    case(_) = b"c"
case def by_union:
    type(x: Shape) -> str
    type(x: Leaf) -> int
    type(x: (int; str) | int) -> bytes
    case(Shape()) = "a"
    case(None or Leaf(_)) = 1
    case((_, str(_))) = b"b"
    case(_) = b"c"
case def by_generic_union:
    type(x: Opt[int]) -> str
    type(x: Union[int, None]) -> int
    case(Opt()) = "a"
    case(int(x)) = x + 1
    case(_) = 0
case def by_classes:
    type(x: Union[int, str]) -> Union[int, str]
    type(x: Leaf) -> bytes
    case(x `isinstance` numbers) = x + 1
    case(Leaf(_)) = b"a"
    case(x) = x.upper()
case def by_const_name:
    type(x: str) -> str
    type(x: int) -> int
    case(== a_str) = "a"
    case(x) = x
case def by_sequence_err:
    type(x: Sequence[int]) -> str
    type(x: int) -> bytes
    case([x, _]) = x  # ERR
    case([*_]) = b"a"  # ERR
    case(int(_)) = "b"  # ERR
case def by_fitting:
    type(x: Optional[int], *rest: Leaf) -> str
    type(x: str, y: int) -> int
    case(x, int(y)) = len(x) + y
    case(x, *rest) = str(x) + str(len(rest))
case def by_fitting_err:
    type(x: Optional[int], *rest: Leaf) -> str
    type(x: str, y: int) -> int
    case(x, int(y)) = x  # ERR
    case(x, *rest) = len(rest)  # ERR
case def by_whats_left:
    type(x: Leaf, y: int = ...) -> str
    type(x: Dict[str, int]) -> str
    case(Leaf(_)) = "a"
    case(x if sum(x.values()) > 2) = "b"
    case(x) = "c".join(x)
    case(x, y) = "d" * (x.n + y)
case def by_whats_left_err:
    type(x: Union[Leaf, int], y: int = ...) -> str
    type(x: Dict[str, int]) -> str
    case(Leaf(_)) = "a"
    case(x if sum(x.values()) > 2) = "b"  # ERR
    case(x, y) = y  # ERR
    case(_) = "c"
def are_ints(xs: object) -> bool = isinstance(xs, list) and all(isinstance(x, int) for x in xs)
case def by_view_func:
    type(xs: List[int]) -> int
    type(xs: List[str]) -> str
    type(xs: float) -> float
    case(are_ints -> True) = 1
    case(list(_)) = "a"
    case(x) = x
case def by_guard_func:
    type(xs: List[int]) -> int
    type(xs: List[str]) -> str
    case(xs if are_ints(xs)) = 1
    case([_, *_]) = "a"
    case(xs) = "b"
case def by_view_err:
    type(xs: List[int]) -> int
    type(xs: str) -> str
    case(are_ints -> True) = 1
    case(str(x)) = len(x)  # ERR
    case(xs) = len(xs)
case def by_type_in_rest:
    type(x: str, *rest: (int; str)) -> str
    type(x: int, y: Union[(int; str), Box]) -> int
    case(_, Box() as y) = len([y])
    case(x) = x
    case(x, _) = x
    case(x, _, _, *_) = x
# (Pyright checks functions even in what the signature never gets to)
case def in_function:
    type(x: int) -> List[int]
    type(x: List[int], y: Optional[str]) -> List[int]
    case(int(x)):
        func = => [y + x for y in range(x)]
        return func()
    case(x, "a" as y):
        def func() -> List[int]:
            z: Literal["a"] = y
            first = [c for c in z][0]
            return [n + len(first) for n in x]
        return func()
    case(x, y):
        def func() -> List[int] = [*x, *x] if y is None else [len(c) for c in y]
        return func()
case def in_function_err:
    type(x: int) -> List[int]
    type(x: List[int], y: Optional[str]) -> List[int]
    case(int(x)):
        func = => [y for y in x]  # ERR
        return func()
    case(x, y):
        def func() -> List[int] = [len(c) for c in y]  # ERR
        return func()
class InMethod:
    xs: List[int]
    case def get:
        type(self, x: int) -> int
        type(self, x: str) -> str
        case(self, int(x)) = (=> [y + x for y in self.xs])()[0]
        case(self, str(x)) = (=> [x for _ in self.xs])()[0]
case def for_all_err:
    type(x: int) -> int
    type(x: str) -> str
    case(x) = x.missing  # ERR

# (whether instances of one of these classes could be ones of the other isn't known, which could mean that an earlier case handles
#  some of what a later one checks for, but not all of the only thing that it checks for)
class PaidEvent:
    amount: int = 1
class NamedEvent:
    name: str = "a"
union Ticket:
    data Waiting(place: int)
    data Served(clerk: str)
case def next_ticket:
    type(ticket: Ticket, event: object) -> Ticket
    case(class Waiting() as ticket, class PaidEvent(amount=n)) = ticket |> (.place += n)
    case(class Waiting() as ticket, class NamedEvent(name=_)) = ticket |> (.place += "a")  # ERR
    case(class Served() as ticket, class PaidEvent()) = ticket |> (.clerk = 2)  # ERR
    case(class Served() as ticket, class NamedEvent()) = ticket |> (.clrk = "b")  # ERR
case def ticket_text:
    type(ticket: Ticket, event: object) -> str
    case(Waiting(_), class PaidEvent()) = "paid"
    case(class Waiting() | class Served() as ticket, class NamedEvent()) = ticket.clerk
    case(ticket, _) = ticket.clerk

# the functions of view patterns
def viewer(x: int) -> int = x
def two_args(x: int, y: int) -> int = x + y
case def only_str:
    type(x: str) -> str
    case(str(x)) = x
case def views:
    type(s: str, k: int) -> int
    type(viewer: int, k: int) -> int
    case(safe_call(int) -> Expected(n), 0) = n  # ERR
    case(safe_call$(int) -> Expected(n), 1) = n
    case(two_args -> n, 2) = n  # ERR
    case(two_args$(1) -> n, 3) = n
    case([(5 -> n), 1], k) = n  # ERR
    case(viewer.missing -> n, 4) = n  # type: ignore
    case(.missing -> n, 5) = n
    case(viewer -> n, 5) = n
    case(k, (. + k) -> n) = n
    case(k, (n => n + k) -> n) = n
    case((def (x) => x) -> n, 6) = n
    case(only_str -> n, 7) = n
# (one that can't take what's being matched might raise a MatchError, which just means that the view pattern doesn't match, but
#  any other errors in the code for one are still errors)
case def only_int:
    type(x: int) -> int
    case(int(x)) = x
class OnlyInt:
    case def get:
        type(self, x: int) -> int
        case(_, int(x)) = x
def view_stmt(x: int | str, getter: OnlyInt) -> int:
    match x:
        case (only_int -> n): return n
        case (getter.get -> n): return n
        case (two_args$(1) -> n): return n
        case (two_args -> n): return n  # ERR-IN-CALL
        case (getter.missing -> n): return n  # ERR-IN-CALL
    return 0
def view_expr(x: int | str) -> int = match x:
    case (only_int -> n) = n
    case _ = 0
def view_matches(x: int | str) -> bool = x matches (only_int -> _)
def view_comp(xs: list[int | str]) -> list[int] = [n match for (only_int -> n) in xs]
case def view_untyped:
    case(int() | str() as x and (only_int -> n)) = n
match def view_def(int() | str() as x and (only_int -> n)) = n
'''

# (there's no way to only have Pyright ignore a call that none of a function's type signatures match, as it also uses that error for
#  calls with too few arguments)
mypy_case_def_types_snip = '''
case def int_or_bytes:
    type(x: int) -> int
    type(x: bytes) -> bytes
    case(x) = x
def view_overloaded(x: int | str) -> int:
    match x:
        case (int_or_bytes -> n): return n
    return 0
'''

# (these need a specific target)
py35_case_def_types_snip = '''
async case def coro:
    type(x: int) -> int
    case(0) = "a"  # ERR
    case(x):
        return 1 + await coro(x - 1)
async case def async_gen:
    type(x: int) -> AsyncIterator[int]
    case(0):
        yield 0
    case(x):
        async for y in async_gen(x - 1):
            yield x + y
async def use_async() -> None:
    checked: str = await coro(1)  # ERR
    async for x in async_gen(3):
        also_checked: str = x  # ERR
from typing import AsyncIterator
case def by_keyword:
    type(x: int?, *, scale: int, name: str = ...) -> int
    case(None, *, scale, name="") = scale + len(name)
    case(n, *, scale as k, **rest) = n * k
case def by_keyword_err:
    type(x: int?, *, scale: int, name: str = ...) -> int
    case(None, *, scale, name="") = name  # ERR
    case(n, *, scale, name="") = n * scale.missing  # ERR
'''

# (lines marked "# ERR" should get errors from both type checkers on every target, which they only give if they see
#  every type alias as one, including those that refer to what's defined after them, to themselves, or to type parameters,
#  and see starred items in Coconut's tuple and callable types as unpacked TypeVarTuples, which are typing.Unpack below 3.11)
type_alias_snip = '''
import typing
type Num = int | float
def double(x: Num) -> Num = x * 2
n: Num = double(1)
i: int = double(1)  # ERR
type Tree = Leaf | Node
data Leaf(value: int)
data Node(left: Tree, right: Tree)
def tree_sum(t: Tree) -> int = t.value if t `isinstance` Leaf else tree_sum(t.left) + tree_sum(t.right)
t: Tree = Node(Leaf(1), Node(Leaf(2), Leaf(3)))
bad_tree: Tree = Leaf  # ERR
type Bare = Leaf
leaf: Bare = Leaf(1)
bad_leaf: Bare = 1  # ERR
type Nested = int | Nested[]
nested: Nested = [1, [2, [3]]]
bad_nested: Nested = [1, [2.5]]  # ERR
type Pair[T] = (T; T)
pair: Pair[int] = (1, 2)
bad_pair: Pair[int] = (1, "a")  # ERR
type ListOrSet[T] = list[T] | set[T]
los: ListOrSet[int] = {1}
bad_los: ListOrSet[int] = ["a"]  # ERR
type Swapped[K, V] = dict[V, K]
swapped: Swapped[int, str] = {"a": 1}
bad_swapped: Swapped[int, str] = {1: "a"}  # ERR
type Phantom[A, B] = list[A]
phantom: Phantom[int, str] = [1]
bad_phantom: Phantom[int, str] = ["a"]  # ERR
type SwappedTree[A, B] = B | list[SwappedTree[B, A]]
swapped_tree: SwappedTree[int, str] = ["a", [1, ["a"]]]  # ERR
swapped_tree2: SwappedTree[int, str] = [1, ["a", [1]]]
type OrStr[T <: int] = T | str
os: OrStr[bool] = True
bad_os: OrStr[str] = "a"  # ERR
type Fn[**P] = (**P) -> int
def f(x: int) -> int = x
fn: Fn[int] = f
bad_fn: Fn[str] = f  # ERR
type Ints[*Ts] = typing.Tuple[int, *Ts]
ints: Ints[str] = (1, "a")
bad_ints: Ints[str] = (1, 2)  # ERR
type IntsTuple[*Ts] = (int; *Ts)
ints_tuple: IntsTuple[str, str] = (1, "a", "b")
bad_ints_tuple: IntsTuple[str] = (1, 2)  # ERR
def use_later(v: Later, t: LaterTree[int, str]) -> Later = v
type Env = dict[str, Later]
type Eval[A] = dict[Env, A]
type Later = int | list[Later] | (Later -> Eval[Later])
type LaterTree[A, B] = B | A | list[LaterTree[B, A]]
use_later([1, [2]], [1, ["a"]])
use_later([1, ["a"]], 1)  # ERR
use_later(1, [1, [2.5]])  # ERR
env: Env = {"a": 1, "b": [1]}
bad_env: Env = {"a": ["b"]}  # ERR
from typing_extensions import TypeForm
def decode[A](tp: TypeForm[A], x: object) -> A = typing.cast(typing.Any, x)
num: float = decode(Num, 1)
opt: int? = decode(type int?, 1)
bad_opt: int = decode(type int?, 1)  # ERR
dec_pair: (int; str) = decode(type (int; str), (1, "a"))
bad_dec_pair: (int; int) = decode(type (int; str), (1, "a"))  # ERR
dec_pairs: (int; (str; ...))[] = decode(type (int; (str; ...))[], [(1, ("a", "b"))])
bad_dec_pairs: int = decode(type (int; (str; ...))[], [])  # ERR
dec_empty: (;) = decode(type (;), ())
def prepend[*Ts](x: (*Ts;)) -> (int; *Ts):
    raise NotImplementedError
prepended: (int; str; str) = prepend(("a", "b"))
bad_prepended: (int; str) = prepend((1,))  # ERR
type IntFn[*Ts] = (int, *Ts) -> str
def repeat(n: int, s: str) -> str = s * n
int_fn: IntFn[str] = repeat
bad_int_fn: IntFn[int] = repeat  # ERR
def apply_int[*Ts](func: (int, *Ts) -> str, *args: *Ts) -> str = func(1, *args)
applied: str = apply_int(repeat, "a")
bad_applied: str = apply_int(repeat, 2)  # ERR
type CanAddAndSub = (+) &: (-)
cas: CanAddAndSub = 1
bad_cas: CanAddAndSub = "a"  # ERR
type MaybeNum = Num?
maybe: MaybeNum = None
bad_maybe: MaybeNum = "a"  # ERR
class Box:
    type Content = int | str
    content: Content = 1
    bad_content: Content = 1.5  # ERR
type Global = int | str
def get_global() -> Global:
    global Global
    return 1
bad_global: Global = 1.5  # ERR
'''

# (as in generic_data_snip, "# ERR" lines should get errors from both type checkers and "# MYPY" lines only from MyPy,
#  which also sees a data type with a starred field after other fields as a tuple of any number of any of their types,
#  since it rejects indexing a tuple of the other fields followed by the starred field's elements past the other fields;
#  Pyright gives such an index the type of any of the elements unless it counts from the end)
starred_data_snip = '''
import typing
data Seq[A](*items: A)
data D(a: int, b: str = "", *rest: float)
data G[A](a: int, *rest: A)
data U(*items)
data V(a, *rest)
data T[A](x: A, *rest: T[A])
match data M(int(x), y, *rest)
def total(s: Seq[int]) -> int = sum(s)
s = Seq(1, 2, 3)
s_typed: Seq[int] = s
s0: int = s[0]
s_tail: typing.Tuple[int, ...] = s[1:]
s_len: int = len(s)
s_items: typing.Tuple[int, ...] = s.items
s_total: int = total(s) + sum(x for x in s)
s_tuple: typing.Tuple[int, ...] = s
s_seq: typing.Sequence[float] = Seq(1.0)
d = D(1, "a", 2.0, 3.0)
d0: int = d[0]  # MYPY
d1: str = d[1]  # MYPY
d_tail: typing.Tuple[float, ...] = d[2:]  # MYPY
d_last: float = d[-1]  # MYPY
d_elems: typing.Tuple[typing.Union[int, str, float], ...] = d
d_rest: typing.Tuple[float, ...] = d.rest
d_a: int = d.a
d_default: D = D(1)
d_kwarg: D = D(1, b="x")
d_replaced: D = d._replace(a=2)
d_dict: typing.Dict[str, typing.Any] = d._asdict()
g = G(1, "a", "b")
g_typed: G[str] = g
g_rest: typing.Tuple[str, ...] = g.rest
g_elems: typing.List[typing.Union[int, str]] = [y for y in g]
u = U(1, 2, 3)
u0, u1, u2 = u
v_rest: typing.Tuple[typing.Any, ...] = V(1, 2, 3).rest
uv_len: int = len(V(1, 2)) + sum(u)
t = T(1, T(2), T(3))
t_typed: T[int] = t
t_rest: typing.Tuple[T[int], ...] = t.rest
m = M(1, 2, 3, 4)
m_rest: typing.Tuple[typing.Any, ...] = m.rest
m2: typing.Tuple[typing.Any, ...] = m[2]
def matches(s: Seq[int], d: D, g: G[str], v: V) -> int:
    match s:
        case Seq(*xs):
            matched_len: int = len(xs)
    match d:
        case D(a, *rest):
            matched_a: int = a
            matched_rest_len: int = len(rest)
    match Seq(x, *ys) in s:
        matched_x: int = x
        matched_ys_len: int = len(ys)
    match D(_, "x", rest0, rest1, *rests) in d:
        matched_rest0: float = rest0
        matched_rest1: float = rest1
        matched_rests: typing.Tuple[float, ...] = rests
    match G(a, b, c) in g:
        matched_g: int = a
        matched_g_rest: str = b + c
    match D(a=aa, rest=rr) in d:
        matched_aa: int = aa
    match V(a1, *_) in v:
        return 1
    return 0
def seq_up(s: Seq[bool]) -> Seq[int] = s  # MYPY
bad1: Seq[int] = Seq("a")  # ERR
bad2 = D("a")  # ERR
bad3 = D(1, "a", "b")  # ERR
bad4: G[int] = G(1, "a")  # ERR
bad5: str = s[0]  # ERR
bad6: typing.Tuple[str, ...] = d.rest  # ERR
bad7 = total(Seq("a"))  # ERR
bad8: T[int] = T(1, T("a"))  # ERR
def bad9(s: Seq[object]) -> Seq[int] = s  # ERR
bad10: str = d[0]  # ERR
bad11: typing.Tuple[str, ...] = s  # ERR
bad12: int = m.rest  # ERR
'''

# (as in generic_data_snip, "# ERR" lines should get errors from both type checkers)
method_typevar_snip = '''
import typing
class Box:
    def get[B](self, x: B) -> B = typing.cast(B, x)
    def block[B](self, x: B) -> typing.List[B]:
        y: typing.List[B] = [x]
        return y
    @staticmethod
    def static[S](x: S) -> S = typing.cast(S, x)
    @classmethod
    def clsm[C](cls, x: C) -> C = typing.cast(C, x)
    def bounded[N <: int](self, x: N) -> N = typing.cast(N, x)
    case def cased[U]:
        type(self, x: U) -> U
        case(self, x) = typing.cast(U, x)
    def nested[O](self, x: O) -> O:
        def inner[I](y: I) -> typing.Tuple[O, I] = typing.cast(typing.Tuple[O, I], (x, y))
        return inner(1)[0]
    class Inner:
        def get[B](self, x: B) -> B = typing.cast(B, x)
class Outer:
    class Gen[V]:
        def __init__(self, v: V) -> None:
            self.v = v
        def get(self) -> V = typing.cast(V, self.v)
        def pair[W](self, w: W) -> typing.Tuple[V, W] = typing.cast(typing.Tuple[V, W], (self.v, w))
    data D[V](v: V):
        def get(self) -> V = typing.cast(V, self.v)
        def other[W](self, w: W) -> W = typing.cast(W, w)
    class Item:
        pass
    def item[T <: Item](self, x: T) -> T = x
union C[V]:
    data S(v: V):
        def get_s[W](self, w: W) -> W = typing.cast(W, w)
    data N()
    with:
        def get_c[W](self, w: W) -> W = typing.cast(W, w)
def outer() -> None:
    class Local:
        def get[B](self, x: B) -> typing.List[B]:
            z: typing.List[B] = [x]
            return z
    ok: int = Local().get(1)[0]
    bad0: str = Local().get(1)[0]  # ERR
b = Box()
ok1: int = b.get(1) + b.block(1)[0] + Box.static(1) + Box.clsm(1) + b.bounded(True) + b.cased(1) + b.nested(1) + Box.Inner().get(1)
ok2: typing.Tuple[str, int] = Outer.Gen("a").pair(1)
ok3: int = Outer.Gen(1).get() + Outer.D(1).get() + Outer.D(1).other(1) + S(1).get_s(1) + N().get_c(1)
ok4: Outer.Item = Outer().item(Outer.Item())
bad1: str = b.get(1)  # ERR
bad2: str = Outer.Gen(1).get()  # ERR
bad3: str = Outer.D(1).other(2)  # ERR
bad4 = b.bounded("a")  # ERR
bad5: str = S(1).get_s(2)  # ERR
bad6: str = b.cased(1)  # ERR
bad7: typing.Tuple[str, str] = Outer.Gen("a").pair(1)  # ERR
bad8 = Outer().item(1)  # ERR
'''

# (methods defined by pattern-matching functions, in data types, union variants and classes, including __new__, class methods
#  and operators, should get no errors or warnings that their definitions with plain defs wouldn't, nor make the
#  data types define them twice; "# ERR" lines should get errors from both type checkers, which shows that they see
#  the types of typed case defs, "# MYPY" lines from MyPy, which sees what a pattern-matching __new__ constructs, and
#  "# PYRIGHT" lines from Pyright, which sees what pattern-matching methods return where it can infer that)
case_def_methods_snip = '''
data V(*pts: int):
    case def __new__:
        case(cls, v `isinstance` V) = v
        case(cls, *pts) = pts |*> makedata$(cls)
    case def __add__:
        case(self, V(*other_pts)) = map((+), self.pts, other_pts) |*> V
        case(self, int() as n) = self.pts |> map$(.+n) |*> V
    def __sub__(self, V(*other_pts)) = map((-), self.pts, other_pts) |> sum
    case def __truediv__:
        type(self, other: V) -> float
        type(self, other: int) -> V
        case(self, V(*other_pts)) = map((/), self.pts, other_pts) |> sum
        case(self, int() as n) = self.pts |> map$(.//n) |*> V
    @classmethod
    case def of:
        case(cls, int() as n) = cls(n)
        case(cls, n, m) = cls(n, m)
union Shape:
    data Circle(r: int):
        case def __new__:
            case(cls, str() as s) = makedata(cls, len(s))
            case(cls, r) = makedata(cls, r)
        case def __sub__:
            case(self, Circle(r)) = r
            case(self, int() as n) = n
    data Square(side: int):
        match def __sub__(self, Square(side)) = side
class C:
    case def __new__:
        type(cls, x: int) -> C
        type(cls, x: str) -> C
        case(cls, x) = super().__new__(cls)
    case def __mul__:
        type(self, other: int) -> int
        type(self, other: str) -> str
        case(self, int() as n) = n
        case(self, str() as s) = s
    def __add__(self, int() as n) = n
    @classmethod
    match def make(cls, int() as n) = cls(n)
    @staticmethod
    case def st:
        case(int() as n) = n
class K:
    case def __new__:
        type(cls, shape: Shape) -> K
        case(cls, Circle(_)) = super().__new__(cls)
        case(cls, Square(_)) = super().__new__(cls)
v: V = V(1, 2)
ok1: V = V(v) + v + 1
ok2: float = v / v
ok3: V = v / 2
ok4: V = V.of(1)
c: Circle = Circle("ab")
ok5: int = c - 1 + (Square(2) - Square(1))
ok6: C = C(1)
ok7: int = C(1) * 1 + C.make(1).st(1)
ok8: str = C(1) * "a"
ok9: K = K(Circle(1))
bad1: str = V(1, 2)  # MYPY
bad2: str = v - v  # PYRIGHT
bad3: str = v / v  # ERR
bad4: str = v / 2  # ERR
bad5: str = c - 1  # PYRIGHT
bad6: str = Square(2) - Square(1)  # PYRIGHT
bad7: str = C(1)  # ERR
bad8: str = C(1) * 1  # ERR
bad9: str = C(1) + 1  # PYRIGHT
bad10 = C(1.5)  # ERR
bad11 = v / "a"  # ERR
bad12: str = K(Square(1))  # ERR
bad13 = K(1)  # ERR
'''

# (case defs can be async, generators, async generators, and recursive methods, with their keywords in any order, and the
#  return types in their type(...) signatures mean what they would on the same kind of def, so type checkers see what
#  awaiting, iterating, or asynchronously iterating them gives; "# ERR" lines should get errors from both type checkers,
#  including the case defs whose signatures' return types aren't what a generator or async generator returns)
# (type checkers see each of these names as the built-in until this declares it, even though it also has to keep them from seeing
#  the count that it defines before using it as the built-in)
redeclared_builtins_snip = r'''
from itertools import \count
_map = map
_iterate = iterate
_reduce = reduce

def \map(tree: list, times: int) -> list = [map(x, times) if isinstance(x, list) else x * times for x in tree]
class \iterate:
    size: int = 1
data \reduce(x: int)

def doubled(xs: list[int]) -> list[int] = _map((.*2), xs) |> list
def total(xs: list[int]) -> int = _reduce((+), xs)
def powers(n: int) -> list[int] = _iterate((.*2), 1)$[:n] |> list

assert (doubled([1, 2]), powers(3), total([1, 2])) == ([2, 4], [1, 2, 4], 3)
assert (map([1, [2]], 2), iterate().size, reduce(1).x, next(count())) == ([2, [4]], 1, 1, 0)
print("ran")
'''

# (type checkers see each of these names as only what this defines, except for the ones that it also uses as the built-ins)
redefined_builtins_snip = r'''
from itertools import \count, \cycle as \cycle
try:
    from functools import \reduce
except ImportError:
    pass

def \flatten(xs) = [y for x in xs for y in x]
def \scan(tree) = scan(tree[0]) + 1 if tree else 0
class \multiset:
    size: int = 1
\consume = 0
consume += 1
for \ident in range(3):
    pass

def params(xs, call, tee=1) = (xs |> map$(=> _ + call) |> list, tee)
squares = [lift ** 2 for lift in range(3)]
class Attrs:
    const = 3
    def flip(self) = self.const
all_equal = \all_equal
total = windowsof * 2 where:
    windowsof = 5

counter: count[int] = count()
assert (next(counter), next(counter)) == (0, 1)
assert (flatten([[1], [2]]), scan([[]]), multiset().size, consume, ident) == ([1, 2], 1, 1, 1, 2)
assert (reduce((+), [1, 2]), next(cycle("ab"))) == (3, "a")
assert (params([1], 2), squares, Attrs().flip(), total) == (([3], 1), [0, 1, 4], 3, 10)
assert all_equal([1, 1]) and windowsof(2, [1, 2, 3]) |> list == [(1, 2), (2, 3)]
assert (call((+), 1, 2), tee([1])[0] |> list, const(3)(4), flip((-))(1, 2)) == (3, [1], 3, 1)
'''

case_def_keywords_snip = '''
from typing import AsyncIterator, Generator, Iterator, List

async case def af:
    type(x: int) -> int
    type(x: str) -> str
    case(int() as x) = x + 1
    case(str() as s) = s
case async def af_:
    type(x: int, y: int = ...) -> int
    case(x, y=1) = x + y
yield case def gf:
    type(x: int) -> Iterator[int]
    case(x):
        yield x
case yield def gf_:
    type(x: int) -> Generator[int, None, str]
    case(x):
        yield x
        return "done"
async yield case def agf:
    type(x: int) -> AsyncIterator[int]
    type(x: str, y: str = ...) -> AsyncIterator[str]
    case(x, y=""):
        yield x
yield case def two_gf:
    type(x: int) -> Iterator[int]
    type(x: int, y: int) -> Generator[int, None, str]
    case(x, y):
        yield x
        return "done"
async case def two_agf:
    type(x: int) -> AsyncIterator[int]
    type(x: int, y: int) -> AsyncIterator[int]
    case(x, y):
        yield x
yield case def bad_gf:  # ERR
    type(x: int) -> int
    case(x):
        yield x  # PYRIGHT-ERR
case yield async def bad_agf:  # ERR
    type(x: int) -> Iterator[int]
    case(x):
        yield x  # PYRIGHT-ERR
class C:
    async case def am:
        type(self, x: int) -> int
        case(self, x) = x
    case yield async def agm:
        type(self, n: int) -> AsyncIterator[int]
        case(self, n):
            for i in range(n):
                yield i
    @staticmethod
    yield case def sgm:
        type(n: int) -> Iterator[int]
        case(n):
            yield n
    @classmethod
    case async def cam:
        type(cls, x: int) -> int
        case(cls, x) = x
    recursive case def count:
        case(self, 0, acc=0) = acc
        case(self, n, acc=0) = self.count(n - 1, acc + 1)
    case recursive def typed_count:
        type(self, n: int, acc: int = ...) -> int
        case(self, 0, acc=0) = acc
        case(self, n, acc=0) = self.typed_count(n - 1, acc + 1)
    recursive match def match_count(self, int(n), acc=0) = acc if n == 0 else self.match_count(n - 1, acc + 1)
    recursive def plain_count(self, n: int, acc: int = 0) -> int = acc if n == 0 else self.plain_count(n - 1, acc + 1)
union Shape:
    data Circle(r: int)
    data Square(side: int)
    with:
        async case def area:
            type(self) -> int
            case(Circle(r)) = r * r * 3
            case(Square(side)) = side * side
        yield case def sides:
            type(self) -> Iterator[int]
            case(Circle(_)):
                return
            case(Square(side)):
                yield from (side for _ in range(4))
async def main() -> None:
    ok1: int = await af(1)
    ok2: str = await af("a")
    ok3: int = await af_(1)
    ok4: List[int] = list(gf(1))
    ok5: Generator[int, None, str] = gf_(1)
    ok6: List[int] = [x async for x in agf(1)]
    ok7: List[str] = [x async for x in agf("a")]
    ok8: int = await C().am(1) + await C.cam(1)
    ok9: List[int] = [x async for x in C().agm(3)] + list(C.sgm(1))
    ok10: int = C().count(10) + C().typed_count(10) + C().match_count(10) + C().plain_count(10)
    ok11: int = await Circle(1).area()
    ok12: List[int] = list(Square(1).sides())
    ok13: Generator[int, None, str] = two_gf(1, 2)
    ok14: List[int] = [x async for x in two_agf(1, 2)]
    bad1: str = await af(1)  # ERR
    bad2: str = await af_(1)  # ERR
    bad3: List[str] = list(gf(1))  # ERR
    bad4: Generator[int, None, int] = gf_(1)  # ERR
    bad5: List[int] = [x async for x in agf("a")]  # ERR
    bad6: str = await C().am(1)  # ERR
    bad7: List[str] = [x async for x in C().agm(3)]  # ERR
    bad8: str = C().typed_count(10)  # ERR
    bad9: str = await Circle(1).area()  # ERR
    bad10 = af(1.5)  # ERR
    bad11: int = af(1)  # ERR
'''

composition_snip = '''
import typing
import decimal
from fractions import Fraction
def show(x: int) -> str = str(x)
def inc(x: int) -> int = x + 1
def shout(x: str) -> str = x + "!"
def find(x: int) -> int? = x or None
def pair(x: int) -> (int; str) = (x, str(x))
def add_len(x: int, y: str) -> int = x + len(y)
def words(x: str) -> str[] = x.split()
def join(xs: list[str]) -> str = " ".join(xs)
class Num:
    def __init__(self, x: int):
        self.x = x
    def plus(self, y: int) -> int = self.x + y
    def to[T](self, cls: type[T], default: T? = None) -> T = cls()
class FromAny(typing.Any):
    def __init__(self, x: int, y: int): ...

# functions that don't go together
f1 = show ..> inc  # ERR
f2 = inc <.. show  # ERR
f3 = show .. show  # ERR
f4 = inc ..> show ..> inc  # ERR
f5 = inc .. show .. inc  # ERR
f6 = inc ..> inc ..> inc ..> shout ..> shout  # ERR
f7 = inc ..> inc ..> show ..> show ..> shout ..> shout ..> shout ..> shout  # ERR
f8 = (..>)(show, inc)  # ERR
f9 = (<..)(inc, show)  # ERR
f10 = show ..?> inc  # ERR
f11 = Num ..> shout  # ERR
f12 = show ..> Num  # ERR
f13 = Num(1).plus ..> shout  # ERR
f14 = show ..> (x => x + 1)  # ERR
f15 = show ..> .no_such_method()  # ERR
f16 = words ..> inc  # ERR
f17 = words ..> len ..> shout  # ERR
f18 = words ..> " ".join ..> inc  # ERR
f19 = inc ..> shout ..*> add_len  # ERR
f20 = [1, 2] |> map$(show ..> inc) |> list  # ERR
f21 = ["a"] |> sorted$(key=(shout ..> inc))  # ERR
f22 = ["a"] |> filter$(shout ..> inc) |> list  # ERR
f23 = (
    inc  # MYPY
    ..> show
    ..> words
    ..> inc  # PYRIGHT
)
f24 = max ..> show ..> inc  # ERR
f25 = 5 ..> inc  # ERR
# (classes as a method's arguments don't keep type checkers from seeing what the method returns)
f26 = Num ..> .to(str) ..> inc  # PYRIGHT
f27 = Num ..> .to(Num) ..> .no_such_method()  # PYRIGHT
f28 = Num ..> .to(Fraction) ..> shout  # PYRIGHT
f29 = Num ..> .to(decimal.Decimal) ..> shout  # PYRIGHT
f30 = Num ..> .plus(str)  # ERR
f31 = safe_call$(inc) ..> .expect_error(ValueError) ..> .no_such_method()  # PYRIGHT
f32 = show ..> .upper() ..> inc  # PYRIGHT
f33 = Num ..> (n => n.plus(1)) ..> shout  # PYRIGHT

# functions that do
g1: int -> str = inc ..> inc ..> show ..> shout
g2: int -> str = show ..> words ..> map$(shout) ..> list ..> join
g3: str -> str = words ..> max$(key=len) ..> shout
g4: str -> str = words ..> sorted$(key=.lower()) ..> .[0] ..> shout
g5: int -> int? = find ..?> inc
g6: int -> int = pair ..*> add_len
g7: str -> int = int ..> abs ..> inc
g8: int -> int = Num ..> .plus(1) ..> inc
g9: str -> dict[str, int] = words ..> zip$(?, [1, 2]) ..> dict
g10: str -> int = words ..> lift(zip)(ident, map$(len)) ..> dict ..> .values() ..> sum
g11 = [inc, inc] |> reduce$((..), ?, inc)
g12: int -> str = inc ..> inc ..> inc ..> inc ..> inc ..> inc ..> inc ..> show
g13 = max ..> inc
g13(1, 2)
g14 = min ..> str ..> shout
g14([1, 2])
g15: int -> typing.Any = pair ..> (.[1]) ..> words ..*> print ..> print
g16: int -> int? = inc ..> find ..?> inc ..> ident
g17: int -> FromAny = FromAny$(?, 1)  # (a class that inherits from an unknown one could be anything)
g18: int -> str = FromAny$(?, 1) ..> str ..> shout
g12("a")  # ERR
g19: int -> int = Num ..> .to(str) ..> shout ..> len ..> Num ..> .to(Num, default=Num(1)) ..> .plus(1)
g20: int -> int = Num ..> .to(Fraction) ..> .numerator
g21 = safe_call$(inc) ..> .expect_error(ValueError, KeyError) ..> .result_or(None)
# what's known about a variable isn't known in a lambda, so type checkers don't see one that uses it
def in_loop(y: int?, xs: int[]) -> list[int]:
    found: list[int] = []
    while y is not None:
        found += xs |> map$(Num ..> .plus(y)) |> list
        y = y - 1 if y > 0 else None
    return found
class InClass:
    Inner = str
    shouted = Num ..> .to(Inner) ..> shout
    match int(Limit) in 1:
        over = Num ..> .plus(Limit) ..> inc
'''

data_ops_snip = '''
data vector(*pts):
    """Immutable n-vector."""
    def __new__(cls, *pts):
        if len(pts) == 1 and pts[0] `isinstance` vector:
            return pts[0]
        return pts |*> makedata$(cls)
    def __add__(self, vector(*other_pts)
                if len(other_pts) == len(self.pts)) =
        map((+), self.pts, other_pts) |*> vector
    def __mul__(self, other):
        match vector(*other_pts) in other:
            assert len(other_pts) == len(self.pts)
            return map((*), self.pts, other_pts) |> sum
        else:
            return self.pts |> map$(.*other) |*> vector
    def __rmul__(self, other) = self * other
data Point(x: int, y: int):
    def __add__(self, other: Point) -> Point = Point(self.x + other.x, self.y + other.y)
    def __mul__(self, other: Point) -> int = self.x * other.x + self.y * other.y
    def __rmul__(self, other: int) -> Point = Point(other * self.x, other * self.y)
data Untyped(x, y):
    def __mul__(self, other) = self.x * other.x + self.y * other.y
class Base:
    def name(self) -> str = "base"
data Scaled(x: int) from Base:
    def __mul__(self, other: Scaled) -> int = self.x * other.x  # MYPY
data Vec(n: int, *xs: float):
    def __mul__(self, other: Vec) -> float = map((*), self.xs, other.xs) |> sum
data Box[T](item: T):
    def __add__(self, other: Box[T]) -> list[T] = [self.item, other.item]
union Expr:
    data Num(n: int):
        def __add__(self, other: Expr) -> Expr = Add(self, other)
    data Add(left: Expr, right: Expr)
data Lit(n: int):
    def (*)(self, other: Lit) -> int = self.n * other.n
data Money(cents: int):
    def __mul__(self, times: float) -> Money = Money(int(self.cents * times))
    __rmul__ = __mul__
    def __add__(self, other: Money) -> Money = Money(self.cents + other.cents)
data Cased(x: int):
    case def __add__:
        type(self, other: int) -> str
        type(self, other: str) -> int
        case(self, int() as other) = str(other + self.x)
        case(self, str() as other) = len(other) + self.x
    case def __mul__:
        type(self, other: Cased) -> int
        case(self, Cased(y)) = self.x * y
union Tree[T]:
    data Leaf(value: T)
    data Pair(left: Tree[T], right: Tree[T]):
        def __mul__(self, other: str) -> str = other  # ERR
    data Empty()
    with:
        def __add__(self, other: Tree[T]) -> Tree[T] = other
        def __mul__(self, other: int) -> list[Tree[T]] = []
class Sizes:
    union Size:
        data Width(n: int)
        with:
            def __mul__(self, other: int) -> int = other
data Wrong(x: int):
    def __add__(self, other: Undefined) -> int = 1  # ERR
    def __mul__(self, other: Wrong) -> int = "a"  # ERR
v: vector = vector(1, 2)
ok1: int | vector = v * v
ok2: vector = v + v
ok3: vector = 2 * v
ok4: Point = Point(1, 2) + Point(3, 4)
ok5: int = Point(1, 2) * Point(3, 4) + Untyped(1, 2) * Untyped(3, 4)
ok6: Point = 2 * Point(1, 2)
ok7: int = Scaled(1) * Scaled(2)
ok8: str = Scaled(1).name()
ok9: float = Vec(1, 2.0) * Vec(1, 3.0)
ok10: list[int] = Box(1) + Box(2)
ok11: Expr = Num(1) + Num(2)
ok12: int = Lit(1) * Lit(2)
ok13: Money = 1.5 * (Money(1) + Money(3)) * 2
ok14: int = Cased(1) + (Cased(2) + 3) + Cased(4) * Cased(5)
ok15: Tree[int] = Leaf(1) + Leaf(2)
ok16: list[Tree[int]] = Leaf(1) * 3
ok17: int = Point(1, 2).x + Box(1).item + Vec(1, 2.0).n
match Point(x, y) in Point(1, 2):
    ok18: int = x + y
bad1: str = Point(1, 2) * Point(3, 4)  # ERR
bad2: str = Point(1, 2) + Point(3, 4)  # ERR
bad3 = Point(1, 2) + 1  # ERR
bad4: str = Point(1, 2).x  # ERR
bad5: str = Box(1) + Box(2)  # ERR
bad6: str = Vec(1, 2.0) * Vec(1, 3.0)  # ERR
bad7 = Point("a", 2)  # ERR
bad8: str = 2 * Money(1)  # MYPY
bad9: str = Leaf(1) + Leaf(2)  # ERR
bad10 = Leaf(1) + 1  # ERR
bad11: str = Sizes.Width(1) * 2  # ERR
'''

mypy_snip_err = '''error: Incompatible types in assignment (expression has type'''

# (MyPy should see the types of the names that patterns bind on Python 3.10+ targets, rather than Any: lines marked "# ERR"
#  should get MyPy errors, including, as for Python's match statement, a name that a pattern captures with a type
#  incompatible with what it was bound to before, which MyPy allows with --allow-redefinition; with that, no target should
#  get any errors that aren't in the code, which some used to)
data_methods_snip = '''
from typing import Any, Generator, Iterator, List
data Version(major: int, minor: int):
    def __lt__(self, other: Version) -> bool = self.major < other.major
    def __le__(self, other: Version) -> bool = self.major <= other.minor
    def __gt__(self, other: Version) -> bool = self.major > other.missing  # ERR
    def __ge__(self, other: Version) -> bool = "a"  # ERR
class Base:
    def name(self) -> str = "base"
data Named(x: int, y: str) from Base:
    def __iter__(self) -> Iterator[bytes] = iter([b"a"])  # NOQA
    def __contains__(self, item: bytes) -> bool = item == b"a"  # MYPY
data Row(name: str, cells: List[float]):
    def __iter__(self) -> Generator[float, None, None]:
        yield from self.cells
    def __len__(self) -> int = len(self.cells)
    def __contains__(self, cell: float) -> bool = cell in self.cells
    def __getitem__(self, col: str) -> float = self.cells[ord(col)]
    def count(self, cell: float) -> int = self.cells.count(cell)
    def index(self, cell: float) -> str = str(self.cells.index(cell))
match data Checked(int() as n):
    def __iter__(self) -> Iterator[str] = iter([str(self.n)])  # NOQA
data Rest[T](first: int, *rest: T):
    def __iter__(self) -> Iterator[T] = iter(self.rest)  # NOQA
data Constrained[T: (int, str)](x: T, *rest: T):
    def get(self) -> T = self.x
    def bad(self) -> int = "a"  # ERR
union Maybe[T: (int, str)]:
    data Just(x: T)
    data Nothing
    with:
        def is_just(self) -> bool = isinstance(self, Just)
Unknown: Any = object
data OnUnknown(x: int, y: str) from Unknown
union Unknowns:
    data IsUnknown(x: int) from Unknown
    data IsKnown(y: str)
    with:
        def show(self) -> str:
            match self:
                case IsUnknown(int(x)):
                    return str(x)
                case IsKnown(str(y)):
                    return y
def on_unknown(p: OnUnknown) -> int:
    match OnUnknown(int(x), y) in p:
        return x + len(y)
    return 0
data BadLen(x: int):
    def __len__(self) -> int = "a"  # ERR
data BadLenType(x: int):
    def __len__(self) -> str = "a"  # ERR
data BadIter(x: int):
    def __iter__(self) -> int = 1  # ERR
data BadItems(x: int):
    def __iter__(self) -> Iterator[str] = iter([self.x])  # ERR
data NotIterator(x: int):
    def __iter__(self) -> List[int] = [self.x]  # ERR
data BadContains(x: int):
    def __contains__(self, item: int) -> str = "a"  # PYRIGHT
union Stack[T]:
    data Push(top: T, below: Stack[T])
    data Bottom()
    with:
        def __iter__(self) -> Iterator[T]:
            match self:
                case Push(top, below):
                    yield top
                    yield from below
                case Bottom():
                    pass
        def __len__(self) -> int = sum(1 for _ in self)
        def __contains__(self, item: T) -> bool = any(item == x for x in self)
        def __getitem__(self, i: int) -> T = list(self)[i]
        def __lt__(self, other: Stack[T]) -> bool = len(self) < len(other)
        def __le__(self, other: Stack[T]) -> bool = len(self) <= len(other)
        def __gt__(self, other: Stack[T]) -> bool = len(self) > len(other)
        def __ge__(self, other: Stack[T]) -> bool = len(self) >= len(other)
        def count(self, item: T) -> int = "a"  # ERR
        def index(self, item: T) -> int = item  # ERR
def stack_errs(stack: Stack[int]) -> None:
    ok1: int = sum(stack) + stack[0] + stack[-1] + max(stack) + stack.count(1)
    ok2: List[int] = [x for x in stack]
    ok3: List[str] = stack |> map$(str) |> list
    ok4: bool = 1 in stack and stack < stack
    ok5: int[] = stack
    err1: str = next(iter(stack))  # ERR
    err2: List[str] = list(stack)  # ERR
    err3 = "a" in stack  # ERR
    err4: str[] = stack  # ERR
    err5 = stack["a"]  # ERR
    err6 = stack < 1  # ERR
    err7 = stack.count("a")  # ERR
ok1: List[bytes] = list(Named(1, "a"))
ok2: float = sum(Row("a", [1.0])) + Row("a", [1.0])["a"]
ok3: str = Row("a", [1.0]).index(1.0) + Named(1, "a").name()
ok4: List[str] = list(Checked(1)) + list(Rest(1, "a"))
ok5: Version = max(Version(1, 2), Version(3, 4))
ok6: str = Constrained("a", "b").get()
ok7: bool = Just(1).is_just()
ok8: Stack[int] = Push(1, Push(2, Bottom()))
err1 = Version(1, 2) < 1  # ERR
err2: List[int] = list(Named(1, "a"))  # ERR
err3 = Row("a", [1.0])[0]  # ERR
'''

imported_data_iter_snip = '''
from typing import Iterator
from .{other} import {other}_letters, {other}_numbers
data {name}_numbers(first: int, *rest: int)
data {name}_letters(word: str, count: int):
    def __iter__(self) -> Iterator[str] = iter(self.word * self.count)  # NOQA
def first_of(x: {other}_letters) -> str:
    match x:
        case [first, _]:
            return first
        case {other}_letters(word, _):
            return word
def last_of(xs: {other}_numbers) -> int:
    match xs:
        case [_, _, last]:
            return last
        case {other}_numbers(first, *_):
            return first
'''

mypy_match_bindings_snip = '''
import typing

data Point(x: int, y: int)

class Box:
    __match_args__ = ("item",)
    def __init__(self, item: int) -> None:
        self.item = item

def describe(x: int | str) -> str:
    match x:
        case int(n) if n > 0:
            bad1: str = n  # ERR
            return str(n + 1)
        case int(n):
            return "non-positive"
        case str(s):
            return s

def first_or_len(xs: int[]) -> int:
    match xs:
        case [a]:
            bad2: str = a  # ERR
            return a
        case [a, b]:
            return a + b
        case _:
            return len(xs)

def shapes(p: Point | Box) -> int:
    match p:
        case Point(x, y):
            bad3: str = x  # ERR
            return x + y
        case Box(item):
            return item
    return 0

def either(x: int | str) -> int:
    match x:
        case int(n) or str(n):
            ok: int | str = n
            bad4: int = n  # ERR
    return 0

def in_loop(xs: typing.List[int | str]) -> int:
    total = 0
    for x in xs:
        match x:
            case int(n):
                total += n
            case str(n):
                bad5: int = n  # ERR
                total += len(n)
    return total

def statements(x: int | str, y: int | str) -> int:
    match int(n) in x:
        bad6: str = n  # ERR
        return n
    match str(n) in y:  # ERR (redefinition)
        return len(n)
    return 0

match def double(int(n)) -> int:
    bad7: str = n  # ERR
    return n * 2

data Item[T](item: T, label: str)

def item_or_len(x: Item[int], y: Item[Item[str]]) -> int:
    match x, y:
        case Item(n, "a"), _:
            bad11: str = n  # ERR
            return n
        case _, Item(Item(s, _), item_label) as whole:
            bad12: int = s  # ERR
            bad13: int = item_label  # ERR
            same: Item[Item[str]] = whole
            return len(s)
    return 0

# (what an earlier case handled is no longer possible, which MyPy can't tell, so it doesn't get told what type the field has)
def after_none(x: Item[int?], y: Item[Item[int]?]) -> int:
    match x:
        case Item(None, _):
            return 0
        case Item(n, _):
            total = n + 1
    match y:
        case Item(Item(m, _), _):
            bad14: str = m  # ERR
        case Item(nothing, nothing_label):
            is_none: None = nothing
            bad15: int = nothing_label  # ERR
    return total
case def after_checked:
    type(x: Item[int?]) -> int
    case(Item(item=n) if n is not None) = n
    case(Item(nothing, _)) =
        is_none: None = nothing
        0

def nested(xs: typing.Tuple[int | str, int | str]) -> int:
    match xs:
        case (int() as n, _) | (_, int() as n):
            bad10: str = n  # ERR
            return n
        case (_, s and str()):
            return len(s)
    return 0

def destructure(xs: typing.Tuple[int, str], p: Point) -> int:
    (int(a), str(b)) = xs
    bad8: str = a  # ERR
    Point(x, y) = p
    bad9: str = y  # ERR
    return a + len(b) + x + y
'''


mypy_args = ["--follow-imports", "silent", "--ignore-missing-imports", "--allow-redefinition"]

ignore_type_errs_with = (
    "with error: MyPy error",
    "with error: Pyright error",
    "tutorial.py",
    "tutorial.coco:",
    # (the Pyright equivalent of passing --ignore-missing-imports to MyPy, since tests import modules compiled later)
    "[reportMissingImports]",
    "unused 'type: ignore' comment",
    "site-packages/numpy",
    ".py: error:"
)

ignore_atexit_errors_with = (
    "Traceback (most recent call last):",
    "sqlite3.ProgrammingError",
    "OSError: handle is closed",
)

# a file for test_traceback_lines
traceback_hidden_snip = """import traceback
only_ints = def (int() as x) => x + 1
no_args = def () => 1
def three(x) = [x] |> map$(only_ints ..> str) |> list
def two(x) = three(x)
def one(x) = two(x)
try:
    no_args(1)
except TypeError:
    traceback.print_exc()
one("a")
"""

ignore_last_lines_with = (
    "DeprecationWarning: The distutils package is deprecated",
    "from distutils.version import LooseVersion",
    ": CoconutWarning: Deprecated use of ",
    "Populating initial parsing cache",
    "_coconut.warnings.warn(",
    ": SyntaxWarning: ",
    "  assert_raises(",
    "  assert ",
    "  if x is 1:",
)

compiled_from_prefix = '    compiled from "'

kernel_installation_msg = (
    "Coconut: Successfully installed Jupyter kernels: '"
    + "', '".join((icoconut_custom_kernel_name,) + icoconut_default_kernel_names) + "'"
)

always_sys_versions = (
    supported_py2_vers[-1],
    supported_py3_vers[-2],
    supported_py3_vers[-1],
)


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

def escape(inputstring):
    """Performs basic shell escaping.
    Not by any means complete, should only be used on coconut_snip."""
    if WINDOWS:
        return inputstring.replace("<", "^^^<").replace(">", "^^^>")
    else:
        return '"' + inputstring.replace("$", "\\$").replace("`", "\\`") + '"'


def call_with_import(module_name, extra_argv=[], assert_result=True):
    """Import module_name and run module.main() with given argv, capturing output."""
    pytest.register_assert_rewrite(py_str(module_name))
    print("import", module_name, "with extra_argv=" + repr(extra_argv))
    old_stdout, sys.stdout = sys.stdout, LoggingStringIO(sys.stdout)
    old_stderr, sys.stderr = sys.stderr, LoggingStringIO(sys.stderr)
    old_argv = sys.argv
    try:
        with using_coconut():
            if sys.version_info >= (2, 7):
                module = importlib.import_module(module_name)
            else:
                module = imp.load_module(module_name, *imp.find_module(module_name))
            sys.argv = [module.__file__] + extra_argv
            result = module.main()
            if assert_result:
                assert result
    except SystemExit as err:
        retcode = err.code or 0
    except BaseException:
        logger.print_exc()
        retcode = 1
    else:
        retcode = 0
    finally:
        sys.argv = old_argv
        stdout = sys.stdout.getvalue()
        stderr = sys.stderr.getvalue()
        sys.stdout = old_stdout
        sys.stderr = old_stderr
    return stdout, stderr, retcode


# runs the coconut command with the arguments that it's given, except that a process that compiles dies.coco dies
dying_compiler_script = """
import os
import sys

from coconut.api import cmd
from coconut.compiler import Compiler

parse_file = Compiler.parse_file

def dying_parse_file(self, inputstring, *args, **kwargs):
    if "dies" in inputstring:
        os._exit(1)
    return parse_file(self, inputstring, *args, **kwargs)

Compiler.parse_file = dying_parse_file

if __name__ == "__main__":
    cmd(sys.argv[1:])
"""


def call(
    raw_cmd,
    assert_output=False,
    check_type_errors=False,
    check_errors=True,
    stderr_first=False,
    expect_retcode=0,
    convert_to_import=False,
    assert_output_only_at_end=None,
    ignore_output=False,
    **kwargs
):
    """Execute a shell command and assert that no errors were encountered."""
    if isinstance(raw_cmd, str):
        cmd = raw_cmd.split()
    else:
        cmd = raw_cmd

    print()
    logger.log_cmd(cmd)

    if assert_output is False:
        assert_output = ("",)
    elif assert_output is True:
        assert_output = ("<success>",)
    elif isinstance(assert_output, str):
        if assert_output_only_at_end is None and "\n" in assert_output:
            assert_output_only_at_end = False
        assert_output = (assert_output,)
    else:
        assert_output = tuple(x if x is not True else "<success>" for x in assert_output)
    if assert_output_only_at_end is None:
        assert_output_only_at_end = True

    if convert_to_import is None:
        convert_to_import = (
            cmd[0] == sys.executable
            and cmd[1] != "-c"
            and cmd[1:3] != ["-m", "coconut"]
        )

    if convert_to_import:
        assert cmd[0] == sys.executable
        if cmd[1] == "-m":
            module_name = cmd[2]
            extra_argv = cmd[3:]
            stdout, stderr, retcode = call_with_import(module_name, extra_argv)
        else:
            module_path = cmd[1]
            extra_argv = cmd[2:]
            module_dir = os.path.dirname(module_path)
            module_name = os.path.splitext(os.path.basename(module_path))[0]
            if os.path.isdir(module_path):
                module_name += ".__main__"
            with using_sys_path(module_dir):
                stdout, stderr, retcode = call_with_import(module_name, extra_argv)
    elif ignore_output:
        retcode = run_cmd(raw_cmd, raise_errs=False, **kwargs)
        stdout = stderr = ""
    else:
        stdout, stderr, retcode = call_output(raw_cmd, color=False, **kwargs)

    if expect_retcode is not None:
        assert retcode == expect_retcode, "Return code not as expected ({retcode} != {expect_retcode}) in: {cmd!r}".format(
            retcode=retcode,
            expect_retcode=expect_retcode,
            cmd=raw_cmd,
        )
    if stderr_first:
        out = stderr + stdout
    else:
        out = stdout + stderr

    raw_lines = out.splitlines()
    lines = []
    i = 0
    while True:
        if i >= len(raw_lines):
            break
        line = raw_lines[i]

        # ignore https://bugs.python.org/issue39098 errors
        if sys.version_info < (3, 9) and (
            line == "Error in atexit._run_exitfuncs:"
            or (
                line == "Traceback (most recent call last):"
                and i + 1 < len(raw_lines)
                and "concurrent/futures/process.py" in raw_lines[i + 1]
                and "_python_exit" in raw_lines[i + 1]
            )
        ):
            while True:
                i += 1
                if i >= len(raw_lines):
                    break

                new_line = raw_lines[i]
                if not new_line.startswith(" ") and not any(test in new_line for test in ignore_atexit_errors_with):
                    i -= 1
                    break
            continue

        # combine mypy error lines
        if any(infix in line for infix in mypy_err_infixes) and i < len(raw_lines) - 1:
            # always add the next line, since it might be a continuation of the error message
            line += "\n" + raw_lines[i + 1]
            i += 1
            # then keep adding more lines if they start with whitespace, since they might be the referenced code
            for j in range(i + 2, len(raw_lines)):
                next_line = raw_lines[j]
                if next_line.lstrip() == next_line:
                    break
                line += "\n" + next_line
                i += 1

        lines.append(line)
        i += 1

    for line in lines:
        for errstr in always_err_strs:
            assert errstr not in line, "{errstr!r} in {line!r}".format(errstr=errstr, line=line)
        if check_errors and not line.startswith(progress_line_starts) and not any(ignore in line for ignore in ignore_error_lines_with):
            assert "Traceback (most recent call last):" not in line, "Traceback in " + repr(line)
            assert "Exception" not in line, "Exception in " + repr(line)
            assert "Error" not in line, "Error in " + repr(line)
        if check_type_errors and all(test not in line for test in ignore_type_errs_with):
            assert "error:" not in line, "Type checker error in " + repr(line)

    if assert_output_only_at_end:
        last_line = ""
        for i in reversed(range(len(lines))):
            line = lines[i]
            # (warnings issued by compiled code are followed by where in the Coconut source they came from, and its line)
            if compiled_from_prefix in line or i > 0 and compiled_from_prefix in lines[i - 1]:
                continue
            if not any(ignore in line for ignore in ignore_last_lines_with):
                last_line = line
                break
        if assert_output is None:
            assert not last_line, "Expected nothing; got:\n" + "\n".join(repr(li) for li in raw_lines)
        else:
            assert any(x in last_line for x in assert_output), (
                "Expected " + ", ".join(repr(s) for s in assert_output)
                + " in " + repr(last_line)
                + "; got:\n" + "\n".join(repr(li) for li in raw_lines)
            )
    else:
        got_output = "\n".join(raw_lines) + "\n"
        assert any(x in got_output for x in assert_output), "Expected " + repr(assert_output) + "; got " + repr(got_output)


def call_python(args, **kwargs):
    """Calls the current Python."""
    if get_bool_env_var("COCONUT_TEST_DEBUG_PYTHON"):
        args = ["-X", "dev"] + args
    call([sys.executable] + args, **kwargs)


def get_coconut_args(args):
    """Add the default test arguments to the given Coconut arguments."""
    # (Coconut warns about --jobs when it only compiles one file, which can be shown after what running the file prints; the
    #  source comes first)
    compiles_many = "--and" in args or bool(args) and os.path.isdir(args[0])
    if default_recursion_limit is not None and "--recursion-limit" not in args:
        args = ["--recursion-limit", default_recursion_limit] + args
    if default_stack_size is not None and "--stack-size" not in args:
        args = ["--stack-size", default_stack_size] + args
    if default_jobs is not None and "--jobs" not in args and compiles_many:
        args = ["--jobs", default_jobs] + args
    return args


def get_coconut_cmd(args):
    """Get the command to call Coconut with the given arguments (and the default test arguments)."""
    return [sys.executable, "-m", "coconut"] + get_coconut_args(args)


def call_coconut(args, **kwargs):
    """Calls Coconut."""
    args = get_coconut_args(args)
    if ("--mypy" in args or "--pyright" in args) and "check_type_errors" not in kwargs:
        kwargs["check_type_errors"] = True
    if PY26:
        call(["coconut"] + args, **kwargs)
    else:
        call_python(["-m", "coconut"] + args, **kwargs)


def comp(path=None, folder=None, file=None, args=[], **kwargs):
    """Compiles a test file or directory."""
    paths = []
    if path is not None:
        paths.append(path)
    compdest = os.path.join(dest, *paths)
    if folder is not None:
        paths.append(folder)
    if file is not None:
        paths.append(file)
    source = os.path.join(src, *paths)
    if "--and" in args:
        additional_compdest = os.path.join(additional_dest, *paths)
        args.remove("--and")
        args = ["--and", source, additional_compdest] + args
    call_coconut([source, compdest] + args, **kwargs)


def rm_path(path, allow_keep=False):
    """Delete a path."""
    path = os.path.abspath(fixpath(path))
    assert not base_dir.startswith(path), "refusing to delete Coconut itself: " + repr(path)
    if allow_keep and get_bool_env_var("COCONUT_KEEP_TEST_FILES"):
        return
    try:
        if os.path.isdir(path):
            if WINDOWS:
                # (Windows can't delete read-only files, which Git makes)
                for dirpath, _, filenames in os.walk(path):
                    for filename in filenames:
                        os.chmod(os.path.join(dirpath, filename), stat.S_IREAD | stat.S_IWRITE)
            shutil.rmtree(path)
        elif os.path.isfile(path):
            os.remove(path)
    except OSError:
        logger.print_exc()


@contextmanager
def using_paths(*paths):
    """Removes paths at the beginning and end."""
    for path in paths:
        rm_path(path)
    try:
        yield
    finally:
        for path in paths:
            rm_path(path, allow_keep=True)


@contextmanager
def using_temp_files(files):
    """Create a temporary directory with the given {path: contents} in it, whose paths use /."""
    temp_dir = tempfile.mkdtemp()
    try:
        for path, contents in files.items():
            path = os.path.join(temp_dir, *path.split("/"))
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            with univ_open(path, "w") as opened:
                opened.write(contents)
        yield temp_dir
    finally:
        # (on Windows, this fails until every process that's running in it, such as one that's still being stopped, has exited)
        for attempts_left in reversed(range(100 if WINDOWS else 1)):
            try:
                shutil.rmtree(temp_dir)
                break
            except OSError:
                if not attempts_left:
                    raise
                time.sleep(0.1)


def compiled_target(path):
    """Get the target that the given compiled file was compiled for."""
    with univ_open(path, "r") as compiled_file:
        return re.search(r"_coconut_header_info = \('[^']*', '(\d*)', \w+\)", compiled_file.read()).group(1)


@contextmanager
def using_dest(dest=dest, allow_existing=False):
    """Makes and removes the dest folder."""
    try:
        os.mkdir(dest)
    except Exception:
        if not allow_existing:
            rm_path(dest)
            os.mkdir(dest)
    try:
        yield
    finally:
        rm_path(dest, allow_keep=True)


def clean_caches():
    """Clean out all __coconut_cache__ dirs."""
    for dirpath, dirnames, filenames in os.walk(tests_dir):
        for name in dirnames:
            if name == coconut_cache_dir:
                rm_path(os.path.join(dirpath, name))


@contextmanager
def using_caches():
    """Cleans caches at start and end."""
    clean_caches()
    try:
        yield
    finally:
        clean_caches()


@contextmanager
def using_coconut(fresh_logger=True, fresh_api=False):
    """Decorator for ensuring that coconut.terminal.logger and coconut.api.* are reset."""
    saved_logger = logger.copy()
    if fresh_api:
        setup()
        auto_compilation(False)
    if fresh_logger:
        logger.reset()
    try:
        yield
    finally:
        setup()
        auto_compilation(False)
        logger.copy_from(saved_logger)


@contextmanager
def using_sys_path(path, prepend=False):
    """Adds a path to sys.path."""
    old_sys_path = sys.path[:]
    if prepend:
        sys.path.insert(0, path)
    else:
        sys.path.append(path)
    try:
        yield
    finally:
        sys.path[:] = old_sys_path


def add_test_func_name(test_func, cls):
    """Decorator for test functions."""
    @functools.wraps(test_func)
    def new_test_func(*args, **kwargs):
        print(
            """

===============================================================================
running {cls_name}.{name}...
===============================================================================""".format(
                cls_name=cls.__name__,
                name=test_func.__name__,
            ),
        )
        return test_func(*args, **kwargs)
    return new_test_func


def add_test_func_names(cls):
    """Decorator for test classes."""
    for name, attr in cls.__dict__.items():
        if name.startswith("test_") and callable(attr):
            setattr(cls, name, add_test_func_name(attr, cls))
    return cls


def spawn_cmd(cmd, args=(), **kwargs):
    """Version of pexpect.spawn that prints the command being run."""
    import pexpect  # hide import since not always available
    print("\n>", " ".join([cmd] + list(args)))
    return pexpect.spawn(cmd, list(args), **kwargs)


# starts the interpreter, but first makes importing hold_module (which the interpreter does while setting up) wait
#  until go_file exists, and importing fail_module fail (in the module's loader, since finders are called with
#  the global import lock held, which would hold up every other import)
spawn_interpreter_script = '''
import os
import sys
import time
from importlib.machinery import PathFinder


class SetupLoader(object):
    def __init__(self, loader):
        self.loader = loader

    def create_module(self, spec):
        return self.loader.create_module(spec)

    def exec_module(self, module):
        if module.__name__ == {hold_module!r}:
            while not os.path.exists({go_file!r}):
                time.sleep(0.01)
        if module.__name__ == {fail_module!r}:
            raise RuntimeError("importing " + module.__name__ + " failed for this test")
        self.loader.exec_module(module)


class SetupFinder(object):
    def find_spec(self, name, path=None, target=None):
        if name not in ({hold_module!r}, {fail_module!r}):
            return None
        spec = PathFinder.find_spec(name, path, target)
        if spec is not None:
            spec.loader = SetupLoader(spec.loader)
        return spec


sys.meta_path.insert(0, SetupFinder())

from coconut.main import main
main()
'''


# what test_prompt_completion completes
prompt_completion_code = r"""
import os
lazy import json as unloaded
code_run = []
some_name = _private_name = 1
xs = [1, 2]
class Slotted:
    __slots__ = ("slot",)
    def __init__(self):
        self.slot = "abc"
class Class:
    klass = "abc"
    _private = 1
    def __init__(self):
        self.inst = [1, 2]
        self.slotted = Slotted()
    def method(self) = 1
    @property
    def prop(self):
        code_run.append("prop")
        return "abc"
    def __getattr__(self, name):
        code_run.append(name)
        return "abc"
obj = Class()
data Point(field_x, field_y)
point = Point(1, 2)
"""


def spawn_interpreter(temp_dir, hold_module=None, fail_module=None):
    """Start the interpreter in a terminal (with its history in temp_dir), with importing hold_module waiting until
    the returned go function is called and importing fail_module failing (see spawn_interpreter_script)."""
    go_file = os.path.join(temp_dir, "go")
    script_file = os.path.join(temp_dir, "spawn_interpreter.py")
    with univ_open(script_file, "w") as opened:
        opened.write(spawn_interpreter_script.format(hold_module=hold_module, fail_module=fail_module, go_file=go_file))
    env = os.environ.copy()
    env[home_env_var] = temp_dir
    # (so that prompt_toolkit only shows the prompt once it's reading input from the terminal, which it doesn't
    #  for a dumb terminal, and doesn't ask for the cursor's position, which pexpect wouldn't answer)
    env["TERM"] = "xterm"
    env["PROMPT_TOOLKIT_NO_CPR"] = "1"
    p = spawn_cmd(sys.executable, [script_file], env=env, encoding="utf-8")
    # (which only shows up if the test fails)
    p.logfile_read = sys.stdout

    def go():
        with univ_open(go_file, "w"):
            pass
    return p, go


def interpreter_exit_status(p):
    """Wait for the interpreter started by spawn_interpreter to exit, and return its exit status."""
    import pexpect as pexpect_module  # hide import since not always available
    pexpect(p, pexpect_module.EOF)
    p.close()
    return p.exitstatus


def kill_group(proc):
    """Kill the given process, which has to be in a session of its own (except on Windows), and everything that it started."""
    if WINDOWS:
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)])
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def replace_file(old_path, new_path):
    """Rename a file, replacing any file that already has the new name (which os.rename doesn't do on Windows)."""
    getattr(os, "replace", os.rename)(old_path, new_path)


class WatchProcess(object):
    """A coconut --watch that's running, with its output going to log_path."""
    # (generous, since just starting the compiler can take a while on PyPy)
    timeout = 300  # seconds
    poll_interval = .1  # seconds

    def __init__(self, proc, log_path):
        self.proc = proc
        self.log_path = log_path

    def read_log(self):
        """Get everything that has been output."""
        with univ_open(self.log_path, "r") as opened:
            return opened.read()

    def wait_for(self, desc, condition):
        """Wait until condition() is true."""
        stop_time = time.time() + self.timeout
        while not condition():
            assert self.proc.poll() is None, "coconut --watch exited with " + str(self.proc.returncode) + " while waiting for " + desc + ":\n" + self.read_log()
            assert time.time() < stop_time, "timed out waiting for " + desc + ":\n" + self.read_log()
            time.sleep(self.poll_interval)

    def stop(self, retcode=0):
        """Stop it (as Ctrl-C does)."""
        if WINDOWS:
            # (where only a Ctrl-C for everything in the same console, including the tests, can be sent, so this only kills it)
            kill_group(self.proc)
            assert "Traceback" not in self.read_log(), self.read_log()
            return
        self.proc.send_signal(signal.SIGINT)
        stop_time = time.time() + self.timeout
        while self.proc.poll() is None:
            assert time.time() < stop_time, "coconut --watch didn't stop on SIGINT:\n" + self.read_log()
            time.sleep(self.poll_interval)
        watch_log = self.read_log()
        assert self.proc.returncode == retcode, "coconut --watch exited with " + str(self.proc.returncode) + ":\n" + watch_log
        assert "stopping watcher" in watch_log, watch_log
        assert "Traceback" not in watch_log, watch_log


@contextmanager
def running_watch(args, log_path):
    """Run coconut --watch with the given arguments and its output going to log_path, yielding a WatchProcess once it's watching."""
    cmd = get_coconut_cmd(args + ["--watch"])
    print("\n>", " ".join(cmd))
    with open(log_path, "w") as log_file:
        # (in a session of its own so that it and everything it starts can all be killed if anything goes wrong)
        new_session_kwargs = {} if WINDOWS else dict(preexec_fn=os.setsid) if PY2 else dict(start_new_session=True)
        # (read_log reads it as UTF-8, which isn't what Python writes to files on Windows by default)
        with using_env_vars({"COCONUT_USE_COLOR": "FALSE", "PYTHONIOENCODING": "utf-8"}):
            proc = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, **new_session_kwargs)
        try:
            watch = WatchProcess(proc, log_path)
            watch.wait_for("the initial compile", lambda: "Watching" in watch.read_log())
            yield watch
        finally:
            if proc.poll() is None:
                kill_group(proc)


@contextmanager
def using_env_vars(env_vars):
    """Run using the given environment variables."""
    old_env = os.environ.copy()
    os.environ.update(env_vars)
    try:
        yield
    finally:
        for k in env_vars:
            del os.environ[k]
        os.environ.update(old_env)


def list_kernel_names():
    """Get a list of installed jupyter kernels."""
    stdout, stderr, retcode = call_output(["jupyter", "kernelspec", "list"])
    if not stdout:
        stdout, stderr = stderr, ""
    assert not retcode and not stderr, stderr
    return stdout


@contextmanager
def using_kernel(kernel_dict, temp_dir, cwd):
    """Get a client for a Jupyter kernel that's started as Jupyter does, from a kernel.json with the given contents, in the given directory."""
    from jupyter_client.manager import KernelManager
    from jupyter_client.kernelspec import KernelSpecManager
    kernel_dir = os.path.join(temp_dir, "kernels", "coconut_launch_test")
    os.makedirs(kernel_dir)
    with univ_open(os.path.join(kernel_dir, "kernel.json"), "w") as kernel_file:
        kernel_file.write(json.dumps(kernel_dict))
    manager = KernelManager(
        kernel_name="coconut_launch_test",
        kernel_spec_manager=KernelSpecManager(kernel_dirs=[os.path.join(temp_dir, "kernels")]),
    )
    manager.start_kernel(cwd=cwd)
    try:
        client = manager.client()
        client.start_channels()
        try:
            client.wait_for_ready(timeout=120)
            yield client
        finally:
            client.stop_channels()
    finally:
        manager.shutdown_kernel(now=True)


class KernelDebugger(object):
    """Uses the debugger of a Jupyter kernel the way that JupyterLab does, given a client for the kernel."""
    # what debugpy puts variables that aren't usually interesting in
    variable_groups = {"special variables", "function variables", "class variables", "protected variables", "return values"}

    def __init__(self, client):
        self.client = client
        self.num_requests = 0
        self.cells = {}
        self.output = ""
        self.stacks_file = None

    def save_stacks_to(self, stacks_file):
        """Have the kernel write its process ID and, when it's sent SIGUSR1, what each of its threads is doing to the given file."""
        if WINDOWS:
            return  # (which doesn't have signals like SIGUSR1)
        self.stacks_file = stacks_file
        # (leaving no variables behind, since the debugger would show them)
        assert self.run_cell("""
import faulthandler, os, signal
stacks_file = open(%r, "w")
stacks_file.write(str(os.getpid()) + "\\n")
stacks_file.flush()
faulthandler.register(signal.SIGUSR1, file=stacks_file, all_threads=True)
del faulthandler, os, signal, stacks_file
""" % (stacks_file,)) is None

    def get_stacks(self):
        """Get what each of the kernel's threads is doing."""
        if self.stacks_file is None:
            return "(unknown)"
        with univ_open(self.stacks_file) as opened:
            pid = int(opened.readline())
        os.kill(pid, signal.SIGUSR1)
        time.sleep(1)
        with univ_open(self.stacks_file) as opened:
            return opened.read()

    def request(self, command, **arguments):
        """Send a request to the debugger and get the body of the reply to it."""
        self.num_requests += 1
        request = self.client.session.msg("debug_request", {
            "type": "request",
            "seq": self.num_requests,
            "command": command,
            "arguments": arguments,
        })
        self.client.control_channel.send(request)
        while True:
            try:
                reply = self.client.get_control_msg(timeout=120)
            except queue.Empty:
                raise AssertionError("no reply to %r with %r from the kernel, whose threads are at:\n%s" % (command, arguments, self.get_stacks()))
            if reply["parent_header"].get("msg_id") == request["header"]["msg_id"]:
                # (not every successful reply says that it is)
                assert reply["content"] and reply["content"].get("success", True), (command, arguments, reply["content"])
                return reply["content"].get("body")

    def turn_on(self):
        """Turn the debugger on."""
        self.request("initialize", clientID="jupyterlab", adapterID="", pathFormat="path", linesStartAt1=True, columnsStartAt1=True)
        self.request("attach")

    def set_breakpoints(self, path, lines):
        """Set all of the breakpoints in the given file."""
        breakpoints = self.request("setBreakpoints", source={"path": path}, breakpoints=[{"line": line} for line in lines], sourceModified=False)
        assert all(breakpoint_["verified"] for breakpoint_ in breakpoints["breakpoints"]), breakpoints
        self.request("configurationDone")

    def run_cell(self, code, breakpoints=()):
        """Run the given cell with breakpoints on the given lines. Returns the same thing as wait."""
        if breakpoints:
            path = self.request("dumpCell", code=code)["sourcePath"]
            self.cells[os.path.basename(path)] = code
            self.set_breakpoints(path, breakpoints)
        self.output = ""
        self.cell_id = self.client.execute(code)
        return self.wait()

    def resume(self, command):
        """Run the given command (e.g. "next"). Returns the same thing as wait."""
        self.request(command, threadId=self.thread)
        return self.wait()

    def wait(self):
        """Wait for the cell to stop, and return its stack as [(function, line of code), ...], or None if it finished instead."""
        while True:
            msg = self.client.get_iopub_msg(timeout=120)
            content = msg["content"]
            if msg["msg_type"] == "stream":
                self.output += content["text"]
            elif msg["msg_type"] == "error":
                raise AssertionError("\n".join(content["traceback"]))
            elif msg["msg_type"] == "status" and content["execution_state"] == "idle" and msg["parent_header"].get("msg_id") == self.cell_id:
                return None
            elif msg["msg_type"] == "debug_event" and content["event"] == "stopped":
                break
        self.thread = content["body"]["threadId"]
        frames = self.request("stackTrace", threadId=self.thread)["stackFrames"]
        self.frame = frames[0]["id"]
        self.path = frames[0]["source"]["path"]
        return [(frame["name"], self.get_line(frame["source"]["path"], frame["line"])) for frame in frames]

    def get_line(self, path, line):
        """Get the given line of the given file or cell, without its indentation."""
        source = self.cells.get(os.path.basename(path))
        if source is None:
            source = self.request("source", source={"path": path})["content"]
        return source.splitlines()[line - 1].strip()

    def get_variables(self):
        """Get the {name: value} of the local variables where the cell is stopped."""
        scope = self.request("scopes", frameId=self.frame)["scopes"][0]
        return self.without_groups(self.request("variables", variablesReference=scope["variablesReference"])["variables"])

    def without_groups(self, variables):
        """Get the {name: value} of the given variables."""
        return dict((var["name"], var["value"]) for var in variables if var["name"] not in self.variable_groups)


# -----------------------------------------------------------------------------------------------------------------------
# RUNNERS:
# -----------------------------------------------------------------------------------------------------------------------

def comp_extras(args=[], **kwargs):
    """Compiles extras.coco."""
    comp(file="extras.coco", args=args, **kwargs)


def comp_runner(args=[], **kwargs):
    """Compiles runner.coco."""
    comp(file="runner.coco", args=args, **kwargs)


def comp_agnostic(args=[], **kwargs):
    """Compiles agnostic."""
    comp(path="cocotest", folder="agnostic", args=args, **kwargs)


def comp_2(args=[], always_sys=False, **kwargs):
    """Compiles target_2."""
    # remove --mypy checking for target_2 to avoid numpy errors
    try:
        mypy_ind = args.index("--mypy")
    except ValueError:
        pass
    else:
        args = args[:mypy_ind]
    # and Pyright can't check Python 2 code
    args = [arg for arg in args if arg != "--pyright"]
    comp(path="cocotest", folder="target_2", args=["--target", "2" if not always_sys else "sys"] + args, **kwargs)


def comp_3(args=[], always_sys=False, **kwargs):
    """Compiles target_3."""
    comp(path="cocotest", folder="target_3", args=["--target", "3" if not always_sys else "sys"] + args, **kwargs)


def comp_35(args=[], always_sys=False, **kwargs):
    """Compiles target_35."""
    comp(path="cocotest", folder="target_35", args=["--target", "35" if not always_sys else "sys"] + args, **kwargs)


def comp_36(args=[], always_sys=False, **kwargs):
    """Compiles target_36."""
    comp(path="cocotest", folder="target_36", args=["--target", "36" if not always_sys else "sys"] + args, **kwargs)


def comp_38(args=[], always_sys=False, **kwargs):
    """Compiles target_38."""
    comp(path="cocotest", folder="target_38", args=["--target", "38" if not always_sys else "sys"] + args, **kwargs)


def comp_311(args=[], always_sys=False, **kwargs):
    """Compiles target_311."""
    comp(path="cocotest", folder="target_311", args=["--target", "311" if not always_sys else "sys"] + args, **kwargs)


def comp_314(args=[], always_sys=False, **kwargs):
    """Compiles target_314."""
    # remove --mypy checking when running on Python 3.14 since MyPy can't parse t-strings
    if sys.version_info < (3, 14):
        try:
            mypy_ind = args.index("--mypy")
        except ValueError:
            pass
        else:
            args = args[:mypy_ind]
    comp(path="cocotest", folder="target_314", args=["--target", "314" if not always_sys else "sys"] + args, **kwargs)


def comp_sys(args=[], **kwargs):
    """Compiles target_sys."""
    comp(path="cocotest", folder="target_sys", args=["--target", "sys"] + args, **kwargs)


def comp_non_strict(args=[], **kwargs):
    """Compiles non_strict."""
    non_strict_args = [arg for arg in args if arg != "--strict"]
    comp(path="cocotest", folder="non_strict", args=non_strict_args, **kwargs)


def run_src(**kwargs):
    """Runs runner.py."""
    call_python([os.path.join(dest, "runner.py")], assert_output=True, **kwargs)


def run_src_without_packages():
    """Runs runner.py as if none of the external packages that it can need were installed (see run_without_packages.py)."""
    call_python([os.path.join(tests_dir, "run_without_packages.py"), os.path.join(dest, "runner.py")], assert_output=True)


def run_extras(**kwargs):
    """Runs extras.py."""
    call_python([os.path.join(dest, "extras.py")], assert_output=True, check_errors=False, stderr_first=True, **kwargs)


def run(
    args=[],
    agnostic_target=None,
    use_run_arg=False,
    run_directory=False,
    convert_to_import=False,
    always_sys=False,
    manage_cache=True,
    api_extras=False,
    without_packages=False,
    **kwargs  # no comma for compat
):
    """Compiles and runs tests.

    extras' tests of Coconut's own API take most of the time it takes to run, but don't depend on how
    it was compiled, so they only run with api_extras, for the ways of running it that can affect them.

    If without_packages, what's compiled is also run without the external packages that it can need."""
    assert use_run_arg + run_directory < 2

    if manage_cache and "--no-cache" not in args:
        args = ["--no-cache"] + args

    if agnostic_target is None:
        agnostic_args = args
    else:
        agnostic_args = ["--target", str(agnostic_target)] + args

    with using_caches() if manage_cache else noop_ctx():
        with using_dest():
            with using_dest(additional_dest) if "--and" in args else noop_ctx():

                spec_kwargs = kwargs.copy()
                spec_kwargs["always_sys"] = always_sys
                if PY2:
                    comp_2(args, **spec_kwargs)
                else:
                    comp_3(args, **spec_kwargs)
                    if sys.version_info >= (3, 5):
                        comp_35(args, **spec_kwargs)
                    if sys.version_info >= (3, 6):
                        comp_36(args, **spec_kwargs)
                    if sys.version_info >= (3, 8):
                        comp_38(args, **spec_kwargs)
                    if sys.version_info >= (3, 11):
                        comp_311(args, **spec_kwargs)
                    if sys.version_info >= (3, 14):
                        comp_314(args, **spec_kwargs)

                if not run_directory:
                    comp_agnostic(agnostic_args, **kwargs)
                comp_sys(args, **kwargs)
                # do non-strict at the end so we get the non-strict header
                comp_non_strict(args, **kwargs)

                if run_directory:
                    _kwargs = kwargs.copy()
                    _kwargs["assert_output"] = True
                    _kwargs["stderr_first"] = True
                    comp_agnostic(
                        # remove --strict so that we run with the non-strict header
                        ["--run"] + [arg for arg in agnostic_args if arg != "--strict"],
                        **_kwargs
                    )
                elif use_run_arg:
                    _kwargs = kwargs.copy()
                    _kwargs["assert_output"] = True
                    comp_runner(["--run"] + agnostic_args, **_kwargs)
                else:
                    comp_runner(agnostic_args, **kwargs)
                    run_src(convert_to_import=convert_to_import)  # **kwargs are for comp, not run
                    if without_packages:
                        run_src_without_packages()

                with using_env_vars({"COCONUT_TEST_SKIP_API_EXTRAS": "TRUE"}) if not api_extras else noop_ctx():
                    if use_run_arg:
                        _kwargs = kwargs.copy()
                        _kwargs["assert_output"] = True
                        _kwargs["check_errors"] = False
                        _kwargs["stderr_first"] = True
                        comp_extras(["--run"] + agnostic_args, **_kwargs)
                    else:
                        comp_extras(agnostic_args, **kwargs)
                        run_extras(convert_to_import=convert_to_import)  # **kwargs are for comp, not run


def both_checkers_args(target_args):
    """Get the arguments to also test that Pyright gets the types of code that's compiled for MyPy right, as with --pyright and
    --mypy together, in a list to add to the arguments to test for each of the two, if target_args is one to do that for."""
    # (type parameters are invariant when compiling for MyPy below 3.12)
    return [["--use-mypy-types", "--pyright"]] if target_args == ["--target", "sys"] and sys.version_info >= (3, 12) else []


def comp_all(args=[], agnostic_target=None, **kwargs):
    """Compile Coconut tests."""
    if agnostic_target is None:
        agnostic_args = args
    else:
        agnostic_args = ["--target", str(agnostic_target)] + args

    try:
        os.mkdir(dest)
    except Exception:
        pass

    comp_agnostic(agnostic_args, **kwargs)
    comp_runner(agnostic_args, **kwargs)
    comp_extras(agnostic_args, **kwargs)

    comp_2(args, **kwargs)
    comp_3(args, **kwargs)
    comp_35(args, **kwargs)
    comp_36(args, **kwargs)
    comp_38(args, **kwargs)
    comp_311(args, **kwargs)
    comp_314(args, **kwargs)
    comp_sys(args, **kwargs)
    # do non-strict at the end so we get the non-strict header
    comp_non_strict(args, **kwargs)


newest_python = supported_py3_vers[-1]
running_newest_python = sys.version_info[:2] == newest_python


def get_cpython_refs():
    """Get the git refs to try to get the newest Python's tests from, in order.

    Coconut promises to support the newest Python's syntax (backporting it to older targets where possible),
    so these are always the tests for the newest Python, using the exact version if that's what's running."""
    refs = []
    if running_newest_python:
        major, minor, micro, releaselevel, serial = sys.version_info[:5]
        tag = "v{major}.{minor}.{micro}".format(major=major, minor=minor, micro=micro)
        if releaselevel != "final":
            tag += {"alpha": "a", "beta": "b", "candidate": "rc"}[releaselevel] + str(serial)
        refs.append(tag)
    # (fall back to main if the newest Python hasn't been branched yet)
    refs += ["{major}.{minor}".format(major=newest_python[0], minor=newest_python[1]), "main"]
    return refs


def get_cpython_tests():
    """Get the newest Python's tests from CPython, rename them to .coco, and return the ones that exist."""
    import subprocess
    for ref in get_cpython_refs():
        logger.log_cmd(["git", "clone", "--branch", ref, cpython_git])
        if subprocess.call(["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", "--branch", ref, cpython_git, cpython]) == 0:
            break
    else:
        raise AssertionError("failed to clone " + cpython_git)
    # only check out the tests we need, along with the parts of the test suite they use
    call(["git", "-C", cpython, "sparse-checkout", "set", "--no-cone"] + [
        "/Lib/test/" + path
        for path in cpython_test_support
    ] + [
        path
        for module in cpython_test_modules
        for path in ("/Lib/test/" + module + ".py", "/Lib/test/" + module + "/")
    ])

    # rename the tests to .coco so that they're compiled as Coconut
    found_modules = []
    for module in cpython_test_modules:
        module_path = os.path.join(cpython_test_dir, module)
        if os.path.isdir(module_path):
            py_paths = [os.path.join(module_path, name) for name in os.listdir(module_path) if name.endswith(".py")]
        elif os.path.isfile(module_path + ".py"):
            py_paths = [module_path + ".py"]
        else:
            continue
        for py_path in py_paths:
            os.rename(py_path, py_path[:-len(".py")] + ".coco")
        found_modules.append(module)
    assert len(found_modules) >= len(cpython_test_modules) // 2, "only found CPython tests " + repr(found_modules)
    return found_modules


def comp_cpython_tests():
    """Compile the newest Python's tests (from get_cpython_tests) for the newest Python."""
    # (TCO and line number comments change tracebacks, and --no-wrap leaves annotations
    #  unstringified, as they are in Python, all of which some of the tests check)
    #  (and the warnings show lines of the tests that mention errors, so just check the return code)
    call_coconut([cpython_test_dir, "--target", "sys", "--force", "--no-tco", "--no-line-numbers", "--no-wrap"], check_errors=False)


def backport_cpython_tests():
    """Compile the newest Python's tests (from get_cpython_tests) for the current (older) Python, and check
    that the only errors are for syntax that requires a newer target and that what compiles is valid Python."""
    cmd = get_coconut_cmd([cpython_test_dir, "--target", "sys", "--force"])
    logger.log_cmd(cmd)
    stdout, stderr, retcode = call_output(cmd, color=False)
    out = stdout + stderr
    print(out)
    errors = re.findall(r"^\s*(Coconut\w*(?:Error|Exception)): (.*)$", out, re.MULTILINE)
    # (since Coconut checks what it compiles with Python's compiler, it also reports the bugs
    #  in older versions of CPython's compiler that make some of the tests fail to compile)
    unexpected_errors = [
        (err, msg) for err, msg in errors
        if err != "CoconutTargetError" and not (
            err == "CoconutSyntaxError" and any(
                sys.version_info < fixed_in and err_has in msg
                for bug_name, fixed_in, err_has in cpython_compiler_bugs
            )
        )
    ]
    assert not unexpected_errors, "compiling the newest Python's tests failed with " + repr(unexpected_errors)
    assert retcode == (1 if errors else 0), "Return code not as expected ({retcode}) with errors {errors!r}".format(retcode=retcode, errors=errors)

    import py_compile
    num_compiled = 0
    for dirpath, dirnames, filenames in os.walk(cpython_test_dir):
        for name in filenames:
            compiled_path = os.path.join(dirpath, name[:-len(".coco")] + ".py")
            if name.endswith(".coco") and os.path.exists(compiled_path):
                try:
                    py_compile.compile(compiled_path, doraise=True)
                except py_compile.PyCompileError as err:
                    # some of the newest Python's tests are regression tests for bugs in older
                    #  versions of CPython's compiler, which still fail to compile them
                    if err.exc_type_name != "SystemError" and not any(
                        os.path.basename(compiled_path) == bug_name and sys.version_info < fixed_in and err_has in err.msg
                        for bug_name, fixed_in, err_has in cpython_compiler_bugs
                    ):
                        raise
                num_compiled += 1
    assert num_compiled >= len(cpython_test_modules) // 2, "only {n} of the newest Python's tests could be backported".format(n=num_compiled)


def run_cpython_tests(modules):
    """Run the given CPython tests (as compiled by comp_cpython_tests)."""
    call_python(
        ["-c", cpython_test_runner, ",".join(cpython_tests_not_run)] + ["test." + module for module in modules],
        cwd=os.path.join(cpython, "Lib"),
        check_errors=False,
        assert_output="OK",
    )


# runs pytest in another process, but if that takes over 40 minutes, shows where it is and stops it, along with the processes that the
#  tests started, which would otherwise keep the pipes for its output open, so that whatever is reading those would wait for them forever
#  (this doesn't use a thread for that since coconut-prelude's tests count how many there are)
run_external_tests_code = """
import os, signal, subprocess, sys, time
pytest_code = "import sys; sys.path.pop(0); import faulthandler, pytest; faulthandler.enable(); faulthandler.dump_traceback_later(40 * 60); sys.exit(pytest.main(sys.argv[1:]))"
proc = subprocess.Popen([sys.executable, "-c", pytest_code] + sys.argv[1:], preexec_fn=getattr(os, "setsid", None))
end_time = time.time() + 41 * 60
while proc.poll() is None and time.time() < end_time:
    time.sleep(0.5)
if proc.poll() is None:
    if hasattr(os, "killpg"):
        os.killpg(proc.pid, signal.SIGKILL)
    else:
        subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)])
    sys.exit("the tests took over 40 minutes")
sys.exit(proc.returncode)
"""


def run_external_tests(path, **kwargs):
    """Runs the pytest tests of another project, showing where they are and failing if they take over 40 minutes (since they'd
    otherwise only stop when CI does, hours later, if they got stuck).

    Whether they pass is up to pytest's exit code, not to what they print, since they can print errors on purpose. What pytest
    prints only has to show that some of them ran, whether or not others were skipped (as ones that need a newer Python are).

    xonsh's pytest plugin is only installed for our own tests, and it changes how all signals are handled, which other projects
    don't expect (coconut-prelude can only tell that threads are deadlocked if nothing handles signals)."""
    call([
        sys.executable,
        "-c",
        run_external_tests_code,
        "--strict-markers",
        "-s",
        "-p",
        "no:xonsh",
        # (which would cancel faulthandler's timer as soon as any test fails)
        "-p",
        "no:faulthandler",
        path,
    ], assert_output=(" passed in ", " passed, "), assert_output_only_at_end=False, check_errors=False, **kwargs)


def comp_pyprover(args=[], **kwargs):
    """Compiles evhub/pyprover (whose Coconut files are compiled in place, for Python 3.10+)."""
    call(["git", "clone", pyprover_git])
    call_coconut([os.path.join(pyprover, "pyprover"), "--force", "--target", "3.10", "--no-tco"] + args, **kwargs)


def run_pyprover(**kwargs):
    """Runs pyprover's tests."""
    call(["pip", "install", "-e", pyprover])
    run_external_tests(os.path.join(pyprover, "pyprover", "tests.py"), **kwargs)


def comp_prelude(args=[], **kwargs):
    """Compiles evhub/coconut-prelude."""
    call(["git", "clone", prelude_git])
    # disabled --mypy: was causing test_prelude to take ~5 hours due to
    # extremely slow mypy type-checking on the coconut-prelude package
    # if MYPY and not WINDOWS:
    #     args.extend(["--target", "3.5", "--mypy"])
    #     kwargs["check_errors"] = False
    # (its other options, such as its target, are in its pyproject.toml)
    call_coconut([os.path.join(prelude, "prelude-source"), os.path.join(prelude, "prelude"), "--force"] + args, **kwargs)


def run_prelude(**kwargs):
    """Runs coconut-prelude's tests (from its own directory, since some of them run code that imports it)."""
    run_external_tests(os.path.join("prelude", "tests"), cwd=prelude, **kwargs)


def comp_bbopt(args=[], **kwargs):
    """Compiles evhub/bbopt."""
    call(["git", "clone", bbopt_git])
    call_coconut([os.path.join(bbopt, "setup.coco"), "--force"] + args, **kwargs)
    call_coconut([os.path.join(bbopt, "bbopt-source"), os.path.join(bbopt, "bbopt"), "--force"] + args, **kwargs)


def install_bbopt():
    """Runs bbopt."""
    call(["pip", "install", "-Ue", bbopt])


def run_runnable(args=[]):
    """Call coconut-run on runnable_coco."""
    paths_being_used = [importable_compiled_loc]
    if "--no-write" not in args and "-n" not in args:
        paths_being_used.append(runnable_compiled_loc)
    with using_paths(*paths_being_used):
        call(["coconut-run"] + args + [runnable_coco, "--arg"], assert_output=True)


def comp_runnable(args=[]):
    """Just compile runnable."""
    if "--target" not in args:
        args += ["--target", "sys"]
    call_coconut([runnable_coco, "--and", importable_coco] + args)
    call_coconut([runnable_coco, "--and", importable_coco] + args, assert_output="Left unchanged", assert_output_only_at_end=False)


# -----------------------------------------------------------------------------------------------------------------------
# TESTS:
# -----------------------------------------------------------------------------------------------------------------------

@add_test_func_names
class TestShell(unittest.TestCase):

    def test_different_drives(self):
        test_dir = os.path.realpath(tempfile.mkdtemp())
        try:
            src_dir, dest_dir = os.path.join(test_dir, "src"), os.path.join(test_dir, "dest")
            os.mkdir(src_dir)
            source = os.path.join(src_dir, "some_file.coco")
            with open(source, "w") as opened:
                opened.write("def f(x) = x\n")
            # (in another process, since showpath always gives absolute paths when logger.verbose is set, as it is here)
            call_python(["-c", """import os, sys
from coconut.api import cmd
from coconut.command.util import showpath
from coconut.tracebacks import get_coconut_source_path
source, dest_dir = sys.argv[1:]
assert showpath("some_file.coco") == "some_file.coco"

# as on Windows, where there's no relative path from one drive to another, with dest_dir as a drive
original_relpath = os.path.relpath
def relpath(path, start=os.curdir):
    if os.path.abspath(path).startswith(dest_dir) != os.path.abspath(start).startswith(dest_dir):
        raise ValueError("path is on mount 'C:', start on mount 'D:'")
    return original_relpath(path, start)
os.path.relpath = relpath
compiled = os.path.join(dest_dir, "some_file.py")
assert showpath(compiled) == compiled

# what's compiled to a different drive still says where it was compiled from
cmd([source, dest_dir, "--target", "sys"])
with open(compiled) as opened:
    contents = opened.read()
assert "# This file was compiled from " + source.replace(os.sep, "/") + " by" in contents, contents[:500]
assert get_coconut_source_path(compiled) == source, get_coconut_source_path(compiled)
print("<success>")
""", source, dest_dir], assert_output=True)
        finally:
            shutil.rmtree(test_dir)

    def test_installing_stubs_at_once(self):
        # (on macOS, the directory for temporary files is behind a link)
        test_dir = os.path.realpath(tempfile.mkdtemp())
        try:
            install_code = """import os, sys, time
import coconut.command.util as util
kind, checked, go_path, util.base_stub_dir = sys.argv[1:]
if "copy" in kind:
    # as on Windows when making links isn't allowed
    def symlink(*args, **kwargs):
        raise OSError("symbolic link privilege not held")
    os.symlink = symlink
if "windows" in kind:
    util.WINDOWS = True
print("ready")
sys.stdout.flush()
while not os.path.exists(go_path):
    time.sleep(0.01)
for i in range(20):
    util.update_pyright_config("3." + str(8 + i % 5))
    stubs_dir = util.set_mypy_path()
    # what one process is using is never gone because of another one (where links can be replaced, and they all do the same thing)
    if checked:
        for name in ("__coconut__/__init__.pyi", "_coconut/__init__.pyi", "coconut/api.pyi"):
            assert os.path.getsize(os.path.join(stubs_dir, name)), name
"""
            # (a small copy of what's installed, so that a mistake in installing it can't change the code that's being tested)
            src_dir = os.path.join(test_dir, "src")
            for stub_name in ("__coconut__", "_coconut"):
                shutil.copytree(os.path.join(base_stub_dir, stub_name), os.path.join(src_dir, stub_name))
            for path in (("api.pyi",), ("command", "command.pyi"), ("tests", "main_test.py"), ("tests", "src", "main.coco"), ("__pycache__", "api.pyc")):
                path = os.path.join(src_dir, "coconut", *path)
                if not os.path.exists(os.path.dirname(path)):
                    os.makedirs(os.path.dirname(path))
                with open(path, "w") as opened:
                    opened.write("source")

            def get_src_contents():
                contents = {}
                for dirpath, _, filenames in os.walk(src_dir):
                    for name in filenames:
                        with open(os.path.join(dirpath, name), "rb") as opened:
                            contents[os.path.join(dirpath, name)] = opened.read()
                return contents

            src_contents = get_src_contents()
            if not WINDOWS:
                # (as when another process makes it a link right after this one looked at whether it was)
                from coconut.command.util import copy_stubs
                linked_dir = os.path.join(test_dir, "linked")
                os.symlink(os.path.join(src_dir, "coconut"), linked_dir)
                old_islink = os.path.islink
                os.path.islink = lambda path: False
                try:
                    copy_stubs(os.path.join(src_dir, "coconut"), linked_dir, os.path.join(test_dir, "temp"))
                finally:
                    os.path.islink = old_islink
                assert get_src_contents() == src_contents
            for i, kinds in enumerate((("link",), ("copy",), ("link", "mixed copy"), ("windows",), ("windows copy",))):
                coconut_home = os.path.join(test_dir, str(i))
                stubs_dir = os.path.join(coconut_home, ".coconut_stubs")
                go_path = os.path.join(coconut_home, "go")
                if kinds == ("link",):
                    os.mkdir(coconut_home)
                else:
                    # (there's an old copy there already, which should get replaced or updated)
                    os.makedirs(os.path.join(stubs_dir, "_coconut", "old_dir"))
                    for path in (("_coconut", "__init__.pyi"), ("_coconut", "old_dir", "old.pyi")):
                        with open(os.path.join(stubs_dir, *path), "w") as opened:
                            opened.write("old")
                env = os.environ.copy()
                env["COCONUT_HOME"] = coconut_home
                procs = [
                    subprocess.Popen([sys.executable, "-c", install_code, kind, "yes" if kinds in (("link",), ("copy",)) else "", go_path, src_dir], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    for kind in kinds * (8 // len(kinds))
                ]
                try:
                    for proc in procs:
                        assert proc.stdout.readline().startswith(b"ready"), proc.communicate()
                    with open(go_path, "w"):
                        pass
                    for proc in procs:
                        _, err = proc.communicate()
                        assert proc.returncode == 0, err.decode("utf-8")
                finally:
                    for proc in procs:
                        if proc.poll() is None:
                            proc.kill()
                            proc.communicate()
                # what's installed never gets changed, even when it's a link to it that gets replaced or removed
                assert get_src_contents() == src_contents, kinds
                # everything's there, and nothing else is
                assert sorted(os.listdir(coconut_home)) == [".coconut_pyrightconfig.json", ".coconut_stubs", "go"], os.listdir(coconut_home)
                assert sorted(os.listdir(stubs_dir)) == ["__coconut__", "_coconut", "coconut"], os.listdir(stubs_dir)
                assert not os.path.exists(os.path.join(stubs_dir, "_coconut", "old_dir")), kinds
                with open(os.path.join(stubs_dir, "_coconut", "__init__.pyi"), "rb") as stub_file:
                    assert stub_file.read() != b"old", kinds
                with open(os.path.join(coconut_home, ".coconut_pyrightconfig.json")) as config_file:
                    assert json.load(config_file)["extraPaths"] == [stubs_dir]
        finally:
            shutil.rmtree(test_dir)

    def test_writing_files(self):
        test_dir = tempfile.mkdtemp()
        try:
            src_dir, dest_dir = os.path.join(test_dir, "src"), os.path.join(test_dir, "dest")
            os.mkdir(src_dir)
            for name in ("__init__", "a", "b"):
                with open(os.path.join(src_dir, name + ".coco"), "w") as opened:
                    opened.write("x = 1\n")
            header = os.path.join(dest_dir, "__coconut__.py")
            compiled = os.path.join(dest_dir, "a.py")

            def compile_src(*args):
                call(["coconut", src_dir, dest_dir] + list(args), assert_output=False)
                leftovers = [name for name in os.listdir(dest_dir) if not name.endswith(".py") and name != "__pycache__"]
                assert not leftovers, leftovers
                with open(header, "rb") as opened:
                    return opened.read()

            old_contents = compile_src("--target", "3.8")
            os.utime(header, (0, 0))
            os.chmod(compiled, 0o600)
            mode = os.stat(compiled).st_mode
            # a header that's still the same isn't written again, since something could be importing it
            assert compile_src("--target", "3.8", "--force") == old_contents
            assert os.stat(header).st_mtime == 0
            # files keep their permissions
            assert os.stat(compiled).st_mode == mode
            # one that isn't the same is
            assert compile_src("--target", "3.9") != old_contents
            assert os.stat(header).st_mtime > 0
            # links still link to what they did
            if not WINDOWS:
                linked = os.path.join(test_dir, "linked.py")
                shutil.move(compiled, linked)
                with open(linked) as opened:
                    old_compiled = opened.read()
                os.symlink(linked, compiled)
                compile_src("--target", "3.8")
                assert os.path.islink(compiled)
                with open(linked) as opened:
                    assert opened.read() != old_compiled
        finally:
            shutil.rmtree(test_dir)

    if hasattr(os, "replace"):
        def test_writing_open_files(self):
            # on Windows, a file can't be replaced while something else has it open, which is usually only for a moment, so we wait
            #  for that rather than writing to the file itself, since something else would then see only a part of it
            from coconut import util
            old_windows, old_replace = util.WINDOWS, os.replace
            tries = []

            def replace(old, new):
                tries.append(new)
                if len(tries) < 3:
                    raise PermissionError(errno.EACCES, "in use")
                old_replace(old, new)

            with using_temp_files({"a.txt": "old"}) as temp_dir:
                path = os.path.join(temp_dir, "a.txt")
                if not WINDOWS:
                    old_file = os.stat(path).st_ino
                util.WINDOWS, os.replace = True, replace
                try:
                    util.write_atomically(path, "new")
                finally:
                    util.WINDOWS, os.replace = old_windows, old_replace
                assert len(tries) == 3 and os.listdir(temp_dir) == ["a.txt"], tries
                with univ_open(path, "r") as opened:
                    assert opened.read() == "new"
                if not WINDOWS:
                    # (it was replaced, not written to)
                    assert os.stat(path).st_ino != old_file

    def test_package_header(self):
        package_dir = tempfile.mkdtemp()
        try:
            def write_files(source_dir, files):
                for path, code in files.items():
                    path = os.path.join(package_dir, source_dir, *path.split("/"))
                    if not os.path.isdir(os.path.dirname(path)):
                        os.makedirs(os.path.dirname(path))
                    with open(path, "w") as opened:
                        opened.write(code + "\n" if code else "")

            def headers_in(dest_dir):
                return sorted(
                    os.path.relpath(dirpath, os.path.join(package_dir, dest_dir)).replace(os.sep, "/")
                    for dirpath, _, filenames in os.walk(os.path.join(package_dir, dest_dir)) if "__coconut__.py" in filenames
                )

            # everything in a package uses the header in its base directory, even if some directories in between have no __init__
            write_files("pkg_src", {
                "__init__.coco": "",
                "a.coco": "data A(x)",
                "ns/b.coco": "xs = [1, 2] |> map$(.+1) |> list",
                "ns/d.coco": "",
                "ns/empty/deep/__init__.coco": "ys = [1, 2] |> map$(.+1) |> list",
                "ns/empty/deep/c.coco": "from pkg.a import A\nA(y) = A(3)",
            })
            pkg_src, pkg = os.path.join(package_dir, "pkg_src"), os.path.join(package_dir, "pkg")
            stdout, stderr, retcode = call_output(["coconut", pkg_src, pkg, "--strict"], color=False)
            output = "".join(stdout + stderr)
            # (which --strict warns about once for each of those directories that has any code in it)
            assert retcode == 0 and output.count("missing __init__") == 1, output
            assert headers_in("pkg") == ["."], headers_in("pkg")
            if not PY2:  # (Python 2 has no namespace packages)
                call_python(
                    ["-c", "import sys; from pkg.ns.b import xs; from pkg.ns.empty.deep import ys, c; assert xs == ys == [2, 3] and c.y == 3; print('<success>')"],
                    assert_output=True,
                    cwd=package_dir,
                )
            call_python([os.path.join(pkg, "ns", "b.py")])

            # but separate packages in the same directory have their own
            write_files("two_src", {"one/__init__.coco": "", "one/ns/two/__init__.coco": "", "three/__init__.coco": ""})
            call(["coconut", os.path.join(package_dir, "two_src"), os.path.join(package_dir, "two")])
            assert headers_in("two") == ["one", "three"], headers_in("two")

            # and so does anything that's compiled without what's around it
            call(["coconut", os.path.join(pkg_src, "ns"), os.path.join(package_dir, "ns")])
            assert headers_in("ns") == [".", "empty/deep"], headers_in("ns")

            # a package's modules can have the same names as ones in the standard library that the header imports
            stdlib_names = ("types", "typing", "copy", "collections", "contextlib", "functools", "operator", "threading", "warnings", "weakref")
            names_src = {name + ".coco": "name = '" + name + "' |> str" for name in stdlib_names}
            names_src["__init__.coco"] = "\n".join("from ." + name + " import name as " + name + "_name" for name in stdlib_names)
            names_src["__main__.coco"] = "from .types import name\nprint('<success>' if name == 'types' else '')"
            write_files("names_src", names_src)
            call(["coconut", os.path.join(package_dir, "names_src"), os.path.join(package_dir, "names")])
            check_names = "; ".join("assert names." + name + "_name == '" + name + "'" for name in stdlib_names)
            check_path = "import sys; path = list(sys.path); import names; assert sys.path == path, sys.path; "
            call_python(["-c", check_path + check_names + "; print('<success>')"], assert_output=True, cwd=package_dir)
            call_python(["-m", "names"], assert_output=True, cwd=package_dir)

            # if the header that compiled code needs is missing, the error says how to make it
            for ext in (".py", ".pyc"):  # (Python 2 puts the .pyc next to the .py, and can import it without it)
                header_path = os.path.join(package_dir, "names", "__coconut__" + ext)
                if os.path.exists(header_path):
                    os.remove(header_path)
            stdout, stderr, retcode = call_output([sys.executable, "-c", "import names"], cwd=package_dir, color=False)
            assert retcode and "to make the __coconut__.py that it needs" in "".join(stdout + stderr), (stdout, stderr)

            # an __init__.py that isn't compiled from anything, as in a package that's only partly in Coconut, isn't missing
            write_files("mixed", {"a.coco": "x = 1"})
            with open(os.path.join(package_dir, "mixed", "__init__.py"), "w"):
                pass
            #  (and neither is one in a folder of tests for pytest)
            write_files("tests", {"test_a.coco": "x = 1", "b_test.coco": "x = 1"})
            for directory in ("mixed", "tests"):
                stdout, stderr, retcode = call_output(["coconut", os.path.join(package_dir, directory), "--strict"], color=False)
                assert retcode == 0 and "missing __init__" not in "".join(stdout + stderr), (stdout, stderr)
        finally:
            shutil.rmtree(package_dir)

    def test_skip_virtualenv(self):
        # what's installed in a virtual environment in a project's folder, such as Coconut itself, isn't part of the project
        unformatted = "x  =  1\n"
        installed = "my_env/lib/site-packages/installed/__init__.coco"
        with using_temp_files({
            "mod.coco": unformatted,
            "my_env/pyvenv.cfg": "",
            installed: unformatted,
        }) as proj_dir:
            def read(path):
                with univ_open(os.path.join(proj_dir, *path.split("/")), "r") as opened:
                    return opened.read()

            call(["coconut", "."], cwd=proj_dir)
            assert os.path.exists(os.path.join(proj_dir, "mod.py"))
            assert not os.path.exists(os.path.join(proj_dir, *installed.replace(".coco", ".py").split("/")))
            call(["coconut", ".", "--format"], cwd=proj_dir)
            assert read("mod.coco") == "x = 1\n" and read(installed) == unformatted
            # (unless it's what's passed)
            call(["coconut", os.path.join(*installed.split("/")[:-1])], cwd=proj_dir)
            assert os.path.exists(os.path.join(proj_dir, *installed.replace(".coco", ".py").split("/")))

    def test_version(self):
        call(["coconut", "--version"])

    def test_code(self):
        call(["coconut", "-s", "-c", coconut_snip], assert_output=True)
        # (as in Python, code that isn't from a file doesn't have a __file__, and having one that's None would make inspect raise errors)
        call(
            ["coconut", "-c", "import inspect\n('__file__' in globals(), inspect.getmodule(compile('1', 'x', 'exec'))) |> print"],
            assert_output="(False, None)",
        )
        # (what's used without being defined is reported, since, unlike in the interpreter, nothing after the code can define it)
        undefined_code = "def f(x) = x + undefined_name\nprint(reload is not None)"
        for args, stdin in ((["-c", undefined_code], None), ([], undefined_code.encode("utf-8"))):
            stdout, stderr, _ = call_output(["coconut"] + args, stdin=stdin)
            assert "found undefined name 'undefined_name'" in "".join(stderr), stderr
            assert "'reload'" not in "".join(stderr), stderr
            assert "True" in "".join(stdout), stdout

    def test_code_path_order(self):
        # as in Python, the current directory comes first when running code that isn't in a file, but not when running a script
        try_import = "import colorsys; print('<success>' if colorsys.x else '')"
        with using_temp_files({
            # (like the coconut command, unlike python -m coconut, this doesn't put the current directory on sys.path)
            "bin/coconut_script.py": "from coconut.main import main\nmain()\n",
            "colorsys.py": "x = True\n",
            "scripts/script.coco": "import colorsys; print('<success>' if colorsys.rgb_to_hsv else '')\n",
        }) as temp_dir:
            script = [sys.executable, os.path.join("bin", "coconut_script.py")]
            call(script + ["-c", try_import], cwd=temp_dir, assert_output=True)
            call(script + ["-i"], stdin=(try_import + "\n").encode("utf-8"), cwd=temp_dir, assert_output=True, assert_output_only_at_end=False)
            call(script + ["--quiet"], stdin=(try_import + "\n").encode("utf-8"), cwd=temp_dir, assert_output=True)
            call(script + ["--run", os.path.join("scripts", "script.coco")], cwd=temp_dir, assert_output=True)

    def test_traceback_lines(self):
        # tracebacks from code that's run without being written to a file should still show its lines (#314)
        traceback_snip = "def f(x) =\n    1 / x\nf(0)"
        #  along with the Coconut source that each line came from
        # (an error in -c code should also make the exit code 1, as with python -c)
        #  (or just that, if it's the same)
        for expected in ('File "<coconut -c>"', "return 1 / x", 'compiled from "<coconut -c>", line 2:', "      1 / x", 'File "<coconut -c>", line 3, in <module>\n    f(0)\n'):
            call(
                ["coconut", "-c", traceback_snip],
                check_errors=False,
                expect_retcode=1,
                assert_output=expected,
                assert_output_only_at_end=False,
            )
        # what raises a MatchError only shows the pattern, not the code generated to raise it, or any of the header
        match_snip = "x = 1\ncase def f:\n    case(1) = 2\nf(3)"
        stdout, stderr, retcode = call_output(["coconut", "-c", match_snip])
        match_traceback = "".join(stdout + stderr).replace("\r\n", "\n")
        assert retcode == 1, match_traceback
        assert 'File "<coconut -c>", line 2, in f\n    case def f:\nMatchError: ' in match_traceback, match_traceback
        for not_shown in ("_coconut_FunctionMatchError", "compiled from", "<string>"):
            assert not_shown not in match_traceback, match_traceback
        # (it does say which part of the pattern didn't match, except on Python 2, which doesn't have what that needs)
        if not PY2:
            assert match_traceback.endswith(" in (3,)\n  the argument is 3, but the pattern needs 1\n"), match_traceback
        # (as should warnings issued by compiled code, though only on Python 3.8+, since below that the warnings module
        #  says code run without a __file__ came from sys.argv[0] rather than from the filename it was compiled with)
        if sys.version_info >= (3, 8):
            warning_snip = "import warnings\ndef f(x) =\n    warnings.warn('careful')\n    x\nf(1)"
            for expected in ("UserWarning: careful", 'compiled from "<coconut -c>", line 3:', "      warnings.warn('careful')"):
                call(
                    ["coconut", "-c", warning_snip],
                    check_errors=False,
                    assert_output=expected,
                    assert_output_only_at_end=False,
                )
        # flags that are for compiling files say what to do instead when there's only -c code
        for flags, expected in (
            (["--no-write"], "cannot use -c/--code with --no-write unless a source file/folder is also given"),
            (["--no-write"], "to check the code without running it, put it in a file and use 'coconut <file> --no-write'"),
            (["--run", "--force"], "cannot use -c/--code with --run or --force unless a source file/folder is also given"),
        ):
            call(
                ["coconut", "-c", "print('ran')"] + flags,
                check_errors=False,
                expect_retcode=1,
                assert_output=expected,
                assert_output_only_at_end=False,
            )
        temp_dir = tempfile.mkdtemp()
        try:
            temp_file = os.path.join(temp_dir, "traceback_test.coco")
            with univ_open(temp_file, "w") as opened:
                opened.write(traceback_snip + "\n")
            for expected in ("traceback_test.coco>\", line ", "return 1 / x", 'traceback_test.coco", line 2:', "      1 / x"):
                call(
                    ["coconut", temp_file, "--no-write", "--run"],
                    check_errors=False,
                    expect_retcode=1,
                    assert_output=expected,
                    assert_output_only_at_end=False,
                )
            assert "traceback_test.py" not in os.listdir(temp_dir)
            # tracebacks from compiled files show the Coconut source too, even when compiled into another directory,
            #  in any program that imports coconut.api
            #  (which can have a '.' in its name, as long as it exists or ends in a slash)
            dest_dir = os.path.join(temp_dir, "dest-1.0")
            call_coconut([temp_file, dest_dir + "/", "--force"])
            call_coconut([temp_file, dest_dir, "--force"])
            dest_file = os.path.join(dest_dir, "traceback_test.py")
            with univ_open(dest_file, "r") as opened:
                assert "compiled from ../traceback_test.coco by" in opened.read(1024)
            run_dest_file = "import coconut.api, runpy; runpy.run_path(" + repr(dest_file) + ", run_name='__main__')"
            for expected in ("traceback_test.py\", line ", "return 1 / x", 'compiled from "' + temp_file + '", line 2:', "      1 / x", 'compiled from "' + temp_file + '", line 3:', "      f(0)"):
                call_python(
                    ["-c", run_dest_file],
                    check_errors=False,
                    expect_retcode=1,
                    assert_output=expected,
                    assert_output_only_at_end=False,
                )
            # (including the line of a multi-line expression that an error came from, on Pythons that keep track of it)
            if CPYTHON and sys.version_info >= (3, 8):
                expr_file = os.path.join(temp_dir, "expr_test.coco")
                with univ_open(expr_file, "w") as opened:
                    opened.write("results = (\n    ['1', 'x']\n    |> map$(int)\n    |> list\n)\n")
                call_coconut([expr_file, dest_dir, "--force"])
                run_expr_file = "import coconut.api, runpy; runpy.run_path(" + repr(os.path.join(dest_dir, "expr_test.py")) + ", run_name='__main__')"
                for expected in ("(list)(\n", 'compiled from "' + expr_file + '", line 4:', "      |> list"):
                    call_python(
                        ["-c", run_expr_file],
                        check_errors=False,
                        expect_retcode=1,
                        assert_output=expected,
                        assert_output_only_at_end=False,
                    )
                # (and the first line of a statement with a multi-line string in it, which only has its line number after that)
                string_file = os.path.join(temp_dir, "string_test.coco")
                with univ_open(string_file, "w") as opened:
                    opened.write("def f(x):\n    raise ValueError(\"\"\"a\nb\"\"\" + x)\n\nf('c')\n")
                call_coconut([string_file, dest_dir, "--force"])
                call_python(
                    ["-c", "import coconut.api, runpy; runpy.run_path(" + repr(os.path.join(dest_dir, "string_test.py")) + ", run_name='__main__')"],
                    check_errors=False,
                    expect_retcode=1,
                    assert_output='compiled from "' + string_file + '", line 2:',
                    assert_output_only_at_end=False,
                )
            # (without any functions in the header, the code that raises a MatchError, or the names that statement lambdas are compiled to,
            #  but with a note where functions that made tail calls are missing, and without the comments giving the line of the Coconut
            #  source, unless they have a different line than the source does now)
            hidden_file = os.path.join(temp_dir, "hidden_test.coco")
            with univ_open(hidden_file, "w") as opened:
                opened.write(traceback_hidden_snip)
            for args in ([], ["--minify"], ["--keep-lines"], ["--keep-lines", "changed"]):
                if "changed" in args:
                    with univ_open(hidden_file, "w") as opened:
                        opened.write(traceback_hidden_snip.replace("def two(x)", "def two(y)"))
                else:
                    call_coconut([hidden_file, dest_dir, "--force"] + args)
                stdout, stderr, retcode = call_output(
                    [sys.executable, "-c", "import coconut.api, runpy; runpy.run_path(" + repr(os.path.join(dest_dir, "hidden_test.py")) + ", run_name='__main__')"],
                    color=False,
                )
                hidden_traceback = "".join(stdout + stderr).replace("\r\n", "\n")
                assert retcode == 1, hidden_traceback
                for not_shown in ("in __call__", "in tail_call_optimized_func", "in __iter__", "_coconut_lambda_"):
                    assert not_shown not in hidden_traceback, hidden_traceback
                assert "TypeError: <lambda>() " in hidden_traceback, hidden_traceback
                assert hidden_traceback.count("  [Functions that had already made a tail call aren't shown here; compile with --no-tco to show them]\n") == 1, hidden_traceback
                if "changed" in args:
                    assert "return _coconut_tail_call_of(three)(x)  #5: def two(x) = three(x)\n" in hidden_traceback, hidden_traceback
                    hidden_traceback = hidden_traceback.replace("  #5: def two(x) = three(x)", "")
                assert not re.search(r"#\d", hidden_traceback), hidden_traceback
                if "--minify" not in args:
                    assert "raise _coconut_FunctionMatchError" not in hidden_traceback, hidden_traceback
                    assert re.search(
                        r", in <lambda>\n" + re.escape(compiled_from_prefix + hidden_file + '", line 2:\n      only_ints = def (int() as x) => x + 1\n'),
                        hidden_traceback,
                    ), hidden_traceback
            # (and the same for warnings, which the warnings module formats differently below Python 3.6)
            warning_file = os.path.join(temp_dir, "warning_test.coco")
            with univ_open(warning_file, "w") as opened:
                opened.write("import warnings\nwarnings.warn('careful') |> ident\n")
            call_coconut([warning_file, dest_dir, "--force"])
            run_warning_file = "import coconut.api, runpy; runpy.run_path(" + repr(os.path.join(dest_dir, "warning_test.py")) + ", run_name='__main__')"
            for expected in ("UserWarning: careful", "(warnings.warn('careful'))\n", 'compiled from "' + warning_file + '", line 2:', "      warnings.warn('careful') |> ident"):
                call_python(
                    ["-c", run_warning_file],
                    check_errors=False,
                    assert_output=expected,
                    assert_output_only_at_end=False,
                )
            # (including for exceptions raised in threads, which have their own excepthook on Python 3.8+)
            if sys.version_info >= (3, 8):
                run_in_thread = "import coconut.api, runpy, threading; thread = threading.Thread(target=runpy.run_path, args=(" + repr(dest_file) + ",)); thread.start(); thread.join()"
                for expected in ("Exception in thread", 'compiled from "' + temp_file + '", line 2:', "      1 / x"):
                    call_python(
                        ["-c", run_in_thread],
                        check_errors=False,
                        assert_output=expected,
                        assert_output_only_at_end=False,
                    )
        finally:
            shutil.rmtree(temp_dir)

    if coverage_ctracer_installed:
        def test_coverage_plugin(self):
            temp_dir = tempfile.mkdtemp()
            try:
                pkg_dir = os.path.join(temp_dir, "coverage_test_pkg")
                os.mkdir(pkg_dir)
                for name, code in (
                    ("__init__.coco", ""),
                    ("funcs.coco", coverage_snip),
                    ("never.coco", "def never() =\n    1\n"),
                    ("no_line_numbers.coco", "def no_line_numbers() =\n    1\n"),
                    ("parallel.coco", "def square(x) =\n    x ** 2\n\ndef squares(xs) =\n    process_map(square, xs) |> list\n"),
                    ("branches.coco", coverage_branches_snip),
                    # (what's in a virtual environment isn't part of the source)
                    ("env/pyvenv.cfg", ""),
                    ("env/installed.coco", "x = 1\n"),
                ):
                    path = os.path.join(pkg_dir, *name.split("/"))
                    if not os.path.isdir(os.path.dirname(path)):
                        os.makedirs(os.path.dirname(path))
                    with univ_open(path, "w") as opened:
                        opened.write(code)
                with univ_open(os.path.join(temp_dir, ".coveragerc"), "w") as opened:
                    opened.write("[run]\nplugins = coconut.coverage_plugin\nsource = coverage_test_pkg\nparallel = True\nconcurrency = multiprocessing\n")
                with univ_open(os.path.join(temp_dir, "run_coverage_test.py"), "w") as opened:
                    opened.write(
                        "from coverage_test_pkg.funcs import safe_div, fact\n"
                        + "from coverage_test_pkg.no_line_numbers import no_line_numbers\n"
                        + "from coverage_test_pkg.parallel import squares\n"
                        + "if __name__ == '__main__':\n"
                        + "    assert safe_div(1, 2) == 0.5\n"
                        + "    assert fact(3) == 6\n"
                        + "    assert no_line_numbers() == 1\n"
                        + "    assert squares(range(4)) == [0, 1, 4, 9]\n"
                    )
                call_coconut([pkg_dir, "--force"])
                call_coconut([os.path.join(pkg_dir, "no_line_numbers.coco"), "--force", "--no-line-numbers"])
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "run", "run_coverage_test.py"], cwd=temp_dir, color=False)
                run_output = "".join(stdout + stderr)
                assert retcode == 0, run_output
                # (files compiled with --no-line-numbers can't be measured in terms of their Coconut source, so they're measured as
                #  Python, with a warning saying why)
                assert "with --no-line-numbers" in run_output and "(coconut-no-line-numbers)" in run_output, run_output
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "combine"], cwd=temp_dir, color=False)
                assert retcode == 0, "".join(stdout + stderr)
                # (lines are reported as lines of the Coconut source, the compiled files aren't reported as never having run,
                #  Coconut source files that never ran are, lines can be excluded with comments as usual, and the lines that
                #  process_map runs in its worker processes are counted, since it lets them exit on their own once they're done)
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "report", "-m"], cwd=temp_dir, color=False)
                report = "".join(stdout + stderr)
                assert retcode == 0, report
                for expected, should_appear in (
                    ("funcs.coco ", True),
                    ("   4, 11-15", True),
                    ("   4, 11-15, ", False),
                    ("never.coco ", True),
                    ("funcs.py", False),
                    ("__coconut__.py", False),
                    ("no_line_numbers.py ", True),
                    ("no_line_numbers.coco", False),
                    ("parallel.coco ", True),
                    ("installed.coco", False),
                ):
                    assert (expected in report) is should_appear, (expected, report)
                parallel_rows = [line for line in report.splitlines() if "parallel.coco " in line]
                assert len(parallel_rows) == 1 and parallel_rows[0].split()[2] == "0", report
                # (and HTML reports highlight the Coconut source as Coconut)
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "html", "-d", "htmlcov"], cwd=temp_dir, color=False)
                assert retcode == 0, "".join(stdout + stderr)
                html_files = [name for name in os.listdir(os.path.join(temp_dir, "htmlcov")) if name.endswith("funcs_coco.html")]
                assert len(html_files) == 1, html_files
                with univ_open(os.path.join(temp_dir, "htmlcov", html_files[0]), "r") as opened:
                    html = opened.read()
                assert '<span class="key">addpattern</span>' in html, html
                # (compiled files also aren't reported when the source is given as a package, e.g. by pytest-cov's --cov with a
                #  src layout, or with source_pkgs)
                with univ_open(os.path.join(temp_dir, ".coveragerc"), "w") as opened:
                    opened.write("[run]\nplugins = coconut.coverage_plugin\nsource_pkgs = coverage_test_pkg\n")
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "run", "run_coverage_test.py"], cwd=temp_dir, color=False)
                assert retcode == 0, "".join(stdout + stderr)
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "report"], cwd=temp_dir, color=False)
                report = "".join(stdout + stderr)
                assert retcode == 0, report
                assert "never.coco " in report and "funcs.py" not in report, report
                # (branch coverage counts the branches of the Coconut source, so the only partial branch here is the if that
                #  only ever ran its body, not the code Coconut generates for pattern-matching (even for parameters that are on
                #  lines of their own), tail recursion elimination, data types, or destructuring assignments)
                with univ_open(os.path.join(temp_dir, ".coveragerc"), "w") as opened:
                    opened.write("[run]\nplugins = coconut.coverage_plugin\nsource = coverage_test_pkg\nbranch = True\n")
                with univ_open(os.path.join(temp_dir, "run_branch_coverage_test.py"), "w") as opened:
                    opened.write(
                        "from coverage_test_pkg.branches import clamp, describe, total, Point, get_x, scale, join\n"
                        + "assert clamp(20) == 10\n"
                        + "assert [describe(p) for p in ((0, 0), (1, 0), (1, 1))] == ['origin', 'x-axis', 'other']\n"
                        + "assert total(3) == 6\n"
                        + "assert Point(1, 2).y == 2\n"
                        + "assert get_x({'x': 1}) == 1\n"
                        + "assert [scale([1, 2], 3), scale([], 3)] == [[3, 6], []]\n"
                        + "assert join('a', 'b', end='!') == 'a-b!'\n"
                    )
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "run", "run_branch_coverage_test.py"], cwd=temp_dir, color=False)
                assert retcode == 0, "".join(stdout + stderr)
                stdout, stderr, retcode = call_output([sys.executable, "-m", "coverage", "report", "-m"], cwd=temp_dir, color=False)
                report = "".join(stdout + stderr)
                assert retcode == 0, report
                branch_rows = [line.split() for line in report.splitlines() if "branches.coco " in line]
                # (columns: name, statements, missed, branches, partial branches, cover, missing)
                assert len(branch_rows) == 1 and branch_rows[0][1:3] == ["26", "0"] and branch_rows[0][4] == "1" and branch_rows[0][6:] == ["3->5"], report
            finally:
                shutil.rmtree(temp_dir)

    def test_pickle_main(self):
        # (without fork, what process_map runs has to be in a file that its worker processes can run, which it says)
        expected = "process_map can't use functions defined interactively" if WINDOWS else "<success>"
        call_kwargs = dict(expect_retcode=1, check_errors=False, assert_output_only_at_end=False) if WINDOWS else {}
        call(["coconut", "-c", pickle_main_snip], assert_output=expected, **call_kwargs)
        # (as should code in a file run without writing it)
        with using_temp_files({"pickle_main_test.coco": pickle_main_snip}) as temp_dir:
            temp_file = os.path.join(temp_dir, "pickle_main_test.coco")
            call(["coconut", temp_file, "--no-write", "--run", "--quiet"], assert_output=expected, **call_kwargs)
            call(["coconut", temp_file, "--run", "--quiet"], assert_output=True)

    if PY34:
        def test_process_map_without_fork(self):
            # a worker process that isn't forked first runs the program's file again, in which process_map can't start any workers
            #  (this is what happens on Windows, where there's no fork, but this makes it happen everywhere)
            with using_temp_files({"spawns.coco": """
import multiprocessing
multiprocessing.get_all_start_methods = () => ["spawn"]
multiprocessing.set_start_method("spawn", force=True)

def square(x) = x ** 2
xs = range(4) |> process_map$(square) |> list
with process_map.multiple_sequential_calls(2):
    ys = xs |> process_map$(square, stream=True) |> list
print(__name__, xs, ys)
"""}) as temp_dir:
                call_python(["-m", "coconut", "spawns.coco", "--quiet", "--target", "sys"], cwd=temp_dir)
                process = subprocess.Popen([sys.executable, "spawns.py"], cwd=temp_dir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                # (which it would otherwise never finish by itself)
                timer = threading.Timer(120, process.kill)
                timer.start()
                try:
                    # (stopping at the first error, rather than waiting for all of the workers that would keep getting started)
                    for line in process.stdout:
                        assert b"Error" not in line, line
                        if line.startswith(b"__main__"):
                            break
                    assert line.split(None, 1)[1].strip() == b"[0, 1, 4, 9] [0, 1, 16, 81]", line
                    process.stdout.read()
                    assert process.wait() == 0
                finally:
                    timer.cancel()
                    if process.poll() is None:
                        process.kill()
                        process.wait()

    if not PY2:
        def test_target_3_snip(self):
            call(["coconut", "-t3", "-c", target_3_snip], assert_output=True)

    def test_all_strict_errors(self):
        strict_dir = tempfile.mkdtemp()
        try:
            for name in ("first", "second"):
                with open(os.path.join(strict_dir, name + ".coco"), "w") as strict_file:
                    strict_file.write("import os\nx = lambda: 1\ny = u'a'\n")
            # (the errors come from other processes with --jobs 2)
            for extra_args in ([], ["--jobs", "0"], ["--jobs", "2"]):
                stdout, stderr, retcode = call_output(["coconut", strict_dir, "--strict"] + extra_args, color=False)
                output = "".join(stdout + stderr)
                assert retcode == 1, output
                # (including from Python itself, when exiting)
                assert "Traceback" not in output, (extra_args, output)
                for message in ("found Python-style lambda", "found unused import 'os'", "found Python-2-style unicode string"):
                    assert output.count(message) == 2, (extra_args, output)
        finally:
            shutil.rmtree(strict_dir)

    if USE_COMPUTATION_GRAPH:
        def test_all_syntax_errors(self):
            with using_temp_files({
                "first.coco": "x = 1 +\ny = (1\nz = 5 5\n",
                "second.coco": "a = 1\nb = 2 *\n",
            }) as errs_dir:
                # (the errors come from other processes with --jobs 2)
                for extra_args in ([], ["--jobs", "0"], ["--jobs", "2"]):
                    stdout, stderr, retcode = call_output(["coconut", errs_dir] + extra_args, color=False)
                    output = "".join(stdout + stderr)
                    assert retcode == 1, output
                    assert "Traceback" not in output, (extra_args, output)
                    # (in the order that they're in, rather than the order that they're found in)
                    found = [output.find("(line " + str(ln) + " in 'first.coco')") for ln in (1, 2, 3)]
                    assert -1 < found[0] < found[1] < found[2], (extra_args, output)
                    assert output.count("(line ") == 4 and "(line 2 in 'second.coco')" in output, (extra_args, output)

    # (processes on Windows don't have signals to ignore, or a resource tracker)
    if PY38 and not WINDOWS:
        def test_kill_children(self):
            # (multiprocessing's resource tracker ignores SIGTERM, so waiting for it to exit would take a while)
            code = """
import os, subprocess, sys
from multiprocessing import resource_tracker
from coconut.command.util import kill_children
resource_tracker.ensure_running()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
kill_children()
assert child.poll() is not None
os.kill(resource_tracker._resource_tracker._pid, 0)
print("<success>")
"""
            stdout, stderr, retcode = call_output([sys.executable, "-c", code])
            assert retcode == 0 and "<success>" in "".join(stdout), stdout + stderr

    if PY37 and not PY312 and CPYTHON and not WINDOWS:
        def test_jobs_when_imports_block_threads(self):
            # on Python 2 and PyPy below 3.10, even looking up a module that's already been imported waits for any import that's in
            #  progress in another thread, which is what this makes happen on CPython 3 too
            with using_temp_files({
                "blocking_pkg/__init__.coco": "x = 1 |> (.+1)\n",
                "blocking_pkg/mod.coco": "x = 2 |> (.+1)\n",
                "calls_cmd.py": "import coconut.api\ncoconut.api.cmd('blocking_pkg --force')\n",
                "blocking_imports.py": """
import _imp
import builtins
import sys
import coconut.api
import coconut.command.util
old_import = builtins.__import__
def blocking_import(*args, **kwargs):
    _imp.acquire_lock()
    _imp.release_lock()
    return old_import(*args, **kwargs)
builtins.__import__ = blocking_import
coconut.command.util.PYPY, coconut.command.util.PY310 = True, False
if sys.argv[1:] == ["cmd"]:
    _imp.acquire_lock()  # (Python 2 holds this while running a module that's being imported)
    try:
        import calls_cmd
    finally:
        _imp.release_lock()
else:
    coconut.api.auto_compilation(args=sys.argv[1:])
import blocking_pkg.mod
print(blocking_pkg.x, blocking_pkg.mod.x)
""",
            }) as temp_dir:
                for args in ["--jobs", "2"], ["--jobs", "sys", "--no-cache"], ["cmd"]:
                    stdout, stderr, retcode = call_output([sys.executable, "blocking_imports.py"] + args, cwd=temp_dir, color=False)
                    assert retcode == 0 and "".join(stdout).splitlines()[-1:] == ["2 3"], (args, stdout, stderr)

    if not PY2:
        def test_broken_process_pool(self):
            temp_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(temp_dir, "src")
                os.mkdir(src_dir)
                for name in ("dies", "first", "second", "third"):
                    with univ_open(os.path.join(src_dir, name + ".coco"), "w") as opened:
                        opened.write("name = {name!r}\n".format(name=name))
                # (this has to be a file, since, depending on the platform, the processes that compile import it)
                script = os.path.join(temp_dir, "run_dying_compiler.py")
                with univ_open(script, "w") as opened:
                    opened.write(dying_compiler_script)
                stdout, stderr, retcode = call_output([sys.executable, script, src_dir, "--standalone", "--force", "--no-cache", "--jobs", "2"])
                output = "".join(stdout + stderr)
                assert retcode == 1, output
                # (the error should name the file, along with at most the one other file that was being compiled at the same time,
                #  and only get shown once, though every file that wasn't compiled yet gets it)
                messages = [line for line in output.splitlines() if "broken process pool while compiling" in line]
                assert len(messages) == 1, output
                assert "dies.coco'" in messages[0] and messages[0].count(".coco'") <= 2, output
                assert "running out of memory" in messages[0], output
            finally:
                shutil.rmtree(temp_dir)

    if MYPY:
        def test_universal_mypy_snip(self):
            call(
                ["coconut", "-c", mypy_snip, "--mypy"],
                assert_output=mypy_snip_err,
                check_errors=False,
                check_type_errors=False,
                expect_retcode=1,
            )

        def test_sys_mypy_snip(self):
            call(
                ["coconut", "--target", "sys", "-c", mypy_snip, "--mypy"],
                assert_output=mypy_snip_err,
                check_errors=False,
                check_type_errors=False,
                expect_retcode=1,
            )

        def test_no_wrap_mypy_snip(self):
            call(
                ["coconut", "--target", "sys", "--no-wrap", "-c", mypy_snip, "--mypy"],
                assert_output=mypy_snip_err,
                check_errors=False,
                check_type_errors=False,
                expect_retcode=1,
            )

        def test_mypy_match_bindings(self):
            mypy_dir = tempfile.mkdtemp()
            try:
                mypy_coco = os.path.join(mypy_dir, "match_bindings_test.coco")
                with open(mypy_coco, "w") as mypy_file:
                    mypy_file.write(mypy_match_bindings_snip)
                snip_lines = mypy_match_bindings_snip.splitlines()
                expected_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR" in line)
                redefinition_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR (redefinition)" in line)

                def get_error_lines(target, *extra_mypy_args):
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    stdout, stderr, retcode = call_output(
                        ["coconut", mypy_coco, "--force", "--no-cache", "--target", target, "--mypy", "--cache-dir", os.path.join(mypy_dir, ".mypy_cache")]
                        + list(extra_mypy_args),
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    # (errors in the compiled code that couldn't be mapped back to the source would show up as .py errors)
                    assert not re.search(r"match_bindings_test\.py:[0-9]+:[0-9:]* error:", output), (target, extra_mypy_args, output)
                    return set(int(ln) for ln in re.findall(r"match_bindings_test\.coco:([0-9]+): error:", output)), output

                error_lines, output = get_error_lines("sys")
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
                assert re.search(r"Incompatible\s+types\s+in\s+capture\s+pattern", output), output

                error_lines, output = get_error_lines("sys", "--allow-redefinition")
                assert error_lines == expected_errors - redefinition_errors, (error_lines, expected_errors - redefinition_errors, output)

                # (below Python 3.10, MyPy sees the names that patterns bind as Any)
                for target in ("universal", "3.5", "3.8"):
                    error_lines, output = get_error_lines(target, "--allow-redefinition")
                    assert not error_lines, (target, error_lines, output)
            finally:
                shutil.rmtree(mypy_dir)

        def test_mypy_unannotated_functions(self):
            mypy_dir = tempfile.mkdtemp()
            try:
                mypy_coco = os.path.join(mypy_dir, "mypy_notes_test.coco")
                with open(mypy_coco, "w") as mypy_file:
                    mypy_file.write("from collections import UserDict, OrderedDict\ndef f(x):\n    match x:\n        case UserDict():\n            return 1\n        case OrderedDict():\n            return 2\n    y: int = x\n    return y\n")
                # MyPy's notes that it isn't checking the annotations in a function without any in its signature are only
                #  shown for those that are in the Coconut code, not for what compiled matches annotate
                stdout, stderr, retcode = call_output(
                    ["coconut", mypy_coco, "--target", "sys", "--force", "--no-cache", "--mypy", "--cache-dir", os.path.join(mypy_dir, ".mypy_cache")],
                    color=False,
                )
                output = "".join(stdout + stderr)
                assert retcode == 0, output
                assert re.findall(r"mypy_notes_test\.coco:([0-9]+): note:", output) == ["8"], output
            finally:
                shutil.rmtree(mypy_dir)

        def test_mypy_source_lines(self):
            mypy_dir = tempfile.mkdtemp()
            try:
                mypy_coco = os.path.join(mypy_dir, "mypy_lines_test.coco")
                with open(mypy_coco, "w") as mypy_file:
                    mypy_file.write("def f(x: int) -> int = x + 1\n\ny: str = f(1)\n")
                # errors should point to the Coconut source line rather than the compiled line
                #  (MyPy's cache can report stale errors for files of the same name in other directories)
                call(
                    ["coconut", mypy_coco, "--force", "--mypy", "--cache-dir", os.path.join(mypy_dir, ".mypy_cache")],
                    assert_output=("mypy_lines_test.coco:3: error:",),
                    assert_output_only_at_end=False,
                    check_errors=False,
                    check_type_errors=False,
                    expect_retcode=1,
                )

                # t-strings should have types when checking for a version of Python that only has the backport of them too
                #  (and the only error should be the one in the Coconut code, not any in Coconut's stubs)
                tstring_coco = os.path.join(mypy_dir, "mypy_tstring_test.coco")
                with open(tstring_coco, "w") as tstring_file:
                    tstring_file.write("x = t\"{1} + {2}\"\nparts: tuple[str, ...] = x.strings\n\ny: str = x\n")
                stdout, stderr, retcode = call_output(
                    ["coconut", tstring_coco, "--force", "--mypy", "--python-version", "3.13", "--cache-dir", os.path.join(mypy_dir, ".mypy_cache")],
                    color=False,
                )
                output = "".join(stdout + stderr)
                assert "mypy_tstring_test.coco:4: error:" in output and "Found 1 error" in output, output
            finally:
                shutil.rmtree(mypy_dir)

        def test_exhaustiveness(self):
            exhaustiveness_dir = tempfile.mkdtemp()
            try:
                exhaustiveness_coco = os.path.join(exhaustiveness_dir, "exhaustiveness_test.coco")
                with open(exhaustiveness_coco, "w") as exhaustiveness_file:
                    exhaustiveness_file.write(exhaustiveness_snip)

                def get_error_lines(*extra_args, **kwargs):
                    pyright = kwargs.pop("pyright", False)
                    if pyright:
                        type_checking_args = ["--pyright"]
                        # (Pyright reports other issues with the compiled pattern-matching code, so only look at ours)
                        error_regex = r"exhaustiveness_test\.coco:([0-9]+): error: not every (?:union variant|possible value) is handled"
                    else:
                        # (MyPy's cache can report stale errors for files of the same name in other directories)
                        type_checking_args = ["--mypy", "--cache-dir", os.path.join(exhaustiveness_dir, ".mypy_cache")]
                        error_regex = r"exhaustiveness_test\.coco:([0-9]+): error:"
                    stdout, stderr, retcode = call_output(
                        ["coconut", exhaustiveness_coco, "--force", "--no-cache", "--target", "sys"] + list(extra_args) + type_checking_args,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(error_regex, output))
                    return error_lines, output

                snip_lines = exhaustiveness_snip.splitlines()
                # lines marked "# ERR" should get exhaustiveness errors, and lines marked "# PURE" only under --pure
                expected_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR" in line)
                expected_pure_errors = expected_errors | set(i + 1 for i, line in enumerate(snip_lines) if "# PURE" in line)

                error_lines, output = get_error_lines()
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
                pure_error_lines, pure_output = get_error_lines("--pure")
                assert pure_error_lines == expected_pure_errors, (pure_error_lines, expected_pure_errors, pure_output)
                pyright_error_lines, pyright_output = get_error_lines(pyright=True)
                assert pyright_error_lines == expected_errors, (pyright_error_lines, expected_errors, pyright_output)
                pyright_pure_error_lines, pyright_pure_output = get_error_lines("--pure", pyright=True)
                assert pyright_pure_error_lines == expected_pure_errors, (pyright_pure_error_lines, expected_pure_errors, pyright_pure_output)
                # the errors say what's unhandled, rather than talking about the checks Coconut generates
                for checker_output in (output, pure_output, pyright_output, pyright_pure_output):
                    assert "(unhandled: " in checker_output and "match_must" not in checker_output and "Unhandled" not in checker_output, checker_output
            finally:
                shutil.rmtree(exhaustiveness_dir)

        def test_imported_exhaustiveness(self):
            exhaustiveness_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(exhaustiveness_dir, "src")
                os.mkdir(src_dir)
                for name, snip in (
                    ("__init__", ""),
                    ("defs", imported_exhaustiveness_defs_snip),
                    ("exhaustiveness_test", imported_exhaustiveness_snip),
                ):
                    with open(os.path.join(src_dir, name + ".coco"), "w") as snip_file:
                        snip_file.write(snip)
                snip_lines = imported_exhaustiveness_snip.splitlines()

                def check_errors(target, *extra_args, **kwargs):
                    standalone_defs = kwargs.pop("standalone_defs", False)
                    assert not kwargs, kwargs
                    for i, type_checking_args in enumerate([
                        # (MyPy's cache can report stale errors for files of the same name in other directories)
                        ["--mypy", "--cache-dir", os.path.join(exhaustiveness_dir, ".mypy_cache")],
                        ["--pyright"],
                    ] + both_checkers_args(["--target", target])):
                        source, dest = src_dir, os.path.join(exhaustiveness_dir, "dest_" + str(i))
                        if standalone_defs:
                            # (compiled without type checking them, which would compile them in package mode)
                            stdout, stderr, retcode = call_output(
                                ["coconut", os.path.join(src_dir, "defs.coco"), dest, "--standalone", "--force", "--no-cache", "--target", target]
                                + (["--use-mypy-types"] if type_checking_args != ["--pyright"] else []),
                            )
                            assert retcode == 0, stdout + stderr
                            source = os.path.join(src_dir, "exhaustiveness_test.coco")
                        stdout, stderr, retcode = call_output(
                            ["coconut", source, dest, "--force", "--no-cache", "--target", target] + list(extra_args) + type_checking_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        # lines marked "# ERR" should get exhaustiveness errors, lines marked "# PURE" only under --pure, and lines
                        #  marked "# NEVER" errors for data patterns that never match, and nothing should get any other errors,
                        #  such as for returning from every case but not after them
                        error_lines = re.findall(r"(\w+)\.coco:([0-9]+): error: (not every (?:union variant|possible value) is handled|data pattern '\w+\(\.\.\.\)' never matches)?", output)
                        expected_errors = set(
                            ("exhaustiveness_test", str(i + 1), "not every " + ("possible value" if "--pure" in extra_args else "union variant") + " is handled")
                            for i, line in enumerate(snip_lines) if "# ERR" in line or "--pure" in extra_args and "# PURE" in line
                        ) | set(
                            ("exhaustiveness_test", str(i + 1), "data pattern '" + line.split("# NEVER ")[1] + "(...)' never matches")
                            for i, line in enumerate(snip_lines) if "# NEVER" in line
                        )
                        assert set(error_lines) == expected_errors, (target, extra_args, type_checking_args[0], set(error_lines) ^ expected_errors, output)
                        # (a pattern that never matches is only reported once, however many type signatures a case def has)
                        never_errors = [error for error in error_lines if error[2].endswith("never matches")]
                        assert len(never_errors) == len(set(never_errors)), (target, extra_args, type_checking_args[0], sorted(never_errors), output)
                        # the errors say what's unhandled, rather than talking about the checks Coconut generates
                        assert "(unhandled: " in output and "match_must" not in output and "Unhandled" not in output, output

                for target in ("sys", "3.8", "universal"):
                    check_errors(target)
                check_errors("sys", "--pure")
                # (type checkers can only tell what's in a standalone file by not looking at its header, which also takes
                #  Pyright a long time to check, if it can at all)
                for target in ("sys", "universal"):
                    check_errors(target, standalone_defs=True)
                    stdout, stderr, retcode = call_output(
                        [sys.executable, "-m", "pyright", "-p", pyright_config_file, os.path.join(exhaustiveness_dir, "dest_1", "defs.py")],
                        color=False,
                    )
                    assert retcode == 0, (target, stdout + stderr)
            finally:
                shutil.rmtree(exhaustiveness_dir)

        def test_match_narrowing(self):
            narrowing_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(narrowing_dir, "src")
                os.mkdir(src_dir)
                # lines marked "# ERR" should get an error, and nothing else should get any, including for returning from every
                #  case but not after them, or for any code that type checkers have been told can't be reached
                for args in (["--target", "sys"], ["--target", "3.8"], [], ["--target", "sys", "--no-tco"]):
                    full_snip = match_narrowing_snip + (match_narrowing_py3_snip if args else "")
                    expected_errors = set(("narrowing_test", str(i + 1)) for i, line in enumerate(full_snip.splitlines()) if "# ERR" in line)
                    for name, snip in (
                        ("__init__", ""),
                        ("defs", match_narrowing_defs_snip),
                        ("narrowing_test", full_snip),
                    ):
                        with open(os.path.join(src_dir, name + ".coco"), "w") as snip_file:
                            snip_file.write(snip)
                    for type_checking_args in [
                        # (MyPy's cache can report stale errors for files of the same name in other directories)
                        ["--mypy", "--cache-dir", os.path.join(narrowing_dir, ".mypy_cache")],
                        ["--pyright"],
                    ] + both_checkers_args(args):
                        stdout, stderr, retcode = call_output(
                            ["coconut", src_dir, os.path.join(narrowing_dir, "dest"), "--force", "--no-cache"] + args + type_checking_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(re.findall(r"(\w+)\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (args, type_checking_args[0], error_lines ^ expected_errors, output)
                # telling type checkers which classes have been ruled out isn't something that MyPy's optional checks should report
                with open(os.path.join(src_dir, "narrowing_test.coco"), "w") as snip_file:
                    snip_file.write(match_narrowing_redundancy_snip)
                call([
                    "coconut", src_dir, os.path.join(narrowing_dir, "dest"), "--force", "--no-cache", "--target", "sys",
                    "--mypy", "--cache-dir", os.path.join(narrowing_dir, ".mypy_cache"), "--enable-error-code", "redundant-expr",
                ])
            finally:
                shutil.rmtree(narrowing_dir)

        def test_pattern_types(self):
            pattern_types_dir = tempfile.mkdtemp()
            try:
                pattern_types_coco = os.path.join(pattern_types_dir, "pattern_types_test.coco")
                with open(pattern_types_coco, "w") as pattern_types_file:
                    pattern_types_file.write(pattern_types_snip)
                snip_lines = pattern_types_snip.splitlines()
                # lines marked "# ERR" should get an error, which nothing else should, and those marked "# TYPE" should reveal that type
                expected_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR" in line)
                expected_types = dict((i + 1, set([line.split("# TYPE ")[1]])) for i, line in enumerate(snip_lines) if "# TYPE " in line)
                for target_args in ([], ["--target", "3.8"], ["--target", "3.9"], ["--target", "sys"]):
                    stdout, stderr, retcode = call_output(
                        ["coconut", pattern_types_coco, "--force", "--no-cache"] + target_args + ["--pyright"],
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(r"pattern_types_test\.coco:([0-9]+): error:", output))
                    assert error_lines == expected_errors, (target_args, error_lines ^ expected_errors, output)
                    types = {}
                    for ln, revealed in re.findall(r'pattern_types_test\.coco:([0-9]+): information: Type of "[^\n]*" is "([^"\n]*)"', output):
                        # (a list written as int[] in the source is a List)
                        types.setdefault(int(ln), set()).add(" | ".join(sorted(revealed.replace("List[", "list[").split(" | "))))
                    assert types == expected_types, (target_args, [(ln, types.get(ln)) for ln in expected_types if types.get(ln) != expected_types[ln]], output)
                    # (including how the types are shown in errors)
                    assert not re.search(r"NoReturn|Never|unmatched|_coconut_|\.py:[0-9]+:", output), (target_args, output)
            finally:
                shutil.rmtree(pattern_types_dir)

        def test_case_def_exhaustiveness(self):
            exhaustiveness_dir = tempfile.mkdtemp()
            try:
                exhaustiveness_coco = os.path.join(exhaustiveness_dir, "case_def_exhaustiveness_test.coco")

                def check_errors(snip, target, *extra_args, **kwargs):
                    pyright = kwargs.pop("pyright", False)
                    with open(exhaustiveness_coco, "w") as exhaustiveness_file:
                        exhaustiveness_file.write(snip)
                    if pyright:
                        type_checking_args = ["--pyright"]
                        # (Pyright reports other issues with the compiled pattern-matching code, so only look at ours)
                        error_regex = r"case_def_exhaustiveness_test\.coco:([0-9]+): error: not every (?:union variant|possible value) is handled"
                    else:
                        # (MyPy's cache can report stale errors for files of the same name in other directories)
                        type_checking_args = ["--mypy", "--cache-dir", os.path.join(exhaustiveness_dir, ".mypy_cache")]
                        error_regex = r"case_def_exhaustiveness_test\.coco:([0-9]+): error:"
                    stdout, stderr, retcode = call_output(
                        ["coconut", exhaustiveness_coco, "--force", "--no-cache", "--target", target] + list(extra_args) + type_checking_args,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(error_regex, output))
                    # lines marked "# ERR" should get exhaustiveness errors, and lines marked "# PURE" only under --pure
                    snip_lines = snip.splitlines()
                    expected_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR" in line or "--pure" in extra_args and "# PURE" in line)
                    assert error_lines == expected_errors, (target, extra_args, pyright, error_lines, expected_errors, output)
                    # the errors say what's unhandled, rather than talking about the checks Coconut generates
                    assert "(unhandled: " in output and "match_must" not in output and "Unhandled" not in output, output

                for target in ("sys", "3.8", "3.5", "universal"):
                    snip = case_def_exhaustiveness_snip if target == "universal" else case_def_exhaustiveness_snip + case_def_exhaustiveness_py3_snip
                    check_errors(snip, target)
                    check_errors(snip, target, pyright=True)
                full_snip = case_def_exhaustiveness_snip + case_def_exhaustiveness_py3_snip
                check_errors(full_snip, "sys", "--pure")
                check_errors(full_snip, "sys", "--pure", pyright=True)
            finally:
                shutil.rmtree(exhaustiveness_dir)

        def test_addpattern_redefinition(self):
            addpattern_dir = tempfile.mkdtemp()
            try:
                addpattern_coco = os.path.join(addpattern_dir, "addpattern_test.coco")
                with open(addpattern_coco, "w") as addpattern_file:
                    addpattern_file.write(addpattern_snip)

                def get_output(*extra_args):
                    stdout, stderr, retcode = call_output(
                        ["coconut", addpattern_coco, "--force", "--no-cache"] + list(extra_args),
                        color=False,
                    )
                    return "".join(stdout + stderr)

                # addpattern def shouldn't produce any redefinition errors; lines marked "# ERR" should get type errors
                #  (showing that the combined function keeps a real type), and lines marked "# MYPY" should get mypy errors
                #  (since mypy keeps the type of the first definition, so later cases have to be compatible with it)
                snip_lines = addpattern_snip.splitlines()
                expected_type_errors = set(i + 1 for i, line in enumerate(snip_lines) if "# ERR" in line)
                expected_mypy_errors = expected_type_errors | set(i + 1 for i, line in enumerate(snip_lines) if "# MYPY" in line)

                # (the universal target compiles annotations to type comments)
                for target_args in ([], ["--target", "sys"]):
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    mypy_output = get_output(*(target_args + ["--mypy", "--cache-dir", os.path.join(addpattern_dir, ".mypy_cache")]))
                    mypy_error_lines = set(int(ln) for ln in re.findall(r"addpattern_test\.coco:([0-9]+): error:", mypy_output))
                    assert mypy_error_lines == expected_mypy_errors, (target_args, mypy_error_lines, expected_mypy_errors, mypy_output)
                    assert not re.search(r"addpattern_test\.py:[0-9]+: error:", mypy_output), (target_args, mypy_output)

                # (Pyright reports other issues with the compiled pattern-matching code, so only look at the relevant errors;
                #  on the universal target, the type comments split typed function definitions over multiple lines)
                for target_args in ([], ["--target", "sys"]):
                    pyright_output = get_output(*(target_args + ["--pyright"]))
                    pyright_redef_lines = set(int(ln) for ln in re.findall(
                        r"addpattern_test\.coco:([0-9]+): error: (?:[^\n]*obscured by a declaration of the same name|Cannot assign to attribute)",
                        pyright_output,
                    ))
                    assert not pyright_redef_lines, (target_args, pyright_redef_lines, pyright_output)
                # (the universal target can't annotate the parameters of pattern-matching functions, so only check types on sys)
                pyright_type_error_lines = set(int(ln) for ln in re.findall(
                    r"addpattern_test\.coco:([0-9]+): error: Type \"int\" is not assignable to declared type \"str\"",
                    pyright_output,
                ))
                assert pyright_type_error_lines == expected_type_errors, (pyright_type_error_lines, expected_type_errors, pyright_output)
            finally:
                shutil.rmtree(addpattern_dir)

        def test_match_def_signatures(self):
            signature_dir = tempfile.mkdtemp()
            try:
                signature_coco = os.path.join(signature_dir, "signature_test.coco")
                with open(signature_coco, "w") as signature_file:
                    signature_file.write(match_signature_snip)

                def get_error_lines(*extra_args):
                    stdout, stderr, retcode = call_output(
                        ["coconut", signature_coco, "--force", "--no-cache", "--target", "sys"] + list(extra_args),
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    assert not re.search(r"signature_test\.py:[0-9]+:[0-9:]* (?:error|warning):", output), (extra_args, output)
                    return set(int(ln) for ln in re.findall(r"signature_test\.coco:([0-9]+): error:", output)), output

                # Pyright sees the signatures that pattern-matching functions' patterns give them, so lines marked "# ERR"
                #  should get errors (and only those lines, since the redefinitions that show it the signatures are allowed)
                expected_errors = set(i + 1 for i, line in enumerate(match_signature_snip.splitlines()) if "# ERR" in line)
                pyright_error_lines, pyright_output = get_error_lines("--pyright")
                assert pyright_error_lines == expected_errors, (pyright_error_lines, expected_errors, pyright_output)
                # (MyPy doesn't allow the redefinitions, so it doesn't see the signatures)
                mypy_error_lines, mypy_output = get_error_lines("--mypy", "--cache-dir", os.path.join(signature_dir, ".mypy_cache"))
                assert not mypy_error_lines, (mypy_error_lines, mypy_output)
            finally:
                shutil.rmtree(signature_dir)

        def test_generated_code_type_checks(self):
            generated_code_dir = tempfile.mkdtemp()
            try:
                generated_code_coco = os.path.join(generated_code_dir, "generated_code_test.coco")
                with open(generated_code_coco, "w") as generated_code_file:
                    generated_code_file.write(generated_code_snip)

                # (Pyright only reports unneeded ignore comments if configured to, so it's configured to here, with
                #  a Coconut home of its own; Coconut's generated code has such comments of its own, which aren't
                #  always needed, but only the ones in the Coconut code below should be reported)
                pyright_home = os.path.join(generated_code_dir, "home")
                os.mkdir(pyright_home)
                with open(os.path.join(pyright_home, os.path.basename(pyright_config_file)), "w") as pyright_config:
                    json.dump(dict(extra_pyright_args, reportUnnecessaryTypeIgnoreComment="warning"), pyright_config)
                pyright_env = dict(os.environ)
                pyright_env[home_env_var] = pyright_home

                def get_error_lines(*extra_args, **kwargs):
                    stdout, stderr, retcode = call_output(
                        ["coconut", generated_code_coco, "--force", "--no-cache"] + list(extra_args),
                        color=False,
                        **kwargs
                    )
                    output = "".join(stdout + stderr)
                    # (errors in the compiled code that couldn't be mapped back to the source, including in the header,
                    #  would show up as .py errors)
                    assert not re.search(r"generated_code_test\.py:[0-9]+:[0-9:]* (?:error|warning):", output), (extra_args, output)
                    return set(int(ln) for ln in re.findall(r"generated_code_test\.coco:([0-9]+): (?:error|warning):", output)), output

                # lines marked "# ERR" should get errors (including the type: ignores that aren't needed, which
                #  should only be reported once each, even though they end up on every line their source line compiles to,
                #  including ones that type checkers don't look at)
                expected_errors = set(i + 1 for i, line in enumerate(generated_code_snip.splitlines()) if "# ERR" in line)
                num_unneeded = generated_code_snip.count("  # type: ignore  # ERR\n")

                # (the universal target compiles annotations to type comments)
                for target_args in ([], ["--target", "sys"]):
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    mypy_error_lines, mypy_output = get_error_lines(*(target_args + [
                        "--mypy",
                        "--warn-unused-ignores",
                        "--cache-dir", os.path.join(generated_code_dir, ".mypy_cache"),
                    ]))
                    assert mypy_error_lines == expected_errors, (target_args, mypy_error_lines, expected_errors, mypy_output)
                    assert len(re.findall(r'Unused\s+"type:\s+ignore"\s+comment', mypy_output)) == num_unneeded, (target_args, mypy_output)
                    # (which are the errors that it says it found)
                    num_errors = len(re.findall(r"\.coco:[0-9]+: error:", mypy_output))
                    assert "\nFound " + str(num_errors) + " errors in 1 file (checked 1 source file)\n" in mypy_output, (target_args, num_errors, mypy_output)

                # (nor does it count the files that only have errors that aren't shown, as MyPy doesn't know that Coconut's isinstance
                #  takes type aliases, which it says for each one that's imported from another file)
                count_dir = os.path.join(generated_code_dir, "error_count_test")
                os.mkdir(count_dir)
                for name, code in (
                    ("counted_alias.coco", "type Num = int | float\n"),
                    ("counted_hidden.coco", "from counted_alias import Num\ndef f(x: object) -> bool = isinstance(x, Num)\ndef g(x: object) -> bool = isinstance(x, Num)\n"),
                    ("counted_shown.coco", "x: int = 'a'\n"),
                ):
                    with open(os.path.join(count_dir, name), "w") as counted_file:
                        counted_file.write(code)
                stdout, stderr, retcode = call_output(
                    ["coconut", count_dir, "--force", "--no-cache", "--target", "sys", "--mypy", "--cache-dir", os.path.join(generated_code_dir, ".mypy_cache")],
                    color=False,
                )
                output = "".join(stdout + stderr)
                assert "Found 1 error in 1 file (checked 3 source files)" in output, output

                # (code with nothing to complain about should pass MyPy's --strict, which complains about unneeded
                #  type: ignore comments and generic types without type arguments, including in Coconut's stubs, but
                #  not about the ones that are only unneeded on some of the lines that their source line compiles to)
                clean_coco = os.path.join(generated_code_dir, "clean_code_test.coco")
                with open(clean_coco, "w") as clean_file:
                    clean_file.write(clean_code_snip)
                for target_args in ([], ["--target", "sys"]):
                    stdout, stderr, retcode = call_output(
                        ["coconut", clean_coco, "--force", "--no-cache"] + target_args + [
                            "--mypy", "--strict",
                            "--cache-dir", os.path.join(generated_code_dir, ".mypy_cache"),
                        ],
                        color=False,
                    )
                    clean_output = "".join(stdout + stderr)
                    assert retcode == 0 and "error:" not in clean_output, (target_args, clean_output)
                    assert "Success: no issues found in 1 source file" in clean_output, (target_args, clean_output)

                pyright_error_lines, pyright_output = get_error_lines("--target", "sys", "--pyright", env=pyright_env)
                assert pyright_error_lines == expected_errors, (pyright_error_lines, expected_errors, pyright_output)
                assert len(re.findall(r'Unnecessary "# type: ignore" comment', pyright_output)) == num_unneeded, pyright_output
                assert "Unnecessary \"# pyright: ignore\"" not in pyright_output, pyright_output
            finally:
                shutil.rmtree(generated_code_dir)

        def test_generated_names_always_bound(self):
            generated_names_dir = tempfile.mkdtemp()
            try:
                generated_names_coco = os.path.join(generated_names_dir, "generated_names_test.coco")
                with open(generated_names_coco, "w") as generated_names_file:
                    generated_names_file.write(generated_names_snip)
                # (with a Coconut home of its own, with a Pyright configuration that reports possibly unbound names)
                pyright_home = os.path.join(generated_names_dir, "home")
                os.mkdir(pyright_home)
                with open(os.path.join(pyright_home, os.path.basename(pyright_config_file)), "w") as pyright_config:
                    json.dump(dict(extra_pyright_args, reportPossiblyUnboundVariable="error"), pyright_config)
                pyright_env = dict(os.environ)
                pyright_env[home_env_var] = pyright_home
                stdout, stderr, retcode = call_output(
                    ["coconut", generated_names_coco, "--force", "--no-cache", "--target", "sys", "--pyright"],
                    color=False,
                    env=pyright_env,
                )
                output = "".join(stdout + stderr)
                assert retcode == 0 and "possibly unbound" not in output and "error:" not in output, output
            finally:
                shutil.rmtree(generated_names_dir)

        if PY310:  # (the newest MyPy that supports older Pythons doesn't know about sentinels)
            def test_sentinel_type_checks(self):
                sentinel_dir = tempfile.mkdtemp()
                try:
                    sentinel_coco = os.path.join(sentinel_dir, "sentinel_type_test.coco")
                    with open(sentinel_coco, "w") as sentinel_file:
                        sentinel_file.write(sentinel_snip)
                    expected_errors = set(i + 1 for i, line in enumerate(sentinel_snip.splitlines()) if "# ERR" in line)
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(sentinel_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", sentinel_coco, "--force", "--no-cache", "--target", "sys"] + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"sentinel_type_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (checker_args, error_lines, expected_errors, output)
                finally:
                    shutil.rmtree(sentinel_dir)

        def test_builtins_typing_test_type_checks(self):
            # every type: ignore in builtins_typing_test.coco marks an error that the stubs should give, so MyPy should
            #  need every one of them, and neither type checker should give any other errors (Pyright isn't asked about
            #  unneeded ones, since it doesn't check the arguments of NamedTuples' _replace)
            typing_dir = tempfile.mkdtemp()
            try:
                typing_coco = os.path.join(typing_dir, "builtins_typing_test.coco")
                shutil.copy(os.path.join(src, "cocotest", "target_sys", "builtins_typing_test.coco"), typing_coco)
                for type_checking_args in (
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    ["--mypy", "--warn-unused-ignores", "--cache-dir", os.path.join(typing_dir, ".mypy_cache")],
                    ["--pyright"],
                ):
                    stdout, stderr, retcode = call_output(
                        ["coconut", typing_coco, "--force", "--no-cache", "--target", "sys"] + type_checking_args,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    assert retcode == 0 and "error:" not in output, (type_checking_args, output)
                    # (what Coconut adds to class bodies shouldn't look like it was meant to be a method)
                    assert "reportSelfClsParameterName" not in output, output
            finally:
                shutil.rmtree(typing_dir)

        def test_type_unions_type_check(self):
            # (below Python 3.10, '|' between types in calls of isinstance and cast needs compiling, which type checkers shouldn't notice)
            unions_dir = tempfile.mkdtemp()
            try:
                unions_coco = os.path.join(unions_dir, "type_unions_test.coco")
                with open(unions_coco, "w") as unions_file:
                    unions_file.write(type_unions_snip)
                expected_errors = set(i + 1 for i, line in enumerate(type_unions_snip.splitlines()) if "# ERR" in line)
                for target in ("", "3.9", "3.10"):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(unions_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", unions_coco, "--force", "--no-cache", "--target", target] + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"type_unions_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target, checker_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(unions_dir)

        def test_unpacking_comprehensions_type_check(self):
            unpacking_dir = tempfile.mkdtemp()
            try:
                unpacking_coco = os.path.join(unpacking_dir, "unpacking_test.coco")
                with open(unpacking_coco, "w") as unpacking_file:
                    unpacking_file.write(unpacking_comprehensions_snip)
                for type_checking_args in (
                    ["--target", "3.14", "--mypy", "--cache-dir", os.path.join(unpacking_dir, ".mypy_cache")],
                    # (Pyright doesn't support native unpacking in comprehensions, which is what they compile to from
                    #  3.15, so this can't be a part of builtins_typing_test.coco, which it checks on the current target)
                    ["--target", "3.15", "--mypy", "--cache-dir", os.path.join(unpacking_dir, ".mypy_cache")],
                    ["--target", "3.14", "--pyright"],
                ):
                    stdout, stderr, retcode = call_output(
                        ["coconut", unpacking_coco, "--force", "--no-cache"] + type_checking_args,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    assert retcode == 0 and "error:" not in output, (type_checking_args, output)
            finally:
                shutil.rmtree(unpacking_dir)

        def test_pyright(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "pyright_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write("def f(x: int) -> int = x + 1\n\ny: str = f(1)\n")
                # errors should point to the Coconut source line rather than the compiled line
                call(
                    ["coconut", pyright_coco, "--pyright"],
                    assert_output=("pyright_test.coco:3: error:", "y: str = f(1)"),
                    assert_output_only_at_end=False,
                    check_errors=False,
                    expect_retcode=1,
                )
                # (even in a statement with a multi-line string in it, which only has its line number after that)
                string_coco = os.path.join(pyright_dir, "pyright_string_test.coco")
                with open(string_coco, "w") as string_file:
                    string_file.write('def f(x: int) -> str:\n    return """a\nb""" + x\n\ny: int = """\nc\nd"""\n')
                stdout, stderr, retcode = call_output(["coconut", string_coco, "--pyright"], color=False)
                output = "".join(stdout + stderr)
                assert "pyright_string_test.coco:2: error:" in output and "pyright_string_test.coco:5: error:" in output, output
                assert "pyright_string_test.py:" not in output, output
                # (and --strict doesn't want a file on its own to be in a package just because type checking it needs package mode)
                stdout, stderr, retcode = call_output(["coconut", pyright_coco, "--pyright", "--strict"], color=False)
                assert retcode == 1 and "missing __init__" not in "".join(stdout + stderr), (stdout, stderr)
                # (--pyright-threads doesn't change what's found, or have more threads than files)
                for threads, expected_threads in (("2", ["2"]), ("5", ["2"]), ("1", [])):
                    stdout, stderr, retcode = call_output(["coconut", pyright_dir, "--pyright", "--force", "--verbose", "--pyright-threads", threads], color=False)
                    output = "".join(stdout + stderr)
                    assert re.findall(r"(\w+\.coco:[0-9]+): error:", output) == ["pyright_string_test.coco:2", "pyright_string_test.coco:5", "pyright_test.coco:3"], output
                    assert re.findall(r"--threads'?,? '?([0-9]+)", output) == expected_threads and retcode == 1, (threads, output)
                call(["coconut", pyright_coco, "--pyright-threads", "2"], assert_output="extraneous --pyright-threads", assert_output_only_at_end=False)
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_src_layout(self):
            # a project's tests can import the package in its src folder without it being installed, as when running Pyright in the project
            with using_temp_files({
                "pyproject.toml": "[tool.coconut]\ntarget = '3.10'\n",
                "src/shapes/__init__.py": "",
                "src/shapes/area.py": "def area(w: int, h: int) -> int:\n    return w * h\n",
                "tests/helpers/__init__.py": "z: int = 1\n",
                "tests/test_area.coco": "from shapes.area import area\nfrom tests.helpers import z\ny: str = area(z, 2)\n",
            }) as temp_dir:
                stdout, stderr, retcode = call_output(["coconut", os.path.join(temp_dir, "tests"), "--pyright"], color=False)
                output = "".join(stdout + stderr)
                assert retcode == 1 and re.findall(r"(\w+\.coco:[0-9]+): error:", output) == ["test_area.coco:3"], output

        def test_pyright_threads(self):
            from coconut.command.command import Command
            from coconut.command.util import get_default_pyright_threads

            # there are only several by default if --jobs allows it and there are enough files to make that worth it
            assert [get_default_pyright_threads(jobs, 10 ** 3) for jobs in (0, 1)] == [1, 1]
            assert [get_default_pyright_threads(jobs, num_files) for jobs in (None, 8) for num_files in (0, 1, 50)] == [1] * 6
            assert 1 <= get_default_pyright_threads(None, 10 ** 3) <= min(os.cpu_count(), 4)
            assert 1 <= get_default_pyright_threads(64, 10 ** 3) <= 4
            assert 1 <= get_default_pyright_threads(2, 10 ** 3) <= 2
            assert get_default_pyright_threads(64, 10 ** 8) == 1  # (which there wouldn't be enough memory for)

            # Pyright waits forever if one of its threads stops, so everything has to be checked again without them
            import pyright
            old_run = pyright.run
            old_stderr = sys.stderr
            fake_dir = tempfile.mkdtemp()
            try:
                fake_pyright = os.path.join(fake_dir, "fake_pyright.py")
                with open(fake_pyright, "w") as fake_file:
                    fake_file.write("""
import sys, time
if "--threads" in sys.argv:
    sys.stderr.write("Worker process exited unexpectedly: exit code=null, signal=SIGKILL\\n")
    sys.stderr.flush()
    time.sleep(1000)
print('{"generalDiagnostics": ["no threads"]}')
""")
                command = Command()
                command.setup(target="sys")
                command.enable_pyright(threads=2)
                pyright.run = lambda *args, **kwargs: subprocess.run([sys.executable, fake_pyright] + list(args), **kwargs)
                sys.stderr = StringIO()
                result, diagnostics = command.check_with_pyright({}, [fake_pyright, fake_pyright])
                output = sys.stderr.getvalue()
                assert result.returncode == 0 and diagnostics == ["no threads"], (result, diagnostics)
                assert "one of Pyright's 2 processes stopped" in output, output
            finally:
                sys.stderr = old_stderr
                pyright.run = old_run
                shutil.rmtree(fake_dir)

        def test_pyright_cache(self):
            cache_test_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(cache_test_dir, "src")
                dest_dir = os.path.join(cache_test_dir, "dest")
                # (with a Coconut home of its own, so that nothing is in the cache yet)
                home = os.path.join(cache_test_dir, "home")
                env = dict(os.environ)
                env[home_env_var] = home

                # (with a folder that looks like where packages get installed)
                site_dir = os.path.join(cache_test_dir, "site-packages")
                env["PYTHONPATH"] = site_dir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

                def write(folder, name, contents):
                    path = os.path.join(folder, name)
                    if not os.path.isdir(os.path.dirname(path)):
                        os.makedirs(os.path.dirname(path))
                    with open(path, "w") as opened:
                        opened.write(contents)
                    return path

                def check(expected_errors, expected_checked, *args):
                    """Check that the right errors are shown, and that Pyright was run on the right number of files."""
                    stdout, stderr, retcode = call_output(
                        ["coconut", src_dir, dest_dir, "--target", "sys", "--pyright", "--verbose"] + list(args),
                        env=env,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    errors = re.findall(r"(\w+\.coco:[0-9]+): error:", output)
                    checked = [int(num) for num in re.findall("Running Pyright on ([0-9]+) of ", output)]
                    assert errors == expected_errors, (errors, expected_errors, output)
                    assert checked == expected_checked, (checked, expected_checked, output)
                    assert retcode == (1 if errors else 0), (retcode, output)

                write(src_dir, "cache_test_pkg/__init__.coco", "")
                write(src_dir, "cache_test_pkg/base.coco", "def f(x: int) -> int = x\n")
                write(src_dir, "cache_test_pkg/middle.coco", "from cache_test_pkg.base import f\ndef g(x: int) = f(x)\n")
                write(src_dir, "cache_test_pkg/uses.coco", "from cache_test_pkg.middle import g\n\ny: str = g(1)\n")
                other = write(src_dir, "cache_test_pkg/other.coco", "z: int = 'a'\n")
                write(site_dir, "cache_test_installed.py", "from cache_test_low import v\n")
                write(site_dir, "cache_test_low.py", "v = 1\n")
                write(src_dir, "cache_test_pkg/installed.coco", "from cache_test_installed import v\nw: int = v\n")
                check(["other.coco:1", "uses.coco:3"], [6])
                # errors in files that don't have to be checked again are still shown
                write(src_dir, "cache_test_pkg/other.coco", "\nz: int = 'a'\n")
                check(["other.coco:2", "uses.coco:3"], [1])
                # other files don't depend on the comments and the line numbers in what they import
                write(src_dir, "cache_test_pkg/base.coco", "# a comment\n\ndef f(x: int) -> int = x  # another comment\n")
                check(["other.coco:2", "uses.coco:3"], [1])
                # what a file imports can change its errors, even through a file that hasn't changed
                write(src_dir, "cache_test_pkg/base.coco", "def f(x: int) -> str = str(x)\n")
                check(["other.coco:2"], [3])
                # and so can a new stub file, or removing one (without anything that was compiled changing)
                stub = write(dest_dir, "cache_test_pkg/base.pyi", "def f(x: int) -> int: ...\n")
                check(["other.coco:2", "uses.coco:3"], [2])
                os.remove(stub)
                check(["other.coco:2"], [2])
                # something new can be found instead of what an installed file imports
                shadowing = write(dest_dir, "cache_test_low.py", "v = 's'\n")
                check(["installed.coco:2", "other.coco:2"], [1])
                os.remove(shadowing)
                check(["other.coco:2"], [1])
                # and an installed file can change
                write(site_dir, "cache_test_low.py", "v = b''\n")
                check(["installed.coco:2", "other.coco:2"], [1])
                write(site_dir, "cache_test_low.py", "v = 1\n")
                # --force and --no-cache check every file
                check(["other.coco:2"], [6], "--force")
                check(["other.coco:2"], [], "--no-cache")
                # a damaged cache is ignored
                cache_folder = os.path.join(home, os.path.basename(pyright_cache_dir))
                cache_files = os.listdir(cache_folder)
                assert len(cache_files) == 1, cache_files
                with open(os.path.join(cache_folder, cache_files[0]), "r+b") as cache_file:
                    cache_file.seek(-100, os.SEEK_END)
                    cache_file.truncate()
                check(["other.coco:2"], [6])
                # files that aren't there anymore don't get their errors shown
                os.remove(other)
                os.remove(os.path.join(dest_dir, "cache_test_pkg", "other.py"))
                check([], [0])
            finally:
                shutil.rmtree(cache_test_dir)

        def test_run_until(self):
            assert run_until(lambda: True, [sys.executable, "-c", "import time; time.sleep(1000)"]) is None
            result = run_until(lambda: False, [sys.executable, "-c", "import time; time.sleep(.5); print(1)"], stdout=subprocess.PIPE, universal_newlines=True)
            assert (result.returncode, result.stdout) == (0, "1\n"), result
            # (as when a Ctrl-C at the terminal stops it first)
            interrupt = "import ctypes; ctypes.windll.kernel32.ExitProcess(0xc000013a)" if WINDOWS else "import os, signal; signal.signal(signal.SIGINT, signal.SIG_DFL); os.kill(os.getpid(), signal.SIGINT)"
            assert run_until(lambda: False, [sys.executable, "-c", interrupt]) is None

        def test_check_dependents_stopped(self):
            # what depends on a saved file still has to be checked if something else stopped that, even if that's already done
            #  (such as since it didn't compile)
            from coconut.command.command import Command

            class FakePyrightCache(object):
                def get_keys_by_distance(self, paths, changed_paths):
                    return [(path, "key") for path in paths]

                def check(self, paths, run_pyright):
                    return run_pyright(paths)[1]

            command = Command()
            command.setup(target="sys")
            command.pyright, command.pyright_msgs, command.pyright_keys = True, {}, {}
            command.get_pyright_config = lambda paths: {}
            command.get_pyright_cache = lambda paths, config: FakePyrightCache()
            command.check_with_pyright = lambda config, paths, should_stop: (None, None if should_stop() else [])
            path = os.path.abspath(__file__)
            should_stop_results = [True]

            def should_stop():
                return should_stop_results.pop() if should_stop_results else False

            assert command.check_dependents([], [path], should_stop) is False
            assert command.pyright_keys == {}
            assert command.check_dependents([], [path], should_stop) is True
            assert command.pyright_keys == {path: "key"}

        def test_watch_pyright(self):
            watch_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(watch_dir, "src")
                dest_dir = os.path.join(watch_dir, "dest")
                other_src_dir = os.path.join(watch_dir, "other_src")
                other_dest_dir = os.path.join(watch_dir, "other_dest")

                def write(folder, name, contents):
                    path = os.path.join(folder, name)
                    if not os.path.isdir(os.path.dirname(path)):
                        os.makedirs(os.path.dirname(path))
                    # (all at once, so that half of a file is never compiled)
                    with univ_open(path + ".tmp", "w") as opened:
                        opened.write(contents)
                    replace_file(path + ".tmp", path)

                write(src_dir, "watch_test_pkg/__init__.coco", "")
                write(src_dir, "watch_test_pkg/base.coco", "def f(x: int) -> int = x\n")
                write(src_dir, "watch_test_pkg/middle.coco", "from watch_test_pkg.base import f\ndef g(x: int) = f(x)\n")
                write(src_dir, "watch_test_pkg/uses.coco", "from watch_test_pkg.middle import g\ny: int = g(1)\nold: str = 1\n")
                write(src_dir, "watch_test_pkg/unrelated.coco", "z: str = 1\n")
                write(other_src_dir, "watch_test_other.coco", "from watch_test_pkg.middle import g\nw: int = g(1)\n")
                # (Pyright looks for imports in every source)
                args = [src_dir, dest_dir, "--target", "sys", "--and", other_src_dir, other_dest_dir]

                # (with a Coconut home of its own, so that nothing is in Pyright's cache yet)
                with using_env_vars({home_env_var: os.path.join(watch_dir, "home")}):
                    # what was compiled and checked before should also be checked when something that it depends on changes
                    call_output(["coconut"] + args + ["--pyright"], color=False)
                    with running_watch(args + ["--pyright"], os.path.join(watch_dir, "watch.log")) as watch:

                        def get_output(num_checks):
                            """Wait until the saved file and then what depends on it have been checked, and get (the errors, the
                            numbers of other files that were checked) since the last time."""
                            def is_done():
                                return len(re.findall("^Checked ", watch.read_log()[seen[0]:], re.M)) >= num_checks
                            watch.wait_for(str(num_checks) + " checks of what depends on a saved file", is_done)
                            output = watch.read_log()[seen[0]:]
                            seen[0] += len(output)
                            errors = re.findall(r"^\S*?(\w+\.coco:[0-9]+): error:", output, re.M)
                            return errors, re.findall(r"^Checked +([^\n]+)", output, re.M)

                        seen = [len(watch.read_log())]
                        assert "Left unchanged" in watch.read_log() and "Compiling" not in watch.read_log(), watch.read_log()

                        # only new errors are shown for the files that depend on the one that was saved
                        write(src_dir, "watch_test_pkg/base.coco", "def f(x: int) -> str = str(x)\nv: str = 1\n")
                        output = get_output(1)
                        assert output == (
                            ["base.coco:2", "uses.coco:2", "watch_test_other.coco:2"],
                            ["3 other files (3 errors, 2 new)."],
                        ), (output, watch.read_log())
                        # and nothing else is checked if they can't have changed
                        write(src_dir, "watch_test_pkg/base.coco", "def f(x: int) -> str = str(x)  # a comment\nv: str = 1\n")
                        watch.wait_for("a saved file's errors", lambda: "base.coco:2: error:" in watch.read_log()[seen[0]:])
                        # (or if what was saved doesn't compile)
                        write(src_dir, "watch_test_pkg/middle.coco", "def g(x: int) = = f(x)\n")
                        watch.wait_for("a syntax error", lambda: "CoconutParseError" in watch.read_log()[seen[0]:])
                        write(src_dir, "watch_test_pkg/middle.coco", "from watch_test_pkg.base import f\ndef g(x: int) = [f(x)]\n")
                        output = get_output(1)
                        assert output == (
                            ["base.coco:2", "uses.coco:2", "watch_test_other.coco:2"],
                            ["2 other files (3 errors, 2 new)."],
                        ), (output, watch.read_log())
                        # if something is saved while they're being checked, they still get checked after it
                        write(src_dir, "watch_test_pkg/middle.coco", "def g(x: int) = b''\n")
                        watch.wait_for("a check to start", lambda: "\nChecking " in watch.read_log()[seen[0]:])
                        write(src_dir, "watch_test_pkg/unrelated.coco", "\nz: str = 1\n")
                        watch.wait_for("a saved file's errors", lambda: "unrelated.coco:2: error:" in watch.read_log()[seen[0]:])
                        errors, checked = get_output(1)
                        assert sorted(errors) == ["unrelated.coco:2", "uses.coco:2", "watch_test_other.coco:2"], (errors, watch.read_log())
                        assert checked == ["2 other files (3 errors, 2 new)."], (checked, watch.read_log())
                        # errors that aren't there anymore can be new again
                        write(src_dir, "watch_test_pkg/middle.coco", "def g(x: int) = x\n")
                        output = get_output(1)
                        assert output == ([], ["2 other files (1 error, none new)."]), (output, watch.read_log())
                        write(src_dir, "watch_test_pkg/middle.coco", "def g(x: int) = b''\n")
                        output = get_output(1)
                        assert output == (["uses.coco:2", "watch_test_other.coco:2"], ["2 other files (3 errors, 2 new)."]), (output, watch.read_log())
                        # and errors that are still there aren't, even if the file that they're in doesn't compile anymore
                        write(src_dir, "watch_test_pkg/uses.coco", "\n\n= =\n")
                        watch.wait_for("a syntax error", lambda: "CoconutParseError" in watch.read_log()[seen[0]:])
                        write(src_dir, "watch_test_pkg/middle.coco", "def g(x: int) = b''\nh = 1\n")
                        output = get_output(1)
                        assert output == ([], ["2 other files (3 errors, none new)."]), (output, watch.read_log())
                        # when all of a saved file's errors are gone, that's shown, once
                        write(src_dir, "watch_test_pkg/unrelated.coco", "z: str = ''\n")
                        errors, checked = get_output(1)
                        assert errors == [] and len(checked) == 1 and checked[0].endswith("unrelated.py (no errors)."), (checked, watch.read_log())
                        write(src_dir, "watch_test_pkg/unrelated.coco", "z: str = 'a'\n")
                        watch.wait_for("a saved file to compile", lambda: "Compiled to" in watch.read_log()[seen[0]:])
                        write(src_dir, "watch_test_pkg/unrelated.coco", "z: str = 1\n")
                        watch.wait_for("a saved file's errors", lambda: "unrelated.coco:1: error:" in watch.read_log()[seen[0]:])
                        assert "Checked" not in watch.read_log()[seen[0]:], watch.read_log()
                        # what imports something that's deleted is checked again
                        seen = [len(watch.read_log())]
                        os.remove(os.path.join(src_dir, "watch_test_pkg", "middle.coco"))
                        errors, checked = get_output(1)
                        assert sorted(errors) == ["uses.coco:1", "watch_test_other.coco:1"], (errors, watch.read_log())

                        watch.stop(retcode=1)
            finally:
                # (on Windows, what --watch had started can still be using it for a moment after it's killed)
                retry_if_in_use(lambda: shutil.rmtree(watch_dir))

        def test_mypy_long_paths(self):
            # when the path is long (as those of temporary files on macOS always are), MyPy puts the message on the line after it
            long_dir = "long_directory_name_" * 5
            with using_temp_files({
                os.path.join(long_dir, "long_test.coco"): "def sign(x: int | str) -> int:\n    match x:\n        case int(y) if y > 0: return 1\n",
            }) as temp_dir:
                stdout, stderr, retcode = call_output(
                    ["coconut", os.path.join(temp_dir, long_dir, "long_test.coco"), "--force", "--no-cache", "--mypy", "--cache-dir", os.path.join(temp_dir, ".mypy_cache")],
                    color=False,
                )
                output = "".join(stdout + stderr)
                assert retcode, output
                assert (
                    "long_test.coco:1: error: Missing return statement (when no case of the match on line 2 matches, the function ends without returning anything, "
                ) in " ".join(output.split()), output

        def test_type_checker_messages(self):
            messages_dir = tempfile.mkdtemp()
            try:
                messages_coco = os.path.join(messages_dir, "messages_test.coco")
                with open(messages_coco, "w") as messages_file:
                    messages_file.write(type_checker_messages_snip)
                for type_checking_args, env_vars in (
                    (["--pyright"], {}),
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    (["--mypy", "--cache-dir", os.path.join(messages_dir, ".mypy_cache")], {}),
                    # (which has MyPy use colors even when it isn't running in a terminal)
                    (["--mypy", "--cache-dir", os.path.join(messages_dir, ".mypy_cache")], {"FORCE_COLOR": "1"}),
                ):
                    stdout, stderr, retcode = call_output(
                        ["coconut", messages_coco, "--force", "--no-cache", "--target", "sys"] + type_checking_args,
                        env=dict(os.environ, **env_vars),
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    # type checkers' errors talk about the Coconut code, not what it compiles to
                    #  (and MyPy shows the Coconut source line, not the compiled line)
                    for expected in (
                        "messages_test.coco:7: error: not every union variant is handled (unhandled: Square)",
                        "(. + int)",
                        "(a: int, b: str)",
                        "partial[int]",
                        "    a: int = (.+1)",
                        " (when no case of the match on line 14 matches, the function ends without returning anything, so it needs more cases or an 'else:')",
                        " (when the match on line 19 fails, the function ends without returning anything, so it needs an 'else:')",
                    ):
                        assert expected in output, (type_checking_args, expected, output)
                    assert "_coconut" not in output, (type_checking_args, output)
            finally:
                shutil.rmtree(messages_dir)

        def test_string_patterns_type_check(self):
            string_patterns_dir = tempfile.mkdtemp()
            try:
                string_patterns_coco = os.path.join(string_patterns_dir, "string_patterns_test.coco")
                with open(string_patterns_coco, "w") as string_patterns_file:
                    string_patterns_file.write(string_patterns_snip)
                expected_errors = set(i + 1 for i, line in enumerate(string_patterns_snip.splitlines()) if "# ERR" in line)
                nested_errors = set(i + 1 for i, line in enumerate(string_patterns_snip.splitlines()) if "# ERR (nested)" in line)
                for type_checking_args in (
                    ["--pyright"],
                    # (MyPy's cache can report stale errors for files of the same name in other directories)
                    ["--mypy", "--cache-dir", os.path.join(string_patterns_dir, ".mypy_cache")],
                ):
                    # (patterns inside of others are only checked if there are Python match statements to check them with)
                    for target, target_errors in (("3.12", expected_errors), ("3.9", expected_errors - nested_errors)):
                        stdout, stderr, retcode = call_output(
                            ["coconut", string_patterns_coco, "--force", "--no-cache", "--target", target] + type_checking_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"string_patterns_test\.coco:([0-9]+): error: sequence\s+pattern\s+for", output))
                        assert error_lines == target_errors, (type_checking_args, target, error_lines, target_errors, output)
                        all_error_lines = set(int(ln) for ln in re.findall(r"string_patterns_test\.coco:([0-9]+): error:", output))
                        assert all_error_lines == target_errors, (type_checking_args, target, all_error_lines, target_errors, output)
            finally:
                shutil.rmtree(string_patterns_dir)

        def test_pyright_node_options(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "node_options_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write("x: str = 1\n")
                # Pyright should still run when Node doesn't allow the options that Coconut gives it, as old versions might not
                bad_options_script = "; ".join([
                    "import sys",
                    "import coconut.command.command as command_module",
                    "command_module.pyright_node_options = ('--coconut-test-not-an-option',)",
                    "command_module.Command().cmd(sys.argv[1:], interact=False)",
                ])
                stdout, stderr, retcode = call_output(
                    [sys.executable, "-c", bad_options_script, pyright_coco, "--force", "--no-cache", "--target", "sys", "--pyright"],
                    color=False,
                )
                output = "".join(stdout + stderr)
                assert retcode == 1 and "node_options_test.coco:1: error:" in output, (retcode, output)
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_match_funcs(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "match_funcs_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write(pyright_match_funcs_snip)

                def get_error_lines(*extra_args):
                    stdout, stderr, retcode = call_output(
                        ["coconut", pyright_coco, "--force", "--no-cache", "--pyright"] + list(extra_args),
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    return set(int(ln) for ln in re.findall(r"match_funcs_test\.coco:([0-9]+): error:", output)), output

                expected_errors = set(i + 1 for i, line in enumerate(pyright_match_funcs_snip.splitlines()) if "# ERR" in line)
                error_lines, output = get_error_lines("--target", "sys")
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
                # (the universal target can't annotate the parameters, so Pyright can't tell what the functions
                #  return there, but the patterns in the method still shouldn't get errors)
                univ_error_lines, univ_output = get_error_lines()
                assert univ_error_lines <= expected_errors, (univ_error_lines, expected_errors, univ_output)
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_match_comps(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "match_comps_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write(pyright_match_comps_snip)
                stdout, stderr, retcode = call_output(
                    ["coconut", pyright_coco, "--force", "--no-cache", "--target", "sys", "--pyright"],
                    color=False,
                )
                output = "".join(stdout + stderr)
                # pattern-matching comprehensions get the types of the names their patterns bind from what they
                #  iterate over, and the rest of a sequence that a pattern captures is a list of its items
                error_lines = set(int(ln) for ln in re.findall(r"match_comps_test\.coco:([0-9]+): error:", output))
                expected_errors = set(i + 1 for i, line in enumerate(pyright_match_comps_snip.splitlines()) if "# ERR" in line)
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_match_cases(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "match_cases_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write(pyright_match_cases_snip)
                stdout, stderr, retcode = call_output(
                    ["coconut", pyright_coco, "--force", "--no-cache", "--target", "sys", "--pyright"],
                    color=False,
                )
                output = "".join(stdout + stderr)
                # the names that each case of a match (or case def) binds get the types of what its pattern matches, and
                #  each case gets checked as matching what the match does, whatever the cases before it matched (Pyright
                #  used to check the cases after (a, b) as if what they matched had at most two items)
                error_lines = set(int(ln) for ln in re.findall(r"match_cases_test\.coco:([0-9]+): error:", output))
                expected_errors = set(i + 1 for i, line in enumerate(pyright_match_cases_snip.splitlines()) if "# ERR" in line)
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_sections(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "sections_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write(pyright_sections_snip)
                stdout, stderr, retcode = call_output(
                    ["coconut", pyright_coco, "--force", "--no-cache", "--target", "sys", "--pyright"],
                    color=False,
                )
                output = "".join(stdout + stderr)
                # attribute and method sections (and statement lambdas passed to calls) get the types of their attributes
                #  and methods (and parameters) from where they're used, and lambdas (and sections) in partials don't get
                #  errors from the function's unsolved type variables
                error_lines = set(int(ln) for ln in re.findall(r"sections_test\.coco:([0-9]+): error:", output))
                expected_errors = set(i + 1 for i, line in enumerate(pyright_sections_snip.splitlines()) if "# ERR" in line)
                assert error_lines == expected_errors, (error_lines, expected_errors, output)
                # an error in a statement lambda's body is only shown once (type checkers see the lambda, not the def)
                error_msgs = re.findall(r"sections_test\.coco:[0-9]+: error:.*", output)
                assert len(error_msgs) == len(set(error_msgs)), output
            finally:
                shutil.rmtree(pyright_dir)

        def test_pyright_dict_literals(self):
            pyright_dir = tempfile.mkdtemp()
            try:
                pyright_coco = os.path.join(pyright_dir, "dict_literals_test.coco")
                with open(pyright_coco, "w") as pyright_file:
                    pyright_file.write(pyright_dict_literals_snip)
                expected_errors = set(i + 1 for i, line in enumerate(pyright_dict_literals_snip.splitlines()) if "# ERR" in line)
                # (dict displays compile to calls below 3.9, which Pyright would otherwise type with the literal types
                #  of their keys and values, e.g. {"a": 1} as dict[Literal['a'], Literal[1]])
                for target_args in ([], ["--target", "3.8"], ["--target", "sys"]):
                    stdout, stderr, retcode = call_output(
                        ["coconut", pyright_coco, "--force", "--no-cache", "--pyright"] + target_args,
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(r"dict_literals_test\.coco:([0-9]+): error:", output))
                    assert error_lines == expected_errors, (target_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(pyright_dir)

        def test_lazy_list_type_checks(self):
            import threading
            import time
            timeout = 180  # seconds
            lazy_lists_dir = tempfile.mkdtemp()
            try:
                lazy_lists_coco = os.path.join(lazy_lists_dir, "lazy_lists_test.coco")
                with open(lazy_lists_coco, "w") as lazy_lists_file:
                    lazy_lists_file.write(lazy_lists_snip)
                expected_errors = set(i + 1 for i, line in enumerate(lazy_lists_snip.splitlines()) if "# ERR" in line)
                for target_args in ([], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(lazy_lists_dir, ".mypy_cache")]):
                        # (if what lazy lists and chains compile to, or the types that it has in the stubs, makes type checkers
                        #  take exponentially long to check these, this fails rather than going on for hours)
                        killer = threading.Timer(timeout, kill_children)
                        start_time = time.time()
                        killer.start()
                        try:
                            stdout, stderr, retcode = call_output(
                                ["coconut", lazy_lists_coco, "--force", "--no-cache"] + target_args + checker_args,
                                color=False,
                            )
                        finally:
                            killer.cancel()
                        assert time.time() - start_time < timeout, (target_args, checker_args, "timed out")
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"lazy_lists_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(lazy_lists_dir)

        def test_mypy_large_unions(self):
            import threading
            import time
            timeout = 180  # seconds
            large_unions_dir = tempfile.mkdtemp()
            try:
                large_unions_coco = os.path.join(large_unions_dir, "large_unions_test.coco")
                with open(large_unions_coco, "w") as large_unions_file:
                    large_unions_file.write(large_unions_snip)
                expected_errors = set(i + 1 for i, line in enumerate(large_unions_snip.splitlines()) if "# ERR" in line)
                for target_args in ([], ["--target", "sys"]):
                    killer = threading.Timer(timeout, kill_children)
                    start_time = time.time()
                    killer.start()
                    try:
                        stdout, stderr, retcode = call_output(
                            ["coconut", large_unions_coco, "--force", "--no-cache"] + target_args + ["--mypy", "--cache-dir", os.path.join(large_unions_dir, ".mypy_cache")],
                            color=False,
                        )
                    finally:
                        killer.cancel()
                    assert time.time() - start_time < timeout, (target_args, "timed out")
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(r"large_unions_test\.coco:([0-9]+): error:", output))
                    assert error_lines == expected_errors, (target_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(large_unions_dir)

        def test_class_kwargs_type_checks(self):
            class_kwargs_dir = tempfile.mkdtemp()
            try:
                class_kwargs_coco = os.path.join(class_kwargs_dir, "class_kwargs_test.coco")
                with open(class_kwargs_coco, "w") as class_kwargs_file:
                    class_kwargs_file.write(class_kwargs_snip)
                expected_errors = set(i + 1 for i, line in enumerate(class_kwargs_snip.splitlines()) if "# ERR" in line)
                # (on the universal target, keyword arguments go to the class's first base class, which type checkers
                #  should see as just that base class: in a conditional for Pyright and an Annotated for MyPy)
                for target_args in ([], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(class_kwargs_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", class_kwargs_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"class_kwargs_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
                        assert not re.search(r"class_kwargs_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(class_kwargs_dir)

        def test_protocol_members_type_checks(self):
            protocols_dir = tempfile.mkdtemp()
            try:
                protocols_coco = os.path.join(protocols_dir, "protocol_members_test.coco")
                with open(protocols_coco, "w") as protocols_file:
                    protocols_file.write(protocol_members_snip)
                expected_errors = set(i + 1 for i, line in enumerate(protocol_members_snip.splitlines()) if "# ERR" in line)
                for target_args in ([], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(protocols_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", protocols_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"protocol_members_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(protocols_dir)

        def test_imported_bases_type_check(self):
            imported_bases_dir = tempfile.mkdtemp()
            try:
                with open(os.path.join(imported_bases_dir, "imported_bases_defs.py"), "w") as defs_file:
                    defs_file.write(imported_bases_defs_snip)
                imported_bases_coco = os.path.join(imported_bases_dir, "imported_bases_test.coco")
                with open(imported_bases_coco, "w") as imported_bases_file:
                    imported_bases_file.write(imported_bases_snip)
                expected_errors = set(i + 1 for i, line in enumerate(imported_bases_snip.splitlines()) if "# ERR" in line)
                for target in ("3.8", "sys"):
                    # (MyPy's --strict says when a type: ignore is unused)
                    for checker_args in (["--pyright"], ["--mypy", "--strict", "--cache-dir", os.path.join(imported_bases_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", imported_bases_coco, "--force", "--no-cache", "--target", target] + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"imported_bases_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target, checker_args, error_lines, expected_errors, output)
                        assert "unused-ignore" not in output, (target, checker_args, output)
            finally:
                shutil.rmtree(imported_bases_dir)

        def test_data_mypy_strict(self):
            strict_data_dir = tempfile.mkdtemp()
            try:
                strict_data_coco = os.path.join(strict_data_dir, "strict_data_test.coco")
                with open(strict_data_coco, "w") as strict_data_file:
                    strict_data_file.write(strict_data_snip)
                expected_errors = set(i + 1 for i, line in enumerate(strict_data_snip.splitlines()) if "# ERR" in line)
                for target_args in ([], ["--target", "3.8"], ["--target", "sys"]):
                    stdout, stderr, retcode = call_output(
                        ["coconut", strict_data_coco, "--force", "--no-cache"]
                        + target_args + ["--mypy", "--strict", "--cache-dir", os.path.join(strict_data_dir, ".mypy_cache")],
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    error_lines = set(int(ln) for ln in re.findall(r"strict_data_test\.coco:([0-9]+): error:", output))
                    assert error_lines == expected_errors, (target_args, error_lines, expected_errors, output)
            finally:
                shutil.rmtree(strict_data_dir)

        def test_generic_data_type_checks(self):
            generic_data_dir = tempfile.mkdtemp()
            try:
                generic_data_coco = os.path.join(generic_data_dir, "generic_data_test.coco")
                with open(generic_data_coco, "w") as generic_data_file:
                    generic_data_file.write(generic_data_snip)
                expected_errors = set(i + 1 for i, line in enumerate(generic_data_snip.splitlines()) if "# ERR" in line)
                expected_mypy_errors = expected_errors | set(i + 1 for i, line in enumerate(generic_data_snip.splitlines()) if "# MYPY" in line)
                # (type checkers have to be shown the fields of a generic data type differently on different targets:
                #  type parameters are native from 3.12, and for MyPy, there are no variable annotations to write a generic
                #  NamedTuple with below 3.6, and below 3, no annotations at all, so type comments are used instead)
                for target_args in ([], ["--target", "3.5"], ["--target", "3.8"], ["--target", "sys"]):
                    for checker_args in [["--pyright"], ["--mypy", "--cache-dir", os.path.join(generic_data_dir, ".mypy_cache")]] + both_checkers_args(target_args):
                        stdout, stderr, retcode = call_output(
                            ["coconut", generic_data_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"generic_data_test\.coco:([0-9]+): error:", output))
                        expected_error_lines = expected_mypy_errors if "--mypy" in checker_args else expected_errors
                        assert error_lines == expected_error_lines, (target_args, checker_args, error_lines, expected_error_lines, output)
                        assert not re.search(r"generic_data_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(generic_data_dir)

        def test_recursive_unions_type_check(self):
            recursive_unions_dir = tempfile.mkdtemp()
            try:
                # (each combination of a target and what's looked at first is a file of its own)
                all_firsts = ["int", "Parser[int]", "Alt[int]", "Choice[int]", "Bare[int]", "Do[int]", "Binary[int]", "Outer.Tree[int, int]", "Outer.Leaf[int, int]"]
                expected_errors = set(i + 1 for i, line in enumerate(recursive_unions_snip.splitlines()) if "# ERR" in line)
                for target_args in [[], ["--target", "3.9"], ["--target", "sys"]] + [["--target", "sys"] + args[:1] for args in both_checkers_args(["--target", "sys"])]:
                    # (Pyright can't get to the variants of a union in a class from its type statement while it's still looking at them)
                    firsts = all_firsts + (["Outer.Indexed[int, int]"] if "sys" not in target_args else [])
                    for i, first in enumerate(firsts):
                        with open(os.path.join(recursive_unions_dir, "recursive_unions_test_" + str(i) + ".coco"), "w") as recursive_unions_file:
                            recursive_unions_file.write(recursive_unions_snip.replace("FIRST", first))
                    stdout, stderr, retcode = call_output(
                        ["coconut", recursive_unions_dir, "--force", "--no-cache"] + target_args + ["--pyright"],
                        color=False,
                    )
                    output = "".join(stdout + stderr)
                    for i, first in enumerate(firsts):
                        error_lines = set(int(ln) for ln in re.findall(r"recursive_unions_test_" + str(i) + r"\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, first, error_lines, expected_errors, output)
                    assert not re.search(r"\.py:[0-9]+: error:", output), (target_args, output)
                    # (including how the types are shown)
                    assert "NoReturn" not in output and "_coconut_" not in output, (target_args, output)
            finally:
                shutil.rmtree(recursive_unions_dir)

        def test_type_alias_type_checks(self):
            type_alias_dir = tempfile.mkdtemp()
            try:
                type_alias_coco = os.path.join(type_alias_dir, "type_alias_test.coco")
                with open(type_alias_coco, "w") as type_alias_file:
                    type_alias_file.write(type_alias_snip)
                expected_errors = set(i + 1 for i, line in enumerate(type_alias_snip.splitlines()) if "# ERR" in line)
                # (type checkers are shown type aliases differently on different targets: they're type statements from 3.12, and
                #  TypeAliasTypes below it)
                for target_args in ([], ["--target", "3.5"], ["--target", "3.8"], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(type_alias_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", type_alias_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"type_alias_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
                        assert not re.search(r"type_alias_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(type_alias_dir)

        def test_case_def_type_checks(self):
            case_def_dir = tempfile.mkdtemp()
            try:
                case_def_coco = os.path.join(case_def_dir, "case_def_test.coco")
                # (type checkers see the cases as match statements from 3.10, and as if statements below it)
                for target_args in ([], ["--target", "3.5"], ["--target", "3.9", "--no-wrap-types", "--no-tco"], ["--target", "sys"]):
                    for checker_args in [["--pyright"], ["--mypy", "--cache-dir", os.path.join(case_def_dir, ".mypy_cache"), "--warn-unused-ignores"]] + both_checkers_args(target_args):
                        case_def_snip = (
                            case_def_types_snip
                            + (py35_case_def_types_snip if target_args else "")
                            + (mypy_case_def_types_snip if "--mypy" in checker_args else "")
                        )
                        with open(case_def_coco, "w") as case_def_file:
                            case_def_file.write(case_def_snip)
                        # (Pyright takes MyPy's type: ignores to be for all errors, so it doesn't see the ERR-IN-CALL ones then)
                        expected_errors = [
                            i + 1 for i, line in enumerate(case_def_snip.splitlines())
                            if "# ERR" in line and (
                                "--mypy" in checker_args
                                or not (
                                    "# ERR-TYPED-YIELD" in line and not target_args
                                    or "# ERR-IN-FUNC" in line and target_args != ["--target", "sys"]
                                    or "# ERR-IN-CALL" in line and "--use-mypy-types" in checker_args
                                )
                            )
                        ]
                        stdout, stderr, retcode = call_output(
                            ["coconut", case_def_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        # (each error should only be reported once, however many type signatures the case is checked for)
                        error_lines = sorted(int(ln) for ln in re.findall(r"case_def_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
                        assert not re.search(r"case_def_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
                        # (nothing that only exists in the compiled code should be in what's reported)
                        assert "_coconut" not in output, (target_args, checker_args, output)
                        assert not re.search(r"not\s+covered\s+by", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(case_def_dir)

        def test_starred_data_type_checks(self):
            starred_data_dir = tempfile.mkdtemp()
            try:
                starred_data_coco = os.path.join(starred_data_dir, "starred_data_test.coco")
                with open(starred_data_coco, "w") as starred_data_file:
                    starred_data_file.write(starred_data_snip)
                expected_errors = set(i + 1 for i, line in enumerate(starred_data_snip.splitlines()) if "# ERR" in line)
                expected_mypy_errors = expected_errors | set(i + 1 for i, line in enumerate(starred_data_snip.splitlines()) if "# MYPY" in line)
                # (a data type with a starred field is the tuple of its other fields followed by the starred field's elements,
                #  and has to be that for type checkers too, e.g. for len, indexing, iteration, and passing it as a tuple)
                for target_args in ([], ["--target", "3.5"], ["--target", "3.9"], ["--target", "sys"]):
                    for checker_args in [["--pyright"], ["--mypy", "--cache-dir", os.path.join(starred_data_dir, ".mypy_cache")]] + both_checkers_args(target_args):
                        stdout, stderr, retcode = call_output(
                            ["coconut", starred_data_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"starred_data_test\.coco:([0-9]+): error:", output))
                        expected_error_lines = expected_mypy_errors if "--mypy" in checker_args else expected_errors
                        assert error_lines == expected_error_lines, (target_args, checker_args, error_lines, expected_error_lines, output)
                        assert not re.search(r"starred_data_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(starred_data_dir)

        def test_method_type_params_type_check(self):
            method_typevar_dir = tempfile.mkdtemp()
            try:
                method_typevar_coco = os.path.join(method_typevar_dir, "method_typevar_test.coco")
                with open(method_typevar_coco, "w") as method_typevar_file:
                    method_typevar_file.write(method_typevar_snip)
                expected_errors = set(i + 1 for i, line in enumerate(method_typevar_snip.splitlines()) if "# ERR" in line)
                # (the bodies of methods can use their type parameters, and those of classes in other classes' bodies, on every target)
                for target_args in ([], ["--target", "3.5"], ["--target", "3.9"], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(method_typevar_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", method_typevar_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        error_lines = set(int(ln) for ln in re.findall(r"method_typevar_test\.coco:([0-9]+): error:", output))
                        assert error_lines == expected_errors, (target_args, checker_args, error_lines, expected_errors, output)
                        assert not re.search(r"method_typevar_test\.py:[0-9]+: error:", output), (target_args, checker_args, output)
            finally:
                shutil.rmtree(method_typevar_dir)

        def test_case_def_methods_type_check(self):
            case_def_methods_dir = tempfile.mkdtemp()
            try:
                case_def_methods_coco = os.path.join(case_def_methods_dir, "case_def_methods_test.coco")
                with open(case_def_methods_coco, "w") as case_def_methods_file:
                    case_def_methods_file.write(case_def_methods_snip)

                def marked_lines(marker):
                    return set(i + 1 for i, line in enumerate(case_def_methods_snip.splitlines()) if line.endswith("# " + marker))
                expected_errors = marked_lines("ERR")
                expected_mypy_errors = expected_errors | marked_lines("MYPY")
                expected_pyright_errors = expected_errors | marked_lines("PYRIGHT")
                for target_args in ([], ["--target", "3.5"], ["--target", "3.9"], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(case_def_methods_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", case_def_methods_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        # (including Pyright's warnings, such as that __new__ and class methods should take a cls parameter)
                        assert not re.search(r"case_def_methods_test\.coco:[0-9]+: warning:", output), (target_args, checker_args, output)
                        assert not re.search(r"case_def_methods_test\.py:[0-9]+: (?:error|warning):", output), (target_args, checker_args, output)
                        error_lines = set(int(ln) for ln in re.findall(r"case_def_methods_test\.coco:([0-9]+): error:", output))
                        if "--mypy" in checker_args:
                            assert error_lines == expected_mypy_errors, (target_args, checker_args, error_lines, expected_mypy_errors, output)
                        elif target_args == ["--target", "sys"]:
                            assert error_lines == expected_pyright_errors, (target_args, checker_args, error_lines, expected_pyright_errors, output)
                        else:
                            # (what Pyright infers pattern-matching functions to return depends on the target, since the universal target
                            #  can't annotate their parameters, and what it infers a pattern-matching __new__ to construct varies too)
                            assert expected_errors <= error_lines <= expected_pyright_errors | expected_mypy_errors, (target_args, checker_args, error_lines, expected_pyright_errors, output)
            finally:
                shutil.rmtree(case_def_methods_dir)

        def test_case_def_keywords_type_check(self):
            case_def_keywords_dir = tempfile.mkdtemp()
            try:
                case_def_keywords_coco = os.path.join(case_def_keywords_dir, "case_def_keywords_test.coco")
                with open(case_def_keywords_coco, "w") as case_def_keywords_file:
                    case_def_keywords_file.write(case_def_keywords_snip)
                expected_errors = set(i + 1 for i, line in enumerate(case_def_keywords_snip.splitlines()) if line.endswith("# ERR"))
                # (Pyright also reports what's yielded where the return type isn't one of a generator)
                expected_pyright_errors = expected_errors | set(i + 1 for i, line in enumerate(case_def_keywords_snip.splitlines()) if line.endswith("# PYRIGHT-ERR"))
                # (async comprehensions need 3.6)
                for target_args in (["--target", "3.6"], ["--target", "3.9"], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(case_def_keywords_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", case_def_keywords_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        assert not re.search(r"case_def_keywords_test\.coco:[0-9]+: warning:", output), (target_args, checker_args, output)
                        assert not re.search(r"case_def_keywords_test\.py:[0-9]+: (?:error|warning):", output), (target_args, checker_args, output)
                        error_lines = set(int(ln) for ln in re.findall(r"case_def_keywords_test\.coco:([0-9]+): error:", output))
                        expected_error_lines = expected_pyright_errors if "--pyright" in checker_args else expected_errors
                        assert error_lines == expected_error_lines, (target_args, checker_args, error_lines, expected_error_lines, output)
            finally:
                shutil.rmtree(case_def_keywords_dir)

        def test_star_imported_builtins_type_check(self):
            # Coconut can't know which built-ins a star import redefines, but type checkers do
            with using_temp_files({
                "star_pkg/__init__.coco": "",
                "star_pkg/own_names.coco": "def \\flatten(xs: list[int]) -> int = sum(xs)\ndef \\scan(x: int) -> int = x + 1\nclass \\multiset:\n    size: int = 1\n",
                "star_pkg/user.coco": """
from .own_names import *
total: int = flatten([1, 2])
two: int = scan(1)
size: int = multiset().size
three: int = reduce((+), [1, 2])
assert (total, two, size, three) == (3, 2, 1, 3)
""",
                "star_pkg/python_user.coco": """
import typing
from itertools import *
counts: typing.Iterator[int] = count()
assert next(counts) == 0 == next(counts) - 1
""",
                "star_pkg/late.coco": """
three: int = reduce((+), [1, 2])
from .missing import *
""",
            }) as temp_dir:
                for target in "3.9", "sys":
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(temp_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", "star_pkg", "--force", "--no-cache", "--target", target] + checker_args,
                            cwd=temp_dir,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        assert retcode == 1 and output.count(": error:") == 1 and "missing" in output.partition(": error:")[-1], (target, checker_args, output)
                call_python(["-c", "import star_pkg.user, star_pkg.python_user; print('<success>')"], cwd=temp_dir, assert_output=True)

        def test_redeclared_builtins_type_check(self):
            redeclared_dir = tempfile.mkdtemp()
            try:
                redeclared_coco = os.path.join(redeclared_dir, "redeclared_test.coco")
                with open(redeclared_coco, "w") as redeclared_file:
                    redeclared_file.write(redeclared_builtins_snip)
                for target_args in (["--target", "3.9"], ["--target", "sys"], ["--target", "sys", "--standalone"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(redeclared_dir, ".mypy_cache")]):
                        stdout, stderr, _ = call_output(
                            ["coconut", redeclared_coco, "--force", "--no-cache", "--run"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        assert "ran" in output, (target_args, checker_args, output)
                        if checker_args == ["--pyright"]:
                            assert "error:" not in output and "warning:" not in output, (target_args, output)
                        else:
                            # (MyPy never allows declaring a name that's been imported, and always gives it the type of the import)
                            assert '"map" already defined' in output and '"count"' not in output, (target_args, output)
            finally:
                shutil.rmtree(redeclared_dir)

        def test_redefined_builtins_type_check(self):
            redefined_dir = tempfile.mkdtemp()
            try:
                redefined_coco = os.path.join(redefined_dir, "redefined_test.coco")
                with open(redefined_coco, "w") as redefined_file:
                    redefined_file.write(redefined_builtins_snip)
                for target_args in (["--target", "3.9"], ["--target", "sys"], ["--target", "sys", "--standalone"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(redefined_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", redefined_coco, "--force", "--no-cache", "--run"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        assert retcode == 0 and "error:" not in output and "warning:" not in output, (target_args, checker_args, output)
            finally:
                shutil.rmtree(redefined_dir)

        def check_data_snip_errors(self, snip):
            """Check that type checkers only give errors on the lines of snip marked ERR, MYPY (for MyPy), or PYRIGHT (for Pyright)."""
            data_snip_dir = tempfile.mkdtemp()
            try:
                data_snip_coco = os.path.join(data_snip_dir, "data_snip_test.coco")
                with open(data_snip_coco, "w") as data_snip_file:
                    data_snip_file.write(snip)

                def marked_lines(marker):
                    return set(i + 1 for i, line in enumerate(snip.splitlines()) if line.endswith("# " + marker))
                for target_args in ([], ["--target", "3.5"], ["--target", "3.9"], ["--target", "sys"]):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(data_snip_dir, ".mypy_cache")]):
                        stdout, stderr, retcode = call_output(
                            ["coconut", data_snip_coco, "--force", "--no-cache"] + target_args + checker_args,
                            color=False,
                        )
                        output = "".join(stdout + stderr)
                        assert not re.search(r"data_snip_test\.coco:[0-9]+: warning:", output), (target_args, checker_args, output)
                        assert not re.search(r"data_snip_test\.py:[0-9]+: (?:error|warning):", output), (target_args, checker_args, output)
                        error_lines = set(int(ln) for ln in re.findall(r"data_snip_test\.coco:([0-9]+): error:", output))
                        expected_error_lines = marked_lines("ERR") | marked_lines("MYPY" if "--mypy" in checker_args else "PYRIGHT")
                        assert error_lines == expected_error_lines, (target_args, checker_args, error_lines, expected_error_lines, output)
            finally:
                shutil.rmtree(data_snip_dir)

        def test_composition_type_check(self):
            # (every function in a composition has to take what the one before it returns, as far as type checkers can tell for
            #  generic and overloaded functions, though MyPy only says which line the composition starts on)
            self.check_data_snip_errors(composition_snip)

        def test_data_ops_type_check(self):
            # (data types replace tuple's +, *, and reversed *, so their own can take and return anything, though MyPy
            #  still checks them against tuple's if there's another base class that they could really not match)
            self.check_data_snip_errors(data_ops_snip)

        def test_data_methods_type_check(self):
            # (the same goes for tuple's other methods that data types can define their own versions of, except that __len__ and
            #  __iter__ still have to work with len and iter)
            self.check_data_snip_errors(data_methods_snip)
            # (matching one from another module to a sequence pattern can't make Pyright get its base classes wrong when it checks
            #  that module after the one that does, so each of these does that to the other, whichever it checks first)
            data_iter_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(data_iter_dir, "src")
                os.mkdir(src_dir)
                for name, snip in (
                    ("__init__", ""),
                    ("some", imported_data_iter_snip.format(name="some", other="more")),
                    ("more", imported_data_iter_snip.format(name="more", other="some")),
                ):
                    with open(os.path.join(src_dir, name + ".coco"), "w") as snip_file:
                        snip_file.write(snip)
                for target in ("sys", "universal"):
                    for checker_args in (["--pyright"], ["--mypy", "--cache-dir", os.path.join(data_iter_dir, ".mypy_cache")]):
                        call(["coconut", src_dir, os.path.join(data_iter_dir, "dest"), "--force", "--no-cache", "--target", target] + checker_args)
            finally:
                shutil.rmtree(data_iter_dir)

    def test_populating_cache_warning_once(self):
        cache_dir = tempfile.mkdtemp()
        try:
            for name in ("first", "second", "third"):
                with open(os.path.join(cache_dir, name + ".coco"), "w") as coco_file:
                    coco_file.write("x = 1 |> (.+1)\n")
            with using_env_vars({incremental_parsing_env_var: "True"}):
                stdout, stderr, retcode = call_output(["coconut", cache_dir, "--force", "--jobs", "0"], color=False)
            output = "".join(stdout + stderr)
            assert retcode == 0, output
            # (compiling a directory with an empty cache shows the warning once, rather than once per file, or
            #  not at all where incremental parsing, which the cache is for, isn't supported, as on Python 3.7)
            from coconut._pyparsing import SUPPORTS_INCREMENTAL
            assert output.count("Populating initial parsing cache") == (1 if SUPPORTS_INCREMENTAL else 0), output
        finally:
            shutil.rmtree(cache_dir)

    def test_silence_warnings(self):
        warn_dir = tempfile.mkdtemp()
        try:
            warn_coco = os.path.join(warn_dir, "silence_warnings_test.coco")
            with open(warn_coco, "w") as warn_file:
                warn_file.write("class A(object):\n    pass\nf = getattr.\n")
            base_cmd = ["coconut", warn_coco, "--force", "--no-cache"]

            def get_output(*extra_args):
                stdout, stderr, retcode = call_output(base_cmd + list(extra_args), color=False)
                assert retcode == 0, (stdout, stderr)
                return "".join(stdout + stderr)

            unsilenced = get_output()
            assert "inheriting from object" in unsilenced, unsilenced
            assert "getattr" in unsilenced, unsilenced
            partly_silenced = get_output("--silence-warnings", "inheriting from")
            assert "inheriting from object" not in partly_silenced, partly_silenced
            assert "getattr" in partly_silenced, partly_silenced
            # only the warning message should be matched, not the code snippet that follows it
            snippet_silenced = get_output("--silence-warnings", "class A")
            assert "inheriting from object" in snippet_silenced, snippet_silenced
            fully_silenced = get_output("--silence-warnings", "object", "--silence-warnings", r"silence_warnings_test\.coco")
            assert "CoconutSyntaxWarning" not in fully_silenced, fully_silenced
        finally:
            shutil.rmtree(warn_dir)

    def test_repeated_warnings(self):
        # only the first few of a file's lambdas with the deprecated -> are shown, though with --strict, they're all errors
        warn_dir = tempfile.mkdtemp()
        try:
            for name, num in (("many", 20), ("four", 4), ("three", 3)):
                with open(os.path.join(warn_dir, name + ".coco"), "w") as warn_file:
                    warn_file.write("".join("f{} = x -> x\n".format(i) for i in range(num)))
            for args in ([], ["--jobs", "0"]):
                stdout, stderr, retcode = call_output(["coconut", warn_dir, "--force", "--no-cache"] + args, color=False)
                assert retcode == 0, (stdout, stderr)
                output = "".join(stdout + stderr)
                assert output.count("'->' for lambdas is deprecated") == 9, output
                assert output.count("CoconutSyntaxWarning") == 11, output
                assert "CoconutSyntaxWarning: found 17 more lambdas with the deprecated '->' in 'many.coco', which 'coconut --format' turns into '=>'" in output, output
                assert "found 1 more lambda with the deprecated '->' in 'four.coco'" in output, output
            silence_args = ["--silence-warnings", "deprecated"]
            stdout, stderr, _ = call_output(["coconut", warn_dir, "--force", "--no-cache"] + silence_args, color=False)
            assert "deprecated" not in "".join(stdout + stderr), (stdout, stderr)
            stdout, stderr, retcode = call_output(["coconut", os.path.join(warn_dir, "many.coco"), "--force", "--no-cache", "--strict"], color=False)
            assert retcode, (stdout, stderr)
            assert "".join(stdout + stderr).count("'->' for lambdas is deprecated") == 20, (stdout, stderr)
        finally:
            shutil.rmtree(warn_dir)

    def test_output_encoding(self):
        # Python writes text to a pipe or a file on Windows in an encoding that doesn't have most characters, which shouldn't be an
        #  error for anything that Coconut writes itself
        run_dir = tempfile.mkdtemp()
        try:
            # (not dict(os.environ, ...), since on Python 2, Coconut's dict's keys() isn't the list that starting a process needs)
            env = os.environ.copy()
            env.update(PYTHONIOENCODING="cp1252", PYTHONUTF8="0")

            def run(args, stdin=b""):
                process = subprocess.Popen([sys.executable, "-m"] + args, cwd=run_dir, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                stdout, stderr = process.communicate(stdin)
                return process.returncode, stdout.decode("cp1252").replace("\r\n", "\n"), stderr.decode("cp1252").replace("\r\n", "\n")

            for name, code in (("a.coco", "x = u'\u2192 \xe9'\n"), ("bad.coco", "x = 1\ny = '\u2192' 1 = 1\n")):
                with univ_open(os.path.join(run_dir, name), "w") as source_file:
                    source_file.write(code)
            retcode, stdout, stderr = run(["coconut", "a.coco", "--display", "--no-write", "--no-cache"])
            assert retcode == 0 and "\\u2192 \xe9'" in stdout, (retcode, stdout[-1000:], stderr)
            # (and --display shows the compiled code whether or not it has changed)
            for _ in range(2):
                retcode, stdout, stderr = run(["coconut", "a.coco", "--display", "--quiet", "--no-cache"])
                assert retcode == 0 and "\\u2192 \xe9'" in stdout and not stderr, (retcode, stdout[-1000:], stderr)
            retcode, stdout, stderr = run(["coconut", "--ai-docs"])
            assert retcode == 0 and stdout and not stderr, (retcode, stderr)
            retcode, stdout, stderr = run(["coconut", "bad.coco", "--no-write", "--no-cache"])
            assert retcode == 1 and "CoconutParseError" in stderr and "y = '?' 1 = 1" in stderr and "report this" not in stderr, (retcode, stdout, stderr)
            if sys.version_info >= (3, 8):
                retcode, stdout, stderr = run(["coconut.lsp", "compile", "a.coco"])
                assert retcode == 0 and "\\u2192 \xe9'" in stdout, (retcode, stdout[-1000:], stderr)
            # (code on standard input is in UTF-8, or what it says it's in, as it is in a file)
            code = "x = u'\u2192\xe9'\r\nassert [ord(c) for c in x] == [0x2192, 0xe9]\r\nprint('ran')\r\n"
            for stdin in (code.encode("utf-8"), b"# coding: latin-1\n" + code.replace("\u2192", "\\u2192").encode("latin-1")):
                retcode, stdout, stderr = run(["coconut"], stdin)
                assert retcode == 0 and stdout == "ran\n", (retcode, stdout, stderr)
        finally:
            shutil.rmtree(run_dir)

    def test_line_endings(self):
        # what a file compiles to is the same on every platform, whatever line endings the file has
        test_dir = tempfile.mkdtemp()
        try:
            compiled = []
            for i, newline in enumerate((b"\n", b"\r\n")):
                src_dir, dest_dir = os.path.join(test_dir, str(i), "src"), os.path.join(test_dir, str(i), "dest")
                os.makedirs(src_dir)
                with open(os.path.join(src_dir, "some_file.coco"), "wb") as opened:
                    opened.write(newline.join((b"def f(x) = x", b"s = \"\"\"a", b"b\"\"\"", b"")))
                call_coconut([src_dir, dest_dir, "--package", "--no-cache"])
                for name in ("some_file.py", "__coconut__.py"):
                    with open(os.path.join(dest_dir, name), "rb") as opened:
                        contents = opened.read()
                    assert b"\r" not in contents, (newline, name)
                    compiled.append(contents)
            assert compiled[:2] == compiled[2:]
        finally:
            shutil.rmtree(test_dir)

    def test_idle_stdin(self):
        # (such as when an editor or another program runs us without closing the standard input that it gives us)
        run_dir = tempfile.mkdtemp()
        try:
            with open(os.path.join(run_dir, "a.coco"), "w") as source_file:
                source_file.write("x = 1\n")
            process = subprocess.Popen([sys.executable, "-m", "coconut", "a.coco"], cwd=run_dir, stdin=subprocess.PIPE)
            for _ in range(1200):
                if process.poll() is not None:
                    break
                time.sleep(0.1)
            exited = process.poll() is not None
            # (which is what it would be waiting for)
            process.stdin.close()
            assert process.wait() == 0
            assert exited
        finally:
            shutil.rmtree(run_dir)

    def test_windows_command_line(self):
        from coconut.command import command, util
        # (a drive isn't where the path ends)
        for path in ("C:\\dir\\a file.py", "D:/dir/a.pyi", "dir/a.py", "/dir/a.py"):
            for column in ("", ":5"):
                match = command.mypy_location_regex.match(path + ":3" + column + ": error: bad  [misc]")
                assert match and match.group("path", "ln", "rest") == (path, "3", ": error: bad  [misc]"), path
        cmd = command.Command()
        old_windows, old_pathsep, old_mypy_path = command.WINDOWS, os.pathsep, os.environ.get("MYPYPATH")
        try:
            command.WINDOWS = True
            for jobs, max_workers in (("sys", None), (4, 4), (100, 61)):
                cmd.jobs = jobs
                assert cmd.get_max_workers() == max_workers, jobs
            os.pathsep = ";"
            os.environ["MYPYPATH"] = "C:\\stubs"
            stubs_dir = util.set_mypy_path(ensure_stubs=False)
            assert os.environ["MYPYPATH"] == stubs_dir + ";C:\\stubs"
            # (the output of what we run, which we then write out again, has \r\n in it)
            util.WINDOWS = True
            stdout, _, retcode = util.call_output([sys.executable, "-c", "import os; os.write(1, b'a\\r\\nb\\r\\n')"])
            assert (stdout, retcode) == ("a\nb\n", 0), stdout
        finally:
            command.WINDOWS = util.WINDOWS = old_windows
            os.pathsep = old_pathsep
            if old_mypy_path is None:
                os.environ.pop("MYPYPATH", None)
            else:
                os.environ["MYPYPATH"] = old_mypy_path

    def test_closed_output(self):
        # when what's reading our output goes away, as in 'coconut ... | head', we stop without saying anything
        run_dir = tempfile.mkdtemp()
        try:
            for name, code in (("a.coco", "x=1\n"), ("b.coco", "y=1\n"), ("bad.coco", "x = = 1\n"), ("own.coco", "raise BrokenPipeError('mine')\n")):
                with open(os.path.join(run_dir, name), "w") as source_file:
                    source_file.write(code)
            for cmd, close_stderr, expected_stderr in (
                (["coconut", "a.coco", "--force", "--no-cache"], False, ""),
                (["coconut", "a.coco", "--and", "b.coco", "--force", "--no-cache"], False, ""),
                (["coconut", ".", "out", "--force", "--no-cache", "--jobs", "2"], True, ""),
                (["coconut", ".", "out", "--force", "--no-cache", "--jobs", "0", "--watch"], True, ""),
                (["coconut", "--display", "a.coco"], False, ""),
                (["coconut", "--ai-docs"], False, ""),
                (["coconut", "bad.coco"], True, ""),
                (["coconut", "-c", "x = = 1"], False, "x = = 1"),
                (["coconut-run", "bad.coco"], True, ""),
                # (while a program that we run gets the error that it would from Python)
                (["coconut-run", "own.coco"], False, "BrokenPipeError: mine" if sys.version_info >= (3, 3) else "mine"),
                ([sys.executable, "-m", "coconut.formatter", "--check", "a.coco", "b.coco"], False, ""),
                ([sys.executable, "-m", "coconut.formatter", "--help"], False, ""),
                ([sys.executable, "-m", "coconut.debugger", "--help"], False, ""),
                ([sys.executable, "-m", "coconut.debugger", "a.coco"], True, ""),
                ([sys.executable, "-m", "coconut.doctest", "-v", "a.coco"], False, ""),
            ) + ((
                ([sys.executable, "-m", "coconut.lsp", "--help"], False, ""),
                ([sys.executable, "-m", "coconut.lsp", "docs", "map"], False, ""),
                ([sys.executable, "-m", "coconut.lsp", "check", "bad.coco"], False, ""),
            ) if sys.version_info >= (3, 8) else ()):
                # (without PYTHONUNBUFFERED, most output only gets written when the program exits)
                env = os.environ.copy()
                env.pop("PYTHONUNBUFFERED", None)
                process = subprocess.Popen(cmd, cwd=run_dir, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT if close_stderr else subprocess.PIPE)
                process.stdin.close()
                process.stdout.close()
                stderr = "" if close_stderr else process.stderr.read().decode("utf-8")
                # (a string, since pytest only shows some of anything else)
                err_msg = " ".join(cmd) + ":\n" + stderr
                assert process.wait() != 0, err_msg
                assert "report this" not in stderr, err_msg
                assert expected_stderr in stderr if expected_stderr else "Error" not in stderr, err_msg
                # (which includes anything that --jobs hasn't compiled yet)
                if "--jobs" in cmd and "2" in cmd:
                    assert not os.path.exists(os.path.join(run_dir, "out", "own.py")), os.listdir(run_dir)
        finally:
            shutil.rmtree(run_dir)

    def test_run_folder_output(self):
        # running a folder compiles and shows its __main__ only once
        # (not importing app/mod.coco, since where there's no __coconut_cache__ (see default_use_cache_dir), that compiles it to the same
        #  place with the options that automatic compilation uses, so that it's then compiled again here)
        with using_temp_files({"app/__main__.coco": "print('ran')\n", "app/mod.coco": "x = 1\n"}) as temp_dir:
            for args, expected_start in (([], "Compil"), ([], "Left unchanged"), (["--force"], "Compil")):
                stdout, stderr, retcode = call_output(["coconut", "app", "--run"] + args, cwd=temp_dir, color=False)
                lines = "".join(stdout).splitlines()
                assert retcode == 0 and lines.pop() == "ran", (stdout, stderr)
                assert len(lines) == (2 if expected_start == "Left unchanged" else 4), (lines, stderr)
                assert all(line.startswith(expected_start) for line in lines), (lines, stderr)

    def test_run_warnings(self):
        sources = {
            ("main.coco",): "import run_warnings_pkg.sub.deep\nfrom run_warnings_mod import f\nimport os\nprint(f(1), run_warnings_pkg.sub.deep.Expected is run_warnings_pkg.Expected)\n",
            ("run_warnings_mod.coco",): "def f(x) = x\ndef g(x) = undefined_in_mod\n",
            ("run_warnings_pkg", "__init__.coco"): "def f(x) = undefined_in_init\n",
            ("run_warnings_pkg", "sibling.coco"): "def f(x) = undefined_in_sibling\n",
            ("run_warnings_pkg", "sub", "__init__.coco"): "def f(x) = undefined_in_sub\n",
            ("run_warnings_pkg", "sub", "deep.coco"): "from ..sibling import f as g\ndef f(x) = undefined_in_deep, g\n",
            ("run_warnings_app", "__main__.coco"): "from app_mod import x\nprint(x)\n",
            ("run_warnings_app", "app_mod.coco"): "x = 1\nx\n",
        }
        pkg_warnings = ["undefined_in_init", "undefined_in_sibling", "undefined_in_sub", "undefined_in_deep"]
        import_cmd = [sys.executable, "-c", (
            "import sys, coconut.api\n"
            "from coconut.terminal import logger\n"
            "sys.path.insert(0, '')\n"
            "import run_warnings_pkg.sub.deep\n"
            "print(logger.quiet)\n"
        )]
        for cmd, expected_warnings, expected_output in (
            # compiling something in order to run it only shows the warnings about its code, and each of them once
            (["coconut-run", "main.coco"], ["unused import 'os'", "undefined_in_mod"] + pkg_warnings, "1 True"),
            (["coconut-run", "run_warnings_app"], ["this statement does nothing"], "1"),
            # (without changing what else gets shown by what's importing it)
            (import_cmd, pkg_warnings, "False"),
            (["coconut-run", "--quiet", "main.coco"], [], "1 True"),
            (["coconut-run", "--silence-warnings", "undefined", "main.coco"], ["unused import 'os'"], "1 True"),
        ):
            run_dir = tempfile.mkdtemp()
            try:
                for path, code in sources.items():
                    path = os.path.join(run_dir, *path)
                    if not os.path.isdir(os.path.dirname(path)):
                        os.makedirs(os.path.dirname(path))
                    with open(path, "w") as source_file:
                        source_file.write(code)
                # (nothing gets compiled again when it hasn't changed since it was last run)
                for warnings in (expected_warnings, []):
                    stdout, stderr, retcode = call_output(cmd, cwd=run_dir, color=False)
                    stdout, stderr = "".join(stdout), "".join(stderr)
                    assert retcode == 0, (cmd, stdout, stderr)
                    assert stdout.strip() == expected_output, (cmd, stdout, stderr)
                    assert stderr.count("Warning: ") == len(warnings), (cmd, warnings, stderr)
                    for warning in warnings:
                        assert warning in stderr, (cmd, warning, stderr)
            finally:
                shutil.rmtree(run_dir)

    def test_site_install(self):
        from coconut.command import command
        from coconut.exceptions import CoconutException
        get_python_lib = command.get_python_lib
        with using_temp_files({"site_dir/other.pth": ""}) as temp_dir:
            site_dir = os.path.join(temp_dir, "site_dir")
            command.get_python_lib = lambda: site_dir
            try:
                command.Command().site_install()
                assert sorted(os.listdir(site_dir)) == ["other.pth", "zcoconut.pth", "zcoconut.start"]
                # (adding a directory does what Python does for the ones that it has when it starts)
                call_python(["-c", "import site, sys; site.addsitedir(" + ascii(site_dir) + "); assert 'coconut.api' in sys.modules"])
                command.Command().site_uninstall()
                assert os.listdir(site_dir) == ["other.pth"]
                with pytest.raises(CoconutException):
                    command.Command().site_uninstall()
            finally:
                command.get_python_lib = get_python_lib

    def test_module_arg_with_auto_compilation(self):
        # what automatic compilation does in the process that runs the module, as with --site-install, has to be the same as what
        #  -m does, without compiling, or warning about, anything twice
        with using_temp_files({
            "site_dir/sitecustomize.py": "import coconut.api\n",
            "module_arg_pkg/__init__.coco": "",
            "module_arg_pkg/__main__.coco": "from .mod import f\nimport module_arg_helper\nprint(f(1), module_arg_helper.f(1))\n",
            "module_arg_pkg/mod.coco": "def f(x) = x\ndef g(x) = undefined_in_mod\n",
            "module_arg_helper.coco": "def f(x) = g(x)\ndef g(x) = undefined_in_helper if x is None else x\n",
            "module_arg_single.coco": "import module_arg_helper\nprint(module_arg_helper.f(1))\nif False: undefined_in_single\n",
        }) as temp_dir:
            python_path = [os.path.join(temp_dir, "site_dir")] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])
            with using_env_vars({"PYTHONPATH": os.pathsep.join(python_path)}):
                for cmd, warnings, output in (
                    (["coconut-run", "-m", "module_arg_pkg"], ["undefined_in_mod", "undefined_in_helper"], "1 1"),
                    (["coconut-run", "-m", "module_arg_pkg"], [], "1 1"),
                    (["coconut", "--target", "sys", "--jobs", "0", "-m", "module_arg_pkg"], ["undefined_in_mod", "undefined_in_helper"], "1 1"),
                    (["coconut-run", "--quiet", "--no-tco", "-m", "module_arg_pkg"], [], "1 1"),
                    (["coconut-run", "--silence-warnings", "helper", "-m", "module_arg_single"], ["undefined_in_single"], "1"),
                ):
                    stdout, stderr, retcode = call_output(cmd, cwd=temp_dir, color=False)
                    stdout, stderr = "".join(stdout), "".join(stderr)
                    assert retcode == 0, (cmd, stdout, stderr)
                    assert stdout.splitlines()[-1] == output, (cmd, stdout, stderr)
                    assert re.findall(r"undefined name '(\w+)'", stderr) == warnings, (cmd, warnings, stdout, stderr)
                    if "--no-tco" in cmd:
                        # (there's no __coconut_cache__ on Python 2)
                        cache_dir = os.path.join(temp_dir, "__coconut_cache__") if PY34 else temp_dir
                        with univ_open(os.path.join(cache_dir, "module_arg_helper.py"), "r") as compiled_file:
                            assert "@_coconut_tco" not in compiled_file.read()
            assert not os.path.exists(os.path.join(temp_dir, "module_arg_pkg", "__coconut_cache__", "mod.py"))

    def test_run_module_arg_turns_on_auto_compilation(self):
        # coconut-run -m always turns on automatic compilation in the process that runs the module, and nothing else there is
        #  different from python -m
        with using_temp_files({
            "site_dir/sitecustomize.py": "import sys\nsys.site_was_customized = True\n",
            "run_module_pkg/__init__.coco": "",
            "run_module_pkg/__main__.py": """from __future__ import print_function
import sys, os
print(__name__, __package__, __file__, sys.argv, sys.path)
print(sys.modules["__main__"].__dict__ is globals(), sys.stdin.read(), sys.flags)
print(os.environ.get("PYTHONPATH"), getattr(sys, "site_was_customized", False), "sitecustomize" in sys.modules)
if "import" in sys.argv:
    import run_module_helper
    print(run_module_helper.f(1))
elif "raise" in sys.argv:
    raise ValueError("raised")
elif "exit" in sys.argv:
    sys.exit(5)
""",
            "run_module_helper.coco": "def f(x) = x |> (.+1)\n",
        }) as temp_dir:
            def run(*cmd):
                process = subprocess.Popen(cmd, cwd=temp_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                stdout, stderr = process.communicate(b"input")
                return stdout.decode("utf-8"), stderr.decode("utf-8"), process.returncode
            # (python -m needs an __init__.py on Python 2)
            call(["coconut", "--quiet", "run_module_pkg"], cwd=temp_dir)
            for python_path in (
                [os.path.join(temp_dir, "site_dir")] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []),
                [os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [],
            ):
                with using_env_vars({"PYTHONPATH": os.pathsep.join(python_path)} if python_path else {}):
                    for arg, retcode in ("nothing", 0), ("raise", 1), ("exit", 5):
                        expected = run(sys.executable, "-m", "run_module_pkg", arg)
                        assert expected[2] == retcode, expected
                        assert run("coconut-run", "-m", "run_module_pkg", arg) == expected
                    stdout, stderr, retcode = run("coconut-run", "-m", "run_module_pkg", "import")
                    assert retcode == 0 and stdout.splitlines()[-1] == "2", (stdout, stderr)
            # (which coconut -m doesn't do, though the module could still import what's already been compiled next to it, as on Python 2)
            for ext in ".py", ".pyc":
                compiled_helper = os.path.join(temp_dir, "run_module_helper" + ext)
                if os.path.exists(compiled_helper):
                    os.remove(compiled_helper)
            stdout, stderr, retcode = run("coconut", "--quiet", "-m", "run_module_pkg", "--argv", "import")
            assert retcode == 1 and "run_module_helper" in stderr.splitlines()[-1], (stdout, stderr)

    def test_cached_parse_errors(self):
        err_dir = tempfile.mkdtemp()
        try:
            err_coco = os.path.join(err_dir, "cached_parse_errors_test.coco")
            with open(err_coco, "w") as err_file:
                err_file.write('x = {\n    "a": 1\n    "b": 2,\n}\n')
            # recompiling using the parsing cache should give the same parse error (rather than, e.g., one that just says what's unexpected)
            errors = []
            for _ in range(3):
                stdout, stderr, retcode = call_output(["coconut", err_coco, "--no-write"], color=False)
                assert retcode == 1, (stdout, stderr)
                output = "".join(stdout + stderr)
                assert "expected ',' between the items of a dict (line 2" in output, output
                errors.append(output[output.index("CoconutParseError:"):])
            assert errors[0] == errors[1] == errors[2], errors
        finally:
            shutil.rmtree(err_dir)

    def test_no_site_packages(self):
        # compiled code should only need a Python, not any of Coconut's dependencies (other than for the
        #  features that are documented as needing a backport), so run some with site-packages left out
        no_site_dir = tempfile.mkdtemp()
        try:
            call_coconut([no_site_packages_coco, no_site_dir, "--strict", "--force"])
            # (a copy of os.environ is a native dict, which is what Python 2's subprocess needs)
            env = os.environ.copy()
            env.pop("PYTHONPATH", None)
            call([sys.executable, "-S", os.path.join(no_site_dir, "no_site_packages.py")], assert_output=True, env=env)
        finally:
            shutil.rmtree(no_site_dir)

    def test_unneeded_packages(self):
        # what's in external_packages should only get imported once it's needed, even if it's installed
        unneeded_dir = tempfile.mkdtemp()
        try:
            with open(os.path.join(unneeded_dir, "unneeded_packages.coco"), "w") as unneeded_file:
                unneeded_file.write(unneeded_packages_snip)
            for args in ([], ["--package"]):
                call_coconut([os.path.join(unneeded_dir, "unneeded_packages.coco"), "--force"] + args)
                call_python(["-c", """
import sys
sys.path.insert(0, sys.argv[1])
before = set(sys.modules)
import unneeded_packages
unneeded_packages.main()
imported = [name for name in sys.argv[2:] if name in sys.modules and name not in before]
assert not imported, imported
                """.strip(), unneeded_dir] + [
                    module for module in get_external_modules()
                    # (below Python 3.8, every program uses these for the Protocols of Coconut's operators)
                    if module not in ("typing", "typing_extensions") or sys.version_info >= (3, 8)
                ], assert_output=True, convert_to_import=False)
        finally:
            shutil.rmtree(unneeded_dir)

    if sys.version_info >= (3, 5):
        def test_zipapp(self):
            zipapp_dir = tempfile.mkdtemp()
            try:
                src_dir = os.path.join(zipapp_dir, "src")
                build_dir = os.path.join(zipapp_dir, "build")
                os.makedirs(os.path.join(src_dir, "zipapp_pkg"))
                with open(os.path.join(src_dir, "zipapp_pkg", "__init__.coco"), "w") as init_file:
                    init_file.write("\n")
                with open(os.path.join(src_dir, "zipapp_pkg", "mod.coco"), "w") as mod_file:
                    mod_file.write("def run() = range(3) |> map$(.*2) |> list\n")
                with open(os.path.join(src_dir, "__main__.coco"), "w") as main_file:
                    main_file.write("from zipapp_pkg.mod import run\nprint(run())\n")
                call(["coconut", src_dir, build_dir, "--force"])
                app_path = os.path.join(zipapp_dir, "app.pyz")
                call([sys.executable, "-m", "zipapp", build_dir, "-o", app_path])
                call([sys.executable, app_path], assert_output="[0, 2, 4]", convert_to_import=False)
            finally:
                shutil.rmtree(zipapp_dir)

    def test_pipe(self):
        call('echo ' + escape(coconut_snip) + "| coconut -s", shell=True, assert_output=True)

    def test_prompt_style(self):
        # editors' interpreter integrations (like sublime-coconut's) read the prompt's style before its first input,
        #  so it has to be the style input will use even though prompt_toolkit is only loaded then
        from coconut.command.util import Prompt
        unloaded_prompt = Prompt()
        loaded_prompt = Prompt()
        loaded_prompt.load()
        assert unloaded_prompt.style == loaded_prompt.style
        unloaded_prompt.set_style("none")
        assert unloaded_prompt.style is None

    def test_prompt_completion(self):
        from coconut.command.util import Prompt, Runner
        from coconut.compiler import Compiler
        comp = Compiler(target="sys")
        runner = Runner(comp)
        runner.run(
            comp.parse_block(prompt_completion_code),
            use_eval=False,
        )
        prompt = Prompt()
        assert prompt.load()
        prompt.set_runner(runner)

        from prompt_toolkit.document import Document
        from prompt_toolkit.completion import CompleteEvent

        def complete(line, more=False):
            completions = prompt.get_completer(more).get_completions(Document(line), CompleteEvent(completion_requested=True))
            return [completion.text for completion in completions]

        # attributes, of names and of their attributes, wherever they are in the line
        for line, attr in [
            ("xs.app", "append"),
            ("xs.", "append"),
            ("print(xs.app", "append"),
            ("range(3)..xs.app", "append"),
            ("obj?.inst", "inst"),
            ("obj.inst.app", "append"),
            ("obj.klass.up", "upper"),
            ("obj.meth", "method"),
            ("obj.pro", "prop"),
            ("obj._pri", "_private"),
            ("obj.slotted.slot.up", "upper"),
            ("Class.meth", "method"),
            ("point.fie", "field_x"),
            ("os.path.joi", "join"),
            ("str.joi", "join"),
        ]:
            assert complete(line)[0] == attr or line.endswith(".") and attr in complete(line), (line, complete(line))
        # names, built-ins, and keywords
        for line, name in [
            ("some_n", "some_name"),
            ("f(some_n", "some_name"),
            ("f..some_n", "some_name"),
            ("isinst", "isinstance"),
            ("takewh", "takewhile"),
            ("addpatt", "addpattern"),
            ("nonloc", "nonlocal"),
            ("_priv", "_private_name"),
            ("_coconut_pip", "_coconut_pipe"),
        ]:
            assert complete(line)[0] == name, (line, complete(line))
        # private names only once an underscore has been typed, and Coconut's own only once they've been started
        assert not any(name.startswith("_") for line in ("", "x = ", "xs.", "obj.") for name in complete(line))
        assert not any(name.startswith("_coconut") for name in complete("_"))
        # nothing whose value isn't known without running code, like properties, __getattr__, and lazy imports
        for line in [
            "f(xs).app",
            "'a'.joi",
            "1.",
            "xs |> .app",
            "undefined.app",
            "obj.prop.up",
            "obj.dynamic.up",
            "unloaded.dum",
        ]:
            assert not complete(line), (line, complete(line))
        assert runner.vars["code_run"] == []
        # indentation, at the start of the lines of a block
        assert complete("", more=True) == ["    "]
        assert complete("      ", more=True) == ["  "]
        assert complete("    xs.app", more=True)[0] == "append"
        assert complete("if xs:\n") == ["    "]
        assert complete("if xs:\n      ") == ["  "]
        # other names in the same input
        assert complete("def f(some_param):\n    some_p")[0] == "some_param"
        assert not complete("some_p")
        # modules, and what's in them if they've already been imported (since importing them can run anything)
        for line, name in [
            ("import collecti", "collections"),
            ("from collecti", "collections"),
            ("import os, collecti", "collections"),
            ("import os.pat", "path"),
            ("from coconut.comma", "command"),
            ("from coconut.command import uti", "util"),
            ("from os import paths", "pathsep"),
            ("from os import (sep, paths", "pathsep"),
            ("from os.path import joi", "join"),
        ]:
            assert complete(line)[0] == name, (line, complete(line))
        for line in ("import nonexistent_module.", "from nonexistent_module import a", "from .a", "import some_n"):
            assert not complete(line), (line, complete(line))

    def test_prompt_editing(self):
        from coconut.command import Command
        command = Command()
        command.setup(target="sys")
        command.prompt.set_input_checkers(command.needs_more_input, command.get_next_indent)
        if not command.prompt.load() or not hasattr(command.prompt.history, "append_string"):
            # (without prompt_toolkit 2, input is prompted for one line at a time instead)
            assert not command.prompt.edits_multiline
            return
        from prompt_toolkit.buffer import Buffer
        from prompt_toolkit.keys import Keys
        from coconut.command.editing import get_key_bindings

        class FakeEvent(object):
            """What the key bindings use of prompt_toolkit's own events."""
            key_processor = None

            def __init__(self, buffer, data="", typed_after=()):
                self.current_buffer = buffer
                self.data = data
                self.key_processor = self
                self.input_queue = typed_after

        class FakeKeyPress(object):
            key = data = "x"

        handlers = dict((binding.keys, binding.handler) for binding in get_key_bindings(command.needs_more_input, command.get_next_indent).bindings)
        submitted = []

        def accept(buffer):
            submitted.append(buffer.text)
            return False

        def enter(buffer, **kwargs):
            handlers[(Keys.Enter,)](FakeEvent(buffer, **kwargs))

        def paste(buffer, code):
            handlers[(Keys.BracketedPaste,)](FakeEvent(buffer, data=code))

        def type_lines(*lines):
            """Type each of the given lines, followed by enter, and get what was submitted, or else what's been entered so far."""
            del submitted[:]
            buffer = Buffer(accept_handler=accept)
            for line in lines:
                assert not submitted, (lines, submitted)
                # ("<" is backspace)
                for char in line:
                    if char == "<":
                        handlers[(Keys.Backspace,)](FakeEvent(buffer))
                    else:
                        buffer.insert_text(char)
                enter(buffer)
            return submitted[0] if submitted else [buffer.text]

        for lines, code in [
            (["x = 1"], "x = 1"),
            # (a blank line's indentation is left out, but not the line, so that enter runs the block again)
            (["def f(x):", "return x", ""], "def f(x):\n    return x\n"),
            (["if x:", "y", ""], "if x:\n    y\n"),
            (["for x in y:", "if x:", "continue", "<z"], "for x in y:\n    if x:\n        continue\nz"),
            (["for x in y:", "if x:", "continue", "z"], ["for x in y:\n    if x:\n        continue\n    z\n    "]),
            (["if x:", "y", "<else:", "z"], ["if x:\n    y\nelse:\n    z\n    "]),
            (["f(", "x,", "<)"], "f(\n    x,\n)"),
            (["x = [", "", "1"], ["x = [\n    \n    1\n    "]),
            (["x = '''a", "", "b'''"], "x = '''a\n\nb'''"),
            (["x ="], "x ="),
        ]:
            entered = type_lines(*lines)
            assert entered == code, (lines, entered)
        # in the middle of the input, enter always starts a new line
        buffer = Buffer(accept_handler=accept)
        buffer.insert_text("f(1)\ng(2)")
        buffer.cursor_position = 4
        del submitted[:]
        enter(buffer)
        assert not submitted
        assert buffer.text == "f(1)\n\ng(2)"
        # code that's pasted without the terminal saying so comes with its own indentation
        buffer = Buffer(accept_handler=accept)
        buffer.insert_text("if x:")
        enter(buffer, typed_after=[FakeKeyPress()])
        assert buffer.text == "if x:\n"
        # one enter runs what's pasted
        for pasted, code in [
            ("def f(x):\r\n    y = x\r\n\r\n    return y", "def f(x):\n    y = x\n\n    return y"),
            ("    if x:\n        y\n\n    z\n", "if x:\n    y\n\nz\n"),
            (">>> if x:\n...     y\n...\n1\n>>> z\n2", "if x:\n    y\n\nz"),
        ]:
            buffer = Buffer(accept_handler=accept)
            del submitted[:]
            paste(buffer, pasted)
            assert not submitted
            enter(buffer)
            assert submitted == [code], (pasted, submitted, buffer.text)

    def test_interpreter_values(self):
        from coconut.command.util import Runner
        from coconut.compiler import Compiler
        comp = Compiler(target="sys")
        runner = Runner(comp)

        def interpret(code):
            old_stdout, sys.stdout = sys.stdout, LoggingStringIO(sys.stdout)
            try:
                runner.run(comp.parse_block(code), use_eval=None)
                return sys.stdout.getvalue()
            finally:
                sys.stdout = old_stdout

        # expressions, including ones that compile to several statements, show their value
        for code, value in [
            # (Python 2 uses its own repr for what's in a tuple)
            ("(1, 'a')", "(1, u'a')" if PY2 else "(1, 'a')"),
            ("(1, 'a') matches (int(), str())", "True"),
            ("[x for x in range(5) if x matches 1 or x matches 3]", "[1, 3]"),
            ("a + 1 where:\n    a = 2", "3"),
            ("x = 1; x + 1", "2"),
        ]:
            shown = interpret(code)
            assert shown == value + "\n", (code, shown)
        # everything else, and None, doesn't
        for code in [
            "x = 1",
            "None",
            "def f(x: int) -> int = x",
            "match def f(1) = 1",
            "case def f:\n    case(1) = 2",
            "data A(x)",
            "union B:\n    data C(x)\n    data D",
            "class E:\n    '''a docstring'''",
            "@property\ndef f(self) = 1",
        ]:
            shown = interpret(code)
            assert not shown, (code, shown)
        if not PY2:
            # (as in Python's interpreter, without escapes, and with _ as the last value)
            assert interpret("'\xe9'") == "'\xe9'\n"
            assert interpret("_ + 'a'") == "'\xe9a'\n"
            import builtins
            del builtins._
        if PY38:
            # await can be used outside of a function, with everything in the same event loop
            interpret("import asyncio\nasync def add1(x) = x + 1\nasync def start(x) = asyncio.create_task(add1(x))")
            assert interpret("await add1(1)") == "2\n"
            interpret("task = await start(2)")
            assert interpret("await task") == "3\n"
            assert interpret("[await add1(x) for x in range(2)]") == "[1, 2]\n"
            assert interpret("x = await add1(5)\nx |> add1 |> await") == "7\n"
            assert interpret("match 1 in await add1(0):\n    print('matched')") == "matched\n"
            # (errors are shown, without stopping the interpreter)
            assert interpret("1 / await add1(-1)") == ""
            # (while the user can still run their own)
            assert interpret("asyncio.run(add1(1))") == "2\n"
            del builtins._

    def test_highlighter(self):
        from pygments.lexers import Python3Lexer
        from pygments.token import Name, Keyword, Error, Number, Operator, String
        from coconut.constants import reserved_vars
        from coconut.highlighter import CoconutLexer

        def get_tokens(code):
            tokens = list(CoconutLexer().get_tokens(code))
            assert "".join(text for _, text in tokens) == code + "\n", tokens
            assert not [text for kind, text in tokens if kind is Error], tokens
            return tokens

        for code, class_names, keywords in [
            ("data Point(x)", ["Point"], ["data"]),
            ("match data Point(x)", ["Point"], ["match", "data"]),
            (">>> data Point(x)", ["Point"], ["data"]),
            ("union Shape:\n    data Circle(r)\n    data Empty", ["Shape", "Circle", "Empty"], ["union", "data", "data"]),
            ("data Node[T](x: T) from Tree", ["Node"], ["data", "from"]),
            ("class final C(A)", ["C"], ["class", "final"]),
            ("data final P(x)\nunion final U:", ["P", "U"], ["data", "final", "union", "final"]),
            ("data \\data(x)", ["data"], ["data"]),
            # (data and union can also be variables or attributes)
            ("x = data\nprint(x)", [], []),
            ("x = data + 1", [], []),
            ("x = data if data else union", [], ["if", "else"]),
            ("x.data = x.match", [], []),
            ("f'{xs |> map$(f) |> list ?? 1 `op` 2:>10} {x!r} {y=}'", [], []),
            ("operator !!\nx !! y", [], ["operator"]),
            # where the other soft keywords are keywords
            ("match [x, 1] in y:", [], ["match"]),
            ("match x:\n    case (x, 1):\n    case -1:\n    case ==y:\n    case _:", [], ["match", "case", "case", "case", "case"]),
            ("yield match async def f(x) = x", [], ["yield", "match", "async", "def"]),
            ("case def f:\n    type(x: int) -> str\n    case(x) = x", [], ["case", "def", "type", "case"]),
            ("case(_, '(') = f(x)", [], ["case"]),
            ("addpattern def f(x) = x\nrecursive copyclosure def g(x) = x", [], ["addpattern", "def", "recursive", "copyclosure", "def"]),
            ("[x match for Some(x) in xs]\nmatch for Some(x) in xs:", [], ["match", "for", "match", "for"]),
            ("match with f() as Some(x):\n    async match with y as z:\n    match async with y as z:", [], ["match", "with", "as", "async", "match", "with", "as", "match", "async", "with", "as"]),
            ("x where:\n    x = y", [], ["where"]),
            ("x = where:\n    y", [], ["where"]),
            ("if x matches [1, *y] then y else x", [], ["if", "matches", "then", "else"]),
            ("x matches `. > 2`\nmatches `f` x", [], ["matches"]),
            ("f = (. matches int())\nx `. not matches 1`\n(.matches)", [], ["matches", "matches"]),
            ("match x:\n    case `. > 2`:\n    case `f` y = 1\ncase `f` x\ncase `f` y == 1", [], ["match", "case", "case"]),
            ("type X = int\n:type (+)\ntype int? |> print", [], ["type", ":type", "type"]),
            ("final x = 1", [], ["final"]),
            ("\u03bb x: x", [], ["\u03bb"]),
        ]:
            tokens = get_tokens(code)
            assert [text for kind, text in tokens if kind is Name.Class] == class_names, tokens
            assert [text for kind, text in tokens if kind in Keyword and text.strip()] == keywords, tokens
        # where they're names
        for name in reserved_vars[:-1]:
            for code in (
                "{0} = 1", "x = {0}\nprint(x)", "x = {0} + 1", "{0} - x", "f({0}, x={0})", "f({0}=x)", "{0}(x)", "{0}[x]", "{0}.x", "x.{0}", "\\{0} = 1",
                "x is {0} is y", "{0} |> f", "def f({0}, x: int={0}):", "\\f({0}: int)", "x[{0}:]", "x in {0}:", "{{x: {0}}}", "x `{0}` y", "{0} matches", "f'{{{0}}}'",
            ):
                tokens = get_tokens(code.format(name))
                assert not [text for kind, text in tokens if kind in Keyword and text.strip(":") == name], tokens
        for code, functions in [
            ("def f(x: int) -> int = x", ["f"]),
            ("def f[T](x: T): pass", ["f"]),
            ("case def f:", ["f"]),
            ("def final f(x) = x", ["f"]),
            ("def \\path(x) = x", ["path"]),
            ("def A.f(self) = self", ["f"]),
            ("def x `plus` y = x", ["plus"]),
            ("def (x: int) `plus` (y) = x", ["plus"]),
            ("def `chirp` = 1", ["chirp"]),
            ("def self + other = other", []),
            ("def x <+> y = x", []),
            ("def x => x", []),
            ("async def x => x", []),
            ("def (x) => x", []),
        ]:
            tokens = get_tokens(code)
            assert [text for kind, text in tokens if kind is Name.Function] == functions, tokens
        assert (Name.Builtin, "type") in get_tokens("type(x)")
        for code in ("x.count", "x.type", "x.ValueError"):
            assert get_tokens(code)[2][0] is Name, code
        for kind, texts in [
            (Number, ["1e-10", "3.14e-10i", "1.", "1.5", ".5", "0xFF", "0B1", "12_000", "3j", "1.i", "1.e5"]),
            (Operator, ["**", "<=", "-=", ">>=", "|>", "|?>=", "..>", "??=", "::", "->", "...", "<+>", ">>>=", "\u2207"]),
        ]:
            for text in texts:
                assert [found for found, part in get_tokens("x + " + text + " y") if part == text and found in kind], text
        for op in (".+.", "<+>"):
            assert (Operator, op) in get_tokens("({0}) = f".format(op))
        assert (Operator, ".>") not in get_tokens("(.> 1)")
        assert [text for _, text in get_tokens("1..2") if text.strip()] == ["1", "..", "2"]
        # (what's after each of these has to be code again)
        for string in (
            'd"a"', 'dr"a\\""', 'df"a"', "Rfd'''a'''", 'bd"a"', 'd"""\n  a"b\\"""\n"""', "r'''\\u'\\''''", r"b'\''", 'f"a"', "''", 't"a{{}}"',
        ):
            tokens = get_tokens("x = " + string + " + y")
            start = [text for _, text in tokens].index("=") + 2
            assert all(kind in String for kind, _ in tokens[start:-5]), tokens
            assert tokens[-4][0] is Operator and tokens[-2] == (Name, "y"), tokens
        # (highlighting Coconut mustn't change how Python is highlighted)
        assert (Name, "data") in Python3Lexer().get_tokens("data = 1")

    def test_code_interact(self):
        call(["coconut", "-s", "-c", coconut_snip, "--interact"], assert_output=True, assert_output_only_at_end=False)

    # (on Python 2, the interpreter is set up before its prompt comes up, and there are no pseudo-terminals for pexpect to use on Windows)
    if not WINDOWS and not PY2:
        def test_interpreter_input_before_setup(self):
            temp_dir = tempfile.mkdtemp()
            try:
                # the prompt comes up while the compiler is still being imported (in the background),
                #  and what's typed before it has been runs once it has been
                p, go = spawn_interpreter(temp_dir, hold_module="coconut.compiler.compiler")
                pexpect(p, ">>>")
                p.sendline("def sq(x) = x**2")
                p.sendline("process_map(sq, range(4)) |> list |> print")
                p.sendline("data Point(x, y)")
                p.sendline('import pickle; print("pickled:", pickle.loads(pickle.dumps((Point(1, 2), sq, fmap))) == (Point(1, 2), sq, fmap))')
                go()
                pexpect(p, r"\[0, 1, 4, 9\]")
                pexpect(p, "pickled: True")
                p.sendline("exit()")
                assert interpreter_exit_status(p) == 0
            finally:
                shutil.rmtree(temp_dir)

        def test_interpreter_eof_before_setup(self):
            temp_dir = tempfile.mkdtemp()
            try:
                # exiting doesn't wait for the interpreter to finish setting up (which here it never would)
                p, go = spawn_interpreter(temp_dir, hold_module="coconut.compiler.compiler")
                pexpect(p, ">>>")
                p.sendeof()
                assert interpreter_exit_status(p) == 0
                assert "Traceback" not in p.before, p.before
            finally:
                shutil.rmtree(temp_dir)

        def test_interpreter_interrupt_before_setup(self):
            import signal
            import time
            temp_dir = tempfile.mkdtemp()
            try:
                # a KeyboardInterrupt while input waits for the interpreter to finish setting up drops that input and
                #  leaves it setting up, and the next input waits for it again (which on Python 3.9 to 3.12 it didn't
                #  when it joined the thread setting it up, which those mark as finished when a join is interrupted)
                p, go = spawn_interpreter(temp_dir, hold_module="coconut.compiler.compiler")
                pexpect(p, ">>>")
                p.sendline("print(6 * 7)")
                time.sleep(1)
                p.kill(signal.SIGINT)
                pexpect(p, "KeyboardInterrupt")
                pexpect(p, ">>>")
                p.sendline("print(42 * 101)")
                time.sleep(1)
                go()
                pexpect(p, "4242")
                p.sendline("exit()")
                assert interpreter_exit_status(p) == 0
                assert "Traceback" not in p.before, p.before
            finally:
                shutil.rmtree(temp_dir)

        def test_interpreter_input_before_start(self):
            temp_dir = tempfile.mkdtemp()
            try:
                # what's typed into the terminal before the interpreter starts is input at its prompt, not piped input
                p, go = spawn_interpreter(temp_dir, hold_module="coconut.command.command")
                p.sendline("print(42 * 101)")
                go()
                pexpect(p, ">>>")
                pexpect(p, "4242")
                p.sendline("exit()")
                assert interpreter_exit_status(p) == 0
            finally:
                shutil.rmtree(temp_dir)

        def test_interpreter_completion(self):
            from coconut.command.util import Prompt
            prompt = Prompt()
            if prompt.load() and prompt.style is not None:
                temp_dir = tempfile.mkdtemp()
                try:
                    p, go = spawn_interpreter(temp_dir)
                    pexpect(p, ">>>")
                    # (once something has been run, everything has been set up)
                    p.sendline("xs = [42 * 101]; print(xs)")
                    pexpect(p, r"\[4242\]")
                    pexpect(p, ">>>")
                    # tab completes attributes and names (once it's shown up, since typing more first gives up on it)
                    p.send("xs.appe\t")
                    pexpect(p, "nd")
                    p.sendline("(42 * 102)")
                    pexpect(p, ">>>")
                    p.send("print(collectb\t")
                    pexpect(p, "y")
                    p.sendline("(type, xs)[int])")
                    pexpect(p, r"\[4242, 4284\]")
                    p.sendline("exit()")
                    assert interpreter_exit_status(p) == 0
                finally:
                    shutil.rmtree(temp_dir)

        def test_interpreter_session(self):
            from coconut.command.util import Prompt
            prompt = Prompt()
            uses_prompt_toolkit = prompt.load() and prompt.style is not None
            temp_dir = tempfile.mkdtemp()
            try:
                p, go = spawn_interpreter(temp_dir)
                pexpect(p, ">>>")
                p.sendline("print(42 * 101)")
                pexpect(p, "4242")
                pexpect(p, ">>>")
                # (whether or not the prompt has already indented the next line)
                p.sendline("def f(x):")
                p.sendline("    return x / 0")
                p.sendline("")
                p.sendline("print(42 * 102)")
                pexpect(p, "4284")
                pexpect(p, ">>>")
                # tracebacks show each line of the input once, with its own number, and nothing from the header
                p.sendline("[1] |> fmap$(f) |> print")
                pexpect(p, "Traceback")
                pexpect(p, "ZeroDivisionError")
                traceback = re.sub(r"\x1b\[\d*m", "", p.before).replace("\r\n", "\n")
                assert 'File "<coconut-input-2>", line 2, in f\n    ' in traceback, traceback
                assert traceback.count("return x / 0") == 1, traceback
                assert "header" not in traceback and "<string>" not in traceback, traceback
                pexpect(p, ">>>")
                if sys.version_info >= (3, 8):
                    # (without a --target)
                    p.sendline("import asyncio; await asyncio.sleep(0, 42 * 103)")
                    pexpect(p, "4326")
                    pexpect(p, ">>>")
                if uses_prompt_toolkit:
                    p.send("\x1b[200~def g(x):\r    y = x * 104\r\r    return y\r\rprint(g(42))\x1b[201~\r")
                    pexpect(p, "4368")
                    pexpect(p, ">>>")
                # exit can be redefined, but otherwise doesn't need parentheses
                p.sendline("exit = 42 * 105")
                p.sendline("exit")
                pexpect(p, "4410")
                pexpect(p, ">>>")
                p.sendline("del exit")
                p.sendline("exit")
                assert interpreter_exit_status(p) == 0
                if uses_prompt_toolkit:
                    # everything that was entered at once is one entry in the history
                    with univ_open(os.path.join(temp_dir, ".coconut_history"), "r") as opened:
                        history = opened.read()
                    assert "\n+def g(x):\n+    y = x * 104\n+\n+    return y\n+\n+print(g(42))\n" in history, history
                    block = history[history.index("+def f(x):"):]
                    assert "return x / 0" in block[:block.index("\n\n")], history
            finally:
                shutil.rmtree(temp_dir)

        def test_interpreter_setup_errors(self):
            from coconut.command.util import Prompt
            prompt = Prompt()
            uses_prompt_toolkit = prompt.load() and prompt.style is not None
            temp_dir = tempfile.mkdtemp()
            try:
                # an error setting up the compiler is reported, and exits, once there's input
                p, go = spawn_interpreter(temp_dir, fail_module="coconut.compiler.compiler")
                pexpect(p, ">>>")
                p.sendline("print(42 * 101)")
                pexpect(p, "RuntimeError: importing coconut.compiler.compiler failed for this test")
                pexpect(p, "Coconut exiting with error: RuntimeError")
                assert interpreter_exit_status(p) == 1
                # an error running the header is reported as when the prompt runs into it, completing the first input
                #  (going on without prompt_toolkit), or else as when the first input runs into it
                p, go = spawn_interpreter(temp_dir, fail_module="coconut.__coconut__")
                pexpect(p, ">>>")
                p.sendline("print(42 * 101)")
                pexpect(p, "RuntimeError: importing coconut.__coconut__ failed for this test")
                if uses_prompt_toolkit:
                    pexpect(p, "switching to --style none")
                    pexpect(p, "4242")
                    p.sendline("exit()")
                    assert interpreter_exit_status(p) == 0
                else:
                    pexpect(p, "Coconut exiting with error: RuntimeError")
                    assert interpreter_exit_status(p) == 1
            finally:
                shutil.rmtree(temp_dir)

    if not PY2 and int(pytest.__version__.split(".")[0]) >= 7:
        def test_pytest_plugin(self):
            plugin_dir = tempfile.mkdtemp()
            try:
                with open(os.path.join(plugin_dir, "plugin_helpers.coco"), "w") as helper_file:
                    helper_file.write(
                        "def double(x) = x * 2\n"
                        "def area(shape) = match shape:\n"
                        "    case (w, h) = w * h\n"
                        "def total_area(shapes) = (\n"
                        "    shapes\n"
                        "    |> map$(area)\n"
                        "    |> sum\n"
                        ")\n"
                    )
                with open(os.path.join(plugin_dir, "test_plugin_example.coco"), "w") as test_file:
                    test_file.write(
                        "from plugin_helpers import double, total_area\n"
                        "def test_double():\n"
                        "    assert range(3) |> map$(double) |> list == [0, 2, 4]\n"
                        "def test_fails():\n"
                        "    assert double(2) == 5\n"
                        "def test_no_match():\n"
                        "    shapes = [(1, 2), 3]\n"
                        "    shapes |> total_area |> print\n"
                    )
                with open(os.path.join(plugin_dir, "test_plugin_import.coco"), "w") as test_file:
                    test_file.write("x = 1\nimport nonexistent_module\n")
                with open(os.path.join(plugin_dir, "plugin_doctests.coco"), "w") as doctest_file:
                    doctest_file.write(
                        '''"""Docs.\n\n>>> 2 |> double\n4\n"""\nfrom plugin_helpers import double\n'''
                        '''case def fact:\n    """Get the factorial.\n\n    >>> 3 |> fact\n    7\n    """\n    case(0) = 1\n    case(n) = n * fact(n - 1)\n'''
                    )
                os.mkdir(os.path.join(plugin_dir, "test_plugin_pkg"))
                for name, code in (
                    ("__init__.coco", ""),
                    ("helper.coco", "def unused(x) = missing\ndef same(x) = x\n"),
                    ("test_in_pkg.coco", "from test_plugin_pkg.helper import same\ndef test_in_pkg():\n    x = 1\n    x\n    assert same(x) == 1\n"),
                    ("docs.coco", '"""Docs.\n\n>>> 2 |> same |> twice\n5\n"""\nfrom .helper import same\ndef twice(x) = same(x) * 2\n'),
                ):
                    with open(os.path.join(plugin_dir, "test_plugin_pkg", name), "w") as pkg_file:
                        pkg_file.write(code)
                # (Coconut's own files should never be collected)
                with open(os.path.join(plugin_dir, "__coconut__.py"), "w") as header_file:
                    header_file.write("raise RuntimeError('collected')\n")
                # (failures show the Coconut source, without any of the code that Coconut generated)
                for extra_args, expect_retcode, expect_output in (
                    (["test_plugin_example.coco"], 1, (
                        "\n    def test_fails():\n>       assert double(2) == 5\nE       ",
                        "assert 4 == 5\n",
                        "\ntest_plugin_example.coco:5: AssertionError\n",
                        "\n        shapes = [(1, 2), 3]\n>       shapes |> total_area |> print\n\ntest_plugin_example.coco:8: \n",
                        # (older Pythons only know that it's in this statement, not which of its lines it's on)
                        "\nplugin_helpers.coco:7: in total_area\n    |> sum\n" if CPYTHON and sys.version_info >= (3, 8) else ": in total_area\n    |> ",
                        "\nshape = 3\n\n>   def area(shape) = match shape:\nE   ",
                        "MatchError: pattern-matching failed for 'def area(shape) = match shape:' in 3\nE     the value is an int, but the pattern needs a sequence\n\nplugin_helpers.coco:2: MatchError\n",
                        "\nFAILED test_plugin_example.coco::test_fails - ",
                        "2 failed, 1 passed",
                    )),
                    (["test_plugin_example.coco::test_fails", "--tb=line"], 1, ("test_plugin_example.coco:5: ", "1 failed")),
                    # (what compiling the tests, and what they import, gives warnings about is only in the first run's summary)
                    (["test_plugin_pkg"], 0, (
                        "\ntest_plugin_pkg/helper.coco:1\n",
                        "helper.coco:1: SyntaxWarning: found undefined name 'missing' (",
                        "\ntest_plugin_pkg/test_in_pkg.coco:4\n",
                        "test_in_pkg.coco:4: SyntaxWarning: this statement does nothing",
                        "1 passed, 2 warnings",
                    )),
                    (["test_plugin_pkg"], 0, ("1 passed in ",)),
                    (["test_plugin_import.coco"], 2, ("\ntest_plugin_import.coco:2: in <module>\n    import nonexistent_module\n",)),
                    # (without --doctest-modules, only test files are collected)
                    (["--collect-only", "--ignore=test_plugin_import.coco", "--ignore=test_plugin_pkg"], 0, ("3 tests collected",)),
                    (["--doctest-modules", "--ignore=test_plugin_import.coco", "--ignore=test_plugin_pkg", "-k", "not test_fails and not test_no_match"], 1, (
                        ">>> 3 |> fact\nExpected:\n    7\nGot:\n    6\n\n",
                        "plugin_doctests.coco:10: DocTestFailure\n",
                        "\nFAILED plugin_doctests.coco::plugin_doctests.fact",
                        "1 failed, 2 passed",
                    )),
                    # (given just files, runs coconut.doctest)
                    ("plugin_doctests.coco", 1, (
                        "plugin_doctests.coco\", line 10, in plugin_doctests.fact\nFailed example:\n    3 |> fact\nExpected:\n    7\nGot:\n    6\n",
                    )),
                    # (as part of their package, for the sake of relative imports)
                    (os.path.join("test_plugin_pkg", "docs.coco"), 1, (
                        "docs.coco\", line 3, in test_plugin_pkg.docs\nFailed example:\n    2 |> same |> twice\nExpected:\n    5\nGot:\n    4\n",
                    )),
                ):
                    stdout, stderr, retcode = call_output(
                        [sys.executable, "-m"] + (
                            ["coconut.doctest", extra_args] if not isinstance(extra_args, list)
                            else ["pytest", "-p", "coconut.pytest_plugin", "-p", "no:cacheprovider"] + extra_args
                        ),
                        color=False,
                        cwd=plugin_dir,
                    )
                    output = stdout.replace("\r\n", "\n").replace(os.sep, "/")
                    assert retcode == expect_retcode, (retcode, stdout, stderr)
                    for expected in expect_output:
                        assert expected in output, "{expected!r} not in:\n{output}".format(expected=expected, output=output)
                    assert "_coconut" not in output, output
            finally:
                shutil.rmtree(plugin_dir)

        def test_pytest_plugin_mixed(self):
            # in a package that's only partly in Coconut
            pytest_args = [sys.executable, "-m", "pytest", "-p", "coconut.pytest_plugin", "-p", "no:cacheprovider"]
            with using_temp_files({
                "mixed_pkg/__init__.py": "from mixed_pkg.a import double\n",
                "mixed_pkg/a.coco": "from .sub.b import id_\ndef double(x) = x * 2 |> id_\n",
                "mixed_pkg/sub/__init__.coco": "",
                "mixed_pkg/sub/b.coco": "def id_(x) = x\n",
                "test_mixed.py": "from mixed_pkg import double\ndef test_double():\n    assert double(2) == 4\n",
            }) as temp_dir:
                def run_pytest(expect_retcode, *args):
                    stdout, _, retcode = call_output(pytest_args + list(args), color=False, cwd=temp_dir)
                    assert retcode == expect_retcode, stdout
                    return stdout.replace("\r\n", "\n")

                def read_compiled():
                    compiled = {}
                    for path in ("a.py", "sub/b.py", "__coconut__.py", "sub/__coconut__.py"):
                        with univ_open(os.path.join(temp_dir, "mixed_pkg", *path.split("/")), "r") as opened:
                            compiled[path] = opened.read()
                    return compiled

                def write(path, code):
                    with univ_open(os.path.join(temp_dir, "mixed_pkg", *path.split("/")), "w") as opened:
                        opened.write(code)

                # the plugin compiles in-place, so it leaves what the coconut command compiled there how it is
                for args in (["--target", "3.7"], ["--strict"], []):
                    call(["coconut", "mixed_pkg"] + args, cwd=temp_dir)
                    compiled = read_compiled()
                    run_pytest(0)
                    assert read_compiled() == compiled, args
                    #  and compiles whatever's changed since then the same way
                    write("a.coco", "from .sub.b import id_\ndef double(x) = x |> id_ |> (.*2)\n")
                    run_pytest(0)
                    recompiled = read_compiled()
                    assert recompiled["a.py"] != compiled["a.py"], args
                    call(["coconut", "mixed_pkg"] + args, cwd=temp_dir)
                    assert read_compiled() == recompiled, args
                    write("a.coco", "from .sub.b import id_\ndef double(x) = x * 2 |> id_\n")

                # warnings say which file they're about, whichever folder of the package it's in
                write("sub/b.coco", "def id_(x) = x\ndef unused(x) = missing\n")
                assert "\nmixed_pkg/sub/b.coco:2\n" in run_pytest(0).replace(os.sep, "/")

                # as in Python, when the filters for warnings make them errors, they're syntax errors, every time that it's imported
                write("sub/b.coco", "def id_(x) = x\ndef still_unused(x) = missing\n")
                for _ in range(2):
                    output = run_pytest(2, "-W", "error::SyntaxWarning").replace(os.sep, "/")
                    assert "mixed_pkg/sub/b.coco\", line 2\n" in output, output
                    assert "SyntaxError: found undefined name 'missing'" in output, output
                    # (where a Python test file that imports Coconut code gets an error from is shown in terms of the source too)
                    #  (without how it was imported)
                    assert "\nmixed_pkg/a.coco:1: in <module>\n    from .sub.b import id_\nE  " in output and "importlib" not in output, output

                # Coconut's own functions aren't in tracebacks, so it's the function that called one that's shown in full
                write("sub/b.coco", "def id_(x) = (raise)(ValueError(x))\n")
                output = run_pytest(1).replace(os.sep, "/")
                assert "\nx = 4\n\n>   def id_(x) = (raise)(ValueError(x))\nE   ValueError: 4\n\nmixed_pkg/sub/b.coco:1: ValueError\n" in output, output
                assert "__coconut__" not in output, output

        def test_pytest_plugin_fixtures(self):
            # conftest.py (which can use Coconut modules, compiled in-place like any others) and fixtures that can't be found
            with using_temp_files({
                "conftest.py": "import pytest\nfrom fix_mod import double\n@pytest.fixture\ndef four():\n    return double(2)\n",
                "fix_mod.coco": "def double(x) = x * 2\n",
                "test_fix.coco": (
                    "import pytest\n@pytest.fixture\ndef lost(nope) = 1\n\ndef test_four(four) =\n    (assert)(four == 4)\n\n"
                    + "@pytest.mark.parametrize('x', [\n    1 |> (.+1),\n])\ndef test_lost(x, lost):\n    assert x == lost\n"
                ),
            }) as temp_dir:
                stdout, _, retcode = call_output(
                    [sys.executable, "-m", "pytest", "-p", "coconut.pytest_plugin", "-p", "no:cacheprovider"],
                    color=False,
                    cwd=temp_dir,
                    env=dict(os.environ, PYTHONPATH=os.pathsep.join([temp_dir] + os.environ.get("PYTHONPATH", "").split(os.pathsep))),
                )
                assert retcode == 1 and "1 passed, 1 error" in stdout, stdout
                assert "__coconut_cache__" not in os.listdir(temp_dir), os.listdir(temp_dir)
                assert os.path.exists(os.path.join(temp_dir, "fix_mod.py")), os.listdir(temp_dir)
                lines = stdout.replace("\r\n", "\n").splitlines()
                start = [i for i, line in enumerate(lines) if line.startswith("file ")][0]
                expected = [
                    "file {path}, line 8",
                    "  @pytest.mark.parametrize('x', [",
                    "      1 |> (.+1),",
                    "  ])",
                    "  def test_lost(x, lost):",
                    "file {path}, line 2",
                    "  @pytest.fixture",
                    "  def lost(nope) = 1",
                    "E       fixture 'nope' not found",
                ]
                # (the working directory is always the real path, except on Windows)
                test_path = os.path.join(temp_dir if WINDOWS else os.path.realpath(temp_dir), "test_fix.coco")
                assert lines[start:start + len(expected)] == [line.format(path=test_path) for line in expected], stdout
                assert test_path + ":2" in lines, stdout

                # errors importing the conftest.py are shown in terms of the source too
                for code, expected in (
                    ("import nope\ndef double(x) = x * 2\n", "fix_mod.coco:1: in <module>\n    import nope\nE   ModuleNotFoundError: No module named 'nope'\n"),
                    ("x = (1\n", "conftest.py:2: in <module>\n    from fix_mod import double\nE     File \"{path}\", line 1\n".format(
                        # (which, unlike pytest's own paths, is the real path on Windows too)
                        path=os.path.join(os.path.realpath(temp_dir), "fix_mod.coco"),
                    )),
                ):
                    with univ_open(os.path.join(temp_dir, "fix_mod.coco"), "w") as opened:
                        opened.write(code)
                    _, stderr, retcode = call_output(
                        [sys.executable, "-m", "pytest", "-p", "coconut.pytest_plugin", "-p", "no:cacheprovider"],
                        color=False,
                        cwd=temp_dir,
                        env=dict(os.environ, PYTHONPATH=os.pathsep.join([temp_dir] + os.environ.get("PYTHONPATH", "").split(os.pathsep))),
                    )
                    output = stderr.replace("\r\n", "\n")
                    assert retcode == 4 and "ImportError while loading conftest" in output and expected in output, output

    if LSP:
        def test_lsp(self):
            import json
            import subprocess
            import threading
            try:
                import queue
            except ImportError:
                import Queue as queue  # type: ignore

            # how long to wait for any single response from the server before failing
            lsp_timeout = 300

            proc = subprocess.Popen(["coconut", "--lsp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            next_id = [0]
            messages = queue.Queue()

            def send(msg):
                data = json.dumps(msg).encode("utf-8")
                proc.stdin.write(("Content-Length: %d\r\n\r\n" % len(data)).encode("ascii") + data)
                proc.stdin.flush()

            def read_messages():
                # read messages on a separate thread so that a server that stops
                #  responding fails the test rather than hanging it
                try:
                    while True:
                        headers = {}
                        while True:
                            line = proc.stdout.readline()
                            if not line:
                                return  # server exited
                            line = line.decode("ascii").strip()
                            if not line:
                                break
                            key, val = line.split(":", 1)
                            headers[key.strip().lower()] = val.strip()
                        messages.put(json.loads(proc.stdout.read(int(headers["content-length"]))))
                finally:
                    messages.put(None)
            reader = threading.Thread(target=read_messages)
            reader.daemon = True
            reader.start()

            def wait_for(pred):
                while True:
                    try:
                        msg = messages.get(timeout=lsp_timeout)
                    except queue.Empty:
                        raise AssertionError("timed out waiting for the language server to respond")
                    if msg is None:
                        raise AssertionError("language server exited unexpectedly:\n" + proc.stderr.read().decode("utf-8", "replace"))
                    if pred(msg):
                        return msg

            def request(method, params):
                next_id[0] += 1
                req_id = next_id[0]
                send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
                return wait_for(lambda msg: msg.get("id") == req_id and "method" not in msg)["result"]

            def notify(method, params):
                send({"jsonrpc": "2.0", "method": method, "params": params})

            try:
                uri = "file:///lsp_test.coco"
                src = "import json\n\ndata Point(x, y)\n\ndef total(ps) =\n    ps |> map$(p => p.x + p.y) |> sum\n\nresult = total([Point(1, 2)])\nencoded = json.dumps(result)\n"
                capabilities = request("initialize", {"processId": None, "rootUri": None, "capabilities": {}})["capabilities"]
                for capability in ("hoverProvider", "definitionProvider", "completionProvider", "documentSymbolProvider", "referencesProvider", "documentHighlightProvider", "signatureHelpProvider", "renameProvider", "workspaceSymbolProvider", "typeDefinitionProvider", "codeActionProvider"):
                    assert capabilities.get(capability), capabilities
                notify("initialized", {})

                # diagnostics
                notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "coconut", "version": 1, "text": src}})
                diagnostics = wait_for(lambda msg: msg.get("method") == "textDocument/publishDiagnostics")["params"]["diagnostics"]
                assert diagnostics == [], diagnostics

                # hover and go to definition
                hover = request("textDocument/hover", {"textDocument": {"uri": uri}, "position": {"line": 7, "character": 10}})
                assert "total(ps)" in hover["contents"]["value"], hover
                definition = request("textDocument/definition", {"textDocument": {"uri": uri}, "position": {"line": 7, "character": 17}})
                assert definition[0]["range"]["start"] == {"line": 2, "character": 5}, definition

                # references and highlights
                result_refs = [((7, 0), (7, 6)), ((8, 21), (8, 27))]
                references = request("textDocument/references", {"textDocument": {"uri": uri}, "position": {"line": 8, "character": 23}, "context": {"includeDeclaration": True}})
                assert [((ref["range"]["start"]["line"], ref["range"]["start"]["character"]), (ref["range"]["end"]["line"], ref["range"]["end"]["character"])) for ref in references] == result_refs, references
                highlights = request("textDocument/documentHighlight", {"textDocument": {"uri": uri}, "position": {"line": 7, "character": 2}})
                assert [((hl["range"]["start"]["line"], hl["range"]["start"]["character"]), (hl["range"]["end"]["line"], hl["range"]["end"]["character"])) for hl in highlights] == result_refs, highlights

                # error diagnostics
                bad_src = src.replace("json.dumps(result)", "json.dumps(result")
                notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 2}, "contentChanges": [{"text": bad_src}]})
                diagnostics = wait_for(lambda msg: msg.get("method") == "textDocument/publishDiagnostics" and msg["params"].get("version") == 2)["params"]["diagnostics"]
                assert len(diagnostics) == 1 and diagnostics[0]["range"]["start"]["line"] == 8, diagnostics

                # completion in the middle of typing
                typing_src = src.replace("json.dumps(result)", "json.du")
                notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 3}, "contentChanges": [{"text": typing_src}]})
                completions = request("textDocument/completion", {"textDocument": {"uri": uri}, "position": {"line": 8, "character": 17}})
                assert "dumps" in [item["label"] for item in completions["items"]], completions

                # signature help in the middle of typing
                sig_src = src.replace("json.dumps(result)", "total(")
                notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 4}, "contentChanges": [{"text": sig_src}]})
                sig_help = request("textDocument/signatureHelp", {"textDocument": {"uri": uri}, "position": {"line": 8, "character": len("encoded = total(")}})
                assert sig_help["signatures"][0]["label"].startswith("total(ps"), sig_help
                assert sig_help["activeParameter"] == 0, sig_help

                # document symbols
                symbols = request("textDocument/documentSymbol", {"textDocument": {"uri": uri}})
                # (the line being typed, 'encoded = total(', doesn't compile yet, so it isn't a symbol yet)
                assert [sym["name"] for sym in symbols] == ["Point", "total", "result"], symbols

                request("shutdown", None)
                notify("exit", None)
                assert proc.wait(timeout=30) == 0
            finally:
                if proc.poll() is None:
                    proc.kill()

    # (Counter reprs and dict ordering differ on older Pythons)
    if sys.version_info >= (3, 7) and os.path.exists(tutorial_file):
        def test_tutorial(self):
            # all the examples in the tutorial should work exactly as the tutorial says they do
            with univ_open(tutorial_file, "r") as tutorial:
                tutorial_text = tutorial.read()
            failures = check_tutorial(tutorial_text)
            assert not failures, failures

            # and the interactive tutorial should let you run all of them
            try:
                import markdown_it  # NOQA
            except ImportError:
                return
            sys.path.insert(0, repo_root)
            try:
                from interactive_tutorial import make_interactive_tutorial, is_example, pyodide_packages
            finally:
                sys.path.pop(0)
            page = make_interactive_tutorial(tutorial_text, ["coconut"])
            num_examples = len([block for block in re.findall(r"```coconut\n(.*?)```", tutorial_text, re.DOTALL) if is_example(block)])
            assert page.count('<div class="example">') == num_examples, (page.count('<div class="example">'), num_examples)
            # it uses cPyparsing where it can, and pure-Python pyparsing 2 otherwise
            assert "cPyparsing>=" in page and "pyparsing>=2" in page, page[-5000:]
            # Pyodide's setuptools depends on Pyodide's pyparsing, which is pyparsing 3
            assert "setuptools" not in pyodide_packages, pyodide_packages

        def test_docs_examples(self):
            # all the examples in DOCS.md should compile with --strict, run, and do what it says they do
            call_python([os.path.join(tests_dir, "docs_examples.py")], assert_output=True, check_errors=False)

    def test_ai_docs(self):
        # the guide says which Python is the newest whose syntax Coconut supports, which is filled in from supported_py3_vers
        with univ_open(ai_docs_file, "r") as ai_docs:
            raw_guide = ai_docs.read()
        assert ai_docs_newest_python_marker in raw_guide, raw_guide[:1000]
        assert not re.search(r"Python 3\.\d+ code is valid Coconut", raw_guide), raw_guide[:1000]
        guide = get_ai_docs()
        assert ai_docs_newest_python_marker not in guide, guide[:1000]
        newest_python_claim = "All valid Python {}.{} code is valid Coconut".format(*newest_python)
        assert newest_python_claim in guide, guide[:1000]
        # every Coconut built-in and special method should at least be mentioned in the guide (other than Python's own
        #  built-ins that Coconut backports, the py_ versions of built-ins, which the guide describes
        #  together, and names that are for compiled code's own use)
        unmentioned = [
            name for name in coconut_specific_builtins + coconut_exceptions + magic_methods
            if name not in ("breakpoint", "help")
            and not name.startswith("py_")
            and (name.startswith("__") or not name.startswith("_"))
            and not re.search(r"(?<![\w.])" + re.escape(name) + r"(?!\w)", guide)
        ]
        assert not unmentioned, "the AI guide (coconut/command/resources/llms.txt) doesn't mention these built-ins: " + repr(unmentioned)
        assert "`py_map`" in guide, guide[:1000]
        # (the guide mentions exception names, so don't check for errors in its text)
        for expected in (newest_python_claim, "Common pitfalls"):
            call(["coconut", "--ai-docs"], assert_output=expected, assert_output_only_at_end=False, check_errors=False)
        # all the code examples in the AI guide should actually work
        #  (other than, on older Pythons, those in blocks that start with a comment saying they require a newer one)
        all_code_blocks = re.findall(r"```coconut\n(.*?)```", guide, re.DOTALL)
        assert all_code_blocks, guide
        code_blocks = []
        for block in all_code_blocks:
            requires = re.match(r"# requires Python (\d+)\.(\d+)\+\n", block)
            if requires is None or sys.version_info >= (int(requires.group(1)), int(requires.group(2))):
                code_blocks.append(block)
        assert len(code_blocks) >= len(all_code_blocks) - 1, (len(code_blocks), len(all_code_blocks))
        guide_dir = tempfile.mkdtemp()
        try:
            guide_coco = os.path.join(guide_dir, "ai_guide_examples.coco")
            with univ_open(guide_coco, "w") as guide_file:
                guide_file.write("\n".join(code_blocks) + '\nprint("<success>")\n')
            # (the examples redefine some functions, so the compiler's warnings about that come after the output)
            call_coconut([guide_coco, "--target", "sys", "--force", "--run"], assert_output=True, assert_output_only_at_end=False, check_errors=False)
            # compiled files should point back to their source and the guide
            with univ_open(os.path.join(guide_dir, "ai_guide_examples.py"), "r") as compiled_file:
                compiled_header = compiled_file.read(1024)
            assert "compiled from ai_guide_examples.coco" in compiled_header, compiled_header
            assert "coconut --ai-docs" in compiled_header, compiled_header
        finally:
            shutil.rmtree(guide_dir)

    def test_docs_usage(self):
        # DOCS.md's usage section should describe exactly the options that coconut --help shows
        docs_file = os.path.join(repo_root, "DOCS.md")
        if not os.path.exists(docs_file):
            raise unittest.SkipTest("not running from a source checkout")
        from coconut.command.cli import arguments
        with univ_open(docs_file, "r") as docs_f:
            docs = docs_f.read()

        def code_block_after(heading):
            return docs[docs.index(heading):].split("```", 2)[1]

        # (the help names the package that's installed, such as coconut-develop, where DOCS.md names coconut)
        from coconut.constants import package_name

        def help_text(action):
            return " ".join((action.help % {"default": action.default, "prog": arguments.prog}).replace(package_name + "[", "coconut[").split())

        # (hidden options, like the deprecated names of options, aren't described)
        import argparse
        options = [action for action in arguments._actions if action.option_strings and action.help != argparse.SUPPRESS]
        usage_options = re.findall(r"\[(--?[\w-]+)", code_block_after("\n#### Usage\n"))

        def described(heading, pattern):
            descriptions = {}
            current = None
            for line in code_block_after(heading).splitlines():
                match = re.match(pattern, line)
                if match:
                    current = match.group(1)
                    descriptions[current] = [match.group(2) or ""]
                elif current is not None and line.strip():
                    descriptions[current].append(line)
            return {name: " ".join(" ".join(lines).split()) for name, lines in descriptions.items()}

        docs_options = described("\n##### Optional Arguments\n", r"^(-[\w-]+)(?:,? [^ ].*?)?(?: {2,}(.*))?$")
        # (--trace and --profile only exist in coconut-develop, where the rest of this checks them, so in a release they're
        #  only checked to be documented as such)
        from coconut.root import DEVELOP
        if not DEVELOP:
            for develop_only in ("--trace", "--profile"):
                assert docs_options.pop(develop_only).endswith("(only available in coconut-develop)"), develop_only
                usage_options.remove(develop_only)
        assert usage_options == [action.option_strings[0] for action in options], usage_options
        assert sorted(docs_options) == sorted(action.option_strings[0] for action in options), docs_options
        for action in options:
            assert docs_options[action.option_strings[0]] == help_text(action), (action.option_strings, docs_options[action.option_strings[0]], help_text(action))
        docs_positionals = described("\n##### Positional Arguments\n", r"^(\w+) {2,}(.*)$")
        positionals = [action for action in arguments._actions if not action.option_strings]
        assert docs_positionals == {action.dest: help_text(action) for action in positionals}, docs_positionals

    def test_no_write_package(self):
        pkg_dir = tempfile.mkdtemp()
        try:
            os.mkdir(os.path.join(pkg_dir, "pkg"))
            with univ_open(os.path.join(pkg_dir, "pkg", "mod.coco"), "w") as mod_file:
                mod_file.write("x = 1\n")
            # compiling a directory without writing used to fail with an invalid package level
            call_coconut([pkg_dir, "--no-write"])
            assert not os.path.exists(os.path.join(pkg_dir, "pkg", "mod.py"))
        finally:
            shutil.rmtree(pkg_dir)

    def test_stale_compiled_files(self):
        # what a file that's gone was compiled to can still be imported, so compiling the folder that it was in warns about it
        def compile_dirs(*args):
            stdout, stderr, retcode = call_output(["coconut"] + list(args), cwd=temp_dir, color=False)
            assert retcode == 0, (stdout, stderr)
            return [line.split(" (if you")[0] for line in "".join(stderr).splitlines()]

        def remove(*path):
            os.remove(os.path.join(temp_dir, *path))

        with using_temp_files({
            "src/mod.coco": "x = 1\n",
            "src/sub/old.coco": "x = 1\n",
            "src/sub/older.coco": "x = 1\n",
            "other_src/other.coco": "x = 1\n",
            "dest/written_in_python.py": "x = 1\n",
        }) as temp_dir:
            # (what comes from another folder compiled to the same one isn't gone)
            assert compile_dirs("src", "dest") == []
            assert compile_dirs("other_src", "dest") == []
            assert compile_dirs("src", "dest", "--and", "other_src", "dest") == []
            os.rename(os.path.join(temp_dir, "src", "sub", "old.coco"), os.path.join(temp_dir, "src", "sub", "new.coco"))
            old_py = os.path.join("dest", "sub", "old.py")
            warning = "CoconutWarning: found " + old_py + ", which was compiled from old.coco, which doesn't exist"
            assert compile_dirs("src", "dest") == [warning]
            assert compile_dirs("src", "dest", "--strict", "--silence-warnings=missing __init__") == [warning]
            for args in (
                ("src", "dest", "--quiet"),
                ("src", "--no-write"),
                ("other_src", "dest"),
                (os.path.join("src", "sub", "new.coco"), os.path.join("dest", "sub")),
            ):
                assert compile_dirs(*args) == [], args
            remove("src", "sub", "older.coco")
            warning, = compile_dirs("src", "dest", "--and", "other_src", "dest")
            assert "found 2 files that were compiled from Coconut files that don't exist: " + old_py in warning, warning
            remove("dest", "sub", "old.py")
            remove("dest", "sub", "older.py")
            assert compile_dirs("src", "dest") == []

            # what says that it came from where the folders were before they were moved isn't stale if it's what they compile to
            os.rename(os.path.join(temp_dir, "src"), os.path.join(temp_dir, "moved_src"))
            assert compile_dirs("moved_src", "dest") == []

            # in place
            assert compile_dirs("other_src") == []
            remove("other_src", "other.coco")
            warning, = compile_dirs("other_src")
            assert "other.py, which was compiled from other.coco, which doesn't exist" in warning, warning

    def test_watch_starts_jobs_first(self):
        # a process that's forked while another thread is starting the type checker could keep the main thread waiting for that forever
        with using_temp_files({"watched/a.coco": "x = 1\n", "check_jobs.py": """
import multiprocessing
import coconut.command.watch
from coconut.command import Command
class Observer(coconut.command.watch.Observer, object):
    def start(self):
        print("processes: " + str(len(multiprocessing.active_children())))
        super(Observer, self).start()
        raise KeyboardInterrupt
coconut.command.watch.Observer = Observer
if __name__ == "__main__":
    Command().cmd(["watched", "--watch", "--jobs", "2"])
"""}) as temp_dir:
            stdout, stderr, retcode = call_output([sys.executable, "check_jobs.py"], cwd=temp_dir, color=False)
            started, = re.findall(r"processes: ([0-9]+)", "".join(stdout))
            assert int(started) >= 1, (stdout, stderr)

    def test_watch(self):
        watch_dir = tempfile.mkdtemp()
        src_dir = os.path.join(watch_dir, "src")
        dest_dir = os.path.join(watch_dir, "dest")
        # (a directory with a '.' in its name isn't a file)
        sub_name = "sub-1.0"
        main_coco = os.path.join(src_dir, "watched.coco")
        main_py = os.path.join(dest_dir, "watched.py")
        sub_py = os.path.join(dest_dir, sub_name, "watched_sub.py")
        new_coco = os.path.join(src_dir, sub_name, "watched_new.coco")
        new_py = os.path.join(dest_dir, sub_name, "watched_new.py")
        env_dir = os.path.join(src_dir, "env")
        installed_coco = os.path.join(env_dir, "installed.coco")

        def write(path, version):
            with univ_open(path, "w") as opened:
                opened.write('print("' + version + '" |> .upper())\n')

        def compiled(path, version):
            if not os.path.isfile(path):
                return False
            with univ_open(path, "r") as opened:
                return version in opened.read()

        try:
            os.makedirs(os.path.join(src_dir, sub_name))
            os.makedirs(env_dir)
            write(os.path.join(env_dir, "pyvenv.cfg"), "")
            write(main_coco, "first")
            write(os.path.join(src_dir, sub_name, "watched_sub.coco"), "sub")
            with running_watch([src_dir, dest_dir], os.path.join(watch_dir, "watch.log")) as watch:
                assert compiled(main_py, "first") and compiled(sub_py, "sub"), watch.read_log()

                write(main_coco, "second")
                watch.wait_for("an edited file to be recompiled", lambda: compiled(main_py, "second"))

                # (as editors that save by writing a temporary file and renaming it to the file's name do)
                write(main_coco + ".tmp", "third")
                replace_file(main_coco + ".tmp", main_coco)
                watch.wait_for("a file saved by renaming to be recompiled", lambda: compiled(main_py, "third"))

                # (but not what's installed in a virtual environment)
                write(installed_coco, "installed")
                write(new_coco, "new")
                watch.wait_for("a new file to be compiled", lambda: compiled(new_py, "new"))
                assert "installed.coco" not in watch.read_log(), watch.read_log()

                # (undoing a mistake shows that the file is fine again, even though it's already been compiled like that)
                with univ_open(new_coco, "w") as opened:
                    opened.write("print((\n")
                watch.wait_for("an error", lambda: "unclosed open '('" in watch.read_log())
                assert "Left unchanged" not in watch.read_log(), watch.read_log()
                # (renamed so that it can't get compiled while it's still empty)
                write(new_coco + ".tmp", "new")
                replace_file(new_coco + ".tmp", new_coco)
                watch.wait_for("the file to be fine again", lambda: "Left unchanged" in watch.read_log())

                call_python([new_py], assert_output="NEW", convert_to_import=False)

                # what a file that's deleted or renamed was compiled to is deleted
                os.remove(new_coco)
                watch.wait_for("what a deleted file was compiled to to be deleted", lambda: not os.path.exists(new_py))
                watch.wait_for("a message about it", lambda: re.search(r"Deleted +\S*watched_new\.py \(since watched_new\.coco", watch.read_log()))
                os.rename(main_coco, os.path.join(src_dir, "renamed.coco"))
                watch.wait_for("what a renamed file was compiled to to be deleted", lambda: not os.path.exists(main_py))
                watch.wait_for("a renamed file to be compiled", lambda: compiled(os.path.join(dest_dir, "renamed.py"), "third"))

                watch.stop(retcode=1)

            assert compiled(sub_py, "sub")
            assert os.path.exists(os.path.join(dest_dir, "__coconut__.py"))
            call_python([os.path.join(dest_dir, "renamed.py")], assert_output="THIRD", convert_to_import=False)
        finally:
            # (on Windows, what --watch had started can still be using it for a moment after it's killed)
            retry_if_in_use(lambda: shutil.rmtree(watch_dir))

    def test_watch_deletes_only_compiled(self):
        # --watch only deletes what it's certain was compiled from a file that's gone
        with using_temp_files({
            "src/gone.coco": "x = 1\n",
            "src/changed.coco": "x = 1\n",
            "src/two.coco": "x = 1\n",
            "src/two.coc": "x = 1\n",
            "src/too.coco": "x = 1\n",
            "src/too.coc": "x = 1\n",
            "src/saved.coco": "x = 1\n",
            "src/sub/first.coco": "x = 1\n",
            "src/sub/second.coco": "x = 1\n",
            "src/sub/in_python.py": "x = 1\n",
            "src/old.coco": "x = 1\n",
            "src/edited.coco": "x = 1\n",
            "src/untouched.coco": "x = 1\nx == 1\n",
            "src/pkg/__init__.coco": "",
            "src/pkg/edited.coco": "x = 1\n",
            "src/pkg/untouched.coco": "x = 1\n",
        }) as temp_dir:
            src_dir = os.path.join(temp_dir, "src")

            def compiled_files():
                return sorted(
                    os.path.relpath(os.path.join(dirpath, name), src_dir).replace(os.sep, "/")
                    for dirpath, _, names in os.walk(src_dir) for name in names
                    if name.endswith(".py") and name != "__coconut__.py"
                )

            # (with what was already gone before it started, which it can only warn about)
            call_coconut([src_dir])
            os.remove(os.path.join(src_dir, "old.coco"))
            # (what two files get compiled to is from whichever of them was last, which could be either)
            for name, source_name in (("two.py", "two.coco"), ("too.py", "too.coc")):
                with univ_open(os.path.join(src_dir, name), "r") as compiled:
                    compiled_code = compiled.read()
                compiled_code, num_subs = re.subn(r"(?<=compiled from )\w+\.coco?(?= )", source_name, compiled_code)
                assert num_subs == 1, compiled_code
                with univ_open(os.path.join(src_dir, name), "w") as compiled:
                    compiled.write(compiled_code)
            # (an edited file that still has the line with its hash looks like it's up to date)
            for name in ("edited.py", "pkg/edited.py"):
                edited_path = os.path.join(src_dir, *name.split("/"))
                with univ_open(edited_path, "r") as edited:
                    edited_code = edited.read()
                assert "__coconut_hash__" in edited_code and edited_code.count("x = 1") == 1, edited_code
                with univ_open(edited_path, "w") as edited:
                    edited.write(edited_code.replace("x = 1", "x = 2"))
            with running_watch([src_dir], os.path.join(temp_dir, "watch.log")) as watch:
                with univ_open(os.path.join(src_dir, "changed.py"), "a") as changed:
                    changed.write("y = 2\n")
                for name in ("changed.coco", "edited.coco", "pkg/edited.coco"):
                    os.remove(os.path.join(src_dir, *name.split("/")))
                for name in ("two.coc", "too.coc"):
                    os.remove(os.path.join(src_dir, name))
                # (as an editor that saves by deleting the file first does)
                os.remove(os.path.join(src_dir, "saved.coco"))
                with univ_open(os.path.join(src_dir, "saved.coco"), "w") as saved:
                    saved.write("x = 1\n")
                watch.wait_for("a warning about the changed files", lambda: all(
                    os.path.join("src", *name.split("/")) in watch.read_log().split("Watching ")[-1]
                    for name in ("changed.py", "edited.py", "pkg/edited.py")
                ))
                assert compiled_files() == [
                    "changed.py", "edited.py", "gone.py", "old.py", "pkg/__init__.py", "pkg/edited.py", "pkg/untouched.py", "saved.py",
                    "sub/first.py", "sub/in_python.py", "sub/second.py", "too.py", "two.py", "untouched.py",
                ]
                assert "Deleted" not in watch.read_log(), watch.read_log()
                for name in ("gone.coco", "two.coco", "too.coco", "sub/first.coco", "sub/second.coco", "untouched.coco", "pkg/untouched.coco"):
                    os.remove(os.path.join(src_dir, *name.split("/")))
                watch.wait_for("what's gone to be deleted", lambda: len(re.findall("^Deleted ", watch.read_log(), re.M)) == 7)
                assert compiled_files() == ["changed.py", "edited.py", "old.py", "pkg/__init__.py", "pkg/edited.py", "saved.py", "sub/in_python.py"]
                # (compiling it again to check whether it was edited doesn't show anything)
                assert "does nothing" not in watch.read_log(), watch.read_log()
                assert watch.read_log().count("old.py, which was compiled from old.coco") == 1, watch.read_log()
                watch.stop()

    if PY37:
        def test_kill_watch(self):
            # (a killed process can't stop the ones that it started to compile files for it, so they have to exit by themselves)
            with using_temp_files({"src/a.coco": "a = 1\n", "src/b.coco": "b = 1\n"}) as temp_dir:
                watch_args = [os.path.join(temp_dir, "src"), os.path.join(temp_dir, "dest"), "--jobs", "2"]
                with running_watch(watch_args, os.path.join(temp_dir, "watch.log")) as watch:
                    # (it starts them when a file changes)
                    with univ_open(os.path.join(temp_dir, "src", "a.coco"), "w") as opened:
                        opened.write("changed = 1\n")

                    def recompiled():
                        with univ_open(os.path.join(temp_dir, "dest", "a.py"), "r") as opened:
                            return "changed = 1" in opened.read()
                    watch.wait_for("a file to be recompiled", recompiled)

                    if WINDOWS:
                        import psutil  # hide import since not always available
                        started = psutil.Process(watch.proc.pid).children(recursive=True)
                        assert started, watch.read_log()

                        def is_running():
                            return any(child.is_running() for child in started)
                    else:
                        def is_running():
                            try:
                                os.killpg(watch.proc.pid, 0)
                            except OSError:  # there's nothing left in its process group
                                return False
                            return True
                    watch.proc.kill()
                    watch.proc.wait()
                    stop_time = time.time() + watch.timeout
                    while is_running():
                        assert time.time() < stop_time, "processes are still running after coconut --watch was killed:\n" + watch.read_log()
                        time.sleep(watch.poll_interval)

    def test_type_checker_arg_conflicts(self):
        src_dir = tempfile.mkdtemp()
        try:
            src = os.path.join(src_dir, "conflict.coco")
            with univ_open(src, "w") as src_file:
                src_file.write("x = 1\n")
            # (a bare --mypy, which takes the rest of the arguments, is checked as well as one with MyPy arguments)
            for type_checker_args, flag in ((["--pyright"], "--pyright"), (["--mypy"], "--mypy"), (["--mypy", "--strict"], "--mypy")):
                call_coconut(
                    [src, "--no-write"] + type_checker_args,
                    assert_output=("cannot compile with --no-write when using " + flag, "coconut.lsp check <files or dirs> " + flag),
                    assert_output_only_at_end=False,
                    check_errors=False,
                    check_type_errors=False,
                    expect_retcode=1,
                )
        finally:
            shutil.rmtree(src_dir)

    def test_unpickle_in_another_process(self):
        # what's pickled has to refer to the header by a name that a process that hasn't imported the package can import it by
        lib_code = "data Point(x, y)\nobjs = [Point(1, 2), Expected(3), pow$(?, 2), multiset('aab'), map(Point$(1), (4, 5))]\n"
        dump_code = "import importlib, pickle, sys; f = open('objs.pkl', 'wb'); pickle.dump(importlib.import_module(sys.argv[1]).objs, f, 2); f.close()"
        load_code = (
            "import pickle, sys; point, expected, square, counts, points = pickle.load(open('objs.pkl', 'rb'));"
            + " assert type(point).__module__ == sys.argv[1] and (point.x, point.y) == (1, 2);"
            + " assert type(expected).__module__ == sys.argv[1] + '.__coconut__' and expected.result == 3, type(expected).__module__;"
            + " assert square(3) == 9 and counts['a'] == 2 and [p.y for p in points] == [4, 5];"
            # (documentation generators document what says that it's from the module that it's found in, or doesn't say where it's from)
            + " assert sys.modules[sys.argv[1]].async_map.__module__ == sys.argv[1] + '.__coconut__';"
            + " print('<success>')"
        )
        with using_temp_files({
            "pickle_lib/__init__.coco": lib_code,
            "pickle_namespace/__init__.py": "",
            "pickle_namespace/tools/__init__.coco": lib_code,
        }) as temp_dir:
            for package in ["pickle_lib", "pickle_namespace.tools"]:
                call_coconut([os.path.join(temp_dir, *package.split("."))])
                call_python(["-c", dump_code, package], cwd=temp_dir)
                call_python(["-c", load_code, package], cwd=temp_dir, assert_output=True)
            # (including with automatic compilation, where the code compiled above, which now has another header, isn't what's used)
            for package in ["pickle_lib", "pickle_namespace.tools"]:
                call_coconut([os.path.join(temp_dir, *package.split(".")), "--target", "2" if PY2 else "3"])
                call_python(["-c", "import coconut.api; " + dump_code, package], cwd=temp_dir)
                call_python(["-c", "import coconut.api; " + load_code, package], cwd=temp_dir, assert_output=True)

    def test_separately_compiled_code(self):
        # a library and the code using it are compiled separately, with different options, so that each has its own
        #  copy of Coconut's built-ins, as happens when they're compiled by different versions of Coconut
        base_dir = tempfile.mkdtemp()
        try:
            lib_out, app_out = os.path.join(base_dir, "lib_out"), os.path.join(base_dir, "app_out")
            sources = {
                ("lib_src", "sepcomplib", "__init__.coco"): '"""A library that is compiled separately from the code that uses it."""\n',
                ("lib_src", "sepcomplib", "results.coco"): (
                    "built_ins = (Expected, multiset, MatchError, map, CoconutWarning)\n"
                    "def ok(x) = Expected(x)\n"
                    "def failed() = safe_call(int, 'not a number')\n"
                    "def table() = frozendict(a=1)\n"
                    "def bag() = multiset((1, 1, 2))\n"
                    "MISSING = sentinel('MISSING')\n"
                    "def fail_to_match():\n"
                    "    match {'k': x} = {}\n"
                    "    return x\n"
                    "def only_one([x]) = x\n"
                    "def describe(x):\n"
                    "    match Expected(result, None) in x:\n"
                    "        return ('result', result)\n"
                    "    match Expected(error=err) in x:\n"
                    "        return ('error', type(err).__name__)\n"
                    "    return 'not an Expected'\n"
                    "def kinds(x) = (isinstance(x, Expected), isinstance(x, frozendict), isinstance(x, multiset))\n"
                    "def is_sentinel(x) = isinstance(x, sentinel)\n"
                    "def same(x, y) = x == y and y == x and not x != y and hash(x) == hash(y)\n"
                    "def misuse_addpattern() = addpattern(abs)\n"
                    "def catches_match_error(f, *args):\n"
                    "    try:\n"
                    "        f(*args)\n"
                    "    except MatchError:\n"
                    "        return True\n"
                    "    return False\n"
                ),
                ("lib_src", "sepcomplib", "more.coco"): "built_ins = (Expected, multiset, MatchError, map, CoconutWarning)\n",
                ("app_src", "sepcompapp", "__init__.coco"): '"""Code that uses a library that was compiled separately."""\n',
                ("app_src", "sepcompapp", "later.coco"): "built_ins = (Expected, multiset, MatchError, map, CoconutWarning)\n",
                ("app_src", "sepcompapp", "checks.coco"): (
                    "import pickle\n"
                    "import warnings\n"
                    "import sepcomplib.results as lib\n"
                    # modules of each package that are imported after the other package's header was loaded
                    "import sepcompapp.later as later\n"
                    "import sepcomplib.more as more\n"
                    "\n"
                    "def fail_to_match_here():\n"
                    "    match {'k': x} = {}\n"
                    "    return x\n"
                    "class MyExpected(Expected):\n"
                    "    __slots__ = ()\n"
                    "\n"
                    "def run_checks():\n"
                    # each package has its own built-ins (so this test tests something), and only one copy of them
                    "    assert later.built_ins == (Expected, multiset, MatchError, map, CoconutWarning)\n"
                    "    assert lib.built_ins == more.built_ins\n"
                    "    assert lib.built_ins[0] is not Expected and lib.built_ins[1] is not multiset and lib.built_ins[3] is not map\n"
                    # MatchError is the same class everywhere
                    "    assert lib.built_ins[2] is MatchError\n"
                    # (and it's still from the header that made it, which this package's was, since it was loaded first)
                    "    assert MatchError.__module__ == 'sepcompapp.__coconut__', MatchError.__module__\n"
                    "    assert lib.catches_match_error(fail_to_match_here)\n"
                    "    for raises, args in ((lib.fail_to_match, ()), (lib.only_one, ((1, 2),))):\n"
                    "        try:\n"
                    "            raises(*args)\n"
                    "        except MatchError as err:\n"
                    "            assert type(pickle.loads(pickle.dumps(err))) is MatchError\n"
                    "        else:\n"
                    "            assert False\n"
                    # so is CoconutWarning
                    "    assert lib.built_ins[4] is CoconutWarning\n"
                    "    with warnings.catch_warnings():\n"
                    "        warnings.simplefilter('error', CoconutWarning)\n"
                    "        try:\n"
                    "            lib.misuse_addpattern()\n"
                    "        except CoconutWarning:\n"
                    "            pass\n"
                    "        else:\n"
                    "            assert False\n"
                    # an Expected from either is an Expected to both
                    "    ok = lib.ok(1)\n"
                    "    assert type(ok) is lib.built_ins[0]\n"
                    "    assert isinstance(ok, Expected) and issubclass(type(ok), Expected) and lib.kinds(Expected(1)) == (True, False, False)\n"
                    "    assert ok == Expected(1) and Expected(1) == ok and not ok != Expected(1) and hash(ok) == hash(Expected(1))\n"
                    "    assert lib.same(ok, Expected(1)) and not lib.same(ok, Expected(2)) and ok != Expected(2) and Expected(2) != ok\n"
                    "    assert {ok: 'found'}[Expected(1)] == 'found' and Expected(1) in {ok}\n"
                    "    match Expected(result, None) in ok:\n"
                    "        assert result == 1\n"
                    "    else:\n"
                    "        assert False, ok\n"
                    "    assert lib.describe(Expected(2)) == ('result', 2)\n"
                    "    assert lib.describe(Expected(error=KeyError())) == ('error', 'KeyError')\n"
                    "    assert lib.describe(safe_call(int, 'x')) == ('error', 'ValueError')\n"
                    "    failed = lib.failed()\n"
                    "    assert isinstance(failed, Expected) and not failed and failed != Expected(None)\n"
                    "    match Expected(error=err) in failed:\n"
                    "        assert isinstance(err, ValueError)\n"
                    "    else:\n"
                    "        assert False, failed\n"
                    "    assert Expected(ok).join() is ok and Expected(error=ValueError()).or_else(_ => ok) is ok\n"
                    "    assert Expected(0).and_then(_ => ok) is ok and (ok |> fmap$(.+1)) == Expected(2)\n"
                    # but not everything is an Expected, and subclasses are still their own types
                    "    assert not isinstance((1, None), Expected) and not isinstance(lib.table(), Expected)\n"
                    "    assert lib.kinds((1, None)) == (False, False, False) and lib.describe((1, None)) == 'not an Expected'\n"
                    "    assert ok != (1, None) and (1, None) != ok\n"
                    "    mine = MyExpected(1)\n"
                    "    assert lib.kinds(mine) == (True, False, False) and lib.describe(mine) == ('result', 1)\n"
                    "    assert not isinstance(ok, MyExpected) and not isinstance(Expected(1), MyExpected)\n"
                    "    assert mine != ok and ok != mine and mine != Expected(1) and Expected(1) != mine and mine == MyExpected(1)\n"
                    # frozendict and multiset
                    "    table = lib.table()\n"
                    "    assert isinstance(table, frozendict) and lib.kinds(frozendict(a=1)) == (False, True, False)\n"
                    "    assert table == frozendict(a=1) and frozendict(a=1) == table and lib.same(table, frozendict(a=1))\n"
                    "    assert table != frozendict(a=2) and frozendict(a=2) != table and not lib.same(table, frozendict(a=2))\n"
                    "    assert {table: 'found'}[frozendict(a=1)] == 'found' and frozendict(table) == table and (table | {'b': 2}) == frozendict(a=1, b=2)\n"
                    "    assert not isinstance({'a': 1}, frozendict) and lib.kinds({'a': 1}) == (False, False, False)\n"
                    "    bag = lib.bag()\n"
                    "    assert isinstance(bag, multiset) and lib.kinds(multiset()) == (False, False, True)\n"
                    "    assert bag == multiset((1, 1, 2)) and multiset((1, 1, 2)) == bag and bag + multiset((3,)) == multiset((1, 1, 2, 3))\n"
                    "    assert not isinstance(set(), multiset) and lib.kinds({1: 2}) == (False, False, False)\n"
                    # sentinel
                    "    assert isinstance(lib.MISSING, sentinel) and lib.is_sentinel(sentinel('here')) and not isinstance(None, sentinel)\n"
                    "    assert pickle.loads(pickle.dumps(lib.MISSING)) is lib.MISSING and repr(lib.MISSING) == 'MISSING'\n"
                    # every object is still an object of the class that made it, which is what it's pickled as
                    "    for obj in (ok, failed, table, bag, Expected(1), frozendict(a=1), multiset((1,)), mine):\n"
                    "        unpickled = pickle.loads(pickle.dumps(obj))\n"
                    "        assert type(unpickled) is type(obj), (obj, unpickled)\n"
                    "        assert obj is failed or unpickled == obj, (obj, unpickled)\n"
                    "    print('<success>')\n"
                ),
            }
            for rel_path, contents in sources.items():
                if not os.path.isdir(os.path.join(base_dir, *rel_path[:-1])):
                    os.makedirs(os.path.join(base_dir, *rel_path[:-1]))
                with univ_open(os.path.join(base_dir, *rel_path), "w") as source_file:
                    source_file.write(contents)
            call_coconut([os.path.join(base_dir, "lib_src", "sepcomplib"), os.path.join(lib_out, "sepcomplib"), "--target", "sys", "--no-cache"])
            call_coconut([os.path.join(base_dir, "app_src", "sepcompapp"), os.path.join(app_out, "sepcompapp"), "--no-cache"])
            for pkg_dir in (os.path.join(lib_out, "sepcomplib"), os.path.join(app_out, "sepcompapp")):
                assert os.path.isfile(os.path.join(pkg_dir, "__coconut__.py")), os.listdir(pkg_dir)
            # a package compiled with the same options as the library, which shares its __coconut__.py, and a copy
            #  of it as if compiled by another version of Coconut, which doesn't
            twin_src = os.path.join(base_dir, "twin_src", "sepcomptwin")
            os.makedirs(twin_src)
            with univ_open(os.path.join(twin_src, "__init__.coco"), "w") as twin_file:
                twin_file.write("built_ins = (Expected, multiset, MatchError, map, CoconutWarning)\ndef ok(x) = Expected(x)\n")
            call_coconut([twin_src, os.path.join(lib_out, "sepcomptwin"), "--target", "sys", "--no-cache"])
            other_dir = os.path.join(lib_out, "sepcompother")
            shutil.copytree(os.path.join(lib_out, "sepcomptwin"), other_dir)
            for file_name in os.listdir(other_dir):
                if file_name.endswith(".py"):
                    with univ_open(os.path.join(other_dir, file_name), "r") as py_file:
                        compiled = py_file.read()
                    with univ_open(os.path.join(other_dir, file_name), "w") as py_file:
                        py_file.write(re.sub(r"(_coconut_header_info = \()(['\"])[^'\"\n]*\2", r"\1\g<2>0.0.0\2", compiled))

            # the two packages used together from Python
            run_checks = os.path.join(base_dir, "run_checks.py")
            with univ_open(run_checks, "w") as run_checks_file:
                run_checks_file.write(
                    "import sys\n"
                    "sys.path[:0] = [" + repr(lib_out) + ", " + repr(app_out) + "]\n"
                    "import sepcompapp.checks\n"
                    "sepcompapp.checks.run_checks()\n"
                    "import sepcomplib.results as lib, sepcomptwin as twin, sepcompother as other\n"
                    "assert twin.built_ins == lib.built_ins, (twin.built_ins, lib.built_ins)\n"
                    "assert other.built_ins[0] is not lib.built_ins[0] and other.built_ins[3] is not lib.built_ins[3]\n"
                    "assert other.built_ins[2] is lib.built_ins[2] and other.built_ins[4] is lib.built_ins[4]\n"
                    "assert other.ok(1) == twin.ok(1) and isinstance(other.ok(1), lib.built_ins[0])\n"
                )
            call_python([run_checks], assert_output=True)

            # the library used from a file compiled in standalone mode and from the interpreter,
            #  each of which has a copy of the built-ins that isn't a __coconut__ module
            # (headers from Coconut 3.3.1 and older look for the MatchError to use in sys.modules, like old_style_header does,
            #  so they also have to find the one that's shared when the first copy of the header wasn't a __coconut__ module)
            with univ_open(os.path.join(base_dir, "old_style_header.py"), "w") as old_style_file:
                old_style_file.write(
                    "import sys\n"
                    "_cached = sys.modules.get('_coconut_cached__coconut__', sys.modules.get('__coconut__'))\n"
                    "MatchError = None if _cached is None else getattr(_cached, 'MatchError', None)\n"
                )
            uses_lib = (
                "import sys\n"
                "sys.path[:0] = [" + repr(lib_out) + ", " + repr(base_dir) + "]\n"
                "import old_style_header\n"
                "assert old_style_header.MatchError is MatchError\n"
                "import sepcomplib.results as lib\n"
                "assert lib.built_ins[0] is not Expected and lib.built_ins[2] is MatchError and lib.built_ins[4] is CoconutWarning\n"
                "def fail_to_match_here():\n"
                "    match {'k': x} = {}\n"
                "    return x\n"
                "assert lib.catches_match_error(fail_to_match_here)\n"
                "try:\n"
                "    lib.only_one((1, 2))\n"
                "except MatchError:\n"
                "    pass\n"
                "else:\n"
                "    assert False\n"
                "ok = lib.ok(1)\n"
                "assert isinstance(ok, Expected) and lib.kinds(Expected(1)) == (True, False, False)\n"
                "assert ok == Expected(1) and Expected(1) == ok and hash(ok) == hash(Expected(1)) and lib.same(ok, Expected(1))\n"
                "match Expected(result, None) in ok:\n"
                "    assert result == 1\n"
                "else:\n"
                "    assert False, ok\n"
                "assert lib.describe(Expected(error=KeyError())) == ('error', 'KeyError')\n"
                "assert isinstance(lib.table(), frozendict) and lib.same(lib.table(), frozendict(a=1)) and lib.kinds(multiset()) == (False, False, True)\n"
                "print('<success>')\n"
            )
            uses_lib_file = os.path.join(base_dir, "uses_lib.coco")
            with univ_open(uses_lib_file, "w") as uses_lib_source:
                uses_lib_source.write(uses_lib)
            call_coconut([uses_lib_file, "--standalone", "--no-cache", "--run"], assert_output=True)
            # (not call_coconut, which adds --jobs on PyPy, which -c doesn't take)
            call_python(["-m", "coconut", "-c", uses_lib], assert_output=True)

            # the MatchError of a newer version of Coconut isn't changed by an older one, but an older one is updated
            version_check = os.path.join(base_dir, "version_check.py")
            with univ_open(version_check, "w") as version_check_file:
                version_check_file.write(
                    "import sys\n"
                    "version = int(sys.argv[1])\n"
                    "class MatchError(Exception):\n"
                    "    _coconut_shared_version = version\n"
                    "    @property\n"
                    "    def message(self):\n"
                    "        return 'from version ' + str(version)\n"
                    "MatchError.__module__ = 'otherpkg.__coconut__'\n"
                    "sys._coconut_MatchError = MatchError\n"
                    "sys.path.insert(0, " + repr(lib_out) + ")\n"
                    "import sepcomplib.results as lib\n"
                    "assert lib.built_ins[2] is MatchError and MatchError.__module__ == 'otherpkg.__coconut__'\n"
                    "if version > 3:\n"
                    "    assert MatchError._coconut_shared_version == version and MatchError().message == 'from version ' + str(version)\n"
                    "else:\n"
                    "    assert MatchError._coconut_shared_version == 3 and MatchError(1, 2).message == 'pattern-matching failed for 1 in 2'\n"
                    "print('<success>')\n"
                )
            for version in ("0", "1", "2", "1000"):
                call_python([version_check, version], assert_output=True)
        finally:
            shutil.rmtree(base_dir)

    def test_module_arg(self):
        module_dir = tempfile.mkdtemp()
        try:
            pkg_dir = os.path.join(module_dir, "coconut_m_test_pkg")
            os.mkdir(pkg_dir)
            for name, contents in (
                ("__init__.coco", '"""A package to test coconut -m."""\n'),
                ("helper.coco", "def double(x) = x * 2\n"),
                ("main.coco", (
                    "import sys\n"
                    "from .helper import double\n"  # relative imports should work
                    "assert __name__ == '__main__' and __package__ == 'coconut_m_test_pkg'\n"
                    "assert double(sys.argv[1:]) == ['a', 'b'] * 2, sys.argv\n"
                    "assert sys.stdin.read() == 'stdin for the module', 'got the wrong stdin'\n"  # stdin should be left for the module
                    "print('<success>')\n"
                )),
                ("exits.coco", "import sys\nsys.exit(int(sys.argv[1]))\n"),
            ):
                with univ_open(os.path.join(pkg_dir, name), "w") as module_file:
                    module_file.write(contents)

            call_coconut(["--no-cache", "-m", "coconut_m_test_pkg.main", "--argv", "a", "b"], cwd=module_dir, stdin=b"stdin for the module", assert_output=True)
            # the whole package is compiled in place so that python -m can find it
            for name in ("__init__.py", "helper.py", "main.py", "exits.py"):
                assert os.path.isfile(os.path.join(pkg_dir, name)), os.listdir(pkg_dir)
            call_python(["-m", "coconut_m_test_pkg.main", "a", "b"], cwd=module_dir, stdin=b"stdin for the module", assert_output=True, convert_to_import=False)

            # coconut-run -m passes everything after the module to it
            call(["coconut-run", "--no-cache", "-m", "coconut_m_test_pkg.main", "a", "b"], cwd=module_dir, stdin=b"stdin for the module", assert_output=True)

            # the module's exit code is passed through
            call_coconut(["--no-cache", "-m", "coconut_m_test_pkg.exits", "--argv", "3"], cwd=module_dir, expect_retcode=3)
            call(["coconut-run", "--no-cache", "--module", "coconut_m_test_pkg.exits", "4"], cwd=module_dir, expect_retcode=4)

            # -m can't be combined with --run or a source, and the module has to exist
            for bad_args, err_msg in (
                (["-m", "coconut_m_test_pkg.main", "--run"], "cannot use -m/--module with --run"),
                (["-m", "coconut_m_test_pkg.main", pkg_dir], "cannot pass a source file/folder with -m/--module"),
                (["-m", "coconut_m_test_pkg.nonexistent"], "could not find module"),
            ):
                call_coconut(bad_args, cwd=module_dir, assert_output=err_msg, assert_output_only_at_end=False, check_errors=False, expect_retcode=1)
        finally:
            shutil.rmtree(module_dir)

    def test_cache_without_validation_info(self):
        # release builds (DEVELOP = False) save parsing caches without validation info,
        #  so make sure compiling a file twice (the second time loading the cache) still works
        cache_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(cache_dir, "release_cache.coco")
            with univ_open(src_file, "w") as f:
                f.write("x = 1 |> (+)$(1)\nassert x == 2\n")
            release_script = "; ".join([
                "import sys",
                "import coconut.compiler.compiler as compiler_module",
                "compiler_module.cache_validation_info = False",
                "from coconut.command import Command",
                "Command().cmd([sys.argv[1], '--force'], interact=False)",
            ])
            for _ in range(2):
                call_python(["-c", release_script, src_file])
        finally:
            shutil.rmtree(cache_dir)

    def test_parse_error_with_cache(self):
        # compiling a file with a parse error in its first statement a second time (loading the parsing cache that
        #  the first compile saved) should report the error in the same place (the line in the statement that fails)
        cache_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(cache_dir, "cached_parse_error.coco")
            with univ_open(src_file, "w") as f:
                f.write("value = (\n    if should_use_a() a\n    else if should_use_b() then b\n    else fallback\n)\n")
            for _ in range(2):
                call_coconut([src_file, "--no-write"], assert_output="(line 2 in 'cached_parse_error.coco')", assert_output_only_at_end=False, check_errors=False, expect_retcode=1)
        finally:
            shutil.rmtree(cache_dir)

    def test_tail_calls_with_cache(self):
        # a tail call in a conditional expression should be optimized when compiling with the parsing cache too
        #  (where parsing the call as a return statement could reuse the failed parse of the whole statement)
        cache_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(cache_dir, "cached_tail_calls.coco")
            with univ_open(src_file, "w") as f:
                f.write("def count_down(n) = count_down(n - 1) if n else n\nassert count_down(10000) == 0\n")
            for _ in range(2):
                call_coconut([src_file, "--run", "--no-write"])
        finally:
            shutil.rmtree(cache_dir)

    def test_cache_deterministic_output(self):
        # compiling with the parsing cache, both the first time (which fills it) and the second time (which uses it),
        #  should give exactly what compiling without it does, though what the cache has in it changes how many times
        #  parsing handles the code that makes temporary variables (like the pattern-matching in the comprehension),
        #  including where they're part of a longer name (as with ?? on Python 3.8+) or in a string of code that's
        #  exec'd (as with copyclosure)
        cache_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(cache_dir, "deterministic_cache.coco")
            dest_file = os.path.join(cache_dir, "deterministic_cache.py")
            with univ_open(src_file, "w") as f:
                f.write(
                    "data Box(x)\n\n"
                    + "def unbox(b) = b.x if b matches Box(_) else None\n\n"
                    + "def make_counter(step):\n"
                    + "    recursive copyclosure def count(n, acc=0) = acc if n <= 0 else count(n - 1, acc + step)\n"
                    + "    return count\n\n"
                    + "strs = [v for v in [1, 'a', 2, 'b'] if v matches str()]\n"
                    + "is_int = 1 matches int()\n"
                    + "assert strs == ['a', 'b'] and is_int\n"
                    + "assert unbox(Box(3)) == 3\n"
                    + "assert make_counter(2)(10) == 20\n"
                    + "assert (Box(None).x ?? unbox(Box(4))) == 4\n"
                )
            outputs = []
            for extra_args in (["--no-cache"], [], []):
                stdout, stderr, retcode = call_output(["coconut", src_file, dest_file, "--force", "--target", "sys"] + extra_args, color=False)
                assert retcode == 0, (stdout, stderr)
                with univ_open(dest_file, "r") as f:
                    outputs.append(f.read())
            assert outputs[0] == outputs[1] == outputs[2], outputs
            # (the string of code that copyclosure execs has to use the same name for count as the code around it)
            assert len(set(re.findall(r"_coconut_recursive_func_\d+", outputs[0]))) == 1, outputs[0]
            call_python([dest_file])
        finally:
            shutil.rmtree(cache_dir)

    def test_cache_skipped_failures(self):
        # recompiling with the parsing cache (with --force) reuses the failures of parses from the compiles before it,
        #  skipping the attempts at parsing that fail, so what's compiled mustn't depend on what was done in those
        #  attempts: the statement lambdas in comprehensions (whose code is made while parsing the comprehension, and
        #  which, when the for target is a pattern, the comprehension is first parsed without, finding a name that
        #  isn't one of its variables), a statement lambda in another one in a comprehension (whose code depends on
        #  whether the code of the inner one was made before the outer one is handled), and the tail call in a function
        #  after a method of the same name with the same return statement, which doesn't call the method itself (and
        #  so isn't a tail call in it); the same goes for recompiling an edited version of the file
        cache_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(cache_dir, "cache_skipped_failures.coco")
            dest_file = os.path.join(cache_dir, "cache_skipped_failures.py")
            before_edit = (
                "data TestPair(x, y)\n"
                + "test_pairs = [TestPair(1, 2), TestPair(3, 4)]\n\n"
                + "def count_down(n, acc=[]):\n"
                + "    if not n:\n"
                + "        return acc\n"
                + "    acc.append(n)\n"
                + "    return count_down(n - 1)\n\n"
                + "class Counter:\n"
                + "    def count_down(n, acc=count_down(0)):\n"
                + "        if not n:\n"
                + "            return acc\n"
                + "        acc.append(n)\n"
                + "        return count_down(n - 1)\n\n"
                + "def firsts() = [(def => fst)() for TestPair(fst, snd) in test_pairs]\n\n"
                + "nested = list((def => (def => x)())() for x in range(2))\n\n"
                + "assert firsts() == [1, 3]\n"
                + "assert len(count_down(10000)) == 10000\n"
                + "assert nested == [0, 1]\n"
            )
            after_edit = before_edit.replace("\nclass Counter:\n", "\nedited = True\n\nclass Counter:\n")

            def compile_source(source, *extra_args):
                with univ_open(src_file, "w") as f:
                    f.write(source)
                stdout, stderr, retcode = call_output(["coconut", src_file, dest_file, "--force", "--target", "sys"] + list(extra_args), color=False)
                assert retcode == 0, (stdout, stderr)
                with univ_open(dest_file, "r") as f:
                    return f.read()

            expected_before_edit = compile_source(before_edit, "--no-cache")
            # (the compiled code mustn't have the name of the data type, which isn't one of the comprehension's
            #  variables, as a variable that the statement lambda closes over)
            assert "lambda: TestPair" not in expected_before_edit, expected_before_edit
            call_python([dest_file])
            expected_after_edit = compile_source(after_edit, "--no-cache")
            assert compile_source(before_edit) == expected_before_edit
            assert compile_source(before_edit) == expected_before_edit
            assert compile_source(after_edit) == expected_after_edit
            call_python([dest_file])
            assert compile_source(before_edit) == expected_before_edit
        finally:
            shutil.rmtree(cache_dir)

    def test_use_mypy_types(self):
        # type parameters compile to TypeVars with infer_variance=True below 3.12, except with --use-mypy-types
        #  (or its deprecated name, --no-infer-variance, or the same in a file directive or the project configuration)
        variance_dir = tempfile.mkdtemp()
        try:
            src_file = os.path.join(variance_dir, "variance.coco")
            dest_file = os.path.join(variance_dir, "variance.py")
            with univ_open(src_file, "w") as f:
                f.write("class Box[T]:\n    def get(self, x: T) -> T = x\nassert Box().get(1) == 1\n")
            src_code = "class Box[T]:\n    def get(self, x: T) -> T = x\nassert Box().get(1) == 1\n"
            config_file = os.path.join(variance_dir, "pyproject.toml")
            for extra_args, directive, config, expect_infer in (
                ([], "", "", True),
                (["--use-mypy-types"], "", "", False),
                (["--no-infer-variance"], "", "", False),
                ([], "# coconut: --use-mypy-types\n", "", False),
                ([], "# coconut: --no-infer-variance\n", "", False),
                ([], "", "use-mypy-types = true\n", False),
                ([], "", "no-infer-variance = true\n", False),
            ):
                with univ_open(src_file, "w") as f:
                    f.write(directive + src_code)
                with univ_open(config_file, "w") as f:
                    f.write("[tool.coconut]\n" + config)
                deprecated = "no-infer-variance" in str(extra_args) + directive + config
                call_coconut(
                    [src_file, "--target", "3.8", "--force"] + extra_args,
                    assert_output="deprecated" if deprecated else False,
                    assert_output_only_at_end=False,
                )
                with univ_open(dest_file, "r") as f:
                    compiled = f.read()
                assert ('TypeVar("_coconut_typevar_T_0", infer_variance=True)' in compiled) is expect_infer, (extra_args, directive, config, compiled)
                if sys.version_info >= (3, 8):
                    call_python([dest_file])
        finally:
            shutil.rmtree(variance_dir)

    # (Python 3.4 needs asyncio.coroutine when the header loads, and other implementations may import these modules on their own)
    if (CPYTHON or PYPY) and (PY35 or PY2):
        def test_lazy_header_imports(self):
            # compiled code shouldn't spend time importing modules like asyncio, typing, and multiprocessing when it starts up unless it uses them
            lazy_dir = tempfile.mkdtemp()
            try:
                src_file = os.path.join(lazy_dir, "lazy_imports.coco")
                dest_file = os.path.join(lazy_dir, "lazy_imports.py")
                with univ_open(src_file, "w") as f:
                    f.write(
                        "import sys\n"
                        "assert 'asyncio' not in sys.modules, 'asyncio was imported on startup'\n"
                        "assert 'multiprocessing' not in sys.modules, 'multiprocessing was imported on startup'\n"
                        + ("assert 'typing' not in sys.modules, 'typing was imported on startup'\n" if CPYTHON and PY37 else "")
                        + "pickle_was_imported = 'pickle' in sys.modules or 'cPickle' in sys.modules\n"
                        "assert thread_map((.+1), range(3)) |> list == [1, 2, 3]\n"
                        "assert 'multiprocessing' in sys.modules\n"
                        + (
                            "assert not pickle_was_imported, 'pickle was imported on startup'\n"
                            "@recursive_generator\n"
                            "def twice(it) = it :: it\n"
                            "assert twice([1]) |> list == [1, 1]\n"
                            "assert twice([1]) is twice([1])\n"
                            "assert 'pickle' in sys.modules or 'cPickle' in sys.modules\n"
                            if CPYTHON else ""
                        )
                        + "print('<success>')\n"
                    )
                call_coconut([src_file, "--force"])
                # -S keeps site from importing anything else
                call_python(["-S", dest_file], assert_output=True)
            finally:
                shutil.rmtree(lazy_dir)

    if PY37:
        def test_run_file_bytecode_cache(self):
            # running a compiled file caches its bytecode, but never runs stale bytecode, even after rewriting the file within the same second
            cache_dir = tempfile.mkdtemp()
            try:
                py_file = os.path.join(cache_dir, "cached.py")
                for i in range(3):
                    with univ_open(py_file, "w") as f:
                        # (the same size every time)
                        f.write("import sys\nresult = (" + str(i) + ", __name__, sys.modules['__main__'].__dict__ is globals())\n")
                    assert run_file(py_file)["result"] == (i, "__main__", True)
                if not sys.dont_write_bytecode:
                    assert os.listdir(os.path.join(cache_dir, "__pycache__"))
            finally:
                shutil.rmtree(cache_dir)

        def test_header_bytecode_cache(self):
            # the interpreter caches the bytecode of the header it runs code under, but never runs stale or broken bytecode
            from coconut.util import compile_cached
            from coconut.compiler import Compiler
            cache_dir = tempfile.mkdtemp()
            try:
                cache_path = os.path.join(cache_dir, "__pycache__", "header.pyc")
                for i in range(3):
                    # (the same size every time, and both compiled and then loaded from the cache)
                    for _ in range(2):
                        code_vars = {}
                        exec(compile_cached("result = " + str(i) + "\n", "<string>", cache_path), code_vars)
                        assert code_vars["result"] == i
                header = Compiler().getheader("code")
                uncached_code = compile_cached(header, "<string>", None)
                assert compile_cached(header, "<string>", cache_path) == uncached_code
                assert compile_cached(header, "<string>", cache_path) == uncached_code
                # (nor bytecode that tracebacks would show under another filename)
                assert compile_cached(header, "<other>", cache_path).co_filename == "<other>"
                assert compile_cached(header, "<string>", cache_path) == uncached_code
                if not sys.dont_write_bytecode:
                    with open(cache_path, "rb") as cache_file:
                        cached = cache_file.read()
                    with open(cache_path, "wb") as cache_file:
                        cache_file.write(cached[:16] + b"\xff")
                    assert compile_cached(header, "<string>", cache_path) == uncached_code
            finally:
                shutil.rmtree(cache_dir)

    def test_format(self):
        format_dir = tempfile.mkdtemp()
        dest_dir = tempfile.mkdtemp()
        try:
            messy_file = os.path.join(format_dir, "messy.coco")
            clean_file = os.path.join(format_dir, "clean.coco")
            messy = "def f( x ) = x+1\r\nclass A:\r\n\r\n    y=[1,2]\r\n"
            clean = "def f(x) = x + 1\n\n\nclass A:\n    y = [1, 2]\n"
            with univ_open(messy_file, "w", newline="") as f:
                f.write(messy)
            with univ_open(clean_file, "w", newline="") as f:
                f.write(clean)
            # --format-check shows what --format would change, and still compiles
            call_coconut(
                [format_dir, "--format-check", "--force"],
                assert_output="-def f( x ) = x+1",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=1,
            )
            with univ_open(messy_file, "r", newline="") as f:
                assert f.read() == messy
            assert os.path.exists(os.path.join(format_dir, "messy.py"))
            # python -m coconut.formatter takes any number of files (as the pre-commit hooks pass them)
            call_python(
                ["-m", "coconut.formatter", "--check", clean_file, messy_file],
                assert_output="-def f( x ) = x+1",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=1,
            )
            with univ_open(messy_file, "r", newline="") as f:
                assert f.read() == messy
            call_python(["-m", "coconut.formatter", clean_file])
            # (with --no-write, more sources are given with --and)
            call_coconut(
                [clean_file, "--no-write", "--format-check", "--and", messy_file],
                assert_output="-def f( x ) = x+1",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=1,
            )
            # --format formats, and then compiles
            call_coconut([format_dir, dest_dir, "--format", "--force"])
            # (the file's line endings are kept)
            with univ_open(messy_file, "r", newline="") as f:
                assert f.read() == clean.replace("\n", "\r\n")
            with univ_open(clean_file, "r", newline="") as f:
                assert f.read() == clean
            assert os.path.exists(os.path.join(dest_dir, "messy.py"))
            call_coconut([format_dir, "--format-check", "--no-write"])
            call_python(["-m", "coconut.formatter", "--check", messy_file, clean_file, format_dir])
            # (including some that --strict wouldn't allow otherwise)
            old_style_file = os.path.join(format_dir, "old_style.coco")
            with univ_open(old_style_file, "w") as f:
                f.write("class A(object):\n    f = lambda self, x: \\\n        x ?? 1 == 1;\ny = 1\n")
            call_coconut([old_style_file, "--strict", "--format", "--force"])
            with univ_open(old_style_file, "r") as f:
                assert f.read() == "class A:\n    f = (\n        (self, x) =>\n        (x ?? 1) == 1\n    )\n\n\ny = 1\n"
            # files that don't compile can't be formatted
            broken_file = os.path.join(format_dir, "broken.coco")
            with univ_open(broken_file, "w") as f:
                f.write("def f( x ) =\n")
            call_python(
                ["-m", "coconut.formatter", broken_file, messy_file],
                assert_output="Couldn't format",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=1,
            )

            # python -m coconut.formatter - formats standard input to standard output (for editors)
            import subprocess

            def format_stdin(code, args=[]):
                proc = subprocess.Popen(
                    [sys.executable, "-m", "coconut.formatter"] + args + ["-"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=format_dir,
                )
                stdout, stderr = proc.communicate(code.encode("utf-8"))
                return proc.returncode, stdout.decode("utf-8"), stderr.decode("utf-8")

            retcode, stdout, stderr = format_stdin(messy)
            assert retcode == 0, stderr
            assert stdout == clean.replace("\n", "\r\n"), stdout
            # (with nothing but the formatted code on standard output, even if formatting fails)
            retcode, stdout, stderr = format_stdin("def f( x ) =\n")
            assert retcode == 1 and not stdout and "CoconutParseError" in stderr, (retcode, stdout, stderr)
            retcode, stdout, stderr = format_stdin(messy, ["--check"])
            assert retcode == 1 and "-def f( x ) = x+1" in stdout, (retcode, stdout, stderr)
            retcode, stdout, stderr = format_stdin(clean, ["--check"])
            assert retcode == 0 and not stdout, (retcode, stdout, stderr)
        finally:
            shutil.rmtree(format_dir)
            shutil.rmtree(dest_dir)

    def test_format_notebook(self):
        def code_cell(source, metadata={}, **kwargs):
            outputs = [{"name": "stdout", "output_type": "stream", "text": ["\u00e9  \n", "\"source\": [\"x=1\"]"]}]
            return dict({"cell_type": "code", "execution_count": 3, "id": "a", "metadata": metadata, "outputs": outputs, "source": source}, **kwargs)

        def with_sources(notebook, sources):
            """Get the contents of a notebook with the sources of some of its cells changed."""
            cells = [dict(cell, source=sources.get(i, cell["source"])) for i, cell in enumerate(notebook["cells"])]
            return dict(notebook, cells=cells)

        coconut_notebook = {
            "cells": [
                {"cell_type": "markdown", "metadata": {}, "source": ["# x=1"]},
                code_cell(["%matplotlib  inline\n", "import os,sys\n", "!echo  it's  {x}\n", "files  =  !ls  \\\n", "   -a\n", "os.path?\n", "x=1|>str\n", "\n"]),
                code_cell(["def f(x)=x+1\n", "operator <+>\n", "def (a) <+> (b)=a+b"]),
                code_cell(["1<+>2  ;"]),
                # (cells that don't compile are left as they are, and so is anything that isn't Coconut)
                code_cell(["x  =\n"]),
                code_cell(["%%bash\n", "x  =  1\n"]),
                code_cell(["%%time\n", "if x:\n", "  %time   f(  1)\n", "  f( '\u00e9\t\U0001f600' )\n", "  y=1"]),
                code_cell("x=1\ny  =  2\n"),
                code_cell(["x=1\n"], metadata={"vscode": {"languageId": "sql"}}),
                code_cell([]),
                code_cell(["x = 1"]),
                code_cell(["await f( )"]),
                code_cell(["  !ls\r\n", "  x=1\r\n", "  x"]),
                # (custom operators can have a backslash in them, and be imported on several lines)
                code_cell(["operator <\\>\n", "from ops import (f,\n", "  operator \\/)"]),
                code_cell(["1<\\>2\\/3"]),
            ],
            "metadata": {"kernelspec": {"display_name": "Coconut", "language": "coconut", "name": "coconut"}, "x=1": 1.50},
            "nbformat": 4,
            "nbformat_minor": 5,
        }
        formatted_sources = {
            1: ["%matplotlib  inline\n", "import os, sys\n", "!echo  it's  {x}\n", "files = !ls  \\\n", "   -a\n", "os.path?\n", "x = 1 |> str"],
            2: ["def f(x) = x + 1\n", "operator <+>\n", "def (a) <+> (b) = a + b"],
            3: ["1 <+> 2;"],
            6: ["%%time\n", "if x:\n", "    %time   f(  1)\n", "    f('\u00e9\t\U0001f600')\n", "    y = 1"],
            7: "x = 1\ny = 2",
            11: ["await f()"],
            # (IPython lets all of a cell be indented)
            12: ["!ls\r\n", "x = 1\r\n", "x"],
            14: ["1 <\\> 2 \\/ 3"],
        }
        python_notebook = {
            "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
            "cells": [
                code_cell(["x=1\n", "%load_ext coconut"]),
                code_cell(["%%coconut --strict\n", "\n", "x  |>  print"]),
                code_cell(["%%time\n", "%%coconut\n", "def f( x ) = x"]),
                code_cell(["%%html\n", "<b  >"]),
            ],
        }
        formatted_python_sources = {1: ["%%coconut --strict\n", "x |> print"], 2: ["%%time\n", "%%coconut\n", "def f(x) = x"]}
        no_coconut_notebook = dict(python_notebook, cells=python_notebook["cells"][3:])

        temp_dir = tempfile.mkdtemp()
        try:
            notebook_file = os.path.join(temp_dir, "notebook.ipynb")

            def write(contents):
                with univ_open(notebook_file, "wb") as f:
                    f.write(contents.encode("utf-8"))

            def read():
                with univ_open(notebook_file, "rb") as f:
                    return f.read().decode("utf-8")

            # everything but the code stays how it was written, whatever wrote it
            for dump in (
                lambda notebook: json.dumps(notebook, indent=1, ensure_ascii=False, sort_keys=True, separators=(",", ": ")) + "\n",
                lambda notebook: json.dumps(notebook, indent=4, separators=(",", ": "), sort_keys=PY2),
                lambda notebook: json.dumps(notebook, separators=(",", ":"), ensure_ascii=False, sort_keys=PY2),
                lambda notebook: json.dumps(notebook, sort_keys=True) + "\n\n",
            ):
                for notebook, sources, retcode in (
                    (coconut_notebook, formatted_sources, 1),
                    (python_notebook, formatted_python_sources, 0),
                    (no_coconut_notebook, {}, 0),
                ):
                    original, expected = dump(notebook), dump(with_sources(notebook, sources))
                    write(original)
                    call_python(
                        ["-m", "coconut.formatter", notebook_file],
                        assert_output="notebook.ipynb:cell 5 (doesn't compile)" if retcode else "",
                        assert_output_only_at_end=False,
                        check_errors=False,
                        expect_retcode=retcode,
                    )
                    assert read() == expected, (read(), expected)
                    # (and formatting it again doesn't change anything)
                    write(expected)
                    call_coconut([temp_dir, "--format"], check_errors=False)
                    assert read() == expected, (read(), expected)

            # notebooks in folders are formatted along with everything else, but not compiled
            write(json.dumps(python_notebook, sort_keys=True))
            for source in (temp_dir, notebook_file):
                call_coconut([source, "--format-check"], assert_output="-def f( x ) = x", assert_output_only_at_end=False, check_errors=False, expect_retcode=1)
                assert read() == json.dumps(python_notebook, sort_keys=True)
            call_coconut([temp_dir, "--format"])
            assert read() == json.dumps(with_sources(python_notebook, formatted_python_sources), sort_keys=True)
            call_coconut([notebook_file, "--format"])
            assert os.listdir(temp_dir) == ["notebook.ipynb"]
            call_coconut([notebook_file], assert_output="can't compile notebook", assert_output_only_at_end=False, check_errors=False, expect_retcode=1)
            write("{'cells': 'coconut'")
            call_coconut([notebook_file, "--format"], assert_output="couldn't read notebook", assert_output_only_at_end=False, check_errors=False, expect_retcode=1)

            # editors can also format a notebook on standard input
            import subprocess
            proc = subprocess.Popen(
                [sys.executable, "-m", "coconut.formatter", "-", "--stdin-filename", "x.ipynb"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=temp_dir,
            )
            stdout, stderr = proc.communicate(json.dumps(coconut_notebook, sort_keys=True).encode("utf-8"))
            assert proc.returncode == 0 and b"x.ipynb:cell 5" in stderr, (proc.returncode, stderr)
            assert stdout.decode("utf-8") == json.dumps(with_sources(coconut_notebook, formatted_sources), sort_keys=True), stdout
        finally:
            shutil.rmtree(temp_dir)

    def test_format_line_length(self):
        format_dir = tempfile.mkdtemp()
        try:
            long_file = os.path.join(format_dir, "long.coco")
            long_code = "value = some_function(argument_number_one, argument_number_two, argument_number_three, x)\n"
            split_code = "value = some_function(\n    argument_number_one, argument_number_two, argument_number_three, x\n)\n"

            def format_long_file_with(cmd, expected, **kwargs):
                with univ_open(long_file, "w") as f:
                    f.write(long_code)
                cmd(kwargs.pop("args", []) + [long_file] + kwargs.pop("more_args", []), **kwargs)
                with univ_open(long_file, "r") as f:
                    assert f.read() == expected

            # lines are split when they're 90 characters or longer by default, or --line-length
            format_long_file_with(call_python, long_code, args=["-m", "coconut.formatter"])
            format_long_file_with(call_python, split_code, args=["-m", "coconut.formatter", "--line-length", "88"])
            format_long_file_with(call_coconut, split_code, more_args=["--no-write", "--format", "--line-length=88"])
            call_python(
                ["-m", "coconut.formatter", "--line-length", "0", long_file],
                assert_output="expected a positive integer",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=2,
            )
            # or the line-length in the project's [tool.coconut] configuration (unless --line-length says otherwise)
            with univ_open(os.path.join(format_dir, "pyproject.toml"), "w") as config_file:
                config_file.write("[tool.coconut]\nline-length = 88\n")
            format_long_file_with(call_python, split_code, args=["-m", "coconut.formatter"])
            format_long_file_with(call_coconut, split_code, more_args=["--no-write", "--format"])
            format_long_file_with(call_coconut, long_code, more_args=["--no-write", "--format", "--line-length", "200"])
            # (which doesn't matter when compiling without --format)
            call_coconut([long_file, "--no-write"])
            call_coconut(
                [long_file, "--no-write", "--line-length", "88"],
                assert_output="extraneous --line-length",
                assert_output_only_at_end=False,
                check_errors=False,
            )
        finally:
            shutil.rmtree(format_dir)

    def test_project_config(self):
        from coconut.exceptions import CoconutException
        from coconut.project_config import parse_table, _fallback_parse_table, find_project_config, load_project_config
        toml_text = (
            '[project]\nname = "pkg"\n\n'
            '[tool.coconut]  # comment\ntarget = "3.10"\npure = true\nno-tco = false\n\n'
            '[tool.other]\nstrict = true\n'
        )
        expected = {"target": "3.10", "pure": True, "no-tco": False}
        assert parse_table(toml_text, ("tool", "coconut")) == expected
        assert _fallback_parse_table(toml_text, ("tool", "coconut"), "<test>") == expected
        # (without a TOML library, an array of tables ends the table before it too)
        assert _fallback_parse_table(toml_text + "\n[[tool.mypy.overrides]]  # comment\nmodule = ['a']\n", ("tool", "coconut"), "<test>") == expected
        assert parse_table("[project]\n", ("tool", "coconut")) == {}
        for table_toml, expected_table in [
            ("tool.coconut.strict = true", {"strict": True}),
            ('tool.coconut = {strict = true, target = "3.1, 0"}  # comment', {"strict": True, "target": "3.1, 0"}),
            ("[tool]\ncoconut.strict = true\ncoconut.line-length = 80\n[tool.other]\npure = true", {"strict": True, "line-length": 80}),
            ("[tool]\ncoconut = { strict = false }", {"strict": False}),
            ("[tool . \"coconut\"]\n'strict' = true", {"strict": True}),
            ("tool.other.x = [1,\n2]\n\"tool\".coconut.pure = true", {"pure": True}),
            ("tool.coconut = {}", {}),
            ("tool = {other = {x = [1]}}", {}),
            ("[project]\ntool.coconut.strict = true", {}),
            ('x = """\ntool.coconut.strict = true\n"""', {}),
        ]:
            assert parse_table(table_toml, ("tool", "coconut")) == expected_table, table_toml
            assert _fallback_parse_table(table_toml, ("tool", "coconut"), "<test>") == expected_table, table_toml
        for bad_toml in ("tool.coconut.strict = maybe", "tool.coconut = {strict = [1]}", "[tool]\ncoconut = 1", "[tool.coconut]\nstrict"):
            try:
                _fallback_parse_table(bad_toml, ("tool", "coconut"), "<test>")
            except CoconutException as err:
                assert "could not parse line in [tool.coconut]" in str(err), err
            else:
                assert False, bad_toml

        proj_dir = tempfile.mkdtemp()
        try:
            src_dir = os.path.join(proj_dir, "src")
            os.mkdir(src_dir)
            with univ_open(os.path.join(proj_dir, "pyproject.toml"), "w") as config_file:
                config_file.write('[tool.coconut]\nstrict = true\npure = true\ntarget = "3.10"\n')
            assert find_project_config(src_dir) == {"strict": True, "pure": True, "target": "3.10"}
            impure_file = os.path.join(src_dir, "impure.coco")
            with univ_open(impure_file, "w") as impure:
                impure.write("x = 1\nx = 2\n")
            # (what an error says to do about it depends on what turned it on)
            in_config = "remove '{key}' from [tool.coconut] in pyproject.toml to ".format
            for flags, pure_msg in (([], in_config(key="pure")), (["--pure"], "remove --pure to ")):
                for expected in ("disallowed reassignment", "(" + pure_msg + "dismiss; " + in_config(key="strict") + "downgrade to a warning)"):
                    call_coconut(
                        [impure_file, "--no-write"] + flags,
                        assert_output=expected,
                        assert_output_only_at_end=False,
                        check_errors=False,
                        expect_retcode=1,
                    )
            # line-length has to be a positive integer
            line_length_config = os.path.join(proj_dir, "line_length.toml")
            with univ_open(line_length_config, "w") as config_file:
                config_file.write('[tool.coconut]\nline-length = 100\n')
            assert load_project_config(line_length_config) == {"line_length": 100}
            bad_line_length_config = os.path.join(proj_dir, "bad_line_length.toml")
            with univ_open(bad_line_length_config, "w") as config_file:
                config_file.write('[tool.coconut]\nline-length = "100"\n')
            try:
                load_project_config(bad_line_length_config)
            except CoconutException as err:
                assert "must be a positive integer" in str(err), err
            else:
                assert False, "expected an invalid line-length to be an error"
            # a pyproject.toml without a [tool.coconut] table means no configuration
            with univ_open(os.path.join(proj_dir, "pyproject.toml"), "w") as config_file:
                config_file.write('[project]\nname = "pkg"\n')
            call_coconut([impure_file, "--no-write"])
        finally:
            shutil.rmtree(proj_dir)

    def test_import_hook_preserves_stdin(self):
        # importing a Coconut module shouldn't consume (and execute) the program's piped stdin
        with using_temp_files({"stdin_hook_mod.coco": "x = 1 |> (.+1)\n"}) as temp_dir:
            code = (
                "import sys, coconut.api; import stdin_hook_mod; "
                + "assert stdin_hook_mod.x == 2; assert 'HIJACKED' in sys.stdin.read(); print('<success>')"
            )
            process = subprocess.Popen([sys.executable, "-c", code], cwd=temp_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            stdout, _ = process.communicate(b"print('HIJACKED')\n")
            assert process.returncode == 0 and stdout.split() == [b"<success>"], stdout

    def test_api(self):
        call_python(["-c", 'from coconut.api import parse; exec(parse("' + coconut_snip + '"))'], assert_output=True)

    def test_get_ref_is_lazy(self):
        # every reference is looked up with get_ref, so it mustn't do work like repr of what's stored
        #  (which, for a function, includes the whole source and its scopes) just in case of an error
        from coconut.compiler import Compiler

        class NoRepr(object):
            def __repr__(self):
                raise AssertionError("get_ref shouldn't repr the data of a reference of the right type")

        comp = Compiler()
        index = comp.add_ref("func", NoRepr())
        assert isinstance(comp.get_ref("func", index), NoRepr)

    def test_import_hook(self):
        with using_sys_path(src):
            with using_paths(runnable_compiled_loc, importable_compiled_loc):
                with using_coconut():
                    auto_compilation(True)
                    import runnable
                    if not PY2:  # triggers a weird metaclass conflict
                        reload(runnable)
        assert runnable.success == "<success>"

    def test_import_hook_errors(self):
        # a module that doesn't compile should raise a SyntaxError that says where it is, as a Python module does, rather than
        #  exiting, which would lose everything in an interactive session
        with using_temp_files({
            "bad_module.coco": "x = 5\ny = x |>\n",
            "bad_pkg/__init__.coco": "from .bad_submodule import x\n",
            "bad_pkg/bad_submodule.coco": "x = 5 5\n",
            "try_import.py": """
import os
import coconut.api
for module in "bad_module", "bad_pkg":
    try:
        __import__(module)
    except SyntaxError as err:
        print(os.path.basename(err.filename) + ":" + str(err.lineno) + " " + err.text.strip() + ": " + err.msg[:22])
coconut.api.auto_compilation(args=["--not-an-arg"])
try:
    import bad_module
except SyntaxError as err:
    print("<success>")
""",
        }) as temp_dir:
            stdout, stderr, retcode = call_output([sys.executable, "try_import.py"], cwd=temp_dir, color=False)
            assert retcode == 0, (stdout, stderr)
            assert stdout.splitlines() == [
                "bad_module.coco:2 y = x |>: expected an expression",
                "bad_submodule.coco:1 x = 5 5: expected ',' or an ope",
                "<success>",
            ], (stdout, stderr)
            assert "unrecognized arguments: --not-an-arg" in stderr, stderr
            assert "expected" not in stderr, stderr

    if PY35:
        def test_import_hook_target(self):
            # what's run with coconut -c, what's piped into coconut, and what either imports are only compiled to be run by this Python, unless
            #  there's a --target
            await_code = "import asyncio\nasync def f(x) = x\nasync def g(x) = await f(x)\n'<success>' |> g |> asyncio.new_event_loop().run_until_complete |> print\n"
            call(["coconut", "-c", await_code], assert_output=True)
            process = subprocess.Popen([sys.executable, "-m", "coconut"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            stdout, _ = process.communicate(await_code.encode("utf-8"))
            assert process.returncode == 0 and stdout.split() == [b"<success>"], stdout
            call(
                ["coconut", "--target", "universal", "-c", await_code],
                assert_output="await requires a specific target",
                assert_output_only_at_end=False,
                check_errors=False,
                expect_retcode=1,
            )
            with using_temp_files({"uses_await.coco": "async def f(x) = await x\nresult = '<success>'\n"}) as temp_dir:
                import_args = ["-c", "import uses_await; print(uses_await.result)"]
                call(["coconut"] + import_args, assert_output=True, cwd=temp_dir)
                call(
                    ["coconut", "--target", "universal"] + import_args,
                    assert_output="await requires a specific target",
                    assert_output_only_at_end=False,
                    check_errors=False,
                    expect_retcode=1,
                    cwd=temp_dir,
                )

    def test_import_hook_python_modules(self):
        # the Python modules and data files in a package have to work when its Coconut modules are compiled to __coconut_cache__
        with using_temp_files({
            "mixed_pkg/__init__.coco": "from .plain import plus_one\nx = 1 |> plus_one\n",
            "mixed_pkg/helper.coco": "def helper(x) = x |> (.*2)\n",
            "mixed_pkg/plain.py": "from .helper import helper\nfrom . import helper as helper_mod\ndef plus_one(x): return x + 1\n",
            "mixed_pkg/data.txt": "data\n",
            "mixed_pkg/python_only/__init__.py": "",
            "mixed_pkg/python_only/mod.py": "from ..helper import helper\nfrom .inner import y\nz = helper(y)\n",
            "mixed_pkg/python_only/inner.coco": "y = 5 |> (.+1)\n",
            "mixed_pkg/namespace/coconut_mod.coco": "a = 1 |> (.+1)\n",
            "mixed_pkg/namespace/python_mod.py": "b = 3\n",
            "mixed_pkg/sub/__init__.coco": "from . import python_mod  # NOQA\nfrom .. import plain  # NOQA\n",
            "mixed_pkg/sub/python_mod.py": "",
            # (this isn't in the package that gets imported, even though it's first on sys.path)
            "first/mixed_pkg/shadowed.coco": "x = 1\n",
            "try_import.py": """
import os
import sys
import pkgutil
sys.path.insert(0, os.path.join(os.getcwd(), "first"))
import coconut.api
import mixed_pkg
from mixed_pkg import plain
assert mixed_pkg.x == 2 and plain.helper(2) == 4 and plain.helper_mod is sys.modules["mixed_pkg.helper"]
package_dir = os.path.join(os.path.realpath(os.getcwd()), "mixed_pkg")
assert os.path.realpath(mixed_pkg.__file__.replace(".pyc", ".py")) == os.path.join(package_dir, "__init__.py"), mixed_pkg.__file__  # (Python 2 gives the .pyc the second time)
assert os.path.realpath(mixed_pkg.__path__[0]) == package_dir, mixed_pkg.__path__
import mixed_pkg.python_only.mod
assert mixed_pkg.python_only.mod.z == 12
import mixed_pkg.sub
assert mixed_pkg.sub.python_mod is sys.modules["mixed_pkg.sub.python_mod"] and mixed_pkg.sub.plain is plain
assert pkgutil.get_data("mixed_pkg", "data.txt").strip() == b"data"
modules = [name for _, name, _ in pkgutil.walk_packages(mixed_pkg.__path__, "mixed_pkg.") if not name.endswith(".__coconut__")]
assert sorted(modules) == [
    "mixed_pkg." + name for name in ("helper", "plain", "python_only", "python_only.inner", "python_only.mod", "sub", "sub.python_mod")
    if coconut.api.coconut_importer.cache_dir is None or name != "python_only.inner"
], modules
try:
    import mixed_pkg.shadowed
except ImportError:
    pass
else:
    assert False, mixed_pkg.shadowed
if sys.version_info >= (3, 3):
    import mixed_pkg.namespace.coconut_mod, mixed_pkg.namespace.python_mod
    assert mixed_pkg.namespace.coconut_mod.a == 2 and mixed_pkg.namespace.python_mod.b == 3
if sys.version_info >= (3, 4):
    from importlib import reload
if sys.version_info >= (3, 10):
    from importlib.resources import files
    assert files("mixed_pkg").joinpath("data.txt").read_text().strip() == "data"
for module in plain, mixed_pkg.helper, mixed_pkg.sub, mixed_pkg:
    reload(module)
print("<success>")
""",
        }) as temp_dir:
            for _ in range(2):
                call([sys.executable, "try_import.py"], cwd=temp_dir, assert_output=True)

    if sys.version_info >= (3, 4):
        def test_import_hook_path_order(self):
            # as in Python, what comes first on sys.path is what gets imported (the current directory, which isn't on it when running
            #  a script in another one, comes last)
            with using_temp_files({
                "scripts/try_import.py": (
                    "import coconut.api, sys, os\n"
                    "sys.modules.pop('sched', None)\n"
                    "import sched, in_both, only_in_cwd\n"
                    "assert hasattr(sched, 'scheduler') and in_both.x == 'python' and only_in_cwd.x == 'coconut'\n"
                    "sys.modules.pop('in_both')\n"
                    "sys.path.insert(0, os.getcwd())\n"
                    "import in_both\n"
                    "assert in_both.x == 'coconut'\n"
                    "print('<success>')\n"
                ),
                "scripts/in_both.py": "x = 'python'\n",
                "in_both.coco": "x = 'coconut'\n",
                "only_in_cwd.coco": "x = 'coconut'\n",
                "sched.coco": "x = 'coconut'\n",
            }) as temp_dir:
                call([sys.executable, os.path.join("scripts", "try_import.py")], cwd=temp_dir, assert_output=True)

    def test_import_hook_broken_module(self):
        # as in Python, a module that doesn't compile only matters if it's imported
        with using_temp_files({
            "broken_mod_pkg/__init__.coco": "from .good import f\nx = f(1)\n",
            "broken_mod_pkg/good.coco": "def f(x) = x + 1\n",
            "broken_mod_pkg/broken.coco": "import os\nx = 5 5\n",
            "broken_mod_pkg/broken_later.coco": "import os\ndef f() = 1\nnonlocal x\n",
            "broken_mod_pkg/sub/__init__.coco": "x = 1\n",
            "broken_mod_pkg/sub/broken.coco": "y = |>\n",
            "broken_mod_app/__main__.coco": "from good import f\nf(1) |> print\nimport broken  # NOQA\n",
            "broken_mod_app/good.coco": "def f(x) = x + 1\n",
            "broken_mod_app/broken.coco": "y = |>\n",
            "try_import.py": """
import os
import sys
from importlib import import_module
import coconut.api
# (--jobs runs this again in each process it starts)
if __name__ == "__main__":
    coconut.api.auto_compilation(args=sys.argv[1:])
    import broken_mod_pkg
    assert broken_mod_pkg.x == 2
    for module in "broken", "sub", "broken_later", "sub.broken":
        try:
            import_module("broken_mod_pkg." + module)
        except SyntaxError as err:
            print(module + ": " + os.path.basename(err.filename or "") + ":" + str(err.lineno))
        else:
            print(module + ": imported")
""",
        }) as temp_dir:
            for args in [], [], ["--no-cache"], ["--jobs", "2"]:
                stdout, stderr, retcode = call_output([sys.executable, "try_import.py"] + args, cwd=temp_dir, color=False)
                assert retcode == 0, (stdout, stderr)
                if "--jobs" not in args:
                    assert "Error" not in "".join(stderr), (stdout, stderr)
                assert "".join(stdout).splitlines() == [
                    "broken: broken.coco:2",
                    "sub: imported",
                    "broken_later: broken_later.coco:3",
                    "sub.broken: broken.coco:1",
                ], (stdout, stderr)
            stdout, stderr, retcode = call_output(["coconut-run", "broken_mod_app"], cwd=temp_dir, color=False)
            assert retcode == 1, (stdout, stderr)
            assert "".join(stdout).splitlines()[:1] == ["2"], (stdout, stderr)
            assert "broken.coco" in "".join(stderr) and "Coconut exiting" not in "".join(stdout), (stdout, stderr)

    if sys.version_info >= (3, 4):
        def test_import_hook_recorded_errors(self):
            # a file that doesn't compile is only parsed again (even in another process) once it or how it's compiled changes
            with using_temp_files({
                "recorded_pkg/__init__.coco": "x = 1\n",
                "recorded_pkg/broken.coco": "# comment\nx = 5 5  # π\n",
                "try_import.py": """
import sys
import coconut.api
from coconut.compiler import Compiler
parse_package, parsed = Compiler.parse_package, []
def noting_parse_package(self, code, **kwargs):
    parsed.append(kwargs["codepath"].rpartition("recorded_pkg")[-1][1:])
    return parse_package(self, code, **kwargs)
Compiler.parse_package = noting_parse_package
coconut.api.auto_compilation(args=sys.argv[1:])
import recorded_pkg
try:
    import recorded_pkg.broken as broken
except SyntaxError as err:
    print(ascii((err.msg, err.lineno, err.offset, err.text, err.args)) + " " + str("bytes" in err.filename))
else:
    print("imported " + str(broken.x))
print(" ".join(sorted(parsed)))
""",
            }) as temp_dir:
                def try_import(*args):
                    stdout, stderr, retcode = call_output([sys.executable, "try_import.py"] + list(args), cwd=temp_dir, color=False)
                    assert retcode == 0, (stdout, stderr)
                    return "".join(stdout).splitlines()
                first_err, first_parsed = try_import()
                assert "expected ',' or an operator" in first_err and "\\u03c0" in first_err and first_parsed == "__init__.coco broken.coco", (first_err, first_parsed)
                assert try_import() == [first_err, ""]
                assert try_import("--strict") == [first_err, "__init__.coco broken.coco"]
                assert try_import("--strict", "--no-cache") == [first_err, "broken.coco broken.coco"]
                with univ_open(os.path.join(temp_dir, "recorded_pkg", "broken.coco"), "w") as broken_file:
                    broken_file.write("x = 5\n")
                assert try_import("--strict") == ["imported 5", "broken.coco"]
                assert try_import("--strict") == ["imported 5", ""]
                assert not any(name.endswith(".err") for name in os.listdir(os.path.join(temp_dir, "recorded_pkg", "__coconut_cache__")))

    # (this uses the permissions of directories, which chmod doesn't change on Windows)
    if sys.version_info >= (3, 7) and not WINDOWS:
        def test_unwritable_cache(self):
            # where __coconut_cache__ can't be used, what's compiled goes in a directory that only the user can write to instead
            with using_temp_files({
                "app/main.coco": """
import os.path
import sys
import app_mod
import app_pkg
import app_pkg.sub.mod as sub_mod
from importlib.resources import read_text
for mod in app_mod, app_pkg, sub_mod:
    assert os.path.isfile(os.path.splitext(mod.__file__)[0] + ".coco"), mod.__file__
print(sub_mod.data, read_text("app_pkg.sub", "data.txt"), app_mod.x, os.path.relpath(__file__), sys.argv[1:])
""",
                "app/app_mod.coco": "x = 1 |> (.+1)\n",
                "app/app_pkg/__init__.coco": "x = 1\n",
                "app/app_pkg/__main__.coco": "import os.path\nfrom app_pkg.sub.mod import data\nprint(data, os.path.relpath(__file__))\n",
                "app/app_pkg/sub/__init__.coco": "x = 1\n",
                "app/app_pkg/sub/mod.coco": "import os.path\nwith open(os.path.join(os.path.dirname(__file__), 'data.txt')) as f:\n    data = f.read()\n",
                "app/app_pkg/sub/data.txt": "data",
                "home/file.txt": "",
            }) as temp_dir:
                app_dir = os.path.join(temp_dir, "app")
                home_dir = os.path.join(temp_dir, "home")
                caches_dir = os.path.join(home_dir, *(["Library", "Caches"] if sys.platform == "darwin" else [".cache"]))
                user_cache = os.path.join(caches_dir, "coconut", "compiled")
                env = os.environ.copy()
                env.pop("XDG_CACHE_HOME", None)
                env["HOME"] = home_dir

                def compiled_in(directory):
                    return dict(
                        (path, os.stat(path).st_mtime_ns)
                        for dirpath, _, filenames in os.walk(directory)
                        for path in (os.path.join(dirpath, name) for name in filenames)
                        if path.endswith(".py")
                    )

                def run(expected="data data 2 main.py ['1']", args=("main.coco", "1")):
                    stdout, stderr, retcode = call_output(["coconut-run"] + list(args), cwd=app_dir, env=env, color=False)
                    assert retcode == 0 and "".join(stdout).strip() == expected, (stdout, stderr)

                # in a directory like /tmp, anyone could have made __coconut_cache__, so it's only used if it's ours
                pkg_dir = os.path.join(app_dir, "app_pkg")
                for directory in (app_dir, pkg_dir):
                    os.chmod(directory, 0o1777)
                run()
                assert len(compiled_in(app_dir)) == 7 and not os.path.exists(user_cache), compiled_in(app_dir)
                for directory in (app_dir, pkg_dir):
                    cache_dir = os.path.join(directory, "__coconut_cache__")
                    os.chmod(cache_dir, 0o777)
                    self.break_compiled(compiled_in(cache_dir))
                old_umask = os.umask(0o002)  # (which makes directories that the user's group can write to)
                try:
                    run()
                finally:
                    os.umask(old_umask)
                compiled = compiled_in(user_cache)
                assert len(compiled) == 7, compiled
                for directory in (user_cache, os.path.dirname(user_cache)):
                    assert os.stat(directory).st_mode & 0o777 == 0o700, directory
                run()
                run("data " + os.path.join("app_pkg", "__main__.py"), ["app_pkg"])
                assert compiled_in(user_cache) == compiled
                # if anyone else could have written to that, it isn't used either
                os.chmod(user_cache, 0o777)
                self.break_compiled(compiled)
                run()
                os.chmod(user_cache, 0o700)
                shutil.rmtree(user_cache)

                # what can't be written to is only used if everything's already compiled there (and an administrator can write anywhere)
                if os.getuid() == 0:
                    return
                for directory in (app_dir, pkg_dir):
                    shutil.rmtree(os.path.join(directory, "__coconut_cache__"))

                def set_mode(mode):
                    for dirpath, _, _ in os.walk(app_dir, topdown=False):
                        os.chmod(dirpath, mode)
                try:
                    set_mode(0o555)
                    run()
                    run("data " + os.path.join("app_pkg", "__main__.py"), ["-m", "app_pkg"])
                    call(
                        [sys.executable, "-m", "coconut.debugger", "-c", "c", "-c", "q", "-m", "app_pkg"],
                        cwd=app_dir,
                        env=env,
                        assert_output="data " + os.path.join("app_pkg", "__main__.py"),
                        assert_output_only_at_end=False,
                    )
                    assert not compiled_in(app_dir) and len(compiled_in(user_cache)) == 7
                    shutil.rmtree(user_cache)
                    set_mode(0o755)
                    run()
                    set_mode(0o555)
                    run()
                    assert not compiled_in(user_cache)
                finally:
                    set_mode(0o755)

        @staticmethod
        def break_compiled(paths):
            """Add code that raises an error to the given compiled files, which Coconut doesn't notice."""
            for path in paths:
                with open(path, "a") as compiled_file:
                    compiled_file.write("\nraise RuntimeError('this could be from anyone')\n")

    def test_unreadable_and_unwritable_files(self):
        # problems with the files themselves aren't bugs in Coconut, so they shouldn't look like it
        with using_temp_files({"mod.coco": "x = 1\n", "mod.py/file.txt": "", "encoded_pkg/__init__.coco": "x = 1 |> (.+1)\n"}) as temp_dir:
            with open(os.path.join(temp_dir, "encoded_pkg", "latin.coco"), "wb") as latin_file:
                latin_file.write(b"x = 1\ny = '\xe9'\n")
            with open(os.path.join(temp_dir, "said.coco"), "wb") as said_file:
                said_file.write(b"# coding=ascii\ny = '\xe9'\n")
            with open(os.path.join(temp_dir, "unknown.coco"), "wb") as unknown_file:
                unknown_file.write(b"#!/usr/bin/env python\n# coding: nothing\n")
            for args, expected in [
                (["mod.coco"], "mod.py'"),
                (["mod.coco", os.path.join("mod.coco", "dest")], "mod.coco"),
                (["encoded_pkg"], "encoded in UTF-8 (save the file as UTF-8 to fix) (line 2 in 'encoded_pkg{sep}latin.coco')".format(sep=os.sep)),
                (["said.coco"], "found a character that isn't encoded in ascii, which is what line 1 says that the file is in (line 2 in 'said.coco')"),
                (["unknown.coco"], "unknown encoding 'nothing' (line 2 in 'unknown.coco')"),
                (["--format-check", "encoded_pkg"], "encoded in UTF-8 (save the file as UTF-8 to fix) (line 2 in 'encoded_pkg{sep}latin.coco')".format(sep=os.sep)),
            ]:
                stdout, stderr, retcode = call_output(["coconut"] + args, cwd=temp_dir, color=False)
                stderr = "".join(stderr)
                assert retcode == 1 and expected in stderr, (args, stdout, stderr)
                assert "Traceback" not in stderr and "report this" not in stderr, (args, stdout, stderr)
            stdout, stderr, retcode = call_output([sys.executable, "-c", "import coconut.api, encoded_pkg; print(encoded_pkg.x); import encoded_pkg.latin"], cwd=temp_dir, color=False)
            assert retcode == 1 and "".join(stdout).strip() == "2", (stdout, stderr)
            assert "".join(stderr).strip().splitlines()[-1].startswith("SyntaxError: found a character that isn't encoded in UTF-8"), (stdout, stderr)

    def test_source_encodings(self):
        # as in Python, a file's encoding is what one of its first two lines says it is, while what it's compiled to is in UTF-8
        with using_temp_files({}) as temp_dir:
            for i, (coding_line, encoding, text) in enumerate((
                ("# -*- coding: latin-1 -*-\n", "latin-1", "\xe9"),
                ("#!/usr/bin/env python\n# vim: set fileencoding=shift_jis :\n", "shift_jis", "\u65e5\u672c"),
                ("# coding: iso-8859-1-unix\r\n", "latin-1", "\xe9"),
                ("\ufeff", "utf-8", "\xe9"),
                # (only one of the first two, with no code before it)
                ("\n\n# coding: latin-1\n", "utf-8", "\xe9"),
                ("y = 1\n# coding: latin-1\n", "utf-8", "\xe9"),
                # (Coconut's own encoding is for Coconut code in Python files)
                ("# coding: coconut\n", "utf-8", "\xe9"),
            )):
                name = "encoded_{i}".format(i=i)
                path = os.path.join(temp_dir, name + ".coco")
                code = coding_line + "x  = '{t}'  # {t}\ndef f(y):\n    raise ValueError(x |> len, '{t}')\nif __name__ == '__main__':\n    print(x |> map$(ord) |> list)\n".format(t=text)
                with open(path, "wb") as source_file:
                    source_file.write(code.encode(encoding))
                stdout, stderr, retcode = call_output(["coconut-run", path], cwd=temp_dir, color=False)
                assert retcode == 0 and "".join(stdout).strip() == str(list(map(ord, text))), (code, stdout, stderr)
                stdout, stderr, retcode = call_output(["coconut", path, "--quiet"], cwd=temp_dir, color=False)
                assert retcode == 0, (code, stdout, stderr)
                stdout, stderr, retcode = call_output([sys.executable, name + ".py"], cwd=temp_dir, color=False)
                assert retcode == 0 and "".join(stdout).strip() == str(list(map(ord, text))), (code, stdout, stderr)
                with univ_open(os.path.join(temp_dir, name + ".py"), "r") as compiled_file:
                    compiled = compiled_file.read()
                assert compiled.splitlines()[1] == "# -*- coding: utf-8 -*-" and "'{t}'  # {t}".format(t=text) in compiled, compiled[-1000:]
                # (Python 2 doesn't look for the encodings of the lines in tracebacks, and Python 3 would use Coconut's own encoding)
                if not PY2 and "coconut" not in coding_line:
                    os.remove(os.path.join(temp_dir, name + ".py"))
                    process = subprocess.Popen([sys.executable, "-c", "import coconut.api, {name}\n{name}.f(1)".format(name=name)], cwd=temp_dir, env=dict(os.environ, PYTHONIOENCODING="utf-8"), stderr=subprocess.PIPE)
                    _, stderr = process.communicate()
                    assert process.returncode == 1 and "      raise ValueError(x |> len, '{t}')".format(t=text) in stderr.decode("utf-8"), (code, stderr)
                # (formatting it keeps its encoding)
                process = subprocess.Popen([sys.executable, "-m", "coconut.formatter", "-"], cwd=temp_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                formatted, stderr = process.communicate(code.encode(encoding))
                assert process.returncode == 0 and "x = '{t}'  # {t}".format(t=text).encode(encoding) in formatted, (code, formatted, stderr)
                stdout, stderr, retcode = call_output(["coconut", "--format", path], cwd=temp_dir, color=False)
                assert retcode == 0, (code, stdout, stderr)
                with open(path, "rb") as source_file:
                    contents = source_file.read()
                assert contents == formatted, (contents, formatted)
                stdout, stderr, retcode = call_output(["coconut-run", path], cwd=temp_dir, color=False)
                assert retcode == 0 and "".join(stdout).strip() == str(list(map(ord, text))), (formatted, stdout, stderr)

    if PY35 and not WINDOWS:  # (making links needs special permission on Windows, where RUNNER~1 in CI's temporary directory tests the same thing)
        def test_linked_folders(self):
            # as in Python, what's found through a link is shown to be where it was found
            with using_temp_files({
                "real/linked_pkg/__init__.coco": "from .sub import double\n",
                "real/linked_pkg/sub.coco": "def double(x) = x * 2\n",
                "real/linked_mod.coco": "import linked_pkg\nx = linked_pkg.double <| 2\n",
                "real/test_linked.coco": "from linked_mod import x\ndef test_x():\n    assert x == 5\n",
                "try_import.py": """
import os, sys
if sys.argv[1] == "cache":
    import coconut.api
else:
    import coconut.pytest_plugin
    sys.meta_path.insert(0, coconut.pytest_plugin.in_place_importer)
link = os.path.join(os.getcwd(), "link")
sys.path.append(link)
import linked_pkg, linked_mod
from linked_pkg import sub
assert linked_mod.x == 4
assert linked_pkg.__file__ == os.path.join(link, "linked_pkg", "__init__.py"), linked_pkg.__file__
assert linked_pkg.__path__[0] == os.path.join(link, "linked_pkg"), linked_pkg.__path__
assert sub.__file__ == os.path.join(link, "linked_pkg", "sub.py"), sub.__file__
assert linked_mod.__file__ == os.path.join(link, "linked_mod.py"), linked_mod.__file__
print("<success>")
""",
            }) as temp_dir:
                link = os.path.join(temp_dir, "link")
                os.symlink(os.path.join(temp_dir, "real"), link)
                for mode in "cache", "cache", "in place", "in place":
                    call_python(["try_import.py", mode], cwd=temp_dir, assert_output=True)
                if PY37:
                    stdout, stderr, retcode = call_output(
                        [sys.executable, "-m", "pytest", "-p", "coconut.pytest_plugin", "-p", "no:cacheprovider", os.path.join(link, "test_linked.coco")],
                        cwd=temp_dir,
                        color=False,
                    )
                    assert retcode == 1 and ">       assert x == 5\n" in "".join(stdout), (stdout, stderr)
                assert relative_path(os.path.join(temp_dir, "real", "a.coco"), link) == "a.coco"
                assert relative_path(os.path.join(link, "a.coco"), os.path.join(temp_dir, "real")) == "a.coco"
                assert relative_path(os.path.join(temp_dir, "a.coco"), link) == os.path.join("..", "a.coco")

    def test_import_hook_packages(self):
        with using_temp_files({
            # a package with Python modules and data files next to its Coconut modules
            "mixed_pkg/__init__.coco": "from mixed_pkg.coco_mod import double_plus_one\nfrom mixed_pkg.sub import x\n__all__ = ['double_plus_one', 'x']\n",
            "mixed_pkg/coco_mod.coco": "from .py_mod import double\ndouble_plus_one = double ..> (.+1)\n",
            "mixed_pkg/py_mod.py": "def double(x): return x * 2\n",
            "mixed_pkg/sub/__init__.coco": "from .py_sub_mod import x\n__all__ = ['x']\n",
            "mixed_pkg/sub/py_sub_mod.py": "x = 5\n",
            "mixed_pkg/data/data.txt": "data\n",
            # an installed package, which should run the code it was installed with
            "site-packages/installed_pkg/__init__.coco": "x = 'recompiled'\n",
            "site-packages/installed_pkg/__init__.py": "x = 'installed'\n",
            "site-packages/uncompiled_pkg/__init__.coco": "x = 'compiled'\n",
            "try_import.py": """
import os, sys, pkgutil
import coconut.api
sys.path.append(os.path.join(os.getcwd(), "site-packages"))
import mixed_pkg
assert mixed_pkg.double_plus_one(2) == mixed_pkg.x == 5
assert os.path.dirname(mixed_pkg.__file__) == os.path.join(os.getcwd(), "mixed_pkg"), mixed_pkg.__file__
assert pkgutil.get_data("mixed_pkg", "data/data.txt").decode("ascii").strip() == "data"
# (on Python 3.9, files() doesn't ask the package's loader where its files are, unlike the rest of importlib.resources)
if sys.version_info >= (3, 10):
    import importlib.resources
    assert importlib.resources.files("mixed_pkg").joinpath("data", "data.txt").read_text() == "data\\n"
import installed_pkg, uncompiled_pkg
assert installed_pkg.x == "installed" and uncompiled_pkg.x == "compiled"
assert not os.path.exists(os.path.join("site-packages", "installed_pkg", "__coconut_cache__"))
print("<success>")
""",
        }) as temp_dir:
            for _ in range(2):  # (the second time, everything is already compiled)
                call_python(["try_import.py"], cwd=temp_dir, assert_output=True)
            # (Python 2 doesn't use __coconut_cache__ for this)
            if PY34:
                for cache_dir in "mixed_pkg/__coconut_cache__", "site-packages/uncompiled_pkg/__coconut_cache__":
                    # Git should ignore it even if the project's own .gitignore doesn't
                    with open(os.path.join(temp_dir, cache_dir, ".gitignore")) as gitignore_file:
                        assert gitignore_file.read() == "*\n"

    if PY34:
        def test_import_hook_stale_files(self):
            # as Python doesn't import anything from __pycache__ whose source is gone, nor should anything be from __coconut_cache__
            files = [("stale_pkg/" + name, "x = 1\n") for name in (
                "__init__.coco", "kept.coco", "old.coco", "sub/__init__.coco", "sub/old.coco", "old_sub/__init__.coco", "old_sub/mod.coco", "namespace/old.coco",
            )]
            with using_temp_files(dict(files + [
                ("stale_pkg/py_mod.py", "x = 1\n"),
                ("try_import.py", """
import sys, pkgutil, importlib
import coconut.api
for name in sys.argv[1:]:
    try:
        importlib.import_module("stale_pkg." + name)
    except ImportError:
        print("no " + name)
    else:
        print(name)
import stale_pkg
print(sorted(name for _, name, _ in pkgutil.iter_modules(stale_pkg.__path__)))
"""),
            ])) as temp_dir:
                names = ["kept", "py_mod", "old", "sub", "sub.old", "old_sub", "old_sub.mod", "namespace.old"]

                def try_import():
                    stdout, stderr, retcode = call_output([sys.executable, "try_import.py"] + names, cwd=temp_dir, color=False)
                    assert retcode == 0, (stdout, stderr)
                    return "".join(stdout).splitlines()
                assert try_import() == names + ["['__coconut__', 'kept', 'old', 'old_sub', 'py_mod', 'sub']"]
                pkg_dir = os.path.join(temp_dir, "stale_pkg")
                os.remove(os.path.join(pkg_dir, "old.coco"))
                os.remove(os.path.join(pkg_dir, "sub", "old.coco"))
                os.remove(os.path.join(pkg_dir, "namespace", "old.coco"))
                shutil.rmtree(os.path.join(pkg_dir, "old_sub"))
                for _ in range(2):
                    assert try_import() == [
                        "kept", "py_mod", "no old", "sub", "no sub.old", "no old_sub", "no old_sub.mod", "no namespace.old",
                        "['__coconut__', 'kept', 'py_mod', 'sub']",
                    ]
                # (nothing outside of __coconut_cache__ gets deleted)
                os.rename(os.path.join(pkg_dir, "__coconut_cache__", "kept.py"), os.path.join(pkg_dir, "in_place.py"))
                names = ["in_place"]
                assert try_import()[0] == "in_place"

    if sys.version_info >= (3, 4):
        def test_run_multiprocessing(self):
            # processes that are started without forking run the program's main module again, which has to work for Coconut files too
            program = """
import multiprocessing
import sys
from {helper} import double

data Point(x)

def work(Point(x), nested, queue):
    assert __name__ == "__mp_main__"
    if nested:
        sys.exit(start("spawn", Point(x), False, queue))
    queue.put(Point(double(x)))

def start(method, point, nested, queue):
    process = multiprocessing.get_context(method).Process(target=work, args=(point, nested, queue))
    process.start()
    process.join()
    return process.exitcode

if __name__ == "__main__":
    for method in multiprocessing.get_all_start_methods() |> filter$(.!="fork"):
        for nested in False, True:
            queue = multiprocessing.get_context(method).SimpleQueue()
            assert start(method, Point(2), nested, queue) == 0, (method, nested)
            assert queue.get() == Point(4)
    print("<success>")
"""
            with using_temp_files({
                "main_file.coco": program.format(helper="helper"),
                "helper.coco": "def double(x) = x * 2\n",
                "main_dir/__main__.coco": program.format(helper="other_helper"),
                "main_dir/other_helper.coco": "def double(x) = x * 2\n",
                "main_pkg/__init__.coco": "",
                "main_pkg/main_module.coco": program.format(helper="helper"),
                "from_python.py": (
                    "import coconut.api, multiprocessing, sys\n"
                    "if __name__ == '__main__':\n"
                    "    from helper import double\n"
                    "    process = multiprocessing.get_context('spawn').Process(target=double, args=(1,))\n"
                    "    process.start()\n"
                    "    process.join()\n"
                    "    assert process.exitcode == 0\n"
                    "    print('<success>')\n"
                ),
            }) as temp_dir:
                for cmd in [
                    ["coconut-run", "main_file.coco"],
                    ["coconut-run", "main_dir"],
                    ["coconut-run", "-m", "main_file"],
                    ["coconut-run", "-m", "main_pkg.main_module"],
                    ["coconut", "--quiet", "--run", "main_file.coco"],
                    # (compiling in parallel has already imported multiprocessing once the program runs)
                    ["coconut", "--quiet", "--force", "--jobs", "2", "--run", "main_dir"],
                    [sys.executable, "from_python.py"],
                ]:
                    stdout, stderr, retcode = call_output(cmd, cwd=temp_dir, color=False)
                    assert retcode == 0 and "".join(stdout).strip() == "<success>", (cmd, stdout, stderr)

    def test_run_argv(self):
        # sys.argv[0] is the compiled file, since programs can run themselves again by passing it to Python
        script = "import helper, os, subprocess, sys\nif sys.argv[1:] == ['start']:\n    sys.exit(subprocess.call([sys.executable, sys.argv[0], 'again']))\n(helper.x, sys.argv[1:]) |*> print\n"
        with using_temp_files({"script.coco": script, "helper.coco": "x = 1 |> (.+1)\n", "script_dir/__main__.coco": script, "script_dir/helper.coco": "x = 3\n"}) as temp_dir:
            for args, expected in [
                (["coconut-run", "script.coco", "start"], "2 ['again']"),
                (["coconut-run", "script_dir", "start"], "3 ['again']"),
                ([sys.executable, "-m", "coconut.debugger", "--run", "script.coco", "start"], "2 ['again']"),
            ]:
                stdout, stderr, retcode = call_output(args, cwd=temp_dir, color=False)
                assert retcode == 0 and "".join(stdout).strip() == expected, (args, stdout, stderr)

    if sys.version_info >= (3, 7):
        def test_run_file_in_package(self):
            # what a file imports from the package that it's in shouldn't change what the file was compiled to while it's running
            with using_temp_files({
                "app_pkg/__init__.coco": "from .helper import double  # NOQA\n",
                "app_pkg/helper.coco": "def double(x) = x |> (.*2)\n",
                "app_pkg/cli.coco": "import app_pkg\ndef main(x) =\n    print(app_pkg.double(x))\n    x / 0  # fails\nmain(21)\n",
            }) as temp_dir:
                compiled_path = os.path.join(temp_dir, "app_pkg", "__coconut_cache__", "cli.py")
                times = []
                for _ in range(2):
                    stdout, stderr, retcode = call_output(["coconut-run", os.path.join("app_pkg", "cli.coco")], cwd=temp_dir, color=False)
                    assert retcode == 1 and "".join(stdout).strip() == "42", (stdout, stderr)
                    assert "      x / 0  # fails\nZeroDivisionError: " in "".join(stderr), stderr
                    times.append(os.stat(compiled_path).st_mtime_ns)
                assert times[0] == times[1], times

    def test_run_from_another_dir(self):
        # a script should be able to import what's next to it from any directory, as with python
        with using_temp_files({
            "scripts/main_script.coco": "from script_helper import double\n21 |> double |> print\n",
            "scripts/script_helper.coco": "def double(x) = x * 2\n",
            "elsewhere/script_helper.py": "def double(x): return 'wrong script_helper'\n",
        }) as temp_dir:
            script = os.path.join("..", "scripts", "main_script.coco")
            for args in ["--run"], ["--run", "--no-write"]:
                call_coconut([script] + args, assert_output="42", cwd=os.path.join(temp_dir, "elsewhere"))

    def test_find_packages(self):
        # (a small tree of packages rather than the test suite, which the other tests already compile)
        proj_dir = tempfile.mkdtemp()
        try:
            files = {
                os.path.join("pkg", "__init__.coco"): "from .mod import double\n",
                os.path.join("pkg", "mod.coco"): "def double(x) = x |> (.*2)\n",
                os.path.join("pkg", "sub", "__init__.coco"): "match def first([x] + _) = x\n",
                os.path.join("pkg", "not_sub", "mod.coco"): "x = 1\n",
                os.path.join("not_pkg", "inner_pkg", "__init__.coco"): "x = 1\n",
                os.path.join("py_pkg", "__init__.py"): "x = 1\n",
            }
            for path, contents in files.items():
                file_dir = os.path.join(proj_dir, os.path.dirname(path))
                if not os.path.isdir(file_dir):
                    os.makedirs(file_dir)
                with univ_open(os.path.join(proj_dir, path), "w") as code_file:
                    code_file.write(contents)
            compiled = [os.path.join("pkg", "__init__.py"), os.path.join("pkg", "mod.py"), os.path.join("pkg", "sub", "__init__.py")]

            with using_coconut():
                from coconut.api import find_packages, find_and_compile_packages
                from coconut.compiler.util import sys_target
                assert find_packages(proj_dir) == ["pkg", "pkg.sub"], find_packages(proj_dir)
                assert find_packages(proj_dir, exclude=["pkg.sub"]) == ["pkg"]
                assert not any(os.path.exists(os.path.join(proj_dir, path)) for path in compiled)
                assert find_and_compile_packages(proj_dir) == ["pkg", "pkg.sub"]
            assert all(os.path.isfile(os.path.join(proj_dir, path)) for path in compiled)
            assert not os.path.exists(os.path.join(proj_dir, "not_pkg", "inner_pkg", "__init__.py"))

            call_python(["-c", "import pkg, pkg.sub; assert pkg.double(2) == 4 and pkg.sub.first([1, 2]) == 1"], cwd=proj_dir)
            assert compiled_target(os.path.join(proj_dir, "pkg", "mod.py")) == sys_target

            # automatic compilation puts what it compiles in __coconut_cache__, which isn't a package of its own
            cached_init = os.path.join(proj_dir, "pkg", "__coconut_cache__", "__init__.py")
            if not os.path.isdir(os.path.dirname(cached_init)):
                os.makedirs(os.path.dirname(cached_init))
            shutil.copyfile(os.path.join(proj_dir, "pkg", "__init__.py"), cached_init)
            with using_coconut():
                assert find_packages(proj_dir) == ["pkg", "pkg.sub"], find_packages(proj_dir)

            # the project's configuration can set the target
            with univ_open(os.path.join(proj_dir, "pyproject.toml"), "w") as config_file:
                config_file.write('[tool.coconut]\ntarget = "2"\n')
            with using_coconut():
                assert find_and_compile_packages(proj_dir) == ["pkg", "pkg.sub"]
            assert compiled_target(os.path.join(proj_dir, "pkg", "mod.py")) == "2"

            # source distributions only have the compiled code
            os.remove(os.path.join(proj_dir, "pkg", "__init__.coco"))
            os.remove(os.path.join(proj_dir, "pkg", "sub", "__init__.coco"))
            assert find_packages(proj_dir) == find_and_compile_packages(proj_dir) == ["pkg", "pkg.sub"], find_packages(proj_dir)
        finally:
            shutil.rmtree(proj_dir)

    def test_build_meta_sources(self):
        # (the paths that are compiled when the project is built, for each way of laying out a project)
        find_lib = '[tool.setuptools.packages.find]\nwhere = ["lib"]\n'
        find_acme = '[tool.setuptools.packages.find]\ninclude = ["acme*"]\n'
        list_acme = '[tool.setuptools]\npackages = ["acme.tools"]\n'
        lib_dir = '[tool.setuptools.package-dir]\n"" = "lib"\nother = "other_dir"\n'
        with using_coconut():
            from coconut.build_meta import coconut_sources, load_project_file, get_excluded_names
            for config, paths, expected_sources in [
                ("", ["pkg/__init__.coco", "pkg/sub/mod.coco", "mod.coco"], ["mod.coco", "pkg"]),
                ("", ["src/pkg/__init__.coco", "src/pkg/sub/mod.coco", "src/mod.coco"], ["src/mod.coco", "src/pkg"]),
                # Python packages with Coconut modules or packages in them
                ("", ["pkg/__init__.py", "pkg/mod.coco", "tests/__init__.py", "tests/mod.coco", "py_pkg/__init__.py"], ["pkg"]),
                ("", ["src/pkg/__init__.py", "src/pkg/sub/__init__.coco", "src/tests/mod.coco", "src/py_pkg/__init__.py"], ["src/pkg", "src/tests"]),
                # namespace packages
                ("", ["src/acme/tools/__init__.coco", "src/__coconut_cache__/mod.coco", "src/.hidden/mod.coco"], ["src/acme"]),
                ("", ["acme/tools/__init__.coco"], []),
                (find_acme, ["acme/tools/__init__.coco", "other/tools/__init__.coco"], ["acme"]),
                (list_acme, ["acme/tools/__init__.coco", "other/tools/__init__.coco"], ["acme"]),
                # packages in other folders
                (find_lib, ["lib/pkg/__init__.coco", "lib/mod.coco", "lib/__init__.py", "src/pkg2/mod.coco"], ["src/pkg2", "lib/mod.coco", "lib/pkg"]),
                (lib_dir, ["lib/pkg/__init__.coco", "other_dir/__init__.coco", "other_dir/mod.coco"], ["other_dir", "lib/pkg"]),
            ]:
                with using_temp_files(dict([(path, "") for path in paths] + [("pyproject.toml", config)])) as proj_dir:
                    if config and not load_project_file(proj_dir):
                        continue  # setuptools is too old to be configured in pyproject.toml
                    if not get_excluded_names():
                        expected_sources = sorted(expected_sources + ["tests"] * ("tests/__init__.py" in paths))  # setuptools is too old to leave out any
                    sources = [os.path.relpath(path, proj_dir).replace(os.sep, "/") for path in coconut_sources(proj_dir)]
                    assert sources == expected_sources, (config, paths, sources)

    def test_build_meta_warnings(self):
        with using_coconut():
            from coconut.build_meta import compile_coconut_sources, load_project_file
            from coconut.terminal import logger
            with using_temp_files({"pkg/__init__.coco": "", "pkg/old.coco": "x = 1\n", "other/pkg/__init__.coco": ""}) as proj_dir:
                with logger.collect_warnings() as warnings:
                    compile_coconut_sources(proj_dir)
                assert not warnings, warnings
                # building it again still includes what a file that's gone was compiled to
                os.remove(os.path.join(proj_dir, "pkg", "old.coco"))
                with logger.collect_warnings() as warnings:
                    compile_coconut_sources(proj_dir)
                warning, = warnings
                assert "old.py, which was compiled from old.coco, which doesn't exist" in str(warning), warning
                # there's nothing to warn about if there's only compiled code, as in a source distribution
                os.remove(os.path.join(proj_dir, "pkg", "__init__.coco"))
                with logger.collect_warnings() as warnings:
                    assert compile_coconut_sources(proj_dir) == []
                assert not warnings, warnings
                shutil.rmtree(os.path.join(proj_dir, "pkg"))
                with logger.collect_warnings() as warnings:
                    assert compile_coconut_sources(proj_dir) == []
                warning, = warnings
                assert "not compiling any Coconut code" in str(warning), warning

            for config, warns in [
                ('[project]\nrequires-python = ">=3.8, <4"\n[tool.coconut]\ntarget = "3.10"\n', True),
                ('[project]\nname = "pkg"\n[tool.coconut]\ntarget = "3.10"\n', True),
                ('[project]\nrequires-python = ">=3.10.1"\n[tool.coconut]\ntarget = "3.10"\n', False),
                ('[project]\ndynamic = ["requires-python"]\n[tool.coconut]\ntarget = "3.10"\n', False),
                ('[project]\nrequires-python = ">=3.8"\n', False),
                ('[tool.coconut]\ntarget = "3.10"\n', False),
            ]:
                with using_temp_files({"pkg/__init__.coco": "", "pyproject.toml": config}) as proj_dir:
                    if not load_project_file(proj_dir):
                        break  # setuptools is too old to be configured in pyproject.toml
                    with logger.collect_warnings() as warnings:
                        compile_coconut_sources(proj_dir)
                    assert warns == any("compiled for Python 3.10+, but it can be installed on older" in str(warning) for warning in warnings), (config, warnings)
                    assert len(warnings) == int(warns), warnings

    def test_build_meta(self):
        proj_dir = tempfile.mkdtemp()
        try:
            pkg_dir = os.path.join(proj_dir, "src", "bm_pkg")
            os.makedirs(pkg_dir)
            os.mkdir(os.path.join(proj_dir, ".hidden_pkg"))
            files = {
                "pyproject.toml": (
                    '[build-system]\nrequires = ["setuptools>=61", "coconut"]\nbuild-backend = "coconut.build_meta"\n\n'
                    # (with a version that setuptools gets from the compiled code)
                    + '[project]\nname = "bm-pkg"\ndynamic = ["version"]\n\n'
                    + '[tool.setuptools.dynamic]\nversion = {attr = "bm_pkg.__version__"}\n\n'
                    + '[tool.coconut]\nstrict = true\n'
                ),
                os.path.join(".hidden_pkg", "__init__.coco"): "x = 1\n",
                os.path.join("src", "bm_mod.coco"): 'def helper() = "helper"\n',
                os.path.join("src", "bm_pkg", "__init__.coco"): "from bm_pkg.core import double, first\n__all__ = ['double', 'first']\n__version__ = '0.1.0'\n",
                os.path.join("src", "bm_pkg", "core.coco"): "def double(x) = x |> (.*2)\nmatch def first([x] + _) = x\n",
            }
            for path, contents in files.items():
                with univ_open(os.path.join(proj_dir, path), "w") as code_file:
                    code_file.write(contents)

            with using_coconut():
                from coconut.build_meta import coconut_sources
                assert coconut_sources(proj_dir) == [
                    os.path.join(proj_dir, "src", "bm_mod.coco"),
                    os.path.join(proj_dir, "src", "bm_pkg"),
                ], coconut_sources(proj_dir)

            try:
                import setuptools.build_meta  # NOQA
            except ImportError:
                return

            out_dir = os.path.join(proj_dir, "dist")
            os.mkdir(out_dir)

            def build_cmd(hook, backend="coconut.build_meta"):
                return [sys.executable, "-c", "import " + backend + " as b, sys; print('built ' + b." + hook + "(sys.argv[1]))", out_dir]

            def build(hook):
                call(build_cmd(hook), cwd=proj_dir, check_errors=False, stderr_first=True, assert_output="built ")

            # (which is the first thing that building a source distribution runs)
            call([sys.executable, "-c", "import coconut.build_meta; print('requires', coconut.build_meta.get_requires_for_build_sdist())"], cwd=proj_dir, check_errors=False)
            assert os.path.isfile(os.path.join(pkg_dir, "__init__.py"))
            build("build_sdist")
            compiled_files = ("bm_mod.py", os.path.join("bm_pkg", "__init__.py"), os.path.join("bm_pkg", "core.py"), os.path.join("bm_pkg", "__coconut__.py"))
            for compiled in compiled_files:
                compiled_path = os.path.join(proj_dir, "src", compiled)
                assert os.path.isfile(compiled_path), compiled_path
            # compiled with the project's configuration
            with univ_open(os.path.join(pkg_dir, "core.py"), "r") as core_file:
                assert re.search(r"_coconut_header_info = \(.*, True\)", core_file.read())
            assert not os.path.exists(os.path.join(proj_dir, ".hidden_pkg", "__init__.py"))

            # what the sdist and wheel contain depends on setuptools reading the project's metadata from pyproject.toml,
            #  which needs setuptools 61 (as the project's build-system requires say), which Python 2 doesn't have
            import setuptools
            if ver_str_to_tuple(setuptools.__version__) < (61,):
                return

            import tarfile
            sdist_name, = [name for name in os.listdir(out_dir) if name.endswith(".tar.gz")]
            with tarfile.open(os.path.join(out_dir, sdist_name)) as sdist:
                sdist_files = sdist.getnames()
            # (with the Coconut code too)
            source_files = [path.replace(os.sep, "/") for path in files if path.endswith(".coco") and not path.startswith(".")]
            for path in ["src/" + compiled.replace(os.sep, "/") for compiled in compiled_files] + source_files:
                assert any(name.endswith("/" + path) for name in sdist_files), (path, sdist_files)
            assert not any(".hidden_pkg" in name for name in sdist_files), sdist_files

            # setuptools may not be able to build wheels here at all (e.g. without the wheel package), so only check
            #  ours if it can build one of a Python project
            plain_dir = os.path.join(proj_dir, "plain")
            os.makedirs(os.path.join(plain_dir, "plain_pkg"))
            with univ_open(os.path.join(plain_dir, "pyproject.toml"), "w") as plain_config:
                plain_config.write('[project]\nname = "plain-pkg"\nversion = "0.1.0"\n')
            with univ_open(os.path.join(plain_dir, os.path.join("plain_pkg", "__init__.py")), "w") as plain_init:
                plain_init.write("x = 1\n")
            plain_stdout, plain_stderr, plain_retcode = call_output(build_cmd("build_wheel", backend="setuptools.build_meta"), cwd=plain_dir)
            if plain_retcode != 0:
                return

            build("build_wheel")
            import zipfile
            wheel_name, = [name for name in os.listdir(out_dir) if name.startswith("bm_pkg-") and name.endswith(".whl")]
            install_dir = os.path.join(proj_dir, "installed")
            with zipfile.ZipFile(os.path.join(out_dir, wheel_name)) as wheel:
                wheel_files = wheel.namelist()
                assert set(compiled.replace(os.sep, "/") for compiled in compiled_files) <= set(wheel_files), wheel_files
                assert not any(name.endswith(".coco") for name in wheel_files), wheel_files
                wheel.extractall(install_dir)
            # the installed package runs without Coconut
            call_python(
                ["-c", "import bm_pkg, bm_mod, sys; assert 'coconut' not in sys.modules; assert bm_pkg.double(3) == 6; assert bm_pkg.first([5, 6]) == 5; assert bm_mod.helper() == 'helper'; print('<success>')"],
                cwd=install_dir,
                assert_output=True,
            )
        finally:
            shutil.rmtree(proj_dir)

    def test_build_meta_leaves_out_cache(self):
        # what running the project's code left in __coconut_cache__ shouldn't be published (setuptools would find namespace packages there)
        try:
            from setuptools.discovery import PEP420PackageFinder  # NOQA
            try:
                from setuptools.command import bdist_wheel  # NOQA
            except ImportError:
                import wheel  # NOQA
        except ImportError:
            return  # setuptools is too old to find packages on its own, or can't build wheels
        cached_files = ["src/__coconut_cache__/old_mod.py", "src/run_pkg/__coconut_cache__/old.py", "src/run_pkg/sub/__coconut_cache__/__init__.py"]
        build_all = (
            "import coconut.build_meta, sys, tarfile, zipfile\n"
            "coconut.build_meta.prepare_metadata_for_build_wheel('dist')\n"
            "with open('dist/run_pkg-0.1.0.dist-info/top_level.txt') as top_level:\n"
            "    print('modules: ' + ' '.join(top_level.read().split()))\n"
            "with tarfile.open('dist/' + coconut.build_meta.build_sdist('dist')) as sdist:\n"
            "    print('sdist: ' + ' '.join(sorted(name.partition('/')[-1] for name in sdist.getnames() if name.endswith('.py'))))\n"
            "with zipfile.ZipFile('dist/' + coconut.build_meta.build_wheel('dist')) as wheel:\n"
            "    print('wheel: ' + ' '.join(sorted(name for name in wheel.namelist() if '.dist-info/' not in name)))\n"
        )
        expected_files = ["run_pkg/__coconut__.py", "run_pkg/__init__.py", "run_pkg/sub/mod.py"]
        with using_temp_files(dict(
            [(path, "x = 1\n") for path in cached_files],
            **{
                "pyproject.toml": '[project]\nname = "run-pkg"\nversion = "0.1.0"\n',
                "MANIFEST.in": "graft src\n",
                "src/run_pkg/__init__.coco": "x = 1\n",
                "src/run_pkg/sub/mod.coco": "x = 1\n",
                "dist/README": "",
            }  # no comma for py2
        )) as proj_dir:
            stdout, stderr, retcode = call_output([sys.executable, "-c", build_all], cwd=proj_dir)
            assert retcode == 0, (stdout, stderr)
            lines = "".join(stdout).splitlines()
            assert "modules: run_pkg" in lines, (stdout, stderr)
            assert "sdist: " + " ".join("src/" + path for path in expected_files) in lines, (stdout, stderr)
            # (MANIFEST.in has the Coconut files too)
            assert "wheel: " + " ".join(sorted(expected_files + ["run_pkg/__init__.coco", "run_pkg/sub/mod.coco"])) in lines, (stdout, stderr)

    def test_build_meta_manifest(self):
        try:
            import setuptools.build_meta  # NOQA
        except ImportError:
            return
        # (setup.cfg rather than pyproject.toml so that older versions of setuptools can read it too)
        files = {
            "setup.cfg": "[metadata]\nname = man-pkg\nversion = 0.1.0\n[options]\npackages = man_pkg\ninclude_package_data = True\n",
            "man_pkg/__init__.coco": "x = 1\n",
            "tests/test_man.coco": "from man_pkg import x\nassert x == 1\n",
            "venv/pyvenv.cfg": "",
            "venv/other.coco": "",
        }
        list_sdist = (
            "import coconut.build_meta, sys, tarfile\n"
            "with tarfile.open('dist/' + coconut.build_meta.build_sdist('dist')) as sdist:\n"
            "    print('files: ' + ' '.join(sorted(name.partition('/')[-1] for name in sdist.getnames() if name.endswith('.coco'))))"
        )
        for manifest, expected_files in [
            (None, "man_pkg/__init__.coco tests/test_man.coco"),
            ("recursive-exclude tests *.coco\n", "man_pkg/__init__.coco"),
            ("global-exclude *.coco\n", ""),
        ]:
            with using_temp_files(dict(files, **({} if manifest is None else {"MANIFEST.in": manifest}))) as proj_dir:
                stdout, stderr, retcode = call_output([sys.executable, "-c", list_sdist], cwd=proj_dir)
                assert retcode == 0, (stdout, stderr)
                assert "files: " + expected_files in "".join(stdout).splitlines(), (manifest, stdout, stderr)

    def test_runnable(self):
        run_runnable()

    def test_runnable_nowrite(self):
        run_runnable(["-n"])

    def test_compile_runnable(self):
        with using_paths(runnable_py, importable_py):
            comp_runnable()
            call_python([runnable_py, "--arg"], assert_output=True)

    def test_import_runnable(self):
        with using_paths(runnable_py, importable_py):
            comp_runnable()
            for _ in range(2):  # make sure we can import it twice
                call_python([runnable_py, "--arg"], assert_output=True, convert_to_import=True)

    # (there are no pseudo-terminals for pexpect to use on Windows)
    if not WINDOWS and XONSH:
        def test_xontrib(self):
            # don't let xonsh history (from this or earlier sessions) affect the session, since
            #  history-based autosuggestions change how input is echoed
            with using_env_vars({"XONSH_HISTORY_BACKEND": "dummy"}):
                # xonsh generates its parser tables the first time it parses anything (which can take
                #  a very long time), so make sure that happens before the interactive session
                call(["xonsh", "-c", "echo xonsh_warmup"], assert_output="xonsh_warmup", check_errors=False)
                p = spawn_cmd("xonsh")
                pexpect(p, "$")
                p.sendline("xontrib load coconut")
                pexpect(p, "$")
                p.sendline("!(ls -la) |> bool")
                pexpect(p, "True")
                p.sendline("'1; 2' |> print")
                pexpect(p, "1; 2")
                p.sendline('$ENV_VAR = "ABC"')
                pexpect(p, "$")
                p.sendline('echo f"{$ENV_VAR}"; echo f"{$ENV_VAR}"')
                pexpect(p, "ABC")
                pexpect(p, "ABC")
                p.sendline('len("""1\n3\n5""")\n')
                pexpect(p, "5")
                if not PYPY or PY39:
                    if PY36:
                        p.sendline("echo 123;; 123")
                        # match the output rather than the echoed input: newer xonshes print 123; and 123 on separate
                        #  lines (possibly with color codes in between) while older ones print 123;; 123, but
                        #  either way the output starts right after a newline or escape code, unlike the echoed input
                        pexpect(p, r"(?:\n|\x1b\[[0-9;?>]*[A-Za-z])123;(?:; |\r?\n(?:\x1b\[[0-9;?>]*[A-Za-z])*)123")
                        p.sendline("echo abc; echo abc")
                        pexpect(p, "abc")
                        pexpect(p, "abc")
                        p.sendline("echo abc; print(1 |> (.+1))")
                        pexpect(p, "abc")
                        pexpect(p, "2")
                        # Coconut code in @(...) Python substitutions (#883)
                        p.sendline('echo @([1, 2] |> map$(str) |> list)')
                        pexpect(p, "1 2")
                        p.sendline('echo $(echo @("abc" |> .upper()))')
                        pexpect(p, "ABC")
                    p.sendline('execx("10 |> print")')
                    pexpect(p, ["subprocess mode", "IndexError"])
                    if PY36:
                        # setting $COCONUT_XONSH_EXEC compiles code that xonsh runs in exec mode too (#907)
                        p.sendline("$COCONUT_XONSH_EXEC = True")
                        pexpect(p, "$")
                        # (the output doesn't appear in the echoed input)
                        p.sendline('execx("5 |> (.*2) |> print")')
                        pexpect(p, "10")
                        p.sendline("$COCONUT_XONSH_EXEC = False")
                        pexpect(p, "$")
                p.sendline("xontrib unload coconut")
                pexpect(p, "$")
                if (not PYPY or PY39) and PY36:
                    p.sendline("1 |> print")
                    pexpect(p, ["subprocess mode", "IndexError"])
                p.sendeof()
                if p.isalive():
                    p.terminate()

    if XONSH and (not PYPY or PY39) and PY36:
        def test_xontrib_scripts(self):
            with using_env_vars({"XONSH_HISTORY_BACKEND": "dummy"}):
                # with $COCONUT_XONSH_EXEC, .xsh scripts can use Coconut too (#907)
                #  (set in the environment, since older xonshes don't run rc files for scripts)
                temp_dir = tempfile.mkdtemp()
                try:
                    rc_file = os.path.join(temp_dir, "rc.xsh")
                    with univ_open(rc_file, "w") as opened:
                        opened.write("xontrib load coconut\n")
                    script_file = os.path.join(temp_dir, "script.xsh")
                    with univ_open(script_file, "w") as opened:
                        opened.write(xonsh_script_snip)
                    with using_env_vars({"COCONUT_XONSH_EXEC": "True"}):
                        call(["xonsh", "--rc", rc_file, "--", script_file], assert_output="2\n0\n2\ndone\n[2, 4]\n7\n")

                    # (use a fresh cache, so that xonsh's caches from earlier runs don't matter)
                    with using_env_vars({"XONSH_DATA_DIR": os.path.join(temp_dir, "data")}):
                        # a script that xonsh ran (and cached) without Coconut compiling it
                        #  has to be compiled again once $COCONUT_XONSH_EXEC is set (#920)
                        stale_file = os.path.join(temp_dir, "stale.xsh")
                        with univ_open(stale_file, "w") as opened:
                            opened.write("3 |> print\n")
                        with using_env_vars({"COCONUT_XONSH_EXEC": "False"}):
                            call(["xonsh", "--rc", rc_file, "--", stale_file], ignore_output=True, check_errors=False, expect_retcode=None)
                        with using_env_vars({"COCONUT_XONSH_EXEC": "True"}):
                            call(["xonsh", "--rc", rc_file, "--", stale_file], assert_output="3\n")

                        # rc files run after the one that loads Coconut and sets $COCONUT_XONSH_EXEC can use Coconut (#920)
                        #  (-i, since older xonshes don't run rc files for -c commands otherwise)
                        exec_rc_file = os.path.join(temp_dir, "exec_rc.xsh")
                        with univ_open(exec_rc_file, "w") as opened:
                            opened.write("xontrib load coconut\n$COCONUT_XONSH_EXEC = True\n")
                        coconut_rc_file = os.path.join(temp_dir, "coconut_rc.xsh")
                        with univ_open(coconut_rc_file, "w") as opened:
                            opened.write("def triple(x) = x * 3\n2 |> triple |> print\n")
                        call(["xonsh", "-i", "--rc", exec_rc_file, coconut_rc_file, "-c", "echo done"], assert_output="6\ndone\n")
                finally:
                    shutil.rmtree(temp_dir)

    if IPY:
        def test_ipython_extension(self):
            call(["ipython", "--ext", "coconut", "-c", r'%coconut ' + coconut_snip], assert_output=True)

        def test_ipython_extension_magics(self):
            # %%coconut should only use its arguments for its own cell, and a %coconut or %%coconut cell should fail, once, whenever
            #  its code doesn't compile or raises an error, so that what's running the notebook stops
            stdout, stderr, retcode = call_output([sys.executable, "-c", r"""
from IPython.core.interactiveshell import InteractiveShell
shell = InteractiveShell.instance(colors="NoColor")
def run(cell):
    result = shell.run_cell(cell)
    err = result.error_before_exec or result.error_in_exec
    print("[" + ("ok" if err is None else type(err).__name__) + "]")
run("count = 'my count'")
run("%load_ext coconut")
run("%coconut count |> print")
run("%coconut x = 5 |> (.+1)")
run("x += 1")
run("%%coconut --strict\nf = lambda x: x")
run("%%coconut\nf = lambda x: x")
run("%%coconut --not-an-arg\nprint('not run')")
run("%%coconut\nx |>")
run("%%coconut\nx |> print\nx |> (./0)")
run("%coconut x")
"""], color=False)
            results = re.findall(r"^\[(\w+)\]$", stdout, re.M)
            expected = ["ok", "ok", "ok", "ok", "ok", "CoconutStyleError", "ok", "UsageError", "CoconutParseError", "ZeroDivisionError", "ok"]
            assert results == expected, (results, stdout, stderr)
            assert stdout.count("expected an expression after") == 1, (stdout, stderr)
            assert stdout.count("ZeroDivisionError: ") == 1, (stdout, stderr)
            assert "\n7\n" in stdout and "not run" not in stdout, (stdout, stderr)
            # (Coconut's built-ins don't replace the user's variables)
            assert "\nmy count\n" in stdout, (stdout, stderr)

        def test_ipython_tracebacks(self):
            # IPython's tracebacks should show the Coconut source of imported Coconut modules and of %%coconut cells, in the Coconut
            #  kernel and with the extension, and the names that pattern-matching functions have for their parameters shouldn't be shown
            for make_shell in (
                "from coconut.icoconut.root import CoconutShell\nshell = CoconutShell.instance(colors='NoColor')",
                "from IPython.core.interactiveshell import InteractiveShell\nshell = InteractiveShell.instance(colors='NoColor')\nshell.run_cell('%load_ext coconut')",
            ):
                with using_temp_files({
                    "tb_mod.coco": """
def fail(x) =
    xs = [x] |> map$(.+1) |> list
    xs[0] / 0  # not a line number: #100

case def match_fail:
    case(0) = 0
    case(x) = 1 + fail(x)

def recurse(n) =
    1 + recurse(n + 1)
""".lstrip(),
                    "run_shell.py": make_shell + """
def show_traceback(err_type, err, tb_lines):
    print(shell.InteractiveTB.stb2text(tb_lines))
shell._showtraceback = show_traceback
def run_all(*codes):
    for code in codes:
        shell.run_cell(code)
run_all("import tb_mod", "tb_mod.match_fail(1)", "%xmode Verbose", "tb_mod.match_fail(1)", "%xmode Plain", "tb_mod.match_fail(1)", "%xmode Context", "tb_mod.recurse(0)")
with open("tb_mod.coco") as tb_mod:
    run_all("%load_ext coconut", "%%coconut --strict\\n" + tb_mod.read(), "match_fail(1)", "%xmode Plain", "match_fail(1)", "%xmode Context", "%%coconut\\nx = 1\\nx |> match_fail |> print", "%coconut 2 |> fail", "%coconut (y, 1) = (1, 2)", "%xmode Plain", "%coconut (y, 1) = (1, 2)")
run_all("%xmode Context")
print("the next cell's number is " + str(shell.execution_count))
shell.run_cell("%%coconut\\nnot_a_name", store_history=True)
""",
                }) as temp_dir:
                    stdout, stderr, _ = call_output([sys.executable, "run_shell.py"], cwd=temp_dir, color=False)
                tbs = re.findall(r"Traceback \(most.*?\n\w*Error: ", stdout, re.S)
                context_tb, verbose_tb, plain_tb, recursion_tb = tbs[:4]
                for tb in (context_tb, verbose_tb):
                    assert re.search(r"\n +5 case def match_fail:\n +6     case\(0\) = 0\n-+> 7     case\(x\) = 1 \+ fail\(x\)\n", tb), (tb, stderr)
                    assert re.search(r"\n +2     xs = .*\n-+> 3     xs\[0\] / 0  # not a line number: #100\n", tb), (tb, stderr)
                assert "match_fail(*args, **kwargs)" in context_tb, (context_tb, stderr)
                assert "match_fail(*args=(1,), **kwargs={})" in verbose_tb, (verbose_tb, stderr)
                assert "    case(x) = 1 + fail(x)\n" in plain_tb and "    xs[0] / 0  # not a line number: #100\n" in plain_tb, (plain_tb, stderr)
                assert "-> 10     1 + recurse(n + 1)\n" in recursion_tb, (recursion_tb, stderr)
                for tb in (context_tb, verbose_tb, plain_tb, recursion_tb):
                    assert "tb_mod.coco" in tb and "_coconut" not in tb and "line in Coconut source" not in tb, (tb, stderr)
                    assert "at line" not in tb or "recurse at line 10 (" in tb, (tb, stderr)
                # (the line that %%coconut is on counts too)
                cell_tb, plain_cell_tb, run_cell_tb, run_line_tb = tbs[4:8]
                assert "    case(x) = 1 + fail(x)\n" in plain_cell_tb, (plain_cell_tb, stderr)
                assert re.search(r"\n +2 x = 1\n-+> 3 x \|> match_fail \|> print\n", run_cell_tb), (run_cell_tb, stderr)
                assert re.search(r"\n-+> 1 2 \|> fail\n", run_line_tb), (run_line_tb, stderr)
                for tb in (cell_tb, run_cell_tb):
                    assert re.search(r"\n +6 case def match_fail:\n +7     case\(0\) = 0\n-+> 8     case\(x\) = 1 \+ fail\(x\)\n", tb), (tb, stderr)
                for tb in (cell_tb, plain_cell_tb, run_cell_tb, run_line_tb):
                    assert re.search(r"\n(-+> 4 )?    xs\[0\] / 0  # not a line number: #100\n", tb), (tb, stderr)
                    assert "_coconut" not in tb and "line in Coconut source" not in tb, (tb, stderr)
                # (what didn't match is under what the MatchError says)
                assert stdout.count("MatchError: pattern-matching failed for '(y, 1) = (1, 2)' in (1, 2)\n  [1] is 2, but the pattern needs 1\n") == 2, (stdout, stderr)
                # (a cell's traceback says which cell it's from)
                cell_number = re.search(r"the next cell's number is (\d+)", stdout).group(1)
                assert set(re.findall(r"(?:Cell In\[|<ipython-input-)(\d+)", tbs[-1])) <= {cell_number}, (tbs[-1], stderr)

        @unittest.skipIf(not PY38, "IPython doesn't highlight tracebacks this way before Python 3.8")
        def test_ipython_traceback_highlighting(self):
            # cells of Coconut code are highlighted as Coconut both in the Coconut kernel and with the extension
            for make_shell, magic in (
                ("from coconut.icoconut.root import CoconutShell\nshell = CoconutShell.instance(colors='Linux')", ""),
                ("from IPython.core.interactiveshell import InteractiveShell\nshell = InteractiveShell.instance(colors='Linux')\nshell.run_cell('%load_ext coconut')", "%%coconut\n"),
            ):
                with using_temp_files({
                    "run_shell.py": make_shell + """
def show_traceback(err_type, err, tb_lines):
    print(shell.InteractiveTB.stb2text(tb_lines))
shell._showtraceback = show_traceback
shell.run_cell(""" + repr(magic) + """ + '''
case def fail:
    case(x) =
        text = \"\"\"for x
        in xs\"\"\"
        x |> .[text]

[1] |> fail
'''.lstrip())
""",
                }) as temp_dir:
                    stdout, stderr, _ = call_output([sys.executable, "run_shell.py"], cwd=temp_dir, color=False)
                color_code = r"(?:\x1b\[[\d;]*m)*"
                text = re.sub(color_code, "", stdout)
                assert "        x |> .[text]" in text and "[1] |> fail" in text, (stdout, stderr)
                # (|> is one operator, and in isn't a keyword, since it's in a string)
                assert re.search(r"m\|>\x1b", stdout) and "|\x1b" not in stdout, (stdout, stderr)
                assert "in xs\x1b" in stdout, (stdout, stderr)

        def test_ipython_help(self):
            # <object>?? should show the Coconut source of what's from Coconut code, whether it's in a cell or in an imported module
            parts = [
                ("P", "data P(x):\n    \"\"\"A point.\"\"\"\n    def double(self) =\n        self.x * 2\n"),
                ("U", "union U:\n    data V(x)\n    data W(y)\n"),
                ("f", "def f(0) = 0\naddpattern def f(x) = x\n"),
                ("g", "@(def g => g)\ncase def g:\n    case(0) = 0\n    case(x) = (\nx\n)\n"),
            ]
            code = "\n# (a comment)\n".join(source for _, source in parts)
            parts += [("P.double", "    def double(self) =\n        self.x * 2\n"), ("W", "    data W(y)\n")]
            with using_temp_files({
                "help_mod.coco": code,
                "py_mod.py": "def py_func(): return 1\n",
                "run_shell.py": """
import json
from coconut.icoconut.root import CoconutShell
from IPython.core.interactiveshell import InteractiveShell
shell = CoconutShell.instance(colors="NoColor")
def get_sources(names):
    return {name: shell.object_inspect(name, detail_level=1)["source"] for name in names}
shell.run_cell("import help_mod, py_mod")
sources = [get_sources(["help_mod." + name for name in """ + repr([str(name) for name, _ in parts]) + """] + ["help_mod", "py_mod.py_func"])]
shell.run_cell(open("help_mod.coco").read())
sources.append(get_sources(""" + repr([str(name) for name, _ in parts]) + """))
CoconutShell.clear_instance()
shell = InteractiveShell.instance(colors="NoColor")
shell.run_cell("%load_ext coconut")
shell.run_cell("%%coconut\\n" + open("help_mod.coco").read())
sources.append(get_sources(""" + repr([str(name) for name, _ in parts]) + """))
print("<sources>" + json.dumps(sources))
""",
            }) as temp_dir:
                stdout, stderr, _ = call_output([sys.executable, "run_shell.py"], cwd=temp_dir, color=False)
            # (IPython strips what's after the source)
            all_sources = json.loads(stdout.rpartition("<sources>")[-1])
            mod_sources = all_sources.pop(0)
            assert mod_sources.pop("help_mod") == code.rstrip(), (mod_sources, stderr)
            assert mod_sources.pop("py_mod.py_func") == "def py_func(): return 1", (mod_sources, stderr)
            for name, source in parts:
                source = source.rstrip()
                assert mod_sources["help_mod." + name] == source, (name, mod_sources, stderr)
                for cell_sources in all_sources:
                    assert cell_sources[name] == source, (name, cell_sources, stderr)

        def test_ipython_autoreload(self):
            # %autoreload should reload an imported Coconut module when its source changes, and update what's already been imported from it
            mod_source = "data P(x):\n    def add(self) = {n} |> (.+self.x)\ndef val() = {n} |> (.+0)\n"
            with using_temp_files({
                "reload_mod.coco": mod_source.format(n=1),
                "run_shell.py": """
import os
from coconut.icoconut.root import CoconutShell
shell = CoconutShell.instance(colors="NoColor")
def change_to(n):
    old_time = os.stat("reload_mod.coco").st_mtime
    with open("reload_mod.coco", "w") as mod_file:
        mod_file.write(""" + repr(str(mod_source)) + """.format(n=n))
    os.utime("reload_mod.coco", (old_time + 10, old_time + 10))
for cell in [
    "%load_ext autoreload\\n%autoreload 2",
    "import reload_mod\\nfrom reload_mod import val, P\\np = P(10)",
    "vals = [(reload_mod.val(), val(), p.add())]",
    "change_to(20)",
    "vals.append((reload_mod.val(), val(), p.add()))",
    "change_to('(')",
    "vals.append((reload_mod.val(), val(), p.add()))",
    "change_to(300)",
    "vals.append((reload_mod.val(), val(), p.add()))",
]:
    shell.user_ns["change_to"] = change_to
    shell.run_cell(cell)
print("<vals>" + repr(shell.user_ns["vals"]))
""",
            }) as temp_dir:
                stdout, stderr, _ = call_output([sys.executable, "run_shell.py"], cwd=temp_dir, color=False)
            vals = stdout.rpartition("<vals>")[-1].strip()
            # (each change is a different length because Python's bytecode cache can miss changes of the same length in the same second)
            assert vals == "[(1, 1, 11), (20, 20, 30), (20, 20, 30), (300, 300, 310)]", (stdout, stderr)

        def test_embed_variables(self):
            # Coconut's built-ins shouldn't replace the variables of what it's embedded in, or be added to them
            call_python(
                ["-c", "\n".join((
                    "from coconut.icoconut.embed import CoconutShellEmbed",
                    "def interact(self, *args, **kwargs):",
                    "    assert self.user_ns['count'] == 1 and self.user_ns['data'] == 2, self.user_ns",
                    "    assert self.user_ns['scan'].__module__.endswith('__coconut__'), self.user_ns",
                    "    self.user_ns['count'] += 1",
                    "CoconutShellEmbed.interact = interact",
                    "import coconut",
                    "count, data = 1, 2",
                    "coconut.embed()",
                    "assert count == 2 and data == 2 and 'scan' not in globals()",
                    "print('<success>')",
                ))],
                assert_output=True,
                assert_output_only_at_end=False,
            )

        def test_kernel_run_cell_kwargs(self):
            # newer ipykernels pass extra kwargs (cell_id, cell_meta) that older IPythons don't accept (#908)
            call_python(
                ["-c", "\n".join((
                    "from coconut.icoconut.root import CoconutShell, filter_kwargs_for",
                    "def old_run_cell(self, raw_cell, store_history=False, silent=False, shell_futures=True, cell_id=None): pass",
                    "assert filter_kwargs_for(old_run_cell, dict(cell_id=1, cell_meta=2)) == dict(cell_id=1)",
                    "assert filter_kwargs_for(lambda **kwargs: None, dict(cell_id=1, cell_meta=2)) == dict(cell_id=1, cell_meta=2)",
                    "res = CoconutShell.instance().run_cell('x = 1 |> (.+1)', cell_id='abc', cell_meta=dict(cellId='abc'))",
                    "assert res.success, res",
                    "assert CoconutShell.instance().user_ns['x'] == 2",
                    "print('<success>')",
                ))],
                assert_output="<success>",
            )

        def test_kernel_install_args(self):
            # the arguments to coconut --jupyter install, such as --user, should be used for all of the kernels
            from coconut.command import command as command_module
            install_cmds = []

            class NonInstallingCommand(command_module.Command):
                def get_jupyter_command(self):
                    return ["jupyter"]

                def get_jupyter_kernels(self, jupyter):
                    return []

                def run_silent_cmd(self, cmd):
                    install_cmds.append(cmd)

            old_install_custom_kernel = command_module.install_custom_kernel
            command_module.install_custom_kernel = lambda logger: "installed"
            try:
                NonInstallingCommand().start_jupyter(["install", "--user"])
            finally:
                command_module.install_custom_kernel = old_install_custom_kernel
            assert len(install_cmds) == 1 + len(icoconut_default_kernel_names), install_cmds
            assert all(cmd[-1] == "--user" for cmd in install_cmds), install_cmds

        def test_kernel_installation(self):
            assert icoconut_custom_kernel_name in list_kernel_names()
            call(["coconut", "--jupyter"], assert_output=kernel_installation_msg)
            kernels = list_kernel_names()
            for kernel in (icoconut_custom_kernel_name,) + icoconut_default_kernel_names:
                assert kernel in kernels

        def test_kernel_launch(self):
            # every kernel should launch the same way, which keeps the notebook's directory off of sys.path
            #  until Coconut has been imported, so that a coconut package there can't be imported instead
            for kernel_dir in icoconut_default_kernel_dirs:
                with univ_open(os.path.join(kernel_dir, "kernel.json"), "r") as kernel_file:
                    kernel_dict = json.load(kernel_file)
                assert kernel_dict == get_kernel_dict(kernel_dict["argv"][0], kernel_dict["display_name"]), kernel_dict
                assert kernel_dict["metadata"]["debugger"] == (not kernel_dir.endswith("py2")), kernel_dict
            temp_dir = tempfile.mkdtemp()
            try:
                # kernels installed by older versions of Coconut should get updated
                old_kernel_file = os.path.join(temp_dir, "kernel.json")
                for old_kernel, new_metadata in (
                    ({"argv": ["python3", "-m", "coconut.icoconut", "-f", "{connection_file}"]}, {"debugger": True}),
                    ({"argv": get_kernel_argv("python3")}, {"debugger": True}),
                    # (but not anything the user has changed)
                    ({"argv": get_kernel_argv("python3"), "metadata": {"debugger": False, "other": 1}}, {"debugger": False, "other": 1}),
                    ({"argv": ["python3", "-m", "ipykernel_launcher", "-f", "{connection_file}"]}, None),
                ):
                    old_kernel.update({"display_name": "Old", "language": "coconut"})
                    with univ_open(old_kernel_file, "w") as kernel_file:
                        kernel_file.write(json.dumps(old_kernel))
                    assert update_old_kernel_file(old_kernel_file) == (new_metadata is not None), old_kernel
                    with univ_open(old_kernel_file, "r") as kernel_file:
                        updated_kernel = json.load(kernel_file)
                    if new_metadata is None:
                        assert updated_kernel == old_kernel, updated_kernel
                    else:
                        assert updated_kernel == dict(get_kernel_dict("python3", "Old"), metadata=new_metadata), updated_kernel
                    assert not update_old_kernel_file(old_kernel_file), updated_kernel

                # start the kernel as Jupyter does, in the directory of a notebook with a coconut package next to it
                if sys.version_info >= (3, 7):
                    notebook_dir = os.path.join(temp_dir, "notebook")
                    os.makedirs(os.path.join(notebook_dir, "coconut"))
                    shadow_ran_file = os.path.join(temp_dir, "shadow_ran")
                    with univ_open(os.path.join(notebook_dir, "coconut", "__init__.py"), "w") as shadow_file:
                        shadow_file.write("open(" + repr(shadow_ran_file) + ", 'w').close()\n")
                    with univ_open(os.path.join(notebook_dir, "notebook_module.py"), "w") as module_file:
                        module_file.write("x = 'notebook module'\n")
                    with using_kernel(get_kernel_dict(sys.executable, "Test"), temp_dir, cwd=notebook_dir) as client:
                        # (cells should still be able to import modules from the notebook's directory)
                        reply = client.execute_interactive(
                            "import notebook_module\nassert notebook_module.x |> .upper() == 'NOTEBOOK MODULE'",
                            timeout=120,
                            output_hook=lambda msg: None,
                        )
                        assert reply["content"]["status"] == "ok", reply["content"]
                    assert not os.path.exists(shadow_ran_file)
            finally:
                shutil.rmtree(temp_dir)

        # (older Pythons only have versions of ipykernel without a debugger)
        if CPYTHON and sys.version_info >= (3, 8):
            def test_kernel_garbage_collection(self):
                # what ipykernel does when garbage collection starts shouldn't wait forever if that's in the middle of listing the threads,
                #  as it did below Python 3.10, where the same thread can't take the lock for that twice
                import threading
                from coconut.icoconut.root import CoconutKernel
                if not hasattr(CoconutKernel, "_clean_thread_parent_frames"):
                    # (ipykernel 7 doesn't do anything then)
                    return

                class FakeKernel(CoconutKernel):
                    _stdout = _stderr = None

                    def __init__(self):
                        """Don't set up a real kernel."""

                def collect_garbage_while_listing():
                    with threading._active_limbo_lock:
                        FakeKernel()._clean_thread_parent_frames("start", {})

                old_lock = threading._active_limbo_lock
                threading._active_limbo_lock = threading.Lock()
                try:
                    FakeKernel()._clean_thread_parent_frames("start", {})
                    collecting = threading.Thread(target=collect_garbage_while_listing)
                    collecting.daemon = True
                    collecting.start()
                    collecting.join(30)
                    assert not collecting.is_alive()
                finally:
                    threading._active_limbo_lock = old_lock

            def test_kernel_debugger(self):
                # JupyterLab's debugger should work with the Coconut code of cells and of what they import
                kernel_dict = get_kernel_dict(sys.executable, "Test")
                assert kernel_dict["metadata"] == {"debugger": True}, kernel_dict
                helper = """
def describe(shape):
    kind = shape.kind |> .upper()
    text = f"{kind} {shape.w}"
    return text
""".lstrip()
                with using_temp_files({"debug_helper.coco": helper}) as temp_dir:
                    with using_kernel(kernel_dict, temp_dir, cwd=temp_dir) as client:
                        debugger = KernelDebugger(client)
                        debugger.save_stacks_to(os.path.join(temp_dir, "stacks.txt"))

                        # only the user's variables should be shown, whether or not the debugger has been turned on
                        assert debugger.run_cell("xs = [1, 2] |> map$(.+1) |> list\ndef f(0) = 0") is None
                        variables = debugger.request("inspectVariables")["variables"]
                        assert debugger.without_groups(variables) == {"xs": "[2, 3]"}, variables
                        assert debugger.run_cell("del xs, f") is None
                        debugger.turn_on()

                        definitions = """
import debug_helper

case def area:
    case(("circle", r)) = 3 * r ** 2
    case(("rect", w, h)):
        # there's no code on this line
        size = w * h
        return size

data Shape(kind, w):
    def scale(self, k):
        scaled = self.w * k
        return Shape(self.kind, scaled)
""".lstrip()
                        assert debugger.run_cell(definitions, breakpoints=[6, 12]) is None
                        uses = """
shape = Shape("rect", 3).scale(2)
area((shape.kind, shape.w, 4)) |> print
debug_helper.describe(shape) |> print
""".lstrip()
                        in_uses = [("<module>", line) for line in uses.splitlines()]
                        assert debugger.run_cell(uses, breakpoints=[3]) == [("scale", "scaled = self.w * k"), in_uses[0]]
                        assert debugger.get_variables() == {"self": "Shape(kind='rect', w=3)", "k": "2"}
                        assert debugger.resume("next") == [("scale", "return Shape(self.kind, scaled)"), in_uses[0]]
                        assert debugger.get_variables()["scaled"] == "6"

                        # (as in Python cells, a breakpoint on a comment is put on the line of code before it)
                        assert debugger.resume("continue") == [("area", 'case(("rect", w, h)):'), in_uses[1]]
                        assert debugger.resume("next") == [("area", "size = w * h"), in_uses[1]]
                        variables = debugger.get_variables()
                        assert variables == {"*args": "(('rect', 6, 4),)", "**kwargs": "{}", "w": "6", "h": "4"}, variables
                        result = debugger.request("evaluate", expression="[w, h] |> map$(.+1) |> list", frameId=debugger.frame, context="watch")
                        assert result["result"] == "[7, 5]", result

                        assert debugger.resume("continue") == [in_uses[2]]
                        variables = debugger.get_variables()
                        assert set(variables) == {"debug_helper", "shape"}, variables

                        # in a module that was imported
                        helper_path = os.path.join(os.path.realpath(temp_dir), "debug_helper.coco")
                        assert debugger.resume("stepIn") == [("describe", "kind = shape.kind |> .upper()"), in_uses[2]]
                        assert os.path.realpath(debugger.path) == helper_path, debugger.path
                        assert debugger.request("source", source={"path": debugger.path}) == {"content": helper, "mimeType": "text/x-python"}
                        module_paths = [os.path.realpath(module["path"]) for module in debugger.request("modules")["modules"]]
                        assert helper_path in module_paths, module_paths
                        debugger.set_breakpoints(debugger.path, [4])
                        assert debugger.resume("continue") == [("describe", "return text"), in_uses[2]]
                        assert debugger.get_variables()["text"] == "'RECT 6'"
                        assert debugger.resume("continue") is None
                        assert debugger.output == "24\nRECT 6\n", debugger.output

                        # each line should be a single step, and stepping past the end of a cell shouldn't stop the next one
                        steps = "match [x, y] in [[1, 2]]: pass\nmatch [x] + rest = [1, 2, 3]\ntotal = (\n    rest\n    |> sum\n)\nprint(x, rest, total)"
                        assert debugger.run_cell(steps, breakpoints=[2]) == [("<module>", "match [x] + rest = [1, 2, 3]")]
                        assert debugger.resume("next") in ([("<module>", line)] for line in ("total = (", "rest"))
                        while True:
                            stack = debugger.resume("next")
                            assert stack is not None, debugger.output
                            if stack == [("<module>", "print(x, rest, total)")]:
                                break
                            # (each statement of a cell is run by itself, and below Python 3.10, the end of it is on its first line)
                            step_lines = ("rest", "|> sum") if PY310 else ("rest", "|> sum", "total = (")
                            assert stack in ([("<module>", line)] for line in step_lines), stack
                        assert debugger.resume("next") is None
                        assert debugger.output == "1 [2, 3] 5\n", debugger.output
                        assert debugger.run_cell("rest |> print") is None
                        assert debugger.output == "[2, 3]\n", debugger.output

                        debugger.request("disconnect", restart=False, terminateDebuggee=False)
                        assert debugger.run_cell(uses) is None
                        assert debugger.output == "24\nRECT 6\n", debugger.output

        if sys.version_info >= (3, 7):
            def test_papermill(self):
                # papermill should be able to pass parameters to a Coconut notebook
                cells = [
                    {"cell_type": "code", "execution_count": None, "metadata": {"tags": tags}, "outputs": [], "source": source}
                    for tags, source in ((["parameters"], "xs = []"), ([], "xs |> map$(.+1) |> list"))
                ]
                kernelspec = {"name": "coconut_papermill_test", "display_name": "Test", "language": "coconut"}
                with using_temp_files({
                    "in.ipynb": json.dumps({"cells": cells, "metadata": {"kernelspec": kernelspec}, "nbformat": 4, "nbformat_minor": 4}),
                    "params.yaml": "xs: [1, 2]\n",
                    "jupyter/kernels/coconut_papermill_test/kernel.json": json.dumps(dict(kernelspec, argv=get_kernel_argv(sys.executable))),
                    # (so that this tests the entry point in this version, whether or not it's what's installed)
                    "path/coconut_papermill_test-1.dist-info/METADATA": "Metadata-Version: 2.1\nName: coconut_papermill_test\nVersion: 1\n",
                    "path/coconut_papermill_test-1.dist-info/entry_points.txt": "[papermill.engine]\n" + "\n".join(papermill_engines) + "\n",
                }) as temp_dir:
                    call_python(
                        ["-m", "papermill", "in.ipynb", "out.ipynb", "-f", "params.yaml", "--no-progress-bar"],
                        cwd=temp_dir,
                        env=dict(
                            os.environ,
                            JUPYTER_PATH=os.path.join(temp_dir, "jupyter"),
                            PYTHONPATH=os.pathsep.join([os.path.join(temp_dir, "path")] + os.environ.get("PYTHONPATH", "").split(os.pathsep)).rstrip(os.pathsep),
                        ),
                    )
                    with univ_open(os.path.join(temp_dir, "out.ipynb"), "r") as out_file:
                        out_cells = json.load(out_file)["cells"]
                    assert [cell["execution_count"] for cell in out_cells] == [1, 2, 3], out_cells
                    assert out_cells[-1]["outputs"][0]["data"]["text/plain"] == ["[2, 3]"], out_cells

        # (there are no pseudo-terminals for pexpect to use on Windows)
        if not WINDOWS and not PYPY:
            def test_jupyter_console(self):
                p = spawn_cmd("coconut --jupyter console")
                pexpect(p, "In")
                p.sendline("%load_ext coconut")
                pexpect(p, "In")
                p.sendline("`exit`")
                if sys.version_info[:2] != (3, 6):
                    pexpect(p, "Shutting down kernel|shutting down")
                if p.isalive():
                    p.terminate()


@add_test_func_names
class TestCompilation(unittest.TestCase):

    def test_simple_no_line_numbers(self):
        run_runnable(["-n", "--no-line-numbers"])

    def test_simple_keep_lines(self):
        run_runnable(["-n", "--keep-lines"])

    def test_simple_no_line_numbers_keep_lines(self):
        run_runnable(["-n", "--no-line-numbers", "--keep-lines"])

    def test_simple_minify(self):
        run_runnable(["-n", "--minify"])

    if sys.version_info >= get_target_info(get_psf_target()):
        def test_simple_psf(self):
            run_runnable(["-n", "--target", "psf"])

    def test_normal(self):
        run(api_extras=True, without_packages=True)

    # (Pyright can't parse some of the newest Python's syntax, e.g. Python 3.15's unpacking in comprehensions)
    if PYRIGHT and sys.version_info[:2] < newest_python:
        def test_pyright_sys(self):
            run(["--pyright"], agnostic_target="sys", expect_retcode=None, check_errors=False)  # fails due to tutorial type errors

    if MYPY:
        def test_mypy_sys(self):
            run(["--mypy"] + mypy_args, agnostic_target="sys", expect_retcode=None, check_errors=False)  # fails due to tutorial mypy errors

    if sys.version_info[:2] in always_sys_versions:
        def test_always_sys(self):
            run(agnostic_target="sys", always_sys=True)

    def test_target(self):
        run(agnostic_target=(2 if PY2 else 3))

    def test_no_tco(self):
        run(["--no-tco"])

    def test_package(self):
        run(["--package"])

    def test_standalone(self):
        run(["--standalone"])

    if PY35:
        def test_no_wrap(self):
            run(["--no-wrap"])

    if TEST_ALL:
        if CPYTHON:
            def test_any_of(self):
                with using_env_vars({
                    adaptive_any_of_env_var: "True",
                    reverse_any_of_env_var: "True",
                }):
                    run(api_extras=True)  # (these change how Coconut parses)

        def test_strict_keep_lines(self):
            run(["--strict", "--keep-lines"])

        def test_and(self):
            run(["--and"])  # src and dest built by comp

        def test_run_arg(self):
            run(use_run_arg=True, api_extras=True)  # (extras then runs in the same process as the command)

        def test_run_dir(self):
            run(run_directory=True)

        if not PYPY and not PY26:
            def test_jobs_zero(self):
                run(["--jobs", "0"])

        if not PYPY:
            def test_incremental(self):
                with using_env_vars({incremental_parsing_env_var: "True"}):
                    with using_caches():
                        run(manage_cache=False)
                        run(["--force"], manage_cache=False)

    if get_bool_env_var("COCONUT_TEST_VERBOSE"):
        def test_verbose(self):
            run(["--jobs", "0", "--verbose"])

    if get_bool_env_var("COCONUT_TEST_TRACE"):
        def test_trace(self):
            run(["--jobs", "0", "--trace"], check_errors=False)


if TEST_ALL:
    @add_test_func_names
    class TestExternal(unittest.TestCase):

        if not PYPY or PY2:
            def test_prelude(self):
                with using_paths(prelude):
                    comp_prelude(["--strict", "--pure"], expect_retcode=None)
                    if MYPY and PY38:
                        run_prelude()

        if CPYTHON and PY310:  # (pyprover needs Python 3.10+)
            def test_pyprover(self):
                with using_paths(pyprover):
                    comp_pyprover(["--strict"])
                    run_pyprover()

        if PY312:  # reduce test load

            def test_bbopt(self):
                with using_paths(bbopt):
                    comp_bbopt()
                    if not PYPY and PY38 and not PY310:
                        install_bbopt()

        # (the tests are for CPython, and they're always the newest Python's tests, which
        #  are only run on the newest Python, and backported to older versions of Python)
        if CPYTHON and not PY2:
            def test_cpython(self):
                with using_paths(cpython):
                    modules = get_cpython_tests()
                    if running_newest_python:
                        comp_cpython_tests()
                        run_cpython_tests(modules)
                    else:
                        backport_cpython_tests()

        def test_imp_issue(self):
            with using_paths(imp_issue_dir):
                if not os.path.exists(imp_issue_dir):
                    call(["git", "clone", imp_issue_git])
                with using_env_vars({"PYTHONPATH": os.pathsep.join([imp_issue_dir, os.environ.get("PYTHONPATH", "")])}):
                    call_coconut(["-r", os.path.join(imp_issue_dir, "main.coco")])


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main()

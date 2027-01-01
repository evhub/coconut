#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Claude
License: Apache 2.0
Description: Checks the examples in DOCS.md and HELP.md (main_test.py's test_docs_examples runs this).

To check them by hand (it only takes a few seconds):

    python coconut/tests/docs_examples.py

Every code block that's marked as coconut, coconut_pycon, coconut_python, or python is compiled as Coconut and run on its own,
as if it was entered into the interpreter. What makes one fail:

- Any error, and, if it's Coconut, any warning or --strict error (other than for shadowing a built-in in that built-in's section).
- A comment after a print that isn't what it prints, a literal in a comment after an expression that isn't its value, or a comment
  that starts with the name of an error (as in "# TypeError: ...") after a line that doesn't raise it.
- In an interpreter session, output that isn't what it shows.
- Code under **Python:** that prints something different than the code under **Coconut:** before it, or gives a variable that they
  both have a different value.

Code with a placeholder in it, such as <pattern>, describes syntax, so it isn't compiled. If an example uses something that it
doesn't define, such as input_list, define that in contexts below rather than in the documentation, which can also check what the
example defines. The other dictionaries below are for the few examples that can't be checked like the others.

DOCS.md is the specification of the language. If it doesn't agree with what Coconut does, don't just change it to make this pass.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import ast
import collections
import io
import itertools
import multiprocessing
import os
import re
import shutil
import sys
import tempfile
import textwrap
import time
import traceback
import types
import warnings

from coconut.__coconut__ import CoconutWarning
from coconut.api import collect_warnings, format_code, get_state, parse, setup
from coconut.exceptions import CoconutTargetError
from coconut.util import univ_open

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# the first version of Python that has the syntax of all of the Python examples; on older ones, they're compiled as Coconut
python_examples_version = (3, 12)

# how code blocks are marked (ones with no language are for commands, output, and descriptions of syntax)
coconut_languages = ("coconut", "coconut_pycon")
python_languages = ("coconut_python", "python")
other_languages = ("", "bash", "toml", "yaml", "ini", "elisp", "lua", "markdown", "{contents}", "{eval-rst}")

# a line that's supposed to raise an error
raises_comment = re.compile(r"(\S.*?) +# (?:[Rr]aises (?:an? )?)?(\w+Error)\b")

# a placeholder, such as <pattern>, in code without the strings and comments in it
placeholder = re.compile(r"<[A-Za-z][\w. ]*>")
string_or_comment = re.compile(r"""\"[^"\n]*\"|'[^'\n]*'|#.*""")

# -----------------------------------------------------------------------------------------------------------------------
# EXCEPTIONS:
# -----------------------------------------------------------------------------------------------------------------------

# Everything here is keyed by a line of the example that it's for (one that isn't in the examples of any other section).

# examples that aren't compiled, and why
not_compiled = {
    "(|>)    => pipe forward": "it's a list of operators",
    "x `f` y  =>  f(x, y)": "it's a list of equivalent syntax",
    'pattern ::= and_pattern ("or" and_pattern)*  # match any': "it's a grammar",
    '.attr1.attr2        =>  operator.attrgetter("attr1.attr2")': "it's a list of equivalent syntax",
    "(::)        => (*its) => flatten(its)  # like a :: b, but not lazy": "it's a list of operators",
    'imagnumber ::= (floatnumber | intpart) ("j" | "J" | "i" | "I")': "it's a grammar",
    "3.14i   10.i    10i     .001i   1e100i  3.14e-10i": "it's a list of literals",
    "@addpattern(func)": "... stands for the function's parameters",
    r"\\cdef f(x):": "it's Cython",
    "cdef f(x):": "it's Cython",
    "> coconut --mypy": "it shows what MyPy says",
    ">>> a: str = count()[0]": "it shows what MyPy says",
}

# examples that are compiled but not run, and why
not_run = {
    "import micropip": "it's for Pyodide",
    "lazy import module_name": "it's about modules that don't exist",
    "seq = get_elem() :: seq": "it's an example of what crashes Python",
    "import expensive_mod": "it's about modules that don't exist",
    "from hatchling.builders.hooks.plugin.interface import BuildHookInterface": "it's a build hook, for Hatch to run",
    "packages=find_and_compile_packages(),": "it's a setup.py",
    'exec(parse(input(), mode="block"))': "it waits for input",
    "from stats import mean": "it's another file in the project that HELP.md describes",
}

# packages that Coconut doesn't require, and that the examples that have these words in them are only run with
optional_packages = {
    "anyio": "anyio",
    "async_map": "anyio",
    "cattrs": "cattrs",
    "numpy": "numpy",
    "trio_util": "trio_util",
}

# examples that use other processes, which run the file that they're in again if they can't be forked, so they're only run on Linux
uses_processes = re.compile(r"\bPool\(|process_map|using_processes")

# the first version of Python that can run each example, if the compiler can't tell (since it isn't about the syntax)
needs_python = {
    "@functools.cached_property": (3, 8),
    "config = frozendict({\"debug\": False, \"level\": 1})": (3, 15),
    # they have annotations that don't exist when they're run, and only Python 3.14+ evaluates annotations lazily
    "def __matmul__(self, other: Vec) -> float:": (3, 14),
    "x: List[str] = [\"a\", \"b\"]": (3, 14),
}

pipe_before = """
class obj:
    class attribute:
        @staticmethod
        def method(arg) = ["method", arg]
def func(*args) = args
args, index = 1, 1
"""

generator_before = """
import contextlib
@contextlib.asynccontextmanager
async def aclosing(agen):
    try:
        yield agen
    finally:
        await agen.aclose()
received = []
async def my_generator():
    for i in range(3):
        received.append(i)
        yield i
"""

async_after = """
import asyncio
from coconut.builtins import and_then as real_and_then, and_then_await as real_and_then_await
async def f(x, y) = x + y
async def g(x) = x * 2
for and_then_, and_then_await_ in [(and_then, and_then_await), (real_and_then, real_and_then_await)]:
    assert asyncio.run(and_then_(f, (.*2))(1, y=2)) == 6 == asyncio.run(and_then_await_(f, g)(1, y=2))
"""

# what's run before and after each example, so that it has everything that it uses and to check what it defines (this also
#  applies to the code under **Python:** for the code under **Coconut:** that has the given line, to check that they do the same)
contexts = {
    # Lambdas
    "square = (=> _**2)": ("", "assert square(3) == 9"),
    "get_random_number = (=> random.random())": ("", "assert 0 <= get_random_number() < 1"),
    # Partial Application
    "def new_f(x, *args, **kwargs):": (
        "def f(*args, **kwargs) = (args, kwargs)",
        "assert new_f(1, 2, y=3) == f$(x=?)(1, 2, y=3) == ((2,), {'x': 1, 'y': 3})",
    ),
    "def partial(func, *args, **keywords):": ("", "assert partial(pow, 2)(3) == pow$(2)(3) == 8 and partial(int, base=2)('10') == 2"),
    # Pipes
    "obj |> .attribute |> .method(args) |> func$(args) |> .[index]": (pipe_before, ""),
    "func(args, obj.attribute.method(args))[index]": (pipe_before, ""),
    "xs |> filter$(x => x > 0) |> map$(x => x * 2) |> list": ("xs = [-1, 1, 2]", ""),
    "async def do_stuff(some_data) = (": (
        "import asyncio\nasync def async_func(x) = x + 1\ndef post_proc(x) = x * 2",
        "print(asyncio.run(do_stuff(1)))",
    ),
    # Function Composition
    "fog = f..g": ("def f(*args) = ('f', args)\ndef g(*args) = ('g', args)", "print(fog(1, 2), f_into_g(1, 2))"),
    # Infix Functions
    "def a `mod` b = a % b": ("x = 5", ""),
    # Defining Python Operators
    "def self + other = ...      # def __add__(self, other)": ("", "assert Vec() + 1 is ... is -Vec()"),
    "def (-)(self) = ...         # def __neg__(self)": ("", "assert Vec() + 1 is ... is Vec() - 1"),
    # None Coalescing
    "could_be_none() ?? calculate_default_value()": ("def could_be_none() = None\ndef calculate_default_value() = 1", ""),
    "foo ??= 10  # foo is still 1": ("", "assert (foo, bar) == (1, 10)"),
    "baz ??= expensive_task()  # right hand side isn't evaluated": ("def expensive_task():\n    raise AssertionError()", "assert baz == 0"),
    "could_be_none?.attr     # attribute access": ("""
class could_be_none:
    def __init__(self, arg=None):
        self.arg = arg
    def __call__(self) = self
    def __getitem__(self, i) = ("item", i)
    def __repr__(self) = "could_be_none(" + repr(self.arg) + ")"
    @staticmethod
    def method() = "method"
could_be_none.attr = [could_be_none()]
arg, index = 1, 0
""", ""),
    # Protocol Intersection
    "def foo(xy: X &: Y) -> None:": ("", "class XYImpl:\n    x = 'x'\n    y = 'y'\nfoo(XYImpl())"),
    # match
    'case [first, *rest]:  # also matches "abc" and {"a": 1} until Coconut v4': ("value = 1", ""),
    "case ([x] :: rest, acc) = total(rest, acc + x)": ("", "assert total(range(5), 0) == 10"),
    "def describe(shape: Circle | Rect | None) -> str:": ("data Circle(r)\ndata Rect(w, h)", """
assert describe(None) == "nothing"
assert describe(Circle(200)) == "big circle"
assert describe(Circle(1)) == describe(Rect(2, 5)) |> .replace("1.0", "1") == "circle of radius 1"
"""),
    "case def sieve:": ("", "assert sieve(range(2, 20)) |> list == [2, 3, 5, 7, 11, 13, 17, 19]"),
    "# (with Circle, Square, and Rect defined as classes, Shape as their Union, and MatchError as Coconut's MatchError)": (
        "from coconut.builtins import MatchError\nunion Shape:\n    data Circle(r)\n    data Square(side)\n    data Rect(w, h)", """
assert spread([1, 2, 6]) == 2
assert area(Rect(2, 3)) == 6
assert respond("say hello world") == "hello world"
assert describe(123) == "a positive number with 3 digits"
assert shipping(1, "US") == 2
assert shipping(1, ("EU", "France")) == 7
"""),
    "def describe(x) = match x:": ("", "assert describe(0) == 'zero' and describe(1) == 'nonzero'"),
    "# (with Circle and Rect defined as classes)": ("data Circle(r)\ndata Rect(w, h)", ""),
    # data
    "data Report(rows) from Cached:": ("", """
report = Report([1, 2])
assert report.total == 3
report.note = "draft"
try:
    report.rows = []
except AttributeError:
    pass
else:
    assert False
"""),
    '"""Immutable arbitrary-length vector."""': ("", """
v = vector(3, 4)
assert abs(v) == 5 and v + v == vector(6, 8) and -v == vector(-3, -4) and v - vector(1, 1) == vector(2, 3)
"""),
    "data namedpt(name `isinstance` str, x `isinstance` int, y `isinstance` int):": ("", "assert namedpt('a', 3, 4).mag() == 5"),
    "data vec(*xs)": ("", "assert vec(1, 2) |> list == [1, 2]"),
    "match data vec(*xs)": ("", "assert vec(1, 2) |> list == [(1, 2)]"),
    "case data Shape:": ("", "assert Circle(1).kind() == 'circle' and Square(1) `isinstance` Shape"),
    'for {"user": uid, **_} in get_data():': ("def get_data() = [{'user': 1, 'other': 2}, {'user': 3}]", ""),
    'with open_connection() as {"host": host, "port": int(port), **_}:': (
        "import contextlib\n@contextlib.contextmanager\ndef open_connection():\n    yield {'host': 'localhost', 'port': 80}", "",
    ),
    # final
    "def final f(x) = x + 1": ("", "assert f(1) == 2 and g(1) == 1"),
    "x = 2  # OK - creates new binding in f's scope, doesn't modify outer x": ("", "assert f() == 3 and x == 1"),
    "final x = 2  # OK - new final binding that shadows outer x": ("", "assert f() == 2 and x == 1"),
    r"\x = 2  # OK - bypasses final check": ("", "assert x == 2"),
    'final GREETING = "Hello"': ("", "assert calculate_area(1) == PI"),
    # async with for
    "async with aclosing(my_generator()) as values:": (generator_before, "assert received == [0, 1, 2]"),
    "async for value in my_generator():": (generator_before, "assert received == [0, 1, 2]"),
    "async with for value in aclosing(my_generator()):": (generator_before, "assert received == [0, 1, 2]"),
    # lazy import
    "lazy import json": ("", "print(data, od)"),
    # Handling Keyword/Variable Name Overlap
    ":match [x, y] = input_list": ("input_list = [1, 2]", ""),
    # Statement Lambdas
    "L |> map$(def (x) =>": ("L = [1, 2, 4]", ""),
    "f = def (c: str) -> None => print(c)": ("", "f('c')\nassert g(2, 3) == 8"),
    # Implicit Partial Application
    "mod$ <| 5 <| 3": ("def mod(a, b) = a % b", ""),
    # Operator Functions
    'port = config.port ?? (raise)(ConfigError("no port set"))': (
        "class ConfigError(Exception)\nclass config:\n    port = 80", "assert port == 80",
    ),
    # Update Sections
    "moved = player._replace(pos=player.pos._replace(x=player.pos.x + 1), hp=player.hp - 10)": ("""
import copy
data Point(x, y)
data Player(name, pos, hp)
player = Player("Alice", Point(0, 0), 100)
class Config:
    def __init__(self, debug):
        self.debug = debug
config = Config(False)
""", """
assert moved == Player("Alice", Point(1, 0), 90) and heal(moved).hp == 100
assert [p.hp for p in damaged] == [99, 89] and bumped == (11, 2, 3) and fixed == {"board": ["", "", "X"]}
assert debug_config.debug and not config.debug
"""),
    # Match Comprehensions
    "result = [a + b for Pair(a, b) in pairs]": ("", "assert result == [3, 7]"),
    "# using coconut's Pair data type": ("data Pair(a, b)\npairs = [Pair(1, 2), Pair(3, 4)]", "assert result == [3, 7]"),
    # Enhanced Type Annotation
    "class SupportsOp[T, U, V](Protocol):": ("from typing import Protocol", ""),
    "class SupportsMinus[T, U, V](Protocol):": ("from typing import Protocol", ""),
    "class SupportsInv[T, V](Protocol):": ("from typing import Protocol", ""),
    "def smallest[T <: (<)](xs: T[]) -> T = min(xs)": ("", "assert smallest([2, 1]) == 1 and sort_on([1, 2], (-)) == [2, 1]"),
    'foo[0] = 1   # MyPy error: "Unsupported target for indexed assignment"': ("", "assert foo[0] == 1"),
    "def int_map(": ("", "print(int_map((x) => x + 1, [1, 2]))"),
    # Type Expressions
    "class TreeParser(Parser[type (int; TreeParser[])])": ("", "print(get_port({'port': 1}), get_port({}), TreeParser(int).parse('1'))"),
    # Keyword Argument Name Elision
    "really_long_variable_name_1=,": ("""
def get_1() = 1
def get_2() = 2
def main_func(**kwargs) = kwargs
""", ""),
    "f(long_variable_name=)": ("long_variable_name = 1\ndef f(**kwargs) = kwargs", "assert f(long_variable_name=) == {'long_variable_name': 1}"),
    "f(long_variable_name=long_variable_name)": ("long_variable_name = 1\ndef f(**kwargs) = kwargs", ""),
    # Anonymous Namedtuples
    '(id=1, name="Alice"),': ("", "print([(user.id, user.name) for user in users])"),
    # Implicit Function Application and Coefficients
    "quad = 5 x**2 + 3 x + 1": ("x = 2", ""),
    # Alternative Ternary Operator
    "result = if_true if condition else if_false": ("condition, if_true, if_false = True, 1, 2", "assert result == 1"),
    "if should_use_a() then a": ("""
a, b, c, fallback = "abcd"
def should_use_a() = False
def should_use_b() = True
def should_use_c() = True
""", ""),
    # Set Literals and Dict Literals
    "by_name = fd{p.name: p for p in people}": ("data Person(name)\npeople = [Person('Alice')]", ""),
    # Tail Call Optimization
    "# unlike in Python, this function will never hit a maximum recursion depth error": ("", "assert factorial(5) == 120 and factorial(5000) > 0"),
    "case def is_even:": ("", "assert is_even(10000) and is_odd(10001)"),
    # case Functions
    "type(tree: Leaf | Node, scale: int) -> int": ("data Leaf(n)\ndata Node(l)", "assert total(Leaf(2), 3) == 6 and total(Node(1), 3) == 1"),
    'case(name, greeting="Hello") = f"{greeting}, {name}!"': ("", "assert greet('A') == 'Hello, A!' and greet('A', 'Hi') == 'Hi, A!'"),
    "async yield case def ticks:": ("", """
async def test_ticks() = [x async for x in ticks(3)]
assert asyncio.run(delayed(1)) == 1 and countdown(3) |> list == [3, 2, 1] and asyncio.run(test_ticks()) == [0, 1, 2]
"""),
    "case def my_min[T <: (<=)]:": ("", "assert my_min(1, 2) == 1 == my_min(3, 1) == my_min([2, 1, 3])"),
    "match def factorial(0) = 1": ("", "assert factorial(5) == 120"),
    "yield def empty_it(): pass": ("", "print(list(empty_it()))"),
    "funcs.append(inner_func)": ("", "print([func() for func in outer_func()])"),
    "def MyClass.my_method(self):": ("class MyClass", "print(MyClass().my_method())"),
    # Destructuring Assignment and Type Parameter Syntax
    "ListOrSet: TypeAlias = list[_T] | set[_T]": ("from typing import TypeVar", ""),
    "data D[T](x: T, y: T)": ("", "assert D(1, 2).y == my_ident(2)"),
    "data Node(left, right) from Tree": ("", "assert Node(Empty(), Leaf(1)) `isinstance` Tree and Tree() `isinstance` Tree"),
    # Statement Nesting and except
    "else: match [head] + tail in input_list:": ("input_list = [1, 2, 3]\ndef invalid(xs) = False", ""),
    "except SyntaxError, ValueError as err:": ("arg = 'a'\nunsafe_func = int\ndef handle(err) = print(type(err))", ""),
    "except ParseError as err if err.args matches (_, {\"recoverable\": True, **_}):": ("""
import errno
from collections.abc import Mapping
import os
class ParseError(Exception)
def parse(text):
    raise ParseError("message", {"recoverable": True, "partial": "partial"})
default_config = "default"
""", "print(read_config('/no such file'), read_config(os.devnull))"),
    "assert result == expected": ("result = expected = 1", ""),
    # In-line global And nonlocal Assignment
    "global state_a, state_b = 10, 100": ("state_c = 0", ""),
    # Enhanced Parenthetical Continuation
    "with (open('/path/to/some/file/you/want/to/read') as file_1,": ("""
import io
def open(path, mode="r"):
    if mode == "r":
        return io.StringIO("contents")
    file = io.StringIO()
    file.write = print
    return file
""", ""),
    # addpattern
    "def _add_pattern(base_func, add_func):": ("from functools import partial\nfrom coconut.builtins import MatchError", """
def zero(0) = "zero"
def one(1) = "one"
def other(x) = "other"
assert [addpattern(zero, one, other)(x) for x in range(3)] == ["zero", "one", "other"]
assert addpattern(zero)(other)(0) == "zero"
"""),
    "areas = shapes |> map$(addpattern(": (
        "import math\ndata Circle(r)\ndata Rectangle(w, h)\nshapes = [Circle(1), Rectangle(1, 2)]",
        "assert areas |> list == [math.pi, 2]",
    ),
    "def prepattern(base_func):": ("from coconut.builtins import addpattern", "def base(x) = x\n@prepattern(base)\ndef first(0) = 'first'\nassert (first(0), first(1)) == ('first', 1)"),
    "def factorial(0) = 1": ("", "assert factorial(5) == 120"),
    # memoize, override, recursive_generator
    "def count_vowels(sentence):": ("from coconut.builtins import memoize", "assert count_vowels('hello') == 2"),
    "def fib(n if n < 2) = n": ("", "print(fib(50))"),
    "@override": ("", "assert B().f(1) == 3"),
    "seq = get_elem() :: seq": ("def get_elem() = (1,)", ""),
    "def seq() = get_elem() :: seq()": ("def get_elem() = (1,)", "assert seq()$[:3] |> list == [1, 1, 1]"),
    "def fib() = (1, 1) :: map((+), fib(), fib()$[1:])": ("", "assert fib()$[:6] |> list == [1, 1, 2, 3, 5, 8]"),
    # Expected
    # (not with neither or both of a result and an error, which the real one doesn't allow, and the repr of the real one doesn't show
    #  the result if there's an error)
    "data Expected[T, E <: BaseException = BaseException](result: T? = None, error: E? = None):": ("", """
from coconut.builtins import Expected as real_Expected
def results(cls):
    good, bad = cls(1), cls(error=ValueError("a"))
    yield from (good, bad, bool(good), bool(bad), good |> fmap$(.+1), bad |> fmap$(.+1), cls(None) |> fmap$(str))
    yield from (good.and_then(cls), bad.and_then(cls), cls(good).join(), cls(bad).join(), bad.join())
    yield from (good.map_error(str), bad.map_error(str), good.or_else(cls), bad.or_else(cls))
    yield from (bad.handle(ValueError, str), bad.handle(TypeError, str), good.handle(ValueError, str))
    yield from (safe_call(bad.expect_error, TypeError), bad.expect_error(ValueError), good.expect_error(TypeError))
    yield from (safe_call(bad.unwrap), good.unwrap(), safe_call(good.join))
    yield from (good.result_or_else(str), bad.result_or_else(str), good.result_or(2), bad.result_or(2))
def contents(x) = tuple(x) if x `isinstance` (Expected, real_Expected) else x
assert results(Expected) |> map$(contents ..> repr) |> list == results(real_Expected) |> map$(contents ..> repr) |> list
"""),
    "safe_call(might_raise_IOError).handle(IOError, const 10).unwrap()": ("def might_raise_IOError():\n    raise IOError()", ""),
    "match some_expected:": ("some_expected = Expected(1)", "some_expected = Expected(error=1)"),
    "case Expected(error=ValueError()):": ("", """
assert describe("1\\n2") == "adds up to 3"
assert describe("1\\n2\\\\") == "line 2 never ends"
assert describe("a") == "has something that isn't a number"
"""),
    "data Ok(value: T)": ("", "assert Ok(1) `isinstance` Result and Err(2).error == 2"),
    # sentinel
    'MISSING = sentinel("MISSING")': ("", "print(MISSING, first([1]), first([], default=2))\ntry:\n    first([])\nexcept ValueError as err:\n    print(err)"),
    # fmap
    "async def fmap_over_async_iters(func, async_iter):": ("", """
import asyncio
async def agen():
    yield 1
    yield 2
async def test() = ([x async for x in fmap_over_async_iters((.+1), agen())], [x async for x in fmap((.+1), agen())])
assert asyncio.run(test()) == ([2, 3], [2, 3])
"""),
    # call, safe_call, ident, const, flip, lift, lift_apart
    "def call(f, /, *args, **kwargs) = f(*args, **kwargs)": ("", "assert call(dict, [(1, 2)], a=3) == {1: 2, 'a': 3}"),
    "def safe_call(f, /, *args, **kwargs):": ("", "assert safe_call(int, '1') == Expected(1) and safe_call(int, 'a').error `isinstance` ValueError"),
    "async def async_safe_call(f, /, *args, **kwargs):": ("", """
import asyncio
async def int_(x) = int(x)
assert asyncio.run(async_safe_call(int_, "1")) == Expected(1)
assert asyncio.run(async_safe_call(int_, "a")).error `isinstance` ValueError
"""),
    "res, err = safe_call(=> 1 / 0) |> fmap$(.+1)": ("", "assert res is None and err `isinstance` ZeroDivisionError"),
    "def ident(x, *, side_effect=None):": ("", "assert ident(1, side_effect=print) == 1"),
    "dbg = ident$(side_effect=print)": ("", "print(total, labeled)"),
    "def const(value) = (*args, **kwargs) => value": ("", "assert const(1)(2, a=3) == 1"),
    "flip(f, 2)(x, y) == f(y, x)": ("f = (-)\nx, y = 1, 2", ""),
    # (not with nargs=0, for which the real one doesn't change the arguments but this one duplicates them)
    "def flip(f, nargs=None) =": ("", """
from coconut.builtins import flip as real_flip
def f(*args, **kwargs) = (args, kwargs)
for nargs in (None, 1, 2, 3, 4):
    assert flip(f, nargs)(1, 2, 3, a=4) == real_flip(f, nargs)(1, 2, 3, a=4), nargs
"""),
    "lift(f)(g, h)(z) == f(g(z), h(z))": ("f = (-)\ndef g(z) = z * 2\ndef h(z) = z + 5\nz = 3", ""),
    "def lift(f) = (": ("", """
def f(*args, **kwargs) = (args, kwargs)
assert lift(f)((.+1), a=(.*2))(3) == f(4, a=6)
"""),
    "lift_apart(f)(g, h)(z, w) == f(g(z), h(w))": ("f = (-)\ndef g(z) = z * 2\ndef h(z) = z + 5\nz, w = 3, 4", ""),
    "def lift_apart(f) = (": ("", """
from coconut.builtins import lift_apart as real_lift_apart
def f(*args, **kwargs) = (args, kwargs)
for func in (lift_apart, real_lift_apart):
    assert func(f)((.+1), a=(.*2))(3, a=4) == f(4, a=8)
    for args, kwargs, error in [((3, 4), {"a": 1}, ValueError), ((3,), {}, KeyError), ((3,), {"a": 1, "b": 2}, KeyError)]:
        assert safe_call(=> func(f)((.+1), a=(.*2))(*args, **kwargs)).error `isinstance` error, (func, args, kwargs)
"""),
    "xs_and_xsp1 = ident `lift(zip)` map$(=>_+1)": ("", "print(list(xs_and_xsp1([1, 2])), min_and_max([2, 1]), plus_and_times(3, 4))"),
    "first_false_and_last_true = (": ("", "print(first_false_and_last_true([1, 0, 2, 0]))"),
    # and_then, async_map
    "def and_then[**T, U, V](": ("", async_after),
    "load_and_send_data = (": ("""
import asyncio
async def load_data_async() = 1
def proc_data(x) = x + 1
async def send_data(x) = x * 2
""", "print(asyncio.run(load_and_send_data()))"),
    # makedata
    "def datamaker(data_type):": ("from coconut.builtins import makedata", "data Pair(a, b)\nassert datamaker(Pair)(1, 2) == Pair(1, 2)"),
    "data Tuple(elems):": ("", "assert Tuple(1, 2).elems == (1, 2)"),
    # reiterable, starmap
    "xs = reiterable(xs)": ("", "print(list(percentages([1, 3])), list(percentages(iter([1, 3]))))"),
    "def starmap(function, iterable):": ("", "assert list(starmap(pow, [(2,5), (3,2), (10,3)])) == [32, 9, 1000]"),
    "def zip_longest(*args, fillvalue=None):": ("from itertools import repeat", "assert list(zip_longest('ABCD', 'xy', fillvalue='-')) == [tuple(xs) for xs in 'Ax By C- D-'.split()]"),
    "def takewhile(predicate, iterable):": ("", "assert list(takewhile((.<5), [1, 4, 6, 4, 1])) == [1, 4]"),
    "def dropwhile(predicate, iterable):": ("", "assert list(dropwhile((.<5), [1, 4, 6, 4, 1])) == [6, 4, 1]"),
    "negatives = numiter |> takewhile$(x => x < 0)": ("numiter = [-2, -1, 0, -3]", ""),
    "positives = numiter |> dropwhile$(x => x < 0)": ("numiter = [-2, -1, 0, -3]", ""),
    "def flatten(iterables):": ("", "assert list(flatten(['ABC', 'DEF'])) == list('ABCDEF')"),
    "def scan(function, iterable):": ("", "assert list(scan((+), [1, 2, 3, 4, 5])) == [1, 3, 6, 10, 15] and list(scan((*), [1, 2, 3, 4, 5])) == [1, 2, 6, 24, 120]"),
    "def count(start=0, step=1):": ("", "assert count(10)$[:3] |> list == [10, 11, 12] and count(2.5, 0.5)$[:3] |> list == [2.5, 3.0, 3.5]"),
    "def cycle(iterable):": ("", "assert cycle('ABCD')$[:6] |> list == list('ABCDAB')"),
    "def cartesian_product(*args, repeat=1):": ("", """
from coconut.builtins import cartesian_product as real_cartesian_product
for func in (cartesian_product, real_cartesian_product):
    assert list(func("ABCD", "xy")) == [tuple(xs) for xs in "Ax Ay Bx By Cx Cy Dx Dy".split()]
    assert list(func(range(2), repeat=3)) == [tuple(map(int, xs)) for xs in "000 001 010 011 100 101 110 111".split()]
    assert list(func([1], repeat=0)) == [()] and safe_call(=> list(func([1], repeat=-1))).error `isinstance` ValueError
"""),
    "def chain(*iterables):": ("", "assert list(chain('ABC', 'DEF')) == list('ABCDEF')"),
    # multi_enumerate, all_equal, tee, consume
    "enumerated_array = []": ("", "assert enumerated_array == [((0, 0), 1), ((0, 1), 2), ((1, 0), 3), ((1, 1), 4)]"),
    "original, temp = tee(original)": ("original = iter(range(8))", ""),
    "def tee(iterable, n=2):": ("import collections", """
from coconut.builtins import tee as real_tee
for func in (tee, real_tee):
    xs, ys, zs = func(iter([1, 2]), 3)
    assert next(xs) == 1 == next(ys) and list(xs) == [2] == list(ys) and list(zs) == [1, 2] and list(xs) == []
"""),
    "def consume(iterable, keep_last=0):": ("import collections", "assert consume(range(5), keep_last=2) |> list == [3, 4]"),
    # process_map and thread_map, collectby and mapreduce
    "thread_map(get_data_for_user, get_all_users()) |> list |> print": ("def get_data_for_user(user) = user * 2\ndef get_all_users() = [1, 2]", ""),
    "def mapreduce.using_processes(key_value_func, iterable, *, reduce_func=None, ordered=False, chunksize=1, max_workers=None, timeout=None):": ("""
from coconut.builtins import mapreduce as real_mapreduce
def key_value(x) = (x % 2, x)
class mapreduce:
    def __new__(cls, *args, **kwargs) = real_mapreduce(*args, **kwargs)
""", """
for func in (mapreduce.using_processes, real_mapreduce.using_processes):
    assert func(key_value, range(4), ordered=True, max_workers=2) == {0: [0, 2], 1: [1, 3]}
    assert func(key_value, range(4), reduce_func=(+), max_workers=2) == {0: 2, 1: 4}
"""),
    "|> collectby$(.user, value_func=.balance, reduce_func=(+))": ("data Item(user, balance)\nbalance_data = [Item('a', 1), Item('b', 2), Item('a', 3)]", ""),
    "async_func: async T -> U,": ("", """
import asyncio
async def add(x, y) = x + y
assert asyncio.run(async_map(add, [1, 2], [3, 4])) == [4, 6]
"""),
    "|> async_map$(load_page)": ("import asyncio\nasync def load_page(url) = 'page: ' + url", "print(asyncio.run(load_pages(['a', 'b'])))"),
    # TYPE_CHECKING
    "case(n) = n * factorial(n-1)": ("", "print(factorial(5))"),
    # Formatting
    "ys = (": ("xs = [-2, 1]", "assert ys == [2]"),
    "conn => rows(conn) |> map$(": ("""
data Row(id)
def with_connection(f) = f(None)
def rows(conn) = [Row(1), Row(2)]
updates = [Row(2)]
""", ""),
    "def next_state(state: State, event: Event) -> State = match state, event:": ("""
union State:
    data Loading(url, tries)
    data GaveUp(url, tries, error)
union Event:
    data Failed(error)
max_tries = 2
mirrors = {"a": "b"}
""", """
assert next_state(Loading("a", 2), Failed("c")) == GaveUp("a", 2, "c")
assert next_state(Loading("a", 1), Failed("c")) == Loading("b", 1) == next_state(Loading("b", 1), Failed("c"))
"""),
    "second_argument,": ("""
def some_function(*args, **kwargs) = {"status": "done", "value": {"items": args, "count": 1}}
def some_other_function(*args) = args
some_collection = [1]
""", "assert process(1, 2, 3, 4, 5) == 1"),
    # Tracebacks
    "|> starmap$(safe_div)": ("pairs = [(4, 2)]\ndef safe_div(a, b) = a / b", ""),
    # coconut.api and coconut.doctest
    r'assert format_code("x=1\ny=2\n", line_ranges=[(2, 2)]) == "x=1\ny = 2\n"': ("from coconut.api import format_code", ""),
    "from coconut.doctest import testmod": ("", "from coconut.doctest import testmod as run_doctests\nassert run_doctests() == (0, 2)"),
}

# examples that are several alternatives, each on a line of its own, that can't all be in the same program
separate_lines = {
    "final x: int = 1",
}

# examples that give warnings (or errors with --strict) on purpose, and what those say (a regular expression)
expected_warnings = {
    # what the text around them says that Coconut warns about
    'case [first, *rest]:  # also matches "abc" and {"a": 1} until Coconut v4': "the case on line 2 takes strings that this one matches",
    "print_type()  # appears to work": "Possible misuse of addpattern with non-pattern-matching function",
    # deprecated syntax, next to what replaces it
    'cases {"a": 1, "b": 2}:': "deprecated cases keyword",
    'case 0: "zero"': "is deprecated and will be removed in Coconut v4",
    "case data Shape:": "is deprecated and will be removed in Coconut v4",
    # they show different ways to import things that aren't used
    "from math import final pi": "found unused import",
    "lazy import module_name": "found unused import|assignment shadows imported",
}

# examples that give warnings (or errors with --strict) although they aren't about that (don't add any)
unidiomatic = {
    "xs |> filter$(x => x > 0) |> map$(x => x * 2) |> list": "needless lambda",
    "quad = 5 x**2 + 3 x + 1": "found syntax with new behavior in Coconut v3",
    '"value": {"items": [first_item, *other_items], "count": int(count)},': "assignment shadows builtin 'count'",
    "class ClassA[T: str]:": "found use of ':' as a type parameter bound declaration operator",
}

# lines whose comments say that they don't work without saying what error they raise, and that error
line_errors = {
    "v.x = 2  # this will fail because data objects are immutable": "AttributeError",
    "range(10) |> filter$(i => i>3) |> .[0]  # doesn't work": "TypeError",
}

# lines that are commented out since they don't compile, and part of the error that they give
commented_out_errors = {
    "# recursive def sum_to(n) = 0 if n <= 0 else n + sum_to(n - 1)": "tail call",
    "# PI = 3.14  # ERROR - cannot reassign final variable 'PI'": "final variable 'PI'",
}

# comments after a print that don't say what it prints
prose_comments = {
    "v |> print  # all data types come with a built-in __repr__",
    "squares$[:4] |> list |> print  # the same squares, which are only computed once",
    "print(foo())  # 2 (!)",
    "labeled = range(3) |> map$(ident$(side_effect=print$(\"item:\"))) |> list  # prints item: 0, item: 1, item: 2",
}

# names that are meant to be different in the code under **Python:** than in the code under **Coconut:** before it (or "print",
#  for what it prints)
known_differences = {
    "PI = 3.14 # No compile-time enforcement - reassignment is allowed": ("PI",),
    "print(my_counter)": ("print",),
    "cache = {tuple(settings.items()): \"cached\"}  # MappingProxyType isn't hashable": ("cache",),
    # (the names of the types are different)
    'namedtuple("_", "id, name")(1, "Alice"),': ("users",),
    # (an assignment function whose body is ... returns it)
    "def simulate(seed, steps): ...  # some expensive computation": ("results",),
    # (it doesn't print it, which "after" checks)
    "enumerated_array = []": ("print",),
}

# all of the above
exceptions_names = (
    "not_compiled", "not_run", "needs_python", "contexts", "separate_lines", "expected_warnings", "unidiomatic",
    "line_errors", "commented_out_errors", "prose_comments", "known_differences",
)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


class Example(object):
    """A code block. label is what's in bold before it, such as Coconut or Python, if anything."""

    def __init__(self, lineno, section, label, language, code):
        self.lineno = lineno
        self.section = section
        self.label = label
        self.language = language
        self.is_python = language in python_languages
        self.warned = False
        self.code = code
        self.lines = [line.strip() for line in code.splitlines()]

    def split(self):
        """Get each line of this example as an example of its own."""
        return [Example(self.lineno + i, self.section, self.label, self.language, line + "\n") for i, line in enumerate(self.code.splitlines())]

    def get(self, exceptions, default=None):
        """Get what the given exceptions have for this example."""
        for line in self.lines:
            if line in exceptions:
                return exceptions[line]
        return default

    def is_in(self, exceptions):
        """Whether the given exceptions have this example."""
        return any(line in exceptions for line in self.lines)


def get_examples(docs):
    """Get all of the code blocks in the given documentation."""
    fence = section = label = language = start = None
    indent = 0
    code = []
    for i, line in enumerate(docs.splitlines()):
        fence_match = re.match(r"( *)(`{3,})(.*)", line)
        if fence is not None:
            if line.startswith(fence):
                yield Example(start, section, label, language, "\n".join(code) + "\n")
                fence = None
            else:
                code.append(line[indent:])
        elif fence_match:
            indent = len(fence_match.group(1))
            fence = line[:fence_match.end(2)]
            language = fence_match.group(3).strip()
            start = i + 2  # the line number of the first line of code
            code = []
        elif line.startswith("#"):
            # (the headings inside of a section, like Example, are about the same thing as the section)
            if not line.startswith("#" * 5):
                section = line.lstrip("#").strip()
            label = None
        else:
            label_match = re.match(r"\*\*(\w+):\*\*$", line)
            if label_match:
                label = label_match.group(1)


def session_to_code(session):
    """Split an interpreter session into its code and its output."""
    code, output = [], []
    in_statement = False  # whether the next line can continue a statement
    for line in session.splitlines():
        if line.startswith(">>> "):
            in_statement = True
            in_block = line.startswith(">>> @") or line.endswith(":")
        else:
            so_far = "".join(code)
            in_statement = in_statement and (in_block or any(so_far.count(opener) > so_far.count(closer) for opener, closer in ("()", "[]", "{}")))
        if in_statement:
            code.append(line[len(">>> "):])
        else:
            output.append(line)
    return "\n".join(code) + "\n", "\n".join(output) + "\n"


def comparable(value):
    """Convert to something whose repr only depends on what's in the given value, so that e.g. a list and an iterator over
    the same things are the same."""
    if isinstance(value, dict):
        return dict(value) if isinstance(value, collections.defaultdict) else value
    # (typing.TypeVarTuples and what has them in it are infinitely nested iterables of themselves)
    if (
        hasattr(value, "__iter__")
        and not hasattr(value, "_fields")
        and not isinstance(value, (str, bytes, type, io.IOBase))
        and type(value).__module__ not in ("typing", "typing_extensions")
    ):
        items = [comparable(item) for item in itertools.islice(value, 1000)]
        return sorted(items, key=repr) if isinstance(value, (set, frozenset)) else items
    return value


def is_installed(package):
    """Whether the given package can be imported."""
    try:
        __import__(package)
    except ImportError:
        return False
    else:
        return True


class Output(object):
    """A sys.stdout that keeps what's written to it."""
    encoding = "utf-8"

    def __init__(self):
        self.written = ""

    def write(self, text):
        self.written += text

    def flush(self):
        pass


def to_run(example):
    """Get the code to run for the given example, which checks that lines whose comment says that they raise an error do."""
    # (a string at the start of an interpreter session is an expression, but at the start of a file it's a docstring)
    lines = ["pass"] if example.language == "coconut_pycon" else []
    for line in example.code.splitlines():
        raises = raises_comment.match(line)
        if raises or line.strip() in line_errors:
            code, error = raises.groups() if raises else (line, line_errors[line.strip()])
            lines += ["try:", "    " + code, "except " + error + ":", "    pass", "else:", "    raise AssertionError(" + repr("doesn't raise a " + error + ": " + line) + ")"]
        else:
            lines.append(line)
    code = "\n".join(lines) + "\n"
    if re.search(r"(?m)^(async (with|for)|await)\b", code):
        code = "import asyncio\nasync def _example():\n" + "".join("    " + line + "\n" for line in code.splitlines()) + "asyncio.run(_example())\n"
    return code


class Checker(object):
    """Checks all of the examples in a file."""

    def __init__(self, name, run):
        self.name = name
        self.run = run  # whether to run all of the examples, rather than just the ones that aren't in ```coconut blocks
        self.counts = collections.OrderedDict((kind, 0) for kind in ("compiled", "run", "compared", "syntax", "not compiled", "too new"))
        self.failures = []
        self.state = get_state(None)
        setup(target="sys", strict=True, state=self.state)
        self.header_names = {}
        exec(parse("", "sys", state=self.state, keep_internal_state=False), self.header_names)

    def fail(self, example, problem, line=1):
        """Add a failure. line is the number of the line of the example that it's on."""
        self.failures.append("{name}:{lineno} ({section}{label}): {problem}".format(
            name=self.name,
            lineno=example.lineno + line - 1,
            section=example.section,
            label=", " + example.label if example.label else "",
            problem=problem,
        ))

    def compile(self, code, mode="sys"):
        """Compile the given code."""
        return parse(code, mode, state=self.state, keep_internal_state=False)

    def new_module(self, names):
        """Make a module with Coconut's built-ins and the given names in it."""
        # it's __main__, as when running it as a script, so that other processes can get what it defines
        module = types.ModuleType(str("__main__"))
        module.__dict__.update(self.header_names)
        module.__dict__.update(names)
        return module

    def get_names(self, module):
        """Get what the given module defines, other than Coconut's built-ins."""
        return {
            name: value for name, value in module.__dict__.items()
            if not name.startswith("_") and not (name in self.header_names and self.header_names[name] is value)
        }

    def can_run(self, example):
        """Whether the given example can be run here."""
        return (
            (self.run or example.language != "coconut")
            and not example.is_in(not_run)
            and sys.version_info >= example.get(needs_python, (3,))
            and (sys.platform.startswith("linux") or not uses_processes.search(example.code))
            and all(is_installed(package) for word, package in optional_packages.items() if re.search(r"\b" + word + r"\b", example.code))
        )

    def check_compiles(self, example, known_names):
        """Check that the given example compiles without any errors or warnings, returning whether it does."""
        for commented_out, error in commented_out_errors.items():
            if commented_out in example.lines:
                uncommented = example.code.replace(commented_out, re.match(r"# (.*?)(  # .*)?$", commented_out).group(1))
                try:
                    self.compile(uncommented)
                except Exception as err:
                    if error not in str(err):
                        self.fail(example, "gives a different error when uncommented: " + str(err))
                else:
                    self.fail(example, "doesn't give an error when uncommented: " + commented_out)

        with collect_warnings(strict_errors=True) as problems:
            try:
                self.compile(example.code)
            except CoconutTargetError:
                self.counts["too new"] += 1
                return False
            except Exception as err:
                self.fail(example, "{}: {}".format(type(err).__name__, err), getattr(err, "line", None) or 1)
                return False
        self.counts["compiled"] += 1
        if not example.is_python:
            for problem in problems:
                undefined = re.search(r"found undefined name '(\w+)'", str(problem))
                shadowed = re.search(r"assignment shadows builtin '(\w+)'", str(problem))
                if not (
                    undefined and (known_names is None or undefined.group(1) in known_names)
                    # (a section about a built-in can show what it's equivalent to)
                    or shadowed and shadowed.group(1) in example.section
                ):
                    self.warn(example, problem)
        return True

    def warn(self, example, problem):
        """Add a failure for a warning, unless it's supposed to be there."""
        message = "{}: {}".format(type(problem).__name__, problem)
        for exceptions in (expected_warnings, unidiomatic):
            expected = example.get(exceptions)
            if expected and re.search(expected, message):
                example.warned = True
                return
        self.fail(example, message, getattr(problem, "line", None) or 1)

    def execute(self, code, module, filename, exact=False):
        """Run the given Python code as if it was entered into the interpreter, printing the values of its expressions."""
        def show(value):
            if value is not None:
                print(repr(value) if exact else re.sub(r" at 0x\w+", "", repr(comparable(value))))

        tree = ast.parse(code, filename)
        for statement in tree.body[0 if ast.get_docstring(tree) is None else 1:]:
            if isinstance(statement, ast.Expr):
                call = ast.parse("_docs_show(None)").body[0].value
                call.args = [statement.value]
                statement.value = ast.fix_missing_locations(ast.copy_location(call, statement.value))
        module._docs_show = show
        exec(compile(tree, filename, "exec", 0, True), module.__dict__)

    def run_example(self, example, names, after, exact=False):
        """Run the given example, returning what it printed and its variables."""
        module = types.ModuleType(str("__main__"))
        module.__file__ = os.path.join(self.examples_dir, "example_{}.py".format(example.lineno))
        code = to_run(example)
        if not (example.is_python and sys.version_info >= python_examples_version):
            code = self.compile(code)
        with univ_open(module.__file__, "w") as compiled_file:
            compiled_file.write(code)

        real_main, sys.modules["__main__"] = sys.modules["__main__"], module
        real_stdout, sys.stdout = sys.stdout, Output()
        try:
            module.__dict__.update(names)
            self.execute(code, module, module.__file__, exact)
            after_module = self.new_module(self.get_names(module))
            self.execute(self.compile(after, "block"), after_module, "<after>")
            return sys.stdout.written, self.get_names(after_module)
        finally:
            sys.stdout = real_stdout
            sys.modules["__main__"] = real_main

    def check_comments(self, example, output):
        """Check that comments that say what a line prints are right."""
        printed = output.splitlines()
        for i, line in enumerate(example.lines):
            comment_match = re.match(r"(.*?\S) +# (.*)$", line)
            if not comment_match or line in prose_comments or raises_comment.match(line):
                continue
            code, comment = comment_match.groups()
            if not re.search(r"\bprint\b", code):
                # (a line that isn't a print can have any comment, but one that's a value has to be the line's value)
                try:
                    comment = repr(comparable(ast.literal_eval(comment)))
                except Exception:
                    continue
            if comment in printed:
                del printed[:printed.index(comment) + 1]
            else:
                self.fail(example, "doesn't print {comment!r} (or not in that order); it prints:\n{output}".format(comment=comment, output=output), i + 1)

    def check(self, docs):
        """Check all of the examples."""
        self.examples_dir = tempfile.mkdtemp()
        coconut_results = []  # what the examples under **Coconut:** that haven't been compared yet gave
        try:
            for example in get_examples(docs):
                if example.language in other_languages:
                    if example.label in ("Coconut", "Python"):
                        self.fail(example, "is missing a language")
                    continue
                if example.language not in coconut_languages + python_languages:
                    self.fail(example, "unknown language: " + example.language)
                    continue

                # the examples under **Python:** are in the same order as the ones under **Coconut:** that they're equivalent to
                coconut_results = [result for result in coconut_results if result[0].section == example.section]
                equivalent = coconut_results.pop(0) if example.label == "Python" and coconut_results else None
                output = names = None
                try:
                    for part in example.split() if example.is_in(separate_lines) else [example]:
                        result = self.check_example(part, equivalent)
                    if result is not None:
                        output, names = result
                except BaseException:
                    # (without the parts of the traceback that are in this file)
                    self.fail(example, re.sub(r'(?m)^  File "[^"]*docs_examples\.py".*\n(    .*\n)*', "", traceback.format_exc()).strip())
                if example.label == "Coconut":
                    coconut_results.append((example, output, names))
        finally:
            shutil.rmtree(self.examples_dir)

    def check_example(self, example, equivalent):
        """Check the given example, returning what it printed and what it defined if it was run. equivalent is the same for
        the Coconut example that it's equivalent to."""
        if example.is_in(not_compiled):
            self.counts["not compiled"] += 1
            return None
        if placeholder.search(string_or_comment.sub("", example.code)):
            self.counts["syntax"] += 1
            return None
        expected_output = None
        if example.language == "coconut_pycon":
            example.code, expected_output = session_to_code(example.code)
        # (methods to add to a class are indented)
        example.code = textwrap.dedent(example.code)

        before, after = self.run and (example.get(contexts) or equivalent and equivalent[0].get(contexts)) or ("", "")
        names = {}
        if before:
            with collect_warnings(strict_errors=True):
                before_module = self.new_module({})
                before = self.compile(before, "block")
                self.execute(before, before_module, "<before>")
                names = self.get_names(before_module)
                # (the code under **Python:** only has the built-ins that are imported here)
                names.update(
                    (alias.name, before_module.__dict__[alias.name]) for statement in ast.parse(before).body
                    if isinstance(statement, ast.ImportFrom) for alias in statement.names if alias.name in self.header_names
                )
        compiles = self.check_compiles(example, names if self.run else None)
        run = compiles and self.can_run(example)
        if example.section == "Formatting" and example.label is None and format_code(example.code) != example.code:
            self.fail(example, "isn't formatted")
        if run:
            with collect_warnings(strict_errors=True), warnings.catch_warnings(record=True) as runtime_warnings:
                warnings.simplefilter("always", CoconutWarning)
                output, names = self.run_example(example, names, after, exact=expected_output is not None)
            for warning in runtime_warnings:
                if isinstance(warning.message, CoconutWarning):
                    self.warn(example, warning.message)
        if compiles and not example.warned:
            for exceptions in (expected_warnings, unidiomatic):
                if example.get(exceptions):
                    self.fail(example, "doesn't warn about " + example.get(exceptions))
        if not run:
            return None
        self.counts["run"] += 1
        self.check_comments(example, output)
        if expected_output is not None and output.split() != expected_output.split():
            self.fail(example, "prints:\n" + output)
        if equivalent is not None and equivalent[1] is not None:
            _, coconut_output, coconut_names = equivalent
            self.counts["compared"] += 1
            different = example.get(known_differences, ())
            if output != coconut_output and "print" not in different:
                self.fail(example, "prints:\n{}but the Coconut code prints:\n{}".format(output, coconut_output))
            for name in sorted(set(names) & set(coconut_names) - set(different)):
                value, coconut_value = (comparable(module_names[name]) for module_names in (names, coconut_names))
                # (an iterator that's been used up is empty, and there's no way to compare functions, modules, or other objects)
                if value != [] and not callable(value) and " at 0x" not in repr(value) and repr(value) != repr(coconut_value):
                    self.fail(example, "{} is {!r} but it's {!r} in the Coconut code".format(name, value, coconut_value))
        return output, names


def check_exceptions(examples):
    """Get what's wrong with the exceptions above, given all of the examples in each file."""
    for name in exceptions_names:
        for line in globals()[name]:
            sections = [set(example.section for example in file_examples if line in example.lines) for file_examples in examples]
            if not any(sections):
                yield "there's no example with this line, which is in {}: {}".format(name, line)
            elif max(map(len, sections)) > 1:
                yield "there are examples in several sections with this line, which is in {}: {}".format(name, line)


def main():
    start_time = time.time()
    if sys.platform.startswith("linux"):
        multiprocessing.set_start_method("fork")
    examples = []
    failures = []
    for name, run in (("DOCS.md", True), ("HELP.md", False)):  # (test_tutorial runs the examples in HELP.md)
        with univ_open(os.path.join(repo_root, name), "r") as docs_file:
            docs = docs_file.read()
        examples.append(list(get_examples(docs)))
        checker = Checker(name, run)
        checker.check(docs)
        failures += checker.failures
        print("{}: {}".format(name, ", ".join("{} {}".format(count, kind) for kind, count in checker.counts.items())))
    failures += check_exceptions(examples)
    print("\n".join(failures))
    print("took {:.1f} seconds".format(time.time() - start_time))
    print("<{} failures>".format(len(failures)) if failures else "<success>")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Test that Coconut's header doesn't look up names that user code could rebind,
    that the names it imports are in its type stubs, that it (and compiled code) is deterministic,
    and that it still runs what older versions of Coconut compiled.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import ast
import inspect
import sys
import subprocess
import textwrap
import types
import collections
import unittest

try:
    from collections import abc
except ImportError:
    abc = collections

from coconut.root import _wasm_methodcaller_extras
from coconut.constants import (
    CPYTHON,
    specific_targets,
    base_dir,
    base_stub_dir,
    type_checked_builtins,
)
from coconut.compiler.header import getheader
from coconut.util import univ_open

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

# the headers that share a namespace with user code (with --standalone, and in the interpreter, coconut -c, and Jupyter)
shared_namespace_headers = ("file", "code")

# (name, function) pairs that are allowed to look up public names
allowed_lookups = (
    # Python 2's exec statement, which isn't a name lookup there
    ("exec", "_coconut_exec"),
)


def public_global_lookups(code, filename):
    """Get the (name, function) pairs where a function body in code looks up a public (not underscored) global.

    Those lookups happen whenever the function is called, so they break if user code
    in the same namespace rebinds the name (e.g. len = 5), unlike lookups at the module
    level or in class bodies, which happen while the header itself runs."""
    # (imported here since PyPy doesn't have symtable)
    import symtable
    lookups = set()

    def visit(table, in_function):
        in_function = in_function or table.get_type() == "function"
        if in_function:
            for sym in table.get_symbols():
                name = sym.get_name()
                if (
                    sym.is_referenced()
                    and sym.is_global()
                    and not name.startswith("_")
                    and name not in ("True", "False", "None")
                ):
                    lookups.add((name, table.get_name()))
        for child in table.get_children():
            visit(child, in_function)

    visit(symtable.symtable(code, filename, "exec"), False)
    return lookups


class LeakedNameFinder(ast.NodeVisitor):
    """Finds the names that are read after a list comprehension binds them, before anything else does. On Python 2, those get
    the last value that the comprehension bound the name to, rather than what the name otherwise is."""

    def __init__(self):
        self.leaked = {}
        self.comp_names = frozenset()
        self.found = set()

    def visit_all(self, nodes):
        for node in nodes:
            if node is not None:
                self.visit(node)

    def visit_Name(self, node):
        if node.id in self.comp_names:
            pass
        elif not isinstance(node.ctx, ast.Load):
            self.leaked.pop(node.id, None)
        elif node.id in self.leaked:
            self.found.add((self.leaked[node.id], node.id, node.lineno))

    def visit_comp(self, node):
        outer_names = self.comp_names
        targets = [name.id for comp in node.generators for name in ast.walk(comp.target) if isinstance(name, ast.Name)]
        self.visit(node.generators[0].iter)
        self.comp_names = outer_names.union(targets)
        self.generic_visit(node)
        self.comp_names = outer_names
        if isinstance(node, ast.ListComp):
            self.leaked.update((name, node.lineno) for name in targets if name not in outer_names)

    visit_ListComp = visit_GeneratorExp = visit_SetComp = visit_DictComp = visit_comp

    def visit_function(self, node):
        self.visit_all(getattr(node, "decorator_list", []) + node.args.defaults + node.args.kw_defaults)
        outer_leaked = self.leaked
        params = set(arg.arg for arg in ast.walk(node.args) if isinstance(arg, ast.arg))
        self.leaked = dict((name, line) for name, line in outer_leaked.items() if name not in params)
        self.visit_all([node.body] if isinstance(node, ast.Lambda) else node.body)
        self.leaked = outer_leaked
        self.leaked.pop(getattr(node, "name", None), None)

    visit_FunctionDef = visit_Lambda = visit_function

    def visit_assignment(self, node):
        self.visit_all([node.value] + getattr(node, "targets", []) + [getattr(node, "target", None)])

    visit_Assign = visit_AugAssign = visit_AnnAssign = visit_assignment

    def visit_loop(self, node):
        # (twice, for what the next time around the loop gets)
        for _ in range(2):
            self.visit_all([getattr(node, "iter", None), getattr(node, "target", None), getattr(node, "test", None)] + node.body)
        self.visit_all(node.orelse)

    visit_For = visit_While = visit_loop


def shown_to_type_checkers(statements, mypy=True):
    """Get which of the given statements type checkers check, since they take TYPE_CHECKING to be True, and MyPy takes MYPY to be."""
    for statement in statements:
        test = statement.test if isinstance(statement, ast.If) else None
        if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
            shown = shown_to_type_checkers(statement.body, mypy)
        elif isinstance(test, ast.Name) and test.id == "MYPY":
            shown = shown_to_type_checkers(statement.body if mypy else statement.orelse, mypy)
        elif isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Name) and test.operand.id == "TYPE_CHECKING":
            shown = shown_to_type_checkers(statement.orelse, mypy)
        else:
            shown = [statement]
        for shown_statement in shown:
            yield shown_statement


def read_stub(*path):
    """Read the stub file at the given path under Coconut's base stub directory."""
    with open(os.path.join(base_stub_dir, *path)) as stub_file:
        return stub_file.read()


def public_stub_names(statements):
    """Get the public names that the given statements from a stub define for Python 3."""
    names = set()
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(statement.name)
        elif isinstance(statement, ast.Assign):
            names.update(target.id for target in statement.targets)
        elif isinstance(statement, ast.AnnAssign):
            names.add(statement.target.id)
        elif isinstance(statement, (ast.Import, ast.ImportFrom)):
            names.update(alias.name for alias in statement.names if alias.name == alias.asname)
        elif isinstance(statement, ast.If):
            for branch in python_3_branches(statement):
                names.update(public_stub_names(branch))
    return set(name for name in names if not name.startswith("_"))


def python_3_branches(if_statement):
    """Get the blocks of an if statement from a stub that can run on Python 3."""
    test = ast.dump(if_statement.test)
    if "version_info" not in test:
        return [if_statement.body, if_statement.orelse]
    # (newer than any version that a stub could check for)
    namespace = {"sys": collections.namedtuple("sys", ["version_info"])((3, 99))}
    return [if_statement.body if eval(compile(ast.Expression(if_statement.test), "<stub>", "eval"), namespace) else if_statement.orelse]


def names_imported_from_coconut(header):
    """Get the names that header explicitly imports from coconut.__coconut__."""
    names = set()
    for imports in re.findall(r"^\s*from coconut\.__coconut__ import ([^*(\n]+)$", header, re.M):
        names.update(name.strip() for name in imports.split(","))
    return names


# Coconut code with a little of everything, for checking that compiling it always gives the same result
determinism_sample = """
import os.path
from collections import defaultdict, OrderedDict
data Point(x: int, y: int):
    def __add__(self, other) = Point(self.x + other.x, self.y + other.y)
union Shape:
    data Circle(r: float)
    data Square(side: float)
    union Polygon:
        data Rect(w: float, h: float)
        class Irregular
    with:
        def name(self) -> str = type(self).__name__
def area(s: Shape) -> float = match s:
    case Circle(r) = 3.14 * r ** 2
    case Square(side) = side ** 2
    case Rect(w, h) = w * h
    case Irregular() = 0.0
operator <+>
def (<+>)(a, b) = a + b
match def fact(0) = 1
addpattern def fact(int(n) if n > 0) = n * fact(n - 1)
def total(n, acc=0) = total(n - 1, acc + n) if n else acc
xs = [1, 2, 3] |> map$(.+1) |> filter$(x => x % 2) |> list
{"a": a, **rest} = {"a": 1, "b": 2, "c": 3}
[first] + others = xs
move = (.x = 1) ..> (.y = 2)
pairs = {k: v for k, v in zip("abc", count()) if v}
class Thing:
    def method(self, *args, **kwargs) = (args, kwargs, defaultdict(list), OrderedDict(), os.path.sep)
result = value where:
    value = 1 <+> 2
"""

# tail calls the way that older versions of Coconut compiled them
old_tail_calls_sample = """
@_coconut_tco
def down(n):
    return "done" if n == 0 else _coconut_tail_call(up_and_down, n - 1)
@_coconut_tco
def up_and_down(n):
    return _coconut_tail_call(down, n=n)
class Downer:
    @_coconut_tco
    def down(self, n):
        return self if n == 0 else _coconut_tail_call(self.up_and_down, n - 1)
    @_coconut_tco
    def up_and_down(self, n):
        return _coconut_tail_call(self.down, n=n)
@_coconut_tco
def to_built_in(x):
    return _coconut_tail_call(int, x)
"""

# prints a hash of the headers for every target and of determinism_sample compiled for a few targets
determinism_script = """
import hashlib
from coconut.constants import specific_targets
from coconut.compiler.header import getheader
from coconut.util import univ_open
from coconut.api import parse, setup
outputs = []
for target in ("",) + specific_targets:
    for strict in (False, True):
        for which in ("__coconut__", "package:1", "sys", "code", "file"):
            outputs.append(getheader(which, use_hash=None, target=target, no_tco=False, strict=strict, no_wrap=False))
for target in ("", "2", "35", "sys"):
    setup(target=target)
    outputs.append(parse({sample!r}, "sys"))
print(hashlib.sha256("\\n".join(outputs).encode("utf-8")).hexdigest())
""".format(sample=determinism_sample)

# Python 2 sets all of a module's variables to None once nothing refers to it, which can't break what the header shares with other
#  headers or registers with standard classes that everything else uses too
gone_modules_script = """
import gc
import sys
import types
try:
    from collections import abc
except ImportError:
    import collections as abc
from coconut.compiler.header import getheader
from coconut.util import univ_open

header = getheader("code", use_hash=None, target="", no_tco=False, strict=False, no_wrap=False)

def run_header(name):
    module = sys.modules[name] = types.ModuleType(name)
    exec(header, module.__dict__)
    del sys.modules[name]
    return module

# the first header's MatchError is the one that every other header uses
assert not hasattr(sys, "_coconut_MatchError")
MatchError = run_header(str("gone")).MatchError
gc.collect()
module = run_header(str("later"))
assert module.MatchError is MatchError
message = str(MatchError(1, 2))
assert message == "pattern-matching failed for 1 in 2", message

# (as Python 2 does)
values = list(module.__dict__.values())
for name in list(module.__dict__):
    if name != "__builtins__":
        module.__dict__[name] = None

class NewClass(object):
    pass
for cls in vars(abc).values():
    if isinstance(cls, type) and cls is not type(cls):
        issubclass(NewClass, cls)
        isinstance(NewClass(), cls)
"""


# what an Expected is compared with the data type that DOCS.md says it's equivalent to by: what each of these gives has to be the
#  same for both (or raise the same error), so anything that data types can do is worth adding here
expected_checks = r'''
import copy, inspect, pickle
from unittest.mock import ANY

err = ValueError("a")

class Sub(Expected):
    """A subclass with attributes of its own."""

class SlotsSub(Expected):
    __slots__ = ()
    def __bool__(self) = False

data DataSub(result, error) from Expected

def with_dict(obj):
    obj.extra = 1
    return obj

def matched(value) = match value:
    case Expected(1) = "one"
    case Expected(res) = ("result", res)
    case Expected(None, err) = ("error", err)
    case Expected(res, err) = ("both", res, err)

def matched_class(value):
    match value:
        case class Expected(result=1, error=None): return "one"
        case Expected(x, y) and [z, w]: return (x, y, z, w)

def raised(func, *args):
    try:
        return func(*args)
    except Exception as exc:
        return type(exc)

def params(func) = [(name, str(param.kind), param.default is not param.empty) for name, param in inspect.signature(func).parameters.items()]

values = (=> Expected(1)), (=> Expected(None)), (=> Expected(error=err)), (=> Expected(1)._replace(error=err)), (=> Expected(Expected(2))), (=> Sub("sub")), (=> with_dict(Sub(1))), (=> SlotsSub(1)), (=> DataSub(1, None)), (=> DataSub(1, err))

ops = {
    "repr": x => x,
    "str": str,
    "bool": bool,
    "list": list,
    "len": len,
    "reversed": x => list(reversed(x)),
    "items": x => (x[0], x[-1], x[:1], x[::-1], x$[0], list(x$[1:])),
    "bad index": x => x[2],
    "contains": x => (1 in x, None in x, x.count(1), x.index(None)),
    "fields": x => (x.result, x.error, x._fields, x._asdict(), type(x._asdict()).__name__),
    "==": x => (x == x, x == type(x)._make(x), x == Expected(1), Expected(1) == x, x == tuple(x), tuple(x) == x, x == None, x == ANY, ANY == x),
    "!=": x => (x != x, x != Expected(1), x != tuple(x), x != None, x != ANY),
    "NotImplemented": x => (x.__eq__(None), x.__eq__((1, None)), x.__ne__((1, None)), x.__add__(()), x.__mul__(2), x.__rmul__(2)),
    "hash": x => (hash(x) == hash(type(x)._make(x)), hash(x) == hash(tuple(x))),
    "hash unhashable": x => hash(x._replace(result=[])),
    "in a set": x => len({x, type(x)._make(x), Expected(1)}),
    "<": x => x < type(x)(2),
    "< tuple": x => x < (2, None),
    "+": x => x + x,
    "+ tuple": x => x + (1,),
    "tuple +": x => (1,) + x,
    "*": x => x * 2,
    "reversed *": x => 2 * x,
    "_replace": x => x._replace(result=2),
    "_replace error": x => x._replace(error=err),
    "_replace wrong": x => x._replace(wrong=2),
    "__replace__": x => x.__replace__(result=2),
    "_make": x => (x._make([1, 2]), type(x._make([1, 2])).__name__),
    "_make wrong": x => x._make([1]),
    "update": x => x |> (.result = 3),
    "update error": x => x |> (.error = err),
    "update in place": x => x |> (.result += 1),
    "setattr": x => setattr(x, "other", 1),
    "set field": x => setattr(x, "result", 1),
    "dict": x => getattr(x, "__dict__", None),
    "pickle": x => [(pickled, type(pickled).__name__, getattr(pickled, "__dict__", None)) for protocol in range(pickle.HIGHEST_PROTOCOL + 1) for pickled in [pickle.loads(pickle.dumps(x._replace(error=None), protocol))]],
    "pickle error": x => [pickle.loads(pickle.dumps(x._replace(error=ValueError), protocol)) for protocol in range(pickle.HIGHEST_PROTOCOL + 1)],
    "copy": x => [(copied == x, copied, type(copied).__name__, getattr(copied, "__dict__", None)) for copied in [copy.copy(x), copy.deepcopy(x._replace(error=None))]],
    "fmap": x => x |> fmap$(y => (y, 1)),
    "fmap wrong": x => x |> fmap$(y => y + ()),
    "match": matched,
    "match class": matched_class,
    "isinstance": x => (isinstance(x, tuple), isinstance(x, Expected), callable(x)),
    "makedata": x => makedata(type(x), 1, 2),
    "and_then": x => x.and_then(y => Expected((y, 1))),
    "and_then error": x => x.and_then(y => Expected(error=err)),
    "and_then wrong": x => raised(x.and_then, ident),
    "join": x => x.join(),
    "map_error": x => x.map_error(repr),
    "handle": x => x.handle(ValueError, repr),
    "handle other": x => x.handle((KeyError, TypeError), repr),
    "expect_error": x => x.expect_error(ValueError, KeyError),
    "expect_error other": x => x.expect_error(KeyError),
    "unwrap": x => x.unwrap(),
    "or_else": x => x.or_else(y => Expected(y.args)),
    "or_else wrong": x => x.or_else(repr),
    "result_or_else": x => x.result_or_else(repr),
    "result_or": x => x.result_or(5),
}

made = {
    "no arguments": => Expected(),
    "no error": => Expected(error=None),
    "both": => Expected(1, err),
    "both with None": => Expected(None, err),
    "no error by position": => Expected(1, None),
    "by name": => Expected(result=1),
    "wrong name": => raised(=> Expected(value=1)),
    "too many": => raised(Expected, 1, 2, 3),
    "subclass": => (Sub(1), Sub(error=err), DataSub(1, err), SlotsSub(error=err)),
    "params": => params(Expected),
    "class": => (Expected.__name__, Expected.__qualname__, Expected._fields, Expected.__match_args__, Expected._field_defaults, list(Expected.__annotations__), Expected.__slots__),
    "subscript": => (Expected[int, ValueError](1), raised(=> type("Sub", (Expected,), {"__slots__": ()})(1))),
    "base": => (issubclass(Expected, tuple), type("Sub", (Expected, dict.__base__), {})(1)),
    "derive_data_methods": => derive_data_methods(type("Sub", (Expected,), {"__slots__": ()}))(1),
}

def shown(func, *args):
    try:
        return repr(func(*args))
    except Exception as exc:
        return type(exc).__name__ + ": " + str(exc)

def results() = {
    **{name: shown(func) for name, func in made.items()},
    **{name + " " + str(i): shown(op, make()) for name, op in ops.items() for i, make in enumerate(values)},
}
'''

# what data types have that Expected doesn't, since it isn't a typing.Generic (so that it doesn't need typing), although
#  Expected[int, ValueError] still works (and since typing.NamedTuple adds _field_types below Python 3.9), and what Expected has
#  that data types don't, for working with the other copies of itself (_abc_impl is what PyPy has the other _abc_ ones for)
expected_only_data_attrs = ("__orig_bases__", "__parameters__", "__type_params__", "__class_getitem__", "_field_types")
expected_only_own_attrs = ("_coconut_shared_as", "__subclasshook__", "__abstractmethods__", "_abc_impl", "_abc_cache", "_abc_negative_cache", "_abc_negative_cache_version", "_abc_registry", "__class_getitem__")

# what's different for every class, or for every version of Python (the "class" check above compares their __annotations__)
expected_any_attrs = ("__doc__", "__module__", "__firstlineno__", "__annotations__", "__annotate__", "__annotate_func__", "__annotations_cache__", "__classdictcell__")

# the methods that the compiler gives all data types that Expected has its own versions of on purpose, since the Expecteds of all of
#  the copies of the header are equal and have the same hash; if this is what fails, change Expected's in the same way, then this
expected_own_methods = """
class expected_own_methods:
    def __eq__(self, other):
        return _coconut_fields_eq(self, other) if self.__class__ is other.__class__ or not _coconut.isinstance(other, _coconut.tuple) else False
    def __hash__(self):
        return _coconut.hash((self.__class__, _coconut_fields_hash(self)))
"""


def code_contents(code):
    """Get what the given code object does, without where it's from."""
    # (PyPy's own functions have a __code__, but one without any bytecode)
    if not hasattr(code, "co_code"):
        return code
    return (code.co_code, code.co_names, code.co_varnames, code.co_freevars, [
        code_contents(const) if isinstance(const, types.CodeType) else repr(const) for const in code.co_consts
    ])


def class_attrs(cls):
    """Get all of the attributes of the given data type, other than the ones of tuple, object, and typing.Generic."""
    attrs = {}
    for base in reversed(cls.__mro__):
        if base not in (tuple, object) and base.__module__ != "typing":
            attrs.update(vars(base))
    return attrs


def unwrap_method(value):
    """Get the function of a method in the __dict__ of a class."""
    return value.__func__ if isinstance(value, (classmethod, staticmethod)) else value


def expected_problems(definition, target):
    """Get how the built-in Expected is different than the given definition of it, compiled for the given target, is."""
    from coconut.api import collect_warnings, get_state, parse, setup
    state = get_state(None)
    setup(target=target, state=state)
    modules = []
    for name, code in (("coconut_builtin_expected", ""), ("coconut_data_expected", definition)):
        # (pickling needs each one to be in a module of its own)
        module = sys.modules[name] = types.ModuleType(str(name))
        with collect_warnings():  # (for redefining Expected)
            code = parse(code + expected_checks, "exec", state=state) + expected_own_methods
        exec(compile(code, name, "exec", 0, True), module.__dict__)
        modules.append(module)
    builtin, data = modules

    data_results = data.results()
    for check, result in builtin.results().items():
        if result != data_results[check]:
            yield "check '{}': Expected gives {}, but the data type gives {}".format(check, result, data_results[check])

    defined = re.findall(r"(?m)^    def (\w+)", definition)
    builtin_attrs, data_attrs = class_attrs(builtin.Expected), class_attrs(data.Expected)
    for name in sorted(set(builtin_attrs) - set(data_attrs) - set(expected_only_own_attrs + expected_any_attrs)):
        yield "data types don't have Expected's " + name
    for name in sorted(set(data_attrs) - set(expected_only_data_attrs + expected_any_attrs)):
        if name not in builtin_attrs:
            yield "Expected doesn't have the " + name + " that data types have"
            continue
        value, data_value = builtin_attrs[name], data_attrs[name]
        if type(value) is not type(data_value):
            yield "Expected's {} is {!r}, but the data type's is {!r}".format(name, value, data_value)
            continue
        value, data_value = unwrap_method(value), unwrap_method(data_value)
        if not isinstance(value, types.FunctionType):
            if not callable(value) and not hasattr(value, "__get__") and value != data_value:
                yield "Expected's {} is {!r}, but the data type's is {!r}".format(name, value, data_value)
        elif name in defined:
            params, data_params = builtin.params(value), data.params(data_value)
            if params != data_params:
                yield "Expected's {} takes {}, but the data type's takes {}".format(name, params, data_params)
            if inspect.cleandoc(value.__doc__ or "") != inspect.cleandoc(data_value.__doc__ or ""):
                yield "the docstrings of Expected's {} and the data type's are different".format(name)
        elif name in vars(data.expected_own_methods):
            if code_contents(data_value.__code__) != code_contents(vars(data.expected_own_methods)[name].__code__):
                yield "data types have a different {} than Expected's was written for (see expected_own_methods)".format(name)
        elif code_contents(value.__code__) != code_contents(data_value.__code__):
            yield "Expected's {} does something different than the data type's does".format(name)

# -----------------------------------------------------------------------------------------------------------------------
# TESTS:
# -----------------------------------------------------------------------------------------------------------------------


class TestHeader(unittest.TestCase):

    # (symtable's results are a CPython implementation detail)
    if CPYTHON:
        def test_no_public_lookups(self):
            for which in shared_namespace_headers:
                for target in ("",) + specific_targets:
                    header = getheader(which, use_hash=None, target=target, no_tco=False, strict=False, no_wrap=False)
                    try:
                        lookups = public_global_lookups(header, "<{which} header for target {target!r}>".format(which=which, target=target))
                    except SyntaxError:
                        # headers for newer targets than the running Python can't be parsed
                        continue
                    unexpected = sorted(lookup for lookup in lookups if lookup not in allowed_lookups)
                    assert not unexpected, (
                        "the {which!r} header for target {target!r} looks up these (name, function) pairs at call time, "
                        "which break if user code rebinds the name (use _coconut.<name> or a _coconut_ alias instead): {unexpected}"
                    ).format(which=which, target=target, unexpected=unexpected)

    # (the definition uses what's only in Python 3.7+, such as the order of a dictionary, to be compared with)
    if sys.version_info >= (3, 7) and os.path.exists(os.path.join(base_dir, os.path.pardir, "DOCS.md")):
        def test_expected(self):
            """Expected is a data type that's written by hand in the header, so it has to be changed along with what the compiler
            does for data types (and along with its definition in DOCS.md)."""
            with univ_open(os.path.join(base_dir, os.path.pardir, "DOCS.md"), "r") as docs_file:
                definition, = re.findall(r"(?m)^```coconut\n((?:(?!```).*\n)*data Expected\[(?:(?!```).*\n)*)```", docs_file.read())
            for target in ("sys", "universal"):
                problems = list(expected_problems(definition, target))
                assert not problems, "--target " + target + ":\n" + "\n".join(problems)

            # the same definition is in its docstring and its type stub
            from coconut.__coconut__ import Expected as builtin_expected
            assert definition in textwrap.dedent(builtin_expected.__doc__.split("Effectively equivalent to:\n")[1])
            with univ_open(os.path.join(base_stub_dir, "__coconut__", "__init__.pyi"), "r") as stub_file:
                assert textwrap.indent(definition, " " * 8) in stub_file.read()

    def test_deterministic(self):
        # Coconut's output has to be the same every time for the same version and options, since packages compiled
        #  by the same version with the same --target and --strict share one __coconut__.py, and since a file isn't
        #  recompiled when its __coconut_hash__ hasn't changed; that includes not depending on the order of sets and
        #  dicts of strings, which changes between processes with hash randomization (set by PYTHONHASHSEED)
        hashes = set()
        for seed in ("0", "1", "2"):
            # (os.environ.copy() rather than dict(os.environ), since on Python 2, Coconut's dict's keys() isn't the list that
            #  subprocess needs)
            env = os.environ.copy()
            env[py_str("PYTHONHASHSEED")] = py_str(seed)
            output = subprocess.check_output([sys.executable, "-c", determinism_script], env=env)
            hashes.add(output.decode("utf-8").strip().splitlines()[-1])
        assert len(hashes) == 1, hashes

    # (the source has to run on Python 2, so nothing newer than that needs handling)
    @unittest.skipIf(sys.version_info < (3, 8), "the ast is different before Python 3.8")
    def test_comprehension_variables(self):
        """Check that nothing in Coconut's own source, or in the header, reads a name after a list comprehension has bound it,
        since that gets something else on Python 2."""
        sources = {}
        for path, _, filenames in os.walk(base_dir):
            if "tests" not in os.path.relpath(path, base_dir).split(os.sep):
                for filename in filenames:
                    if filename.endswith(".py"):
                        with open(os.path.join(path, filename), "rb") as source_file:
                            sources[os.path.relpath(os.path.join(path, filename), base_dir)] = source_file.read()
        assert len(sources) > 20, sources.keys()
        for target in ("", "2", "27"):
            sources["__coconut__.py for " + repr(target)] = getheader("__coconut__", use_hash=None, target=target, no_tco=False, strict=False, no_wrap=False)
        for source_name, source in sources.items():
            finder = LeakedNameFinder()
            finder.visit(ast.parse(source))
            assert not finder.found, "the variable of a list comprehension is also something else in " + source_name + ": " + ", ".join(
                "line {line}: '{name}', which line {read_line} reads".format(line=line, name=name, read_line=read_line)
                for line, name, read_line in sorted(finder.found)
            )

        for code, leaks in (
            ("def f(x, xs):\n    ys = [x for x in xs]\n    return x", True),
            ("def f(x, xs):\n    ys = list(x for x in xs)\n    return x", False),
            ("def f(x, xs):\n    x = [x for x in xs]\n    return x", False),
            ("def f(x, xs):\n    ys = [x for x in xs]\n    return lambda y: x", True),
            ("def f(x, xs):\n    ys = [x for x in xs]\n    return lambda x: x", False),
            ("def f(x, xs):\n    ys = [x for x in xs]\n    for x in ys: g(x)", False),
            ("def f(x, xs):\n    for y in xs:\n        g(x)\n        ys = [x for x in y]", True),
            ("def f(xs):\n    return [y for x in xs for y in x if y]", False),
        ):
            finder = LeakedNameFinder()
            finder.visit(ast.parse(code))
            assert bool(finder.found) is leaks, code

    def test_sys_imports_in_stubs(self):
        # (names only imported as themselves are re-exported by stubs, which is what Pyright checks)
        reexport_stub = read_stub("coconut", "__coconut__.pyi")
        reexported = set(re.findall(r"^\s+(\w+) as \1,?\s*$", reexport_stub, re.M))
        declaring_stub = read_stub("__coconut__", "__init__.pyi")
        declared = set(re.findall(r"^\s*(?:(?:async\s+)?def|class)\s+(\w+)", declaring_stub, re.M))
        declared.update(re.findall(r"^\s*(\w+)\s*[:=]", declaring_stub, re.M))
        declared.update(re.findall(r"^\s*(?:from\s+\S+\s+)?import\s+\S+\s+as\s+(\w+)", declaring_stub, re.M))
        for target in ("",) + specific_targets:
            for no_tco in (False, True):
                header = getheader("sys", use_hash=None, target=target, no_tco=no_tco, strict=False, no_wrap=False)
                imported = names_imported_from_coconut(header)
                assert "_coconut" in imported, imported
                not_reexported = sorted(imported - reexported)
                assert not not_reexported, (
                    "the 'sys' header for target {target!r} (no_tco={no_tco}) imports these names that coconut/__coconut__.pyi doesn't re-export: {names}"
                ).format(target=target, no_tco=no_tco, names=not_reexported)
                not_declared = sorted(imported - declared)
                assert not not_declared, (
                    "the 'sys' header for target {target!r} (no_tco={no_tco}) imports these names that __coconut__/__init__.pyi doesn't declare: {names}"
                ).format(target=target, no_tco=no_tco, names=not_declared)

    # (the stub's syntax is too new for older Pythons)
    @unittest.skipIf(sys.version_info < (3, 8), "can't parse the stub before Python 3.8")
    def test_type_checked_builtins(self):
        """Check that the header of a file that redefines some of the built-ins imports all of the others for type checkers."""
        in_stub = public_stub_names(ast.parse(read_stub("__coconut__", "__init__.pyi")).body)
        assert in_stub == set(type_checked_builtins), in_stub ^ set(type_checked_builtins)
        assert len(type_checked_builtins) == len(in_stub), type_checked_builtins

        def shown_builtins(which, mypy=True, **kwargs):
            """Get the built-ins that type checkers see the given kind of header as importing."""
            header = getheader(which, use_hash=None, target="", no_tco=False, strict=False, no_wrap=False, **kwargs)
            return [
                alias.name for statement in shown_to_type_checkers(ast.parse(header).body, mypy)
                if isinstance(statement, ast.ImportFrom) and statement.module.endswith("__coconut__")
                for alias in statement.names if not alias.name.startswith("_")
            ]
        for which in ("package:0", "sys", "file"):
            assert shown_builtins(which) == ["*"], which
            assert set(shown_builtins(which, redefined_builtins=["count", "map"])) == in_stub - {"count", "map"}, which
            for mypy, shown in ((True, in_stub - {"count"}), (False, {"MYPY", "*"})):
                assert set(shown_builtins(which, mypy, redefined_builtins=["count"], redeclared_builtins=["map"])) == shown, (which, mypy)

    def test_type_checkers_only_see_imports(self):
        """Check that type checkers don't have to check anything but imports in the headers of compiled files, which they'd do
        again for every file (__coconut__.py, which has a type: ignore for the whole file, is only checked once if at all)."""
        for which in ("package:0", "package:1", "sys", "file"):
            for target in ("",) + specific_targets:
                header = getheader(which, use_hash=None, target=target, no_tco=False, strict=False, no_wrap=False)
                try:
                    statements = ast.parse(header).body
                except SyntaxError:
                    # headers for newer targets than the running Python can't be parsed
                    continue
                shown = list(shown_to_type_checkers(statements))
                assert any(isinstance(statement, ast.ImportFrom) and statement.module.endswith("__coconut__") for statement in shown), (which, target)
                others = [
                    ast.dump(statement) for statement in shown
                    if not isinstance(statement, (ast.Import, ast.ImportFrom))
                    and not (isinstance(statement, ast.Assign) and [getattr(name, "id", None) for name in statement.targets] == ["TYPE_CHECKING"])
                ]
                assert not others, (which, target, others)

    def test_old_tail_calls(self):
        namespace = {py_str("__name__"): py_str("old_tail_calls")}
        exec(getheader("code", use_hash=None, target="", no_tco=False, strict=False, no_wrap=False), namespace)
        exec(old_tail_calls_sample, namespace)
        assert namespace["down"](10000) == "done"
        downer = namespace["Downer"]()
        assert downer.down(10000) is downer
        assert namespace["to_built_in"]("1") == 1
        self.assertRaises(ValueError, namespace["to_built_in"], "a")

    def test_gone_modules(self):
        # (in its own process, since what it does to the classes that all headers share would break the other tests)
        subprocess.check_output([sys.executable, "-c", gone_modules_script])

    def test_generic_mock(self):
        # what the header uses as typing.Generic on Python 3.4 and earlier when typing_extensions isn't installed
        header = getheader("file", use_hash=None, target="27", no_tco=False, strict=False, no_wrap=False)
        mock_code = re.search(r'^([ \t]*)if not _coconut\.hasattr\(typing, "Generic"\):\n(?:\1[ \t]+.*\n)+', header, re.M)
        assert mock_code, "the header for target '27' has no mock of typing.Generic"
        indent = mock_code.group(1)
        # (on Python 2, coconut.root's str and dict are Coconut's versions, not the native ones the header means)
        typing = types.ModuleType(py_str("typing"))
        _coconut = types.ModuleType(py_str("_coconut"))
        _coconut.abc, _coconut.object, _coconut.hasattr = abc, object, hasattr
        exec("".join(line[len(indent):] for line in mock_code.group().splitlines(True)), {
            "typing": typing,
            "_coconut": _coconut,
            "_coconut_type": type,
            "_coconut_py_str": py_str,
            "_coconut_py_dict": py_dict,
        })
        assert typing.Generic["T", "U"] is not object

        # generic classes and data types get typing.Generic[...] as a base class before object (and a namedtuple)
        class GenericClass(typing.Generic["T", "U"], object):
            pass

        class GenericData(collections.namedtuple("GenericData", "x y"), typing.Generic["T"], object):
            __slots__ = ()

        class GenericSubclass(GenericClass, typing.Generic["V"], object):
            pass
        assert GenericData(1, 2).y == 2
        assert issubclass(GenericSubclass, GenericClass)

        # generic classes can be subscripted, as the variants of a generic union do with their base class
        class Variant(collections.namedtuple("Variant", "x"), GenericClass["T", "U"], object):
            __slots__ = ()
        assert isinstance(Variant(1), GenericClass)
        assert isinstance(GenericClass[int, str](), GenericClass)

        # and can also be abstract base classes
        class GenericSequence(abc.Sequence, typing.Generic["T"], object):
            def __getitem__(self, index):
                return (1, 2)[index]

            def __len__(self):
                return 2
        assert list(GenericSequence()) == [1, 2]
        assert list(GenericSequence["T"]()) == [1, 2]

    # (PyPy's operator.methodcaller is already written in Python, which is what the replacement checks for)
    if CPYTHON and not PY2:
        def test_wasm_methodcaller(self):
            import functools
            import operator
            import pickle

            class _coconut(object):
                len, TypeError, isinstance, str, getattr, repr = len, TypeError, isinstance, str, getattr, repr

            def run_extras(platform, version_info):
                class fake_sys(object):
                    pass
                fake_sys.platform, fake_sys.version_info = platform, version_info
                exec(_wasm_methodcaller_extras, {
                    "_coconut_sys": fake_sys,
                    "_coconut_getattr": getattr,
                    "_coconut_functools": functools,
                    "_coconut": _coconut,
                })

            builtin_methodcaller = operator.methodcaller
            # only the WebAssembly Pythons whose built-in methodcaller crashes get the replacement
            for platform, version_info in (
                ("linux", (3, 13, 2)),
                ("emscripten", (3, 12, 7)),
                ("emscripten", (3, 14, 8)),
                ("wasi", (3, 15, 0)),
            ):
                run_extras(platform, version_info)
                assert operator.methodcaller is builtin_methodcaller, (platform, version_info)
            try:
                for platform, version_info in (
                    ("emscripten", (3, 13, 2)),
                    ("emscripten", (3, 14, 2)),
                    ("wasi", (3, 14, 7)),
                ):
                    operator.methodcaller = builtin_methodcaller
                    run_extras(platform, version_info)
                    methodcaller = operator.methodcaller
                    assert methodcaller is not builtin_methodcaller, (platform, version_info)
                    # another header (each standalone file has its own) keeps the first one's replacement
                    run_extras(platform, version_info)
                    assert operator.methodcaller is methodcaller, (platform, version_info)

                    assert (methodcaller.__module__, methodcaller.__name__) == ("operator", "methodcaller")
                    assert methodcaller.__doc__ == builtin_methodcaller.__doc__
                    for args, kwargs, obj, result in (
                        (("upper",), {}, "a", "A"),
                        (("split", ","), {}, "a,b", ["a", "b"]),
                        (("format", 1), {"x": 2}, "{} {x}", "1 2"),
                    ):
                        caller = methodcaller(*args, **kwargs)
                        assert caller(obj) == result == builtin_methodcaller(*args, **kwargs)(obj)
                        assert repr(caller) == repr(builtin_methodcaller(*args, **kwargs))
                        for protocol in range(pickle.HIGHEST_PROTOCOL + 1):
                            unpickled = pickle.loads(pickle.dumps(caller, protocol))
                            assert type(unpickled) is methodcaller and unpickled(obj) == result
                    for bad_args in ((), (1,)):
                        with self.assertRaises(TypeError):
                            methodcaller(*bad_args)
            finally:
                operator.methodcaller = builtin_methodcaller

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


if __name__ == "__main__":
    unittest.main()

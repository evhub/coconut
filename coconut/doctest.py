#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Doctests written in Coconut.

Usage (from Python or Coconut):
    from coconut.doctest import testmod
    testmod()

Usage (from the command line):
    python -m coconut.doctest [-v] <file.coco/file.py/file.txt> ...
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import sys
import ast
import doctest as _doctest
import tokenize
import inspect
import importlib
import linecache
from functools import partial
from contextlib import contextmanager
from copy import copy
from io import StringIO

from coconut.constants import custom_op_var, code_exts
from coconut.exceptions import CoconutException
from coconut.util import exiting_on_closed_output
from coconut.tracebacks import (
    get_coconut_source_line,
    get_compiled_file_source,
)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

_coconut_globals = None


def coconut_globals():
    """Get the global names that compiled Coconut code needs (the contents of Coconut's header)."""
    global _coconut_globals
    if _coconut_globals is None:
        from coconut.compiler import Compiler
        header_globals = {}
        exec(Compiler(target="sys").getheader("sys"), header_globals)
        header_globals.pop("__builtins__", None)
        _coconut_globals = header_globals
    return _coconut_globals.copy()


def with_coconut_globals(globs):
    """Add the names that compiled Coconut code needs to the given globals (without overriding any of them)."""
    new_globs = coconut_globals()
    new_globs.update(globs)
    return new_globs


def custom_operators(globs):
    """Get the custom operators that the given globals define functions for."""
    # (see Compiler.declare_operator for their names)
    return [
        "".join(chr(int(code_point, 16)) for code_point in name[len(custom_op_var):].split("_U")[1:])
        for name in sorted(globs)
        if re.match(custom_op_var + r"(?:_U[0-9a-f]+)+\Z", name)
    ]


def indent_code(code, indent="    "):
    """Indent every line of the given Python code that doesn't start inside of a multi-line string."""
    lines = code.splitlines(True)
    inside_string = set()
    try:
        for tok in tokenize.generate_tokens(StringIO(code).readline):
            if tok[0] == tokenize.STRING:
                (start_row, _), (end_row, _) = tok[2], tok[3]
                inside_string.update(range(start_row + 1, end_row + 1))
    except (tokenize.TokenError, SyntaxError):
        pass
    return "".join(
        line if i in inside_string or not line.strip() else indent + line
        for i, line in enumerate(lines, 1)
    )


def as_single_statement(code):
    """Make the given Python code a single statement, as doctest requires, without changing what it prints."""
    # (some Coconut statements, like operator declarations, compile to nothing)
    if not code.strip():
        return "pass\n"
    # (compile(..., "single") can't be used to check this, since on Python 2 it ignores everything after the first statement)
    try:
        num_stmts = len(ast.parse(code).body)
    except SyntaxError:
        return code
    if num_stmts <= 1:
        return code
    # (expression statements inside of the if print their values too, just as they would at the top level)
    return "if True:\n" + indent_code(code)


# -----------------------------------------------------------------------------------------------------------------------
# DOCTEST:
# -----------------------------------------------------------------------------------------------------------------------


class DocTestParser(_doctest.DocTestParser, object):
    """A doctest.DocTestParser for examples written in Coconut.

    Each example is compiled as Coconut (with the given Coconut compiler options) before it's run.
    The examples in each docstring are compiled in order with shared state, so that e.g. a custom
    operator declared in one example can be used in the later ones, as can those of the module that it's in."""

    def __init__(self, **compiler_kwargs):
        compiler_kwargs.setdefault("target", "sys")
        compiler_kwargs.setdefault("line_numbers", False)
        self.compiler_kwargs = compiler_kwargs
        self.operators = []

    def compile_example(self, compiler, source, name, lineno):
        """Compile the source of a doctest example from Coconut to Python."""
        try:
            code = compiler.parse_block(source, keep_state=True)
        except CoconutException as err:
            # make the example raise the error instead of breaking the whole test
            return "raise SyntaxError({msg!r})\n".format(
                msg="in Coconut example at line {ln} of {name}:\n{err}".format(
                    ln=lineno + 1,
                    name=name,
                    err=err,
                ),
            )
        return as_single_statement(code)

    def parse(self, string, name="<string>"):
        from coconut.compiler import Compiler
        compiler = Compiler(**self.compiler_kwargs)
        for op in self.operators:
            compiler.parse_block("operator " + op, keep_state=True)
        pieces = super(DocTestParser, self).parse(string, name)
        for piece in pieces:
            if isinstance(piece, _doctest.Example):
                piece.coconut_source = piece.source
                piece.source = self.compile_example(compiler, piece.source, name, piece.lineno)
        return pieces

    def get_doctest(self, string, globs, *args, **kwargs):
        self.operators = custom_operators(globs)
        try:
            return super(DocTestParser, self).get_doctest(string, globs, *args, **kwargs)
        finally:
            self.operators = []


def get_header_object(path):
    """Get the object at the given dotted path in Coconut's header, or None if there isn't one."""
    from coconut import __coconut__ as header
    obj = header
    for attr in path.split("."):
        # (getattr would load the lazy imports in the header, whose packages might not be installed)
        obj = getattr(obj, "__dict__", {}).get(attr)
        if isinstance(obj, (staticmethod, classmethod)):
            obj = obj.__func__
        if obj is None:
            return None
    return obj


def get_module_path(module):
    """Get the path to the code of the given module, or None if there isn't one. (That isn't its __file__ if it's in __coconut_cache__,
    since that's then where it would be if it weren't.)"""
    spec = getattr(module, "__spec__", None)
    if spec is not None:
        return spec.origin
    path = getattr(module, "__file__", None)
    if path is not None:
        # (nothing else gives the path to what's being run as __main__)
        for obj in list(vars(module).values()):
            if inspect.isfunction(obj) and obj.__module__ == module.__name__:
                func_path = obj.__code__.co_filename
                if os.path.basename(func_path) == os.path.basename(path):
                    return func_path
    return path


def locate_in_source(test, compiled_path, module):
    """Have the given test from the given module say where it is in the Coconut source, rather than in what that was compiled to."""
    if compiled_path is None or test.lineno is None:
        return
    source = get_coconut_source_line(compiled_path, test.lineno + 1)
    if source is not None:
        source_path, source_ind = source[0], source[1] - 1
    elif test.docstring == getattr(module, "__doc__", None):
        # (the docstring of a module goes before the header, where there aren't any line numbers)
        source_path, source_ind = get_compiled_file_source(compiled_path), 0
    else:
        return
    if source_path:
        test.filename, test.lineno = source_path, source_ind
        # (the docstring of a case def has the line number of the case def)
        for i, line in enumerate(linecache.getlines(source_path)[source_ind:]):
            if re.match(r"(.*:)?\s*\w*[\"']", line):
                test.lineno += i
                break


class DocTestFinder(_doctest.DocTestFinder, object):
    """A doctest.DocTestFinder that compiles each example as Coconut.

    Skips the doctests of Coconut's built-ins, which a module compiled with
    its own copy of Coconut's header (e.g. with --standalone) defines itself."""

    def __init__(self, verbose=False, parser=None, recurse=True, exclude_empty=True):
        super(DocTestFinder, self).__init__(
            verbose=verbose,
            parser=DocTestParser() if parser is None else parser,
            recurse=recurse,
            exclude_empty=exclude_empty,
        )

    def is_header_test(self, test, name):
        """Determine whether the given test is just the doctest of one of Coconut's built-ins."""
        if not test.name.startswith(name + "."):
            return False
        path = test.name[len(name) + 1:]
        if path.split(".", 1)[0] not in coconut_globals():
            return False
        header_obj = get_header_object(path)
        return header_obj is not None and getattr(header_obj, "__doc__", None) == test.docstring

    def _find_lineno(self, obj, source_lines):
        try:
            return super(DocTestFinder, self)._find_lineno(obj, self.module_lines or source_lines)
        except AttributeError:
            # (a bug in older versions of Python for functions that wrap ones that aren't written in Python, like the built-in reduce)
            return None

    def find(self, obj, name=None, module=None, *args, **kwargs):
        if module is None:
            module = inspect.getmodule(obj)
        module_path = get_module_path(module)
        self.module_lines = [] if module_path is None else linecache.getlines(module_path)
        tests = super(DocTestFinder, self).find(obj, name, module, *args, **kwargs)
        for test in tests:
            if test.examples:
                locate_in_source(test, module_path, module)
        if name is None:
            name = getattr(obj, "__name__", None)
        if name is None:
            return tests
        return [test for test in tests if not self.is_header_test(test, name)]


def with_coconut_source(example):
    """Get the given example with its Coconut source, rather than what it was compiled to."""
    if hasattr(example, "coconut_source"):
        example = copy(example)
        example.source = example.coconut_source
    return example


class CoconutSourceReporter(object):
    """Makes the doctest.DocTestRunner that this is put in front of show the Coconut source of each example."""

    def report_start(self, out, test, example):
        super(CoconutSourceReporter, self).report_start(out, test, with_coconut_source(example))

    def report_failure(self, out, test, example, got):
        super(CoconutSourceReporter, self).report_failure(out, test, with_coconut_source(example), got)

    def report_unexpected_exception(self, out, test, example, exc_info):
        super(CoconutSourceReporter, self).report_unexpected_exception(out, test, with_coconut_source(example), exc_info)


# (patching_doctest puts the one below in its place)
py_DocTestRunner = _doctest.DocTestRunner


class DocTestRunner(CoconutSourceReporter, py_DocTestRunner):
    """A doctest.DocTestRunner that shows the Coconut source of each example."""

    def __init__(self, *args, **kwargs):
        # (not super, since Python 2's is an old-style class, which comes after object in the MRO)
        py_DocTestRunner.__init__(self, *args, **kwargs)


@contextmanager
def patching_doctest(**replacements):
    """Have the functions of Python's doctest module use the given replacements for what's in it, or, if there aren't any, find and run
    doctests written in Coconut."""
    replacements = replacements or {"DocTestFinder": DocTestFinder, "DocTestRunner": DocTestRunner}
    originals = dict((name, getattr(_doctest, name)) for name in replacements)
    vars(_doctest).update(replacements)
    try:
        yield
    finally:
        vars(_doctest).update(originals)


def show_coconut_source_in(suite):
    """Make the tests in the given unittest suite of doctests show the Coconut source of each example."""
    runners = {"DocTestRunner": DocTestRunner}
    # (what unittest uses on Python 3.15+)
    if hasattr(_doctest, "_DocTestCaseRunner"):
        runners["_DocTestCaseRunner"] = type("_DocTestCaseRunner", (CoconutSourceReporter, _doctest._DocTestCaseRunner), {})

    def run_test(original_run_test):
        """Run one of the tests."""
        with patching_doctest(**runners):
            original_run_test()
    for test in suite:
        test.runTest = partial(run_test, test.runTest)
    return suite


def calling_module():
    """Get the module that called the function that calls this, which is what doctest's functions use if they aren't given a module."""
    return sys.modules[sys._getframe(2).f_globals["__name__"]]


def testmod(m=None, name=None, globs=None, verbose=None, report=True, optionflags=0, extraglobs=None, raise_on_error=False, exclude_empty=False, parser=None):
    """Same as doctest.testmod, but for doctests written in Coconut."""
    if m is None:
        m = sys.modules.get("__main__")
    if not inspect.ismodule(m):
        raise TypeError("testmod: module required; " + repr(m))
    if name is None:
        name = m.__name__
    finder = DocTestFinder(parser=parser, exclude_empty=exclude_empty)
    if raise_on_error:
        runner = _doctest.DebugRunner(verbose=verbose, optionflags=optionflags)
    else:
        runner = DocTestRunner(verbose=verbose, optionflags=optionflags)
    globs = with_coconut_globals(m.__dict__ if globs is None else globs)
    for test in finder.find(m, name, globs=globs, extraglobs=extraglobs):
        runner.run(test)
    if report:
        runner.summarize()
    return _doctest.TestResults(runner.failures, runner.tries)


def testfile(filename, module_relative=True, name=None, package=None, globs=None, parser=None, **kwargs):
    """Same as doctest.testfile, but for doctests written in Coconut."""
    if module_relative and package is None:
        package = calling_module()
    with patching_doctest():
        return _doctest.testfile(
            filename,
            module_relative=module_relative,
            name=name,
            package=package,
            globs=with_coconut_globals({} if globs is None else globs),
            parser=DocTestParser() if parser is None else parser,
            **kwargs
        )


def DocTestSuite(module=None, globs=None, extraglobs=None, test_finder=None, **options):
    """Same as doctest.DocTestSuite (for use with unittest), but for doctests written in Coconut."""
    if module is None:
        module = calling_module()
    if globs is None:
        if not inspect.ismodule(module):
            module = importlib.import_module(module)
        globs = with_coconut_globals(module.__dict__)
    return show_coconut_source_in(_doctest.DocTestSuite(
        module,
        globs=globs,
        extraglobs=extraglobs,
        test_finder=DocTestFinder() if test_finder is None else test_finder,
        **options
    ))


def DocFileSuite(*paths, **kwargs):
    """Same as doctest.DocFileSuite (for use with unittest), but for doctests written in Coconut."""
    if kwargs.get("module_relative", True) and kwargs.get("package") is None:
        kwargs["package"] = calling_module()
    kwargs["globs"] = with_coconut_globals(kwargs.get("globs") or {})
    kwargs.setdefault("parser", DocTestParser())
    return show_coconut_source_in(_doctest.DocFileSuite(*paths, **kwargs))


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def import_file(filename):
    """Import the given .coco or .py file as a module (compiling it, if it's a .coco file), as part of the package that it's in, if
    any, since its relative imports need that."""
    import coconut.api  # NOQA (turns on automatic compilation of .coco files)
    dirname, basename = os.path.split(os.path.abspath(filename))
    module_name = os.path.splitext(basename)[0]
    root_dir = dirname
    while any(os.path.isfile(os.path.join(root_dir, "__init__" + ext)) for ext in code_exts + (".py",)):
        root_dir, package_name = os.path.split(root_dir)
        module_name = package_name if module_name == "__init__" else package_name + "." + module_name
    sys.path.insert(0, root_dir)
    # (modules in a package can still import the ones next to them as if it weren't one, if nothing else has their names)
    add_dirname = dirname not in sys.path
    if add_dirname:
        sys.path.append(dirname)
    try:
        return importlib.import_module(module_name)
    finally:
        sys.path.remove(root_dir)
        if add_dirname:
            sys.path.remove(dirname)


def main(args=None):
    """Run the Coconut doctests in the given files (like python -m doctest)."""
    if args is None:
        args = sys.argv[1:]
    verbose = False
    filenames = []
    for arg in args:
        if arg in ("-v", "--verbose"):
            verbose = True
        else:
            filenames.append(arg)
    if not filenames:
        print("usage: python -m coconut.doctest [-v] <file.coco/file.py/file.txt> ...", file=sys.stderr)
        return 2
    failed = False
    for filename in filenames:
        if filename.endswith((".coco", ".py")):
            failures, _ = testmod(import_file(filename), verbose=verbose)
        else:
            failures, _ = testfile(filename, module_relative=False, verbose=verbose)
        if failures:
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    with exiting_on_closed_output():
        sys.exit(main())

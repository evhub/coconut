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
from io import StringIO

from coconut.constants import custom_op_var
from coconut.exceptions import CoconutException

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
        obj = getattr(obj, attr, None)
        if obj is None:
            return None
    return obj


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

    def find(self, obj, name=None, *args, **kwargs):
        tests = super(DocTestFinder, self).find(obj, name, *args, **kwargs)
        if name is None:
            name = getattr(obj, "__name__", None)
        if name is None:
            return tests
        return [test for test in tests if not self.is_header_test(test, name)]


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
        runner = _doctest.DocTestRunner(verbose=verbose, optionflags=optionflags)
    globs = with_coconut_globals(m.__dict__ if globs is None else globs)
    for test in finder.find(m, name, globs=globs, extraglobs=extraglobs):
        runner.run(test)
    if report:
        runner.summarize()
    return _doctest.TestResults(runner.failures, runner.tries)


def testfile(filename, module_relative=True, name=None, package=None, globs=None, parser=None, **kwargs):
    """Same as doctest.testfile, but for doctests written in Coconut."""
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
    """Same as doctest.DocTestSuite (for use with unittest and pytest), but for doctests written in Coconut."""
    if module is not None and globs is None:
        if not inspect.ismodule(module):
            module = importlib.import_module(module)
        globs = with_coconut_globals(module.__dict__)
    return _doctest.DocTestSuite(
        module,
        globs=globs,
        extraglobs=extraglobs,
        test_finder=DocTestFinder() if test_finder is None else test_finder,
        **options
    )


def DocFileSuite(*paths, **kwargs):
    """Same as doctest.DocFileSuite (for use with unittest and pytest), but for doctests written in Coconut."""
    kwargs["globs"] = with_coconut_globals(kwargs.get("globs") or {})
    kwargs.setdefault("parser", DocTestParser())
    return _doctest.DocFileSuite(*paths, **kwargs)


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def import_file(filename):
    """Import the given .coco or .py file as a module (compiling it, if it's a .coco file)."""
    import coconut.api  # NOQA (turns on automatic compilation of .coco files)
    dirname, basename = os.path.split(os.path.abspath(filename))
    sys.path.insert(0, dirname)
    try:
        return importlib.import_module(os.path.splitext(basename)[0])
    finally:
        sys.path.pop(0)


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
    sys.exit(main())

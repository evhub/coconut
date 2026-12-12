#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Test that Coconut's header doesn't look up names that user code could rebind
    and that the names it imports are in its type stubs.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import unittest

from coconut.constants import (
    CPYTHON,
    specific_targets,
    base_stub_dir,
)
from coconut.compiler.header import getheader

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


def read_stub(*path):
    """Read the stub file at the given path under Coconut's base stub directory."""
    with open(os.path.join(base_stub_dir, *path)) as stub_file:
        return stub_file.read()


def names_imported_from_coconut(header):
    """Get the names that header explicitly imports from coconut.__coconut__."""
    names = set()
    for imports in re.findall(r"^\s*from coconut\.__coconut__ import ([^*(\n]+)$", header, re.M):
        names.update(name.strip() for name in imports.split(","))
    return names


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


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------

if __name__ == "__main__":
    unittest.main()

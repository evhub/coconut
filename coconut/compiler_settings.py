#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: The settings the Coconut compiler is set up with, which (unlike the compiler) are quick to import,
so that, for example, whether a file is already compiled can be checked without importing the compiler.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import datetime as dt

from coconut.exceptions import CoconutException
from coconut.terminal import logger
from coconut.util import (
    pickleable_obj,
    checksum,
    assert_remove_prefix,
    get_target_info,
)
from coconut.constants import (
    specific_targets,
    pseudo_targets,
    targets,
    supported_py2_vers,
    supported_py3_vers,
    py_vers_with_eols,
    hash_sep,
    hash_prefix,
    default_encoding,
)

# -----------------------------------------------------------------------------------------------------------------------
# TARGETS:
# -----------------------------------------------------------------------------------------------------------------------

on_new_python = False

raw_sys_target = str(sys.version_info[0]) + str(sys.version_info[1])
if raw_sys_target in pseudo_targets:
    sys_target = pseudo_targets[raw_sys_target]
elif raw_sys_target in specific_targets:
    sys_target = raw_sys_target
elif sys.version_info > supported_py3_vers[-1]:
    sys_target = "".join(str(i) for i in supported_py3_vers[-1])
    on_new_python = True
elif sys.version_info < supported_py2_vers[0]:
    sys_target = "".join(str(i) for i in supported_py2_vers[0])
elif sys.version_info < (3,):
    sys_target = "".join(str(i) for i in supported_py2_vers[-1])
else:
    sys_target = "".join(str(i) for i in supported_py3_vers[0])


def get_psf_target():
    """Get the oldest PSF-supported Python version target."""
    now = dt.datetime.now()
    for ver, eol in py_vers_with_eols:
        if now < eol:
            break
    return pseudo_targets.get(ver, ver)


# -----------------------------------------------------------------------------------------------------------------------
# SETTINGS:
# -----------------------------------------------------------------------------------------------------------------------

def gethash(compiled):
    """Retrieve a hash from a header."""
    lines = compiled.splitlines()
    if len(lines) < 3 or not lines[2].startswith(hash_prefix):
        return None
    else:
        return assert_remove_prefix(lines[2], hash_prefix)


class CompilerSettings(pickleable_obj):
    """The parameters a Coconut compiler is set up with (coconut.compiler.Compiler is a subclass)."""

    def __init__(self, *args, **kwargs):
        """Create settings with the given parsing parameters."""
        self.setup(*args, **kwargs)

    # changes here should be reflected in __reduce__, get_cli_args, and in the stub for coconut.api.setup
    def setup(self, target=None, strict=False, minify=False, line_numbers=True, keep_lines=False, no_tco=False, no_wrap=False, pure=False, use_mypy_types=False, infer_variance=None, how_to_turn_off=None):
        """Initializes parsing parameters.

        use_mypy_types (--use-mypy-types, implied by --mypy) compiles types in a form that MyPy can check
        (e.g. the TypeVars that type parameters compile to below Python 3.12 don't infer their variance,
        since MyPy doesn't support infer_variance). infer_variance=False is its deprecated spelling.

        how_to_turn_off is only for Coconut's own use, and only for error messages: for each of "strict" and "pure"
        that was turned on by something other than its flag, what to do to turn it off."""
        if target is None:
            target = ""
        else:
            target = str(target)
        if len(target) > 1 and target[1] == ".":
            target = target[:1] + target[2:]
        if "." in target:
            raise CoconutException("target Python version must be major.minor, not major.minor.micro")
        if target == "sys":
            target = sys_target
        elif target == "psf":
            target = get_psf_target()
        if target in pseudo_targets:
            target = pseudo_targets[target]
        if target not in targets:
            raise CoconutException(
                "unsupported target Python version " + repr(target),
                extra="supported targets are: " + ", ".join(repr(t) for t in specific_targets + tuple(pseudo_targets)) + ", 'sys', 'psf'",
            )
        logger.log_vars("Compiler args:", locals())
        self.target = target
        self.strict = strict
        self.minify = minify
        self.line_numbers = line_numbers
        self.keep_lines = keep_lines
        self.no_tco = no_tco
        # (on 3.14+, Python's own annotations are lazy, so everything else that has types, like the fields of data types, is too)
        self.no_wrap = no_wrap and get_target_info(target) < (3, 14)
        self.pure = pure
        if infer_variance is not None:
            logger.warn("coconut.api.setup(infer_variance=...) is deprecated; use use_mypy_types=... instead")
            use_mypy_types = use_mypy_types or not infer_variance
        self.use_mypy_types = use_mypy_types
        self.how_to_turn_off = how_to_turn_off or {}

    def turn_off(self, setting):
        """What to do to turn off the given setting ("strict" or "pure"), for error messages."""
        return self.how_to_turn_off.get(setting, "remove --" + setting)

    def __reduce__(self):
        """Get pickling information."""
        return (self.__class__, (self.target, self.strict, self.minify, self.line_numbers, self.keep_lines, self.no_tco, self.no_wrap, self.pure, self.use_mypy_types, None, self.how_to_turn_off))

    def get_cli_args(self):
        """Get the Coconut CLI args that can be used to set up an equivalent compiler."""
        args = ["--target=" + self.target]
        if self.strict:
            args.append("--strict")
        if self.minify:
            args.append("--minify")
        if not self.line_numbers:
            args.append("--no-line-numbers")
        if self.keep_lines:
            args.append("--keep-lines")
        if self.no_tco:
            args.append("--no-tco")
        if self.no_wrap:
            args.append("--no-wrap-types")
        if self.pure:
            args.append("--pure")
        if self.use_mypy_types:
            args.append("--use-mypy-types")
        return args

    def genhash(self, code, package_level=-1):
        """Generate a hash from code."""
        # (leaving out infer_variance and how_to_turn_off, which don't change what anything compiles to)
        reduce_args = self.__reduce__()[1][:-2]
        logger.log(
            "Hash args:", {
                "VERSION": VERSION,
                "reduce_args": reduce_args,
                "package_level": package_level,
            },
        )
        return hex(
            checksum(
                hash_sep.join(
                    str(item) for item in (
                        reduce_args
                        + (VERSION, package_level, code)
                    )
                ).encode(default_encoding),
            ),
        )

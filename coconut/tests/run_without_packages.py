#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Runs the given script as if none of the external packages that compiled code can need were installed, which it can tell
from the environment variable below, to test that everything that doesn't need them works without them.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

import sys
import os
import runpy

# (this needs some of the packages itself, which it has by the time they're hidden)
import pytest  # NOQA

from coconut.constants import external_packages

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

hidden_modules_env_var = "COCONUT_TEST_HIDDEN_MODULES"
hidden_module_refs = []


def get_external_modules():
    """Get the modules of all the external_packages that the running Python can need."""
    return sorted(
        module for module, (_, _, _, unneeded_ver) in external_packages.items()
        if unneeded_ver is None or sys.version_info < unneeded_ver
    )


class HidingFinder(object):
    """An import hook that makes importing the given modules fail as if they weren't installed."""

    def __init__(self, hidden_modules):
        self.hidden_modules = hidden_modules

    def check(self, fullname):
        """Raise the error that Python does for a missing module if the given one is hidden."""
        if any((fullname + ".").startswith(module + ".") for module in self.hidden_modules):
            if sys.version_info < (3, 6):
                raise ImportError(str("No module named " + fullname))
            else:
                raise ModuleNotFoundError("No module named " + repr(fullname), name=fullname)  # NOQA

    def find_spec(self, fullname, path=None, target=None):
        """The import hook on Python 3.4+."""
        self.check(fullname)

    def find_module(self, fullname, path=None):
        """The import hook on Python 3.3 and earlier."""
        self.check(fullname)


def hide_packages():
    """Make all of get_external_modules() look like they aren't installed, even if they've already been imported."""
    hidden_modules = get_external_modules()
    finder = HidingFinder(hidden_modules)
    for name in list(sys.modules):
        try:
            finder.check(name)
        except ImportError:
            # (what the module defined can still be in use, and Python 2 clears a module's variables once nothing has the module)
            hidden_module_refs.append(sys.modules.pop(name))
    sys.meta_path.insert(0, finder)
    os.environ[str(hidden_modules_env_var)] = str(",".join(hidden_modules))


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------

if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    sys.path[0] = os.path.dirname(os.path.abspath(sys.argv[0]))
    hide_packages()
    runpy.run_path(sys.argv[0], run_name=str("__main__"))

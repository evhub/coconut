#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Authors: Claude
License: Apache 2.0
Description: Turns on automatic compilation in the process that coconut-run -m runs a module in.

Command.run_module puts the directory that this is in first in the PYTHONPATH of that process, since the first module called
sitecustomize that Python finds is imported when it starts, before it does anything else. Other than that, everything there is
the same as with python -m, so this then puts PYTHONPATH back to what it was, and imports the sitecustomize that Python would
have found without this one, if there is one.
"""

from __future__ import print_function, absolute_import, unicode_literals, division

import os
import sys

this_dir = os.path.dirname(__file__)
# (Python 2 sets all the variables of a module to None once nothing refers to it)
this_module = sys.modules.pop(__name__)

if this_dir in sys.path:
    sys.path.remove(this_dir)
sys.path_importer_cache.pop(this_dir, None)
_, _, python_path = os.environ["PYTHONPATH"].partition(os.pathsep)
if python_path:
    os.environ[str("PYTHONPATH")] = python_path
else:
    del os.environ["PYTHONPATH"]

# (this has to be the same Coconut that's running the module, even if that's in the current directory, which isn't on sys.path yet)
coconut_parent_dir = os.path.dirname(os.path.dirname(os.path.dirname(this_dir)))
sys.path.insert(0, coconut_parent_dir)
try:
    import coconut  # NOQA
finally:
    sys.path.remove(coconut_parent_dir)
import coconut.api  # NOQA

import sitecustomize  # NOQA

#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
Authors: Claude
License: Apache 2.0
Description: Turns on automatic compilation in a process that multiprocessing started without forking.

SpawnedMain in coconut.api has such processes run this, as a script with info (see get_spawned_main) as a global variable, to get what
to run as __main__ there (as main), since Python gets that before it runs or unpickles anything from the program.
"""

from __future__ import print_function, absolute_import, unicode_literals, division

import os
import sys

info = globals()["info"]

# (this is what Python is about to do anyway)
sys.path[:] = info["sys_path"]

# (this has to be the same Coconut that started this process, which doesn't have to be on sys.path)
if "coconut" not in sys.modules:
    coconut_parent_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, coconut_parent_dir)
    try:
        import coconut  # NOQA
    finally:
        sys.path.remove(coconut_parent_dir)

from coconut.api import set_auto_compilation_info  # NOQA
from coconut.command import util  # NOQA
set_auto_compilation_info(info["auto_compilation"])
# (for any processes that this one starts)
util.running_path = info["running_path"]

# (if this process was forked from one that already ran the program, which it can be with forkserver, Python only knows not to run it
#  again if this is the __file__ that it has)
main = info["main_file"] if getattr(sys.modules["__main__"], "__file__", None) == info["main_file"] else info["main"]

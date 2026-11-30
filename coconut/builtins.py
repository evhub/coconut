#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Coconut's built-ins, for use from Python (an alias of coconut.__coconut__).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

import sys as _coconut_sys

from coconut import __coconut__ as _coconut_builtins

# -----------------------------------------------------------------------------------------------------------------------
# ALIAS:
# -----------------------------------------------------------------------------------------------------------------------

# make coconut.builtins the very same module as coconut.__coconut__
#  (the import system looks the module up in sys.modules again after running this file)
_coconut_sys.modules[__name__] = _coconut_builtins

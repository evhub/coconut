#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Papermill support for the Coconut kernel.

Papermill needs to be told how to write the parameters it's passed as code in the language of a notebook. It has no way for
other packages to do that, but it does load every engine for running notebooks that a package has an entry point for whenever
it's imported, so Coconut's entry point for one (which is just Papermill's default engine) tells it that then.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

from papermill.engines import papermill_engines
from papermill.translators import (
    papermill_translators,
    PythonTranslator,
)

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------

papermill_translators.register("coconut", PythonTranslator)

engine = papermill_engines.get_engine()

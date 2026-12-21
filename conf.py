#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Sphinx configuration file for the Coconut Programming Language.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

import sys
import os.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from coconut.root import *  # NOQA

from coconut.constants import (
    version_tag,
    without_toc,
    with_toc,
    exclude_docs_dirs,
)
from coconut.util import univ_open, get_ai_docs

import pydata_sphinx_theme  # NOQA
import myst_parser  # NOQA

# -----------------------------------------------------------------------------------------------------------------------
# README:
# -----------------------------------------------------------------------------------------------------------------------

with univ_open("README.rst", "r") as readme_file:
    readme = readme_file.read()

with univ_open("index.rst", "w") as index_file:
    index_file.write(readme.replace(without_toc, with_toc))

# -----------------------------------------------------------------------------------------------------------------------
# DEFINITIONS:
# -----------------------------------------------------------------------------------------------------------------------

from coconut.constants import (  # NOQA
    project,
    copyright,
    author,
    highlight_language,
)

version = VERSION
release = version_tag

html_theme = "pydata_sphinx_theme"
html_theme_options = {
}

# (turns off programming ligatures in code, so that e.g. |> isn't drawn as a triangle)
html_static_path = ["docs_static"]
html_css_files = ["coconut.css"]

master_doc = "index"

source_suffix = [".rst", ".md"]

exclude_patterns = list(exclude_docs_dirs)

# serve the condensed guide for AI coding assistants and the interactive tutorial at the root of the docs
from interactive_tutorial import write_interactive_tutorial  # NOQA
docs_extra_dir = "docs_extra"
if not os.path.isdir(docs_extra_dir):
    os.makedirs(docs_extra_dir)
with univ_open(os.path.join(docs_extra_dir, "llms.txt"), "w") as ai_docs_out:
    ai_docs_out.write(get_ai_docs())
html_extra_path = [
    os.path.join(docs_extra_dir, "llms.txt"),
    write_interactive_tutorial("HELP.md", os.path.join(docs_extra_dir, "interactive.html"), VERSION, bool(DEVELOP)),
]

default_role = "code"

extensions = ["myst_parser"]

myst_enable_extensions = [
    "smartquotes",
]

myst_heading_anchors = 5

html_sidebars = {
    "**": [
        "localtoc.html",
    ],
}

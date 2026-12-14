#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: A PEP 517 build backend that compiles a project's Coconut code and then builds it with setuptools.

To use it, put this in your pyproject.toml:

    [build-system]
    requires = ["setuptools>=61", "coconut"]
    build-backend = "coconut.build_meta"

Then building the project (e.g. with pip install . or python -m build) first compiles, in place, each Coconut package
(a folder with an __init__.coco) and each Coconut file outside of one that's directly in the project's folder or in its
src folder, using the project's [tool.coconut] configuration (with the universal target if it doesn't set one), and then
builds the project with setuptools.build_meta, which finds the compiled packages and modules like any others.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os

from setuptools import build_meta as _setuptools_build_meta
from setuptools.build_meta import *  # NOQA

from coconut.constants import code_exts

# -----------------------------------------------------------------------------------------------------------------------
# COMPILING:
# -----------------------------------------------------------------------------------------------------------------------

# the folders (relative to the project's folder) that Coconut packages and modules are compiled from
coconut_source_dirs = (".", "src")


def coconut_sources(project_dir="."):
    """Get the Coconut packages and modules that building the project in project_dir compiles: each Coconut package
    (a folder with an __init__.coco) and each Coconut file outside of one in one of the coconut_source_dirs."""
    sources = []
    for source_dir in coconut_source_dirs:
        source_dir = os.path.join(project_dir, source_dir)
        if not os.path.isdir(source_dir):
            continue
        for name in sorted(os.listdir(source_dir)):
            path = os.path.join(source_dir, name)
            if os.path.isdir(path):
                if not name.startswith(".") and any(os.path.isfile(os.path.join(path, "__init__" + ext)) for ext in code_exts):
                    sources.append(path)
            elif os.path.splitext(name)[1] in code_exts:
                sources.append(path)
    return sources


def compile_coconut_sources(project_dir="."):
    """Compile the Coconut packages and modules in project_dir (see coconut_sources) in place."""
    sources = coconut_sources(project_dir)
    if sources:
        # (imported here so that building a project without any Coconut code doesn't have to load the compiler)
        from coconut.command import Command
        command = Command()
        # (without starting processes to compile in, which build frontends don't always expect)
        for source in sources:
            command.cmd([source], interact=False, default_jobs="0")
    return sources


# -----------------------------------------------------------------------------------------------------------------------
# HOOKS:
# -----------------------------------------------------------------------------------------------------------------------

# (setuptools finds a project's packages when building its metadata too, so they have to be compiled first for that)

def prepare_metadata_for_build_wheel(metadata_directory, config_settings=None):
    """Compile the project's Coconut code, then run setuptools' prepare_metadata_for_build_wheel."""
    compile_coconut_sources()
    return _setuptools_build_meta.prepare_metadata_for_build_wheel(metadata_directory, config_settings)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    """Compile the project's Coconut code, then run setuptools' build_wheel."""
    compile_coconut_sources()
    return _setuptools_build_meta.build_wheel(wheel_directory, config_settings, metadata_directory)


def build_sdist(sdist_directory, config_settings=None):
    """Compile the project's Coconut code, then run setuptools' build_sdist, so that the source distribution includes
    the compiled code (which then doesn't have to be compiled again when a wheel is built from it)."""
    compile_coconut_sources()
    return _setuptools_build_meta.build_sdist(sdist_directory, config_settings)


# (editable installs, from PEP 660, are only in newer versions of setuptools)
if hasattr(_setuptools_build_meta, "build_editable"):

    def prepare_metadata_for_build_editable(metadata_directory, config_settings=None):
        """Compile the project's Coconut code, then run setuptools' prepare_metadata_for_build_editable."""
        compile_coconut_sources()
        return _setuptools_build_meta.prepare_metadata_for_build_editable(metadata_directory, config_settings)

    def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
        """Compile the project's Coconut code, then run setuptools' build_editable."""
        compile_coconut_sources()
        return _setuptools_build_meta.build_editable(wheel_directory, config_settings, metadata_directory)

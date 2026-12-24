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

Then building the project (e.g. with pip install . or python -m build) first compiles, in place, the Coconut code in the
packages and modules that setuptools looks for (see coconut_sources), using the project's [tool.coconut] configuration
(with the universal target if it doesn't set one), and then builds the project with setuptools.build_meta, which finds
the compiled packages and modules like any others.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
from fnmatch import fnmatchcase

from setuptools import build_meta as _setuptools_build_meta
from setuptools.build_meta import *  # NOQA

from coconut.constants import code_exts, comp_ext, coconut_cache_dir
from coconut.terminal import logger
from coconut.util import get_target_info
from coconut.project_config import project_config_file
from coconut.tracebacks import get_compiled_file_source, read_header_lines
from coconut.command.util import showpath

# -----------------------------------------------------------------------------------------------------------------------
# FINDING SOURCES:
# -----------------------------------------------------------------------------------------------------------------------


def has_init(dirpath, exts):
    """Whether the given folder has an __init__ file with one of the given extensions."""
    return any(os.path.isfile(os.path.join(dirpath, "__init__" + ext)) for ext in exts)


def is_hidden(name):
    """Whether folders with the given name are never compiled when looking for Coconut code."""
    return name.startswith(".") or name == coconut_cache_dir


def coconut_files_in(dirpath):
    """Iterate over the Coconut files anywhere in the given folder, other than in hidden folders and virtual environments."""
    for subdir, dirnames, filenames in os.walk(dirpath):
        dirnames[:] = sorted(name for name in dirnames if not is_hidden(name) and not os.path.exists(os.path.join(subdir, name, "pyvenv.cfg")))
        for name in sorted(filenames):
            if os.path.splitext(name)[1] in code_exts:
                yield os.path.join(subdir, name)


def compiled_files_in(dirpath):
    """Iterate over the compiled Coconut files in the given folder, as pairs of the path to each and to its source."""
    for subdir, dirnames, filenames in os.walk(dirpath):
        dirnames[:] = sorted(name for name in dirnames if not is_hidden(name))
        for name in sorted(filenames):
            if os.path.splitext(name)[1] == comp_ext:
                path = os.path.join(subdir, name)
                source_path = get_compiled_file_source(path, read_header_lines(path))
                if source_path:
                    yield path, source_path


def get_excluded_names():
    """Get patterns for the names of the folders in the project's folder (such as tests) that setuptools' automatic discovery
    doesn't look for packages in."""
    try:
        from setuptools.discovery import FlatLayoutPackageFinder
    except ImportError:  # (older versions of setuptools don't have automatic discovery)
        return ()
    return FlatLayoutPackageFinder.DEFAULT_EXCLUDE


def load_project_file(project_dir):
    """Get what's in the project's pyproject.toml."""
    config_path = os.path.join(project_dir, project_config_file)
    try:
        from setuptools.config.pyprojecttoml import load_file
    except ImportError:  # (older versions of setuptools don't read it either)
        return {}
    return load_file(config_path) if os.path.isfile(config_path) else {}


def coconut_sources(project_dir="."):
    """Get the Coconut packages and modules that building the project in project_dir compiles, which are

    - in the project's folder, each Coconut file, each folder with an __init__.coco, and each folder with an __init__.py that
      has Coconut files in it and isn't one that setuptools doesn't look for packages in (such as tests),
    - in its src folder, as well as in any other folders that [tool.setuptools] says to look for packages in, each Coconut
      file and each folder that has Coconut files in it, and
    - whichever packages with Coconut files in them [tool.setuptools] gives the names of."""
    config = load_project_file(project_dir).get("tool", {}).get("setuptools", {})
    package_dirs = config.get("package-dir", {})
    packages = config.get("packages", [])

    # get the folders that packages and modules are in (with all paths here being relative to the project's folder)
    source_dirs = [".", "src"]
    if "" in package_dirs:
        source_dirs.append(package_dirs[""])
    included_names = []
    if isinstance(packages, dict):
        find_config = packages.get("find", {})
        source_dirs += find_config.get("where", [])
        included_names += [pattern.split(".")[0] for pattern in find_config.get("include", [])]
        packages = []
    source_dirs = [os.path.normpath(source_dir) for source_dir in source_dirs]

    sources = []
    excluded_names = get_excluded_names()
    for source_dir in source_dirs:
        if not os.path.isdir(os.path.join(project_dir, source_dir)):
            continue
        for name in sorted(os.listdir(os.path.join(project_dir, source_dir))):
            source = os.path.normpath(os.path.join(source_dir, name))
            path = os.path.join(project_dir, source)
            if not os.path.isdir(path):
                is_source = os.path.splitext(name)[1] in code_exts
            elif is_hidden(name) or any((other_dir + os.sep).startswith(source + os.sep) for other_dir in source_dirs):
                is_source = False
            elif source_dir != ".":
                is_source = any(coconut_files_in(path))
            else:
                is_source = has_init(path, code_exts) or any(coconut_files_in(path)) and (
                    any(fnmatchcase(name, pattern) for pattern in included_names if pattern != "*")
                    or has_init(path, (comp_ext,)) and not any(fnmatchcase(name, pattern) for pattern in excluded_names)
                )
            if is_source:
                sources.append(source)

    # get the folders of the top-level packages that are listed
    for package, package_dir in sorted(package_dirs.items()):
        if package:
            sources.append(os.path.normpath(package_dir))
    for package in packages:
        if package not in package_dirs:
            sources.append(os.path.normpath(os.path.join(package_dirs.get("", "."), package.split(".")[0])))

    paths = []
    for source in sources:
        path = os.path.join(project_dir, source)
        if path not in paths and (os.path.isfile(path) or any(coconut_files_in(path))):
            paths.append(path)
    return paths


# -----------------------------------------------------------------------------------------------------------------------
# COMPILING:
# -----------------------------------------------------------------------------------------------------------------------


lower_bound_regex = re.compile(r"(?:>=?|==|~=)\s*(\d+)(?:\.(\d+))?")


def warn_about_unsupported_pythons(project_dir, target):
    """Warn if the project can be installed on Pythons that the code it was compiled to doesn't run on."""
    target_info = get_target_info(target)
    project_config = load_project_file(project_dir).get("project")
    # (without a [project] table, what's required is in setup.py)
    if project_config is None or "requires-python" in project_config.get("dynamic", []) or len(target_info) < 2:
        return
    lower_bounds = [
        tuple(int(num) for num in match.groups() if num is not None)
        for match in lower_bound_regex.finditer(project_config.get("requires-python", ""))
    ]
    if not lower_bounds or max(lower_bounds) < target_info:
        target_str = ".".join(str(num) for num in target_info)
        logger.warn(
            "the project's code was compiled for Python " + target_str + "+, but it can be installed on older Pythons",
            extra="set requires-python = '>=" + target_str + "' in [project], or set the target in [tool.coconut] to the oldest Python that it supports",
        )


def compile_coconut_sources(project_dir="."):
    """Compile the Coconut packages and modules in project_dir (see coconut_sources) in place, warning about what's probably a mistake."""
    sources = coconut_sources(project_dir)
    if sources:
        # (imported here so that building a project without any Coconut code doesn't have to load the compiler)
        from coconut.command import Command
        command = Command()
        # (without starting processes to compile in, which build frontends don't always expect)
        for source in sources:
            command.cmd([source], interact=False, default_jobs="0")
            for path, source_path in compiled_files_in(source):
                if not os.path.exists(source_path):
                    logger.warn(
                        "building with " + showpath(path) + ", which was compiled from " + os.path.basename(source_path) + ", which doesn't exist",
                        extra="if you deleted or renamed it, delete " + os.path.basename(path) + " too",
                    )
        warn_about_unsupported_pythons(project_dir, command.settings.target)
    elif not any(compiled_files_in(project_dir)):
        # (unlike in a source distribution, which can have just the compiled code)
        for path in coconut_files_in(project_dir):
            logger.warn(
                "not compiling any Coconut code, since none of it is where packages are looked for (e.g. there's " + showpath(path) + ")",
                extra="put packages in src, or directly in the project's folder with an __init__.coco, or list them in [tool.setuptools]",
            )
            break
    return sources


# -----------------------------------------------------------------------------------------------------------------------
# HOOKS:
# -----------------------------------------------------------------------------------------------------------------------

# (setuptools finds a project's packages when building its metadata too, so they have to be compiled first for that, and for
#  getting what's required to build it, which reads any metadata that's in the code, such as the version, if it's dynamic)

def get_requires_for_build_wheel(config_settings=None):
    """Compile the project's Coconut code, then run setuptools' get_requires_for_build_wheel."""
    compile_coconut_sources()
    return _setuptools_build_meta.get_requires_for_build_wheel(config_settings)


def get_requires_for_build_sdist(config_settings=None):
    """Compile the project's Coconut code, then run setuptools' get_requires_for_build_sdist."""
    compile_coconut_sources()
    return _setuptools_build_meta.get_requires_for_build_sdist(config_settings)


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

    def get_requires_for_build_editable(config_settings=None):
        """Compile the project's Coconut code, then run setuptools' get_requires_for_build_editable."""
        compile_coconut_sources()
        return _setuptools_build_meta.get_requires_for_build_editable(config_settings)

    def prepare_metadata_for_build_editable(metadata_directory, config_settings=None):
        """Compile the project's Coconut code, then run setuptools' prepare_metadata_for_build_editable."""
        compile_coconut_sources()
        return _setuptools_build_meta.prepare_metadata_for_build_editable(metadata_directory, config_settings)

    def build_editable(wheel_directory, config_settings=None, metadata_directory=None):
        """Compile the project's Coconut code, then run setuptools' build_editable."""
        compile_coconut_sources()
        return _setuptools_build_meta.build_editable(wheel_directory, config_settings, metadata_directory)

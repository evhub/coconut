#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Finding the Python environment (e.g. a project's virtual environment) whose installed
packages the Coconut code being analyzed uses, which may not be the one the language server runs in
(as when Coconut is installed as a tool with uv or pipx).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import glob
import os
import sys

# -----------------------------------------------------------------------------------------------------------------------
# ENVIRONMENTS:
# -----------------------------------------------------------------------------------------------------------------------

# what virtual environments made inside a project are usually called (by uv, Poetry with in-project
#  virtual environments, python -m venv, ...)
venv_dir_names = (".venv", "venv")


def same_path(a, b):
    """Whether a and b are the same file or directory."""
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def is_virtual_env(directory):
    """Whether directory is a virtual environment."""
    return os.path.isfile(os.path.join(directory, "pyvenv.cfg"))


def environment_dir(python):
    """The environment directory (what sys.prefix is in it) of an interpreter, or of an environment directory."""
    if os.path.isdir(python):
        return python
    for exe in (python, os.path.realpath(python)):
        bin_dir = os.path.dirname(exe)
        # (bin/python in virtual environments and on Unix, Scripts\python.exe in virtual environments on Windows,
        #  and python.exe in the environment directory itself elsewhere on Windows)
        if os.path.basename(bin_dir).lower() in ("bin", "scripts"):
            env = os.path.dirname(bin_dir)
        else:
            env = bin_dir
        # (a virtual environment's interpreter is often a link to the one it was made from)
        if is_virtual_env(env):
            return env
    return env


def workspace_root(path, roots):
    """The workspace folder that path is in, if any."""
    for root in roots:
        if root and path and os.path.abspath(path).startswith(os.path.abspath(root)):
            return root
    return None


def find_environment(path, roots=(), python=None):
    """Find the environment whose installed packages the code in the file at path uses.

    That's the one given by python (an interpreter or an environment directory, relative to the file's
    workspace folder), else the activated virtual environment (VIRTUAL_ENV), else the nearest virtual
    environment named .venv or venv in the file's directory or one of its parents. Returns its directory,
    or None if that's the language server's own environment or there isn't one."""
    env = None
    if python:
        python = os.path.expanduser(python)
        if not os.path.isabs(python):
            python = os.path.join(workspace_root(path, roots) or (roots[0] if roots else None) or os.getcwd(), python)
        env = environment_dir(python)
    elif os.environ.get("VIRTUAL_ENV"):
        env = os.environ["VIRTUAL_ENV"]
    elif path:
        directory = os.path.dirname(os.path.abspath(path))
        while env is None:
            for name in venv_dir_names:
                if is_virtual_env(os.path.join(directory, name)):
                    env = os.path.join(directory, name)
                    break
            parent = os.path.dirname(directory)
            if parent == directory:
                break
            directory = parent
    if env is None or not os.path.isdir(env) or same_path(env, sys.prefix):
        return None
    return os.path.abspath(env)


def site_packages(env):
    """The directories that the packages installed in the environment are in.

    They're found by looking where they usually are, without running anything in the environment (which,
    for a virtual environment found in a project, could have come from anywhere), and include the
    directories that the environment's .pth files add (as editable installs of packages do), but not
    what .pth files' import lines would add."""
    found = []
    for pattern in (
        os.path.join(env, "lib", "python*", "site-packages"),
        os.path.join(env, "lib64", "python*", "site-packages"),
        os.path.join(env, "lib", "pypy*", "site-packages"),
        os.path.join(env, "Lib", "site-packages"),
    ):
        # (the one for this version of Python first, if there are several)
        this_version = "{v[0]}.{v[1]}".format(v=sys.version_info)
        for site_dir in sorted(glob.glob(pattern), key=lambda d: not os.path.basename(os.path.dirname(d)).endswith(this_version)):
            # (lib64 is often a link to lib)
            if not any(same_path(site_dir, other) for other in found):
                found.append(site_dir)
    dirs = []
    for site_dir in found:
        dirs.append(site_dir)
        for pth in sorted(glob.glob(os.path.join(site_dir, "*.pth"))):
            try:
                with open(pth, "r", encoding="utf-8") as f:
                    lines = f.read().splitlines()
            except (OSError, IOError, UnicodeDecodeError):
                continue
            for line in lines:
                line = line.rstrip()
                if not line or line.startswith("#") or line.startswith(("import ", "import\t")):
                    continue
                path_dir = os.path.normpath(os.path.join(site_dir, line))
                if os.path.isdir(path_dir) and not any(same_path(path_dir, other) for other in dirs):
                    dirs.append(path_dir)
    return dirs


def environment_python(env):
    """The environment's interpreter, or None if it can't be found."""
    for parts in (("bin", "python"), ("bin", "python3"), ("Scripts", "python.exe"), ("python.exe",)):
        exe = os.path.join(env, *parts)
        if os.path.isfile(exe):
            return exe
    return None

#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Ishaan Verma, Claude
License: Apache 2.0
Description: Defines arguments for the Coconut CLI.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import argparse

from coconut._pyparsing import PYPARSING_INFO

from coconut.constants import (
    documentation_url,
    package_name,
    default_recursion_limit,
    main_sig,
    style_env_var,
    default_style,
    vi_mode_env_var,
    prompt_vi_mode,
    py_version_str,
    base_default_jobs,
    default_format_line_length,
)

# -----------------------------------------------------------------------------------------------------------------------
# VERSION:
# -----------------------------------------------------------------------------------------------------------------------

cli_version = "Version " + VERSION_STR + " running on Python " + py_version_str + " and " + PYPARSING_INFO

cli_version_str = main_sig + cli_version

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def warning_regex(regex):
    """Compile a --silence-warnings regex."""
    try:
        return re.compile(regex)
    except re.error as err:
        raise argparse.ArgumentTypeError("invalid regex {regex!r}: {err}".format(regex=regex, err=err))


def positive_int(value):
    """Parse a positive integer argument (like --line-length)."""
    try:
        result = int(value)
    except ValueError:
        result = 0
    if result <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer, not {value!r}".format(value=value))
    return result


arguments = argparse.ArgumentParser(
    prog="coconut",
    description="docs: " + documentation_url,
)

# any changes made to these arguments must be reflected in DOCS.md
arguments.add_argument(
    "source",
    metavar="source",
    type=str,
    nargs="?",
    help="path to the Coconut file/folder to compile",
)

arguments.add_argument(
    "dest",
    metavar="dest",
    type=str,
    nargs="?",
    help="destination directory for compiled files (defaults to the source directory)",
)

arguments.add_argument(
    "--and",
    metavar=("source", "dest"),
    type=str,
    nargs="+",
    action="append",
    help="add an additional source/dest pair to compile (dest is optional)",
)

arguments.add_argument(
    "-v", "-V", "--version",
    action="version",
    version=cli_version_str,
    help="print Coconut and Python version information",
)

arguments.add_argument(
    "-t", "--target",
    metavar="version",
    type=str,
    help="specify target Python version (defaults to universal)",
)

arguments.add_argument(
    "-i", "--interact",
    action="store_true",
    help="force the interpreter to start (otherwise starts if no other command is given) (implies --run)",
)

arguments.add_argument(
    "-p", "--package",
    action="store_true",
    help="compile source as part of a package (defaults to only if source is a directory)",
)

arguments.add_argument(
    "-a", "--standalone", "--stand-alone",
    action="store_true",
    help="compile source as standalone files (defaults to only if source is a single file)",
)

arguments.add_argument(
    "-l", "--line-numbers", "--linenumbers",
    action="store_true",
    help="force enable line number comments (--line-numbers are enabled by default unless --minify is passed)",
)

arguments.add_argument(
    "--no-line-numbers", "--nolinenumbers",
    action="store_true",
    help="disable line number comments (opposite of --line-numbers)",
)

arguments.add_argument(
    "-k", "--keep-lines", "--keeplines",
    action="store_true",
    help="include source code in comments for ease of debugging",
)

arguments.add_argument(
    "-w", "--watch",
    action="store_true",
    help="watch a directory and recompile on changes (and delete what was compiled from files that are deleted)",
)

arguments.add_argument(
    "-r", "--run",
    action="store_true",
    help="execute compiled Python",
)

arguments.add_argument(
    "-m", "--module",
    metavar="module",
    type=str,
    help="compile the given module (found like an import) along with the rest of its package, then run it with 'python -m' (pass arguments to it with --argv)",
)

arguments.add_argument(
    "-n", "--no-write", "--nowrite",
    action="store_true",
    help="disable writing compiled Python",
)

arguments.add_argument(
    "-d", "--display",
    action="store_true",
    help="print compiled Python",
)

arguments.add_argument(
    "-q", "--quiet",
    action="store_true",
    help="suppress all informational output (combine with --display to write runnable code to stdout)",
)

arguments.add_argument(
    "-s", "--strict",
    action="store_true",
    help="enforce code cleanliness standards",
)

arguments.add_argument(
    "--silence-warnings",
    metavar="regex",
    type=warning_regex,
    action="append",
    help="don't show warnings whose message matches the given regex (can be passed multiple times)",
)

arguments.add_argument(
    "--pure",
    action="store_true",
    help="enforce functional programming norms",
)

arguments.add_argument(
    "--no-tco", "--notco",
    action="store_true",
    help="disable tail call optimization",
)

arguments.add_argument(
    "--no-wrap-types", "--nowraptypes",
    action="store_true",
    help="evaluate type annotations eagerly when they're defined (rather than lazily, as in Python 3.14) and don't wrap type parameter bounds in strings",
)

arguments.add_argument(
    "--use-mypy-types", "--usemypytypes",
    action="store_true",
    help="compile types in a form that MyPy can check (implied by --mypy): type parameters compile to TypeVars without infer_variance=True on targets below 3.12, classes with keyword arguments get base classes that MyPy can check on Python 2 targets, and MyPy is shown the types of the names that patterns capture on targets 3.10 and up",
)

# (the deprecated name of --use-mypy-types)
arguments.add_argument(
    "--no-infer-variance", "--noinfervariance",
    action="store_true",
    help=argparse.SUPPRESS,
)

arguments.add_argument(
    "-c", "--code",
    metavar="code",
    type=str,
    help="run Coconut passed in as a string (can also be piped into stdin)",
)

arguments.add_argument(
    "-j", "--jobs",
    metavar="processes",
    type=str,
    help="number of additional processes to use (defaults to " + ascii(base_default_jobs) + ") (0 is no additional processes; 'sys' uses machine default)",
)

arguments.add_argument(
    "-f", "--force",
    action="store_true",
    help="force re-compilation (and, with --pyright, re-checking) even when source code and compilation parameters haven't changed",
)

arguments.add_argument(
    "--minify",
    action="store_true",
    help="reduce size of compiled Python",
)

arguments.add_argument(
    "--jupyter", "--ipython",
    type=str,
    nargs=argparse.REMAINDER,
    help="run Jupyter/IPython with Coconut as the kernel (remaining args passed to Jupyter)",
)

arguments.add_argument(
    "--mypy",
    type=str,
    nargs=argparse.REMAINDER,
    help="run MyPy on compiled Python (remaining args passed to MyPy) (implies --package --line-numbers)",
)

arguments.add_argument(
    "--pyright",
    action="store_true",
    help="run Pyright on compiled Python (implies --package)",
)

arguments.add_argument(
    "--pyright-threads",
    metavar="N",
    type=positive_int,
    help="with --pyright, have Pyright check files in up to N processes at once (by default, up to 4, depending on how many files, processors, and how much memory there are)",
)

arguments.add_argument(
    "--argv", "--args",
    type=str,
    nargs=argparse.REMAINDER,
    help="set sys.argv to the compiled file plus remaining args for use in the Coconut script being run",
)

arguments.add_argument(
    "--tutorial",
    action="store_true",
    help="open Coconut's tutorial in the default web browser",
)

arguments.add_argument(
    "--docs", "--documentation",
    action="store_true",
    help="open Coconut's documentation in the default web browser",
)

arguments.add_argument(
    "--lsp",
    action="store_true",
    help="start the Coconut language server (communicates over stdio; install " + package_name + "[lsp] for completions, hover, go to definition, and linting)",
)

arguments.add_argument(
    "--mcp",
    action="store_true",
    help="start a Model Context Protocol server with tools for AI coding assistants to check and compile Coconut code and look up its documentation (communicates over stdio)",
)

arguments.add_argument(
    "--format",
    action="store_true",
    help="format the Coconut files, and the Coconut code in the Jupyter notebooks, in the given source file/folder in place before compiling them"
    + " (only changing layout and deprecated syntax, and only in ways that don't change what the code does)",
)

arguments.add_argument(
    "--format-check",
    action="store_true",
    help="check that the Coconut files and notebooks in the given source file/folder are formatted before compiling them, showing what --format would change and exiting with an error if anything would",
)

arguments.add_argument(
    "--line-length",
    metavar="N",
    type=positive_int,
    help="with --format or --format-check, split lines that are N characters or longer (default: the line-length in the [tool.coconut] table of the project's pyproject.toml, or else {default})".format(
        default=default_format_line_length,
    ),
)

arguments.add_argument(
    "--ai-docs",
    action="store_true",
    help="print a condensed guide to writing idiomatic Coconut (intended for AI coding assistants)",
)

arguments.add_argument(
    "--style",
    metavar="name",
    type=str,
    help="set Pygments syntax highlighting style (or 'list' to list styles) (defaults to "
    + style_env_var + " environment variable if it exists, otherwise '" + default_style + "')",
)

arguments.add_argument(
    "--vi-mode", "--vimode",
    action="store_true",
    help="enable vi mode in the interpreter (currently set to " + ascii(prompt_vi_mode) + ") (can be modified by setting " + vi_mode_env_var + " environment variable)",
)

arguments.add_argument(
    "--recursion-limit", "--recursionlimit",
    metavar="limit",
    type=int,
    help="set maximum recursion depth in compiler (defaults to " + ascii(default_recursion_limit) + ") (when increasing --recursion-limit, you may also need to increase --stack-size; setting them to approximately equal values is recommended)",
)

arguments.add_argument(
    "--stack-size", "--stacksize",
    metavar="kbs",
    type=int,
    help="run the compiler in a separate thread with the given stack size in kilobytes",
)

arguments.add_argument(
    "--fail-fast",
    action="store_true",
    help="causes the compiler to fail immediately upon encountering a compilation error rather than attempting to continue compiling other files",
)

arguments.add_argument(
    "--no-cache",
    action="store_true",
    help="disables use of Coconut's parsing cache (caches information about previous parses in __coconut_cache__ directories) and of its cache of Pyright's results for --pyright",
)

arguments.add_argument(
    "--site-install", "--siteinstall",
    action="store_true",
    help="set up coconut.api to be imported on Python start",
)

arguments.add_argument(
    "--site-uninstall", "--siteuninstall",
    action="store_true",
    help="revert the effects of --site-install",
)

arguments.add_argument(
    "--verbose",
    action="store_true",
    help="print verbose debug output",
)

if DEVELOP:
    arguments.add_argument(
        "--trace",
        action="store_true",
        help="print verbose parsing data (only available in coconut-develop)",
    )

    arguments.add_argument(
        "--profile",
        action="store_true",
        help="collect and print timing info (only available in coconut-develop)",
    )

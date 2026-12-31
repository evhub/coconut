#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Adam Forest (ad4mf06), Claude
License: Apache 2.0
Description: Opt-in pytest plugin for collecting and running Coconut test files.

Enable it with `pytest -p coconut.pytest_plugin`, or by adding
`pytest_plugins = ["coconut.pytest_plugin"]` to your top-level conftest.py.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import ast
import os
import re
import sys
import fnmatch
import textwrap
import warnings
from traceback import format_exception_only
from contextlib import contextmanager

import pytest
from _pytest.config import ConftestImportFailure
from _pytest.doctest import DoctestItem, DoctestModule

from coconut.constants import (
    code_exts,
    coconut_cache_dir,
    reserved_prefix,
)
from coconut.command import Command
from coconut.exceptions import CoconutException, CoconutSyntaxWarning
from coconut.terminal import logger
from coconut.util import (
    relative_path,
    univ_open,
    get_target_info,
)
from coconut.api import (
    CoconutImporter,
    coconut_importer,
    auto_compilation,
)
from coconut.doctest import (
    patching_doctest,
    with_coconut_globals,
)
from coconut.tracebacks import (
    get_coconut_source_line,
    get_line_number_comment,
    getline,
    is_in_coconut_header,
    is_match_error,
    explain_match_error,
)

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTER:
# -----------------------------------------------------------------------------------------------------------------------


# matches what __coconut__.py says that it was compiled with, which everything that uses it was too
header_info_regex = re.compile(r"^_coconut_header_info = (\(.*\))$", re.M)


def get_header_info(header_path):
    """Get the (version, target, strict) that the __coconut__.py at the given path was compiled with, or None if there isn't one."""
    if not os.path.isfile(header_path):
        return None
    with univ_open(header_path, "r") as opened:
        match = header_info_regex.search(opened.read())
    return None if match is None else ast.literal_eval(match.group(1))


def can_run_target(target):
    """Whether this version of Python can run code compiled for the given target."""
    target_info = get_target_info(target)
    return not target_info or target_info[0] == sys.version_info[0] and target_info <= sys.version_info[:len(target_info)]


class InPlaceCommand(Command):
    """Command that gives Coconut's warnings as Python ones, so that pytest shows them in its summary."""

    def submit_comp_job(self, path, callback, syntax_err_callback, handling_exceptions_kwargs, method, code, **kwargs):
        """Compile the given code, and then give the warnings about it."""
        # (relative to where pytest is running, so that it can tell that that's where the file is even if it's there under another name)
        shown_path = os.path.abspath(relative_path(path))

        def warning_callback(compiled):
            # (before anything's written, since something that's been compiled doesn't give any warnings)
            for warning in collected:
                if isinstance(warning, CoconutSyntaxWarning):
                    try:
                        warnings.warn_explicit(warning.bare_message, SyntaxWarning, shown_path, warning.kwargs["ln"] or 1)
                    except SyntaxWarning:
                        err = warning.python_syntax_err(shown_path, code)
                    else:
                        continue
                    # (as in Python, when the filters for warnings make this an error)
                    raise err
            callback(compiled)
        with logger.collect_warnings() as collected:
            super(InPlaceCommand, self).submit_comp_job(path, warning_callback, syntax_err_callback, handling_exceptions_kwargs, method, code, **kwargs)


class InPlaceCoconutImporter(CoconutImporter, object):
    """CoconutImporter that compiles in-place and loads the in-place compiled file.

    pytest requires that the __file__ of each imported test module match the
    path that it collected, so Coconut test files (and any Coconut modules they
    import) need to be compiled in-place rather than into __coconut_cache__,
    and loaded from there rather than letting other importers pick them up."""

    def __init__(self, *args):
        super(InPlaceCoconutImporter, self).__init__(*(("--no-cache",) + args))
        self.compiled_packages = set()

    def compile_test_file(self, path):
        """Compile the given test file, along with the package it's in, if any, since importing the file will import that."""
        package = None
        directory = os.path.dirname(path)
        while os.path.exists(os.path.join(directory, "__init__" + self.ext)):
            package, directory = directory, os.path.dirname(directory)
        if package is not None and package not in self.compiled_packages:
            self.compile(package, package=True)
            self.compiled_packages.add(package)
        return self.compile(path, package=False)

    def set_args(self, args):
        """Set the Coconut command line args to use for files that the coconut command hasn't compiled."""
        # (without the --keep-lines that automatic compilation uses, since we show the source anyway, so that these are the same
        #  as what get_args_for gives for the __coconut__.py that compiling with them makes)
        self.args = list(args)

    def get_command(self):
        """Get the Command to compile with."""
        if self.command is None:
            self.command = InPlaceCommand()
            self.command.raise_errors = True
        return self.command

    def compile(self, path, package):
        """Compile a path to a file or package, the same way that the coconut command already has, if it has."""
        old_args = self.args
        self.args = self.get_args_for(path, package)
        try:
            return super(InPlaceCoconutImporter, self).compile(path, package)
        finally:
            self.args = old_args

    def get_args_for(self, path, package):
        """Get the command line args to compile the given path with. Since the coconut command also compiles in-place, whatever it's already
        compiled has to stay compiled the same way, or else they'd both have to compile everything again each time that the other had."""
        compiled_dir = self.get_command().get_compiled_dir(os.path.abspath(path), in_place=True)
        if compiled_dir is None:
            compiled_dir = path if package else os.path.dirname(path)
        header_info = get_header_info(os.path.join(compiled_dir, "__coconut__.py"))
        if header_info is None:
            return self.args
        version, target, strict = header_info
        if version != VERSION or not can_run_target(target):
            return self.args
        # (--package since that's how the coconut command compiles a folder)
        return ["--no-cache", "--package", "--target", target or "universal"] + (["--strict"] if strict else [])

    def get_spec(self, fullname, path=None):
        """Compile a Coconut module in-place and get a modulespec for it if it exists."""
        destpath = self.find_coconut(fullname, path)
        if destpath is None:
            return None
        from importlib.util import spec_from_file_location
        package_dir, filename = os.path.split(destpath)
        return spec_from_file_location(fullname, destpath, submodule_search_locations=[package_dir] if filename == "__init__.py" else None)


in_place_importer = InPlaceCoconutImporter()


# -----------------------------------------------------------------------------------------------------------------------
# HOOKS:
# -----------------------------------------------------------------------------------------------------------------------


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_load_initial_conftests(early_config):
    """Compile Coconut modules imported by a conftest.py that's loaded before pytest_configure in-place too, and show errors importing it
    in terms of the Coconut source (this only gets called if it isn't a conftest.py that loads this plugin)."""
    use_in_place_importer(early_config)
    outcome = yield
    err = getattr(outcome, "excinfo", None)
    # (without force_exception, which was added in pluggy 1.1, pytest just shows the compiled code)
    if err is not None and isinstance(err[1], ConftestImportFailure) and hasattr(outcome, "force_exception"):
        outcome.force_exception(pytest.UsageError(format_conftest_error(err[1])))


def pytest_configure(config):
    """Compile Coconut modules imported during the test session in-place."""
    use_in_place_importer(config)


def use_in_place_importer(config):
    """Have the in-place importer take over for the normal Coconut import hook during the test session."""
    if not hasattr(config, "_coconut_auto_compilation_was_on"):
        config._coconut_auto_compilation_was_on = coconut_importer in sys.meta_path
    auto_compilation(False)
    if in_place_importer not in sys.meta_path:
        # go after pytest's assertion rewriting import hook (so that it can still
        #  rewrite the compiled test modules) but before everything else
        insert_ind = 0
        for i, finder in enumerate(sys.meta_path):
            if type(finder).__name__ == "AssertionRewritingHook":
                insert_ind = i + 1
                break
        sys.meta_path.insert(insert_ind, in_place_importer)


def pytest_unconfigure(config):
    """Remove the in-place Coconut importer and restore the normal Coconut import hook."""
    try:
        sys.meta_path.remove(in_place_importer)
    except ValueError:
        pass
    if getattr(config, "_coconut_auto_compilation_was_on", False):
        auto_compilation(True)


def is_coconut_test_file(file_path, config):
    """Determine whether the given path is a Coconut test file according to pytest's python_files option."""
    if file_path.suffix not in code_exts:
        return False
    for pattern in config.getini("python_files"):
        base_pattern, ext = os.path.splitext(pattern)
        if ext == ".py" and fnmatch.fnmatch(file_path.stem, base_pattern):
            return True
    return False


@contextmanager
def capturing_stderr():
    """Capture anything written to sys.stderr."""
    from io import StringIO
    captured = StringIO()
    old_stderr, sys.stderr = sys.stderr, captured
    try:
        yield captured
    finally:
        sys.stderr = old_stderr


def has_doctests(file_path, config):
    """Determine whether to run the doctests of the module at the given path, which pytest's --doctest-modules option turns on."""
    return file_path.suffix in code_exts and config.getoption("doctestmodules", False) and file_path.stem not in ("__main__", "setup")


class CoconutDoctestModule(DoctestModule):
    """The doctests, written in Coconut, of a compiled Coconut module."""

    def collect(self):
        with patching_doctest():
            tests = list(super(CoconutDoctestModule, self).collect())
        for test in tests:
            test.dtest.globs = with_coconut_globals(test.dtest.globs)
        return tests


class CoconutTestFile(pytest.File):
    """A Coconut test file, which collects the in-place compiled Python module (and, with --doctest-modules, its doctests)."""
    module = None

    def collect(self):
        with capturing_stderr() as compile_errors:
            try:
                compiled_path = in_place_importer.compile_test_file(str(self.path))
            except (CoconutException, SyntaxError) as err:
                compiled_path = None
                compile_errors.write("".join(format_exception_only(type(err), err)))
        if compiled_path is None:
            raise self.CollectError("failed to compile Coconut test file:\n" + compile_errors.getvalue())
        tests = []
        for module_type, should_collect in (
            (pytest.Module, is_coconut_test_file(self.path, self.config)),
            (CoconutDoctestModule, has_doctests(self.path, self.config)),
        ):
            if should_collect:
                # (the tests are directly in this file, so that they have the same ids as they would in a Python file)
                self.module = module_type.from_parent(self, path=type(self.path)(compiled_path), nodeid=self.nodeid)
                tests += self.module.collect()
        return tests

    def repr_failure(self, excinfo):
        """Get what to show for an error collecting this file."""
        if self.module is None:
            return super(CoconutTestFile, self).repr_failure(excinfo)
        shown = self.module.repr_failure(excinfo)
        # (import errors are already formatted)
        return show_source_in_text(shown) if isinstance(shown, str) else shown


def pytest_collect_file(file_path, parent):
    """Collect Coconut test files."""
    if is_coconut_test_file(file_path, parent.config) or has_doctests(file_path, parent.config):
        return CoconutTestFile.from_parent(parent, path=file_path)
    return None


def pytest_itemcollected(item):
    """Say that the tests in a Coconut test file are in it, rather than in what it was compiled to."""
    if item.getparent(CoconutTestFile) is not None:
        path, lineno, domain = item.location
        if isinstance(item, DoctestItem):
            # (which already have where they are in the Coconut source)
            item.location = relative_path(item.dtest.filename, str(item.config.rootpath)), lineno, domain
            return
        source = None if lineno is None else get_coconut_source_line(os.path.join(str(item.config.rootpath), path), lineno + 1)
        if source is not None:
            item.location = relative_path(source[0], str(item.config.rootpath)), source[1] - 1, domain


def pytest_ignore_collect(collection_path, config):
    """Don't separately collect compiled Python files for Coconut sources, Coconut's headers, or Coconut cache directories."""
    if collection_path.name in (coconut_cache_dir, "__coconut__.py"):
        return True
    if collection_path.suffix == ".py":
        for ext in code_exts:
            if collection_path.with_suffix(ext).exists():
                return True
    return None


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Show failures in terms of the Coconut source."""
    if call.excinfo is not None:
        hide_headers()
    outcome = yield
    report = outcome.get_result()
    if call.excinfo is not None:
        explain_match_errors(report, call.excinfo.value)
    show_coconut_source(report, item.config)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    """Show errors importing test files in terms of the Coconut source."""
    outcome = yield
    report = outcome.get_result()
    # (an error importing a Python test file, where Coconut code that it imports can be what raised it, is already formatted)
    if isinstance(getattr(report.longrepr, "longrepr", None), str) and not collector.config.getoption("fulltrace", False):
        # (which, for a SyntaxError, pytest doesn't leave how it imported the file out of)
        report.longrepr.longrepr = text_frame_line_regex.sub(
            lambda match: "" if is_import_path(match.group("path")) else match.group(),
            show_source_in_text(report.longrepr.longrepr),
        )
    show_coconut_source(report, collector.config)


# -----------------------------------------------------------------------------------------------------------------------
# FAILURES:
# -----------------------------------------------------------------------------------------------------------------------

# matches an entry of an already formatted pytest traceback in the short style (along with what marks where in its line the error is)
text_frame_regex = re.compile(r"^(?P<path>.+):(?P<lineno>\d+): in (?P<name>.+)\n    .+$(?:\n +\^+$)?", re.M)
# matches the same, along with the end of its last line
text_frame_line_regex = re.compile(text_frame_regex.pattern + r"\n?", re.M)
# matches the line that says where a function is in pytest's error for a fixture that it couldn't find
fixture_error_loc_regex = re.compile(r"file (.+), line (\d+)$")
# matches a line of the local variables that pytest's --showlocals shows that starts a new variable
local_var_regex = re.compile(r"(\w+) +=")
# matches a line with nothing but closing brackets
closing_line_regex = re.compile(r"\s*[)\]}|]+,?\s*$")


def is_import_path(path):
    """Whether what's at the given path in the traceback of an error importing something is part of how Python or pytest imports things."""
    return path.startswith("<frozen ") or bool({"_pytest", "pluggy", "importlib"}.intersection(path.replace("\\", "/").split("/")))


def format_conftest_error(err):
    """Get what pytest shows for an error importing a conftest.py, but in terms of the Coconut source."""
    # (where the error is depends on the version of pytest)
    cause = getattr(err, "cause", None) or err.excinfo[1]
    hide_headers()
    excinfo = pytest.ExceptionInfo.from_exc_info((type(cause), cause, cause.__traceback__))
    excinfo.traceback = excinfo.traceback.filter(lambda entry: not is_import_path(str(entry.path)))
    shown = str(excinfo.getrepr(style="short", chain=False) if excinfo.traceback else excinfo.exconly())
    return "ImportError while loading conftest '{path}'.\n".format(path=err.path) + show_source_in_text(shown)


def hide_headers():
    """Have pytest leave functions in __coconut__.py files out of tracebacks (as it does for any module that sets __tracebackhide__),
    since before show_coconut_source can take them out, it goes through all of the header's code for each one, which takes a while."""
    for name, module in list(sys.modules.items()):
        if name.rpartition(".")[-1] == "__coconut__" and module is not None:
            module.__tracebackhide__ = True


def show_coconut_source(report, config):
    """Change the traceback of the given report to show the Coconut source, rather than what it was compiled to, and to leave
    out Coconut's own functions (unless there's nothing else in it), except with --full-trace."""
    # (each is (its traceback, where it was raised, how it's connected to the next one) for an exception)
    if config.getoption("fulltrace", False):
        return
    if hasattr(report.longrepr, "tblines"):
        show_source_in_fixture_error(report.longrepr)
        return
    chain = getattr(report.longrepr, "chain", None)
    if not chain:
        return
    for traceback, crash, _ in chain:
        entries = []
        for entry in traceback.reprentries:
            loc = getattr(entry, "reprfileloc", None)
            if loc is None:
                entries.append((entry, False))
            else:
                entries.append((entry, is_in_coconut_header(os.path.abspath(loc.path), loc.lineno)))
                show_source_in_entry(entry)
        shown = [entry for entry, in_header in entries if not in_header]
        if shown:
            last = entries[-1][0]
            if shown[-1] is not last:
                set_error_lines(shown[-1], [line for line in last.lines if line.startswith("E ")])
                if getattr(shown[-1], "reprfileloc", None) is not None:
                    shown[-1].reprfileloc.message = last.reprfileloc.message
            traceback.reprentries = shown
        if crash is not None:
            source = get_coconut_source_line(crash.path, crash.lineno)
            loc = getattr(traceback.reprentries[-1], "reprfileloc", None)
            if source is not None and source[0]:
                crash.path, crash.lineno = source[:2]
            elif loc is not None:
                crash.path, crash.lineno = os.path.abspath(loc.path), loc.lineno


def explain_match_errors(report, exc):
    """Add why the pattern didn't match to every MatchError in the traceback of the given report, which is for the given exception."""
    for traceback, _, _ in reversed(getattr(report.longrepr, "chain", None) or ()):
        entry = traceback.reprentries[-1] if traceback.reprentries else None
        error_lines = [line for line in getattr(entry, "lines", ()) if line.startswith("E ")]
        if error_lines and is_match_error(exc):
            indent = re.match(r"E\s+", error_lines[0]).group()
            entry.lines += [indent + line for line in explain_match_error(exc).splitlines()]
        # (this is how pytest gets the exceptions to show)
        exc = exc.__cause__ if exc.__cause__ is not None or exc.__suppress_context__ else exc.__context__
        if exc is None:
            break


def show_source_in_fixture_error(longrepr):
    """Change what pytest shows for a fixture that it couldn't find, which has the start of each function that led to it, to show the
    Coconut source, for those that are in compiled Coconut code."""
    # (the first line for each function says where it is, and then the lines of its code are indented)
    groups = []
    for line in longrepr.tblines:
        if fixture_error_loc_regex.match(line) or not groups:
            groups.append([])
        groups[-1].append(line)
    for group in groups:
        loc_match = fixture_error_loc_regex.match(group[0])
        source = None if loc_match is None else get_coconut_source_line(os.path.abspath(loc_match.group(1)), int(loc_match.group(2)))
        if source is None or not source[0]:
            continue
        source_path, source_ln, _ = source
        last_ln = max([source_ln] + [ln for ln in map(get_line_number_comment, group[1:]) if ln is not None])
        shown_lines = "".join(getline(source_path, ln) for ln in range(source_ln, last_ln + 1)).splitlines()
        group[:] = ["file " + source_path + ", line " + str(source_ln)] + ["  " + line for line in shown_lines]
    longrepr.tblines = [line for group in groups for line in group]
    source = get_coconut_source_line(os.path.abspath(str(longrepr.filename)), longrepr.firstlineno + 1)
    if source is not None and source[0]:
        longrepr.filename, longrepr.firstlineno = source[0], source[1] - 1


def set_error_lines(entry, error_lines):
    """Put the given lines, which say what the error was, at the end of an entry of a pytest traceback, lined up with its code."""
    code_lines = [line for line in entry.lines if not line.startswith("E ")]
    indent = "   "
    if entry.style != "short":
        indent += "".join(re.match(r"\s*", line[4:]).group() for line in code_lines if line.startswith(">"))
    messages = textwrap.dedent("\n".join(line[1:] for line in error_lines)).split("\n")
    entry.lines = code_lines + ["E" + indent + line for line in messages if error_lines]


def show_source_in_entry(entry):
    """Change an entry of a pytest traceback to show the Coconut source, if it's in compiled Coconut code."""
    loc = entry.reprfileloc
    source = get_coconut_source_line(os.path.abspath(loc.path), loc.lineno)
    if source is None or not source[0]:
        return
    source_path, source_ln, source_line = source

    code_lines = [line for line in entry.lines if not line.startswith("E ")]
    error_lines = entry.lines[len(code_lines):]
    if entry.style == "short":
        entry.lines = ["    " + (source_line or "")]
    elif code_lines:
        # (the lines of the function up to the end of the statement with the error, which starts on the line with the '>')
        lns = [get_line_number_comment(line) for line in code_lines]
        error_ind = max([i for i, line in enumerate(code_lines) if line.startswith(">")] or [0])
        first_ln = min([ln for ln in lns if ln is not None] + [source_ln])
        last_ln = max([ln for ln in lns[error_ind:] if ln is not None] + [source_ln])
        while closing_line_regex.match(getline(source_path, last_ln + 1)):
            last_ln += 1
        shown_lines = textwrap.dedent("".join(getline(source_path, ln) for ln in range(first_ln, last_ln + 1))).splitlines()
        entry.lines = [
            (">   " if ln == source_ln else "    ") + line for ln, line in enumerate(shown_lines, first_ln)
        ]
    else:
        entry.lines = []
    set_error_lines(entry, error_lines)

    # (the variables that Coconut's own code uses aren't shown)
    if entry.reprfuncargs is not None:
        entry.reprfuncargs.args = [arg for arg in entry.reprfuncargs.args if not arg[0].startswith(reserved_prefix)]
    if entry.reprlocals is not None:
        shown_locals = []
        is_shown = True
        for line in entry.reprlocals.lines:
            local_var = local_var_regex.match(line)
            if local_var is not None:
                is_shown = not local_var.group(1).startswith(reserved_prefix)
            if is_shown:
                shown_locals.append(line)
        entry.reprlocals.lines = shown_locals

    loc.path = shown_source_path(source_path, loc.path)
    loc.lineno = source_ln


def shown_source_path(source_path, compiled_path):
    """Get how to show the given path to Coconut source, given how the path to what it was compiled to is shown."""
    return source_path if os.path.isabs(compiled_path) else relative_path(source_path)


def show_source_in_text(text):
    """Change an already formatted pytest traceback in the short style to show the Coconut source."""
    def show_source(match):
        source = get_coconut_source_line(os.path.abspath(match.group("path")), int(match.group("lineno")))
        if source is None or not source[0]:
            return match.group()
        source_path, source_ln, source_line = source
        return "{path}:{ln}: in {name}\n    {line}".format(
            path=shown_source_path(source_path, match.group("path")), ln=source_ln, name=match.group("name"), line=source_line or "",
        )
    return text_frame_regex.sub(show_source, text)

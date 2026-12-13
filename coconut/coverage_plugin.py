#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: A coverage.py plugin that measures and reports coverage of compiled Coconut code in terms of its Coconut source.

To use it, add it to the plugins in your coverage.py configuration, e.g. in .coveragerc:

    [run]
    plugins = coconut.coverage_plugin

or in pyproject.toml:

    [tool.coverage.run]
    plugins = ["coconut.coverage_plugin"]

Then each line of compiled Coconut code that runs is counted as running the line of the Coconut source file that
it came from (using the #N (line in Coconut source) comments that Coconut adds to compiled code unless
--no-line-numbers is passed, along with the path to the Coconut source that the header of each compiled file gives),
and coverage reports show the Coconut source files rather than the compiled ones. (Files compiled with --no-line-numbers
are measured and reported as Python instead, with a warning.)
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import io
import re
import sys
import glob
import warnings

import coverage
from coverage.misc import join_regex
from coverage.parser import PythonParser

try:
    from coverage.exceptions import CoverageWarning
except ImportError:  # (older versions of coverage.py)
    CoverageWarning = UserWarning

from coconut.tracebacks import (
    header_comment_lines,
    get_compiled_file_source,
    line_number_comment_regex,
    keep_lines_comment_regex,
)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

coconut_source_exts = (".coco",)

# the directory that automatic compilation (coconut.api.auto_compilation) puts compiled files in
auto_compilation_dir_name = "__coconut_cache__"

# the module that Coconut puts the header in when compiling a package (which isn't the user's code)
header_module_name = "__coconut__.py"

# the comment that starts the compiled code (after the header) in compiled Coconut files
compiled_code_section_regex = re.compile(r"^# Compiled Coconut: -+[ \t]*$", re.MULTILINE)

# the shorthand that disables the warning about files compiled with --no-line-numbers (in coverage.py's disable_warnings)
no_line_numbers_warning_slug = "coconut-no-line-numbers"


def read_text(path):
    """Read the given file as text."""
    with io.open(path, "r", encoding="utf-8", errors="replace") as opened:
        return opened.read()


def read_header_lines(path):
    """Read the lines at the start of the given file that might give where it was compiled from (or [] if it can't be read)."""
    lines = []
    try:
        with io.open(path, "r", encoding="utf-8", errors="replace") as opened:
            for line in opened:
                lines.append(line)
                if len(lines) >= header_comment_lines:
                    break
    except (IOError, OSError):
        pass
    return lines


def same_path(path1, path2):
    """Whether the two given paths are to the same file."""
    return os.path.normcase(os.path.realpath(path1)) == os.path.normcase(os.path.realpath(path2))


def get_coconut_source_path(compiled_path):
    """Get the path to the Coconut source file that the given file was compiled from, or None if it isn't a compiled
    Coconut file whose Coconut source can be found."""
    if not compiled_path.endswith(".py"):
        return None
    source_path = get_compiled_file_source(compiled_path, read_header_lines(compiled_path))
    if source_path and os.path.isfile(source_path):
        return source_path
    return None


def get_compiled_line_map(compiled_code):
    """Map each line number of the given compiled Coconut code that ends in a comment giving the line of the Coconut
    source it came from to that line of the Coconut source."""
    line_map = {}
    for i, line in enumerate(compiled_code.splitlines()):
        match = line_number_comment_regex.search(line)
        if match is None:
            match = keep_lines_comment_regex.search(line)
        if match is not None:
            line_map[i + 1] = int(match.group(1))
    return line_map


def has_code_without_line_numbers(compiled_code, line_map):
    """Whether the given compiled Coconut code (with the given line map) has code that doesn't say what line of the Coconut
    source it came from, i.e. whether it was compiled with --no-line-numbers (and without --keep-lines)."""
    if line_map:
        return False
    section_match = compiled_code_section_regex.search(compiled_code)
    if section_match is not None:
        compiled_code = compiled_code[section_match.end():]
    for line in compiled_code.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return True
    return False


def compiled_file_candidates(source_path):
    """Get the places that the compiled file for the given Coconut source file usually is: next to it, or where automatic
    compilation puts it (in the __coconut_cache__ directory next to it, or in the one in the directory of the package it's in)."""
    source_dir, source_name = os.path.split(os.path.abspath(source_path))
    compiled_name = os.path.splitext(source_name)[0] + ".py"
    candidates = [os.path.join(source_dir, compiled_name)]
    package_dir, rel_dir = source_dir, ""
    while True:
        candidates.append(os.path.join(package_dir, auto_compilation_dir_name, rel_dir, compiled_name))
        parent_dir, dir_name = os.path.split(package_dir)
        if not dir_name or parent_dir == package_dir:
            break
        package_dir, rel_dir = parent_dir, os.path.join(dir_name, rel_dir)
    return candidates


def get_config_option(config, option_name, default=None):
    """Get the given coverage.py config option (or default if it isn't set, or this version of coverage.py doesn't have it)."""
    try:
        value = config.get_option(option_name)
    except Exception:  # (coverage.py raises ConfigError for options it doesn't have)
        return default
    return default if value is None else value


def get_package_dirs(package):
    """Get the directories that the given package's modules are in (or [] if it can't be found), without importing it."""
    modules_before = set(sys.modules)
    try:
        from importlib.util import find_spec
        spec = find_spec(package)
    except Exception:  # (finding a subpackage imports its parents, which can fail)
        spec = None
    finally:
        # (like coverage.py, undo importing the parents of a subpackage, so that they're measured when they're imported later)
        for module_name in set(sys.modules) - modules_before:
            del sys.modules[module_name]
    if spec is None:
        return []
    return list(spec.submodule_search_locations or ())


def get_source_dirs(config):
    """Get the directories that coverage.py looks for source files in, given its source, source_pkgs, and source_dirs options
    (like coverage.py, an entry in source that isn't a directory is a package, and one with wildcards is expanded first)."""
    source_dirs = list(get_config_option(config, "run:source_dirs", ()))
    packages = list(get_config_option(config, "run:source_pkgs", ()))
    for source in get_config_option(config, "run:source", ()):
        if any(char in source for char in "*?["):
            try:
                matches = sorted(glob.glob(source, recursive=True))
            except TypeError:  # (Python 2)
                matches = sorted(glob.glob(source))
        else:
            matches = [source]
        for match in matches:
            if os.path.isdir(match):
                source_dirs.append(match)
            else:
                packages.append(match)
    for package in packages:
        source_dirs.extend(get_package_dirs(package))
    return source_dirs


def get_token_class(token_type):
    """Get the class that coverage.py's HTML report highlights the given type of Pygments token with."""
    if token_type is None:
        return "txt"
    from pygments import token
    for pygments_type, token_class in (
        (token.Comment, "com"),
        (token.String, "str"),
        (token.Number, "num"),
        (token.Keyword, "key"),
        (token.Name, "nam"),
        (token.Operator, "op"),
        (token.Punctuation, "op"),
    ):
        if token_type in pygments_type:
            return token_class
    return "txt"


def compile_coconut_source(source_code):
    """Compile the given Coconut source code (with the comments giving the line each line came from)."""
    from coconut.compiler import Compiler
    from coconut.terminal import logger
    with logger.collect_warnings():
        return Compiler(target="sys").parse_sys(source_code)


# -----------------------------------------------------------------------------------------------------------------------
# PLUGIN:
# -----------------------------------------------------------------------------------------------------------------------


class CoconutFileTracer(coverage.FileTracer):
    """Counts the lines of a compiled Coconut file that run as the lines of its Coconut source that they came from."""

    def __init__(self, compiled_path, source_path, line_map=None):
        self.compiled_path = compiled_path
        self.source_path = source_path
        self.line_map = line_map

    def source_filename(self):
        """The Coconut source file to record the lines that run in."""
        return self.source_path

    def line_number_range(self, frame):
        """Get the line of the Coconut source that the line that the given frame is running came from (or -1 if there isn't one,
        e.g. in Coconut's header, which tells coverage not to record anything)."""
        line_map = self.line_map
        if line_map is None:
            try:
                line_map = get_compiled_line_map(read_text(self.compiled_path))
            except (IOError, OSError):
                line_map = {}
            self.line_map = line_map
        source_ln = line_map.get(frame.f_lineno, -1)
        return source_ln, source_ln


class CoconutFileReporter(coverage.FileReporter):
    """Reports which lines of a Coconut source file can run, using the compiled code it was compiled into."""

    def __init__(self, filename, plugin):
        coverage.FileReporter.__init__(self, filename)
        self.plugin = plugin
        self._analysis = None

    def source(self):
        """The Coconut source code."""
        return read_text(self.filename)

    def analyze(self):
        """Work out (the lines that can run, the lines that are excluded, what line each line of the statements that span
        multiple lines should count as) in the Coconut source, from the compiled code."""
        if self._analysis is not None:
            return self._analysis
        compiled_code = self.plugin.get_compiled_code(self.filename)
        statements = set()
        excluded = set()
        translations = {}
        if compiled_code is not None:
            line_map = get_compiled_line_map(compiled_code)
            parser = PythonParser(text=compiled_code, exclude=self.plugin.exclude_regex)
            parser.parse_source()
            for compiled_ln in parser.statements:
                if compiled_ln in line_map:
                    statements.add(line_map[compiled_ln])
            for compiled_ln in parser.excluded:
                if compiled_ln in line_map and line_map[compiled_ln] not in statements:
                    excluded.add(line_map[compiled_ln])
            # (lines of a statement that spans multiple lines count as its first line)
            for compiled_ln, source_ln in line_map.items():
                if source_ln not in statements and source_ln not in excluded:
                    first_ln = line_map.get(parser.first_line(compiled_ln))
                    if first_ln is not None and first_ln in statements:
                        translations.setdefault(source_ln, first_ln)
        self._analysis = (statements, excluded, translations)
        return self._analysis

    def lines(self):
        """The lines of the Coconut source that can run."""
        return self.analyze()[0]

    def excluded_lines(self):
        """The lines of the Coconut source that are excluded from coverage."""
        return self.analyze()[1]

    def translate_lines(self, lines):
        """Count lines of statements that span multiple lines as their first line."""
        translations = self.analyze()[2]
        return set(translations.get(ln, ln) for ln in lines)

    def source_token_lines(self):
        """Split the Coconut source into the tokens on each line, for coverage.py's HTML report to highlight."""
        source = self.source()
        try:
            from coconut.highlighter import CoconutLexer
            tokens = list(CoconutLexer(stripnl=False).get_tokens(source))
        except Exception:
            tokens = [(None, source)]
        line_tokens = []
        num_lines = 0
        for token_type, text in tokens:
            token_class = get_token_class(token_type)
            for i, part in enumerate(text.split("\n")):
                if i:
                    yield line_tokens
                    line_tokens = []
                    num_lines += 1
                if part:
                    line_tokens.append(("ws" if not part.strip() else token_class, part))
        # (the report expects exactly one list of tokens for each line of the source)
        if line_tokens:
            yield line_tokens
            num_lines += 1
        while num_lines < len(source.splitlines()):
            yield []
            num_lines += 1


class CoconutCoveragePlugin(coverage.CoveragePlugin):
    """A coverage.py plugin that measures and reports coverage of compiled Coconut code in terms of its Coconut source."""

    def __init__(self):
        self.exclude_regex = None
        self.disabled_warnings = set()
        # Coconut source file -> the compiled file it ran as (in this process)
        self.compiled_paths = {}

    def configure(self, config):
        """Set up coverage to work with this plugin."""
        # (only coverage.py's C tracer supports plugins, but on Python 3.14+ it uses sys.monitoring instead by default)
        try:
            core = config.get_option("run:core")
        except Exception:  # (older versions of coverage.py don't have the core option, or use sys.monitoring)
            core = False
        if core is None:
            config.set_option("run:core", "ctrace")
        exclude = list(get_config_option(config, "report:exclude_lines", ())) + list(get_config_option(config, "report:exclude_also", ()))
        self.exclude_regex = join_regex(exclude) if exclude else None
        self.disabled_warnings = set(get_config_option(config, "run:disable_warnings", ()))
        # since coverage.py records the lines that run in compiled files as lines of their Coconut source, compiled files that
        #  are in the source directories would otherwise be reported as never having run, as would Coconut's header module
        omit = list(get_config_option(config, "run:omit", ()))
        omit.append(os.path.join("*", header_module_name))
        omit.append(os.path.join("*", auto_compilation_dir_name, "*"))
        #  (including ones that haven't been compiled yet, since e.g. Coconut's pytest plugin compiles files next to their source
        #  while the tests run)
        for source_dir in get_source_dirs(config):
            for source_path in self.find_executable_files(source_dir):
                omit.append(compiled_file_candidates(source_path)[0])
        config.set_option("run:omit", omit)

    def file_tracer(self, filename):
        """Measure compiled Coconut files whose Coconut source can be found in terms of that source."""
        source_path = get_coconut_source_path(filename)
        if source_path is None:
            return None
        try:
            compiled_code = read_text(filename)
        except (IOError, OSError):
            return None
        line_map = get_compiled_line_map(compiled_code)
        # (files compiled with --no-line-numbers don't say what lines of their Coconut source each line came from, so they're
        #  measured as Python instead)
        if has_code_without_line_numbers(compiled_code, line_map):
            if no_line_numbers_warning_slug not in self.disabled_warnings:
                warnings.warn(
                    "{compiled} was compiled from {source} with --no-line-numbers, so its coverage is measured as Python rather than"
                    " in terms of its Coconut source; recompile it without --no-line-numbers to measure it in terms of its Coconut"
                    " source ({slug})".format(compiled=filename, source=source_path, slug=no_line_numbers_warning_slug),
                    CoverageWarning,
                )
            return None
        self.compiled_paths[os.path.normcase(os.path.realpath(source_path))] = filename
        return CoconutFileTracer(filename, source_path, line_map)

    def file_reporter(self, filename):
        """Report on a Coconut source file."""
        return CoconutFileReporter(filename, self)

    def find_executable_files(self, src_dir):
        """Find the Coconut source files in the given directory, so ones that never run are reported too (except ones compiled
        next to themselves with --no-line-numbers, whose compiled files are measured and reported as Python instead)."""
        if not os.path.isdir(src_dir):
            return
        for dirpath, dirnames, filenames in os.walk(src_dir):
            dirnames[:] = [name for name in dirnames if not name.startswith(".") and name != auto_compilation_dir_name]
            for filename in filenames:
                if filename.endswith(coconut_source_exts):
                    source_path = os.path.join(dirpath, filename)
                    if not self.compiled_next_to_without_line_numbers(source_path):
                        yield source_path

    def compiled_next_to_without_line_numbers(self, source_path):
        """Whether the given Coconut source file was compiled with --no-line-numbers into the compiled file next to it."""
        compiled_path = compiled_file_candidates(source_path)[0]
        if not os.path.isfile(compiled_path):
            return False
        compiled_source = get_coconut_source_path(compiled_path)
        if compiled_source is None or not same_path(compiled_source, source_path):
            return False
        try:
            compiled_code = read_text(compiled_path)
        except (IOError, OSError):
            return False
        return has_code_without_line_numbers(compiled_code, get_compiled_line_map(compiled_code))

    def get_compiled_code(self, source_path):
        """Get the compiled code for the given Coconut source file: the compiled file that it ran as, or the one where compiled
        files usually are, or else the result of compiling it (or None if it can't be compiled)."""
        compiled_paths = []
        ran_as = self.compiled_paths.get(os.path.normcase(os.path.realpath(source_path)))
        if ran_as is not None:
            compiled_paths.append(ran_as)
        compiled_paths.extend(compiled_file_candidates(source_path))
        for compiled_path in compiled_paths:
            if os.path.isfile(compiled_path):
                compiled_source = get_coconut_source_path(compiled_path)
                if compiled_source is not None and same_path(compiled_source, source_path):
                    return read_text(compiled_path)
        try:
            return compile_coconut_source(read_text(source_path))
        except Exception:
            return None

    def sys_info(self):
        """Information about this plugin for coverage debug sys."""
        return [("coconut_version", VERSION_STR)]


def coverage_init(reg, options):
    """Register the Coconut coverage plugin (called by coverage.py)."""
    plugin = CoconutCoveragePlugin()
    reg.add_file_tracer(plugin)
    reg.add_configurer(plugin)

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
import ast
import glob
import warnings
from collections import defaultdict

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


def without_header(compiled_code):
    """Replace Coconut's header at the start of the given compiled Coconut code with blank lines, so that analyzing the compiled
    code doesn't analyze the header too, without changing the line numbers of the rest of it."""
    section_match = compiled_code_section_regex.search(compiled_code)
    if section_match is None:
        return compiled_code
    return "\n" * compiled_code.count("\n", 0, section_match.start()) + compiled_code[section_match.start():]


def is_constant(node, value):
    """Whether the given expression is the given constant (True, False, or None)."""
    return (
        type(node).__name__ in ("Constant", "NameConstant") and node.value is value
        or isinstance(node, ast.Name) and node.id == repr(value)
    )


def get_constant_test(test, names_set_to_true=()):
    """Get whether the given test of an if statement is always true or always false when the compiled code runs (or None if it
    could be either), given the names that were just set to True before it. Literal constants are handled by coverage.py
    itself, so this is for TYPE_CHECKING, which is always false, and the names that Coconut's pattern-matching code sets to
    True right before testing them (for patterns that always match)."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        operand_value = get_constant_test(test.operand, names_set_to_true)
        return None if operand_value is None else not operand_value
    if (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Is)
        and is_constant(test.comparators[0], True)
    ):
        test = test.left
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING" or isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return False
    if isinstance(test, ast.Name) and test.id in names_set_to_true:
        return True
    return None


case_check_var_prefix = "_coconut_case_match_check_"


def is_no_case_matched_check(test):
    """Get whether the given test of an if statement is the test that Coconut's pattern-matching code does of whether no
    earlier case matched, before each case after the first (and after the last case, for type checkers)."""
    return (
        isinstance(test, ast.Compare)
        and isinstance(test.left, ast.Name)
        and test.left.id.startswith(case_check_var_prefix)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Is)
        and is_constant(test.comparators[0], False)
    )


def is_runtime_noop(node):
    """Get whether the given statement never does anything when the compiled code runs: an if on TYPE_CHECKING without an
    else, or an if of whether no case matched with only those in it, which Coconut's pattern-matching code adds after the
    last case for type checkers to check that the cases are exhaustive."""
    if not isinstance(node, ast.If) or node.orelse:
        return False
    if get_constant_test(node.test) is False:
        return True
    return is_no_case_matched_check(node.test) and all(is_runtime_noop(stmt) for stmt in node.body)


def is_coconut_name(expr):
    """Get whether the given expression is (a call or attribute of) one of Coconut's own names, which only Coconut's
    generated code uses."""
    while isinstance(expr, (ast.Call, ast.Attribute)):
        expr = expr.func if isinstance(expr, ast.Call) else expr.value
    return isinstance(expr, ast.Name) and expr.id.startswith("_coconut")


def get_generated_raises(tree):
    """Get the raise statements in the given code that Coconut generates: those that raise one of Coconut's own names, e.g.
    for the MatchError that a destructuring assignment raises when its pattern doesn't match, and those that reraise the
    exceptions that Coconut's own except clauses catch, e.g. those of the functions that view patterns call."""
    generated_raises = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise) and is_coconut_name(getattr(node, "exc", getattr(node, "type", None))):
            generated_raises.add(node)
        elif isinstance(node, ast.ExceptHandler):
            name = node.name.id if isinstance(node.name, ast.Name) else node.name
            if is_coconut_name(node.type) or name is not None and name.startswith("_coconut"):
                for handler_node in walk_function_body(node):
                    if isinstance(handler_node, ast.Raise) and getattr(handler_node, "exc", getattr(handler_node, "type", None)) is None:
                        generated_raises.add(handler_node)
    return generated_raises


def get_statement_line(node):
    """Get the line that coverage.py counts the given statement as being on (before normalizing it to the first line of the
    statement): the line of its first decorator, if it has any."""
    decorators = getattr(node, "decorator_list", None)
    return decorators[0].lineno if decorators else node.lineno


def get_last_line(node):
    """Get the last line of the given statement."""
    end_lineno = getattr(node, "end_lineno", None)
    if end_lineno is not None:
        return end_lineno
    return max(getattr(child, "lineno", node.lineno) for child in ast.walk(node))


def get_statement_blocks(node):
    """Get the lists of statements directly in the given node."""
    for field in ("body", "orelse", "finalbody"):
        block = getattr(node, field, None)
        if isinstance(block, list):
            yield block


def walk_function_body(func_node):
    """Iterate over the nodes in the body of the given function, except for those in functions and classes defined in it."""
    to_visit = list(func_node.body)
    while to_visit:
        node = to_visit.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            to_visit.extend(ast.iter_child_nodes(node))


tre_check_var_prefix = "_coconut_tre_check_"


def get_source_arcs(compiled_code, line_map, parser, source_lines):
    """Map the arcs between lines of the given compiled Coconut code that can run (as found by the given PythonParser of it)
    to arcs between the lines of its Coconut source that they came from (given by line_map). Arcs to negative line numbers
    are exits from the function, class, or module that starts on the negated line of the compiled code, which is the line that
    coverage.py records them as exiting from when the compiled code runs. Returns (the arcs, descriptions of what each exit is,
    to describe the arcs that didn't run, the arcs that the arcs that coverage.py records running count as instead)."""
    first_line = parser.first_line
    successors = defaultdict(set)
    for start, end in parser.arcs():
        successors[start].add(end)

    exit_actions = {-1: "exit the module"}
    dropped_exits = set()
    # lines of the compiled code that never run, e.g. in an if on TYPE_CHECKING, whose arcs are left out
    dead_lines = set()
    # lines of the compiled code that coverage.py's records skip over, rather than counting as lines of the Coconut source
    skipped_lines = set(parser.excluded)
    # the lines of continue statements that tail recursion elimination adds -> the exits of their functions
    tre_continues = {}
    tree = ast.parse(without_header(compiled_code))

    # (an if right after setting what it tests to True, as Coconut's pattern-matching code does for patterns that always
    #  match, always runs its body, as an if on TYPE_CHECKING never does)
    names_set_to_true_before = {}
    statements_on_line = defaultdict(int)
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt):
            statements_on_line[node.lineno] += 1
        for block in get_statement_blocks(node):
            for stmt, next_stmt in zip(block, block[1:]):
                if (
                    isinstance(next_stmt, ast.If)
                    and isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and is_constant(stmt.value, True)
                ):
                    names_set_to_true_before[next_stmt] = (stmt.targets[0].id,)
    generated_raises = get_generated_raises(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            if is_runtime_noop(node):
                skipped_lines.add(first_line(node.lineno))
            # (skipping a case because an earlier case already matched isn't a branch of the case, since it's how the earlier
            #  case ends, which is only possible if the earlier case's body doesn't always return, so it's left out)
            if is_no_case_matched_check(node.test):
                test_value = True
            else:
                test_value = get_constant_test(node.test, names_set_to_true_before.get(node, ()))
            if test_value is not None:
                if_line = first_line(node.lineno)
                body_line = first_line(get_statement_line(node.body[0]))
                if test_value:
                    successors[if_line] = set([body_line])
                else:
                    successors[if_line].discard(body_line)
                    # (e.g. the cases of the match statements that Coconut's pattern-matching code shows type checkers, which
                    #  would otherwise go from the line they come from to the next one, but aren't statements)
                    for body_node in node.body:
                        for dead_node in ast.walk(body_node):
                            dead_ln = getattr(dead_node, "lineno", None)
                            if dead_ln is None:
                                dead_ln = getattr(getattr(dead_node, "pattern", None), "lineno", None)
                            if dead_ln is not None and first_line(dead_ln) != if_line:
                                dead_lines.add(first_line(dead_ln))

        # (the exceptions that Coconut's generated code raises, e.g. when a destructuring assignment's pattern doesn't match,
        #  are left out of branch coverage like the exceptions that Python's own statements can raise)
        elif isinstance(node, ast.Raise) and node in generated_raises and statements_on_line[node.lineno] == 1:
            successors[first_line(node.lineno)] = set()

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start_line = get_statement_line(node)
            exit_line = first_line(-start_line)
            is_function = not isinstance(node, ast.ClassDef)
            if not is_function:
                exit_actions[exit_line] = "exit class {name!r}".format(name=str(node.name))
            elif not node.name.startswith("_coconut"):
                exit_actions[exit_line] = "return from function {name!r}".format(name=str(node.name))
            # (its decorators run outside of it, so they don't count, e.g. a decorated one-line function still comes from one line)
            node_source_lines = set(line_map[ln] for ln in range(node.lineno, get_last_line(node) + 1) if ln in line_map)

            # (functions and classes that come from a single line of Coconut code are left out of branch coverage, like
            #  lambdas, unless they're functions defined (by name) on that line, as coverage.py does for Python code, since
            #  otherwise e.g. every method that a data type generates would count as a branch of the line it's defined on)
            if len(node_source_lines) == 1:
                source_ln, = node_source_lines
                source_line = source_lines[source_ln - 1] if 0 < source_ln <= len(source_lines) else ""
                if not (is_function and re.search(r"(?<!\w)" + re.escape(node.name) + r"(?!\w)", source_line)):
                    dropped_exits.add(exit_line)

            elif is_function:
                # (the code that Coconut adds to the body of a function that comes from multiple lines of Coconut code that goes
                #  with the function's first line, e.g. for pattern-matching its arguments or for tail recursion elimination,
                #  isn't part of how its body runs, so it's skipped over, which also keeps it from making that line a branch)
                def_source_ln = line_map.get(node.lineno)
                for body_node in walk_function_body(node):
                    body_ln = getattr(body_node, "lineno", None)
                    if isinstance(body_node, ast.stmt) and body_ln is not None and line_map.get(body_ln) == def_source_ln:
                        skipped_lines.add(first_line(get_statement_line(body_node)))
                    # (tail recursion elimination turns a tail call into a continue, which counts as returning from the function)
                    if (
                        isinstance(body_node, ast.If)
                        and isinstance(body_node.test, ast.Name)
                        and body_node.test.id.startswith(tre_check_var_prefix)
                    ):
                        for if_body_node in body_node.body:
                            if isinstance(if_body_node, ast.Continue):
                                tre_continues[first_line(if_body_node.lineno)] = exit_line

    def get_source_line(compiled_ln):
        """Get the line of the Coconut source that the given line of the compiled code counts as (or None if it's skipped over,
        e.g. if it's in Coconut's header or excluded)."""
        if compiled_ln < 0:
            return compiled_ln
        if compiled_ln in skipped_lines:
            return None
        return line_map.get(compiled_ln)

    def get_source_ends(start):
        """Get the lines of the Coconut source that the given line of the compiled code can go to next."""
        source_ends = set()
        seen = set()
        to_visit = list(successors.get(start, ()))
        while to_visit:
            end = to_visit.pop()
            if end in seen:
                continue
            seen.add(end)
            source_end = get_source_line(end)
            if source_end is None:
                to_visit.extend(successors.get(end, ()))
            else:
                source_ends.add(source_end)
        return source_ends

    arc_translations = {}
    for continue_line, exit_line in tre_continues.items():
        source_start = get_source_line(continue_line)
        if source_start is not None:
            for source_end in get_source_ends(continue_line):
                arc_translations[source_start, source_end] = (source_start, exit_line)
        successors[continue_line] = set([exit_line])

    source_arcs = set()
    for start in list(successors):
        if start in dead_lines:
            continue
        source_start = get_source_line(start)
        if source_start is None:
            continue
        for source_end in get_source_ends(start):
            if (
                source_end != source_start
                and source_start not in dropped_exits
                and source_end not in dropped_exits
                and not (source_start < 0 and source_end < 0)
            ):
                source_arcs.add((source_start, source_end))
    return source_arcs, exit_actions, arc_translations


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
        self._compiled = None
        self._arc_analysis = None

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
            parser = PythonParser(text=without_header(compiled_code), exclude=self.plugin.exclude_regex)
            parser.parse_source()
            self._compiled = (compiled_code, line_map, parser)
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

    def analyze_arcs(self):
        """Work out (the arcs between lines of the Coconut source that can run, descriptions of the exits that arcs to negative
        line numbers jump to, the arcs that recorded arcs count as instead) from the compiled code, for branch coverage."""
        if self._arc_analysis is not None:
            return self._arc_analysis
        self.analyze()
        if self._compiled is None:
            self._arc_analysis = (set(), {}, {})
        else:
            compiled_code, line_map, parser = self._compiled
            self._arc_analysis = get_source_arcs(compiled_code, line_map, parser, self.source().splitlines())
        return self._arc_analysis

    def arcs(self):
        """The arcs between lines of the Coconut source that can run."""
        return self.analyze_arcs()[0]

    def exit_counts(self):
        """How many lines (or exits) each line of the Coconut source can go to next (so lines with more than one are branches)."""
        excluded = self.excluded_lines()
        exit_counts = defaultdict(int)
        for start, end in self.arcs():
            if start > 0 and start not in excluded and end not in excluded:
                exit_counts[start] += 1
        return exit_counts

    def no_branch_lines(self):
        """The lines of the Coconut source that comments like # pragma: no branch excuse from branch coverage."""
        if self.plugin.partial_regex is None:
            return set()
        translations = self.analyze()[2]
        return set(
            translations.get(i + 1, i + 1)
            for i, line in enumerate(self.source().splitlines())
            if re.search(self.plugin.partial_regex, line)
        )

    def translate_arcs(self, arcs):
        """Count the lines of statements that span multiple lines as their first line in the arcs that ran."""
        translations = self.analyze()[2]
        possible_arcs, _, arc_translations = self.analyze_arcs()
        line_map = self._compiled[1] if self._compiled is not None else {}
        translated_arcs = set()
        for start, end in arcs:
            source_start, source_end = translations.get(start, start), translations.get(end, end)
            # (e.g. the jumps back to the start of a function that tail recursion elimination does count as returning from it)
            source_start, source_end = arc_translations.get((source_start, source_end), (source_start, source_end))
            # (when a generator or coroutine resumes, coverage.py records it as resuming from the line of the compiled code
            #  that it resumed at, rather than the line of the Coconut source that that line came from)
            if (source_start, source_end) not in possible_arcs and start in line_map:
                resumed_from = translations.get(line_map[start], line_map[start])
                if (resumed_from, source_end) in possible_arcs:
                    source_start = resumed_from
            translated_arcs.add((source_start, source_end))
        return translated_arcs

    def arc_description(self, start, end):
        """Describe what the given arc does."""
        if end < 0:
            return self.analyze_arcs()[1].get(end, "jump to the function exit")
        return "jump to line {end}".format(end=end)

    def missing_arc_description(self, start, end, executed_arcs=None):
        """Describe the given arc that didn't run."""
        return "line {start} didn't {action}".format(start=start, action=self.arc_description(start, end))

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
        self.partial_regex = None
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
        partial = (
            list(get_config_option(config, "report:partial_branches", ()))
            + list(get_config_option(config, "report:partial_also", ()))
            + list(get_config_option(config, "report:partial_branches_always", ()))
        )
        self.partial_regex = join_regex(partial) if partial else None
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

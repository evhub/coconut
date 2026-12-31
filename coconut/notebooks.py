#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Finding the Coconut code in Jupyter notebooks (for the formatter and the language server).

A cell has Coconut code in it if its notebook uses the Coconut kernel or if it starts with %%coconut. What's in
such a cell that isn't Coconut (%magics, !commands, and obj? help lines, which IPython replaces before Coconut ever
sees the code) is masked with something that is while the cell is being formatted.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import json

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# the %%cell magics whose cells are run the way that any other cell in the notebook is
transparent_cell_magics = ("time", "timeit", "capture", "prun", "debug")

cell_magic_regex = re.compile(r"%%(\w+)(?!\w*\?)")
# a line that starts with one of the characters that IPython has a use for there, which no line of Coconut can
escaped_line_regex = re.compile(r"\s*([%!?,;/])")
# a line that asks for help, as in 'obj.attr?' or 'x = obj??'
help_line_regex = re.compile(r"\s*(?:[^\W\d]\w*\s*=\s*)?%{0,2}(?!\d)[\w*]+(?:\.(?!\d)[\w*]+|\[-?[0-9]+\])*\?\??\s*$", re.U)
# the assignment of what a magic or a command gives, up to the magic or command
magic_assign_regex = re.compile(r"\s*(?:[\w\s.,*:]|\[[^\[\]=]*\])+=\s*(?=!(?!=)|%\s*[^\W\d])", re.U)

# what matters for where strings, comments, and brackets start and end
special_char_regex = re.compile(r"'''|\"\"\"|['\"#()\[\]{}]|\\$")
closing_brackets = {"(": ")", "[": "]", "{": "}"}

# custom operators being declared, as in 'operator <op>', and imported, as in 'from <module> import operator <op>' (which can have a '\'
#  in them, but not at the end, where it continues the line)
operator_regex = re.compile(r"^:?operator[ \t]+((?!=)(?:[^\s,;()\\#]|\\(?=[^\s,;()#]))+)[ \t]*(?:#.*)?$", re.M)
from_import_regex = re.compile(r"^(?:lazy[ \t]+)?from\b[^\n;#]*?[\s.]import\b(?:[ \t]|\\\n)*(\([^)]*\)?|(?:[^\n;#\\]|\\\n?)*)", re.M)
imported_operator_regex = re.compile(r"(?<![\w.]):?operator[ \t]+(?!as\b)((?:[^\s,;()\\#]|\\(?=[^\s,;()#]))+)")

json_token_regex = re.compile(r'([{}\[\],:])|("[^"\\]*(?:\\.[^"\\]*)*")|([^\s{}\[\],:"]+)', re.S)
json_string_regex = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"', re.S)
# a character that's written with an escape in JSON (two of which make up a single character past U+FFFF)
json_escape_regex = re.compile(r"\\u[dD][89abAB][0-9a-fA-F]{2}\\u[dD][c-fC-F][0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\.")
json_escaped_chars_regex = re.compile(r'[\x00-\x1f"\\]')

# -----------------------------------------------------------------------------------------------------------------------
# CELLS:
# -----------------------------------------------------------------------------------------------------------------------


def code_starts_at(source, is_coconut):
    """The index of the line that the Coconut code in a cell starts at, which comes after any %%cell magics, or None if it doesn't
    have any. is_coconut is whether the kernel that the cell is for is Coconut's, rather than e.g. Python's."""
    lines = source.split("\n")
    start = 0
    # (IPython ignores the blank lines at the start of a cell)
    while start < len(lines) - 1 and not lines[start].strip():
        start += 1
    if not lines[start].startswith("%%"):
        return 0 if is_coconut else None
    while start < len(lines):
        magic = cell_magic_regex.match(lines[start])
        if magic is None:
            break
        if magic.group(1) == "coconut":
            is_coconut = True
        elif magic.group(1) not in transparent_cell_magics:
            return None
        start += 1
    return start if is_coconut else None


class LineScanner(object):
    """Keeps track of the strings and brackets that are open, and so of where statements start, going through lines of code."""

    def __init__(self):
        self.closers = []  # what closes each bracket that's open
        self.quote = None  # what ends the string that's open
        self.continued = False  # whether the last line ends in a backslash

    @property
    def in_statement(self):
        """Whether the next line is part of a statement that starts before it."""
        return bool(self.closers or self.quote or self.continued)

    def scan(self, line):
        """Go through the next line."""
        self.continued = False
        i = 0
        while i < len(line):
            if self.quote is not None:
                char = line[i]
                if char == "\\":
                    i += 2
                elif line.startswith(self.quote, i):
                    i += len(self.quote)
                    self.quote = None
                else:
                    i += 1
                continue
            match = special_char_regex.search(line, i)
            if match is None:
                break
            found = match.group(0)
            i = match.end()
            if found == "#":
                break
            elif found == "\\":
                self.continued = True
            elif found[0] in "'\"":
                self.quote = found
            elif found in closing_brackets:
                self.closers.append(closing_brackets[found])
            elif self.closers and self.closers[-1] == found:
                self.closers.pop()
        if self.quote is not None and len(self.quote) == 1 and not line.endswith("\\"):
            self.quote = None


def find_magics(lines):
    """Find what isn't Coconut in the lines of a cell (after any %%cell magics), as (index of its line, its column, index of the last
    line that it goes on to, whether it's the value that a statement assigns rather than a whole statement)s, given in order."""
    scanner = LineScanner()
    found = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not scanner.in_statement:
            escaped = escaped_line_regex.match(line)
            assign = magic_assign_regex.match(line) if escaped is None else None
            if escaped is not None or assign is not None:
                last = i
                while lines[last].endswith("\\") and last + 1 < len(lines):
                    last += 1
                found.append((i, assign.end() if escaped is None else escaped.start(1), last, escaped is None))
                i = last + 1
                continue
            if line.rstrip().endswith("?") and help_line_regex.match(line):
                found.append((i, len(line) - len(line.lstrip()), i, False))
                i += 1
                continue
        scanner.scan(line)
        i += 1
    return found


def mask_magics(code):
    """Replace what isn't Coconut in the code of a cell with names, returning (the result, {name: what it stands for})."""
    lines = code.split("\n")
    prefix = "__magic_"
    while prefix in code:
        prefix += "_"
    masked = {}
    out = []
    copied = 0
    for first, col, last, _ in find_magics(lines):
        name = prefix + str(len(masked)) + "__"
        masked[name] = "\n".join([lines[first][col:]] + lines[first + 1:last + 1])
        out += lines[copied:first] + [lines[first][:col] + name]
        copied = last + 1
    return "\n".join(out + lines[copied:]), masked


def unmask_magics(code, masked):
    """Undo mask_magics, returning None if what it replaced isn't all there exactly once."""
    if not masked:
        return code
    names = re.compile("|".join(re.escape(name) for name in masked))
    if sorted(names.findall(code)) != sorted(masked):
        return None
    return names.sub(lambda match: masked[match.group(0)], code)


def operators_in(code):
    """The custom operators that the code of a cell declares or imports."""
    if "operator" not in code:
        return []
    from coconut.formatter import mask_literals
    code = mask_literals(mask_magics(code)[0])
    found = operator_regex.findall(code)
    for names in from_import_regex.findall(code):
        found += imported_operator_regex.findall(names)
    return found


def format_cell(source, format_code, start=0, operators=(), line_ranges=None):
    """Format the source of a cell whose Coconut code starts at the line with index start (see code_starts_at), using a format_code
    that works like coconut.api.format_code.

    operators are the custom operators that the cells before it declare or import. If line_ranges is given, only the statements on
    those lines are formatted. As in Black and Ruff, there's no newline at the end of the result."""
    # (not at the top, since the language server has to be able to import this file even if the compiler can't be loaded)
    from coconut.exceptions import CoconutException, CoconutSyntaxError
    if "\r\n" in source:
        with_lf = source.replace("\r\n", "\n")
        formatted = format_cell(with_lf, format_code, start, operators, line_ranges)
        return source if formatted == with_lf else formatted.replace("\n", "\r\n")
    lines = source.split("\n")
    code, masked = mask_magics("\n".join(lines[start:]))
    if not code.strip():
        return "\n".join(lines[:start])
    if line_ranges is None:
        # (IPython lets all of a cell be indented, going by its first line)
        indent = re.match(r"\n*([ \t]*)", code).group(1)
        code = "\n".join(line[len(indent):] if line.startswith(indent) else line for line in code.split("\n"))
    own_operators = operators_in(code)
    prelude = ""
    for op in operators:
        if op not in own_operators:
            declaration = "operator " + op + "\n"
            try:
                format_code(declaration)
            except CoconutException:
                # (one that can't be an operator is only an error in the cell that declares it)
                continue
            prelude += declaration
    # the line of the cell (counting from 1) that each line of what's formatted is, with a magic that goes on for several lines only on one
    lns = list(range(start + 1, len(lines) + 1))
    for first, _, last, _ in reversed(find_magics(lines[start:])):
        del lns[first + 1:last + 1]
    lns = [None] * prelude.count("\n") + lns
    kwargs = {}
    if line_ranges is not None:
        kwargs["line_ranges"] = [(i + 1, i + 1) for i, ln in enumerate(lns) if ln is not None and any(first <= ln <= last for first, last in line_ranges)]
    try:
        formatted = format_code(prelude + code, **kwargs)
    except CoconutSyntaxError as err:
        message, shown_source, point, ln = err.args[:4]
        if ln is not None and ln <= len(lns):
            err.args = (message, shown_source, point, lns[ln - 1]) + err.args[4:]
        raise
    if not formatted.startswith(prelude):
        return source
    formatted = formatted[len(prelude):]
    if line_ranges is None:
        formatted = formatted.strip("\n")
    else:
        if not code.startswith("\n"):
            formatted = formatted.lstrip("\n")
        formatted = formatted.rstrip("\n") + code[len(code.rstrip("\n")):]
    formatted = unmask_magics(formatted, masked)
    if formatted is None:
        return source
    return "\n".join(lines[:start] + [formatted])


# -----------------------------------------------------------------------------------------------------------------------
# NOTEBOOK FILES:
# -----------------------------------------------------------------------------------------------------------------------


class InvalidNotebook(ValueError):
    """Raised for a file that's supposed to be a notebook but isn't."""


def get_dict(obj, *keys):
    """Get the dictionary at the given keys in the given JSON, or an empty one if there isn't one there."""
    for key in keys:
        obj = obj.get(key) if isinstance(obj, dict) else None
    return obj if isinstance(obj, dict) else {}


def notebook_language(metadata):
    """The language of a notebook, going by its metadata, or None if it doesn't say."""
    kernelspec = get_dict(metadata, "kernelspec")
    language = kernelspec.get("language") or get_dict(metadata, "language_info").get("name")
    # (some tools only write the name of the kernel)
    if language is None and str(kernelspec.get("name")).startswith("coconut"):
        language = "coconut"
    return str(language).lower() if language else None


class Notebook(object):
    """A notebook file, whose cells can be changed without changing how anything else in it is written."""

    def __init__(self, text):
        self.text = text
        # (a byte order mark isn't valid JSON, but is read by what reads files as utf-8-sig)
        try:
            contents = json.loads(text.lstrip("\ufeff"))
        except ValueError as err:
            raise InvalidNotebook("it isn't valid JSON: " + str(err))
        cells = contents.get("cells") if isinstance(contents, dict) else None
        # (notebooks from before Jupyter have them in worksheets instead)
        self.cells = cells if isinstance(cells, list) else []
        self.is_coconut = notebook_language(get_dict(contents, "metadata")) == "coconut"

    def code_cells(self):
        """Get (index among all of the cells, source, whether it's for the Coconut kernel rather than e.g. Python's) for each cell that has
        any code."""
        found = []
        for i, cell in enumerate(self.cells):
            if get_dict(cell).get("cell_type") != "code":
                continue
            source = cell.get("source")
            if isinstance(source, list) and all(isinstance(line, str) for line in source):
                source = "".join(source)
            if not isinstance(source, str) or not source.strip():
                continue
            # (which is where VS Code keeps the language of a cell if it isn't the notebook's)
            language = get_dict(cell, "metadata", "vscode").get("languageId")
            found.append((i, source, self.is_coconut if language is None else language == "coconut"))
        return found

    def coconut_cells(self):
        """Get (index among all of the cells, source, index of the line that the Coconut code starts at) for each cell that has any."""
        found = []
        for i, source, is_coconut in self.code_cells():
            start = code_starts_at(source, is_coconut)
            if start is not None:
                found.append((i, source, start))
        return found

    def with_sources(self, sources):
        """Get the text of the file with the sources of its cells changed, given {index: source}."""
        out = []
        copied = 0
        spans = source_spans(self.text)
        # (whether the JSON has spaces after its commas, which it doesn't always say, but it should have them after its colons too)
        has_spaces = re.match(r'\s*\{\s*"[^"]*"\s*:\s', self.text) is not None
        for i in sorted(sources):
            start, end = spans[i]
            out += [self.text[copied:start], replaced_source(self.text[start:end], sources[i], has_spaces)]
            copied = end
        return "".join(out) + self.text[copied:]


def source_spans(text):
    """Find where the source of each cell is in the text of a notebook, as {index of the cell: (start, end)}."""
    spans = {}
    # for each object or list around where we are, what's at in it (a key or an index)
    path = []
    in_object = []
    start = None

    def at_source():
        return len(path) == 3 and path[0] == "cells" and path[2] == "source"

    is_key = False
    for match in json_token_regex.finditer(text):
        char, string, _ = match.groups()
        if char == ",":
            if in_object[-1]:
                is_key = True
            else:
                path[-1] += 1
        elif char == ":":
            is_key = False
        elif is_key and string is not None:
            path[-1] = json.loads(string) if len(path) in (1, 3) else None
        elif char is not None and char in "{[":
            if at_source():
                start = match.start()
            is_key = char == "{"
            in_object.append(is_key)
            path.append(None if is_key else 0)
        else:
            if char is not None:
                path.pop()
                in_object.pop()
                is_key = False
            elif at_source():
                start = match.start()
            if at_source():
                spans[path[1]] = start, match.end()
    return spans


def replaced_source(old, new, has_spaces=True):
    """Write a new source of a cell in place of the JSON for its old one, with everything in it that's still the same written as it was."""
    strings = list(json_string_regex.finditer(old))
    lines = dict((json.loads(match.group(0)), match.group(0)) for match in strings)
    chars = {}
    for escape in json_escape_regex.findall("".join(match.group(1) for match in strings)):
        chars.setdefault(json.loads('"' + escape + '"'), escape)

    def dump(line):
        if line in lines:
            return lines[line]
        for char in set(json_escaped_chars_regex.findall(line)):
            chars.setdefault(char, json.dumps(char)[1:-1])
        # (two characters if it's one that Python 2 can have in two halves)
        escaped = re.compile("|".join(re.escape(char) for char in sorted(chars, key=len, reverse=True))) if chars else None
        return '"' + (line if escaped is None else escaped.sub(lambda match: chars[match.group(0)], line)) + '"'

    if old.startswith('"'):
        return dump(new)
    new_lines = re.findall(r"[^\n]*\n|[^\n]+", new)
    if not new_lines or not strings:
        return "[" + ", ".join(dump(line) for line in new_lines) + "]"
    before = old[:strings[0].start()]
    if len(strings) > 1:
        between = old[strings[0].end():strings[1].start()]
    else:
        between = "," + (before[1:] or (" " if has_spaces else ""))
    return before + between.join(dump(line) for line in new_lines) + old[strings[-1].end():]


def shown_cell(shown_path, i):
    """How to show the cell with the given index of a notebook. (As in Black and Ruff, these count all of its cells.)"""
    return shown_path + ":cell " + str(i + 1)


def format_notebook(text, format_code):
    """Format the Coconut code in the text of a notebook, returning (the new text, the cells that were changed as (index, old source,
    new source)s, the cells that couldn't be formatted as (index, error)s)."""
    from coconut.exceptions import CoconutSyntaxError
    changed, failed = [], []
    # (most notebooks don't have any Coconut in them, which is much faster to find out this way)
    if "coconut" not in text.lower():
        return text, changed, failed
    notebook = Notebook(text)
    operators = []
    for i, source, start in notebook.coconut_cells():
        try:
            formatted = format_cell(source, format_code, start, operators)
        except CoconutSyntaxError as err:
            failed.append((i, err))
        else:
            if formatted != source:
                changed.append((i, source, formatted))
        operators += [op for op in operators_in("\n".join(source.split("\n")[start:])) if op not in operators]
    if changed:
        text = notebook.with_sources(dict((i, formatted) for i, _, formatted in changed))
    return text, changed, failed

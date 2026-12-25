#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Jupyter notebooks in the language server.

All of the cells of a notebook are put together, in order, into one document, which is what gets compiled and
analyzed, since what one cell defines can be used in the others. Each cell's lines are in it as they are, except that
what isn't Coconut (%magics, !commands, and so on) is replaced by code that does nothing. So a position in a cell only
has to be moved by a number of lines to get the one in the document, and the other way around. There's a line of its own
before each cell and after the last one, which keeps a cell that isn't finished from changing what the next one means.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import time
from bisect import bisect_right

from coconut.lsp.compiler import SEVERITY_ERROR, make_range, undefined_name_regex
from coconut.lsp.docs import is_keyword
from coconut.notebooks import LineScanner, Notebook, code_starts_at, find_magics, operators_in

# what's on the lines between cells (the comment, which marks cells in Coconut files, keeps Coconut from warning about
#  expressions that do nothing, since a cell can end in one to show it)
SEPARATOR = "pass  # %%"
INDENTED_SEPARATOR = "if True:  # %%"

# a magic that runs the code after it, up to where that starts
RUN_MAGIC_RE = re.compile(
    r"%(?:(time)(?:\s+--[\w-]+)*|timeit(?:\s+-\w+(?:\s*\d+)?)*|prun(?:\s+-(?:[lsTD]\s*[^\s-]\S*|[rq]+))*|debug(?:\s+(?:-b|--breakpoint)[\s=]\s*\S+)*)"
    r"\s+(?=[^\s-])"
)
COMPOUND_RE = re.compile(r"(?:if|for|while|with|try|def|class|async|match|case|data|union|@)\b|@")
HELP_NAME_RE = re.compile(r"\s*([^\W\d]\w*)(?:\.[^\W\d]\w*)*(?=\?\??\s*$)", re.U)

# magics that can define anything
DEFINING_MAGIC_RE = re.compile(r"^\s*%(?:run|pylab|store|macro|load)\b", re.M)

# cells of other languages, where names from Python can only be used in {braces} or after a $
NOT_CODE_RE = re.compile(r"\s*%%(?:!|(?:bash|sh|script|cmd|html|HTML|javascript|js|latex|markdown|perl|ruby|svg|SVG|sql|sx|system|writefile|file)\b)")

# names that IPython defines
IPYTHON_NAME_RE = re.compile(r"(?:get_ipython|display|In|Out|exit|quit|_{1,3}|_i{1,3}|_[ido]h|_exit_code|_i?\d+)$")

# what linters and type checkers say about code that's fine in a notebook (or that Coconut also says, in the case of undefined names,
#  except when they're defined in another cell)
NOTEBOOK_CODES = (
    "UnusedImport",
    "reportRedeclaration", "reportUnusedImport", "reportUndefinedVariable",
    "no-redef", "name-defined", "used-before-def", "top-level-await",
)
UNBOUND_RE = re.compile(r"\"\w+\" is unbound$", re.U)
TOP_LEVEL_ASYNC_RE = re.compile(
    r"\"await\" allowed only within async function|Use of \"async\" not allowed outside of async function"
    r"|(?:\"async (?:with|for)\"|asynchronous comprehension) outside (?:of )?(?:an )?async"
)

# what a line that isn't in a block defines, as far as that's easy to tell
DEFINED_RE = re.compile(r"(?:\w+\s+)*(?:def|class|data|union)\s+(\w+)|([\w\s,*()]+?)(?::[^=]*)?=(?!=)", re.U)

LINE_REF_RE = re.compile(r"((?:on|from) line )(\d+)\b")

MAX_CELL_REPAIRS = 3


# -----------------------------------------------------------------------------------------------------------------------
# CELLS:
# -----------------------------------------------------------------------------------------------------------------------


class Cell(object):
    """A cell of a notebook (which is replaced by a new one, rather than changed, when it's edited)."""

    def __init__(self, uri, language, text, version, number=None):
        self.uri = uri
        self.language = language
        self.text = text
        self.version = version
        self.number = number  # which of all of the notebook's cells it is, counting from 1, if that's known
        self.masked = {}  # line -> (start column, end column or None) of what isn't Coconut
        source_lines = [line.rstrip("\r") for line in text.split("\n")]
        self.start = code_starts_at("\n".join(source_lines), language == "coconut")  # the line that its code starts at, if it has any
        if self.start is None:
            self.lines = [""] * len(source_lines)
            self.masked = dict((i, (0, None)) for i in range(len(source_lines)))
        else:
            self.lines = [""] * self.start + source_lines[self.start:]
            self.masked = dict((i, (0, None)) for i in range(self.start))
            for magic in find_magics(source_lines[self.start:]):
                self.mask(*magic)
        self.source_lines = source_lines

    def mask(self, first, col, last, is_value):
        """Replace something that isn't Coconut (as given by find_magics)."""
        first += self.start
        last += self.start
        line = self.lines[first]
        before, magic = line[:col], line[col:]
        runs = RUN_MAGIC_RE.match(magic)
        shown = HELP_NAME_RE.match(line)
        # (%time is the only one that gives the value of the code)
        if runs is not None and COMPOUND_RE.match(magic, runs.end()) is None and (runs.group(1) or not is_value):
            self.lines[first] = before + ("" if is_value else "pass;").ljust(runs.end()) + magic[runs.end():]
            self.masked[first] = col, col + runs.end()
            return
        if shown is not None and not is_keyword(shown.group(1)):
            self.lines[first] = shown.group(0)
            self.masked[first] = shown.end(), None
            return
        # (nothing knows what type an eval is)
        self.lines[first] = before + ('eval("")' if is_value else "pass")
        self.masked[first] = col, None
        for i in range(first + 1, last + 1):
            self.lines[i] = ""
            self.masked[i] = 0, None

    def is_masked(self, line, col):
        """Whether there's something that isn't Coconut at a position."""
        start, end = self.masked.get(line, (None, None))
        return start is not None and start <= col and (end is None or col < end)

    def masked_text(self):
        """Everything in the cell that isn't Coconut."""
        return "\n".join(self.source_lines[line][start:end] for line, (start, end) in sorted(self.masked.items()))

    def may_use(self, name):
        """Whether there's something in the cell that isn't Coconut but could be using a name."""
        text = self.masked_text()
        if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.U) is None:
            return False
        if self.start is None and not NOT_CODE_RE.match(text):
            return True
        interpolated = re.compile(r"\{[^{}\n]*(?<!\w)" + re.escape(name) + r"(?!\w)|\$" + re.escape(name) + r"(?!\w)", re.U)
        return any(
            interpolated.search(line) is not None if self.start is None or line.startswith("!") else name in re.findall(r"\w+", line, re.U)
            for line in text.split("\n")
        )

    def operators(self):
        """The custom operators that the cell declares or imports."""
        return operators_in("\n".join(self.lines)) if self.start is not None else []


def cells_in(text):
    """The Cells for the code in the text of a notebook file, or no cells if none of them have any Coconut in them."""
    # (most notebooks don't, which is much faster to find out this way)
    if "coconut" not in text.lower():
        return []
    cells = [Cell(i, "coconut" if is_coconut else None, source, None, i + 1) for i, source, is_coconut in Notebook(text).code_cells()]
    return cells if any(cell.start is not None for cell in cells) else []


def end_of(lines):
    """What closes the strings and brackets that the lines of a cell leave open, and whether the last line ends in a backslash."""
    scanner = LineScanner()
    for line in lines:
        scanner.scan(line)
    return (scanner.quote or "") + "".join(reversed(scanner.closers)), scanner.continued


def combine(cells, closed=()):
    """Put the lines of each of the cells together, closing what they leave open, except in the ones whose indices are in closed."""
    out = []
    before = "", False
    for i, lines in enumerate(cells + [[]]):
        first_line = next((line for line in lines if line.strip()), "")
        closers, continued = before
        if closers:
            out.append(closers + "; " + SEPARATOR)
        elif continued:
            # (so that what comes after the backslash isn't something that isn't in the cell)
            out.append("")
        else:
            # (IPython lets all of a cell be indented)
            out.append(INDENTED_SEPARATOR if first_line[:1] in (" ", "\t") else SEPARATOR)
        out += lines
        before = end_of(lines) if i not in closed else ("", False)
    return "\n".join(out)


class Layout(object):
    """Where each cell is in the document that they're put together into."""

    def __init__(self, cells):
        self.cells = list(cells)
        self.firsts = []  # the line that each cell starts on
        line = 1
        for cell in self.cells:
            self.firsts.append(line)
            line += len(cell.lines) + 1

    def index_of(self, uri):
        """The index of the cell with the given URI (or None)."""
        return next((i for i, cell in enumerate(self.cells) if cell.uri == uri), None)

    def last(self, i):
        """The last line of a cell."""
        return self.firsts[i] + len(self.cells[i].lines) - 1

    def find(self, line):
        """The index of the cell that a line of the document is in, where the line after a cell counts as part of it (or None)."""
        i = bisect_right(self.firsts, line) - 1
        return i if i >= 0 else None

    def locate(self, line):
        """The index of the cell that a line of the document is in, and which of its lines it is, or None if it isn't in one."""
        i = self.find(line)
        if i is None or line > self.last(i):
            return None
        return i, line - self.firsts[i]

    def describe_lines(self, i, message):
        """Get (a message about something in a cell with the lines that it mentions being the ones in their cells, whether any of those
        are in other cells)."""
        others = []

        def describe(match):
            located = self.locate(int(match.group(2)) - 1)
            if located is None:
                return match.group(0)
            cell = ""
            if located[0] != i:
                others.append(located)
                number = self.cells[located[0]].number
                cell = " of cell " + str(number) if number is not None else " of another cell"
            return match.group(1) + str(located[1] + 1) + cell

        return LINE_REF_RE.sub(describe, message), bool(others)

    # ------------------------------------------------------------------ mapping results

    def range_in(self, i, rng):
        """A range of the document as one in a cell, as far as it's in that cell (or None)."""
        start, end = rng["start"], rng["end"]
        first, last = self.firsts[i], self.last(i)
        if end["line"] < first or start["line"] > last:
            return None
        new_start = (start["line"] - first, start["character"]) if start["line"] >= first else (0, 0)
        new_end = (end["line"] - first, end["character"]) if end["line"] <= last else (last - first, len(self.cells[i].source_lines[-1]))
        return make_range(*new_start + new_end)

    def location(self, loc):
        """A location in the document as one in a cell (or None)."""
        i = self.find(loc["range"]["start"]["line"])
        rng = self.range_in(i, loc["range"]) if i is not None else None
        return dict(loc, uri=self.cells[i].uri, range=rng) if rng is not None else None

    def ranges_in(self, i, items):
        """The ones of some things with a range that are in a cell, with their ranges in it."""
        ranges = [self.range_in(i, item["range"]) for item in items]
        return [dict(item, range=rng) for item, rng in zip(items, ranges) if rng is not None]

    def symbols(self, i, symbols):
        """The symbols that are defined in a cell."""
        found = []
        for symbol in symbols:
            if self.locate(symbol["selectionRange"]["start"]["line"]) is not None and self.find(symbol["selectionRange"]["start"]["line"]) == i:
                symbol = dict(symbol, range=self.range_in(i, symbol["range"]), selectionRange=self.range_in(i, symbol["selectionRange"]))
                if symbol.get("children"):
                    symbol["children"] = self.symbols(i, symbol["children"])
                found.append(symbol)
        return found

    def selection_in(self, i, selection):
        """What expanding a selection in a cell selects, up to all of the cell."""
        ranges = []
        while selection is not None:
            rng = self.range_in(i, selection["range"])
            if rng is not None and rng not in ranges:
                ranges.append(rng)
            selection = selection.get("parent")
        result = None
        for rng in reversed(ranges):
            result = dict({"range": rng}, **({"parent": result} if result is not None else {}))
        return result

    def edits(self, edits):
        """Edits of the document as {cell URI: edits}, or None if they aren't all in cells. Whole lines are replaced along with the
        newlines at their ends, and the last line of a cell doesn't have one, so there the newline before them is instead."""
        changes = {}
        for edit in edits:
            start, end, new_text = edit["range"]["start"], edit["range"]["end"], edit["newText"]
            i = self.find(start["line"])
            if i is None:
                return None
            first, last = self.firsts[i], self.last(i)
            if end["line"] > last + 1 or end["line"] == last + 1 and end["character"]:
                return None
            start, end = (start["line"], start["character"]), (end["line"], end["character"])
            if end[0] > last:
                last_end = last, len(self.cells[i].source_lines[-1])
                if new_text.endswith("\n"):
                    new_text = new_text[:-1]
                    if start == end:
                        new_text = "\n" + new_text
                elif start[1] == 0 and first < start[0] <= last:
                    start = start[0] - 1, len(self.cells[i].source_lines[start[0] - 1 - first])
                start, end = min(start, last_end), last_end
            rng = make_range(start[0] - first, start[1], end[0] - first, end[1])
            changes.setdefault(self.cells[i].uri, []).append(dict(edit, range=rng, newText=new_text))
        return changes


def shifted(obj, lines):
    """A copy of (part of) an LSP message with the given number of lines added to every position in it."""
    if isinstance(obj, list):
        return [shifted(item, lines) for item in obj]
    if isinstance(obj, dict):
        return dict((key, value + lines if key in ("line", "startLine", "endLine") else shifted(value, lines)) for key, value in obj.items())
    return obj


# -----------------------------------------------------------------------------------------------------------------------
# COMPILING:
# -----------------------------------------------------------------------------------------------------------------------


def repair_cell(lines, line):
    """Replace the statement that's on a line of a cell with one that does nothing, returning None if it already is one."""
    scanner = LineScanner()
    first = last = 0
    for i, text in enumerate(lines):
        if not scanner.in_statement:
            if i > line:
                break
            first = i
        scanner.scan(text)
        last = i
    if scanner.in_statement and last == len(lines) - 1:
        # (what's left open could have been meant to end on any line)
        first = last = line
    text = lines[first]
    indent = text[:len(text) - len(text.lstrip())]
    following = next((after for after in lines[last + 1:] if after.strip() and not after.lstrip().startswith("#")), "")
    has_body = len(following) - len(following.lstrip()) > len(indent)
    new_lines = lines[:first] + [indent + ("if True:" if has_body else "pass")] + [""] * (last - first) + lines[last + 1:]
    return new_lines if new_lines != lines else None


def compile_cells(layout, compile_code, cache=None, time_limit=None, on_error=None):
    """Compile the document that cells are put together into, replacing whatever doesn't compile, so that an error in one cell only
    matters to that cell.

    compile_code gives what compile_coconut does. cache is a dictionary for what's found out about each cell that doesn't compile, which
    makes the next time that these cells are compiled faster. on_error is called with (the index of the cell, the error) for each new error
    as soon as it's found. Returns (the result, the text that it's for, {index of a cell that doesn't
    compile: the error in it}); if the result doesn't have compiled code, there wasn't enough time to find everything that doesn't
    compile (or there's something wrong other than an error in one of the cells)."""
    cache = {} if cache is None else cache
    stop_time = time.time() + time_limit if time_limit is not None else None
    cells = [cell.lines for cell in layout.cells]
    keys = []
    operators = ()
    for cell in layout.cells:
        # (what earlier cells define doesn't otherwise matter to whether a cell can be parsed)
        keys.append((cell.text, cell.language, operators))
        operators += tuple(cell.operators())
    errors = {}
    repairs = {}
    closed = set()

    def is_late():
        return stop_time is not None and time.time() > stop_time

    def add_error(i, diag):
        """Note that a cell doesn't compile, and replace what's wrong with it."""
        line = min(max(diag["range"]["start"]["line"], layout.firsts[i]), layout.last(i)) - layout.firsts[i]
        if i not in errors:
            rng = layout.range_in(i, diag["range"])
            if rng is None:
                # (it's at the end of the cell)
                last_line = layout.cells[i].source_lines[-1]
                rng = make_range(line, max(len(last_line) - 1, 0), line, len(last_line))
            errors[i] = shifted(dict(diag, range=rng, message=layout.describe_lines(i, diag["message"])[0], data={}), layout.firsts[i])
            fix = (diag.get("data") or {}).get("fix")
            if fix and layout.range_in(i, fix["range"]) is not None:
                errors[i]["data"]["fix"] = fix
            if on_error is not None:
                on_error(i, errors[i])
        while line and not cells[i][line].strip():
            line -= 1
        repairs[i] = repairs.get(i, 0) + 1
        repaired = repair_cell(cells[i], line) if repairs[i] <= MAX_CELL_REPAIRS else None
        cells[i] = repaired if repaired is not None else [""] * len(cells[i])
        cache[keys[i]] = shifted(errors[i], -layout.firsts[i]), cells[i]

    for i, key in enumerate(keys):
        if key in cache:
            error, cells[i] = cache[key]
            errors[i] = shifted(error, layout.firsts[i])
            repairs[i] = MAX_CELL_REPAIRS
        # what a cell leaves open is an error in it, which has to be found without the other cells, since closing it hides it
        while end_of(cells[i])[0] and i not in closed and not is_late():
            alone = [[""] * len(lines) for lines in cells]
            alone[i] = cells[i]
            error = first_error(compile_code(combine(alone, closed=(i,)))["diagnostics"])
            if error is None:
                closed.add(i)
            else:
                add_error(i, error)
    while True:
        text = combine(cells, closed)
        result = compile_code(text)
        error = first_error(result.get("diagnostics", ()))
        if result.get("compiled") is not None or result.get("fatal") or error is None:
            break
        i = layout.find(error["range"]["start"]["line"])
        if i is None or not any(line.strip() for line in cells[i]):
            # (it's about all of the code, so it's shown at the start)
            if layout.cells:
                errors.setdefault(0, dict(error, range=make_range(1, 0, 1, len(layout.cells[0].source_lines[0]))))
            break
        add_error(i, error)
        if is_late():
            break
    # (the cells whose code has changed since)
    for key in list(cache):
        if key not in keys:
            del cache[key]
    return result, text, errors


def first_error(diagnostics):
    """The first diagnostic that's an error (or None)."""
    return next((diag for diag in diagnostics if diag.get("severity") == SEVERITY_ERROR), None)


# -----------------------------------------------------------------------------------------------------------------------
# DIAGNOSTICS:
# -----------------------------------------------------------------------------------------------------------------------


def last_statement(lines):
    """The line of a cell that the last statement in it starts on."""
    scanner = LineScanner()
    last = 0
    for i, line in enumerate(lines):
        if not scanner.in_statement and line.strip() and not line.lstrip().startswith("#"):
            last = i
        scanner.scan(line)
    return last


def names_in_several_cells(layout):
    """The names that more than one of the cells defines."""
    found = {}
    for i, cell in enumerate(layout.cells):
        for line in cell.lines:
            match = DEFINED_RE.match(line) if line[:1] not in (" ", "\t") else None
            if match is not None:
                for name in re.findall(r"\w+", match.group(1) or match.group(2), re.U):
                    found.setdefault(name, set()).add(i)
    return set(name for name, cells in found.items() if len(cells) > 1)


def cell_diagnostics(layout, diagnostics, errors):
    """Take what's only wrong in files out of the diagnostics for the document that cells are put together into: warnings about names
    that other cells define again, imports that nothing uses yet, and so on. errors is the errors that compile_cells found (which are
    all that's shown in those cells, since everything else could just be because of them)."""
    # names that could be defined by something that isn't compiled
    unsure_text = "\n".join(
        cell.text if i in errors else cell.masked_text() for i, cell in enumerate(layout.cells)
    )
    unsure_names = set(re.findall(r"\w+", unsure_text, re.U))
    # (if it isn't a Coconut notebook, then its Python cells can also define names)
    any_defined = DEFINING_MAGIC_RE.search(unsure_text) is not None or any(cell.start and "%%coconut" in cell.masked_text() for cell in layout.cells)
    redefined = names_in_several_cells(layout) if any(diag.get("source") == "mypy" for diag in diagnostics) else ()
    found = []
    for diag in diagnostics:
        line = diag["range"]["start"]["line"]
        located = layout.locate(line)
        if located is None or located[0] in errors:
            continue
        i, cell_line = located
        cell = layout.cells[i]
        message, code = diag.get("message", ""), diag.get("code")
        if cell.is_masked(cell_line, diag["range"]["start"]["character"]):
            # (for a magic that runs the code after it, what's found can be about all of the line)
            end = cell.masked[cell_line][1]
            if end is None or diag["range"]["end"]["line"] == line and diag["range"]["end"]["character"] <= end:
                continue
            diag = dict(diag, range=dict(diag["range"], start={"line": line, "character": end}))
        if code in NOTEBOOK_CODES or message.startswith("found unused import") or TOP_LEVEL_ASYNC_RE.search(message):
            continue
        source_line = cell.lines[cell_line]
        if UNBOUND_RE.match(message) and source_line[:1] not in (" ", "\t"):
            continue
        # (MyPy goes by the first definition of a name, even after it's been defined again)
        if diag.get("source") == "mypy" and any(name in redefined for name in re.findall(r"\w+", source_line, re.U)):
            continue
        undefined = undefined_name_regex.search(message)
        name = next((group for group in undefined.groups() if group), None) if undefined is not None else None
        if name is not None and (any_defined or name in unsure_names or IPYTHON_NAME_RE.match(name)):
            continue
        # (the value of the last expression of a cell is shown, unless it ends in a semicolon)
        if (code == "reportUnusedExpression" or message.startswith("found semicolon at end of line")) and cell_line >= last_statement(cell.lines):
            continue
        message, has_others = layout.describe_lines(i, message)
        if has_others and code == "RedefinedWhileUnused":
            continue
        found.append(dict(diag, message=message))
    return found


def notebook_diagnostics(layout, result, errors):
    """The diagnostics to show for a notebook, given what compile_cells returned for it."""
    diagnostics = result.get("diagnostics", [])
    if errors or result.get("compiled") is not None:
        diagnostics = cell_diagnostics(layout, diagnostics, errors)
    else:
        # (they're about all of the code, so they're shown at the start)
        diagnostics = shifted(diagnostics, 1)
    return [errors[i] for i in sorted(errors)] + diagnostics

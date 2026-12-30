#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: What can be folded, and what expanding the selection selects, from how the source is laid out.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import OrderedDict

from coconut.lsp.scopes import CUSTOM_OP, GROUP, KEYWORDS, NAME, NUMBER, OP, STRING, is_import_statement, last_line
from coconut.lsp.semantic import changed_lines

# -----------------------------------------------------------------------------------------------------------------------
# FOLDING:
# -----------------------------------------------------------------------------------------------------------------------

COMMENT_FOLD = "comment"
IMPORTS_FOLD = "imports"
REGION_FOLD = "region"

_region_regex = re.compile(r"#\s*(end)?region\b")
_string_start_regex = re.compile(r"[a-zA-Z]*(\"\"\"|'''|\"|')")


def folding_ranges(reader):
    """What can be folded in the code that a Reader has read, as a sorted list of (first line, last line, kind)s, where the first line
    is the one that's still shown and kind can be None."""
    folds = []
    statements = reader.statements()
    comments = {}  # the text of the comments that are on lines of their own
    lines = reader.text.split("\n")
    for line, col, text in reader.comments:
        if not lines[line][:col].strip():
            comments[line] = text
    fold_block(statements, lines, folds)
    fold_comments(comments, folds)
    largest = {}
    for first, last, kind in folds:
        if last > first and (first not in largest or last > largest[first][0]):
            largest[first] = last, kind
    # (one can't end after the start of the next one unless that one's in it)
    result = []
    for first, (last, kind) in sorted(largest.items(), reverse=True):
        for other, other_last, _ in reversed(result):
            if other > last:
                break
            if other_last > last:
                last = other - 1
                break
        if last > first:
            result.append((first, last, kind))
    return result[::-1]


def fold_block(statements, lines, folds):
    imports = []  # the statements of the group of imports that's being gone through
    for statement in statements + [None]:
        is_import = statement is not None and not statement.children and is_import_statement(statement.items)
        if imports and not is_import:
            folds.append((imports[0].items[0].line, last_line(imports[-1]), IMPORTS_FOLD))
            imports = []
        if statement is None:
            break
        if is_import:
            imports.append(statement)
        items = statement.items
        is_docstring = len(items) == 1 and items[0].kind == STRING
        fold_items(items, lines, folds, COMMENT_FOLD if is_docstring else None)
        if statement.children:
            header_end = max(item.end_position() for item in items)[0]
            folds.append((header_end, last_line(statement), None))
            fold_block(statement.children, lines, folds)


def fold_items(items, lines, folds, kind=None):
    """Find the brackets and strings that go over several lines."""
    for item in items:
        if item.kind not in (GROUP, STRING):
            continue
        last, end_col = item.end_position()
        if last > item.line:
            # (what's closed at the start of a line can stay where it is)
            closes_line = item.kind == GROUP and item.text != "f" and last < len(lines) and not lines[last][:end_col - 1].strip()
            folds.append((item.line, last - 1 if closes_line or not end_col else last, kind))
        if item.items:
            fold_items(item.items, lines, folds)


def fold_comments(comments, folds):
    regions = []
    first = None  # the first line of the block of comments that's being gone through
    for line in sorted(comments):
        region = _region_regex.match(comments[line])
        if region is not None:
            if region.group(1) is None:
                regions.append(line)
            elif regions:
                folds.append((regions.pop(), line, REGION_FOLD))
            first = None
            continue
        if first is None or line - 1 not in comments:
            first = line
        if line + 1 not in comments or _region_regex.match(comments[line + 1]):
            folds.append((first, line, COMMENT_FOLD))


def merged_folds(old_text, old_folds, new_text, new_folds):
    """What can be folded in a file that doesn't compile (or hasn't yet), given what could be when it last did, so that what's folded
    doesn't open while something else is only halfway written."""
    start, old_end, new_end = changed_lines(old_text.split("\n"), new_text.split("\n"))
    shift = new_end - old_end
    folds = {}
    for first, last, kind in new_folds:
        if start <= first and last < new_end:
            folds[first] = first, last, kind
    for first, last, kind in old_folds:
        if start <= first < old_end or start <= last < old_end and new_end == start:
            continue
        first = first + shift if first >= old_end else first
        last = last + shift if last >= old_end else min(last, new_end - 1) if last >= start else last
        if last > first:
            folds[first] = first, last, kind
    return [folds[first] for first in sorted(folds)]


# -----------------------------------------------------------------------------------------------------------------------
# SELECTION:
# -----------------------------------------------------------------------------------------------------------------------

# the operators at each precedence, from the ones that bind the most loosely up (other than infix calls and custom operators)
OPERATOR_LEVELS = OrderedDict((
    ("or", ("or",)),
    ("and", ("and",)),
    ("not", ("not",)),
    ("compare", ("==", "!=", "<", ">", "<=", ">=", "\u2260", "\u2264", "\u2265", "\u2261", "is", "in", "matches")),
    ("pipe", ("|>", "|*>", "|**>", "|?>", "|?*>", "|?**>", "<|", "<*|", "<**|", "<?|", "<*?|", "<**?|")),
    ("compose", ("..>", "<..", "..*>", "<*..", "..**>", "<**..", "..?>", "<?..", "..?*>", "<*?..", "..?**>", "<**?..", "\u2218>", "<\u2218")),
    ("coalesce", ("??",)),
    ("infix", ("`",)),
    ("dots", ("..", "\u2218")),
    ("chain", ("::",)),
    ("|", ("|",)),
    ("^", ("^",)),
    ("&", ("&",)),
    ("shift", ("<<", ">>")),
    ("sum", ("+", "-")),
    ("product", ("*", "/", "//", "%", "@", "\u00d7")),
    ("power", ("**",)),
))

# the keywords and operators that expressions are split at to find what's selected next, from what's split at first to what's split at last
_SEPARATORS = (
    ("return", "yield", "raise", "assert", "del", "while", "with", "elif", "except", "global", "nonlocal"),
    (",", ";"),
    ("=", ":", ":=", "+=", "-=", "*=", "/=", "//=", "%=", "**=", "@=", "&=", "|=", "^=", "<<=", ">>=", "??=", "|>=", "<|=", "..=", "::="),
    ("=>", "\u21d2", "->", "\u2192"),
    ("for", "async"),
    ("if", "else", "in", "as", "from", "import"),
) + sum(((texts, ()) if name == "infix" else (texts,) for name, texts in OPERATOR_LEVELS.items()), ()) + (  # (with () for custom operators)
    ("await",),
)
# (outside of any brackets, assignments are split before commas)
_STATEMENT_SEPARATORS = _SEPARATORS[:1] + (_SEPARATORS[2], _SEPARATORS[1]) + _SEPARATORS[3:]
_SOFT_STATEMENTS = ("match", "case", "data", "type", "union", "addpattern", "lazy", "print")
_CONTINUATIONS = ("elif", "else", "except", "finally")


def is_separator(item, texts):
    if item.kind == CUSTOM_OP:
        return not texts
    return item.kind in (OP, NAME) and not item.escaped and item.text in texts


def is_trailer(items, i):
    """Whether an item is part of what's before it (as in <item>.name, <item>(...), and <item>[...])."""
    if not i:
        return False
    item, before = items[i], items[i - 1]
    if item.is_op(".", "$", "?"):
        return is_value(before)
    if item.kind == NAME:
        return before.is_op(".")
    if item.kind == STRING or item.is_group("f"):
        return before.kind == STRING or before.is_group("f")
    return item.is_group("(", "[") and (is_value(before) or before.is_op("$", "?", "."))


def is_value(item):
    return item.kind in (GROUP, STRING, NUMBER) or item.kind == NAME and (item.escaped or item.text not in KEYWORDS) or item.is_op("?")


def start_of(items):
    return items[0].line, items[0].col


def end_of(items):
    return max(item.end_position() for item in items)


def end_of_statement(statement):
    while statement.children:
        statement = statement.children[-1]
    return end_of(statement.items)


def select_statements(statements, position, add):
    """Add the ranges of the statements around a position."""
    for i, statement in enumerate(statements):
        start, end = start_of(statement.items), end_of_statement(statement)
        if not start <= position <= end:
            continue
        # everything in the same if or try statement, and the decorators of a definition
        first = last = i
        while first and statements[first].items[0].is_name(*_CONTINUATIONS):
            first -= 1
        while last + 1 < len(statements) and statements[last + 1].items[0].is_name(*_CONTINUATIONS):
            last += 1
        while first and statements[first - 1].items[0].is_op("@"):
            first -= 1
        if statement.items[0].is_op("@"):
            while last + 1 < len(statements) and statements[last].items[0].is_op("@"):
                last += 1
        add(start_of(statements[first].items), end_of_statement(statements[last]))
        add(start, end)
        if position <= end_of(statement.items):
            add(start, end_of(statement.items))
            items = statement.items
            if items[-1].is_op(":", "=") and len(items) > 1:
                items = items[:-1]
                add(start, end_of(items))
            if items[0].is_name(*_SOFT_STATEMENTS) and len(items) > 1 and (items[1].kind not in (OP, GROUP) or items[1].text in "[{"):
                items = items[1:]
                add(start_of(items), end_of(items))
            select_items(items, position, add, _STATEMENT_SEPARATORS)
        elif statement.children:
            add(start_of(statement.children[0].items), end)
            select_statements(statement.children, position, add)
        return


def select_items(items, position, add, separators=_SEPARATORS):
    """Add the ranges of the parts of an expression (or anything else on a line) around a position."""
    for texts in separators:
        parts = [[]]
        for item in items:
            if is_separator(item, texts):
                parts.append([])
            else:
                parts[-1].append(item)
        if len(parts) > 1:
            items = next((part for part in parts if part and start_of(part) <= position <= end_of(part)), None)
            if items is None:
                return
            add(start_of(items), end_of(items))
    found = [i for i, item in enumerate(items) if (item.line, item.col) <= position <= item.end_position()]
    if not found:
        return
    # (between a name and its arguments, it's the name)
    index = next((i for i in found if items[i].kind in (NAME, NUMBER)), found[-1])
    first = last = index
    while is_trailer(items, first):
        first -= 1
    while last + 1 < len(items) and is_trailer(items, last + 1):
        last += 1
    for end in range(last, index - 1, -1):
        if not items[end].is_op(".", "$"):
            add(start_of(items[first:]), items[end].end_position())
    item = items[index]
    if item.kind not in (GROUP, STRING):
        return
    start, end = (item.line, item.col), item.end_position()
    add(start, end)
    if item.kind == STRING:
        quote = _string_start_regex.match(item.text)
        if quote is not None and item.text.endswith(quote.group(1)):
            size = len(quote.group(1))
            add((start[0], start[1] + quote.end()), (end[0], end[1] - size))
    elif item.items:
        if item.text == "f":
            for field in item.items:
                if (field.line, field.col) <= position <= field.end_position():
                    select_items([field], position, add)
        else:
            add(start_of(item.items), end_of(item.items))
            select_items(item.items, position, add)


def select_comment(comments, position, add):
    """Add the ranges of the comment at a position, and of those on the lines around it."""
    by_line = dict((line, (col, text)) for line, col, text in comments)
    line, col = position
    if line not in by_line or col < by_line[line][0]:
        return
    start_col, text = by_line[line]
    first = last = line
    while by_line.get(first - 1, (None,))[0] == start_col:
        first -= 1
    while by_line.get(last + 1, (None,))[0] == start_col:
        last += 1
    add((first, start_col), (last, start_col + len(by_line[last][1])))
    add((line, start_col), (line, start_col + len(text)))
    content = len(text) - len(text.lstrip("# "))
    add((line, start_col + content), (line, start_col + len(text)))


def selection_range(reader, line, col):
    """The ranges that expanding the selection from a position selects, from the smallest one out, as a list of ((line, col), (line, col))s."""
    position = line, col
    lines = reader.text.split("\n")
    ranges = []  # (from the outside in)

    def add(start, end):
        # (what's not in the range before it isn't next)
        if start <= position <= end and start < end and (not ranges or ranges[-1][0] <= start and end <= ranges[-1][1]) and (start, end) not in ranges[-1:]:
            ranges.append((start, end))

    add((0, 0), (len(lines) - 1, len(lines[-1])))
    select_statements(reader.statements(), position, add)
    select_comment(reader.comments, position, add)
    if line < len(lines):
        for m in re.finditer(r"\w+", lines[line], re.U):
            if m.start() <= col <= m.end() and (col < m.end() or not lines[line][col:col + 1].isidentifier()):
                add((line, m.start()), (line, m.end()))
    return ranges[::-1] or [(position, position)]

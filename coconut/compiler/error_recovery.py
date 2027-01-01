#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Replaces the statements that have syntax errors in them, so that the compiler can look for errors after them, and finds
    changes to them that could fix the errors.

The compiler stops at the first syntax error, so to find the rest (see Compiler.add_other_syntax_errs), the statement that it's in gets
replaced with something that's valid wherever that statement was, and the code gets parsed again. An error that's only there because of
how another one was replaced is a lot worse than one that isn't found until the next time, so whenever what's left might not be
what was meant, SourceRepairer replaces more of the code around the error, or gives up on finding any more.

When it's not clear what an error is about, the compiler also tries changing one token of the statement at a time (see
Compiler.explain_with_fix). Whichever change makes the statement parse is what the error is then about, so FixFinder comes up with the
changes to try, starting with the ones that are the most likely to be what was meant.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re

from coconut.constants import (
    all_builtins,
    python_builtins,
    python_exceptions,
    coconut_specific_builtins,
    coconut_exceptions,
    other_language_constants,
    max_reparsed_lines_factor,
    min_reparsed_lines,
    open_chars,
    close_chars,
    tabideal,
)
from coconut.util import lazy_regex

# -----------------------------------------------------------------------------------------------------------------------
# STATEMENTS:
# -----------------------------------------------------------------------------------------------------------------------

def_prefixes = r"(?:(?:async|match|addpattern|copyclosure|yield)[ \t]+)*"

# (so it doesn't end in the '=' that starts a block)
ends_in_op_regex = lazy_regex(r"[=!<>+*/%&|^@~?:-]=$")
comment_regex = lazy_regex(r"(?:^|[ \t]+)#.*$")

brackets_regex = lazy_regex(r"\([^()]*\)|\[[^\[\]]*\]|\{[^{}]*\}")
block_start_regex = lazy_regex(r"(?<![=!<>])=(?!=)|:[ \t]*\S")
passthrough_regex = lazy_regex(r"\\[\\(]")
# how far to look for the end of an expression in an f-string
max_f_str_lines = 20

special_regex = lazy_regex(r"""#|\\|[rbfut]*(?:\"\"\"|'''|"|')|[()\[\]{}]""", re.I)

# lines that start a statement even if there's a bracket before them that isn't closed, unless they're indented by more than the
#  statement that it's in
stmt_start_regex = lazy_regex(
    r"(?:"
    + def_prefixes + r"(?:case[ \t]+)?def[ \t]+[\w`]"
    + r"|class[ \t]+\w+[ \t]*[(:\[]"
    + r"|(?:match[ \t]+)?data[ \t]+\w+[ \t]*[(:\[]"
    + r"|union[ \t]+\w+[^=]*:"
    + r"|@[ \t]*\w"
    + r"|operator[ \t]+[^\s\w=.,()\[\]{}]"
    + r"|import[ \t]+\w"
    + r"|from[ \t]+[\w.]+[ \t]+import\b"
    + r"|(?:return|raise|assert|del|pass|break|continue|global|nonlocal|while|with|try|except|elif|finally)\b(?![ \t]*[=,)\]}.])"
    + r"|(?:if|for|match|case|else)\b.*:(?:[ \t]|$)"
    + r")",
    re.U,
)
# lines that probably go on with what's in brackets
continuation_regex = lazy_regex(r"[)\]},.|&^+*/%<>=?:;-]|(?:and|or|in|is|else|if|for|not|as|from|async|then|where|matches)\b", re.U)

# what a string that's really what's between two others looks like
code_in_str_regex = lazy_regex(
    def_prefixes + r"(?:case[ \t]+)?def[ \t]+\w+[ \t]*[(\[:]|(?:class|data|union)[ \t]+\w+.*:$|import[ \t]+\w+$|from[ \t]+[\w.]+[ \t]+import\b|return[ \t]+.*$",
    re.U,
)

# (a 'where' that's missing its ':' is one too)
clause_regex = lazy_regex(r"(?:(?:elif|else|except|finally|case(?![ \t]+(?:def|data)\b))\b|where[ \t]*(?::|$|[^\W\d]\w*[ \t]*=(?!=)))", re.U)
# a line that a custom operator is declared or imported on (and not one that just has something else called operator on it)
operator_regex = lazy_regex(r"\boperator[ \t]+(?!(?:import|as)\b|[=,)#](?:[ \t\w]|$))\S", re.U)

# what could have been meant to declare or import a custom operator
maybe_operator_regex = lazy_regex(r"[^\w@\"'()\[\]{}]|operator\b|\w+[ \t]+[^\w\s=({\[\"']+(?:[ \t]*#.*)?$|\w*[ \t]*(?:from|import)\b|fr|im", re.U)
other_symbols = ("*", ".", "..", "...", ";", ":", "=", "\\", "->", "|")
operator_name_regex = lazy_regex(r"\boperator[ \t]+([^\s,)]+)", re.U)
unknown_operator_regex = lazy_regex(r"^unknown operator '([^']+)'", re.U)
symbols_regex = lazy_regex(r"[^\s\w,()\[\]{}\"'#]+", re.U)

loop_regex = lazy_regex(r"[ \t]*(?:async[ \t]+)?(?:match[ \t]+)?(?:for|while)\b")
in_def_regex = lazy_regex(r"(?<![\w.])def\b", re.U)
def_regex = lazy_regex(def_prefixes + r"def\b", re.U)
case_def_regex = lazy_regex(r"(?:\w+[ \t]+)*?case[ \t]+(?:\w+[ \t]+)*?def\b", re.U)
async_def_regex = lazy_regex(r"(?:\w+[ \t]+)*?async[ \t]+(?:\w+[ \t]+)*?def\b", re.U)
def_name_regex = lazy_regex(r"def[ \t]+(\w+)[ \t]*(?:[(\[:=]|$)", re.U)
header_regex = lazy_regex(r"(?:match[ \t]+)?(async[ \t]+)?(case[ \t]+def|class|data|union|if|elif|else|while|for|with|try|except|finally|match|case)\b(?:[ \t]*(\*|\w+))?", re.U)

# what to replace the start of each kind of block with, such that the block can still have the same things in it
header_replacements = {
    "case def": "case def {name}:",
    "class": "class {name}:",
    "data": "class {name}:",
    "union": "union {name}:",
    "if": "if True:",
    "elif": "elif True:",
    "else": "else:",
    "while": "while True:",
    "for": "{is_async}for _ in ():",
    "with": "{is_async}with _:",
    "try": "try:",
    "except": "except Exception:",
    "except*": "except* Exception:",
    "finally": "finally:",
    "match": "match 0:",
    "case": "case 0:",
}


# what has cases in it
match_header_regex = lazy_regex(r"\bmatch\b[^=]*:$", re.U)
cases_header_regex = lazy_regex(r"(?:match|case)[ \t]+(?!.*=.*\bmatch\b)", re.U)
case_type_regex = lazy_regex(r"type[ \t]*[(\[]", re.U)

line_num_regex = lazy_regex(r"\blines? (\d+)")

# what probably isn't what should have been in the block before it
definition_regex = lazy_regex(def_prefixes + r"(?:case[ \t]+)?(?:def|class|data|union|import|from)[ \t]+\w|@", re.U)


class Statement(object):
    """A statement in the source (just the first line of it, if it has a block)."""
    __slots__ = ("start", "end", "indent", "text", "opens_block", "is_broken", "has_bad_indent", "levels")

    def __init__(self, start, line):
        self.start = start  # the index of the first of its lines
        self.end = start  # the index of the last of its lines
        self.indent = get_indent(line)
        self.text = line.strip()  # (just its first line)
        self.opens_block = ""  # the ':' or '=' that it ends in, if it does
        self.is_broken = False  # whether the end of it isn't sure, since it has strings or brackets in it that aren't closed
        self.has_bad_indent = False
        self.levels = ()  # the indentation of the blocks that it's in


def is_header(stmt, unfinished=False):
    """Whether the given statement looks like it was meant to start a block (or, if unfinished, like it's just missing its ':' or '=')."""
    if def_regex.match(stmt.text) is None and header_regex.match(stmt.text) is None:
        return False
    if not unfinished:
        return True
    code = comment_regex.sub("", stmt.text)
    outer_code = None
    while outer_code != code:
        outer_code, code = code, brackets_regex.sub("", code)
    return block_start_regex.search(code) is None


def get_indent(line):
    """How far the given line is indented."""
    return len(line[:len(line) - len(line.lstrip())].expandtabs(tabideal))


def end_of_str(line, i, quote, is_f):
    """Find where the string that has its opening quote (which isn't tripled) end at i in line ends, or None if it doesn't. Only the
    expressions in f-strings can go on past the end of a line."""
    depth = 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            i += 1
        elif c == "\n" and not depth:
            return None
        elif c == quote and not depth:
            return i + 1
        elif is_f:
            if line[i:i + 2] in ("{{", "}}") and not depth:
                i += 1
            elif c == "{":
                depth += 1
            elif c == "}":
                depth = max(depth - 1, 0)
            elif depth and c in "\"'":
                # (a string in a string)
                end = end_of_str(line, i + 1, c, is_f=line[max(i - 1, 0)] in "fFtT")
                if end is None:
                    return i + 1 if c == quote else None
                i = end - 1
        i += 1
    return None


class StatementFinder(object):
    """Splits source code with syntax errors in it, given as a list of lines, into statements."""

    def __init__(self, lines):
        self.lines = lines
        # the index of the first line that could be in a string that isn't one once the source is fixed (or the other way around)
        self.unsure_from = len(lines)
        # the index of the first line that has a triple-quoted string on it that has what looks like code in it (or if there's none, that
        #  has any triple-quoted string on it)
        self.first_code_in_str = None
        self.found_code_in_str = False
        self.stmts = []
        # (looking for the end of a bracket that isn't closed goes through the rest of the lines, so that can't be done for a lot of them)
        self.scans_left = max_reparsed_lines_factor * len(lines) + min_reparsed_lines
        i = 0
        while i < len(lines):
            if self.scans_left < 0:
                self.be_unsure_from(i)
                break
            stripped = lines[i].strip()
            if not stripped or stripped.startswith("#"):
                i += 1
            else:
                stmt = self.find_stmt(i)
                self.stmts.append(stmt)
                # (these are probably what's left of tripled quotes)
                if stmt.text in ('""', "''"):
                    self.be_unsure_from(i)
                i = stmt.end + 1
        if self.first_code_in_str is not None and any("\n".join(lines).count(quote) % 2 for quote in ('"""', "'''")):
            self.be_unsure_from(self.first_code_in_str)
        self.find_bad_indents()

    def find_stmt(self, start):
        """Get the statement that starts on the given line."""
        stmt = Statement(start, self.lines[start])
        closers = []
        # (the code in a passthrough, as in '\(...)', can be anything)
        is_passthrough = False
        had_brackets = False  # whether it has brackets that span lines
        fallback = None  # where the next statement starts if this one's brackets don't get closed
        last_char = ""
        starts_block = is_header(stmt) and self.get_block_start(start)
        i = start
        while i < len(self.lines):
            line = self.lines[i]
            stripped = line.strip()
            if i > start and closers and not is_passthrough and stripped and not stripped.startswith("#") and get_indent(line) <= stmt.indent:
                is_start = stmt_start_regex.match(stripped)
                # (what comes after an opening bracket or a comma is more likely to be indented wrong)
                if fallback is None and (is_start or not continuation_regex.match(stripped) and last_char not in open_chars and last_char != ","):
                    fallback = i
                if is_start:
                    break
            elif i > start and closers and not is_passthrough and starts_block and stmt_start_regex.match(stripped):
                # (then this is in the block of a header that's missing a closing bracket, even if something in the block closes it)
                fallback = start + 1
                break
            is_passthrough = is_passthrough or passthrough_regex.search(line) is not None
            self.scans_left -= 1
            i, last_char = self.scan_line(i, stmt, closers)
            stmt.end = i
            i += 1
            if not closers and last_char != "\\":
                stmt.opens_block = last_char if last_char in (":", "=") else ""
                if not stmt.opens_block and (had_brackets or last_char == ","):
                    self.add_rest_of_brackets(stmt)
                return stmt
            had_brackets = had_brackets or bool(closers)
        # (its brackets aren't closed)
        stmt.is_broken = True
        if fallback is not None:
            stmt.end = fallback - 1
        while not self.lines[stmt.end].strip() or stmt.end > start and self.lines[stmt.end].lstrip().startswith("#"):
            stmt.end -= 1
        # (as in 'def f(x:')
        if stmt.end == start:
            stmt.opens_block = self.get_block_start(start)
        return stmt

    def get_block_start(self, i):
        """Get the ':' or '=' that line i ends in, or "" if it doesn't."""
        code = comment_regex.sub("", self.lines[i]).rstrip()
        return code[-1:] if code.endswith((":", "=")) and not ends_in_op_regex.search(code) else ""

    def add_rest_of_brackets(self, stmt):
        """If the given statement's brackets were probably closed too early, add the rest of what was meant to be in them to it."""
        for i in range(stmt.end + 1, len(self.lines)):
            stripped = self.lines[i].strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = get_indent(self.lines[i])
            if indent > stmt.indent or indent == stmt.indent and stripped[0] in close_chars:
                stmt.is_broken = True
                stmt.end = i
            else:
                break

    def scan_line(self, i, stmt, closers):
        """Go through a line of the given statement, returning the index of the last line of the last string on it and the last
        character of its code."""
        line = self.lines[i]
        last_char = ""
        loc = 0
        while True:
            match = special_regex.search(line, loc)
            before = line[loc:None if match is None else match.start()].rstrip()
            if before:
                last_char = "" if ends_in_op_regex.search(before) else before[-1]
            if match is None:
                break
            found = match.group()
            loc = match.end()
            if found == "#":
                break
            last_char = found[-1]
            if found == "\\":
                if line[loc:].strip():
                    last_char = ""
            elif found in open_chars:
                closers.append(close_chars[open_chars.index(found)])
            elif found in close_chars:
                if closers[-1:] == [found]:
                    closers.pop()
                else:
                    stmt.is_broken = True
            elif found[-3:] in ('"""', "'''"):
                is_f = any(c in found.lower() for c in "ft")
                i, loc = self.find_triple_quoted_end(i, loc, found[-3:], is_f, self.opens_str(line[:match.start()]))
                line = self.lines[i]
            else:
                is_f = any(c in found.lower() for c in "ft")
                start = loc
                loc = end_of_str(line, loc, found[-1], is_f)
                # (strings with a backslash at the end of the line can go on)
                while loc is None and line.endswith("\\") and i + 1 < len(self.lines):
                    i += 1
                    line = self.lines[i]
                    loc = end_of_str(line, 0, found[-1], is_f)
                if loc is None and is_f:
                    lines = self.lines[i:i + max_f_str_lines]
                    end = end_of_str("\n".join(lines), start, found[-1], is_f)
                    if end is not None:
                        while end > len(self.lines[i]):
                            end -= len(self.lines[i]) + 1
                            i += 1
                        line, loc = self.lines[i], end
                if loc is None:
                    stmt.is_broken = True
                    break
        return i, last_char

    @staticmethod
    def opens_str(before):
        """Whether what comes before a tripled quote on its line makes it certain that a string starts there."""
        return before.rstrip()[-1:] in tuple("([{,=:+%>")

    def find_triple_quoted_end(self, i, loc, quote, is_f, is_sure):
        """Find the (line, column) that a triple-quoted string that starts before loc on line i ends at."""
        start = i
        if self.first_code_in_str is None:
            self.first_code_in_str = i
        parts = []
        while True:
            line = self.lines[i]
            end = line.find(quote, loc)
            while end > 0 and (len(line[:end]) - len(line[:end].rstrip("\\"))) % 2:
                end = line.find(quote, end + 1)
            if end >= 0:
                parts.append(line[loc:end])
                end += len(quote)
                break
            parts.append(line[loc:])
            loc = 0
            if i + 1 >= len(self.lines):
                end = len(line)
                is_sure = False
                self.be_unsure_from(start)
                break
            i += 1
        # (if it looks like what's between two strings, then one of them probably isn't closed)
        indent = get_indent(self.lines[start])
        has_code = any(get_indent(part) <= indent and code_in_str_regex.match(part.strip()) for part in parts[1:])
        if has_code and not self.found_code_in_str:
            self.first_code_in_str = start
            self.found_code_in_str = True
        # (it could also be in an expression in an f-string that the quotes that were found start another string)
        is_in_expr = is_f and "".join(parts).count("{") > "".join(parts).count("}")
        if has_code and not is_sure or is_in_expr or re.match(r"\w", self.lines[i][end:end + 1], re.U):
            self.be_unsure_from(start)
        return i, end

    def be_unsure_from(self, i):
        """Note that the string that starts on line i might not be one, in which case, what's before it might be one instead."""
        while i > 0 and not (self.lines[i][:1].strip() and stmt_start_regex.match(self.lines[i])):
            i -= 1
        self.unsure_from = min(self.unsure_from, i)

    def find_bad_indents(self):
        """Find the statements that are indented in a way that they can't be."""
        levels = [0]
        after_block_start = False
        for stmt in self.stmts:
            while levels[-1] > stmt.indent:
                levels.pop()
                after_block_start = False
            if stmt.indent > levels[-1]:
                if after_block_start:
                    levels.append(stmt.indent)
                else:
                    stmt.has_bad_indent = True
            stmt.levels = tuple(levels)
            if not stmt.has_bad_indent:
                # (including one that's just missing its ':')
                after_block_start = bool(stmt.opens_block) or stmt.is_broken or is_header(stmt, unfinished=True)


# -----------------------------------------------------------------------------------------------------------------------
# REPAIRS:
# -----------------------------------------------------------------------------------------------------------------------


class SourceRepairer(object):
    """Replaces the statements in the given source code (a list of lines) that have errors in them."""

    def __init__(self, lines):
        self.original_lines = lines
        self.lines = list(lines)
        finder = StatementFinder(lines)
        self.stmts = finder.stmts
        self.unsure_from = finder.unsure_from
        # what's been replaced: the (index of the first statement, index after the last one)
        self.repairs = []
        # the custom operators that errors say aren't declared
        self.unknown_operators = set()

    @property
    def text(self):
        """The source code with everything that's been replaced so far."""
        return "\n".join(self.lines) + "\n"

    def get_text_to_broken(self, line):
        """Get the source code up to the end of the first statement before the given line, or on it, that has strings or brackets in it that
        aren't closed and that hasn't been replaced, or None if there's none. Since what comes after such a statement gets parsed as part
        of it, errors in either one aren't what they'd be on their own."""
        for i in range(self.find(line) + 1):
            stmt = self.stmts[i]
            if stmt.is_broken and not any(first <= i < last for first, last in self.repairs):
                return "\n".join(self.lines[:stmt.end + 1]) + "\n"
        return None

    def find(self, line):
        """Get the index of the statement on the given line (or, if there's none, of the last one before it)."""
        low, high = 0, len(self.stmts)
        while low < high:
            mid = (low + high) // 2
            if self.stmts[mid].start <= line:
                low = mid + 1
            else:
                high = mid
        return low - 1

    # ------------------------------------------------------------------------------------------------------------------- blocks

    def end_of_block(self, i):
        """Get the index after the last statement in the block that statement i starts (or i + 1, if there's none)."""
        j = i + 1
        while j < len(self.stmts) and self.stmts[j].indent > self.stmts[i].indent:
            j += 1
        return j

    def could_need_replaced(self, line):
        """Whether the statement on the given line uses what could be a custom operator that something that was replaced (such as an
        import that isn't finished) could have declared."""
        stmt = self.stmts[self.find(line)]
        text = "\n".join(self.original_lines[stmt.start:stmt.end + 1])
        for first, last in self.repairs:
            for replaced in self.stmts[first:last]:
                replaced_text = "\n".join(comment_regex.sub("", line) for line in self.original_lines[replaced.start:replaced.end + 1])
                if maybe_operator_regex.match(re.sub(r"[()\[\]{}\"']", "", replaced.text)) or "operator" in replaced_text:
                    if any(op in text for op in symbols_regex.findall(replaced_text) + operator_name_regex.findall(replaced_text) if op not in other_symbols):
                        return True
        return False

    def uses_unknown_operator(self, line, message):
        """Whether the statement on the given line uses a custom operator that an earlier error said isn't declared. Notes if the given
        message says that about one."""
        stmt = self.stmts[self.find(line)]
        text = "\n".join(self.original_lines[stmt.start:stmt.end + 1])
        is_used = any(op in text for op in self.unknown_operators)
        self.unknown_operators.update(unknown_operator_regex.findall(message))
        return is_used

    def is_clause(self, i):
        """Whether statement i goes with the one before it at the same indentation."""
        return clause_regex.match(self.stmts[i].text) is not None

    def is_misplaced_clause(self, i):
        """Whether statement i has to go with the one before it at the same indentation, but that isn't anything that it can go with."""
        prev = self.previous(i)
        return self.is_clause(i) and (prev is None or not is_header(self.stmts[prev]))

    def is_decorator(self, i):
        """Whether statement i is a decorator."""
        return self.stmts[i].text.startswith("@")

    def previous(self, i):
        """Get the index of the statement before statement i in the same block, or None if it's the first one."""
        j = i - 1
        while j >= 0 and self.stmts[j].indent > self.stmts[i].indent:
            j -= 1
        return j if j >= 0 and self.stmts[j].indent == self.stmts[i].indent else None

    def parent(self, i):
        """Get the index of the statement that starts the block that statement i is in, or None if there's none."""
        j = i - 1
        while j >= 0 and self.stmts[j].indent >= self.stmts[i].indent:
            j -= 1
        return j if j >= 0 else None

    def siblings_before(self, i):
        """Get the statements that are directly in the block that statement i is in and that come before it (whose indentation can be
        different from its, if it has a bad indent)."""
        parent = self.parent(i)
        if parent is None:
            return []
        block = self.stmts[parent + 1:i]
        return [stmt for stmt in block if stmt.indent <= block[0].indent]

    def whole_statement(self, i):
        """Get the (index of the first statement, index after the last one) of all of the statement that statement i is part of: its
        decorators, its block, and all of its clauses, such as an 'else'."""
        first = i
        while True:
            prev = self.previous(first)
            if prev is not None and (self.is_clause(first) or self.is_decorator(prev)):
                first = prev
            else:
                break
        last = self.end_of_block(i)
        while last < len(self.stmts) and self.stmts[last].indent == self.stmts[i].indent and (self.is_clause(last) or self.is_decorator(last - 1)):
            last = self.end_of_block(last)
        return first, last

    # ------------------------------------------------------------------------------------------------------------------- repairs

    def repair(self, line, message, is_in_header=False):
        """Replace the statement that has an error with the given message on the given line, where is_in_header is whether it's certain
        that the error isn't about anything in the block that the statement starts. Returns False if there's no telling what's an
        error after that."""
        i = self.find(line)
        if i < 0:
            return False
        stmt = self.stmts[i]
        unmatched = message.startswith("unmatched close")
        # (then all of the cases in the block have the same error, and it could be because of what's after them in the function)
        if message.startswith("'case <pattern>") and stmt.indent:
            while self.parent(i) is not None:
                i = self.parent(i)
            return self.replace(*self.whole_statement(i))
        # (an 'if x then y' followed by an 'else z', which is all part of the same expression)
        if message.endswith("since it continues on the next line)"):
            return self.replace(*self.whole_statement(i))
        if stmt.has_bad_indent:
            siblings = self.siblings_before(i)
            if siblings and siblings[0].indent > stmt.indent and (
                all(sibling.has_bad_indent for sibling in siblings[1:])
                # (then what should be in its block isn't)
                or siblings[0].opens_block and self.stmts[self.parent(i) + 2].indent <= siblings[0].indent
            ):
                # (then it could be the first statement in the block that's indented wrong rather than this one)
                return self.replace(*self.whole_statement(self.parent(i)))
            # (everything that's in the same block, since where that should have been isn't known)
            last = i + 1
            while last < len(self.stmts) and not (
                self.stmts[last].indent < stmt.indent and self.stmts[last].indent in stmt.levels and not self.is_misplaced_clause(last)
            ):
                last += 1
            first = i
            while first > 0 and self.is_decorator(first - 1):
                first -= 1
            if self.is_clause(i):
                # (what it goes with needs it)
                while first > 0 and not is_header(self.stmts[first - 1]):
                    first -= 1
                first = self.whole_statement(max(first - 1, 0))[0]
            if unmatched:
                # (it's probably in brackets that were meant to start on an earlier line)
                while first > 0 and self.stmts[first].indent >= stmt.indent:
                    first -= 1
            return self.replace(first, last)
        if unmatched and stmt.text[0] in close_chars:
            first = i
            while first > 0 and (self.stmts[first].indent > stmt.indent or self.stmts[first].text[0] in close_chars):
                first -= 1
            return self.replace(first, self.end_of_block(i))
        header = None if self.is_decorator(i) else self.get_header(i, is_in_header)
        if header is None:
            return self.replace(*self.whole_statement(i))
        last = i + 1
        if stmt.opens_block and not self.is_unfinished_assign(i) and self.end_of_block(i) == last:
            # (what should have been in its block could be what comes after it)
            while last < len(self.stmts) and self.stmts[last].indent == stmt.indent and not self.is_clause(last) and not definition_regex.match(self.stmts[last].text):
                last = self.whole_statement(last)[1]
        return self.replace(i, last, header)

    def expand_repair(self, n, line):
        """Replace more of the code around the given index into self.repairs, since that replacement caused an error on the given line.
        Returns False if there isn't any more to replace."""
        first, last = self.repairs[n]
        i = self.find(line)
        if i >= last:
            return self.replace(first, self.whole_statement(i)[1])
        whole_first, whole_last = self.whole_statement(first)
        # (a repair can go on past the end of the statement that it starts with)
        whole_last = max(whole_last, last)
        if (whole_first, whole_last) == (first, last) or last > first + 1 and whole_first == first:
            parent = self.parent(first)
            if parent is None:
                return False
            whole_first, whole_last = self.whole_statement(parent)
            whole_last = max(whole_last, last)
        return self.replace(whole_first, whole_last)

    def replace(self, first, last, replacement=None):
        """Replace the statements from index first up to index last with the given code (or else something that has no effect)."""
        while last < len(self.stmts) and self.stmts[last].text[0] in close_chars:
            last += 1
        while last < len(self.stmts) and self.is_decorator(last - 1):
            last = self.whole_statement(last)[1]
        while first > 0 and self.is_decorator(first - 1) and self.stmts[first - 1].indent != self.stmts[first].indent:
            first -= 1
        self.repairs = [(other_first, other_last) for other_first, other_last in self.repairs if other_last <= first or other_first >= last]
        self.repairs.append((first, last))
        start = self.stmts[first].start
        end = self.stmts[last - 1].end
        if replacement is None:
            is_decorated = first > 0 and self.is_decorator(first - 1) and self.stmts[first - 1].indent == self.stmts[first].indent
            replacement = "def _(): None" if is_decorated else "" if self.is_after_match_expr(first) else "None"
        self.lines[start:end + 1] = [self.get_indent_for(first) + replacement if replacement else ""] + [""] * (end - start)
        return True

    def get_indent_for(self, i):
        """Get the whitespace that statement i is indented with (or that it should have been, if it has a bad indent)."""
        stmt = self.stmts[i]
        indent = stmt.levels[-1] if stmt.has_bad_indent else stmt.indent
        while i >= 0 and self.stmts[i].indent != indent:
            i -= 1
        if i < 0:
            return ""
        line = self.original_lines[self.stmts[i].start]
        return line[:len(line) - len(line.lstrip())]

    def remove_unsure(self):
        """Remove everything that might be in a string that isn't one once the source is fixed (or the other way around), leaving
        what's before it. Returns False if nothing's left."""
        i = self.find(self.unsure_from)
        if i >= 0 and self.stmts[i].start < self.unsure_from:
            i += 1
        while 0 < i < len(self.stmts) and self.stmts[i].indent:
            i -= 1
        if 0 < i < len(self.stmts):
            i = self.whole_statement(i)[0]
        if i <= 0:
            return False
        start = self.stmts[i - 1].end + 1
        self.unsure_from = min(self.unsure_from, start)
        self.lines[start:] = [""] * (len(self.lines) - start)
        return True

    def has_operator(self, stmt):
        """Whether the given statement declares or imports a custom operator."""
        return any("operator" in line and operator_regex.search(line) for line in self.original_lines[stmt.start:stmt.end + 1])

    def get_header(self, i, is_in_header):
        """Get what to replace just statement i with so that what comes after it stays valid, or None if it all has to be replaced
        (see repair)."""
        stmt = self.stmts[i]
        has_block = self.end_of_block(i) > i + 1
        # (where its block starts isn't known)
        if has_block and not stmt.opens_block and (stmt.is_broken or stmt.end > stmt.start):
            return None
        if not is_in_header and has_block and self.has_cases(i):
            return None
        name_match = def_name_regex.search(stmt.text)
        parent = self.parent(i)
        if parent is not None and case_def_regex.match(self.stmts[parent].text):
            if stmt.text.startswith("type") and not has_block:
                return ""
            header = "case(0) =" if stmt.opens_block == "=" else "case(0):"
        elif has_block and self.has_cases(i) and not cases_header_regex.match(stmt.text):
            return None
        elif def_regex.match(stmt.text):
            header = ("async def " if async_def_regex.match(stmt.text) else "def ") + ("_" if name_match is None else name_match.group(1)) + ("() =" if stmt.opens_block == "=" else "():")
        else:
            match = header_regex.match(stmt.text)
            if match is None or re.match(r"[ \t]*(?:[=.,;)]|$)", stmt.text[match.end(2):]) and match.group(2) not in ("else", "try", "finally", "except"):
                # (without the 'where' of a match expression, what it's for is still one)
                is_where = stmt.text.startswith("where") and self.is_clause(i) and self.is_after_match_expr(i)
                return None if has_block or is_where or self.is_decorated(i) else "None"
            is_async, kind, name = match.groups()
            kind = " ".join(kind.split())
            if kind == "else" and name == "if":
                kind = "elif"
            # (these need something in their block, or, for a "match", it could be a destructuring assignment)
            if kind in ("match", "union") and not has_block:
                return "None"
            # (these can go without a block, so what's after it might not be in it)
            if has_block and not stmt.opens_block and kind in ("data", "union", "case"):
                return None
            # (what's wrong could be what's in it, since only some things can be)
            if has_block and not is_in_header and kind == "union":
                return None
            if kind == "case def":
                name = "_" if name_match is None else name_match.group(1)
            elif kind == "except" and name == "*":
                kind = "except*"
            if kind == "match" and not self.has_cases(i):
                # (as in 'match [a, b] in x:', whose block has statements in it)
                kind = "if"
            elif kind == "case":
                # (the cases of match expressions have a '=' rather than a ':')
                whole_first, whole_last = self.whole_statement(i)
                ends = set(other.opens_block for other in self.stmts[whole_first:whole_last] if other.indent == stmt.indent and self.is_case(other))
                if ends - set([""]) == set(["="]):
                    return "case 0 =" + ("" if has_block else " None")
                elif ":" not in ends:
                    return None
            header = header_replacements[kind].format(name=name if name and re.match(r"\w", name, re.U) else "_", is_async="async " if is_async else "")
        return header if has_block else header + " None"

    def is_case(self, stmt):
        """Whether the given statement is a case of a 'match' block."""
        return stmt.text.startswith("case") and clause_regex.match(stmt.text) is not None

    def has_misplaced_block(self, i):
        """Whether statement i has a block after it but doesn't start one, so what's in that could belong to something else."""
        return self.end_of_block(i) > i + 1 and not self.stmts[i].opens_block and not is_header(self.stmts[i])

    def is_after_match_expr(self, i):
        """Whether what comes before statement i is a match expression, which has to be the last thing in its function."""
        prev = self.previous(i)
        return prev is not None and match_header_regex.search(self.stmts[prev].text) is not None and any(
            self.is_case(stmt) and stmt.opens_block != ":" and " = " in stmt.text + " "
            for stmt in self.stmts[prev + 1:self.end_of_block(prev)]
            if stmt.indent == self.stmts[prev + 1].indent
        )

    def lacks_block(self, i):
        """Whether statement i starts a block that has nothing in it, or is just the docstring in one."""
        if self.stmts[i].text[0] in "\"'" and i > 0 and self.stmts[i - 1].opens_block and self.end_of_block(i - 1) == i + 1:
            i -= 1
        return bool(self.stmts[i].opens_block) and self.stmts[i + 1:i + 2] != [] and not self.is_unfinished_assign(i) and (
            self.end_of_block(i) == i + 1 or self.end_of_block(i) == i + 2 and self.stmts[i + 1].text[0] in "\"'"
        )

    def is_unfinished_assign(self, i):
        """Whether statement i is an assignment without a value, which has no block, unlike an unfinished assignment function."""
        return self.stmts[i].opens_block == "=" and not is_header(self.stmts[i])

    def has_cases(self, i):
        """Whether the block of statement i is made of cases, as in a 'match', rather than of any statements."""
        block = self.stmts[i + 1:self.end_of_block(i)]
        # (there can be a docstring first)
        if len(block) > 1 and block[0].text[0] in "\"'":
            block = block[1:]
        if block and any(self.is_case(stmt) or case_type_regex.match(stmt.text) for stmt in block if stmt.indent <= block[0].indent):
            return True
        # (as opposed to 'match [a, b] in x:', whose block has any statements in it)
        return match_header_regex.search(self.stmts[i].text) is not None and " in " not in self.stmts[i].text

    def is_decorated(self, i):
        """Whether statement i has a decorator."""
        prev = self.previous(i)
        return prev is not None and self.is_decorator(prev)

    def repair_near(self, line, message=""):
        """Get the index into self.repairs of what was replaced on the given line, or in the statement that starts there or goes with it
        (such as an 'if', for its 'else'), or on a line that the given message mentions, if anything was, or None if an error with that
        message there has nothing to do with what was replaced."""
        for ln in line_num_regex.findall(message):
            near = self.repair_near(int(ln) - 1)
            if near is not None:
                return near
        i = self.find(line)
        # (what should have been the last line of the function could have been replaced)
        if message.startswith("the last line of an assignment function"):
            func = i
            while func is not None and not def_regex.match(self.stmts[func].text):
                func = self.parent(func)
            if func is not None:
                for n, (first, last) in enumerate(self.repairs):
                    if func < last and first <= self.end_of_block(func):
                        return n
        is_misplaced = self.is_clause(i) and "must come right after" in message
        for n, (first, last) in enumerate(self.repairs):
            # (whether something can be indented depends on what comes before it, and it could be what should have been in the block of that)
            if first <= i < last or i == last and (self.has_misplaced_block(i) or self.lacks_block(last - 1)):
                return n
            if self.stmts[i].has_bad_indent and last <= i:
                has_header = last == first + 1 and self.stmts[first].opens_block
                if i == last or not has_header and all(stmt.indent > self.stmts[first].indent for stmt in self.stmts[last:i]):
                    return n
                # (it could be the statement before it that's indented wrong, and so ends the block that both of these are in)
                if self.stmts[i].indent == self.stmts[first].indent and self.stmts[i - 1].indent < self.stmts[i].indent and last == i - 1:
                    return n
        # (a 'case' at the same indentation as the 'match' before it was meant to be somewhere else, maybe in that)
        whole_first = self.whole_statement(i)[0]
        if self.stmts[i].text.startswith("case") and self.is_clause(i) and not self.is_clause(whole_first):
            for n, (first, last) in enumerate(self.repairs):
                if whole_first <= first < i:
                    return n
        for n, (first, last) in enumerate(self.repairs):
            around = first
            while around is not None:
                whole_first, whole_last = self.whole_statement(around)
                if whole_first <= i < whole_last and self.stmts[i].indent == self.stmts[around].indent and (i <= around or is_misplaced):
                    return n
                around = self.parent(around)
        return None

    # ------------------------------------------------------------------------------------------------------------------- top-level

    def clear_before(self, line):
        """Remove the top-level statements before the one on the given line, which have been parsed without finding any errors.
        Returns the index of the first line that's left."""
        i = self.find(line)
        while i > 0 and self.stmts[i].indent:
            i -= 1
        if i < 0:
            return 0
        first = self.whole_statement(i)[0]
        for stmt in self.stmts[:first]:
            # (what comes after custom operators are declared or imported, which can only be done at the top level, needs that)
            if stmt.indent or stmt.opens_block or stmt.text.startswith("@") or not self.has_operator(stmt):
                self.lines[stmt.start:stmt.end + 1] = [""] * (stmt.end + 1 - stmt.start)
        return self.stmts[first].start


# -----------------------------------------------------------------------------------------------------------------------
# FIXES:
# -----------------------------------------------------------------------------------------------------------------------

# the most lines of code to parse to check whether a fix works, and how many fixes to check for each error (fewer the more there is to
#  parse for each, since parsing all of it shouldn't take much longer than parsing a file does)
max_fix_lines = 50
max_fixes_checked = 40
min_fixes_checked = 5
max_fix_chars_checked = 20000

fix_token_regex = lazy_regex(
    r'''(?P<comment>\#[^\n]*)|(?P<string>[rbfutRBFUT]{0,2}(?:"""(?:\\.|[^\\])*?"""|\'\'\'(?:\\.|[^\\])*?\'\'\'|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'))'''
    + r'''|(?P<name>[^\W\d]\w*)|(?P<number>\d[\w.]*)|(?P<bracket>[()\[\]{}])|(?P<op>[,;`]|[^\s\w()\[\]{},;`"'#]+|["'])''',
    re.U | re.S,
)

# the keywords that a name could be a misspelling of (most common first)
typo_keywords = (
    "def", "for", "in", "if", "return", "import", "from", "not", "is", "and", "or", "as", "else", "elif", "class", "match", "case", "with", "while",
    "try", "except", "finally", "raise", "assert", "data", "lambda", "yield", "then", "where", "matches", "async", "await", "union", "type", "operator",
    "addpattern", "copyclosure", "del", "pass", "global", "nonlocal", "None", "True", "False", "final", "recursive", "break", "continue", "lazy",
)
# what other languages call them
keyword_aliases = {
    "fn": "def",
    "fun": "def",
    "func": "def",
    "function": "def",
    "of": "in",
    "elif": "if",
    "when": "if",
    "in": "from",
    "delete": "del",
}
# what each operator could have been meant to be
meant_ops = {
    ";": (":", ","),
    ":": ("=", "::", ","),
    "::": (":",),
    ".": (",",),
    ",": (".", ":"),
    "=": ("==", ":"),
    "==": ("=",),
    "=>": ("=", "->"),
    "->": ("=>",),
    "<-": ("in",),
    "-": ("->",),
    ">": ("->", "|>"),
    "|": ("|>",),
    "..": ("...", "."),
}
# keywords that start statements and can't be in the middle of one
only_stmt_start_keywords = (
    "assert", "return", "import", "raise", "del", "pass", "def", "class", "with", "try", "while", "global", "nonlocal", "break", "continue",
    "data", "union", "case", "match", "from", "for", "if", "async", "addpattern", "copyclosure", "type", "operator",
)


def is_typo_of(word, kwd):
    """Whether word is kwd with one character added, left out, or changed, two swapped, or the wrong capitalization."""
    if word.lower() == kwd.lower():
        return word != kwd
    if abs(len(word) - len(kwd)) > 1:
        return False
    i = 0
    while word[i:i + 1] == kwd[i:i + 1]:
        i += 1
    word_rest, kwd_rest = word[i:], kwd[i:]
    return (
        word_rest[1:] in (kwd_rest, kwd_rest[1:])
        or word_rest == kwd_rest[1:]
        or word_rest[:2] == kwd_rest[1::-1] and word_rest[2:] == kwd_rest[2:]
    )


# the keys on a keyboard, each row starting about half a key to the right of the one above
key_rows = ("1234567890", "qwertyuiop", "asdfghjkl;", "zxcvbnm,./")


def are_near_keys(char, other):
    """Whether the keys for the two given characters are next to each other."""
    positions = [
        (row_ind, row.index(c) + row_ind * 0.5)
        for c in (char.lower(), other.lower())
        for row_ind, row in enumerate(key_rows)
        if c in row
    ]
    return len(positions) == 2 and all(abs(pos - other_pos) <= 1 for pos, other_pos in zip(*positions))


def is_near_typo_of(word, kwd):
    """Whether word is_typo_of kwd without being a different character that isn't next to the right one on the keyboard, for words that are
    so short that they're likely to be something else, such as the 'xs' in 'f xs[0]', which isn't 'is'."""
    diffs = [(char, other) for char, other in zip(word, kwd) if char != other]
    return is_typo_of(word, kwd) and (len(word) != len(kwd) or len(diffs) != 1 or word.lower() == kwd.lower() or are_near_keys(*diffs[0]))


def typo_rank(name, other):
    """How unlikely it is that the given name was meant to be the other one (from 0 to 2), or None if there's no telling."""
    simple_name, simple_other = (word.lower().replace("_", "") for word in (name, other))
    if not simple_name or not simple_other or name == other:
        return None
    if simple_name == simple_other:
        # (a class and an instance of it are often named the same other than in the case of the first letter)
        return 0 if name[0] == other[0] else 1
    if not is_typo_of(name, other):
        return None
    if len(name) < 2 or len(other) < 2:
        # (as in 'x' for 'xs' or 'xx' for 'x')
        return 1 if name[0] == other[0] and (len(name) < 2 or name[1] in (name[0], "s")) else None
    changed = [(char, other_char) for char, other_char in zip(name, other) if char != other_char]
    if len(name) == len(other) and len(changed) == 1:
        # (different names are often that similar if they're short, and names with different numbers in them, like 'x1' and 'x2', always are)
        if len(name) < 5 and not (len(name) > 2 and are_near_keys(*changed[0])) or all(char.isdigit() for char in changed[0]):
            return None
        return 2
    return 1


def has_doubled_letter(name, other):
    """Whether name is the other one with one of its letters twice in a row."""
    return any(name[i] == name[i - 1] and name[:i] + name[i + 1:] == other for i in range(1, len(name)))


# (in a fixed order, since which one is suggested can depend on it)
suggested_builtins = tuple(
    name for name in coconut_specific_builtins + python_builtins + python_exceptions + coconut_exceptions if not name.startswith("_")
)


builtin_types = ("str", "int", "float", "bool", "bytes", "list", "dict", "set", "tuple", "object", "type", "complex", "frozenset")


def closest_names(name, name_sets, is_called, is_type=False):
    """Get the names that the given undefined name is the most likely to be a misspelling of, if any, from the given sets of the names that
    are defined where it is, innermost first, and the built-ins. is_called is whether it's used as a function, and is_type whether it's used as a type."""
    found = []  # [((how unlikely it is, how far out it's defined), name), ...]
    seen = set()
    for i, names in enumerate(name_sets):
        for other in sorted(names - seen):
            rank = None if abs(len(other) - len(name)) > 1 and "_" not in other + name or other.startswith("_coconut") else typo_rank(name, other)
            # (a class that isn't defined usually hasn't been imported, rather than being meant to be a variable that's named after it, as
            #  'Point' and 'point' often are)
            if rank is not None and (name[1:] != other[1:] or name[0].lower() != other[0].lower() or is_called and other[0].isupper()):
                found.append(((rank, i), other))
        seen |= names
    if len(name) > 2 or is_type:
        for other in suggested_builtins if len(name) > 2 else builtin_types:
            rank = None if other in seen or abs(len(other) - len(name)) > 1 and "_" not in other + name else typo_rank(name, other)
            # (what's called is more likely to be one of these, while, for example, 'lst' and 'maps' are likely names for something else)
            if rank == 2 and len(name) < 7:
                continue
            if rank == 1 and not is_called and not (is_type and other in builtin_types) and sorted(name) != sorted(other) and not has_doubled_letter(name, other):
                if len(name) < 5 or name == other + "s":
                    continue
            if rank is not None:
                found.append(((rank, len(name_sets)), other))
                # (some built-ins are in more than one of the lists)
                seen.add(other)
    if not found:
        return []
    best = min(key for key, _ in found)
    return [other for key, other in found if key == best]


# the keywords that can be suggested for an undefined name (the rest can be names too, so they'd be valid anywhere that a name is)
suggested_keywords = tuple(
    kwd for kwd in typo_keywords if kwd not in ("match", "case", "data", "then", "where", "type", "union", "operator", "addpattern", "copyclosure", "final", "recursive", "lazy")
)


def closest_keywords(name):
    """Get the keywords that the given undefined name could be a misspelling of, most likely first."""
    ranked = []
    for i, kwd in enumerate(suggested_keywords):
        rank = typo_rank(name, kwd) if len(name) > 1 else None
        # (nearly any short name is similar to these)
        if rank is None or len(kwd) == 2 and rank and sorted(name) != sorted(kwd) and set(name) != set(kwd):
            continue
        # (words like 'field' and 'white' are only one letter away from 'yield' and 'while', but not because of a slip on the keyboard)
        if rank == 2 and not any(are_near_keys(char, kwd_char) for char, kwd_char in zip(name, kwd) if char != kwd_char):
            continue
        ranked.append((rank, i, kwd))
    return [kwd for _, _, kwd in sorted(ranked)]


# what looks like a misspelled constant, but is just as likely to be something else
not_misspelled_constants = ("Nine", "Nome", "Trie")


def meant_constant(name, source=""):
    """Get which of None, True, and False the given name that a pattern in the given source binds, and that nothing uses, was probably
    meant to be, if any. This is a lot stricter than closest_keywords, since there's nothing wrong with names like 'one', 'Tue', or 'Nonce'."""
    meant = other_language_constants.get(name)
    if meant is None and len(name) >= 4 and name not in not_misspelled_constants:
        for const in ("None", "True", "False"):
            if name == const or name.lower() != const.lower() and not is_typo_of(name.lower(), const.lower()):
                continue
            if (
                # the same letters, as in 'NONE' or 'ture'
                sorted(name.lower()) == sorted(const.lower())
                or name[0] == const[0] and is_near_typo_of(name, const) and (len(name) <= len(const) or has_doubled_letter(name, const))
            ):
                meant = const
                break
    # (what comes after an 'as' or a '*' can only be a name)
    if meant is None or re.search(r"(?:(?<![\w.])as[ \t]+|\*[ \t]*)" + name + r"\b", source, re.U):
        return None
    return meant


class Fix(object):
    """A change to one token of a statement that could fix the error in it."""
    __slots__ = ("message", "start", "end", "new", "loc", "suggestion", "has_block")

    def __init__(self, message, start, end, new, loc, suggestion=None, has_block=True):
        self.message = message  # what the error should say if this is what fixes it
        # what to replace, and what with
        self.start = start
        self.end = end
        self.new = new
        self.loc = loc  # the (start, end) of what the error should point at
        self.suggestion = suggestion
        self.has_block = has_block  # whether what the statement's block is in is still there


class FixFinder(object):
    """Finds changes to one token that could fix the statement at the given line and column of the source code that the given SourceRepairer
    is for, which is where the parser stopped, and the code around it that's needed to check whether they do."""

    def __init__(self, repairer, line, col):
        self.repairer = repairer
        self.lines = repairer.original_lines
        self.stmts = repairer.stmts
        self.ind = repairer.find(line)
        self.before = self.block = self.after = None
        if self.ind < 0:
            return
        self.stmt = self.stmts[self.ind]
        self.text = "\n".join(self.lines[self.stmt.start:self.stmt.end + 1])
        if self.stmt.is_broken or self.stmt.has_bad_indent or not self.stmt.start <= line <= self.stmt.end:
            return
        self.stop_loc = sum(len(self.lines[i]) + 1 for i in range(self.stmt.start, line)) + col
        self.find_context()

    # ------------------------------------------------------------------------------------------------------------------ context

    def source_of(self, first, last):
        """Get the lines of the statements from index first up to index last."""
        return [] if first >= last else list(self.lines[self.stmts[first].start:self.stmts[last - 1].end + 1])

    def indent_of(self, i):
        """Get the whitespace that statement i is indented with."""
        line = self.lines[self.stmts[i].start]
        return line[:len(line) - len(line.lstrip())]

    def find_context(self):
        """Find the lines that have to go before and after the statement for it to mean what it does in the whole code: just the headers of
        the blocks that it's in, the clauses that it goes with, and its own block."""
        repairer, i = self.repairer, self.ind
        first = i
        if repairer.is_clause(i) and not repairer.is_case(self.stmt):
            first = repairer.whole_statement(i)[0]
        while first > 0 and repairer.is_decorator(first - 1) and self.stmts[first - 1].indent == self.stmt.indent:
            first -= 1
        before = [self.source_of(first, i)]
        block, after = [], []

        # its block, or as much of the start of it as there's room for
        room = max_fix_lines - (self.stmt.end - self.stmt.start) - len(before[0])
        block_end = repairer.end_of_block(i)
        last = i + 1
        while last < block_end:
            next_last = repairer.end_of_block(last)
            if self.stmts[next_last - 1].end - self.stmt.end > room:
                if last == i + 1:
                    return
                if self.stmt.opens_block != ":":
                    block.append(self.indent_of(i + 1) + "None")
                break
            last = next_last
        block = self.source_of(i + 1, last) + block
        # (a 'case def' needs at least one case)
        parent = repairer.parent(i)
        if parent is not None and case_def_regex.match(self.stmts[parent].text) and not repairer.is_clause(i):
            after.append(self.indent_of(i) + "case() = None")

        # the headers of the blocks that it's in
        inner, outer = i, repairer.parent(i)
        while outer is not None:
            stmt = self.stmts[outer]
            if stmt.is_broken or stmt.has_bad_indent:
                return
            if stmt.text.startswith("try") or repairer.is_clause(outer) and not repairer.is_case(stmt):
                before.insert(0, [self.indent_of(outer) + "if True:"])
            else:
                # (a union needs at least one variant)
                if stmt.text.startswith("union"):
                    before.insert(0, [self.indent_of(inner) + "data _()"])
                before.insert(0, self.source_of(outer, outer + 1))
                # (the last thing in an assignment function has to be an expression)
                if stmt.opens_block == "=" and repairer.end_of_block(inner) < repairer.end_of_block(outer):
                    after.append(self.indent_of(inner) + "None")
            inner, outer = outer, repairer.parent(outer)
        before = [
            line for stmt in self.stmts[:inner]
            if not stmt.indent and not stmt.opens_block and repairer.has_operator(stmt)
            for line in self.lines[stmt.start:stmt.end + 1]
        ] + [line for lines in before for line in lines]
        if len(before) + len(block) + len(after) <= 2 * max_fix_lines:
            self.before, self.block, self.after = before, block, after

    def get_code(self, fix=None):
        """Get the code to parse to check whether the given fix works, or to get the error that it's for."""
        text = self.text if fix is None else self.text[:fix.start] + fix.new + self.text[fix.end:]
        block = self.block if fix is None or fix.has_block else []
        return "\n".join(self.before + [text] + block + self.after) + "\n"

    @property
    def line_diff(self):
        """How many lines further into the source code the statement and its block are than they are in get_code()."""
        return self.stmt.start - len(self.before)

    @property
    def max_fixes(self):
        """How many fixes to check."""
        return max(min(max_fix_chars_checked // len(self.get_code()), max_fixes_checked), min_fixes_checked)

    @property
    def in_function(self):
        """Whether the statement is in a function."""
        return any(in_def_regex.search(line) for line in self.before + [self.text[:self.stop_loc]])

    @property
    def in_loop(self):
        """Whether the statement is in a loop."""
        return any(loop_regex.match(line) for line in self.before + [self.text[:self.stop_loc]])

    def get_line_col(self, loc):
        """Get the line and column in the source code of a location in the statement."""
        before = self.text[:loc]
        return self.stmt.start + before.count("\n"), loc - (before.rfind("\n") + 1)

    # -------------------------------------------------------------------------------------------------------------------- fixes

    def get_tokens(self):
        """Get the (kind, text, start, end) of each token of the statement."""
        return [
            (match.lastgroup, match.group(), match.start(), match.end())
            for match in fix_token_regex.finditer(self.text)
            if match.lastgroup != "comment"
        ]

    def get_meant_kwds(self, name):
        """Get the keywords that the given name could be a misspelling of, most likely first."""
        kwds = [kwd for kwd in typo_keywords if (is_typo_of if len(kwd) > 2 else is_near_typo_of)(name, kwd)]
        # (not if it's used anywhere else, or is a builtin, as in 'int x = 5')
        if kwds and all(kwd.lower() != name.lower() for kwd in kwds) and (
            name in all_builtins or name in python_builtins or len(re.findall(r"\b" + re.escape(name) + r"\b", "\n".join(self.lines), re.U)) > 1
        ):
            return []
        same_kwds = [kwd for kwd in kwds if kwd.lower() == name.lower()]
        return same_kwds or kwds

    def get_clear_fixes(self):
        """Get the fixes to check for mistakes that are clear enough that, if fixing one works, it's what's wrong, even if there's another
        explanation for where the parser stopped."""
        tokens = self.get_tokens()
        if not tokens:
            return []
        fixes = []
        first_text = tokens[0][1]
        is_def = first_text in ("def", "match", "addpattern", "async", "case", "copyclosure", "recursive", "yield")
        next_indent = self.indent_of(self.ind + 1) if self.ind + 1 < len(self.stmts) else ""
        starts_block = self.stmt.opens_block or self.ind + 1 < len(self.stmts) and self.stmts[self.ind + 1].indent > self.stmt.indent
        block_indent = next_indent if starts_block else self.indent_of(self.ind) + " " * tabideal

        # a missing 'def' or 'class' after a decorator
        if self.repairer.is_decorator(self.ind - 1) and tokens[0][0] == "name" and first_text not in typo_keywords:
            start, end = tokens[0][2:]
            for kwd in ("class", "data", "def") if first_text[:1].isupper() else ("def", "class"):
                fixes.append(Fix("expected '" + kwd + "' before '" + first_text + "'", start, start, kwd + " ", (start, end), (first_text, kwd + " " + first_text)))

        depth = 0
        for i, (kind, text, start, end) in enumerate(tokens):
            last_kind, last_text = tokens[i - 1][:2] if i else (None, None)
            next_kind = tokens[i + 1][0] if i + 1 < len(tokens) else None
            if kind == "bracket":
                depth += 1 if text in open_chars else -1
            # (as in 'x iif y', where the names next to each other can't mean anything)
            elif kind == "name" and text not in typo_keywords and last_text != "." and (
                not i or next_kind in ("name", "number", "string") or last_kind == "name" and last_text not in typo_keywords
            ):
                for kwd in self.get_meant_kwds(text):
                    if len(text) > 1:
                        fixes.append(Fix("did you mean '" + kwd + "'?", start, end, kwd, (start, end), (text, kwd)))
                if text in keyword_aliases:
                    kwd = keyword_aliases[text]
                    fixes.append(Fix("expected '" + kwd + "' instead of '" + text + "'", start, end, kwd, (start, end), (text, kwd)))
            # (as in 'def f(x) == x')
            elif text == "==" and not depth and is_def:
                fixes.append(Fix("expected '=' instead of '=='", start, end, "=", (start, end), (text, "=")))
            # (as in 'def f(x=>0)')
            elif text == "=>" and depth == 1 and (is_def or first_text == "data") and i > 1 and tokens[i - 2][1] in ("(", ","):
                fixes.append(Fix("expected '=' instead of '=>'", start, end, "=", (start, end), (text, "=")))
            # (as in 'def f(x) = match x: case 0 = 1', or 'if x: y()' followed by the rest of the block)
            elif last_text == ":" and not depth and start > tokens[i - 1][3] and (
                text == "case" or starts_block and (text not in only_stmt_start_keywords or tokens[-1][1] in (":", "="))
            ):
                shown = "a string" if kind == "string" else "'" + text + "'"
                fixes.append(Fix("expected a new line before " + shown, start, start, "\n" + block_indent, (start, end)))
            # (as in 'if x;')
            elif text == ";" and i == len(tokens) - 1 and starts_block:
                fixes.append(Fix("expected ':' instead of ';'", start, end, ":", (start, end), (text, ":")))

        # (as in 'x = y + 1 with:' followed by an indented 'y = 2')
        if starts_block and next_indent and len(tokens) > 3 and tokens[-1][1] == ":" and tokens[1][1] == "=" and re.match(r"def\b|\w+ *=(?!=)", self.stmts[self.ind + 1].text, re.U):
            text, start, end = tokens[-2][1:]
            if text in ("with", "when", "given", "let"):
                fixes.append(Fix("expected 'where' instead of '" + text + "'", start, end, "where", (start, end), (text, "where")))
            elif text != "where":
                start, end = tokens[-1][2:]
                fixes.append(Fix("expected 'where' before ':'", start, start, " where", (start, end), (":", " where:")))
        return fixes[:self.max_fixes]

    def get_fixes(self):
        """Get the fixes to check, starting with the most likely ones."""
        tokens = self.get_tokens()
        stop = 0
        while stop < len(tokens) and tokens[stop][3] <= self.stop_loc:
            stop += 1
        fixes = []  # [((how likely it is, how far it is from where the parser stopped), fix), ...]

        def show(i):
            kind, text = tokens[i][:2]
            return "a string" if kind == "string" else "'" + text + "'"

        def text_of(i):
            return tokens[i][1] if 0 <= i < len(tokens) else None

        def replace(rank, i, new, message=None):
            text, start, end = tokens[i][1:]
            message = "expected '" + new + "' instead of '" + text + "'" if message is None else message
            fixes.append(((rank, abs(i - stop)), Fix(message, start, end, new, (start, end), (text, new))))

        def insert(rank, i, new, message=None):
            if i < len(tokens) and tokens[i][1] != new:
                text, start, end = tokens[i][1:]
                message = "expected '" + new + "' before " + show(i) if message is None else message
                fixes.append(((rank, abs(i - stop)), Fix(message, start, start, new + " ", (start, end), None if "\n" in text else (text, new + " " + text))))

        def delete(rank, i):
            start, end = tokens[i][2:]
            fixes.append(((rank, abs(i - stop)), Fix("unexpected " + show(i), start, end, "", (start, end), (tokens[i][1], ""))))

        in_stmt = range(len(tokens))
        texts = [token[1] for token in tokens]
        near = [i for i in range(stop, max(stop - 8, -1), -1) if i in in_stmt]
        near += [i for i in in_stmt[:4] if i not in near]

        for i in near:
            kind, text = tokens[i][:2]
            if kind != "name" or text_of(i - 1) == ".":
                continue
            if text in keyword_aliases:
                replace(1, i, keyword_aliases[text])
            elif text not in typo_keywords:
                for kwd in self.get_meant_kwds(text):
                    replace((0 if text.lower() == kwd.lower() else 1) if len(text) > 1 else 9, i, kwd, "did you mean '" + kwd + "'?")

        for i in near:
            kind, text, start, end = tokens[i]
            space_before, space_after = (not self.text[loc:loc + 1].strip() for loc in (start - 1, end))
            is_in_brackets = self.text[:start].count("(") + self.text[:start].count("[") + self.text[:start].count("{") > (
                self.text[:start].count(")") + self.text[:start].count("]") + self.text[:start].count("}")
            )
            # (as in '1. 2', where the '.' is part of the number)
            if kind == "number" and text.endswith(".") and space_after and is_in_brackets:
                fixes.append(((1, abs(i - stop)), Fix("expected ',' instead of '.'", end - 1, end, ",", (end - 1, end), (".", ","))))
            if kind != "op" or i < stop - 3 and text != "::":
                continue
            # (one of two in a row is more likely to be what shouldn't be there)
            if text_of(i + 1) in ("=", ":", ",") and text not in ("=", ":", ",", ".", "`", "?", "...", "*"):
                delete(2, i)
            if i and (tokens[i - 1][0] == "op" and text_of(i - 1) not in ("`", "?", "...") or tokens[i - 1][1] in open_chars) or text == ":" and not space_before and not space_after:
                delete(2, i)
            for new in meant_ops.get(text, ()):
                if text == "." and not is_in_brackets or text == "," and new == "." and (space_before or space_after):
                    continue
                # (a '.' is hardly ever followed by a space)
                rank = 1 if text == "." and space_after and not space_before else 3
                # (a statement that assigns something is hardly ever meant to compare it)
                if text == "=" and new == "==" and not is_in_brackets and texts[0] not in typo_keywords:
                    rank = 6
                if i < stop - 1 and rank > 1 and text not in (";", "::"):
                    continue
                replace(rank, i, new)
            if len(text) > 1 and text not in meant_ops and len(set(text)) == 1:
                replace(3, i, text[0])
            elif text == ".=":
                replace(3, i, ".==")
            # (as in '? ?')
            if text == text_of(i - 1):
                start = tokens[i - 1][2]
                fixes.append(((1, 0), Fix("'" + 2 * text + "' can't have a space in it", start, end, 2 * text, (start, end), (self.text[start:end], 2 * text))))

        def new_line_before(rank, i, **kwargs):
            start = tokens[i][2]
            fixes.append(((rank, abs(i - stop)), Fix(
                "expected ';' or a new line before " + show(i), start, start, "\n" + self.indent_of(self.ind), tokens[i][2:], **kwargs
            )))

        if 0 < stop < len(tokens):
            is_new_stmt = tokens[stop][0] == "name" and tokens[stop][1] in only_stmt_start_keywords
            new_line_before(4 if is_new_stmt else 9, stop)
            # (or a statement could have gone on past where it was supposed to end, as in 'x = f() if y:')
            for i in range(stop - 1, 0, -1):
                if tokens[i][0] == "name" and tokens[i][1] in only_stmt_start_keywords and stop - i < 8:
                    new_line_before(8, i)
            # (as in 'x = 1 y = 2')
            if text_of(stop) == "=" and stop > 1 and tokens[stop - 1][0] == "name" and tokens[stop - 2][0] != "op" and (
                text_of(stop - 2) not in typo_keywords or text_of(stop - 2) in ("None", "True", "False")
            ):
                new_line_before(2, stop - 1)
            # (since what comes after it could go with something else, all that needs to be fine is everything before it)
            if is_new_stmt or tokens[stop][1] in ("elif", "else", "except", "finally"):
                fixes.append(((7, 0), Fix(
                    "expected a new line before " + show(stop), tokens[stop][2], len(self.text), "", tokens[stop][2:], has_block=False,
                )))

        # a missing keyword
        if self.stmt.opens_block == ":" and len(self.stmts) > self.ind + 1 and self.repairer.has_cases(self.ind):
            for i in in_stmt:
                if i and texts[i - 1] in ("=", "return", "=>"):
                    insert(5, i, "match")
            insert(5, 0, "match")
        colon = min(stop, len(tokens) - 1)
        if text_of(colon) == ":" and (texts[0] not in typo_keywords or texts[0] in ("return", "case", "yield", "assert")):
            insert(5, colon, "where")
        if text_of(0) == "from" and "import" not in texts:
            insert(5, stop, "import")
        if "from" in texts:
            insert(5, 0, "data")
        if text_of(0) == ":":
            insert(5, 0, "else")
        parent = self.repairer.parent(self.ind)
        if parent is not None and self.repairer.has_cases(parent):
            insert(5, 0, "case")
        for i in in_stmt:
            if text_of(i - 2) == "for" and texts[i] != "in":
                insert(5, i, "in")
            if text_of(i + 1) == "in" and text_of(i - 1) != "for" and tokens[i][0] == "name":
                insert(5, i, "for")
            if text_of(stop) == "then" and text_of(i - 1) in ("=", "=>", "(", ",", "[", "else", "return"):
                insert(5, i, "if")
        if text_of(stop) == "else" and stop > 1:
            insert(5, stop - 1, "if")
        if "match" in texts[:stop] or "for" in texts[:stop]:
            insert(5, stop, "in")
        for i in (stop, stop - 1, stop - 2, 0):
            if i in in_stmt and tokens[i][0] == "name" and (self.stmt.opens_block or "=" in texts[i:]):
                insert(5, i, "def")
        if not self.stmt.opens_block and tokens:
            end = tokens[-1][3]
            fixes.append(((5, 0), Fix("expected ':' at the end of the line", end, end, ":", (end, end))))
        if 0 < stop < len(tokens):
            if tokens[stop][1] not in typo_keywords:
                insert(5, stop, "=")
            # (as in '{1 2}' or '[1 2]')
            if tokens[stop - 1][0] != "op" and tokens[stop][0] in ("name", "number", "string") and tokens[stop][1] not in typo_keywords:
                insert(5, stop, ":")
                insert(5, stop, ",", "expected ',' or an operator before " + show(stop))
            else:
                insert(9, stop, ",")
            if texts[stop - 1] in close_chars and tokens[stop][0] == "name" and tokens[stop][2] == tokens[stop - 1][3]:
                start = tokens[stop][2]
                fixes.append(((5, 0), Fix("expected '.' before " + show(stop), start, start, ".", tokens[stop][2:], (texts[stop], "." + texts[stop]))))

        # tokens in the wrong order, or that shouldn't be there
        for i in (stop, stop - 1, stop + 1):
            if i in in_stmt and i - 1 in in_stmt and texts[i] != texts[i - 1]:
                start, end = tokens[i - 1][2], tokens[i][3]
                swapped = texts[i] + self.text[tokens[i - 1][3]:tokens[i][2]] + texts[i - 1]
                # (a statement that's just a name is more likely to be the start of the one after it)
                rank = 3 if i == 1 and texts[1] in only_stmt_start_keywords else 6
                fixes.append(((rank, abs(i - stop)), Fix(
                    "expected " + show(i) + " before " + show(i - 1), start, end, (" " if i > 1 else "") + swapped + " ", (start, end), (self.text[start:end], swapped),
                )))
        for i in range(stop, stop - 4, -1):
            if i in in_stmt and tokens[i][0] != "bracket":
                delete(7, i)

        # (sorting only by how likely each of them is, since that never changes the order of ones that are just as likely)
        fixes.sort(key=lambda item: item[0])
        return (self.get_clear_fixes() + [fix for _, fix in fixes])[:self.max_fixes]


def get_fix_finders(lines, line, col, clear_only=False):
    """Get a FixFinder for each of the statements in the source code (a list of lines) that could be what's wrong if the parser stopped at
    the given line and column."""
    repairer = SourceRepairer(lines)
    finders = [FixFinder(repairer, line, col)]
    # (the first thing in a block can be where the parser finds out that the header of the block isn't what it could have been)
    parent = repairer.parent(finders[0].ind) if finders[0].ind >= 0 else None
    if parent == finders[0].ind - 1 and line == repairer.stmts[parent + 1].start:
        header = repairer.stmts[parent]
        finders.append(FixFinder(repairer, header.end, len(lines[header.end])))
    if clear_only and finders[0].ind >= 0:
        # (and the parser can go on past the end of what's wrong, or not get past the decorators before it)
        other_ind = finders[0].ind - 1
        while repairer.is_decorator(other_ind + 1) and other_ind + 2 < len(repairer.stmts):
            other_ind += 1
        if other_ind >= finders[0].ind:
            other_ind += 1
        if other_ind >= 0 and (other_ind > finders[0].ind or len(finders) == 1):
            other_stmt = repairer.stmts[other_ind]
            finders.append(FixFinder(repairer, other_stmt.end, len(lines[other_stmt.end])))
    return [finder for finder in finders if finder.before is not None]

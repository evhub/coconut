#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: The Coconut code formatter (coconut --format, python -m coconut.formatter).

The formatter only changes layout (and deprecated syntax that has a direct replacement, along with
syntax that Coconut warns about where a clearer way to write it can't be anything other than what was
meant: see fix_deprecated_syntax, and nested calls that are clearer as pipelines: see make_clearer): it
re-indents blocks with four spaces (and the contents of brackets that end their lines), normalizes the spacing around operators (including custom operators, which it
finds the same way the compiler does), commas, brackets, and comments, removes trailing whitespace, and
normalizes blank lines (as in PEP 8 and Black). It splits pipelines with two or more pipes so that
each step is on its own line, in parentheses, and splits lines that are 90 characters or longer (or
the line-length in [tool.coconut], or --line-length) the way Black does (adding parentheses and
trailing commas where needed); otherwise, it doesn't wrap or join lines. As in Black, it leaves the
lines from a # fmt: off comment to a # fmt: on comment, and statements with # fmt: skip at the end of a
line, as they are. It can also format only the statements on some lines (as editors do to format a
selection), leaving the rest exactly as it is.

Every result is checked by compiling both the original and the formatted code and comparing
the Python they compile to (and the strings and comments in them), so formatting never changes
what code does. If a change to the spacing of a line would, that line's spacing is left as it was
(and likewise for splitting a line or pipeline, or replacing syntax).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import io
import ast
import sys
import tokenize as py_tokenize
import warnings
import threading
from collections import Counter, OrderedDict

from coconut.terminal import logger
from coconut.constants import (
    default_encoding,
    reserved_vars,
    allow_explicit_keyword_vars,
    specific_targets,
    default_format_line_length,
    byte_order_mark,
    delimiter_symbols,
    comment_chars,
    new_operators,
    deprecated_builtin_aliases,
    deprecated_builtin_replacements,
)
from coconut.util import (
    exiting_on_closed_output,
    get_source_encoding,
    OperatorImportFinder,
    is_nonword_name_char,
    nonword_name_start_chars,
)
from coconut.exceptions import (
    CoconutException,
    CoconutSyntaxError,
    CoconutTargetError,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

indent_unit = " " * 4

# soft keywords that come before patterns
pattern_soft_keywords = frozenset(("match", "case", "cases"))

# keywords that can be written with a colon before them to force them to be keywords (e.g. :match)
explicit_prefix_keywords = frozenset(reserved_vars + allow_explicit_keyword_vars)
# which of those can come after an operand, as in '(x :matches (1, 2))'
after_operand_keywords = frozenset(("matches", "then", "where", "async"))

# token kinds
NAME = "name"
CUSTOM_OP = "custom op"
# a custom operator along with the = after it, as in x <op>= y
CUSTOM_AUGASSIGN = "custom op assignment"
custom_op_kinds = (CUSTOM_OP, CUSTOM_AUGASSIGN)
KEYWORD = "keyword"
NUMBER = "number"
STRING = "string"
PASSTHROUGH = "passthrough"
LINE_PASSTHROUGH = "line passthrough"
OP = "op"
OPEN = "open"
CLOSE = "close"
COMMA = "comma"
SEMI = "semicolon"
COLON = "colon"
DOT = "dot"
COMMENT = "comment"
BACKSLASH = "backslash"
NEWLINE = "newline"

# the spacing between two tokens when it should stay as it was (collapsed to a single space)
PRESERVE = None

# keywords that are always keywords (soft keywords like match, case, and data are names here,
#  so that the spacing around them is left as it is)
hard_keywords = frozenset((
    "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif", "else",
    "except", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal", "not",
    "or", "pass", "raise", "return", "try", "while", "with", "yield", "\u03bb",
))
lambda_keywords = ("lambda", "\u03bb")

# operators that can be unary as well as binary
maybe_unary_ops = frozenset(("-", "+", "*", "**", "@"))
# operators that are only ever unary
unary_only_ops = frozenset(("~", "\u207b", "\xac"))
# operators that are atoms (Ellipsis)
atom_ops = frozenset(("...", "\u2026"))
# operators that don't get spaces around them in operator sections with simple operands, as in (.+1)
section_ops = frozenset((
    "+", "-", "*", "/", "//", "%", "**", "@", "&", "|", "^", "<<", ">>", "<", ">", "<=", ">=", "==", "!=",
    "\xd7", "\u2191", "\xf7", "\xf7/", "\u2260", "\xac=", "\u2264", "\u2286", "\u2265", "\u2287",
    "\u228a", "\u228b", "\u2229", "\u222a", "\xab", "\xbb",
))
unary_signs = ("-", "+", "~", "\u207b")

_pipes = ("|>", "|*>", "|**>", "<|", "<*|", "<**|", "|?>", "|?*>", "|?**>", "<?|", "<*?|", "<**?|")
_compositions = ("..", "..>", "<..", "..*>", "<*..", "..**>", "<**..", "..?>", "<?..", "..?*>", "<*?..", "..?**>", "<**?..")
_unicode_ops = (
    "\u21d2", "\u2192", "\xd7", "\u2191", "\xf7/", "\xf7", "\u207b", "\u2260", "\xac=", "\u2264", "\u2286", "\u2265",
    "\u2287", "\u228a", "\u228b", "\u2229", "\u222a", "\xab", "\xbb", "\u2026", "\u21a6", "\u21a4", "*\u21a6",
    "\u21a4*", "**\u21a6", "\u21a4**", "?\u21a6", "\u21a4?", "?*\u21a6", "\u21a4*?", "?**\u21a6", "\u21a4**?",
    "\u2218", "\u2218>", "<\u2218", "\u2218*>", "<*\u2218", "\u2218**>", "<**\u2218", "\u2218?>", "<?\u2218",
    "\u2218?*>", "<*?\u2218", "\u2218?**>", "<**?\u2218",
)
# the operators that can have an = after them, as in x |>= f
_augmentable = (
    _pipes + _compositions + ("**", "//", "<<", ">>", "??", "::", "+", "-", "*", "/", "%", "@", "&", "|", "^")
    + tuple(op for op in _unicode_ops if op not in (
        "\u21d2", "\u2192", "\u207b", "\u2260", "\xac=", "\u2264", "\u2286", "\u2265", "\u2287", "\u228a", "\u228b", "\u2026",
    ))
)
builtin_ops = frozenset(
    _pipes + _compositions + _unicode_ops
    + tuple(op + "=" for op in _augmentable)
    + ("...", "==", "!=", "<=", ">=", "->", "=>", ":=", "??", "?.", "&:", "::", "**", "//", "<<", ">>", "<>")
)
max_builtin_op_len = max(len(op) for op in builtin_ops)
# what can start an operand of an infix function or custom operator, besides names, numbers, strings, and brackets
operand_start_ops = frozenset(unary_signs) | unary_only_ops | atom_ops
operand_start_keywords = frozenset(("await", "def", "async") + lambda_keywords)

# (scan_name uses these to find all of a name, since names can have characters in them that \w doesn't match)
name_start_regex = re.compile(r"\\?(?:[^\W\d]|[" + nonword_name_start_chars + r"])\w*", re.U)
word_regex = re.compile(r"\w+", re.U)
number_regex = re.compile(
    r"0[xX](?:_?[0-9a-fA-F])+[lL]?"
    r"|0[oO](?:_?[0-7])+[lL]?"
    r"|0[bB](?:_?[01])+[lL]?"
    # (the . of 1..> is part of the ..>)
    r"|(?:\d(?:_?\d)*(?:\.(?!\.\??\*{0,2}>)(?:\d(?:_?\d)*)?)?|\.\d(?:_?\d)*)(?:[eE\u23e8][+-]?\d(?:_?\d)*)?[jJ]?",
    re.U,
)
whitespace_regex = re.compile(r"[ \t\x0c]+")
# string prefixes (including Coconut's d for dedented strings)
string_prefix_regex = re.compile(r"[rRbBuUfFtTdD]{1,4}\Z")
string_prefix_before_regex = re.compile(r"(?<!\w)[rRbBuUfFtTdD]{1,4}\Z", re.U)
word_char_regex = re.compile(r"\w", re.U)
# where strings, comments, passthroughs, and infix functions in backticks can start
literal_start_regex = re.compile(r"[\"'#`\\]")
leading_ws_regex = re.compile(r"[ \t]*")
# what matters for finding the end of an infix function in backticks (see closing_backtick)
backtick_or_paren_regex = re.compile(r"[`()\n]")
# what a line of code is replaced with where it has a string, comment, or passthrough to find the custom operators in it
#  (a character that none of them can be made of)
literal_mask = '"'

# custom operators are found the same way the compiler finds them (in Compiler.operator_proc), line by line:
#  'operator <op>' lines and 'operator <op>' in the names of a from import declare <op> for what's after them
operator_stmt_regex = re.compile(r":?operator\b(?=\s)(.*)", re.U)
#  and a declared operator is one wherever it comes after the start of the line, whitespace, a word boundary, or a
#  delimiter and before whitespace, a word boundary, the end of the line, or a delimiter
custom_op_delimiters = frozenset(delimiter_symbols)
_any_delimiter = "|".join(re.escape(sym) for sym in delimiter_symbols)
custom_op_before = r"(^|\s|(?<!\\)\b|" + _any_delimiter + r")"
custom_op_after = r"(?=\s|\b|$|" + _any_delimiter + r")"
# the operators that can't be declared as custom operators (the same as the compiler's Grammar.existing_operator_regex)
existing_operator_regex = re.compile(r"([.;\\]|([+-=@%^&|*:,/<>~]|\*\*|//|>>|<<)=?|!=|" + r"|".join(new_operators) + r")$", re.U)

# what statements that define functions and classes start with
def_keywords = frozenset(("def", "class", "data", "union"))
def_modifiers = frozenset(("async", "match", "addpattern", "case", "copyclosure", "recursive", "yield"))

# the most blank lines allowed in a row at the top level and in indented blocks
max_top_level_blank_lines = 2
max_nested_blank_lines = 1

# the most times to compile partially formatted code while looking for the lines whose spacing can't be changed
max_fallback_attempts = 48

# pipelines with at least this many pipes get each step on its own line
min_pipes_to_split = 2
pipe_ops = frozenset(_pipes + (
    "\u21a6", "\u21a4", "*\u21a6", "\u21a4*", "**\u21a6", "\u21a4**",
    "?\u21a6", "\u21a4?", "?*\u21a6", "\u21a4*?", "?**\u21a6", "\u21a4**?",
))
# operators that bind less tightly than pipes (or end an expression), so a pipeline next to one isn't the whole expression
lower_than_pipe_ops = frozenset((
    "==", "!=", "<", ">", "<=", ">=", "\u2260", "\xac=", "\u2264", "\u2265", "\u2286", "\u2287", "\u228a", "\u228b",
    "=>", "\u21d2", "->", "\u2192", ":=",
))
# words that bind less tightly than pipes or start something a pipeline can't simply be split out of
#  (soft keywords included, unless they can only be names; see LineWrapper.is_name)
lower_than_pipe_words = frozenset((
    "if", "else", "then", "not", "and", "or", "in", "is", "lambda", "\u03bb", "for", "async", "def", "where",
    "yield", "return", "match", "matches", "case", "cases", "import", "from", "del", "global", "nonlocal",
    "raise", "pass", "break", "continue", "class", "data", "union", "with", "while", "try", "except", "finally",
))
# words that start pattern matching, which shows the line it's on in its errors (soft keywords included, unless they can only be names)
pattern_matching_words = frozenset(("match", "case", "cases", "addpattern"))
# what ends the target of an item of a with statement
with_target_ends = frozenset((",", ")", ":"))
# operators and keywords that a soft keyword right before them has to be a name for (rather than them starting a pattern or value)
after_name_words = frozenset((
    "=", "and", "or", "in", "else", "for", "/", "//", "%", "|", "&", "^", "<<", ">>", "??", "::", "$",
)) | (lower_than_pipe_ops - frozenset(("==",))) | pipe_ops
# characters that, right after the # that starts a comment, mean it doesn't get a space after the # (as in Black)
comment_exclusion_chars = " \t!:#'"
# comments that apply to the line they're on, so the line can't be split without moving them
line_comment_regex = re.compile(r"noqa|type\s*:|pyright\s*:|mypy\s*:|pragma|coconut\s*:", re.I)
noqa_regex = re.compile(r"\bnoqa\b", re.I)
# comments at the start of a file that are about all of it (such as #! and coding lines)
file_comment_regex = re.compile(r"#!|#.*?coding[:=]")
# comments on lines of their own that turn formatting off until the next fmt: on comment, and back on (as in Black)
fmt_off_regex = re.compile(r"#\s*fmt:\s*off\s*\Z")
fmt_on_regex = re.compile(r"#\s*fmt:\s*on\s*\Z")
# comments at the end of a line that leave the statement the line is part of as it is (as in Black)
fmt_skip_regex = re.compile(r"#\s*fmt:\s*skip\s*\Z")
# the comments that format_code puts around the code outside the lines it's asked to format, which work like
#  # fmt: off and # fmt: on (and are taken out again afterwards)
range_off_marker = "# fmt: off (outside the lines being formatted)"
range_on_marker = "# fmt: on (outside the lines being formatted)"

# the characters that can come after a backslash in a string (including ones that only can in some kinds of strings)
valid_escapes = "\n\\'\"abfnrtv01234567xNuU"
# strings that end or start with a space or newline
ends_with_space_regex = re.compile(r"(?:\s|\\n)(?:\"{3}|'{3}|[\"'])\Z")
starts_with_space_regex = re.compile(r"\w*(?:\"{3}|'{3}|[\"'])(?:\s|\\n)")

# the parts of the compiler's warnings that depend on the code they're about
varying_message_regex = re.compile(r"'.*'|\d+", re.S)
any_whitespace_regex = re.compile(r"\s+", re.U)
# the messages of the warnings that show just a pattern (see Matcher.old_rules_warning), without their whitespace
shown_pattern_regex = re.compile(r"founddeprecatednon-Pythonpattern-matchingbehaviorin'(?P<pattern>.*)':astringwasmatchedby", re.S)
parens_or_commas_regex = re.compile(r"[(),]+")
# the names that MatchErrors, whose first argument is the code that they show for the pattern, are raised under in compiled code
match_error_names = frozenset(("_coconut_MatchError", "_coconut_FunctionMatchError"))

# -----------------------------------------------------------------------------------------------------------------------
# TOKENIZATION:
# -----------------------------------------------------------------------------------------------------------------------


class CoconutFormatError(CoconutException):
    """Code the formatter couldn't make sense of."""


class Token(object):
    """A token of Coconut code, with the whitespace that came before it in the original code."""
    __slots__ = ("kind", "text", "ws", "role", "sep", "line", "in_pattern")

    def __init__(self, kind, text, ws=""):
        self.kind = kind
        self.text = text
        self.ws = ws
        # what the token does, which determines the spacing around it (set by Formatter.assign_roles)
        self.role = None
        # the new whitespace before the token (set by Formatter.assign_roles)
        self.sep = None
        # the index of the physical line the token starts on
        self.line = None
        # whether the token is in a pattern outside of the parameters of a definition (set by LineWrapper.mark_patterns)
        self.in_pattern = False

    def __repr__(self):
        return "Token(" + repr(self.kind) + ", " + repr(self.text) + ")"


def scan_string(code, i, prefix):
    """Get the end of the string literal whose quote starts at code[i] (with the given prefix), or None."""
    quote = code[i]
    delim = quote * 3 if code.startswith(quote * 3, i) else quote
    has_fields = "f" in prefix.lower() or "t" in prefix.lower()
    j = i + len(delim)
    while j < len(code):
        c = code[j]
        if c == "\\":
            j += 2
        elif code.startswith(delim, j):
            return j + len(delim)
        elif c == "\n" and len(delim) == 1:
            return None
        elif has_fields and c == "{":
            if code.startswith("{{", j):
                j += 2
            else:
                j = scan_replacement_field(code, j + 1)
                if j is None:
                    return None
        else:
            j += 1
    return None


def scan_replacement_field(code, j):
    """Get the end of the f-string replacement field whose contents start at code[j], or None."""
    depth = 0
    while j < len(code):
        c = code[j]
        if c in "'\"":
            prefix_match = string_prefix_before_regex.search(code, max(0, j - 4), j)
            j = scan_string(code, j, prefix_match.group(0) if prefix_match else "")
            if j is None:
                return None
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return j + 1 if c == "}" else None
            depth -= 1
        elif c == ":" and depth == 0:
            return scan_format_spec(code, j + 1)
        j += 1
    return None


def scan_format_spec(code, j):
    """Get the end of the f-string replacement field whose format spec starts at code[j], or None."""
    while j < len(code):
        c = code[j]
        if c == "{":
            j = scan_replacement_field(code, j + 1)
            if j is None:
                return None
            continue
        if c == "}":
            return j + 1
        j += 1
    return None


def closing_backtick(code, start):
    """Get the index of the backtick that closes the one at start in code, or -1 if there isn't one, where only what's in parentheses,
    as in `(. `isinstance` int)`, can have more backticks in it."""
    depth = 0
    for match in backtick_or_paren_regex.finditer(code, start + 1):
        c = match.group(0)
        if c == "(":
            depth += 1
        elif c == ")" and depth:
            depth -= 1
        elif c == "`" and not depth:
            return match.start()
        elif c == "\n":
            break
    return code.find("`", start + 1)


def scan_passthrough(code, i, line=False):
    """Get the end of the passthrough that starts at code[i], or None.

    Like the compiler, only counts parentheses (outside of strings and comments): a '\\(' passthrough ends at its
    matching ')', and a '\\\\' line passthrough ends at the first newline where all its parentheses are closed."""
    depth = 0
    j = i + 2 if line else i + 1
    while j < len(code):
        c = code[j]
        if c in "'\"":
            prefix_match = string_prefix_before_regex.search(code, max(0, j - 4), j)
            j = scan_string(code, j, prefix_match.group(0) if prefix_match else "")
            if j is None:
                return None
            continue
        if c == "#":
            end = code.find("\n", j)
            j = len(code) if end == -1 else end
            continue
        if c == "\n" and line and depth <= 0:
            return j
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0 and not line:
                return j + 1
        j += 1
    return len(code) if line else None


def mask_literals(code):
    """Get code with each character of its strings (after their prefixes), comments (after the #), and passthroughs
    (after the backslashes they start with) replaced by literal_mask, which is what the compiler looks for custom
    operators in (it takes all of those out first, leaving delimiters where they were)."""
    out = []
    done = 0
    i = 0
    while True:
        match = literal_start_regex.search(code, i)
        if match is None:
            break
        i = match.start()
        c = code[i]
        start = i
        if c == "#":
            start = i + 1
            end = code.find("\n", i)
            if end == -1:
                end = len(code)
        elif c == "`":
            # (the tokenizer doesn't look for strings in infix functions in backticks)
            end = closing_backtick(code, i)
            i = i + 1 if end == -1 or "\n" in code[i:end] else end + 1
            continue
        elif c == "\\":
            next_c = code[i + 1:i + 2]
            if next_c == "(":
                start = i + 1
                end = scan_passthrough(code, i)
            elif next_c == "\\":
                start = i + 2
                end = scan_passthrough(code, i, line=True)
            else:
                i += 1
                continue
        else:
            prefix_match = string_prefix_before_regex.search(code, max(0, i - 4), i)
            end = scan_string(code, i, prefix_match.group(0) if prefix_match else "")
        if end is None:
            # (unclosed, which the tokenizer raises an error for)
            break
        out.append(code[done:start])
        out.append(literal_mask * (end - start))
        done = i = end
    out.append(code[done:])
    return "".join(out)


class CustomOperators(object):
    """Finds the custom operators in lines of code (with their strings, comments, and passthroughs masked) the same way
    the compiler does (in Compiler.operator_proc), so that what the formatter takes to be a custom operator is always
    just what the compiler does."""

    def __init__(self):
        # (operator, the regexes for its uses as [(regex, whether it's for <op>=)]) for each declared operator,
        #  in the order they were declared
        self.declared = []
        self.names = set()
        self.import_finder = OperatorImportFinder()

    def declarations(self, line):
        """Get the (start, end) of each operator that line declares, with operator <op> or by importing it. Must be called
        on every line in order."""
        base = line
        for comment_char in comment_chars:
            base = base.split(comment_char, 1)[0]
        in_stmt = self.import_finder.in_stmt or self.import_finder.in_parens_of is not None and base[:1].isspace()
        imported = [op_match.span(1) for _, _, op_match in self.import_finder.find(base)]
        stripped = base.lstrip()
        match = None if in_stmt else operator_stmt_regex.match(stripped)
        if match is None:
            return imported
        rest = match.group(1)
        op = rest.strip()
        # (as in the compiler, 'operator = 1', 'operator (x)', 'operator' on its own, and 'operator x \\' aren't declarations)
        if not op or op.endswith("\\") or any_whitespace_regex.search(op) or self.import_finder.comes_after_name(op, stripped == base):
            return []
        start = len(base) - len(stripped) + match.start(1) + len(rest) - len(rest.lstrip())
        return [(start, start + len(op))]

    def declare(self, op):
        """Declare op as a custom operator for the lines after this."""
        if op in self.names:
            return
        self.names.add(op)
        escaped = re.escape(op)
        # (in the order the compiler tries them in)
        regexes = [(re.compile(r"(\(\s*)" + escaped + r"\s*\)", re.U), False)]
        # x <op>= y, unless <op>= is already an operator (e.g. for !, since != is)
        if not existing_operator_regex.match(op + "="):
            regexes.append((re.compile(custom_op_before + escaped + r"=(?!=)", re.U), True))
        regexes.append((re.compile(custom_op_before + escaped + custom_op_after, re.U), False))
        self.declared.append((op, regexes))

    def uses(self, line):
        """Get the (start, end, whether it's <op>= rather than <op>) of each use of a declared custom operator in line."""
        found = {}
        # the index of the = of each <op>= found so far, to the index the <op> starts at
        equals = {}
        for op, regexes in self.declared:
            if op not in line:
                continue
            for regex, in_place in regexes:
                # (if <op>= was itself declared as an operator, that takes precedence)
                if in_place and op + "=" in self.names:
                    continue
                chars = None
                for match in regex.finditer(line):
                    start = match.end(1)
                    end = start + len(op)
                    # (an operator that starts with the = of an <op>= found before makes that just an <op>)
                    if start in equals:
                        found[equals.pop(start)] = (start, False)
                    if in_place:
                        equals[end] = start
                    found[start] = (end + 1 if in_place else end, in_place)
                    # as in the compiler, where each operator is replaced by its function's name in backticks before
                    #  the next one is looked for, nothing that's found can be part of another operator
                    if chars is None:
                        chars = list(line)
                    chars[start:end] = "`" * len(op)
                if chars is not None:
                    line = "".join(chars)
        return [(start, end, in_place) for start, (end, in_place) in sorted(found.items())]


def find_custom_operators(code):
    """Get {index of its first character: (index after its last character, CUSTOM_OP or CUSTOM_AUGASSIGN)} for each
    custom operator in code (where it's declared, and everywhere it's used on the lines after that)."""
    found = {}
    # (a quick check, since most code doesn't declare any custom operators)
    if "operator" not in code:
        return found
    operators = CustomOperators()
    pos = 0
    for line in mask_literals(code).split("\n"):
        declared_to = 0
        for start, end in operators.declarations(line):
            found[pos + start] = (pos + end, CUSTOM_OP)
            declared_to = end
            op = line[start:end]
            # (the compiler doesn't allow delimiters in operators, so there's nothing to find on the lines after a
            #  declaration of one that has any, and strings and comments, which are masked with one, are never operators)
            if not any(sym in op for sym in delimiter_symbols):
                operators.declare(op)
        if operators.declared:
            # (what's before a declaration on the same line isn't a use)
            for start, end, in_place in operators.uses(line[declared_to:]):
                found[pos + declared_to + start] = (pos + declared_to + end, CUSTOM_AUGASSIGN if in_place else CUSTOM_OP)
        pos += len(line) + 1
    return found


def scan_name(code, i):
    """Get the index of the end of the name in code that starts at i, if there is one, or else None."""
    name_match = name_start_regex.match(code, i)
    if name_match is None:
        return None
    i = name_match.end()
    # (this is checked one character at a time since few names have characters in them that \w doesn't match)
    while i < len(code) and is_nonword_name_char(code[i]):
        word_match = word_regex.match(code, i + 1)
        i = i + 1 if word_match is None else word_match.end()
    return i


def in_def_header(tokens):
    """Whether what comes after tokens is still the header of a definition at the end of them, as in 'def f(x: int)'."""
    depth = 0
    for tok in reversed(tokens):
        if tok.kind == CLOSE:
            depth += 1
        elif tok.kind == OPEN:
            depth -= 1
        elif depth == 0:
            if tok.kind in (COLON, SEMI, NEWLINE) or tok.text == "=":
                return False
            if tok.text == "def":
                return True
    return False


def tokenize(code):
    """Split Coconut code (with only \\n newlines) into tokens."""
    custom_ops = find_custom_operators(code)
    custom_op_starts = sorted(custom_ops)
    next_custom_op = 0
    tokens = []
    open_brackets = []
    ws = ""
    i = 0
    while i < len(code):
        c = code[i]
        start = i
        kind = None
        # where the next custom operator after this token starts, if there is one
        limit = None

        if c in " \t\x0c":
            ws_match = whitespace_regex.match(code, i)
            ws += ws_match.group(0)
            i = ws_match.end()
            continue

        while next_custom_op < len(custom_op_starts) and custom_op_starts[next_custom_op] < i:
            next_custom_op += 1
        if next_custom_op < len(custom_op_starts):
            limit = custom_op_starts[next_custom_op]

        if limit == i:
            i, kind = custom_ops[i]
            # (in a definition of a postfix operator, the = isn't part of it, as in def x <op>= x + 1)
            if kind == CUSTOM_AUGASSIGN and not open_brackets and in_def_header(tokens):
                i -= 1
                kind = CUSTOM_OP

        elif c == "\n":
            kind = NEWLINE
            i += 1

        elif c == "#":
            end = code.find("\n", i)
            i = len(code) if end == -1 else end
            kind = COMMENT

        elif c in "'\"":
            end = scan_string(code, i, "")
            if end is None:
                raise CoconutFormatError("unclosed string")
            i = end
            kind = STRING

        elif c == "\\":
            next_c = code[i + 1:i + 2]
            if next_c == "\n":
                i += 1
                kind = BACKSLASH
            elif next_c == "(":
                end = scan_passthrough(code, i)
                if end is None:
                    raise CoconutFormatError("unclosed passthrough")
                i = end
                kind = PASSTHROUGH
            elif next_c == "\\":
                end = scan_passthrough(code, i, line=True)
                if end is None:
                    raise CoconutFormatError("unclosed string in passthrough")
                i = end
                kind = LINE_PASSTHROUGH
            else:
                i = scan_name(code, i)
                if i is None:
                    raise CoconutFormatError("unexpected backslash")
                kind = NAME

        elif c == "`":
            end = closing_backtick(code, i)
            if end == -1 or "\n" in code[i:end]:
                raise CoconutFormatError("unclosed backtick")
            i = end + 1
            kind = OP

        elif c.isdigit() or c == "." and code[i + 1:i + 2].isdigit():
            number_match = number_regex.match(code, i)
            i = number_match.end() if number_match is not None else i + 1
            kind = NUMBER

        elif c == "(" and code[i + 1:i + 2] == "|" and not code.startswith(("(|)", "(|>", "(|*>", "(|*?", "(|**", "(|?"), i):
            i += 2
            kind = OPEN

        elif c == "|" and code[i + 1:i + 2] == ")" and open_brackets and open_brackets[-1] == "(|":
            i += 2
            kind = CLOSE

        elif c in "([{":
            i += 1
            kind = OPEN

        elif c in ")]}":
            i += 1
            kind = CLOSE

        elif c == ",":
            i += 1
            kind = COMMA

        elif c == ";":
            while i < len(code) and code[i] == ";":
                i += 1
            kind = SEMI

        elif c == ":" and not code.startswith((":=", "::"), i):
            i += 1
            kind = COLON

        elif c == "." and not code.startswith("..", i):
            i += 1
            kind = DOT

        else:
            name_end = scan_name(code, i)
            if name_end is not None:
                i = name_end
                # string prefixes
                name = code[start:i]
                if code[i:i + 1] in ("'", '"') and string_prefix_regex.match(name):
                    end = scan_string(code, i, name)
                    if end is None:
                        raise CoconutFormatError("unclosed string")
                    i = end
                    kind = STRING
                else:
                    kind = KEYWORD if name in hard_keywords else NAME
            else:
                kind = OP
                for length in range(max_builtin_op_len, 0, -1):
                    op = code[i:i + length]
                    # (x|==y is an equality pattern after a |, rather than |= and then =, and x|>=>y is a lambda after a |>)
                    if op in builtin_ops and not (op[:-1] in _augmentable and code.startswith(("==", "=>"), i + length - 1)):
                        i += length
                        break
                else:
                    i += 1

        # (only strings, comments, passthroughs, and infix functions in backticks can go past where a custom operator
        #  starts, since the compiler doesn't look for custom operators in the first three, and the tokenizer keeps the
        #  last together)
        if limit is not None and start < limit < i and kind not in (STRING, COMMENT, PASSTHROUGH, LINE_PASSTHROUGH) and c != "`":
            i = limit
            if code[start:i] == ":":
                kind = COLON

        text = code[start:i]
        if kind == OPEN:
            open_brackets.append(text)
        elif kind == CLOSE and open_brackets:
            open_brackets.pop()
        if kind == NEWLINE:
            # (trailing whitespace is dropped)
            tokens.append(Token(NEWLINE, text))
        else:
            tokens.append(Token(kind, text, ws))
        ws = ""
    return tokens

# -----------------------------------------------------------------------------------------------------------------------
# FORMATTING:
# -----------------------------------------------------------------------------------------------------------------------


class Frame(object):
    """The tokens inside a pair of brackets (or a statement) seen so far."""
    __slots__ = ("kind", "items", "in_lambda_params", "complex_slice")

    def __init__(self, kind, complex_slice=False):
        self.kind = kind
        # whether the brackets are a subscript with slices whose parts are more than names and numbers
        self.complex_slice = complex_slice
        # the tokens since the bracket or the last comma
        self.items = []
        # whether the tokens since the bracket or the last comma are a lambda's parameters
        self.in_lambda_params = False


class LambdaFrame(object):
    """The lambdas that what's inside a pair of brackets (or a statement) is in (see LineWrapper.lambda_levels)."""
    __slots__ = ("item_level", "level", "open_index", "params_start", "def_start")

    def __init__(self, level, open_index=None):
        # how many lambdas what's after the last token is in, and how many it's in after a comma
        self.level = self.item_level = level
        self.open_index = open_index
        # where the lambda whose parameters the last token is in starts, if it's in any
        self.params_start = None
        self.def_start = None


class PhysicalLine(object):
    """A line of the code being formatted (which can span several lines of text, if it has a multi-line string)."""
    __slots__ = (
        "tokens", "lineno", "leading_ws", "indent", "starts_statement", "depth", "level_indent", "new_indent", "blank_before",
        "start", "verbatim",
    )

    def __init__(self, tokens, lineno):
        self.tokens = tokens
        # the line number in the original code the line starts on
        self.lineno = lineno
        # the original whitespace at the start of the line
        self.leading_ws = tokens[0].ws if tokens else ""
        # the original indentation (which, as in Python, starts after any form feed in that whitespace)
        self.indent = self.leading_ws[self.leading_ws.rfind("\x0c") + 1:]
        # whether the line starts a statement (or is a comment between statements), rather than continuing one
        self.starts_statement = True
        # the indentation level of the statement, and the original indentation of that level
        self.depth = None
        self.level_indent = None
        self.new_indent = None
        self.blank_before = 0
        # the line the statement this line is part of starts on
        self.start = None
        # how the line is left as it is ("region" in a # fmt: off region, "skip" for a statement with # fmt: skip),
        #  if it is
        self.verbatim = None

    @property
    def is_comment(self):
        return bool(self.tokens) and self.tokens[0].kind == COMMENT

    @property
    def is_range_marker(self):
        """Whether the line is one of the comments format_code puts around the code it's leaving as it is."""
        return self.is_comment and self.tokens[0].text.rstrip() in (range_off_marker, range_on_marker)

    def render(self, use_spacing=True):
        """Render the line, with the new spacing between its tokens if use_spacing (and the line isn't left as it is)."""
        if not self.tokens:
            return ""
        if self.verbatim:
            use_spacing = False
        parts = [self.new_indent]
        # how the line that the last token ended on was indented, and how it is now
        old_indent, new_indent = self.leading_ws, self.new_indent
        for i, tok in enumerate(self.tokens):
            if i:
                if use_spacing:
                    sep = tok.sep
                else:
                    sep = tok.ws
                parts.append(sep)
            if tok.kind == COMMENT:
                parts.append(normalize_comment(tok.text) if use_spacing else tok.text.rstrip())
            else:
                text = tok.text
                if "\n" in text:
                    if tok.kind in (PASSTHROUGH, LINE_PASSTHROUGH) and old_indent != new_indent:
                        text = reindent_passthrough(text, old_indent, new_indent)
                    old_indent, new_indent = (leading_ws_regex.match(code[code.rindex("\n") + 1:]).group(0) for code in (tok.text, text))
                parts.append(text)
        return "".join(parts)


def reindent_passthrough(text, old_indent, new_indent):
    """Move the lines after the first of a passthrough that starts on a line whose indentation changes along with it, since the
    compiler indents them relative to it (other than the ones that start in a string)."""
    num_slashes = 2 if text.startswith("\\\\") else 1
    out = ""
    done = 0
    for line in (text[:num_slashes] + mask_literals(text[num_slashes:])).split("\n"):
        end = done + len(line)
        out += "\n" + new_indent + text[done + len(old_indent):end] if done and line.startswith(old_indent) else "\n" * bool(done) + text[done:end]
        done = end + 1
    return out


def normalize_comment(comment):
    """Put a space after the # that starts a comment, as in Black (except in comments like #!, #:, and ##)."""
    comment = comment.rstrip()
    if len(comment) > 1 and comment[1] not in comment_exclusion_chars:
        return "# " + comment[1:]
    return comment


def indent_width(indent):
    """Get the width of some indentation (with tabs as one level of indentation)."""
    return len(indent.replace("\t", indent_unit))


def comes_after_defined_name(tokens, i):
    """Whether what's right before tokens[i] is the name of what a definition defines, so that a [ there starts its type parameters,
    as in 'def f', 'class A', 'def A.f', or 'def (><)'."""
    if i < 2:
        return False
    i -= 1
    if tokens[i].kind == NAME:
        if tokens[i - 1].text in ("class", "data", "union", "type"):
            return True
        while i > 1 and tokens[i - 1].kind == DOT and tokens[i - 2].kind == NAME:
            i -= 2
    elif i >= 2 and tokens[i].text == ")" and tokens[i - 2].text == "(":
        i -= 2
    else:
        return False
    return i > 0 and tokens[i - 1].text == "def"


def is_atom_end(tok):
    """Whether tok can end an operand, making an operator after it binary."""
    if tok is None or tok.role == "soft keyword":
        return False
    return (
        tok.kind in (NAME, NUMBER, STRING, PASSTHROUGH, CLOSE)
        or tok.role in ("atom", "postfix", "placeholder", "custom postfix")
    )


def is_operand_start(tok):
    """Whether tok can start an operand of an infix function or custom operator."""
    if tok is None:
        return False
    return (
        tok.kind in (NAME, NUMBER, STRING, PASSTHROUGH, OPEN, DOT)
        or tok.kind == KEYWORD and tok.text in operand_start_keywords
        or tok.kind == OP and tok.text in operand_start_ops
    )


def custom_op_stays(a, b):
    """Whether, with no whitespace between tokens a and b, any custom operator among them would still be one (see
    custom_op_before and custom_op_after)."""
    before, after = a.text[-1], b.text[0]
    at_word_boundary = bool(word_char_regex.match(before)) != bool(word_char_regex.match(after))
    if b.kind in custom_op_kinds and not (before in custom_op_delimiters or at_word_boundary and before != "\\"):
        return False
    if a.kind == CUSTOM_OP and not (after in custom_op_delimiters or at_word_boundary):
        return False
    if a.kind == CUSTOM_AUGASSIGN and after == "=":
        return False
    return True


class Formatter(object):
    """Formats one piece of Coconut code."""

    def __init__(self, code, keep_indentation=False):
        self.code = code
        self.tokens = tokenize(code)
        # whether statements keep their indentation, rather than being re-indented with four spaces per level
        #  (when only some lines are being formatted, so that the rest still line up with them)
        self.keep_indentation = keep_indentation
        self.lines = []
        line = []
        lineno = line_start = 1
        for tok in self.tokens:
            if tok.kind == NEWLINE:
                self.lines.append(PhysicalLine(line, line_start))
                line = []
                lineno += 1
                line_start = lineno
            else:
                tok.line = len(self.lines)
                line.append(tok)
                lineno += tok.text.count("\n")
        if line:
            self.lines.append(PhysicalLine(line, line_start))

    # -------------------------------------------------------------------------------------------------------------------
    # STRUCTURE:
    # -------------------------------------------------------------------------------------------------------------------

    def find_statements(self):
        """Work out which lines start statements, and how deep each statement is indented."""
        depth = 0
        continued = False
        indents = [""]
        pending_comments = []
        last_statement = None
        blank_lines = 0
        for line in self.lines:
            if not line.tokens:
                if depth or continued:
                    line.starts_statement = False
                    line.start = last_statement
                else:
                    blank_lines += 1
                continue
            if depth or continued:
                line.starts_statement = False
                line.start = last_statement
            else:
                line.blank_before = blank_lines
                blank_lines = 0
                line.start = last_statement = line
                if line.is_comment:
                    pending_comments.append((line, indents[:]))
                else:
                    if line.indent == indents[-1]:
                        pass
                    elif line.indent.startswith(indents[-1]):
                        indents.append(line.indent)
                    elif line.indent in indents:
                        while indents[-1] != line.indent:
                            indents.pop()
                    else:
                        raise CoconutFormatError("inconsistent indentation")
                    line.depth = len(indents) - 1
                    line.level_indent = line.indent
                    for comment_line, indents_before in pending_comments:
                        comment_line.depth, comment_line.level_indent = self.comment_level(comment_line.indent, indents_before, indents)
                    pending_comments = []
            for tok in line.tokens:
                if tok.kind == OPEN:
                    depth += 1
                elif tok.kind == CLOSE and depth:
                    depth -= 1
            continued = line.tokens[-1].kind == BACKSLASH
        for comment_line, indents_before in pending_comments:
            comment_line.depth, comment_line.level_indent = self.comment_level(comment_line.indent, indents_before, indents_before)
        self.find_verbatim()

    @staticmethod
    def comment_level(indent, indents_before, indents_after):
        """Get the indentation level of a comment between statements from the levels of the statements around it,
        along with the original indentation of that level."""
        best, best_indent = 0, ""
        for indents in (indents_before, indents_after):
            for level, level_indent in enumerate(indents):
                if indent.startswith(level_indent) and level > best:
                    best, best_indent = level, level_indent
        return best, best_indent

    def find_verbatim(self):
        """Mark the lines to leave as they are: the lines from a # fmt: off comment on a line of its own to the next
        # fmt: on comment (or the end of the code), and the lines of each statement with a # fmt: skip comment at the end
        of one of its lines."""
        off = False
        skipped = set()
        for line in self.lines:
            if line.is_comment:
                comment = line.tokens[0].text
                if not off and (fmt_off_regex.match(comment) or comment.rstrip() == range_off_marker):
                    off = True
                elif off and (fmt_on_regex.match(comment) or comment.rstrip() == range_on_marker):
                    line.verbatim = "region"
                    off = False
                    continue
            if off:
                line.verbatim = "region"
            elif (
                line.tokens and not line.is_comment and line.tokens[-1].kind == COMMENT
                and fmt_skip_regex.search(line.tokens[-1].text)
            ):
                skipped.add(id(line.start))
        if skipped:
            for line in self.lines:
                if line.tokens and line.start is not None and id(line.start) in skipped and not line.verbatim:
                    line.verbatim = "skip"

    def set_indentation(self):
        """Set the new indentation of every line."""
        closers = self.matching_closers()
        block_openers = self.block_openers()
        # the brackets open at the start of the current line, innermost last, as (whether the bracket ends the line
        #  it's on, the line it's on, how many levels its contents are indented past that line, and the old and new
        #  columns of the bracket and of what comes after it)
        open_brackets = []
        for line in self.lines:
            if not line.tokens:
                line.new_indent = ""
                continue
            if line.verbatim:
                line.new_indent = self.verbatim_indent(line)
            elif line.starts_statement:
                line.new_indent = line.level_indent if self.keep_indentation else indent_unit * line.depth
            else:
                line.new_indent = self.continuation_indent(line, open_brackets)
            old_col, new_col = indent_width(line.indent), indent_width(line.new_indent)
            for i, tok in enumerate(line.tokens):
                if i:
                    old_col += len(tok.ws)
                    new_col += len(tok.ws if line.verbatim else tok.sep)
                if tok.kind == OPEN:
                    ends_line = all(after.kind == COMMENT for after in line.tokens[i + 1:])
                    levels = 1
                    # (as in PEP 8, the contents of a bracket in a line that opens a block, like a def's parameters,
                    #  are indented two levels, to set them apart from the block, unless the closing bracket is on a
                    #  line of its own)
                    if ends_line and id(line.start) in block_openers:
                        close = closers.get(id(tok))
                        if close is None or self.lines[close.line].tokens[0] is not close:
                            levels = 2
                    columns = None
                    if not ends_line:
                        after = line.tokens[i + 1]
                        columns = (
                            old_col,
                            new_col,
                            old_col + len(tok.text) + len(after.ws),
                            new_col + len(tok.text) + len(after.sep),
                        )
                    open_brackets.append((ends_line, line, levels, columns))
                elif tok.kind == CLOSE and open_brackets:
                    open_brackets.pop()
                if "\n" in tok.text:
                    # (after a multi-line string, the rest of the line is where it was)
                    old_col = new_col = len(tok.text.rsplit("\n", 1)[1])
                else:
                    old_col += len(tok.text)
                    new_col += len(tok.text)

    def verbatim_indent(self, line):
        """Get the new indentation of a line that's left as it is: its original indentation, moved along with the
        statement it's part of if that statement's indentation changes (so that blocks still line up)."""
        if self.keep_indentation:
            return line.leading_ws
        if line.starts_statement:
            statement = line
        elif line.start is not None and line.start.depth is not None:
            statement = line.start
        else:
            return line.leading_ws
        new_level_indent = indent_unit * statement.depth
        if new_level_indent == statement.level_indent:
            return line.leading_ws
        return " " * max(indent_width(line.indent) + len(new_level_indent) - indent_width(statement.level_indent), 0)

    def matching_closers(self):
        """Get a dict from the id of each opening bracket to its closing bracket."""
        closers = {}
        stack = []
        for line in self.lines:
            for tok in line.tokens:
                if tok.kind == OPEN:
                    stack.append(tok)
                elif tok.kind == CLOSE and stack:
                    closers[id(stack.pop())] = tok
        return closers

    def block_openers(self):
        """Get the ids of the lines that start statements that open blocks (that end in a colon)."""
        last_tokens = {}
        for line in self.lines:
            for tok in line.tokens:
                if tok.kind != COMMENT and line.start is not None:
                    last_tokens[id(line.start)] = tok
        return set(start_id for start_id, tok in last_tokens.items() if tok.kind == COLON)

    @staticmethod
    def continuation_indent(line, open_brackets):
        """Get the new indentation of a line that continues a statement, given the brackets open at its start."""
        if open_brackets:
            ends_line, opener, levels, columns = open_brackets[-1]
            # the contents of a bracket that ends its line are indented past that line (as in Black),
            #  with the closing bracket back at that line's indentation
            if ends_line:
                if line.tokens[0].kind == CLOSE:
                    return opener.new_indent
                return opener.new_indent + indent_unit * levels
            # lines lined up with what comes after the bracket (or with the bracket) stay lined up with it
            old_bracket_col, new_bracket_col, old_after_col, new_after_col = columns
            width = indent_width(line.indent)
            if width == old_after_col:
                return " " * new_after_col
            if width == old_bracket_col:
                return " " * new_bracket_col
            base = opener
        else:
            base = line.start
        # other continuation lines (like ones lined up with the contents of an earlier line's bracket) keep their
        #  position relative to the line the innermost open bracket is on (or the line the statement starts on)
        if base is None:
            return line.indent.replace("\t", indent_unit)
        width = indent_width(line.indent) + indent_width(base.new_indent) - indent_width(base.indent)
        return " " * max(width, len(base.new_indent))

    # -------------------------------------------------------------------------------------------------------------------
    # SPACING:
    # -------------------------------------------------------------------------------------------------------------------

    def assign_roles(self):
        """Work out what each token does and so what spacing should come before it."""
        statement_tokens = []
        for line in self.lines:
            if line.starts_statement and line.tokens:
                if statement_tokens:
                    self.assign_statement_roles(statement_tokens)
                statement_tokens = []
            statement_tokens.extend(line.tokens)
        if statement_tokens:
            self.assign_statement_roles(statement_tokens)

    def assign_statement_roles(self, tokens):
        """Assign the roles and spacing of the tokens of one statement."""
        frames = [Frame("statement")]
        in_from_import = bool(tokens) and tokens[0].text == "from"
        closes = self.matching_closes(tokens)
        # the next token that isn't a comment or backslash after each token
        nexts = [None] * len(tokens)
        nxt = None
        for i in range(len(tokens) - 1, -1, -1):
            nexts[i] = nxt
            if tokens[i].kind not in (COMMENT, BACKSLASH):
                nxt = tokens[i]
        prev = None  # the previous token that isn't a comment or backslash
        prevs = []  # all of them
        for i, tok in enumerate(tokens):
            if tok.kind in (COMMENT, BACKSLASH):
                tok.role = tok.kind
                tok.sep = "  " if tok.kind == COMMENT else " "
                continue
            nxt = nexts[i]
            frame = frames[-1]
            if tok.kind == NAME and self.is_soft_keyword(tokens, i, prevs, nxt, frame, closes):
                tok.role = "soft keyword"
            else:
                tok.role = self.role_of(tok, prev, nxt, frame, in_from_import, tokens, i)
            tok.sep = self.spacing(prev, tok)
            # (the space in a line like '+ x' is how Coconut can tell that it was meant to continue the one before it, which there's a warning
            #  about, unless it's piped into something, as in '- 1 |> print')
            if len(prevs) == 1 and prev.role == "unary" and prev.text in ("+", "-") and not any(t.text in _pipes for t in tokens):
                tok.sep = PRESERVE

            # update the brackets
            if tok.kind == OPEN:
                frame.items.append(tok)
                kind = self.bracket_kind(tok, prev, prevs)
                frames.append(Frame(kind, kind == "subscript" and i in closes and self.is_complex_subscript(tokens, i, closes[i])))
            elif tok.kind == CLOSE:
                if len(frames) > 1:
                    frames.pop()
                frames[-1].items.append(tok)
            elif tok.kind == COMMA:
                frame.items = []
            elif tok.kind == COLON:
                frame.in_lambda_params = False
                frame.items.append(tok)
            else:
                if tok.text in lambda_keywords:
                    frame.in_lambda_params = True
                elif tok.text == "import":
                    in_from_import = False
                frame.items.append(tok)
            prevs.append(tok)
            prev = tok

    @classmethod
    def is_soft_keyword(cls, tokens, i, prevs, nxt, frame, closes):
        """Whether the name at tokens[i] has to be a soft keyword (rather than a variable with the same name) that what's after it
        depends on, so that an operator after it is unary rather than binary, as in case -1:, match *xs, x = ys, x matches -1, or
        if x then -1 else 1, given the tokens before it (prevs), the one after it, and the brackets that it's in."""
        text = tokens[i].text
        prev = prevs[-1] if prevs else None
        if nxt is None:
            return False
        if text == "then":
            # (the one of the last if, unless that already has one)
            last = next((tok for tok in reversed(frame.items) if tok.text == "if" or tok.text == "then" and tok.role == "soft keyword"), None)
            return is_atom_end(prev) and last is not None and last.text == "if"
        if text == "where":
            return is_atom_end(prev) and nxt.kind == COLON and frame.kind == "statement"
        if text == "matches":
            if not (nxt.kind in (NAME, NUMBER, STRING, PASSTHROUGH, OPEN, KEYWORD) or nxt.text in maybe_unary_ops or nxt.text in ("==", "~")):
                return False
            before = prevs[:-1]
            if prev is not None and prev.role == "keyword prefix":
                # (the : can also be Python's, as in {x:matches(y)} or x :matches == y, where matches is a variable)
                is_python = frame.in_lambda_params or frame.kind in ("braces", "subscript") or frame.kind == "statement" and not (
                    before[0].text in ("assert", "return", "yield") or any(tok.text == "=" for tok in before)
                )
                prev = None if is_python else before.pop()
            elif prev is not None and prev.text == "not" and before:
                prev = before.pop()
            elif prev is not None and prev.kind == DOT:
                # (the space is what makes (. matches x) an operator section)
                return prev.role == "partial" and bool(tokens[i].ws)
            return is_atom_end(prev) or prev is not None and prev.role == "placeholder"
        if text not in pattern_soft_keywords or nxt.text not in maybe_unary_ops and nxt.text not in unary_only_ops and nxt.text != "==":
            return False
        # what it starts has to be a statement or match expression, since otherwise it could be an expression like case - 1
        starts_statement = prev is None or prev.kind in (SEMI, COLON) or prev.text in ("=>", "\u21d2")
        starts_match_expr = frame.kind == "statement" and not frame.in_lambda_params and prev is not None and prev.text in ("=", "return", "yield")
        if not starts_statement and not starts_match_expr:
            return False
        j = i + 1
        while j < len(tokens) and tokens[j].kind not in (SEMI, CLOSE):
            if tokens[j].kind == COLON:
                return prev is None or starts_match_expr or len(prevs) == 1 and prev.role == "keyword prefix"
            # (in brackets, what's after a comma isn't part of a pattern, but another item)
            if starts_statement and tokens[j].kind == OP and tokens[j].text == "=" or tokens[j].kind == COMMA and frame.kind != "statement":
                return tokens[j].kind == OP
            j = closes[j] + 1 if j in closes else j + 1
        return False

    @staticmethod
    def matching_closes(tokens):
        """Get a dictionary from the indices of opening brackets to the indices of their closing brackets."""
        closes = {}
        opens = []
        for i, tok in enumerate(tokens):
            if tok.kind == OPEN:
                opens.append(i)
            elif tok.kind == CLOSE and opens:
                closes[opens.pop()] = i
        return closes

    @staticmethod
    def is_complex_subscript(tokens, start, end):
        """Whether the subscript between tokens[start] and tokens[end] has slices whose parts are more than
        names and numbers, which, as in Black, get spaces around their colons."""
        has_slice = False
        depth = 0
        prev = tokens[start]
        is_complex = False
        for tok in tokens[start + 1:end]:
            if tok.kind in (COMMENT, BACKSLASH):
                continue
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            if depth == 0 and (tok.kind == COLON or tok.text == "::"):
                has_slice = True
            elif tok.kind in (DOT, OPEN, KEYWORD) or tok.text in ("$", ":="):
                is_complex = True
            elif tok.kind in custom_op_kinds or tok.kind == OP and not (tok.text in unary_signs and not is_atom_end(prev) and prev.text != "?"):
                is_complex = True
            prev = tok
        return has_slice and is_complex

    @staticmethod
    def bracket_kind(tok, prev, prevs):
        """Get what kind of brackets an opening bracket starts, given the tokens before it."""
        if tok.text == "[":
            if comes_after_defined_name(prevs, len(prevs)):
                return "type params"
            if is_atom_end(prev) or prev is not None and (prev.text in ("$", "?") or prev.role == "partial"):
                return "subscript"
            return "list"
        elif tok.text == "{":
            return "braces"
        elif tok.text == "(|":
            return "lazy list"
        else:
            return "parens"

    def role_of(self, tok, prev, nxt, frame, in_from_import, tokens, i):
        """Get the role of a token."""
        kind, text = tok.kind, tok.text
        if kind == KEYWORD:
            if text == "except" and nxt is not None and nxt.text == "*":
                return "except"
            return "keyword"
        if kind in (NAME, NUMBER, STRING, PASSTHROUGH, LINE_PASSTHROUGH):
            return "atom"
        if kind in (OPEN, CLOSE, COMMA, SEMI):
            return kind
        if kind == CUSTOM_AUGASSIGN:
            return "binary"
        if kind == CUSTOM_OP:
            # custom operators work like infix functions, which can also be called on just what's before
            #  them, just what's after them, or nothing (and one that comes right after another, as in
            #  x <op> <op> y, isn't taken to be between two operands, so that it keeps its spacing)
            if is_atom_end(prev) and prev.kind != CUSTOM_OP:
                return "binary" if is_operand_start(nxt) else "custom postfix"
            return "custom prefix" if is_operand_start(nxt) else "atom"
        if kind == COLON:
            if nxt is not None and not nxt.ws and nxt.text in explicit_prefix_keywords and not self.is_python_colon(tokens, i, prev, frame) and not (
                # (after an operand, this can only be Python's ':', as in '{x:type(y)}', unless what's after it can come after one)
                nxt.text not in after_operand_keywords
                and is_atom_end(prev)
                # (keywords can only come before others, as in async :match, other than in brackets if they have to be names)
                and (prev.text not in explicit_prefix_keywords or frame.kind != "statement" and not tok.ws)
                # (after a custom operator, it can be either)
                and prev.kind != CUSTOM_OP
                # (which 'if x :match [y] = z' gets a warning about, which changing how it's spaced could hide)
                and not (nxt.text == "match" and tok.ws)
            ):
                return "keyword prefix"
            if frame.kind == "subscript" and not frame.in_lambda_params:
                return "complex slice" if frame.complex_slice else "slice"
            return "colon"
        if kind == DOT:
            if in_from_import:
                return "from"
            if nxt is not None and nxt.kind == NAME and is_atom_end(prev):
                return "attr"
            if nxt is not None and (nxt.kind == NAME or nxt.text in ("[", "(", "$")):
                return "partial"
            return "placeholder"
        # operators
        if in_from_import and text in ("..", "..."):
            return "from"
        if in_from_import and text == "*":
            return "atom"
        if text in atom_ops:
            return "atom"
        if text == "$":
            return "dollar"
        if text == "?.":
            return "none-aware"
        if text == "?":
            if is_atom_end(prev):
                return "postfix"
            return "atom"
        if text == "::" and frame.kind == "subscript":
            return "complex slice" if frame.complex_slice else "slice"
        if text == "=":
            if frame.in_lambda_params:
                return "keyword arg"
            if frame.kind == "parens" and frame.items and frame.items[0].kind == NAME and (
                len(frame.items) == 1
            ):
                return "keyword arg"
            return "binary"
        if text in unary_only_ops:
            return "unary"
        # (an equality check pattern, like case ==x or Point(==x, _))
        if text == "==" and not is_atom_end(prev):
            return "unary"
        if text in maybe_unary_ops:
            if prev is None:
                return "unary"
            if prev.role == "except":
                return "except star"
            if not is_atom_end(prev):
                return "unary"
        if text in section_ops and self.is_simple_section(tokens, i, prev, nxt):
            return "section"
        if text == "**" and self.simple_power_operands(tokens, i):
            return "power"
        return "binary"

    @staticmethod
    def is_python_colon(tokens, i, prev, frame):
        """Whether the colon at tokens[i] has to be Python's (or that of a type parameter's <: bound), even though there's a keyword
        right after it, as in x:async int -> str or else:match [y] = z."""
        if prev is None:
            return False
        if prev.text == "<" and frame.kind == "type params" or prev.role == "soft keyword" and prev.text == "where" or frame.in_lambda_params:
            return True
        if prev.text in ("else", "try", "except", "finally") and frame.kind == "statement" and len(frame.items) == 1:
            return True
        if not is_atom_end(prev):
            return False
        keyword = tokens[i + 1].text
        return (
            # (the async of a function type, rather than that of a comprehension)
            keyword == "async" and (i + 2 == len(tokens) or tokens[i + 2].text != "for")
            or keyword == "then" and not any(tok.text == "if" for tok in frame.items)
            or keyword == "where" and frame.kind != "statement"
        )

    @staticmethod
    def simple_operand_end(tokens, j):
        """If a simple operand (a name, number, string, or attribute access, possibly with a sign) starts at tokens[j],
        get the index after it, otherwise None."""
        if j < len(tokens) and tokens[j].text in unary_signs:
            j += 1
        if j >= len(tokens):
            return None
        if tokens[j].kind in (NUMBER, STRING):
            return j + 1
        if tokens[j].kind == NAME:
            j += 1
            while j + 1 < len(tokens) and tokens[j].kind == DOT and tokens[j + 1].kind == NAME:
                j += 2
            return j
        return None

    def is_simple_section(self, tokens, i, prev, nxt):
        """Whether the operator at tokens[i] is in an operator section with a simple operand, like (.+1) or (1<.)."""
        if prev is not None and prev.role == "placeholder" and i >= 2 and tokens[i - 1] is prev and tokens[i - 2].kind == OPEN:
            end = self.simple_operand_end(tokens, i + 1)
            return end is not None and end < len(tokens) and tokens[end].kind == CLOSE
        if nxt is not None and nxt.kind == DOT and i + 2 < len(tokens) and tokens[i + 1] is nxt and tokens[i + 2].kind == CLOSE:
            for start in range(i - 1, -1, -1):
                if tokens[start].kind == OPEN:
                    return self.simple_operand_end(tokens, start + 1) == i
                if tokens[start].kind not in (NAME, NUMBER, STRING, DOT) and tokens[start].text not in unary_signs:
                    return False
        return False

    @staticmethod
    def simple_power_operands(tokens, i):
        """Whether both operands of the ** at tokens[i] are simple (names, numbers, and attribute accesses),
        which, as in Black, don't get spaces around the **."""
        # the operand before
        j = i - 1
        if tokens[j].role == "placeholder" or tokens[j].kind == NUMBER:
            j -= 1
        elif tokens[j].kind == NAME:
            j -= 1
            while j >= 1 and tokens[j].role == "attr" and tokens[j - 1].kind == NAME:
                j -= 2
            if j >= 0 and tokens[j].role == "attr":
                return False
        else:
            return False
        # the operand after
        j = i + 1
        if j < len(tokens) and tokens[j].text in ("-", "+", "~"):
            j += 1
        if j >= len(tokens):
            return False
        if tokens[j].kind == NUMBER:
            j += 1
        elif tokens[j].kind == NAME:
            j += 1
            while j + 1 < len(tokens) and tokens[j].kind == DOT and tokens[j + 1].kind == NAME:
                j += 2
        elif tokens[j].kind == DOT and (j + 1 >= len(tokens) or tokens[j + 1].kind in (CLOSE, COMMA)):
            j += 1
        else:
            return False
        return j >= len(tokens) or tokens[j].kind not in (OPEN, DOT) and tokens[j].text not in ("$", "?", "?.")

    @classmethod
    def spacing(cls, a, b):
        """Get the whitespace that goes between tokens a and b (PRESERVE to keep what was there)."""
        sep = cls.usual_spacing(a, b)
        # (whitespace next to a custom operator is only taken out if it's still a custom operator without it)
        if sep == "" and b.ws and a is not None and (a.kind in custom_op_kinds or b.kind in custom_op_kinds) and not custom_op_stays(a, b):
            return " "
        # (an equality pattern or an implicit lambda for a keyword argument, as in Point(x= ==y) or f(x= => _), where === or ==>
        #  would be something else, as would the deprecated Point(x= =y), and the same goes for an implicit lambda after a colon)
        if sep == "" and a is not None and (a.role == "keyword arg" and b.text in ("==", "=") or a.text in ("=", ":") and b.text == "=>"):
            return " "
        return sep

    @staticmethod
    def usual_spacing(a, b):
        """Get the whitespace that usually goes between tokens a and b (PRESERVE to keep what was there)."""
        if a is None:
            return ""
        if b.kind == COMMENT:
            return "  "
        if b.kind == BACKSLASH:
            return " "
        if b.role == "custom postfix" or a.role == "custom prefix" or a.kind == CUSTOM_OP and b.kind == CUSTOM_OP:
            # (a custom operator that's called on just what's before it or just what's after it keeps its spacing
            #  on that side, as in x! and !x, or 100 log10, and so do custom operators that are next to each other)
            return PRESERVE
        if a.role == "keyword prefix":
            return ""
        if b.role == "keyword prefix":
            return PRESERVE
        if a.kind == OPEN and b.kind == CLOSE:
            return ""
        if a.kind == OPEN:
            return " " if a.text == "(|" else ""
        if b.kind == CLOSE:
            return " " if b.text == "|)" else ""
        if b.kind == SEMI and len(b.text) > 1:
            return PRESERVE
        if b.kind in (COMMA, SEMI):
            return ""
        if a.kind in (COMMA, SEMI):
            return " "
        if a.role == "slice" or b.role == "slice":
            return ""
        if b.role == "complex slice":
            return "" if a.role == "complex slice" else " "
        if a.role == "complex slice":
            return " "
        if b.kind == COLON:
            return ""
        if a.kind == COLON:
            return " "
        if a.role in ("keyword arg", "power", "section") or b.role in ("keyword arg", "power", "section"):
            return ""
        if b.role == "attr":
            return PRESERVE if a.kind == NUMBER else ""
        if a.role in ("attr", "partial"):
            return ""
        if a.role == "from":
            return " " if b.kind == KEYWORD else ""
        if b.role == "from":
            return " " if a.kind == KEYWORD else ""
        if b.role in ("dollar", "none-aware", "postfix") and (is_atom_end(a) or a.kind == DOT):
            return ""
        if a.role == "dollar" and b.kind == OPEN:
            return ""
        if a.role == "none-aware":
            return ""
        if a.role == "postfix" and b.text == "[":
            return ""
        if a.role == "except star":
            return " "
        if b.role == "except star":
            return ""
        if a.role == "unary":
            # (taking out the space in '+ +x' would make it look like an increment, which there's a warning about)
            return PRESERVE if a.text == b.text and a.text in ("+", "-") else ""
        if a.role == "binary" or b.role == "binary":
            return " "
        if a.kind == KEYWORD or b.kind == KEYWORD or a.role == "soft keyword" or b.role == "soft keyword":
            return " "
        return PRESERVE

    def resolve_spacing(self):
        """Fill in the spacing that should stay as it was."""
        for line in self.lines:
            for i, tok in enumerate(line.tokens):
                if i == 0:
                    tok.sep = ""
                elif tok.sep is PRESERVE:
                    tok.sep = " " if tok.ws else ""

    def keep_custom_operators(self):
        """Leave the spacing of each line as it was if its new spacing would change what's a custom operator in it
        (or make it declare one), since that depends on what's around it: after 'operator ++', the +s in 'a -++ b'
        are unary operators, but those in 'a - ++b' would be the custom operator. If all that it takes is spaces in
        operator sections, as in '(. > 1)' after 'operator .>', they get those instead."""
        if not any(tok.kind in custom_op_kinds or tok.kind == NAME and tok.text == "operator" for tok in self.tokens):
            return
        changed_lines = self.lines_with_other_custom_ops()
        for line in changed_lines:
            for k, tok in enumerate(line.tokens):
                if k > 0 and "section" in (tok.role, line.tokens[k - 1].role):
                    tok.sep = " "
        # (checking takes a while in a big file, and there's usually nothing that changed)
        for line in changed_lines and self.lines_with_other_custom_ops():
            for tok in line.tokens:
                tok.sep = tok.ws

    def lines_with_other_custom_ops(self):
        """Get the lines that would have different custom operators in them with their new spacing."""
        def custom_ops(tokens):
            return [(tok.kind, tok.text) for tok in tokens if tok.kind in custom_op_kinds]
        respaced = "\n".join(
            "".join((tok.ws if k == 0 or line.verbatim else tok.sep) + tok.text for k, tok in enumerate(line.tokens))
            for line in self.lines
        )
        try:
            new_tokens = tokenize(respaced)
        except CoconutFormatError:
            return []
        new_lines = [[]]
        for tok in new_tokens:
            if tok.kind == NEWLINE:
                new_lines.append([])
            else:
                new_lines[-1].append(tok)
        return [line for line, new_line in zip(self.lines, new_lines) if custom_ops(line.tokens) != custom_ops(new_line)]

    # -------------------------------------------------------------------------------------------------------------------
    # BLANK LINES:
    # -------------------------------------------------------------------------------------------------------------------

    def keep_misread_operators(self):
        """Leave the spacing that shows that an operator is probably another language's as it was: a '.' or '$' with spaces around
        it, as in 'f . g' and 'f $ x', '++', as in 'xs ++ ys', and '<-', as in 'x <- xs', which mean f.g, (f$)(x), xs + +ys, and
        x < -xs, or that an assignment is probably meant to be an in-place backtick call, as in 'x `f`= y', since the compiler goes
        by it to warn about them (see Compiler.check_other_language_operators), and the space that makes '(. matches x)' an
        operator section."""
        for line in self.lines:
            # (an operator section can also be at the start of a line in brackets)
            if len(line.tokens) > 1 and line.tokens[0].kind == DOT and line.tokens[1].ws and line.tokens[1].text == "matches":
                line.tokens[1].sep = " "
            for k in range(1, len(line.tokens) - 1):
                prev, tok, nxt = line.tokens[k - 1:k + 2]
                if tok.kind == DOT and nxt.ws and nxt.text == "matches" and prev.kind not in (NAME, CLOSE):
                    nxt.sep = " "
                    continue
                if tok.kind == OP and tok.text.startswith("`") and nxt.text == "=" and not nxt.ws and prev.kind == NAME and (k == 1 or line.tokens[k - 2].kind == SEMI):
                    nxt.sep = ""
                    continue
                if prev.kind != CLOSE and k > 1 and line.tokens[k - 2].kind == DOT:
                    continue
                if tok.kind == DOT and tok.ws and nxt.ws and prev.kind in (NAME, CLOSE) and nxt.kind == NAME:
                    tok.sep = nxt.sep = " "
                elif tok.text == "$" and tok.ws and nxt.ws and prev.kind in (NAME, CLOSE) and nxt.kind in (NAME, NUMBER):
                    tok.sep = nxt.sep = " "
                elif tok.kind == nxt.kind == OP and not nxt.ws and k + 2 < len(line.tokens):
                    operand = line.tokens[k + 2]
                    if (
                        tok.text == nxt.text == "+" and is_atom_end(prev) and operand.kind in (NAME, NUMBER, STRING, OPEN)
                        or tok.text == "<" and nxt.text == "-" and tok.ws and operand.ws and prev.kind == NAME
                        # (before anything, if it looks like an assignment, as in 'x <- 5')
                        and (operand.kind == NAME or k == 1 or line.tokens[k - 2].kind == SEMI)
                    ):
                        nxt.sep = ""
                        operand.sep = " " if operand.ws else ""

    @staticmethod
    def is_def(line):
        """Whether a line starts a function or class definition."""
        tokens = line.tokens
        i = 0
        while i < len(tokens) and tokens[i].text in def_modifiers:
            i += 1
        if i + 1 >= len(tokens) or tokens[i].text not in def_keywords:
            return False
        # (def always starts a definition, including of an operator function, as in def (x) <op> (y): and def <op> x:,
        #  while class and data, which can also be names, only do when they're followed by a name)
        return tokens[i + 1].kind == NAME or tokens[i].kind == KEYWORD and tokens[i].text == "def"

    def set_blank_lines(self):
        """Work out how many blank lines go before each statement."""
        statements = [line for line in self.lines if line.starts_statement and line.tokens]
        opens_block = {}
        for i, line in enumerate(statements):
            following_code = None
            for later in statements[i + 1:]:
                if not later.is_comment:
                    following_code = later
                    break
            opens_block[i] = not line.is_comment and following_code is not None and following_code.depth > line.depth

        # which statements are definitions that take up more than one line, whether because they have a body or because they have
        #  brackets or a string that spans lines, as in 'def f(x) = ('
        continued = set(before for before, line in zip(self.lines, self.lines[1:]) if line.tokens and not line.starts_statement)
        multi_line_def = [
            self.is_def(line) and (opens_block[i] or line in continued or any("\n" in tok.text for tok in line.tokens))
            for i, line in enumerate(statements)
        ]

        def is_decorator(line):
            return line.tokens[0].text == "@" and line.tokens[0].role == "unary"

        # the index of the statement before each one, not counting range markers (so that the blank lines before the
        #  statements being formatted are the same as if all the code were being formatted)
        prev_index = {}
        last_index = None
        for i, line in enumerate(statements):
            prev_index[i] = last_index
            if not line.is_range_marker:
                last_index = i

        # which statements start a definition's group (its decorators and the comments right before it)
        group_start = set()
        for i, line in enumerate(statements):
            if multi_line_def[i]:
                start = i
                while start > 0:
                    before = statements[start - 1]
                    if (
                        before.depth == line.depth and statements[start].blank_before == 0
                        and (before.is_comment and not before.is_range_marker or is_decorator(before))
                    ):
                        start -= 1
                    else:
                        break
                group_start.add(start)

        # the 'where:' lines of match expressions, and any comments right before them, which are part of the definition that they're for
        #  if that's what they come after, as in 'def f(x) = match x:'
        where_lines = set()
        for i, line in reversed(tuple(enumerate(statements))):
            if [tok.text for tok in line.tokens if tok.kind != COMMENT] == ["where", ":"] or line.is_comment and i + 1 in where_lines:
                where_lines.add(i)

        last_at_depth = {}
        for i, line in enumerate(statements):
            depth = line.depth
            blank = line.blank_before
            # (the blank lines in a # fmt: off region stay as they are)
            if i > 0 and line.verbatim == "region" and statements[i - 1].verbatim == "region":
                if not line.is_range_marker:
                    last_at_depth[depth] = i
                    for deeper in [d for d in last_at_depth if d > depth]:
                        del last_at_depth[deeper]
                continue
            if i == 0:
                blank = 0
            blank = min(blank, max_top_level_blank_lines if depth == 0 else max_nested_blank_lines)
            wanted = max_top_level_blank_lines if depth == 0 else max_nested_blank_lines
            prev_i = prev_index[i]
            if prev_i is not None:
                prev = statements[prev_i]
                if opens_block.get(prev_i) and depth > prev.depth or is_decorator(prev) and not line.is_comment or i in where_lines:
                    blank = 0
                else:
                    # blank lines after a definition
                    last = last_at_depth.get(depth)
                    if last is not None and multi_line_def[last] and (last != prev_i or not opens_block[last]):
                        blank = wanted
                    # blank lines before a definition
                    if i in group_start and prev.depth >= depth:
                        blank = wanted
            line.blank_before = blank
            if not line.is_range_marker:
                if i not in where_lines:
                    last_at_depth[depth] = i
                for deeper in [d for d in last_at_depth if d > depth]:
                    del last_at_depth[deeper]

    # -------------------------------------------------------------------------------------------------------------------
    # RENDERING:
    # -------------------------------------------------------------------------------------------------------------------

    def prepare(self):
        """Work out all the formatting."""
        self.find_statements()
        self.assign_roles()
        self.resolve_spacing()
        self.keep_custom_operators()
        self.keep_misread_operators()
        # (after the spacing, since lines lined up with something in an earlier line move along with it)
        self.set_indentation()
        self.set_blank_lines()

    def render(self, spacing_lines=None):
        """Render the formatted code, using the new spacing within lines only for the lines in spacing_lines (all lines if None)."""
        out = []
        for i, line in enumerate(self.lines):
            if line.starts_statement and not line.tokens:
                # blank lines between statements are added back below
                continue
            if line.starts_statement and out:
                out.extend([""] * line.blank_before)
            out.append(line.render(spacing_lines is None or i in spacing_lines))
        return "\n".join(out) + "\n" if out else ""

    def respaced_lines(self):
        """Get the indices of the lines whose spacing within the line changes."""
        return [i for i, line in enumerate(self.lines) if line.render(True) != line.render(False)]

# -----------------------------------------------------------------------------------------------------------------------
# PIPELINES:
# -----------------------------------------------------------------------------------------------------------------------


def render_tokens(tokens):
    """Render tokens with the whitespace between them (but not before the first)."""
    return "".join((tok.ws if i else "") + tok.text for i, tok in enumerate(tokens))


def split_line_end(tokens):
    """Split the tokens of a line into (the ones that can be moved to other lines, the text of what stays at the end of the line
    after them: the 'where:' that starts its block and any comment)."""
    end = ""
    if tokens[-1].kind == COMMENT:
        end = "  " + tokens[-1].text
        tokens = tokens[:-1]
    if len(tokens) > 2 and tokens[-1].kind == COLON and tokens[-2].text == "where":
        end = " where:" + end
        tokens = tokens[:-2]
    return tokens, end


class PipelineSplitter(object):
    """Puts each step of the pipelines in formatted code on its own line, as in

        ys = (
            xs
            |> map$(f)
            |> list
        )

    for pipelines with at least min_pipes_to_split pipes that are a whole statement, the value of an assignment
    (or assignment function), or what's returned, yielded, or asserted, on a line of their own."""

    def __init__(self, code):
        self.code = code
        self.text_lines = code.split("\n")
        formatter = Formatter(code)
        formatter.find_statements()
        self.lines = formatter.lines
        # (index of the line, the lines to replace it with)
        self.candidates = []
        for i, line in enumerate(self.lines):
            if not line.tokens or not line.starts_statement or line.is_comment or line.verbatim:
                continue
            if i + 1 < len(self.lines) and not self.lines[i + 1].starts_statement:
                continue
            new_lines = self.split_line(line)
            if new_lines is not None:
                self.candidates.append((i, new_lines))

    @staticmethod
    def expression_start(tokens):
        """Get the index of the first token of the expression that makes up the statement in tokens
        (which are all at the top level of the statement), or None if it isn't one that gets split."""
        first = tokens[0]
        if first.kind == OP and first.text == "@":
            # (decorators)
            return None
        if first.text in ("return", "yield", "assert"):
            if first.text == "yield" and len(tokens) > 1 and tokens[1].text == "from":
                return 2
            return 1
        assign = None
        depth = 0
        for i, tok in enumerate(tokens):
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            elif depth == 0 and tok.kind == OP and tok.text == "=":
                assign = i
        if assign is None:
            return 0
        prefix = tokens[:assign]
        # (assignments, annotated assignments, and assignment functions, but not, e.g., if c: x = ...)
        if first.kind == KEYWORD and first.text not in ("def", "async"):
            return None
        depth = 0
        for tok in prefix:
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            elif depth == 0 and tok.kind in (SEMI, BACKSLASH):
                return None
            elif depth == 0 and tok.kind == COLON and first.kind == KEYWORD:
                return None
        return assign + 1

    @staticmethod
    def pipeline_steps(tokens):
        """Split tokens at their top-level pipes into [first step, (pipe, step), ...] if they're a pipeline
        with enough pipes and nothing that binds less tightly than a pipe, or get None."""
        steps = [[]]
        depth = 0
        for k, tok in enumerate(tokens):
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            elif depth == 0:
                if tok.kind in (COMMA, SEMI, COLON, BACKSLASH, PASSTHROUGH, LINE_PASSTHROUGH, COMMENT):
                    return None
                if tok.kind in (NAME, KEYWORD) and tok.text in lower_than_pipe_words and not LineWrapper.is_name(tokens, k):
                    return None
                if tok.kind == CUSTOM_AUGASSIGN:
                    return None
                if tok.kind == OP:
                    if tok.text in lower_than_pipe_ops or tok.text.endswith("=") and tok.text not in ("==", "!="):
                        return None
                    if tok.text in pipe_ops:
                        steps.append([tok])
                        continue
            if depth < 0:
                return None
            steps[-1].append(tok)
        if len(steps) - 1 < min_pipes_to_split or any(len(step) < (1 if i == 0 else 2) for i, step in enumerate(steps)):
            return None
        return steps

    def split_line(self, line):
        """Get the lines to replace line with to put the steps of its pipeline on their own lines, or None."""
        tokens, line_end = split_line_end(line.tokens)
        if not tokens or line_comment_regex.search(line_end):
            return None
        if any("\n" in tok.text for tok in tokens):
            return None
        start = self.expression_start(tokens)
        if start is None or start >= len(tokens):
            return None
        prefix, expr = tokens[:start], tokens[start:]
        if any(LineWrapper.starts_match(expr, k) for k in range(len(expr))):
            return None
        # (an already parenthesized pipeline keeps its parentheses, as does one that's the only argument of a call)
        paren = self.call_or_paren_start(expr)
        steps = self.pipeline_steps(expr[paren + 1:-1] if paren is not None else expr)
        if steps is None:
            return None
        if paren is not None:
            opening = render_tokens(prefix + expr[:paren + 1])
        elif prefix:
            opening = render_tokens(prefix) + " ("
        else:
            opening = "("
        step_indent = line.indent + indent_unit
        new_lines = [line.indent + opening, step_indent + render_tokens(steps[0])]
        for step in steps[1:]:
            new_lines.append(step_indent + step[0].text + " " + render_tokens(step[1:]))
        new_lines.append(line.indent + ")" + line_end)
        return new_lines

    @staticmethod
    def call_or_paren_start(tokens):
        """If tokens are in parentheses, or are a call of a (dotted) name with parentheses, get the index of the
        opening parenthesis, or else None."""
        i = 0
        if tokens[0].kind == NAME:
            i = 1
            while i + 1 < len(tokens) and tokens[i].kind == DOT and tokens[i + 1].kind == NAME:
                i += 2
        if i >= len(tokens) or tokens[i].kind != OPEN or tokens[i].text != "(" or tokens[-1].kind != CLOSE:
            return None
        if i and tokens[i].ws:
            # (a space before the parenthesis would make it an implicit call, not a call)
            return None
        depth = 0
        for j in range(i, len(tokens)):
            if tokens[j].kind == OPEN:
                depth += 1
            elif tokens[j].kind == CLOSE:
                depth -= 1
                if depth == 0:
                    return i if j == len(tokens) - 1 else None
        return None

    def render(self, which=None):
        """Render the code with the pipelines of the candidates at the given indices (all if None) split."""
        replacements = {}
        for k, (i, new_lines) in enumerate(self.candidates):
            if which is None or k in which:
                replacements[self.lines[i].lineno - 1] = new_lines
        out = []
        for lineno, text in enumerate(self.text_lines):
            out.extend(replacements.get(lineno, [text]))
        return "\n".join(out)


# -----------------------------------------------------------------------------------------------------------------------
# LINE WRAPPING:
# -----------------------------------------------------------------------------------------------------------------------


default_line_length = default_format_line_length

# how loosely each kind of delimiter binds (lines are split at the loosest delimiters in them first, as in Black)
comprehension_priority = 200
comma_priority = 180
ternary_priority = 160
logic_priority = 140
string_priority = 120
comparison_priority = 100
custom_op_priority = 95
dot_priority = 10
op_priorities = {}
for _op in ("==", "!=", "<", ">", "<=", ">=", "≠", "\xac=", "≤", "≥", "⊆", "⊇", "⊊", "⊋"):
    op_priorities[_op] = comparison_priority
for _op in pipe_ops:
    op_priorities[_op] = 98
for _op in _compositions + tuple(op for op in _unicode_ops if "∘" in op):
    op_priorities[_op] = 94 if _op in ("..", "∘") else 97
op_priorities["??"] = 96
op_priorities["::"] = 93
for _ops, _priority in (
    (("|", "∪"), 90),
    (("^",), 80),
    (("&:",), 75),
    (("&", "∩"), 70),
    (("<<", ">>", "\xab", "\xbb"), 60),
    (("+", "-"), 50),
    (("*", "/", "//", "%", "@", "\xd7", "\xf7", "\xf7/"), 40),
):
    for _op in _ops:
        op_priorities[_op] = _priority

augmented_assign_ops = frozenset(op + "=" for op in _augmentable)
lambda_arrows = ("=>", "⇒")
# the most lambdas that can be inside of each other on a line before it gets split like one that's too long
max_lambda_levels = 2
# the tokens that can come right before the brackets of lambda parameters and callable types, which can't get a trailing comma
no_trailing_comma_after = frozenset(("=>", "⇒", "->", "→"))
# the keywords that an expression can start with
expression_keywords = frozenset(("not", "await", "None", "True", "False"))

# what a compound statement that isn't a definition can start with
block_words = frozenset(("if", "elif", "else", "while", "for", "with", "try", "except", "finally", "async", "match", "case"))


class LineWrapper(object):
    """Splits the lines of formatted code that are line_length characters or longer (not counting a comment at the end) onto
    several lines, as Black does, as in

        result = some_function(
            first_argument, second_argument, third_argument
        )

    putting what's in a pair of brackets on its own lines (with each item on its own line, and a trailing comma, if
    they don't fit on one, or if they're the parameters of a function or the fields of a data type), or, for the value
    of an assignment (or of a return, yield, or assert) and the condition of an if, elif, while, or for, adding
    parentheses to split it at its operators, as in

        if (
            first_condition
            and second_condition
        ):

    or, for a compound statement with its body on the same line, putting the body on its own line, as in

        if condition:
            return some_function(first_argument, second_argument)

    or, for a pattern, putting each of the items in its brackets on its own line, as in

        case Point(
            x=int(x),
            y=int(y),
        ):

    Only single-line statements are wrapped, along with the lines of a statement spanning several lines that are inside
    brackets and have no unclosed brackets."""

    def __init__(self, code, line_length=default_line_length):
        self.code = code
        self.line_length = line_length
        self.text_lines = code.split("\n")
        formatter = Formatter(code)
        formatter.find_statements()
        formatter.assign_roles()
        self.lines = formatter.lines
        # (index of the line, the lines to replace it with)
        self.candidates = []
        statements = []
        for i, line in enumerate(self.lines):
            if not line.tokens:
                continue
            if line.starts_statement:
                statements.append([i])
            elif statements:
                statements[-1].append(i)
        for statement in statements:
            first = self.lines[statement[0]]
            if first.is_comment or not self.can_wrap([tok for i in statement for tok in self.lines[i].tokens], len(statement) > 1):
                continue
            self.mark_patterns([tok for i in statement for tok in self.lines[i].tokens if tok.kind != COMMENT])
            if len(statement) == 1:
                if self.too_long(first):
                    self.add_candidate(statement[0], self.statement_lines)
                continue
            params_start, params_end = self.param_lines(statement)
            # (what's last can be on several lines itself)
            can_have_comma = not self.ends_without_comma([
                tok for i in statement[params_start + 1:params_end] for tok in self.lines[i].tokens if tok.kind != COMMENT
            ])
            guards = self.param_guards(statement)
            depth = 0
            # (the last token before the line, other than comments)
            prev = None
            splits_import = self.is_import(first.tokens) and any(self.too_long(self.lines[i]) for i in statement[1:])
            for k, i in enumerate(statement):
                line = self.lines[i]
                tokens = [tok for tok in line.tokens if tok.kind != COMMENT]
                guard = guards.get(k) if tokens else None
                if guard is not None and not (guard is tokens[0] or tokens[-1].kind == COMMA):
                    self.add_guard_candidate(i, tokens, guard)
                elif params_start < k < params_end and tokens:
                    # (whether the line has the last parameter)
                    is_last = all(tok.kind == COMMENT for i2 in statement[k + 1:params_end] for tok in self.lines[i2].tokens)
                    needs_comma = is_last and tokens[-1].kind != COMMA and can_have_comma
                    self.add_params_candidate(i, tokens, starts_param=depth == 1 and prev.kind in (OPEN, COMMA), needs_comma=needs_comma)
                elif depth > 0 and tokens and self.is_balanced(tokens) and self.too_long(line):
                    # (whether the line is all that's in a pair of brackets)
                    next_tokens = self.lines[statement[k + 1]].tokens if k + 1 < len(statement) else []
                    whole_body = prev.kind == OPEN and bool(next_tokens) and next_tokens[0].kind == CLOSE
                    trailing_comma = whole_body and self.can_have_trailing_comma([prev] + tokens + next_tokens, 0, len(tokens) + 1)
                    self.add_candidate(i, lambda tokens, indent: self.continuation_lines(tokens, indent, whole_body, trailing_comma))
                elif k == 0 and tokens and self.too_long(line):
                    # (a definition with something else on several lines, as in def f(x, y) = ( before a split pipeline)
                    for start, end in self.bracket_pairs(tokens):
                        if self.splits_params(tokens, start, end):
                            self.add_candidate(i, lambda tokens, indent: self.bracket_lines(tokens, start, end, indent, explode=True))
                            break
                # (once one of the lines of names in an import is too long, every name in it gets its own line)
                elif k > 0 and tokens and splits_import and self.is_balanced(tokens) and not self.too_long(line):
                    next_tok = next((tok for i2 in statement[k + 1:] for tok in self.lines[i2].tokens if tok.kind != COMMENT), None)
                    is_last = next_tok is not None and next_tok.kind == CLOSE
                    self.add_candidate(i, lambda tokens, indent: self.comma_item_lines(tokens, indent, trailing_comma=is_last))
                if tokens:
                    prev = tokens[-1]
                for tok in line.tokens:
                    if tok.kind == OPEN:
                        depth += 1
                    elif tok.kind == CLOSE:
                        depth -= 1

    @staticmethod
    def is_import(tokens):
        """Whether tokens are the first line of a from ... import ( statement whose names start on the next line."""
        code = [tok for tok in tokens if tok.kind != COMMENT]
        return len(code) > 2 and code[0].text in ("from", "lazy") and code[-1].text == "(" and code[-2].text == "import"

    def param_lines(self, statement):
        """Get the (index of the line that opens the parameters, index of the line that closes them) of a definition whose
        lines are at the indices in statement, if there's nothing else on the lines between those (else (-1, -1))."""
        tokens, line_nums = [], []
        for k, i in enumerate(statement):
            for tok in self.lines[i].tokens:
                if tok.kind != COMMENT:
                    tokens.append(tok)
                    line_nums.append(k)
        for start, end in self.bracket_pairs(tokens):
            if self.splits_params(tokens, start, end):
                if line_nums[start] < line_nums[start + 1] and line_nums[end - 1] < line_nums[end]:
                    return line_nums[start], line_nums[end]
                break
        return -1, -1

    def param_guards(self, statement):
        """Get the if of each guard after the parameters of a definition or statement lambda in the statement whose lines are at the given
        indices, by the index in it of the line that the last parameter ends on, if they're split so that it can get a comma after
        it and the guard its own line."""
        tokens, line_nums = [], []
        for k, i in enumerate(statement):
            for tok in self.lines[i].tokens:
                if tok.kind != COMMENT:
                    tokens.append(tok)
                    line_nums.append(k)
        guards = {}
        if not any(tok.text == "if" for tok in tokens):
            return guards
        top_level_pairs = self.bracket_pairs(tokens)
        for start, end in Formatter.matching_closes(tokens).items():
            if not (line_nums[start] < line_nums[start + 1] and line_nums[end - 1] < line_nums[end]):
                continue
            is_lambda = end + 1 < len(tokens) and tokens[end + 1].text in lambda_arrows and start and tokens[start - 1].text == "def"
            if not is_lambda and not ((start, end) in top_level_pairs and self.splits_params(tokens, start, end)):
                continue
            guard = self.param_guard_start(tokens[start + 1:end])
            if not guard:
                continue
            params, guard = tokens[start + 1:start + 1 + guard], start + 1 + guard
            commas = self.top_level_indices(params, lambda tok: tok.kind == COMMA)
            # (a statement lambda's parameters can be on one line of their own)
            if is_lambda and any(line_nums[start + 1 + i] == line_nums[start + 2 + i] for i in commas if i + 1 < len(params)):
                continue
            # (the comma would be part of a statement lambda that's the default of the last parameter)
            if not self.top_level_indices(params, lambda tok: tok.text == "def"):
                guards[line_nums[guard - 1]] = tokens[guard]
        return guards

    def add_guard_candidate(self, i, tokens, guard):
        """Add a candidate to put a comma at the end of the line at index i, which has the given tokens, for the parameters on it that have
        the given guard after them, and if that's on it too, to put it on its own line."""
        def wrap(tokens, indent):
            start = next((k for k, tok in enumerate(tokens) if tok is guard), len(tokens))
            params, guard_tokens = tokens[:start], tokens[start:]
            if self.is_balanced(params):
                new_lines = self.comma_item_lines(params, indent, trailing_comma=True)
            else:
                new_lines = [indent + render_tokens(params) + ("" if params[-1].kind == COMMA else ",")]
            if guard_tokens:
                new_lines += self.body_lines(guard_tokens, indent) if self.is_balanced(guard_tokens) else [indent + render_tokens(guard_tokens)]
            return new_lines

        self.add_candidate(i, wrap)

    def add_params_candidate(self, i, tokens, starts_param, needs_comma):
        """Add a candidate to put each of the parameters on the line at index i, which has the given tokens, on its own
        line, with a comma after the last one if needs_comma, if they aren't yet."""
        is_balanced = self.is_balanced(tokens)
        if is_balanced and starts_param:
            self.add_candidate(i, lambda tokens, indent: self.comma_item_lines(tokens, indent, trailing_comma=needs_comma))
        elif needs_comma:
            split = is_balanced and self.too_long(self.lines[i])
            self.add_candidate(i, lambda tokens, indent: (
                self.comma_item_lines(tokens, indent, trailing_comma=True) if split else [indent + render_tokens(tokens) + ","]
            ))
        elif is_balanced and self.too_long(self.lines[i]):
            self.add_candidate(i, lambda tokens, indent: self.continuation_lines(tokens, indent, whole_body=False))

    def add_candidate(self, i, wrap):
        """Add a candidate to replace the line at index i with the lines wrap gives for its tokens."""
        line = self.lines[i]
        if line.verbatim:
            return
        tokens, line_end = split_line_end(line.tokens)
        new_lines = wrap(tokens, line.indent)
        if new_lines is None or new_lines == [line.indent + render_tokens(tokens)]:
            return
        new_lines[-1] += line_end
        self.candidates.append((i, new_lines))

    @classmethod
    def starts_match(cls, tokens, k):
        """Whether the token at index k starts pattern matching or a match expression, other than in a definition (as in match def)
        or a case (as in case <pattern> = <value>)."""
        return (
            tokens[k].kind in (NAME, KEYWORD) and tokens[k].text in pattern_matching_words
            and not cls.is_name(tokens, k)
            and cls.def_start(tokens[k:]) is None
            and not (k == 0 and tokens[k].text == "case")
        )

    @staticmethod
    def is_name(tokens, k):
        """Whether what's at index k can only be a name even if it's a soft keyword, going by what comes right before and after it."""
        nxt = tokens[k + 1] if k + 1 < len(tokens) else None
        return tokens[k].kind == NAME and (
            k > 0 and tokens[k - 1].kind == DOT and not tokens[k].ws
            or nxt is None
            or nxt.kind in (COMMA, CLOSE, COLON, SEMI, COMMENT)
            or nxt.kind == DOT and not nxt.ws
            or nxt.text in after_name_words
        )

    @classmethod
    def can_wrap(cls, tokens, several_lines=False):
        """Whether a statement (on several_lines or just one) can be wrapped."""
        depth = 0
        for k, tok in enumerate(tokens):
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            # (semicolons in brackets separate the items of a tuple type or the rows of an array, not statements)
            if tok.kind == SEMI and depth == 0:
                return False
            if tok.kind in (BACKSLASH, PASSTHROUGH, LINE_PASSTHROUGH) or "\n" in tok.text:
                return False
            # (moving these comments could change what they apply to)
            if tok.kind == COMMENT and line_comment_regex.search(tok.text):
                return False
            if tok.kind in (NAME, KEYWORD) and (k == 0 or tokens[k - 1].kind != DOT):
                # (the lines of a match expression in brackets are its cases, not just what's in them)
                if several_lines and depth > 0 and cls.starts_match(tokens, k) and not (k + 1 < len(tokens) and tokens[k + 1].kind == OPEN and not tokens[k + 1].ws):
                    return False
                # (other than at the end of a line, which split_line_end keeps where it is, or as a name)
                if (
                    tok.text == "where" and depth == 0 and k + 1 < len(tokens) and tokens[k + 1].kind == COLON
                    and any(other.kind != COMMENT for other in tokens[k + 2:])
                ):
                    return False
        return True

    @classmethod
    def mark_patterns(cls, tokens):
        """Mark the tokens of the patterns in a statement, other than the parameters of a definition and those after 'matches' (which
        are split like expressions)."""
        in_with = False
        depth = 0
        for k, tok in enumerate(tokens):
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            if tok.kind not in (NAME, KEYWORD) or k > 0 and tokens[k - 1].kind == DOT:
                continue
            in_with = in_with or tok.text == "with"
            ends = ("in",) if tok.text == "for" else with_target_ends if in_with and tok.text == "as" else None
            if ends is not None:
                cls.mark_pattern(tokens, k + 1, ends)
        pattern = cls.pattern_range(tokens)
        if pattern is not None:
            cls.mark_pattern(tokens, pattern[0], end=pattern[1])

    @staticmethod
    def mark_pattern(tokens, start, ends=(), end=None):
        """Mark the tokens from the one at index start up to the first top-level one that's in ends (or the one at index end)."""
        depth = 0
        for tok in tokens[start:end]:
            if depth == 0 and tok.text in ends:
                break
            depth += 1 if tok.kind == OPEN else -1 if tok.kind == CLOSE else 0
            tok.in_pattern = True

    @staticmethod
    def for_index(tokens):
        """Get the index of the for of a for statement (which can have async, match, and with before it), or None if it isn't one."""
        k = 0
        while k < len(tokens) - 1 and tokens[k].text in ("async", "match", "with"):
            k += 1
        return k if tokens[k].kind == KEYWORD and tokens[k].text == "for" else None

    @classmethod
    def pattern_range(cls, tokens):
        """Get the (start, end) indices of the pattern of a case, match <pattern> in <value>, or for statement, or a destructuring
        assignment (if it couldn't also be an assignment to an attribute or item), or None."""
        def first_index(test, start=1):
            """Get the index of the first top-level token at or after start that passes test."""
            return next((i for i in cls.top_level_indices(tokens, test) if i >= start), None)

        if cls.def_start(tokens) is not None:
            return None
        for_index = cls.for_index(tokens)
        if for_index is not None:
            end = first_index(lambda tok: tok.text == "in", for_index + 1)
            return None if end is None else (for_index + 1, end)
        start = 0
        if tokens[0].kind == NAME and tokens[0].text in ("match", "case") and len(tokens) > 1 and not cls.is_name(tokens, 0) and (
            tokens[1].kind != OPEN or tokens[1].ws
        ):
            start = 1
        if start and tokens[0].text == "case":
            end = first_index(lambda tok: tok.kind == COLON or tok.text == "if" or tok.kind == OP and tok.text == "=", start=2)
            return None if end is None else (start, end)
        if tokens[start].kind == KEYWORD and tokens[start].text not in ("None", "True", "False"):
            return None
        assigns = cls.top_level_indices(tokens, lambda tok: tok.kind == OP and tok.text == "=" and tok.role == "binary")
        if start:
            end = assigns[0] if assigns else first_index(lambda tok: tok.text == "in", start + 1)
            return None if end is None or end <= start else (start, end)
        if len(assigns) != 1 or cls.top_level_indices(tokens[:assigns[0]], lambda tok: tok.kind == COLON):
            return None
        target = tokens[:assigns[0]]
        # (the brackets in f(x).y and f(x)[y] aren't those of a pattern, nor are those in x[y])
        for open_index, close_index in cls.bracket_pairs(target):
            if (
                close_index + 1 < len(target) and (target[close_index + 1].kind == DOT or target[close_index + 1].kind == OPEN and not target[close_index + 1].ws)
                or target[open_index].text == "[" and open_index and is_atom_end(target[open_index - 1])
            ):
                return None
        return (0, assigns[0])

    def works_alone(self, k):
        """Whether the statement of the k-th candidate, compiled on its own, does the same thing wrapped as it did
        before, or None if it can't be compiled on its own."""
        i, new_lines = self.candidates[k]
        line = self.lines[i]
        if not line.starts_statement:
            return None
        indent = line.indent
        original = [self.text_lines[line.lineno - 1][len(indent):]]
        wrapped = [new_line[len(indent):] for new_line in new_lines]
        tokens = [tok for tok in line.tokens if tok.kind != COMMENT]
        if tokens[-1].kind == COLON:
            original.append(indent_unit + "pass")
            wrapped.append(indent_unit + "pass")
        header = None
        if tokens[0].text in ("return", "yield"):
            header = "def formatter_check():"
        elif self.def_start(tokens) == 0 and tokens[0].text == "case":
            header = "case def formatter_check:"
        elif self.def_start(tokens) == 0 and tokens[0].text == "type":
            # (this only means something before the cases that come after it)
            return None
        if header is not None:
            original = [header] + [indent_unit + text for text in original]
            wrapped = [header] + [indent_unit + text for text in wrapped]
        # (custom operators have to be declared for the statements that use them to compile)
        declarations = ["operator " + tok_text for tok_text in sorted({tok.text for tok in tokens if tok.kind == CUSTOM_OP})]
        original, wrapped = "\n".join(declarations + original) + "\n", "\n".join(declarations + wrapped) + "\n"
        try:
            isolated_verifier.summarize(original)
        except CoconutException:
            return None
        return isolated_verifier.same(original, wrapped, added_parens=True)

    def fits(self, indent, tokens, end=""):
        """Whether tokens, followed by the text in end, fit on a line with the given indentation: in fewer than line_length characters,
        and without too many lambdas inside of each other to read."""
        return indent_width(indent) + len(render_tokens(tokens)) + len(end) < self.line_length and self.lambda_levels(tokens) <= max_lambda_levels

    def too_long(self, line):
        """Whether what's on a line, other than a comment at its end, doesn't fit on it."""
        tokens = line.tokens
        if tokens[-1].kind == COMMENT:
            tokens = tokens[:-1]
        return bool(tokens) and not self.fits(line.indent, tokens)

    @staticmethod
    def lambda_levels(tokens):
        """Get the most lambdas that are inside of each other anywhere in tokens, counting ones like x => y => z or x => (y => z), which
        are just functions that take their arguments one at a time, as one."""
        if sum(1 for tok in tokens if tok.text in lambda_arrows or tok.text in lambda_keywords) <= max_lambda_levels:
            return 0
        frames = [LambdaFrame(0)]
        most = 0
        # where the bodies of lambdas start, including any parentheses around them
        body_starts = set()
        last_open = None
        for i, tok in enumerate(tokens):
            frame = frames[-1]
            start = None
            is_def = False
            if tok.kind == OPEN:
                if tok.text == "(" and i in body_starts:
                    body_starts.add(i + 1)
                frames.append(LambdaFrame(frame.level, i))
            elif tok.kind == CLOSE:
                last_open = frame.open_index
                if len(frames) > 1:
                    frames.pop()
            elif tok.kind in (COMMA, SEMI) or tok.kind == KEYWORD and tok.text == "for":
                if frame.params_start is None:
                    frame.level = frame.item_level
            elif tok.text in lambda_keywords:
                frame.params_start = i
            elif tok.kind == COLON and frame.params_start is not None:
                start, frame.params_start = frame.params_start, None
            elif tok.kind == KEYWORD and tok.text == "def":
                frame.def_start = i
                while frame.def_start and tokens[frame.def_start - 1].text in def_modifiers:
                    frame.def_start -= 1
            elif tok.kind == OP and tok.text == "=":
                # (that was the start of an assignment function)
                frame.def_start = None
            elif tok.text in lambda_arrows:
                is_def = frame.def_start is not None
                if is_def:
                    start, frame.def_start = frame.def_start, None
                elif i and tokens[i - 1].kind == CLOSE:
                    start = last_open
                else:
                    start = i - 1 if i and tokens[i - 1].kind == NAME else i
            if start is not None:
                if start not in body_starts:
                    frame.level += 1
                    most = max(most, frame.level)
                # (the body of a statement lambda includes any commas and semicolons after it)
                if is_def:
                    frame.item_level = frame.level
                body_starts.add(i + 1)
        return most

    @staticmethod
    def is_balanced(tokens):
        """Whether every bracket in tokens is closed in them."""
        depth = 0
        for tok in tokens:
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
                if depth < 0:
                    return False
        return depth == 0

    @staticmethod
    def bracket_pairs(tokens):
        """Get the (opening index, closing index) of each top-level pair of brackets in tokens with something in them."""
        pairs = []
        depth = 0
        start = None
        for i, tok in enumerate(tokens):
            if tok.kind == OPEN:
                if depth == 0:
                    start = i
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
                if depth == 0 and start is not None:
                    if i > start + 1:
                        pairs.append((start, i))
                    start = None
                elif depth < 0:
                    depth = 0
                    start = None
        return pairs

    @classmethod
    def def_start(cls, tokens):
        """Get the index that the parameters of the definition that tokens are (of a function, class, or data type, or a
        line of a case def, like case(x, xs if cond) = ... or type(x: int) -> str) come after, or None if they aren't one."""
        k = 0
        while k < len(tokens) and tokens[k].text in def_modifiers:
            k += 1
        if k < len(tokens) and tokens[k].text in def_keywords and (
            tokens[k].kind == KEYWORD or k + 1 < len(tokens) and tokens[k + 1].kind == NAME
        ):
            return k
        if len(tokens) > 1 and tokens[1].text == "(" and not tokens[1].ws:
            if tokens[0].text == "case" and tokens[0].kind == NAME:
                return 0
            if tokens[0].text == "type":
                pairs = cls.bracket_pairs(tokens)
                if pairs and pairs[0][0] == 1 and pairs[0][1] + 1 < len(tokens) and tokens[pairs[0][1] + 1].text in ("->", "→"):
                    return 0
        return None

    @staticmethod
    def is_op_name(tokens, k, start, end):
        """Whether the brackets at tokens[start] and tokens[end] have the operator that the definition at tokens[k] defines in
        them, as in def (+)(self, other)."""
        return start == k + 1 and end + 1 < len(tokens) and tokens[end + 1].kind == OPEN

    def splits_params(self, tokens, start, end):
        """Whether the brackets at tokens[start] and tokens[end] have the parameters of a function or the fields of a data
        type in them, which each go on their own line if they're split, rather than, e.g., the base classes of a class."""
        k = self.def_start(tokens)
        return (
            k is not None and tokens[k].text != "class" and tokens[start].text == "("
            and not self.top_level_indices(tokens[:start], lambda tok: tok.text == "=")
            and not self.is_op_name(tokens, k, start, end)
            and all(
                tokens[k + i].text != "(" or self.is_op_name(tokens, k, k + i, k + j)
                for i, j in self.bracket_pairs(tokens[k:start])
            )
        )

    @classmethod
    def param_guard_start(cls, tokens):
        """Get the index of the if of the guard that the parameters in tokens end with, as in case(x, xs if cond), or None. A guard can't
        have a comma after it, but it can have one before it."""
        starts = []
        for i in cls.top_level_indices(tokens, lambda tok: tok.kind == KEYWORD and tok.text in ("if", "else", "for")):
            if tokens[i].text == "if":
                starts.append(i)
            elif tokens[i].text == "for" or not starts:
                return None
            else:
                starts.pop()
        return starts[0] if starts else None

    @classmethod
    def ends_without_comma(cls, tokens):
        """Whether the items in tokens end with something that can't have a comma after it: a guard, or a statement lambda, which would
        take the comma as part of its value."""
        return cls.param_guard_start(tokens) is not None or bool(cls.top_level_indices(tokens, lambda tok: tok.text == "def"))

    def can_have_trailing_comma(self, tokens, start, end):
        """Whether there can be a comma right before the closing bracket at tokens[end], which tokens[start] opens."""
        if end + 1 < len(tokens) and tokens[end + 1].text in no_trailing_comma_after and not self.splits_params(tokens, start, end):
            return False
        return not self.ends_without_comma(tokens[start + 1:end])

    @staticmethod
    def top_level_indices(tokens, test):
        """Get the indices of the top-level tokens in tokens that pass test."""
        indices = []
        depth = 0
        for i, tok in enumerate(tokens):
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            elif depth == 0 and test(tok):
                indices.append(i)
        return indices

    @staticmethod
    def delimiters(tokens):
        """Get the (index, priority) of the top-level delimiters in tokens that a line can be split before
        (or, for commas, after), not counting the first token."""
        delimiters = []
        depth = 0
        seen_for = seen_if = in_lambda = in_lambda_body = for_needs_in = False
        prev = None
        for i, tok in enumerate(tokens):
            nxt = tokens[i + 1] if i + 1 < len(tokens) else None
            priority = None
            if tok.kind == OPEN:
                depth += 1
            elif tok.kind == CLOSE:
                depth -= 1
            elif depth == 0:
                text = tok.text
                if tok.kind == COMMA:
                    # (not one between the variables of a comprehension, as in Black)
                    if not in_lambda and not for_needs_in:
                        priority = comma_priority
                        in_lambda_body = False
                elif tok.kind == COLON:
                    if in_lambda:
                        in_lambda = False
                        in_lambda_body = True
                elif tok.kind == OP and text in ("=>", "\u21d2"):
                    in_lambda_body = True
                elif tok.kind == DOT:
                    # (method calls after calls or subscripts, as in x.f(a).g(b), as in Black)
                    if tok.role == "attr" and prev is not None and prev.kind == CLOSE:
                        priority = dot_priority
                elif tok.kind in (NAME, KEYWORD):
                    if text in lambda_keywords:
                        in_lambda = True
                    elif text == "for" or text == "async" and nxt is not None and nxt.text == "for":
                        if text == "for":
                            seen_for = for_needs_in = True
                        if prev is None or prev.text != "async":
                            priority = comprehension_priority
                    elif text == "if":
                        seen_if = True
                        priority = comprehension_priority if seen_for else ternary_priority
                    elif text == "else" or text == "then" and seen_if:
                        priority = ternary_priority
                    elif text in ("and", "or"):
                        priority = logic_priority
                    elif text == "in":
                        if for_needs_in:
                            for_needs_in = False
                        elif prev is None or prev.text != "not":
                            priority = comparison_priority
                    elif text == "not":
                        if nxt is not None and nxt.text == "in":
                            priority = comparison_priority
                    elif text == "is":
                        priority = comparison_priority
                elif tok.kind == STRING:
                    if prev is not None and prev.kind == STRING:
                        priority = string_priority
                elif tok.kind == CUSTOM_OP:
                    if tok.role == "binary":
                        priority = custom_op_priority
                elif tok.kind == OP and len(text) > 2 and text.startswith("`") and text.endswith("`"):
                    if is_atom_end(prev):
                        priority = custom_op_priority
                elif tok.kind == OP and tok.role == "binary":
                    priority = op_priorities.get(text)
            # (lambdas' parameters and bodies are only split at the commas after them)
            if priority is not None and i > 0 and not ((in_lambda or in_lambda_body) and priority != comma_priority):
                delimiters.append((i, priority))
            prev = tok
        return delimiters

    @classmethod
    def header_end(cls, tokens):
        """Get the index of the colon that ends the header of a compound statement with its body on the same line, or None if it isn't
        one."""
        if cls.def_start(tokens) is None and (tokens[0].text not in block_words or cls.is_name(tokens, 0)):
            return None
        # (the first colon in def f(x) = lambda y: y is the lambda's)
        ends = cls.top_level_indices(tokens, lambda tok: tok.kind == COLON or tok.text in lambda_keywords or tok.kind == OP and tok.text == "=")
        return ends[0] if ends and tokens[ends[0]].kind == COLON and ends[0] < len(tokens) - 1 else None

    def header_and_body_lines(self, tokens, header_end, indent):
        """Get the lines to split a compound statement with its body on the same line into, with the body on its own line."""
        header, body = tokens[:header_end + 1], tokens[header_end + 1:]
        self.mark_patterns(body)
        new_lines = []
        for part, part_indent in ((header, indent), (body, indent + indent_unit)):
            text = render_tokens(part)
            part_lines = None if self.fits(part_indent, part) else self.statement_lines(part, part_indent)
            new_lines += [part_indent + text] if part_lines is None else part_lines
        return new_lines

    def statement_lines(self, tokens, indent):
        """Get the lines to replace a single-line statement with, or None."""
        first = tokens[0]
        # what's before anything else that can be split, since the body often fits on a line of its own
        header_end = self.header_end(tokens)
        if header_end is not None:
            return self.header_and_body_lines(tokens, header_end, indent)
        value = self.value_range(tokens)
        # the values of cases, as in case(x, xs if cond) = ... and case [x] + xs if cond = ..., rather than their patterns, so that
        #  the patterns of all the cases stay easy to compare
        if first.text == "case" and value is not None and tokens[value[0] - 1].text == "=" and self.fits(indent, tokens[:value[0]], " ("):
            new_lines = self.case_value_lines(tokens, value[0], indent)
            if new_lines is not None:
                return new_lines
        # function and class definitions, which split their parameters, rather than a short value after them
        k = self.def_start(tokens)
        if k is not None:
            # (splitting the parameters, rather than the type parameters, if there are any)
            pairs = [(start, end) for start, end in self.bracket_pairs(tokens) if start > k and not self.is_op_name(tokens, k, start, end)]
            pairs.sort(key=lambda pair: tokens[pair[0]].text != "(")
            assign = self.top_level_indices(tokens, lambda tok: tok.kind == OP and tok.text == "=")
            # (assignment functions, like def f(x) = ..., split their value instead, if the rest fits and the value is
            #  longer than the parameters)
            if assign and self.fits(indent, tokens[:assign[0] + 1], " (") and (
                not pairs or pairs[0][0] > assign[0]
                or len(render_tokens(tokens[assign[0] + 1:])) >= len(render_tokens(tokens[pairs[0][0] + 1:pairs[0][1]]))
            ):
                new_lines = self.value_lines(tokens, assign[0] + 1, len(tokens), indent)
                if new_lines is None:
                    # (values that are already in brackets get split there)
                    new_lines = self.right_hand_lines(tokens, indent, require_fit=True, min_start=assign[0] + 1)
                if new_lines is not None:
                    return new_lines
            if pairs and (not assign or pairs[0][0] < assign[0]):
                start, end = pairs[0]
                return self.bracket_lines(tokens, start, end, indent, explode=self.splits_params(tokens, start, end))
            return None
        # from ... import ..., which gets parentheses around what it imports
        if first.text == "from":
            imports = self.top_level_indices(tokens, lambda tok: tok.text == "import")
            if imports and imports[0] + 1 < len(tokens):
                start = imports[0] + 1
                if tokens[start].kind == OPEN:
                    if (start, len(tokens) - 1) in self.bracket_pairs(tokens):
                        return self.bracket_lines(tokens, start, len(tokens) - 1, indent, explode=True)
                elif tokens[start].text != "*":
                    body = self.comma_item_lines(tokens[start:], indent + indent_unit, trailing_comma=True)
                    return [indent + render_tokens(tokens[:start]) + " ("] + body + [indent + ")"]
            return None
        # patterns, unless there's a longer value or guard after them that can be split instead
        pattern = self.pattern_range(tokens)
        if pattern is not None:
            rest = self.guard_range(tokens) or value
            if (
                rest is None
                or len(render_tokens(tokens[rest[0]:rest[1]])) < len(render_tokens(tokens[pattern[0]:pattern[1]]))
                or not self.fits(indent, tokens[:rest[0]], " (")
            ):
                new_lines = self.pattern_lines(tokens, pattern[0], pattern[1], indent)
                if new_lines is not None:
                    return new_lines
        # the guard of a case, unless there's a longer value after it that can be split instead
        guard = self.guard_range(tokens)
        if guard is not None and self.fits(indent, tokens[:guard[0]], " (") and (
            value is None
            or len(render_tokens(tokens[value[0]:value[1]])) < len(render_tokens(tokens[guard[0]:guard[1]]))
            or not self.fits(indent, tokens[:value[0]], " (")
        ):
            value = guard
        if value is not None:
            new_lines = self.value_lines(tokens, value[0], value[1], indent)
            if new_lines is not None:
                return new_lines
        return self.right_hand_lines(tokens, indent)

    def case_value_lines(self, tokens, start, indent):
        """Get the lines to split a case of a match expression or case def into at its value, which starts at tokens[start], or None."""
        value = tokens[start:]
        pairs = self.bracket_pairs(value)
        # (anything other than just a call of a name or something in brackets goes on a line of its own if it fits on one)
        is_call = bool(pairs) and pairs[-1][1] == len(value) - 1 and all(
            tok.kind == NAME or tok.text in (".", "$", "await") for tok in value[:pairs[-1][0]]
        )
        if not is_call and value[-1].kind != COLON and self.fits(indent + indent_unit, value):
            return self.parenthesized_lines(tokens, start, len(tokens), indent)
        new_lines = self.value_lines(tokens, start, len(tokens), indent)
        if new_lines is None:
            # (values that are already in brackets get split there)
            new_lines = self.right_hand_lines(tokens, indent, require_fit=True, min_start=start)
        return new_lines

    def pattern_lines(self, tokens, start, end, indent):
        """Get the lines to split a statement into at the pattern between tokens[start] and tokens[end] (at its operators, in
        parentheses, or else its longest pair of brackets), or None."""
        pattern = tokens[start:end]
        priorities = [priority for _, priority in self.delimiters(pattern)]
        if priorities and max(priorities) != comma_priority:
            return self.parenthesized_lines(tokens, start, end, indent)
        pairs = [pair for pair in self.bracket_pairs(pattern) if start or pair[0] or tokens[end].text == "="]
        if not pairs:
            return None
        open_index, close_index = max(pairs, key=lambda pair: len(render_tokens(pattern[pair[0]:pair[1]])))
        open_index, close_index = start + open_index, start + close_index
        if not self.fits(indent, tokens[:open_index + 1]):
            return None
        return self.bracket_lines(tokens, open_index, close_index, indent)

    @classmethod
    def guard_range(cls, tokens):
        """Get the (start, end) indices of the guard of a case, except, or match <pattern> in <value>, as in case <pattern> if <guard>:, or
        None."""
        if tokens[0].text not in ("case", "except", "match") or cls.top_level_indices(tokens, lambda tok: tok.text in lambda_keywords):
            return None
        # (the guard's if is the only one without an else)
        starts = []
        for i in cls.top_level_indices(tokens, lambda tok: tok.kind == KEYWORD and tok.text in ("if", "else")):
            if tokens[i].text == "if":
                starts.append(i)
            elif starts:
                starts.pop()
        if len(starts) != 1 or tokens[0].text == "match" and not cls.top_level_indices(tokens[:starts[0]], lambda tok: tok.text == "in"):
            return None
        ends = [
            i for i in cls.top_level_indices(tokens, lambda tok: tok.kind == COLON or tok.kind == OP and tok.text == "=")
            if i > starts[0] + 1
        ]
        return (starts[0] + 1, ends[0]) if ends and (tokens[ends[0]].text == "=" or ends[0] == len(tokens) - 1) else None

    @classmethod
    def value_range(cls, tokens):
        """Get the (start, end) indices of the value of a statement (an assignment's value, what's returned, yielded, or
        asserted, the condition of an if, elif, while, or for, or an expression on its own, which is what an assignment
        function returns if it's at the end of one) that can get parentheses around it, or None."""
        first = tokens[0]
        if first.text == "match" and cls.starts_match(tokens, 0) and len(tokens) > 1 and (tokens[1].kind != OPEN or tokens[1].ws):
            if cls.for_index(tokens) is None and tokens[1].text in ("async", "with"):
                return None
            if tokens[-1].kind == COLON:
                ins = cls.top_level_indices(tokens, lambda tok: tok.text == "in")
                guard = cls.guard_range(tokens)
                return (ins[0] if ins else 0) + 1, len(tokens) - 1 if guard is None else guard[0] - 1
        top_colons = cls.top_level_indices(tokens, lambda tok: tok.kind == COLON)
        ends_block = tokens[-1].kind == COLON and top_colons == [len(tokens) - 1]
        if first.kind == KEYWORD:
            if first.text in ("return", "yield"):
                if first.text == "yield" and len(tokens) > 1 and tokens[1].text == "from":
                    return 2, len(tokens)
                return 1, len(tokens)
            if first.text == "assert":
                # (assert x, message has a comma that adding parentheses would make into a tuple)
                if cls.top_level_indices(tokens, lambda tok: tok.kind == COMMA):
                    return None
                return 1, len(tokens)
            if first.text in ("if", "elif", "while") and ends_block:
                return 1, len(tokens) - 1
            if first.text == "if" and cls.top_level_indices(tokens, lambda tok: tok.text == "then"):
                return 0, len(tokens)
            if cls.for_index(tokens) is not None and ends_block:
                ins = cls.top_level_indices(tokens, lambda tok: tok.text == "in")
                if ins:
                    return ins[0] + 1, len(tokens) - 1
            if first.text not in expression_keywords:
                return None
        if first.kind == OP and first.text == "@":
            return None
        assigns = cls.top_level_indices(
            tokens,
            lambda tok: (
                tok.kind == OP and (tok.text == "=" and tok.role == "binary" or tok.text in augmented_assign_ops)
                or tok.kind == CUSTOM_AUGASSIGN
            ),
        )
        if not assigns:
            # (an annotation, as in x: int, isn't an expression, and parentheses make a comma one of a tuple's)
            if top_colons or cls.top_level_indices(tokens, lambda tok: tok.kind == COMMA):
                return None
            return 0, len(tokens)
        return assigns[-1] + 1, len(tokens)

    def value_lines(self, tokens, start, end, indent):
        """Get the lines to split a statement into at the value between tokens[start] and tokens[end], or None."""
        value = tokens[start:end]
        # (a match expression's cases are on the lines after it)
        if not value or value[-1].kind == COLON:
            return None
        # (parentheses around a line like '+ x' would hide that it was probably meant to continue the one before it)
        if start == 0 and len(value) > 1 and value[0].text in ("+", "-") and value[1].ws:
            return None
        # (values that are already in brackets get split there)
        pairs = self.bracket_pairs(value)
        if pairs and pairs[0] == (0, len(value) - 1):
            return None
        delimiters = self.delimiters(value)
        if not delimiters:
            new_lines = self.right_hand_lines(tokens, indent, require_fit=True, min_start=start)
            # (if what comes before the value is what's too long, then that gets split instead)
            if (
                new_lines is None
                and self.fits(indent + indent_unit, value)
                and self.fits(indent, tokens[:start], " (")
            ):
                new_lines = self.parenthesized_lines(tokens, start, end, indent)
            return new_lines
        max_priority = max(priority for i, priority in delimiters)
        count = sum(1 for i, priority in delimiters if priority == max_priority)
        # (with only one operator, as in x = a + f(b), the brackets at the end get split instead, if what comes before
        #  them fits on a line, as in Black)
        if count == 1 and max_priority != comma_priority:
            if pairs and pairs[-1][1] == len(value) - 1:
                bracket_start, bracket_end = start + pairs[-1][0], start + pairs[-1][1]
                if self.fits(indent, tokens[:bracket_start + 1]) and self.fits(indent, tokens[bracket_end:]):
                    return self.bracket_lines(tokens, bracket_start, bracket_end, indent)
            # (as are any brackets that fit, for a single method call after a call, as in x = f(a).g(b))
            if max_priority == dot_priority:
                new_lines = self.right_hand_lines(tokens, indent, require_fit=True, min_start=start)
                if new_lines is not None:
                    return new_lines
        return self.parenthesized_lines(tokens, start, end, indent)

    def parenthesized_lines(self, tokens, start, end, indent):
        """Get the lines to split a statement into by adding parentheses around tokens[start:end]."""
        value = tokens[start:end]
        has_comma = bool(self.top_level_indices(value, lambda tok: tok.kind == COMMA))
        body = self.body_lines(value, indent + indent_unit, trailing_comma=has_comma)
        head = render_tokens(tokens[:start])
        # (what's after it is only a ':', or, after a pattern or a case's guard, its guard or value)
        tail = render_tokens(tokens[end:])
        return [indent + (head + " (" if head else "(")] + body + [indent + ")" + (" " if tail and not tail.startswith(":") else "") + tail]

    def right_hand_lines(self, tokens, indent, require_fit=False, min_start=0):
        """Get the lines to split tokens into at the last pair of brackets in them (starting at or after min_start) for
        which what comes before and after them fits on a line (or, unless require_fit, the last pair of brackets), or None."""
        # (not splitting the parameters of lambdas, like (x, y) => x + y, or of callable types, like (int, str) -> bool)
        pairs = [
            (start, end) for start, end in self.bracket_pairs(tokens)
            if start >= min_start and (end + 1 >= len(tokens) or tokens[end + 1].text not in no_trailing_comma_after)
        ]
        for start, end in reversed(pairs):
            if self.fits(indent, tokens[:start + 1]) and self.fits(indent, tokens[end:]):
                return self.bracket_lines(tokens, start, end, indent)
        if require_fit or not pairs:
            return None
        start, end = pairs[-1]
        return self.bracket_lines(tokens, start, end, indent)

    def is_display(self, tokens, start, end):
        """Whether the brackets at tokens[start] and tokens[end] have the items of a list, dict, set, or tuple (or of a pattern for
        one) in them, rather than the arguments of a call or a subscript."""
        prev = tokens[start - 1] if start else None
        if prev is not None and tokens[start].text != "{" and (
            is_atom_end(prev) and not (start == 1 and prev.text in ("match", "case") and tokens[start].ws)
            # (the patterns after matches are split like the arguments of a call)
            or prev.text in ("$", "?") or prev.role in ("partial", "soft keyword")
        ):
            return False
        body = tokens[start + 1:end]
        priorities = [priority for _, priority in self.delimiters(body)]
        return bool(priorities) and max(priorities) == comma_priority and not self.top_level_indices(body, lambda tok: tok.kind == SEMI)

    def bracket_lines(self, tokens, start, end, indent, explode=False):
        """Get the lines to split tokens into to put what's between the brackets at tokens[start] and tokens[end]
        on their own lines (with each item on its own line, if explode, if they're the items of a list, dict, set, or tuple, as
        in Black, or if they don't fit on one), with a comma after the last item if each is on its own line."""
        head, body, tail = tokens[:start + 1], tokens[start + 1:end], tokens[end:]
        explode = explode or tokens[start].in_pattern and any(priority == comma_priority for _, priority in self.delimiters(body))
        body_lines = self.comma_item_lines if explode or self.is_display(tokens, start, end) else self.body_lines
        return (
            self.item_lines(head, indent)
            + body_lines(body, indent + indent_unit, trailing_comma=self.can_have_trailing_comma(tokens, start, end))
            + self.item_lines(tail, indent)
        )

    def comma_item_lines(self, tokens, indent, trailing_comma):
        """Get the lines to put each of the comma-separated items in tokens on its own line, with a comma after the last
        one if trailing_comma. If they're parameters with a guard, as in case(x, xs if cond), it goes on its own line after that comma."""
        guard_start = self.param_guard_start(tokens)
        if guard_start is not None:
            # (the comma before a guard would be part of a statement lambda that's the default of the last parameter)
            can_have_comma = not self.top_level_indices(tokens[:guard_start], lambda tok: tok.text == "def")
            params_lines = self.comma_item_lines(tokens[:guard_start], indent, trailing_comma=can_have_comma) if guard_start else []
            return params_lines + self.body_lines(tokens[guard_start:], indent)
        if trailing_comma and tokens[-1].kind != COMMA:
            comma = Token(COMMA, ",")
            comma.sep = ""
            tokens = tokens + [comma]
        starts = [0] + [i + 1 for i, priority in self.delimiters(tokens) if priority == comma_priority]
        new_lines = []
        for a, b in zip(starts, starts[1:] + [len(tokens)]):
            if b > a:
                new_lines.extend(self.item_lines(tokens[a:b], indent))
        return new_lines

    def continuation_lines(self, tokens, indent, whole_body, trailing_comma=False):
        """Get the lines to split a line that continues a statement inside brackets into: its items, if it has several
        (or, if it's all that's in the brackets, split at its loosest delimiters, as in body_lines), each split at its
        brackets if it doesn't fit on a line."""
        if whole_body or self.top_level_indices(tokens, lambda tok: tok.kind == SEMI):
            return self.body_lines(tokens, indent, trailing_comma=trailing_comma)
        return self.comma_item_lines(tokens, indent, trailing_comma=False)

    def item_lines(self, tokens, indent):
        """Get the lines to put tokens on, split at their brackets if they don't fit on one."""
        text = render_tokens(tokens)
        if not self.fits(indent, tokens):
            new_lines = self.clause_lines(tokens, indent)
            if new_lines is None:
                new_lines = self.pipeline_item_lines(tokens, indent)
            if new_lines is None:
                new_lines = self.right_hand_lines(tokens, indent)
            if new_lines is not None:
                return new_lines
        return [indent + text]

    def pipeline_item_lines(self, tokens, indent):
        """Get the lines to split an item in brackets (with its comma, if it has one) into if its value, or what it's a lambda that
        returns, is a pipeline that PipelineSplitter would split as the value of an assignment, as in

            "names": (
                people
                |> map$(.name)
                |> sorted
            ),

        or None."""
        end = len(tokens) - (tokens[-1].kind == COMMA)
        start = 0
        for i in self.top_level_indices(tokens[:end], lambda tok: tok.kind == COLON or tok.text == "=" or tok.text in lambda_arrows):
            start = i + 1
        if start < end and tokens[start].text in ("*", "**"):
            start += 1
        # (a statement lambda can have any statements in it)
        if self.top_level_indices(tokens[:start], lambda tok: tok.text in ("def", "lambda")) or not tokens[start:end] or not self.is_balanced(tokens):
            return None
        if PipelineSplitter.pipeline_steps(tokens[start:end]) is None:
            return None
        head = render_tokens(tokens[:start])
        opening = head + ("" if not head or head.endswith(("=", "*")) else " ") + "("
        if not self.fits(indent, tokens[:start], " ("):
            return None
        return [indent + opening] + self.body_lines(tokens[start:end], indent + indent_unit) + [indent + ")" + render_tokens(tokens[end:])]

    def clause_value_start(self, tokens):
        """If tokens are a clause of a comprehension (or the if of a conditional expression) that's split by adding parentheses
        around its value, as in

            for order in (
                orders
                |> filter$(.paid)
                |> sorted$(key=.date)
            )

        so that its operators don't look like clauses (which Black also does for what's looped over, in its preview style), get
        where its value starts, or None. (The and and or of an if stay at the same level as it, as in Black.)"""
        if tokens[0].kind != KEYWORD or tokens[0].text not in ("for", "async", "if") or not self.is_balanced(tokens):
            return None
        keywords = self.top_level_indices(tokens, lambda tok: tok.kind == KEYWORD and tok.text in ("for", "in", "if", "then", "else"))
        texts = [tokens[i].text for i in keywords]
        if texts == ["if"] and all(priority != logic_priority for i, priority in self.delimiters(tokens)):
            start = 1
        elif texts == ["for", "in"]:
            start = keywords[1] + 1
        else:
            return None
        return start if start < len(tokens) and not self.top_level_indices(tokens, lambda tok: tok.kind in (COLON, SEMI)) else None

    def clause_lines(self, tokens, indent):
        """Get the lines to split a clause of a comprehension into at its value, if it's split that way, or None."""
        start = self.clause_value_start(tokens)
        return None if start is None else self.value_lines(tokens, start, len(tokens), indent)

    def body_lines(self, tokens, indent, trailing_comma=False):
        """Get the lines to put the contents of a pair of brackets on: one line if they fit (and they don't end in a
        comma), or else split at their loosest delimiters (with a trailing comma, if splitting at commas and
        trailing_comma)."""
        text = render_tokens(tokens)
        if tokens[-1].kind != COMMA and self.fits(indent, tokens):
            return [indent + text]
        # (the items of a tuple type or the rows of an array, which each go on their own line, split at their commas if
        #  they don't fit on it)
        semis = self.top_level_indices(tokens, lambda tok: tok.kind == SEMI)
        if semis:
            starts = [0] + [i + 1 for i in semis]
            new_lines = []
            for a, b in zip(starts, starts[1:] + [len(tokens)]):
                if b > a:
                    row = render_tokens(tokens[a:b])
                    new_lines.extend([indent + row] if self.fits(indent, tokens[a:b]) else self.comma_item_lines(tokens[a:b], indent, trailing_comma=False))
            return new_lines
        if self.param_guard_start(tokens):
            return self.comma_item_lines(tokens, indent, trailing_comma)
        delimiters = self.delimiters(tokens)
        if not delimiters or self.clause_value_start(tokens) is not None:
            return self.item_lines(tokens, indent)
        max_priority = max(priority for i, priority in delimiters)
        if max_priority == comma_priority:
            return self.comma_item_lines(tokens, indent, trailing_comma)
        splits = [i for i, priority in delimiters if priority == max_priority]
        # (splitting off a single method call looks wrong, as in Black)
        if max_priority == dot_priority and len(splits) == 1:
            return self.item_lines(tokens, indent)
        starts = [0] + splits
        new_lines = []
        for a, b in zip(starts, starts[1:] + [len(tokens)]):
            new_lines.extend(self.body_lines(tokens[a:b], indent))
        return new_lines

    def render(self, which=None):
        """Render the code with the lines of the candidates at the given indices (all if None) wrapped."""
        replacements = {}
        for k, (i, new_lines) in enumerate(self.candidates):
            if which is None or k in which:
                replacements[self.lines[i].lineno - 1] = new_lines
        out = []
        for lineno, text in enumerate(self.text_lines):
            out.extend(replacements.get(lineno, [text]))
        return "\n".join(out)


# -----------------------------------------------------------------------------------------------------------------------
# DEPRECATED AND DISCOURAGED SYNTAX:
# -----------------------------------------------------------------------------------------------------------------------


class ParenthesisHoister(object):
    """Puts the parentheses around the only thing in the body of an assignment function (or of a case like case x = ...),
    if they're on lines of their own, on the line that the function starts on instead, as in

        def f(xs) = (
            xs
            |> map$(g)
            |> list
        )

    rather than starting the parentheses on the line after it. If they have a where block, that moves with them."""

    def __init__(self, code, line_length=default_line_length):
        self.text_lines = code.split("\n")
        self.code = code
        formatter = Formatter(code)
        formatter.find_statements()
        lines = [line for line in formatter.lines if line.tokens]
        # (line number of the first line, line number of the opening parenthesis, line number of the end of the body, how much
        #  to dedent the body by), counting from 0
        self.candidates = []
        for i, (header, opening) in enumerate(zip(lines, lines[1:])):
            if not (
                header.starts_statement and opening.starts_statement
                and header.tokens[-1].text == "=" and header.tokens[-1].kind == OP
                and [tok.text for tok in opening.tokens] == ["("]
                and opening.lineno == header.lineno + 1
                and opening.indent.startswith(header.indent) and opening.indent != header.indent
                and indent_width(header.indent) + len(render_tokens(header.tokens) + " (") < line_length
            ):
                continue
            end = i + 2
            while end < len(lines) and not lines[end].starts_statement:
                end += 1
            closing = lines[end - 1]
            closing_text = "".join(tok.text for tok in closing.tokens if tok.kind != COMMENT)
            if closing_text == ")where:":
                while end < len(lines) and not (lines[end].starts_statement and indent_width(lines[end].indent) <= indent_width(opening.indent)):
                    end += 1
            body = lines[i + 1:end]
            if (
                closing_text in (")", ")where:")
                and closing.indent == opening.indent
                and (end == len(lines) or indent_width(lines[end].indent) <= indent_width(header.indent))
                and not any(line.verbatim or not line.indent.startswith(opening.indent) for line in body)
                and not any("\n" in tok.text or tok.kind in (BACKSLASH, PASSTHROUGH, LINE_PASSTHROUGH) for line in body for tok in line.tokens)
            ):
                self.candidates.append((header.lineno - 1, opening.lineno - 1, body[-1].lineno - 1, len(opening.indent) - len(header.indent)))

    def render(self, which=None):
        """Render the code with the parentheses of the candidates at the given indices (all if None) moved."""
        text_lines = self.text_lines[:]
        for k, (header, opening, end, extra) in enumerate(self.candidates):
            if which is None or k in which:
                text_lines[header] += " ("
                text_lines[opening] = None
                # (an inner candidate might have already moved some of these lines)
                for j in range(opening + 1, end + 1):
                    if text_lines[j]:
                        text_lines[j] = text_lines[j][extra:]
        return "\n".join(text for text in text_lines if text is not None)


def logical_lines(tokens):
    """Get (indentation, index of first token, index of last token that isn't a comment) for each logical line of tokens
    that has something other than comments on it."""
    lines = []
    depth = 0
    start = None
    last = None
    for i, tok in enumerate(tokens):
        if tok.kind == NEWLINE:
            if depth == 0 and (last is None or tokens[last].kind != BACKSLASH):
                if start is not None:
                    lines.append((tokens[start].ws, start, last))
                start = last = None
            continue
        if tok.kind == COMMENT:
            continue
        if start is None:
            start = i
        last = i
        if tok.kind == OPEN:
            depth += 1
        elif tok.kind == CLOSE:
            depth = max(depth - 1, 0)
    if start is not None:
        lines.append((tokens[start].ws, start, last))
    return lines


def deprecated_syntax_fixes(tokens):
    """Find the deprecated syntax in tokens that has a direct replacement. Each fix is a list of
    (token index, new whitespace before the token or None to keep it, new text)."""
    fixes = []
    meaningful = [i for i, tok in enumerate(tokens) if tok.kind not in (NEWLINE, COMMENT)]
    depth = 0
    for n, i in enumerate(meaningful):
        tok = tokens[i]
        depth += (tok.kind == OPEN) - (tok.kind == CLOSE)
        prev = tokens[meaningful[n - 1]] if n > 0 else None
        nxt = tokens[meaningful[n + 1]] if n + 1 < len(meaningful) else None
        nxt2 = tokens[meaningful[n + 2]] if n + 2 < len(meaningful) else None

        # f{} as an empty frozenset -> fs{}
        if (
            tok.kind == NAME and tok.text == "f"
            and nxt is not None and nxt.kind == OPEN and nxt.text == "{" and not nxt.ws
            and nxt2 is not None and nxt2.kind == CLOSE and nxt2.text == "}"
            and (prev is None or prev.kind != DOT)
        ):
            fixes.append([(i, None, "fs")])

        # ...=name -> name= (in calls and class patterns)
        elif (
            tok.kind == OP and tok.text == "..."
            and prev is not None and (prev.kind == COMMA or prev.kind == OPEN and prev.text == "(")
            and nxt is not None and nxt.kind == OP and nxt.text == "="
            and nxt2 is not None and nxt2.kind == NAME
        ):
            fixes.append([(i, None, nxt2.text), (meaningful[n + 1], "", "="), (meaningful[n + 2], "", "")])

        # =x as an equality pattern -> ==x
        elif (
            tok.kind == OP and tok.text == "="
            #  (which can come after the = of a field's name, as in Point(x= =y))
            and prev is not None and (can_come_before_pattern(prev) or depth > 0 and prev.kind == OP and prev.text == "=")
            # (not the = of an assignment to a name like match, of 'x, = y', or of a keyword argument like match=y)
            and not (depth == 0 and (prev.kind == COMMA or prev.text in pattern_soft_keywords) and ends_with_value(tokens, i))
            and not (depth > 0 and prev.text in pattern_soft_keywords and tokens[meaningful[n - 2]].kind in (OPEN, COMMA))
        ):
            fixes.append([(i, None, "==")])

    # type parameters: T <= bound -> T <: bound, and T: bound -> T <: bound (':' is for constraints, which are tuples)
    meaningful_tokens = [tokens[i] for i in meaningful]
    for m, tok in enumerate(meaningful_tokens):
        if tok.text != "[" or not comes_after_defined_name(meaningful_tokens, m):
            continue
        depth = 0
        while m < len(meaningful):
            j = meaningful[m]
            inner = tokens[j]
            if inner.kind == OPEN:
                depth += 1
            elif inner.kind == CLOSE:
                depth -= 1
                if depth == 0:
                    break
            elif depth == 1 and m + 1 < len(meaningful):
                after = tokens[meaningful[m + 1]]
                if inner.kind == OP and inner.text == "<=":
                    fixes.append([(j, None, "<:")])
                elif (
                    inner.kind == COLON
                    and tokens[meaningful[m - 1]].kind == NAME
                    and not (after.kind == OPEN and after.text == "(")
                ):
                    fixes.append([(j, " ", "<:")])
            m += 1

    # case x: match pattern: ... (and cases x: ...) -> match x: case pattern: ...
    lines = logical_lines(tokens)
    for k, (indent, first, last) in enumerate(lines):
        tok = tokens[first]
        if not (tok.kind == NAME and tok.text in ("case", "cases") and tokens[last].kind == COLON and last > first + 1):
            continue
        # (a case that's a clause of a match statement isn't deprecated)
        parent = None
        for parent_indent, parent_first, parent_last in reversed(lines[:k]):
            if len(parent_indent) < len(indent):
                parent = (parent_first, parent_last)
                break
        if parent is not None and tokens[parent[0]].text == "match" and tokens[parent[1]].kind == COLON:
            continue
        clauses = []
        child_indent = None
        for child_indent_k, child_first, child_last in lines[k + 1:]:
            if len(child_indent_k) <= len(indent):
                break
            if child_indent is None:
                child_indent = child_indent_k
            if child_indent_k == child_indent:
                clauses.append(child_first)
        if clauses and all(tokens[c].kind == NAME and tokens[c].text == "match" for c in clauses):
            fixes.append([(first, None, "match")] + [(c, None, "case") for c in clauses])

    fixes += match_expr_fixes(tokens, lines)
    return fixes


def can_come_before_pattern(tok):
    """Whether an = after tok can be the start of an equality pattern."""
    return (
        tok.kind in (OPEN, COMMA, COLON)
        or tok.kind == NAME and tok.text in pattern_soft_keywords
        or tok.kind == KEYWORD and tok.text in ("and", "or")
        or tok.kind == OP and tok.text == "|"
    )


def ends_with_value(tokens, i):
    """Whether the = at tokens[i], outside of any brackets, is certainly that of an assignment, as in 'x, = y' or
    'match = y', since a pattern in a statement always has an =, in, or : after it."""
    depth = 0
    for k in range(i + 1, len(tokens)):
        tok = tokens[k]
        if tok.kind == OPEN:
            depth += 1
        elif tok.kind == CLOSE:
            depth -= 1
        elif depth == 0:
            if tok.kind == NEWLINE and tokens[k - 1].kind != BACKSLASH:
                break
            if tok.kind == COLON or tok.text in ("=", "in"):
                return False
    return True


def top_level_index(tokens, start, end, kind, text=None):
    """Get the index of the first token in tokens[start:end + 1] of the given kind (and text) outside of any brackets
    opened in that range, or None."""
    depth = 0
    for i in range(start, end + 1):
        tok = tokens[i]
        if tok.kind == OPEN:
            depth += 1
        elif tok.kind == CLOSE:
            depth -= 1
        elif depth == 0 and tok.kind == kind and (text is None or tok.text == text):
            return i
    return None


def block_children(lines, k):
    """Get the logical lines (see logical_lines) at the indentation of the first one in the block of lines[k]."""
    indent = lines[k][0]
    children = []
    child_indent = None
    for child in lines[k + 1:]:
        if len(child[0]) <= len(indent):
            break
        if child_indent is None:
            child_indent = child[0]
        if child[0] == child_indent:
            children.append(child)
    return children


def parent_line(lines, k):
    """Get the index in lines (see logical_lines) of the line whose block lines[k] is in, or None."""
    for parent_k in range(k - 1, -1, -1):
        if len(lines[parent_k][0]) < len(lines[k][0]):
            return parent_k
    return None


def is_match_expr_clause(tokens, lines, k):
    """Whether the logical line lines[k] of tokens (see logical_lines) is a case or else of a match expression."""
    parent_k = parent_line(lines, k)
    return (
        tokens[lines[k][1]].text in ("case", "else")
        and parent_k is not None
        and is_match_expr_header(tokens, lines, parent_k)
    )


def is_match_expr_header(tokens, lines, k):
    """Whether the logical line lines[k] of tokens (see logical_lines) is the first line of a match expression: a
    'match <value>:' after the '=' of an assignment (including of an assignment function, as in 'def f(x) = match x:'),
    after a 'return', or as the result of a case of another match expression, or a 'match <value>:' block that's the last
    thing (other than a 'where:' for it) in the block of an assignment function, of a 'case def' case with an '=', or of
    a case of another match expression, with 'case's in its block."""
    indent, first, last = lines[k]
    if tokens[last].kind != COLON:
        return False
    # (the 'match' after an '=' or a 'return', which, as in 'match def f(x) = match x:', isn't always the first one)
    depth = 0
    assigned = False
    for i in range(first + 1, last):
        tok = tokens[i]
        if tok.kind == OPEN:
            depth += 1
        elif tok.kind == CLOSE:
            depth -= 1
        elif depth == 0 and tok.kind == NAME and tok.text == "match":
            before = tokens[i - 1]
            if (
                before.kind == OP and before.text == "="
                or before.kind == KEYWORD and before.text == "return" and i - 1 == first
                or before.kind == COLON and is_match_expr_clause(tokens, lines, k)
            ):
                assigned = True
                break
    if not assigned:
        if not (tokens[first].kind == NAME and tokens[first].text == "match"):
            return False
        # (not 'match def f(...):' and the like, whose blocks are normal blocks)
        if first < last and tokens[first + 1].kind in (KEYWORD, NAME) and tokens[first + 1].text in (
            "def", "addpattern", "yield", "copyclosure", "recursive", "data", "class", "async", "with",
        ):
            return False
        # (the last thing in the block it's in, which has to be that of an assignment function or of a case with a result)
        parent_k = parent_line(lines, k)
        if parent_k is None:
            return False
        _, parent_first, parent_last = lines[parent_k]
        if tokens[parent_last].kind == OP and tokens[parent_last].text == "=":
            if top_level_index(tokens, parent_first, parent_last, KEYWORD, "def") is None and tokens[parent_first].text != "case":
                return False
        # (which can also have a where block, whose match statements are normal ones)
        elif tokens[parent_last - 1].text == "where" or not is_match_expr_clause(tokens, lines, parent_k):
            return False
        siblings = []
        for after_indent, after_first, after_last in lines[k + 1:]:
            if len(after_indent) < len(indent):
                break
            if after_indent == indent:
                siblings.append([tok.text for tok in tokens[after_first:after_last + 1]])
        if siblings not in ([], [["where", ":"]]):
            return False
    children = block_children(lines, k)
    return bool(children) and tokens[children[0][1]].kind == NAME and tokens[children[0][1]].text == "case"


def match_expr_fixes(tokens, lines):
    """Find the deprecated cases and else of match expressions in tokens, 'case <pattern>: <result>' and 'else: <result>'
    (with a result on the same line or a block that ends with one), and rewrite each as 'case <pattern> = <result>' or
    'case _ = <result>'. The cases of match statements, which are valid Python, are left as they are."""
    fixes = []
    for k in range(len(lines)):
        if not is_match_expr_header(tokens, lines, k):
            continue
        for _, child_first, child_last in block_children(lines, k):
            tok = tokens[child_first]
            if tok.kind == NAME and tok.text == "case":
                colon = top_level_index(tokens, child_first + 1, child_last, COLON)
                # (not the : of a match expression that's the result, as in 'case <pattern> = match <value>:')
                if colon is not None and all(
                    can_come_before_pattern(tokens[child_first + i - 1])
                    for i in LineWrapper.top_level_indices(tokens[child_first:colon], lambda tok: tok.text == "=")
                ):
                    fixes.append([(colon, " ", "=")])
            elif tok.kind == KEYWORD and tok.text == "else" and child_first < child_last and tokens[child_first + 1].kind == COLON:
                fixes.append([(child_first, None, "case _"), (child_first + 1, " ", "=")])
    return fixes


def is_match_clause(tokens, lines, k):
    """Whether the logical line lines[k] of tokens (see logical_lines) is in the block of a match statement."""
    indent = lines[k][0]
    for parent_indent, parent_first, parent_last in reversed(lines[:k]):
        if len(parent_indent) < len(indent):
            return tokens[parent_first].text == "match" and tokens[parent_last].kind == COLON
    return False


def line_end(tokens, i):
    """Get the index of the newline that ends the physical line that tokens[i] is on (or of the last token)."""
    while i < len(tokens) - 1 and tokens[i].kind != NEWLINE:
        i += 1
    return i


def case_data_fixes(tokens):
    """Find the case data blocks in tokens, which are deprecated, and rewrite each as a union: 'case data X:' as
    'union X:', each 'case' variant as a 'data' variant, and its other statements (other than a docstring) in a with:
    block at the end of it. Each fix replaces the whole block, as the text of its first token, so a case data in another
    one is left for after the other one is rewritten (see fix_deprecated_syntax)."""
    fixes = []
    lines = logical_lines(tokens)
    covered_until = -1
    for k, (indent, first, last) in enumerate(lines):
        if not (
            first > covered_until
            and last >= first + 3
            and tokens[first].kind == NAME and tokens[first].text == "case"
            and tokens[first + 1].kind == NAME and tokens[first + 1].text == "data"
            and tokens[first + 2].kind == NAME
            and tokens[last].kind == COLON
            and not is_match_clause(tokens, lines, k)
        ):
            continue
        # the statements in the block (with each one's decorators, and the lines in its own block)
        children = []
        for child in lines[k + 1:]:
            if len(child[0]) <= len(indent):
                break
            children.append(child)
        if not children:
            continue
        child_indent = children[0][0]
        if not child_indent.startswith(indent) or any(not child[0].startswith(child_indent) for child in children):
            continue
        # (each item is [its kind, the index of its first token after its decorators, the index of the newline that ends it])
        items = []
        decorated = False
        for child_ws, child_first, child_last in children:
            if child_ws != child_indent:
                items[-1][2] = line_end(tokens, child_last)
                continue
            child_end = line_end(tokens, child_last)
            if decorated:
                items[-1][1:] = [child_first, child_end]
            else:
                items.append([None, child_first, child_end])
            was_decorated = decorated
            decorated = tokens[child_first].kind == OP and tokens[child_first].text == "@"
            if not decorated:
                if (
                    tokens[child_first].kind == NAME and tokens[child_first].text == "case"
                    and child_first + 2 <= child_last
                    and tokens[child_first + 1].kind == NAME
                    and tokens[child_first + 2].kind == OPEN and tokens[child_first + 2].text == "("
                ):
                    items[-1][0] = "variant"
                elif len(items) == 1 and not was_decorated and all(tokens[i].kind == STRING for i in range(child_first, child_last + 1)):
                    items[-1][0] = "docstring"
                else:
                    items[-1][0] = "stmt"
        if decorated or not any(kind == "variant" for kind, _, _ in items):
            continue
        # (the comments and blank lines before each item go with it)
        header_end = line_end(tokens, last)
        starts = [header_end + 1] + [end + 1 for _, _, end in items[:-1]]
        block_end = items[-1][2]
        unit = child_indent[len(indent):]

        def render(start, end, variant_at=None, extra_indent=""):
            out = []
            for i in range(start, end + 1):
                tok = tokens[i]
                text = "data" if i == variant_at else tok.text
                ws = tok.ws
                if extra_indent and tok.kind != NEWLINE and i > 0 and tokens[i - 1].kind == NEWLINE:
                    ws = extra_indent + ws
                out.append(ws + text)
            return "".join(out)
        header = "union" + render(first + 2, header_end)
        body = []
        shared = []
        for (kind, item_first, item_end), item_start in zip(items, starts):
            if kind == "stmt":
                shared.append((item_start, item_end))
            else:
                body.append(render(item_start, item_end, variant_at=item_first if kind == "variant" else None))
        if shared:
            # (with the blank lines before the first shared statement before the with: block, rather than in it)
            first_start, first_end = shared[0]
            while first_start < first_end and tokens[first_start].kind == NEWLINE:
                body.append(tokens[first_start].text)
                first_start += 1
            shared[0] = (first_start, first_end)
            body.append(child_indent + "with:\n")
            body += [render(start, end, extra_indent=unit) for start, end in shared]
        new_text = header + "".join(body)
        if tokens[block_end].kind != NEWLINE:
            new_text = new_text.rstrip("\n")
        fixes.append([(first, None, new_text)] + [(i, "", "") for i in range(first + 1, block_end + 1)])
        covered_until = block_end
    return fixes


def future_import_fixes(tokens):
    """Find the from __future__ imports in tokens, which Coconut does automatically, and remove each one that's on lines of its
    own, along with the blank lines after it if there are any before it (other than ones with a comment that could be about
    them), leaving only annotations in ones that import it, which does something, since it keeps annotations as strings."""
    fixes = []
    # (the index of the last token of the last import that's removed, whether there's a blank line before it)
    removed = (None, None)
    for _, first, last in logical_lines(tokens):
        if not (tokens[first].text == "from" and first < last and tokens[first + 1].text == "__future__"):
            continue
        end = line_end(tokens, last)
        if any(tok.kind == COMMENT for tok in tokens[first:end]) or any(tok.kind == SEMI for tok in tokens[first:last]):
            continue
        # the line before it
        before = first - 1
        while before > 0 and tokens[before - 1].kind != NEWLINE:
            before -= 1
        before_tokens = tokens[max(before, 0):max(first - 1, 0)]
        if before_tokens and before_tokens[0].kind == COMMENT and not file_comment_regex.match(before_tokens[0].text):
            continue
        names = [i for i in range(first + 3, last + 1) if tokens[i].kind == NAME]
        if any(tokens[i].text == "annotations" for i in names):
            if any(tokens[i].text != "annotations" for i in names) and all(tokens[i].text != "as" for i in range(first, last)):
                fixes.append([(first + 3, None, "annotations")] + [(i, "", "") for i in range(first + 4, last + 1)])
            continue
        blank_before = removed[1] if removed[0] == first - 1 else not before_tokens
        if blank_before:
            while end + 1 < len(tokens) and tokens[end + 1].kind == NEWLINE:
                end += 1
        fixes.append([(i, "", "") for i in range(first, end + 1)])
        removed = (end, blank_before)
    return fixes


def statement_value_range(tokens):
    """Get the (start, end) indices of what can get parentheses around it in a statement with the given tokens (without any
    comments, newlines, or backslashes) to continue it onto other lines, or None."""
    top_commas, top_froms, top_assigns = (
        LineWrapper.top_level_indices(tokens, test) for test in (
            lambda tok: tok.kind == COMMA,
            lambda tok: tok.text == "from",
            lambda tok: tok.kind == OP and tok.text == "=" and tok.role == "binary",
        )
    )
    first = tokens[0]
    # context managers
    if first.text in ("with", "async", "match") and tokens[-1].kind == COLON:
        start = next((i for i, tok in enumerate(tokens) if tok.text not in ("async", "match")), 0) + 1
        if tokens[start - 1].text == "with" and LineWrapper.top_level_indices(tokens, lambda tok: tok.kind == COLON) == [len(tokens) - 1]:
            return start, len(tokens) - 1
    if first.kind == KEYWORD:
        # what's imported
        if first.text == "from":
            imports = LineWrapper.top_level_indices(tokens, lambda tok: tok.text == "import")
            if imports and imports[0] + 1 < len(tokens) and tokens[imports[0] + 1].text not in ("(", "*"):
                return imports[0] + 1, len(tokens)
            return None
        if first.text == "raise" and not top_froms and not top_commas:
            return 1, len(tokens)
        # the message of an assert
        if first.text == "assert" and len(top_commas) == 1:
            return top_commas[0] + 1, len(tokens)
    # the value of an assignment function
    if LineWrapper.def_start(tokens) is not None:
        if top_assigns and top_assigns[0] + 1 < len(tokens):
            return top_assigns[0] + 1, len(tokens)
        return None
    return LineWrapper.value_range(tokens)


def continuation_fixes(formatter, line_length):
    """Find the backslash continuations in the tokens of formatter (a Formatter). A backslash inside of brackets, where it does
    nothing, is removed, as is one right before the value of a statement, along with the line break, if the value fits on
    the line; any others are replaced with parentheses around the value that they're in, keeping the line breaks."""
    tokens = formatter.tokens
    if not any(tok.kind == BACKSLASH for tok in tokens):
        return []
    # (which finding values needs)
    formatter.find_statements()
    formatter.assign_roles()
    fixes = []
    for _, first, last in logical_lines(tokens):
        statement = [i for i in range(first, last + 1) if tokens[i].kind not in (NEWLINE, COMMENT, BACKSLASH)]
        backslashes = [i for i in range(first, last + 1) if tokens[i].kind == BACKSLASH]
        # (a comment on one of the statement's lines could stop applying to what it's for)
        if not backslashes or any(
            tok.kind in (PASSTHROUGH, LINE_PASSTHROUGH) or tok.kind == COMMENT and line_comment_regex.search(tok.text)
            for tok in tokens[first:line_end(tokens, last) + 1]
        ):
            continue
        # (without the backslash, two items on separate lines could be missing a comma, which Coconut warns about; two strings
        #  could too, but Coconut warns about those with the backslash as well)
        nexts = [next((j for j in statement if j > i), last) for i in backslashes]
        if any(
            tokens[i - 1].kind in (NEWLINE, BACKSLASH)
            or is_atom_end(tokens[i - 1]) and is_operand_start(tokens[j]) and tokens[j].kind != DOT and tokens[j].role != "binary"
            and not (tokens[i - 1].kind == tokens[j].kind == STRING)
            for i, j in zip(backslashes, nexts)
        ):
            continue
        depth = 0
        outside = []
        for i in range(first, last + 1):
            if tokens[i].kind == OPEN:
                depth += 1
            elif tokens[i].kind == CLOSE:
                depth -= 1
            elif tokens[i].kind == BACKSLASH:
                if depth:
                    fixes.append([(i, "", "")])
                else:
                    outside.append(i)
        if not outside:
            continue
        statement_tokens = [tokens[i] for i in statement]
        # (a semicolon at the end goes after the parentheses)
        while statement_tokens[-1].kind == SEMI:
            statement_tokens.pop()
        if LineWrapper.top_level_indices(statement_tokens, lambda tok: tok.kind == SEMI):
            continue
        value = statement_value_range(statement_tokens)
        if value is None or value[0] >= value[1]:
            continue
        start, end = statement[value[0]], statement[value[1] - 1]
        before = [i for i in outside if i < start]
        inside = [i for i in outside if start < i < end]
        if len(before) + len(inside) < len(outside) or len(before) > 1 or before and any(tok.kind != NEWLINE for tok in tokens[before[0] + 1:start]):
            continue
        if before and not inside:
            # (the text of the line up to the backslash and of the first line of the value)
            head = render_tokens(tokens[first:before[0]])
            value_line = render_tokens(tokens[start:line_end(tokens, start)])
            if len(tokens[first].ws) + len((head + " " + value_line).split("\n")[0]) < line_length:
                fixes.append([(i, "", "") for i in range(before[0], start)] + [(start, " ", tokens[start].text)])
                continue
        if before:
            fix = [(before[0], " ", "(")]
        else:
            fix = [(start, tokens[start].ws if start == first else " ", "(\n" + tokens[start].text)]
        fix += [(i, "", "") for i in inside]
        fix.append((end, None, tokens[end].text + "\n)"))
        fixes.append(fix)
    return fixes


def token_locations(formatter):
    """Get (the location in the code of formatter (a Formatter) that each line starts at, the index of the token that starts at each
    location that one does, the index of the token that ends at each location that one does)."""
    line_starts = [0]
    for line in formatter.code.split("\n"):
        line_starts.append(line_starts[-1] + len(line) + 1)
    starts, ends = {}, {}
    loc = 0
    for i, tok in enumerate(formatter.tokens):
        # (tokens leave out any whitespace at the end of the line before them)
        loc = formatter.code.index(tok.text, loc)
        starts[loc] = i
        loc += len(tok.text)
        ends[loc] = i
    return line_starts, starts, ends


def suggested_fixes(formatter):
    """Find the fixes for the code of formatter (a Formatter) that the compiler suggests in its warnings (and --strict errors)
    about it that can't change what it does (see keeps_meaning in Compiler.make_err), such as (a ?? b) == c for a ?? b == c.
    Leaves out any that change the same tokens as another one."""
    code, tokens = formatter.code, formatter.tokens
    suggestions = verifier.suggestions(code)
    if not suggestions:
        return []
    line_starts, starts, ends = token_locations(formatter)
    last = max(i for i, tok in enumerate(tokens) if tok.kind not in (NEWLINE, COMMENT))
    fixes = []
    covered = set()
    for (line, col), old, new in suggestions:
        err_loc = line_starts[line] + col
        # (some suggestions replace some of what's before the error too, such as any spaces before it)
        start = next((err_loc - offset for offset in range(len(old)) if code.startswith(old, err_loc - offset)), None)
        if start is None:
            continue
        end = start + len(old)
        start += len(old) - len(old.lstrip())
        first_token, last_token = starts.get(start), ends.get(end)
        if first_token is None:
            # (what's in backticks is all one token, as in the `(x, f) -> f(x)` of 'x `(x, f) -> f(x)` y')
            token_start = max(loc for loc in starts if loc < start)
            first_token = starts[token_start]
            token_text = tokens[first_token].text
            if not token_text.startswith("`") or end >= token_start + len(token_text):
                continue
            fix = [(first_token, None, token_text[:start - token_start] + new.strip() + token_text[end - token_start:])]
            if first_token not in covered:
                covered.add(first_token)
                fixes.append(fix)
            continue
        first_text = tokens[first_token].text
        if last_token is None:
            # (only the start of a token, as in the u of u"")
            if tokens[first_token].kind != STRING or new or not first_text.startswith(old):
                continue
            fix = [(first_token, None, first_text[len(old):])]
        elif new == "(" + old + ")" and first_token < last_token:
            fix = [(first_token, None, "(" + first_text), (last_token, None, tokens[last_token].text + ")")]
        else:
            # (a semicolon at the end of a notebook cell keeps its value from being shown)
            if old.strip() == ";" and first_token == last:
                continue
            # (with a space if it would make an operator right before it into another one, as in a|==b.c for a|b.c)
            needs_space = new[:1] == "=" and first_token > 0 and tokens[first_token - 1].kind in (OP, COLON)
            fix = [(first_token, " " if needs_space and not tokens[first_token].ws else None if new else "", new.lstrip() if new[:1] != " " or tokens[first_token].ws else new)]
            fix += [(i, "", "") for i in range(first_token + 1, last_token + 1)]
        changed = set(i for i, _, _ in fix)
        if not covered & changed:
            covered |= changed
            fixes.append(fix)
    return fixes


def raw_string_fixes(tokens):
    """Find the strings in tokens with invalid escape sequences in them, as in "\\d+", which will be an error in a later version
    of Python, and make them raw strings, which is what they're usually missing, if they have no valid ones (since then
    they might not be what was meant)."""
    fixes = []
    line_start = 0
    for i, tok in enumerate(tokens):
        if tok.kind == NEWLINE:
            line_start = i + 1
        if tok.kind != STRING or "\\" not in tok.text:
            continue
        quote = min(tok.text.index(char) for char in "\"'" if char in tok.text)
        prefix = tok.text[:quote].lower()
        escapes = re.findall(r"\\(.)", tok.text[quote:], re.S)
        if prefix not in ("", "b", "f") or any(escape in valid_escapes for escape in escapes):
            continue
        if any(other.kind == COMMENT and noqa_regex.search(other.text) for other in tokens[line_start:line_end(tokens, i) + 1]):
            continue
        fixes.append([(i, None, "r" + tok.text)])
    return fixes


def string_concat_fixes(tokens):
    """Find the implicit concatenation of strings in tokens that's of the parts of a message that's too long for one line, and
    put a + between them: strings on lines of their own that are all of an item in brackets, that are split at a space or
    newline, and that can't be missing a comma instead (since they're the value of a keyword argument or in a dictionary,
    or since nothing else in the brackets is just a string). Leaves out any with f-strings in them, since Python only adds
    literals together when it compiles them."""
    fixes = []
    meaningful = [i for i, tok in enumerate(tokens) if tok.kind not in (NEWLINE, COMMENT)]
    # for each pair of brackets that's open: [the number of items in it that start with a string, the fixes in it that are only
    #  made if there's just one]
    brackets = []
    n = 0
    while n < len(meaningful):
        start = n
        tok = tokens[meaningful[n]]
        n += 1
        if tok.kind == OPEN:
            brackets.append([0, []])
        elif tok.kind == CLOSE and brackets:
            string_items, uncertain_fixes = brackets.pop()
            if string_items == 1:
                fixes += uncertain_fixes
        if tok.kind != STRING or not brackets:
            continue
        while n < len(meaningful) and tokens[meaningful[n]].kind == STRING:
            n += 1
        prev = tokens[meaningful[start - 1]]
        is_item = prev.kind in (OPEN, COMMA)
        if is_item:
            brackets[-1][0] += 1
        if (
            n - start < 2 or n == len(meaningful) or tokens[meaningful[n]].kind not in (CLOSE, COMMA)
            or not (is_item or prev.kind == COLON or prev.kind == OP and prev.text == "=")
        ):
            continue
        if any(re.match(r"\w*[fFtT]", tokens[i].text) for i in meaningful[start:n]):
            continue
        first, last = meaningful[start], meaningful[n - 1]
        if any(other.kind == COMMENT and noqa_regex.search(other.text) for other in tokens[first:line_end(tokens, last) + 1]):
            continue
        fix = []
        for before, after in zip(meaningful[start:n - 1], meaningful[start + 1:n]):
            if (
                not any(other.kind == NEWLINE for other in tokens[before + 1:after])
                or not (ends_with_space_regex.search(tokens[before].text) or starts_with_space_regex.match(tokens[after].text))
            ):
                break
            fix.append((after, None, "+ " + tokens[after].text))
        else:
            (brackets[-1][1] if is_item else fixes).append(fix)
    return fixes


def find_clear_rewrites(code, line_length):
    """Find the nested calls in code that are clearer as a pipeline (see Refactorer.clear_rewrites)."""
    # (the language server uses the same code for its refactorings, but this part of it doesn't need any of the server's dependencies)
    from coconut.lsp.refactor import Refactorer
    from coconut.lsp.scopes import FileScopes, Reader
    reader = Reader(code)
    return Refactorer(reader, lambda: FileScopes(code, reader)).clear_rewrites(line_length)


def clarity_fixes(formatter, rewrites):
    """Get the fixes (see deprecated_syntax_fixes) for rewrites that find_clear_rewrites found in the code of formatter (a Formatter),
    leaving out any that change the same tokens as another one."""
    line_starts, starts, ends = token_locations(formatter)
    fixes = []
    covered = set()
    for edits in rewrites:
        fix = []
        for line, col, end_line, end_col, new in edits:
            first, last = starts.get(line_starts[line] + col), ends.get(line_starts[end_line] + end_col)
            if first is None or last is None:
                break
            fix.append((first, None, new))
            fix += [(i, "", "") for i in range(first + 1, last + 1)]
        else:
            changed = set(i for i, _, _ in fix)
            if not covered & changed:
                covered |= changed
                fixes.append(fix)
    return fixes


def make_clearer(code, line_length=default_line_length):
    """Rewrite the nested calls in code that are clearer as a pipeline (see find_clear_rewrites), wherever that compiles to exactly the
    same Python."""
    # (the parts of the language server that this uses need Python 3)
    if PY2:
        return code
    for _ in range(max_fallback_attempts):
        rewrites = find_clear_rewrites(code, line_length)
        if not rewrites:
            break
        formatter = Formatter(code)
        fixed = apply_found_fixes(formatter, clarity_fixes(formatter, rewrites), reordered=True, exact=True)
        if fixed == code:
            break
        code = fixed
    return code


def render_fixes(tokens, fixes):
    """Render tokens with the given fixes applied, returning (the new code, the set of lines that the fixes change, both as they
    were and as they are now)."""
    changes = {}
    for fix in fixes:
        for i, ws, text in fix:
            changes[i] = (ws, text)
    texts = ([], [])
    lengths = [0, 0]
    # the (start, end) of each change in the original and in the new code
    changed_spans = ([], [])
    for i, tok in enumerate(tokens):
        new_ws, new_text = changes.get(i, (None, tok.text))
        if new_ws is None:
            new_ws = tok.ws
        for k, text in enumerate((tok.ws + tok.text, new_ws + new_text)):
            texts[k].append(text)
            if i in changes:
                changed_spans[k].append((lengths[k], lengths[k] + len(text)))
            lengths[k] += len(text)
    changed_lines = []
    for pieces, spans in zip(texts, changed_spans):
        text = "".join(pieces)
        lines = set()
        for start, end in spans:
            line_start = text.rfind("\n", 0, start) + 1
            line_stop = text.find("\n", end)
            lines.update(line.rstrip() for line in text[line_start:line_stop if line_stop != -1 else len(text)].split("\n"))
        changed_lines.append(lines)
    return "".join(texts[1]), changed_lines[0] ^ changed_lines[1]


def fix_deprecated_syntax(code, line_length=default_line_length):
    """Replace the deprecated syntax in code that has a direct replacement (like fs{} for f{}, or union for case data), and the
    syntax that Coconut warns about (at least with --strict) that has one that can't be anything other than what was
    meant (like x => x for lambda x: x), as long as the result compiles to the same Python (except for messages that show
    the changed lines)."""
    formatter = Formatter(code)
    formatter = apply_fixes(formatter, lambda formatter: deprecated_syntax_fixes(formatter.tokens) + future_import_fixes(formatter.tokens))
    formatter = apply_fixes(formatter, lambda formatter: continuation_fixes(formatter, line_length))
    # (fixes that overlap other ones are left for after those are made, so this goes on until there are none left, as it
    #  does for case data blocks, which are rewritten last, since each fix rewrites a whole block, including any other
    #  fixes in it, and a case data in another one is only rewritten once the other one is)
    formatter = apply_fixes(formatter, suggested_fixes, repeat=True)
    # (which can add parentheses around more backslashes)
    formatter = apply_fixes(formatter, lambda formatter: continuation_fixes(formatter, line_length))
    formatter = apply_fixes(formatter, lambda formatter: raw_string_fixes(formatter.tokens))
    formatter = apply_fixes(formatter, lambda formatter: string_concat_fixes(formatter.tokens))
    formatter = apply_fixes(formatter, lambda formatter: case_data_fixes(formatter.tokens), reordered=True, repeat=True)
    return formatter.code


def apply_fixes(formatter, find_fixes, reordered=False, repeat=False):
    """Apply the fixes that find_fixes finds given a Formatter (see deprecated_syntax_fixes) that don't change what its code
    does (and, if reordered, which can move statements, regardless of the order of its strings and comments), returning a
    Formatter for the new code. If repeat, does so until there are none left that can be applied."""
    for _ in range(max_fallback_attempts if repeat else 1):
        code = formatter.code
        fixed = apply_found_fixes(formatter, find_fixes(formatter), reordered)
        if fixed == code:
            break
        formatter = Formatter(fixed)
    return formatter


def apply_found_fixes(formatter, fixes, reordered=False, exact=False):
    """Get the code of formatter with the given fixes that don't change what it does applied (see apply_fixes and
    Verifier.same_fixed)."""
    code, tokens = formatter.code, formatter.tokens
    if fixes:
        # (leaving the lines in # fmt: off regions and statements with # fmt: skip as they are)
        formatter.find_statements()
        #  (newlines aren't on any line of their own)
        fixes = [fix for fix in fixes if not any(tokens[i].line is not None and formatter.lines[tokens[i].line].verbatim for i, _, _ in fix)]

    def works(candidate_fixes):
        fixed, changed_lines = render_fixes(tokens, candidate_fixes)
        return verifier.same_fixed(code, fixed, changed_lines, reordered, exact)

    kept = keep_working(fixes, works)
    return render_fixes(tokens, kept)[0] if kept else code


# -----------------------------------------------------------------------------------------------------------------------
# VERIFICATION:
# -----------------------------------------------------------------------------------------------------------------------


class EquivalentCode(ast.NodeTransformer):
    """Puts Python code that's written differently but is the same once it's running into the same form, for the only replacements in
    fix_deprecated_syntax that change the Python that code compiles to: classes that inherit from object (as every class does), string
    literals added together (which Python does when it compiles them), and the old names of built-ins (which are just other names for
    the same functions)."""

    def __init__(self, tree):
        # every name that's given a value anywhere in the code (these are only what they look like if they never are)
        self.bound_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                self.bound_names.add(node.id)
            for attr in ("name", "arg", "asname", "vararg", "kwarg", "rest"):
                self.bound_names.add(getattr(node, attr, None))

    def visit_ClassDef(self, node):
        """class A(object): -> class A:"""
        self.generic_visit(node)
        if len(node.bases) == 1 and not getattr(node, "keywords", None) and "object" not in self.bound_names:
            base, = node.bases
            if (
                isinstance(base, ast.Name) and base.id == "object"
                or isinstance(base, ast.Attribute) and base.attr == "object" and isinstance(base.value, ast.Name) and base.value.id == "_coconut"
            ):
                node.bases = []
        return node

    def visit_Name(self, node):
        """of(f, x) -> call(f, x)"""
        if node.id in deprecated_builtin_aliases and not self.bound_names & set((node.id, deprecated_builtin_replacements[node.id])):
            # (names in syntax trees are byte strings on Python 2, which shows in what ast.dump gives)
            node.id = py_str(deprecated_builtin_replacements[node.id])
        return node

    def visit_Expr(self, node):
        """(leaving a sum of strings on its own, which, unlike the string, can't be a docstring)"""
        if isinstance(node.value, ast.BinOp):
            self.generic_visit(node.value)
            return node
        return self.generic_visit(node)

    def visit_BinOp(self, node):
        """"a" + "b" -> "ab\""""
        self.generic_visit(node)
        if isinstance(node.op, ast.Add):
            left, right = self.literal_value(node.left), self.literal_value(node.right)
            if left is not None and type(left) is type(right):
                return ast.parse(repr(left + right), mode="eval").body
        return node

    @staticmethod
    def literal_value(node):
        """Get the value of a string literal (other than an f-string), or None if node isn't one."""
        if sys.version_info >= (3, 8):
            return node.value if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) else None
        return node.s if isinstance(node, (ast.Str, getattr(ast, "Bytes", ast.Str))) else None


class Verifier(object):
    """Checks that formatted code does the same thing as the original."""
    cache_size = 8

    def __init__(self, target="sys"):
        self.lock = threading.RLock()
        self.target = target
        self.comps = {}
        self.cache = OrderedDict()
        self.compiled_cache = OrderedDict()

    def get_comp(self, target):
        comp = self.comps.get(target)
        if comp is None:
            from coconut.compiler import Compiler
            # (with --strict, for the fixes that its errors suggest, which don't stop it from compiling: see compile_for)
            comp = Compiler(target=target, line_numbers=False, strict=True)
            comp.hide_covered_warnings = False
            comp.leave_out_calls = False

            # (--pure only adds errors, and so does --strict)
            def get_file_directives(inputstring, codepath=None):
                directives = Compiler.get_file_directives(comp, inputstring, codepath)
                directives.pop("strict", None)
                directives.pop("pure", None)
                return directives
            comp.get_file_directives = get_file_directives
            self.comps[target] = comp
        return comp

    def summarize(self, code, masked=frozenset(), equate=False, mask_shown=False):
        """Get a summary of what code does: the strings and comments in it and the Python it compiles to
        (ignoring whitespace in the strings that compiled code uses to show Coconut code in error messages,
        and leaving out the strings in the compiled code that contain any of masked, and, if equate, without the
        differences that EquivalentCode takes out, and, if mask_shown, without the code that MatchErrors show)."""
        key = (code, masked, equate, mask_shown)
        with self.lock:
            if key in self.cache:
                summary = self.cache.pop(key)
                self.cache[key] = summary
                return summary
            target, strings, comments, compiled, _ = self.compile(code)
            summary = (target, strings, comments, self.summarize_compiled(compiled, masked, equate, mask_shown))
            self.cache[key] = summary
            while len(self.cache) > self.cache_size:
                self.cache.popitem(last=False)
            return summary

    def compile(self, code):
        """Compile code, returning (the target it was compiled for, the strings and comments in it, the compiled code, the
        warnings and --strict errors about it) (cached separately from the summaries, since the same code is often
        summarized with different masks)."""
        with self.lock:
            if code in self.compiled_cache:
                result = self.compiled_cache.pop(code)
                self.compiled_cache[code] = result
                return result
            try:
                result = self.compile_for(self.target, code)
            except CoconutTargetError:
                # code that uses syntax the target doesn't support (e.g. := when running on Python 3.7) can still be
                #  formatted, since whether code compiles for a target doesn't depend on its whitespace, so it's
                #  compiled for the newest target instead (and the summary says which target it's for)
                result = self.compile_for(specific_targets[-1], code)
            self.compiled_cache[code] = result
            while len(self.compiled_cache) > self.cache_size:
                self.compiled_cache.popitem(last=False)
            return result

    def suggestions(self, code):
        """Get the ((line, column), old text, new text) (counting from 0) of each of the compiler's suggestions for code that
        can't change what it does (see keeps_meaning in Compiler.make_err)."""
        return [
            (err.location[:2],) + tuple(err.suggestion)
            for err in self.compile(code)[-1]
            if getattr(err, "keeps_meaning", False) and err.location is not None and err.suggestion is not None
        ]

    def warning_counts(self, code):
        """Get how many times the compiler gives each warning (and --strict error) about code, leaving out what's in quotes in
        them, which is often some of the code, and numbers, which are often line numbers."""
        return Counter(
            type(err).__name__ + ": " + varying_message_regex.sub("", getattr(err, "bare_message", None) or str(err))
            for err in self.compile(code)[-1]
        )

    def compile_for(self, target, code):
        """Compile code for the given target, returning (target, the strings and comments in it, the compiled code, the
        warnings and --strict errors about it)."""
        comp = self.get_comp(target)
        with logger.collect_warnings(strict_errors=True) as errs:
            comp.reset()
            comp.str_proc(comp.prepare(code))
            strings = [ref for ref in comp.refs if ref[0] in ("str", "f_str")]
            # (with the whitespace around them stripped, since the formatter puts a space after the # that starts a comment)
            comments = [data.strip() for reftype, data in comp.refs if reftype == "comment"]
            compiled = comp.parse_block(code)
        return (target, strings, comments, compiled, errs)

    @classmethod
    def summarize_compiled(cls, compiled, masked=frozenset(), equate=False, mask_shown=False):
        """Get a summary of what compiled code does that doesn't depend on its layout
        (with strings in it that contain any of masked, ignoring whitespace, left out, and, if equate, without the
        differences that EquivalentCode takes out, and, if mask_shown, without the code that MatchErrors show)."""
        try:
            with warnings.catch_warnings():
                # (e.g. invalid escape sequences in strings, which the compiler already warns about)
                warnings.simplefilter("ignore")
                # (Python 2 can't parse unicode with a coding line, which only the first two lines can be)
                tree = ast.parse("\n\n" + compiled)
        except SyntaxError:
            # code with passthroughs (e.g. to Cython) can compile to something that isn't Python,
            #  in which case its tokens (with indentation as INDENT/DEDENT tokens) are compared instead
            try:
                return [
                    (tok[0], "" if tok[0] in (py_tokenize.NEWLINE, py_tokenize.INDENT, py_tokenize.DEDENT) else any_whitespace_regex.sub("", tok[1]))
                    for tok in py_tokenize.generate_tokens(io.StringIO(compiled).readline)
                    if tok[0] != py_tokenize.NL
                ]
            except (SyntaxError, py_tokenize.TokenError):
                # if it can't even be tokenized, any change to the compiled code counts
                return compiled

        if equate:
            tree = EquivalentCode(tree).visit(tree)

        def summarize_str(value):
            # (on Python 2, a string without a prefix is bytes here, in UTF-8 if it's not from a bytes literal)
            if isinstance(value, bytes):
                value = value.decode("utf-8", "replace")
            value = any_whitespace_regex.sub("", value)
            # (just part of the line is in the messages that only show a pattern or a definition's parameters)
            shown_pattern = shown_pattern_regex.match(value)
            if mask_shown and shown_pattern is not None:
                return "<masked>"
            shown = value if shown_pattern is None else shown_pattern.group("pattern")
            shows_part = shown_pattern is not None or shown.endswith(")")
            return "<masked>" if any(text in value or shows_part and shown in text for text in masked) else value

        for node in ast.walk(tree):
            # (copyclosure functions compile to strings of code)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_coconut_exec":
                code = EquivalentCode.literal_value(node.args[0])
                if isinstance(code, bytes):
                    code = code.decode("utf-8", "replace")
                if code is not None:
                    node.args[0] = ast.Name(id=repr(cls.summarize_compiled(code, masked, equate, mask_shown)), ctx=ast.Load())
            if mask_shown and isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in match_error_names:
                node.args = node.args[1:]
            if sys.version_info >= (3, 8):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    node.value = summarize_str(node.value)
            elif isinstance(node, ast.Str):
                node.s = summarize_str(node.s)
        return ast.dump(tree)

    def same(self, original, formatted, added_parens=False):
        """Whether formatted code does the same thing as the original code
        (which, if added_parens, can differ by parentheses and trailing commas as well as whitespace, and by how much of the line
        that a pattern was on MatchErrors show, since they only show the part of it that's still on the same line)."""
        # (this only checks that the code itself is the same: any other commas or parentheses that are missing or added
        #  change what it compiles to, or the strings or comments in it)
        def stripped(text):
            if added_parens:
                text = parens_or_commas_regex.sub("", text)
            return any_whitespace_regex.sub("", text)
        if stripped(original) != stripped(formatted):
            return False
        try:
            return self.summarize(formatted, mask_shown=added_parens) == self.summarize(original, mask_shown=added_parens)
        except CoconutSyntaxError:
            return False

    def same_fixed(self, original, fixed, changed_lines, reordered=False, exact=False):
        """Whether fixed (original with deprecated or discouraged syntax replaced) does the same thing as the original code, without
        any warnings that the original doesn't have: it has to compile to the same Python, other than (unless exact) what EquivalentCode
        takes out and the strings that compiled code uses to show the given changed lines in messages. If reordered, the
        strings and comments in the code can be in any order (but not in the Python that it compiles to)."""
        # (lines that are just punctuation, like a closing parenthesis, could be in any string)
        masked = frozenset(any_whitespace_regex.sub("", line) for line in changed_lines if not exact and word_char_regex.search(line))
        try:
            fixed_summary = self.summarize(fixed, masked, equate=not exact)
            original_summary = self.summarize(original, masked, equate=not exact)
            if self.warning_counts(fixed) - self.warning_counts(original):
                return False
        except CoconutSyntaxError:
            return False
        if reordered:
            fixed_summary, original_summary = self.unordered(fixed_summary), self.unordered(original_summary)
        return fixed_summary == original_summary

    @staticmethod
    def unordered(summary):
        """Get a summary (see summarize) without the order of the strings and comments in the code."""
        target, strings, comments, compiled = summary
        return (target, sorted(strings, key=repr), sorted(comments), compiled)


verifier = Verifier()
# (for checking parts of the code on their own, without pushing the whole code out of the main verifier's cache)
isolated_verifier = Verifier()

# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def format_code(code, verify=True, line_length=None, line_ranges=None):
    """Format Coconut code. Only whitespace changes (along with parentheses and trailing commas when splitting long
    lines and pipelines onto several lines, and the syntax that fix_deprecated_syntax and make_clearer replace), and only in ways that
    don't change what the code does. Lines that are line_length (default 90) characters or longer are split where possible.

    If line_ranges is given, as (first, last) pairs of line numbers (counting from 1), only the statements on those
    lines (and the blank lines before them) are formatted: everything else is left exactly as it is, and the
    statements that are formatted keep their indentation, so that they still line up with the rest.

    Raises CoconutSyntaxError if the code doesn't compile (unless verify=False)."""
    if code.startswith(byte_order_mark):
        # (a byte order mark at the start of the code is kept, but the formatter only sees the code after it)
        return byte_order_mark + format_code(code[len(byte_order_mark):], verify=verify, line_length=line_length, line_ranges=line_ranges)
    if line_length is None:
        line_length = default_line_length
    elif isinstance(line_length, bool) or not isinstance(line_length, int) or line_length <= 0:
        raise CoconutException("the line length to format code to must be a positive integer, not " + repr(line_length))
    # (the code's line endings are kept, going by its first one)
    first_newline = re.search(r"\r\n|\r|\n", code)
    newline = "\n" if first_newline is None else first_newline.group(0)
    code = code.replace("\r\n", "\n").replace("\r", "\n")
    encoding, coding_ln = get_source_encoding(code.encode(default_encoding, "replace"))
    runs = None
    if line_ranges is None:
        if verify:
            # (raises CoconutSyntaxError for code that doesn't compile)
            verifier.summarize(code)
    else:
        line_ranges = check_line_ranges(line_ranges)
        try:
            marked = mark_line_ranges(code, line_ranges)
            if verify:
                # (the marked code, which only has more comments, is what's compared with the formatted code)
                verifier.summarize(code if marked is None else marked[0])
        except CoconutException:
            if verify:
                # (raises CoconutSyntaxError for code that doesn't compile, with the right line numbers)
                verifier.summarize(code)
            raise
        if marked is None:
            # (nothing to format)
            return code.replace("\n", newline) if newline != "\n" else code
        code, runs = marked
    if verify:
        # (only when verifying, since the fixes are only kept if they don't change what the code does)
        code = make_clearer(fix_deprecated_syntax(code, line_length), line_length)
    formatted = lay_out(code, line_length, verify, only_some_lines=runs is not None)
    if verify:
        # (what make_clearer does can depend on how the code is split onto lines, and some of the compiler's suggestions depend on its
        #  spacing, such as ==a.b for a.b in a pattern, which there aren't any of for a .b)
        for _ in range(max_fallback_attempts):
            clearer = make_clearer(fix_deprecated_syntax(formatted, line_length), line_length) if formatted != code else formatted
            if clearer == formatted:
                break
            code, formatted = clearer, lay_out(clearer, line_length, only_some_lines=runs is not None)
    if runs is not None:
        formatted = unmark_line_ranges(formatted, runs)
    while coding_ln is None and get_source_encoding(formatted.encode(default_encoding, "replace"))[0] != encoding:
        # (a comment like '# coding: latin-1' only says what encoding a file is in if it's on one of the first two lines, so
        #  the blank lines that kept it from being on one of them have to stay)
        formatted = "\n" + formatted
    return formatted.replace("\n", newline) if newline != "\n" else formatted


def lay_out(code, line_length, verify=True, only_some_lines=False):
    """Format just the whitespace in code (and the parentheses and trailing commas that splitting it onto several lines needs). If
    only_some_lines, the rest of its lines are marked as ones to leave as they are (see mark_line_ranges)."""
    formatter = Formatter(code, keep_indentation=only_some_lines)
    formatter.prepare()
    unsplit = formatter.render()
    splitter = PipelineSplitter(unsplit)
    split = splitter.render() if splitter.candidates else unsplit
    wrapper = LineWrapper(split, line_length)
    # (checking the result with every pipeline and long line split first, since it usually does the same thing as the
    #  original, so that it only has to be compiled once)
    if wrapper.candidates:
        formatted = wrapper.render()
    else:
        formatted = split
    if verify and not verifier.same(code, formatted, added_parens=bool(splitter.candidates or wrapper.candidates)):
        if splitter.candidates and verifier.same(code, split, added_parens=True):
            formatted = split
        else:
            formatted = unsplit
            if not verifier.same(code, formatted):
                formatted = fallback_format(code, formatter)
                splitter = PipelineSplitter(formatted)
            formatted = apply_verified(code, splitter)
            if formatted != split:
                wrapper = LineWrapper(formatted, line_length)
                if wrapper.candidates:
                    wrapped = wrapper.render()
                    if verifier.same(code, wrapped, added_parens=True):
                        wrapper = None
                        formatted = wrapped
        if wrapper is not None and wrapper.candidates:
            formatted = apply_verified(code, wrapper)
    if not only_some_lines:
        hoister = ParenthesisHoister(formatted, line_length)
        if hoister.candidates:
            formatted = apply_verified(formatted, hoister) if verify else hoister.render()
    if formatted != unsplit:
        # (there are more blank lines around definitions that have been split)
        formatted = normalize_blank_lines(formatted)
        if verify and not only_some_lines:
            # (splitting a long line can put strings that were next to each other on lines of their own)
            formatted = apply_fixes(Formatter(formatted), lambda formatter: string_concat_fixes(formatter.tokens)).code
    return formatted


def check_line_ranges(line_ranges):
    """Check that line_ranges are (first, last) pairs of line numbers, returning them as a list of tuples."""
    ranges = []
    for line_range in line_ranges:
        try:
            first, last = line_range
        except (TypeError, ValueError):
            first = last = None
        if any(isinstance(num, bool) or not isinstance(num, int) for num in (first, last)):
            raise CoconutException("the line ranges to format must be (first, last) pairs of line numbers, not " + repr(line_range))
        ranges.append((first, last))
    return ranges


def mark_line_ranges(code, line_ranges):
    """Put range_off_marker and range_on_marker comments around the statements in code that aren't on any of the lines
    in line_ranges ((first, last) pairs of line numbers, counting from 1), so that formatting leaves them as they are.

    Returns None if there are no statements on those lines, (code, None) if every statement is on them, and otherwise
    the marked code along with the lines of the original code that follow each range_off_marker in it (up to the
    marker or # fmt: on comment that ends the lines it leaves as they are), for unmark_line_ranges."""
    ranges = check_line_ranges(line_ranges)
    formatter = Formatter(code)
    formatter.find_statements()
    text_lines = code.split("\n")

    def text_span(line):
        """The first and last lines of text (counting from 1) that a line of code takes up."""
        return line.lineno, line.lineno + sum(tok.text.count("\n") for tok in line.tokens)

    # the first line of each statement to format
    selected = set()
    statements = set()
    for line in formatter.lines:
        if line.tokens:
            statements.add(id(line.start))
            first, last = text_span(line)
            if any(start <= last and first <= end for start, end in ranges):
                selected.add(id(line.start))
    if not selected:
        return None
    if selected == statements:
        return code, None

    out = []
    # the indices in out of each range_off_marker and of the end of the lines that follow it and are left as they are
    run_bounds = []
    # where a marker goes in out: right after the last line of code (so that the blank lines before a statement stay
    #  with it, and are only normalized if it's being formatted)
    insert_at = 0
    off = False
    next_text = 0
    for line in formatter.lines:
        first, last = text_span(line)
        if line.tokens:
            # (the lines in # fmt: off regions are left as they are anyway)
            leave = id(line.start) not in selected or line.verbatim == "region"
            if leave != off:
                out.insert(insert_at, line.indent + (range_off_marker if leave else range_on_marker))
                if leave:
                    run_bounds.append([insert_at, None])
                else:
                    run_bounds[-1][1] = insert_at
                off = leave
        out.extend(text_lines[first - 1:last])
        next_text = last
        if line.tokens:
            insert_at = len(out)
            # (a # fmt: on comment in the code ends the lines that are left as they are, like range_on_marker)
            if off and line.is_comment and fmt_on_regex.match(line.tokens[0].text):
                run_bounds[-1][1] = insert_at
                off = False
    if off:
        run_bounds[-1][1] = insert_at
    out.extend(text_lines[next_text:])
    return "\n".join(out), [out[start + 1:end] for start, end in run_bounds]


def unmark_line_ranges(formatted, runs):
    """Take the markers that mark_line_ranges put in code back out of the formatted code, along with the blank lines that
    formatting put before each range_off_marker, and put back the original lines that follow each one exactly as they
    were in runs (since formatting can still take the trailing whitespace off them)."""
    lines = formatted.split("\n")
    out = []
    runs = iter(runs)
    i = 0
    while i < len(lines):
        marker = lines[i].strip()
        i += 1
        if marker == range_off_marker:
            while out and not out[-1]:
                out.pop()
            run = next(runs, None)
            if run is not None and [line.rstrip() for line in lines[i:i + len(run)]] == [line.rstrip() for line in run]:
                out.extend(run)
                i += len(run)
        elif marker != range_on_marker:
            out.append(lines[i - 1])
    return "\n".join(out)


def keep_working(candidates, works):
    """Get the candidates that work together, according to works (which gets a list of them), leaving out as few of them as
    it can in max_fallback_attempts calls to it."""
    kept = list(candidates)
    # (how many of the first ones in kept are known to work)
    num_working = 0
    attempts = 0
    while num_working < len(kept) and attempts < max_fallback_attempts:
        attempts += 1
        if works(kept):
            return kept
        # (finding the first one that doesn't work, leaving it out, and then trying all of the others again)
        num_failing = len(kept)
        while num_failing - num_working > 1:
            if attempts >= max_fallback_attempts:
                return kept[:num_working]
            attempts += 1
            middle = (num_working + num_failing) // 2
            if works(kept[:middle]):
                num_working = middle
            else:
                num_failing = middle
        del kept[num_working]
    return kept[:num_working]


def apply_verified(code, splitter):
    """Apply the candidates of splitter (a PipelineSplitter or LineWrapper) that don't change what the code does."""
    if not splitter.candidates:
        return splitter.code

    def works(candidates):
        return verifier.same(code, splitter.render(set(candidates)), added_parens=True)

    candidates = list(range(len(splitter.candidates)))
    # (leaving out the candidates that change what their line does on its own first, which is much faster than
    #  checking them in the whole code)
    works_alone = getattr(splitter, "works_alone", None)
    if works_alone is not None:
        candidates = [k for k in candidates if works_alone(k) is not False]
    return splitter.render(set(keep_working(candidates, works)))


def normalize_blank_lines(code):
    """Format just the blank lines between the statements in some code."""
    formatter = Formatter(code)
    formatter.find_statements()
    formatter.assign_roles()
    for line in formatter.lines:
        line.new_indent = line.leading_ws
    formatter.set_blank_lines()
    return formatter.render(spacing_lines=())


def fallback_format(code, formatter):
    """Format code when changing the spacing within some of its lines would change what it does,
    leaving the spacing of those lines as it was."""
    respaced = formatter.respaced_lines()
    layout_only = formatter.render(spacing_lines=set())
    if not verifier.same(code, layout_only):
        raise CoconutException(
            "formatting this code would change what it does",
            extra="this is a bug in the formatter; please report it at https://github.com/evhub/coconut/issues/new",
        )
    kept = set(keep_working(respaced, lambda lines: verifier.same(code, formatter.render(spacing_lines=set(lines)))))
    skipped = [formatter.lines[i].lineno for i in respaced if i not in kept]
    if skipped:
        logger.warn(
            "left the spacing of some lines as it was, since changing it would change what the code does",
            extra="on line" + ("s " if len(skipped) > 1 else " ") + ", ".join(str(ln) for ln in skipped)
            + "; this is a bug in the formatter, so please report it at https://github.com/evhub/coconut/issues/new",
        )
    return formatter.render(spacing_lines=kept)


def configured_line_length(path):
    """The line length that the project configuration ([tool.coconut] in pyproject.toml) of the given file sets, if any."""
    from coconut.project_config import find_project_config
    return find_project_config(path).get("line_length")


def main(args=None):
    """Format the Coconut files and notebooks in the given files/folders in place, or with --check, show what formatting them would change.
    Run as 'python -m coconut.formatter [--check] <files or folders>' (which Coconut's pre-commit hooks use),
    or as 'python -m coconut.formatter -' to format standard input to standard output (for editors)."""
    import argparse
    # (imported here, since coconut.command imports the compiler)
    from coconut.command import Command
    from coconut.command.cli import positive_int
    parser = argparse.ArgumentParser(
        prog="python -m coconut.formatter",
        description="Format Coconut files, and the Coconut code in Jupyter notebooks, in place with Coconut's formatter, which only changes layout and deprecated or"
        + " discouraged syntax, and only in ways that don't change what the code does (see 'coconut --format' to format and then compile).",
    )
    parser.add_argument(
        "paths",
        metavar="path",
        nargs="+",
        help="Coconut files and notebooks to format, or folders to format the ones in (including in subfolders),"
        + " or '-' to format standard input, writing the formatted code to standard output",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="instead of formatting the files, show what formatting them would change, exiting with an error if anything would",
    )
    parser.add_argument(
        "--line-length",
        metavar="N",
        type=positive_int,
        help="split lines that are N characters or longer (default: the line-length in the [tool.coconut] table of the project's"
        + " pyproject.toml, or else " + str(default_line_length) + ")",
    )
    parser.add_argument(
        "--stdin-filename",
        metavar="path",
        help="the path of the file that the code on standard input comes from, which sets the pyproject.toml that"
        + " applies to it (default: the current directory's), and whether it's a notebook (.ipynb)",
    )
    with exiting_on_closed_output():
        parsed_args = parser.parse_args(args)
    from_stdin = "-" in parsed_args.paths
    if from_stdin and len(parsed_args.paths) > 1:
        parser.error("'-' (format standard input) can't be given along with other paths")
    if parsed_args.stdin_filename is not None and not from_stdin:
        parser.error("--stdin-filename only applies when formatting standard input ('-')")
    command = Command()
    with command.handling_exceptions():
        if from_stdin:
            command.format_stdin(check=parsed_args.check, line_length=parsed_args.line_length, filename=parsed_args.stdin_filename)
        else:
            command.format_paths(parsed_args.paths, check=parsed_args.check, line_length=parsed_args.line_length)
    if from_stdin and command.errmsg is not None:
        # (standard output is only for the formatted code, so editors don't take the error message for it)
        logger.printerr("Coconut exiting with error: " + command.errmsg)
        command.errmsg = None
    command.exit_on_error()


if __name__ == "__main__":
    main()

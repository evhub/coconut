#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Splits compiled lines that come from several lines of source, so that each part can have its own line number.

A statement that spans several lines of Coconut source is compiled to a single line of Python. Since newlines inside of
brackets don't mean anything in Python, that line can be split there such that everything on each of the resulting lines
comes from the same line of source, which tracebacks, debuggers, and type checkers can then point at.

The compiled code doesn't say what came from where, so that's worked out here by aligning its tokens with those of the
source: a name or string that's only on one of the statement's lines settles which one it came from, and so do the tokens
next to it that are also next to it in the source. Whatever that doesn't settle stays with what's around it. Since the
only thing done to the code is adding newlines between tokens inside of brackets, a wrong guess can only result in a wrong
line number, never in code that does something else.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import defaultdict

from coconut.constants import (
    tabideal,
    open_chars,
    close_chars,
    strwrapper,
    unwrapper,
    early_passthrough_wrapper,
    reserved_prefix,
    comp_var_prefix,
)
from coconut.compiler.util import lazy_compile_regex

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# the kinds of tokens
name_kind, weak_kind, generated_kind, keyword_kind, op_kind = range(5)

# (what this matches is never split, so it has to match all of anything that can't have a newline in it)
token_regex = lazy_compile_regex(
    r"""
    (?P<string>\w*{strwrapper}\d+{unwrapper})
    |(?P<passthrough>\\\d+{unwrapper})
    |(?P<comment>\#\d+{unwrapper})
    |(?P<generated>_?{reserved_prefix}(?:\.\w+)+|_?{reserved_prefix}\w*|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
    |(?P<number>(?:\d\w*\.?\w*|\.\d\w*)(?:(?<=[eE])[+-]\w+)?)
    |(?P<name>\w+)
    |(?P<op>\*\*=?|//=?|>>=?|<<=?|<>|[<>=!:+\-*/%@&|^]=|->|\.\.\.|\S)
    """.format(
        strwrapper=re.escape(strwrapper),
        unwrapper=re.escape(unwrapper),
        reserved_prefix=re.escape(reserved_prefix),
    ),
    re.VERBOSE | re.U,
)

# (what eager_calls.py and scoping.py put in place of what's in the source, the latter for the names of where statements and of
#  the cases of case defs, but not the other names starting with _coconut_case)
renamed_regex = lazy_compile_regex(
    r"(?:{comp_var_prefix}(?:\d+_)?|{reserved_prefix}\.(?=(?:map|filter)\Z))(?P<name>\w+)\Z"
    r"|{reserved_prefix}_(?:where|case(?!_match_(?:to|check)_\d|_def_exhaustiveness_check_))_(?P<scoped_name>\w+?)_\d+\Z".format(
        comp_var_prefix=re.escape(comp_var_prefix),
        reserved_prefix=re.escape(reserved_prefix),
    ),
    re.U,
)

# (the variable that it uses for what an implicit partial like '(. + 1)' is applied to)
section_arg_regex = lazy_compile_regex(r"_coconut_obj(?:_\d+)?\Z")

# keywords that start an expression
prefix_keywords = frozenset(("lambda", "not", "await", "yield"))

keywords = prefix_keywords | frozenset((
    "and", "as", "assert", "async", "class", "def", "del", "elif", "else", "except", "for", "from", "if", "import", "in",
    "is", "or", "raise", "return", "while", "with",
))

# constants that generated code often has too, so finding one in the source doesn't say much about where it came from
weak_names = frozenset(("None", "True", "False"))

# operators that can come before an expression, rather than only between two of them
unary_ops = frozenset(("-", "+", "~", "*", "**"))

# punctuation that doesn't do anything itself
non_raising_ops = frozenset((",", ":", "=", ":=", "->", "..."))

# how many times to go over the tokens that are on several lines of the source
max_alignment_passes = 8

# how many times something can be in the source to look at each of the places it is to find which one it came from
max_ambiguous_tokens = 32

# how many tokens on each side of something to compare with what's around it in the source
max_context_tokens = 8

# how many of the lines of compiled code around one that doesn't say where it came from to look at
max_lines_to_look_at = 16

# what's used as the line that something came from if that isn't known, or if it's whatever that of the function around it is
unknown_line = -1
enclosing_line = -2

# the start of the definition of a function that the compiler made, e.g. for a statement lambda
generated_func_regex = lazy_compile_regex(r"\s*(?:async\s+)?def\s+" + reserved_prefix)

# the start of the definition of a method, of which the ones on the same line as their class are ones that the compiler made
generated_method_regex = lazy_compile_regex(r"\s*def\s")

class_regex = lazy_compile_regex(r"\s*class\s")

# the start of any definition
definition_regex = lazy_compile_regex(r"\s*(?:(?:(?:async\s+)?def|class)\s|@)")

# code that the compiler made for a pattern
matching_code_regex = lazy_compile_regex(
    r"(?!\s*_?{prefix}_(?:case_)?match_to_\d+(?:__)? = ).*\b_?{prefix}(?:_(?:case_)?match_(?!comp_\d)|_sentinel\b|\.typing\.NoReturn\b)"
    r"|\s*(?:(?:match|case) .*:|pass)$".format(prefix=reserved_prefix),
)

# the lines that tail recursion elimination puts around a tail call
tail_recursion_regex = lazy_compile_regex(r"\s*(?:try:|except \(?_coconut\.NameError|(?:if (?:not TYPE_CHECKING and )?)?_coconut_tre_|continue$|else:)")

tail_recursion_if_regex = lazy_compile_regex(r"\s*if (?:not TYPE_CHECKING and )?_coconut_tre_check")

if_regex = lazy_compile_regex(r"\s*if\b")

return_regex = lazy_compile_regex(r"\s*return\b")

# the start of other code that the compiler makes
compiler_block_regex = lazy_compile_regex(r"\s*(?:while\s|if (?:not )?TYPE_CHECKING:|return None$)")


def get_indent_width(line):
    """Get how many spaces the given line is indented by."""
    indent = line[:len(line) - len(line.lstrip(" \t"))]
    return len(indent.replace("\t", " " * tabideal))


# -----------------------------------------------------------------------------------------------------------------------
# TOKENS:
# -----------------------------------------------------------------------------------------------------------------------


class Tokens(object):
    """The tokens of some code: the text, kind, start, and end of each."""

    def __init__(self, code, string_origins={}):
        self.texts = []
        self.kinds = []
        self.starts = []
        self.ends = []
        for match in token_regex.finditer(code):
            self.add(match, string_origins)

    def add(self, match, string_origins):
        """Add the token that the given match of token_regex found."""
        text = match.group()
        group = match.lastgroup
        if group == "string":
            # (strings are identified by what they refer to, without their prefix, which can be compiled to a different one)
            text = text[text.index(strwrapper) + 1:-1]
            text = strwrapper + string_origins.get(text, text)
            kind = name_kind
        elif group == "name":
            kind = keyword_kind if text in keywords else weak_kind if text in weak_names else name_kind
        elif group == "op":
            kind = op_kind
        elif group == "number":
            kind = weak_kind
        else:
            renamed = renamed_regex.match(text)
            if (
                section_arg_regex.match(text)
                and (not self.texts or self.texts[-1] not in ("for", "lambda"))
                # (there's nothing before the '.' of '.attr' in the source)
                and not match.string.startswith(".", match.end())
            ):
                text, kind = ".", weak_kind
            elif renamed is None:
                kind = generated_kind
            else:
                text = renamed.group("name") or renamed.group("scoped_name")
                kind = weak_kind if text in weak_names else name_kind
        self.texts.append(text)
        self.kinds.append(kind)
        self.starts.append(match.start())
        self.ends.append(match.end())

    def __len__(self):
        return len(self.texts)

    def is_after_operand(self, i):
        """Whether the given token comes after the end of an operand (so if it's a bracket, it's for a call or an index, and if
        it's an operator, it's a binary one)."""
        return i > 0 and (self.kinds[i - 1] not in (op_kind, keyword_kind) or self.texts[i - 1] in close_chars)

    def is_same(self, i, other, j):
        """Whether the ith token of this code could be the jth token of the other code."""
        text = self.texts[i]
        return text == other.texts[j] and (
            text not in open_chars
            or self.is_after_operand(i) == other.is_after_operand(j)
            # (the index of an implicit partial like '.[0]')
            or i > 0 and j > 0 and self.texts[i - 1] == other.texts[j - 1] == "."
        )


class SourceTokens(Tokens):
    """The tokens of the lines of source that a statement is on, along with which of its lines each one is on."""

    def __init__(self, lines, string_origins={}, f_str_exprs={}):
        Tokens.__init__(self, "")
        self.line_inds = []
        # name or string -> the indices of the tokens that are it, in order
        self.inds_of = defaultdict(list)
        for line_ind, line in enumerate(lines):
            self.add_line(line, line_ind, string_origins, f_str_exprs)
        for i, kind in enumerate(self.kinds):
            if kind in (name_kind, weak_kind) or (
                self.texts[i] == "."
                and not self.is_after_operand(i)
                and self.kinds[i + 1:i + 2] != [name_kind]
            ):
                self.inds_of[self.texts[i]].append(i)
        self.body_start = self.find_body_start()

    def add_line(self, line, line_ind, string_origins, f_str_exprs):
        """Add the tokens of the given code, which is on the given line, including those of the expressions of the f-strings
        in it that are in f_str_exprs."""
        for match in token_regex.finditer(line):
            if match.lastgroup != "comment":
                self.add(match, string_origins)
                self.line_inds.append(line_ind)
                if match.lastgroup == "string":
                    # (in the compiled code, there's a comma between each of them, since they're arguments)
                    self.add_line(", ".join(f_str_exprs.get(self.texts[-1][len(strwrapper):], ())), line_ind, string_origins, f_str_exprs)

    def find_body_start(self):
        """Get the index of the first token of the body of the function that these tokens define, if they're a def with its body
        on the same line as the end of its header, or else 0."""
        depth = 0
        found_def = False
        for i, text in enumerate(self.texts):
            if text in open_chars:
                depth += 1
            elif text in close_chars:
                depth -= 1
            elif depth == 0:
                if text == "def":
                    found_def = True
                elif text == "=":
                    return i + 1 if found_def else 0
        return 0


# -----------------------------------------------------------------------------------------------------------------------
# SPLITTING:
# -----------------------------------------------------------------------------------------------------------------------


class SourceStatement(object):
    """A statement that spans several lines of source.

    lines are those lines, after preprocessing (so with their strings and comments replaced), string_origins says
    which string in the source each string that was compiled to a different one came from, and f_str_exprs has the
    expressions (also after preprocessing) of the f-strings in the source whose expressions are in the compiled code itself."""

    def __init__(self, lines, string_origins={}, f_str_exprs={}):
        self.source = SourceTokens(lines, string_origins, f_str_exprs)
        self.string_origins = string_origins

    def split_lines(self, code_lines):
        """Split each of the given lines of compiled code, which are all of the ones that this statement was compiled to, into
        parts that each came from one line of the source. Returns, for each, [(part, index of the line of the source), ...]."""
        indents = [len(line) - len(line.lstrip()) for line in code_lines]
        base_indent = min(indents)
        # for each line, [where each part starts, ...] and [the line of the source that it came from, ...], where that can also be
        #  unknown_line or enclosing_line for the first one
        all_starts = []
        all_line_inds = []
        class_indent = -1
        # whether this is a conditional expression that was compiled to an if for each of its branches but the last
        has_branches = False
        for i, line in enumerate(code_lines):
            starts, line_inds = [0], [0]
            if indents[i] <= class_indent:
                class_indent = -1
            # (the code that's generated for a data type stays on its first line)
            if class_indent < 0 or generated_method_regex.match(line):
                starts, line_inds = self.split_line(
                    line,
                    is_inner=indents[i] > base_indent or has_branches and return_regex.match(line) is not None,
                    is_last=i == len(code_lines) - 1,
                    is_tail_recursion=tail_recursion_regex.match(line) or i > 0 and tail_recursion_if_regex.match(code_lines[i - 1]),
                )
                if class_regex.match(line):
                    class_indent = indents[i]
                elif indents[i] == base_indent and self.source.texts[0] != "if" and if_regex.match(line):
                    has_branches = True
            all_starts.append(starts)
            all_line_inds.append(line_inds)
        self.find_unknown_starts(code_lines, indents, all_line_inds)

        split_lines = []
        for line, starts, line_inds in zip(code_lines, all_starts, all_line_inds):
            # (the start of a line can turn out to be from the same one as what comes after it)
            if len(starts) > 1 and line_inds[0] == line_inds[1]:
                starts.pop(1)
                line_inds.pop(1)
            split_lines.append([
                (line[start:end].rstrip(), line_ind)
                for start, end, line_ind in zip(starts, starts[1:] + [len(line)], line_inds)
            ])
        return split_lines

    def split_line(self, line, is_inner, is_last, is_tail_recursion):
        """Get where each part of the given line of compiled code starts, and which line of the source it came from.

        is_inner is whether it's in a block that the statement was compiled to, rather than being the statement itself, and
        is_tail_recursion whether it's code that tail recursion elimination adds, other than the arguments of the tail call."""
        if "#" in line or "\\\\" in line or early_passthrough_wrapper in line:
            # (comments that the compiler adds, like type: ignore, have to stay on the same line as what they're for, and there's
            #  no telling what's in code that's passed through)
            return [0], [0]
        tokens = CompiledTokens(line, self.string_origins)
        if not len(tokens) or '"' in tokens.texts or "'" in tokens.texts:
            return [0], [0]

        is_generated = generated_func_regex.match(line) is not None
        is_matching = not is_generated and matching_code_regex.match(line) is not None
        # (a statement starts on its first line, even if what it starts with is from another one, as in a pipeline, unless what
        #  it's compiled to is several statements, in which case each of those starts wherever what's in it came from)
        starts_on_first_line = is_matching or not is_generated and (
            not is_inner and (tokens.texts[0] != "if" or self.source.texts[0] == "if")
            or definition_regex.match(line) is not None
            or compiler_block_regex.match(line) is not None
        )
        is_whole = not is_inner and not is_generated
        # (only the code that checks a function's arguments comes from its header)
        is_from_header = not is_inner or is_matching or tokens.texts[0] == "assert"
        if is_tail_recursion:
            tokens.forget_targets()
        tokens.align_with(
            self.source,
            first_source_ind=0 if is_from_header else self.source.body_start,
            same_start=is_whole,
            same_end=is_whole or is_last,
        )
        start_line_ind = 0 if starts_on_first_line or is_tail_recursion else tokens.get_first_known_line()
        tokens.fill_in_unknown(start_line_ind or 0)
        starts, line_inds = tokens.split(start_line_ind or 0, only_if_can_raise=is_matching)
        if is_matching:
            line_inds[0] = enclosing_line
        elif is_tail_recursion or start_line_ind is None:
            line_inds[0] = unknown_line
        return starts, line_inds

    def find_unknown_starts(self, code_lines, indents, all_line_inds):
        """Work out where the starts of lines that didn't say where they came from probably came from."""
        # the functions that the compiler made for this statement that the current line is in: [(indentation, line of the source)]
        funcs = [(-1, 0)]
        for i, line in enumerate(code_lines):
            while indents[i] <= funcs[-1][0]:
                funcs.pop()
            if all_line_inds[i][0] == enclosing_line:
                all_line_inds[i][0] = funcs[-1][1]
            elif all_line_inds[i][0] == unknown_line:
                all_line_inds[i][0] = self.guess_line(i, indents, all_line_inds, default=funcs[-1][1])
            if generated_func_regex.match(line):
                funcs.append((indents[i], all_line_inds[i][0]))

    def guess_line(self, i, indents, all_line_inds, default):
        """Guess which line of the source the ith line of compiled code came from, given those of the lines around it: the first
        line in or after it that's known to have come from somewhere, or else the last one before it."""
        for j in range(i + 1, min(i + 1 + max_lines_to_look_at, len(indents))):
            if indents[j] < indents[i]:
                break
            if all_line_inds[j][0] >= 0:
                return all_line_inds[j][0]
        for j in range(i - 1, max(i - 1 - max_lines_to_look_at, -1), -1):
            if indents[j] <= indents[i]:
                return all_line_inds[j][0]
        return default


class CompiledTokens(Tokens):
    """The tokens of a line of compiled code, along with which line of the source each one came from."""

    def __init__(self, code, string_origins={}):
        Tokens.__init__(self, code, string_origins)
        num_tokens = len(self)
        # the index of the line of the source that each token came from (or None if that isn't known)
        self.line_inds = [None] * num_tokens
        # the index of the token of the source that each token is (or None if that isn't known)
        self.source_inds = [None] * num_tokens
        self.find_brackets()

    def find_brackets(self):
        """Find how many brackets each token is in, and what each bracket is for."""
        self.depths = []
        # the index of the bracket that each token is directly in (or None if it isn't in one)
        self.brackets = []
        # opening bracket -> closing bracket
        self.closes = {}
        opens = []
        for i, text in enumerate(self.texts):
            if text in close_chars and opens:
                self.closes[opens.pop()] = i
            self.depths.append(len(opens))
            self.brackets.append(opens[-1] if opens else None)
            if text in open_chars:
                opens.append(i)
        # (the names in the for clause that a lazy list gets from a comprehension's variables aren't from the source)
        for i, text in enumerate(self.texts):
            if text == "_coconut.next":
                in_clause = False
                for j in range(i + 2, self.closes.get(i + 1, 0)):
                    if self.depths[j] == self.depths[i] + 1 and self.texts[j] == "for":
                        in_clause = True
                    if in_clause and self.kinds[j] in (name_kind, keyword_kind):
                        self.kinds[j] = generated_kind

    def can_be_in_prefix(self, i):
        """Whether the given token, which didn't come from the source, can be between something that is_prefix is true for and
        the expression that it's part of."""
        kind = self.kinds[i]
        return (
            kind == generated_kind
            or kind == op_kind and self.texts[i] not in close_chars
            or kind == keyword_kind and self.texts[i] in prefix_keywords
        )

    def is_prefix(self, i):
        """Whether the given token, which didn't come from the source, starts the expression that comes after it."""
        kind = self.kinds[i]
        if kind == keyword_kind:
            return self.texts[i] in prefix_keywords
        elif kind == op_kind:
            return (self.texts[i] in open_chars or self.texts[i] in unary_ops) and not self.is_after_operand(i)
        else:
            return True

    # alignment

    def forget_targets(self):
        """Don't look for what this assigns to in the source."""
        for i, text in enumerate(self.texts):
            if text == "=":
                break
            if self.kinds[i] == name_kind:
                self.kinds[i] = generated_kind

    def get_source_inds(self, i):
        """Get the indices of the tokens of the source that are the same name, string, or constant as the ith token."""
        source_inds = self.source.inds_of.get(self.texts[i], ())
        if self.first_source_ind:
            source_inds = [j for j in source_inds if j >= self.first_source_ind]
        return source_inds

    def align_with(self, source, first_source_ind=0, same_start=True, same_end=True):
        """Find which line of the source each token came from. first_source_ind is the first token of the source that they can be,
        and same_start and same_end are whether the first and last ones are those of the source, if they're the same."""
        self.source = source
        self.first_source_ind = first_source_ind
        # whether each token of the source has been found
        self.found = [False] * len(source)

        # start with what the code starts and ends with, and the names and strings that are only on one line of the source
        if same_start:
            self.extend_from(-1, -1, 1)
        if same_end:
            self.extend_from(len(self), len(source), -1)
        ambiguous = []
        anchors = []
        for i, kind in enumerate(self.kinds):
            if self.line_inds[i] is None and kind in (name_kind, weak_kind):
                source_inds = self.get_source_inds(i)
                if not source_inds:
                    continue
                if kind == name_kind and source.line_inds[source_inds[0]] == source.line_inds[source_inds[-1]]:
                    self.line_inds[i] = source.line_inds[source_inds[0]]
                    if len(source_inds) == 1:
                        self.set_source(i, source_inds[0])
                        anchors.append(i)
                elif len(source_inds) <= max_ambiguous_tokens:
                    ambiguous.append(i)
        for i in anchors:
            self.extend_from_both_sides(i)

        # then find ones that are on several lines from what's around them, as long as there are more to find
        for _ in range(max_alignment_passes):
            ambiguous = [i for i in ambiguous if self.line_inds[i] is None]
            if not ambiguous or not self.align_ambiguous(ambiguous) and not self.align_in_order(ambiguous):
                break

        self.forget_closes()

    def set_source(self, i, source_ind):
        """Record that the given token is the given token of the source."""
        self.source_inds[i] = source_ind
        self.line_inds[i] = self.source.line_inds[source_ind]
        self.found[source_ind] = True

    def extend_from_both_sides(self, i):
        """Find the tokens before and after the given one that are also before and after it in the source."""
        self.extend_from(i, self.source_inds[i], -1)
        self.extend_from(i, self.source_inds[i], 1)

    def extend_from(self, i, j, step):
        """Find the tokens after (or before, depending on step) the ith one that are also after the jth one of the source."""
        source = self.source
        while True:
            next_i, next_j = i + step, j + step
            if not (0 <= next_i < len(self) and self.first_source_ind <= next_j < len(source)):
                return
            if not self.is_same(next_i, source, next_j):
                if not 0 <= j < len(source):
                    return
                # look for the next name on the same line of the source, since the compiler changes what's around names
                #  (including to a comma, for the arguments of a partial application)
                is_partial = step == 1 and source.texts[next_j] == "$"
                while 0 <= next_i < len(self) and (
                    self.kinds[next_i] == generated_kind
                    or self.texts[next_i] == "lambda"
                    or self.kinds[next_i] == op_kind and (is_partial or self.texts[next_i] != ",")
                ):
                    next_i += step
                while 0 <= next_j < len(source) and source.kinds[next_j] == op_kind and source.texts[next_j] != ",":
                    next_j += step
                if not (
                    0 <= next_i < len(self) and 0 <= next_j < len(source)
                    and self.is_same(next_i, source, next_j)
                    and source.line_inds[next_j] == source.line_inds[j]
                ):
                    return
            if (
                self.source_inds[next_i] is not None
                or self.line_inds[next_i] not in (None, source.line_inds[next_j])
                or self.found[next_j] and 0 <= j < len(source) and source.line_inds[next_j] != source.line_inds[j]
            ):
                return
            i, j = next_i, next_j
            self.set_source(i, j)

    def get_call_end(self, i):
        """Get the index of the end of the call of the given token (or the token itself, if it isn't being called)."""
        i += 1
        while i < len(self) and self.texts[i] in close_chars:
            i += 1
        return self.closes.get(i, i - 1)

    def get_head(self, i):
        """Get the index of the function that the given token is in the arguments of (or None if there isn't one)."""
        bracket = self.brackets[i]
        if bracket is None or not self.is_after_operand(bracket):
            return None
        i = bracket - 1
        while i > 0 and self.texts[i] in close_chars:
            i -= 1
        return i

    def count_same_around(self, i, j):
        """Get how many names and constants next to the ith token are also next to the jth one of the source."""
        source = self.source
        num_same = 0
        for step in (-1, 1):
            for dist in range(1, max_context_tokens + 1):
                next_i, next_j = i + step * dist, j + step * dist
                if not (
                    0 <= next_i < len(self) and 0 <= next_j < len(source)
                    and self.is_same(next_i, source, next_j)
                ):
                    break
                if self.kinds[next_i] != op_kind:
                    num_same += 1
        return num_same

    def align_ambiguous(self, ambiguous):
        """Find where the given tokens, which are all in several places in the source, came from, where what's around them or
        where the others came from settles it. Returns whether any were found."""
        source = self.source
        found_any = False
        num_ambiguous = defaultdict(int)
        for i in ambiguous:
            num_ambiguous[self.texts[i]] += 1

        # the closest name after each of the ambiguous tokens that's known to have come from somewhere
        next_known = {}
        next_i = None
        ambiguous_inds = set(ambiguous)
        for i in range(len(self) - 1, -1, -1):
            if i in ambiguous_inds:
                next_known[i] = next_i
            elif self.kinds[i] == name_kind and self.line_inds[i] is not None:
                next_i = i

        prev_i = prev_known = 0
        for i in ambiguous:
            if self.line_inds[i] is not None:
                continue
            while prev_i < i:
                if self.kinds[prev_i] == name_kind and self.line_inds[prev_i] is not None:
                    prev_known = prev_i
                prev_i += 1
            source_inds = self.get_source_inds(i)
            candidates = [j for j in source_inds if not self.found[j]]
            if not candidates:
                continue
            line_inds = set(source.line_inds[j] for j in candidates)
            line_ind = None

            # (the same thing next to it)
            nums_same = [(self.count_same_around(i, j), source.line_inds[j]) for j in source_inds]
            most_same = max(nums_same)[0]
            if most_same:
                most_same_line_inds = set(possible_ind for num_same, possible_ind in nums_same if num_same == most_same)
                if len(most_same_line_inds) == 1 and most_same_line_inds <= line_inds:
                    line_ind, = most_same_line_inds
            # (the line of the function it's an argument to)
            if line_ind is None:
                head = self.get_head(i)
                if head is not None and self.line_inds[head] in line_inds:
                    line_ind = self.line_inds[head]
            if line_ind is None and self.kinds[i] == name_kind:
                # (between the lines of what's around it, except that a pipeline, which comes out in reverse, can start with
                #  its last function no matter what's before it)
                next_i = next_known[i]
                if next_i is not None and (self.depths[prev_known] or self.get_scope_end(i) < next_i):
                    low, high = sorted((self.line_inds[prev_known] or 0, self.line_inds[next_i]))
                    between = [possible_ind for possible_ind in line_inds if low <= possible_ind <= high]
                    if len(between) == 1:
                        line_ind, = between
                # (the only one left)
                if line_ind is None and len(line_inds) == 1 and num_ambiguous[self.texts[i]] <= len(candidates):
                    line_ind, = line_inds

            if line_ind is not None:
                found_any = True
                num_ambiguous[self.texts[i]] -= 1
                self.line_inds[i] = line_ind
                on_line = [j for j in candidates if source.line_inds[j] == line_ind]
                if len(on_line) == 1:
                    self.set_source(i, on_line[0])
                    self.extend_from_both_sides(i)
                else:
                    self.found[on_line[0]] = True
        return found_any

    def get_scope_end(self, i):
        """Get the index of the end of the call of the given token, if it's being called, or else of the one that it's an argument
        to, if it's to a function from the source."""
        call_end = self.get_call_end(i)
        if call_end > i and self.texts[call_end] in close_chars:
            return call_end
        head = self.get_head(i)
        if head is not None and self.kinds[head] == name_kind:
            return self.closes.get(self.brackets[i], i)
        return i

    def align_in_order(self, ambiguous):
        """Find where some of the given tokens came from by assuming that the ones that are the same are in the same order as in
        the source, or in the reverse order for the functions of a pipeline, each of which is called on what calling the one
        before it returns. Returns whether any were found."""
        source = self.source
        inds_of = defaultdict(list)
        for i in ambiguous:
            if self.kinds[i] == name_kind:
                inds_of[self.texts[i]].append(i)
        for i in ambiguous:
            inds = inds_of.pop(self.texts[i], None)
            if inds is None:
                continue
            candidates = [j for j in self.get_source_inds(i) if not self.found[j]]
            if len(candidates) != len(inds):
                continue
            nested = [self.get_scope_end(ind) > next_ind for ind, next_ind in zip(inds, inds[1:])]
            if any(nested):
                # (which way it goes depends on where what the innermost one is called on is)
                arg_line_ind = None
                for arg in range(inds[-1] + 1, self.get_scope_end(inds[-1])):
                    if self.kinds[arg] == name_kind and self.line_inds[arg] is not None:
                        arg_line_ind = self.line_inds[arg]
                if arg_line_ind is None or not all(nested):
                    continue
                elif arg_line_ind <= source.line_inds[candidates[0]]:
                    candidates.reverse()
                elif arg_line_ind < source.line_inds[candidates[-1]]:
                    continue
            for ind, j in zip(inds, candidates):
                self.set_source(ind, j)
            for ind in inds:
                self.extend_from_both_sides(ind)
            return True
        return False

    def forget_closes(self):
        """Have closing brackets go with what's in them, rather than with the line of the source that they're on, except where
        what's after them there, as in ').method()', is also what's after them in the compiled code."""
        for i in range(len(self) - 1, -1, -1):
            if self.texts[i] in close_chars and self.source_inds[i] is not None:
                next_source_ind = self.source_inds[i + 1] if i + 1 < len(self) else None
                if (
                    next_source_ind != self.source_inds[i] + 1
                    or self.line_inds[i + 1] != self.line_inds[i]
                    or self.texts[i + 1] in (",", ":")
                ):
                    self.source_inds[i] = self.line_inds[i] = None

    def get_first_known_line(self):
        """Get the line of the source that the first name that's known to have come from one did (or None if there isn't one)."""
        for kind, line_ind in zip(self.kinds, self.line_inds):
            if kind == name_kind and line_ind is not None:
                return line_ind
        return None

    def fill_in_unknown(self, start_line_ind):
        """Have the tokens that aren't known to have come from anywhere go with the ones around them, where start_line_ind is the
        line that what they're the tokens of starts on."""
        prev_line_ind = start_line_ind
        i = 0
        while i < len(self):
            if self.line_inds[i] is not None:
                prev_line_ind = self.line_inds[i]
                i += 1
                continue
            end = i
            while end < len(self) and self.line_inds[end] is None:
                end += 1
            # (what's before the start of the expression that the next known token is in goes with the previous one)
            next_start = end
            if end < len(self) and self.line_inds[end] != prev_line_ind:
                while next_start > i and self.can_be_in_prefix(next_start - 1):
                    next_start -= 1
                while next_start < end and not self.is_prefix(next_start):
                    next_start += 1
            for j in range(i, end):
                self.line_inds[j] = prev_line_ind if j < next_start else self.line_inds[end]
            i = end

    # splitting

    def get_runs(self):
        """Get [(start, end, line of the source), ...] for each group of tokens in a row that came from the same line."""
        runs = []
        for i, line_ind in enumerate(self.line_inds):
            if runs and runs[-1][2] == line_ind:
                runs[-1][1] = i + 1
            else:
                runs.append([i, i + 1, line_ind])
        return runs

    def is_worth_splitting(self, start, end, only_if_can_raise):
        """Whether the tokens from start to end should get a line of their own."""
        for i in range(start, end):
            text = self.texts[i]
            if self.kinds[i] != op_kind:
                if self.kinds[i] == keyword_kind:
                    return True
                if not only_if_can_raise:
                    return True
            elif text in open_chars:
                if self.is_after_operand(i):
                    return True
            elif text not in close_chars and text not in non_raising_ops and (self.is_after_operand(i) or text not in ("*", "**", "/")):
                return True
        return False

    def get_split_point(self, start, end):
        """Get the first token from start to end that there can be a newline before (or None if there isn't one)."""
        if self.depths[start] > 0 or start > 0 and self.texts[start] in close_chars:
            return start
        for i in range(start, end - 1):
            if self.depths[i] > 0:
                break
            if self.texts[i] in open_chars and not self.is_after_operand(i):
                close = self.closes.get(i)
                # (calling something in parentheses is on the line of the parenthesis)
                if close is None or close - i > 2 or not (
                    close + 1 < len(self) and (self.texts[close + 1] in open_chars or self.texts[close + 1] == ".")
                ):
                    return i + 1
        return None

    def split(self, start_line_ind, only_if_can_raise):
        """Get ([where each part that these tokens should be split into starts, ...], [which line each came from, ...])."""
        starts = [0]
        line_inds = [start_line_ind]
        line_ind = start_line_ind
        for start, end, run_line_ind in self.get_runs():
            if run_line_ind == line_ind:
                continue
            split_point = self.get_split_point(start, end)
            if split_point is None:
                line_ind = run_line_ind
            elif self.is_worth_splitting(split_point, end, only_if_can_raise or run_line_ind < line_ind):
                line_ind = run_line_ind
                starts.append(self.starts[split_point])
                line_inds.append(line_ind)
        return starts, line_inds

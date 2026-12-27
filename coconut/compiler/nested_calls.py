#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Splits nested calls to built-ins into several statements that type checkers can check faster.

A pipeline like xs |> map$(f) |> filter$(g) |> list compiles to nested calls, list(filter(g, map(f, xs))). To find the right
overload and type parameters for each of those, type checkers check its arguments several times, so the calls in the middle
get checked exponentially many times unless the type checker remembers what they are. MyPy forgets that each time it checks
a lambda, and Pyright while it's working out the types of names in a loop that depend on each other. So where that would take
too long, type checkers get shown each call as a statement of its own instead, for them to check only once:

    _coconut_stage_0 = map(f, xs)
    _coconut_stage_1 = filter(g, _coconut_stage_0)
    ys = list(_coconut_stage_1)

In a loop, Pyright can miss errors in those, or give errors for them that aren't there, if ys is also in the rest of the loop,
since it then has to check them before it knows what the type of ys is. So in a loop, it gets shown the nested calls too (other
than the outermost one, which doesn't get split off), for it to only look for errors in those. That's quick, since it works out
the type of ys from the statements that don't have any nested calls in them.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re

from coconut.constants import (
    open_chars,
    close_chars,
    strwrapper,
    unwrapper,
    openindent,
    closeindent,
    reserved_prefix,
    max_nested_call_checks,
    max_nested_call_checks_in_loop,
)
from coconut.compiler.util import (
    find_at_top_level,
    lazy_compile_regex,
    has_assignment_expr,
    has_none_aware_temp_var,
    split_at_top_level,
    split_tail_expr,
    strip_enclosing_parens,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# about how many times MyPy checks what the built-in functions that pipelines get made of are called with, normally and when
#  they're also given a lambda (only these get split up, since what type they return doesn't depend on what type it's expected
#  to be in what they're an argument of, other than through an Iterable, which doesn't make a difference)
builtin_check_counts = {
    "all": (2, 2),
    "any": (2, 2),
    "collectby": (3, 4),
    "cycle": (2, 2),
    "dict": (3, 3),
    "dropwhile": (4, 10),
    "enumerate": (2, 2),
    "filter": (4, 10),
    "flatten": (9, 9),
    "fmap": (30, 160),
    "frozenset": (3, 3),
    "groupsof": (8, 8),
    "len": (2, 2),
    "list": (3, 3),
    "map": (4, 4),
    "mapreduce": (4, 5),
    "max": (6, 10),
    "min": (6, 10),
    "process_map": (4, 4),
    "reduce": (6, 9),
    "reiterable": (2, 2),
    "reversed": (10, 10),
    "scan": (3, 4),
    "set": (3, 3),
    "sorted": (3, 4),
    "starmap": (20, 45),
    "sum": (8, 8),
    "takewhile": (4, 10),
    "thread_map": (4, 4),
    "tuple": (2, 2),
    "windowsof": (8, 8),
    "zip": (7, 14),
    "_coconut_iter_getitem": (10, 10),
}
other_check_counts = (2, 3)

name_regex = lazy_compile_regex(r"[\w.]+\Z", re.U)
join_regex = lazy_compile_regex(strwrapper + r"\d+" + unwrapper + r"\.join\Z")
method_regex = lazy_compile_regex(r"\.[^\W\d]\w*\Z", re.U)
arg_start_regex = lazy_compile_regex(r"\s*(?:[^\W\d]\w*\s*=(?!=)\s*)?", re.U)
lambda_regex = lazy_compile_regex(r"\blambda\b")
lambda_part_regex = lazy_compile_regex(r"[()\[\]{}]|\blambda\b|:(?!=)")
# what can't be evaluated anywhere else, or shouldn't be shown to type checkers twice
unsplittable_regex = lazy_compile_regex(r"\b(?:await|yield)\b")
# (including the start of a for loop, whose targets also get assigned to)
targets_regex_str = r"[^\W\d]\w*(?:\s*,\s*[^\W\d]\w*)*"
statement_regex = lazy_compile_regex(
    r"(?P<before>return\s+|(?P<targets>" + targets_regex_str + r")(?:(?P<annotation>\s*:[^=]*)?\s*=(?!=)|\s*(?:[-+*/%@&|^]|//|\*\*|<<|>>)=)\s*|)(?P<expr>.*)\Z",
    re.U | re.S,
)
for_regex = lazy_compile_regex(r"(?:async\s+)?for\s+(?P<targets>.*?)\s+in\b(?P<expr>.*)\Z", re.U | re.S)
# what makes some of an expression only get evaluated sometimes, or more than once
conditional_regex = lazy_compile_regex(r"[()\[\]{}]|\b(?:if|else|and|or|lambda|for)\b")
before_paren_regex = lazy_compile_regex("(?:" + strwrapper + r"\d+" + unwrapper + r")?[\w.]*\Z", re.U)
next_call_regex = lazy_compile_regex(r"(?:\.[^\W\d]\w*)?\(", re.U)
open_regex = lazy_compile_regex(r"[(\[{]")
tail_call_func = reserved_prefix + "_tail_call_of"
lambda_func_start = reserved_prefix + "_lambda_"
word_regex = lazy_compile_regex(r"(?<![\w.])[^\W\d]\w*", re.U)

# -----------------------------------------------------------------------------------------------------------------------
# CLASSES:
# -----------------------------------------------------------------------------------------------------------------------


class NestedCall(object):
    """A call in compiled code (or any other expression with calls in it). Its parts are the code in it, where the calls in its
    arguments (or that it's a method of the result of) are other NestedCalls, which can be split off if can_split_args;
    is_known is whether it can be split off from what it's in, and num_checks is about how many times what's innermost in it
    gets checked. If is_assignment_expr, it isn't a call, but an argument that has an assignment expression in it."""

    def __init__(self, parts, is_known, can_split_args, check_count, is_assignment_expr=False):
        self.parts = parts
        self.is_known = is_known
        self.can_split_args = can_split_args
        self.is_assignment_expr = is_assignment_expr
        self.num_checks = check_count * max([1] + [call.num_checks for call in self.nested_calls()])

    def without_assignment_exprs(self, get_name, statements):
        """Get the code of the call with the arguments in it that have assignment expressions, which Pyright takes much longer
        to check in nested calls (see Compiler.show_none_aware), split off, whose assignments get added to statements."""
        out = []
        for part in self.parts:
            if isinstance(part, NestedCall):
                part = part.without_assignment_exprs(get_name, statements)
            out.append(part)
        code = "".join(out)
        if self.is_assignment_expr:
            name = get_name()
            statements.append(name + " = " + code)
            return name
        return code

    def nested_calls(self):
        """Get the calls that are directly in the call."""
        return [part for part in self.parts if isinstance(part, NestedCall)]

    def split_off_calls(self):
        """Get the outermost calls in the call that get split off."""
        out = []
        for call in self.nested_calls():
            out += [call] if self.can_split_args and call.is_known else call.split_off_calls()
        return out

    def split(self, get_name, statements):
        """Get the code of the call with the calls in it split off, whose assignments get added to statements."""
        out = []
        for part in self.parts:
            if isinstance(part, NestedCall):
                part_code = part.split(get_name, statements)
                if self.can_split_args and part.is_known:
                    name = get_name()
                    statements.append(name + " = " + part_code)
                    part_code = name
                part = part_code
            out.append(part)
        return "".join(out)


# -----------------------------------------------------------------------------------------------------------------------
# FUNCTIONS:
# -----------------------------------------------------------------------------------------------------------------------


def split_items(code):
    """Split the given compiled code at its commas, other than the ones in brackets and between the parameters of lambdas."""
    items = []
    is_in_params = False
    for item in split_at_top_level(code, ",")[0]:
        if is_in_params:
            items[-1] += "," + item
        else:
            items.append(item)
        tokens = [match.group() for match in find_at_top_level(lambda_part_regex, items[-1]) or ()]
        is_in_params = tokens.count("lambda") > tokens.count(":")
    return items


def parse_nested_call(code):
    """Get the NestedCall for the given compiled code if that's what all of it is, or None otherwise."""
    call_code = strip_enclosing_parens(code)
    if not call_code.endswith(")"):
        return None
    # find where the arguments start
    depth = 0
    for args_start in range(len(call_code) - 1, -1, -1):
        if call_code[args_start] in close_chars:
            depth += 1
        elif call_code[args_start] in open_chars:
            depth -= 1
            if not depth:
                break
    func = call_code[:args_start]

    # (piping into a function puts it in parentheses, and tail calls give it to _coconut_tail_call_of)
    func_name = strip_enclosing_parens(func[len(tail_call_func):] if func.startswith(tail_call_func + "(") else func)
    if name_regex.match(func_name) is not None:
        func_parts, is_known = [func], func_name in builtin_check_counts
        can_split_args, check_counts = is_known, builtin_check_counts.get(func_name, other_check_counts)
    elif join_regex.match(func_name) is not None:
        func_parts, is_known, can_split_args, check_counts = [func], True, True, other_check_counts
    else:
        # (a method of the result of another call, whose arguments we don't look at)
        method_match = method_regex.search(func)
        obj_call = parse_nested_call(func[:method_match.start()]) if method_match is not None else None
        if obj_call is None:
            return None
        return NestedCall([obj_call, call_code[method_match.start():]], is_known=True, can_split_args=True, check_count=1)

    parts = func_parts + ["("]
    args = split_items(call_code[args_start + 1:-1])
    for i, arg in enumerate(args):
        arg_start = arg_start_regex.match(arg).end()
        call = parse_nested_calls(arg[arg_start:])
        if call is None and has_none_aware_temp_var(arg):
            call = NestedCall([arg[arg_start:]], is_known=False, can_split_args=False, check_count=1, is_assignment_expr=True)
        parts += [", " if i else "", arg[:arg_start].lstrip(), arg[arg_start:] if call is None else call]
    parts.append(")")
    has_lambda = any(not isinstance(part, NestedCall) and lambda_regex.search(part) is not None for part in parts)
    return NestedCall(parts, is_known, can_split_args, check_counts[has_lambda])


def parse_nested_calls(code):
    """Get the NestedCall for all of the calls in the given compiled expression that always get evaluated exactly once, or None if
    there aren't any."""
    call = parse_nested_call(code)
    if call is not None:
        return call
    # (None if it's only part of an expression)
    if find_at_top_level(conditional_regex, code) != []:
        return None
    parts, start = [], 0
    while True:
        open_match = open_regex.search(code, start)
        if open_match is None:
            break
        open_ind = open_match.start()
        call_start, call_end = open_ind, end_of_brackets(code, open_ind)
        if code[open_ind] == "(":
            call_start = before_paren_regex.search(code, start, open_ind).start()
            while True:
                next_match = next_call_regex.match(code, call_end)
                if next_match is None:
                    break
                call_end = end_of_brackets(code, next_match.end() - 1)
            call_code = code[call_start:call_end]
            # (this isn't a call if it's in parentheses, which it then has to stay in)
            call = parse_nested_call(call_code) if strip_enclosing_parens(call_code) == call_code else None
        else:
            call = None
        # (what's in any other parentheses or brackets)
        if call is None:
            call_start, call_end = open_ind + 1, end_of_brackets(code, open_ind) - 1
            call = parse_nested_calls(code[call_start:call_end])
        parts += [code[start:call_start], code[call_start:call_end] if call is None else call]
        start = call_end if call_end > open_ind + 1 else open_ind + 1
        if call_start == open_ind + 1:
            # (the closing bracket)
            parts.append(code[start])
            start += 1
    if not any(isinstance(part, NestedCall) for part in parts):
        return None
    return NestedCall(parts + [code[start:]], is_known=False, can_split_args=False, check_count=1)


def end_of_brackets(code, open_ind):
    """Get the index after the bracket that closes the one at open_ind."""
    return split_at_top_level(code, "", start=open_ind + 1, stop_at=close_chars)[1] + 1


def get_assigned(line):
    """Get the names that the given line of compiled code assigns to, and those that it uses to get what to assign to them."""
    match = for_regex.match(line) or statement_regex.match(line)
    if match is None or not match.group("targets"):
        return (), ()
    return word_regex.findall(match.group("targets")), word_regex.findall(match.group("expr"))


def split_nested_calls(line, uses_in_loop, in_block, for_mypy, get_name, pyright_ignore, comments):
    """Get the lines of code to show type checkers instead of the given line of compiled code, without its indentation and line
    number, or None if they can check it as it is, where an openindent or closeindent can come before a line. uses_in_loop is
    what each name that's assigned to in the loop that it's in, if it's in one in the same function, gets its values from (see
    get_assigned), in_block is whether it's in any block at all, get_name gets the name of a new variable, pyright_ignore is a
    comment that keeps Pyright from reporting errors on a line, and comments are the ones that are at the end of the line.

    for_mypy is whether to do what helps MyPy the most, which is to split up nested calls outside of loops too (which only helps
    MyPy, since Pyright takes longer to check code that it knows never runs, like the original line then, than other code), and
    to not show it any nested calls."""
    if line.count("(") < 3 or unsplittable_regex.search(line) is not None or has_assignment_expr(line):
        return None
    statement_match = statement_regex.match(line)
    before, targets, expr = statement_match.group("before", "targets", "expr")
    if not before and not in_block:
        return None
    is_in_cycle = is_from_itself(targets, expr, uses_in_loop)
    if not is_in_cycle and not for_mypy:
        return None
    max_checks = max_nested_call_checks_in_loop if is_in_cycle else max_nested_call_checks

    def split(expr):
        """Get the lines of code for just the given expression, or None if it doesn't have to be split."""
        items = split_items(expr)
        # (anything else that isn't an assignment or a return could be the start of a block or another kind of statement)
        if not before and (len(items) > 1 or parse_nested_call(expr) is None):
            return None
        # (this shows MyPy more than one type for a variable that it takes the type of from the first thing that it's assigned to)
        if before and len(items) == 1 and not statement_match.group("annotation") and not comments and not (for_mypy and targets):
            op, operands = split_tail_expr(expr)
            if op == "if":
                if_true, condition, if_false = operands
                true_lines, false_lines = split(if_true), split(if_false)
                if true_lines is None and false_lines is None:
                    return None
                return (
                    ["if " + condition + ":", openindent] + (true_lines or [before + if_true])
                    + [closeindent, "else:", openindent] + (false_lines or [before + if_false]) + [closeindent]
                )
        calls = [parse_nested_calls(item.strip()) for item in items]
        if not any(call is not None and call.num_checks > max_checks for call in calls):
            return None
        checks, statements, new_items = [], [], []
        for item, call in zip(items, calls):
            if call is None:
                new_items.append(item.strip())
                continue
            if not for_mypy:
                for split_call in call.split_off_calls():
                    if split_call.nested_calls():
                        check = split_call.without_assignment_exprs(get_name, checks)
                        checks.append(get_name() + " = " + check)
            new_items.append(call.split(get_name, statements))
        if not statements:
            return None
        if checks:
            statements = checks + [statement + pyright_ignore for statement in statements]
        return statements + [before + ", ".join(new_items) + comments]

    return split(expr)


def is_from_itself(targets, expr, uses_in_loop):
    """Whether what the given targets are assigned to in a loop, which is the given expression, depends on what they were assigned
    to the last time that the loop ran, given what each name in the loop gets its values from."""
    if not targets or uses_in_loop is None:
        return False
    targets = set(word_regex.findall(targets))
    seen = set()
    to_check = word_regex.findall(expr)
    while to_check:
        name = to_check.pop()
        # (the functions that statement lambdas compile to could use any of them)
        if name in targets or name.startswith(lambda_func_start):
            return True
        if name not in seen:
            seen.add(name)
            to_check += uses_in_loop.get(name, ())
    return False

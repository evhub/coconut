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
    max_nested_call_checks,
    max_nested_call_checks_in_loop,
)
from coconut.compiler.util import (
    lazy_compile_regex,
    has_assignment_expr,
    split_at_top_level,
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

# a function that's a name, which calls that are piped into put in parentheses and tail calls give to _coconut_tail_call_of
name_func_regex = lazy_compile_regex(r"(?:_coconut_tail_call_of)?\((?P<paren>[\w.]+)\)\Z|(?P<name>[\w.]+)\Z", re.U)
join_func_regex = lazy_compile_regex(r"(?:_coconut_tail_call_of)?\(?" + strwrapper + r"\d+" + unwrapper + r"\.join\)?\Z")
method_regex = lazy_compile_regex(r"\.[^\W\d]\w*\Z", re.U)
arg_start_regex = lazy_compile_regex(r"\s*(?:[^\W\d]\w*\s*=(?!=)\s*)?", re.U)
lambda_regex = lazy_compile_regex(r"\blambda\b")
# what can't be evaluated anywhere else, or shouldn't be shown to type checkers twice
unsplittable_regex = lazy_compile_regex(r"\b(?:await|yield)\b")
statement_regex = lazy_compile_regex(
    r"(?P<before>return\s+|(?P<targets>[^\W\d]\w*(?:\s*,\s*[^\W\d]\w*)*)(?:\s*:[^=]*)?\s*=(?!=)\s*|)(?P<expr>[\w(" + strwrapper + r"].*[)])\s*\Z",
    re.U | re.S,
)
word_regex = lazy_compile_regex(r"(?<![\w.])[^\W\d]\w*", re.U)

# -----------------------------------------------------------------------------------------------------------------------
# CLASSES:
# -----------------------------------------------------------------------------------------------------------------------


class NestedCall(object):
    """A call in compiled code. Its parts are the code in it, where the calls in its arguments (or that it's a method of the
    result of) are other NestedCalls if they can be split off if can_split_args; is_known is whether it can be split off from
    what it's in, and num_checks is about how many times what's innermost in it gets checked."""

    def __init__(self, parts, is_known, can_split_args, check_count):
        self.parts = parts
        self.is_known = is_known
        self.can_split_args = can_split_args
        self.num_checks = check_count * max([1] + [call.num_checks for call in self.nested_calls()])

    def code(self):
        """Get the code of the call."""
        return "".join(part.code() if isinstance(part, NestedCall) else part for part in self.parts)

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

    name_match = name_func_regex.match(func)
    if name_match is not None:
        name = name_match.group("paren") or name_match.group("name")
        func_parts, is_known = [func], name in builtin_check_counts
        can_split_args, check_counts = is_known, builtin_check_counts.get(name, other_check_counts)
    elif join_func_regex.match(func) is not None:
        func_parts, is_known, can_split_args, check_counts = [func], True, True, other_check_counts
    else:
        # (a method of the result of another call, whose arguments we don't look at)
        method_match = method_regex.search(func)
        obj_call = parse_nested_call(func[:method_match.start()]) if method_match is not None else None
        if obj_call is None:
            return None
        return NestedCall([obj_call, call_code[method_match.start():]], is_known=True, can_split_args=True, check_count=1)

    parts = func_parts + ["("]
    args = split_at_top_level(call_code[args_start + 1:-1], ",")[0]
    for i, arg in enumerate(args):
        arg_start = arg_start_regex.match(arg).end()
        call = parse_nested_call(arg[arg_start:])
        parts += [", " if i else "", arg[:arg_start].lstrip(), arg[arg_start:] if call is None else call]
    parts.append(")")
    has_lambda = any(not isinstance(part, NestedCall) and lambda_regex.search(part) is not None for part in parts)
    return NestedCall(parts, is_known, can_split_args, check_counts[has_lambda])


def split_nested_calls(line, in_loop, in_block, for_mypy, get_name, pyright_ignore):
    """Get the lines of code to show type checkers instead of the given line of compiled code, without its indentation and line
    number, or None if they can check it as it is. in_loop and in_block are whether it's in a loop in the same function, and
    whether it's in any block at all, get_name gets the name of a new variable, and pyright_ignore is a comment that keeps
    Pyright from reporting errors on a line.

    for_mypy is whether to do what helps MyPy the most, which is to split up nested calls outside of loops too (which only helps
    MyPy, since Pyright takes longer to check code that it knows never runs, like the original line then, than other code), and
    to not show it any nested calls."""
    if line.count("(") < 3 or unsplittable_regex.search(line) is not None or has_assignment_expr(line):
        return None
    statement_match = statement_regex.match(line)
    if statement_match is None:
        return None
    before, expr = statement_match.group("before"), statement_match.group("expr")
    if not before and not in_block:
        return None
    names = set(word_regex.findall(statement_match.group("targets") or ""))
    is_in_cycle = in_loop and not names.isdisjoint(word_regex.findall(expr))
    if not is_in_cycle and not for_mypy:
        return None
    max_checks = max_nested_call_checks_in_loop if is_in_cycle else max_nested_call_checks

    items = split_at_top_level(expr, ",")[0]
    calls = [parse_nested_call(item.strip()) for item in items]
    if not any(call is not None and call.num_checks > max_checks for call in calls):
        return None
    checks, statements, new_items = [], [], []
    for item, call in zip(items, calls):
        if call is None:
            new_items.append(item.strip())
            continue
        if not for_mypy:
            checks += [get_name() + " = " + split_call.code() for split_call in call.split_off_calls() if split_call.nested_calls()]
        new_items.append(call.split(get_name, statements))
    if not statements:
        return None
    if checks:
        statements = checks + [statement + pyright_ignore for statement in statements]
    return statements + [before + ", ".join(new_items)]

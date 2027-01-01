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

MyPy gets those as the parts of a generator expression, which can go anywhere that a call can, such as in a lambda:

    ys = list((filter(g, _coconut_stage_0) for _coconut_stage_0 in (map(f, xs),)).__next__())

Pyright only needs any of this in a loop, where that would still take it exponentially long. So in a loop, if ys is also used in the
rest of it, type checkers get the statements, before the one that the calls are in. Pyright can miss errors in those, or give errors
for them that aren't there, since it has to check them before it knows what the type of ys is. So it gets shown the nested calls too
(other than the outermost one, which doesn't get split off), for it to only look for errors in those. That's quick, since it works
out the type of ys from the statements that don't have any nested calls in them.

MyPy also checks what a method of a union is called with once for each type in the union, so for methods called on a union with a lot
of types in lambdas in each other, as in x.bind(a => y.bind(b => z.bind(...))), that multiplies. It doesn't do that where what's
called isn't the attribute itself, so it gets shown:

    (x.bind,)[0](a => y.bind(b => z.bind(...)))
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
    lambda_func_start,
    max_match_nesting,
    max_nested_call_checks,
    max_nested_call_checks_in_loop,
    max_nested_method_calls,
)
from coconut.compiler.util import (
    lazy_compile_regex,
    assignment_expr_target_regex,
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
    # (which only gets checked this much in a loop, but see NestedCallSplitter.split_in_statements)
    "_coconut_update": (4, 4),
}
other_check_counts = (2, 3)

name_regex_str = r"[^\W\d]\w*"
str_regex_str = strwrapper + r"\d+" + unwrapper

token_regex = lazy_compile_regex(
    r"(?<![\w.])(?:lambda|if|else|and|or|for)\b"
    + r"|(?P<func>(?:" + str_regex_str + r")?(?<!\w)[\w.]*)\("
    + r"|(?P<assign>:=|(?:<<|>>|(?<![=!<>]))=(?!=)|:)"
    + r"|[)\[\]{},]",
)
# what's in any code where we would split off one of those from another (which is much faster to look for than parsing it is)
two_builtins_regex = lazy_compile_regex(r".*?".join([r"(?<![\w.])(?:" + "|".join(sorted(builtin_check_counts)) + r")\)?[(,]"] * 2), re.S)
func_name_regex = lazy_compile_regex(r"[\w.]+\Z")
join_regex = lazy_compile_regex(str_regex_str + r"\.join\Z")
item_start_regex = lazy_compile_regex(r"\s*\*{0,2}\s*")
tail_call_func = reserved_prefix + "_tail_call_of"
update_func = reserved_prefix + "_update"

# what can't be evaluated anywhere else, or shouldn't be shown to type checkers twice
unsplittable_regex = lazy_compile_regex(r"\b(?:await|yield)\b")
# lines that nothing can go before, or where that wouldn't always be right before the calls get evaluated
no_stages_before_regex = lazy_compile_regex(r"(?:while|elif|else|try|except|finally|def|class|async\s+def|match|case)\b|@|.*;", re.S)
header_regex = lazy_compile_regex(r"(?:async\s+)?(?:for|if|with)\b")

# what comes before the expressions in a statement, including what it assigns to if that's something that Pyright can know more
#  about the type of than how it's declared, which is a name, or an attribute or an item with a constant index of one
target_regex_str = r"\*?[(\[]*" + name_regex_str + r"(?:\." + name_regex_str + r"|\[(?:-?[\w.]+|" + str_regex_str + r")\])*[)\]]*"
targets_regex_str = target_regex_str + r"(?:\s*,\s*" + target_regex_str + r")*(?:\s*,)?"
statement_regex = lazy_compile_regex(
    r"(?:async\s+)?for\b(?P<for_targets>.*?)\bin\b"
    + r"|(?:if|with|return|assert)\b"
    + r"|(?P<targets>" + targets_regex_str + r"(?:\s*=(?!=)\s*" + targets_regex_str + r")*)"
    + r"(?:\s*:[^=]*)?\s*(?:[-+*/%@&|^]|//|\*\*|<<|>>)?=(?!=)"
    + r"|",
    re.S,
)
target_ref_regex = lazy_compile_regex(r"(?<![\w.\])])" + name_regex_str + r"(?:\." + name_regex_str + r"|\[[^\]]*\])*")
variable_index_regex = lazy_compile_regex(r"\[[^\W\d]")
# a name and the first of its attributes, which is as much of what's assigned to as we look at to see what depends on it
ref_regex = lazy_compile_regex(r"(?<![\w.])(" + name_regex_str + r")(\." + name_regex_str + ")?")
stage_regex = lazy_compile_regex(r"\b" + reserved_prefix + r"_stage_\w+")

# -----------------------------------------------------------------------------------------------------------------------
# PARSING:
# -----------------------------------------------------------------------------------------------------------------------


class Expr(object):
    """An expression in compiled code: its kind, where it starts and ends, and the expressions directly in it that matter here,
    where num_checks is about how many times what's innermost in it gets checked.

    kind is "call"; "group" for anything else in brackets; "if", "and", or "or" for what those are between; "local" for lambdas and
    comprehensions, which have variables of their own; or None for anything else."""
    func_name = None  # what it's the name of, if that's all it is (other than any parentheses)
    method_end = None  # where what's called ends, if it's an attribute that's called with something with a lambda in it
    own_method_depth = 0  # method_depth, but only for what it's called with, if it's one of those
    is_known = False  # whether it's a call whose type doesn't depend on what it's expected to be (other than any parentheses)
    can_split_off = False  # whether that's also the case for it as an argument of the call that it's in

    def __init__(self, kind, start, end, children, num_checks=1, has_lambda=False):
        self.kind = kind
        self.start = start
        self.end = end
        self.children = children
        self.num_checks = num_checks * max([1] + [child.num_checks for child in children])
        # whether there's a lambda anywhere in it, and how many method calls that are each in what the one before is called with,
        #  which are all called with something with a lambda in it, there are in it, at most
        self.any_lambda = has_lambda or any(child.any_lambda for child in children)
        self.method_depth = max([0] + [child.method_depth for child in children])
        # how many nested calls there are in it, where calls in each other that can be split up only count as one
        self.num_nested = sum(child.num_nested for child in children)
        self.has_lambda = has_lambda or kind != "call" and any(child.has_lambda for child in children)

    def without_parens(self):
        """Get what's in the parentheses if it's in any (which it has to be a known call for)."""
        expr = self
        while expr.kind == "group":
            expr, = expr.children
        return expr

    def always_calls(self):
        """Whether there are any calls in it that always get evaluated."""
        return self.kind == "call" or self.kind in ("group", None) and any(child.always_calls() for child in self.children)


def parse_nested_calls(code, start, end):
    """Get the Expr for the given part of a line of compiled code, which doesn't have to be just one expression."""
    tokens = token_regex.finditer(code, start, end)

    def next_token():
        """Get (the next token or None, what it is, where it starts), where the end of the code is a comma."""
        token = next(tokens, None)
        return (None, ",", end) if token is None else (token, token.group(), token.start())

    def make_operand(start, end, children):
        """Get the Expr for what's in between any operators and commas."""
        while start < end and code[end - 1].isspace():
            end -= 1
        if len(children) == 1 and (children[0].start, children[0].end) == (start, end):
            return children[0]
        expr = Expr(None, start, end, children)
        if not children and func_name_regex.match(code, start, end) is not None:
            expr.func_name = code[start:end]
        return expr

    def join_operands(operands, ops):
        """Get the Expr for the given operands with the given operators in between them."""
        if not ops:
            return operands[0]
        # (starting with what binds the least tightly)
        kind = "if" if "if" in ops or "else" in ops else "or" if "or" in ops else "and"
        joined, separators, start = [], [], 0
        for i, op in enumerate(ops + [None]):
            if op in (kind, "else", None):
                joined.append(join_operands(operands[start:i + 1], ops[start:i]))
                separators.append(op)
                start = i + 1
        if kind == "if" and separators != ["if", "else"] * (len(separators) // 2) + [None]:
            # (it's in a comprehension or the start of a block)
            kind = "local"
        return Expr(kind, joined[0].start, joined[-1].end, joined)

    def note_method(expr, token, items):
        """Keep track of the given Expr being a call to an attribute with the given items, whose brackets token ends with."""
        expr.own_method_depth = max([0] + [1 + item.method_depth for item in items if item.any_lambda])
        if expr.own_method_depth:
            expr.method_end = token.end() - 1
        expr.method_depth = max(expr.method_depth, expr.own_method_depth)
        return expr

    def parse_brackets(token, before):
        """Get the Expr for the brackets that start with the given token, and what they're for if that's right before them."""
        items = []
        item_start, closer = token.end(), ","
        while closer == ",":
            item, item_start, closer = parse_item(item_start)
            items.append(item)
        func = token.group("func")
        if before is None:
            start, children = token.start(), items
        else:
            start, children = before.start, [before] + items
        if func is None or before is None and not func:
            expr = Expr("group", start, item_start, children)
            if func is not None and len(items) == 1:
                expr.func_name, expr.is_known = items[0].func_name, items[0].is_known
            return expr
        if before is not None and func:
            # (a method, where what it's called with could change what type it returns)
            expr = note_method(Expr("call", start, item_start, children), token, items)
            expr.is_known = before.can_split_off = before.kind == "call" or before.is_known
            expr.num_nested += expr.is_known and not before.is_known
            return expr
        func_name = func or before.func_name
        if func_name == tail_call_func:
            # (tail calls give the function to this instead, which then gets called with the arguments)
            expr = Expr("call", start, item_start, children)
            expr.func_name = items[0].func_name
            return expr
        has_lambda = any(item.has_lambda for item in items)
        expr = Expr("call", start, item_start, children, builtin_check_counts.get(func_name, other_check_counts)[has_lambda])
        expr.func_name = func_name
        if before is None and "." in func and not func.startswith("_coconut."):
            note_method(expr, token, items)
        expr.is_known = func_name in builtin_check_counts or func_name is not None and join_regex.match(func_name) is not None
        if expr.is_known:
            expr.num_nested += 1
            for item in items:
                item.can_split_off = item.is_known
                expr.num_nested -= item.is_known
        return expr

    def parse_item(start):
        """Get (the Expr for what's up to the next comma or closing bracket, where that ends, what it is)."""
        item_start = start = item_start_regex.match(code, start).end()
        # what's in the current operand, the operands and operators before that, and what's before what's assigned to anything
        children, operands, ops, before = [], [], [], []
        in_comp = has_assignment_expr = False
        while True:
            token, text, ind = next_token()
            if text == "," or text in close_chars:
                item_end = end if token is None else token.end()
                break
            elif text[-1] in open_chars:
                # (what's directly before them, if that's a call or something else in brackets)
                has_before = bool(children) and children[-1].end == ind and text[0] in "([."
                children.append(parse_brackets(token, children.pop() if has_before else None))
            elif text == "lambda":
                depth = 0
                while text != ":" or depth:
                    token, text, ind_after = next_token()
                    if token is None:
                        break
                    depth += (text[-1] in open_chars) - (text in close_chars)
                body, item_end, text = parse_item(end if token is None else token.end())
                children.append(Expr("local", ind, body.end, [body], has_lambda=True))
                ind = body.end
                break
            elif text == "for":
                in_comp = True
            elif token.group("assign"):
                has_assignment_expr = has_assignment_expr or text == ":="
                before += operands + children
                children, operands, ops = [], [], []
                start = item_start_regex.match(code, token.end()).end()
            else:
                operands.append(make_operand(start, ind, children))
                ops.append(text)
                children = []
                start = item_start_regex.match(code, token.end()).end()
        item = join_operands(operands + [make_operand(start, max(start, ind), children)], ops)
        if in_comp or before or has_assignment_expr:
            item = Expr("local" if in_comp else None, item_start, item.end, before + [item])
        return item, item_end, text

    items = []
    item_start = start
    while True:
        item, item_start, _ = parse_item(item_start)
        items.append(item)
        if item_start >= end:
            break
    return items[0] if len(items) == 1 else Expr(None, items[0].start, items[-1].end, items)


# -----------------------------------------------------------------------------------------------------------------------
# SHOWING:
# -----------------------------------------------------------------------------------------------------------------------


class NestedCallSplitter(object):
    """Splits up the nested calls in the given line of compiled code. What gets split off is in stages, which has (the name of the
    variable for it, its code, whether Pyright shouldn't look for errors in it) for each one, and in between those, the starts
    and ends of blocks. originals has the code that the outermost of those variables are for. is_header is whether what we show in
    place of the line is also what runs, other than for what's in stages."""

    def __init__(self, code, max_checks, for_mypy, get_name, is_header=False):
        self.code = code
        self.max_checks = max_checks
        self.for_mypy = for_mypy
        self.get_name = get_name
        self.is_header = is_header
        self.originals = {}
        self.num_blocks = 0

    def original(self, expr):
        """Get the original code of the given expression."""
        return self.code[expr.start:expr.end]

    def replace(self, expr, get_replacement):
        """Get the code of the given expression with each of the expressions in it replaced."""
        out, start = [], expr.start
        for child in expr.children:
            out += [self.code[start:child.start], get_replacement(child)]
            start = child.end
        out.append(self.code[start:expr.end])
        return "".join(out)

    def split_in_statements(self, expr, stages, is_split_off=False):
        """Get the code to show type checkers for the given expression after stages, which this adds to."""
        if expr.num_checks <= (1 if is_split_off else self.max_checks):
            return self.original(expr)
        if expr.kind == "local":
            return self.split_in_expr(expr, only_shown=is_split_off or not self.is_header)
        if expr.kind in ("if", "and", "or"):
            return self.split_conditional(expr, stages, is_split_off)
        if expr.kind == "call" and expr.func_name == update_func:
            # (its type is that of what it updates, so nothing that uses it has to depend on what's in it)
            if self.for_mypy or not is_split_off:
                stages.append((self.get_name(), self.split_in_expr(expr) if self.for_mypy else self.original(expr), False))
            updated = expr
            while updated.kind == "call" and updated.func_name == update_func:
                updated = updated.children[0]
            return self.add_stage(expr, self.split_in_statements(updated, stages, is_split_off=True), stages, is_split_off)

        def get_replacement(child):
            if not child.can_split_off:
                return self.split_in_statements(child, stages, is_split_off)
            call = child.without_parens()
            if not is_split_off and not self.for_mypy:
                stages.append((self.get_name(), self.without_assignment_exprs(call, stages), False))
            return self.add_stage(child, self.split_in_statements(call, stages, is_split_off=True), stages, is_split_off)
        return self.replace(expr, get_replacement)

    def add_stage(self, expr, shown, stages, is_split_off):
        """Add a stage for the given expression with what to show for it, and get its name."""
        name = self.get_name()
        stages.append((name, shown, True))
        if not is_split_off:
            self.originals[name] = self.original(expr)
        return name

    def split_conditional(self, expr, stages, is_split_off):
        """split_in_statements for an expression that only evaluates some of what's in it, which gets put in blocks with the same
        conditions, since what's in it can depend on those for its type."""
        operands = expr.children
        shown = {}
        # the stages that we were adding to before each time that something only gets evaluated if a condition is true
        outer = []

        def split(i, stages):
            shown[i] = self.split_in_statements(operands[i], stages, is_split_off)

        def add_block(outer_stages, cond, stages):
            if stages:
                outer_stages += ["if (" + cond + "):" if "\n" in cond else "if " + cond + ":", openindent] + stages + [closeindent]

        orig_num_blocks = self.num_blocks
        for i in range(0, len(operands), 2 if expr.kind == "if" else 1):
            # (Python doesn't allow too many levels of indentation)
            if self.num_blocks >= max_match_nesting:
                break
            self.num_blocks += 1
            if expr.kind != "if":
                split(i, stages)
                cond = shown[i] if expr.kind == "and" else "not (" + shown[i] + ")"
            elif i + 1 < len(operands):
                split(i + 1, stages)
                true_stages = []
                split(i, true_stages)
                add_block(stages, shown[i + 1], true_stages)
                cond = "not (" + shown[i + 1] + ")"
            else:
                split(i, stages)
                break
            outer.append((stages, cond))
            stages = []
        self.num_blocks = orig_num_blocks
        for outer_stages, cond in reversed(outer):
            add_block(outer_stages, cond, stages)
            stages = outer_stages
        inds = iter(range(len(operands)))
        return self.replace(expr, lambda operand: shown.get(next(inds), self.original(operand)))

    def without_assignment_exprs(self, expr, stages):
        """Get the original code of the given nested calls, but with the arguments that are None-aware operators, which Pyright takes
        much longer to check in nested calls (see Compiler.show_none_aware), split off into stages."""
        def get_replacement(child):
            if expr.kind == "call" and not child.always_calls() and not child.has_lambda and ":=" in self.original(child):
                name = self.get_name()
                stages.append((name, "(" + self.original(child) + ")", False))
                return name
            return self.without_assignment_exprs(child, stages) if child.always_calls() else self.original(child)
        return self.replace(expr, get_replacement)

    def split_in_expr(self, expr, only_shown=True):
        """Get the code to show type checkers for the given expression without any other statements, or if not only_shown, code that
        does the same thing as the original code for it when it runs, and which type checkers see that in."""
        if expr.num_checks <= self.max_checks:
            return self.original(expr)

        def get_replacement(child):
            if not child.can_split_off:
                return self.split_in_expr(child, only_shown)
            stages = []
            shown = self.split_off_in_expr(child.without_parens(), stages)
            original = self.original(child)
            if stages and ":=" in original:
                # (these can't be in what a generator expression iterates over, but where they're allowed, so are more of them)
                shown = "(" + "".join("(" + name + " := " + code + "), " for name, code in stages) + shown + ")[-1]"
            elif stages:
                shown = "(" + shown + "".join(" for " + name + " in (" + code + ",)" for name, code in stages) + ").__next__()"
            elif shown == self.original(child.without_parens()):
                return original
            return shown if only_shown else show_only_to_type_checkers(shown, original, self.for_mypy)
        return self.replace(expr, get_replacement)

    def split_off_in_expr(self, expr, stages):
        """Get the code to show type checkers for the given expression in an expression with stages, which this adds to."""
        if expr.kind in ("local", "if", "and", "or"):
            return self.split_in_expr(expr)

        def get_replacement(child):
            if not child.can_split_off:
                return self.split_off_in_expr(child, stages)
            shown = self.split_off_in_expr(child.without_parens(), stages)
            name = self.get_name()
            stages.append((name, shown))
            return name
        return self.replace(expr, get_replacement)


def split_off_methods(code, expr, is_nested=False):
    """Get the given expression in code, but with what's called split off from any method calls where MyPy would otherwise check what's
    in them too many times if they're called on a union, and from those in them, where is_nested is whether it's in one of those."""
    # (what's before brackets that aren't after a call isn't in the expression)
    needs_split = expr.method_end is not None and code[expr.start] != "[" and (is_nested or expr.own_method_depth > max_nested_method_calls)
    out, start = ["("] if needs_split else [], expr.start
    for child in expr.children:
        if needs_split and start <= expr.method_end <= child.start:
            out += [code[start:expr.method_end], ",)[0]"]
            start = expr.method_end
        out += [code[start:child.start], split_off_methods(code, child, is_nested or needs_split and child.start >= expr.method_end)]
        start = child.end
    return "".join(out + [code[start:expr.end]])


def show_only_to_type_checkers(shown, original, for_mypy):
    """Get an expression that does the same thing as the original one when it runs, but that type checkers see the shown one for.

    MyPy checks both sides of an if TYPE_CHECKING in an expression, but not what's after a TYPE_CHECKING or, and since the type of
    _coconut.TYPE_CHECKING is Literal[True], it knows that this never gives the type of that."""
    if for_mypy:
        return "(" + shown + " if _coconut.TYPE_CHECKING or TYPE_CHECKING else (TYPE_CHECKING or " + original + "))"
    return "(" + shown + " if TYPE_CHECKING else " + original + ")"


def split_nested_calls(line, loop, for_mypy, get_name, pyright_ignore, comments):
    """Get the lines of code to show type checkers instead of the given line of compiled code, without its indentation and line
    number, or None if they can check it as it is, where an openindent or closeindent can come before a line. loop is the Loop
    that it's in, if it's in one in the same function, get_name gets the name of a new variable, pyright_ignore is a comment that
    keeps Pyright from reporting errors on a line, and comments are the ones that are at the end of the line. for_mypy is whether
    MyPy also has to be able to check it."""
    # (there's nothing to split up unless there are two calls or a _coconut_update)
    if line.count("(") < 2 and update_func not in line or unsplittable_regex.search(line) is not None:
        return None
    if loop is None or no_stages_before_regex.match(line) is not None or not loop.is_from_itself(line):
        if not for_mypy:
            return None
        shown = line
        if two_builtins_regex.search(line) is not None:
            expr = parse_nested_calls(line, 0, len(line))
            splitter = NestedCallSplitter(line, max_nested_call_checks, for_mypy, get_name)
            shown = line[:expr.start] + splitter.split_in_expr(expr, only_shown=False) + line[expr.end:]
        if line.count("lambda") > max_nested_method_calls and no_stages_before_regex.match(line) is None and header_regex.match(line) is None:
            expr = parse_nested_calls(shown, 0, len(shown))
            methods_shown = shown[:expr.start] + split_off_methods(shown, expr) + shown[expr.end:]
            if methods_shown != shown:
                return ["if TYPE_CHECKING:", openindent, methods_shown + comments, closeindent, "else:", openindent, line + comments, closeindent]
        return None if shown == line else [shown + comments]

    is_header = header_regex.match(line) is not None
    if is_header and not line.rstrip().endswith(":"):
        return None
    expr = loop.get_expr(line)
    splitter = NestedCallSplitter(line, loop.get_max_checks(), for_mypy, get_name, is_header)
    stages = []
    shown = line[:expr.start] + splitter.split_in_statements(expr, stages) + line[expr.end:]
    if shown == line:
        return None
    lines = []
    for stage in stages:
        if isinstance(stage, tuple):
            name, code, is_unchecked = stage
            stage = name + " = " + code + (pyright_ignore if is_unchecked and not for_mypy else "")
        lines.append(stage)
    if is_header:
        # (the variables in lambdas and comprehensions are only in what those show type checkers already)
        shown = stage_regex.sub(
            lambda name: show_only_to_type_checkers(name.group(), splitter.originals[name.group()], for_mypy) if name.group() in splitter.originals else name.group(),
            shown,
        )
        return (["if TYPE_CHECKING:", openindent] + lines + [closeindent] if lines else []) + [shown + comments]
    return ["if TYPE_CHECKING:", openindent] + lines + [shown + comments, closeindent, "else:", openindent, line + comments, closeindent]


# -----------------------------------------------------------------------------------------------------------------------
# LOOPS:
# -----------------------------------------------------------------------------------------------------------------------


def get_assigned(line):
    """Get what the given line of compiled code assigns to, and what it uses to get what to assign to that, as names or as the
    first of the attributes of one, as in 'self.x'."""
    match = statement_regex.match(line)
    targets = [
        ref_regex.match(target).group()
        for target in target_ref_regex.findall(match.group("for_targets") or match.group("targets") or "")
        if variable_index_regex.search(target) is None
    ]
    # (other than the variables for None-aware operators, which only get used right there)
    targets += [name for name in assignment_expr_target_regex.findall(line) if not name.startswith("_" + reserved_prefix)]
    if not targets:
        return (), ()
    used = []
    for name, attr in ref_regex.findall(line, match.end()):
        used.append(name)
        if attr:
            used.append(name + attr)
    return targets, used


class Loop(object):
    """What we need to know about all of the lines of compiled code in a loop to know how to show type checkers one of them."""

    def __init__(self):
        # what everything that's assigned to gets its values from (see get_assigned)
        self.uses = {}
        self.max_checks = None
        # the lines that haven't been gone through yet, and those that have been that assign to anything
        self.new_lines = []
        self.lines = []
        # the Exprs for what they assign (see get_expr)
        self.exprs = {}

    def add_line(self, line):
        """Add a line that's in the loop."""
        self.new_lines.append(line)

    def go_through_lines(self):
        """Go through the lines that haven't been gone through yet (which isn't needed for most loops, so it's only done when it is)."""
        for line in self.new_lines:
            targets, used = get_assigned(line)
            for target in targets:
                self.uses.setdefault(target, []).extend(used)
            if targets:
                self.lines.append(line)
        self.new_lines = []

    def get_expr(self, line):
        """Get the Expr for what the given line that's been added assigns."""
        if line not in self.exprs:
            end = len(line.rstrip()) - 1 if header_regex.match(line) is not None else len(line)
            self.exprs[line] = parse_nested_calls(line, statement_regex.match(line).end(), end)
        return self.exprs[line]

    def get_max_checks(self):
        """Get how many times it's okay for something in one of the lines to be checked, which has to be less the more that there
        are for Pyright to work out the types of from each other."""
        if self.max_checks is None:
            self.go_through_lines()
            num_nested = sum(self.get_expr(line).num_nested for line in self.lines)
            self.max_checks = max_nested_call_checks_in_loop // max(num_nested, 1)
        return self.max_checks

    def is_from_itself(self, line):
        """Whether what the given line of compiled code assigns to depends on what it assigned to the last time that the loop ran."""
        targets, to_check = get_assigned(line)
        if not targets:
            return False
        self.go_through_lines()
        targets, to_check = set(targets), list(to_check)
        seen = set()
        while to_check:
            name = to_check.pop()
            # (the functions that statement lambdas compile to could use any of them)
            if name in targets or name.startswith(lambda_func_start):
                return True
            if name not in seen:
                seen.add(name)
                to_check += self.uses.get(name, ())
        return False

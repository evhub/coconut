#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Turns calls that use up a map, filter, or generator expression right away into comprehensions.

Calling a lambda for each item takes much longer than evaluating its body in a comprehension, so

    list(filter(lambda x: x % 2, map(lambda x: x + 1, xs)))

which is what 'xs |> map$(x => x + 1) |> filter$(x => x % 2) |> list' compiles to, gets turned into

    [_coconut_comp_x for x in xs for _coconut_comp_x in [x + 1] if _coconut_comp_x % 2]

This is only done where that does the same thing in the same order, so everything has to be known to be the built-in that it
looks like, and the lambdas can't have anything in them that could tell that they aren't lambdas anymore.

Lazy lists and :: chains that are only iterated over once, right where they're made, don't have to keep their items for the next time
either, so those turn into the iterators that they'd get their items from (see EagerCallConverter.convert_lazy).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from bisect import bisect_right

from coconut.constants import (
    open_chars,
    close_chars,
    strwrapper,
    unwrapper,
    openindent,
    closeindent,
    lnwrapper,
    comment_chars,
    keyword_vars,
    const_vars,
    python_builtins,
    reserved_prefix,
    comp_var_prefix,
)
from coconut.compiler.util import (
    lazy_compile_regex,
    split_at_top_level,
    find_at_top_level,
    split_display,
    strip_enclosing_parens,
    find_comp_clauses,
    find_first_comp_iterable,
)
from coconut.compiler.grammar import infix_ops_for_funcs
from coconut.compiler.scoping import Renamer, Scope

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

str_pattern = strwrapper + r"\d+" + unwrapper

# what gives the same thing for a comprehension in place of what it's given the items of, where the brackets are those of the
#  comprehension that it's given (or that it's replaced with, for list and set), which can only be a list for what gets all the
#  items before it does anything with them
brackets_for_map = {
    "list": "[]",
    "set": "{}",
    "tuple": "[]",
    "frozenset": "()",
    "sorted": "[]",
    "join": "[]",
    "dict": "()",
    "sum": "()",
    "any": "()",
    "all": "()",
    "min": "()",
    "max": "()",
}
brackets_for_gen_expr = {
    "list": "[]",
    "set": "{}",
    "join": "[]",
}

# what the code of a function that's one of those ends with, and what comes after that when it's given a map, filter, or generator
#  expression, where only looking for the latter with a regex is much faster
eager_func_ends = tuple(sorted(set(brackets_for_map) - set(["join"]))) + (".join",)
max_eager_func_end_len = max(len(func_end) for func_end in eager_func_ends)
eager_arg_regex = lazy_compile_regex(r"\((?=\(*(?:map|filter)\)?\(|\()")
eager_func_regex = lazy_compile_regex(r"(?:\b(" + "|".join(eager_func_ends[:-1]) + r")|" + str_pattern + r"\.join)\Z")
# what can be an f-string
f_str_marker_regex = lazy_compile_regex(strwrapper + r"(?P<str>\d+)" + unwrapper + r"|\\(?P<passthrough>\d+)" + unwrapper)
t_str_prefix_regex = lazy_compile_regex(r"(?<!\w)[rR]?[tT][rR]?\Z")
t_str_regex = lazy_compile_regex(r"(?<!\w)[rR]?[tT][rR]?" + str_pattern)
iterator_call_regex = lazy_compile_regex(r"(\()?(map|filter)(?(1)\))\(")
# one that's given a generator expression
eager_gen_expr_call_regex = lazy_compile_regex(
    r"(?<![\w.])(" + "|".join(sorted(set(brackets_for_map) - set(["join"]))) + r"|" + str_pattern + r"\.join)\)?\((?=\()",
)

# (what a parenthesis after which is for a call rather than just around something)
before_call_regex = lazy_compile_regex(r"[\w.)\]}" + unwrapper + "]", re.U)

name_pattern = r"[^\W\d]\w*"
plain_name_regex = lazy_compile_regex(name_pattern + r"\Z", re.U)
name_regex = lazy_compile_regex(r"(?<![\w.])" + name_pattern, re.U)
kwd_arg_regex = lazy_compile_regex(r"\s*(?:\*|" + name_pattern + r"\s*=(?!=))", re.U)
lambda_regex = lazy_compile_regex(r"lambda\s+(" + name_pattern + r"(?:\s*,\s*" + name_pattern + r")*)\s*:(?!=)", re.U)
# (type checkers see a lambda in place of what makes the same function some other way, such as operator.attrgetter)
shown_lambda_regex = lazy_compile_regex(
    r" if TYPE_CHECKING else (?:_coconut\.operator\.(?:attrgetter|methodcaller)|_coconut_attritemgetter|_coconut_forward_compose|_coconut_implicit_lambda)\(",
)
right_section_regex = lazy_compile_regex(r"_coconut_complex_partial\(([\w.]+), \{1: (.*)\}, 2, \(\)\)\Z", re.S)
left_section_regex = lazy_compile_regex(r"_coconut_left_section\(([\w.]+), (.*)\)\Z", re.S)
itemgetter_regex = lazy_compile_regex(r"_coconut\.operator\.itemgetter\(\((.*)\)\)\Z", re.S)
# (what isn't an operator section or a composition)
not_section_regex = lazy_compile_regex(
    r"None\Z|\(?lambda\b|_coconut_lambda_\d+\Z|_coconut_(?:lambda_|builtin_)?partial\(|_coconut\.operator\.(?:attrgetter|methodcaller|itemgetter)\(",
)
section_var = reserved_prefix + "_obj"

# operators that are only different from their functions with literals, which Python warns about
infix_ops_for_none = {
    "_coconut.operator.is_": "is",
    "_coconut.operator.is_not": "is not",
}

# lazy lists and chains (see make_lazy_list), what comes before and after one that's only iterated over once, and the start of
#  what gives one its items, of one of those, and of a lazy list of just one
lazy_regex = lazy_compile_regex(r"_coconut_(?<![\w.]_coconut_)(chain\(_coconut_)?lazy_list\(")
before_loop_iterable_regex = lazy_compile_regex(r"(?<![\w.])(async\s+)?for\b(?:(?!\b(?:in|if|else|for|lambda)\b)[\w\s.,*()\[\]])+\bin\s*(\(*)\Z", re.U)
after_loop_iterable_regex = lazy_compile_regex(r"\s*(?:[:)\]}]|(?:for|if)\b)")
before_eager_arg_regex = lazy_compile_regex(r"(\()?(?:(?<![\w.])(" + "|".join(eager_func_ends[:-1]) + r")|" + str_pattern + r"\.join)(?(1)\))\((\(*)\Z")
before_kwd_arg_regex = lazy_compile_regex(r",\s*" + name_pattern + r"\s*=(?!=)", re.U)
lazy_items_regex = lazy_compile_regex(r"_coconut_func\(\) for _coconut_func in \(")
lazy_item_regex = lazy_compile_regex(r"\s*lambda: ")
single_item_regex = lazy_compile_regex(r"_coconut_lazy_list\(_coconut_func\(\) for _coconut_func in \(lambda: ")

atom_regex = lazy_compile_regex(r"(?:[\w.]+|" + str_pattern + r"|[\[{(][^\[\](){}]*[\])}])\Z", re.U)
# (these have to match all brackets for find_at_top_level)
conditional_regex = lazy_compile_regex(r"[()\[\]{}]|\b(?:if|lambda)\b")
for_or_lambda_regex = lazy_compile_regex(r"[()\[\]{}]|\b(?:for|lambda)\b")
# what has to be in parentheses for a comprehension to loop over it
needs_parens_regex = lazy_compile_regex(r"[()\[\]{},]|\b(?:if|lambda|for)\b")
comp_start_regex = lazy_compile_regex(r"\bfor\b")
local_scope_regex = lazy_compile_regex(r"\b(?:for|lambda)\b")

# what does something else in a comprehension than in a function of its own: what looks at or changes the variables around it, what
#  has to be in a function of a certain kind, and what raises a StopIteration, which is where a map or filter ends (including code
#  that's passed through, which could have anything in it)
unsafe_regex = lazy_compile_regex(
    r"\\|:=|\b(?:yield|await|async|locals|vars|dir|eval|exec|execfile|super|breakpoint|next|send|throw|StopIteration|__next__|__class__"
    + r"|_getframe|currentframe|stack|asyncio_From)\b",
)
# what can look up variables by their names
looks_up_names_regex = lazy_compile_regex(r"\b(?:locals|vars|dir|eval|exec|execfile)\b")
# (what generator expressions can have in them is mostly the same as what comprehensions can)
unsafe_in_gen_expr_regex = lazy_compile_regex(
    r"\\|:=|\b(?:yield|await|async|locals|vars|dir|eval|exec|execfile|super|breakpoint|next|send|throw|StopIteration|__next__"
    + r"|_getframe|currentframe|stack|asyncio_From)\b",
)
# what can't be in what a comprehension loops over
unsafe_iterable_regex = lazy_compile_regex(r"\\|:=|\b(?:yield|await|async|asyncio_From)\b")

# what's never in a part of an expression
line_end_regex = lazy_compile_regex("[\n#" + openindent + closeindent + lnwrapper + "]")

# where blocks start and end, and what can start them (after what ends the ones before)
block_regex = lazy_compile_regex("[" + openindent + closeindent + "]")
def_or_class_regex = lazy_compile_regex("[" + openindent + closeindent + r" \t]*(?:async\s+)?(def|class)\b")
# the parameters of lambdas, the names in global and nonlocal statements, and the variables of comprehensions
lambda_params_regex = lazy_compile_regex(r"lambda\b([^:\n]*)")
declared_names_regex = lazy_compile_regex(r"(?:global|nonlocal)\b([^\n]*)")
for_targets_regex = lazy_compile_regex(r"for\b([^\n]*?)\bin\b")

# -----------------------------------------------------------------------------------------------------------------------
# CONVERSION:
# -----------------------------------------------------------------------------------------------------------------------


class Comprehension(object):
    """A comprehension of elem for the given clauses, the first of which loops over what's evaluated outside of it. variables has the
    names of its variables, and names all the names that the rest of it uses, which can be from outside of it."""

    def __init__(self, elem, clauses, variables=frozenset(), names=frozenset()):
        self.elem = elem
        self.clauses = clauses
        self.variables = variables
        self.names = names


class EagerCallConverter(object):
    """Turns the calls in the given compiled code (without any deferred code in it) that use up a map, filter, or generator
    expression right away into comprehensions. has_eager_f_strs is whether there are any in f-strings, and outer is the one for the code that it's in at outer_span if it's in an f-string."""

    def __init__(self, comp, code, has_eager_f_strs, outer=None, outer_span=None):
        self.comp = comp
        self.has_eager_f_strs = has_eager_f_strs
        self.outer = outer
        self.outer_span = outer_span
        self.code = self.original_code = code
        self.leaks_variables = not comp.target.startswith("3")
        self.known_builtins = {}
        self.rebindable_names = None
        self.blocks = None
        self.has_classes = None
        self.local_names = None

    def convert(self):
        """Get the converted code."""
        found = find_eager_calls(self.code)
        if self.has_eager_f_strs:
            found += [(marker.start(), None, marker.end()) for marker in f_str_marker_regex.finditer(self.code)]
            found.sort(key=lambda item: item[0])
        # (starting from the last one, such that the calls inside of others are converted first)
        for start, func, end in reversed(found):
            if func is None:
                converted = self.convert_f_str(f_str_marker_regex.match(self.code, start))
            else:
                converted, end = self.convert_call_at(start, func, end)
            if converted is not None:
                self.code = self.code[:start] + converted + self.code[end:]
        self.convert_lazy()
        return self.code

    def convert_f_str(self, marker):
        """Convert the expressions of the f-string that the given marker refers to, or return None if that doesn't change anything."""
        str_ref, passthrough_ref = marker.group("str", "passthrough")
        if str_ref is not None:
            exprs = self.comp.f_str_exprs.get(str_ref)
        else:
            exprs = [self.comp.passthrough_exprs[passthrough_ref]] if passthrough_ref in self.comp.passthrough_exprs else None
        # (the text of what's in a t-string is part of its value)
        if not exprs or t_str_prefix_regex.search(self.code, max(0, marker.start() - 2), marker.start()):
            return None
        new_exprs = [EagerCallConverter(self.comp, expr, True, self, marker.span()).convert() for expr in exprs]
        if new_exprs == exprs:
            return None
        elif str_ref is None:
            return self.comp.wrap_passthrough_expr(new_exprs[0])
        _, strchar = self.comp.get_ref("str", str_ref)
        return self.comp.wrap_compiled_f_str(strchar, self.comp.f_str_parts[str_ref], new_exprs, self.comp.string_origins[str_ref])

    def convert_call_at(self, start, func, args_start):
        """Get (what to replace the call of func that starts at start and has arguments that start at args_start with, or None to leave
        it as it is, where it ends)."""
        _, args_end = split_at_top_level(self.code, "", start=args_start, stop_at=close_chars)
        args_code = self.code[args_start:args_end]
        converted = None
        if line_end_regex.search(args_code) is None and (func == "join" or self.is_builtin(func)):
            converted = self.convert_call(func, start, args_start, split_display(args_code))
        return converted, args_end + 1

    def convert_call(self, func, loc, args_start, args):
        """Convert the call of func that starts at loc with the given arguments, which start at args_start, or return None."""
        call_start = self.code[loc:args_start]
        first_arg, other_args = args[0], args[1:]
        if other_args and not (
            func in ("sorted", "min", "max", "sum")
            # (these would otherwise be evaluated before the items are)
            and all(self.is_constant_arg(arg) for arg in other_args)
        ):
            return None
        comp = self.get_comp(first_arg, loc)
        if comp is not None:
            brackets = brackets_for_map[func]
            pair = split_display(comp.elem[1:-1]) if func == "dict" and comp.elem.startswith("(") and strip_enclosing_parens(comp.elem) == comp.elem[1:-1].strip() else ()
            # (below Python 3.8, a dict comprehension evaluates its value before its key)
            if len(pair) == 2 and not any(find_at_top_level(for_or_lambda_regex, item) for item in pair) and (
                self.comp.target_info >= (3, 8) or not any(self.comp.runs_code(item) for item in pair)
            ):
                comp.elem = pair[0].strip() + ": " + pair[1].strip()
                brackets = "{}"
        else:
            native_arg = self.use_native_iterator(first_arg)
            if native_arg != first_arg:
                return call_start + ",".join([native_arg] + other_args) + ")"
            brackets = brackets_for_gen_expr.get(func)
            if brackets is None:
                return None
            comp = self.get_gen_expr(first_arg)
            if comp is None:
                return None
        comp_code = brackets[0] + self.comp_code(comp) + brackets[1]
        if brackets != "()":
            comp_code = self.separate_variables(comp_code, loc, args_start)
            if comp_code is None:
                return None
        if func in ("list", "set") or comp_code.startswith("{"):
            return comp_code
        if brackets == "()" and not other_args:
            comp_code = comp_code[1:-1]
        return call_start + ",".join([comp_code] + other_args) + ")"

    def comp_code(self, comp):
        """Get the code of the given comprehension without its brackets."""
        return " ".join([comp.elem] + comp.clauses)

    def is_builtin(self, name):
        """Whether the given name is known to be that of the built-in everywhere in the code."""
        if self.outer is not None and not self.outer.is_builtin(name):
            return False
        if name not in self.known_builtins:
            if self.local_names is None:
                self.local_names = set(name_regex.findall(" ".join(lambda_params_regex.findall(self.code) + for_targets_regex.findall(self.code))))
            self.known_builtins[name] = self.comp.is_never_rebound_builtin(name) and name not in self.local_names
        return self.known_builtins[name]

    def is_constant_name(self, name, loc):
        """Whether the given name is that of a variable that means the same thing, and has the same value, everywhere in the
        expression at loc, such that it can be looked up once for each item."""
        if plain_name_regex.match(name) is None or name in keyword_vars or name in const_vars or name.startswith("__"):
            return False
        if self.outer is not None and not self.outer.is_constant_name(name, self.outer_span[0]):
            return False
        if self.rebindable_names is None:
            self.rebindable_names = set(
                rebindable_name
                for declaration in declared_names_regex.findall(self.code)
                for rebindable_name in name_regex.findall(declaration)
            )
        return name not in self.rebindable_names and not self.comp.globals_modified and not self.is_in_class_body(loc)

    def is_constant_arg(self, arg):
        """Whether evaluating the given argument does nothing and always gives the same thing."""
        arg = arg.split("=", 1)[-1].strip() if kwd_arg_regex.match(arg) and not arg.lstrip().startswith("*") else arg.strip()
        return (
            self.comp.is_literal_index_args(arg)
            or plain_name_regex.match(arg) is not None
            or lambda_regex.match(strip_enclosing_parens(arg)) is not None
        )

    def find_blocks(self):
        """Find the blocks in the original code, as a list of where the code before each start or end of one ends, and a list of the
        block that what comes after that is in, each of which is (where it starts, the block that it's in), or None at the top level.
        Converting a call only changes what comes after where it starts, so what's still to come stays where it was."""
        starts, blocks = [0], [None]
        block = None
        for match in block_regex.finditer(self.original_code):
            if match.group() == openindent:
                block = match.start(), block
            elif block is not None:
                block = block[1]
            starts.append(match.start())
            blocks.append(block)
        self.blocks = starts, blocks

    def find_header(self, start):
        """Get (where the line that starts the block that starts at start starts, whether that's def, class, or anything else)."""
        header_start = self.original_code.rfind("\n", 0, len(self.original_code[max(0, start - 1000):start].rstrip()) + max(0, start - 1000)) + 1
        # (there can be lines with just comments or line numbers in between)
        while header_start and self.original_code[header_start] in comment_chars:
            header_start = self.original_code.rfind("\n", 0, header_start - 1) + 1
        match = def_or_class_regex.match(self.original_code, header_start)
        return header_start, None if match is None else match.group(1)

    def find_scope(self, loc):
        """Get (whether the code at the given location is directly in the body of a class, how many functions it's in, where the
        outermost statement that it's in starts, where that ends), where what's on the same line as the start of a definition counts as
        being in it (and in the body of a class, since it might be)."""
        if self.blocks is None:
            self.find_blocks()
        starts, blocks = self.blocks
        block_ind = bisect_right(starts, loc) - 1
        outer_start = self.original_code.rfind("\n", 0, loc) + 1
        outer_end = self.original_code.find("\n", loc)
        header = def_or_class_regex.match(self.original_code, outer_start)
        is_in_class = None if header is None else True
        num_funcs = 0 if header is None else 1
        block = blocks[block_ind]
        while block is not None:
            start, block = block
            outer_start, kind = self.find_header(start)
            if kind is not None and is_in_class is None:
                is_in_class = kind == "class"
            num_funcs += kind == "def"
            if block is None:
                end_ind = next((ind for ind in range(block_ind, len(starts)) if blocks[ind] is None), None)
                outer_end = -1 if end_ind is None else starts[end_ind]
        return bool(is_in_class), num_funcs, outer_start, len(self.original_code) if outer_end == -1 else outer_end

    def is_in_class_body(self, loc):
        """Whether the code at loc is directly in the body of a class (or might be, if it's in a definition's header)."""
        if self.outer is not None:
            return self.outer.is_in_class_body(self.outer_span[0])
        # (looking for this first is much faster)
        if self.has_classes is None:
            self.has_classes = "class" in self.original_code
        return self.has_classes and self.find_scope(loc)[0]

    def names_around(self, start, end):
        """Get the names in the code around the given part of it that could be the same variables of functions around it as ones in it,
        or None if there aren't any functions or comprehensions around the one that it's in."""
        code = self.original_code
        if self.outer is None:
            _, num_funcs, def_start, def_end = self.find_scope(start)
            is_nested = num_funcs >= 2
            line_start, line_end = code.rfind("\n", 0, start) + 1, code.find("\n", start)
            if line_end == -1:
                line_end = len(code)
            names = set()
        else:
            outer_names = self.outer.names_around(*self.outer_span)
            is_nested = outer_names is not None
            names = outer_names or set()
            line_start = def_start = 0
            line_end = def_end = len(code)
        if not is_nested and not local_scope_regex.search(code, line_start, start) and not local_scope_regex.search(code, end, line_end):
            return None
        return names | set(name_regex.findall(self.comp.with_f_str_exprs(code[def_start:start] + " " + code[end:def_end])))

    def is_safe_body(self, body, param):
        """Whether the given body of a function with the given parameter does the same thing when it's in a comprehension."""
        shown_body = self.comp.with_f_str_exprs(body)
        if unsafe_regex.search(shown_body):
            return False
        if local_scope_regex.search(shown_body) is None:
            return True
        # (a function would keep using the variable that the call it was made in has, but a comprehension only has one)
        for match in reversed(list(eager_gen_expr_call_regex.finditer(body))):
            start = match.end()
            _, end = split_at_top_level(body, "", start=start + 1, stop_at=close_chars)
            if body[end + 1:end + 2] in (",", ")") and (match.group(1).endswith(".join") or self.is_builtin(match.group(1))):
                body = body[:start] + "[" + body[start + 1:end] + "]" + body[end + 1:]
        renamer = Renamer(self.comp, set([param]))
        renamer.go_through(body, Scope("root"))
        for use in renamer.uses:
            is_captured = False
            scope = use.scope
            while scope.kind != "root" and use.name not in scope.bound:
                is_captured = is_captured or scope.kind == "function" or scope.is_generator
                scope = scope.parent
            if scope.kind == "root" and is_captured:
                return False
        return True

    def get_func(self, func, loc):
        """Get (the parameter, the body, whether calling it is slower than evaluating that) of the given compiled function, or
        None if it can't be put in a comprehension."""
        func = strip_enclosing_parens(func)
        if func.startswith("(lambda "):
            _, end = split_at_top_level(func, "", start=1, stop_at=close_chars)
            if shown_lambda_regex.match(func, end + 1) is None:
                return None
            func = func[1:end]
        lambda_match = lambda_regex.match(func)
        if lambda_match is not None:
            param, body = lambda_match.group(1), func[lambda_match.end():].strip()
            if plain_name_regex.match(param) is None or not self.is_safe_body(body, param):
                return None
            return param, body, True
        section_match = right_section_regex.match(func)
        if section_match is not None:
            op, arg = section_match.groups()
            infix_op = infix_ops_for_none.get(op) if arg == "None" else infix_ops_for_funcs.get(op)
            if infix_op is None or not self.is_constant_section_arg(arg, loc, infix_op):
                return None
            return section_var, section_var + " " + infix_op + " " + self.with_parens(arg), True
        section_match = left_section_regex.match(func)
        if section_match is not None:
            op, arg = section_match.groups()
            infix_op = infix_ops_for_funcs.get(op)
            if infix_op is None or not self.is_constant_section_arg(arg, loc, infix_op):
                return None
            return section_var, self.with_parens(arg) + " " + infix_op + " " + section_var, True
        section_match = itemgetter_regex.match(func)
        if section_match is not None:
            arg, = section_match.groups()
            if not self.comp.is_literal_index_args(arg):
                return None
            return section_var, section_var + "[" + arg + "]", True
        if self.is_constant_name(func, loc) and func not in ("next", "vars", "dir", "eval"):
            return section_var, func + "(" + section_var + ")", False
        return None

    def with_parens(self, arg):
        """Put the given argument of an operator in parentheses if it might need them."""
        return arg if atom_regex.match(arg) else "(" + arg + ")"

    def is_constant_section_arg(self, arg, loc, op):
        """Whether the given argument of an operator section can be evaluated once for each item."""
        if op in ("in", "not in") and arg[:1] + arg[-1:] in ("[]", "{}", "()"):
            arg = arg[1:-1]
        return self.comp.is_literal_methodcaller_args(arg) or self.is_constant_name(arg, loc)

    def get_comp(self, expr, loc):
        """Get the Comprehension that gives the same things as the given expression if it's a map or filter with functions that
        can be put in one, or None."""
        found = self.get_comp_of(strip_enclosing_parens(expr), loc)
        if found is None:
            return None
        comp, is_faster = found
        return comp if is_faster else None

    def get_comp_of(self, expr, loc):
        """Get (the Comprehension for the given map or filter, whether any function in it is slower than its body), or None."""
        match = iterator_call_regex.match(expr)
        if match is None or not self.is_builtin(match.group(2)):
            return None
        kind = match.group(2)
        if split_at_top_level(expr, "", start=match.end(), stop_at=close_chars)[1] != len(expr) - 1:
            return None
        args = split_display(expr[match.end():-1])
        if not args[-1].strip():
            args.pop()
        if len(args) != 2 or any(kwd_arg_regex.match(arg) for arg in args):
            return None
        func = self.get_func(args[0], loc)
        if func is None:
            return None
        param, body, is_faster = func
        iterable = strip_enclosing_parens(args[1])

        inner = self.get_comp_of(iterable, loc)
        if inner is not None:
            inner_comp, inner_is_faster = inner
            added = self.add_to_comp(inner_comp, kind, param, body)
            if added is not None:
                return added, is_faster or inner_is_faster
        if unsafe_iterable_regex.search(self.comp.with_f_str_exprs(iterable)):
            return None
        iterable = self.use_native_iterator(iterable)
        if find_at_top_level(needs_parens_regex, iterable):
            iterable = "(" + iterable + ")"
        start = Comprehension(param, ["for " + param + " in " + iterable], frozenset([param]))
        return self.add_to_comp(start, kind, param, body), is_faster

    def use_native_iterator(self, expr):
        """Get the given expression, which only gets iterated over once and right away, but if it's a map or filter, with Python's own
        in place of Coconut's, since making one of those takes much longer than calling a function does."""
        start = len(expr) - len(expr.lstrip("( "))
        match = lazy_regex.match(expr, start)
        if match is not None:
            _, end = split_at_top_level(expr, "", start=match.end(), stop_at=close_chars)
            end += match.group(1) is not None
            return expr if expr[end + 1:].strip(") ") else expr[:start] + self.lazy_iterator(expr[start:end + 1]) + expr[end + 1:]
        match = iterator_call_regex.match(expr, start) or iterator_call_regex.match(expr, max(0, start - 1))
        if match is None or not self.is_builtin(match.group(2)):
            return expr
        _, end = split_at_top_level(expr, "", start=match.end(), stop_at=close_chars)
        args = split_display(expr[match.end():end])
        if expr[end + 1:].strip(") ") or len(args) < 2 or any(kwd_arg_regex.match(arg) for arg in args):
            return expr
        args[1:] = [self.use_native_iterator(arg) for arg in args[1:]]
        prefix = "_coconut." if self.is_never_section(args[0].strip()) else ""
        return expr[:match.start(2)] + prefix + expr[match.start(2):match.end()] + ",".join(args) + expr[end:]

    def is_never_section(self, func):
        """Whether the given compiled function can't be an operator section or a composition, which Coconut's map calls in a way that's
        much faster than calling them for each item when there are many."""
        func = strip_enclosing_parens(func)
        root_name = func.split(".", 1)[0]
        return not_section_regex.match(func) is not None or root_name in python_builtins and self.is_builtin(root_name)

    def lazy_iterator(self, expr):
        """Get an iterator that evaluates the same things at the same times as the given lazy list or chain does the first time that
        it's iterated over."""
        match = lazy_regex.match(expr)
        is_chain = match.group(1) is not None
        items = expr[match.end():-2 if is_chain else -1]
        items_match = lazy_items_regex.match(items) if is_chain else None
        if items_match is not None:
            start = items_match.end()
            _, end = split_at_top_level(items, "", start=start, stop_at=close_chars)
            items = items[:start] + ",".join([self.lazy_part(part) for part in split_display(items[start:end])]) + items[end:]
        return ("_coconut.itertools.chain.from_iterable(" if is_chain else "(") + items + ")"

    def lazy_part(self, part):
        """Get the given function for a part of a chain that's only iterated over once."""
        part_match = lazy_item_regex.match(part)
        if part_match is None:
            return part
        item_match = single_item_regex.match(part, part_match.end())
        # (on Python 2, a StopIteration would end the rest of the chain too)
        if item_match is not None and unsafe_regex.search(self.comp.with_f_str_exprs(part)) is None:
            _, end = split_at_top_level(part, "", start=item_match.end(), stop_at=close_chars)
            item, = split_display(part[item_match.end():end])[:1]
            if part[end:].strip() == "))" and part[item_match.end() + len(item):end] == ",":
                return part_match.group() + "(" + item + ",)"
        return part_match.group() + self.use_native_iterator(part[part_match.end():])

    def convert_lazy(self):
        """Use just an iterator for each of the lazy lists and chains that are only iterated over once."""
        if "lazy_list(" not in self.code:
            return
        for match in reversed(list(lazy_regex.finditer(self.code))):
            start = match.start()
            # (this one could have been part of another chain, since what's after it has been converted already)
            if lazy_regex.match(self.code, start) is None:
                continue
            _, end = split_at_top_level(self.code, "", start=match.end(), stop_at=close_chars)
            end += 1 + (match.group(1) is not None)
            if self.is_used_once(start, end):
                self.code = self.code[:start] + self.lazy_iterator(self.code[start:end]) + self.code[end:]

    def is_used_once(self, start, end):
        """Whether the given part of the code is an iterable that's iterated over once, right away, and not used for anything else."""
        line_start = self.code.rfind("\n", 0, start) + 1
        match = before_loop_iterable_regex.search(self.code, line_start, start)
        is_loop = match is not None
        if is_loop:
            if match.group(1):
                return False
        else:
            match = before_eager_arg_regex.search(self.code, line_start, start)
            if match is None or match.group(2) and not self.is_builtin(match.group(2)):
                return False
            # (as in f.list(...) or f(list)(...))
            if match.start() and before_call_regex.match(self.code, match.start() - 1) is not None:
                return False
        for _ in match.groups()[-1]:
            if self.code[end:end + 1] != ")":
                return False
            end += 1
        if is_loop:
            return after_loop_iterable_regex.match(self.code, end) is not None
        after = self.code[end:end + 1]
        return after == ")" or after == "," and (
            match.group(2) == "sum"
            or match.group(2) in ("sorted", "min", "max") and before_kwd_arg_regex.match(self.code, end) is not None
        )

    def add_to_comp(self, comp, kind, param, body):
        """Get the given Comprehension with a map or filter of the function with the given parameter and body added to it, or None if
        either uses something from outside of it that the other has a variable by the name of."""
        names = set(name_regex.findall(self.comp.with_f_str_exprs(body)))
        if any(variable in names for variable in comp.variables if variable != param) or param in comp.names and param not in comp.variables:
            return None
        clauses = list(comp.clauses)
        variables = comp.variables
        if comp.elem != param:
            if param == section_var and (kind == "map" or plain_name_regex.match(comp.elem) is not None):
                # (which only uses it once, before it does anything else that could make a difference)
                elem = comp.elem if body.endswith("(" + param + ")") else self.with_parens(comp.elem) if not comp.elem[0].isdigit() else "(" + comp.elem + ")"
                body = body.replace(param, elem, 1)
                param = comp.elem
            elif plain_name_regex.match(comp.elem) is not None and comp.elem not in names:
                body = self.rename_free(body, param, comp.elem)
                if body is None:
                    return None
                param = comp.elem
            else:
                if param in variables:
                    # (type checkers only let a variable have one type)
                    param, old_param = self.new_name(param, " ".join([comp.elem, body] + clauses)), param
                    body = self.rename_free(body, old_param, param)
                    if body is None:
                        return None
                clauses.append("for " + param + " in [" + comp.elem + "]")
                variables = variables | set([param])
        if kind == "filter":
            clauses.append("if " + ("(" + body + ")" if find_at_top_level(conditional_regex, body) else body))
            body = param
        return Comprehension(body, clauses, variables, comp.names | names)

    def new_name(self, name, code):
        """Get a name to use instead of the given one that isn't in the given code."""
        prefix = "" if name.startswith(reserved_prefix) else comp_var_prefix
        new_name = prefix + name
        num = 0
        while new_name in code:
            num += 1
            new_name = prefix + str(num) + "_" + name if prefix else name + "_" + str(num)
        return new_name

    def rename_free(self, code, name, new_name):
        """Rename the variable from outside of the given code with the given name in it, or return None if that can't be done."""
        # (the text of what's in a t-string is part of its value)
        if t_str_regex.search(code):
            return None
        renamer = Renamer(self.comp, None)
        toks = renamer.go_through(code, Scope("root"))
        renamer.rename_uses(lambda use: self.scope_binding(use).kind == "root", {name: new_name})
        return "".join([tok.text for tok in toks])

    def get_gen_expr(self, expr):
        """Get the Comprehension for the given generator expression, or None if it isn't one or can't be turned into one."""
        inside = strip_enclosing_parens(expr)
        if inside == expr.strip():
            return None
        own_clauses, _ = find_comp_clauses(inside)
        first_for = next((ind for kwd, _, ind in own_clauses if kwd == "for"), None)
        if first_for is None:
            return None
        start, end = find_first_comp_iterable(own_clauses, inside)
        if (
            unsafe_in_gen_expr_regex.search(self.comp.with_f_str_exprs(inside[:start]))
            or unsafe_in_gen_expr_regex.search(self.comp.with_f_str_exprs(inside[end:]))
            or unsafe_iterable_regex.search(self.comp.with_f_str_exprs(inside[start:end]))
        ):
            return None
        return Comprehension(inside[:first_for].strip(), [inside[first_for:].strip()])

    def separate_variables(self, comp_code, start, args_start):
        """Rename the variables of the comprehensions in the given one, which replaces the call that starts at start and has
        arguments that start at args_start, such that none of them can be mistaken for ones around it, or return None if that can't be done.

        Python 2 evaluates list comprehensions in the scope that they're in, so all their variables would be variables of that too,
        and they could see the names of a class body. Python 3.12 and later also do that for all comprehensions other than generator
        expressions, but keep their variables separate, other than for a bug: if some other function or comprehension in the same
        function uses a variable of one that's around that by the same name, that raises an UnboundLocalError."""
        leaks_variables = self.leaks_variables and comp_code.startswith("[")
        if leaks_variables and self.is_in_class_body(start):
            return None
        # (what comes after the start of the call might have been changed already)
        end = split_at_top_level(self.original_code, "", start=args_start, stop_at=close_chars)[1] + 1
        names_around = self.names_around(start, end)
        if not leaks_variables and names_around is None and len(comp_start_regex.findall(comp_code)) < 2:
            return comp_code

        renamer = Renamer(self.comp, None)
        toks = renamer.go_through(comp_code, Scope("root"))
        # (its own scope is that of the first thing that it assigns to)
        for_ind = next(i for i, tok in enumerate(toks) if tok.text == "for" and tok_depth(toks, i) == 1)
        first_target = next(tok for tok in toks[for_ind + 1:] if plain_name_regex.match(tok.text))
        own_scope = next((use.scope for use in renamer.uses if use.tok is first_target), None)
        own_names, inner_names, outer_names = set(), set(), set()
        for use in renamer.uses:
            scope = self.scope_binding(use)
            if scope is own_scope:
                own_names.add(use.name)
            elif scope.kind == "comprehension":
                inner_names.add(use.name)
            elif scope.kind == "root":
                outer_names.add(use.name)
        if inner_names & (outer_names | own_names if leaks_variables else outer_names):
            return None
        new_names = {}
        for name in own_names | inner_names:
            if not name.startswith(reserved_prefix) and (leaks_variables or names_around is not None and (name in names_around or name in outer_names)):
                new_names[name] = self.new_name(name, comp_code)
        if new_names:
            if t_str_regex.search(comp_code) or looks_up_names_regex.search(comp_code):
                return None
            renamer.rename_uses(lambda use: self.scope_binding(use).kind == "comprehension", new_names)
        return "".join([tok.text for tok in toks])

    def scope_binding(self, use):
        """Get the Scope that binds the name in the given use of one, or the root scope if none do."""
        scope = use.scope
        while scope.kind != "root" and use.name not in scope.bound:
            scope = scope.parent
        return scope


def tok_depth(toks, ind):
    """Get how many brackets the token at the given index is in."""
    texts = [tok.text for tok in toks[:ind]]
    return sum(text in open_chars for text in texts) - sum(text in close_chars for text in texts)


def find_eager_calls(code):
    """Get [(where the call starts, what's called, where its arguments start), ...] for the calls in the given compiled code that
    could be ones that use up a map, filter, or generator expression."""
    found = []
    for match in eager_arg_regex.finditer(code):
        func_end = match.start()
        in_parens = code[func_end - 1:func_end] == ")"
        func_end -= in_parens
        if not code.endswith(eager_func_ends, max(0, func_end - max_eager_func_end_len), func_end):
            continue
        func_match = eager_func_regex.search(code, max(0, code.rfind(strwrapper, 0, func_end) if code[func_end - 5:func_end] == ".join" else func_end - max_eager_func_end_len - 1), func_end)
        if func_match is None:
            continue
        start = func_match.start()
        if in_parens:
            start -= 1
        # (as in f.list(...), f"...".join(...), or f(list)(...))
        if not (in_parens and code[start:start + 1] != "(") and (not start or before_call_regex.match(code, start - 1) is None):
            found.append((start, func_match.group(1) or "join", match.end()))
    return found


def convert_eager_calls(comp, code):
    """Turn the calls in the given compiled code that use up a map, filter, or generator expression right away into comprehensions."""
    has_eager_f_strs = any(find_eager_calls(expr) for exprs in comp.f_str_exprs.values() for expr in exprs) or any(
        find_eager_calls(expr) for expr in comp.passthrough_exprs.values()
    )
    return EagerCallConverter(comp, code, has_eager_f_strs).convert()

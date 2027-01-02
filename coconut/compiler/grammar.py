#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude, Adam Forest (ad4mf06), Sam (esvanha), nae3x, Anton (anki-code)
License: Apache 2.0
Description: Defines the Coconut grammar.
"""

# Table of Contents:
#   - Imports
#   - Helpers
#   - Handlers
#   - Main Grammar
#   - Extra Grammar
#   - Tracing

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import defaultdict, OrderedDict
from contextlib import contextmanager
from coconut.root import _coconut_partial as partial
from coconut._pyparsing import (
    USE_LINE_BY_LINE,
    Empty,
    Forward,
    Group,
    Literal,
    OneOrMore,
    Optional,
    StringEnd,
    Word,
    ZeroOrMore,
    hexnums,
    nums,
    originalTextFor,
    FollowedBy,
    NoMatch,
    restOfLine,
)

from coconut.util import (
    memoize,
    get_clock_time,
    keydefaultdict,
    assert_remove_prefix,
    lazy_regex,
)
from coconut.exceptions import (
    CoconutInternalException,
    CoconutDeferredSyntaxError,
)
from coconut.terminal import (
    trace,  # NOQA
    internal_assert,
)
from coconut.constants import (
    default_whitespace_chars,
    non_syntactic_newline,
    openindent,
    closeindent,
    str_chars,
    strwrapper,
    unwrapper,
    lnwrapper,
    funcwrapper,
    keyword_vars,
    pure_mutating_methods,
    const_vars,
    reserved_vars,
    func_var,
    lazy_item_var,
    untcoable_funcs,
    untcoable_header_funcs,
    tco_unneeded_funcs,
    tco_unneeded_header_funcs,
    early_passthrough_wrapper,
    new_operators,
    wildcard,
    op_func_protocols,
    reserved_prefix,
    custom_op_var,
    update_op_funcs,
    reserved_compiler_symbols,
    reserved_command_symbols,
)
from coconut.compiler.util import (
    ln_marker_pattern,
    combine,
    has_assignment_expr,
    has_none_aware_temp_var,
    none_aware_list_regex,
    async_or_await_regex,
    own_yield_or_await,
    find_comp_clauses,
    find_first_comp_iterable,
    free_names_in_expr,
    attach,
    add_list_spacing,
    fixto,
    addspace,
    condense,
    maybeparens,
    tokenlist,
    interleaved_tokenlist,
    itemlist,
    longest,
    ReusableNotAny,
    disable_inside,
    disable_outside,
    disable_unbracketed_inside,
    split_trailing_indent,
    split_leading_indent,
    collapse_indents,
    base_keyword,
    disallow_keywords,
    regex_item,
    nested_brackets,
    nested_brackets_pattern,
    LastIndentedBlock,
    FirstOnLine,
    TypeExprKeyword,
    CompAhead,
    DestructuringAhead,
    InStatementAhead,
    WhereAhead,
    NamedTupleAhead,
    PythonNameAhead,
    stores_loc_item,
    invalid_syntax,
    skip_to_in_line,
    labeled_group,
    any_keyword_in,
    any_char,
    any_len_perm,
    any_len_perm_at_least_one,
    lazy_compile_regex,
    always_match,
    caseless_literal,
    using_fast_grammar_methods,
    disambiguate_literal,
    any_of,
    StartOfStrGrammar,
    tuple_str_of,
    alternatives,
    alternative,
    whole_pattern,
    strip_enclosing_parens,
    get_raise_call,
    split_at_top_level,
)
from coconut.compiler.parse_errors import (
    misplaced_match_expr_else,
    match_expr_else_message,
    match_expr_where_without_colon,
    match_expr_stmt_message,
    assign_def_return_message,
    case_block_missing_def,
    case_def_header_message,
    enclosing_header,
    strip_line,
    line_bounds,
)


# end: IMPORTS
# -----------------------------------------------------------------------------------------------------------------------
# HELPERS:
# -----------------------------------------------------------------------------------------------------------------------

# memoize some pyparsing functions for better packrat parsing
Literal = memoize()(Literal)
Optional = memoize()(Optional)


def implicit_partial_split(tokens):
    """Split the tokens of an attribute access, method call, and/or indexing implicit partial (e.g. .a[0].b(x)) into
    its steps, in the order they're applied to its argument, each one of:
        - ("attr", name) for .name,
        - ("call", name, args) for .name(args) (where args is "" if there aren't any), and
        - ("index", op, args) for [args] or $[args] (where op is "[" or "$[")."""
    steps = []
    for tok in tokens:
        if isinstance(tok, str):  # .name
            steps.append(("attr", tok))
        elif tok[0] == "(":  # the (args) of a call of the name before it
            internal_assert(steps and steps[-1][0] == "attr" and len(tok) <= 2, "invalid implicit partial method call tokens", tokens)
            steps[-1] = ("call", steps[-1][1], tok[1] if len(tok) == 2 else "")
        elif tok[0] in ("[", "$[") and len(tok) == 2:  # [args] or $[args]
            op, args = tok
            steps.append(("index", op, args))
        else:
            raise CoconutInternalException("invalid implicit partial tokens", tokens)
    internal_assert(steps, "invalid implicit partial tokens", tokens)
    return steps


def implicit_partial_pieces(steps):
    """Group the steps of an implicit partial (see implicit_partial_split) into the simple implicit partials that it's
    the forward composition of, each one of:
        - ("attrgetter", name, args) for attributes and then maybe a method call (e.g. .a.b or .a.b(x)), where name
          is a dotted name and args is None if nothing is called, and
        - ("itemgetter", attr, ops_and_args) for maybe attributes and then indexes (e.g. .a.b[0][1] or .$[0]), where
          attr is a dotted name or None and ops_and_args is a list of (op, args).
    An implicit partial that's just one piece is one that needs no composition (see implicit_partial_runtime)."""
    pieces = []
    attrs = []
    for step in steps:
        if step[0] == "attr":
            attrs.append(step[1])
        elif step[0] == "call":
            pieces.append(("attrgetter", ".".join(attrs + [step[1]]), step[2]))
            attrs = []
        elif step[0] == "index":
            # (an index right after another index goes in the same piece)
            if not attrs and pieces and pieces[-1][0] == "itemgetter":
                pieces[-1][2].append(step[1:])
            else:
                pieces.append(("itemgetter", ".".join(attrs) if attrs else None, [step[1:]]))
                attrs = []
        else:
            raise CoconutInternalException("invalid implicit partial step", step)
    if attrs:
        pieces.append(("attrgetter", ".".join(attrs), None))
    return pieces


def implicit_partial_apply(obj, steps, get_attr="{obj}.{attr}".format):
    """Get the code that applies the steps of an implicit partial (see implicit_partial_split) to the object that
    the code obj evaluates to."""
    out = obj
    for step in steps:
        if step[0] == "attr":
            out = get_attr(obj=out, attr=step[1])
        elif step[0] == "call":
            out = get_attr(obj=out, attr=step[1]) + "(" + step[2] + ")"
        elif step[1] == "[":
            out += "[" + step[2] + "]"
        elif step[1] == "$[":
            out = "_coconut_iter_getitem(" + out + ", (" + step[2] + "))"
        else:
            raise CoconutInternalException("invalid implicit partial step", step)
    return out


def implicit_partial_display(steps):
    """Get how to show an implicit partial with the given steps (see implicit_partial_split) in messages."""
    out = ""
    for step in steps:
        if step[0] == "attr":
            out += "." + step[1]
        elif step[0] == "call":
            out += "." + step[1] + ("(...)" if step[2] else "()")
        else:
            out += step[1] + "...]"
    return out if out.startswith(".") else "." + out


def infix_error(tokens):
    """Raise inner infix error."""
    raise CoconutInternalException("invalid inner infix tokens", tokens)


def get_infix_items(tokens, callback=infix_error):
    """Perform infix token processing.

    Takes a callback that (takes infix tokens and returns a string) to handle inner infix calls.
    """
    internal_assert(len(tokens) >= 3, "invalid infix tokens", tokens)
    (arg1, func, arg2), tokens = tokens[:3], tokens[3:]
    args = list(arg1) + list(arg2)
    while tokens:
        args = [callback([args, func, []])]
        (func, newarg), tokens = tokens[:2], tokens[2:]
        args += list(newarg)
    return func, args


def pipe_info(op):
    """Returns (direction, stars, None-aware) where direction is 'forwards' or 'backwards'.
    Works with normal pipe operators and composition pipe operators."""
    none_aware = "?" in op
    stars = op.count("*")
    if not 0 <= stars <= 2:
        raise CoconutInternalException("invalid stars in pipe operator", op)
    if ">" in op:
        direction = "forwards"
    elif "<" in op:
        direction = "backwards"
    else:
        raise CoconutInternalException("invalid direction in pipe operator", op)
    return direction, stars, none_aware


def arg_span_regex(arg_regex, name=None):
    """Get a span_regex for a CoconutDeferredSyntaxError about the argument in an argument list matching arg_regex,
    or, if name is given, the argument written as arg_regex followed by name (or None if name isn't a plain name)."""
    if name is not None:
        if not isinstance(name, str) or not plain_name_regex.match(name):
            return None
        arg_regex += r"[ \t\f]*" + re.escape(name)
    return r"[(,][ \t\f]*(" + arg_regex + r")(?![\w.])"


def split_args_list(tokens, loc, check_star_sep=False):
    """Splits function definition arguments.

    Positional-only arguments with default values are included in pos_only_args
    as (arg, default) tuples, the same way they're included in default_args.

    If check_star_sep, a star separator has to have keyword-only arguments after it, as in Python."""
    pos_only_args = []
    req_args = []
    default_args = []
    star_arg = None
    kwd_only_args = []
    dubstar_arg = None
    pos = 0
    saw_slash = False
    saw_star_sep = False
    slash_span_regex = arg_span_regex("/")
    for arg in tokens:
        # only the first two components matter; if there's a third it's a typedef
        arg = arg[:2]

        if len(arg) == 1:
            if arg[0] == "*":
                # star sep (pos = 2)
                if pos >= 2:
                    raise CoconutDeferredSyntaxError(
                        "star separator at invalid position in function definition",
                        loc,
                        # (the separator, which is after a star argument or another separator)
                        r"\*.*?[(,][ \t\f]*(\*)(?=[ \t\f]*[,)])",
                    )
                pos = 2
                saw_star_sep = True
            elif arg[0] == "/":
                # slash sep (pos = 0, or pos = 1 after positional-only arguments with defaults)
                if pos > 1:
                    raise CoconutDeferredSyntaxError("slash separator at invalid position in function definition", loc, slash_span_regex)
                if saw_slash:
                    raise CoconutDeferredSyntaxError(
                        "only one slash separator allowed in function definition",
                        loc,
                        # (the second separator)
                        r"[(,][ \t\f]*/[ \t\f]*,.*?[(,][ \t\f]*(/)(?=[ \t\f]*[,)])",
                    )
                if not req_args and not default_args:
                    raise CoconutDeferredSyntaxError("slash separator must come after arguments to mark as positional-only", loc, slash_span_regex)
                saw_slash = True
                pos_only_args = req_args + default_args
                req_args = []
                default_args = []
            else:
                # pos arg (pos = 0)
                if pos == 0:
                    req_args.append(arg[0])
                # kwd only arg (pos = 2)
                elif pos == 2:
                    kwd_only_args.append((arg[0], None))
                else:
                    raise CoconutDeferredSyntaxError(
                        "non-default arguments must come first or after star argument/separator",
                        loc,
                        arg_span_regex("", arg[0]),
                    )

        else:
            internal_assert(arg[1] is not None, "invalid arg[1] in split_args_list", arg)

            if arg[0] == "*":
                # star arg (pos = 2)
                if pos >= 2:
                    raise CoconutDeferredSyntaxError("star argument at invalid position in function definition", loc, arg_span_regex(r"\*", arg[1]))
                pos = 2
                star_arg = arg[1]
            elif arg[0] == "**":
                # dub star arg (pos = 3)
                if pos == 3:
                    raise CoconutDeferredSyntaxError(
                        "double star argument at invalid position in function definition",
                        loc,
                        arg_span_regex(r"\*\*", arg[1]),
                    )
                pos = 3
                dubstar_arg = arg[1]
            else:
                # def arg (pos = 1)
                if pos <= 1:
                    pos = 1
                    default_args.append((arg[0], arg[1]))
                # kwd only arg (pos = 2)
                elif pos <= 2:
                    pos = 2
                    kwd_only_args.append((arg[0], arg[1]))
                else:
                    raise CoconutDeferredSyntaxError("invalid default argument in function definition", loc)

    if check_star_sep and saw_star_sep and not kwd_only_args:
        raise CoconutDeferredSyntaxError("star separator must come before keyword-only arguments in function definition", loc, arg_span_regex(r"\*"))

    return pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg


def get_pos_args(tokens, loc):
    """Get the arguments that split_args_list gives that can be passed positionally."""
    pos_only_args, req_args, default_args, _, _, _ = split_args_list(tokens, loc)
    return pos_only_args + req_args + default_args


def has_default(arg):
    """Determine if an argument from the pos_only_args of split_args_list has a default value."""
    return isinstance(arg, tuple)


# end: HELPERS
# -----------------------------------------------------------------------------------------------------------------------
# HANDLERS:
# -----------------------------------------------------------------------------------------------------------------------


def add_parens_handle(tokens):
    """Add parentheses."""
    item, = tokens
    return "(" + item + ")"


def add_bracks_handle(tokens):
    """Add brackets."""
    item, = tokens
    return "[" + item + "]"


collapse_non_syntactic_newlines_regex = lazy_regex(re.escape(non_syntactic_newline) + r"[ \t]*")


def collapse_non_syntactic_newlines_handle(tokens):
    """Collapse line continuations in raw text into single spaces.

    Raw text (e.g. xonsh shell commands) is passed through verbatim, so any line continuations in it,
    which are represented by non_syntactic_newline, need to be collapsed, otherwise they'd be expanded
    back out into (indented) separate lines without their original backslashes.
    (Based on anki-code's fix in #905.)"""
    item, = tokens
    return collapse_non_syntactic_newlines_regex.sub(" ", item)


def strip_parens_handle(tokens):
    """Strip parentheses."""
    item, = tokens
    internal_assert(item.startswith("(") and item.endswith(")"), "invalid strip_parens tokens", tokens)
    return item[1:-1]


def strip_in_parens_handle(tokens):
    """Strip any whitespace right inside of parentheses."""
    return "(" + strip_parens_handle(tokens).strip() + ")"


# the compiled code of a (. matches <pattern>) section (see Compiler.matches_test_handle), whose group is its function
matches_section_regex = lazy_regex(
    r"\(*(?:_coconut\.\w+\([^()]*\) if TYPE_CHECKING else |not TYPE_CHECKING and \()?(_coconut_matches(?:_section)?_[0-9]+)"
    r"(?:,\) or \(_coconut\.\w+\([^()]*\),\)\)\[0\])?\)*\Z"
)


def composed_func_code(func):
    """Get the code to use for a function that another function is composed with, given its compiled code.

    Pyright takes a composition to have the type that its last function returns, so, for a (. matches <pattern>) section, which
    says what its argument is, it'd take the composition to say what its own argument is (e.g. .x ..> (. matches P()) to say
    that what it's given is a P, not that its .x is), so type checkers see one that just returns a bool instead."""
    match = matches_section_regex.match(func)
    if not match:
        return func
    return "((lambda _coconut_obj: _coconut.bool({func}(_coconut_obj))) if TYPE_CHECKING else {func})".format(func=match.group(1))


def comp_pipe_handle(loc, tokens):
    """Process pipe function composition."""
    internal_assert(len(tokens) >= 3 and len(tokens) % 2 == 1, "invalid composition pipe tokens", tokens)
    funcs = [tokens[0]]
    info_per_func = []
    direction = None
    for i in range(1, len(tokens), 2):
        op, fn = tokens[i], tokens[i + 1]
        new_direction, stars, none_aware = pipe_info(op)
        if direction is None:
            direction = new_direction
        elif new_direction != direction:
            raise CoconutDeferredSyntaxError("cannot mix function composition pipe operators with different directions", loc)
        funcs.append(fn)
        info_per_func.append((stars, none_aware))
    if direction == "backwards":
        funcs.reverse()
        info_per_func.reverse()
    merged = merge_update_sections([(funcs[0], None)] + list(zip(funcs[1:], info_per_func)))
    (func, _), func_infos = merged[0], merged[1:]
    if not func_infos:
        return func
    return "_coconut_base_compose(" + func + ", " + ", ".join(
        "(%s, %s, %s)" % (composed_func_code(f), stars, none_aware) for f, (stars, none_aware) in func_infos
    ) + ")"


class NoneCoalesceResult(str):
    """The compiled code of an (unparenthesized) None-coalescing expression, marked as such so that
    the operators around it can warn that Python 3.16 (and Coconut v4) give ?? a lower precedence."""

    def __new__(cls, code, loc):
        self = super(NoneCoalesceResult, cls).__new__(cls, code)
        self.loc = loc
        return self


class ImplicitPartialResult(str):
    """The compiled code of an attribute access or indexing implicit partial (e.g. .x or .[0]), marked as such
    (along with how to show it in messages) so that comparisons with one (e.g. .x == 1) can be caught."""

    def __new__(cls, code, display=None):
        self = super(ImplicitPartialResult, cls).__new__(cls, code)
        self.display = display
        return self


class PlaceholderPartialResult(str):
    """The compiled code of a partial with one positional '?' (e.g. f$(?, x)), marked as such, along with the function, its
    arguments before and after the '?' (as in a call), and the values of the ones after it, so that piping something into
    one can be compiled to a call of the function."""

    def __new__(cls, code, func, args_before, args_after, values_after):
        self = super(PlaceholderPartialResult, cls).__new__(cls, code)
        self.func = func
        self.args_before = args_before
        self.args_after = args_after
        self.values_after = values_after
        return self


lambda_keyword_regex = lazy_regex(r"\blambda\b")


# the built-ins whose partials (e.g. map$(.+1)) compile to _coconut_builtin_partial, which is _coconut_partial at
#  runtime but which type checkers give types that check the function against the iterables each call gives (where
#  their own support for functools.partial doesn't work for overloaded functions like map given overloaded or generic
#  functions like str or (.+1), with which pyright made e.g. map$(.+1)([1]) an error), or, for zip, just to make
#  pyright faster
builtin_partial_funcs = (
    "map",
    "filter",
    "takewhile",
    "starmap",
    "scan",
    "zip",
)


def partial_func_for(args, func=None):
    """Get the name of the partial function for partially applying the given compiled function to the given compiled
    arguments.

    Type checkers check functools.partial's arguments against the function's parameters, which gives the parameters
    of a lambda in them the function's type variables before anything has solved them (making e.g. x + 1 in
    map$(x => x + 1) an error), so a partial with a lambda in its arguments uses _coconut_lambda_partial, which is
    _coconut_partial at runtime but whose arguments type checkers don't check against the function's parameters."""
    if lambda_keyword_regex.search(args):
        return "_coconut_lambda_partial"
    if func in builtin_partial_funcs:
        return "_coconut_builtin_partial"
    return "_coconut_partial"


# the compiled operator functions whose left operator sections (e.g. (1+.)) compile to _coconut_left_section, which is
#  _coconut_partial at runtime but which type checkers give the types the operators give (as for right operator
#  sections), where they'd otherwise check them as partials (which pyright types well but mypy doesn't, and whose
#  __call__ could match TypeGuard overloads, e.g. making xs |> filter$(0 < .) a filter of Any in pyright)
left_section_ops = (
    "_coconut.operator.add",
    "_coconut_minus",
    "_coconut.operator.mul",
    "_coconut.operator.mod",
    "_coconut.operator.truediv",
    "_coconut.operator.floordiv",
    "_coconut.operator.pow",
    "_coconut.operator.and_",
    "_coconut.operator.or_",
    "_coconut.operator.xor",
    "_coconut.operator.lshift",
    "_coconut.operator.rshift",
    "_coconut.operator.lt",
    "_coconut.operator.le",
    "_coconut.operator.gt",
    "_coconut.operator.ge",
    "_coconut.operator.eq",
    "_coconut.operator.ne",
)


# the compiled operator functions that are exactly their infix operators, so that piping into one of their sections,
#  as in 3 |> (.**2), can compile to the operator itself, as in ((3) ** (2)), which is faster and which type checkers
#  type better than the operator function (e.g. operator.pow and operator.lt return Any in typeshed) (not 'and', 'or',
#  or '??', which would short-circuit their second operand, '@', which isn't syntax on all targets, or 'is' and
#  'is not', whose operator functions are already typed well and which Python warns about with literals)
infix_ops_for_funcs = {
    "_coconut.operator.add": "+",
    "_coconut_minus": "-",
    "_coconut.operator.mul": "*",
    "_coconut.operator.mod": "%",
    "_coconut.operator.truediv": "/",
    "_coconut.operator.floordiv": "//",
    "_coconut.operator.pow": "**",
    "_coconut.operator.and_": "&",
    "_coconut.operator.or_": "|",
    "_coconut.operator.xor": "^",
    "_coconut.operator.lshift": "<<",
    "_coconut.operator.rshift": ">>",
    "_coconut.operator.lt": "<",
    "_coconut.operator.le": "<=",
    "_coconut.operator.gt": ">",
    "_coconut.operator.ge": ">=",
    "_coconut.operator.eq": "==",
    "_coconut.operator.ne": "!=",
    "_coconut_in": "in",
    "_coconut_not_in": "not in",
}


def left_section_func_for(op, arg):
    """Get the name of the partial function for the left operator section of the given compiled operator function
    and argument (e.g. _coconut.operator.add and 1 for (1+.))."""
    partial_func = partial_func_for(arg)
    if partial_func == "_coconut_partial" and op in left_section_ops:
        return "_coconut_left_section"
    return partial_func


def attrgetter_runtime_funcs(name, args):
    """Get the code for the attrgetter and/or methodcaller that, applied in order, implement the given (mangled) attributes
    and then maybe method call (where args is None if nothing is called) at runtime."""
    if args is None:
        return ['_coconut.operator.attrgetter("' + name + '")']
    elif "." in name:
        attr, method = name.rsplit(".", 1)
        return attrgetter_runtime_funcs(attr, None) + attrgetter_runtime_funcs(method, args)
    elif args == "":
        return ['_coconut.operator.methodcaller("' + name + '")']
    else:
        return ['_coconut.operator.methodcaller("' + name + '", ' + args + ")"]


plain_name_regex = lazy_regex(r"^[A-Za-z_][A-Za-z0-9_]*$")


def disallow_yield_and_await(code, loc, where, reason):
    """Raise an error if the given compiled code from where in the source, which gets compiled into a function of its own for
    the given reason, has a yield or await in it, which would be part of that function rather than of the one that it's in."""
    kwd = own_yield_or_await(code)
    if kwd is not None:
        raise CoconutDeferredSyntaxError(
            "'{kwd}' can't be used in {where}, since {reason} (assign what it gives to a variable first)".format(kwd=kwd, where=where, reason=reason),
            loc,
            r"\b" + kwd.split()[0] + r"\b",
        )


stmt_lambda_name_regex = lazy_regex(r"\b" + reserved_prefix + r"_lambda_[0-9]+\b")


type_expr_name_regex = lazy_regex(r"\b" + reserved_prefix + r"_type_expr_[0-9]+\b")


def make_lambda(body, params="", in_class=False):
    """Get the code for a lambda with the given compiled body that Coconut makes for code that isn't in one.

    The functions of the statement lambdas in the body are defaults, as they're defined outside of the lambda, which
    couldn't see them in a class body, and could only see the ones of the last iteration in a loop. So are the lists that
    None-aware operators in the body put values in below Python 3.8 (see Compiler.none_aware_code), and, if what's defined
    outside of the lambda is in a class body (in_class), the type expressions in the body."""
    for name in OrderedDict.fromkeys(
        stmt_lambda_name_regex.findall(body)
        + none_aware_list_regex.findall(body)
        + (type_expr_name_regex.findall(body) if in_class else []),
    ):
        params += (", " if params else "") + name + "=" + name
    return "lambda" + (" " + params if params else "") + ": " + body


def make_lazy_list(loc, tokens, show_code, in_class=False, eager_names=False, class_vars=None, unpack=False):
    """Make a lazy list, where show_code (Compiler.with_f_str_exprs) gets the code to check for what can't be in one.

    If in_class, code added before the statement that it's in goes in a class body (see make_lambda).

    If unpack, tokens are iterables of the lazy list's items, rather than the items themselves.

    If eager_names, operands that are just names are looked up immediately if they're
    defined (there's no benefit to delaying the lookup, and doing so would make e.g.
    'x = x :: y' refer to itself), but are still looked up lazily if they aren't yet
    defined (so that e.g. 'xs = [1] :: xs' can still refer to itself). A lambda can't see
    the variables of a class body, so they have to be looked up outside of it if that's where
    the operands are evaluated, in which case class_vars are the names of the ones that are
    known to be defined (otherwise None)."""
    if len(tokens) == 0:
        # (which is what reiterable gives for one)
        return "()"
    else:
        for tok in tokens:
            disallow_yield_and_await(show_code(tok), loc, "a lazy list or '::' chain", "what's in one is only evaluated once it's needed")
        lambda_exprs = ", ".join(
            (
                "(lambda " + tok + ": lambda: " + tok + ")(" + tok + ")"
                if eager_names and tok in (class_vars or ())
                else "_coconut_eager_thunk(lambda: " + tok + ("" if class_vars is None else ", _coconut.locals()") + ")"
                if eager_names and plain_name_regex.match(tok) and tok not in keyword_vars
                else make_lambda(tok, in_class=in_class)
            ) for tok in tokens
        )
        shown_exprs = show_code(lambda_exprs)
        # := changes meaning inside lambdas, so we must disallow it when wrapping
        #  user expressions in lambdas
        if has_assignment_expr(shown_exprs):
            raise CoconutDeferredSyntaxError("illegal assignment expression in lazy list or chain expression", loc)
        funcs = "(" + lambda_exprs + ("," if len(tokens) == 1 else "") + ")"
        # the None-aware operators' temporary variables are fine inside the lambdas, but not in a comprehension's iterable (and
        #  type checkers take exponentially long to check the lambdas if they're given to something overloaded, like map)
        has_temp_var = has_none_aware_temp_var(shown_exprs)
        funcs_expr = func_var + "s" if has_temp_var else funcs
        if unpack:
            items = "{item_var} for {func_var} in {funcs} for {item_var} in {func_var}()".format(
                item_var=lazy_item_var,
                func_var=func_var,
                funcs=funcs_expr,
            )
        else:
            items = func_var + "() for " + func_var + " in " + funcs_expr
        if has_temp_var:
            items = "(lambda " + func_var + "s: (" + items + "))(" + funcs + ")"
        return "_coconut_lazy_list(" + items + ")"


def make_lazy_comp(loc, comp, show_code, in_class=False):
    """Make a lazy list from a comprehension (see make_lazy_list for show_code and in_class)."""
    shown_comp = show_code(comp)
    comp_kwd = own_yield_or_await(shown_comp)
    if async_or_await_regex.search(shown_comp) or comp_kwd == "await":
        raise CoconutDeferredSyntaxError("lazy lists can't be asynchronous, since they're only evaluated once they're needed (use a list comprehension or an asynchronous generator instead)", loc)
    if comp_kwd == "yield":
        raise CoconutDeferredSyntaxError("'yield' inside lazy list comprehension", loc)
    own_clauses, _ = find_comp_clauses(comp)
    start, end = find_first_comp_iterable(own_clauses, comp)
    # generator expressions evaluate their first iterable immediately, outside of the comprehension, so that has to be delayed
    #  with a lambda (which is also created outside of the comprehension, so that it can't see the comprehension's variables)
    first_for = next(loc for kwd, _, loc in own_clauses if kwd == "for")
    # (the generator expression has its own parentheses since otherwise Pyright, which doesn't support native unpacking in
    #  comprehensions, can't tell that it's a generator expression at all when elem is unpacked on --target 3.15)
    return "_coconut_lazy_list(({elem}for {func_var} in ({iterable_lambda},) {target} {func_var}(){rest}))".format(
        func_var=func_var,
        elem=comp[:first_for],
        target=comp[first_for:start],
        iterable_lambda=make_lambda(comp[start:end].strip(), in_class=in_class),
        rest=" " + comp[end:] if comp[end:] else "",
    )


def op_funcdef_handle(tokens):
    """Process infix defs."""
    func, base_args = get_infix_items(tokens)
    args = []
    if base_args:
        for arg in base_args[:-1]:
            rstrip_arg = arg.rstrip()
            if not rstrip_arg.endswith(unwrapper):
                if not rstrip_arg.endswith(","):
                    arg += ", "
                elif arg.endswith(","):
                    arg += " "
            args.append(arg)
        last_arg = base_args[-1]
        rstrip_last_arg = last_arg.rstrip()
        if rstrip_last_arg.endswith(","):
            last_arg = rstrip_last_arg[:-1].rstrip()
        args.append(last_arg)
    return func + "(" + "".join(args) + ")"


def lambdef_handle(tokens):
    """Process lambda calls."""
    if len(tokens) == 0:
        return "lambda:"
    elif len(tokens) == 1:
        return "lambda " + tokens[0] + ":"
    else:
        raise CoconutInternalException("invalid lambda tokens", tokens)


def implicit_lambdef_handle(tokens):
    """Process implicit lambdas (=> <body>), which are (_=None) => <body>.

    MyPy only gives a lambda's parameters types from where it's used when the lambda's parameters are of the same kinds as
    what's expected there (e.g. a required positional parameter for map), so the lambda is passed to _coconut_implicit_lambda,
    which returns it at runtime but whose stub gives it type (...) -> <body type> (such that it can be called with or
    without an argument); if the body uses _, though (and not just that of a lambda or comprehension inside it), type
    checkers instead see a lambda that takes exactly one argument, which they give a type from where it's used (e.g. making
    xs |> map$(=> _ + 1) |> list a list of what _ + 1 gives)."""
    body, = tokens
    runtime = "_coconut_implicit_lambda(lambda _=None: " + body + ")"
    if wildcard in free_names_in_expr(body):
        return "((lambda _: " + body + ") if TYPE_CHECKING else " + runtime + ")"
    return runtime


def typedef_callable_handle(loc, tokens):
    """Process -> to Callable inside type annotations."""
    if len(tokens) == 2:
        async_kwd, ret_typedef = tokens
        args_typedef = "..."
    elif len(tokens) == 3:
        async_kwd, args_tokens, ret_typedef = tokens
        args = []
        paramspec = None
        ellipsis = None
        for arg_toks in args_tokens:
            if paramspec is not None:
                raise CoconutDeferredSyntaxError("only the last Callable parameter may be a ParamSpec", loc)
            elif ellipsis is not None:
                raise CoconutDeferredSyntaxError("if Callable parameters contain an ellipsis, they must be only an ellipsis", loc)
            elif "arg" in arg_toks:
                arg, = arg_toks
                args.append(arg)
            elif "paramspec" in arg_toks:
                paramspec, = arg_toks
            elif "ellipsis" in arg_toks:
                if args or paramspec is not None:
                    raise CoconutDeferredSyntaxError("if Callable parameters contain an ellipsis, they must be only an ellipsis", loc)
                ellipsis, = arg_toks
            else:
                raise CoconutInternalException("invalid typedef_callable arg tokens", arg_toks)
        if ellipsis is not None:
            args_typedef = ellipsis
        elif paramspec is None:
            args_typedef = "[" + ", ".join(args) + "]"
        elif not args:
            args_typedef = paramspec
        else:
            args_typedef = "_coconut.typing.Concatenate[" + ", ".join(args) + ", " + paramspec + "]"
    else:
        raise CoconutInternalException("invalid Callable typedef tokens", tokens)
    if async_kwd:
        internal_assert(async_kwd == "async", "invalid typedef_callable async kwd", async_kwd)
        ret_typedef = "_coconut.typing.Awaitable[" + ret_typedef + "]"
    return "_coconut.typing.Callable[" + args_typedef + ", " + ret_typedef + "]"


def make_suite_handle(tokens):
    """Make simple statements into suites."""
    suite, = tokens
    return "\n" + openindent + suite + closeindent


def implicit_return_handle(tokens):
    """Add an implicit return."""
    expr, = tokens
    return get_raise_call(expr) or "return " + expr


def math_funcdef_handle(tokens):
    """Process assignment function definition."""
    funcdef, suite = tokens
    return funcdef + ("" if suite.startswith("\n") else " ") + suite


def except_handle(tokens):
    """Process except statements."""
    if len(tokens) == 2:
        except_kwd, errs = tokens
        asname = None
    elif len(tokens) == 3:
        except_kwd, errs, asname = tokens
    else:
        raise CoconutInternalException("invalid except tokens", tokens)

    out = except_kwd + " " + errs
    if asname is not None:
        out += " as " + asname
    return out


def subscriptgroup_handle(tokens):
    """Process subscriptgroups."""
    internal_assert(0 < len(tokens) <= 3, "invalid slice args", tokens)
    args = []
    for arg in tokens:
        if not arg:
            arg = "None"
        args.append(arg)
    if len(args) == 1:
        return args[0]
    else:
        return "_coconut.slice(" + ", ".join(args) + ")"


def itemgetter_runtime(attr, ops_and_args, composed=False):
    """Get the code for the object that implements an implicit itemgetter partial (with its attributes mangled) at runtime,
    where composed is whether it's one of the pieces of a longer implicit partial (see implicit_partial_runtime)."""
    # (as a piece of a longer implicit partial, even a single index is Coconut's own indexing object, whose stub is a
    #  function of anything, since the stubs of the others are overloaded for calling them directly, so a composition
    #  of one would get the type of its first overload, which only takes tuples, and that's the type that type checkers
    #  go by when there's no TYPE_CHECKING lambda, and that MyPy, which checks both branches, unions the lambda's type with)
    if attr is None and len(ops_and_args) == 1 and not composed:
        (op, args), = ops_and_args
        if op == "[":
            return "_coconut.operator.itemgetter((" + args + "))"
        elif op == "$[":
            return "_coconut_partial(_coconut_iter_getitem, index=(" + args + "))"
        else:
            raise CoconutInternalException("invalid implicit itemgetter type", op)
    else:
        return "_coconut_attritemgetter({attr}, {is_iter_and_items})".format(
            attr=repr(attr),
            is_iter_and_items=", ".join("({is_iter}, ({item}))".format(is_iter=op == "$[", item=args) for op, args in ops_and_args),
        )


def implicit_partial_runtime(pieces, mangle_attr):
    """Get the code for the object that implements an implicit partial made of the given pieces (see
    implicit_partial_pieces) at runtime: operator.attrgetter, operator.methodcaller, operator.itemgetter, or one of
    Coconut's own indexing objects if there's only one piece, or else the forward composition of the pieces' attrgetters,
    methodcallers, and indexing objects, in order (all of which, unlike a lambda, can be pickled, and show what they do
    in their repr). mangle_attr gets what Python calls an attribute (see Compiler.mangle_attr)."""
    funcs = []
    for piece in pieces:
        if piece[0] == "attrgetter":
            funcs.extend(attrgetter_runtime_funcs(mangle_attr(piece[1]), piece[2]))
        elif piece[0] == "itemgetter":
            funcs.append(itemgetter_runtime(None if piece[1] is None else mangle_attr(piece[1]), piece[2], composed=len(pieces) > 1))
        else:
            raise CoconutInternalException("invalid implicit partial piece", piece)
    if len(funcs) == 1:
        return funcs[0]
    return "_coconut_forward_compose(" + ", ".join(funcs) + ")"


def class_suite_handle(tokens):
    """Process implicit pass in class suite."""
    newline, = tokens
    return ": pass" + newline


def simple_kwd_assign_handle(tokens):
    """Process inline nonlocal and global statements."""
    if len(tokens) == 1:
        return tokens[0]
    elif len(tokens) == 2:
        return tokens[0] + "\n" + tokens[0] + " = " + tokens[1]
    else:
        raise CoconutInternalException("invalid in-line nonlocal / global tokens", tokens)


simple_kwd_assign_handle.ignore_one_token = True


def compose_expr_handle(tokens):
    """Process function composition."""
    if len(tokens) == 1:
        return tokens[0]
    internal_assert(len(tokens) >= 1, "invalid function composition tokens", tokens)
    funcs = [func for func, _ in merge_update_sections([(func, (0, False)) for func in reversed(tokens)])]
    if len(funcs) == 1:
        return funcs[0]
    return "_coconut_forward_compose(" + ", ".join(funcs) + ")"


compose_expr_handle.ignore_one_token = True


def tco_return_handle(tokens):
    """Process tail-call-optimizable return statements."""
    internal_assert(len(tokens) >= 1, "invalid tail-call-optimizable return statement tokens", tokens)
    return "return _coconut_tail_call_of(" + tokens[0] + ")(" + ", ".join(tokens[1:]) + ")"


# (looking for the marker before looking for the number after it is much faster than looking for both everywhere)
ln_number_regex = lazy_compile_regex(re.escape(lnwrapper) + r"(?=([0-9]+))" + assert_remove_prefix(ln_marker_pattern, re.escape(lnwrapper)))


def join_match_funcdef(tokens):
    """Join the pieces of a pattern-matching function together."""
    if len(tokens) == 3:
        (before_colon, after_docstring), colon, body = tokens
        docstring = None
    elif len(tokens) == 4:
        (before_colon, after_docstring), colon, docstring, body = tokens
    else:
        raise CoconutInternalException("invalid match def joining tokens", tokens)
    # after_docstring and body are their own self-contained suites, but we
    # expect them to both be one suite, so we have to join them together
    after_docstring, dedent = split_trailing_indent(after_docstring)
    if docstring is not None:
        # after_docstring has the def's line number, so the body has to go back to the docstring's
        #  (otherwise lines in the body without their own line numbers would get the def's next line's)
        docstring_lns = [int(ln) for ln in ln_number_regex.findall(docstring)]
        if docstring_lns:
            after_docstring += "\n" + lnwrapper + str(max(docstring_lns)) + unwrapper
    indent, body = split_leading_indent(body)
    indentation = collapse_indents(dedent + indent)
    return (
        before_colon
        + colon + "\n"
        + (openindent + docstring + closeindent if docstring is not None else "")
        + after_docstring
        + indentation
        + body
    )


def alt_ternary_handle(tokens):
    """Handle if ... then ... else ternary operator."""
    cond, if_true, if_false = tokens
    return "{if_true} if {cond} else {if_false}".format(cond=cond, if_true=if_true, if_false=if_false)


def right_section_code(op, arg):
    """Get the code for a right operator section, as in (. - 1), with the given compiled operator function and argument."""
    return "_coconut_complex_partial(" + op + ", {1: " + arg + "}, 2, ())"


def partial_op_item_handle(tokens):
    """Handle operator function implicit partials."""
    tok_grp, = tokens
    if "left partial" in tok_grp:
        _, arg, _, op, _ = tok_grp
        return left_section_func_for(op, arg) + "(" + op + ", " + arg + ")"
    elif "right partial" in tok_grp:
        _, op, _, arg, _ = tok_grp
        return right_section_code(op, arg)
    else:
        raise CoconutInternalException("invalid operator function implicit partial token group", tok_grp)


def update_section_item(tokens, mangle_attr):
    """Get the (path, op, value) tuple that _coconut_update and _coconut_updater take for an update section,
    where path is a tuple of steps, each either an attribute name or a one-element list of an index. mangle_attr gets what
    Python calls an attribute (see Compiler.mangle_attr)."""
    path, op, value = tokens
    internal_assert(op == "=" or op in update_op_funcs, "invalid update section operator", op)
    steps = []
    for step in path:
        if isinstance(step, str):  # .attr
            steps.append('"' + mangle_attr(step) + '"')
        else:  # [index] or [index, ...]
            indices = [index for index in step if index != ","]
            if len(indices) == 1 and len(step) == 1:
                steps.append("[" + indices[0] + "]")
            else:
                steps.append("[" + tuple_str_of(indices) + "]")
    return "(" + tuple_str_of(steps) + ', "' + op + '", ' + value + ")"


def is_parenthesized(code):
    """Determine whether the given compiled code is a single parenthesized expression, as in (a, b) but not (a) + (b)."""
    return code.startswith("(") and split_at_top_level(code, "", start=1, stop_at=")")[1] == len(code) - 1


def updater_items(code):
    """Get the code of each (path, op, value) tuple of the given compiled function, if it's exactly an update section or
    update sections merged into one (as compiled by Compiler.update_section_handle and merge_update_sections), in any number of
    parentheses, and otherwise None (since Coconut code can't refer to _coconut_updater, only those compile to it)."""
    code = strip_enclosing_parens(code)
    func_start = "_coconut_updater("
    if not code.startswith(func_start):
        return None
    args = code[len(func_start):]
    # (the call has to be all of the code, as opposed to e.g. _coconut_updater(...)(x), so the parenthesis that
    #  opens its arguments has to be the one that the code ends by closing)
    items, end = split_at_top_level(args, ",", stop_at=")")
    if end != len(args) - 1:
        return None
    items = [item.strip() for item in items]
    if not all(is_parenthesized(item) for item in items):
        return None
    return items


def merge_update_sections(funcs_and_infos):
    """Merge each run of update sections that are composed one after another into a single update section, such that,
    as with consecutive update sections in pipes (see Compiler.pipe_handle), (.x = 1) ..> (.y = 2) makes one copy.

    Takes and returns a list of (compiled function, info) pairs, with the functions in the order they're applied,
    where info is how a function is applied to the result of the function before it (as (stars, none_aware), as in
    comp_pipe_handle). Since an update section's value is evaluated when it's created, and _coconut_updater applies its
    updates in order, getting the same result as applying them one at a time, an update section only merges into the one
    before it when it's applied to its result without stars or None-awareness (which, for the first update section of a
    run, can be anything, as it is what the merged update section is applied with)."""
    merged = []
    for func, info in funcs_and_infos:
        items = updater_items(func)
        if items is not None and merged and merged[-1][2] is not None and info == (0, False):
            _, prev_info, prev_items = merged[-1]
            merged[-1] = (None, prev_info, prev_items + items)
        else:
            merged.append((func, info, items))
    return [
        (func if func is not None else "_coconut_updater(" + ", ".join(items) + ")", info)
        for func, info, items in merged
    ]


def partial_arr_concat_handle(tokens):
    """Handle array concatenation operator function implicit partials."""
    tok_grp, = tokens
    if "left arr concat partial" in tok_grp:
        arg, op = tok_grp
        internal_assert(op.lstrip(";") == "", "invalid arr concat op", op)
        return partial_func_for(arg) + "(_coconut_arr_concat_op, " + str(len(op)) + ", " + arg + ")"
    elif "right arr concat partial" in tok_grp:
        op, arg = tok_grp
        internal_assert(op.lstrip(";") == "", "invalid arr concat op", op)
        return "_coconut_complex_partial(_coconut_arr_concat_op, {{0: {dim}, 2: {arg}}}, 3, ())".format(dim=len(op), arg=arg)
    else:
        raise CoconutInternalException("invalid array concatenation operator function implicit partial token group", tok_grp)


def array_literal_handle(loc, tokens):
    """Handle multidimensional array literals."""
    internal_assert(len(tokens) >= 1, "invalid array literal tokens", tokens)

    # find highest-level array literal seperators
    sep_indices_by_level = defaultdict(list)
    for i, tok in enumerate(tokens):
        if tok.lstrip(";") == "":
            sep_indices_by_level[len(tok)].append(i)

    internal_assert(sep_indices_by_level, "no array literal separators in", tokens)

    # split by highest-level seperators
    sep_level = max(sep_indices_by_level)
    pieces = []
    prev_ind = 0
    for sep_ind in sep_indices_by_level[sep_level]:
        pieces.append(tokens[prev_ind:sep_ind])
        prev_ind = sep_ind + 1
    pieces.append(tokens[prev_ind:])

    # get subarrays to stack
    array_elems = []
    for p in pieces:
        if p:
            if p[0].lstrip(";") == "":
                raise CoconutDeferredSyntaxError("invalid initial multidimensional array separator or broken-up multidimensional array concatenation operator function", loc)
            elif len(p) > 1:
                internal_assert(sep_level > 1, "failed to handle array literal tokens", tokens)
                subarr_item = array_literal_handle(loc, p)
            else:
                subarr_item = p[0]
            array_elems.append(subarr_item)

    # if multidimensional array literal is only separators, compile to implicit partial
    if not array_elems:
        if len(pieces) > 2:
            raise CoconutDeferredSyntaxError("invalid empty multidimensional array literal or broken-up multidimensional array concatenation operator function", loc)
        return "_coconut_partial(_coconut_arr_concat_op, " + str(sep_level) + ")"

    # check for initial top-level separators
    if not pieces[0]:
        raise CoconutDeferredSyntaxError("invalid initial multidimensional array separator", loc)

    # build multidimensional array
    return "_coconut_arr_concat_op(" + str(sep_level) + ", " + ", ".join(array_elems) + ")"


def typedef_op_item_handle(loc, tokens):
    """Converts operator functions in type contexts into Protocols."""
    op_name, = tokens
    op_name = op_name.strip("_")
    if op_name.startswith("coconut"):
        op_name = assert_remove_prefix(op_name, "coconut")
    op_name = op_name.lstrip("._")
    if op_name.startswith("operator."):
        op_name = assert_remove_prefix(op_name, "operator.")

    proto = op_func_protocols.get(op_name)
    if proto is None:
        raise CoconutDeferredSyntaxError("operator Protocol for " + repr(op_name) + " operator not supported", loc)

    return proto


def match_before(many_match, match, star, comma, start, end):
    """Make the grammar for a many_match that comes before end, where what end starts with, start, can also be the start of a
    pattern ('in <container>', with or without a 'not', and the deprecated '=<value>'), and so can only be one after a comma if there's another end after
    it, since otherwise, as in 'x, in xs', the comma is a trailing comma."""
    other_elem = ~start + match
    elem_after_comma = other_elem | match + FollowedBy(ZeroOrMore(comma + other_elem) + Optional(comma) + end)
    return many_match + end | whole_pattern(
        labeled_group(
            interleaved_tokenlist(
                star.suppress() + match("capture"),
                elem_after_comma("elem"),
                comma,
                allow_trailing=True,
            ),
            "star",
        )
        | labeled_group(match + ZeroOrMore(comma.suppress() + elem_after_comma) + comma.suppress(), "implicit_tuple")
    )


def in_nested_parens(item, item_start, rparen):
    """Match item in any number of parentheses other than none, where item_start is a regex for what item can start with."""
    in_parens = Forward()
    in_parens <<= regex_item(r"\((?=\s*(?:\(|" + item_start + r"))").suppress() + (item | in_parens) + rparen.suppress()
    return in_parens


def make_split_match(literal, paren_literal, name, paren, sep, at_least_two=False):
    """Make the grammar for a sequence, iterable, or string pattern, which is made of literals and captures (a name, or paren for any
    other pattern in parentheses) with sep between them. A literal in parentheses is a literal too if there's a capture next to it
    (since there can't be two of those in a row), and otherwise a capture."""
    sep = sep.suppress()
    literal_before_capture = paren_literal + FollowedBy(sep + (name | paren))
    next_literal = sep + (literal | literal_before_capture)
    captures = Group(
        (name | ~literal_before_capture + paren)("capture")
        + ZeroOrMore(sep + (name | ~paren_literal + paren)("capture"))
    )
    literals_after_captures = Group(sep + (literal | paren_literal) + ZeroOrMore(next_literal))
    literals = Group((literal | literal_before_capture) + ZeroOrMore(next_literal))
    rest = sep + captures + Optional(literals_after_captures)
    if at_least_two:
        return (
            literals + OneOrMore(rest)
            | captures + literals_after_captures + ZeroOrMore(rest)
            | Group(literal + OneOrMore(next_literal))
        )
    else:
        return (
            literals + ZeroOrMore(rest)
            | captures + literals_after_captures + ZeroOrMore(rest)
        )


def make_with_item_list(with_item, lparen, comma, rparen, colon):
    """Make the grammar for the items of a with statement, given that for one of them."""
    return Group(
        # like Python 3.9+, parse 'with (a, b):' as two context managers rather than a tuple
        lparen.suppress() + tokenlist(with_item, comma) + rparen.suppress() + FollowedBy(colon)
        | maybeparens(lparen, tokenlist(with_item, comma), rparen)
    )


def make_not_pattern(not_kwd, pattern):
    """Make the grammar for a not pattern of the given pattern (which can be another one), with where that starts and ends."""
    return not_kwd.suppress() + stores_loc_item + pattern + stores_loc_item


def make_matches_pattern(base_match_no_view, view_pattern, isinstance_item, bar):
    """Make the grammar for the pattern of a matches test, other than any infix checks after it."""
    base_match = Group(view_pattern("view") | base_match_no_view)
    isinstance_match = (
        labeled_group(base_match + OneOrMore(isinstance_item), "isinstance_is")
        | base_match
    )
    bar_or_alternative = alternative(isinstance_match)
    return (
        alternatives(labeled_group(bar_or_alternative + OneOrMore(bar.suppress() + bar_or_alternative), "or"))
        | isinstance_match
    )


case_def_case_regex = lazy_regex(r"case[ \t]*\(")


def match_expr_stmt_handle(original, loc, tokens):
    """Raise the error for a statement where the result of a match expression's case has to be an expression."""
    msg, stmt_loc, suggestion = match_expr_stmt_message(original, loc)
    raise CoconutDeferredSyntaxError(msg, stmt_loc, suggestion=suggestion)


def match_stmt_equals_case_handle(original, loc, tokens):
    """Raise the error for a case written as a match expression's, as in 'case <pattern> = <result>', in a match
    statement (or, for a match statement that would be the match expression at the end of an assignment function but
    for an 'else' lined up with its 'match', the error for that, and for a 'case def' case, as in
    'case(0) = 1', in a 'case <name>:' block, the error for the 'def' missing after its 'case')."""
    line_start, line_end = line_bounds(original, loc)
    if case_def_case_regex.match(strip_line(original[line_start:line_end])):
        missing_def = case_block_missing_def(original, loc)
        if missing_def is not None:
            msg, def_loc, suggestion = missing_def
            # (pointing at the 'case' that the 'def' goes after)
            raise CoconutDeferredSyntaxError(msg, def_loc - len("case"), r"case\b", suggestion)
        # (or for what's wrong with the header of the 'case def' it's in, as in 'case def f -> int:')
        header = enclosing_header(original, loc)
        header_error = None if header is None else case_def_header_message(original, header[0] + len(header[1]))
        if header_error is not None:
            raise CoconutDeferredSyntaxError(header_error[0], header_error[1], suggestion=(header_error[2:] or (None,))[0])
    else_loc = misplaced_match_expr_else(original, loc)
    if else_loc is not None:
        raise CoconutDeferredSyntaxError(match_expr_else_message, else_loc, r"else\b")
    where_error = match_expr_where_without_colon(original, loc)
    if where_error is not None:
        raise CoconutDeferredSyntaxError(where_error[0], where_error[1], r"where\b")
    raise CoconutDeferredSyntaxError(
        "'case <pattern> = <result>' is only for match expressions, where the match's value is used (as in"
        + " 'x = match ...:', 'return match ...:', or 'def f(...) = match ...:', or at the end of an assignment"
        + " function); the cases of a match statement are written 'case <pattern>:', followed by statements",
        loc,
        "=",
    )


# end: HANDLERS
# -----------------------------------------------------------------------------------------------------------------------
# MAIN GRAMMAR:
# -----------------------------------------------------------------------------------------------------------------------

class Grammar(object):
    """Coconut grammar specification."""
    grammar_init_time = get_clock_time()
    with using_fast_grammar_methods():

        comma = Literal(",")
        dubstar = Literal("**")
        star = disambiguate_literal("*", ["**"])
        at = Literal("@")
        arrow = Literal("->") | fixto(Literal("\u2192"), "->")
        unsafe_fat_arrow = Literal("=>") | fixto(Literal("\u21d2"), "=>")
        colon_eq = Literal(":=")
        unsafe_dubcolon = Literal("::")
        colon = disambiguate_literal(":", ["::", ":="])
        indexing_colon = disambiguate_literal(":", [":="])  # same as : but :: is allowed
        lt_colon = Literal("<:")
        semicolon = Literal(";") | invalid_syntax("\u037e", "invalid Greek question mark instead of semicolon", greedy=True)
        multisemicolon = combine(OneOrMore(semicolon))
        eq = Literal("==")
        equals = disambiguate_literal("=", ["==", "=>"])
        lbrack = Literal("[")
        rbrack = Literal("]")
        lbrace = Literal("{")
        rbrace = Literal("}")
        lbanana = disambiguate_literal("(|", ["(|)", "(|>", "(|*>", "(|*?", "(|**", "(|?"])
        rbanana = Literal("|)")
        lparen = regex_item(r"(?!" + lbanana.pattern + r")\(")
        rparen = Literal(")")
        unsafe_dot = Literal(".")
        dot = disambiguate_literal(".", [".."])
        plus = Literal("+")
        minus = disambiguate_literal("-", ["->"])
        dubslash = Literal("//")
        slash = disambiguate_literal("/", ["//"])
        pipe = Literal("|>") | fixto(Literal("\u21a6"), "|>")
        star_pipe = Literal("|*>") | fixto(Literal("*\u21a6"), "|*>")
        dubstar_pipe = Literal("|**>") | fixto(Literal("**\u21a6"), "|**>")
        back_pipe = Literal("<|") | disambiguate_literal("\u21a4", ["\u21a4*", "\u21a4?"], fixesto="<|")
        back_star_pipe = Literal("<*|") | disambiguate_literal("\u21a4*", ["\u21a4**", "\u21a4*?"], fixesto="<*|")
        back_dubstar_pipe = Literal("<**|") | disambiguate_literal("\u21a4**", ["\u21a4**?"], fixesto="<**|")
        none_pipe = Literal("|?>") | fixto(Literal("?\u21a6"), "|?>")
        none_star_pipe = (
            Literal("|?*>")
            | fixto(Literal("?*\u21a6"), "|?*>")
            | invalid_syntax("|*?>", "Coconut's None-aware forward multi-arg pipe is '|?*>', not '|*?>'")
        )
        none_dubstar_pipe = (
            Literal("|?**>")
            | fixto(Literal("?**\u21a6"), "|?**>")
            | invalid_syntax("|**?>", "Coconut's None-aware forward keyword pipe is '|?**>', not '|**?>'")
        )
        back_none_pipe = Literal("<?|") | fixto(Literal("\u21a4?"), "<?|")
        back_none_star_pipe = (
            Literal("<*?|")
            | fixto(Literal("\u21a4*?"), "<*?|")
            | invalid_syntax("<?*|", "Coconut's None-aware backward multi-arg pipe is '<*?|', not '<?*|'")
        )
        back_none_dubstar_pipe = (
            Literal("<**?|")
            | fixto(Literal("\u21a4**?"), "<**?|")
            | invalid_syntax("<?**|", "Coconut's None-aware backward keyword pipe is '<**?|', not '<?**|'")
        )
        dotdot = (
            disambiguate_literal("..", ["...", "..>", "..*", "..?"])
            | fixto(disambiguate_literal("\u2218", ["\u2218>", "\u2218*", "\u2218?"]), "..")
        )
        comp_pipe = Literal("..>") | fixto(Literal("\u2218>"), "..>")
        comp_back_pipe = Literal("<..") | fixto(Literal("<\u2218"), "<..")
        comp_star_pipe = Literal("..*>") | fixto(Literal("\u2218*>"), "..*>")
        comp_back_star_pipe = Literal("<*..") | fixto(Literal("<*\u2218"), "<*..")
        comp_dubstar_pipe = Literal("..**>") | fixto(Literal("\u2218**>"), "..**>")
        comp_back_dubstar_pipe = Literal("<**..") | fixto(Literal("<**\u2218"), "<**..")
        comp_none_pipe = Literal("..?>") | fixto(Literal("\u2218?>"), "..?>")
        comp_back_none_pipe = Literal("<?..") | fixto(Literal("<?\u2218"), "<?..")
        comp_none_star_pipe = (
            Literal("..?*>")
            | fixto(Literal("\u2218?*>"), "..?*>")
            | invalid_syntax("..*?>", "Coconut's None-aware forward multi-arg composition pipe is '..?*>', not '..*?>'")
        )
        comp_back_none_star_pipe = (
            Literal("<*?..")
            | fixto(Literal("<*?\u2218"), "<*?..")
            | invalid_syntax("<?*..", "Coconut's None-aware backward multi-arg composition pipe is '<*?..', not '<?*..'")
        )
        comp_none_dubstar_pipe = (
            Literal("..?**>")
            | fixto(Literal("\u2218?**>"), "..?**>")
            | invalid_syntax("..**?>", "Coconut's None-aware forward keyword composition pipe is '..?**>', not '..**?>'")
        )
        comp_back_none_dubstar_pipe = (
            Literal("<**?..")
            | fixto(Literal("<**?\u2218"), "<**?..")
            | invalid_syntax("<?**..", "Coconut's None-aware backward keyword composition pipe is '<**?..', not '<?**..'")
        )
        amp_colon = Literal("&:")
        amp = disambiguate_literal("&", ["&:"]) | fixto(Literal("\u2229"), "&")
        caret = Literal("^")
        unsafe_bar = (
            disambiguate_literal("|", ["|>", "|*"])
            | fixto(Literal("\u222a"), "|")
        )
        bar = disambiguate_literal("|", ["|)"]) | fixto(Literal("\u222a"), "|") | invalid_syntax("\xa6", "invalid broken bar character", greedy=True)
        percent = Literal("%")
        dollar = Literal("$")
        lshift = Literal("<<") | fixto(Literal("\xab"), "<<")
        rshift = Literal(">>") | fixto(Literal("\xbb"), ">>")
        tilde = Literal("~")
        underscore = Literal("_")
        unsafe_backtick = Literal("`")
        dubbackslash = Literal("\\\\")
        backslash = disambiguate_literal("\\", ["\\\\"])
        dubquestion = Literal("??")
        questionmark = disambiguate_literal("?", ["??", "?\u21a6", "?*"])
        bang = disambiguate_literal("!", ["!="])

        kwds = keydefaultdict(partial(base_keyword, explicit_prefix=colon))
        keyword = kwds.__getitem__

        except_star_kwd = fixto(keyword("except") + star, "except*")
        kwds["except"] = ~except_star_kwd + keyword("except")
        # (the slice in 'xs[\u03bb:]' is valid Python, unlike anywhere else that \u03bb is right before a colon)
        kwds["lambda"] = keyword("lambda") | ~PythonNameAhead(":?\u03bb[ \t\f]*:") + fixto(keyword("\u03bb"), "lambda")
        kwds["operator"] = base_keyword("operator", explicit_prefix=colon, require_whitespace=True)

        ellipsis = Forward()
        ellipsis_tokens = Literal("...") | fixto(Literal("\u2026"), "...")

        lt = (
            disambiguate_literal("<", ["<<", "<=", "<|", "<..", "<*", "<:"])
            | fixto(Literal("\u228a"), "<")
        )
        gt = (
            disambiguate_literal(">", [">>", ">="])
            | fixto(Literal("\u228b"), ">")
        )
        le = Literal("<=") | fixto(Literal("\u2264") | Literal("\u2286"), "<=")
        ge = Literal(">=") | fixto(Literal("\u2265") | Literal("\u2287"), ">=")
        ne = Literal("!=") | fixto(Literal("\xac=") | Literal("\u2260"), "!=")

        mul_star = star | fixto(Literal("\xd7"), "*")
        exp_dubstar = dubstar | fixto(Literal("\u2191"), "**")
        neg_minus = (
            minus
            | fixto(Literal("\u207b"), "-")
        )
        sub_minus = (
            minus
            | invalid_syntax("\u207b", "U+207b is only for negation, not subtraction")
        )
        div_slash = slash | fixto(Literal("\xf7") + ~slash, "/")
        div_dubslash = dubslash | fixto(combine(Literal("\xf7") + slash), "//")
        matrix_at = at

        test = Forward()
        # (these can still be used in any brackets inside of the test)
        test_no_chain, dubcolon = disable_unbracketed_inside(test, unsafe_dubcolon, "::")
        test_no_infix, backtick = disable_unbracketed_inside(test, unsafe_backtick, "`")

        base_name_regex = r"(?!(?:" + r"|".join(keyword_vars + const_vars) + r")\b)"
        # we disallow ['"{] after to not match the "b" in b"" or the "s" in s{}
        base_name_regex += r"(?![0-9])\w+\b(?![{" + strwrapper + r"])"
        base_name = regex_item(base_name_regex)

        # the name that a custom operator's function is stored under (which operator_proc replaces the operator with)
        custom_op_name = regex_item(custom_op_var + r"(?:_U[0-9a-f]+)+\b")

        refname = Forward()
        expr_setname = Forward()
        final_setname = Forward()
        nonfinal_setname = Forward()
        # classname and outer_setname define their vars in the outer scope
        final_classname = Forward()
        nonfinal_classname = Forward()
        final_outer_setname = Forward()
        nonfinal_outer_setname = Forward()
        # the a that import a or import a.b binds to the module or package a
        nonfinal_module_setname = Forward()

        # (names are tried in so many places that the backslash is only tried if there's no name without one)
        name_ref = base_name | combine(backslash + base_name)
        final_setname_ref = keyword("final").suppress() + name_ref
        setname = final_setname | nonfinal_setname
        classname = final_classname | nonfinal_classname
        outer_setname = final_outer_setname | nonfinal_outer_setname
        module_setname = final_setname | nonfinal_module_setname
        unsafe_name = base_name | combine(backslash.suppress() + base_name)

        # use unsafe_name for dotted components since name should only be used for base names
        dotted_refname = Forward()
        dotted_refname_ref = refname + ZeroOrMore(dot + unsafe_name)
        dotted_module_setname = condense(module_setname + ZeroOrMore(dot + unsafe_name))
        dotted_outer_setname = condense(outer_setname + ZeroOrMore(dot + unsafe_name))
        unsafe_dotted_name = condense(unsafe_name + ZeroOrMore(dot + unsafe_name))
        must_be_dotted_name = Forward()
        must_be_dotted_name_ref = refname + OneOrMore(dot + unsafe_name)

        integer = combine(Word(nums) + ZeroOrMore(underscore.suppress() + Word(nums)))
        binint = combine(Word("01") + ZeroOrMore(underscore.suppress() + Word("01")))
        octint = combine(Word("01234567") + ZeroOrMore(underscore.suppress() + Word("01234567")))
        hexint = combine(Word(hexnums) + ZeroOrMore(underscore.suppress() + Word(hexnums)))

        imag_j = caseless_literal("j") | fixto(caseless_literal("i", suppress=True, disambiguate=True), "j")
        basenum = combine(
            Optional(integer) + dot + integer
            | integer + Optional(dot + Optional(integer))
        )
        sci_e = combine((caseless_literal("e") | fixto(Literal("\u23e8"), "e")) + Optional(plus | neg_minus))
        numitem = combine(basenum + Optional(sci_e + integer))
        imag_num = combine(numitem + imag_j)
        maybe_imag_num = combine(numitem + Optional(imag_j))
        bin_num = combine(caseless_literal("0b") + Optional(underscore.suppress()) + binint)
        oct_num = combine(caseless_literal("0o") + Optional(underscore.suppress()) + octint)
        hex_num = combine(caseless_literal("0x") + Optional(underscore.suppress()) + hexint)
        # (these all start with a 0, which is checked first, since they're tried first wherever a number could be)
        non_decimal_num = FollowedBy(Literal("0")) + any_of(
            hex_num,
            bin_num,
            oct_num,
            use_adaptive=False,
        )
        # (Python 3 doesn't allow integers like 0777, though it allows floats like 0777.5, 0777e1, and 0777j)
        leading_zero_int = invalid_syntax(
            regex_item(r"0[0_]*[1-9][0-9_]*(?![0-9_.eEjJi\u23e8])"),
            "leading zeros aren't allowed in integers (use the '0o' prefix for an octal number, as in '0o17')",
        )
        # fast path for the most common kind of number, a decimal integer that nothing after it could continue (or make
        #  an invalid one, like 0777), which parses to the same tokens as maybe_imag_num but without the dozens of parses
        #  it takes to get there (the empty match after it is tried right where it ends, without skipping whitespace,
        #  as maybe_imag_num's checks for what could continue it are, so that parsing gets exactly as far as before)
        simple_decimal_int = regex_item(r"(?:0+|[1-9][0-9]*)(?![\w.\u23e8])") + Empty().leaveWhitespace()
        # the first dot in 1..real is part of the number, as in Python (rather than of a .., since numbers can't be composed)
        num_before_attr = combine(integer + regex_item(r"\.(?=\.)")) + FollowedBy(dot + unsafe_name)
        # (every number starts with a digit or a dot, which is checked first, since numbers are tried before names)
        number = FollowedBy(regex_item(r"[0-9.]")) + (
            simple_decimal_int
            | non_decimal_num
            | leading_zero_int
            | num_before_attr
            # must come last
            | maybe_imag_num
        )
        # make sure that this gets addspaced not condensed so it doesn't produce a SyntaxError
        num_atom = addspace(number + Optional(condense(dot + unsafe_name)))

        moduledoc_item = Forward()
        unwrap = Literal(unwrapper)
        comment = Forward()
        comment_tokens = regex_item(r"#[0-9]+" + unwrapper)
        string_item = (
            regex_item(strwrapper + "[0-9]+" + unwrapper)
            | invalid_syntax(("\u201c", "\u201d", "\u2018", "\u2019"), "invalid unicode quotation mark; strings must use \" or '", greedy=True)
        )

        xonsh_command = Forward()
        passthrough_item = combine((Literal(early_passthrough_wrapper) | backslash) + integer + unwrap) | xonsh_command
        passthrough_block = combine(fixto(dubbackslash, "\\") + integer + unwrap)

        endline = Forward()
        endline_ref = condense(OneOrMore(Literal("\n")))
        lineitem = ZeroOrMore(comment) + endline
        newline = condense(OneOrMore(lineitem))
        # rparen handles simple stmts ending parenthesized stmt lambdas
        end_simple_stmt_item = FollowedBy(newline | semicolon | rparen)

        moduledoc_marker = condense(ZeroOrMore(lineitem) - Optional(moduledoc_item))
        end_marker = StringEnd()
        indent = Literal(openindent)
        dedent = Literal(closeindent)

        u_string = Forward()
        f_string = Forward()
        t_string = Forward()
        d_string = Forward()
        db_string = Forward()
        df_string = Forward()
        dt_string = Forward()

        bit_b = caseless_literal("b")
        raw_r = caseless_literal("r")
        unicode_u = caseless_literal("u", suppress=True)
        format_f = caseless_literal("f", suppress=True)
        template_t = caseless_literal("t", suppress=True)
        dedent_d = caseless_literal("d", suppress=True)

        string = string_item | combine(raw_r + string_item)
        # ur"..."/ru"..." strings are not suppored in Python 3
        u_string_ref = combine(unicode_u + string_item)
        f_string_tokens = combine((format_f + Optional(raw_r) | raw_r + format_f) + string_item)
        t_string_tokens = combine((template_t + Optional(raw_r) | raw_r + template_t) + string_item)
        # d-string (PEP 822) dedented string variants
        d_string_ref = combine(any_len_perm(raw_r, required=(dedent_d,)) + string_item)
        db_string_ref = combine(any_len_perm(raw_r, required=(dedent_d, bit_b)) + string_item)
        df_string_ref = combine(any_len_perm(raw_r, required=(dedent_d, format_f)) + string_item)
        dt_string_ref = combine(any_len_perm(raw_r, required=(dedent_d, template_t)) + string_item)
        # Python 2 only supports br"..." not rb"..."
        b_string = combine((bit_b + Optional(raw_r) | fixto(raw_r + bit_b, "br")) + string_item) | db_string
        nonbf_string = string | u_string | d_string
        # (every string starts with a string prefix or the string itself (or one of the invalid unicode quotation marks
        #  that string_item checks for), which is checked first, since strings are tried before names and after other strings)
        string_start = FollowedBy(regex_item(r"[rRuUfFtTdDbB" + strwrapper + r"\u201c\u201d\u2018\u2019]"))
        nonb_string = string_start + (nonbf_string | f_string | t_string | df_string | dt_string)
        any_string = nonb_string | b_string
        # (f-strings, t-strings, and bytes aren't docstrings, so they can't go before a module's __future__ imports, or before
        #  the code that matches a function's arguments)
        moduledoc = nonbf_string + newline
        docstring = condense(nonbf_string + newline)
        # (what can be written where only a docstring could go)
        docstring_like = condense(any_string + newline)

        pipe_augassign = any_of(
            combine(pipe + equals),
            combine(star_pipe + equals),
            combine(dubstar_pipe + equals),
            combine(back_pipe + equals),
            combine(back_star_pipe + equals),
            combine(back_dubstar_pipe + equals),
            combine(none_pipe + equals),
            combine(none_star_pipe + equals),
            combine(none_dubstar_pipe + equals),
            combine(back_none_pipe + equals),
            combine(back_none_star_pipe + equals),
            combine(back_none_dubstar_pipe + equals),
            use_adaptive=False,
        )
        augassign = any_of(
            combine(plus + equals),
            combine(sub_minus + equals),
            combine(bar + equals),
            combine(amp + equals),
            combine(mul_star + equals),
            combine(div_slash + equals),
            combine(div_dubslash + equals),
            combine(percent + equals),
            combine(lshift + equals),
            combine(rshift + equals),
            combine(matrix_at + equals),
            combine(exp_dubstar + equals),
            combine(caret + equals),
            combine(dubquestion + equals),
            combine(comp_pipe + equals),
            combine(comp_back_pipe + equals),
            combine(comp_star_pipe + equals),
            combine(comp_back_star_pipe + equals),
            combine(comp_dubstar_pipe + equals),
            combine(comp_back_dubstar_pipe + equals),
            combine(comp_none_pipe + equals),
            combine(comp_back_none_pipe + equals),
            combine(comp_none_star_pipe + equals),
            combine(comp_back_none_star_pipe + equals),
            combine(comp_none_dubstar_pipe + equals),
            combine(comp_back_none_dubstar_pipe + equals),
            combine(unsafe_dubcolon + equals),
            combine(dotdot + equals),
            pipe_augassign,
            use_adaptive=False,
        )

        comp_op = (
            eq
            | ne
            | keyword("in")
            | lt
            | gt
            | le
            | ge
            | addspace(keyword("not") + keyword("in"))
            # is not must come before is
            | addspace(keyword("is") + keyword("not"))
            | keyword("is")
        )

        # whether an operator can come next, which it can't if what's next always ends an expression (a closing bracket,
        #  a comma, a semicolon, a colon other than in ::, the end of the line, a comment, or an = other than in ==),
        #  since none of the operators start with any of those (checked before trying all the operators of a kind
        #  after every operand, which most of the time is at the end of the expression)
        op_may_follow = FollowedBy(regex_item(r"[^)\]},;:\n#=]|==|::"))

        atom_item = Forward()
        const_atom = Forward()
        expr = Forward()
        star_expr = Forward()
        dubstar_expr = Forward()
        infix_op = Forward()
        namedexpr_test = Forward()
        # for namedexpr locations that need parentheses below Python 3.10
        new_namedexpr_test = Forward()
        comp_for = Forward()
        match_comp_for = Forward()
        normal_comp_expr = Forward()
        comprehension_expr = Forward()

        # whether what's in some brackets, right after they open, could be a comprehension, whether it can't be anything else, and
        #  whether it could be a dictionary comprehension (checking first whether there's a for in the line, or what can come
        #  before it, which there usually isn't)
        # (this finds the last "for" before looking at what's around it since that's much faster than looking for a \b first)
        # (like any keyword, these can come right after a number, as in [1for x in xs], which CompAhead checks properly)
        for_in_line = FollowedBy(regex_item(r"[^\n]*for\b(?:(?<=\bfor)|(?<=[0-9jJ]for))"))
        comp_in_line = FollowedBy(regex_item(r"[^\n]*(?:\b|(?<=[0-9jJ]))(?:for|async|match)\b"))
        comp_ahead = comp_in_line + CompAhead(incomplete=True)
        only_comp_ahead = for_in_line + CompAhead(only=True)
        only_comp_in_dict_ahead = for_in_line + CompAhead(only=True, in_dict=True)
        dict_comp_ahead = comp_in_line + CompAhead(incomplete=True, dict_comp=True)
        only_dict_comp_ahead = comp_in_line + CompAhead(incomplete=True, only_dict_comp=True)

        typedef = Forward()
        typedef_default = Forward()
        unsafe_typedef_default = Forward()
        typedef_test = Forward()
        typedef_tuple = Forward()
        typedef_ellipsis = Forward()
        typedef_op_item = Forward()
        unpack_typedef = Forward()
        star_subscript = Forward()
        typedef_star_subscript = Forward()
        class_star_subscript = Forward()
        star_unpack_typedef = Forward()
        varargs_typedef = Forward()
        kwargs_typedef = Forward()

        expr_lambdef = Forward()
        stmt_lambdef = Forward()
        lambdef = expr_lambdef | stmt_lambdef

        negable_atom_item = condense(Optional(neg_minus) + atom_item)

        testlist = itemlist(test, comma, suppress_trailing=False)
        testlist_has_comma = addspace(OneOrMore(condense(test + comma)) + Optional(test))
        new_namedexpr_testlist_has_comma = addspace(OneOrMore(condense(new_namedexpr_test + comma)) + Optional(test))

        testlist_star_expr = Forward()
        testlist_star_expr_ref = tokenlist(Group(test) | star_expr, comma, suppress=False)
        testlist_star_namedexpr = Forward()
        testlist_star_namedexpr_tokens = tokenlist(Group(namedexpr_test) | star_expr, comma, suppress=False)
        # for testlist_star_expr locations only supported in Python 3.9
        new_testlist_star_expr = Forward()
        new_testlist_star_expr_ref = testlist_star_expr

        yield_from = Forward()
        normal_dict_comp = Forward()
        unpack_dict_comp = Forward()
        dict_literal = Forward()
        yield_classic = addspace(keyword("yield") + Optional(new_testlist_star_expr))
        yield_from_ref = keyword("yield").suppress() + keyword("from").suppress() + test
        yield_expr = (
            # yield_from must come first
            yield_from
            | yield_classic
        )
        # yield from as a whole statement, which can compile to multiple statements without hoisting them
        yield_from_stmt = Forward()
        yield_from_stmt_ref = keyword("yield").suppress() + keyword("from").suppress() + test
        yield_stmt = (
            # yield_from_stmt must come first
            yield_from_stmt
            | yield_classic
        )
        normal_dict_comp_ref = test + colon.suppress() + test + (comp_for | match_comp_for)
        # PEP 798 dict unpacking in dict comprehensions
        #  (what's unpacked gets handled as soon as it's parsed, so check that a comprehension follows it first, since
        #   otherwise e.g. the args in (*args, **kwargs) => ... would be handled as a use of that name)
        unpack_comp_item = expr + FollowedBy(regex_item(r":?(?:async|match|for)\b"))
        unpack_dict_comp_ref = dubstar.suppress() + unpack_comp_item + (comp_for | match_comp_for)
        dict_comp = lbrace.suppress() + dict_comp_ahead + (
            normal_dict_comp
            | unpack_dict_comp
        ) + rbrace.suppress()
        dict_literal_ref = (
            lbrace.suppress()
            + ~only_comp_in_dict_ahead
            + (
                rbrace.suppress()
                # (not optional, so that a parse error in the first item is one there, not where the item starts)
                | tokenlist(
                    Group(test + colon + test)
                    | dubstar_expr,
                    comma,
                ) + rbrace.suppress()
            )
        )
        test_expr = testlist_star_expr | yield_expr

        base_op_item = (
            # pipes must come first, and must go dubstar then star then no star
            fixto(dubstar_pipe, "_coconut_dubstar_pipe")
            | fixto(back_dubstar_pipe, "_coconut_back_dubstar_pipe")
            | fixto(none_dubstar_pipe, "_coconut_none_dubstar_pipe")
            | fixto(back_none_dubstar_pipe, "_coconut_back_none_dubstar_pipe")
            | fixto(star_pipe, "_coconut_star_pipe")
            | fixto(back_star_pipe, "_coconut_back_star_pipe")
            | fixto(none_star_pipe, "_coconut_none_star_pipe")
            | fixto(back_none_star_pipe, "_coconut_back_none_star_pipe")
            | fixto(pipe, "_coconut_pipe")
            | fixto(back_pipe, "_coconut_back_pipe")
            | fixto(none_pipe, "_coconut_none_pipe")
            | fixto(back_none_pipe, "_coconut_back_none_pipe")

            # comp pipes must come early, and must go dubstar then star then no star
            | fixto(comp_dubstar_pipe, "_coconut_forward_dubstar_compose")
            | fixto(comp_back_dubstar_pipe, "_coconut_back_dubstar_compose")
            | fixto(comp_none_dubstar_pipe, "_coconut_forward_none_dubstar_compose")
            | fixto(comp_back_none_dubstar_pipe, "_coconut_back_none_dubstar_compose")
            | fixto(comp_star_pipe, "_coconut_forward_star_compose")
            | fixto(comp_back_star_pipe, "_coconut_back_star_compose")
            | fixto(comp_none_star_pipe, "_coconut_forward_none_star_compose")
            | fixto(comp_back_none_star_pipe, "_coconut_back_none_star_compose")
            | fixto(comp_pipe, "_coconut_forward_compose")
            | fixto(comp_none_pipe, "_coconut_forward_none_compose")
            | fixto(comp_back_none_pipe, "_coconut_back_none_compose")
            # dotdot must come last
            | fixto(dotdot | comp_back_pipe, "_coconut_back_compose")

            | fixto(plus, "_coconut.operator.add")
            | fixto(mul_star, "_coconut.operator.mul")
            | fixto(div_slash, "_coconut.operator.truediv")
            | fixto(unsafe_bar, "_coconut.operator.or_")
            | fixto(amp, "_coconut.operator.and_")
            | fixto(lshift, "_coconut.operator.lshift")
            | fixto(rshift, "_coconut.operator.rshift")
            | fixto(lt, "_coconut.operator.lt")
            | fixto(gt, "_coconut.operator.gt")
            | fixto(eq, "_coconut.operator.eq")
            | fixto(le, "_coconut.operator.le")
            | fixto(ge, "_coconut.operator.ge")
            | fixto(ne, "_coconut.operator.ne")
            | fixto(matrix_at, "_coconut_matmul")
            | fixto(div_dubslash, "_coconut.operator.floordiv")
            | fixto(caret, "_coconut.operator.xor")
            | fixto(percent, "_coconut.operator.mod")
            | fixto(exp_dubstar, "_coconut.operator.pow")
            | fixto(tilde, "_coconut.operator.inv")
            | fixto(dot, "_coconut.getattr")
            | fixto(comma, "_coconut_comma_op")
            | fixto(keyword("and"), "_coconut_bool_and")
            | fixto(keyword("or"), "_coconut_bool_or")
            | fixto(dubquestion, "_coconut_none_coalesce")
            | fixto(unsafe_dubcolon, "_coconut_chain_op")
            | fixto(dollar, "_coconut_partial")
            | fixto(keyword("assert"), "_coconut_assert")
            | fixto(keyword("raise"), "_coconut_raise")
            | fixto(keyword("if"), "_coconut_if_op")
            | fixto(keyword("is") + keyword("not"), "_coconut.operator.is_not")
            | fixto(keyword("not") + keyword("in"), "_coconut_not_in")

            # neg_minus must come after minus
            | fixto(minus, "_coconut_minus")
            | fixto(neg_minus, "_coconut.operator.neg")

            # must come after is not / not in
            | fixto(keyword("not"), "_coconut.operator.not_")
            | fixto(keyword("is"), "_coconut.operator.is_")
            | fixto(keyword("in"), "_coconut_in")
        )
        # (every operator starts with one of these, so trying them all fails without getting past where they start
        #  wherever this doesn't match, which, since the left operand of every parenthesized expression is tried as
        #  that of a left operator section, is most places this is tried)
        # (and those that only have one operand, not, ~, and \u207b, can't leave out one of two)
        partialable_op_start = regex_item(
            r"[!$%&*+,\-./:<=>?@^`|\xab\xac\xbb\xd7\xf7\u2191\u21a4\u21a6\u2218\u2229\u222a\u2260\u2264\u2265\u2286\u2287\u228a\u228b]"
            r"|(?:and|assert|if|in|is|not(?=\W+in\b)|or|raise)\b"
        )
        partialable_op = FollowedBy(partialable_op_start) + ~keyword("if") + (base_op_item | infix_op)
        # (a custom operator, which has been replaced with its name in backticks)
        quoted_custom_op = FollowedBy(regex_item(r"`" + custom_op_var)) + backtick.suppress() + custom_op_name + backtick.suppress()
        # (directly in backticks, any other backtick is the one that closes them, so x `.` f `y` z can't be x `(. `f` y)` z)
        partialable_op_in_backticks = FollowedBy(partialable_op_start) + ~keyword("if") + (base_op_item | quoted_custom_op)
        # (the stored locations are used to check that the operand doesn't bind less tightly than the operator)
        # ('.$[' always starts an iterator indexing implicit partial, never a right partial of '$' given a list: otherwise
        #  (.$[0]) would be both, and which one it was compiled as would depend on the order any_of tries its alternatives
        #  in, which changes with what's been parsed before; it's also what lets one start a left partial, as in (.$[0] ..> .))
        right_partial_tokens = labeled_group(~(dot + dollar + lbrack) + dot.suppress() + stores_loc_item + partialable_op + stores_loc_item + test_no_infix + stores_loc_item, "right partial")
        partial_op_item_tokens = (
            right_partial_tokens
            | ~only_comp_ahead + labeled_group(stores_loc_item + test_no_infix + stores_loc_item + partialable_op + stores_loc_item + dot.suppress(), "left partial")
        )
        right_partial_tokens_in_backticks = labeled_group(~(dot + dollar + lbrack) + dot.suppress() + stores_loc_item + partialable_op_in_backticks + stores_loc_item + test_no_infix + stores_loc_item, "right partial")
        # what starts an operator section for matches (since matches can also be a name, the space after the '.' is what makes
        #  it different from .matches, and there has to be something after it that a pattern can start with)
        matches_section_start = FollowedBy(regex_item(
            r"\.(?:\s*:?\s*not\s+|\s+|(?=\s*:)):?\s*matches(?:\s+(?!(?:and|or|not\s+in|if|else|for)\b)[\w\\.\-+" + strwrapper + r"]|\s*(?:[(\[{`]|==))"
        ))
        partial_op_item_in_backticks = Forward()
        partial_op_item_in_backticks_ref = (
            right_partial_tokens_in_backticks
            | ~only_comp_ahead + labeled_group(stores_loc_item + test_no_infix + stores_loc_item + partialable_op_in_backticks + stores_loc_item + dot.suppress(), "left partial")
        )
        partial_op_item = Forward()
        # (. matches <pattern>)
        matches_section = Forward()
        matches_section_in_backticks = Forward()
        # (.<path> <op> <value>); like operator sections, these need their own parentheses
        update_section_tokens = Forward()
        update_section = Forward()
        op_item = (
            # must stay in exactly this order
            partial_op_item
            | matches_section
            | update_section
            | typedef_op_item
            | base_op_item
        )
        # (the same, but for an operator function that's the only argument to a function call, e.g. map$(.hp -= 1),
        #  where update sections are compiled such that type checkers can give them their argument's type from the call)
        update_section_arg = Forward()
        call_op_item = (
            # must stay in exactly this order
            partial_op_item
            | matches_section
            | update_section_arg
            | typedef_op_item
            | base_op_item
        )

        partial_op_atom_tokens = lparen.suppress() + partial_op_item_tokens + rparen.suppress()
        update_section_atom_tokens = lparen.suppress() + update_section_tokens + rparen.suppress()

        partial_arr_concat_tokens = lbrack.suppress() + (
            labeled_group(dot.suppress() + multisemicolon + test_no_infix + rbrack.suppress(), "right arr concat partial")
            | ~only_comp_ahead + labeled_group(test_no_infix + multisemicolon + dot.suppress() + rbrack.suppress(), "left arr concat partial")
        )
        partial_arr_concat = attach(partial_arr_concat_tokens, partial_arr_concat_handle)

        # we include (var)arg_comma to ensure the pattern matches the whole arg
        #  (and leave out trailing commas, which Python only allows after *args, **kwargs, and keyword-only arguments on 3.6+)
        arg_comma = comma + ~rparen | fixto(Optional(comma) + FollowedBy(rparen), "")
        setarg_comma = comma + ~(rparen | colon) | fixto(Optional(comma) + FollowedBy(rparen | colon), "")
        typedef_ref = setname + colon.suppress() + typedef_test + arg_comma
        # *args: *Ts (PEP 646) and **kwargs: **TD (PEP 692)
        star_unpack_typedef_ref = star.suppress() + typedef_test
        # (these include the star, so that the star can go on the same line as the name when type comments are used)
        varargs_typedef_ref = star + setname + colon.suppress() + (star_unpack_typedef | typedef_test) + arg_comma
        unpack_typedef_ref = dubstar.suppress() + typedef_test
        kwargs_typedef_ref = dubstar + setname + colon.suppress() + (unpack_typedef | typedef_test) + arg_comma
        default = condense(equals + test)
        # defaults for parameters (as opposed to keyword arguments in calls), which --pure checks
        param_default = Forward()
        param_default_ref = default
        lambda_param_default = Forward()
        lambda_param_default_ref = default
        unsafe_typedef_default_ref = setname + colon.suppress() + typedef_test + Optional(param_default)
        typedef_default_ref = unsafe_typedef_default_ref + arg_comma
        tfpdef_default = condense(setname + Optional(param_default) + arg_comma) | typedef_default

        just_star = star + rparen
        just_slash = slash + rparen
        just_op = just_star | just_slash

        match = Forward()
        many_match = Forward()
        many_match_before_in = Forward()
        matches_pattern = Forward()
        matches_pattern_in_backticks = Forward()
        not_match = Forward()
        not_matches_pattern = Forward()
        not_matches_pattern_in_backticks = Forward()

        args_list = (
            ~just_op
            + addspace(
                ZeroOrMore(
                    condense(
                        # everything here must end with arg_comma
                        tfpdef_default
                        | star + condense(setname + arg_comma)
                        | varargs_typedef
                        | dubstar + condense(setname + arg_comma)
                        | kwargs_typedef
                        | star + arg_comma
                        | slash + arg_comma
                    )
                )
            )
        )
        parameters = condense(lparen + args_list + rparen)
        set_args_list = (
            ~just_op
            + addspace(
                ZeroOrMore(
                    condense(
                        # everything here must end with setarg_comma
                        star + expr_setname + setarg_comma
                        | expr_setname + Optional(lambda_param_default) + setarg_comma
                        | dubstar + expr_setname + setarg_comma
                        | star + setarg_comma
                        | slash + setarg_comma
                    )
                )
            )
        )
        match_arg_default = Forward()
        match_arg_default_ref = Group(
            # (constants are evaluated directly, but only when they're the whole default, as opposed to
            #  e.g. the 1 in x=1 + 2)
            const_atom("const") + FollowedBy(
                comma | rparen
                # (a guard, rather than the condition of a conditional expression)
                | keyword("if") + namedexpr_test + rparen
            )
            | test("expr")
        )
        # (all of the parameters of a pattern-matching function are matched together, as one whole pattern)
        match_args_list = whole_pattern(Group(Optional(
            tokenlist(
                Group(
                    (star | dubstar) + match
                    | star
                    | slash
                    | match + Optional(equals.suppress() + match_arg_default)
                ),
                comma,
            )
        )))

        call_item = (
            # (what these all start with is checked first, since most arguments aren't any of them)
            FollowedBy(regex_item(r"[*.\u2026]|\\?\w+[ \t\f]*=")) + (
                unsafe_name + default
                | star + test
                | dubstar + test
                | refname + equals  # new long name ellision syntax
                | ellipsis_tokens + equals.suppress() + refname  # old long name ellision syntax
            )
            # must come at end
            | namedexpr_test
        )
        function_call_tokens = lparen.suppress() + (
            # everything here must end with rparen
            rparen.suppress()
            | ~only_comp_ahead + tokenlist(Group(call_item), comma) + rparen.suppress()
            | Group(attach(comprehension_expr, add_parens_handle)) + rparen.suppress()
            | Group(call_op_item) + rparen.suppress()
        )
        function_call = Forward()
        questionmark_call_tokens = ~only_comp_ahead + Group(
            tokenlist(
                Group(
                    questionmark
                    | unsafe_name + condense(equals + questionmark)
                    | call_item
                ),
                comma,
            )
        )
        # (processed like function call arguments, so that e.g. name= shorthands work)
        methodcaller_call_args = Forward()
        methodcaller_call_args_ref = (
            Group(attach(comprehension_expr, add_parens_handle)) + FollowedBy(rparen)
            | ~only_comp_ahead + tokenlist(Group(call_item), comma)
        )
        methodcaller_args = (
            # (arguments have to go up to the closing parenthesis that always comes next, since otherwise the start of a
            #  left partial or update section, as in .m(1 + .) or .m(.x = 1), would be taken for all of the arguments)
            methodcaller_call_args + FollowedBy(rparen)
            | op_item
        )

        # for .[]
        subscript_star = Forward()
        subscript_star_ref = star
        # (a colon in a slice is always one of the slice's own, as in x[:type(y)] and x[a::await y], even where it could be the colon
        #  that can come before a keyword)
        slicetestgroup = Optional(~indexing_colon + test_no_chain, default="")
        sliceopgroup = indexing_colon.suppress() + slicetestgroup
        # *Ts in subscripts in type annotations and class bases (compiled to Unpack[Ts] on < 3.11)
        star_subscript_ref = star.suppress() + new_namedexpr_test
        subscript = (
            # (slices are groups, everything else is a string)
            Group(slicetestgroup + sliceopgroup + Optional(sliceopgroup))
            | typedef_star_subscript
            | class_star_subscript
            | condense(Optional(subscript_star) + new_namedexpr_test)
        )
        subscriptlist = Forward()
        subscriptlist_ref = tokenlist(subscript, comma, suppress=False, suppress_trailing=False)

        # for .$[]
        subscriptgroup = attach(
            slicetestgroup + sliceopgroup + Optional(sliceopgroup)
            | new_namedexpr_test,
            subscriptgroup_handle,
        )
        subscriptgrouplist = itemlist(subscriptgroup, comma)

        # paths are attribute names (as strings) and indices (as groups)
        update_section_index = Group(lbrack.suppress() + tokenlist(subscriptgroup, comma, suppress=False) + rbrack.suppress())
        update_section_start = (
            dot.suppress()
            + Group(
                (unsafe_name | update_section_index)
                + ZeroOrMore(dot.suppress() + unsafe_name | update_section_index)
            )
            + (augassign | equals)
        )
        update_section_tokens <<= update_section_start + test

        anon_namedtuple = Forward()
        maybe_typedef = Optional(colon.suppress() + typedef_test)
        anon_namedtuple_ref = tokenlist(
            Group(
                unsafe_name + maybe_typedef + (equals.suppress() + test | equals)
                | ellipsis_tokens + maybe_typedef + equals.suppress() + refname
            ),
            comma,
        )

        paren_atom = condense(lparen + any_of(
            # everything here must end with rparen
            rparen,
            ~only_comp_ahead + testlist_star_namedexpr + rparen,
            comprehension_expr + rparen,
            op_item + rparen,
            yield_expr + rparen,
            anon_namedtuple + rparen,
            ~only_comp_ahead + typedef_tuple + rparen,
        ))

        list_expr = Forward()
        list_expr_ref = testlist_star_namedexpr_tokens
        set_star_expr = Forward()
        set_star_expr_ref = tokenlist(Group(new_namedexpr_test) | star_expr, comma, suppress=False)
        array_literal_item = (
            attach(comprehension_expr, add_bracks_handle)
            | ~only_comp_ahead + (namedexpr_test + ~comma | list_expr)
        )
        # require at least one multisemicolon for array_literal to match (with at most one item between separators)
        array_literal_contents = (
            Optional(array_literal_item)
            + OneOrMore(multisemicolon + Optional(array_literal_item))
        )
        array_literal = attach(
            lbrack.suppress() + array_literal_contents + rbrack.suppress(),
            array_literal_handle,
        )
        list_item = (
            lbrack.suppress() + ~only_comp_ahead + list_expr + rbrack.suppress()
            | condense(lbrack + (rbrack | comprehension_expr + rbrack))
            # partial_arr_concat and array_literal must come last
            | partial_arr_concat
            | array_literal
        )

        string_atom = Forward()
        string_atom_ref = string_start + (OneOrMore(nonb_string) | OneOrMore(b_string))
        fixed_len_string_tokens = OneOrMore(nonbf_string) | OneOrMore(b_string)
        f_string_atom = Forward()
        f_string_atom_ref = ZeroOrMore(nonbf_string) + (f_string | df_string) + ZeroOrMore(nonb_string)

        keyword_atom = any_keyword_in(const_vars)
        passthrough_atom = addspace(OneOrMore(passthrough_item))

        set_literal = Forward()
        set_letter_literal = Forward()
        dict_letter_literal = Forward()
        set_s = caseless_literal("s")
        set_f = caseless_literal("f")
        set_m = caseless_literal("m")
        # fs{} is an explicit frozenset, since f{k: v} is a frozendict
        set_fs = fixto(caseless_literal("fs") | caseless_literal("sf"), "fs")
        # (fs must come before s and f)
        set_letter = set_fs | set_s | set_f | set_m
        dict_d = caseless_literal("d")
        dict_fd = fixto(caseless_literal("fd") | caseless_literal("df"), "fd")
        # (fd must come before d and f)
        dict_letter = dict_fd | dict_d | set_f
        setmaker = Group(
            (comprehension_expr + FollowedBy(rbrace))("comp")
            | ~only_comp_ahead + (
                (new_namedexpr_test + FollowedBy(rbrace))("test")
                | (new_namedexpr_testlist_has_comma + FollowedBy(rbrace))("list")
                | (set_star_expr + FollowedBy(rbrace))("testlist_star_expr")
            )
        )
        # (for after a brace that could also be that of a dictionary)
        not_dict_setmaker = ~only_dict_comp_ahead + setmaker
        set_literal_ref = lbrace.suppress() + not_dict_setmaker + rbrace.suppress()
        set_letter_literal_ref = (
            combine(set_f + lbrace.suppress()) + Optional(not_dict_setmaker)
            | combine((set_fs | set_s | set_m) + lbrace.suppress()) + Optional(setmaker)
        ) + rbrace.suppress()
        # (the letter has to come right before the {, since otherwise it's implicit function application)
        dict_letter_literal_ref = combine(dict_letter + FollowedBy(lbrace)) + (dict_literal | dict_comp)

        lazy_items = Optional(tokenlist(Group(test) | star_expr, comma))
        lazy_list = Forward()
        lazy_list_ref = lbanana.suppress() + ~only_comp_ahead + lazy_items + rbanana.suppress()
        lazy_comp = Forward()
        lazy_comp_ref = lbanana.suppress() + comprehension_expr + rbanana.suppress()

        # for const_atom, value should be known at compile time
        const_atom <<= (
            keyword_atom
            | num_atom
            # typedef ellipsis must come before ellipsis
            | typedef_ellipsis
            | ellipsis
        )
        # the letters of string prefixes and of set and dict literals that a name can start with, as far into the name as
        #  trying every kind of known_atom gets: r, u, f, t, d, b, s, or m (in either case, and including the long s,
        #  which CaselessLiteral matches as an s), fs or sf, or any order of d and r and of one of b, f, or t with them
        #  (as in dfr"..." or rb"...")
        literal_prefix_regex = (
            r"[uUmM]"
            + r"|[sS\u017f][fF]?"
            + r"|[fF](?:[sS\u017f]|[dD][rR]?|[rR][dD]?)?"
            + r"|[tTbB](?:[dD][rR]?|[rR][dD]?)?"
            + r"|[dD](?:[rR][bBfFtT]?|[bBfFtT][rR]?)?"
            + r"|[rR](?:[dD][bBfFtT]?|[bBfFtT][dD]?)?"
        )
        quote_or_lbrace = r"[" + strwrapper + r"\u201c\u201d\u2018\u2019{]"
        # what a known_atom can start with: a number, an ellipsis, a string (or the invalid unicode quotation marks that
        #  string_item checks for), a bracket, a constant, or the letters above followed by a string or a brace (which is
        #  checked first since otherwise every other name, before getting to refname, would have to go through every
        #  kind of known_atom)
        known_atom_start = regex_item(
            r"[0-9.\u2026\[{" + strwrapper + r"\u201c\u201d\u2018\u2019]"
            + r"|\(\|"
            + r"|(?:" + "|".join(const_vars) + r")\b"
            + r"|(?:" + literal_prefix_regex + r")" + quote_or_lbrace
        )
        # for known_atom, type should be known at compile time
        known_atom = (
            FollowedBy(known_atom_start) + (
                const_atom
                | string_atom
                | list_item
                | dict_literal
                | dict_comp
                | set_literal
                # set_letter_literal must come before dict_letter_literal, since f{} is still a frozenset
                | set_letter_literal
                | dict_letter_literal
                | lazy_list
                | lazy_comp
            )
            # a name that starts with the letters of a string prefix or of a set or dict literal fails exactly where
            #  trying every kind of known_atom would have: right after those letters (without skipping whitespace,
            #  as inside the combine of each kind), where no string or brace is
            | regex_item(literal_prefix_regex) + NoMatch().leaveWhitespace()
        )
        # known_atom must come before name to properly parse string prefixes
        non_paren_atom = known_atom | refname
        atom = (
            non_paren_atom
            | paren_atom
            | passthrough_atom
        )
        # (<op>).__name__ for a custom operator <op>, which is the name of the operator's function as a string;
        #  it's only an atom of an expression, where it's read, not of what's assigned to or deleted, where
        #  it's the attribute of the function, like any other
        custom_op_name_str = Forward()
        custom_op_name_str_ref = (
            lparen.suppress()
            + custom_op_name
            + rparen.suppress()
            + dot.suppress()
            + regex_item(r"__name__\b").suppress()
        )
        expr_atom = (
            non_paren_atom
            | custom_op_name_str
            | paren_atom
            | passthrough_atom
        )

        typedef_trailer = Forward()
        typedef_or_expr = Forward()

        # what comes after the operator of a left operator section, as in (x |> .): the operand before
        #  such an operator ends there, even where it otherwise couldn't end right before that operator
        section_end = dot + rparen

        simple_trailer = any_of(
            condense(dot + unsafe_name),
            condense(lbrack + subscriptlist + rbrack),
            use_adaptive=False,
        )
        call_trailer = (
            function_call
            | invalid_syntax(dollar + questionmark, "'?' must come before '$' in None-coalescing partial application")
            | Group(dollar + ~lparen + ~lbrack + ~section_end)  # keep $ for item_handle
        )
        known_trailer = typedef_trailer | (
            Group(condense(dollar + lbrack) + subscriptgroup + rbrack.suppress())  # $[
            | Group(condense(dollar + lbrack + rbrack))  # $[]
            | Group(condense(lbrack + rbrack))  # []
            | Group(questionmark)  # ?
            | Group(dot + ~unsafe_name + ~lbrack + ~dot)  # .
        ) + ~questionmark
        partial_trailer = (
            Group(fixto(dollar, "$(") + function_call)  # $(
            | Group(fixto(dollar + lparen, "$(?") + questionmark_call_tokens) + rparen.suppress()  # $(?
        ) + ~questionmark
        partial_trailer_tokens = Group(dollar.suppress() + function_call_tokens)

        no_partial_complex_trailer = call_trailer | known_trailer
        # (every trailer starts with one of these, which is checked first, since trailers are tried after every atom)
        trailer_start = FollowedBy(regex_item(r"[.\[($?]"))
        no_partial_trailer = trailer_start + (simple_trailer | no_partial_complex_trailer)

        complex_trailer = no_partial_complex_trailer | partial_trailer
        trailer = trailer_start + (simple_trailer | complex_trailer)

        # an attribute access, method call, and/or indexing implicit partial is a '.' and then any chain of attributes
        #  (.name), method calls (.name(args)), indexes ([...]), and iterator indexes ($[...]), which are applied to its
        #  argument in order, as in .a[0].b(x); its tokens are a name for each attribute or method, a group of '(' and
        #  any arguments for each call (of the name before it), and a group of '[' or '$[' and the indices for each
        #  index (see implicit_partial_split)
        #  (only a name can be called, so that what's called is always a method of something in the chain: after a
        #  call or an index, as in .m(x)(y) or .[0](x), a call would look like a call of the implicit partial itself)
        #  (there's only this one rule for all of them, rather than one for each kind, so that there's only ever one way
        #  to parse one, whatever order any_of tries its alternatives in)
        implicit_partial_name = unsafe_name + Optional(Group(lparen + Optional(methodcaller_args) + rparen.suppress()))
        implicit_partial_index = Group(
            condense(Optional(dollar) + lbrack)
            + subscriptgrouplist
            + rbrack.suppress()
        )
        implicit_partial_chain_tokens = (
            ~matches_section_start + dot.suppress()
            + (implicit_partial_name | implicit_partial_index)
            + ZeroOrMore((dot.suppress() + implicit_partial_name) | implicit_partial_index)
        )
        implicit_partial_chain = Forward()

        # (in pipes, these are applied directly, like unparenthesized ones; see pipe_handle)
        paren_implicit_partial_chain_tokens = lparen.suppress() + ~only_comp_ahead + implicit_partial_chain_tokens + rparen.suppress()

        implicit_partial_atom = (
            implicit_partial_chain
            | fixto(dot + lbrack + rbrack, "_coconut.operator.getitem")
            | fixto(dot + dollar + lbrack + rbrack, "_coconut_iter_getitem")
        )

        trailer_atom = Forward()
        trailer_atom_ref = expr_atom + ZeroOrMore(trailer)
        atom_item <<= (
            trailer_atom
            | implicit_partial_atom
        )

        no_partial_trailer_atom = Forward()
        no_partial_trailer_atom_ref = expr_atom + ZeroOrMore(no_partial_trailer)
        partial_atom_tokens = no_partial_trailer_atom + partial_trailer_tokens

        # the bracket that some targets start with, unless what's in it is a comprehension, the start of which could still be
        #  parsed as the start of a target with attributes, as in [(f(x)).y, z] = ...
        target_lparen = lparen + ~only_comp_ahead
        target_lbrack = lbrack + ~only_comp_ahead

        # must be kept in sync with expr_assignlist block below
        assignlist = Forward()
        simple_assign = Forward()
        simple_assign_ref = maybeparens(
            target_lparen,
            (
                # refname (or any other atom) if there's a trailer, setname if not
                atom + OneOrMore(ZeroOrMore(complex_trailer) + OneOrMore(simple_trailer))
                | setname
                | passthrough_atom
            ),
            rparen,
        )
        # (an empty target unpacks an empty iterable; () isn't a valid target before Python 3.8, so it's always compiled to [])
        empty_assign_item = fixto(lparen + rparen | lbrack + rbrack, "[]")
        base_assign_item = condense(
            simple_assign
            | target_lparen + assignlist + rparen
            | target_lbrack + assignlist + rbrack
            | empty_assign_item
        )
        # (starred targets are universalized by Compiler.unstar_target)
        star_assign_item = condense(star + base_assign_item)
        assign_item = base_assign_item | star_assign_item
        assignlist <<= itemlist(assign_item, comma, suppress_trailing=False)

        # must be kept in sync with assignlist block above (but with expr_setname)
        expr_assignlist = Forward()
        expr_simple_assign = Forward()
        expr_simple_assign_ref = maybeparens(
            lparen,
            (
                # refname (or any other atom) if there's a trailer, expr_setname if not
                atom + OneOrMore(ZeroOrMore(complex_trailer) + OneOrMore(simple_trailer))
                | expr_setname
                | passthrough_atom
            ),
            rparen,
        )
        expr_base_assign_item = condense(
            expr_simple_assign
            | lparen + expr_assignlist + rparen
            | lbrack + expr_assignlist + rbrack
            | empty_assign_item
        )
        expr_star_assign_item = condense(star + expr_base_assign_item)
        expr_assign_item = expr_base_assign_item | expr_star_assign_item
        expr_assignlist <<= itemlist(expr_assign_item, comma, suppress_trailing=False)

        # must be kept in sync with assignlist block above (but with unsafe_name)
        unsafe_simple_assign = Forward()
        unsafe_simple_assign_ref = maybeparens(
            target_lparen,
            (
                # refname (or any other atom) if there's a trailer, unsafe_name if not
                atom + OneOrMore(ZeroOrMore(complex_trailer) + OneOrMore(simple_trailer))
                | unsafe_name
                | passthrough_atom
            ),
            rparen,
        )

        # (for del, so it can have parenthesized and bracketed groups of targets, as in Python)
        simple_assignlist = Forward()
        empty_del_item = Forward()
        empty_del_item_ref = condense(lparen + rparen)
        simple_assignlist_item = condense(
            simple_assign
            | lparen + simple_assignlist + rparen
            | lbrack + simple_assignlist + rbrack
            | empty_del_item
            | condense(lbrack + rbrack)
        )
        simple_assignlist <<= itemlist(simple_assignlist_item, comma, suppress_trailing=False)
        typed_assign_stmt = Forward()
        # (keeping any parentheses, since e.g. (x): int doesn't make x a local variable)
        typed_assign_target = condense(target_lparen + simple_assign + rparen) | simple_assign
        typed_assign_stmt_ref = (
            # with assignment value, use simple_assign
            typed_assign_target + colon.suppress() + typedef_test + equals.suppress() + test_expr
            # bare annotation, use unsafe_simple_assign
            | (condense(target_lparen + unsafe_simple_assign + rparen) | unsafe_simple_assign) + colon.suppress() + typedef_test
        )
        basic_stmt = Forward()
        # (most statements don't assign anything, so check whether there's an = in the line before trying to parse a target)
        basic_stmt_ref = ZeroOrMore(FollowedBy(regex_item(r"[^\n]*=")) + assignlist + equals) + test_expr

        type_param = Forward()
        type_param_bound_op = lt_colon | colon | le
        type_var_name = stores_loc_item + setname
        type_param_constraint = lparen.suppress() + Group(tokenlist(typedef_test, comma, require_sep=True)) + rparen.suppress()
        # PEP 696 type parameter defaults (kept with the "=" so the handler can find them)
        type_param_default = equals + typedef_test
        # (a TypeVarTuple's default is usually an unpacked tuple, but doesn't have to be)
        type_var_tuple_default = equals + star.suppress() + typedef_test | fixto(equals, "=unstarred") + typedef_test
        type_param_ref = (
            # constraint must come before test
            (type_var_name + type_param_bound_op + type_param_constraint + Optional(type_param_default))("TypeVar constraint")
            | (type_var_name + Optional(type_param_bound_op + typedef_test) + Optional(type_param_default))("TypeVar")
            | (star.suppress() + type_var_name + Optional(type_var_tuple_default))("TypeVarTuple")
            | (dubstar.suppress() + type_var_name + Optional(type_param_default))("ParamSpec")
        )
        type_params = Group(lbrack.suppress() + tokenlist(type_param, comma) + rbrack.suppress())

        type_alias_stmt = Forward()
        type_alias_stmt_ref = (
            # (a subscript without an = after it is part of a type expression, as in 'type list[int] |> f', so it shouldn't be
            #  handled as type parameters)
            ~regex_item(r"type\s+\w+\s*\[(?:[^\[\]]|\[(?:[^\[\]]|\[[^\[\]]*\])*\])*\]\s*(?!\s|=(?!=))")
            + keyword("type").suppress() + outer_setname + Optional(type_params) + equals.suppress() + typedef_test
        )

        await_expr = Forward()
        # (not in 'y = x |> await where:')
        await_expr_ref = keyword("await").suppress() + ~WhereAhead() + atom_item
        type_expr = Forward()
        await_item = (
            # (await or type, or the colon that can come before them, is checked first since this is tried at every operand)
            FollowedBy(regex_item(r":|(?:await|type)\b")) + (await_expr | type_expr)
            | atom_item
        )

        factor = Forward()
        unary = neg_minus | plus | tilde

        # (like Python, the right side of ** can itself use **, as in a**b**c)
        # (power and factor just join their tokens, after checking them for implicit partials like .x)
        power = Forward()
        power_ref = exp_dubstar + ZeroOrMore(unary) + await_item + Optional(power)
        power_in_impl_call = Forward()

        impl_call_arg = Forward()
        unsafe_impl_call_arg = condense((
            disallow_keywords(reserved_vars) + dotted_refname
            | number
            | keyword_atom
        ) + Optional(power_in_impl_call))
        impl_call_item = condense(
            disallow_keywords(reserved_vars)
            + ~non_decimal_num
            + atom_item
            + Optional(power_in_impl_call)
        )
        impl_call = Forward()
        # we need to disable this inside the xonsh parser
        impl_call_ref = Forward()
        unsafe_impl_call_ref = (
            impl_call_item + OneOrMore(impl_call_arg)
        )

        factor_ref = (
            ZeroOrMore(unary) + (
                impl_call
                | await_item + Optional(power)
            )
        )

        mulop = any_of(
            mul_star,
            div_slash,
            div_dubslash,
            percent,
            matrix_at,
        )
        addop = any_of(plus, sub_minus)
        shift = any_of(lshift, rshift)

        term = Forward()
        term_ref = tokenlist(factor, op_may_follow + mulop, allow_trailing=False, suppress=False)

        # we condense all of these down, since Python handles the precedence, not Coconut
        # arith_expr = exprlist(term, addop)
        # shift_expr = exprlist(arith_expr, shift)
        # and_expr = exprlist(shift_expr, amp)
        term_op = any_of(
            addop,
            shift,
            amp,
        )
        # (and_expr, xor_expr, and bar_expr just join their tokens, after checking them for implicit partials like .x)
        and_expr = Forward()
        and_expr_ref = tokenlist(term, op_may_follow + term_op, suppress=False, allow_trailing=False)

        protocol_intersect_expr = Forward()
        protocol_intersect_expr_ref = tokenlist(and_expr, amp_colon, allow_trailing=False)

        xor_expr = Forward()
        xor_expr_ref = tokenlist(protocol_intersect_expr, caret, suppress=False, allow_trailing=False)

        bar_expr = Forward()
        bar_expr_ref = tokenlist(xor_expr, bar, suppress=False, allow_trailing=False)
        or_expr = typedef_or_expr | bar_expr

        chain_expr = Forward()
        chain_expr_ref = tokenlist(or_expr, dubcolon, allow_trailing=False)

        compose_expr = Forward()
        compose_expr_ref = tokenlist(
            chain_expr,
            dotdot + Optional(invalid_syntax(lambdef, "lambdas only allowed after composition pipe operators '..>' and '<..', not '..' (replace '..' with '<..' to fix)")),
            allow_trailing=False,
        )

        # (the backticks work as the parentheses that operator functions and sections need anywhere else)
        update_section_in_backticks = Forward()
        update_section_in_backticks_tokens = update_section_start + test_no_infix
        infix_op <<= backtick.suppress() + (
            # (before the first backtick of a custom operator is taken for the one that closes these)
            FollowedBy(regex_item(r"[^`]*`" + custom_op_var)) + partial_op_item_in_backticks + backtick.suppress()
            | test_no_infix + backtick.suppress()
            | (
                # (this has the same order as op_item)
                partial_op_item_in_backticks
                | matches_section_in_backticks
                | update_section_in_backticks
                | base_op_item
                | quoted_custom_op
            ) + backtick.suppress()
        )
        infix_expr = Forward()
        infix_item = Forward()
        infix_item_ref = (
            Group(Optional(compose_expr))
            + OneOrMore(
                # (as in 'y = x `f` where:')
                infix_op + Group(Optional(~WhereAhead() + (
                    # lambdef must come first
                    lambdef | compose_expr
                )))
            )
        )
        infix_expr <<= (
            compose_expr + ~backtick
            | infix_item
        )

        none_coalesce_expr = Forward()
        none_coalesce_expr_ref = tokenlist(infix_expr, dubquestion, allow_trailing=False)

        comp_pipe_op = any_of(
            comp_pipe,
            comp_star_pipe,
            comp_back_pipe,
            comp_back_star_pipe,
            comp_dubstar_pipe,
            comp_back_dubstar_pipe,
            comp_none_dubstar_pipe,
            comp_back_none_dubstar_pipe,
            comp_none_star_pipe,
            comp_back_none_star_pipe,
            comp_none_pipe,
            comp_back_none_pipe,
            use_adaptive=False,
        )
        comp_pipe_item = Forward()
        # (the ~section_ends are what let a left operator section's operand end before its operator, as in (f ..> .))
        comp_pipe_item_ref = (
            OneOrMore(none_coalesce_expr + comp_pipe_op + ~section_end) + (
                # lambdef must come first
                lambdef | none_coalesce_expr
            )
        )
        # (every composition pipe starts with one of these, checked before trying them all after the first operand of
        #  every expression that isn't followed by something that always ends it)
        comp_pipe_op_start = FollowedBy(regex_item(r"[.<\u2218]"))
        comp_pipe_expr = (
            none_coalesce_expr + ~(op_may_follow + comp_pipe_op_start + comp_pipe_op + ~section_end)
            | comp_pipe_item
        )

        pipe_op = any_of(
            pipe,
            star_pipe,
            dubstar_pipe,
            back_pipe,
            back_star_pipe,
            back_dubstar_pipe,
            none_pipe,
            none_star_pipe,
            none_dubstar_pipe,
            back_none_pipe,
            back_none_star_pipe,
            back_none_dubstar_pipe,
            use_adaptive=False,
        )
        pipe_namedexpr_partial = lparen.suppress() + setname + (colon_eq + dot + rparen).suppress()

        # (the ~section_end is what lets a left operator section's operand end before its operator, as in (x |> f |> .))
        pipe_item_op = pipe_op + ~section_end

        # make sure to keep these three definitions in sync
        pipe_item = (
            # we need the pipe_op since any of the atoms could otherwise be the start of an expression
            labeled_group(keyword("await"), "await") + pipe_item_op
            | labeled_group(partial_atom_tokens, "partial") + pipe_item_op
            | labeled_group(implicit_partial_chain_tokens, "implicit partial") + pipe_item_op
            | labeled_group(paren_implicit_partial_chain_tokens, "paren implicit partial") + pipe_item_op
            | labeled_group(partial_op_atom_tokens, "op partial") + pipe_item_op
            | labeled_group(update_section_atom_tokens, "update") + pipe_item_op
            | labeled_group(partial_arr_concat_tokens, "arr concat partial") + pipe_item_op
            | labeled_group(pipe_namedexpr_partial, "namedexpr") + pipe_item_op
            # expr must come at end
            | labeled_group(comp_pipe_expr, "expr") + pipe_item_op
        )
        pipe_augassign_item = (
            # should match pipe_item but with pipe_op -> end_simple_stmt_item and no expr
            labeled_group(keyword("await"), "await") + end_simple_stmt_item
            | labeled_group(partial_atom_tokens, "partial") + end_simple_stmt_item
            | labeled_group(implicit_partial_chain_tokens, "implicit partial") + end_simple_stmt_item
            | labeled_group(paren_implicit_partial_chain_tokens, "paren implicit partial") + end_simple_stmt_item
            | labeled_group(partial_op_atom_tokens, "op partial") + end_simple_stmt_item
            | labeled_group(update_section_atom_tokens, "update") + end_simple_stmt_item
            | labeled_group(partial_arr_concat_tokens, "arr concat partial") + end_simple_stmt_item
            | labeled_group(pipe_namedexpr_partial, "namedexpr") + end_simple_stmt_item
        )
        last_pipe_item = Group(
            lambdef("expr")
            # we need longest here because there's no following pipe_op we can use as above
            | longest(
                keyword("await")("await"),
                partial_atom_tokens("partial"),
                implicit_partial_chain_tokens("implicit partial"),
                # (this must come before expr, which it's the same length as)
                paren_implicit_partial_chain_tokens("paren implicit partial"),
                partial_op_atom_tokens("op partial"),
                update_section_atom_tokens("update"),
                partial_arr_concat_tokens("arr concat partial"),
                pipe_namedexpr_partial("namedexpr"),
                comp_pipe_expr("expr"),
            )
        )

        normal_pipe_expr = Forward()
        normal_pipe_expr_tokens = OneOrMore(pipe_item) + last_pipe_item
        # (every pipe starts with one of these, checked before trying them all after every expression that isn't
        #  followed by something that always ends it)
        pipe_op_start = FollowedBy(regex_item(r"[|<*?\u21a4\u21a6]"))
        pipe_expr = (
            comp_pipe_expr + ~(op_may_follow + pipe_op_start + pipe_item_op)
            | normal_pipe_expr
        )

        # what always ends an expr: a delimiter, a comparison, or a keyword
        expr_end = FollowedBy(regex_item(r"[,)\]};\n#]|:(?![:=\w])|[=!<>]=|=(?!>)|(?:and|or|not|in|is|if|else|for|as)\b"))
        # fast path for the very common case of a single atom, which would otherwise have to go through every level of
        #  the expression grammar, all of which just pass it through unchanged (if anything comes after the atom, it
        #  doesn't get parsed again, since the slow path tries it at the same place)
        #  (what looks like a call of type might be a type expression, as in type (int -> str)?, which only the slow path tries)
        fast_atom = ~regex_item(r"type[ \t\f]*\(") + trailer_atom
        expr <<= (
            fast_atom + expr_end
            | pipe_expr
        )

        # though 3.9 allows tests in the grammar here, they still raise a SyntaxError later
        star_expr <<= Group(star + expr)
        dubstar_expr <<= Group(dubstar + expr)

        # (these all check for unparenthesized ?? operands, whose meaning changes in Coconut v4)
        comparison = Forward()
        comparison_ref = tokenlist(expr, op_may_follow + comp_op, suppress=False, allow_trailing=False)
        # x [not] matches <pattern> has the same precedence as x [not] in y, but doesn't chain
        matches_test = Forward()
        matches_whole_pattern = Forward()
        matches_whole_pattern_ref = whole_pattern(matches_pattern)
        matches_whole_pattern_in_backticks = Forward()
        matches_whole_pattern_in_backticks_ref = whole_pattern(matches_pattern_in_backticks)
        matches_test_ref = (
            expr
            # (checked first since this is tried after every comparison operand, and the keywords are rarely there)
            # (in 'match matches:', it's match that's the keyword)
            + FollowedBy(regex_item(
                r"(?=:|(?:not|matches)\b)(?!(?:" + "|".join(r"(?<=\bmatch[ \t]{" + str(i) + r"})" for i in range(1, 5))
                + r")matches[ \t\f]*(?:[:,.]|(?:and|or|if|is)\b))"
            ))
            + ~PythonNameAhead(r":matches\b", after_colon=True)
            + addspace(Optional(keyword("not")) + keyword("matches"))
            # (where the pattern starts and ends is used to tell what's inside of it; see is_bound_by_matches_pattern_around)
            - stores_loc_item
            + matches_whole_pattern
            + stores_loc_item
        )
        matches_section_kwd = matches_section_start + dot.suppress() + addspace(Optional(keyword("not")) + keyword("matches"))
        matches_section_ref = matches_section_kwd + stores_loc_item + matches_whole_pattern + stores_loc_item
        matches_section_in_backticks_ref = matches_section_kwd + stores_loc_item + matches_whole_pattern_in_backticks + stores_loc_item
        not_test = Forward()
        not_test_ref = ZeroOrMore(keyword("not")) + (matches_test | comparison)
        # we condense "and" and "or" into one, since Python handles the precedence, not Coconut
        # and_test = exprlist(not_test, keyword("and"))
        # test_item = exprlist(and_test, keyword("or"))
        test_item = Forward()
        test_item_ref = tokenlist(not_test, keyword("and") | keyword("or"), suppress=False, allow_trailing=False)

        simple_stmt_item = Forward()
        unsafe_simple_stmt_item = Forward()
        simple_stmt = Forward()
        stmt = Forward()
        suite = Forward()
        nocolon_suite = Forward()
        base_suite = Forward()

        fat_arrow = Forward()
        lambda_arrow = Forward()
        # (the deprecated -> of a lambda, whose handler warns about it)
        lambda_dash_arrow = Forward()
        lambda_dash_arrow_ref = arrow.suppress()
        lambda_fat_arrow = Forward()

        keyword_lambdef_params = maybeparens(lparen, set_args_list, rparen)
        arrow_lambdef_params = (
            lparen.suppress() + set_args_list + rparen.suppress()
            | expr_setname
        )

        keyword_lambdef = Forward()
        keyword_lambdef_ref = addspace(keyword("lambda") + condense(keyword_lambdef_params + colon))
        arrow_lambdef = attach(arrow_lambdef_params + lambda_arrow, lambdef_handle)
        lambdef_base = any_of(
            arrow_lambdef,
            # (a keyword lambda starts with lambda, λ, or the colon that can come before λ, which is checked first since
            #  this is tried wherever a lambda could start)
            FollowedBy(regex_item(r"[:\u03bb]|lambda\b")) + keyword_lambdef,
        )

        match_guard = Optional(keyword("if").suppress() + namedexpr_test)
        closing_stmt = (
            # (nothing longer can match if what comes next is a closing bracket or the end of the line, so don't parse it all
            #  again as a statement)
            new_testlist_star_expr("tests") + FollowedBy(regex_item(r"[)\]}\n]"))
            | longest(new_testlist_star_expr("tests"), unsafe_simple_stmt_item)
        )
        stmt_lambdef_match_params = Group(lparen.suppress() + match_args_list + match_guard + rparen.suppress())
        stmt_lambdef_params = Optional(
            attach(setname, add_parens_handle)
            | parameters
            | stmt_lambdef_match_params,
            default="(_=None)",
        )
        lambdef_stmt_item = InStatementAhead(";") + simple_stmt_item + semicolon.suppress()
        stmt_lambdef_body = Group(
            Group(OneOrMore(lambdef_stmt_item)) + Optional(closing_stmt)
            | Group(ZeroOrMore(lambdef_stmt_item)) + closing_stmt,
        )

        no_fat_arrow_stmt_lambdef_body, _fat_arrow = disable_inside(stmt_lambdef_body, unsafe_fat_arrow)
        fat_arrow <<= _fat_arrow
        stmt_lambdef_suite = (
            # (if there's still something after the body that would've been part of it if it could be, then the body is only the start
            #  of a return type that isn't an expression, such as the 'list' of 'list[(int; str)]' or the 'int' of 'int | (int; str)')
            lambda_dash_arrow + no_fat_arrow_stmt_lambdef_body + ~regex_item(r"=>|\u21d2|->|\u2192|[\[(|&?$.]")
            | Optional(arrow.suppress() + typedef_test) + fat_arrow.suppress() + stmt_lambdef_body
        )

        general_stmt_lambdef = (
            Group(any_len_perm(
                keyword("async"),
                keyword("copyclosure"),
            )) + keyword("def").suppress()
            + stmt_lambdef_params
            + stmt_lambdef_suite
        )
        match_stmt_lambdef = (
            Group(any_len_perm(
                keyword("match").suppress(),
                keyword("async"),
                keyword("copyclosure"),
            )) + keyword("def").suppress()
            + stmt_lambdef_match_params
            + stmt_lambdef_suite
        )
        stmt_lambdef_ref = trace(
            general_stmt_lambdef
            | match_stmt_lambdef
        ) + (
            # (where the rest of an assignment can't be parsed, as in '(def () => x = `f` y) |> g' when trying to parse the parentheses
            #  as a section with an infix function, this would only be its target)
            ~regex_item(r"=(?![=>])")
        ) + (
            fixto(FollowedBy(comma), ",")
            | fixto(always_match, "")
        ) + stores_loc_item
        # what a statement lambda can start with: one of its keywords, or the colon that can come before a keyword (whether
        #  or not a keyword follows it), so that, wherever this fails, trying every kind of statement lambda would have
        #  failed without getting past where it started (which is checked first, before entering func_manage, since a
        #  statement lambda is tried wherever a test could start, and failing to find any of its keywords takes dozens
        #  of parses; see Compiler.bind)
        stmt_lambdef_start = regex_item(r":|(?:async|copyclosure|match|def)\b")

        # what a lambda without a statement can start with: a lambda arrow (for an implicit lambda), what a keyword lambda
        #  starts with, the parenthesis that its parameters can start with, or a name followed by a lambda arrow (with only
        #  whitespace between them, since that's all the tokens between them skip), so that, wherever this fails, trying it
        #  would have failed (which is checked first, before entering has_expr_setname_manage, since such a lambda is tried
        #  wherever a test could start, and a name is a test far more often than it's the parameter of a lambda)
        #  (a parenthesis can also start a named tuple, whose values would otherwise be parsed as the defaults of parameters first)
        expr_lambdef_start = (
            FollowedBy(regex_item(r"[(:\u03bb]|lambda\b|[=-]>|[\u21d2\u2192]|\\?\w+[ \t\f]*(?:[=-]>|[\u21d2\u2192])"))
            + ~NamedTupleAhead()
        )

        basic_lambdef = Forward()
        basic_lambdef_ref = lambdef_base + test

        # (implicit lambdas, (=> <body>), are handled with their bodies, since type checkers see them differently)
        expr_lambdef_ref = (
            attach(lambda_arrow + test, implicit_lambdef_handle)
            | basic_lambdef
        )

        typedef_callable_arg = Group(
            test("arg")
            # *Ts, as in (int, *Ts) -> str (PEP 677), which is Unpack[Ts] below 3.11, as in a subscript
            | typedef_star_subscript("arg")
            | (dubstar.suppress() + refname)("paramspec")
        )
        typedef_callable_params = Optional(Group(
            labeled_group(maybeparens(lparen, ellipsis_tokens, rparen), "ellipsis")
            # (in types like ()? and (int)[], the parentheses are only the start of the one parameter's type)
            | lparen.suppress() + ~only_comp_ahead + Optional(tokenlist(typedef_callable_arg, comma)) + rparen.suppress() + FollowedBy(arrow)
            | labeled_group(negable_atom_item, "arg")
        ))
        unsafe_typedef_callable = Forward()
        unsafe_typedef_callable_ref = (
            Optional(keyword("async"), default="")
            + typedef_callable_params
            + arrow.suppress()
            + typedef_test
        )

        unsafe_typedef_trailer = (  # use special type signifier for item_handle
            Group(fixto(lbrack + rbrack, "type:[]"))
            | Group(fixto(dollar + lbrack + rbrack, "type:$[]"))
            | Group(fixto(questionmark + ~questionmark, "type:?"))
        )

        unsafe_typedef_or_expr = Forward()
        unsafe_typedef_or_expr_ref = tokenlist(xor_expr, bar, allow_trailing=False, at_least_two=True)

        unsafe_typedef_tuple = Forward()
        unsafe_typedef_tuple_ref = (
            # should mimic testlist_star_namedexpr but with require_sep=True
            tokenlist(Group(namedexpr_test) | star_expr, fixto(semicolon, ","), suppress=False, require_sep=True)
            # (;) is the type of an empty tuple
            | semicolon.suppress()
        )

        unsafe_typedef_ellipsis = ellipsis_tokens

        unsafe_typedef_op_item = attach(base_op_item, typedef_op_item_handle)

        # type expressions, type <type>, where the type goes only as far as | does (as opposed to in an annotation), so that what
        #  comes after it (such as in type int |> f or type int if x else y) is ordinary code
        unsafe_type_expr_typedef = Forward()
        # (type x y stays a syntax error, since it's most likely type x = y without the =)
        no_impl_call_type_expr_typedef, _impl_call_arg = disable_unbracketed_inside(
            unsafe_type_expr_typedef,
            unsafe_impl_call_arg,
        )
        # (every argument starts with a word character, a backslash, or a dot, checked first since an argument is tried
        #  after every operand that could be a function, and almost never there)
        impl_call_arg <<= FollowedBy(regex_item(r"[\w\\.]")) + _impl_call_arg
        type_expr_callable = Forward()
        type_expr_callable_ref = (
            Optional(keyword("async"), default="")
            + typedef_callable_params
            + arrow.suppress()
            + unsafe_type_expr_typedef
        )
        unsafe_type_expr_typedef <<= type_expr_callable | or_expr

        unsafe_typedef_test, _type_expr_typedef, typedef_callable, _typedef_trailer, _typedef_or_expr, _typedef_tuple, _typedef_ellipsis, _typedef_op_item, _typedef_star_subscript = disable_outside(
            (test, no_impl_call_type_expr_typedef),
            unsafe_typedef_callable,
            unsafe_typedef_trailer,
            unsafe_typedef_or_expr,
            unsafe_typedef_tuple,
            unsafe_typedef_ellipsis,
            unsafe_typedef_op_item,
            star_subscript,
        )
        typedef_star_subscript <<= _typedef_star_subscript
        typedef_trailer <<= _typedef_trailer
        typedef_or_expr <<= _typedef_or_expr
        typedef_tuple <<= _typedef_tuple
        typedef_ellipsis <<= _typedef_ellipsis
        typedef_op_item <<= _typedef_op_item

        # (in a type, -> is for the types of functions, and => has to be in brackets, since it can also be what comes after a return type)
        typedef_without_dash_arrow, type_expr_typedef, _lambda_dash_arrow = disable_inside(
            (unsafe_typedef_test, _type_expr_typedef),
            lambda_dash_arrow,
        )
        typedef_test_ref, _lambda_fat_arrow = disable_unbracketed_inside(typedef_without_dash_arrow, fat_arrow.suppress(), "=>", "\u21d2")
        lambda_fat_arrow <<= _lambda_fat_arrow
        # (in xonsh, a line that starts with type is a command to pass through, since type is one on Windows)
        xonsh_type_command = Forward()
        type_expr_ref = ~xonsh_type_command + TypeExprKeyword() + type_expr_typedef
        # (checked first since a lambda arrow is tried wherever a lambda could start and after the parameters of
        #  every lambda without a keyword, which are just names, and is almost never there)
        lambda_arrow <<= FollowedBy(regex_item(r"[=-]>|[\u21d2\u2192]")) + any_of(lambda_fat_arrow, _lambda_dash_arrow)

        alt_ternary_expr = attach(keyword("if").suppress() + test_item + keyword("then").suppress() + test_item + keyword("else").suppress() + test, alt_ternary_handle)
        # fast path for the very common case of a test that's just a name or an atom (see expr)
        #  (what's after a colon also gets tried, as it does when looking for a 'matches' there (see base_keyword), since what
        #  a parse error says depends on how far parsing got; and a \u03bb before a colon can be a lambda)
        test_end = FollowedBy(
            regex_item(r"[,)\]};\n#]|=(?![=>])")
            | regex_item(r"(?<!\u03bb)(?<!\u03bb[ \t\f])(?<!\u03bb[ \t\f]{2}):(?![:=\w])") + always_match
        )
        fast_test = refname + test_end | fast_atom + test_end
        test <<= (
            fast_test
            | typedef_callable
            | lambdef
            # must come near end since it includes plain test_item
            | addspace(test_item + Optional(keyword("if") + test_item + keyword("else") + test))
            | alt_ternary_expr
        )

        namedexpr = Forward()
        namedexpr_ref = addspace(
            setname + colon_eq + (
                test + ~colon_eq
                | attach(namedexpr, add_parens_handle)
            )
        )
        namedexpr_test <<= (
            fast_test
            | test + ~colon_eq
            | namedexpr
        )

        new_namedexpr = Forward()
        new_namedexpr_ref = namedexpr_ref
        new_namedexpr_test <<= (
            fast_test
            | test + ~colon_eq
            | new_namedexpr
        )

        classdef = Forward()
        decorators = Forward()
        class_function_call_tokens, _class_star_subscript = disable_outside(
            function_call_tokens,
            star_subscript,
        )
        class_star_subscript <<= _class_star_subscript
        classlist = Forward()
        unchecked_classlist = Group(
            Optional(class_function_call_tokens)
            + ~equals,  # don't match class destructuring assignment
        )
        classlist_ref = Forward()
        class_suite = suite | attach(newline, class_suite_handle)
        # (what starts with 'class A(x) = ' or 'data A(x) = ' is a pattern)
        class_keyword = keyword("class").suppress() + ~DestructuringAhead()
        data_keyword = keyword("data").suppress() + ~DestructuringAhead()
        classdef_ref = (
            Optional(decorators, default="")
            + class_keyword
            + classname
            + Optional(type_params, default=())
            + classlist
            + class_suite
        )

        async_comp_for = Forward()
        comp_iter = Forward()
        comp_it_item = Forward()
        comp_it_item_ref = (
            invalid_syntax(maybeparens(lparen, namedexpr, rparen), "PEP 572 disallows assignment expressions in comprehension iterable expressions")
            | test_item
        )
        base_comp_for = Forward()
        base_comp_for_ref = keyword("for") + expr_assignlist + keyword("in") + comp_it_item + Optional(comp_iter)
        async_comp_for_ref = addspace(keyword("async") + base_comp_for)
        comp_for_ref = base_comp_for | async_comp_for
        # (which can't be a lambda, since Python 3.9)
        comp_if = addspace(keyword("if") + test_item + Optional(comp_iter))
        # pattern-matching for clauses only get used if the target isn't a valid assignment target
        comp_iter <<= any_of(comp_for, comp_if) | match_comp_for
        match_comp_pattern = Forward()
        match_comp_for_ref = Group(
            # handles [async] [match] for and match async for
            any_len_perm(
                keyword("match").suppress(),
                keyword("async"),
            )
            + keyword("for").suppress()
            + match_comp_pattern
            + keyword("in").suppress()
            + comp_it_item
        ) + Optional(comp_iter, default="")
        # (these have to be one item, and thus one parsing context, so that what comes before the for isn't parsed twice)
        normal_comp_expr_ref = (
            namedexpr_test + (comp_for | match_comp_for)
            # (this can never match, but it's what gets the furthest in (x + for y in z))
            | only_comp_ahead + test_no_infix + partialable_op + dot + rparen
        )
        # PEP 798 iterable unpacking in comprehensions
        unpack_comp_expr = Forward()
        unpack_comp_expr_ref = star.suppress() + unpack_comp_item + (comp_for | match_comp_for)
        # (what's in brackets is always tried as a comprehension, so check whether there's a for in them first)
        comprehension_expr <<= comp_ahead + (
            normal_comp_expr
            | unpack_comp_expr
        )

        return_stmt = addspace(keyword("return") - Optional(new_testlist_star_expr))

        complex_raise_stmt = Forward()
        pass_stmt = keyword("pass")
        break_stmt = keyword("break")
        continue_stmt = keyword("continue")
        simple_raise_stmt = addspace(keyword("raise") + Optional(test)) + ~keyword("from")
        complex_raise_stmt_ref = keyword("raise").suppress() + test + keyword("from").suppress() - test

        imp_name = (
            # maybeparens allows for using custom operator names here
            maybeparens(lparen, setname, rparen)
            | passthrough_item
        )
        unsafe_imp_name = (
            # should match imp_name except with unsafe_name instead of setname
            maybeparens(lparen, unsafe_name, rparen)
            | passthrough_item
        )
        dotted_imp_name = (
            dotted_module_setname
            | passthrough_item
        )
        unsafe_dotted_imp_name = (
            # should match dotted_imp_name except with unsafe_dotted_name
            unsafe_dotted_name
            | passthrough_item
        )
        imp_as = keyword("as").suppress() - imp_name
        import_item = Group(
            unsafe_dotted_imp_name + imp_as
            | dotted_imp_name
        )
        # operator <op> in the names of a from import, which operator_proc leaves in place with <op> replaced by its name
        imp_operator_name = keyword("operator").suppress() + FollowedBy(custom_op_name) + setname
        from_import_item = Group(
            imp_operator_name
            | unsafe_imp_name + imp_as
            | imp_name
        )

        import_names = Group(
            maybeparens(lparen, tokenlist(import_item, comma), rparen)
            | star
        )
        from_import_names = Group(
            maybeparens(lparen, tokenlist(from_import_item, comma), rparen)
            | star
        )
        basic_import = keyword("import").suppress() - import_names
        import_from_name = condense(
            ZeroOrMore(unsafe_dot) + unsafe_dotted_name
            | OneOrMore(unsafe_dot)
            | star
        )
        from_import = (
            keyword("from").suppress()
            - import_from_name
            - keyword("import").suppress() - from_import_names
        )
        import_stmt = Forward()
        import_stmt_ref = Optional(keyword("lazy"), default="") + (from_import | basic_import)

        augassign_stmt = Forward()
        # x <op>= y for a custom operator <op>, which operator_proc turns into x `<op name>`= y
        #  (the name is a reference to the operator's function like any other, so that it's checked and counts as a use of it)
        custom_op_augassign = combine(
            unsafe_backtick
            + FollowedBy(regex_item(custom_op_var + r"(?:_U[0-9a-f]+)+`=(?!=)"))
            + refname
            + Literal("`=")
        )
        augassign_rhs = (
            labeled_group(custom_op_augassign + test_expr, "simple")
            # (every other augmented assignment operator starts with a symbol, other than some that end what's before it, which is
            #  checked first, since most statements aren't augmented assignments)
            | FollowedBy(regex_item(r"[^\w\s)\]},;#=(\[{]")) + (
                # pipe_augassign must come first
                labeled_group(pipe_augassign + pipe_augassign_item, "pipe")
                | labeled_group(augassign + test_expr, "simple")
            )
        )
        augassign_stmt_ref = simple_assign + augassign_rhs

        simple_kwd_assign = attach(
            maybeparens(lparen, itemlist(setname, comma), rparen) + Optional(equals.suppress() + test_expr),
            simple_kwd_assign_handle,
        )
        kwd_augassign = Forward()
        kwd_augassign_ref = setname + augassign_rhs
        kwd_assign = (
            kwd_augassign
            | simple_kwd_assign
        )
        global_stmt = Forward()
        global_stmt_ref = addspace(keyword("global") + kwd_assign)
        nonlocal_stmt = Forward()
        nonlocal_stmt_ref = addspace(keyword("nonlocal") + kwd_assign)

        del_stmt = Forward()
        del_stmt_ref = keyword("del").suppress() - simple_assignlist

        interior_name_match = labeled_group(setname, "var")
        interior_paren_match = labeled_group(lparen.suppress() + match + rparen.suppress(), "paren")
        matchlist_anon_named_tuple_item = (
            Group(Optional(dot) + unsafe_name) + equals + match
            | Group(Optional(dot) + interior_name_match) + equals
        )
        matchlist_data_item = (
            matchlist_anon_named_tuple_item
            | dubstar + match
            | Optional(star) + match
        )
        matchlist_data = Group(Optional(tokenlist(Group(matchlist_data_item), comma)))
        matchlist_anon_named_tuple = Optional(tokenlist(Group(matchlist_anon_named_tuple_item), comma))

        match_check_equals = Forward()
        match_check_equals_ref = equals

        match_dotted_name_const = Forward()
        # Python 3.15 allows a unary plus as well as a unary minus in literal patterns
        match_number_sign = neg_minus | plus.suppress()
        complex_number = condense(Optional(match_number_sign) + number + (plus | sub_minus) + Optional(match_number_sign) + imag_num)
        # (dotted_const marks the constants that are Python's value patterns, for Matcher.get_used_code)
        match_dotted_const = match_dotted_name_const("dotted_const")
        match_const = condense(
            (eq.suppress() | match_check_equals) + negable_atom_item
            | string_atom
            | complex_number
            | Optional(match_number_sign) + number
        ) | match_dotted_const
        empty_const = (
            fixto(set_f + lbrace + rbrace, "f{}")  # (which is deprecated)
            | fixto(
                lparen + rparen
                | lbrack + rbrack
                | set_letter + lbrace + rbrace,
                "()",
            )
        )

        # (None, True, and False are only equality checks where they're in a dictionary or set)
        match_item_const = Forward()
        match_set_item = Group(match_item_const)
        # (a tuple of constants is a group of its items, each of which is the same as an item of a set, rather than a string)
        match_item_const <<= (
            keyword_atom
            | match_const
            | lparen.suppress() + match_item_const + rparen.suppress()
            | Group(lparen.suppress() + Optional(
                match_set_item + comma.suppress() + Optional(tokenlist(match_set_item, comma))
            ) + rparen.suppress())
        )
        match_pair = Group(match_item_const + colon.suppress() + match)
        matchlist_dict = Group(Optional(tokenlist(match_pair, comma)))
        set_star = star.suppress() + (keyword(wildcard) | empty_const)

        matchlist_tuple_items = (
            match + OneOrMore(comma.suppress() + match) + Optional(comma.suppress())
            | match + comma.suppress()
        )
        matchlist_tuple = Group(Optional(matchlist_tuple_items))
        matchlist_list = Group(Optional(tokenlist(match, comma)))
        match_list = Group(lbrack + matchlist_list + rbrack.suppress())
        match_tuple = Group(lparen + matchlist_tuple + rparen.suppress())
        match_lazy = Group(lbanana + matchlist_list + rbanana.suppress())

        # (an operator section, as in x `. > 2` or x `(. > 2)`, is the same check as x `(>)` 2, just without making a partial for it)
        section_check = Forward()
        section_check_ref = backtick.suppress() + (
            right_partial_tokens_in_backticks
            | lparen.suppress() + right_partial_tokens + rparen.suppress()
        ) + backtick.suppress()
        infix_check = Group(section_check | infix_op + Optional(negable_atom_item))

        # f_string_atom must come first
        match_string_literal = f_string_atom("f_string") | fixed_len_string_tokens("string")
        match_string = make_split_match(
            match_string_literal,
            in_nested_parens(match_string_literal, r"[bBuUrRfFdD]{0,3}" + strwrapper, rparen),
            interior_name_match,
            interior_paren_match,
            plus,
            at_least_two=True,
        )("string_sequence")
        seq_literal = match_list | match_tuple
        sequence_match = make_split_match(
            seq_literal("literal"),
            in_nested_parens(seq_literal, r"\[", rparen)("literal"),
            interior_name_match,
            interior_paren_match,
            plus,
        )("sequence")
        iter_literal = seq_literal | match_lazy
        iter_match = make_split_match(
            iter_literal("literal"),
            in_nested_parens(iter_literal, r"\[", rparen)("literal"),
            interior_name_match,
            interior_paren_match,
            unsafe_dubcolon,
            at_least_two=True,
        )("iter")
        matchlist_star = interleaved_tokenlist(
            star.suppress() + match("capture"),
            match("elem"),
            comma,
            allow_trailing=True,
        )
        star_match = (
            lbrack.suppress() + matchlist_star + rbrack.suppress()
            | lparen.suppress() + matchlist_star + rparen.suppress()
        )("star")
        lazy_star_match = (lbanana.suppress() + matchlist_star + rbanana.suppress())("lazy_star")

        # (view patterns come first, since <expr> -> <pattern> starts with what looks like other patterns)
        #  (nor can a comprehension be a pattern, but what it starts with could be parsed as the start of a view pattern)
        base_match_no_view = ~(regex_item(r"\(\||[(\[{]") + only_comp_ahead) + (
            match_string
            | (match_const + always_match)("const")
            | (keyword_atom | keyword("is").suppress() + negable_atom_item)("is")
            | (keyword("in").suppress() + negable_atom_item)("in")
            | iter_match
            | match_lazy("lazy")
            | lazy_star_match
            | sequence_match
            | star_match
            | (lparen.suppress() + match + rparen.suppress())("paren")
            | (lbrace.suppress() + matchlist_dict + Optional(dubstar.suppress() + (setname | condense(lbrace + rbrace)) + Optional(comma.suppress())) + rbrace.suppress())("dict")
            | (
                Group(Optional(set_letter))
                + lbrace.suppress()
                + (
                    Group(tokenlist(match_set_item, comma, allow_trailing=False)) + Optional(comma.suppress() + set_star + Optional(comma.suppress()))
                    | Group(always_match) + set_star + Optional(comma.suppress())
                    | Group(Optional(tokenlist(match_set_item, comma)))
                ) + rbrace.suppress()
            )("set")
            | (keyword("data").suppress() + dotted_refname + lparen.suppress() + ~only_comp_ahead + matchlist_data + rparen.suppress())("data")
            | (keyword("class").suppress() + dotted_refname + lparen.suppress() + ~only_comp_ahead + matchlist_data + rparen.suppress())("class")
            | (dotted_refname + lparen.suppress() + ~only_comp_ahead + matchlist_data + rparen.suppress())("data_or_class")
            | (lparen.suppress() + matchlist_anon_named_tuple + rparen.suppress())("anon_named_tuple")
            # (the wildcard doesn't bind anything, so it isn't a setname)
            | Optional(keyword("as").suppress()) + (keyword(wildcard) | setname)("var")
            # (an infix check with nothing before it is one with a wildcard before it)
            | (Group(fixto(FollowedBy(unsafe_backtick), wildcard)("var")) + infix_check)("infix")
        )
        base_match = Group((negable_atom_item + arrow.suppress() + match)("view") | base_match_no_view)

        matchlist_isinstance = base_match + OneOrMore(keyword("is").suppress() + negable_atom_item)
        isinstance_match = (
            labeled_group(matchlist_isinstance, "isinstance_is")
            | base_match
        )

        # (only one of the patterns in an or pattern ends up binding its names)
        bar_or_alternative = alternative(isinstance_match)
        matchlist_bar_or = bar_or_alternative + OneOrMore(bar.suppress() + bar_or_alternative)
        bar_or_match = (
            alternatives(labeled_group(matchlist_bar_or, "or"))
            | isinstance_match
        )

        matchlist_infix = bar_or_match + OneOrMore(infix_check)
        infix_match = (
            labeled_group(matchlist_infix, "infix")
            | bar_or_match
        )

        # the pattern in x matches <pattern> can't have and, or, or as at the top level (including after
        #  the -> of a view pattern), since x matches A() and y should mean (x matches A()) and y,
        #  so those patterns need parentheses (otherwise, these are the same as the patterns above)
        matches_isinstance_item = keyword("is").suppress() + negable_atom_item
        matches_bar_or_match = make_matches_pattern(base_match_no_view, negable_atom_item + arrow.suppress() + matches_pattern, matches_isinstance_item, bar)
        matches_pattern <<= (
            labeled_group(matches_bar_or_match + OneOrMore(infix_check), "infix")
            | matches_bar_or_match
            | labeled_group(not_matches_pattern, "not")
        )
        not_matches_pattern_ref = make_not_pattern(keyword("not"), matches_pattern)
        # (directly in backticks, the next backtick is always the one that closes them)
        matches_pattern_in_backticks <<= ~unsafe_backtick + (
            make_matches_pattern(
                base_match_no_view,
                negable_atom_item + arrow.suppress() + matches_pattern_in_backticks,
                matches_isinstance_item,
                bar,
            )
            | labeled_group(not_matches_pattern_in_backticks, "not")
        )
        not_matches_pattern_in_backticks_ref = make_not_pattern(keyword("not"), matches_pattern_in_backticks)

        # (as in an expression, 'not A | B' is 'not (A | B)', and 'not A and B' is '(not A) and B')
        infix_or_not_match = infix_match | labeled_group(not_match, "not")
        not_match_ref = make_not_pattern(keyword("not"), infix_or_not_match)

        matchlist_as = infix_or_not_match + OneOrMore(keyword("as").suppress() + setname)
        as_match = (
            labeled_group(matchlist_as, "as")
            | infix_or_not_match
        )

        matchlist_and = as_match + OneOrMore(keyword("and").suppress() + as_match)
        and_match = (
            labeled_group(matchlist_and, "and")
            | as_match
        )

        kwd_or_alternative = alternative(and_match)
        matchlist_kwd_or = kwd_or_alternative + OneOrMore(keyword("or").suppress() + kwd_or_alternative)
        kwd_or_match = (
            alternatives(labeled_group(matchlist_kwd_or, "or"))
            | and_match
        )

        # fast paths for the very common cases of a name and of any other pattern that isn't part of a larger one (see expr)
        match_end = FollowedBy(regex_item(r"[,)\]}]"))
        match <<= (
            Group((keyword(wildcard) | setname)("var")) + match_end
            | base_match + match_end
            | kwd_or_match
        )
        # (a pattern that isn't part of another pattern, which is matched as one whole pattern)
        many_match <<= whole_pattern(
            labeled_group(matchlist_star, "star")
            | labeled_group(matchlist_tuple_items, "implicit_tuple")
            | match
        )
        in_or_not_in = Optional(keyword("not")) + keyword("in")
        many_match_before_in <<= match_before(many_match, match, star, comma, in_or_not_in, FollowedBy(in_or_not_in))
        many_match_before_equals = match_before(many_match, match, star, comma, equals, FollowedBy(equals))
        # the pattern of one case in a block of cases, where only one of the cases' patterns ends up binding its names
        #  (the block of cases has to be marked with alternatives)
        # (it has to be just a many_match if nothing that can come after it does, for the error message about that)
        case_pattern = alternative(match_before(many_match, match, star, comma, equals, FollowedBy(match_guard + (colon | equals))) | many_match)

        else_stmt = condense(keyword("else") - suite)
        # (with no line numbers in between, the code that comes before the body of a full_suite or func_suite
        #  gets the line number of the line it starts on, as it should, and block_stmts_handle gives the start of the body its own;
        #  other newline.suppress()s need their handlers to add the right line numbers to whatever comes after them, as noted below)
        block_stmts = Forward()
        block_stmts_ref = OneOrMore(stmt)
        full_suite = colon.suppress() - Group((newline.suppress() - indent.suppress() - block_stmts - dedent.suppress()) | simple_stmt)
        full_match = Forward()
        full_match_ref = (
            keyword("match").suppress()
            + many_match_before_in
            + addspace(Optional(keyword("not")) + keyword("in"))
            + testlist_star_namedexpr
            + match_guard
            # avoid match match-case blocks
            + ~FollowedBy(colon + newline + indent + keyword("case") + ~keyword("def"))
            + full_suite
            - Optional(labeled_group(keyword("else").suppress() - suite, "else"))
        )

        destructuring_stmt = Forward()
        base_destructuring_stmt = Optional(keyword("match").suppress()) + many_match_before_equals + equals.suppress() + test_expr
        destructuring_stmt_ref, match_dotted_name_const_ref = disable_inside(base_destructuring_stmt, must_be_dotted_name + ~lparen)

        # (a case written as a match expression's, as in 'case <pattern> = <value>', in a match statement, whose value isn't used)
        match_stmt_equals_case = attach(equals + nocolon_suite, match_stmt_equals_case_handle, ignore_arguments=True)
        # both syntaxes here must be kept the same except for the keywords
        case_match_co_syntax = Group(
            (keyword("match") | keyword("case")).suppress()
            + stores_loc_item
            + case_pattern
            + Optional(keyword("if").suppress() + namedexpr_test)
            - (full_suite | match_stmt_equals_case)
        )
        # (match_case_tokens gives the code for each case its line number)
        cases_stmt_co_syntax = (
            (keyword("cases") | keyword("case")) + testlist_star_namedexpr + colon.suppress() + newline.suppress()
            + indent.suppress() + alternatives(Group(OneOrMore(case_match_co_syntax)))
            + dedent.suppress() + Optional(keyword("else").suppress() + suite)
        )
        case_match_py_syntax = Group(
            keyword("case").suppress()
            + stores_loc_item
            + case_pattern
            + Optional(keyword("if").suppress() + namedexpr_test)
            - (full_suite | match_stmt_equals_case)
        )
        cases_stmt_py_syntax = (
            keyword("match") + testlist_star_namedexpr + colon.suppress() + newline.suppress()
            + indent.suppress() + alternatives(Group(OneOrMore(case_match_py_syntax)))
            + dedent.suppress() + Optional(keyword("else").suppress() - suite)
        )
        cases_stmt = Forward()
        cases_stmt_ref = cases_stmt_co_syntax | cases_stmt_py_syntax

        # simple comparisons get better error messages, but only if re-evaluating
        #  the operands to show their values can't have any side effects
        assert_literal_operand = (
            const_atom
            | string_atom
            | condense(neg_minus + num_atom)
        )
        assert_ref_operand = condense(
            refname
            + ZeroOrMore(
                condense(dot + unsafe_name)
                | condense(lbrack + (assert_literal_operand | refname) + rbrack)
            )
        )
        assert_simple_operand = Group(
            # literal must come first to properly parse string prefixes
            assert_literal_operand("literal")
            | assert_ref_operand("ref")
        )
        simple_assert_stmt = Forward()
        simple_assert_stmt_ref = (
            keyword("assert").suppress()
            + (
                assert_simple_operand + comp_op + assert_simple_operand
                # (as the formatter writes long asserts)
                | lparen.suppress() + assert_simple_operand + comp_op + assert_simple_operand + rparen.suppress()
            )
            + end_simple_stmt_item
        )
        # (a condition and an optional message, or, as per PEP 679, a condition and a message in parentheses, with an
        #  optional trailing comma)
        assert_stmt = (
            simple_assert_stmt
            | addspace(
                keyword("assert")
                - (
                    lparen.suppress()
                    + attach(test + comma + test + Optional(comma.suppress()), add_list_spacing)
                    + rparen.suppress()
                    + end_simple_stmt_item
                    | attach(test + Optional(comma + test), add_list_spacing)
                )
            )
        )
        if_stmt = condense(
            addspace(keyword("if") + condense(namedexpr_test + suite))
            - ZeroOrMore(addspace(keyword("elif") - condense(namedexpr_test - suite)))
            - Optional(else_stmt)
        )
        # (the parts of a loop that run on every iteration, which rebind whatever names they bind in the loop's scope; see
        #  Compiler.loop_manage)
        while_loop_cond = Forward()
        while_loop_body = Forward()
        for_loop_target = Forward()
        for_loop_match_target = Forward()
        for_loop_body = Forward()

        while_stmt = Forward()
        while_stmt_ref = keyword("while") - while_loop_cond - condense((colon + while_loop_body) - Optional(else_stmt))

        for_stmt = Forward()
        for_stmt_ref = keyword("for") + for_loop_target + keyword("in") - new_testlist_star_expr - condense((colon + for_loop_body) - Optional(else_stmt))

        suite_with_else_tokens = colon.suppress() + condense(for_loop_body + Optional(else_stmt))

        base_match_for_stmt = Forward()
        base_match_for_stmt_ref = (
            keyword("for").suppress()
            + for_loop_match_target
            + keyword("in").suppress()
            - new_testlist_star_expr
            - suite_with_else_tokens
        )
        match_for_stmt = Optional(keyword("match").suppress()) + base_match_for_stmt
        any_for_stmt = (
            # match must come after
            for_stmt
            | match_for_stmt
        )

        except_types = Forward()
        except_types_ref = testlist_has_comma("list") | test("test")
        except_item = except_types + Optional(
            keyword("as").suppress() - setname
        )
        # (the guard is compiled to a comprehension or lambda with the exception as its variable, so the whole header is
        #  parsed as one, except that the exception's types are evaluated outside of it, and its name is also bound outside)
        except_guard_types = Forward()
        except_guard_types_ref = except_types
        except_guard_setname = Forward()
        except_guard_setname_ref = setname
        except_guard_header = Forward()
        except_guard_header_ref = (
            except_guard_types
            + Optional(keyword("as").suppress() + except_guard_setname, default="")
            + keyword("if").suppress()
            + namedexpr_test
        )
        except_clause = (
            attach(keyword("except") + except_item + ~keyword("if"), except_handle) - suite
        )
        except_guard_clause = Forward()
        except_guard_clause_ref = keyword("except").suppress() + except_guard_header + ~keyword("as") - (colon.suppress() + nocolon_suite)
        any_except_clause = (
            except_clause
            | except_guard_clause
            | invalid_syntax(
                keyword("except") + keyword("if") + namedexpr_test + FollowedBy(colon),
                "an 'except' clause with a guard needs the type of exception to catch before the guard, as in 'except Exception as e if <guard>:'",
            )
            | invalid_syntax(
                keyword("except") + except_types + keyword("if") + namedexpr_test + keyword("as"),
                "the name of the exception goes before the guard in an 'except' clause, as in 'except Exception as e if <guard>:'",
            )
        )
        except_star_clause = Forward()
        except_star_clause_ref = (
            except_star_kwd.suppress()
            + except_types
            + Optional(keyword("as").suppress() - setname, default="")
            - (colon.suppress() + nocolon_suite)
        )
        except_star_guard_clause = invalid_syntax(
            except_star_kwd + except_item + keyword("if"),
            "'except*' clauses can't have guards, since they handle groups of exceptions (put the check inside of the clause instead)",
        )
        except_star_clauses = Forward()
        except_star_clauses_ref = OneOrMore(except_star_guard_clause | except_star_clause)
        finally_clause = Forward()
        finally_clause_ref = keyword("finally") - suite
        try_stmt = condense(
            keyword("try") - suite + (
                finally_clause
                | (
                    OneOrMore(any_except_clause) - Optional(keyword("except") - suite)
                    | keyword("except") - suite
                    | except_star_clauses
                ) - Optional(else_stmt) - Optional(finally_clause)
            )
        )

        # (a pattern only gets used if it isn't a valid assignment target, unless there's a match before the with)
        with_pattern = Group(stores_loc_item + whole_pattern(match) + stores_loc_item)
        with_item = Group(stores_loc_item + test + Optional(
            keyword("as").suppress() + (
                base_assign_item + FollowedBy(regex_item(r"[,)]|:(?!:)"))
                | with_pattern
            )
        ))
        with_stmt_tokens = keyword("with").suppress() + make_with_item_list(with_item, lparen, comma, rparen, colon) + suite
        match_with_stmt_tokens = (
            keyword("with").suppress()
            + make_with_item_list(Group(stores_loc_item + test + Optional(keyword("as").suppress() + with_pattern)), lparen, comma, rparen, colon)
            + suite
        )
        with_stmt_ref = with_stmt_tokens | keyword("match").suppress() + match_with_stmt_tokens
        with_stmt = Forward()
        # handles async with, async match with, and match async with
        async_with_stmt = Forward()
        async_with_stmt_ref = (
            keyword("async").suppress() + (with_stmt_tokens | keyword("match").suppress() + match_with_stmt_tokens)
            | keyword("match").suppress() + keyword("async").suppress() + match_with_stmt_tokens
        )

        funcname_typeparams = Forward()
        funcname_typeparams_tokens = dotted_outer_setname + Optional(type_params)
        # 'def (<op>)(a, b):' defines the function of the custom operator <op> like any other function, with the
        #  operator function for its name (and any type parameters after that, as in 'def (<op>)[T](a: T, b: T):')
        op_funcname_typeparams = Forward()
        op_funcname_typeparams_tokens = (
            lparen.suppress()
            + FollowedBy(custom_op_name + rparen)
            + outer_setname
            + rparen.suppress()
            + Optional(type_params)
        )
        any_funcname_typeparams = funcname_typeparams | op_funcname_typeparams
        name_funcdef = condense(any_funcname_typeparams + parameters)
        op_tfpdef = unsafe_typedef_default | condense(setname + Optional(param_default))
        # (with an optional trailing comma, as for any other parameters)
        op_funcdef_arg = setname | condense(lparen.suppress() + op_tfpdef + Optional(comma.suppress()) + rparen.suppress())
        op_funcdef_name = unsafe_backtick.suppress() + funcname_typeparams + unsafe_backtick.suppress()
        op_funcdef_name_tokens = unsafe_backtick.suppress() + funcname_typeparams_tokens + unsafe_backtick.suppress()
        op_funcdef = attach(
            Group(Optional(op_funcdef_arg))
            + op_funcdef_name
            + Group(Optional(op_funcdef_arg)),
            op_funcdef_handle,
        )

        # 'def a + b:' in a class body defines the magic method for a Python operator (__add__)
        python_op_funcdef_op = (
            fixto(plus, "+")
            | fixto(mul_star, "*")
            | fixto(div_slash, "/")
            | fixto(unsafe_bar, "|")
            | fixto(amp, "&")
            | fixto(lshift, "<<")
            | fixto(rshift, ">>")
            | fixto(lt, "<")
            | fixto(gt, ">")
            | fixto(eq, "==")
            | fixto(le, "<=")
            | fixto(ge, ">=")
            | fixto(ne, "!=")
            | fixto(matrix_at, "@")
            | fixto(div_dubslash, "//")
            | fixto(caret, "^")
            | fixto(percent, "%")
            | fixto(exp_dubstar, "**")
            | fixto(tilde, "~")
            | fixto(neg_minus, "-")
        )
        python_op_funcdef = Forward()
        python_op_funcdef_ref = Group(Optional(op_funcdef_arg)) + python_op_funcdef_op + Group(Optional(op_funcdef_arg))
        # 'def (+)(a, b):' is 'def a + b:' with a normal parameter list
        paren_python_op = lparen.suppress() + python_op_funcdef_op + rparen.suppress()
        python_op_name_funcdef = Forward()
        python_op_name_funcdef_ref = paren_python_op + Group(Optional(type_params)) + parameters
        # (nothing else in the place of the operator function is something that a def can define: neither another
        #  operator function, nor an operator or a name that hasn't been declared as a custom operator)
        undeclared_op = regex_item(
            r"[^\s\w\\" + "".join(re.escape(sym) for sym in reserved_compiler_symbols + reserved_command_symbols if len(sym) == 1 and sym != ":") + r"]+",
        )
        undefinable_op = (
            labeled_group(base_op_item + rparen.suppress(), "operator function")
            | labeled_group(undeclared_op + rparen.suppress(), "undeclared operator")
            | labeled_group(~custom_op_name + base_name + rparen.suppress(), "name")
        )
        undefinable_op_funcdef = Forward()
        undefinable_op_funcdef_ref = (
            lparen.suppress()
            + ~(python_op_funcdef_op + rparen)
            + undefinable_op
            + (lparen | lbrack).suppress()
        )
        # (and a case def can't define a Python operator either, since which one it is depends on how many
        #  parameters there are)
        undefinable_op_case_funcdef = Forward()
        undefinable_op_case_funcdef_ref = (
            lparen.suppress()
            + (labeled_group(python_op_funcdef_op + rparen.suppress(), "Python operator") | undefinable_op)
            + (colon | lbrack).suppress()
        )

        return_typedef = Forward()
        return_typedef_ref = arrow.suppress() + typedef_test
        end_func_colon = return_typedef + colon.suppress() | colon
        base_funcdef = name_funcdef | op_funcdef | python_op_funcdef | python_op_name_funcdef | undefinable_op_funcdef
        funcdef = addspace(keyword("def") + condense(base_funcdef + end_func_colon + nocolon_suite))

        name_match_funcdef = Forward()
        op_match_funcdef = Forward()
        op_match_funcdef_arg = Group(Optional(
            Group(
                (
                    lparen.suppress()
                    + match
                    + Optional(equals.suppress() + match_arg_default)
                    + Optional(comma.suppress())
                    + rparen.suppress()
                ) | interior_name_match
            )
        ))
        name_match_funcdef_ref = keyword("def").suppress() + any_funcname_typeparams + lparen.suppress() + match_args_list + match_guard + rparen.suppress()
        op_match_funcdef_ref = keyword("def").suppress() + op_match_funcdef_arg + op_funcdef_name + op_match_funcdef_arg + match_guard
        python_op_match_funcdef = Forward()
        python_op_match_funcdef_ref = keyword("def").suppress() + op_match_funcdef_arg + python_op_funcdef_op + op_match_funcdef_arg + match_guard
        python_op_name_match_funcdef = Forward()
        python_op_name_match_funcdef_ref = (
            keyword("def").suppress()
            + paren_python_op
            + Group(Optional(type_params))
            + lparen.suppress()
            + match_args_list
            + match_guard
            + rparen.suppress()
        )
        base_match_funcdef = (
            name_match_funcdef
            | op_match_funcdef
            | python_op_match_funcdef
            | python_op_name_match_funcdef
            | keyword("def").suppress() + undefinable_op_funcdef
        )
        func_suite = (
            (
                newline.suppress()
                - indent.suppress()
                - Optional(docstring)
                # (a function with only a docstring just matches its arguments)
                - (attach(condense(block_stmts), make_suite_handle) | fixto(FollowedBy(dedent), "\n" + openindent + "pass\n" + closeindent))
                - dedent.suppress()
            )
            | attach(simple_stmt, make_suite_handle)
        )
        def_match_funcdef = Forward()
        def_match_funcdef_ref = (
            base_match_funcdef
            + end_func_colon
            - func_suite
        )
        match_def_modifiers = any_len_perm(
            keyword("match").suppress(),
            # addpattern is detected later
            keyword("addpattern"),
        )
        match_funcdef = addspace(match_def_modifiers + def_match_funcdef)

        where_suite = keyword("where").suppress() - full_suite

        # (the items of where statements are handled as soon as they're parsed, so they have to make sure that their
        #  where comes next: any statement that can't be parsed as anything else is tried as a where statement, so the
        #  start of a line with a syntax error in it, such as the 'a.b' of an 'a.b(...)', would otherwise be handled as
        #  the item of one, as if it were all of the statement, with the errors and warnings that it would get as such;
        #  see unparsed_stmt_start for the errors that the start of such a line does get)
        where_stmt = Forward()
        where_item = Forward()
        where_item_ref = unsafe_simple_stmt_item + FollowedBy(keyword("where"))
        where_stmt_ref = where_item + where_suite

        # <lhs> = where:
        #     <stmts>
        #     <result expr>
        block_where_item = Forward()
        block_where_item_ref = Group(assignlist) + FollowedBy(equals + keyword("where") + colon)
        block_where_result = condense(new_testlist_star_expr + newline)
        block_where_stmts = Forward()
        block_where_stmts_ref = ZeroOrMore(~(stmt + dedent) + stmt)
        block_where_stmt = Forward()
        # (where_stmt_handle gives the main statement its line number)
        block_where_stmt_ref = (
            block_where_item
            + equals.suppress()
            + keyword("where").suppress()
            + colon.suppress()
            - newline.suppress()
            - indent.suppress()
            - Group(block_where_stmts)
            - (
                block_where_result
                | invalid_syntax(stmt, "block where expected expression as last statement")
            )
            - dedent.suppress()
        )

        # match <value>:
        #     case <pattern> [if <cond>] = <result expr>
        #     case <pattern> [if <cond>] =
        #         <stmts>
        #         <result expr>
        #     case <pattern> [if <cond>] = <result expr> where:
        #         <stmts>
        # [where:
        #     <stmts>]
        # (only allowed as <lhs>[: <type>] = match ..., return match ..., def f(...) = match ..., the end of the block of
        #  def f(...) = <block>, or the result of a case of another match expression or the end of that case's block)
        # (the result's newline is kept separate, since it can contain comments that need to
        #  go after any type: ignore comment added to the result by the exhaustiveness check)
        # (the deprecated 'case <pattern> [if <cond>]: <result>' and 'else: <result>', with either
        #  kind of body, still work, and store where their ':' and 'else' are for the warnings about them)
        match_expr_result = testlist_star_expr + newline
        # (this has the location of the result, whose code goes after that of the where block)
        match_expr_result_where = Forward()
        match_expr_result_where_ref = where_suite
        match_expr_where_result = labeled_group(stores_loc_item + testlist_star_expr + match_expr_result_where, "where")
        match_expr_tokens = Forward()
        # (the location is that of what comes after the 'match')
        nested_match_expr = labeled_group(stores_loc_item + match_expr_tokens, "match")

        # the shape of a match expression that ends an indented block, by which alone it's recognized (a 'match' header
        #  followed by an indented block that is the last thing in the block, other than a 'where:' for it), since a match
        #  expression can't be backtracked out of once it's been started on, and a match statement anywhere else in the
        #  block has to stay a match statement
        # (but not 'match def f(...):' and the like, whose blocks are normal blocks)
        final_match_expr_shape = (
            keyword("match")
            + ~regex_item(r"(?:def|addpattern|yield|copyclosure|recursive|data|class|async)\b")
            + LastIndentedBlock(last_clause_regex=r"\s*(?:#[^\n]*\n\s*)*where[ \t]*:")
        )
        # (match_case_tokens gives the code for each case its line number)
        # (match expressions must come first, since they'd otherwise be parsed as match statements or as the name match)
        match_expr_block_stmts = Forward()
        match_expr_block_stmts_ref = ZeroOrMore(~final_match_expr_shape + ~(stmt + dedent) + stmt)
        match_expr_body = (
            labeled_group(
                newline.suppress()
                - indent.suppress()
                - Group(match_expr_block_stmts)
                - (
                    FollowedBy(final_match_expr_shape) + nested_match_expr
                    | match_expr_result
                    | match_expr_where_result
                    | attach(stmt, match_expr_stmt_handle, ignore_arguments=True)
                )
                - dedent.suppress(),
                "block",
            )
            | labeled_group(nested_match_expr, "expr")
            | labeled_group(match_expr_result, "expr")
            | labeled_group(match_expr_where_result, "expr")
            | attach(simple_stmt, match_expr_stmt_handle, ignore_arguments=True)
        )
        match_expr_case = Group(
            keyword("case").suppress()
            + stores_loc_item
            + case_pattern
            + match_guard
            - (
                labeled_group(stores_loc_item + equals.suppress() - match_expr_body, "equals")
                | labeled_group(stores_loc_item + colon.suppress() - match_expr_body, "colon")
            )
        )
        # (only on a line of its own, since 'where: x = 1' is Python for an annotated assignment)
        match_expr_where = Forward()
        match_expr_where_ref = (
            keyword("where").suppress()
            + colon.suppress()
            + newline.suppress()
            + indent.suppress()
            - block_stmts
            - dedent.suppress()
        )
        match_expr_tokens <<= (
            keyword("match").suppress()
            + testlist_star_namedexpr
            + colon.suppress()
            + newline.suppress()
            + indent.suppress()
            - alternatives(Group(OneOrMore(match_expr_case)))
            - Optional(labeled_group(stores_loc_item + keyword("else").suppress() - colon.suppress() - match_expr_body, "else"))
            - dedent.suppress()
            + Optional(labeled_group(match_expr_where, "where"))
        )
        assign_match_expr_stmt = Forward()
        assign_match_expr_stmt_ref = Group(assignlist) + equals.suppress() + match_expr_tokens
        typed_assign_match_expr_stmt = Forward()
        typed_assign_match_expr_stmt_ref = typed_assign_target + colon.suppress() + typedef_test + equals.suppress() + match_expr_tokens
        return_match_expr = Forward()
        return_match_expr_ref = match_expr_tokens
        return_match_expr_stmt = keyword("return").suppress() + return_match_expr

        implicit_return = (
            invalid_syntax(
                return_stmt,
                assign_def_return_message,
                # (fixed by leaving off the 'return')
                suggestion=("return ", ""),
            )
            | attach(new_testlist_star_expr, implicit_return_handle)
        )
        implicit_return_where = Forward()
        implicit_return_where_item = Forward()
        implicit_return_where_item_ref = implicit_return + FollowedBy(keyword("where"))
        implicit_return_where_ref = implicit_return_where_item + where_suite
        # (see unparsed_stmt_start)
        unparsed_implicit_return_start = Forward()
        unparsed_implicit_return_start_ref = implicit_return
        parsed_implicit_return_stmt = (
            condense(implicit_return + newline)
            | implicit_return_where
        )
        implicit_return_stmt = parsed_implicit_return_stmt | unparsed_implicit_return_start + ~always_match
        # the body of def f(...) = <body> when it starts on the same line
        #  (match expressions must come first, since where statements would greedily parse match as a name)
        implicit_return_suite = attach(return_match_expr | implicit_return_stmt, make_suite_handle)

        # what could be the last statement in its block, if it's on one line or has a where, going only by where its first line ends
        possible_last_line = regex_item(r"[^\n]*(?:\bwhere\b|\n(?:[^\S\n]*(?:#[^\n]*)?\n)*[^\S\n]*" + closeindent + r")")
        # the indented body of def f(...) = <body>, which ends with what it returns: an expression, or a match expression
        math_funcdef_stmts = Forward()
        math_funcdef_stmts_ref = ZeroOrMore((~possible_last_line | ReusableNotAny(parsed_implicit_return_stmt + dedent)) + ~final_match_expr_shape + stmt)
        math_funcdef_body = condense(
            math_funcdef_stmts
            - (FollowedBy(final_match_expr_shape) + return_match_expr | implicit_return_stmt)
        )
        math_funcdef_suite = (
            condense(newline - indent - math_funcdef_body - dedent)
            | implicit_return_suite
        )
        end_func_equals = return_typedef + equals.suppress() | fixto(equals, ":")
        math_funcdef = attach(
            condense(addspace(keyword("def") + base_funcdef) + end_func_equals) - math_funcdef_suite,
            math_funcdef_handle,
        )
        equals_match_funcdef = Forward()
        equals_match_funcdef_ref = (
            base_match_funcdef
            + end_func_equals
            - (
                (
                    newline.suppress()
                    - indent.suppress()
                    # (a string that's all there is is what gets returned)
                    - Optional(docstring + ~dedent)
                    - attach(math_funcdef_body, make_suite_handle)
                    - dedent.suppress()
                )
                | implicit_return_suite
            )
        )
        math_match_funcdef = addspace(match_def_modifiers + equals_match_funcdef)

        base_case_funcdef = Forward()
        # (base_case_funcdef_handle gives the code for each case, and the code around them, their line numbers)
        case_funcdef_case = Forward()
        case_funcdef_case_ref = (
            keyword("case").suppress()
            + stores_loc_item
            + lparen.suppress()
            + match_args_list
            + match_guard
            + rparen.suppress()
            + (
                colon.suppress()
                + (
                    newline.suppress()
                    + indent.suppress()
                    + attach(condense(block_stmts), make_suite_handle)
                    + dedent.suppress()
                    | attach(simple_stmt, make_suite_handle)
                )
                | equals.suppress()
                + (
                    (
                        newline.suppress()
                        + indent.suppress()
                        + attach(math_funcdef_body, make_suite_handle)
                        + dedent.suppress()
                    )
                    | implicit_return_suite
                )
            )
        )
        case_funcdef_type = Forward()
        case_funcdef_type_ref = (
            keyword("type").suppress()
            + parameters
            + return_typedef
            + newline.suppress()
        )
        base_case_funcdef_ref = (
            keyword("def").suppress()
            + Group(
                funcname_typeparams_tokens
                | op_funcdef_name_tokens
                | op_funcname_typeparams_tokens
                | undefinable_op_case_funcdef
            )
            + colon.suppress()
            - newline.suppress()
            - indent.suppress()
            - Optional(docstring_like)
            - Group(OneOrMore(
                labeled_group(
                    case_funcdef_case,
                    "match",
                )
                | labeled_group(
                    case_funcdef_type,
                    "type",
                )
            ))
            - dedent.suppress()
        )
        case_funcdef = keyword("case").suppress() + base_case_funcdef

        keyword_normal_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
            )
        ) + (funcdef | math_funcdef)
        keyword_match_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
                keyword("match").suppress(),
                # addpattern is detected later
                keyword("addpattern"),
            )
        ) + (def_match_funcdef | math_match_funcdef)
        keyword_case_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
                required=(keyword("case").suppress(),),
            )
        ) + base_case_funcdef
        keyword_funcdef = Forward()
        keyword_funcdef_ref = (
            keyword_normal_funcdef
            | keyword_match_funcdef
            | keyword_case_funcdef
        )

        normal_funcdef_stmt = (
            # match funcdefs must come after normal
            funcdef
            | math_funcdef
            | match_funcdef
            | math_match_funcdef
            | case_funcdef
            | keyword_funcdef
        )

        async_funcdef = keyword("async").suppress() + (funcdef | math_funcdef)
        async_match_funcdef = addspace(
            any_len_perm(
                keyword("match").suppress(),
                # addpattern is detected later
                keyword("addpattern"),
                required=(keyword("async").suppress(),),
            ) + (def_match_funcdef | math_match_funcdef)
        )
        async_case_funcdef = addspace(
            any_len_perm(
                required=(
                    keyword("case").suppress(),
                    keyword("async").suppress(),
                ),
            ) + base_case_funcdef
        )

        async_keyword_normal_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
                required=(keyword("async").suppress(),),
            )
        ) + (funcdef | math_funcdef)
        async_keyword_match_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
                keyword("match").suppress(),
                # addpattern is detected later
                keyword("addpattern"),
                required=(keyword("async").suppress(),),
            )
        ) + (def_match_funcdef | math_match_funcdef)
        async_keyword_case_funcdef = Group(
            any_len_perm_at_least_one(
                keyword("yield"),
                keyword("copyclosure"),
                keyword("recursive"),
                required=(
                    keyword("async").suppress(),
                    keyword("case").suppress(),
                ),
            )
        ) + base_case_funcdef
        async_keyword_funcdef = Forward()
        async_keyword_funcdef_ref = (
            async_keyword_normal_funcdef
            | async_keyword_match_funcdef
            | async_keyword_case_funcdef
        )

        async_funcdef_stmt = (
            # match funcdefs must come after normal
            async_funcdef
            | async_match_funcdef
            | async_case_funcdef
            | async_keyword_funcdef
        )

        async_stmt = Forward()
        async_with_for_stmt = Forward()
        async_with_for_stmt_ref = (
            labeled_group(
                (keyword("async") + keyword("with") + keyword("for")).suppress()
                + for_loop_target + keyword("in").suppress()
                - test
                - suite_with_else_tokens,
                "normal",
            )
            | labeled_group(
                (any_len_perm(
                    keyword("match"),
                    required=(keyword("async"), keyword("with")),
                ) + keyword("for")).suppress()
                + for_loop_match_target + keyword("in").suppress()
                - test
                - suite_with_else_tokens,
                "match",
            )
        )
        async_stmt_ref = addspace(
            async_with_stmt
            | keyword("async") + any_for_stmt  # handles async [match] for
            | keyword("match").suppress() + keyword("async") + base_match_for_stmt  # handles match async for
            | async_with_for_stmt
        )

        datadef = Forward()
        data_args = Group(Optional(
            lparen.suppress() + ZeroOrMore(Group(
                # everything here must end with arg_comma
                (unsafe_name + arg_comma.suppress())("name")
                | (unsafe_name + equals.suppress() + test + arg_comma.suppress())("default")
                | (star.suppress() + unsafe_name + arg_comma.suppress())("star")
                | (star.suppress() + unsafe_name + colon.suppress() + typedef_test + arg_comma.suppress())("type star")
                | (unsafe_name + colon.suppress() + typedef_test + equals.suppress() + test + arg_comma.suppress())("type default")
                | (unsafe_name + colon.suppress() + typedef_test + arg_comma.suppress())("type")
            )) + rparen.suppress()
        ))
        inherit_testlist = Forward()
        unchecked_inherit_testlist = testlist
        inherit_testlist_ref = Forward()
        data_inherit = Optional(keyword("from").suppress() + inherit_testlist)
        # (assemble_data gives the first statement of a complex body its line number)
        data_suite = Group(
            colon.suppress() - (
                (newline.suppress() + indent.suppress() + Optional(docstring) + stores_loc_item + Group(OneOrMore(stmt)) - dedent.suppress())("complex")
                | (newline.suppress() + indent.suppress() + docstring - dedent.suppress() | docstring)("docstring")
                | simple_stmt("simple")
            ) | newline("empty")
        )
        datadef_ref = (
            Optional(decorators, default="")
            + data_keyword
            + classname
            + Optional(type_params, default=())
            + data_args
            + data_inherit
            + data_suite
        )

        match_datadef = Forward()
        match_data_args = lparen.suppress() + Group(
            match_args_list + match_guard
        ) + rparen.suppress()
        # we don't support type_params here since we don't support types
        match_datadef_ref = (
            Optional(decorators, default="")
            + Optional(keyword("match").suppress())
            + data_keyword
            + classname
            + match_data_args
            + data_inherit
            + data_suite
        )

        # case data blocks (the deprecated spelling of unions) define a sum type whose variants are data types inheriting from it
        case_data_variant = Forward()
        case_data_variant_ref = (
            Optional(decorators, default="")
            + keyword("case").suppress()
            + classname
            + data_args
            + data_suite
        )
        case_datadef = Forward()
        case_datadef_ref = (
            Optional(decorators, default="")
            + keyword("case").suppress()
            + keyword("data").suppress()
            + classname
            + Optional(type_params, default=())
            + Optional(keyword("from").suppress() + inherit_testlist, default="")
            + colon.suppress()
            - newline.suppress()
            - indent.suppress()
            - Optional(docstring_like, default="")
            - Group(OneOrMore(
                # variants must come first so that case lines aren't parsed as statements
                # (with locations so that line numbers can be kept accurate after reordering)
                labeled_group(stores_loc_item + case_data_variant, "variant")
                | labeled_group(stores_loc_item + stmt, "stmt")
            ))
            - dedent.suppress()
        )

        # unions define a sum type whose variants are data types, classes, or other unions inheriting from it
        #  (the variants are defined in the scope enclosing the union, and are made in the handler for the
        #  outermost union, which is the only one with a handler of its own)
        union_data_variant = Forward()
        union_data_variant_ref = (
            Optional(decorators, default="")
            + keyword("data").suppress()
            + classname
            + Optional(type_params, default=())
            + data_args
            + Optional(keyword("from").suppress() + inherit_testlist, default="")
            + data_suite
        )
        # (which, as for match_datadef, is only tried after union_data_variant, and only takes
        #  type parameters for the error that union variants can't have them)
        union_match_data_variant = Forward()
        union_match_data_variant_ref = (
            Optional(decorators, default="")
            + Optional(keyword("match").suppress())
            + keyword("data").suppress()
            + classname
            + Optional(type_params, default=())
            + match_data_args
            + Optional(keyword("from").suppress() + inherit_testlist, default="")
            + data_suite
        )
        union_class_variant = Forward()
        union_class_variant_ref = (
            Optional(decorators, default="")
            + keyword("class").suppress()
            + classname
            + Optional(type_params, default=())
            + classlist
            + class_suite
        )
        # (a union in a union is managed like its other variants, rather than handled itself)
        union_stmt = Forward()
        nested_union = Forward()
        union_body = Forward()
        union_ref = (
            Optional(decorators, default="")
            + keyword("union").suppress()
            + classname
            + Optional(type_params, default=())
            + Optional(keyword("from").suppress() + inherit_testlist, default="")
            + colon.suppress()
            - union_body
        )
        # the with: block, which is the body of the union's base class
        union_with_block = keyword("with").suppress() + colon.suppress() - (
            newline.suppress() + indent.suppress() + stores_loc_item + Group(OneOrMore(stmt)) - dedent.suppress()
            | stores_loc_item + Group(simple_stmt)
        )
        union_body <<= (
            newline.suppress()
            - indent.suppress()
            - Optional(docstring_like, default="")
            - Group(ZeroOrMore(
                # (with locations so that line numbers can be kept accurate after reordering)
                labeled_group(stores_loc_item + union_data_variant, "data")
                | labeled_group(stores_loc_item + union_match_data_variant, "match data")
                | labeled_group(stores_loc_item + union_class_variant, "class")
                | labeled_group(stores_loc_item + nested_union, "union")
                | labeled_group(stores_loc_item + union_with_block, "with")
                # (everything else is an error, which the handler explains, including the variants of a case data)
                | labeled_group(stores_loc_item + case_data_variant, "case")
                | labeled_group(stores_loc_item + stmt, "stmt")
            ))
            - dedent.suppress()
        )

        simple_decorator = condense(dotted_refname + Optional(function_call) + newline)("simple")
        complex_decorator = condense(new_namedexpr_test + newline)("complex")
        decorators_ref = OneOrMore(
            at.suppress()
            + Group(
                simple_decorator
                | complex_decorator
            )
        )

        decoratable_normal_funcdef_stmt = Forward()
        decoratable_normal_funcdef_stmt_ref = Optional(decorators) + normal_funcdef_stmt

        decoratable_async_funcdef_stmt = Forward()
        decoratable_async_funcdef_stmt_ref = Optional(decorators) + async_funcdef_stmt

        decoratable_func_stmt = any_of(
            decoratable_normal_funcdef_stmt,
            decoratable_async_funcdef_stmt,
        )
        decoratable_data_stmt = (
            # match must come after
            datadef
            | match_datadef
        )

        passthrough_stmt = condense(passthrough_block - (base_suite | newline))

        # what a compound statement can start with: a decorator, a passthrough, the colon that can come before a keyword,
        #  or one of the keywords that start them, so that, wherever this fails, trying every kind of compound statement
        #  would have failed without getting past where it started (which is checked first since a compound statement
        #  is tried at the start of every statement, and failing to find one takes dozens of parses and enters the
        #  function and class parsing contexts several times)
        compound_stmt_start = regex_item(
            r"[@\\:]|(?:addpattern|async|case|class|copyclosure|data|def|for|if|match|recursive|try|union|while|with|yield)\b",
        )
        compound_stmt = FollowedBy(compound_stmt_start) + any_of(
            # decorators should be integrated into the definitions of any items that need them
            if_stmt,
            decoratable_func_stmt,
            classdef,
            while_stmt,
            try_stmt,
            with_stmt,
            any_for_stmt,
            async_stmt,
            decoratable_data_stmt,
            case_datadef,
            union_stmt,
            full_match,
            passthrough_stmt,
        )

        flow_stmt = any_of(
            return_stmt,
            simple_raise_stmt,
            break_stmt,
            continue_stmt,
            yield_stmt,
            complex_raise_stmt,
        )
        keyword_stmt = any_of(
            flow_stmt,
            import_stmt,
            assert_stmt,
            pass_stmt,
            del_stmt,
            global_stmt,
            nonlocal_stmt,
        )
        special_stmt = any_of(
            keyword_stmt,
            augassign_stmt,
            typed_assign_stmt,
            type_alias_stmt,
        )
        # (what's in the body of a statement lambda would otherwise all be parsed again as a pattern)
        #  (unless it starts with match, after which nothing but a pattern can get anywhere)
        assign_ahead = FollowedBy(keyword("match")) | InStatementAhead("=", only_in_brackets=True)
        unsafe_simple_stmt_item <<= special_stmt | longest(basic_stmt, assign_ahead + destructuring_stmt)
        simple_stmt_item <<= (
            # destructuring stmt must come after basic
            special_stmt
            | basic_stmt + end_simple_stmt_item
            | assign_ahead + destructuring_stmt + end_simple_stmt_item
        )
        endline_semicolon = Forward()
        endline_semicolon_ref = semicolon.suppress() + newline
        simple_stmt <<= condense(
            simple_stmt_item
            + ZeroOrMore(fixto(semicolon, "\n") + simple_stmt_item)
            + (newline | endline_semicolon)
        )

        # when a statement can't be parsed, as much of the start of it as can be parsed gets handled anyway, for the
        #  syntax errors that only the handlers find (such as the '?' with nothing after it in 'y = x ? 1 : 2', which
        #  explain what's wrong better than an error for where parsing stopped would), and then never matches
        #  (unparsed_stmt_start_manage turns off the style checks for it, since what could be parsed isn't necessarily
        #  what the statement is: the 'a.b' of an 'a.b(...)' with a syntax error in the '...' is no expression statement)
        unparsed_stmt_start = Forward()
        unparsed_stmt_start_ref = unsafe_simple_stmt_item

        anything_stmt = Forward()
        # (no statement starts at a dedent or at the end of the file, which are where every block and the file itself
        #  try to parse one more statement, so those are checked first)
        stmt_ref = ~(dedent | end_marker) + (
            compound_stmt
            | simple_stmt  # includes destructuring
            | cases_stmt  # must be after destructuring due to ambiguity
            # match expressions must come before where statements, since
            #  where statements would greedily parse match as a name
            | assign_match_expr_stmt  # lhs = match <value>: <cases with results>
            | typed_assign_match_expr_stmt  # lhs: <type> = match <value>: <cases with results>
            | return_match_expr_stmt  # return match <value>: <cases with results>
            | where_stmt  # slows down parsing when put before simple_stmt
            | block_where_stmt  # lhs = where: <body with last stmt as result>
            # only reached by what can't be parsed as a statement, to find a better syntax error for it
            | unparsed_stmt_start + ~always_match
            # at the very end as a fallback case for the anything parser
            | anything_stmt
        )

        base_suite <<= condense(newline + indent - OneOrMore(stmt) - dedent)
        simple_suite = attach(stmt, make_suite_handle)
        nocolon_suite <<= base_suite | simple_suite
        suite <<= condense(colon + nocolon_suite)

        line = newline | stmt

        file_input = condense(moduledoc_marker - ZeroOrMore(line))
        raw_file_parser = StartOfStrGrammar(file_input - end_marker)
        line_by_line_file_parser = (
            StartOfStrGrammar(moduledoc_marker - stores_loc_item),
            StartOfStrGrammar(line - stores_loc_item),
        )
        file_parser = line_by_line_file_parser if USE_LINE_BY_LINE else raw_file_parser

        single_input = condense(Optional(line) - ZeroOrMore(newline))
        eval_input = condense(testlist - ZeroOrMore(newline))

        single_parser = StartOfStrGrammar(single_input - end_marker)
        eval_parser = StartOfStrGrammar(eval_input - end_marker)
        # (for the expressions in f-strings, which, unlike what can be given to eval, can be tuples with starred items in them)
        star_eval_parser = StartOfStrGrammar(condense(~(star_expr + ZeroOrMore(newline) + end_marker) + testlist_star_expr - ZeroOrMore(newline)) - end_marker)

        parens = nested_brackets("(", ")")
        brackets = nested_brackets("[", "]")
        braces = nested_brackets("{", "}")

        # both of these pass through raw xonsh code, compiling the Coconut code in any @(...)
        unsafe_anything_stmt = Forward()
        # (a line starting with an indentation marker starts or ends a block, which isn't something to pass through;
        #  otherwise, a passed-through line at the end of a block would take the next line's dedent with it)
        unsafe_anything_stmt_ref = originalTextFor(regex_item("[^\n" + openindent + closeindent + "][^\n]*\n+"))
        unsafe_xonsh_command = Forward()
        unsafe_xonsh_command_ref = originalTextFor(
            (Optional(at) + dollar | bang)
            + ~(lparen + rparen | lbrack + rbrack | lbrace + rbrace)
            + any_of(
                parens,
                brackets,
                braces,
                unsafe_name,
            )
        )
        # (xonsh_parser parses interactive commands, xonsh_exec_parser whole .xsh files; based on anki-code's work in #907)
        unsafe_xonsh_parser, unsafe_xonsh_exec_parser, _impl_call_ref = disable_inside(
            (single_input - end_marker, file_input - end_marker),
            unsafe_impl_call_ref,
        )
        impl_call_ref <<= _impl_call_ref
        _xonsh_parser, _xonsh_exec_parser, _anything_stmt, _xonsh_command, _xonsh_type_command = disable_outside(
            (unsafe_xonsh_parser, unsafe_xonsh_exec_parser),
            unsafe_anything_stmt,
            unsafe_xonsh_command,
            FirstOnLine(),
        )
        xonsh_parser = StartOfStrGrammar(_xonsh_parser)
        xonsh_exec_parser = StartOfStrGrammar(_xonsh_exec_parser)
        anything_stmt <<= _anything_stmt
        xonsh_command <<= _xonsh_command
        xonsh_type_command <<= _xonsh_type_command

# end: MAIN GRAMMAR
# -----------------------------------------------------------------------------------------------------------------------
# EXTRA GRAMMAR:
# -----------------------------------------------------------------------------------------------------------------------

        # we don't need to include opens/closes here because those are explicitly disallowed
        existing_operator_regex = lazy_compile_regex(r"([.;\\]|([+-=@%^&|*:,/<>~]|\*\*|//|>>|<<)=?|!=|" + r"|".join(new_operators) + r")$")

        whitespace_regex = lazy_compile_regex(r"\s")
        # (only comments made entirely of --flags are directives, so that e.g. "# coconut: a language" isn't one;
        #  flags must be separated by whitespace, since otherwise a long run of dashes backtracks exponentially)
        file_directive_regex = lazy_compile_regex(r"#\s*coconut:\s*(--[\w-]+(?:\s+--[\w-]+)*)\s*$")

        # a '.' with spaces around it between two names (or a closing bracket and a name), as in 'f . g'
        spaced_dot_regex = lazy_compile_regex(r"((?<![\w.])[^\W\d]\w*|[)\]}])([ \t]+\.[ \t]+)([^\W\d]\w*)", re.U)
        # '++' between two expressions, as in 'xs ++ ys'
        double_plus_regex = lazy_compile_regex(
            r"((?<![\w.])[^\W\d]\w*|(?<![\w.])\d[\w.]*|[)\]}]|" + unwrapper + r")([ \t\f]*\+\+[ \t\f]*)(?=[\w(\[{" + strwrapper + r"])",
            re.U,
        )
        # Haskell's operator sections '(+ 1)' and '(* 2)', which are unary '+' and unpacking into a tuple here (in
        #  parentheses that aren't a call's, and, for '*', only of a number, since '(*xs)' unpacks xs)
        unary_section_regex = lazy_compile_regex(r"(?<![\w)\]}$])\([ \t]*(\+[ \t]*(?:\d[\w.]*|[^\W\d]\w*)|\*[ \t]*\d[\w.]*)[ \t]*\)", re.U)
        # (or as the first argument of a function that takes a function, as in 'map$(+1)' or 'map (* 2) xs')
        unary_section_arg_regex = lazy_compile_regex(
            r"(?<![\w.])(?:map|filter|fmap|starmap|takewhile|dropwhile|thread_map|process_map)[ \t]*\$?[ \t]*\([ \t]*([+*][ \t]*\d[\w.]*)[ \t]*(?=[,)])",
        )
        # '<-' with spaces around it between two names, as in Haskell's '[x * 2 | x <- xs]', or before a list, which can't be negated
        left_arrow_regex = lazy_compile_regex(r"((?<![\w.])[^\W\d]\w*)([ \t\f]+<-[ \t\f]+)([^\W\d]\w*|(?=\[))", re.U)
        # (or after the name that a statement starts with, as in 'x <- 5')
        left_arrow_assign_regex = lazy_compile_regex(r"(?:^|(?<=[;" + openindent + closeindent + r"]))[ \t]*([^\W\d]\w*)([ \t]+<-[ \t]+)(?=\S)", re.U | re.M)
        # a one-line function that starts with an assignment to a type with arguments, as in 'def f(x: T): list[T] = [x]' (these can't
        #  be what's really being assigned to, since classes don't support item assignment)
        def_with_colon_generic_regex = lazy_compile_regex(
            r"(?<![\w.])def[ \t]+([^\W\d][\w.]*)[ \t]*(?:\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\][ \t]*)?\((?:[^()\n]|\([^()\n]*\))*\)[ \t]*:[ \t]*"
            + r"((?:list|dict|set|frozenset|tuple|type)[ \t]*\[(?:[^\[\]\n]|\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\])*\])[ \t]*=(?!=)",
            re.U,
        )
        # '$' with spaces around it before something other than a call's '(' or an index's '[', as in Haskell's 'f $ x'
        spaced_partial_regex = lazy_compile_regex(r"((?<![\w.])[^\W\d][\w.]*|\.[^\W\d]\w*|[)\]}])([ \t]+\$[ \t]+)([^\W\d]\w*|(?=\d))", re.U)
        # a condition that's just a lambda, as in 'if x => 2:' with the '>=' written backwards
        lambda_condition_regex = lazy_compile_regex(
            r"(?<![\w.])(?:if|elif|while|assert)[ \t]+([^\W\d][\w.]*)([ \t]*=>[ \t]*)(-?\w[\w.]*)[ \t]*(?=[:,)\]}\n]|(?:then|else|and|or)\b|\Z)",
            re.U,
        )

        def_regex = lazy_compile_regex(r"((async|addpattern|copyclosure|recursive)\s+)*def\b")
        # (a pattern-matching function's signature, the functions for its defaults, and a pattern-matching method's names for
        #  its first argument come right before its def; see Compiler.name_match_funcdef_handle)
        addpattern_def_regex = lazy_compile_regex(r"(?:(?:copyclosure|recursive)\s+)*addpattern\s+(?:(?:copyclosure|recursive)\s+)*(?:(?:matchsig|matchdefaults|matchself)\s+\d+" + unwrapper + r")*def\s+([\w.]+)")
        match_defaults_regex = lazy_compile_regex(r"\bmatchdefaults (\d+)" + unwrapper)

        yield_regex = lazy_compile_regex(r"\byield(?!\s+_coconut\.asyncio_From)\b")
        async_generator_yield_from_regex = lazy_compile_regex(r"\b_coconut\.async_generator\.yield_from_\(")
        stmt_lambdef_async_regex = lazy_compile_regex(r"\s*(?:(?:match|copyclosure)\s+)*async\b")

        # (compiled code that defines a type alias, whose type is only evaluated later, for a type expression or type statement)
        deferred_type_regex = lazy_compile_regex(
            r"(?:type\s+)?(?P<type_expr>_*coconut_type_expr_\d+)\s*(?:=|\[)"
            + r"|type\s+[^\W\d]\w*\s*(?:=|\[)"
            + r"|[^\W\d]\w*\s*=\s*_coconut_type_alias\(",
        )
        tco_disable_regex = lazy_compile_regex(r"\b(try\b|(async\s+)?(with\b|for\b)|while\b)")
        return_regex = lazy_compile_regex(r"\breturn\b")

        noqa_regex = lazy_compile_regex(r"\b[Nn][Oo][Qq][Aa]\b")
        # (statements that end the block they're in, so that anything after them in that block never runs)
        terminal_stmt_regex = lazy_compile_regex(r"(?:return|raise|break|continue)\b")
        # a bare yield after a return is the standard way to make a function a generator
        # (what's yielded can be an empty value of the type that the generator is supposed to yield)
        generator_idiom_regex = lazy_compile_regex(
            r"""\s*yield(?:\s+(?:None|0|\.\.\.)|\s*(?:\(\s*\)|\[\s*\]|\{\s*\}|[bBuUrR]*(?:''|"")(?!['"])))?\s*(?:#|$)"""
        )

        # the 'where:' for a match expression, on a line of its own after its block (as in 'return match <value>:', then its cases,
        #  then this)
        match_expr_where_regex = lazy_compile_regex(r"where\s*:\s*(?:#|$)")
        type_ignore_regex = lazy_compile_regex(r"\btype:\s*ignore\b")
        word_regex = lazy_compile_regex(r"\w+")
        # (temporary variables can have dunder names; see renumber_temp_vars_proc)
        temp_var_num_regex = lazy_compile_regex(r"\b(_?" + reserved_prefix + r"_\w*?)_\d+(?:__)?\b")
        method_kind_decorator_regex = lazy_compile_regex(r"^@\s*(staticmethod|classmethod)\b(?![.(])", options=re.M)
        # (in the source of a function definition's decorators, where the decorators after the first are indented)
        classmethod_decorator_regex = lazy_compile_regex(r"^[^\S\n]*@[^\S\n]*classmethod\b(?![.(])", options=re.M)
        func_ref_regex = lazy_compile_regex(re.escape(funcwrapper) + r"([0-9]+)")
        leading_comma_regex = lazy_compile_regex(r"[^\S\n]*,")
        # a function definition's first line up to its name (or the first name in a dotted name)
        def_name_regex = lazy_compile_regex(r"[^\S\n]*(?:async[^\S\n]+)?def[^\S\n]+(\w+)")
        # a function definition's first line up to the name of its first parameter, if that comes on the same line,
        #  after any type parameters (see Compiler.annotate_union_self)
        first_param_regex = lazy_compile_regex(def_name_regex.pattern + r"[^\S\n]*(?:\[[^\n]*?\][^\S\n]*)?\([^\S\n]*(\w+)")
        # (if that parameter is just a name, without an annotation or a default)
        plain_first_param_regex = lazy_compile_regex(first_param_regex.pattern + r"(?=[^\S\n]*[,)])")
        annotation_colon_regex = lazy_compile_regex(r"[^\S\n]*:[^\S\n]*")
        # a name with the spaces that add_code_before markers have around them (see Compiler.add_code_before_marker_with_replacement),
        #  after a comma if there is one
        comma_then_marker_regex = lazy_compile_regex(r"([^\S\n]*,)?[ ]*(\w+)[ ]*")
        # the global statements that tail-recursive methods' store of themselves is declared with (see Compiler.proc_funcdef)
        method_tre_store_regex = lazy_compile_regex(r"\n[ \t]*global[ \t]+(" + reserved_prefix + r"_recursive_func_[0-9]+)\b")
        # the keywords before a typed case def's function definition (see Compiler.base_case_funcdef_handle), with the
        #  reference to its type signatures and exhaustiveness checks
        case_def_prefix_regex = lazy_compile_regex(r"((?:(?:copyclosure|recursive)[ ])*)case[ ]([0-9]+)" + re.escape(unwrapper))
        assert_never_call_regex = lazy_compile_regex(r"^(?:[\w.]+\.)?assert_never\(.*\)$")
        ln_marker_regex = lazy_compile_regex(ln_marker_pattern)
        ln_number_regex = ln_number_regex

        # --pure mode checks
        # (matched at the start of a function definition, so that statement lambdas get no name)
        # the decorators of a function definition (and any blank or comment lines between them)
        funcdef_decorators_regex = lazy_compile_regex(r"(?:[^\S\n]*(?:[@#][^\n]*)?\n)*[^\S\n]*")
        funcdef_start_regex = lazy_compile_regex(
            funcdef_decorators_regex.pattern
            + r"(?:(?:match|async|copyclosure|recursive|addpattern|yield|case)[^\S\n]+)*"
            + r"def\b",
        )
        funcdef_name_regex = lazy_compile_regex(
            funcdef_start_regex.pattern
            + r"(?:[^\S\n]+([^\W\d]\w*(?:\.[^\W\d]\w*)*)"
            # (or, as in 'def (<op>)(a, b):' and 'case def (<op>):', the function of a custom operator, which is a name
            #  in the processed code)
            + r"|[^\S\n]*\([^\S\n]*(" + custom_op_var + r"(?:_U[0-9a-f]+)+)[^\S\n]*\)[^\S\n]*[(\[:])",
        )
        mutable_default_regex = lazy_compile_regex(
            r"=\s*(?:\[.*\]|\{.*\}|(?:_coconut\.)?(?:collections\.)?(?:list|dict|set|bytearray|deque|defaultdict|OrderedDict|Counter)\(.*\))\s*$",
        )
        # (the name of a parameter of a function definition, from just after the '(' or ',' before it)
        param_name_regex = lazy_compile_regex(r"\s*([^\W\d]\w*)")
        mutating_method_call_regex = lazy_compile_regex(
            r"^\(?[\w.\[\]'\"]+\.(?P<method>"
            + "|".join(pure_mutating_methods)
            + r")\)?\(.*\)\s*$",
        )

        just_non_none_atom = StartOfStrGrammar(~keyword("None") + known_atom + end_marker)

        # None-aware operator compilation
        trailing_attr_regex = lazy_compile_regex(r"^(.+)\.\s*([^\W\d]\w*)$", options=re.S)
        simple_index_regex = lazy_compile_regex(r"^-?(?:\d[\w.]*|" + re.escape(strwrapper) + r"\d+" + re.escape(unwrapper) + r")$")
        await_yield_regex = lazy_compile_regex(r"(?<![\w.])(?:await|yield)\b")
        # (a call, other than those that dicts, slices, and '|' between types compile to, comprehension, await, yield, assignment expression, or unpacking)
        runs_code_regex = lazy_compile_regex(
            r"(?<!\w)(?!(?:and|or|not|in|is|if|else)\b|_coconut_(?:mk_dict|unionable)\()(?:(?<!_coconut\.)|(?!slice\())[^\W\d]\w*\s*\(|[)\]}]\s*\(|(?<![\w.])(?:for|await|yield)\b|:=|^\s*\*",
        )

        original_function_call_tokens = (
            lparen.suppress() + rparen.suppress()
            # we need to keep the parens here, since f(x for x in y) is fine but the tuple of the arguments that tail recursion
            #  elimination can assign to the parameters, (x for x in y,), is not
            #  (that's just whether there's a for in them that isn't in any other brackets, since parsing the comprehension, which
            #  is compiled code, wouldn't work if it has any strings in it)
            | attach(FollowedBy(lparen + for_in_line + CompAhead()) + parens, strip_in_parens_handle)
            | attach(parens, strip_parens_handle)
        )

        tre_func_name = Forward()
        tre_return_base = (
            keyword("return").suppress()
            + maybeparens(
                lparen,
                tre_func_name + original_function_call_tokens,
                rparen,
            ) + end_marker
        )

        # (lambdas, like the ones that x ?? y compiles to on some targets, and the methods of string literals, like the
        #  format that f-strings compile to on some targets, can't return tail calls either)
        tco_unneeded_expr = (
            FollowedBy(lparen + keyword("lambda")) + parens
            | string_atom + dot + unsafe_name
        )
        tco_unneeded_call_end = parens + (rparen | end_marker)
        tco_func_call = (
            condense(
                any_of(
                    unsafe_name,
                    parens,
                    string_atom,
                    brackets,
                    braces,
                )
                + ZeroOrMore(any_of(
                    dot + unsafe_name,
                    brackets,
                    # don't match the last set of parentheses
                    parens + ~end_marker + ~rparen,
                )),
            )
            + original_function_call_tokens
        )
        tco_return = StartOfStrGrammar(attach(
            keyword("return").suppress()
            + maybeparens(
                lparen,
                disallow_keywords(untcoable_funcs, with_suffix="(")
                + ~(
                    (
                        # (pipes into built-ins, like xs |> list, compile to calls of the built-in in parentheses)
                        lparen + any_keyword_in(tco_unneeded_funcs) + rparen
                        | any_keyword_in(tco_unneeded_funcs)
                        | tco_unneeded_expr
                    )
                    + tco_unneeded_call_end
                )
                + tco_func_call,
                rparen,
            ) + end_marker,
            tco_return_handle,
        ))
        # (for when the name of the function might not be the built-in, or the import, that it looks like, as with the
        #  user's own 'any', which leaves only the names that user code can't define)
        shadowed_tco_return = StartOfStrGrammar(attach(
            keyword("return").suppress()
            + maybeparens(
                lparen,
                disallow_keywords(untcoable_header_funcs, with_suffix="(")
                + ~(
                    (
                        lparen + any_keyword_in(tco_unneeded_header_funcs) + rparen
                        | any_keyword_in(tco_unneeded_header_funcs)
                        | tco_unneeded_expr
                    )
                    + tco_unneeded_call_end
                )
                + tco_func_call,
                rparen,
            ) + end_marker,
            tco_return_handle,
        ))
        # (a return of just a call of a name, which might be in parentheses, as in what xs |> f compiles to)
        return_name_call = StartOfStrGrammar(
            keyword("return")
            + maybeparens(
                lparen,
                (lparen + unsafe_name + rparen | unsafe_name) + parens,
                rparen,
            ) + end_marker,
        )

        rest_of_lambda = Forward()
        # (this only parses compiled code, where \u03bb can only be a name)
        lambdas = base_keyword("lambda") - rest_of_lambda - colon
        rest_of_lambda <<= ZeroOrMore(
            # handle anything that could capture colon
            parens
            | brackets
            | braces
            | lambdas
            | ~colon + any_char
        )
        # (a character where none of the alternatives of rest_of_tfpdef that could capture comma, rparen, or equals can match)
        simple_tfpdef_char = r"(?:(?!\blambda\b)[^,)=(\[{:!<>])"
        rest_of_tfpdef = regex_item(
            # (almost all types and defaults only have those and brackets in them, followed by a comma, rparen, or equals that
            #  ends them, which is much faster to find with just a regex)
            r"(?![,)=])" + simple_tfpdef_char + r"*"
            + r"(?:(?:" + r"|".join(nested_brackets_pattern(*brackets) for brackets in ("()", "[]", "{}")) + r")" + simple_tfpdef_char + r"*)*"
            + r"(?<![" + default_whitespace_chars + r"])(?=[" + default_whitespace_chars + r"]*(?:[,)]|=(?![=>])))",
        ) | originalTextFor(
            ZeroOrMore(
                # (a run of characters that the last alternative would parse one at a time, ending right after a character
                #  that isn't whitespace, as that would)
                regex_item(simple_tfpdef_char + r"+(?<![" + default_whitespace_chars + r"])")
                # handle anything that could capture comma, rparen, or equals
                | parens
                | brackets
                | braces
                | lambdas
                # (comparisons with an equals sign in them, as in def f(x=a == b), aren't the end of the default)
                | regex_item(r"[=!<>]=")
                | ~comma + ~rparen + ~equals + any_char
            )
        )
        tfpdef_tokens = unsafe_name - Optional(colon - rest_of_tfpdef).suppress()
        tfpdef_default_tokens = tfpdef_tokens - Optional(equals - rest_of_tfpdef)
        type_comment = Optional(
            comment_tokens
            | passthrough_item
        ).suppress()
        parameters_tokens = Group(
            Optional(tokenlist(
                Group(
                    tfpdef_default_tokens
                    | star - Optional(tfpdef_tokens)
                    | dubstar - tfpdef_tokens
                    | slash
                ) + type_comment,
                comma + type_comment,
            ))
        )

        split_func = StartOfStrGrammar(
            keyword("def").suppress()
            - unsafe_dotted_name
            - Optional(brackets).suppress()
            - lparen.suppress()
            # (see annotate_union_self_param)
            - type_comment
            - parameters_tokens
            - rparen.suppress()
        )
        # what split_func parses for a function with an undotted name and without any brackets, comments, or line breaks in its parameters
        simple_def_regex = lazy_compile_regex(r"def (" + base_name_regex + r")(\([^()\[\]{}#\\\n" + non_syntactic_newline + r"]*\))")

        # (for each parameter, any stars before it, its name, its type, its default (after an equals sign), and its type comment,
        #  which can come after the comma)
        split_typed_params = StartOfStrGrammar(
            Group(ZeroOrMore(Group(
                FollowedBy(dubstar | star | slash | unsafe_name)
                + Optional(dubstar | star | slash, default="")
                + Optional(unsafe_name, default="")
                + Optional(colon.suppress() + rest_of_tfpdef, default="")
                + Group(Optional(equals + rest_of_tfpdef))
                + Group(Optional(comment_tokens) + Optional(comma.suppress() + Optional(comment_tokens)))
            )))
            + end_marker
        )

        # (which isn't an f-string, since those have to go on being evaluated where they are)
        just_a_string = StartOfStrGrammar(fixed_len_string_tokens + end_marker)

        unsafe_equals = Literal("=")

        parse_err_msg = StartOfStrGrammar(
            # should be in order of most likely to actually be the source of the error first
            fixto(
                # (a '?' on this line (lines joined inside brackets are separated by form feeds) that isn't part of a
                #  None-aware operator, like '?.', '??', '|?>' or '<*?..')
                regex_item(r"[^\n\x0c]*?(?<![?|.<*])\?(?![$(\[.?>*|\u21a6])"),
                "misplaced '?' (naked '?' is only supported inside partial application arguments)",
            )
            | fixto(Optional(keyword("if") + skip_to_in_line(unsafe_equals)) + equals, "misplaced assignment (maybe should be '==')")
            | fixto(keyword("def"), "invalid function definition")
        )

        # (\Z and not $, since a name like f at the end of the line before a string isn't its prefix)
        start_f_str_regex = lazy_compile_regex(r"\b[dDrR]{0,2}[fFtT][dDrR]{0,2}\Z")
        # (what in a string can't end it, escape anything, or start an f-string's expression, and what in the code outside
        #  of strings and comments can't start one)
        str_contents_regex = lazy_compile_regex(r"[^{\\\n" + str_chars + r"]*")
        code_before_str_regex = lazy_compile_regex(r"[^#" + str_chars + r"]*")
        start_f_str_regex_len = 5
        yield_start_regex = lazy_compile_regex(r"\s*yield\b")
        simple_name_regex = lazy_compile_regex(r"[^\W\d]\w*$", re.U)
        # (e.g. from a import b after from a import b just binds b to the same thing again)
        from_import_line_regex = lazy_compile_regex(r"[ \t" + openindent + closeindent + r"]*from[ \t]+([\w.]+)[ \t]+import\b(?![^\n]*\bas\b)", re.U)
        # (matches everything before a name that's being imported from one of these modules, other than after 'as')
        builtin_import_start_regex = lazy_compile_regex(r"\bfrom[ \t]+(?:functools|itertools)[ \t]+import\b", re.U)
        builtin_import_regex = lazy_compile_regex(r"from[ \t]+(functools|itertools)[ \t]+import\b(?:[ \t]*\((?:[^()]*,)?(?:[^\w(),#]|#[^\n]*\n)*|(?:[^\n()]*,)?[ \t]*)\Z", re.U)
        # (the start of the line of an 'addpattern def' up to the name of the function, as in 'addpattern def f' or 'addpattern def x `f`')
        addpattern_def_name_prefix_regex = lazy_compile_regex(
            r"[ \t" + openindent + closeindent + r"]*(?:(?:async|match|copyclosure|recursive|yield)[ \t]+)*addpattern[ \t]+(?:(?:async|match|copyclosure|recursive|yield)[ \t]+)*def[ \t]+(?:[^\n`]*`[ \t]*)?\Z",
            re.U,
        )
        # (the start of the line of any def up to the name of the function, as in 'def f', 'async match def final f',
        #  'def x `final f`', or 'def (<op>' for a custom operator's function, with the def's modifiers in group 1)
        def_name_prefix_regex = lazy_compile_regex(
            r"[ \t" + openindent + closeindent + r"]*((?:(?:async|match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*)def(?:[ \t]+final)?(?:[ \t]+(?:[^\n`]*`[ \t]*(?:final[ \t]+)?)?|[ \t]*\([ \t]*)\Z",
            re.U,
        )
        # (a decorator that makes a function one of the overloads of a function, as in '@overload' or '@typing.overload')
        overload_decorator_regex = lazy_compile_regex(r"@[ \t]*(?:[^\W\d]\w*[ \t]*\.[ \t]*)*overload[ \t]*$", re.U)
        # (a decorator that's named cached_property, as in '@cached_property' or '@functools.cached_property')
        cached_property_decorator_regex = lazy_compile_regex(r"@[ \t]*(?:[^\W\d]\w*[ \t]*\.[ \t]*)*cached_property(?=[ \t]*(?:#|$))", re.U)
        # (the parts of a class body that mean its instances might have a __dict__ even if it also has an empty __slots__)
        other_slots_regex = lazy_compile_regex(r"(?<![\w.])(?:__slots__(?![ \t]*=[ \t]*(?:\([ \t]*\)|\[[ \t]*\]))|__dict__)(?!\w)")
        # (what comes after the first name of a dotted name, as in 'def obj.method(...)')
        dotted_name_rest_regex = lazy_compile_regex(r"[ \t]*\.")
        # (the 'final' before a name declared final, as in 'final x = 1', up to the name)
        final_kwd_regex = lazy_compile_regex(r"final[ \t]+")
        # (the start of an implicit lambda, as in '=> _ + 1')
        implicit_lambda_start_regex = lazy_compile_regex(r"[ \t]*(?:[=-]>|[\u21d2\u2192])")
        # (the clauses of a statement that can make other clauses of it not run)
        branch_clause_regex = lazy_compile_regex(r"(if|elif|else|try|except|case)\b")
        # (what might be just a call of a name, if the brackets around its arguments match)
        simple_call_regex = lazy_compile_regex(r"([^\W\d]\w*)[ \t]*(\(.*\))\Z", options=re.S)
        # (what comes before the name of the exception on the line of an except clause)
        except_name_prefix_regex = lazy_compile_regex(r"[ \t" + openindent + closeindent + r"]*except\b.*[^\w.]as[ \t]+\Z", options=re.S)
        # (what starts a clause that has an expression in it and that has to come right after another clause)
        continuing_clause_regex = lazy_compile_regex(r"(?:elif|except)\b")
        # (after 'globals', a call of it that isn't just reading it, as in 'globals().get(name)')
        globals_call_modifying_regex = lazy_compile_regex(r"[ \t]*\([ \t]*\)(?![ \t]*\.[ \t]*(?:get|items|keys|values|copy)\b)")
        # (after the name of a module, an assignment to one of its attributes)
        attr_assign_regex = lazy_compile_regex(r"[ \t]*\.[ \t]*\w+[ \t]*=(?!=)", re.U)
        # (the name of what a return statement returns a call of, or of what that's an attribute of)
        return_func_name_regex = lazy_compile_regex(r"return\b[ \t(]*([^\W\d]\w*)[ \t)]*(\.?)", re.U)
        star_import_regex = lazy_compile_regex(r"\bimport[ \t(]*\*")
        # (what comes before a name that's called in the source that defines it, rather than calling it)
        def_before_name_regex = lazy_compile_regex(r"(?:\b(?:def|class|data|union|type|case)[ \t]+|`)\\?\Z")
        # (the names declared by a compiled global or nonlocal statement, which might be followed by an assignment to them)
        declared_names_regex = lazy_compile_regex(r"(?:global|nonlocal)[ \t]*\(?([\w \t,]*)", re.U)
        # (the strings in the source, and those of them that look like type expressions, as in 'Optional[Node]',
        #  and the names at the start of the dotted names in those)
        string_annotation_regex = lazy_compile_regex(re.escape(strwrapper) + r"(\d+)" + re.escape(unwrapper))
        type_expr_regex = lazy_compile_regex(r"\s*[^\W\d][\w.]*\s*(?:(?:[\[\],|]|\.\.\.|\"[^\"]*\"|'[^']*')\s*(?:[^\W\d][\w.]*\s*)?)*\Z", re.U)
        type_expr_name_regex = lazy_compile_regex(r"(?<![\w.])[^\W\d]\w*", re.U)
        type_expr_arg_end_regex = lazy_compile_regex(r"(?<![\w.])(?:cast[ \t]*\(|bound[ \t]*=)\Z")
        # (the text before a name being deleted, as in 'del a, (b, c)', up to that name)
        del_target_prefix_regex = lazy_compile_regex(r"(?<![\w.\\])del\b[\w \t,()\[\]]*\Z", re.U)
        # (the text of a line before a name in the target of a for loop, as in 'for i, (k, v) in', up to that name, where
        #  the for loop starts the line or follows the colon of a one-line compound statement, and lines joined inside
        #  brackets are separated by form feeds)
        for_target_prefix_regex = lazy_compile_regex(
            r"(?:^|:)[ \t" + openindent + closeindent + r"]*(?:(?:async|match)[ \t]+)*for\b(?:(?!\bin\b)[\w \t\x0c,()\[\]*])*\Z",
            re.U,
        )
        # (matched right after a name to tell whether it's the target of an assignment expression)
        namedexpr_op_regex = lazy_compile_regex(r"[ \t]*:=")
        # (the headers of blocks with their own scope)
        scope_header_regex = lazy_compile_regex(r"(?:(?:async|match|addpattern|case|copyclosure|recursive|yield)[ \t]+)*(?:def|class|data)\b")
        # (the headers of blocks that Python allows native lazy imports in at the top level)
        native_lazy_header_regex = lazy_compile_regex(r"(if|elif|else|for|while|with|match|case)\b(?![ \t]+(?:def|class|data|for|with)\b)")
        # (by the time that these are used, a backslash continuation is just a non_syntactic_newline)
        type_checking_false_regex = lazy_compile_regex(
            r"TYPE_CHECKING\s*(?::[^\n;#=]*)?=\s*(?:\w+\s*=\s*)*(?:False|(?:typing|typing_extensions)\s*\.\s*TYPE_CHECKING)[ \t]*(?:$|[\n;#])",
        )
        # (matches what can come before that in the same line)
        before_assign_regex = lazy_compile_regex(r"(?:.*[;:])?[\s" + openindent + closeindent + r"]*(?:\w+\s*=\s*)*$", options=re.S)
        # (matches up to the name being imported, from the start of a from import statement)
        from_import_prefix_regex = lazy_compile_regex(
            r"(?:^|[\n;:])[\s" + openindent + closeindent + r"]*(?:lazy\s+)?from\s*((?:\.|(?<=\s)\w)[\w.\s]*?)(?<=[\s.])import\b\s*(?:\([^()]*|[^\n;()]*)$",
        )

        # (as in Python, a colon followed by an equals sign starts a format spec, e.g. f"{x:=10}" pads x to 10 characters;
        #  assignment expressions have to be parenthesized, and so does Coconut's iterator chain operator, since f"{x::>10}" pads
        #  x with colons)
        end_f_str_expr_regex = lazy_compile_regex(r"[}:]|!(?!=)")

        python_quoted_string_pattern = (
            # multiline strings must come first
            r'"""(?:[^"\\]|\n|""(?!")|"(?!"")|\\.)*"""'
            r"|'''(?:[^'\\]|\n|''(?!')|'(?!'')|\\.)*'''"
            r'|"(?:[^"\n\r\\]|(?:\\")|(?:\\(?:[^x]|x[0-9a-fA-F]+)))*"'
            r"|'(?:[^'\n\r\\]|(?:\\')|(?:\\(?:[^x]|x[0-9a-fA-F]+)))*'"
        )
        python_quoted_string_regex = lazy_compile_regex(python_quoted_string_pattern)
        string_or_comment_regex = lazy_compile_regex(r"(?P<string>" + python_quoted_string_pattern + r")|#[^\n]*")
        # (for finding the strings in the expression of an f-string)
        spaces_then_string_regex = lazy_compile_regex(r"[ \t\f]*(?:" + python_quoted_string_pattern + ")")

        operator_stmt = StartOfStrGrammar(
            keyword("operator").suppress()
            + restOfLine
        )

# end: EXTRA GRAMMAR
# -----------------------------------------------------------------------------------------------------------------------
# TIMING, TRACING:
# -----------------------------------------------------------------------------------------------------------------------

    grammar_init_time = get_clock_time() - grammar_init_time

    @classmethod
    @contextmanager
    def add_to_grammar_init_time(cls):
        """Add additional time to the grammar_init_time."""
        start_time = get_clock_time()
        try:
            yield
        finally:
            cls.grammar_init_time += get_clock_time() - start_time

    @staticmethod
    def set_grammar_names():
        """Set names of grammar elements to their variable names."""
        for varname, val in vars(Grammar).items():
            if hasattr(val, "setName"):
                val.setName(varname)


# end: TRACING

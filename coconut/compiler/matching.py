#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Handles Coconut pattern-matching.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from contextlib import contextmanager
from functools import partial
from collections import OrderedDict

from coconut._pyparsing import (
    ParseResults,
)
from coconut.terminal import (
    internal_assert,
    logger,
)
from coconut.exceptions import (
    CoconutInternalException,
    CoconutDeferredSyntaxError,
    CoconutSyntaxWarning,
)
from coconut.constants import (
    named_field_prefix,
    wildcard,
    reserved_prefix,
    openindent,
    closeindent,
    function_match_error_var,
    match_set_name_var,
    match_temp_var,
    data_defaults_var,
    default_matcher_style,
    self_match_types,
    match_first_arg_var,
    match_cls_arg_var,
    match_to_args_var,
    match_to_args_len_var,
    match_to_kwargs_var,
    strwrapper,
    unwrapper,
)
from coconut.util import (
    lazy_regex,
)
from coconut.compiler.grammar import split_args_list
from coconut.compiler.scoping import (
    Renamer,
    rename_in_expr,
)
from coconut.compiler.exhaustiveness import (
    Unanalyzable,
    always_matches,
    bound_name_conds,
    excluded_checks,
    excluded_cond,
    used_name_regex,
    fields_tuple_func,
    is_any,
    pattern_coverage,
    sequence_parts,
)
from coconut.compiler.match_iterators import (
    ItemLocation,
    IteratorLook,
    TakeLook,
    locate_item,
    share_iterators,
)
from coconut.compiler.util import (
    noop_context,
    lineno,
    paren_join,
    handle_indentation,
    add_int_and_strs,
    tuple_str_of,
    lazy_compile_regex,
    has_assignment_expr,
    has_name,
    is_literal_code,
    join_words,
    split_at_top_level,
    dont_reuse_failures_over,
    LocatedToken,
    iter_strings,
)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


class_keyword_regex = lazy_compile_regex(r"(?<![\w.])class[ \t]+\Z")


def find_data_pattern(original, loc, cls_name, names, num_pos):
    """Get (loc, endpoint) for the first data pattern of cls_name from loc on with exactly the given names as its keyword arguments
    and num_pos positional patterns (judged from the source), or (loc, None) if there isn't one."""
    for pattern_match in re.compile(r"(?<![\w.])" + re.escape(cls_name) + r"[ \t]*\(").finditer(original, loc):
        # ('class <name>(...)' is a class pattern instead, or a definition)
        if class_keyword_regex.search(original[loc:pattern_match.start()]):
            continue
        # (the contents of the brackets, up to the matching closing bracket)
        depth = 1
        end = pattern_match.end()
        while end < len(original) and depth:
            depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(original[end], 0)
            end += 1
        if depth:
            break
        args = [arg.strip() for arg in split_at_top_level(original[pattern_match.end():end - 1], ",")[0]]
        keyword_matches = [re.match(r"\.?([^\W\d]\w*)[ \t]*=(?!=)", arg, re.U) for arg in args]
        if (
            set(keyword_match.group(1) for keyword_match in keyword_matches if keyword_match) == set(names)
            and len([arg for arg, keyword_match in zip(args, keyword_matches) if arg and not arg.startswith("*") and not keyword_match]) == num_pos
        ):
            return pattern_match.start(), end
    return loc, None


_real_number_regex_str = r"(?:0[xX][0-9a-fA-F_]+|0[oO][0-7_]+|0[bB][01_]+|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?)"
_imag_number_regex_str = r"(?:(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?[jJ])"
python_number_pattern_regex = lazy_compile_regex(
    r"-?(?:{real}[+-]{imag}|{imag}|{real})$".format(real=_real_number_regex_str, imag=_imag_number_regex_str),
)
python_str_pattern_regex = lazy_compile_regex(r"([rRbBuU]{0,2})" + strwrapper + r"(\d+)" + unwrapper + "$")
python_dotted_name_regex = lazy_compile_regex(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*$")
python_name_regex = lazy_compile_regex(r"[^\W\d]\w*$")
# names, and the integer indices and slices of names that pattern-matching functions match their arguments against
shadow_subject_regex = lazy_compile_regex(r"[^\W\d]\w*(?:\[\d+:?\])?$")
# the names that lines of generated code (which can start with indentation markers) assign to
assigned_name_regex = lazy_compile_regex(r"[ \t" + openindent + closeindent + r"]*([^\W\d]\w*)[ \t]*=(?!=)")
# (the names that a Python pattern's mapping patterns bind with **rest; strings in it have been replaced by markers)
mapping_rest_regex = lazy_compile_regex(r"\*\*([^\W\d]\w*)")
# (whether a Python pattern's sequence patterns have a *name in them, other than *_)
starred_name_regex = lazy_compile_regex(r"(?<!\*)\*(?!_\b)[^\W\d]")


# (for negated_check: a check of just whether a name, or an item of one, is something, and one that's just of the opposite of a call or
#  comparison, and one that's just a call or a comparison)
_item_regex_str = r"[^\W\d]\w*(?:\[-?\d+\])?"
_simple_check_regex_str = (
    r"(?:_coconut\.isinstance\([\w.\[\]-]+, [\w.]+\)|" + _item_regex_str + r" (?:==|in) (?:[\w.]+|-?[\d.]+|" + strwrapper + r"\d+" + unwrapper + r"))"
)
is_check_regex = lazy_compile_regex(r"(" + _item_regex_str + r") is (not )?([\w.]+)\Z", re.U)
not_check_regex = lazy_compile_regex(r"not (" + _simple_check_regex_str + r")\Z", re.U)
simple_check_regex = lazy_compile_regex(_simple_check_regex_str + r"\Z", re.U)


def type_checkers_always_pass(check):
    """Whether check is a check that type checkers always see as passing, i.e. '(TYPE_CHECKING or <condition>)'."""
    if not check.startswith("(TYPE_CHECKING or "):
        return False
    depth = 0
    for i, c in enumerate(check):
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i == len(check) - 1
    return False


def exactly_one_check(conds):
    """Check that exactly one of the given conditions holds."""
    if len(conds) == 2:
        # much faster than the sum below
        return "(" + conds[0] + ") != (" + conds[1] + ")"
    return "_coconut.sum((" + ", ".join(conds) + ")) == 1"


def at_most_one_check(conds):
    """Check that at most one of the given conditions holds."""
    if len(conds) == 2:
        return "not (" + conds[0] + " and " + conds[1] + ")"
    return "_coconut.sum((" + ", ".join(conds) + ")) <= 1"


simple_name_regex = lazy_regex(r"[^\W\d]\w*\Z", re.U)

# (the matchers whose patterns can check parts of what they match, such as its items or attributes)
part_checking_matchers = ("sequence", "implicit_tuple", "dict", "data", "class", "data_or_class", "anon_named_tuple", "paren", "as", "and")


def is_simple_name(item):
    """Determine whether the given item to match against is just a name."""
    return simple_name_regex.match(item) is not None


type_checking_check_start = "(not TYPE_CHECKING or "


def is_tuple_or_list_check(item):
    """Check whether item is a tuple or a list, which is quick (and quicker than checking for both at once)."""
    return "_coconut.isinstance(" + item + ", _coconut.tuple) or _coconut.isinstance(" + item + ", _coconut.list)"


def has_items_check(item):
    """Check whether item, if it's an array, isn't a zero-dimensional one, whose class says that it has items when it doesn't."""
    return "(TYPE_CHECKING or _coconut.getattr(" + item + ", \"ndim\", 1) != 0)"


def is_sequence_check(item, get_items=False):
    """Check whether item is a collections.abc.Sequence, quickly for tuples and lists (and their subclasses,
    which are always Sequences), since checking against the ABC itself is slow. If get_items, item has to be a name, which
    then gets assigned what _coconut.match_items gives for it, which is never None, but is empty if it doesn't have items."""
    items_check = "(TYPE_CHECKING or (" + item + " := _coconut.match_items(" + item + ")) is not None)" if get_items else has_items_check(item)
    return "(" + is_tuple_or_list_check(item) + " or _coconut.isinstance(" + item + ", _coconut.abc.Sequence) and " + items_check + ")"


def type_checking_check(check):
    """Get a version of the given check that only type checkers see (which still know that it passed)."""
    return type_checking_check_start + check + ")"


def is_type_checking_check(check):
    """Whether the given check is one that type_checking_check gave."""
    return check.startswith(type_checking_check_start)


def is_iterable_check(item, for_mypy=False):
    """Check whether item is a collections.abc.Iterable, quickly for the most common ones (which type checkers don't see,
    since they'd see anything that they don't know isn't one of those as one afterwards)."""
    # (MyPy only knows that the first part is false from the type of _coconut.at_runtime)
    return "(" + ("_coconut.at_runtime and " if for_mypy else "") + "not TYPE_CHECKING and _coconut_type(" + item + ") in _coconut_iterable_types or _coconut.isinstance(" + item + ", _coconut.abc.Iterable) and " + has_items_check(item) + ")"


def len_check(min_len, max_len, item_len):
    """Get the check that item_len is in range(min_len, max_len+1) (or None if it always is)."""
    if max_len is None:
        if min_len:
            return item_len + " >= " + str(min_len)
        return None
    elif min_len == max_len:
        return item_len + " == " + str(min_len)
    elif not min_len:
        return item_len + " <= " + str(max_len)
    else:
        return str(min_len) + " <= " + item_len + " <= " + str(max_len)


def is_mapping_check(item):
    """Check whether item is a collections.abc.Mapping, quickly for dicts (and their subclasses,
    which are always Mappings), since checking against the ABC itself is slow."""
    return "(_coconut.isinstance(" + item + ", _coconut.dict) or _coconut.isinstance(" + item + ", _coconut.abc.Mapping))"


def get_match_names(match):
    """Gets keyword names for the given match."""
    internal_assert(not isinstance(match, str), "invalid match in get_match_names", match)
    names = []
    # these constructs directly contain top-level variable names
    if "var" in match:
        (setvar,) = match
        if setvar != wildcard:
            names.append(setvar)
    elif "as" in match:
        as_match, as_names = match[0], match[1:]
        names.extend(as_names)
        names += get_match_names(as_match)
    # these constructs continue matching on the entire original item,
    #  meaning they can also contain top-level variable names
    elif "paren" in match:
        (paren_match,) = match
        names += get_match_names(paren_match)
    elif "and" in match:
        for and_match in match:
            names += get_match_names(and_match)
    elif "infix" in match:
        infix_match = match[0]
        names += get_match_names(infix_match)
    elif "isinstance_is" in match:
        isinstance_is_match = match[0]
        names += get_match_names(isinstance_is_match)
    elif "class" in match or "data_or_class" in match:
        cls_name, class_matches = match
        if cls_name in self_match_types and len(class_matches) == 1 and len(class_matches[0]) == 1:
            names += get_match_names(class_matches[0][0])
    # (without duplicates, since a pattern that binds a name more than once, as in 'int() as x and x', can still only be passed by it once)
    return sorted(set(names), key=names.index)


def could_match_none(match):
    """Whether the given match, or any of its alternatives, is just None."""
    if "paren" in match or "or" in match:
        return any(could_match_none(submatch) for submatch in match)
    return ("const" in match or "is" in match) and match[0] == "None"


def could_only_match_none(match):
    """Whether the given match is just None."""
    return could_only_match_none(match[0]) if "paren" in match else ("const" in match or "is" in match) and match[0] == "None"


def get_all_match_names(match):
    """Get all the names that the given match might bind."""
    names = []
    if "var" in match:
        names.append(match[0])
    elif "as" in match:
        names.extend(match[1:])
    elif "dict" in match:
        names.extend(match[1:])
    # (what's inside of a not pattern can't bind anything outside of it)
    for toks in match if "not" not in match else ():
        if not isinstance(toks, str):
            names.extend(get_all_match_names(toks))
    # (a dictionary pattern's rest is "{}" for **{}, which doesn't bind anything)
    return [name for name in names if name not in (wildcard, "{}")]


def find_not_patterns(match, bound_names, not_patterns):
    """Add (the tokens of the not pattern, the set of names that what comes before it in the whole pattern binds) to not_patterns for each
    not pattern in the given match, where bound_names is a list of the names that what comes before the match binds, to which this adds
    those that it binds."""
    if isinstance(match, str) or match is None:
        return
    if isinstance(match, tuple):
        match, _ = match
    if "not" in match:
        not_patterns.append((match, set(bound_names)))
        # (nor can what's in a not pattern inside of another one)
        bound_names = bound_names[:]
    elif "var" in match:
        bound_names.append(match[0])
    if "or" in match:
        all_names = []
        for alternative in match:
            alt_names = bound_names[:]
            find_not_patterns(alternative, alt_names, not_patterns)
            all_names += alt_names[len(bound_names):]
        bound_names += all_names
    else:
        for toks in match:
            find_not_patterns(toks, bound_names, not_patterns)
    if "as" in match or "dict" in match:
        bound_names.extend(match[1:])


def negated_check(check):
    """Get the opposite of the given check (which isn't what != gives if what's compared defines that some other way)."""
    is_check = is_check_regex.match(check)
    if is_check:
        return is_check.group(1) + (" is " if is_check.group(2) else " is not ") + is_check.group(3)
    not_check = not_check_regex.match(check)
    if not_check:
        return not_check.group(1)
    if simple_check_regex.match(check):
        return "not " + check
    return "not (" + check + ")"


def consts_in(item):
    """Get the groups of each constant, which can be several for a tuple of them, that the given key (with its value) of a
    dictionary pattern or item of a set pattern is made of."""
    return [item] if isinstance(item[0], str) else [const for sub_item in item[0] for const in consts_in(sub_item)]


def const_code(const):
    """Get the code for the given constant, or tuple of them, that's a key of a dictionary pattern or an item of a set pattern."""
    return const if isinstance(const, str) else tuple_str_of([const_code(item[0]) for item in const])


# what an assert that only narrows a type for type checkers starts with (see Compiler.narrowing_assert_proc)
narrowing_assert_start = reserved_prefix + "_narrowing assert "


def narrowing_lines(cond):
    """Get lines of code that show type checkers that cond is true (or none if it's None). See Compiler.narrowing_assert_proc
    for what these lines become."""
    return [] if cond is None else [narrowing_assert_start + cond]


def type_checking_block(lines, kwd="if"):
    """Get a block with the given lines of code that only type checkers see, if there are any."""
    return kwd + " TYPE_CHECKING:\n" + openindent + "\n".join(lines) + "\n" + closeindent if lines else ""


def root_sequence_patterns(match):
    """Get the sequence patterns that the given pattern matches what it's matched against itself, rather than a part of it, with,
    other than those that match strings under more than just Coconut's old sequence matching rules (see Matcher.add_old_rule_check)."""
    if "sequence" in match or "star" in match or "implicit_tuple" in match:
        return [match]
    if "paren" in match or "as" in match or "infix" in match or "isinstance_is" in match:
        return root_sequence_patterns(match[0])
    if "and" in match or "or" in match:
        return [pattern for part in match for pattern in root_sequence_patterns(part)]
    return []


def has_nested_sequence(match):
    """Whether there's a sequence pattern anywhere inside of the given tokens that isn't one of the root_sequence_patterns."""
    roots = root_sequence_patterns(match)
    todo = [match]
    while todo:
        tokens = todo.pop()
        for toks in tokens:
            if not isinstance(toks, str) and toks is not None:
                if root_sequence_patterns(toks) and not any(toks is root for root in roots):
                    return True
                todo.append(toks)
    return False


def matches_as_sequence(match):
    """Whether the given pattern has any root_sequence_patterns."""
    return bool(root_sequence_patterns(match))


def top_level_alternatives(match):
    """Get the alternatives of the given pattern, or just the pattern if it isn't an or pattern."""
    while "paren" in match:
        match, = match
    return list(match) if "or" in match else [match]


# (a list, dictionary, or set with nothing in it, which MyPy doesn't know the type of, and so gives an error about any use of in the
#  arguments of an overloaded function; see matched_text in Coconut's stubs)
empty_collection_regex = lazy_regex(r"\(*(?:\[\s*\]|\{\s*\}|(?:list|dict|set)\(\))\)*\s*\Z")


def text_check(item, in_expr=False):
    """Get a statement that type checkers report if the type of the given item, which gets matched_as_sequence, only allows
    strings, or, if in_expr, an expression that they report then and otherwise see as False."""
    # (the statement calls something that returns None, so that Pyright's reportUnusedCallResult has nothing to report)
    return "_coconut.must_not_be_text" + ("_in_expr" if in_expr else "") + "(_coconut.matched_text((" + item + ",)))"


def get_search_matches(seq_groups):
    """Get all the matches in the given groups of a sequence pattern."""
    matches = []
    for gtype, gcontents in seq_groups:
        if gtype == "capture":
            matches.append(gcontents)
        elif gtype == "elem_matches":
            matches.extend(gcontents)
    return matches


def strip_match_parens(match):
    """Get the match inside of any parentheses around the given match."""
    while "paren" in match:
        (match,) = match
    return match


def is_iterable_match(match):
    """Whether what the given match matches are the items of any iterable, or are found by searching for them, neither of which
    Python's patterns can do, so that Matcher.python_cases gives a pattern for _coconut.matched_iterable of what it matches."""
    match = strip_match_parens(match)
    return (
        "iter" in match or "lazy" in match or "lazy_star" in match
        or ("sequence" in match or "star" in match) and len([group for group in match if "capture" in group]) > 1
    )


def shadow_subject(match, item):
    """Get what type checkers should match against what Matcher.python_cases gives for the given match to see what the names in it
    are bound to when it matches the given item."""
    return "_coconut.matched_iterable(" + item + ")" if is_iterable_match(match) else item


def get_match_class(match, data_type_names):
    """Get the name of a class that everything the given match matches is an instance of, or None if there isn't one.

    Only built-in types and the data types in data_type_names count, since a name used as a class in a pattern
    might not be a class (it can be anything isinstance accepts, e.g. a tuple of classes)."""
    internal_assert(not isinstance(match, str), "invalid match in get_match_class", match)

    def known_class(cls_name):
        return cls_name in self_match_types and not cls_name.startswith("py_") or cls_name in data_type_names

    if "paren" in match or "as" in match:
        return get_match_class(match[0], data_type_names)
    if "isinstance_is" in match:
        for cls_name in match[1:]:
            if known_class(cls_name):
                return cls_name
        return get_match_class(match[0], data_type_names)
    if "infix" in match:
        for infix_tok in match[1:]:
            if len(infix_tok) == 2 and infix_tok[0] in ("isinstance", "_coconut.isinstance") and known_class(infix_tok[1]):
                return infix_tok[1]
        return get_match_class(match[0], data_type_names)
    if "and" in match:
        for and_match in match:
            if not isinstance(and_match, str):
                cls_name = get_match_class(and_match, data_type_names)
                if cls_name is not None:
                    return cls_name
        return None
    if "or" in match:
        cls_names = set(get_match_class(or_match, data_type_names) for or_match in match)
        if len(cls_names) == 1:
            return cls_names.pop()
        return None
    if "class" in match or "data" in match or "data_or_class" in match:
        cls_name, _ = match
        if known_class(cls_name):
            return cls_name
    return None


def match_funcdef_setup_code(
    first_arg=match_first_arg_var,
    args=match_to_args_var,
    annotated=True,
    first_has_default=False,
    in_function=False,
):
    """Get initial code to set up a match funcdef.

    If the function has a first_arg (see Compiler.match_func_first_arg), and its parameters aren't annotated as Any, type
    checkers are told that first_arg is, since they otherwise treat it as self in methods (see Compiler.get_match_func_paramdef),
    unless it's the class that a method like __new__ takes first, which they do treat it as. Instead, they aren't shown that
    it's one of args then, since MyPy, with --allow-redefinition, would see every one of args as maybe being the class. They
    aren't either if the function is in another one (in_function), as the methods of a class in a function are, since if MyPy has
    to go through that one more than once, it forgets that first_arg is annotated as Any, and treats it as self after all.

    If the function's first argument has a default, then _coconut_sentinel can be explicitly passed for it along with other
    arguments, since that's what the function's signature gives as its default (see Compiler.match_param_default)."""
    # get the FunctionMatchError from context
    code = function_match_error_var + " = _coconut_get_function_match_error() if _coconut_pattern_calls else _coconut_MatchError\n"
    if first_arg is None:
        return code
    has_first_arg = first_arg + " is not _coconut_sentinel" + (" or " + args if first_has_default else "")
    hide_first_arg = first_arg == match_cls_arg_var or annotated and in_function
    # fix args to include first_arg, which we have to do to make super work
    return code + handle_indentation("""
{first_arg_is_any}if {has_first_arg}:
    {args} = ({first_arg},) + {args}
    """).format(
        first_arg_is_any="" if annotated or first_arg == match_cls_arg_var else handle_indentation("""
if TYPE_CHECKING:
    {first_arg} = _coconut.typing.cast(_coconut.typing.Any, {first_arg})
        """, add_newline=True).format(first_arg=first_arg),
        first_arg=first_arg,
        args=args,
        has_first_arg="not TYPE_CHECKING and (" + has_first_arg + ")" if hide_first_arg else has_first_arg,
    )


def case_kwargs_code(matchers):
    """Get code to put before each of the given matchers of the cases of a case def, in order, and the setup code that it
    needs before all of them, so that each case sees all the keyword arguments, even if an earlier one took some of them out
    of match_to_kwargs_var or bound a pattern to it. Returns (setup code, code for each case)."""
    kwargs_store = match_to_kwargs_var + "_store"
    case_code = []
    changed = False
    for matcher in matchers[:-1]:
        if matcher.kwargs_bound:
            kwargs_expr = kwargs_store + ".copy()"
        elif matcher.kwargs_may_change:
            # (there's nothing to take out of them if there aren't any, as there usually aren't)
            kwargs_expr = kwargs_store + ".copy() if " + kwargs_store + " else " + kwargs_store
        else:
            kwargs_expr = kwargs_store if changed else None
        case_code.append("" if kwargs_expr is None else match_to_kwargs_var + " = " + kwargs_expr + "\n")
        changed = changed or matcher.kwargs_bound or matcher.kwargs_may_change
    # (no case after the last one needs them, so it can change them)
    if changed:
        return kwargs_store + " = " + match_to_kwargs_var + "\n", case_code + [match_to_kwargs_var + " = " + kwargs_store + "\n"]
    else:
        return "", case_code + [""]


def match_args_len_code(args=match_to_args_var):
    """Get the code that gets the length of the arguments of a pattern-matching function once,
    for the function's patterns to check (after match_funcdef_setup_code, which can change args)."""
    internal_assert(args == match_to_args_var, "the length of only match_to_args_var is match_to_args_len_var", args)
    return match_to_args_len_var + " = _coconut.len(" + args + ")"


# -----------------------------------------------------------------------------------------------------------------------
# MATCHER:
# -----------------------------------------------------------------------------------------------------------------------


def get_group_children(child_group):
    """Get the matchers in a child group of a matcher."""
    return child_group[1:] if isinstance(child_group[0], str) else child_group


def group_definite_names(child_group):
    """Get the names that a child group of a matcher always binds when it succeeds (those that all of its children bind)."""
    if get_group_children(child_group)[0].negated_match is not None:
        return set()
    child_names = [child.definite_names() for child in get_group_children(child_group) if not child.never_succeeds]
    if not child_names:
        return set()
    return set.intersection(*child_names)


assigned_in_expr_regex = lazy_regex(r"([^\W\d]\w*)\s*:=", re.U)
dotted_name_regex = lazy_regex(r"[^\W\d]\w*(\.[^\W\d]\w*)*\Z", re.U)

# just a name, or an attribute of one, in any parentheses
parens_name_regex = lazy_regex(r"\(*([^\W\d]\w*)((?:\.[^\W\d]\w*)*)\)*\Z", re.U)

# just a name, or an item of one
item_regex = lazy_regex(_item_regex_str + r"\Z", re.U)

# how many blocks deep a matcher can get before what has to come after everything before it goes in a child group instead
#  (Python only allows 100)
max_match_levels = 30
# matches a check of whether another one that's just of a name fails, as in 'not (not x)' or 'not (x is not y)'
double_not_regex = lazy_compile_regex(r"\Anot \((?:not (\w+)|(\w+ is) not( \w+))\)\Z", re.U)


class CaseFact(object):
    """Something about what a case of a match (or of a case def) is matched against that the case checks before anything
    else (and so before any of its own code that could change it): key identifies it across cases, def_expr computes it
    (before the case, which it can then be shared with later cases through), use_fmt is the check of the case (or
    something that it implies) in terms of it (as {fact}), implies is the key of a fact that this one implies, if the case
    checks that just before, stable is whether it can't change between cases (see Matcher.may_change_facts), and unknown is
    what it's shared as if it can't be computed, which use_fmt never accepts."""
    __slots__ = ("key", "def_expr", "use_fmt", "implies", "stable", "unknown")

    def __init__(self, key, def_expr, use_fmt="{fact}", implies=None, stable=False, unknown="False"):
        self.key = key
        self.def_expr = def_expr
        self.use_fmt = use_fmt
        self.implies = implies
        self.stable = stable
        self.unknown = unknown


def case_prefilters(matchers, get_fact_var):
    """Get what each of the given matchers, one for each case of a match (or of a case def) in order, checks first, as a
    (code defining the facts that it shares with later cases, condition) pair, or (None, None) for nothing, to check before
    running the case at all (see Matcher.leading_facts), so that what several cases check is only checked once when it means
    that they don't match. Only runtime code uses these (type checkers see no difference: the facts are only defined if not
    TYPE_CHECKING, and the condition is only checked if not TYPE_CHECKING, as in 'if TYPE_CHECKING or <condition>:'), so
    moving checks into them doesn't stop type checkers from narrowing anything.

    What a case does before its checks is quick, so a fact is only worth checking first if at least two cases check it (or three,
    if a guard can run between them), and only if it's about what's being matched (rather than about how many arguments a
    function got, which is only checked before the facts about its arguments to make them safe to check). The case doesn't
    check it again itself if it's about a class (see Matcher.skip_check), and if the guard of a case fails, which could have
    changed what the facts are, the case checks the ones that later cases still need again (see Matcher.facts_after_guards)."""
    # facts that aren't stable can only be shared between cases from one case that may change them to the next, and
    #  a fact can only be computed once what a case checks before it holds (as the argument of a function that it's
    #  about only exists once the function's arguments have been checked), so it's shared as unknown otherwise, and only
    #  with cases that check the same things before it
    def use_key(fact, i, j):
        return (
            None if fact.stable else runs[i],
            tuple((earlier_fact.key, earlier_fact.use_fmt) for earlier_fact in all_leading_facts[i][:j]),
            fact.key,
        )
    all_leading_facts = []
    runs = []
    run = 0
    users = {}
    for i, matcher in enumerate(matchers):
        all_leading_facts.append(matcher.leading_facts())
        runs.append(run)
        for j, fact in enumerate(all_leading_facts[i]):
            users.setdefault(use_key(fact, i, j), []).append(i)
        if matcher.may_change_facts(other_than_guards=True):
            run += 1

    prefilters = []
    fact_vars = {}
    # (the definition of each fact's variable, in order, with the last case that uses it)
    fact_defs = []
    for i, matcher in enumerate(matchers):
        defs = []
        cond = None
        # (what makes it safe to compute the next fact)
        earlier_cond = None
        for j, fact in enumerate(all_leading_facts[i]):
            fact_key = use_key(fact, i, j)
            fact_users = users[fact_key]
            if len(fact_users) < 2 or len(fact_users) == 2 and not fact.stable and any(other.guards for other in matchers[fact_users[0]:fact_users[1]]):
                # (what comes after it might not be safe to check without it)
                break
            if fact.key[0] == "arity":
                earlier_cond = fact.def_expr
                continue
            fact_var = fact_vars.get(fact_key)
            if fact_var is None:
                fact_var = fact_vars[fact_key] = get_fact_var()
                defs.append(
                    fact_var + " = "
                    + (fact.def_expr if earlier_cond is None else "(" + fact.def_expr + ") if " + earlier_cond + " else " + fact.unknown)
                    + "\n"
                )
                fact_defs.append((defs[-1], None if fact.stable else runs[i], fact_users[-1]))
            # (which implies all of the ones before it, since it's shared as unknown if they don't hold)
            cond = earlier_cond = fact.use_fmt.format(fact=fact_var)
            if fact.key[0] == "isinstance":
                matcher.skip_check(fact)
        if matcher.guards:
            matcher.facts_after_guards = [fact_def for fact_def, run, last_user in fact_defs if run == runs[i] and last_user > i]
        prefilters.append((None, None) if cond is None else (
            "if not TYPE_CHECKING:\n" + openindent + "".join(defs) + closeindent if defs else "",
            cond,
        ))
    return prefilters


class FieldsCall(object):
    """A call of _coconut_match_fields that a pattern which could be for a data type makes: loc is where what it's for is, item is the
    code for that, isinstance_check is the check that it's an instance of cls, fields is the variable for the result, code is that of the
    call, and num_pos, names, and gets_rest are how many positional patterns there are, the names of the others, and whether
    there's a starred one."""
    __slots__ = ("loc", "item", "isinstance_check", "fields", "code", "cls", "num_pos", "names", "gets_rest")

    def __init__(self, loc, item, isinstance_check, fields, code, cls, num_pos, names, gets_rest):
        self.loc = loc
        self.item = item
        self.isinstance_check = isinstance_check
        self.fields = fields
        self.code = code
        self.cls = cls
        self.num_pos = num_pos
        self.names = names
        self.gets_rest = gets_rest

    def implies(self, other):
        """Whether, if this gives what it's for itself, which means that it's an instance of just a data type that indexing gives the
        fields of, and that it has enough of them, and that none that are left out matter, then the other call for it would too."""
        if other.gets_rest:
            return other.num_pos <= self.num_pos
        return not self.gets_rest and (self.num_pos, self.names) == (other.num_pos, other.names)


def share_data_fields(matchers):
    """Have the given matchers, one for each case of a match (or of a case def) in order, only call _coconut_match_fields once for the same
    thing and data type where the other calls for it would surely give the same (see FieldsCall.implies), since checking that is much
    faster. Returns the code that has to come before all of them for that, if any."""
    first_calls = {}
    shared_vars = []
    # (if a guard fails, later cases still see what it, or the pattern that it's for, bound a name that the class is gotten through to)
    bound_names = set(name for matcher in matchers for name in matcher.all_names())
    for matcher in matchers:
        bound_names.update(name for guard in matcher.guards for name in assigned_in_expr_regex.findall(guard))
    for matcher in matchers:
        fields_replacements = []
        check_replacements = {}
        for call in matcher.fields_calls:
            if not dotted_name_regex.match(call.cls) or call.cls.split(".")[0] in bound_names or len(call.loc.paths) != 1:
                continue
            earlier_calls = first_calls.setdefault((call.loc.paths[0], call.cls), [])
            first = next((earlier for earlier in earlier_calls if earlier.implies(call)), None)
            if first is None:
                earlier_calls.append(call)
                continue
            if first.fields not in shared_vars:
                shared_vars.append(first.fields)
            fields_def = call.fields + " = " + call.code
            fields_replacements.append((fields_def, fields_def + " if TYPE_CHECKING or " + first.fields + " is not " + call.item + " else " + call.item))
            shared_check = "(not TYPE_CHECKING and " + first.fields + " is " + call.item + " or " + call.isinstance_check + ")"
            check_replacements[call.isinstance_check] = first.fields + " = ", shared_check
        if fields_replacements:
            matcher.replace_code(fields_replacements)
            for child in matcher.get_tree():
                for checks, defs in child.checkdefs:
                    for i, check in enumerate(checks):
                        first_def_start, shared_check = check_replacements.get(check, (None, None))
                        # (not the check for the first call itself, which another alternative of the same pattern can share)
                        if shared_check is not None and not any(def_item.startswith(first_def_start) for def_item in defs):
                            checks[i] = shared_check
    return "if not TYPE_CHECKING:\n" + openindent + " = ".join(shared_vars) + " = _coconut_sentinel\n" + closeindent if shared_vars else ""


# (the most cases that type_checking_declarations makes for one case of a case def whose patterns have alternatives)
max_declaration_alternatives = 16

# what to do instead of using something other than new names in a search pattern with multiple separators, which only finds the
#  first occurrence of each one (comparing names in a guard instead would miss matches, since guards don't restart the search)
search_one_at_a_time_hint = " (to try every place that could match, search for one separator at a time, as in '{example}')"


def get_search_one_at_a_time_hint(separators):
    """Get the end of the message for a search pattern with the given separators that has to be written as several."""
    return search_one_at_a_time_hint.format(
        example="[*_, x, *([*_, ==x, *_])]" if separators[0][0] == "elem_matches" else 'x + "," + (y + "," + x)',
    )


def type_checking_declarations(matchers, mark_case=None, unavailable=(), same_subject=False, default_names=(), default_item=None):
    """Get code that only type checkers see that declares the names that the type checking shadows (see
    Matcher.type_checking_shadow) of the given matchers (whose out() made them), the cases of one match (or case def), in
    order, or the one matcher of anything else, bind, by binding them with Python's match statement, before anything else
    binds them. This is for MyPy (with use_mypy_types; see Matcher.names_declaration): it gives an unannotated name the
    type of the first assignment it sees of it, which in Coconut's matching code is otherwise to _coconut_sentinel, which
    it sees as Any (as it then sees the name wherever it could have come from more than one assignment, which it doesn't
    merge for a name of type Any), rather than the types that the shadows narrow it to.

    The cases of a match (for which same_subject is passed) are declared by one match statement with all of their patterns,
    as the equivalent match in Python would be, so that each name gets the union of the types its captures get (or, as
    MyPy does there, an error if it was bound before to something incompatible), and the names that any matcher binds some
    other way, which could be anything, aren't declared at all (their patterns don't bind them). The cases of a case def
    match different arguments, which type checkers see as Any (as do the cases of a match whose shadows match anything
    else), so they're declared by matching _coconut_sentinel, which they also see as Any, against a sequence pattern of
    each case's patterns. If given, mark_case(code, i) marks the code for matchers[i] with its line number. Below Python
    3.10, or if none of the matchers' shadows bind any names, this is empty.

    If the cases of a match come before a last one that always matches, binding default_names to the whole of default_item, what the
    match matches, then that's declared as well, as mark_case(code, len(matchers)), since those names could otherwise not be bound to
    everything that that case might bind them to.

    What the shadow of a single matcher matches that's in unavailable (that its checks assign, and that type checkers
    can't see assigned before them) is replaced by _coconut_sentinel."""
    # (a call rather than _coconut_sentinel itself, since Pyright, which also sees these when compiling for both, would think
    #  that it's something that the patterns could match after that, and so that everything that's set to it is too)
    unknown_subject = "_coconut_sentinel()"

    if mark_case is None:
        def mark_case(code, i):
            return code

    # the names that some matcher binds other than with its shadow's captures, which aren't declared
    undeclared = set()
    for matcher in matchers:
        undeclared.update(name for name in matcher.all_names() if name not in matcher.type_checking_shadow_names)
        for _, _, _, _, _, lost_names in matcher.type_checking_shadow_info:
            undeclared.update(lost_names)

    def get_all_parts():
        """Get, for each matcher, (what it matches, what its match statement matches and what to set that to first or None, the
        definitions of its class_vars, its cases) for each match statement of its shadow that binds any names that are declared.
        (These get temporary variables of their own, rather than those of the shadow, since temporary variables are
        numbered in the order they first appear (see renumber_temp_vars_proc), and these come before Coconut's matching
        code, whose temporary variables are thus numbered as they would be without them.)"""
        all_parts = []
        for matcher in matchers:
            parts = []
            for tokens, bound_before, class_names, item, uses_copy, _ in matcher.type_checking_shadow_info:
                num_bound = len(bound_before)
                while True:
                    bound = bound_before[:]
                    class_vars = {}
                    class_var_defs = []
                    for cls in class_names:
                        class_vars[cls] = matcher.comp.get_temp_var("match_decl")
                        class_var_defs.append(class_vars[cls] + " = " + cls + "\n")
                    cases = matcher.python_cases(tokens, bound, class_vars, suppress=undeclared)
                    # (leaving out some of the names can make a pattern need a class that it didn't before)
                    if len(class_vars) == len(class_names):
                        break
                    class_names = class_names + [cls for cls in class_vars if cls not in class_names]
                if len(bound) > num_bound:
                    source = shadow_subject(tokens, item)
                    subject = matcher.comp.get_temp_var("match_decl") if uses_copy or source != item else item
                    parts.append((item, (subject, source), class_var_defs, [
                        (pattern, irrefutable, names, matcher.case_binds[i]) for i, (pattern, names, irrefutable, _) in enumerate(cases)
                    ]))
            all_parts.append(parts)
        return all_parts
    all_parts = get_all_parts()

    # MyPy reports the name that a mapping pattern binds with **rest as used before its definition if that's the first
    # time it sees it bound and it's bound again later (as all names here are), so those names aren't declared either
    rest_names = set(
        rest_match.group(1)
        for parts in all_parts
        for _, _, _, cases in parts
        for pattern, _, _, _ in cases
        for rest_match in mapping_rest_regex.finditer(pattern)
    )
    if rest_names:
        undeclared.update(rest_names)
        all_parts = get_all_parts()
    if not any(all_parts):
        return ""

    default_names = [name for name in default_names if name not in undeclared]
    if default_names and not (
        same_subject
        and all(len(parts) <= 1 for parts in all_parts)
        and all(item == default_item for parts in all_parts for item, _, _, _ in parts)
    ):
        # (what the other cases bind the names to is matched separately, so there's no one match statement to put this in)
        undeclared.update(default_names)
        default_names = []
        all_parts = get_all_parts()
        if not any(all_parts):
            return ""

    # names that cases whose patterns are for different things (see shadow_subject) bind can't be declared by one match statement
    if same_subject:
        source_of_names = dict((name, default_item) for name in default_names)
        shared_names = set()
        for parts in all_parts:
            for _, (_, source), _, cases in parts:
                for name in set(name for _, _, names, _ in cases for name in names):
                    if source_of_names.setdefault(name, source) != source:
                        shared_names.add(name)
        if shared_names:
            undeclared.update(shared_names)
            default_names = [name for name in default_names if name not in shared_names]
            all_parts = get_all_parts()
            if not any(all_parts):
                return ""
    default_cases = [[(" as ".join(default_names), True, default_names, "")]] if default_names else []

    def declaration_match(subject, cases_by_matcher):
        """Get a match statement that matches subject against the given cases, for each matcher, in order.
        (Python only allows a case that always matches as the last case, unless it has a guard, so the others get one, as do
        the ones before the last keyword pattern for an Expected, since MyPy would otherwise think that nothing gets there after a
        case for Expected(res).)"""
        last = (len(cases_by_matcher) - 1, len(cases_by_matcher[-1]) - 1)
        last_named = max([
            (i, j) for i, cases in enumerate(cases_by_matcher) for j, (pattern, _, _, _) in enumerate(cases) if named_field_prefix in pattern
        ] or [(-1, -1)])
        code = mark_case("match " + subject + ":\n", 0) + openindent
        for i, cases in enumerate(cases_by_matcher):
            case_code = ""
            for j, (pattern, irrefutable, _, binds) in enumerate(cases):
                guard = " if TYPE_CHECKING" if irrefutable and (i, j) != last or (i, j) < last_named else ""
                case_code += "case " + pattern + guard + ":\n" + openindent + (binds or "pass\n") + closeindent
            code += mark_case(case_code, i)
        return code + closeindent

    def class_var_defs_of(parts_list):
        """Get the definitions of the class_vars that the given parts need."""
        defs = []
        for parts in parts_list:
            for _, _, class_var_defs, _ in parts:
                defs.extend(class_var_def for class_var_def in class_var_defs if class_var_def not in defs)
        return "".join(defs)

    # one matcher (whose shadow's match statements bind different names)
    if len(matchers) == 1:
        code = ""
        for item, (subject, source), class_var_defs, cases in all_parts[0]:
            code += "".join(class_var_defs)
            if item.split("[", 1)[0] in unavailable:
                subject = unknown_subject
            elif subject != source:
                code += subject + " = " + source + "\n"
            code += declaration_match(subject, [cases] + default_cases)
        return mark_case(code, 0)

    used_parts = [(i, parts) for i, parts in enumerate(all_parts) if parts]
    items = set(item for _, parts in used_parts for item, _, _, _ in parts)
    prelude = class_var_defs_of(all_parts)

    # the cases of a match (which all match one thing, if their shadows match what the match does, which type checkers
    #  can see assigned before them, unlike what the checks of any of them assign)
    if (
        same_subject
        and len(items) == 1
        and all(len(parts) == 1 for _, parts in used_parts)
        and not any(list(items)[0].split("[", 1)[0] in matcher.names_assigned_by_checks() for matcher in matchers)
    ):
        # (usually, their patterns are also all for the same thing, so this is just one match statement)
        cases_by_source = OrderedDict()
        for i, ((_, (subject, source), _, cases),) in used_parts:
            _, cases_by_matcher = cases_by_source.setdefault(source, (subject, [[] for _ in range(len(matchers) + len(default_cases))]))
            cases_by_matcher[i] = cases
        if default_cases:
            _, cases_by_matcher = cases_by_source.setdefault(default_item, (default_item, [[] for _ in range(len(matchers) + 1)]))
            cases_by_matcher[-1:] = default_cases
        code = ""
        for source, (subject, cases_by_matcher) in cases_by_source.items():
            if subject != source:
                prelude += subject + " = " + source + "\n"
            while not cases_by_matcher[-1]:
                cases_by_matcher.pop()
            code += declaration_match(subject, cases_by_matcher)
        return mark_case(prelude, 0) + code

    # the cases of a case def (each of which matches its own arguments), or of a match whose shadows match anything else
    cases_by_matcher = [[] for _ in matchers]
    for i, parts in used_parts:
        num_alternatives = 1
        for _, _, _, cases in parts:
            num_alternatives *= len(cases)
        if num_alternatives > max_declaration_alternatives:
            # (none of them get declared rather than only some, which would make the others' captures errors)
            return ""
        combinations = [[]]
        for _, _, _, cases in parts:
            combinations = [combination + [case] for combination in combinations for case in cases]
        for combination in combinations:
            if len(combination) == 1:
                cases_by_matcher[i].append(combination[0])
            else:
                # (a sequence pattern never always matches)
                cases_by_matcher[i].append((
                    "[" + ", ".join(pattern for pattern, _, _, _ in combination) + "]",
                    False,
                    [name for _, _, names, _ in combination for name in names],
                    "".join(binds for _, _, _, binds in combination),
                ))
    while not cases_by_matcher[-1]:
        cases_by_matcher.pop()
    return mark_case(prelude, 0) + declaration_match(unknown_subject, cases_by_matcher)


class BoundNames(object):
    """The names that are bound by the time a child matcher's own checks run: those of its ancestors (whose checks
    all run before any of their children's) and those that the child groups before it always bind (since each
    child group only runs once the ones before it have matched)."""
    __slots__ = ("names", "parent_names", "earlier_child_groups")

    def __init__(self, names, parent_names, earlier_child_groups):
        self.names = names
        self.parent_names = parent_names
        self.earlier_child_groups = earlier_child_groups

    def __contains__(self, name):
        return (
            name in self.names
            or name in self.parent_names
            or any(name in group_definite_names(group) for group in self.earlier_child_groups)
        )


class Matcher(object):
    """Pattern-matching processor."""
    __slots__ = (
        "comp",
        "original",
        "loc",
        "check_var",
        "style",
        "position",
        "checkdefs",
        "names",
        "name_list",
        "default_defs",
        "default_funcs",
        "child_groups",
        "child_group_matches",
        "guards",
        "parent_names",
        "old_rule_conds",
        "hidden_from_type_checkers",
        "never_succeeds",
        "ends_outer_search",
        "search_depth",
        "in_starred_search",
        "whole_pattern",
        "whole_name_uses",
        "whole_pattern_names",
        "is_child",
        "top_level_matches",
        "or_branches",
        "match_cases",
        "mypy_hidden_names",
        "names_being_hidden",
        "names_hidden",
        "name_checks",
        "case_name_checks",
        "pattern_binds",
        "case_binds",
        "nested_items",
        "root_sequences",
        "type_checking_shadow_info",
        "type_checking_shadow_names",
        "names_declaration",
        "match_depth",
        "include_type_checking_shadow",
        "hidden_from_all_type_checkers",
        "could_match_text",
        "data_patterns_to_check",
        "view_funcs",
        "left_out_checks",
        "left_out_var",
        "left_out_used",
        "shares_subject",
        "type_checking_setup",
        "type_checking_decls",
        "escaping_temp_decls",
        "args_len_used",
        "kwargs_may_change",
        "kwargs_bound",
        "case_facts",
        "pure_defs",
        "fact_aliases",
        "fact_roots",
        "shared_items",
        "facts_after_guards",
        "runs_other_code",
        "parent",
        "used_code",
        "all_used_code",
        "assigned_names",
        "names_being_bound",
        "names_are_new",
        "outer_params",
        "outer_vars",
        "can_be_retried",
        "negated_match",
        "not_names",
        "not_outer_names",
        "substituted_names",
        "runs_user_code",
        "subject_check",
        "hides_guards",
        "param",
        "params",
        "param_ln_markers",
        "guard_ln_marker",
        "item_locations",
        "iterator_looks",
        "fields_calls",
        "is_search",
        "iterators_shared",
        "shared_iterators",
        "setup_code",
        "names_to_view",
        "names_to_finish",
        "is_def",
        "shown_endpoint",
    )
    matchers = {
        "dict": lambda self: self.match_dict,
        "sequence": lambda self: self.match_sequence,
        "implicit_tuple": lambda self: self.match_implicit_tuple,
        "lazy": lambda self: self.match_lazy,
        "lazy_star": lambda self: self.match_lazy_star,
        "iter": lambda self: self.match_iter,
        "string_sequence": lambda self: self.match_string_sequence,
        "star": lambda self: self.match_star,
        "const": lambda self: self.match_const,
        "is": lambda self: self.match_is,
        "in": lambda self: self.match_in,
        "var": lambda self: self.match_var,
        "set": lambda self: self.match_set,
        "data": lambda self: self.match_data,
        "class": lambda self: self.match_class,
        "data_or_class": lambda self: self.match_data_or_class,
        "anon_named_tuple": lambda self: self.match_anon_named_tuple,
        "paren": lambda self: self.match_paren,
        "as": lambda self: self.match_as,
        "and": lambda self: self.match_and,
        "or": lambda self: self.match_or,
        "view": lambda self: self.match_view,
        "infix": lambda self: self.match_infix,
        "isinstance_is": lambda self: self.match_isinstance_is,
        "not": lambda self: self.match_not,
    }
    valid_styles = (
        "coconut",
        "python",
        "coconut warn",
        "python warn",
        "coconut warn on strict",
        "python warn on strict",
    )

    def __init__(self, comp, original, loc, check_var, style=default_matcher_style, name_list=None, parent_names={}):
        """Creates the matcher."""
        self.comp = comp
        self.original = original
        self.loc = loc
        self.check_var = check_var
        internal_assert(style in self.valid_styles, "invalid Matcher style", style)
        self.style = style
        self.name_list = name_list
        self.position = 0
        self.checkdefs = []
        self.parent_names = parent_names
        self.names = OrderedDict()  # ensures deterministic ordering of name setting code
        self.guards = []
        self.child_groups = []
        # (for each child group, the defs that this matcher only has for the sake of it, and a list of make_child_match for
        #  everything that it matches, for matching that again inside of another child group; see match_in_children)
        self.child_group_matches = []
        self.old_rule_conds = []
        self.hidden_from_type_checkers = False
        # (set for a child matcher that only ever raises an error, so it doesn't count when working out what names
        #  its siblings always bind)
        self.never_succeeds = False
        # (set for a child matcher that searches for a separator inside of the search for the one before it, if that one has
        #  to end when this one fails; see handle_search)
        self.ends_outer_search = False
        # (how many searches this matcher is inside of, such that it can have to match again for each place that they find, and
        #  whether it's only inside of them because it's in their starred captures; see handle_search_pattern)
        self.search_depth = 0
        self.in_starred_search = False
        # (for the top-level matcher, everything it matches, and how many times that uses each name; see get_whole_name_uses)
        self.whole_name_uses = None
        self.whole_pattern = None
        self.whole_pattern_names = None
        self.is_child = False
        # (False if whoever uses this matcher shows type checkers type_checking_shadow_stmts itself)
        self.include_type_checking_shadow = True
        # (whether type checkers don't see any of the code of this matcher, so that none of it has to be for them)
        self.hidden_from_all_type_checkers = False
        # (whether type checkers might know that the type of what this matcher matches is a string, for text_check)
        self.could_match_text = True
        # (for the top matcher, the data type and number of patterns of each data pattern in it that has only positional patterns,
        #  other than those for a data type defined in the same file that they could match, for type checkers to check if they could
        #  if they don't see any of the code of this matcher)
        self.data_patterns_to_check = []
        # (for the top-level matcher, the code for the function of each view pattern)
        self.view_funcs = []
        # ({check that only fails if a data pattern can't match because of the fields that it leaves out: (the opposite of it, what
        #  MatchError needs to say so)}, and, if what's raised when this fails should say so but isn't a raise_stmt (see out), the
        #  variable to put that in, setting check_var to None, if one of those checks fails, and whether any of them does that)
        self.left_out_checks = {}
        self.left_out_var = None
        self.left_out_used = False
        # (whether what this matcher matches gets matched again after it, as by the later cases of a match or case def, so
        #  that its type checking shadow mustn't narrow it; see type_checking_shadow_stmts)
        self.shares_subject = False
        # (code that only type checkers see that has to run before this matcher's checks, as for the later cases of a match
        #  or case def, which undo what the earlier cases' checks narrowed what they all match to; see Compiler.match_cases_code)
        self.type_checking_setup = []
        # (declarations, which only type checkers see, of names that this matcher's checks define but that code outside the
        #  block of checks that defines them reads, which type checkers would otherwise see as possibly unbound, since they
        #  can't tell that that code only runs when the block did; see all_type_checking_decls)
        self.type_checking_decls = []
        # (the ones for the temporary variables that out() found that its checks define and the code after them reads)
        self.escaping_temp_decls = []
        self.top_level_matches = []
        # (the or patterns this matcher matched and the child group it matched their alternatives with, for
        #  type_checking_shadow_stmts, which needs to know which names each alternative binds)
        self.or_branches = []
        # (the MatchCases for the match that this is for a case of, if any, the names that that hides from MyPy for this, or None
        #  before it's needed, and, for can_bind, which of those are in a mypy_pattern, and which that has left out so far)
        self.match_cases = None
        self.mypy_hidden_names = None
        self.names_being_hidden = ()
        self.names_hidden = set()
        # (for python_cases: [(a name, a condition that what it's bound to passes, since it's bound to what a not pattern matches), ...],
        #  and, for each of the cases that it gives, the ones for the names that that binds)
        self.name_checks = []
        self.case_name_checks = []
        # (also for python_cases: {a name that Python's patterns can't bind to what Coconut's do: the code for what type checkers
        #  should see it bound to instead},
        #  and, for each of the cases that it gives, the code that binds the ones that that binds)
        self.pattern_binds = {}
        self.case_binds = []
        # (for nested_text_checks: what the pattern that python_pattern is making for it binds what gets matched against the sequence
        #  patterns in it to, if it's making one, and the ones that aren't inside of anything, which that doesn't do that for)
        self.nested_items = None
        self.root_sequences = ()
        # (for type_checking_declarations: for each match statement of the type checking shadow, (the tokens it matched, the
        #  names bound before it, the classes its patterns need class_vars for, what it matched, whether its match statement
        #  matches a copy of that, the names that an alternative can bind without its pattern binding them), and the names
        #  they bind)
        self.type_checking_shadow_info = []
        self.type_checking_shadow_names = []
        # (code that only type checkers see that goes in place of the declarations of the names this matcher binds, or None for
        #  this matcher to declare them itself; see type_checking_declarations)
        self.names_declaration = None
        self.match_depth = 0
        # (whether the function patterns that this matcher matches use match_to_args_len_var, which the function then has
        #  to define with match_args_len_code, and whether they can change match_to_kwargs_var, by taking keyword arguments out
        #  of it or by binding a pattern to it, which a case def then has to copy for them so that its other cases still see
        #  all the keyword arguments; see case_kwargs_code)
        self.args_len_used = False
        self.kwargs_may_change = False
        self.kwargs_bound = False
        # (what the checks that are case facts are, and which defs are just of names, for leading_facts, and what the
        #  names that are just other names for what's being matched, whose facts are case facts, are other names for)
        self.case_facts = {}
        self.pure_defs = set()
        self.fact_aliases = {}
        self.fact_roots = set()
        # (what more than one part of the pattern uses)
        self.shared_items = ()
        # (the definitions of the facts that have to be gotten again if the guards fail; see case_prefilters)
        self.facts_after_guards = ()
        # (for the top-level matcher, the functions that evaluate the defaults that it uses, and what to call each of them as; see
        #  get_default_func)
        self.default_defs = []
        self.default_funcs = {}
        # (whether this matcher runs code other than its checks of what's being matched, for may_change_facts)
        self.runs_other_code = False
        # (whether the names that this matcher binds are the variables of a pattern-matching function, which can't have been
        #  assigned before it, so that they don't have to be restored if it fails)
        self.names_are_new = False
        # (for the top-level matcher, what its code uses to get what names were before the match; see get_code_to_run: if it's for
        #  a comprehension's match function, that function's parameters for it, each as (parameter, the parameters of the lambda
        #  that's its default, what that returns), and otherwise the variable for each of the names that it's needed for)
        self.outer_params = None
        self.outer_vars = OrderedDict()
        # (what's known about what's being matched wherever it matched, if there's something to tell type checkers about it, and
        #  whether the guards need it, such that type checkers should only see them after it; see Compiler.get_match_narrowing)
        self.subject_check = None
        self.hides_guards = False
        # (whether something else gets tried if this matcher fails, which is for one of the alternatives of an or pattern or for
        #  one of the places that a search tries, so that it has to restore the names that it assigned itself)
        self.can_be_retried = False
        # (for a child matcher that has to not match for its parent to, the pattern that it matches; for any matcher in one, {each name that
        #  not pattern binds: the variable to use for it instead, since it can't be bound outside of that}, or None; for the top-level
        #  matcher, {where each not pattern starts: the names that are bound by what comes before it in the pattern}; {each name that
        #  the code of this matcher uses a variable in place of: (that variable, the position it can be used from)}; and whether this
        #  matcher runs any code that could raise an error for something that the patterns before it don't match)
        self.negated_match = None
        self.not_names = None
        self.not_outer_names = {}
        self.substituted_names = {}
        self.runs_user_code = False
        # (for assign_names_used_by: the matcher that this is a child of, the code that this matcher and its children use to
        #  check what's being matched, each with the position it's used at (or None if it's used by a child), the names that
        #  code uses that get assigned before it's run, each with the position that code can use it from, and the names that
        #  the as patterns being matched bind, which what's inside of them can't use yet)
        self.parent = None
        self.used_code = []
        # (for the top-level matcher, all of the code that it and its children use, each with the names that it uses what the
        #  pattern bound them to of)
        self.all_used_code = []
        self.assigned_names = {}
        self.names_being_bound = ()
        # (for the top-level matcher of a pattern-matching function, the index of the parameter that's being matched, {check or def:
        #  the index of the parameter that it's for}, and the line number markers, if any, for each parameter and the guard)
        self.param = None
        self.params = {}
        self.param_ln_markers = []
        self.guard_ln_marker = None
        # (where the variables that this matcher and its children use for parts of what's being matched got them from, and what looks
        #  at something that could be an iterator, for share_iterators, which has to be called on this and any other matchers for the
        #  same match before out(), or out() does it for just this one; whether this runs for each place that a search tries; and
        #  what share_iterators sets: the match's SharedIterators, if it has one, and the names for its view_code and finish_code)
        self.item_locations = {}
        self.iterator_looks = []
        # (also shared with its children: the FieldsCalls that they make, for share_data_fields)
        self.fields_calls = []
        self.is_search = False
        self.iterators_shared = False
        self.shared_iterators = None
        self.setup_code = None
        self.names_to_view = ()
        self.names_to_finish = ()
        # (whether this matches the parameters of a definition)
        self.is_def = False
        # (where what errors show of this ends, if it isn't the header of a statement)
        self.shown_endpoint = None
        self.increment()

    def add_fact_root(self, item):
        """Register item as something whose facts are case facts (see case_prefilters)."""
        self.fact_roots.add(item)

    def resolve_fact_item(self, item):
        """Get the case fact root that item is another name for, or None if there isn't one."""
        item = self.fact_aliases.get(item, item)
        return item if item in self.fact_roots else None

    def add_fact_check(self, check, fact):
        """Add check, which fact (a CaseFact, or None if it isn't one) is, as a check."""
        self.add_check(check)
        if fact is not None:
            self.case_facts[check] = fact

    def add_pure_def(self, def_item, alias_of=None):
        """Add def_item, which only defines a name as a name, or as something computed purely from the names of what's
        being matched (if alias_of, as alias_of, which then has the same case facts), as a def."""
        self.add_def(def_item)
        self.pure_defs.add(def_item)
        if alias_of is not None:
            self.fact_aliases[def_item.split(" = ", 1)[0]] = alias_of

    def leading_facts(self):
        """Get the case facts (see case_prefilters) that this matcher checks before running any other code (other than defs
        of names as other names), in order."""
        facts = []
        for checks, defs in self.checkdefs:
            for check in checks:
                fact = self.case_facts.get(check)
                if fact is None:
                    if is_type_checking_check(check):
                        continue
                    return facts
                if facts and fact.implies == facts[-1].key:
                    facts.pop()
                facts.append(fact)
            for def_item in defs:
                if def_item not in self.pure_defs:
                    return facts
        return facts

    def may_change_facts(self, other_than_guards=False):
        """Whether this matcher (or any of its children) might change any case facts that aren't stable (by consuming an
        iterator or running code that isn't a check of what's being matched, such as a guard (unless other_than_guards, which
        is only about its own) or a view pattern's function), which can then no longer be shared with later cases."""
        return self.runs_other_code or bool(self.guards) and not other_than_guards or any(child.may_change_facts() for child in self.iter_children())

    def skip_check(self, fact):
        """Don't do the check that the given one of leading_facts is at runtime, since the case's prefilter already does."""
        for checks, _ in self.checkdefs:
            for i, check in enumerate(checks):
                if self.case_facts.get(check) is fact:
                    checks[i] = type_checking_check(check)
                    return

    def make_child(self):
        """Get an unregistered child matcher object."""
        child = Matcher(
            self.comp,
            self.original,
            self.loc,
            self.check_var,
            self.style,
            self.name_list,
            # (the child groups made so far are the ones before the child's, which isn't added until all its children are made)
            BoundNames(self.names, self.parent_names, self.child_groups[:]),
        )
        child.is_child = True
        child.parent = self
        child.names_being_bound = self.names_being_bound
        child.names_are_new = self.names_are_new
        child.not_names = self.not_names
        child.search_depth = self.search_depth
        child.in_starred_search = self.in_starred_search
        # (python_cases, which only the top-level matcher uses, needs any or pattern that gets matched by a child)
        child.or_branches = self.or_branches
        child.item_locations = self.item_locations
        child.iterator_looks = self.iterator_looks
        child.fields_calls = self.fields_calls
        return child

    def all_names(self):
        """Get the names that this matcher or any of its children might bind (other than inside of a not pattern in it)."""
        names = list(self.names)
        for children in self.child_groups:
            if isinstance(children[0], str):
                children = children[1:]
            for child in children if children[0].negated_match is None else ():
                for name in child.all_names():
                    if name not in names:
                        names.append(name)
        return names

    def names_used_before_bound(self):
        """Get the names that this top-level matcher or any of its children might bind which code in the pattern uses for what
        they were before the match, in order."""
        all_names = self.all_names()
        used_names = set()
        for code, pattern_names in self.all_used_code:
            names = set(name for name in all_names if name not in pattern_names)
            if names.intersection(self.comp.names_used_by(code)):
                used_names |= Renamer(self.comp, names).get_outer_names(code)
        return [name for name in all_names if name in used_names]

    def find_early_uses(self, match, bound_names, later_names, early_uses):
        """Add what get_early_uses gets for the given match (or function argument) to early_uses, where bound_names is the set of the names
        that what comes before the match binds (in any alternative), to which this adds those that it binds, and later_names is a dict
        from the names that anything in the whole pattern binds to whether what binds them could go before the match."""
        if isinstance(match, str) or match is None:
            return

        def add_uses(code_pieces, own_names=()):
            """Add the early uses in the given code, which runs right before something that binds own_names."""
            for code in code_pieces:
                for name in self.comp.names_used_by([code]):
                    if name in later_names and name not in bound_names:
                        early_uses.append((code, name, later_names[name] and name not in own_names))

        default = ()
        if isinstance(match, tuple):
            match, default = match
        add_uses(default or ())
        if "dict" in match:
            for pair in match[0]:
                add_uses(self.get_used_code("dict", [[pair]])[0], get_all_match_names(pair[1]))
                self.find_early_uses(pair[1], bound_names, later_names, early_uses)
            bound_names.update(name for name in match[1:] if name is not None)
            return
        if "not" in match:
            # (what's in a not pattern can't bind anything outside of it)
            bound_names = set(bound_names)
            later_names = dict(dict((name, True) for name in get_all_match_names(match[1])), **later_names)
        as_names = match[1:] if "as" in match else ()
        if as_names:
            later_names = dict(later_names, **dict((name, False) for name in as_names))
        code_pieces = [code for flag in self.matchers if flag in match for code in self.get_used_code(flag, match)[0]]
        # (an infix check that uses names from its own pattern comes after it)
        comes_after = "infix" in match and self.infix_uses_own_names(match)
        if code_pieces and not comes_after:
            add_uses(code_pieces, get_all_match_names(match))
        if "var" in match:
            bound_names.add(match[0])
        for toks in match:
            self.find_early_uses(toks, bound_names, later_names, early_uses)
        bound_names.update(as_names)
        if comes_after:
            add_uses(code_pieces)

    def get_early_uses(self):
        """Get [(the code, the name that it uses, whether what binds the name could go before the code instead)] for each use in the
        whole pattern (or in the default of an argument) of a name that only something after it in the pattern binds, so that the name
        is what it was before the match there."""
        early_uses = []
        bound_names = set()
        later_names = dict((name, True) for name in self.get_whole_pattern_names())
        for match in self.whole_pattern:
            self.find_early_uses(match, bound_names, later_names, early_uses)
        # (what a search or an or pattern has to find can come after what's after it in the pattern)
        return [
            (code, name, can_move) for code, name, can_move in early_uses
            if not any(name in names and code in used_code for used_code, names in self.all_used_code)
        ]

    def names_to_restore(self, last=True):
        """Get the names that have to be restored if what this matcher is part of fails, which are those that it or any of its
        children might assign before then. last is whether this matcher is the last thing in it that has to match."""
        # (a matcher assigns its names once it matches)
        names = list(self.assigned_names) + ([] if last else [name for name in self.names if not name.startswith(reserved_prefix)])
        for i, children in enumerate(self.child_groups):
            # (this fails when what's inside of a not pattern matches)
            last_group = last and i == len(self.child_groups) - 1 and get_group_children(children)[0].negated_match is None
            for child in children:
                # (a child that can be retried restores its names itself if it fails)
                if not isinstance(child, str) and not (last_group and child.can_be_retried):
                    names += child.names_to_restore(last_group)
        return list(OrderedDict.fromkeys(names))

    def definite_names(self):
        """Get the names that this matcher always binds when it succeeds."""
        names = set(self.names)
        for children in self.child_groups:
            names.update(group_definite_names(children))
        return names

    def branches(self, num_branches, do_match):
        """Create num_branches child matchers, one of which must match for the parent match to succeed. do_match has to be a
        function that makes a given matcher match what they're about to match."""
        child_group = []
        for _ in range(num_branches):
            new_matcher = self.make_child()
            new_matcher.can_be_retried = num_branches > 1
            child_group.append(new_matcher)

        self.child_groups.append(child_group)
        self.child_group_matches.append(((), [self.make_child_match(do_match)]))
        return child_group

    def parameterized_branch(self, parameterization, do_match, setup_defs=()):
        """Create a pseudo-child-group parameterized by `for <parameterization>:`. See branches for do_match.
        setup_defs has to be any defs that this matcher only has for the sake of the child."""
        parameterized_child = self.make_child()
        parameterized_child.can_be_retried = parameterized_child.is_search = True
        self.child_groups.append((parameterization, parameterized_child))
        self.child_group_matches.append((setup_defs, [self.make_child_match(do_match)]))
        return parameterized_child

    def get_checks(self, position=None):
        """Gets the checks at the position."""
        if position is None:
            position = self.position
        return self.checkdefs[position][0]

    def set_checks(self, checks, position=None):
        """Sets the checks at the position."""
        if position is None:
            position = self.position
        self.checkdefs[position][0] = checks

    checks = property(get_checks, set_checks)

    def get_defs(self, position=None):
        """Gets the defs at the position."""
        if position is None:
            position = self.position
        return self.checkdefs[position][1]

    def set_defs(self, defs, position=None):
        """Sets the defs at the position."""
        if position is None:
            position = self.position
        self.checkdefs[position][1] = defs

    defs = property(get_defs, set_defs)

    def add_check(self, check_item):
        """Adds a check universally."""
        self.checks.append(check_item)
        self.add_param(check_item)

    def add_def(self, def_item):
        """Adds a def universally."""
        self.defs.append(def_item)
        self.add_param(def_item)

    def add_param(self, code):
        """Remember that the given check or def is for the parameter that's being matched."""
        if self.param is not None:
            self.params.setdefault(code, self.param)

    def mark_param_lines(self, code, param):
        """Mark the given code, which is for the given parameter, or None if it isn't for just one, with the lines that that's on."""
        ln_marker = None if param is None else self.param_ln_markers[param]
        return code if ln_marker is None else self.comp.mark_lines(code, ln_marker)

    @property
    def using_python_rules(self):
        """Whether the current style uses PEP 622 rules."""
        return self.style.startswith("python")

    def rule_conflict_warn(self, message, if_coconut=None, if_python=None, extra=None, only_strict=False):
        """Warns on conflicting style rules if callback was given."""
        if (
            self.style.endswith("warn") and (not only_strict or self.comp.strict)
            or self.style.endswith("strict") and self.comp.strict
        ):
            full_msg = message
            if if_python or if_coconut:
                full_msg += " (" + (if_python if self.using_python_rules else if_coconut) + ")"
            if extra:
                full_msg += " (" + extra + ")"
            if self.style.endswith("strict"):
                full_msg += " (" + self.comp.turn_off("strict") + " to dismiss)"
            dont_reuse_failures_over(self.original, self.loc)
            logger.warn_err(self.comp.make_err(CoconutSyntaxWarning, full_msg, self.original, self.loc))

    def add_guard(self, cond):
        """Adds cond as a guard."""
        self.guards.append(cond)

    def add_old_rule_check(self, item, allow_non_sequences=False):
        """Record that the checks just added only pass under Coconut's old, deprecated sequence matching rules (not Python's
        PEP 634 rules) when item is a string or, if allow_non_sequences, isn't a sequence. If the overall match then succeeds,
        a deprecation warning is issued at runtime."""
        old_rule_cond = "_coconut.isinstance(" + item + ", _coconut.str_like_types)"
        if allow_non_sequences:
            old_rule_cond = "(not _coconut.isinstance(" + item + ", _coconut.abc.Sequence) or " + old_rule_cond + ")"
        self.old_rule_conds.append("not (" + is_tuple_or_list_check(item) + ") and " + old_rule_cond)

    def iter_children(self):
        """Iterate over all child matchers."""
        for children in self.child_groups:
            if isinstance(children[0], str):
                _, child = children
                yield child
            else:
                for child in children:
                    yield child

    def iter_type_checked_children(self):
        """Iterate over the child matchers that type checkers see (all of them but those hidden_from_type_checkers in normal
        child groups, which out() hides from them)."""
        for children in self.child_groups:
            if isinstance(children[0], str):
                _, child = children
                yield child
            else:
                for child in children:
                    if not child.hidden_from_type_checkers:
                        yield child

    def get_unmatched(self, is_hidden=False):
        """Get what type checkers see what a pattern sets start out as, where is_hidden is whether they don't see everything that sets it.

        That's Never, so that it doesn't add anything to the types of what the pattern sets it to, except for MyPy, which gives a
        name the type of the first thing that it's assigned, and so has to see it as Any."""
        return "_coconut_sentinel" if is_hidden or self.comp.use_mypy_types else "_coconut.unmatched"

    def names_hidden_from_type_checkers(self):
        """Get the names that something that type checkers don't see might bind."""
        names = set()
        for child in self.iter_children():
            names.update(child.all_names() if child.hidden_from_type_checkers else child.names_hidden_from_type_checkers())
        return names

    def old_valued_names(self):
        """Get the names that this matcher doesn't always bind when it succeeds (since only some alternatives of an or pattern do)
        and that might already be bound to something else before it, which they can then still be after it. Type checkers see
        those as Any, since if they thought that they could only be what it binds them to, they could e.g. think that nothing
        after 'if name is None:' can be reached."""
        definite_names = self.definite_names()
        names = [name for name in self.all_names() if name not in definite_names]
        return self.comp.get_rebound_names(self.original, self.loc, names) if names and not self.comp.use_mypy_types else []

    def all_type_checking_decls(self, declared=None, hidden_names=()):
        """Get the type_checking_decls and escaping_temp_decls of this matcher and all its children that type checkers see,
        and declarations of the variables that store what their names get bound to, other than those of names in declared or
        declared before (which the top-level matcher makes before any of its checks, since a child's checks can be anywhere
        in them)."""
        if declared is None:
            declared = set()
        decls = []
        set_name_decls = [self.get_set_name_var(name) + " = " + self.get_unmatched(name in hidden_names) for name in self.names]
        for decl in set_name_decls + self.type_checking_decls + self.escaping_temp_decls:
            name = assigned_name_regex.match(decl).group(1)
            if name not in declared:
                declared.add(name)
                decls.append(decl)
        for child in self.iter_type_checked_children():
            decls.extend(child.all_type_checking_decls(declared, hidden_names))
        return decls

    def uses_old_rules(self):
        """Whether this matcher or any of its children might match using Coconut's old sequence matching rules."""
        # (what's inside of a not pattern gives the warning itself when it matches, since that's when the match changes)
        return bool(self.old_rule_conds) or any(
            child.uses_old_rules() for child in self.iter_children() if child.negated_match is None
        )

    def old_rules_warning(self):
        """Get code to issue a deprecation warning for a match that only succeeded due to Coconut's old sequence matching rules."""
        top_matcher = self.get_top_matcher()
        message = (
            "found deprecated non-Python pattern-matching behavior in '{line}':"
            " a string was matched by a sequence pattern or a non-sequence iterable was matched by a star or tuple pattern,"
            " which will no longer match in Coconut v4 for consistency with Python pattern-matching"
            " (use a lazy list pattern like '(| x, *xs |)' to match any iterable or a string pattern like 'a + \",\" + b' to match strings)"
        ).format(line=self.comp.get_shown_pattern(self.original, self.loc, is_def=top_matcher.is_def, endpoint=top_matcher.shown_endpoint))
        return "_coconut.warnings.warn(" + self.comp.wrap_str_of(message) + ", _coconut_CoconutWarning)"

    def set_position(self, position):
        """Sets the if-statement position."""
        if position < 0:
            position += len(self.checkdefs)
        while position >= len(self.checkdefs):
            self.checkdefs.append(([], []))
        self.position = position

    def increment(self, by=1):
        """Advances the if-statement position."""
        new_pos = self.position + by
        internal_assert(new_pos > 0, "invalid increment/decrement call to set pos to", new_pos)
        self.set_position(new_pos)

    def decrement(self, by=1):
        """Decrements the if-statement position."""
        self.increment(-by)

    @contextmanager
    def down_a_level(self, by=1):
        """Increment then decrement."""
        self.increment(by)
        try:
            yield
        finally:
            self.decrement(by)

    @contextmanager
    def down_to(self, pos):
        """Increment down to pos."""
        orig_pos = self.position
        self.set_position(max(orig_pos, pos))
        try:
            yield
        finally:
            self.set_position(orig_pos)

    @contextmanager
    def down_to_end(self):
        """Increment down until a new set of checkdefs is reached."""
        orig_pos = self.position
        self.set_position(len(self.checkdefs))
        try:
            yield
        finally:
            self.set_position(orig_pos)

    def get_temp_var(self):
        """Gets the next match_temp var."""
        return self.comp.get_temp_var("match_temp")  # (starts with match_temp_var)

    def get_set_name_var(self, name):
        """Gets the var that stores what a name matched until everything has matched."""
        # (which the names in a not pattern are already replaced by)
        return name if name.startswith(reserved_prefix) else match_set_name_var + "_" + name

    def get_bound_name(self, name):
        """Get what the given name in the pattern is in names, which is different for a name that's only bound inside of a not pattern."""
        return name if self.not_names is None else self.not_names.get(name, name)

    def add_default_expr(self, assign_to, default):
        """Add code that evaluates expr in the context of any names that have been matched so far
        and assigns the result to assign_to if assign_to is currently _coconut_sentinel."""
        self.runs_other_code = True
        default_expr, = default
        assign_prefix = assign_to + " = "
        # (including the definitions of any statement lambdas in the default)
        code = None if "const" in default else self.comp.reformat(assign_prefix + default_expr, ignore_errors=False)
        # (a literal doesn't need a function to evaluate it where the names in it are what they are outside of the function;
        #  type checkers don't see either of them, since they'd see what they give as one of the types of the argument, which
        #  would then only be allowed to be used as something of its type)
        if code is None or code.startswith(assign_prefix) and is_literal_code(code[len(assign_prefix):]):
            self.add_def(handle_indentation("""
if {hide}{assign_to} is _coconut_sentinel:
    {assign_to} = {default_expr}
            """.format(
                hide="not TYPE_CHECKING and " if code is not None else "",
                assign_to=assign_to,
                default_expr=default_expr,
            )))
        else:
            internal_assert("expr" in default, "invalid match default tokens", default)
            own_type_params = self.get_own_type_params()
            args = OrderedDict(
                (name, self.get_set_name_var(name) if name in self.names or name in self.parent_names else name)
                for name in self.comp.names_used_by(default)
                if name in self.names or name in self.parent_names or name in own_type_params
            )
            self.add_def(handle_indentation("""
if not TYPE_CHECKING and {assign_to} is _coconut_sentinel:
    {assign_to} = {default_func}({args})
            """).format(
                assign_to=assign_to,
                default_func=self.get_default_func(default_expr, tuple(args)),
                args=", ".join(args.values()),
            ))

    def get_own_type_params(self):
        """Get the type parameters of the function being compiled."""
        return self.comp.current_parsing_context("typevars", {}).get("own_type_params", ())

    def get_default_func(self, default_expr, names, in_pattern=False):
        """Get what to call with the values that the given names have been matched to so far to evaluate the given default, or
        code in the pattern if in_pattern (see Compiler.make_match_default)."""
        matcher = self.get_top_matcher()
        # (the same default can be needed in several children; see match_with_default)
        key = default_expr, names, in_pattern
        if key not in matcher.default_funcs:
            if matcher.outer_params is not None:
                default_func = self.comp.get_temp_var("match_outer")
                matcher.outer_params.append((default_func, names, default_expr))
            else:
                # (only the matcher for a data type has a name_list)
                default_def, default_func = self.comp.make_match_default(
                    self.original, self.loc, default_expr, names, in_data=matcher.name_list is not None, in_pattern=in_pattern,
                )
                matcher.default_defs.append(default_def)
            matcher.default_funcs[key] = default_func
        return matcher.default_funcs[key]

    def register_name(self, name):
        """Register a new name at the current position."""
        internal_assert(lambda: name not in self.parent_names and name not in self.names, "attempt to register duplicate name", name)
        self.names[name] = self.position
        if self.name_list is not None and name not in self.name_list and not name.startswith(reserved_prefix):
            self.name_list.append(name)

    def make_child_match(self, do_match):
        """Get what match_in_children needs to match something again: (do_match, all the names that are bound so far,
        names_being_bound, the parameter that it's for)."""
        return do_match, self.names_bound_so_far(), self.names_being_bound, self.get_top_matcher().param

    def names_bound_so_far(self):
        """Get the names that are bound by everything that has been matched so far, including in any not patterns that this is in."""
        names = []
        matcher = self
        while matcher is not None:
            if matcher.parent is None or matcher.negated_match is not None:
                names += matcher.all_names()
            matcher = matcher.parent
        return names

    def match_in_children(self, names, matches, do_match):
        """If any of the given names, which have to be the ones that something in the given matches or their defaults needs, are
        bound by one of this matcher's child groups, make its children match the matches by calling do_match on them, and return
        True.

        Child groups are for searches and or patterns, which have to go on to the next place or alternative if what uses the
        names they bind doesn't match, so that has to be inside of them. If multiple child groups bind the names, then all but
        the first of them also have to be inside of the first one, so that every combination of them gets tried. (Child groups
        only run after all of this matcher's own checks and defs, so what's being matched is always defined by then.)"""
        def binds_names(child_group):
            return any(name in child.all_names() for child in get_group_children(child_group) for name in names)
        if not any(binds_names(child_group) for child_group in self.child_groups):
            return False
        # (once it's in a child, everything else that it uses has to be too)
        names = list(names) + list(self.get_name_uses(matches))
        first_ind = next(i for i, child_group in enumerate(self.child_groups) if binds_names(child_group))

        # figure out which groups to move into the first one
        child_matches = [self.make_child_match(do_match)]
        moved_names = set(self.get_bound_name(name) for name in get_all_match_names(matches))
        moved_names.update(name for name in self.names_bound_so_far() if name in names)
        for i in reversed(range(first_ind + 1, len(self.child_groups))):
            group_children = get_group_children(self.child_groups[i])
            group_code_names = self.comp.names_used_by([
                code for child in group_children for used_code, _ in child.used_code for code in used_code
            ])
            _, names_before, _, _ = self.child_group_matches[i][1][0]
            if (
                binds_names(self.child_groups[i])
                # (what gets moved into the first one assigns names earlier than before, so any code in between that uses what
                #  they were before that has to come before it)
                or any(name in moved_names and name not in names_before for name in group_code_names)
            ):
                moved_names.update(name for child in group_children for name in child.all_names())
                moved_names.update(name for name in group_code_names if name in names_before)
                self.child_groups.pop(i)
                setup_defs, group_matches = self.child_group_matches.pop(i)
                child_matches = group_matches + child_matches
                for _, defs in self.checkdefs:
                    defs[:] = [def_item for def_item in defs if def_item not in setup_defs]
        self.child_group_matches[first_ind][1].extend(child_matches)

        # match them in the first one
        bound_names = self.names_bound_so_far()
        for child in get_group_children(self.child_groups[first_ind]):
            for do_child_match, names_before, names_being_bound, _ in child_matches:
                # (code that came before a name still can't use it)
                orig_names_being_bound = child.names_being_bound
                child.names_being_bound = names_being_bound + tuple(name for name in bound_names if name not in names_before)
                do_child_match(child)
                child.names_being_bound = orig_names_being_bound
        return True

    def match_in_child_group(self, matches, do_match):
        """Make a child group match the given matches by calling do_match on its children, since code in them has to come after
        a child group (see assign_names_used_by)."""
        if not self.match_in_children(self.get_name_uses(matches), matches, do_match):
            if (
                self.child_groups
                and len(get_group_children(self.child_groups[-1])) == 1
                and not isinstance(self.child_groups[-1][0], str)
                and self.child_groups[-1][0].negated_match is None
            ):
                # (nothing else makes groups of one branch, so it's from the last time that this was called)
                (only_child,), child_matches = self.child_groups[-1], self.child_group_matches[-1][1]
                child_matches.append(self.make_child_match(do_match))
            else:
                only_child, = self.branches(1, do_match)
            do_match(only_child)

    def get_name_uses(self, matches):
        """get_pattern_name_uses with each name as what it is in names (see get_bound_name)."""
        uses = self.get_pattern_name_uses(matches)
        return uses if not self.not_names else OrderedDict((self.get_bound_name(name), count) for name, count in uses.items())

    def get_pattern_name_uses(self, matches, only_code=False):
        """Get a dict of how many times the given matches (or function arguments) use each name, to bind it (unless only_code)
        or in code that could use what it's bound to. For an or pattern, only the alternative that uses it the most counts."""
        uses = OrderedDict()

        def add_uses(names, count=1):
            for name in names:
                if name != wildcard:
                    uses[name] = uses.get(name, 0) + count
        # (in reverse, since whether a default counts depends on what uses the argument after it)
        for match in reversed(matches):
            default = None
            if isinstance(match, tuple):
                match, default = match
            if match is None or isinstance(match, (str, int)):
                continue
            if "not" in match:
                # (the names that what comes before it binds are only checked in it, just as any code that uses them does)
                own_names = self.get_own_not_names(match)
                for name, count in self.get_pattern_name_uses([match[1]]).items():
                    if name not in own_names:
                        add_uses([name], count)
                continue
            for flag in self.matchers:
                if flag in match:
                    code, _ = self.get_used_code(flag, match)
                    for code_piece in code:
                        add_uses(self.comp.names_used_by([code_piece]))
                    break
            if "or" in match:
                alt_uses = [self.get_pattern_name_uses([alt_match], only_code) for alt_match in match]
                for name in OrderedDict.fromkeys(name for alt in alt_uses for name in alt):
                    add_uses([name], max(alt.get(name, 0) for alt in alt_uses))
            else:
                if only_code:
                    pass
                elif "var" in match:
                    add_uses(match)
                elif "as" in match or "dict" in match:
                    add_uses(match[1:])
                for name, count in self.get_pattern_name_uses(match, only_code).items():
                    add_uses([name], count)
            # (a default can only keep a function from matching if it's matched against something other than a new name)
            if default is not None and ("var" not in match or uses.get(match[0], 0) > 1):
                add_uses(self.comp.names_used_by(default))
        return uses

    def get_whole_name_uses(self):
        """Get get_name_uses for everything that the top-level matcher, or the not pattern that this is in, matches."""
        matcher = self
        while matcher.parent is not None:
            if matcher.negated_match is not None:
                return matcher.get_name_uses([matcher.negated_match])
            matcher = matcher.parent
        top_matcher = matcher
        if top_matcher.whole_name_uses is None:
            top_matcher.whole_name_uses = top_matcher.get_name_uses(top_matcher.whole_pattern)
        return top_matcher.whole_name_uses

    def set_whole_pattern(self, matches):
        """Set everything that this matcher, which has to be the top-level one, matches."""
        self.whole_pattern = matches
        not_patterns = []
        bound_names = []
        for match in matches:
            find_not_patterns(match, bound_names, not_patterns)
        for tokens, outer_names in not_patterns:
            self.not_outer_names[tokens[0]] = outer_names
        for tokens, _ in not_patterns:
            self.comp.check_not_pattern(self, self.original, tokens, self.get_own_not_names(tokens))
        if self.comp.strict:
            all_names = self.get_whole_pattern_names().union(*[get_all_match_names(tokens[1]) for tokens, _ in not_patterns])
            for token in iter_strings(matches):
                # (if the pattern binds x, ==x.y might not mean the same thing as x.y; see get_used_code)
                if isinstance(token, LocatedToken) and token.split(".", 1)[0] not in all_names:
                    self.comp.match_dotted_name_const_check(self.original, token)

    def get_definite_match_names(self, match, or_matches):
        """Get the names that the given match always binds, adding each or pattern in it with alternatives that don't bind a name
        that others do to the list that or_matches has for that name."""
        if isinstance(match, str) or match is None or "not" in match:
            return set()
        names = set()
        if "var" in match:
            names.add(match[0])
        elif "as" in match or "dict" in match:
            names.update(name for name in match[1:] if isinstance(name, str))
        child_names = [self.get_definite_match_names(toks, or_matches) for toks in match]
        if "or" not in match:
            return names.union(*child_names)
        for i, alternative in enumerate(match):
            try:
                irrefutable = is_any(pattern_coverage(alternative, self.comp.data_type_fields))
            except Unanalyzable:
                irrefutable = False
            if irrefutable:
                # (nothing gets to the alternatives after this one)
                child_names = child_names[:i + 1]
                break
        names = set.intersection(*child_names)
        for name in OrderedDict.fromkeys(get_all_match_names(match)):
            if name not in names:
                or_matches.setdefault(name, []).append(match)
        return names

    def get_unsure_names(self):
        """Get {each name that this matcher, which has to be the top-level one, might not bind when it succeeds: the or patterns that
        don't bind it in all of their alternatives}."""
        or_matches = OrderedDict()
        definite_names = set()
        for match in self.whole_pattern:
            if isinstance(match, tuple):
                match, _ = match
            definite_names |= self.get_definite_match_names(match, or_matches)
        if or_matches:
            # (which doesn't count alternatives that can never match)
            definite_names |= self.definite_names()
        return OrderedDict((name, matches) for name, matches in or_matches.items() if name not in definite_names)

    def get_whole_pattern_names(self):
        """Get all the names that what the top-level matcher matches might bind."""
        top_matcher = self.get_top_matcher()
        if top_matcher.whole_pattern_names is None:
            names = top_matcher.whole_pattern_names = set()
            for match in top_matcher.whole_pattern:
                if isinstance(match, tuple):
                    match, _ = match
                if match is not None:
                    names.update([match] if isinstance(match, str) else get_all_match_names(match))
        return top_matcher.whole_pattern_names

    def hides_outer_names(self):
        """Whether all the names that the pattern binds are variables of the function that matches it, which then can't use what
        they were before the match itself."""
        top_matcher = self.get_top_matcher()
        return top_matcher.names_are_new or top_matcher.outer_params is not None

    def get_code_to_run(self, code, is_outer=False):
        """Get what to run for the given piece of code in the pattern, once assign_names_used_by has assigned the names that it
        uses that have already been bound, such that every other name in it (or every name, if is_outer; see get_used_code) is
        what it was before the match."""
        bound_names = {} if is_outer else self.assigned_names
        if not is_outer and self.substituted_names:
            new_names = OrderedDict((name, self.substituted_names[name][0]) for name in self.comp.names_used_by([code]) if name in self.substituted_names)
            if new_names:
                name_match = parens_name_regex.match(code)
                if name_match and name_match.group(1) in new_names:
                    return new_names[name_match.group(1)] + name_match.group(2)
                if any(True for _ in self.comp.add_code_before_names_in(code)):
                    # (the code for e.g. a statement lambda goes before whatever statement uses it, so it needs a function to go in)
                    args = "(" + ", ".join(new_names.values()) + ")"
                    if self.hides_outer_names():
                        return self.get_default_func(code, tuple(new_names), in_pattern=True) + args
                    func_name = self.get_temp_var()
                    orig_position = self.position
                    self.set_position(orig_position - 1)
                    self.add_def("def " + func_name + "(" + ", ".join(new_names) + "):\n" + openindent + "return " + code + closeindent)
                    self.set_position(orig_position)
                    return func_name + args
                code = rename_in_expr(self.comp, code, new_names)
                bound_names = set(bound_names).union(new_names.values())
        if self.hides_outer_names():
            # (if it uses what any of the names were, a function outside of the one that matches the pattern has to run it)
            used_names = self.comp.names_used_by([code])
            outer_names = set(name for name in used_names if name in self.get_whole_pattern_names() and name not in bound_names)
            if outer_names and Renamer(self.comp, outer_names).get_outer_names(piece for piece, _ in self.comp.code_used_by([code])):
                own_type_params = self.get_own_type_params()
                args = tuple(OrderedDict.fromkeys(name for name in used_names if name in bound_names or name in own_type_params))
                return self.get_default_func(code, args, in_pattern=True) + "(" + ", ".join(args) + ")"
        elif is_outer:
            name, dot, attrs = code.partition(".")
            top_matcher = self.get_top_matcher()
            matcher = self
            while matcher is not None:
                # (the child groups of a parent that it already has run before the one that this matcher is in)
                if name in matcher.assigned_names or matcher is not self and any(name in child.all_names() for child in matcher.iter_children()):
                    if name not in top_matcher.outer_vars:
                        top_matcher.outer_vars[name] = self.get_temp_var()
                    # (see out)
                    unbound_err = "_coconut.NameError(" + self.comp.wrap_str_of("name '" + name + "' is not defined") + ")"
                    return "({outer_var} if {outer_var} is not _coconut_sentinel else _coconut_raise({unbound_err}))".format(
                        outer_var=top_matcher.outer_vars[name],
                        unbound_err=unbound_err,
                    ) + dot + attrs
                matcher = matcher.parent
        return code

    def get_top_matcher(self):
        """Get the top-level matcher that this matcher is or is a descendant of."""
        matcher = self
        while matcher.parent is not None:
            matcher = matcher.parent
        return matcher

    def match_var(self, tokens, item, bind_wildcard=False):
        """Matches a variable."""
        varname, = tokens
        if varname == wildcard and (not bind_wildcard or self.not_names is not None):
            return
        varname = self.get_bound_name(varname)
        # (what's inside of an as pattern can use a name that the as pattern binds if it binds it too)
        matcher = self
        while matcher is not None:
            # (and so can what comes after it, which a parent of this matcher might match)
            matcher.names_being_bound = tuple(name for name in matcher.names_being_bound if name != varname)
            matcher = matcher.parent
        set_name_var = self.get_set_name_var(varname)
        if varname in self.parent_names:
            # no need to increment if it's from the parent
            self.add_check(set_name_var + " == " + item)
            # (the matcher that sets set_name_var can be a child of an earlier child group, which type checkers can't tell
            #  always succeeded before this check runs)
            self.type_checking_decls.append(set_name_var + " = " + self.get_unmatched())
        elif varname in self.names:
            var_pos = self.names[varname]
            with self.down_to(var_pos):
                self.add_check(set_name_var + " == " + item)
        elif self.match_in_children([varname], [tokens], lambda child: child.match_var(tokens, item, bind_wildcard)):
            pass
        else:
            if not varname.startswith(reserved_prefix):
                self.iterator_looks.append(IteratorLook("name", self, self.locate(item), item, name=varname))
            set_name_def = set_name_var + " = " + item
            # (an argument of a function, or the arguments after some of them, is just taken out of its arguments)
            if is_simple_name(item) or item.startswith(match_to_args_var + "["):
                self.add_pure_def(set_name_def)
            else:
                self.add_def(set_name_def)
            with self.down_a_level():
                self.register_name(varname)

    def get_used_code(self, flag, tokens):
        """Get the code that matching the given tokens (not including any patterns in them) runs to check what's being
        matched. Returns (the code that can use the names that the patterns before it bind, the code that can't, since it's
        also valid in Python's patterns, where it uses what those names were before the match)."""
        if flag == "const" and "dotted_const" in tokens:
            return [], [tokens[0]]
        elif flag in ("const", "is", "in", "view"):
            return [tokens[0]], []
        elif flag == "infix":
            return [code for toks in tokens[1:] for code in toks], []
        elif flag == "isinstance_is":
            return tokens[1:], []
        elif flag in ("dict", "set"):
            items = [const for item in (tokens[0] if flag == "dict" else tokens[1]) for const in consts_in(item)]
            return (
                [item[0] for item in items if "dotted_const" not in item],
                [item[0] for item in items if "dotted_const" in item],
            )
        elif flag == "string_sequence":
            return [code for group in tokens if "f_string" in group for code in group], []
        elif flag in ("data", "class", "data_or_class"):
            return [], [tokens[0]]
        else:
            return [], []

    def assign_names_used_by(self, code, outer_code, calls=False, last_level=0):
        """Assign the names that the given code uses and that this pattern has already bound, since names are otherwise only
        assigned once everything has matched. outer_code is code that doesn't use them, and calls is whether something in the
        code is called on what's being matched. See get_used_code. Returns the position to run the code at, or None if it has to
        be run by a new child group. The code can also be run again up to last_level levels after that position."""
        position = self.position
        # code that might raise an error for what the patterns before it don't match has to come after everything they check
        only_names = not calls and all(self.is_literal_const(piece) or dotted_name_regex.match(piece) for piece in code)
        if not only_names:
            self.runs_user_code = True
            if self.child_groups or len(self.checkdefs) > max_match_levels:
                return None
            position = max(position, len(self.checkdefs) - 1)
        used_names = self.comp.names_used_by(code) if self.names or self.child_groups or self.parent is not None else ()
        used_names = [name for name in used_names if self.get_bound_name(name) not in self.names_being_bound]

        assign_at = {}
        for name in used_names:
            var = self.get_bound_name(name)
            if var != name or self.not_names is not None and only_names and (name in self.names or name in self.parent_names):
                # (a name that's only bound inside of a not pattern never gets assigned, nor does it have to be to just compare to a name)
                if var in self.names or var in self.parent_names:
                    self.substituted_names[name] = self.get_set_name_var(var), self.names.get(var, 1)
                elif any(var in child.all_names() for child in self.iter_children()):
                    return None
            elif name in self.names or name in self.parent_names:
                if name not in self.assigned_names:
                    # (a name that a parent binds is already bound when this matcher starts)
                    assign_at[name] = self.names.get(name, 1)
                    # (code before the name in the pattern uses what it was before the match)
                    for earlier_code, earlier_position in self.used_code:
                        if name in self.comp.names_used_by(earlier_code):
                            if earlier_position is None:
                                return None
                            assign_at[name] = max(assign_at[name], earlier_position + 1)
            # (the names that child groups bind are assigned when they match, which is after all of this matcher's checks)
            elif any(name in child.all_names() for child in self.iter_children()):
                return None

        for name in used_names:
            if name in assign_at:
                self.assigned_names[name] = assign_at[name]
                # (this comes after what sets the set name var, which is at the position before the name's)
                orig_position = self.position
                self.set_position(assign_at[name] - 1)
                self.add_def(name + " = " + self.get_set_name_var(name))
                self.set_position(orig_position)
            if name in self.assigned_names:
                position = max(position, self.assigned_names[name])
            elif name in self.substituted_names:
                position = max(position, self.substituted_names[name][1])

        if code or outer_code:
            self.used_code.append((code + outer_code, position + last_level))
            self.get_top_matcher().all_used_code += [(code, tuple(self.assigned_names) + tuple(self.substituted_names)), (outer_code, ())]
            parent = self.parent
            while parent is not None:
                parent.used_code.append((code + outer_code, None))
                parent = parent.parent
        return position

    def locate(self, item):
        """Get the ItemLocation of what the given code gets."""
        return locate_item(item, self.item_locations, self)

    def take_from(self, item, num, head_var=None, head_expr=None, rest_var=None, **look_kwargs):
        """Add code that takes the first num items from item (see TakeLook, which this passes everything on to)."""
        look = TakeLook(self, self.locate(item), item, num, head_var, head_expr, rest_var=rest_var, **look_kwargs)
        self.iterator_looks.append(look)
        if rest_var is not None:
            self.add_def(look.rest_def())
            self.item_locations[rest_var] = look.loc.get_view(rest_var, num, self, look)
        if head_var is not None:
            self.add_def(look.head_def())
            self.item_locations[head_var] = look.loc.get_items(0, self)

    def tee_expr(self, item):
        """Get code for something to use in place of the iterator item, which take_from made, that copy_expr can copy."""
        expr = "_coconut.itertools.tee(" + item + ", 1)[0]"
        self.locate(item).view_of.add_copy("tee", item, expr)
        return expr

    def copy_expr(self, item):
        """Get code for a copy of what's left of item, which tee_expr made."""
        expr = "_coconut.itertools.tee(" + item + ")[1]"
        loc = self.locate(item)
        loc.view_of.add_copy("copy", item, expr)
        self.item_locations[expr] = loc.get_view(expr, 0, self, loc.view_of)
        return expr

    def replace_code(self, replacements):
        """Make the given (old code, new code) replacements in the checks and defs of this matcher and all its children."""
        def replace(code):
            for old_code, new_code in replacements:
                code = code.replace(old_code, new_code)
            return code
        for checks, defs in self.checkdefs:
            defs[:] = [replace(def_item) for def_item in defs]
        self.params = dict((replace(code), param) for code, param in self.params.items())
        for child in self.iter_children():
            child.replace_code(replacements)

    def get_tree(self):
        """Get this matcher and all of its children, and all of theirs."""
        return [self] + [matcher for child in self.iter_children() for matcher in child.get_tree()]

    def add_iterable_check(self, item):
        """Check that item is iterable, before matching what it iterates over (which might consume it)."""
        self.runs_other_code = True
        fact_item = self.resolve_fact_item(item)
        for_mypy = self.comp.use_mypy_types
        self.add_fact_check(
            is_iterable_check(item, for_mypy),
            None if fact_item is None else CaseFact(key=("iter", fact_item), def_expr=is_iterable_check(fact_item, for_mypy)),
        )

    def match_all_in(self, matches, item):
        """Matches all matches to elements of item."""
        for i, match in enumerate(matches):
            self.match(match, item + "[" + str(i) + "]")

    def match_data_fields_in(self, pos_matches, star_match, fields, cls_name, item):
        """Matches pos_matches to the fields of item, an instance of the data type cls_name, and star_match, if it isn't None, to
        the rest of them, where fields is the tuple of them (which type checkers see as item)."""
        field_names = self.comp.data_type_fields.get(cls_name) or ()
        # (type checkers only know that what's past the start of a starred field is one of all of the fields, unless they see it
        #  as coming from the starred field; Pyright doesn't know what the first item in it is either)
        star_index = len(field_names) - 1 if field_names and field_names[-1].startswith("*") else None

        def field_expr(i, is_slice):
            """Get the code for the field at index i, or for all of the fields from it on."""
            expr = fields + "[" + str(i) + (":" if is_slice else "") + "]"
            if star_index is None or i < star_index + is_slice:
                return expr
            return "({item}.{name}[{index}] if TYPE_CHECKING else {expr})".format(
                item=item,
                name=field_names[-1][1:],
                index=str(i - star_index) + (":" if is_slice else ""),
                expr=expr,
            )

        for i, match in enumerate(pos_matches):
            self.match(match, field_expr(i, is_slice=False))
        if star_match is not None:
            self.match(star_match, field_expr(len(pos_matches), is_slice=True))

    def check_len_in(self, min_len, max_len, item):
        """Checks that the length of item is in range(min_len, max_len+1)."""
        check = len_check(min_len, max_len, "_coconut.len(" + item + ")")
        if check is not None:
            self.add_check(check)
        return check

    def match_function_toks(self, match_arg_toks, include_setup=True, first_arg=match_first_arg_var, ln_markers=()):
        """Match pattern-matching function tokens. See match_function for ln_markers."""
        pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = split_args_list(match_arg_toks, self.loc, check_star_sep=True)
        self.match_function(
            first_arg=first_arg,
            pos_only_match_args=pos_only_args,
            match_args=req_args + default_args,
            star_arg=star_arg,
            kwd_only_match_args=kwd_only_args,
            dubstar_arg=dubstar_arg,
            include_setup=include_setup,
            ln_markers=ln_markers,
        )

    def match_function(
        self,
        first_arg=match_first_arg_var,
        args=match_to_args_var,
        kwargs=match_to_kwargs_var,
        pos_only_match_args=(),
        match_args=(),
        star_arg=None,
        kwd_only_match_args=(),
        dubstar_arg=None,
        include_setup=True,
        ln_markers=(),
    ):
        """Matches a pattern-matching function. If its parameters are on several lines, ln_markers says which of them each is on."""
        self.names_are_new = self.is_def = True
        self.set_whole_pattern(list(pos_only_match_args) + list(match_args) + [star_arg] + list(kwd_only_match_args) + [dubstar_arg])
        # (the data types in the pattern are what their names mean outside of the function; see get_code_to_run)
        self.comp.current_parsing_context("scope")["param_names"] = self.get_whole_pattern_names()

        num_pos = len(pos_only_match_args) + len(match_args)
        num_star = int(star_arg is not None)
        num_params = num_pos + num_star + len(kwd_only_match_args) + int(dubstar_arg is not None)
        # (if they don't match up, there's something in them, like a lambda, that get_param_ln_markers can't split them around)
        self.param_ln_markers = ln_markers if len(ln_markers) == num_params else [None] * num_params

        if include_setup:
            self.setup_code = match_funcdef_setup_code(
                first_arg,
                args,
                annotated=self.comp.match_func_params_annotated(),
                first_has_default=any(isinstance(arg, tuple) for arg in (list(pos_only_match_args) + list(match_args))[:1]),
                in_function=self.comp.is_in_function(),
            )
            self.add_def(self.setup_code)

        with self.down_a_level() if include_setup else noop_context:

            kwd_only_names = [name for match, _ in kwd_only_match_args for name in get_match_names(match)]
            self.match_in_args_kwargs(pos_only_match_args, match_args, args, kwargs, allow_star_args=star_arg is not None, kwd_only_names=kwd_only_names)

            if star_arg is not None:
                self.param = num_pos
                self.match(star_arg, args + "[" + str(num_pos) + ":]")

            self.match_in_kwargs(kwd_only_match_args, kwargs, allow_others=dubstar_arg is not None, first_param=num_pos + num_star)

            # go down to end to ensure that all popping from kwargs has been done
            with self.down_to_end():
                if dubstar_arg is None:
                    self.add_check("not " + kwargs)
                else:
                    # (what the pattern binds kwargs to can be changed by a guard)
                    self.kwargs_bound = True
                    self.param = num_params - 1
                    self.match(dubstar_arg, kwargs)
                    self.param = None

        # (without the setup, whoever does the setup has to get the length too; see Compiler.case_funcdef_handle)
        if include_setup and self.args_len_used:
            self.add_def(match_args_len_code(args))

    def match_in_args_kwargs(self, pos_only_match_args, match_args, args, kwargs, allow_star_args=False, kwd_only_names=()):
        """Matches against args or kwargs."""
        def args_len():
            """Get the length of args (which the function gets once; see match_args_len_code)."""
            self.args_len_used = True
            return match_to_args_len_var

        # the names that each argument can be passed by (only the first of any arguments with the same name can be passed by it,
        #  or, since it can't be passed any other way, the first keyword-only one)
        all_names = []
        for i, arg in enumerate(pos_only_match_args + match_args):
            names = [] if i < len(pos_only_match_args) else get_match_names(arg[0] if isinstance(arg, tuple) else arg)
            all_names.append([name for name in names if not any(name in other_names for other_names in all_names + [kwd_only_names])])
        # how many arguments have to be passed positionally
        req_len = 0
        for i, arg in enumerate(pos_only_match_args + match_args):
            if not isinstance(arg, tuple) and not all_names[i]:
                req_len = i + 1
        arg_checks = []
        # go down a level to ensure we're after the length-checking we do later on
        with self.down_a_level():
            for i, arg in enumerate(pos_only_match_args + match_args):
                if isinstance(arg, tuple):
                    (match, default) = arg
                else:
                    match, default = arg, None
                names = all_names[i]
                self.param = i
                if default is None:
                    if i < req_len:
                        if names:
                            arg_checks.append(" and ".join('"' + name + '" not in ' + kwargs for name in names))
                        # (which is always there once the length of args has been checked)
                        self.add_fact_root(args + "[" + str(i) + "]")
                        self.match(match, args + "[" + str(i) + "]")
                    else:
                        self.kwargs_may_change = True
                        arg_checks.append(exactly_one_check([args_len() + " > " + str(i)] + ['"' + name + '" in ' + kwargs for name in names]))
                        tempvar = self.get_temp_var()
                        self.item_locations[tempvar] = self.locate_arg(kwargs, names, args, i)
                        self.add_pure_def(
                            tempvar + " = "
                            + args + "[" + str(i) + "] if " + args_len() + " > " + str(i) + " else "
                            + "".join(
                                kwargs + '.pop("' + name + '") if "' + name + '" in ' + kwargs + " else "
                                for name in names[:-1]
                            )
                            + kwargs + '.pop("' + names[-1] + '")'
                        )
                        with self.down_a_level():
                            self.match(match, tempvar)
                else:
                    if not names:
                        tempvar = self.get_temp_var()
                        self.item_locations[tempvar] = self.locate_arg(kwargs, names, args, i)
                        self.add_pure_def(tempvar + " = " + args + "[" + str(i) + "] if " + args_len() + " > " + str(i) + " else _coconut_sentinel")
                        self.match_with_default(match, tempvar, default)
                    else:
                        self.kwargs_may_change = True
                        arg_checks.append(at_most_one_check([args_len() + " > " + str(i)] + ['"' + name + '" in ' + kwargs for name in names]))
                        tempvar = self.get_temp_var()
                        self.item_locations[tempvar] = self.locate_arg(kwargs, names, args, i)
                        self.add_pure_def(
                            tempvar + " = "
                            + args + "[" + str(i) + "] if " + args_len() + " > " + str(i) + " else "
                            + "".join(
                                kwargs + '.pop("' + name + '") if "' + name + '" in ' + kwargs + " else "
                                for name in names
                            )
                            + "_coconut_sentinel"
                        )
                        self.match_with_default(match, tempvar, default)

        # checking which arguments were passed and how
        self.param = None
        num_args = len(pos_only_match_args) + len(match_args)
        max_len = None if allow_star_args else num_args
        check = check_len = len_check(req_len, max_len, args_len()) if req_len or max_len is not None else None
        if arg_checks:
            check = " and ".join("(" + arg_check + ")" for arg_check in ([check_len] if check_len is not None else []) + arg_checks)
            # (all of that holds, and so doesn't need to be checked, in the usual case, when all the arguments are positional)
            check = args_len() + (" >= " if allow_star_args else " == ") + str(num_args) + " and not " + kwargs + " or " + check
        if check is not None:
            # (the case fact is only the length, since that's all that makes it safe to check the arguments in args)
            self.add_fact_check(check, CaseFact(key=("arity", check_len), def_expr=check_len, stable=True) if check_len is not None else None)

    def locate_arg(self, kwargs, names, args=None, index=None):
        """Get the location of an argument that can be passed by any of the given names, or, if given, at the given index of args."""
        paths = [path + (("key", (False, name)),) for path in self.locate(kwargs).paths for name in names]
        if args is not None:
            paths += self.locate(args).get_item(index).paths
        return ItemLocation(paths)

    def match_with_default(self, match, item, default):
        """Match a function argument with a default value, where item is _coconut_sentinel if it wasn't passed."""
        # (a default that uses a name that a child binds can only be evaluated in that child)
        if self.child_groups and self.match_in_children(
            self.comp.names_used_by(default),
            [match],
            lambda child: child.match_with_child_default(match, item, default),
        ):
            return
        # go down to end to ensure we've matched as much as possible before evaluating the default
        with self.down_to_end():
            self.locate(item).has_default = True
            self.add_default_expr(item, default)
            with self.down_a_level():
                self.match(match, item)

    def match_with_child_default(self, match, item, default):
        """match_with_default for a child of the matcher that defined item."""
        # (each place that a search finds has its own default)
        child_item = self.get_temp_var()
        with self.down_to_end():
            self.item_locations[child_item] = self.locate(item)
            self.add_def(child_item + " = " + item)
            with self.down_a_level():
                self.match_with_default(match, child_item, default)

    def match_in_kwargs(self, match_args, kwargs, allow_others=False, first_param=0):
        """Matches against kwargs, where allow_others is whether there can be any left over, and first_param is the index of the
        parameter that the first of match_args is."""
        used_names = set()
        for i, (match, default) in enumerate(match_args):
            self.param = first_param + i
            match_names = get_match_names(match)
            if not match_names:
                raise CoconutDeferredSyntaxError("keyword-only pattern-matching function arguments must be named", self.loc)
            # (as in match_in_args_kwargs, only the first of any arguments with the same name can be passed by it)
            names = [name for name in match_names if name not in used_names]
            if not names:
                raise CoconutDeferredSyntaxError("duplicate keyword-only pattern-matching function argument '" + match_names[0] + "'", self.loc)
            used_names.update(names)
            self.kwargs_may_change = True
            if allow_others and len(names) > 1:
                self.add_check(at_most_one_check(['"' + name + '" in ' + kwargs for name in names]))
            tempvar = self.get_temp_var()
            self.item_locations[tempvar] = self.locate_arg(kwargs, names)
            self.add_pure_def(
                tempvar + " = "
                + "".join(
                    kwargs + '.pop("' + name + '") if "' + name + '" in ' + kwargs + " else "
                    for name in names
                )
                + "_coconut_sentinel"
            )
            if default is None:
                with self.down_a_level():
                    self.add_check(tempvar + " is not _coconut_sentinel")
                    self.match(match, tempvar)
            else:
                self.match_with_default(match, tempvar, default)
        self.param = None

    def match_dict(self, tokens, item):
        """Matches a dictionary."""
        with self.item_as_name(item) as item:
            self.match_dict_named(tokens, item)

    def match_dict_named(self, tokens, item):
        """Matches a dictionary, where item is a name."""
        if len(tokens) == 1:
            matches, rest = tokens[0], None
        else:
            matches, rest = tokens

        fact_item = self.resolve_fact_item(item)
        self.add_fact_check(
            is_mapping_check(item),
            None if fact_item is None else CaseFact(key=("map", fact_item), def_expr=is_mapping_check(fact_item)),
        )

        if rest is None:
            # self.rule_conflict_warn(
            #     "found pattern with new behavior in Coconut v2; dict patterns now allow the dictionary being matched against to contain extra keys",
            #     extra="use explicit '{..., **_}' or '{..., **{}}' syntax to resolve",
            #     only_strict=True,
            # )
            strict_len = not self.using_python_rules
        elif rest == "{}":
            strict_len = True
            rest = None
        else:
            strict_len = False

        if strict_len:
            self.add_check("_coconut.len(" + item + ") == " + str(len(matches)))

        seen_keys = {}
        for pair in matches:
            k = self.comp.reformat(const_code(pair[0]), ignore_errors=True, for_display=True)
            key = self.get_key_id(pair[0])
            if key in seen_keys:
                equal_msg = "" if seen_keys[key] == k else " (it's equal to '" + seen_keys[key] + "')"
                raise CoconutDeferredSyntaxError("duplicate key '" + k + "' in dictionary pattern" + equal_msg, self.loc)
            seen_keys[key] = k
        self.match_dict_pairs(matches, None if rest == wildcard else rest, [], item)

    def get_key_id(self, key):
        """Get something that's equal for any two keys of dictionary patterns that are the same."""
        if not isinstance(key, str):
            return tuple(self.get_key_id(item[0]) for item in key)
        # (literals are duplicates if they're equal, as in Python, except that, on Python 2, so are 'a' and b'a')
        if self.is_literal_const(key):
            value = self.literal_value(key)
            return isinstance(value, bytes), value
        return self.comp.reformat(key, ignore_errors=True, for_display=True)

    def match_dict_pairs(self, pairs, rest, matched_keys, item):
        """Matches the pairs of a dictionary pattern, each of whose keys can use the names that the ones before it bound, and
        then everything whose key isn't one of those in them or in matched_keys to the name rest, if it isn't None."""
        matched_keys = matched_keys[:]
        rest_position = self.position + 1
        for i, pair in enumerate(pairs):
            k, v = pair
            code, outer_code = self.get_used_code("dict", [[pair]])
            position = self.assign_names_used_by(code, outer_code)
            if position is None:
                left = [ParseResults(pairs[i:]), rest]

                def do_match(matcher):
                    matcher.match_dict_pairs(left[0], rest, matched_keys, item)
                self.match_in_child_group([self.make_match("dict", left if rest is not None else left[:1])], do_match)
                return
            k_is_literal = self.is_literal_item(pair)
            k = self.get_item_to_run(pair)
            loc = self.locate(item).get_part("key", self.get_key_id(pair[0]))
            with self.down_to(position):
                if rest is not None and not k_is_literal:
                    # (the key can use a name that gets assigned before rest is matched)
                    k_var = self.get_temp_var()
                    self.add_def(k_var + " = " + k)
                    k = k_var
                matched_keys.append(k)
                key_var = self.get_temp_var()
                self.item_locations[key_var] = loc
                self.add_def(key_var + " = " + item + ".get(" + k + ", _coconut.missing_item)")
                with self.down_a_level():
                    self.add_check(key_var + " is not _coconut.missing_item")
                    self.match(v, key_var)
            rest_position = max(rest_position, position + 1)

        if rest is not None:
            # (a generator expression has its own variables, and in a class body, it can only use the ones there in its first iterable)
            #  (and with no keys, it would have a set with nothing in it, which MyPy wants a type annotation for)
            rest_item = (
                "_coconut.dict((k, v) for items, keys in (("
                + item + ".items(), _coconut.set(" + tuple_str_of(matched_keys)
                + ")),) for k, v in items if k not in keys)"
            ) if matched_keys else "_coconut.dict(" + item + ".items())"
            with self.down_to(rest_position):
                self.match_var([rest], rest_item)

    def proc_sequence_match(self, tokens, iter_match=False):
        """Processes sequence match tokens."""
        seq_groups = []
        seq_type = None
        for group in tokens:
            if "capture" in group:
                group_type = "capture"
                if len(group) > 1:
                    raise CoconutDeferredSyntaxError("sequence/iterable patterns cannot contain multiple consecutive arbitrary-length captures", self.loc)
                group_contents = group[0]
            elif "literal" in group:
                group_type = "elem_matches"
                group_contents = []
                for seq_literal in group:
                    got_seq_type, matches = seq_literal
                    if not iter_match:
                        if seq_type is None:
                            seq_type = got_seq_type
                        elif got_seq_type != seq_type:
                            raise CoconutDeferredSyntaxError("list literals and tuple literals cannot be mixed in sequence patterns", self.loc)
                    group_contents.extend(matches)
            elif "elem" in group:
                group_type = "elem_matches"
                group_contents = group
            # must check for f_string before string, since a mixture will be tagged as both
            elif "f_string" in group:
                group_type = "f_string"
                # f strings are always unicode
                if seq_type is None:
                    seq_type = '"'
                elif seq_type != '"':
                    raise CoconutDeferredSyntaxError("string literals and byte literals cannot be mixed in string patterns", self.loc)
                for str_literal in group:
                    if str_literal.startswith("b"):
                        raise CoconutDeferredSyntaxError("string literals and byte literals cannot be mixed in string patterns", self.loc)
                if len(group) == 1:
                    str_item = group[0]
                else:
                    str_item = self.comp.string_atom_handle(self.original, self.loc, group, allow_silent_concat=True)
                str_item = self.get_code_to_run(str_item)
                group_contents = (str_item, "_coconut.len(" + str_item + ")")
            elif "string" in group:
                group_type = "string"
                for str_literal in group:
                    if str_literal.startswith("b"):
                        got_seq_type = 'b"'
                    else:
                        got_seq_type = '"'
                    if seq_type is None:
                        seq_type = got_seq_type
                    elif got_seq_type != seq_type:
                        raise CoconutDeferredSyntaxError("string literals and byte literals cannot be mixed in string patterns", self.loc)
                if len(group) == 1:
                    str_item = group[0]
                else:
                    str_item = self.comp.eval_now(" ".join(group))
                group_contents = (str_item, len(self.comp.literal_eval(str_item)))
            else:
                raise CoconutInternalException("invalid sequence match group", group)
            seq_groups.append((group_type, group_contents))
        return seq_type, seq_groups

    def sequence_len_range(self, seq_groups):
        """Get (the least, the most, or None for any number of) items that the given groups of a sequence pattern match."""
        min_len_int = 0
        min_len_strs = []
        bounded = True
        for gtype, gcontents in seq_groups:
            if gtype == "capture":
                bounded = False
            elif gtype == "elem_matches":
                min_len_int += len(gcontents)
            elif gtype == "f_string":
                str_item, str_len = gcontents
                min_len_strs.append(str_len)
            elif gtype == "string":
                str_item, str_len = gcontents
                min_len_int += str_len
            else:
                raise CoconutInternalException("invalid sequence match group type", gtype)
        min_len = add_int_and_strs(min_len_int, min_len_strs)
        return min_len, min_len if bounded else None

    def handle_sequence(self, seq_type, seq_groups, item, iter_match=False, seq_fact_item=None):
        """Handle a processed sequence match (where, if seq_fact_item is given, it's what item is another name for,
        which has just been checked to be a sequence)."""
        # length check
        if not iter_match:
            min_len, max_len = self.sequence_len_range(seq_groups)
            check = self.check_len_in(min_len, max_len, item)
            if check is not None and seq_fact_item is not None and isinstance(min_len, int):
                # (its length is shared as -1 when it isn't a sequence, which no check of its length accepts)
                self.case_facts[check] = CaseFact(
                    key=("seq_len", seq_fact_item),
                    def_expr="_coconut.len(" + seq_fact_item + ") if " + is_sequence_check(seq_fact_item) + " else -1",
                    use_fmt=("0 <= " if not min_len and max_len else "") + len_check(min_len, max_len, "{fact}"),
                    implies=("seq", seq_fact_item),
                    unknown="-1",
                )

        # match head
        start_ind_int = 0
        start_ind_strs = []
        iterable_var = None
        if seq_groups[0][0] == "elem_matches":
            _, matches = seq_groups.pop(0)
            if not iter_match:
                self.match_all_in(matches, item)
            elif matches:
                # (what's left doesn't matter if it's just matched to a wildcard)
                rest_name = self.get_only_capture_name(seq_groups)
                iterable_var = self.get_temp_var() if rest_name != wildcard else None
                head_var = self.get_temp_var()
                self.take_from(
                    item,
                    len(matches),
                    head_var,
                    "_coconut.tuple(_coconut.itertools.islice(" + (iterable_var or item) + ", " + str(len(matches)) + "))",
                    iterable_var,
                    rest_is_name=rest_name is not None,
                )
                with self.down_a_level():
                    # (_coconut_match_take can give more items than it has to)
                    self.add_check("_coconut.len(" + head_var + ") >= " + str(len(matches)))
                    self.match_all_in(matches, head_var)
            start_ind_int += len(matches)
        elif seq_groups[0][0] == "f_string":
            internal_assert(not iter_match, "cannot be both f string and iter match")
            _, (str_item, str_len) = seq_groups.pop(0)
            self.add_check(item + ".startswith(" + str_item + ")")
            start_ind_strs.append(str_len)
        elif seq_groups[0][0] == "string":
            internal_assert(not iter_match, "cannot be both string and iter match")
            _, (str_item, str_len) = seq_groups.pop(0)
            if str_len > 0:
                self.add_check(item + ".startswith(" + str_item + ")")
            start_ind_int += str_len
        if not seq_groups:
            return
        start_ind = add_int_and_strs(start_ind_int, start_ind_strs)

        # match tail
        late_tail = []
        last_ind_int = -1
        last_ind_strs = []
        if seq_groups[-1][0] == "elem_matches":
            internal_assert(not iter_match, "iter_match=True should not be passed for tail patterns")
            _, matches = seq_groups.pop()
            tail = [(match, item + "[-" + str(len(matches) - i) + "]") for i, match in enumerate(matches)]
            if self.order_matters(get_search_matches(seq_groups), matches):
                late_tail = tail
            else:
                for match, tail_item in tail:
                    self.match(match, tail_item)
            last_ind_int -= len(matches)
        elif seq_groups[-1][0] == "f_string":
            internal_assert(not iter_match, "cannot be both f string and iter match")
            _, (str_item, str_len) = seq_groups.pop()
            self.add_check(item + ".endswith(" + str_item + ")")
            last_ind_strs.append("-" + str_len)
        elif seq_groups[-1][0] == "string":
            internal_assert(not iter_match, "cannot be both string and iter match")
            _, (str_item, str_len) = seq_groups.pop()
            if str_len > 0:
                self.add_check(item + ".endswith(" + str_item + ")")
            last_ind_int -= str_len
        if not seq_groups:
            return
        last_ind = add_int_and_strs(last_ind_int, last_ind_strs)

        # (a wildcard doesn't need what it captures)
        if self.get_only_capture_name(seq_groups) == wildcard:
            return

        # we need to go down a level to ensure we're below 'match head' above
        with self.down_a_level():

            # extract middle
            cache_mid_item = False
            if iterable_var is None:

                # convert middle to proper sequence type if necessary (before slicing it, since sequences don't have to support slices)
                mid_item = item
                if seq_type == "[":
                    mid_item = "_coconut.list(" + mid_item + ")"
                    cache_mid_item = True
                elif seq_type == "(":
                    mid_item = "_coconut.tuple(" + mid_item + ")"
                    cache_mid_item = True
                elif seq_type in (None, '"', 'b"', "(|"):
                    # if we know mid_item is already the desired type, no conversion is needed
                    pass
                elif seq_type is False:
                    raise CoconutInternalException("attempted to convert with to_sequence when seq_type was marked as False", mid_item)
                else:
                    raise CoconutInternalException("invalid sequence match type", seq_type)

                # make middle by slicing item
                start_ind_str = "" if start_ind == 0 else str(start_ind)
                last_ind_str = "" if last_ind == -1 else str(last_ind + 1) if isinstance(last_ind, int) else last_ind + " + 1"
                if start_ind_str or last_ind_str:
                    mid_item += "[" + start_ind_str + ":" + last_ind_str + "]"
                    cache_mid_item = True

            else:
                mid_item = iterable_var

            # cache middle
            if cache_mid_item:
                cached_mid_item = self.get_temp_var()
                self.item_locations[cached_mid_item] = self.locate(item).get_items(start_ind if isinstance(start_ind, int) else None, self)
                self.add_def(cached_mid_item + " = " + mid_item)
                mid_item = cached_mid_item

            # we need to go down a level to ensure we're below 'cache middle' above
            with self.down_a_level():

                # handle single-capture middle
                if len(seq_groups) == 1:
                    gtype, match = seq_groups[0]
                    internal_assert(gtype == "capture", "invalid sequence match middle group", seq_groups)
                    self.match(match, mid_item)

                # handle search patterns
                else:
                    internal_assert(
                        len(seq_groups) >= 3 and [gtype == "capture" for gtype, _ in seq_groups] == [True, False] * (len(seq_groups) // 2) + [True],
                        "invalid sequence match middle groups",
                        seq_groups,
                    )
                    if iter_match and iterable_var is None:
                        # ensure we have an iterator to work with
                        iterable_var = self.get_temp_var()
                        self.take_from(mid_item, 0, rest_var=iterable_var)
                        mid_item = iterable_var
                    self.handle_search_pattern(seq_type, seq_groups, mid_item, iter_match)

        # match any tail that has to be matched after the middle
        for match, tail_item in late_tail:
            self.match(match, tail_item)

    def get_only_capture_name(self, seq_groups):
        """Get the name that everything in the given sequence groups is captured by, or None if there's any other pattern in them."""
        if len(seq_groups) != 1 or seq_groups[0][0] != "capture" or "var" not in seq_groups[0][1]:
            return None
        name, = seq_groups[0][1]
        return name

    def order_matters(self, first_matches, second_matches):
        """Whether any code in first_matches or second_matches uses any names that the other binds, such that first_matches have
        to be matched before second_matches (since code uses the names that are bound before it in the pattern)."""
        for code_matches, name_matches in ((first_matches, second_matches), (second_matches, first_matches)):
            code_names = self.get_pattern_name_uses(code_matches, only_code=True)
            if any(name in code_names for name in get_all_match_names(name_matches)):
                return True
        return False

    def handle_search_pattern(self, seq_type, seq_groups, item, iter_match=False):
        """Match item (which has to be an iterator if iter_match) against captures with separators in between them.

        If there's any way to split up item that lets the whole pattern match, it has to be found. So if there's anything that
        might not match the first place that a separator is at, all the others have to be tried too, which is fine for one search
        or for two that depend on each other, since that's at most quadratically many places to try, but it shouldn't be
        possible to write anything worse than that by accident."""
        captures = [capture for _, capture in seq_groups[::2]]
        separators = seq_groups[1::2]
        always_match = self.captures_always_match(captures, separators)
        if self.search_depth > 1 and not self.in_starred_search:
            raise CoconutDeferredSyntaxError(
                "found more than two search patterns that are inside of each other or depend on each other's names, which could take too long to match"
                " (use different names and match them against the other patterns afterward instead)",
                self.loc,
            )

        # (f-strings can't use anything that's bound after them, so they have to be evaluated before any children do the search)
        if not always_match:
            for i, (gtype, gcontents) in enumerate(seq_groups):
                if gtype == "f_string":
                    f_str_var = self.get_temp_var()
                    self.add_def(f_str_var + " = " + gcontents[0])
                    seq_groups = seq_groups[:i] + [("string", (f_str_var, "_coconut.len(" + f_str_var + ")"))] + seq_groups[i + 1:]
            separators = seq_groups[1::2]

        # (each time that a child does the search, it needs its own copy of the iterator, which only an itertools.tee iterator can
        #  give it)
        position = self.position
        tee_vars = []

        def do_match(matcher):
            if iter_match:
                if not tee_vars:
                    tee_vars.append(self.get_temp_var())
                    orig_position = self.position
                    self.set_position(position)
                    self.add_def(tee_vars[0] + " = " + self.tee_expr(item))
                    self.item_locations[tee_vars[0]] = self.locate(item)
                    self.set_position(orig_position)
                matcher.handle_copy_search_pattern(seq_type, seq_groups, tee_vars[0])
            else:
                matcher.handle_search_pattern(seq_type, seq_groups, item)

        matches = get_search_matches(seq_groups)
        if self.child_groups and self.match_in_children(self.get_name_uses(matches), matches, do_match):
            pass
        elif separators[0][0] == "elem_matches":
            self.handle_search(seq_type, captures, separators, item, do_match, iter_match=iter_match)
        else:
            internal_assert(not iter_match, "cannot be both string and iter match")
            self.handle_string_search(captures, separators, item, do_match, always_match)

    def handle_copy_search_pattern(self, seq_type, seq_groups, tee_item):
        """handle_search_pattern on a copy of the given itertools.tee iterator."""
        copy_var = self.get_temp_var()
        copy_expr = self.copy_expr(tee_item)
        self.add_def(copy_var + " = " + copy_expr)
        self.item_locations[copy_var] = self.locate(copy_expr)
        with self.down_a_level():
            self.handle_search_pattern(seq_type, seq_groups, copy_var, iter_match=True)

    def captures_always_match(self, captures, separators):
        """Get whether the given captures of a search pattern match no matter where its separators are found, such that finding
        the first occurrence of each separator after the one before it always finds a match if there is one.

        Raise an error if that's not the case and there are multiple separators, since then only that gets tried."""
        already_bound = BoundNames(self.names, self.parent_names, self.child_groups)
        whole_uses = self.get_whole_name_uses()

        always_match = True
        repeated_name = None
        for capture in captures:
            capture = strip_match_parens(capture)
            if "var" not in capture:
                always_match = False
                if len(separators) > 1:
                    raise CoconutDeferredSyntaxError(
                        "search patterns with multiple separators can only have names between their separators, not other patterns"
                        + get_search_one_at_a_time_hint(separators),
                        self.loc,
                    )
            elif capture[0] != wildcard and (self.get_bound_name(capture[0]) in already_bound or whole_uses.get(self.get_bound_name(capture[0]), 0) > 1):
                always_match = False
                repeated_name = repeated_name or capture[0]
        if len(separators) > 1:
            for sep_group in separators:
                sep_matches = get_search_matches([sep_group])
                sep_uses = self.get_name_uses(sep_matches)
                for name in get_all_match_names(sep_matches):
                    # (what a separator matches also can't depend on what's matched after it)
                    var = self.get_bound_name(name)
                    if var not in already_bound and whole_uses.get(var, 0) > sep_uses.get(var, 0):
                        repeated_name = repeated_name or name
            if repeated_name is not None:
                raise CoconutDeferredSyntaxError(
                    "found repeated name '" + repeated_name + "' in search pattern with multiple separators" + get_search_one_at_a_time_hint(separators),
                    self.loc,
                    # (the second use of the name)
                    r"(?<![\w.]){name}(?!\w)[^\n]*?(?<![\w.])({name})(?!\w)".format(name=re.escape(repeated_name)),
                )
        return always_match

    def match_search_captures(self, captures, capture_items, matcher):
        """Match captures of a search pattern that this matcher is matching against the given expressions, using matcher, which
        runs for each place that the search finds."""
        for capture, capture_item in zip(captures, capture_items):
            stripped_capture = strip_match_parens(capture)
            matcher.search_depth = self.search_depth + 1
            # (starred captures have always allowed searches in them, no matter how many they're inside of)
            matcher.in_starred_search = (self.in_starred_search or not self.search_depth) and "paren" not in capture
            if "paren" in capture and "var" not in stripped_capture:
                capture_var = matcher.get_temp_var()
                self.item_locations[capture_var] = matcher.locate(capture_item)
                matcher.add_def(capture_var + " = " + capture_item)
                with matcher.down_a_level():
                    matcher.match(stripped_capture, capture_var)
            else:
                # these are almost always var matches, so we don't bother to make new temp vars here
                matcher.match(stripped_capture, capture_item)
            matcher.in_starred_search = False

    def handle_string_search(self, captures, separators, item, do_match, always_match):
        """Match a string against captures with string separators in between them, which it finds at their first occurrences
        if the captures always match, or else, if there's only one, at its first occurrence where the captures match."""
        start_ind = ""
        capture_items = []
        for i, (sep_gtype, (str_item, str_len)) in enumerate(separators):
            internal_assert(sep_gtype in ("string", "f_string"), "invalid string search separator group type", sep_gtype)
            found_loc = self.get_temp_var()
            with self.down_a_level(by=i):
                self.add_def(found_loc + " = " + item + ".find(" + str_item + (", " + start_ind if start_ind else "") + ")")
            with self.down_a_level(by=i + 1):
                self.add_check(found_loc + " != -1")
            capture_items.append(item + "[" + start_ind + ":" + found_loc + "]")
            start_ind = found_loc + " + " + str(str_len)
        capture_items.append(item + "[" + start_ind + ":]")

        if always_match:
            with self.down_a_level(by=len(separators)):
                for capture, capture_item in zip(captures, capture_items):
                    self.match(strip_match_parens(capture), capture_item)
        else:
            # construct a parameterized child to try every occurrence (which can overlap each other)
            loc_var = self.get_temp_var()
            parameterized_child = self.parameterized_branch(
                "for {loc_var} in _coconut.range({found_loc}, {item}.rfind({str_item}) + 1)".format(
                    loc_var=loc_var,
                    found_loc=found_loc,
                    item=item,
                    str_item=str_item,
                ),
                do_match,
            )
            parameterized_child.add_check(item + ".startswith(" + str_item + ", " + loc_var + ")")
            capture_items = [
                item + "[:" + loc_var + "]",
                item + "[" + loc_var + " + " + str(str_len) + ":]",
            ]
            self.match_search_captures(captures, capture_items, parameterized_child)

    def handle_search(self, seq_type, captures, separators, item, do_match, iter_match=False):
        """Match item (which has to be an iterator if iter_match) against captures with separators in between them, by
        searching for each separator with a loop, inside of the loop for the one before it, starting from where that one ends.

        With only one separator, that finds its first occurrence where the captures match. With more than one, the captures
        always match (see captures_always_match), so what comes after the first occurrence of a separator also comes after any later
        one, and so the loops all end once an inner one doesn't find its separator."""
        copy_item = None
        setup_defs = []
        if iter_match:
            # if the last capture has to consume the iterator to see if it matches, it can only match against a copy of it,
            #  so that the search can go on if it doesn't
            last_capture = strip_match_parens(captures[-1])
            if "var" not in last_capture:
                copy_item = "{copy}"
            elif last_capture[0] != wildcard:
                last_name = self.get_bound_name(last_capture[0])
                if (
                    last_name in BoundNames(self.names, self.parent_names, self.child_groups)
                    or self.get_name_uses(captures + get_search_matches(separators))[last_name] > 1
                ):
                    # (it's only equal to the captures before the last one, which are lists, if it's one too)
                    copy_item = "_coconut.list({copy})"
                elif self.get_whole_name_uses().get(last_name, 0) > 1:
                    copy_item = "{copy}"
            if copy_item is not None:
                tee_var = self.get_temp_var()
                setup_defs.append(tee_var + " = " + self.tee_expr(item))
                self.item_locations[tee_var] = self.locate(item)
                self.add_def(setup_defs[-1])
                item = tee_var

        # (if there are multiple separators, the captures can't have any code or use names that anything else does)
        capture_first = len(separators) == 1 and self.order_matters(captures[:1], get_search_matches(separators))

        matcher = self
        start_ind = ""
        capture_items = []
        for sep_group in separators:
            internal_assert(sep_group[0] == "elem_matches", "invalid search separator group", sep_group)
            sep_len = len(sep_group[1])

            if iter_match:
                if sep_len == 0:
                    raise CoconutDeferredSyntaxError("found empty iterable search pattern", self.loc)

                # create a cache variable to store elements so far
                iter_cache_var = self.get_temp_var()
                self.item_locations[iter_cache_var] = self.locate(item).get_items(None, self)
                setup_defs.append(iter_cache_var + " = []")
                matcher.add_def(setup_defs[-1])

                # construct a parameterized child to perform the search
                iter_item_var = self.get_temp_var()
                parameterized_child = matcher.parameterized_branch("for " + iter_item_var + " in " + item, do_match, setup_defs)
                parameterized_child.add_def(iter_cache_var + ".append(" + iter_item_var + ")")
                parameterized_child.increment()
                parameterized_child.add_check("_coconut.len(" + iter_cache_var + ") >= " + str(sep_len))

                # get the items to search against
                capture_items.append(iter_cache_var + "[:-" + str(sep_len) + "]")
                searching_through = iter_cache_var + "[-" + str(sep_len) + ":]"

            else:
                # construct a parameterized child to perform the search
                seq_ind_var = self.get_temp_var()
                parameterized_child = matcher.parameterized_branch(
                    "for {seq_ind_var} in _coconut.range({start}_coconut.len({item}){end})".format(
                        seq_ind_var=seq_ind_var,
                        start=start_ind + ", " if start_ind else "",
                        item=item,
                        # (an empty separator can also be at the very end)
                        end="" if sep_len else " + 1",
                    ),
                    do_match,
                )

                # get the items to search against
                capture_items.append(item + "[" + start_ind + ":" + seq_ind_var + "]")
                start_ind = seq_ind_var + " + " + str(sep_len)
                searching_through = item + "[" + seq_ind_var + ":" + start_ind + "]"

            if matcher is not self:
                parameterized_child.ends_outer_search = True
            matcher = parameterized_child

            # match the separator in the child
            search_item = self.get_temp_var()
            # (with just one item at a time to look at, it's never the same one, unless another search goes through them again)
            self.item_locations[search_item] = self.locate(item).get_items(None, matcher, seen_once=sep_len == 1 and not self.search_depth)
            matcher.add_def(search_item + " = " + searching_through)
            matcher.increment()
            if capture_first:
                self.match_search_captures(captures[:1], capture_items, matcher)
                captures, capture_items = captures[1:], []
            matcher.handle_sequence(seq_type, [sep_group], search_item)
        if not iter_match:
            capture_items.append(item + "[" + start_ind + ":]")
        elif copy_item is not None:
            copy_expr = matcher.copy_expr(item)
            capture_items.append(copy_item.format(copy=copy_expr))
            if capture_items[-1] != copy_expr:
                self.item_locations[capture_items[-1]] = matcher.locate(copy_expr).get_items(0, matcher)
        else:
            capture_items.append(item)

        # match the captures in the innermost child
        self.match_search_captures(captures, capture_items, matcher)

    def match_sequence(self, tokens, item):
        """Matches an arbitrary sequence pattern."""
        internal_assert(len(tokens) >= 1, "invalid sequence match tokens", tokens)

        # extract groups
        seq_type, seq_groups = self.proc_sequence_match(tokens)

        # only patterns that index into what they match need what _coconut.match_items gives for it, which always has enough
        #  items to match them if it does; nothing else can see that, so it needs a name that's only used here
        if not any(
            match[0] != wildcard if "var" in match else True
            for gtype, gcontents in (seq_groups[0], seq_groups[-1]) if gtype == "elem_matches"
            for match in gcontents
        ):
            with self.item_as_name(item) as item:
                self.match_named_sequence(seq_type, seq_groups, item, is_sequence_check(item))
        else:
            if item in self.shared_items:
                # (so that type checkers also know what it is for whatever else uses it)
                self.add_check(type_checking_check(is_sequence_check(item)))
                min_len, max_len = self.sequence_len_range(seq_groups)
                if isinstance(min_len, int):
                    self.add_check(type_checking_check(len_check(min_len, max_len, "_coconut.len(" + item + ")")))
            with self.item_as_new_name(item) as items:
                if self.comp.target_info >= (3, 8):
                    check = is_sequence_check(items, get_items=True)
                else:
                    with self.down_a_level(-1):
                        self.add_pure_def(handle_indentation("""
if not ({is_tuple_or_list} or TYPE_CHECKING):
    {items} = _coconut.match_items({items})
                        """).format(
                            is_tuple_or_list=is_tuple_or_list_check(items),
                            items=items,
                        ))
                    check = type_checking_check(is_sequence_check(items))
                self.match_named_sequence(seq_type, seq_groups, items, check)

    def match_named_sequence(self, seq_type, seq_groups, item, check):
        """Matches a processed sequence pattern, where item is a name, and check is the check that it's a sequence."""
        # abc check
        fact_item = self.resolve_fact_item(item)
        self.add_fact_check(check, None if fact_item is None else CaseFact(key=("seq", fact_item), def_expr=is_sequence_check(fact_item)))
        # TODO: in Coconut v4, switch to PEP 634 rules and don't match strings here
        self.add_old_rule_check(item)

        # match sequence
        self.handle_sequence(seq_type, seq_groups, item, seq_fact_item=fact_item)

    def match_lazy(self, tokens, item):
        """Matches lazy lists."""
        (seq_type, matches), = tokens
        internal_assert(seq_type == "(|", "invalid lazy list match tokens", tokens)

        with self.narrowed_item(item) as item:
            # abc check
            self.add_iterable_check(item)

            # match sequence
            temp_item_var = self.get_temp_var()
            self.take_items_from(item, temp_item_var, "tuple", len(matches))
            with self.down_a_level():
                self.handle_sequence(False, [["elem_matches", matches]], temp_item_var)

    def take_items_from(self, item, var, seq_type, match_len=None, deprecated=False, reads_items=False):
        """Assign var to a tuple or list (whichever seq_type is) of the items of an iterable, without, if it's only matched if there
        are match_len of them, going through more of it (which could be infinite) than it takes to see whether there are. If
        reads_items, nothing keeps what's in var, so that doesn't have to be a copy."""
        items = item
        if match_len is not None:
            # (checking for tuples and lists makes matching them about twice as fast)
            items += " if " + is_tuple_or_list_check(item) + " else _coconut.itertools.islice(" + item + ", " + str(match_len + 1) + ")"
        self.take_from(
            item,
            None if match_len is None else match_len + 1,
            var,
            "_coconut." + seq_type + "(" + items + ")",
            as_list=seq_type == "list",
            deprecated=deprecated,
            reads_head=reads_items,
        )

    def match_implicit_tuple(self, tokens, item):
        """Matches an implicit tuple."""
        with self.item_as_name(item) as item:
            self.match_implicit_tuple_named(tokens, item)

    def match_implicit_tuple_named(self, tokens, item):
        """Matches an implicit tuple, where item is a name."""
        internal_assert(len(tokens) >= 1, "invalid implicit tuple tokens", tokens)

        # abc check
        self.add_iterable_check(item)
        # TODO: in Coconut v4, switch to PEP 634 rules and only match non-string sequences here
        self.add_old_rule_check(item, allow_non_sequences=True)

        # match sequence
        temp_item_var = self.get_temp_var()
        self.take_items_from(item, temp_item_var, "tuple", deprecated=True)
        with self.down_a_level():
            self.handle_sequence(False, [["elem_matches", tokens]], temp_item_var)

    def match_star(self, tokens, item):
        """Matches starred assignment."""
        internal_assert(len(tokens) >= 1, "invalid star match tokens", tokens)

        with self.narrowed_item(item) as item:
            # abc check
            self.add_iterable_check(item)
            # TODO: in Coconut v4, switch to PEP 634 rules and only match non-string sequences here
            self.add_old_rule_check(item, allow_non_sequences=True)

            self.handle_star_sequence(tokens, item, deprecated=True)

    def match_lazy_star(self, tokens, item):
        """Matches starred lazy list patterns."""
        internal_assert(len(tokens) >= 1, "invalid lazy star match tokens", tokens)

        with self.narrowed_item(item) as item:
            # abc check
            self.add_iterable_check(item)

            self.handle_star_sequence(tokens, item)

    def handle_star_sequence(self, tokens, item, deprecated=False):
        """Match the contents of a starred pattern against any iterable."""
        # extract groups
        _, seq_groups = self.proc_sequence_match(tokens)

        # match sequence
        temp_item_var = self.get_temp_var()
        # (the starred pattern gets a slice of the items, unless it gets all of them; searches are slow either way)
        reads_items = (
            len(seq_groups) > 1 and sum(gtype == "capture" for gtype, _ in seq_groups) == 1
            # (getting anything else twice could run other code)
            and (is_simple_name(item) or self.resolve_fact_item(item) is not None)
        )
        self.take_items_from(item, temp_item_var, "list", deprecated=deprecated, reads_items=reads_items)
        with self.down_a_level():
            self.handle_sequence(None, seq_groups, temp_item_var)

    def match_string_sequence(self, tokens, item):
        """Match string sequence patterns."""
        seq_type, seq_groups = self.proc_sequence_match(tokens)

        with self.narrowed_item(item) as item:
            # type check
            if seq_type == '"':
                self.add_check("_coconut.isinstance(" + item + ", _coconut.str)")
            elif seq_type == 'b"':
                self.add_check("_coconut.isinstance(" + item + ", _coconut.bytes)")
            else:
                raise CoconutInternalException("invalid string match type", seq_type)

            # match sequence
            self.handle_sequence(seq_type, seq_groups, item)

    def match_iter(self, tokens, item):
        """Matches a chain."""
        internal_assert(len(tokens) >= 1, "invalid iterable match tokens", tokens)

        with self.narrowed_item(item) as item:
            # abc check
            self.add_iterable_check(item)

            # match iterable
            _, seq_groups = self.proc_sequence_match(tokens, iter_match=True)
            if seq_groups[-1][0] == "elem_matches":  # tail pattern
                temp_item_var = self.get_temp_var()
                self.take_items_from(item, temp_item_var, "tuple", len(seq_groups[0][1]) if len(seq_groups) == 1 else None)
                with self.down_a_level():
                    self.handle_sequence(None, seq_groups, temp_item_var)
            else:
                self.handle_sequence(None, seq_groups, item, iter_match=True)

    def match_const(self, tokens, item):
        """Matches an equality check."""
        match, = tokens
        self.add_check(item + " == " + self.get_code_to_run(match, is_outer="dotted_const" in tokens))

    def match_is(self, tokens, item):
        """Matches an identity check."""
        match, = tokens
        self.add_check(item + " is " + self.get_code_to_run(match))

    def match_in(self, tokens, item):
        """Matches a containment check."""
        match, = tokens
        self.add_check(item + " in " + self.get_code_to_run(match))

    def is_literal_const(self, const):
        """Whether the given match constant is just a literal."""
        if const in ("None", "True", "False") or python_number_pattern_regex.match(const):
            return True
        str_match = python_str_pattern_regex.match(const)
        return bool(str_match) and self.comp.get_ref(None, str_match.group(2))[0] == "str"

    def literal_value(self, const):
        """Get the value of the given match constant, which has to be a literal."""
        # (Python 2 can't evaluate numbers with underscores in them)
        return self.comp.literal_eval(const.replace("_", "") if python_number_pattern_regex.match(const) else const)

    def is_literal_item(self, item):
        """Whether the given key (with its value) of a dictionary pattern or item of a set pattern is just a literal."""
        return all(self.is_literal_const(const[0]) for const in consts_in(item))

    def get_item_to_run(self, item):
        """Get what to run (see get_code_to_run) for the given key (with its value) of a dictionary pattern or item of a set pattern."""
        if isinstance(item[0], str):
            return self.get_code_to_run(item[0], is_outer="dotted_const" in item)
        return tuple_str_of([self.get_item_to_run(sub_item) for sub_item in item[0]])

    def literal_item_value(self, item):
        """Get the value of the given item of a set pattern, which has to be a literal."""
        return self.literal_value(item[0]) if isinstance(item[0], str) else tuple(self.literal_item_value(sub_item) for sub_item in item[0])

    def might_be_equal(self, items):
        """Whether any of the given items of a set pattern might be equal to each other, which only different literals can't be."""
        if len(items) <= 1:
            return False
        if not all(self.is_literal_item(item) for item in items):
            return True
        return len(set(self.literal_item_value(item) for item in items)) < len(items)

    def match_set(self, tokens, item):
        """Matches a set."""
        if len(tokens) == 2:
            letter_toks, match = tokens
            star = None
        else:
            letter_toks, match, star = tokens

        if letter_toks:
            letter, = letter_toks
        else:
            letter = "s"

        # process *() or *_
        if star is None:
            self.rule_conflict_warn(
                "found pattern with new behavior in Coconut v3; set patterns now allow the set being matched against to contain extra items",
                extra="use '{..., *_}' to allow extra items, or '{..., *()}' not to",
                only_strict=True,
            )
            strict_len = not self.using_python_rules
        elif star == wildcard:
            strict_len = False
        else:
            internal_assert(star in ("()", "f{}"), "invalid set match tokens", tokens)
            strict_len = True

        # handle set letter
        if star == "f{}" or letter == "f" and not match and star is None:
            # (pointing at the f{}, if it can be found)
            letter_match = re.compile(r"(?<![\w.])f\{\s*\}").search(self.original, self.loc)
            self.comp.strict_err_or_warn(
                "'f{}' as an empty frozenset pattern is deprecated, since f{k: v} is a frozendict (use 'fs{}' instead)",
                self.original,
                self.loc if letter_match is None else letter_match.start(),
                noqa_able=True,
                suggestion=("f{}", "fs{}"),
                endpoint=None if letter_match is None else letter_match.end(),
            )
        with self.narrowed_item(item) as item:
            if letter == "s":
                self.add_check("_coconut.isinstance(" + item + ", _coconut.abc.Set)")
            elif letter in ("f", "fs"):
                self.add_check("_coconut.isinstance(" + item + ", _coconut.frozenset)")
            elif letter == "m":
                self.add_check("_coconut.isinstance(" + item + ", _coconut.collections.Counter)")
            else:
                raise CoconutInternalException("invalid set match letter", letter)

            # match set contents
            items = match
            match = [self.get_item_to_run(item_toks) for item_toks in items]
            if letter == "m":
                self.add_check("_coconut_multiset(" + tuple_str_of(match) + ") " + ("== " if strict_len else "<= ") + item)
            else:
                if strict_len and self.might_be_equal(items):
                    # (so how many of them there are might not be the length to check for)
                    self.add_check(item + " == _coconut.set(" + tuple_str_of(match) + ")")
                else:
                    if strict_len:
                        self.add_check("_coconut.len(" + item + ") == " + str(len(match)))
                    for const in match:
                        self.add_check(const + " in " + item)

    def split_data_or_class_matches(self, matches):
        """Split data/class match tokens into pos_matches, name_matches, star_match, dubstar_match."""
        pos_matches = []
        name_matches = {}
        star_match = None
        dubstar_match = None
        for match_arg in matches:
            if dubstar_match is not None:
                raise CoconutDeferredSyntaxError("double-starred arg must come last in data/class match", self.loc)
            # positional arg
            if len(match_arg) == 1:
                match, = match_arg
                if star_match is not None:
                    raise CoconutDeferredSyntaxError("positional arg after starred arg in data/class match", self.loc)
                if name_matches:
                    raise CoconutDeferredSyntaxError("positional arg after keyword arg in data/class match", self.loc)
                pos_matches.append(match)
            # starred arg
            elif len(match_arg) == 2 and match_arg[0] == "*":
                _, match = match_arg
                if star_match is not None:
                    raise CoconutDeferredSyntaxError("duplicate starred arg in data/class match", self.loc)
                if name_matches:
                    raise CoconutDeferredSyntaxError("both starred arg and keyword arg in data/class match", self.loc)
                star_match = match
            # double-starred arg
            elif len(match_arg) == 2 and match_arg[0] == "**":
                _, match = match_arg
                if star_match is not None:
                    raise CoconutDeferredSyntaxError("both starred arg and double-starred arg in data/class match", self.loc)
                dubstar_match = match
            # keyword arg
            else:
                internal_assert(match_arg[1] == "=", "invalid keyword data/class match arg tokens", match_arg)
                if len(match_arg) == 3:
                    name_grp, _, match = match_arg
                elif len(match_arg) == 2:
                    match_grp, _ = match_arg
                    match = match_grp[-1]
                    name, = match
                    name_grp = match_grp[:-1] + [name]
                else:
                    raise CoconutInternalException("invalid data/class match arg", match_arg)
                if len(name_grp) == 1:
                    name, = name_grp
                    strict = False
                else:
                    internal_assert(name_grp[0] == ".", "invalid keyword data/class match arg tokens", name_grp)
                    _, name = name_grp
                    strict = True
                if star_match is not None:
                    raise CoconutDeferredSyntaxError("both keyword arg and starred arg in data/class match", self.loc)
                if name in name_matches:
                    raise CoconutDeferredSyntaxError("duplicate keyword arg {name!r} in data/class match".format(name=name), self.loc)
                name_matches[name] = (match, strict)

        return pos_matches, name_matches, star_match, dubstar_match

    def match_rest_names(self, dubstar_match, item, match_args, num_pos_matches, name_matches):
        """Match a double-starred data/class pattern against a dict of all the remaining match_args attributes."""
        # (**_ doesn't need the dict, which takes longer to make than the rest of the pattern takes to match)
        if "var" in dubstar_match and dubstar_match[0] == wildcard:
            return
        rest_var = self.get_temp_var()
        attr_var = self.get_temp_var()
        self.add_def(
            # (in a class body, a generator expression can only use the variables there in its first iterable)
            "{rest_var} = _coconut.dict(({attr_var}, _coconut.getattr(obj, {attr_var})) for obj, obj_args in (({item}, {match_args}),) for {attr_var} in obj_args[{num_pos_matches}:]{name_filter})".format(
                rest_var=rest_var,
                attr_var=attr_var,
                item=item,
                match_args=match_args,
                num_pos_matches=num_pos_matches,
                name_filter=(
                    " if " + attr_var + " not in " + tuple_str_of(name_matches, add_quotes=True)
                    if name_matches else ""
                ),
            )
        )
        with self.down_a_level():
            self.match(dubstar_match, rest_var)

    def match_class_attr(self, match, name, item):
        """Match the attribute with the given name for a class match."""
        attr = ascii(self.comp.restore_name_chars(name))
        attr_var = self.get_temp_var()
        self.item_locations[attr_var] = self.locate(item + "." + name)
        self.add_def(attr_var + " = _coconut.getattr(" + item + ", " + attr + ", _coconut_sentinel)")
        with self.down_a_level():
            self.add_check(attr_var + " is not _coconut_sentinel")
            self.match(match, attr_var)

    def match_class_names(self, name_matches, item):
        """Matches keyword class patterns."""
        for name, (match, strict) in name_matches.items():
            if strict:
                self.match(match, item + "." + name)
            else:
                self.match_class_attr(match, name, item)

    @contextmanager
    def item_as_name(self, item):
        """Give item a name of its own first, if it isn't one already (as for the field of a data type in a nested data
        pattern), so that it's only computed once and type checkers can narrow it (Pyright, for instance, doesn't narrow
        indexing into a named tuple, which is what data types are)."""
        if is_simple_name(item):
            yield item
        else:
            with self.item_as_new_name(item) as item_var:
                yield item_var

    @contextmanager
    def narrowed_item(self, item):
        """Version of item_as_name for patterns that only need it so that type checkers can narrow item, which leaves the arguments of
        a pattern-matching function as they are, since type checkers see those as an Any."""
        if item.startswith(match_to_args_var + "[") and item.find("]") == len(item) - 1:
            yield item
        else:
            with self.item_as_name(item) as item:
                yield item

    @contextmanager
    def item_as_new_name(self, item):
        """Give item a new name first, even if it's already a name."""
        item_var = self.get_temp_var()
        self.item_locations[item_var] = self.locate(item)
        fact_item = self.resolve_fact_item(item)
        if fact_item is None:
            self.add_def(item_var + " = " + item)
        else:
            self.add_pure_def(item_var + " = " + item, alias_of=fact_item)
        with self.down_a_level():
            yield item_var

    def match_class(self, tokens, item):
        """Matches a class PEP-622-style."""
        with self.item_as_name(item) as item:
            self.match_class_named(tokens, item)

    def add_isinstance_check(self, item, cls):
        """Check that item is an instance of cls."""
        # (Compiler.isinstance_calls_proc makes this call Python's own isinstance wherever it can)
        self.add_fact_check("_coconut_isinstance(" + item + ", " + cls + ")", self.isinstance_fact(item, cls))

    def add_data_isinstance_check(self, item, cls_name, may_be_data=True):
        """Check that item is an instance of cls_name in a pattern for it, where may_be_data is whether the pattern can be for a
        data type that isn't defined in this file, and return (the check, whether MyPy sees that as a check for its pattern_class).

        Checking for a generic data type changes its type parameters to Any for MyPy (see make_mypy_pattern_data), which it then
        compares to what they were for all of the variants of a union whenever anything uses item."""
        cls = self.get_code_to_run(cls_name, is_outer=True)
        fact = self.isinstance_fact(item, cls)
        has_pattern = self.comp.use_mypy_types and cls_name in self.comp.mypy_pattern_data_types
        if has_pattern or (
            self.comp.use_mypy_types
            and may_be_data
            and dotted_name_regex.match(cls_name)
            and cls_name not in self_match_types
            and (cls_name not in self.comp.data_type_fields or cls_name in self.comp.maybe_mypy_pattern_data_types)
        ):
            # (this isn't a conditional expression since MyPy's optional check for redundant ones would report it, and it uses tuples
            #  since cls could be false, such as when it's an empty tuple)
            cls = "(not TYPE_CHECKING and (" + cls + ",) or (_coconut.isinstance_class(" + cls + "),))[0]"
        isinstance_check = "_coconut_isinstance(" + item + ", " + cls + ")"
        self.add_fact_check(isinstance_check, fact)
        return isinstance_check, has_pattern

    @contextmanager
    def item_with_any(self, item):
        """Give item, for which add_data_isinstance_check returned True, a new name that MyPy sees as the data type with Any for its
        type parameters, which is what it sees the attributes, but not the items, of what isinstance finds to be one as having."""
        item_var = self.get_temp_var()
        self.item_locations[item_var] = self.locate(item)
        self.add_type_checking_def([item_var + " = _coconut.matched_any(" + item + ")"], [item_var + " = " + item])
        with self.down_a_level():
            yield item_var

    def isinstance_fact(self, item, cls):
        """Get the case fact that item is an instance of cls, or None if it isn't one."""
        fact_item = self.resolve_fact_item(item)
        if fact_item is None or not dotted_name_regex.match(cls):
            return None
        return CaseFact(key=("isinstance", fact_item, cls), def_expr="_coconut_isinstance(" + fact_item + ", " + cls + ")")

    def add_type_checking_def(self, type_checking_lines, runtime_lines):
        """Add a def that type checkers see as type_checking_lines and that runs as runtime_lines
        (as one block, since each if TYPE_CHECKING block measurably slows down matching)."""
        # (the lines both start with are a plain def)
        num_shared = 0
        while num_shared < min(len(type_checking_lines), len(runtime_lines)) and type_checking_lines[num_shared] == runtime_lines[num_shared]:
            num_shared += 1
        code = "".join(line + "\n" for line in runtime_lines[:num_shared])
        type_checking_lines = type_checking_lines[num_shared:]
        runtime_lines = runtime_lines[num_shared:]
        if type_checking_lines:
            code += "if TYPE_CHECKING:\n" + "".join("    " + line + "\n" for line in type_checking_lines)
            if runtime_lines:
                code += "else:\n" + "".join("    " + line + "\n" for line in runtime_lines)
        elif runtime_lines:
            code += "if not TYPE_CHECKING:\n" + "".join("    " + line + "\n" for line in runtime_lines)
        if code:
            self.add_def(handle_indentation(code))

    def match_class_named(self, tokens, item, may_be_data=False):
        """Matches a class PEP-622-style, where item is a name, or, if may_be_data, as a data type if the class is one."""
        cls_name, matches = tokens
        pos_matches, name_matches, star_match, dubstar_match = self.split_data_or_class_matches(matches)
        num_pos = len(pos_matches)
        known_data = may_be_data and cls_name in self.comp.data_type_fields
        # (whether cls_name is a built-in type like int unless it's been redefined, which could be as a data type, so what's
        #  only right for the built-in has to check that it still is; py_int etc. aren't in the _coconut namespace)
        maybe_builtin = cls_name in self_match_types and not cls_name.startswith("py_") and not known_data
        if may_be_data:
            self.warn_never_matching_data(cls_name, pos_matches, name_matches, star_match, dubstar_match)
        self.warn_unchecked_alias(cls_name)

        cls = self.get_code_to_run(cls_name, is_outer=True)
        isinstance_check, has_mypy_pattern = self.add_data_isinstance_check(item, cls_name, may_be_data)

        # _coconut_match_fields gets what the positional patterns match, and checks what only depends on the class (such as,
        #  for a data type, that the pattern doesn't leave out any fields without their defaults), which, for a pattern that
        #  can only be for a class, is nothing if there's nothing that uses the class's __match_args__
        if may_be_data or num_pos or star_match is not None or dubstar_match is not None:
            match_fields_args = [item, cls, self.comp.wrap_str_of(self.comp.reformat(cls_name, ignore_errors=True)), str(num_pos)]
            if star_match is not None:
                match_fields_args.append("star=True")
            elif name_matches and (may_be_data or dubstar_match is not None):
                match_fields_args.append(tuple_str_of(name_matches, add_quotes=True))
            if dubstar_match is not None:
                match_fields_args.append("dubstar=True")
            if not may_be_data:
                match_fields_args.append("data=False")
            # (type checkers see _coconut_match_data_fields as returning the item, since they see data types as the tuples of
            #  their fields, except that they see ones with a starred field as the tuple of their other fields followed by the
            #  starred field's elements, which MyPy rejects indexing past the other fields, and so sees as a tuple of any number
            #  of any of them, which is too imprecise to index, and _coconut_match_fields as returning Any)
            see_fields = known_data and not (self.comp.use_mypy_types and cls_name in self.comp.starred_data_type_names)
            # (Coconut already warned if the pattern never matches, so with names, even if there aren't any, _coconut_match_fields
            #  doesn't give type checkers a _coconut_NeverMatches)
            if known_data and not see_fields and len(match_fields_args) == 4:
                match_fields_args.append("()")
            fields_expr = ("_coconut_match_data_fields" if see_fields else "_coconut_match_fields") + "(" + ", ".join(match_fields_args) + ")"
            if may_be_data and not maybe_builtin:
                self.note_data_pattern_to_check(cls_name, num_pos, name_matches, star_match, dubstar_match)
            # as in Python, a class pattern for a built-in type like int, or for a subclass of one that doesn't define
            #  __match_args__, matches the whole object to its positional pattern (see _coconut_self_match)
            if maybe_builtin and num_pos == 1:
                fields_expr = "(" + item + ",) if " + cls + " is _coconut." + cls_name + " else " + fields_expr
            # (while for int(), there's nothing else to match)
            if maybe_builtin and not num_pos and star_match is None and dubstar_match is None:
                self.add_check("(" + cls + " is _coconut." + cls_name + " or " + fields_expr + " is not None)")
            else:
                fields = self.get_temp_var()
                fields_def = fields + " = " + fields_expr
                if may_be_data and not see_fields and not maybe_builtin:
                    self.fields_calls.append(FieldsCall(
                        self.locate(item),
                        item,
                        isinstance_check,
                        fields,
                        fields_expr,
                        cls,
                        num_pos,
                        frozenset(name_matches),
                        star_match is not None or dubstar_match is not None,
                    ))
                only_names = may_be_data and name_matches and not num_pos and star_match is None and dubstar_match is None
                if (len(match_fields_args) == 4 or only_names) and not known_data and not maybe_builtin:
                    # (which makes a pattern that never matches an error there; see _coconut_NeverMatches in the stub file)
                    fields_def += " " + self.comp.wrap_comment(" type: _coconut_matched_fields")
                self.item_locations[fields] = self.locate(item).get_items(0, self)
                if see_fields and has_mypy_pattern:
                    self.add_type_checking_def([fields + " = _coconut.matched_items(" + item + ")"], [fields_def])
                else:
                    self.add_def(fields_def)

                with self.down_a_level():
                    self.add_check(fields + " is not None")
                    if may_be_data and not maybe_builtin:
                        self.note_left_out_check(fields + " is not None", fields + " is None", item, cls_name, num_pos, name_matches, star_match, dubstar_match)
                    if see_fields:
                        self.match_data_fields_in(pos_matches, star_match, fields, cls_name, item)
                    else:
                        self.match_all_in(pos_matches, fields)
                        if star_match is not None:
                            self.match(star_match, fields + "[" + str(num_pos) + ":]")

        with self.down_a_level():
            # handle keyword args
            if has_mypy_pattern and any(strict for _, strict in name_matches.values()):
                with self.item_with_any(item) as any_item:
                    self.match_class_names(name_matches, any_item)
            else:
                self.match_class_names(name_matches, item)

            # handle double-starred arg
            if dubstar_match is not None:
                # (a type alias doesn't have the __match_args__ of the class that it's for)
                match_args_of = cls if known_data or maybe_builtin else "_coconut_matched_class(" + cls + ")"
                if may_be_data:
                    match_args_of = item + " if _coconut_is_data_type(" + match_args_of + ") else " + match_args_of
                self.match_rest_names(
                    dubstar_match,
                    item,
                    "_coconut.getattr(" + match_args_of + ", '__match_args__', ())",
                    num_pos,
                    name_matches,
                )

    def note_left_out_check(self, check, failed, item, cls_name, num_pos, name_matches, star_match, dubstar_match):
        """Remember that the given check fails if the data pattern of cls_name for item with the given patterns leaves out any
        fields that it can't (see left_out_checks), if it leaves any out."""
        fields = self.comp.data_type_fields.get(cls_name)
        if star_match is not None or dubstar_match is not None or fields is not None and all(
            field.lstrip("*") in name_matches for field in fields[num_pos:]
        ):
            return
        self.left_out_checks[check] = (failed, "(" + ", ".join((
            item,
            self.get_code_to_run(cls_name, is_outer=True),
            self.comp.wrap_str_of(self.comp.reformat(cls_name, ignore_errors=True)),
            str(num_pos),
            tuple_str_of(name_matches, add_quotes=True),
        )) + ")")

    def note_data_pattern_to_check(self, cls_name, num_pos, name_matches, star_match, dubstar_match):
        """Add the given data pattern to data_patterns_to_check if it goes there."""
        if num_pos and name_matches or star_match is not None or dubstar_match is not None:
            return
        if cls_name in self.comp.data_type_fields:
            # (Coconut already warned if it leaves out any fields that it can't)
            fields = self.comp.data_type_fields[cls_name]
            if fields is None or num_pos <= len(fields) or any(field.startswith("*") for field in fields):
                return
        self.get_top_matcher().data_patterns_to_check.append((cls_name, num_pos, tuple(name_matches)))

    def warn_never_matching_data(self, cls_name, pos_matches, name_matches, star_match, dubstar_match, explicit_data=False):
        """Warn about a data pattern that leaves out required fields of its data type, which never matches,
        since the fields that a data pattern leaves out have to have their defaults."""
        fields = self.comp.data_type_fields.get(cls_name) or ()
        unknown_names = [name for name in name_matches if name not in fields and "*" + name not in fields]
        # (whatever could still turn out to never match once everything is defined gets checked then; see check_data_pattern_fields)
        #  (as an attribute that a pattern like '.name=_' never gets doesn't have to exist, those don't count as names)
        names = tuple(name for name, (_, strict) in name_matches.items() if not strict)
        data_pattern = (self.original, self.loc, cls_name, len(pos_matches), tuple(name_matches), names)
        if star_match is not None or dubstar_match is not None:
            self.comp.data_patterns.append(data_pattern)
            return
        required_fields = self.comp.get_data_type_required_fields(cls_name)
        if not required_fields:
            # (data State() says outright that it matches the fields, so it's how to ask for the defaults without a warning)
            if not explicit_data:
                self.warn_only_matches_defaults(cls_name, required_fields, pos_matches, name_matches)
            self.comp.data_patterns.append(data_pattern)
            return
        missing_fields = [field for field in required_fields[len(pos_matches):] if field not in name_matches]
        # (it's fine not to warn if we can't be sure which data type this is)
        if not missing_fields or self.comp.might_redefine_type(self.original, self.loc, cls_name):
            self.comp.data_patterns.append(data_pattern)
        elif not pos_matches and not name_matches:
            loc, endpoint = find_data_pattern(self.original, self.loc, cls_name, name_matches, len(pos_matches))
            self.comp.strict_err_or_warn(
                "data pattern " + repr(cls_name + "()") + " never matches, since " + repr(cls_name) + " data types always have fields"
                " (data patterns match the data type's fields; use " + repr("class " + cls_name + "()") + " or " + repr(cls_name + "(*_)") + " to only check the type)",
                self.original,
                loc,
                noqa_able=True,
                endpoint=endpoint,
            )
        else:
            loc, endpoint = find_data_pattern(self.original, self.loc, cls_name, name_matches, len(pos_matches))
            self.comp.strict_err_or_warn(
                "data pattern " + repr(cls_name + "(...)") + " never matches, since it leaves out the required field"
                + ("s " if len(missing_fields) > 1 else " ") + ", ".join(repr(field) for field in missing_fields)
                + " of " + repr(cls_name)
                + (", which doesn't have " + join_words(["a field " + repr(name) for name in unknown_names], "or") if unknown_names and fields else "")
                + " (data patterns match all of the data type's fields"
                + (" (" + ", ".join(fields) + ")" if pos_matches and fields else "")
                + ", and the fields they leave out have to"
                + " have their defaults; to match any value of " + ("them" if len(missing_fields) > 1 else "it") + ", use "
                + repr("class " + cls_name + "(...)") + ", or add "
                + repr(", ".join(field + "=_" for field in missing_fields)) + " or " + repr("**_") + ")",
                self.original,
                loc,
                noqa_able=True,
                endpoint=endpoint,
            )

    def warn_unchecked_alias(self, cls_name):
        """Warn about a class or data pattern for a type alias that always raises a TypeError, since it's for a type with type
        arguments."""
        unchecked_type = self.comp.get_unchecked_type(cls_name)
        if unchecked_type is None or self.comp.might_redefine_type(self.original, self.loc, cls_name):
            return
        type_text, checked_cls = unchecked_type
        pattern_match = re.compile(r"(?<![\w.])" + re.escape(cls_name) + r"(?=[ \t]*\()").search(self.original, self.loc)
        self.comp.strict_err_or_warn(
            "pattern for the type alias " + repr(cls_name) + " always raises a TypeError, since type arguments can't be checked"
            " (use " + repr(checked_cls) + " rather than " + repr(type_text) + " in the type alias)",
            self.original,
            self.loc if pattern_match is None else pattern_match.start(),
            noqa_able=True,
            endpoint=None if pattern_match is None else pattern_match.end(),
        )

    def warn_only_matches_defaults(self, cls_name, required_fields, pos_matches, name_matches):
        """Warn about a data pattern that looks like it only checks the type, or that an Expected has a result, but only matches
        if the fields that it leaves out have their defaults."""
        if pos_matches:
            return
        if required_fields is not None:
            fields = self.comp.get_data_type_fields(cls_name)
            # (an empty pattern is the clearest one for a data type that can be empty)
            if (
                name_matches or not fields or any(field.startswith("*") for field in fields)
                or self.comp.might_redefine_type(self.original, self.loc, cls_name)
            ):
                return
            message = (
                "data pattern " + repr(cls_name + "()") + " only matches if all of the fields of " + repr(cls_name) + " have their defaults"
                " (data patterns match the data type's fields; use " + repr("class " + cls_name + "()") + " or " + repr(cls_name + "(*_)")
                + " to only check the type, or " + repr("data " + cls_name + "()") + " to match the defaults)"
            )
        elif cls_name == "Expected" and not self.comp.is_shadowed_builtin(cls_name):
            if name_matches and (list(name_matches) != ["error"] or not could_only_match_none(name_matches["error"][0])):
                return
            message = (
                "data pattern " + repr("Expected(error=None)" if name_matches else "Expected()") + " only matches a result of None"
                " (data patterns match all of the data type's fields; use 'Expected(_)' or 'Expected(result)' to match any result,"
                " or 'Expected(None)' for just None)"
            )
        else:
            return
        loc, endpoint = find_data_pattern(self.original, self.loc, cls_name, name_matches, len(pos_matches))
        self.comp.strict_err_or_warn(message, self.original, loc, noqa_able=True, endpoint=endpoint)

    def match_data(self, tokens, item):
        """Matches a data type."""
        with self.item_as_name(item) as item:
            self.match_data_named(tokens, item)

    def match_data_named(self, tokens, item):
        """Matches an explicit data pattern, as in data list(x, y), which can match an instance of any class (unlike a pattern
        that's ambiguous between a data type and a class; see match_class_named), where item is a name."""
        cls_name, matches = tokens
        pos_matches, name_matches, star_match, dubstar_match = self.split_data_or_class_matches(matches)
        self.warn_never_matching_data(cls_name, pos_matches, name_matches, star_match, dubstar_match, explicit_data=True)
        self.note_data_pattern_to_check(cls_name, len(pos_matches), name_matches, star_match, dubstar_match)

        _, has_mypy_pattern = self.add_data_isinstance_check(item, cls_name)
        type_checking_lines = []
        runtime_lines = []

        # refutable sub-patterns get checked outside of the block where item is known to be
        #  an instance of cls_name, so to let type checkers see that, give them a new name for it
        #  (and do all the sub-pattern matching after that name has been defined); type checkers
        #  see data types with a starred field as the tuple of their other fields followed by the
        #  starred field's elements, except for MyPy, which rejects indexing such a tuple past the
        #  other fields, and so sees a tuple of any number of any of them, which is too imprecise
        #  to index, so for it, the elements get indexed through a name that it sees as Any instead
        sub_matches = pos_matches + [match for match, _ in name_matches.values()] + ([star_match] if star_match is not None else [])
        index_as_any = self.comp.use_mypy_types and cls_name in self.comp.starred_data_type_names and (pos_matches or star_match is not None)
        fields_item = "_coconut.matched_items(" + item + ")" if has_mypy_pattern else None
        if index_as_any or has_mypy_pattern or any("var" not in match for match in sub_matches):
            narrowed_item = self.get_temp_var()
            narrowed_item_def = narrowed_item + " = " + item + (" " + self.comp.wrap_comment(" type: _coconut.typing.Any") if index_as_any else "")
            if index_as_any:
                # (which type checkers see as Any whether or not they see item narrowed, so it can come first, as a plain def)
                type_checking_lines.insert(0, narrowed_item_def)
            else:
                type_checking_lines.append(narrowed_item + " = _coconut.matched_any(" + item + ")" if has_mypy_pattern else narrowed_item_def)
            runtime_lines.append(narrowed_item_def)
            self.item_locations[narrowed_item] = self.locate(item)
            item = narrowed_item

        # a data type is the tuple of its fields, but it can define its own __getitem__ and __len__, so its fields get read
        #  from a plain tuple of them, which tuple's own __getitem__ gives, rather than from it (type checkers, which see most
        #  data types as the tuples of their fields, see any others as giving those here, so that they see each field's type),
        #  but this can match an object that isn't a tuple, whose fields are what it is as a sequence
        fields = self.get_temp_var()
        self.item_locations[fields] = self.locate(item).get_items(0, self)
        fields_item = fields_item or item
        type_checking_lines.append(fields + " = " + (fields_item if self.comp.is_field_tuple.get(cls_name) else fields_tuple_func + "(" + fields_item + ")"))
        runtime_lines.append(fields + " = _coconut_tuple_getitem(" + item + ", _coconut_all_fields) if _coconut.isinstance(" + item + ", _coconut.tuple) else " + item)
        fields_len = "_coconut.len(" + fields + ")"
        self.add_type_checking_def(type_checking_lines, runtime_lines)

        with self.down_a_level():
            # avoid checking >= 0
            if len(pos_matches):
                self.add_check(
                    "{fields_len} >= {min_len}".format(
                        fields_len=fields_len,
                        min_len=len(pos_matches),
                    )
                )

            if index_as_any:
                self.match_all_in(pos_matches, fields)
                if star_match is not None:
                    self.match(star_match, fields + "[" + str(len(pos_matches)) + ":]")
            else:
                self.match_data_fields_in(pos_matches, star_match, fields, cls_name, item)

            # handle keyword args
            self.match_class_names(name_matches, item)

            # handle double-starred arg
            if dubstar_match is not None:
                self.match_rest_names(
                    dubstar_match,
                    item,
                    "_coconut.getattr(" + item + ", '__match_args__', ())",
                    len(pos_matches),
                    name_matches,
                )

            # handle data types with defaults for some arguments
            elif star_match is None:
                # (MyPy doesn't narrow some types, e.g. fixed-length tuples, with hasattr, so __match_args__ goes through getattr)
                temp_var = self.get_temp_var()
                # (when there are no more fields than positional patterns, which is the usual case, there are no defaults to
                #  check, so that's checked first to skip making a generator for _coconut.all, which, in a class body, can
                #  only use the variables there in its first iterable)
                # (a starred field, which isn't in __match_args__, can be any length if it's matched by name)
                star_matched = ' or _coconut.getattr({item}, "_coconut_data_star_field", None) in {name_matches}' if name_matches else ''
                self.add_def(
                    (
                        '{temp_var} = ('
                        '{fields_len} <= {min_len}' + star_matched
                        + ' if _coconut.len(_coconut.getattr({item}, "__match_args__")) <= {min_len}'
                        ' else ({fields_len} <= _coconut.len(_coconut.getattr({item}, "__match_args__"))' + star_matched + ')'
                        ' and _coconut.all('
                        'i in _coconut.getattr(obj, "{data_defaults_var}", {{}})'
                        ' and obj_fields[i] == _coconut.getattr(obj, "{data_defaults_var}", {{}})[i]'
                        ' for obj, obj_fields in (({item}, {fields}),)'
                        ' for i in _coconut.range({min_len}, _coconut.len(_coconut.getattr(obj, "__match_args__")))'
                        + (' if _coconut.getattr(obj, "__match_args__")[i] not in {name_matches}' if name_matches else '')
                        + ')) if _coconut.hasattr({item}, "__match_args__")'
                        ' else {fields_len} == {min_len}'
                    ).format(
                        item=item,
                        fields_len=fields_len,
                        fields=fields,
                        temp_var=temp_var,
                        data_defaults_var=data_defaults_var,
                        min_len=len(pos_matches),
                        name_matches=tuple_str_of(name_matches, add_quotes=True),
                    )
                )
                with self.down_a_level():
                    self.add_check(temp_var)
                    self.note_left_out_check(temp_var, "not " + temp_var, item, cls_name, len(pos_matches), name_matches, star_match, dubstar_match)

    def match_anon_named_tuple(self, tokens, item):
        """Matches an anonymous named tuple pattern."""
        pos_matches, name_matches, star_match, dubstar_match = self.split_data_or_class_matches(tokens)
        internal_assert(not pos_matches and not star_match and not dubstar_match, "got invalid pos/star matches in anon named tuple pattern", (pos_matches, star_match, dubstar_match))
        self.add_check("_coconut.isinstance(" + item + ", _coconut.tuple)")
        # (a data type can define its own __len__, so it's the length of the tuple of its fields that gets checked, as in
        #  match_data_named, which type checkers see as its length)
        num_fields = self.get_temp_var()
        self.add_def(
            handle_indentation(
                """
if TYPE_CHECKING:
    {num_fields} = _coconut.len({item})
else:
    {num_fields} = _coconut_tuple_len({item})
                """,
            ).format(
                num_fields=num_fields,
                item=item,
            )
        )
        with self.down_a_level():
            self.add_check("{num_fields} == {expected_len}".format(
                num_fields=num_fields,
                expected_len=len(name_matches),
            ))
            self.match_class_names(name_matches, item)

    def match_data_or_class(self, tokens, item):
        """Matches an ambiguous data or class match."""
        with self.item_as_name(item) as item:
            self.match_class_named(tokens, item, may_be_data=True)

    def match_paren(self, tokens, item):
        """Matches a paren."""
        match, = tokens
        return self.match(match, item)

    def match_as(self, tokens, item):
        """Matches as patterns."""
        match, as_names = tokens[0], tokens[1:]
        outer_names_being_bound = self.names_being_bound
        new_names = tuple(
            varname for varname in map(self.get_bound_name, as_names)
            if varname not in self.names and varname not in self.parent_names
            and not any(varname in child.all_names() for child in self.iter_children())
        )
        for varname in as_names:
            self.match_var([varname], item, bind_wildcard=True)
        self.names_being_bound += new_names
        self.shared_items += (item,)
        self.match(match, item)
        self.names_being_bound = outer_names_being_bound

    def match_isinstance_is(self, tokens, item):
        """Matches old-style isinstance checks."""
        match, isinstance_checks = tokens[0], tokens[1:]

        if "var" in match:
            varname, = match
        else:
            varname = "..."
        shown_checks = [self.comp.compiled_as_written(instcheck) for instcheck in isinstance_checks]
        isinstance_checks_str = varname + " is " + " is ".join(shown_checks)
        # (class patterns only check isinstance and give what they matched for types that match themselves, while 'class A()'
        #  only checks isinstance whether or not A is a data type)
        if shown_checks[0] in self_match_types:
            cls_syntax = shown_checks[0] + "(" + varname + ")"
        elif varname == "_":
            cls_syntax = "class " + shown_checks[0] + "()"
        else:
            cls_syntax = "class " + shown_checks[0] + "()" + (" and ..." if varname == "..." else " as " + varname)
        if len(shown_checks) > 1:
            cls_syntax = " and ".join([cls_syntax if " as " not in cls_syntax else "(" + cls_syntax + ")"] + [
                instcheck + "()" if instcheck in self_match_types else "class " + instcheck + "()"
                for instcheck in shown_checks[1:]
            ])
        # (only a name can be the class of a class pattern)
        can_be_cls_pattern = all(re.match(r"[^\W\d][\w.]*\Z", instcheck, re.U) for instcheck in shown_checks)
        explicit_syntax = " and ".join(varname + " `isinstance` " + instcheck for instcheck in shown_checks)
        # point at the pattern itself, and suggest replacing it, if it can be found
        loc = self.loc
        endpoint = suggestion = None
        if varname != "...":
            pattern_match = re.compile(
                r"(?<![\w.])" + re.escape(varname) + "".join(r"\s+is\s+" + re.escape(instcheck) for instcheck in isinstance_checks) + r"(?![\w.])",
            ).search(self.original, self.loc)
            if pattern_match is not None:
                loc, endpoint = pattern_match.start(), pattern_match.end()
                if len(isinstance_checks) == 1 and shown_checks[0] == isinstance_checks[0]:
                    suggestion = (pattern_match.group(0), cls_syntax if isinstance_checks[0] in self_match_types else explicit_syntax)
        self.comp.strict_err_or_warn(
            "found deprecated isinstance-checking '" + isinstance_checks_str + "' pattern;"
            " rewrite to use "
            + ("class patterns (try '" + cls_syntax + "') or " if can_be_cls_pattern else "")
            + "explicit isinstance-checking ('" + explicit_syntax + "' should always work)",
            self.original,
            loc,
            endpoint=endpoint,
            suggestion=suggestion,
        )

        for instcheck in isinstance_checks:
            self.add_check("_coconut_isinstance(" + item + ", " + self.comp.compile_type_arg(self.original, "isinstance", [item, self.get_code_to_run(instcheck)])[1] + ")")
        self.match(match, item)

    def match_and(self, tokens, item):
        """Matches and."""
        self.shared_items += (item,)
        for match in tokens:
            self.match(match, item)

    def warn_irrefutable_alternative(self, tokens):
        """Warn about an alternative of an or-pattern that's just a name, unless it's the last one (Python makes that a syntax error)."""
        already_bound = BoundNames(self.names, self.parent_names, self.child_groups)
        for match in tokens[:-1]:
            match = strip_match_parens(match)
            if "var" not in match:
                continue
            name, = match
            # (a name that's already bound, as in '(x, x or 5)', only matches what's equal to it)
            if self.get_bound_name(name) in already_bound:
                continue
            loc, endpoint = self.loc, None
            # (Haskell's and Elixir's '[x | xs]')
            rest_match = re.compile(r"(?<![\w.)\]}])\[\s*" + re.escape(name) + r"\s*\|\s*([^\W\d]\w*)\s*\]", re.U).search(self.original, self.loc)
            alternative_match = re.compile(r"(?<![\w.])" + re.escape(name) + r"\s*(\||or\b)").search(self.original, self.loc)
            or_op = "|"
            if alternative_match is not None:
                loc, endpoint = alternative_match.span()
                or_op = alternative_match.group(1)
                # (nor does one that comes earlier in the pattern but gets matched later, as in '[*_, x, *_, x or 9]')
                if re.compile(r"(?<![\w.])" + re.escape(name) + r"\b", re.U).search(self.original, self.loc, loc):
                    continue
            self.comp.strict_err_or_warn(
                "the name '" + name + "' in a pattern matches anything, so the alternatives after the '" + or_op + "' that comes after it are never used"
                + (
                    " (to match the first item and the rest, use '[" + name + "] + " + rest_match.group(1) + "')"
                    if len(tokens) == 2 and rest_match is not None
                    else ""
                ),
                self.original,
                loc,
                noqa_able=True,
                endpoint=endpoint,
            )
            return

    def match_or(self, tokens, item):
        """Matches or."""
        self.warn_irrefutable_alternative(tokens)

        def do_match(matcher):
            matcher.match_or(tokens, item)
        if self.child_groups and self.match_in_children(self.get_name_uses([tokens]), [tokens], do_match):
            return
        # (the alternatives come after this matcher's own checks, where type checkers no longer know that, for example, a sequence
        #  is long enough for its items to be there)
        with self.item_as_name(item) as item:
            new_matchers = self.branches(len(tokens), do_match)
            self.or_branches.append((tokens, new_matchers))
            checked_parts = False
            for m, tok in zip(new_matchers, tokens):
                checks_parts = any(flag in tok for flag in part_checking_matchers)
                # (Pyright doesn't see that an alternative only gets checked if the ones before it don't match, so if one of them
                #  checks if item[0] is 0, it'd still think that it could be 0 in the next one, unless that uses another name;
                #  at the top level, it instead gets the types from a match statement that only type checkers see)
                if checks_parts and checked_parts and item.startswith(match_temp_var + "_"):
                    with m.item_as_new_name(item) as new_item:
                        m.match(tok, new_item)
                else:
                    m.match(tok, item)
                checked_parts = checked_parts or checks_parts

    def get_own_not_names(self, tokens):
        """Get the names that the given not pattern binds, rather than what comes before it in the pattern, which can't be used outside of
        it."""
        outer_names = self.get_top_matcher().not_outer_names[tokens[0]]
        return [name for name in OrderedDict.fromkeys(get_all_match_names(tokens[1])) if name not in outer_names]

    def match_not(self, tokens, item):
        """Matches whatever the pattern in a not pattern doesn't match."""
        start, match, end = tokens
        match = strip_match_parens(match)
        if "or" in match:
            # (none of the alternatives can match, and each of them has its own names)
            self.warn_irrefutable_alternative(match)
            for alternative in match:
                self.match(self.make_match("not", [start, alternative, end]), item)
            return

        def do_match(matcher):
            matcher.match(tokens, item)
        # (what's inside has to not match wherever a search finds the names that it uses, as it does with any other pattern)
        if self.child_groups and self.match_in_children(self.get_name_uses([tokens]), [tokens], do_match):
            return

        # the names that what's inside binds, including any that only some of the alternatives of an or pattern before this do
        own_names = self.get_own_not_names(tokens)
        already_bound = BoundNames(self.names, self.parent_names, self.child_groups)
        new_names = [
            name for name in OrderedDict.fromkeys(get_all_match_names(match))
            if name in own_names or self.get_bound_name(name) not in already_bound
        ]
        if set(new_names) == set(get_all_match_names(match)) and always_matches(match, self.comp.data_type_fields):
            self.add_check("False")
            return

        # (which is only computed once)
        if not item_regex.match(item):
            with self.item_as_name(item) as item:
                do_match(self)
            return

        child_match = self.make_child_match(do_match)
        child = self.make_child()
        child.negated_match = match
        child.not_names = dict(self.not_names or {}, **dict((name, self.get_temp_var()) for name in new_names))
        child.match(match, item)

        # if that's just some checks, their opposite can just be one of this matcher's checks
        if not (child.names or child.child_groups or child.old_rule_conds or any(defs for _, defs in child.checkdefs)):
            position = max([self.position] + [self.names[name] for name in self.get_name_uses([tokens]) if name in self.names])
            if not child.runs_user_code or not self.child_groups and len(self.checkdefs) <= max_match_levels:
                if child.runs_user_code:
                    position = max(position, len(self.checkdefs) - 1)
                self.runs_user_code = self.runs_user_code or child.runs_user_code
                self.runs_other_code = self.runs_other_code or child.runs_other_code
                self.type_checking_decls += child.type_checking_decls
                checks = [check for checks, _ in child.checkdefs for check in checks]
                with self.down_to(position):
                    self.add_check(negated_check(checks[0] if len(checks) == 1 else paren_join(checks, "and")))
                return
        self.child_groups.append([child])
        self.child_group_matches.append(((), [child_match]))

    def match_view(self, tokens, item):
        """Matches view patterns"""
        view_func, view_pattern = tokens
        self.runs_other_code = True
        self.get_top_matcher().view_funcs.append(view_func)

        func_result_var = self.get_temp_var()
        view_func = self.get_code_to_run(view_func)
        call = func_result_var + " = (" + view_func + ")("
        look = IteratorLook("call", self, self.locate(item), item, call=call)
        self.iterator_looks.append(look)
        self.item_locations[func_result_var] = look.loc.get_result(look)

        # a pattern-matching function that raises a MatchError for what's being matched, which here just means that the view
        #  pattern doesn't match, has a signature that type checkers see, which can say that it doesn't take what's being
        #  matched, as when its parameter's pattern is a class pattern, or when it's a case def with type signatures (which type
        #  checkers can't tell from any other function)
        type_ignore = self.comp.wrap_comment(" pyright: ignore[reportArgumentType]")
        if self.comp.use_mypy_types:
            type_ignore = self.comp.wrap_comment(" type: ignore[arg-type, call-overload, unused-ignore]") + " " + type_ignore
        # (type checkers see every error being raised again, so that they know that the result is just what the function returns)
        self.add_def(
            handle_indentation(
                """
try:
    {func_result_var} = ({view_func})({item}) {type_ignore}
except _coconut.Exception as _coconut_view_func_exc:
    if TYPE_CHECKING or _coconut.getattr(_coconut_view_func_exc.__class__, "__name__", None) != "MatchError":
        raise
    else:
        {func_result_var} = _coconut_sentinel
                """,
            ).format(
                func_result_var=func_result_var,
                view_func=view_func,
                item=item,
                type_ignore=type_ignore,
            )
        )

        with self.down_a_level():
            self.add_check(func_result_var + " is not _coconut_sentinel")
            self.match(view_pattern, func_result_var)

    def infix_uses_own_names(self, tokens):
        """Whether an infix check uses names from its own pattern, which it then has to come after."""
        code, _ = self.get_used_code("infix", tokens)
        used_names = self.comp.names_used_by(code)
        return any(name in used_names for name in get_all_match_names(tokens[0]))

    def match_infix(self, tokens, item):
        """Matches infix patterns."""
        match, infix_toks = tokens[0], tokens[1:]
        self.runs_other_code = True

        if self.infix_uses_own_names(tokens):
            self.match(match, item)
            always_match = self.make_match("var", [wildcard])
            return self.match(self.make_match("infix", [always_match] + infix_toks), item)

        for toks in infix_toks:
            if len(toks) == 1:
                op, arg = toks[0], None
            else:
                op, arg = toks

            infix_check = "(" + self.get_code_to_run(op) + ")(" + item
            if arg is not None:
                infix_check += ", " + self.comp.compile_type_arg(self.original, op, [item, self.get_code_to_run(arg)])[1]
            infix_check += ")"
            self.add_check(infix_check)

        self.match(match, item)

    def make_match(self, flag, tokens):
        """Create an artificial match object."""
        return ParseResults(tokens, flag)

    def match(self, tokens, item):
        """Performs pattern-matching processing."""
        internal_assert(not isinstance(tokens, str), "invalid match tokens", tokens)
        if not self.is_child and self.whole_pattern is None:
            self.set_whole_pattern([tokens])
        if not self.is_child and not self.match_depth:
            self.top_level_matches.append((tokens, item))
        for flag, get_handler in self.matchers.items():
            if flag in tokens:
                # (match_dict_pairs does this for each key of a dictionary pattern, and match_infix for checks that use
                #  names from their own pattern)
                if flag == "dict" or flag == "infix" and self.infix_uses_own_names(tokens):
                    code, outer_code, calls = [], [], False
                else:
                    code, outer_code = self.get_used_code(flag, tokens)
                    calls = flag in ("view", "infix", "in")
                # (match_class_named still uses the class two levels after it starts)
                position = self.assign_names_used_by(code, outer_code, calls, last_level=2 if flag in ("data", "class", "data_or_class") else 0)
                if position is None:
                    def do_match(matcher):
                        matcher.match(tokens, item)
                    self.match_in_child_group([tokens], do_match)
                    return
                self.match_depth += 1
                try:
                    with self.down_to(position):
                        return get_handler(self)(tokens, item)
                finally:
                    self.match_depth -= 1
        raise CoconutInternalException("invalid pattern-matching tokens", tokens)

    def uses_bound_name(self, dotted_name, bound_names):
        """Whether the given name of a class or constant in the pattern uses one of bound_names, or uses what a name was before
        the match where that isn't what type checkers would see it as."""
        name = dotted_name.split(".", 1)[0]
        return name in bound_names or name in self.names_hidden or self.hides_outer_names() and name in self.get_whole_pattern_names()

    def python_literal_pattern(self, const, bound_names):
        """Get the Python literal or value pattern for the given match constant, or None if there isn't one. bound_names are the
        names that the match has already bound, which the constant uses, but which Python's value patterns wouldn't."""
        if self.is_literal_const(const):
            return const
        if "." in const and python_dotted_name_regex.match(const):
            return None if self.uses_bound_name(const, bound_names) else const
        return None

    def python_class_pattern(self, cls_name, class_vars, bound_names, mypy_pattern=False):
        """Get the start of a Python class pattern for the given class, or None if there isn't one.

        Since a name used as a class in a Coconut pattern might not be a class (it can be anything
        isinstance accepts, e.g. a tuple of classes) or might be a data type with a starred field
        (whose positional patterns match differently), classes that aren't built-in or data types
        defined in this file are matched through variables assigned to _coconut.match_class(cls, cls),
        which type checkers see as Any in those cases. class_vars maps what those variables are assigned to to them, which
        happens before the match, so there isn't a pattern for a class that uses any of bound_names, the
        names that the match has already bound.

        With mypy_pattern, MyPy sees what the class has for its patterns to match, if anything (see make_mypy_pattern_data), or for its
        keyword patterns to match if mypy_pattern is "named"."""
        if not python_dotted_name_regex.match(cls_name) or cls_name in ("None", "True", "False"):
            return None
        if self.uses_bound_name(cls_name, bound_names):
            return None
        is_known = cls_name in self_match_types or cls_name in self.comp.data_type_fields
        if is_known and not mypy_pattern:
            return cls_name + "("
        cls = cls_name
        if mypy_pattern:
            cls = "_coconut.pattern_class" + ("_for_names" if mypy_pattern == "named" else "") + "(" + cls_name + ")"
        if not is_known:
            cls = "_coconut.match_class(" + cls + ", " + cls + ")"
        if cls not in class_vars:
            class_vars[cls] = self.get_temp_var()
        return class_vars[cls] + "("

    def can_be_mypy_pattern(self, tokens, captured):
        """Whether MyPy should see the class of the given class or data pattern as what python_class_pattern's mypy_pattern is for,
        where captured is whether what matches the pattern also gets bound to a name.

        For a data type that might not have that, whether it does is up to pattern_class in Coconut's stubs, but only MyPy knows if
        it does, and it doesn't have any attributes other than the fields. (And what an Expected has for its patterns to match,
        whose result is never None, isn't right for Expected(None, err).)

        Is "named" for a pattern that needs the class's names for its keyword patterns to match, which only Expected has: its error
        is None if it has a result, but not when Expected(error=err) matches."""
        if not self.comp.use_mypy_types:
            return False
        cls_name, matches = tokens
        pos_matches, name_matches, _, _ = self.split_data_or_class_matches(matches)
        # (it only makes a difference to the types of the names that the pattern binds)
        if not captured and not any(get_all_match_names(match) for match in pos_matches + [match for match, _ in name_matches.values()]):
            return False
        if cls_name in self.comp.mypy_pattern_data_types:
            return all(name in self.comp.data_type_fields[cls_name][len(pos_matches):] for name in name_matches)
        if cls_name in self_match_types or cls_name in self.comp.data_type_fields and cls_name not in self.comp.maybe_mypy_pattern_data_types:
            return False
        if captured or any(could_match_none(match) for match in pos_matches):
            return False
        if name_matches:
            return cls_name == "Expected" and not pos_matches and len(name_matches) == 1 and all(
                name in ("result", "error") and not could_match_none(match) for name, (match, _) in name_matches.items()
            ) and "named"
        return True

    def python_captured_pattern(self, match, names, bound, class_vars, suppress, captured):
        """Get what python_pattern does for the given match, but with a pattern that also binds what matches to the given names
        (which are already in bound)."""
        inner_match = match
        while "paren" in inner_match:
            inner_match, = inner_match
        if (
            names
            and not captured
            and ("class" in inner_match or "data" in inner_match or "data_or_class" in inner_match)
            and inner_match[0] in self.comp.mypy_pattern_data_types
            and self.can_be_mypy_pattern(inner_match, True)
        ):
            return self.python_pattern(inner_match, bound, class_vars, suppress, capture_names=names)
        pattern, irrefutable = self.python_pattern(match, bound, class_vars, suppress, captured or bool(names))
        return self.add_as_names(pattern, names), irrefutable

    def can_bind(self, varname, bound, suppress):
        """Whether the pattern that python_pattern is making should bind the given name next, given python_pattern's arguments."""
        if varname == wildcard or varname in bound or varname in suppress or varname in self.names_hidden:
            return False
        if varname in self.names_being_hidden:
            self.names_hidden.add(varname)
            return False
        return True

    def add_name_checks(self, names, match, bound):
        """Record what's known not to be true of what the given names are bound to, which the given match matches."""
        if not names:
            return
        checks = [
            (kind, value) for kind, value in excluded_checks(match, self.comp.data_type_fields, set(self.get_whole_pattern_names()))
            if value is None or not any(self.uses_bound_name(name, bound) for name in used_name_regex.findall(value))
        ]
        if checks:
            self.name_checks += [(name, excluded_cond(name, checks, self.comp.exhaustiveness_pattern_data_types)) for name in names]

    def add_as_names(self, pattern, names):
        """Make the given Python pattern also bind what it matches to the given names."""
        for varname in names:
            pattern = "(" + pattern + ") as " + varname
        return pattern

    def python_pattern(self, tokens, bound, class_vars, suppress=(), captured=False, capture_names=()):
        """Translate the given match tokens into a Python (PEP 634) pattern for type checkers to see.

        The pattern must match everything the Coconut pattern matches (it can be more general) and
        must bind each name it binds to the same value, so anything else becomes a wildcard. Names
        in suppress also become wildcards, and the names the pattern binds get added to bound.
        captured is whether the caller binds what matches to a name itself, and capture_names are names (already in bound) for a
        class pattern that can_be_mypy_pattern to bind it to (see python_captured_pattern).
        See python_class_pattern for class_vars. Returns (pattern, irrefutable).

        The names in pattern_binds (which are in bound too) have to be bound by code of their own once the pattern matches."""
        if "var" in tokens:
            varname, = tokens
            if not self.can_bind(varname, bound, suppress):
                return wildcard, True
            bound.append(varname)
            return varname, True

        if "paren" in tokens:
            pattern, irrefutable = self.python_pattern(tokens[0], bound, class_vars, suppress, captured)
            return "(" + pattern + ")", irrefutable

        if "isinstance_is" in tokens:
            match, isinstance_checks = tokens[0], tokens[1:]
            pattern, irrefutable = self.python_pattern(match, bound, class_vars, suppress)
            # (x is cls can become cls() as x, but there's no way to check against more than one class)
            if irrefutable and (pattern == wildcard or python_name_regex.match(pattern)):
                cls_pattern_start = self.python_class_pattern(isinstance_checks[0], class_vars, bound + list(suppress))
                if cls_pattern_start is not None:
                    if pattern == wildcard:
                        return cls_pattern_start + ")", False
                    return "(" + cls_pattern_start + ")) as " + pattern, False
            return "(" + pattern + ")", irrefutable

        if "as" in tokens:
            match, as_names = tokens[0], tokens[1:]
            # (Coconut binds the as names first, so they're the ones that get captured)
            new_names = []
            for varname in as_names:
                if self.can_bind(varname, bound, suppress):
                    bound.append(varname)
                    new_names.append(varname)
            self.add_name_checks(new_names, match, bound)
            return self.python_captured_pattern(match, new_names, bound, class_vars, suppress, captured)

        if "and" in tokens or "infix" in tokens:
            if "infix" in tokens:
                # x `isinstance` cls is the only infix pattern that a Python pattern can express
                match, infix_toks = tokens[0], tokens[1:]
                parts = [match]
                for infix_tok in infix_toks:
                    if len(infix_tok) == 2 and infix_tok[0] in ("isinstance", "_coconut.isinstance"):
                        # (an infix check can use the names from its own pattern)
                        bound_names = bound + list(suppress) + get_all_match_names(match)
                        cls_pattern_start = self.python_class_pattern(infix_tok[1], class_vars, bound_names)
                        if cls_pattern_start is not None:
                            parts.append(cls_pattern_start + ")")
            else:
                parts = list(tokens)
            # Python patterns have no and, so capture the names in the plain
            #  name patterns with as and keep only the first other pattern
            main_pattern = None
            irrefutable = True
            as_names = []
            num_bound = len(bound)
            for part in parts:
                if isinstance(part, str):
                    if main_pattern is None:
                        main_pattern, irrefutable = part, False
                elif "var" in part:
                    varname, _ = self.python_pattern(part, bound, class_vars, suppress)
                    if varname != wildcard:
                        as_names.append(varname)
                elif "not" in strip_match_parens(part):
                    # (which Python patterns don't have, unlike what might be in the other parts)
                    pass
                elif main_pattern is None:
                    other_names = [other_part[0] for other_part in parts if not isinstance(other_part, str) and "var" in other_part]
                    if self.comp.use_mypy_types and not any(name in get_all_match_names(part) for name in other_names):
                        # (so that MyPy can see the whole pattern match a mypy_pattern)
                        for name in other_names:
                            if self.can_bind(name, bound, suppress):
                                bound.append(name)
                                as_names.append(name)
                        main_pattern, irrefutable = self.python_captured_pattern(part, as_names, bound, class_vars, suppress, captured)
                        as_names = []
                    else:
                        main_pattern, irrefutable = self.python_pattern(part, bound, class_vars, suppress, captured or bool(other_names))
            self.add_name_checks([
                part[0] for part in parts if not isinstance(part, str) and "var" in part and part[0] in bound[num_bound:]
            ], tokens, bound)
            if main_pattern is None or main_pattern == wildcard:
                main_pattern = as_names.pop(0) if as_names else wildcard
            return self.add_as_names(main_pattern, as_names), irrefutable

        if "or" in tokens:
            # Python requires every alternative to bind the same names, which MyPy can think they
            #  don't when an alternative can't match (and the top-level alternatives become separate
            #  cases instead), so the names here become wildcards; Python also only allows an
            #  irrefutable alternative as the last alternative
            nested_items, self.nested_items = self.nested_items, None
            num_name_checks = len(self.name_checks)
            pattern_binds = self.pattern_binds.copy()
            alternatives = []
            new_suppress = set(suppress)
            for match in tokens:
                alt_bound = bound[:]
                _, irrefutable = self.python_pattern(match, alt_bound, class_vars, suppress)
                alternatives.append(match)
                new_suppress.update(alt_bound[len(bound):])
                if irrefutable:
                    break
            patterns = []
            any_irrefutable = False
            for match in alternatives:
                pattern, irrefutable = self.python_pattern(match, bound, class_vars, new_suppress)
                patterns.append("(" + pattern + ")")
                any_irrefutable = any_irrefutable or irrefutable
            self.nested_items = nested_items
            self.pattern_binds = pattern_binds
            del self.name_checks[num_name_checks:]
            return " | ".join(patterns), any_irrefutable

        if "const" in tokens or "is" in tokens:
            if len(tokens) != 1:
                return wildcard, True
            const, = tokens
            if "is" in tokens and const not in ("None", "True", "False"):
                return wildcard, True
            literal = self.python_literal_pattern(const, () if "dotted_const" in tokens else bound + list(suppress))
            if literal is None:
                return wildcard, True
            return literal, False

        if self.nested_items is not None and matches_as_sequence(tokens) and not any(tokens is root for root in self.root_sequences):
            self.nested_items.append(self.get_temp_var())
            return self.nested_items[-1], True

        if "string_sequence" in tokens:
            is_bytes = any("string" in group and group[0].startswith("b") for group in tokens)
            str_type = "_coconut.bytes()" if is_bytes else "_coconut.str()"
            for group in tokens:
                if "capture" in group:
                    capture = strip_match_parens(group[0])
                    if "var" in capture and self.can_bind(capture[0], bound, suppress):
                        bound.append(capture[0])
                        self.pattern_binds[capture[0]] = str_type
            return str_type, False

        if "sequence" in tokens or "star" in tokens:
            return self.python_sequence_pattern(tokens, bound, class_vars, suppress)

        if "implicit_tuple" in tokens:
            return "[" + ", ".join(self.python_pattern(match, bound, class_vars, suppress)[0] for match in tokens) + "]", False

        if "dict" in tokens:
            if len(tokens) == 1:
                matches, rest = tokens[0], None
            else:
                matches, rest = tokens
            items = []
            for pair in matches:
                k, v = pair
                key = None if not isinstance(k, str) else self.python_literal_pattern(k, () if "dotted_const" in pair else bound + list(suppress))
                if key is not None:
                    items.append(key + ": " + self.python_pattern(v, bound, class_vars, suppress)[0])
            if rest is not None and rest != "{}" and self.can_bind(rest, bound, suppress):
                bound.append(rest)
                items.append("**" + rest)
            return "{" + ", ".join(items) + "}", False

        if "class" in tokens or "data" in tokens or "data_or_class" in tokens:
            cls_name, matches = tokens
            mypy_pattern = not captured and self.can_be_mypy_pattern(tokens, bool(capture_names))
            cls_pattern_start = self.python_class_pattern(cls_name, class_vars, bound + list(suppress), mypy_pattern)
            if cls_pattern_start is None:
                return wildcard, True
            pos_matches, name_matches, _, _ = self.split_data_or_class_matches(matches)
            if cls_name in self_match_types and cls_name not in self.comp.data_type_fields:
                # Python only allows a built-in type a single positional pattern, which matches the whole
                #  value, as in Coconut's class patterns, but Coconut's data patterns match their elements
                if "data" in tokens or len(pos_matches) > 1 or name_matches:
                    return cls_pattern_start + ")", False
            elif "class" not in tokens and (cls_name in self.comp.starred_data_type_names or cls_name not in self.comp.data_type_fields and "data" in tokens):
                # data patterns match positional patterns to the data type's elements, which Python's
                #  class patterns only do for data types without a starred field
                pos_matches = []
            # (without a mypy_pattern, MyPy sees anything whose type uses the class's type parameters as Any)
            if mypy_pattern and self.mypy_hidden_names is None:
                self.mypy_hidden_names = self.comp.names_hidden_from_mypy(self)
            old_names_being_hidden, self.names_being_hidden = self.names_being_hidden, self.mypy_hidden_names if mypy_pattern else ()
            args = [self.python_pattern(match, bound, class_vars, suppress)[0] for match in pos_matches]
            if mypy_pattern and mypy_pattern != "named" and name_matches:
                # (the fields have other names in a mypy_pattern, so this matches them by position instead)
                fields = self.comp.data_type_fields[cls_name]
                for name, (match, _) in name_matches.items():
                    ind = fields.index(name)
                    args += [wildcard] * (ind + 1 - len(args))
                    args[ind] = self.python_pattern(match, bound, class_vars, suppress)[0]
                name_matches = {}
            for name, (match, _) in name_matches.items():
                if name == "_":
                    # leave out keyword patterns for an attribute named _ (such that their names keep their types from
                    #  Coconut's matching code), since parsers that see _ there as a wildcard can't parse them: Python
                    #  versions without the fix for gh-163121 can't right after a positional pattern, and MyPy 2.4's
                    #  parser can't anywhere
                    continue
                args.append((named_field_prefix if mypy_pattern == "named" else "") + name + "=" + self.python_pattern(match, bound, class_vars, suppress)[0])
            self.names_being_hidden = old_names_being_hidden
            if capture_names:
                args.append("_coconut_matched_any=" + self.add_as_names(capture_names[0], capture_names[1:]))
            return cls_pattern_start + ", ".join(args) + ")", False

        return wildcard, True

    def python_sequence_pattern(self, tokens, bound, class_vars, suppress):
        """Get what python_pattern does for a pattern for a sequence or a starred pattern."""
        num_bound = len(bound)
        elems = []
        captures = []
        seq_types = set()
        translatable = True
        for group in tokens:
            if "capture" in group and len(group) == 1:
                captures.append((len(elems), group[0]))
                elems.append("*" + wildcard)
            elif "literal" in group:
                for seq_literal in group:
                    seq_type, matches = seq_literal
                    seq_types.add(seq_type)
                    for match in matches:
                        elems.append(self.python_pattern(match, bound, class_vars, suppress)[0])
            elif "elem" in group:
                for match in group:
                    elems.append(self.python_pattern(match, bound, class_vars, suppress)[0])
            else:
                translatable = False
        if not translatable or len(captures) > 1:
            # (a wildcard doesn't bind any of the names in the patterns that could be translated)
            del bound[num_bound:]
            return wildcard, True
        for capture_ind, capture_match in captures:
            # Python binds a starred capture to a list, which is also what Coconut binds one to in a starred pattern
            #  and in a pattern made of list literals; in one made of tuple literals it's a tuple; any capture
            #  that isn't just a name becomes a wildcard
            if "var" not in capture_match:
                continue
            name = self.python_pattern(capture_match, bound, class_vars, suppress)[0]
            if name != wildcard and "star" not in tokens and seq_types != set(("[",)):
                list_var = self.get_temp_var()
                self.pattern_binds[name] = "_coconut.tuple(" + list_var + ")"
                name = list_var
            elems[capture_ind] = "*" + name
        return "[" + ", ".join(elems) + "]", False

    def python_iterable_pattern(self, tokens, bound, class_vars, suppress):
        """Get what python_pattern does for a pattern that is_iterable_match is true for, but for what _coconut.matched_iterable
        gives for what it's for: all of the items as a list, for what's an item of it to be matched against, and as an iterator,
        a list, and a tuple, for what's captured to be bound to whichever of those it is."""
        elem_matches = []
        captures = []
        if "lazy" in tokens:
            (_, matches), = tokens
            elem_matches.extend(matches)
        else:
            is_tuple = "iter" in tokens and "capture" not in tokens[-1] or (
                "sequence" in tokens and any(seq_type == "(" for group in tokens if "literal" in group for seq_type, _ in group)
            )
            for i, group in enumerate(tokens):
                if "elem" in group:
                    elem_matches.extend(group)
                elif "literal" in group:
                    for _, matches in group:
                        elem_matches.extend(matches)
                elif "capture" in group and len(group) == 1:
                    is_iterator = "iter" in tokens and "capture" in tokens[-1] and i == len(tokens) - 1
                    captures.append((3 if is_tuple else 1 if is_iterator else 2, strip_match_parens(group[0])))
                else:
                    return wildcard, True
        elems = [self.python_pattern(match, bound, class_vars, suppress)[0] for match in elem_matches]
        parts = ["[" + ", ".join(elems + ["*" + wildcard]) + "]"] + [wildcard] * 3
        for capture_type, capture in captures:
            if "var" in capture:
                name = self.python_pattern(capture, bound, class_vars, suppress)[0]
                if name != wildcard:
                    parts[capture_type] = name if parts[capture_type] == wildcard else "(" + parts[capture_type] + ") as " + name
        return "[" + ", ".join(parts) + "]", False

    def python_cases(self, tokens, bound, class_vars, suppress=()):
        """Translate the given match tokens into Python patterns like python_pattern, but splitting
        top-level alternatives into separate cases. Returns a list of (pattern, names, irrefutable, other_names), where
        other_names are the names that Coconut's matching code can bind when the case matches but the pattern doesn't
        (when an alternative binds some of its names with patterns that python_pattern can't translate), or None if
        it might be any of them. (Also sets case_name_checks and case_binds, for what each case has to do with the names that
        it binds, and the patterns are for the shadow_subject of the match.)"""
        def binds_code(names):
            """Get the code for a case that binds the given names that its pattern doesn't bind itself."""
            return "".join(name + " = " + self.pattern_binds[name] + "\n" for name in names if name in self.pattern_binds)

        tokens = strip_match_parens(tokens)
        if "or" not in tokens:
            num_bound = len(bound)
            self.names_hidden.clear()
            self.name_checks = []
            self.pattern_binds = {}
            get_pattern = self.python_iterable_pattern if is_iterable_match(tokens) else self.python_pattern
            pattern, irrefutable = get_pattern(tokens, bound, class_vars, suppress)
            self.case_binds = [binds_code(bound[num_bound:])]
            self.case_name_checks = [[cond for name, cond in self.name_checks if name in bound[num_bound:]]]
            # (any names the pattern doesn't bind are ones that no case binds)
            return [(pattern, bound[num_bound:], irrefutable, [])]
        alt_matchers = None
        for or_tokens, or_matchers in self.or_branches:
            if or_tokens is tokens:
                alt_matchers = or_matchers
                break
        cases = []
        all_bound = bound[:]
        self.case_name_checks = []
        self.case_binds = []
        for i, match in enumerate(tokens):
            alt_bound = bound[:]
            self.names_hidden.clear()
            self.name_checks = []
            self.pattern_binds = {}
            pattern, irrefutable = self.python_pattern(match, alt_bound, class_vars, suppress)
            alt_names = alt_bound[len(bound):]
            self.case_name_checks.append([cond for name, cond in self.name_checks if name in alt_names])
            self.case_binds.append(binds_code(alt_names))
            if alt_matchers is None:
                other_names = None
            else:
                other_names = [name for name in alt_matchers[i].all_names() if name not in alt_names]
            cases.append((pattern, alt_names, irrefutable, other_names))
            all_bound.extend(name for name in alt_names if name not in all_bound)
            # (later alternatives can never match, and Python doesn't allow them)
            if irrefutable:
                break
        bound[:] = all_bound
        return cases

    def nested_text_checks(self, match, item):
        """Get code that only type checkers see that does a text_check of each part of the given item that a sequence pattern inside of
        the given pattern for it gets matched against, other than inside of another one of those or of an or pattern."""
        if self.comp.target_info < (3, 10) or not has_nested_sequence(match):
            return ""
        class_vars = {}
        subject = self.get_temp_var()
        code = subject + " = " + item + "\nmatch " + subject + ":\n" + openindent
        found = False
        for alternative in top_level_alternatives(match):
            self.nested_items, self.root_sequences = [], root_sequence_patterns(alternative)
            try:
                pattern, _ = self.python_pattern(alternative, [], class_vars, suppress=get_all_match_names(alternative))
                # (what's in a part of the pattern that can't be translated isn't in it)
                nested_items = [var for var in self.nested_items if has_name(var, pattern)]
                if nested_items:
                    found = True
                    code += "case " + pattern + ":\n" + openindent + "".join(text_check(var) + "\n" for var in nested_items) + closeindent
            except CoconutDeferredSyntaxError:
                return ""
            finally:
                self.nested_items, self.root_sequences = None, ()
        if not found:
            return ""
        return "".join(cls_var + " = " + cls + "\n" for cls, cls_var in class_vars.items()) + code + closeindent

    def type_checking_shadow(self):
        """Get code that only type checkers see that matches the same patterns with Python's match statement.

        Type checkers lose track of the types of the names bound by Coconut's pattern-matching code,
        so this shows them a match statement that binds those names instead (and binds them to
        Never if it doesn't match, so that it doesn't add anything to their types).

        Matching something narrows it, to what the patterns match or what they don't, which type checkers don't always
        see as the same as what it was (e.g. Pyright sees a tuple[int, ...] that (a, b) may or may not have matched as a
        tuple[int, int] | tuple[int, ...], which can't be indexed past 1), so if what this matcher matches gets matched
        again after it (see shares_subject), the match statements match a copy of it instead, which leaves it as it was
        for the cases after this one (including their own match statements) and any exhaustiveness check after them.

        With MyPy's --allow-redefinition, an unannotated name has the union of the types of the assignments that reach it,
        and Coconut's matching code assigns the names it binds things whose types type checkers can't see narrowed (e.g.
        what a class pattern matches, whose class it checks in another block), so for MyPy (with use_mypy_types), the
        names that the match statements don't bind (all of them, below Python 3.10) are then bound to _coconut_sentinel,
        which it sees as Any, as it sees them without that option. (Pyright sees the same unions, but always has, and
        they're often right, so what it sees is left as it was.)"""
        match_stmts, shadow_names = self.type_checking_shadow_stmts(after_checks=True)
        if self.comp.use_mypy_types:
            unshadowed_names = [name for name in self.all_names() if name not in shadow_names]
            if unshadowed_names:
                match_stmts += " = ".join(unshadowed_names) + " = _coconut_sentinel\n"
        if not match_stmts:
            return ""
        return "if TYPE_CHECKING:\n" + openindent + match_stmts + closeindent

    def type_checking_shadow_stmts(self, after_checks=False, old_names=(), suppress=()):
        """Get (the match statements for type_checking_shadow, the names they bind), where after_checks is whether type
        checkers see them after this matcher's checks, old_names are names that are already bound to something else before
        them, and suppress has names that they shouldn't bind.
        (Also sets type_checking_shadow_info and type_checking_shadow_names, for type_checking_declarations.)"""
        self.type_checking_shadow_info = []
        self.type_checking_shadow_names = []
        if self.comp.target_info < (3, 10):
            return "", []
        bound = list(old_names)
        old_valued_names = self.old_valued_names()
        match_stmts = []
        for tokens, item in self.top_level_matches:
            if not shadow_subject_regex.match(item):
                continue
            num_bound = len(bound)
            class_vars = {}
            try:
                cases = self.python_cases(tokens, bound, class_vars, suppress)
            except CoconutDeferredSyntaxError:
                del bound[num_bound:]
                continue
            new_names = bound[num_bound:]
            if not new_names:
                continue

            def bind_others(names, other_names=()):
                """Bind the given names to Never in a case body, except for other_names (those that Coconut's matching
                code can bind when the case matches but its pattern doesn't), which are bound to _coconut_sentinel,
                which type checkers see as Any, since they could be bound to anything.
                (The pass keeps MyPy from calling the body unreachable when an earlier case always matches.)"""
                code = "pass\n"
                never_names = [name for name in names if other_names is not None and name not in other_names and name not in old_valued_names]
                if never_names:
                    code += " = ".join(never_names) + " = _coconut.typing.cast(_coconut.typing.NoReturn, None)\n"
                any_names = [name for name in names if name not in never_names]
                if any_names:
                    code += " = ".join(any_names) + " = _coconut_sentinel\n"
                return code
            match_stmt = ""
            is_iterable = is_iterable_match(tokens)
            item_name = re.match(r"\w+", item, re.U).group()
            # (the checks for a pattern like (x, y), which can match any iterable, put the items in a list or tuple of their own,
            #  so Pyright only sees the union of all of their types there, which might not be assignable to a name that's been
            #  annotated, like a parameter, so what they look at is an Any for it, if this gives it the types of all the names)
            hide_from_checks = (
                after_checks
                and not self.comp.use_mypy_types
                and item_name == item
                and item.startswith(reserved_prefix)
                and len(self.top_level_matches) == 1
                and set(new_names) == set(self.all_names())
                and item not in self.names_assigned_by_checks()
                and any("star" in match or (sequence_parts(match) or "(")[-1] != "[" for match in root_sequence_patterns(tokens))
            )
            if hide_from_checks or (
                after_checks
                and (
                    any(starred_name_regex.search(pattern) for pattern, _, _, _ in cases)
                    or any("_coconut.pattern_class" in cls for cls in class_vars)
                )
                and item_name not in self.names_assigned_by_checks()
            ):
                # (Pyright gets the items of a tuple whose items are tuples themselves wrong in a pattern with a star in it
                #  once it's seen a check of how long the tuple is, so this matches what it was before Coconut checked that;
                #  likewise, MyPy sees checking for a generic data type as changing its type parameters to Any (see
                #  make_mypy_pattern_data))
                subject = self.get_temp_var()
                self.type_checking_decls.append(subject + " = " + item)
                if hide_from_checks:
                    self.type_checking_decls.append(item + " = _coconut_sentinel")
            elif self.shares_subject and not is_iterable:
                subject = self.get_temp_var()
                match_stmt = subject + " = " + item + "\n"
            else:
                subject = item
            match_stmt += "match " + shadow_subject(tokens, subject) + ":\n" + openindent
            lost_names = []
            for (pattern, case_names, irrefutable, other_names), name_checks, binds in zip(cases, self.case_name_checks, self.case_binds):
                missing_names = [name for name in new_names if name not in case_names]
                match_stmt += (
                    "case " + pattern + ":\n" + openindent
                    + bind_others(missing_names, other_names) + binds + "".join("assert " + cond + "\n" for cond in name_checks)
                    + closeindent
                )
                lost_names.extend(name for name in missing_names if (other_names is None or name in other_names) and name not in lost_names)
                if irrefutable:
                    break
            else:
                match_stmt += "case _:\n" + openindent + bind_others(new_names) + closeindent
            match_stmt += closeindent
            for cls, cls_var in class_vars.items():
                match_stmt = cls_var + " = " + cls + "\n" + match_stmt
            match_stmts.append(match_stmt)

            self.type_checking_shadow_info.append((tokens, bound[:num_bound], list(class_vars), item, subject != item, lost_names))
        self.type_checking_shadow_names = bound[len(old_names):]
        return "".join(match_stmts), self.type_checking_shadow_names

    def raising_checks(self, get_raise_stmt):
        """Get the code of this matcher's own checks and defs if get_raise_stmt() is what to do if any of the checks fails."""
        out = []
        # [(the parameter that the checks are for, [check, ...]), ...] for the checks since the last def
        param_checks = []

        def end_checks():
            """Finish param_checks."""
            for param, checks in param_checks:
                failed = "not (" + paren_join(checks, "and") + ")"
                failed = double_not_regex.sub(lambda match: "".join(group or "" for group in match.groups()), failed)
                left_out = [self.left_out_checks[check][1] for check in checks if check in self.left_out_checks]
                raise_stmt = get_raise_stmt(left_out=left_out[0] if left_out else None)
                out.append(self.mark_param_lines("if " + failed + ":\n" + openindent + raise_stmt + closeindent, param))
            del param_checks[:]

        for checks, defs in self.checkdefs:
            for check in checks:
                param = self.params.get(check)
                # (this doesn't depend on whether they're on the same line, so that what's compiled doesn't depend on that)
                if not param_checks or param_checks[-1][0] != param:
                    param_checks.append((param, []))
                param_checks[-1][1].append(check)
            if defs:
                end_checks()
                out += [self.mark_param_lines(def_item + "\n", self.params.get(def_item)) for def_item in defs]
        end_checks()
        return "".join(out)

    def left_out_code(self, checks):
        """Get the code that goes after the block for the given checks to remember if they failed because of the fields that a data
        pattern leaves out, if any of them can (which doesn't cost anything if they pass)."""
        # (a child's checks failing doesn't mean that what it's a child of can't match)
        if self.left_out_var is None or self.is_child:
            return ""
        for check in checks:
            if check in self.left_out_checks:
                failed, left_out = self.left_out_checks[check]
                self.left_out_used = True
                return handle_indentation(
                    """
elif not TYPE_CHECKING and {failed}:
    {check_var} = None
    {left_out_var} = {left_out}
                    """,
                    add_newline=True,
                ).format(
                    failed=failed,
                    check_var=self.check_var,
                    left_out_var=self.left_out_var,
                    left_out=left_out,
                )
        return ""

    def out(self, old_rules_flag=None, body=None, get_raise_stmt=None, is_func=False):
        """Return pattern-matching code assuming check_var starts False.

        If get_raise_stmt is passed, what it returns is what to do if anything doesn't match, which is done right there, in which
        case check_var is only used for or patterns and searches. (That's faster, makes the error show the line of the parameter
        that didn't match, and lets type checkers see that everything after this has matched.) Its left_out argument is what
        MatchError needs to say that a data pattern can't match because of the fields that it leaves out, or None.

        If body is passed, it's put where it runs once everything has matched, in the same block as what binds the names, which
        is faster than putting it in one after this, but type checkers then only know what the names are in it.

        is_func is whether this is the matcher of a pattern-matching function (see share_iterators).

        If old_rules_flag is passed, this matcher is a child matcher, and old_rules_flag will be set to True
        if this matcher succeeds using Coconut's old sequence matching rules. Otherwise, this matcher
        is the top-level matcher and will issue a deprecation warning if it succeeds using those rules."""
        out = []
        raise_stmt = None if get_raise_stmt is None else get_raise_stmt()
        old_rule_conds = self.old_rule_conds[:]
        if not self.is_child and not self.iterators_shared:
            shared_iterators = share_iterators(self.comp, [self], is_func=is_func)
            if shared_iterators is None:
                pass
            elif is_func:
                # (which has to come after what gets function_match_error_var)
                self.replace_code([(self.setup_code, self.setup_code.rstrip("\n") + "\n" + shared_iterators.setup_code())])
            else:
                out.append(shared_iterators.setup_code())

        # remember what the names that might get assigned before this fails were
        old_vars = []
        if self.can_be_retried or not self.is_child and not self.names_are_new:
            to_restore = self.names_to_restore()
            if self.names_are_new and to_restore:
                # (what's tried next assigns all the others, or else the whole match fails)
                unsure_names = self.get_top_matcher().get_unsure_names()
                to_restore = [name for name in to_restore if name in unsure_names]
            old_vars = [(name, self.outer_vars.get(name) or self.get_temp_var()) for name in to_restore]
        for name, old_var in OrderedDict(old_vars + list(self.outer_vars.items())).items():
            out.append(
                handle_indentation(
                    """
try:
    {old_var} = {name}
except _coconut.NameError:
    {old_var} = _coconut_sentinel
                    """ if name in self.outer_vars else """
if not TYPE_CHECKING:
    try:
        {old_var} = {name}
    except _coconut.NameError:
        {old_var} = _coconut_sentinel
                    """,
                    add_newline=True,
                ).format(old_var=old_var, name=name)
            )

        # type checkers can't tell that the names are always bound when the match succeeds,
        #  so for them, the names start out bound (to _coconut_sentinel, which they see as Any)
        #  (after type_checking_setup and type_checking_decls, in the same block, since each if TYPE_CHECKING block slows
        #  down matching; it's made at the end, once the children have found their decls)
        type_checking_ind = len(out)
        out.append("")

        # match checkdefs setting check_var
        closes = ""
        # (whether type checkers might not run the current block of checks, which they always run when all the checks
        #  around it are ones like '(TYPE_CHECKING or <condition>)')
        type_checkers_skip = False
        conditional_defs = []
        for checks, defs in self.checkdefs if raise_stmt is None else ():
            if checks:
                out.append("if " + paren_join(checks, "and") + ":\n" + openindent)
                closes = closeindent + self.left_out_code(checks) + closes
                if not all(type_checkers_always_pass(check) for check in checks):
                    type_checkers_skip = True
            if defs:
                out.append("\n".join(defs) + "\n")
                if type_checkers_skip:
                    conditional_defs.extend(defs)
        out.append(self.check_var + " = True\n" + closes if raise_stmt is None else self.raising_checks(get_raise_stmt))
        after_checks_ind = len(out)
        hidden_child_outs = []

        # handle children
        for children, (_, child_matches) in zip(self.child_groups, self.child_group_matches):
            internal_assert(children, "got child group with no children", self.child_groups)

            # handle parameterized child groups
            if isinstance(children[0], str):
                parameterization, child = children
                child_flag = self.init_child_old_rules_flag(child, out, old_rule_conds)
                match_children = handle_indentation(
                    """
{check_var} = False
{parameterization}:
    {child_checks}
    if {check_var}:
        break
                    """ + ("""
if not {check_var}:
    break
                    """ if child.ends_outer_search else ""),
                    add_newline=True,
                ).format(
                    check_var=self.check_var,
                    parameterization=parameterization,
                    child_checks=child.out(child_flag).rstrip(),
                )

            # handle normal child groups
            elif children[0].negated_match is not None:
                child, = children
                match_children = (
                    self.check_var + " = False\n"
                    + child.out()
                    + self.check_var + " = not " + self.check_var + "\n"
                )

            else:
                child_flags = [self.init_child_old_rules_flag(child, out, old_rule_conds) for child in children]
                child_outs = [child.out(child_flag) for child, child_flag in zip(children, child_flags)]
                hidden_child_outs.extend(
                    child_out for child, child_out in zip(children, child_outs) if child.hidden_from_type_checkers
                )
                children_checks = "".join(
                    handle_indentation(
                        """
if not {check_var}{hide_from_type_checkers}:
    {child_out}
                        """,
                        add_newline=True,
                    ).format(
                        check_var=self.check_var,
                        # hide the whole child, including everything checked after its first level
                        #  (which can use names it defines), not just the child's first-level checks
                        hide_from_type_checkers=" and not TYPE_CHECKING" if child.hidden_from_type_checkers else "",
                        child_out=child_out,
                    ) for child, child_out in zip(children, child_outs)
                )
                match_children = self.check_var + " = False\n" + children_checks

            if raise_stmt is None:
                out.append("if " + self.check_var + ":\n" + openindent + match_children + closeindent)
            else:
                # (more than one parameter can be matched by the same children; see match_in_children)
                params = set(param for _, _, _, param in child_matches)
                out.append(self.mark_param_lines(
                    match_children + "if " + self.check_var + " is False:\n" + openindent + raise_stmt + closeindent,
                    params.pop() if len(params) == 1 else None,
                ))

        # restore names that got assigned if this fails (names that didn't exist before stay assigned in code that has to work on
        #  Python 2, where it's a syntax error to delete a name that's used by a function inside of the one that it's in)
        for name, old_var in old_vars:
            out.append(
                handle_indentation(
                    """
if not {check_var} and not TYPE_CHECKING:
    {name} = {old_var}
    if {old_var} is _coconut_sentinel:
        del {name}
                    """ if self.comp.target.startswith("3") else """
if not {check_var} and not TYPE_CHECKING and {old_var} is not _coconut_sentinel:
    {name} = {old_var}
                    """,
                    add_newline=True,
                ).format(check_var=self.check_var, old_var=old_var, name=name)
            )

        # commit variable definitions (once this has matched, all of them have been set)
        #  (type_checking_shadow binds all of them again if use_mypy_types, so then type checkers don't see this, since MyPy could see
        #  what a name gets set to here as not narrowed to what the pattern that it's bound to checks, which it'd say is an error)
        name_set_code = "".join(name + " = " + self.get_set_name_var(name) + "\n" for name in self.names if not name.startswith(reserved_prefix))
        top_matcher = self.get_top_matcher()
        hide_name_sets = self.comp.use_mypy_types and top_matcher.include_type_checking_shadow and not top_matcher.hidden_from_all_type_checkers
        if hide_name_sets and name_set_code and (raise_stmt is not None or body is not None):
            name_set_code = "if not TYPE_CHECKING:\n" + openindent + name_set_code + closeindent
        if raise_stmt is not None:
            out.append(name_set_code)
        elif body is not None:
            out.append("if " + self.check_var + ":\n" + openindent + name_set_code)
        elif name_set_code:
            out.append(
                "if " + self.check_var + (" and not TYPE_CHECKING" if hide_name_sets else "") + ":\n"
                + openindent + name_set_code + closeindent
            )

        # show type checkers more precise types for the names bound at the top level
        if not self.is_child and self.include_type_checking_shadow and not self.hidden_from_all_type_checkers:
            out.append(self.type_checking_shadow())

        # handle guards
        facts_code = "if not TYPE_CHECKING:\n" + openindent + "".join(self.facts_after_guards) + closeindent if self.facts_after_guards else ""
        if self.names_to_view:
            out.append(self.shared_iterators.view_code(
                self.names_to_view,
                self.definite_names(),
                self.check_var if raise_stmt is None and body is None else None,
            ))
        guards = paren_join(self.guards, "and")
        if self.hides_guards:
            # (MyPy also checks the side of a conditional expression that TYPE_CHECKING rules out, but not that of an and)
            guards = (
                "TYPE_CHECKING and _coconut.bool() or not TYPE_CHECKING and " if self.comp.use_mypy_types
                else "_coconut.bool() if TYPE_CHECKING else "
            ) + ("(" + guards + ")" if len(self.guards) == 1 else guards)
        if self.guards and raise_stmt is not None:
            raise_if_failed = "if not (" + guards + "):\n" + openindent + raise_stmt + closeindent
            out.append(raise_if_failed if self.guard_ln_marker is None else self.comp.mark_lines(raise_if_failed, self.guard_ln_marker))
        elif self.guards and body is not None:
            out.append("if " + guards + ":\n" + openindent)
        elif self.guards:
            out.append(
                handle_indentation(
                    """
if {check_var} and not ({guards}):
    {check_var} = False
    {facts_code}
                    """,
                    add_newline=True,
                ).format(
                    check_var=self.check_var,
                    guards=guards,
                    facts_code=facts_code,
                )
            )

        # what's left of the iterators that patterns looked at has to be put back together before anything uses it
        if self.shared_iterators is not None:
            out.append(self.shared_iterators.finish_code(
                self.names_to_finish,
                self.definite_names(),
                self.check_var if raise_stmt is None and body is None else None,
            ))

        # the code after the checks (that of the children, the shadow, and the guards) only runs when they all pass, which
        #  type checkers can't tell, so the temporary variables that the checks define and it reads get declared first
        #  (unless type checkers always see them defined, since the checks around them always pass for type checkers)
        #  (and those that only the code of children hidden from type checkers reads don't need to be)
        after_checks = "".join(out[after_checks_ind:])
        for hidden_child_out in hidden_child_outs:
            after_checks = after_checks.replace(hidden_child_out, "", 1)
        self.escaping_temp_decls = []
        for def_item in conditional_defs:
            for def_line in def_item.splitlines():
                assigned_name_match = assigned_name_regex.match(def_line)
                if assigned_name_match is None:
                    continue
                temp_var = assigned_name_match.group(1)
                if (
                    temp_var in self.comp.temp_var_bases
                    and has_name(temp_var, after_checks)
                ):
                    # (only a variable's first definition can have a type comment)
                    untyped_def_line, _, type_comment = def_line.partition(" #")
                    if type_comment:
                        out[:after_checks_ind] = [code.replace(def_line, untyped_def_line) for code in out[:after_checks_ind]]
                    self.escaping_temp_decls.append(temp_var + " = " + self.get_unmatched() + (" #" + type_comment if type_comment else ""))

        # have type checkers report sequence patterns for strings, right before the checks if type checkers already get shown something
        #  there, and otherwise in place of the check for the old sequence matching rules, so that it never makes matching slower
        #  (what a function's parameters match only has a type in a typed case def, which make_case_code checks)
        check_text_first = bool(self.type_checking_setup or self.all_names())
        text_checks = []
        if not self.is_child and not self.hidden_from_all_type_checkers and self.could_match_text and raise_stmt is None and body is None:
            text_checks = [
                text_check(item, in_expr=not check_text_first)
                for tokens, item in self.top_level_matches if matches_as_sequence(tokens) and shadow_subject_regex.match(item)
            ]
        nested_text_checks = ""
        if check_text_first and not self.is_child and not self.hidden_from_all_type_checkers and self.could_match_text and raise_stmt is None and body is None:
            nested_text_checks = "".join(self.nested_text_checks(tokens, item) for tokens, item in self.top_level_matches if shadow_subject_regex.match(item))

        # handle use of old sequence matching rules (which type checkers don't need to see)
        if old_rule_conds:
            out.append(
                handle_indentation(
                    """
if {matched}{old_rules_used}:
    {on_old_rules}
                    """,
                    add_newline=True,
                ).format(
                    matched=self.check_var + " and " if raise_stmt is None else "",
                    old_rules_used=(
                        "({text_check} if TYPE_CHECKING else {old_rule_conds})" if text_checks and not check_text_first
                        else "not TYPE_CHECKING and ({old_rule_conds})"
                    ).format(
                        text_check=" or ".join(text_checks),
                        old_rule_conds=" or ".join(old_rule_conds),
                    ),
                    on_old_rules=(
                        self.old_rules_warning() if old_rules_flag is None
                        else old_rules_flag + " = True"
                    ),
                )
            )

        if body is not None:
            out.append(body + "\n" + closeindent)
            if self.guards:
                out.append("else:\n" + openindent + self.check_var + " = False\n" + facts_code + closeindent * 2)

        if not self.is_child and not self.hidden_from_all_type_checkers:
            hidden_names = self.names_hidden_from_type_checkers()
            type_checking_lines = self.type_checking_setup + (text_checks if check_text_first else []) + self.all_type_checking_decls(hidden_names=hidden_names)
            # (MyPy first sees the names declared with the types the shadow gives them, if they're declared here)
            declarations = self.names_declaration
            if declarations is None:
                declarations = ""
                if self.include_type_checking_shadow and self.comp.use_mypy_types:
                    assigned_name_matches = [assigned_name_regex.match(line) for line in type_checking_lines]
                    declared = set(assigned_name_match.group(1) for assigned_name_match in assigned_name_matches if assigned_name_match is not None)
                    declarations = type_checking_declarations([self], unavailable=self.names_assigned_by_checks() - declared)
            names_lines = []
            if self.all_names():
                any_names = hidden_names.union(self.old_valued_names())
                names_lines = [name + " = " + self.get_unmatched(name in any_names) for name in self.all_names()]
            if type_checking_lines or declarations or names_lines:
                out[type_checking_ind] = (
                    "if TYPE_CHECKING:\n" + openindent
                    + "".join(line + "\n" for line in type_checking_lines)
                    + nested_text_checks
                    + declarations
                    + "".join(line + "\n" for line in names_lines)
                    + closeindent
                )

        return "".join(out)

    def names_assigned_by_checks(self):
        """Get the names that the defs of this matcher and its children assign."""
        names = set()
        for _, defs in self.checkdefs:
            for def_item in defs:
                for line in def_item.splitlines():
                    assigned_name_match = assigned_name_regex.match(line)
                    if assigned_name_match is not None:
                        names.add(assigned_name_match.group(1))
        for child in self.iter_children():
            names.update(child.names_assigned_by_checks())
        return names

    def init_child_old_rules_flag(self, child, out, old_rule_conds):
        """If child might use old sequence matching rules, get a flag for it to set,
        initialize that flag, and register it in old_rule_conds."""
        if not child.uses_old_rules():
            return None
        child_flag = self.get_temp_var()
        out.append(child_flag + " = False\n")
        old_rule_conds.append(child_flag)
        return child_flag

    def matched_lines(self):
        """Get the lines of code that show type checkers what's known about what's being matched (see subject_check) and about what
        names are bound to once this has matched. (They see most names as what the checks narrowed them to, but not those that other
        patterns match the same thing as, since what those check is put in a variable of its own. MyPy sees them as Any.)"""
        lines = narrowing_lines(self.subject_check)
        if not self.comp.use_mypy_types:
            for tokens, _ in self.top_level_matches:
                for name, cond in bound_name_conds(tokens, self.comp.data_type_fields).items():
                    if name not in self.type_checking_shadow_names:
                        lines += narrowing_lines(cond)
        return lines

    def matched_asserts(self, kwd="if"):
        """Get code that shows type checkers what's known once this has matched: matched_lines, and what the guards tell them
        about the types of things (e.g. that x is an int after 'if isinstance(x, int)'), to go at the start of the code that
        runs when the match succeeds (since, at runtime, those are only checked once, in the code that sets check_var, which
        they can't see through)."""
        lines = self.matched_lines()
        if self.guards:
            guards = paren_join(self.guards, "and")
            # (unlike the 'if' of a guard, an assert needs parentheses around an assignment expression)
            lines.append("assert " + ("(" + guards + ")" if has_assignment_expr(guards) else guards))
        return type_checking_block(lines, kwd)

    def guards_for_type_checkers(self):
        """Get matched_asserts with the line number of the pattern."""
        return self.comp.mark_lines_with_ln(self.matched_asserts(), lineno(self.loc, self.original))

    def build(self, stmts=None, set_check_var=True, invert=False, declare_check_var=False, set_check_var_only=False, else_suite=None, unmatched_lines=()):
        """Construct code for performing the match then executing stmts, and else_suite, if given, otherwise (or just for setting
        check_var, if set_check_var_only). unmatched_lines are the lines of code that type checkers should see if it fails."""
        out = []
        if set_check_var:
            out.append(
                self.check_var + " = False"
                + (self.comp.wrap_comment(" type: _coconut.bool") if declare_check_var else "")
                + "\n"
            )
        if set_check_var_only:
            return "".join(out)
        out.append(self.out())
        if stmts is not None:
            stmts = "".join(stmts)
            get_asserts = [self.matched_asserts, partial(type_checking_block, unmatched_lines)]
            if invert:
                get_asserts.reverse()
            stmts_asserts, else_asserts = get_asserts
            header = "if " + ("not " if invert else "") + self.check_var + ":\n" + openindent
            out.append(header + self.comp.mark_lines_with_ln(stmts_asserts(), lineno(self.loc, self.original)) + stmts + closeindent)
            if else_suite is not None:
                out.append("else" + self.comp.put_in_block(else_suite, else_asserts(), ":"))
            # (without an else, the guards aren't needed)
            elif not invert or self.matched_lines():
                # (which has to have the last line number before it, since the line number after that is what comes after it)
                out.append(self.comp.mark_lines_with_ln(else_asserts(kwd="elif"), self.comp.last_ln_in(stmts, lineno(self.loc, self.original))))
        return "".join(out)

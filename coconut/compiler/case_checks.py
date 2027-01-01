#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Type-checker-only code for checking what the cases of typed case defs do.

What a typed case def compiles to takes anything, and binds what its patterns do in ways that type checkers can't follow, so
type checkers don't see it at all, only a function for each type(...) signature (see Compiler.base_case_funcdef_handle). For
them to check the cases, the body of each of those has the code of all the cases that the signature can reach, each where the
case's patterns have matched that function's own parameters, like this for 'case(Leaf(n), k if n > 0) = n + k':

    match tree:
        case Leaf(n):
            if n > 0:
                k = num
                return n + k

What gets past that is what the next case is checked with, so a case that doesn't handle everything that the code for its
patterns lets through also gets a condition that could be anything. Below Python 3.10, which has no match statement, the
patterns become conditions instead, which can only express some of them. Either way, anything that can't be expressed is an
Any, so that nothing gets reported unless it's really wrong, and so is anything that we know more about than type checkers do,
since they don't know everything that the cases before handle (see CaseChecks).

With several signatures, each case is only checked for the ones that it could be for. That goes by the class (or literal) that
the case needs each argument to be: _coconut.match_must_fit makes the rest of the case unreachable for a signature whose
type for the parameter doesn't have anything to do with that class (which type checkers would otherwise take for a subclass of
both), and _coconut.match_must_be_first makes it unreachable for one that comes after another signature that already takes it
(or a match statement does the same; see case_checks_code). A case that finds out which signature it's for in some other way,
such as with a function that it calls in its guard, isn't checked, and neither are those after it that could then only be for
some of the signatures (see SignatureSeparator.get_reach). The same goes for one that finds that out from something in an
argument (see SignatureSeparator.unsure_conds).

Data patterns that never match get reported in the same way as in a match statement (see Matcher.data_patterns_to_check), once,
at the start of the body of the first signature. So do functions in view patterns that can't be called with one argument (see
Matcher.view_funcs).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import OrderedDict

from coconut.constants import (
    openindent,
    closeindent,
    reserved_prefix,
    unwrapper,
    self_match_types,
    wildcard,
)
from coconut.util import (
    lazy_regex,
    memoize,
)
from coconut.compiler.matching import (
    const_code,
    get_match_names,
    get_all_match_names,
    matches_as_sequence,
    shadow_subject,
    text_check,
    python_str_pattern_regex,
)
from coconut.compiler.util import split_at_top_level
from coconut.compiler.exhaustiveness import (
    NOTHING,
    Unanalyzable,
    combine_names,
    dotted_name_regex,
    fields_func,
    fields_tuple_func,
    implied_checks,
    handled_checks,
    excluded_checks,
    excluded_cond,
    is_literal,
    pattern_coverage,
    pattern_names,
    sequence_parts,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# what the parameters of the type signatures are called while the variables of the cases get renamed
param_prefix = reserved_prefix + "_param_"
param_regex = lazy_regex(r"\b" + param_prefix + r"(\w+)", re.U)

# one of the arguments that a starred parameter gets, once the parameter has been removed
starred_index_regex = lazy_regex(r"(?:\[\d+\])?\Z")

# names that the pattern of a case statement uses, rather than binds
pattern_use_regex = lazy_regex(r"(?<![\w.])[^\W\d]\w*(?=\s*[.(])", re.U)

# getting an item of what a sequence pattern matches
index_regex = lazy_regex(r"(?<!\))\[-?[0-9]+\]")

# what type checkers see as an Any, and one that they can't narrow
any_value = "_coconut_sentinel"
any_item = any_value + "()"

# what type checkers can't see the value of
unknown_cond = "_coconut.bool()"

# what hides that something isn't a type from Pyright, but not that it isn't defined
type_ignore_pyright = " pyright: ignore[reportGeneralTypeIssues, reportInvalidTypeForm]"

# what runs for a case that isn't checked for a signature
unchecked_body = "raise _coconut.NotImplementedError"

# calls that check something that isn't just a name for what might be only for one of the signatures
type_check_regex = lazy_regex(r"\b(?:isinstance|issubclass|callable|hasattr)\)?\((?![^\W\d]\w*\s*[,)])", re.U)

# arguments that are just a name, other than the one of len, which could be ones of a function that checks for that
name_arg_regex = lazy_regex(r"(?<!\blen)[(,]\s*(?:[^\W\d]\w*=)?([^\W\d]\w*)\s*(?=[,)])", re.U)

# names that get compared to something, which could be what only one of the signatures allows
compared_name_regex = lazy_regex(
    r"(?<![\w.])([^\W\d]\w*)(?=\s*(?:[=!]=|(?:not\s+)?in\b|is\b(?!\s+(?:not\s+)?None\b)))|(?:[=!]=|\bis(?:\s+not)?)\s*(?!None\b)([^\W\d]\w*)\b(?!\s*[.(\[])", re.U,
)

# calls that check for something that type checkers know that they do (though if it's not that, they think that it could still be
#  an instance of a subclass of that and what it's supposed to be)
known_check_regex = lazy_regex(r"(?<!\bnot )\b(?:_coconut\.)?\(?(?:isinstance|issubclass|callable)\)?\([^\W\d]\w*\s*(?=[,)])", re.U)

# what makes only one of several conditions have to be true
or_regex = lazy_regex(r"\bor\b|\bif\b", re.U)

# lines of code that do something only if a condition is true
cond_line_regex = lazy_regex(r"^.*\b(?:if|elif|while|and|or|assert|match|case)\b.*$", re.U | re.M)

# the conditions of if statements, names in those, and what makes one compare something to a number
if_line_regex = lazy_regex(r"^[ \t" + openindent + closeindent + r"]*(?:if|elif)\b(.*)$", re.U | re.M)
name_regex = lazy_regex(r"(?<![\w.])[^\W\d]\w*", re.U)
number_check_regex = lazy_regex(r"[<>]|[=!]=\s*-?[0-9]")

# functions in code, which type checkers could see the types of what's outside of them differently in (see any_if_misfit_code)
own_scope_regex = lazy_regex(r"\b(?:def|lambda)\b")

# code that could still be checked when it's unreachable (see case_checks_code)
own_flow_regex = lazy_regex(r"\b(?:def|lambda)\b|^[ \t" + openindent + closeindent + r"]*(?:async[ \t]+)?(?:for|while)\b", re.M)

# a guard that checks that something is an instance of a class
isinstance_guard_regex = lazy_regex(r"(?:_coconut\.)?\(?isinstance\)?\(([^\W\d]\w*(?:\.[^\W\d]\w*)?), ([^\W\d][\w.]*)\)(?:\Z| and (?!.*\b(?:or|if|lambda)\b))", re.U)

# what a guard checks what type something is with
narrowing_regex = lazy_regex(r"\b(?:isinstance|issubclass|callable)\b|\bis (?:not )?None\b", re.U)

# a name that something checks the class of
isinstance_name_regex = lazy_regex(r"\b(?:isinstance|issubclass|callable)\)?\(+([^\W\d]\w*)\b", re.U)

# a guard that only checks that something is None
none_guard_regex = lazy_regex(r"([^\W\d]\w*(?:\.[^\W\d]\w*)?) is None\Z", re.U)

# the same, but for something not being None, or an instance of a class
not_none_guard_regex = lazy_regex(r"([^\W\d]\w*(?:\.[^\W\d]\w*)?) is not None\Z", re.U)
not_isinstance_guard_regex = lazy_regex(r"\(?not (?:_coconut\.)?\(?isinstance\)?\(([^\W\d]\w*(?:\.[^\W\d]\w*)?), ([^\W\d][\w.]*)\)\)?\Z", re.U)

# [(regex for a guard that says what something is, whether it says what it isn't instead), ...]
known_guards = (
    (isinstance_guard_regex, False),
    (none_guard_regex, False),
    (not_isinstance_guard_regex, True),
    (not_none_guard_regex, True),
)

# annotations that allow anything, and ones that allow anything for part of what they're for
any_type_regex = lazy_regex(r"(?:.*\|)?\s*(?:[\w.]+\.)?Any\s*(?:\|.*)?\Z", re.U | re.S)
partly_any_regex = lazy_regex(r"\bAny\b", re.U)

# annotations that there's nothing to narrow in
simple_type_regex = lazy_regex(
    r"(?:_coconut\.)?(?:int|str|float|bool|bytes|complex)\Z|(?:[\w.]+\.)?(?:[Ll]ist|[Dd]ict|[Ss]et|Sequence|Iterable|Iterator|Mapping|Callable)\[[^|]*\]\Z",
    re.U,
)

# the annotation that T[] compiles to
sequence_type_regex = lazy_regex(r"(?:[\w.]+\.)?Sequence\[([\w.]+)\]\Z", re.U)

# annotations that aren't for strings, and ones that are for any of several types
not_text_type_regex = lazy_regex(
    r"(?:[\w.]+\.)?(?:[Tt]uple|[Ll]ist|[Dd]ict|(?:[Ff]rozen)?[Ss]et)(?:\[.*\])?\Z|(?:_coconut\.)?(?:None|int|float|bool|complex)\Z", re.U | re.S,
)
union_type_regex = lazy_regex(r"(?:[\w.]+\.)?(Union|Optional)\[(.*)\]\Z", re.U | re.S)

# the constants that type checkers can narrow something to not being, and what checking for one of those looks like (see CaseChecks)
narrowed_consts = ("None", "True", "False")
none_check = ("value", ("None",))

# the classes that a constant that a check is for could be an instance of, where the last of these is for ones that aren't literals
literal_classes = (
    (lazy_regex(r"[bB]'"), ("bytes", "bytearray", "py_bytes")),
    (lazy_regex(r"[rRuU]*'"), ("str", "py_str")),
    (lazy_regex(r"-?[0-9.]|(?:True|False)\Z"), ("bool", "int", "py_int", "float")),
    (lazy_regex(r""), self_match_types),
)


def is_known_literal(const):
    """Whether the given constant, as Compiler.const_value returns it, is a literal, which isn't equal to any other one."""
    return any(regex.match(const) for regex, _ in literal_classes[:-1])


# classes for which it doesn't say anything about what type something else is that a case handles only some of their instances
unnarrowed_classes = ("bool", "bytearray", "bytes", "float", "int", "py_int", "str", "py_str")

# what doesn't say anything about which type an annotation is for, and the names of the types that have another name in typing
type_module_regex = lazy_regex(r"\A(?:_coconut\.)?(?:typing\.)?(?=\w+\Z)", re.U)
typing_builtins = {
    "Dict": "dict",
    "FrozenSet": "frozenset",
    "List": "list",
    "Set": "set",
    "Tuple": "tuple",
}
# built-in classes that can have type arguments, which isinstance never takes
builtin_generic_types = ("dict", "frozenset", "list", "set", "tuple", "type")

# several classes in parentheses
class_tuple_regex = lazy_regex(r"\(((?:[^\W\d][\w.]*,\s*)+(?:[^\W\d][\w.]*)?)\)\Z", re.U)

# annotations for which what's in *args and **kwargs isn't all of one type
unpacked_args_regex = lazy_regex(r"\bUnpack\b|:\s*\*|\.(?:kw)?args\b", re.U)

# -----------------------------------------------------------------------------------------------------------------------
# ARGUMENTS:
# -----------------------------------------------------------------------------------------------------------------------


def bind_case_args(signature, case_args, unpacked, str_of):
    """Work out what each pattern of a case of a case def matches in the calls that the given type signature allows and that
    the case takes, going by how the arguments are passed, as Matcher.match_function does at runtime.

    signature is what case_def_exhaustiveness_tree takes, case_args is what split_args_list gives for the case, unpacked is
    whether what's in the signature's *args and **kwargs isn't all of one type, and str_of(name) gets the code for a string.

    Returns ([(pattern, the code for what it matches, or None if that isn't known, the same, but only for arguments that are passed
    by position where they can be), ...], whether the case takes every call that the signature allows, other than in which optional
    arguments are passed, {the name of an optional parameter: whether the case needs it to be passed, or not to be, or the name of
    the signature's *args: (the least that have to be passed for it, the most that can be, or None)}, {the code for each argument that the case has a
    default for and that doesn't have to be passed: that default's tokens}), or None if it doesn't take any of them."""
    sig_pos_params, sig_star_param, sig_kwd_params, sig_dubstar_param = signature
    pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = case_args
    pos_args = pos_only_args + req_args + default_args
    optional_params = dict([(name, optional) for name, optional, _ in sig_pos_params] + list(sig_kwd_params))
    kwd_names = [name for name, _, pos_only in sig_pos_params if not pos_only] + [name for name, _ in sig_kwd_params]
    # the parameters that no pattern has taken yet
    left = [name for name, _, _ in sig_pos_params] + [name for name, _ in sig_kwd_params]
    takes_all = True
    bound = []
    needs_passed = OrderedDict()
    defaults = OrderedDict()

    def take_param(name):
        """Get the code for what a pattern that takes the given parameter matches (assuming that the parameter's type allows any
        default that the pattern has)."""
        if name not in left:
            return None
        left.remove(name)
        return param_prefix + name

    # the names and default of each pattern that only gets an argument that's passed by keyword
    by_keyword = [
        (get_match_names(match), default)
        for match, default in [arg if isinstance(arg, tuple) else (arg, None) for arg in pos_args[len(sig_pos_params):]] + list(kwd_only_args)
    ] if sig_star_param is None else []
    # all the names that the case takes arguments passed by keyword for
    names_taken = [
        name for match in [arg[0] if isinstance(arg, tuple) else arg for arg in req_args + default_args + list(kwd_only_args)]
        for name in get_match_names(match)
    ]

    # the parameters that have to be passed by position for the pattern for them to get anything
    needed_by_pos = [
        name for i, ((name, _, _), arg) in enumerate(zip(sig_pos_params, pos_args))
        if not isinstance(arg, tuple) and (i < len(pos_only_args) or name not in get_match_names(arg))
    ]

    for i, arg in enumerate(pos_args):
        item_by_pos = None
        match, default = arg if isinstance(arg, tuple) else (arg, None)
        names = [] if i < len(pos_only_args) else get_match_names(match)
        own_name = sig_pos_params[i][0] if i < len(sig_pos_params) else None
        other_names = [
            name for name in names
            if name in kwd_names and name != own_name and name not in needed_by_pos and (own_name is not None or name in left)
        ]
        if own_name is not None:
            # (an argument can only be passed by position or by keyword, so if another pattern gets it when it's passed by
            #  keyword, then only one of the two patterns can get anything)
            keyword_defaults = [kwd_default for kwd_names_taken, kwd_default in by_keyword if own_name in kwd_names_taken and own_name in kwd_names]
            if None in keyword_defaults:
                if default is None:
                    return None
            else:
                item = item_by_pos = take_param(own_name)
                if default is not None:
                    defaults[item] = default
                elif optional_params[own_name]:
                    needs_passed[own_name] = True
            # (a pattern named after another parameter can only get that if what's for its own parameter goes somewhere else)
            if not optional_params[own_name] and own_name not in names_taken and dubstar_arg is None:
                other_names = []
            if other_names or keyword_defaults:
                # (passing the arguments by keyword gives the patterns something else than passing them by position does)
                item = None
                takes_all = False
        elif other_names:
            item = take_param(other_names[0])
        elif sig_star_param is not None:
            item_by_pos = None if unpacked else param_prefix + sig_star_param + "[" + str(i - len(sig_pos_params)) + "]"
            item = item_by_pos if default is None else None
            if default is not None and item_by_pos is not None:
                defaults[item_by_pos] = default
            takes_all = False
        elif default is not None:
            item = None
        elif sig_dubstar_param is not None and names:
            item = None if unpacked else param_prefix + sig_dubstar_param + "[" + str_of(names[0]) + "]"
            takes_all = False
        else:
            return None
        bound.append((match, item, item if item is not None else item_by_pos))

    if star_arg is not None:
        rest = [(name, optional) for name, optional, _ in sig_pos_params[len(pos_args):]]
        case_kwd_names = [name for match, _ in kwd_only_args for name in get_match_names(match)]
        item = None
        if not (rest and dubstar_arg is not None) and not any(optional or name in case_kwd_names for name, optional in rest):
            parts = []
            if rest:
                parts.append("(" + ", ".join(param_prefix + name for name, _ in rest) + ",)")
            if sig_star_param is not None:
                num_taken = len(pos_args) - len(sig_pos_params)
                parts.append(param_prefix + sig_star_param + ("[" + str(num_taken) + ":]" if num_taken > 0 else ""))
            if len(parts) != 1:
                item = "(" + " + ".join(parts) + ")"
            elif not unpacked or not parts[0].endswith("]"):
                item, = parts
        left = [name for name in left if name in case_kwd_names or name not in [rest_name for rest_name, _ in rest]]
        bound.append((star_arg, item, item))
    elif sig_star_param is not None:
        takes_all = False
    if sig_star_param is not None:
        star_args = pos_args[len(sig_pos_params):]
        needs_passed[sig_star_param] = len([arg for arg in star_args if not isinstance(arg, tuple)]), len(star_args) if star_arg is None else None

    takes_extras = False
    for match, default in kwd_only_args:
        names = get_match_names(match)
        param_names = [name for name in names if name in left and name in kwd_names]
        if param_names:
            item = take_param(param_names[0])
            if default is not None:
                defaults[item] = default
            elif optional_params[param_names[0]]:
                needs_passed[param_names[0]] = True
        elif sig_dubstar_param is not None:
            item = None if unpacked or default is not None else param_prefix + sig_dubstar_param + "[" + str_of(names[0]) + "]"
            takes_all = False
            takes_extras = True
        elif default is not None:
            item = None
        else:
            return None
        bound.append((match, item, item))

    if dubstar_arg is not None:
        item = param_prefix + sig_dubstar_param if sig_dubstar_param is not None and not left and not takes_extras else None
        bound.append((dubstar_arg, item, item))
    elif sig_dubstar_param is not None:
        takes_all = False
    elif not all(optional_params[name] for name in left):
        return None
    else:
        needs_passed.update((name, False) for name in left)
    return bound, takes_all, needs_passed, dict((item, default) for item, default in defaults.items() if optional_params.get(item[len(param_prefix):], True))


# -----------------------------------------------------------------------------------------------------------------------
# PATTERNS:
# -----------------------------------------------------------------------------------------------------------------------


def is_param(item):
    """Whether the given code for what's matched is just a parameter of the signature."""
    return param_regex.sub("", item) == ""


def strip_parens(tokens):
    """Get the pattern in any parentheses around the given one."""
    while "paren" in tokens:
        tokens, = tokens
    return tokens


def could_be_union(comp, cls_name):
    """Whether what the given name of a class in a pattern is for could be a union or a tuple of classes."""
    return cls_name not in comp.data_type_fields and cls_name not in self_match_types and not cls_name.startswith("_coconut.")


def infix_classes(tokens):
    """Get the classes (or tuples of them) that the given infix or isinstance pattern checks for, or None if it does anything
    else."""
    if "isinstance_is" in tokens:
        return tokens[1:]
    cls_names = []
    for infix_tok in tokens[1:]:
        if len(infix_tok) != 2 or infix_tok[0] not in ("isinstance", "_coconut.isinstance"):
            return None
        cls_names.append(infix_tok[1])
    return cls_names


def handles_what_it_shows(tokens, data_type_fields):
    """Whether the given pattern matches everything that the Python pattern that Matcher.python_pattern makes from it does (as far
    as we can tell, for a class that isn't defined in the same file), so that type checkers can narrow what's matched to
    what that doesn't match when the case doesn't match."""
    if "var" in tokens:
        return True
    if "paren" in tokens or "as" in tokens:
        return handles_what_it_shows(tokens[0], data_type_fields)
    if "or" in tokens:
        return all(handles_what_it_shows(match, data_type_fields) for match in tokens)
    if "and" in tokens:
        # (Python patterns have no and, so all but the first one that isn't a name get left out)
        return (
            len([match for match in tokens if "var" not in strip_parens(match)]) <= 1
            and all(handles_what_it_shows(match, data_type_fields) for match in tokens)
        )
    if "infix" in tokens or "isinstance_is" in tokens:
        cls_names = infix_classes(tokens)
        return (
            cls_names is not None and len(cls_names) == 1
            and dotted_name_regex.match(cls_names[0]) is not None
            and "var" in strip_parens(tokens[0])
        )
    if "is" in tokens or "const" in tokens:
        const, = tokens
        return const in ("None", "True", "False") or "const" in tokens and (is_literal(const) or "." in const and dotted_name_regex.match(const) is not None)
    if "data" in tokens or "class" in tokens or "data_or_class" in tokens:
        cls_name, matches = tokens
        try:
            if pattern_coverage(tokens, data_type_fields) == NOTHING:
                return False
        except Unanalyzable:
            pass
        return dotted_name_regex.match(cls_name) is not None and all(
            len(match_arg) in (1, 3) and handles_what_it_shows(match_arg[-1], data_type_fields)
            for match_arg in matches
        )
    if "implicit_tuple" in tokens:
        return all(handles_what_it_shows(match, data_type_fields) for match in tokens)
    if "sequence" in tokens:
        return all(
            "literal" in group and all(handles_what_it_shows(match, data_type_fields) for _, matches in group for match in matches)
            or "capture" in group and all("var" in match for match in group)
            for group in tokens
        )
    return False


def checks_anything(tokens):
    """Whether the given pattern checks something in a way that could be for anything."""
    if not any(kind in tokens for kind in ("var", "paren", "as", "and", "or")) and needed_types(tokens) is None:
        return True
    return any(not isinstance(toks, str) and checks_anything(toks) for toks in tokens)


def only_checks_classes(comp, tokens):
    """Whether the given pattern only checks for instances of some classes any of which could be a union, which type checkers can
    only narrow on with isinstance, not with a class pattern."""
    checks = [strip_parens(match) for match in tokens] if "or" in tokens else [tokens]
    cls_names = []
    for check in checks:
        while "as" in check or "and" in check:
            # (what only binds something doesn't check anything)
            parts = [part for part in map(strip_parens, check[:1] if "as" in check else check) if "var" not in part]
            if len(parts) != 1:
                return False
            check, = parts
        if "or" in check:
            return only_checks_classes(comp, check)
        elif ("data" in check or "class" in check or "data_or_class" in check) and not check[1]:
            cls_names.append(check[0])
        elif ("infix" in check or "isinstance_is" in check) and "var" in strip_parens(check[0]) and len(infix_classes(check) or ()) == 1:
            cls_names += infix_classes(check)
        elif not (("is" in check or "const" in check) and check[0] == "None"):
            return False
    return (
        all(dotted_name_regex.match(cls_name) is not None for cls_name in cls_names)
        and any(could_be_union(comp, cls_name) for cls_name in cls_names)
    )


def is_class_like(tokens):
    """Whether the given pattern is for an instance of a class or for a constant."""
    if "as" in tokens:
        return is_class_like(strip_parens(tokens[0]))
    return any(kind in tokens for kind in ("infix", "isinstance_is", "is", "const", "data", "class", "data_or_class"))


# what needed_types gives for a sequence pattern
sequence_need = ("class", "_coconut.abc.Sequence")

# {generic class that needed_types gives: (start of the code that checks whether a type is one of it, the most common classes that
#  inherit from it, for the types that are only sometimes one)}
generic_fits = {
    "_coconut.abc.Sequence": ("_coconut.sequence_fits(", ("_coconut.list", "_coconut.tuple")),
    "_coconut.abc.Mapping": ("_coconut.mapping_fits(", ("_coconut.dict",)),
}


def needed_types(tokens):
    """Get [("class" or "value", what everything that the given pattern matches is an instance of, or is, one of), ...], or None
    if it isn't known to be."""
    if "paren" in tokens or "as" in tokens:
        return needed_types(tokens[0])
    if "or" in tokens:
        needs = []
        for match in tokens:
            match_needs = needed_types(match)
            if match_needs is None:
                return None
            needs += [need for need in match_needs if need not in needs]
        return needs
    if "and" in tokens:
        for match in tokens:
            needs = needed_types(match)
            if needs is not None:
                return needs
        return None
    if "sequence" in tokens or "implicit_tuple" in tokens or "star" in tokens:
        return [sequence_need]
    if "dict" in tokens:
        return [("class", "_coconut.abc.Mapping")]
    if "string_sequence" in tokens:
        return [("class", "_coconut.str")]
    if "infix" in tokens or "isinstance_is" in tokens:
        for cls_name in infix_classes(tokens) or ():
            tuple_match = class_tuple_regex.match(cls_name)
            if tuple_match is not None:
                return [("class", name.strip()) for name in tuple_match.group(1).split(",") if name.strip()]
    needs = []
    for kind, value in implied_checks(tokens) or ():
        if kind == "class" and dotted_name_regex.match(value) is not None:
            needs.append(("class", value))
        elif kind in ("is", "==") and (value in ("None", "True", "False") or kind == "==" and is_literal(value)):
            needs.append(("value", value))
        else:
            return None
    return needs or None


def split_union_type(type_code):
    """Get the types that the given annotation is a union of (which is just the one type if it isn't a union)."""
    type_code = type_code.strip()
    if type_code.startswith("(") and split_at_top_level(type_code[1:], "", stop_at=")")[1] == len(type_code) - 2:
        return split_union_type(type_code[1:-1])
    parts, _ = split_at_top_level(type_code, "|")
    if len(parts) == 1:
        union = union_type_regex.match(type_code)
        if union is None:
            return [type_code]
        parts, _ = split_at_top_level(union.group(2), ",")
        if union.group(1) == "Optional":
            parts.append("None")
    return [sub_part for part in parts if part.strip() for sub_part in split_union_type(part)]


class TypePart(object):
    """One of the types that an annotation is a union of."""
    __slots__ = ("checks", "fields", "items")

    def __init__(self, checks, fields=(), items=()):
        # checks (see CaseChecks) that everything that's of the type passes, where ("type", name) is for something that we don't
        #  know anything else about
        self.checks = checks
        # [(name, type), ...] for the fields that it has
        self.fields = fields
        # the types of its items, or what the type of all of its items (or, for a dictionary, its values) is
        self.items = items

    def get_type(self, field):
        """Get the type of something in this, given as in CaseChecks, or None if we don't know it."""
        if isinstance(field, int):
            if not isinstance(self.items, (list, tuple)):
                return self.items
            return self.items[field] if -len(self.items) <= field < len(self.items) else None
        elif field.startswith("["):
            return None if isinstance(self.items, (list, tuple)) else self.items
        return dict(self.fields).get(field)


def with_type_args(type_text, params, args):
    """Replace the given names of type parameters in the given annotation with what they are, given the type arguments."""
    # (without any arguments, or with some that we can't follow, they could be anything)
    if len(args) != len(params) or any("*" in param or "[" in param for param in params):
        args = ["Any"] * len(params)
    replacements = dict(zip(params, args))
    return name_regex.sub(lambda match: replacements.get(match.group(0), match.group(0)), type_text) if params and type_text else type_text


def get_type_parts(comp, type_text, seen=()):
    """Get a TypePart for each of the types that the given annotation is a union of, as far as we know, where seen has the names
    of the type aliases that it's from."""
    parts = []
    for part in split_union_type(type_text):
        name, _, args = part.partition("[")
        name = type_module_regex.sub("", name.strip())
        args = [arg.strip() for arg in split_at_top_level(args, ",", stop_at="]")[0]] if args else []
        name = name if name in comp.data_type_fields else typing_builtins.get(name, name)
        params = comp.generic_type_params.get(name, ())
        if name == "None":
            parts.append(TypePart((none_check,)))
        elif name in comp.data_type_fields:
            fields = comp.data_type_fields[name]
            field_types = comp.data_type_field_types.get(name)
            checks = (("class", name),)
            if fields is None or field_types is None or any(field.startswith("*") for field in fields):
                parts.append(TypePart(checks))
            else:
                field_types = [with_type_args(field_type, params, args) for field_type in field_types]
                parts.append(TypePart(checks + (("sequence", (len(fields), True)),), tuple(zip(fields, field_types)), field_types))
        elif name in comp.union_variant_names:
            for variant in comp.union_variant_names[name]:
                parts += get_type_parts(comp, variant + ("[" + ", ".join(args) + "]" if args and params else ""), seen)
        elif name in comp.type_alias_types and name not in seen:
            parts += get_type_parts(comp, with_type_args(comp.type_alias_types[name], params, args), seen + (name,))
        elif name == "tuple":
            if len(args) == 2 and args[1] == "...":
                parts.append(TypePart((("class", name),), items=args[0]))
            elif not args or any("*" in arg or "Unpack[" in arg for arg in args):
                parts.append(TypePart((("class", name),)))
            else:
                items = tuple(arg for arg in args if arg not in ("", "()"))
                parts.append(TypePart((("class", name), ("sequence", (len(items), True))), items=items))
        elif name in self_match_types:
            items = args[0] if name == "list" and args else args[1] if name == "dict" and len(args) == 2 else ()
            parts.append(TypePart((("class", name),), items=items))
        else:
            parts.append(TypePart((("type", name),)))
    return parts


def get_item_type(comp, type_text, fields):
    """Get the type of what the given fields (given as in CaseChecks) of something of the given type (or None) lead to, or None if
    we don't know it or if something on the way there could be of more than one type."""
    for field in fields:
        sequence_type = type_text and sequence_type_regex.match(type_text)
        if sequence_type:
            type_text = sequence_type.group(1) if isinstance(field, int) else None
        else:
            parts = get_type_parts(comp, type_text) if type_text else ()
            type_text = parts[0].get_type(field) if len(parts) == 1 else None
    return type_text


unknown_part = TypePart((("type", None),))


def is_not_text_type(type_text, data_type_fields):
    """Whether the given annotation is known not to allow any strings."""
    return all(
        not_text_type_regex.match(part) is not None or part.split("[", 1)[0] in data_type_fields
        for part in split_union_type(type_text)
    )


def dict_rest_names(tokens):
    """Get the names that '**name' in any dictionary pattern in the given pattern binds."""
    names = [tokens[1]] if "dict" in tokens and len(tokens) > 1 and tokens[1] != "{}" else []
    for toks in tokens:
        if not isinstance(toks, str):
            names += dict_rest_names(toks)
    return names


def has_empty_dict_pattern(tokens):
    """Whether there's a {} in the given pattern."""
    return "dict" in tokens and len(tokens) == 1 and not tokens[0] or any(not isinstance(toks, str) and has_empty_dict_pattern(toks) for toks in tokens)


def split_class_pattern_args(matches):
    """Get (positional patterns, {name: pattern}, starred patterns) for the given arguments of a class or data pattern, or None if
    any of them does anything else."""
    pos_matches, name_matches, star_matches = [], {}, []
    for match_arg in matches:
        if len(match_arg) == 1:
            pos_matches.append(match_arg[0])
        elif len(match_arg) == 2 and match_arg[0] in ("*", "**"):
            star_matches.append(match_arg[1])
        elif len(match_arg) == 3 and match_arg[1] == "=" and len(match_arg[0]) == 1:
            name_matches[match_arg[0][0]] = match_arg[2]
        else:
            return None
    return pos_matches, name_matches, star_matches


def class_pattern_covers(comp, tokens, other_tokens, names):
    """What pattern_covers does for two class or data patterns."""
    cls_name, matches = tokens
    other_cls_name, other_matches = other_tokens
    args, other_args = split_class_pattern_args(matches), split_class_pattern_args(other_matches)
    if args is None or other_args is None:
        return False
    pos_matches, name_matches, star_matches = args
    other_pos_matches, other_name_matches, other_star_matches = other_args

    # patterns that match any instance: class C(), C(*_), C(**_), int(), and int(x)
    is_builtin = cls_name in self_match_types and cls_name not in comp.data_type_fields and "data" not in tokens
    if not name_matches and (
        not pos_matches and ("class" in tokens or is_builtin or star_matches)
        or len(pos_matches) == 1 and is_builtin and not star_matches
    ) and all("var" in strip_parens(match) for match in pos_matches + star_matches):
        return (
            cls_name == other_cls_name or is_builtin and cls_name == "int" and other_cls_name == "bool" and "bool" not in comp.data_type_fields
        ) and all(pattern_covers(comp, match, match, names) for match in pos_matches + star_matches)

    return (
        cls_name == other_cls_name
        and all((kind in tokens) == (kind in other_tokens) for kind in ("class", "data"))
        and not star_matches and not other_star_matches
        and len(pos_matches) == len(other_pos_matches) and set(name_matches) == set(other_name_matches)
        and all(
            pattern_covers(comp, match, other_match, names)
            for match, other_match in list(zip(pos_matches, other_pos_matches)) + [
                (name_matches[name], other_name_matches[name]) for name in sorted(name_matches)
            ]
        )
    )


def sequence_pattern_covers(comp, tokens, other_tokens, names):
    """What pattern_covers does for two sequence patterns."""
    parts, other_parts = sequence_parts(tokens), sequence_parts(other_tokens)
    if parts is None or other_parts is None:
        return False
    before, capture, after, seq_type = parts
    other_before, other_capture, other_after, other_seq_type = other_parts
    if "star" not in tokens and ("star" in other_tokens or seq_type != other_seq_type):
        return False
    if capture is None:
        if other_capture is not None or len(before) != len(other_before):
            return False
    else:
        if other_capture is None:
            split = len(other_before) - len(after)
            if split < len(before):
                return False
            other_before, other_after = other_before[:split], other_before[split:]
        if "var" not in capture or not pattern_covers(comp, capture, capture, names) or len(other_before) < len(before) or len(other_after) < len(after):
            return False
        other_after = other_after[len(other_after) - len(after):]
    return all(
        pattern_covers(comp, match, other_match, names)
        for match, other_match in list(zip(before, other_before)) + list(zip(after, other_after))
    )


def same_literal(comp, const, other_const):
    """Whether the given constants from two patterns are literals that are written the same way."""
    if not isinstance(const, str) or not isinstance(other_const, str):
        return not isinstance(const, str) and not isinstance(other_const, str) and len(const) == len(other_const) and all(
            same_literal(comp, item[0], other_item[0]) for item, other_item in zip(const, other_const)
        )
    str_matches = [python_str_pattern_regex.match(code) for code in (const, other_const)]
    if not all(str_matches):
        return const == other_const and is_literal(const) and not any(str_matches)
    (reftype, data), (other_reftype, other_data) = [comp.get_ref(None, str_match.group(2)) for str_match in str_matches]
    # (each string has its own reference, even if it's equal to another one, and an f-string might not be equal to itself)
    return reftype == other_reftype == "str" and data[0] == other_data[0] and str_matches[0].group(1) == str_matches[1].group(1)


def const_key(comp, const):
    """Get something that's only equal for two constants from patterns if same_literal could hold for them, or None if we can't tell."""
    if not isinstance(const, str) or not is_literal(const):
        return None
    str_match = python_str_pattern_regex.match(const)
    if str_match is None:
        return "code", const
    reftype, data = comp.get_ref(None, str_match.group(2))
    return (str_match.group(1), data[0]) if reftype == "str" else None


def distinct_part(comp, tokens, path=()):
    """Get (where it is, what it is) for a part of the given pattern such that if another pattern has something else in the same
    place, neither can match anything that the other one does (so pattern_covers and takes_non_sequences don't hold for them),
    or None if we can't find any."""
    tokens = strip_names(tokens)
    if "const" in tokens:
        key = const_key(comp, tokens[0])
        return None if key is None else (path + ("const",), key)
    elif "data" in tokens or "class" in tokens or "data_or_class" in tokens:
        # (int patterns also match bools)
        return path + ("class",), "int" if tokens[0] == "bool" else tokens[0]
    elif is_sequence_pattern(tokens):
        parts = sequence_parts(tokens)
        if parts is not None and parts[1] is None:
            for i, item in enumerate(parts[0]):
                found = distinct_part(comp, item, path + (len(parts[0]), i))
                if found is not None:
                    return found
    elif "dict" in tokens:
        keys = [const_key(comp, key) for key, _ in tokens[0]]
        for key, (_, item) in zip(keys, tokens[0]):
            if key is not None and keys.count(key) == 1:
                found = distinct_part(comp, item, path + (key,))
                if found is not None:
                    return found
    return None


class EarlierCases(object):
    """The indices of the cases before one, where only those that might match something that it does have to be looked at, since
    looking at every pair of cases takes a long time when there are many of them."""

    def __init__(self):
        # {where the distinct_part of a case is or None if it doesn't have one: {what it is: [the index of the case, ...]}}
        self.by_part = {}

    def add(self, comp, ind, patterns):
        """Add the case with the given index and patterns, returning the indices of those before it that it could have in common with."""
        path, part = next((found for found in (distinct_part(comp, tokens, (i,)) for i, tokens in enumerate(patterns)) if found is not None), (None, None))
        earlier = []
        for other_path, inds in self.by_part.items():
            if path is None or other_path != path:
                for other_inds in inds.values():
                    earlier += other_inds
            else:
                earlier += inds.get(part, ())
        self.by_part.setdefault(path, {}).setdefault(part, []).append(ind)
        return sorted(earlier)


def any_pattern_covers(comp, pairs, names):
    """Whether pattern_covers holds for any of the given (pattern, other pattern) pairs (which adds only that one's names to names)."""
    for tokens, other_tokens in pairs:
        new_names = names[:]
        if pattern_covers(comp, tokens, other_tokens, new_names):
            names[:] = new_names
            return True
    return False


def pattern_covers(comp, tokens, other_tokens, names):
    """Whether the first of the given patterns definitely matches everything that the second one does, where names is a list of
    the names that the first one has already bound (which this adds to), since if it binds one twice, it checks that both are equal."""
    if "paren" in tokens:
        return pattern_covers(comp, tokens[0], other_tokens, names)
    if "var" in tokens or "as" in tokens:
        for name in tokens[0 if "var" in tokens else 1:]:
            if name in names:
                return False
            if name != wildcard:
                names.append(name)
        return "var" in tokens or pattern_covers(comp, tokens[0], other_tokens, names)
    if "and" in tokens:
        return all(pattern_covers(comp, match, other_tokens, names) for match in tokens)

    # (the other pattern matches what any of its alternatives do and what all of its other parts do)
    if any(kind in other_tokens for kind in ("paren", "as", "infix", "isinstance_is")):
        return pattern_covers(comp, tokens, other_tokens[0], names)
    if "or" in other_tokens:
        # (which names tokens binds can depend on which of the alternatives it is)
        all_names = [names[:] for _ in other_tokens]
        if not all(pattern_covers(comp, tokens, match, new_names) for match, new_names in zip(other_tokens, all_names)):
            return False
        for new_names in all_names:
            names += [name for name in new_names if name not in names]
        return True
    if "and" in other_tokens:
        return any_pattern_covers(comp, [(tokens, match) for match in other_tokens], names)
    if "or" in tokens:
        return any_pattern_covers(comp, [(match, other_tokens) for match in tokens], names)

    if "is" in tokens and "is" in other_tokens:
        return tokens[0] == other_tokens[0] and tokens[0] in ("None", "True", "False")
    if "const" in tokens and "const" in other_tokens:
        return same_literal(comp, tokens[0], other_tokens[0]) or "dotted_const" in tokens and "dotted_const" in other_tokens and tokens[0] == other_tokens[0]
    if "dict" in tokens and "dict" in other_tokens:
        rest, other_rest = [toks[1] if len(toks) > 1 else wildcard for toks in (tokens, other_tokens)]
        if rest == "{}" and (other_rest != "{}" or len(tokens[0]) != len(other_tokens[0])) or rest in names:
            return False
        if rest not in ("{}", wildcard):
            names.append(rest)
        return all(
            any(
                same_literal(comp, key, other_key) and pattern_covers(comp, match, other_match, names)
                for other_key, other_match in other_tokens[0]
            ) for key, match in tokens[0]
        )
    if all("data" in toks or "class" in toks or "data_or_class" in toks for toks in (tokens, other_tokens)):
        return class_pattern_covers(comp, tokens, other_tokens, names)
    if "const" in other_tokens and ("class" in tokens or "data_or_class" in tokens):
        # (this is only for strings, since, for example, 1.0 matches 1, but not int())
        cls_name, matches = tokens
        args = split_class_pattern_args(matches)
        return (
            cls_name in ("str", "py_str") and cls_name not in comp.data_type_fields
            and args is not None and not args[1] and not args[2] and len(args[0]) <= 1
            and is_str_value(string_or_int_value(comp, other_tokens[0]))
            and all("var" in strip_parens(match) and pattern_covers(comp, match, match, names) for match in args[0])
        )
    if all("implicit_tuple" in toks or "sequence" in toks or "star" in toks for toks in (tokens, other_tokens)):
        return sequence_pattern_covers(comp, tokens, other_tokens, names)
    return False


# the built-in classes whose instances sequence patterns match until Coconut v4, but don't in Python: strings (with the class of
#  their items), and what only patterns with a star in them and tuple patterns with no parentheses do
string_item_classes = {
    "str": "str",
    "py_str": "str",
    "bytes": "int",
    "py_bytes": "int",
    "bytearray": "int",
}
non_sequence_classes = {
    "dict": "dicts",
    "set": "sets",
    "frozenset": "sets",
    "map": "iterables",
    "filter": "iterables",
    "zip": "iterables",
    "enumerate": "iterables",
    "reversed": "iterables",
}


def is_sequence_pattern(tokens):
    """Whether the given pattern is one that only matches sequences in Python."""
    return "sequence" in tokens or "star" in tokens or "implicit_tuple" in tokens


def could_match_string_item(comp, tokens, item_cls):
    """Whether the given pattern could match an item of a string, all of which are instances of the given class (str or int)."""
    if "var" in tokens:
        return True
    elif "paren" in tokens or "as" in tokens:
        return could_match_string_item(comp, tokens[0], item_cls)
    elif "or" in tokens:
        return any(could_match_string_item(comp, match, item_cls) for match in tokens)
    elif "const" in tokens:
        value = string_or_int_value(comp, tokens[0])
        return value is not None and (is_str_value(value) and len(value) == 1 if item_cls == "str" else isinstance(value, int))
    elif "class" in tokens or "data_or_class" in tokens:
        return tokens[0] in (item_cls, "py_" + item_cls) and tokens[0] not in comp.data_type_fields
    elif item_cls == "str" and is_sequence_pattern(tokens):
        return sequence_takes_length(comp, tokens, 1, item_cls)
    else:
        return False


def is_str_value(value):
    """Whether the given value is a string, other than a byte string."""
    return isinstance(value, str)


def string_or_int_value(comp, const):
    """Get the value of the given constant from a pattern, or None if it isn't known to be a string or an integer."""
    if not isinstance(const, str) or not is_literal(const) or const in ("None", "True", "False"):
        return None
    str_match = python_str_pattern_regex.match(const)
    if str_match and comp.get_ref(None, str_match.group(2))[0] != "str":
        return None
    try:
        value = comp.literal_eval(const)
    except Exception:
        return None
    return value if is_str_value(value) or isinstance(value, (bytes, int)) else None


def sequence_takes_length(comp, tokens, length, item_cls=None):
    """Whether the given sequence pattern could match something with the given number of items (or, if that's None, with any number
    of them that it needs), which are instances of the given class if there is one and could otherwise be anything (and then only
    if it's sure to match them, whatever they are)."""
    parts = sequence_parts(tokens)
    if parts is None:
        return False
    before, capture, after, _ = parts
    items = before + after
    if capture is not None and "var" not in strip_parens(capture):
        return False
    if length is not None and (length != len(items) if capture is None else length < len(items)):
        return False
    return all(could_match_string_item(comp, item, item_cls) if item_cls is not None else "var" in strip_parens(item) for item in items)


def takes_non_sequences(comp, tokens, other_tokens):
    """Whether the first of the given patterns, which comes before the second one, matches strings or other iterables that the second
    one does too, but that the first one doesn't in Python (or in Coconut v4), whose sequence patterns only match sequences that
    aren't strings: "strings", "dicts", "sets", "iterables", or None. This is only for what we can tell: None doesn't mean that it
    doesn't."""
    if pattern_covers(comp, tokens, other_tokens, []):
        return None
    tokens, other_tokens = strip_names(tokens), strip_names(other_tokens)
    if "or" in tokens or "or" in other_tokens:
        return next((
            what for match in (tokens if "or" in tokens else [tokens]) for other_match in (other_tokens if "or" in other_tokens else [other_tokens])
            for what in [takes_non_sequences(comp, match, other_match)] if what is not None
        ), None)

    # what's inside of what both match
    if "dict" in tokens and "dict" in other_tokens:
        if len(tokens) > 1 and tokens[1] == "{}":
            return None
        pairs = []
        for key, match in tokens[0]:
            other_match = next((other_match for other_key, other_match in other_tokens[0] if same_literal(comp, key, other_key)), None)
            if other_match is None:
                return None
            pairs.append((match, other_match))
        return any_takes_non_sequences(comp, pairs)
    if is_sequence_pattern(tokens) and is_sequence_pattern(other_tokens):
        parts, other_parts = sequence_parts(tokens), sequence_parts(other_tokens)
        if parts is None or other_parts is None or parts[1] is not None or other_parts[1] is not None or len(parts[0]) != len(other_parts[0]):
            return None
        return any_takes_non_sequences(comp, zip(parts[0], other_parts[0]))
    if not is_sequence_pattern(tokens):
        return None

    takes_iterables = "sequence" not in tokens
    if "const" in other_tokens:
        value = string_or_int_value(comp, other_tokens[0])
        if value is None or isinstance(value, int):
            return None
        if not sequence_takes_length(comp, tokens, len(value), "str" if is_str_value(value) else "int"):
            return None
        before, _, after, _ = sequence_parts(tokens)
        # (an item of a byte string isn't an integer on Python 2)
        items = value if is_str_value(value) else bytearray(value)
        for item_tokens, item in list(zip(before, items)) + (list(zip(after, items[-len(after):])) if after else []):
            item_tokens = strip_parens(item_tokens)
            if "const" in item_tokens and string_or_int_value(comp, item_tokens[0]) != item:
                return None
        return "strings"
    elif "string_sequence" in other_tokens:
        return "strings" if sequence_takes_length(comp, tokens, None) and sequence_parts(tokens)[1] is not None else None
    elif "class" in other_tokens or "data_or_class" in other_tokens:
        cls_name, matches = other_tokens
        args = split_class_pattern_args(matches)
        if cls_name in comp.data_type_fields or args is None or args[1] or args[2] or not all("var" in strip_parens(match) for match in args[0]):
            return None
        if cls_name in string_item_classes:
            return "strings" if sequence_takes_length(comp, tokens, None, string_item_classes[cls_name]) else None
        elif cls_name in non_sequence_classes:
            return non_sequence_classes[cls_name] if takes_iterables and sequence_takes_length(comp, tokens, None) else None
    elif "set" in other_tokens:
        return "sets" if takes_iterables and sequence_takes_length(comp, tokens, None) and sequence_parts(tokens)[1] is not None else None
    elif "dict" in other_tokens:
        num_keys = len(other_tokens[0])
        is_exact = len(other_tokens) > 1 and other_tokens[1] == "{}"
        parts = sequence_parts(tokens)
        if takes_iterables and parts is not None and (parts[1] is not None or is_exact or len(parts[0]) >= num_keys):
            return "dicts" if sequence_takes_length(comp, tokens, num_keys if is_exact else None) else None
    return None


def strip_names(tokens):
    """Get what's in the parentheses and as patterns around the given pattern."""
    while "paren" in tokens or "as" in tokens:
        tokens = tokens[0]
    return tokens


def any_takes_non_sequences(comp, pairs):
    """What takes_non_sequences does for several (pattern, other pattern) pairs, all of which have to match."""
    found = None
    for tokens, other_tokens in pairs:
        if not pattern_covers(comp, tokens, other_tokens, []):
            what = takes_non_sequences(comp, tokens, other_tokens)
            if what is None:
                return None
            found = found or what
    return found


# -----------------------------------------------------------------------------------------------------------------------
# EARLIER CASES:
# -----------------------------------------------------------------------------------------------------------------------


def without_key(dictionary, key):
    """Copy the given dictionary without the given key."""
    return dict((other_key, value) for other_key, value in dictionary.items() if other_key != key)


def from_start(pos, known):
    """Get the given thing with any index from the end of something changed to one from the start where the checks in known say
    how long that is."""
    new_pos = ()
    for field in pos:
        if isinstance(field, int) and field < 0:
            length = next((value[0] for kind, value in known.get(new_pos, ()) if kind == "sequence" and value[1]), None)
            if length is not None and length + field >= 0:
                field += length
        new_pos += (field,)
    return new_pos


def with_known_lengths(alternative, known):
    """Get the given alternative of a case with the items that it gives from the end of something given from the start instead where
    the checks in known say how long that is."""
    out = OrderedDict()
    for pos, checks in alternative.items():
        new_pos = from_start(pos, known)
        out[new_pos] = out.get(new_pos, []) + checks
    return out


class CaseChecks(object):
    """What a case checks, and what it binds its names to, for working out what the cases after it can't get.

    Type checkers only know that about something that a case matches as a whole. If a case handles e.g. every Cons(None) or every
    (None, None), they'd report that x could still be None in a later Cons(x) or (None, x), so x has to be an Any instead.

    What's checked is given as (what's matched, the field or index of what in that, ...), and each check of it as (kind, value)."""
    __slots__ = ("comp", "checks", "names", "alternative_names", "alternatives", "guard_aliases", "guard_checked", "guard_narrows", "needs_passed", "shown_any", "tracked", "unseen", "arg_types", "alternative_literals")

    # the most alternatives to keep track of for a case, and the most to try when working out whether cases handle everything
    max_alternatives = 64
    max_tries = 256

    def __init__(self, comp, case_ind, bound_args, needs_passed, defaults, guard, arg_types):
        self.comp = comp
        # {what's matched that's all of an argument: the type of that argument}
        self.arg_types = arg_types
        # {what's checked: [check, ...]}
        self.checks = OrderedDict()
        # the same, but with only what has to be true at the same time for each of the ways that the case can match
        self.alternatives = [OrderedDict()]
        # what get_alternative_literals returns, once it's been called
        self.alternative_literals = None
        # [(name, what it's bound to), ...]
        self.names = []
        # [a name for each time that it's bound to something else only because another alternative of an or pattern binds it, ...]
        self.alternative_names = []
        # the names that are bound to the same thing as another one that the guard checks
        self.guard_aliases = set()
        # what the guard checks the type of
        self.guard_checked = set()
        # whether the guard could tell type checkers something about what the next cases get
        self.guard_narrows = False
        # the checks for which arguments are passed
        self.needs_passed = {}
        # what's all of an argument that type checkers are shown an Any for
        self.shown_any = set()
        # what's matched that type checkers know what it can't be after this case
        self.tracked = set()
        # {what's checked in a way that type checkers can't see: whether that stays so if they see that it's of some class}
        self.unseen = {}
        for name, needed in needs_passed.items():
            if not isinstance(needed, tuple):
                self.add_check(("?" + name,), "value", (str(needed),))
                continue
            least, most = needed
            self.add_alternatives([
                lambda name=name, length=length: self.add_check(("?" + name,), "sequence", (length, most is not None))
                for length in range(least, (least if most is None else most) + 1)
            ])
        self.needs_passed = self.alternatives[0].copy()
        # {a name that isn't bound to part of an argument, but to what something returned for it, for example: that argument}
        other_names = OrderedDict()
        for i, (match, item, item_by_pos) in enumerate(bound_args):
            # (what isn't known isn't the same as anything else)
            pos = (item_by_pos if item_by_pos is not None else "?" + str(case_ind) + "_" + str(i),)
            if item is None:
                self.shown_any.add(pos)
            self.add_match(match, pos)
            # (type checkers would think that it could be any of what the pattern checks for)
            if item is None and len(set(str(alternative.get(pos)) for alternative in self.alternatives)) > 1:
                self.unseen[pos] = True
            for name in get_all_match_names(match):
                if not any(name == other_name for other_name, _ in self.names):
                    other_names[name] = pos
        if guard is not None:
            guard_checks = OrderedDict()
            for guard_regex, is_negated in known_guards:
                known_match = guard_regex.match(guard)
                if known_match is not None:
                    break
            if known_match is not None:
                name, _, field = known_match.group(1).partition(".")
                cls_name = known_match.groups()[1:]
                for other_name, pos in self.names:
                    if other_name == name:
                        check = ("class",) + cls_name if cls_name else none_check
                        self.add_check(pos + ((field,) if field else ()), *(("not", check) if is_negated else check))
                        break
                else:
                    known_match = None
            self.guard_narrows = known_match is not None and not field
            guard_left = guard if known_match is None else guard[known_match.end():]
            for name, pos in self.names:
                # (which is much faster to check than making regexes for the name)
                if name not in guard:
                    continue
                if any(not guard_left[:mention.start()].endswith("len(") for mention in checked_name_regex(name).finditer(guard_left)):
                    guard_checks[pos] = ("other", guard_left)
                for attr, ind in checked_field_regex(name).findall(guard_left):
                    guard_checks[pos + (attr or int(ind),)] = ("other", guard_left)
                if checked_name_regex(name).search(guard):
                    if narrowing_regex.search(guard):
                        self.guard_checked.add(pos)
                    self.guard_aliases.update(other_name for other_name, other_pos in self.names if other_pos == pos and other_name != name)
            for name, pos in other_names.items():
                if name in guard_left and checked_name_regex(name).search(guard_left):
                    guard_checks[pos] = ("other", guard_left)
            if guard_left and not guard_checks:
                guard_checks[("guard",)] = ("other", guard_left)
            if or_regex.search(guard_left):
                self.add_alternatives([lambda pos=pos, check=check: self.add_check(pos, *check) for pos, check in guard_checks.items()])
            else:
                for pos, check in guard_checks.items():
                    self.add_check(pos, *check)
        # (a name that's bound more than once has to be bound to the same thing)
        bound_names = [name for name, _ in self.names]
        for name in OrderedDict.fromkeys(bound_names):
            if bound_names.count(name) - self.alternative_names.count(name) > 1:
                name_pos = [pos for other_name, pos in self.names if other_name == name]
                self.add_alternatives([lambda pos=pos, name=name: self.add_check(pos, "other", name) for pos in name_pos])
                for pos in name_pos:
                    self.unseen[pos] = True
        # (each argument that has a default either gets passed or doesn't)
        for item, default in sorted(defaults.items()):
            self.add_default(item, default)

    def add_default(self, item, default):
        """Add alternatives for the given argument, which has the given default (as its tokens), not being passed."""
        default, = default
        name, is_starred, ind = item[len(param_prefix):].partition("[")
        needs_pos = ("?" + name,)
        is_known = default in narrowed_consts or is_literal(default)
        default_checks = (("value", (self.const_value(default),)),) if is_known else ()
        alternatives = []
        without_default = []
        for alternative in self.alternatives:
            if is_starred:
                (_, (length, _)), = alternative[needs_pos]
                if length > int(ind[:-1]):
                    alternatives.append(alternative)
                    continue
            else:
                alternatives.append(alternative.copy())
                alternatives[-1][needs_pos] = [("value", ("True",))]
            left = OrderedDict((pos, checks) for pos, checks in alternative.items() if pos[0] != item)
            if not is_starred:
                left[needs_pos] = [("value", ("False",))]
            for check in alternative.get((item,), ()):
                result = self.compare_to_check(default_checks, check)
                if result is None:
                    break
                # (assume that the pattern matches the default, but not that what a guard calls on it does)
                elif result is not True and check[0] in ("other", "not", "view"):
                    left[("guard",)] = left.get(("guard",), []) + [("other", str(check))]
            else:
                without_default.append(left)
        self.alternatives = (alternatives + without_default)[:self.max_alternatives]

    def add_alternatives(self, add_funcs):
        """Call each of the given functions to add the checks for one of several alternatives."""
        old_alternatives = self.alternatives
        new_alternatives = []
        for add_func in add_funcs:
            self.alternatives = [OrderedDict((pos, checks[:]) for pos, checks in alternative.items()) for alternative in old_alternatives]
            add_func()
            new_alternatives += [alternative for alternative in self.alternatives if alternative not in new_alternatives]
        # (if there are too many, assume that one of them always matches)
        self.alternatives = new_alternatives if len(new_alternatives) <= self.max_alternatives else old_alternatives

    def add_check(self, pos, kind, value, is_seen=True):
        """Add a check for the given thing, where is_seen is whether type checkers see it."""
        for all_checks in [self.checks] + self.alternatives:
            checks = all_checks.setdefault(pos, [])
            if (kind, value) not in checks:
                checks.append((kind, value))
        if not is_seen:
            self.unseen.setdefault(pos, False)

    def add_const_check(self, pos, consts):
        """Add a check for the given thing being one of the given constants."""
        is_seen = all(const in narrowed_consts or self.comp.target_info >= (3, 10) and is_literal(const) for const in consts)
        # (MyPy thinks that data types could be equal to anything, since they have their own __eq__)
        if self.comp.use_mypy_types and not all(const in narrowed_consts for const in consts) and any(
            value in self.comp.data_type_fields for part in self.get_parts(pos, self.known_except(pos)) for _, value in part.checks[:1]
        ):
            self.unseen[pos] = True
        self.add_check(pos, "value", tuple(map(self.const_value, consts)), is_seen=is_seen)

    def add_match(self, tokens, pos):
        """Add what the given pattern, which matches the given thing, does."""
        has_match_statement = self.comp.target_info >= (3, 10)
        if "var" in tokens:
            if tokens[0] != wildcard:
                self.names.append((tokens[0], pos))
        elif "paren" in tokens:
            self.add_match(tokens[0], pos)
        elif "as" in tokens:
            self.add_match(tokens[0], pos)
            self.names += [(name, pos) for name in tokens[1:]]
        elif "and" in tokens:
            for match in tokens:
                self.add_match(match, pos)
            # (Python patterns only have the first of these that isn't a name)
            if has_match_statement and len([match for match in tokens if "var" not in strip_parens(match)]) > 1:
                self.unseen[pos] = True
        elif "or" in tokens:
            # (which of several constants it is doesn't matter)
            consts = [match[0] for match in map(strip_parens, tokens) if "const" in match]
            if len(consts) == len(tokens) and not any(const in narrowed_consts for const in consts):
                self.add_const_check(pos, consts)
            else:
                parts = self.get_parts(pos, self.known_except(pos))
                old_names = self.names
                all_names = []

                def add_alternative(match):
                    """Add what the given alternative does, and put what it binds in all_names."""
                    self.names = []
                    self.add_match(match, pos)
                    all_names.append(list(OrderedDict.fromkeys(self.names)))
                self.add_alternatives([lambda match=match: add_alternative(match) for match in tokens])
                new_names = list(OrderedDict.fromkeys(bound for names in all_names for bound in names))
                for name in OrderedDict.fromkeys(name for name, _ in new_names):
                    num_bound, most_bound = len([True for other, _ in new_names if other == name]), max(
                        len([True for other, _ in names if other == name]) for names in all_names
                    )
                    self.alternative_names += [name] * (num_bound - most_bound)
                self.names = old_names + new_names
                # (MyPy, and Pyright without a match statement, think that it could be of a new class that inherits from its type and
                #  one that it's not supposed to be able to be)
                if self.comp.use_mypy_types or not has_match_statement:
                    could_match = [
                        [all(self.compare_to_check(part.checks, check) in (True, "unsure") for check in alternative.get(pos, ())) for part in parts]
                        for alternative in self.alternatives
                    ]
                    if any(map(any, could_match)) and not all(map(any, could_match)):
                        self.unseen[pos] = True
                    # (or, without a match statement, only once the second of several sequence patterns checks it)
                    elif not has_match_statement and not all(map(any, zip(*could_match))) and len([
                        alternative for alternative in self.alternatives if any(kind == "sequence" for kind, _ in alternative.get(pos, ()))
                    ]) > 1:
                        self.unseen[pos] = True
            if pos in self.unseen:
                self.unseen[pos] = True
        elif "infix" in tokens or "isinstance_is" in tokens:
            cls_names = infix_classes(tokens)
            if cls_names is None:
                self.add_check(pos, "other", str(tokens[1:]), is_seen=False)
            else:
                is_seen = (
                    all(dotted_name_regex.match(cls_name) is not None for cls_name in cls_names)
                    and (not has_match_statement or len(cls_names) == 1 and "var" in strip_parens(tokens[0]))
                )
                for cls_name in cls_names:
                    tuple_match = class_tuple_regex.match(cls_name)
                    if tuple_match is None:
                        self.add_check(pos, "class", cls_name.strip(), is_seen=is_seen)
                    else:
                        names = [name.strip() for name in tuple_match.group(1).split(",") if name.strip()]
                        self.add_alternatives([lambda name=name: self.add_check(pos, "class", name) for name in names])
                        self.unseen[pos] = True
            self.add_match(tokens[0], pos)
        elif "is" in tokens or "const" in tokens:
            self.add_const_check(pos, tokens)
        elif "data" in tokens or "class" in tokens or "data_or_class" in tokens:
            cls_name, matches = tokens
            self.add_check(pos, "class", cls_name, is_seen=dotted_name_regex.match(cls_name) is not None)
            is_data_type = cls_name in self.comp.data_type_fields
            fields = self.comp.data_type_fields.get(cls_name) or ()
            for i, match_arg in enumerate(matches):
                if len(match_arg) == 1:
                    is_self = cls_name in self_match_types and not is_data_type
                    self.add_match(match_arg[0], pos if is_self else pos + (fields[i] if i < len(fields) else i,))
                elif len(match_arg) == 3 and len(match_arg[0]) == 1:
                    self.add_match(match_arg[2], pos + (match_arg[0][0],))
                else:
                    self.names += [(name, pos + ("*",)) for name in get_all_match_names(match_arg[-1])]
        elif "sequence" in tokens or "implicit_tuple" in tokens or "star" in tokens:
            tok_parts = sequence_parts(tokens)
            if tok_parts is None:
                self.add_check(pos, "other", str(tokens), is_seen=False)
                return
            before, capture, after, _ = tok_parts
            self.add_check(pos, "sequence", (len(before) + len(after), capture is None))
            parts = self.get_parts(pos, self.known_except(pos))
            # (type checkers think that an Any that it matches is only a Sequence, rather than e.g. a list)
            if pos in self.shown_any or any(part.checks[0] in (("type", None), ("type", "Any")) for part in parts):
                self.unseen[pos] = True
            # (with a match statement, Pyright, which could be what checks this even if use_mypy_types, thinks that any data type that
            #  a pattern for all of its fields matches is just a tuple)
            if has_match_statement and capture is None and any(
                part.checks[0][1] in self.comp.data_type_fields and self.compare_to_check(part.checks, self.checks[pos][-1]) is not None
                for part in parts
            ):
                self.unseen[pos] = True
            # (Pyright doesn't narrow data types on how many fields they have)
            others = [
                part for part in parts
                if part.checks[0][1] in self.comp.data_type_fields and self.compare_to_check(part.checks, self.checks[pos][-1]) is None
            ] if not has_match_statement else []
            for i, match in [(i, match) for i, match in enumerate(before)] + [(i - len(after), match) for i, match in enumerate(after)]:
                self.add_match(match, pos + (i,))
            for others_pos in list(range(len(before))) + list(range(-len(after), 0)) + ["*"] if any(part.items for part in others) else ():
                self.unseen[pos + (others_pos,)] = True
            if others:
                self.unseen[pos] = True
            if capture is not None:
                self.add_match(capture, pos + ("*",))
        elif "dict" in tokens:
            keys = [self.comp.case_def_text(const_code(key)) for key, _ in tokens[0]]
            # (MyPy doesn't narrow what a dictionary pattern matches, and Pyright only if the pattern has any keys)
            is_seen = has_match_statement and not self.comp.use_mypy_types and bool(keys)
            self.add_check(pos, "dict", (tuple(keys), len(tokens) > 1), is_seen=is_seen)
            # (MyPy thinks that the values could also be what's in anything else in a union, such as a string)
            parts = self.get_parts(pos, self.known_except(pos)) if self.comp.use_mypy_types else ()
            has_others = len(parts) > 1 and any(kind == "type" or value in unnarrowed_classes for part in parts for kind, value in part.checks[:1])
            for key, (_, match) in zip(keys, tokens[0]):
                key_pos = pos + ("[" + key + "]",)
                self.add_match(match, key_pos)
                if has_others:
                    self.unseen[key_pos] = True
        elif "not" in tokens:
            # (of which there's only one if it's what the pattern exactly checks for)
            implied = implied_checks(tokens[1])
            check = None
            if implied is not None and len(implied) == 1 and handled_checks(tokens[1], self.comp.data_type_fields) == implied:
                (kind, value), = implied
                check = none_check if value == "None" else (kind, value) if kind == "class" else None
            if check is not None:
                self.add_check(pos, "not", check)
            else:
                self.add_check(pos, "other", str(tokens), is_seen=False)
        elif "view" in tokens:
            self.add_check(pos, "view", str(tokens), is_seen=False)
        elif "string_sequence" in tokens:
            self.add_check(pos, "class", "str")
            self.add_check(pos, "other", str(tokens))
            self.unseen[pos] = True
        else:
            self.add_check(pos, "other", str(tokens), is_seen=False)

    def known_except(self, pos):
        """Get the checks for everything but the given thing for the first of the alternatives (which is the current one in add_match)."""
        return without_key(self.alternatives[0], pos)

    def const_value(self, const):
        """Get what to call the given constant in a check for it."""
        return self.comp.str_ref_regex.sub(lambda m: "'" + self.comp.get_ref("str", m.group(1))[0], const)

    def compare_checks(self, check, other_check):
        """Get whether passing the given check means that other_check passes, or None if it can't, or "unsure" if it could but doesn't
        have to, or "unknown" if there's no way to tell."""
        kind, value = check
        other_kind, other_value = other_check
        if check == other_check:
            return True
        elif "view" in (kind, other_kind):
            return "unknown"
        elif other_kind == "not":
            result = self.compare_checks(check, other_value) if kind != "not" else "unsure"
            return None if result is True else True if result is None else result
        elif kind == "not":
            return None if self.compare_checks(other_check, value) is True else "unsure"
        elif "other" in (kind, other_kind):
            return "unsure"
        elif kind == "type":
            if other_kind == "class":
                return True if value == other_value else "unknown"
            return "unknown" if other_check in (("sequence", (0, False)), ("dict", ((), True))) else "unsure"
        elif kind == other_kind == "class":
            return self.compare_classes(value, other_value)
        elif kind == other_kind == "value":
            if none_check in (check, other_check):
                return None
            # (what isn't a literal could be the same as anything else)
            if set(value) <= set(other_value):
                return True
            is_known = all(map(is_known_literal, value + other_value))
            return "unsure" if set(value) & set(other_value) or not is_known else None
        elif kind == other_kind == "sequence":
            length, exact = value
            other_length, other_exact = other_value
            if exact:
                return True if length == other_length or not other_exact and length > other_length else None
            elif other_exact:
                return None if length > other_length else "unsure"
            return True if length >= other_length else "unsure"
        elif kind == other_kind == "dict":
            return "unsure"
        elif "class" not in (kind, other_kind):
            return None
        elif other_kind == "class":
            if check == none_check and other_value == "object" or kind == "dict" and other_value == "dict":
                return True
            return None if self.compare_checks(other_check, check) is None else "unsure"
        # what's left is whether an instance of a class passes some other kind of check
        fields = self.comp.data_type_fields.get(value)
        if value in self.comp.data_type_fields:
            if other_kind == "sequence":
                is_known = fields is not None and not any(field.startswith("*") for field in fields)
                return self.compare_checks(("sequence", (len(fields), True)), other_check) if is_known else "unsure"
            return None
        elif other_check == none_check:
            return "unsure" if value == "object" else None
        elif value not in self_match_types:
            return "unsure"
        elif other_kind == "value":
            could_be = [next(cls_names for regex, cls_names in literal_classes if regex.match(const)) for const in other_value]
            return "unsure" if any(value in cls_names for cls_names in could_be) else None
        elif value != "dict" and other_kind == "dict" or value not in ("list", "tuple") and other_kind == "sequence":
            return None
        return True if other_value in ((0, False), ((), True)) else "unsure"

    def compare_classes(self, cls_name, other_cls_name):
        """Get what compare_checks does for whether instances of the first of the given classes are ones of the other one."""
        data_type_fields = self.comp.data_type_fields
        cls_names, other_cls_names = [
            self.comp.union_variant_names.get(name, (name,)) if name not in data_type_fields else (name,)
            for name in (cls_name, other_cls_name)
        ]
        all_results = set()
        for name in cls_names:
            results = set()
            for other_name in other_cls_names:
                is_known, other_is_known = [any_name in data_type_fields or any_name in self_match_types for any_name in (name, other_name)]
                if name == other_name or other_name == "object":
                    results.add(True)
                elif not is_known or not other_is_known:
                    results.add("unknown")
                # (data types can't have the same instances as each other, but they're all tuples)
                elif name in data_type_fields:
                    results.add(True if other_name == "tuple" and other_name not in data_type_fields else None)
                elif other_name in data_type_fields:
                    results.add("unsure" if name == "tuple" else None)
                else:
                    name, other_name = [any_name[len("py_"):] if any_name.startswith("py_") else any_name for any_name in (name, other_name)]
                    results.add(True if name == other_name or (name, other_name) == ("bool", "int") else "unsure" if (name, other_name) == ("int", "bool") else None)
            all_results.add(True if True in results else "unknown" if "unknown" in results else "unsure" if "unsure" in results else None)
        return all_results.pop() if len(all_results) == 1 else "unknown" if "unknown" in all_results else "unsure"

    def compare_to_check(self, checks, other_check):
        """Get what compare_checks does for whether what passes all of the given checks passes other_check."""
        results = [self.compare_checks(check, other_check) for check in checks or (("type", None),)]
        # (nothing but a class says whether it could be of another one)
        results_order = ("unknown", "unsure") if other_check[0] in ("class", "not") else ("unsure", "unknown")
        return next(result for result in (None, True) + results_order if result in results)

    def checks_left(self, known, alternative, assume_inherits=True):
        """Get what's left to check of one of the alternatives of a case for something that's known to pass the checks in known, or
        None if it can't pass them, where assume_inherits is whether to assume that one of two classes that we don't know anything
        about inherits from the other if both get checked for."""
        left = OrderedDict()
        for pos, checks in alternative.items():
            for check in checks:
                result = self.compare_to_check(known.get(pos, ()), check)
                if result is None:
                    return None
                elif result is not True:
                    # (they don't inherit from each other if its type is a union of both)
                    known_classes = [
                        known_check for known_check in known.get(pos, ())
                        if known_check[0] == "class" and self.compare_checks(known_check, check) == "unknown"
                    ] if assume_inherits and result == "unknown" and check[0] == "class" else ()
                    if not known_classes:
                        left.setdefault(pos, []).append(check)
                    elif any(
                        self.compare_to_check(part.checks, check) is True
                        and not any(self.compare_to_check(part.checks, known_check) is True for known_check in known_classes)
                        for part in self.get_parts(pos, without_key(known, pos))
                    ):
                        return None
        return left

    def get_parts(self, pos, known, as_narrowed=False):
        """Get a TypePart for each type that the given thing could be of, given the checks that it and what it's in are known to
        pass. With as_narrowed, that's what type checkers know about it from what they narrowed what's matched to for those checks,
        rather than what could actually match."""
        if len(pos) == 1:
            type_text = self.arg_types.get(pos[0])
            parts = get_type_parts(self.comp, type_text) if type_text is not None else []
        else:
            parts = []
            for parent in self.get_parts(pos[:-1], known, as_narrowed):
                type_text = parent.get_type(pos[-1])
                parts += get_type_parts(self.comp, type_text) if type_text else [unknown_part]
        checks = known.get(pos, ())
        parts = [part for part in parts if not any(self.compare_to_check(part.checks, check) is None for check in checks)]
        # (if it's checked for a class that it's supposed to be able to be, assume that nothing else inherits from that)
        for check in checks:
            if check[0] == "class" and any(self.compare_to_check(part.checks, check) is True for part in parts):
                parts = [part for part in parts if self.compare_to_check(part.checks, check) != "unknown"]
        # (MyPy doesn't keep the type arguments of a data type that it's checked whether something is one of, which for the names that
        #  patterns bind only matters without a match statement; see Matcher.can_be_mypy_pattern)
        if self.comp.use_mypy_types and (as_narrowed or self.comp.target_info < (3, 10)) and any(kind == "class" for kind, _ in checks):
            parts = [
                without_args for part in parts for without_args in
                (get_type_parts(self.comp, part.checks[0][1]) if self.comp.generic_type_params.get(part.checks[0][1]) else [part])
            ]
        # (what a class pattern is for says what the types of the fields are, whatever the type is that it's for)
        for kind, value in checks:
            if kind == "class" and value in self.comp.data_type_fields and not any(check == (kind, value) for part in parts for check in part.checks):
                return get_type_parts(self.comp, value)
        return parts or [unknown_part]

    def can_fail(self, pos, all_checks, known):
        """Whether the given thing could fail one of the checks in each of the lists in all_checks, given the checks that it and what
        it's in are known to pass, or, if there's no way to tell, whether it seems like it could."""
        # (an optional argument is either passed or not)
        if pos[0].startswith("?") and all(kind == "value" for checks in all_checks for kind, _ in checks):
            return len(set(value for checks in all_checks for _, value in checks)) < 2
        for part in self.get_parts(pos, known):
            checks = tuple(part.checks) + tuple(known.get(pos, ()))
            # what decides whether it passes each of the lists that it could
            all_left = []
            for other_checks in all_checks:
                results = [(check, self.compare_to_check(checks, check)) for check in other_checks]
                # (if it's checked for not being of a class that it's supposed to be able to be, nothing else inherits from that)
                results = [(
                    (kind, value),
                    True if kind == "not" and result == "unknown" and any(
                        self.compare_to_check(other_part.checks, value) is True
                        for other_part in self.get_parts(pos, without_key(known, pos))
                    ) else result,
                ) for (kind, value), result in results]
                if not any(result is None for _, result in results):
                    left = [(check, result) for check, result in results if result is not True]
                    if left not in all_left:
                        all_left.append(left)
            if [] in all_left:
                continue
            # (there's always something else than some constants, dictionaries with some keys, or, for a type that we know, instances
            #  of a class that we don't)
            is_known = part.checks[0][0] != "type"
            all_left = [left for left in all_left if not any(
                kind == "value" and value[0] not in narrowed_consts
                or kind == "dict" and value[0]
                or is_known and kind == "class" and result == "unknown"
                for (kind, value), result in left
            )]
            if len(all_left) > 1:
                lengths = [value for left in all_left for (kind, value), _ in left if kind == "sequence"]
                if len(lengths) == len(all_left) and any(
                    all(self.compare_checks(("sequence", (length, True)), ("sequence", other)) is None for other in lengths)
                    for length in range(max(length for length, _ in lengths) + 2)
                ):
                    return True
            # (nobody would check whether an argument is an instance of a class that everything that it could be is an instance of,
            #  but a pattern for something in it could just be saying what type that is)
            elif not all_left or any(result == "unsure" or len(pos) == 1 and kind != "view" for (kind, _), result in all_left[0]):
                return True
        return False

    def all_handled(self, known, alternatives, assume_inherits=True):
        """Whether everything that passes the checks in known, or, if there's no way to tell, everything that seems like it could be,
        matches one of the given alternatives of any cases (see checks_left for assume_inherits)."""
        all_left = []
        for alternative in alternatives:
            alternative = with_known_lengths(alternative, known)
            left = self.checks_left(known, alternative, assume_inherits)
            if left is not None:
                if not left:
                    return True
                if (left, alternative) not in all_left:
                    all_left.append((left, alternative))
        # look for something that fails one of the checks of each of them
        tries = [0]

        def can_fail_rest(ind, failed):
            if ind == len(all_left):
                return True
            left, alternative = all_left[ind]
            for pos, checks in left.items():
                old_checks = failed.get(pos, [])
                if checks in old_checks:
                    return can_fail_rest(ind + 1, failed)
                tries[0] += 1
                if tries[0] > self.max_tries:
                    break
                # (what it's in has to be what the case needs that to be)
                others = known.copy()
                for i in range(1, len(pos)):
                    others[pos[:i]] = known.get(pos[:i], []) + alternative.get(pos[:i], [])
                if self.can_fail(pos, old_checks + [checks], others):
                    new_failed = failed.copy()
                    new_failed[pos] = old_checks + [checks]
                    if can_fail_rest(ind + 1, new_failed):
                        return True
            return False
        return not can_fail_rest(0, {})

    def names_not_to_check(self, earlier, code, get_type_text):
        """Get the names that this case binds to something that we know more about than type checkers do, since any of the given
        CaseChecks of the earlier cases would have matched otherwise, or since this one checks it in a way that they can't see,
        where code is the code of the case that uses the names, and get_type_text(item) is the type of something that's matched,
        or None if it doesn't have one."""
        names = []
        for name, pos in self.names:
            def uses_field(field):
                attr = r"\s*\.\s*" + re.escape(field) + r"\b" if isinstance(field, str) and field[:1] not in "*[" else r"\s*[.\[]"
                return re.search(r"(?<![\w.])" + name + attr, code, re.U) is not None
            type_text = get_type_text(pos[0]) if pos[:1] not in self.shown_any else None
            item_type = get_item_type(self.comp, type_text, pos[1:])
            has_simple_type = item_type is not None and simple_type_regex.match(item_type) is not None
            if len(pos) > 1:
                type_text = None
            if (
                self.might_be_handled(pos, earlier, type_text, uses_field, has_simple_type)
                or self.is_unseen(pos, uses_field, has_simple_type)
                or not has_simple_type and name in self.guard_aliases
                or not has_simple_type and self.excludes_by_items(pos)
            ):
                names.append(name)
        return names

    def names_maybe_narrowed(self, earlier):
        """Get the names that this case binds to something that might not be able to be everything that its type allows, since any of
        the given CaseChecks of the earlier cases checks what type that is, or since this one does in a way that type checkers
        can't see. Unlike names_not_to_check, this doesn't need to know what the types of what's matched are."""
        return list(OrderedDict.fromkeys(
            name for name, pos in self.names
            if name in self.guard_aliases or self.is_unseen(pos, lambda field: False) or any(
                pos in other.guard_checked or any(
                    kind != "value" or not all(map(is_literal, value)) for kind, value in other.checks.get(pos, ())
                    if kind != "other"
                ) for other in earlier
            )
        ))

    def excludes_by_items(self, pos):
        """Whether what this case checks about anything in the given thing, or in anything that it's in, says that that isn't of
        some type that it otherwise could be, as [x, None] does for an (int; int), without type checkers knowing that."""
        has_match_statement = self.comp.target_info >= (3, 10)

        def excludes(part, item_pos, checks):
            type_text = part.get_type(item_pos[0])
            return bool(type_text) and all(
                excludes(item_part, item_pos[1:], checks) if len(item_pos) > 1
                else any(self.compare_to_check(item_part.checks, check) is None for check in checks)
                for item_part in get_type_parts(self.comp, type_text)
            )
        for alternative in self.alternatives:
            for i in range(1, len(pos) + 1):
                parts = self.get_parts(pos[:i], alternative)
                for item_pos, checks in alternative.items() if len(parts) > 1 else ():
                    if len(item_pos) <= i or item_pos[:i] != pos[:i]:
                        continue
                    # (a guard that checks what type it is could mean that it's not any of those for which that's different)
                    elif item_pos in self.guard_checked and len(set(part.get_type(item_pos[i]) for part in parts)) > 1:
                        return True
                    # (with a match statement, if they can see what it checks, Pyright does know that, and MyPy does for tuples)
                    if any(
                        excludes(part, item_pos[i:], checks) for part in parts
                        if not has_match_statement or item_pos in self.unseen
                        or self.comp.use_mypy_types and part.checks[0] == ("class", "list")
                    ):
                        return True
        return False

    def is_unseen(self, pos, uses_field, only_fields=False):
        """Whether this case checks the given thing (unless only_fields), or any of its fields that uses_field is true for, for
        something that could be what type it is without type checkers knowing that."""
        for checked_pos, is_strong in self.unseen.items():
            if checked_pos[:len(pos)] != pos:
                continue
            elif checked_pos != pos:
                if uses_field(checked_pos[len(pos)]):
                    return True
            # (type checkers do know what something is if the case also checks for a built-in type like int)
            elif not only_fields and (is_strong or not any(
                kind == "class" and value in self_match_types and value not in self.comp.data_type_fields
                for kind, value in self.checks.get(checked_pos, ())
            )):
                return True
        return False

    def can_match(self):
        """Whether any of the arguments that the type signature allows could match this case, as far as we know."""
        def could_be(item, checks):
            return any(not any(self.compare_to_check(part.checks, check) is None for check in checks) for part in get_type_parts(self.comp, self.arg_types[item]))
        return any(
            all(could_be(pos[0], checks) for pos, checks in alternative.items() if len(pos) == 1 and self.arg_types.get(pos[0]) is not None)
            for alternative in self.alternatives
        )

    def is_all_handled(self, earlier):
        """Whether the given CaseChecks of the earlier cases might handle everything that could match this case."""
        alternatives = [alternative for case in earlier for alternative in case.alternatives]
        return all(self.all_handled(known, alternatives) for known in self.alternatives)

    def looks_at(self, item):
        """Whether this case checks something about the given thing that it matches that doesn't say what type it is."""
        return any(pos == (item,) and kind in ("other", "view") for pos, checks in self.checks.items() for kind, _ in checks)

    def checks_inside(self, item):
        """Whether this case checks anything about part of the given thing that it matches."""
        return any(pos[0] == item and len(pos) > 1 for pos in self.checks)

    def checked_types(self, pos, checks, known, max_length):
        """Get what it could say about the type of the given thing if things that pass the given checks for it, which one of the cases
        has, get handled, given the checks that it and what it's in are known to pass, and the most items that a sequence pattern for
        it has. Returns [(whether all or only any of these have to be handled, [the checks that it passes for each]), ...]."""
        parts = self.get_parts(pos, known)
        out = []
        # (that something handles some ints, for example, doesn't say anything about the type)
        if any(kind in ("other", "view") for kind, _ in checks) and not (
            any(kind == "class" and value in unnarrowed_classes and value not in self.comp.data_type_fields for kind, value in checks)
            and not any(kind == "type" for part in parts for kind, _ in part.checks)
        ):
            out.append((True, [checks]))
        for kind, value in checks:
            if kind == "class" or kind == "value" and value[0] in narrowed_consts:
                out.append((True, [[(kind, value)]]))
            elif kind == "not":
                out += [(True, [list(part.checks)]) for part in parts if self.compare_to_check(part.checks, (kind, value)) is not None]
            elif (kind, value) == ("dict", ((), True)):
                out.append((True, [[("class", "dict")]]))
            elif kind == "sequence":
                for part in parts:
                    part_checks = list(part.checks)
                    if self.compare_to_check(part_checks, ("sequence", (0, False))) is None:
                        continue
                    elif any(part_kind == "sequence" for part_kind, _ in part_checks):
                        out.append((True, [part_checks]))
                    else:
                        # (what we don't know could be a tuple of some length)
                        is_known = any(part_kind == "class" for part_kind, _ in part_checks)
                        out.append((is_known, [
                            part_checks + [("sequence", (length, True))]
                            for length in range(0 if is_known else 1, max_length + 2)
                        ]))
        return [
            (needs_all, all_types) for needs_all, all_types in out
            if any(not any(self.compare_to_check(part.checks, check) is None for check in all_types[0]) for part in parts)
        ]

    def shows_handled(self, pos, all_types):
        """Whether type checkers know from just this case that it handles everything that passes any of the lists of checks in
        all_types for the given argument."""
        if len(pos) > 1 or pos[0] not in self.tracked:
            return False
        for checks in all_types:
            known = self.needs_passed.copy()
            known[pos] = checks
            if not self.all_handled(known, self.alternatives, assume_inherits=False):
                return False
        # (they know the length of a tuple, but not that everything that a pattern is for that's longer than some other length is
        #  handled, or, without a match statement, that its elements are, or what it is if it could also be a string)
        lengths = [value for kind, value in self.checks.get(pos, ()) if kind == "sequence"]
        # (and Pyright doesn't know how many fields a data type has without a match statement)
        if lengths and self.comp.target_info < (3, 10) and any(
            value in self.comp.data_type_fields for checks in all_types for _, value in checks[:1]
        ):
            return False
        # (and Pyright doesn't take a data type for a tuple if a class pattern for that has anything in it)
        if ("class", "tuple") in self.checks.get(pos, ()) and any(
            value in self.comp.data_type_fields for part in self.get_parts(pos, self.known_except(pos)) for _, value in part.checks[:1]
        ):
            return False
        if self.comp.use_mypy_types and any(
            # (and MyPy doesn't know whether anything handles what's of the type that a type parameter is for)
            self.compare_to_check(part.checks, check) == "unknown"
            for other_pos in self.checks if len(other_pos) > 1 and other_pos[:1] == pos
            for part in self.get_parts(other_pos, self.known_except(other_pos), as_narrowed=True)
            for check in self.checks[other_pos]
        ):
            return False
        return all(exact or length == 0 for length, exact in lengths) and (
            not lengths
            or self.comp.target_info >= (3, 10)
            or is_not_text_type(self.arg_types.get(pos[0]) or "", self.comp.data_type_fields)
            and not any(
                kind != "sequence" and not (kind == "value" and value[0] not in narrowed_consts)
                for other_pos, checks in self.checks.items() if other_pos != pos and other_pos[:1] == pos
                for kind, value in checks
            )
        )

    def forgets_handled(self, pos):
        """Whether type checkers no longer know what the cases before this one handle for the given thing in it and after it."""
        # (without a match statement, MyPy usually goes back to all of a union after a check for whether it's a Sequence)
        return self.comp.use_mypy_types and self.comp.target_info < (3, 10) and any(kind == "sequence" for kind, _ in self.checks.get(pos, ()))

    def get_alternative_literals(self):
        """Get (alternative, {argument: the literals that it's one of}) for each of the ways that this case can match, which is a much
        quicker way to tell that two cases can't both match than checks_left."""
        if self.alternative_literals is None:
            self.alternative_literals = [
                (alternative, dict(
                    (pos, frozenset(value)) for pos, checks in alternative.items() if len(pos) == 1
                    for kind, value in checks if kind == "value" and all(map(is_known_literal, value))
                )) for alternative in self.alternatives
            ]
        return self.alternative_literals

    def might_be_handled(self, pos, earlier, type_text=None, uses_field=lambda field: False, only_fields=False):
        """Whether the given CaseChecks of the earlier cases might handle everything that's of some type for the given thing (unless
        only_fields), whose type is type_text (or None if it isn't known), for something that it's in, or for any of its fields
        that uses_field is true for, without type checkers knowing that."""
        def is_shown(shown_pos, known, all_types):
            # (cases that need other optional parameters to be passed can be in another group; see group_cases)
            return any(
                other.shows_handled(shown_pos, all_types)
                and all(known.get(needs_pos) == needs for needs_pos, needs in other.needs_passed.items() if needs[0][0] == "value")
                and not any(later.forgets_handled(shown_pos) for later in earlier[i + 1:])
                for i, other in enumerate(earlier)
            )
        all_known = self.get_alternative_literals()[:]
        for known, literals in all_known[:]:
            for checked_pos, checks in known.items():
                # (what calls a function on another argument could need that to be of any of its types)
                if checked_pos[0] != pos[0] and any(kind in ("view", "other") for kind, _ in checks):
                    parts = self.get_parts(checked_pos, known)
                    for part in parts if len(parts) > 1 else ():
                        all_known.append((known.copy(), literals))
                        all_known[-1][0][checked_pos] = list(part.checks) + checks
        # whether every way that this case can match needs the same of the given thing
        needs_of_pos = [
            dict((checked_pos, checks) for checked_pos, checks in known.items() if checked_pos[:len(pos)] == pos) for known in self.alternatives
        ]
        checks_are_same = all(needs == needs_of_pos[0] for needs in needs_of_pos)
        for known, literals in all_known[:self.max_alternatives]:
            possible = [
                (case, alternative) for case in earlier
                for earlier_alternative, earlier_literals in case.get_alternative_literals()
                if not any(arg in earlier_literals and earlier_literals[arg].isdisjoint(consts) for arg, consts in literals.items())
                for alternative in (with_known_lengths(earlier_alternative, known),)
                if self.checks_left(known, alternative) is not None
            ]
            for i in range(1, len(pos)):
                parts = self.get_parts(pos[:i], known)
                for part in parts if len(parts) > 1 else ():
                    part_known = known.copy()
                    part_known[pos[:i]] = list(part.checks) + known.get(pos[:i], [])
                    if self.all_handled(part_known, [other for _, other in possible]) and (
                        self.forgets_handled(pos[:i])
                        or not is_shown(pos[:i], known, [list(part.checks)])
                    ):
                        return True
                # (what a function that's called on something that it's in looks at could be this)
                opaque_checks = [check for _, other in possible for check in other.get(pos[:i], ()) if check[0] in ("other", "view")]
                parts = self.get_parts(pos, known) if opaque_checks else ()
                for part in parts if len(parts) > 1 or any(part.checks[0][0] == "type" for part in parts) else ():
                    part_known = known.copy()
                    part_known[pos] = list(part.checks) + known.get(pos, [])
                    for check in opaque_checks:
                        part_known[pos[:i]] = known.get(pos[:i], []) + [check]
                        if self.all_handled(part_known, [other for _, other in possible]):
                            return True
            done = []
            for case, alternative in possible:
                for checked_pos, checks in alternative.items():
                    # (what a field of something is only matters if the case uses that)
                    if checked_pos[:len(pos)] != pos or (only_fields if checked_pos == pos else not uses_field(checked_pos[len(pos)])):
                        continue
                    # (using a field of something needs it to be what has that)
                    others = known.copy()
                    for i in range(len(pos), len(checked_pos)):
                        others[checked_pos[:i]] = known.get(checked_pos[:i], []) + alternative.get(checked_pos[:i], [])
                    max_length = max([0] + [value[0] for _, other in possible for kind, value in other.get(checked_pos, ()) if kind == "sequence"])
                    for needs_all, all_types in self.checked_types(checked_pos, checks, others, max_length):
                        if (checked_pos, all_types) in done:
                            continue
                        done.append((checked_pos, all_types))
                        handled = []
                        for type_checks in all_types:
                            type_known = others.copy()
                            type_known[checked_pos] = known.get(checked_pos, []) + [check for check in type_checks if check not in known.get(checked_pos, ())]
                            # (if they handled everything that passes just what this case checks for, then it could never match, so
                            #  that doesn't say that what it does match can't be of some type, unless it could match in another way)
                            if checks_are_same and all(check in known.get(part_pos, ()) for part_pos, part_checks in type_known.items() for check in part_checks):
                                continue
                            if self.all_handled(type_known, [other for _, other in possible]):
                                handled.append(type_checks)
                        if (len(handled) == len(all_types) if needs_all else handled) and not (
                            checked_pos == pos and is_shown(pos, known, handled)
                        ):
                            return True
        return False


# regexes for what can't be right before or after a use of a name for it to be able to check for what that is, since they compare it to
#  something or do something with it
unchecked_before = r"(?<![\w.])(?<![<>%*/+-] )(?<![=!<>]= )"
unchecked_after = r"(?!\w)(?!\s*(?:[<>%*/+.\[-]|[=!]=|=(?!=)))"


@memoize()
def checked_name_regex(name):
    """Get a regex for any use of the given name that could check for what it is, other than comparing it to something or doing
    something with it."""
    return re.compile(unchecked_before + name + unchecked_after, re.U)


@memoize()
def checked_field_regex(name):
    """Get a regex for the same, but for uses of a field, or an item, of what the given name is, with groups for its name or index."""
    return re.compile(unchecked_before + name + r"(?:\.([^\W\d]\w*)|\[([0-9]+)\])" + unchecked_after + r"(?!\s*\()", re.U)


# -----------------------------------------------------------------------------------------------------------------------
# CASES:
# -----------------------------------------------------------------------------------------------------------------------


class CaseCode(object):
    """The code that shows type checkers what the patterns of a case bind for a type signature of the case def."""
    __slots__ = ("items", "matches", "conds", "conds_comment", "index_comment", "binds", "aliases", "own_names", "names", "unknown_names", "pre", "setup", "handles_all", "checks")

    def __init__(self):
        # [(what's matched, or None if that isn't known, [("class" or "value", what the case needs it to be one of), ...] or None,
        #  whether the case calls something that could check for anything on it) for each pattern]
        self.items = []
        # [(what's matched, Python pattern for it), ...]
        self.matches = []
        # below Python 3.10, conditions for what the patterns match instead, and a comment for them
        self.conds = []
        self.conds_comment = ""
        self.index_comment = ""
        # [(name, what to bind it to), ...], and the same for the ones that are just a parameter, which any guard has to use
        #  instead of the name, since checking the name wouldn't tell type checkers anything about the parameter
        self.binds = []
        self.aliases = []
        # the names that are already parameters of the signature
        self.own_names = []
        # all the names that the patterns bind, and those that they bind to something that isn't known
        self.names = []
        self.unknown_names = []
        # code that has to run before what's in matches, and code that has to run after it
        self.pre = ""
        self.setup = ""
        # whether the case handles everything that passes the patterns (or conditions)
        self.handles_all = True
        # the CaseChecks for the case
        self.checks = None


def group_cases(all_needs_passed, optional_params):
    """Group the cases that a type signature can reach by which of its optional parameters they need to be passed, given {the index of
    each: what bind_case_args returned for that}, since none of them can handle what's for one in another group. Returns None if
    any of them take calls with different ones."""
    groups = OrderedDict()
    for i, needs_passed in all_needs_passed.items():
        if not all(name in needs_passed for name in optional_params):
            return None
        groups.setdefault(tuple(needs_passed[name] for name in optional_params), []).append(i)
    return tuple(map(tuple, groups.values()))


class MatchCases(object):
    """The cases of a match, for working out which of the names they bind MyPy shouldn't know the types of when the cases bind them
    to something whose type uses the type parameters of a generic data type (see Matcher.can_be_mypy_pattern), which it always sees
    as Any without our help, since it would report valid code if it did."""

    def __init__(self, comp, matchers, bodies):
        self.comp = comp
        self.matchers = matchers
        self.bodies = bodies
        # (what follows is only made if it's needed)
        self.checks = None
        self.narrowed_names = None

    def make_checks(self):
        """Work out what all of the cases check, and narrowed_names, the names that several of them bind that any of them narrows to
        a class, since MyPy narrows what a name could be in any of the cases, not just in that one, e.g. to a Some[A] | Some[B],
        which isn't a Some[B]."""
        self.checks = []
        num_cases = {}
        narrowed_names = set()
        for i, (matcher, body) in enumerate(zip(self.matchers, self.bodies)):
            guard = " and ".join(matcher.guards) or None
            checks = CaseChecks(
                self.comp,
                i,
                [(strip_parens(match), item, item) for match, item in matcher.top_level_matches],
                needs_passed={},
                defaults={},
                guard=guard,
                arg_types={},
            )
            self.checks.append(checks)
            for name, pos in OrderedDict.fromkeys(checks.names):
                if any(kind in ("class", "sequence", "dict") for kind, _ in checks.checks.get(pos, ())):
                    narrowed_names.add(name)
            for name in OrderedDict.fromkeys(name for name, _ in checks.names):
                num_cases[name] = num_cases.get(name, 0) + 1
            for code in (guard or "", body):
                narrowed_names.update(isinstance_name_regex.findall(code))
        self.narrowed_names = set(name for name in narrowed_names if num_cases.get(name, 0) > 1)

    def names_hidden_from_mypy(self, matcher):
        """Get the names that the case with the given matcher binds that MyPy shouldn't know the types of."""
        if self.checks is None:
            self.make_checks()
        case_ind = next(i for i, other in enumerate(self.matchers) if other is matcher)
        checks = self.checks[case_ind]
        hidden_names = checks.names_maybe_narrowed(self.checks[:case_ind])
        return hidden_names + [
            name for name in OrderedDict.fromkeys(name for name, _ in checks.names)
            if name in self.narrowed_names and name not in hidden_names
        ]


def make_case_code(matcher, bound_args, takes_all, needs_passed, defaults, guard, body, param_types, earlier, is_only_signature):
    """Make the CaseCode for the case with the given matcher, guard, and body whose patterns match what bind_case_args returned,
    where param_types is what Compiler.case_def_param_types returned for the signature, earlier has the CaseCode for each of the
    cases before it, and is_only_signature is whether there are no other signatures that the case could be for."""
    comp = matcher.comp
    data_type_fields = comp.data_type_fields
    code = CaseCode()
    args_by_pos = [(strip_parens(match), item, item_by_pos) for match, item, item_by_pos in bound_args]
    bound_args = [(match, item) for match, item, _ in args_by_pos]
    code.handles_all = (
        takes_all
        # (a case that binds the same name twice only matches when the values it binds are equal, like one with a guard)
        and combine_names([pattern_names(match) for match, _ in bound_args]) is not None
        and all("var" in match or item is not None and handles_what_it_shows(match, data_type_fields) for match, item in bound_args)
    )
    # (what the patterns say that something is then doesn't matter for the next cases)
    all_or_nothing = code.handles_all and guard is None and len([match for match, _ in bound_args if "var" not in match]) <= 1
    arg_types = dict(
        (item, param_types[param_regex.match(item).group(1)][1]) for _, _, item in args_by_pos
        # (what isn't just a parameter is one of the arguments that a starred one gets)
        if item is not None and starred_index_regex.match(param_regex.sub("", item, count=1)) is not None
    )
    code.checks = CaseChecks(comp, len(earlier), args_by_pos, needs_passed, defaults, guard, arg_types)
    hidden_names = code.checks.names_not_to_check(
        [case_code.checks for case_code in earlier],
        (guard or "") + "\n" + body,
        arg_types.get,
    )
    guard_args = set()
    if guard is not None:
        guard_args.update(name_arg_regex.findall(guard), *compared_name_regex.findall(guard))
    first_param = next(iter(param_types), None)

    for match, item in bound_args:
        new_names = [name for name in OrderedDict.fromkeys(get_all_match_names(match)) if name not in code.names]
        code.names += new_names

        # what the pattern needs what it matches to be
        needs = needed_types(match)
        if needs is not None and any(matcher.uses_bound_name(value, code.names) for _, value in needs):
            needs = None
        code.items.append((item, needs, checks_anything(match) or any(name in guard_args for name in new_names)))

        # (type checkers can think that something of any type is only what an earlier case that didn't match checked for)
        is_any = is_partly_any = False
        type_text = None
        param_match = param_regex.search(item) if item is not None else None
        if param_match is not None:
            param_name = param_match.group(1)
            _, type_text = param_types[param_name]
            is_any = param_name != first_param if type_text is None else any_type_regex.match(type_text) is not None
            is_partly_any = is_any or partly_any_regex.search(type_text or "") is not None

        # patterns that are just names
        if "var" in match:
            if not new_names:
                pass
            elif item is None or new_names[0] in hidden_names:
                code.unknown_names += new_names
            elif not is_param(item) or guard is not None and is_any:
                code.binds.append((new_names[0], item))
            elif item == param_prefix + new_names[0]:
                code.own_names += new_names
            else:
                code.aliases.append((new_names[0], item))
            continue

        if item is not None and is_only_signature:
            if matches_as_sequence(match):
                code.pre += text_check(item) + "\n"
            code.pre += matcher.nested_text_checks(match, item)
        if item is None:
            # (what it checks still says what what it binds is)
            item = any_item
        elif not all_or_nothing and (is_partly_any or not is_class_like(match)):
            item_var = comp.get_temp_var("case_item")
            code.pre += item_var + " = " + item + "\n"
            item = item_var

        old_names = [name for name in code.names if name not in new_names]
        if comp.target_info >= (3, 10) and not only_checks_classes(comp, match):
            bound = add_python_match(code, matcher, match, item, old_names, new_names, hidden_names)
        else:
            translator = ConditionMaker(
                matcher, old_names + hidden_names, item,
                sequence_item=item if type_text is not None and is_not_text_type(type_text, data_type_fields) else None,
            )
            translator.match(match, item)
            code.conds += translator.conds
            if translator.compares and comp.use_mypy_types and not code.conds_comment:
                # (with --strict-equality, MyPy reports comparing something to what its type says that it can't be)
                code.conds_comment = "  " + comp.wrap_comment(" type: ignore[comparison-overlap, unused-ignore]")
            if translator.indexes and not code.index_comment:
                # (Pyright doesn't narrow data types on how many fields they have, so it reports the ones that don't have enough)
                code.index_comment = "  " + comp.wrap_comment(" pyright: ignore[reportGeneralTypeIssues]")
            code.pre += translator.pre
            code.setup += translator.setup
            code.binds += translator.binds
            code.handles_all = code.handles_all and translator.exact
            bound = [name for name, _ in translator.binds]
        code.unknown_names += [name for name in new_names if name not in bound]

    # work out what type checkers know that it can't be after this case
    if code.handles_all and all_or_nothing:
        code.checks.tracked.update(item for match, item in bound_args if "var" not in match)
    # (what's in a check for something that type checkers don't know, such as how many arguments there are, doesn't matter after it)
    elif code.handles_all and guard is not None and all("var" in match for match, _ in bound_args):
        # (type checkers know what isinstance checks for, but not what other functions do)
        guard_args = name_arg_regex.findall(known_check_regex.sub("", guard))
        code.checks.tracked.update(item for match, item in bound_args if item is not None and match[0] not in guard_args)
    return code


def add_python_match(code, matcher, match, item, old_names, new_names, hidden_names):
    """Add matching item against the given pattern with Python's match statement to the given CaseCode, where new_names are the
    names that the pattern binds other than those in old_names. Returns which of those it binds, leaving out hidden_names."""
    bound = old_names[:]
    class_vars = {}
    shadow = ""
    # (hidden_names has any of these already)
    mypy_hidden_names, matcher.mypy_hidden_names = matcher.mypy_hidden_names, ()
    # (MyPy thinks that the keys and values that those get when it doesn't know what's matched are objects, rather than Anys)
    suppress = hidden_names + (dict_rest_names(match) if matcher.comp.use_mypy_types else [])
    cases = matcher.python_cases(match, bound, class_vars, suppress=suppress)
    if len(cases) == 1:
        (pattern, _, _, _), = cases
        bound = bound[len(old_names):]
        shadow = matcher.case_binds[0] + "".join("assert " + cond + "\n" for cond in matcher.case_name_checks[0])
        item = shadow_subject(match, item)
    else:
        # (all of the alternatives have to be in one pattern, which can't bind anything, so another match does)
        class_vars = {}
        pattern, _ = matcher.python_pattern(match, old_names[:], class_vars, suppress=new_names)
        bound = []
        if any(name not in suppress for name in new_names) and item != any_item:
            top_level_matches, matcher.top_level_matches = matcher.top_level_matches, [(match, item)]
            shares_subject, matcher.shares_subject = matcher.shares_subject, False
            try:
                shadow, bound = matcher.type_checking_shadow_stmts(old_names=old_names, suppress=suppress)
            finally:
                matcher.top_level_matches = top_level_matches
                matcher.shares_subject = shares_subject
    matcher.mypy_hidden_names = mypy_hidden_names
    for cls, cls_var in class_vars.items():
        code.pre += cls_var + " = " + cls + "\n"
    if pattern != wildcard:
        code.matches.append((item, pattern))
    code.setup += shadow
    return bound


class ConditionMaker(object):
    """Translates a pattern to conditions that type checkers narrow what's matched on and what the pattern then binds, for
    the versions of Python that don't have a match statement. What it can't translate isn't in binds."""

    item_prefix = reserved_prefix + "_case_item"

    def __init__(self, matcher, bound_names, item, is_alternative=False, sequence_item=None):
        self.matcher = matcher
        self.comp = matcher.comp
        self.data_type_fields = matcher.comp.data_type_fields
        # what's matched, and whether this is for one of the alternatives of a pattern
        self.item = item
        self.is_alternative = is_alternative
        # what's known not to be a string if it's a sequence
        self.sequence_item = sequence_item
        # (what's in here already doesn't get bound)
        self.bound_names = bound_names[:]
        self.conds = []
        # code that runs before those get checked
        self.pre = ""
        # code that runs once those are true, before what binds the names
        self.setup = ""
        self.binds = []
        # whether the conditions are only false when the pattern doesn't match
        self.exact = True
        # whether any of them compare something to a constant
        self.compares = False
        # whether any of what's matched is an item of a sequence
        self.indexes = False

    def bind(self, name, item):
        """Bind a name."""
        if name != wildcard and name not in self.bound_names:
            self.bound_names.append(name)
            self.binds.append((name, item))

    def check(self, item, cond, narrows=True):
        """Add a condition that the given item has to pass, where narrows is whether not passing it could say what type it is."""
        # (type checkers don't know what it says about something for part of it to not be what it could only be)
        if narrows and item != self.item:
            self.exact = False
        # (what's only defined once the other conditions are true can't be in them)
        if item.startswith(self.item_prefix) and not (self.is_alternative and re.match(re.escape(self.item) + r"\b", item) is not None):
            self.setup += "assert " + cond + "\n"
            self.exact = False
        else:
            self.conds.append(cond)

    def class_is_usable(self, cls_name):
        """Whether the given code for a class means the same thing outside of the pattern and is something that isinstance takes."""
        return (
            dotted_name_regex.match(cls_name) is not None
            and cls_name not in ("None", "True", "False")
            and not self.matcher.uses_bound_name(cls_name, self.bound_names)
        )

    def check_class(self, item, cls_name):
        """Add a condition that the given item is an instance of just the given class."""
        cond = "_coconut.isinstance(" + item + ", " + cls_name + ")"
        # (type checkers don't let isinstance take a union with type parameters, and MyPy can't narrow on one any other way either)
        if could_be_union(self.comp, cls_name):
            if self.comp.use_mypy_types:
                self.pre += "_coconut.match_must_be_class(" + cls_name + ")\n"
            else:
                instance_var = self.comp.get_temp_var("case_instance")
                self.pre += instance_var + " = " + instance_value(self.comp, cls_name) + "  " + self.comp.wrap_comment(type_ignore_pyright) + "\n"
                cond = "_coconut.is_instance(" + item + ", " + instance_var + ")"
        self.check(item, cond)

    def match(self, tokens, item):
        """Translate the given pattern, which matches the code item."""
        if "var" in tokens:
            self.bind(tokens[0], item)
        elif "paren" in tokens:
            self.match(tokens[0], item)
        elif "as" in tokens:
            self.match(tokens[0], item)
            for name in tokens[1:]:
                self.bind(name, item)
        elif "and" in tokens:
            for match in tokens:
                self.match(match, item)
        elif "infix" in tokens or "isinstance_is" in tokens:
            cls_names = infix_classes(tokens)
            if cls_names is None or not all(self.class_is_usable(cls_name) for cls_name in cls_names):
                self.exact = False
            else:
                for cls_name in cls_names:
                    self.check_class(item, cls_name)
            self.match(tokens[0], item)
        elif "is" in tokens or "const" in tokens:
            const, = tokens
            if const == "None":
                self.check(item, item + " is None")
            elif const in ("True", "False"):
                self.check(item, "_coconut.isinstance(" + item + ", _coconut.bool) and " + item + " is " + const, narrows=False)
                self.compares = True
            elif item != any_item and is_literal(const):
                self.check(item, item + " == " + const, narrows=False)
                self.compares = True
            else:
                self.exact = False
        elif "or" in tokens:
            self.match_or(tokens, item)
        elif "data" in tokens or "class" in tokens or "data_or_class" in tokens:
            self.match_class(tokens, item)
        elif "sequence" in tokens or "implicit_tuple" in tokens or "star" in tokens:
            self.match_sequence(tokens, item)
        else:
            self.exact = False
            if "not" in tokens:
                checks = [
                    (kind, value) for kind, value in excluded_checks(tokens, self.data_type_fields, set(self.matcher.get_whole_pattern_names()))
                    if (kind, value) == ("is", "None") or kind == "class" and self.class_is_usable(value)
                ]
                if checks:
                    self.check(item, excluded_cond(item, checks))

    def match_or(self, tokens, item):
        """Translate a pattern with alternatives, whose names are left out."""
        alternatives = []
        for match in tokens:
            translator = ConditionMaker(self.matcher, self.bound_names, item, is_alternative=True, sequence_item=self.sequence_item)
            translator.match(match, item)
            self.pre += translator.pre
            self.exact = self.exact and translator.exact
            self.compares = self.compares or translator.compares
            self.indexes = self.indexes or translator.indexes
            if not translator.conds:
                return
            alternatives.append(" and ".join(translator.conds))
        self.check(item, "(" + " or ".join(alternatives) + ")")

    def match_class(self, tokens, item):
        """Translate a class or data pattern."""
        cls_name, matches = tokens
        if not self.class_is_usable(cls_name):
            self.exact = False
            return
        if matches:
            self.check(item, "_coconut.isinstance(" + item + ", " + cls_name + ")")
        else:
            self.check_class(item, cls_name)
        pos_matches, name_matches, star_match, dubstar_match = self.matcher.split_data_or_class_matches(matches)
        if star_match is not None or dubstar_match is not None:
            self.exact = False
        fields = self.data_type_fields.get(cls_name)
        is_data_type = cls_name in self.data_type_fields
        for i, match in enumerate(pos_matches):
            if cls_name in self_match_types and not is_data_type:
                # (class patterns for these match the whole value, but data patterns match its elements)
                if "data" in tokens or len(pos_matches) > 1:
                    self.exact = False
                else:
                    self.match(match, item)
            elif fields is not None and i < len(fields) and not any(field.startswith("*") for field in fields):
                self.match(match, item + "." + fields[i])
            elif "var" in match and match[0] == wildcard:
                pass
            elif fields is None and item != any_item and not ("class" in tokens and is_data_type):
                field_item = fields_tuple_func + "(" + fields_func + "(" + cls_name + ")(" + item + "))[" + str(i) + "]"
                self.match_part(match, field_item)
            else:
                self.exact = False
        for name, (match, _) in name_matches.items():
            if fields is not None and name in fields:
                self.match(match, item + "." + name)
            # (type checkers would report an attribute that they don't know about)
            elif "var" not in match:
                self.exact = False

    def match_part(self, tokens, item):
        """Translate the given pattern, which matches something that type checkers can't, or can't always, narrow without a name."""
        if "var" not in tokens:
            item_var = self.comp.get_temp_var("case_item")
            self.setup += item_var + " = " + item + "\n"
            item = item_var
        self.match(tokens, item)

    def match_sequence(self, tokens, item):
        """Translate a sequence pattern."""
        parts = sequence_parts(tokens)
        if parts is None:
            self.exact = False
            return
        before, capture, after, seq_type = parts
        cond = "_coconut.isinstance(" + item + ", _coconut.abc.Sequence)"
        # (sequence patterns only still match strings with a deprecation warning; type checkers think that there could be something
        #  that's both a string and e.g. a tuple, so if they'd see this for what's a tuple, they'd never see it as handled)
        if item != self.sequence_item:
            cond += " and not _coconut.isinstance(" + item + ", (_coconut.str, _coconut.bytes))"
        self.check(item, cond)
        num_elems = len(before) + len(after)
        self.indexes = self.indexes or num_elems > 0
        if capture is None:
            self.check(item, "_coconut.len(" + item + ") == " + str(num_elems))
        elif num_elems:
            self.check(item, "_coconut.len(" + item + ") >= " + str(num_elems))
        for i, match in enumerate(before):
            self.match_part(match, item + "[" + str(i) + "]")
        for i, match in enumerate(after):
            self.match_part(match, item + "[" + str(i - len(after)) + "]")
        if capture is not None:
            capture = strip_parens(capture)
            if "var" in capture and seq_type in ("(", "["):
                self.bind(capture[0], "_coconut." + ("list" if seq_type == "[" else "tuple") + "(" + item + ")[" + str(len(before)) + ":" + (str(-len(after)) if after else "") + "]")
            elif not ("var" in capture and capture[0] == wildcard):
                self.exact = False


# -----------------------------------------------------------------------------------------------------------------------
# SIGNATURES:
# -----------------------------------------------------------------------------------------------------------------------


def case_code_blocks(code):
    """Get the code for a CaseCode: (code that goes before the case, [the header of each block that it goes in, from the outermost
    to the innermost], code that goes in those before the code of the case)."""
    def add_comments(lines):
        """Add conds_comment to the lines that check something, and index_comment to those that get an item of something."""
        if not code.conds_comment and not code.index_comment:
            return lines
        return "".join(
            line
            + (code.conds_comment if line.startswith(("if ", "assert ")) else "")
            + (code.index_comment if index_regex.search(line) else "")
            + "\n" for line in lines.splitlines()
        )

    headers = []
    for item, pattern in code.matches:
        headers += ["match " + item + ":\n", "case " + pattern + ":\n"]
    conds = code.conds + ([] if code.handles_all else [unknown_cond])
    if conds:
        headers.append(add_comments("if " + " and ".join(conds) + ":\n"))
    before = ""
    if code.unknown_names:
        before += " = ".join(code.unknown_names) + " = " + any_value + "\n"
    before += add_comments(code.setup + "".join(name + " = " + item + "\n" for name, item in code.binds))
    return code.pre, headers, before


class SignatureSeparator(object):
    """Works out which of several type signatures a case is for.

    sig_codes is {the index of each case that the signature can reach: its CaseCode} for each signature, sig_types is {the name of
    each parameter: (its type's code, or None if it doesn't have one, the text of that)} for each, and guards is the guard, or
    None, of each case."""

    def __init__(self, comp, sig_codes, sig_types, guards):
        self.comp = comp
        self.sig_codes = sig_codes
        self.sig_types = sig_types
        self.guards = guards
        # {(index of the signature, what's matched): what cases_that_check returns}
        self.checking_cases = {}

    def cases_that_check(self, sig_ind, item):
        """Get ([the index of each case that looks_at the given thing], [that of each case that checks_inside it])."""
        if (sig_ind, item) not in self.checking_cases:
            codes = sorted(self.sig_codes[sig_ind].items(), key=lambda ind_and_code: ind_and_code[0])
            self.checking_cases[sig_ind, item] = (
                [case_ind for case_ind, code in codes if code.checks.looks_at(item)],
                [case_ind for case_ind, code in codes if code.checks.checks_inside(item)],
            )
        return self.checking_cases[sig_ind, item]

    def get_type(self, sig_ind, item):
        """Get the (code, text) of the type of the given thing that a pattern matches, where the code is None if we don't have it."""
        types = self.sig_types[sig_ind]
        if item is None:
            return None, None
        elif is_param(item):
            return types[item[len(param_prefix):]]
        param_match = param_regex.match(item)
        # (one of the arguments that a starred parameter gets)
        if param_match is not None and starred_index_regex.match(item[param_match.end():]) is not None:
            return types[param_match.group(1)]
        return None, param_regex.sub(lambda match: "(" + str(types[match.group(1)][1]) + ")", item)

    def get_items(self, case_ind, sig_ind):
        """Get [(what's matched, (its type's code, text), what the case needs it to be) for each pattern of the case]."""
        code = self.sig_codes[sig_ind][case_ind]
        guard = self.guards[case_ind]
        guard_match = isinstance_guard_regex.match(guard) if guard is not None else None
        items = []
        for item, needs, checked in code.items:
            if needs is None and guard_match is not None and item is not None:
                name, cls_name = guard_match.groups()
                if (name, item) in code.aliases or name in code.own_names and item == param_prefix + name:
                    needs = [("class", cls_name)]
                    checked = False
            items.append((item, self.get_type(sig_ind, item), needs, checked))
        return items

    def get_checks(self, case_ind, sig_ind):
        """Get what case_checks_code needs to make the rest of the given case unreachable if it's not for the given signature,
        None if we already know that it isn't, or False if its guard shouldn't be checked for the signature either."""
        if not self.sig_codes[sig_ind][case_ind].checks.can_match():
            return self.never_reached(case_ind, sig_ind)
        items = self.get_items(case_ind, sig_ind)
        checks = []
        for item, (type_code, type_text), needs, _ in items:
            cls_names = [need_class(*need) for need in needs or ()]
            if type_code is not None and cls_names and any(cls_names) and not all(cls_name == type_text for cls_name in cls_names):
                checks.append(("match_must_fit", self.could_fit(type_code, needs)))
            if item is not None and is_param(item) and any(self.guards[other_ind] is not None for other_ind in self.sig_codes[sig_ind] if other_ind < case_ind):
                checks.append(("nothing_left", item))
        for other_ind in range(sig_ind):
            if case_ind in self.sig_codes[other_ind]:
                conds = self.taken_conds(case_ind, items, self.get_items(case_ind, other_ind))
                if conds is not None:
                    if not conds:
                        return None
                    checks.append(("match_must_be_first", " and ".join(conds)))
        for other_ind in range(len(self.sig_codes)):
            if other_ind != sig_ind and case_ind in self.sig_codes[other_ind]:
                conds = self.unsure_conds(case_ind, sig_ind, items, self.get_items(case_ind, other_ind))
                if conds is not None:
                    if not conds:
                        return None
                    checks.append(("match_must_be_first", "_coconut.maybe_fits(" + " and ".join(conds) + ")"))
        return tuple(checks)

    def never_reached(self, case_ind, sig_ind):
        """Get what get_checks gives for a case that nothing that's for the given signature gets to."""
        # (a guard that says what something is could be what tells type checkers what's left for the cases after it)
        return False if self.guards[case_ind] is not None and not self.sig_codes[sig_ind][case_ind].checks.guard_narrows else None

    def unsure_conds(self, case_ind, sig_ind, items, other_items):
        """Get the conditions for the given case, which has the given items for the given signature, to be able to get what's for
        another signature, for which it has other_items, if whether it does depends on what's inside of an argument, as in
        'case([int(x)])' for both a List[int] and a List[str], or 'case([x])' after that, or on what a function that an earlier
        case calls on it says, as in 'case(list(xs))' after 'case(is_ints -> True)', or None if it doesn't. Type checkers can
        only follow some of that, so they could think that it gets what's only for one of the signatures for the other one too."""
        case_codes = self.sig_codes[sig_ind]
        checks = case_codes[case_ind].checks
        conds = []
        unsure_conds = []
        is_unsure = False
        for (item, (type_code, type_text), needs, _), (_, (other_type_code, other_type_text), _, _) in zip(items, other_items):
            if type_text == other_type_text:
                continue
            looking_cases, inside_cases = self.cases_that_check(sig_ind, item)
            if checks.checks_inside(item) or (
                needs is not None and item is not None and looking_cases and looking_cases[0] < case_ind
                and checks.might_be_handled((item,), [code.checks for earlier_ind, code in case_codes.items() if earlier_ind < case_ind], type_text)
            ):
                is_unsure = True
            else:
                for earlier_ind in inside_cases:
                    if earlier_ind >= case_ind:
                        break
                    earlier_needs = next((earlier_needs for earlier_item, earlier_needs, _ in case_codes[earlier_ind].items if earlier_item == item), None)
                    if type_code is None or earlier_needs is None:
                        is_unsure = True
                    else:
                        unsure_conds.append(self.could_fit(type_code, earlier_needs))
            if needs == [sequence_need] and other_type_text in ("str", "bytes"):
                return None
            elif needs is not None and other_type_code is not None:
                conds.append("(" + self.could_fit(other_type_code, needs) + ")")
        if not is_unsure:
            if not unsure_conds:
                return None
            conds.append("(" + " or ".join(OrderedDict.fromkeys(unsure_conds)) + ")")
        return conds

    def could_fit(self, type_code, needs):
        """Get a condition for whether something of the given type could be one of the things that needed_types returned."""
        conds = []
        for cls_name in OrderedDict.fromkeys(need_class(*need) for need in needs):
            if cls_name is None:
                conds.append("_coconut.value_fits(" + exact_type(type_code) + ", None)")
            else:
                if cls_name in generic_fits:
                    fits_func, sub_cls_names = generic_fits[cls_name]
                else:
                    cls_value = type_value("_coconut.typing.Tuple[_coconut.object, ...]") if cls_name == "tuple" else instance_value(self.comp, cls_name)
                    fits_func, sub_cls_names = "_coconut.instance_fits(_coconut.exactly(" + cls_value + "), ", ()
                for name in (cls_name,) + sub_cls_names:
                    conds.append("_coconut.class_fits(" + exact_type(type_code) + ", " + name + ")")
                for part in split_union_type(type_code):
                    # (sequence patterns aren't for strings)
                    if part != "None" and not (cls_name == sequence_need[1] and part in ("str", "bytes")):
                        conds.append(fits_func + type_value(part) + ")")
        return " or ".join(conds)

    def taken_conds(self, case_ind, items, other_items):
        """Get the conditions for an earlier signature, for which the given case has other_items, to always take the calls that the
        case gets with a signature for which it has the given items, or None if it doesn't always do that."""
        conds = []
        needs_any = False
        others = []
        for (_, (type_code, type_text), needs, _), (_, (other_type_code, other_type_text), _, _) in zip(items, other_items):
            if type_text == other_type_text:
                continue
            elif other_type_code is None:
                return None
            elif needs is not None:
                for kind, value in needs:
                    if value != other_type_text:
                        cond = "_coconut." + kind + "_fits(" + exact_type(other_type_code) + ", " + value + ")"
                        if kind == "class":
                            cond = "(" + cond + " or _coconut.value_fits(" + exact_type(other_type_code) + ", " + instance_value(self.comp, value) + "))"
                        conds.append(cond)
                needs_any = True
            else:
                others.append((type_code, other_type_code))
        # (what a case needs says which signature it's for, whatever the rest is)
        if not needs_any:
            for type_code, other_type_code in others:
                # (what gets to a guard could be what the earlier signature takes, but a case without one takes what's left)
                if type_code is None or self.guards[case_ind] is None:
                    return None
                conds.append("_coconut.value_fits(" + exact_type(type_code) + ", " + type_value(other_type_code) + ")")
        return conds

    def get_reach(self):
        """Work out which cases are for which signatures. Returns ({(case_ind, sig_ind): what get_checks gives}, [the names that
        each case binds that are the same type for all the signatures that it could be for, or that it already needs to be of
        one that's only for some of them, or None if there's only one signature that it could be for]), where the first has None
        for any case that we can't tell which of its signatures it's for, or that isn't for the signature, or False if its guard
        isn't either."""
        reach = OrderedDict(((case_ind, sig_ind), self.get_checks(case_ind, sig_ind)) for sig_ind, case_codes in enumerate(self.sig_codes) for case_ind in case_codes)
        all_plain_names = []
        for case_ind in range(len(self.guards)):
            sig_inds = [sig_ind for sig_ind in range(len(self.sig_codes)) if reach.get((case_ind, sig_ind)) not in (None, False)]
            if len(sig_inds) > 1:
                # (if the earlier cases might handle everything for only some of the signatures, this one is for the others)
                left_inds = [
                    sig_ind for sig_ind in sig_inds
                    if not self.sig_codes[sig_ind][case_ind].checks.is_all_handled(
                        [code.checks for other_ind, code in self.sig_codes[sig_ind].items() if other_ind < case_ind],
                    )
                ]
                for sig_ind in sig_inds if left_inds else ():
                    if sig_ind not in left_inds:
                        reach[case_ind, sig_ind] = self.never_reached(case_ind, sig_ind)
                sig_inds = left_inds or sig_inds
            if len(sig_inds) <= 1:
                all_plain_names.append(None)
                continue
            all_plain_names.append(self.get_plain_names(case_ind, sig_inds))
            sig_items = [self.get_items(case_ind, sig_ind) for sig_ind in sig_inds]
            differ = [len(set(type_text for _, (_, type_text), _, _ in items)) > 1 for items in zip(*sig_items)]
            # (what a case needs says which signature it's for)
            if any(differs and needs is not None for (_, _, needs, _), differs in zip(sig_items[0], differ)):
                continue
            for sig_ind, items in zip(sig_inds, sig_items):
                earlier = [code.checks for other_ind, code in self.sig_codes[sig_ind].items() if other_ind < case_ind]
                checks = self.sig_codes[sig_ind][case_ind].checks
                if any(
                    differs and (checked or item is not None and checks.might_be_handled((item,), earlier, type_text))
                    for (item, (_, type_text), _, checked), differs in zip(items, differ)
                ):
                    reach[case_ind, sig_ind] = None
        return reach, all_plain_names

    def get_plain_names(self, case_ind, sig_inds):
        """Get the names that the given case binds that are the same type for all the given signatures, or that the case already
        needs to be of one that's only for some of them."""
        names = None
        types = {}
        for sig_ind in sig_inds:
            code = self.sig_codes[sig_ind][case_ind]
            item_names = dict((item, name) for name, item in code.aliases)
            item_names.update((param_prefix + name, name) for name in code.own_names)
            sig_names = set()
            for item, (_, type_text), needs, _ in self.get_items(case_ind, sig_ind):
                name = item_names.get(item)
                if name is not None and (needs is not None or types.setdefault(name, type_text) == type_text):
                    sig_names.add(name)
            names = sig_names if names is None else names & sig_names
        return names


def case_checks_code(checks, check_var, type_ignore):
    """Get the code that makes what's after it unreachable if any of the given checks (from SignatureSeparator.get_checks) says
    that the case isn't for the signature.

    Pyright still checks functions, and sometimes loops, in code that's only unreachable since a call never returns, with the types
    that the names that they use would have if it did return, but not after a match statement that nothing gets past, so that gets
    used if check_var, the name for a variable to match, is given.
    type_ignore is a comment for errors about the types on these lines, since those of another signature could have type variables
    that this one doesn't, and a class doesn't always have to be something that type checkers accept as a type."""
    if check_var is None:
        return "".join(
            "_coconut." + kind + "(" + cond + ")  " + type_ignore + "\n"
            for kind, cond in checks if kind != "nothing_left"
        )
    elif not checks:
        return ""
    conds = ["(" + cond + ")" if kind == "match_must_be_first" else "_coconut." + kind + "(" + cond + ")" for kind, cond in checks]
    return (
        check_var + " = " + " or ".join(conds).replace("_coconut.match_must_fit(", "_coconut.misfit(") + "  " + type_ignore + "\n"
        + "match " + check_var + ":\n" + openindent + "case _coconut.fits():\n" + openindent + unchecked_body + "\n" + closeindent + closeindent
    )


def any_if_misfit_code(names, check_var):
    """Get the code that goes after what case_checks_code gave for the given check_var to give the given names the type Any if that
    makes it unreachable, and otherwise leave the types that they have alone. Otherwise, they'd be of type Never, but Pyright still
    checks any functions that use them, in which it doesn't allow doing everything with a Never (such as iterating over it)."""
    return (
        "if " + unknown_cond + ":\n" + openindent
        + " = ".join(names) + " = " + any_value + "\n"
        # (this has to come last for Pyright to see that it never returns)
        + "_coconut.only_for_never(" + check_var + ")\n" + closeindent
    ) if names else ""


def checks_other_names(code, plain_names, all_names):
    """Whether the given code of a case could check for something that's only for one of the signatures that the case could be
    for, going by what get_plain_names returned and all the names that the case binds."""
    return type_check_regex.search(code) is not None or any(
        name in all_names and name not in plain_names
        for line in cond_line_regex.findall(code)
        for name in name_arg_regex.findall(line)
    )


def may_check_for_all(code, names):
    """Whether several conditions in the given code of a case could check for everything that one of the given names could be."""
    all_names = [set(name_regex.findall(cond)) for cond in if_line_regex.findall(code) if not number_check_regex.search(cond)]
    return any(len([True for cond_names in all_names if name in cond_names]) > 1 for name in names)


def need_class(kind, value):
    """Get the class that something that needed_types returned is an instance of, or None for None, which type checkers don't
    think that anything else could be."""
    if kind == "class":
        return value
    elif value == "None":
        return None
    elif value in ("True", "False"):
        return "_coconut.bool"
    elif value.endswith(unwrapper):
        return "_coconut.bytes" if value.startswith("b") else "_coconut.str"
    return "_coconut.float" if "." in value else "_coconut.int"


def type_value(type_code):
    """Get code for something of the given type."""
    return "_coconut.typing.cast(" + type_code + ", None)"


def instance_value(comp, cls_name):
    """Get code for an instance of the given name of a class, or of any of several classes, in a pattern."""
    value = type_value(cls_name)
    if could_be_union(comp, cls_name):
        value = "_coconut.instance_of(" + cls_name + ", " + value + ")"
    return value


def exact_type(type_code):
    """Get code for something of the given type that type checkers don't take for something of any type that allows it."""
    return "_coconut.exactly(" + type_value(type_code) + ")"

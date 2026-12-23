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
at the start of the body of the first signature.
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
    get_match_names,
    get_all_match_names,
)
from coconut.compiler.util import split_at_top_level
from coconut.compiler.exhaustiveness import (
    NOTHING,
    Unanalyzable,
    combine_names,
    dotted_name_regex,
    fields_func,
    implied_checks,
    is_literal,
    pattern_coverage,
    pattern_names,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# what the parameters of the type signatures are called while the variables of the cases get renamed
param_prefix = reserved_prefix + "_param_"
param_regex = lazy_regex(r"\b" + param_prefix + r"(\w+)", re.U)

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

# code that could still be checked when it's unreachable (see case_checks_code)
own_flow_regex = lazy_regex(r"\b(?:def|lambda)\b|^[ \t" + openindent + closeindent + r"]*(?:async[ \t]+)?(?:for|while)\b", re.M)

# a guard that checks that something is an instance of a class
isinstance_guard_regex = lazy_regex(r"(?:_coconut\.)?\(?isinstance\)?\(([^\W\d]\w*), ([^\W\d][\w.]*)\)(?:\Z| and (?!.*\b(?:or|if|lambda)\b))", re.U)

# annotations that allow anything, and ones that allow anything for part of what they're for
any_type_regex = lazy_regex(r"(?:.*\|)?\s*(?:[\w.]+\.)?Any\s*(?:\|.*)?\Z", re.U | re.S)
partly_any_regex = lazy_regex(r"\bAny\b", re.U)

# annotations that there's nothing to narrow in
simple_type_regex = lazy_regex(
    r"(?:_coconut\.)?(?:int|str|float|bool|bytes|complex)\Z|(?:[\w.]+\.)?(?:[Ll]ist|[Dd]ict|[Ss]et|Sequence|Iterable|Iterator|Mapping|Callable)\[[^|]*\]\Z",
    re.U,
)

# annotations that aren't for strings, ones that aren't for tuples, and ones that are for any of several types
not_text_type_regex = lazy_regex(
    r"(?:[\w.]+\.)?(?:[Tt]uple|[Ll]ist|[Dd]ict|(?:[Ff]rozen)?[Ss]et)(?:\[.*\])?\Z|(?:_coconut\.)?(?:None|int|float|bool|complex)\Z", re.U | re.S,
)
not_tuple_type_regex = lazy_regex(
    r"(?:[\w.]+\.)?(?:[Ll]ist|[Dd]ict|(?:[Ff]rozen)?[Ss]et)(?:\[.*\])?\Z|(?:_coconut\.)?(?:None|int|float|bool|complex|str|bytes)\Z", re.U | re.S,
)
union_type_regex = lazy_regex(r"(?:[\w.]+\.)?(?:Union|Optional)\[(.*)\]\Z", re.U | re.S)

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

    Returns ([(pattern, the code for what it matches, or None if that isn't known), ...], whether the case takes every call
    that the signature allows), or None if it doesn't take any of them."""
    sig_pos_params, sig_star_param, sig_kwd_params, sig_dubstar_param = signature
    pos_only_args, req_args, default_args, star_arg, kwd_only_args, dubstar_arg = case_args
    pos_args = pos_only_args + req_args + default_args
    optional_params = dict([(name, optional) for name, optional, _ in sig_pos_params] + list(sig_kwd_params))
    kwd_names = [name for name, _, pos_only in sig_pos_params if not pos_only] + [name for name, _ in sig_kwd_params]
    # the parameters that no pattern has taken yet
    left = [name for name, _, _ in sig_pos_params] + [name for name, _ in sig_kwd_params]
    takes_all = True
    bound = []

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

    for i, arg in enumerate(pos_args):
        match, default = arg if isinstance(arg, tuple) else (arg, None)
        names = [] if i < len(pos_only_args) else get_match_names(match)
        own_name = sig_pos_params[i][0] if i < len(sig_pos_params) else None
        other_names = [name for name in names if name in kwd_names and name != own_name and (own_name is not None or name in left)]
        if own_name is not None:
            # (an argument can only be passed by position or by keyword, so if another pattern gets it when it's passed by
            #  keyword, then only one of the two patterns can get anything)
            keyword_defaults = [kwd_default for kwd_names_taken, kwd_default in by_keyword if own_name in kwd_names_taken and own_name in kwd_names]
            if None in keyword_defaults:
                if default is None:
                    return None
            else:
                item = take_param(own_name)
            if other_names or keyword_defaults:
                # (passing the arguments by keyword gives the patterns something else than passing them by position does)
                item = None
                takes_all = False
        elif other_names:
            item = take_param(other_names[0])
        elif sig_star_param is not None:
            item = None if unpacked or default is not None else param_prefix + sig_star_param + "[" + str(i - len(sig_pos_params)) + "]"
            takes_all = False
        elif default is not None:
            item = None
        elif sig_dubstar_param is not None and names:
            item = None if unpacked else param_prefix + sig_dubstar_param + "[" + str_of(names[0]) + "]"
            takes_all = False
        else:
            return None
        bound.append((match, item))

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
        bound.append((star_arg, item))
    elif sig_star_param is not None:
        takes_all = False

    takes_extras = False
    for match, default in kwd_only_args:
        names = get_match_names(match)
        param_names = [name for name in names if name in left and name in kwd_names]
        if param_names:
            item = take_param(param_names[0])
            takes_all = takes_all and (default is not None or not optional_params[param_names[0]])
        elif sig_dubstar_param is not None:
            item = None if unpacked or default is not None else param_prefix + sig_dubstar_param + "[" + str_of(names[0]) + "]"
            takes_all = False
            takes_extras = True
        elif default is not None:
            item = None
        else:
            return None
        bound.append((match, item))

    if dubstar_arg is not None:
        bound.append((dubstar_arg, param_prefix + sig_dubstar_param if sig_dubstar_param is not None and not left and not takes_extras else None))
    elif sig_dubstar_param is not None:
        takes_all = False
    elif not all(optional_params[name] for name in left):
        return None
    elif left:
        takes_all = False
    return bound, takes_all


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
        if "as" in check:
            check = strip_parens(check[0])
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
        parts, _ = split_at_top_level(union.group(1), ",")
    return [sub_part for part in parts if part.strip() for sub_part in split_union_type(part)]


def is_not_text_type(type_text, data_type_fields):
    """Whether the given annotation is known not to allow any strings."""
    return all(
        not_text_type_regex.match(part) is not None or part.split("[", 1)[0] in data_type_fields
        for part in split_union_type(type_text)
    )


def dict_rest_names(tokens):
    """Get the names that '**name' in any dictionary pattern in the given pattern binds."""
    names = [tokens[1]] if "dict" in tokens and len(tokens) > 1 else []
    for toks in tokens:
        if not isinstance(toks, str):
            names += dict_rest_names(toks)
    return names


def sequence_parts(tokens):
    """Get (the patterns before what the given sequence pattern captures the rest as, that, or None if it doesn't, those after it,
    "(" or "[" if everything else in the pattern is one of those), or None if it's not known how many patterns there are."""
    if "implicit_tuple" in tokens:
        return list(tokens), None, [], None
    before, capture, after, seq_type = [], None, [], None
    for group in tokens:
        if "capture" in group and len(group) == 1 and capture is None:
            capture, = group
            continue
        elems = after if capture is not None else before
        if "literal" in group:
            for lit_type, matches in group:
                seq_type = lit_type if seq_type in (None, lit_type) else "mixed"
                elems += list(matches)
        elif "elem" in group:
            elems += list(group)
        else:
            return None
    return before, capture, after, "[" if "star" in tokens else seq_type


# -----------------------------------------------------------------------------------------------------------------------
# EARLIER CASES:
# -----------------------------------------------------------------------------------------------------------------------


class CaseChecks(object):
    """What a case checks, and what it binds its names to, for working out what the cases after it can't get.

    Type checkers only know that about something that a case matches as a whole. If a case handles e.g. every Cons(None) or every
    (None, None), they'd report that x could still be None in a later Cons(x) or (None, x), so x has to be an Any instead."""
    __slots__ = ("comp", "checks", "names", "guard", "any_of_checks", "tracked", "unseen")

    def __init__(self, comp, case_ind, bound_args, guard):
        self.comp = comp
        # {(what's matched, the field or index of what in that, ...): [(kind, value, whether not being it could say what it is), ...]}
        self.checks = OrderedDict()
        # [(name, what it's bound to, as above), ...]
        self.names = []
        self.guard = guard
        # the same as checks, but for checks only one of which might be true
        self.any_of_checks = OrderedDict()
        # what's matched that type checkers know what it can't be after this case
        self.tracked = set()
        # {what's checked in a way that type checkers can't see, as above: whether that stays so if they see that it's of some class}
        self.unseen = {}
        for i, (match, item) in enumerate(bound_args):
            # (what isn't known isn't the same as anything else)
            self.add_match(match, (item if item is not None else "?" + str(case_ind) + "_" + str(i),))
        if guard is not None:
            guard_checks = self.any_of_checks if or_regex.search(guard) else self.checks
            guard_names = [(name, pos) for name, pos in self.names if any(
                not guard[:mention.start()].endswith("len(") for mention in checked_name_regex(name).finditer(guard)
            )]
            for name, pos in guard_names or [(None, ("guard",))]:
                guard_checks.setdefault(pos, []).append(("other", guard, True))
        # (a name that's bound more than once has to be bound to the same thing)
        bound_names = [name for name, _ in self.names]
        for name, pos in self.names:
            if bound_names.count(name) > 1:
                self.any_of_checks.setdefault(pos, []).append(("other", name, True))
                self.unseen[pos] = True

    def add_check(self, pos, kind, value, narrows=False, is_seen=True):
        """Add a check for the given thing, where is_seen is whether type checkers see it."""
        self.checks.setdefault(pos, []).append((kind, value, narrows))
        if not is_seen:
            self.unseen.setdefault(pos, False)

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
        elif "and" in tokens or "or" in tokens:
            for match in tokens:
                self.add_match(match, pos)
            # (Python patterns only have the first of these that isn't a name)
            if "and" in tokens and has_match_statement and len([match for match in tokens if "var" not in strip_parens(match)]) > 1:
                self.unseen[pos] = True
            elif "or" in tokens and pos in self.unseen:
                self.unseen[pos] = True
        elif "infix" in tokens or "isinstance_is" in tokens:
            cls_names = infix_classes(tokens)
            if cls_names is None:
                self.add_check(pos, "other", str(tokens[1:]), narrows=True, is_seen=False)
            else:
                is_seen = (
                    all(dotted_name_regex.match(cls_name) is not None for cls_name in cls_names)
                    and (not has_match_statement or len(cls_names) == 1 and "var" in strip_parens(tokens[0]))
                )
                for cls_name in cls_names:
                    tuple_match = class_tuple_regex.match(cls_name)
                    for name in tuple_match.group(1).split(",") if tuple_match is not None else [cls_name]:
                        self.add_check(pos, "class", name.strip(), narrows=True, is_seen=is_seen)
                    if tuple_match is not None:
                        self.unseen[pos] = True
            self.add_match(tokens[0], pos)
        elif "is" in tokens or "const" in tokens:
            const, = tokens
            is_seen = const in ("None", "True", "False") or has_match_statement and is_literal(const)
            self.add_check(pos, "value", self.comp.case_def_text(const), narrows=const in ("None", "True", "False"), is_seen=is_seen)
        elif "data" in tokens or "class" in tokens or "data_or_class" in tokens:
            cls_name, matches = tokens
            self.add_check(pos, "class", cls_name, narrows=True, is_seen=dotted_name_regex.match(cls_name) is not None)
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
            parts = sequence_parts(tokens)
            if parts is None:
                self.add_check(pos, "other", str(tokens), is_seen=False)
                return
            before, capture, after, _ = parts
            self.add_check(pos, "sequence", (len(before) + len(after), capture is None))
            for i, match in enumerate(before):
                self.add_match(match, pos + (i,))
            for i, match in enumerate(after):
                self.add_match(match, pos + (i - len(after),))
            if capture is not None:
                self.add_match(capture, pos + ("*",))
        elif "dict" in tokens:
            keys = [self.comp.case_def_text(key) for key, _ in tokens[0]]
            # (MyPy doesn't narrow what a dictionary pattern matches, and Pyright only if the pattern has any keys)
            is_seen = has_match_statement and not self.comp.use_mypy_types and bool(keys)
            self.add_check(pos, "dict", ", ".join(keys), narrows=not keys and len(tokens) > 1, is_seen=is_seen)
            for key, (_, match) in zip(keys, tokens[0]):
                self.add_match(match, pos + ("[" + key + "]",))
        else:
            self.add_check(pos, "other", str(tokens), narrows="view" in tokens, is_seen=False)

    def compare_checks(self, check, other_check):
        """Get whether passing the given check means that other_check passes, or None if it can't, or "unsure" if it could but
        doesn't always, assuming that it does if there's no way to tell."""
        kind, value, _ = check
        other_kind, other_value, _ = other_check
        if kind == other_kind == "sequence":
            length, exact = value
            other_length, other_exact = other_value
            if exact:
                return True if length == other_length or not other_exact and length > other_length else None
            elif other_exact:
                return None if length > other_length else "unsure"
            return True if length >= other_length else "unsure"
        elif value == other_value:
            return True
        elif kind == other_kind == "value":
            return None
        elif kind == other_kind == "class":
            # (data types can't have the same instances as each other, and neither can the built-in types, other than bool and int)
            for unrelated in (self.comp.data_type_fields, self_match_types):
                if value in unrelated and other_value in unrelated and set((value, other_value)) != set(("int", "bool")):
                    return None
            return True
        elif kind == other_kind or "other" in (kind, other_kind):
            return True
        # (other than None, instances of a class could be any of the rest, none of which could be each other)
        return True if "class" in (kind, other_kind) and "None" not in (value, other_value) else None

    def implies(self, pos, other_checks):
        """Get what compare_checks does for what this case checks that the given thing is and any of the given checks for it."""
        results = [self.compare_checks(check, other_check) for check in self.checks.get(pos, ()) for other_check in other_checks]
        if not results:
            return "unsure"
        return True if True in results else "unsure" if "unsure" in results else None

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
            type_text = get_type_text(pos[0]) if len(pos) == 1 else None
            has_simple_type = type_text is not None and simple_type_regex.match(type_text) is not None
            if self.might_be_handled(pos, earlier, type_text, uses_field, has_simple_type) or self.is_unseen(pos, uses_field, has_simple_type):
                names.append(name)
        return names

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
                for kind, value, _ in self.checks.get(checked_pos, ())
            )):
                return True
        return False

    def checks_inside(self, item):
        """Whether this case checks anything about part of the given thing that it matches."""
        return any(pos[0] == item and len(pos) > 1 for checks in (self.checks, self.any_of_checks) for pos in checks)

    def might_be_handled(self, pos, earlier, type_text=None, uses_field=lambda field: False, only_fields=False):
        """Whether the given CaseChecks of the earlier cases might handle everything that's of some type for the given thing (unless
        only_fields), whose type is type_text (or None if it isn't known), or for any of its fields that uses_field is true for,
        without type checkers knowing that."""
        could_be_tuple = type_text is None or any(not_tuple_type_regex.match(part) is None for part in split_union_type(type_text))
        unsure = {}
        lengths = {}
        for case in earlier:
            for all_checks in (case.checks, case.any_of_checks):
                for checked_pos, checks in all_checks.items():
                    if checked_pos[:len(pos)] != pos:
                        continue
                    narrows = any(narrows for _, _, narrows in checks)
                    checked_lengths = [value for kind, value, _ in checks if kind == "sequence"]
                    if not narrows and not checked_lengths:
                        continue
                    if checked_pos != pos:
                        # (what a field of something is only matters if the case uses that)
                        if not uses_field(checked_pos[len(pos)]):
                            continue
                    elif only_fields or narrows and len(pos) == 1 and pos[0] in case.tracked:
                        continue

                    # what the case needs everything else to be
                    others = [
                        (other_pos, other_checks) for other_pos, other_checks in case.checks.items()
                        if (all_checks is not case.checks or other_pos != checked_pos)
                        # (using a field of something needs it to be what has that)
                        and not (len(pos) <= len(other_pos) < len(checked_pos) and checked_pos[:len(other_pos)] == other_pos)
                    ]
                    if all_checks is case.checks and case.any_of_checks:
                        others.append((("guard",), [("other", str(case.any_of_checks), True)]))
                    results = [(other_pos, tuple(other_checks), self.implies(other_pos, other_checks)) for other_pos, other_checks in others]
                    if self.implies(checked_pos, checks) is None or any(result is None for _, _, result in results):
                        continue

                    if narrows:
                        maybe_not = [(other_pos, other_checks) for other_pos, other_checks, result in results if result == "unsure"]
                        for other_pos, other_checks in maybe_not:
                            unsure.setdefault((checked_pos, other_pos), set()).add(other_checks)
                        # (several cases could handle everything between them)
                        if not maybe_not or any(len(unsure[checked_pos, other_pos]) > 1 for other_pos, _ in maybe_not):
                            return True
                    # (type checkers know the length of a tuple, but not that everything that a pattern is for that's longer than some
                    #  other length is handled, or, without a match statement, that its elements are)
                    elif could_be_tuple and (
                        any(length > 0 and not exact for length, exact in checked_lengths)
                        or self.comp.target_info < (3, 10) and any(
                            len(other_pos) > len(checked_pos) and other_pos[:len(checked_pos)] == checked_pos
                            and any(narrows for _, _, narrows in other_checks)
                            for other_pos, other_checks in case.checks.items()
                        )
                    ):
                        return True
                    else:
                        lengths.setdefault(checked_pos, set()).update(checked_lengths)
                        other_lengths = [length for length, exact in lengths[checked_pos] if not exact]
                        if other_lengths and all((length, True) in lengths[checked_pos] for length in range(min(other_lengths))):
                            return True
        return False


@memoize()
def checked_name_regex(name):
    """Get a regex for any use of the given name that could check for what it is, other than comparing it to something or doing
    something with it."""
    return re.compile(r"(?<![\w.])(?<![<>%*/+-] )(?<![=!<>]= )" + name + r"(?!\w)(?!\s*(?:[<>%*/+.\[-]|[=!]=|=(?!=)))", re.U)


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


def make_case_code(matcher, bound_args, takes_all, guard, body, param_types, earlier):
    """Make the CaseCode for the case with the given matcher, guard, and body whose patterns match what bind_case_args returned,
    where param_types is what Compiler.case_def_param_types returned for the signature, and earlier has the CaseCode for each of the
    cases before it."""
    comp = matcher.comp
    data_type_fields = comp.data_type_fields
    code = CaseCode()
    bound_args = [(strip_parens(match), item) for match, item in bound_args]
    code.handles_all = (
        takes_all
        # (a case that binds the same name twice only matches when the values it binds are equal, like one with a guard)
        and combine_names([pattern_names(match) for match, _ in bound_args]) is not None
        and all("var" in match or item is not None and handles_what_it_shows(match, data_type_fields) for match, item in bound_args)
    )
    # (what the patterns say that something is then doesn't matter for the next cases)
    all_or_nothing = code.handles_all and guard is None and len([match for match, _ in bound_args if "var" not in match]) <= 1
    code.checks = CaseChecks(comp, len(earlier), bound_args, guard)
    hidden_names = code.checks.names_not_to_check(
        [case_code.checks for case_code in earlier],
        (guard or "") + "\n" + body,
        lambda item: param_types[param_regex.match(item).group(1)][1] if is_param(item) else None,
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
            elif translator.indexes and not comp.use_mypy_types and not code.index_comment:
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
    elif guard is not None and all("var" in match for match, _ in bound_args):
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
    # (MyPy thinks that the keys and values that those get when it doesn't know what's matched are objects, rather than Anys)
    cases = matcher.python_cases(match, bound, class_vars, suppress=hidden_names + (dict_rest_names(match) if matcher.comp.use_mypy_types else []))
    if len(cases) == 1:
        (pattern, _, _, _), = cases
        bound = bound[len(old_names):]
    else:
        # (all of the alternatives have to be in one pattern, which can't bind anything, so another match does)
        class_vars = {}
        pattern, _ = matcher.python_pattern(match, old_names[:], class_vars, suppress=new_names)
        bound = []
        if new_names and not old_names and item != any_item and not hidden_names:
            top_level_matches, matcher.top_level_matches = matcher.top_level_matches, [(match, item)]
            shares_subject, matcher.shares_subject = matcher.shares_subject, False
            try:
                shadow, bound = matcher.type_checking_shadow_stmts()
            finally:
                matcher.top_level_matches = top_level_matches
                matcher.shares_subject = shares_subject
    for cls_name, cls_var in class_vars.items():
        code.pre += cls_var + " = _coconut.match_class(" + cls_name + ", " + cls_name + ")\n"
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
                field_item = fields_func + "(" + cls_name + ")(" + item + ")[" + str(i) + "]"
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

    def get_type(self, sig_ind, item):
        """Get the (code, text) of the type of the given thing that a pattern matches, where the code is None if we don't have it."""
        types = self.sig_types[sig_ind]
        if item is None:
            return None, None
        elif is_param(item):
            return types[item[len(param_prefix):]]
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
        """Get what case_checks_code needs to make the rest of the given case unreachable if it's not for the given signature, or
        None if we already know that it isn't."""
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

    def unsure_conds(self, case_ind, sig_ind, items, other_items):
        """Get the conditions for the given case, which has the given items for the given signature, to be able to get what's for
        another signature, for which it has other_items, if whether it does depends on what's inside of an argument, as in
        'case([int(x)])' for both a List[int] and a List[str], or 'case([x])' after that, or None if it doesn't. Type checkers can
        only follow some of that, so they could think that it gets what's only for one of the signatures for the other one too."""
        conds = []
        unsure_conds = []
        is_unsure = False
        for (item, (type_code, type_text), needs, _), (_, (other_type_code, other_type_text), _, _) in zip(items, other_items):
            if type_text == other_type_text:
                continue
            elif self.sig_codes[sig_ind][case_ind].checks.checks_inside(item):
                is_unsure = True
            else:
                for earlier_ind, code in self.sig_codes[sig_ind].items():
                    if earlier_ind < case_ind and code.checks.checks_inside(item):
                        earlier_needs = next(earlier_needs for earlier_item, earlier_needs, _ in code.items if earlier_item == item)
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
        for any case that we can't tell which of its signatures it's for."""
        reach = OrderedDict(((case_ind, sig_ind), self.get_checks(case_ind, sig_ind)) for sig_ind, case_codes in enumerate(self.sig_codes) for case_ind in case_codes)
        all_plain_names = []
        for case_ind in range(len(self.guards)):
            sig_inds = [sig_ind for sig_ind in range(len(self.sig_codes)) if reach.get((case_ind, sig_ind)) is not None]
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

    Pyright still checks functions, and sometimes loops, in code that's only unreachable since a call never returns, but not after
    a match statement that nothing gets past, so that gets used if check_var, the name for a variable to match, is given.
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
    # (MyPy sees what isn't a type as an Any)
    if could_be_union(comp, cls_name) and not comp.use_mypy_types:
        value = "_coconut.instance_of(" + cls_name + ", " + value + ")"
    return value


def exact_type(type_code):
    """Get code for something of the given type that type checkers don't take for something of any type that allows it."""
    return "_coconut.exactly(" + type_value(type_code) + ")"

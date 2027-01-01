#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Type-checker-only exhaustiveness checks and narrowing for pattern-matching.

Coconut can't know the types of the things being matched, but type checkers can, so for
each match, we generate (behind "if TYPE_CHECKING:", so it never runs) a decision tree of
isinstance and literal checks over the subject and its fields that mirrors the cases. Every
path that ends in "pass" is definitely handled by some case, and at every point where
something might be left over, we pass the unhandled remainder to a checking function that
type checkers will reject if anything is in fact left over.

We also work out what each case knows about what's being matched (that it's an instance of the
class in its pattern, and that it isn't of those that the earlier cases handled), which type
checkers get told about in assertions that never run either, since what the compiled code
actually checks is a copy of what's being matched, so that's all that they'd narrow.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import itertools
from collections import OrderedDict

from coconut.constants import (
    openindent,
    closeindent,
    strwrapper,
    unwrapper,
    self_match_types,
    wildcard,
)
from coconut.util import lazy_regex
from coconut.compiler.util import split_at_top_level, split_display

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# the largest number of branches we'll generate for a single exhaustiveness check
max_exhaustiveness_branches = 128

# the largest number of ways of calling a case def (see case_def_exhaustiveness_tree) that we'll check for a single type signature
max_case_def_call_shapes = 32

# full mode: anything left over is an error (for --pure and assert_never)
total_check_func = "_coconut.match_must_be_total"

# in full mode, what's left over of something whose length was checked if it's a tuple: type checkers narrow an Any to
#  a tuple to do that, which is then left over along with the Any, and so only counts if nothing but tuples is left over
tuple_leftover_template = "_coconut.tuple_leftover({expr}, {expr} if not _coconut.isinstance({expr}, _coconut.tuple) else _coconut.typing.cast(_coconut.typing.NoReturn, None))"

# gets a function that returns the instance of a class that it's given, for a data type (which type checkers see as the tuple
#  of its fields), or an Any, for anything else that a pattern can use as a class, since getting its fields could be an error
fields_func = "_coconut.fields_of"

# gives the tuple of the fields of a data type, for any data type that type checkers might not see as that itself, since it has
#  sequence methods of its own
fields_tuple_func = "_coconut.data_fields_tuple"

# whether the type checker is MyPy
is_mypy = "_coconut.MYPY"

# gives a tuple of the class, or None, unless the class is a data type that has more or fewer fields than the given number of
#  positional patterns, which a data pattern with only those doesn't match every instance of (since the fields that it leaves out
#  have to have their defaults), in which case what's in the tuple is what to use in place of the class that nothing is an instance of
unhandled_class_func = "_coconut.unhandled_data_type"
alias_check_func = "_coconut.match_must_be_class"

# gives 0, unless what it's given is an Any, in which case it gives an Any
known_index_func = "_coconut.index_if_known"

# union mode: only union variants left over are an error
union_check_func = "_coconut.match_must_handle_union"
union_leftover_func = "_coconut.union_leftover"

# never returns when given something with nothing left in it, telling type checkers that can't
#  otherwise tell (e.g. Pyright) that the code after it is unreachable
unhandled_func = "_coconut.match_unhandled"

# never returns, marking the branches for things that a case handles as unreachable when no case matched
handled_func = "_coconut.match_already_handled"

# -----------------------------------------------------------------------------------------------------------------------
# COVERAGE:
# -----------------------------------------------------------------------------------------------------------------------


class Unanalyzable(Exception):
    """Raised when a pattern can't be expressed to a type checker."""


ANY = ("any",)


def is_any(cov):
    """Whether the given coverage matches everything."""
    return cov == ANY


# what a pattern that never matches everything that passes some check covers
NOTHING = ("or", ())


def not_coverage(cov):
    """Coverage of everything that a pattern with the given coverage can't match."""
    if is_any(cov):
        return NOTHING
    covs = cov[1] if cov[0] == "or" else (cov,)
    if not covs or not all(map(is_upper_bound, covs)) or len(covs) > 1 and any(sub_cov[0] == "class" and (sub_cov[3] or sub_cov[4]) for sub_cov in covs):
        raise Unanalyzable()
    return ("not", tuple(covs))


def is_upper_bound(cov):
    """Whether a pattern with the given coverage can't match anything that it doesn't cover."""
    if cov[0] == "or":
        return bool(cov[1]) and all(map(is_upper_bound, cov[1]))
    if cov[0] == "class":
        # (what type checkers see a class with some number of fields as could be a class that nothing is an instance of)
        _, cls_name, num_pos, pos_covs, kwd_covs = cov
        return (num_pos is None or cls_name == "Expected") and all(is_upper_bound(sub_cov) for sub_cov in pos_covs + tuple(sub_cov for _, sub_cov in kwd_covs))
    return cov[0] in ("any", "literal")


def class_coverage(cls_name, num_pos=None, pos_covs=(), kwd_covs=()):
    """Coverage of instances of cls_name whose positional fields match pos_covs and named fields match kwd_covs, where num_pos
    is how many fields cls_name has to have if it's a data type, or None if any number will do (or if it's known not to be one)."""
    return ("class", cls_name, num_pos, tuple(pos_covs), tuple(sorted(kwd_covs)))


def expand_unions(cov, union_variants):
    """Get the given coverage with one of the variants, going by {name: [variant, ...]}, instead of each of those unions, which has
    to be checked for that way if it has type parameters, since type checkers don't accept those as classes."""
    if cov[0] in ("or", "tuple", "not"):
        return (cov[0], tuple(expand_unions(sub_cov, union_variants) for sub_cov in cov[1]))
    elif cov[0] == "class":
        _, cls_name, num_pos, pos_covs, kwd_covs = cov
        if cls_name in union_variants and not pos_covs and not kwd_covs:
            return ("or", tuple(class_coverage(variant) for variant in union_variants[cls_name]))
        return class_coverage(
            cls_name,
            num_pos,
            [expand_unions(sub_cov, union_variants) for sub_cov in pos_covs],
            [(name, expand_unions(sub_cov, union_variants)) for name, sub_cov in kwd_covs],
        )
    return cov


def handled_class(cls_name, num_pos):
    """The code for the class that a pattern with class_coverage(cls_name, num_pos) handles the instances of."""
    if num_pos is None:
        return cls_name
    return unhandled_class_func + "(" + cls_name + ", " + str(num_pos) + ")[0] or " + cls_name


def mypy_class(cls, pattern_data_types):
    """Get the code for what type checkers should see as checked for by an isinstance check for just the given code for a class
    (see handled_class) where only whether it's one of those matters: for MyPy, that's its pattern_class (see
    Matcher.add_data_isinstance_check), where pattern_data_types are the data types in this file that have one, or None if
    MyPy isn't the one that this is for. (Pyright, if it checks the same code, has to see the class itself.)"""
    if pattern_data_types is None:
        return cls
    if cls.startswith(unhandled_class_func) or cls in pattern_data_types:
        # (this isn't a conditional expression since MyPy's optional check for redundant ones would report it)
        return "(not _coconut.MYPY and (" + cls + ") or _coconut.mypy_isinstance_class(" + cls + "))"
    return cls


def split_class_args(matches):
    """Split data/class pattern arguments into (positional patterns, {name: pattern}), raising Unanalyzable for anything else."""
    pos_matches = []
    name_matches = {}
    for match_arg in matches:
        if len(match_arg) == 1:
            match, = match_arg
            if name_matches:
                raise Unanalyzable()
            pos_matches.append(match)
        elif len(match_arg) == 2 and match_arg[0] in ("*", "**"):
            # starred arguments only count if they match anything
            _, match = match_arg
            if not is_any(pattern_coverage(match, ())):
                raise Unanalyzable()
        elif len(match_arg) == 3 and match_arg[1] == "=":
            name_grp, _, match = match_arg
            if len(name_grp) != 1:
                raise Unanalyzable()
            name, = name_grp
            name_matches[name] = match
        else:
            raise Unanalyzable()
    return pos_matches, name_matches


def tuple_elem_patterns(tokens):
    """Get the patterns for each element of a sequence pattern that only matches sequences of one length, or None for any
    other pattern."""
    if "implicit_tuple" in tokens:
        return list(tokens)
    if "sequence" in tokens and all("literal" in group for group in tokens):
        return [match for group in tokens for _, matches in group for match in matches]
    return None


def is_literal(const):
    """Whether the given constant is a number or a string (which has already been replaced by a marker at this point)."""
    return const.startswith(strwrapper) or const.lstrip("-").replace(".", "", 1).isdigit()


def pattern_coverage(tokens, data_type_fields):
    """Get the coverage of the given pattern tokens: what values the pattern definitely matches."""
    if "var" in tokens:
        return ANY
    if "paren" in tokens:
        match, = tokens
        return pattern_coverage(match, data_type_fields)
    if "as" in tokens:
        return pattern_coverage(tokens[0], data_type_fields)
    if "not" in tokens:
        _, match, _ = tokens
        return not_coverage(pattern_coverage(match, data_type_fields))
    if "and" in tokens:
        covs = [pattern_coverage(match, data_type_fields) for match in tokens]
        non_any = [cov for cov in covs if not is_any(cov)]
        if len(non_any) > 1:
            raise Unanalyzable()
        return non_any[0] if non_any else ANY
    if "or" in tokens:
        covs = []
        for match in tokens:
            cov = pattern_coverage(match, data_type_fields)
            if is_any(cov):
                return ANY
            covs.extend(cov[1] if cov[0] == "or" else [cov])
        return ("or", tuple(covs))
    if "is" in tokens:
        atom, = tokens
        if atom not in ("None", "True", "False"):
            raise Unanalyzable()
        return ("literal", " is ", atom)
    if "const" in tokens:
        const, = tokens
        # (strings have already been replaced by markers at this point)
        if is_literal(const):
            return ("literal", " == ", const)
        if "." in const and all(part.replace("_", "a").isalnum() and not part[:1].isdigit() for part in const.split(".")):
            # dotted names (e.g. enum members) are compared by identity, which type checkers narrow on
            return ("literal", " is ", const)
        raise Unanalyzable()
    if "isinstance_is" in tokens:
        match, isinstance_checks = tokens[0], tokens[1:]
        if len(isinstance_checks) != 1 or not is_any(pattern_coverage(match, data_type_fields)):
            raise Unanalyzable()
        return class_coverage(isinstance_checks[0])
    if "data" in tokens or "class" in tokens or "data_or_class" in tokens:
        cls_name, matches = tokens
        pos_matches, name_matches = split_class_args(matches)
        pos_covs = [pattern_coverage(match, data_type_fields) for match in pos_matches]
        kwd_covs = [(name, pattern_coverage(match, data_type_fields)) for name, match in name_matches.items()]
        if any(not is_any(cov) for cov in pos_covs):
            # (the positional pattern of a built-in type matches the whole object instead of a field, and those of a class
            #  pattern match what its __match_args__ says)
            if "class" in tokens or cls_name in self_match_types and cls_name not in data_type_fields:
                raise Unanalyzable()
        num_pos = None
        # (a data pattern without a starred argument only matches if the fields that it leaves out have their defaults)
        if "class" not in tokens and not any(len(match_arg) == 2 for match_arg in matches):
            if cls_name in data_type_fields:
                fields = data_type_fields[cls_name]
                if fields is not None and (
                    len(pos_matches) > len(fields)
                    or any(field not in name_matches for field in fields[len(pos_matches):])
                    or any(field.startswith("*") for field in fields)
                ):
                    return NOTHING
            # (an Expected only has the fields result and error, so that Expected(res) handles all that Expected(error=err) doesn't,
            #  if it's the built-in; if it isn't, type checkers most likely see what's in its fields as an Any)
            elif cls_name == "Expected" and set(name_matches) <= set(("result", "error")) and len(pos_matches) + len(name_matches) in (1, 2):
                kwd_covs = dict(kwd_covs)
                no_cov = ("literal", " is ", "None")
                result_cov = pos_covs[0] if pos_covs else kwd_covs.get("result", no_cov)
                error_cov = pos_covs[1] if len(pos_covs) == 2 else kwd_covs.get("error", no_cov)
                if is_any(error_cov) and not is_any(result_cov):
                    # (rather than checking for an exception, which would leave over an error that type checkers see as an Any)
                    error_cov = ("or", (("not", (no_cov,)), no_cov))
                # (the result is always None if there's an error)
                accepts_no_result = is_any(result_cov) or no_cov in (result_cov[1] if result_cov[0] == "or" else (result_cov,))
                return ("or", tuple(
                    class_coverage(cls_name, 2, (result_cov, no_cov) if cov == no_cov else (ANY, cov))
                    for cov in (error_cov[1] if error_cov[0] == "or" else (error_cov,)) if cov == no_cov or accepts_no_result
                ))
            # (a keyword argument can also be for an attribute that isn't one of the fields)
            elif cls_name not in self_match_types and not name_matches:
                num_pos = len(pos_matches)
        return class_coverage(
            cls_name,
            num_pos,
            [] if all(is_any(cov) for cov in pos_covs) else pos_covs,
            [(name, cov) for name, cov in kwd_covs if not is_any(cov)],
        )
    elem_matches = tuple_elem_patterns(tokens)
    if elem_matches is not None:
        # (the pattern also matches other sequences, but tuples are the only ones that type checkers know the length of)
        return ("tuple", tuple(pattern_coverage(match, data_type_fields) for match in elem_matches))
    # other sequence patterns and mapping, string, view, search, etc. patterns can't be expressed to type checkers
    raise Unanalyzable()


def always_matches(tokens, data_type_fields):
    """Whether the given pattern is known to match everything (if none of the names in it are bound before it)."""
    try:
        return is_any(pattern_coverage(tokens, data_type_fields))
    except Unanalyzable:
        return False


def combine_names(name_lists):
    """Combine the lists of names bound by patterns that all match, or return None if one is None or they share a name."""
    names = []
    for name_list in name_lists:
        if name_list is None:
            return None
        for name in name_list:
            if name in names:
                return None
            names.append(name)
    return names


def pattern_names(tokens):
    """Get the names that the given pattern tokens bind, or None if they bind some name more than once, which makes the
    pattern check that the values it binds to that name are equal, as a guard would. Only looks inside the patterns that
    pattern_coverage understands (the names bound by any others don't matter, since their coverage can't be analyzed, nor do those
    in a not pattern, which binding twice only makes match more)."""
    if "var" in tokens:
        setvar, = tokens
        return [] if setvar == wildcard else [setvar]
    if "paren" in tokens or "isinstance_is" in tokens:
        return pattern_names(tokens[0])
    if "as" in tokens:
        return combine_names([pattern_names(tokens[0])] + [[] if name == wildcard else [name] for name in tokens[1:]])
    if "and" in tokens:
        return combine_names([pattern_names(match) for match in tokens])
    if "or" in tokens:
        # (each alternative binds its own names)
        names = []
        for match in tokens:
            alt_names = pattern_names(match)
            if alt_names is None:
                return None
            names += [name for name in alt_names if name not in names]
        return names
    if "data" in tokens or "class" in tokens or "data_or_class" in tokens:
        cls_name, matches = tokens
        # (the pattern is the last of the tokens of each argument that split_class_args accepts)
        return combine_names([pattern_names(match_arg[-1]) for match_arg in matches])
    elem_matches = tuple_elem_patterns(tokens)
    if elem_matches is not None:
        return combine_names([pattern_names(match) for match in elem_matches])
    return []


# -----------------------------------------------------------------------------------------------------------------------
# DECISION TREES:
# -----------------------------------------------------------------------------------------------------------------------


def constructor_key(cov):
    """The constructor that the given (non-ANY, non-or) coverage tests for."""
    if cov[0] == "class":
        return ("class", cov[1], cov[2])
    if cov[0] == "literal":
        return ("literal", cov[1], cov[2])
    if cov[0] == "tuple":
        return ("tuple", len(cov[1]))
    raise Unanalyzable()


def excluded_keys(cov):
    """The constructors that the given ("not", ...) coverage excludes some or all of what they match from."""
    return [constructor_key(alt) for sub_cov in cov[1] for alt in (sub_cov[1] if sub_cov[0] == "or" else (sub_cov,))]


def is_disjoint(key, other_key, data_type_fields):
    """Whether we know that nothing is matched by the constructors with both of the given keys (see may_overlap)."""
    if key[0] == other_key[0] == "literal":
        if key[1] == other_key[1] == " is ":
            return key != other_key and all(value in ("None", "True", "False") for _, _, value in (key, other_key))
        if "None" in (key[2], other_key[2]):
            return all(value == "None" or is_literal(value) for _, _, value in (key, other_key))
        if any(value.startswith(strwrapper) or not is_literal(value) for _, _, value in (key, other_key)):
            return False
        return float(key[2]) != float(other_key[2])
    return "tuple" not in (key[0], other_key[0]) and not may_overlap(key, other_key, data_type_fields)


def may_overlap(key, other_key, data_type_fields):
    """Whether, as far as we know, there could be something that the constructors with the given keys (from the same column, so
    not both a class and a tuple) both match."""
    if key[0] == "tuple" or other_key[0] == "tuple" or key[0] == other_key[0] == "literal":
        return False
    if key[0] == "literal":
        key, other_key = other_key, key
    cls_name = key[1]
    if other_key[0] == "literal":
        # (e.g. an int can be 0, and a class from another file can be an enum)
        return cls_name not in data_type_fields and other_key[2] != "None"
    # (a class from another file could be a base class of anything, a data type is a tuple, and a bool is an int)
    known_names = [name for name in (cls_name, other_key[1]) if name in data_type_fields or name in self_match_types and not name.startswith("py_")]
    return len(known_names) < 2 or "tuple" in known_names or set(known_names) == set(("bool", "int"))


def expand_ors(rows, col):
    """Split rows with or-patterns in the given column into one row per alternative."""
    out = []
    for row in rows:
        if row[col][0] == "or":
            for alt in row[col][1]:
                out.append(row[:col] + (alt,) + row[col + 1:])
        else:
            out.append(row)
    return out


class TreeBuilder(object):
    """Builds the decision tree for an exhaustiveness check."""

    def __init__(self, check_func, data_type_fields, is_field_tuple, get_temp_var, ln_marker="", unmatched=False, pattern_data_types=None):
        self.check_func = check_func
        self.data_type_fields = data_type_fields
        self.is_field_tuple = is_field_tuple
        self.get_temp_var = get_temp_var
        self.ln_marker = ln_marker
        # what mypy_class takes
        self.pattern_data_types = pattern_data_types
        # the classes that could be type aliases, which type checkers don't know the instances of
        self.maybe_aliases = []
        # whether the tree goes where no case matched, so that the branches for anything a case
        #  handles are unreachable (which lets type checkers see when the code after a match is)
        self.unmatched = unmatched
        self.num_branches = 0
        # the names of what might be the results of Expecteds
        self.expected_results = set()

    def line(self, code):
        """A single line of code."""
        return code + self.ln_marker + "\n"

    def block(self, header, body):
        """An indented block of code."""
        self.num_branches += 1
        if self.num_branches > max_exhaustiveness_branches:
            raise Unanalyzable()
        return self.line(header) + openindent + body + closeindent

    def check(self, expr, checked_len=False):
        """Check that nothing is left over in expr (whose length, if checked_len, was checked if it's a tuple)."""
        if self.check_func == union_check_func:
            out = self.line(self.check_func + "(" + union_leftover_func + "(" + expr + "))")
        elif checked_len:
            out = self.line(self.check_func + "(" + tuple_leftover_template.format(expr=expr) + ")")
        else:
            out = self.line(self.check_func + "(" + expr + ")")
        if self.unmatched:
            out += self.line(unhandled_func + "(" + expr + ")")
        return out

    def handled(self):
        """A branch for things that some case handles."""
        if self.unmatched:
            return self.line(handled_func + "()")
        return self.line("pass")

    def is_unknown_class(self, key):
        """Whether the given key is for a class that we don't know to be a data type or a built-in type."""
        return key[0] == "class" and key[1] not in self.data_type_fields and key[1] not in self_match_types

    def note_class(self, key):
        """Keep track of the class with the given key, which is being checked for, if it could be a type alias. (For Pyright,
        unhandled_class_func is enough, other than for where that isn't used.)"""
        if self.is_unknown_class(key) and key[1] not in self.maybe_aliases and (self.pattern_data_types is not None or key[2] is None):
            self.maybe_aliases.append(key[1])

    def build_check(self, exprs, rows):
        """Get the code for all of the decision tree, which type checkers see as unreachable if any of the classes in it is a type
        alias from another file, since they can't tell what that handles."""
        tree = self.build(exprs, rows)
        return "".join(self.line(alias_check_func + "(" + cls + ")") for cls in self.maybe_aliases) + tree

    def class_conds(self, expr, key):
        """The conditions that cond puts together for a class."""
        self.note_class(key)
        cls = handled_class(key[1], key[2])
        conds = ["_coconut.isinstance(" + expr + ", " + cls + ")"]
        if self.pattern_data_types is not None and key[1] in self.pattern_data_types:
            # (this leaves only the variants that the second check is quick for, which gives its fields the right types)
            conds.insert(0, "_coconut.isinstance(" + expr + ", " + mypy_class(cls, self.pattern_data_types) + ")")
        return conds

    def cond(self, expr, key):
        """The condition for whether expr is something that the constructor with the given key matches."""
        if key[0] == "class":
            return " and ".join(self.class_conds(expr, key))
        if key[0] == "tuple":
            return "_coconut.isinstance(" + expr + ", _coconut.tuple) and _coconut.len(" + expr + ") == " + str(key[1])
        _, op, value = key
        return expr + op + value

    def handled_conds(self, expr, keys):
        """The conditions for whether expr is something that any of the constructors with the given keys, which are handled,
        matches. (Every check of a union takes MyPy a while if it has a lot of variants, so it gets one for all the classes that
        are certain to be classes, which is what Pyright needs all of the ones in a tuple to be.)"""
        if self.pattern_data_types is None:
            return [self.cond(expr, key) for key in keys]
        classes = [mypy_class(key[1], self.pattern_data_types) for key in keys if key[0] == "class" and key[1] in self.pattern_data_types]
        conds = ["_coconut.isinstance(" + expr + ", (" + ", ".join(classes) + ("," if len(classes) == 1 else "") + "))"] if classes else []
        for key in keys:
            if key[0] != "class":
                conds.append(self.cond(expr, key))
            elif key[1] not in self.pattern_data_types:
                self.note_class(key)
                conds.append("_coconut.isinstance(" + expr + ", " + mypy_class(handled_class(key[1], key[2]), self.pattern_data_types) + ")")
        return conds

    def specialize(self, exprs, rows, col, key):
        """Get (subject expressions, rows of coverages, code to go before anything that uses them) for when the constructor with
        the given key matches the subject in the given column, with that subject replaced by any of its fields that some row
        looks at (each with a name of its own, since not all type checkers can narrow e.g. x[0] directly)."""
        expr = exprs[col]
        num_pos_and_fields = []
        new_rows = []
        for row in rows:
            fields = {}
            if row[col][0] == "not":
                keys = excluded_keys(row[col])
                if key in keys:
                    # (what's left is whatever has any field that doesn't match, which there can only be if there's just one key)
                    sub_cov = row[col][1][0]
                    if key[0] == "class" and sub_cov[0] == "class":
                        pos_covs, kwd_covs = sub_cov[3:]
                        fields = dict(((0, i), cov) for i, cov in enumerate(pos_covs) if not is_any(cov))
                        fields.update(((1, name), cov) for name, cov in kwd_covs)
                        num_pos_and_fields.append((len(pos_covs), fields))
                        new_rows += [({field: not_coverage(cov)}, row) for field, cov in sorted(fields.items())]
                    continue
                if not all(is_disjoint(key, other_key, self.data_type_fields) for other_key in keys):
                    raise Unanalyzable()
            elif not is_any(row[col]):
                if constructor_key(row[col]) != key:
                    continue
                if key[0] != "literal":
                    pos_covs, kwd_covs = row[col][3:] if key[0] == "class" else (row[col][1], ())
                    # (all of the positional fields, by index, sort before all of the named ones)
                    fields = dict(((0, i), cov) for i, cov in enumerate(pos_covs) if not is_any(cov))
                    fields.update(((1, name), cov) for name, cov in kwd_covs)
                    num_pos_and_fields.append((len(pos_covs), fields))
            new_rows.append((fields, row))
        all_fields = sorted(set(field for _, fields in num_pos_and_fields for field in fields))
        is_expected = key[:2] == ("class", "Expected") and "Expected" not in self.data_type_fields
        if is_expected:
            # (the result can only be an Any if there's no error, so whether there is one is what has to be checked first)
            all_fields.reverse()
        # (a named field could be the same one as a positional field, unless some pattern has both)
        for by_name, i in all_fields:
            for other_by_name, name in all_fields:
                if other_by_name and not by_name and not any(num_pos > i and (1, name) in fields for num_pos, fields in num_pos_and_fields):
                    raise Unanalyzable()

        field_exprs = tuple(self.get_temp_var("exhaustiveness_field") for _ in all_fields)
        if is_expected:
            self.expected_results.update(field_expr for field_expr, field in zip(field_exprs, all_fields) if field == (0, 0))
        if self.is_unknown_class(key):
            expr = fields_func + "(" + key[1] + ")(" + expr + ")"
        fields_expr = expr
        if key[0] == "class" and not self.is_field_tuple.get(key[1]):
            fields_expr = fields_tuple_func + "(" + expr + ")"
        return (
            exprs[:col] + field_exprs + exprs[col + 1:],
            [row[:col] + tuple(fields.get(field, ANY) for field in all_fields) + row[col + 1:] for fields, row in new_rows],
            "".join(
                self.line(field_expr + " = " + (expr + "." + ref if by_name else fields_expr + "[" + str(ref) + "]"))
                for field_expr, (by_name, ref) in zip(field_exprs, all_fields)
            ),
        )

    def build(self, exprs, rows):
        """Build the decision tree for the given subject expressions and rows of coverages."""
        if not rows:
            return self.check(exprs[0])
        if all(is_any(cov) for cov in rows[0]):
            return self.handled()

        # split on the first column that the first row cares about
        col = next(i for i, cov in enumerate(rows[0]) if not is_any(cov))
        rows = expand_ors(rows, col)
        expr = exprs[col]

        # the constructors used in that column, in order, with the indices of the rows for each of them and of those that could be
        #  for any of them (so that not every row has to be gone through for every constructor)
        keys = OrderedDict()
        other_row_inds = []
        for i, row in enumerate(rows):
            if is_any(row[col]):
                other_row_inds.append(i)
            elif row[col][0] == "not":
                other_row_inds.append(i)
                for key in excluded_keys(row[col]):
                    keys.setdefault(key, [])
            else:
                keys.setdefault(constructor_key(row[col]), []).append(i)

        # a tuple can be an instance of a class (data types are tuples), which each branch would then have to consider
        if len(set(key[0] for key in keys if key[0] != "literal")) > 1:
            raise Unanalyzable()

        # the constructors whose rows handle everything they match, and the others, with the code that checks what they don't
        handled_keys = []
        partial_keys = []
        partial_bodies = []
        excluded_only_keys = []
        for key, row_inds in keys.items():
            new_exprs, new_rows, field_defs = self.specialize(exprs, [rows[i] for i in sorted(row_inds + other_row_inds)], col, key)
            if any(all(is_any(cov) for cov in row) for row in new_rows):
                handled_keys.append(key)
            elif not new_rows:
                # (no row but a not pattern looks at what it matches)
                excluded_only_keys.append(key)
                partial_keys.append(key)
                partial_bodies.append(self.check(expr))
            else:
                partial_keys.append(key)
                partial_bodies.append(field_defs + self.build(new_exprs, new_rows))

        # what's handled goes first, so that no other branch gets it, even if it's also what another constructor matches (e.g. an
        #  instance of a subclass); something that several of the others match, however, could be handled by any of their
        #  rows, but we don't check whether it is, since type checkers think that there could be something like that for
        #  most pairs of classes (namely an instance of a subclass of both), and wouldn't know the types of its fields
        handled_conds = self.handled_conds(expr, handled_keys)
        for i, key in enumerate(partial_keys):
            overlapping_conds = [self.cond(expr, other_key) for other_key in partial_keys[i + 1:] if (
                may_overlap(key, other_key, self.data_type_fields)
                and not (key in excluded_only_keys and other_key in excluded_only_keys)
            )]
            if overlapping_conds:
                handled_conds.append(self.cond(expr, key) + " and " + (
                    "(" + " or ".join(overlapping_conds) + ")" if len(overlapping_conds) > 1 else overlapping_conds[0]
                ))

        # everything else in this column
        default_rows = [row[:col] + row[col + 1:] for row in rows if is_any(row[col]) or row[col][0] == "not"]
        default_exprs = exprs[:col] + exprs[col + 1:]
        if default_rows:
            if default_exprs:
                # if nothing can get here, then the other columns don't need checking here
                default_body = self.line(unhandled_func + "(" + expr + ")") + self.build(default_exprs, default_rows)
            else:
                default_body = self.handled()
        else:
            default_body = self.check(expr, checked_len=any(key[0] == "tuple" for key in keys))
        if expr in self.expected_results:
            # (MyPy sees the result of any Expected without an error as something that can be None, even if its type doesn't allow
            #  that, so a result of None never counts as left over for MyPy, even if its type does allow that)
            default_body = self.block("if " + is_mypy + ":", self.line("assert " + expr + " is not None")) + default_body

        out = []
        if handled_conds:
            out.append(self.block("if " + " or ".join(handled_conds) + ":", self.handled()))
        for key, body in zip(partial_keys, partial_bodies):
            if out and (len(exprs) > 1 or self.is_unknown_class(key)):
                # (if the earlier branches got everything, then nothing that isn't known to come from expr needs checking here)
                body = self.line(unhandled_func + "(" + expr + ")") + body
            cond = self.cond(expr, key)
            if key == partial_keys[-1] and key[0] == "class" and not (default_rows and default_exprs):
                # (nothing but this might be left, which MyPy's optional check for redundant expressions would report for an `and`)
                conds = self.class_conds(expr, key)
                if len(conds) > 1:
                    cond, inner_cond = conds
                    body = self.block("if " + inner_cond + ":", body) + self.block("else:", default_body)
            out.append(self.block(("elif " if out else "if ") + cond + ":", body))
        out.append(self.block("else:", default_body) if keys else default_body)
        return "".join(out)


def exhaustiveness_tree(subject_exprs, case_patterns, total, data_type_fields, is_field_tuple, get_temp_var, ln_marker="", unmatched=False, pattern_data_types=None):
    """Get the decision tree code checking that the given cases handle everything they should.

    case_patterns is a list of lists of pattern tokens (one per subject expression), or None for
    a case that handles nothing (e.g. one with a guard). If total, anything left over is an error;
    otherwise, only union variants left over are an error. Returns None if no check is needed
    (the cases are trivially exhaustive) or the check can't be done. If unmatched, the tree is for
    where no case matched, so the branches for what the cases handle never return."""
    try:
        rows = []
        for patterns in case_patterns:
            if patterns is None:
                continue
            row = tuple(pattern_coverage(pattern, data_type_fields) for pattern in patterns)
            # (a case that binds the same name twice only matches when the values it binds are equal, like one with a guard)
            if combine_names([pattern_names(pattern) for pattern in patterns]) is not None:
                rows.append(row)
        builder = TreeBuilder(total_check_func if total else union_check_func, data_type_fields, is_field_tuple, get_temp_var, ln_marker, unmatched, pattern_data_types)
        # trivially exhaustive matches don't need checking (though where no case
        #  matched, type checkers still need to be told that that can't happen)
        if any(all(is_any(cov) for cov in row) for row in rows):
            return builder.handled() if unmatched else None
        return builder.build_check(tuple(subject_exprs), rows)
    except Unanalyzable:
        return None


# -----------------------------------------------------------------------------------------------------------------------
# NARROWING:
# -----------------------------------------------------------------------------------------------------------------------

# what type checkers can narrow: names, attributes, and constant indexes (where strings have been replaced by markers)
narrowable_regex = lazy_regex(r"[^\W\d]\w*(?:\.[^\W\d]\w*|\[(?:-?\d+|" + strwrapper + r"\d+" + unwrapper + r")\])*\Z", re.U)
walrus_regex = lazy_regex(r"\(*([^\W\d]\w*)[ \t]*:=", re.U)
dotted_name_regex = lazy_regex(r"[^\W\d]\w*(?:\.[^\W\d]\w*)*\Z", re.U)
used_name_regex = lazy_regex(r"(?<![\w.])[^\W\d]\w*", re.U)

# the kinds of patterns that never match None, in addition to those that python literals and classes make
not_none_pattern_kinds = (
    "sequence",
    "implicit_tuple",
    "star",
    "lazy",
    "lazy_star",
    "iter",
    "string_sequence",
    "dict",
    "set",
    "anon_named_tuple",
)

# (what a pattern can check about what it matches, as far as narrowing goes, is a (kind, value) pair: ("class", <class>) for
#  being an instance of a class, ("not class", "<class>, ...") for not being one of any (or None, if that's one of them), ("is", <value>) and ("==", <value>) for being a value,
#  and ("not None", None))


class MatchNarrowing(object):
    """What to tell type checkers about what a match with the given number of cases matches (see Compiler.get_match_narrowing):
    the conditions for it to be something that each case might match (matched), something that the cases before each case don't
    all handle (before), and something that none of the cases handle (unmatched), each None if there's nothing to say; the lines
    that show type checkers what each case could bind names in it to, if it's a tuple display (bound); whether each case's guard
    should only be shown to type checkers in its body, where they know what it matched (hides_guards); and whether what comes
    after each case has to be in an else of the case's body rather than after it (exclusive)."""
    __slots__ = ("matched", "before", "unmatched", "bound", "hides_guards", "exclusive")

    def __init__(self, num_cases):
        self.matched = [None] * num_cases
        self.before = [None] * num_cases
        self.unmatched = None
        self.bound = [[] for _ in range(num_cases)]
        self.hides_guards = [False] * num_cases
        self.exclusive = [False] * num_cases


def narrowable_subject(item):
    """Get what type checkers can narrow when the given compiled expression is matched, or None if there's nothing they can."""
    walrus_match = walrus_regex.match(item)
    if walrus_match is not None:
        return walrus_match.group(1)
    if narrowable_regex.match(item) is None or item in ("None", "True", "False"):
        return None
    return item


def tuple_display_items(item):
    """Get the compiled expressions of the items of the given compiled expression if it's a tuple display without any starred
    items, as in (x, y), and otherwise None."""
    item = item.strip()
    if item.startswith("(") and item.endswith(")"):
        inner, end = split_at_top_level(item, "", start=1, stop_at=")")
        if end == len(item) - 1:
            item, = inner
    items = [part.strip() for part in split_display(item)]
    if len(items) > 1 and not items[-1]:
        items.pop()
    elif len(items) == 1:
        return None
    # (a yield takes the whole tuple)
    return None if any(not part or part.startswith(("*", "yield ", ":", "=")) for part in items) else items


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


def tuple_item_patterns(tokens, num_items):
    """Get, for each of the alternatives of a pattern, what each of the items of a tuple with num_items items has to match for
    the tuple to match the alternative: a pattern, or True for anything, or None if we can't tell."""
    if "paren" in tokens or "as" in tokens:
        return tuple_item_patterns(tokens[0], num_items)
    if "or" in tokens:
        return [patterns for match in tokens for patterns in tuple_item_patterns(match, num_items)]
    if "var" in tokens:
        return [[True] * num_items]
    parts = sequence_parts(tokens) if "sequence" in tokens or "implicit_tuple" in tokens or "star" in tokens else None
    if parts is not None:
        before, capture, after, _ = parts
        num_captured = num_items - len(before) - len(after)
        if num_captured == 0 and capture is None or num_captured >= 0 and capture is not None and "var" in capture:
            return [before + [True] * num_captured + after]
    return [[None] * num_items]


class SubjectPart(object):
    """What to know about an expression that a match statement matches, or that's an item of the tuple display that it matches,
    to tell type checkers about it (see Compiler.get_match_narrowing): its compiled code (or None if type checkers can't narrow
    it) and its index in the tuple (or None); and, for each case, the implied_checks, excluded_checks, and handled_checks of
    what the case's pattern needs that expression to match, and, for an item, what the case binds a name in it to can't be,
    given what the earlier cases handle (not_bound)."""

    def __init__(self, expr, index=None):
        self.expr = expr
        self.index = index
        self.implied = []
        self.excluded = []
        self.handled = []
        self.not_bound = []


def common_checks(all_checks):
    """Get the checks that are in every one of the given lists of checks."""
    return [check for check in all_checks[0] if all(check in checks for checks in all_checks[1:])]


def subject_parts(item, cases, data_type_fields):
    """Get (a SubjectPart for each of the expressions that type checkers can narrow when the given compiled expression is matched
    against the (pattern, whether it has a guard) of each of the given cases, whether it's a tuple display that one of the cases
    always matches, as in case (x, y))."""
    expr = narrowable_subject(item)
    items = None if expr is not None else tuple_display_items(item)
    if items is None:
        if expr is None:
            return [], False
        part = SubjectPart(expr)
        for matches, has_guard in cases:
            part.implied.append(implied_checks(matches))
            part.excluded.append(excluded_checks(matches, data_type_fields))
            part.handled.append([] if has_guard else handled_checks(matches, data_type_fields))
            part.not_bound.append([])
        return [part], False

    def matches_all_of(match, other_match=None):
        """Whether we know that match matches everything, or, if given, everything that other_match does."""
        if match is None or match is True:
            return bool(match)
        try:
            if is_any(pattern_coverage(match, data_type_fields)):
                return True
        except Unanalyzable:
            return False
        implied = None if other_match is None or other_match is True else implied_checks(other_match)
        # (each case has its own names)
        return bool(implied) and usable_checks(implied, all_names) == implied and all(check in handled_checks(match, data_type_fields) for check in implied)
    all_names = set(name for matches, _ in cases for name in bound_names(matches))
    parts = [SubjectPart(narrowable_subject(item_code), i) for i, item_code in enumerate(items)]
    # (each of the alternatives of the earlier cases without guards)
    earlier = []
    always_matched = False
    for matches, has_guard in cases:
        alternatives = tuple_item_patterns(matches, len(items))
        names = bound_names(matches)
        for i, part in enumerate(parts):
            item_patterns = [patterns[i] for patterns in alternatives]
            all_implied = [None if match is None or match is True else implied_checks(match) for match in item_patterns]
            part.implied.append(None if None in all_implied else list(OrderedDict.fromkeys(check for checks in all_implied for check in checks)))

            # what the case's own not patterns exclude, and then what the earlier cases would have matched given what this case
            #  needs the other items to match (e.g. that y isn't None in case (None, y) after case (None, None))
            part.excluded.append(common_checks([
                [] if match is None or match is True else excluded_checks(match, data_type_fields, names) for match in item_patterns
            ]))
            not_bound = common_checks([
                [
                    check for earlier_patterns in earlier
                    if earlier_patterns[i] is not None and earlier_patterns[i] is not True and all(
                        matches_all_of(earlier_patterns[k], patterns[k]) for k in range(len(items)) if k != i
                    )
                    for check in handled_checks(earlier_patterns[i], data_type_fields)
                ]
                for patterns in alternatives
            ])
            not_bound = [check for check in not_bound if part.implied[-1] is None or check not in part.implied[-1]]
            part.excluded[-1] += [check for check in not_bound if check not in part.excluded[-1]]
            binds = any(match is None or match is not True and bound_names(match) for match in item_patterns)
            part.not_bound.append(not_bound if binds else [])

        # (a pattern that binds the same name twice only matches when the values it binds are equal, like one with a guard)
        if has_guard or pattern_names(matches) is None:
            alternatives = []
        for i, part in enumerate(parts):
            part.handled.append(list(OrderedDict.fromkeys(
                check for patterns in alternatives
                if patterns[i] is not None and patterns[i] is not True and all(
                    matches_all_of(match) for k, match in enumerate(patterns) if k != i
                )
                for check in handled_checks(patterns[i], data_type_fields)
            )))
        earlier += alternatives
        always_matched = always_matched or any(all(map(matches_all_of, patterns)) for patterns in alternatives)
    return parts, always_matched


def has_alternatives(tokens):
    """Whether anything that the given pattern matches as a whole is matched against an or pattern."""
    if "paren" in tokens or "as" in tokens:
        return has_alternatives(tokens[0])
    return "or" in tokens or "and" in tokens and any(map(has_alternatives, tokens))


def implied_checks(tokens):
    """Get the checks such that everything that the given pattern matches passes at least one of them, or None if there
    aren't any that we know of."""
    if "paren" in tokens or "as" in tokens:
        return implied_checks(tokens[0])
    if "or" in tokens:
        checks = []
        for match in tokens:
            alt_checks = implied_checks(match)
            if alt_checks is None:
                return None
            checks += [check for check in alt_checks if check not in checks]
        return checks
    if "and" in tokens:
        # (just what one of the patterns implies, preferably something more than that it's not None)
        best = None
        for match in tokens:
            checks = implied_checks(match)
            if checks is not None and (best is None or any(kind in ("not None", "==") for kind, _ in best)):
                best = checks
        return best
    if "not" in tokens:
        _, match, _ = tokens
        # (a name in it could be bound by what comes before the not pattern, in which case it doesn't match every None)
        return [("not None", None)] if pattern_names(match) == [] and ("is", "None") in handled_checks(match, ()) else None
    if "isinstance_is" in tokens or "infix" in tokens:
        if "infix" in tokens:
            cls_names = [infix_tok[1] for infix_tok in tokens[1:] if len(infix_tok) == 2 and infix_tok[0] in ("isinstance", "_coconut.isinstance")]
        else:
            cls_names = tokens[1:]
        for cls_name in cls_names:
            if dotted_name_regex.match(cls_name):
                return [("class", cls_name)]
        return implied_checks(tokens[0])
    if "data" in tokens or "class" in tokens or "data_or_class" in tokens:
        return [("class", tokens[0])]
    if "is" in tokens:
        value, = tokens
        return [("is", value)] if dotted_name_regex.match(value) else None
    if "const" in tokens:
        const, = tokens
        if is_literal(const) or "." in const and dotted_name_regex.match(const):
            return [("==", const)]
        return None
    if any(kind in tokens for kind in not_none_pattern_kinds):
        return [("not None", None)]
    return None


def handled_checks(tokens, data_type_fields):
    """Get the checks such that the given pattern matches everything that passes any of them."""
    # (a pattern that binds the same name twice only matches when the values it binds are equal, like one with a guard)
    if pattern_names(tokens) is None:
        return []
    if "paren" in tokens or "as" in tokens:
        return handled_checks(tokens[0], data_type_fields)
    if "or" in tokens:
        checks = []
        for match in tokens:
            checks += [check for check in handled_checks(match, data_type_fields) if check not in checks]
        return checks
    if "is" in tokens:
        return implied_checks(tokens) or []
    if "not" in tokens:
        _, match, _ = tokens
        implied = implied_checks(match) or []
        if implied == [("is", "None")]:
            return [("not None", None)]
        is_known = implied and all(value == "None" if kind == "is" else kind == "class" and dotted_name_regex.match(value) for kind, value in implied)
        return [("not class", ", ".join(value for _, value in implied))] if is_known else []
    try:
        cov = pattern_coverage(tokens, data_type_fields)
        if "and" in tokens:
            matches = [match for match in tokens if not is_any(pattern_coverage(match, data_type_fields))]
            return handled_checks(matches[0], data_type_fields) if matches else []
    except Unanalyzable:
        return []
    if cov[0] == "literal":
        return [("==", cov[2])]
    if cov[0] != "class" or cov[3] or cov[4]:
        return []
    return [("class", handled_class(cov[1], cov[2]))]


def excluded_checks(tokens, data_type_fields, outer_names=None):
    """Get the checks such that nothing that the given pattern matches passes any of them, which is only known if it has any not
    patterns in it, where outer_names are the names that anything else in the pattern that that's in binds."""
    if outer_names is None:
        outer_names = bound_names(tokens)
    if "not" in tokens:
        _, match, _ = tokens
        # (what's inside only matches what's equal to a name that's bound before it, or doesn't match more than its checks say)
        return handled_checks(match, data_type_fields) if outer_names.isdisjoint(pattern_names(match) or ()) else []
    if "paren" in tokens or "as" in tokens or "isinstance_is" in tokens or "infix" in tokens:
        return excluded_checks(tokens[0], data_type_fields, outer_names)
    if "or" in tokens or "and" in tokens:
        all_checks = [excluded_checks(match, data_type_fields, outer_names) for match in tokens]
        checks = []
        for other_checks in all_checks:
            checks += [
                check for check in other_checks
                if check not in checks and ("and" in tokens or all(check in alt_checks for alt_checks in all_checks))
            ]
        return checks
    return []


def bound_names(tokens):
    """Get the set of all the names that the given pattern binds outside of any not patterns in it."""
    names = set()
    if "not" in tokens:
        return names
    if "var" in tokens:
        names.add(tokens[0])
    elif "as" in tokens or "dict" in tokens:
        names.update(tokens[1:])
    for toks in tokens:
        if not isinstance(toks, str):
            names |= bound_names(toks)
    return names


def bound_name_conds(tokens, data_type_fields, all_names=None, is_root=True):
    """Get {name: a condition that it passes whenever the given pattern matches} for the names that the pattern binds to what another
    pattern matches (as in the 'Circle() as c' in 'Pair(_, Circle() as c)'), if there's anything to say, other than what type checkers
    know from the checks of what the whole pattern matches (for which is_root). all_names are the names that the whole pattern binds."""
    if all_names is None:
        all_names = bound_names(tokens)
    conds = OrderedDict()
    if "not" in tokens:
        return conds
    if "or" in tokens:
        # (just what's true whichever one of them matched)
        all_conds = [bound_name_conds(match, data_type_fields, all_names, is_root) for match in tokens]
        conds.update((name, cond) for name, cond in all_conds[0].items() if all(other.get(name) == cond for other in all_conds[1:]))
        return conds
    names = tokens[1:] if "as" in tokens else [match[0] for match in tokens if "var" in match] if "and" in tokens else ()
    if names:
        # (type checkers don't know which alternatives of an or pattern could have matched, even if it's the whole pattern)
        implied = None if is_root and not has_alternatives(tokens) else implied_checks(tokens)
        excluded = usable_checks(excluded_checks(tokens, data_type_fields, all_names), all_names)
        for name in names:
            name_conds = [
                None if implied is None or usable_checks(implied, all_names) != implied else implied_cond(name, implied, data_type_fields),
                excluded_cond(name, excluded) if excluded else None,
            ]
            if name != wildcard and any(name_conds):
                conds[name] = " and ".join(cond if "or" not in cond else "(" + cond + ")" for cond in name_conds if cond)
    is_root = is_root and ("paren" in tokens or "as" in tokens or "and" in tokens)
    for toks in tokens:
        if not isinstance(toks, str) and toks is not None:
            for name, cond in bound_name_conds(toks, data_type_fields, all_names, is_root).items():
                conds.setdefault(name, cond)
    return conds


def adds_to_checks(tokens, excluded):
    """Whether knowing that something can't pass any of the excluded checks says anything about it that type checkers don't
    already know once the given pattern has checked it, which there's no need to say if it checks what class it is."""
    implied = implied_checks(tokens)
    return bool(excluded) and (implied is None or ("not None", None) in implied and any(kind in ("class", "not class") for kind, _ in excluded))


def usable_checks(checks, bound_names):
    """Get the given checks without those that use any of bound_names, which the patterns of the match bind."""
    return [(kind, value) for kind, value in checks if value is None or bound_names.isdisjoint(used_name_regex.findall(value))]


def class_cond(expr, checks, pattern_data_types=None):
    """The condition for expr to be an instance of any of the classes in the given checks, or None if there aren't any.
    (pattern_data_types is what mypy_class takes.)"""
    cls_names = [mypy_class(value, pattern_data_types) for kind, value in checks if kind == "class"]
    if not cls_names:
        return None
    return "_coconut.isinstance(" + expr + ", " + (cls_names[0] if len(cls_names) == 1 else "(" + ", ".join(cls_names) + ")") + ")"


def not_class_cond(expr, cls_names, pattern_data_types=None):
    """The condition for expr to not pass a "not class" check for the given classes (or None): that it's an instance of one of them."""
    cond = class_cond(expr, [("class", name) for name in cls_names if name != "None"], pattern_data_types)
    return "(" + cond + " or " + expr + " is None)" if "None" in cls_names else cond


def implied_cond(expr, checks, data_type_fields):
    """Get the condition for expr to pass any of the given checks, or, if some of them are for literals (or are for something
    that type checkers can't see), just the condition for it to not be None, if passing them implies that. Type checkers think
    that an Any that's equal to a literal or an enum member can't be anything else (unlike one that a value pattern matched),
    so if expr is an Any, what it's compared to is also an Any. Returns None if there's nothing to say."""
    if any(kind == "not None" or kind == "==" and is_literal(value) for kind, value in checks):
        for kind, value in checks:
            # (what isn't a literal could be None, and some classes, such as object, have None as an instance)
            if value is not None and not (
                value in ("True", "False") or is_literal(value)
                or kind == "class" and (value in self_match_types or value in data_type_fields)
            ):
                return None
        return expr + " is not None"
    cls_cond = class_cond(expr, checks)
    return " or ".join(([] if cls_cond is None else [cls_cond]) + [
        expr + " == (" + value + ",)[" + known_index_func + "(" + expr + ")]" if kind == "==" else expr + " " + kind + " " + value
        for kind, value in checks if kind != "class"
    ])


def excluded_cond(expr, checks, pattern_data_types=None):
    """Get the condition for expr to not pass any of the given checks. (pattern_data_types is what mypy_class takes.)"""
    cls_cond = class_cond(expr, checks, pattern_data_types)
    values = [value for kind, value in checks if kind == "=="]
    return " and ".join(
        ([] if cls_cond is None else ["not " + cls_cond])
        + [not_class_cond(expr, value.split(", "), pattern_data_types) for kind, value in checks if kind == "not class"]
        + [expr + " is None" for kind, _ in checks if kind == "not None"]
        + [expr + " is not " + value for kind, value in checks if kind == "is"]
        # (rather than comparing it to each one, which some type checkers don't allow for one that it's known not to be)
        + ([expr + " not in (" + ", ".join(values) + ("," if len(values) == 1 else "") + ")"] if values else [])
    )


# -----------------------------------------------------------------------------------------------------------------------
# CASE DEFS:
# -----------------------------------------------------------------------------------------------------------------------


def bind_case_def_case(case, num_args, kwd_args, extras, num_pos_subjects, sig_kwd_names, data_type_fields):
    """Get what the patterns of the given case of a case def look at in a call that passes num_args positional arguments,
    the keyword arguments named in kwd_args, and, if extras, other keyword arguments that only a **kwargs parameter takes
    (see case_def_exhaustiveness_tree): a dict from the index of each argument that a pattern looks at (the first
    num_pos_subjects positional arguments, then those in kwd_args) to that pattern, or None if the case never matches such
    a call. Raises Unanalyzable if that can't be expressed to a type checker.

    This binds the arguments the same way that Matcher.match_function does at runtime."""
    pos_params, star_match, kwd_params, dubstar_match = case
    all_matches = [match for match, _, _ in pos_params + kwd_params] + [match for match in (star_match, dubstar_match) if match is not None]
    # (a case that binds the same name twice only matches when the values it binds are equal, like one with a guard)
    if combine_names([pattern_names(match) for match in all_matches]) is None:
        return None
    # (a positional pattern without a default that can't be passed by keyword, and every one before it, is required)
    req_len = max([i + 1 for i, (_, has_default, names) in enumerate(pos_params) if not has_default and not names] or [0])
    if num_args < req_len or (star_match is None and num_args > len(pos_params)) or (extras and dubstar_match is None):
        return None

    def kwd_index(name):
        """The index of the argument passed as the keyword argument name."""
        return num_pos_subjects + kwd_args.index(name)

    def check_default(match):
        """Check a pattern that gets its default, which we can only analyze if it matches anything."""
        if not is_any(pattern_coverage(match, data_type_fields)):
            raise Unanalyzable()

    arg_patterns = {}
    used_kwds = []
    for i, (match, has_default, names) in enumerate(pos_params):
        passed = [name for name in names if name in kwd_args]
        if i < req_len:
            # (which has to be passed positionally)
            if passed:
                return None
            arg_patterns[i] = match
        else:
            # (which has to be passed exactly once, or at most once if it has a default)
            num_given = (1 if num_args > i else 0) + len(passed)
            if num_given > 1 or num_given == 0 and not has_default:
                return None
            if num_args > i:
                arg_patterns[i] = match
            elif passed:
                arg_patterns[kwd_index(passed[0])] = match
                used_kwds.append(passed[0])
            else:
                check_default(match)
    # (which matches the positional arguments after those of the positional patterns, if any)
    if star_match is not None:
        check_default(star_match)
    for match, has_default, names in kwd_params:
        # (which takes the first of its names that's passed)
        passed = [name for name in names if name in kwd_args]
        if passed:
            arg_patterns[kwd_index(passed[0])] = match
            used_kwds.append(passed[0])
        elif not has_default:
            return None
        else:
            check_default(match)
    # (which matches the keyword arguments that no other pattern took, if any)
    if dubstar_match is None:
        if any(name not in used_kwds for name in kwd_args):
            return None
    else:
        check_default(dubstar_match)
    # (an extra keyword argument can't have the name of a parameter of the signature that can be passed by keyword,
    #  but it could have any other name, which a pattern could take)
    if extras and any(name not in sig_kwd_names for _, _, names in pos_params + kwd_params for name in names):
        raise Unanalyzable()
    return arg_patterns


def params_after(params, num_args):
    """Get what a call that passes num_args positional arguments to something with the given parameters (see
    case_def_arg_conflict) leaves to be passed by keyword, as (the parameters that are left, the names of those that aren't), or
    None if there can't be such a call."""
    pos_params, takes_args, kwd_params, _ = params
    left = pos_params[num_args:] + kwd_params
    if num_args > len(pos_params) and not takes_args or any(not names and not optional for names, optional in left):
        return None
    return left, [name for names, _ in pos_params[:num_args] for name in names]


def missing_kwds(needed_by, params_left, passed_names, takes_kwargs):
    """Get the names of the parameters that have to be passed out of needed_by, which are left to be passed by keyword, but
    can't be when it's params_left that are left of something else, passed_names that aren't, and it has a **kwargs parameter
    if takes_kwargs."""
    missing = []
    for names, optional in needed_by:
        if not optional and not any(
            name in left_names for name in names for left_names, _ in params_left
        ) and not (takes_kwargs and any(name not in passed_names for name in names)):
            missing.append(names[0])
    # (a pattern with several names can only be passed by one of them)
    for left_names, _ in params_left:
        missing += [names[0] for names, optional in needed_by if not optional and names[0] in left_names][1:]
    return missing


def case_def_arg_conflict(signature, case):
    """Find out why no call that the given type signature of a case def allows passes its arguments in a way that the given case
    takes, going only by how many there are and how they're passed (rather than by types and patterns), where signature and case
    are what case_def_exhaustiveness_tree takes. Returns None if there is such a call, and otherwise

    - ("count", the numbers of positional arguments that signature takes, those that case takes), each as (lowest, highest or
      None), if there's no number of them that both take,
    - ("untaken", names) if case doesn't take keyword-only arguments that signature requires, or
    - ("required", names) if case requires keyword-only arguments that signature doesn't take."""
    sig_pos_params, sig_star_param, sig_kwd_params, sig_dubstar_param = signature
    case_pos_params, case_star_match, case_kwd_params, case_dubstar_match = case
    # (only the first pattern with a name, starting with the keyword-only ones, can be passed by it, as in
    #  Matcher.match_in_args_kwargs)
    seen_names = set()

    def new_names(names):
        """Get those of the given names that haven't been seen yet."""
        names = [name for name in names if name not in seen_names]
        seen_names.update(names)
        return names
    case_kwds = [(new_names(names), has_default) for _, has_default, names in case_kwd_params]
    # each a tuple of (positional parameters, whether there's a *args, keyword-only parameters, whether there's a **kwargs),
    #  where the parameters are (the names that it can be passed by, whether it's optional)
    sig_params = (
        [([] if pos_only else [name], optional) for name, optional, pos_only in sig_pos_params],
        sig_star_param is not None,
        [([name], optional) for name, optional in sig_kwd_params],
        sig_dubstar_param is not None,
    )
    case_params = (
        [(new_names(names), has_default) for _, has_default, names in case_pos_params],
        case_star_match is not None,
        case_kwds,
        case_dubstar_match is not None,
    )

    sig_counts, case_counts = (
        (len([names for names, optional in params[0] if not optional]), None if params[1] else len(params[0]))
        for params in (sig_params, case_params)
    )
    conflicts = []
    for num_args in range(max(len(sig_pos_params), len(case_pos_params)) + 1):
        sig_after, case_after = params_after(sig_params, num_args), params_after(case_params, num_args)
        if sig_after is None or case_after is None:
            continue
        (sig_left, sig_passed), (case_left, case_passed) = sig_after, case_after
        untaken = missing_kwds(sig_left, case_left, case_passed, case_params[3])
        required = missing_kwds(case_left, sig_left, sig_passed, sig_params[3])
        if not untaken and not required:
            return None
        # (when all that have to be passed positionally in both are, only keyword-only ones are left to be in the way)
        if num_args >= max(sig_counts[0], case_counts[0]):
            conflicts.append((len(untaken) + len(required), num_args, untaken, required))
    if not conflicts:
        return "count", sig_counts, case_counts
    _, _, untaken, required = min(conflicts)
    return ("untaken", untaken) if untaken else ("required", required)


def case_def_exhaustiveness_tree(signature, cases, total, data_type_fields, is_field_tuple, generic_unions, get_temp_var, ln_marker="", pattern_data_types=None):
    """Get the code checking that the cases of a case def handle every call that the given type signature of it allows
    (just the union variants in them, unless total), or None if no check is needed or none can be done.

    signature is (pos_params, star_param, kwd_params, dubstar_param), where pos_params is a list of (name, optional,
    pos_only) for its positional parameters, kwd_params is a list of (name, optional) for its keyword-only parameters,
    and star_param and dubstar_param are the names of its *args and **kwargs parameters, if any. cases has, for each
    case, None if it handles nothing (e.g. one with a guard), or (pos_params, star_match, kwd_params, dubstar_match),
    where pos_params and kwd_params are lists of (match, has_default, names) for its positional and keyword-only
    patterns, names being the names it can be passed by as a keyword argument, and star_match and dubstar_match are its
    *args and **kwargs patterns, if any. generic_unions is {name: [variant, ...]} for the unions that have type parameters.

    Each way of calling it (passing some number of positional arguments, some set of its optional keyword-only
    parameters, and, if it has **kwargs, other keyword arguments or not) is checked separately, against the cases
    that match such calls, since a case only handles the calls that pass the arguments that it takes (or that it has
    defaults for). Arguments for positional parameters are assumed to be passed positionally. Any way of calling it
    for which some case that might match it can't be analyzed isn't checked."""
    sig_pos_params, sig_star_param, sig_kwd_params, sig_dubstar_param = signature
    num_sig_pos = len(sig_pos_params)
    cases = [case for case in cases if case is not None]
    min_args = len([name for name, optional, _ in sig_pos_params if not optional])
    if sig_star_param is None:
        num_pos_subjects_max = num_sig_pos
        arg_nums = range(min_args, num_pos_subjects_max + 1)
    else:
        # (any positional arguments after the last one that a case's positional patterns could look at only go to *args
        #  patterns, so all calls with more positional arguments than that are checked as one)
        num_pos_subjects_max = max([num_sig_pos] + [len(case[0]) for case in cases])
        arg_nums = range(min_args, num_pos_subjects_max + 2)
    # (for each keyword-only parameter, the keyword arguments for it that a call can pass)
    kwd_args_options = [[(), (name,)] if optional else [(name,)] for name, optional in sig_kwd_params]
    extras_options = [False] if sig_dubstar_param is None else [False, True]
    num_shapes = len(arg_nums) * len(extras_options)
    for options in kwd_args_options:
        num_shapes *= len(options)
    if num_shapes > max_case_def_call_shapes:
        return None
    sig_kwd_names = [name for name, _, pos_only in sig_pos_params if not pos_only] + [name for name, _ in sig_kwd_params]

    checked = []
    trees = []
    for num_args in arg_nums:
        for kwd_args_parts in itertools.product(*kwd_args_options):
            kwd_args = tuple(name for part in kwd_args_parts for name in part)
            for extras in extras_options:
                num_pos_subjects = min(num_args, num_pos_subjects_max)
                subjects = [("arg", i) for i in range(num_pos_subjects)] + [("kwd", name) for name in kwd_args]
                try:
                    rows = []
                    for case in cases:
                        arg_patterns = bind_case_def_case(case, num_args, kwd_args, extras, num_pos_subjects, sig_kwd_names, data_type_fields)
                        if arg_patterns is not None:
                            rows.append(tuple(
                                expand_unions(pattern_coverage(arg_patterns[j], data_type_fields), generic_unions) if j in arg_patterns else ANY
                                for j in range(len(subjects))
                            ))
                except Unanalyzable:
                    continue
                if any(all(is_any(cov) for cov in row) for row in rows):
                    continue
                if rows:
                    # (only the arguments that some pattern looks at matter)
                    cols = [j for j in range(len(subjects)) if any(not is_any(row[j]) for row in rows)]
                    checked_subjects = [subjects[j] for j in cols]
                    key = (tuple(checked_subjects), tuple(tuple(row[j] for j in cols) for row in rows))
                elif total:
                    checked_subjects = subjects[:1]
                    key = (tuple(checked_subjects), ())
                else:
                    # (when no case matches such calls, that's only an error in union mode if some argument could be a
                    #  union variant, which each argument is checked for, except that every element of *args is the same)
                    checked_subjects = [subject for subject in subjects if subject[0] == "kwd" or subject[1] <= num_sig_pos]
                    if not checked_subjects:
                        continue
                    key = (tuple(checked_subjects), ())
                if key in checked:
                    continue
                checked.append(key)

                setup = []
                exprs = []
                for kind, ref in subjects:
                    if kind == "kwd":
                        exprs.append(ref)
                    elif ref < num_sig_pos:
                        exprs.append(sig_pos_params[ref][0])
                    else:
                        # (an element of *args, which, unlike indexing it, works for a TypeVarTuple too)
                        arg_var = get_temp_var("exhaustiveness_arg")
                        setup.append((arg_var, arg_var + " = _coconut.next(_coconut.iter(" + sig_star_param + "))"))
                        exprs.append(arg_var)
                builder = TreeBuilder(total_check_func if total else union_check_func, data_type_fields, is_field_tuple, get_temp_var, ln_marker, pattern_data_types=pattern_data_types)
                try:
                    if rows:
                        tree = builder.build_check(tuple(exprs), rows)
                    elif not checked_subjects:
                        # (a call with no arguments, which no case handles)
                        tree = builder.check("()")
                    else:
                        tree = "".join(builder.check(exprs[subjects.index(subject)]) for subject in checked_subjects)
                except Unanalyzable:
                    continue
                trees.append("".join(
                    builder.line(arg_def) for arg_var, arg_def in setup
                    if re.search(r"\b" + re.escape(arg_var) + r"\b", tree)
                ) + tree)
    if not trees:
        return None
    return "".join(trees)

#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Works out which patterns of a match look at the same iterator, so that all of them see all of its items.

An iterator can only be iterated over once, so a pattern that takes items from one that something else in the same match
also looks at (such as the pattern of a later case) has to take them through a _coconut_match_iterators (see the header),
which gives them to everything else that looks at it too. That takes a little longer and more code, so it's only done for
the patterns that need it, which depends on what else there is in the match, and so can only be worked out once all of it
has been matched. Until then, each pattern gets the code that it has if nothing else looks at what it does, and is
remembered along with the code to replace that with (see Matcher.take_from).

What's in what's being matched can be the same iterator whenever it's in the same place, whichever case is looking.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

from coconut.constants import (
    openindent,
    closeindent,
    reserved_prefix,
    function_match_error_var,
    match_to_args_var,
    match_to_kwargs_var,
)
from coconut.util import lazy_regex

# -----------------------------------------------------------------------------------------------------------------------
# LOCATIONS:
# -----------------------------------------------------------------------------------------------------------------------

# what goes in code for the _coconut_match_iterators of a match until it's known what that's called
iterators_placeholder = reserved_prefix + "_match_iterators_var"

# the part of a path that means that it could be anything at all in what the path is for so far
anything_part = ("anything", None)

# the attributes and indices that code for an item can get from a name
item_part_regex = lazy_regex(r"\.(?P<attr>[^\W\d]\w*)|\[(?P<index>-?\d+)\]|\[(?P<start>[^\[\]:]*):[^\[\]]*\]|\[(?P<other>[^\[\]]*)\]")


def may_be_same_path(path, other_path, same_matcher):
    """Whether the given paths of ItemLocations could be to the same thing."""
    if path[0] != other_path[0]:
        return False
    for part, other_part in zip(path[1:], other_path[1:]):
        if anything_part in (part, other_part):
            return True
        if not may_be_same_part(part, other_part, same_matcher):
            return False
    longest_path = max(path, other_path, key=len)
    shortest_len = min(len(path), len(other_path))
    return len(longest_path) == shortest_len or longest_path[shortest_len] == anything_part


def may_be_same_part(part, other_part, same_matcher):
    """Whether the given parts of the same thing, each a (kind, key) pair, could be the same."""
    if part[0] == other_part[0]:
        return part[1] == other_part[1] or part[1] is None or other_part[1] is None
    # (a pattern can't have two patterns for the same field, but another one can match it by name rather than by position)
    return "key" not in (part[0], other_part[0]) and not same_matcher


class ItemLocation(object):
    """Where something that a pattern matches is in what's being matched: paths are the places it could be, each as the name
    of the variable that it's in followed by the parts to get from there, each of which is a (kind, key) pair (with a kind of
    "item" (including for the fields of a data type), "attr", or "key", and a key of None if it could be any item, or is
    anything_part), or nothing if it's something that the match made that isn't an iterator, and containers are the places that its items could be in, each with the index of the first of them there, or None if that's
    not known. matcher is the one that got it, or None if it's from before the match, view_of is the IteratorLook that it's
    what's left of the iterator of, if it is, result_of is the one that called the function that returned it, if one did (which
    could have been what it got or anything in it), and seen_once is whether it's something else each time that a search gets it."""
    __slots__ = ("paths", "containers", "matcher", "view_of", "result_of", "seen_once")

    def __init__(self, paths, containers=None, matcher=None, view_of=None, result_of=None, seen_once=False):
        self.paths = paths
        self.containers = [(path, 0) for path in paths] if containers is None else containers
        self.matcher = matcher
        self.view_of = view_of
        self.result_of = result_of
        self.seen_once = seen_once

    def get_part(self, kind, key):
        """Get the location of a part of what's here."""
        paths = [
            path if path[-1] == anything_part
            else path + ((kind, None if key is None or first is None else first + key if kind == "item" else key),)
            for path, first in self.containers
        ]
        return ItemLocation(paths, matcher=self.matcher, seen_once=self.seen_once)

    def get_item(self, index):
        """Get the location of the item at the given index here."""
        return self.get_part("item", None if index is None or index < 0 else index)

    def get_items(self, start, matcher, seen_once=False):
        """Get the location of a list or tuple that matcher made of the items here from start on (or None for any of them)."""
        containers = [(path, None if start is None or first is None else first + start) for path, first in self.containers]
        return ItemLocation([], containers, matcher, seen_once=seen_once)

    def get_view(self, name, num_taken, matcher, view_of):
        """Get the location of an iterator over the items here after the first num_taken that matcher calls name."""
        return ItemLocation([(name,)], self.get_items(num_taken, matcher).containers, matcher, view_of)

    def get_result(self, result_of):
        """Get the location of what a function that got this returned."""
        paths = [
            path if path[-1] == anything_part else path + (anything_part,)
            for path in self.paths + [path for path, _ in self.containers]
        ]
        return ItemLocation(paths, matcher=self.matcher, result_of=result_of, seen_once=self.seen_once)

    def is_arg(self):
        """Whether what's here is an argument of a pattern-matching function."""
        return any(len(path) == 2 and path[0] in (match_to_args_var, match_to_kwargs_var) for path in self.paths)

    def may_be(self, other, same_matcher=False):
        """Whether what's here could be the same thing as what's at another location. same_matcher is whether it's the same
        matcher that looks at both of them."""
        return any(
            may_be_same_path(path, other_path, same_matcher)
            for path in self.paths for other_path in other.paths
        )


def locate_item(item, locations, matcher):
    """Get the location of what the given code for something to match gets, given the locations of variables (and any other code)."""
    loc = locations.get(item)
    if loc is not None:
        return loc
    name_end = min([item.index(c) for c in ".[" if c in item] + [len(item)])
    name = item[:name_end]
    loc = locations.get(name)
    if loc is None:
        loc = ItemLocation([(name,)])
    while name_end < len(item):
        part = item_part_regex.match(item, name_end)
        if part is None:
            # (nothing else gets it from the same place)
            return ItemLocation([(item,)], matcher=matcher)
        if part.group("attr"):
            loc = loc.get_part("attr", part.group("attr"))
        elif part.group("index"):
            loc = loc.get_item(int(part.group("index")))
        elif part.group("other") is not None:
            loc = loc.get_item(None)
        else:
            start = part.group("start") or "0"
            loc = loc.get_items(int(start) if start.isdigit() else None, matcher)
        name_end = part.end()
    return loc


# -----------------------------------------------------------------------------------------------------------------------
# SHARING:
# -----------------------------------------------------------------------------------------------------------------------


class IteratorLook(object):
    """Something in a pattern that looks at what's at loc: if kind is "take", takes items from it, if it's "name", binds name to
    it, and if it's "call", calls a function on it. code is a list of (what it compiles to, what it compiles to instead if
    that has to go through a _coconut_match_iterators, which is iterators_placeholder in it). deprecated is whether it only
    takes items from iterators because of Coconut's old sequence matching rules."""
    __slots__ = ("kind", "matcher", "loc", "name", "code", "deprecated")

    def __init__(self, kind, matcher, loc, name=None, code=(), deprecated=False):
        self.kind = kind
        self.matcher = matcher
        self.loc = loc
        self.name = name
        self.code = list(code)
        self.deprecated = deprecated

    def can_happen_again(self):
        """Whether a search can get to this more than once with the same thing."""
        if self.loc.seen_once:
            return False
        any_part = any(key is None for path in self.loc.paths for _, key in path[1:])
        matcher = self.matcher
        while matcher is not None and (any_part or matcher is not self.loc.matcher):
            if matcher.is_search:
                return True
            matcher = matcher.parent
        return False


def get_shared_looks(all_looks, guard_names, item_later):
    """Get (index of its case, look) for each of the looks that can take items that's at something that something else in the match
    needs those items of too, given the looks of each case, in order, the names that the guard of each case uses, and the
    location of what gets used if none of the cases match, or None if that doesn't matter."""
    case_looks = [(i, look) for i, looks in enumerate(all_looks) for look in looks]

    def is_shared(i, look):
        """Whether anything else needs the items that the given look at something in the ith case takes from it."""
        return look.can_happen_again() or item_later is not None and look.loc.may_be(item_later) or any(
            other is not look
            # (what a guard takes from it is something that this needs)
            and (other.kind != "name" or j >= i or other.name in guard_names[j])
            and look.loc.result_of is not other and other.loc.result_of is not look
            and look.loc.may_be(other.loc, same_matcher=look.matcher is other.matcher)
            for j, other in case_looks
        )

    shared = set(look for i, look in case_looks if look.kind != "name" and look.loc.paths and is_shared(i, look))
    # (functions usually don't get iterators, so they aren't worth doing anything for if nothing else iterates over what they get)
    if all(look.kind == "call" for look in shared):
        return []
    # (what's left of an iterator that goes through a _coconut_match_iterators has to go through it to get copied)
    for _, look in case_looks:
        if look.kind == "take" and look.loc.view_of in shared:
            shared.add(look)
    return [(i, look) for i, look in case_looks if look in shared]


def replace_names_code(comp, call, names, definite_names):
    """Get the lines of code that bind the given names, if they're bound (which definite_names always are), to what the given
    call, with what they're bound to as its arguments, gives for each of them."""
    lines = []
    variables = []
    rebind_lines = []
    for name in names:
        if name in definite_names:
            variables.append(name)
        else:
            var = comp.get_temp_var("match_unsure")
            variables.append(var)
            lines += [
                "try:",
                openindent + var + " = " + name,
                closeindent + "except _coconut.NameError:",
                openindent + var + " = _coconut_sentinel" + closeindent,
            ]
            rebind_lines += [
                "if " + var + " is not _coconut_sentinel:",
                openindent + name + " = " + var + closeindent,
            ]
    if variables:
        lines.append(", ".join(variables) + ", = " + call + "(" + ", ".join(variables) + ")")
    else:
        lines.append(call + "()")
    return "\n".join(lines + rebind_lines) + "\n"


def match_iterators_def(iterators_var, takes_args=False):
    """Get the code that goes before a match that share_iterators gave iterators_var for. takes_args is whether it's that of a
    pattern-matching function that takes items from its arguments. If that's one of the patterns of an addpattern function, then
    the pattern after it has to get all of those items if it doesn't match, so what it raises then (which is what calling
    function_match_error_var gives) has the _coconut_match_iterators that has them."""
    code = "" if iterators_var is None else iterators_var + " = _coconut_match_iterators()\n"
    if takes_args:
        call_vars = ", ".join([function_match_error_var, match_to_args_var, match_to_kwargs_var])
        code += (
            "if " + function_match_error_var + " is not _coconut_MatchError and not TYPE_CHECKING:\n"
            + openindent + call_vars + " = _coconut_pattern_call_args(" + call_vars + ")\n"
            + ("" if iterators_var is None else (
                "if _coconut.isinstance(" + function_match_error_var + ", _coconut_match_iterators):\n"
                + openindent + iterators_var + " = " + function_match_error_var + "\n" + closeindent
            ))
            + closeindent
        )
    return code


def finish_iterators_code(comp, iterators_var, names, definite_names, cond=None):
    """Get the code for once the match that iterators_var is for is over, which is if cond is true, if it's given, so that nothing
    keeps the items that patterns looked at any longer than it needs them. names are any names that the match bound to iterators
    that patterns looked at (see replace_names_code), for them to get what those have left.
    iterators_var is None if there's only a _coconut_match_iterators if match_iterators_def's code for takes_args made one."""
    if iterators_var is None:
        iterators_var = function_match_error_var
        cond = function_match_error_var + " is not _coconut_MatchError and _coconut.isinstance(" + function_match_error_var + ", _coconut_match_iterators)"
    return (
        "if " + ("" if cond is None else cond + " and ") + iterators_var + " and not TYPE_CHECKING:\n"
        + openindent + replace_names_code(comp, iterators_var + ".finish", names, definite_names) + closeindent
    )


def share_iterators(comp, matchers, item_later=None, is_func=False):
    """Make everything in the given matchers, one for each case of a match, in order, see all of the items of any iterators that
    more than one thing looks at. item_later is the variable that names get bound to if none of them match, if any do. is_func
    is whether they're those of a function that could be one of the patterns of an addpattern function. Returns the name of the
    variable that has to be assigned to a _coconut_match_iterators before any of them, if there is one, and whether they take
    items from the function's arguments (see match_iterators_def)."""
    all_looks = []
    for matcher in matchers:
        matcher.iterators_shared = True
        # (what gets matched again inside of a search leaves the matchers that it was in before)
        tree = matcher.get_tree()
        all_looks.append([look for look in matcher.iterator_looks if any(look.matcher is in_tree for in_tree in tree)])
    if not any(look.kind == "take" for looks in all_looks for look in looks):
        return None, False
    takes_args = is_func and any(
        look.kind == "take" and not look.deprecated and look.loc.is_arg()
        for looks in all_looks for look in looks
    )

    all_guard_names = [comp.names_used_by(matcher.guards) if matcher.guards else () for matcher in matchers]
    shared = get_shared_looks(all_looks, all_guard_names, None if item_later is None else ItemLocation([(item_later,)]))
    if not shared and not takes_args:
        return None, False

    iterators_var = comp.get_temp_var("match_iterators") if shared else None
    shared_looks = set(look for _, look in shared)
    for i, (matcher, looks, guard_names) in enumerate(zip(matchers, all_looks, all_guard_names)):
        replacements = []
        replaced_names = set()
        viewed_names = set()
        for look in looks:
            if look in shared_looks:
                replacements += look.code
            elif look.kind == "name":
                first_ind = next((j for j, other in shared if other.loc.may_be(look.loc)), len(matchers))
                if look.loc.view_of in shared_looks or first_ind <= i or takes_args and (look.loc.view_of is not None or look.loc.is_arg()):
                    replaced_names.add(look.name)
                if first_ind < len(matchers) and look.name in guard_names:
                    viewed_names.add(look.name)
        matcher.replace_code([
            (old_code, new_code.replace(iterators_placeholder, iterators_var))
            for old_code, new_code in replacements
        ])
        matcher.iterators_var = iterators_var
        matcher.takes_args = takes_args
        names = matcher.all_names()
        matcher.names_to_view = [name for name in names if name in viewed_names]
        matcher.names_to_finish = [name for name in names if name in replaced_names or name in viewed_names]
    return iterators_var, takes_args

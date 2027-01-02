#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Works out which patterns of a match look at the same iterator, so that all of them see all of its items.

An iterator can only be iterated over once, so when a pattern takes items from one that something else in the same match
also looks at (such as the pattern of a later case), those items have to be remembered for everything else that looks at it.
That takes a little longer and more code, so it's only done for the patterns that need it, which depends on what else there
is in the match, and so can only be worked out once all of it has been matched. Until then, each pattern gets the code that
it has if nothing else looks at what it does, and an IteratorLook that knows what to replace that with.

In the most common match, such as that of a function that calls itself on what's left of its argument, each case only looks
at some items at the start of the same thing, so a variable with those items is enough. That's a lot faster than the
_coconut_match_iterators (see the header) that everything else uses, which works no matter what looks at what.

What's in what's being matched can be the same iterator whenever it's in the same place, whichever case is looking.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

from collections import OrderedDict

from coconut.constants import (
    openindent,
    closeindent,
    function_match_error_var,
    match_to_args_var,
    match_to_kwargs_var,
)
from coconut.util import lazy_regex

# -----------------------------------------------------------------------------------------------------------------------
# LOCATIONS:
# -----------------------------------------------------------------------------------------------------------------------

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
    could have been what it got or anything in it), seen_once is whether it's something else each time that a search gets it,
    and has_default is whether it could be the default of an argument, which each case makes its own one of."""
    __slots__ = ("paths", "containers", "matcher", "view_of", "result_of", "seen_once", "has_default")

    def __init__(self, paths, containers=None, matcher=None, view_of=None, result_of=None, seen_once=False, has_default=False):
        self.paths = paths
        self.containers = [(path, 0) for path in paths] if containers is None else containers
        self.matcher = matcher
        self.view_of = view_of
        self.result_of = result_of
        self.seen_once = seen_once
        self.has_default = has_default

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
    """Something in a pattern that looks at what's at loc, which item is code for: if kind is "take", takes items from it (see
    TakeLook), if it's "name", binds name to it, and if it's "call", calls the function that call is the start of a call of on
    it."""
    __slots__ = ("kind", "matcher", "loc", "item", "name", "call")

    def __init__(self, kind, matcher, loc, item, name=None, call=None):
        self.kind = kind
        self.matcher = matcher
        self.loc = loc
        self.item = item
        self.name = name
        self.call = call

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

    def share(self, shared, view_rest):
        """Get (old code, new code) for the code of this that has to change for shared, the SharedIterators of its match, to
        remember what it takes. view_rest is whether anything other than a single name uses what's left after that."""
        given = shared.either(self.item, shared.var + ".give(" + self.item + ")")
        return [(self.call + self.item + ")", self.call + given + ")")]


class TakeLook(IteratorLook):
    """An IteratorLook that takes the first num items from item, or all of them if num is None, and assigns them to head_var, for
    which head_expr is the code if nothing else looks at item, as a list if as_list, or else as a tuple. If there's a rest_var,
    it's assigned to an iterator over what's left, and if rest_is_name, all that anything does with that is bind names to it. If
    there's no head_var, then num is 0, and all that this does is assign rest_var. deprecated is whether it only takes items from
    iterators because of Coconut's old sequence matching rules. reads_head is whether nothing keeps the list in head_var, such that
    it can just be item if that's a list already."""
    __slots__ = ("num", "head_var", "head_expr", "as_list", "rest_var", "rest_is_name", "deprecated", "reads_head", "copies")

    def __init__(self, matcher, loc, item, num, head_var=None, head_expr=None, as_list=False, rest_var=None, rest_is_name=False, deprecated=False, reads_head=False):
        super(TakeLook, self).__init__("take", matcher, loc, item)
        self.num = num
        self.head_var = head_var
        self.head_expr = head_expr
        self.as_list = as_list
        self.rest_var = rest_var
        self.rest_is_name = rest_is_name
        self.deprecated = deprecated
        self.reads_head = reads_head
        self.copies = []

    def add_copy(self, method, item, expr):
        """Remember that expr is code for what the given method of a _coconut_match_iterators does with item, which is code for
        an iterator over what's left, if nothing else looks at that."""
        if (method, item, expr) not in self.copies:
            self.copies.append((method, item, expr))

    def rest_def(self):
        """Get the code that assigns rest_var if nothing else looks at item."""
        return self.rest_var + " = _coconut.iter(" + self.item + ")"

    def head_def(self, expr=None):
        """Get the code that assigns head_var to what expr gets, which is head_expr if nothing else looks at item."""
        if expr is None:
            expr = self.head_expr
        if self.reads_head:
            # (MyPy only knows that the condition is true from the type of _coconut.at_runtime)
            at_type_checking = "not _coconut.at_runtime or TYPE_CHECKING" if self.matcher.comp.use_mypy_types else "TYPE_CHECKING"
            expr += " if " + at_type_checking + " or _coconut_type(" + self.item + ") is not _coconut.list else " + self.item
        return self.head_var + " = " + expr

    def share(self, shared, view_rest):
        """See IteratorLook.share."""
        copies = [(expr, shared.either(expr, shared.var + "." + method + "(" + item + ")")) for method, item, expr in self.copies]
        if self.head_var is None:
            view = shared.var + ".view(_coconut.iter(" + self.item + "), " + self.item + ")"
            return copies + [(self.rest_def(), self.rest_var + " = " + shared.either("_coconut.iter(" + self.item + ")", view))]
        iterator = self.rest_var or "_coconut.iter(" + self.item + ")"
        if shared.item is not None:
            new_def = "" if shared.item == self.item else shared.item + " = " + self.item + "\n"
            new_def += self.head_var + " = " + shared.var + " = _coconut_match_take(" + iterator + ", " + self.item + ", " + str(self.num) + ", " + shared.var + ")"
        else:
            taken = shared.var + ".take(" + iterator + ", " + self.item + ("" if self.num is None else ", " + str(self.num)) + ")"
            new_def = self.head_def(shared.either(self.head_expr, "_coconut.list(" + taken + ")" if self.as_list else taken))
            if view_rest:
                view = shared.var + ".view(" + iterator + ", " + self.item + ", " + str(self.num) + ")"
                new_def += "\n" + self.rest_var + " = " + shared.either(self.rest_var, view)
        return copies + [(self.head_def(), new_def)]


class SharedIterators(object):
    """What remembers the items that the patterns of a match take from any iterators that something else in it also looks at,
    which goes in the variable var. If item isn't None, then that's code for the only thing that those can be from (or a variable
    for the looks to put it in), and var has what _coconut_match_take last returned for it, or None. Otherwise, var has a
    _coconut_match_iterators, or, if maybe_none, None unless the match is that of a pattern-matching function that got called as
    one of the patterns of an addpattern function.

    takes_args is whether it's the match of a pattern-matching function that takes items from its arguments. If it's called as one
    of the patterns of an addpattern function and doesn't match, then the pattern after it has to get all of those items, so what
    it raises then has them (see _coconut_pattern_iterators)."""
    __slots__ = ("comp", "var", "item", "maybe_none", "takes_args")

    def __init__(self, comp, item, maybe_none, takes_args):
        self.comp = comp
        self.var = comp.get_temp_var("match_iterators" if item is None else "match_taken")
        self.item = item
        self.maybe_none = maybe_none
        self.takes_args = takes_args

    def either(self, unshared_expr, shared_expr):
        """Get code for whichever of the given expressions to use, the second of which needs var to not be None."""
        return "(" + unshared_expr + " if " + self.var + " is None else " + shared_expr + ")" if self.maybe_none else shared_expr

    def setup_code(self):
        """Get the code that goes before the match."""
        if self.item is not None:
            return self.var + " = None" + self.comp.wrap_comment(" type: _coconut.typing.Any") + "\n"
        code = self.var + (" = None" if self.maybe_none else " = _coconut_match_iterators()") + "\n"
        if self.takes_args:
            code += (
                "if " + function_match_error_var + " is not _coconut_MatchError and not TYPE_CHECKING:\n" + openindent
                + function_match_error_var + " = " + self.var + " = _coconut_pattern_iterators(" + function_match_error_var + ")\n" + closeindent
            )
        return code

    def error_code(self):
        """Get the code that goes before what raises the error if nothing matched, if the function only does that at the end."""
        if self.item is None or not self.takes_args:
            return ""
        return (
            "if " + self.var + " is not None and " + function_match_error_var + " is not _coconut_MatchError and not TYPE_CHECKING:\n" + openindent
            + function_match_error_var + " = _coconut_pattern_iterators(" + function_match_error_var + ", " + self.item + ", " + self.var + ")\n" + closeindent
        )

    def view_code(self, names, definite_names, cond=None):
        """Get the code that binds the given names, if cond is true, if it's given, to what a guard that uses them should see."""
        cond = ("" if cond is None else cond + " and ") + (self.var + " is not None and " if self.maybe_none else "")
        return (
            "if " + cond + "not TYPE_CHECKING:\n" + openindent
            + self.replace_names_code("give_all", names, definite_names) + closeindent
        )

    def finish_code(self, names, definite_names, cond=None):
        """Get the code for once the match is over, which is if cond is true, if it's given, so that names, which are those that the
        match might have bound to an iterator that it took items from, get what's left of it, and nothing keeps the items any longer
        than it has to. names has the TakeLook that each name gets what's left after, or None if that's not needed to know what the
        name gets, and definite_names has the ones that are always bound."""
        if self.item is not None and not names:
            return ""
        code = "if " + ("" if cond is None else cond + " and ")
        if self.item is not None:
            (name, look), = names.items()
            return (
                code + "not TYPE_CHECKING:\n" + openindent
                + name + " = _coconut_match_rest(" + name + ", " + (name + ", 0" if look is None else look.item + ", " + str(look.num)) + ", " + self.var + ")\n"
                + closeindent
            )
        nums = "(" + ", ".join(str(0 if look is None else look.num) for look in names.values()) + ",)"
        return (
            code + self.var + " and not TYPE_CHECKING:\n" + openindent
            + (self.replace_names_code("finish", names, definite_names, [nums]) if names else self.var + ".clear()\n")
            + closeindent
        )

    def replace_names_code(self, method, names, definite_names, first_args=[]):
        """Get the lines of code that bind the given names, if they're bound (which definite_names always are), to what the given
        method of var, with first_args and then what they're bound to as its arguments, gives for each of them."""
        lines = []
        variables = []
        rebind_lines = []
        for name in names:
            if name in definite_names:
                variables.append(name)
            else:
                var = self.comp.get_temp_var("match_unsure")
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
        lines.append(", ".join(variables) + ", = " + self.var + "." + method + "(" + ", ".join(first_args + variables) + ")")
        return "\n".join(lines + rebind_lines) + "\n"


def get_shared_looks(all_looks, guard_names, item_later, takes_args):
    """Get (index of its case, look) for each of the looks that can take items that's at something that something else needs those
    items of too, given the looks of each case, in order, the names that the guard of each case uses, the location of what gets
    used if none of the cases match, or None if that doesn't matter, and takes_args (see SharedIterators), along with whether
    something else needs any of them even if the match isn't one of the patterns of an addpattern function."""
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
        shared = set()
    always_shared = bool(shared)
    if takes_args:
        shared.update(look for _, look in case_looks if look.kind != "name" and look.loc.is_arg())
    # (what's left of an iterator that items were remembered for only has the items that it should with them)
    for _, look in case_looks:
        if look.kind == "take" and look.loc.view_of in shared:
            shared.add(look)
    return [(i, look) for i, look in case_looks if look in shared], always_shared


def get_only_item(comp, shared, rests_to_view, names_to_view, names_to_finish, matchers, all_looks, item_later, one_error):
    """Get the item (see SharedIterators) for the given looks from get_shared_looks, or None if they need a
    _coconut_match_iterators, given what share_iterators gives each case. one_error is whether, if the match has to raise an
    error with the items that it took if it doesn't match, it only does that at the end."""
    if any(names_to_view) or not one_error:
        return None
    for _, look in shared:
        if look.kind != "take" or look.head_var is None or look.as_list or look in rests_to_view or look.can_happen_again():
            return None
    locs = [look.loc for _, look in shared]
    for matcher, looks, names in zip(matchers, all_looks, names_to_finish):
        # (if several names get what's left, then each of them needs its own copy of it)
        if len(names) > 1 or any(name not in matcher.definite_names() for name in names):
            return None
        locs += [look.loc for look in looks if look.kind == "name" and look.name in names and look.loc.view_of is None]
    # (what's inside of what's being matched could be something else each time that a pattern gets it, as could a default)
    first_loc = locs[0]
    if any(loc.has_default for loc in locs) or len(first_loc.paths[0]) > 1 and not first_loc.is_arg():
        return None
    if item_later is not None and item_later.paths != first_loc.paths:
        return None
    # (an argument is the same thing for every pattern for the one at that index, as long as they don't have different names)
    common_paths = [path for path in first_loc.paths if all(path in loc.paths for loc in locs)]
    if not common_paths or len(set(path for loc in locs for path in loc.paths)) > (2 if common_paths[-1][0] == match_to_args_var else 1):
        return None
    items = set(look.item for _, look in shared)
    return items.pop() if len(items) == 1 else comp.get_temp_var("match_iterable")


def share_iterators(comp, matchers, item_later=None, is_func=False, one_error=False):
    """Make everything in the given matchers, one for each case of a match, in order, see all of the items of any iterators that
    more than one thing looks at. item_later is the variable that names get bound to if none of them match, if any do. is_func
    is whether they're those of a function that could be one of the patterns of an addpattern function, and one_error is whether
    that only raises an error at the end. Returns the SharedIterators whose setup_code has to come before any of them, or None."""
    all_looks = []
    for matcher in matchers:
        matcher.iterators_shared = True
        # (what gets matched again inside of a search leaves the matchers that it was in before)
        tree = matcher.get_tree()
        all_looks.append([look for look in matcher.iterator_looks if any(look.matcher is in_tree for in_tree in tree)])
    if not any(look.kind == "take" for looks in all_looks for look in looks):
        return None
    takes_args = is_func and any(
        look.kind == "take" and not look.deprecated and look.loc.is_arg()
        for looks in all_looks for look in looks
    )

    all_guard_names = [comp.names_used_by(matcher.guards) if matcher.guards else () for matcher in matchers]
    if item_later is not None:
        item_later = ItemLocation([(item_later,)])
    shared, always_shared = get_shared_looks(all_looks, all_guard_names, item_later, takes_args)
    if not shared:
        return None
    shared_looks = set(look for _, look in shared)

    # work out what each case needs once it has matched
    rests_to_view = set()
    seen_locs = [(i, look.loc) for i, look in shared]
    all_names_to_view = []
    all_names_to_finish = []
    for i, (looks, guard_names) in enumerate(zip(all_looks, all_guard_names)):
        name_looks = [look for look in looks if look.kind == "name"]
        for look in looks:
            if look in shared_looks and look.kind == "take" and look.rest_var is not None:
                rest_looks = [other for other in looks if other.loc.view_of is look]
                if not (
                    look.rest_is_name and [other.kind for other in rest_looks] == ["name"]
                    and rest_looks[0].name not in guard_names
                    and len([other for other in name_looks if other.name == rest_looks[0].name]) == 1
                ):
                    rests_to_view.add(look)
        names_to_view = OrderedDict()
        names_to_finish = OrderedDict()
        for look in name_looks:
            first_ind = min([j for j, loc in seen_locs if loc.may_be(look.loc)] + [len(matchers)])
            if look.name in guard_names and (first_ind < len(matchers) or takes_args and look.loc.is_arg()):
                names_to_view[look.name] = names_to_finish[look.name] = None
                seen_locs.append((i, look.loc))
            elif first_ind <= i or look.loc.view_of in rests_to_view:
                names_to_finish[look.name] = None
            elif look.loc.view_of in shared_looks:
                names_to_finish[look.name] = look.loc.view_of
        all_names_to_view.append(names_to_view)
        all_names_to_finish.append(names_to_finish)

    shared_iterators = SharedIterators(
        comp,
        get_only_item(comp, shared, rests_to_view, all_names_to_view, all_names_to_finish, matchers, all_looks, item_later, one_error or not takes_args),
        not always_shared,
        takes_args,
    )
    for matcher, looks, names_to_view, names_to_finish in zip(matchers, all_looks, all_names_to_view, all_names_to_finish):
        matcher.replace_code([
            replacement
            for look in looks if look in shared_looks
            for replacement in look.share(shared_iterators, look in rests_to_view)
        ])
        matcher.shared_iterators = shared_iterators
        matcher.names_to_view = names_to_view
        matcher.names_to_finish = names_to_finish
    return shared_iterators

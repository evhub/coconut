#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Explain which part of a pattern didn't match which part of the value for the MatchErrors in tracebacks.

Compiled code doesn't record anything for this. Instead, only once a traceback is shown, this goes through the compiled checks that
come before the line that raised the MatchError, using the variables that they left in its frame, to find the one that failed. So it
knows exactly what matching did, even for one-shot iterators, without running any of it (or any other code of the user's) again. The
Jupyter kernel and the debugger give compiled code the line numbers of its Coconut source, so they register it with coconut.tracebacks.

What it says has to be true, so whenever it can't be sure of something (such as when a name could have changed since, or when only
the user's own __eq__ could tell whether two objects are equal), it doesn't use it, and if that leaves more than one check that could
have failed, or if there's anything in the compiled code that it doesn't know, it doesn't say anything.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import ast
import dis
import re
import sys
import linecache
from collections import OrderedDict

try:
    import builtins
except ImportError:  # Python 2, where nothing uses this
    builtins = None

from coconut.constants import (
    CPYTHON,
    function_match_error_var,
    match_to_args_var,
    match_to_args_len_var,
    match_to_kwargs_var,
    match_first_arg_var,
)
from coconut.tracebacks import (
    getline,
    compiled_code_section_regex,
    raise_match_error_regex,
    get_coconut_source_line,
    remapped_code,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

max_shown_value_len = 80
max_shown_code_len = 60
# how many cases, alternatives of an or pattern, or variables of a guard to show
max_shown = 4
# how much compiled code to parse to explain an error
max_parsed_len = 2000000
# how many files to keep the syntax trees of, and how much compiled code those can be for (a tree takes up about 25 bytes for each character
#  of it), though the last one is always kept, so that explaining lots of errors, as when logging them, doesn't parse the same code each time
max_kept_files = 8
max_kept_len = 1000000
# how many objects two things that get compared again can have in them (including nested ones)
max_compared = 10000
max_compared_depth = 20

declaration_regex = re.compile(r"\b(?:global|nonlocal)\b([^\n;]*)")
word_regex = re.compile(r"\w+", re.U)
simple_name_regex = re.compile(r"[^\W\d]\w*$", re.U)
check_var_regex = re.compile(r"_coconut_(\w+_)?match_check_\d+$")
temp_var_regex = re.compile(r"_coconut_(\w+_)?match_(\w+_)?temp_\d+$")
set_name_prefix = "_coconut_match_set_name_"
match_var_prefixes = ("_coconut_match_", "_coconut_case_")
minified_var_prefix = "_coconut_m_"

# the modules whose classes have methods without any side effects
safe_modules = ("builtins", "abc", "_abc", "_py_abc", "_collections_abc", "collections.abc", "collections", "_collections", "enum", "numbers")
immutable_types = (type(None), bool, int, float, complex, type(b""), type(""), type(Ellipsis), type(NotImplemented))
container_types = (tuple, list, py_dict, set, frozenset)

scope_kinds = ("Module", "FunctionDef", "AsyncFunctionDef", "ClassDef")

compare_ops = {
    ast.Eq: lambda x, y: x == y,
    ast.NotEq: lambda x, y: x != y,
    ast.Lt: lambda x, y: x < y,
    ast.LtE: lambda x, y: x <= y,
    ast.Gt: lambda x, y: x > y,
    ast.GtE: lambda x, y: x >= y,
}

unknown_place = "unknown"
closest_alternative = "the closest alternative in "
# what a pattern for something without any items needs
needs_empty = "it to be empty"

needed_types = {
    "Sequence": "a sequence",
    "Iterable": "something iterable",
    "Mapping": "a mapping",
    "Set": "a set",
    "Counter": "a multiset",
}

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


class Unsure(Exception):
    """Raised when there's nothing that can be said for sure."""


def shorten(text, max_len):
    """Shorten the given text the same way that MatchError does."""
    return text if len(text) <= max_len else text[:max_len] + "..."


def shown_value(value, max_len=max_shown_value_len):
    """Get how to show the given value."""
    return shorten(repr(value), max_len)


def which_is(needed, value):
    """Get what to say after the code for something that a value has to be equal to about what that is."""
    shown = shown_value(needed)
    # (different objects can look the same)
    return ", which " + ("isn't equal to it" if shown == shown_value(value) else "is " + shown)


def with_article(name):
    """Put an article in front of the name of a type."""
    if name in ("bytes", "NoneType"):
        return {"bytes": "bytes", "NoneType": "None"}[name]
    # (names that start with a u are mostly ones like User and Union)
    return ("an " if name[:1] in "aeioAEIO" else "a ") + name


def num_of(num, noun):
    """Get the given number of the given noun."""
    return str(num) + " " + noun + ("" if str(num).endswith(" 1") or num in (1, "1") else "s")


def join_or(parts):
    """Join the given alternatives, leaving out some if there are a lot of them."""
    parts = list(OrderedDict.fromkeys(parts))
    if len(parts) > 2 * max_shown:
        parts[2 * max_shown - 1:] = ["one of " + str(len(parts) - 2 * max_shown + 1) + " others"]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " or " + parts[-1]


def constant_value(node):
    """Get the value of the given literal, or raise Unsure if it isn't one."""
    try:
        return ast.literal_eval(node)
    except Exception:
        raise Unsure


def code_of(node):
    """Get the code to show for the given expression."""
    if isinstance(node, ast.Name):
        code = node.id
    elif isinstance(node, ast.Attribute):
        return node.attr if is_coconut_attr(node) else code_of(node.value) + "." + node.attr
    elif is_constant(node):
        return shown_value(constant_value(node), max_shown_code_len)
    elif hasattr(ast, "unparse"):
        code = shorten(" ".join(ast.unparse(node).split()), max_shown_code_len)
    else:
        raise Unsure
    # (names that the pattern has bound)
    code = code.replace(set_name_prefix, "")
    if "_coconut" in code:
        raise Unsure
    return code


def is_coconut_attr(node):
    """Whether the given expression is something from the _coconut namespace."""
    return isinstance(node, ast.Attribute) and names_in(node) == ["_coconut"]


def names_in(node):
    """Get the names used in the given syntax tree."""
    return [found.id for found in ast.walk(node) if isinstance(found, ast.Name)]


def conjuncts_of(test):
    """Get what all has to be true for the given test to pass."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        return [conjunct for value in test.values for conjunct in conjuncts_of(value)]
    return [test]


def is_raise_stmts(stmts):
    """Whether the given statements just raise a MatchError."""
    return len(stmts) == 1 and isinstance(stmts[0], ast.Raise)


def called_name(node):
    """Get the name of what the given expression calls, without the _coconut namespace, if it's something of Coconut's."""
    if isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id.startswith("_coconut_"):
            return func.id[len("_coconut_"):]
        if is_coconut_attr(func):
            return func.attr
    return None


def makes_list(node):
    """Whether the given expression makes a new list, rather than just giving what it's for if that's one already."""
    return called_name(node) == "list" and not getattr(node, "_coconut_can_be_arg", False)


def method_call(node):
    """Get (the object, the name of the method, the arguments) if the given expression calls a method of a match variable, or Nones."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        obj = node.func.value
        while isinstance(obj, ast.Subscript):
            obj = obj.value
        if isinstance(obj, ast.Name) and obj.id.startswith("_coconut_"):
            return node.func.value, node.func.attr, node.args
    return None, None, None


def index_of(node):
    """Get the index of the given subscript."""
    index = node.slice
    return index.value if type(index).__name__ == "Index" else index  # Python < 3.9


# -----------------------------------------------------------------------------------------------------------------------
# VALUES:
# -----------------------------------------------------------------------------------------------------------------------


class Place(object):
    """Which part of what was being matched something is: root is what's shown for all of that, is_whole is whether that's what the error
    shows, and steps are the attributes, items, and keys that lead to the part. If part isn't None, it's just the items or characters
    at those indices."""

    def __init__(self, root, is_whole=False, steps=(), part=None):
        self.root = root
        self.is_whole = is_whole
        self.steps = steps
        self.part = part

    def key(self):
        """Get something that's only equal for the same place."""
        return self.root, self.steps, None if self.part is None else tuple(self.part[:2]) + (len(self.part),)

    def step(self, code):
        """Get the place that the given code after this one gives."""
        return Place(self.root, self.is_whole, self.steps + (code,))

    def item(self, index, whole_len=None):
        """Get the place of the item at the given index."""
        if self.part is not None:
            if not -len(self.part) <= index < len(self.part):
                raise Unsure
            index = self.part[index]
        return Place(self.root, self.is_whole, self.steps + ("[" + str(index) + "]",))

    def slice(self, index, whole_len):
        """Get the place of the part with the given slice as its indices."""
        return Place(self.root, self.is_whole, self.steps, (range(whole_len) if self.part is None else self.part)[index])

    def is_root(self):
        """Whether this is all of a value that the error shows."""
        return self.is_whole and not self.steps and self.part is None

    def __str__(self):
        shown = "".join(self.steps)
        if not shown:
            shown = self.root
        elif self.is_whole:
            shown = shown[1:] if shown.startswith(".") else shown
        elif simple_name_regex.match(self.root):
            shown = self.root + shown
        else:
            shown = "in " + self.root + ", " + (shown[1:] if shown.startswith(".") else shown)
        return shown if self.part is None else "the rest of " + shown


class ArgsPlace(object):
    """The Place of all of the arguments to a function."""

    def __init__(self, num_args, start=0):
        self.num_args = num_args
        self.start = start

    def item(self, index, whole_len=None):
        """Get the place of the argument at the given index."""
        if index < 0:
            raise Unsure
        if self.num_args == 1:
            return Place("the argument", True)
        return Place("argument " + str(self.start + index + 1))

    def slice(self, index, whole_len):
        """Get the place of the arguments with the given slice as their indices."""
        if index.stop is not None or not index.start or index.start < 0:
            raise Unsure
        return ArgsPlace(self.num_args, self.start + index.start)

    def key(self):
        return "arguments", self.start, None

    def is_root(self):
        return False

    def step(self, code):
        raise Unsure

    def __str__(self):
        return "the rest of the arguments"


class Look(object):
    """What's known about an expression in the compiled checks: its value, what part of what was being matched that is, if any, whether
    it can't have changed since, the code that it came from, if any, the places of its items, if they aren't its place's items, and how
    many items it has at most, if there could have been more. has_same_items is whether what items it has can't have changed since, which
    is also the case for the lists that matching makes."""

    def __init__(self, value, place=None, fixed=False, code=None, item_places=None, max_len=None):
        self.value = value
        self.place = place
        self.fixed = fixed
        self.has_same_items = isinstance(value, (tuple, type(b""), type(""))) or makes_list(code)
        self.code = code
        self.item_places = item_places
        self.max_len = max_len


def owner_of(cls, attr):
    """Get the class that the given class gets the given attribute from, or None if there isn't one."""
    for base in type.__getattribute__(cls, "__mro__"):
        if attr in type.__getattribute__(base, "__dict__"):
            return base
    return None


def is_safe_method(cls, attr):
    """Whether the given method of the given class is one that Python comes with."""
    owner = owner_of(cls, attr)
    return owner is not None and type.__getattribute__(owner, "__module__") in safe_modules


def is_data_type(cls):
    """Whether the given class is a data type that has the methods that Coconut gives them."""
    if owner_of(cls, "_coconut_is_data") is None:
        return False
    eq = type.__getattribute__(owner_of(cls, "__eq__"), "__dict__")["__eq__"]
    return "_coconut_fields_eq" in getattr(getattr(eq, "__code__", None), "co_names", ())


def plain_type(value):
    """Get the type of the given value, except that Coconut's own dict, which is what dictionary displays make below Python 3.9 (and what
    dict is here, from coconut.root), is Python's."""
    cls = type(value)
    return py_dict if type(cls).__name__ == "_coconut_dict_meta" and type.__getattribute__(cls, "__name__") == "dict" else cls


def compared_parts(value):
    """Get (what decides whether the given value is equal to something, whether that can't have changed), without anything that
    runs the user's code to be compared, or raise Unsure."""
    num_left = [max_compared]

    def get_parts(value, depth):
        num_left[0] -= 1
        if num_left[0] < 0 or depth > max_compared_depth:
            raise Unsure
        cls = plain_type(value)
        if cls in immutable_types:
            return value, True
        if cls in container_types:
            if cls is py_dict:
                items = [(get_parts(k, depth + 1), get_parts(v, depth + 1)) for k, v in value.items()]
                return {key: val for (key, _), (val, _) in items}, False
            parts = [get_parts(item, depth + 1) for item in value]
            return cls([part for part, _ in parts]), cls in (tuple, frozenset) and all(fixed for _, fixed in parts)
        if is_data_type(cls):
            fields, fixed = get_parts(tuple.__getitem__(value, slice(None)), depth + 1)
            # (data types of different classes are never equal, and neither are ones and tuples, unless the class is a tuple)
            return (EqualByIdentity(cls), fields), fixed
        if owner_of(cls, "__eq__") is object or owner_of(cls, "__eq__") is None:
            return EqualByIdentity(value), True
        raise Unsure

    return get_parts(value, 0)


class EqualByIdentity(object):
    """Something that's only equal to the same object."""

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return type(other) is EqualByIdentity and self.value is other.value

    def __ne__(self, other):
        return not self == other

    def __hash__(self):
        return id(self.value)


# -----------------------------------------------------------------------------------------------------------------------
# FAILURES:
# -----------------------------------------------------------------------------------------------------------------------


class Failure(object):
    """What didn't match: what the value at place is, or what else is wrong with it, if actual is given, and what the pattern needs there,
    or, if must is given, what it needs that value, which is Unsure if it's not known how to show it, to do. says_type is whether it's the type of the value that didn't match. If message is
    given, it's what there is to say instead, as the parts of it before and after what to call the pattern."""

    def __init__(self, place=None, needs=None, value=None, actual=None, must=None, says_type=False, message=None, is_obvious=False):
        self.place = place
        self.needs = needs
        self.value = value
        self.actual = actual
        self.must = must
        self.says_type = says_type
        self.message = message
        # whether the error already says this, by showing the pattern and the value
        self.is_obvious = is_obvious
        # if the wrong number of arguments is what's wrong, ("at least" or "at most", how many the pattern needs)
        self.limit = None
        # how many checks passed before this
        self.num_passed = 0

    def get_message(self, need="needs"):
        """Get the parts of the explanation before and after what to call the pattern, given the right form of "need" for that."""
        if self.message is not None:
            return self.message
        shown = str(self.place) + " "
        if self.must is not None and (self.place.is_root() or self.value is Unsure):
            return shown + "doesn't " + self.must + ", but ", " " + need + " it to"
        if self.actual is not None:
            shown += self.actual
        else:
            type_name = with_article(type.__getattribute__(type(self.value), "__name__"))
            # (what matching wraps iterators in looks like what it wraps)
            if not self.says_type or self.value is None or "_coconut" in type_name:
                shown += "is " + shown_value(self.value)
            elif self.place.is_root():
                shown += "is " + type_name
            else:
                shown += "is " + shown_value(self.value) + " (" + type_name + ")"
        return shown + ", but ", " " + need + " " + (self.needs if self.must is None else "it to " + self.must)

    def show(self, who, need="needs"):
        """Get the explanation, given what to call the pattern."""
        return who.join(self.get_message(need))


def can_combine(failures):
    """Whether there are several failures that all say something about the same thing, which can be said at once."""
    first = failures[0]
    return len(failures) > 1 and all(
        failure is not None and failure.message is None and failure.must is None and failure.actual == first.actual
        and failure.place.key() == first.place.key() and failure.value is first.value
        for failure in failures
    )


def combine(failures):
    """Get what the given failures say, which can_combine, as one failure."""
    first = failures[0]
    needs = [failure.needs for failure in failures]
    limits = set(failure.limit for failure in failures)
    if len(set(needs)) > 1 and None not in limits:
        kinds = set(kind for kind, _ in limits)
        if len(kinds) == 1:
            nums = [num for _, num in limits]
            needs = ["at least " + str(min(nums)) if kinds == set(["at least"]) else "at most " + str(max(nums))]
    if len(set(needs)) > 1:
        needs = ["0" if need == needs_empty else need for need in needs]
    return Failure(
        first.place, join_or(needs), first.value, first.actual,
        says_type=any(failure.says_type for failure in failures), is_obvious=all(failure.is_obvious for failure in failures),
    )


# -----------------------------------------------------------------------------------------------------------------------
# EXPLAINER:
# -----------------------------------------------------------------------------------------------------------------------


class Explainer(object):
    """Goes through the compiled checks before the line that raised a MatchError to find what failed."""

    def __init__(self, exc, frame, parsed, raise_stmt, parents, frame_ended):
        self.exc = exc
        self.frame = frame
        self.parsed = parsed
        self.raise_stmt = raise_stmt
        # what the raise statement is in, starting with the innermost
        self.parents = parents
        self.frame_vars = dict(frame.f_locals)
        self.frame_globals = frame.f_globals
        self.scopes = [parent for parent in parents if type(parent).__name__ in scope_kinds]
        inner_scope_ind = parents.index(self.scopes[0])
        # whether the checks can only have run once with this frame's variables, such that what's in them says how far matching got
        inner_kinds = [type(parent).__name__ for parent in parents[:inner_scope_ind]]
        self.once = not any(kind in ("For", "While", "AsyncFor") for kind in inner_kinds)
        # whether nothing in the frame has run since the error (if the frame could have caught it, a loop could have gotten to it again)
        self.frame_ended = frame_ended and (self.once or not any(kind in ("Try", "TryStar", "With", "AsyncWith") for kind in inner_kinds))

        # the statements that assign each of Coconut's variables, and which of those certainly didn't run
        if parsed.new_names is not None:
            new_names = parsed.new_names[self.scopes[0]]
            self.frame_vars = dict((new_names.get(name, name), value) for name, value in self.frame_vars.items())
        self.assignments = {}
        self.didnt_run = []
        nodes = run_nodes(self.scopes[0].body)
        # (whatever checks an argument comes after what gives it its default, so it's as if that was what it had been given)
        defaults = [node.body[0] for node in nodes if is_default(node) or is_items_def(node)]
        # (the names of what might have been replaced by what match_items gives for it; see look_assigned)
        self.items_names = set(called.args[0].id for called in ast.walk(self.scopes[0]) if called_name(called) == "match_items")
        for node in nodes:
            if isinstance(node, ast.Assign) and not any(node is default for default in defaults) and isinstance(node.targets[0], ast.Name) and node.targets[0].id.startswith("_coconut"):
                self.assignments.setdefault(node.targets[0].id, []).append(node)

        # (what later cases can use in place of calls of their own is _coconut_sentinel until it's assigned; see ShortcutRemover)
        for name, stmts in self.assignments.items():
            if (
                name in self.frame_vars and self.frame_vars[name] is self.frame_globals.get("_coconut_sentinel", Unsure)
                and all(called_name(stmt.value) == "match_fields" for stmt in stmts)
            ):
                del self.frame_vars[name]

        self.env = {}
        # the values of the variables that say whether the pattern has matched so far
        self.checks = {}
        self.failures = []
        self.num_passed = 0
        # what the pattern of a not pattern looks at first
        self.not_place = None
        # whether matching might not have gotten to where we are
        self.doubtful = False

    # VALUES:

    def user_name(self, name):
        """Get the value of a name that isn't one of Coconut's, or raise Unsure if it might have changed since."""
        code = self.frame.f_code
        is_func = type(self.scopes[0]).__name__ in ("FunctionDef", "AsyncFunctionDef")
        if is_func and self.frame_ended and name in code.co_varnames + code.co_cellvars:
            if name not in self.frame_vars:
                raise Unsure
            return Look(self.frame_vars[name], fixed=True)
        if name in self.parsed.declared_names:
            raise Unsure
        for i, scope in enumerate(self.scopes):
            if i and isinstance(scope, ast.ClassDef):
                continue
            num_bindings = self.parsed.count_bindings(scope, name)
            if num_bindings:
                is_module = isinstance(scope, ast.Module)
                values = self.frame_globals if is_module else self.frame_vars
                # (what's run interactively can also be bound by other input, but not while the error is being handled)
                if is_module and "__file__" not in values and not is_being_handled(self.exc):
                    raise Unsure
                if num_bindings == 1 and name in values:
                    return Look(values[name], fixed=True)
                if num_bindings > 1 or not is_module:
                    raise Unsure
                # (it hasn't been bound yet, or it isn't one of the names from a star import)
        header_vars = self.frame_globals.get("_coconut_header_vars", {})
        if name in header_vars and self.frame_globals.get(name) is header_vars[name]:
            return Look(header_vars[name], fixed=True)
        # (it could be from a star import or earlier input to the interpreter)
        if name in self.frame_globals or not hasattr(builtins, name):
            raise Unsure
        return Look(getattr(builtins, name), fixed=True)

    def look(self, node):
        """Get a Look for the given expression, or raise Unsure."""
        if isinstance(node, ast.Name):
            name = node.id
            if name in self.env:
                return self.env[name]
            if name == "TYPE_CHECKING":
                return Look(False, fixed=True)
            if name.startswith("_coconut"):
                if name in ("_coconut", "_coconut_sentinel", "_coconut_iterable_types") and name in self.frame_globals:
                    return Look(self.frame_globals[name], fixed=True)
                raise Unsure
            return self.user_name(name)
        elif isinstance(node, ast.Attribute):
            if is_coconut_attr(node):
                return Look(getattr(self.look(node.value).value, node.attr), fixed=True)
            enum = sys.modules.get("enum")
            cls = self.look(node.value).value
            if enum is not None and type(cls) in (enum.EnumMeta, getattr(enum, "EnumType", None)) and node.attr in cls.__members__:
                return Look(cls.__members__[node.attr], fixed=True)
            raise Unsure
        elif isinstance(node, ast.Subscript):
            return self.look_subscript(node)
        elif isinstance(node, ast.Call):
            return self.look_call(node)
        elif isinstance(node, ast.IfExp):
            passes, _ = self.truth(node.test)
            if passes is None:
                raise Unsure
            return self.look(node.body if passes else node.orelse)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = self.look(node.left).value, self.look(node.right).value
            if type(left) is not int or type(right) is not int:
                raise Unsure
            return Look(left + right, fixed=True)
        elif isinstance(node, ast.Tuple) and node.elts and not is_constant(node):
            looks = [self.look(elt) for elt in node.elts]
            return Look(tuple(look.value for look in looks), fixed=True, item_places=[look.place for look in looks])
        elif isinstance(node, (ast.Compare, ast.BoolOp)) or isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            passes, fixed = self.truth(node)
            if passes is None:
                raise Unsure
            return Look(passes, fixed=fixed)
        return Look(constant_value(node), fixed=True)

    def look_subscript(self, node):
        """Get a Look for an item or slice."""
        look = self.look(node.value)
        value, place = look.value, look.place
        index = index_of(node)
        cls = type(value)
        if not is_safe_method(cls, "__getitem__") and not isinstance(value, tuple) or isinstance(value, dict):
            raise Unsure
        fixed = look.has_same_items
        if isinstance(index, ast.Slice):
            index = slice(*[None if part is None else self.look(part).value for part in (index.lower, index.upper, index.step)])
            if place is not None and (index.start or index.stop is not None):
                place = place.slice(index, len_of(value))
            part = Look(tuple.__getitem__(value, index) if isinstance(value, tuple) else value[index], place, fixed)
            part.has_same_items = fixed
            return part
        index = self.look(index).value
        if type(index) is not int or not -len_of(value) <= index < len_of(value):
            raise Unsure
        if look.item_places is not None:
            place = look.item_places[index]
        elif place is not None:
            place = place.item(index)
        return Look(tuple.__getitem__(value, index) if isinstance(value, tuple) else value[index], place, fixed)

    def look_call(self, node):
        """Get a Look for a call, which can only be one of those that matching makes and that can be made again without any side effects."""
        name = called_name(node)
        obj, method, args = method_call(node)
        if name in ("len", "tuple_len") and len(node.args) == 1:
            look = self.look(node.args[0])
            return Look(len_of(look.value), fixed=look.has_same_items)
        elif name == "type" and len(node.args) == 1:
            return Look(type(self.look(node.args[0]).value), fixed=True)
        elif name == "isinstance":
            value, cls = [self.look(arg).value for arg in node.args]
            return Look(isinstance_of(value, cls), fixed=True)
        elif name == "sum":
            return Look(sum(self.look(node.args[0]).value), fixed=True)
        elif name == "list" and len(node.args) == 1:
            look = self.look(node.args[0])
            if type(look.value) not in (list, tuple):
                raise Unsure
            return Look(list(look.value), look.place)
        elif name in ("match_data_fields", "match_fields") and len(node.args) == 4:
            look = self.look(node.args[0])
            num_pos = self.look(node.args[3]).value
            if not is_data_type(type(look.value)) or not num_pos == len_of(look.value) == len(type(look.value).__match_args__):
                raise Unsure
            return Look(tuple.__getitem__(look.value, slice(None)), fixed=True)
        elif name == "getattr":
            item = self.look(node.args[0]).value
            attr = constant_value(node.args[1])
            owner = owner_of(type(item), attr)
            if owner is None and is_safe_method(type(item), "__getattribute__") and owner_of(type(item), "__getattr__") is None:
                return Look(object.__getattribute__(item, "__dict__")[attr])
            if type(type.__getattribute__(owner, "__dict__")[attr]).__name__ in ("_tuplegetter", "member_descriptor"):
                return Look(getattr(item, attr), fixed=isinstance(item, tuple))
        elif method is not None:
            args = [self.look(arg).value for arg in args]
            obj_look = self.look(obj)
            if type(obj_look.value) in (type(b""), type("")) and method in ("startswith", "endswith", "find", "rfind"):
                return Look(getattr(obj_look.value, method)(*args), fixed=True)
            if plain_type(obj_look.value) is py_dict and method in ("get", "pop", "copy"):
                return Look(getattr(obj_look.value, method)(*args))
        raise Unsure

    def truth(self, node):
        """Get (whether the given test passes, or None if that isn't sure, whether that can't have changed since)."""
        try:
            if isinstance(node, ast.BoolOp):
                is_and = isinstance(node.op, ast.And)
                results = []
                for value in node.values:
                    passes, fixed = self.truth(value)
                    if passes is not None and passes is not is_and:
                        return passes, fixed
                    results.append((passes, fixed))
                if any(passes is None for passes, _ in results):
                    return None, False
                return is_and, all(fixed for _, fixed in results)
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                passes, fixed = self.truth(node.operand)
                return None if passes is None else not passes, fixed
            elif isinstance(node, ast.Compare):
                return self.truth_of_compare(node)
            elif isinstance(node, ast.Name) and node.id in self.checks:
                value = self.checks[node.id]
                return (None if value is Unsure else bool(value)), True
            look = self.look(node)
            if plain_type(look.value) not in immutable_types + container_types:
                return None, False
            return bool(look.value), look.fixed
        except RuntimeError:  # (including RecursionErrors)
            raise
        except Exception:
            return None, False

    def truth_of_compare(self, node):
        """Get the truth of a comparison."""
        if called_name(getattr(node.left, "value", None)) == "match_items":
            # ('(<variable> := _coconut.match_items(<variable>)) is not None', which always is; see is_sequence_check)
            return True, True
        operands = [node.left] + node.comparators
        if isinstance(node.left, ast.Name) and node.left.id in self.checks:
            value = self.checks[node.left.id]
            return (None if value is Unsure else (value is constant_value(node.comparators[0])) is isinstance(node.ops[0], ast.Is)), True
        looks = [self.look(operand) for operand in operands]
        all_fixed = True
        for op, left, right in zip(node.ops, looks, looks[1:]):
            fixed = left.fixed and right.fixed
            if isinstance(op, (ast.Is, ast.IsNot)):
                passes = (left.value is right.value) is isinstance(op, ast.Is)
            elif isinstance(op, (ast.In, ast.NotIn)):
                if plain_type(right.value) not in container_types:
                    raise Unsure
                if right.value and type(next(iter(right.value))) is type and type(left.value) is type:  # (_coconut_iterable_types)
                    passes = any(left.value is cls for cls in right.value)
                else:
                    (left_parts, _), (right_parts, right_fixed) = compared_parts(left.value), compared_parts(right.value)
                    passes, fixed = left_parts in right_parts, fixed and right_fixed
                passes = passes is isinstance(op, ast.In)
            else:
                if not isinstance(op, (ast.Eq, ast.NotEq)) and not type(left.value) is type(right.value) is int:
                    raise Unsure
                (left_parts, left_fixed), (right_parts, right_fixed) = compared_parts(left.value), compared_parts(right.value)
                passes = compare_ops[type(op)](left_parts, right_parts)
                # (a list is never equal to a number, for example, no matter what's in it)
                types_differ = type(op) is ast.Eq and (plain_type(left.value) in container_types) is not (plain_type(right.value) in container_types)
                fixed = fixed and (types_differ or left_fixed and right_fixed)
            if not passes:
                return False, fixed
            all_fixed = all_fixed and fixed
        return True, all_fixed

    # ASSIGNMENTS:

    def assign(self, stmt):
        """Keep track of the given assignment."""
        target = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
        code = stmt.value
        if not isinstance(target, ast.Name) or code is None or not target.id.startswith("_coconut"):
            return
        name = target.id
        if name == match_to_kwargs_var:
            # (each case of a case def has its own)
            kwargs = self.frame_vars.get(match_to_kwargs_var + "_store")
            if type(kwargs) is not py_dict:
                raise Unsure
            self.env[name] = Look(dict(kwargs), fixed=True)
        elif name in (match_to_args_var, match_to_args_len_var, match_first_arg_var, function_match_error_var, match_to_kwargs_var + "_store"):
            pass
        else:
            look = self.look_assigned(stmt, name, code)
            if look is None:
                self.env.pop(name, None)
            else:
                self.env[name] = look

    def is_set_by(self, stmt, surely_ran=False):
        """Whether the variable that the given statement assigns has the value that it gave it, or None if that isn't certain. surely_ran is
        whether it's already certain that the statement ran for this match."""
        if not self.once and not (surely_ran and self.frame_ended) or not isinstance(stmt, ast.Assign) or not isinstance(stmt.targets[0], ast.Name):
            return None
        name = stmt.targets[0].id
        if name == match_to_kwargs_var:
            # (it has a value either way)
            return None
        assignments = self.assignments.get(name, ())
        if not all(assignment is stmt or any(assignment is other for other in self.didnt_run) for assignment in assignments):
            return None
        return name in self.frame_vars if any(assignment is stmt for assignment in assignments) else None

    def look_assigned(self, stmt, name, code):
        """Get a Look for the given variable that matching just assigned the value of the given code to, or None if there isn't one."""
        place = item_places = max_len = None
        try:
            place, item_places = self.place_of(code)
        except Exception:
            pass
        look = None
        is_set = self.is_set_by(stmt, surely_ran=not self.doubtful)
        # (keyword arguments that have been matched have to get taken out of our copy of them, which already doesn't have them if there
        #  aren't any cases, since it's then what was left of them once the pattern didn't match)
        if match_to_kwargs_var + "_store" in self.frame_vars if match_to_kwargs_var in names_in(code) else not is_set:
            try:
                look = self.look(code)
            except Exception:
                pass
        value = self.frame_vars[name] if is_set else None
        if name in self.items_names and (type(value).__name__ == "map" or type(value) is tuple and not value):
            # (what match_items gives for something else, which has to come from where the variable got it)
            look = self.look(code)
        elif is_set:
            look = Look(value, fixed=True)
        elif look is None:
            return None
        value = look.value
        if callable(item_places):
            item_places = item_places(value)
        if type(value) is tuple:
            max_len = self.taken_len(code)
        look = Look(value, place, look.fixed, code, item_places, max_len)
        if called_name(code) == "list" and not look.has_same_items:
            # (since it's only what it's for itself if that's one already)
            try:
                look.has_same_items = type(self.look(code.args[0]).value) is not list
            except Exception:
                pass
        return look

    def taken_len(self, code):
        """Get how many items the given code takes from an iterable, or None if it takes all of them."""
        for node in ast.walk(code):
            call = called_name(node)
            _, method, args = method_call(node)
            if isinstance(node, ast.IfExp) and called_name(node.orelse) == "islice" and self.truth(node.test)[0]:
                return None
            if call == "islice" or call == "match_take":
                num = node.args[1 if call == "islice" else 2]
            elif method == "take" and len(args) == 3:
                num = args[2]
            else:
                continue
            try:
                num = constant_value(num)
            except Unsure:
                return 0
            return num if type(num) is int else None
        return None

    def place_of(self, code, of_items=False):
        """Get the place of the value of the given code that matching assigns to a variable, and those of its items (or a function that gets
        them from its value), if they aren't that place's items. of_items is whether the value is a list of the items of what's there."""
        name = called_name(code)
        obj, method, args = method_call(code)
        if name in ("list", "iter", "tuple", "islice") or name == "match_take" or method == "take":
            return self.place_of(code.args[1 if name in (None, "match_take") else 0], of_items=True)
        elif name == "getattr":
            return self.place_of(code.args[0])[0].step("." + constant_value(code.args[1])), None
        elif name in ("match_fields", "match_data_fields"):
            item = self.look(code.args[0])
            return item.place, lambda fields: field_places(item, fields)
        elif method in ("get", "pop") and names_in(obj) == [match_to_kwargs_var]:
            return Place(constant_value(args[0])), None
        elif method == "get":
            return self.place_of(obj)[0].step("[" + shown_value(constant_value(args[0]), max_shown_code_len) + "]"), None
        elif isinstance(code, ast.IfExp):
            # (either side is for the same thing, but the one for if it's a keyword argument has its name, and the one for if the class
            #  isn't one with a faster way to get its fields has what they are)
            if called_name(code.orelse) in ("match_fields", "match_data_fields"):
                return self.place_of(code.orelse)
            for node in ast.walk(code.orelse):
                obj, method, args = method_call(node)
                if method == "pop" and names_in(obj) == [match_to_kwargs_var]:
                    return Place(constant_value(args[0])), None
            return self.place_of(code.body, of_items)
        look = self.look(code)
        # (what's at which index of these can't be shown like it can for sequences)
        if of_items and isinstance(look.value, (dict, set, frozenset)):
            raise Unsure
        return look.place, look.item_places

    # CHECKS:

    def evidence(self, stmts):
        """Whether the given statements ran, going by the variables that they set, or None if that doesn't say."""
        for stmt in stmts:
            if not isinstance(stmt, ast.Assign):
                break
            ran = self.is_set_by(stmt)
            if ran is not None:
                return ran
        return None

    def add_failure(self, failure):
        """Add something that didn't match, or None for something that there isn't anything to say about."""
        if failure is not None:
            if failure.value is self.frame_globals.get("_coconut_sentinel", Unsure):
                raise Unsure
            if failure.place is None and failure.message is None:
                failure = None
            else:
                failure.num_passed = self.num_passed
        self.failures.append(failure)

    def check(self, conjuncts, known_failed):
        """Go through the given checks, and add what failed if any of them did. known_failed is whether it's certain that one did.
        Returns whether they passed (or None if that isn't sure)."""
        results = [self.truth(conjunct) for conjunct in conjuncts]
        passed = [passes for passes, _ in results]
        if False in passed:
            failed = passed.index(False)
        else:
            unsure = [i for i, passes in enumerate(passed) if passes is None]
            if not unsure and not known_failed:
                self.num_passed += len(conjuncts)
                self.doubtful = self.doubtful or not all(fixed for _, fixed in results)
                return True
            # (if there's only one that could have failed, then it's the one that did)
            if not known_failed or len(unsure) != 1 or not all(fixed for passes, fixed in results if passes is not None):
                if known_failed:
                    raise Unsure
                return None
            failed = unsure[0]
        self.num_passed += failed
        self.surely_failed = results[failed][1] or known_failed
        try:
            failure = self.describe(conjuncts[failed])
        except RuntimeError:
            raise
        except Exception:
            failure = None
        self.add_failure(failure)
        return False

    def run(self, stmts, after=()):
        """Go through the given statements, given all the ones that come after them until the error was raised."""
        i = 0
        while i < len(stmts):
            stmt = stmts[i]
            after_ind = i + 1
            if get_new_check(stmt) is False:
                while after_ind < len(stmts) and isinstance(stmts[after_ind], ast.If) and is_control(stmts[after_ind].test) and is_alternative(stmts[after_ind]):
                    after_ind += 1
                for j in range(i + 1, len(stmts)):
                    if get_new_check(stmts[j]) is negated:
                        after_ind = j + 1
            if after_ind == i + 1:
                self.step(stmt, tuple(stmts[after_ind:]) + after)
            else:
                self.run_children(stmts[i:after_ind], tuple(stmts[after_ind:]) + after)
            i = after_ind

    def run_children(self, stmts, after):
        """Go through the alternatives of an or pattern or the pattern of a not pattern."""
        self.step(stmts[0], ())
        check_name = stmts[0].targets[0].id
        is_not = get_new_check(stmts[-1]) is negated
        failures, num_passed = self.failures, self.num_passed
        self.failures = []
        if is_not:
            self.not_place = None
            # (what could have failed matters either way)
            self.run(stmts[1:-1], (stmts[-1],))
            self.checks[check_name] = not self.checks[check_name]
            self.failures = [] if self.checks[check_name] else [self.describe_not()]
        else:
            for i, stmt in enumerate(stmts[1:], 2):
                self.num_passed = num_passed
                self.step(stmt, tuple(stmts[i:]) + after)
        if self.checks[check_name]:
            self.failures = failures
            self.num_passed = num_passed + 1
        else:
            self.failures = failures + [self.combined()]

    def step(self, stmt, after):
        """Go through the given statement."""
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            target = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
            new_check = get_new_check(stmt)
            if new_check is negated:
                raise Unsure
            elif new_check is not Unsure:
                self.checks[target.id] = new_check
            else:
                self.assign(stmt)
        elif isinstance(stmt, ast.If):
            self.step_if(stmt, after)
        elif isinstance(stmt, ast.For):
            self.step_search(stmt, after)
        elif type(stmt).__name__ == "Try":
            # (a view pattern, or what remembers what the names that the pattern binds were)
            for sub_stmt in stmt.body:
                if isinstance(sub_stmt, ast.Assign):
                    self.assign_view(sub_stmt)
        elif not isinstance(stmt, (ast.Expr, ast.Pass)):
            raise Unsure

    def describe_not(self):
        """Get what failed if the pattern of a not pattern matched."""
        if self.not_place is None or self.not_place is unknown_place:
            return None
        return Failure(message=(str(self.not_place) + " matches what the 'not' in ", " rules out"))

    def assign_view(self, stmt):
        """Keep track of the result of a view pattern."""
        name = stmt.targets[0].id
        if not temp_var_regex.match(name) or not isinstance(stmt.value, ast.Call):
            return
        func, arg = stmt.value.func, stmt.value.args[0]
        try:
            shown = "the result of " + code_of(func)
        except Unsure:
            shown = "the view pattern's result"
        try:
            place = self.look(arg).place
        except Exception:
            place = None
        if place is not None and not place.is_root():
            shown += " for " + str(place)
        if self.not_place is None:
            # (it's what the function was called with that matched, not its result)
            self.not_place = unknown_place if place is None else place
        if not self.is_set_by(stmt, surely_ran=not self.doubtful):
            return
        self.env[name] = Look(self.frame_vars[name], Place(shown), fixed=True, code=stmt.value)

    def step_if(self, stmt, after):
        """Go through an if statement."""
        if is_default(stmt) or is_items_def(stmt):
            return
        conjuncts = conjuncts_of(stmt.test)
        first_passes, _ = self.truth(conjuncts[0])
        if first_passes is False and is_control(conjuncts[0]):
            self.run(stmt.orelse, after)
        elif is_control(stmt.test):
            self.run(stmt.body if self.truth(stmt.test)[0] else stmt.orelse, after)
        elif is_control(conjuncts[0]):
            # (everything else that these are for doesn't change whether the pattern matches)
            if sets_check_false(stmt.body):
                self.fail_guard(conjuncts[1:], conjuncts[0])
        elif stmt.orelse and sets_check_false(stmt.orelse):
            self.fail_guard(conjuncts, *[sub_stmt.targets[0] for sub_stmt in stmt.orelse if sets_check_false([sub_stmt])])
        else:
            self.step_checks(stmt, conjuncts, after)

    def step_checks(self, stmt, conjuncts, after):
        """Go through an if statement that checks something about what's being matched."""
        ran = self.evidence(stmt.body)
        num_failures = len(self.failures)
        passed = self.check(conjuncts, known_failed=ran is False)
        if passed is None and ran is None and not self.doubtful and only_sets_check(stmt.body) and not any(could_fail_later(later) for later in after):
            passed = self.check(conjuncts, known_failed=True)
        if passed is None:
            if ran is None:
                raise Unsure
            passed = ran
            self.num_passed += len(conjuncts)
        # (something changed since)
        if ran is not None and passed is not ran:
            raise Unsure
        if passed:
            if ran:
                self.doubtful = False
            if self.not_place is None:
                self.not_place = self.first_place(conjuncts)
            self.run(stmt.body, after)
            return
        if self.surely_failed:
            self.didnt_run += run_nodes(stmt.body)
        if stmt.orelse:
            # (the error itself says when it's because of the fields that a data pattern leaves out)
            orelse = stmt.orelse[0]
            if isinstance(orelse, ast.If) and self.truth(orelse.test)[0]:
                del self.failures[num_failures:]
                self.add_failure(None)

    def first_place(self, conjuncts):
        """Get the place of the first thing that the given checks look at, which is unknown_place if it's an item that can't be looked at."""
        for conjunct in conjuncts:
            for node in ast.walk(conjunct):
                if isinstance(node, (ast.Name, ast.Subscript)):
                    try:
                        place = self.look(node).place
                    except Exception:
                        if isinstance(node, ast.Subscript):
                            return unknown_place
                        continue
                    if isinstance(place, Place):
                        return place
        return None

    def step_search(self, stmt, after):
        """Go through a loop that searches for something."""
        if self.doubtful or any(could_fail_later(later) for later in after):
            raise Unsure
        self.add_failure(self.describe_search(stmt))

    def describe_search(self, stmt):
        """Get what to say if the given loop didn't find anything."""
        for node in ast.walk(stmt.iter):
            if isinstance(node, ast.Name) and node.id in self.env:
                look = self.env[node.id]
                break
        else:
            try:
                look = self.look([node for node in ast.walk(stmt.iter) if called_name(node) == "len"][0].args[0])
            except Exception:
                return None
        if not isinstance(look.place, Place):
            return None
        if type(look.value) in (list, tuple):
            needs = self.searched_const(stmt)
            if needs is not None:
                value = self.get_searched(look)
                # ('abc' has 'ab' in it, but not as an item)
                return Failure(look.place, value=value, must="contain " + ("" if isinstance(value, (list, tuple)) else "the item ") + needs)
        return Failure(message=("nothing in " + str(look.place) + " matches what ", " looks for there"))

    def get_searched(self, look):
        """Get the value that the given list has the items of, or Unsure if it might have other ones now."""
        if not makes_list(look.code):
            return Unsure
        try:
            value = self.look(look.code.args[0]).value
        except Exception:
            return Unsure
        if type(value) in (type(b""), type("")):
            return value
        for cls in (list, tuple):
            if isinstance(value, cls):
                items = list(cls.__iter__(value))
                return value if len(items) == len(look.value) and all(item is old for item, old in zip(items, look.value)) else Unsure
        return Unsure

    def searched_const(self, stmt):
        """Get the code for the constant that the given loop looks for, or None if it looks for anything else."""
        if len(stmt.body) < 2 or not isinstance(stmt.body[1], ast.If) or not only_sets_check(stmt.body[1].body):
            return None
        conjuncts = conjuncts_of(stmt.body[1].test)
        if (
            len(conjuncts) != 2 or not isinstance(conjuncts[1], ast.Compare) or not isinstance(conjuncts[1].ops[0], ast.Eq)
            or constant_value(conjuncts[0].comparators[0]) != 1 or not is_constant(conjuncts[1].comparators[0])
        ):
            return None
        return code_of(conjuncts[1].comparators[0])

    # DESCRIPTIONS:

    def fail_guard(self, conjuncts, check_var):
        """Add that a guard failed."""
        # (it's certain that it did if everything before it matched)
        if self.doubtful:
            raise Unsure
        self.add_failure(self.describe_guard(conjuncts))
        self.checks[check_var.id] = False

    def describe_guard(self, conjuncts):
        """Get what to say if the given guard failed."""
        shown_vars = OrderedDict()
        knows_all = True
        for name in (name for conjunct in conjuncts for name in names_in(conjunct)):
            var = set_name_prefix + name
            if var in self.env:
                shown_vars[name] = name + " = " + shown_value(self.env[var].value, max_shown_code_len)
            elif var in self.assignments:
                # (one that's only set once a loop finds something)
                knows_all = False
        message = " matches, but its 'if' guard failed"
        if 0 < len(shown_vars) <= max_shown:
            message += " with " + ", ".join(shown_vars.values()) + ("" if knows_all else ", ...")
        return Failure(message=("", message))

    def describe(self, node):
        """Get a Failure for the given check, which is known to have failed, or None if there isn't anything to say about it."""
        # (what several cases check is '<check or length> if <what has to be true for that to make sense> else <something that fails>'; see
        #  case_prefilters)
        if isinstance(node, ast.Compare):
            operands = [node.left] + node.comparators
            for i, operand in enumerate(operands):
                look = self.env.get(operand.id) if isinstance(operand, ast.Name) else None
                while look is not None and isinstance(look.code, ast.IfExp) and is_constant(look.code.orelse):
                    passes, _ = self.truth(look.code.test)
                    if passes is None and look.value == constant_value(look.code.orelse):
                        raise Unsure
                    elif passes is False:
                        return self.describe(look.code.test)
                    operands[i] = look.code.body
                    look = Look(look.value, code=look.code.body)
            node = ast.Compare(operands[0], node.ops, operands[1:])
        elif isinstance(node, ast.IfExp) and is_constant(node.orelse):
            return self.describe(node.body if self.truth(node.test)[0] else node.test)
        names = names_in(node)
        if match_to_args_len_var in names or match_to_kwargs_var in names:
            return self.describe_args(node)
        if not any(name.startswith(match_var_prefixes) or name == self.root for name in names):
            # (a pattern that never matches, like 'not _', doesn't check anything)
            return self.describe_guard([node]) if names else None
        if isinstance(node, ast.Name) and node.id in self.env and self.env[node.id].code is not None:
            return self.describe(self.env[node.id].code)
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            return self.describe_compare(node, node.ops[0], node.left, node.comparators[0])
        if isinstance(node, ast.Compare):
            low, look, high = constant_value(node.left), self.look(node.comparators[0].args[0]), constant_value(node.comparators[1])
            return Failure(look.place, "from " + str(low) + " to " + num_of(high, noun_of(look.value)), actual=self.has_len(look))
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            return self.describe(node.values[-1])
        if isinstance(node, ast.BoolOp):
            return self.describe(node.values[[self.truth(value)[0] for value in node.values].index(False)])
        if isinstance(node, ast.UnaryOp):
            return self.describe_negated(node.operand)
        name = called_name(node)
        obj, method, args = method_call(node)
        if name == "isinstance":
            return self.describe_isinstance(*node.args)
        if method in ("startswith", "endswith") and len(args) == 1:
            look = self.look(obj)
            return Failure(look.place, value=look.value, must=method[:-len("swith")] + " with " + code_of(args[0]))
        if isinstance(node, ast.Call) and name is None and method is None:
            look = self.look(node.args[0])
            rest = [code_of(arg) for arg in node.args[1:]]
            return Failure(look.place, value=look.value, must="satisfy `" + code_of(node.func) + "`" + "".join(" " + arg for arg in rest))
        return None

    def describe_compare(self, node, op, left, right):
        """Describe a comparison."""
        if isinstance(left, ast.Name) and called_name(self.look(left).code) == "tuple_len":
            left = self.look(left).code
        if called_name(left) in ("len", "tuple_len"):
            look, num = self.look(left.args[0]), constant_value(right)
            if isinstance(look.place, ArgsPlace):
                return Failure(Place("the call"), needed_num(op, look.place.start + num), actual="has " + num_of(look.place.num_args, "positional argument"))
            if num == 0:
                needs = needs_empty
            else:
                needs = needed_num(op, num) if len_of(look.value) else num_of(needed_num(op, num), noun_of(look.value))
            return Failure(look.place, needs, actual=self.has_len(look))
        elif isinstance(op, ast.Eq):
            look = self.look(left)
            if is_match_var(right):
                right_look = self.look(right)
                if isinstance(left, ast.Name) and left.id.startswith(set_name_prefix):
                    name = code_of(left)
                    # (a parameter can have the name of something that was bound by what's before it, as in 'def f([n, *_], n)')
                    if str(right_look.place) == name:
                        name = "the " + name + " before it"
                    return Failure(right_look.place, "the same as " + name + which_is(look.value, right_look.value), value=right_look.value)
                needs = shown_value(right_look.value)
            else:
                needs = code_of(right)
            if look.place is None:
                return None
            is_literal = is_constant(right) or isinstance(right, ast.Attribute)
            if not is_literal and not is_match_var(right):
                try:
                    needs += which_is(self.look(right).value, look.value)
                except Exception:
                    pass
            return Failure(look.place, needs, look.value, is_obvious=look.place.is_root() and is_literal)
        elif isinstance(op, ast.Is) and is_constant(right):
            look = self.look(left)
            return Failure(look.place, code_of(right), value=look.value, is_obvious=look.place.is_root())
        elif isinstance(op, ast.IsNot) or is_sentinel(right):
            if is_constant(right) and called_name(self.look(left).code) not in ("match_fields", "match_data_fields"):
                look = self.look(left)
                return None if look.place is None else Failure(look.place, "something other than " + code_of(right), look.value, is_obvious=look.place.is_root())
            return self.describe_missing(left)
        elif isinstance(op, ast.In):
            if names_in(left) and is_match_var(left):
                look = self.look(left)
                return Failure(look.place, "something in " + code_of(right), look.value, is_obvious=look.place.is_root() and is_constant(right))
            look = self.look(right)
            return Failure(look.place, value=look.value, must="contain " + code_of(left))
        elif isinstance(op, ast.NotEq) and isinstance(left, ast.Name):
            found = self.env[left.id].code
            obj, method, args = method_call(found)
            if method == "find":
                look = self.look(obj)
                if len(args) > 1:
                    start = self.look(args[1]).value
                    look = Look(look.value[start:], look.place.slice(slice(start, None), len(look.value)))
                return Failure(look.place, value=look.value, must="contain " + code_of(args[0]))
        return None

    def describe_missing(self, var):
        """Describe something that wasn't there."""
        look = self.env[var.id]
        code = look.code
        name = called_name(code)
        obj, method, args = method_call(code)
        if name == "getattr":
            place = self.place_of(code.args[0])[0]
            return None if place is None else Failure(message=(str(place) + " has no attribute '" + constant_value(code.args[1]) + "', which ", " needs"))
        elif method == "get" and names_in(obj) != [match_to_kwargs_var]:
            place = self.place_of(obj)[0]
            return None if place is None else Failure(message=(str(place) + " has no key " + shown_value(constant_value(args[0]), max_shown_code_len) + ", which ", " needs"))
        elif any(match_to_kwargs_var in names_in(node) for node in ast.walk(code)) and isinstance(look.place, Place):
            return Failure(message=("no argument was given for " + look.place.root + ", which ", " needs"))
        elif isinstance(code, ast.Call) and name is None and method is None:
            # (a view pattern whose function raised a MatchError)
            return None if look.place is None else Failure(message=(str(look.place).replace("the result of ", "", 1) + " raised a MatchError, so ", " doesn't match"))
        for node in ast.walk(code):
            if called_name(node) in ("match_fields", "match_data_fields"):
                item = self.look(node.args[0])
                num_pos = constant_value(node.args[3])
                if is_data_type(type(item.value)) and len_of(item.value) < num_pos:
                    return Failure(item.place, num_of(num_pos, "field"), actual="has " + num_of(len_of(item.value), "field"))
                return None
        return None

    def describe_isinstance(self, item, cls):
        """Describe something that isn't an instance of what it has to be."""
        look = self.look(item)
        # (what might not be a class could be a type alias)
        if isinstance(cls, ast.IfExp):
            cls = cls.body
        if called_name(cls) == "checkable":
            cls = cls.args[0]
        cls_name = code_of(cls)
        if is_coconut_attr(cls) and cls_name in needed_types:
            needs = needed_types[cls_name]
        else:
            needs = with_article(cls_name)
            if cls_name.split(".")[-1] == type.__getattribute__(type(look.value), "__name__"):
                needs = "an instance of a different class called " + cls_name
        return Failure(look.place, needs, value=look.value, says_type=True)

    def describe_negated(self, node):
        """Describe something that matched when it wasn't supposed to."""
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            op, left, right = node.ops[0], node.left, node.comparators[0]
            if isinstance(op, (ast.Eq, ast.Is)) and is_constant(right) and not is_sentinel(right):
                look = self.look(left)
                if look.place is not None:
                    return Failure(look.place, "something other than " + code_of(right), look.value, is_obvious=look.place.is_root())
            return None
        if called_name(node) == "isinstance":
            look = self.look(node.args[0])
            return Failure(look.place, "something that isn't " + with_article(code_of(node.args[1])), value=look.value, says_type=True) if look.place is not None else None
        self.not_place = self.first_place([node])
        return self.describe_not()

    def describe_args(self, node):
        """Describe what's wrong with how many arguments there are."""
        num_args = self.look(ast.Name(match_to_args_len_var, ast.Load())).value
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            node = node.values[-1]
        for check in conjuncts_of(node):
            if self.truth(check)[0] is not False:
                continue
            if isinstance(check, ast.UnaryOp) and names_in(check) == [match_to_kwargs_var]:
                # (which the error already says)
                kwargs = self.look(check.operand).value
                return Failure(message=("the call has the keyword argument" + ("s " if len(kwargs) > 1 else " ") + ", ".join(sorted(kwargs)) + ", but ", " doesn't"), is_obvious=True)
            if set(names_in(check)) == set([match_to_args_len_var]):
                if len(check.ops) > 1:
                    low, high = constant_value(check.left), constant_value(check.comparators[1])
                    limit = ("at least", low) if num_args < low else ("at most", high)
                    needs = limit[0] + " " + str(limit[1])
                else:
                    num = constant_value(check.comparators[0])
                    limit = ("at least" if num_args < num else "at most", num)
                    needs = needed_num(check.ops[0], num)
                failure = Failure(Place("the call"), needs, actual="has " + num_of(num_args, "positional argument"))
                failure.limit = limit
                return failure
            names = [constant_value(sub_node.left) for sub_node in ast.walk(check) if isinstance(sub_node, ast.Compare) and isinstance(sub_node.ops[0], ast.In)]
            kwargs = self.look(ast.Name(match_to_kwargs_var, ast.Load())).value
            index = [constant_value(sub_node.comparators[0]) for sub_node in ast.walk(check) if isinstance(sub_node, ast.Compare) and isinstance(sub_node.ops[0], ast.Gt)]
            if names and index:
                num_given = (num_args > index[0]) + sum(name in kwargs for name in names)
                if num_given == 0:
                    return Failure(message=("no argument was given for " + names[0] + ", which ", " needs"))
                if num_given > 1:
                    return Failure(message=("more than one argument was given for " + names[0] + ", which ", " can't have"))
            return None
        return None

    def has_len(self, look):
        """Say how long something is."""
        length, noun = len_of(look.value), noun_of(look.value)
        if look.max_len is not None and length >= look.max_len:
            # (it's one more than the pattern has)
            return "has more than " + num_of(length - 1, noun)
        return "has " + num_of(length, noun) if length else "is empty"

    # EXPLANATION:

    def set_up(self):
        """Look at what's being matched, and return the statements that match it, up to the one that raised the error."""
        call = self.raise_stmt.exc
        if constant_value(call.args[0]) != self.exc.pattern:
            raise Unsure
        self.root = root = call.args[1].id
        if self.frame_vars.get(root, Unsure) is not self.exc.value:
            raise Unsure
        self.is_func = root == match_to_args_var
        if self.is_func:
            self.env[root] = Look(self.exc.value, ArgsPlace(len(self.exc.value)), fixed=True)
            self.env[match_to_args_len_var] = Look(len(self.exc.value), fixed=True)
            kwargs = self.frame_vars.get(match_to_kwargs_var)
            if type(kwargs) is py_dict:
                self.env[match_to_kwargs_var] = Look(dict(kwargs), fixed=True)
        else:
            self.env[root] = Look(self.exc.value, Place("the value", True), fixed=True)

        # find the block that the match is in, and the statement of it that raised the error
        last = self.raise_stmt
        block = get_block(self.parents[0], last)
        if isinstance(self.parents[0], ast.If) and is_raise_stmts(block):
            last = self.parents[0]
            block = get_block(self.parents[1], last)
        before = block[:block.index(last)]
        check_names = [name for name in names_in(last.test) if check_var_regex.match(name)] if isinstance(last, ast.If) else []
        for i in range(len(before) - 1, -1, -1):
            stmt = before[i]
            if self.is_func:
                is_start = isinstance(stmt, ast.Assign) and "_coconut_get_function_match_error" in names_in(stmt.value)
            else:
                is_start = get_new_check(stmt) is False and (not check_names or names_in(stmt)[0] in check_names)
            if is_start:
                return before[i:], last
        raise Unsure

    def explain(self):
        """Get the lines of the explanation."""
        stmts, last = self.set_up()
        if isinstance(last, ast.If) and not any(check_var_regex.match(name) for name in names_in(last.test)):
            # (everything before this passed)
            self.run_passed(stmts)
            test = last.test
            if isinstance(test, ast.UnaryOp):
                conjuncts = conjuncts_of(test.operand)
            elif isinstance(test, ast.Compare) and isinstance(test.ops[0], ast.Is):
                conjuncts = [ast.Compare(test.left, [ast.IsNot()], test.comparators)]
            else:
                conjuncts = [ast.UnaryOp(ast.Not(), test)]
            self.check(conjuncts, known_failed=True)
            return self.show_failures()
        if any(isinstance(stmt, ast.If) and is_raise_stmts(stmt.body) for stmt in stmts):
            # (everything before the children that this comes after passed)
            start = max(i for i, stmt in enumerate(stmts) if get_new_check(stmt) is False)
            self.run_passed(stmts[:start])
            self.run(stmts[start:])
        else:
            return self.show_cases(self.run_cases(stmts, names_in(last.test if isinstance(last, ast.If) else stmts[0])[0]))
        if any(self.checks.values()):
            raise Unsure
        return self.show_failures()

    def run_passed(self, stmts):
        """Go through statements that are known to have matched."""
        for stmt in stmts:
            if isinstance(stmt, ast.If) and is_raise_stmts(stmt.body):
                self.run_passed(stmt.orelse)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign)) or type(stmt).__name__ == "Try":
                self.step(stmt, ())
        self.doubtful = False

    def run_cases(self, stmts, check_name):
        """Go through the code for all the cases, which set the variable with the given name if they match, and return
        [(what failed, or None if that isn't certain, its line), ...]."""
        starts = [
            i for i, stmt in enumerate(stmts)
            if isinstance(stmt, ast.If) and is_case_start(stmt) and names_in(stmt.test) == [check_name] and any(get_new_check(node) is True for node in run_nodes(stmt.body))
        ]
        if self.is_func and not starts:
            raise Unsure
        if not self.is_func:
            # (the first case of a match expression doesn't have an if around it, and neither does the pattern if there aren't any cases)
            starts.insert(0, 1)
        self.run(stmts[:starts[0]])
        self.checks[check_name] = False
        cases = []
        # (the first time finds which statements didn't run, which can say which of the others did)
        for _ in range(2):
            del cases[:]
            for start, end in zip(starts, starts[1:] + [len(stmts)]):
                self.checks[check_name] = False
                self.failures = []
                self.num_passed = 0
                self.doubtful = False
                self.not_place = None
                try:
                    self.run(stmts[start:end])
                    if self.checks[check_name]:
                        raise Unsure
                    failure = self.combined()
                except RuntimeError:
                    raise
                except Exception:
                    failure = None
                cases.append((failure, stmts[start].lineno))
        return cases

    def combined(self):
        """Get one failure for all of the ones found (which are those of the alternatives of an or pattern, if there's more than one),
        or None if there isn't anything to say."""
        failures = self.failures
        if not failures:
            raise Unsure
        known = [failure for failure in failures if failure is not None]
        if len(failures) == 1 or not known:
            return failures[0]
        if can_combine(failures):
            combined = combine(failures)
        else:
            before, after = max(known, key=lambda failure: failure.num_passed).get_message()
            combined = Failure(message=(before + ("" if before.endswith(closest_alternative) else closest_alternative), after))
        combined.num_passed = max(failure.num_passed for failure in known)
        return combined

    def show_failures(self, shows_pattern=True):
        """Get the lines that explain a pattern that failed because of the failures found. shows_pattern is whether the error shows it."""
        failure = self.combined()
        if failure is None or failure.is_obvious and shows_pattern:
            return []
        return [failure.show("the pattern")]

    def show_cases(self, cases):
        """Get the lines that explain why none of the given cases (see run_cases) matched."""
        failures = [failure for failure, _ in cases]
        if can_combine(failures):
            return [combine(failures).show("the cases", "need")]
        if len(failures) == 1:
            self.failures = failures
            return self.show_failures(shows_pattern=not self.is_func and not self.root.startswith("_coconut_case_"))
        # (cases that have something wrong with the same thing go together)
        groups = []
        for i, failure in enumerate(failures):
            for group in groups if failure is not None else ():
                if can_combine([failures[group[0]], failure]):
                    group.append(i)
                    break
            else:
                groups += [[i]] if failure is not None else []
        if len(groups) > max_shown:
            # (the one that got the furthest)
            groups = [[max((i for group in groups for i in group), key=lambda i: failures[i].num_passed)]]
        lines = []
        for group in groups:
            if len(group) > 1:
                shown = [str(i + 1) for i in group]
                lines.append(combine([failures[i] for i in group]).show("cases " + ", ".join(shown[:-1]) + " and " + shown[-1], "need"))
                continue
            line = self.parsed.get_source_line(cases[group[0]][1])
            lines.append(failures[group[0]].show("case " + str(group[0] + 1) + ("" if line is None else " (line " + str(line) + ")")))
        return lines


def is_constant(node):
    """Whether the given expression is a literal."""
    try:
        constant_value(node)
    except Unsure:
        return False
    return True


def is_sentinel(node):
    """Whether the given expression is what's used for something that isn't there."""
    return isinstance(node, (ast.Name, ast.Attribute)) and names_in(node)[0] in ("_coconut_sentinel", "_coconut")


def is_default(stmt):
    """Whether the given statement gives an argument its default if there wasn't one given for it."""
    if not isinstance(stmt, ast.If) or not isinstance(stmt.body[0], ast.Assign):
        return False
    test = conjuncts_of(stmt.test)[-1]
    return isinstance(test, ast.Compare) and isinstance(test.ops[0], ast.Is) and is_sentinel(test.comparators[0]) and names_in(test.left) == names_in(stmt.body[0].targets[0])


def is_items_def(stmt):
    """Whether the given statement replaces something that a sequence pattern matches with what match_items gives for it."""
    return isinstance(stmt, ast.If) and isinstance(stmt.body[0], ast.Assign) and called_name(stmt.body[0].value) == "match_items"


def is_match_var(node):
    """Whether the given expression is a variable that matching uses, or a part of one."""
    while isinstance(node, ast.Subscript):
        node = node.value
    return isinstance(node, ast.Name) and node.id.startswith("_coconut_")


def is_control(node):
    """Whether the given test just decides what to check next."""
    names = names_in(node)
    return bool(names) and all(name == "TYPE_CHECKING" or check_var_regex.match(name) for name in names)


def is_negated(node, name):
    """Whether the given expression is just not the given variable."""
    return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.Name) and node.operand.id == name


class ShortcutRemover(ast.NodeTransformer):
    """Turns what matching only does to be faster back into what would do the same without that."""

    def visit_IfExp(self, node):
        """Turn '<call> if TYPE_CHECKING or <another variable with its result> is not <item> else <item>' (see share_data_fields), and the same
        for if something's already a list (see TakeLook), into just the call."""
        self.generic_visit(node)
        test = node.test
        if (
            isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or) and is_type_checking(test.values[0])
            and isinstance(test.values[1], ast.Compare) and isinstance(test.values[1].ops[0], ast.IsNot)
        ):
            left, right = test.values[1].left, test.values[1].comparators[0]
            if called_name(node.body) == "match_fields" and is_match_var(left) and ast.dump(right) == ast.dump(node.orelse):
                return node.body
            if called_name(left) == "type" and is_coconut_attr(right) and right.attr == "list" and ast.dump(left.args[0]) == ast.dump(node.orelse):
                node.body._coconut_can_be_arg = True
                return node.body
        return node

    def visit_BoolOp(self, node):
        """Turn '(not TYPE_CHECKING or <check>)' (see Matcher.skip_check) and '(not TYPE_CHECKING and <variable> is <item> or <check>)' (see
        share_data_fields) into just the check."""
        self.generic_visit(node)
        if isinstance(node.op, ast.Or) and len(node.values) == 2:
            first, check = node.values
            if is_not_type_checking(first):
                return check
            if (
                isinstance(first, ast.BoolOp) and isinstance(first.op, ast.And) and is_not_type_checking(first.values[0])
                and isinstance(first.values[1], ast.Compare) and isinstance(first.values[1].ops[0], ast.Is) and is_match_var(first.values[1].left)
            ):
                return check
        return node

    def visit_Subscript(self, node):
        """Turn '(not TYPE_CHECKING and (<class>,) or <what MyPy sees>)[0]' (see Matcher.add_data_isinstance_check) into just the class."""
        self.generic_visit(node)
        if isinstance(node.value, ast.BoolOp) and isinstance(node.value.op, ast.Or):
            runtime = node.value.values[0]
            if (
                isinstance(runtime, ast.BoolOp) and isinstance(runtime.op, ast.And) and is_not_type_checking(runtime.values[0])
                and isinstance(runtime.values[1], ast.Tuple) and len(runtime.values[1].elts) == 1
            ):
                return runtime.values[1].elts[0]
        return node

    def visit_If(self, node):
        """Leave out what sets the variables from share_data_fields to _coconut_sentinel."""
        self.generic_visit(node)
        if is_not_type_checking(node.test) and all(
            isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Name) and stmt.value.id == "_coconut_sentinel"
            and all(isinstance(target, ast.Name) and target.id.startswith("_coconut_") for target in stmt.targets)
            for stmt in node.body
        ):
            return ast.copy_location(ast.Pass(), node)
        for stmts in (node.body, node.orelse):
            # (and what checks the facts for later cases again after a guard fails; see case_prefilters)
            if (
                len(stmts) > 1 and isinstance(stmts[-1], ast.If) and is_not_type_checking(stmts[-1].test)
                and isinstance(stmts[-2], ast.Assign) and is_constant(stmts[-2].value) and sets_check_false([stmts[-2]])
            ):
                del stmts[-1]
        return node


def is_type_checking(node):
    """Whether the given expression is just TYPE_CHECKING."""
    return isinstance(node, ast.Name) and node.id == "TYPE_CHECKING"


def is_not_type_checking(node):
    """Whether the given expression is just not TYPE_CHECKING."""
    return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and is_type_checking(node.operand)


def unminify(scope):
    """Give the match variables in the given scope the names that they have without --minify, and get {their old name: their new one}."""
    checks = set()
    others = set()
    for node in run_nodes(scope.body):
        if isinstance(node, ast.If):
            test = conjuncts_of(node.test)[0]
            if isinstance(test, ast.UnaryOp):
                test = test.operand
            elif isinstance(test, ast.Compare):
                test = test.left
            checks.update([test.id] if isinstance(test, ast.Name) else [])
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.targets[0] if isinstance(node, ast.Assign) else node.target
            if isinstance(target, ast.Name) and not (is_constant(node.value) and type(constant_value(node.value)) is bool) and not is_negated(node.value, target.id):
                others.add(target.id)

    new_names = {}
    to_rename = list(scope.body)
    while to_rename:
        node = to_rename.pop()
        # (these have variables of their own)
        if type(node).__name__ in scope_kinds:
            continue
        if isinstance(node, ast.Name) and node.id.startswith(minified_var_prefix):
            kind = "check" if node.id in checks and node.id not in others else "temp"
            new_names[node.id] = "_coconut_match_" + kind + "_" + node.id[len(minified_var_prefix):]
            node.id = new_names[node.id]
        to_rename += ast.iter_child_nodes(node)
    return new_names


negated = "negated"


def get_new_check(stmt):
    """Get what the given statement sets the variable that says whether the pattern has matched so far to, or Unsure if it doesn't."""
    if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
        target = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
        if isinstance(target, ast.Name) and check_var_regex.match(target.id):
            return negated if isinstance(stmt.value, ast.UnaryOp) else constant_value(stmt.value)
    return Unsure


def is_case_start(stmt):
    """Whether the given if statement is only for if none of the cases before it matched."""
    test = stmt.test
    if isinstance(test, ast.UnaryOp):
        return isinstance(test.operand, ast.Name) and check_var_regex.match(test.operand.id) is not None
    return isinstance(test, ast.Compare) and is_control(test) and isinstance(test.ops[0], ast.Is) and constant_value(test.comparators[0]) is False


def is_alternative(stmt):
    """Whether the given if statement is only for if none of the alternatives of the same or pattern before it matched."""
    test = conjuncts_of(stmt.test)[0]
    return isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Name)


def sets_check_false(stmts):
    """Whether the given statements say that the pattern didn't match after all."""
    return any(get_new_check(stmt) is False for stmt in stmts)


def only_sets_check(stmts):
    """Whether all that the given statements do is say that the pattern matched."""
    return len(stmts) == 1 and get_new_check(stmts[0]) is True


def could_fail_later(stmt):
    """Whether the given statement could make a pattern that's matched so far not match."""
    if not isinstance(stmt, ast.If) or is_case_start(stmt):
        return False
    return any(sets_check_false([node]) for node in ast.walk(stmt) if isinstance(node, ast.Assign))


def get_block(parent, stmt):
    """Get which of the lists of statements in the given one the given statement is in."""
    for _, block in ast.iter_fields(parent):
        if isinstance(block, list) and any(sub_stmt is stmt for sub_stmt in block):
            return block
    raise Unsure


def run_nodes(stmts):
    """Get everything in the given statements other than what's in other functions or classes or what's only there for type checkers."""
    nodes = []
    to_check = list(stmts)
    while to_check:
        node = to_check.pop()
        nodes.append(node)
        # (nor what a view pattern sets if its function raises a MatchError, since its variable says if it did)
        if isinstance(node, ast.ExceptHandler):
            continue
        if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            to_check += node.orelse
        elif not hasattr(node, "name") or not hasattr(node, "body"):
            to_check += ast.iter_child_nodes(node)
    return nodes


def count_bindings(scope, name):
    """Get how many times the given scope could bind the given name, where anything in a loop counts more than once."""
    num_bindings = 0
    to_check = [(stmt, 1) for stmt in scope.body]
    args = getattr(scope, "args", None)
    if args is not None:
        all_args = args.args + getattr(args, "posonlyargs", []) + args.kwonlyargs + [args.vararg, args.kwarg]
        num_bindings += sum(arg is not None and getattr(arg, "arg", arg) == name for arg in all_args)
    while to_check:
        node, num = to_check.pop()
        kind = type(node).__name__
        if kind in ("FunctionDef", "AsyncFunctionDef", "ClassDef"):
            num_bindings += num * (node.name == name)
            continue
        elif kind == "If" and names_in(node.test) == ["TYPE_CHECKING"] and isinstance(node.test, ast.Name):
            to_check += [(stmt, num) for stmt in node.orelse]
            continue
        elif kind in ("For", "AsyncFor", "While"):
            num = 2
        elif kind == "Name":
            num_bindings += num * (node.id == name and not isinstance(node.ctx, ast.Load))
        elif kind == "alias":
            num_bindings += num * ((node.asname or node.name.split(".")[0]) in (name, "*"))
        elif getattr(node, "name", None) == name or getattr(node, "rest", None) == name:
            num_bindings += num
        to_check += [(child, num) for child in ast.iter_child_nodes(node)]
    return num_bindings


def len_of(value):
    """Get the length of the given value, without running the user's code, or raise Unsure."""
    if isinstance(value, tuple):
        return tuple.__len__(value)
    if not is_safe_method(type(value), "__len__"):
        raise Unsure
    return len(value)


def noun_of(value):
    """Get what the given value has as many of as its length."""
    return "key" if isinstance(value, dict) else "character" if isinstance(value, (type(b""), type(""))) else "item"


def field_places(item, fields):
    """Get the places of the given fields that a class or data pattern matches of the given item."""
    if not isinstance(fields, tuple) or item.place is None:
        return None
    match_args = getattr(type(item.value), "__match_args__", None)
    if match_args is None or type(match_args) is not tuple:
        match_args = ()
        if len_of(fields) == 1 and tuple.__getitem__(fields, 0) is item.value:
            return [item.place]
    return [item.place.step("." + match_args[i]) if i < len(match_args) else item.place.item(i) for i in range(len_of(fields))]


def isinstance_of(value, cls):
    """Get isinstance(value, cls), without running the user's code, or raise Unsure."""
    if type(cls) is tuple:
        return any([isinstance_of(value, sub_cls) for sub_cls in cls])
    if not isinstance(cls, type) or not is_safe_method(type(cls), "__instancecheck__") or not is_safe_method(type(value), "__class__"):
        raise Unsure
    hook = owner_of(cls, "__subclasshook__")
    if hook is not object and type.__getattribute__(hook, "__module__") not in safe_modules:
        hook_func = type.__getattribute__(hook, "__dict__")["__subclasshook__"].__func__
        if hook_func.__name__ != "_coconut_shared_builtin_subclasshook":
            raise Unsure
    return isinstance(value, cls)


def needed_num(op, num):
    """Get what a comparison with the given number needs."""
    return {ast.Eq: "", ast.GtE: "at least ", ast.LtE: "at most "}[type(op)] + str(num)


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


def is_being_handled(exc):
    """Whether the given exception, or one that was raised while handling it, is being handled."""
    handled = sys.exc_info()[1]
    seen = []
    while handled is not None and len(seen) < 100 and not any(handled is other for other in seen):
        if handled is exc:
            return True
        seen.append(handled)
        handled = getattr(handled, "__context__", None)
    return False


def is_running_code_of(namespace):
    """Whether any code with the given global variables is running in this thread."""
    frame = sys._getframe()
    while frame is not None:
        if frame.f_globals is namespace:
            return True
        frame = frame.f_back
    return False


class ParsedCode(object):
    """The parsed compiled code of a file, or, if source is given, of code run with the line numbers of that Coconut source. This is kept for
    the next error, which could be in another thread, so once it's made, it never changes (other than what num_bindings remembers), and it
    never has anything from an error, such as its frame, in it."""

    def __init__(self, filename, lines, compiled_code, source):
        self.filename = filename
        self.lines = lines
        self.compiled_code = compiled_code
        self.source = source
        section = compiled_code_section_regex.search(compiled_code)
        if section is not None:
            # (parsing the header would be slow)
            compiled_code = "\n" * compiled_code.count("\n", 0, section.start()) + compiled_code[section.start():]
        if len(compiled_code) > max_parsed_len:
            raise Unsure
        self.parsed_len = len(compiled_code)
        self.tree = ast.parse(compiled_code.encode("utf-8"))
        # every name that anything says is global or nonlocal
        self.declared_names = frozenset(
            name for declaration in declaration_regex.findall(compiled_code) for name in word_regex.findall(declaration)
        )
        # the scopes in minified code -> what each one's match variables are called without --minify
        self.new_names = None
        if minified_var_prefix in compiled_code:
            self.new_names = dict((node, unminify(node)) for node in ast.walk(self.tree) if type(node).__name__ in scope_kinds)
        ShortcutRemover().visit(self.tree)
        # (scope, name) -> what count_bindings gives for them
        self.num_bindings = {}
        self.get_line = None
        if source is not None:
            from coconut.debugger import get_source_line_finder
            self.get_line = get_source_line_finder(compiled_code, source)

    def is_for(self, filename, lines, compiled_code, source):
        """Whether this is what the given code parses to. (linecache makes a new list of the lines whenever it reads a file again.)"""
        if self.filename != filename or self.source != source:
            return False
        if compiled_code is None:
            return self.lines is lines or self.compiled_code == "".join(lines)
        # (running the same cell again gives its variables other names)
        return self.compiled_code == compiled_code

    def get_source_line(self, ln):
        """Get the line of the Coconut source that the given line of the compiled code is from, or None if that isn't known."""
        if self.get_line is not None:
            return self.get_line(ln)
        source_info = get_coconut_source_line(self.filename, ln)
        return None if source_info is None else source_info[1]

    def count_bindings(self, scope, name):
        """Version of count_bindings that remembers what it's counted."""
        if (scope, name) not in self.num_bindings:
            self.num_bindings[scope, name] = count_bindings(scope, name)
        return self.num_bindings[scope, name]


# the last ParsedCodes that were used, with the last one last
kept_code = ()


def parse_compiled(filename, compiled_code=None, source=None):
    """Get a ParsedCode for the given compiled code, or for what's now in the given file if there isn't any given."""
    global kept_code
    lines = linecache.getlines(filename) if compiled_code is None else None
    # (each of these replaces the tuple rather than changing it, since other threads could be using it)
    kept = list(kept_code)
    parsed = next((parsed for parsed in kept if parsed.is_for(filename, lines, compiled_code, source)), None)
    if parsed is None:
        parsed = ParsedCode(filename, lines, "".join(lines) if compiled_code is None else compiled_code, source)
    # (there's no use for what was in a file before it changed)
    kept = [other for other in kept if other is not parsed and not (source is None and other.source is None and other.filename == filename)]
    kept = kept[-(max_kept_files - 1):] + [parsed]
    while len(kept) > 1 and sum(other.parsed_len for other in kept) > max_kept_len:
        del kept[0]
    kept_code = tuple(kept)
    return parsed


def find_raise(tree, lineno):
    """Get the statement on the given line that raises a MatchError, and what it's in, starting with the innermost."""
    parents = []
    node = tree
    while not isinstance(node, ast.Raise):
        parents.insert(0, node)
        children = [
            child for _, block in ast.iter_fields(node) if isinstance(block, list)
            for child in block if isinstance(child, (ast.stmt, ast.ExceptHandler)) and child.lineno <= lineno
        ]
        if not children:
            raise Unsure
        node = max(children, key=lambda child: (child.lineno, child.col_offset))
    if node.lineno != lineno:
        raise Unsure
    return node, parents


def find_remapped_raise(tree, get_source_line, exc, code, lineno, last_instruction):
    """Version of find_raise for when lineno is a line of the Coconut source, which can have more than one of them on it, that finds the
    one that the given instruction of the given code is for."""
    scopes = {}
    in_handlers = []
    found = []
    to_visit = [(tree, [])]
    while to_visit:
        node, parents = to_visit.pop()
        scope = next((parent for parent in parents if type(parent).__name__ in scope_kinds), node)
        if isinstance(node, (ast.Raise, ast.Assert)):
            is_match = isinstance(node, ast.Raise) and called_name(node.exc) in ("MatchError", "FunctionMatchError")
            scopes.setdefault(scope, []).append((get_source_line(node.lineno) if is_match else None, node))
            if any(isinstance(parent, ast.ExceptHandler) for parent in parents[:parents.index(scope)]):
                in_handlers.append(node)
            if is_match and scopes[scope][-1][0] == lineno and constant_value(node.exc.args[0]) == exc.pattern:
                found.append((node, parents, scope))
        children = [child for child in ast.iter_child_nodes(node) if isinstance(child, (ast.stmt, ast.ExceptHandler)) or hasattr(child, "body")]
        to_visit += [(child, [node] + parents) for child in reversed(children)]

    # (the same source can have been compiled more than once, with different names, and Jupyter compiles each statement of a cell separately)
    code_names = code.co_varnames + code.co_cellvars + code.co_names
    found = [
        (node, parents, scope) for node, parents, scope in found if set(
            name.id for name in (ast.walk(node) if scope is tree else run_nodes(scope.body))
            if isinstance(name, ast.Name) and (scope is tree or isinstance(name.ctx, ast.Store)) and name.id.startswith("_coconut")
        ).issubset(code_names)
    ]
    if len(found) > 1 and all(scope is found[0][-1] for _, _, scope in found):
        # each of them is an instruction of its own, in the same order, as long as there are the same ones
        raises = []
        line = None
        lines = dict(dis.findlinestarts(code))
        for instruction in dis.get_instructions(code):
            line = lines.get(instruction.offset, line)
            if instruction.opname == "RAISE_VARARGS":
                raises.append((instruction.offset, line))
        expected = scopes[found[0][-1]]
        if CPYTHON and sys.version_info >= (3, 12):
            # (it puts exception handlers at the end)
            expected.sort(key=lambda line_and_node: line_and_node[1] in in_handlers)
        if len(raises) != len(expected) or any(source_line not in (None, line) for (source_line, _), (_, line) in zip(expected, raises)):
            raise Unsure
        found = [
            (node, parents, scope) for node, parents, scope in found
            for (_, expected_node), (offset, _) in zip(expected, raises) if node is expected_node and offset == last_instruction
        ]
    if len(found) != 1:
        raise Unsure
    return found[0][:2]


def get_explanation(exc):
    """Get the lines that explain the given MatchError (see coconut.tracebacks.explain_match_error)."""
    exc_tb = getattr(exc, "__traceback__", None)
    if exc_tb is None:
        return []
    while exc_tb.tb_next is not None:
        exc_tb = exc_tb.tb_next
    frame, lineno = exc_tb.tb_frame, exc_tb.tb_lineno
    filename = frame.f_code.co_filename
    versions = remapped_code.get(filename, ())
    if lineno is None or not versions and not raise_match_error_regex.match(getline(filename, lineno)):
        return []

    # (each match has its own variables, so they're still what they were when the error was raised as long as the same code hasn't run again
    #  with them, which it can only have in a loop, which Explainer looks for, or if they're global variables)
    if frame.f_locals is frame.f_globals and not is_being_handled(exc) and is_running_code_of(frame.f_globals):
        return []

    frame_ended = frame.f_lasti == exc_tb.tb_lasti
    if not versions:
        parsed = parse_compiled(filename)
        raise_stmt, parents = find_raise(parsed.tree, lineno)
        return Explainer(exc, frame, parsed, raise_stmt, parents, frame_ended).explain()
    explanations = []
    for compiled_code, source in reversed(versions):
        parsed = parse_compiled(filename, compiled_code, source)
        try:
            raise_stmt, parents = find_remapped_raise(parsed.tree, parsed.get_source_line, exc, frame.f_code, lineno, exc_tb.tb_lasti)
        except Unsure:
            continue
        explanations.append(Explainer(exc, frame, parsed, raise_stmt, parents, frame_ended).explain())
    return explanations[0] if explanations and all(explanation == explanations[0] for explanation in explanations) else []

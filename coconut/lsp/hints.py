#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Inlay hints: the types of names and functions that don't say what type they have.

A type checker is too slow to ask on every edit, and jedi often only knows part of a type (e.g. list for an int[], or one of
the things that something can be). So the only types that are shown here are those that the source says itself: those of the
fields that patterns bind names to, of the parameters of a case def with a type line, and of what functions that say what they
return give. Nothing is shown for anything else, or for what's easy to see (e.g. x = 1 or p = Point(1, 2)).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import namedtuple

from coconut.lsp.cases import CaseFinder, Type, type_params_in
from coconut.lsp.resolve import Class, External, Found, is_property, last_name, type_params_of
from coconut.lsp.scopes import (
    BIND,
    CLASS_KINDS,
    DATA,
    DEF,
    FIELD,
    NAME,
    NUMBER,
    PARAM,
    STRING,
    TYPE_PARAM,
    UNION,
    VARIABLE,
    Reader,
    Token,
    enclosing_class,
    find_name,
    find_op,
    offset_tokens,
    split_at,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

MAX_HINT_LENGTH = 50
MAX_HINT_DEPTH = 8

# types that have the type of what's in them as their first (or only) type argument
_ITERABLES = frozenset((
    "list", "set", "frozenset", "deque", "List", "Set", "FrozenSet", "Deque", "AbstractSet", "MutableSet", "Sequence", "MutableSequence",
    "Iterable", "Iterator", "Collection", "Reversible", "dict", "Dict", "Mapping", "MutableMapping", "defaultdict", "DefaultDict",
))
_SEQUENCES = frozenset(("list", "deque", "List", "Deque", "Sequence", "MutableSequence"))
_MAPPINGS = frozenset(("dict", "Dict", "Mapping", "MutableMapping", "defaultdict", "DefaultDict"))
_TUPLES = frozenset(("tuple", "Tuple"))
# (these say something about a name rather than what its type is)
_QUALIFIERS = frozenset(("Final", "ClassVar", "Required", "NotRequired", "ReadOnly", "Annotated", "InitVar"))
_VAGUE_TYPES = frozenset(("Any", "Unknown", "Incomplete"))

# decorators that leave the type of what a function returns alone
_TRANSPARENT_DECORATORS = frozenset(("staticmethod", "classmethod", "override", "final", "abstractmethod", "cache", "lru_cache", "memoize", "recursive_generator", "deprecated"))

# -----------------------------------------------------------------------------------------------------------------------
# TYPES:
# -----------------------------------------------------------------------------------------------------------------------

# something that isn't a value with a known Type: a class or function (with the Types of the type parameters it can use)
Definition = namedtuple("Definition", ("found", "env"))


class HintFinder(object):
    """Finds the types of the names in a file that can be told from the source."""

    def __init__(self, resolver, path):
        self.resolver = resolver
        self.path = path
        self.scopes = resolver.files.get(path)
        self.finder = CaseFinder(resolver, path)
        self.active = set()
        self.types = {}
        self.lines = {}

    def line(self, path, line):
        """A line of a file."""
        if path not in self.lines:
            self.lines[path] = (self.resolver.files.text(path) or "").split("\n")
        return self.lines[path][line] if line < len(self.lines[path]) else ""

    # ------------------------------------------------------------------ writing types

    def text_of(self, tp, position=None, depth=0):
        """How to write a Type (or None if it isn't something worth showing), given the scope that it's shown in."""
        if tp is None or depth > MAX_HINT_DEPTH:
            return None
        items = unquoted(tp.items)
        if not items:
            return None
        line, col = items[0].line, items[0].col
        end_line, end_col = items[-1].end_position()
        if line != end_line:
            return None
        text = self.line(tp.path, line)
        found = []
        for token in all_tokens(items):
            if token.kind == STRING and not any(item.is_name("Literal") for item in items):
                return None
            if token.kind != NAME:
                continue
            if token.text in _VAGUE_TYPES or token.text in _QUALIFIERS or token.text == "Self":
                return None
            for definition in self.finder.definitions_at(token, tp.path):
                binding = definition.binding if isinstance(definition, Found) else None
                if binding is None:
                    continue
                if is_type_variable(binding):
                    if token.text in tp.env:
                        inner = self.text_of(tp.env[token.text], position, depth + 1)
                    else:
                        # (it only means something inside of what it's a type parameter of)
                        inner = token.text if binding.kind == TYPE_PARAM and definition.path == self.path and is_inside(position, binding.scope) else None
                    if inner is None:
                        return None
                    if len(items) > 1 and not inner.replace(".", "").replace("_", "").isalnum() and not inner.endswith("]"):
                        inner = "(" + inner + ")"
                    found.append((token.col, token.col + len(token.text), inner))
        for start, end, inner in reversed(found):
            text = text[:start] + inner + text[end:]
            end_col += len(inner) - (end - start)
        text = text[col:end_col]
        return text if len(text) <= MAX_HINT_LENGTH else None

    # ------------------------------------------------------------------ the types of names

    def type_of_binding(self, found, env=None):
        """The Type of what a name is given where it's bound (or None if it isn't known)."""
        path, binding = found
        if binding is None or binding.kind not in (VARIABLE, PARAM, FIELD) or binding.stars:
            return None
        if binding.is_first_param:
            owner = enclosing_class(binding.scope)
            if owner is None or any(decorator and decorator[-1].is_name("classmethod", "staticmethod") for decorator in binding.scope.owner.decorators) or binding.scope.owner.name in ("__new__", "__init_subclass__", "__class_getitem__"):
                return None
            return Type([Token(NAME, owner.name, owner.line, owner.col)], path, {})
        key = (path, binding.position())
        if key in self.active or len(self.active) > MAX_HINT_DEPTH or self.resolver.out_of_time():
            return None
        if not env and key in self.types:
            return self.types[key]
        self.active.add(key)
        try:
            result = self.find_type_of_binding(path, binding, env or {})
            for index in binding.index:
                result = self.item_of(result, index)
        finally:
            self.active.discard(key)
        if not env:
            self.types[key] = result
        return result

    def find_type_of_binding(self, path, binding, env):
        if binding.annotation is not None:
            items = binding.annotation[0]
            if items and items[0].kind == NAME and items[0].text in _QUALIFIERS:
                return None
            return Type(items, path, env)
        if len(binding.declared) == 1:
            return Type(binding.declared[0][0], path, env)
        if binding.pattern_class is not None or binding.declared:
            return None
        if binding.field_of is not None:
            items, _, field = binding.field_of
            data = self.finder.class_at(items, path)
            if not isinstance(data, Found) or data.binding.kind != DATA or data.binding.has_patterns:
                return None
            fields = [param for i, param in enumerate(data.binding.params or ()) if field in (i, param.name)]
            if len(fields) != 1 or fields[0].annotation is None:
                return None
            result = self.type_of_binding(Found(data.path, fields[0]))
            return result if result is not None and not self.has_unknowns(result) else None
        if binding.value is None or binding.is_context or binding.kind != VARIABLE:
            return None
        result = self.type_of(binding.value[0], path)
        return self.item_of(result) if binding.iterates else result

    def type_of_name(self, token, path):
        """The Type of what a name refers to, or a Definition if it's a class or function."""
        found = self.finder.definitions_at(token, path)
        if len(found) != 1 or not isinstance(found[0], Found) or found[0].binding is None:
            return None
        found, = found
        if found.binding.kind in CLASS_KINDS + (DEF,):
            return Definition(found, {})
        scopes = self.resolver.files.get(path)
        use = scopes.use_at(token.line, token.col)
        if self.resolver.narrowed(token.text, use.scope, use.suite) is not None:
            return None
        return self.type_of_binding(found)

    # ------------------------------------------------------------------ the types of expressions

    def type_of(self, items, path):
        """The Type of an expression, or a Definition if it's a class or function (or None if it isn't known)."""
        while len(items) == 1 and items[0].is_group("(") and find_op(items[0].items, (",",)) is None and find_name(items[0].items, ("for",)) is None:
            items = items[0].items
        if not items:
            return None
        is_awaited = items[0].is_name("await")
        if is_awaited:
            items = items[1:]
        pipe = next((i for i in range(len(items) - 1, 0, -1) if items[i].is_op("|>", "|*>", "|**>")), None)
        if pipe is not None and not is_awaited:
            function = items[pipe + 1:]
            if not function or not all(is_operand(items, i) for i in range(pipe + 1, len(items))) or not is_simple(items[:pipe]):
                return None
            return self.called(self.trailers(function, path), items[:pipe])
        if not is_simple(items) or any(item.is_op("|>", "|*>", "|**>") for item in items):
            return None
        return self.trailers(items, path, is_awaited)

    def trailers(self, items, path, is_awaited=False):
        """The Type (or Definition) of a name with attributes, calls, and subscripts after it."""
        if not items or items[0].kind != NAME or is_awaited and not items[-1].is_group("("):
            return None
        result = self.type_of_name(items[0], path)
        i = 1
        if result is None:
            # something in a module
            while i + 1 < len(items) and items[i].is_op(".") and items[i + 1].kind == NAME:
                found = self.finder.definitions_at(items[i + 1], path)
                i += 2
                if len(found) == 1 and isinstance(found[0], Found) and found[0].binding is not None and found[0].binding.scope.parent is None:
                    if found[0].binding.kind in CLASS_KINDS + (DEF,):
                        result = Definition(found[0], {})
                    break
        while i < len(items) and result is not None:
            item = items[i]
            is_last = i + 1 == len(items)
            if item.is_op(".") and not is_last and items[i + 1].kind == NAME:
                result = self.attribute(result, items[i + 1].text)
                i += 1
            elif item.is_group("("):
                result = self.called(result, item.items, is_awaited and is_last)
            elif item.is_group("[") and item.items and isinstance(result, Type):
                index = item.items
                if len(index) == 1 and index[0].kind == NUMBER and index[0].text.isdigit():
                    result = self.item_of(result, int(index[0].text), is_subscript=True)
                else:
                    result = self.subscripted(result, index)
            elif item.is_op("$") and not is_last and items[i + 1].is_group("(") and isinstance(result, Definition):
                # (a partial application)
                i += 1
                if i + 1 == len(items) and not is_awaited:
                    return result
            else:
                return None
            i += 1
        return result

    def called(self, result, args, is_awaited=False):
        """The Type of what calling something gives."""
        if not isinstance(result, Definition):
            return None
        path, binding = result.found
        if binding.kind in CLASS_KINDS:
            if binding.kind == UNION or type_params_of(binding) or self.has_new(result.found):
                return None
            return Type([Token(NAME, binding.name, binding.line, binding.col)], path, {})
        if binding.is_overload or binding.adds or binding.signatures > 1 or binding.is_async != is_awaited:
            return None
        if any(not is_transparent(decorator) for decorator in binding.decorators):
            return None
        if binding.annotation is not None:
            result = Type(binding.annotation[0], path, result.env)
            return result if not self.has_unknowns(result) else None
        return self.returned(result.found)

    def has_unknowns(self, tp):
        """Whether a Type has type parameters in it that it isn't known what they are."""
        return any(
            is_type_variable(found.binding) and token.text not in tp.env
            for token in all_tokens(tp.items) if token.kind == NAME
            for found in self.finder.definitions_at(token, tp.path) if isinstance(found, Found) and found.binding is not None
        )

    def returned(self, found):
        """The Type of what a function that doesn't say what it returns gives (which has to be just an expression)."""
        path, binding = found
        if binding.value is None or binding.kind != DEF or type_params_in(binding.inner.parent):
            return None
        key = (path, binding.position())
        if key in self.active or len(self.active) > MAX_HINT_DEPTH or self.resolver.out_of_time():
            return None
        self.active.add(key)
        try:
            result = self.type_of(binding.value[0], path)
        finally:
            self.active.discard(key)
        return result if isinstance(result, Type) else None

    def has_new(self, found):
        """Whether a class (or something that it inherits from that isn't in the workspace) could make something else when it's called."""
        value = Class(found.path, found.binding, {})
        for base in [value] + list(self.resolver.superclasses(value)):
            if isinstance(base, Class):
                if "__new__" in base.binding.inner.bindings or "metaclass" in self.line(base.path, base.binding.line):
                    return True
            elif isinstance(base, External) and last_name(base) not in ("object", "Exception", "ABC", "Protocol"):
                return True
        return bool(found.binding.decorators)

    def instance_class(self, tp):
        """The one class that everything of a Type is an instance of, and the Types of its type parameters."""
        items = unquoted(tp.items)
        args = []
        if len(items) > 1 and items[-1].is_group("[") and items[-1].items:
            args = [Type(part, tp.path, tp.env) for part in split_at(items[-1].items, ",") if part]
            items = items[:-1]
        found = self.finder.class_at(items, tp.path)
        if not isinstance(found, Found):
            return None, None
        return found, dict(zip(type_params_of(found.binding), args))

    def attribute(self, result, name):
        """The Type (or Definition) of an attribute."""
        if isinstance(result, Definition):
            found, env, is_instance = result.found, {}, False
            if found.binding.kind not in CLASS_KINDS:
                return None
        else:
            found, env = self.instance_class(result)
            is_instance = True
            if found is None:
                return None
        members = self.resolver.class_member(Class(found.path, found.binding, {}), name)
        if len(members) != 1 or isinstance(members[0][0], External):
            return None
        member = members[0][0]
        if member.binding.scope is not found.binding.inner:
            env = {}  # (which the type parameters of its superclasses aren't in)
        if member.binding.kind == DEF:
            if any(is_property(decorator) for decorator in member.binding.decorators):
                if not is_instance or member.binding.annotation is None:
                    return None
                return Type(member.binding.annotation[0], member.path, env)
            return Definition(member, env)
        if member.binding.annotation is None or not is_instance:
            return None
        return self.type_of_binding(member, env)

    def item_of(self, tp, index=None, is_subscript=False):
        """The Type of each item of something, or the one at index."""
        if not isinstance(tp, Type) or not tp.items:
            return None
        items = unquoted(tp.items)
        while len(items) == 1 and items[0].is_group("(") and find_op(items[0].items, (";", ",")) is None:
            items = items[0].items
        if not items or len(split_at(items, "|")) > 1 or find_op(items, ("->", "\u2192")) is not None:
            return None
        if len(items) == 1 and items[0].is_group("("):
            parts = [part for part in split_at(items[0].items, ";", ",") if part]
            if index is None or index >= len(parts) or any(part[0].is_op("*") for part in parts):
                return None
            return Type(parts[index], tp.path, tp.env)
        if not items[-1].is_group("["):
            found, env = self.instance_class(tp)
            if index is None or found is None or found.binding.kind != DATA or found.binding.has_patterns or any(name in found.binding.inner.bindings for name in ("__iter__", "__getitem__")):
                return None
            fields = found.binding.params or ()
            if index >= len(fields) or any(field.stars for field in fields[:index + 1]) or fields[index].annotation is None:
                return None
            return self.type_of_binding(Found(found.path, fields[index]), env)
        args = [part for part in split_at(items[-1].items, ",") if part]
        if not args:
            # T[] or T$[]
            is_iterable = items[-2].is_op("$")
            if is_iterable and is_subscript:
                return None
            element = items[:-2] if is_iterable else items[:-1]
            return Type(element, tp.path, tp.env)
        base = self.builtin_type(items[:-1], tp.path)
        if base in _TUPLES:
            if any(part[0].is_op("...", "*") for part in args):
                return Type(args[0], tp.path, tp.env) if len(args) == 2 and args[1][0].is_op("...") else None
            return Type(args[index], tp.path, tp.env) if index is not None and index < len(args) else None
        if base in _MAPPINGS and is_subscript:
            return Type(args[1], tp.path, tp.env) if len(args) == 2 else None
        if base in _SEQUENCES or base in _ITERABLES and not is_subscript:
            return Type(args[0], tp.path, tp.env)
        return None

    def subscripted(self, tp, index):
        """The Type of something with [<index>] after it, where <index> isn't a number."""
        items = tp.items
        if find_op(index, (",",)) is not None or not items or not items[-1].is_group("[") or len(split_at(items, "|")) > 1:
            return None
        base = self.builtin_type(items[:-1], tp.path) if items[-1].items else None
        if find_op(index, (":",)) is not None:
            is_sequence = base in _SEQUENCES or not items[-1].items and not items[-2].is_op("$")
            return tp if is_sequence else None
        return self.item_of(tp, is_subscript=True) if base in _MAPPINGS else None

    def builtin_type(self, items, path):
        """The name of the built-in type (or the one in typing or collections) that items refer to."""
        found = self.finder.class_at(items, path)
        return last_name(found) if isinstance(found, External) else None

    # ------------------------------------------------------------------ hints

    def hints(self, first=0, last=None):
        """What to show, as a sorted list of (line, col, text)."""
        found = []
        bindings = set()
        for line in sorted(self.scopes.uses):
            if line < first or last is not None and line > last:
                continue
            for use in self.scopes.uses[line]:
                if use.kind != BIND or use.info in bindings or use.name.startswith("_") and use.info.kind != DEF:
                    continue
                bindings.add(use.info)
                hint = self.hint_for(use.info)
                if hint is not None:
                    found.append(hint)
        return sorted(found)

    def hint_for(self, binding):
        if binding.kind == DEF:
            if binding.annotation is not None or binding.value is None:
                return None
            text = self.text_of(self.returned(Found(self.path, binding)), binding.inner)
            return binding.header_end + (" -> " + text,) if text is not None else None
        # (the type line of a case def is right there)
        if binding.kind not in (VARIABLE, PARAM) or binding.annotation is not None or binding.stars or binding.declared and not binding.index or binding.is_first_param:
            return None
        if binding.value is not None and not binding.index and not binding.iterates and self.is_construction(binding.value[0]):
            return None
        tp = self.type_of_binding(Found(self.path, binding))
        if isinstance(tp, Type) and binding.value is not None and not any(item.is_group("(") or item.is_op("|>", "|*>", "|**>") for item in binding.value[0]) and self.can_be_narrowed(tp):
            return None
        text = self.text_of(tp, binding.scope) if isinstance(tp, Type) else None
        return (binding.line, binding.col + len(binding.name), ": " + text) if text is not None else None

    def can_be_narrowed(self, tp):
        """Whether a check before something could mean that it's only some of what its type says that it can be."""
        items = unquoted(tp.items)
        return bool(items) and (items[-1].is_op("?") or find_op(items, ("|",)) is not None or items[0].is_name("Optional", "Union") or len(items) > 2 and items[2].is_name("Optional", "Union"))

    def is_construction(self, items):
        """Whether an expression is just a call to a class, which already says what type it has."""
        return len(items) > 1 and items[-1].is_group("(") and self.finder.class_at(items[:-1]) is not None


def all_tokens(items):
    """Every token in items, including those in brackets."""
    for item in items:
        yield item
        if item.items:
            for inner in all_tokens(item.items):
                yield inner


def unquoted(items):
    """The tokens of a type, even if it's in a string."""
    if len(items) != 1 or items[0].kind != STRING:
        return items
    m = re.match(r"(['\"])([^'\"\\]+)\1\Z", items[0].text)
    if m is None:
        return []
    tokens = Reader(m.group(2)).read_items(None)
    offset_tokens(tokens, items[0].line, items[0].col + 1)
    return tokens


def is_type_variable(binding):
    """Whether something is a type parameter, or a TypeVar."""
    if binding.kind == TYPE_PARAM:
        return True
    value = binding.value[0] if binding.kind == VARIABLE and binding.value is not None else ()
    return len(value) > 1 and value[-1].is_group("(") and value[-2].is_name("TypeVar", "ParamSpec", "TypeVarTuple")


def is_inside(scope, outer):
    """Whether one scope is in another."""
    while scope is not None and scope is not outer:
        scope = scope.parent
    return scope is not None


def is_transparent(decorator):
    names = [item for item in decorator if item.kind == NAME]
    return bool(names) and names[-1].text in _TRANSPARENT_DECORATORS


def is_simple(items):
    """Whether an expression is just a name with attributes, calls, and subscripts after it."""
    return bool(items) and items[0].kind == NAME and all(is_operand(items, i) for i in range(1, len(items)))


def is_operand(items, i):
    """Whether an item is part of what the name before it is the start of."""
    item = items[i]
    if item.kind == NAME:
        return i == 0 or items[i - 1].is_op(".", "|>", "|*>", "|**>")
    return item.is_group("(", "[") or item.is_op(".", "$")

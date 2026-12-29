#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Finding the cases that a match or case def is missing, and writing them.

The compiler leaves finding out what a match doesn't handle to type checkers (see coconut/compiler/exhaustiveness.py), which
only say so once they've run, and don't say what to write. So this goes through the patterns itself, by the same rules (e.g.
a case with a guard doesn't handle anything), and gets the types of what's matched from the source, like resolve.py does. It
never says that something's missing when it might not be: anything that it can't tell about counts as handled.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from collections import namedtuple

from coconut.constants import all_builtins, unshadow_checked_builtins
from coconut.lsp.resolve import (
    Class,
    External,
    Found,
    Instance,
    is_builtin_type,
    last_name,
)
from coconut.lsp.scopes import (
    ATTR,
    BIND,
    CLASS,
    CLASS_KINDS,
    CUSTOM_OP,
    DATA,
    FIELD,
    GROUP,
    IMPORT,
    KEYWORDS,
    NAME,
    NUMBER,
    OP,
    PARAM,
    REF,
    STRING,
    TYPE,
    TYPE_PARAM,
    UNION,
    VARIABLE,
    Reader,
    enclosing_class,
    find_name,
    find_op,
    flatten,
    header_end,
    last_line,
    offset_tokens,
    skip_final,
    split_at,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

# how many cases to add for the combinations of things inside of what's matched before leaving them to fewer, more general ones
MAX_NESTED_CASES = 8
MAX_COMBINED_CASES = 12
MAX_NESTING = 4
# (of patterns to go through, which there can be exponentially many of)
MAX_STEPS = 5000

# what goes in the cases that get added, after : and after = (even on a line of its own, since what's last there has to be an
#  expression), which both raise, so that a case that nobody's filled in can't go unnoticed
STATEMENT_PLACEHOLDER = "raise NotImplementedError"
EXPRESSION_PLACEHOLDER = "(raise)(NotImplementedError())"

# built-in types that nothing which inherits from another class here can be an instance of
_CONCRETE_TYPES = frozenset(("int", "float", "complex", "str", "bytes", "bytearray", "bool", "list", "dict", "set", "frozenset"))

_ASSERT_NEVER = ("assert_never",)

# -----------------------------------------------------------------------------------------------------------------------
# BLOCKS:
# -----------------------------------------------------------------------------------------------------------------------

MATCH = "match"
FUNCTION = "case def"


class Case(object):
    """One of the cases of a Block."""
    __slots__ = ("statement", "pattern", "params", "has_guard", "separator", "body")

    def __init__(self, statement, pattern, params, has_guard, separator, body):
        self.statement = statement
        self.pattern = pattern  # the items of the pattern (for a match), or
        self.params = params  # of the parameters (for a case def)
        self.has_guard = has_guard
        self.separator = separator  # what comes before the body, : or =
        self.body = body  # the items of the body if it's on the same line


class Block(object):
    """A match statement or expression, or a case def."""
    __slots__ = ("kind", "statement", "value", "cases", "signatures", "outer", "has_else", "siblings")

    def __init__(self, kind, statement, value, cases, signatures, outer, siblings):
        self.kind = kind
        self.statement = statement
        self.value = value  # the items of what's matched
        self.cases = cases
        self.signatures = signatures  # the statements that are the type signatures of a case def
        self.outer = outer  # the statements that it's in
        self.siblings = siblings  # the statements before it that it's next to
        self.has_else = False

    def header_lines(self):
        """The lines that the block's own header, and those of its cases, are on, as (first, last) pairs."""
        lines = []
        for statement in [self.statement] + self.signatures + [case.statement for case in self.cases]:
            lines.append((statement.items[0].line, header_last_line(statement)))
        return lines


def header_last_line(statement):
    end = find_op(statement.items, (":", "="), 1)
    if end is None or len(statement.items) > 1 and statement.items[-1].is_op(":"):
        end = len(statement.items) - 1
    return statement.items[end].end_position()[0]


def match_index(items):
    """The index of the match keyword of a match statement or expression that a statement ends with (or None)."""
    if len(items) < 3 or not items[-1].is_op(":"):
        return None
    for i, item in enumerate(items[:-2]):
        if item.is_name("match", "case", "cases"):
            before = items[i - 1] if i else None
            if before is None or before.is_op("=") or before.is_name("return") or before.is_op(":") and i == 1:
                return i if before is None or before.is_op(":") or item.text == "match" else None
    return None


def parse_case(statement):
    """Get the Case that a statement in a match block is (or None)."""
    items = statement.items
    end = header_end(items, 1, (":", "="))
    if end is None or end == 1:
        return None
    pattern = items[1:end]
    if_index = find_name(pattern, ("if",))
    if if_index is not None:
        pattern = pattern[:if_index]
    return Case(statement, pattern, None, if_index is not None, items[end].text, items[end + 1:])


def parse_function_case(statement):
    """Get the Case that a statement in a case def is (or None)."""
    items = statement.items
    end = find_op(items, (":", "="), 2)
    if end is None:
        return None
    params = items[1].items
    # (the guard goes at the end, and could have commas in it)
    if_index = find_name(params, ("if",))
    while if_index is not None and find_name(params, ("else",), if_index) is not None:
        # (a default that's a conditional expression)
        if_index = find_name(params, ("if",), find_name(params, ("else",), if_index))
    if if_index is not None:
        params = params[:if_index]
    return Case(statement, None, params, if_index is not None, items[end].text, items[end + 1:])


def blocks(statements, outer=()):
    """Get all of the Blocks in the given statements (which come from a Reader)."""
    for i, statement in enumerate(statements):
        items, children = statement.items, statement.children
        block = None
        if children and items[-1].is_op(":"):
            def_index = find_name(items, ("def",))
            if def_index is not None and any(item.is_name("case") for item in items[:def_index]) and find_op(items, ("=",)) is None:
                cases, signatures = [], []
                for child in children:
                    if len(child.items) > 1 and child.items[1].is_group("("):
                        if child.items[0].is_name("case"):
                            cases.append(parse_function_case(child))
                        elif child.items[0].is_name("type"):
                            signatures.append(child)
                if cases and None not in cases:
                    block = Block(FUNCTION, statement, None, cases, signatures, outer, statements[:i])
            index = match_index(items) if block is None else None
            if index is not None:
                texts = ("case",) if items[index].text == "match" else ("match", "case")
                cases = [parse_case(child) for child in children if child.items[0].is_name(*texts)]
                if cases and None not in cases and children[0].items[0].is_name(*texts):
                    block = Block(MATCH, statement, items[index + 1:-1], cases, [], outer, statements[:i])
                    if i + 1 < len(statements) and statements[i + 1].items[0].is_name("else"):
                        block.has_else = not is_assert_never(statements[i + 1], find_op(statements[i + 1].items, (":",)))
        if block is not None:
            yield block
        for found in blocks(children, outer + (statement,)):
            yield found


def is_assert_never(statement, separator_index):
    """Whether what's after the separator (a : or =) of a statement is only a call of assert_never."""
    if separator_index is None:
        return False
    body = statement.items[separator_index + 1:]
    if not body:
        if len(statement.children) != 1 or statement.children[0].children:
            return False
        body = statement.children[0].items
    if body[0].is_name("return"):
        body = body[1:]
    return len(body) > 1 and body[-1].is_group("(") and body[-2].is_name(*_ASSERT_NEVER) and (len(body) == 2 or len(body) == 4 and body[1].is_op("."))


# -----------------------------------------------------------------------------------------------------------------------
# PATTERNS:
# -----------------------------------------------------------------------------------------------------------------------

# what a pattern handles is one of:
ANYTHING = ("anything",)
NOTHING = ("nothing",)  # (or, at least, there's nothing that it's known to handle all of)
# ("or", [pattern, ...])
# ("not", [pattern, ...]), for whatever none of the patterns (which are just what's in an or) are for
# ("literal", text)
# ("member", Found, name) for a member of an enum
# ("none",)
# ("sequence", [pattern, ...])
# ("external", name) for all instances of a built-in type
# ("class", Found, {field: pattern}) for a class in the workspace, where a field is a name (or, for a class, a position)


def key_of(found):
    """What identifies a class."""
    return found.path, found.binding.position()


def is_sequence(items):
    """Whether items are a tuple or list (rather than something in parentheses, or a lazy list)."""
    if len(items) != 1 or not items[0].is_group("(", "["):
        return False
    inner = items[0].items
    return items[0].text == "[" or not inner or find_op(inner, (",",)) is not None and not inner[0].is_op("|")


def comma_parts(items):
    """Split items at commas, leaving out what's after a trailing one."""
    parts = split_at(items, ",")
    return parts[:-1] if parts and not parts[-1] else parts


def fields_of(binding):
    """The names of the fields of a data type, and the name of the starred one (or None)."""
    if binding.has_patterns:
        # (whatever its patterns bind)
        found = [field for fields in binding.inner.bindings.values() for field in fields if field.kind == FIELD]
        names = []
        for field in sorted(found, key=lambda field: field.position()):
            if field.name not in names:
                names.append(field.name)
        return names, None
    names = [field.name for field in binding.params or ()]
    starred = next((field.name for field in binding.params or () if field.stars == "*"), None)
    return names, starred


# a type: the items of a type annotation, the file that they're in, and the Types of the type parameters that they use
Type = namedtuple("Type", ("items", "path", "env"))

# what there can be of a type: alternatives (each a pattern without anything in its fields, as above), whether those are all
#  that there are, the key -> env of the type parameters of its classes, and for tuples, the Types of their items
Alternatives = namedtuple("Alternatives", ("found", "is_exact", "envs", "elements"))
UNKNOWN = Alternatives((), False, {}, None)


class TooMany(Exception):
    """Raised when there's too much to go through."""


class CaseFinder(object):
    """Finds the cases that Blocks in one file are missing."""

    def __init__(self, resolver, path):
        self.resolver = resolver
        self.path = path
        self.scopes = resolver.files.get(path)
        self.lengths = {}  # for data types that take any number of values, the (length, whether there can be more)s that cases match
        self.steps = 0

    # ------------------------------------------------------------------ names

    def definitions_at(self, token, path=None):
        """What a name in a file's source refers to."""
        path = path or self.path
        scopes = self.resolver.files.get(path)
        use = scopes.use_at(token.line, token.col) if scopes is not None else None
        if use is None or use.col != token.col or use.name != token.text:
            return []
        return self.resolver.definitions(path, use) or (self.builtins(path, use) if use.kind == REF else [])

    def builtins(self, path, use):
        found = External("", use.name)
        return [found] if is_builtin_type(use.name) and not self.resolver.star_externals(path, use.scope, use.name) else []

    def class_at(self, items, path=None):
        """The class that a (dotted) name refers to, as a Found or External, or None if it isn't known."""
        if not items or items[-1].kind != NAME or len(items) % 2 == 0 or not all(item.is_op(".") for item in items[1::2]):
            return None
        found = self.definitions_at(items[-1], path)
        if len(found) != 1:
            return None
        found, = found
        if isinstance(found, External):
            return found
        return found if found.binding is not None and found.binding.kind in CLASS_KINDS else None

    def superclasses(self, found):
        return self.resolver.superclasses(Class(found.path, found.binding, {}))

    def unions_of(self, found):
        """The unions that a class is a variant of, from the innermost one out."""
        return [Found(base.path, base.binding) for base in self.superclasses(found) if isinstance(base, Class) and base.binding.kind == UNION]

    def variants(self, union):
        """The variants of a union, with those of any unions in it instead of those."""
        found = []
        for binding in self.resolver.files.get(union.path).classes:
            # (a class elsewhere that inherits from it isn't one of its variants)
            if any(base is union.binding for base in binding.bases):
                variant = Found(union.path, binding)
                found += self.variants(variant) if binding.kind == UNION else [variant]
        return found

    def enum_members(self, found):
        """The names of the members of an enum (or None if it isn't one, or they can be combined)."""
        value = Class(found.path, found.binding, {})
        bases = [last_name(base) for base in self.superclasses(found) if isinstance(base, External)]
        if not self.resolver.is_enum(value) or any("Flag" in base for base in bases):
            return None
        names = []
        for name, bindings in found.binding.inner.bindings.items():
            binding = bindings[0]
            if binding.kind == VARIABLE and binding.value is not None and not name.startswith((".", "_")) and binding.function is None:
                names.append((binding.position(), name, binding))
        members = []
        values = set()
        for _, name, binding in sorted(names, key=lambda pair: pair[0]):
            # (another name for the same member)
            value = "".join(item.text for item in binding.value[0]) if all(item.kind in (NUMBER, STRING, OP) for item in binding.value[0]) else name
            if value not in values and value not in members:
                values.add(value)
                members.append(name)
        return members

    # ------------------------------------------------------------------ patterns

    def pattern(self, items):
        """What a pattern handles."""
        if not items or any(item.kind == CUSTOM_OP for item in items):
            return ANYTHING
        if find_op(items, (",",)) is not None:
            return self.sequence(comma_parts(items))
        parts = split_at_names(items, "or")
        if len(parts) > 1:
            return ("or", [self.pattern(part) for part in parts])
        parts = split_at_names(items, "and")
        if len(parts) > 1:
            found = [self.pattern(part) for part in parts]
            if NOTHING in found:
                return NOTHING
            # (if there are several, it could be that any of them can fail, but that's not known)
            return next((part for part in found if part != ANYTHING), ANYTHING)
        while len(items) > 2 and items[-2].is_name("as") and items[-1].kind == NAME:
            items = items[:-2]
        if items[0].is_name("as") and len(items) == 2:
            return ANYTHING
        first = items[0]
        if first.is_name("not") and len(items) > 1:
            return self.not_pattern(items[1:])
        parts = split_at(items, "|")
        if len(parts) > 1:
            return ("or", [self.pattern(part) for part in parts])
        if first.is_name("is") and len(items) == 2:
            return self.constant(items[1:]) or NOTHING
        if first.is_op("==", "\u2261"):
            return NOTHING
        if len(items) > 4 and first.kind == NAME and items[1].is_op("`") and items[2].is_name("isinstance") and items[3].is_op("`"):
            classes = items[4:]
            if len(classes) == 1 and classes[0].is_group("("):
                return ("or", [self.instance_check(part) for part in comma_parts(classes[0].items)])
            return self.instance_check(classes)
        constant = self.constant(items)
        if constant is not None:
            return constant
        if first.is_name("data", "class") and len(items) > 2 and items[1].kind == NAME:
            return self.class_pattern(items[1:-1], items[-1].items, first.text) if items[-1].is_group("(") else ANYTHING
        if first.kind == NAME and items[-1].is_group("(") and len(items) > 1:
            return self.class_pattern(items[:-1], items[-1].items)
        if len(items) == 1:
            if first.is_group("(") and len(first.items) > 1 and first.items[1].is_op("="):
                return ANYTHING  # (an anonymous namedtuple)
            if is_sequence(items):
                return self.sequence(comma_parts(first.items))
            if first.is_group("("):
                return self.pattern(first.items)
        return ANYTHING

    def not_pattern(self, items):
        """What a not pattern handles, given what's after the not, as ("not", <patterns>): anything that none of the patterns are for."""
        if len(items) == 1 and items[0].kind == NAME and (items[0].escaped or items[0].text not in KEYWORDS):
            return NOTHING
        patterns = expand_or([self.pattern(items)])
        if [ANYTHING] in patterns:
            # (what it's for isn't known)
            return ANYTHING
        if any(pattern == NOTHING or pattern[0] == "not" for pattern, in patterns):
            return patterns[0][0][1][0] if len(patterns) == 1 and patterns[0][0][0] == "not" and len(patterns[0][0][1]) == 1 else NOTHING
        return ("not", [pattern for pattern, in patterns])

    def constant(self, items):
        """What a pattern that's a literal or a dotted name handles (or None if it isn't one)."""
        text = "".join(item.text for item in items)
        if len(items) == 1 and items[0].is_name("None"):
            return ("none",)
        if len(items) == 1 and (items[0].is_name("True", "False") or items[0].kind == NUMBER):
            return ("literal", text)
        if len(items) == 1 and items[0].kind == STRING:
            return ("literal", string_value(text))
        if len(items) == 2 and items[0].is_op("-") and items[1].kind == NUMBER:
            return ("literal", text)
        if len(items) > 2 and items[-1].kind == NAME and items[-2].is_op(".") and all(item.kind == NAME or item.is_op(".") for item in items):
            found = self.class_at(items[:-2])
            if isinstance(found, Found):
                members = self.enum_members(found)
                if members is not None:
                    return ("member", found, items[-1].text) if items[-1].text in members else ANYTHING
            return ("literal", text)
        return None

    def sequence(self, parts):
        """What a sequence pattern handles."""
        if any(part and part[0].is_op("*") for part in parts):
            # (it handles any sequence if it's only a starred pattern, but what isn't a sequence isn't known)
            return ANYTHING
        return ("sequence", [self.pattern(part) for part in parts])

    def instance_check(self, items):
        """What checking that something's an instance of a class handles."""
        found = self.class_at(items)
        if isinstance(found, Found):
            return ("class", found, {})
        return ANYTHING if found is None else self.class_pattern(items, [])

    def class_pattern(self, callee, args, keyword=None):
        """What a class pattern handles, given the items of the class and of the arguments."""
        found = self.class_at(callee)
        if found is None:
            return ANYTHING
        positional, named, starred = [], [], False
        for part in comma_parts(args):
            if part[0].is_op("*", "**"):
                if len(part) != 2 or part[1].kind != NAME:
                    return NOTHING
                starred = True
            else:
                if part[0].is_op("."):
                    part = part[1:]
                if len(part) > 1 and part[0].kind == NAME and part[1].is_op("="):
                    named.append((part[0].text, self.pattern(part[2:]) if len(part) > 2 else ANYTHING))
                else:
                    positional.append(self.pattern(part))
        patterns = positional + [pattern for _, pattern in named]
        if isinstance(found, External):
            name = last_name(found)
            if found.setup or name not in _CONCRETE_TYPES:
                # (which could be a base class of anything)
                return ANYTHING
            return ("external", name) if all(pattern == ANYTHING for pattern in patterns) else NOTHING
        if found.binding.kind != DATA:
            # (the names of what's matched by position aren't known)
            return ("class", found, {}) if all(pattern == ANYTHING for pattern in patterns) else NOTHING
        names, starred_field = fields_of(found.binding)
        if keyword == "class":
            return ("class", found, {}) if all(pattern == ANYTHING for pattern in patterns) else NOTHING
        if starred_field is not None:
            if named or any(pattern != ANYTHING for pattern in positional):
                return NOTHING
            # (the cases for each length can handle all of them together)
            lengths = self.lengths.setdefault(key_of(found), set())
            lengths.add((len(positional), starred))
            size = names.index(starred_field)
            while (size, False) in lengths:
                size += 1
            return ("class", found, {}) if any(has_star and length <= size for length, has_star in lengths) else NOTHING
        if len(positional) > len(names):
            return NOTHING
        fields = dict(zip(names, positional))
        for name, pattern in named:
            if name in fields or name not in names and pattern != ANYTHING:
                return NOTHING
            if name in names:
                fields[name] = pattern
        if len(fields) < len(names) and not starred:
            # (it only matches if the fields that it leaves out have their defaults)
            return NOTHING
        return ("class", found, dict((name, pattern) for name, pattern in fields.items() if pattern != ANYTHING))

    # ------------------------------------------------------------------ types

    def alternatives(self, tp, seen=()):
        """What there can be of a Type (or None)."""
        if tp is None or not tp.items or len(seen) > 20:
            return UNKNOWN
        items, path, env = tp
        if find_op(items, ("->", "\u2192")) is not None or len(items) > 1 and items[0].is_name("async"):
            return UNKNOWN
        parts = split_at(items, "|")
        if len(parts) > 1:
            return combine(self.alternatives(Type(part, path, env), seen) for part in parts)
        if items[-1].is_op("?"):
            return combine((self.alternatives(Type(items[:-1], path, env), seen), Alternatives((("none",),), True, {}, None)))
        first = items[0]
        if len(items) == 1:
            if first.is_name("None"):
                return Alternatives((("none",),), True, {}, None)
            if first.is_group("("):
                if find_op(first.items, (";",)) is None and find_op(first.items, (",",)) is None:
                    return self.alternatives(Type(first.items, path, env), seen)
                parts = [part for part in split_at(first.items, ";", ",") if part]
                return self.tuple_alternatives(parts, path, env)
            if first.kind == STRING:
                m = re.match(r"(['\"])([^'\"\\]+)\1\Z", first.text)
                if m is None:
                    return UNKNOWN
                tokens = Reader(m.group(2)).read_items(None)
                offset_tokens(tokens, first.line, first.col + 1)
                return self.alternatives(Type(tokens, path, env), seen)
        args = []
        if items[-1].is_group("[") and len(items) > 1:
            args = [part for part in split_at(items[-1].items, ",") if part]
            items = items[:-1]
            if not args:  # (T[])
                return UNKNOWN
        if items[-1].kind != NAME or not all(item.kind == NAME or item.is_op(".") for item in items):
            return UNKNOWN
        found = self.definitions_at(items[-1], path)
        if len(found) != 1:
            return UNKNOWN
        found, = found
        types = [Type(arg, path, env) for arg in args]
        if isinstance(found, External):
            return self.external_alternatives(found, types, seen)
        binding = found.binding
        if binding is None or (found.path, binding.position()) in seen:
            return UNKNOWN
        seen = seen + ((found.path, binding.position()),)
        if binding.kind in CLASS_KINDS:
            return self.class_alternatives(found, types)
        if binding.kind == TYPE:
            type_items, type_scope = binding.annotation
            return self.alternatives(Type(type_items, found.path, dict(zip(type_params_in(type_scope), types))), seen)
        if binding.kind == TYPE_PARAM:
            return self.alternatives(env.get(binding.name), seen)
        if binding.kind == VARIABLE and binding.value is not None and not binding.index and not types:
            value, _ = binding.value
            # (an alias for a type rather than a NewType, a TypeVar, or anything else that's called)
            if len(split_at(value, "|")) > 1 or value[-1].is_group("[") and value[0].is_name("Union", "Optional"):
                return self.alternatives(Type(value, found.path, {}), seen)
        return UNKNOWN

    def external_alternatives(self, found, types, seen):
        name = last_name(found)
        if not found.setup:
            if name == "bool":
                return Alternatives((("literal", "True"), ("literal", "False")), True, {}, None)
            if name == "tuple" and types and not any(tp.items[0].is_op("...", "*") for tp in types):
                return self.tuple_alternatives([tp.items for tp in types], types[0].path, types[0].env)
            # (an int can also be used as a float)
            return Alternatives((("external", name),), True, {}, None) if name in _CONCRETE_TYPES and name not in ("float", "complex") else UNKNOWN
        if name == "Optional" and len(types) == 1:
            return combine((self.alternatives(types[0], seen), Alternatives((("none",),), True, {}, None)))
        if name == "Union":
            return combine(self.alternatives(tp, seen) for tp in types)
        if name in ("Final", "ClassVar", "Annotated") and types:
            return self.alternatives(types[0], seen)
        if name == "Tuple" and types and not any(tp.items[0].is_op("...", "*") for tp in types):
            return self.tuple_alternatives([tp.items for tp in types], types[0].path, types[0].env)
        if name == "Literal" and types:
            literals = [self.constant(tp.items) for tp in types]
            if None not in literals and ANYTHING not in literals:
                return Alternatives(tuple(unique_patterns(literals)), True, {}, None)
        return UNKNOWN

    def tuple_alternatives(self, parts, path, env):
        return Alternatives((("sequence", [ANYTHING] * len(parts)),), True, {}, [Type(part, path, env) for part in parts])

    def class_alternatives(self, found, types=()):
        """What the instances of a class can be."""
        env = dict(zip(type_params_in(found.binding.inner.parent), types))
        if found.binding.kind == UNION:
            variants = self.variants(found)
            return Alternatives(tuple(("class", variant, {}) for variant in variants), bool(variants), dict((key_of(variant), env) for variant in variants), None)
        members = self.enum_members(found) if found.binding.kind == CLASS else None
        if members:
            return Alternatives(tuple(("member", found, name) for name in members), True, {}, None)
        return Alternatives((("class", found, {}),), True, {key_of(found): env}, None)

    def type_of(self, items):
        """The Type that what's being matched is declared to have, or else the Alternatives that it's known that it could be."""
        while len(items) == 1 and items[0].is_group("(") and find_op(items[0].items, (",",)) is None:
            items = items[0].items
        if not items:
            return None
        use = next((use for use in (self.scopes.use_at(item.line, item.col) for item in items if item.kind == NAME) if use is not None), None)
        if use is None:
            return None
        if len(items) == 1 and use.kind == REF and self.resolver.narrowed(use.name, use.scope, use.suite) is None:
            known = self.type_of_bindings(self.scopes.definitions(use))
            if known is not None:
                return known
        values = self.resolver.infer(items, self.path, use.scope, use.suite)
        found = [value for value in values if isinstance(value, Instance) and value.binding.kind == UNION]
        if not found:
            return None
        # (it could also be something that a Resolver doesn't look for, such as None)
        return combine(self.class_alternatives(Found(value.path, value.binding)) for value in found)._replace(is_exact=False)

    def type_of_bindings(self, bindings):
        """The type of a variable, given all of the places where it gets a value from."""
        if len(bindings) != 1:
            return None
        binding, = bindings
        if binding.annotation is not None and not binding.stars and binding.kind in (PARAM, VARIABLE, FIELD):
            # (what's assigned to it says more about what it can be than its type)
            if binding.kind == VARIABLE and binding.value is not None:
                return None
            return Type(binding.annotation[0], self.path, {})
        if len(binding.declared) == 1 and not binding.stars and not binding.index:
            return Type(binding.declared[0][0], self.path, {})
        if binding.is_first_param:
            owner = enclosing_class(binding.scope)
            decorators = binding.scope.owner.decorators
            if owner is not None and owner.kind == UNION and not any(part and part[-1].is_name("classmethod", "staticmethod") for part in decorators):
                return self.class_alternatives(Found(self.path, owner))
            return None
        if binding.field_of is not None and not binding.index:
            items, _, field = binding.field_of
            found = self.class_at(items)
            if isinstance(found, Found) and found.binding.kind == DATA and not found.binding.has_patterns:
                params = [param for i, param in enumerate(found.binding.params or ()) if field in (i, param.name)]
                if len(params) == 1 and params[0].annotation is not None and not params[0].stars:
                    return Type(params[0].annotation[0], found.path, {})
        return None

    # ------------------------------------------------------------------ what's missing

    def missing(self, rows, types, depth):
        """Find what none of the given rows (lists of patterns) handle, as rows of what's missing, where the types (each a Type,
        Alternatives, or None) are what the columns are declared to be."""
        self.steps += 1
        if self.steps > MAX_STEPS or self.resolver.out_of_time():
            raise TooMany()
        if not types:
            return [] if rows else [[]]
        rows = [expanded for row in rows for expanded in expand_or(row)]
        rows = [row for row in rows if row[0] != NOTHING]
        heads = [head for row in rows if row[0] != ANYTHING for head in (row[0][1] if row[0][0] == "not" else [row[0]])]
        alternatives = types[0] if isinstance(types[0], Alternatives) else self.alternatives(types[0])
        found = list(alternatives.found)
        envs = alternatives.envs
        others = []
        if not alternatives.is_exact:
            for union in self.unions_in(heads):
                known = self.class_alternatives(union)
                found += [pattern for pattern in known.found if not any(same_head(pattern, other) for other in found)]
            for head in heads:
                if head[0] == "member":
                    found += [member for member in self.class_alternatives(head[1]).found if not any(same_head(member, other) for other in found)]
        for head in heads:
            # (what the cases handle that isn't something that there has to be a case for)
            if not any(self.handles(head, other) for other in found) and not any(same_head(head, other) for other in others):
                others.append(head)
        results = []
        if not heads:
            rest = self.missing([row[1:] for row in rows], types[1:], depth)
            results += [[ANYTHING] + row for row in rest if not found or any(is_known_missing(pattern) for pattern in row)]
            if len(results) == len(rest):
                return results
        for alternative in found + others:
            is_closed = len(found) > 1 and alternative in found
            # (nothing has to be said about what it is if it's known to be that, or it's not known that it could be anything else)
            is_only = alternatives.is_exact and len(found) == 1 and alternative is found[0] or alternative in others and alternative[0] != "literal"
            missing = self.missing_of(alternative, is_closed, is_only, rows, types, envs, alternatives.elements, depth)
            results += [row for row in missing if not any(is_part_of(row, other) for other in results)]
        # (like type checkers, assume that there's nothing else that something could be, if it isn't known what it is, unless
        #  there can't possibly be a case for everything)
        if not alternatives.is_exact and not found and any(head[0] == "literal" and re.match(r"[-\d.b\"]", head[1]) for head in heads):
            results += [[ANYTHING] + row for row in self.missing([row[1:] for row in rows if row[0] == ANYTHING], types[1:], depth)]
        return results

    def missing_of(self, alternative, is_closed, is_only, rows, types, envs, elements, depth):
        """Find what none of the rows handle whose first column is the given alternative (which is the only one there is, if is_only)."""
        fields = []  # what to look at in it, and
        field_types = []  # their Types
        rows = [row for row in rows if row[0] == ANYTHING or self.handles(row[0], alternative)]
        patterns = [row[0] for row in rows]
        if alternative[0] == "class":
            for pattern in patterns:
                if pattern[0] == "class" and key_of(pattern[1]) == key_of(alternative[1]):
                    fields += [field for field in pattern[2] if field not in fields]
            if fields and alternative[1].binding.kind == DATA:
                names, _ = fields_of(alternative[1].binding)
                fields = [name for name in names if name in fields]
                env = envs.get(key_of(alternative[1]), {})
                for name in fields:
                    param = next((param for param in alternative[1].binding.params or () if param.name == name), None)
                    known = param is not None and param.annotation is not None and not param.stars and not alternative[1].binding.has_patterns
                    field_types.append(Type(param.annotation[0], alternative[1].path, env) if known else None)
        elif alternative[0] == "sequence":
            fields = list(range(len(alternative[1])))
            field_types = elements if elements is not None and len(elements) == len(fields) else [None] * len(fields)
        if depth <= 0:
            # (only what handles all of it counts)
            rows = [row for row, pattern in zip(rows, patterns) if pattern[0] not in ("class", "sequence") or all(part == ANYTHING for part in parts_of(pattern))]
            fields, field_types = [], []

        new_rows = []
        for row in rows:
            pattern = row[0]
            if pattern[0] != alternative[0] or pattern[0] == "class" and key_of(pattern[1]) != key_of(alternative[1]):
                parts = [ANYTHING] * len(fields)
            elif pattern[0] == "class":
                parts = [pattern[2].get(field, ANYTHING) for field in fields]
            else:
                parts = [pattern[1][field] for field in fields]
            new_rows.append(parts + row[1:])
        results = []
        for row in self.missing(new_rows, list(field_types) + types[1:], depth - 1 if fields else depth):
            parts, rest = row[:len(fields)], row[len(fields):]
            if alternative[0] == "class":
                missing = ("class", alternative[1], dict((field, part) for field, part in zip(fields, parts) if part != ANYTHING), is_closed)
            elif alternative[0] == "sequence":
                missing = ("sequence", parts if fields else list(alternative[1]), is_closed)
            else:
                missing = alternative + (is_closed,)
            if is_only and not nested([missing]):
                missing = ANYTHING
            results.append([missing] + rest)
        return results

    def handles(self, pattern, alternative):
        """Whether a pattern is for things like the given alternative (whatever's in their fields)."""
        if pattern[0] == "not":
            return not any(self.handles(part, alternative) or self.handles(alternative, part) for part in pattern[1])
        if same_head(pattern, alternative):
            return True
        kinds = pattern[0], alternative[0]
        if kinds == ("class", "class"):
            # (with a subclass, there could be others, or it could be that the class itself is never used)
            value, other = Class(pattern[1].path, pattern[1].binding, {}), Class(alternative[1].path, alternative[1].binding, {})
            return any(isinstance(base, Class) and key_of(base) == key_of(value) for base in self.superclasses(other)) or any(
                isinstance(base, Class) and key_of(base) == key_of(other) for base in self.superclasses(value)
            )
        if kinds == ("class", "member"):
            return key_of(pattern[1]) == key_of(alternative[1])
        if kinds in (("external", "class"), ("external", "member")):
            return any(
                isinstance(base, External) and (last_name(base) == pattern[1] or last_name(base).startswith(("Int", "Str")))
                for base in self.superclasses(alternative[1])
            )
        if kinds == ("external", "literal"):
            return {"True": "bool", "False": "bool"}.get(alternative[1]) == pattern[1] or pattern[1] == "int" and alternative[1] in ("True", "False") or (
                pattern[1] in ("str", "bytes") and alternative[1][:1] in "'\"b" or pattern[1] in ("int", "float") and alternative[1][:1] not in "'\"b"
            )
        if kinds == ("external", "external"):
            return (pattern[1], alternative[1]) == ("int", "bool")
        if pattern[0] == "sequence":
            # (data types are sequences too, and so is anything else that's registered as one)
            return alternative[0] in ("class", "external")
        return False

    def unions_in(self, heads):
        """The smallest unions that the given patterns are for the variants of."""
        chains = []
        for head in heads:
            if head[0] == "class":
                chain = self.unions_of(head[1])
                if chain:
                    chains.append(chain)
        unions = []
        while chains:
            root = key_of(chains[0][-1])
            related = [chain for chain in chains if key_of(chain[-1]) == root]
            chains = [chain for chain in chains if key_of(chain[-1]) != root]
            unions.append(next(union for union in related[0] if all(any(key_of(other) == key_of(union) for other in chain) for chain in related)))
        return unions

    # ------------------------------------------------------------------ blocks

    def missing_cases(self, block):
        """Find the cases that a Block is missing, as a list of lists of patterns (one for each argument of a case def, or for each
        item of what's matched if that's written as a tuple)."""
        if block.has_else:
            return []
        self.lengths = {}
        if block.kind == FUNCTION:
            return self.missing_function_cases(block)
        rows = []
        for case in block.cases:
            if case.has_guard or repeats_names(case.pattern):
                continue
            if case is block.cases[-1] and is_assert_never(case.statement, header_end(case.statement.items, 1, (":", "="))):
                continue
            rows.append([self.pattern(case.pattern)])
        if any(ANYTHING in expand_or(row)[0] for row in rows):
            return []
        subjects = block_subjects(block)
        if len(subjects) > 1:
            if any(part[0].is_op("*") for part in subjects):
                return []
            rows = [
                pattern[1] if pattern[0] == "sequence" and len(pattern[1]) == len(subjects) else [NOTHING] * len(subjects)
                for row in rows for pattern, in expand_or(row)
            ]
        found = self.find(rows, [self.type_of(part) for part in subjects])
        for i, part in enumerate(subjects):
            found = self.without_checked(found, block, part, i)
        return found

    def find(self, rows, types):
        """Find what none of the rows handle, going as deep into it as makes sense."""
        for depth in range(MAX_NESTING, -1, -1):
            self.steps = 0
            try:
                missing = self.missing(rows, types, depth)
            except TooMany:
                continue
            missing = [row for row in missing if any(is_known_missing(pattern) for pattern in row)]
            # (leaving out what something else that's missing is a more general form of)
            missing = [row for i, row in enumerate(missing) if not any(i != j and is_part_of(row, other) and (j < i or not is_part_of(other, row)) for j, other in enumerate(missing))]
            if depth > 0 and sum(1 for row in missing if nested(row)) > MAX_NESTED_CASES:
                continue
            # (the last items of each case can be left to whoever fills it in too)
            for size in range(len(types) - 1, 0, -1):
                if len(missing) <= MAX_COMBINED_CASES:
                    break
                missing = unique_patterns(row[:size] + [ANYTHING] * (len(types) - size) for row in missing)
            return missing if all(any(is_known_missing(pattern) for pattern in row) for row in missing) else []
        return []

    def missing_function_cases(self, block):
        is_method = bool(block.outer) and is_class(block.outer[-1])
        cases = []  # (the patterns of the positional parameters, how many don't have a default, whether it takes more)
        for i, case in enumerate(block.cases):
            if i == len(block.cases) - 1 and is_assert_never(case.statement, find_op(case.statement.items, (":", "="), 2)):
                continue
            patterns, required, more = self.parameters(case.params)
            if case.has_guard or repeats_names(case.params):
                patterns = [NOTHING] * max(len(patterns), 1)
            cases.append((patterns, required, more))
        signatures = []
        for statement in block.signatures:
            signature = self.signature_types(statement.items[1].items, is_method)
            if signature is None:
                return []
            signatures.append(signature)
        if not signatures:
            counts = unique_patterns(len(patterns) for patterns, required, more in cases if not more and required == len(patterns))
            signatures = [([None] * count, count) for count in counts]
        found = []
        for types, required in signatures:
            for count in range(max(required, 1), len(types) + 1):
                rows = []
                for patterns, case_required, more in cases:
                    if case_required <= count and (count <= len(patterns) or more):
                        rows.append((patterns + [ANYTHING] * count)[:count])
                if not rows and block.signatures:
                    continue
                if any(all(pattern == ANYTHING for pattern in row) for row in rows):
                    continue
                found += [row for row in self.find(rows, types[:count]) if row not in found]
        return found

    def parameters(self, items):
        """The patterns of a case's positional parameters, how many of them don't have a default, and whether it takes more."""
        patterns = []
        required = 0
        for part in comma_parts(items):
            if part[0].is_op("**"):
                continue
            if part[0].is_op("*"):
                if len(part) == 1:  # (keyword-only parameters)
                    break
                return patterns, required, True
            if part[0].is_op("/"):
                continue
            part = skip_final(part)
            equals = find_op(part, ("=",))
            if equals is None:
                patterns.append(self.pattern(part))
                required = len(patterns)
            else:
                patterns.append(self.pattern(part[:equals]))
        return patterns, required, False

    def signature_types(self, items, is_method):
        """The Types of the positional parameters in a type(...) signature, and how many of them are required."""
        types = []
        required = 0
        for i, part in enumerate(comma_parts(items)):
            if part[0].is_op("**"):
                continue
            if part[0].is_op("*"):
                if len(part) == 1:
                    break
                return None
            if part[0].is_op("/"):
                continue
            part = skip_final(part)
            equals = find_op(part, ("=",))
            colon = find_op(part, (":",))
            if colon is not None:
                types.append(Type(part[colon + 1:equals], self.path, {}))
            else:
                binding = next((use.info for use in self.scopes.uses.get(part[0].line, ()) if use.kind == BIND and use.col == part[0].col), None)
                types.append(self.type_of_bindings([binding]) if i == 0 and is_method and binding is not None else None)
            if equals is None:
                required = len(types)
        return types, required

    def without_checked(self, found, block, subject, column):
        """Leave out what code before a match could have already ruled out, by checking what's being matched for it."""
        name = subject[0].text if subject[0].kind == NAME else None
        if name is None or not found:
            return found
        mentioned = set()
        checked_none = False
        for statement in earlier_checks(block):
            condition = flatten(statement.items)
            if not any(item.kind == NAME and item.text == name for item in condition):
                continue
            checked_none = True
            mentioned.update(item.text for item in condition if item.kind == NAME)
            for child in statement.children if statement.items[-1].is_op(":") and match_index(statement.items) is not None else ():
                mentioned.update(item.text for item in flatten(child.items) if item.kind == NAME)
        if not checked_none:
            return found

        def is_checked(pattern):
            if pattern[0] == "none":
                return True
            if pattern[0] == "class":
                names = [pattern[1].binding.name] + [union.binding.name for union in self.unions_of(pattern[1])]
                return not mentioned.isdisjoint(names)
            return pattern[0] in ("literal", "external", "member") and pattern[-2] in mentioned

        return [row for row in found if not is_checked(row[column])]


def block_subjects(block):
    """The expressions that a match matches (more than one if it's written as a tuple)."""
    whole = block.value[0].items if is_sequence(block.value) else block.value
    parts = comma_parts(whole)
    return parts if len(parts) > 1 else [block.value]


def is_class(statement):
    """Whether a statement is a class, data, or union statement, or the with: block of a union."""
    return any(item.is_name("class", "data", "union") for item in statement.items[:3]) or len(statement.items) == 2 and statement.items[0].is_name("with")


def earlier_checks(block):
    """The conditions that are checked, in the same function, before a Block is reached."""
    function_index = max([i for i, statement in enumerate(block.outer) if any(item.is_name("def") for item in statement.items)] or [0])
    line = block.statement.items[0].line
    outer = block.outer[function_index:]
    todo = [outer[0]] if outer else block.siblings
    todo = list(todo)
    while todo:
        statement = todo.pop()
        if statement.items[0].line >= line:
            continue
        if statement.items[0].is_name("if", "elif", "while", "assert", "match") or match_index(statement.items) is not None and statement is not outer[:1]:
            yield statement
        todo += statement.children


def split_at_names(items, *texts):
    """Split items at each of the given keywords."""
    parts = [[]]
    for item in items:
        if item.is_name(*texts):
            parts.append([])
        else:
            parts[-1].append(item)
    return parts


def string_value(text):
    """A string literal in the form that all of the ones that are the same have (if they don't have any escapes in them)."""
    m = re.match(r"([uUrRbB]*)('''|\"\"\"|'|\")(.*)\2\Z", text, re.S)
    if m is None:
        return text
    prefix = "b" if "b" in m.group(1).lower() else ""
    return prefix + '"' + m.group(3).replace("\\'", "'").replace('"', '\\"' if '\\"' not in m.group(3) else '"') + '"'


def type_params_in(scope):
    """The names of the type parameters that a scope is for, in order."""
    if scope is None or scope.kind != "type params":
        return []
    bindings = [bindings[0] for bindings in scope.bindings.values() if bindings[0].kind == TYPE_PARAM]
    return [binding.name for binding in sorted(bindings, key=lambda binding: binding.position())]


def unique_patterns(patterns):
    found = []
    for pattern in patterns:
        if pattern not in found:
            found.append(pattern)
    return found


def combine(alternatives):
    """Combine the Alternatives of each part of a union type."""
    found, is_exact, envs, elements = [], True, {}, None
    for each in alternatives:
        found += [pattern for pattern in each.found if not any(same_head(pattern, other) for other in found)]
        is_exact = is_exact and each.is_exact
        envs.update(each.envs)
        elements = elements or each.elements
    return Alternatives(tuple(found), is_exact, envs, elements)


def same_head(pattern, other):
    """Whether two patterns are for the same kind of thing, whatever's in it."""
    if pattern[0] != other[0]:
        return False
    if pattern[0] in ("class", "member"):
        return key_of(pattern[1]) == key_of(other[1]) and (pattern[0] == "class" or pattern[2] == other[2])
    if pattern[0] == "sequence":
        return len(pattern[1]) == len(other[1])
    return pattern[0] != "literal" and pattern[0] != "external" or pattern[1] == other[1]


def parts_of(pattern):
    """The patterns of what's in something."""
    if pattern[0] == "class":
        return list(pattern[2].values())
    return pattern[1] if pattern[0] == "sequence" else []


def expand_or(row):
    """Get the rows for each alternative of the first pattern of a row."""
    if row[0][0] != "or":
        return [row]
    return [expanded for pattern in row[0][1] for expanded in expand_or([pattern] + row[1:])]


def is_part_of(row, other):
    """Whether everything that a row is for is something that another row is for too."""
    for pattern, more in zip(row, other):
        if more == ANYTHING:
            continue
        if pattern == ANYTHING or not same_head(pattern, more):
            return False
        if pattern[0] == "class":
            if not all(is_part_of([pattern[2].get(field, ANYTHING)], [part]) for field, part in more[2].items()):
                return False
        elif pattern[0] == "sequence" and not is_part_of(pattern[1], more[1]):
            return False
    return True


def is_known_missing(pattern):
    """Whether something that's missing has something in it that there's a limited number of alternatives to."""
    if pattern == ANYTHING:
        return False
    return pattern[-1] is True or any(is_known_missing(part) for part in parts_of(pattern))


def nested(row):
    """Whether something in what's missing has something in it that says what it is."""
    return any(part != ANYTHING for pattern in row for part in parts_of(pattern))


def repeats_names(items):
    """Whether a pattern binds the same name twice, so that it checks that they're equal."""
    names = []

    def look(items, in_class=False):
        for i, item in enumerate(items):
            following = items[i + 1] if i + 1 < len(items) else None
            if item.is_op("|") or item.is_name("or"):
                # (each alternative can bind the same names)
                return False
            if item.kind == GROUP:
                if look(item.items):
                    return True
            elif item.kind == NAME and item.text != "_" and (item.escaped or item.text not in KEYWORDS) and not (
                following is not None and (following.is_op(".", "=") or following.is_group("(")) or i and items[i - 1].is_op(".", "==", "`")
            ):
                if item.text in names:
                    return True
                names.append(item.text)
        return False

    return look(items)


# -----------------------------------------------------------------------------------------------------------------------
# WRITING CASES:
# -----------------------------------------------------------------------------------------------------------------------


class CannotWrite(Exception):
    """Raised when there's no good way to refer to something from where it's needed."""


class CaseWriter(object):
    """Writes the cases that a Block is missing, like its other cases."""

    def __init__(self, finder, block, lines):
        self.finder = finder
        self.block = block
        self.lines = lines
        self.imports = []  # the (module, name)s to import
        # the case to write the others like, which is the last one, unless that's what's left for assert_never
        self.last = block.cases[-1]
        self.before = None
        if len(block.cases) > 1 and is_assert_never(self.last.statement, find_op(self.last.statement.items, (":", "="), 2)):
            self.last, self.before = block.cases[-2], self.last
        # (a name that's used in the cases, or else in the header, whose scope the new cases are also in)
        uses = [use for first, last in reversed(block.header_lines()) for line in range(first, last + 1) for use in finder.scopes.uses.get(line, ())]
        self.use = next((use for use in uses if use.kind in (REF, ATTR)), uses[-1] if uses else None)
        self.inside = [(case.statement.items[0].line, last_line(case.statement)) for case in block.cases]

    # ------------------------------------------------------------------ names

    def callees(self):
        """The (dotted) names of the classes and enum members in the patterns of the block's cases."""
        for case in self.block.cases:
            for items in item_lists(case.pattern if case.pattern is not None else case.params):
                for i, item in enumerate(items):
                    if item.kind == NAME and not (i + 1 < len(items) and items[i + 1].is_op(".")):
                        start = i
                        while start > 1 and items[start - 1].is_op(".") and items[start - 2].kind == NAME:
                            start -= 2
                        if start < i or i + 1 < len(items) and items[i + 1].is_group("("):
                            yield items[start:i + 1]

    def name_of(self, found):
        """What to call a class from the workspace in the block."""
        finder = self.finder
        name = found.binding.name
        if self.use is None:
            raise CannotWrite()
        scope = self.use.scope
        known = finder.resolver.named(finder.path, name, scope, (self.use.line, self.use.col), self.use.suite)
        if any(isinstance(result, Found) and result.binding is not None and key_of(result) == key_of(found) for result in known):
            return name
        # (as with the others, if they're gotten from a module, or imported under other names)
        for callee in self.callees():
            for part in (callee, callee[:-2]):
                other = finder.class_at(part) if part else None
                if isinstance(other, Found) and key_of(other) == key_of(found):
                    return "".join(item.text for item in part)
            other = finder.class_at(callee)
            if isinstance(other, Found) and len(callee) > 1:
                prefix = callee[:-2]
                use = finder.scopes.use_at(prefix[0].line, prefix[0].col)
                values = finder.resolver.infer(prefix, finder.path, use.scope, use.suite) if use is not None else []
                if any(key_of(result) == key_of(found) for value in values for result in finder.resolver.member(value, name) if isinstance(result, Found) and result.binding is not None):
                    return "".join(item.text for item in prefix) + "." + name
        names = [union.binding.name for union in finder.unions_of(found)] + ["".join(item.text for item in callee) for callee in self.callees()]
        for bindings in finder.scopes.module.bindings.values():
            for binding in bindings:
                if binding.kind == IMPORT and binding.imported == name and binding.name != name:
                    targets = finder.resolver.follow(Found(finder.path, binding))
                    if any(isinstance(result, Found) and result.binding is not None and key_of(result) == key_of(found) for result in targets):
                        return binding.name
        if known or finder.resolver.star_externals(finder.path, scope, name):
            raise CannotWrite()
        for other_name in names:
            for binding in finder.scopes.module.bindings.get(other_name, ()):
                if binding.kind == IMPORT and binding.imported is not None:
                    source = finder.resolver.modules.find(binding.module, finder.path)
                    exported = finder.resolver.exported(source, name) if source is not None else []
                    if any(isinstance(result, Found) and result.binding is not None and key_of(result) == key_of(found) for result in exported):
                        if (binding.module, name) not in self.imports:
                            self.imports.append((binding.module, name))
                        return name
        raise CannotWrite()

    def variable(self, name, taken):
        """What to call a variable for something called name, given the names that are already in the same pattern."""
        candidate = name
        count = 1
        while candidate in taken or candidate in KEYWORDS or is_builtin_type(candidate) or self.is_used(candidate):
            count += 1
            candidate = name + ("_" if name[-1:].isdigit() else "") + str(count)
        taken.append(candidate)
        return ("\\" if candidate in all_builtins and candidate not in unshadow_checked_builtins else "") + candidate

    def is_used(self, name):
        """Whether binding a name in a new case could change what it is somewhere else."""
        if self.block.kind == FUNCTION or self.use is None:
            return False
        scopes = self.finder.scopes
        binder = self.use.scope.binder()
        start, end = self.inside[0][0], self.inside[-1][1]
        for uses in scopes.uses.values():
            for use in uses:
                if use.name != name or use.kind != REF or binder not in scope_chain(use.scope):
                    continue
                found = scopes.definitions(use)
                if found and found[0].scope is not binder:
                    if binder in scope_chain(found[0].scope):
                        continue
                    return True
                # (is it always given another value between there and here?)
                suites = use.suite.chain()
                if use.scope.binder() is not binder or not any(
                    binding.suite in suites and not (binding.line < start and use.line > end) for binding in found
                ):
                    return True
        return False

    # ------------------------------------------------------------------ patterns

    def pattern(self, pattern, taken, name="_"):
        """Write a pattern, given what to call it if it matches anything."""
        if pattern == ANYTHING:
            return "_" if name == "_" else self.variable(name, taken)
        kind = pattern[0]
        if kind == "none":
            return "None"
        if kind == "literal":
            text = pattern[1]
            if text.endswith('"') and "'" not in text and "\\" not in text and any("'" in item.text for item in self.strings()):
                text = text.replace('"', "'")
            return text
        if kind == "external":
            return pattern[1] + "()"
        if kind == "member":
            return self.name_of(pattern[1]) + "." + pattern[2]
        if kind == "sequence":
            return "(" + ", ".join(self.pattern(part, taken) for part in pattern[1]) + ("," if len(pattern[1]) == 1 else "") + ")"
        _, found, fields = pattern[:3]
        args = []
        if found.binding.kind == DATA:
            names, starred = fields_of(found.binding)
            args = [("*" if field == starred else "") + self.pattern(fields.get(field, ANYTHING), taken, field) for field in names]
        return self.name_of(found) + "(" + ", ".join(args) + ")"

    def strings(self):
        for case in self.block.cases:
            for item in flatten(case.pattern if case.pattern is not None else case.params):
                if item.kind == STRING:
                    yield item

    def argument_names(self, size):
        """What the arguments of a case def are called where they can be anything."""
        names = ["_"] * size
        for statement in self.block.signatures + [case.statement for case in reversed(self.block.cases)]:
            parts = comma_parts(statement.items[1].items)
            for i, part in enumerate(parts[:size]):
                part = skip_final(part)
                if names[i] == "_" and part[0].kind == NAME and (len(part) == 1 or part[1].is_op(":", "=")) and part[0].text not in KEYWORDS:
                    names[i] = part[0].text
        return names

    def row(self, row):
        """Write the patterns of a case."""
        taken = []
        if self.block.kind == FUNCTION:
            names = self.argument_names(len(row))
            return "(" + ", ".join(self.pattern(pattern, taken, name) for pattern, name in zip(row, names)) + ")"
        if len(row) == 1:
            return self.pattern(row[0], taken)
        text = ", ".join(self.pattern(pattern, taken) for pattern in row)
        pattern = next((case.pattern for case in self.block.cases if is_sequence(case.pattern)), None)
        if pattern is not None:
            return pattern[0].text + text + {"(": ")", "[": "]"}[pattern[0].text]
        return text

    # ------------------------------------------------------------------ cases

    def indent(self, line):
        text = self.lines[line]
        return text[:len(text) - len(text.lstrip())]

    def body_indent(self):
        """The indentation of the bodies of the cases."""
        for case in [self.last] + self.block.cases:
            if case.statement.children:
                return self.indent(case.statement.children[0].items[0].line)
        indent = self.indent(self.last.statement.items[0].line)
        outer = self.indent(self.block.statement.items[0].line)
        return indent + (indent[len(outer):] if indent.startswith(outer) and indent != outer else "    ")

    def write(self, rows):
        """Write cases, as (what each one is for, their code, and the line that they go before)."""
        first = self.last.statement.items
        indent = self.indent(first[0].line)
        patterns = [self.row(row) for row in rows]
        keyword = first[0].text
        if self.block.kind == FUNCTION:
            keyword += " " * (first[1].col - first[0].col - len(first[0].text)) if first[1].line == first[0].line else ""
        else:
            keyword += " "
        placeholder = EXPRESSION_PLACEHOLDER if self.last.separator == "=" else STATEMENT_PLACEHOLDER
        separator = " =" if self.last.separator == "=" else ":"
        gap = "\n" if self.has_blank_lines() else ""
        code = ""
        for pattern in patterns:
            code += indent + keyword + pattern + separator
            code += " " + placeholder if self.last.body else "\n" + self.body_indent() + placeholder
            code += "\n"
            if pattern is not patterns[-1]:
                code += gap
        if self.before is not None:
            line = self.before.statement.items[0].line
            # (going before any comments about it)
            while line > 0 and self.lines[line - 1].lstrip().startswith("#") and line - 1 > last_line(self.last.statement):
                line -= 1
            return patterns, code + gap, line
        line = last_line(self.last.statement)
        # (what's in a case can end with a comment)
        for i in range(line + 1, len(self.lines)):
            text = self.lines[i].strip()
            if text and not (text.startswith("#") and len(self.indent(i).expandtabs(4)) > len(indent.expandtabs(4))):
                break
            if text:
                line = i
        return patterns, gap + code, line + 1

    def has_blank_lines(self):
        """Whether there are blank lines between the cases."""
        cases = self.block.cases
        if len(cases) < 2:
            return False
        index = cases.index(self.last)
        if index == 0:
            index = 1
        between = self.lines[last_line(cases[index - 1].statement) + 1:cases[index].statement.items[0].line]
        return any(not line.strip() for line in between)


def scope_chain(scope):
    """A scope, and the ones that it's in."""
    while scope is not None:
        yield scope
        scope = scope.parent


def item_lists(items):
    """Get items, and everything that's in brackets in it."""
    yield items
    for item in items:
        if item.items:
            for found in item_lists(item.items):
                yield found


def describe_cases(block, patterns):
    """What to call an action that adds cases with the given patterns."""
    if len(patterns) > 3:
        return "Add the " + str(len(patterns)) + " missing cases"
    if block.kind == FUNCTION:
        patterns = ["case" + pattern for pattern in patterns]
    names = (", ".join(patterns[:-1]) + " and " if len(patterns) > 1 else "") + patterns[-1]
    return "Add the missing " + ("" if block.kind == FUNCTION else "case " if len(patterns) == 1 else "cases ") + names

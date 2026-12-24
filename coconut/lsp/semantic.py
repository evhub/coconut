#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Semantic tokens for the language server: what each name in a Coconut file is, for coloring it.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import builtins
import inspect
import os
import re
import time

from coconut.constants import all_builtins, reserved_vars
from coconut.lsp.imports import standard_kinds
from coconut.lsp.resolve import (
    Class,
    Found,
    is_property,
    is_standard_module,
)
from coconut.lsp.scopes import (
    ATTR,
    BIND,
    CLASS,
    CUSTOM_OP,
    DATA,
    DEF,
    DEF_MODIFIERS,
    FIELD,
    IMPORT,
    IMPORTED,
    KEYWORD_ARG,
    MODULE,
    NAME,
    PARAM,
    REF,
    TYPE,
    TYPE_PARAM,
    UNION,
    VARIABLE,
    Binding,
)

# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

TOKEN_TYPES = (
    "namespace", "type", "class", "enum", "struct", "typeParameter", "parameter", "variable", "property", "enumMember", "function", "method", "keyword",
    "modifier", "operator",
)
# (declaring, which is for keywords that start a definition, such as data, isn't in LSP; themes color those keywords differently,
#  so editors have to be told how to)
TOKEN_MODIFIERS = ("declaration", "readonly", "async", "defaultLibrary", "declaring")

_TYPE_NUMBERS = dict((name, i) for i, name in enumerate(TOKEN_TYPES))
_MODIFIER_BITS = dict((name, 1 << i) for i, name in enumerate(TOKEN_MODIFIERS))

DECLARATION, READONLY, ASYNC, DEFAULT_LIBRARY, DECLARING = (_MODIFIER_BITS[name] for name in TOKEN_MODIFIERS)

# words that are only sometimes keywords (the rest always are, so they don't need to be found)
SOFT_KEYWORDS = frozenset(reserved_vars)

# how long to spend on finding what's imported from other files (in seconds)
MAX_RESOLVE_TIME = 0.5

# how long what was found in other files is used for without checking it again, and how long to spend on checking it again at once
RECHECK_AFTER = 10.0
MAX_RECHECK_TIME = 0.02

# how the resolver writes what's in modules outside of the workspace, and instances of built-in types
_external_module_regex = re.compile(r"import ([\w.]+) as _m\Z", re.U)
_LITERAL_TYPES = {"''": str, "b''": bytes, "[]": list, "()": tuple, "{}": dict, "{0}": set, "0": int, "0.0": float}

_astral_regex = re.compile("[\U00010000-\U0010FFFF]")
_constant_regex = re.compile(r"[A-Z][A-Z\d_]+\Z")


# -----------------------------------------------------------------------------------------------------------------------
# FINDING TOKENS:
# -----------------------------------------------------------------------------------------------------------------------


class Highlighter(object):
    """Finds what each name in a file is."""

    def __init__(self, resolver, path, cache=None):
        self.resolver = resolver
        self.path = path
        self.scopes = resolver.files.get(path)
        self.cache = cache if cache is not None else {}  # what's been found in other files, as key -> (when, token type and modifiers)
        self.start_time = time.time()
        self.time_spent = 0.0  # on finding things in other files
        self.is_partial = False  # whether there wasn't enough time to find everything

    def is_out_of_time(self):
        if not self.is_partial:
            self.is_partial = time.time() - self.start_time > MAX_RESOLVE_TIME
        return self.is_partial

    def cached(self, key, find, *args):
        """Get what something in another file is from the cache, or else by calling a function."""
        cached = self.cache.get(key)
        if cached is not None and (self.start_time - cached[0] < RECHECK_AFTER or self.time_spent > MAX_RECHECK_TIME):
            return cached[1]
        started = time.time()
        if cached is None and self.is_out_of_time():
            return None
        self.cache[key] = started, None  # (if it depends on itself)
        self.cache[key] = started, find(*args)
        self.time_spent += time.time() - started
        return self.cache[key][1]

    # ------------------------------------------------------------------ bindings

    def binding_kind(self, binding, path=None):
        """The token type and modifiers of what a Binding is, or None if that isn't known."""
        kind = binding.kind
        if kind == DEF:
            is_method = binding.scope is not None and binding.scope.kind == "class"
            if is_method and any(is_property(decorator) for decorator in binding.decorators):
                return "property", 0
            return "method" if is_method else "function", ASYNC if binding.is_async else 0
        if kind == PARAM:
            # (self and cls are left to how editors already color them)
            return ("parameter", 0) if binding.name not in ("self", "cls") else None
        if kind == VARIABLE:
            scope = binding.scope
            if scope is not None and scope.kind == "class":
                if scope.owner is not None and self.is_enum(scope.owner, path or self.path) and binding.function is None:
                    return "enumMember", READONLY
                return "property", 0
            return "variable", READONLY if _constant_regex.match(binding.name) else 0
        if kind in (CLASS, DATA) and any(isinstance(base, Binding) for base in binding.bases):
            return "enumMember", 0  # (a variant of a union)
        if kind == CLASS:
            return "enum" if self.is_enum(binding, path or self.path) else "class", 0
        if kind == IMPORT:
            return self.import_kind(binding, path or self.path)
        return {DATA: "struct", UNION: "enum", FIELD: "property", TYPE: "type", TYPE_PARAM: "typeParameter"}[kind], 0

    def is_enum(self, binding, path):
        return binding.kind == CLASS and bool(binding.bases) and self.resolver.is_enum(Class(path, binding, {}))

    def import_kind(self, binding, path):
        """What an import gets."""
        return self.cached((path, binding.module, binding.imported), self.imported_kind, binding, path)

    def imported_kind(self, binding, path):
        results = self.resolver.follow(Found(path, binding))
        for result in results:
            if isinstance(result, Found) and (result.binding is None or result.binding.kind != IMPORT):
                return self.result_kind(result)
        if results and binding.module and not binding.module.startswith("."):
            return self.external_kind(binding.module, binding.imported)
        return None

    def external_kind(self, module, name):
        """What something from outside of the workspace is, going by the source of the module that it's in."""
        if name is None:
            return "namespace", 0
        key = module, name
        if key not in self.cache:
            top = module.split(".")[0]
            if is_standard_module(top):
                kind = standard_kinds(module).get(name)
            else:
                kind = None
                for base in self.resolver.modules.package_dirs:
                    source = os.path.join(base, *module.split("."))
                    if os.path.isdir(os.path.join(source, name)):
                        kind = "namespace"
                    for path in (source + ".py", source + ".pyi", os.path.join(source, "__init__.py"), os.path.join(source, "__init__.pyi")):
                        text = self.resolver.files.text(path) if kind is None and os.path.isfile(path) else None
                        definition = re.search(r"^(?:async[ \t]+)?(def|class)[ \t]+" + re.escape(name) + r"\b", text, re.M) if text else None
                        if definition is not None:
                            kind = "function" if definition.group(1) == "def" else "class"
            self.cache[key] = (kind, 0) if kind is not None else None
        return self.cache[key]

    def builtin_kind(self, name):
        """What a built-in (of Coconut's or Python's) is, which for a class is a type (as themes color built-in types that way) and for
        a constant is None (as those are left to what already colors None and True)."""
        if name not in all_builtins and (name.startswith("_") or not hasattr(builtins, name)):
            return None
        if name not in self.cache:
            kind = None
            stub = self.resolver.builtins_path
            for found in self.resolver.exported(stub, name) if stub is not None else ():
                if isinstance(found, Found) and found.binding is not None and found.binding.kind in (DEF, CLASS):
                    kind = "function" if found.binding.kind == DEF else "type"
                    break
            else:
                value = getattr(builtins, name, None)
                if inspect.isclass(value):
                    kind = "type"
                elif callable(value):
                    kind = "function"
                elif name.startswith("__"):
                    kind = "variable"
                elif value is None and not name.isupper():
                    kind = "type" if name[:1].isupper() else "function"
            self.cache[name] = (kind, DEFAULT_LIBRARY) if kind is not None else None
        return self.cache[name]

    # ------------------------------------------------------------------ uses

    def bindings_kind(self, bindings):
        """What a name that could be any of some Bindings is."""
        kinds = [self.binding_kind(binding) for binding in bindings]
        if not kinds:
            return None
        # (it can be imported in one place and None in another)
        return max(kinds, key=lambda kind: (kind is not None, kind is not None and kind[0] not in ("variable", "property")))

    def variable_kind(self, use):
        """What a variable is."""
        found = self.scopes.lookup(use.name, use.scope)
        if found:
            if any(binding.kind != found[0].kind for binding in found):
                found = self.scopes.find(use.name, use.scope, (use.line, use.col), use.suite) or found
            return self.bindings_kind(found)
        stars = []
        scope = use.scope
        while scope is not None:
            stars += scope.stars
            scope = scope.parent
        if stars:
            return self.cached((self.path, tuple(stars), use.name), self.starred_kind, use)
        return self.builtin_kind(use.name)

    def starred_kind(self, use):
        """What a name that could be from an import * is."""
        results = self.resolver.starred(self.path, use.scope, use.name)
        if results:
            return self.result_kind(results[0])
        if not self.resolver.star_externals(self.path, use.scope, use.name):
            return self.builtin_kind(use.name)
        return None

    def result_kind(self, result):
        """What a result of the resolver is."""
        if not isinstance(result, Found):
            return None
        return self.binding_kind(result.binding, result.path) if result.binding is not None else ("namespace", 0)

    def attribute_kind(self, use):
        """What an attribute is."""
        if use.info is None or self.is_out_of_time():
            return None
        self.resolver.more_time()
        kinds = set(self.member_kind(result) for result in self.resolver.definitions(self.path, use))
        return kinds.pop() if len(kinds) == 1 else None

    def member_kind(self, result):
        """What a result of the resolver for an attribute is."""
        if isinstance(result, Found):
            kind = self.result_kind(result)
            is_member = result.binding is not None and result.binding.scope is not None and result.binding.scope.kind == "class"
            return ("property", 0) if is_member and kind is not None and kind[0] in ("variable", "parameter") else kind
        imported = _external_module_regex.match(result.setup)
        owner, _, name = result.expr.rpartition(".")
        if imported is not None:
            return self.external_kind(imported.group(1), name) if owner == "_m" else ("namespace", 0) if name == "_m" else None
        owner = _LITERAL_TYPES.get(owner)
        if result.setup or owner is None or not hasattr(owner, name):
            return None
        return "method" if callable(getattr(owner, name)) else "property", 0

    def use_kind(self, use):
        """The token type and modifiers of a Use, or None if it isn't known what it is."""
        kind = use.kind
        if use.name == "_":
            return None
        if kind == BIND:
            found = self.binding_kind(use.info)
            return (found[0], found[1] | DECLARATION) if found is not None else None
        if kind == REF:
            return self.variable_kind(use)
        if kind == ATTR:
            return self.attribute_kind(use)
        if kind == MODULE:
            return "namespace", 0
        if kind == IMPORTED:
            return self.import_kind(use.info, self.path)
        if kind == KEYWORD_ARG:
            return "property" if use.in_pattern else "parameter", 0
        return None

    # ------------------------------------------------------------------ tokens

    def tokens(self):
        """Get the file's tokens, as (line, column, length, type, modifiers)s, in order."""
        found = {}
        for line in sorted(self.scopes.uses):
            for use in self.scopes.uses[line]:
                position = use.line, use.col
                if position in found and found[position][1] is not None:
                    continue
                kind = self.use_kind(use)
                found[position] = len(use.name), kind
        for token, kind in self.other_names(self.resolver.files.statements(self.path)):
            if token.kind == CUSTOM_OP or (token.line, token.col) not in found:
                found[token.line, token.col] = len(token.text), kind
        return [
            (line, col, length, _TYPE_NUMBERS[kind[0]], kind[1])
            for (line, col), (length, kind) in sorted(found.items()) if kind is not None
        ]

    def other_names(self, statements):
        """The custom operators and the words that could be keywords, with the token type and modifiers of each."""
        definitions = set((binding.line, binding.col) for binding in self.scopes.classes)
        blocks = [(statements, False)]
        while blocks:
            block, in_case_def = blocks.pop()
            for statement in block:
                if statement.children:
                    blocks.append((statement.children, is_case_def(statement.items)))
                todo = [statement.items]
                while todo:
                    items = todo.pop()
                    for i, token in enumerate(items):
                        if token.items is not None:
                            todo.append(token.items)
                        elif token.kind == CUSTOM_OP:
                            yield token, ("operator", 0)
                        elif token.kind == NAME and token.text in SOFT_KEYWORDS and not token.escaped:
                            if in_case_def and token is statement.items[0] and token.text == "case":
                                yield token, ("keyword", DECLARING)
                            elif in_case_def and token is statement.items[0] and token.text == "type":
                                yield token, ("modifier", 0)
                            else:
                                yield token, keyword_kind(items, i, definitions)


def is_case_def(items):
    """Whether these are the items of the first line of a case def."""
    def_index = after_modifiers(items, 0)
    return def_index < len(items) and items[def_index].is_name("def") and any(item.text == "case" for item in items[:def_index])


def after_modifiers(items, i):
    """The index of what's after the words from i on that can come before def."""
    while i < len(items) and items[i].is_name(*DEF_MODIFIERS):
        i += 1
    return i


def keyword_kind(items, i, definitions):
    """The token type and modifiers of the word at i, if it's a keyword, given where the names of the classes in the file are. They're
    what gets themes to color it like similar keywords: data and union like class, those that go before def like async, matches like
    in, and the rest like if."""
    text = items[i].text
    if text in ("data", "union", "type", "\u03bb"):
        return "keyword", DECLARING
    if text == "matches":
        return "operator", 0
    if text == "final":
        return "modifier", 0
    if text in DEF_MODIFIERS:
        end = after_modifiers(items, i)
        if end < len(items) and items[end].is_name("def"):
            return "modifier", 0
        if end < len(items) and items[end].is_name("data", "class", "union"):
            name = end + 2 if end + 2 < len(items) and items[end + 1].is_name("final") and items[end + 2].kind == NAME else end + 1
            if name < len(items) and (items[name].line, items[name].col) in definitions:
                return "modifier", 0
    return "keyword", 0


# -----------------------------------------------------------------------------------------------------------------------
# ENCODING:
# -----------------------------------------------------------------------------------------------------------------------


def changed_lines(old, new):
    """The range of lines that's different in two lists of lines, as (start, end in old, end in new)."""
    shortest = min(len(old), len(new))
    start = 0
    while start < shortest and old[start] == new[start]:
        start += 1
    end = 0
    while end < shortest - start and old[-1 - end] == new[-1 - end]:
        end += 1
    return start, len(old) - end, len(new) - end


def merged_marks(old_text, old_marks, new_text, new_marks):
    """What to show in a file that doesn't compile (or hasn't yet), as tuples that start with their line, given what there was when it
    last did, which is used for the lines that haven't changed since then (as something that's only halfway written can make
    everything after it look like something else)."""
    start, old_end, new_end = changed_lines(old_text.split("\n"), new_text.split("\n"))
    shift = new_end - old_end
    return (
        [mark for mark in old_marks if mark[0] < start]
        + [mark for mark in new_marks if start <= mark[0] < new_end]
        + [(mark[0] + shift,) + mark[1:] for mark in old_marks if mark[0] >= old_end]
    )


def encode_tokens(tokens, text, utf16=True):
    """Encode tokens for LSP, where each is relative to the one before it."""
    data = []
    lines = text.split("\n") if utf16 and _astral_regex.search(text) else None
    last_line = last_col = 0
    for line, col, length, kind, modifiers in tokens:
        if lines is not None:
            before, name = lines[line][:col], lines[line][col:col + length]
            col += len(_astral_regex.findall(before))
            length += len(_astral_regex.findall(name))
        if line != last_line:
            last_col = 0
        data += (line - last_line, col - last_col, length, kind, modifiers)
        last_line, last_col = line, col
    return data


def token_edits(old, new):
    """The LSP edits that turn one list of encoded tokens into another."""
    start, old_end, new_end = changed_lines(old, new)
    if start == old_end and start == new_end:
        return []
    return [{"start": start, "deleteCount": old_end - start, "data": new[start:new_end]}]

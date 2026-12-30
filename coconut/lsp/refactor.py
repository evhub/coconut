#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Author: Claude
License: Apache 2.0
Description: Refactorings of Coconut code, which are offered as code actions.

None of them ever change what code does, so whenever that can't be shown from the source, they aren't offered.
Most of what can go wrong is evaluating something at another time, so an ExpressionParser makes the tokens of an
expression into Nodes that say in what order (and whether) their parts are evaluated, and a Refactorer uses that
and the scopes in scopes.py to find what could be affected.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
from bisect import bisect_left, bisect_right
from collections import OrderedDict

from coconut.lsp.scopes import (
    ARROWS,
    BIND,
    CONTINUATIONS,
    CUSTOM_OP,
    DEF,
    GROUP,
    IMPORT,
    KEYWORDS,
    LAMBDA_ARROWS,
    NAME,
    NUMBER,
    OP,
    OPERATOR_LEVELS,
    PARAM,
    REF,
    STRING,
    TYPE,
    TYPE_PARAM,
    VARIABLE,
    FileScopes,
    Token,
    end_of,
    end_of_statement,
    find_assignments,
    find_name,
    find_op,
    flatten,
    header_end,
    is_matches_section,
    is_update_section,
    is_value_end,
    start_of,
)

# -----------------------------------------------------------------------------------------------------------------------
# EXPRESSIONS:
# -----------------------------------------------------------------------------------------------------------------------

# how tightly each kind of expression binds, from the loosest up
LEVELS = (
    "lambda", "ternary", "or", "and", "not", "compare", "pipe", "compose", "coalesce", "infix", "dots", "chain",
    "|", "^", "&", "shift", "sum", "product", "unary", "power", "await", "atom",
)
LEVEL = dict((name, i) for i, name in enumerate(LEVELS))
ATOM = LEVEL["atom"]

# kinds of Nodes that code can be made of that nothing is known about
OPAQUE = "opaque"

# what evaluating something can do:
STABLE = 0  # nothing that anything else can notice, or that depends on when it happens (except for the names in it being assigned to)
READ = 1  # look at things that could change, such as attributes
ACT = 2  # anything

_AUGMENTED = frozenset((
    "+=", "-=", "*=", "/=", "//=", "%=", "**=", "@=", "&=", "|=", "^=", "<<=", ">>=", "??=", "|>=", "|*>=", "|**>=", "<|=", "<*|=", "<**|=",
    "|?>=", "|?*>=", "|?**>=", "<?|=", "<*?|=", "<**?|=", "..=", "..>=", "<..=", "..*>=", "<*..=", "..**>=", "<**..=", "..?>=", "<?..=",
    "..?*>=", "<*?..=", "..?**>=", "<**?..=", "::=",
))
# (which evaluate what's assigned to and then what's on the right, once)
_EAGER_AUGMENTED = frozenset(("+=", "-=", "*=", "/=", "//=", "%=", "**=", "@=", "&=", "|=", "^=", "<<=", ">>="))

# (what pipes treat differently from other functions)
_FUNCTION_SYNTAX = ("lambda", "def", "section", "implicit partial", "walrus", OPAQUE)

_CLOSING = {"(": ")", "[": "]", "{": "}"}

_LITERAL_NAMES = ("True", "False", "None")
_COMPARISONS = ("==", "!=", "<", ">", "<=", ">=", "\u2260", "\u2264", "\u2265")
_SECTION_OPS = ("+", "-", "*", "/", "//", "%", "**", "@", "&", "^", "<<", ">>") + _COMPARISONS[:6]


class Node(object):
    """An expression, or part of one."""
    __slots__ = ("kind", "items", "level", "parts", "operands", "ops", "callee", "args", "unordered", "inner", "params")

    def __init__(self, kind, items, level=ATOM, parts=(), operands=None, ops=(), callee=None, args=None, unordered=False, inner=None, params=None):
        self.kind = kind
        self.items = items
        self.level = level
        # the Nodes in it, in the order in which they're evaluated, as (Node, whether it's always evaluated, exactly once, when this is)
        self.parts = list(parts)
        self.operands = operands  # for operators, which can have more than two if they're left-associative
        self.ops = ops
        self.callee = callee  # for calls and partials (and for what comes before the . or [ of an attribute or index)
        self.args = args
        self.unordered = unordered  # whether the order in which its parts are evaluated isn't always the one that they're in
        self.inner = inner  # for parentheses, what's in them, and for lambdas, the body
        self.params = params  # for lambdas, the items of the parameters

    def __repr__(self):
        return "Node({k}, {i!r})".format(k=self.kind, i=self.items)

    @property
    def start(self):
        return start_of(self.items)

    @property
    def end(self):
        return end_of(self.items[-1:])

    def walk(self):
        """This and all of the Nodes in it."""
        yield self
        for part, _ in self.parts:
            for node in part.walk():
                yield node


class Arg(object):
    """An argument of a call (or of a partial)."""
    __slots__ = ("kind", "items", "node")

    def __init__(self, kind, items, node):
        self.kind = kind  # "", "*", "**", "=" (for a keyword argument), or "?"
        self.items = items
        self.node = node


def eager(nodes):
    return [(node, True) for node in nodes]


def later(nodes):
    return [(node, False) for node in nodes]


def opaque(items):
    return Node(OPAQUE, items, LEVEL["lambda"])


def split_commas(items):
    """Split items at commas, other than those in lambdas."""
    parts = [[]]
    lambdas = 0
    for i, item in enumerate(items):
        if item.is_name("def"):
            # (a statement lambda goes on to the end of whatever it's in)
            parts[-1] += items[i:]
            break
        if item.is_name("lambda", "\u03bb"):
            lambdas += 1
        elif item.is_op(":") and lambdas:
            lambdas -= 1
        if item.is_op(",") and not lambdas:
            parts.append([])
        else:
            parts[-1].append(item)
    if len(parts) > 1 and not parts[-1]:
        parts.pop()
    return parts


def is_comprehension(items):
    """Whether items are a comprehension without its brackets (where the only commas can be in what's assigned to)."""
    for_index = find_name(items, ("for",))
    return for_index is not None and len(split_commas(items[:for_index])) == 1


def ends_value(item):
    return is_value_end(item) or item.is_op("...")


def has_line_break(items):
    """Whether there's a line break between items (outside of any brackets in them)."""
    return any(items[i].end_position()[0] != items[i + 1].line for i in range(len(items) - 1))


class ExpressionParser(object):
    """Makes the items of expressions into Nodes. Anything it doesn't know becomes an opaque Node."""

    def __init__(self, char_at):
        self.char_at = char_at  # gets the character at a (line, col)

    def parse(self, items):
        """Parse an expression, or several with commas between them."""
        if not items:
            return opaque(items)
        parts = split_commas(items) if not is_comprehension(items) else [items]
        if len(parts) > 1 or any(item.is_op(",") for item in items[-1:]):
            return Node("commas", items, -1, eager(self.element(part) for part in parts if part))
        return self.expression(items)

    def element(self, items):
        """Parse something in a tuple, list, or set."""
        if items and items[0].is_op("*", "**"):
            return Node("star", items, -1, eager([self.expression(items[1:])]))
        return self.expression(items)

    def expression(self, items):
        if not items:
            return opaque(items)
        if len(items) > 1 and items[1].is_op(":=") and items[0].kind == NAME:
            return Node("walrus", items, -1, eager([self.expression(items[2:])]))
        if items[0].is_name("yield"):
            return opaque(items)
        for_index = find_name(items, ("for",))
        if for_index is not None:
            return self.comprehension(items, for_index)
        start = self.lambda_start(items)
        if start == 0:
            return self.function(items)
        if start is not None:
            last = items[-1]
            items = items[:start] + [Token(GROUP, "lambda", items[start].line, items[start].col, items[start:], end=last.end_position())]
        return self.ternary(items)

    # ------------------------------------------------------------------ lambdas

    @staticmethod
    def lambda_start(items):
        """Where the first lambda (which goes on to the end) starts."""
        for i, item in enumerate(items):
            if item.is_name("lambda", "\u03bb"):
                return i
            if item.is_name("def"):
                while i and items[i - 1].is_name("async", "match", "copyclosure"):
                    i -= 1
                return i
            if item.is_op(*(LAMBDA_ARROWS + ARROWS)):
                # (without a parameter, it's an implicit one)
                has_param = i and (items[i - 1].is_group("(") or items[i - 1].kind == NAME and is_value_end(items[i - 1]))
                return i - 1 if has_param else i
        return None

    def function(self, items):
        """Parse a lambda."""
        level = LEVEL["lambda"]
        if items[0].is_name("lambda", "\u03bb"):
            colon = header_end(items, 1)
            if colon is None:
                return opaque(items)
            params, body = items[1:colon], items[colon + 1:]
        elif items[0].is_op(*(LAMBDA_ARROWS + ARROWS)):
            params, body = None, items[1:]
        elif items[0].kind == NAME and items[0].text in ("def", "async", "match", "copyclosure") and not items[1:2][0].is_op(*(LAMBDA_ARROWS + ARROWS)):
            # (what's in it are statements)
            return Node("def", items, level)
        else:
            params, body = [items[0]], items[2:]
            if items[0].is_group("("):
                params = items[0].items
        if not body or params and find_op(params, ("=",)) is not None:
            return opaque(items)
        inner = self.expression(body)
        return Node("lambda", items, level, later([inner]), inner=inner, params=params)

    def comprehension(self, items, for_index):
        """Parse a comprehension without its brackets."""
        end = for_index
        while end and items[end - 1].is_name("async", "match"):
            end -= 1
        if not end or find_op(items[:end], (":",)) is not None and self.lambda_start(items[:end]) is not None:
            return opaque(items)
        colon = find_op(items[:end], (":",))
        if colon is not None:
            element = [self.element(items[:colon]), self.element(items[colon + 1:end])]
        else:
            element = [self.element(items[:end])]
        parts = []
        i = for_index
        while i < len(items):
            start = i + 1
            if items[i].is_name("for"):
                in_index = find_name(items, ("in",), i)
                if in_index is None:
                    return opaque(items)
                start = in_index + 1
            elif not items[i].is_name("if"):
                i += 1
                continue
            i = start
            while i < len(items) and not items[i].is_name("for", "if", "async") and not (items[i].is_name("match") and items[i + 1:i + 2] and items[i + 1].is_name("for")):
                i += 1
            parts.append((self.expression(items[start:i]), not parts))
        return Node("comp", items, -1, parts + later(element))

    # ------------------------------------------------------------------ operators

    def ternary(self, items):
        level = LEVEL["ternary"]
        if_index = find_name(items, ("if",))
        if if_index is None:
            return self.operators(items, LEVEL["or"])
        else_index = find_name(items, ("else",), if_index)
        if else_index is None or else_index + 1 == len(items):
            return opaque(items)
        if if_index:
            value, condition = items[:if_index], items[if_index + 1:else_index]
        else:
            # if <condition> then <value> else <value>
            then_index = next((i for i in range(else_index) if items[i].is_name("then")), None)
            if then_index is None:
                return opaque(items)
            condition, value = items[1:then_index], items[then_index + 1:else_index]
        if not value or not condition:
            return opaque(items)
        condition, value, other = self.ternary(condition), self.ternary(value), self.ternary(items[else_index + 1:])
        return Node("ternary", items, level, [(condition, True), (value, False), (other, False)], operands=[value, condition, other], ops=() if if_index else ("then",))

    def operators(self, items, level):
        """Parse what's at a level or binds more tightly."""
        while level < LEVEL["unary"]:
            name = LEVELS[level]
            if name == "not":
                if items[0].is_name("not") and len(items) > 1:
                    return Node("not", items, level, eager([self.operators(items[1:], level)]))
            elif name == "infix":
                node = self.infix(items)
                if node is not None:
                    return node
            else:
                if name == "compare" and any(item.is_name("matches") and is_matches_section(items, i) for i, item in enumerate(items)):
                    return opaque(items)  # (everything after it is a pattern)
                node = self.operator(items, level, name)
                if node is not None:
                    return node
            level += 1
        return self.unary(items)

    def operator(self, items, level, name):
        texts = OPERATOR_LEVELS[name]
        operands, ops = [[]], []
        i = 0
        while i < len(items):
            item = items[i]
            if (
                item.kind in (OP, NAME) and not item.escaped and item.text in texts and operands[-1] and i + 1 < len(items)
                and (ends_value(items[i - 1]) or name == "compare" and item.is_name("in") and items[i - 1].is_name("not") and len(operands[-1]) > 1)
                and not (item.kind == NAME and items[i - 1].is_op("."))
            ):
                op = [item]
                if item.is_name("matches"):
                    # (what's after it is a pattern)
                    if ops:
                        return opaque(items)
                    return Node("matches", items, level, eager([self.operators(items[:i], level + 1), opaque(items[i + 1:])]))
                if item.is_name("in") and operands[-1][-1].is_name("not"):
                    op.insert(0, operands[-1].pop())
                elif item.is_name("is") and items[i + 1].is_name("not"):
                    i += 1
                    op.append(items[i])
                ops.append(op)
                operands.append([])
            elif name == "compare" and item.is_name("not") and i + 1 < len(items) and items[i + 1].is_name("matches") and ends_value(items[i - 1]):
                return Node("matches", items, level, eager([self.operators(items[:i], level + 1), opaque(items[i + 2:])])) if not ops else opaque(items)
            else:
                operands[-1].append(item)
            i += 1
        if not ops:
            return None
        if not all(operands):
            return opaque(items)
        nodes = [self.operators(operand, level + 1) for operand in operands]
        texts = [" ".join(token.text for token in op) for op in ops]
        parts = eager(nodes)
        if name in ("or", "and", "coalesce"):
            parts = eager(nodes[:1]) + later(nodes[1:])
        elif name == "compare":
            parts = eager(nodes[:2]) + later(nodes[2:])
        elif name == "chain":
            parts = later(nodes)
        elif name == "pipe" and any("?" in text for text in texts):
            parts = later(nodes)
        return Node(name, items, level, parts, operands=nodes, ops=texts, unordered=name in ("pipe", "compose", "dots"))

    def infix(self, items):
        """Parse infix calls and custom operators."""
        operands = [[]]
        i = 0
        while i < len(items):
            if items[i].is_op("`"):
                end = next((j for j in range(i + 1, len(items)) if items[j].is_op("`")), None)
                if end is None:
                    return opaque(items)
                function = items[i + 1:end]
                operands += [function, []] if len(function) == 1 and function[0].kind == NAME else [None, []]
                i = end
            elif items[i].kind == CUSTOM_OP:
                operands.append([])
            else:
                operands[-1].append(items[i])
            i += 1
        if len(operands) == 1:
            return None
        level = LEVEL["infix"]
        nodes = [self.operators(operand, level + 1) if operand is not None else opaque(items) for operand in operands if operand is None or operand]
        return Node("infix", items, level, eager(nodes), unordered=True)

    def unary(self, items):
        if items[0].is_op("-", "+", "~") and len(items) > 1:
            return Node("unary", items, LEVEL["unary"], eager([self.unary(items[1:])]))
        for i, item in enumerate(items):
            if item.is_op("**") and i and ends_value(items[i - 1]) and i + 1 < len(items):
                nodes = [self.awaited(items[:i]), self.unary(items[i + 1:])]
                return Node("power", items, LEVEL["power"], eager(nodes), operands=nodes, ops=["**"])
        return self.awaited(items)

    def awaited(self, items):
        if items[0].is_name("await") and len(items) > 1:
            return Node("await", items, LEVEL["await"], eager([self.postfix(items[1:])]))
        return self.postfix(items)

    # ------------------------------------------------------------------ atoms

    def postfix(self, items):
        """Parse an atom and any attributes, calls, and indexes after it."""
        node, i = self.atom(items)
        maybe = False  # whether there's a None-aware ? before it
        while node is not None and i < len(items):
            item = items[i]
            following = items[i + 1] if i + 1 < len(items) else None
            before, parts = node, [(node, True)]
            if item.is_op("?") and following is not None:
                maybe = True
                i += 1
                continue
            if item.is_op(".") and following is not None and following.kind == NAME:
                i += 2
                node = Node("attribute", items[:i], parts=parts, callee=before)
                continue
            kind = None
            if item.is_group("("):
                kind = "call"
            elif item.is_group("["):
                kind = "index"
            elif item.is_op("$") and following is not None and following.is_group("("):
                kind = "partial"
            elif item.is_op("$") and following is not None and following.is_group("["):
                kind = "slice"
            if kind is None:
                node = None
                break
            i += 1 if kind in ("call", "index") else 2
            if kind in ("call", "partial"):
                args = self.arguments(items[i - 1], is_partial=kind == "partial")
                nodes = [arg.node for arg in args if arg.node is not None]
            else:
                args = None
                nodes = self.indexes(items[i - 1])
            node = Node(kind, items[:i], parts=parts + [(part, not maybe) for part in nodes], callee=before, args=args)
        return node if node is not None else opaque(items)

    def arguments(self, group, is_partial=False):
        args = []
        if not group.items:
            return args
        if is_partial:
            # (the only argument of a partial can be a section or an operator without parentheses of its own)
            node = self.section(group.items, group.items)
            if node is not None and node.kind != OPAQUE:
                return [Arg("", group.items, node)]
        if is_comprehension(group.items):
            return [Arg("", group.items, self.expression(group.items))]
        for items in split_commas(group.items):
            if not items:
                continue
            if items[0].is_op("*", "**"):
                args.append(Arg(items[0].text, items, self.expression(items[1:])))
            elif len(items) > 1 and items[1].is_op("="):
                args.append(Arg("=", items, self.expression(items[2:]) if len(items) > 2 else None))
            elif len(items) == 1 and items[0].is_op("?"):
                args.append(Arg("?", items, None))
            else:
                args.append(Arg("", items, self.expression(items)))
        return args

    def indexes(self, group):
        nodes = []
        for items in split_commas(group.items):
            start = 0
            while start < len(items):
                end = header_end(items, start)
                end = len(items) if end is None else end
                if end > start:
                    nodes.append(self.element(items[start:end]))
                start = end + 1
        return nodes

    def atom(self, items):
        """Parse the atom that items start with, returning its Node and how many items it's made of."""
        item = items[0]
        if item.kind == NAME:
            if not item.escaped and item.text in _LITERAL_NAMES:
                return Node("literal", items[:1]), 1
            if not item.escaped and item.text in KEYWORDS:
                return None, 0
            following = items[1] if len(items) > 1 else None
            if following is not None and following.is_group("{") and (following.line, following.col) == item.end_position():
                return Node("set", items[:2], parts=self.elements(following)), 2
            return Node("name", items[:1]), 1
        if item.kind == NUMBER or item.is_op("..."):
            return Node("literal", items[:1]), 1
        if item.kind == STRING or item.is_group("f"):
            end = 1
            while end < len(items) and (items[end].kind == STRING or items[end].is_group("f")):
                end += 1
            strings = items[:end]
            # (several strings are only one when nothing else is after them)
            level = ATOM if end == 1 else LEVEL["await"]
            if all(string.kind == STRING for string in strings):
                return Node("literal", strings, level), end
            return Node("string", strings, level, eager(node for string in strings if string.kind == GROUP for node in self.fields(string))), end
        if item.is_op(".") and len(items) > 1:
            return self.implicit_partial(items)
        if item.kind != GROUP:
            return None, 0
        if item.text == "lambda":
            return self.function(item.items), 1
        if item.text == "[":
            return Node("list", items[:1], parts=self.elements(item)), 1
        if item.text == "{":
            return Node("set", items[:1], parts=self.elements(item)), 1
        if item.text == "(":
            return self.parentheses(item), 1
        return None, 0

    def fields(self, string):
        """The Nodes in the fields of an f-string."""
        line, col = string.line, string.col
        prefix = ""
        while self.char_at(line, col).isalpha():
            prefix += self.char_at(line, col).lower()
            col += 1
        if "t" in prefix:
            # (a t-string has the source of what's in it)
            return [opaque([string])]
        return [
            self.parse(field.items) if field.items and not field.items[-1].is_op("=") and field.items[0].col > field.col else opaque([field])
            for field in string.items
        ]

    def elements(self, group):
        """The parts of a list, set, or dictionary."""
        if not group.items:
            return []
        if is_comprehension(group.items):
            return self.comprehension(group.items, find_name(group.items, ("for",))).parts
        nodes = []
        for items in split_commas(group.items):
            colon = header_end(items, 0) if group.text == "{" else None
            if colon is None:
                nodes.append(self.element(items))
            else:
                nodes += [self.expression(items[:colon]), self.expression(items[colon + 1:])]
        return eager(nodes)

    def implicit_partial(self, items):
        """Parse something like .attr[0].method(x)."""
        parts = []
        i = 0
        while i < len(items):
            if items[i].is_op(".", "$"):
                if i + 1 == len(items) or items[i].is_op("$") and not items[i + 1].is_group("["):
                    return None, 0
            elif items[i].kind == NAME and items[i - 1].is_op("."):
                pass
            elif items[i].is_group("("):
                parts += [arg.node for arg in self.arguments(items[i]) if arg.node is not None]
            elif items[i].is_group("["):
                parts += self.indexes(items[i])
            else:
                return None, 0
            i += 1
        return Node("implicit partial", items, parts=eager(parts)), len(items)

    def parentheses(self, group):
        items = group.items
        if not items:
            return Node("tuple", [group])
        first, last = items[0], items[-1]
        if first.is_op("|") or last.is_op("|"):
            return Node("lazy", [group], parts=later(self.element(part) for part in split_commas(items[1:-1]) if part))
        if is_update_section(items) or first.is_op(";"):
            return Node(OPAQUE, [group])
        node = self.section(items, [group])
        if node is not None:
            return node
        if any(part[1:2] and part[1].is_op("=", ":") and part[0].kind == NAME for part in split_commas(items)) and self.lambda_start(items) is None:
            return Node(OPAQUE, [group])
        inner = self.parse(items)
        if inner.kind == "commas":
            return Node("tuple", [group], parts=inner.parts)
        if inner.kind == "comp":
            return Node("generator", [group], parts=inner.parts, inner=inner)
        return Node("paren", [group], parts=eager([inner]), inner=inner)

    def section(self, items, whole):
        """Parse an operator section or operator function without its parentheses, where whole is the items for its Node (None if it isn't
        one)."""
        first, last = items[0], items[-1]
        if len(items) == 1:
            return Node("operator", whole) if first.kind in (OP, CUSTOM_OP) and not first.is_op("...", "?") else None
        if is_update_section(items) or first.is_op(".") and find_name(items[1:3], ("matches",)) is not None:
            return Node(OPAQUE, whole)
        section = None
        if first.is_op(".") and (items[1].kind == CUSTOM_OP or items[1].kind == OP and items[1].text != "$" or items[1].is_name("and", "or", "in", "is", "not")):
            end = 3 if items[1].is_name("is", "not") and items[2:3] and items[2].is_name("in", "not") else 2
            section = items[1:end], items[end:]
        elif last.is_op(".") and items[-2].kind in (OP, CUSTOM_OP, NAME) and not is_value_end(items[-2]):
            section = items[-2:-1], items[:-2]
        if section is None:
            return None
        op, operand = section
        if not operand or op[0].is_op("`", ":=") or op[0].kind == CUSTOM_OP or find_op(operand, (",",)) is not None:
            return Node(OPAQUE, whole)
        operand = self.expression(operand)
        return Node("section", whole, parts=eager([operand]), operands=[operand], ops=[" ".join(token.text for token in op)])


# -----------------------------------------------------------------------------------------------------------------------
# STATEMENTS:
# -----------------------------------------------------------------------------------------------------------------------

REWRITE = "refactor.rewrite"
EXTRACT = "refactor.extract"
INLINE = "refactor.inline"

# where a variable for something in an expression can go
BEFORE = "before"  # on a line before the statement
IN_BODY = "in body"  # on a line before it in the body of the assignment function that it's the value of

_LOOPS = ("for", "while")
# (what's on the line of these is run before what's under them, if anything under them is)
_BINDING_HEADERS = ("for", "with", "case", "match", "async")
_CONDITIONAL_HEADERS = ("if", "elif", "else", "except", "finally", "try", "for", "while", "match", "case", "async")
_HEADERS = _CONDITIONAL_HEADERS + ("with", "assert", "raise")
_ASSERT_NEVER = "assert_never"  # (which makes the compiler check that nothing's missing from the match that it's in)
_SEES_VARIABLES = ("locals", "vars", "eval", "exec", "dir")
_sees_variables_regex = re.compile(r"\b(?:locals|vars|eval|exec|dir)\b")
_not_about_code_regex = re.compile(r"# ?%%|#!|#.*coding[:=]")
_directive_regex = re.compile(r"#.*\b(?:noqa|type: *ignore|pyright:|pragma:|fmt:)", re.I)
_passthrough_regex = re.compile(r"^([ \t]*)\\\([ \t]*(?:#[^\n]*)?$", re.M)
_WORD_CHAR = re.compile(r"\w", re.U)

# built-ins that call the functions they're given with a single positional argument, by where they're given them
_CALLS_FIRST_ARGUMENT = ("map", "filter", "takewhile", "dropwhile", "thread_map", "collectby")
_CALLS_KEY = ("sorted", "min", "max")

MAX_LINE_LENGTH = 100  # of what rewriting something puts on a single line

# functions that take a function and then what it's for, whose calls are clearer as the steps of a pipeline
_PIPED_INTO = ("map", "filter", "filterfalse", "takewhile", "dropwhile", "starmap", "reduce", "scan", "thread_map", "process_map")
# the start of any code that the formatter could rewrite
_could_format_regex = re.compile(r"=>|\u21d2|\b(?:" + "|".join(_PIPED_INTO) + r")\(")


class Region(object):
    """An expression (or several, with commas between them) in a statement."""
    __slots__ = ("items", "place", "before", "tail", "is_statement", "is_assert")

    def __init__(self, items, place=None, before=(), tail=False, is_statement=False, is_assert=False):
        self.items = items
        self.place = place  # BEFORE, IN_BODY, or None
        self.before = before  # the items of each expression in the statement that's evaluated before this one
        self.tail = tail  # whether it's what a function returns
        self.is_statement = is_statement  # whether it's the whole statement
        self.is_assert = is_assert


class Facts(object):
    """What the statements in a file do with the names in it that a FileScopes doesn't say."""

    def __init__(self, statements):
        self.shared = set()  # the names that are declared global or nonlocal, which calling something could thus assign to
        self.deleted = set()
        self.unstable = set()  # those and the ones that are assigned to with an operator
        self.attributes = set()  # the names of the attributes that are assigned to
        self.look(statements)

    def look(self, statements):
        for statement in statements:
            items = statement.items
            if items[0].is_name("global", "nonlocal"):
                self.shared.update(item.text for item in items if item.kind == NAME)
                self.unstable.update(self.shared)
            elif items[0].is_name("del"):
                self.deleted.update(item.text for item in flatten(items) if item.kind == NAME)
            last = 0
            for i, item in enumerate(items):
                if item.kind == OP and (item.text == "=" or item.text in _AUGMENTED) and i:
                    last = i
                    if item.text != "=" and items[i - 1].kind == NAME:
                        self.unstable.add(items[i - 1].text)
            if last:
                targets = flatten(items[:last])
                for i in range(1, len(targets)):
                    if targets[i].kind == NAME and targets[i - 1].is_op("."):
                        self.attributes.add(targets[i].text)
            self.look(statement.children)


class CannotRefactor(Exception):
    """Raised when something can't be done, or can't be shown not to change what the code does."""


def check(condition):
    if not condition:
        raise CannotRefactor()


def walk(statements):
    """All of the given Statements, and the ones under them."""
    for statement in statements:
        yield statement
        for child in walk(statement.children):
            yield child


def find_where(items):
    """Where the where of a statement that has a where: block after it (or starts one) is in its items (or None)."""
    return next((i for i in range(1, len(items) - 1) if items[i].is_name("where") and items[i + 1].is_op(":")), None)


def needs_parentheses(level, above):
    """Whether code that binds as tightly as the given level needs parentheses, given the (Node, index in it of the next one)s that it's
    in."""
    if not above:
        return False
    parent, index = above[-1]
    part = parent.parts[index][0]
    is_loose = level <= LEVEL["ternary"]
    if part is parent.callee:
        return level < ATOM
    if parent.kind in ("call", "partial", "implicit partial"):
        return is_loose and not any(arg.node is part and arg.kind == "" for arg in parent.args or ())
    if parent.kind in ("paren", "tuple", "commas"):
        return False
    if parent.kind in ("list", "set", "comp", "generator", "lazy", "index", "slice", "string", "walrus"):
        return is_loose
    if parent.kind == "lambda":
        return False
    if parent.kind == "section":
        return level < LEVEL["unary"]
    if parent.kind == "star":
        return level < LEVEL["|"]
    if parent.kind in ("pipe", "|", "^", "&", "shift", "sum", "product") and not index:
        return level < parent.level
    return level <= parent.level


def is_bare_section(node):
    """Whether a Node is an operator section or operator function whose parentheses are those of the partial that it's in."""
    return node.kind in ("section", "operator") and not (len(node.items) == 1 and node.items[0].is_group("("))


def piped_argument(node, is_fixed):
    """The Arg of a call that can be what's piped into the rest of it, if any can, given a function that says whether evaluating a Node can't
    be affected by anything, or affect anything."""
    if node.kind != "call":
        return None
    positional = [arg for arg in node.args if arg.kind == ""]
    if not positional or any(arg.node.kind in (OPAQUE, "star") for arg in positional) or node.args.index(positional[-1]) + 1 != len([arg for arg in node.args if arg.kind in ("", "*")]):
        return None

    def is_call(arg):
        value = arg.node
        while value.kind == "paren":
            value = value.inner
        return value.kind == "call" and bool(value.args)

    if not is_call(positional[-1]):
        calls = [arg for arg in positional if is_call(arg)]
        # (what's given to a partial with a ? in it is evaluated before what's piped into it)
        if len(calls) == 1 and all(arg.kind in ("", "=") and (arg.node is None or arg is calls[0] or is_fixed(arg.node)) for arg in node.args):
            return calls[0]
    return positional[-1]


class Refactorer(object):
    """Finds the refactorings of the code that a Reader has read (whose scopes get_scopes gets) that are possible for a selection. If it's
    a notebook's, cell_lines is the (first, last) lines of the cell that the selection is in, which is the only one they can change, and
    masked_lines are the ones with something in them that isn't Coconut, which they can't."""

    def __init__(self, reader, get_scopes, cell_lines=None, masked_lines=()):
        self.reader = reader
        self.text = reader.text
        self.lines = reader.text.split("\n")
        self.get_scopes = get_scopes
        self.cell_lines = cell_lines
        self.masked_lines = masked_lines
        self.parser = ExpressionParser(self.char_at)
        self.cached_scopes = self.cached_starts = self.cached_facts = None

    @property
    def scopes(self):
        if self.cached_scopes is None:
            self.cached_scopes = self.get_scopes()
        return self.cached_scopes

    @property
    def facts(self):
        if self.cached_facts is None:
            self.cached_facts = Facts(self.reader.statements())
        return self.cached_facts

    def actions(self, start, end, is_wanted):
        """The refactorings for a selection (or a cursor, if start is end) whose kinds are wanted, as (title, kind, edits)s, where the edits
        are (start line, start column, end line, end column, new text)s."""
        found = []

        def add(kind, title, function, *args):
            if not is_wanted(kind):
                return
            try:
                edits = function(*args)
            except CannotRefactor:
                return
            if edits and self.is_in_cell(edits):
                if "\r\n" in self.text:
                    edits = [edit[:4] + (re.sub(r"\r?\n", "\r\n", edit[4]),) for edit in edits]
                found.append((title, kind, edits))

        if start != end:
            start, end = self.trimmed(start, end)
        if self.is_in_passthrough(start):
            return found
        path = self.path_at(start)
        if not path or self.is_any_masked(start_of(path[0][0][path[0][1]].items)[0], end_of_statement(path[0][0][path[0][1]])[0]):
            return found
        is_selection = start < end
        if is_selection and is_wanted(EXTRACT):
            try:
                target = self.selected_expression(path, start, end)
            except CannotRefactor:
                add(EXTRACT, "Extract function", self.extract_statements, start, end)
            else:
                add(EXTRACT, "Extract variable", self.extract_variable, path, *target)
                add(EXTRACT, "Extract function", self.extract_function, path, *target)
        if is_wanted(REWRITE):
            nodes = self.nodes_at(path, start, end)
            add(REWRITE, "Rewrite as a pipeline", self.to_pipeline, nodes, is_selection and (start, end))
            add(REWRITE, "Rewrite as nested calls", self.to_calls, nodes)
            add(REWRITE, "Rewrite as an operator section or partial", self.to_section, path, nodes)
            add(REWRITE, "Rewrite as a lambda", self.to_lambda, path, nodes)
            siblings, i = path[-1]
            if not is_selection or start == self.span(siblings[i].items)[0]:
                add(REWRITE, "Rewrite as a comprehension", self.to_comprehension, path)
                add(REWRITE, "Rewrite as an assignment function", self.to_assignment_function, path)
        if is_wanted(INLINE) and (not is_selection or start[0] == end[0]):
            add(INLINE, "Inline variable", self.inline_variable, start, end)
        return found

    def is_in_cell(self, edits):
        return self.cell_lines is None or all(
            self.cell_lines[0] <= edit[0] and edit[2] <= self.cell_lines[1] and not self.is_any_masked(edit[0], edit[2]) for edit in edits
        )

    def is_any_masked(self, first, last):
        return any(first <= line <= last for line in self.masked_lines)

    def is_in_passthrough(self, position):
        """Whether a position is in Python code that's passed through on several lines, which the Reader reads as if it were Coconut."""
        if "\\(" not in self.text:
            return False
        offset = self.offset(position)
        starts = [m for m in _passthrough_regex.finditer(self.text) if m.start() <= offset]
        return bool(starts) and not re.search(r"^" + re.escape(starts[-1].group(1)) + r"\)", self.text[starts[-1].end():offset], re.M)

    # ------------------------------------------------------------------ positions

    def char_at(self, line, col):
        return self.lines[line][col:col + 1]

    @property
    def starts(self):
        """The offset of the start of each line."""
        if self.cached_starts is None:
            self.cached_starts = [0] + [m.end() for m in re.finditer("\n", self.text)]
        return self.cached_starts

    def offset(self, position):
        return self.starts[position[0]] + position[1]

    def position(self, offset):
        line = bisect_right(self.starts, offset) - 1
        return line, offset - self.starts[line]

    def trimmed(self, start, end):
        """A selection without the whitespace around what's selected."""
        text = self.text[self.offset(start):self.offset(end)]
        start_offset = self.offset(start) + len(text) - len(text.lstrip())
        return self.position(start_offset), self.position(start_offset + len(text.strip()))

    def span(self, items):
        """Where items start and end, including the backslash before a name that's escaped."""
        check(items)
        (line, col), end = start_of(items), end_of(items[-1:])
        if items[0].escaped:
            check(self.char_at(line, col - 1) == "\\")
            col -= 1
        return (line, col), end

    def source(self, items):
        start, end = self.span(items)
        return self.text[self.offset(start):self.offset(end)]

    def comments_in(self, start, end):
        """The (line, column, text) of each comment in a range."""
        comments = self.reader.comments
        first = bisect_left([comment[:2] for comment in comments], start)
        found = []
        while first < len(comments) and comments[first][:2] < end:
            found.append(comments[first])
            first += 1
        return found

    def check_comments(self, start, end, kept=()):
        """Check that there are no comments in a range other than those in the kept items."""
        spans = [self.span(items) for items in kept]
        check(all(any(kept_start <= comment[:2] < kept_end for kept_start, kept_end in spans) for comment in self.comments_in(start, end)))

    def check_no_directives(self, start, end):
        """Check that there are no comments that tell tools to ignore something on the lines of a range, since they might be about it."""
        check(not any(_directive_regex.match(text) for _, _, text in self.comments_in((start[0], 0), (end[0] + 1, 0))))

    def indent_of(self, line):
        text = self.lines[line]
        return text[:len(text) - len(text.lstrip())]

    def indent_unit(self):
        """What a block is indented by, going by the first one that there is."""
        for statement in self.reader.statements():
            if statement.children:
                return self.indent_of(start_of(statement.children[0].items)[0]) or "    "
        return "    "

    def path_at(self, position):
        """The (statements of a block, index in it) of the statement at a position and of each one that it's in, from the outside in."""
        path = []
        siblings = self.reader.statements()
        while siblings:
            low, high = 0, len(siblings)
            while low < high:
                middle = (low + high) // 2
                if self.span(siblings[middle].items)[0] <= position:
                    low = middle + 1
                else:
                    high = middle
            if not low:
                break
            path.append((siblings, low - 1))
            statement = siblings[low - 1]
            if position <= end_of(statement.items):
                break
            siblings = statement.children
        return path

    # ------------------------------------------------------------------ expressions in statements

    def check_understood(self, items):
        """Check that all of the brackets in items are closed, and that there's no code passthrough in them, which the Reader leaves out."""
        for item in flatten(items):
            if item.kind == GROUP and item.text in _CLOSING:
                line, col = item.end_position()
                check(self.char_at(line, col - 1) == _CLOSING[item.text])
        start, end = self.span(items)
        check(not start[1] or self.char_at(start[0], start[1] - 1) != "\\")
        offset, end_offset = self.offset(start), self.offset(end)
        if "\\" not in self.text[offset:end_offset]:
            return
        strings = [
            (self.offset((item.line, item.col)), self.offset(item.end_position()))
            for item in flatten(items) if item.kind == STRING or item.is_group("f")
        ]
        for m in re.finditer(r"\\+", self.text[offset:end_offset]):
            position = offset + m.start()
            if any(string_start <= position < string_end for string_start, string_end in strings):
                continue
            after = self.text[offset + m.end():offset + m.end() + 2]
            check(m.end() - m.start() == 1 and (after.startswith(("\n", "\r\n")) or _WORD_CHAR.match(after)))

    def regions(self, path):
        """The expressions in the statement that a path leads to (but not in what's under it)."""
        siblings, i = path[-1]
        statement = siblings[i]
        items = statement.items
        is_function_case = len(path) > 1 and self.is_case_def(path[-2]) and items[0].kind == NAME and items[1:2] and items[1].is_group("(")
        line, col = self.span(items)[0]
        is_first = not self.lines[line][:col].strip()
        has_where = i + 1 < len(siblings) and FileScopes.is_where(siblings[i + 1])
        if is_function_case:
            if items[0].is_name("type"):
                return []
            end = find_op(items, (":", "="), 2)
            return self.function_regions(items, end, statement.children) if end is not None else []
        if self.is_old_case(path):
            return []
        found = self.statement_regions(items, statement.children)
        in_class = self.function_or_class(path)
        can_insert = is_first and not has_where and not (in_class is not None and in_class[0] == "class") and not self.is_in_where(path)
        is_value = self.is_value_of_function(path)
        for region in found:
            if region.place == BEFORE and not can_insert:
                region.place = None
            if region.is_statement and is_value:
                region.tail = True
        return found

    @staticmethod
    def is_old_case(path):
        """Whether what a path leads to could be a match <pattern>: in a case <value>: or cases <value>: block."""
        firsts = [siblings[i].items[0] for siblings, i in path[-3:]]
        return firsts[-1].is_name("match") and len(firsts) > 1 and (
            firsts[-2].is_name("cases") or firsts[-2].is_name("case") and not (len(firsts) > 2 and firsts[0].is_name("match"))
        )

    def is_case_def(self, place):
        siblings, i = place
        items = siblings[i].items
        def_index = FileScopes.function_index(items)
        return bool(def_index) and any(item.is_name("case") for item in items[:def_index])

    def is_value_of_function(self, path):
        """Whether a statement is the last one in the block of an assignment function, which is what it returns."""
        siblings, i = path[-1]
        if i + 1 != len(siblings) or len(path) < 2:
            return False
        parent_siblings, parent = path[-2]
        last = parent_siblings[parent].items[-1]
        return last.is_op("=")

    def is_in_where(self, path):
        return any(FileScopes.is_where(siblings[i]) or find_where(siblings[i].items) is not None for siblings, i in path)

    def function_or_class(self, path):
        """What a statement is in the scope of, as (kind, index in path), or None if it's the module."""
        for level in range(len(path) - 2, -1, -1):
            siblings, i = path[level]
            items = siblings[i].items
            if FileScopes.function_index(items) is not None:
                return "function", level
            if items[0].is_name("class", "data", "union") or items[1:2] and items[0].is_name("match", "case") and items[1].is_name("data"):
                if items[-1].is_op(":"):
                    return "class", level
        return None

    def function_regions(self, items, end, children):
        """The value of an assignment function (or what's in one on a single line) whose header ends at the given index."""
        body = items[end + 1:]
        if not body:
            return []
        if items[end].is_op(":"):
            return self.inline_regions(body, children)
        if children or find_where(body) is not None:
            return []
        return [Region(body, IN_BODY, tail=True)]

    def inline_regions(self, items, children):
        """The expressions in what comes after the : of a statement on the same line."""
        found = self.statement_regions(items, children) if items else []
        for region in found:
            region.place = None
        return found

    def statement_regions(self, items, children):
        if items[0].is_op(":") and len(items) > 1:
            items = items[1:]
        first = items[0]
        if first.is_op("@"):
            return []
        def_index = FileScopes.function_index(items)
        if def_index is not None:
            end = header_end(items, def_index + 1, (":", "="))
            return self.function_regions(items, end, children) if end is not None else []
        where = find_where(items)
        if where is not None:
            return self.inline_regions(items[:where], []) if where and not items[where - 1].is_op("=") else []
        if first.is_name("class", "import", "from", "global", "nonlocal", "del", "pass", "break", "continue"):
            return []
        if first.kind == NAME and first.text in ("data", "union", "type", "operator", "lazy", "final") and items[1:2] and items[1].kind != OP and not items[1].is_group("(", "["):
            return []
        semicolon = find_op(items, (";",))
        if semicolon is not None and self.parser.lambda_start(items[:semicolon]) is None:
            return self.inline_regions(items[:semicolon], []) + self.inline_regions(items[semicolon + 1:], children)
        if first.is_name("else", "try", "finally") and items[1:2] and items[1].is_op(":"):
            return self.inline_regions(items[2:], children)
        if first.is_name("if", "elif", "while"):
            end = header_end(items, 1)
            if end is not None:
                return [Region(items[1:end], BEFORE if first.is_name("if") else None)] + self.inline_regions(items[end + 1:], children)
        if first.is_name("for"):
            in_index = find_name(items, ("in",), 1)
            end = header_end(items, in_index) if in_index is not None else None
            return [Region(items[in_index + 1:end], BEFORE)] + self.inline_regions(items[end + 1:], children) if end is not None else []
        if first.is_name("with"):
            end = header_end(items, 1)
            if end is None or find_name(items[1].items or (), ("as",)) is not None:
                return []
            parts = [part[:find_name(part, ("as",))] for part in split_commas(items[1:end])]
            return [Region(part, BEFORE if not i else None) for i, part in enumerate(parts)] + self.inline_regions(items[end + 1:], children)
        if first.is_name("match", "case", "async", "except", "cases") and items[-1].is_op(":") and children:
            is_match = first.is_name("match") and FileScopes.has_cases(children)
            return [Region(items[1:-1], BEFORE)] if is_match and items[1:-1] and find_op(items, ("=",)) is None else []
        if first.is_name("match", "case", "async", "except", "cases") and find_op(items, ("=",)) is None:
            return []
        if first.is_name("case"):
            # (of a match expression)
            end = header_end(items, 1, (":", "="))
            return self.inline_regions(items[end + 1:], children) if end is not None else []
        if children:
            return []
        if first.is_name("return"):
            return [Region(items[1:], BEFORE, tail=True)] if len(items) > 1 else []
        if first.is_name("assert"):
            # (python -O leaves out the whole statement, but it's a mistake to have anything that has to be run in one anyway)
            parts = split_commas(items[1:])
            return [Region(part, BEFORE if not i else None, is_assert=True) for i, part in enumerate(parts) if part]
        if first.is_name("raise"):
            from_index = find_name(items, ("from",))
            return [Region(part, BEFORE if not i else None) for i, part in enumerate((items[1:from_index], items[from_index + 1:] if from_index else [])) if part]
        limit = self.parser.lambda_start(items)
        if limit is None:
            limit = len(items)
        elif find_op(items[limit:], ("=",)) is not None and find_name(items[limit:], ("def",)) is None:
            return []  # (<function> -> <pattern> = <value>)
        equals = find_assignments(items, limit)
        augmented = next(iter(find_assignments(items, limit, _AUGMENTED)), None)
        if augmented is not None:
            if equals or not items[augmented + 1:]:
                return []
            is_eager = items[augmented].text in _EAGER_AUGMENTED
            return [Region(items[augmented + 1:], BEFORE if is_eager else None, before=[items[:augmented]])]
        if equals:
            value = items[equals[-1] + 1:]
            return [Region(value, BEFORE)] if value else []
        if find_op(items[:limit], (":",)) is not None:
            return []
        return [Region(items, BEFORE, is_statement=True)]

    def region_at(self, path, start, end):
        """The Region that a range is in, and the Node that it's made of."""
        siblings, i = path[-1]
        check(start >= self.span(siblings[i].items)[0] and end <= end_of(siblings[i].items))
        for region in self.regions(path):
            if not region.items:
                continue
            region_start, region_end = self.span(region.items)
            if region_start <= start and end <= region_end:
                self.check_understood(siblings[i].items)
                return region, self.parser.parse(region.items)
        raise CannotRefactor()

    def nodes_at(self, path, start, end):
        """The Nodes that a range is in, from the outside in, as (Node, index in it of the next one)s."""
        try:
            _, node = self.region_at(path, start, end)
        except CannotRefactor:
            return []
        found = []
        while node is not None:
            index = next((i for i, (part, _) in enumerate(node.parts) if part.items and self.span(part.items)[0] <= start and end <= part.end), None)
            found.append((node, index))
            node = node.parts[index][0] if index is not None else None
        return found

    def selected_expression(self, path, start, end):
        """The Region that a selected expression is in, its Node, and the (Node, index in it of the next one)s that it's in."""
        region, node = self.region_at(path, start, end)
        above = []
        while self.span(node.items) != (start, end):
            index = next((i for i, (part, _) in enumerate(node.parts) if part.items and self.span(part.items)[0] <= start and end <= part.end), None)
            if index is None:
                node, prefix = self.split_prefix(node, start, end)
                above.append((node, 0))
                return region, prefix, above
            above.append((node, index))
            node = node.parts[index][0]
        return region, node, above

    def split_prefix(self, node, start, end):
        """Split a + b + c into (a + b) + c, if a + b is what's selected."""
        check(node.kind in ("or", "and", "pipe", "|", "^", "&", "shift", "sum", "product") and self.span(node.items)[0] == start)
        size = next((i + 1 for i, operand in enumerate(node.operands) if operand.end == end), 0)
        check(size > 1)
        items = [item for item in node.items if item.end_position() <= end]
        prefix = Node(node.kind, items, node.level, node.parts[:size], operands=node.operands[:size], ops=node.ops[:size - 1], unordered=node.unordered)
        whole = Node(
            node.kind, node.items, node.level, [(prefix, True)] + node.parts[size:],
            operands=[prefix] + node.operands[size:], ops=node.ops[size - 1:], unordered=node.unordered,
        )
        return whole, prefix

    # ------------------------------------------------------------------ what evaluating something does

    def effect(self, node):
        """What evaluating a Node can do (see STABLE)."""
        kind = node.kind
        if kind in ("name", "literal", "lambda", "operator"):
            return STABLE
        if kind in ("paren", "tuple", "list", "section", "implicit partial", "partial", "star", "commas"):
            least = STABLE
            if kind in ("star", "commas") or kind == "list" and node.parts and not all(when for _, when in node.parts):
                least = ACT
        elif kind in ("attribute", "index", "unary", "not", "or", "and", "ternary", "compare", "|", "^", "&", "shift", "sum", "product", "power", "coalesce", "string"):
            least = READ
        elif kind == "set":
            least = READ if all(when for _, when in node.parts) else ACT
        else:
            return ACT
        return max([least] + [self.effect(part) for part, _ in node.parts])

    def callee_effect(self, node):
        """What evaluating what a Node calls (or partially applies) does."""
        callee = node.callee
        # (looking up a method does nothing that matters unless it's one that something assigns to)
        if callee.kind == "attribute" and callee.items[-1].text not in self.facts.attributes and self.effect(callee.callee) == STABLE:
            return STABLE
        return self.effect(callee)

    def part_effect(self, parent, part):
        return self.callee_effect(parent) if parent is not None and parent.kind in ("call", "partial") and part is parent.callee else self.effect(part)

    def is_changed_by(self, node, other_effect):
        """Whether something with the given effect could change the variables that a Node uses."""
        return other_effect == ACT and any(item.kind == NAME and item.text in self.facts.shared for item in flatten(node.items))

    def is_fixed(self, node):
        """Whether it makes no difference at all when a Node is evaluated."""
        return self.effect(node) == STABLE and not self.is_changed_by(node, ACT)

    def commute(self, node, other, parent=None):
        """Whether it makes no difference which of two Nodes is evaluated first (where other is a part of parent)."""
        effect, other_effect = self.effect(node), self.part_effect(parent, other)
        if STABLE not in (effect, other_effect) and ACT in (effect, other_effect):
            return False
        return not self.is_changed_by(node, other_effect) and not self.is_changed_by(other, effect)

    def check_evaluated_first(self, node, region, above):
        """Check that evaluating a Node before anything else in its Region (which it's in above of) makes no difference."""
        self.check_contents(region.items, (), (":=",))
        for items in region.before:
            check(self.commute(node, self.parser.parse(items)))
        for depth, (parent, index) in enumerate(above):
            check(parent.parts[index][1])
            if parent.kind == "pipe" and index:
                # (what's piped into earlier has been called by then)
                check(index == 1 or self.is_fixed(node))
                step = above[depth + 1][0] if depth + 1 < len(above) else None
                if step is not None and step.kind == "implicit partial" and self.effect(node) == ACT:
                    # (.a.b(<node>) gets .a first, and .a().b(<node>) calls it)
                    head = [item for item in step.items if item.end_position() <= node.start]
                    check(len(head) == 1 or len(head) == 2 and head[1].text not in self.facts.attributes)
            for i, (part, when) in enumerate(parent.parts):
                if when and i != index and (i < index or parent.unordered):
                    check(self.commute(node, part, parent))

    @staticmethod
    def check_contents(items, names=(), ops=()):
        """Check that none of the given keywords (or other names) or operators are anywhere in items."""
        check(not any(item.kind == NAME and item.text in names or item.kind == OP and item.text in ops for item in flatten(items)))

    # ------------------------------------------------------------------ writing code

    def new_name(self, name):
        """A name like the given one that isn't anywhere in the file."""
        number = 2
        new = name
        while re.search(r"\b" + new + r"\b", self.text):
            new = name + str(number)
            number += 1
        return new

    def value_source(self, node):
        """The source of a Node as the whole value of something, with parentheses if they're needed for what's on several lines."""
        if node.kind == "paren" and not has_line_break(node.inner.items) and node.inner.kind not in (OPAQUE, "walrus", "commas", "comp", "star"):
            self.check_comments(node.start, node.end, [node.inner.items])
            node = node.inner
        source = self.source(node.items)
        return "(" + source + ")" if has_line_break(node.items) else source

    def replacement(self, items, new):
        """An edit that replaces items with new code, which is kept apart from the names beside them."""
        (line, col), (end_line, end_col) = self.span(items)
        if col and _WORD_CHAR.match(new) and _WORD_CHAR.match(self.lines[line][col - 1]):
            new = " " + new
        if _WORD_CHAR.match(new[-1:]) and _WORD_CHAR.match(self.char_at(end_line, end_col)):
            new += " "
        return line, col, end_line, end_col, new

    def replace_node(self, node, above, new, level):
        """An edit that replaces a Node with new code (which binds as tightly as the given level), in parentheses if it needs them."""
        if needs_parentheses(level, above):
            new = "(" + new + ")"
        return self.replacement(node.items, new)

    # ------------------------------------------------------------------ names

    def uses_in(self, start, end):
        """The uses of names in a range."""
        uses = self.scopes.uses
        for line in range(start[0], end[0] + 1):
            for use in uses.get(line, ()):
                if start <= (use.line, use.col) < end:
                    yield use

    def is_bound(self, bindings, path):
        """Whether one of the given Bindings of a name has always given it a value once the statement that a path leads to is run."""
        if not bindings or bindings[0].name in self.facts.deleted:
            return False
        if any(binding.kind == PARAM or binding.scope.kind in ("comprehension", "type params", "defaults") for binding in bindings):
            return True
        positions = set(binding.position() for binding in bindings if not self.is_walrus(binding))
        for level, (siblings, i) in enumerate(path):
            if self.binds(siblings[:i], positions):
                return True
            if level + 1 == len(path):
                break
            # (what's bound on the first line of something that the statement is under)
            items = siblings[i].items
            if items[0].is_name(*_BINDING_HEADERS) and self.is_any_in(positions, items):
                return True
        return False

    def is_any_in(self, positions, items):
        start, end = self.span(items)
        return any(start <= position < end for position in positions)

    def binds(self, statements, positions):
        """Whether running all of some statements in a block always runs an assignment at one of the given positions, unless what's after
        them isn't run at all."""
        i = 0
        while i < len(statements):
            statement = statements[i]
            items = statement.items
            i += 1
            if items[0].is_name("return", "raise", "break", "continue"):
                return True
            if items[0].is_name("if"):
                branches = [statement]
                while i < len(statements) and statements[i].items[0].is_name("elif", "else"):
                    branches.append(statements[i])
                    i += 1
                if branches[-1].items[0].is_name("else") and all(branch.children and self.binds(branch.children, positions) for branch in branches):
                    return True
            elif items[0].is_name("with") and self.binds(statement.children, positions):
                return True
            elif not items[0].is_name(*_CONDITIONAL_HEADERS) or FileScopes.function_index(items) is not None or items[0].is_name("match") and not statement.children:
                if self.is_any_in(positions, items):
                    return True
        return False

    def is_walrus(self, binding):
        return re.match(r"\s*:=", self.lines[binding.line][binding.col + len(binding.name):]) is not None

    def is_constant(self, found, path):
        """Whether a name with the given Bindings never has another value than the one it has at the statement that a path leads to."""
        binding = found[0]
        if len(found) > 1 or binding.name in self.facts.unstable or binding.name in self.facts.deleted:
            return False
        if binding.kind == PARAM:
            return True
        if binding.scope.kind == "comprehension" or not self.is_bound(found, path):
            return False
        bound = self.path_at(binding.position())
        return not self.is_loop(bound[-1]) and not self.in_loop(bound)

    @staticmethod
    def is_loop(place):
        siblings, i = place
        items = siblings[i].items
        return items[0].is_name(*_LOOPS) or items[0].is_name("async", "match") and find_name(items[:3], ("for",)) is not None

    def in_loop(self, path):
        """Whether a statement is in a loop in the function that it's in."""
        for siblings, i in reversed(path[:-1]):
            if FileScopes.function_index(siblings[i].items) is not None:
                return False
            if self.is_loop((siblings, i)):
                return True
        return False

    def is_in_try(self, path):
        """Whether a statement is in the block of a try or with statement in the same function."""
        for level in range(len(path) - 2, -1, -1):
            siblings, i = path[level]
            items = siblings[i].items
            if FileScopes.function_index(items) is not None:
                return False
            if items[0].is_name("try", "with", "except", "finally") or items[0].is_name("async", "match") and find_name(items[:3], ("with",)) is not None:
                return True
        return False

    def deferred(self, node):
        """The spans of what's in a Node that might only be evaluated after it has been (or while something else happens in between)."""
        found = []
        if node.kind in ("lambda", "def", "generator", "lazy", "chain", OPAQUE):
            return [self.span(node.items)]
        for part, _ in node.parts:
            found += self.deferred(part)
        return found

    def conditional(self, node):
        """The spans of what's in a Node that might not be evaluated at all."""
        found = []
        for part, when in node.parts:
            if part.items:
                found += self.conditional(part) if when else [self.span(part.items)]
        return found

    # ------------------------------------------------------------------ extracting

    def extract_variable(self, path, region, node, above):
        """Make an expression a variable, assigned to just before the statement that it's in."""
        check(region.place is not None and node.kind not in ("name", OPAQUE, "commas", "comp", "walrus", "star", "operator") and not is_bare_section(node))
        self.check_contents(node.items, ("yield",), (":=",))
        self.check_variables_not_seen(path)
        self.check_no_directives(node.start, node.end)
        # (what's awaited has to stay for recursion to be turned into a loop too)
        check(not self.is_callee(node, above) and not (above and above[-1][0].kind == "await"))
        self.check_evaluated_first(node, region, above)
        is_whole = all(parent.kind == "paren" for parent, _ in above)
        siblings, i = path[-1]
        items = siblings[i].items
        check(not items[0].is_name("__all__", "TYPE_CHECKING"))  # (which are read without being run)
        name = self.new_name("value")
        line, col = self.span(items)[0]
        if is_whole and region.is_statement:
            # (it can't be a docstring, or what a notebook shows the value of)
            check(node.kind not in ("literal", "string") and self.cell_lines is None)
            if not region.tail:
                return [(line, col, line, col, name + " = ")]
        check(not (is_whole and region.tail and self.effect(node) != STABLE))
        new = name + " = " + self.value_source(node)
        if region.place == BEFORE:
            indent = self.lines[line][:col]
            return [(line, 0, line, 0, indent + new + "\n"), self.replacement(node.items, name)]
        self.check_contents(region.items, ("yield",))
        (start_line, start_col), _ = self.span(region.items)
        equals = max((item for item in items if item.is_op("=") and (item.line, item.col) < (start_line, start_col)), key=lambda item: (item.line, item.col))
        self.check_comments((equals.line, equals.col), (start_line, start_col))
        indent = self.indent_of(line) + self.indent_unit()
        end = end_of([equals])
        head = "\n" + indent + new + "\n" + indent
        if self.span(node.items)[0] == (start_line, start_col):
            edit = self.replacement(node.items, name)
            return [end + edit[2:4] + (head + edit[4],)]
        return [end + (start_line, start_col, head), self.replacement(node.items, name)]

    @staticmethod
    def is_callee(node, above):
        """Whether a Node is the method (or function) that something calls, which isn't worth a name, and has to stay for calls to be turned
        into loops."""
        return bool(above) and node.kind in ("name", "attribute") and above[-1][0].callee is node and above[-1][0].kind in ("call", "partial")

    def check_variables_not_seen(self, path):
        """Check that nothing around a statement looks at what variables there are."""
        siblings, i = path[0]
        start, end = self.offset(start_of(siblings[i].items)), self.offset(end_of_statement(siblings[i]))
        check(not _sees_variables_regex.search(self.text[start:end]))

    def extract_function(self, path, region, node, above):
        """Make an expression the value of a new function."""
        check(node.kind not in ("name", OPAQUE, "commas", "comp", "walrus", "star", "operator", "literal") and not is_bare_section(node))
        self.check_contents(node.items, ("yield", "await", "super", "__class__", _ASSERT_NEVER) + _SEES_VARIABLES, (":=",))
        # (a function that does nothing but call another one with the same arguments is no better)
        check(region.place != IN_BODY or not all(parent.kind == "paren" for parent, _ in above))
        i = len(above) - 1
        while i >= 0 and above[i][0].kind == "paren":
            i -= 1
        parent, index = above[i] if i >= 0 else (None, None)
        # (what's piped into can be evaluated before or after what's piped into it, depending on what it is)
        check(parent is None or parent.kind != "pipe" or not index or self.is_fixed(node))
        check(not self.is_callee(node, above))
        self.check_no_directives(node.start, node.end)
        self.check_not_recursive(node.items, path)
        siblings, i = path[-1]
        check(not siblings[i].items[0].is_name("__all__"))  # (which is read without being run)
        params = self.parameters(node, path)
        name = self.new_name("new_function")
        code = "def " + name + "(" + ", ".join(params) + ") = " + self.value_source(node) + "\n"
        return [self.function_edit(path, code), self.replacement(node.items, name + "(" + ", ".join(params) + ")")]

    def function_edit(self, path, code):
        """An edit that adds a function to the module, before the statement that a path leads to is run."""
        siblings, i = path[0]
        while i and (siblings[i].items[0].is_name(*CONTINUATIONS) or siblings[i - 1].items[0].is_op("@") or FileScopes.is_where(siblings[i])):
            i -= 1
        line, col = self.span(siblings[i].items)[0]
        check(not self.lines[line][:col].strip())
        # (before any comments about it, unless they're about the file or start a cell)
        first = line
        while first and self.lines[first - 1].startswith("#"):
            first -= 1
        if not any(_not_about_code_regex.match(comment) for comment in self.lines[first:line]) and (self.cell_lines is None or first >= self.cell_lines[0]):
            line = first
        return line, 0, line, 0, code + "\n\n"

    def check_used_outside_class(self, use, path):
        """Check that a name (or attribute) means the same thing outside of the classes that it's in."""
        if use.name.startswith("__") and not use.name.endswith("__"):
            check(not any(siblings[i].items[0].is_name("class", "data") for siblings, i in path))

    def parameters(self, node, path):
        """The names that have to be given to a function whose value is a Node."""
        start, end = self.span(node.items)
        deferred, conditional = self.deferred(node), self.conditional(node)
        uses = {}
        for use in self.uses_in(start, end):
            self.check_used_outside_class(use, path)
            if use.kind != REF:
                continue
            check(not any(item.kind == CUSTOM_OP and (item.line, item.col) == (use.line, use.col) for item in flatten(node.items)))
            found = self.scopes.lookup(use.name, use.scope)
            if not found or all(start <= binding.position() < end for binding in found):
                continue
            check(use.name != "_")
            uses.setdefault(use.name, []).append((use, found))
        acts = self.effect(node) == ACT
        params = []
        for name, found_uses in uses.items():
            found = found_uses[0][1]
            check(all(other[0].scope is found[0].scope for _, other in found_uses))
            check(found[0].scope.kind != "type params" and not any(binding.kind in (TYPE, TYPE_PARAM) for binding in found))
            is_global = found[0].scope.kind == "module"
            if is_global and (self.function_or_class(path) is not None or any(binding.kind != VARIABLE for binding in found)):
                continue
            positions = [(use.line, use.col) for use, _ in found_uses]
            is_deferred = any(span_start <= position < span_end for position in positions for span_start, span_end in deferred)
            is_conditional = all(any(span_start <= position < span_end for span_start, span_end in conditional) for position in positions)
            can_give = (
                # (something that it calls could change it first)
                not (acts and name in self.facts.shared)
                # (it could change before what uses it is run)
                and (not is_deferred or self.is_constant(found, path))
                # (it might not have a value, if it isn't always used)
                and (not is_conditional or self.is_bound(found, path))
            )
            if can_give:
                params.append((min(positions), name))
            else:
                # (functions can use the variables of the module anyway)
                check(is_global)
        return [name for _, name in sorted(params)]

    def check_not_recursive(self, items, path):
        """Check that none of the functions that the statement that a path leads to is in are used in items, since recursion that goes
        through another function might not be turned into a loop, or could go too deep."""
        for siblings, i in path:
            def_index = FileScopes.function_index(siblings[i].items)
            if def_index is not None:
                self.check_contents(items, [item.text for item in siblings[i].items[def_index + 1:def_index + 2] if item.kind == NAME])

    def base_scope(self, path):
        """The Scope that a statement assigns to names in."""
        found = self.function_or_class(path)
        if found is None:
            return self.scopes.module
        kind, level = found
        check(kind == "function" and not self.is_in_where(path))
        siblings, i = path[level]
        items = siblings[i].items
        if self.is_case_def(path[level]):
            check(level + 1 < len(path) - 1)
            siblings, i = path[level + 1]
            check(siblings[i].items[1:2] and siblings[i].items[1].is_group("("))
            start, end = self.span(siblings[i].items[1:2])
            scopes = [use.info.scope for use in self.uses_in(start, end) if use.kind == BIND and use.info.kind == PARAM]
            check(scopes)
            return scopes[0]
        start, end = self.span(items)
        for use in self.uses_in(start, end):
            if use.kind == BIND and use.info.kind == DEF and use.info.inner is not None:
                return use.info.inner
        raise CannotRefactor()

    def extract_statements(self, start, end):
        """Make whole statements the body of a new function, which is given the variables that they use, and returns the ones that they
        assign to that are used elsewhere."""
        # (comments before and after them don't have to be selected)
        comments = dict((comment[:2], (comment[0], comment[1] + len(comment[2]))) for comment in self.reader.comments)
        first_line = start[0]
        while start in comments:
            start, _ = self.trimmed(comments[start], end)
            check(start < end)
        path = self.path_at(start)
        siblings, i = path[-1]
        check(self.span(siblings[i].items)[0] == start and not self.lines[start[0]][:start[1]].strip())
        last = bisect_right([start_of(statement.items) for statement in siblings], end) - 1
        check(last >= i)
        real_end = end_of_statement(siblings[last])
        after = self.lines[real_end[0]][real_end[1]:].strip()
        check(real_end <= end or not self.text[self.offset(end):self.offset(real_end)].strip())
        check(not after or after.startswith("#"))
        selected = siblings[i:last + 1]
        # (what a where block assigns is used by the statement above it)
        check(not self.is_in_where(path))
        # (what's in a match block or a case def are its cases)
        check(not selected[0].items[0].is_name(*CONTINUATIONS) and not FileScopes.has_cases(siblings) and not self.is_old_case(path) and (len(path) < 2 or not self.is_case_def(path[-2])))
        following = siblings[last + 1] if last + 1 < len(siblings) else None
        check(following is None or not following.items[0].is_name(*CONTINUATIONS) and not FileScopes.is_where(following))
        returns = self.check_can_move(selected)
        # (the last statement of an assignment function is what it returns)
        is_value = self.is_value_of_function(path[:-1] + [(siblings, last)])
        if is_value:
            regions = self.regions(path[:-1] + [(siblings, last)])
            check(len(regions) == 1 and regions[0].is_statement)
        if i == 0 and len(path) > 1:
            check(selected[0].items[0].kind != STRING)
        if self.cell_lines is not None and len(path) == 1:
            # (it can't be what a notebook shows the value of)
            check(not any(region.is_statement for region in self.regions([(siblings, last)])))
        self.check_variables_not_seen(path)
        for statement in walk(selected):
            self.check_not_recursive(statement.items, path)
        base = self.base_scope(path)
        end = real_end
        params, results = self.inputs_and_outputs(selected, path, last, base, start, end)
        if returns or is_value:
            results = []
        name = self.new_name("new_function")
        indent, unit = self.indent_of(start[0]), self.indent_unit()
        in_strings = set(
            line for statement in walk(selected) for item in flatten(statement.items) if item.kind == STRING or item.is_group("f")
            for line in range(item.line + 1, item.end_position()[0] + 1)
        )
        body = []
        for line in range(first_line, end[0] + 1):
            text = self.lines[line]
            if line not in in_strings and text.strip():
                text = unit + (text[len(indent):] if text.startswith(indent) else text.lstrip())
            body.append(text)
        call = name + "(" + ", ".join(params) + ")"
        if returns:
            call = "return " + call
        elif results:
            body.append(unit + "return " + ", ".join(results))
            call = ", ".join(results) + " = " + call
        code = "def " + name + "(" + ", ".join(params) + ")" + (" =" if is_value else ":") + "\n" + "\n".join(body) + "\n"
        return [self.function_edit(path, code), (first_line, 0, end[0], len(self.lines[end[0]].rstrip("\r")), indent + call)]

    def check_can_move(self, selected):
        """Check that statements can be in a function of their own, and get whether they always return something."""
        returns = selected[-1].items[0].is_name("return") and len(selected[-1].items) > 1

        def look(statements, in_loop):
            for statement in statements:
                items = statement.items
                self.check_understood(items)
                first = items[0]
                check(not first.is_op("@") and FileScopes.function_index(items) is None and find_where(items) is None and not FileScopes.is_where(statement))
                check(not first.is_name("class", "data", "union", "type", "operator", "global", "nonlocal", "del", "lazy", "import", "from"))
                check(not (first.is_name("match", "case") and items[1:2] and items[1].is_name("data")))
                contents = items[1:] if returns and statement is selected[-1] else items
                self.check_contents(contents, ("return", "yield", "await", "async", "super", "__class__", _ASSERT_NEVER) + _SEES_VARIABLES, (":=", "::", "`", "|)"))
                check(not any(item.kind == CUSTOM_OP or item.is_group("(") and item.items and item.items[0].is_op("|") for item in flatten(items)))
                if not in_loop:
                    self.check_contents(items, ("break", "continue"))
                look(statement.children, in_loop or self.is_loop(([statement], 0)))

        look(selected, False)
        return returns

    def inputs_and_outputs(self, selected, path, last, base, start, end):
        """The names that statements use from outside of them, and the ones that they assign to that are used outside of them."""
        siblings = path[-1][0]
        outer = []  # the Scopes that base is in
        scope = base
        while scope is not None:
            outer.append(scope)
            scope = scope.parent
        augmented = set()
        for statement in walk(selected):
            for i, item in enumerate(statement.items):
                if item.kind == OP and item.text in _AUGMENTED and i and statement.items[i - 1].kind == NAME and (i == 1 or not statement.items[i - 2].is_op(".")):
                    augmented.add(statement.items[i - 1].text)
        params, bound = {}, OrderedDict()
        uses = list(self.uses_in(start, end))
        for use in uses:
            self.check_used_outside_class(use, path)
            if use.kind in (BIND, REF) and self.char_at(use.line, use.col - 1) != ".":
                binding_scope = use.info.scope if use.kind != REF else None
                if use.kind == REF and use.name in augmented:
                    found = self.scopes.lookup(use.name, use.scope)
                    binding_scope = found[0].scope if found else base
                if binding_scope is not None and binding_scope in outer:
                    # (what's declared global or nonlocal is assigned to somewhere else)
                    check(binding_scope is base and use.name not in self.facts.shared and use.name not in base.outer_names)
                    bound.setdefault(use.name, []).append((use.line, use.col))
        check("TYPE_CHECKING" not in bound and "__all__" not in bound)  # (which only mean something in a module)
        in_loop = self.in_loop(path)
        for use in uses:
            if use.kind != REF:
                continue
            found = self.scopes.lookup(use.name, use.scope)
            if not found or found[0].scope not in outer:
                continue
            check(use.name != "_" and found[0].scope.kind != "type params" and not any(binding.kind in (TYPE, TYPE_PARAM) for binding in found))
            if found[0].scope.kind == "module":
                if base.kind != "module" or any(binding.kind != VARIABLE for binding in found):
                    check(use.name not in bound)
                    continue
            position = use.line, use.col
            check(use.name not in self.facts.shared)
            inside = [binding for binding in found if start <= binding.position() < end]
            # (it could change before what's in a lambda or a generator that uses it is run)
            check(use.scope in outer or self.is_constant(found, path))
            use_path = self.path_at(position)
            if self.is_bound([binding for binding in inside if binding.position() < position], use_path):
                continue
            check(self.is_bound([binding for binding in found if binding not in inside], path))
            params.setdefault(use.name, position)
        results = []
        after = path[:-1] + [(siblings, last + 1)]
        for name, positions in bound.items():
            found = base.bindings.get(name, [])
            is_used = base.kind == "module" or in_loop and name in params
            for use in self.scopes.all_uses():
                if use.name != name or use.kind != REF or start <= (use.line, use.col) < end or self.scopes.lookup(name, use.scope) is not found:
                    continue
                is_used = True
                scope = use.scope
                while scope is not base and scope.kind not in ("function", "class"):
                    scope = scope.parent
                # (it could look at it while the function is still running)
                check(scope is base or self.is_only_bound_last(positions, selected))
            if not is_used:
                continue
            inside = [binding for binding in found if start <= binding.position() < end]
            check(name in params or self.is_bound(inside, after))
            results.append((min(positions), name))
        if results and self.is_in_try(path):
            # (what comes after an exception could see what's been assigned to before it)
            check(len(results) == 1 and self.is_only_bound_last(bound[results[0][1]], selected))
        return [name for _, name in sorted((position, name) for name, position in params.items())], [name for _, name in sorted(results)]

    def is_only_bound_last(self, positions, selected):
        """Whether a name that's assigned to at the given positions is only given its value once everything in some statements is done."""
        items = selected[-1].items
        return len(positions) == 1 and positions[0] >= start_of(items) and not selected[-1].children and not items[0].is_name(*_CONDITIONAL_HEADERS + ("with", "import", "from"))

    # ------------------------------------------------------------------ inlining

    def inline_variable(self, start, end):
        """Replace a variable that's only assigned to once with its value."""
        # (this is checked first, since working out the scopes of a large file takes a while)
        word = next((m.group() for m in re.finditer(r"\w+", self.lines[start[0]], re.U) if m.start() <= start[1] <= m.end()), None)
        check(word is not None and re.search(r"^[ \t]*" + word + r"[ \t]*=(?!=)", self.text, re.M | re.U))
        scopes = self.scopes
        use = scopes.use_at(*start)
        check(use is not None and use.kind in (REF, BIND) and use.col <= start[1] and end[1] <= use.col + len(use.name))
        found = scopes.lookup(use.name, use.scope)
        check(len(found) == 1)
        binding, name = found[0], use.name
        check(binding.kind == VARIABLE and binding.scope.kind == "function" and name not in self.facts.unstable and name not in self.facts.deleted)
        path = self.path_at(binding.position())
        siblings, i = path[-1]
        items = siblings[i].items
        (line, col), items_end = self.span(items)
        # (<name> = <value>, on lines of its own)
        check(len(items) > 2 and items[0].kind == NAME and items[0].text == name and not items[0].escaped and items[1].is_op("=") and (line, col) == binding.position())
        check(not self.lines[line][:col].strip() and not self.lines[items_end[0]][items_end[1]:].strip() and not self.comments_in((line, 0), items_end))
        self.check_variables_not_seen(path)
        regions = self.regions(path)
        check(len(regions) == 1 and regions[0].place == BEFORE)
        value = regions[0].items
        check(value[0] is items[2])
        self.check_understood(items)
        self.check_contents(value, ("yield",), (":=",))
        node = self.parser.parse(value)
        check(node.kind not in (OPAQUE, "walrus", "star", "comp"))
        top_siblings, top = path[0]
        others = [
            other for other in self.uses_in(start_of(top_siblings[top].items), end_of_statement(top_siblings[top]))
            if other.name == name and other.kind in (REF, BIND) and (other.kind == REF or other.info is not binding) and scopes.lookup(name, other.scope) is found
        ]
        check(others and all(other.kind == REF and (other.line, other.col) > binding.position() for other in others))
        targets = []
        for other in others:
            position = other.line, other.col
            other_path = self.path_at(position)
            check(self.is_bound(found, other_path))
            region, target, above = self.selected_expression(other_path, position, (other.line, other.col + len(name)))
            check(target.kind == "name" and not any(parent.kind in ("string", OPAQUE) for parent, _ in above))
            targets.append((other_path, region, target, above, other))
        if node.kind == "literal":
            check(not has_line_break(value) and len(value) == 1 and "\n" not in value[0].text)
        elif node.kind == "name" and self.is_constant(scopes.lookup(node.items[0].text, binding.scope) or [None] * 2, path):
            source = scopes.lookup(node.items[0].text, binding.scope)
            check(all(scopes.lookup(node.items[0].text, other.scope) is source for _, _, _, _, other in targets))
        else:
            # (it has to be evaluated once, and nothing else can be evaluated before it)
            check(len(targets) == 1)
            other_path, region, _, above, _ = targets[0]
            check(other_path[-1][0] is siblings and other_path[-1][1] == i + 1 and region.place == BEFORE)
            check(not (region.is_assert and self.effect(node) == ACT))
            self.check_evaluated_first(node, region, above)
        edits = [(line, 0, items_end[0] + 1, 0, "")]
        source, level = self.source(value), node.level
        if has_line_break(value):
            source, level = "(" + source + ")", ATOM
        elif self.parser.lambda_start(value) is not None:
            # (a lambda goes on for as long as it can, and a statement lambda even past commas)
            level = LEVEL["lambda"]
            if targets[0][3] and find_name(value, ("def",)) is not None:
                source, level = "(" + source + ")", ATOM
        for _, _, target, above, _ in targets:
            if node.kind == "literal" and value[0].kind == NUMBER and above and above[-1][0].kind == "attribute":
                level = -1
            edits.append(self.replace_node(target, above, source, level))
        return edits

    # ------------------------------------------------------------------ pipelines

    def to_pipeline(self, nodes, selection):
        """Turn f(g(x), y) into x |> g |> f$(?, y)."""
        for i in range(len(nodes) - 1, -1, -1):
            if nodes[i][0].kind != "call":
                continue
            # (find the outermost call that it's a step of the pipeline for)
            top = i
            for j in range(i - 1, -1, -1):
                node, index = nodes[j]
                if node.kind == "call" and piped_argument(node, self.is_fixed) is not None:
                    if node.parts[index][0] is not piped_argument(node, self.is_fixed).node:
                        break
                    top = j
                elif node.kind == "attribute" or node.kind == "call" and index == 0:
                    continue  # (a method called on the result of a step)
                elif node.kind != "paren":
                    break
            node, above = nodes[top][0], nodes[:top]
            try:
                start, steps = self.pipeline(node)
                check(steps)
            except CannotRefactor:
                continue
            if self.span(node.items) == selection if selection else len(steps) > 1:
                check(not above or not (above[-1][0].kind == "pipe" and above[-1][1]))
                self.check_contents(node.items, (), (":=",))
                kept = [start.items] + [items for _, kept_items in steps for items in kept_items]
                self.check_comments(node.start, node.end, kept)
                source = self.source(start.items)
                if (
                    start.level <= LEVEL["pipe"] and start.kind != "pipe" or start.kind in ("coalesce", "comp", "walrus")
                    or start.items[-1].is_group("lambda") or has_line_break(start.items)
                ):
                    source = "(" + source + ")"
                return [self.replace_node(node, above, " |> ".join([source] + [step for step, _ in steps]), LEVEL["pipe"])]
        return None

    def pipeline(self, node):
        """Get the Node that the pipeline for a Node starts with, and each of its steps, as (code, the items in it)s."""
        while node.kind == "paren":
            node = node.inner
        arg = piped_argument(node, self.is_fixed)
        if arg is None:
            # <step>.method(...)
            base = node
            while base.kind in ("call", "attribute", "index") and piped_argument(base, self.is_fixed) is None:
                base = base.callee
            trailers = node.items[len(base.items):]
            if base.kind == "call" and trailers and trailers[0].is_op("."):
                start, steps = self.pipeline(base)
                if steps:
                    check(not has_line_break(node.items[len(base.items) - 1:]))
                    return start, steps + [(self.source(trailers), [trailers])]
            return node, []
        callee = node.callee
        check(callee.kind in ("name", "attribute", "call", "index", "paren") and not has_line_break(callee.items))
        check(callee.kind != "paren" or callee.inner.kind not in _FUNCTION_SYNTAX)
        check(not callee.items[0].is_name("super") and not callee.items[-1].is_name(_ASSERT_NEVER) and not any(item.is_op("?") for item in callee.items))
        others = [other for other in node.args if other is not arg]
        positional = [other for other in node.args if other.kind == ""]
        given = [self.source(other.items) for other in node.args if other is not arg]
        if arg is not positional[-1]:
            given = [self.source(other.items) if other is not arg else "?" for other in node.args]
        elif len(others) == 1:
            given = [self.lone_source(others[0])]
        # (a statement lambda goes on past any commas)
        check(not any(item.is_name("def") for other in node.args for item in other.items))
        step = self.source(callee.items) + ("$(" + ", ".join(given) + ")" if given else "")
        start, steps = self.pipeline(arg.node)
        return start, steps + [(step, [callee.items] + [other.items for other in others])]

    def partial_source(self, node, left_out):
        """The code of a partial with a call's arguments other than the Node left_out (or just of what it calls, if there aren't any)."""
        others = [arg for arg in node.args if arg.node is not left_out]
        given = [self.lone_source(others[0])] if len(others) == 1 else [self.source(arg.items) for arg in others]
        return self.source(node.callee.items) + ("$(" + ", ".join(given) + ")" if given else "")

    def lone_source(self, arg):
        """The code of the only argument of a partial, whose parentheses can be used for those of an operator section or lambda."""
        node = arg.node
        if arg.kind == "" and node is not None:
            if node.kind == "section" or node.kind == "paren" and node.inner.kind in ("section", "lambda", "def", "implicit partial"):
                if len(node.items) == 1 and node.items[0].is_group("("):
                    return self.source(node.items[0].items)
        return self.source(arg.items)

    def to_calls(self, nodes):
        """Turn x |> g |> f$(?, y) into f(g(x), y)."""
        i = next((i for i in range(len(nodes) - 1, -1, -1) if nodes[i][0].kind == "pipe"), None)
        check(i is not None)
        node, above = nodes[i][0], nodes[:i]
        self.check_contents(node.items, (), (":=",))
        value = node.operands[0]
        source, level = self.source(value.items), value.level
        if value.kind == "literal" and value.items[0].kind == NUMBER:
            level = LEVEL["await"]  # (1.real isn't an attribute)
        kept = [value.items]
        for op, step in zip(node.ops, node.operands[1:]):
            stars = {"|>": "", "|*>": "*", "|**>": "**"}.get(op)
            check(stars is not None and not has_line_break(step.items) and not any(item.is_op("?") for item in step.items))
            check(not any(part.kind == OPAQUE for part in step.walk()))
            if step.kind == "implicit partial":
                check(not stars)
                if level < ATOM:
                    source = "(" + source + ")"
                trailers = step.items[1:] if step.items[1].is_group("[") or step.items[1].is_op("$") else step.items
                source += self.source(trailers)
                kept.append(trailers)
            else:
                args = []
                callee = step
                if step.kind == "partial":
                    callee, args = step.callee, step.args
                    kept += [arg.items for arg in args]
                    check(not any(item.is_name("def") for arg in args for item in arg.items))
                check(callee.kind in ("name", "attribute", "call", "index", "paren"))
                check(callee.kind != "paren" or callee.inner.kind not in _FUNCTION_SYNTAX)
                kept.append(callee.items)
                placeholders = [j for j, arg in enumerate(args) if arg.kind == "?"]
                before = [arg for arg in args if arg.kind in ("", "*")]
                if placeholders:
                    check(len(placeholders) == 1 and not stars)
                    # (what's piped is evaluated after the other arguments unless that makes no difference)
                    others = [arg.node for arg in args if arg.node is not None]
                    check(all(self.is_fixed(other) for other in others))
                    sources = [self.source(arg.items) if j != placeholders[0] else source for j, arg in enumerate(args)]
                else:
                    check([arg for arg in args[:len(before)]] == before)
                    piped = "(" + source + ")" if stars and level < LEVEL["pipe"] else source
                    sources = [
                        self.source(arg.items) if arg.node is None or not is_bare_section(arg.node) else "(" + self.source(arg.items) + ")"
                        for arg in args
                    ]
                    sources.insert(len(before), stars + piped)
                source = self.source(callee.items) + "(" + ", ".join(sources) + ")"
            level = ATOM
        while above and above[-1][0].kind == "paren":
            node, above = above[-1][0], above[:-1]
        self.check_comments(node.start, node.end, kept)
        return [self.replacement(node.items, source)]

    # ------------------------------------------------------------------ what the formatter rewrites

    def clear_rewrites(self, line_length, known_names):
        """The edits for each of the rewrites that make code clearer nearly every time, for the formatter: nested calls that go through some
        items one step at a time as a pipeline, and lambdas that are exactly an operator section, an attribute, or another function as that.
        Names that aren't in the file (which could be from another cell of a notebook) have to be in known_names (the built-ins)."""
        found = []
        # (parsing only the statements that could have something to rewrite in them, which is most of what makes this fast)
        possible = [i for i, line in enumerate(self.lines) if _could_format_regex.search(line)]
        for path in self.paths(self.reader.statements() if possible else ()):
            siblings, i = path[-1]
            items = siblings[i].items
            index = bisect_left(possible, start_of(items)[0])
            if index == len(possible) or possible[index] > end_of(items)[0]:
                continue
            try:
                self.check_understood(items)
                self.check_no_directives(start_of(items), end_of(items))
                regions = [region for region in self.regions(path) if region.items]
            except CannotRefactor:
                continue
            for region in regions:
                node = self.parser.parse(region.items)
                if region.items[-1] is items[-1] and not region.is_assert and not items[0].is_name(*_HEADERS) and not items[0].is_op("@"):
                    try:
                        found.append(self.to_clear_pipeline(node, line_length))
                    except CannotRefactor:
                        pass
                found += self.to_clear_functions(path, node, known_names)
        return found

    def paths(self, siblings, above=()):
        """The path (see path_at) to each statement."""
        for i, statement in enumerate(siblings):
            path = list(above) + [(siblings, i)]
            yield path
            for inner in self.paths(statement.children, path):
                yield inner

    def to_clear_pipeline(self, whole, line_length):
        """Turn something like sorted(set(map(f, xs))) into xs |> map$(f) |> set |> sorted, if it has at least three calls in it, or two if
        the innermost one is on several lines."""
        node = whole
        steps = []
        while True:
            while node.kind == "paren":
                node = node.inner
            step = self.clear_step(node)
            if step is None:
                break
            steps.insert(0, (node, step))
            node = step
        check(steps and any(self.function_name(step.callee) in _PIPED_INTO for step, _ in steps))
        innermost, _ = steps[0]
        check(len(steps) >= (2 if innermost.start[0] != innermost.end[0] else 3))
        check(self.is_clear_start(node))
        kept, codes = [node.items], [self.source(node.items)]
        for step, arg in steps:
            kept += [step.callee.items] + [other.items for other in step.args if other.node is not arg]
            codes.append(self.partial_source(step, arg))
        self.check_comments(whole.start, whole.end, kept)
        # (each one goes on its own line)
        indent = len(self.indent_of(whole.start[0])) + len("    |> ")
        check(all("\n" not in code and indent + len(code) < line_length for code in codes))
        return [self.replacement(whole.items, " |> ".join(codes))]

    def clear_step(self, node):
        """What a call is clearer with piped into it, if it is."""
        if node.kind != "call" or any(arg.kind not in ("", "=") for arg in node.args):
            return None
        callee = node.callee
        name = self.function_name(callee)
        positional = [arg.node for arg in node.args if arg.kind == ""]
        # (calls that make data, like Just(Some(x)), look like what they make, range(len(xs)) is a single thing, it's clear enough what a line
        # that starts with print does, and what's put into something with one of its methods, as in found.append(...), isn't another step)
        if not positional or name is None or name.lstrip("_")[:1].isupper() or name in ("range", "print"):
            return None
        if len(positional) != (2 if name in _PIPED_INTO else 1) or any(arg.kind == "=" and arg.node is None for arg in node.args):
            return None
        if any(self.has_call(arg.node) for arg in node.args if arg.node is not positional[-1]):
            return None
        return positional[-1]

    def function_name(self, callee):
        """The name of what's called, if it's a function (as opposed to a method of anything other than a string that's written out)."""
        if callee.kind == "name":
            return callee.items[0].text
        if callee.kind != "attribute":
            return None
        base = callee.callee
        if base.kind == "literal" and base.items[0].kind == STRING:
            return callee.items[-1].text
        while base.kind == "attribute":
            base = base.callee
        if base.kind != "name":
            return None
        uses = [use for use in self.uses_in(base.start, base.end) if use.kind == REF]
        found = self.scopes.lookup(uses[0].name, uses[0].scope) if uses else []
        return callee.items[-1].text if found and all(binding.kind == IMPORT for binding in found) else None

    def has_call(self, node):
        """Whether a Node calls anything when it's evaluated."""
        return node.kind in ("call", OPAQUE) or node.kind != "lambda" and any(self.has_call(part) for part, _ in node.parts)

    def is_clear_start(self, node):
        """Whether a pipeline that starts with a Node is easy to read."""
        if node.kind == "call":
            is_range = node.callee.kind == "name" and node.callee.items[0].text == "range"
            return is_range or not self.has_call(node.callee) and not any(arg.node is None or self.has_call(arg.node) for arg in node.args)
        if node.kind == "list" and is_comprehension(node.items[0].items):
            return False
        return node.kind in ("name", "attribute", "index", "list", "tuple", "literal") and not self.has_call(node)

    def to_clear_functions(self, path, node, known_names, above=()):
        """Turn the lambdas in a Node that to_section can turn into something simpler into that."""
        found = []
        nodes = list(above) + [(node, None)]
        if node.kind == "lambda":
            try:
                edits = self.to_section(path, nodes, is_simple=True)
                start, end = self.span(node.items)
                for use in self.uses_in(start, end):
                    check(use.kind != REF or use.name in known_names or self.scopes.lookup(use.name, use.scope))
                return [edits]
            except CannotRefactor:
                pass
        for i, (part, _) in enumerate(node.parts):
            if part.items:
                found += self.to_clear_functions(path, part, known_names, list(above) + [(node, i)])
        return found

    # ------------------------------------------------------------------ lambdas

    def function_argument(self, nodes, kinds):
        """The innermost Node of one of the given kinds that's only ever called with one positional argument, and what it's in."""
        for i in range(len(nodes) - 1, 0, -1):
            node, above = nodes[i][0], nodes[:i]
            if node.kind not in kinds:
                continue
            while above and above[-1][0].kind == "paren":
                node, above = above[-1][0], above[:-1]
            check(above)
            parent, index = above[-1]
            if parent.kind == "pipe":
                check(index and parent.ops[index - 1] == "|>")
                return nodes[i][0], node, above, True
            check(parent.kind in ("call", "partial") and index and parent.callee.kind == "name")
            name = parent.callee.items[0]
            uses = [use for use in self.uses_in((name.line, name.col), name.end_position()) if use.kind == REF]
            check(uses and not self.scopes.lookup(name.text, uses[0].scope) and not self.has_star_imports(uses[0].scope))
            arg = next(arg for arg in parent.args if arg.node is node)
            if name.text in _CALLS_FIRST_ARGUMENT:
                check(arg is parent.args[0] and arg.kind == "" and sum(other.kind in ("", "*") for other in parent.args) <= 2 and all(other.kind != "*" for other in parent.args))
            else:
                check(name.text in _CALLS_KEY and arg.kind == "=" and arg.items[0].text == "key")
            return nodes[i][0], node, above, False
        raise CannotRefactor()

    @staticmethod
    def has_star_imports(scope):
        while scope is not None:
            if scope.stars:
                return True
            scope = scope.parent
        return False

    def check_constant_names(self, node, path, now):
        """Check that evaluating a Node any number of times, at any time (or, if now, only right away), always gives the same thing."""
        check(self.effect(node) == STABLE and all(part.kind in ("name", "literal", "paren", "tuple") for part in node.walk()))
        start, end = self.span(node.items)
        for use in self.uses_in(start, end):
            found = self.scopes.lookup(use.name, use.scope)
            if use.kind == REF:
                check(use.name not in self.facts.shared and (now or not found or self.is_constant(found, path)))

    def to_section(self, path, nodes, is_simple=False):
        """Turn x => x + 1 into (. + 1) (whose parentheses can be a partial's own), or x => f(y, x) into f$(y) (unless
        is_simple)."""
        node, whole, above, now = self.function_argument(nodes, ("lambda",))
        check(node.params is not None and len(node.params) == 1 and node.params[0].kind == NAME)
        self.check_comments(whole.start, whole.end)
        name, body = node.params[0].text, node.inner
        while body.kind == "paren":
            body = body.inner
        check(sum(item.kind == NAME and item.text == name for item in flatten(body.items)) == 1)
        check(not has_line_break(node.items) and not any(part.kind in (OPAQUE, "comp", "lambda", "def") for part in body.walk()))

        def is_param(part):
            return part.kind == "name" and part.items[0].text == name

        def section(code):
            parent = above[-1][0]
            is_alone = parent.kind == "partial" and len(parent.args) == 1 and parent.args[0].kind == ""
            return [self.replacement(whole.items, code if is_alone else "(" + code + ")")]

        if body.kind in OPERATOR_LEVELS or body.kind == "power":
            check(body.operands is not None and len(body.operands) == 2 and body.ops[0] in _SECTION_OPS + ("in", "not in", "is", "is not"))
            left, right = body.operands
            if is_param(left):
                self.check_constant_names(right, path, now)
                return section(". " + body.ops[0] + " " + self.source(right.items))
            check(is_param(right))
            self.check_constant_names(left, path, now)
            return section(self.source(left.items) + " " + body.ops[0] + " .")
        if body.kind == "call" and any(arg.kind == "" and is_param(arg.node) for arg in body.args):
            callee = body.callee
            check(callee.kind == "name" and not (is_simple and len(body.args) > 1))
            self.check_constant_names(callee, path, now)
            for arg in body.args:
                check(arg.kind in ("", "=") and arg.node is not None)
                if not is_param(arg.node):
                    self.check_constant_names(arg.node, path, now)
            source = self.source(callee.items)
            positional = [arg for arg in body.args if arg.kind == ""]
            if len(body.args) > 1:
                is_last = is_param(positional[-1].node)
                source += "$(" + ", ".join("?" if arg.kind == "" and is_param(arg.node) else self.source(arg.items) for arg in body.args if not (is_last and arg is positional[-1])) + ")"
            return [self.replacement(whole.items, source)]
        # x => x.attr.method(1)[0]
        part = body
        while part.kind != "name":
            check(part.kind in ("attribute", "index") or part.kind == "call" and part.callee.kind == "attribute")
            check(all(arg.kind in ("", "=") and arg.node is not None for arg in part.args or ()))
            for other, _ in part.parts[1:]:
                self.check_constant_names(other, path, now)
            part = part.callee
        trailers = body.items[1:]
        check(is_param(part) and trailers)
        return [self.replacement(whole.items, ("." if trailers[0].is_group("[") else "") + self.source(trailers))]

    def to_lambda(self, path, nodes):
        """Turn (. + 1) into x => x + 1, or .name into x => x.name."""
        # (tail calls aren't turned into loops in functions with lambdas in them)
        check(not any(item.is_name("recursive") for siblings, i in path for item in siblings[i].items[:FileScopes.function_index(siblings[i].items) or 0]))
        node, whole, above, now = self.function_argument(nodes, ("section", "implicit partial"))
        self.check_comments(whole.start, whole.end)
        check(not has_line_break(node.items))
        name = next((name for name in ("x", "y", "z", "item") if not re.search(r"\b" + name + r"\b", self.source(node.items))), None)
        check(name is not None)
        for part, _ in node.parts:
            self.check_constant_names(part, path, now)
        if node.kind == "implicit partial":
            body = name + self.source(node.items[1:] if node.items[1].is_group("[") or node.items[1].is_op("$") else node.items)
        else:
            check(node.ops[0] in _SECTION_OPS + ("in", "not in", "is", "is not"))
            items, operand = node.items if is_bare_section(node) else node.items[0].items, node.operands[0]
            source = self.source(operand.items)
            if operand.level < ATOM:
                source = "(" + source + ")"
            body = name + " " + node.ops[0] + " " + source if items[0].is_op(".") else source + " " + node.ops[0] + " " + name
        new = name + " => " + body
        return [self.replacement(whole.items, "(" + new + ")" if above[-1][0].kind == "pipe" else new)]

    # ------------------------------------------------------------------ statements

    def one_line(self, node, level=LEVEL["ternary"]):
        """The source of a Node on a single line, in parentheses if it doesn't bind more tightly than level."""
        source = self.source(node.items)
        check("\n" not in source and node.kind not in (OPAQUE, "walrus", "star", "comp"))
        return "(" + source + ")" if node.level <= level else source

    def to_comprehension(self, path):
        """Turn a loop that appends to a new list into a comprehension."""
        siblings, i = path[-1]
        loop = siblings[i]
        check(loop.items[0].is_name("for") and loop.items[-1].is_op(":") and i and len(loop.children) == 1)
        check(i + 1 == len(siblings) or not siblings[i + 1].items[0].is_name("else"))
        first, inner = siblings[i - 1], loop.children[0]
        self.check_understood(first.items)
        self.check_understood(loop.items)
        check(len(first.items) == 3 and first.items[0].kind == NAME and first.items[1].is_op("=") and first.items[2].is_group("[") and not first.items[2].items)
        start, end = self.span(first.items)[0], end_of_statement(loop)
        check(start[0] < loop.items[0].line and not self.lines[start[0]][:start[1]].strip() and not self.lines[end[0]][end[1]:].strip())
        check(not self.comments_in(start, end) and not self.is_in_try(path))
        self.check_variables_not_seen(path)
        condition = None
        if inner.items[0].is_name("if"):
            check(inner.items[-1].is_op(":") and len(inner.children) == 1)
            condition = self.parser.parse(inner.items[1:-1])
            inner = inner.children[0]
        # <list>.append(<value>)
        items = inner.items
        name = first.items[0].text
        check(not inner.children and len(items) == 4 and items[0].is_name(name) and items[1].is_op(".") and items[2].is_name("append") and items[3].is_group("("))
        args = self.parser.arguments(items[3])
        check(len(args) == 1 and args[0].kind == "")
        in_index = find_name(loop.items, ("in",), 1)
        check(in_index is not None)
        targets = loop.items[1:in_index]
        check(all(item.kind == NAME and not item.escaped or item.is_op(",") or item.is_group("(") for item in flatten(targets)))
        nodes = [self.parser.parse(loop.items[in_index + 1:-1]), args[0].node] + ([condition] if condition is not None else [])
        for node in nodes:
            self.check_understood(node.items)
            self.check_contents(node.items, ("yield", "await", "super", "__class__", name) + _SEES_VARIABLES, (":=",))
            check(not self.deferred(node))
        base = self.base_scope(path)
        check(base.kind == "function")
        names = set([name] + [item.text for item in flatten(targets) if item.kind == NAME])
        check(not names & (self.facts.shared | self.facts.deleted))
        loop_start = start_of(loop.items)
        for use in self.scopes.all_uses():
            if use.name not in names or use.kind != REF:
                continue
            found = self.scopes.lookup(use.name, use.scope)
            if not found or found[0].scope is not base:
                continue
            if use.name == name:
                # (nothing can see the list before it's done)
                scope = use.scope
                while scope is not base:
                    check(scope.kind == "comprehension")
                    scope = scope.parent
            elif not start <= (use.line, use.col) < end:
                # (what's before the loop can run again after it)
                check(not self.in_loop(path) and not any(loop_start <= binding.position() < end for binding in self.scopes.definitions(use)))
        new = name + " = [" + self.one_line(nodes[1], LEVEL["lambda"]) + " for " + self.source(targets) + " in " + self.one_line(nodes[0])
        if condition is not None:
            new += " if " + self.one_line(condition)
        new += "]"
        check(start[1] + len(new) <= MAX_LINE_LENGTH and "\n" not in new)
        return [start + end + (new,)]

    def to_assignment_function(self, path):
        """Turn def f(x): return y into def f(x) = y, and an if and an else that both return something into a conditional expression."""
        siblings, i = path[-1]
        items, children = siblings[i].items, siblings[i].children
        def_index = FileScopes.function_index(items)
        check(def_index is not None and not any(item.is_name("case", "yield") for item in items[:def_index]))
        self.check_understood(items)
        end = header_end(items, def_index + 1, (":", "="))
        check(end is not None and items[end].is_op(":"))
        statements = [items[end + 1:]] if items[end + 1:] else [child.items for child in children]
        check(statements and not (items[end + 1:] and children))

        def returned(items):
            check(items[0].is_name("return") and len(items) > 1 and find_op(items, (";",)) is None and find_where(items) is None)
            self.check_understood(items)
            self.check_contents(items, ("yield",))
            return self.parser.parse(items[1:])

        if len(statements) == 1:
            value = returned(statements[0])
            check(not items[end + 1:] or not children)
            check(items[end + 1:] or not children[0].children)
            kept = [value.items]
            check(value.kind not in (OPAQUE, "walrus", "star") and not has_line_break(value.items))
            source = self.source(value.items)
            if value.kind == "commas":
                source = "(" + source + ")"
        else:
            check(len(children) == 2 and children[0].items[0].is_name("if") and children[0].items[-1].is_op(":") and len(children[0].children) == 1)
            condition, other = children[0].items[1:-1], children[1]
            if other.items[0].is_name("else"):
                check(len(other.items) == 2 and len(other.children) == 1)
                other = other.children[0]
            check(not other.children and not children[0].children[0].children)
            condition = self.parser.parse(condition)
            self.check_contents(condition.items, ("yield",))
            values = returned(children[0].children[0].items), returned(other.items)
            kept = []
            source = self.one_line(values[0]) + " if " + self.one_line(condition) + " else " + self.one_line(values[1])
        start, last = end_of(items[:end]), end_of_statement(siblings[i])
        self.check_comments(start, last, kept)
        check(start[1] + len(" = " + source.split("\n")[0]) <= MAX_LINE_LENGTH)
        return [start + last + (" = " + source,)]

#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Working out what each name in a Coconut file refers to from its source, without compiling it.

Compiling loses where names come from (patterns become many assignments, and the names of type parameters
and of what's in where blocks change), and isn't possible while a file has an error in it, or instant. So a
FileScopes reads the source itself, leniently: it splits it into tokens and brackets, and then goes through
its statements, making the same scopes and bindings that the compiled code has, and recording what scope
each name is used in. All valid Python is valid Coconut, so this works for Python files too. What names
refer to in other files is worked out in resolve.py.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import re
import sys
from collections import OrderedDict

# -----------------------------------------------------------------------------------------------------------------------
# TOKENS:
# -----------------------------------------------------------------------------------------------------------------------

NAME = "name"
STRING = "string"
NUMBER = "number"
OP = "op"
CUSTOM_OP = "custom op"
GROUP = "group"  # brackets and everything in them (or the expressions in an f-string, whose text is "f")

# names that are never variables
KEYWORDS = frozenset((
    "and", "as", "assert", "break", "class", "continue", "def", "del", "elif", "else", "except", "finally", "for",
    "from", "global", "if", "import", "in", "is", "lambda", "\u03bb", "not", "or", "pass", "raise", "return", "try",
    "while", "with", "yield", "nonlocal", "async", "await", "True", "False", "None",
))

# what can come before def
DEF_MODIFIERS = frozenset(("async", "match", "case", "addpattern", "copyclosure", "recursive", "yield"))

LAMBDA_ARROWS = ("=>", "\u21d2")
ARROWS = ("->", "\u2192")

_OPS = (
    r"\|\?\*\*>=?|\|\?\*>=?|\|\?>=?|\|\*\*>=?|\|\*>=?|\|>=?"  # pipes
    r"|<\*\*\?\|=?|<\*\?\|=?|<\?\|=?|<\*\*\|=?|<\*\|=?|<\|=?"
    r"|\.\.\?\*\*>=?|\.\.\?\*>=?|\.\.\?>=?|\.\.\*\*>=?|\.\.\*>=?|\.\.>=?"  # compositions
    r"|<\*\*\?\.\.=?|<\*\?\.\.=?|<\?\.\.=?|<\*\*\.\.=?|<\*\.\.=?|<\.\.=?"
    r"|\.\.\.|\.\.=?|\*\*=?|//=?|<<=?|>>=?|\?\?=?|::=?|->|=>|:=|==|!=|<>|<=|>=|<:|\|\|=?"
    r"|[-+*/%@&|^]=|."
)

_NUMBER = (
    r"0[xXbBoO][\da-fA-F_]+"
    r"|\d[\d_]*(?:\.(?![.\w])|\.(?=[eE\d])[\d_]*)?(?:[eE][-+]?\d+)?(?:[jJlLi](?!\w))?"
    r"|\.\d[\d_]*(?:[eE][-+]?\d+)?[jJ]?"
)

_SPACE = r"[ \t\f\r\ufeff]*"

_TOKENS = _SPACE + (
    r"(?:(?P<newline>\n)"
    r"|(?P<comment>\#[^\n]*|\\\r?\n)"
    r"|(?P<string>[rRbBuUfFtTdD]{0,3}(?:\"\"\"|'''|\"|'))"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<number>NUMBER)"
    r"|(?P<op>OPS))"
)


_token_regex = re.compile(_TOKENS.replace("NUMBER", _NUMBER).replace("OPS", _OPS), re.U)


def _custom_token_regex(custom_ops):
    """A regex for the given custom operators, which are looked for wherever there isn't a newline, comment, or string."""
    # (making one with everything that's in _token_regex for each file would take longer than reading most of them)
    return re.compile("|".join(
        (r"(?<!\w)" if re.match(r"\w", op, re.U) else "") + re.escape(op) + (r"(?!\w)" if re.search(r"\w\Z", op, re.U) else "")
        for op in sorted(custom_ops, key=lambda op: (-len(op), op))
    ), re.U)


_op_regex = re.compile(_OPS)
_space_regex = re.compile(_SPACE)
_name_rest_regex = re.compile(r"\w*", re.U)

# declarations of custom operators
_custom_op_line_regex = re.compile(r":?operator[ \t]|from[ \t]+[.\w]+[ \t]+import[ \t]+(?:\([^)]*)?[^)\n]*\boperator[ \t]", re.U)
_custom_op_regex = re.compile(r"(?:^|\bimport\s*\(?\s*|,\s*):?operator[ \t]+([^\s,;:#()\[\]{}'\"`]+)", re.U)
# (what there has to be somewhere if there are any)
_maybe_custom_op_regex = re.compile(r"operator[ \t]")

_not_custom_ops = frozenset(("as", "import", "=", "==", "!=", "<=", ">=", "+=", "-=", "in", "is", "and", "or", "not", "if", "else", "for"))

# the ends of strings, by the quotes that start them
_string_end_regexes = dict(
    (quote, re.compile(r"(?:[^\\]|\\.)*?" + quote if len(quote) == 3 else r"(?:[^\\\n" + quote + r"]|\\.)*(?:" + quote + r"|(?=\n)|\Z)", re.S))
    for quote in ("'''", '"""', "'", '"')
)

# the start of a line that can only be a new statement, even if a bracket before it was never closed
_new_statement_regex = re.compile(
    r"([ \t]*)(?:"
    r"(?:(?:async|match|case|addpattern|copyclosure|recursive|yield)[ \t]+)*(?:def|class|data|union)[ \t]+(?:final[ \t]+)?[^\W\d]\w*"
    r"|import[ \t]+\w|from[ \t]+[.\w]+[ \t]+import\b|(?:return|raise|pass|assert|global|nonlocal|try|while|with)\b"
    r")",
    re.U,
)

_CLOSERS = {"(": ")", "[": "]", "{": "}"}

# the operators at each precedence, from the ones that bind the most loosely up (other than infix calls and custom operators)
OPERATOR_LEVELS = OrderedDict((
    ("or", ("or",)),
    ("and", ("and",)),
    ("not", ("not",)),
    ("compare", ("==", "!=", "<", ">", "<=", ">=", "\u2260", "\u2264", "\u2265", "\u2261", "is", "in", "matches")),
    ("pipe", ("|>", "|*>", "|**>", "|?>", "|?*>", "|?**>", "<|", "<*|", "<**|", "<?|", "<*?|", "<**?|")),
    ("compose", ("..>", "<..", "..*>", "<*..", "..**>", "<**..", "..?>", "<?..", "..?*>", "<*?..", "..?**>", "<**?..", "\u2218>", "<\u2218")),
    ("coalesce", ("??",)),
    ("infix", ("`",)),
    ("dots", ("..", "\u2218")),
    ("chain", ("::",)),
    ("|", ("|",)),
    ("^", ("^",)),
    ("&", ("&",)),
    ("shift", ("<<", ">>")),
    ("sum", ("+", "-")),
    ("product", ("*", "/", "//", "%", "@", "\u00d7")),
    ("power", ("**",)),
))

# the keywords that start statements that go on with the one before them
CONTINUATIONS = ("elif", "else", "except", "finally")


class Token(object):
    """A token, or a pair of brackets and what's in it (its items)."""
    __slots__ = ("kind", "text", "line", "col", "items", "escaped", "end")

    def __init__(self, kind, text, line, col, items=None, escaped=False, end=None):
        self.kind = kind
        self.text = text
        self.line = line
        self.col = col
        self.items = items
        self.escaped = escaped  # (whether there's a backslash before it, so that it's never a keyword)
        self.end = end  # for brackets (and f-strings), the (line, column) of where they end

    def __repr__(self):
        return "Token({t!r}, {i!r})".format(t=self.text, i=self.items) if self.items is not None else repr(self.text)

    def end_position(self):
        """The (line, column) of the end of the token."""
        if self.end is not None:
            return self.end
        newlines = self.text.count("\n")
        if newlines:
            return self.line + newlines, len(self.text) - self.text.rfind("\n") - 1
        return self.line, self.col + len(self.text)

    def is_name(self, *texts):
        return self.kind == NAME and not self.escaped and self.text in texts

    def is_op(self, *texts):
        return self.kind == OP and self.text in texts

    def is_group(self, *texts):
        return self.kind == GROUP and self.text in texts


class Statement(object):
    """A logical line, and the ones indented under it (its children)."""
    __slots__ = ("indent", "items", "children")

    def __init__(self, indent, items):
        self.indent = indent
        self.items = items
        self.children = []


class Reader(object):
    """Splits source code into Statements made of Tokens, without ever failing. If last is the Reader of an earlier version of the code,
    the statements before and after what's changed since aren't read again."""

    def __init__(self, text, last=None):
        self.text = text
        self.pos = 0
        self.line = 0
        self.line_start = 0
        self.indent = 0
        self.unclosed = False
        self.field_open = False  # whether the last field of an f-string that was read ended before its closing bracket
        self.custom_ops = set()
        self.custom_regex = None
        self.top = None  # the Statement with everything that's been read in it
        self.comments = []  # the (line, column, text) of each comment
        self.last = last
        # the (position, line, number of comments before it, index) of each top-level Statement without indentation that would still start
        #  there whatever came after what's before it
        self.starts = []

    def newlines(self, start, end):
        """Keep track of the line number when moving from start to end."""
        count = self.text.count("\n", start, end)
        if count:
            self.line += count
            self.line_start = self.text.rfind("\n", start, end) + 1

    def statements(self):
        """Get the top-level Statements."""
        if self.top is not None:
            return self.top.children
        self.top = top = Statement(-1, [])
        stack = [top]
        size = len(self.text)
        same = self.reuse_start()
        while self.pos < size:
            if size - self.pos in same and self.reuse_end(same[size - self.pos]):
                break
            start = (self.pos, self.line, len(self.comments), len(top.children)) if not self.unclosed else None
            self.unclosed = False
            items = self.read_line()
            if not items:
                continue
            if start is not None and not self.indent:
                self.starts.append(start)
            statement = Statement(self.indent, items)
            while len(stack) > 1 and stack[-1].indent >= self.indent:
                stack.pop()
            stack[-1].children.append(statement)
            stack.append(statement)
        return top.children

    def reuse_start(self):
        """Take the statements before what's changed from the last Reader, and get the starts that everything is the same after, as
        how much there is after each -> (the last Reader, its index)."""
        last, self.last = self.last, None
        # (custom operators change how everything after the line that declares them is read)
        if last is None or not last.starts or _maybe_custom_op_regex.search(last.text) or _maybe_custom_op_regex.search(self.text):
            return {}
        count = len(last.starts)
        # (binary searches, for the last start that everything is the same before, and the first that everything is the same after)
        low, high = 0, count
        while low < high:
            middle = (low + high) // 2
            if self.text.startswith(last.text[:last.starts[middle][0]]):
                low = middle + 1
            else:
                high = middle
        # (the statement before what's changed can have something else under it now)
        if low > 1:
            self.starts = last.starts[:low - 2]
            self.pos, self.line, comments, index = last.starts[low - 2]
            self.line_start = self.pos
            self.comments = last.comments[:comments]
            self.top.children = last.top.children[:index]
        low, high = max(low - 2, 0), count
        while low < high:
            middle = (low + high) // 2
            if self.text.endswith(last.text[last.starts[middle][0]:]):
                high = middle
            else:
                low = middle + 1
        size = len(last.text)
        return dict((size - last.starts[i][0], (last, i)) for i in range(low, count))

    def reuse_end(self, start):
        """Take the rest of the statements from the given start of the last Reader, if they're still on the same lines."""
        last, i = start
        _, line, comments, index = last.starts[i]
        if line != self.line:
            return False
        moved_comments, moved = len(self.comments) - comments, len(self.top.children) - index
        self.starts += [
            (len(self.text) - len(last.text) + start_pos, start_line, start_comments + moved_comments, start_index + moved)
            for start_pos, start_line, start_comments, start_index in last.starts[i + 1 if self.unclosed else i:]
        ]
        self.comments += last.comments[comments:]
        self.top.children += last.top.children[index:]
        return True

    def read_line(self):
        """Read a logical line."""
        m = _space_regex.match(self.text, self.pos)
        self.indent = len(m.group(0).replace("\ufeff", "").expandtabs(4))
        # (custom operators can be used after the line that declares or imports them)
        declaration = _custom_op_line_regex.match(self.text, m.end())
        if declaration is not None:
            end = self.text.find("\n", declaration.end())
            line = self.text[m.end():end if end != -1 else len(self.text)]
            custom_ops = [op for op in _custom_op_regex.findall(line) if op not in _not_custom_ops]
            if custom_ops:
                self.custom_ops.update(custom_ops)
                self.custom_regex = _custom_token_regex(self.custom_ops)
        return self.read_items(None)

    def read_items(self, closer, field=False):
        """Read up to the given closing bracket (or, if None, to the end of the logical line)."""
        items = []
        text = self.text
        size = len(text)
        escaped = False
        while self.pos < size:
            if field:
                self.pos = _space_regex.match(text, self.pos).end()
                if text.startswith((":", "!"), self.pos) and not text.startswith("!=", self.pos):
                    self.field_open = True
                    return items
            m = _token_regex.match(text, self.pos)
            if m is None:  # (such as at the end)
                self.pos += 1
                continue
            kind = m.lastgroup
            start = m.start(kind)
            custom = self.custom_regex.match(text, start) if self.custom_regex is not None and kind in ("name", "number", "op") else None
            if custom is not None:
                m, kind = custom, "custom"
                # (a built-in operator that starts with a custom one wins, as with != when ! is one)
                op = _op_regex.match(text, start)
                if op is not None and op.end() > m.end():
                    m, kind = op, "op"
            self.pos = m.end()
            if kind == "comment":
                if text[start] == "#":
                    self.comments.append((self.line, start - self.line_start, text[start:self.pos]))
                self.newlines(start, self.pos)
                continue
            if kind == "newline":
                self.line += 1
                self.line_start = self.pos
                if closer is None:
                    return items
                new_statement = _new_statement_regex.match(text, self.pos)
                if new_statement is not None and len(new_statement.group(1).expandtabs(4)) <= self.indent:
                    self.unclosed = True
                    return items
                continue
            line, col = self.line, start - self.line_start
            token_text = sys.intern(text[start:self.pos]) if kind != "string" else text[start:self.pos]
            if kind == "string":
                items.append(self.read_string(token_text, line, col))
            elif kind == "name":
                # (names can have characters in them that \w doesn't match)
                while self.pos < size and ord(text[self.pos]) > 127 and (token_text + text[self.pos]).isidentifier():
                    self.pos = _name_rest_regex.match(text, self.pos + 1).end()
                    token_text = text[start:self.pos]
                items.append(Token(NAME, token_text, line, col, escaped=escaped))
            elif kind == "number":
                items.append(Token(NUMBER, token_text, line, col))
            elif kind == "custom":
                if escaped and re.match(r"\w", token_text, re.U):
                    # (a name that's also a custom operator)
                    items.append(Token(NAME, token_text, line, col, escaped=True))
                else:
                    items.append(Token(CUSTOM_OP, token_text, line, col))
            elif token_text in _CLOSERS:
                items.append(Token(GROUP, token_text, line, col, self.read_items(_CLOSERS[token_text])))
                items[-1].end = (self.line, self.pos - self.line_start)
                if self.unclosed:
                    return items
            elif token_text in ")]}":
                if closer is not None:
                    return items
            elif token_text == "\\":
                # (\\ is a code passthrough rather than an escaped name)
                escaped = not escaped
                continue
            else:
                items.append(Token(OP, token_text, line, col))
            escaped = False
        return items

    def read_string(self, start_text, line, col):
        """Read the rest of a string (or the expressions in an f-string or t-string)."""
        quote = start_text.lstrip("rRbBuUfFtTdD")
        prefix = start_text[:-len(quote)].lower()
        start = self.pos
        if "f" not in prefix and "t" not in prefix:
            m = _string_end_regexes[quote].match(self.text, start)
            self.pos = m.end() if m is not None else len(self.text)
            self.newlines(start, self.pos)
            return Token(STRING, start_text + self.text[start:self.pos], line, col)
        items = []
        text = self.text
        size = len(text)
        while self.pos < size:
            if text.startswith(quote, self.pos):
                self.pos += len(quote)
                break
            c = text[self.pos]
            if c == "\n":
                if len(quote) == 1:
                    break
                self.pos += 1
                self.newlines(self.pos - 1, self.pos)
            elif text.startswith("\\N{", self.pos) and "r" not in prefix:
                self.pos = text.find("}", self.pos) + 1 or size
            elif c == "\\" and not text.startswith("{", self.pos + 1):
                self.newlines(self.pos, self.pos + 2)
                self.pos += 2
            elif c == "{" and text.startswith("{", self.pos + 1):
                self.pos += 2
            elif c == "{":
                self.read_field(items)
                if self.unclosed:
                    break
            else:
                self.pos += 1
        return Token(GROUP, "f", line, col, items, end=(self.line, self.pos - self.line_start))

    def read_field(self, items):
        """Read a {field} of an f-string into items, as brackets."""
        line, col = self.line, self.pos - self.line_start
        self.pos += 1
        field_items = self.read_items("}", field=True)
        field = Token(GROUP, "{f", line, col, field_items, end=(self.line, self.pos - self.line_start))
        items.append(field)
        field_open, self.field_open = self.field_open, False
        if self.unclosed or not field_open:
            return
        text = self.text
        # (what's left is a conversion and a format specification, which can have more fields in it)
        while self.pos < len(text):
            c = text[self.pos]
            if text.startswith("\\N{", self.pos):
                self.pos = text.find("}", self.pos) + 1 or len(text)
                continue
            if c == "{":
                self.read_field(items)
                if self.unclosed:
                    return
                continue
            if c == "\n":
                return
            self.pos += 1
            if c == "}":
                field.end = (self.line, self.pos - self.line_start)
                return


# -----------------------------------------------------------------------------------------------------------------------
# SCOPES:
# -----------------------------------------------------------------------------------------------------------------------

# kinds of bindings
DEF = "def"
CLASS = "class"
DATA = "data"
UNION = "union"
VARIABLE = "variable"
PARAM = "param"
FIELD = "field"  # (of a data type)
TYPE = "type"
TYPE_PARAM = "type param"
IMPORT = "import"

CLASS_KINDS = (CLASS, DATA, UNION)

# kinds of uses of names
BIND = "bind"
REF = "ref"
ATTR = "attr"
KEYWORD_ARG = "keyword arg"
MODULE = "module"  # (part of the name of a module in an import)
IMPORTED = "imported"  # (a name imported from a module)


class Suite(object):
    """A block of statements, for telling which bindings can reach a use. Blocks that only one of ever runs (such as those
    of an if and its else) have the same group."""
    __slots__ = ("parent", "group", "narrowed")

    def __init__(self, parent=None, group=None, narrowed=None):
        self.parent = parent
        self.group = group
        # the names that are known to be instances of something in it, as name -> (items, scope) of the class
        self.narrowed = narrowed or {}

    def chain(self):
        suites = []
        suite = self
        while suite is not None:
            suites.append(suite)
            suite = suite.parent
        return suites


class Scope(object):
    """Something that names are looked up in."""
    __slots__ = ("kind", "parent", "bindings", "stars", "outer_names", "owner", "suite", "def_suite")

    def __init__(self, kind, parent=None, suite=None):
        # "module", "function" (which lambdas are too), "class", "comprehension", "where", "type params", or "defaults"
        self.kind = kind
        self.parent = parent
        self.bindings = {}
        self.stars = []  # the modules that everything is imported from
        self.outer_names = {}  # names declared global or nonlocal
        self.owner = None  # the Binding of the class or function whose scope this is
        self.suite = Suite()
        self.def_suite = suite  # the suite that this scope is made in

    def module(self):
        scope = self
        while scope.parent is not None:
            scope = scope.parent
        return scope

    def binder(self):
        """The scope that := binds names in."""
        scope = self
        while scope.kind in ("comprehension", "where", "type params", "defaults") and scope.parent is not None:
            scope = scope.parent
        return scope


class Binding(object):
    """Something that gives a name a value."""
    __slots__ = (
        "name", "kind", "line", "col", "scope", "suite", "inner", "module", "imported", "bases", "annotation", "value",
        "adds", "is_overload", "is_accessor", "is_async", "is_first_param", "decorators", "params", "case_params", "pattern_class", "field_of", "bound_at",
        "index", "iterates", "is_context", "function", "stars", "declared", "has_patterns", "signatures", "header_end",
    )

    def __init__(self, name, kind, line, col, scope, suite):
        self.name = name
        self.kind = kind
        self.line = line
        self.col = col
        self.scope = scope
        self.suite = suite
        self.bound_at = (line, col)  # the position after which it has its value
        self.inner = None  # the Scope of a class or function
        self.module = None  # for imports, the module (such as "..a.b"), and
        self.imported = None  # the name imported from it (or None if it's the module itself)
        self.bases = ()  # for classes, (items, scope) of each base class (or a Binding, for a variant's union)
        self.annotation = None  # (items, scope) of the type (of what it returns, for a function)
        self.value = None  # (items, scope) of the value (of what it returns, for a function)
        self.adds = False  # whether it's an addpattern def, so that the definition before it still matters
        self.is_overload = False
        self.is_accessor = False  # whether it's a property's setter or deleter
        self.is_async = False
        self.is_first_param = False
        self.decorators = ()
        self.params = None  # for functions and data types, the Bindings of the parameters
        self.case_params = ()  # for case defs, the Bindings of the parameters of every case
        self.pattern_class = None  # (items, scope) of the class that a pattern says it's an instance of
        self.field_of = None  # (items, scope, name or number) of the class and field that it's matched with in a class pattern
        # what it's given of its value:
        self.index = ()  # the item of the item ... (for destructuring)
        self.iterates = False  # each item (for a for loop)
        self.is_context = False  # what entering it as a context manager gives (for a with statement)
        self.function = None  # for attributes, the name of the method that they're assigned to in
        self.stars = ""  # for parameters, the * or ** before it
        self.declared = ()  # for parameters of a case def's cases, (items, scope) of the type that each type line gives them
        self.has_patterns = False  # for data types, whether what's in its parentheses are patterns (as in match data)
        self.signatures = 0  # for case defs, how many type lines there are
        self.header_end = None  # for functions, the (line, col) of the end of what comes before the : or =

    def __repr__(self):
        return "Binding({n!r}, {k!r}, {l}, {c})".format(n=self.name, k=self.kind, l=self.line, c=self.col)

    def position(self):
        return self.line, self.col


class Use(object):
    """An appearance of a name in the source."""
    __slots__ = ("name", "kind", "line", "col", "scope", "suite", "info", "in_pattern")

    def __init__(self, name, kind, line, col, scope, suite, info=None):
        self.name = name
        self.kind = kind
        self.line = line
        self.col = col
        self.scope = scope
        self.suite = suite
        # the Binding for a BIND or IMPORTED, the module for a MODULE, or the items of what it's an attribute (or
        #  keyword argument) of for an ATTR (or KEYWORD_ARG)
        self.info = info
        # (whether a KEYWORD_ARG is in a class pattern, where it's an attribute)
        self.in_pattern = False

    def __repr__(self):
        return "Use({n!r}, {k!r}, {l}, {c})".format(n=self.name, k=self.kind, l=self.line, c=self.col)


def skip_final(items):
    """Remove a final (the soft keyword) from the start of items."""
    if len(items) > 1 and items[0].is_name("final") and (items[1].kind == NAME and not items[1].is_name("as", "in", "if") or items[1].is_group("(") and len(items) == 2):
        return items[1:]
    return items


def split_at(items, *texts):
    """Split items at each of the given operators."""
    parts = [[]]
    for item in items:
        if item.kind == OP and item.text in texts:
            parts.append([])
        else:
            parts[-1].append(item)
    return parts


def find_op(items, texts, start=0):
    for i in range(start, len(items)):
        if items[i].kind == OP and items[i].text in texts:
            return i
    return None


def find_assignments(items, limit, texts=("=",)):
    """Find the operators before limit that assign something (unlike the one in x `.y = 1`)."""
    found = []
    in_backticks = False
    for i in range(limit):
        if items[i].is_op("`"):
            in_backticks = not in_backticks
        elif not in_backticks and items[i].is_op(*texts):
            found.append(i)
    return found


def find_name(items, texts, start=0):
    """Find a keyword (which can't be after a dot)."""
    for i in range(start, len(items)):
        item = items[i]
        if item.kind == NAME and item.text in texts and not item.escaped and not (i and items[i - 1].kind == OP and items[i - 1].text == "."):
            return i
    return None


def is_value_end(item):
    """Whether item can be the end of a value (such that a bracket after it is a call or a subscript)."""
    if item.kind == NAME:
        return item.escaped or item.text not in KEYWORDS or item.text in ("True", "False", "None")
    return item.kind in (STRING, NUMBER, GROUP) or item.kind == OP and item.text in ("$", "?", ")")


def is_update_section(items):
    """Whether what's in parentheses is an update section like (.x += 1)."""
    return len(items) > 1 and items[0].is_op(".") and any(
        item.kind in (OP, CUSTOM_OP) and item.text.endswith("=") and item.text not in ("==", "!=", "<=", ">=") for item in items
    )


def is_matches_section(items, i):
    """Whether the 'matches' at i is the operator of a section like '(. matches int())', which needs a space after its '.' to not be an
    attribute, as in '.matches'."""
    if i and items[i - 1].is_name("not"):
        i -= 1
        spaced = True
    else:
        spaced = i and (items[i - 1].line, items[i - 1].col + 1) != (items[i].line, items[i].col)
    return bool(spaced) and items[i - 1].is_op(".") and (i < 2 or items[i - 2].kind == OP and not is_value_end(items[i - 2]))


def flatten(items):
    """All of the items in some items, including those in brackets."""
    found = []
    for item in items:
        found.append(item)
        if item.items:
            found += flatten(item.items)
    return found


def start_of(items):
    return items[0].line, items[0].col


def end_of(items):
    return max(item.end_position() for item in items)


def end_of_statement(statement):
    while statement.children:
        statement = statement.children[-1]
    return end_of(statement.items)


def header_end(items, start, texts=(":",)):
    """Find where the header of a compound statement ends, skipping lambdas."""
    lambdas = 0
    for i in range(start, len(items)):
        item = items[i]
        if item.is_name("lambda", "\u03bb"):
            lambdas += 1
        elif item.kind == OP:
            if item.text == ":" and lambdas:
                lambdas -= 1
            elif item.text in texts:
                return i
    return None


class FileScopes(object):
    """The names in a Coconut (or Python) file, and what they refer to."""

    def __init__(self, text, reader=None):
        self.uses = {}  # line -> [Use]
        self.module = Scope("module")
        self.classes = []  # the Bindings of all of the classes in the file
        self.class_members = None  # (made by members)
        self.all_strings = []  # the strings in __all__
        self.custom_ops = set()
        self.is_checking = False  # whether what's being gone through is a pattern that checks attributes rather than assigning to them
        self.pattern_start = None  # where the pattern that's being gone through starts
        if reader is None:
            reader = Reader(text)
        self.custom_ops = reader.custom_ops
        self.suite = self.module.suite
        self.block(reader.statements(), self.module, self.module)

    # ------------------------------------------------------------------ recording

    def use(self, token, kind, scope, info=None):
        use = Use(token.text, kind, token.line, token.col, scope, self.suite, info)
        self.uses.setdefault(token.line, []).append(use)
        return use

    def bind(self, token, scope, kind=VARIABLE, visible=True):
        """Record that token is given a value in scope (or, if not visible, only as an attribute of what scope is of)."""
        outer = scope.outer_names.get(token.text)
        if outer is not None:
            scope = outer
        binding = Binding(token.text, kind, token.line, token.col, scope, self.suite)
        if visible:
            scope.bindings.setdefault(token.text, []).append(binding)
        self.use(token, BIND, scope, binding)
        return binding

    def use_at(self, line, col):
        """The use of a name at (or just before) a position."""
        before = None
        for use in self.uses.get(line, ()):
            end = use.col + len(use.name)
            if use.col <= col < end:
                return use
            if col == end:
                before = use
        return before

    def all_uses(self):
        for line in sorted(self.uses):
            for use in self.uses[line]:
                yield use

    # ------------------------------------------------------------------ statements

    def block(self, statements, scope, bind):
        """Go through a block of statements, looking names up in scope and binding them in bind."""
        outer_suite = self.suite
        group = None
        decorators = []
        for i, statement in enumerate(statements):
            items = statement.items
            first = items[0]
            if first.is_op("@"):
                self.expr(items[1:], scope)
                decorators.append(items[1:])
                continue
            # (only one of the blocks of an if and its elifs and else is run, and the same goes for an except and an else)
            if first.is_name("else", "elif", "except"):
                group = group or object()
            elif not first.is_name("finally"):
                group = object()
            if self.is_where(statement):
                continue
            def_index = self.function_index(items)
            if def_index is not None and i + 1 < len(statements) and self.is_where(statements[i + 1]):
                # def <name>(<params>) = match <value>: with a where: block for the match expression, which can use the parameters
                self.function(items, def_index, statement.children, scope, bind, decorators, where_children=statements[i + 1].children)
            else:
                self.statement(items, statement.children, self.scope_after(statements, i, scope), bind, group, decorators)
            self.suite = outer_suite
            decorators = []

    @staticmethod
    def is_where(statement):
        items = statement.items
        return len(items) == 2 and items[0].is_name("where") and items[1].is_op(":")

    def scope_after(self, statements, i, scope):
        """The scope of the statement at i, given that a where: block for a match expression goes after it."""
        if i + 1 < len(statements) and self.is_where(statements[i + 1]):
            return self.where_block(statements[i + 1].children, scope)
        return scope

    def inner_block(self, items, children, scope, bind, group=None, narrowed=None):
        """Go through the body of a compound statement: what's after its : (or =) on the same line, or else the block under it."""
        outer_suite = self.suite
        self.suite = Suite(outer_suite, group, narrowed)
        if items:
            self.statement(items, children, scope, bind)
        else:
            self.block(children, scope, bind)
        self.suite = outer_suite

    def where_block(self, children, scope, items=()):
        """Get the scope of a where: block, whose statements are children, other than any on the same line, which is items."""
        where_scope = Scope("where", scope, self.suite)
        outer_suite = self.suite
        self.suite = where_scope.suite
        if items:
            self.statement(items, children, where_scope, where_scope)
        else:
            self.block(children, where_scope, where_scope)
        self.suite = outer_suite
        return where_scope

    def statement(self, items, children, scope, bind, group=None, decorators=()):
        """Go through a statement: items, with the block of children under it."""
        if not items:
            return
        first = items[0]
        # (a colon makes what's after it a keyword)
        if first.is_op(":") and len(items) > 1:
            items = items[1:]
            first = items[0]
            if first.is_name("match") and len(items) > 1 and items[1].is_group("[") and find_op(items, ("=",)) is not None:
                return self.simple_statement(items[1:], children, scope, bind)
        second = items[1] if len(items) > 1 else None
        if first.kind == NAME and not first.escaped:
            text = first.text
            def_index = self.function_index(items)
            if def_index is not None:
                return self.function(items, def_index, children, scope, bind, decorators)
            class_index = 1 if text == "match" else 0
            if class_index < len(items) and (
                items[class_index].is_name("class") and class_index == 0
                or items[class_index].is_name("data", "union") and class_index + 1 < len(items) and items[class_index + 1].kind == NAME
                and not items[class_index + 1].is_name("in", "is", "if", "and", "or", "not", "matches")
            ) and not self.is_class_pattern(items, class_index):
                return self.class_def(items, class_index, children, scope, bind, decorators)
            if text == "case" and second is not None and second.is_name("data"):  # (the old way to write a union)
                return self.class_def(items, 1, children, scope, bind, decorators)
            handler = getattr(self, "statement_" + text, None)
            if handler is not None and handler(items, children, scope, bind, group):
                return
        # several statements on one line, except that a statement lambda goes to the end of the line
        def_index = find_name(items, ("def",))
        semicolon = find_op(items, (";",))
        if semicolon is not None and (def_index is None or semicolon < def_index):
            self.statement(items[:semicolon], [], scope, bind)
            return self.statement(items[semicolon + 1:], children, scope, bind)
        self.simple_statement(items, children, scope, bind)

    @staticmethod
    def is_class_pattern(items, class_index):
        """Whether this is an assignment to a pattern like class Name(...) or data Name(...) rather than a definition."""
        group_index = class_index + 2
        return (
            group_index + 1 < len(items) and items[group_index].is_group("(")
            and items[group_index + 1].kind == OP and items[group_index + 1].text != ":"
            and find_op(items, ("=",)) is not None
        )

    @staticmethod
    def has_cases(children, texts=("case",)):
        """Whether what's under a statement is the cases of a match block."""
        if not children:
            return False
        items = children[0].items
        return items[0].is_name(*texts) and len(items) > 1 and not any(item.is_name("def") for item in items[1:3])

    def statement_if(self, items, children, scope, bind, group):
        end = header_end(items, 1)
        if end is None:
            end = len(items)
        self.expr(items[1:end], scope)
        self.inner_block(items[end + 1:], children, scope, bind, group, narrowing(items[1:end], scope))
        return True

    statement_elif = statement_if

    def statement_assert(self, items, children, scope, bind, group):
        self.suite.narrowed.update(narrowing(split_at(items[1:], ",")[0], scope))
        return False

    def statement_while(self, items, children, scope, bind, group):
        return self.statement_if(items, children, scope, bind, None)

    def statement_else(self, items, children, scope, bind, group):
        self.inner_block(items[2:], children, scope, bind, group)
        return True

    def statement_try(self, items, children, scope, bind, group):
        # (what's bound in a try usually still is after it)
        if items[2:]:
            self.statement(items[2:], children, scope, bind)
        else:
            self.block(children, scope, bind)
        return True

    statement_finally = statement_try

    def statement_except(self, items, children, scope, bind, group):
        end = header_end(items, 1)
        if end is None:
            end = len(items)
        header = items[1:end]
        is_star = bool(header) and header[0].is_op("*")
        if is_star:
            header = header[1:]
        outer_suite = self.suite
        self.suite = Suite(outer_suite, group)
        as_index = find_name(header, ("as",))
        if as_index is None:
            self.expr(header, scope)
        else:
            self.expr(header[:as_index], scope)
            if as_index + 1 < len(header) and header[as_index + 1].kind == NAME:
                binding = self.bind(header[as_index + 1], bind)
                group_class = [Token(NAME, "ExceptionGroup", binding.line, binding.col)]
                binding.pattern_class = (group_class if is_star else header[:as_index], scope)
            self.expr(header[as_index + 3:], scope)
        if items[end + 1:]:
            self.statement(items[end + 1:], children, scope, bind)
        else:
            self.block(children, scope, bind)
        self.suite = outer_suite
        return True

    def statement_for(self, items, children, scope, bind, group):
        in_index = find_name(items, ("in",), 1)
        if in_index is None:
            return False
        end = header_end(items, in_index)
        if end is None:
            end = len(items)
        self.expr(items[in_index + 1:end], scope)
        outer_suite = self.suite
        self.suite = Suite(outer_suite)
        for binding in self.pattern(items[1:in_index], bind, scope):
            binding.value = (items[in_index + 1:end], scope)
            binding.iterates = True
        if items[end + 1:]:
            self.statement(items[end + 1:], children, scope, bind)
        else:
            self.block(children, scope, bind)
        self.suite = outer_suite
        return True

    def statement_async(self, items, children, scope, bind, group):
        if len(items) < 2:
            return False
        # async for, async with, async with for, async match for
        for_index = next((i for i, item in enumerate(items) if not item.is_name("async", "match", "with")), 0)
        if for_index < len(items) and items[for_index].is_name("for"):
            return self.statement_for(items[for_index:], children, scope, bind, group)
        # (async match with too)
        if for_index and items[for_index - 1].is_name("with"):
            return self.statement_with(items[for_index - 1:], children, scope, bind, group)
        return False

    def statement_with(self, items, children, scope, bind, group):
        end = header_end(items, 1)
        if end is None:
            end = len(items)
        header = items[1:end]
        if len(header) == 1 and header[0].is_group("(") and find_name(header[0].items, ("as",)) is not None:
            header = header[0].items
        for part in split_at(header, ","):
            as_index = find_name(part, ("as",))
            if as_index is None:
                self.expr(part, scope)
            else:
                self.expr(part[:as_index], scope)
                for binding in self.pattern(part[as_index + 1:], bind, scope):
                    binding.value = (part[:as_index], scope)
                    binding.is_context = True
        # (what's in a with always runs)
        if items[end + 1:]:
            self.statement(items[end + 1:], children, scope, bind)
        else:
            self.block(children, scope, bind)
        return True

    def statement_match(self, items, children, scope, bind, group):
        second = items[1] if len(items) > 1 else None
        if second is None or second.kind == OP and second.text not in ("*", "**", "==", "-") and not items[-1].is_op(":"):
            return False
        i = 1
        while i < len(items) and items[i].is_name("async"):
            i += 1
        if i < len(items) and items[i].is_name("for"):
            return self.statement_for(items[i:], children, scope, bind, group)
        if i + 1 < len(items) and items[i].is_name("with"):
            # (match async with for)
            if items[i + 1].is_name("for"):
                return self.statement_for(items[i + 1:], children, scope, bind, group)
            return self.statement_with(items[i:], children, scope, bind, group)
        ends_with_colon = items[-1].is_op(":")
        # match <value>: with cases under it
        if ends_with_colon and self.has_cases(children):
            self.match_block(items[1:-1], children, scope, bind)
            return True
        # match <pattern> [not] in <value> [if <condition>]:
        in_index = find_name(items, ("in",), 1)
        end = header_end(items, in_index) if in_index is not None else None
        if end is not None:
            pattern_items = items[1:in_index]
            if pattern_items and pattern_items[-1].is_name("not"):
                pattern_items = pattern_items[:-1]
            value = items[in_index + 1:end]
            if_index = find_name(value, ("if",))
            guard = []
            if if_index is not None:
                # (unless it's a conditional expression)
                else_index = find_name(value, ("else",), if_index)
                if else_index is not None:
                    if_index = find_name(value, ("if",), else_index)
                if if_index is not None:
                    value, guard = value[:if_index], value[if_index + 1:]
            self.expr(value, scope)
            outer_suite = self.suite
            self.suite = Suite(outer_suite)
            for binding in self.checking_pattern(pattern_items, bind, scope):
                binding.value = (value, scope)
            self.expr(guard, scope)
            if items[end + 1:]:
                self.statement(items[end + 1:], children, scope, bind)
            else:
                self.block(children, scope, bind)
            self.suite = outer_suite
            return True
        # match <pattern> = <value> (but match[x] = <value> assigns to an item of a variable)
        if find_op(items, ("=",)) is not None and not (second.is_group("[") and len(items) > 2 and items[2].is_op("=", ".", ":")):
            self.simple_statement(items[1:], children, scope, bind)
            return True
        return False

    def statement_case(self, items, children, scope, bind, group):
        # (the old way to write a match block, with matches under it)
        if len(items) > 1 and items[-1].is_op(":") and self.has_cases(children, ("match", "case")):
            self.match_block(items[1:-1], children, scope, bind)
            return True
        return False

    statement_cases = statement_case

    def match_block(self, value, children, scope, bind):
        """Go through the cases of a match block or match expression."""
        self.expr(value, scope)
        group = object()
        outer_scope = scope
        for i, child in enumerate(children):
            items = child.items
            if self.is_where(child):
                continue
            scope = self.scope_after(children, i, outer_scope)
            if items[0].is_name("case", "match"):
                end = header_end(items, 1, (":", "="))
                if end is None:
                    end = len(items)
                outer_suite = self.suite
                self.suite = Suite(outer_suite, group)
                for binding in self.checking_pattern(items[1:end], bind, scope, guard=True):
                    binding.value = (value, scope)
                guard_index = find_name(items[1:end], ("if",))
                self.suite.narrowed.update(narrowing(value + [Token(NAME, "matches", 0, 0)] + items[1:end][:guard_index], scope))
                if guard_index is not None:
                    self.suite.narrowed.update(narrowing(items[1:end][guard_index + 1:], scope))
                if items[end + 1:]:
                    self.statement(items[end + 1:], child.children, scope, bind)
                else:
                    self.block(child.children, scope, bind)
                self.suite = outer_suite
            elif items[0].is_name("else"):
                self.inner_block(items[2:], child.children, scope, bind, group)
            else:
                self.statement(items, child.children, scope, bind)

    def statement_type(self, items, children, scope, bind, group):
        i = 1
        if len(items) > 2 and items[1].is_name("final") and items[2].kind == NAME:
            i = 2
        if len(items) <= i or items[i].kind != NAME or items[i].is_name("in", "is", "if", "and", "or", "not", "matches"):
            return False
        equals = find_op(items, ("=",))
        if equals is None:
            return False
        binding = self.bind(items[i], bind, TYPE)
        type_scope = Scope("type params", scope, self.suite)
        if items[i + 1].is_group("["):
            self.type_params(items[i + 1].items, type_scope)
        self.expr(items[equals + 1:], type_scope, types=True)
        binding.annotation = (items[equals + 1:], type_scope)
        return True

    def statement_operator(self, items, children, scope, bind, group):
        # (this declares an operator, which is defined elsewhere)
        if len(items) != 2 or items[1].kind not in (CUSTOM_OP, NAME):
            return False
        self.use(items[1], REF, scope)
        return True

    def statement_global(self, items, children, scope, bind, group):
        if len(items) < 2 or items[1].kind != NAME and not items[1].is_group("("):
            return False
        # (global x = 1 and global x += 1 also assign to x)
        end = next((i for i, item in enumerate(items) if item.kind == OP and item.text not in (",", ";")), None)
        names = [item for item in items[1:end] if item.kind == NAME]
        if len(items) > 1 and items[1].is_group("("):
            names += [item for item in items[1].items if item.kind == NAME]
        for item in names:
            if items[0].text == "global":
                outer = scope.module()
            else:
                outer = bind.parent
                while outer is not None and (outer.kind not in ("function", "where") or item.text not in outer.bindings) and outer.parent is not None:
                    outer = outer.parent
            if outer is not None and outer is not bind:
                bind.outer_names[item.text] = outer
        if end is not None:
            self.simple_statement(items[1:], children, scope, bind)
        else:
            for item in names:
                self.use(item, REF, scope)
        return True

    statement_nonlocal = statement_global

    def statement_lazy(self, items, children, scope, bind, group):
        if len(items) > 1 and items[1].is_name("import"):
            return self.statement_import(items[1:], children, scope, bind, group)
        if len(items) > 1 and items[1].is_name("from"):
            return self.statement_from(items[1:], children, scope, bind, group)
        return False

    def statement_import(self, items, children, scope, bind, group):
        items = items[1:]
        if len(items) == 1 and items[0].is_group("("):
            items = items[0].items
        for part in split_at(items, ",", ";"):
            as_index = find_name(part, ("as",))
            path = [item for item in part[:as_index] if item.kind == NAME]
            if not path:
                continue
            module = ".".join(item.text for item in path)
            if as_index is None:
                binding = self.bind(path[0], bind, IMPORT)
                binding.module = path[0].text
                # (what importing a.b.c binds is a, but going to it should go to a rather than here)
                self.uses[path[0].line][-1].kind = MODULE
                self.uses[path[0].line][-1].info = path[0].text
                path_uses = path[1:]
                so_far = path[0].text
                for item in path_uses:
                    so_far += "." + item.text
                    self.use(item, MODULE, scope, so_far)
            else:
                so_far = ""
                for item in path:
                    so_far += ("." if so_far else "") + item.text
                    self.use(item, MODULE, scope, so_far)
                for item in part[as_index + 1:]:
                    if item.kind == NAME and not item.is_name("final"):
                        binding = self.bind(item, bind, IMPORT)
                        binding.module = module
                        self.uses[item.line][-1].kind = IMPORTED
        return True

    def statement_from(self, items, children, scope, bind, group):
        import_index = next((i for i, item in enumerate(items) if item.is_name("import")), None)
        if import_index is None:
            return False
        module = ""
        for item in items[1:import_index]:
            if item.kind == OP:
                module += item.text
            elif item.kind == NAME:
                module += item.text
                self.use(item, MODULE, scope, module)
        names = items[import_index + 1:]
        if len(names) == 1 and names[0].is_group("("):
            names = names[0].items
        semicolon = find_op(names, (";",))
        rest = names[semicolon + 1:] if semicolon is not None else []
        if semicolon is not None:
            names = names[:semicolon]
        for part in split_at(names, ","):
            part = [item for item in part if not item.is_op(":")]
            if part and part[0].is_op("*"):
                bind.stars.append(module)
                continue
            if len(part) == 2 and part[0].is_name("operator") and part[1].kind in (CUSTOM_OP, NAME) and not part[1].is_name("as"):
                part = part[1:]
            part = skip_final(part)
            if not part or part[0].kind not in (NAME, CUSTOM_OP):
                continue
            name = part[0]
            target = name
            as_index = find_name(part, ("as",))
            if as_index is not None and as_index + 1 < len(part):
                target = part[-1]
                if target.is_group("(") and len(target.items) == 1:
                    target = target.items[0]
                if target.kind not in (NAME, CUSTOM_OP):
                    target = name
            binding = self.bind(target, bind, IMPORT)
            binding.module = module
            binding.imported = name.text
            self.uses[target.line][-1].kind = IMPORTED
            if target is not name:
                self.use(name, IMPORTED, scope, binding)
        if rest:
            self.statement(rest, children, scope, bind)
        return True

    def simple_statement(self, items, children, scope, bind):
        """Go through an assignment or an expression (or a return, etc.)."""
        # <stmt> where: (or <targets> = where:)
        where = next((i for i in range(len(items) - 1) if items[i].is_name("where") and items[i + 1].is_op(":")), None)
        if where is not None and (where or where == len(items) - 2) and find_name(items[:where], ("lambda", "\u03bb")) is None:
            where_scope = self.where_block(children, scope, items[where + 2:])
            items = items[:where]
            children = []
            if items and items[-1].is_op("="):
                for target in split_at(items[:-1], "="):
                    self.target(target, bind, where_scope)
                return
            scope = where_scope
        items = skip_final(items)
        # (nothing after a lambda is part of an assignment)
        limit = len(items)
        for i, item in enumerate(items):
            if item.kind == OP and item.text in LAMBDA_ARROWS or i and item.is_name("def", "lambda", "\u03bb"):
                limit = i
                break
        equals = find_assignments(items, limit)
        value_start = equals[-1] + 1 if equals else 0
        value = items[value_start:]
        # a match expression
        match_index = 1 if value and value[0].is_name("return") else 0
        is_match = (
            len(value) > match_index + 1 and value[match_index].is_name("match") and value[-1].is_op(":")
            and self.has_cases(children)
        )
        targets = split_at(items[:equals[-1]], "=") if equals else []
        bound = []
        if targets:
            end = last_position(value)
            colon = find_op(targets[0], (":",))
            if colon is not None:
                # <target>: <type> = <value>
                self.expr(targets[0][colon + 1:], scope, types=True)
                bound = self.target(targets[0][:colon], bind, scope)
                for binding in bound:
                    binding.annotation = (targets[0][colon + 1:], scope)
            else:
                for target in targets:
                    bound += self.target(target, bind, scope)
            for binding in bound:
                binding.bound_at = max(binding.bound_at, end)
                if not is_match:
                    binding.value = (value, scope)
            if len(targets) == 1 and len(targets[0]) == 1 and targets[0][0].text == "__all__" and scope.kind == "module":
                self.find_strings(value)
        else:
            colon = find_op(value[:limit], (":",))
            if colon is not None and not is_match and not value[0].is_name(*KEYWORDS) and colon + 1 < len(value):
                # <target>: <type>
                self.expr(value[colon + 1:], scope, types=True)
                for binding in self.target(value[:colon], bind, scope):
                    binding.annotation = (value[colon + 1:], scope)
                return
        if is_match:
            self.match_block(value[match_index + 1:-1], children, scope, bind)
            return
        self.expr(value, scope)
        if children:
            # (such as when the statement isn't understood)
            self.block(children, scope, bind)

    def find_strings(self, items):
        """Find the names in __all__."""
        for item in items:
            if item.kind == STRING:
                m = re.match(r"(['\"])([^\W\d]\w*)\1\Z", item.text, re.U)
                if m:
                    self.all_strings.append(Token(NAME, m.group(2), item.line, item.col + 1))
                    self.use(self.all_strings[-1], REF, self.module)
            elif item.kind == GROUP:
                self.find_strings(item.items)

    def target(self, items, bind, scope):
        """Go through what's on the left of an =, returning what it binds."""
        return self.pattern(skip_final(items), bind, scope)

    # ------------------------------------------------------------------ definitions

    @classmethod
    def function_index(cls, items):
        """Where the def of the function definition that a statement is is in its items, or None if it isn't one."""
        def_index = 0
        while def_index < len(items) and items[def_index].is_name(*DEF_MODIFIERS):
            def_index += 1
        if def_index < len(items) and items[def_index].is_name("def") and cls.is_function(items, def_index):
            return def_index
        return None

    @staticmethod
    def is_function(items, def_index):
        """Whether what's at def_index starts a function definition rather than a statement lambda."""
        if def_index + 1 >= len(items):
            return False
        following = items[def_index + 1]
        # (the name of an operator function, or an infix function whose first argument is in parentheses)
        if following.kind == GROUP:
            return def_index + 2 < len(items) and not items[def_index + 2].is_op(*(LAMBDA_ARROWS + ARROWS))
        if following.kind == NAME and def_index + 2 < len(items) and items[def_index + 2].is_op(*(LAMBDA_ARROWS + ARROWS)):
            return False
        return following.kind != OP or following.text in ("-", "+", "~", "`") or def_index > 0 and items[def_index - 1].is_name("case")

    def function(self, items, def_index, children, scope, bind, decorators, where_children=()):
        modifiers = [item.text for item in items[:def_index]]
        i = def_index + 1
        if items[i].is_name("final") and i + 1 < len(items) and items[i + 1].kind != OP:
            i += 1
        # find the end of the header
        end = header_end(items, i, (":", "="))
        # (an = in a type parameter's default or a parameter's default is in brackets)
        if end is None:
            end = len(items)
        header = items[i:end]
        body = items[end + 1:]
        returns = None
        arrow = find_op(header, ARROWS)
        if arrow is not None:
            returns = header[arrow + 1:]
            header = header[:arrow]
        binding = None
        params = None  # tokens of the parameters
        type_params = None
        name = None
        prefix = []
        if header and header[-1].is_group("(") and len(header) > 1:
            rest = header[:-1]
            if rest[-1].is_group("[") and len(rest) > 1:
                type_params = rest[-1]
                rest = rest[:-1]
            if len(rest) == 1 and rest[0].kind in (NAME, CUSTOM_OP):
                name = rest[0]
            elif len(rest) == 1 and rest[0].is_group("(") and rest[0].items and all(item.kind != GROUP for item in rest[0].items):
                name = rest[0].items[0]
            elif len(rest) > 1 and rest[-1].kind == NAME and rest[-2].is_op("."):
                name = rest[-1]
                prefix = rest[:-1]
            if name is not None:
                params = header[-1].items
        elif "case" in modifiers and header:
            rest = header
            if rest[-1].is_group("[") and len(rest) > 1:
                type_params = rest[-1]
                rest = rest[:-1]
            if rest[-1].kind in (NAME, CUSTOM_OP):
                name = rest[-1]
                prefix = rest[:-1]
            elif rest[-1].is_group("(") and rest[-1].items:
                name = rest[-1].items[0]
            params = []
        type_scope = scope
        if name is None:
            # def <arg> `<name>` <arg>, or an operator
            name, params = self.infix_header(header)
            if name is None:
                # (such as while the definition is being typed)
                name = next((item for item in header if item.kind == NAME), None)
                if name is None:
                    return
                params = next((item.items for item in header if item.is_group("(")), [])
        if type_params is not None:
            type_scope = Scope("type params", scope, self.suite)
            self.type_params(type_params.items, type_scope)
        if name.kind in (NAME, CUSTOM_OP):
            if prefix:
                self.expr(prefix, scope)
                binding = Binding(name.text, DEF, name.line, name.col, scope, self.suite)
                self.use(name, BIND, scope, binding)
                self.assign_attribute(prefix[:-1], binding, scope)
            else:
                binding = self.bind(name, bind, DEF)
        else:
            binding = Binding(name.text, DEF, name.line, name.col, scope, self.suite)
        binding.decorators = tuple(decorators)
        binding.adds = "addpattern" in modifiers
        binding.is_async = "async" in modifiers
        binding.header_end = items[end - 1].end_position()
        for decorator in decorators:
            last = decorator[-1] if decorator else None
            if decorator and decorator[0].is_name("addpattern"):
                binding.adds = True
            elif last is not None and last.is_name("overload"):
                binding.is_overload = True
            elif last is not None and last.is_name("setter", "deleter", "getter") and len(decorator) == 3:
                binding.adds = binding.is_accessor = True
        inner = Scope("function", type_scope, self.suite)
        inner.owner = binding
        binding.inner = inner
        outer_suite = self.suite
        self.suite = inner.suite
        if returns:
            self.expr(returns, type_scope, types=True)
            binding.annotation = (returns, type_scope)
        if "case" in modifiers:
            self.function_cases(children, type_scope, binding)
        else:
            is_method = scope.kind == "class"
            binding.params = self.params(params, inner, type_scope, is_method=is_method, patterns="match" in modifiers or "addpattern" in modifiers)
            is_assignment = end < len(items) and items[end].is_op("=")
            if is_assignment and body and not body[-1].is_op(":"):
                binding.value = (body, inner)
            if body:
                self.statement(body, children, self.where_block(where_children, inner) if where_children else inner, inner)
            else:
                self.block(children, inner, inner)
                if is_assignment and children and not children[-1].children:
                    binding.value = (children[-1].items, inner)
        self.suite = outer_suite

    def infix_header(self, header):
        """Get the name and parameters of def <arg> `<name>` <arg> or def <arg> <op> <arg>."""
        ticks = [i for i, item in enumerate(header) if item.is_op("`")]
        if len(ticks) >= 2:
            start, end = ticks[0], ticks[1]
            name = header[end - 1] if end > start + 1 else None
        else:
            start = next((i for i, item in enumerate(header) if item.kind == CUSTOM_OP), None)
            if start is None:
                start = next((i for i, item in enumerate(header) if item.kind == OP and item.text not in (",", ":", "=", ".")), None)
            if start is None:
                return None, []
            end = start
            name = header[start]
        params = []
        for part in (header[:start], header[end + 1:]):
            # (an argument with a type annotation or a default is in parentheses)
            if len(part) == 1 and part[0].is_group("("):
                part = part[0].items
            if params and part:
                params.append(Token(OP, ",", part[0].line, part[0].col))
            params += part
        return name, params

    def function_cases(self, children, type_scope, binding):
        """Go through the body of a case def."""
        declared = []
        for child in children:
            items = child.items
            if not items or items[0].kind != NAME or len(items) < 2 or not items[1].is_group("("):
                if not items[0].kind == STRING:
                    self.statement(items, child.children, type_scope, type_scope)
                continue
            case_scope = Scope("function", type_scope, self.suite)
            case_scope.owner = binding
            outer_suite = self.suite
            self.suite = case_scope.suite
            is_method = type_scope.kind == "class" or type_scope.kind == "type params" and type_scope.parent.kind == "class"
            is_type = items[0].is_name("type")
            params = self.params(items[1].items, case_scope, type_scope, is_method=is_method, patterns=not is_type, declared=declared)
            if is_type:
                binding.signatures += 1
                for i, part in enumerate(self.positional_params(items[1].items)):
                    if i == len(declared):
                        declared.append([])
                    if len(part) > 2 and part[1].is_op(":"):
                        declared[i].append((part[2:find_op(part, ("=",)) or len(part)], type_scope))
                if binding.params is None:
                    binding.params = params
                if len(items) > 3 and items[2].is_op(*ARROWS):
                    self.expr(items[3:], type_scope, types=True)
                    if binding.annotation is None:
                        binding.annotation = (items[3:], type_scope)
            else:
                binding.case_params += tuple(params)
                end = find_op(items, (":", "="), 2)
                if end is None:
                    end = len(items)
                if items[end + 1:]:
                    self.statement(items[end + 1:], child.children, case_scope, case_scope)
                else:
                    self.block(child.children, case_scope, case_scope)
            self.suite = outer_suite

    def type_params(self, items, scope):
        for part in split_at(items, ","):
            while part and part[0].is_op("*", "**"):
                part = part[1:]
            if part and part[0].kind == NAME:
                self.bind(part[0], scope, TYPE_PARAM)
                self.expr([item for item in part[1:] if not item.is_op("=", ":", "<:", "<=")], scope, types=True)

    def params(self, items, scope, outer, is_method=False, patterns=False, bind_kind=PARAM, visible=True, declared=()):
        """Go through the parameters of a function, returning the Bindings of the ones that are just names, given the types that
        are declared for each position elsewhere (for a case def's cases)."""
        found = []
        positional = self.positional_params(items) if declared else []
        earlier = Scope("defaults", outer, self.suite)
        for i, part in enumerate(self.split_params(items)):
            stars = ""
            while part and part[0].is_op("*", "**", "/"):
                stars = part[0].text
                part = part[1:]
            part = skip_final(part)
            if not part:
                continue
            guard = []
            equals = find_op(part, ("=",))
            before = part if equals is None else part[:equals]
            default = [] if equals is None else part[equals + 1:]
            if equals is None:
                if_index = find_name(before, ("if",))
                if if_index is not None:
                    before, guard = before[:if_index], before[if_index + 1:]
            else:
                if_index = find_name(default, ("if",))
                if if_index is not None and find_name(default, ("else",), if_index) is None:
                    default, guard = default[:if_index], default[if_index + 1:]
            colon = find_op(before, (":",))
            bound = []
            if before and before[0].kind == NAME and (len(before) == 1 or colon == 1) and not before[0].is_name(*KEYWORDS):
                binding = self.bind(before[0], scope, bind_kind, visible=visible)
                binding.stars = stars
                if positional:
                    binding.declared = next((types for types, param in zip(declared, positional) if param[0] is before[0]), ())
                bound = [binding]
                if colon is not None:
                    self.expr(before[2:], outer, types=True)
                    binding.annotation = (before[2:], outer)
                elif bind_kind is PARAM and i == 0 and is_method:
                    binding.is_first_param = True
            elif before and before[0].is_name("_"):
                pass
            else:
                patterns = True
                bound = self.checking_pattern(before, scope, scope, kind=bind_kind, visible=visible)
                if positional:
                    for binding in bound:
                        if binding.pattern_class is None and binding.field_of is None:
                            binding.declared = next((types for types, param in zip(declared, positional) if param[0] is before[0]), ())
            found += bound
            if default:
                self.expr(default, earlier if patterns else outer)
                if len(bound) == 1:
                    bound[0].value = (default, earlier if patterns else outer)
            for binding in bound:
                earlier.bindings.setdefault(binding.name, []).append(binding)
            if guard:
                self.expr(guard, scope if bind_kind is PARAM else earlier)
        return found

    def positional_params(self, items):
        """The parameters in items that can be given by position (without the * parameter)."""
        found = []
        for part in self.split_params(items):
            if part and part[0].is_op("*", "**"):
                break
            if part and not part[0].is_op("/"):
                found.append(skip_final(part))
        return found

    def split_params(self, items):
        """Split parameters at commas (other than those in a guard's or default's lambda)."""
        parts = [[]]
        lambdas = 0
        for item in items:
            if item.is_name("lambda", "\u03bb"):
                lambdas += 1
            elif item.is_op(":") and lambdas:
                lambdas -= 1
            if item.is_op(",") and not lambdas:
                parts.append([])
            else:
                parts[-1].append(item)
        return parts

    def class_def(self, items, class_index, children, scope, bind, decorators, union=None):
        """Go through a class, data, or union statement."""
        kind = items[class_index].text
        i = class_index + 1
        if i + 1 < len(items) and items[i].is_name("final") and items[i + 1].kind == NAME:
            i += 1
        if i >= len(items) or items[i].kind != NAME:
            return
        name = items[i]
        is_case_data = class_index == 1 and items[0].is_name("case")
        binding = self.bind(name, bind, UNION if is_case_data else {"class": CLASS, "data": DATA, "union": UNION}[kind])
        binding.decorators = tuple(decorators)
        self.classes.append(binding)
        i += 1
        type_scope = scope
        if i < len(items) and items[i].is_group("["):
            type_scope = Scope("type params", scope, self.suite)
            self.type_params(items[i].items, type_scope)
            i += 1
        inner = Scope("class", type_scope, self.suite)
        inner.owner = binding
        binding.inner = inner
        bases = []
        if i < len(items) and items[i].is_group("("):
            if kind == "data":
                outer_suite = self.suite
                self.suite = inner.suite
                binding.params = self.params(items[i].items, inner, type_scope, patterns=class_index == 1, bind_kind=FIELD, visible=False)
                binding.has_patterns = items[0].is_name("match") or any(
                    len(part) > 1 and not part[1].is_op(":", "=") or part[0].kind != NAME
                    for part in (skip_final(part[1:] if part[0].is_op("*") else part) for part in self.split_params(items[i].items) if part) if part
                )
                self.suite = outer_suite
                fields = binding.params
                if binding.has_patterns:
                    # (everything that its patterns bind is a field)
                    fields = [
                        use.info for line in range(items[i].line, items[i].end_position()[0] + 1) for use in self.uses.get(line, ())
                        if use.kind == BIND and use.info.kind == FIELD and use.info.scope is inner
                    ]
                for field in fields:
                    inner.bindings.setdefault(field.name, []).insert(0, field)
            else:
                self.arguments(items[i], [name], type_scope)
                bases = [(part, type_scope) for part in split_at(items[i].items, ",") if part and find_op(part, ("=",)) is None]
            i += 1
        end = header_end(items, i)
        if end is None:
            end = len(items)
        if i < end and items[i].is_name("from"):
            self.expr(items[i + 1:end], type_scope)
            bases += [(part, type_scope) for part in split_at(items[i + 1:end], ",") if part]
        if union is not None:
            bases.insert(0, union)
        binding.bases = tuple(bases)
        body = items[end + 1:]
        if kind == "union" or is_case_data:
            # the variants are bound beside the union, and the with: block is its body
            variants_scope = type_scope
            variant_decorators = []
            for child in children:
                child_items = child.items
                if child_items[0].is_op("@"):
                    self.expr(child_items[1:], scope)
                    variant_decorators.append(child_items[1:])
                    continue
                variant_index = 1 if child_items[0].is_name("match") else 0
                if variant_index < len(child_items) and child_items[variant_index].is_name("data", "class", "union"):
                    self.class_def(child_items, variant_index, child.children, variants_scope, bind, variant_decorators, union=binding)
                elif child_items[0].is_name("with"):
                    self.class_body(child_items[2:], child.children, inner)
                elif is_case_data:
                    self.class_body(child_items, child.children, inner)
                variant_decorators = []
        else:
            self.class_body(body, children, inner)

    def class_body(self, items, children, inner):
        outer_suite = self.suite
        self.suite = inner.suite
        if items:
            self.statement(items, children, inner, inner)
        else:
            self.block(children, inner, inner)
        self.suite = outer_suite

    def assign_attribute(self, base, binding, scope):
        """Record that self.<binding.name> is assigned to in a method, or <class>.<binding.name> anywhere."""
        if len(base) != 1 or base[0].kind != NAME:
            return
        found = self.lookup(base[0].text, scope)
        if not found:
            return
        owner = None
        if found[0].kind in CLASS_KINDS:
            owner = found[0]
        elif found[0].is_first_param:
            owner = enclosing_class(found[0].scope)
            binding.function = found[0].scope.owner.name
        if owner is not None:
            binding.scope = owner.inner
            owner.inner.bindings.setdefault("." + binding.name, []).append(binding)

    # ------------------------------------------------------------------ patterns

    def pattern(self, items, bind, scope, guard=False, kind=VARIABLE, visible=True):
        """Go through a pattern (or the target of an assignment), returning the Bindings of the names it binds that are what's
        matched, or the item of it that their index says."""
        outer_start = self.pattern_start
        if outer_start is None and items:
            self.pattern_start = (items[0].line, items[0].col)
        found = self.pattern_parts(split_at(items, ","), bind, scope, guard, kind, visible)
        self.pattern_start = outer_start
        return found

    def pattern_parts(self, parts, bind, scope, guard, kind, visible):
        whole = []
        starred = False
        for i, part in enumerate(parts):
            guard_items = []
            if guard:
                if_index = find_name(part, ("if",))
                if if_index is not None:
                    part, guard_items = part[:if_index], part[if_index + 1:]
            bound = self.pattern_part(part, bind, scope, kind, visible)
            starred = starred or bool(part) and part[0].is_op("*")
            if not starred:
                if len(parts) > 1:
                    for binding in bound:
                        binding.index = (i,) + binding.index
                whole += bound
            self.expr(guard_items, scope)
        return whole

    def checking_pattern(self, *args, **kwargs):
        """Go through a pattern that isn't what's on the left of an = (so that attributes in it are values to check for)."""
        was_checking, self.is_checking = self.is_checking, True
        found = self.pattern(*args, **kwargs)
        self.is_checking = was_checking
        return found

    def pattern_part(self, items, bind, scope, kind, visible):
        """Go through a pattern without any commas (outside of brackets)."""
        whole = []
        parts_of_split = find_op(items, ("+", "::", "`")) is not None
        i = 0
        size = len(items)
        last_class = None
        viewed = None  # how much of whole there was before a view pattern (which matches with the result of a function)
        while i < size:
            item = items[i]
            if viewed is not None and item.is_name("and", "or"):
                del whole[viewed:]
                viewed = None
            # <function> -> <pattern>
            arrow = None
            for j in range(i, size):
                if items[j].is_op(*ARROWS):
                    arrow = j
                    break
                if items[j].is_op("|", "+", "::") or items[j].is_name("and", "or", "as"):
                    break
            if arrow is not None and arrow > i:
                self.expr(items[i:arrow], scope)
                i = arrow + 1
                last_class = None
                viewed = len(whole)
                continue
            if item.kind == OP:
                if item.text in ("==", "\u2261") or item.text == "`":
                    # an equality check or infix check, which goes on until the next part of the pattern
                    start = i + 1
                    if item.text == "`":
                        start = next((j + 1 for j in range(i + 1, size) if items[j].is_op("`")), size)
                        self.expr(items[i + 1:start - 1], scope)
                    end = start
                    while end < size and not (items[end].is_name("and", "or", "as", "if") or items[end].is_op("|", "`")):
                        end += 1
                    self.expr(items[start:end], scope)
                    if item.text == "`" and whole and start - 2 > i > 0 and items[start - 2].is_name("isinstance") and items[i - 1].kind == NAME:
                        whole[-1].pattern_class = (items[start:end], scope)
                    i = max(end, i + 1)
                    continue
                if item.text == "." and i + 1 < size and items[i + 1].kind == NAME:
                    # .attr=<pattern>
                    i += 1
                    continue
                i += 1
                continue
            if item.kind == CUSTOM_OP:
                self.use(item, REF, scope)
                end = i + 1
                while end < size and not (items[end].is_name("and", "or", "as", "if") or items[end].is_op("|", "`")):
                    end += 1
                self.expr(items[i + 1:end], scope)
                i = end
                continue
            if item.kind == NAME and not item.escaped:
                if item.text == "as":
                    if i + 1 < size and items[i + 1].kind == NAME:
                        i += 1
                        if items[i].text != "_":
                            binding = self.bind(items[i], bind, kind, visible=visible)
                            binding.pattern_class = last_class
                            whole.append(binding)
                    i += 1
                    continue
                if item.text == "not":
                    end = i + 1
                    while end < size and not items[end].is_name("and", "or", "as", "if"):
                        end += 1
                    self.not_pattern(items[i + 1:end], bind, scope)
                    i = end
                    continue
                if item.text == "is":
                    end = i + 1
                    while end < size and not items[end].is_name("and", "or", "as", "if"):
                        end += 1
                    self.expr(items[i + 1:end], scope)
                    i = end
                    continue
                if item.text == "if":
                    self.expr(items[i + 1:], scope)
                    break
                if item.text in ("data", "class", "final") and i + 1 < size and items[i + 1].kind == NAME:
                    i += 1
                    continue
                if item.text in KEYWORDS:
                    i += 1
                    continue
            # what's next is a name, literal, or bracket, and any attributes, calls, and subscripts of it
            end = i + 1
            while end < size:
                following = items[end]
                if following.is_op(".") and end + 1 < size and items[end + 1].kind == NAME:
                    end += 2
                elif following.is_group("(", "[") and is_value_end(items[end - 1]) and item.kind != STRING:
                    end += 1
                else:
                    break
            last_class = None
            if end == i + 1:
                if item.kind == NAME and i + 1 < size and items[i + 1].is_group("{"):
                    pass  # (the letters before a set pattern)
                elif item.kind == NAME:
                    if item.text == "_":
                        self.use(item, REF, scope)
                    else:
                        binding = self.bind(item, bind, kind, visible=visible)
                        if not parts_of_split or find_op(items, ("`",)) is not None:
                            whole.append(binding)
                elif item.kind == GROUP:
                    bound = self.pattern_group(item, bind, scope, kind, visible)
                    # (in [a, b] + rest, a is still the first item)
                    if not parts_of_split or not i or find_op(items, ("`",)) is not None:
                        whole += bound
            elif items[end - 1].is_group("("):
                # <class>(<patterns>)
                self.expr(items[i:end - 1], scope)
                last_class = (items[i:end - 1], scope)
                bound = self.class_pattern(items[end - 1], items[i:end - 1], bind, scope, kind, visible)
                if len(bound) == 1 and end - 1 == i + 1 and item.kind == NAME:
                    # (such as the n in int(n))
                    if item.text in BUILTIN_TYPE_PATTERNS:
                        for binding in bound:
                            binding.field_of = None
                            binding.pattern_class = last_class
                        whole += bound
            elif items[end - 1].kind == NAME and items[end - 2].is_op("."):
                # <object>.<attribute>
                self.expr(items[i:end - 1], scope)
                attribute = items[end - 1]
                if item.kind == NAME:
                    base = items[i:end - 2]
                    binding = Binding(attribute.text, VARIABLE, attribute.line, attribute.col, scope, self.suite)
                    use = self.use(attribute, ATTR, scope, base)
                    if len(base) == 1 and not self.is_checking and self.is_owner(base[0].text, scope):
                        use.kind = BIND
                        use.info = binding
                        self.assign_attribute(base, binding, scope)
                        whole.append(binding)
                else:
                    self.use(attribute, ATTR, scope, items[i:end - 2])
            else:
                # <object>[<index>]
                self.expr(items[i:end], scope)
            i = end
        if viewed is not None:
            del whole[viewed:]
        return whole

    def not_pattern(self, items, bind, scope):
        """Go through what comes after the not in a not pattern, whose names stay inside of it."""
        inner = Scope("function", scope, self.suite)
        for item in flatten(items):
            # (other than the ones that the pattern that it's in has already bound)
            if item.kind == NAME and any(binding.position() >= self.pattern_start for binding in bind.bindings.get(item.text, ())):
                inner.outer_names[item.text] = bind
        self.pattern_part(items, inner, inner, VARIABLE, True)

    def is_owner(self, name, scope):
        """Whether name is a class, or the self of a method."""
        found = self.lookup(name, scope)
        return bool(found) and (found[0].kind in CLASS_KINDS or found[0].is_first_param and enclosing_class(found[0].scope) is not None)

    def pattern_group(self, group, bind, scope, kind, visible):
        """Go through a pattern in brackets."""
        if group.text == "{":
            for part in split_at(group.items, ","):
                colon = find_op(part, (":",))
                if colon is not None:
                    key = part[:colon]
                    self.expr(key[1:] if key and key[0].is_op("==") else key, scope)
                    self.pattern_part(part[colon + 1:], bind, scope, kind, visible)
                else:
                    self.pattern_part(part, bind, scope, kind, visible)
        elif group.text == "(" and len(group.items) == 1 and group.items[0].kind == CUSTOM_OP:
            # (<op>) = ...
            return [self.bind(group.items[0], bind, kind, visible=visible)]
        elif group.text == "(" and any(len(part) > 1 and part[0].kind == NAME and part[1].is_op("=") for part in split_at(group.items, ",")):
            self.class_pattern(group, None, bind, scope, kind, visible)
        elif group.text in "([":
            bound = self.pattern(group.items, bind, scope, kind=kind, visible=visible)
            if group.text == "[" and find_op(group.items, (",",)) is None:
                for binding in bound:
                    binding.index = (0,) + binding.index
            return bound
        else:
            self.expr([group], scope)
        return []

    def class_pattern(self, group, callee, bind, scope, kind, visible):
        """Go through the arguments of a class pattern."""
        bound = []
        for i, part in enumerate(split_at(group.items, ",")):
            field = i
            if part and part[0].is_op(".") and len(part) > 1:
                part = part[1:]
            if len(part) > 1 and part[0].kind == NAME and part[1].is_op("="):
                field = part[0].text
                self.use(part[0], KEYWORD_ARG, scope, callee).in_pattern = True
                if len(part) == 2:
                    # (name=) is short for (name=name)
                    bound_part = [self.bind(part[0], bind, kind, visible=visible)]
                else:
                    bound_part = self.pattern_part(part[2:], bind, scope, kind, visible)
            else:
                bound_part = self.pattern_part(part, bind, scope, kind, visible)
                bound += bound_part
            if callee is not None:
                for binding in bound_part:
                    if binding.field_of is None:
                        binding.field_of = (callee, scope, field)
        return bound

    # ------------------------------------------------------------------ expressions

    def expr(self, items, scope, types=False, piped=None):
        """Go through an expression (or several, separated by commas), looking names up in scope. In types, -> isn't a lambda. If the
        first one is a section that starts with an attribute, like (.x += 1), piped is what's piped into it (if anything is)."""
        start = 0
        size = len(items)
        while start < size:
            end = start
            in_target = False
            lambdas = 0
            while end < size:
                item = items[end]
                if item.kind == NAME and not item.escaped:
                    if item.text == "for" and not (end and items[end - 1].is_op(".")):
                        in_target = True
                    elif item.text == "in":
                        in_target = False
                    elif item.text in ("lambda", "\u03bb"):
                        lambdas += 1
                    elif item.text == "def":
                        # (a statement lambda goes on to the end of whatever it's in)
                        end = size
                        break
                elif item.kind == OP:
                    if item.text == ":" and lambdas:
                        lambdas -= 1
                    elif item.text in (",", ";") and not in_target and not lambdas:
                        break
                end += 1
            if end > start:
                self.expr_part(items[start:end], scope, types, piped if start == 0 else None)
            start = end + 1

    def expr_part(self, items, scope, types=False, piped=None):
        """Go through an expression without any commas (outside of brackets)."""
        for_index = find_name(items, ("for",))
        if for_index is not None:
            return self.comprehension(items, for_index, scope, types)
        size = len(items)
        # <expression> if <condition> else <expression>, and <condition> and <expression>, where the condition can say what's what
        condition_index = find_name(items, ("if", "and"))
        if condition_index and not any(item.is_name("def", "lambda", "\u03bb") or self.is_arrow(item, types) for item in items[:condition_index]):
            outer_suite = self.suite
            if items[condition_index].text == "and":
                self.expr_part(items[:condition_index], scope, types, piped)
                self.suite = Suite(outer_suite, narrowed=narrowing(items[:condition_index], scope))
                self.expr_part(items[condition_index + 1:], scope, types)
            else:
                else_index = find_name(items, ("else",), condition_index)
                condition = items[condition_index + 1:else_index]
                self.suite = Suite(outer_suite, narrowed=narrowing(condition, scope))
                self.expr_part(items[:condition_index], scope, types, piped)
                self.suite = outer_suite
                self.expr_part(condition, scope)
                if else_index is not None:
                    self.expr_part(items[else_index + 1:], scope, types)
            self.suite = outer_suite
            return
        i = 0
        atom_start = None  # where the value that i is part of starts
        while i < size:
            item = items[i]
            following = items[i + 1] if i + 1 < size else None
            if item.kind == NAME:
                is_section = item.text == "matches" and following is not None and not item.escaped and is_matches_section(items, i)
                after_dot = i and items[i - 1].is_op(".") and not is_section
                if after_dot:
                    base = items[atom_start:i - 1] if atom_start is not None and atom_start < i - 1 else None
                    if base and base[-1].is_op("?"):
                        base = base[:-1]
                    # <base> |> .<attribute>, or <base> |> (.<attribute> <op>= <value>)
                    dot = i - 1 if base is None else atom_start
                    if items[dot].is_op("."):
                        if dot > 1 and items[dot - 1].is_op("|>", "|?>"):
                            base = items[:dot - 1 if base is None else i - 1]
                        elif dot == 0 and piped:
                            base = piped if base is None else piped + [Token(OP, "|>", item.line, item.col)] + base
                    self.use(item, ATTR, scope, base)
                    if atom_start is None or atom_start >= i - 1:
                        atom_start = i - 1
                    i += 1
                    continue
                if not item.escaped:
                    if item.text in ("lambda", "\u03bb"):
                        colon = header_end(items, i + 1)
                        if colon is None:
                            colon = size
                        return self.lambda_body(items[i + 1:colon], items[colon + 1:], scope, types)
                    if item.text == "def" or item.text in DEF_MODIFIERS and self.is_lambda_modifier(items, i):
                        patterns = False
                        while not items[i].is_name("def"):
                            patterns = patterns or items[i].is_name("match")
                            i += 1
                        return self.def_lambda(items[i + 1:], scope, patterns)
                    if item.text == "type" and following is not None and self.is_type_expr(items, i):
                        end = i + 1
                        while end < size and not items[end].is_name("if", "else", "and", "or", "in", "is"):
                            end += 1
                        self.expr(items[i + 1:end], scope, types=True)
                        i = end
                        atom_start = None
                        continue
                    if is_section or item.text == "matches" and i and is_value_end(items[i - 1] if not items[i - 1].is_name("not") or i < 2 else items[i - 2]) and following is not None:
                        end = i + 1
                        while end < size and not items[end].is_name("if", "else", "and", "or"):
                            end += 1
                        pattern_scope = Scope("function", scope, self.suite)
                        self.pattern(items[i + 1:end], pattern_scope, pattern_scope)
                        i = end
                        atom_start = None
                        continue
                    if item.text in KEYWORDS or item.text == "then" and find_name(items[:i], ("if",)) is not None:
                        atom_start = None
                        i += 1
                        continue
                if self.is_arrow(following, types):
                    return self.lambda_body([item], items[i + 2:], scope, types)
                if following is not None and following.is_group("{") and following.line == item.line and following.col == item.col + len(item.text):
                    # (the letters before a set or dict literal, as in s{1, 2})
                    i += 1
                    continue
                atom_start = i
                if following is not None and following.is_op(":="):
                    binding = self.bind(item, scope.binder())
                    binding.value = (items[i + 2:], scope)
                else:
                    self.use(item, REF, scope)
            elif item.kind == GROUP:
                is_trailer = i and is_value_end(items[i - 1])
                if item.text == "(" and self.is_arrow(following, types) and not (is_trailer and not items[i - 1].is_op("?", "$")):
                    return self.lambda_body(item.items, items[i + 2:], scope, types)
                if is_trailer and item.text == "(":
                    callee = items[atom_start:i] if atom_start is not None else None
                    self.arguments(item, callee, scope)
                elif item.text == "(" and i > 1 and items[i - 1].is_op("|>", "|?>") and item.items and item.items[0].is_op("."):
                    self.expr(item.items, scope, types, piped=items[:i - 1])
                elif item.text == "(":
                    self.arguments(item, None, scope, types)
                else:
                    # (a : at the start of a subscript is a slice's, not a :type's)
                    inside = item.items[1:] if is_trailer and item.text == "[" and item.items and item.items[0].is_op(":") else item.items
                    # (the strings in Literal["a"] aren't types)
                    self.expr(inside, scope, types and item.text not in ("f", "{f") and not (is_trailer and items[i - 1].is_name("Literal")))
                if not is_trailer:
                    # (.[0] is a section)
                    atom_start = i - 1 if i and items[i - 1].is_op(".") else i
            elif item.kind == CUSTOM_OP:
                self.use(item, REF, scope)
                atom_start = None
            elif item.kind == STRING:
                atom_start = i
                if types:
                    self.string_type(item, scope)
            elif item.kind == NUMBER:
                atom_start = i
            elif item.is_op("`"):
                end = next((j for j in range(i + 1, size) if items[j].is_op("`")), size)
                self.expr(items[i + 1:end], scope)
                atom_start = None
                i = end
            elif self.is_arrow(item, types):
                # an implicit lambda, whose parameter is _
                return self.lambda_body([Token(NAME, "_", item.line, item.col)], items[i + 1:], scope, types, implicit=True)
            elif item.text not in (".", "$", "?"):
                atom_start = None
            i += 1

    @staticmethod
    def is_arrow(item, types):
        return item is not None and item.kind == OP and (item.text in LAMBDA_ARROWS or not types and item.text in ARROWS)

    @staticmethod
    def is_lambda_modifier(items, i):
        while i < len(items) and items[i].is_name(*DEF_MODIFIERS):
            i += 1
        return i < len(items) and items[i].is_name("def")

    @staticmethod
    def is_type_expr(items, i):
        """Whether the type at i is the start of a type expression (such as type int?) rather than a name."""
        following = items[i + 1]
        if following.kind == NAME:
            return following.escaped or following.text not in KEYWORDS or following.text == "None"
        if following.kind == GROUP and i and items[i - 1].is_op(":") and (i == 1 or items[i - 2].is_op("=", ",") or items[i - 2].is_name("return")):
            # (as opposed to the : of a dictionary, a slice, or a lambda)
            return True
        if following.is_group("("):
            return any(item.is_op(";") for item in following.items) or i + 2 < len(items) and items[i + 2].is_op(*(ARROWS + ("?",)))
        return following.kind == STRING

    def string_type(self, item, scope):
        """Go through a type that's in a string."""
        m = re.match(r"(['\"])([\w.\[\], |]+)\1\Z", item.text, re.U)
        if m:
            reader = Reader(m.group(2))
            tokens = reader.read_items(None)
            offset_tokens(tokens, item.line, item.col + 1)
            self.expr(tokens, scope, types=True)

    def arguments(self, group, callee, scope, types=False):
        """Go through the arguments of a call (or, if callee is None, what's in parentheses)."""
        items = group.items
        start = 0
        size = len(items)
        while start < size:
            if start + 1 < size and items[start].kind == NAME and items[start + 1].is_op("=") and (start == 0 or items[start - 1].is_op(",")):
                self.use(items[start], KEYWORD_ARG, scope, callee)
                if start + 2 >= size or items[start + 2].is_op(","):
                    # (name=) is short for (name=name)
                    self.use(items[start], REF, scope)
                start += 2
                continue
            # find the start of the next keyword argument
            end = start
            lambdas = 0
            while end < size:
                if items[end].is_name("def"):
                    end = size
                    break
                if items[end].is_name("lambda", "\u03bb"):
                    lambdas += 1
                elif items[end].is_op(":") and lambdas:
                    lambdas -= 1
                if (
                    items[end].is_op(",") and not lambdas and end + 2 < size + 1 and end + 1 < size and items[end + 1].kind == NAME
                    and end + 2 < size and items[end + 2].is_op("=")
                ):
                    break
                end += 1
            # (the type of a field of an anonymous namedtuple)
            if callee is None and not types and end - start > 2 and items[start].kind == NAME and items[start + 1].is_op(":") and find_op(items[start:end], ("=",)) is not None:
                equals = find_op(items, ("=",), start)
                self.use(items[start], KEYWORD_ARG, scope, None)
                self.expr(items[start + 2:equals], scope, types=True)
                self.expr(items[equals + 1:end], scope)
            else:
                self.expr(items[start:end], scope, types)
            start = end + 1

    def comprehension(self, items, for_index, scope, types=False):
        """Go through a comprehension, whose first for is at for_index."""
        inner = Scope("comprehension", scope, self.suite)
        outer_suite = self.suite
        self.suite = inner.suite
        element = items[:for_index]
        while element and element[-1].is_name("async", "match"):
            element = element[:-1]
        i = for_index
        size = len(items)
        first = True
        while i < size:
            item = items[i]
            if item.is_name("for"):
                in_index = find_name(items, ("in",), i)
                if in_index is None:
                    in_index = size
                bound = self.pattern(items[i + 1:in_index], inner, inner)
                end = in_index + 1
                while end < size and not items[end].is_name("for", "if", "async"):
                    end += 1
                if end < size and items[end - 1].is_name("match"):
                    end -= 1
                self.expr(items[in_index + 1:end], scope if first else inner)
                for binding in bound:
                    binding.value = (items[in_index + 1:end], scope if first else inner)
                    binding.iterates = True
                first = False
            elif item.is_name("if"):
                end = i + 1
                while end < size and not items[end].is_name("for", "if", "async"):
                    end += 1
                if end < size and items[end - 1].is_name("match"):
                    end -= 1
                self.expr(items[i + 1:end], inner)
            else:
                end = i + 1
            i = end
        if element:
            self.expr(element, inner, types)
        self.suite = outer_suite

    def lambda_body(self, params, body, scope, types=False, implicit=False):
        inner = Scope("function", scope, self.suite)
        outer_suite = self.suite
        self.suite = inner.suite
        if implicit:
            binding = Binding("_", PARAM, params[0].line, params[0].col, inner, self.suite)
            inner.bindings["_"] = [binding]
        elif len(params) == 1 and params[0].is_group("("):
            self.params(params[0].items, inner, scope)
        else:
            self.params(params, inner, scope)
        self.expr(body, inner, types)
        self.suite = outer_suite

    def def_lambda(self, items, scope, patterns=False):
        """Go through what's after the def of a statement lambda."""
        arrow = find_op(items, LAMBDA_ARROWS)
        returns = []
        if arrow is None:
            arrow = find_op(items, ARROWS)
        else:
            type_arrow = find_op(items[:arrow], ARROWS)
            if type_arrow is not None:
                returns = items[type_arrow + 1:arrow]
                items = items[:type_arrow] + items[arrow:]
                arrow = type_arrow
        if arrow is None:
            arrow = len(items)
        params, body = items[:arrow], items[arrow + 1:]
        inner = Scope("function", scope, self.suite)
        outer_suite = self.suite
        self.suite = inner.suite
        if not params:
            line, col = (body[0].line, body[0].col) if body else (0, 0)
            inner.bindings["_"] = [Binding("_", PARAM, line, col, inner, self.suite)]
        elif len(params) == 1 and params[0].is_group("("):
            self.params(params[0].items, inner, scope, patterns=patterns)
        else:
            self.params(params, inner, scope, patterns=patterns)
        self.expr(returns, scope, types=True)
        for statement in split_at(body, ";"):
            self.statement(statement, [], inner, inner)
        self.suite = outer_suite

    # ------------------------------------------------------------------ lookup

    def members(self):
        """All of the attributes of the classes in the file, as name -> [Binding] (with one for each class that has it)."""
        if self.class_members is None:
            self.class_members = {}
            for owner in self.classes:
                for name, bindings in owner.inner.bindings.items():
                    # (attributes that are only assigned to are recorded with a dot before their names)
                    if not name.startswith(".") or name[1:] not in owner.inner.bindings:
                        self.class_members.setdefault(name.lstrip("."), []).append(bindings[0])
        return self.class_members

    def lookup(self, name, scope):
        """Find all of the Bindings of name in the innermost scope that has any."""
        return self.lookup_from(name, scope) or self.lookup_from(name, scope, in_classes=True)

    @staticmethod
    def lookup_from(name, scope, in_classes=False):
        from_function = False
        while scope is not None:
            if name in scope.outer_names:
                scope = scope.outer_names[name]
                continue
            if name in scope.bindings and (in_classes or not (scope.kind == "class" and from_function)):
                return scope.bindings[name]
            if scope.kind in ("function", "class"):
                from_function = True
            scope = scope.parent
        return []

    def definitions(self, use):
        """Find the Bindings that a use of a variable (a REF or BIND) can refer to."""
        if use.kind == BIND:
            binding = use.info
            found = binding.scope.bindings.get(binding.name, [])
            if binding.kind == DEF and binding in found and not binding.is_accessor and any(other.adds for other in found):
                return added_definitions(found, binding)
            return [binding]
        return self.find(use.name, use.scope, (use.line, use.col), use.suite)

    def find(self, name, scope, position=None, suite=None):
        """Find the Bindings of name that can reach a position (or, if None, the end) of scope."""
        found = self.lookup(name, scope)
        if len(found) <= 1:
            return found
        # (code in a function runs after everything in the scopes outside of it)
        binding_scope = found[0].scope
        same = scope
        while same is not None and same is not binding_scope and same.kind in ("comprehension", "where", "type params", "defaults"):
            if same.kind == "comprehension":
                suite = same.def_suite
            same = same.parent
        if same is not binding_scope:
            position = None
            inner = scope
            while inner is not None and inner.parent is not binding_scope:
                inner = inner.parent
            suite = inner.def_suite if inner is not None else None
        return reaching(found, position, suite)


BUILTIN_TYPE_PATTERNS = frozenset(("int", "float", "str", "bytes", "bool", "list", "tuple", "dict", "set", "frozenset", "bytearray", "complex"))


def narrowing(condition, scope):
    """What classes a condition says that variables are instances of when it's true, as name -> (items, scope)."""
    found = {}
    if find_name(condition, ("or", "not", "if")) is not None:
        return found
    parts = [[]]
    for item in condition:
        if item.is_name("and"):
            parts.append([])
        else:
            parts[-1].append(item)
    for part in parts:
        if len(part) == 1 and part[0].is_group("("):
            found.update(narrowing(part[0].items, scope))
            continue
        variable, cls = None, None
        if len(part) > 4 and part[1].is_op("`") and part[2].is_name("isinstance") and part[3].is_op("`"):
            # x `isinstance` Class
            variable, cls = part[0], part[4:]
        elif len(part) == 2 and part[0].is_name("isinstance") and part[1].is_group("("):
            # isinstance(x, Class)
            args = split_at(part[1].items, ",")
            if len(args) == 2 and len(args[0]) >= 1:
                variable, cls = args[0][0], args[1]
                if len(args[0]) > 1 and not args[0][1].is_op(":="):
                    variable = None
        elif len(part) > 3 and part[1].is_name("matches") and part[-1].is_group("("):
            # x matches Class(...)
            variable, cls = part[0], part[2:-1]
        if variable is not None and variable.is_group("(") and len(variable.items) > 1 and variable.items[1].is_op(":="):
            variable = variable.items[0]
        if variable is not None and variable.kind == NAME:
            found[variable.text] = (cls, scope)
    return found


def last_line(statement):
    """The last line that a statement, or anything under it, is on."""
    while statement.children:
        statement = statement.children[-1]
    line, col = max(item.end_position() for item in statement.items)
    return line - 1 if col == 0 else line


def is_import_statement(items):
    return items[0].is_name("import", "from") and any(item.is_name("import") for item in items)


def last_position(items):
    """The position of the last thing in items."""
    while items and items[-1].items:
        items = items[-1].items
    return (items[-1].line, items[-1].col) if items else (0, 0)


def offset_tokens(tokens, line, col):
    """Move tokens on their first line to line and col."""
    for token in tokens:
        token.line += line
        token.col += col
        if token.end is not None:
            token.end = (token.end[0] + line, token.end[1] + col)
        if token.items:
            offset_tokens(token.items, line, col)


def enclosing_class(scope):
    """The Binding of the class that the function whose scope this is is a method of, if it is one."""
    if scope.kind != "function":
        return None
    scope = scope.parent
    if scope is not None and scope.kind == "type params":
        scope = scope.parent
    return scope.owner if scope is not None and scope.kind == "class" else None


def added_definitions(found, last):
    """All of the definitions of a function that addpattern defs add cases to, up to last and any after it that add to it."""
    index = found.index(last)
    start = index
    while start > 0 and found[start].adds:
        start -= 1
    end = index + 1
    while end < len(found) and found[end].adds:
        end += 1
    return [binding for binding in found[start:end] if not binding.is_accessor]


def reaching(found, position=None, suite=None):
    """The Bindings of a name that the value it has at position could be from."""
    found = sorted(found, key=lambda binding: binding.position())
    if position is not None:
        before = [binding for binding in found if binding.bound_at < position]
        if before:
            found = before
        else:
            # (such as in a loop, or in what a where: block is for)
            position = None
    chain = suite.chain() if suite is not None else []
    result = []
    for binding in reversed(found):
        if binding.is_accessor:
            continue
        # skip what's in another branch of the same statement
        skip = False
        for binding_suite in binding.suite.chain():
            if binding_suite in chain:
                break
            if binding_suite.group is not None and any(binding_suite.group is other.group for other in chain):
                skip = True
                break
        if skip:
            continue
        result.append(binding)
        if binding.adds:
            continue
        if binding.is_overload:
            continue
        # is it always run before what comes after it?
        root = chain if chain else binding.scope.suite.chain()
        if binding.suite in root or binding.suite is binding.scope.suite:
            break
    if not result:
        result = found[-1:]
    if any(not binding.is_overload for binding in result):
        result = [binding for binding in result if not binding.is_overload]
    result.reverse()
    return result

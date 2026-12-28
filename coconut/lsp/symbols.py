#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Document symbols (from the compiled AST) and a lightweight workspace symbol index.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import ast
import os
import re

from coconut.lsp.scopes import Reader, is_import_statement, last_line
from coconut.lsp.uris import source_encoding

# LSP SymbolKind values
KIND_FILE = 1
KIND_MODULE = 2
KIND_CLASS = 5
KIND_METHOD = 6
KIND_PROPERTY = 7
KIND_FUNCTION = 12
KIND_VARIABLE = 13
KIND_CONSTANT = 14
KIND_STRUCT = 23
KIND_OPERATOR = 25

COCONUT_EXTENSIONS = (".coco", ".coc", ".coconut")
NOTEBOOK_EXTENSION = ".ipynb"

# what the base class of a union is called in compiled code before its name (and of a case data, which older
#  versions of Coconut compiled differently)
UNION_BASE_PREFIXES = ("_coconut_union_", "_coconut_case_data_")

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", "__coconut_cache__", ".mypy_cache",
    ".pytest_cache", ".tox", ".nox", ".venv", "venv", "env", ".env", "build", "dist", "site-packages",
    ".eggs", ".idea", ".vscode",
}


def _range(line, start, end_line=None, end=None):
    return {
        "start": {"line": line, "character": start},
        "end": {"line": line if end_line is None else end_line, "character": start if end is None else end},
    }


def only_definitions(body):
    """Get the statements in the body of something in compiled code that document_symbols looks at, without everything else in them (so
    that keeping them doesn't take much memory)."""
    found = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node.args = node.returns = None
            node.decorator_list = []
        elif isinstance(node, ast.ClassDef):
            # (a data type's body starts with _coconut_is_data = True, which a class with a data type in it doesn't)
            node.is_data = any(
                isinstance(stmt, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "_coconut_is_data" for target in stmt.targets)
                for stmt in node.body[:6]
            )
            node.keywords = node.decorator_list = []
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            node.value = node.annotation = None
        elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)):
            node.test = node.items = node.target = node.iter = None
            for handler in getattr(node, "handlers", []) or []:
                handler.body = only_definitions(handler.body)
        else:
            continue
        for field in ("body", "orelse", "finalbody"):
            if getattr(node, field, None):
                setattr(node, field, only_definitions(getattr(node, field)))
        found.append(node)
    return found


def document_symbols(doc, line_mapper=None, reader=None, cell_of=None):
    """Build hierarchical LSP DocumentSymbols for a CompiledDocument.

    line_mapper optionally maps a source line of the compiled document to the current document, which reader is a Reader for. If it's
    the cells of a notebook, cell_of says which one a line of it is in, since each one has its own symbols."""
    # (what doesn't depend on the current document is kept, since it's asked for after every change to it)
    if doc.definitions is None:
        try:
            doc.definitions = only_definitions(ast.parse(doc.compiled).body)
        except SyntaxError:
            doc.definitions = []
    mapper = line_mapper or (lambda line: line)

    def src_of(lineno):
        idx = lineno - 1
        if 0 <= idx < len(doc.line_map):
            return doc.line_map[idx]
        return None

    def last_src_line(node):
        end = getattr(node, "end_lineno", None) or node.lineno
        for ln in range(end, node.lineno - 1, -1):
            src = src_of(ln)
            if src is not None:
                return src
        return src_of(node.lineno)

    def make(name, kind, node, parent_src):
        src = src_of(node.lineno)
        if src is None or name.startswith("_coconut"):
            return None
        # skip compiler-generated names that don't appear in the source
        # (e.g. a data class's generated methods); allow adjacent lines for defs, since Coconut
        # sometimes attributes a def to the line before it
        located = doc.locate_name(src, name, neighbors=kind in (KIND_FUNCTION, KIND_METHOD, KIND_CLASS, KIND_STRUCT))
        if located is None:
            return None
        src, col = located
        if parent_src is not None and src == parent_src and kind in (KIND_METHOD, KIND_FUNCTION):
            return None
        cur = mapper(src)
        if cur is None:
            return None
        src_line = doc.source_line(src)
        end_src = last_src_line(node)
        end_cur = mapper(end_src) if end_src is not None else None
        if end_cur is None or end_cur < cur:
            end_cur = cur
            end_text = src_line
        else:
            end_text = doc.source_line(end_src)
        detail = ""
        if kind == KIND_STRUCT:
            detail = "data"
        elif kind == KIND_CLASS and re.match(r"\s*(?:@.*)?(?:union|case\s+data)\b", src_line):
            detail = "union"
        elif re.search(r"\bmatch\s+def\b|\bcase\s+def\b|\baddpattern\s+def\b", src_line):
            detail = "pattern-matching function"
        return {
            "name": name,
            "detail": detail,
            "kind": kind,
            "range": _range(cur, len(src_line) - len(src_line.lstrip()), end_cur, len(end_text)),
            "selectionRange": _range(cur, col, cur, col + len(name)),
            "children": [],
        }

    def base_names(node):
        """Get the names of the base classes of a class that are names (or subscripts of them)."""
        for base in node.bases:
            if isinstance(base, ast.Subscript):
                base = base.value
            if isinstance(base, ast.Name):
                yield base.id

    def finish_union(sym):
        """Put the children of a union in order, and extend it to cover them (as a union in it does its own)."""
        for child in sym["children"]:
            if child["detail"] == "union":
                finish_union(child)
        sym["children"].sort(key=lambda child: (child["range"]["start"]["line"], child["range"]["start"]["character"]))
        for child in sym["children"]:
            end, child_end = sym["range"]["end"], child["range"]["end"]
            if (child_end["line"], child_end["character"]) > (end["line"], end["character"]):
                sym["range"]["end"] = dict(child_end)

    def visit(body, parent_src, in_class):
        symbols = []
        seen = {}
        # a union's base class has the with: block of the union, and is shown as the union, with its variants (which come
        #  after it, and are bound beside it) in it, and the name of the union then left out (where type checkers see it)
        unions = {}
        union_names = set()

        def add(sym, nested=False):
            key = sym["name"], cell_of(sym["range"]["start"]["line"]) if cell_of is not None else None
            prev = seen.get(key)
            if prev is not None and prev["kind"] == sym["kind"]:
                # pattern-matching functions defined across several 'addpattern'/'case def's
                #  (later 'addpattern def's are compiled inside an 'if True:' block)
                if sym["range"]["end"]["line"] > prev["range"]["end"]["line"]:
                    prev["range"]["end"] = sym["range"]["end"]
            elif prev is None or not nested:
                seen[key] = sym
                symbols.append(sym)

        for node in body:
            sym = None
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sym = make(node.name, KIND_METHOD if in_class else KIND_FUNCTION, node, parent_src)
                if sym is not None:
                    sym["children"] = visit(node.body, src_of(node.lineno), False)
            elif isinstance(node, ast.ClassDef):
                union_prefix = next((prefix for prefix in UNION_BASE_PREFIXES if node.name.startswith(prefix)), None)
                if union_prefix is not None:
                    sym = make(node.name[len(union_prefix):], KIND_CLASS, node, parent_src)
                else:
                    sym = make(node.name, KIND_STRUCT if node.is_data else KIND_CLASS, node, parent_src)
                if sym is not None:
                    sym["children"] = visit(node.body, src_of(node.lineno), True)
                    if union_prefix is not None:
                        sym["detail"] = "union"
                        unions[node.name] = sym
                        union_names.add(sym["name"])
                    # (a variant's first base class is its union, except with older versions of Coconut, such as 3.3.1,
                    #  where a case data variant's namedtuple comes first)
                    parent_union = next((unions[name] for name in base_names(node) if name in unions), None)
                    if parent_union is not None:
                        parent_union["children"].append(sym)
                        continue
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and parent_src is None or (
                in_class and isinstance(node, (ast.Assign, ast.AnnAssign))
            ):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    for name_node in ast.walk(target):
                        if isinstance(name_node, ast.Name):
                            kind = KIND_CONSTANT if name_node.id.isupper() else (KIND_PROPERTY if in_class else KIND_VARIABLE)
                            var = make(name_node.id, kind, node, parent_src)
                            if var is not None and name_node.id not in seen:
                                seen[name_node.id] = var
                                symbols.append(var)
                continue
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.For, ast.While)) and not in_class and parent_src is None:
                # e.g. top-level definitions under 'if TYPE_CHECKING:' or try/except imports
                nested = []
                for field in ("body", "orelse", "finalbody"):
                    nested += visit(getattr(node, field, []) or [], parent_src, in_class)
                for handler in getattr(node, "handlers", []) or []:
                    nested += visit(handler.body, parent_src, in_class)
                for nested_sym in nested:
                    if nested_sym["name"] not in union_names:
                        add(nested_sym, nested=True)
                continue
            if sym is not None:
                add(sym)
        for sym in symbols:
            if sym["detail"] == "union":
                finish_union(sym)
        return symbols

    return fit_to_source(visit(doc.definitions, None, False), reader or Reader(doc.source))


def fit_to_source(symbols, reader):
    """Leave out what's only imported (which can be compiled to assignments), and extend symbols to the end of their definitions (since
    not everything in them, such as the cases of a case def, is compiled to something in them)."""
    lines = reader.text.split("\n")
    statements = {}  # line -> the innermost statement on it

    def find(found):
        for statement in found:
            for line in range(statement.items[0].line, max(item.end_position() for item in statement.items)[0] + 1):
                statements[line] = statement
            find(statement.children)

    def fit(symbols):
        result = []
        for sym in symbols:
            statement = statements.get(sym["selectionRange"]["start"]["line"])
            if statement is not None:
                if is_import_statement(statement.items):
                    continue
                last = last_line(statement)
                end = sym["range"]["end"]
                if last > end["line"] and last < len(lines) and sym["kind"] not in (KIND_VARIABLE, KIND_CONSTANT, KIND_PROPERTY):
                    end.update(line=last, character=len(lines[last]))
            sym["children"] = fit(sym["children"])
            result.append(sym)
        return result

    find(reader.statements())
    return fit(symbols)


def flatten_symbols(symbols, container=None):
    """Turn hierarchical DocumentSymbols into (symbol, container_name) pairs."""
    for sym in symbols:
        yield sym, container
        for child in flatten_symbols(sym.get("children", []), sym["name"]):
            yield child


# -----------------------------------------------------------------------------------------------------------------------
# REGEX-BASED INDEX (for files that aren't open; much faster than compiling every file)
# -----------------------------------------------------------------------------------------------------------------------

DEF_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?:@[^\n]*\n[ \t]*)*"
    r"(?:(?:async|match|case|addpattern|copyclosure|recursive|yield)\s+)*"
    r"(?P<kw>def|class|data|union|operator)\s+(?:final\s+)?(?P<name>[A-Za-z_]\w*)",
    re.MULTILINE,
)
ASSIGN_RE = re.compile(r"^(?P<name>[A-Za-z_]\w*)\s*(?::[^=\n]+)?=(?!=)", re.MULTILINE)
KW_KIND = {"def": KIND_FUNCTION, "class": KIND_CLASS, "data": KIND_STRUCT, "union": KIND_CLASS, "operator": KIND_OPERATOR}


def scan_symbols(text):
    """Quickly find definitions in Coconut source: yields (name, kind, line, col, indent)."""
    line_starts = [0]
    for m in re.finditer(r"\n", text):
        line_starts.append(m.end())

    def pos(offset):
        lo, hi = 0, len(line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if line_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo, offset - line_starts[lo]

    found = []
    for m in DEF_RE.finditer(text):
        line, col = pos(m.start("name"))
        indent = len(m.group("indent").expandtabs(4))
        kind = KW_KIND[m.group("kw")]
        if kind == KIND_FUNCTION and indent > 0:
            kind = KIND_METHOD
        found.append((m.group("name"), kind, line, col, indent))
    for m in ASSIGN_RE.finditer(text):
        name = m.group("name")
        if name in ("match", "case", "data", "if", "elif", "while", "return"):
            continue
        line, col = pos(m.start("name"))
        found.append((name, KIND_CONSTANT if name.isupper() else KIND_VARIABLE, line, col, 0))
    found.sort(key=lambda s: (s[2], s[3]))
    return found


def iter_coconut_files(root, max_files=5000, exts=COCONUT_EXTENSIONS):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath != root and "pyvenv.cfg" in filenames:
            # (a virtual environment, whatever it's called)
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in filenames:
            if fn.endswith(exts):
                yield os.path.join(dirpath, fn)
                count += 1
                if count >= max_files:
                    return


class WorkspaceIndex(object):
    """Caches regex-scanned symbols per file, keyed by mtime."""

    def __init__(self):
        self.cache = {}

    def file_symbols(self, path):
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            self.cache.pop(path, None)
            return []
        cached = self.cache.get(path)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        try:
            with open(path, encoding=source_encoding(path)) as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            text = ""
        symbols = scan_symbols(text)
        self.cache[path] = (mtime, symbols)
        return symbols

    def search(self, roots, query, open_docs=None, limit=500):
        """Find symbols whose names fuzzy-match query across all Coconut files under roots.

        open_docs maps path -> list of (name, kind, line, col, container) for open documents."""
        open_docs = open_docs or {}
        results = []
        seen_paths = set()
        for path, syms in open_docs.items():
            seen_paths.add(os.path.normcase(os.path.abspath(path)))
            for name, kind, line, col, container in syms:
                if fuzzy_match(query, name):
                    results.append((name, kind, path, line, col, container))
        paths = set()
        for root in roots:
            for path in iter_coconut_files(root):
                paths.add(path)
                if os.path.normcase(os.path.abspath(path)) in seen_paths:
                    continue
                seen_paths.add(os.path.normcase(os.path.abspath(path)))
                for name, kind, line, col, indent in self.file_symbols(path):
                    if fuzzy_match(query, name):
                        results.append((name, kind, path, line, col, None))
                if len(results) >= limit:
                    return results[:limit]
        for path in set(self.cache) - paths:
            del self.cache[path]
        return results[:limit]


def fuzzy_match(query, name):
    """Subsequence match, case-insensitive (like most editors' symbol search)."""
    if not query:
        return True
    q = query.lower()
    n = name.lower()
    i = 0
    for ch in n:
        if i < len(q) and ch == q[i]:
            i += 1
    return i == len(q)


def find_definition_in_text(text, name):
    """Find the (line, col) of a top-level-ish definition of name in Coconut source text."""
    best = None
    for sym_name, kind, line, col, indent in scan_symbols(text):
        if sym_name == name:
            if best is None or indent < best[2]:
                best = (line, col, indent)
    return (best[0], best[1]) if best else None

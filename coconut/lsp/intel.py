#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Python-level code intelligence for Coconut, by running jedi over the compiled Python.

A Coconut document is analyzed against its most recent successful compile. Positions are mapped
source -> compiled -> source using the compiler's line-number comments (see sourcemap.py). When
the line under the cursor has been edited since that compile (the usual case while typing), the
expression being typed is spliced into the compiled code at the matching position and scope.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import sys
import threading
import time
from collections import OrderedDict

from coconut.util import split_lines
from coconut.constants import base_stub_dir, installed_stub_dir
from coconut.lsp import docs
from coconut.lsp.overlay import imported_modules
from coconut.lsp.resolve import (
    FUNCTION_ATTRIBUTES,
    Class,
    External,
    Files,
    Found,
    Instance,
    Resolver,
    external_builtin,
    external_name,
    is_property,
    likely_attributes,
)
from coconut.lsp.scopes import (
    ATTR,
    BIND,
    CLASS_KINDS,
    DATA,
    DEF,
    FIELD,
    KEYWORD_ARG,
    KEYWORDS,
    PARAM,
    REF,
    TYPE,
    TYPE_PARAM,
    UNION,
    VARIABLE,
)
from coconut.lsp.sourcemap import (
    LineDiff,
    blank_strings_and_comments,
    leading_whitespace,
    parse_line_map,
    word_at,
    word_occurrences,
)
from coconut.lsp.symbols import COCONUT_EXTENSIONS, find_definition_in_text
from coconut.lsp.uris import source_encoding

try:
    import jedi
except Exception:  # pragma: no cover - not installed, or incompatible with this Python
    jedi = None

# jedi can't be used from several threads at once
ANALYSIS_LOCK = threading.RLock()

# LSP CompletionItemKind
COMPLETION_KINDS = {
    "module": 9, "class": 7, "instance": 6, "function": 3, "param": 6, "path": 17,
    "keyword": 14, "property": 10, "statement": 6,
}
KIND_SNIPPET = 15
KIND_KEYWORD = 14
KIND_METHOD = 2
KIND_FUNCTION = 3
KIND_FIELD = 5
KIND_VARIABLE = 6
KIND_CLASS = 7
KIND_PROPERTY = 10

# how long to look for what to import for a name (in seconds)
IMPORT_TIME = 1.0

# what uses the built-ins of Python and Coconut, and what jedi goes through the start of compiled code for changes to sys.path with, and
#  the other modules that those use
READ_AHEAD_CODES = (
    "str",
    "from coconut.__coconut__ import _coconut, fmap\nfmap",
    "import os\nos.path.dirname",
    "import sys\nsys.path",
    "import collections.abc\ncollections.abc.Iterable",
    "import collections\ncollections.OrderedDict",
    "from _typeshed import SupportsNext\nSupportsNext",
    "from typing_extensions import Protocol\nProtocol",
)

# how far back to look for the call that something is an argument of
MAX_CALL_LINES = 100

# a dotted expression immediately before the cursor, e.g. "os.path.jo" or "self."
DOTTED_EXPR_RE = re.compile(r"((?:[A-Za-z_]\w*\s*\.\s*)*[A-Za-z_]?\w*)$")


def _matching_open(text, close_idx):
    """Index of the bracket opening the one at close_idx (scanning backwards), or None."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    i = close_idx
    while i >= 0:
        c = text[i]
        if c in pairs:
            stack.append(pairs[c])
        elif c in "([{":
            if not stack or stack.pop() != c:
                return None
            if not stack:
                return i
        elif c in "'\"":
            start = _string_start(text, i)
            if start is None:
                return None
            i = start
        i -= 1
    return None


def _string_start(text, end_quote_idx):
    """Index of the start (including any prefix) of the string literal ending at end_quote_idx."""
    q = text[end_quote_idx]
    i = end_quote_idx - 1
    while i >= 0:
        if text[i] == q and (i == 0 or text[i - 1] != "\\"):
            while i > 0 and text[i - 1] in "rRbBfFuU":
                i -= 1
            return i
        i -= 1
    return None


def trailing_expression(text):
    """The primary expression ending at the end of text, e.g. 'shapes[0].center.' or 'f(x).y'."""
    i = len(text)
    while i > 0:
        c = text[i - 1]
        if c.isalnum() or c == "_" or c == ".":
            i -= 1
        elif c in ")]}":
            j = _matching_open(text, i - 1)
            if j is None:
                break
            i = j
            # a call/subscript needs something before it, unless it's a parenthesized/literal expression
        elif c in "'\"":
            j = _string_start(text, i - 1)
            if j is None:
                break
            i = j
        else:
            break
    expr = text[i:]
    # Coconut's implicit partials ('.attr') and operators like '..>' can't be completed as expressions
    return expr.lstrip(".")


IMPORT_LINE_RE = re.compile(r"^\s*(from\s+[\w.]+\s+import\b.*|from\s+[\w.]*|import\s+.*)$")


def jedi_available():
    return jedi is not None


def compiled_path_for(path):
    """The (virtual) path of the compiled Python file for a Coconut source path."""
    base, ext = os.path.splitext(path)
    return base + ".py"


def is_comment_or_string_position(line, col):
    """Rough check for whether col in line is inside a comment or a (single-line) string."""
    prefix = line[:col]
    in_str = None
    i = 0
    while i < len(prefix):
        c = prefix[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if prefix.startswith(in_str, i):
                i += len(in_str)
                in_str = None
                continue
        elif c in "'\"":
            in_str = prefix[i:i + 3] if prefix[i:i + 3] in ("'''", '"""') else c
            i += len(in_str)
            continue
        elif c == "#":
            return True
        i += 1
    return in_str is not None


class Analyzer(object):
    """Code intelligence for one document state.

    text: the current document text; good: the last successfully compiled CompiledDocument (or None)."""

    def __init__(self, path, text, good=None, workspace_roots=(), overlay=None, python=None, files=None, wait_for_compile=None):
        self.path = path
        # (the python setting: the interpreter or environment whose packages the code uses, if not found automatically)
        self.python = python
        self.text = text
        self.lines = split_lines(text)
        if text.endswith("\n") or not self.lines:
            self.lines.append("")
        self.use_compiled(good)
        # (a function that waits for the first compile and returns it, if good is None because it hasn't finished)
        self.wait_for_compile = wait_for_compile
        self.workspace_roots = [r for r in workspace_roots if r]
        self.overlay = overlay
        if overlay is not None:
            self.compiled_path = overlay.script_path(path, self.workspace_roots)
        else:
            self.compiled_path = compiled_path_for(path)
        self._project = None
        # (what's known about the workspace's source files, which is best kept between requests)
        self.files = files if files is not None else Files(coconut_source_for)
        self.files.open_texts[self.files.key(path)] = text

    def use_compiled(self, good):
        self.good = good
        self.diff = LineDiff(good.source_lines, self.lines) if good is not None else None

    # ------------------------------------------------------------------ jedi plumbing

    def project(self):
        if self._project is None and jedi is not None:
            root = None
            for r in self.workspace_roots:
                if os.path.abspath(self.path).startswith(os.path.abspath(r)):
                    root = r
                    break
            if root is None:
                root = os.path.dirname(os.path.abspath(self.path))
            added = []
            if self.overlay is not None:
                added, _ = self.overlay.import_dirs(self.path, self.workspace_roots)
                # (if one of these didn't exist yet the first time that jedi looks for something in it, Python wouldn't ever look there again)
                for mirror_dir in added:
                    try:
                        os.makedirs(mirror_dir, exist_ok=True)
                    except OSError:
                        pass
            try:
                self._project = jedi.Project(root, added_sys_path=added, smart_sys_path=True, load_unsafe_extensions=False)
                env_paths = self.environment_paths()
                if env_paths:
                    sys_path = [p for p in self._project.get_environment().get_sys_path() if p]
                    self._project = jedi.Project(
                        root, sys_path=env_paths + sys_path, added_sys_path=added, smart_sys_path=True, load_unsafe_extensions=False,
                    )
            except Exception:
                self._project = None
        return self._project

    def environment_paths(self):
        """The directories of the packages in the project's environment, if it isn't the language server's own (as
        when Coconut is installed as a tool), to go before the language server's own; [] if there's no such environment."""
        from coconut.lsp.environment import find_environment, site_packages
        env = find_environment(self.path, self.workspace_roots, self.python)
        if env is None:
            return []
        paths = site_packages(env)
        if paths:
            # (Coconut's stub packages go first, so that compiled code's imports from Coconut's header, which
            #  this version of Coconut wrote, find this version's header rather than one installed in the environment)
            from coconut.lsp.typecheck import coconut_stubs_dir
            stubs_dir = coconut_stubs_dir()
            if stubs_dir is not None:
                paths.insert(0, stubs_dir)
        return paths

    def script(self, code):
        return jedi.Script(jedi_friendly(code), path=self.compiled_path, project=self.project())

    def read_ahead(self):
        """Have jedi read what it needs for almost anything in this document, yielding after each part of it."""
        if jedi is not None and self.good is not None:
            self.script(self.good.compiled)
            yield
            for code in READ_AHEAD_CODES:
                self.read_code([code])
                yield

    def read_imports(self):
        """Have jedi read what it needs for almost anything, and then each of the modules that this document imports."""
        if jedi is not None:
            self.read_code(READ_AHEAD_CODES + tuple(
                "from " + module + " import " + names[0] + "\n" + names[0] if names else "import " + module
                for module, names in imported_modules(self.text)
            ))

    def read_code(self, codes):
        """Have jedi read what it needs to know what's at the end of each of the given pieces of code."""
        # (not as the document, whose own code would then all have to be parsed again)
        path = os.path.join(os.path.dirname(self.compiled_path), "_coconut_read_ahead.py")
        for code in OrderedDict.fromkeys(codes):
            try:
                jedi.Script(code, path=path, project=self.project()).infer()
            except Exception:  # (such as when it isn't valid Python)
                pass

    def line(self, line):
        return self.lines[line] if 0 <= line < len(self.lines) else ""

    # ------------------------------------------------------------------ position mapping

    def to_compiled(self, line, col):
        """Map a current-document position on an identifier to (compiled_code, line0, col, inserted_at).

        inserted_at is the compiled line index of a synthetic line if one was spliced in, else None."""
        if self.good is None:
            return None
        old = self.diff.new_to_old(line)
        if old is not None:
            mapped = self.good.source_to_compiled(old, col)
            if mapped is not None:
                return self.good.compiled, mapped[0], mapped[1], None
        # the line changed since the last good compile: splice in the expression up to the word end
        text = self.line(line)
        found = word_at(text, col)
        if found is None:
            return None
        expr = trailing_expression(text[:found[2]]) or found[0]
        spliced = self.splice(line, expr)
        if spliced is None:
            return None
        code, ins, indent = spliced
        return code, ins, len(indent) + len(expr) - 1, ins

    def splice(self, line, expr):
        """Insert expr as a new compiled line in the scope corresponding to source line `line`.

        Returns (code, inserted_line_index, indent) or None."""
        good = self.good
        if good is None:
            return None
        cur_text = self.line(line)
        cur_indent = len(leading_whitespace(cur_text).expandtabs(4)) if cur_text.strip() else None
        prev_old = self.diff.nearest_new_to_old_before(line)

        # where to insert: before the first compiled line that came from after prev_old
        ins = len(good.compiled_lines)
        for ci in range(good.body_start, len(good.line_map)):
            src = good.line_map[ci]
            if src is not None and (prev_old is None or src > prev_old):
                ins = ci
                break

        # what indentation: find the enclosing/sibling statement in the source
        indent = ""
        if cur_indent is None:
            # blank line: use the cursor column's indentation as typed so far
            cur_indent = len(cur_text.expandtabs(4))
        for cand in range(line - 1, -1, -1):
            cand_text = self.line(cand)
            stripped = cand_text.strip()
            if not stripped or stripped.startswith("#"):
                continue
            cand_indent = len(leading_whitespace(cand_text).expandtabs(4))
            if cand_indent > cur_indent:
                continue
            old = self.diff.new_to_old(cand)
            if old is None:
                continue
            comp_indent = good.compiled_indent_for(old)
            if comp_indent is None:
                continue
            if cand_indent == cur_indent:
                indent = comp_indent
            else:
                # cand opens the block we're in: use the indentation of its compiled body
                indent = comp_indent + "    "
                group = good.src_to_compiled.get(old, [])
                if group:
                    for ci in range(group[0] + 1, len(good.compiled_lines)):
                        body = good.compiled_line(ci)
                        if body.strip():
                            body_indent = leading_whitespace(body)
                            if len(body_indent) > len(comp_indent):
                                indent = body_indent
                            break
            break
        lines = list(good.compiled_lines)
        lines.insert(ins, indent + expr)
        return "\n".join(lines) + "\n", ins, indent

    def from_compiled_line(self, line0, col, name, inserted_at=None):
        """Map a compiled position in this document back to the current document: (line, start, end)."""
        if inserted_at is not None:
            if line0 == inserted_at:
                return None
            if line0 > inserted_at:
                line0 -= 1
        mapped = self.good.compiled_to_source(line0, col, word=name)
        if mapped is None:
            return None
        old_line, start, end = mapped
        new_line = self.diff.old_to_new(old_line)
        if new_line is None:
            # the definition's line was edited: look for the name nearby in the current text
            new_line = old_line
            occ = word_occurrences(self.line(new_line), name) if name else []
            if not occ:
                return None
            start, end = occ[0], occ[0] + len(name)
        return new_line, start, end

    # ------------------------------------------------------------------ locations

    def name_to_location(self, name, inserted_at=None):
        """Convert a jedi Name into (path, line, start, end) in Coconut terms where possible."""
        module_path = name.module_path
        if module_path is None or name.line is None:
            return None
        module_path = str(module_path)
        if os.path.normcase(module_path) == os.path.normcase(self.compiled_path) and self.good is not None:
            mapped = self.from_compiled_line(name.line - 1, name.column, name.name, inserted_at)
            if mapped is None:
                return None
            return (self.path,) + mapped
        if self.overlay is not None and self.overlay.is_mirror_path(module_path):
            real, from_coconut = self.overlay.to_real(module_path)
            if from_coconut:
                return map_into_coconut_file(module_path, real, name.line - 1, name.name)
            module_path = real
        if os.path.normcase(module_path).startswith(os.path.normcase(os.path.join(installed_stub_dir, ""))):
            # (which has links to, or copies of, what's installed)
            installed_path = os.path.join(base_stub_dir, module_path[len(installed_stub_dir) + 1:])
            if os.path.isfile(installed_path):
                module_path = installed_path
        if module_path.endswith(".py"):
            coco = coconut_source_for(module_path)
            if coco is not None:
                return map_into_coconut_file(module_path, coco, name.line - 1, name.name)
        return module_path, name.line - 1, name.column, name.column + len(name.name)

    # ------------------------------------------------------------------ features

    def _jedi_at(self, line, col):
        """Returns (script, jedi_line1, jedi_col, inserted_at) or None."""
        if jedi is None:
            return None
        if self.good is not None:
            mapped = self.to_compiled(line, col)
            if mapped is None:
                return None
            code, cl, cc, inserted_at = mapped
            return self.script(code), cl + 1, cc, inserted_at
        # never compiled successfully: treat the Coconut source as (error-recovered) Python
        return self.script(self.text), line + 1, col, None

    def resolver(self, cancelled=None, files=None, time_limit=None):
        resolver = Resolver(files or self.files, self.workspace_roots, self.package_dirs(), coconut_stub_file(), time_limit=time_limit, cancelled=cancelled)
        resolver.find_external = lambda external: bool(self.external_locations(external))
        resolver.has_parameter = lambda external, name: bool(self.external_parameters(external, name))
        return resolver

    def missing_cases(self, first=0, last=None, cell_lines=None):
        """Find the cases that are missing from the match blocks and case defs with a line of their own (rather than of what's in their
        cases) from first to last, as (title, lines, edits)s: the (first, last) lines of the block's own, and what adds the cases, as
        (start line, start column, end line, end column, new text)s. For cell_lines, see imports_for."""
        from coconut.lsp.cases import CannotWrite, CaseFinder, CaseWriter, blocks, describe_cases
        from coconut.lsp.imports import ImportFinder
        resolver = self.resolver()
        finder = CaseFinder(resolver, self.path)
        source_lines = self.text.split("\n")
        found = []
        for block in blocks(self.files.statements(self.path)):
            lines = block.header_lines()
            if not any(start <= (last if last is not None else end) and first <= end for start, end in lines):
                continue
            missing = finder.missing_cases(block)
            if not missing:
                continue
            writer = CaseWriter(finder, block, source_lines)
            try:
                patterns, code, line = writer.write(missing)
            except CannotWrite:
                continue
            if line < len(source_lines):
                edits = [(line, 0, line, 0, code)]
            else:
                col = len(source_lines[-1])
                edits = [(line - 1, col, line - 1, col, "\n" + code.rstrip("\n"))]
            if writer.imports:
                adder = ImportFinder(resolver, self.path).adder(cell_lines)
                edits = adder.add_all(writer.imports) + edits
            found.append((describe_cases(block, patterns), lines, edits))
        return found

    def imports_for(self, line, col, name, cell_lines=None):
        """Find what could be imported for a name that isn't defined, as (title, edits)s. If the code is a notebook's, cell_lines is
        the (first, last) lines of the cell to import it in (since it's the cell that's run next)."""
        from coconut.lsp.imports import ImportFinder, attributes_after, describe_import
        source_lines = self.text.split("\n")
        finder = ImportFinder(self.resolver(time_limit=IMPORT_TIME), self.path)
        found = []
        adder = None
        for item in finder.find(name, attributes_after(source_lines, line, col + len(name))):
            if adder is None:
                adder = finder.adder(cell_lines)
            edits = adder.add(*item)
            if edits:
                found.append((describe_import(*item), edits))
        return found

    def package_dirs(self):
        """The directories of the packages that the project can import."""
        from coconut.lsp.environment import find_environment, site_packages
        env = find_environment(self.path, self.workspace_roots, self.python)
        return site_packages(env) if env is not None else [p for p in sys.path if p and os.path.isdir(p)]

    def use_at(self, line, col):
        """What name is at a position in the source, as a scopes.Use (or None)."""
        return self.files.get(self.path).use_at(line, col)

    def definitions(self, line, col):
        """Where what's at a position is defined, as (path, line, start, end)s."""
        use = self.use_at(line, col)
        if use is None:
            return []
        resolver = self.resolver()
        locations = self.locations(resolver.definitions(self.path, use))
        if not locations:
            # (what's imported can't be found, but where it's imported can still be shown)
            locations = self.locations([Found(self.path, binding) for binding in resolver.import_bindings(self.path, use)])
        if not locations and use.kind == REF:
            # (a Python built-in)
            locations = self.external_locations(External("", use.name))
        if not locations and use.kind == KEYWORD_ARG and use.info is not None:
            for value in resolver.infer(use.info, self.path, use.scope, use.suite):
                if isinstance(value, External):
                    locations += self.external_parameters(value, use.name)
        if not locations and use.kind in (REF, ATTR):
            locations = self.compiled_locations(line, col, goto)
        if not locations and use.kind == ATTR:
            locations = self.locations(resolver.guesses(self.path, use.name)) or self.locations(likely_attributes(use.name))
        if not locations and use.kind == KEYWORD_ARG:
            locations = self.locations(resolver.guessed_parameters(self.path, use))
        return locations

    def locations(self, results):
        """The locations of what a Resolver found."""
        locations = []
        for result in results:
            if isinstance(result, External):
                locations += self.external_locations(result)
            elif result.binding is None:
                locations.append((result.path, 0, 0, 0))
            else:
                line, col = result.binding.position()
                locations.append((result.path, line, col, col + len(result.binding.name)))
        return list(OrderedDict.fromkeys(locations))

    def external_locations(self, external, infer=False):
        """Use jedi to find something that isn't in the workspace (or, if infer, its type)."""
        if jedi is None:
            return []
        code = (external.setup + "\n" if external.setup else "") + external.expr
        lines = code.split("\n")
        with ANALYSIS_LOCK:
            try:
                script = jedi.Script(code, project=self.project())
                names = (jedi.Script.infer if infer else goto)(script, len(lines), len(lines[-1]))
            except Exception:
                return []
            return [loc for loc in (self.name_to_location(n) for n in names) if loc is not None]

    def external_parameters(self, external, name):
        """Use jedi to find the parameters called name of something that isn't in the workspace."""
        if jedi is None:
            return []
        code = external.setup + "\n" + external.expr + "("
        with ANALYSIS_LOCK:
            try:
                signatures = jedi.Script(code, project=self.project()).get_signatures()
                params = [param for signature in signatures for param in signature.params if param.name == name]
            except Exception:
                return []
            return [loc for loc in (self.name_to_location(param) for param in params[:1]) if loc is not None]

    def compiled_locations(self, line, col, find):
        """Use jedi to find something from the compiled code, given a function that gets jedi's names for it at a position."""
        if self.good is None and self.wait_for_compile is not None:
            self.use_compiled(self.wait_for_compile())
        with ANALYSIS_LOCK:
            at = self._jedi_at(line, col)
            if at is None:
                return []
            script, jl, jc, inserted_at = at
            try:
                names = find(script, jl, jc)
            except Exception:
                return []
            locations = [self.name_to_location(name, inserted_at) for name in names]
        return [loc for loc in OrderedDict.fromkeys(locations) if loc is not None]

    def type_definitions(self, line, col):
        """Where the types of what's at a position are defined."""
        use = self.use_at(line, col)
        if use is None:
            return []

        def find(guess=False):
            return [
                location for result in self.resolver().type_definitions(self.path, use, guess)
                for location in (self.external_locations(result, infer=True) if isinstance(result, External) else self.locations([result]))
            ]
        locations = find() or self.compiled_locations(line, col, lambda script, jl, jc: script.infer(jl, jc))
        if not locations and use.kind == ATTR:
            # (as with definitions, if it isn't known what it's an attribute of)
            locations = find(guess=True)
        return list(OrderedDict.fromkeys(locations))

    def implementations(self, line, col, cancelled=None):
        """Where the classes that inherit from the one at a position, or what overrides the attribute at a position, are defined."""
        use = self.use_at(line, col)
        if use is None:
            return []
        locations = self.locations(self.resolver(cancelled).implementations(self.path, use))
        return locations or self.definitions(line, col)

    def references(self, line, col, include_declaration=True, everywhere=False, cancelled=None):
        """Where what's at a position is used, in the workspace if everywhere or else only in this file."""
        use = self.use_at(line, col)
        if use is None:
            return []
        targets, uses, _, _ = self.resolver(cancelled).references(self.path, use, everywhere)
        if not targets:
            return self.compiled_references(line, col, include_declaration)
        return sorted_locations(
            (path, found.line, found.col, found.col + len(found.name)) for path, found in uses
            if include_declaration or found.kind != BIND
        )

    def compiled_references(self, line, col, include_declaration):
        """Use jedi to find the uses in this file of what's at a position from the compiled code."""
        def find(script, jl, jc):
            names = script.get_references(jl, jc, include_builtins=False, scope="file")
            return [name for name in names if include_declaration or not name.is_definition()]
        return sorted_locations(loc for loc in self.compiled_locations(line, col, find) if loc[0] == self.path)

    def hover(self, line, col):
        """Returns (markdown, (line, start, end)) or None."""
        text = self.line(line)
        found = word_at(text, col)
        if found is None or not found[1] <= col < found[2]:
            op = docs.operator_at(text, col)
            # an operator under the cursor (e.g. the $ in it$[0]) wins over the word just before it
            if op is not None and (op[1] <= col < op[2] or found is None or col != found[2]):
                entry = docs.lookup(op[0])
                return docs.format_entry(entry, max_chars=1800), (line, op[1], op[2])
            if found is None or col != found[2]:
                return None
        word, start, end = found
        kw = docs.keyword_entry(text, start, end)
        if kw is not None and docs.lookup(kw):
            return docs.format_entry(docs.lookup(kw), max_chars=1800), (line, start, end)
        parts = []
        coconut_builtin = False
        use = self.use_at(line, col)
        found = None if use is None else self.resolver().definitions(self.path, use)
        at = self._jedi_at(line, col)
        if at is not None:
            script, jl, jc, inserted_at = at
            try:
                names = script.help(jl, jc)
            except Exception:
                names = []
            for n in names[:1]:
                # (jedi gives the documentation of a '.', a bracket, or a string for something in it that it doesn't know)
                if n.name != word and (n.type == "keyword" or use is None):
                    continue
                mp = str(n.module_path or "")
                coconut_builtin = "__coconut__" in mp or n.module_name in ("__coconut__", "coconut.__coconut__", "coconut.builtins")
                entry = docs.lookup(word) if coconut_builtin else None
                signature = docs.signature(entry) if entry is not None else None
                if signature is not None:
                    # Coconut's documented signature reads better than the typed stub's overloads
                    parts.append("```python\n" + signature + "\n```")
                    try:
                        doc = escape_docstring(n.docstring(raw=True).strip())
                    except Exception:
                        doc = ""
                    parts[-1] += "\n\n" + (
                        doc + "\n\n[Coconut documentation](" + entry["url"] + ")" if doc
                        else docs.format_entry(entry, include_example=False, max_chars=800)
                    )
                    return parts[0], (line, start, end)
                formatted = format_jedi_name(n, script, jl, jc)
                if "_coconut_match_" in formatted or "_coconut_sentinel" in formatted:
                    formatted = self.pattern_function_hover(n, line, col) or formatted
                else:
                    formatted = (self.source_hover(found[0], n, inferred_types(script, jl, jc)) if found else None) or formatted
                    # (the signatures in the type stub can use names that only make sense there)
                    if coconut_builtin and "_coconut" in formatted:
                        continue
                parts.append(formatted)
        # (without jedi, one of Coconut's built-ins is only known by where it is in the type stub, which can have any number of overloads)
        if (
            not parts and found and use.kind != ATTR and isinstance(found[0], Found)
            and found[0].path == coconut_stub_file() and docs.lookup(word) is not None
        ):
            coconut_builtin = True
        elif use is not None:
            for find in (
                lambda: found,
                # (as with definitions, a Python built-in, or an attribute of something that isn't known)
                lambda: [external_builtin(word)] if use.kind == REF else [],
                lambda: self.resolver().guesses(self.path, word) if use.kind == ATTR else [],
                lambda: likely_attributes(word) if use.kind == ATTR else [],
            ):
                if parts:
                    break
                for result in find()[:3]:
                    part = self.source_hover(result) if isinstance(result, Found) else self.external_hover(result)
                    if part and part not in parts:
                        parts.append(part)
        entry = docs.lookup(word)
        if entry is not None and (coconut_builtin or not parts):
            parts.append(docs.format_entry(entry, include_example=not parts, max_chars=1500))
        parts = [p for p in parts if p]
        if not parts:
            return None
        return "\n\n---\n\n".join(parts), (line, start, end)

    def source_hover(self, found, n=None, types=()):
        """Hover text for something in the workspace, from how it's written there, given jedi's name for it and the names of its
        types if jedi knows them (or None if what jedi says about it is better)."""
        if not isinstance(found, Found) or found.binding is None:
            return None
        path, binding = found
        is_coconut = path.endswith(COCONUT_EXTENSIONS)
        if n is not None and not is_coconut:
            return None
        line, col = binding.position()
        lines = (self.files.text(path) or "").split("\n")
        if line >= len(lines):
            return None
        doc = ""
        if binding.kind in (PARAM, FIELD, TYPE_PARAM, VARIABLE):
            text = code_until(lines, line, col, r",|(?<![=!<>])=(?![=>])" if binding.kind == VARIABLE else r",|=>")
            if binding.kind != FIELD and binding.annotation is None:
                # (what a name is depends on the source, since for some targets a pattern's names compile to ordinary variables)
                if n is not None and n.type not in ("instance", "statement", "param"):
                    return None
                if binding.kind == TYPE_PARAM:
                    types = []
                elif not types:
                    types = [
                        value.binding.name if isinstance(value, Instance) else external_name(value) if value.expr.startswith("_x") else value.type
                        for value in self.resolver().values(found) if isinstance(value, (Instance, External))
                    ]
                text = binding.name + (": " + " | ".join(OrderedDict.fromkeys(types)) if types and all(types) else "")
            text = "(" + {PARAM: "parameter", FIELD: "field", TYPE_PARAM: "type parameter", VARIABLE: "variable"}[binding.kind] + ") " + text
        elif binding.kind in CLASS_KINDS + (DEF, TYPE):
            text = definition_code(lines, line, binding.kind)
            if n is not None and binding.kind != TYPE:
                try:
                    doc = escape_docstring(n.docstring(raw=True).strip())
                except Exception:
                    pass
        else:
            return None
        return "```" + ("coconut" if is_coconut else "python") + "\n" + (text if is_coconut else without_internal_names(text)) + "\n```" + ("\n\n" + doc if doc else "")

    def external_hover(self, external):
        """Use jedi to get hover text for something that isn't in the workspace and isn't in the compiled code either."""
        if jedi is None:
            return None
        code = (external.setup + "\n" if external.setup else "") + external.expr
        lines = code.split("\n")
        at = len(lines), len(lines[-1])
        try:
            script = jedi.Script(code, project=self.project())
            names = goto(script, *at)
        except Exception:
            return None
        return format_jedi_name(names[0], script, *at) if names else None

    def pattern_function_hover(self, n, line, col):
        """Hover text for a pattern-matching function: its Coconut definitions instead of the
        compiled (*args, **kwargs) signature."""
        locs = [loc for loc in self.definitions(line, col) if loc[0].endswith(COCONUT_EXTENSIONS)]
        if not locs:
            return None
        path, def_line = locs[0][0], locs[0][1]
        if path == self.path:
            lines = self.lines
        else:
            try:
                with open(path, encoding=source_encoding(path)) as f:
                    lines = split_lines(f.read())
            except (OSError, UnicodeDecodeError):
                return None
        name = n.name
        shown = []
        first = lines[def_line] if def_line < len(lines) else ""
        if CASE_DEF_RE.match(first):
            shown = lines_in_block(lines, def_line, CASE_RE)
        else:
            pattern = re.compile(r"^\s*(?:(?:async|match|addpattern|case|copyclosure|recursive|yield)\s+)*def\s+(?:final\s+)?" + re.escape(name) + r"\b")
            shown = [ln.rstrip() for ln in lines if pattern.match(ln)]
        if not shown:
            return None
        if len(shown) > 12:
            shown = shown[:12] + ["..."]
        text = "\n".join(shown)
        dedent = min(len(ln) - len(ln.lstrip()) for ln in shown if ln.strip())
        text = "\n".join(ln[dedent:] for ln in shown)
        doc = ""
        try:
            doc = escape_docstring(n.docstring(raw=True).strip())
        except Exception:
            pass
        return "```coconut\n" + text + "\n```\n\npattern-matching function" + ("\n\n" + doc if doc else "")

    def attribute_completions(self, line, col):
        """The attributes that the name before the cursor could be, going by the source, as (whether there's a dot before it, the ones
        that what's before the dot has, the ones to suggest if it isn't known what that is, the names of the ones that it has that are
        defined in the workspace), with the first two of those as name -> CompletionItemKind."""
        text = self.line(line)
        start = re.search(r"\w*$", text[:col]).start()
        if not re.search(r"(?<!\.)\.\s*$", text[:start]):
            return False, {}, {}, ()
        end = col + re.match(r"\w*", text[col:]).end()
        # (there might not be a name there yet)
        lines = list(self.lines)
        lines[line] = text[:start] + "_coconut_name" + text[end:]
        files = self.files.with_text(self.path, "\n".join(lines))
        scopes = files.get(self.path)
        use = scopes.use_at(line, start)
        if use is None or use.kind != ATTR:
            return True, {}, {}, ()

        def kind(binding):
            if binding.kind in CLASS_KINDS:
                return KIND_CLASS
            if binding.scope.kind == "module":
                return KIND_FUNCTION if binding.kind == DEF else KIND_VARIABLE
            if binding.kind != DEF:
                return KIND_FIELD
            return KIND_PROPERTY if any(is_property(decorator) for decorator in binding.decorators) else KIND_METHOD

        def kinds(bindings):
            return dict((name, kind(binding)) for name, binding in bindings)

        resolver = self.resolver(files=files)
        # (most attributes are of something in the same file, or one that it imports from)
        nearby = [scopes] + [files.get(path) for path in resolver.imported_files(self.path)]
        guesses = dict.fromkeys(FUNCTION_ATTRIBUTES, KIND_FIELD)
        guesses.update(kinds((name, bindings[0]) for other in reversed(nearby) for name, bindings in other.members().items()))
        if use.info is None:
            # (an implicit partial like (.name))
            return True, guesses, {}, ()
        found, externals = resolver.attributes(resolver.infer(use.info, self.path, use.scope, use.suite))
        known = dict(pair for external in externals for pair in self.external_attributes(external))
        known.update(kinds(found.items()))
        return True, known, guesses, found

    def external_attributes(self, external):
        """Use jedi to find the attributes of something that isn't in the workspace, as pairs of a name and an LSP CompletionItemKind."""
        if jedi is None:
            return []
        with ANALYSIS_LOCK:
            try:
                completions = jedi.Script(external.setup + "\n" + external.expr + ".", project=self.project()).complete()
                return [(c.name, KIND_METHOD if c.type == "function" else COMPLETION_KINDS.get(c.type, KIND_FIELD)) for c in completions]
            except Exception:
                return []

    def completions(self, line, col):
        """Returns a list of LSP CompletionItems."""
        text = self.line(line)[:col]
        is_attribute, known, guesses, defined = self.attribute_completions(line, col)
        in_string = is_comment_or_string_position(text, len(text))
        if in_string and not (known or guesses):
            return []
        import_m = IMPORT_LINE_RE.match(text)
        if import_m:
            expr = text.strip()
        else:
            expr = trailing_expression(text)
            # don't complete right after a number (e.g. "1.")
            if re.match(r"^[\d.]+$", expr):
                return []
        prefix_m = re.search(r"\w*$", text)
        prefix = prefix_m.group(0) if prefix_m else ""
        items = []
        seen = set()

        def sort_text(name):
            # (such that a data type's fields and methods come before the ones that it only has since it's a tuple)
            return ("z" if name.startswith("_") else "b" if defined and name not in defined else "a") + name.lower()

        def add_attributes(kinds):
            for name, kind in kinds.items():
                if name.lower().startswith(prefix.lower()) and not name.startswith("_coconut"):
                    seen.add(name)
                    items.append({"label": name, "kind": kind, "sortText": sort_text(name)})

        add_attributes(known)
        # (jedi doesn't know about what's in f-strings, or that what's after the dot in (.name) is an attribute)
        if jedi is not None and not in_string and not (is_attribute and "." not in expr):
            try:
                if self.good is not None:
                    code, ins, indent = self.splice(line, expr)
                    script = self.script(code)
                    comps = script.complete(ins + 1, len(indent) + len(expr))
                else:
                    script = self.script(self.text)
                    comps = script.complete(line + 1, col)
            except Exception:
                comps = []
            for c in comps:
                name = c.name
                if name.startswith("_coconut") or name in seen:
                    continue
                seen.add(name)
                item = {
                    "label": name,
                    "kind": COMPLETION_KINDS.get(c.type, 6),
                    "sortText": sort_text(name),
                }
                if c.type == "keyword":
                    item["kind"] = KIND_KEYWORD
                # only global names can be Coconut built-ins (not e.g. a tuple's .count method)
                entry = docs.lookup(name) if "." not in expr and not import_m else None
                if entry is not None and "__coconut__" in (c.module_name or "") + str(c.module_path or ""):
                    item["detail"] = "Coconut built-in"
                    item["documentation"] = {"kind": "markdown", "value": docs.format_entry(entry, include_example=False, max_chars=600)}
                items.append(item)
        if is_attribute and not known and not items:
            add_attributes(guesses)
        if "." not in expr and not import_m and not is_attribute:
            for kw in docs.COCONUT_KEYWORDS + ("match def", "case def", "addpattern def", "copyclosure def", "recursive def"):
                if kw.startswith(prefix) and kw not in seen:
                    seen.add(kw)
                    item = {"label": kw, "kind": KIND_KEYWORD, "sortText": "b" + kw}
                    entry = docs.lookup(kw)
                    if entry is not None:
                        item["documentation"] = {"kind": "markdown", "value": docs.format_entry(entry, include_example=False, max_chars=600)}
                    items.append(item)
            if jedi is None:
                import keyword
                import builtins
                for name in keyword.kwlist + [n for n in dir(builtins) if not n.startswith("_")] + list(docs.all_docs()):
                    if re.match(r"^\w+$", name) and name.startswith(prefix) and name not in seen:
                        seen.add(name)
                        items.append({"label": name, "kind": KIND_KEYWORD if keyword.iskeyword(name) else 3})
        return items

    def open_call(self, line, col):
        """Find the call that the cursor is in the arguments of, as (the line and column of the name of what's called, that name, the
        arguments before the cursor), or None if it isn't in any."""
        args = ""
        depth = 0
        for i in range(line, max(line - MAX_CALL_LINES, -1), -1):
            text = blank_strings_and_comments(self.line(i)[:col] if i == line else self.line(i))
            for j in range(len(text) - 1, -1, -1):
                if text[j] in ")]}":
                    depth += 1
                elif text[j] in "([{" and depth:
                    depth -= 1
                elif text[j] == "(":
                    m = re.search(r"([^\W\d]\w*)\s*\$?$", text[:j])
                    if m is not None and m.group(1) not in KEYWORDS:
                        is_definition = re.search(r"\b(?:def|data|union|class)\s+(?:final\s+)?$", text[:m.start()])
                        return None if is_definition else (i, m.start(), m.group(1), text[j + 1:] + args)
            args = "\n" + text + args
        return None

    def source_signatures(self, line, col, name):
        """The signatures of what's called at a position, from how they're written in the source, as pairs of a label and the parameters
        (or [] if that isn't known)."""
        use = self.use_at(line, col)
        resolver = self.resolver()
        signatures = []
        for found in resolver.definitions(self.path, use) if use is not None else ():
            if not isinstance(found, Found) or found.binding is None:
                return []
            if found.path == resolver.builtins_path:
                # (Coconut's documented signatures read better than the ones in the type stub)
                entry = docs.lookup(name)
                signature = docs.signature(entry) if entry is not None else None
                return [(signature, parse_signature(signature)[1])] if signature is not None and "[" not in signature else []
            is_class = found.binding.kind in CLASS_KINDS
            if is_class:
                value = Class(found.path, found.binding, {})
                methods = [method for special in ("__new__", "__init__") for method, _ in resolver.class_member(value, special)]
                found = methods[0] if methods else found
            if not isinstance(found, Found) or found.binding.kind not in (DEF, DATA):
                return []
            lines = (self.files.text(found.path) or "").split("\n")
            def_line, def_col = found.binding.position()
            is_case_def = CASE_DEF_RE.match(lines[def_line]) is not None
            if is_case_def:
                codes = codes_in_block(lines, def_line, CASE_RE)
                codes = [code for code in codes if code.strip().startswith("type")] or codes
            else:
                codes = [code_until(lines, def_line, def_col, HEADER_END)]
            has_self = (is_class or use.kind == ATTR) and found.binding.kind == DEF and resolver.is_attribute(found) and not any(
                decorator and decorator[-1].is_name("staticmethod") for decorator in found.binding.decorators
            )
            for code in codes:
                before, params, after = parse_signature(code)
                if has_self:
                    params = params[2 if params[1:2] == ["/"] else 1:]
                label = (name if is_class or is_case_def else before) + "(" + ", ".join(params) + ")"
                signatures.append((label + (" " + after if after.startswith("->") and not is_class else ""), params))
        return signatures

    def signature_help(self, line, col):
        """Returns an LSP SignatureHelp, or None."""
        by_jedi = self.compiled_signature_help(line, col)
        call = self.open_call(line, col)
        signatures = self.source_signatures(*call[:3]) if call is not None else []
        if not signatures:
            return by_jedi
        args = split_code(call[3])
        keyword = re.match(r"\s*(\w+)\s*=(?![=>])", args[-1])
        result = []
        for label, params in signatures[:5]:
            params = [param for param in params if param != "/"]
            names = [re.match(r"\**(\w*)", param).group(1) for param in params]
            if keyword is not None and keyword.group(1) in names:
                active = names.index(keyword.group(1))
            else:
                active = min([len(args) - 1] + [i for i, param in enumerate(params) if param.startswith("*")])
            result.append({
                "label": label,
                "parameters": [{"label": param} for param in params if param != "*"],
                "activeParameter": active - params[:active].count("*"),
            })
            if by_jedi is not None and "documentation" in by_jedi["signatures"][0]:
                result[-1]["documentation"] = by_jedi["signatures"][0]["documentation"]
        # (the first one that takes that many arguments)
        best = next((i for i, signature in enumerate(result) if signature["activeParameter"] < len(signature["parameters"])), 0)
        return {"signatures": result, "activeSignature": best, "activeParameter": result[best]["activeParameter"]}

    def compiled_signature_help(self, line, col):
        """Use jedi to get signature help from the compiled code."""
        if jedi is None:
            return None
        text = self.line(line)[:col]
        # find the innermost unclosed '(' on this line
        depth = 0
        open_idx = None
        for i in range(len(text) - 1, -1, -1):
            c = text[i]
            if c in ")]}":
                depth += 1
            elif c in "([{":
                if depth == 0:
                    if c == "(":
                        open_idx = i
                    break
                depth -= 1
        if open_idx is None:
            return None
        callee = trailing_expression(text[:open_idx].rstrip("$"))
        if not callee or not re.match(r"[A-Za-z_]", callee):
            return None
        args = text[open_idx + 1:]
        expr = callee + "(" + args
        try:
            if self.good is not None:
                code, ins, indent = self.splice(line, expr)
                script = self.script(code)
                sigs = script.get_signatures(ins + 1, len(indent) + len(expr))
            else:
                script = self.script(self.text)
                sigs = script.get_signatures(line + 1, col)
        except Exception:
            sigs = []
        use = self.use_at(line, open_idx - 1)
        if not sigs and use is not None:
            for external in self.resolver().definitions(self.path, use):
                if isinstance(external, External):
                    try:
                        sigs = jedi.Script(external.setup + "\n" + external.expr + "(" + args, project=self.project()).get_signatures()
                    except Exception:
                        pass
        if not sigs:
            return None
        signatures = []
        active = 0
        for sig in sigs[:5]:
            # (the signatures in the type stub can use names that only make sense there)
            params = [{"label": without_internal_names(p.to_string())} for p in sig.params]
            doc = sig.docstring(raw=True)
            signature = {"label": without_internal_names(sig.to_string()), "parameters": params}
            entry = docs.lookup(sig.name) if "__coconut__" in str(sig.module_path or "") else None
            if entry is not None:
                signature["documentation"] = {"kind": "markdown", "value": docs.format_entry(entry, include_example=False, max_chars=800)}
            elif doc:
                signature["documentation"] = {"kind": "plaintext", "value": doc}
            if sig.index is not None:
                signature["activeParameter"] = sig.index
                active = sig.index
            signatures.append(signature)
        return {"signatures": signatures, "activeSignature": 0, "activeParameter": active}

    def rename_locations(self, line, col, cancelled=None):
        """The name at a position and where it has to be changed to rename it, or raise ValueError if it can't be renamed, or if
        there's no way to tell whether that's everywhere."""
        use = self.use_at(line, col)
        if use is None or not use.name.isidentifier():
            raise ValueError("there's no name that can be renamed here")
        name = use.name
        if name.startswith("__") and name.endswith("__"):
            raise ValueError("can't rename special names")
        resolver = self.resolver(cancelled)
        targets, everywhere = resolver.reference_targets(self.path, use, rename=True)
        if not targets:
            if use.kind == REF:
                raise ValueError("can't rename {n!r}, since it isn't defined in this workspace".format(n=str(name)))
            raise ValueError("couldn't find where {n!r} is defined".format(n=str(name)))
        for target in targets:
            if isinstance(target, External) or target.path == resolver.builtins_path:
                raise ValueError("can't rename {n!r}, since it isn't defined in this workspace".format(n=str(name)))
            if target.binding is None:
                raise ValueError("can't rename modules")
            if target.path != self.path and not resolver.modules.in_workspace(target.path):
                raise ValueError("can't rename {n!r}, since it's defined outside of this workspace, in {p}".format(n=str(name), p=target.path))
        for target in targets:
            if resolver.is_attribute(target):
                for base in resolver.related(target)[1]:
                    if self.external_locations(External(base.setup, base.expr + "." + name)):
                        raise ValueError("can't rename {n!r}, since it overrides what {b} defines".format(n=str(name), b=external_name(base)))
                break
        _, uses, unsure, mixed = resolver.references(self.path, use, rename=True)
        if everywhere and not self.files.has_all:
            raise ValueError("can't rename {n!r}, since there are too many files in this workspace to look for it in".format(n=str(name)))
        if mixed:
            raise ValueError("can't rename {n!r}, since it could also be something else in {p}".format(n=str(name), p=describe_uses(mixed)))
        if unsure:
            raise ValueError("can't rename {n!r}, since there's no way to tell whether it's the same one in {p}".format(n=str(name), p=describe_uses(unsure)))
        locations = sorted_locations((path, found.line, found.col, found.col + len(name)) for path, found in uses if found.name == name)
        return name, locations


CASE_DEF_RE = re.compile(r"\s*(?:\w+\s+)*case\s+def\b")
CASE_RE = re.compile(r"(?:case|type)\s*\(")
VARIANT_RE = re.compile(r"(?:match\s+)?(?:data|union|class)\b")


def lines_in_block(lines, start, regex):
    """The line that starts a block and the ones in it (but not in blocks inside of it) that match regex."""
    return [lines[start].rstrip()] + [line for code in codes_in_block(lines, start, regex) for line in code.split("\n")]


def codes_in_block(lines, start, regex):
    """The code in the block that starts on a line (but not in blocks inside of it) that matches regex."""
    codes = []
    indent = leading_whitespace(lines[start])
    inner_indent = None
    for i, line in list(enumerate(lines))[start + 1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        line_indent = leading_whitespace(line)
        if len(line_indent) <= len(indent):
            break
        inner_indent = inner_indent or line_indent
        if line_indent == inner_indent and regex.match(line.lstrip()):
            codes.append(code_until(lines, i, 0, r"\Z"))
    return codes


def code_until(lines, line, col, ends):
    """The code from a position to the end of the line or brackets that it's in, or to the first match of ends before that that
    isn't in any other brackets."""
    code = []
    depth = 0
    token_regex = re.compile(r"[(\[{]|[)\]}]|" + ends)
    for i in range(line, len(lines)):
        text = lines[i]
        start = col if i == line else 0
        for m in token_regex.finditer(blank_strings_and_comments(text), start):
            if m.group() in ("(", "[", "{"):
                depth += 1
            elif m.group() in (")", "]", "}") and depth:
                depth -= 1
            elif not depth:
                return "\n".join(code + [text[start:m.start()].rstrip()])
        code.append(text[start:].rstrip())
        if not depth:
            break
    return "\n".join(code)


# what comes after the header of a function or class
HEADER_END = r":(?!=)|(?<![=!<>])=(?![=>])"


def blank_code(code):
    """Blank out the strings and comments in some code."""
    return "\n".join(map(blank_strings_and_comments, code.split("\n")))


def split_code(code):
    """Split code at the commas that aren't in any brackets (even ones that aren't closed) or strings."""
    parts = [""]
    depth = 0
    for char, blanked in zip(code, blank_code(code)):
        if blanked in "([{":
            depth += 1
        elif blanked in ")]}":
            depth -= 1
        if blanked == "," and not depth:
            parts.append("")
        else:
            parts[-1] += char
    return parts


def parse_signature(code):
    """Split the code for a signature, such as "f[T](x: T, *, y=1) -> T", into what's before the parameters, them, and what's after."""
    code = "\n".join(line[:len(blank_strings_and_comments(line).rstrip())] for line in code.split("\n"))
    start = end = len(code)
    depth = 0
    for i, char in enumerate(blank_code(code)):
        if char == "(" and not depth:
            start = i
        depth += (char in "([{") - (char in ")]}")
        if char == ")" and not depth:
            end = i
            break
    params = [" ".join(param.split()) for param in split_code(code[start + 1:end])]
    return code[:start].strip(), [param for param in params if param], " ".join(code[end + 1:].split())


def definition_code(lines, line, kind):
    """The code that says what something defined on a line is: the header of a function or class (with the cases of a case def, or
    the variants of a union), or all of a type statement."""
    if CASE_DEF_RE.match(lines[line]):
        shown = lines_in_block(lines, line, CASE_RE)
    elif kind == UNION:
        shown = lines_in_block(lines, line, VARIANT_RE)
    else:
        # (not the ':' or '=' that the body comes after)
        ends = r"\Z" if kind == TYPE else HEADER_END
        shown = code_until(lines, line, 0, ends).split("\n")
    if len(shown) > 12:
        shown = shown[:12] + ["..."]
    dedent = len(leading_whitespace(shown[0]))
    return "\n".join(text[dedent:] for text in shown)


def goto(script, line, col):
    return script.goto(line, col, follow_imports=True, follow_builtin_imports=False)


def sorted_locations(locations):
    """Sort locations by position, with the files in the order that they were first found in."""
    locations = list(OrderedDict.fromkeys(locations))
    order = dict((path, i) for i, path in reversed(list(enumerate(loc[0] for loc in locations))))
    return sorted(locations, key=lambda loc: (order[loc[0]],) + loc[1:])


def describe_uses(uses, limit=3):
    """A description of where some uses are."""
    places = ["{f}:{l}".format(f=os.path.basename(path), l=use.line + 1) for path, use in uses]
    places = list(OrderedDict.fromkeys(places))
    return ", ".join(places[:limit]) + (" and {n} more".format(n=len(places) - limit) if len(places) > limit else "")


_HEADER_IMPORT = "\nfrom coconut.__coconut__ import _coconut"  # (the one before it can be in an 'if TYPE_CHECKING:')
_TYPED_DATA_RE = re.compile(r'_coconut\.NamedTuple\("(\w+)", \[(.*)\]\)\)')


_LINE_COMMENTS_RE = re.compile(r"[ \t]*#\d+ \(line in Coconut source\)[ \t]*$", re.MULTILINE)


def jedi_friendly(code):
    """Rewrite compiled code (without changing its line structure) so jedi understands it better:
    jedi can infer fields of collections.namedtuple classes, but not through Coconut's '_coconut'
    alias or the functional NamedTuple form used for 'data' types. The line numbers in comments are left out so that
    adding or removing a line only changes one place, which is all that jedi then parses again."""
    code = _LINE_COMMENTS_RE.sub("", code)
    if _HEADER_IMPORT not in code:
        return code
    code = code.replace(_HEADER_IMPORT, "\nimport collections as _coconut_ls_collections; " + _HEADER_IMPORT.lstrip(), 1)
    code = code.replace("_coconut.collections.namedtuple(", "_coconut_ls_collections.namedtuple(")

    def typed(m):
        fields = re.findall(r'\("(\w+)", ', m.group(2))
        return '_coconut_ls_collections.namedtuple("{n}", {f}))'.format(n=m.group(1), f=repr(tuple(fields)))

    return _TYPED_DATA_RE.sub(typed, code)


def forget_parsed(max_age, keep=()):
    """Have jedi forget the files that it hasn't used for max_age seconds, other than the ones in keep and the ones that come with it, which
    takes a lot less memory, and get whether there were any. (It writes what it parses to disk, which it can read again a lot faster than it
    can parse it.)"""
    forgotten = False
    if jedi is None:
        return forgotten
    try:
        from parso.cache import parser_cache
        kept_dir = os.path.join(os.path.dirname(os.path.abspath(jedi.__file__)), "")
        oldest = time.time() - max_age
        for items in parser_cache.values():
            for item in items.values():
                if not hasattr(item, "coconut_seen"):
                    # (what's read from disk has when it was last used by whatever wrote it there)
                    item.coconut_seen, item.last_used = True, time.time()
            for path in [path for path, item in items.items() if item.last_used < oldest and path is not None and str(path) not in keep and not str(path).startswith(kept_dir)]:
                del items[path]
                forgotten = True
    except Exception:  # (it isn't part of what jedi and parso document)
        pass
    return forgotten


def escape_docstring(doc):
    """Escape a Python docstring for display as Markdown (e.g. so __x__ isn't rendered as bold),
    leaving `code spans` and indented/fenced code alone."""
    out = []
    in_fence = False
    for line in doc.split("\n"):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence or line.startswith("    ") or line.lstrip().startswith(">>>"):
            out.append(line)
            continue
        parts = re.split(r"(`[^`]*`)", line)
        for i in range(0, len(parts), 2):
            parts[i] = re.sub(r"([_<>\\])", r"\\\1", parts[i])
        out.append("".join(parts))
    return "\n".join(out)


def without_internal_names(code):
    """Leave out of some compiled code, or of Coconut's type stub, the names that things are only under there."""
    return re.sub(r"\b_coconut_union_|\b_coconut\.(?:typing\.)?|\b_t\.", "", code)


def inferred_types(script, line, col):
    """The names of the types that jedi thinks what's at the given position can have."""
    try:
        return list(OrderedDict.fromkeys(without_internal_names(t.name) for t in script.infer(line, col)[:3]))
    except Exception:
        return []


def format_jedi_name(n, script=None, line=None, col=None):
    """Markdown hover text for a jedi Name."""
    header = None
    try:
        if n.type in ("function", "class"):
            sigs = n.get_signatures()
            if sigs:
                prefix = "class " if n.type == "class" else "def "
                header = "\n".join(prefix + s.to_string() for s in sigs[:3])
        if header is None:
            if n.type == "module":
                header = "module " + (n.full_name or n.name)
            elif n.type in ("instance", "statement", "param"):
                types = [] if script is None else inferred_types(script, line, col)
                header = n.name + (": " + " | ".join(types) if types else "")
                if n.type == "param":
                    header = "(parameter) " + header
                elif n.type == "statement":
                    header = "(variable) " + header
            else:
                header = n.description
    except Exception:
        header = n.name
    header = without_internal_names(header)
    docstring = ""
    try:
        docstring = n.docstring(raw=True) if n.type != "module" else n.docstring(raw=True).split("\n\n")[0]
    except Exception:
        pass
    parts = ["```python\n" + header + "\n```"]
    if docstring and docstring.strip() != header.strip():
        parts.append(escape_docstring(docstring.strip()))
    return "\n\n".join(parts)


def coconut_stub_file():
    """The type stub that has Coconut's built-ins in it (or None)."""
    for directory in (base_stub_dir, installed_stub_dir):
        path = os.path.join(directory, "__coconut__", "__init__.pyi")
        if os.path.isfile(path):
            return path
    return None


def coconut_source_for(py_path):
    """The Coconut source file a compiled .py file came from, if it still exists: the one that the file says it was compiled
    from, which can be in a different directory, or else one next to it."""
    from coconut.tracebacks import get_coconut_source_path
    source_path = get_coconut_source_path(py_path)
    if source_path is not None:
        return source_path
    base = os.path.splitext(py_path)[0]
    for ext in COCONUT_EXTENSIONS:
        if os.path.exists(base + ext):
            return base + ext
    return None


def map_into_coconut_file(py_path, coco_path, py_line, name):
    """Map a line of a compiled .py file to its .coco source: (coco_path, line, start, end)."""
    try:
        with open(coco_path, encoding=source_encoding(coco_path)) as f:
            coco_text = f.read()
    except (OSError, UnicodeDecodeError):
        return coco_path, 0, 0, 0
    coco_lines = split_lines(coco_text)
    try:
        with open(py_path, encoding="utf-8") as f:
            py_text = f.read()
        line_map = parse_line_map(py_text)
    except (OSError, UnicodeDecodeError):
        line_map = []
    src = line_map[py_line] if 0 <= py_line < len(line_map) else None
    if src is not None and not 0 <= src < len(coco_lines):
        src = None
    if src is not None:
        occ = word_occurrences(coco_lines[src], name)
        if occ:
            return coco_path, src, occ[0], occ[0] + len(name)
    defn = find_definition_in_text(coco_text, name)
    if defn is not None:
        return coco_path, defn[0], defn[1], defn[1] + len(name)
    # (such as for a module itself, which starts at the beginning of the file)
    return coco_path, src or 0, 0, 0

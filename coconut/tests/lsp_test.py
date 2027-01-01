#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Tests for the Coconut language server (coconut --lsp), its CLI, and its MCP server.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import gc
import json
import os
import random
import re
import warnings
import subprocess
import sys
import textwrap
import threading
import time
import weakref

import pytest

if sys.version_info < (3, 8):
    pytest.skip("the language server requires Python 3.8+", allow_module_level=True)

import importlib.machinery  # noqa: E402
import importlib.util  # noqa: E402
import queue  # noqa: E402
from pathlib import Path  # noqa: E402

from coconut.lsp import docs  # noqa: E402
from coconut.lsp.cli import Engine  # noqa: E402
from coconut.lsp.compiler import compile_coconut, repair_source  # noqa: E402
from coconut.lsp.intel import Analyzer, jedi_available  # noqa: E402
from coconut.lsp.notebook import Cell  # noqa: E402
from coconut.lsp.refactor import Refactorer  # noqa: E402
from coconut.lsp import resolve  # noqa: E402
from coconut.lsp.resolve import Cancelled  # noqa: E402
from coconut.lsp.scopes import FileScopes, Reader  # noqa: E402
from coconut.lsp.sourcemap import CompiledDocument, LineDiff, blank_strings_and_comments, word_occurrences  # noqa: E402
from coconut.lsp.uris import path_to_uri, uri_to_path  # noqa: E402
from coconut.lsp.server import to_text_edits  # noqa: E402
from coconut.api import get_state, parse, setup  # noqa: E402
from coconut.util import python_module_argv  # noqa: E402


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

SERVER_CMD = [sys.executable, "-m", "coconut.lsp"]

# (what isn't found in time is left out, and other tests can keep the computer busy)
resolve.INFER_TIME = 30


def server_cmd_with_time(seconds):
    """What starts the server with the given number of seconds for finding what names are, whatever else the computer is doing."""
    code = "from coconut.lsp import resolve, semantic, server; semantic.MAX_RESOLVE_TIME = resolve.INFER_TIME = {time}; server.main()"
    return [sys.executable, "-c", code.format(time=seconds)]


try:
    import pyflakes  # noqa: F401
except ImportError:
    HAS_PYFLAKES = False
else:
    HAS_PYFLAKES = True


class LspClient(object):

    def __init__(self, root, init_options=None, cmd=None, cwd=None, env=None, capabilities=None):
        self.requested = queue.Queue()  # the methods of the requests that the server has made
        self.proc = subprocess.Popen(
            cmd or SERVER_CMD,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.next_id = 0
        self.responses = {}
        self.notifications = queue.Queue()
        self.cond = threading.Condition()
        self.reader = threading.Thread(target=self._read)
        self.reader.daemon = True
        self.reader.start()
        self.stderr_lines = []
        self.err_reader = threading.Thread(target=self._read_err)
        self.err_reader.daemon = True
        self.err_reader.start()
        self.root = root
        self.init_result = self.request("initialize", {
            "processId": os.getpid(),
            "rootUri": self.uri(root),
            "workspaceFolders": [{"uri": self.uri(root), "name": "root"}],
            "capabilities": capabilities or {},
            "initializationOptions": init_options or {},
        })
        self.notify("initialized", {})

    @staticmethod
    def uri(path):
        from coconut.lsp.uris import path_to_uri
        return path_to_uri(path)

    def _read_err(self):
        for line in self.proc.stderr:
            self.stderr_lines.append(line.decode("utf-8", "replace"))

    def _read(self):
        stream = self.proc.stdout
        while True:
            headers = {}
            while True:
                line = stream.readline()
                if not line:
                    return
                line = line.decode("ascii").strip()
                if not line:
                    break
                key, value = line.split(":", 1)
                headers[key.lower()] = value.strip()
            body = stream.read(int(headers["content-length"]))
            msg = json.loads(body.decode("utf-8"))
            if "id" in msg and "method" not in msg:
                with self.cond:
                    self.responses[msg["id"]] = msg
                    self.cond.notify_all()
            elif "id" in msg:
                # server -> client request: answer with null
                self._send({"jsonrpc": "2.0", "id": msg["id"], "result": None})
                self.requested.put(msg["method"])
            else:
                self.notifications.put(msg)

    def _send(self, msg):
        body = json.dumps(msg).encode("utf-8")
        self.proc.stdin.write(b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body)
        self.proc.stdin.flush()

    def request(self, method, params, timeout=60):
        self.next_id += 1
        msg_id = self.next_id
        self._send({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params})
        with self.cond:
            ok = self.cond.wait_for(lambda: msg_id in self.responses, timeout)
        if not ok:
            raise AssertionError("timed out waiting for " + method + "\nstderr:\n" + "".join(self.stderr_lines))
        response = self.responses.pop(msg_id)
        if "error" in response:
            raise LspError(response["error"])
        return response.get("result")

    def notify(self, method, params):
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def wait_notification(self, method, predicate=None, timeout=60):
        import time
        deadline = time.time() + timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise AssertionError("timed out waiting for " + method + "\nstderr:\n" + "".join(self.stderr_lines))
            try:
                msg = self.notifications.get(timeout=remaining)
            except queue.Empty:
                continue
            if msg["method"] == method and (predicate is None or predicate(msg["params"])):
                return msg["params"]

    def open(self, path, text, version=1):
        uri = self.uri(path)
        self.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "coconut", "version": version, "text": text}})
        return uri

    def change(self, uri, text, version):
        self.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": version}, "contentChanges": [{"text": text}]})

    def diagnostics(self, uri, version=None, timeout=60):
        return self.wait_notification(
            "textDocument/publishDiagnostics",
            lambda p: p["uri"] == uri and (version is None or p.get("version") == version),
            timeout,
        )["diagnostics"]

    def close(self):
        try:
            self.request("shutdown", None, timeout=10)
            self.notify("exit", None)
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()


class LspError(Exception):
    def __init__(self, error):
        super(LspError, self).__init__(error.get("message"))
        self.error = error


# -----------------------------------------------------------------------------------------------------------------------
# LANGUAGE SERVER TESTS:
# -----------------------------------------------------------------------------------------------------------------------

MAIN = textwrap.dedent('''\
    import os
    from helpers import double

    data Point(x, y):
        def norm(self) = (self.x**2 + self.y**2)**0.5

    def add(a, b) = a + b

    match def fact(0) = 1
    addpattern def fact(n) = n * fact(n - 1)

    result = [1, 2, 3] |> map$(x => x * 2) |> list
    p = Point(1, 2)
    print(p.norm(), os.path.join("a", "b"), result |> fmap$(double), add(1, 2))
''')

HELPERS = textwrap.dedent('''\
    def double(x) = x * 2

    def triple(x) = x * 3
''')


def pos(text, line, needle, offset=0, nth=0):
    """Position of the nth occurrence of needle on (0-based) line, plus offset."""
    src = text.splitlines()[line]
    idx = -1
    for _ in range(nth + 1):
        idx = src.index(needle, idx + 1)
    return {"line": line, "character": idx + offset}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("proj")
    (root / "main.coco").write_text(MAIN)
    (root / "helpers.coco").write_text(HELPERS)
    return str(root)


@pytest.fixture(scope="module")
def client(project):
    c = LspClient(project)
    yield c
    c.close()


@pytest.fixture(scope="module")
def main_uri(client, project):
    uri = client.open(os.path.join(project, "main.coco"), MAIN)
    diags = client.diagnostics(uri)
    assert [d for d in diags if d["severity"] == 1] == []
    return uri


def td(uri):
    return {"uri": uri}


def rng(start_line, start_col, end_line, end_col):
    return {"start": {"line": start_line, "character": start_col}, "end": {"line": end_line, "character": end_col}}


def test_capabilities(client):
    caps = client.init_result["capabilities"]
    for cap in ("hoverProvider", "completionProvider", "definitionProvider", "referencesProvider",
                "documentSymbolProvider", "workspaceSymbolProvider", "renameProvider", "signatureHelpProvider",
                "declarationProvider", "typeDefinitionProvider", "implementationProvider"):
        assert caps[cap]


def test_syntax_error_diagnostic(client, project):
    text = "x = 1\ny = (1 +\nz = 3\n"
    uri = client.open(os.path.join(project, "broken.coco"), text)
    diags = client.diagnostics(uri)
    errors = [d for d in diags if d["severity"] == 1]
    assert len(errors) == 1
    assert "unclosed" in errors[0]["message"]
    assert errors[0]["range"]["start"] == {"line": 1, "character": 4}
    # fix it: diagnostics clear
    client.change(uri, "x = 1\ny = (1 + 2)\nz = 3\n", 2)
    assert [d for d in client.diagnostics(uri, version=2) if d["severity"] == 1] == []


def test_all_syntax_errors(client, project):
    text = "x = 1 +\ndef f(y):\n    return y\nz = 5 5\na = (1\nb = f(z)\nc = 2 *\n"
    uri = client.open(os.path.join(project, "all_broken.coco"), text)

    def error_lines(diags):
        return [d["range"]["start"]["line"] for d in diags if d["severity"] == 1]

    def wait_for_errors(version, lines):
        """Wait for the errors to be on exactly these lines, returning the lines of the ones that were shown before that."""
        shown = []
        while True:
            shown.append(error_lines(client.diagnostics(uri, version=version)))
            if shown[-1] == lines:
                return shown[:-1]

    # the first one that's found is shown without waiting for the rest
    assert wait_for_errors(1, [0, 3, 4, 6]) == [[4]]
    # the rest stay while they're being looked for again
    text = "# comment\n" + text.replace("5 5", "5")
    client.change(uri, text, 2)
    assert wait_for_errors(2, [1, 5, 7]) == [[5, 1, 7]]
    # and go away once they're all fixed
    text = text.replace("1 +", "1").replace("(1", "1").replace("2 *", "2")
    client.change(uri, text, 3)
    assert wait_for_errors(3, []) == []
    # nothing but the first one is looked for if there's only one
    client.change(uri, text + "d = 5 5\n", 4)
    assert wait_for_errors(4, [8]) == []


def test_lint_diagnostics(client, project):
    text = "import sys\ndef f(x) = x + undefined_name\ndef g():\n    unused_local = 3\n    return 1\n"
    uri = client.open(os.path.join(project, "lint.coco"), text)
    diags = client.diagnostics(uri)
    messages = [d["message"] for d in diags]
    assert any("sys" in m and "unused" in m for m in messages)
    assert any("undefined_name" in m for m in messages)
    if HAS_PYFLAKES:  # (pyflakes comes with coconut[lsp] on Python 3.9+; the checks above are Coconut's own)
        assert any("unused_local" in m for m in messages)
    undefined = [d for d in diags if "undefined_name" in d["message"]][0]
    assert undefined["range"]["start"] == {"line": 1, "character": 15}
    # code actions: remove the unused import / suppress with NOQA
    unused = [d for d in diags if "sys" in d["message"]][0]
    actions = client.request("textDocument/codeAction", {
        "textDocument": td(uri), "range": unused["range"], "context": {"diagnostics": [unused]},
    })
    titles = [a["title"] for a in actions]
    assert "Remove unused import 'sys'" in titles
    # (and an unnecessary from __future__ import)
    future_text = "from __future__ import division  # old\nx = 1\n"
    future_uri = client.open(os.path.join(project, "future_import.coco"), future_text)
    future_diag, = [d for d in client.diagnostics(future_uri) if "__future__" in d["message"]]
    assert future_diag.get("tags") == [1], future_diag  # (DiagnosticTag.Unnecessary, which editors show faded out)
    actions = client.request("textDocument/codeAction", {
        "textDocument": td(future_uri), "range": future_diag["range"], "context": {"diagnostics": [future_diag]},
    })
    remove_future, = [a for a in actions if a["title"] == "Remove unnecessary from __future__ import"]
    assert apply_edits(future_text, remove_future["edit"]["changes"][future_uri]) == "x = 1\n"
    #  (but keeping annotations, which does something)
    annotations_text = "from __future__ import annotations, division  # old\nx = 1\n"
    annotations_uri = client.open(os.path.join(project, "future_annotations_import.coco"), annotations_text)
    annotations_diag, = [d for d in client.diagnostics(annotations_uri) if "__future__" in d["message"]]
    assert "tags" not in annotations_diag, annotations_diag
    actions = client.request("textDocument/codeAction", {
        "textDocument": td(annotations_uri), "range": annotations_diag["range"], "context": {"diagnostics": [annotations_diag]},
    })
    fixed_texts = [apply_edits(annotations_text, a["edit"]["changes"][annotations_uri]) for a in actions if a["kind"] == "quickfix" and "NOQA" not in a["title"]]
    assert fixed_texts == ["from __future__ import annotations  # old\nx = 1\n"], actions
    # (and an unused import of a custom operator, which is the whole 'operator <op>')
    for op_name, op_text, op_start, op_end, op_removed in (
        ("operator_import.coco", "from ops import operator $$  # dollars\nx = 1\n", 16, 27, "x = 1\n"),
        ("operator_list_import.coco", "from ops import operator %%, operator $$, y  # dollars\nx = y %% 1\n", 29, 40, "from ops import operator %%, y  # dollars\nx = y %% 1\n"),
    ):
        op_uri = client.open(os.path.join(project, op_name), op_text)
        op_diag, = [d for d in client.diagnostics(op_uri) if d.get("source") == "coconut" and "unused import" in d["message"]]
        assert "custom operator '$$'" in op_diag["message"] and op_diag.get("tags") == [1], op_diag
        assert op_diag["range"] == {"start": {"line": 0, "character": op_start}, "end": {"line": 0, "character": op_end}}, op_diag
        actions = client.request("textDocument/codeAction", {
            "textDocument": td(op_uri), "range": op_diag["range"], "context": {"diagnostics": [op_diag]},
        })
        remove_op, = [a for a in actions if a["title"] == "Remove unused import of operator '$$'"]
        assert apply_edits(op_text, remove_op["edit"]["changes"][op_uri]) == op_removed
    # (and one of several imports, or one in brackets, which other lines and comments are left alone around)
    for i, (import_text, name, removed) in enumerate((
        ("import sys, json\njson\n", "sys", "import json\njson\n"),
        ("import json, os.path as p  # both\njson\n", "p", "import json  # both\njson\n"),
        ("from os import (\n    getcwd,\n    listdir,  # old\n    path,\n)\n(getcwd, path)\n", "listdir", "from os import (\n    getcwd,\n    path,\n)\n(getcwd, path)\n"),
        ("from os import (getcwd, path as p)\ngetcwd\n", "p", "from os import (getcwd)\ngetcwd\n"),
        ("from os import (\n    getcwd,\n)\nx = 1\n", "getcwd", "x = 1\n"),
        ("def f():\n    import sys\nf()\n", "sys", "def f():\n    pass\nf()\n"),
    )):
        import_uri = client.open(os.path.join(project, "unused_import_{i}.coco".format(i=i)), import_text)
        found = [d for d in client.diagnostics(import_uri) if "'" + name + "'" in d["message"] or "as " + name + "'" in d["message"]]
        assert found, (import_text, client.diagnostics(import_uri))
        actions = client.request("textDocument/codeAction", {
            "textDocument": td(import_uri), "range": found[0]["range"], "context": {"diagnostics": found[:1]},
        })
        remove, = [a for a in actions if a["title"] == "Remove unused import '" + name + "'"]
        assert apply_edits(import_text, remove["edit"]["changes"][import_uri]) == removed
    noqa = [d for d in diags if d.get("source") == "coconut" and "NOQA" in d["message"]]
    if noqa:
        actions = client.request("textDocument/codeAction", {
            "textDocument": td(uri), "range": noqa[0]["range"], "context": {"diagnostics": [noqa[0]]},
        })
        assert any(a["title"] == "Suppress with # NOQA" for a in actions)


def text_edits(edits):
    """(start line, start column, end line, end column, new text)s as LSP edits."""
    return [{"range": rng(*edit[:4]), "newText": edit[4]} for edit in edits]


SHAPES = """from dataclasses import dataclass
from enum import Enum

union Shape:
    data Circle(radius: float)
    data Rect(width: float, height: float)
    data Poly(*points)

match data Pair([a, b], int(c))

union Tree[T]:
    data Leaf(value: T)
    data Node(left: Tree[T], right: Tree[T])
    data Empty()

class Color(Enum):
    RED = 1
    GREEN = 2

type Token = Leaf[int] | Pair | None
"""

# (code after SHAPES, what each action is called, and what the cases that they add are, each going at the ¦ in the code)
MISSING_CASES = (
    # match statements, whose new cases are like the others
    ("""def area(shape: Shape) -> float:
    match shape:
        case Circle(r):
            return 3 * r
        case Rect(0, _):
            return 0
¦    return 1
""", "Add the missing cases Rect(width, height) and Poly(*points)", """        case Rect(width, height):
            raise NotImplementedError
        case Poly(*points):
            raise NotImplementedError
"""),
    ("""def name(tree):
    match tree:
        case Leaf(_): return "leaf"

        case Node(_, _): return "node"
            # (with a comment)
¦

x = 1
""", "Add the missing case Empty()", """
        case Empty(): raise NotImplementedError
"""),
    # match expressions
    ("""def name(tree: Tree[int]) = match tree:
    case Leaf(0) = "zero"
    case Node(Leaf(_), right) = "node"
    case Empty() = "empty"
¦""", "Add the missing cases Leaf(value), Node(Node(left, right), right2) and Node(Empty(), right)", """    case Leaf(value) = (raise)(NotImplementedError())
    case Node(Node(left, right), right2) = (raise)(NotImplementedError())
    case Node(Empty(), right) = (raise)(NotImplementedError())
"""),
    # case defs (which need a \\ to use the names of built-ins)
    ("""case def push:
    type(\\open: Tree[int], id: int) -> int
    case(Leaf(\\input), _) = \\input
¦""", "Add the missing case(Node(left, right), \\id) and case(Empty(), \\id)", """    case(Node(left, right), \\id) = (raise)(NotImplementedError())
    case(Empty(), \\id) = (raise)(NotImplementedError())
"""),
    ("""case def scale:
    type(shape: Shape, by: float) -> Shape
    case(Circle(r), by) = Circle(r * by)
    case(Rect(w, h), by) =
        Rect(w * by, h * by)
¦
x = 1
""", "Add the missing case(Poly(*points), by)", """    case(Poly(*points), by) =
        (raise)(NotImplementedError())
"""),
    ("""class Painter:
    async case def name:
        type(self, shape: Shape) -> str
        case(self, Circle(_)) = "circle"
        case(self, Rect(_, _)) = "rect"
¦
    async def color(self, color: Color) -> str = match color:
        case Color.RED = "red"
        case Color.GREEN =
            "green"
""", "Add the missing case(self, Poly(*points))", """        case(self, Poly(*points)) = (raise)(NotImplementedError())
"""),
    ("""class Painter:
    async def color(self, color: Color) -> str = match color:
        case Color.RED =
            red = "red"
            red
¦""", "Add the missing case Color.GREEN", """        case Color.GREEN =
            (raise)(NotImplementedError())
"""),
    ("""class Painter:
    case def paint:
        type(self, color: Color, shape: Shape?) -> None

        case(self, Color.RED, Circle(r)):
            print(r)

        case(self, Color.GREEN, _):
            pass
¦""", "Add the missing case(self, Color.RED, Rect(width, height)), case(self, Color.RED, Poly(*points)) and case(self, Color.RED, None)", """
        case(self, Color.RED, Rect(width, height)):
            raise NotImplementedError

        case(self, Color.RED, Poly(*points)):
            raise NotImplementedError

        case(self, Color.RED, None):
            raise NotImplementedError
"""),
    # (without a type, only what the cases have in common says what it is)
    ("""case def is_red:
    case(Color.RED) = True
¦""", "Add the missing case(Color.GREEN)", """    case(Color.GREEN) = (raise)(NotImplementedError())
"""),
    # type aliases, and data types with patterns
    ("""def describe(token: Token):
    match token:
        case Leaf(n): print(n)
¦""", "Add the missing cases Pair(a, b, c) and None", """        case Pair(a, b, c): raise NotImplementedError
        case None: raise NotImplementedError
"""),
    # several things at once, and a last case that's only there for type checkers
    ("""from typing import Literal, assert_never

def both(left: Literal["a", "b"], right: bool):
    match left, right:
        case 'a', True:
            print(1)
        case 'b', _:
            print(2)
¦        case unreachable:
            assert_never(unreachable)
""", "Add the missing case 'a', False", """        case 'a', False:
            raise NotImplementedError
"""),
    # names that something else uses aren't bound
    ("""def area(shape: Shape, width: int):
    match shape:
        case Circle(_) | Poly(*_):
            pass
¦    print(width)
""", "Add the missing case Rect(width2, height)", """        case Rect(width2, height):
            raise NotImplementedError
"""),
    # not patterns
    ("""def area(shape: Shape):
    match shape:
        case not (Circle(_) | Poly(*_)) as other:
            return other
        case Circle(_):
            return shape
¦""", "Add the missing case Poly(*points)", """        case Poly(*points):
            raise NotImplementedError
"""),
    ("""def area(shape: Shape?):
    match shape:
        case not None as shape:
            return shape
¦""", "Add the missing case None", """        case None:
            raise NotImplementedError
"""),
    ("""def area(shape: Shape?):
    match shape:
        case not Circle(0):
            return shape
        case Circle(_):
            return 0
""", None, None),
    # nothing is missing, or it can't be known
    ("""def area(shape: Shape):
    match shape:
        case Circle(_) | Poly(*_):
            pass
        case Rect(_, _):
            pass
""", None, None),
    ("""def area(shape: Shape):
    match shape:
        case Circle(_):
            pass
        case other if other:
            pass
        case _:
            pass
""", None, None),
    ("""def area(shape):
    match shape:
        case Circle(_):
            pass
    else:
        pass
""", None, None),
    ("""def area(shape: Shape):
    if shape `isinstance` Circle:
        return 1
    match shape:
        case Rect(_, _):
            return 2
        case Poly(_, *_) | Poly():
            return 3
""", None, None),
    ("""def first(xs):
    match xs:
        case [x, *_]:
            return x
""", None, None),
    ("""def first(value: Shape | list[int], unknown: Missing):
    match value:
        case Circle(_) | Poly(*_) | Rect(_, _) | list():
            return value
    match unknown:
        case 1:
            return value
""", None, None),
)


@pytest.mark.parametrize("code,title,added", MISSING_CASES)
def test_missing_cases(tmp_path, code, title, added):
    path = str(tmp_path / "shapes.coco")
    text = SHAPES + "\n" + code.replace("¦", "")
    found = Analyzer(path, text, workspace_roots=[str(tmp_path)]).missing_cases()
    if title is None:
        assert found == []
        return
    (found_title, _, edits), = found
    assert found_title == title
    fixed = apply_edits(text, text_edits(edits))
    assert fixed == SHAPES + "\n" + code.replace("¦", added)
    # the result compiles, and nothing's missing from it
    assert compile_coconut(fixed)["compiled"] is not None
    assert Analyzer(path, fixed, workspace_roots=[str(tmp_path)]).missing_cases() == []


def test_missing_case_actions(client, project):
    write_files(Path(project), {
        "geometry/__init__.coco": "", "geometry/shapes.coco": SHAPES, "geometry/colors.coco": "from geometry.shapes import Color as Colour\n",
    })
    text = """from geometry.shapes import Circle, Shape
from geometry.colors import Colour
import geometry.shapes as shapes

def area(😀: Shape) -> float:
    match 😀:
        case Circle(r):
            return 3 * r

case def is_red:
    type(color: Colour) -> bool
    case(Colour.RED) = True

def size(tree: shapes.Tree) = match tree:
    case shapes.Leaf(_) = 1
    case shapes.Node(l, r) = size(l) + size(r)""".replace("😀", "shape")
    uri = client.open(os.path.join(project, "imported_shapes.coco"), text)

    def actions(line, diagnostics=(), **context):
        found = client.request("textDocument/codeAction", {
            "textDocument": td(uri), "range": rng(line, 4, line, 4), "context": dict(context, diagnostics=list(diagnostics)),
        })
        return [action for action in found if action["title"].startswith("Add the missing")]

    assert "refactor.rewrite" in client.init_result["capabilities"]["codeActionProvider"]["codeActionKinds"]
    # (from the first line of the block or of one of its cases, but not from what's in them, and importing what isn't yet)
    for line in (5, 6):
        action, = actions(line)
        assert action["title"] == "Add the missing cases Rect(width, height) and Poly(*points)" and action["kind"] == "refactor.rewrite"
        assert apply_edits(text, action["edit"]["changes"][uri]) == text.replace("import Circle, Shape", "import Circle, Poly, Rect, Shape").replace("return 3 * r\n", """return 3 * r
        case Rect(width, height):
            raise NotImplementedError
        case Poly(*points):
            raise NotImplementedError
""")
    assert actions(4) == actions(7) == []
    action, = actions(10)
    assert apply_edits(text, action["edit"]["changes"][uri]) == text.replace("= True\n", "= True\n    case(Colour.GREEN) = (raise)(NotImplementedError())\n")
    # (at the end of a file, without a newline)
    action, = actions(13)
    assert apply_edits(text, action["edit"]["changes"][uri]) == text + "\n    case shapes.Empty() = (raise)(NotImplementedError())"
    # it's a quick fix if a type checker says that they're missing
    diagnostic = {"range": rng(5, 4, 5, 9), "severity": 1, "source": "pyright", "message": "not every union variant is handled (unhandled: Poly | Rect)"}
    action, = actions(5, [diagnostic])
    assert action["kind"] == "quickfix" and action["diagnostics"] == [diagnostic]
    assert actions(5, only=["source.organizeImports"]) == actions(5, only=["quickfix"]) == []
    assert len(actions(5, only=["refactor"])) == len(actions(5, [diagnostic], only=["quickfix"])) == 1


# (the selection is between « and », or the cursor is at |; each function that's called logs its call, which has to stay the same)
REFACTORINGS = [
    # rewriting nested calls as a pipeline, and back
    ("def main(xs) = f(|map((.*2), xs))", "Rewrite as a pipeline", "def main(xs) = xs |> map$(.*2) |> f"),
    ("def main(xs) = g(f(xs, 1), k=2).real + «f(g(1))»", "Rewrite as a pipeline", "def main(xs) = g(f(xs, 1), k=2).real + (1 |> g |> f)"),
    # (evaluation order stays the same: what's given to a partial is evaluated after what's piped into it, unless there's a ? in it)
    ("def main(xs) = f(|xs[0], g(xs[1]), *xs)", "Rewrite as a pipeline", None),
    ("def main(xs) = f(|g(xs[1]), 1, 2)", "Rewrite as a pipeline", "def main(xs) = xs[1] |> g |> f$(?, 1, 2)"),
    ("def main(xs) = f(|g(xs[1]), xs[0])", "Rewrite as a pipeline", None),
    ("def main(xs) = xs |> |f$(1, k=3) |> g", "Rewrite as nested calls", "def main(xs) = g(f(1, xs, k=3))"),
    ("def main(xs) = 1 + (xs |*> |f$(g(1)) |> .real)", "Rewrite as nested calls", "def main(xs) = 1 + f(g(1), *xs).real"),
    ("def main(xs) = xs[0] if xs else 1 |> |f", "Rewrite as nested calls", "def main(xs) = xs[0] if xs else f(1)"),
    ("def main(xs) = f(1) |> |f$(?, g(2))", "Rewrite as nested calls", None),
    ("def main(xs) = xs |> |(x => f(x))", "Rewrite as nested calls", None),
    # (this section would need its own parentheses)
    ("def main(xs) = xs |> |filter$(. matches 1) |> list", "Rewrite as nested calls", None),
    # (comments are kept, or nothing's offered)
    ("def main(xs) = f(  # this\n    |g(1))", "Rewrite as a pipeline", None),
    # extracting a variable
    ("def main(xs):\n    if xs:\n        return f(1, «xs[0] + 2 *\n            xs[1]»)  # why", "Extract variable", """\
def main(xs):
    if xs:
        value = (xs[0] + 2 *
            xs[1])
        return f(1, value)  # why"""),
    ("def main(xs) = f(«g(xs)», 2)", "Extract variable", "def main(xs) =\n    value = g(xs)\n    f(value, 2)"),
    ("def main(xs) = f((«x => g(x)»)(1))", "Extract variable", "def main(xs) =\n    value = x => g(x)\n    f((value)(1))"),
    ("def main(xs):\n    value = 1\n    return f(value + «xs[0]»)", "Extract variable", "def main(xs):\n    value = 1\n    value2 = xs[0]\n    return f(value + value2)"),
    # (but not if it'd be evaluated earlier than something that matters, more or less often, or somewhere else)
    ("def main(xs) = f(g(1), «g(2)»)", "Extract variable", None),
    ("def main(xs) = f((y := 1), «(y, 2)»)", "Extract variable", None),
    ("def main(xs) = xs |> f |> (. + «xs[0]»)", "Extract variable", None),
    ("def main(xs) = f(1 if xs else «g(2)»)", "Extract variable", None),
    ("def main(xs):\n    async def g(x) = await «f(x)»\n    return 1", "Extract variable", None),
    ("def main(xs):\n    match xs:\n        case «list(y)»:\n            match y:\n                case [z]: return f(z)", "Extract variable", None),
    ("def main(xs) = xs and «g(2)»", "Extract variable", None),
    ("def main(xs):\n    while f(«g(xs)») > 100: pass", "Extract variable", None),
    ("def main(xs) = [«g(x)» for x in xs]", "Extract variable", None),
    ("def main(xs) = (x => «g(x)»)(1)", "Extract variable", None),
    ("def main(xs) = 1 + «2 + f»(3)", "Extract variable", None),
    # (or if it's what a comment says to ignore something about)
    ("def main(xs):\n    return f(«xs[0]»)  # type: ignore[index]", "Extract variable", None),
    # extracting a function from an expression
    ("# main\ndef main(xs):\n    n = f(1)\n    return g(«xs[0] * n - len(xs)»)", "Extract function", """\
def new_function(xs, n) = xs[0] * n - len(xs)


# main
def main(xs):
    n = f(1)
    return g(new_function(xs, n))"""),
    ("def main(xs) = [«f(x, xs[0])» for x in xs]", "Extract function", "def new_function(x, xs) = f(x, xs[0])\n\n\ndef main(xs) = [new_function(x, xs) for x in xs]"),
    ("def main(xs) = f(sum(x + i for i, x in «enumerate(xs)»), 2)", "Extract function", "def new_function(xs) = enumerate(xs)\n\n\ndef main(xs) = f(sum(x + i for i, x in new_function(xs)), 2)"),
    ("def main(xs) = f(sum(x + i for i, «x in enumerate(xs)»), 2)", "Extract function", None),
    ("def main(xs):\n    y = f(z) where:\n        «z = g(xs)»\n    return y", "Extract function", None),
    ("def main(xs):\n    data P(x)\n    p = P(xs)\n    assert xs is xs and «p `.x = 2` == P(2)»", "Extract function", """\
def new_function(p, P) = p `.x = 2` == P(2)


def main(xs):
    data P(x)
    p = P(xs)
    assert xs is xs and new_function(p, P)"""),
    ('def main(xs) = xs |> map$(str) |> filter$(. not matches "1" | «"2" + _») |> list', "Extract function", None),
    ("operator >>-\ndef x >>- h = h(x)\ndef main(xs) = list«»(xs >>- y => map(f, y))", "Rewrite as a pipeline", None),
    ("operator >>-\ndef x >>- h = h(x)\ndef main(xs) = «list(sorted(xs >>- y => map(f, y)))»", "Rewrite as a pipeline", "operator >>-\ndef x >>- h = h(x)\ndef main(xs) = (xs >>- y => map(f, y)) |> sorted |> list"),
    ("def main(xs):\n    |h = def x => x\n    return len([h, 3])", "Inline variable", "def main(xs):\n    return len([(def x => x), 3])"),
    ("recursive def main(xs) = len(xs |> filter$((|. > 1)) |> list) if len(xs) < 9 else main([])", "Rewrite as a lambda", None),
    ('__all__ = «["main"]»\ndef main(xs) = 1', "Extract function", None),
    # (or from statements)
    ("def main(xs):\n    total = 0\n    «for x in xs:\n        total += f(x)\n        # the last one\n        last = g(x)\n    total *= 2»\n    return total", "Extract function", """\
def new_function(xs, total):
    for x in xs:
        total += f(x)
        # the last one
        last = g(x)
    total *= 2
    return total


def main(xs):
    total = 0
    total = new_function(xs, total)
    return total"""),
    ("def main(xs):\n    if xs:\n        «y = f(xs[0])\n        return g(y)»\n    return 1", "Extract function", """\
def new_function(xs):
    y = f(xs[0])
    return g(y)


def main(xs):
    if xs:
        return new_function(xs)
    return 1"""),
    # (but not if they might not return, might not assign to what's used later, or assign to what isn't their own)
    ("def main(xs):\n    «if xs:\n        return f(1)\n    y = 1»\n    return y", "Extract function", None),
    ("def main(xs):\n    y = 1\n    for x in xs:\n        «if x: break\n        y = 2»\n    return y", "Extract function", None),
    ("def main(xs):\n    «if xs[0]:\n        y = f(1)»\n    return f(1) if xs[1] else y", "Extract function", None),
    ("def main(xs):\n    y = 1\n    def inner():\n        nonlocal y\n        «y = f(y)»\n        return y\n    return inner()", "Extract function", None),
    ("def main(xs) = list(ys(xs))\ndef ys(xs):\n    «yield f(1)»", "Extract function", None),
    ("def main(xs):\n    if not xs:\n        return f(1)\n    «return main(xs[1:])»", "Extract function", None),
    # inlining a variable
    ("def main(xs):\n    |y = xs[0] + 1  \n    return f(y * 2)", "Inline variable", "def main(xs):\n    return f((xs[0] + 1) * 2)"),
    ("def main(xs):\n    y = 2\n    for x in xs:\n        f(x, |y)\n    return g(y)", "Inline variable", "def main(xs):\n    for x in xs:\n        f(x, 2)\n    return g(2)"),
    ("def main(xs):\n    |y = g(1)\n    return f(f(2), y)", "Inline variable", None),
    ("def main(xs):\n    |y = g(1)\n    return y + y", "Inline variable", None),
    ("def main(xs):\n    |y = xs[0]\n    xs[0] = 5\n    return y", "Inline variable", None),
    ("def main(xs):\n    |y = 1\n    y += 1\n    return y", "Inline variable", None),
    ("def main(xs):\n    |y = g(1)\n    return [y for _ in xs]", "Inline variable", None),
    # lambdas, and operator sections and partials
    ("def main(xs) = xs |> map$(|. + 1) |> list", "Rewrite as nested calls", "def main(xs) = list(map((. + 1), xs))"),
    ("def main(xs) = xs |> map$(|. + 1) |> list", "Rewrite as a lambda", "def main(xs) = xs |> map$(x => x + 1) |> list"),
    ("def main(xs) = xs |> reduce$|(+)", "Rewrite as nested calls", "def main(xs) = reduce((+), xs)"),
    ("operator !!\n(!!) = f\ndef main(xs) = xs |> map$|(!!) |> list", "Rewrite as nested calls", "operator !!\n(!!) = f\ndef main(xs) = list(map((!!), xs))"),
    ("def main(xs) = xs |> map$(«. + 1») |> list", "Extract variable", None),
    ("def main(xs) = xs |> map$(|x => x + 1) |> f", "Rewrite as an operator section or partial", "def main(xs) = xs |> map$(. + 1) |> f"),
    ("def main(xs) = xs |> map$(x => |f(1, x)) |> list", "Rewrite as an operator section or partial", "def main(xs) = xs |> map$(f$(1)) |> list"),
    ("def main(xs) = sorted(xs, key=x => |x.real)", "Rewrite as an operator section or partial", "def main(xs) = sorted(xs, key=.real)"),
    ("def main(xs) = xs |> map$(|x => x + f(1)) |> list", "Rewrite as an operator section or partial", None),
    ("def main(xs) = xs |> map$(|x => x + x) |> list", "Rewrite as an operator section or partial", None),
    ("def h(x):\n    global N\n    N = x\n    return x\ndef main(xs) = h(2) |> (|x => N * x)", "Rewrite as an operator section or partial", None),
    ("def main(xs) = xs |> filter$(|x => not x) |> list", "Rewrite as an operator section or partial", None),
    ("def main(xs) = xs |> map$((|1 - .)) |> list", "Rewrite as a lambda", "def main(xs) = xs |> map$(x => 1 - x) |> list"),
    # comprehensions
    ("def main(xs):\n    ys = []\n    |for x in xs:\n        if f(x) > 1:\n            ys.append(g(x))\n    return ys", "Rewrite as a comprehension", "def main(xs):\n    ys = [g(x) for x in xs if f(x) > 1]\n    return ys"),
    ("def main(xs):\n    ys = []\n    |for x in xs:\n        ys.append(g(x))\n    return ys, x", "Rewrite as a comprehension", None),
    ("def main(xs):\n    x = 1\n    for _ in range(2):\n        f(x)\n        ys = []\n        |for x in xs:\n            ys.append(g(x))\n    return ys", "Rewrite as a comprehension", None),
    ("def main(xs):\n    ys = []\n    |for x in xs:\n        ys.append(len(ys))\n    return ys", "Rewrite as a comprehension", None),
    # assignment functions
    ("def |main(xs):\n    return f(1), g(2)", "Rewrite as an assignment function", "def main(xs) = (f(1), g(2))"),
    ("def |main(xs):\n    if len(xs) > 9:\n        return f(1)\n    else:\n        return xs[0] or g(2)", "Rewrite as an assignment function", "def main(xs) = f(1) if len(xs) > 9 else xs[0] or g(2)"),
    ("def |main(xs):\n    # why\n    return f(1)", "Rewrite as an assignment function", None),
]


@pytest.mark.parametrize("text, title, expected", REFACTORINGS)
def test_refactorings(text, title, expected):
    marks = [m.start() for m in re.finditer(r"[«»]", text)] if "«" in text else [re.search(r"(?<!\|)\|(?![*>|])", text).start()] * 2
    before = text[:marks[0]] + text[marks[0] + 1:marks[1]] + text[marks[1] + 1:]
    reader = Reader(before)
    start, end = [(text.count("\n", 0, mark), len(text[:mark].split("\n")[-1])) for mark in marks]
    if marks[0] != marks[1] and start[0] == end[0]:
        end = (end[0], end[1] - 1)
    actions = dict(
        (found, apply_edits(before, to_text_edits(edits)))
        for found, _, edits in Refactorer(reader, lambda: FileScopes(before, reader)).actions(start, end, lambda kind: True)
    )
    assert actions.get(title) == expected, actions

    state = get_state()
    setup(target="sys", state=state)

    def run(code):
        """What a program returns, and the calls it makes."""
        calls = []

        def logged(name):
            def function(*args, **kwargs):
                args = [list(arg) if hasattr(arg, "__iter__") else arg for arg in args]
                calls.append((name, args, sorted(kwargs.items())))
                return len(calls) + sum(sum(arg) if isinstance(arg, list) else arg for arg in args)
            return function

        namespace = {"f": logged("f"), "g": logged("g")}
        exec(compile(parse(code, state=state), "<refactored>", "exec"), namespace)
        return namespace["main"]([3, 1, 2]), calls

    # none of the actions that are offered change what the code does
    expected_result = run(before)
    for after in actions.values():
        assert run(after) == expected_result, after


def test_refactoring_actions(client, project):
    kinds = client.init_result["capabilities"]["codeActionProvider"]["codeActionKinds"]
    assert set(["refactor.extract", "refactor.inline", "refactor.rewrite"]) <= set(kinds)
    text = "from math import sqrt\r\nx = '\U0001f600', sqrt(abs(1))\r\n"
    uri = client.open(os.path.join(project, "refactored.coco"), text)

    def actions(start, end, line=1, uri=uri, **context):
        return dict((action["title"], action) for action in client.request("textDocument/codeAction", {
            "textDocument": td(uri), "range": rng(line, start, line, end), "context": dict(context, diagnostics=[]),
        }))

    # (in UTF-16 columns, and with the line endings that the file has)
    found = actions(10, 22)
    assert [(action["kind"], title) for title, action in found.items()] == [
        ("refactor.extract", "Extract variable"), ("refactor.extract", "Extract function"), ("refactor.rewrite", "Rewrite as a pipeline"),
    ]
    assert found["Extract variable"]["edit"]["changes"][uri] == [
        {"range": rng(1, 0, 1, 0), "newText": "value = sqrt(abs(1))\r\n"}, {"range": rng(1, 10, 1, 22), "newText": "value"},
    ]
    assert found["Rewrite as a pipeline"]["edit"]["changes"][uri] == [{"range": rng(1, 10, 1, 22), "newText": "1 |> abs |> sqrt"}]
    # only what's asked for is found
    assert list(actions(10, 22, only=["refactor"])) == list(found)
    assert list(actions(10, 22, only=["refactor.extract"])) == ["Extract variable", "Extract function"]
    assert list(actions(10, 22, only=["refactor.extract.function"])) == []
    assert list(actions(10, 22, only=["quickfix"])) == list(actions(10, 22, only=["source.fixAll"])) == list(actions(10, 22, only=["refactor.inline"])) == []
    # extracting is only for what's selected
    assert list(actions(16, 16)) == ["Rewrite as a pipeline"]
    # nothing is offered for code that doesn't compile
    broken_uri = client.open(os.path.join(project, "refactored_broken.coco"), "x = abs(abs(1))\ny = 5 5\n")
    client.request("coconut/compiled", {"textDocument": td(broken_uri)})
    assert not actions(4, 15, line=0, uri=broken_uri)


IMPORTABLE = {
    "app/__init__.coco": "",
    "app/models/__init__.coco": "from app.models.users import User\n",
    "app/models/users.coco": "import typing as T\n\ndata User(name: str)\n\ndef load_user(name: T.Any) = User(name)\n\ndef _hidden() = 1\n\nx = 1\n\nMAX_USERS = 10\n",
    "app/views.coco": "import typing as T\nfrom app.models import User\nimport app.config as cfg\n\ndef view(user: User) -> T.Any = cfg.NAME\n",
    "app/config.py": "import typing as T\n\nNAME: T.Any = 'app'\n",
    "app/tests/test_users.coco": "from app.models.users import User as TestUser\n\ndef load_users() = [TestUser('a')]\n",
    "tools.coco": "def helper() = 1\n",
}

# (code, where in it something isn't defined, and what's offered for it)
IMPORTS_FOUND = (
    ("x = json.dumps(1)\n", "json", ["import json"]),
    ("x = json.no_such_function(1)\n", "json", []),
    ("x = os.path.join('a', 'b')\n", "os", ["import os"]),
    ("x = xml.etree.ElementTree.parse('a')\n", "xml", ["import xml.etree.ElementTree"]),
    ("x = concurrent.futures.wait([])\n", "concurrent", ["import concurrent.futures"]),
    ("x = json\n", "json", []),
    ("x = this.that\n", "this", []),
    ("x = Path('a')\n", "Path", ["from pathlib import Path"]),
    ("x: OrderedDict = dict()\n", "OrderedDict", ["from collections import OrderedDict"]),
    # (from the workspace, the same way that its other files do it, or else from where it's defined)
    ("def f(x: T.Any) = x\n", "T", ["import typing as T"]),
    ("x = User('a')\n", "User", ["from app.models import User", "from app.models.users import User"]),
    ("x = load_user('a')\n", "load_user", ["from app.models.users import load_user"]),
    ("x = MAX_USERS\n", "MAX_USERS", ["from app.models.users import MAX_USERS"]),
    ("x = cfg.NAME\n", "cfg", ["import app.config as cfg"]),
    ("x = tools.helper()\n", "tools", ["import tools"]),
    ("x = tools.no_such_function()\n", "tools", []),
    ("x = users.load_user('a')\n", "users", ["from app.models import users"]),
    # (but not things that are private, only in tests, or variables that something else probably just has the same name as)
    ("y = x + 1\n", "x", []),
    ("y = _hidden()\n", "_hidden", []),
    ("y = load_users()\n", "load_users", []),
    ("y = no_such_name()\n", "no_such_name", []),
)


def import_code(edits):
    """What a single edit that adds an import to a file without any adds."""
    (_, _, _, _, code), = edits
    return code.strip()


def test_missing_cases_command(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write_files(tmp_path, {"shapes.coco": SHAPES, "area.coco": """from shapes import *

def area(shape: Shape) -> float:
    match shape:
        case Circle(r):
            return 3 * r
        case Poly(*_):
            return 0
"""})
    code = "        case Rect(width, height):\n            raise NotImplementedError\n"
    expected = "area.coco:4:5: missing case Rect(width, height) (to add before line 9)\n" + code
    from coconut.lsp.cli import main
    from coconut.lsp.mcp import McpServer
    # (including what has to be imported for them)
    imports = "from shapes import (\n    Shape,\n    Circle,\n    Poly,\n)\n"
    write_files(tmp_path, {"uses.coco": imports + "def area(shape: Shape) -> int = match shape:\n    case Circle(_) = 1\n    case Poly(*_) = 0\n"})
    assert main(["missing-cases", "uses.coco"]) == 0
    case = "    case Rect(width, height) = (raise)(NotImplementedError())\n"
    out = capsys.readouterr().out
    assert out == "uses.coco:6:1: missing case Rect(width, height) (to add before line 9)\n" + case + "(where Rect has to be added to the import on line 4)\n", out
    os.remove(str(tmp_path / "uses.coco"))
    assert main(["missing-cases", "."]) == 0
    assert capsys.readouterr().out == os.path.join(".", expected)
    assert main(["missing-cases", "area.coco", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"file": "area.coco", "line": 4, "column": 5, "message": "missing case Rect(width, height)", "edits": [{"line": 9, "column": 1, "text": code}]},
    ]
    server = McpServer()
    assert server.call_tool("coconut_missing_cases", {"path": str(tmp_path)}) == {"content": [{"type": "text", "text": expected}], "isError": False}
    assert "shapes.coco: " not in server.call_tool("coconut_missing_cases", {"path": str(tmp_path / "shapes.coco")})["content"][0]["text"]


def test_find_imports(tmp_path):
    write_files(tmp_path, IMPORTABLE)
    for code, name, expected in IMPORTS_FOUND:
        path = str(tmp_path / "main.coco")
        found = Analyzer(path, code, workspace_roots=[str(tmp_path)]).imports_for(0, code.index(name), name)
        assert [import_code(edits) for _, edits in found] == expected, (code, found)
    # inside of a package that uses relative imports, so do the new ones
    code = "from .models import users\nfrom . import config\n\nx = load_user('a')\ny = User('a')\n"
    analyzer = Analyzer(str(tmp_path / "app" / "main.coco"), code, workspace_roots=[str(tmp_path)])
    (title, edits), = analyzer.imports_for(3, 4, "load_user")
    assert title == "Import 'load_user' from '.models.users'"
    assert apply_edits(code, text_edits(edits)) == code.replace("import config\n", "import config\nfrom .models.users import load_user\n")
    (title, edits), _ = analyzer.imports_for(4, 4, "User")
    assert title == "Import 'User' from '.models'"
    assert apply_edits(code, text_edits(edits)) == code.replace("import users\n", "import users, User\n")


def test_distance_between_drives(tmp_path, monkeypatch):
    from coconut.lsp.imports import ImportFinder
    path = str(tmp_path / "main.coco")
    finder = ImportFinder(Analyzer(path, "x = 1\n", workspace_roots=[str(tmp_path)]).resolver(), path)
    near, far, other_drive = str(tmp_path / "a.coco"), str(tmp_path.parent / "b.coco"), str(tmp_path / "other_drive.coco")
    original_relpath = os.path.relpath

    # as on Windows, where there's no relative path from one drive to another
    def relpath(path, start=os.curdir):
        if path == other_drive:
            raise ValueError("path is on mount 'C:', start on mount 'D:'")
        return original_relpath(path, start)
    monkeypatch.setattr(os.path, "relpath", relpath)
    assert sorted([other_drive, far, near], key=finder.distance) == [near, far, other_drive]


# (code, what to import, and the code after importing it)
IMPORTS_ADDED = (
    ("x = 1\n", ("json", None, None), "import json\n\nx = 1\n"),
    ("", ("json", None, None), "import json\n"),
    # after what has to come first
    ("#!/usr/bin/env coconut-run\n# -*- coding: utf-8 -*-\nx = 1\n", ("json", None, None), "#!/usr/bin/env coconut-run\n# -*- coding: utf-8 -*-\n\nimport json\n\nx = 1\n"),
    ("# what x is\nx = 1\n", ("json", None, None), "import json\n\n# what x is\nx = 1\n"),
    ('"""\nDocs.\n"""\n\nx = 1\n', ("json", None, None), '"""\nDocs.\n"""\n\nimport json\n\nx = 1\n'),
    ('"""Docs."""\nx = 1\n', ("json", None, None), '"""Docs."""\n\nimport json\n\nx = 1\n'),
    ("from __future__ import annotations\n\nx = 1\n", ("json", None, None), "from __future__ import annotations\n\nimport json\n\nx = 1\n"),
    # with the others like it, in the same order
    ("import abc\nimport sys\n\nx = 1\n", ("json", None, None), "import abc\nimport json\nimport sys\n\nx = 1\n"),
    ("import sys\nimport abc\n\nx = 1\n", ("json", None, None), "import sys\nimport abc\nimport json\n\nx = 1\n"),
    ("import os\nfrom abc import ABC\n\nx = 1\n", ("json", None, None), "import json\nimport os\nfrom abc import ABC\n\nx = 1\n"),
    ("import requests\n\nfrom app.models import User\n", ("json", None, None), "import json\n\nimport requests\n\nfrom app.models import User\n"),
    ("import json\n\nimport requests\n", ("app.config", None, "cfg"), "import json\n\nimport requests\n\nimport app.config as cfg\n"),
    ("import os  # for paths\n\ntry:\n    import fast\nexcept ImportError:\n    fast = None\n\nimport sys\n\nx = 1\nimport abc\n", ("typing", None, "T"),
     "import os  # for paths\n\ntry:\n    import fast\nexcept ImportError:\n    fast = None\n\nimport sys\nimport typing as T\n\nx = 1\nimport abc\n"),
    # to the same import if there's one
    ("from os import getcwd, remove\n", ("os", "listdir", None), "from os import getcwd, listdir, remove\n"),
    ("from os import remove, getcwd  # both\n", ("os", "listdir", None), "from os import remove, getcwd, listdir  # both\n"),
    ("from os import remove\n", ("os", "listdir", "ls"), "from os import remove, listdir as ls\n"),
    ("from os import listdir\n", ("os", "listdir", None), None),
    ("from os import *\n", ("os", "listdir", None), "from os import *\nfrom os import listdir\n"),
    ("from os import (\n    getcwd,\n    remove,\n)\n", ("os", "listdir", None), "from os import (\n    getcwd,\n    listdir,\n    remove,\n)\n"),
    ("from os import (\n    getcwd,\n    remove,  # (a file)\n)\n", ("os", "stat", None), "from os import (\n    getcwd,\n    remove,  # (a file)\n    stat,\n)\n"),
    ("from os import (\n    getcwd,\n    remove\n)\n", ("os", "stat", None), "from os import (\n    getcwd,\n    remove,\n    stat\n)\n"),
    ("from ops import operator <+>, x\n", ("ops", "y", None), "from ops import operator <+>, x, y\n"),
)


def test_add_imports(tmp_path):
    write_files(tmp_path, IMPORTABLE)
    from coconut.lsp.imports import ImportFinder
    for code, item, expected in IMPORTS_ADDED:
        path = str(tmp_path / "main.coco")
        edits = ImportFinder(Analyzer(path, code, workspace_roots=[str(tmp_path)]).resolver(), path).adder().add(*item)
        assert (apply_edits(code, text_edits(edits)) if edits is not None else None) == expected


def test_import_actions(client, project):
    text = "import sys  # NOQA\n\nemoji, x = '😀', json.dumps(1)\ndouble_it = double\n"
    uri = client.open(os.path.join(project, "undefined.coco"), text)
    diags = [diag for diag in client.diagnostics(uri) if "undefined name" in diag["message"]]
    for name, title, expected in (
        ("json", "Import 'json'", "import json\n" + text),
        ("double", "Import 'double' from 'helpers'", text.replace("# NOQA\n", "# NOQA\n\nfrom helpers import double\n")),
    ):
        diag = [diag for diag in diags if "'" + name + "'" in diag["message"]][0]
        actions = client.request("textDocument/codeAction", {"textDocument": td(uri), "range": diag["range"], "context": {"diagnostics": [diag]}})
        action, = [action for action in actions if action["title"].startswith("Import")]
        assert action["title"] == title and action["kind"] == "quickfix" and action["isPreferred"]
        assert apply_edits(text, action["edit"]["changes"][uri]) == expected
    # (and for what type checkers say)
    for message in ('"json" is not defined', 'Name "json" is not defined'):
        diag = {"range": rng(2, 17, 2, 21), "severity": 1, "message": message}
        actions = client.request("textDocument/codeAction", {"textDocument": td(uri), "range": diag["range"], "context": {"diagnostics": [diag]}})
        assert [action["title"] for action in actions] == ["Import 'json'"]


def test_suggested_fix_code_actions(client, project):
    # quick fixes that make the changes Coconut's errors and warnings suggest
    for name, text, fixed in (
        ("pipe_fix.coco", "xs = [1]\nys = xs |> map(str) |> list\n", "xs = [1]\nys = xs |> map$(str) |> list\n"),
        ("multiline_pipe_fix.coco", "xs = [1]\nys = xs |> map(\n    str,\n) |> list\n", "xs = [1]\nys = xs |> map$(\n    str,\n) |> list\n"),
        ("elsif_fix.coco", "x = 1\nif x:\n    pass\nelsif x:\n    pass\n", "x = 1\nif x:\n    pass\nelif x:\n    pass\n"),
        ("and_fix.coco", "a = b = 1\nc = a&&b\n", "a = b = 1\nc = a and b\n"),
        ("not_fix.coco", "a = 1\nb = a != 2 and !a\n", "a = 1\nb = a != 2 and not a\n"),
        ("deprecated_fix.coco", "s = f{}\n", "s = fs{}\n"),
        ("u_string_fix.coco", 's = u"abc"\n', 's = "abc"\n'),
        ("object_fix.coco", "class A(object):\n    pass\n", "class A:\n    pass\n"),
        ("isinstance_pattern_fix.coco", "def f(x is int) = x\n", "def f(int(x)) = x\n"),
        ("colon_fix.coco", "xs = [1]\nfor x in xs\n    print(x)\n", "xs = [1]\nfor x in xs:\n    print(x)\n"),
        ("case_arrow_fix.coco", "x = 1\ny = match x:\n    case 1 -> 2\n    case _ = 0\n", "x = 1\ny = match x:\n    case 1 = 2\n    case _ = 0\n"),
        ("case_colon_fix.coco", "x = 1\ny = match x:\n    case 1: 2\n    case _ = 0\n", "x = 1\ny = match x:\n    case 1 = 2\n    case _ = 0\n"),
        ("match_expr_else_fix.coco", "x = 1\ny = match x:\n    case 1 = 2\n    else: 0\n", "x = 1\ny = match x:\n    case 1 = 2\n    case _ = 0\n"),
        ("case_def_fix.coco", "case f:\n    case(0) = 1\n", "case def f:\n    case(0) = 1\n"),
        ("haskell_def_fix.coco", "f x y = x + y\n", "def f(x, y) = x + y\n"),
        ("class_fix.coco", "Stack(list):\n    pass\n", "class Stack(list):\n    pass\n"),
        ("doubled_keyword_fix.coco", "from from typing import List\n", "from typing import List\n"),
        ("then_fix.coco", "sign = x => if x > 0: 1 else: -1\n", "sign = x => if x > 0 then 1 else -1\n"),
        ("doubled_name_fix.coco", "class Point Point:\n    pass\n", "class Point:\n    pass\n"),
        ("self_fix.coco", "class A:\n    def __init__(self, x):\n        .x = x\n", "class A:\n    def __init__(self, x):\n        self.x = x\n"),
        ("swapped_def_fix.coco", "plus1 def(x) = x + 1\n", "def plus1(x) = x + 1\n"),
        ("doubled_call_fix.coco", "xs = range range(10)\n", "xs = range(10)\n"),
        ("doubled_annotated_name_fix.coco", "names names: list[str] = []\n", "names: list[str] = []\n"),
        ("swapped_generic_def_fix.coco", "first def[T](xs: list[T]) -> T = xs[0]\n", "def first[T](xs: list[T]) -> T = xs[0]\n"),
        ("missing_comma_fix.coco", "a = b = 1\nxs = [\n    a\n    b\n]\n", "a = b = 1\nxs = [\n    a,\n    b\n]\n"),
        ("lambda_def_fix.coco", "L = [1]\nM = L |> map$(x => y = 1/x; y * 2)\n", "L = [1]\nM = L |> map$(def (x) => y = 1/x; y * 2)\n"),
        ("semicolon_fix.coco", "L = [2]\nM = L |> map$(def (x) =>\n    y = 1/x\n    y * 2)\n", "L = [2]\nM = L |> map$(def (x) =>\n    y = 1/x;\n    y * 2)\n"),
        ("match_list_fix.coco", "xs = [1, 2]\nmatch [a, b] = xs\n", "xs = [1, 2]\n:match [a, b] = xs\n"),
        ("match_colon_fix.coco", "xs = [1, 2]\nif xs :match [a, b] = xs\n", "xs = [1, 2]\nif xs: :match [a, b] = xs\n"),
        ("matches_dict_fix.coco", "x = (1, 2)\ny = {x :matches (1, 2)}\n", "x = (1, 2)\ny = {(x matches (1, 2))}\n"),
        ("assign_return_fix.coco", "def f(x) = return x + 1\n", "def f(x) = x + 1\n"),
        ("addpattern_fix.coco", "def fact(0) = 1\ndef fact(n) = n * fact(n - 1)\n", "def fact(0) = 1\naddpattern def fact(n) = n * fact(n - 1)\n"),
        ("addpattern_assign_fix.coco", "def fact(0) = 1\nfact(n) = n * fact(n - 1)\n", "def fact(0) = 1\naddpattern def fact(n) = n * fact(n - 1)\n"),
        ("compose_fix.coco", "f = g = abs\nh = f . g\n", "f = g = abs\nh = f .. g\n"),
        ("concat_fix.coco", "xs = ys = [1]\nzs = xs ++ ys\n", "xs = ys = [1]\nzs = xs + ys\n"),
        ("cons_pattern_fix.coco", "def first(x :: rest) = x\n", "def first([x] :: rest) = x\n"),
        ("cons_case_fix.coco", "xs = [1]\nmatch xs:\n    case h + t:\n        pass\n", "xs = [1]\nmatch xs:\n    case [h] + t:\n        pass\n"),
        ("case_data_fix.coco", "case Shape:\n    case Circle(r: float)\n    case Square(side: float)\n", "union Shape:\n    case Circle(r: float)\n    case Square(side: float)\n"),
        ("union_case_fix.coco", "union Shape:\n    case Circle(r: float)\n", "union Shape:\n    data Circle(r: float)\n"),
        ("union_missing_data_fix.coco", "union Shape:\n    Circle(r: float)\n", "union Shape:\n    data Circle(r: float)\n"),
        ("union_colon_fix.coco", "union Shape\n    data Circle(r: float)\n", "union Shape:\n    data Circle(r: float)\n"),
        ("union_bases_fix.coco", "union Shape(object):\n    data Circle(r: float)\n", "union Shape from object:\n    data Circle(r: float)\n"),
        ("pattern_as_fix.coco", "match def f(int() n) = n\n", "match def f(int() as n) = n\n"),
        ("annotated_pattern_fix.coco", "match def f(x: int) = x\n", "match def f(int(x)) = x\n"),
        ("annotated_pattern_default_fix.coco", "def f((a, b), p: Point = None) = a\n", "def f((a, b), Point() as p = None) = a\n"),
        ("annotated_case_fix.coco", "case def f:\n    case(n: int) = n\n", "case def f:\n    case(int(n)) = n\n"),
        ("case_of_fix.coco", "x = 1\ncase x of\n    1 -> 2\n", "x = 1\nmatch x:\n    1 -> 2\n"),
        ("fun_lambda_fix.coco", "f = fun x y -> x + y\n", "f = (x, y) => x + y\n"),
        ("slash_eq_fix.coco", "x = y = 1\nif x /= y:\n    pass\n", "x = y = 1\nif x != y:\n    pass\n"),
        ("slash_comment_fix.coco", "x = 1\n// comment\n", "x = 1\n# comment\n"),
        ("closure_fix.coco", "xs = [1]\nys = xs |> map$(|x| x + 1)\n", "xs = [1]\nys = xs |> map$(x => x + 1)\n"),
        ("for_paren_fix.coco", "xs = [1]\nfor (x in xs):\n    pass\n", "xs = [1]\nfor x in xs:\n    pass\n"),
        ("true_fix.coco", "x = true\n", "x = True\n"),
        ("deprecated_alias_fix.coco", "f = of\n", "f = call\n"),
        ("data_field_fix.coco", "data Point(x, y):\n    def first(self) = x\n", "data Point(x, y):\n    def first(self) = self.x\n"),
        ("lambda_tuple_fix.coco", "f = lambda (x, y): x + y\n", "f = def ((x, y)) => x + y\n"),
        ("ur_prefix_fix.coco", "x = ur\"abc\"\n", "x = r\"abc\"\n"),
        ("semicolon_lambda_fix.coco", "f = x => (print(x); x)\n", "f = (def x => print(x); x)\n"),
        ("semicolon_ended_lambda_fix.coco", "f = x => print(x); x\n", "f = def x => print(x); x\n"),
        ("long_suffix_fix.coco", "x = 10L\n", "x = 10\n"),
        ("hex_long_suffix_fix.coco", "x = 0x1FL\n", "x = 0x1F\n"),
        ("elvis_fix.coco", "y = None\nx = y ?: 0\n", "y = None\nx = y ?? 0\n"),
        ("new_fix.coco", "class Point:\n    pass\np = new Point()\n", "class Point:\n    pass\np = Point()\n"),
        ("comprehension_where_fix.coco", "xs = [i for i in range(10) where i > 2]\n", "xs = [i for i in range(10) if i > 2]\n"),
        ("this_fix.coco", "class A:\n    def f(self):\n        this.x = 1\n", "class A:\n    def f(self):\n        self.x = 1\n"),
        ("c_declaration_fix.coco", "int x = 5\n", "x: int = 5\n"),
        ("unless_fix.coco", "x = y = 1\nunless x or y:\n    pass\n", "x = y = 1\nif not (x or y):\n    pass\n"),
        ("for_of_fix.coco", "xs = [1]\nfor x of xs:\n    pass\n", "xs = [1]\nfor x in xs:\n    pass\n"),
        ("haskell_data_fix.coco", "data Point = Point(x, y)\n", "data Point(x, y)\n"),
        ("to_range_fix.coco", "for x in 1 to 10:\n    pass\n", "for x in range(1, 11):\n    pass\n"),
        ("console_log_fix.coco", "console.log(1)\n", "print(1)\n"),
        ("placeholder_fix.coco", "g = pow(?, 2)\n", "g = pow$(?, 2)\n"),
        ("scala_placeholder_fix.coco", "ys = [1] |> map$(_ * 2)\n", "ys = [1] |> map$(=> _ * 2)\n"),
        ("case_typed_fix.coco", "x = 1\nmatch x:\n    case int n:\n        pass\n", "x = 1\nmatch x:\n    case int(n):\n        pass\n"),
        ("case_when_fix.coco", "x = 1\nmatch x:\n    case n when n > 0:\n        pass\n", "x = 1\nmatch x:\n    case n if n > 0:\n        pass\n"),
        ("or_return_fix.coco", "def f(y):\n    y or return\n", "def f(y):\n    if not y: return\n"),
        ("raise_expr_fix.coco", "def f(x):\n    y = x or raise ValueError(\"no x\")\n    return y\n", "def f(x):\n    y = x or (raise)(ValueError(\"no x\"))\n    return y\n"),
        ("lambda_return_fix.coco", "f = x => return x\n", "f = x => x\n"),
        ("brace_block_fix.coco", "def f(x) { return x }\n", "def f(x): return x\n"),
        ("case_default_fix.coco", "x = 1\nmatch x:\n    case 1:\n        pass\n    default:\n        pass\n", "x = 1\nmatch x:\n    case 1:\n        pass\n    case _:\n        pass\n"),
        ("except_comma_fix.coco", "try:\n    pass\nexcept Exception, e:\n    pass\n", "try:\n    pass\nexcept Exception as e:\n    pass\n"),
        ("unary_section_fix.coco", "xs = [1]\nys = map((+ 1), xs)\n", "xs = [1]\nys = map((. + 1), xs)\n"),
        ("left_section_fix.coco", "xs = [1]\nys = map((1 +), xs)\n", "xs = [1]\nys = map((1 + .), xs)\n"),
        ("kwarg_comma_fix.coco", "x = 1\nprint(x sep=\", \")\n", "x = 1\nprint(x, sep=\", \")\n"),
        ("else_colon_fix.coco", "def f(n):\n    if n:\n        return 1\n    else\n        return 2\n", "def f(n):\n    if n:\n        return 1\n    else:\n        return 2\n"),
        ("misspelled_fix.coco", "def f(first) = frist + 1\n", "def f(first) = first + 1\n"),
        ("module_comma_fix.coco", "import sys\nprint(sys,path)\n", "import sys\nprint(sys.path)\n"),
    ):
        uri = client.open(os.path.join(project, name), text)
        diags = [d for d in client.diagnostics(uri) if (d.get("data") or {}).get("fix")]
        assert len(diags) == 1, (name, client.diagnostics(uri))
        actions = client.request("textDocument/codeAction", {
            "textDocument": td(uri), "range": diags[0]["range"], "context": {"diagnostics": diags},
        })
        fixes = [a for a in actions if a.get("isPreferred") and a["title"].startswith(("Replace ", "Remove "))]
        assert len(fixes) == 1, (name, actions)
        assert apply_edits(text, fixes[0]["edit"]["changes"][uri]) == fixed, name
    # (all at once, as with VS Code's "source.fixAll" on save)
    text = "xs = [1]\nys = xs |> map(str) |> list()\ns = f{}\n"
    uri = client.open(os.path.join(project, "fix_all.coco"), text)
    client.diagnostics(uri)
    actions = client.request("textDocument/codeAction", {
        "textDocument": td(uri), "range": rng(0, 0, 0, 0), "context": {"diagnostics": [], "only": ["source.fixAll"]},
    })
    assert [a["kind"] for a in actions] == ["source.fixAll"], actions
    assert apply_edits(text, actions[0]["edit"]["changes"][uri]) == "xs = [1]\nys = xs |> map$(str) |> list\ns = fs{}\n"
    # (but not what's only a guess, such as for a name that isn't completely typed yet)
    uri = client.open(os.path.join(project, "fix_all_guess.coco"), "def f(first) = firs\n")
    assert any(d.get("data", {}).get("guess") for d in client.diagnostics(uri))
    assert client.request("textDocument/codeAction", {
        "textDocument": td(uri), "range": rng(0, 0, 0, 0), "context": {"diagnostics": [], "only": ["source.fixAll"]},
    }) == []
    # (and on lines with characters that take two UTF-16 code units)
    text = 'xs = ["\U0001F600"]\nys = ["\U0001F600"] |> map(str) |> list\n'
    uri = client.open(os.path.join(project, "fix_emoji.coco"), text)
    diags = [d for d in client.diagnostics(uri) if (d.get("data") or {}).get("fix")]
    assert len(diags) == 1, diags
    actions = client.request("textDocument/codeAction", {"textDocument": td(uri), "range": diags[0]["range"], "context": {"diagnostics": diags}})
    fix = [a for a in actions if a["title"].startswith("Replace ")][0]
    assert fix["edit"]["changes"][uri][0]["range"] == diags[0]["data"]["fix"]["range"] == rng(1, 15, 1, 23), fix
    # (and for Python's warnings about invalid escape sequences, where Python gives them)
    with warnings.catch_warnings(record=True) as python_warnings:
        warnings.simplefilter("always")
        compile('x = "\\d"\n', "<string>", "exec")
    if python_warnings:
        text = 'import re\nr = re.compile(\n    "a"  # NOQA\n    "\\d1"\n)\n'
        uri = client.open(os.path.join(project, "escape_fix.coco"), text)
        diags = [d for d in client.diagnostics(uri) if (d.get("data") or {}).get("fix")]
        assert len(diags) == 1, client.diagnostics(uri)
        actions = client.request("textDocument/codeAction", {"textDocument": td(uri), "range": diags[0]["range"], "context": {"diagnostics": diags}})
        fix = [a for a in actions if a["title"].startswith("Replace ")][0]
        assert apply_edits(text, fix["edit"]["changes"][uri]) == 'import re\nr = re.compile(\n    "a"  # NOQA\n    "\\\\d1"\n)\n', fix
    # (but only where what the fix replaces is there as a whole word or operator)
    from coconut.lsp.compiler import _suggestion_fix
    assert _suggestion_fix(("fn", "def"), ["fns = 1"], rng(0, 0, 0, 1)) is None
    assert _suggestion_fix(("!", "not"), ["y = a != b"], rng(0, 0, 0, 1)) is None
    assert _suggestion_fix(("!", "not"), ["y = a != b or !c"], rng(0, 0, 0, 1))["range"] == rng(0, 14, 0, 15)
    assert _suggestion_fix(("range range", "range"), ["xs = range range(10)"], rng(0, 11, 0, 16))["newText"] == "range"
    assert _suggestion_fix(("&&", "and"), ["y = a&&(b)"], rng(0, 5, 0, 7))["newText"] == " and "


def test_hover_user_function(client, main_uri):
    result = client.request("textDocument/hover", {"textDocument": td(main_uri), "position": pos(MAIN, 13, "norm")})
    assert "norm" in result["contents"]["value"]
    assert result["range"]["start"] == pos(MAIN, 13, "norm")


def test_hover_coconut_builtin(client, main_uri):
    result = client.request("textDocument/hover", {"textDocument": td(main_uri), "position": pos(MAIN, 13, "fmap", 1)})
    value = result["contents"]["value"]
    assert "Coconut" in value and "fmap" in value
    assert "[Coconut documentation](https://coconut.readthedocs.io/en/latest/DOCS.html#fmap)" in value


def test_hover_operator_and_keyword(client, main_uri):
    result = client.request("textDocument/hover", {"textDocument": td(main_uri), "position": pos(MAIN, 11, "|>", 1)})
    assert "Pipes" in result["contents"]["value"]
    result = client.request("textDocument/hover", {"textDocument": td(main_uri), "position": pos(MAIN, 3, "data", 1)})
    assert "data" in result["contents"]["value"]
    result = client.request("textDocument/hover", {"textDocument": td(main_uri), "position": pos(MAIN, 8, "match", 1)})
    assert "Pattern-Matching Functions" in result["contents"]["value"]


def test_hover_dollar_operators(client, project):
    text = "it = range(10)\nfirst = it$[0]\nevens = (range(10))$[::2]\nto_strs = map$(str)\n"
    uri = client.open(os.path.join(project, "dollar.coco"), text)
    client.diagnostics(uri)
    # hovering the $ shows its operator even right after a name, and $[ is iterator slicing
    for line in (1, 2):
        result = client.request("textDocument/hover", {"textDocument": td(uri), "position": pos(text, line, "$")})
        assert "Iterator Slicing" in result["contents"]["value"], (line, result)
    result = client.request("textDocument/hover", {"textDocument": td(uri), "position": pos(text, 3, "$")})
    assert "Partial Application" in result["contents"]["value"], result
    # the name before the operator still has its own hover
    result = client.request("textDocument/hover", {"textDocument": td(uri), "position": pos(text, 1, "it", 1)})
    assert "range" in result["contents"]["value"], result


HOVER = textwrap.dedent('''\
    from helpers import triple

    type Handler = (int) -> str?

    union Shape:
        data Circle(r: float)
        data Square(
            side: float,
        )
        with:
            case def area(self: Shape) = 1

    class Base[T](list):
        """A base."""
        count: int = 0

        def total(self, xs: T[], /, *,
                  key: int = 3) -> int[]:
            """Get the total."""
            return [key]

    case def g:
        """Doc."""
        type(x: int, shape: Shape) -> int
        case(0, _) = 1
        case(n, Circle(r)) =
            n + r
        case(_, _) = 2

    def first(shapes: Shape[], \\id: int) = shapes[0]

    def use(base, thing):
        try:
            y = f"some {thing.count} words"
        except ValueError as err:
            y = err
        return thing.nothing, triple(3), base.total, first, g, "str".lstrip, y
''')


def test_hover_coconut_source(client, project):
    uri = client.open(os.path.join(project, "hover_source.coco"), HOVER)
    client.diagnostics(uri)

    def hover(line_text, word, nth=0):
        (line, code), = [(i, code) for i, code in enumerate(HOVER.split("\n")) if line_text in code]
        col = [match.start() for match in re.finditer(r"\b" + word + r"\b", code)][nth]
        result = client.request("textDocument/hover", {"textDocument": td(uri), "position": {"line": line, "character": col}})
        return result and result["contents"]["value"]

    # definitions show what's written in the Coconut source, rather than what it compiles to
    assert hover("type Handler", "Handler") == "```coconut\ntype Handler = (int) -> str?\n```"
    union_hover = "```coconut\nunion Shape:\n    data Circle(r: float)\n    data Square(\n        side: float,\n    )\n```"
    assert hover("union Shape", "Shape") == hover("type(x: int", "Shape") == union_hover
    assert hover("data Circle", "Circle") == hover("case(n, Circle", "Circle") == "```coconut\ndata Circle(r: float)\n```"
    assert hover("data Square", "Square") == "```coconut\ndata Square(\n    side: float,\n)\n```"
    assert hover("side: float", "side") == "```coconut\n(field) side: float\n```"
    assert hover("class Base", "Base") == "```coconut\nclass Base[T](list)\n```\n\nA base."
    assert hover("class Base", "T") == "```coconut\n(type parameter) T\n```"
    assert hover("count: int", "count") == "```coconut\n(variable) count: int\n```"
    assert hover("def total", "total") == "```coconut\ndef total(self, xs: T[], /, *,\n          key: int = 3) -> int[]\n```\n\nGet the total."
    assert hover("return [key]", "key") == "```coconut\n(parameter) key: int = 3\n```"
    assert hover("def first", "id") == "```coconut\n(parameter) id: int\n```"
    case_def_hover = hover("case def g", "g")
    assert case_def_hover.startswith("```coconut\ncase def g:\n    type(x: int, shape: Shape) -> int\n    case(0, _) = 1\n    case(n, Circle(r)) =\n    case(_, _) = 2\n```"), case_def_hover
    assert hover("return thing", "g") == case_def_hover
    # (including what it knows about a name that a pattern binds)
    assert hover("case(n, Circle", "r") == "```coconut\n(parameter) r: float\n```"
    assert hover("case(n, Circle", "n") == hover("n + r", "n") == "```coconut\n(parameter) n: int\n```"
    assert hover("as err", "err") == hover("y = err", "err") == "```coconut\n(variable) err: ValueError\n```"
    # (and in other files)
    assert hover("return thing", "triple") == "```coconut\ndef triple(x)\n```"
    # an attribute of something unknown is what it most likely is, as when finding definitions, and never the documentation of '.'
    assert hover("return thing", "total") == hover("def total", "total").split("\n\n")[0]
    assert hover("y = f", "count") == "```coconut\n(variable) count: int\n```"
    assert hover("return thing", "nothing") is None
    # (nor what's in a string the documentation of str)
    assert hover("y = f", "words") is None
    assert "def lstrip" in hover("return thing", "lstrip")
    assert "_coconut" not in hover("def use", "use")


def test_definition_same_file(client, main_uri):
    result = client.request("textDocument/definition", {"textDocument": td(main_uri), "position": pos(MAIN, 12, "Point", 2)})
    assert result[0]["uri"] == main_uri
    assert result[0]["range"]["start"] == pos(MAIN, 3, "Point")
    result = client.request("textDocument/definition", {"textDocument": td(main_uri), "position": pos(MAIN, 13, "norm", 1)})
    assert result[0]["range"]["start"] == pos(MAIN, 4, "norm")


def test_definition_other_coconut_file(client, main_uri, project):
    result = client.request("textDocument/definition", {"textDocument": td(main_uri), "position": pos(MAIN, 13, "double", 1)})
    uris = [r["uri"] for r in result]
    assert any(u.endswith("helpers.coco") for u in uris), result
    target = [r for r in result if r["uri"].endswith("helpers.coco")][0]
    assert target["range"]["start"] == {"line": 0, "character": 4}


def test_definition_compiled_elsewhere(tmp_path):
    # imports from a package that's compiled into another directory find its compiled files, which aren't where to go
    src = tmp_path / "shapes-source"
    src.mkdir()
    (src / "__init__.coco").write_text("")
    (src / "shapes.coco").write_text("data Circle(r)\n\nmatch def area(Circle(r)) = 3 * r**2\n")
    main = "import shapes_pkg.shapes as shapes\nfrom shapes_pkg.shapes import Circle, area\nprint(area(Circle(1)), shapes.area)\n"
    (src / "main.coco").write_text(main)
    subprocess.check_call([sys.executable, "-m", "coconut", str(src), str(tmp_path / "shapes_pkg"), "--quiet", "--target", "sys"])
    client = LspClient(str(tmp_path))
    try:
        uri = client.open(str(src / "main.coco"), main)
        client.diagnostics(uri)

        def check(**expected):
            for line, name in ((2, "area("), (2, "area)"), (2, "Circle"), (1, "area"), (0, "shapes as")):
                result = client.request("textDocument/definition", {"textDocument": td(uri), "position": pos(main, line, name, 1)})
                locations = [(os.path.basename(loc["uri"]), loc["range"]["start"]["line"]) for loc in result]
                assert locations == [("shapes.coco", expected[name.split(" ")[0].strip("()")])], (line, name, result)

        check(area=2, Circle=0, shapes=0)
        # even if the source has changed since then
        (src / "shapes.coco").write_text("\n\n\ndata Circle(r)\n\nmatch def area(Circle(r)) = 3 * r**2\n")
        check(area=5, Circle=3, shapes=0)
    finally:
        client.close()


# A project for testing where names are found to be defined: «name:label» is where a name is defined and ‹name:label› is a use of the name
#  with that label (which is the name itself if left out, @ and a path for a whole file, or ! for what isn't in any of these files).
#  A name can have several labels, and a definition that's one of several has the labels it goes to after a second !.
GOTO_PROJECT = {
    "shapes/__init__.coco": '''\
"""Shapes."""
from .types import *
from .types import ‹Circle› as ‹Round:Circle›
from .ops import (
    ‹area›,
    ‹total› as final_total,
)
import shapes.‹ops:@shapes/ops.coco› as shape_ops

__all__ = ["‹area›", "‹Round:Circle›", "‹shape_ops:@shapes/ops.coco›"]
''',
    "shapes/types.coco": '''\
import typing as ‹T:!›

union «Shape»:
    data «Circle»(«r»: ‹float:!›)
    data «Square»(«side»: float):
        def «double:Square.double»(self) = ‹Square›(self.‹side› * 2)
    data «Empty»
    with:
        """A shape."""
        «kind» = "shape"
        def «describe»(self) -> str = f"{self.‹kind›} {‹area_of›(self)}"
        def «double:Shape.double»(self) = self

type «Pair»[«A:Pair.A»] = (‹A:Pair.A›; ‹A:Pair.A›)

data «Point»[«N»: (int, float) = float](«x:Point.x»: ‹N›, «y:Point.y»: ‹N› = 0) from T.Generic[‹N›]:
    def «plus»(self, «other»: ‹Point›[‹N›]) -> ‹Point›[‹N›]:
        return ‹Point›(self.‹x:Point.x› + ‹other›.‹x:Point.x›, self.‹y:Point.y› + ‹other›.‹y:Point.y›)

    @property
    def «swapped»(self) -> "‹Point›" = ‹Point›(self.y, self.x)

match data «Pos»(«n:Pos.n» if ‹n:Pos.n› > 0)

case def «area_of»:
    """The area of a shape."""
    type(«shape:area_of.shape»: ‹Shape›) -> float
    case(‹Circle›(«r:area_of.r»)) = 3 * ‹r:area_of.r› ** 2
    case(‹Square›(‹side›=«s:area_of.s»)) = ‹s:area_of.s› ** 2
    case(‹Empty›()) = 0

def «origin»() -> ‹Point›[int] = ‹Point›(0, 0)

class «Base»:
    «limit»: int = 3
    def «__init__:Base.__init__»(self, «size»: int):
        self.«size:Base.size» = ‹size›
        self.«_hidden» = [‹size›]

    def «grow:Base.grow»(self, by=1) -> "‹Base›":
        self.‹size:Base.size› += by
        return self

    @‹classmethod:!›
    def «make»(«cls», «size:make.size»=1) = ‹cls›(‹size:make.size›)

class «Pairing»:
    def __init__(self, «left:Pairing.init.left»: ‹Base›, «right:Pairing.init.right»: ‹Point›):
        self.«left:Pairing.left», self.«right:Pairing.right» = ‹left:Pairing.init.left›, ‹right:Pairing.init.right›
    def «sizes»(self) = (self.‹left:Pairing.left›.‹size:Base.size›, self.‹right:Pairing.right›.‹x:Point.x›)

class «Derived»(‹Base›):
    def «grow:Derived.grow»(self, by=2) = super().‹grow:Base.grow›(by).‹size:Base.size›
''',
    "shapes/ops.coco": '''\
from .types import ‹Shape›, ‹Circle›, ‹Pos›, ‹area_of›, ‹origin›, ‹Base›, Derived, Point, Empty
from . import ‹types:@shapes/types.coco›
import collections.abc

operator ‹<+>:<+>›

def («<+>»)(«a:op.a», «b:op.b») = ‹a:op.a› + ‹b:op.b›

def «area»(«shape»: ‹Shape›) -> float = ‹area_of›(‹shape›)

def «total»(*«shapes») = sum(map(‹area›, ‹shapes›))

«uses_op» = 1 ‹<+>› 2

def «pt»() = ‹origin›().‹plus›(‹origin›()).‹x:Point.x›

«base» = ‹Base›(‹size›=2).‹grow:Base.grow›(3)
print(‹base›.‹size:Base.size›, ‹base›.‹limit›, ‹Base›.‹make›().‹_hidden›, types.‹Circle›(1).‹r›, ‹types:@shapes/types.coco›.‹Pair›)
print(‹Circle›(1).‹describe›() |> .‹upper:!›(), (Circle(2) |> area_of), ‹origin›() |> .‹swapped› |> .‹y:Point.y›)
print(‹origin›() |> (.‹x:Point.x› += 1) |> (.‹y:Point.y› = ‹origin›().‹x:Point.x› if ‹base› else 0) |> .‹plus›(‹origin›()).‹y:Point.y›)
print(‹origin›() |?> (.‹swapped›.‹x:Point.x›), [‹origin›()] |> .[0].‹x:Point.x›, ‹base› |> (.‹size:Base.size› = 1 `min` 2) |> .‹limit›)
''',
    "main.coco": '''\
import shapes
import shapes.‹types:@shapes/types.coco› as ‹ty:@shapes/types.coco›
from shapes import ‹Round:Circle› as ‹Disc:Circle›, ‹area›, ‹Square›, shape_ops
from ‹helpers:@helpers.py› import ‹helper›, ‹Helper›
from ‹missing_module:!› import «missing_name»
from functools import ‹reduce:!›

print(‹shapes:@shapes/__init__.coco›.‹Round:Circle›(1), ‹Disc:Circle›(1).‹r›, ‹area›(Disc(2)), ‹ty:@shapes/types.coco›.‹Shape›, ‹shape_ops:@shapes/ops.coco›.‹total›())
print(‹helper›(1), ‹Helper›().‹value:Helper.value›, shapes.‹types:@shapes/types.coco›.‹Base›)
print(‹missing_name›)

# functions with several cases
match def «fact:fact!fact,fact2»(0) = 1
addpattern def «fact:fact2!fact,fact2»(«n:fact2.n») = ‹n:fact2.n› * ‹fact:fact,fact2›(n - 1)
print(‹fact:fact,fact2›(5))

if len("a") > 1:
    def «either»() = 1
else:
    def «either:either2»() = 2
print(‹either:either,either2›())

«again» = 1
‹again› += 1
«again:again2» = ‹again› + 1
print(‹again:again2›)

try:
    import nonexistent as «maybe»
except ImportError:
    maybe = None
print(‹maybe›)

# assignment functions, defaults, and annotations
def «scale»[«X»](«xs»: ‹X›[], «by»: int = 2, *, «key»: (‹X› -> int)? = None) -> ‹X›[] = [‹x:scale.x› for «x:scale.x» in ‹xs›] * ‹by›
print(scale([1], ‹by›=3, ‹key›=None))

def «outer»(«p»):
    «count:outer.count» = 0
    def «bump»():
        nonlocal ‹count:outer.count› += 1
        return ‹count:outer.count› + ‹p›
    return ‹bump›

# where
def «clamp»(«low», «high») = ‹middle› if ‹middle› > ‹low› else ‹_nested›(‹high›) where:
    «middle» = (low + ‹high›) / 2
    def «_nested»(«v:nested.v») = ‹v:nested.v› + ‹extra› where:
        «extra» = 1

def «match_where»(«low:mw.low») = match ‹found:mw.found›:
    case [«x:mw.x»] = ‹x:mw.x› + ‹extra:mw.extra› + ‹low:mw.low›
    case _ = ‹low:mw.low›
where:
    «found:mw.found»: int[] = [‹low:mw.low›]
    «extra:mw.extra» = 1

class «WithWhere»:
    «scaled» = ‹factor› * 2 where:
        «factor» = 3

# destructuring
«first», [«second», *«others»] = 1, [2, 3, 4]
{"a": «from_dict», **«left»} = {"a": 1, "b": 2}
‹Square›(«sq») = Square(3)
(«aa», «bb») = («cc», «dd») = (1, 2)
print(‹first›, ‹second›, ‹others›, ‹from_dict›, ‹left›, ‹sq›, ‹aa›, ‹bb›, ‹cc›, ‹dd›)
for «i:for.i», («j:for.j», _) in [(1, (2, 3))]:
    print(‹i:for.i›, ‹j:for.j›)
with open(__file__) as «f:with.f», open(__file__) as («g:with.g»):
    print(‹f:with.f›, ‹g:with.g›)
with open(__file__) as ‹Square›(«wh:with.h»), open(‹wh:with.h›) as [«wj:with.j»] + «wk:with.k»:
    print(‹wh:with.h›, ‹wj:with.j›, ‹wk:with.k›)
match with (open(__file__) as {"n": «wn:with.n»}, open(‹wn:with.n›) as «wq:with.q»):
    print(‹wn:with.n›, ‹wq:with.q›)
async def «async_withs»(«cm:awith.cm»):
    async match with ‹cm:awith.cm› as ‹Square›(«wr:awith.r»):
        print(‹wr:awith.r›)
    match async with ‹cm:awith.cm› as ‹Square›(«ws:awith.s»):
        print(‹ws:awith.s›)
    match async with for ‹Square›(«wt:awith.t») in ‹cm:awith.cm›:
        print(‹wt:awith.t›)

# match statements and expressions
def «matching»(«value»):
    match ‹value›:
        case [«h», *«t»] if ‹h› > 1:
            return ‹h›, ‹t›
        case {"k": «kv»}:
            return ‹kv›
        case ty.‹Square›(«sd») as «whole»:
            return ‹sd›, ‹whole›.‹side›
        case ty.‹Base›(‹size:Base.size›=«bs», ‹limit›=3):
            return ‹bs›
        case «num» `isinstance` ‹int:!› and (len -> «ln»):
            return ‹num›, ‹ln›
        case ==‹first› or «rest_of»:
            return ‹rest_of›
    match «m1» in ‹value›:
        print(‹m1›)
    return match ‹value›:
        case («c1», ==‹c1›) = ‹c1›
        case _ = ‹fallback›
    where:
        «fallback» = 0
def «case_where»(«value:case_where.value») =
    match ‹value:case_where.value›:
        case («w1», «w2») = ‹w1› + ‹w3› where:
            «w3» = ‹w2› + ‹_w5›(1)
            def «_w5»(«w4») = ‹w4›
        case «w6» = match ‹w6›:
            case 1 = ‹w7› where: «w7» = ‹w6› + ‹w8›
            case _ =
                «w9» = 1
                ‹w9› + ‹w7:w7b› where:
                    «w7:w7b» = ‹w8›
        where:
            «w8» = 1

print(value matches («q1», ==‹q1›) for «value:genexp.value» in [(1, 1)])
print((. matches («q2», ==‹q2›)), [(. not matches ‹Square›(«q3» `. matches ==‹q3›`))], (.matches), {‹first›: 1} |> .matches)
print([‹elem› + ‹inner:comp.inner› for «elem» in range(3) if ‹elem› for «inner:comp.inner» in range(‹elem›)])
print([«got» := 3, ‹got›], {‹kk›: ‹vv› for «kk», «vv» in {}.items()})

# lambdas
print((«l1», «l2»=1) => ‹l1› + ‹l2›, («l3») => ‹l3›, «l4» => «l5» => ‹l4› + ‹l5›, lambda «l6»: ‹l6›)
print(def ([«d1», «d2»]) => ‹d1› + ‹d2›)
print(match def («d3», ==‹d3›) => «d4» = ‹d3›; ‹d4›)
«composed» = ‹area› ..> (. + ‹first›) ..> («l7» => ‹l7›)
print(‹composed›, ‹area›$(?), 5 `‹scale›` 6, ‹first› |> ‹composed›)

# escaped names, and Python's keywords as names
\\«data» = 5
print(\\‹data›)
«match» = [1]
print(‹match›[0], ‹match›)

# classes
class «Node»(‹Helper›):
    «children»: ‹Node›[]
    def «walk»(self, «depth»=0):
        for «child» in self.‹children›:
            yield from ‹child›.‹walk›(‹depth› + 1)
        print(self.‹value:Helper.value›, self.‹children›[0].‹children›)

«node»: ‹Node›? = Node()
if ‹node› is not None:
    ‹node›.‹walk›(‹depth›=1)
«unknown» = eval("1")
print(‹unknown›.‹children›, (‹node› `isinstance` Node and ‹node›.‹children›))
print(f"{‹first›:>{‹second›}} {‹node›.‹children›!r}", fmap, ‹fmap:!›)

# the items of what built-ins that go through something give
class «Wheel»:
    «maker:Wheel.maker» = "a"
class «Motor»:
    «maker:Motor.maker» = "b"
class «Car»:
    «motor»: ‹Motor› = Motor()
    «wheels»: ‹Wheel›[] = []
    def «spares»(self) -> ‹Wheel›[] = self.‹wheels›
def «makers»(«cars»: ‹Car›[]):
    for «mo1» in ‹cars› |> map$(.‹motor›):
        print(‹mo1›.‹maker:Motor.maker›)
    for «mo2» in ‹cars› |> filter$(.‹wheels›) |> map$(.‹motor›) |> sorted$(key=id) |> list:
        print(‹mo2›.‹maker:Motor.maker›)
    for «mo3» in ‹cars› |> takewhile$(.‹wheels›) |> fmap$(.‹motor›):
        print(‹mo3›.‹maker:Motor.maker›)
    for «car4» in dropwhile(.‹wheels›, ‹cars›):
        print(‹car4›.‹motor›)
    for «wh1» in map(.‹wheels›[0], ‹cars›) if ‹cars› else ‹cars› |> map$(.‹spares›()[0]):
        print(‹wh1›.‹maker:Wheel.maker›)
    «mos» = ‹cars› |> fmap$(.‹motor›)
    print(‹mos›[0].‹maker:Motor.maker›, (‹cars› |> map$(.‹motor›))$[0].‹maker:Motor.maker›, tuple(map(.‹motor›, ‹cars›))[1].‹maker:Motor.maker›)
''',
    "helpers.py": '''\
from typing import Any


class «Helper»:
    def __init__(self) -> None:
        self.«value:Helper.value» = 1


def «helper»(«arg»: Any) -> "‹Helper›":
    return ‹arg›
''',
}

# definitions of the same thing, which has all of their uses
GOTO_SAME = [
    ("fact", "fact2"), ("either", "either2"), ("again", "again2"), ("Square.double", "Shape.double"), ("Base.grow", "Derived.grow"),
]


def parse_goto_project():
    """Returns {path: source}, {label: location}, and a (location, name, labels) for each marked name, where a location is a
    (path, line, start, end)."""
    mark_regex = re.compile(r"([«‹])([^:!»›]+)(?::([^!»›]+|!))?(?:!([^»›]+))?[»›]")
    sources, definitions, uses = {}, {}, []
    for path, marked in GOTO_PROJECT.items():
        lines = []
        definitions["@" + path] = (path, 0, 0, 0)
        for line, text in enumerate(marked.split("\n")):
            result, last = "", 0
            for m in mark_regex.finditer(text):
                result += text[last:m.start()]
                last = m.end()
                kind, name, label, goes_to = m.groups()
                location = (path, line, len(result), len(result) + len(name))
                result += name
                if kind == "«":
                    assert (label or name) not in definitions, label or name
                    definitions[label or name] = location
                uses.append((location, name, (goes_to or label or name).split(",")))
            lines.append(result + text[last:])
        sources[path] = "\n".join(lines)
    return sources, definitions, uses


@pytest.fixture(scope="module")
def goto_project(tmp_path_factory):
    """Writes the project (without ever compiling it), and returns a function that gets an Analyzer for a file in it and one
    that converts locations, along with what parse_goto_project does."""
    root = tmp_path_factory.mktemp("goto")
    sources, definitions, uses = parse_goto_project()
    for path, source in sources.items():
        (root / path).parent.mkdir(exist_ok=True)
        (root / path).write_text(source, encoding="utf-8")
    engine = Engine(roots=[str(root)])
    analyzers = {}

    def analyzer(path):
        if path not in analyzers:
            analyzers[path] = engine.analyzer(str(root / path), wait=False)
        return analyzers[path]

    def relative(locations):
        prefix = str(root) + os.sep
        return [(loc[0][len(prefix):].replace(os.sep, "/") if loc[0].startswith(prefix) else loc[0],) + tuple(loc[1:]) for loc in locations]

    return analyzer, relative, sources, definitions, uses


def test_goto_project_compiles():
    for path, source in parse_goto_project()[0].items():
        if path.endswith(".coco"):
            errors = [d for d in compile_coconut(source)["diagnostics"] if d["severity"] == 1]
            assert errors == [], path


def test_goto_definitions(goto_project):
    analyzer, relative, sources, definitions, uses = goto_project
    for (path, line, start, end), name, labels in uses:
        found = relative(analyzer(path).definitions(line, start))
        where = "{p}:{l}:{c} {n}: {t}".format(p=path, l=line + 1, c=start + 1, n=name, t=sources[path].splitlines()[line].strip())
        if labels == ["!"]:
            assert not jedi_available() or not [loc for loc in found if loc[0].endswith(".coco")], where
        else:
            assert sorted(found) == sorted(definitions[label] for label in labels), where


def test_goto_unknown_items(tmp_path):
    # (fmap over a dictionary goes through its items, there's no telling what most functions give, and map can be redefined, so all of
    #  these could be either)
    code = """class A:
    maker = 1
class B:
    maker = 2
class C:
    a: A = A()
def f(cs: C[], named: dict[str, C], unknown):
    (named |> fmap$(.a))["a"].maker
    (cs |> map$(unknown) |> list)[0].maker
    (unknown |> map$(.a) |> list)[0].maker
    (cs |> map$(.a.b) |> list)[0].maker
def g(map, cs: C[]):
    (cs |> map$(.a) |> list)[0].maker
def h(cs: C[]):
    (cs |> map$(.a) |> list)[0].maker
"""
    path = tmp_path / "items.coco"
    path.write_text(code)
    analyzer = Engine(roots=[str(tmp_path)]).analyzer(str(path), wait=False)
    found = [
        [loc[1] for loc in analyzer.definitions(line, text.index(".maker") + 1)]
        for line, text in enumerate(code.splitlines()) if ".maker" in text
    ]
    assert found == [[1, 3]] * 5 + [[1]]


def test_goto_references(goto_project):
    analyzer, relative, sources, definitions, uses = goto_project
    for label, (path, line, start, end) in definitions.items():
        if not path.endswith(".coco") or label.startswith("@"):
            continue
        same = [group for group in GOTO_SAME if label in group]
        same = set(same[0] if same else [label])
        expected = set(location for location, name, labels in uses if same & set(labels))
        found = relative(analyzer(path).references(line, start, everywhere=True))
        assert len(set(found)) == len(found), label
        # (some of the uses aren't marked)
        marked = set(location for location, name, labels in uses)
        assert set(found) & marked == expected, label
        name = sources[path].splitlines()[line][start:end]
        for other_path, other_line, other_start, other_end in found:
            other_name = sources[other_path].splitlines()[other_line][other_start:other_end]
            assert other_name == name or (label, other_name) in (("Circle", "Round"), ("Circle", "Disc"), ("total", "final_total")), (label, other_name)
        in_file = relative(analyzer(path).references(line, start))
        assert set(in_file) <= set(found) and set(loc[0] for loc in in_file) == {path}, label
        # renaming changes all of them that have the same name, or none if there's no way to tell whether something is one of them
        #  (such as the .motor in map$(.motor))
        if label in ("Base.__init__", "<+>", "missing_name", "children", "motor", "wheels", "spares"):
            with pytest.raises(ValueError):
                analyzer(path).rename_locations(line, start)
        else:
            new_name, renamed = analyzer(path).rename_locations(line, start)
            assert new_name == name
            assert set(relative(renamed)) == set(loc for loc in found if sources[loc[0]].splitlines()[loc[1]][loc[2]:loc[3]] == name), label


def goto_locations(client, uri, position, request="definition", **params):
    """The (file name, line, character)s that a request about a position gives."""
    result = client.request("textDocument/" + request, dict({"textDocument": td(uri), "position": position}, **params))
    return [(os.path.basename(loc["uri"]), loc["range"]["start"]["line"], loc["range"]["start"]["character"]) for loc in result]


def write_files(directory, files):
    for path, text in files.items():
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        (directory / path).write_text(text, encoding="utf-8")


CIRCLES = {
    "circles-source/__init__.coco": "",
    "circles-source/shapes.coco": textwrap.dedent('''\
        class Shape:
            def grow(self, by) = self

        data Circle(r) from Shape
        data Square(side) from Shape:
            def grow(self, by) = Square(self.side + by)

        def unit() -> Shape = Circle(1)
    '''),
    "circles-source/other.coco": textwrap.dedent('''\
        from circles import shapes
        from circles.shapes import *
        bigger = Square(2).grow(by=3).grow(1)
        also = shapes.unit().grow(4)
    '''),
}
CIRCLES_MAIN = textwrap.dedent('''\
    from circles.shapes import Square, unit
    from .other import bigger
    square = Square(1).grow(2)
    grown = unit().grow(1)
    x = (square
''')


def test_goto_without_compiling(tmp_path):
    # in a package that's compiled into a directory with another name but hasn't been compiled yet, in a file with an error in it
    write_files(tmp_path, CIRCLES)
    client = LspClient(str(tmp_path))
    try:
        # (without waiting for it to compile)
        uri = client.open(str(tmp_path / "circles-source" / "main.coco"), CIRCLES_MAIN)
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 2, "Square")) == [("shapes.coco", 4, 5)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 0, "Square")) == [("shapes.coco", 4, 5)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 0, "shapes"), "declaration") == [("shapes.coco", 0, 0)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 2, "grow")) == [("shapes.coco", 5, 8)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 3, "grow(")) == [("shapes.coco", 1, 8)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 4, "square")) == [("main.coco", 2, 0)]
        # types
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 4, "square"), "typeDefinition") == [("shapes.coco", 4, 5)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 3, "unit"), "typeDefinition") == [("shapes.coco", 7, 4)]
        # (also of an attribute of something that isn't known, going by its name)
        priced = "class Money\ndata Item(price: Money)\nprices = map$(.price)\n"
        priced_uri = client.open(str(tmp_path / "circles-source" / "priced.coco"), priced)
        assert goto_locations(client, priced_uri, pos(priced, 2, "price)")) == [("priced.coco", 1, 10)]
        assert goto_locations(client, priced_uri, pos(priced, 2, "price)"), "typeDefinition") == [("priced.coco", 0, 6)]
        # what a class, and what a method of one, is inherited and overridden by
        shapes_text = CIRCLES["circles-source/shapes.coco"]
        shapes_uri = client.open(str(tmp_path / "circles-source" / "shapes.coco"), shapes_text)
        assert goto_locations(client, shapes_uri, pos(shapes_text, 0, "Shape"), "implementation") == [("shapes.coco", 3, 5), ("shapes.coco", 4, 5)]
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 3, "grow("), "implementation") == [("shapes.coco", 5, 8)]
        # references, in the files that are open and the ones that aren't
        everywhere = [("shapes.coco", 4, 5), ("shapes.coco", 5, 25), ("main.coco", 0, 27), ("main.coco", 2, 9), ("other.coco", 2, 9)]
        result = goto_locations(client, shapes_uri, pos(shapes_text, 4, "Square"), "references", context={"includeDeclaration": True})
        assert sorted(result) == sorted(everywhere)
        result = goto_locations(client, uri, pos(CIRCLES_MAIN, 2, "Square"), "references", context={"includeDeclaration": False})
        assert sorted(result) == sorted(everywhere[1:])
        # (open files are looked through as they are, rather than as they were saved)
        client.change(shapes_uri, "\n" + shapes_text, 2)
        assert goto_locations(client, uri, pos(CIRCLES_MAIN, 2, "Square")) == [("shapes.coco", 5, 5)]
        highlights = client.request("textDocument/documentHighlight", {"textDocument": td(uri), "position": pos(CIRCLES_MAIN, 2, "Square")})
        assert [(h["range"]["start"]["line"], h["range"]["start"]["character"]) for h in highlights] == [(0, 27), (2, 9)]
    finally:
        client.close()


def test_rename_in_other_files(tmp_path):
    directory = tmp_path / "circles-source"
    main = CIRCLES_MAIN.replace("x = (square\n", "print(square, bigger, grown, len([]))\n")
    files = dict((os.path.basename(path), text) for path, text in CIRCLES.items())
    files["main.coco"] = main
    write_files(directory, files)
    client = LspClient(str(tmp_path))
    try:
        uri = client.open(str(directory / "main.coco"), main)
        client.diagnostics(uri)  # (nothing can be renamed until it's compiled, which can take a while)

        def rename(line, name, new_name):
            position = {"textDocument": td(uri), "position": pos(main, line, name)}
            prepared = client.request("textDocument/prepareRename", position)
            assert prepared["placeholder"] == name and prepared["range"]["start"] == position["position"]
            changes = client.request("textDocument/rename", dict(position, newName=new_name))["changes"]
            changes = dict((os.path.basename(changed), edits) for changed, edits in changes.items())
            return dict((name, apply_edits(files[name], edits)) for name, edits in changes.items())

        def renamed(old, new, names):
            return dict((name, files[name].replace(old, new)) for name in names)

        assert rename(0, "Square", "Box") == renamed("Square", "Box", ("main.coco", "shapes.coco", "other.coco"))
        assert rename(1, "bigger", "biggest") == renamed("bigger", "biggest", ("main.coco", "other.coco"))
        # (a method, along with the one that it overrides)
        assert rename(2, "grow", "enlarge") == renamed("grow(", "enlarge(", ("main.coco", "shapes.coco", "other.coco"))
        # but not what isn't defined in the workspace, or when there's no way to tell what something else is
        write_files(directory, {"unknown.coco": "def grown(x) = x.grow(1)\n"})
        for line, name, message in (
            (4, "len", "isn't defined in this workspace"),
            (0, "shapes", "can't rename modules"),
            (2, "grow", "there's no way to tell whether it's the same one in unknown.coco:1"),
        ):
            for request in ("prepareRename", "rename"):
                with pytest.raises(LspError, match=message):
                    client.request("textDocument/" + request, {"textDocument": td(uri), "position": pos(main, line, name), "newName": "x"})
    finally:
        client.close()


def test_goto_outside_workspace(tmp_path):
    # a file that isn't in any workspace folder can still import what's next to it, and be in a package
    main = "from .b import f\nprint(f(1))\n"
    write_files(tmp_path, {
        "workspace/x.coco": "",
        "lone/helpers.coco": "def double(x) = x * 2\n",
        "lone/pkg/__init__.coco": "",
        "lone/pkg/a.coco": main,
        "lone/pkg/b.coco": "from helpers import double\ndef f(x) = double(x)\n",
    })
    client = LspClient(str(tmp_path / "workspace"))
    try:
        uri = client.open(str(tmp_path / "lone" / "pkg" / "a.coco"), main)
        client.diagnostics(uri)  # (nothing can be renamed until it's compiled, which can take a while)
        assert goto_locations(client, uri, pos(main, 1, "f(")) == [("b.coco", 1, 4)]
        references = goto_locations(client, uri, pos(main, 1, "f("), "references", context={"includeDeclaration": True})
        assert sorted(references) == [("a.coco", 0, 15), ("a.coco", 1, 6), ("b.coco", 1, 4)]
        with pytest.raises(LspError, match="defined outside of this workspace"):
            client.request("textDocument/rename", {"textDocument": td(uri), "position": pos(main, 1, "f("), "newName": "g"})
        # and one that was never saved
        text = "def g(x) = x\nprint(g(1))\n"
        client.notify("textDocument/didOpen", {"textDocument": {"uri": "untitled:Untitled-1", "languageId": "coconut", "version": 1, "text": text}})
        result = client.request("textDocument/definition", {"textDocument": td("untitled:Untitled-1"), "position": pos(text, 1, "g(")})
        assert [(loc["uri"], loc["range"]["start"]) for loc in result] == [("untitled:Untitled-1", pos(text, 0, "g"))]
    finally:
        client.close()


def test_goto_installed_packages(tmp_path):
    # packages in the project's environment, with their Coconut source, or with only what it was compiled to
    if not jedi_available():
        pytest.skip("finding compiled Python requires jedi")
    source = "\ndata Point(x, y)\n"
    write_files(tmp_path, {"sources/with_source.coco": source, "sources/without_source.coco": source})
    subprocess.check_call([sys.executable, "-m", "coconut", "sources", "compiled", "--package", "--quiet"], cwd=str(tmp_path))
    site_dir = make_venv(tmp_path / "project" / ".venv", {})
    for name in ("__coconut__.py", "with_source.py", "without_source.py"):
        os.rename(str(tmp_path / "compiled" / name), os.path.join(site_dir, name))
    os.rename(str(tmp_path / "sources" / "with_source.coco"), os.path.join(site_dir, "with_source.coco"))
    os.remove(str(tmp_path / "sources" / "without_source.coco"))
    main = "from with_source import Point\nfrom without_source import Point as Other\nprint(Point(1, 2).x, Other(1, 2))\n"
    write_files(tmp_path / "project", {"main.coco": main})
    client = LspClient(str(tmp_path / "project"), env=without_virtual_env())
    try:
        uri = client.open(str(tmp_path / "project" / "main.coco"), main)
        assert goto_locations(client, uri, pos(main, 2, "Point")) == [("with_source.coco", 1, 5)]
        assert goto_locations(client, uri, pos(main, 2, "x")) == [("with_source.coco", 1, 11)]
        (name, line, _), = goto_locations(client, uri, pos(main, 2, "Other"))
        with open(os.path.join(site_dir, name), encoding="utf-8") as f:
            assert name == "without_source.py" and "class Point" in f.read().splitlines()[line]
        # (which aren't the project's own to change, even though they're in its directory)
        with pytest.raises(LspError, match="defined outside of this workspace"):
            client.request("textDocument/rename", {"textDocument": td(uri), "position": pos(main, 2, "Point"), "newName": "P"})
    finally:
        client.close()


def test_goto_imported_modules(tmp_path, monkeypatch):
    # an import of a module only goes to the package that it's in if it could be what that's compiled to
    from coconut.lsp import resolve
    main = "import {name}\nprint({name})\n"
    names = ("json", "typing", "math", "one_file", "one_c_file", "one_package", "not_installed", "circles", "my_project")
    write_files(tmp_path, {
        "my-project/circles-source/__init__.coco": "",
        "packages/one_file.py": "",
        "packages/one_c_file" + importlib.machinery.EXTENSION_SUFFIXES[0]: "",
        "packages/one_package/__init__.py": "",
    })
    write_files(tmp_path / "my-project" / "circles-source", dict(("use_" + name + ".coco", main.format(name=name)) for name in names))
    monkeypatch.setattr(Analyzer, "package_dirs", lambda self: [str(tmp_path / "packages")])

    def own_imports():
        """Which of the names go to the package that they're imported in."""
        engine = Engine(roots=[str(tmp_path / "my-project")])
        for name in names:
            analyzer = engine.analyzer(str(tmp_path / "my-project" / "circles-source" / ("use_" + name + ".coco")), wait=False)
            if any(os.path.basename(loc[0]) == "__init__.coco" for loc in analyzer.definitions(1, len("print("))):
                yield name

    assert list(own_imports()) == ["circles", "my_project"]
    # (what Python 3.8 and 3.9 don't have)
    monkeypatch.delattr(sys, "stdlib_module_names", raising=False)
    assert list(own_imports()) == ["circles", "my_project"]
    assert all(resolve.is_standard_module(name) for name in ("sys", "json", "typing", "math"))
    assert not any(resolve.is_standard_module(name) for name in ("test", "pytest", "coconut", "not_installed"))


def test_goto_builtins(client, project):
    text = "print([1] |> fmap$((.+1)), len('a'))\nimport os.path\nos.path.join('a', 'b')\n"
    uri = client.open(os.path.join(project, "uses_builtins.coco"), text)
    (name, line, _), = goto_locations(client, uri, pos(text, 0, "fmap"))
    assert name == "__init__.pyi"  # (the type stub, rather than the header of a compiled file)
    if jedi_available():
        assert [loc[0] for loc in goto_locations(client, uri, pos(text, 0, "len"))] == ["builtins.pyi"]
        (name, line, _), = goto_locations(client, uri, pos(text, 2, "join"))
        assert name.split(".")[0] in ("posixpath", "ntpath", "genericpath")


def test_references_stop_when_cancelled(goto_project):
    analyzer, relative, sources, definitions, uses = goto_project
    path, line, start, end = definitions["Base"]
    for find in ("references", "rename_locations", "implementations"):
        kwargs = {"everywhere": True} if find == "references" else {}
        with pytest.raises(Cancelled):
            getattr(analyzer(path), find)(line, start, cancelled=lambda: True, **kwargs)


def test_references_to_parameters_of_unknown_functions(tmp_path):
    text = "import mod\ndef f(name) = name\nf(name=1)\ndef g(h: int -> int) = h(name=2) + mod(name=3)\n"
    write_files(tmp_path, {"a.coco": text, "mod.coco": ""})
    analyzer = Analyzer(str(tmp_path / "a.coco"), text, workspace_roots=[str(tmp_path)])
    assert [loc[1:3] for loc in analyzer.references(1, text.split("\n")[1].index("name"), everywhere=True)] == [(1, 6), (1, 14), (2, 2)]


def test_definitions_in_coconut_itself(tmp_path, monkeypatch):
    # not in the links to Coconut that are made for type checkers
    import coconut
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    if not jedi_available():
        pytest.skip("finding what's in installed packages requires jedi")
    make_venv(tmp_path / ".venv", {})
    text = "from coconut.api import parse\nparse('x')\n"
    locs = Analyzer(str(tmp_path / "main.coco"), text, workspace_roots=[str(tmp_path)]).definitions(1, 1)
    assert [loc[0] for loc in locs] == [os.path.join(os.path.dirname(os.path.abspath(coconut.__file__)), "api.py")], locs


def test_implementations_in_other_files(tmp_path):
    uses = "from shapes import Shape\n\ndata = Shape()  # a class that Shape: is\ndef area(shape: Shape) = shape.area()\n"
    files = {
        "shapes.coco": "class Shape:\n    def area(self) = 0\nclass Square(Shape):\n    def area(self) = 1\n",
        "names.coco": "from shapes import (  # (everything)\n    \\Shape,  # used :)\n    Square as Sq,\n)\n",
        "all_names.coco": "from names import *\n",
        "a.coco": "import shapes as s\n\nclass A(s.Shape): pass\n",
        "b.coco": "from names import Shape as S\nFigure = S\nclass B(\n    Figure,\n):\n    def area(self) = 2\n",
        "c.coco": "def make():\n    from all_names import Sq\n    data C(x) from Sq:\n        def area(self) = 3\n    C(1)\n",
        "d.coco": "if True: from shapes import Shape as D0\nclass D(D0[int], metaclass=type):\n    x = 1\n",
        "e.coco": "from shapes import operator ++, Shape as Sh\n\nclass E(Sh)\n",
        "aliases.coco": "import names as n\nAlias = n.Shape  # another name\nAlias2 = Alias\n",
        "f.coco": "from aliases import Alias2 as F0\nclass F(F0): pass\n",
        "g.coco": "import aliases\ndata G(x) from aliases.Alias\n",
    }
    files.update(("uses_{i}.coco".format(i=i), uses) for i in range(3))
    write_files(tmp_path, files)
    analyzer = Analyzer(str(tmp_path / "shapes.coco"), files["shapes.coco"], workspace_roots=[str(tmp_path)])

    def found(line, name):
        locations = analyzer.implementations(line, files["shapes.coco"].split("\n")[line].index(name))
        return sorted((os.path.basename(loc[0]), loc[1]) for loc in locations)

    assert found(0, "Shape") == [("a.coco", 2), ("b.coco", 2), ("c.coco", 2), ("d.coco", 1), ("e.coco", 2), ("f.coco", 1), ("g.coco", 1), ("shapes.coco", 2)]
    assert found(1, "area") == [("b.coco", 5), ("c.coco", 3), ("shapes.coco", 3)]
    # (going through everything in all of the files that only use a class would take a long time in a big project)
    assert not any(os.path.basename(path).startswith("uses_") for path in analyzer.files.scopes)
    references = analyzer.references(0, len("class "), everywhere=True)
    assert set(os.path.basename(loc[0]) for loc in references) == set(files) - {"c.coco", "all_names.coco", "f.coco", "g.coco"}


def test_goto_attributes_in_patterns(tmp_path):
    # (which are checked for, unless they're on the left of an =)
    text = """class Color:
    RED = 1
    def __init__(self, xs):
        self.first, self.rest = xs

def is_red(color) = match color:
    case Color.RED = True
    case _ = False

case def is_red2:
    case(Color.RED) = True
"""
    analyzer = Analyzer(str(tmp_path / "colors.coco"), text, workspace_roots=[str(tmp_path)])
    for line in (6, 10):
        assert [loc[1:] for loc in analyzer.definitions(line, text.split("\n")[line].index("RED"))] == [(1, 4, 7)]
    assert [loc[1:] for loc in analyzer.definitions(3, 13)] == [(3, 13, 18)]


def test_goto_unknown_types(tmp_path):
    # attributes (and keyword arguments) of what isn't known go to the only things that have them
    text = textwrap.dedent('''\
        data Settings(width, height):
            def scaled(self, factor) = self._replace(width=self.width * factor)

        def wider(settings) = settings.scaled(factor=2).width
        def shorter(settings) = settings._replace(height=1)
        def shout(text) = text.upper()
    ''')
    write_files(tmp_path, {"settings.coco": text})
    analyzer = Engine(roots=[str(tmp_path)]).analyzer(str(tmp_path / "settings.coco"), wait=False)

    def goto(line, name):
        start = pos(text, line, name)
        return [(os.path.basename(loc[0]),) + tuple(loc[1:3]) for loc in analyzer.definitions(start["line"], start["character"])]

    assert goto(3, "scaled") == [("settings.coco", 1, 8)]
    assert goto(3, "factor") == [("settings.coco", 1, 21)]
    assert goto(3, "width") == [("settings.coco", 0, 14)]
    assert goto(4, "height") == [("settings.coco", 0, 21)]
    if jedi_available():
        assert [loc[0] for loc in goto(5, "upper")] == ["builtins.pyi"]


def test_rename_with_modules_as_values(tmp_path):
    # the functions of a module that's used as a value can be used by anything that isn't known
    text = "def run(x) = x\n"
    write_files(tmp_path, {
        "first.coco": text,
        "second.coco": text,
        "either.coco": "import first\nimport second\nprint([module.run(1) for module in (first, second)])\n",
    })
    analyzer = Engine(roots=[str(tmp_path)]).analyzer(str(tmp_path / "first.coco"), wait=False)
    with pytest.raises(ValueError, match="it could also be something else in either.coco:3"):
        analyzer.rename_locations(0, 4)
    write_files(tmp_path, {"either.coco": "import first\ndef run_in(module) = module.run(1)\nrun_in(first)\n"})
    with pytest.raises(ValueError, match="there's no way to tell whether it's the same one in either.coco:2"):
        analyzer.rename_locations(0, 4)
    write_files(tmp_path, {"either.coco": "import first\ndef run_it(thing) = thing.run(1)\nfirst.run(1)\n"})
    name, locations = analyzer.rename_locations(0, 4)
    assert name == "run" and [loc[1:] for loc in locations] == [(0, 4, 7), (2, 6, 9)]


def test_references_and_highlight(client, main_uri):
    result = client.request("textDocument/references", {
        "textDocument": td(main_uri), "position": pos(MAIN, 12, "p"), "context": {"includeDeclaration": True},
    })
    starts = [r["range"]["start"] for r in result]
    assert pos(MAIN, 12, "p") in starts and pos(MAIN, 13, "p.", 0) in starts
    highlights = client.request("textDocument/documentHighlight", {"textDocument": td(main_uri), "position": pos(MAIN, 6, "a", 0, 1)})
    assert len(highlights) == 2


def test_rename(client, main_uri):
    prep = client.request("textDocument/prepareRename", {"textDocument": td(main_uri), "position": pos(MAIN, 9, "n)")})
    assert prep["placeholder"] == "n"
    edit = client.request("textDocument/rename", {"textDocument": td(main_uri), "position": pos(MAIN, 9, "n)"), "newName": "k"})
    edits = edit["changes"][main_uri]
    assert len(edits) == 3
    assert all(e["range"]["start"]["line"] == 9 for e in edits)
    with pytest.raises(LspError):
        client.request("textDocument/rename", {"textDocument": td(main_uri), "position": pos(MAIN, 9, "n)"), "newName": "not valid"})


def test_document_symbols(client, main_uri):
    symbols = client.request("textDocument/documentSymbol", {"textDocument": td(main_uri)})
    names = [s["name"] for s in symbols]
    assert names[:5] == ["Point", "add", "fact", "result", "p"]
    point = symbols[0]
    assert point["detail"] == "data"
    assert [c["name"] for c in point["children"]] == ["norm"]
    fact = symbols[2]
    assert fact["range"]["start"]["line"] == 8 and fact["range"]["end"]["line"] == 9


def test_union_document_symbols(client, project):
    text = (
        "union Expr:\n"
        "    data Num(n: int)\n"
        "    union Op:\n"
        "        data Add(left: Expr, right: Expr)\n"
        "    class Hole\n"
        "    with:\n"
        "        def size(self) -> int = 1\n"
        "x = Num(1)\n"
    )
    uri = client.open(os.path.join(project, "union_symbols.coco"), text)
    client.diagnostics(uri)
    symbols = client.request("textDocument/documentSymbol", {"textDocument": td(uri)})
    # (a union is shown with its variants, including those of the unions in it, and the methods of its with: block in it)
    assert [s["name"] for s in symbols] == ["Expr", "x"]
    expr = symbols[0]
    assert expr["detail"] == "union"
    assert expr["range"]["start"]["line"] == 0 and expr["range"]["end"]["line"] == 6
    assert [c["name"] for c in expr["children"]] == ["Num", "Op", "Hole", "size"]
    num, op, hole, size = expr["children"]
    assert num["detail"] == "data" and op["detail"] == "union"
    assert [c["name"] for c in op["children"]] == ["Add"]


def test_symbols_from_source(client, project):
    text = (
        "from typing import Iterable, Any as Anything, TypeForm\n"
        "import os.path\n"
        "data Vec(x: int, y: int):\n"
        "    case def scaled:\n"
        "        case(self, 1) = self\n"
        "        case(self, by) = (\n"
        "            Vec(self.x * by, self.y * by)\n"
        "        )\n"
        "\n"
        "# after\n"
        "case def total:\n"
        "    type(vecs: Iterable[Vec]) -> Anything\n"
        "    case([]) = os.path.sep\n"
        "    case(vecs) = 1\n"
        "\n"
        "last = (\n"
        "    1\n"
        ")\n"
    )
    uri = client.open(os.path.join(project, "symbols_from_source.coco"), text)
    client.diagnostics(uri)
    symbols = client.request("textDocument/documentSymbol", {"textDocument": td(uri)})
    # (what's only imported isn't defined here, whatever imports are compiled to)
    assert [s["name"] for s in symbols] == ["Vec", "total", "last"]
    vec, total, last = symbols
    # (each covers everything in it, for breadcrumbs and sticky scroll, including cases that aren't compiled to anything in it)
    scaled, = [c for c in vec["children"] if c["name"] == "scaled"]
    assert (scaled["range"]["start"]["line"], scaled["range"]["end"]["line"]) == (3, 7)
    assert (vec["range"]["start"]["line"], vec["range"]["end"]) == (2, {"line": 7, "character": 9})
    assert (total["range"]["start"]["line"], total["range"]["end"]["line"]) == (10, 13)
    # (also while the file doesn't compile, and if it hasn't ever)
    broken = text.replace("    case(vecs) = 1\n", "    case([x]) = 1\n    case(vecs) = 1 +\n")
    for broken_uri, version in ((uri, 2), (os.path.join(project, "symbols_from_broken_source.coco"), 1)):
        if version == 1:
            broken_uri = client.open(broken_uri, broken)
        else:
            client.change(broken_uri, broken, version)
        assert any(d["severity"] == 1 for d in client.diagnostics(broken_uri, version=version))
        symbols = client.request("textDocument/documentSymbol", {"textDocument": td(broken_uri)})
        total, = [s for s in symbols if s["name"] == "total"]
        assert (total["range"]["start"]["line"], total["range"]["end"]["line"]) == (10, 14)


def test_workspace_symbols(client, main_uri):
    result = client.request("workspace/symbol", {"query": "trip"})
    assert [r["name"] for r in result] == ["triple"]
    assert result[0]["location"]["uri"].endswith("helpers.coco")
    result = client.request("workspace/symbol", {"query": "Point"})
    assert any(r["name"] == "Point" for r in result)


def test_completion_while_typing(client, project):
    path = os.path.join(project, "typing.coco")
    base = MAIN.replace("from helpers import double\n", "")
    uri = client.open(path, base)
    client.diagnostics(uri)
    # start typing a new line: the document no longer compiles, completion must still work
    typed = base + "p.no"
    client.change(uri, typed, 2)
    line = len(typed.splitlines()) - 1
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": line, "character": 4}})
    labels = [i["label"] for i in result["items"]]
    assert "norm" in labels
    typed = base + "os.path.jo"
    client.change(uri, typed, 3)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": line, "character": 10}})
    assert "join" in [i["label"] for i in result["items"]]
    # completion inside a method body, on self
    typed = base.replace(
        "    def norm(self) = (self.x**2 + self.y**2)**0.5\n",
        "    def norm(self) = (self.x**2 + self.y**2)**0.5\n    def other(self):\n        self.\n",
    )
    client.change(uri, typed, 4)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 5, "character": 13}})
    labels = [i["label"] for i in result["items"]]
    assert "norm" in labels and "x" in labels
    # Coconut built-ins and keywords
    typed = base + "fm"
    client.change(uri, typed, 5)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": line, "character": 2}})
    fmap = [i for i in result["items"] if i["label"] == "fmap"]
    assert fmap and "Coconut" in fmap[0]["documentation"]["value"]


ATTRIBUTE_COMPLETION = textwrap.dedent('''\
    import io
    data Point(x: int, y: int = 0):
        def total(self) -> int = self.¦x + self.y
        @property
        def shifted(self) = self |> .¦total()
    union Shape:
        data Circle(radius: float)
        data Dot
        with:
            def area(self) = self.¦radius
            def doubled(self) = match self:
                case Circle() as c = c.¦radius * 2
                case Dot() = 0
    class Failed(Exception):
        def __init__(self, code: int):
            self.code = code
    def by_x(points: Point[], name: str) = points |> map$(.¦x) |> list |> name.¦join
    def show(named) = [f"{name} {point.¦x}" for name, point in named]
    def next_x(point: Point) = result where:
        result = point.¦x + 1
    def load():
        try:
            open("f")
        except* Failed as group:
            print(group.¦exceptions)
        try:
            open("f")
        except Failed as err:
            print(err.¦code)
    move = p => p |> (.¦x += 1)
    after = Point(1).¦y; before = "a.¦b" + io.¦StringIO("")  # a comment.¦b
    case def f:
        type(self: Point, final shape: Shape, /, n: int = 0, *, key: Point) -> int
        case(p, Circle(r), n if n.¦real > 3) = p.¦x + n.¦real
        case(p, s, _, key=k) = s.¦area()
''')


def test_tuple_attribute_completion(client, project):
    # a data type's own fields and methods come before the ones it only has since it's a tuple, which jedi gives
    text = "data Point(x: int, y: int = 0):\n    def total(self) -> int = self.x + self.y\nafter = Point(1)"
    uri = client.open(os.path.join(project, "tuples.coco"), text)
    client.diagnostics(uri)
    client.change(uri, text + ".", 2)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 2, "character": len("after = Point(1).")}})
    shown = [item["label"] for item in sorted(result["items"], key=lambda item: item["sortText"])]
    assert {"x", "y", "total"} <= set(shown)
    if jedi_available():
        assert max(shown.index(name) for name in ("x", "y", "total")) < min(shown.index(name) for name in ("count", "index")), shown


def test_attribute_completion(client, project):
    # what's after a dot, once there's nothing there yet, wherever in a statement that is
    uri = client.open(os.path.join(project, "attributes.coco"), ATTRIBUTE_COMPLETION.replace("¦", ""))
    client.diagnostics(uri)
    expected = [
        # (what completion gives, and what it doesn't)
        ({"x", "y", "total", "shifted"}, {"radius", "print"}),
        ({"x", "y", "total", "shifted"}, {"radius", "print"}),
        ({"radius", "area"}, {"x"}),
        ({"radius", "area"}, {"x"}),
        ({"x", "radius"}, {"print"}),  # (it isn't known what this is an attribute of)
        ({"join", "upper"}, {"x"}),
        ({"x", "radius"}, {"print"}),  # (nor for this one)
        ({"x", "total"}, {"radius"}),
        ({"exceptions", "split"}, {"code"}),
        ({"code", "args"}, {"exceptions"}),
        ({"x", "radius"}, {"print"}),
        ({"x", "total"}, {"radius"}),
        (set(), {"b", "x"}),
        ({"StringIO"}, {"x"}),
        (set(), {"b", "x"}),
        ({"real"}, {"x"}),  # (cases' parameters have the types that the case def's type signatures give them)
        ({"x", "total"}, {"radius"}),
        ({"real"}, {"x"}),
        ({"area"}, {"x"}),
    ]
    places = list(re.finditer(r"¦\w+", ATTRIBUTE_COMPLETION))
    assert len(places) == len(expected)
    for version, (place, (included, excluded)) in enumerate(zip(places, expected), 2):
        before = ATTRIBUTE_COMPLETION[:place.start()].replace("¦", "")
        client.change(uri, before + ATTRIBUTE_COMPLETION[place.end():].replace("¦", ""), version)
        line, character = before.count("\n"), len(before) - before.rfind("\n") - 1
        result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": line, "character": character}})
        labels = [item["label"] for item in result["items"]]
        assert included <= set(labels) and not excluded & set(labels) and len(set(labels)) == len(labels), (before.split("\n")[-1], labels)
    # (including attributes of what's in the files that it imports from)
    text = "from main import Point\nmove = (.x"
    client.change(uri, text, len(places) + 2)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 1, "character": 10}})
    assert [item["label"] for item in result["items"]] == ["x"]


def test_function_attributes(client, project):
    # functions have attributes too, including ones in f-strings and ones that are only known to be functions by how they're used
    lines = [
        "def handler(x) = x + 1",
        "class Router:",
        "    def route(self, handler, then: int -> str) =",
        "        names = (handler.__name__, then.__name__, self.route.__name__)",
        "        f'{handler.__code__} {route_all.__code__}'",
        "def route_all(routers) = routers |> map$(.route(handler, str)) |> list",
        "print(handler.__name__, handler.__code__.co_name, (.__name__))",
    ]
    text = "\n".join(lines) + "\n"
    uri = client.open(os.path.join(project, "functions.coco"), text)
    client.diagnostics(uri)
    version = 1
    for i, line in enumerate(lines):
        for match in re.finditer(r"\.(__\w+__)", line):
            name = match.group(1)
            result = client.request("textDocument/hover", {"textDocument": td(uri), "position": {"line": i, "character": match.start(1)}})
            # (a method's are properties, as in 'def __name__(self) -> str')
            assert result and re.search(name + r".*(: |-> )" + ("str" if name == "__name__" else "CodeType"), result["contents"]["value"]), (line, name, result)
            version += 1
            typed = lines[:i] + [line[:match.start(1)] + line[match.end(1):]] + lines[i + 1:]
            client.change(uri, "\n".join(typed) + "\n", version)
            result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": i, "character": match.start(1)}})
            labels = [item["label"] for item in result["items"]]
            assert {"__name__", "__code__"} <= set(labels) and len(set(labels)) == len(labels), (line, labels)
            version += 1
            client.change(uri, text, version)
            client.diagnostics(uri)


def test_signature_help(client, main_uri, project):
    path = os.path.join(project, "sig.coco")
    text = "def add(a, b) = a + b\nadd(1, "
    uri = client.open(path, text)
    result = client.request("textDocument/signatureHelp", {"textDocument": td(uri), "position": {"line": 1, "character": 7}})
    assert result["signatures"][0]["label"] == "add(a, b)"
    assert result["activeParameter"] == 1


SIGNATURES = textwrap.dedent('''\
    import helpers
    def pairs[T](xs: T[], key: T -> int, /, by: (int; int) = (1, 2), *, start=0, **rest) -> (T; int)[] = []
    case def size:
        """The size of xs."""
        type(xs: int[], by: int = ...) -> int
        case([], by=1) = 0
        case([_] + xs, by=1) = size(xs, by) + 1
    case def pick:
        case(int() as n) = n
        case(
            x,  # (the bigger one)
            y if x > y,
        ) = y
    match def fact(0) = 1
    addpattern def fact(n) = n * fact(n - 1)
    union Shape:
        data Circle(radius: float, name: str = "a, b")
        data Dot
        with:
            def scaled(self, by: float) -> Shape = self
    class Loader:
        def __init__(self, path: str?):
            self.path = path
        @staticmethod
        def open_all(paths: str[]) = paths
        def load(self) -> str = self.path or ""
''')


def test_signature_help_shows_source(client, project):
    # signatures are shown the way they're written in the Coconut source, however something is called
    uri = client.open(os.path.join(project, "signatures.coco"), SIGNATURES)
    client.diagnostics(uri)
    pairs = "pairs[T](xs: T[], key: T -> int, /, by: (int; int) = (1, 2), *, start=0, **rest) -> (T; int)[]"
    for version, (call, signatures, active) in enumerate([
        ("pairs(", [pairs], "xs: T[]"),
        ("pairs([1, 2], x => x, ", [pairs], "by: (int; int) = (1, 2)"),
        ("pairs([1, 2], x => x, start=", [pairs], "start=0"),
        ("pairs([1, 2], x => x, other=", [pairs], "by: (int; int) = (1, 2)"),
        ("xs |> pairs$(?, ", [pairs], "key: T -> int"),
        ("print(pairs(\n    [(1, 2)],  # (a comment\n    [f(')'), ", [pairs], "key: T -> int"),
        ("size([1], ", ["size(xs: int[], by: int = ...) -> int"], "by: int = ..."),
        ("pick(1, ", ["pick(int() as n)", "pick(x, y if x > y)"], "y if x > y"),
        ("fact(", ["fact(0)", "fact(n)"], "0"),
        ("Circle(1, ", ['Circle(radius: float, name: str = "a, b")'], 'name: str = "a, b"'),
        ("Dot(", ["Dot()"], None),
        ("Dot().scaled(", ["scaled(by: float) -> Shape"], "by: float"),
        ("Loader(", ["Loader(path: str?)"], "path: str?"),
        ("Loader(None).open_all(", ["open_all(paths: str[])"], "paths: str[]"),
        ("Loader(None).load(", ["load() -> str"], None),
        ("helpers.double(", ["double(x)"], "x"),
        ("safe_call(int, ", ["safe_call(func, /, *args, **kwargs)"], "*args"),
        ("def as_hex(x: float) = x.hex(", ["hex() -> str"], None),
        ("def new(x, ", [], None),
        ("(1, ", [], None),
    ], 2):
        text = SIGNATURES + call
        client.change(uri, text, version)
        position = {"line": text.count("\n"), "character": len(text) - text.rfind("\n") - 1}
        result = client.request("textDocument/signatureHelp", {"textDocument": td(uri), "position": position})
        labels = [signature["label"] for signature in result["signatures"]] if result else []
        assert labels == signatures, (call, labels)
        if active is not None:
            shown = result["signatures"][result["activeSignature"]]
            assert shown["parameters"][result["activeParameter"]]["label"] == active, (call, result)
            assert active in shown["label"]


def test_compiled_request(client, main_uri):
    result = client.request("coconut/compiled", {"textDocument": td(main_uri)})
    assert result["upToDate"]
    assert "class Point" in result["compiled"]
    info = client.request("coconut/info", {})
    assert info["coconut_version"]


def test_settings_change_recompiles(client, project):
    # 'match x:' style errors aside, use a target-dependent feature: walrus requires 3.8+
    text = "if (n := 10) > 5:\n    print(n)\n"
    uri = client.open(os.path.join(project, "target.coco"), text)
    assert [d for d in client.diagnostics(uri) if d["severity"] == 1] == []
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"target": "2.7"}}})
    diags = client.diagnostics(uri)
    assert any(d["severity"] == 1 for d in diags), diags
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"target": "sys"}}})
    assert [d for d in client.diagnostics(uri) if d["severity"] == 1] == []
    # (clearing it in the editor goes back to the default)
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"target": "2.7"}}})
    assert any(d["severity"] == 1 for d in client.diagnostics(uri))
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"target": ""}}})
    assert [d for d in client.diagnostics(uri) if d["severity"] == 1] == []


PURE_CODE = textwrap.dedent('''\
    def total(xs):
        acc = []
        acc.append(sum(xs))
        return acc
''')


def test_pure_setting(client, project):
    uri = client.open(os.path.join(project, "impure.coco"), PURE_CODE)
    assert not any("'pure'" in d["message"] for d in client.diagnostics(uri))
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"pure": True}}})
    diags = [d for d in client.diagnostics(uri) if "mutating method" in d["message"]]
    assert len(diags) == 1 and diags[0]["range"]["start"]["line"] == 2, diags
    assert "(turn off 'pure' in your editor's settings to dismiss)" in diags[0]["message"], diags
    client.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"pure": False}}})
    assert not any("'pure'" in d["message"] for d in client.diagnostics(uri))


def test_coconut_lsp_flags_set_defaults(project):
    # flags passed to 'coconut --lsp' become the server's default settings
    c = LspClient(project, cmd=[sys.executable, "-m", "coconut", "--lsp", "--strict", "--pure"])
    try:
        uri = c.open(os.path.join(project, "impure_cli.coco"), PURE_CODE + "x = 1\nx = 2\nf = lambda: 1\ng = u'a'\n")
        diags = c.diagnostics(uri)
        reassigned = [d for d in diags if "reassignment of variable 'x'" in d["message"]]
        # reported once (as a style error)
        assert len(reassigned) == 1 and reassigned[0]["code"] == "CoconutStyleError", diags
        # only a warning, even with --strict, since whether a method mutates anything is only a guess from its name
        mutating = [d for d in diags if "mutating method" in d["message"]]
        assert len(mutating) == 1 and mutating[0]["severity"] == 2 and "(remove --pure to dismiss)" in mutating[0]["message"], diags
        # and so are all of the errors that --strict would give, wherever they are
        assert [d["severity"] for d in diags] == [2] * 4, diags
        old_lambda, = [d for d in diags if "Python-style lambda" in d["message"]]
        assert old_lambda["range"] == rng(6, 4, 6, 11), diags
        assert old_lambda["data"]["fix"]["newText"] == "() =>", diags
        u_string, = [d for d in diags if "unicode string" in d["message"]]
        assert u_string["range"]["start"]["line"] == 7 and u_string["data"]["fix"]["title"] == "Remove 'u'", diags
        # (even with a syntax error after them)
        uri = c.open(os.path.join(project, "broken_cli.coco"), "f = lambda: 1\ng = 1 +* 2\n")
        diags = c.diagnostics(uri)
        assert [(d["code"], d["severity"], d["range"]["start"]["line"]) for d in diags] == [("CoconutParseError", 1, 1), ("CoconutStyleError", 2, 0)], diags
    finally:
        c.close()


def test_project_config(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.coconut]\npure = true\n')
    impure = tmp_path / "impure.coco"
    impure.write_text(PURE_CODE)
    c = LspClient(str(tmp_path))
    try:
        uri = c.open(str(impure), PURE_CODE)
        diags = [d for d in c.diagnostics(uri) if "mutating method" in d["message"]]
        assert len(diags) == 1 and "(remove 'pure' from [tool.coconut] in pyproject.toml to dismiss)" in diags[0]["message"], diags
        # (the editor's target takes precedence, also if it's the default, until it's cleared)
        (tmp_path / "pyproject.toml").write_text('[tool.coconut]\npure = true\ntarget = "2.7"\n')
        uri = c.open(str(tmp_path / "walrus.coco"), "if (n := 10) > 5:\n    print(n)\n")
        assert any(d["severity"] == 1 for d in c.diagnostics(uri))
        for target, has_error in (("sys", False), ("", True)):
            c.notify("workspace/didChangeConfiguration", {"settings": {"coconut": {"target": target}}})
            assert any(d["severity"] == 1 for d in c.diagnostics(uri)) == has_error, target
    finally:
        c.close()
    code, out, err = run_cli("check", str(impure))
    assert "mutating method 'append'" in out, out + err
    (tmp_path / "pyproject.toml").write_text('[tool.coconut]\npure = 1\n')
    code, out, err = run_cli("check", str(impure))
    assert "invalid project configuration" in out and "must be true or false" in out, out + err


def test_cross_module_intelligence(client, project):
    # helpers.coco has no compiled helpers.py, so jedi only sees it through the overlay
    assert not os.path.exists(os.path.join(project, "helpers.py"))
    text = "import helpers\nfrom helpers import double\nhelpers.tr\ndouble(\n"
    uri = client.open(os.path.join(project, "importer.coco"), text)
    client.diagnostics(uri)
    result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 2, "character": 10}})
    assert "triple" in [i["label"] for i in result["items"]]
    sig = client.request("textDocument/signatureHelp", {"textDocument": td(uri), "position": {"line": 3, "character": 7}})
    assert sig["signatures"][0]["label"] == "double(x)"
    hover = client.request("textDocument/hover", {"textDocument": td(uri), "position": {"line": 1, "character": 22}})
    assert "double(x)" in hover["contents"]["value"]
    result = client.request("textDocument/definition", {"textDocument": td(uri), "position": {"line": 3, "character": 2}})
    assert result and result[0]["uri"].endswith("helpers.coco")
    assert result[0]["range"]["start"] == {"line": 0, "character": 4}


def test_completion_before_imports_are_compiled(tmp_path):
    pytest.importorskip("jedi")
    from coconut.lsp.overlay import Overlay
    write_files(tmp_path, {"proj/helpers.coco": HELPERS})
    path, text = str(tmp_path / "proj" / "main.coco"), "import helpers\nhelpers.tr\n"
    overlay = Overlay(lambda text: "def triple(x):\n    return x * 3\n", str(tmp_path / "mirror"))

    def completions():
        analyzer = Analyzer(path, text, workspace_roots=[str(tmp_path / "proj")], overlay=overlay)
        return [item["label"] for item in analyzer.completions(1, len("helpers.tr"))]

    # (this is what the server does when something's completed as soon as a new project is opened)
    completions()
    overlay.prepare(path, text, [str(tmp_path / "proj")])
    assert completions() == ["triple"]


def test_overlay_file_in_use(tmp_path, monkeypatch):
    # what another process, such as a type checker, is reading can't be replaced on Windows, and so gets replaced later instead
    from coconut.lsp.overlay import Overlay
    root = tmp_path / "proj"
    write_files(root, {"main.coco": "import a\n", "a.coco": "x = 1\n"})
    overlay = Overlay(lambda code: "# compiled\n" + code, str(tmp_path / "mirror"))

    def prepare():
        overlay.prepare(str(root / "main.coco"), "import a\n", [str(root)])
        mirrored = Path(overlay.mirror_path(str(root / "a.coco"), [str(root)]))
        assert not list(mirrored.parent.glob("*.tmp"))
        return mirrored.read_text()

    assert prepare() == "# compiled\nx = 1\n"
    (root / "a.coco").write_text("x = 22\n")
    set_age(root / "a.coco", 60)
    with monkeypatch.context() as patched:
        def replace(old, new):
            raise PermissionError(13, "Access is denied", old, 5, new)
        patched.setattr(os, "replace", replace)
        assert prepare() == "# compiled\nx = 1\n"
    assert prepare() == "# compiled\nx = 22\n"


def test_overlay_windows_file_names(tmp_path, monkeypatch):
    # what the MCP server calls code that isn't in a file can't be the name of a file on Windows
    from coconut.lsp import overlay as overlay_module
    monkeypatch.setattr(overlay_module, "WINDOWS", True)
    overlay = overlay_module.Overlay(lambda code: "# compiled\n" + code, str(tmp_path / "mirror"))
    path = str(tmp_path / "<code>.coco")
    mirrored = Path(overlay.mirror_path(path, [str(tmp_path)]))
    assert mirrored.name == "_code_.py" and mirrored.parent.parent == tmp_path / "mirror"


def test_module_completion(tmp_path):
    write_files(tmp_path, {
        "shapes/__init__.coco": "from .round import Circle as Round\nfrom .flat import *\nimport os\nunit = 1\n",
        "shapes/round.coco": "import sys\ndata Circle(r)\n",
        "shapes/flat.coco": "from .round import Circle\n\ndef square(x) = x\ndef _hidden() = 1\nclass Flat\noperator ++\ndef (x) ++ (y) = x\n",
    })

    def completions(text):
        analyzer = Analyzer(str(tmp_path / "main.coco"), text, workspace_roots=[str(tmp_path)])
        return dict((item["label"], item["kind"]) for item in analyzer.completions(text.count("\n"), len(text.split("\n")[-1])))

    # (these files haven't been compiled, so only their source has them)
    assert completions("import shapes.flat as flat\nflat.") == {"square": 3, "_hidden": 3, "Flat": 7}
    assert completions("from shapes import flat\nprint(flat.s") == {"square": 3}
    # a package also has what it imports
    found = completions("import shapes\nshapes.")
    assert {"Round": 6, "square": 3, "Flat": 7, "unit": 6}.items() <= found.items() and "_hidden" not in found and "Circle" not in found, found


@pytest.mark.skipif(not hasattr(os, "getuid"), reason="needs POSIX permissions")
def test_overlay_dir(tmp_path, monkeypatch):
    from coconut.lsp import overlay
    monkeypatch.setattr(overlay.sys, "platform", "linux")
    monkeypatch.setattr(overlay.tempfile, "mkdtemp", lambda prefix: "temporary")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "caches"))
    mirror = tmp_path / "caches" / "coconut-language-server" / "mirror"
    old_umask = os.umask(0o002)
    try:
        # the same directory every time, even if new directories can be written to by the user's group
        for _ in range(2):
            assert overlay.default_base_dir() == str(mirror)
            assert not mirror.stat().st_mode & 0o077 and not mirror.parent.stat().st_mode & 0o077
        mirror.parent.chmod(0o775)
        assert overlay.default_base_dir() == str(mirror)
        # but never one that others could have put something in
        mirror.chmod(0o777)
        assert overlay.default_base_dir() == "temporary"
        monkeypatch.setenv("XDG_CACHE_HOME", "relative")
        monkeypatch.chdir(tmp_path)
        assert overlay.default_base_dir() == "temporary"
        assert not (tmp_path / "relative").exists()
    finally:
        os.umask(old_umask)


def test_mypy_type_checking(project):
    pytest.importorskip("mypy")
    client = LspClient(project, init_options={"mypy": True})
    try:
        text = "def g() -> int = 1\ndef f(x: int) -> str = x\nw: str = g()\nok: int = g()\n"
        uri = client.open(os.path.join(project, "typed.coco"), text)
        diags = client.wait_notification(
            "textDocument/publishDiagnostics",
            lambda p: p["uri"] == uri and any(d.get("source") == "mypy" for d in p["diagnostics"]),
            timeout=330,  # a cold mypy run on a slow CI machine can take a while
        )["diagnostics"]
        mypy = sorted((d["range"]["start"]["line"], d["range"]["start"]["character"], d["code"]) for d in diags if d.get("source") == "mypy")
        assert mypy == [(1, 23, "return-value"), (2, 9, "assignment")], diags
    finally:
        client.close()


@pytest.mark.parametrize("setting", [True, "auto"])
def test_pyright_type_checking(project, setting):
    pytest.importorskip("pyright")
    client = LspClient(project, init_options={"pyright": setting})
    try:
        text = "def g() -> int = 1\ndef f(x: int) -> str = x\nw: str = g()\nok: int = g()\n"
        uri = client.open(os.path.join(project, "typed.coco"), text)
        diags = client.wait_notification(
            "textDocument/publishDiagnostics",
            lambda p: p["uri"] == uri and any(d.get("source") == "pyright" for d in p["diagnostics"]),
            timeout=330,  # the first run may have to install Pyright's Node.js package
        )["diagnostics"]
        pyright = sorted((d["range"]["start"]["line"], d["range"]["start"]["character"], d["code"]) for d in diags if d.get("source") == "pyright")
        assert pyright == [(1, 23, "reportReturnType"), (2, 9, "reportAssignmentType")], diags
    finally:
        client.close()


def test_checker_output_encoding():
    # what type checkers write is read as UTF-8, whatever encoding Python uses by default (e.g. on Windows)
    code = r"""
import sys
from coconut.lsp.typecheck import run_checker
raw = r"import sys; sys.stdout.buffer.write(b'\xc2\xa0')"
encoded = r"print(u'\u03c0')"
print([ascii(run_checker("test", [sys.executable, "-c", args], None, 60)[0].strip("\r\n")) for args in (raw, encoded)])
"""
    env = dict(os.environ, LC_ALL="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
    env.pop("PYTHONIOENCODING", None)
    env["PYTHONPATH"] = os.pathsep.join(path for path in sys.path if path)
    out = subprocess.check_output([sys.executable, "-c", code], env=env)
    assert out.decode("ascii").strip() == str([ascii("\xa0"), ascii("\u03c0")])


def test_pyright_server_notices_changes(tmp_path, monkeypatch):
    # Pyright keeps running between checks, but finds what it would if it had just been started
    pytest.importorskip("pyright")
    from coconut.lsp import typecheck
    from coconut.lsp.pyright_server import CheckDropped, PyrightServers
    # (in directories whose names start with a dot, as the ones that caches are in do)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / ".cache"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / ".cache"))
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.setattr(typecheck, "pyright_config_file", str(tmp_path / "home" / "config.json"))
    root = tmp_path / "proj"
    package = root / "package"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "helper.coco").write_text("def f(x: int) -> int = x\n")
    (root / "plain.py").write_text("def g() -> int:\n    return 1\n")
    main = package / "main.coco"
    other = root / "other.coco"
    engine = Engine({}, [str(root)])
    servers = PyrightServers()

    def check(path, text, servers=servers):
        path.write_text(text)
        _, good = engine.compile(str(path))
        return typecheck.run_pyright(str(path), text, good.compiled, engine.overlay, [str(root)], servers=servers)

    def errors(path, text):
        return [(diag["range"]["start"]["line"] + 1, diag.get("code")) for diag in check(path, text)]

    def running():
        return [server for _, server in servers.servers.values()]

    text = "from .helper import f\nfrom plain import g\nx: str = f(1)\ny: int = g()\n"
    try:
        assert errors(main, text) == [(3, "reportAssignmentType")]
        first, = running()
        assert check(main, text) == check(main, text, None)
        assert errors(main, text + "\nz: str = g()\n") == [(3, "reportAssignmentType"), (6, "reportAssignmentType")]
        # changes to Coconut and Python files that it imports
        (package / "helper.coco").write_text("def f(x: int) -> str = str(x)\n")
        assert errors(main, text) == []
        (root / "plain.py").write_text("def g() -> list[int]:\n    return [1]\n")
        assert errors(main, text) == [(4, "reportAssignmentType")]
        # files that didn't exist before or don't anymore, including ones that another file imports
        text = "from .helper import f\nfrom .new import h\nx: str = h(f(1))\n"
        assert errors(main, text) == [(2, "reportMissingImports")]
        (package / "new.coco").write_text("from indirect import value\ndef h(x: str) = value\n")
        (root / "indirect.pyi").write_text("value: str\n")
        assert errors(main, text) == []
        (root / "indirect.pyi").write_text("value: int\n")
        assert errors(main, text) == [(3, "reportAssignmentType")]
        (root / "indirect.pyi").write_text("value: str\n")
        assert errors(main, text) == []
        # another file, which imports the one that was just checked
        assert errors(other, "from package.main import x\ny: int = x\n") == [(2, "reportAssignmentType")]
        assert errors(main, "x: int = 1\n") == []
        assert errors(other, "from package.main import x\ny: int = x\n") == []
        assert running() == [first] and not servers.failures
        # Pyright's configuration
        assert errors(main, "import os\n") == []
        (tmp_path / "home").mkdir()
        (tmp_path / "home" / "config.json").write_text(json.dumps({"reportUnusedImport": "error"}))
        assert errors(main, "import os\n") == [(1, "reportUnusedImport")]
        second, = running()
        assert second is not first and first.proc.returncode is not None
        # packages installed in the project's environment
        text = "from installed import x\ny: str = x\n"
        assert errors(main, text) == [(1, "reportMissingImports")]
        site_dir = make_venv(root / ".venv", {"installed": "x: int = 1\n"})
        assert errors(main, text) == [(2, "reportAssignmentType")]
        make_venv(root / ".venv", {"another": "x: str = ''\n"})
        assert os.path.isdir(str(site_dir))
        assert errors(main, "from another import x\ny: str = x\n") == []
        # it's started again if it dies
        third, = running()
        typecheck.kill_tree(third.proc)
        third.proc.wait()
        assert errors(main, "x: str = 1\n") == [(1, "reportAssignmentType")]
        fourth, = running()
        assert fourth is not third
    finally:
        servers.close()
    assert fourth.proc.returncode is not None and not typecheck._running
    with pytest.raises(CheckDropped):
        check(main, "x = 1\n")


# imitates the pyright package's language server, except that what it does depends on what's in the text
FAKE_PYRIGHT_SERVER = r"""
import json
import os
import socket
import subprocess
import sys

def read():
    length = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            sys.exit()
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":")[1])
        elif not line.strip():
            return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))

def write(message):
    body = json.dumps(dict(message, jsonrpc="2.0")).encode("utf-8")
    sys.stdout.buffer.write(b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body)
    sys.stdout.buffer.flush()

def diagnostic(line, severity, message):
    return {"range": {"start": {"line": line, "character": 0}, "end": {"line": line, "character": 1}}, "severity": severity, "message": message}

if __name__ == "__main__":
    print("installing Node...", flush=True)
    text = None
    while True:
        message = read()
        method, params = message.get("method"), message.get("params")
        if method == "textDocument/didOpen":
            text = params["textDocument"]["text"]
        elif method == "textDocument/didChange":
            text = params["contentChanges"][0]["text"]
        if method != "textDocument/diagnostic":
            if "id" in message:
                write({"id": message["id"], "result": {}})
        elif "dies" in text:
            os._exit(1)
        elif "hangs" in text:
            subprocess.call([sys.executable, "-c", "import socket, sys, time; s = socket.create_connection(('127.0.0.1', int(sys.argv[1]))); time.sleep(600)", os.environ["TEST_PORT"]])
        elif "unsupported" in text:
            write({"id": message["id"], "error": {"code": -32601, "message": "unknown method"}})
        elif "nothing" in text:
            write({"id": message["id"], "result": {"kind": "full", "items": []}})
        else:
            line = next(i for i, line in enumerate(text.splitlines()) if "good" in line)
            write({"id": message["id"], "result": {"kind": "full", "resultId": "1", "items": [
                diagnostic(line, 1, "problem"), diagnostic(line, 4, "hint"),
            ]}})
"""


@pytest.fixture
def fake_pyright(tmp_path, monkeypatch):
    """Use FAKE_PYRIGHT_SERVER, and get a function that waits for something that hangs to start, returning one that waits for it to be gone."""
    import socket
    package = tmp_path / "fake" / "pyright"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "__main__.py").write_text("print('no command')")
    (package / "langserver.py").write_text(FAKE_PYRIGHT_SERVER)
    monkeypatch.syspath_prepend(str(package.parent))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(path for path in (str(package.parent), os.environ.get("PYTHONPATH")) if path))
    monkeypatch.delitem(sys.modules, "pyright", raising=False)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(5)
    listener.settimeout(120)
    monkeypatch.setenv("TEST_PORT", str(listener.getsockname()[1]))

    def wait_for_start():
        connection = listener.accept()[0]
        connection.settimeout(120)

        def wait_until_gone():
            try:
                assert connection.recv(1) == b""
            except ConnectionResetError:
                pass
            connection.close()
        return wait_until_gone

    yield wait_for_start
    listener.close()


def test_pyright_server_failures(tmp_path, monkeypatch, fake_pyright):
    # whenever anything goes wrong with a Pyright that keeps running, the pyright command is used, and nothing is left running
    from coconut.lsp import pyright_server, typecheck
    from coconut.lsp.pyright_server import MAX_FAILURES, MAX_SERVERS, CheckDropped, PyrightServers
    monkeypatch.setattr(pyright_server, "OUTDATED_TIME", 0)
    servers = PyrightServers()

    def check(text, name="a", timeout=120, config={"extraPaths": []}, **kwargs):
        directory = tmp_path / name
        directory.mkdir(exist_ok=True)
        return servers.check(str(directory / "pyrightconfig.json"), config, None, str(directory / "main.py"), text, timeout, **kwargs)

    def running():
        return [server for _, server in servers.servers.values()]

    try:
        found, = check("x = 1\ngood = 1\n")["generalDiagnostics"]
        assert found == {
            "file": str(tmp_path / "a" / "main.py"), "severity": "error", "message": "problem", "rule": None,
            "range": {"start": {"line": 1, "character": 0}, "end": {"line": 1, "character": 1}},
        }
        first, = running()
        assert check("good")["generalDiagnostics"][0]["range"]["start"]["line"] == 0
        assert running() == [first]
        # (what this depends on isn't kept track of)
        assert check("good", config={"extraPaths": [], "extends": "other.json"}) is None
        assert running() == [first]

        assert check("nothing") is None
        assert servers.failures == 1 and not running() and first.proc.returncode is not None
        assert check("good") and not servers.failures
        assert check("dies") is None
        assert servers.failures == 1 and not running()
        servers = PyrightServers()
        assert check("good")

        # a check that isn't needed anymore, which isn't a failure
        with pytest.raises(CheckDropped):
            gone = []
            check("hangs", is_outdated=lambda: bool(gone or gone.append(fake_pyright())))
        gone[0]()
        assert not servers.failures and not running()
        # (it's only dropped if it doesn't finish first)
        assert check("good")

        with pytest.raises(typecheck.CheckerFailed) as raised:
            # (which can also be over before it hangs)
            check("hangs", timeout=1)
        assert "pyright timed out after 1 seconds" in str(raised.value)
        assert servers.failures == MAX_FAILURES and not running()
        assert check("good") is None and not running()
        servers = PyrightServers()

        # only so many are kept, and not forever
        for i in range(MAX_SERVERS + 1):
            assert check("good", name="many" + str(i))
            if not i:
                first, = running()
        assert len(running()) == MAX_SERVERS and first not in running() and first.proc.returncode is not None
        servers.close_unused()
        assert len(running()) == MAX_SERVERS
        servers.close_unused(0)
        assert not running() and not typecheck._running

        # older versions can't do this
        assert check("unsupported") is None
        assert servers.failures == MAX_FAILURES
        assert check("good") is None and not running()

        servers = PyrightServers()
        for _ in range(MAX_FAILURES):
            assert check("dies") is None
        assert check("good") is None and not running()

        # (only for the file that it keeps failing for)
        servers = PyrightServers()
        for _ in range(MAX_FAILURES):
            assert check("good", name="b")
            assert check("dies") is None
        assert check("good") is None
        assert check("good", name="b")
    finally:
        servers.close()
    assert not typecheck._running
    with pytest.raises(CheckDropped):
        check("good")
    assert not typecheck._running


def test_pyright_check_dropped(tmp_path, fake_pyright):
    # saving a file again while it's being checked checks what's in it now, and nothing is left running when the server exits
    cmd = [sys.executable, "-c", "from coconut.lsp import pyright_server, server; pyright_server.OUTDATED_TIME = 0; server.main()"]
    client = LspClient(str(tmp_path), init_options={"pyright": True}, cmd=cmd)
    try:
        uri = client.open(str(tmp_path / "main.coco"), "hangs = 1\n")
        wait_until_gone = fake_pyright()
        client.change(uri, "\ngood = 1\n", 2)
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        wait_until_gone()
        diags = client.wait_notification(
            "textDocument/publishDiagnostics",
            lambda p: p["uri"] == uri and any(d.get("source") == "pyright" for d in p["diagnostics"]),
            timeout=120,
        )["diagnostics"]
        assert [(d["range"]["start"]["line"], d["message"]) for d in diags] == [(1, "problem")]
        client.change(uri, "hangs = 1\n", 3)
        client.notify("textDocument/didSave", {"textDocument": {"uri": uri}})
        wait_until_gone = fake_pyright()
    finally:
        client.close()
    wait_until_gone()


def test_pyright_server_finds_imports(tmp_path):
    from coconut.lsp.pyright_server import ImportedFiles, find_imports
    assert find_imports(textwrap.dedent("""
        import a, b.c as d  # , no
        if True: import e
        x = 1; from . import (  # (no)
            f as g,
            h,
        )
        from ..i.j import k, \\
            l
        from.m import *
        # import no
        import /no, "no"
    """)) == set(["a", "b.c", "e", ".", ".f", ".h", "..i.j", "..i.j.k", "..i.j.l", ".m", ".m.*"])

    mirror, root = tmp_path / "mirror", tmp_path / "root"
    for directory in (mirror / "package", root / "package"):
        directory.mkdir(parents=True)
        (directory / "__init__.py").write_text("from .a import *\n")
        (directory / "a.py").write_text("import package.b, top\n")
        (directory / "b.pyi").write_text("import missing, package.main\n")
    (root / "top.py").write_text("")
    target = str(mirror / "package" / "main.py")
    files = ImportedFiles([str(mirror), str(root)])
    # (what's in the second directory doesn't matter for the modules that the first one has)
    found = files.find_all(target, "from . import a")
    assert sorted(found) == sorted([str(mirror / "package" / "__init__.py"), str(mirror / "package" / "a.py"), str(mirror / "package" / "b.pyi"), str(root / "top.py")])

    text = "import package.a"
    files.find_changes(target, text)
    assert files.find_changes(target, text) == ([], False)
    (root / "package" / "a.py").write_text("changed = True")
    assert files.find_changes(target, text) == ([], False)
    (mirror / "package" / "a.py").write_text("import top, missing")
    assert files.find_changes(target, text) == ([str(mirror / "package" / "a.py")], False)
    assert files.find_changes(target, text) == ([], False)
    (mirror / "missing.py").write_text("")
    assert files.find_changes(target, text) == ([], True)
    assert files.find_changes(target, text) == ([], False)
    os.remove(str(root / "top.py"))
    assert files.find_changes(target, "")[1]
    assert files.find_changes(target, text) == ([], False)


def test_fall_through_hints():
    # errors for functions that can end without returning anything say which match that's after, if it's certain
    from coconut.lsp.typecheck import parse_pyright_output, parse_mypy_output
    from coconut.lsp.worker import InProcessCompiler
    target = os.path.abspath("typed.py")
    pyright_message = 'Function with declared return type "int" must return value on all code paths\n  "None" is not assignable to "int"'
    source = "x = 1\ndef f(x: int | str) -> int:\n    {before}match x:\n        case int(): return 1\n{after}"
    case_hint = " (when no case of the match on line {ln} matches, the function ends without returning anything, so it needs more cases or an 'else:')"
    for before, after, hint in (
        ("", "", case_hint.format(ln=3)),
        ("y = x\n    ", "", case_hint.format(ln=4)),
        ("", "    print(x)\n", ""),
    ):
        code = source.format(before=before, after=after)
        compiled = InProcessCompiler().call("compile", {"code": code})["compiled"]
        line, = [i for i, compiled_line in enumerate(compiled.splitlines()) if compiled_line.startswith("def f(")]
        data = {"generalDiagnostics": [{
            "file": target, "range": {"start": {"line": line, "character": 4}}, "message": pyright_message, "severity": "error", "rule": "reportReturnType",
        }]}
        diag, = parse_pyright_output(data, target, code, compiled)
        assert diag["message"] == pyright_message.replace("paths", "paths" + hint) and diag["range"]["start"]["line"] == 1, diag
        diag, = parse_mypy_output(target + ":" + str(line + 1) + ":1: error: Missing return statement  [return]", target, code, compiled)
        assert diag["message"] == "Missing return statement" + hint and diag["code"] == "return", diag


def test_unneeded_ignore_reports():
    # Coconut's generated code (including the header) has type: ignore and pyright: ignore comments of its own,
    #  which aren't always needed, so only reports of comments in the Coconut code are shown, and then only if
    #  every line that the Coconut line compiles to (each of which gets a copy of the comment) leaves it unneeded
    from coconut.lsp.typecheck import parse_pyright_output, parse_mypy_output
    source = "x = 1\ny = 2  # type: ignore\nz = (3,\n    4)  # type: ignore\n"
    compiled = (
        "from __coconut__ import *  # pyright: ignore[reportAssignmentType]\n"
        "x = 1  # pyright: ignore[reportRedeclaration]  #1 (line in Coconut source)\n"
        "y = 2  # type: ignore  #2 (line in Coconut source)\n"
        "z = (3,  # type: ignore  #3 (line in Coconut source)\n"
        "    4)  # type: ignore  #4 (line in Coconut source)\n"
        "z = (3, 4)  # type: ignore  #4 (line in Coconut source)\n"
    )
    target = os.path.abspath("typed.py")

    def pyright_diag(line, message, severity="warning", rule="reportUnnecessaryTypeIgnoreComment"):
        return {"file": target, "range": {"start": {"line": line, "character": 0}}, "message": message, "severity": severity, "rule": rule}
    data = {"generalDiagnostics": [
        pyright_diag(0, 'Unnecessary "# pyright: ignore" rule: "reportAssignmentType"'),
        pyright_diag(1, 'Unnecessary "# pyright: ignore" rule: "reportRedeclaration"'),
        pyright_diag(1, 'Type "int" is not assignable to declared type "str"', severity="error", rule="reportAssignmentType"),
        pyright_diag(2, 'Unnecessary "# type: ignore" comment'),
        pyright_diag(4, 'Unnecessary "# type: ignore" comment'),
    ]}
    shown = sorted((d["range"]["start"]["line"], d["message"]) for d in parse_pyright_output(data, target, source, compiled))
    assert shown == [(0, 'Type "int" is not assignable to declared type "str"'), (1, 'Unnecessary "# type: ignore" comment')], shown
    # (once every copy of the comment on the last line is unneeded, it's shown, once)
    data["generalDiagnostics"].append(pyright_diag(5, 'Unnecessary "# type: ignore" comment'))
    shown = sorted((d["range"]["start"]["line"], d["message"]) for d in parse_pyright_output(data, target, source, compiled))
    assert shown == [(0, 'Type "int" is not assignable to declared type "str"'), (1, 'Unnecessary "# type: ignore" comment'), (3, 'Unnecessary "# type: ignore" comment')], shown

    output = "\n".join([
        target + ':2:1: error: Unused "type: ignore" comment  [unused-ignore]',
        target + ':5:1: error: Unused "type: ignore" comment  [unused-ignore]',
    ])
    shown = sorted((d["range"]["start"]["line"], d["message"]) for d in parse_mypy_output(output, target, source, compiled))
    assert shown == [], shown
    output = "\n".join([
        target + ':3:1: error: Unused "type: ignore" comment  [unused-ignore]',
        target + ':5:1: error: Unused "type: ignore" comment  [unused-ignore]',
        target + ':6:1: error: Unused "type: ignore" comment  [unused-ignore]',
    ])
    shown = sorted((d["range"]["start"]["line"], d["message"]) for d in parse_mypy_output(output, target, source, compiled))
    assert shown == [(1, 'Unused "type: ignore" comment'), (3, 'Unused "type: ignore" comment')], shown

    # (the copies in code that's only for when not TYPE_CHECKING don't count, since type checkers never report those)
    source = "x = 1  # type: ignore\n"
    comments = "  # type: ignore  #1 (line in Coconut source)\n"
    for compiled, unneeded_lines, is_shown in (
        ("x = 1{c}if not TYPE_CHECKING: f(x){c}", (1,), True),
        ("x = 1{c}if not TYPE_CHECKING:{c}    if y:{c}        f(x){c}\n    f(y){c}g(x){c}", (1, 2, 7), True),
        ("x = 1{c}if not TYPE_CHECKING:{c}    if y:{c}        f(x){c}\n    f(y){c}g(x){c}", (1, 2), False),
        ("if TYPE_CHECKING:{c}    x = 1{c}    if y:{c}        f(x){c}    else:{c}        g(x){c}else:{c}    x = 2{c}", (1, 2, 3, 4, 5, 6, 7), True),
        ("if TYPE_CHECKING:{c}    x = 1{c}    if y:{c}        f(x){c}    else:{c}        g(x){c}else:{c}    x = 2{c}", (1, 2, 3, 4, 5, 7), False),
        ("if TYPE_CHECKING: x = 1{c}else: x = 2{c}if y:{c}    f(x){c}else: g(x){c}", (1, 3, 4, 5), True),
        ("if TYPE_CHECKING: x = 1{c}else: x = 2{c}if y:{c}    f(x){c}else: g(x){c}", (1, 3, 4), False),
    ):
        compiled = compiled.format(c=comments)
        output = "\n".join(target + ":" + str(line) + ':1: error: Unused "type: ignore" comment  [unused-ignore]' for line in unneeded_lines)
        shown = [(d["range"]["start"]["line"], d["message"]) for d in parse_mypy_output(output, target, source, compiled)]
        assert shown == ([(0, 'Unused "type: ignore" comment')] if is_shown else []), (compiled, unneeded_lines, shown)


def test_stubs_parse_as_python_3_7():
    # jedi before 0.18, which the language server uses below Python 3.9, parses stubs as Python 3.7, without positional-only
    #  parameters, so it reads a module-level def f(x, /) -> Name[T]: ... in Coconut's stubs, if its ... is on the same line as its
    #  return type, as the annotated assignment Name[T]: ..., which makes it fail to complete anything imported from them (e.g. fmap)
    import re
    from coconut.constants import base_stub_dir
    with open(os.path.join(base_stub_dir, "__coconut__", "__init__.pyi"), encoding="utf-8") as stub_file:
        stub = stub_file.read()
    misread_function = r"^def \w+\((?:[^()]|\([^()]*\))*[(,]\s*/\s*[,)](?:(?:[^()]|\([^()]*\))*\))?\s*->\s*[A-Za-z_]\w*\[.*\]:[ \t]*\.\.\."
    for misread in [
        "def f(x: _T, /) -> flatten[_T]: ...",
        "def f(\n    x: _T,\n    y: _t.Callable[[_T], _U] = _t.cast(_t.Any, None),\n    /,\n) -> flatten[_T]: ...",
        "def f(x: _T, /, *, y: _T) -> flatten[_T]: ...",
    ]:
        assert re.search(misread_function, misread, re.MULTILINE), misread
    assert not re.findall(misread_function, stub, re.MULTILINE)


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_type_checking_finds_coconut_stubs(tmp_path, checker):
    # the type checkers find Coconut's stubs even if coconut --pyright or --mypy has never installed them,
    #  and even if the workspace has a compiled __coconut__.py, so that e.g. the TYPE_CHECKING that
    #  pattern matching uses is defined
    pytest.importorskip(checker)
    project = tmp_path / "proj"
    project.mkdir()
    (project / "__coconut__.py").write_text("compiled_header = True\n")
    home = tmp_path / "home"
    home.mkdir()
    env = dict(os.environ)
    env["COCONUT_HOME"] = str(home)
    client = LspClient(str(project), init_options={"pyright": checker == "pyright", "mypy": checker == "mypy"}, env=env)
    try:
        text = textwrap.dedent("""
            case def classify:
                case(0) = "zero"
                case(int(n)) = "int"
                case(_) = "other"
            def f(int(x)) = x + 1
            match [a, b] in [1, 2]:
                print(classify(a), f(b))
            def g() -> int = 1
            w: str = g()
        """)
        uri = client.open(str(project / "typed.coco"), text)
        diags = client.wait_notification(
            "textDocument/publishDiagnostics",
            lambda p: p["uri"] == uri and any(d.get("source") == checker for d in p["diagnostics"]),
            timeout=330,
        )["diagnostics"]
        found = sorted((d["range"]["start"]["line"], d["code"]) for d in diags if d.get("source") == checker)
        assert found == [(9, "reportAssignmentType" if checker == "pyright" else "assignment")], diags
    finally:
        client.close()


def make_venv(directory, packages):
    """Make a virtual environment (with no pip) with the given packages, as {name: __init__.py source}, installed
    (typed, so that the type checkers use their types); returns its site-packages directory."""
    import glob
    import venv
    venv.create(str(directory), with_pip=False, symlinks=os.name != "nt")
    site_dir, = glob.glob(os.path.join(str(directory), "lib", "*", "site-packages")) or glob.glob(os.path.join(str(directory), "Lib", "site-packages"))
    for name, source in packages.items():
        os.mkdir(os.path.join(site_dir, name))
        with open(os.path.join(site_dir, name, "__init__.py"), "w", encoding="utf-8") as f:
            f.write(source)
        with open(os.path.join(site_dir, name, "py.typed"), "w", encoding="utf-8"):
            pass
    return site_dir


def without_virtual_env():
    """The environment variables for a process that isn't in an activated virtual environment."""
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)
    return env


def test_find_environment(tmp_path, monkeypatch):
    from coconut.lsp.environment import find_environment, site_packages
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    project = tmp_path / "proj"
    site_dir = make_venv(project / ".venv", {"venvpkg": "x = 1\n"})
    (project / "src" / "editable").mkdir(parents=True)
    # (like an editable install's .pth file, plus lines that aren't directories to add)
    with open(os.path.join(site_dir, "_proj.pth"), "w", encoding="utf-8") as f:
        f.write("# comment\nimport sys\n" + str(project / "src") + "\nmissing_dir\n")
    nested = project / "pkg" / "sub"
    nested.mkdir(parents=True)
    doc = str(nested / "mod.coco")
    # the nearest .venv in the file's directory or a parent directory
    assert find_environment(doc, [str(project)]) == str(project / ".venv")
    assert site_packages(str(project / ".venv")) == [site_dir, str(project / "src")]
    # the python setting, as an interpreter or an environment directory, relative to the workspace folder
    other = tmp_path / "elsewhere"
    make_venv(other, {})
    python = os.path.join(str(other), "Scripts", "python.exe") if os.name == "nt" else os.path.join(str(other), "bin", "python")
    assert find_environment(doc, [str(project)], python) == str(other)
    assert find_environment(doc, [str(project)], os.path.join("..", "elsewhere")) == str(other)
    # then the activated virtual environment
    monkeypatch.setenv("VIRTUAL_ENV", str(other))
    assert find_environment(doc, [str(project)]) == str(other)
    # but not the language server's own environment
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    assert find_environment(doc, [str(project)]) is None


@pytest.mark.parametrize("where", [".venv", "setting"])
def test_project_environment(tmp_path, where):
    # the server analyzes code with the packages in the project's environment, even if it isn't the
    #  environment the server runs in (as when Coconut is installed as a tool with uv or pipx)
    project = tmp_path / "proj"
    project.mkdir()
    make_venv(project / ("envs/coconut-project" if where == "setting" else ".venv"), {
        "venvonlypkg": "def venv_only_function(x: int) -> str:\n    return str(x)\n",
    })
    init_options = {"python": "envs/coconut-project"} if where == "setting" else None
    client = LspClient(str(project), init_options=init_options, env=without_virtual_env())
    try:
        text = "import venvonlypkg\nvenvonlypkg.venv_\n"
        uri = client.open(str(project / "use.coco"), text)
        client.diagnostics(uri)
        result = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 1, "character": 17}})
        assert "venv_only_function" in [i["label"] for i in result["items"]]
    finally:
        client.close()


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_cli_check_project_environment(tmp_path, checker):
    pytest.importorskip(checker)
    make_venv(tmp_path / ".venv", {"venvonlypkg": "def f() -> int:\n    return 1\n"})
    path = tmp_path / "use.coco"
    path.write_text("import venvonlypkg\nx: str = venvonlypkg.f()\n")
    code, out, err = run_cli("check", str(path), "--" + checker, env=without_virtual_env())
    # (without the project's environment, the import couldn't be resolved, so the type of f() would be unknown)
    assert code == 1 and ":2:10: error:" in out and "could not be resolved" not in out and "Cannot find" not in out, out + err


def test_cli_check_shares_pyright(tmp_path, monkeypatch, capsys):
    # checking several files only starts Pyright once, finds what checking each one by itself does, and leaves nothing running
    pytest.importorskip("pyright")
    from coconut.lsp import cli, pyright_server
    (tmp_path / "shapes.coco").write_text("data Point(x: int, y: int)\nbad: str = Point(1, 2).x\n")
    (tmp_path / "uses.coco").write_text("from shapes import Point\nother: str = Point(1, 2).y\n")
    (tmp_path / "fine.coco").write_text("from shapes import Point\nfine: int = Point(1, 2).y\n")
    started = []

    class CountedServer(pyright_server.PyrightServer):
        def __init__(self, *args):
            super().__init__(*args)
            started.append(self)

    monkeypatch.setattr(pyright_server, "PyrightServer", CountedServer)
    monkeypatch.chdir(tmp_path)

    def get_errors(*paths):
        assert cli.main(["check", "--pyright"] + list(paths)) in (0, 1)
        return sorted(line for line in capsys.readouterr().out.splitlines() if ": error: " in line)

    apart = get_errors("shapes.coco") + get_errors("uses.coco") + get_errors("fine.coco")
    assert len(apart) == 2 and not started, apart
    assert get_errors("shapes.coco", "uses.coco", "fine.coco") == apart
    assert len(started) == 1 and started[0].proc.poll() is not None


@pytest.mark.parametrize("target", ["3.8", "3.14", "sys"])
@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_cli_check_forward_references(tmp_path, checker, target):
    # annotations can refer to what's defined later, and errors in them are still where they are in the source
    pytest.importorskip(checker)
    path = tmp_path / "forward.coco"
    path.write_text("""union Tree:
    data Leaf(value: int)
    data Node(left: Tree, right: Tree?)

class Engine:
    def load(self, tree: Tree, other: list[Engin]) -> Engine = self
    def other(self) -> Later[] = ()

class Later
x: str = Engine().load(Leaf(1), []).other()
""")
    code, out, err = run_cli("check", str(path), "--" + checker, "--target", target)
    errors = [line for line in out.splitlines() if ": error: " in line]
    assert code == 1 and len(errors) == 2, out + err
    assert ':6:44: error: ' in errors[0] and '"Engin" is not defined' in errors[0] and ":10:10: error: " in errors[1], out + err


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_cli_check_src_layout(tmp_path, checker):
    # a package in a project's src folder can be imported from anywhere in the project, even if it's not installed or compiled, and even
    #  if the project is in a folder of the workspace
    pytest.importorskip(checker)
    files = {
        "pyproject.toml": "[tool.coconut]\ntarget = '3.10'\n",
        "src/shapes/__init__.coco": "",
        "src/shapes/area.coco": "def area(w: int, h: int) -> int = w * h\n",
        "src/shapes/use.coco": "from shapes.area import area\nx: str = area(1, 2)\n",
        "tests/test_area.coco": "from shapes.area import area\ny: str = area(1, 2)\n",
    }
    for folder, package in (("", "shapes"), ("nested", "nested_shapes")):
        write_files(tmp_path / folder, {path.replace("shapes", package): contents.replace("shapes", package) for path, contents in files.items()})
    paths = ["src/shapes/use.coco", "tests/test_area.coco", "nested/src/nested_shapes/use.coco", "nested/tests/test_area.coco"]
    code, out, err = run_cli("check", "--" + checker, *paths, cwd=str(tmp_path))
    errors = [line for line in out.replace(os.sep, "/").splitlines() if ": error: " in line]
    assert code == 1 and [error.split(":")[:3] for error in errors] == [[path, "2", "10"] for path in paths], out + err
    assert not list(tmp_path.glob("**/*.py")), out


def test_workspace_modules_never_run(tmp_path):
    # the server's compile worker runs in the server's working directory (often the workspace), and the
    #  type checkers in the mirror of the workspace, so none of them can import from there instead of
    #  importing Coconut, Pyright, or mypy
    ran_file = tmp_path / "ran"
    workspace = tmp_path / "workspace"
    (workspace / "coconut").mkdir(parents=True)
    record_run = "open({ran_file!r}, 'a').write(__name__ + ' ')\n".format(ran_file=str(ran_file))
    (workspace / "coconut" / "__init__.py").write_text(record_run)
    (workspace / "pyright.py").write_text(record_run)
    (workspace / "mypy.py").write_text(record_run)
    (workspace / "helper.py").write_text("y = 1\n")
    text = "import helper\nx: str = helper.y\n"
    (workspace / "main.coco").write_text(text)
    checkers = [checker for checker in ("pyright", "mypy") if importlib.util.find_spec(checker) is not None]
    # (the server itself has to be started without -m, as the coconut command does)
    server_cmd = python_module_argv(sys.executable, "coconut.lsp")
    client = LspClient(str(workspace), init_options={checker: True for checker in checkers}, cmd=server_cmd, cwd=str(workspace))
    try:
        uri = client.open(str(workspace / "main.coco"), text)
        sources = set()

        def checked(params):
            if params["uri"] == uri:
                sources.update(d.get("source") for d in params["diagnostics"])
            return sources.issuperset(checkers)
        # (the first diagnostics come from the compile worker, so wait for them even with no checkers)
        client.wait_notification("textDocument/publishDiagnostics", lambda params: checked(params) and params["uri"] == uri, timeout=330)
    finally:
        client.close()
    assert not ran_file.exists(), ran_file.read_text()


def test_utf16_positions(client, project):
    # columns are UTF-16 code units in LSP; the emoji takes two of them
    text = 'foo = 1\nprint("\U0001F600", foo)\n'
    uri = client.open(os.path.join(project, "emoji.coco"), text)
    client.diagnostics(uri)
    refs = client.request("textDocument/references", {
        "textDocument": td(uri), "position": {"line": 1, "character": 12}, "context": {"includeDeclaration": True},
    })
    starts = sorted((r["range"]["start"]["line"], r["range"]["start"]["character"], r["range"]["end"]["character"]) for r in refs)
    assert starts == [(0, 0, 3), (1, 12, 15)]
    edit = client.request("textDocument/rename", {"textDocument": td(uri), "position": {"line": 1, "character": 13}, "newName": "bar"})
    assert sorted(e["range"]["start"]["character"] for e in edit["changes"][uri]) == [0, 12]


def test_rename_refused_when_file_has_errors(client, project):
    text = "foo = 1\nprint(foo +)\nprint(foo)\n"
    uri = client.open(os.path.join(project, "broken_rename.coco"), text)
    client.diagnostics(uri)
    with pytest.raises(LspError):
        client.request("textDocument/rename", {"textDocument": td(uri), "position": {"line": 0, "character": 0}, "newName": "bar"})


def test_no_diagnostics_after_close(client, project):
    uri = client.open(os.path.join(project, "closed.coco"), "x = (\n")
    client.notify("textDocument/didClose", {"textDocument": {"uri": uri}})
    # (if the server is done compiling the document before it knows that it's closed, there are diagnostics for it before that)
    client.wait_notification("textDocument/publishDiagnostics", lambda p: p["uri"] == uri and p["diagnostics"] == [])
    # nothing may be published for the closed document afterwards
    import time
    time.sleep(2)
    while not client.notifications.empty():
        msg = client.notifications.get()
        assert not (msg["method"] == "textDocument/publishDiagnostics" and msg["params"]["uri"] == uri), msg


# (each name with its type after it, where = is a declaration, ! is readonly, ~ is async, and * is one of the default library's)
HIGHLIGHTED = """
import os‹namespace›.path‹namespace› as osp‹namespace›, abc‹namespace›
from collections‹namespace› import OrderedDict‹class›
from enum‹namespace› import Enum‹class›
from helpers‹namespace› import double‹function›, no_such_name

type‹keyword+› Num‹type=› = int‹type*› | float‹type*›

union‹keyword+› Shape‹enum=›[T‹typeParameter=›]:
    data‹keyword+› Circle‹enumMember=›(radius‹property=›: T‹typeParameter›)
    data‹keyword+› Rect‹enumMember=›(w‹property=›, h‹property=›)

match‹modifier› data‹keyword+› Pair‹struct=›(left‹property=›, right‹property=› if left‹property› matches‹operator› int‹type*›()) from ValueError‹type*›

class Color‹enum=›(Enum‹class›):
    RED‹enumMember=!› = 1

class Counter‹class=›:
    start‹property=› = 0

    def __init__‹method=›(self):
        self.count‹property=› = 0

    @property‹type*›
    def twice‹property=›(self) = double‹function›(self.count‹property›)

    async def tick‹method=~›(self):
        self.tick‹method~›()

data‹variable=› = 1
type‹variable=› = data‹variable›.real‹property›
match‹variable=› = [data‹variable›, type‹variable›]
MAX_SIZE‹variable=!› = len‹function*›(match‹variable›)

final‹modifier› is_typed‹variable=› = TYPE_CHECKING or Pair‹struct›

operator‹keyword› <+>‹operator›
def a‹parameter=› <+>‹operator› b‹parameter=› = a‹parameter› + b‹parameter›

def area‹function=›(shape‹parameter=›: Shape‹enum›[Num‹type›], *, scale‹parameter=›=1) = match‹keyword› shape‹parameter›:
    case‹keyword› Circle‹enumMember›(r‹variable=›) = 3 <+>‹operator› r‹variable›
    case‹keyword› Rect‹enumMember›(_, h‹property›=_) = fmap‹function*›(double‹function›, [scale‹parameter›])

case‹modifier› def size‹function=›:
    type‹modifier›(color‹parameter=›: Color‹enum›) -> int‹type*›
    case‹keyword+›(Color‹enum›.RED‹enumMember!›) = where‹variable› where‹keyword›:
        where‹variable=› = area‹function›(Circle‹enumMember›(1), scale‹parameter›=2)

addpattern‹modifier› match‹modifier› def shadowing‹function=›(len‹parameter=›, range‹parameter=›) = f"{len‹parameter›} {range‹parameter›} {osp‹namespace›.join‹function›('a')}" + "".join‹method›([])
"""

highlighted_regex = re.compile("(\\w+|<\\+>)\u2039([^\u203a]*)\u203a", re.U)


def show_tokens(text, data, legend):
    """Mark the semantic tokens in some code, like in HIGHLIGHTED."""
    lines = [line.encode("utf-16-le") for line in text.split("\n")]
    marks = {}
    line = col = 0
    for i in range(0, len(data), 5):
        line_delta, col_delta, length, kind, modifiers = data[i:i + 5]
        assert line_delta or col_delta or not i
        line, col = line + line_delta, col_delta if line_delta else col + col_delta
        names = [name for j, name in enumerate(legend["tokenModifiers"]) if modifiers & 1 << j]
        mark = "\u2039" + legend["tokenTypes"][kind] + "".join({"declaration": "=", "readonly": "!", "async": "~", "defaultLibrary": "*", "declaring": "+"}[name] for name in names) + "\u203a"
        marks.setdefault(line, []).append((2 * (col + length), mark))
    for line, found in marks.items():
        for end, mark in reversed(found):
            lines[line] = lines[line][:end] + mark.encode("utf-16-le") + lines[line][end:]
    return "\n".join(line.decode("utf-16-le") for line in lines)


def test_semantic_tokens(project):
    client = LspClient(project, cmd=server_cmd_with_time(60), capabilities={"workspace": {"semanticTokens": {"refreshSupport": True}}})
    try:
        provider = client.init_result["capabilities"]["semanticTokensProvider"]
        assert provider["full"] == {"delta": True}

        def tokens(uri, text, method="full", **params):
            result = client.request("textDocument/semanticTokens/" + method, dict(textDocument=td(uri), **params))
            if "edits" in result:
                for edit in result["edits"]:
                    data[edit["start"]:edit["start"] + edit["deleteCount"]] = edit["data"]
            else:
                data[:] = result["data"]
            return show_tokens(text, data, provider["legend"]), result["resultId"]

        data = []
        text = highlighted_regex.sub(r"\1", HIGHLIGHTED)
        uri = client.open(os.path.join(project, "highlighted.coco"), text)
        assert [diag for diag in client.diagnostics(uri) if diag["severity"] == 1] == []
        shown, result_id = tokens(uri, text)
        assert shown == HIGHLIGHTED
        # nothing else changes while something halfway written makes the rest of the file look like something else
        for version, broken in enumerate((
            text.replace("MAX_SIZE = len", "MAX_SIZE = (len"), text.replace("type = data.real", 'type = """data.real'), text.replace("from helpers import", "from helpers impor"),
        ), 2):
            client.change(uri, broken, version)
            shown, result_id = tokens(uri, broken, "full/delta", previousResultId=result_id)
            changed = [line for line, old in zip(shown.split("\n"), HIGHLIGHTED.split("\n")) if line != old]
            assert len(changed) == 1
            assert any(diag["severity"] == 1 for diag in client.diagnostics(uri, version))
        # but once it compiles, the client is told to ask for what isn't the same anymore
        fixed = text.replace("class Color(Enum):", "class Color:")
        while not client.requested.empty():
            client.requested.get()
        client.change(uri, fixed, 5)
        shown, result_id = tokens(uri, fixed, "full/delta", previousResultId=result_id)
        client.diagnostics(uri, 5)
        assert client.requested.get(timeout=30) == "workspace/semanticTokens/refresh"
        shown, _ = tokens(uri, fixed, "full/delta", previousResultId=result_id)
        assert shown == HIGHLIGHTED.replace("(Enum\u2039class\u203a)", "").replace("Color\u2039enum", "Color\u2039class").replace("RED\u2039enumMember=!", "RED\u2039property=").replace("RED\u2039enumMember!", "RED\u2039property")
        # (columns are in UTF-16)
        text = "emoji, x = '\U0001f600', 1\ny = '\U0001f600', x\n"
        uri = client.open(os.path.join(project, "highlighted_emoji.coco"), text)
        shown, _ = tokens(uri, text)
        assert shown == "emoji\u2039variable=\u203a, x\u2039variable=\u203a = '\U0001f600', 1\ny\u2039variable=\u203a = '\U0001f600', x\u2039variable\u203a\n"
    finally:
        client.close()


def test_running_out_of_time(project):
    # with too little time to find everything, clients are told to ask again a few times, but not forever
    names = "semanticTokens", "inlayHint"
    client = LspClient(project, cmd=server_cmd_with_time(-1), capabilities={"workspace": dict((name, {"refreshSupport": True}) for name in names)})
    try:
        text = highlighted_regex.sub(r"\1", HIGHLIGHTED)
        uri = client.open(os.path.join(project, "highlighted.coco"), text)
        client.diagnostics(uri)
        time.sleep(1)
        while not client.requested.empty():
            client.requested.get()
        for version in 1, 2:
            for method, params in ("semanticTokens/full", {}), ("inlayHint", {"range": rng(0, 0, 1000, 0)}):
                refresh = "workspace/" + method.split("/")[0] + "/refresh"
                for _ in range(3):
                    client.request("textDocument/" + method, dict(textDocument=td(uri), **params))
                    assert client.requested.get(timeout=30) == refresh
                client.request("textDocument/" + method, dict(textDocument=td(uri), **params))
                time.sleep(1)
                assert client.requested.empty()
            # (a change starts over)
            client.change(uri, text + "x = 1\n", 2)
            client.diagnostics(uri, 2)
            time.sleep(1)
            while not client.requested.empty():
                client.requested.get()
    finally:
        client.close()


def test_semantic_tokens_in_tests():
    """Every token is a name, operator, or keyword, and none of them overlap, in code that has everything in it."""
    from coconut.lsp.semantic import TOKEN_TYPES, Highlighter
    directory = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
    count = 0
    for dirpath, _, names in os.walk(directory):
        for name in names:
            if name.endswith(".coco"):
                text = Path(dirpath, name).read_text(encoding="utf-8")
                lines = text.split("\n")
                end = (0, 0)
                for line, col, length, kind, _ in Highlighter(Analyzer(os.path.join(dirpath, name), text, workspace_roots=[directory]).resolver(), os.path.join(dirpath, name)).tokens():
                    assert (line, col) >= end, (name, line, col)
                    end = line, col + length
                    text = lines[line][col:col + length]
                    assert text.isidentifier() or TOKEN_TYPES[kind] == "operator", (name, line, col, text)
                    count += 1
    assert count > 50000


# (each inlay hint is in angle quotes)
HINTED = """
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple, TypeVar
from hinted_types import Shape, Circle, Rect, Poly, Pair, Leaf, load, make

K = TypeVar("K")

def area(shape: Shape) -> float = match shape:
    case Circle(center«: Point», r«: float») = 3 * r * r
    case Rect(_, corner=(x«: int», y«: int»)) = x * y
    case Poly(first«: Point», *rest) as poly = 0

# (what's obvious, or isn't known)
one = 1
circle = Circle(None, 1)
unknown = undefined(1)
leaf = Leaf(1)
for i in range(10):
    print(i)

found«: Shape?» = load("a")
size«: float» = load("a") |> area
part = area$(circle)
name«: str», sizes«: int[]» = make(1)
total«: int» = sizes[0]
some«: int[]» = sizes[1:]
squares = [n * n for n«: int» in sizes]

def get(key: str, table: Dict[str, List[float]], maybe: Optional[int], shape: Shape):
    row«: List[float]» = table[key]
    center = shape.center
    if maybe is not None:
        known = maybe
    if (cell«: float» := row[0]) > 1:
        print(cell)
    match shape:
        case Circle() as other:
            again = other
    return row[0]

def longest(xs: str[])« -> str» = pick(xs)
def pick(xs: str[]) -> str = max(xs, key=len)
def both(x) = x, x
def boxed(x)« -> Circle» = Circle(x, 1)

# (type parameters only mean something where they are)
def first[T](xs: T[]) -> T = xs[0]
def swap[A, B](pair: (A; B)) -> (B; A) = match pair:
    case (a«: A», b«: B») = (b, a)
def of_pair(pair) = match pair:
    case Pair(a, count«: int») = a
item = first([1])
def old_first(xs: List[K]) -> K = xs[0]
old = old_first([1])

case def scaled:
    type(shape: Shape, by: int) -> float
    case(Circle(_, r«: float»), by) = r * by
    case(_, by) = 0.0
bigger«: float» = scaled(circle, 2)
case def viewed:
    type(xs: List[int], pair: (str; int)) -> int
    case([n«: int»], (_, m«: int»)) = n + m
    case(sum -> total, (name«: str», _)) = total
    case([first«: int»] + rest, _) = first

case def either:
    type(x: int) -> int
    type(x: str) -> str
    case(x) = x
chosen = either(1)

async def fetch(url: str) -> bytes = b""
async def main():
    body«: bytes» = await fetch("a")
    waiting = fetch("b")
    again = await waiting

def wrapped(function: Callable[..., Any]) -> Callable[..., Any] = function
@wrapped
def decorated() -> int = 1
result = decorated()

class Settings:
    mode: Literal["a", "b"] = "a"
    @property
    def depth(self) -> int = 3
    def with_mode(self, mode: str) -> Settings = self
    def save(self):
        mode«: Literal["a", "b"]» = self.mode
        depth«: int» = self.depth
        copy«: Settings» = self.with_mode("b").with_mode("a")
        self.previous«: Settings» = copy
"""

HINTED_TYPES = """
data Point(x: int, y: int)
union Shape:
    data Circle(center: Point, radius: "float")
    data Rect(color: str, corner: (int; int))
    data Poly(first: Point, *rest: Point)
data Pair[T](item: T, count: int)
data Leaf[T](value: T)
def load(name: str) -> Shape? = None
def make(count: int) -> (str; int[]) = ("", [])
"""

hint_regex = re.compile("\u00ab.*?\u00bb", re.U)


def show_hints(text, hints):
    """Put inlay hints in some code, like in HINTED."""
    lines = text.split("\n")
    for line, col, hint in sorted(hints, reverse=True):
        lines[line] = lines[line][:col] + "\u00ab" + hint + "\u00bb" + lines[line][col:]
    return "\n".join(lines)


def test_inlay_hints(project):
    client = LspClient(project, cmd=server_cmd_with_time(60), capabilities={"workspace": {"inlayHint": {"refreshSupport": True}}})
    try:
        assert client.init_result["capabilities"]["inlayHintProvider"]

        def hints(uri, first=0, last=10**6):
            found = client.request("textDocument/inlayHint", {"textDocument": td(uri), "range": rng(first, 0, last, 0)})
            assert all(hint["kind"] == 1 for hint in found)
            return [(hint["position"]["line"], hint["position"]["character"], hint["label"]) for hint in found]

        Path(project, "hinted_types.coco").write_text(HINTED_TYPES, encoding="utf-8")
        text = hint_regex.sub("", HINTED)
        uri = client.open(os.path.join(project, "hinted.coco"), text)
        assert [diag for diag in client.diagnostics(uri) if diag["severity"] == 1] == []
        found = hints(uri)
        assert show_hints(text, found) == HINTED
        # (only for the lines that are asked for)
        assert hints(uri, 7, 8) == [hint for hint in found if 7 <= hint[0] <= 8] != []
        # they stay where they are while something's halfway written
        broken = text.replace("one = 1", "one = (1\ntwo = 2")
        client.change(uri, broken, 2)
        line = text.split("\n").index("one = 1")
        assert hints(uri) == [hint if hint[0] < line else (hint[0] + 1,) + hint[1:] for hint in found]
        client.diagnostics(uri, 2)
        assert client.requested.empty()
        # but once it compiles, the client is told to ask for what isn't the same anymore
        client.change(uri, text.replace("-> str = max", "-> bytes = max"), 3)
        hints(uri)
        client.diagnostics(uri, 3)
        while client.requested.get(timeout=30) != "workspace/inlayHint/refresh":
            pass
        assert show_hints(text, hints(uri)) == HINTED.replace("\u00ab -> str\u00bb = pick", "\u00ab -> bytes\u00bb = pick")
    finally:
        client.close()


# (the comments say what can be folded there: what kind of thing up to which line)
FOLDED = """\"\"\"A docstring  # comment to 2
that goes on.\"\"\"

# a comment  # comment to 6
#
# that goes on

import os  # imports to 12
import sys
from collections import (  # None to 12
    OrderedDict,
    defaultdict)

# region Shapes  # region to 39
union Shape:  # None to 21
    data Circle(r: float)
    data Rect(w: float, h: float):  # None to 21
        def area(self) =  # None to 19
            self.w * self.h

        square = False

case def area:  # None to 27
    type(shape: Shape) -> float
    case(Circle(r)) = 3 * r ** 2
    case(Rect(w, h)):  # None to 27
        return w * h

def perimeter(  # None to 31
    shape,
    scale=1,
):  # None to 37
    # not a block of comments
    return match shape:  # None to 37
        case Circle(r) = 6 * r
        case _ = \"\"\"  # None to 37
        text\"\"\"

# endregion

if sys.argv:  # None to 42
    print(os)
else:  # None to 47
    x = [  # None to 46
        1,
        2,
    ]
"""


def test_folding_ranges(project):
    client = LspClient(project)
    try:
        assert client.init_result["capabilities"]["foldingRangeProvider"]

        def folds(uri):
            return [(fold["startLine"] + 1, fold.get("kind"), fold["endLine"] + 1) for fold in client.request("textDocument/foldingRange", {"textDocument": td(uri)})]

        expected = []
        lines = FOLDED.split("\n")
        for i, line in enumerate(lines):
            m = re.search(r"  # (\w+) to (\d+)$", line)
            if m is not None:
                expected.append((i + 1, m.group(1) if m.group(1) != "None" else None, int(m.group(2))))
                lines[i] = line[:m.start()]
        uri = client.open(os.path.join(project, "folded.coco"), "\n".join(lines))
        assert [diag for diag in client.diagnostics(uri) if diag["severity"] == 1] == []
        assert folds(uri) == expected
        # what's folded stays that way while something's halfway written
        broken = lines[:22] + ["", "x = '''", ""] + lines[22:]
        client.change(uri, "\n".join(broken), 2)
        assert folds(uri) == [(first + 3 * (first > 22), kind, last + 3 * (last > 22)) for first, kind, last in expected]
        assert any(diag["severity"] == 1 for diag in client.diagnostics(uri, 2))
    finally:
        client.close()


# (what expanding the selection from the | selects)
SELECTIONS = [
    ("total = scale * area(sh|ape, by=2) + 1", ["shape", "shape, by=2", "(shape, by=2)", "area(shape, by=2)", "scale * area(shape, by=2)", "scale * area(shape, by=2) + 1"]),
    ("xs |> map$(f|n) |> list", ["fn", "(fn)", "map$(fn)"]),
    # (pipes bind more tightly than comparisons and and)
    ("x and y| |> f == 1", ["y", "y |> f", "y |> f == 1", "x and y |> f == 1"]),
    ("return [x.na|me for x in xs if x]", ["name", "x.name", "x.name for x in xs if x", "[x.name for x in xs if x]"]),
    ("print('it is | big', y)", ["it is  big", "'it is  big'", "'it is  big', y", "('it is  big', y)"]),
    ("x = 1  # so|me words", ["some", "some words", "# some words"]),
    ("case def f:\n    type(x: int) -> int\n    case(0|) = 1\n    case(x) = x", ["0", "(0)", "case(0)", "case(0) = 1", "type(x: int) -> int\n    case(0) = 1\n    case(x) = x"]),
    ("@wraps(g)\ndef f(x, y) = (x + y|)", ["y", "x + y", "(x + y)", "def f(x, y) = (x + y)", "@wraps(g)\ndef f(x, y) = (x + y)"]),
    ("if a:\n    b\nelse:\n    c|c()", ["cc", "cc()", "else:\n    cc()", "if a:\n    b\nelse:\n    cc()"]),
    ("f\"{na|me!r} is\"", ["name", "{name!r}", "f\"{name!r} is\""]),
    ("s = '\U0001f600', wo|rd", ["word", "'\U0001f600', word"]),
]


def test_selection_ranges(project):
    client = LspClient(project)
    try:
        assert client.init_result["capabilities"]["selectionRangeProvider"]
        for i, (text, expected) in enumerate(SELECTIONS):
            before, after = re.split(r"\|(?!>)", text, maxsplit=1)
            text = before + after
            uri = client.open(os.path.join(project, "selected{i}.coco".format(i=i)), text)
            lines = before.split("\n")
            result, = client.request("textDocument/selectionRange", {"textDocument": td(uri), "positions": [
                {"line": len(lines) - 1, "character": len(lines[-1].encode("utf-16-le")) // 2},
            ]})
            found = []
            while result is not None:
                (start_line, start), (end_line, end) = [(result["range"][name]["line"], result["range"][name]["character"]) for name in ("start", "end")]
                selected = [line.encode("utf-16-le") for line in text.split("\n")[start_line:end_line + 1]]
                selected[-1] = selected[-1][:2 * end]
                selected[0] = selected[0][2 * start:]
                found.append("\n".join(line.decode("utf-16-le") for line in selected))
                result = result.get("parent")
            assert found[:len(expected)] == expected
            assert found[-1] == text
    finally:
        client.close()


UNFORMATTED = "def f( x ) = x+1\nclass A:\n\n    y=[1,2]\nprint(f(1) , A.y)\n"
FORMATTED = "def f(x) = x + 1\n\n\nclass A:\n    y = [1, 2]\n\n\nprint(f(1), A.y)\n"


def apply_edits(text, edits):
    """Apply LSP text edits (which don't overlap) to text."""
    lines = text.split("\n")

    def offset(pos):
        return sum(len(line) + 1 for line in lines[:pos["line"]]) + pos["character"]

    for edit in sorted(edits, key=lambda edit: offset(edit["range"]["start"]), reverse=True):
        text = text[:offset(edit["range"]["start"])] + edit["newText"] + text[offset(edit["range"]["end"]):]
    return text


def test_formatting(client, project):
    assert client.init_result["capabilities"]["documentFormattingProvider"]
    options = {"tabSize": 4, "insertSpaces": True}
    uri = client.open(os.path.join(project, "unformatted.coco"), UNFORMATTED)
    edits = client.request("textDocument/formatting", {"textDocument": td(uri), "options": options}, timeout=120)
    assert apply_edits(UNFORMATTED, edits) == FORMATTED
    # only the lines that change are replaced (not "class A:" on line 1)
    assert all(edit["range"]["start"]["character"] == edit["range"]["end"]["character"] == 0 for edit in edits)
    assert not any(edit["range"]["start"]["line"] <= 1 < edit["range"]["end"]["line"] for edit in edits)
    # formatted code doesn't change
    uri = client.open(os.path.join(project, "formatted.coco"), FORMATTED)
    assert client.request("textDocument/formatting", {"textDocument": td(uri), "options": options}, timeout=120) == []
    # code that doesn't compile can't be formatted
    uri = client.open(os.path.join(project, "unformattable.coco"), "x = (\n")
    with pytest.raises(LspError) as err:
        client.request("textDocument/formatting", {"textDocument": td(uri), "options": options}, timeout=120)
    assert "can't format" in str(err.value)


LONG_LINE = "value = some_function(argument_number_one, argument_number_two, argument_number_three, x)\n"
LONG_LINE_SPLIT = "value = some_function(\n    argument_number_one, argument_number_two, argument_number_three, x\n)\n"


def test_formatting_line_length(client, project):
    options = {"tabSize": 4, "insertSpaces": True}
    # lines are split when they're 90 characters or longer by default
    uri = client.open(os.path.join(project, "long_line.coco"), LONG_LINE)
    assert client.request("textDocument/formatting", {"textDocument": td(uri), "options": options}, timeout=120) == []
    # or the line-length in the project's [tool.coconut] configuration
    sub_project = os.path.join(project, "short_lines")
    os.mkdir(sub_project)
    with open(os.path.join(sub_project, "pyproject.toml"), "w") as config_file:
        config_file.write("[tool.coconut]\nline-length = 88\n")
    uri = client.open(os.path.join(sub_project, "long_line.coco"), LONG_LINE)
    edits = client.request("textDocument/formatting", {"textDocument": td(uri), "options": options}, timeout=120)
    assert [edit["newText"] for edit in edits] == [LONG_LINE_SPLIT]


RANGE_UNFORMATTED = "x=1\ndef f( x ):\n  y=x+1\n\n\n  return y\nz = [1,2]  \n"


def test_range_formatting(client, project):
    assert client.init_result["capabilities"]["documentRangeFormattingProvider"] == {"rangesSupport": True}
    options = {"tabSize": 4, "insertSpaces": True}
    uri = client.open(os.path.join(project, "range.coco"), RANGE_UNFORMATTED)

    def range_format(*ranges):
        if len(ranges) == 1:
            params = {"textDocument": td(uri), "range": ranges[0], "options": options}
            edits = client.request("textDocument/rangeFormatting", params, timeout=120)
        else:
            params = {"textDocument": td(uri), "ranges": list(ranges), "options": options}
            edits = client.request("textDocument/rangesFormatting", params, timeout=120)
        return apply_edits(RANGE_UNFORMATTED, edits)

    # only the statements in the range are formatted, keeping their block's indentation, and the rest (even its
    #  blank lines and trailing whitespace) is left exactly as it is
    assert range_format(rng(2, 3, 2, 5)) == "x=1\ndef f( x ):\n  y = x + 1\n\n\n  return y\nz = [1,2]  \n"
    # (selecting whole lines ends the range at the start of the next line, which isn't formatted)
    assert range_format(rng(0, 0, 2, 0)) == "x = 1\n\n\ndef f(x):\n  y=x+1\n\n\n  return y\nz = [1,2]  \n"
    assert range_format(rng(2, 0, 3, 0), rng(6, 0, 6, 3)) == "x=1\ndef f( x ):\n  y = x + 1\n\n\n  return y\n\n\nz = [1, 2]\n"
    # a range with no statements in it changes nothing
    params = {"textDocument": td(uri), "range": rng(3, 0, 4, 0), "options": options}
    assert client.request("textDocument/rangeFormatting", params, timeout=120) == []
    # code that doesn't compile can't be formatted
    uri = client.open(os.path.join(project, "range_unformattable.coco"), "x = (\n")
    with pytest.raises(LspError) as err:
        client.request("textDocument/rangeFormatting", {"textDocument": td(uri), "range": rng(0, 0, 0, 1), "options": options}, timeout=120)
    assert "can't format" in str(err.value)


# -----------------------------------------------------------------------------------------------------------------------
# NOTEBOOK TESTS:
# -----------------------------------------------------------------------------------------------------------------------


class Notebook(object):
    """A notebook that's open in an editor, given the source of each of its cells."""

    def __init__(self, client, path, cells, language="coconut"):
        self.client = client
        self.uri = client.uri(str(path))
        self.version = 1
        self.num_cells = 0
        self.cells = []  # the URI of each cell
        self.shown = {}  # the URI of each cell -> its diagnostics
        items = [self.new_cell(source, language) for source in cells]
        self.cells = [item["uri"] for item in items]
        client.notify("notebookDocument/didOpen", {
            "notebookDocument": {
                "uri": self.uri, "notebookType": "jupyter-notebook", "version": 1,
                "cells": [{"kind": 2, "document": item["uri"]} for item in items],
            },
            "cellTextDocuments": items,
        })

    def new_cell(self, source, language="coconut"):
        self.num_cells += 1
        return {"uri": self.uri.replace("file:", "vscode-notebook-cell:") + "#W" + str(self.num_cells), "languageId": language, "version": 1, "text": source}

    def change(self, **cells):
        self.version += 1
        self.client.notify("notebookDocument/didChange", {"notebookDocument": {"uri": self.uri, "version": self.version}, "change": {"cells": cells}})

    def edit(self, i, text, edited=None):
        """Change the source of a cell, or only a range of it."""
        change = dict({"text": text}, **({"range": edited} if edited is not None else {}))
        self.change(textContent=[{"document": {"uri": self.cells[i], "version": self.version + 1}, "changes": [change]}])

    def replace(self, start, num_deleted, sources=()):
        """Replace some cells with new ones."""
        items = [self.new_cell(source) for source in sources]
        deleted = self.cells[start:start + num_deleted]
        self.cells[start:start + num_deleted] = [item["uri"] for item in items]
        self.change(structure={
            "array": {"start": start, "deleteCount": num_deleted, "cells": [{"kind": 2, "document": item["uri"]} for item in items]},
            "didOpen": items,
            "didClose": [{"uri": uri} for uri in deleted],
        })

    def diagnostics(self):
        """Wait for the notebook to be compiled, and get the diagnostics that are shown in each cell, as (cell, line, column, message)s."""

        def is_compiled(params):
            if "diagnostics" in params:
                self.shown[params["uri"]] = params["diagnostics"]
            return "success" in params and params["uri"] == self.uri

        while True:
            message = self.client.notifications.get(timeout=120)
            if is_compiled(message["params"]):
                break
        return sorted(
            (i, diag["range"]["start"]["line"], diag["range"]["start"]["character"], diag["message"].split(" (")[0])
            for i, uri in enumerate(self.cells) for diag in self.shown.get(uri, [])
        )

    def request(self, method, i, position=None, **params):
        if position is not None:
            params["position"] = {"line": position[0], "character": position[1]}
        return self.client.request(("coconut/" if method == "compiled" else "textDocument/") + method, dict(params, textDocument=td(self.cells[i])), timeout=120)

    def places(self, locations):
        """Locations as (cell, or the name of a file, line, start column, end column)s."""
        return [
            (self.cells.index(loc["uri"]) if loc["uri"] in self.cells else os.path.basename(uri_to_path(loc["uri"])),)
            + (loc["range"]["start"]["line"], loc["range"]["start"]["character"], loc["range"]["end"]["character"])
            for loc in locations
        ]


NOTEBOOK = [
    """\
%matplotlib inline
import os, sys
from shapes import Rect
operator <+>
def a <+> b = a + b""",
    """\
def area(r: Rect) -> int =
    \'\'\'The area.\'\'\'
    r.width * r.height

total = area(Rect(1, 2))
total""",
    """\
%time   later(total) |> print
files = !ls  {files}
os.path?
x = 1 <+> 2
_ = await run(x, Out[1])
display(x);""",
    """\
%%bash
echo total""",
    """\
%%time
def later(value) = area(Rect(value, 2))
def area(r) = 1
async def run(*args) = args""",
]


def test_notebook(tmp_path):
    (tmp_path / "shapes.coco").write_text("data Rect(width, height)\n")
    client = LspClient(str(tmp_path))
    try:
        # (the project's configuration doesn't apply to notebooks, as it doesn't in the Coconut kernel)
        (tmp_path / "pyproject.toml").write_text("[tool.coconut]\nstrict = true\n")
        assert client.init_result["capabilities"]["notebookDocumentSync"]["notebookSelector"] == [{"notebook": "*", "cells": [{"language": "coconut"}]}]
        notebook = Notebook(client, tmp_path / "notebook.ipynb", NOTEBOOK)
        # there's nothing wrong with magics, names from later cells or from IPython, unused imports, or defining something again
        assert notebook.diagnostics() == []

        # everything works in and across cells
        assert notebook.places(notebook.request("definition", 1, (4, 9))) == [(1, 0, 4, 8)]
        assert notebook.places(notebook.request("definition", 1, (4, 14))) == [("shapes.coco", 0, 5, 9)]
        assert notebook.places(notebook.request("definition", 2, (0, 8))) == [(4, 1, 4, 9)]
        assert notebook.places(notebook.request("references", 2, (0, 15), context={"includeDeclaration": True})) == [(1, 4, 0, 5), (1, 5, 0, 5), (2, 0, 14, 19)]
        assert notebook.places(notebook.request("references", 2, (3, 7), context={"includeDeclaration": True})) == [(0, 3, 9, 12), (0, 4, 6, 9), (2, 3, 6, 9)]
        assert [highlight["range"] for highlight in notebook.request("documentHighlight", 1, (5, 1))] == [rng(4, 0, 4, 5), rng(5, 0, 5, 5)]
        assert [symbol["name"] for symbol in notebook.request("documentSymbol", 4)] == ["later", "area", "run"]
        assert notebook.request("documentSymbol", 1)[0]["range"] == rng(0, 0, 2, 22)
        assert notebook.request("foldingRange", 1) == [{"startLine": 0, "endLine": 2}]
        assert notebook.request("semanticTokens/full", 2)["data"][:3] == [0, 8, 5]
        assert notebook.request("semanticTokens/full", 3) is None
        assert notebook.request("inlayHint", 1, range=rng(0, 0, 6, 0)) == [{"position": {"line": 4, "character": 5}, "label": ": int", "kind": 1}]
        selection = notebook.request("selectionRange", 1, positions=[{"line": 5, "character": 1}])[0]
        assert selection["range"] == rng(5, 0, 5, 5) and selection["parent"]["range"] == rng(0, 0, 5, 5), selection
        if jedi_available():
            hover = notebook.request("hover", 2, (0, 15))
            assert "total: int" in hover["contents"]["value"] and hover["range"] == rng(0, 14, 0, 19), hover
            assert "total" in [item["label"] for item in notebook.request("completion", 2, (0, 17))["items"]]
            assert notebook.request("signatureHelp", 1, (4, 13))["signatures"][0]["documentation"]["value"] == "The area."
            assert "module" in notebook.request("hover", 2, (2, 4))["contents"]["value"]
        # (and there's nothing about what isn't Coconut)
        assert notebook.request("hover", 2, (0, 2)) is notebook.request("hover", 2, (1, 15)) is notebook.request("hover", 3, (0, 3)) is None

        # the compiled code is that of all of the cells
        compiled = notebook.request("compiled", 1)
        assert sorted(compiled) == ["cellStarts", "compiled", "errors", "upToDate", "version"] and compiled["upToDate"] and not compiled["errors"], compiled
        line, = [line for line in compiled["compiled"].split("\n") if line.startswith("total = ")]
        assert line.endswith("#{n} (line in Coconut source)".format(n=compiled["cellStarts"][notebook.cells[1]] + 5)), line

        # and from and to files
        found = client.request("workspace/symbol", {"query": "later"})
        assert notebook.places([symbol["location"] for symbol in found]) == [(4, 1, 4, 9)]
        uri = client.open(str(tmp_path / "shapes.coco"), "data Rect(width, height)\n")
        found = client.request("textDocument/references", {"textDocument": td(uri), "position": {"line": 0, "character": 6}, "context": {"includeDeclaration": False}})
        assert notebook.places(found) == [(0, 2, 19, 23), (1, 0, 12, 16), (1, 4, 13, 17), (4, 1, 24, 28)]

        # renaming changes all of the cells
        assert notebook.request("prepareRename", 1, (0, 5)) == {"range": rng(0, 4, 0, 8), "placeholder": "area"}
        changes = notebook.request("rename", 1, (4, 5), newName="total_area")["changes"]
        places = [(notebook.cells.index(uri), edit["range"]["start"]["line"]) for uri, edits in changes.items() for edit in edits]
        assert places == [(1, 4), (1, 5), (2, 0)], changes
        # (but not if what isn't Coconut could be using the name)
        with pytest.raises(LspError, match="magic or shell command"):
            notebook.request("rename", 2, (1, 1), newName="paths")

        # formatting a cell doesn't need the rest, except for which operators there are
        options = {"tabSize": 4, "insertSpaces": True}
        assert apply_edits(NOTEBOOK[2], notebook.request("formatting", 2, options=options)) == NOTEBOOK[2]
        assert notebook.request("formatting", 3, options=options) is None
        notebook.edit(2, "x=1<+>2 ;\n!ls  -a\nif x :\n  %time f( )\n\n")
        notebook.edit(4, "%%time\nx=1\ny=2")
        formatted = apply_edits("x=1<+>2 ;\n!ls  -a\nif x :\n  %time f( )\n\n", notebook.request("formatting", 2, options=options))
        assert formatted == "x = 1 <+> 2\n!ls  -a\nif x:\n    %time f( )", formatted
        assert apply_edits("%%time\nx=1\ny=2", notebook.request("rangeFormatting", 4, range=rng(2, 0, 2, 3), options=options)) == "%%time\nx=1\ny = 2"
    finally:
        client.close()


def test_notebook_errors(tmp_path):
    client = LspClient(str(tmp_path))
    try:
        notebook = Notebook(client, tmp_path / "notebook.ipynb", [
            "def area(p) = p.x * p.y",
            "x = area(\ny = 5",
            "print(x, y, nowhere)\narea(1)",
            "def g(x):",
            "s = \'\'\'abc\n",
            "z = 5 +",
            "    area(2) |> print\n    area(3)",
            "else:\n    area(4)",
            "area(area)\nnowhere2",
            "area(5 6)",
        ])
        # an error in a cell is only an error in that cell, with everything else still working in it and the others
        errors = [
            (1, 0, 8, "unclosed open '('"),
            (2, 0, 12, "found undefined name 'nowhere'"),
            (3, 0, 8, "expected an indented block after 'def' on line 1"),
            (4, 0, 4, "unclosed string"),
            (5, 0, 6, "expected an expression after '+'"),
            (7, 0, 0, "'else' must come right after an 'if', 'for', 'while', 'try', or 'match' block at the same indentation"),
            (8, 1, 0, "found undefined name 'nowhere2'"),
            (9, 0, 5, "expected ',' or an operator between '5' and '6'"),
        ]
        assert notebook.diagnostics() == errors
        assert notebook.places(notebook.request("definition", 8, (0, 6))) == [(0, 0, 4, 8)]
        assert notebook.places(notebook.request("definition", 2, (0, 9))) == [(1, 1, 0, 1)]
        if jedi_available():
            assert "area" in notebook.request("hover", 8, (0, 1))["contents"]["value"]
        # (except that a name can't be renamed if there's an error in a cell that uses it)
        with pytest.raises(LspError, match="can't rename 'area' until"):
            notebook.request("rename", 0, (0, 5), newName="size")
        with pytest.raises(LspError, match="can't format this cell"):
            notebook.request("formatting", 5, options={"tabSize": 4, "insertSpaces": True})

        # fixing the errors, in the ways that editors say that cells were changed
        notebook.edit(1, "x = area(5)\ny = 5")
        assert notebook.diagnostics() == errors[1:]
        notebook.edit(3, " pass", rng(0, 9, 0, 9))
        assert notebook.diagnostics() == [errors[1]] + errors[3:]
        notebook.replace(7, 1)
        assert notebook.diagnostics() == [errors[1]] + errors[3:5] + [(7,) + errors[6][1:], (8,) + errors[7][1:]]
        notebook.replace(4, 2, ["nowhere = 5", "%run definitions", "nowhere3"])
        assert notebook.diagnostics() == [(9,) + errors[7][1:]]
        notebook.edit(9, ",", rng(0, 6, 0, 7))
        assert notebook.diagnostics() == []
        # (moving cells)
        notebook.change(structure={"array": {"start": 0, "deleteCount": 2, "cells": [{"kind": 2, "document": uri} for uri in notebook.cells[1::-1]]}})
        notebook.cells[:2] = notebook.cells[1::-1]
        assert notebook.diagnostics() == []
        assert notebook.places(notebook.request("references", 0, (0, 5), context={"includeDeclaration": True}))[:2] == [(0, 0, 4, 8), (1, 0, 4, 8)]

        # what's shown in a cell goes away with it
        notebook.edit(0, "x = \n")
        assert notebook.diagnostics() == [(0, 0, 2, "expected an expression after '='")]
        client.notify("notebookDocument/didClose", {"notebookDocument": {"uri": notebook.uri}, "cellTextDocuments": [td(uri) for uri in notebook.cells]})
        assert client.diagnostics(notebook.cells[0]) == []
        with pytest.raises(LspError):
            notebook.request("hover", 1, (0, 0))
    finally:
        client.close()


def test_notebook_code_actions(tmp_path):
    client = LspClient(str(tmp_path))
    try:
        cells = ["import os", "x = '\U0001f600'; Path(x)\r\ny = u'd'", "%%time\nPath(1)", "union A:\n    data B()\n    data C()", "def f(a: A) = match a:\n    case B() = 1", "# g\ndef g(y): return abs(y) + f(A())\nx = abs(1)\nx", "%time abs(1)\n%time abs(2)"]
        notebook = Notebook(client, tmp_path / "notebook.ipynb", cells)
        assert notebook.diagnostics() == [(1, 0, 10, "found undefined name 'Path'"), (1, 1, 4, "found Python-2-style unicode string"), (2, 1, 0, "found undefined name 'Path'")]

        def actions(i, selection=rng(0, 0, 5, 0), **context):
            """What each action changes the cell to."""
            diagnostics = notebook.shown.get(notebook.cells[i], [])
            found = {}
            for action in notebook.request("codeAction", i, range=selection, context=dict(context, diagnostics=diagnostics)):
                assert all(diagnostic in diagnostics for diagnostic in action.get("diagnostics", []))
                (uri, edits), = action["edit"]["changes"].items()
                assert uri == notebook.cells[i], action
                # (UTF-16 columns)
                text = cells[i].replace("\U0001f600", "\ue000\ue001")
                found[action["title"]] = apply_edits(text, edits).replace("\ue000\ue001", "\U0001f600")
            return found

        # something is imported in the cell that uses it, since that's the one that's run next
        found = actions(1)
        assert found["Import 'Path' from 'pathlib'"] == "from pathlib import Path\n\n" + cells[1], found
        assert found["Remove 'u'"] == cells[1].replace("u'd'", "'d'"), found
        assert actions(1, only=["source.fixAll"]) == {"Make all the changes Coconut suggests": cells[1].replace("u'd'", "'d'")}
        assert actions(2)["Import 'Path' from 'pathlib'"] == "%%time\nfrom pathlib import Path\n\nPath(1)"
        assert actions(2, only=["source.fixAll"]) == {}
        assert actions(4) == {"Add the missing case C()": cells[4] + "\n    case C() = (raise)(NotImplementedError())"}
        # (for the 0, 0 to 5, 0 that's selected)
        assert actions(5) == actions(6) == {}
        # refactorings only change the cell that they're in, and nothing in it that isn't Coconut
        assert actions(5, selection=rng(1, 17, 1, 23)) == {
            "Extract function": "def new_function(y) = abs(y)\n\n\n" + cells[5].replace("abs(y)", "new_function(y)"),
            "Rewrite as a pipeline": cells[5].replace("abs(y)", "(y |> abs)"),
        }
        assert list(actions(5, selection=rng(2, 0, 2, 10))) == ["Extract function"]
        assert actions(5, selection=rng(2, 0, 3, 1)) == actions(6, selection=rng(0, 6, 0, 12)) == {}
    finally:
        client.close()


def test_python_notebook(tmp_path):
    client = LspClient(str(tmp_path))
    try:
        # (its Python cells could define names, and use them, and aren't always sent)
        notebook = Notebook(client, tmp_path / "notebook.ipynb", ["x = = 1", "%%coconut --strict\n\nx |> print\ndef f(y) = y\nf(1", "# %%coconut"], language="python")
        assert notebook.diagnostics() == [(1, 4, 1, "unclosed open '('")]
        notebook.edit(1, ")", rng(4, 3, 4, 3))
        assert notebook.diagnostics() == []
        assert notebook.places(notebook.request("definition", 1, (4, 0))) == [(1, 3, 4, 5)]
        assert notebook.request("hover", 0, (0, 0)) is None
        with pytest.raises(LspError, match="Python cells"):
            notebook.request("rename", 1, (4, 0), newName="g")
    finally:
        client.close()


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_notebook_type_checking(tmp_path, checker):
    pytest.importorskip(checker)
    client = LspClient(str(tmp_path), init_options={checker: True})
    try:
        notebook = Notebook(client, tmp_path / "notebook.ipynb", [
            "import asyncio\nx = 1\ndef f(a: int) -> int = a",
            "x = 'abc'\nx.upper()\ndef f(a: str) -> str = a\nf('a')",
            "await asyncio.sleep(1)\nlater(1)\nfiles = !ls\nfiles.n",
            "[\n    x,\n]\n# (which is shown)",
            "x = = 5",
            "def later(x: int) = x",
            "%time later('b')",
        ])
        assert notebook.diagnostics() == [(4, 0, 4, "expected an expression after '='")]
        found = client.wait_notification("textDocument/publishDiagnostics", timeout=330)
        assert found["uri"] == notebook.cells[6], found
        assert [(diag["source"], diag["code"]) for diag in found["diagnostics"]] == [(checker, "reportArgumentType" if checker == "pyright" else "arg-type")], found
    finally:
        client.close()


def test_notebook_edits():
    from coconut.lsp.notebook import Cell, Layout, combine
    cells = [Cell("a", "coconut", "x = 1\ny = 2", 1), Cell("b", "coconut", "z = 3", 1)]
    layout = Layout(cells)
    assert combine([cell.lines for cell in cells]).split("\n")[layout.firsts[1]] == "z = 3"

    def edited(i, *edit):
        (uri, edits), = layout.edits([{"range": rng(*edit[:4]), "newText": edit[4]}]).items()
        assert uri == cells[i].uri
        return apply_edits(cells[i].text, edits)

    # (a cell's last line doesn't have a newline to replace)
    assert edited(0, 1, 0, 2, 0, "") == "y = 2"
    assert edited(0, 2, 0, 3, 0, "") == "x = 1"
    assert edited(0, 1, 0, 3, 0, "") == ""
    assert edited(0, 2, 0, 3, 0, "w = 5\n") == "x = 1\nw = 5"
    assert edited(0, 3, 0, 3, 0, "w = 5\n") == "x = 1\ny = 2\nw = 5"
    assert edited(1, 4, 0, 4, 0, "w = 5\n") == "w = 5\nz = 3"
    assert edited(1, 5, 0, 5, 0, "w = 5\n") == "z = 3\nw = 5"
    # what's in several cells isn't an edit that a cell can have
    assert layout.edits([{"range": rng(2, 0, 4, 1), "newText": ""}]) is None


# -----------------------------------------------------------------------------------------------------------------------
# CLI AND MCP TESTS:
# -----------------------------------------------------------------------------------------------------------------------

CODE = textwrap.dedent('''\
    import sys

    data Point(x, y)

    def scale(p, k) = Point(p.x * k, p.y * k)

    origin = Point(0, 0) |> scale$(k=2)
''')


@pytest.fixture(scope="module")
def coco_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("cli") / "geo.coco"
    path.write_text(CODE)
    return str(path)


@pytest.fixture(scope="module")
def mcp():
    # stderr must be drained (or discarded): a full pipe would block the server (Windows pipes are tiny)
    proc = subprocess.Popen(SERVER_CMD + ["mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, universal_newlines=True, bufsize=1)
    lines = queue.Queue()

    def reader():
        for line in proc.stdout:
            lines.put(line)

    threading.Thread(target=reader, daemon=True).start()
    state = {"id": 0}

    def call(method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            state["id"] += 1
            msg["id"] = state["id"]
        proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()
        if notify:
            return None
        response = json.loads(lines.get(timeout=120))
        assert response["id"] == state["id"]
        return response

    init = call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}})
    assert init["result"]["protocolVersion"] == "2025-06-18"
    call("notifications/initialized", notify=True)
    yield call
    proc.stdin.close()
    proc.wait(timeout=10)


def tool(mcp, name, **args):
    response = mcp("tools/call", {"name": name, "arguments": args})
    result = response["result"]
    return result["content"][0]["text"], result["isError"]


def test_mcp_encoding(tmp_path):
    # what an agent sends is in UTF-8, whatever encoding Python uses by default (e.g. on Windows)
    env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")
    # (\u0141 has a byte in UTF-8 that isn't anything in cp1252)
    code = "x  = '\u2192\u0141'\n"
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "coconut_format", "arguments": {"code": code}}}
    out = subprocess.run(
        SERVER_CMD + ["mcp"], input=json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n", env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    ).stdout
    result = json.loads(out.decode("utf-8"))["result"]
    assert not result["isError"] and "x = '\u2192\u0141'" in result["content"][0]["text"], result


def test_mcp_tools_list(mcp):
    names = [t["name"] for t in mcp("tools/list")["result"]["tools"]]
    assert names == ["coconut_check", "coconut_compile", "coconut_format", "coconut_docs", "coconut_hover",
                     "coconut_definition", "coconut_references", "coconut_symbols", "coconut_missing_cases"]


def test_mcp_format(mcp, tmp_path):
    text, err = tool(mcp, "coconut_format", code=UNFORMATTED)
    assert not err
    assert text == FORMATTED
    text, err = tool(mcp, "coconut_format", code="x = (\n")
    assert err
    path = tmp_path / "messy.coco"
    path.write_text(UNFORMATTED)
    text, err = tool(mcp, "coconut_format", path=str(tmp_path), check=True)
    assert not err
    assert text.startswith("Would reformat 1 of 1 file.") and "messy.coco" in text, text
    assert path.read_text() == UNFORMATTED
    text, err = tool(mcp, "coconut_format", path=str(path))
    assert text.startswith("Reformatted 1 of 1 file."), text
    assert path.read_text() == FORMATTED
    # (with the line-length in the project's [tool.coconut] configuration)
    (tmp_path / "pyproject.toml").write_text("[tool.coconut]\nline-length = 88\n")
    long_path = tmp_path / "long_line.coco"
    long_path.write_text(LONG_LINE)
    text, err = tool(mcp, "coconut_format", path=str(long_path))
    assert not err and long_path.read_text() == LONG_LINE_SPLIT, (text, long_path.read_text())
    text, err = tool(mcp, "coconut_format", code=LONG_LINE, path=str(long_path))
    assert not err and text == LONG_LINE_SPLIT, text


def test_mcp_check(mcp, coco_file):
    text, err = tool(mcp, "coconut_check", path=coco_file)
    assert not err
    assert "0 errors" in text and "'sys'" in text
    text, err = tool(mcp, "coconut_check", code="x = (1 +\n")
    assert "1 error" in text and ":1:5: error: unclosed" in text
    text, err = tool(mcp, "coconut_check", code="x = 1 +\ny = (1\nz = 5 5\n")
    assert text.startswith("Checked 1 file: 3 errors, 0 warnings."), text
    assert [line.split(":")[1] for line in text.splitlines()[1:]] == ["1", "2", "3"], text


def test_mcp_notebook(mcp, tmp_path):
    path = tmp_path / "a.ipynb"
    write_notebook(path, [("markdown", "Adding"), "def add(x, y) = x + y", "add(1, 2)", "x = = 5"])
    write_notebook(tmp_path / "python.ipynb", ["x = = 5"], language="python")
    for checked in (path, tmp_path):
        text, err = tool(mcp, "coconut_check", path=str(checked))
        assert not err and text.startswith("Checked 1 file: 1 error, 0 warnings.") and "a.ipynb:cell 4:1:5: error: expected an expression" in text, text
    text, err = tool(mcp, "coconut_check", path=str(tmp_path / "python.ipynb"))
    assert "no Coconut code" in text, text
    text, err = tool(mcp, "coconut_definition", path=str(path), cell=3, line=1, column=1)
    assert not err and text.endswith("a.ipynb:cell 2:1:5: def add(x, y) = x + y"), text
    text, err = tool(mcp, "coconut_definition", path=str(path), line=1, column=1)
    assert err and "number of the cell" in text, text
    text, err = tool(mcp, "coconut_symbols", path=str(path))
    assert text.splitlines()[0] == "cell 2:1:5: function add", text
    text, err = tool(mcp, "coconut_compile", path=str(path))
    assert err and "a.ipynb:cell 4:1:5: error" in text, text


def test_mcp_check_pyright_by_default(mcp):
    pytest.importorskip("pyright")
    code = "def f(x: int) -> str = x\n"
    text, err = tool(mcp, "coconut_check", code=code)
    assert 'error: Type "int" is not assignable to return type "str"' in text, text
    text, err = tool(mcp, "coconut_check", code=code, pyright=False)
    assert "0 errors" in text, text


def test_mcp_check_pure(mcp):
    text, err = tool(mcp, "coconut_check", code=PURE_CODE)
    assert "mutating method" not in text
    text, err = tool(mcp, "coconut_check", code=PURE_CODE, pure=True)
    assert "3:5" in text and "mutating method 'append'" in text, text


def test_mcp_compile(mcp):
    text, err = tool(mcp, "coconut_compile", code="x = [1, 2] |> map$(.+1) |> list\n")
    assert not err
    assert "Coconut Header" not in text and "(line in Coconut source)" not in text
    assert "x = [" in text and " + 1 for " in text and "|>" not in text, text
    text, err = tool(mcp, "coconut_compile", code="x = (\n")
    assert err and "doesn't compile" in text


def test_mcp_docs(mcp):
    text, err = tool(mcp, "coconut_docs", query="|>")
    assert not err and "Pipes" in text
    text, err = tool(mcp, "coconut_docs", query="addpattern")
    assert "addpattern" in text
    text, err = tool(mcp, "coconut_docs")
    assert "`fmap`" in text
    text, err = tool(mcp, "coconut_docs", query="zzzz-nothing")
    assert err


def test_mcp_code_intelligence(mcp, coco_file):
    text, err = tool(mcp, "coconut_definition", path=coco_file, line=7, column=25)
    assert not err and ":5:5:" in text  # scale
    text, err = tool(mcp, "coconut_hover", path=coco_file, line=7, column=25)
    assert "scale" in text
    text, err = tool(mcp, "coconut_references", path=coco_file, line=5, column=5)
    assert text.count("geo.coco") == 2
    text, err = tool(mcp, "coconut_symbols", path=coco_file)
    assert "data Point" in text and "function scale" in text and "variable origin" in text
    text, err = tool(mcp, "coconut_hover", path=coco_file, line=0, column=1)
    assert err


def test_mcp_unknown(mcp):
    assert mcp("bogus/method")["error"]["code"] == -32601
    text, err = tool(mcp, "nope")
    assert err


def run_cli(*args, **kwargs):
    proc = subprocess.run(SERVER_CMD + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, timeout=240, env=kwargs.get("env"), cwd=kwargs.get("cwd"))
    return proc.returncode, proc.stdout, proc.stderr


def test_exports_of_init_files(tmp_path, client):
    code = "import sys\nfrom .shapes import Circle\nfrom . import shapes\nfrom os import path\n"
    (tmp_path / "shapes.coco").write_text("data Circle(r)\n")
    for name in ("__init__.coco", "other.coco", "__init__.coc"):
        (tmp_path / name).write_text(code)
        # (from both the compiler and pyflakes, which agree on what's unused)
        unused = [0, 3] if name.startswith("__init__") else [0, 1, 2, 3]
        diagnostics = client.diagnostics(client.open(str(tmp_path / name), code))
        assert sorted(set(d["range"]["start"]["line"] for d in diagnostics if "unused" in d["message"])) == unused, (name, diagnostics)
        exit_code, out, _ = run_cli("check", str(tmp_path / name), "--json")
        assert sorted(set(d["line"] for d in json.loads(out)["diagnostics"] if "unused" in d["message"])) == [line + 1 for line in unused], out
    # (without the compiler's warnings, pyflakes gives the same ones)
    from coconut.lsp.compiler import lint_compiled
    pytest.importorskip("pyflakes")
    compiled = compile_coconut(code)["compiled"]
    for is_init_file, unused in ((True, [0, 3]), (False, [0, 1, 2, 3])):
        assert [d["range"]["start"]["line"] for d in lint_compiled(code, compiled, is_init_file)] == unused


def test_cli_check(coco_file, tmp_path):
    code, out, err = run_cli("check", coco_file)
    assert code == 0 and "unused import 'sys'" in out
    code, out, err = run_cli("check", coco_file, "-W")
    assert code == 1
    bad = tmp_path / "bad.coco"
    bad.write_text("def f(x) =\n")
    code, out, err = run_cli("check", str(tmp_path), "--json")
    assert code == 1
    data = json.loads(out)
    assert data["files_checked"] == 1 and data["diagnostics"][0]["severity"] == "error"
    # (with the replacements that Coconut suggests)
    bad.write_text("x = 1\nif x:\n    pass\nelsif x:\n    pass\n")
    code, out, err = run_cli("check", str(bad), "--json")
    assert code == 1
    assert json.loads(out)["diagnostics"][0]["fix"] == {"line": 4, "column": 1, "end_line": 4, "end_column": 6, "replacement": "elif"}
    # (and the errors that only Python's own compiler finds, at the line of Coconut source they come from)
    bad.write_text("for i in range(3):\n    pass\nbreak\n")
    code, out, err = run_cli("check", str(bad), "--json")
    assert code == 1
    diag, = json.loads(out)["diagnostics"]
    # (PyPy says "'break' not properly in loop")
    assert diag["severity"] == "error" and "'break'" in diag["message"] and "loop" in diag["message"] and diag["line"] == 3, diag


def test_redefined_builtins(client, project):
    # (the header lists the built-ins that it imports in files that redefine some of them)
    text = """from itertools import \\count
\\map = 5
def total(xs):
    from functools import \\reduce
    return reduce((+), xs)
for \\takewhile in (count(map), total([])):
    print(takewhile)
data Point(first_coord, second_coord)
points = [Point(1, 2)]
"""
    uri = client.open(os.path.join(project, "redefined.coco"), text)
    assert client.diagnostics(uri) == []
    client.change(uri, text + "points[0].", 2)
    items = client.request("textDocument/completion", {"textDocument": td(uri), "position": {"line": 9, "character": 10}})
    assert "first_coord" in [item["label"] for item in items["items"]]


def test_source_encodings(tmp_path):
    from coconut.lsp.uris import source_encoding
    path = tmp_path / "module.coco"
    for first_line, encoding in (
        (b"x = 1", "utf-8"), (b"# -*- coding: latin-1 -*-", "iso-8859-1"), (b"#!/usr/bin/env coconut-run\n# vim: set fileencoding=cp1252 :", "cp1252"),
        (b"\xef\xbb\xbfx = 1", "utf-8-sig"), (b"# coding: nonexistent", "utf-8"), (b"# coding: rot13", "utf-8"), (b"# coding: coconut", "utf-8"), (b"", "utf-8"),
    ):
        path.write_bytes(first_line + b"\n")
        assert source_encoding(str(path)) == encoding, first_line
    # names in files in other encodings can be found
    (tmp_path / "accents.coco").write_bytes("# coding: latin-1\ndef caf\xe9() = '\xe9'\n".encode("latin-1"))
    main = tmp_path / "main.coco"
    main.write_text("from accents import caf\xe9\ncaf\xe9()\n", encoding="utf-8")
    code, out, err = run_cli("definition", str(main), "2", "2")
    assert code == 0 and "accents.coco:2:5:" in out, out + err


def test_cli_check_pure(tmp_path):
    impure = tmp_path / "impure.coco"
    impure.write_text(PURE_CODE)
    code, out, err = run_cli("check", str(impure), "--pure")
    assert "mutating method 'append'" in out, out + err
    code, out, err = run_cli("check", str(impure))
    assert "mutating method" not in out


def test_cli_position_commands(coco_file):
    code, out, err = run_cli("definition", coco_file, "7", "25")
    assert code == 0 and ":5:5:" in out
    code, out, err = run_cli("symbols", coco_file, "--json")
    assert [s["name"] for s in json.loads(out)] == ["Point", "scale", "origin"]
    code, out, err = run_cli("compile", coco_file, "--no-line-comments")
    assert code == 0 and "def scale(p, k):" in out
    code, out, err = run_cli("docs", "fmap")
    assert code == 0 and "fmap" in out


def test_cli_format(tmp_path):
    messy = tmp_path / "messy.coco"
    messy.write_bytes(UNFORMATTED.replace("\n", "\r\n").encode("utf-8"))
    clean = tmp_path / "clean.coco"
    clean.write_text(FORMATTED)
    code, out, err = run_cli("format", "--check", str(tmp_path))
    assert code == 1
    assert "would reformat" in out and "messy.coco" in out and "clean.coco" not in out, out
    assert messy.read_bytes() == UNFORMATTED.replace("\n", "\r\n").encode("utf-8")
    code, out, err = run_cli("format", str(tmp_path))
    assert code == 0, err
    # (the file's line endings are kept)
    assert messy.read_bytes() == FORMATTED.replace("\n", "\r\n").encode("utf-8")
    assert run_cli("format", "--check", str(tmp_path))[0] == 0
    # (and its encoding, if it has a coding line)
    latin = tmp_path / "latin.coco"
    latin.write_bytes("# coding: latin-1\nx='\xe9'\n".encode("latin-1"))
    assert run_cli("format", str(latin))[0] == 0
    assert latin.read_bytes() == "# coding: latin-1\nx = '\xe9'\n".encode("latin-1")
    broken = tmp_path / "broken.coco"
    broken.write_text("x = (\n")
    code, out, err = run_cli("format", str(broken))
    assert code == 1 and "error" in err
    # and the Coconut in notebooks
    notebook = tmp_path / "notebook.ipynb"
    contents = '{"cells": [{"cell_type": "code", "source": "%s"}, {"cell_type": "code", "source": "x="}], "metadata": {"kernelspec": {"language": "coconut"}}}'
    notebook.write_text(contents % "%time x\\nx=1")
    code, out, err = run_cli("format", str(tmp_path))
    assert "formatted " + str(notebook) in out and "left cell 2 as it was" in err, (out, err)
    assert notebook.read_text() == contents % "%time x\\nx = 1"


def write_notebook(path, cells, language="coconut"):
    """Write a notebook file, given the source of each of its cells, or ("markdown", source)."""
    cells = [cell if isinstance(cell, tuple) else ("code", cell) for cell in cells]
    path.write_text(json.dumps({
        "cells": [{"cell_type": cell_type, "metadata": {}, "source": source.splitlines(True)} for cell_type, source in cells],
        "metadata": {"kernelspec": {"language": language}}, "nbformat": 4, "nbformat_minor": 5,
    }))


def test_cli_notebooks(tmp_path, capsys, monkeypatch):
    from coconut.lsp.cli import main
    monkeypatch.chdir(tmp_path)

    def run(*args):
        code = main(list(args))
        out, err = capsys.readouterr()
        return code, out, err

    # (all of the cells count in the numbers of cells, as in the formatter)
    write_notebook(tmp_path / "a.ipynb", [
        ("markdown", "# Shapes"),
        "%matplotlib inline\nunion Shape:\n    data Circle(r)\n    data Rect(w, h)",
        "def area(shape: Shape) = match shape:\n    case Circle(r) = 3 * r ** 2",
        "import os\narea(Circle(1))",
        "%%bash\necho area",
        "%time area(nowhere)",
        "x = u'd'\ny = = 5",
        "z = nowhere2\nz2 = u'd'",
    ])
    code, out, err = run("check", "a.ipynb")
    assert code == 1
    assert [line.split(" (")[0] for line in out.splitlines()] == [
        "a.ipynb:cell 6:1:12: warning: found undefined name 'nowhere'",
        "a.ipynb:cell 7:2:5: error: expected an expression after '=' [CoconutParseError]",
        "a.ipynb:cell 8:1:5: warning: found undefined name 'nowhere2'",
        "a.ipynb:cell 8:2:6: warning: found Python-2-style unicode string",
    ]
    code, out, err = run("check", "a.ipynb", "--json")
    diag = json.loads(out)["diagnostics"][-1]
    assert (diag["file"], diag["cell"], diag["line"], diag["column"]) == ("a.ipynb", 8, 2, 6)
    assert diag["fix"] == {"line": 2, "column": 6, "end_line": 2, "end_column": 7, "replacement": ""}
    # the project's configuration doesn't apply to notebooks, but options do
    (tmp_path / "pyproject.toml").write_text("[tool.coconut]\nstrict = true\n")
    write_notebook(tmp_path / "b.ipynb", ["f = lambda x: x"])
    assert run("check", "b.ipynb")[:2] == (0, "")
    assert "b.ipynb:cell 1:1:5: warning: found Python-style lambda" in run("check", "b.ipynb", "--strict")[1]

    # the code that magics run is Coconut (but only %time gives its value)
    write_notebook(tmp_path / "magics.ipynb", [
        "def f(x: int) -> int = x",
        "%prun -s cumtime -l 3 nowhere1 |> f",
        "%debug nowhere2 |> f",
        "%%prun -q\nnowhere3 |> f",
        "%%debug\nnowhere4 |> f",
        "%debug",
        "%timeit -n1 -r 1 nowhere5 |> f",
    ])
    assert [line.split(" (")[0] for line in run("check", "magics.ipynb")[1].splitlines()] == [
        "magics.ipynb:cell 2:1:23: warning: found undefined name 'nowhere1'",
        "magics.ipynb:cell 3:1:8: warning: found undefined name 'nowhere2'",
        "magics.ipynb:cell 4:2:1: warning: found undefined name 'nowhere3'",
        "magics.ipynb:cell 5:2:1: warning: found undefined name 'nowhere4'",
        "magics.ipynb:cell 7:1:18: warning: found undefined name 'nowhere5'",
    ]
    masked = Cell("", "coconut", "x = %time 1 |> f\ny = %timeit -o 1 |> f\nz = %prun -r 1 |> f", 0).lines
    assert masked == ["x =       1 |> f", 'y = eval("")', 'z = eval("")'], masked

    # the notebooks in a directory are only checked if they have Coconut in them
    write_notebook(tmp_path / "python.ipynb", ["x = = 1"], language="python")
    write_notebook(tmp_path / "magic.ipynb", ["x = 1", "%%coconut\nx |> = 2"], language="python")
    (tmp_path / "empty.ipynb").write_text("")
    code, out, err = run("check", ".", "--json")
    assert code == 1
    assert json.loads(out)["files_checked"] == 4
    assert set((os.path.basename(diag["file"]), diag["cell"]) for diag in json.loads(out)["diagnostics"] if diag["severity"] == "error") == set([("a.ipynb", 7), ("magic.ipynb", 2)])
    for name in ("python.ipynb", "empty.ipynb"):
        code, out, err = run("check", name, "-W")
        assert code == 0 and out.startswith(name + ":1:1: info: there's no Coconut code in this notebook"), out
    (tmp_path / "broken.ipynb").write_text('{"coconut": ')
    code, out, err = run("check", "broken.ipynb")
    assert code == 1 and out.startswith("broken.ipynb:1:1: error: broken.ipynb isn't a notebook, since it isn't valid JSON"), out
    assert run("symbols", "broken.ipynb")[0] == 2
    (tmp_path / "broken.ipynb").unlink()

    # the other commands
    path = str(tmp_path / "a.ipynb")
    assert run("definition", "a.ipynb", "2", "1", "--cell", "4")[:2] == (0, path + ":cell 3:1:5: def area(shape: Shape) = match shape:\n")
    code, out, err = run("references", "a.ipynb", "3", "10", "--cell", "2", "--json")
    assert json.loads(out) == [
        {"file": path, "cell": cell, "line": line, "column": column, "end_column": column + 6}
        for cell, line, column in ((2, 3, 10), (3, 2, 10), (4, 2, 6))
    ]
    for args, message in (
        (("a.ipynb", "1", "1"), "need the number of the cell"),
        (("a.ipynb", "1", "1", "--cell", "1"), "no Coconut code in that cell"),
        (("a.ipynb", "1", "1", "--cell", "5"), "no Coconut code in that cell"),
        (("a.ipynb", "1", "1", "--cell", "2"), "isn't Coconut code"),
        (("a.ipynb", "5", "1", "--cell", "2"), "no such line"),
        (("a.coco", "1", "1"), "a.coco"),
    ):
        code, out, err = run("definition", *args)
        assert code == 2 and message in err, (args, err)
    code, out, err = run("symbols", "a.ipynb")
    assert out.splitlines()[:4] == ["cell 2:2:7: class Shape", "cell 2:3:10: data Circle (in Shape)", "cell 2:4:10: data Rect (in Shape)", "cell 3:1:5: function area"]
    code, out, err = run("missing-cases", ".")
    assert out == os.path.join(".", "a.ipynb") + """:cell 3:1:1: missing case Rect(w, h) (to add at the end of line 2)
    case Rect(w, h) = (raise)(NotImplementedError())
"""
    assert run("compile", "a.ipynb")[:2] == (1, "")
    code, out, err = run("compile", "b.ipynb")
    assert code == 0 and "f = lambda x: x  #1 (line in cell 1)\n" in out, out


def test_cli_errors(tmp_path):
    # what doesn't compile isn't replaced by something that does
    path = tmp_path / "bad.coco"
    path.write_text("x = 1\ny = = 2\n")
    code, out, err = run_cli("compile", str(path))
    assert (code, out) == (1, "") and "bad.coco:2:5: error: expected an expression" in err, (out, err)
    path.write_text("x = 1 +\ny = (1\nz = 5 5\n")
    code, out, err = run_cli("check", str(path))
    assert code == 1 and [line.split("bad.coco:")[1][:2] for line in out.splitlines()] == ["1:", "2:", "3:"], (out, err)
    code, out, err = run_cli("symbols", str(tmp_path / "missing.coco"))
    assert code == 2 and "missing.coco" in err and "Traceback" not in err, err


def test_cli_accepts_stdio_flag():
    # LSP clients often launch servers with --stdio; it must start the server, not error out
    proc = subprocess.Popen(SERVER_CMD + ["--stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate(b"", timeout=30)
    assert b"unrecognized arguments" not in err


def test_cli_check_mypy(tmp_path):
    pytest.importorskip("mypy")
    path = tmp_path / "typed.coco"
    path.write_text("def f(x: int) -> str = x\n")
    code, out, err = run_cli("check", str(path), "--mypy")
    assert code == 1 and ":1:24: error: Incompatible return value type" in out, out + err


def test_type_checker_failures(tmp_path, monkeypatch):
    # when a type checker fails, checking a file does too, rather than finding no problems in it
    from coconut.lsp import typecheck
    from coconut.lsp.cli import Engine
    path = tmp_path / "typed.coco"
    path.write_text("def f(x: int) -> int = x\n")
    results = []
    all_args = []

    def run_checker(name, args, **kwargs):
        all_args.append(args)
        return results.pop(0)
    monkeypatch.setattr(typecheck, "run_checker", run_checker)
    monkeypatch.setattr(typecheck, "mypy_available", lambda: True)
    monkeypatch.setattr(typecheck, "pyright_available", lambda: True)
    crash = ("", "error: INTERNAL ERROR -- Please try using mypy master on GitHub:\nhttps://mypy.readthedocs.io\n", 2)
    for checker, checker_results, message in (
        # (mypy crashes when another mypy writes to its cache at the same time, so it's run again without one)
        ("mypy", [crash, ("", "", 0)], None),
        ("mypy", [crash, crash], "since mypy failed with exit code 2: error: INTERNAL ERROR"),
        ("mypy", [("", "mypy: error: unrecognized arguments: --nonexistent\n", 2)], "since mypy failed with exit code 2: mypy: error: unrecognized"),
        ("pyright", [("", "Traceback:\nOSError: no node\n", 1)], "since pyright failed with exit code 1: OSError: no node"),
    ):
        results[:] = checker_results
        all_args[:] = []
        diagnostics = Engine({checker: True}, [str(tmp_path)]).check(str(path))
        assert not results, (checker, results)
        assert ["--cache-dir", os.devnull] == all_args[-1][-3:-1] or len(checker_results) == 1, all_args
        if message is None:
            assert not diagnostics, diagnostics
        else:
            assert len(diagnostics) == 1 and message in diagnostics[0]["message"] and diagnostics[0]["severity"] == 1, diagnostics


def test_cli_check_pyright(tmp_path):
    pytest.importorskip("pyright")
    path = tmp_path / "typed.coco"
    path.write_text("def f(x: int) -> str = x\n")
    code, out, err = run_cli("check", str(path), "--pyright")
    assert code == 1 and ':1:24: error: Type "int" is not assignable to return type "str"' in out, out + err


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_cli_check_notebook_types(tmp_path, checker):
    # a cell with an error in it doesn't keep the others from being type checked
    pytest.importorskip(checker)
    path = tmp_path / "typed.ipynb"
    write_notebook(path, [("markdown", "Types"), "def f(x: int) -> int = x", "y = = 1", "%time f(1)\n%time f('a')", "import asyncio\nawait asyncio.sleep(1)\nf"])
    code, out, err = run_cli("check", str(path), "--" + checker, "--json")
    diags = json.loads(out)["diagnostics"]
    assert [(diag["cell"], diag["line"], diag["source"]) for diag in diags] == [(3, 1, "coconut"), (4, 2, checker)], out + err


@pytest.mark.parametrize("checker", ["pyright", "mypy"])
def test_cli_check_internals(tmp_path, checker):
    # errors that mention Coconut's internals are put in terms of the Coconut code, rather than left out
    pytest.importorskip(checker)
    path = tmp_path / "sections.coco"
    path.write_text("x: int = (.+1)\n")
    code, out, err = run_cli("check", str(path), "--" + checker)
    assert code == 1 and ":1:" in out and "(. + int)" in out and "_coconut" not in out, out + err


# -----------------------------------------------------------------------------------------------------------------------
# UNIT TESTS:
# -----------------------------------------------------------------------------------------------------------------------

def test_blank_strings_and_comments():
    line = '''x = f("a(b)", 'c') + g(f"{x}") # comment x'''
    blanked = blank_strings_and_comments(line)
    assert len(blanked) == len(line)
    assert "a(b)" not in blanked and "comment" not in blanked and "{x}" in blanked
    assert word_occurrences(line, "x") == [0, 26]


def set_age(path, seconds):
    then = time.time() - seconds
    os.utime(str(path), (then, then))


def test_overlay_is_kept(tmp_path):
    from coconut.lsp.overlay import Overlay
    root, base_dir = tmp_path / "project", tmp_path / "mirror"
    write_files(root, {"main.coco": "import a, broken, plain\n", "a.coco": "x = 1\n", "broken.coco": "x = (\n", "plain.py": "y = 1\n"})
    text = (root / "main.coco").read_text()
    compiled, settings = [], {"target": "sys"}

    def compile_func(code):
        compiled.append(code)
        return "# compiled\n" + code + "\n# the end" if "(" not in code else None

    def prepare():
        """Do what a server that was just started does, and get what it compiles."""
        del compiled[:]
        overlay = Overlay(compile_func, str(base_dir), lambda: settings)
        for _ in range(2):
            overlay.prepare(str(root / "main.coco"), text, [str(root)])
        return overlay, sorted(compiled)

    # (even what doesn't compile is only compiled once, and is still found)
    overlay, found = prepare()
    assert found == ["x = (\n", "x = 1\n"]
    mirrored = dict((name, overlay.script_path(str(root / name), [str(root)])) for name in ("a.coco", "broken.coco"))
    with open(mirrored["a.coco"]) as f:
        assert f.read().startswith("# compiled\nx = 1\n\n# the end\n# coconut-language-server: ")
    assert overlay.to_real(mirrored["broken.coco"]) == (str(root / "broken.coco"), True)
    plain = os.path.join(os.path.dirname(mirrored["a.coco"]), "plain.py")
    set_age(plain, 1000)
    old_time = os.stat(plain).st_mtime
    # what's there is used again the next time, unless it's been changed
    assert prepare()[1] == ["x = (\n"]
    assert os.stat(plain).st_mtime == old_time
    (root / "a.coco").write_text("x = 2\n")
    (root / "plain.py").write_text("y = 2\n")
    assert prepare()[1] == ["x = (\n", "x = 2\n"]
    with open(plain) as f:
        assert f.read() == "y = 2\n"
    # or it would be compiled differently
    settings["lint"] = False
    assert prepare()[1] == ["x = (\n"]
    settings["target"] = "3.9"
    assert prepare()[1] == ["x = (\n", "x = 2\n"]
    assert not list(base_dir.glob("**/*.tmp"))


def test_overlay_is_cleaned_up(tmp_path):
    from coconut.lsp import overlay as overlay_module
    from coconut.lsp.overlay import Overlay
    base_dir = tmp_path / "mirror"
    directories = {}
    for name in ("used", "unused", "gone"):
        root = tmp_path / name
        write_files(root, {"main.coco": "import a, sub.b, c\n", "a.coco": "x = 1\n", "sub/b.coco": "x = 1\n", "c.py": ""})
        overlay = Overlay(lambda code: code, str(base_dir), lambda: {})
        overlay.prepare(str(root / "main.coco"), (root / "main.coco").read_text(), [str(root)])
        directories[name] = Path(overlay.mirror_root(str(root)))
        assert directories[name].is_dir()
    write_files(base_dir, {
        ".mypy_cache/x.json": "{}", "mine/x.py": "", "old-0123456789ab/x.py": "", "new-0123456789ab/x.py": "",
        "stray-0123456789ab/.coconut-workspace": str(tmp_path / "gone"),
    })
    used = directories["used"]
    write_files(used, {"a.py.1.tmp": "", "a.py.2.tmp": "", "deleted.py": "", "new.py": "", "deleted/x.py": ""})
    long_ago = 10 * overlay_module.MAX_UNUSED_TIME
    set_age(directories["unused"] / ".coconut-workspace", long_ago)
    set_age(base_dir / "old-0123456789ab", long_ago)
    for path in ("a.py", "a.py.1.tmp", "deleted.py", "deleted/x.py", "sub/b.py", "c.py"):
        set_age(used / path, long_ago)
    overlay_module.shutil.rmtree(str(tmp_path / "gone"))
    overlay = Overlay(lambda code: code, str(base_dir), lambda: {})
    overlay.clean_up(lambda: True)
    assert directories["gone"].is_dir() and (used / "deleted.py").exists()
    overlay.clean_up()
    assert set(path.name for path in base_dir.iterdir()) == {used.name, ".mypy_cache", "mine", "new-0123456789ab", "stray-0123456789ab"}
    assert set(path.relative_to(used).as_posix() for path in used.glob("**/*") if path.is_file()) == {
        ".coconut-workspace", "a.py", "a.py.2.tmp", "sub/b.py", "c.py", "new.py",
    }
    assert not (used / "deleted").exists()


class FakeConnection(object):
    """A connection that has the given messages come from the editor and keeps track of what's sent to it."""

    def __init__(self, messages=()):
        self.messages = list(messages)
        self.sent = []

    def read_message(self):
        return self.messages.pop(0) if self.messages else None

    def respond(self, msg_id, result=None, error=None):
        self.sent.append((msg_id, (error or {}).get("code"), result))

    def notify(self, method, params):
        self.sent.append((method, params))

    request = notify


def test_cancel_before_handled():
    from coconut.lsp.protocol import REQUEST_CANCELLED
    from coconut.lsp.server import CoconutLanguageServer
    handled = []

    def slow_hover(params):
        handled.append(params["name"])
        # (the first one takes until the second one has been cancelled)
        while handled == ["first"] and not server.cancelled:
            time.sleep(0.01)
        return params["name"]

    connection = FakeConnection([
        {"id": 0, "method": "initialize", "params": {}},
        {"id": 1, "method": "textDocument/hover", "params": {"name": "first"}},
        {"id": 2, "method": "textDocument/hover", "params": {"name": "second"}},
        {"id": 3, "method": "textDocument/hover", "params": {"name": "third"}},
        {"method": "$/cancelRequest", "params": {"id": 2}},
        # (nothing has this one)
        {"method": "$/cancelRequest", "params": {"id": 17}},
        {"id": 4, "method": "shutdown"},
        {"method": "exit"},
    ])
    server = CoconutLanguageServer(connection)
    server.handlers["textDocument/hover"] = slow_hover
    assert server.run() == 0
    assert handled == ["first", "third"]
    assert [message[:2] for message in connection.sent if message[0] in range(1, 5)] == [(1, None), (2, REQUEST_CANCELLED), (3, None), (4, None)]
    assert not server.cancelled


def test_errors_are_shown_first(tmp_path):
    # before trying to find out what else there is to know about the rest of the code, which takes longer
    from coconut.lsp.notebook import Layout, compile_cells
    from coconut.lsp.server import CoconutLanguageServer, Document
    from coconut.lsp.worker import InProcessCompiler

    class Compiler(InProcessCompiler):
        def call(self, method, params=None, timeout=None, job=None):
            events.append(params["code"])
            return super(Compiler, self).call(method, params, timeout, job)

    events = []
    connection = FakeConnection()
    connection.notify = lambda method, params: events.append([method] + [diag["range"]["start"]["line"] for diag in params.get("diagnostics", ())])
    server = CoconutLanguageServer(connection, Compiler())
    text = "x = 1\ny = (\nz = 2\n"
    doc = Document("file:///a.coco", str(tmp_path / "a.coco"), text, 1)
    server.docs[doc.uri] = doc
    server.compile_document(doc, text, 1, server.settings)
    assert events[:2] == [text, ["textDocument/publishDiagnostics", 1]] and len(events) == 4 and events[-1] == ["coconut/compiled"], events
    assert doc.good is not None and "z = 2" in doc.good.compiled
    # (nothing else is done for a version that isn't the current one anymore)
    del events[:]
    doc.version = 2
    server.compile_document(doc, text, 1, server.settings)
    assert events == [text], events

    del events[:]
    layout = Layout([Cell(None, "coconut", code, 1) for code in ("x = (", "y = 1", "z = ]")])
    _, _, errors = compile_cells(layout, lambda code: server.compiler.call("compile", {"code": code}), on_error=lambda i, error: events.append((i, error["message"])))
    assert sorted(event for event in events if isinstance(event, tuple)) == sorted((i, error["message"]) for i, error in errors.items())
    assert sorted(errors) == [0, 2] and isinstance(events[1], tuple) and not isinstance(events[-1], tuple)


def test_stopping_a_compile():
    from coconut.lsp.worker import CompileCancelled, WorkerClient
    code = "f = x => x |> (y => y + 1) |> str\n" * 3000
    worker = WorkerClient()
    outcomes = []

    def compile_it(job):
        try:
            outcomes.append(worker.call("compile", {"code": code}, job=job)["compiled"] is not None)
        except CompileCancelled as err:
            outcomes.append(err)

    job, other_job = object(), object()
    try:
        assert worker.call("compile", {"code": "x = 1\n"}, job=job)["compiled"]
        assert worker.time_spent(job) is None and worker.time_spent(None) is None
        thread = threading.Thread(target=compile_it, args=(job,))
        thread.start()
        while worker.time_spent(job) is None:
            time.sleep(0.01)
        # (only what it's being asked to stop is stopped)
        worker.cancel(other_job)
        worker.cancel(None)
        assert worker.time_spent(other_job) is None and worker.time_spent(job) >= 0 and thread.is_alive()
        worker.cancel(job)
        thread.join(60)
        assert not thread.is_alive() and len(outcomes) == 1 and isinstance(outcomes[0], CompileCancelled), outcomes
        # (nothing's left of that for the next one)
        worker.cancel(job)
        assert worker.call("compile", {"code": "y = 1\n"}, job=job)["compiled"].count("y = 1") == 1
    finally:
        worker.close()


def test_which_compiles_are_stopped():
    from coconut.lsp import server as server_module
    from coconut.lsp.server import CoconutLanguageServer, Document
    from coconut.lsp.worker import InProcessCompiler

    class Compiler(InProcessCompiler):
        spent = None

        def time_spent(self, job):
            return self.spent if job is doc else None

        def cancel(self, job):
            cancelled.append(job)

    compiler = Compiler()
    server = CoconutLanguageServer(FakeConnection(), compiler)
    doc = Document("file:///a.coco", "/a.coco", "x = 1\n", 1)
    for spent, compile_time, age, is_stopped in (
        (None, 10, 0, False),  # (it's not being compiled)
        (1, 10, 0, True),
        (1, 0, 0, False),  # (it's never been compiled before)
        (9.8, 10, 0, False),  # (it's almost done)
        (0.1, 0.9 * server_module.MIN_TIME_SAVED, 0, False),
        (0.1, 2, server_module.MAX_RESULT_AGE - 1, True),
        # (something has to be compiled every so often even while someone keeps typing)
        (0.1, 2, server_module.MAX_RESULT_AGE * 2, False),
        (0.1, 20, server_module.MAX_RESULT_AGE * 2, True),
        (0.1, 20, 20 * server_module.MAX_RESULT_AGE_FACTOR + 1, False),
    ):
        cancelled = []
        compiler.spent, doc.good_compile_time, doc.compiled_at, doc.needs_compile = spent, compile_time, time.time() - age, False
        with server.cond:
            server.schedule_change(doc)
        assert cancelled == ([doc] if is_stopped else []), (spent, compile_time, age)
        # (it always has to be compiled again)
        assert doc.needs_compile


def test_results_after_typing(tmp_path):
    # whatever is stopped or skipped while someone's typing, what's shown once they stop is about the code as it is then
    base = "import os\n" + "".join("def f{i}(x) = x |> (y => y + {i}) |> str\n".format(i=i) for i in range(600))
    typed = "result = f1(undefined_name) |> len"
    texts = [base + typed[:i] + "\nlast = 1\n" for i in range(1, len(typed) + 1)]
    broken = [base + typed + "\nlast = (1\n", base + typed + "\nlast = (1 +\n"]
    c = LspClient(str(tmp_path))
    try:
        uri = c.open(str(tmp_path / "a.coco"), base)
        c.diagnostics(uri, version=1)
        found = []
        version = 1
        for sequence in (texts, broken, texts[-3:]):
            for i, text in enumerate(sequence):
                version += 1
                c.change(uri, text, version)
                # (long enough for some of them to start being compiled)
                time.sleep(0.6 if i % 8 == 5 else 0.05)
            found.append(sorted((diag["range"]["start"]["line"], diag["message"]) for diag in c.diagnostics(uri, version=version)))
            symbols = [symbol["name"] for symbol in c.request("textDocument/documentSymbol", {"textDocument": td(uri)})]
            assert "f599" in symbols and "result" in symbols, symbols[-5:]
        fresh = []
        for i, text in enumerate((texts[-1], broken[-1])):
            other = c.open(str(tmp_path / "b{i}.coco".format(i=i)), text)
            fresh.append(sorted((diag["range"]["start"]["line"], diag["message"]) for diag in c.diagnostics(other, version=1)))
        assert found == fresh + fresh[:1]
        assert any("undefined_name" in message for _, message in found[0]) and any("unclosed" in message for _, message in found[1]), found
    finally:
        c.close()


def test_reading_statements_again():
    def described(token):
        items = [described(item) for item in token.items] if token.items is not None else None
        return token.kind, token.text, token.line, token.col, token.escaped, token.end, items

    def tree(statements):
        return [(statement.indent, [described(item) for item in statement.items], tree(statement.children)) for statement in statements]

    def read(text, last):
        reader, new = Reader(text, last), Reader(text)
        assert tree(reader.statements()) == tree(new.statements()), text
        assert reader.comments == new.comments and reader.custom_ops == new.custom_ops, text
        return reader

    blocks = [
        "import os\n", "# comment\n", "def f(x):\n    # inside\n    return (x,\n        1)\n", "x = [\n    1,  # one\n]\n\n",
        "data A(x):\n    def g(self) = f\"{self.x!r:>{10}}\"\n", 's = \"\"\"a\nb\"\"\"\n', "y = 1; z = 2\n",
    ]
    text = "".join(blocks * 3)
    last = read(text, None)
    # only what's around a change is read again
    changed = read(text.replace("y = 1; z", "y = 12; z", 1), last)
    count = len(last.statements())
    is_same = [new is old for new, old in zip(changed.statements(), last.statements())]
    assert len(is_same) == count and count - 3 <= sum(is_same) < count, is_same
    # (from the change on, if it adds a line)
    changed = read(text.replace("y = 1; z", "\ny = 1; z", 1), last)
    assert not any(new is old for new, old in zip(changed.statements()[-5:], last.statements()[-5:]))
    # changes to what the code around them is part of
    for old, new in (
        ("def f", "    def f"), ("x = [", "    x = ["), ("]\n", "\n"), ("(x,", "x,"), ("        1)", "        1"), ('s = \"\"\"', "s = "),
        ("# comment", "if x: # comment"), ("import os\n", "operator %%\n"), ("import os\n", "from a import (\noperator %%"), ("y = 1", "y = 1 \\\n"),
        ("import os", ""), ("data A(x):\n", ""), ("f\"{", "f\"{("), ("y = 1", "y = \"\"\""),
    ):
        for changed_text in (text.replace(old, new, 1), text.replace(old, new), new.join(text.rsplit(old, 1))):
            read(text, read(changed_text, last))
    rand = random.Random(0)
    pieces = ["(", ")", "[", "]", "{", "'", '\"\"\"', "\n", "\\\n", "#", " ", "    ", "f'{", "operator %%\n", "from a import (\n", "def f(x) =\n", "x", "%%"]
    for _ in range(20):
        current, last = text, read(text, None)
        for _ in range(20):
            start = rand.randrange(len(current))
            end = start + rand.choice((0, 0, 0, 1, 5, 40))
            current = current[:start] + rand.choice(pieces) * (start == end or rand.random() < 0.3) + current[end:]
            last = read(current, last)


def test_caches_are_bounded(tmp_path, monkeypatch):
    from coconut.lsp.symbols import WorkspaceIndex
    write_files(tmp_path, dict(("m{i}.coco".format(i=i), "name{i} = 1\n".format(i=i)) for i in range(6)))
    paths = [str(tmp_path / "m{i}.coco".format(i=i)) for i in range(6)]
    size = len("name0 = 1\n")
    monkeypatch.setattr(resolve, "MAX_CACHED_SIZE", 3 * size + 1)
    files = resolve.Files(lambda path: None)
    for path in paths + paths[4:5]:
        assert files.get(path).all_uses()
    assert list(files.scopes) == [paths[3], paths[5], paths[4]] and files.scopes_size == 3 * size
    (tmp_path / "m3.coco").write_text("")
    files.get(paths[3])
    assert list(files.scopes) == [paths[5], paths[4], paths[3]] and files.scopes_size == 2 * size
    assert not files.forget(1000) and len(files.scopes) == 3
    assert files.forget(-1) and not files.scopes and files.scopes_size == 0 and not files.forget(-1)
    # (what's been read is only kept for as long as it's what's in the file)
    assert files.get(paths[0]).all_uses()

    index = WorkspaceIndex()
    assert len(index.search([str(tmp_path)], "name")) == 5
    os.remove(paths[0])
    assert len(index.search([str(tmp_path)], "name")) == 4
    assert sorted(index.cache) == paths[1:]


def test_index_skips_virtual_environments(tmp_path):
    from coconut.lsp.symbols import WorkspaceIndex
    write_files(tmp_path, {"a.coco": "name1 = 1\n", "sub/b.coco": "name2 = 1\n", "py313/pyvenv.cfg": "", "py313/lib/c.coco": "name3 = 1\n"})
    assert len(WorkspaceIndex().search([str(tmp_path)], "name")) == 2


@pytest.mark.skipif(not hasattr(gc, "freeze"), reason="PyPy's garbage collector doesn't have gc.freeze")
def test_garbage_is_collected():
    from coconut.lsp.worker import collect_garbage, release_memory

    class Node(object):
        pass

    def make_cycle():
        node = Node()
        node.itself = node
        return node, weakref.ref(node)

    try:
        node, ref = make_cycle()
        collect_garbage(freeze=True)
        # (what's there isn't gone through again by the collections that Python does by itself)
        del node
        gc.collect()
        assert ref() is not None
        # but it doesn't stay there forever if it isn't needed anymore
        collect_garbage(freeze=True)
        assert ref() is None
        node, ref = make_cycle()
        gc.freeze()
        del node
        release_memory()
        assert ref() is None
    finally:
        gc.unfreeze()


def test_memory_is_given_back(tmp_path):
    from coconut.lsp.server import CoconutLanguageServer
    from coconut.lsp.worker import WorkerClient
    write_files(tmp_path, {"a.coco": "x = 1\n"})
    server = CoconutLanguageServer(FakeConnection(), WorkerClient())
    try:
        # (nothing's been compiled yet)
        server.forget_unused()
        assert server.compiler.proc is None
        assert server.compile_for_overlay("x = 1 |> str") is not None and server.has_garbage
        server.files.get(str(tmp_path / "a.coco"))
        server.files.scopes = resolve.OrderedDict((path, cached[:3] + (0,)) for path, cached in server.files.scopes.items())
        server.forget_unused()
        assert not server.files.scopes and not server.has_garbage
        assert server.compile_for_overlay("x = 1 |> str") is not None
    finally:
        server.compiler.close()


@pytest.mark.skipif(not jedi_available(), reason="requires jedi")
def test_read_ahead(tmp_path):
    from coconut.lsp import read_ahead
    from coconut.lsp.intel import forget_parsed, jedi_friendly
    from coconut.lsp.overlay import Overlay
    from coconut.lsp.worker import release_memory
    from parso.cache import parser_cache
    root = tmp_path / "project"
    text = "from helpers import helper, other\nimport textwrap, nothing\nhelper().upper()\n"
    write_files(root, {"main.coco": text, "helpers.coco": "def helper() = 'a'\n"})
    overlay = Overlay(lambda code: compile_coconut(code)["compiled"], str(tmp_path / "mirror"))
    path = str(root / "main.coco")
    overlay.prepare(path, text, [str(root)])
    proc = read_ahead.start(path, text, [str(root)], overlay)
    assert proc.wait(timeout=300) == 0

    analyzer = Analyzer(path, text, CompiledDocument(text, compile_coconut(text)["compiled"]), [str(root)], overlay)
    analyzer.read_imports()
    assert len(list(analyzer.read_ahead())) > 1
    helpers = overlay.script_path(str(root / "helpers.coco"), [str(root)])

    def parsed():
        return set(os.path.basename(str(path)) for items in parser_cache.values() for path in items)

    assert {"helpers.py", "textwrap.py"} <= parsed() and "main.py" in parsed()
    assert not forget_parsed(1000)
    assert forget_parsed(-1, [helpers])
    release_memory()
    assert "helpers.py" in parsed() and "textwrap.py" not in parsed()
    assert "upper" in [item["label"] for item in analyzer.completions(2, len("helper().up"))]

    # only what's changed is different after an edit
    compiled, edited = (jedi_friendly(compile_coconut(code)["compiled"]).split("\n") for code in (text, "x = 1\n" + text))
    assert len(edited) == len(compiled) + 1 and len(set(edited) - set(compiled)) <= 2, set(edited) - set(compiled)


@pytest.mark.skipif(not HAS_PYFLAKES, reason="requires pyflakes")
def test_fast_checker():
    import ast
    from pyflakes import checker, messages
    from coconut.lsp.compiler import fast_checker
    code = textwrap.dedent('''\
        unknown0
        from os import *
        from os import path
        import re, sys
        def f(x, y):
            from sys import path
            z = unknown1 + x
            return path, __class__, __file__
        from sys import *
        class A(unknown2):
            unknown2 = unknown2
            def g(self):
                __class__, unknown3, __module__
                try:
                    del unknown4
                except NameError as e:
                    unknown1
            [unknown5 for unknown6 in unknown7]
        def g():
            global unknown8
            unknown8 = "{} {}".format(1)
            unknown9: unknown10 = 1
        __all__ = ["f", "unknown11"]
    ''')
    for code in (code, code.replace("from os import *\n", ""), code.replace("import *", "import argv"), compile_coconut(MAIN + "nowhere\nnowhere")["compiled"]):
        found, expected = [
            [(type(message).__name__, message.lineno, message.col, message.message_args) for message in w.messages if not isinstance(message, messages.ImportStarUsage)]
            for w in (fast_checker(ast.parse(code)), checker.Checker(ast.parse(code)))
        ]
        assert found == expected and found


@pytest.mark.skipif(not HAS_PYFLAKES, reason="requires pyflakes")
@pytest.mark.parametrize("target", ["universal", "sys"])
def test_lint_imports_from_typing(target):
    code = textwrap.dedent('''\
        from typing import TYPE_CHECKING, cast, overload
        if TYPE_CHECKING:
            from os import PathLike
            from sys import argv
        else:
            argv = map
        @overload
        def f(x: int) -> int: ...
        @overload
        def f(x: str) -> str: ...
        def f(x) = argv(x)
        y = cast("PathLike", f(1))
        def g(): pass
        def g(): pass
    ''')
    messages = [diag["message"] for diag in compile_coconut(code, {"target": target})["diagnostics"] if diag.get("source") == "pyflakes"]
    assert messages == ["redefinition of unused 'g' from line 13"]


def test_line_diff():
    old = ["a", "b", "c", "d"]
    new = ["a", "b", "X", "c", "d"]
    diff = LineDiff(old, new)
    assert diff.new_to_old(3) == 2 and diff.old_to_new(2) == 3
    assert diff.new_to_old(2) is None
    assert diff.nearest_new_to_old_before(2) == 1
    for old, new, expected in (
        ("abc", "abc", [0, 1, 2]),
        ("abc", "abxc", [0, 1, 3]),
        ("abc", "", [None, None, None]),
        ("", "abc", []),
        ("abc", "bc", [None, 0, 1]),
        ("abc", "ab", [0, 1, None]),
        ("aaa", "aa", [0, 1, None]),
        ("abcdef", "axcdyf", [0, None, 2, 3, None, 5]),
        ("abcdef", "aefbcd", [0, 3, 4, 5, None, None]),
    ):
        diff = LineDiff(list(old), list(new))
        assert [diff.old_to_new(i) for i in range(len(old))] == expected
        assert [diff.new_to_old(j) for j in range(len(new))] == [expected.index(j) if j in expected else None for j in range(len(new))]


def test_source_mapping_roundtrip():
    src = "def add(a, b) = a + b\nresult = [1, 2] |> map$(add$(1)) |> list\n"
    doc = CompiledDocument(src, compile_coconut(src)["compiled"])
    line = src.splitlines()[1]
    col = line.index("add")
    cl, cc = doc.source_to_compiled(1, col)
    assert doc.compiled_line(cl)[cc:cc + 3] == "add"
    assert doc.compiled_to_source(cl, cc, word="add") == (1, col, col + 3)


def test_source_mapping_in_multi_line_expressions():
    src = "def add(a, b) = a + b\nxs = [1, 2]\nresult = (\n    xs\n    |> map$(add$(1))\n    |> map$(add$(2))\n    |> list\n)\n"
    doc = CompiledDocument(src, compile_coconut(src)["compiled"])
    compiled_lns = []
    for ln, name in ((2, "result"), (4, "add"), (5, "add"), (6, "list")):
        col = src.splitlines()[ln].index(name)
        compiled_ln, compiled_col = doc.source_to_compiled(ln, col)
        assert doc.compiled_line(compiled_ln)[compiled_col:].startswith(name)
        assert doc.compiled_to_source(compiled_ln, compiled_col, word=name) == (ln, col, col + len(name))
        compiled_lns.append(compiled_ln)
    assert len(set(compiled_lns)) == 4, compiled_lns


def test_source_mapping_in_multi_line_strings():
    src = 'def f(x):\n    return """a\nb""" + x\n\ny = """\nc\nd"""\nz = f(\n    """e\nf""",\n)\n'
    doc = CompiledDocument(src, compile_coconut(src)["compiled"])
    # (only the last line of these statements says which line it came from, but type checkers report errors on the first one)
    for ln, code in ((1, 'return """a'), (4, 'y = """'), (7, 'z = f(')):
        compiled_ln, = [i for i, line in enumerate(doc.compiled_lines) if line.strip().startswith(code)]
        assert doc.line_map[compiled_ln] is None or ln == 7, doc.compiled_lines[compiled_ln]
        src_ln, start, end = doc.compiled_to_source(compiled_ln)
        assert src_ln == ln and src.splitlines()[ln][start:end] == code, (src_ln, start, end)
    # (what's in the header didn't come from anywhere)
    assert doc.compiled_to_source(5) is None


def test_reexports_not_unused():
    # imports like 'from os import path as path' are explicit re-exports (PEP 484), as are imports of names in __all__
    result = compile_coconut("from os import path as path\nimport sys as sys\nfrom os import sep\n__all__ = ['sep']\nimport json\n")
    assert result["compiled"] is not None
    unused = [d["message"] for d in result["diagnostics"] if "unused" in d["message"]]
    assert unused and all("json" in m for m in unused), unused


@pytest.mark.parametrize("code, line, col", [
    ("x = 1\ny = (1 +\nz = 3\n", 1, 4),
    ("def f(x) =\n", 0, None),
    ("a = 1\nb = 2 3\n", 1, None),
])
def test_error_positions(code, line, col):
    result = compile_coconut(code)
    assert result["compiled"] is None
    errors = [d for d in result["diagnostics"] if d["severity"] == 1]
    assert errors and errors[0]["range"]["start"]["line"] == line
    if col is not None:
        assert errors[0]["range"]["start"]["character"] == col
    rng = errors[0]["range"]
    assert (rng["end"]["line"], rng["end"]["character"]) >= (rng["start"]["line"], rng["start"]["character"])


def error_diagnostics(code):
    """The errors that compile_coconut finds in code, with their ranges and suggested fixes."""
    return [
        (diag["message"], diag["range"], diag.get("data", {}).get("fix"))
        for diag in compile_coconut(code)["diagnostics"]
        if diag["severity"] == 1
    ]


@pytest.fixture
def incremental_compiles(monkeypatch):
    """Compile with incremental parsing (as the language server's worker can), starting from an empty cache."""
    from coconut import constants
    from coconut.api import use_incremental_parsing
    from coconut.lsp import compiler
    if not use_incremental_parsing():
        pytest.skip("incremental parsing isn't supported here")
    use_incremental_parsing(False)  # (which empties the cache)
    monkeypatch.setattr(compiler, "USE_INCREMENTAL", True)
    monkeypatch.setattr(constants, "disable_incremental_for_len", 40960)
    yield
    use_incremental_parsing(False)


def check_incremental_errors(monkeypatch, texts):
    """Check that compiling each of texts in turn with incremental parsing, which reuses what it can of parsing the
    ones before it, finds the same errors (with the same ranges and fixes) as compiling it on its own without."""
    from coconut.lsp import compiler
    with monkeypatch.context() as patch:
        patch.setattr(compiler, "USE_INCREMENTAL", False)
        expected = [error_diagnostics(text) for text in texts]
    for text, expected_errors in zip(texts, expected):
        assert error_diagnostics(text) == expected_errors, text
    return [[message for message, _, _ in errors] for errors in expected]


def test_incremental_errors_in_another_document(incremental_compiles, monkeypatch):
    # (another document's results don't show how far parsing this one got, nor do the results from parsing this one
    #  before an edit or after finding the possible causes of an error)
    elsif_code = "x = 1\nif x:\n    pass\nelsif x:\n"
    class_code = "Stack(list):\n    pass\n"
    messages = check_incremental_errors(monkeypatch, [
        elsif_code,
        class_code,
        class_code.replace("pass", "pas"),
        class_code,
        class_code,
    ])
    assert messages[0] == ["use 'elif' instead of 'elsif'"]
    assert messages[1:] == [["expected 'class' before 'Stack' to define a class"]] * 4


@pytest.mark.parametrize("before_edit, after_edit", [
    # an edit after the error, where parsing the error fails at the start of its statement after reusing results from
    #  before the edit, rather than where compiling the code on its own finds it
    ("xs = [\n    if not x\n]\n    assert f(2) == 3\n", "xs = [\n    if not x\n]\n    assertf(2) == 3\n"),
    ('a, b, c d, e = (\n)\n    """doc"""\n', 'a, b, c d, e = (\n)\n   """doc"""\n'),
])
def test_incremental_errors_after_edit(incremental_compiles, monkeypatch, before_edit, after_edit):
    messages = check_incremental_errors(monkeypatch, [before_edit, after_edit, before_edit, after_edit])
    assert all(errors and not errors[0].startswith(("parsing failed", "unexpected ")) for errors in messages), messages


def check_incremental_compiles(monkeypatch, texts):
    """Check that compiling each of texts in turn with incremental parsing, which reuses the failures of parsing the
    ones before it, gives the same compiled code, warnings, and errors as compiling it on its own without."""
    from coconut.lsp import compiler

    def compiled_and_diagnostics(text):
        result = compile_coconut(text)
        return result["compiled"], [
            (diag["message"], diag["range"], diag["severity"])
            for diag in result["diagnostics"]
            if diag.get("source") == "coconut"
        ]
    with monkeypatch.context() as patch:
        patch.setattr(compiler, "USE_INCREMENTAL", False)
        expected = [compiled_and_diagnostics(text) for text in texts]
    for text, expected_results in zip(texts, expected):
        assert compiled_and_diagnostics(text) == expected_results, text
    return expected


def test_incremental_warnings_after_edit(incremental_compiles, monkeypatch):
    # the statements in a block are handled (showing their warnings) as they're parsed, before a syntax error further
    #  down makes parsing the block fail, so reusing that failure from before an edit mustn't skip their warnings
    code = "if True:\n    class A(object):\n        pass\n    x = ,1\n"
    results = check_incremental_compiles(monkeypatch, [code, "y = 1\n" + code, code])
    assert all(any("inheriting from object" in message for message, _, _ in diagnostics) for _, diagnostics in results), results


def test_incremental_undefined_names(incremental_compiles):
    # whether an undefined name is reported depends on the names that parses that failed would have bound on the same line (here,
    #  the parameter that '(x)' could have been), so compiling the same code again, as finding the rest of the errors of --strict
    #  does, mustn't reuse the failures of those
    from coconut.api import use_incremental_parsing
    from coconut.compiler import Compiler
    from coconut.exceptions import CoconutStyleError

    def strict_errors(text):
        with pytest.raises(CoconutStyleError) as exc_info:
            Compiler(strict=True).parse_file(text, use_cache=False)
        return [str(err) for err in (exc_info.value,) + tuple(exc_info.value.other_errors)]
    texts = [code + rest for rest in ("", "y = lambda: 1\n") for code in (
        "assert [early match for ((def => (x) x + early) -> early) in [1, 2]]\n",
        "f = (n) => (\n    n\n    |> => g(k None if k == 0 else (str((k - 1) % 26), (k - 1) // 26))\n)\n",
    )]
    assert use_incremental_parsing()
    found = [strict_errors(text) for text in texts + texts]
    use_incremental_parsing(False)
    expected = [strict_errors(text) for text in texts]
    assert all("undefined name" in "".join(errors) for errors in expected), expected
    assert found == expected + expected


def test_incremental_where_without_block(incremental_compiles, monkeypatch):
    messages = check_incremental_errors(monkeypatch, [
        "def f(x) = match x:\n    case 1 = 2\nwhere:\ny = 2\n",
        "def f(x) = match x:\n    case 1 = 2\nwhere:  # comment\n\ny = 2\n",
    ])
    assert messages == [["expected an indented block after 'where:'"]] * 2, messages


def test_incremental_disabled_operators_after_edit(incremental_compiles, monkeypatch):
    # what fails since :: or a backtick call can't be used directly in a slice or an operator section mustn't be reused after an
    #  edit that puts the same code inside of brackets, or the other way around, where the slice starts in the same place
    before = "xs = x = y = [[1, 2], [3]]\nf = pow\n"
    texts = [before + code + "\n" for code in (
        "[x[1::2]]",
        "xs[[1::2]]",
        "xs[[y::y]:1]",
        "[x[y::1]]",
        "xs[(y::y):1]",
        "((. + (2 `f` 3)))",
        "(. + ((2 `f` 3)))",
        "(x `f` .)",
        "((x `f` 2) + .)",
    )]
    results = check_incremental_compiles(monkeypatch, texts + texts[::-1] + texts[::2])
    assert all(compiled and not any(message.startswith(("parsing failed", "unexpected ")) for message, _, _ in diagnostics) for compiled, diagnostics in results), results


def test_incremental_inner_parse_warnings(incremental_compiles, monkeypatch):
    # the expressions of an f-string are parsed on their own, and the warnings made while compiling them span what
    #  they're about (as far as parsing it got) both with incremental parsing, whose cache is kept, and without
    code = 'x = f"{f"infinite"}"\n'
    results = check_incremental_compiles(monkeypatch, [code, "y = 1\n" + code])
    assert all(
        any("f-string with no expressions" in message and rng == {"start": {"line": line, "character": 7}, "end": {"line": line, "character": 18}} for message, rng, _ in diagnostics)
        for line, (_, diagnostics) in enumerate(results)
    ), results


def test_incremental_skipped_failures(incremental_compiles, monkeypatch):
    # what's compiled mustn't depend on what was done in the attempts at parsing that incremental parsing skips by
    #  reusing their failures (see test_cache_skipped_failures in main_test.py)
    code = (
        "data TestPair(x, y)\n"
        + "test_pairs = [TestPair(1, 2), TestPair(3, 4)]\n\n"
        + "def count_down(n, acc=[]):\n"
        + "    if not n:\n"
        + "        return acc\n"
        + "    acc.append(n)\n"
        + "    return count_down(n - 1)\n\n"
        + "class Counter:\n"
        + "    def count_down(n, acc=count_down(0)):\n"
        + "        if not n:\n"
        + "            return acc\n"
        + "        acc.append(n)\n"
        + "        return count_down(n - 1)\n\n"
        + "def firsts() = [(def => fst)() for TestPair(fst, snd) in test_pairs]\n\n"
        + "nested = list((def => (def => x)())() for x in range(2))\n"
        # (a type expression in a lambda, which is parsed more than once, takes the lambda's variables that it uses as arguments)
        + "type_of = (self, typ) => (type typ, [type (typ, str) -> int for _ in range(2)])\n"
    )
    edited = code.replace("\nclass Counter:\n", "\nedited = True\n\nclass Counter:\n")
    results = check_incremental_compiles(monkeypatch, [code, code, edited, code])
    assert all(compiled is not None for compiled, _ in results), results


def test_incremental_reuse_after_parse_error(incremental_compiles, monkeypatch):
    # finding the possible causes of a parse error parses in a cache of its own, which shouldn't keep later compiles
    #  from reusing the results of earlier ones
    from coconut.api import use_incremental_parsing
    from coconut._pyparsing import ParserElement
    from coconut.terminal import logger
    monkeypatch.setattr(logger, "verbose", False)  # (which resets the cache's stats after each parse)
    code = "".join(
        "def f{n}(x, y=[{n}]):\n    return (x, y) |> map$(str) |> list\n\nassert f{n}(1) == ['1', '[{n}]']\n".format(n=n)
        for n in range(20)
    )

    def parses_in(code):
        misses = ParserElement.packrat_cache_stats[1]
        compile_coconut(code)
        return ParserElement.packrat_cache_stats[1] - misses

    compile_coconut(code)
    errors = error_diagnostics(code + "x = 1 = 2\n")
    assert errors and errors[0][0].startswith("expected '==' instead of '='"), errors
    parses_reusing = parses_in(code + "y = 1\n")
    use_incremental_parsing(False)  # (which empties the cache)
    use_incremental_parsing()
    parses_without_reusing = parses_in(code + "y = 2\n")
    assert parses_reusing * 2 < parses_without_reusing


def test_repair_source():
    assert repair_source("x = 1\ny = (\nz = 2", 1) == "x = 1\npass\nz = 2"
    assert repair_source("def f(x) =\n    x +\n", 0) == "if True:\n    x +\n"
    repaired = repair_source("a = 1\ndef g():\n    b = (\n    return 1\n", 2)
    assert compile_coconut(repaired)["compiled"] is not None


def test_docs():
    assert docs.lookup("fmap")["url"].endswith("#fmap")
    assert docs.operator_at("x |> f", 3)[0] == "|>"
    assert docs.operator_at("f ..> g", 2)[0] == "..>"
    assert docs.operator_at("a + b", 2) is None
    # $ before [ is iterator slicing, not partial application
    assert docs.operator_at("it$[0]", 2)[0] == "$["
    assert docs.operator_at("it$[0]", 3)[0] == "$["
    assert docs.lookup(docs.operator_at("it$[:5]", 2)[0])["title"] == "Iterator Slicing"
    assert docs.operator_at("f$(x)", 1)[0] == "$"
    assert docs.keyword_entry("match def f(x) = x", 0, 5) == "match def"
    assert docs.keyword_entry("y = match x:", 4, 9) == "match expression"
    assert docs.keyword_entry("y: List[int] = match x:", 15, 20) == "match expression"
    assert docs.keyword_entry("    return match x:", 11, 16) == "match expression"
    assert docs.keyword_entry("def f(x) = match x:", 11, 16) == "match expression"
    assert docs.keyword_entry("match x:", 0, 5) == "match"
    assert docs.keyword_entry("    case [a] if a == 1 = a", 4, 8) == "match expression"
    assert docs.keyword_entry("    case Point(x=1, s='a=b') =  # comment", 4, 8) == "match expression"
    assert docs.keyword_entry("    case [a] if a == 1:", 4, 8) == "case"
    assert docs.keyword_entry('    case Point(x=1, s="a=b"):  # =', 4, 8) == "case"
    assert docs.keyword_entry("    case(0) = 1", 4, 8) == "case"
    # (strings on the line are skipped in linear time, even ones full of backslashes, and an escaped quote doesn't
    #  end a string)
    assert docs.keyword_entry('    case "' + "\\a" * 200 + ' = 1', 4, 8) == "match expression"
    assert docs.keyword_entry('    case "' + "\\a" * 200 + '" = 1', 4, 8) == "match expression"
    assert docs.keyword_entry('    case "a\\" = 1":', 4, 8) == "case"
    assert docs.keyword_entry("y == match(x)", 5, 10) is None
    assert docs.keyword_entry("data = 5", 0, 4) is None
    assert docs.keyword_entry("data Point(x, y)", 0, 4) == "data"
    assert docs.keyword_entry("union Shape:", 0, 5) == "union"
    assert docs.keyword_entry("    with:  # shared", 4, 8) == "union"
    assert docs.keyword_entry("union = {1} | {2}", 0, 5) is None
    for type_expr in ("type int?", "type (int; str)", "type (int) -> str", "type 'T'", "type None", ":type (+)"):
        type_line = "x = cast(" + type_expr + ", y)"
        assert not any(use.name == "type" for uses in FileScopes(type_line).uses.values() for use in uses), type_line
        assert docs.keyword_entry(type_line, type_line.index("type"), type_line.index("type") + 4) == "type", type_line
    for type_call in ("type(y)", "type (y)", "type [y]", "type if y else z", "type is y", "type, y", "type", "y.type", "y[:type(z)]"):
        type_line = "x = cast(" + type_call + ")"
        assert any(use.name == "type" for uses in FileScopes(type_line).uses.values() for use in uses), type_line
        assert docs.keyword_entry(type_line, type_line.index("type"), type_line.index("type") + 4) is None, type_line
    assert docs.lookup("type")["url"].endswith("#type-expressions")
    # (the name a definition declared final defines, as in 'def final f', is the one after 'final')
    from coconut.lsp.symbols import scan_symbols, KIND_FUNCTION, KIND_CLASS, KIND_STRUCT
    assert [sym[:2] for sym in scan_symbols("def final f(x) = x\nmatch def final g(int(x)) = x\nclass final C: pass\ndata final D(x)\n")] == [
        ("f", KIND_FUNCTION),
        ("g", KIND_FUNCTION),
        ("C", KIND_CLASS),
        ("D", KIND_STRUCT),
    ]
    assert docs.lookup("union")["url"].endswith("#union")
    # (looking up one thing shows everything there is on it, including all of its subsections and examples)
    thread_map_docs = docs.format_results(docs.search("thread_map"))
    assert "Coconut will pick a suitable _max\\_workers_" in thread_map_docs and "\n..." not in thread_map_docs, thread_map_docs
    assert "\nprocess_map(pow$(2), range(100))" in thread_map_docs and "\nthread_map(get_data_for_user" in thread_map_docs, thread_map_docs
    assert "\n##### Syntax Specification\n" in docs.format_results(docs.search("match"))
    # (but searching for something shows only the start of each thing that mentions it, starting with what mentions it the most)
    assert sorted(key for key, _ in docs.search("max_workers")) == ["collectby", "process_map", "starmap"]
    max_workers_docs = docs.format_results(docs.search("max_workers"))
    assert '\n\n... (look up "process_map" to see the rest)\n' in max_workers_docs, max_workers_docs
    assert sorted(key for key, _ in docs.search("tail recursion")[:2]) == ["recursive", "tco"]
    # (including for what isn't a built-in, keyword, or operator)
    for query, title in (
        ("update section", "Update Sections"),
        ("array literal", "Multidimensional Array Literal/Concatenation Syntax"),
        (";;", "Multidimensional Array Literal/Concatenation Syntax"),
        ("Implicit Lambdas", "Implicit Lambdas"),
        ("d-strings", "Dedented Strings"),
        ("dedent", "Dedented Strings"),
        ('df"', "Dedented Strings"),
    ):
        assert [entry["title"] for _, entry in docs.search(query)] == [title], query
    # (and editors show even less)
    hover_docs = docs.format_entry(docs.lookup("match"), max_chars=600)
    assert "\n\n...\n\nExample:\n" in hover_docs and hover_docs.endswith("\n3 |> factorial |> print\n\n...\n```\n\n[Coconut documentation](" + docs.lookup("match")["url"] + ")"), hover_docs
    long_entry = {"title": "t", "url": "u", "description": "a\n\n##### b\n\n" + "c" * 20}
    assert docs.format_entry(long_entry, max_chars=20) == "**Coconut: t**\n\na\n\n...\n\n[Coconut documentation](u)"


def test_uris():
    path = os.path.abspath("some dir/file.coco")
    assert uri_to_path(path_to_uri(path)) == path
    assert uri_to_path("untitled:Untitled-1") is None


def test_works_without_jedi(monkeypatch):
    from coconut.lsp import intel
    monkeypatch.setattr(intel, "jedi", None)
    src = "x = [1] |> fmap$(y => y)\n"
    doc = CompiledDocument(src, compile_coconut(src)["compiled"])
    analyzer = intel.Analyzer("/tmp/nojedi.coco", src + "fm", doc)
    hover = analyzer.hover(0, src.index("fmap") + 1)
    assert hover and "fmap" in hover[0]
    assert "[Coconut documentation](" in hover[0], hover
    labels = [i["label"] for i in analyzer.completions(1, 2)]
    assert "fmap" in labels
    assert analyzer.definitions(0, 0) == [] or analyzer.definitions(0, 0)
    assert analyzer.signature_help(0, 5) is None


def test_claude_code_plugin():
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    marketplace_path = os.path.join(repo, ".claude-plugin", "marketplace.json")
    if not os.path.exists(marketplace_path):
        pytest.skip("not running from a source checkout")
    with open(marketplace_path) as f:
        marketplace = json.load(f)
    entry = marketplace["plugins"][0]
    plugin_dir = os.path.join(repo, entry["source"])
    with open(os.path.join(plugin_dir, ".claude-plugin", "plugin.json")) as f:
        plugin = json.load(f)
    assert plugin["name"] == entry["name"]
    # the plugin runs the language server and the MCP server that this package provides
    with open(os.path.join(plugin_dir, ".lsp.json")) as f:
        lsp = json.load(f)
    assert [lsp["coconut"]["command"]] + lsp["coconut"]["args"] == ["coconut", "--lsp", "--strict"]
    assert lsp["coconut"]["extensionToLanguage"][".coco"] == "coconut"
    assert lsp["coconut"]["initializationOptions"] == {"pyright": "auto"}
    # (Claude Code skips the whole file if a server has any other keys)
    assert set(lsp["coconut"]) <= {
        "command", "extensionToLanguage", "args", "transport", "env", "initializationOptions", "settings",
        "workspaceFolder", "startupTimeout", "shutdownTimeout", "requestTimeout", "restartOnCrash", "maxRestarts", "diagnostics",
    }, lsp
    # both go through the same 'coconut' entry point, so they run in the same environment
    mcp = plugin["mcpServers"]["coconut"]
    assert [mcp["command"]] + mcp["args"] == ["coconut", "--mcp"]
    # the skill defers to the maintained AI guide rather than duplicating it
    with open(os.path.join(plugin_dir, "skills", "coconut", "SKILL.md")) as f:
        skill = f.read()
    assert "coconut --ai-docs" in skill


def test_worker_env_never_shadows_stdlib(monkeypatch):
    from coconut.lsp import worker
    package_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(worker.__file__))))
    # installed in a site directory: PYTHONPATH must be left alone (it would come before the stdlib)
    monkeypatch.setattr(worker, "_site_dirs", lambda: {os.path.normcase(os.path.abspath(package_parent))})
    env = worker.worker_env({"PYTHONPATH": "/existing"})
    assert env["PYTHONPATH"] == "/existing"
    # e.g. a source checkout: the worker needs to find this copy of Coconut
    monkeypatch.setattr(worker, "_site_dirs", lambda: set())
    env = worker.worker_env({})
    assert env["PYTHONPATH"] == package_parent


# runs coconut_info with the given directories on sys.path in place of any with a real copy of Coconut (run with -S,
#  so that no editable install's import hook finds Coconut anyway)
INSTALL_INFO_SCRIPT = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
from coconut.lsp import compiler
for name in list(sys.modules):
    if name == "coconut" or name.startswith("coconut."):
        del sys.modules[name]
sys.path[:] = sys.argv[2:] + [p for p in sys.path if not os.path.isdir(os.path.join(p or os.curdir, "coconut"))]
info = compiler.coconut_info()
print(json.dumps({"info": info, "message": compiler.coconut_unavailable_message(info), "fatal": compiler.compile_coconut("x = 1")["fatal"]}))
"""


def write_dist_info(site_dir, name, direct_url=None):
    dist_info = os.path.join(site_dir, name.replace("-", "_") + "-9.9.9.dist-info")
    os.makedirs(dist_info)
    with open(os.path.join(dist_info, "METADATA"), "w") as f:
        f.write("Metadata-Version: 2.1\nName: " + name + "\nVersion: 9.9.9\n")
    if direct_url is not None:
        with open(os.path.join(dist_info, "direct_url.json"), "w") as f:
            json.dump(direct_url, f)


def write_broken_coconut(parent):
    os.makedirs(os.path.join(parent, "coconut"))
    with open(os.path.join(parent, "coconut", "__init__.py"), "w") as f:
        f.write("raise ImportError('This version of Coconut requires a newer cPyparsing')\n")
    return os.path.join(parent, "coconut")


def install_command(info):
    from coconut.lsp.compiler import coconut_install_command
    return coconut_install_command(info)


def coconut_info_with(*path):
    from coconut.lsp import compiler
    coconut_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(compiler.__file__))))
    proc = subprocess.run(
        [sys.executable, "-S", "-c", INSTALL_INFO_SCRIPT, coconut_parent] + list(path),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    # (the compile request reports the same problem)
    assert result["fatal"] == result["message"]
    return result["info"], result["message"]


def test_coconut_not_installed(tmp_path):
    # (a directory named coconut without an __init__.py isn't Coconut)
    os.makedirs(str(tmp_path / "coconut"))
    info, message = coconut_info_with(str(tmp_path))
    assert info["coconut_version"] is None and not info["coconut_installed"], info
    assert info["coconut_distribution"] is None
    assert "ModuleNotFoundError" in info["coconut_error"]
    command = install_command(info)
    assert command.endswith(" -m pip install --upgrade coconut"), command
    assert message == "Coconut isn't installed for {exe}; install it with: {cmd}".format(exe=sys.executable, cmd=command)


def test_coconut_fails_to_load(tmp_path):
    location = write_broken_coconut(str(tmp_path))
    info, message = coconut_info_with(str(tmp_path))
    assert info["coconut_version"] is None and info["coconut_installed"], info
    assert os.path.samefile(info["coconut_location"], location)
    assert info["coconut_distribution"] is None and info["coconut_editable"] is None
    assert info["coconut_error"] == "ImportError: This version of Coconut requires a newer cPyparsing"
    # (not installed with pip, e.g. a source checkout: installing it with pip wouldn't change what's imported)
    assert message.startswith("Coconut is installed for " + sys.executable + " (from "), message
    assert message.endswith(" but failed to load (ImportError: This version of Coconut requires a newer cPyparsing)"), message


@pytest.mark.parametrize("dist", ["coconut-develop", "coconut"])
def test_coconut_distribution_fails_to_load(tmp_path, dist):
    write_broken_coconut(str(tmp_path))
    write_dist_info(str(tmp_path), dist)
    info, message = coconut_info_with(str(tmp_path))
    assert info["coconut_installed"] and info["coconut_distribution"] == dist and info["coconut_editable"] is None, info
    # (installing coconut over coconut-develop would replace it with the latest release)
    command = install_command(info)
    assert command.endswith(" -m pip install --upgrade " + dist), command
    assert message == (
        "Coconut is installed for {exe} ({dist}) but failed to load (ImportError: This version of Coconut requires a newer cPyparsing); "
        "to upgrade it: {cmd}"
    ).format(exe=sys.executable, dist=dist, cmd=command)


def test_coconut_editable_install_fails_to_load(tmp_path):
    site_dir, checkout = str(tmp_path / "site"), str(tmp_path / "checkout")
    write_broken_coconut(checkout)
    write_dist_info(site_dir, "coconut-develop", {"url": path_to_uri(checkout), "dir_info": {"editable": True}})
    info, message = coconut_info_with(site_dir, checkout)
    assert info["coconut_distribution"] == "coconut-develop" and os.path.samefile(info["coconut_editable"], checkout), info
    # (upgrading it would replace the editable install with a copy from PyPI)
    assert "(an editable install of coconut-develop from " + info["coconut_editable"] + ")" in message, message
    command = install_command(info)
    assert command.endswith(" -m pip install -e " + info["coconut_editable"]), command
    assert message.endswith("; to reinstall it: " + command), message


def test_coconut_shadowed_distribution(tmp_path):
    # a copy of Coconut that comes first on sys.path isn't the installed distribution
    site_dir, checkout = str(tmp_path / "site"), str(tmp_path / "checkout")
    write_broken_coconut(checkout)
    write_broken_coconut(site_dir)
    write_dist_info(site_dir, "coconut-develop")
    info, message = coconut_info_with(checkout, site_dir)
    assert info["coconut_installed"] and info["coconut_distribution"] is None, info
    assert install_command(info) is None
    assert "pip install" not in message
    # but the distribution that is imported needn't be the first one on sys.path
    other_site_dir = str(tmp_path / "other_site")
    write_dist_info(other_site_dir, "coconut-develop")
    info, message = coconut_info_with(other_site_dir, site_dir)
    assert info["coconut_distribution"] == "coconut-develop", info
    assert os.path.samefile(info["coconut_location"], os.path.join(site_dir, "coconut"))


def test_server_reports_coconut_failing_to_load(tmp_path):
    # the language server itself loads, but compiling needs cPyparsing, which is too old here
    fake_dir = tmp_path / "old_cpyparsing"
    fake_dir.mkdir()
    (fake_dir / "cPyparsing.py").write_text("__version__ = '2.4.7.0.0.1'\n")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(fake_dir)] + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else [])))
    env.pop("COCONUT_PURE_PYTHON", None)
    c = LspClient(str(tmp_path), env=env)
    try:
        status = c.wait_notification("coconut/status")
        assert status["coconut_version"] is None and status["coconut_installed"], status
        assert "cPyparsing" in status["coconut_error"]
        assert status["coconut_location"] and "coconut_distribution" in status and "coconut_editable" in status
        uri = c.open(str(tmp_path / "a.coco"), "x = 1\n")
        message = c.wait_notification("window/showMessage")["message"]
        assert message.startswith("Coconut is installed for "), message
        assert " but failed to load (ImportError: " in message and "cPyparsing" in message, message
        # (not that this version of Coconut has no formatter)
        with pytest.raises(LspError) as err:
            c.request("textDocument/formatting", {"textDocument": td(uri), "options": {"tabSize": 4, "insertSpaces": True}}, timeout=120)
        assert "can't format this file: Coconut is installed for " in str(err.value) and " but failed to load (" in str(err.value), str(err.value)
    finally:
        c.close()
    # (editors that say so themselves, going by coconut/status, don't get the message too)
    c = LspClient(str(tmp_path), env=env, init_options={"showsStatus": True})
    try:
        c.open(str(tmp_path / "a.coco"), "x = 1\n")
        methods = []
        while methods.count("coconut/status") < 2:  # (once at the start, and once after what the message would be about)
            methods.append(c.notifications.get(timeout=120)["method"])
        assert "window/showMessage" not in methods, methods
    finally:
        c.close()


def test_coconut_install_command():
    from coconut.lsp.compiler import coconut_install_command
    exe = "/path with spaces/python"
    assert coconut_install_command({"python_executable": exe, "coconut_installed": False}) == '"' + exe + '" -m pip install --upgrade coconut'
    assert coconut_install_command({"python_executable": exe, "coconut_installed": True, "coconut_distribution": "coconut-develop"}, extras="lsp") == '"' + exe + '" -m pip install --upgrade "coconut-develop[lsp]"'
    assert coconut_install_command({"python_executable": exe, "coconut_installed": True, "coconut_distribution": "coconut-develop", "coconut_editable": "/src"}) == '"' + exe + '" -m pip install -e /src'
    assert coconut_install_command({"python_executable": exe, "coconut_installed": True}) is None


def test_cli_info():
    code, out, err = run_cli("info")
    info = json.loads(out)
    assert code == 0 and info["coconut_version"] and info["coconut_installed"], (info, err)
    assert os.path.samefile(info["coconut_location"], os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_hover_docs_up_to_date():
    from coconut.lsp import generate_docs
    if not os.path.exists(generate_docs.DEFAULT_SOURCE):
        pytest.skip("not running from a source checkout")
    with open(generate_docs.DEFAULT_SOURCE, encoding="utf-8") as f:
        expected = json.dumps(generate_docs.generate(f.read()), indent=2, sort_keys=True) + "\n"
    with open(generate_docs.OUT_PATH, encoding="utf-8") as f:
        actual = f.read()
    assert actual == expected, "coconut/lsp/data/docs.json is out of date with DOCS.md; run: python -m coconut.lsp.generate_docs"

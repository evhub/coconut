#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Command-line interface for the Coconut language server, plus one-shot commands
for scripts, CI, and AI agents (run with python -m coconut.lsp).
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import argparse
import io
import json
import os
import sys

from coconut.util import split_lines
from coconut.notebooks import InvalidNotebook, shown_cell
from coconut.lsp.compiler import SEVERITY_ERROR, SEVERITY_INFORMATION, make_range
from coconut.lsp.notebook import Layout, cell_diagnostics, cells_in, combine, compile_cells, notebook_diagnostics, shifted
from coconut.lsp.symbols import COCONUT_EXTENSIONS, NOTEBOOK_EXTENSION, iter_coconut_files
from coconut.lsp.uris import source_encoding


USAGE = """\
examples:
    coconut --lsp                                # run the language server over stdio
    python -m coconut.lsp                        # same
    python -m coconut.lsp check src/ a.coco      # report errors/warnings (exit code 1 on errors)
    python -m coconut.lsp compile a.coco         # print the compiled Python
    python -m coconut.lsp hover a.coco 12 5      # type/doc info at line 12, column 5 (1-based)
    python -m coconut.lsp definition a.coco 12 5
    python -m coconut.lsp definition a.ipynb 2 5 --cell 3    # line 2 of the third cell of a notebook
    python -m coconut.lsp references a.coco 12 5
    python -m coconut.lsp implementations a.coco 12 5
    python -m coconut.lsp symbols a.coco         # outline of a file
    python -m coconut.lsp missing-cases src/     # what case defs and match blocks don't handle, and the cases to add
    python -m coconut.lsp docs "|>"              # Coconut documentation for a built-in/keyword/operator
    python -m coconut.lsp format src/ a.coco     # format files in place (--check: just list what would change)
    coconut --mcp                                # run as an MCP server (for AI agents)

Lines and columns on the command line are 1-based; JSON output (--json) uses 1-based lines and
columns too, so results can be fed straight back into these commands.

The commands that take files also work on the Coconut code in Jupyter notebooks (.ipynb files,
including the ones in directories), where positions are in a cell, as in a.ipynb:cell 3:2:5. Cells
are also 1-based, and all of the notebook's cells count.
"""

# seconds for finding what each name is
INFER_TIME = 30

SEVERITY_NAMES = {1: "error", 2: "warning", 3: "info", 4: "hint"}

NO_COCONUT_MESSAGE = "there's no Coconut code in this notebook, since it doesn't use the Coconut kernel or have any %%coconut cells"


def read_file(path):
    with io.open(path, encoding=source_encoding(path)) as f:
        return f.read()


def read_notebook(path):
    """The Layout of the cells of a notebook that have code in them, which has no cells if none of that is Coconut."""
    with io.open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        return Layout(cells_in(text))
    except InvalidNotebook as err:
        raise InvalidNotebook(os.path.basename(path) + " isn't a notebook, since " + str(err))


def collect_files(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            files.extend(sorted(iter_coconut_files(path, max_files=100000, exts=COCONUT_EXTENSIONS + (NOTEBOOK_EXTENSION,))))
        else:
            files.append(path)
    return files


def collect_coconut_files(paths):
    """Get the same files as collect_files, without the notebooks in directories that don't have any Coconut in them."""
    files = []
    for path in collect_files(paths):
        if path.endswith(NOTEBOOK_EXTENSION) and path not in paths:
            try:
                if not read_notebook(path).cells:
                    continue
            except (OSError, ValueError):
                # (reading it again says what's wrong)
                pass
        files.append(path)
    return files


def format_files(paths, check=False):
    """Format the Coconut files and notebooks in paths in place (or, if check, only work out which would change).

    Returns a list of (path, status, info), where status is "formatted", "unchanged", or "error", and info is
    the formatter's warnings, or the error message."""
    from coconut.lsp.compiler import format_document, format_notebook_document
    results = []
    for path in collect_files(paths):
        is_notebook = path.endswith(NOTEBOOK_EXTENSION)
        encoding = "utf-8" if is_notebook else source_encoding(path)
        with io.open(path, encoding=encoding, newline="") as f:
            text = f.read()
        result = (format_notebook_document if is_notebook else format_document)(text, path)
        if "error" in result:
            results.append((path, "error", result["error"]))
        elif result["formatted"] == text:
            results.append((path, "unchanged", result["warnings"]))
        else:
            if not check:
                with io.open(path, "w", encoding=encoding, newline="") as f:
                    f.write(result["formatted"])
            results.append((path, "formatted", result["warnings"]))
    return results


class Engine(object):
    """Compiles and analyzes files in-process (shared by the CLI and the MCP server)."""

    def __init__(self, settings=None, roots=None):
        from coconut.lsp.worker import InProcessCompiler
        self.settings = settings or {}
        self.compiler = InProcessCompiler()
        self.roots = roots or [os.getcwd()]
        self.cache = {}
        self.pyright_servers = None  # the PyrightServers to check files with, if there are enough of them for it to be worth starting any
        self.notebooks = {}  # the path that the code in a notebook is analyzed as -> (the notebook's path, the Layout of its cells)
        from coconut.lsp.intel import coconut_source_for
        from coconut.lsp.overlay import Overlay
        from coconut.lsp.resolve import Files
        # (what isn't found in time is left out, which e.g. a check for missing cases in CI shouldn't do just because the computer is busy)
        self.files = Files(coconut_source_for, infer_time=INFER_TIME)
        self.overlay = Overlay(
            lambda text: self.compiler.call("compile", {"code": text, "settings": dict(self.settings, lint=False)}).get("compiled"),
            get_settings=lambda: self.settings,
        )

    def read(self, path, text=None):
        """Get (the path to analyze the code in a file as, the code, the Layout of its cells if it's a notebook or else None)."""
        path = os.path.abspath(path)
        if text is not None or not path.endswith(NOTEBOOK_EXTENSION):
            return path, read_file(path) if text is None else text, None
        layout = read_notebook(path)
        # (since what's in the file at the notebook's own path isn't Coconut code)
        code_path = path + COCONUT_EXTENSIONS[0]
        self.notebooks[code_path] = path, layout
        return code_path, combine([cell.lines for cell in layout.cells]), layout

    def place(self, path, line):
        """Get (path, cell counting from 1 if it's a notebook or else None, line) for a (0-based) line of the code that was read from a file."""
        if path not in self.notebooks:
            return path, None, line
        path, layout = self.notebooks[path]
        i = layout.find(line) or 0
        return path, layout.cells[i].number, line - layout.firsts[i]

    def compile(self, path, text=None):
        """Get (the result of compiling a file, the CompiledDocument for as much of it as compiles). For a notebook, all of its cells are
        compiled together, and the result also has the errors that compile_cells found."""
        path, text, layout = self.read(path, text)
        if layout is not None and not layout.cells:
            raise RuntimeError(NO_COCONUT_MESSAGE)
        return self.compile_code(path, text, layout)

    def compile_code(self, path, text, layout):
        from coconut.lsp.sourcemap import CompiledDocument
        from coconut.lsp.compiler import first_error_line, project_settings, repair_source
        if layout is not None:
            # (as in the Coconut kernel, the project's configuration doesn't apply)
            settings, config_diagnostics = self.settings, []
        else:
            # only explicitly passed options are in self.settings, so they all take precedence
            settings, config_diagnostics = project_settings(self.settings, path, set(self.settings))
        key = (path, text, json.dumps(settings, sort_keys=True))
        for other in [other for other in self.cache if other[0] == path and other[1] != text]:
            # (the file has been changed since)
            del self.cache[other]
        if key not in self.cache and layout is not None:
            result, good_text, errors = compile_cells(layout, lambda code: self.compiler.call("compile", {"code": code, "settings": dict(settings, other_errors=False)}))
            good = CompiledDocument(good_text, result["compiled"]) if result.get("compiled") is not None else None
            result = dict(
                result, errors=errors, diagnostics=in_cells(layout, notebook_diagnostics(layout, result, errors)),
                compiled=result.get("compiled") if not errors else None,
            )
            self.cache[key] = (result, good)
        elif key not in self.cache:
            result = self.compiler.call("compile", {"code": text, "settings": settings})
            if config_diagnostics:
                result = dict(result, diagnostics=config_diagnostics + result.get("diagnostics", []))
            good = CompiledDocument(text, result["compiled"]) if result.get("compiled") is not None else None
            repaired, diags = text, result.get("diagnostics", [])
            for _ in range(3):
                if good is not None or result.get("fatal"):
                    break
                line = first_error_line(diags)
                repaired = repair_source(repaired, line) if line is not None else None
                if repaired is None:
                    break
                attempt = self.compiler.call("compile", {"code": repaired, "settings": dict(settings, lint=False, other_errors=False)})
                diags = attempt.get("diagnostics", [])
                if attempt.get("compiled") is not None:
                    good = CompiledDocument(repaired, attempt["compiled"])
            self.cache[key] = (result, good)
        return self.cache[key]

    def analyzer(self, path, text=None, wait=True):
        """An Analyzer for a file, compiling it first (or only once it needs the compiled code, if not wait)."""
        from coconut.lsp.intel import Analyzer, jedi_available
        path, text, layout = self.read(path, text)

        def compiled():
            _, good = self.compile_code(path, text, layout)
            if jedi_available():
                try:
                    self.overlay.prepare(path, text, self.roots)
                except Exception:
                    pass
            return good

        good = compiled() if wait else None
        return Analyzer(path, text, good, self.roots, self.overlay, files=self.files, wait_for_compile=compiled)

    def check(self, path, text=None):
        """Get the diagnostics for a file. For a notebook, the ones that are in a cell say which with "cell"."""
        try:
            path, text, layout = self.read(path, text)
        except InvalidNotebook as err:
            return [file_diagnostic(str(err))]
        if layout is not None and not layout.cells:
            return [file_diagnostic(NO_COCONUT_MESSAGE, SEVERITY_INFORMATION)]
        result, good = self.compile_code(path, text, layout)
        if result.get("fatal"):
            raise RuntimeError(result["fatal"])
        diagnostics = list(result.get("diagnostics", []))
        # (what's wrong with one cell of a notebook doesn't keep the others from being checked)
        if good is not None and (result.get("compiled") is not None or layout is not None):
            from coconut.lsp.typecheck import CheckerFailed, checker_setting, pyright_available, run_pyright, mypy_available, run_mypy
            for checker, available, run in (("pyright", pyright_available, run_pyright), ("mypy", mypy_available, run_mypy)):
                if not checker_setting(self.settings, checker, available):
                    continue
                kwargs = {"servers": self.pyright_servers} if checker == "pyright" else {}
                try:
                    found = run(path, good.source, good.compiled, self.overlay, self.roots, **kwargs)
                except CheckerFailed as err:
                    diagnostics.append(file_diagnostic(str(err)))
                    continue
                diagnostics += found if layout is None else in_cells(layout, cell_diagnostics(layout, found, result["errors"]))
        return sorted(diagnostics, key=lambda d: (d.get("cell", 0), d["range"]["start"]["line"], d["range"]["start"]["character"]))


def in_cells(layout, diagnostics):
    """Diagnostics for what the cells of a notebook are put together into as ones in those cells, whose numbers are their "cell"."""
    found = []
    for diag in diagnostics:
        i = layout.find(diag["range"]["start"]["line"]) or 0
        found.append(dict(shifted(diag, -layout.firsts[i]), cell=layout.cells[i].number))
    return found


def file_diagnostic(message, severity=SEVERITY_ERROR):
    """A diagnostic about all of a file."""
    return {"range": make_range(0, 0, 0, 0), "severity": severity, "message": message}


def format_place(path, cell, line, column):
    """Write a position in a file, or in a cell of a notebook in the same way as Ruff does (counting everything from 1)."""
    return "{p}:{l}:{c}".format(p=path if cell is None else shown_cell(path, cell - 1), l=line, c=column)


def place_to_json(path, cell, line):
    """The start of the JSON for something on a line (counting from 1) of a file, or of a cell of a notebook."""
    result = {"file": path}
    if cell is not None:
        result["cell"] = cell
    result["line"] = line
    return result


def diag_to_json(path, diag):
    start, end = diag["range"]["start"], diag["range"]["end"]
    result = place_to_json(path, diag.get("cell"), start["line"] + 1)
    result.update({
        "column": start["character"] + 1,
        "end_line": end["line"] + 1,
        "end_column": end["character"] + 1,
        "severity": SEVERITY_NAMES.get(diag.get("severity"), "error"),
        "source": diag.get("source", "coconut"),
        "code": diag.get("code"),
        "message": diag.get("message", ""),
    })
    # (the replacement that the compiler suggests)
    fix = (diag.get("data") or {}).get("fix")
    if fix:
        fix_start, fix_end = fix["range"]["start"], fix["range"]["end"]
        result["fix"] = {
            "line": fix_start["line"] + 1,
            "column": fix_start["character"] + 1,
            "end_line": fix_end["line"] + 1,
            "end_column": fix_end["character"] + 1,
            "replacement": fix["newText"],
        }
    return result


def find_missing_cases(engine, paths):
    """Get the match blocks and case defs in some files or directories that don't handle everything they could be given, as dicts with
    1-based positions."""
    for path in collect_coconut_files(paths):
        analyzer = engine.analyzer(path, wait=False)
        layout = engine.notebooks[analyzer.path][1] if analyzer.path in engine.notebooks else None
        if layout is None:
            missing = analyzer.missing_cases()
        else:
            missing = [
                found for i, cell in enumerate(layout.cells) if cell.start is not None
                for found in analyzer.missing_cases(layout.firsts[i], layout.last(i), (layout.firsts[i] + cell.start, layout.last(i)))
            ]
        for title, lines, edits in missing:
            line = min(first for first, _ in lines)
            text = analyzer.text.split("\n")[line]
            edits = [{"range": make_range(*edit[:4]), "newText": edit[4]} for edit in edits]
            if layout is not None:
                edits = [edit for cell_edits in (layout.edits(edits) or {}).values() for edit in cell_edits]
            _, cell, line = engine.place(analyzer.path, line)
            found = place_to_json(path, cell, line + 1)
            found.update({
                "column": len(text) - len(text.lstrip()) + 1,
                "message": title.replace("Add the ", "", 1),
                "edits": [
                    {"line": edit["range"]["start"]["line"] + 1, "column": edit["range"]["start"]["character"] + 1, "text": edit["newText"]}
                    for edit in edits
                ],
            })
            yield found


def format_missing_cases(found, path):
    """Describe a result of find_missing_cases, given what to call the file."""
    edits, imports = [], []
    for edit in found["edits"]:
        if edit["column"] == 1:
            edits.append("(to add before line {line})\n{text}".format(**edit))
        elif edit["text"].startswith("\n"):
            edits.append("(to add at the end of line {line}){text}\n".format(**edit))
        else:
            # (with commas and spaces for where it goes between the names that are already there)
            imports.append("(where {name} has to be added to the import on line {line})\n".format(name=edit["text"].strip(", \t\n"), line=edit["line"]))
    return format_place(path, found.get("cell"), found["line"], found["column"]) + ": {message} ".format(**found) + "".join(edits + imports)


def loc_to_json(engine, loc):
    path, line, start, end = loc
    result = place_to_json(*engine.place(path, line))
    result["line"] += 1
    result.update({"column": start + 1, "end_column": end + 1})
    return result


def format_loc(engine, loc):
    path, line, start, end = loc
    try:
        text = split_lines(engine.files.text(path))[line].strip()
    except Exception:
        text = ""
    path, cell, line = engine.place(path, line)
    return format_place(path, cell, line + 1, start + 1) + (": " + text if text else "")


def position_in_code(engine, analyzer, line, col, cell=None):
    """Get the 0-based (line, column) in the code that an Analyzer is for of a 1-based position in the file (or a cell of the notebook)."""
    if analyzer.path not in engine.notebooks:
        if cell is not None:
            raise RuntimeError("only notebooks have cells (" + analyzer.path + ")")
        return line - 1, col - 1
    path, layout = engine.notebooks[analyzer.path]
    if cell is None:
        raise RuntimeError("positions in a notebook need the number of the cell that they're in, counting from 1 (" + path + ")")
    i = next((i for i, other in enumerate(layout.cells) if other.number == cell and other.start is not None), None)
    if i is None:
        raise RuntimeError("no Coconut code in that cell (" + shown_cell(path, cell - 1) + ")")
    if not 1 <= line <= len(layout.cells[i].lines):
        raise RuntimeError("no such line in that cell (" + format_place(path, cell, line, col) + ")")
    if layout.cells[i].is_masked(line - 1, col - 1):
        raise RuntimeError("what's there isn't Coconut code (" + format_place(path, cell, line, col) + ")")
    return layout.firsts[i] + line - 1, col - 1


def get_symbols(engine, analyzer):
    """Get what a file defines, as dicts with 1-based positions."""
    from coconut.lsp.symbols import document_symbols, flatten_symbols
    layout = engine.notebooks[analyzer.path][1] if analyzer.path in engine.notebooks else None
    rows = []
    for sym, container in flatten_symbols(document_symbols(analyzer.good, cell_of=layout.find if layout is not None else None)):
        start = sym["selectionRange"]["start"]
        _, cell, line = engine.place(analyzer.path, start["line"])
        row = {"name": sym["name"], "kind": SYMBOL_KIND_NAMES.get(sym["kind"], str(sym["kind"]))}
        if cell is not None:
            row["cell"] = cell
        row.update({"line": line + 1, "column": start["character"] + 1, "container": container, "detail": sym.get("detail") or None})
        rows.append(row)
    return rows


def format_symbol(row):
    """Describe a result of get_symbols."""
    cell = "cell {cell}:".format(**row) if "cell" in row else ""
    container = " (in " + row["container"] + ")" if row["container"] else ""
    return cell + "{line}:{column}: {kind} {name}".format(**row) + container


def make_parser():
    parser = argparse.ArgumentParser(
        prog="python -m coconut.lsp",
        description="Coconut language server and code-intelligence CLI.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=USAGE,
    )
    parser.add_argument("--version", action="version", version="Coconut language server " + VERSION_STR)
    sub = parser.add_subparsers(dest="command")

    def common(p, json_flag=True):
        p.add_argument("--target", default=None, help="Python version to target (default: sys)")
        p.add_argument("--strict", action="store_true", help="enable Coconut's --strict style checks")
        p.add_argument("--pure", action="store_true", help="enable Coconut's --pure functional-purity checks")
        p.add_argument("--no-lint", action="store_true", help="don't run pyflakes on the compiled code")
        if json_flag == "check":
            p.add_argument("--pyright", action="store_true", help="also type-check the compiled code with Pyright")
            p.add_argument("--mypy", action="store_true", help="also type-check the compiled code with mypy")
        if json_flag:
            p.add_argument("--json", action="store_true", help="output JSON")

    sub.add_parser("serve", help="run the language server over stdio (the default)")
    p = sub.add_parser("check", help="report compiler errors/warnings and lint results")
    p.add_argument("paths", nargs="+", help="Coconut files, notebooks, or directories")
    p.add_argument("--warnings-as-errors", "-W", action="store_true", help="exit with code 1 on warnings too")
    common(p, json_flag="check")
    p = sub.add_parser("compile", help="print the compiled Python for a file")
    p.add_argument("file")
    p.add_argument("--no-line-comments", action="store_true", help="strip the '#N (line in Coconut source)' comments")
    common(p, json_flag=False)
    for name, help_text in (
        ("hover", "show type/documentation information at a position"),
        ("definition", "find where the symbol at a position is defined"),
        ("references", "find references to the symbol at a position (in the Coconut and Python files under the current directory)"),
        ("implementations", "find the classes that inherit from the class at a position, or the methods that override the one at it"),
        ("complete", "list completions at a position"),
        ("signature", "show the signature of the call at a position"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("file")
        p.add_argument("line", type=int, help="1-based line")
        p.add_argument("column", type=int, help="1-based column")
        p.add_argument("--cell", type=int, default=None, help="for a notebook, which of its cells the line is in (1-based, counting all of its cells)")
        common(p)
    p = sub.add_parser("symbols", help="list the symbols defined in a file")
    p.add_argument("file")
    common(p)
    p = sub.add_parser("missing-cases", help="list the case defs and match blocks that don't handle everything that they could be given, with the cases to add")
    p.add_argument("paths", nargs="+", help="Coconut files, notebooks, or directories")
    p.add_argument("--json", action="store_true", help="output JSON")
    p = sub.add_parser("format", help="format Coconut files in place (only changing layout and deprecated syntax, without changing what the code does)")
    p.add_argument("paths", nargs="+", help="Coconut files, notebooks, or directories")
    p.add_argument("--check", action="store_true", help="don't write anything; list the files that would change, exiting with code 1 if any would")
    p = sub.add_parser("docs", help="look up Coconut documentation for a built-in, keyword, operator, or other feature")
    p.add_argument("query", nargs="?", default=None)
    p.add_argument("--list", action="store_true", help="list all documented names")
    p.add_argument("--json", action="store_true")
    sub.add_parser("mcp", help="run as a Model Context Protocol server over stdio")
    sub.add_parser("info", help="show the Coconut/Python/jedi/pyflakes versions in use")
    return parser


def settings_from(args):
    settings = {}
    if getattr(args, "target", None):
        settings["target"] = args.target
    if getattr(args, "strict", False):
        settings["strict"] = True
    if getattr(args, "pure", False):
        settings["pure"] = True
    if getattr(args, "no_lint", False):
        settings["lint"] = False
    if getattr(args, "pyright", False):
        settings["pyright"] = True
    if getattr(args, "mypy", False):
        settings["mypy"] = True
    return settings


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # flags that LSP clients commonly pass when launching a server over stdio
    argv = [a for a in argv if a not in ("--stdio", "--lsp") and not a.startswith("--clientProcessId")]
    parser = make_parser()
    args = parser.parse_args(argv)
    command = args.command or "serve"

    if command == "serve":
        from coconut.lsp.server import serve_stdio
        return serve_stdio()
    if command == "mcp":
        from coconut.lsp.mcp import serve_mcp
        return serve_mcp()
    # (show what the encoding of our output doesn't have, which is most characters in a pipe on Windows, as Python does in errors)
    if getattr(sys.stdout, "errors", None) in ("strict", "surrogateescape") and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if command == "info":
        from coconut.lsp.compiler import coconut_info, coconut_unavailable_message
        from coconut.lsp.intel import jedi_available
        info = coconut_info()
        info["jedi"] = jedi_available()
        print(json.dumps(info, indent=2))
        if not info.get("coconut_version"):
            print(coconut_unavailable_message(info), file=sys.stderr)
            return 1
        return 0
    if command == "docs":
        return docs_command(args)
    if command == "format":
        return format_command(args)

    engine = Engine(settings_from(args))
    try:
        if command == "check":
            return check_command(engine, args)
        if command == "missing-cases":
            return missing_cases_command(engine, args)
        if command == "compile":
            return compile_command(engine, args)
        return position_command(engine, command, args)
    except (RuntimeError, OSError, UnicodeDecodeError, InvalidNotebook) as err:
        print(str(err), file=sys.stderr)
        return 2


def format_command(args):
    exit_code = 0
    for path, status, info in format_files(args.paths, check=args.check):
        if status == "error":
            print("{p}: error: {m}".format(p=path, m=info), file=sys.stderr)
            exit_code = 1
            continue
        for warning in info:
            print("{p}: warning: {m}".format(p=path, m=warning), file=sys.stderr)
        if status == "formatted":
            print(("would reformat " if args.check else "formatted ") + path)
            if args.check:
                exit_code = 1
    return exit_code


def format_diag(path, diag):
    d = diag_to_json(path, diag)
    return "{p}: {severity}: {message}{c}".format(
        p=format_place(path, d.get("cell"), d["line"], d["column"]), c=" [" + d["code"] + "]" if d["code"] else "", **d
    )


def compile_command(engine, args):
    from coconut.lsp.sourcemap import strip_line_comment
    result, good = engine.compile(args.file)
    if result.get("fatal"):
        print(result["fatal"], file=sys.stderr)
        return 2
    if result.get("compiled") is None:
        for diag in result["diagnostics"]:
            print(format_diag(args.file, diag), file=sys.stderr)
        return 1
    _, _, layout = engine.read(args.file)
    for line, source_line in zip(good.compiled_lines, good.line_map):
        if args.no_line_comments or layout is not None:
            line = strip_line_comment(line)
        # (there are also lines between the cells)
        located = layout.locate(source_line) if layout is not None and source_line is not None else None
        if located is not None and not args.no_line_comments:
            line += "  #{l} (line in cell {c})".format(l=located[1] + 1, c=layout.cells[located[0]].number)
        print(line)
    return 0


def check_command(engine, args):
    files = collect_coconut_files(args.paths)
    if len(files) <= 1:
        return check_files(engine, args, files)
    from coconut.lsp.pyright_server import PyrightServers
    # (which only starts any once there's something to check, and is much faster than starting Pyright for each file)
    engine.pyright_servers = PyrightServers()
    try:
        return check_files(engine, args, files)
    finally:
        engine.pyright_servers.close()


def check_files(engine, args, files):
    """Check the given files, showing what's found in each one as soon as it's been checked, and get the exit code."""
    all_diags = []
    exit_code = 0
    for path in files:
        try:
            diags = engine.check(path)
        except (OSError, UnicodeDecodeError) as err:
            diags = [file_diagnostic("couldn't read file: " + str(err))]
        for diag in diags:
            sev = diag.get("severity", 1)
            if sev == 1 or (args.warnings_as_errors and sev == 2):
                exit_code = 1
            if sev == 4 and not args.json:
                continue  # hints (e.g. unused variables) are editor-only in text mode
            all_diags.append(diag_to_json(path, diag))
            if not args.json:
                print(format_diag(path, diag))
    if args.json:
        print(json.dumps({"files_checked": len(files), "diagnostics": all_diags}, indent=2))
    elif not all_diags:
        print("checked {n} file{s}: no problems found".format(n=len(files), s="" if len(files) == 1 else "s"), file=sys.stderr)
    return exit_code


def missing_cases_command(engine, args):
    results = list(find_missing_cases(engine, args.paths))
    if args.json:
        print(json.dumps(results, indent=2))
        return 0
    for found in results:
        sys.stdout.write(format_missing_cases(found, found["file"]))
    if not results:
        print("(no missing cases found)", file=sys.stderr)
    return 0


def position_command(engine, command, args):
    finders = {
        "definition": lambda line, col: analyzer.definitions(line, col),
        "references": lambda line, col: analyzer.references(line, col, everywhere=True),
        "implementations": lambda line, col: analyzer.implementations(line, col),
    }
    analyzer = engine.analyzer(args.file, wait=command not in finders)
    if command == "symbols":
        rows = get_symbols(engine, analyzer) if analyzer.good is not None else []
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            if analyzer.good is None:
                print("(file doesn't compile; run 'check' for details)", file=sys.stderr)
            for row in rows:
                print(format_symbol(row))
        return 0

    line, col = position_in_code(engine, analyzer, args.line, args.column, args.cell)
    if command == "hover":
        result = analyzer.hover(line, col)
        if args.json:
            print(json.dumps({"markdown": result[0] if result else None}, indent=2))
        else:
            print(result[0] if result else "(no information)")
        return 0 if result else 1
    if command in finders:
        locs = finders[command](line, col)
        if args.json:
            print(json.dumps([loc_to_json(engine, loc) for loc in locs], indent=2))
        else:
            for loc in locs:
                print(format_loc(engine, loc))
            if not locs:
                print("(nothing found)", file=sys.stderr)
        return 0 if locs else 1
    if command == "complete":
        items = analyzer.completions(line, col)
        items.sort(key=lambda i: i.get("sortText", i["label"]))
        if args.json:
            print(json.dumps([{"label": i["label"], "detail": i.get("detail")} for i in items], indent=2))
        else:
            for item in items:
                print(item["label"])
        return 0
    if command == "signature":
        help_ = analyzer.signature_help(line, col)
        if args.json:
            print(json.dumps(help_, indent=2))
        elif help_:
            for sig in help_["signatures"]:
                print(sig["label"])
        else:
            print("(no signature)", file=sys.stderr)
        return 0 if help_ else 1
    raise RuntimeError("unknown command " + command)


def docs_command(args):
    from coconut.lsp import docs
    if args.list or not args.query:
        names = sorted(docs.all_docs())
        if args.json:
            print(json.dumps(names))
        else:
            print("\n".join(names))
        return 0
    results = docs.search(args.query)
    if args.json:
        print(json.dumps([dict(entry, key=key) for key, entry in results], indent=2))
    elif results:
        print(docs.format_results(results))
    else:
        print("no Coconut documentation found for " + repr(args.query), file=sys.stderr)
    return 0 if results else 1


SYMBOL_KIND_NAMES = {
    2: "module", 5: "class", 6: "method", 7: "property", 12: "function", 13: "variable",
    14: "constant", 23: "data", 25: "operator",
}

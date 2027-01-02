#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Compiling Coconut code and turning compiler errors/warnings into LSP diagnostics.

This module imports Coconut lazily, and is normally run inside a separate worker process
(see worker.py) so that slow compiles never block the language server, and a pathological
compile can be killed without taking the server down.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import functools
import json
import os
import re
import sys
import threading
import traceback

from coconut.util import split_lines
from coconut.lsp.sourcemap import CompiledDocument, word_occurrences
from coconut.lsp.uris import uri_to_path
from coconut.notebooks import InvalidNotebook, format_cell, format_notebook

SEVERITY_ERROR = 1
SEVERITY_WARNING = 2
SEVERITY_INFORMATION = 3
SEVERITY_HINT = 4

TAG_UNNECESSARY = 1
TAG_DEPRECATED = 2

DEFAULT_SETTINGS = {
    "target": "sys",
    "strict": False,
    "pure": False,
    "lint": True,
    "pyright": False,
    "mypy": False,
}

# Incremental parsing reuses parse results across compiles (much faster recompiles after small
# edits), so the long-lived compile worker turns it on, for inputs below Coconut's recommended
# maximum length (it's slower for large inputs).
USE_INCREMENTAL = False

_coconut_lock = threading.Lock()
_current_setup = None


def project_settings(settings, path, explicit=()):
    """Apply the [tool.coconut] configuration in the pyproject.toml that applies to the given file, and add whether it's a
    package's __init__ file, where relative imports that aren't used are exports.

    Settings named in explicit (set on the command line or by the editor) take precedence for
    target, and the project configuration can only turn strict and pure checks on. Returns
    (settings, diagnostics), with a diagnostic if the configuration is invalid."""
    if not path:
        return settings, []
    if os.path.splitext(os.path.basename(path))[0] == "__init__":
        settings = dict(settings, is_init_file=True)
    try:
        from coconut.project_config import find_project_config, project_config_turn_off
        config = find_project_config(path)
    except Exception as err:
        return settings, [{
            "range": make_range(0, 0, 0, 0), "severity": SEVERITY_WARNING, "source": "coconut",
            "message": "ignoring invalid project configuration: " + str(err),
        }]
    if not config:
        return settings, []
    new = dict(settings)
    if "target" in config and "target" not in explicit:
        new["target"] = config["target"]
    for key in ("strict", "pure", "use_mypy_types"):
        if config.get(key) and not new.get(key):
            new[key] = True
            new["how_to_turn_off"] = dict(new.get("how_to_turn_off") or {}, **{key: project_config_turn_off(key)})
    return new, []


# the distributions on PyPI that install the coconut package (coconut-develop is the development version)
COCONUT_DISTRIBUTIONS = ("coconut-develop", "coconut")


def _error_str(err):
    return "{t}: {e}".format(t=type(err).__name__, e=err)


def _is_missing_coconut(err):
    """Whether err is what importing Coconut raises when the coconut package isn't there at all
    (rather than an error raised while importing it)."""
    return isinstance(err, ImportError) and getattr(err, "name", None) == "coconut"


def _same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _editable_location(dist):
    """The source directory of an editable install of the given distribution (if it still exists), else None."""
    try:
        direct_url = json.loads(dist.read_text("direct_url.json") or "null")
    except Exception:
        direct_url = None
    source_dir = None
    if isinstance(direct_url, dict):
        if (direct_url.get("dir_info") or {}).get("editable") and direct_url.get("url", "").startswith("file:"):
            # (uri_to_path rather than url2pathname, which below Python 3.13 doesn't decode a percent-encoded
            #  drive colon on Windows, as in file:///C%3A/...)
            source_dir = uri_to_path(direct_url["url"])
    else:
        # editable installs made with 'setup.py develop' (as older versions of pip did) leave their .egg-info
        #  directory in the source directory instead
        meta_dir = str(getattr(dist, "_path", ""))
        if meta_dir.endswith(".egg-info") and any(os.path.isfile(os.path.join(os.path.dirname(meta_dir), f)) for f in ("setup.py", "pyproject.toml")):
            source_dir = os.path.dirname(meta_dir)
    return source_dir if source_dir and os.path.isdir(source_dir) else None


def _coconut_distribution(location):
    """(name, editable source directory or None) of the installed distribution that provides the coconut package
    imported from location (or any installed one, if location is None), or (None, None) if there isn't one (e.g.
    when Coconut is run from a source checkout)."""
    try:
        from importlib import metadata
    except ImportError:
        return None, None
    found = []
    for name in COCONUT_DISTRIBUTIONS:
        try:
            # (all of them, in sys.path order, since the first one might not be the one that's imported)
            dists = list(metadata.distributions(name=name))
        except Exception:
            dists = []
        for dist in dists:
            try:
                # (some versions of importlib.metadata also match similarly named distributions)
                if re.sub(r"[-_.]+", "-", dist.metadata["Name"] or "").lower() == name:
                    found.append((name, dist, _editable_location(dist)))
            except Exception:
                pass
    for name, dist, editable in found:
        if location is None:
            return name, editable
        try:
            package_dir = os.path.join(editable, "coconut") if editable else str(dist.locate_file("coconut"))
            if _same_path(package_dir, location):
                return name, editable
        except Exception:
            pass
    return None, None


def coconut_install_info(load_error=None):
    """Where Coconut is installed for this interpreter, worked out without importing it (so this works even when
    importing Coconut fails; load_error is the exception importing it raised, if that was tried and failed).

    Returns a dict of coconut_installed (whether the coconut package is there, even if importing it fails),
    coconut_location (the directory it's imported from), coconut_distribution (the installed distribution that
    provides it, "coconut-develop" or "coconut", or None, e.g. when it's run from a source checkout), and
    coconut_editable (the source directory if that's an editable install, else None)."""
    location = None
    if not _is_missing_coconut(load_error):
        try:
            import importlib.util
            spec = importlib.util.find_spec("coconut")
        except Exception:
            spec = None
        # (a directory named coconut without an __init__.py, found as a namespace package, isn't Coconut)
        if spec is not None and spec.origin not in (None, "namespace"):
            location = (spec.submodule_search_locations or [spec.origin])[0]
        elif getattr(sys.modules.get("coconut"), "__file__", None):
            location = os.path.dirname(sys.modules["coconut"].__file__)
    distribution, editable = _coconut_distribution(location)
    return {
        "coconut_installed": location is not None,
        "coconut_location": location,
        "coconut_distribution": distribution,
        "coconut_editable": editable,
    }


def _command_arg(arg):
    """Quotes arg for a command line if it needs it (e.g. for spaces, or for coconut[lsp] in zsh)."""
    return arg if re.match(r"^[\w@%+=:,./\\-]+$", arg) else '"' + arg + '"'


def coconut_install_command(info, extras=None):
    """The command that installs or upgrades Coconut for info's interpreter (info as from coconut_info) without
    replacing a different installation of it, or None if Coconut wasn't installed with pip (e.g. it's run from
    a source checkout).

    Installing coconut where coconut-develop is installed would replace the development version with the
    latest release (they install the same package), and upgrading an editable install would replace it with
    a copy from PyPI, so this upgrades coconut-develop if that's what's installed and reinstalls an editable
    install from its source directory."""
    suffix = "[" + extras + "]" if extras else ""
    if info.get("coconut_editable"):
        args = ["install", "-e", info["coconut_editable"] + suffix]
    elif info.get("coconut_distribution"):
        args = ["install", "--upgrade", info["coconut_distribution"] + suffix]
    elif info.get("coconut_installed"):
        return None
    else:
        args = ["install", "--upgrade", "coconut" + suffix]
    return " ".join(_command_arg(arg) for arg in [info.get("python_executable") or sys.executable, "-m", "pip"] + args)


def coconut_installation(info):
    """Describes the Coconut installation in info (as from coconut_info), e.g. "coconut-develop"."""
    if info.get("coconut_editable"):
        return "an editable install of {d} from {p}".format(d=info.get("coconut_distribution"), p=info["coconut_editable"])
    if info.get("coconut_distribution"):
        return info["coconut_distribution"]
    return "from " + str(info.get("coconut_location"))


def coconut_unavailable_message(info):
    """Explains why Coconut can't be used with info's interpreter (info as from coconut_info, for an interpreter
    where Coconut isn't installed or failed to load) and how to fix it."""
    exe = info.get("python_executable") or sys.executable
    command = coconut_install_command(info)
    if not info.get("coconut_installed"):
        return "Coconut isn't installed for {exe}; install it with: {cmd}".format(exe=exe, cmd=command)
    message = "Coconut is installed for {exe} ({where}) but failed to load ({err})".format(
        exe=exe,
        where=coconut_installation(info),
        err=info.get("coconut_error") or "unknown error",
    )
    if command is not None:
        message += "; to {verb} it: {cmd}".format(verb="reinstall" if info.get("coconut_editable") else "upgrade", cmd=command)
    return message


def _unavailable_error(err):
    """The message for when importing Coconut raised err."""
    return coconut_unavailable_message(dict(coconut_install_info(err), python_executable=sys.executable, coconut_error=_error_str(err)))


def coconut_info():
    """Information about the Coconut installation available to this interpreter."""
    info = {
        "python_version": ".".join(str(v) for v in sys.version_info[:3]),
        "python_executable": sys.executable,
    }
    load_error = None
    try:
        from coconut.api import version
        info["coconut_version"] = version("num")
    except Exception as err:
        load_error = err
        info["coconut_version"] = None
        info["coconut_error"] = _error_str(err)
    info.update(coconut_install_info(load_error))
    try:
        import pyflakes.checker  # noqa
        import pyflakes
        info["pyflakes_version"] = getattr(pyflakes, "__version__", "unknown")
    except Exception:
        info["pyflakes_version"] = None
    return info


def _set_incremental(code):
    from coconut.api import use_incremental_parsing
    from coconut.constants import disable_incremental_for_len
    try:
        use_incremental_parsing(USE_INCREMENTAL and len(code) < disable_incremental_for_len)
    except Exception:
        traceback.print_exc(file=sys.stderr)


def compile_options(settings):
    """Get (target, strict, pure, use_mypy_types), which are all that compiled code depends on the settings for."""
    # compile types in a form MyPy can check when type checking with MyPy
    #  (no_infer_variance is the deprecated name of use_mypy_types)
    return (str(settings.get("target") or "sys"), bool(settings.get("strict")), bool(settings.get("pure")), bool(settings.get("mypy") or settings.get("use_mypy_types") or settings.get("no_infer_variance")))


def _setup(settings):
    # (without no_wrap, since type checkers would otherwise reject annotations that refer to what's defined later, as in a method that
    #  returns its own class)
    global _current_setup
    from coconut.api import setup
    how_to_turn_off = settings.get("how_to_turn_off") or {}
    key = compile_options(settings) + (how_to_turn_off,)
    if key != _current_setup:
        setup(target=key[0], strict=key[1], pure=key[2], use_mypy_types=key[3], line_numbers=True, keep_lines=False, minify=False, how_to_turn_off=how_to_turn_off)
        _current_setup = key


def make_range(start_line, start_col, end_line, end_col):
    return {
        "start": {"line": max(start_line, 0), "character": max(start_col, 0)},
        "end": {"line": max(end_line, 0), "character": max(end_col, 0)},
    }


def _error_range(err, source_lines):
    """Compute an LSP range for a CoconutSyntaxError (or subclass) from its location."""
    from coconut.exceptions import CoconutParseError
    location = getattr(err, "location", None)
    if location is None or not source_lines:
        return make_range(0, 0, 0, len(source_lines[0]) if source_lines else 0)
    line, col, end_line, end_col = location
    if isinstance(err, CoconutParseError):
        # the location spans from the start of the failing statement to the failure point;
        # point at the failure itself
        line, col = end_line, end_col
        end_line, end_col = line, col
    last = len(source_lines) - 1
    line, end_line = max(0, min(line, last)), max(0, min(end_line, last))
    doc_line = source_lines[line]
    col = max(0, min(col, len(doc_line)))
    end_col = max(0, min(end_col, len(source_lines[end_line])))
    if (end_line, end_col) <= (line, col):
        # highlight the token at the error location (or the last character of the line)
        end_line = line
        m = re.match(r"\w+|\S", doc_line[col:])
        if m:
            end_col = col + len(m.group(0))
        elif doc_line.rstrip():
            end_col = len(doc_line.rstrip())
            col = min(col, max(end_col - 1, 0))
        else:
            end_col = col
    return make_range(line, col, end_line, end_col)


def _error_message(err):
    message = getattr(err, "bare_message", None) or str(err)
    # keep just the message itself, not any rendered snippet of the code
    return message.split("\n", 1)[0]


def _reanchor_on_quoted_name(diag, source_lines):
    """For messages like "found unused import 'os'", point the range at the name itself."""
    m = re.search(r"(?:unused import|undefined name|unused variable) '([\w.]+)'", diag["message"])
    if not m:
        # (an unused import of a custom operator is already at the 'operator <op>' that imports it)
        if "unused import of custom operator" in diag["message"]:
            diag["tags"] = [TAG_UNNECESSARY]
        return
    rng = diag["range"]
    line = rng["start"]["line"]
    if not 0 <= line < len(source_lines):
        return
    name = m.group(1).split(".")[-1]
    occ = word_occurrences(source_lines[line], name)
    if occ and not any(rng["start"]["character"] <= c < rng["end"]["character"] for c in occ):
        start = min(occ, key=lambda c: abs(c - rng["start"]["character"]))
        diag["range"] = make_range(line, start, line, start + len(name))
    if "unused" in m.group(0):
        diag["tags"] = [TAG_UNNECESSARY]


# characters of operators, which, like word characters, can't be next to a replaced operator without changing it
_operator_chars = "!%&*+-/<=>@^|~"


def _joins(left, right):
    """Whether the characters left and right are part of the same word or operator."""
    if not left or not right:
        return False
    if re.match(r"\w\w\Z", left + right, re.U):
        return True
    return left in _operator_chars and right in _operator_chars


def _shown_fix_text(text, max_len=40):
    """Show the text of a fix on one line, shortened if it's long."""
    text = re.sub(r"\s*\n\s*", " ", text)
    return text if len(text) <= max_len else text[:max_len - 3] + "..."


def _suggestion_fix(suggestion, source_lines, rng):
    """Turn a compiler error's suggestion (old, new), a replacement of the text old at or near the error with new,
    into {"title": ..., "range": ..., "newText": ...} for a quick fix, using the occurrence of old (as a whole word
    or operator) on the error's lines closest to where the error starts, or None if there isn't one."""
    old, new = suggestion
    if not old or not source_lines:
        return None
    last_line = len(source_lines) - 1
    first = max(0, min(rng["start"]["line"], last_line))
    last = max(first, min(rng["end"]["line"] + old.count("\n"), last_line))
    text = "\n".join(source_lines[first:last + 1])
    target = rng["start"]["character"]
    best = None
    # (the text the error's range covers, if it's old, is what to replace, whatever's around it, as for an
    #  invalid escape sequence followed by a letter or digit)
    if rng["start"]["line"] == first and rng["end"]["line"] == first and rng["end"]["character"] - target == len(old) and text.startswith(old, target):
        start = -1
        best = target
    else:
        start = text.find(old)
    while start != -1:
        end = start + len(old)
        before = text[start - 1] if start else ""
        after = text[end] if end < len(text) else ""
        if not _joins(before, old[0]) and not _joins(old[-1], after):
            if best is None or abs(start - target) < abs(best - target):
                best = start
        start = text.find(old, start + 1)
    if best is None:
        return None
    end = best + len(old)
    before = text[best - 1] if best else ""
    after = text[end] if end < len(text) else ""
    # (keeping words apart, as in 'a&&b' -> 'a and b', unless old was already joined to them, or was itself a word
    #  next to them, as in 'range range(10)' -> 'range(10)')
    if re.match(r"\w", new, re.U) and not re.match(r"\w", old[0], re.U) and not _joins(before, old[0]) and (re.match(r"\w", before, re.U) or before and before in ")]}'\""):
        new = " " + new
    if re.search(r"\w\Z", new, re.U) and not re.search(r"\w\Z", old, re.U) and not _joins(old[-1], after) and (re.match(r"\w", after, re.U) or after and after in "([{'\""):
        new += " "

    def position(index):
        line_offset = text.count("\n", 0, index)
        return first + line_offset, index - (text.rfind("\n", 0, index) + 1)

    (start_line, start_col), (end_line, end_col) = position(best), position(end)
    if new.strip():
        title = "Replace '{old}' with '{new}'".format(old=_shown_fix_text(old.strip()), new=_shown_fix_text(new.strip()))
    else:
        title = "Remove '{old}'".format(old=_shown_fix_text(old.strip()))
    return {
        "title": title,
        "range": make_range(start_line, start_col, end_line, end_col),
        "newText": new,
    }


def _err_to_diagnostic(err, source_lines, severity):
    from coconut.exceptions import CoconutSyntaxError
    name = type(err).__name__
    diag = {
        "severity": severity,
        "source": "coconut",
        "code": name,
        "message": _error_message(err) if isinstance(err, CoconutSyntaxError) else str(err),
    }
    if isinstance(err, CoconutSyntaxError):
        diag["range"] = _error_range(err, source_lines)
    else:
        diag["range"] = make_range(0, 0, 0, len(source_lines[0]) if source_lines else 0)
    _reanchor_on_quoted_name(diag, source_lines)
    if "deprecated" in diag["message"].lower():
        diag["tags"] = [TAG_DEPRECATED]
    # (code that can just be removed, like the '(object)' in 'class A(object):', which editors show faded out)
    elif diag["message"].startswith(("unnecessary ", "found semicolon at end of line")):
        diag["tags"] = [TAG_UNNECESSARY]
    data = {}
    if "NOQA" in diag["message"]:
        data["noqa"] = True
    suggestion = getattr(err, "suggestion", None)
    if suggestion is not None:
        fix = _suggestion_fix(suggestion, source_lines, diag["range"])
        if fix is not None:
            data["fix"] = fix
            if getattr(err, "is_guess", False):
                data["guess"] = True
    if data:
        diag["data"] = data
    return diag


def compile_coconut(code, settings=None):
    """Compile code; returns {"compiled": str or None, "diagnostics": [...], "info": {...}}. If the other_errors setting is False, only
    looks for the first syntax error, which takes less time for code that has any, and the result says whether there "could_be_others"."""
    settings = dict(DEFAULT_SETTINGS, **(settings or {}))
    source_lines = split_lines(code)
    diagnostics = []
    compiled = None
    could_be_others = False
    try:
        from coconut.api import get_state, parse
        from coconut.exceptions import CoconutException
    except Exception as err:
        return {
            "compiled": None,
            "diagnostics": [],
            "fatal": _unavailable_error(err),
        }

    from coconut.api import collect_warnings
    # (in strict mode, the style errors are reported as warnings, and the code is still compiled)
    with _coconut_lock, collect_warnings(strict_errors=True) as warnings:
        try:
            _setup(settings)
            _set_incremental(code)
            # (as opposed to giving it the file's name, which would then be in its messages)
            comp = get_state(False).comp
            comp.is_init_file = bool(settings.get("is_init_file"))
            # (some versions of Coconut only ever find the first one)
            if hasattr(type(comp), "finds_other_errs"):
                comp.finds_other_errs = bool(settings.get("other_errors", True))
                could_be_others = not comp.finds_other_errs
            compiled = parse(code, "sys")
        except CoconutException as err:
            errs = (err,) + tuple(getattr(err, "other_errors", ()))
            diagnostics += [_err_to_diagnostic(one_err, source_lines, SEVERITY_ERROR) for one_err in errs]
            diagnostics.sort(key=lambda diag: (diag["range"]["start"]["line"], diag["range"]["start"]["character"]))
        except RecursionError:
            diagnostics.append({
                "range": make_range(0, 0, 0, 0), "severity": SEVERITY_ERROR, "source": "coconut",
                "message": "maximum recursion depth exceeded while compiling (expression nested too deeply?)",
            })
        except Exception as err:
            diagnostics.append({
                "range": make_range(0, 0, 0, 0), "severity": SEVERITY_ERROR, "source": "coconut",
                "message": "internal Coconut compiler error: {t}: {e}".format(t=type(err).__name__, e=err),
            })
            traceback.print_exc(file=sys.stderr)

    seen = set()
    for warning in warnings:
        diag = _err_to_diagnostic(warning, source_lines, SEVERITY_WARNING)
        key = (diag["message"], diag["range"]["start"]["line"])
        if key not in seen:
            seen.add(key)
            diagnostics.append(diag)

    if compiled is not None and settings.get("lint", True):
        try:
            covered = set()
            for diag in diagnostics:
                for name in re.findall(r"'([\w.]+)'", diag["message"]):
                    covered.add((diag["range"]["start"]["line"], name.split(".")[-1]))
            for diag in lint_compiled(code, compiled, bool(settings.get("is_init_file"))):
                names = re.findall(r"'([\w.]+)'", diag["message"])
                line = diag["range"]["start"]["line"]
                if diag["code"] in ("UndefinedName", "UnusedImport") and any((line, n.split(".")[-1]) in covered for n in names):
                    continue
                diagnostics.append(diag)
        except Exception:
            traceback.print_exc(file=sys.stderr)

    return {"compiled": compiled, "diagnostics": diagnostics, "could_be_others": could_be_others and compiled is None}


def format_with(run_format, path=None):
    """Call run_format with a function that formats code with Coconut's formatter (splitting lines as long as the line-length in the project
    configuration of the file at path, if any), returning {"formatted": what it returns, "warnings": [str]} or {"error": message}."""
    try:
        from coconut.formatter import format_code, configured_line_length
    except Exception as err:
        if isinstance(err, ImportError) and getattr(err, "name", None) == "coconut.formatter":
            return {"error": "this version of Coconut doesn't have a formatter (upgrade Coconut to format Coconut code)"}
        # (Coconut itself failed to load)
        return {"error": _unavailable_error(err)}
    from coconut.api import collect_warnings
    from coconut.exceptions import CoconutException
    config_warnings = []
    line_length = None
    if path:
        try:
            line_length = configured_line_length(path)
        except CoconutException as err:
            config_warnings.append("ignoring invalid project configuration: " + _first_line(err))
    from coconut.compiler import Compiler
    with _coconut_lock, collect_warnings() as warnings:
        # (since only the first error is shown; some versions of Coconut only ever find that one)
        finds_other_errs = getattr(Compiler, "finds_other_errs", False)
        if finds_other_errs:
            Compiler.finds_other_errs = False
        try:
            formatted = run_format(functools.partial(format_code, line_length=line_length))
        except CoconutException as err:
            return {"error": _first_line(err)}
        finally:
            if finds_other_errs:
                Compiler.finds_other_errs = True
    return {"formatted": formatted, "warnings": config_warnings + [_first_line(warning) for warning in warnings]}


def _first_line(err):
    return str(err).split("\n", 1)[0]


def format_document(code, path=None, line_ranges=None, cell=None):
    """Format code, or only the statements on line_ranges ((first, last) pairs of line numbers, counting from 1) if given (see
    format_with). If it's a cell of a notebook, cell is what it needs to be given to coconut.notebooks.format_cell."""
    kwargs = {}
    if line_ranges is not None:
        kwargs["line_ranges"] = [tuple(line_range) for line_range in line_ranges]
    if cell is not None:
        return format_with(lambda format_code: format_cell(code, format_code, **dict(cell, **kwargs)), path)
    return format_with(lambda format_code: format_code(code, **kwargs), path)


def format_notebook_document(text, path=None):
    """Format the Coconut code in the text of a notebook file (see format_with)."""
    cell_warnings = []

    def run_format(format_code):
        try:
            formatted, _, failed = format_notebook(text, format_code)
        except InvalidNotebook as err:
            cell_warnings.append("not a notebook, since " + str(err))
            return text
        cell_warnings.extend("left cell {n} as it was, since it doesn't compile: {err}".format(n=i + 1, err=_first_line(err)) for i, err in failed)
        return formatted

    result = format_with(run_format, path)
    if "warnings" in result:
        result["warnings"] += cell_warnings
    return result


# -----------------------------------------------------------------------------------------------------------------------
# PYFLAKES LINTING OF COMPILED CODE
# -----------------------------------------------------------------------------------------------------------------------

_star_import_names = None


def _coconut_star_names():
    global _star_import_names
    if _star_import_names is None:
        try:
            import coconut.__coconut__ as header_module
            names = getattr(header_module, "__all__", None)
            if names is None:
                names = [n for n in dir(header_module) if not n.startswith("_")]
            _star_import_names = list(names)
        except Exception:
            _star_import_names = []
    return _star_import_names


# (from 3.4.0 on, the header has a comment after this, and Coconut itself warns about undefined names, so pyflakes shouldn't: it would
#  only add names that it can't tell are defined, such as those in strings that aren't annotations)
OLD_STAR_IMPORT_RE = re.compile(r"^from coconut\.__coconut__ import \*\s*$", re.MULTILINE)

# pyflakes message classes we never report, since they're artifacts of compilation
IGNORED_PYFLAKES = (
    "ImportStarUsed", "ImportStarUsage", "ImportStarNotPermitted", "FutureFeatureNotDefined",
    "LateFutureImport", "ReturnOutsideFunction", "YieldOutsideFunction",
)

PYFLAKES_SEVERITY = {
    "UndefinedName": SEVERITY_WARNING,
    "UndefinedLocal": SEVERITY_WARNING,
    "UndefinedExport": SEVERITY_WARNING,
    "UnusedImport": SEVERITY_HINT,
    "UnusedVariable": SEVERITY_HINT,
    "UnusedAnnotation": SEVERITY_HINT,
    "RedefinedWhileUnused": SEVERITY_INFORMATION,
    "ImportShadowedByLoopVar": SEVERITY_INFORMATION,
}


def _map_line_ref(doc, compiled_lineno):
    idx = compiled_lineno - 1
    src = doc.line_map[idx] if 0 <= idx < len(doc.line_map) else None
    return "line " + str(src + 1) if src is not None else "line " + str(compiled_lineno) + " of the compiled code"


def fast_checker(tree):
    """A pyflakes Checker that doesn't go through everything that's defined each time that a name isn't, which it does when there's an
    import *, as there is in Coconut's header."""
    import ast
    from pyflakes import checker

    class FastChecker(checker.Checker):
        stars_used = False  # whether all of the import *s so far have been marked as used

        def addBinding(self, node, value):
            if isinstance(value, checker.StarImportation):
                self.stars_used = False
            super(FastChecker, self).addBinding(node, value)

        def handleNodeLoad(self, node, *args):
            is_unknown = (
                isinstance(node, ast.Name) and node.id != "__class__" and self.scopeStack[0].importStarred
                and not any(node.id in scope for scope in self.scopeStack)
            )
            # (all that's left to do then is to report that it could be from one of the import *s, which isn't shown)
            if not is_unknown or not self.stars_used:
                super(FastChecker, self).handleNodeLoad(node, *args)
                self.stars_used = self.stars_used or is_unknown

    return FastChecker(tree, filename="<coconut>")


def drop_runtime_imports(tree, doc):
    """Drop what the imports in the compiled code that's parsed as tree are when it runs where that's different from the imports
    that type checkers see, so that pyflakes can tell where what's imported is from, as it has to for typing's overload and cast."""
    import ast

    for node in ast.walk(tree):
        if (
            isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING" and node.orelse
            and all(isinstance(stmt, (ast.Import, ast.ImportFrom)) for stmt in node.body)
        ):
            # (all of it is from the same line of the source only if it's the compiler that put it there)
            lines = set(doc.line_map[line - 1] if line <= len(doc.line_map) else None for line in (node.lineno, node.orelse[-1].lineno))
            if len(lines) == 1:
                node.orelse = []


def lint_compiled(source, compiled, is_init_file=False):
    """Run pyflakes (if available) over the compiled Python and map its messages back to source."""
    try:
        import pyflakes.checker  # noqa
    except Exception:
        return []
    import ast

    # make the header's star import explicit so pyflakes can detect undefined names, if Coconut is too old to do that itself
    checked = OLD_STAR_IMPORT_RE.sub(
        lambda m: "from coconut.__coconut__ import " + ", ".join(_coconut_star_names()) if _coconut_star_names() else "pass",
        compiled,
        count=1,
    )
    import warnings
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. SyntaxWarnings for escapes in the compiled code
            tree = ast.parse(checked)
    except SyntaxError:
        return []
    doc = CompiledDocument(source, compiled)
    drop_runtime_imports(tree, doc)
    w = fast_checker(tree)
    diagnostics = []
    seen = set()
    for message in w.messages:
        kind = type(message).__name__
        if kind in IGNORED_PYFLAKES:
            continue
        line = message.lineno - 1
        src = doc.line_map[line] if 0 <= line < len(doc.line_map) else None
        if src is None:
            continue
        # (what's imported by the header, which lists the built-ins it imports in files that redefine some of them, is meant to
        #  be redefined)
        if kind in ("RedefinedWhileUnused", "ImportShadowedByLoopVar"):
            earlier_line = message.message_args[1].lineno - 1 if hasattr(message.message_args[1], "lineno") else message.message_args[1] - 1
            if 0 <= earlier_line < len(doc.line_map) and doc.line_map[earlier_line] is None:
                continue
        args = [a for a in getattr(message, "message_args", ()) if isinstance(a, str)]
        if any("_coconut" in a for a in args):
            continue
        text = message.message % message.message_args
        name = args[0] if args else None
        if kind == "UnusedImport" and name:
            if is_init_file and name.startswith("."):
                # (relative imports in a package's __init__ file, as in 'from .a import b', which is '.a.b' here, are exports)
                continue
            # 'a.b.c' imported but unused -> highlight the last component
            name = name.split(" as ")[-1].split(".")[-1]
        src_line = doc.source_line(src)
        if name and not word_occurrences(src_line, name):
            # name doesn't appear in the source line: compiler-generated, so don't report it
            continue
        if kind == "UnusedImport" and name and re.search(r"(?<![\w.])" + re.escape(name) + r"\s+as\s+" + re.escape(name) + r"\b", src_line):
            # imports like 'from a import b as b' are explicit re-exports (PEP 484), as the compiler also knows
            continue
        if kind == "RedefinedWhileUnused" and (
            re.search(r"\b(addpattern|match|case)\b", src_line)
            or (name and name.startswith("__") and name.endswith("__"))  # e.g. data types' generated methods
        ):
            continue
        if re.search(r"#.*\bnoqa\b", src_line, re.IGNORECASE):
            continue
        # pyflakes refers to other lines of the compiled code; translate them to source lines
        text = re.sub(
            r"\bline (\d+)\b",
            lambda m: _map_line_ref(doc, int(m.group(1))),
            text,
        )
        mapped = doc.compiled_to_source(line, getattr(message, "col", None), word=name)
        if mapped is None:
            continue
        sline, scol, ecol = mapped
        key = (kind, sline, scol, text)
        if key in seen:
            continue
        seen.add(key)
        diag = {
            "range": make_range(sline, scol, sline, ecol),
            "severity": PYFLAKES_SEVERITY.get(kind, SEVERITY_WARNING),
            "source": "pyflakes",
            "code": kind,
            "message": text,
        }
        if kind in ("UnusedImport", "UnusedVariable", "UnusedAnnotation"):
            diag["tags"] = [TAG_UNNECESSARY]
        diagnostics.append(diag)
    return diagnostics


# -----------------------------------------------------------------------------------------------------------------------
# ERROR-TOLERANT ANALYSIS
# -----------------------------------------------------------------------------------------------------------------------

# what diagnostics about names that aren't defined say (Coconut's and pyflakes's, Pyright's, and MyPy's)
undefined_name_regex = re.compile(r"undefined name '(\w+)'|^[\"'](\w+)[\"'] is not defined|^Name \"(\w+)\" is not defined", re.U)


def first_error_line(diagnostics):
    lines = [d["range"]["start"]["line"] for d in diagnostics if d.get("severity") == SEVERITY_ERROR and d.get("source") == "coconut"]
    return min(lines) if lines else None


def repair_source(text, line):
    """Neutralize source line `line` so that the rest of the file can compile for analysis.

    The line is replaced (keeping the line count) by 'pass', or by 'if True:' if it opens an
    indented block, so that the block's body stays syntactically valid."""
    lines = text.split("\n")
    if not 0 <= line < len(lines):
        return None
    current = lines[line]
    indent = current[:len(current) - len(current.lstrip())]
    next_indent = None
    for following in lines[line + 1:]:
        if following.strip() and not following.strip().startswith("#"):
            next_indent = len(following) - len(following.lstrip())
            break
    if next_indent is not None and next_indent > len(indent):
        replacement = indent + "if True:"
    else:
        replacement = indent + "pass"
    if replacement == current:
        return None
    lines[line] = replacement
    return "\n".join(lines)

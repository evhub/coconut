#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Optional Pyright and mypy type checking of the compiled Python, mapped back to the Coconut source.

The compiled document is written into the workspace mirror (see overlay.py), next to compiled
versions of the Coconut modules it imports, and the type checker checks it there.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import re
import json
import signal
import subprocess
import sys

from coconut.constants import (
    pyright_config_file,
    extra_pyright_args,
    installed_stub_dir,
    base_stub_dir,
    stub_dir_names,
    newest_py3_ver_str,
)
from coconut.util import python_module_argv
from coconut.typecheck_messages import (
    CopiedErrors,
    add_fall_through_hint,
    clean_message,
    drop_covered_overload_errors,
    find_fall_through,
    get_unchecked_lines,
    has_internal_notes,
    is_internal_note,
    mentions_internals,
    unused_ignore_comment_regex,
)
from coconut.lsp.compiler import SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFORMATION, make_range
from coconut.lsp.environment import find_environment, environment_python
from coconut.lsp.sourcemap import CompiledDocument

MYPY_LINE_RE = re.compile(r"^(?P<path>.+?):(?P<line>\d+):(?:(?P<col>\d+):)? (?P<sev>error|note|warning): (?P<msg>.*?)(?:  \[(?P<code>[\w-]+)\])?$")
_running = {}  # each process that's running -> whether it's in a process group of its own
_stubs_dir = []


def start_checker(args, own_group=False, **kwargs):
    """Start a type checker process. If own_group, kill_tree also kills the processes that it starts, but what's typed in a terminal
    doesn't reach it."""
    if own_group and os.name != "nt":
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(args, **kwargs)
    _running[proc] = own_group
    return proc


def stop_tracking(proc):
    """Note that a type checker process is done."""
    _running.pop(proc, None)


def kill_tree(proc):
    """Kill a type checker process, along with the ones that it started if it's in a process group of its own
    (which the pyright package runs Node in)."""
    try:
        if _running.get(proc) and os.name == "nt":
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif _running.get(proc):
            # (its number can't be anyone else's before it's been waited for)
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGKILL)
        proc.kill()
    except Exception:
        pass


def kill_running():
    """Kill any type checker processes still running (e.g. when the server exits)."""
    for proc in list(_running):
        kill_tree(proc)


CONFIG_FILES = ("mypy.ini", ".mypy.ini", "pyproject.toml", "setup.cfg")


def mypy_available(python=None):
    try:
        import importlib.util
        return importlib.util.find_spec("mypy") is not None
    except Exception:
        return False


def pyright_available():
    try:
        import importlib.util
        return importlib.util.find_spec("pyright") is not None
    except Exception:
        return False


def checker_setting(settings, checker, available):
    """Interpret the pyright or mypy setting: true, false, or "auto" (on whenever the checker is installed).

    Returns whether to run the checker, raising RuntimeError if it was explicitly enabled but isn't installed."""
    value = settings.get(checker)
    if value == "auto":
        return available()
    if not value:
        return False
    if not available():
        raise RuntimeError("{checker} isn't installed (run: {exe} -m pip install {checker})".format(checker=checker, exe=sys.executable))
    return True


def find_config(root):
    for name in CONFIG_FILES:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            if name in ("pyproject.toml", "setup.cfg"):
                try:
                    with open(path, encoding="utf-8") as f:
                        if "mypy" not in f.read():
                            continue
                except (OSError, UnicodeDecodeError):
                    continue
            return path
    return None


def mypy_config_sets(config, option):
    """Whether the given mypy configuration file sets the given option."""
    if not config:
        return False
    try:
        with open(config, encoding="utf-8") as f:
            return option in f.read()
    except (OSError, UnicodeDecodeError):
        return False


def write_compiled(doc_path, source, compiled, overlay, roots):
    """Write the compiled document into the workspace mirror; returns (project root, mirror root, compiled path)."""
    root = overlay.root_for(doc_path, roots)
    mirror_root = overlay.mirror_root(root)
    target = overlay.script_path(doc_path, roots)
    overlay.prepare(doc_path, source, roots)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(compiled)
    return root, mirror_root, target


class CheckerFailed(Exception):
    """Raised when a type checker couldn't check a file, e.g. since it crashed, rather than finding errors in it or not."""


def checker_failed(name, out, err, returncode):
    """Get the CheckerFailed for a type checker that exited with the given output, after writing all of why to stderr."""
    sys.stderr.write("{name} exited with code {c}:\n{o}\n{e}\n".format(name=name, c=returncode, o=out[-2000:], e=err[-2000:]))
    lines = [line.strip() for line in (err + "\n" + out).splitlines() if line.strip()]
    # (the first line that says that it's an error, or otherwise the last one, which is where a traceback has it)
    reason = next((line for line in lines if "error:" in line.lower()), lines[-1] if lines else "no output")
    return CheckerFailed("couldn't type check this file, since {name} failed with exit code {c}: {r}".format(name=name, c=returncode, r=reason))


def run_checker(name, args, cwd, timeout, env=None, own_group=False):
    """Run a type checker process; returns (stdout, stderr, return code), or raises a CheckerFailed if it timed out. own_group is as for start_checker."""
    # stdin must not be inherited: in the language server it's the LSP pipe from the editor
    # (on Windows, Pyright's output isn't in the encoding that Python expects by default, and mypy, which uses that one, can fail to
    #  write what's not in it)
    proc = start_checker(
        args, cwd=cwd, env=dict(os.environ if env is None else env, PYTHONIOENCODING="utf-8"), own_group=own_group,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, encoding="utf-8", errors="replace",
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        proc.communicate()
        raise CheckerFailed("couldn't type check this file, since {name} timed out after {t} seconds".format(name=name, t=timeout))
    finally:
        stop_tracking(proc)
    return out, err, proc.returncode


def stubs_installed():
    """Whether installed_stub_dir has Coconut's type stubs for this version of Coconut."""
    return all(
        os.path.realpath(os.path.join(installed_stub_dir, stub_name)) == os.path.realpath(os.path.join(base_stub_dir, stub_name))
        for stub_name in stub_dir_names
    )


def coconut_stubs_dir():
    """Get the directory with Coconut's type stubs (the __coconut__ stub package that compiled code's header imports from,
    which type checkers can't find in editable installs), installing them there as coconut --pyright and --mypy do
    if they aren't there yet; None if they couldn't be installed."""
    if not _stubs_dir:
        stubs_dir = None
        try:
            if not stubs_installed():
                # hide imports to avoid circular dependencies
                from coconut.command.util import install_stubs
                install_stubs()
            stubs_dir = installed_stub_dir
        except Exception as err:
            sys.stderr.write("couldn't install Coconut's type stubs in {d}: {e}\n".format(d=installed_stub_dir, e=err))
        _stubs_dir.append(stubs_dir)
    return _stubs_dir[0]


def pyright_config(extra_paths):
    """Get the settings that coconut --pyright uses (from pyright_config_file), plus the given extraPaths."""
    config = dict(extra_pyright_args)
    if os.path.isfile(pyright_config_file):
        try:
            with open(pyright_config_file, encoding="utf-8") as f:
                config = json.load(f)
        except (OSError, ValueError):
            pass
    config_dir = os.path.dirname(pyright_config_file)
    config["extraPaths"] = list(extra_paths) + [os.path.join(config_dir, path) for path in config.get("extraPaths", [])]
    stubs_dir = coconut_stubs_dir()
    if stubs_dir is not None and os.path.normcase(os.path.abspath(stubs_dir)) not in [os.path.normcase(os.path.abspath(path)) for path in config["extraPaths"]]:
        config["extraPaths"].append(stubs_dir)
    # (the newest version that the target allows, as with coconut --pyright)
    config.setdefault("pythonVersion", newest_py3_ver_str)
    return config


def run_pyright(doc_path, source, compiled, overlay, roots, timeout=300, python=None, servers=None, is_outdated=lambda: False):
    """Type-check compiled code with Pyright; returns a list of LSP diagnostics for the Coconut source.

    python is the interpreter or environment whose packages the code uses, if not found automatically. servers is the
    PyrightServers to use when possible, rather than starting Pyright just for this, and is_outdated is as for its check."""
    _, mirror_root, target = write_compiled(doc_path, source, compiled, overlay, roots)
    # (the mirror has compiled versions of the Coconut modules the document imports, so what's there goes first)
    mirror_dirs, real_dirs = overlay.import_dirs(doc_path, roots)
    config_path = os.path.join(mirror_root, "pyrightconfig.json")
    config = pyright_config(mirror_dirs + real_dirs)
    env = find_environment(doc_path, roots, python)
    if env is not None and "venv" not in config:
        # (Pyright finds the packages in the project's environment, as site_packages does, without running anything
        #  there)
        config["venvPath"], config["venv"] = os.path.split(env)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config, f)
    data = None
    if servers is not None:
        data = servers.check(config_path, config, env, target, compiled, timeout, is_outdated)
    if data is None:
        data = run_pyright_command(config_path, target, timeout, own_group=servers is not None)
    return parse_pyright_output(data, target, source, compiled)


def run_pyright_command(config_path, target, timeout, own_group=False):
    """Run Pyright on a file with the given configuration file, and get what it outputs."""
    out, err, returncode = run_checker(
        "pyright",
        # (not with -m, since the mirror, which has copies of the workspace's files, is the working directory)
        python_module_argv(sys.executable, "pyright") + ["--outputjson", "--project", config_path, "--pythonpath", sys.executable, target],
        cwd=os.path.dirname(config_path),
        timeout=timeout,
        own_group=own_group,
    )
    try:
        return json.loads(out)
    except ValueError:
        # pyright itself failed (bad config, couldn't install, ...): say why rather than silently reporting nothing
        raise checker_failed("pyright", out, err, returncode)


def unneeded_ignore_reports_to_skip(doc, reports):
    """Get the type checkers' reports of unneeded type: ignore and pyright: ignore comments that aren't worth showing.

    Coconut puts the comments on a line of Coconut code on every line that that line compiles to, so such a
    comment is only unneeded if every one of those copies that type checkers look at is, in which case it's shown
    once. Coconut's generated code also has such comments of its own, which aren't always needed, so reports of
    comments that aren't on the line of Coconut code aren't shown. Takes (compiled line index, message, report) triples."""
    skip = set()
    reports_for_group = {}
    for cline, message, report in reports:
        comment_regex = unused_ignore_comment_regex(message)
        sline = doc.line_map[cline] if 0 <= cline < len(doc.line_map) else None
        if sline is None or not comment_regex.search(doc.source_line(sline)):
            skip.add(id(report))
            continue
        reports_for_group.setdefault((sline, comment_regex.pattern), (comment_regex, []))[1].append(report)
    unchecked_lines = get_unchecked_lines(doc.compiled_lines) if reports_for_group else ()
    for (sline, _), (comment_regex, group_reports) in reports_for_group.items():
        num_comments = sum(1 for ci in doc.src_to_compiled.get(sline, []) if comment_regex.search(doc.compiled_lines[ci]) and ci not in unchecked_lines)
        skip.update(id(report) for report in group_reports[1:])
        if len(group_reports) < num_comments:
            skip.add(id(group_reports[0]))
    return skip


def explain_fall_through(message, doc, cline):
    """If the message about the given line of the compiled code says that a function can end without returning anything, add which match
    that's after, if that's certain."""
    fall_through = find_fall_through(message, doc.compiled_lines, cline)
    if fall_through is None:
        return message
    match_cline, has_cases = fall_through
    mapped = doc.compiled_to_source(match_cline)
    return message if mapped is None else add_fall_through_hint(message, mapped[0] + 1, has_cases)


def parse_pyright_output(data, target, source, compiled):
    doc = CompiledDocument(source, compiled)
    target_norm = _canonical(target)
    diagnostics = []
    seen = set()
    copied_errors = CopiedErrors()
    pyright_diags = [
        pyright_diag for pyright_diag in drop_covered_overload_errors(data.get("generalDiagnostics", []))
        if _canonical(pyright_diag.get("file", "")) == target_norm
    ]
    skip = unneeded_ignore_reports_to_skip(doc, [
        (pyright_diag.get("range", {}).get("start", {}).get("line", 0), pyright_diag.get("message", ""), pyright_diag)
        for pyright_diag in pyright_diags
        if unused_ignore_comment_regex(pyright_diag.get("message", "")) is not None
    ])
    for pyright_diag in pyright_diags:
        if id(pyright_diag) in skip:
            continue
        # (messages about Coconut's internals that can't be put in terms of the Coconut code are left out)
        message = clean_message(pyright_diag.get("message", ""))
        if mentions_internals(message):
            continue
        start = pyright_diag.get("range", {}).get("start", {})
        mapped = doc.compiled_to_source(start.get("line", 0), start.get("character"))
        if mapped is None:
            continue
        sline, scol, ecol = mapped
        key = (sline, scol, message)
        severity = pyright_diag.get("severity")
        if key in seen or severity in ("error", "warning") and copied_errors.is_copy(message, target_norm, doc.compiled_lines, start.get("line", 0)):
            continue
        seen.add(key)
        diag = {
            "range": make_range(sline, scol, sline, ecol),
            "severity": SEVERITY_ERROR if severity == "error" else SEVERITY_WARNING if severity == "warning" else SEVERITY_INFORMATION,
            "source": "pyright",
            "message": explain_fall_through(message, doc, start.get("line", 0)),
        }
        if pyright_diag.get("rule"):
            diag["code"] = pyright_diag["rule"]
        diagnostics.append(diag)
    return diagnostics


def run_mypy(doc_path, source, compiled, overlay, roots, timeout=300, extra_args=(), python=None):
    """Type-check compiled code with mypy; returns a list of LSP diagnostics for the Coconut source.

    python is the interpreter or environment whose packages the code uses, if not found automatically."""
    root, mirror_root, target = write_compiled(doc_path, source, compiled, overlay, roots)
    # (not with -m, since the mirror, which has copies of the workspace's files, is the working directory)
    args = python_module_argv(sys.executable, "mypy") + [
        "--show-column-numbers", "--show-error-codes", "--no-error-summary", "--no-pretty",
        "--hide-error-context", "--no-color-output", "--follow-imports=silent",
        # one cache shared by all projects: the expensive part (the standard library) is reused,
        # and mypy still validates each cached module against its source
        "--cache-dir", os.path.join(overlay.base_dir, ".mypy_cache"),
    ]
    config = find_config(root)
    if config:
        args += ["--config-file", config]
    # (the newest version that the target allows, as with coconut --mypy, so that annotations that refer to what's defined later are fine
    #  on the targets where they are)
    if not mypy_config_sets(config, "python_version"):
        args += ["--python-version", newest_py3_ver_str]
    env = find_environment(doc_path, roots, python)
    env_python = environment_python(env) if env is not None else None
    if env_python is not None and not mypy_config_sets(config, "python_executable"):
        # (mypy finds the packages in the project's environment by running its interpreter, which is no more
        #  trusting of the project than mypy already is, since mypy runs any plugins its configuration names)
        args += ["--python-executable", env_python]
    args += list(extra_args) + [target]
    env = dict(os.environ)
    # (Coconut's stubs go first, as with coconut --mypy, so that a compiled __coconut__.py in the workspace
    #  doesn't stand in for the __coconut__ stub package that the compiled code's header imports from)
    mirror_dirs, real_dirs = overlay.import_dirs(doc_path, roots)
    env["MYPYPATH"] = os.pathsep.join(path for path in [coconut_stubs_dir()] + mirror_dirs + real_dirs if path is not None)
    out, err, returncode = run_checker("mypy", args, cwd=mirror_root, timeout=timeout, env=env)
    # (mypy can crash if another mypy, e.g. for another editor window, is writing to the cache at the same time)
    if returncode not in (0, 1) and "INTERNAL ERROR" in out + err:
        out, err, returncode = run_checker("mypy", args[:-1] + ["--cache-dir", os.devnull, target], cwd=mirror_root, timeout=timeout, env=env)
    diagnostics = parse_mypy_output(out, target, source, compiled, cwd=mirror_root)
    if not diagnostics and returncode == 1:
        sys.stderr.write("mypy reported errors, but none could be mapped to {t}:\n{o}\n".format(t=target, o=out[-2000:]))
    # (mypy also exits with 2 for errors that keep it from checking anything else)
    if returncode not in (0, 1) and not diagnostics:
        # mypy itself failed (bad config, crash, ...): say why rather than silently reporting nothing
        raise checker_failed("mypy", out, err, returncode)
    return diagnostics


def _canonical(path):
    """Comparable form of a path (resolves symlinks and, on Windows, 8.3 short names and case)."""
    try:
        path = os.path.realpath(path)
    except (OSError, ValueError):
        path = os.path.abspath(path)
    return os.path.normcase(path)


def parse_mypy_output(output, target, source, compiled, cwd=None):
    doc = CompiledDocument(source, compiled)
    target_norm = _canonical(target)
    diagnostics = []
    seen = set()
    hidden_notes_line = None
    matches = []
    for line in output.splitlines():
        m = MYPY_LINE_RE.match(line.strip())
        if not m:
            continue
        path = m.group("path")
        if cwd is not None and not os.path.isabs(path):
            path = os.path.join(cwd, path)
        if _canonical(path) == target_norm:
            matches.append(m)
    copied_errors = CopiedErrors([((target_norm, int(m.group("line")) - 1), m.group("msg")) for m in matches])
    skip = unneeded_ignore_reports_to_skip(doc, [
        (int(m.group("line")) - 1, m.group("msg"), m)
        for m in matches
        if unused_ignore_comment_regex(m.group("msg")) is not None
    ])
    for m in matches:
        if id(m) in skip:
            continue
        message = clean_message(m.group("msg"))
        if mentions_internals(message):
            continue
        cline = int(m.group("line")) - 1
        if m.group("sev") == "error":
            hidden_notes_line = cline if has_internal_notes(message) else None
        elif cline == hidden_notes_line and "Revealed type" not in message:
            continue
        if is_internal_note(message, doc.compiled_lines, cline):
            continue
        col = int(m.group("col")) - 1 if m.group("col") else None
        mapped = doc.compiled_to_source(cline, col)
        if mapped is None:
            continue
        sline, scol, ecol = mapped
        key = (sline, scol, message)
        if key in seen or m.group("sev") == "error" and copied_errors.is_copy(message, target_norm, doc.compiled_lines, cline):
            continue
        seen.add(key)
        diag = {
            "range": make_range(sline, scol, sline, ecol),
            "severity": SEVERITY_ERROR if m.group("sev") == "error" else SEVERITY_INFORMATION,
            "source": "mypy",
            "message": explain_fall_through(message, doc, cline),
        }
        if m.group("code"):
            diag["code"] = m.group("code")
        diagnostics.append(diag)
    return diagnostics

#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Claude
License: Apache 2.0
Description: Keeps Pyright running between checks.

Most of the time that the pyright command takes for a file of a usual size goes to starting and to reading the standard
library's types and Coconut's own. Pyright's language server, which comes with it, only has to do that once, and finds the
same things. It leaves noticing that files have changed to its client, though, so ImportedFiles does that here. Whenever
anything goes wrong with it, the pyright command is there to use instead.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from collections import OrderedDict

from coconut.constants import installed_stub_dir
from coconut.util import python_module_argv
from coconut.lsp.environment import site_packages
from coconut.lsp.protocol import METHOD_NOT_FOUND, JsonRpcConnection, log
from coconut.lsp.typecheck import CheckerFailed, kill_tree, start_checker, stop_tracking
from coconut.lsp.uris import path_to_uri

# how many to keep running, since each one is for one workspace folder and takes a few hundred megabytes
MAX_SERVERS = 2
# how long to keep one that isn't being used (in seconds)
MAX_UNUSED_TIME = 10 * 60
# in megabytes: Pyright forgets types that it can find out again once it's used most of this, and otherwise, how much it uses keeps
#  growing to a lot more than it needs, since Node only collects much garbage once it's close to its limit
MAX_HEAP_SIZE = 1024
# after this many failures in a row, or for the same file, only the pyright command is used (for that file)
MAX_FAILURES = 2
# how long to wait (in seconds) for one to exit by itself, which removes its temporary files
EXIT_TIME = 1
# how much longer to wait (in seconds) for a check whose results aren't needed anymore: Pyright can't be told to stop, and starting
#  it again takes nearly this long
OUTDATED_TIME = 5
POLL_EVERY = .1
# if a file imports more files than this, checking which of them have changed isn't worth it
MAX_IMPORTED_FILES = 2000
# how much earlier (in seconds) than its clock says a file system could say that something has been changed
CLOCK_MARGIN = 2

FILE_CREATED = 1
FILE_CHANGED = 2

SEVERITY_NAMES = {1: "error", 2: "warning", 3: "information"}

COMMENT_RE = re.compile(r"#[^\n]*")
IMPORT_RE = re.compile(r"(?:^|[;:])[ \t]*import[ \t]+([^\n;]+)", re.MULTILINE)
MODULE_RE = re.compile(r"\.*(?:\w+\.)*(?:\w+|\*)?$")
FROM_IMPORT_RE = re.compile(r"(?:^|[;:])[ \t]*from[ \t]*(\.[. \t]*[\w.]*|[\w.]+)[ \t]*import[ \t]*(\([^)]*\)|[^\n;]+)", re.MULTILINE)


class CheckDropped(Exception):
    """Raised when a check was stopped since its results aren't needed anymore."""


class ServerFailed(Exception):
    """Raised when a Pyright language server couldn't check a file."""


# -----------------------------------------------------------------------------------------------------------------------
# IMPORTED FILES:
# -----------------------------------------------------------------------------------------------------------------------


def find_imports(text):
    """Get the names of all the modules that Python code could import, with "*" as the last part for everything in a package."""
    names = set()
    text = COMMENT_RE.sub("", text.replace("\\\r\n", " ").replace("\\\n", " "))
    for match in IMPORT_RE.finditer(text):
        names.update(part.split()[0] for part in match.group(1).split(",") if part.strip())
    for match in FROM_IMPORT_RE.finditer(text):
        module = "".join(match.group(1).split())
        names.add(module)
        for part in match.group(2).strip("()").split(","):
            if part.strip():
                names.add(module + ("" if module.endswith(".") else ".") + part.split()[0])
    return set(name for name in names if MODULE_RE.match(name))


def get_stamp(path):
    """Get something that's different whenever a file or directory has changed, or None if there isn't one."""
    try:
        stat = os.stat(path)
    except (OSError, ValueError):
        return None
    return stat.st_mtime, stat.st_size, stat.st_ino


def list_modules(directory):
    """Get the names of all the modules that could be in a directory (and of everything else in it, which doesn't matter)."""
    try:
        return set(name.split(".")[0] for name in os.listdir(directory))
    except OSError:
        return set()


def modified_after(directory, base, when):
    """Whether anything has been added to or removed from a directory, or the ones that it's in up to base, since the given time."""
    while True:
        stamp = get_stamp(directory)
        if stamp is None or stamp[0] > when:
            return True
        parent = os.path.dirname(directory)
        if directory == base or parent == directory:
            return False
        directory = parent


class ImportedFiles(object):
    """Finds out which of the files that what's being checked imports, directly or not, have changed since the last time."""

    def __init__(self, bases):
        """bases are the directories that modules are looked for in, in order, other than the one that the importing file is in."""
        self.bases = bases
        self.known = {}  # the path of each file that's been found -> its stamp when it was last looked at
        self.imports = {}  # the path of each file that's been read -> (its stamp then, the names of what it imports)
        self.listed_at = time.time()  # when Pyright last started to look at which files there are

    def find_changes(self, target, text):
        """Look for all the files that target, with the given text, imports. Returns (the ones that have changed, whether there's any
        that Pyright could think doesn't exist, or the other way around)."""
        found = self.find_all(target, text)
        if found is None:
            self.known.clear()
            self.imports.clear()
            return [], True
        changed = []
        are_different = False
        for path, (stamp, base) in found.items():
            old = self.known.get(path)
            if old is None:
                are_different = are_different or modified_after(os.path.dirname(path), base, self.listed_at - CLOCK_MARGIN)
            elif old != stamp:
                changed.append(path)
        for path in list(self.known):
            if path not in found and not os.path.exists(path):
                del self.known[path]
                self.imports.pop(path, None)
                are_different = True
        self.known.update((path, stamp) for path, (stamp, _) in found.items())
        if are_different:
            self.listed_at = time.time()
        return sorted(changed), are_different

    def find_all(self, target, text):
        """Get {path: (stamp, the directory that it was looked for in)} for the files that target imports, or None if there are too many."""
        found = OrderedDict()
        resolved = set()
        listed = {}  # each directory that modules have been looked for in -> the names of what's in it, without any extensions
        owners = {}  # the name of each module -> the first of the bases that it's in, which is the only one that matters
        queue = [(os.path.dirname(target), find_imports(text))]
        while queue:
            directory, names = queue.pop()
            for name in names:
                level = len(name) - len(name.lstrip("."))
                own_base = directory
                for _ in range(level - 1):
                    own_base = os.path.dirname(own_base)
                for base in [own_base] + ([] if level else self.bases):
                    is_searched = not level and base in self.bases
                    if (base, name[level:], is_searched) in resolved:
                        continue
                    resolved.add((base, name[level:], is_searched))
                    if base not in listed:
                        listed[base] = list_modules(base)
                    if not level and name.split(".")[0] not in listed[base]:
                        continue
                    for module, path, stamp in self.resolve(base, name[level:]):
                        if is_searched and owners.setdefault(module, base) != base or path in found or path == target:
                            continue
                        found[path] = stamp, base
                        if len(found) > MAX_IMPORTED_FILES:
                            return None
                        queue.append((os.path.dirname(path), self.imports_of(path, stamp)))
        return found

    @staticmethod
    def resolve(base, name):
        """Yield (name, path, stamp) for each file that a module, or one of the packages that it's in, could be in base."""
        path = base
        parts = name.split(".") if name else []
        for i, part in enumerate([""] + parts):
            if part == "*":
                try:
                    names = [os.path.join(path, name) for name in sorted(os.listdir(path)) if name.endswith((".py", ".pyi"))]
                except OSError:
                    names = []
            else:
                names = []
                if part:
                    path = os.path.join(path, part)
                    names += [path + ".pyi", path + ".py"]
                if i or not parts:
                    names += [os.path.join(path, "__init__.pyi"), os.path.join(path, "__init__.py")]
            for filename in names:
                stamp = get_stamp(filename)
                if stamp is not None:
                    yield ".".join(parts[:i]) if part != "*" else filename[len(base):], filename, stamp
            if i and not os.path.isdir(path):
                break

    def imports_of(self, path, stamp):
        """Get the names of what a file imports."""
        read = self.imports.get(path)
        if read is None or read[0] != stamp:
            try:
                with open(path, "rb") as f:
                    read = stamp, find_imports(f.read().decode("utf-8", "replace"))
            except OSError:
                return ()
            self.imports[path] = read
        return read[1]


# -----------------------------------------------------------------------------------------------------------------------
# SERVERS:
# -----------------------------------------------------------------------------------------------------------------------


class QueuedWriter(object):
    """Writes to a process in a thread of its own, since that has to wait while Pyright is busy."""

    def __init__(self, stream):
        self.stream = stream
        self.queue = []
        self.cond = threading.Condition()
        self.is_closed = False
        thread = threading.Thread(target=self.write_queued, name="coconut-pyright-input")
        thread.daemon = True
        thread.start()

    def write(self, data):
        with self.cond:
            self.queue.append(data)
            self.cond.notify_all()

    def flush(self):
        pass

    def close(self):
        with self.cond:
            self.is_closed = True
            self.cond.notify_all()

    def write_queued(self):
        try:
            while True:
                with self.cond:
                    while not self.queue and not self.is_closed:
                        self.cond.wait()
                    if self.is_closed:
                        break
                    data = self.queue.pop(0)
                self.stream.write(data)
                self.stream.flush()
        except (OSError, ValueError):
            pass  # (it isn't running anymore)
        try:
            self.stream.close()
        except (OSError, ValueError):
            pass


def pyright_env():
    """The environment variables to run Pyright's language server with."""
    env = dict(os.environ)
    # (the last one counts if it's already in there, and Pyright's own command, which is used if that's not enough, still gets the other)
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --max-old-space-size=" + str(MAX_HEAP_SIZE)).strip()
    return env


class PyrightServer(object):
    """A Pyright language server for the configuration file in the given directory."""

    def __init__(self, directory, bases):
        self.directory = directory
        self.files = ImportedFiles(bases)
        self.cond = threading.Condition()
        self.is_running = True
        self.used_at = time.time()
        self.open_uri = None  # what was checked last
        self.version = 0
        # (not with -m, since the mirror, which has copies of the workspace's files, is the working directory)
        self.proc = start_checker(
            python_module_argv(sys.executable, "pyright.langserver") + ["--stdio"],
            cwd=directory, env=pyright_env(), own_group=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        self.conn = JsonRpcConnection(self.proc.stdout, QueuedWriter(self.proc.stdin))
        thread = threading.Thread(target=self.read, name="coconut-pyright-output")
        thread.daemon = True
        thread.start()

    def initialize(self, wait):
        """Tell it what to check. wait is as for request."""
        uri = path_to_uri(self.directory)
        self.request("initialize", {
            "processId": os.getpid(),  # (it exits once there's no such process)
            "rootUri": uri,
            "workspaceFolders": [{"uri": uri, "name": "coconut"}],
            "capabilities": {
                # (with workspaceFolders, some versions wait to be told that the configuration has changed)
                "workspace": {"configuration": True, "didChangeWatchedFiles": {"dynamicRegistration": True}},
                "textDocument": {"diagnostic": {"dynamicRegistration": True}},
            },
        }, wait)
        self.conn.notify("initialized", {})

    def read(self):
        """Handle everything that it sends until it exits."""
        while True:
            try:
                message = self.conn.read_message()
            except Exception:  # (such as for output of whatever installs Node)
                continue
            if message is None:
                break
            if "method" not in message:
                self.conn.handle_response(message)
            elif "id" in message:
                result = None
                if message["method"] == "workspace/configuration":
                    result = [self.get_settings(item.get("section")) for item in message["params"]["items"]]
                self.conn.respond(message["id"], result)
        with self.cond:
            self.is_running = False
            self.cond.notify_all()

    @staticmethod
    def get_settings(section):
        """Get the settings that do the same as what the command does. The rest are in the configuration file."""
        if section != "python":
            return None
        return {"pythonPath": sys.executable, "analysis": {"autoSearchPaths": True, "diagnosticMode": "openFilesOnly", "logLevel": "Error"}}

    def request(self, method, params, wait):
        """Send a request and get the result. wait(done) should wait on self.cond until done() is true."""
        responses = []

        def on_response(result, error):
            with self.cond:
                responses.append((result, error))
                self.cond.notify_all()

        self.conn.request(method, params, on_response)
        with self.cond:
            wait(lambda: responses or not self.is_running)
            if not responses:
                raise ServerFailed("exited")
        result, error = responses[0]
        if error is not None:
            raise ServerFailed(error.get("message"), error.get("code"))
        return result

    def check(self, target, text, wait):
        """Get the diagnostics for a file with the given text (which has to be what's in it), as the pyright command gives them."""
        uri = path_to_uri(target)
        changed, are_different = self.files.find_changes(target, text)
        # (it waits for a while after changes to files that aren't in the workspace before doing anything about them)
        if are_different or any(not path.startswith(self.directory + os.sep) for path in changed):
            # (which has it look at everything again)
            changes = [{"uri": uri, "type": FILE_CREATED}]
        else:
            changes = [{"uri": path_to_uri(path), "type": FILE_CHANGED} for path in changed]
        if changes:
            self.conn.notify("workspace/didChangeWatchedFiles", {"changes": changes})
        self.version += 1
        if uri == self.open_uri:
            self.conn.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": self.version}, "contentChanges": [{"text": text}]})
        else:
            self.conn.notify("textDocument/didOpen", {"textDocument": {"uri": uri, "languageId": "python", "version": self.version, "text": text}})
            # (only now, since it forgets the files that nothing that's open needs)
            if self.open_uri is not None:
                self.conn.notify("textDocument/didClose", {"textDocument": {"uri": self.open_uri}})
            self.open_uri = uri
        result = self.request("textDocument/diagnostic", {"textDocument": {"uri": uri}}, wait)
        # (without an id, it didn't check anything)
        if result.get("kind") != "full" or result.get("resultId") is None:
            raise ServerFailed("didn't check the file")
        self.used_at = time.time()
        return [
            {"file": target, "severity": SEVERITY_NAMES[diag["severity"]], "message": diag["message"], "range": diag["range"], "rule": diag.get("code")}
            for diag in result["items"] if diag.get("severity") in SEVERITY_NAMES  # (the others are hints, which the command doesn't show)
        ]

    def close(self, exit_time=EXIT_TIME):
        """Stop it, first giving it the given time to exit by itself."""
        self.conn.writer.close()
        try:
            self.proc.wait(exit_time)
        except subprocess.TimeoutExpired:
            kill_tree(self.proc)
            self.proc.wait()
        stop_tracking(self.proc)


class PyrightServers(object):
    """The Pyright language servers that are running, one for each of the workspace folders that were used last."""

    def __init__(self):
        self.servers = OrderedDict()  # the directory of the configuration file -> (what the server was started for, the PyrightServer)
        self.failures = 0  # how many times in a row it hasn't worked
        self.failed = {}  # the path of each file that it hasn't worked for -> how many times (e.g. if it runs out of memory for one)
        self.is_closed = False
        self.lock = threading.Lock()  # (for starting and closing servers, which can be in different threads)

    def check(self, config_path, config, env, target, text, timeout, is_outdated=lambda: False):
        """Check a file, whose configuration has already been written to config_path, with the packages of the environment env.

        Returns the same as the pyright command, or None if that has to be used instead. Once is_outdated() is true, a check that
        would take much longer raises a CheckDropped."""
        if self.is_closed:
            raise CheckDropped()
        # (what else a configuration depends on isn't kept track of)
        if self.failures >= MAX_FAILURES or self.failed.get(target, 0) >= MAX_FAILURES or "extends" in config:
            return None
        directory = os.path.dirname(config_path)
        started = time.monotonic()
        outdated = []

        def wait(done):
            while not done():
                now = time.monotonic()
                if self.is_closed or outdated and now - outdated[0] > OUTDATED_TIME:
                    raise CheckDropped()
                if not outdated and is_outdated():
                    outdated.append(now)
                if now - started > timeout:
                    raise CheckerFailed("couldn't type check this file, since pyright timed out after {t} seconds".format(t=timeout))
                server.cond.wait(POLL_EVERY)

        server = None
        try:
            library_dirs, other_dirs = split_library_dirs(site_packages(env) if env is not None else sys.path)
            installed = library_dirs + [importlib.util.find_spec("pyright").origin] + sorted(glob.glob(os.path.join(installed_stub_dir, "*", "*.pyi")))
            key = json.dumps(config, sort_keys=True), [(path, get_stamp(path)) for path in installed]
            with self.lock:
                if self.is_closed:
                    raise CheckDropped()
                started_for, server = self.servers.pop(directory, (None, None))
                if server is not None and (started_for != key or not server.is_running or server.proc.poll() is not None):
                    server.close()
                    server = None
                is_new = server is None
                if is_new:
                    bases = config["extraPaths"] + other_dirs
                    server = PyrightServer(directory, [directory] + [path for path in bases if path not in (directory, installed_stub_dir)])
                self.servers[directory] = key, server
                while len(self.servers) > MAX_SERVERS:
                    self.servers.popitem(last=False)[1][1].close()
            if is_new:
                server.initialize(wait)
            diagnostics = server.check(target, text, wait)
        except Exception as err:
            if server is not None:
                self.close_server(directory, server)
            if self.is_closed or isinstance(err, CheckDropped):
                raise CheckDropped()
            # (versions of Pyright before 2025 can't be asked for the errors in a file, and what's hung once took too long to try again)
            is_hopeless = isinstance(err, CheckerFailed) or err.args[1:] == (METHOD_NOT_FOUND,)
            self.failures += MAX_FAILURES if is_hopeless else 1
            self.failed[target] = self.failed.get(target, 0) + 1
            if isinstance(err, CheckerFailed):
                raise
            log("pyright's language server failed, so using the pyright command instead:", err if isinstance(err, ServerFailed) else traceback.format_exc())
            return None
        self.failures = 0
        return {"generalDiagnostics": diagnostics}

    def close_server(self, directory, server):
        """Close a server that didn't do what it was asked to."""
        with self.lock:
            if self.servers.get(directory, (None, None))[1] is server:
                del self.servers[directory]
        server.close(0)

    def close_unused(self, max_unused_time=MAX_UNUSED_TIME):
        """Close the servers that haven't been used for a while."""
        with self.lock:
            for directory, (_, server) in list(self.servers.items()):
                if time.time() - server.used_at >= max_unused_time:
                    del self.servers[directory]
                    server.close()

    def close(self):
        """Close all of the servers and don't start any more."""
        self.is_closed = True
        with self.lock:
            servers = [server for _, server in self.servers.values()]
            self.servers.clear()
        for server in servers:
            server.close()


def split_library_dirs(paths):
    """Split the directories that packages are found in into the ones that packages are installed in, where only installing something
    changes anything, and the others, such as the ones that editable installs add."""
    stdlib = os.path.dirname(os.path.abspath(os.__file__))
    installed, others = [], []
    for path in paths:
        if not path or not os.path.isdir(path):
            continue
        if os.path.basename(path) in ("site-packages", "dist-packages"):
            installed.append(path)
        elif not (path + os.sep).startswith(stdlib + os.sep):
            others.append(path)
    return installed, others

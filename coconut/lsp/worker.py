#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Compile worker: a child process that compiles Coconut code on request.

Protocol: one JSON object per line on stdin ({"id", "method", "params"}), one JSON response
per line on stdout ({"id", "result"} or {"id", "error"}).

Running compilation out of process keeps the language server responsive while Coconut's
(CPU-bound) parser runs, and lets the server kill and restart a compile that takes too long.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import gc
import json
import os
import re
import subprocess
import sys
import threading
import traceback

from coconut.util import python_module_argv


def release_memory():
    """Give back memory after a lot has been forgotten."""
    # (memory is only given back in large blocks, and the regexes and names of attributes that Python remembers having used last were made in
    #  between everything else, so without this, most of it isn't given back)
    re.purge()
    clear_caches = getattr(sys, "_clear_internal_caches", None) or getattr(sys, "_clear_type_cache", None)  # (which it replaced in Python 3.13)
    if clear_caches is not None:
        clear_caches()
    gc.collect()


def prepare_to_exit():
    """Keep Python from going through everything there is to give back its memory before exiting, which can take seconds."""
    if hasattr(gc, "freeze"):  # (which PyPy doesn't have)
        gc.disable()
        gc.freeze()


def worker_main():
    out = sys.stdout
    sys.stdout = sys.stderr  # anything Coconut prints must not corrupt the protocol
    from coconut.lsp import compiler
    from coconut.lsp.compiler import compile_coconut, coconut_info, format_document
    compiler.USE_INCREMENTAL = True
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        response = {"id": msg.get("id")}
        try:
            method = msg.get("method")
            params = msg.get("params") or {}
            if method == "compile":
                response["result"] = compile_coconut(params.get("code", ""), params.get("settings"))
            elif method == "format":
                response["result"] = format_document(params.get("code", ""), params.get("path"), params.get("line_ranges"), params.get("cell"))
            elif method == "info":
                response["result"] = coconut_info()
            elif method == "release_memory":
                # (Coconut turns off the garbage collector while it's compiling)
                release_memory()
                response["result"] = True
            elif method == "warm_up":
                compile_coconut("x = 1 |> (+)$(1)\n", params.get("settings"))
                response["result"] = True
            else:
                response["error"] = "unknown method " + repr(method)
        except Exception:
            response["error"] = traceback.format_exc()
        out.write(json.dumps(response) + "\n")
        out.flush()
    prepare_to_exit()


def _site_dirs():
    """The directories Python itself puts on sys.path for installed packages."""
    import site
    import sysconfig
    dirs = set()
    try:
        dirs.update(site.getsitepackages())
    except Exception:  # e.g. old virtualenvs without getsitepackages
        pass
    try:
        dirs.add(site.getusersitepackages())
    except Exception:
        pass
    for key in ("purelib", "platlib"):
        try:
            dirs.add(sysconfig.get_paths()[key])
        except Exception:
            pass
    return set(os.path.normcase(os.path.abspath(d)) for d in dirs if d)


def worker_env(environ=None):
    """The environment for the compile worker, which must import this same copy of Coconut.

    When Coconut isn't installed in a site directory (e.g. running from a source checkout),
    its parent directory has to be put on PYTHONPATH. That must never be done for a site
    directory: PYTHONPATH entries come before the standard library on sys.path, so any
    installed module with a standard library name (enum34's enum, old typing/dataclasses
    backports, ...) would then shadow the real one."""
    env = dict(os.environ if environ is None else environ)
    package_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.path.normcase(os.path.abspath(package_parent)) not in _site_dirs():
        env["PYTHONPATH"] = package_parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONIOENCODING"] = "utf-8"
    return env


class CompileTimeout(Exception):
    pass


class WorkerClient(object):
    """Runs compile requests in a worker process, restarting it if it hangs or dies."""

    def __init__(self, python=None, timeout=60.0):
        self.python = python or sys.executable
        self.timeout = timeout
        self.proc = None
        self.lock = threading.Lock()
        self.next_id = 0

    def _start(self):
        self.proc = subprocess.Popen(
            # (not with -m, since the server's working directory, often the workspace, mustn't be on sys.path)
            python_module_argv(self.python, "coconut.lsp.worker", ["-u"]),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=sys.stderr,
            env=worker_env(),
            universal_newlines=True,
            encoding="utf-8",
            bufsize=1,
        )

    def _kill(self):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=5)
            except Exception:
                pass
            self.proc = None

    def call(self, method, params=None, timeout=None):
        """Synchronously run a request in the worker. Raises CompileTimeout or RuntimeError."""
        timeout = self.timeout if timeout is None else timeout
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self._start()
            self.next_id += 1
            msg_id = self.next_id
            proc = self.proc
            try:
                proc.stdin.write(json.dumps({"id": msg_id, "method": method, "params": params or {}}) + "\n")
                proc.stdin.flush()
            except (OSError, ValueError):
                self._kill()
                raise RuntimeError("compile worker died")
            result = {}

            def read():
                try:
                    while True:
                        line = proc.stdout.readline()
                        if not line:
                            return
                        response = json.loads(line)
                        if response.get("id") == msg_id:
                            result["response"] = response
                            return
                except Exception:
                    result["exc"] = traceback.format_exc()

            reader = threading.Thread(target=read)
            reader.daemon = True
            reader.start()
            reader.join(timeout)
            if reader.is_alive():
                self._kill()
                raise CompileTimeout("compilation took longer than {t:g} seconds".format(t=timeout))
            response = result.get("response")
            if response is None:
                self._kill()
                raise RuntimeError("compile worker died" + (": " + result["exc"] if "exc" in result else ""))
            if "error" in response:
                raise RuntimeError(response["error"])
            return response["result"]

    def close(self):
        # don't wait for the lock: a compile may be running, and we want to exit promptly
        proc = self.proc
        if proc is not None:
            try:
                proc.stdin.close()
                proc.wait(timeout=2)
            except Exception:
                pass
            try:
                proc.kill()
            except Exception:
                pass


class InProcessCompiler(object):
    """Same interface as WorkerClient, but compiles in the current process (used by the CLI)."""

    def call(self, method, params=None, timeout=None):
        from coconut.lsp.compiler import compile_coconut, coconut_info, format_document
        params = params or {}
        if method == "compile":
            return compile_coconut(params.get("code", ""), params.get("settings"))
        if method == "format":
            return format_document(params.get("code", ""), params.get("path"), params.get("line_ranges"), params.get("cell"))
        if method == "info":
            return coconut_info()
        if method in ("release_memory", "warm_up"):
            return True
        raise RuntimeError("unknown method " + repr(method))

    def close(self):
        pass


if __name__ == "__main__":
    worker_main()

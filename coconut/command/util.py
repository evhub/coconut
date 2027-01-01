#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Claude
License: Apache 2.0
Description: Utility functions for the main command module.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import ast
import atexit
import inspect
import types
import os
import subprocess
import shutil
import textwrap
import filecmp
import threading
import json
import linecache
import signal
import time
import warnings
from select import select
from contextlib import contextmanager
from functools import partial
if PY2:
    import __builtin__ as builtins
    import Queue as queue
else:
    import builtins
    import queue

from coconut.root import _coconut_exec
from coconut.terminal import (
    logger,
    complain,
    internal_assert,
    isatty,
    is_dumb_terminal,
    should_use_color,
)
from coconut.exceptions import (
    CoconutException,
    BaseCoconutException,
)
from coconut.util import (
    pickleable_obj,
    get_encoding,
    get_clock_time,
    assert_remove_prefix,
    univ_open,
    relative_path,
    compile_cached,
    compile_string_cached,
    ensure_dir,
    write_atomically,
    split_lines,
)
from coconut.tracebacks import get_compiled_file_source, read_header_lines
from coconut.constants import (
    WINDOWS,
    CPYTHON,
    PYPY,
    kill_children_max_rounds,
    kill_children_timeout,
    parent_check_interval,
    PY26,
    PY32,
    PY34,
    PY37,
    PY38,
    PY310,
    fixpath,
    base_dir,
    main_prompt,
    more_prompt,
    python_more_prompt,
    default_style,
    prompt_histfile,
    prompt_multiline,
    prompt_vi_mode,
    prompt_wrap_lines,
    prompt_history_search,
    prompt_use_suggester,
    style_env_var,
    mypy_path_env_var,
    tutorial_url,
    documentation_url,
    reserved_vars,
    reserved_prefix,
    minimum_recursion_limit,
    oserror_retcode,
    base_stub_dir,
    stub_dir_names,
    installed_stub_dir,
    install_stubs_attempts,
    install_stubs_retry_interval,
    interpreter_uses_auto_compilation,
    interpreter_uses_coconut_breakpoint,
    interpreter_compiler_var,
    interpreter_header_cache_name,
    must_use_specific_target_builtins,
    kilobyte,
    min_stack_size_kbs,
    windows_interrupted_retcode,
    thread_join_interval,
    watch_interval,
    coconut_base_run_args,
    high_proc_prio,
    min_files_per_pyright_thread,
    max_default_pyright_threads,
    pyright_thread_memory,
    pyright_thread_memory_per_file,
    call_timeout,
    use_fancy_call_output,
    extra_pyright_args,
    pyright_config_file,
    tabideal,
    code_exts,
    comp_ext,
    notebook_ext,
    coconut_cache_dir,
)

if PY26:
    import imp
else:
    import runpy
if PY37:
    import importlib.util
if PY34:
    from importlib import reload
else:
    from imp import reload
try:
    # just importing readline improves built-in input()
    import readline  # NOQA
except ImportError:
    pass

# prompt_toolkit and pygments are slow to import, so they're only imported once the prompt needs them (see load_prompt_toolkit)
prompt_toolkit = None
prompt_toolkit_loaded = False


def load_prompt_toolkit():
    """Import prompt_toolkit and pygments, if not already imported, and return whether they're available."""
    global prompt_toolkit, prompt_toolkit_loaded, PygmentsLexer, style_from_pygments_cls, CoconutCompleter, AutoSuggestFromHistory, pygments, CoconutLexer, editing
    if prompt_toolkit_loaded:
        return prompt_toolkit is not None
    prompt_toolkit_loaded = True
    try:
        import prompt_toolkit
        try:
            # prompt_toolkit v2
            from prompt_toolkit.lexers.pygments import PygmentsLexer
            from prompt_toolkit.styles.pygments import style_from_pygments_cls
            from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
            from coconut.command import editing
        except ImportError:
            # prompt_toolkit v1
            editing = None
            from prompt_toolkit.layout.lexers import PygmentsLexer
            from prompt_toolkit.styles import style_from_pygments as style_from_pygments_cls
            from prompt_toolkit.auto_suggest import AutoSuggestFromHistory

        import pygments
        import pygments.styles

        from coconut.highlighter import CoconutLexer
        from coconut.command.completion import CoconutCompleter
    except ImportError:
        complain(
            ImportError(
                "failed to import prompt_toolkit and/or pygments (run '{python} -m pip install --upgrade prompt_toolkit pygments' to fix)".format(python=sys.executable),
            ),
        )
        prompt_toolkit = None
    except KeyError:
        complain(
            ImportError(
                "detected outdated pygments version (run '{python} -m pip install --upgrade pygments' to fix)".format(python=sys.executable),
            ),
        )
        prompt_toolkit = None
    return prompt_toolkit is not None


def get_psutil():
    """Import psutil (which is slow to import, and only needed for --jobs), or return None if it isn't installed."""
    try:
        import psutil
    except ImportError:
        return None
    return psutil


def get_default_pyright_threads(jobs, num_files):
    """Get how many threads Pyright should use to check the given number of files if --pyright-threads isn't passed, where
    jobs is the most processes that --jobs allows (None for as many as the computer has processors)."""
    threads = min(max_default_pyright_threads, os.cpu_count() or 1 if jobs is None else jobs, num_files // min_files_per_pyright_thread)
    if threads > 1:
        psutil = get_psutil()
        if psutil is not None:
            thread_memory = pyright_thread_memory + pyright_thread_memory_per_file * num_files
            threads = min(threads, psutil.virtual_memory().available // thread_memory)
    return max(threads, 1)


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def open_website(url):
    """Open a website in the default web browser."""
    import webbrowser  # this is expensive, so only do it here
    webbrowser.open(url, 2)


def launch_tutorial():
    """Open the Coconut tutorial."""
    open_website(tutorial_url)


def launch_documentation():
    """Open the Coconut documentation."""
    open_website(documentation_url)


def showpath(path):
    """Format a path for displaying."""
    if logger.verbose:
        return os.path.abspath(path)
    else:
        path = relative_path(path)
        if path.startswith(os.curdir + os.sep):
            path = assert_remove_prefix(path, os.curdir + os.sep)
        return path


def is_special_dir(dirname):
    """Determine if a directory name is a special directory."""
    return dirname == os.curdir or dirname == os.pardir


def is_hidden_dir(dirname):
    """Determine if a directory with the given name never has code of the project that it's in."""
    return dirname.startswith(".") or dirname == coconut_cache_dir


def is_virtualenv(path):
    """Whether the given directory is a virtual environment."""
    return os.path.exists(os.path.join(path, "pyvenv.cfg"))


def should_skip_dir(path):
    """Whether to skip the given directory when going through the directory that it's in for Coconut files, since it's hidden or a virtual
    environment (which has Coconut files of its own if Coconut is installed in it)."""
    dirname = os.path.basename(path)
    return dirname.startswith(".") and not is_special_dir(dirname) or is_virtualenv(path)


def is_in_skipped_dir(path, source_dir):
    """Whether the given path is somewhere in a directory in source_dir that should_skip_dir."""
    source_dir = os.path.abspath(source_dir)
    dirpath = os.path.dirname(os.path.abspath(path))
    while len(dirpath) > len(source_dir):
        if should_skip_dir(dirpath):
            return True
        dirpath = os.path.dirname(dirpath)
    return False


def is_notebook_path(path):
    """Whether the given file is a Jupyter notebook, going by its name."""
    return os.path.splitext(path)[1] == notebook_ext


def skip_hidden_dirs(dirpath, dirnames):
    """Have os.walk go through the given subdirectories of dirpath in order, without hidden ones and virtual environments."""
    dirnames[:] = sorted(
        name for name in dirnames
        if not is_hidden_dir(name) and not is_virtualenv(os.path.join(dirpath, name))
    )


def compiled_files_in(directory, ignore=lambda path: False):
    """Iterate over the compiled Coconut files in the given directory, other than those that ignore returns true for, as pairs of
    the path to each and the path to what it was compiled from. This only has to read the first lines of each Python file."""
    for dirpath, dirnames, filenames in os.walk(directory):
        skip_hidden_dirs(dirpath, dirnames)
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            if os.path.splitext(name)[1] == comp_ext and not ignore(path):
                source_path = get_compiled_file_source(path, read_header_lines(path))
                if source_path:
                    yield path, source_path


def stale_compiled_files_in(dest_dir, source_dirs):
    """Iterate over the compiled files in dest_dir, which source_dirs were just compiled to, whose source was in one of source_dirs
    but isn't there anymore, as pairs of the path to each and the path to what it was compiled from."""
    def has_source(path):
        """Whether the given path is where something in source_dirs gets compiled to, wherever it says that it came from (which
        could be where source_dirs were before they were moved)."""
        rel_path = os.path.splitext(os.path.relpath(path, dest_dir))[0]
        return any(os.path.exists(os.path.join(source_dir, rel_path + ext)) for source_dir in source_dirs for ext in code_exts)

    for path, source_path in compiled_files_in(dest_dir, ignore=has_source):
        # (what came from somewhere else could be from another project, whose source doesn't have to be there)
        in_source_dirs = any(
            os.path.normcase(os.path.abspath(source_path)).startswith(os.path.join(os.path.normcase(os.path.abspath(source_dir)), ""))
            for source_dir in source_dirs
        )
        if in_source_dirs and not os.path.exists(source_path):
            yield path, source_path


def rem_encoding(code):
    """Remove encoding declarations from compiled code so it can be passed to exec."""
    old_lines = split_lines(code)
    new_lines = []
    for i in range(min(2, len(old_lines))):
        line = old_lines[i]
        if not (line.lstrip().startswith("#") and "coding" in line):
            new_lines.append(line)
    new_lines += old_lines[2:]
    return "\n".join(new_lines)


@contextmanager
def ignoring_compile_warnings(ignore=True):
    """Ignore the warnings Python's compiler gives (e.g. for 'x is 1' or an invalid escape sequence) while compiling,
    if ignore, for compiled code that Coconut already gave them for, at the Coconut source (or that has a NOQA comment there)."""
    if not ignore:
        yield
        return
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        yield


def register_code(code, filename):
    """Register the given Python code with linecache under the given filename, so that tracebacks can show its lines,
    and get the filename to compile it with."""
    # (on Python 2, compile needs the filename to be a native str)
    if not isinstance(filename, py_str):
        filename = filename.encode(sys.getfilesystemencoding() or "utf-8")
    # (an mtime of None stops linecache.checkcache from clearing the entry)
    linecache.cache[filename] = (len(code), None, split_lines(code, keep_newlines=True), filename)
    return filename


def clean_pasted_code(code, indent=""):
    """Clean up code that's being pasted at the start of a line of input that starts with the given indentation: if it was copied
    from an interpreter, only keep the code that was entered there, and replace any indentation that all of it has with indent."""
    lines = textwrap.dedent(code).split("\n")
    first_line = next((line for line in lines if line.strip()), "")
    if first_line.startswith(main_prompt):
        code_lines = []
        in_code = False
        for line in lines:
            for prompt in (main_prompt, python_more_prompt):
                if line.startswith(prompt) or line == prompt.rstrip():
                    code_lines.append(line[len(prompt):])
                    in_code = True
                    break
            else:
                # (Coconut's own prompt for more lines is only spaces, so what comes after code and starts with them is more of it)
                in_code = in_code and (not line or line.startswith(more_prompt))
                if in_code:
                    code_lines.append(line[len(more_prompt):])
        lines = code_lines
    return "\n".join(indent + line if i and line.strip() else line for i, line in enumerate(lines))


def display_value(value):
    """Display the value of an expression in the interpreter, as Python's interpreter does."""
    if not PY2:
        sys.displayhook(value)
    # (Python 2's displayhook doesn't use Coconut's repr)
    elif value is not None:
        logger.print(repr(value))


def compile_exec_and_eval(code, filename=None, flags=0):
    """Compile the given code to code to execute and then code to evaluate for the value of the expression at the end of it, which is
    None if there isn't one. (An expression in Coconut can compile to statements that define what an expression after them uses.)"""
    if filename is None:
        filename = py_str("<string>")
    tree = compile(code, filename, "exec", ast.PyCF_ONLY_AST)
    last_expr = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
    exec_code = compile(tree, filename, "exec", flags)
    eval_code = None if last_expr is None else compile(ast.Expression(last_expr.value), filename, "eval", flags)
    return exec_code, eval_code


class TopLevelAwaiter(object):
    """Runs code that uses await outside of a function, as notebooks and 'python -m asyncio' do, in an event loop that all of
    the code entered in the interpreter shares (so that e.g. one input can await a task that another one started)."""

    def __init__(self):
        self.loop = None

    @staticmethod
    def compile_flags():
        """Get the flags to compile code with to allow it to use await outside of a function."""
        # (code can't wait for an event loop to finish something from inside of one that's already running)
        asyncio = sys.modules.get("asyncio")
        if not PY38 or asyncio is not None and asyncio._get_running_loop() is not None:
            return 0
        return getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0)

    def run(self, run_func, code, in_vars):
        """Run the given code object with run_func (exec or eval), waiting for it if it uses await."""
        if not PY38 or not code.co_flags & inspect.CO_COROUTINE:
            return run_func(code, in_vars)
        import asyncio
        if self.loop is None:
            self.loop = asyncio.new_event_loop()
            atexit.register(self.close)
        # (exec would throw away the coroutine)
        task = self.loop.create_task(eval(code, in_vars))
        # (waiting for the task and then getting its result keeps asyncio's own code out of the tracebacks of any errors)
        try:
            self.loop.run_until_complete(asyncio.wait([task]))
        except BaseException as err:
            if not task.done():
                task.cancel()
                self.loop.run_until_complete(asyncio.wait([task]))
                # (where a KeyboardInterrupt stopped the event loop from waiting is only in asyncio's own code)
                if isinstance(err, KeyboardInterrupt):
                    raise err.with_traceback(None)
            # (mark what's being raised as seen, so that asyncio doesn't also say that nothing ever looked at it)
            elif not task.cancelled():
                task.exception()
            raise
        return task.result()

    def close(self):
        """Cancel whatever is still running, as asyncio.run does, and close the event loop."""
        import asyncio
        loop, self.loop = self.loop, None
        try:
            tasks = asyncio.all_tasks(loop)
            for task in tasks:
                task.cancel()
            if tasks:
                loop.run_until_complete(asyncio.wait(tasks))
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            loop.close()


top_level_awaiter = TopLevelAwaiter()


def interpret(code, in_vars, filename=None, ignore_warnings=False):
    """Execute the given code, displaying and returning the value of the expression at the end of it, if there is one
    (and ignoring the warnings Python's compiler gives for the code, if ignore_warnings)."""
    if filename is not None:
        filename = register_code(code, filename)
    with ignoring_compile_warnings(ignore_warnings):
        exec_code, eval_code = compile_exec_and_eval(code, filename, top_level_awaiter.compile_flags())
    top_level_awaiter.run(_coconut_exec, exec_code, in_vars)
    if eval_code is not None:
        result = top_level_awaiter.run(eval, eval_code, in_vars)
        display_value(result)
        return result


class BrokenProcessPoolException(BaseCoconutException):
    """The error for when one of the processes that --jobs uses dies."""


@contextmanager
def handling_broken_process_pool(get_paths):
    """Handle BrokenProcessPool error, where get_paths() gets the paths of the files that were being compiled."""
    if sys.version_info < (3, 3):
        yield
    else:
        from concurrent.futures.process import BrokenProcessPool
        try:
            yield
        except BrokenProcessPool:
            logger.log_exc()
            paths = ["'" + path + "'" for path in get_paths()]
            raise BrokenProcessPoolException(
                "broken process pool"
                + (" while compiling " + ("one of " if len(paths) > 1 else "") + ", ".join(paths) if paths else "")
                + " (if this is due to running out of memory, try re-running with fewer '--jobs'; if this is due to a stack overflow, you may be able to fix by re-running with a larger '--stack-size'; otherwise try disabling multiprocessing with '--jobs 0')"
            )


def imports_block_threads():
    """Whether other threads would have to wait for an import that's in progress (such as one that's running this from an import
    hook) to do anything that looks up a module, even one that's already been imported. That includes pickling functions and
    classes, so waiting for something that --jobs does in another thread would then wait forever."""
    # (Python 3 only makes looking up modules that have already been imported wait on PyPy below 3.10)
    if PY310 or not (PY2 or PYPY):
        return False
    try:
        import _imp as imp
    except ImportError:
        import imp
    return imp.lock_held()


def kill_children():
    """Terminate all child processes."""
    psutil = get_psutil()
    if psutil is None:
        logger.warn(
            "missing psutil; --jobs may not properly terminate",
            extra="run '{python} -m pip install psutil' to fix".format(python=sys.executable),
        )
    else:
        parent = psutil.Process()
        # multiprocessing's resource tracker, which ignores SIGTERM, has to be left alone: it still gets used as what's left of
        #  multiprocessing's pools is cleaned up, and exits by itself once we have
        tracker_name = "resource_tracker" if sys.version_info >= (3, 8) else "semaphore_tracker"
        resource_tracker = getattr(sys.modules.get("multiprocessing." + tracker_name), "_" + tracker_name, None)
        resource_tracker_pid = getattr(resource_tracker, "_pid", None)
        # keep going for a few rounds in case any children get respawned (e.g. by a
        #  multiprocessing pool), but don't loop forever, in case that never stops
        for _ in range(kill_children_max_rounds):
            children = [child for child in parent.children(recursive=True) if child.pid != resource_tracker_pid]
            if not children:
                break
            for child in children:
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass  # process is already dead, so do nothing
            # waiting also reaps zombie children, which would otherwise still show up
            _, still_alive = psutil.wait_procs(children, timeout=kill_children_timeout)
            for child in still_alive:
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
            psutil.wait_procs(still_alive, timeout=kill_children_timeout)


def splitname(path):
    """Split a path into a directory, name, and extensions."""
    dirpath, filename = os.path.split(path)
    # we don't use os.path.splitext here because we want all extensions,
    #  not just the last, to be put in exts
    name, exts = filename.split(os.extsep, 1)
    return dirpath, name, exts


def compile_file_cached(path):
    """Compile the Python file at path, caching its bytecode next to it as Python does for the modules it imports
    (see compile_cached), so that files with big headers (as files Coconut compiles on their own have) aren't compiled
    every time they're run. Requires Python 3.7+ (for hash-based .pyc files)."""
    with open(path, "rb") as opened:
        source = opened.read()
    try:
        cache_path = importlib.util.cache_from_source(path)
    except Exception:
        logger.log_exc()
        cache_path = None
    return compile_cached(source, path, cache_path, dont_inherit=True)


running_path = None  # the path to the file that's being run as __main__, if any (since __file__ leaves out __coconut_cache__)


@contextmanager
def setting_running_path(path):
    """Set running_path while running the given file."""
    global running_path
    old_running_path, running_path = running_path, path
    try:
        yield
    finally:
        running_path = old_running_path


def run_file(path):
    """Run a module from a path and return its variables."""
    if PY26:
        dirpath, name, _ = splitname(path)
        found = imp.find_module(name, [dirpath])
        module = imp.load_module(py_str("__main__"), *found)
        return vars(module)
    elif PY37:
        # run the file as runpy.run_path(path, run_name="__main__") would, but with its bytecode cached
        code = compile_file_cached(path)
        module = types.ModuleType(py_str("__main__"))
        module.__dict__.update({
            "__file__": path,
            "__cached__": None,
            "__loader__": None,
            "__package__": "",
            "__spec__": None,
        })
        # (if it's already been imported, as it has been if we compiled in parallel, multiprocessing has its own name for the main module,
        #  which is what's in the pickles of anything from it that processes that weren't forked send back)
        main_names = ["__main__"] + ["__mp_main__"] * ("__mp_main__" in sys.modules)
        old_mains = [(name, sys.modules.get(name)) for name in main_names]
        old_argv0 = sys.argv[0] if sys.argv else None
        for name in main_names:
            sys.modules[name] = module
        if sys.argv:
            sys.argv[0] = path
        try:
            exec(code, module.__dict__)
        finally:
            for name, old_main in old_mains:
                if old_main is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = old_main
            if sys.argv:
                sys.argv[0] = old_argv0
        return module.__dict__.copy()
    else:
        # (the name has to be a str, since on Python 2, cPickle can't import the module of a class defined in it
        #  when that module's name, which the class's __module__ is set from, is unicode)
        return runpy.run_path(path, run_name=py_str("__main__"))


def interrupt_thread(thread, exctype=OSError):
    """Attempt to interrupt the given thread."""
    if not CPYTHON:
        return False
    if thread is None or not thread.is_alive():
        return True
    import ctypes
    tid = ctypes.c_long(thread.ident)
    res = ctypes.pythonapi.PyThreadState_SetAsyncExc(
        tid,
        ctypes.py_object(exctype),
    )
    if res == 0:
        return False
    elif res == 1:
        return True
    else:
        ctypes.pythonapi.PyThreadState_SetAsyncExc(tid, None)
        return False


def readline_to_queue(file_obj, q):
    """Read a line from file_obj and put it in the queue."""
    if not is_empty_pipe(file_obj, False):
        try:
            q.put(file_obj.readline())
        except OSError:
            pass


def call_output(cmd, stdin=None, encoding_errors="replace", color=None, **kwargs):
    """Run command and read output."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.PIPE, **kwargs)

    stdout_q = queue.Queue()
    stderr_q = queue.Queue()

    if not use_fancy_call_output:
        raw_stdout, raw_stderr = p.communicate(stdin)
        stdout_q.put(raw_stdout)
        stderr_q.put(raw_stderr)
        stdin = None

    if stdin is not None:
        logger.log_prefix("STDIN < ", stdin.rstrip())
        p.stdin.write(stdin)

    # list for mutability
    stdout_t_obj = [None]
    stderr_t_obj = [None]

    stdout, stderr, retcode = [], [], None
    checking_stdout = True  # alternate between stdout and stderr
    try:
        while (
            retcode is None
            or not stdout_q.empty()
            or not stderr_q.empty()
            or not is_empty_pipe(p.stdout, True)
            or not is_empty_pipe(p.stderr, True)
        ):
            if checking_stdout:
                proc_pipe = p.stdout
                sys_pipe = sys.stdout
                q = stdout_q
                t_obj = stdout_t_obj
                log_func = logger.log_stdout
                out_list = stdout
            else:
                proc_pipe = p.stderr
                sys_pipe = sys.stderr
                q = stderr_q
                t_obj = stderr_t_obj
                log_func = logger.log
                out_list = stderr

            retcode = p.poll()

            if (
                retcode is None
                or not is_empty_pipe(proc_pipe, True)
            ):
                if t_obj[0] is None or not t_obj[0].is_alive():
                    t_obj[0] = threading.Thread(target=readline_to_queue, args=(proc_pipe, q))
                    t_obj[0].daemon = True
                    t_obj[0].start()

                t_obj[0].join(timeout=call_timeout)

            try:
                raw_out = q.get(block=False)
            except queue.Empty:
                raw_out = None

            out = raw_out.decode(get_encoding(sys_pipe), encoding_errors) if raw_out else ""
            if WINDOWS:
                # (writing these out again would otherwise add another \r to each)
                out = out.replace("\r\n", "\n")

            if out:
                log_func(out, color=color, end="")
                out_list.append(out)

            checking_stdout = not checking_stdout
    finally:
        interrupt_thread(stdout_t_obj[0])
        interrupt_thread(stderr_t_obj[0])

    return "".join(stdout), "".join(stderr), retcode


def run_cmd(cmd, show_output=True, raise_errs=True, **kwargs):
    """Run a console command.

    When show_output=True, prints output and returns exit code, otherwise returns output.
    When raise_errs=True, raises a subprocess.CalledProcessError if the command fails.
    """
    internal_assert(cmd and isinstance(cmd, list), "console commands must be passed as non-empty lists")
    if hasattr(shutil, "which"):
        cmd[0] = shutil.which(cmd[0]) or cmd[0]
    logger.log_cmd(cmd)
    try:
        if show_output and raise_errs:
            return subprocess.check_call(cmd, **kwargs)
        elif show_output:
            return subprocess.call(cmd, **kwargs)
        else:
            stdout, stderr, retcode = call_output(cmd, **kwargs)
            output = stdout + stderr
            if retcode and raise_errs:
                raise subprocess.CalledProcessError(retcode, cmd, output=output)
            return output
    except OSError:
        logger.log_exc()
        if raise_errs:
            raise subprocess.CalledProcessError(oserror_retcode, cmd)
        elif show_output:
            return oserror_retcode
        else:
            return ""


def is_link_to(link_path, linked_dir):
    """Whether the given path is a symbolic link to the given directory."""
    if not os.path.islink(link_path):
        return False
    try:
        return os.path.samefile(link_path, linked_dir)
    except OSError:
        # (what it links to might not exist anymore)
        return False


def move_onto(path, new_path):
    """Move the given file or symbolic link to new_path, replacing the one that's there (if any) in one step where possible."""
    if WINDOWS and PY2:
        try:
            os.unlink(new_path)
        except OSError:
            if os.path.lexists(new_path):
                raise
    getattr(os, "replace", os.rename)(path, new_path)


def link_stubs(stub_dir, installed_dir, temp_path):
    """Make installed_dir a symbolic link to stub_dir, making the link at temp_path first. Return whether it is one now, since
    links can't always be made on Windows."""
    if is_link_to(installed_dir, stub_dir):
        return True
    if WINDOWS and PY2:
        return False
    try:
        if PY2:
            os.symlink(stub_dir, temp_path)
        else:
            os.symlink(stub_dir, temp_path, target_is_directory=True)
    except OSError:
        logger.log_exc()
        return False
    try:
        if os.path.isdir(installed_dir) and not os.path.islink(installed_dir):
            # it was copied, so move the copy out of the way (if another process hasn't already) before deleting it
            old_dir = temp_path + "_old"
            os.rename(installed_dir, old_dir)
            if os.path.islink(old_dir):
                os.unlink(old_dir)
            else:
                # (another process that was copying a file into it when it got moved can still add that)
                for _ in range(install_stubs_attempts):
                    shutil.rmtree(old_dir, ignore_errors=True)
                    if not os.path.exists(old_dir):
                        break
                    time.sleep(install_stubs_retry_interval)
        if WINDOWS:
            # (a link to a directory can't be replaced in one step there, so one that another process already made stays, since that
            #  process could be using it, and if one's made right after this, renaming fails, and install_stubs tries again)
            if is_link_to(installed_dir, stub_dir):
                return True
            if os.path.islink(installed_dir):
                os.unlink(installed_dir)
            os.rename(temp_path, installed_dir)
        else:
            move_onto(temp_path, installed_dir)
    finally:
        if os.path.islink(temp_path):
            os.unlink(temp_path)
    return True


def copy_stubs(stub_dir, installed_dir, temp_path):
    """Make installed_dir a copy of stub_dir by copying only the files that have changed, each to temp_path first, and removing the
    ones that aren't in stub_dir anymore, so that what another process is reading or copying is always there."""
    if is_link_to(installed_dir, stub_dir):
        # (another process that can make links made it one)
        return
    if os.path.islink(installed_dir):
        os.unlink(installed_dir)
    for dirpath, dirnames, filenames in os.walk(stub_dir):
        # (type checkers don't need Coconut's tests, which something could be compiling right now)
        dirnames[:] = [name for name in dirnames if name not in ("__pycache__", "tests")]
        installed_dirpath = os.path.normpath(os.path.join(installed_dir, os.path.relpath(dirpath, stub_dir)))
        ensure_dir(installed_dirpath, required=True)
        for name in filenames:
            path, installed_path = os.path.join(dirpath, name), os.path.join(installed_dirpath, name)
            if not os.path.isfile(installed_path) or not filecmp.cmp(path, installed_path):
                try:
                    shutil.copy2(path, temp_path)
                    move_onto(temp_path, installed_path)
                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)
        for name in os.listdir(installed_dirpath):
            installed_path = os.path.join(installed_dirpath, name)
            # (another process could make installed_dir a link to stub_dir at any time, even right after this, so this must never
            #  delete anything that's also in stub_dir, including what isn't copied, since that would delete it from there)
            if name != "__pycache__" and not os.path.lexists(os.path.join(dirpath, name)):
                if os.path.isdir(installed_path):
                    shutil.rmtree(installed_path)
                else:
                    os.remove(installed_path)


def install_stubs():
    """Link (or, where that isn't possible, copy) Coconut's stubs into installed_stub_dir for type checkers to use. Other processes
    can be doing the same thing or using the stubs at the same time, so only what isn't already right gets changed."""
    if os.path.islink(installed_stub_dir):
        os.unlink(installed_stub_dir)
    ensure_dir(installed_stub_dir, required=True)
    # (next to installed_stub_dir, since type checkers look at what's in there)
    temp_path = installed_stub_dir + "." + str(os.getpid()) + "." + str(threading.current_thread().ident) + ".tmp"
    for stub_name in stub_dir_names:
        stub_dir, installed_dir = os.path.join(base_stub_dir, stub_name), os.path.join(installed_stub_dir, stub_name)
        for attempts_left in reversed(range(install_stubs_attempts)):
            try:
                if not link_stubs(stub_dir, installed_dir, temp_path):
                    copy_stubs(stub_dir, installed_dir, temp_path)
                break
            except (OSError, IOError):
                # (another process could have changed it in between, or be reading it on Windows)
                if not attempts_left:
                    raise
                logger.log_exc()
                time.sleep(install_stubs_retry_interval)
    return installed_stub_dir


def set_env_var(name, value):
    """Universally set an environment variable."""
    os.environ[py_str(name)] = py_str(value)


def set_mypy_path(ensure_stubs=True):
    """Put Coconut stubs in MYPYPATH."""
    if ensure_stubs:
        install_stubs()
    # mypy complains about the path if we don't use / over \
    install_dir = installed_stub_dir.replace(os.sep, "/")
    original = os.getenv(mypy_path_env_var)
    if original is None:
        new_mypy_path = install_dir
    elif not original.startswith(install_dir):
        new_mypy_path = install_dir + os.pathsep + original
    else:
        new_mypy_path = None
    if new_mypy_path is not None:
        set_env_var(mypy_path_env_var, new_mypy_path)
    logger.log_func(lambda: (mypy_path_env_var, "=", os.getenv(mypy_path_env_var)))
    return install_dir


def update_pyright_config(python_version=None):
    """Save an updated pyrightconfig.json."""
    stubs_dir = install_stubs()
    old_contents = None
    if os.path.exists(pyright_config_file):
        with univ_open(pyright_config_file, "r") as config_file:
            old_contents = config_file.read()
        try:
            config = json.loads(old_contents)
        except ValueError:
            raise CoconutException("invalid JSON syntax in " + repr(pyright_config_file))
    else:
        config = extra_pyright_args.copy()
    if "extraPaths" not in config:
        config["extraPaths"] = []
    if stubs_dir not in config["extraPaths"]:
        config["extraPaths"].append(stubs_dir)
    if python_version is not None:
        config["pythonVersion"] = python_version
    contents = json.dumps(config, indent=tabideal)
    if contents != old_contents:
        # (another process could be reading it, or doing this too)
        write_atomically(pyright_config_file, contents)
    return pyright_config_file


def is_empty_pipe(pipe, default=None):
    """Determine if the given pipe file object is empty."""
    if pipe.closed:
        return True
    try:
        if not WINDOWS:
            return not select([pipe], [], [], 0)[0]
        # (on Windows, select only works on sockets)
        elif not PY2:
            import _winapi
            import msvcrt
            try:
                return not _winapi.PeekNamedPipe(msvcrt.get_osfhandle(pipe.fileno()), 0)[0]
            except BrokenPipeError:
                # (everything that was written to it has been read, and nothing has it open to write anything else)
                return True
    except Exception:
        # (such as if it isn't really a pipe)
        logger.log_exc()
    return default


def stdin_readable():
    """Determine whether stdin has any data to read."""
    # in the browser (Pyodide), nothing can be piped in, select always says there's something to read,
    #  and reading stdin either asks the user for input or blocks forever
    if sys.platform == "emscripten":
        return False
    # nothing is piped into a terminal (as Windows, where select doesn't work on stdin, already assumes below), even
    #  when something has already been typed into it, which select says is there to read
    if isatty(sys.stdin, default=False):
        return False
    stdin_is_empty = is_empty_pipe(sys.stdin)
    if stdin_is_empty is not None:
        return not stdin_is_empty
    # by default assume not readable
    return not isatty(sys.stdin, default=True)


def set_recursion_limit(limit):
    """Set the Python recursion limit."""
    if limit < minimum_recursion_limit:
        raise CoconutException("--recursion-limit must be at least " + str(minimum_recursion_limit))
    sys.setrecursionlimit(limit)


def _raise_ValueError(msg):
    """Raise ValueError(msg)."""
    raise ValueError(msg)


def can_parse(argparser, args):
    """Determines if argparser can parse args."""
    old_error_method = argparser.error
    argparser.error = _raise_ValueError
    try:
        argparser.parse_args(args)
    except ValueError:
        return False
    else:
        return True
    finally:
        argparser.error = old_error_method


def subpath(path, base_path):
    """Check if path is a subpath of base_path."""
    path = fixpath(path)
    base_path = fixpath(base_path)
    return path == base_path or path.startswith(base_path + os.sep)


def invert_mypy_arg(arg):
    """Convert --arg into --no-arg or equivalent."""
    if arg.startswith("--no-"):
        return "--" + assert_remove_prefix(arg, "--no-")
    elif arg.startswith("--allow-"):
        return "--disallow-" + assert_remove_prefix(arg, "--allow-")
    elif arg.startswith("--disallow-"):
        return "--allow-" + assert_remove_prefix(arg, "--disallow-")
    elif arg.startswith("--"):
        return "--no-" + assert_remove_prefix(arg, "--")
    else:
        return None


def run_until(should_stop, args, **kwargs):
    """Like subprocess.run(args, **kwargs), but once should_stop() is true, stops what it's running and returns None.
    Only works on Python 3."""
    with subprocess.Popen(args, **kwargs) as proc:
        try:
            while not should_stop():
                try:
                    stdout, stderr = proc.communicate(timeout=watch_interval)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    # (a Ctrl-C at the terminal also goes to the process, which can end before should_stop() is true)
                    if proc.returncode in (-signal.SIGINT, windows_interrupted_retcode):
                        return None
                    return subprocess.CompletedProcess(args, proc.returncode, stdout, stderr)
            return None
        finally:
            if proc.poll() is None:
                proc.kill()


def wait_for_event(event):
    """Wait for the given threading.Event to be set while still letting KeyboardInterrupts through (which a wait with no
    timeout blocks on Python 2)."""
    while not event.is_set():
        event.wait(thread_join_interval)


def run_with_stack_size(stack_kbs, func, args=(), kwargs=None, on_interrupt=None):
    """Run func(*args, **kwargs) with a stack of the given size in KBs. Since func then runs in a thread other than the
    main thread, which is the only one that gets KeyboardInterrupts, on a KeyboardInterrupt this calls on_interrupt(),
    which should return whether it passed it on to func (if it didn't, this stops waiting for func and raises it)."""
    if stack_kbs < min_stack_size_kbs:
        raise CoconutException("--stack-size must be at least " + str(min_stack_size_kbs) + " KB")
    if kwargs is None:
        kwargs = {}
    old_stack_size = threading.stack_size(stack_kbs * kilobyte)
    out = []
    # (rather than joining the thread, this waits for it to say it's done, since on Python 3.9 to 3.12 a
    #  KeyboardInterrupt that interrupts joining a thread marks it as finished even though it's still running)
    done = threading.Event()

    def run_func():
        try:
            out.append((True, func(*args, **kwargs)))
        except BaseException as err:
            out.append((False, err))
        finally:
            done.set()
    thread = threading.Thread(target=run_func)
    # (so that the thread doesn't keep the process running if we stop waiting for it below)
    thread.daemon = True
    thread.start()
    try:
        wait_for_event(done)
    except KeyboardInterrupt:
        if on_interrupt is None or not on_interrupt():
            raise
        wait_for_event(done)
    logger.log("Stack size used:", old_stack_size, "->", stack_kbs * kilobyte)
    internal_assert(len(out) == 1, "invalid threading results", out)
    returned, result = out[0]
    if not returned:
        raise result
    return result


def stdin_is_tty():
    """Determine whether stdin is an interactive terminal."""
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (ValueError, OSError):  # e.g. if stdin is closed
        return False


def proc_run_args(args=()):
    """Process args to use for coconut-run or the import hook."""
    args = list(args)
    for run_arg in coconut_base_run_args:
        run_arg_name = run_arg.split("=", 1)[0]
        if not any(arg.startswith(run_arg_name) for arg in args):
            args.append(run_arg)
    return args


def get_run_module_and_argv(args):
    """If args starts with -m/--module, return (module, the args after the module), else None."""
    if not args:
        return None
    arg = args[0]
    if arg in ("-m", "--module"):
        if len(args) < 2:
            return None  # let argparse report the missing module
        return args[1], args[2:]
    if arg.startswith("--module="):
        return arg[len("--module="):], args[1:]
    if arg.startswith("-m") and not arg.startswith("--"):
        return arg[len("-m"):], args[1:]
    return None


def find_module_source(module, search_dirs):
    """Find the source path to compile to be able to run the given module with python -m.

    That's the module's top-level package (so that its relative imports work), or the module
    itself if it isn't in a package. Returns None for a Python module with no Coconut source
    and raises CoconutException if the module can't be found in search_dirs."""
    parts = module.split(".")
    if not all(parts):
        raise CoconutException("invalid module name " + repr(module))
    module_exts = code_exts + (comp_ext,)
    for search_dir in search_dirs:
        module_path = os.path.join(search_dir, *parts)
        module_file = None
        for ext in module_exts:
            if os.path.isfile(module_path + ext):
                module_file = module_path + ext
                break
        # like Python, prefer a regular package over a module, but a module over a namespace package
        is_package = os.path.isdir(module_path) and (
            module_file is None
            or any(os.path.isfile(os.path.join(module_path, "__init__" + ext)) for ext in module_exts)
        )
        if is_package or module_file is not None:
            if is_package or len(parts) > 1:
                return os.path.join(search_dir, parts[0])
            elif os.path.splitext(module_file)[1] in code_exts:
                return module_file
            else:
                return None
    raise CoconutException(
        "could not find module " + repr(module),
        extra="-m/--module looks for modules in the current directory and sys.path, just like 'python -m'",
    )


def get_python_lib():
    """Get current Python lib location."""
    # these are expensive, so should only be imported here
    if PY32:
        from sysconfig import get_path
        python_lib = get_path("purelib")
    else:
        from distutils import sysconfig
        python_lib = sysconfig.get_python_lib()
    return fixpath(python_lib)


def import_coconut_header():
    """Import the coconut.__coconut__ header.
    This is expensive, so only do it here."""
    try:
        from coconut import __coconut__
        return __coconut__
    except ImportError:
        # fixes an issue where, when running from the base coconut directory,
        #  the base coconut directory is treated as a namespace package
        try:
            from coconut.coconut import __coconut__
        except ImportError:
            __coconut__ = None
        if __coconut__ is not None:
            return __coconut__
        else:
            raise  # the original ImportError, since that's the normal one


# -----------------------------------------------------------------------------------------------------------------------
# CLASSES:
# -----------------------------------------------------------------------------------------------------------------------

class Prompt(object):
    """Manages prompting for code on the command line."""
    # config options
    multiline = prompt_multiline
    vi_mode = prompt_vi_mode
    wrap_lines = prompt_wrap_lines
    history_search = prompt_history_search

    # default values
    session = None
    _style = None
    style_set = False
    history = None
    runner = None
    lexer = None
    suggester = True if prompt_use_suggester else None
    needs_more_input = None
    get_next_indent = None
    editing_options = None

    def __init__(self, setup_now=False):
        """Set up the prompt (which only loads prompt_toolkit once it's used, unless setup_now)."""
        if setup_now:
            self.setup()

    @property
    def style(self):
        """The pygments style to highlight input with, or None for no highlighting.

        Unless a style has been set, getting it loads prompt_toolkit and the default style, so that code that wraps
        input (e.g. editors' interpreter integrations) sees the style that input will use."""
        if not self.style_set:
            self.load()
        return self._style

    @style.setter
    def style(self, style):
        self._style = style

    def load(self):
        """Load prompt_toolkit and set the default style and history file (unless they've been set already)."""
        if load_prompt_toolkit():
            if not self.style_set:
                self.set_style(os.getenv(style_env_var, default_style))
            if self.history is None:
                self.set_history_file(prompt_histfile)
        elif not self.style_set:
            self.style = None
        return prompt_toolkit is not None

    def setup(self):
        """Actually initialize the underlying Prompt.
        We do this lazily since it's expensive."""
        if not self.load():
            return
        if self.lexer is None and should_use_color(sys.stdout):
            self.lexer = PygmentsLexer(CoconutLexer)
        if self.suggester is True:
            self.suggester = AutoSuggestFromHistory()

    def set_style(self, style):
        """Set pygments syntax highlighting style."""
        self.style_set = True
        if style == "none":
            self.style = None
        elif not load_prompt_toolkit():
            raise CoconutException("syntax highlighting requires prompt_toolkit (run 'pip install -U prompt_toolkit' to fix)")
        elif style == "list":
            logger.print("Coconut Styles: none, " + ", ".join(pygments.styles.get_all_styles()))
            sys.exit(0)
        # (checking pygments' own styles first, since get_all_styles looks through every installed package for plugins)
        elif style in getattr(pygments.styles, "STYLE_MAP", ()) or style in pygments.styles.get_all_styles():
            self.style = style
        else:
            raise CoconutException("unrecognized pygments style", style, extra="use '--style list' to show all valid styles")

    def set_history_file(self, path):
        """Set path to history file. Pass empty string for in-memory history."""
        if path:
            self.history = prompt_toolkit.history.FileHistory(fixpath(path))
        else:
            self.history = prompt_toolkit.history.InMemoryHistory()

    def clear_screen(self):
        """Clear the terminal, and return whether that's possible."""
        if not self.uses_prompt_toolkit() or is_dumb_terminal():
            return False
        from prompt_toolkit.shortcuts import clear
        clear()
        return True

    def add_to_history(self, code):
        """Add the given input to the history, if there is one."""
        if self.uses_prompt_toolkit():
            # prompt_toolkit v2
            if hasattr(self.history, "append_string"):
                self.history.append_string(code)
            # prompt_toolkit v1
            else:
                self.history.append(code)

    def set_runner(self, runner):
        """Specify the runner from which to extract completions."""
        self.runner = runner

    def set_input_checkers(self, needs_more_input, get_next_indent):
        """Specify the functions that input with several lines uses (see coconut.command.editing.get_key_bindings)."""
        self.needs_more_input = needs_more_input
        self.get_next_indent = get_next_indent

    @property
    def edits_multiline(self):
        """Whether input with several lines is edited as a whole, with Enter only submitting it once it's complete, rather than
        prompted for one line at a time (as it always is without prompt_toolkit 2 or on terminals that can't move the cursor)."""
        return (
            bool(self.multiline)
            and self.needs_more_input is not None
            and self.uses_prompt_toolkit()
            and editing is not None
            and not is_dumb_terminal()
        )

    def get_completer(self, more=False):
        """Get the autocompleter to use."""
        internal_assert(self.runner is not None, "Prompt.set_runner must be called before Prompt.prompt")
        return CoconutCompleter(self.runner.vars, in_block=more)

    def input(self, more=False):
        """Prompt for code input."""
        sys.stdout.flush()
        if more:
            msg = more_prompt
        else:
            msg = main_prompt
        if self.uses_prompt_toolkit():
            internal_assert(prompt_toolkit is not None, "without prompt_toolkit cannot highlight style", self.style)
            try:
                return self.prompt(msg, more)
            except EOFError:
                raise  # issubclass(EOFError, Exception), so we have to do this
            except (Exception, AssertionError):
                self.stop_using_prompt_toolkit()
        return input(msg)

    def uses_prompt_toolkit(self):
        """Whether input uses prompt_toolkit (which it only does when actually reading from a terminal)."""
        return stdin_is_tty() and self.load() and self.style is not None

    def stop_using_prompt_toolkit(self, err=None):
        """Report the error (the current one, or err) that prompting for input with prompt_toolkit ran into, and
        switch to --style none."""
        logger.print_exc(err)
        logger.show_sig("Syntax highlighting failed; switching to --style none.")
        self.style = None

    def prepare(self):
        """Do everything input will do before it prompts for input (load prompt_toolkit, set up the prompt, and create its
        session), so that the first prompt can come up right away once other things have been started (see
        Command.start_running). Any error is left for input to report (when it runs into it again)."""
        try:
            if self.uses_prompt_toolkit():
                self.setup()
                self.get_prompt_func()
        except (Exception, AssertionError):
            logger.log_exc()

    def get_prompt_func(self):
        """Get prompt_toolkit's function for prompting for input (creating its session, if it hasn't been yet)."""
        try:
            # prompt_toolkit v2
            if self.session is None:
                self.session = prompt_toolkit.PromptSession(history=self.history)
            return self.session.prompt
        except AttributeError:
            # prompt_toolkit v1
            return partial(prompt_toolkit.prompt, history=self.history)

    def prompt(self, msg, more=False):
        """Get input using prompt_toolkit."""
        self.setup()
        prompt = self.get_prompt_func()
        kwargs = {}
        if self.edits_multiline:
            if self.editing_options is None:
                self.editing_options = editing.get_editing_options(self.needs_more_input, self.get_next_indent)
            kwargs = self.editing_options
        return prompt(
            msg,
            vi_mode=self.vi_mode,
            wrap_lines=self.wrap_lines,
            enable_history_search=self.history_search,
            lexer=self.lexer,
            style=style_from_pygments_cls(
                pygments.styles.get_style_by_name(self.style),
            ),
            completer=self.get_completer(more),
            auto_suggest=self.suggester,
            **kwargs
        )


class Runner(object):
    """Compiled Python executor."""

    def __init__(self, comp=None, exit=sys.exit, store=False, path=None):
        """Create the executor."""
        from coconut.api import auto_compilation, _use_coconut_breakpoint_by_default
        auto_compilation(on=interpreter_uses_auto_compilation, args=comp.get_cli_args() if comp else None)
        _use_coconut_breakpoint_by_default(on=interpreter_uses_coconut_breakpoint)
        self.exit = exit
        # run code in a real __main__ module (installed while running code) so that things
        #  defined in it can be pickled (e.g. for process_map) and found by name like normal
        self.main_module = types.ModuleType(py_str("__main__"))
        self.main_module.__dict__.update(self.build_vars(path, init=True))
        self.stored = [] if store else None
        # running the header in our vars is slow, so it's put off until they're needed (see run_header),
        #  which they aren't for just running a file (as coconut-run does), since files have their own headers
        self.header_comp = comp
        self.file_vars = {}
        if comp is not None and self.stored is not None:
            self.store(comp.getheader("package:0"))

    @property
    def vars(self):
        """The variables code is run in, with the header run in them."""
        self.run_header()
        return self.main_module.__dict__

    @property
    def has_run_header(self):
        """Whether the header has been run in our vars."""
        return self.header_comp is None

    def run_header(self):
        """Run the header in our vars, if it hasn't been run yet."""
        if self.header_comp is not None:
            comp, self.header_comp = self.header_comp, None
            self.run(comp.getheader("code"), use_eval=False, store=False, cache_name=interpreter_header_cache_name)
            self.fix_pickle()
            # (comp may be a stand-in that only creates the compiler once it's needed)
            self.main_module.__dict__[interpreter_compiler_var] = getattr(comp, "compiler", comp)
            # the variables of files that were run before the header take precedence over it
            self.main_module.__dict__.update(self.file_vars)
            self.file_vars = {}

    @staticmethod
    def build_vars(path=None, init=False):
        """Build initial vars."""
        init_vars = {
            # (a str, as in run_file, so that things defined in it can be pickled on Python 2)
            "__name__": py_str("__main__"),
            "__package__": None,
            "reload": reload,
        }
        # (code that isn't from a file doesn't have a __file__ in Python, and inspect can't handle one that's None)
        if path is not None:
            init_vars["__file__"] = fixpath(path)
        if init:
            # put reserved_vars in for auto-completion purposes only at the very beginning
            for var in reserved_vars:
                # but don't override any default Python built-ins
                if var not in dir(builtins):
                    init_vars[var] = None
        return init_vars

    @contextmanager
    def using_main_module(self, main_module=None):
        """Install our __main__ module (or the given one) in sys.modules while running code in it."""
        old_main = sys.modules.get("__main__")
        sys.modules["__main__"] = self.main_module if main_module is None else main_module
        try:
            yield
        finally:
            if old_main is None:
                sys.modules.pop("__main__", None)
            else:
                sys.modules["__main__"] = old_main

    def store(self, line):
        """Store a line."""
        if self.stored is not None:
            self.stored.append(line)

    def fix_pickle(self):
        """Fix pickling of Coconut header objects."""
        __coconut__ = import_coconut_header()
        header_vars = set(dir(__coconut__))
        for var in self.vars:
            if not var.startswith("__") and var in header_vars and var not in must_use_specific_target_builtins:
                cur_val = self.vars[var]
                static_val = getattr(__coconut__, var)
                if getattr(cur_val, "__doc__", None) == getattr(static_val, "__doc__", None):
                    self.vars[var] = static_val

    @contextmanager
    def handling_errors(self, all_errors_exit=False, on_error=None):
        """Handle execution errors."""
        try:
            yield
        except SystemExit as err:
            self.exit(err.code)
        except BaseException:
            etype, value, tb = sys.exc_info()
            while True:
                # (_coconut_exec is a function on Python 2)
                if tb is None or not (
                    subpath(tb.tb_frame.f_code.co_filename, base_dir)
                    or tb.tb_frame.f_code.co_name == "_coconut_exec"
                ):
                    break
                tb = tb.tb_next
            logger.print_exception(etype, value, tb)
            # (as Python's interpreter does, for post-mortem debugging)
            sys.last_type, sys.last_value, sys.last_traceback = etype, value, tb
            if sys.version_info >= (3, 12):
                sys.last_exc = value
            if all_errors_exit:
                self.exit(1)
            elif on_error is not None:
                on_error()

    def update_vars(self, global_vars):
        """Add Coconut built-ins to given vars, except for any names that are already in them (other than the ones reserved for Coconut)."""
        for var, val in self.vars.items():
            if var.startswith(reserved_prefix) or var not in global_vars:
                global_vars[var] = val

    def run(self, code, use_eval=False, path=None, all_errors_exit=False, store=True, filename=None, on_error=None, ignore_compile_warnings=False, cache_name=None):
        """Execute Python code.

        If filename is given, the code is run under that filename (instead of <string>),
        such that tracebacks show its lines. If on_error is given, it's called after
        any error that doesn't exit. If ignore_compile_warnings, the warnings Python's
        compiler gives for the code are ignored (for code Coconut already gave them for).
        If cache_name is given (and neither filename nor use_eval is), the code's bytecode
        is cached under that name (see coconut.util.compile_string_cached)."""
        if use_eval is None:
            run_func = partial(interpret, filename=filename, ignore_warnings=ignore_compile_warnings)
        elif use_eval:
            run_func = eval
        else:
            run_func = _coconut_exec
        logger.log("Running {func}()...".format(func="interpret" if use_eval is None else getattr(run_func, "__name__", run_func)))
        start_time = get_clock_time()
        result = None
        with self.handling_errors(all_errors_exit, on_error):
            if use_eval is None:
                run_code = code
            elif filename is None:
                with ignoring_compile_warnings(ignore_compile_warnings):
                    if cache_name is not None and not use_eval:
                        run_code = compile_string_cached(code, cache_name)
                    else:
                        run_code = compile(code, "<string>", "eval" if use_eval else "exec")
            else:
                filename = register_code(code, filename)
                with ignoring_compile_warnings(ignore_compile_warnings):
                    run_code = compile(code, filename, "eval" if use_eval else "exec")
            if path is None:
                with self.using_main_module():
                    result = run_func(run_code, self.vars)
            else:
                # run the file in its own __main__ module, so that, as with code run in
                #  ours, things defined in it can be pickled (e.g. for process_map)
                path_module = types.ModuleType(py_str("__main__"))
                use_vars = path_module.__dict__
                use_vars.update(self.build_vars(path))
                try:
                    with self.using_main_module(path_module):
                        result = run_func(run_code, use_vars)
                finally:
                    self.vars.update(use_vars)
            if store:
                self.store(code)
        logger.log("\tFinished in {took_time} secs.".format(took_time=get_clock_time() - start_time))
        return result

    def run_file(self, path, all_errors_exit=True):
        """Execute a Python file."""
        path = fixpath(path)
        logger.log("Running " + repr(path) + "...")
        with self.handling_errors(all_errors_exit):
            with setting_running_path(path):
                module_vars = run_file(path)
            if self.has_run_header:
                self.vars.update(module_vars)
            else:
                self.file_vars.update(module_vars)
            self.store("from " + splitname(path)[1] + " import *")

    def was_run_code(self, get_all=True):
        """Get all the code that was run."""
        if self.stored is None:
            return ""
        else:
            if get_all:
                self.stored = ["\n".join(self.stored)]
            return self.stored[-1]


class HeldOutput(object):
    """Stands in for sys.stdout or sys.stderr (stream) while thread runs, holding on to what thread writes to it (in
    written, which the stand-ins for both streams share, to keep their order) instead of writing it (see
    BackgroundCall), and passing everything else on to stream."""
    __slots__ = ("stream", "thread", "written")

    def __init__(self, stream, thread, written):
        self.stream = stream
        self.thread = thread
        self.written = written

    def write(self, text):
        if threading.current_thread() is self.thread:
            self.written.append((self.stream, text))
            return len(text)
        return self.stream.write(text)

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        if threading.current_thread() is not self.thread:
            self.stream.flush()

    def __getattr__(self, attr):
        # (not self.stream, which would call this again if stream weren't set)
        return getattr(object.__getattribute__(self, "stream"), attr)


class BackgroundCall(object):
    """Calls func() in a thread of its own (see start) while the thread that started it goes on with other things (e.g.
    bringing up the interpreter's prompt; see Command.start_running), and then (see join and get_result) gives what it
    returned or raises what it raised, as if that thread had called it itself. What it writes to sys.stdout or sys.stderr
    is held back until join, so that it doesn't show up in the middle of what that thread shows. The thread is a daemon
    thread, so that exiting doesn't wait for it."""
    __slots__ = ("thread", "finished", "result", "exc_info", "held_output", "stand_ins")

    def __init__(self, func):
        self.finished = threading.Event()
        self.result = self.exc_info = None
        self.thread = threading.Thread(target=self.call, args=(func,))
        self.thread.daemon = True
        self.held_output = []
        self.stand_ins = []

    def start(self):
        """Start calling func() in the background (raising RuntimeError if a thread can't be started)."""
        for name in ("stdout", "stderr"):
            stream = getattr(sys, name)
            if stream is not None:
                stand_in = HeldOutput(stream, self.thread, self.held_output)
                self.stand_ins.append((name, stand_in))
                setattr(sys, name, stand_in)
        try:
            self.thread.start()
        except BaseException:
            self.release_output()
            raise

    def call(self, func):
        """Call func(), keeping what it returns or raises."""
        try:
            self.result = func()
        except BaseException:
            self.exc_info = sys.exc_info()
        finally:
            self.finished.set()

    def in_thread(self):
        """Whether this is being called from func (in the thread that calls it)."""
        return threading.current_thread() is self.thread

    def is_finished(self):
        """Whether func has returned or raised (without waiting for it)."""
        return self.finished.is_set()

    def result_if_finished(self):
        """What func returned, if it has returned, or else None (without waiting for it)."""
        if self.finished.is_set() and self.exc_info is None:
            return self.result
        return None

    def join(self):
        """Wait for func to return or raise (letting KeyboardInterrupts through, after which it keeps going in the
        background), then write out what it wrote."""
        # (waiting for it to say it's done rather than joining the thread; see run_with_stack_size)
        wait_for_event(self.finished)
        self.release_output()

    def get_result(self):
        """After join, return what func returned or raise what it raised."""
        if self.exc_info is not None:
            # (raising it from here adds this frame to the traceback it was raised with in the thread)
            raise self.exc_info[1]
        return self.result

    def release_output(self):
        """Put back sys.stdout and sys.stderr (unless something else has replaced them since) and write out what func
        wrote to them."""
        for name, stand_in in self.stand_ins:
            if getattr(sys, name) is stand_in:
                setattr(sys, name, stand_in.stream)
        self.stand_ins = []
        # (taking each piece out as it's written, so that none is written twice if this is interrupted and called again)
        while self.held_output:
            stream, text = self.held_output.pop(0)
            stream.write(text)
            stream.flush()


class PendingRunnerVars(object):
    """The variables of the Runner that get_runner() returns, looked up each time they're used (or none, while it
    returns None)."""
    __slots__ = ("get_runner",)

    def __init__(self, get_runner):
        self.get_runner = get_runner

    def __iter__(self):
        runner = self.get_runner()
        return iter(() if runner is None else runner.vars)

    def __getitem__(self, name):
        runner = self.get_runner()
        if runner is None:
            raise KeyError(name)
        return runner.vars[name]


class PendingRunner(object):
    """Stands in for a Runner that's being set up in the background (see Command.start_running) for the prompt, which
    only needs its variables, to complete input (see Prompt.get_completer). They're looked up each time
    they're needed, so that they're completed as soon as the Runner is ready, even in the middle of the first input."""
    __slots__ = ("vars",)

    def __init__(self, get_runner):
        self.vars = PendingRunnerVars(get_runner)


def highten_process():
    """Set the current process to high priority."""
    psutil = get_psutil() if high_proc_prio else None
    if psutil is not None:
        try:
            p = psutil.Process()
            if WINDOWS:
                p.nice(psutil.HIGH_PRIORITY_CLASS)
            else:
                p.nice(-10)
        except Exception:
            logger.log_exc()


def exit_with_parent():
    """Have this process, which another one started to compile files for it, exit once that one has, since if it gets killed, it can't
    stop this one, which would otherwise wait for another file forever."""
    import multiprocessing
    if WINDOWS or multiprocessing.get_start_method() == "forkserver":
        # (os.getppid doesn't change on Windows, and gives the forkserver, which only exits once all of these processes have)
        if not PY38:
            return
        wait_for_parent = multiprocessing.parent_process().join
    else:
        parent_pid = os.getppid()

        # (when forking, the parent's other processes can hold open the pipe that parent_process() waits for)
        def wait_for_parent():
            while os.getppid() == parent_pid:
                time.sleep(parent_check_interval)

    def exit_after_parent():
        wait_for_parent()
        os._exit(1)

    thread = threading.Thread(target=exit_after_parent)
    thread.daemon = True
    thread.start()


class multiprocess_wrapper(pickleable_obj):
    """Wrapper for a method that needs to be multiprocessed."""
    __slots__ = ("base", "method", "stack_size", "rec_limit", "logger", "argv")

    def __init__(self, base, method, stack_size=None, _rec_limit=None, _logger=None, _argv=None):
        """Create new multiprocessable method."""
        self.base = base
        self.method = method
        self.stack_size = stack_size
        self.rec_limit = sys.getrecursionlimit() if _rec_limit is None else _rec_limit
        self.logger = logger.copy() if _logger is None else _logger
        self.argv = sys.argv if _argv is None else _argv

    def __reduce__(self):
        """Pickle for transfer across processes."""
        return (self.__class__, (self.base, self.method, self.stack_size, self.rec_limit, self.logger, self.argv))

    def __call__(self, *args, **kwargs):
        """Call the method."""
        highten_process()
        sys.setrecursionlimit(self.rec_limit)
        logger.copy_from(self.logger)
        sys.argv = self.argv
        func = getattr(self.base, self.method)
        if self.stack_size:
            return run_with_stack_size(self.stack_size, func, args, kwargs)
        else:
            return func(*args, **kwargs)

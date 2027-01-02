#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Coconut's main external API.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import sys
import os.path
import json
import shutil
import codecs
from functools import partial
try:
    from encodings import utf_8
except ImportError:
    utf_8 = None

from coconut.root import _coconut_exec
from coconut.util import override, without_cache_dir, user_cache_sources
from coconut.integrations import embed
from coconut.tracebacks import use_coconut_tracebacks, get_compiled_file_source, read_header_lines  # NOQA
from coconut.terminal import logger
from coconut.exceptions import CoconutException
from coconut.command.command import Command
from coconut.command.cli import cli_version
from coconut.command import util as command_util
from coconut.command.util import proc_run_args, compile_exec_and_eval
# (the compiler is only imported once it's needed, so that running compiled code doesn't have to import it)
from coconut.constants import (
    PY34,
    fixpath,
    version_tag,
    code_exts,
    coconut_kernel_kwargs,
    comp_ext,
    default_use_cache_dir,
    coconut_cache_dir,
    auto_compilation_env_var,
    spawned_main_script,
)
from coconut.project_config import project_config_boundaries, find_project_config

# -----------------------------------------------------------------------------------------------------------------------
# COMMAND:
# -----------------------------------------------------------------------------------------------------------------------

GLOBAL_STATE = None


def get_state(state=True):
    """Get a Coconut state object; True gets a new state, False gets the global state."""
    global GLOBAL_STATE
    if state is None or state is True:
        return Command()
    elif state is False:
        if GLOBAL_STATE is None:
            GLOBAL_STATE = Command()
        return GLOBAL_STATE
    else:
        return state


def cmd(args=None, **kwargs):
    """Process command-line arguments (those that the current program was run with by default)."""
    state = kwargs.pop("state", False)
    cmd_func = kwargs.pop("_cmd_func", "cmd")
    kwargs.setdefault("interact", False)
    if isinstance(args, (str, bytes)):
        args = args.split()
    return getattr(get_state(state), cmd_func)(args, **kwargs)


def cmd_sys(*args, **kwargs):
    """Same as api.cmd() but defaults to --target sys."""
    kwargs["_cmd_func"] = "cmd_sys"
    return cmd(*args, **kwargs)


VERSIONS = {
    "num": VERSION,
    "name": VERSION_NAME,
    "spec": VERSION_STR,
    "tag": version_tag,
    "-v": cli_version,
}


def version(which="num"):
    """Get the Coconut version."""
    if which in VERSIONS:
        return VERSIONS[which]
    else:
        raise CoconutException(
            "invalid version type " + repr(which),
            extra="valid versions are " + ", ".join(VERSIONS),
        )


# -----------------------------------------------------------------------------------------------------------------------
# COMPILER:
# -----------------------------------------------------------------------------------------------------------------------

def setup(*args, **kwargs):
    """Set up the given state object."""
    state = kwargs.pop("state", False)
    return get_state(state).setup(*args, **kwargs)


def warm_up(*args, **kwargs):
    """Warm up the given state object."""
    state = kwargs.pop("state", False)
    return get_state(state).comp.warm_up(*args, **kwargs)


def collect_warnings(strict_errors=False):
    """Context manager that collects the CoconutSyntaxWarnings (and other CoconutWarnings)
    issued in its block into the list it yields instead of showing them.

    If strict_errors, the CoconutStyleErrors that --strict gives are collected into it too instead of being
    raised, so that code that has them still gets compiled."""
    return logger.collect_warnings(strict_errors)


def use_incremental_parsing(on=True):
    """Turn incremental parsing mode on or off. Returns whether incremental parsing mode is now enabled."""
    from coconut.compiler.util import enable_incremental_parsing, disable_incremental_parsing
    if on:
        return enable_incremental_parsing(reason="coconut.api.use_incremental_parsing call")
    else:
        disable_incremental_parsing()
        return False


PARSERS = {
    "sys": lambda comp: comp.parse_sys,
    "exec": lambda comp: comp.parse_exec,
    "file": lambda comp: comp.parse_file,
    "package": lambda comp: comp.parse_package,
    "block": lambda comp: comp.parse_block,
    "single": lambda comp: comp.parse_single,
    "eval": lambda comp: comp.parse_eval,
    "lenient": lambda comp: comp.parse_lenient,
    "xonsh": lambda comp: comp.parse_xonsh,
}

# deprecated aliases
PARSERS["any"] = PARSERS["debug"] = PARSERS["lenient"]


def parse(code="", mode="sys", state=False, keep_internal_state=None):
    """Compile Coconut code."""
    if keep_internal_state is None:
        keep_internal_state = bool(state)
    command = get_state(state)
    if command.comp is None:
        command.setup()
    if mode not in PARSERS:
        raise CoconutException(
            "invalid parse mode " + repr(mode),
            extra="valid modes are " + ", ".join(PARSERS),
        )
    return PARSERS[mode](command.comp)(code, keep_state=keep_internal_state)


def format_code(code, line_length=None, line_ranges=None):
    """Format Coconut code (as with coconut --format), splitting lines that are line_length (default 90) characters
    or longer where possible, and raising CoconutSyntaxError if it doesn't compile. If line_ranges is given, as
    (first, last) pairs of line numbers (counting from 1), only the statements on those lines are formatted."""
    from coconut.formatter import format_code as _format_code
    return _format_code(code, line_length=line_length, line_ranges=line_ranges)


def parse_block(code="", state=False, **kwargs):
    """Compile Coconut code to run in a namespace that Coconut's built-ins have already been added to (see Runner.update_vars). Unlike
    importing them, as the header for mode="sys" does, that doesn't replace any names in it."""
    from coconut.compiler.header import get_future_imports
    compiled = parse(code, "block", state, **kwargs)
    comp = get_state(state).comp
    if "annotations" in get_future_imports(comp.target, comp.no_wrap):
        compiled = "from __future__ import annotations as _coconut_annotations\n" + compiled
    return compiled


def coconut_base_exec(exec_func, parse_func, expression, globals=None, locals=None, state=False, **kwargs):
    """Compile and evaluate Coconut code."""
    command = get_state(state)
    if command.comp is None:
        command.setup()
    command.check_runner(set_sys_vars=False)
    if globals is None:
        globals = {}
    command.runner.update_vars(globals)
    # (so that it doesn't warn about the names in globals and locals being undefined)
    names = dict(globals)
    names.update(locals or {})
    if kwargs.get("keep_internal_state") is None:
        kwargs["keep_internal_state"] = bool(state)
    with command.comp.interactive(names):
        compiled_python = parse_func(expression, state=command, **kwargs)
    return exec_func(compiled_python, globals, locals)


def eval_compiled(compiled_python, globals, locals):
    """Evaluate a compiled Coconut expression."""
    exec_code, eval_code = compile_exec_and_eval(compiled_python)
    _coconut_exec(exec_code, globals, locals)
    return eval(eval_code, globals, locals)


coconut_exec = partial(coconut_base_exec, _coconut_exec, parse_block)
coconut_eval = partial(coconut_base_exec, eval_compiled, partial(parse, mode="eval"))


# -----------------------------------------------------------------------------------------------------------------------
# BREAKPOINT:
# -----------------------------------------------------------------------------------------------------------------------


def _coconut_breakpoint():
    """Determine coconut.embed depth based on whether we're being
    called by Coconut's breakpoint() or Python's breakpoint()."""
    if sys.version_info >= (3, 7):
        return embed(depth=1)
    else:
        return embed(depth=2)


def use_coconut_breakpoint(on=True):
    """Switches the breakpoint() built-in (universally accessible via
    coconut.__coconut__.breakpoint) to use coconut.embed."""
    if on:
        sys.breakpointhook = _coconut_breakpoint
    else:
        sys.breakpointhook = sys.__breakpointhook__


def _use_coconut_breakpoint_by_default(on=True):
    """Same as use_coconut_breakpoint, but does nothing if something else (e.g. a debugger) has replaced breakpoint()."""
    if getattr(sys, "breakpointhook", sys.__breakpointhook__) in (sys.__breakpointhook__, _coconut_breakpoint):
        use_coconut_breakpoint(on)


_use_coconut_breakpoint_by_default()


# -----------------------------------------------------------------------------------------------------------------------
# TRACEBACKS:
# -----------------------------------------------------------------------------------------------------------------------

# (use_coconut_tracebacks, from coconut.tracebacks, makes tracebacks show where in the Coconut source each frame of compiled code came from)
use_coconut_tracebacks()


# -----------------------------------------------------------------------------------------------------------------------
# AUTOMATIC COMPILATION:
# -----------------------------------------------------------------------------------------------------------------------


registered_iter_modules = False


def stale_cached_paths(path):
    """Get the paths of what's still in __coconut_cache__ for the module or package with the given path in there (without an
    extension) even though the Coconut code that it was compiled from is gone."""
    if coconut_cache_dir not in path or without_cache_dir(path) == path:
        return []
    if os.path.isdir(path) and not os.path.isdir(without_cache_dir(path)):
        return [path]
    stale_paths = []
    for module_path in (path, os.path.join(path, "__init__")):
        compiled_path = module_path + comp_ext
        if os.path.isfile(compiled_path) and not any(os.path.exists(without_cache_dir(module_path) + ext) for ext in code_exts):
            # (__coconut__.py doesn't have a source)
            source_path = get_compiled_file_source(compiled_path, read_header_lines(compiled_path))
            if source_path and not os.path.exists(source_path):
                stale_paths.append(compiled_path)
    return stale_paths


def use_coconut_iter_modules():
    """Keep pkgutil.iter_modules from taking the __coconut_cache__ directory in a package for a package in it, or finding what's in
    there from Coconut files that are gone."""
    global registered_iter_modules
    if registered_iter_modules:
        return
    registered_iter_modules = True
    from pkgutil import iter_importer_modules
    from importlib.machinery import FileFinder
    iter_finder_modules = iter_importer_modules.dispatch(FileFinder)

    @iter_importer_modules.register(FileFinder)
    def iter_finder_modules_outside_cache(finder, prefix=""):
        for name, is_package in iter_finder_modules(finder, prefix):
            module_name = name[len(prefix):]
            if module_name != coconut_cache_dir and not stale_cached_paths(os.path.join(finder.path, module_name)):
                yield name, is_package


if PY34:
    from importlib.machinery import SourceFileLoader, PathFinder

    class CoconutLoader(SourceFileLoader, object):
        """Loader for a module that's been compiled to __coconut_cache__."""

        if hasattr(SourceFileLoader, "get_resource_reader"):  # Python 3.7+
            def get_resource_reader(self, module=None):
                """Get what importlib.resources reads the package's data files with, which are next to its source."""
                return SourceFileLoader(self.name, without_cache_dir(self.path)).get_resource_reader(self.name)


class CoconutImporter(object):
    """Finder and loader for compiling Coconut files at import time."""
    ext = code_exts[0]
    command = None

    def __init__(self, *args):
        self.set_args(args)
        self.use_cache_dir(default_use_cache_dir)

    def use_cache_dir(self, use_cache_dir):
        """Set the cache directory if any to use for compiled Coconut files."""
        if use_cache_dir and "--no-cache" not in self.args:
            if not PY34:
                raise CoconutException("coconut.api.auto_compilation only supports the usage of a cache directory on Python 3.4+")
            self.cache_dir = coconut_cache_dir
        else:
            self.cache_dir = None

    def set_args(self, args):
        """Set the Coconut command line args to use for auto compilation."""
        self.args = proc_run_args(args)

    def get_command(self):
        """Get the Command to compile with."""
        if self.command is None:
            self.command = Command()
            self.command.raise_errors = True
        return self.command

    def cmd(self, *args):
        """Run the Coconut compiler with the given args, raising a SyntaxError if there is one, as importing Python does."""
        # (so that what the command sets up doesn't change what's shown by whatever is importing the module, such as the interpreter)
        old_logger = logger.copy()
        try:
            return self.get_command().cmd_to_run(list(args) + self.args, interact=False)
        except SystemExit:
            pass
        finally:
            logger.copy_from(old_logger)
        # (for errors that have already been shown, such as those with --jobs)
        raise SyntaxError("failed to compile Coconut module due to the above error")

    def compile(self, path, package):
        """Compile a path to a file or package, returning the path that the file (or the package's __init__) was compiled to."""
        extra_args = []
        # (what's already been compiled in-place in order to run it is up to date there)
        if self.cache_dir and self.get_command().get_compiled_dir(fixpath(path), in_place=True) is None:
            extra_args.append(os.path.join(path if package else os.path.dirname(path), self.cache_dir))
        if package:
            # everything in the package gets compiled the first time that something in it is imported, except for what doesn't
            #  compile, which, as in Python, only matters once it's imported itself
            if self.get_command().get_compiled_dir(fixpath(path), in_place=not extra_args) is None:
                self.cmd(path, *extra_args)
            path = os.path.join(path, "__init__" + self.ext)
        destpath, = self.cmd(path, *extra_args)
        # (as in Python, if the file was found through a link, its __file__ says so)
        source_dir = os.path.abspath(os.path.dirname(path))
        for destdir in (source_dir, os.path.join(source_dir, self.cache_dir or "")):
            linked_destpath = os.path.join(destdir, os.path.basename(destpath))
            if fixpath(linked_destpath) == destpath:
                return linked_destpath
        return destpath

    def find_coconut(self, fullname, path=None):
        """Searches for a Coconut file of the given name (in the __path__ of the package it's in, if given) and compiles it."""
        if path is None:
            basepaths = list(sys.path) + [""]
            path_tail = os.path.join(*fullname.split("."))
        else:
            basepaths = list(path)
            path_tail = fullname.rpartition(".")[-1]

        # (as Python doesn't import anything from __pycache__ without its source)
        for path_head in basepaths:
            self.remove_stale(os.path.join(path_head, path_tail))

        for i, path_head in enumerate(basepaths):
            path = os.path.join(path_head, path_tail)
            filepath = path + self.ext
            initpath = os.path.join(path, "__init__" + self.ext)
            is_package = os.path.exists(initpath)
            if is_package or os.path.exists(filepath):
                # (as in Python, whatever comes first is what gets imported, whether it's Coconut or Python)
                if i > 0 and self.is_python_module(fullname, basepaths[:i]):
                    return None
                if self.is_installed(initpath if is_package else filepath):
                    return None
                return self.compile(path if is_package else filepath, package=is_package)
        return None

    @staticmethod
    def remove_stale(path):
        """Delete what's left in __coconut_cache__ for the given path (see stale_cached_paths), so that Python can't import it."""
        for stale_path in stale_cached_paths(path):
            logger.log("Removing " + repr(stale_path) + ", since what it was compiled from is gone.")
            try:
                if os.path.isdir(stale_path):
                    shutil.rmtree(stale_path)
                else:
                    os.remove(stale_path)
            except OSError:
                logger.log_exc()

    @staticmethod
    def is_python_module(fullname, basepaths):
        """Determine if Python would find a module (other than a namespace package) of the given name in the given directories."""
        if not PY34:
            return False
        if fullname in sys.builtin_module_names:
            return True
        spec = PathFinder.find_spec(fullname, basepaths)
        return spec is not None and spec.loader is not None

    @staticmethod
    def is_installed(filepath):
        """Whether the given Coconut file is part of an installed package that includes the code it was compiled to,
        which is what importing it should run, since that's what was published (and we might not be able to write there)."""
        return (
            any(name in project_config_boundaries for name in os.path.abspath(filepath).split(os.path.sep))
            and os.path.exists(os.path.splitext(filepath)[0] + comp_ext)
        )

    def find_module(self, fullname, path=None):
        """Get a loader for a Coconut module if it exists."""
        destpath = self.find_coconut(fullname, path)
        # return None to let Python do the import when nothing was found or compiling in-place
        if destpath is None or without_cache_dir(destpath) == destpath:
            return None
        else:
            return CoconutLoader(fullname, destpath)

    def get_spec(self, fullname, path=None):
        """Compile a Coconut module and get a modulespec for it if it exists."""
        loader = self.find_module(fullname, path)
        if loader is None:
            return None
        else:
            from importlib.util import spec_from_loader
            spec = spec_from_loader(fullname, loader)
            if spec.submodule_search_locations is not None:
                # (where the package's Python modules, and Python packages in it, are)
                spec.submodule_search_locations.insert(0, without_cache_dir(os.path.dirname(loader.path)))
                use_coconut_iter_modules()
            return spec

    def find_spec(self, fullname, path=None, target=None):
        """Get a modulespec for a Coconut module if it exists."""
        if fullname == "multiprocessing.spawn":
            return get_spawn_spec(fullname, path)
        try:
            return self.get_spec(fullname, path)
        except SyntaxError as err:
            # (without where in the compiler it came from, or, in pytest's tracebacks, this function)
            __tracebackhide__ = True
            raise err.with_traceback(None)


coconut_importer = CoconutImporter()


def set_auto_compilation_info(info):
    """Have automatic compilation compile the same way as in the process that the given info is from (see Command.get_auto_compilation_info)."""
    coconut_importer.args = info["args"]
    for source, in_place, dest in info["compiled_dirs"]:
        Command.compiled_dirs[source, in_place] = dest
    user_cache_sources.update(info["user_cache_sources"])


# (when this is running in a process that -m/--module started)
if os.getenv(auto_compilation_env_var):
    set_auto_compilation_info(json.loads(os.getenv(auto_compilation_env_var)))


class SpawnedMain(str):
    """The path or name of a program's main module (or "" if it doesn't have one) for a process that multiprocessing starts without forking,
    where getting it from what this one sends (either pickled or as its repr) first turns on automatic compilation (see spawned_main.py)."""

    def __new__(cls, main, main_file, running_path, sys_path):
        self = super(SpawnedMain, cls).__new__(cls, main)
        self.info = {
            "main": main,
            "main_file": main_file,
            "running_path": running_path,
            "sys_path": sys_path,
            "auto_compilation": Command.get_auto_compilation_info(coconut_importer.args, Command.compiled_dirs),
        }
        return self

    def __repr__(self):
        return "__import__('runpy').run_path({script!r}, {{'info': {info!r}}})['main']".format(script=spawned_main_script, info=self.info)

    def __reduce__(self):
        return (eval, (repr(self),))


def use_auto_compilation_when_spawning(spawn):
    """Have the processes that multiprocessing starts without forking use automatic compilation if it's on in this one, given the
    multiprocessing.spawn module. Python runs the program's main module there too, so if it's a Coconut file, they need to know that
    what it was compiled to is what to run, rather than its __file__, which leaves out __coconut_cache__."""
    get_preparation_data = spawn.get_preparation_data
    if getattr(get_preparation_data, "coconut_wraps", None) is not None:
        return

    def get_coconut_preparation_data(*args, **kwargs):
        """Get what the process needs to know about this one (as a dictionary that Python ignores any other keys in)."""
        data = get_preparation_data(*args, **kwargs)
        if coconut_importer in sys.meta_path:
            key, main = "coconut_main", ""
            for main_key in ("init_main_from_name", "init_main_from_path"):
                if main_key in data:
                    key, main = main_key, data[main_key]
            running_path = command_util.running_path
            is_running = key == "init_main_from_path" and running_path is not None and without_cache_dir(running_path) == main
            data[key] = SpawnedMain(running_path if is_running else main, main, running_path, data["sys_path"])
        return data
    get_coconut_preparation_data.coconut_wraps = get_preparation_data
    spawn.get_preparation_data = get_coconut_preparation_data


def get_spawn_spec(fullname, path):
    """Get the modulespec for multiprocessing.spawn, such that use_auto_compilation_when_spawning is called on it once it's loaded."""
    spec = PathFinder.find_spec(fullname, path)
    if spec is not None and spec.loader is not None:
        exec_module = spec.loader.exec_module

        def exec_spawn_module(module):
            exec_module(module)
            if module.__name__ == fullname:
                use_auto_compilation_when_spawning(module)
        spec.loader.exec_module = exec_spawn_module
    return spec


def auto_compilation(on=True, args=None, use_cache_dir=None):
    """Turn automatic compilation of Coconut files on or off."""
    if args is not None:
        coconut_importer.set_args(args)
    if use_cache_dir is not None:
        coconut_importer.use_cache_dir(use_cache_dir)
    if on:
        if coconut_importer not in sys.meta_path:
            sys.meta_path.insert(0, coconut_importer)
        if PY34 and "multiprocessing.spawn" in sys.modules:
            use_auto_compilation_when_spawning(sys.modules["multiprocessing.spawn"])
    else:
        try:
            sys.meta_path.remove(coconut_importer)
        except ValueError:
            pass


auto_compilation()


# -----------------------------------------------------------------------------------------------------------------------
# ENCODING:
# -----------------------------------------------------------------------------------------------------------------------


if utf_8 is not None:
    class CoconutStreamReader(utf_8.StreamReader, object):
        """Compile Coconut code from a stream of UTF-8."""
        coconut_compiler = None

        @classmethod
        def compile_coconut(cls, source):
            """Compile the given Coconut source text."""
            if cls.coconut_compiler is None:
                from coconut.compiler import Compiler
                cls.coconut_compiler = Compiler(**coconut_kernel_kwargs)
            return cls.coconut_compiler.parse_sys(source)

        @override
        @classmethod
        def decode(cls, input_bytes, errors="strict"):
            """Decode and compile the given Coconut source bytes."""
            input_str, len_consumed = super(CoconutStreamReader, cls).decode(input_bytes, errors)
            return cls.compile_coconut(input_str), len_consumed

    class CoconutIncrementalDecoder(utf_8.IncrementalDecoder, object):
        """Compile Coconut at the end of incrementally decoding UTF-8."""
        invertible = False
        _buffer_decode = CoconutStreamReader.decode


def get_coconut_encoding(encoding="coconut"):
    """Get a CodecInfo for the given Coconut encoding."""
    if not encoding.startswith("coconut"):
        return None
    if encoding != "coconut":
        raise CoconutException("unknown Coconut encoding: " + repr(encoding))
    if utf_8 is None:
        raise CoconutException("coconut encoding requires encodings.utf_8")
    return codecs.CodecInfo(
        name=encoding,
        encode=utf_8.encode,
        decode=CoconutStreamReader.decode,
        incrementalencoder=utf_8.IncrementalEncoder,
        incrementaldecoder=CoconutIncrementalDecoder,
        streamreader=CoconutStreamReader,
        streamwriter=utf_8.StreamWriter,
    )


codecs.register(get_coconut_encoding)


# -----------------------------------------------------------------------------------------------------------------------
# SETUPTOOLS:
# -----------------------------------------------------------------------------------------------------------------------

_package_finders = {}


def _get_package_finder(compile_packages=False):
    """Get Coconut's subclass of setuptools.PackageFinder that finds Coconut packages (and compiles them if compile_packages).
    The classes are only made the first time they're needed, so that importing coconut.api doesn't have to import setuptools (which is slow)."""
    if not _package_finders:
        from setuptools import PackageFinder

        class CoconutPackageFinder(PackageFinder, object):
            _coconut_compile = None

            @override
            @classmethod
            def _looks_like_package(cls, path, _package_name=None):
                # (what automatic compilation puts in __coconut_cache__ is only for running the code from here)
                if os.path.basename(path) == coconut_cache_dir:
                    return False
                if any(os.path.isfile(os.path.join(path, "__init__" + ext)) for ext in code_exts):
                    if cls._coconut_compile is not None:
                        cls._coconut_compile(path)
                    return True
                # (source distributions have the compiled code, but only have the Coconut code if they've been set up to)
                init_path = os.path.join(path, "__init__" + comp_ext)
                return get_compiled_file_source(init_path, read_header_lines(init_path)) is not None

        class CoconutPackageCompiler(CoconutPackageFinder):
            _coconut_command = None

            @classmethod
            def _coconut_compile(cls, path):
                """Run the Coconut compiler with the given args."""
                if cls._coconut_command is None:
                    cls._coconut_command = Command()
                # (the project's configuration can only set the target if there's no default)
                kwargs = {"default_target": None} if "target" in find_project_config(path) else {}
                return cls._coconut_command.cmd_sys([path], interact=False, **kwargs)

        _package_finders[False] = CoconutPackageFinder
        _package_finders[True] = CoconutPackageCompiler
    return _package_finders[compile_packages]


def find_packages(where=".", exclude=(), include=("*",)):
    """Like setuptools.find_packages, but finds Coconut packages rather than Python packages."""
    return _get_package_finder().find(where, exclude, include)


def find_and_compile_packages(where=".", exclude=(), include=("*",)):
    """Like find_packages, but also compiles the Coconut packages it finds in-place."""
    return _get_package_finder(compile_packages=True).find(where, exclude, include)

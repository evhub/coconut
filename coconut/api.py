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
import codecs
from functools import partial
try:
    from encodings import utf_8
except ImportError:
    utf_8 = None

from coconut.root import _coconut_exec
from coconut.util import override
from coconut.integrations import embed
from coconut.tracebacks import use_coconut_tracebacks, get_compiled_file_source, read_header_lines  # NOQA
from coconut.terminal import logger
from coconut.exceptions import CoconutException
from coconut.command.command import Command
from coconut.command.cli import cli_version
from coconut.command.util import proc_run_args, compile_exec_and_eval
# (the compiler is only imported once it's needed, so that running compiled code doesn't have to import it)
from coconut.constants import (
    PY34,
    version_tag,
    code_exts,
    coconut_kernel_kwargs,
    comp_ext,
    default_use_cache_dir,
    coconut_cache_dir,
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


def cmd(cmd_args, **kwargs):
    """Process command-line arguments."""
    state = kwargs.pop("state", False)
    cmd_func = kwargs.pop("_cmd_func", "cmd")
    kwargs.setdefault("interact", False)
    if isinstance(cmd_args, (str, bytes)):
        cmd_args = cmd_args.split()
    return getattr(get_state(state), cmd_func)(cmd_args, **kwargs)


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


def coconut_base_exec(exec_func, mode, expression, globals=None, locals=None, state=False, **kwargs):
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
        compiled_python = parse(expression, mode, command, **kwargs)
    return exec_func(compiled_python, globals, locals)


def eval_compiled(compiled_python, globals, locals):
    """Evaluate a compiled Coconut expression."""
    exec_code, eval_code = compile_exec_and_eval(compiled_python)
    _coconut_exec(exec_code, globals, locals)
    return eval(eval_code, globals, locals)


coconut_exec = partial(coconut_base_exec, _coconut_exec, "sys")
coconut_eval = partial(coconut_base_exec, eval_compiled, "eval")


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


_cached_file_loader = None


def remove_cache_dir(path):
    """Get the path that the given path in a cache directory would have without one."""
    return os.sep.join(name for name in path.split(os.sep) if name != coconut_cache_dir)


def _get_cached_file_loader():
    """Get the loader for modules compiled to a cache directory (which is only made once it's needed, since Python 2 doesn't
    have what it's a subclass of)."""
    global _cached_file_loader
    if _cached_file_loader is None:
        from importlib.machinery import SourceFileLoader

        class CachedFileLoader(SourceFileLoader, object):
            """Loads a module compiled to a cache directory, finding the data files of a package next to its source."""

            def get_resource_reader(self, *args):
                return SourceFileLoader(self.name, remove_cache_dir(self.path)).get_resource_reader(*args)

        if not hasattr(SourceFileLoader, "get_resource_reader"):  # below Python 3.7
            del CachedFileLoader.get_resource_reader
        _cached_file_loader = CachedFileLoader
    return _cached_file_loader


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

    def cmd(self, *args):
        """Run the Coconut compiler with the given args, raising a SyntaxError if there is one, as importing Python does."""
        if self.command is None:
            self.command = Command()
            self.command.raise_errors = True
        # (so that what the command sets up doesn't change what's shown by whatever is importing the module, such as the interpreter)
        old_logger = logger.copy()
        try:
            return self.command.cmd_to_run(list(args) + self.args, interact=False)
        except SystemExit:
            pass
        finally:
            logger.copy_from(old_logger)
        # (for errors that have already been shown, such as those with --jobs)
        raise SyntaxError("failed to compile Coconut module due to the above error")

    def compile(self, path, package):
        """Compile a path to a file or package."""
        extra_args = []
        if self.cache_dir:
            if package:
                cache_dir = os.path.join(path, self.cache_dir)
            else:
                cache_dir = os.path.join(os.path.dirname(path), self.cache_dir)
            extra_args.append(cache_dir)
        else:
            cache_dir = None

        if package:
            destpaths = self.cmd(path, *extra_args)
            if cache_dir:
                # (which isn't in cache_dir if the package is in one that was already compiled)
                return min((destpath for destpath in destpaths if os.path.basename(destpath) == "__init__.py"), key=len)
            else:
                return path
        else:
            destpath, = self.cmd(path, *extra_args)
            return destpath

    def find_coconut(self, fullname, path=None):
        """Searches for a Coconut file of the given name and compiles it."""
        basepaths = list(sys.path) + [""]
        if fullname.startswith("."):
            if path is None:
                # we can't do a relative import if there's no package path
                return None
            fullname = fullname[1:]
            basepaths.insert(0, path)

        path_tail = os.path.join(*fullname.split("."))
        for path_head in basepaths:
            path = os.path.join(path_head, path_tail)
            for filepath, package in (path + self.ext, False), (os.path.join(path, "__init__" + self.ext), True):
                if os.path.exists(filepath):
                    if self.is_installed(filepath):
                        return None
                    return self.compile(path if package else filepath, package)
        return None

    def is_installed(self, filepath):
        """Whether the given Coconut file is part of an installed package that includes the code it was compiled to,
        which is what importing it should run, since that's what was published (and we might not be able to write there)."""
        return (
            any(name in project_config_boundaries for name in os.path.abspath(filepath).split(os.sep))
            and os.path.exists(os.path.splitext(filepath)[0] + comp_ext)
        )

    def find_module(self, fullname, path=None):
        """Get a loader for a Coconut module if it exists."""
        destpath = self.find_coconut(fullname, path)
        # return None to let Python do the import when nothing was found or compiling in-place
        if destpath is None or not self.cache_dir:
            return None
        else:
            return _get_cached_file_loader()(fullname, destpath)

    def get_spec(self, fullname, path=None):
        """Compile a Coconut module and get a modulespec for it if it exists."""
        loader = self.find_module(fullname, path)
        if loader is None:
            return None
        else:
            from importlib.util import spec_from_loader
            spec = spec_from_loader(fullname, loader)
            if spec.submodule_search_locations is not None:
                # (a package can also have Python modules in it, which are only next to its source)
                spec.submodule_search_locations.append(os.path.dirname(remove_cache_dir(loader.path)))
            return spec

    def find_spec(self, fullname, path=None, target=None):
        """Get a modulespec for a Coconut module if it exists."""
        try:
            return self.get_spec(fullname, path)
        except SyntaxError as err:
            # (without where in the compiler it came from)
            raise err.with_traceback(None)


coconut_importer = CoconutImporter()


def auto_compilation(on=True, args=None, use_cache_dir=None):
    """Turn automatic compilation of Coconut files on or off."""
    if args is not None:
        coconut_importer.set_args(args)
    if use_cache_dir is not None:
        coconut_importer.use_cache_dir(use_cache_dir)
    if on:
        if coconut_importer not in sys.meta_path:
            sys.meta_path.insert(0, coconut_importer)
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

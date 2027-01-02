#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Fred Buchanan, Noah Lipsyc, Ishaan Verma, Claude, Bortlesboat
License: Apache 2.0
Description: The Coconut command-line utility.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import gc
import sys
import os
import time
import shutil
import re
import json
import subprocess
import tempfile
import threading
from collections import OrderedDict
from contextlib import contextmanager
from functools import partial
from subprocess import CalledProcessError
if PY2:
    import Queue as queue
else:
    import queue

from coconut._pyparsing import (
    USE_CACHE,
    unset_fast_pyparsing_reprs,
    start_profiling,
    print_profiling_results,
)

from coconut.exceptions import (
    CoconutException,
    CoconutSyntaxError,
    CoconutInternalException,
)
from coconut.tracebacks import register_coconut_source, read_text
from coconut.terminal import (
    logger,
    format_error,
    writing_output,
    is_closed_output_error,
    internal_assert,
)
from coconut.constants import (
    PY34,
    PY35,
    PY37,
    package_name,
    default_encoding,
    fixpath,
    code_exts,
    notebook_ext,
    comp_ext,
    watch_interval,
    watch_removed_delay,
    max_stale_files_shown,
    watch_first_batch_size,
    watch_max_batch_size,
    icoconut_default_kernel_names,
    icoconut_default_kernel_dirs,
    icoconut_custom_kernel_name,
    icoconut_custom_kernel_dir,
    icoconut_old_kernel_names,
    exit_chars,
    interpreter_exit_names,
    interpreter_help_name,
    interpreter_clear_name,
    verbose_mypy_args,
    default_mypy_args,
    report_this_text,
    mypy_silent_non_err_prefixes,
    mypy_silent_err_prefixes,
    mypy_err_infixes,
    mypy_install_arg,
    jupyter_install_arg,
    mypy_builtin_regex,
    coconut_startup_files,
    error_color_code,
    jupyter_console_commands,
    base_default_jobs,
    max_windows_jobs,
    WASM,
    WINDOWS,
    create_package_retries,
    default_use_cache_dir,
    coconut_cache_dir,
    recorded_err_ext,
    auto_compilation_env_var,
    auto_compilation_site_dir,
    coconut_sys_kwargs,
    interpreter_uses_incremental,
    pyright_config_file,
    pyright_node_options,
    pyright_thread_errs,
    tabideal,
)
from coconut.util import (
    disabled_gc,
    discard_output,
    noop_ctx,
    checksum,
    retry_if_in_use,
    univ_open,
    get_ai_docs,
    get_source_encoding,
    ver_tuple_to_str,
    install_custom_kernel,
    update_old_kernel_file,
    python_module_argv,
    get_clock_time,
    ensure_dir,
    get_file_size,
    can_write_to,
    is_private_dir,
    can_use_cache_in,
    get_cache_dir,
    without_cache_dir,
    user_cache_sources,
    write_atomically,
    first_import_time,
    native_filename,
    split_lines,
)
from coconut.command.util import (
    clean_pasted_code,
    showpath,
    is_notebook_path,
    rem_encoding,
    get_default_pyright_threads,
    Runner,
    multiprocess_wrapper,
    exit_with_parent,
    Prompt,
    BrokenProcessPoolException,
    handling_broken_process_pool,
    kill_children,
    imports_block_threads,
    run_cmd,
    set_mypy_path,
    should_skip_dir,
    is_in_skipped_dir,
    stale_compiled_files_in,
    launch_documentation,
    launch_tutorial,
    stdin_readable,
    set_recursion_limit,
    can_parse,
    invert_mypy_arg,
    run_with_stack_size,
    run_until,
    proc_run_args,
    get_run_module_and_argv,
    find_module_source,
    get_python_lib,
    update_pyright_config,
    stdin_is_tty,
    BackgroundCall,
    PendingRunner,
)
# (the compiler is only imported once it's needed; see Command.comp)
from coconut.compiler_settings import (
    CompilerSettings,
    gethash,
)
from coconut.command.cli import arguments, cli_version
from coconut.project_config import find_project_config_file, find_project_import_dirs, load_project_config, project_config_turn_off

# matches the location at the start of a MyPy error line (path.py:line: or path.py:line:col:)
#  (where the path can start with a drive on Windows)
mypy_location_regex = re.compile(r"^(?P<path>(?:[A-Za-z]:)?[^:\n]+\.pyi?):(?P<ln>\d+)(?::\d+)?(?P<rest>: .*)$")

# matches the compiled location that map_mypy_line puts at the end of a MyPy message
mypy_compiled_location_regex = re.compile(r" \(compiled: [^\n]*?:\d+\)")

# matches the counts in MyPy's summary line
mypy_error_count_regex = re.compile(r"^Found (?P<errors>\d+) errors? in \d+ files?(?P<rest> \((?:checked (?P<checked>[^)]+)|[^)]*)\).*)$", re.S)

# matches where the message starts in a MyPy error line (after the location and severity)
mypy_message_start_regex = re.compile(r": (?:error|note|warning):\s+")
# (with --pretty, MyPy can wrap the message right after the infix, which it does whenever the path is long)
mypy_wrapped_message_start_regex = re.compile(r"^(.*: (?:error|note|warning):)\n\s*")

# matches the error code of a MyPy message when --pretty puts it on a line of its own
mypy_wrapped_code_regex = re.compile(r"^ ?\[[\w-]+\]$")


# -----------------------------------------------------------------------------------------------------------------------
# MAIN:
# -----------------------------------------------------------------------------------------------------------------------


class LazyCompiler(object):
    """Stands in for a Command's compiler, only creating it (see Command.comp) once something other than its settings is needed."""
    __slots__ = ("command",)

    def __init__(self, command):
        self.command = command

    @property
    def compiler(self):
        """The compiler this stands in for, creating it if it hasn't been created yet."""
        return self.command.comp

    def get_cli_args(self):
        """Get the Coconut CLI args that can be used to set up an equivalent compiler."""
        args = self.command.settings.get_cli_args()
        # (without a --target, what's run with -c while compiling files is compiled for any Python, as they are, but what it imports is only
        #  compiled to be run by this one)
        if self.command.default_interpreter_target is not None:
            args = [arg for arg in args if not arg.startswith("--target=")] + ["--target=" + self.command.default_interpreter_target]
        return args

    def __getattr__(self, attr):
        return getattr(self.command.comp, attr)


class Command(object):
    """Coconut command-line interface."""
    _comp = None  # the current coconut.compiler.Compiler, once it's needed (see comp)
    comp_settings = None  # the CompilerSettings to create the compiler with once it's needed (see comp)
    comp_warm_up_kwargs = None  # how to warm up the compiler once it's created (see warm_up)
    is_main_program = False  # whether this was started from the command line, rather than by code using coconut.api
    runner = None  # the current Runner
    unfinished_input = ""  # the lines before the ones that the interpreter is prompting for, if they're part of the same input
    whole_input = ""  # all of the lines of the interpreter's last input
    finished_input = None  # the last input that needs_more_input found to be complete
    default_interpreter_target = None  # what to compile the interpreter's, -c's, and piped input for, if not the same as everything else
    background_setup = None  # the BackgroundCall setting up the compiler and the Runner, while the interpreter's prompt comes up (see start_running)
    executor = None  # runs --jobs
    unfinished_jobs = ()  # the paths that executor hasn't finished compiling, in the order that it compiles them in
    job_futures = ()  # the futures for everything that executor has been given to compile
    broken_jobs = None  # the ones it was compiling when one of its processes died, if one has
    shown_broken_jobs = False  # whether the error for that has been shown
    exit_code = 0  # exit status to return
    errmsg = None  # error message to display
    output_is_closed = False  # whether we're exiting because what was reading our output has gone away
    stop_watching = None  # stops --watch, while it's running
    paths_with_pyright_errs = frozenset()  # the compiled files that had errors the last time that --pyright checked them
    pyright_command = None  # how the pyright package last ran Pyright, without the arguments for Pyright itself

    display = False  # corresponds to --display flag
    jobs = 0  # corresponds to --jobs flag
    mypy_args = None  # corresponds to --mypy flag
    pyright = False  # corresponds to --pyright flag
    pyright_threads = None  # corresponds to --pyright-threads flag
    argv_args = None  # corresponds to --argv flag
    stack_size = 0  # corresponds to --stack-size flag
    use_cache = USE_CACHE  # corresponds to --no-cache flag
    use_other_caches = True  # same as use_cache, but for the caches that don't depend on which parser is used
    force = False  # corresponds to --force flag
    fail_fast = False  # corresponds to --fail-fast flag
    compiles_to_run = False  # whether this only compiles code in order to run it right away (see cmd_to_run)
    compiled_dirs = {}  # where every directory (or file, with -m) that's been compiled to run went, by its path and whether that's in-place (shared by every Command)
    raise_errors = False  # whether to raise errors rather than showing them and exiting (as for compiling a module when it's imported)
    profile = False  # corresponds to --profile flag
    dest_to_source = {}  # maps compiled file paths to their Coconut source paths
    watched_files = None  # with --watch, maps compiled file paths to what's known about what's in them (see note_compiled)
    dirs_missing_init = frozenset()  # the directories that --strict has already warned about not having an __init__

    prompt = Prompt()

    def start(self, run=False):
        """Endpoint for coconut and coconut-run."""
        self.is_main_program = True
        if run:
            args, argv = [], []
            # for coconut-run, all args beyond the source file (or -m module) should be wrapped in an --argv
            source = None
            module = None
            for i in range(1, len(sys.argv)):
                arg = sys.argv[i]
                module_and_argv = get_run_module_and_argv(sys.argv[i:])
                # (if args can't be parsed, then arg must be the value of the last option in args)
                if (module_and_argv is not None or not arg.startswith("-")) and can_parse(arguments, args):
                    # if arg is -m module, put everything after the module in argv
                    if module_and_argv is not None:
                        module, argv = module_and_argv
                    # if arg is source file, put everything else in argv
                    else:
                        source = arg
                        argv = sys.argv[i + 1:]
                    break
                args.append(arg)
            args = proc_run_args(args)
            if module is not None:
                # -m always runs the module (and is incompatible with --run), so don't add --run
                self.cmd_to_run(args + ["--module", module], argv=argv)
                return
            if "--run" in args:
                logger.warn("extraneous --run argument passed; coconut-run implies --run")
            else:
                args.append("--run")
            dest = None
            if source is not None:
                source = fixpath(source)
                args.append(source)
                if default_use_cache_dir:
                    if os.path.isfile(source):
                        dest = os.path.join(os.path.dirname(source), coconut_cache_dir)
                    else:
                        dest = os.path.join(source, coconut_cache_dir)
            self.cmd_to_run(args, argv=argv, use_dest=dest)
        else:
            self.cmd()

    def cmd_sys(self, *args, **in_kwargs):
        """Same as .cmd(), but uses defaults from coconut_sys_kwargs."""
        out_kwargs = coconut_sys_kwargs.copy()
        out_kwargs.update(in_kwargs)
        return self.cmd(*args, **out_kwargs)

    def cmd_to_run(self, *args, **kwargs):
        """Same as .cmd_sys(), but for compiling code in order to run it right away, as in coconut-run or when something imports it,
        where what's shown, without --verbose, is just what Python shows when it does that: errors and, without --quiet (here or in
        the command that's running the code), warnings about the code."""
        self.compiles_to_run = True
        return self.cmd_sys(*args, **kwargs)

    # new external parameters should be updated in api.pyi and DOCS
    def cmd(self, args=None, argv=None, interact=True, default_target=None, default_jobs=None, use_dest=None):
        """Process command-line arguments."""
        result = None
        self.exit_code = 0
        self.output_is_closed = False
        with self.handling_exceptions(exit_on_error=True):
            with writing_output():
                try:
                    parsed_args = arguments.parse_args(args)
                except SystemExit:  # (as for --help)
                    sys.stdout.flush()
                    raise
            if argv is not None:
                if parsed_args.argv is not None:
                    raise CoconutException("cannot pass --argv/--args when using coconut-run (coconut-run interprets any arguments after the source file or -m module as --argv/--args)")
                parsed_args.argv = argv
            if parsed_args.target is None:
                parsed_args.target = default_target
            if parsed_args.jobs is None:
                parsed_args.jobs = default_jobs
            if use_dest is not None and not parsed_args.no_write:
                internal_assert(parsed_args.dest is None, "coconut-run got passed a dest", parsed_args)
                parsed_args.dest = use_dest
            self.stack_size = parsed_args.stack_size
            result = self.run_with_stack_size(self.execute_args, parsed_args, interact, original_args=args)
        return result

    def run_with_stack_size(self, func, *args, **kwargs):
        """Execute func with the correct stack size."""
        if self.stack_size:
            return run_with_stack_size(self.stack_size, func, args, kwargs, on_interrupt=self.pass_on_interrupt)
        else:
            return func(*args, **kwargs)

    def pass_on_interrupt(self):
        """Pass on a KeyboardInterrupt that the main thread got while running with --stack-size, if what's running in
        the other thread can take it (only --watch can). Returns whether it was passed on."""
        if self.stop_watching is None:
            return False
        self.stop_watching()
        return True

    @property
    def comp(self):
        """The current coconut.compiler.Compiler (or None before setup), which is only created (and the compiler only
        imported) once it's needed, since running files that are already compiled (as coconut-run usually does) doesn't need it."""
        self.finish_background_setup()
        if self._comp is None and self.comp_settings is not None:
            with disabled_gc():
                from coconut.compiler import Compiler
                # (the grammar is kept until Python exits, so having the garbage collector go through all of it then, or before
                #  then, only takes time, but this would also keep any garbage that code that isn't Coconut's has already made)
                if self.is_main_program and self.runner is None and hasattr(gc, "freeze"):
                    gc.freeze()
            self._comp = Compiler(*self.comp_settings.__reduce__()[1])
            self.comp_settings = None
            if self.comp_warm_up_kwargs is not None:
                warm_up_kwargs, self.comp_warm_up_kwargs = self.comp_warm_up_kwargs, None
                self._comp.warm_up(**warm_up_kwargs)
        return self._comp

    @property
    def settings(self):
        """The CompilerSettings of the current compiler (or None before setup), without creating it (see comp)."""
        self.finish_background_setup()
        return self.comp_settings if self._comp is None else self._comp

    def setup(self, *args, **kwargs):
        """Set parameters for the compiler."""
        self.finish_background_setup()
        if self._comp is None:
            self.comp_settings = CompilerSettings(*args, **kwargs)
        else:
            self._comp.setup(*args, **kwargs)

    def warm_up(self, **kwargs):
        """Warm up the compiler (see Compiler.warm_up) once it's created (see comp)."""
        self.finish_background_setup()
        if self._comp is None:
            self.comp_warm_up_kwargs = kwargs
        else:
            self._comp.warm_up(**kwargs)

    def parse_block(self, code, has_more_input=True):
        """Compile a block of code for the interpreter (or, if not has_more_input, all of the code from -c or a pipe)."""
        self.finish_background_setup()
        with self.comp.interactive(self.runner.vars if self.runner is not None else Runner.build_vars(), has_more_input=has_more_input):
            return self.comp.parse_block(code, keep_state=True, python_check=True)

    def exit_on_error(self):
        """Exit if exit_code is abnormal."""
        if self.exit_code:
            if self.errmsg is not None:
                # show on stdout with error color code so that stdout
                #  listeners see the error
                try:
                    logger.show("Coconut exiting with error: " + self.errmsg, color=error_color_code)
                except EnvironmentError as err:
                    if not is_closed_output_error(err):
                        raise
                    discard_output()
                self.errmsg = None
            if self.using_jobs:
                kill_children()
            sys.exit(self.exit_code)

    def apply_project_config(self, args):
        """Apply the [tool.coconut] configuration in the pyproject.toml that applies to args.source.
        Explicit command-line arguments take precedence, and boolean options can only turn things on.
        Returns the how_to_turn_off for the options that this turned on (see CompilerSettings.setup)."""
        how_to_turn_off = {}
        config_file = find_project_config_file(args.source)
        if config_file is None:
            return how_to_turn_off
        config = load_project_config(config_file)
        if not config:
            return how_to_turn_off
        logger.log("Using [tool.coconut] configuration from", config_file + ":", config)
        if args.target is None and "target" in config:
            args.target = config["target"]
        for key in ("strict", "pure", "no_tco", "no_wrap_types", "use_mypy_types"):
            if config.get(key) and not getattr(args, key):
                setattr(args, key, True)
                how_to_turn_off[key] = project_config_turn_off(key)
        return how_to_turn_off

    def execute_args(self, args, interact=True, original_args=None):
        """Handle command-line arguments."""
        with self.handling_exceptions():
            self.dirs_missing_init = frozenset()

            # fix args
            if not DEVELOP:
                args.trace = args.profile = False

            # set up logger
            logger.setup(
                quiet=args.quiet or self.compiles_to_run and not args.verbose and (logger.quiet or "info"),
                verbose=args.verbose,
                tracing=args.trace,
                silence_warnings=args.silence_warnings or (logger.silenced_warnings if self.compiles_to_run else ()),
            )
            if args.trace or args.profile:
                unset_fast_pyparsing_reprs()
            if args.profile:
                start_profiling()

            logger.log(cli_version)
            if original_args is not None:
                logger.log("Directly passed args:", original_args)
            logger.log("Parsed args:", args)

            # the language and MCP servers take over stdin/stdout, so they have to be handled before anything else
            if args.lsp or args.mcp:
                if sys.version_info < (3, 8):
                    raise CoconutException(
                        "coconut {flag} requires Python 3.8 or later".format(flag="--lsp" if args.lsp else "--mcp"),
                        extra="run it with a newer Python (the code it checks can still target any Python version)",
                    )
                if args.lsp:
                    from coconut.lsp.server import main as start_language_server
                    # flags passed alongside --lsp become the server's default settings
                    default_settings = {}
                    if args.strict:
                        default_settings["strict"] = True
                    if args.pure:
                        default_settings["pure"] = True
                    if args.target is not None:
                        default_settings["target"] = args.target
                    if args.pyright:
                        default_settings["pyright"] = True
                    if args.mypy is not None:
                        default_settings["mypy"] = True
                    start_language_server(default_settings=default_settings)
                else:
                    from coconut.lsp.mcp import serve_mcp
                    serve_mcp()
                return

            # (args.mypy is [] for a bare --mypy, which takes the rest of the arguments)
            type_checking_arg = "mypy" if args.mypy is not None else "pyright" if args.pyright else None

            # validate args and show warnings
            if args.stack_size and args.stack_size % 4 != 0:
                logger.warn("--stack-size should generally be a multiple of 4, not {stack_size} (to support 4 KB pages)".format(stack_size=args.stack_size))
            if args.mypy is not None and args.no_line_numbers:
                logger.warn("using --mypy running with --no-line-numbers is not recommended; mypy error messages won't include Coconut line numbers")
            if args.interact and args.run:
                logger.warn("extraneous --run argument passed; --interact implies --run")
            if args.package and type_checking_arg:
                logger.warn("extraneous --package argument passed; --{type_checking_arg} implies --package".format(type_checking_arg=type_checking_arg))
            if args.standalone and type_checking_arg:
                logger.warn("ignoring --standalone argument; --{type_checking_arg} implies --package".format(type_checking_arg=type_checking_arg))

            # validate args and raise errors
            if args.line_numbers and args.no_line_numbers:
                raise CoconutException("cannot compile with both --line-numbers and --no-line-numbers")
            if args.site_install and args.site_uninstall:
                raise CoconutException("cannot --site-install and --site-uninstall simultaneously")
            if args.standalone and args.package:
                raise CoconutException("cannot compile as both --package and --standalone")
            if args.no_write and type_checking_arg:
                raise CoconutException(
                    "cannot compile with --no-write when using --{type_checking_arg}".format(type_checking_arg=type_checking_arg),
                    extra="use 'python -m coconut.lsp check <files or dirs> --{type_checking_arg}' to type check without writing anything".format(type_checking_arg=type_checking_arg),
                )
            if args.module is not None:
                if args.source is not None:
                    raise CoconutException(
                        "cannot pass a source file/folder with -m/--module (got {source!r})".format(source=args.source),
                        extra="-m/--module compiles the module's package itself; pass arguments to the module with --argv",
                    )
                for incompatible_flag, incompatible_flag_passed in (
                    ("--interact", args.interact),
                    ("--run", args.run),
                    ("--watch", args.watch),
                    ("--no-write", args.no_write),
                ):
                    if incompatible_flag_passed:
                        raise CoconutException(
                            "cannot use -m/--module with {flag}".format(flag=incompatible_flag),
                            extra="-m/--module runs the module with 'python -m' after compiling it",
                        )
            for and_args in getattr(args, "and") or []:
                if len(and_args) > 2:
                    raise CoconutException(
                        "--and accepts at most two arguments, source and dest ({n} given: {args!r})".format(
                            n=len(and_args),
                            args=and_args,
                        ),
                    )

            # modify args
            args.run = args.run or args.interact

            # process general command args
            self.set_jobs(args.jobs, args.profile)
            if args.recursion_limit is not None:
                set_recursion_limit(args.recursion_limit)
            self.fail_fast = args.fail_fast
            self.force = args.force
            self.profile = args.profile
            self.display = args.display
            self.default_interpreter_target = "sys" if args.target is None and not args.display and not type_checking_arg else None
            self.prompt.vi_mode = args.vi_mode
            if args.style is not None:
                self.prompt.set_style(args.style)
            if args.argv is not None:
                self.argv_args = list(args.argv)
            if args.no_cache:
                self.use_cache = self.use_other_caches = False

            # execute non-compilation tasks
            if args.docs:
                launch_documentation()
            if args.tutorial:
                launch_tutorial()
            if args.ai_docs:
                logger.print(get_ai_docs())
            if args.site_uninstall:
                self.site_uninstall()
            if args.site_install:
                self.site_install()

            # format the source files (in place) before compiling them
            if args.format or args.format_check:
                if args.source is None:
                    raise CoconutException("a source file/folder must be specified with --format or --format-check")
                and_args = getattr(args, "and") or []
                # (files that don't compile get their errors from compiling them below)
                self.format_paths(
                    [args.source] + [pair[0] for pair in and_args],
                    check=args.format_check,
                    skip_syntax_errors=True,
                    line_length=args.line_length,
                )
            elif args.line_length is not None:
                logger.warn("extraneous --line-length argument passed; --line-length only applies with --format or --format-check")

            # for -m/--module, compile the module's package (python -m looks in the current directory, then the rest of sys.path)
            if args.module is not None:
                args.source = find_module_source(args.module, [os.getcwd()] + [path or os.getcwd() for path in sys.path[1:]])

            # apply the project's [tool.coconut] configuration, if any
            how_to_turn_off = self.apply_project_config(args) if args.source is not None else {}

            # process general compiler args
            if args.no_infer_variance:
                logger.warn("--no-infer-variance is deprecated; use --use-mypy-types instead")
            if args.line_numbers:
                line_numbers = True
            elif args.no_line_numbers:
                line_numbers = False
            else:
                line_numbers = (
                    not args.minify
                    or args.mypy is not None
                )
            self.setup(
                target=args.target,
                strict=args.strict,
                minify=args.minify,
                line_numbers=line_numbers,
                keep_lines=args.keep_lines,
                no_tco=args.no_tco,
                no_wrap=args.no_wrap_types,
                pure=args.pure,
                use_mypy_types=args.use_mypy_types or args.no_infer_variance or args.mypy is not None,
                how_to_turn_off=how_to_turn_off,
            )
            if not self.using_jobs:
                self.warm_up(
                    streamline=(
                        args.watch
                        or args.profile
                    ),
                    set_debug_names=(
                        args.verbose
                        or args.trace
                        or args.profile
                    ),
                )

            # (automatic compilation is on in the process that coconut-run runs the module in, so it can do all of the compiling there if
            #  the module's package can't be compiled in place)
            if args.module is not None and args.source is not None and self.compiles_to_run and not self.can_compile_to_run(
                fixpath(args.source), True, package=not args.standalone and (args.package or self.type_checking or os.path.isdir(args.source)),
            ):
                logger.log("Not compiling " + repr(args.source) + " in place, since we can't write there.")
                args.source = None

            # process mypy + pyright args and print timing info (must come after compiler setup)
            if args.mypy is not None:
                self.set_mypy_args(args.mypy)
            if args.pyright:
                self.enable_pyright(args.pyright_threads)
            elif args.pyright_threads is not None:
                logger.warn("extraneous --pyright-threads argument passed; --pyright-threads only applies with --pyright")
            if logger.verbose:
                logger.log_compiler_stats(self.comp)

            # do compilation, keeping track of compiled filepaths
            filepaths = []
            if args.source is not None:
                # process all source, dest pairs
                all_compile_path_kwargs = []
                extra_compile_path_kwargs = []
                for and_args in [(args.source, args.dest)] + (getattr(args, "and") or []):
                    if len(and_args) == 1:
                        src, = and_args
                        dest = None
                    else:
                        src, dest = and_args
                    # (notebooks can only be formatted)
                    if is_notebook_path(src) and (args.format or args.format_check):
                        continue
                    all_new_main_kwargs, all_new_extra_kwargs = self.process_source_dest(src, dest, args)
                    all_compile_path_kwargs += all_new_main_kwargs
                    extra_compile_path_kwargs += all_new_extra_kwargs

                # disable jobs if we know we're only compiling one file
                if len(all_compile_path_kwargs) <= 1 and not any(os.path.isdir(kwargs["source"]) for kwargs in all_compile_path_kwargs):
                    self.disable_jobs()

                # do main compilation
                exit_on_error = extra_compile_path_kwargs or not (
                    args.watch
                    or args.profile
                )
                self.watched_files = {} if args.watch else None
                with self.running_jobs(exit_on_error=exit_on_error):
                    for kwargs in all_compile_path_kwargs:
                        filepaths += self.compile_path(**kwargs)
                stale_paths, _ = self.warn_stale_files(all_compile_path_kwargs)

                # run type checking on compiled files
                # (with --watch, files that don't compile get checked once they do)
                # (and when compiling a directory to run it, only the ones that do get checked)
                self.run_type_checking([path for path in filepaths if os.path.isfile(path)] if args.watch or self.compiles_to_run else filepaths)

                # do extra compilation if there is any
                if extra_compile_path_kwargs:
                    with self.running_jobs(exit_on_error=exit_on_error):
                        for kwargs in extra_compile_path_kwargs:
                            extra_filepaths = self.compile_path(**kwargs)
                            internal_assert(lambda: set(extra_filepaths) <= set(filepaths), "new file paths from extra compilation", (extra_filepaths, filepaths))

            # validate args if no source is given
            elif getattr(args, "and"):
                raise CoconutException("--and should only be used for extra source/dest pairs, not the first source/dest pair")
            elif args.module is None:
                source_flags = [
                    flag for flag, flag_passed in (
                        ("--run", args.run and not args.interact),
                        ("--no-write", args.no_write),
                        ("--force", args.force),
                        ("--package", args.package),
                        ("--standalone", args.standalone),
                        ("--watch", args.watch),
                        ("--jobs", args.jobs not in (None, "0")),  # (which is what cmd_sys defaults to)
                    ) if flag_passed
                ]
                if source_flags and args.code is not None:
                    raise CoconutException(
                        "cannot use -c/--code with {flags} unless a source file/folder is also given".format(flags=" or ".join(source_flags)),
                        extra="-c/--code just runs the code it's given, without writing anything, so leave out {flags}{check_hint}".format(
                            flags=" and ".join(source_flags),
                            check_hint="; or, to check the code without running it, put it in a file and use 'coconut <file> --no-write'" if args.no_write else "",
                        ),
                    )
                elif source_flags:
                    raise CoconutException("a source file/folder must be specified when options that depend on the source are enabled")

            # run the module for -m/--module now that it's compiled
            if args.module is not None:
                self.run_module(args.module, args.source)

            # handle extra cli tasks
            if args.code is not None:
                self.set_current_dir_first()
                if not args.source:
                    self.use_interpreter_target()
                self.execute(self.parse_block(args.code, has_more_input=args.interact), filename="<coconut -c>", register_errors=True, source=args.code)
            got_stdin = False
            if args.jupyter is not None:
                self.start_jupyter(args.jupyter)
            # only read piped stdin when running from the command line, since otherwise
            #  (e.g. when using the import hook or -m/--module) the stdin belongs to the user's program
            elif interact and args.module is None and stdin_readable():
                logger.log("Reading piped input from stdin...")
                read_stdin = self.read_stdin("<stdin>")[0].replace("\r\n", "\n").replace("\r", "\n")
                if read_stdin:
                    self.set_current_dir_first()
                    if not args.source:
                        self.use_interpreter_target()
                    self.execute(self.parse_block(read_stdin, has_more_input=args.interact), filename="<stdin>", register_errors=True, source=read_stdin)
                    got_stdin = True
            if args.interact or (
                interact and not (
                    got_stdin
                    or args.source
                    or args.module
                    or args.code
                    or args.tutorial
                    or args.docs
                    or args.ai_docs
                    or args.watch
                    or args.site_uninstall
                    or args.site_install
                    or args.jupyter is not None
                    or args.mypy == [mypy_install_arg]
                )
            ):
                self.start_prompt()
            if args.watch:
                # all_compile_path_kwargs is always available here
                self.watch(all_compile_path_kwargs, filepaths, stale_paths)
            if args.profile:
                print_profiling_results()

            # make sure to return inside handling_exceptions to ensure filepaths is available
            return filepaths

    def process_source_dest(self, source, dest, args):
        """Get all the compile_path kwargs to use for the given source, dest, and args."""
        # determine source
        processed_source = fixpath(source)

        # validate args
        if is_notebook_path(source):
            raise CoconutException("can't compile notebook " + repr(source), extra="to just format the Coconut code in it, pass --format, or to check it for errors, run python -m coconut.lsp check")
        if args.watch and os.path.isfile(processed_source):
            raise CoconutException("source path %r must point to directory not file when --watch is enabled" % (source,))

        # determine dest
        if dest is None:
            if args.no_write:
                processed_dest = False  # no dest
            else:
                processed_dest = True  # auto-generate dest
        elif args.no_write:
            raise CoconutException("destination path cannot be given when --no-write is enabled")
        else:
            processed_dest = dest

        # determine package mode
        if args.package or self.type_checking:
            package = True
        elif args.standalone:
            package = False
        else:
            # auto-decide package
            if os.path.isfile(processed_source):
                # (when a file in a package is run, and imports something from that package, automatic compilation compiles the
                #  package to the same place, which would otherwise change what's running, and have both compiled again every time)
                package = (
                    self.compiles_to_run
                    and not args.no_write
                    and os.path.isfile(os.path.join(os.path.dirname(processed_source), "__init__" + code_exts[0]))
                    and self.get_package_level(processed_source, in_package=False) == 0
                )
            elif os.path.isdir(processed_source):
                package = True
            else:
                raise CoconutException("could not find source path", source)

        # when something in a directory that was already compiled to run is imported, it's already up to date there (unless it's
        #  changed since), so long as it's compiled the same way
        extra_kwargs = {}
        if self.compiles_to_run and not args.no_write:
            in_place = dest is None
            compiled_dir = self.get_compiled_dir(processed_source, in_place)
            if compiled_dir is not None and os.path.isdir(compiled_dir):
                extra_kwargs["source_dir"] = compiled_dir
                package = not args.standalone
                if not in_place:
                    rel_source = os.path.relpath(processed_source, compiled_dir)
                    processed_dest = os.path.join(self.compiled_dirs[compiled_dir, in_place], rel_source if os.path.isdir(processed_source) else os.path.dirname(rel_source))
            else:
                if not in_place and os.path.basename(processed_dest) == coconut_cache_dir:
                    processed_dest = os.path.abspath(processed_dest)
                    if not self.can_compile_to_run(processed_source, processed_dest, package):
                        processed_dest = get_cache_dir(os.path.dirname(processed_dest))
                        logger.log("Compiling " + repr(processed_source) + " to " + repr(processed_dest) + ", since " + repr(dest) + " can't be used.")
                if os.path.isdir(processed_source):
                    self.compiled_dirs[processed_source, in_place] = processed_dest

        # as in Python, a file that doesn't compile in a directory that's being compiled to run something in it only matters if it's
        #  imported, which compiles it on its own (except with -m/--module, since python -m doesn't compile anything)
        if self.compiles_to_run and args.module is None and not args.watch and os.path.isdir(processed_source):
            extra_kwargs["skip_errors"] = True

        # handle running directories
        run = args.run
        extra_compilation_tasks = []
        if run and os.path.isdir(processed_source):
            main_source = os.path.join(processed_source, "__main__" + code_exts[0])
            if not os.path.isfile(main_source):
                raise CoconutException("source directory {source} must contain a __main__{ext} when --run{implied} is enabled".format(
                    source=source,
                    ext=code_exts[0],
                    implied=" (implied by --interact)" if args.interact else "",
                ))
            # first compile the directory without --run
            run = False
            # then compile just __main__ with --run
            extra_compilation_tasks.append(dict(
                source=main_source,
                dest=processed_dest,
                package=package,
                run=True,
                # (so it's up to date by now, even with --force)
                force=False,
                already_compiled=True,
            ))

        # compile_path kwargs
        main_compilation_tasks = [
            dict(
                source=processed_source,
                dest=processed_dest,
                package=package,
                run=run,
                force=args.force,
                # (a file on its own that only gets compiled in package mode for type checking doesn't have to be in a package)
                in_package=args.package or not os.path.isfile(processed_source),
                **extra_kwargs  # no comma for py2
            ),
        ]
        return main_compilation_tasks, extra_compilation_tasks

    def get_compiled_dir(self, path, in_place):
        """Get the directory (or file) that the given path is in, or is, that's already been compiled to run (see compiled_dirs), if any."""
        directory = path
        while (directory, in_place) not in self.compiled_dirs:
            parent = os.path.dirname(directory)
            # (compile_folder skips hidden directories)
            if parent == directory or os.path.basename(directory).startswith("."):
                return None
            directory = parent
        return directory

    def can_compile_to_run(self, source, dest, package):
        """Whether the given Coconut file or folder can be compiled to dest (True for in-place) in order to run it: either we can write there,
        or everything is already compiled there, by someone who could have changed the source too."""
        source_dir = source if os.path.isdir(source) else os.path.dirname(source)
        if can_write_to(source_dir) if dest is True else can_use_cache_in(os.path.dirname(dest)):
            return True
        if dest is not True and not is_private_dir(dest, other_owners=(0, os.stat(os.path.dirname(dest)).st_uid)):
            return False
        for path in self.coconut_files_in(source):
            destdir = True if dest is True else self.get_writedir(dest, os.path.dirname(path), source_dir)
            package_level = self.get_package_level(path, source_dir=source_dir) if package else -1
            code, destpath = self.read_source(path), self.get_destpath(path, destdir)
            if not self.has_hash_of(destpath, code, package_level) and self.get_recorded_err(destpath, code, package_level) is None:
                return False
        return True

    def compile_path(self, source, dest=True, package=True, **kwargs):
        """Compile a path and return paths to compiled files."""
        if not isinstance(dest, bool):
            # (what ends with a separator is a directory; see get_destpath)
            dest = os.path.join(fixpath(dest), "") if dest.endswith(("/", os.sep)) else fixpath(dest)
        if os.path.isfile(source):
            destpath = self.compile_file(source, dest, package, **kwargs)
            return [destpath] if destpath is not None else []
        elif os.path.isdir(source):
            return self.compile_folder(source, dest, package, **kwargs)
        else:
            raise CoconutException("could not find source path", source)

    def compile_folder(self, directory, write=True, package=True, source_dir=None, skip_errors=False, **kwargs):
        """Compile a directory and return paths to compiled files (source_dir is the directory it's in that was compiled before it, if any).
        If skip_errors, files that don't compile are skipped."""
        if skip_errors:
            kwargs["handling_exceptions_kwargs"] = dict(kwargs.get("handling_exceptions_kwargs", {}), skip_errors=True)
        if not isinstance(write, bool) and os.path.isfile(write):
            raise CoconutException("destination path cannot point to a file when compiling a directory")
        to_compile = []
        for dirpath, dirnames, filenames in os.walk(directory):
            if isinstance(write, bool):
                writedir = write
            else:
                writedir = self.get_writedir(write, dirpath, directory)
            for filename in filenames:
                if os.path.splitext(filename)[1] in code_exts:
                    to_compile.append((os.path.join(dirpath, filename), writedir))
            for name in dirnames[:]:
                if should_skip_dir(os.path.join(dirpath, name)):
                    if logger.verbose:
                        logger.show_tabulated("Skipped directory", name, "(explicitly pass as source to override).")
                    dirnames.remove(name)  # directories removed from dirnames won't appear in further os.walk iterations

        inds = range(len(to_compile))
        if self.using_jobs:
            # (compiling the largest files first keeps one of them from being all that's left to do at the end, when only one
            #  process could do anything)
            inds = sorted(inds, key=lambda i: get_file_size(to_compile[i][0]), reverse=True)
        destpaths = [None] * len(to_compile)
        for i in inds:
            filepath, writedir = to_compile[i]
            with self.handling_exceptions(**kwargs.get("handling_exceptions_kwargs", {})):
                destpaths[i] = self.compile_file(filepath, writedir, package, source_dir=source_dir or directory, **kwargs)
        return [destpath for destpath in destpaths if destpath is not None]

    def warn_stale_files(self, all_compile_path_kwargs, already_shown=()):
        """Delete (with --watch, if it's certain that nothing else is there; see delete_compiled_file) or warn about (other than what's
        in already_shown) what's still there from Coconut files that were deleted or renamed, which can still be imported, in the
        directories that have just been compiled to. Returns (the set of what's left, the list of what was deleted)."""
        source_dirs = OrderedDict()
        for kwargs in all_compile_path_kwargs:
            # (what's compiled in order to run it is in __coconut_cache__, where the import hook handles this)
            if kwargs["dest"] is not False and os.path.isdir(kwargs["source"]) and not self.compiles_to_run:
                dest_dir = kwargs["source"] if kwargs["dest"] is True else fixpath(kwargs["dest"])
                source_dirs.setdefault(dest_dir, []).append(kwargs["source"])
        stale_files = OrderedDict()
        for dest_dir in source_dirs:
            stale_files.update(stale_compiled_files_in(dest_dir, source_dirs[dest_dir]))
        deleted = [path for path, source_path in stale_files.items() if self.delete_compiled_file(path, source_path)]
        for path in deleted:
            del stale_files[path]
        new_files = [(path, source_path) for path, source_path in stale_files.items() if path not in already_shown]
        if len(new_files) == 1:
            (path, source_path), = new_files
            logger.warn(
                "found " + showpath(path) + ", which was compiled from " + os.path.basename(source_path) + ", which doesn't exist",
                extra="if you deleted or renamed it, delete " + os.path.basename(path) + " too, since it can still be imported",
            )
        elif new_files:
            logger.warn(
                "found {n} files that were compiled from Coconut files that don't exist: {paths}{more}".format(
                    n=len(new_files),
                    paths=", ".join(showpath(path) for path, _ in new_files[:max_stale_files_shown]),
                    more=", ..." if len(new_files) > max_stale_files_shown else "",
                ),
                extra="if you deleted or renamed them, delete what they were compiled to too, since it can still be imported",
            )
        return set(stale_files), deleted

    def note_compiled(self, destpath, codepath, compiled, recompile=None):
        """With --watch, keep track of what's in a compiled file, and what it was compiled from, for delete_compiled_file. If it was
        already there, so that it could have been edited since it was compiled, recompile is a function that compiles it again."""
        if self.watched_files is not None:
            codepath = os.path.abspath(codepath)
            source_paths, old_checksum, recompiles = self.watched_files.get(fixpath(destpath), (frozenset(), None, {}))
            compiled_checksum = checksum(compiled.encode(default_encoding))
            if recompile is None:
                recompiles = {}
            elif compiled_checksum != old_checksum:
                recompiles = {codepath: recompile}
            # (it could be from any of the files that get compiled there, each of which gives something different, since it has its name)
            elif recompiles:
                recompiles = recompiles.copy()
                recompiles[codepath] = recompile
            # (the paths of everything that's been compiled there, the checksum of what's there, {path: recompile} if it was already there)
            self.watched_files[fixpath(destpath)] = (source_paths | {codepath}, compiled_checksum, recompiles)

    def compiles_to(self, recompile, compiled):
        """Whether the given function, which compiles something, gives exactly the given compiled code (without showing anything)."""
        old_quiet, logger.quiet = logger.quiet, True
        try:
            with logger.collect_warnings():
                return recompile() == compiled
        except Exception:
            logger.log_exc()
            return False
        finally:
            logger.quiet = old_quiet

    def delete_compiled_file(self, path, source_path):
        """With --watch, delete what the given Coconut file, which is gone, was compiled to, but only if it's certain that that's all that
        would be lost: we have to have compiled it (or found that it was up to date, and that compiling the same source again gives
        exactly what's in it), nothing can have changed it since then, and everything else that was compiled to the same path has to
        be gone too. Returns whether it was deleted."""
        if self.watched_files is None:
            return False
        source_paths, compiled_checksum, recompiles = self.watched_files.get(fixpath(path), (frozenset(), None, {}))
        try:
            if (
                os.path.abspath(source_path) not in source_paths
                or os.path.basename(path) == "__coconut__.py"
                # (a broken link could be to something that's only gone for now)
                or any(os.path.lexists(old_path) for old_path in source_paths)
                or os.path.islink(path)
            ):
                return False
            with univ_open(path, "r") as opened:
                compiled = opened.read()
            if gethash(compiled) is None or checksum(compiled.encode(default_encoding)) != compiled_checksum:
                return False
            # (someone who's moving to plain Python could have edited it before this started, and kept the line with its hash)
            if recompiles:
                if not any(self.compiles_to(recompile, compiled) for _, recompile in sorted(recompiles.items())):
                    return False
                self.watched_files[fixpath(path)] = (source_paths, compiled_checksum, {})
                # (which could have taken long enough for any of the above to change)
                return self.delete_compiled_file(path, source_path)
            retry_if_in_use(lambda: os.remove(path))
        except (OSError, IOError, ValueError):
            logger.log_exc()
            return False
        del self.watched_files[fixpath(path)]
        logger.show_tabulated("Deleted", showpath(path), "(since " + os.path.basename(source_path) + ", which it was compiled from, is gone).")
        return True

    def coconut_files_in(self, source, exts=code_exts):
        """Get the paths of the Coconut files (or the ones with other exts) in the given file or folder (skipping hidden folders and
        virtual environments, as compile_folder does)."""
        source = fixpath(source)
        if os.path.isfile(source):
            return [source]
        if not os.path.isdir(source):
            raise CoconutException("could not find source path", source)
        paths = []
        for dirpath, dirnames, filenames in os.walk(source):
            for filename in sorted(filenames):
                if os.path.splitext(filename)[1] in exts:
                    paths.append(os.path.join(dirpath, filename))
            dirnames[:] = sorted(name for name in dirnames if not should_skip_dir(os.path.join(dirpath, name)))
        return paths

    def show_formatting_diff(self, code, formatted, shown_path):
        """Show what formatting the given code would change."""
        import difflib  # (here since most commands don't need it, and starting up should be fast)
        logger.print("".join(difflib.unified_diff(
            split_lines(code, keep_newlines=True),
            split_lines(formatted, keep_newlines=True),
            fromfile=shown_path,
            tofile=shown_path + " (formatted)",
        )).rstrip("\n"))

    def format_paths(self, sources, check=False, skip_syntax_errors=False, line_length=None):
        """Format the Coconut files and notebooks in the given files/folders in place (--format),
        or show what formatting them would change (--format-check).

        Lines longer than line_length are split; if line_length is None, each file's project configuration sets it."""
        from coconut.formatter import format_code, configured_line_length
        unformatted = 0
        for source in sources:
            for path in self.coconut_files_in(source, code_exts + (notebook_ext,)):
                with self.handling_exceptions():
                    if is_notebook_path(path):
                        unformatted += self.format_notebook_file(path, check, skip_syntax_errors, line_length)
                        continue
                    # (with the line endings, which format_code keeps too)
                    code, encoding = self.read_source_and_encoding(path)
                    try:
                        formatted = format_code(code, line_length=line_length if line_length is not None else configured_line_length(path))
                    except CoconutSyntaxError:
                        if not skip_syntax_errors:
                            logger.show_tabulated("Couldn't format", showpath(path), "(doesn't compile):")
                            raise
                        if logger.verbose:
                            logger.show_tabulated("Skipped formatting", showpath(path), "(doesn't compile).")
                        continue
                    if formatted == code:
                        if logger.verbose:
                            logger.show_tabulated("Left unchanged", showpath(path), "(already formatted).")
                    elif check:
                        unformatted += 1
                        self.show_formatting_diff(code, formatted, showpath(path))
                    else:
                        contents = formatted.encode(encoding)
                        with univ_open(path, "wb") as opened:
                            opened.write(contents)
                        logger.show_tabulated("Formatted", showpath(path), ".")
        if unformatted:
            self.register_exit_code(errmsg="{n} file{s} would be reformatted".format(n=unformatted, s="s" if unformatted > 1 else ""))

    def format_notebook_file(self, path, check=False, skip_syntax_errors=False, line_length=None):
        """Format the Coconut code in the notebook at the given path in place, or with check, show what formatting it would change.
        Returns whether, with check, it would change anything."""
        contents, encoding = self.read_source_and_encoding(path)
        formatted, changed, failed = self.format_notebook(contents, path, line_length)
        if check:
            self.show_notebook_diff(changed)
        elif changed:
            new_contents = formatted.encode(encoding)
            with univ_open(path, "wb") as opened:
                opened.write(new_contents)
            logger.show_tabulated("Formatted", showpath(path), ".")
        if not changed and not failed and logger.verbose:
            logger.show_tabulated("Left unchanged", showpath(path), "(already formatted).")
        for shown_path, err in failed:
            if skip_syntax_errors:
                self.warn_unformatted_cell(shown_path, err)
            else:
                logger.show_tabulated("Couldn't format", shown_path, "(doesn't compile):")
                with self.handling_exceptions():
                    raise err
        return check and bool(changed)

    def format_notebook(self, contents, path, line_length=None):
        """Format the Coconut code in the notebook at the given path that has the given contents, returning (the new contents, the
        cells that were changed, as (cell, old source, new source)s, the cells that couldn't be formatted, as (cell, error)s)."""
        from coconut.formatter import format_code, configured_line_length
        from coconut.notebooks import InvalidNotebook, format_notebook, shown_cell
        if line_length is None:
            line_length = configured_line_length(path)
        try:
            formatted, changed, failed = format_notebook(contents, partial(format_code, line_length=line_length))
        except InvalidNotebook as err:
            raise CoconutException("couldn't read notebook " + showpath(path) + ": " + str(err))
        changed, failed = ([(shown_cell(showpath(path), cell[0]),) + cell[1:] for cell in cells] for cells in (changed, failed))
        return formatted, changed, failed

    def warn_unformatted_cell(self, shown_path, err):
        """Warn that a cell of a notebook was left as it was because of the given error, for when that isn't an error itself."""
        logger.warn("left " + shown_path + " as it was, since it doesn't compile: " + str(err))

    def show_notebook_diff(self, changed):
        """Show what formatting a notebook would change, given the cells that format_notebook gives."""
        for shown_path, source, formatted in changed:
            self.show_formatting_diff(source + "\n", formatted + "\n", shown_path)

    def read_stdin(self, shown_path):
        """Read the Coconut code on standard input, returning (the code, with its line endings as they are, the encoding that it's in)."""
        # (reading bytes also means that the code is in UTF-8, as in a file, whatever Python uses for text by default)
        code = getattr(sys.stdin, "buffer", sys.stdin).read()
        return self.decode_source(code, shown_path) if isinstance(code, bytes) else (code, default_encoding)

    def format_stdin(self, check=False, line_length=None, filename=None):
        """Format the Coconut code on standard input, writing the formatted code to standard output,
        or with check, show what formatting it would change.

        filename is the path of the file the code comes from, if any, which sets the project configuration that applies
        (else it's the current directory's), and whether it's a notebook."""
        from coconut.formatter import format_code, configured_line_length
        # (reading and writing bytes keeps \r\n line endings, which format_code keeps too)
        shown_path = showpath(filename) if filename is not None else "<stdin>"
        code, encoding = self.read_stdin(shown_path)
        if filename is not None and is_notebook_path(filename):
            formatted, changed, failed = self.format_notebook(code, filename, line_length)
            for shown_cell_path, err in failed:
                self.warn_unformatted_cell(shown_cell_path, err)
            show_diff = partial(self.show_notebook_diff, changed)
        else:
            if line_length is None:
                line_length = configured_line_length(filename if filename is not None else os.getcwd())
            formatted = format_code(code, line_length=line_length)
            show_diff = partial(self.show_formatting_diff, code, formatted, shown_path)
        if check:
            if formatted != code:
                show_diff()
                self.register_exit_code(errmsg=shown_path + " would be reformatted")
        else:
            with writing_output():
                if PY2 or hasattr(sys.stdout, "buffer"):
                    getattr(sys.stdout, "buffer", sys.stdout).write(formatted.encode(encoding))
                else:
                    sys.stdout.write(formatted)
                sys.stdout.flush()

    @staticmethod
    def get_writedir(dest, dirpath, source_dir):
        """Get the directory to compile the files in dirpath to when compiling source_dir to dest."""
        # (with a separator at the end so that get_destpath knows that it's a directory even if there's a '.' in its name)
        return os.path.join(dest, os.path.relpath(dirpath, source_dir), "")

    @staticmethod
    def get_destpath(filepath, write):
        """Get the path to compile the given file to for the given destination (a file, a directory, True for in-place, or False for none)."""
        set_ext = False
        if write is False:
            destpath = None
        elif write is True:
            destpath = filepath
            set_ext = True
        elif os.path.splitext(write)[1] and not os.path.isdir(write):
            # write is a file; it is the destination filepath
            destpath = write
        else:
            # write is a dir; make the destination filepath by adding the filename
            destpath = os.path.join(write, os.path.basename(filepath))
            set_ext = True
        if set_ext:
            base, ext = os.path.splitext(os.path.splitext(destpath)[0])
            if not ext:
                ext = comp_ext
            destpath = fixpath(base + ext)
        return destpath

    def compile_file(self, filepath, write=True, package=False, force=False, **kwargs):
        """Compile a file and return the compiled file's path."""
        destpath = self.get_destpath(filepath, write)
        if filepath == destpath:
            raise CoconutException("cannot compile " + showpath(filepath) + " to itself", extra="incorrect file extension")
        if destpath is not None:
            dest_ext = os.path.splitext(destpath)[1]
            if dest_ext in code_exts:
                if force:
                    logger.warn("found destination path with " + dest_ext + " extension; compiling anyway due to --force")
                else:
                    raise CoconutException(
                        "found destination path with " + dest_ext + " extension; aborting compilation",
                        extra="pass --force to override",
                    )
        if destpath is not None:
            self.dest_to_source[fixpath(destpath)] = filepath
        self.compile(filepath, destpath, package, force=force, **kwargs)
        return destpath

    def read_source(self, path):
        """Read the code in the given Coconut file."""
        code, _ = self.read_source_and_encoding(path)
        return code.replace("\r\n", "\n").replace("\r", "\n")

    def read_source_and_encoding(self, path):
        """Get (the code in the given Coconut file, with its line endings as they are, the encoding that it's in)."""
        with univ_open(path, "rb") as opened:
            contents = opened.read()
        try:
            return self.decode_source(contents, showpath(path))
        except CoconutSyntaxError as err:
            syntax_err = err
        raise syntax_err.python_syntax_err(os.path.abspath(path), "") if self.raise_errors else syntax_err

    def decode_source(self, contents, shown_path):
        """Decode the contents of the Coconut file shown as shown_path, returning (the code, the encoding that it's in)."""
        encoding, coding_ln = get_source_encoding(contents)
        try:
            return contents.decode(encoding), encoding
        except LookupError:
            message, ln = "unknown encoding '" + encoding + "'", coding_ln
        except UnicodeError as err:
            if coding_ln is None:
                message = "found a character that isn't encoded in UTF-8 (save the file as UTF-8 to fix)"
            else:
                message = "found a character that isn't encoded in {encoding}, which is what line {coding_ln} says that the file is in".format(
                    encoding=encoding,
                    coding_ln=coding_ln,
                )
            ln = contents.count(b"\n", 0, getattr(err, "start", 0)) + 1
        raise CoconutSyntaxError(message, ln=ln, filename=shown_path)

    def compile(self, codepath, destpath=None, package=False, run=False, force=False, show_unchanged=True, handling_exceptions_kwargs={}, callback=None, in_package=True, source_dir=None, already_compiled=False):
        """Compile a source Coconut file to a destination Python file (source_dir is the directory being compiled that it's in, if any, and
        already_compiled is for when this has just compiled it, and so has already shown it)."""
        code = self.read_source(codepath)

        # the package level is needed even when not writing (e.g. with --no-write)
        package_level = self.get_package_level(codepath, in_package, source_dir) if package is True else -1
        if destpath is not None:
            destpath = fixpath(destpath)
            destdir = os.path.dirname(destpath)
            ensure_dir(destdir, logger=logger, required=True)
            if package is True and package_level == 0:
                self.create_package(destdir)

        parse_kwargs = dict(
            codepath=codepath,
            destpath=destpath,
        )
        if package is True:
            parse_method = "parse_package"
            parse_kwargs["package_level"] = package_level
        elif package is False:
            parse_method = "parse_file"
        else:
            raise CoconutInternalException("invalid value for package", package)

        unchanged_compiled = None if force else self.has_hash_of(destpath, code, package_level)
        if unchanged_compiled:
            self.note_compiled(destpath, codepath, unchanged_compiled, lambda: getattr(self.comp, parse_method)(code, use_cache=False, **parse_kwargs))
            if show_unchanged and not already_compiled:
                logger.show_tabulated("Left unchanged", showpath(destpath), "(pass --force to overwrite).")
            if self.display and not already_compiled:
                logger.print(unchanged_compiled)
            if run:
                self.execute_file(destpath)
            if callback is not None:
                callback(destpath)

        else:
            # (what doesn't compile is only compiled again once it's changed)
            recorded_err = None if force or not self.use_other_caches else self.get_recorded_err(destpath, code, package_level)
            if recorded_err is not None:
                if handling_exceptions_kwargs.get("skip_errors"):
                    logger.log("Skipped " + repr(codepath) + ", since it hasn't changed since it didn't compile.")
                    return
                if self.raise_errors:
                    recorded_err.filename = os.path.abspath(codepath)
                    raise recorded_err

            logger.show_tabulated("Compiling", showpath(codepath), "...")

            def syntax_err_callback(err):
                self.record_err(err, codepath, destpath, code, package_level)

            def inner_callback(compiled):
                if destpath is None:
                    logger.show_tabulated("Compiled", showpath(codepath), "without writing to file.")
                else:
                    write_atomically(destpath, compiled)
                    self.note_compiled(destpath, codepath, compiled)
                    self.remove_recorded_err(destpath)
                    logger.show_tabulated("Compiled to", showpath(destpath), ".")
                if self.display:
                    logger.print(compiled)
                if run:
                    if destpath is None:
                        # run under a filename so that tracebacks show the compiled lines,
                        #  just as they would if the compiled file had been written
                        self.execute(compiled, path=codepath, allow_show=False, filename="<compiled from " + os.path.abspath(codepath) + ">", source_path=os.path.abspath(codepath))
                    else:
                        self.execute_file(destpath)
                if callback is not None:
                    callback(destpath)

            self.submit_comp_job(codepath, inner_callback, syntax_err_callback, handling_exceptions_kwargs, parse_method, code, use_cache=self.use_cache, **parse_kwargs)

    def get_package_level(self, codepath, in_package=True, source_dir=None):
        """Get the relative level to the base directory of the package (which there has to be one of if in_package).

        The directories in between don't all have to have an __init__ (Python treats those that don't as namespace packages),
        so long as they're inside of source_dir, since then the whole package is getting compiled."""
        check_dir = os.path.dirname(os.path.abspath(codepath))
        source_dir = None if source_dir is None else os.path.abspath(source_dir)
        in_source_dir = source_dir is not None and check_dir.startswith(os.path.join(source_dir, ""))
        package_level = None
        levels_up = 0
        while True:
            if any(os.path.exists(os.path.join(check_dir, "__init__" + ext)) for ext in code_exts):
                package_level = levels_up
            else:
                # (in a package that's only partly in Coconut, the __init__ can be a Python file, and folders of tests for pytest,
                #  which finds them by these names, usually don't have one)
                if (
                    levels_up == 0 and self.settings.strict and in_package and check_dir not in self.dirs_missing_init
                    and not os.path.exists(os.path.join(check_dir, "__init__" + comp_ext))
                    and not re.match(r"test_|.*_test\Z", os.path.splitext(os.path.basename(codepath))[0])
                ):
                    self.dirs_missing_init |= {check_dir}
                    logger.warn("missing __init__" + code_exts[0] + " in package", check_dir, extra=self.settings.turn_off("strict") + " to dismiss")
                if not in_source_dir:
                    break
            parent_dir = os.path.dirname(check_dir)
            if parent_dir == check_dir:
                break
            check_dir = parent_dir
            levels_up += 1
            if check_dir == source_dir:
                in_source_dir = False
        return package_level or 0

    def create_package(self, dirpath, retries_left=create_package_retries):
        """Set up a package directory."""
        filepath = os.path.join(dirpath, "__coconut__.py")
        header = self.comp.getheader("__coconut__")
        try:
            # (this gets called for every file directly in the package, and something else could be importing it)
            if os.path.isfile(filepath):
                with univ_open(filepath, "rb") as opened:
                    if opened.read().replace(b"\r\n", b"\n") == header.encode(default_encoding):
                        return
            write_atomically(filepath, header)
        except (OSError, IOError):
            logger.log_exc()
            if retries_left <= 0:
                logger.warn("Failed to write header file at", filepath)
            else:
                import random  # (here since this almost never happens, and starting up should be fast)
                # sleep a random amount of time from 0 to 0.1 seconds to
                #  stagger calls across processes
                time.sleep(random.random() / 10)
                self.create_package(dirpath, retries_left - 1)

    def submit_comp_job(self, path, callback, syntax_err_callback, handling_exceptions_kwargs, method, *args, **kwargs):
        """Submits a job on self.comp to be run in parallel."""
        if self.executor is None:
            with self.handling_exceptions(**handling_exceptions_kwargs):
                syntax_err = None
                try:
                    # (if it's going to be skipped if it doesn't compile, it shouldn't show any warnings if it doesn't either)
                    with logger.collect_warnings() if handling_exceptions_kwargs.get("skip_errors") else noop_ctx() as collected_warnings:
                        compiled = getattr(self.comp, method)(*args, **kwargs)
                except CoconutSyntaxError as err:
                    syntax_err_callback(err)
                    if not self.raise_errors:
                        raise
                    syntax_err = err.python_syntax_err(os.path.abspath(path), args[0])
                # (raised here so that it doesn't show the error that it was made from too)
                if syntax_err is not None:
                    raise syntax_err
                with logger.limiting_repeated_warnings():
                    for warning in collected_warnings or ():
                        logger.warn_err(warning)
                callback(compiled)
        # (nothing else should get compiled once what was reading our output has gone away)
        elif not self.output_is_closed:
            path = showpath(path)
            with logger.in_path(path):  # pickle the compiler in the path context
                future = self.executor.submit(multiprocess_wrapper(self.comp, method), *args, **kwargs)
                self.unfinished_jobs.append(path)
                self.job_futures.append(future)

                def callback_wrapper(completed_future):
                    """Ensures that all errors are always caught, since errors raised in a callback won't be propagated."""
                    if completed_future.cancelled():
                        return
                    with logger.in_path(path):  # handle errors in the path context
                        with self.handling_exceptions(**handling_exceptions_kwargs):
                            try:
                                result = completed_future.result()
                            except CoconutSyntaxError as err:
                                syntax_err_callback(err)
                                raise
                            callback(result)
                    self.unfinished_jobs.remove(path)
                future.add_done_callback(callback_wrapper)

    def get_broken_jobs(self):
        """Get the paths of the files that were being compiled when one of the processes that --jobs uses died."""
        # (every file that hasn't been compiled yet gets an error then, but only the first ones were being compiled)
        if self.broken_jobs is None:
            self.broken_jobs = self.unfinished_jobs[:getattr(self.executor, "_max_workers", None)]
        return self.broken_jobs

    def register_exit_code(self, code=1, errmsg=None, err=None):
        """Update the exit code and errmsg."""
        if err is not None:
            internal_assert(errmsg is None, "register_exit_code accepts only one of errmsg or err")
            if logger.verbose:
                errmsg = format_error(err)
            else:
                errmsg = err.__class__.__name__
        if code:
            if errmsg is not None:
                if self.errmsg is None:
                    self.errmsg = errmsg
                elif errmsg not in self.errmsg:
                    if logger.verbose:
                        self.errmsg += "\nAnd error: " + errmsg
                    else:
                        self.errmsg += "; " + errmsg
            self.exit_code = code or self.exit_code

    @contextmanager
    def handling_exceptions(self, exit_on_error=None, error_callback=None, skip_errors=False):
        """Perform proper exception handling (if skip_errors, errors are only logged)."""
        if exit_on_error is None:
            exit_on_error = self.fail_fast
        try:
            if self.using_jobs:
                with handling_broken_process_pool(self.get_broken_jobs):
                    yield
            else:
                yield
        # make sure we don't catch GeneratorExit below
        except GeneratorExit:
            raise
        except SystemExit as err:
            self.register_exit_code(err.code)
            if error_callback is not None:
                error_callback(err)
        except BaseException as err:
            if skip_errors and isinstance(err, Exception) and not is_closed_output_error(err):
                logger.log_exc()
                return
            # (errors raised in the callbacks that --jobs uses wouldn't be propagated)
            if self.raise_errors and not self.using_jobs:
                raise
            output_is_closed = is_closed_output_error(err)
            if not output_is_closed:
                try:
                    if isinstance(err, CoconutException):
                        logger.print_exc()
                    # (such as not being allowed to read the source or write the compiled code)
                    elif isinstance(err, EnvironmentError) and getattr(err, "filename", None) is not None:
                        logger.print_exc(show_tb=logger.verbose)
                    # (when a process dies, every file that hasn't been compiled yet gets the same error, so only show it once)
                    elif not isinstance(err, KeyboardInterrupt) and not (isinstance(err, BrokenProcessPoolException) and self.shown_broken_jobs):
                        logger.print_exc()
                        logger.printerr(report_this_text)
                except EnvironmentError as show_err:
                    if not is_closed_output_error(show_err):
                        raise
                    err = show_err
                    output_is_closed = True
            if isinstance(err, BrokenProcessPoolException):
                self.shown_broken_jobs = True
            # (when what was reading our output goes away, as in 'coconut ... | head', we just stop, without saying anything)
            if output_is_closed:
                self.output_is_closed = True
                discard_output()
                self.register_exit_code()
                for future in self.job_futures:
                    future.cancel()
            else:
                self.register_exit_code(err=err)
            if error_callback is not None:
                error_callback(err)
            # (exiting from a callback that --jobs or --watch uses wouldn't exit the program)
            elif output_is_closed and not self.using_jobs:
                sys.exit(self.exit_code)
        if exit_on_error:
            self.exit_on_error()

    def set_jobs(self, jobs, profile=False):
        """Set --jobs."""
        if profile and jobs is None:
            jobs = 0
        if jobs in (None, "sys"):
            self.jobs = jobs
        else:
            try:
                jobs = int(jobs)
            except ValueError:
                jobs = -1  # will raise error below
            if jobs < 0:
                raise CoconutException("--jobs must be an integer >= 0 or 'sys'")
            self.jobs = jobs
        if WASM and self.jobs not in (0, 1, None):
            if self.jobs != "sys":
                logger.warn("got --jobs {jobs} but this platform (WebAssembly) has no processes; disabling --jobs".format(jobs=self.jobs))
            self.jobs = 0
        elif self.using_jobs and imports_block_threads():
            logger.log("disabling --jobs, since this was started by an import")
            self.jobs = 0
        logger.log("Jobs:", self.jobs)
        if profile and self.jobs != 0:
            raise CoconutException("--profile incompatible with --jobs {jobs}".format(jobs=jobs))

    def disable_jobs(self):
        """Disables use of --jobs."""
        if self.jobs not in (0, 1, None):
            logger.warn("got --jobs {jobs} but only compiling one file; disabling --jobs".format(jobs=self.jobs))
        self.jobs = 0
        logger.log("Jobs:", self.jobs)

    def get_max_workers(self):
        """Get the max_workers to use for creating ProcessPoolExecutor."""
        jobs = self.jobs if self.jobs is not None else base_default_jobs
        if jobs == "sys":
            return None
        elif WINDOWS:
            return min(jobs, max_windows_jobs)
        else:
            return jobs

    @property
    def using_jobs(self):
        """Determine whether or not multiprocessing is being used."""
        max_workers = self.get_max_workers()
        return max_workers is None or max_workers > 1

    @contextmanager
    def running_jobs(self, exit_on_error=True):
        """Initialize multiprocessing."""
        with self.handling_exceptions(exit_on_error=exit_on_error):
            if self.using_jobs:
                from concurrent.futures import ProcessPoolExecutor
                import multiprocessing
                # (on Python 3.14+ other than on Windows and macOS, the processes come from a server process that hasn't imported
                #  anything by default, so each of them would have to import the compiler for itself)
                if PY34 and multiprocessing.get_start_method() == "forkserver":
                    multiprocessing.set_forkserver_preload(["__main__", "coconut.compiler"])
                self.unfinished_jobs = []
                self.job_futures = []
                self.broken_jobs = None
                self.shown_broken_jobs = False
                self.executor = ProcessPoolExecutor(self.get_max_workers(), **(dict(initializer=exit_with_parent) if PY37 else {}))
                thread_wakeup = getattr(self.executor, "_queue_management_thread_wakeup", None)
                try:
                    with self.executor:
                        yield
                finally:
                    # (below Python 3.9, Python still tries to wake up the executor's thread when exiting, after having closed the
                    #  pipe that it does that with, if anything still refers to the thread, such as the traceback of an error
                    #  from a callback)
                    if getattr(getattr(thread_wakeup, "_writer", None), "closed", False):
                        thread_wakeup.wakeup = lambda: None
                    self.executor = None
                    self.job_futures = ()
            else:
                yield
        if self.output_is_closed:
            sys.exit(self.exit_code)

    def has_hash_of(self, destpath, code, package_level):
        """Get the compiled code in a file if it has the hash of the code (or else False)."""
        if destpath is not None and os.path.isfile(destpath):
            with univ_open(destpath, "r") as opened:
                compiled = opened.read()
            hashash = gethash(compiled)
            if hashash is not None:
                newhash = self.settings.genhash(code, package_level)
                if hashash == newhash:
                    return compiled
                logger.log("old __coconut_hash__", hashash, "!= new __coconut_hash__", newhash)
        return False

    @staticmethod
    def get_err_path(destpath):
        """Get the path to record the error in what would be compiled to destpath at (see record_err), or None if it shouldn't be recorded,
        which it only is in __coconut_cache__."""
        if destpath is None or coconut_cache_dir not in os.path.dirname(destpath).split(os.path.sep):
            return None
        return destpath + recorded_err_ext

    def get_err_hash(self, code, package_level):
        """Get a hash of what the errors in the given code depend on."""
        # (including the version of Python, which can have errors of its own for what the code compiles to)
        return self.settings.genhash(code, package_level) + " " + ver_tuple_to_str(sys.version_info[:3])

    def record_err(self, err, codepath, destpath, code, package_level):
        """Record the given CoconutSyntaxError in the given code, so that no other process that imports the package that it's in has to
        parse it again to find that it's still there."""
        err_path = self.get_err_path(destpath)
        # (an error in Coconut itself could be from anything)
        if err_path is None or isinstance(err, CoconutInternalException):
            return
        python_err = err.python_syntax_err(os.path.abspath(codepath), code)
        try:
            write_atomically(err_path, json.dumps({
                "hash": self.get_err_hash(code, package_level),
                "err": {attr: getattr(python_err, attr, None) for attr in err.python_syntax_err_attrs},
            }))
        except (OSError, IOError):
            logger.log_exc()

    def remove_recorded_err(self, destpath):
        """Delete what record_err recorded for what's now been compiled to destpath, if anything."""
        err_path = self.get_err_path(destpath)
        if err_path is not None and os.path.isfile(err_path):
            try:
                os.remove(err_path)
            except OSError:
                logger.log_exc()

    def get_recorded_err(self, destpath, code, package_level):
        """Get the SyntaxError (without its filename) that record_err recorded for the given code, or None if there isn't one."""
        err_path = self.get_err_path(destpath)
        if err_path is None or not os.path.isfile(err_path):
            return None
        try:
            with univ_open(err_path, "r") as opened:
                recorded = json.loads(opened.read())
            if recorded["hash"] != self.get_err_hash(code, package_level):
                return None
            err = SyntaxError(recorded["err"]["msg"])
            for attr, val in recorded["err"].items():
                if val is not None:
                    setattr(err, attr, val)
            return err
        except Exception:
            logger.log_exc()
            return None

    def get_input(self, more=False):
        """Prompt for code input."""
        received = None
        try:
            received = self.prompt.input(more)
        except KeyboardInterrupt:
            # (prompt_toolkit already goes to the next line)
            logger.printerr("KeyboardInterrupt" if self.prompt.uses_prompt_toolkit() else "\nKeyboardInterrupt")
        except EOFError:
            logger.print()
            self.exit_runner()
        else:
            if received.startswith(exit_chars):
                self.exit_runner()
                received = None
        return received

    def start_running(self):
        """Start running the Runner. When the interpreter's prompt can come up while the compiler and the Runner are
        still being set up (see can_set_up_in_background), they're set up in the background, and whatever needs them
        waits for them (see finish_background_setup)."""
        self.set_current_dir_first()
        if self.background_setup is None and self.can_set_up_in_background():
            self.set_sys_vars()
            # (prompt_toolkit is loaded first, so that bringing up the prompt doesn't have to share the CPU with setting up)
            self.prompt.prepare()
            # the header is only run in the Runner's variables in the background if the prompt would run it
            #  (to complete input) before the first input, since otherwise the first input runs it (see finish_background_setup)
            background_setup = BackgroundCall(partial(self.set_up_runner, run_header=self.prompt.uses_prompt_toolkit()))
            try:
                background_setup.start()
            except RuntimeError:  # (if threads can't be started)
                logger.log_exc()
            else:
                self.background_setup = background_setup
                self.prompt.set_runner(PendingRunner(self.get_background_runner))
        if self.background_setup is None:
            self.comp.warm_up(enable_incremental_mode=interpreter_uses_incremental)
            self.check_runner()
        self.running = True
        logger.log("Time till prompt: " + str(get_clock_time() - first_import_time) + " secs")

    def can_set_up_in_background(self):
        """Whether the compiler and the Runner can be set up in the background while the interpreter's prompt comes up:
        only when the prompt reads from a terminal, there's something slow left to set up, and setting it up can't print
        over the prompt (as with --verbose, --trace, or --profile), make the prompt wait anyway (as Python 2's global
        import lock would), or have to be done in the main thread (which, e.g., --stack-size runs everything outside of)."""
        return (
            PY34  # (for threading.main_thread)
            and threading.current_thread() is threading.main_thread()
            and stdin_is_tty()
            and not (logger.verbose or logger.tracing or self.profile)
            and (self._comp is None or self.runner is None)
        )

    def set_up_runner(self, run_header):
        """Set up the compiler and the Runner for the interpreter (in the background; see start_running), and, if
        run_header, run the header in the Runner's variables (which the prompt completes). Return the Runner, and the
        exc_info of the error running the header raised, if it raised one (see finish_background_setup)."""
        self.comp.warm_up(enable_incremental_mode=interpreter_uses_incremental)
        runner = self.ensure_runner()
        header_exc_info = None
        if run_header:
            try:
                runner.run_header()
            except (Exception, AssertionError):
                header_exc_info = sys.exc_info()
        return runner, header_exc_info

    def background_setup_succeeded(self):
        """Whether finish_background_setup has nothing to wait for or report."""
        background_setup = self.background_setup
        if background_setup is None:
            return True
        result = background_setup.result_if_finished()
        return result is not None and result[1] is None and not background_setup.held_output

    def get_background_runner(self):
        """The Runner that was set up in the background (see start_running), if it's ready, or else None (without waiting for it)."""
        background_setup = self.background_setup
        if background_setup is None:
            return self.runner
        result = background_setup.result_if_finished()
        return None if result is None else result[0]

    def finish_background_setup(self):
        """If the compiler and the Runner are being set up in the background (see start_running), wait for them (unless
        this is being called from setting them up), and report any error as it would have been reported if they had
        been set up here: an error setting up the compiler or the Runner is raised, and an error running the header is
        reported as the prompt reports it when it runs into it while completing the first input (switching to --style
        none). Everything that uses the compiler or the Runner calls this first."""
        background_setup = self.background_setup
        if background_setup is None or background_setup.in_thread():
            return
        # (a KeyboardInterrupt while waiting leaves them being set up in the background)
        background_setup.join()
        self.background_setup = None
        runner, header_exc_info = background_setup.get_result()
        self.prompt.set_runner(runner)
        if header_exc_info is not None:
            self.prompt.stop_using_prompt_toolkit(header_exc_info[1])

    def start_prompt(self):
        """Start the interpreter."""
        logger.show(
            "Coconut Interpreter v{co_ver} (Python {py_ver}):".format(
                co_ver=VERSION,
                py_ver=".".join(str(v) for v in sys.version_info[:2]),
            ),
        )
        logger.show("(enter 'exit()' or press Ctrl-D to end)")
        self.use_interpreter_target()
        self.prompt.set_input_checkers(self.needs_more_input, self.get_next_indent)
        self.start_running()
        num_inputs = 0
        while self.running:
            try:
                code = self.get_input()
                if code:
                    # (the compiler and the Runner may still be being set up in the background)
                    self.finish_background_setup()
                    if self.run_interpreter_command(code.strip()):
                        continue
                    # (in case handle_input has been replaced)
                    self.whole_input = code
                    compiled = self.handle_input(code)
                    if compiled:
                        num_inputs += 1
                        self.execute(compiled, use_eval=None, filename="<coconut-input-{n}>".format(n=num_inputs), source=self.whole_input)
            except KeyboardInterrupt:
                logger.printerr("\nKeyboardInterrupt")
        # (an error setting up the compiler and the Runner in the background is still reported, but exiting doesn't wait for them)
        if self.background_setup is not None and self.background_setup.is_finished():
            self.finish_background_setup()

    def run_interpreter_command(self, name):
        """If the given input is just the name of a function that can also be used in the interpreter without calling it, as in
        Python 3.13+, and that name hasn't been redefined, do what calling it would, and return whether that was done."""
        if name not in interpreter_exit_names + (interpreter_help_name, interpreter_clear_name) or name in self.runner.vars:
            return False
        if name in interpreter_exit_names:
            self.exit_runner()
            return True
        if name == interpreter_help_name:
            help()
            return True
        return self.prompt.clear_screen()

    def use_interpreter_target(self):
        """Without a --target, compile the input of the interpreter, -c, or a pipe for the Python it's running on, since nothing else will
        run it (unless --display shows what it's compiled to, or earlier code has already been run in the same variables)."""
        if self.default_interpreter_target is not None and (self.runner is None or not self.runner.has_run_header):
            _, args = self.settings.__reduce__()
            self.setup(self.default_interpreter_target, *args[1:])

    def exit_runner(self, exit_code=0):
        """Exit the interpreter."""
        self.register_exit_code(exit_code)
        self.running = False

    def needs_more_input(self, code, pasted=False):
        """Determine whether the interpreter should wait for more lines after the given input. As in Python's interpreter, a
        blank line ends anything other than unclosed strings and brackets, and input that opens a block only ends there, unless
        there's another statement after the block or, if pasted, all of it was pasted at once."""
        # (while the compiler isn't ready, or if it couldn't be set up, handle_input prompts for any more lines instead)
        if not code.strip() or not self.background_setup_succeeded():
            return False
        if self.unfinished_input:
            code = self.unfinished_input + "\n" + code
        lines = code.split("\n")
        if len(lines) > 1 and not lines[-1].strip():
            needs_more = self.comp.needs_more_lines(code, after_blank_line=True)
        elif self.comp.needs_more_lines(code):
            # (as in 'x =', which isn't the start of anything, unlike 'def f(x) =')
            needs_more = not (
                len(lines) == 1
                and code.rstrip().endswith("=")
                and self.comp.check_complete(code + "\n    pass", after_blank_line=True) == "invalid"
            )
        elif pasted:
            # (parsing all of a long paste here would take a while in which Ctrl-C can't stop it, so only look for what only needs more
            #  lines because of its last one, like a decorator, which isn't one that's just the end of a string or brackets)
            last_line = lines[-1].strip()
            needs_more = not self.comp.needs_more_lines(last_line) and self.comp.check_complete(last_line, after_blank_line=True) == "incomplete"
        elif self.comp.remove_strs(code) is not None and self.comp.opens_block(code):
            needs_more = lines[-1][:1].isspace() or self.comp.opens_block(lines[-1]) or self.comp.check_complete(lines[-1]) != "complete"
        else:
            needs_more = self.comp.check_complete(code) == "incomplete"
        if not needs_more:
            self.finished_input = code
        return needs_more

    def get_next_indent(self, code):
        """Get the indentation that the prompt should start the line after the given input with."""
        return self.comp.get_next_indent(self.unfinished_input + "\n" + code if self.unfinished_input else code)

    def handle_input(self, code):
        """Compile Coconut interpreter input, asking for more lines while more of them are needed (see needs_more_input),
        which the prompt already has if it edits input with several lines, unless the compiler wasn't ready yet."""
        # (code with several lines that the prompt didn't check was all pasted at once)
        pasted = code != self.finished_input and "\n" in code
        prompted = False
        if pasted:
            code = clean_pasted_code(code)
        while code != self.finished_input and self.needs_more_input(code, pasted):
            pasted, prompted = False, True
            self.unfinished_input = code
            try:
                more_code = self.get_input(more=True)
            finally:
                self.unfinished_input = ""
            if more_code is None:
                return None
            code += "\n" + more_code
        if prompted:
            # (so that all of it can be recalled at once, rather than only each of its lines)
            self.prompt.add_to_history(code)
        self.finished_input = None
        self.whole_input = code
        try:
            return self.parse_block(code)
        except CoconutException:
            logger.print_exc()
        return None

    def execute(self, compiled=None, path=None, use_eval=False, allow_show=True, filename=None, register_errors=False, source=None, source_path=None):
        """Execute compiled code.

        If register_errors, an error in the code (that doesn't exit), or that type checking finds in it, still makes Coconut's exit code 1.
        The Coconut source the code was compiled from (or the path to it), if given with a filename,
        lets tracebacks show the Coconut source that each line of the code came from."""
        self.check_runner(argv_source_path=path or "")
        if compiled is not None:

            if filename is not None and (source is not None or source_path is not None):
                register_coconut_source(filename, source=source, source_path=source_path)

            if allow_show and self.display:
                logger.print(compiled)

            if path is None:  # header is not included
                if PY2:
                    # (Python 2 doesn't run text with a coding line, such as one at the start of what's on standard input)
                    compiled = rem_encoding(compiled)
                if not self.type_checking:
                    no_str_code = self.comp.remove_strs(compiled)
                    if no_str_code is not None:
                        result = mypy_builtin_regex.search(no_str_code)
                        if result:
                            logger.warn("found type-checking-only built-in " + repr(result.group(0)) + "; pass --mypy to use such built-ins at the interpreter")

            else:  # header is included
                compiled = rem_encoding(compiled)
                self.set_script_dir(path)

            self.runner.run(
                compiled,
                use_eval=use_eval,
                path=path,
                all_errors_exit=path is not None,
                filename=filename,
                on_error=self.register_exit_code if register_errors else None,
                # (Coconut already gave the warnings Python's compiler gives for the code it compiled, at the Coconut source)
                ignore_compile_warnings=self.comp.compiled_code_runs_here(),
            )

            self.run_type_checking(code=self.runner.was_run_code(), register_errors=register_errors)

    def run_module(self, module, source=None):
        """Run the given module, whose source (see find_module_source) has been compiled, with python -m, passing it any --argv arguments."""
        # make sure anything we've printed shows up before the module's output
        sys.stdout.flush()
        sys.stderr.flush()
        run_args = [sys.executable, "-m", module] + (self.argv_args or [])
        env = os.environ.copy()
        # coconut-run turns on automatic compilation there (see the sitecustomize module in auto_compilation_site_dir)
        if self.compiles_to_run:
            env[py_str("PYTHONPATH")] = os.pathsep.join([native_filename(auto_compilation_site_dir)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
        # if automatic compilation is on there (which it also is with --site-install), it should compile whatever else the module
        #  imports the same way, and shouldn't compile what's just been compiled again
        env[py_str(auto_compilation_env_var)] = py_str(json.dumps(self.get_auto_compilation_info(
            self.settings.get_cli_args(),
            {} if source is None else {(fixpath(source), True): True},
        )))
        self.register_exit_code(run_cmd(run_args, raise_errs=False, env=env))

    @staticmethod
    def get_auto_compilation_info(args, compiled_dirs):
        """Get what another process needs to know (as something that JSON can have) for automatic compilation to compile with the given
        command-line arguments there and not compile the given compiled_dirs again."""
        return {
            "args": args + (["--quiet"] if logger.quiet is True else []) + ["--silence-warnings=" + regex.pattern for regex in logger.silenced_warnings],
            "compiled_dirs": [[source, in_place, dest] for (source, in_place), dest in compiled_dirs.items()],
            "user_cache_sources": user_cache_sources,
        }

    def execute_file(self, destpath):
        """Execute compiled file."""
        self.check_runner(argv_source_path=destpath)
        self.set_script_dir(destpath)
        self.runner.run_file(destpath)

    def check_runner(self, set_sys_vars=True, argv_source_path=""):
        """Make sure there is a runner."""
        self.finish_background_setup()
        if set_sys_vars:
            self.set_sys_vars(argv_source_path)
        self.ensure_runner()
        # pass runner to prompt
        self.prompt.set_runner(self.runner)

    def set_sys_vars(self, argv_source_path=""):
        """Set sys.path and sys.argv for running code."""
        # set sys.path
        if os.getcwd() not in sys.path:
            sys.path.append(os.getcwd())

        # set sys.argv
        if self.argv_args is not None:
            sys.argv = [argv_source_path] + self.argv_args

    def set_current_dir_first(self):
        """Put the current directory first on sys.path, as Python does for its interpreter, -c, and code from standard input."""
        if os.getcwd() not in sys.path:
            sys.path.insert(0, os.getcwd())

    def set_script_dir(self, path):
        """Put the directory of the given file first on sys.path, as Python does for the file that it runs, so that it can import
        what's next to it from any directory."""
        script_dir = os.path.dirname(os.path.abspath(path))
        if os.path.basename(script_dir) == coconut_cache_dir:
            script_dir = without_cache_dir(script_dir)
        if sys.path[:1] != [native_filename(script_dir)]:
            sys.path.insert(0, native_filename(script_dir))

    def ensure_runner(self):
        """Create the runner, if there isn't one yet, and return it."""
        if self.runner is None:
            self.runner = Runner(
                None if self.settings is None else LazyCompiler(self),
                exit=self.exit_runner,
                store=self.type_checking,
            )
        return self.runner

    @property
    def type_checking(self):
        """Whether using a static type-checker or not."""
        return self.mypy_args is not None or self.pyright

    @property
    def type_checking_version(self):
        """What version of Python to type check against."""
        from coconut.compiler.util import get_target_info_smart
        return ver_tuple_to_str(get_target_info_smart(self.settings.target, mode="highest"))

    def set_mypy_args(self, mypy_args=None):
        """Set MyPy arguments."""
        if mypy_args is None:
            self.mypy_args = None

        stub_dir = set_mypy_path()

        if mypy_install_arg in mypy_args:
            if mypy_args != [mypy_install_arg]:
                raise CoconutException("'--mypy install' cannot be used alongside other --mypy arguments")
            logger.show_sig("Successfully installed MyPy stubs into " + repr(stub_dir))
            self.mypy_args = None

        else:
            self.mypy_args = list(mypy_args)

            if not any(arg.startswith("--python-version") for arg in self.mypy_args):
                self.mypy_args += [
                    "--python-version",
                    self.type_checking_version,
                ]

            if not any(arg.startswith("--python-executable") for arg in self.mypy_args):
                self.mypy_args += [
                    "--python-executable",
                    sys.executable,
                ]

            add_mypy_args = default_mypy_args + (verbose_mypy_args if logger.verbose else ())

            for arg in add_mypy_args:
                no_arg = invert_mypy_arg(arg)
                arg_prefixes = (arg,) + ((no_arg,) if no_arg is not None else ())
                if not any(arg.startswith(arg_prefixes) for arg in self.mypy_args):
                    self.mypy_args.append(arg)

            logger.log("MyPy args:", self.mypy_args)
            self.mypy_errs = []

    def enable_pyright(self, threads=None):
        """Enable the use of Pyright for type-checking, with the given number of threads (None for the default)."""
        update_pyright_config()
        self.pyright = True
        self.pyright_threads = threads
        # maps each compiled file to its diagnostics the last time that they were shown, if it had any (see show_pyright_diagnostics),
        #  and, if the PyrightCache was used, to the key for them (see check_dependents)
        self.pyright_msgs = {}
        # the compiled files that had errors the last time that their diagnostics were shown
        self.paths_with_pyright_errs = frozenset()
        self.pyright_keys = {}

    def run_type_checking(self, paths=(), code=None, project_paths=None, register_errors=False):
        """Run type-checking on the given paths / code. If the paths are only some of the ones in a project that's being checked,
        project_paths should be all of them, so that they can import each other as they can when all of them are checked.
        Errors in the paths, but only if register_errors for ones in the code, make Coconut's exit code 1."""
        if not self.type_checking:
            return
        # (here and below, these are only imported once they're needed, since most uses of Coconut don't do any type-checking)
        if self.mypy_args is not None:
            set_mypy_path(ensure_stubs=False)
            from coconut.command.mypy import mypy_run
            from coconut.typecheck_messages import CopiedErrors, has_internal_notes, is_internal_note, unused_ignore_comment_regex
            args = list(paths) + self.mypy_args
            if code is not None:  # interpreter
                args += ["-c", code]
            compiled_lines_cache = {}
            unused_ignore_reports = []
            # (MyPy reports an error in code that the compiled code has twice, such as a case's guard, which type checkers
            #  are also shown at the start of the case's body (see Matcher.guards_for_type_checkers), twice, at the same
            #  Coconut line, so identical messages, but for where they are in the compiled code, are only shown once)
            shown_msgs = set()
            mypy_lines = list(mypy_run(args))
            mypy_locations = [(mypy_location_regex.match(line.split("\n", 1)[0]), line) for line, _ in mypy_lines]
            copied_errors = CopiedErrors([
                ((location.group("path"), int(location.group("ln")) - 1), line) for location, line in mypy_locations if location
            ])
            hidden_notes_location = None
            num_hidden = 0
            # (so MyPy's count of the errors has to wait until we know which of them are shown)
            error_count_match = None
            paths_with_errs = set()
            for line, is_err in mypy_lines:
                line = line.rstrip()
                if code is None:  # file
                    line = mypy_wrapped_message_start_regex.sub(r"\1 ", line)
                    # (unused type: ignore reports have to wait until we've seen them all; see filter_unused_ignore_reports)
                    location = mypy_location_regex.match(line.split("\n", 1)[0])
                    if location and unused_ignore_comment_regex(line) is not None:
                        logger.log("[MyPy:{std}]".format(std="err" if is_err else "out"), line)
                        unused_ignore_reports.append((location.group("path"), int(location.group("ln")) - 1, line))
                        continue
                    line = self.map_mypy_line(line, compiled_lines_cache)
                    # (map_mypy_line has read the compiled code if it's Coconut's)
                    if location and is_internal_note(line, compiled_lines_cache.get(location.group("path"), []), int(location.group("ln")) - 1):
                        logger.log("[MyPy:{std}] (hidden)".format(std="err" if is_err else "out"), line)
                        if ": error: " in line:
                            num_hidden += 1
                        continue
                    shown_msg = mypy_compiled_location_regex.sub("", line)
                    is_error = ": error: " in line
                    if shown_msg in shown_msgs:
                        is_copy = True
                    elif location is None:
                        is_copy = False
                    elif is_error:
                        compiled_path, compiled_ln = location.group("path", "ln")
                        is_copy = copied_errors.is_copy(
                            self.get_mypy_message(shown_msg),
                            compiled_path,
                            compiled_lines_cache.get(compiled_path, []),
                            int(compiled_ln) - 1,
                        )
                        hidden_notes_location = location.group("path", "ln") if is_copy or has_internal_notes(shown_msg) else None
                    else:
                        # (the notes for an error come after it)
                        is_copy = location.group("path", "ln") == hidden_notes_location and "Revealed type" not in line
                    if is_copy:
                        logger.log("[MyPy:{std}] (repeated)".format(std="err" if is_err else "out"), line)
                        if is_error:
                            num_hidden += 1
                        continue
                    shown_msgs.add(shown_msg)
                    count_match = mypy_error_count_regex.match(line)
                    if count_match:
                        logger.log("[MyPy:{std}]".format(std="err" if is_err else "out"), line)
                        error_count_match = count_match
                        continue
                    if location and is_error:
                        paths_with_errs.add(location.group("path"))
                else:  # interpreter
                    line = "\n".join(self.clean_mypy_message(line.split("\n")))
                logger.log("[MyPy:{std}]".format(std="err" if is_err else "out"), line)
                if line.startswith(mypy_silent_err_prefixes):
                    if code is None:  # file
                        logger.printerr(line)
                        self.register_exit_code(errmsg="MyPy error")
                elif line.startswith(mypy_silent_non_err_prefixes):
                    if code is None:  # file
                        logger.print("MyPy", line)
                else:
                    if code is None:  # file
                        logger.printerr(line)
                    if code is None or register_errors:
                        if any(infix in line or line.endswith(infix.rstrip()) for infix in mypy_err_infixes):
                            self.register_exit_code(errmsg="MyPy error")
                    if line not in self.mypy_errs:
                        if code is not None:  # interpreter
                            logger.printerr(line)
                        self.mypy_errs.append(line)
            shown_unused_ignore_reports = self.filter_unused_ignore_reports(unused_ignore_reports, compiled_lines_cache)
            for line in shown_unused_ignore_reports:
                logger.printerr(self.map_mypy_line(line, compiled_lines_cache))
                self.register_exit_code(errmsg="MyPy error")
                paths_with_errs.add(mypy_location_regex.match(line.split("\n", 1)[0]).group("path"))
            if error_count_match is not None:
                num_hidden += len(unused_ignore_reports) - len(shown_unused_ignore_reports)
                num_errors = int(error_count_match.group("errors")) - num_hidden
                # (MyPy's own count of the files includes ones whose errors aren't shown, and is always 1 for paths with a drive on
                #  Windows; errors that have no line number, which aren't in paths_with_errs, stop MyPy from checking any other files)
                num_files = max(1, len(paths_with_errs))
                if num_errors:
                    logger.printerr("Found {errors} in {files}{rest}".format(
                        errors="1 error" if num_errors == 1 else str(num_errors) + " errors",
                        files="1 file" if num_files == 1 else str(num_files) + " files",
                        rest=error_count_match.group("rest"),
                    ))
                    self.register_exit_code(errmsg="MyPy error")
                else:
                    logger.print("MyPy", "Success: no issues found in " + error_count_match.group("checked"))
        if self.pyright:
            if code is not None:
                logger.warn("--pyright only works on files, not code snippets or at the interpreter (use --mypy instead)")
            if paths and self.type_checking_version.startswith("2"):
                logger.warn("Pyright can't type check Python 2 code; skipping --pyright for --target " + self.settings.target)
            elif paths:
                try:
                    import pyright  # NOQA
                except ImportError:
                    raise CoconutException(
                        "coconut --pyright requires Pyright",
                        extra="run '{python} -m pip install {package}[pyright]' to fix".format(python=sys.executable, package=package_name),
                    )
                diagnostics = self.get_pyright_diagnostics(paths, project_paths)
                if diagnostics is not None:
                    self.show_pyright_diagnostics(paths, diagnostics)

    def check_dependents(self, changed_paths, project_paths, should_stop):
        """Run type-checking on the files in a project that could have different errors now that the compiled files in changed_paths,
        which have already been checked, have changed. Only shows the errors that are new.
        Returns False if this was stopped since should_stop() was true."""
        if not self.pyright or self.type_checking_version.startswith("2"):
            return True
        project_paths = [path for path in project_paths if os.path.isfile(path)]
        config = self.get_pyright_config(project_paths)
        cache = self.get_pyright_cache(project_paths, config)
        if cache is None:
            return True
        outdated = [(path, key) for path, key in cache.get_keys_by_distance(project_paths, changed_paths) if self.pyright_keys.get(path) != key]
        if not outdated:
            return True

        stopped = [False]  # in list to allow modification

        def stop_if_needed():
            """Whether should_stop() has been true, even if it isn't anymore (such as since what was saved didn't compile)."""
            stopped[0] = stopped[0] or bool(should_stop())
            return stopped[0]

        files = "1 other file" if len(outdated) == 1 else str(len(outdated)) + " other files"
        logger.show_tabulated("Checking", files + " that this could affect", "...")
        num_errors = num_new_errors = 0
        batch_size = watch_first_batch_size
        while outdated:
            batch, outdated = dict(outdated[:batch_size]), outdated[batch_size:]
            batch_size = min(2 * batch_size, watch_max_batch_size)
            diagnostics = cache.check(list(batch), partial(self.check_with_pyright, config, should_stop=stop_if_needed))
            if diagnostics is None:
                return not stopped[0]
            num_batch_errors, num_batch_new_errors = self.show_pyright_diagnostics(batch, diagnostics, only_new=True)
            num_errors += num_batch_errors
            num_new_errors += num_batch_new_errors
            self.pyright_keys.update(batch)
        logger.show_tabulated("Checked", files, "({errors}{new}).".format(
            errors={0: "no errors", 1: "1 error"}.get(num_errors, str(num_errors) + " errors"),
            new=", " + (str(num_new_errors) if num_new_errors else "none") + " new" if num_errors else "",
        ))
        return True

    def show_pyright_diagnostics(self, paths, diagnostics, only_new=False):
        """Show Pyright's diagnostics for the given compiled files. If only_new, leaves out any that the same file already had the last
        time that this was called for it, and otherwise, says so if the errors that a file had then are gone. Returns (the number of
        errors, the number of errors that were shown)."""
        from coconut.typecheck_messages import CopiedErrors, drop_covered_overload_errors, unused_ignore_comment_regex
        diagnostics = drop_covered_overload_errors(diagnostics)
        compiled_lines_cache = {}
        unused_ignore_reports = [
            (diagnostic.get("file", ""), diagnostic.get("range", {}).get("start", {}).get("line", 0), diagnostic)
            for diagnostic in diagnostics
            if unused_ignore_comment_regex(diagnostic.get("message", "")) is not None
        ]
        shown_unused_ignore_reports = self.filter_unused_ignore_reports(unused_ignore_reports, compiled_lines_cache)
        old_msgs = set()
        paths_with_old_errs = {}
        for path in paths:
            norm_path = os.path.normcase(os.path.abspath(path))
            old_msgs |= self.pyright_msgs.pop(norm_path, set())
            if norm_path in self.paths_with_pyright_errs:
                self.paths_with_pyright_errs -= {norm_path}
                paths_with_old_errs[norm_path] = path
        # (Pyright reports an error in code that the compiled code has twice, such as the body of a statement
        #  lambda passed to a call (see stmt_lambdef_handle), twice, at the same Coconut line, so identical
        #  messages are only shown once)
        msgs = set()
        copied_errors = CopiedErrors()
        num_errors = num_shown_errors = 0
        for diagnostic in diagnostics:
            if unused_ignore_comment_regex(diagnostic.get("message", "")) is not None and not any(diagnostic is shown for shown in shown_unused_ignore_reports):
                continue
            msg = self.format_type_checking_diagnostic(diagnostic, compiled_lines_cache)
            if msg in msgs:
                continue
            msgs.add(msg)
            compiled_path = diagnostic.get("file", "")
            is_error = diagnostic.get("severity") == "error"
            if (is_error or diagnostic.get("severity") == "warning") and copied_errors.is_copy(
                diagnostic.get("message", ""),
                compiled_path,
                compiled_lines_cache.get(compiled_path, []),
                diagnostic.get("range", {}).get("start", {}).get("line", 0),
            ):
                continue
            # (without the line of source code at the end, which is different if the source has been changed since it last compiled)
            msg_without_source = msg.rsplit("\n    ", 1)[0]
            norm_path = os.path.normcase(os.path.normpath(compiled_path))
            self.pyright_msgs.setdefault(norm_path, set()).add(msg_without_source)
            if is_error:
                num_errors += 1
                self.paths_with_pyright_errs |= {norm_path}
            if only_new and msg_without_source in old_msgs:
                continue
            if is_error:
                logger.printerr(msg)
                self.register_exit_code(errmsg="Pyright error")
                num_shown_errors += 1
            else:
                logger.print(msg)
        # (check_dependents says how many errors there are itself)
        if not only_new:
            for norm_path, path in sorted(paths_with_old_errs.items()):
                if norm_path not in self.paths_with_pyright_errs:
                    logger.show_tabulated("Checked", showpath(path), "(no errors).")
        return num_errors, num_shown_errors

    def get_pyright_diagnostics(self, paths, project_paths=None):
        """Get Pyright's diagnostics for the given compiled files, or if Pyright fails, just show its output and return None.

        Unless --force or --no-cache was passed, this only runs Pyright on the files whose results could have changed."""
        config = self.get_pyright_config(project_paths or paths)
        cache = self.get_pyright_cache(paths, config)
        if cache is None:
            diagnostics = self.check_with_pyright(config, paths)[1]
        else:
            diagnostics = cache.check(paths, partial(self.check_with_pyright, config), force=self.force)
            self.pyright_keys.update(cache.get_stored_keys(paths))
        # (sorted as Pyright sorts them, so that the order is always the same however many files were checked)
        return None if diagnostics is None else sorted(diagnostics, key=lambda diagnostic: diagnostic.get("file", ""))

    def get_pyright_cache(self, paths, config):
        """Get the PyrightCache to use for the given compiled files and Pyright configuration, or None if it shouldn't be used."""
        if not self.use_other_caches:
            return None
        from coconut.command.pyright_cache import get_pyright_cache
        return get_pyright_cache(paths, os.path.dirname(pyright_config_file), config, self.type_checking_version, self.run_pyright)

    def check_with_pyright(self, config, paths, should_stop=None):
        """Get (the result of running Pyright on the given compiled files with the given configuration, its diagnostics), where
        the diagnostics are None if Pyright fails (in which case this shows its output) or was stopped (see run_pyright)."""
        # (in the same directory, so that any relative paths in the configuration still work)
        fd, project_file = tempfile.mkstemp(prefix=".coconut_pyrightconfig_", suffix=".json", dir=os.path.dirname(pyright_config_file))
        try:
            with os.fdopen(fd, "w") as project:
                json.dump(config, project, indent=tabideal)
            args = ["--project", project_file, "--pythonversion", self.type_checking_version, "--outputjson"]
            # (each of Pyright's threads is a process, which could keep going if Pyright were stopped)
            if should_stop is not None:
                threads = 1
            elif self.pyright_threads is not None:
                threads = min(self.pyright_threads, len(paths))
            else:
                threads = get_default_pyright_threads(self.get_max_workers(), len(paths))
            result = None
            if threads > 1:
                result = self.run_pyright_threads(threads, args + list(paths))
                if result is None:
                    logger.warn("one of Pyright's {threads} processes stopped, probably because there wasn't enough memory, so checking everything again with just one (pass --pyright-threads 1 to always do that)".format(threads=threads))
            if result is None:
                result = self.run_pyright(args + list(paths), should_stop)
        finally:
            os.remove(project_file)
        if result is None:
            return None, None
        logger.log("[Pyright:out]", result.stdout)
        try:
            return result, json.loads(result.stdout)["generalDiagnostics"]
        except (ValueError, KeyError, TypeError):
            # if we can't parse pyright's output, just show it as-is
            logger.printerr((result.stdout or "") + (result.stderr or ""))
            self.register_exit_code(result.returncode, errmsg="Pyright error")
            return result, None

    def run_pyright_threads(self, threads, args):
        """Run Pyright with the given number of threads and arguments, but return None if one of the threads stops before it's done,
        such as when the operating system stops it because there isn't enough memory (which Pyright itself would wait for forever)."""
        fd, stderr_file = tempfile.mkstemp(prefix=".coconut_pyright_", suffix=".txt")
        os.close(fd)

        def thread_stopped():
            """Whether Pyright has said that one of its threads stopped."""
            with univ_open(stderr_file, "r", errors="replace") as opened:
                stderr = opened.read()
            return any(err in stderr for err in pyright_thread_errs)

        try:
            return self.run_pyright(["--threads", str(threads)] + args, should_stop=thread_stopped, stderr_file=stderr_file)
        finally:
            os.remove(stderr_file)

    def run_pyright(self, args, should_stop=None, stderr_file=None):
        """Run Pyright with the given arguments, adding pyright_node_options to the options that the environment gives to Node.
        If should_stop is passed, stops Pyright and returns None once should_stop() is true. If stderr_file is passed, that's
        where what Pyright writes to stderr goes while it's running."""
        from pyright import run as pyright_run
        logger.log("Pyright args:", args)

        def run(**kwargs):
            """Run Pyright with the given arguments for subprocess.run."""
            # (Pyright always writes UTF-8, which isn't what Python expects by default on Windows)
            kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, encoding="utf-8", errors="replace")
            if stderr_file is not None:
                with open(stderr_file, "w") as opened:
                    kwargs["stderr"] = opened
                    result = run_until(should_stop, self.pyright_command + args, **kwargs)
                if result is not None:
                    with univ_open(stderr_file, "r", errors="replace") as opened:
                        result.stderr = opened.read()
                return result
            if should_stop is not None:
                return run_until(should_stop, self.pyright_command + args, **kwargs)
            result = pyright_run(*args, **kwargs)
            self.pyright_command = list(result.args[:-len(args)])
            return result

        if should_stop is not None and self.pyright_command is None:
            # (the pyright package has no way to stop what it runs, so this has to find out how to run the same thing)
            self.run_pyright(["--version", "--outputjson"])
        user_options = os.environ.get("NODE_OPTIONS", "")
        new_options = [option for option in pyright_node_options if option.split("=")[0] not in user_options.replace("_", "-")]
        if new_options:
            env = os.environ.copy()
            env["NODE_OPTIONS"] = " ".join(([user_options] if user_options else []) + new_options)
            result = run(env=env)
            # (older versions of Node refuse to start when NODE_OPTIONS has any options that they don't allow there)
            if result is None or not (result.returncode and "NODE_OPTIONS" in result.stderr):
                return result
        return run()

    def get_pyright_config(self, paths):
        """Get the Pyright configuration to use for type checking the given paths.

        Pyright resolves imports from the directory of its configuration file, so, as MyPy does,
        this adds the root of the package that each path is in (or its directory, if it's not
        in a package) to the extraPaths of the configuration in pyright_config_file, and then,
        so that a project's tests can import its package, wherever Pyright would look for modules
        in the project that each path is in if that were where its configuration file is."""
        with univ_open(pyright_config_file, "r") as config_file:
            config = json.load(config_file)
        config_dir = os.path.dirname(pyright_config_file)
        extra_paths = [os.path.join(config_dir, path) for path in config.get("extraPaths", [])]
        for path in paths:
            root = os.path.abspath(path)
            if not os.path.isdir(root):
                root = os.path.dirname(root)
            while os.path.isfile(os.path.join(root, "__init__.py")) and os.path.dirname(root) != root:
                root = os.path.dirname(root)
            if root not in extra_paths:
                extra_paths.append(root)
        for path in paths:
            for import_dir in find_project_import_dirs(path):
                if import_dir not in extra_paths:
                    extra_paths.append(import_dir)
        config["extraPaths"] = extra_paths
        return config

    def filter_unused_ignore_reports(self, reports, compiled_lines_cache):
        """Get the type checker reports of unneeded type: ignore and pyright: ignore comments that are worth showing.

        Coconut puts the comments on a line of Coconut code on every line that that line compiles to, so such a
        comment is only unneeded if every one of those copies that type checkers look at is, in which case we show it
        once. Coconut's generated code also has such comments of its own, which aren't always needed, so reports of
        comments that aren't on the line of Coconut code (including those in the header) aren't shown.
        Takes and returns (compiled path, compiled line index, report) triples, where reports are MyPy's output
        lines or Pyright's diagnostics."""
        from coconut.compiler.util import extract_line_num_from_comment
        from coconut.typecheck_messages import get_unchecked_lines, unused_ignore_comment_regex
        shown = []
        groups = []
        reports_for_group = {}
        source_lines_cache = {}
        for compiled_path, line_ind, report in reports:
            comment_regex = unused_ignore_comment_regex(report.get("message", "") if isinstance(report, dict) else report)
            source_path = self.dest_to_source.get(fixpath(compiled_path)) if compiled_path else None
            if source_path is None:
                # (not compiled Coconut code, so the comment is the user's)
                shown.append(report)
                continue
            _, coconut_ln = self.coconut_location_for(compiled_path, line_ind, compiled_lines_cache)
            if coconut_ln is None:
                # (a comment in the header)
                continue
            if source_path not in source_lines_cache:
                try:
                    source_lines_cache[source_path] = split_lines(read_text(source_path))
                except IOError:
                    source_lines_cache[source_path] = []
            source_lines = source_lines_cache[source_path]
            if not 0 < coconut_ln <= len(source_lines) or not comment_regex.search(source_lines[coconut_ln - 1]):
                # (a comment of Coconut's own)
                continue
            group = (compiled_path, coconut_ln, comment_regex.pattern)
            if group not in reports_for_group:
                groups.append((group, comment_regex))
            reports_for_group.setdefault(group, []).append(report)
        unchecked_lines_cache = {}
        for group, comment_regex in groups:
            compiled_path, coconut_ln, _ = group
            group_reports = reports_for_group[group]
            compiled_lines = compiled_lines_cache.get(compiled_path, ())
            if compiled_path not in unchecked_lines_cache:
                unchecked_lines_cache[compiled_path] = get_unchecked_lines(compiled_lines)
            num_comments = sum(
                1 for i, line in enumerate(compiled_lines)
                if extract_line_num_from_comment(line) == coconut_ln and comment_regex.search(line) and i not in unchecked_lines_cache[compiled_path]
            )
            if len(group_reports) >= num_comments:
                shown.append(group_reports[0])
        return shown

    def coconut_location_for(self, compiled_path, line_ind, compiled_lines_cache):
        """Get the (Coconut source path, Coconut line number) for the given compiled location, or (None, None)."""
        from coconut.compiler.util import extract_line_num_from_comment
        source_path = self.dest_to_source.get(fixpath(compiled_path)) if compiled_path else None
        if source_path is None:
            return None, None
        if compiled_path not in compiled_lines_cache:
            try:
                with univ_open(compiled_path, "r") as compiled_file:
                    compiled_lines_cache[compiled_path] = split_lines(compiled_file.read())
            except IOError:
                compiled_lines_cache[compiled_path] = []
        compiled_lines = compiled_lines_cache[compiled_path]
        if line_ind >= len(compiled_lines):
            return None, None
        coconut_ln = extract_line_num_from_comment(compiled_lines[line_ind])
        if coconut_ln is None:
            from coconut.tracebacks import get_uncommented_source_line
            coconut_ln = get_uncommented_source_line(compiled_lines, self.source_lines_for(source_path, compiled_lines_cache), line_ind + 1)
            if coconut_ln is None:
                return None, None
        return source_path, coconut_ln

    def mypy_message_end(self, msg_lines):
        """Get the index of the last line of the message in the lines of a MyPy output line, before any code snippet."""
        # (with --pretty, the message is wrapped, and followed by an indented snippet of the offending code)
        #  (and the error code at the end of the message can start its line with a space)
        end_of_msg_ind = 0
        while end_of_msg_ind + 1 < len(msg_lines) and (not msg_lines[end_of_msg_ind + 1][:1].isspace() or mypy_wrapped_code_regex.match(msg_lines[end_of_msg_ind + 1])):
            end_of_msg_ind += 1
        return end_of_msg_ind

    def get_mypy_message(self, line):
        """Get just the message, on one line, from a MyPy output line."""
        msg_lines = line.split("\n")
        msg = " ".join(msg_line.strip() for msg_line in msg_lines[:self.mypy_message_end(msg_lines) + 1])
        start_match = mypy_message_start_regex.search(msg)
        return msg[start_match.end():] if start_match else msg

    def clean_mypy_message(self, msg_lines):
        """Rewrite the message in the lines of a MyPy output line so that it doesn't refer to Coconut's internals."""
        from coconut.typecheck_messages import clean_message
        end_of_msg_ind = self.mypy_message_end(msg_lines)
        # (unwrapped, since a rewritten message can't keep MyPy's wrapping)
        msg = " ".join(msg_line.strip() for msg_line in msg_lines[:end_of_msg_ind + 1])
        start_match = mypy_message_start_regex.search(msg)
        if not start_match:
            return msg_lines
        new_msg = clean_message(msg[start_match.end():])
        if new_msg == msg[start_match.end():]:
            return msg_lines
        return [msg[:start_match.end()] + new_msg] + msg_lines[end_of_msg_ind + 1:]

    def source_lines_for(self, source_path, compiled_lines_cache):
        """Get the lines of the given Coconut source file (cached in compiled_lines_cache)."""
        key = ("source", source_path)
        if key not in compiled_lines_cache:
            try:
                compiled_lines_cache[key] = split_lines(read_text(source_path))
            except IOError:
                compiled_lines_cache[key] = []
        return compiled_lines_cache[key]

    def explain_fall_through(self, message, compiled_path, line_ind, compiled_lines_cache):
        """If the message about the given compiled location says that a function can end without returning anything, add which match
        that's after, if that's certain."""
        from coconut.typecheck_messages import add_fall_through_hint, find_fall_through
        fall_through = find_fall_through(message, compiled_lines_cache.get(compiled_path, ()), line_ind)
        if fall_through is None:
            return message
        match_line_ind, has_cases = fall_through
        _, match_ln = self.coconut_location_for(compiled_path, match_line_ind, compiled_lines_cache)
        return message if match_ln is None else add_fall_through_hint(message, match_ln, has_cases)

    def map_mypy_line(self, line, compiled_lines_cache):
        """Rewrite a MyPy output line to point to the Coconut source if possible, and to not refer to Coconut's internals."""
        # MyPy messages can span multiple lines (with --pretty, the message is wrapped
        #  and followed by an indented snippet of the offending code), but the
        #  location is always at the start of the first line
        msg_lines = self.clean_mypy_message(line.split("\n"))
        match = mypy_location_regex.match(msg_lines[0])
        if not match:
            return "\n".join(msg_lines)
        compiled_path, ln = match.group("path"), int(match.group("ln"))
        source_path, coconut_ln = self.coconut_location_for(compiled_path, ln - 1, compiled_lines_cache)
        if coconut_ln is None:
            return "\n".join(msg_lines)
        start_match = mypy_message_start_regex.search(msg_lines[0])
        if start_match:
            msg = self.get_mypy_message("\n".join(msg_lines))
            explained_msg = self.explain_fall_through(msg, compiled_path, ln - 1, compiled_lines_cache)
            if explained_msg != msg:
                msg_lines[:self.mypy_message_end(msg_lines) + 1] = [msg_lines[0][:start_match.end()] + explained_msg]
                match = mypy_location_regex.match(msg_lines[0])
        msg_lines[0] = "{source}:{coconut_ln}{rest}".format(
            source=showpath(source_path),
            coconut_ln=coconut_ln,
            rest=match.group("rest"),
        )
        # put the compiled location at the end of the message, and show the Coconut source
        #  line rather than the snippet of compiled code
        end_of_msg_ind = self.mypy_message_end(msg_lines)
        msg_lines[end_of_msg_ind] += " (compiled: {compiled}:{ln})".format(compiled=compiled_path, ln=ln)
        if end_of_msg_ind + 1 < len(msg_lines):
            source_lines = self.source_lines_for(source_path, compiled_lines_cache)
            if 1 <= coconut_ln <= len(source_lines):
                msg_lines[end_of_msg_ind + 1:] = ["    " + source_lines[coconut_ln - 1].strip()]
        return "\n".join(msg_lines)

    def format_type_checking_diagnostic(self, diagnostic, compiled_lines_cache):
        """Format a pyright JSON diagnostic, pointing to the Coconut source when possible."""
        from coconut.typecheck_messages import clean_message
        compiled_path = diagnostic.get("file", "")
        start = diagnostic.get("range", {}).get("start", {})
        line_ind = start.get("line", 0)
        col_ind = start.get("character", 0)
        severity = diagnostic.get("severity", "error")
        source_path, coconut_ln = self.coconut_location_for(compiled_path, line_ind, compiled_lines_cache)
        message = clean_message(diagnostic.get("message", "").rstrip())
        if coconut_ln is not None:
            message = self.explain_fall_through(message, compiled_path, line_ind, compiled_lines_cache)
        rule = diagnostic.get("rule")
        if rule:
            message += " [" + rule + "]"

        if coconut_ln is None:
            return "{path}:{ln}:{col}: {severity}: {message}".format(
                path=showpath(compiled_path),
                ln=line_ind + 1,
                col=col_ind + 1,
                severity=severity,
                message=message,
            )
        msg = "{path}:{ln}: {severity}: {message}".format(
            path=showpath(source_path),
            ln=coconut_ln,
            severity=severity,
            message=message,
        )
        source_lines = self.source_lines_for(source_path, compiled_lines_cache)
        if 1 <= coconut_ln <= len(source_lines):
            msg += "\n    " + source_lines[coconut_ln - 1].strip()
        return msg

    def run_silent_cmd(self, *args):
        """Same as run_cmd$(show_output=logger.verbose)."""
        return run_cmd(*args, show_output=logger.verbose)

    def install_jupyter_kernel(self, jupyter, kernel_dir, install_args=[]):
        """Install the given kernel via the command line and return whether successful."""
        install_args = jupyter + ["kernelspec", "install", kernel_dir, "--replace"] + install_args
        try:
            self.run_silent_cmd(install_args)
        except CalledProcessError:
            user_install_args = install_args + ["--user"]
            try:
                self.run_silent_cmd(user_install_args)
            except CalledProcessError:
                logger.warn("kernel install failed on command", " ".join(install_args))
                self.register_exit_code(errmsg="Jupyter kernel error")
                return False
        return True

    def remove_jupyter_kernel(self, jupyter, kernel_name):
        """Remove the given kernel via the command line and return whether successful."""
        remove_args = jupyter + ["kernelspec", "remove", kernel_name, "-f"]
        try:
            self.run_silent_cmd(remove_args)
        except CalledProcessError:
            logger.warn("kernel removal failed on command", " ".join(remove_args))
            self.register_exit_code(errmsg="Jupyter kernel error")
            return False
        return True

    def install_default_jupyter_kernels(self, jupyter, kernel_list, install_args=[]):
        """Install icoconut default kernels."""
        logger.show_sig("Installing Jupyter kernels '" + "', '".join(icoconut_default_kernel_names) + "'...")
        overall_success = True

        for old_kernel_name in icoconut_old_kernel_names:
            if old_kernel_name in kernel_list:
                success = self.remove_jupyter_kernel(jupyter, old_kernel_name)
                overall_success = overall_success and success

        for kernel_dir in icoconut_default_kernel_dirs:
            success = self.install_jupyter_kernel(jupyter, kernel_dir, install_args)
            overall_success = overall_success and success

        if overall_success:
            return icoconut_default_kernel_names
        else:
            return []

    def get_jupyter_kernels(self, jupyter):
        """Get the currently installed Jupyter kernels, updating any Coconut kernels that need it."""
        raw_kernel_list = run_cmd(jupyter + ["kernelspec", "list"], show_output=False, raise_errs=False)

        kernel_list = []
        for line in raw_kernel_list.splitlines():
            name_and_dir = line.split(None, 1)
            if not name_and_dir:
                continue
            name = name_and_dir[0]
            kernel_list.append(name)
            # kernels installed by older versions of Coconut launch the kernel with -m, which lets
            #  a coconut package in a notebook's directory run instead, so update them in place
            #  (wherever they are, since a kernel in the user's directory takes precedence)
            if len(name_and_dir) == 2 and (name == icoconut_custom_kernel_name or name in icoconut_default_kernel_names):
                kernel_file = os.path.join(name_and_dir[1].strip(), "kernel.json")
                try:
                    updated = update_old_kernel_file(kernel_file)
                except (IOError, OSError):
                    logger.warn("failed to update outdated Jupyter kernel {name!r} at {file!r}; reinstall it with 'coconut --jupyter install'".format(name=name, file=kernel_file))
                else:
                    if updated:
                        logger.show_sig("Updated outdated Jupyter kernel {name!r}.".format(name=name))
        return kernel_list

    def get_jupyter_command(self):
        """Get the correct jupyter command."""
        import sysconfig  # (here since most commands don't need it, and starting up should be fast)
        for jupyter in (
            [os.path.join(sysconfig.get_path("scripts"), "jupyter")],
            [sys.executable, "-m", "ipython"],
        ):
            if PY35:  # newer Python versions should only use "jupyter", not "ipython"
                break
            try:
                self.run_silent_cmd(jupyter + ["--help"])  # --help is much faster than --version
            except CalledProcessError:
                logger.warn("failed to find Jupyter command at " + repr(" ".join(jupyter)))
            else:
                break
        else:  # no break
            raise CoconutException("'coconut --jupyter' requires Jupyter (run '{python} -m pip install {package}[jupyter]' to fix)".format(python=sys.executable, package=package_name))
        return jupyter

    def start_jupyter(self, args):
        """Start Jupyter with the Coconut kernel."""
        jupyter = self.get_jupyter_command()

        # get a list of installed kernels
        kernel_list = self.get_jupyter_kernels(jupyter)
        newly_installed_kernels = []

        # determine if we're just installing
        if not args:
            just_install = True
        elif args[0].startswith("-"):
            just_install = True
        elif args[0] == jupyter_install_arg:
            just_install = True
            args = args[1:]
        else:
            just_install = False
        install_args = args if just_install else []

        # always update the custom kernel, but only reinstall it if it isn't already there or just installing
        custom_kernel_installed = install_custom_kernel(logger=logger) is not None
        if custom_kernel_installed and (icoconut_custom_kernel_name not in kernel_list or just_install):
            logger.show_sig("Installing Jupyter kernel {name!r}...".format(name=icoconut_custom_kernel_name))
            # we install from icoconut_custom_kernel_dir rather than the directory returned by
            #  install_custom_kernel since the latter might be the same as the destination
            #  jupyter installs to (e.g. when sys.exec_prefix is /usr/local), in which case
            #  jupyter would delete the kernel before copying it
            if self.install_jupyter_kernel(jupyter, icoconut_custom_kernel_dir, install_args):
                newly_installed_kernels.append(icoconut_custom_kernel_name)

        if just_install:
            # install default kernels if just installing
            newly_installed_kernels += self.install_default_jupyter_kernels(jupyter, kernel_list, install_args)
            run_args = None

        else:
            # use the custom kernel if it exists
            if icoconut_custom_kernel_name in kernel_list or icoconut_custom_kernel_name in newly_installed_kernels:
                kernel = icoconut_custom_kernel_name

            # otherwise determine which default kernel to use and install them if necessary
            else:
                ver = "2" if PY2 else "3"
                try:
                    self.run_silent_cmd(python_module_argv("python" + ver, "coconut.main") + ["--version"])
                except CalledProcessError:
                    kernel = "coconut_py"
                else:
                    kernel = "coconut_py" + ver
                if kernel not in kernel_list:
                    newly_installed_kernels += self.install_default_jupyter_kernels(jupyter, kernel_list, install_args)
                logger.warn("could not find {name!r} kernel; using {kernel!r} kernel instead".format(name=icoconut_custom_kernel_name, kernel=kernel))

            # pass the kernel to the console or otherwise just launch Jupyter now that we know our kernel is available
            if args[0] in jupyter_console_commands:
                if any(a.startswith("--kernel") for a in args):
                    logger.warn("unable to specify Coconut kernel in 'jupyter " + args[0] + "' command as --kernel was already specified in the given arguments")
                else:
                    args += ["--kernel", kernel]
            run_args = jupyter + args

        if newly_installed_kernels:
            logger.show_sig("Successfully installed Jupyter kernels: '" + "', '".join(newly_installed_kernels) + "'")

        # run the Jupyter command
        if run_args is not None:
            self.register_exit_code(run_cmd(run_args, raise_errs=False), errmsg="Jupyter error")

    def watch(self, all_compile_path_kwargs, project_paths, stale_paths):
        """Watch sources and recompile on change. project_paths are the compiled files for everything that's there already, and
        stale_paths are what warn_stale_files has already warned about."""
        from coconut.command.watch import Observer, RecompilationWatcher

        interrupted = [False]  # in list to allow modification
        # what's being compiled now
        compiling = set()
        # the files whose last compile failed
        failed = set()
        # (compiled path, callback) for what has been compiled but still has to be type checked, which the main thread does
        compiled = queue.Queue()
        # (without --jobs, the thread that calls recompile does the compiling, and the callbacks from type checking call it too)
        compile_lock = threading.RLock()

        # when something was last deleted or renamed, if warn_stale_files hasn't been called since then
        removed_at = [None]

        def stop_watching():
            interrupted[0] = True

        def note_removed():
            removed_at[0] = time.time()

        def recompile(path, callback, **kwargs):
            job = object()

            def finish():
                compiling.discard(job)
                callback()

            def error_callback(err):
                if isinstance(err, KeyboardInterrupt) or is_closed_output_error(err):
                    interrupted[0] = True
                failed.add(path)
                finish()
            path = fixpath(path)
            src = kwargs.pop("source")
            dest = kwargs.pop("dest")
            if os.path.isfile(path) and os.path.splitext(path)[1] in code_exts and not is_in_skipped_dir(path, src):
                compiling.add(job)
                with compile_lock, self.handling_exceptions(error_callback=error_callback):
                    if dest is True or dest is None:
                        writedir = dest
                    else:
                        # correct the compilation path based on the relative position of path to src
                        writedir = self.get_writedir(dest, os.path.dirname(path), src)

                    # (undoing a mistake can make a file the same as when it was last compiled, so say that its error is gone)
                    show_unchanged = path in failed

                    def inner_callback(destpath):
                        failed.discard(path)
                        if self.type_checking:
                            compiled.put((destpath, callback))
                            compiling.discard(job)
                        else:
                            finish()
                    self.compile_path(
                        path,
                        writedir,
                        show_unchanged=show_unchanged,
                        handling_exceptions_kwargs=dict(error_callback=error_callback),
                        callback=inner_callback,
                        source_dir=src if os.path.isdir(src) else None,
                        **kwargs  # no comma for py2
                    )
            else:
                callback()

        def should_stop_checking_dependents():
            return interrupted[0] or compiling or not compiled.empty()

        @contextmanager
        def handling_type_checking_exceptions():
            with self.handling_exceptions():
                try:
                    yield
                except KeyboardInterrupt:
                    interrupted[0] = True

        project_paths = list(project_paths)
        # the files that have been compiled since everything that depends on them was last checked
        changed_paths = set()

        def type_check():
            """Type check what has been compiled, and then, unless something else is saved first, everything that depends on it."""
            try:
                to_check = [compiled.get(timeout=watch_interval)]
            except queue.Empty:
                if changed_paths and not should_stop_checking_dependents():
                    is_done = True
                    with handling_type_checking_exceptions():
                        is_done = self.check_dependents(changed_paths, project_paths, should_stop_checking_dependents)
                    if is_done:
                        changed_paths.clear()
                return
            while not compiled.empty():
                to_check.append(compiled.get())
            # (what was compiled could have been deleted since then, as its source was)
            paths = sorted(set(path for path, _ in to_check if path is not None and os.path.isfile(path)))
            project_paths.extend(path for path in paths if path not in project_paths)
            changed_paths.update(paths)
            with handling_type_checking_exceptions():
                if paths:
                    self.run_type_checking(paths, project_paths=[path for path in project_paths if os.path.isfile(path)])
            # (only now, so that a file that's saved again while it's being checked doesn't change what its errors point to)
            for _, callback in to_check:
                callback()

        observer = Observer()
        watchers = []
        for kwargs in all_compile_path_kwargs:
            watcher = RecompilationWatcher(recompile, note_removed, **kwargs)
            observer.schedule(watcher, kwargs["source"], recursive=True)
            watchers.append(watcher)

        with self.running_jobs():
            # (start the processes for --jobs before there are any other threads, since one that's forked while the main thread is starting
            #  the type checker would keep open the pipe that says that the type checker has started, so the main thread would wait forever)
            if self.executor is not None:
                self.executor.submit(os.getpid)
            # (with --stack-size, this runs in a thread that doesn't get KeyboardInterrupts, so the main thread passes them
            #  on by calling this)
            self.stop_watching = stop_watching
            try:
                observer.start()
                try:
                    # (only say that the sources are being watched once they are, so that changes made after this is
                    #  shown get seen)
                    for kwargs in all_compile_path_kwargs:
                        logger.show()
                        logger.show_tabulated("Watching", showpath(kwargs["source"]), "(press Ctrl-C to end)...")
                    while not interrupted[0]:
                        if self.type_checking:
                            type_check()
                        else:
                            time.sleep(watch_interval)
                        # (editors can save a file by deleting it and then making it again, as can Git when it's checking something out)
                        if removed_at[0] is not None and time.time() - removed_at[0] >= watch_removed_delay and not compiling:
                            removed_at[0] = None
                            # (if something that's gone comes back right as what it was compiled to is deleted, it gets compiled after that)
                            with compile_lock:
                                stale_paths, deleted = self.warn_stale_files(all_compile_path_kwargs, already_shown=stale_paths)
                            # (what imports what was deleted could have errors now)
                            changed_paths.update(deleted)
                except KeyboardInterrupt:
                    interrupted[0] = True
                finally:
                    if interrupted[0]:
                        logger.show_sig("Got KeyboardInterrupt; stopping watcher.")
                    observer.stop()
                    observer.join()
            finally:
                self.stop_watching = None

    def site_install(self):
        """Add the files that make Python import coconut.api when it starts to site-packages."""
        python_lib = get_python_lib()

        for startup_file in coconut_startup_files:
            shutil.copy(startup_file, python_lib)
            logger.show_sig("Added %s to %s" % (os.path.basename(startup_file), python_lib))

    def site_uninstall(self):
        """Remove what site_install adds from site-packages."""
        python_lib = get_python_lib()

        # (older versions of Coconut only added some of them)
        installed_files = [filepath for filepath in (os.path.join(python_lib, os.path.basename(startup_file)) for startup_file in coconut_startup_files) if os.path.isfile(filepath)]
        if not installed_files:
            raise CoconutException("failed to find %s file to remove" % (os.path.basename(coconut_startup_files[0]),))
        for installed_file in installed_files:
            os.remove(installed_file)
            logger.show_sig("Removed %s from %s" % (os.path.basename(installed_file), python_lib))

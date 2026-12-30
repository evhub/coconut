#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: The Coconut IPython kernel.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import sys
import logging
import inspect
import threading

try:
    import asyncio
except ImportError:
    asyncio = None

from coconut.exceptions import (
    CoconutException,
    CoconutSyntaxError,
    CoconutInternalException,
)
from coconut.constants import (
    PY311,
    package_name,
    codemirror_mode,
    mimetype,
    version_banner,
    tutorial_url,
    documentation_url,
    code_exts,
    conda_build_env_var,
    coconut_kernel_kwargs,
    icoconut_dir,
    default_whitespace_chars,
    tabideal,
    num_assemble_logical_lines_tries,
)
from coconut.terminal import logger
from coconut.util import override, replace_all
from coconut.compiler import Compiler
from coconut.compiler.util import paren_change, get_comment, rem_comment
from coconut.command.util import Runner, ignoring_compile_warnings
from coconut.tracebacks import to_text, register_remapped_code
from coconut.debugger import (
    use_source_line_numbers,
    use_debug_importer,
    set_up_debugpy,
    set_up_debugpy_for_cell,
    end_debugpy_step,
    hide_variables_from_debugpy,
    rename_generated_methods_in_cell,
    is_internal_frame,
    get_module_name,
    is_coconut_path,
    header_namespaces,
    mapped_paths,
)
from coconut.integrations import compiling_cells_of, is_coconut_header_frame
from coconut.integrations import (  # NOQA (used in exec'd code)
    show_source_in_ipython_help,
    show_source_in_ipython_tracebacks,
    reload_coconut_modules_in_ipython,
)

try:
    from IPython.core.interactiveshell import InteractiveShell, InteractiveShellABC  # NOQA (InteractiveShell is used in exec'd code)
    from IPython.core.compilerop import CachingCompiler
    from IPython.terminal.embed import InteractiveShellEmbed
    from ipykernel.ipkernel import IPythonKernel
    from ipykernel.zmqshell import ZMQInteractiveShell
    from ipykernel.kernelapp import IPKernelApp
    from traitlets import Instance  # NOQA (used in exec'd code)
except ImportError:
    LOAD_MODULE = False
    if os.getenv(conda_build_env_var):
        # conda tries to import coconut.icoconut as a test even when IPython isn't available
        logger.warn("Missing IPython but detected " + conda_build_env_var + "; skipping coconut.icoconut loading")
    else:
        raise CoconutException(
            "--jupyter flag requires Jupyter library",
            extra="run '{python} -m pip install {package}[jupyter]' to fix".format(python=sys.executable, package=package_name),
        )
else:
    LOAD_MODULE = True

try:
    from IPython.core.inputtransformer2 import TransformerManager
except ImportError:  # IPython < 7
    TransformerManager = None
    try:
        from IPython.core.inputsplitter import IPythonInputSplitter
        from IPython.core.inputtransformer import CoroutineInputTransformer
    except ImportError:
        pass

try:
    from IPython.core.async_helpers import _should_be_async
except ImportError:
    _should_be_async = None


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

# (the lines of the Coconut source aren't needed, since it's what gets shown, and could have what looks like a line number in them)
COMPILER = Compiler(**dict(coconut_kernel_kwargs, keep_lines=False))

RUNNER = Runner(COMPILER)


def running_shell():
    """Get the running IPython shell, or None if there isn't one."""
    try:
        if InteractiveShell.initialized():
            return InteractiveShell.instance()
    except Exception:
        pass
    return None


# maps the code of a cell that's about to be run to (compiled code or None, error or None), once it's been compiled to see whether it
#  needs to be run asynchronously
compiled_cell = {}


def parse_cell(code, run_next=False):
    """Compile the code of a cell. If run_next, the result is kept for when this is called again to run the cell, such that it's only
    compiled, and any warnings are only shown, once."""
    if code in compiled_cell:
        compiled, err = compiled_cell[code]
    else:
        compiled = err = None
        try:
            with compiling_cells_of(running_shell(), COMPILER):
                compiled = COMPILER.parse_block(code, keep_state=True, python_check=True)
        except CoconutException as parse_err:
            err = parse_err
    compiled_cell.clear()
    if run_next:
        compiled_cell[code] = compiled, err
    if err is not None:
        raise err
    return compiled


def get_next_indent(code):
    """Get how many spaces to indent the line after the given incomplete input by."""
    no_strs_code = COMPILER.remove_strs(code)
    level = indent = stmt_indent = 0
    line = ""
    # (the strings can't be removed if there's an unclosed string)
    for full_line in (no_strs_code or "").expandtabs(tabideal).splitlines():
        base_line = rem_comment(full_line).strip()
        if base_line:
            line, indent = base_line, len(full_line) - len(full_line.lstrip())
            if level == 0:
                stmt_indent = indent
            level += paren_change(line)
    if level < 0:
        return indent
    elif line.endswith((":", "=")):
        return stmt_indent + tabideal
    else:
        return stmt_indent


def compile_code_of_magics(shell):
    """Make the given shell's %prun and %debug magics compile the code that they run, which they'd otherwise give straight to Python
    (the other magics that run code, such as %time and %timeit, use the shell's compiler)."""
    magics = shell.magics_manager.registry["ExecutionMagics"]

    def compiling_code(run_code):
        def run_compiled_code(code, *args, **kwargs):
            # (the filename is the one that Python would give it)
            return run_code(shell.compile(code, "<string>", "exec"), *args, **kwargs)
        return run_compiled_code

    for method in ("_run_with_profiler", "_debug_exec"):
        run_code = getattr(magics, method, None)
        if run_code is not None:
            setattr(magics, method, compiling_code(run_code))


def is_header_frame(frame):
    """Determine whether the given frame is of a function in Coconut's header."""
    return frame.f_globals is RUNNER.vars or is_coconut_header_frame(frame)


def is_kernel_frame(frame):
    """Determine whether the given frame isn't of code that's being debugged: Coconut's header, or what's running the kernel."""
    filename = to_text(frame.f_code.co_filename)
    return (
        is_internal_frame(frame)
        or is_header_frame(frame)
        or get_module_name(frame).split(".", 1)[0] in ("IPython", "ipykernel")
        # (coconut.icoconut.__main__ is run as __main__ by the code in the kernelspec)
        or filename.startswith(icoconut_dir + os.sep)
        or filename == "<string>" and frame.f_back is None
    )


def filter_kwargs_for(func, kwargs):
    """Remove any kwargs that func can't accept.

    ipykernel decides whether to pass new keyword arguments (e.g. cell_id, cell_meta)
    to run_cell by inspecting our signature, so we need to accept **kwargs, but then
    only forward the ones that the underlying IPython method actually supports."""
    if not kwargs:
        return kwargs
    try:
        if hasattr(inspect, "signature"):
            params = inspect.signature(func).parameters
            if any(p.kind == p.VAR_KEYWORD for p in params.values()):
                return kwargs
            accepted = set(
                name for name, p in params.items()
                if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
            )
        else:
            argspec = inspect.getargspec(func)
            if argspec.keywords is not None:
                return kwargs
            accepted = set(argspec.args)
    except (TypeError, ValueError):
        return kwargs
    return dict((k, v) for k, v in kwargs.items() if k in accepted)


# -----------------------------------------------------------------------------------------------------------------------
# KERNEL:
# -----------------------------------------------------------------------------------------------------------------------

if LOAD_MODULE:

    COMPILER.warm_up(enable_incremental_mode=True)

    class CoconutCompiler(CachingCompiler, object):
        """IPython compiler for Coconut."""
        compiles_coconut = True

        # ipykernel's debugger, if it has one
        debugger = None

        def __init__(self):
            super(CoconutCompiler, self).__init__()

            # we compile the header here to cache the proper __future__ imports
            header = COMPILER.getheader("sys")
            super(CoconutCompiler, self).__call__(header, "<string>", "exec")

        @property
        def debugging(self):
            """Whether the debugger has been turned on."""
            return self.debugger is not None and self.debugger.is_started

        def get_code_name(self, raw_code, code, number):
            """Version of get_code_name that gives cells the filenames that ipykernel's debugger expects, if there is one."""
            if self.debugger is None:
                return super(CoconutCompiler, self).get_code_name(raw_code, code, number)
            from ipykernel.compiler import get_file_name
            return get_file_name(raw_code)

        @override
        def ast_parse(self, source, filename="<unknown>", *args, **kwargs):
            """Version of ast_parse that compiles Coconut code first, such that what it returns has the line numbers of the Coconut code."""
            source = to_text(source)
            if not isinstance(filename, (str, bytes)):  # a Path
                filename = str(filename)
            syntax_err = None
            try:
                compiled = parse_cell(source)
            except CoconutSyntaxError as err:
                syntax_err = err.python_syntax_err(filename, source)
            except CoconutException as err:
                syntax_err = err.syntax_err()
            # (raised here so that it doesn't show the error that it was made from too)
            if syntax_err is not None:
                raise syntax_err
            # (Coconut already gave the warnings Python's compiler gives for the code it compiled, at the Coconut source)
            with ignoring_compile_warnings(COMPILER.compiled_code_runs_here()):
                tree = super(CoconutCompiler, self).ast_parse(compiled, filename, *args, **kwargs)
            use_source_line_numbers(tree, compiled, source, debugging=self.debugging)
            register_remapped_code(filename, compiled, source)
            if self.debugging and not filename.startswith("<"):
                tree = set_up_debugpy_for_cell(tree, filename, self.flags)
            return tree

        @override
        def __call__(self, source, filename, symbol, *args, **kwargs):
            """Version of __call__ that compiles Coconut code first."""
            if isinstance(source, (str, bytes)):
                source = self.ast_parse(source, filename, symbol)
            with ignoring_compile_warnings(COMPILER.compiled_code_runs_here()):
                code = super(CoconutCompiler, self).__call__(source, filename, symbol, *args, **kwargs)
            if self.debugging:
                code = rename_generated_methods_in_cell(code, source, filename)
            return code

    if TransformerManager is not None:
        class CoconutTransformerManager(TransformerManager, object):
            """IPython transformer manager for Coconut."""

            @override
            def check_complete(self, cell):
                """Version of check_complete that checks code that isn't valid Python as Coconut."""
                status, indent = super(CoconutTransformerManager, self).check_complete(cell)
                if status == "invalid":
                    code = cell.rstrip()
                    status = COMPILER.check_complete(code, after_blank_line="\n" in cell[len(code):])
                    if status == "incomplete":
                        indent = get_next_indent(code)
                return status, indent

    else:
        class CoconutSplitter(IPythonInputSplitter, object):
            """IPython splitter for Coconut."""

            def __init__(self, *args, **kwargs):
                """Version of __init__ that sets up Coconut code compilation."""
                super(CoconutSplitter, self).__init__(*args, **kwargs)
                self._original_compile, self._compile = self._compile, self._coconut_compile
                self.assemble_logical_lines = self._coconut_assemble_logical_lines()

            def _coconut_compile(self, source, *args, **kwargs):
                """Version of _compile that checks Coconut code.
                None means that the code should not be run as is.
                Any other value means that it can."""
                if replace_all(source, default_whitespace_chars, "").endswith("\n\n"):
                    return True
                elif COMPILER.needs_more_lines(source):
                    return None
                elif "\n" in source.rstrip():
                    return None
                else:
                    return True

            @staticmethod
            @CoroutineInputTransformer.wrap
            def _coconut_assemble_logical_lines():
                """Version of assemble_logical_lines() that respects strings/parentheses/brackets/braces."""
                line = ""
                while True:
                    line = (yield line)
                    if not line or line.isspace():
                        continue

                    parts = []
                    level = 0
                    while line is not None:

                        # get no_strs_line
                        no_strs_line = None
                        while no_strs_line is None:
                            no_strs_line = line.strip()
                            if no_strs_line:
                                no_strs_line = COMPILER.remove_strs(no_strs_line)
                                if no_strs_line is None:
                                    # if we're in the middle of a string, fetch a new line
                                    for _ in range(num_assemble_logical_lines_tries):
                                        new_line = (yield None)
                                        if new_line is not None:
                                            break
                                    if new_line is None:
                                        # if we're not able to build a no_strs_line, we should stop doing line joining
                                        level = 0
                                        no_strs_line = ""
                                        break
                                    else:
                                        line += new_line

                        # update paren level
                        level += paren_change(no_strs_line)

                        # put line in parts and break if done
                        if get_comment(line):
                            parts.append(line)
                            break
                        elif level < 0:
                            parts.append(line)
                        elif no_strs_line.endswith("\\"):
                            parts.append(line[:-1])
                        else:
                            parts.append(line)
                            break

                        # if we're not done, fetch a new line
                        for _ in range(num_assemble_logical_lines_tries):
                            line = (yield None)
                            if line is not None:
                                break

                    line = ''.join(parts)

    INTERACTIVE_SHELL_CODE = ('''
input_transformer_manager = Instance(CoconutTransformerManager, ())
''' if TransformerManager is not None else '''
input_splitter = CoconutSplitter(line_input_checker=True)
input_transformer_manager = CoconutSplitter(line_input_checker=False)
''') + '''
@override
def init_instance_attrs(self):
    """Version of init_instance_attrs that uses CoconutCompiler, and makes what doesn't depend on that work with Coconut code too."""
    super({cls}, self).init_instance_attrs()
    self.compile = CoconutCompiler()
    show_source_in_ipython_help(compiles_cells=True)
    reload_coconut_modules_in_ipython()

@override
def init_magics(self):
    """Version of init_magics that makes all of the magics that run code work with Coconut code."""
    super({cls}, self).init_magics()
    compile_code_of_magics(self)

@override
def init_traceback_handlers(self, *args, **kwargs):
    """Version of init_traceback_handlers that shows Coconut source in tracebacks, and leaves Coconut's header out of them."""
    super({cls}, self).init_traceback_handlers(*args, **kwargs)
    show_source_in_ipython_tracebacks(
        self.InteractiveTB, is_header_frame,
        # (IPython keeps the filenames of the cells here so that it can show their numbers instead)
        is_coconut_cell=lambda filename: filename in getattr(self.compile, "_filename_map", ()),
    )

@override
def init_user_ns(self):
    """Version of init_user_ns that adds Coconut built-ins."""
    super({cls}, self).init_user_ns()
    RUNNER.update_vars(self.user_ns)
    # (except for names that something else, such as what this is embedded in, has already defined)
    self.user_ns_hidden.update((var, val) for var, val in RUNNER.vars.items() if self.user_ns.get(var) is val)

@override
def run_cell(self, raw_cell, store_history=False, silent=False, shell_futures=True, **kwargs):
    """Version of run_cell that always uses shell_futures."""
    # the presence of **kwargs means ipykernel thinks we accept new arguments like
    #  cell_id and cell_meta, so we have to filter out any that IPython doesn't support
    #  (we check InteractiveShell since ZMQInteractiveShell.run_cell just forwards *args, **kwargs)
    kwargs = filter_kwargs_for(InteractiveShell.run_cell, kwargs)
    return super({cls}, self).run_cell(raw_cell, store_history, silent, shell_futures=True, **kwargs)

if asyncio is not None and hasattr(InteractiveShell, "run_cell_async"):
    @override
    {coroutine}def run_cell_async(self, raw_cell, store_history=False, silent=False, shell_futures=True, **kwargs):
        """Version of run_cell_async that always uses shell_futures."""
        # same as above
        kwargs = filter_kwargs_for(InteractiveShell.run_cell_async, kwargs)
        return super({cls}, self).run_cell_async(raw_cell, store_history, silent, shell_futures=True, **kwargs)

@override
def safe_execfile(self, fname, *where, **kwargs):
    """Version of safe_execfile that compiles Coconut files first (e.g. for %run)."""
    if os.path.splitext(str(fname))[1] in code_exts:
        for namespace in where[:1]:
            for name, value in RUNNER.vars.items():
                namespace.setdefault(name, value)
        # (this makes it use our compiler)
        kwargs["shell_futures"] = True
    return super({cls}, self).safe_execfile(fname, *where, **kwargs)

if _should_be_async is not None and hasattr(InteractiveShell, "should_run_async"):
    @override
    def should_run_async(self, raw_cell, *args, **kwargs):
        """Version of should_run_async that checks whether the compiled code needs to be run asynchronously
        (e.g. for a top-level await), rather than the Coconut code, which isn't valid Python if it uses Coconut syntax."""
        if not self.autoawait or kwargs.get("preprocessing_exc_tuple") is not None:
            return super({cls}, self).should_run_async(raw_cell, *args, **kwargs)
        cell = kwargs.get("transformed_cell")
        if cell is None:
            cell = self.transform_cell(raw_cell)
        try:
            compiled = parse_cell(cell, run_next=True)
        except CoconutException:
            # (the error is shown when the cell is run)
            return False
        with ignoring_compile_warnings(COMPILER.compiled_code_runs_here()):
            return _should_be_async(compiled)

@override
def user_expressions(self, expressions):
    """Version of user_expressions that compiles Coconut code first."""
    compiled_expressions = {dict}
    for key, expr in expressions.items():
        try:
            compiled_expressions[key] = COMPILER.parse_eval(expr, keep_state=True)
        except CoconutException:
            compiled_expressions[key] = expr
    return super({cls}, self).user_expressions(compiled_expressions)
'''

    format_dict = dict(
        dict="{}",
        coroutine=(
            "" if PY311 else
            """@asyncio.coroutine
    """
        ),
    )

    class CoconutShell(ZMQInteractiveShell, object):
        """ZMQInteractiveShell for Coconut."""
        exec(INTERACTIVE_SHELL_CODE.format(cls="CoconutShell", **format_dict))

    InteractiveShellABC.register(CoconutShell)

    class CoconutShellEmbed(InteractiveShellEmbed, object):
        """InteractiveShellEmbed for Coconut."""
        exec(INTERACTIVE_SHELL_CODE.format(cls="CoconutShellEmbed", **format_dict))

    InteractiveShellABC.register(CoconutShellEmbed)

    DEBUG_REQUEST_CODE = '''
@override
async def do_debug_request(self, msg):
    """Version of do_debug_request that makes ipykernel's debugger work with Coconut code."""
    reply = await super(CoconutKernel, self).do_debug_request(msg)
    # (there's no reply if debugpy isn't available, and not every successful one says that it is)
    if reply and reply.get("success", True):
        self.finish_debug_request(msg, reply)
    return reply
'''

    class CoconutKernel(IPythonKernel, object):
        """Jupyter kernel for Coconut."""
        shell_class = CoconutShell
        use_experimental_completions = True
        implementation = "icoconut"
        implementation_version = VERSION
        language = "coconut"
        language_version = VERSION
        banner = version_banner
        language_info = {
            "name": "coconut",
            "version": VERSION,
            "mimetype": mimetype,
            "codemirror_mode": codemirror_mode,
            "pygments_lexer": "coconut",
            "file_extension": code_exts[0],
        }
        help_links = [
            {
                "text": "Coconut Tutorial",
                "url": tutorial_url,
            },
            {
                "text": "Coconut Documentation",
                "url": documentation_url,
            },
        ]

        def __init__(self, *args, **kwargs):
            super(CoconutKernel, self).__init__(*args, **kwargs)
            if self.log is None:
                self.log = logging.getLogger(__name__)
            # (ipykernel only has a debugger if debugpy is available)
            if getattr(self, "debugger", None) is not None:
                self.shell.compile.debugger = self.debugger
                header_namespaces[self.implementation] = RUNNER.vars
                hide_variables_from_debugpy()
                self.shell.events.register("post_execute", end_debugpy_step)

        if hasattr(IPythonKernel, "do_debug_request"):
            exec(DEBUG_REQUEST_CODE)

        if hasattr(IPythonKernel, "_clean_thread_parent_frames"):
            def _clean_thread_parent_frames(self, phase, info):
                """Version of _clean_thread_parent_frames, which ipykernel has run whenever garbage collection starts and which lists all
                threads, that doesn't wait forever if that's while this thread is already listing them, as debugpy often does. (Newer
                Pythons have a lock for that that the same thread can take again.)"""
                lock = threading._active_limbo_lock
                # (what doesn't get cleaned up now will be the next time)
                if not isinstance(lock, type(threading.Lock())) or not lock.locked():
                    super(CoconutKernel, self)._clean_thread_parent_frames(phase, info)

        def finish_debug_request(self, msg, reply):
            """Do what's necessary for debugging Coconut code after the given request to the debugger succeeds, changing the reply to it."""
            command = msg["command"]
            if command == "attach":
                set_up_debugpy(is_kernel_frame)
                use_debug_importer()
            elif command == "disconnect":
                use_debug_importer(False)
            elif command == "modules":
                for module in reply["body"]["modules"]:
                    module["path"] = mapped_paths.get(module["path"], module["path"])
            elif command == "source" and is_coconut_path(msg["arguments"]["source"]["path"]):
                # (so that it's highlighted)
                reply["body"].setdefault("mimeType", "text/x-python")

        @override
        def do_complete(self, code, cursor_pos):
            # first try with Jedi completions
            self.use_experimental_completions = True
            try:
                return super(CoconutKernel, self).do_complete(code, cursor_pos)
            except Exception:
                logger.print_exc()
                logger.warn_err(CoconutInternalException("experimental IPython completion failed, defaulting to shell completion"), force=True)

            # then if that fails default to shell completions
            self.use_experimental_completions = False
            try:
                return super(CoconutKernel, self).do_complete(code, cursor_pos)
            finally:
                self.use_experimental_completions = True

    class CoconutKernelApp(IPKernelApp, object):
        """IPython kernel app that uses the Coconut kernel."""
        name = "coconut-kernel"
        classes = IPKernelApp.classes + [CoconutKernel, CoconutShell]
        kernel_class = CoconutKernel
        subcommands = {}

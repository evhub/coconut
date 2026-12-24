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
    default_whitespace_chars,
    num_assemble_logical_lines_tries,
)
from coconut.terminal import logger
from coconut.util import override, replace_all
from coconut.compiler import Compiler
from coconut.compiler.util import should_indent, paren_change, get_comment, rem_comment
from coconut.command.util import Runner, ignoring_compile_warnings
from coconut.tracebacks import to_text, is_in_coconut_header
from coconut.debugger import header_module_name, use_source_line_numbers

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

try:
    from papermill.translators import (
        papermill_translators,
        PythonTranslator,
    )
except ImportError:
    papermill_translators = None


# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------

# (the lines of the Coconut source aren't needed, since it's what gets shown, and could have what looks like a line number in them)
COMPILER = Compiler(**dict(coconut_kernel_kwargs, keep_lines=False))

RUNNER = Runner(COMPILER)


def shell_namespace():
    """Get the namespace of the running IPython shell, or None if there isn't one."""
    try:
        if InteractiveShell.initialized():
            return InteractiveShell.instance().user_ns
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
        # (so that it can warn about undefined names, other than those that earlier cells defined)
        COMPILER.interpreter_names = shell_namespace()
        try:
            compiled = COMPILER.parse_block(code, keep_state=True, python_check=True)
        except CoconutException as parse_err:
            err = parse_err
        finally:
            COMPILER.interpreter_names = None
    compiled_cell.clear()
    if run_next:
        compiled_cell[code] = compiled, err
    if err is not None:
        raise err
    return compiled


def should_indent_input(code):
    """Determine whether the given input needs more lines (ignoring the contents of strings)."""
    no_strs_code = COMPILER.remove_strs(code)
    # (the strings can't be removed if there's an unclosed string)
    return no_strs_code is None or should_indent(no_strs_code)


def check_complete(code):
    """Determine whether the given input that uses Coconut syntax is "complete", needs more lines ("incomplete"), or can't be right
    ("invalid"). Returns (that, how many spaces to indent the next line by if it's incomplete)."""
    no_strs_code = COMPILER.remove_strs(code)
    if no_strs_code is None:
        return "invalid", None
    level = indent = stmt_indent = 0
    line = ""
    for full_line in no_strs_code.expandtabs(4).splitlines():
        base_line = rem_comment(full_line).strip()
        if base_line:
            line, indent = base_line, len(full_line) - len(full_line.lstrip())
            if level == 0:
                stmt_indent = indent
            level += paren_change(line)
    if level > 0:
        return "invalid", None
    elif level < 0:
        return "incomplete", indent
    elif line.endswith((":", "=")):
        return "incomplete", stmt_indent + 4
    elif line.startswith("@"):
        return "incomplete", stmt_indent
    # as in Python, a blank line ends a block
    elif stmt_indent and not code.rstrip(" \t").endswith("\n"):
        return "incomplete", stmt_indent
    else:
        return "complete", None


def is_header_frame(frame):
    """Determine whether the given frame is of a function in Coconut's header."""
    module_name = to_text(frame.f_globals.get("__name__") or "")
    return (
        module_name.rpartition(".")[-1] == header_module_name
        or frame.f_globals is RUNNER.vars
        or frame.f_code.co_name != "<module>" and is_in_coconut_header(to_text(frame.f_code.co_filename), frame.f_code.co_firstlineno)
    )


def hide_header_frames(formatter):
    """Make the given IPython traceback formatter leave out Coconut's header."""
    get_records = formatter.get_records

    def get_shown_records(*args, **kwargs):
        """Version of get_records that leaves out Coconut's header."""
        records = get_records(*args, **kwargs)
        shown_records = []
        for record in records or ():
            # (a tuple starting with the frame on IPython < 8)
            frame = record[0] if isinstance(record, tuple) else record.frame
            if frame is None or not is_header_frame(frame):
                shown_records.append(record)
        return shown_records or records
    formatter.get_records = get_shown_records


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

if papermill_translators is not None:
    papermill_translators.register("coconut", PythonTranslator)


if LOAD_MODULE:

    COMPILER.warm_up(enable_incremental_mode=True)

    class CoconutCompiler(CachingCompiler, object):
        """IPython compiler for Coconut."""
        compiles_coconut = True

        def __init__(self):
            super(CoconutCompiler, self).__init__()

            # we compile the header here to cache the proper __future__ imports
            header = COMPILER.getheader("sys")
            super(CoconutCompiler, self).__call__(header, "<string>", "exec")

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
            use_source_line_numbers(tree, compiled, source)
            return tree

        @override
        def __call__(self, source, filename, symbol, *args, **kwargs):
            """Version of __call__ that compiles Coconut code first."""
            if isinstance(source, (str, bytes)):
                source = self.ast_parse(source, filename, symbol)
            with ignoring_compile_warnings(COMPILER.compiled_code_runs_here()):
                return super(CoconutCompiler, self).__call__(source, filename, symbol, *args, **kwargs)

    if TransformerManager is not None:
        class CoconutTransformerManager(TransformerManager, object):
            """IPython transformer manager for Coconut."""

            @override
            def check_complete(self, cell):
                """Version of check_complete that handles Coconut code."""
                status, indent = super(CoconutTransformerManager, self).check_complete(cell)
                if status == "invalid":  # as Python
                    return check_complete(cell)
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
                elif should_indent_input(source):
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
    """Version of init_instance_attrs that uses CoconutCompiler."""
    super({cls}, self).init_instance_attrs()
    self.compile = CoconutCompiler()

@override
def init_traceback_handlers(self, *args, **kwargs):
    """Version of init_traceback_handlers that leaves Coconut's header out of tracebacks."""
    super({cls}, self).init_traceback_handlers(*args, **kwargs)
    hide_header_frames(self.InteractiveTB)

@override
def init_user_ns(self):
    """Version of init_user_ns that adds Coconut built-ins."""
    super({cls}, self).init_user_ns()
    RUNNER.update_vars(self.user_ns)
    RUNNER.update_vars(self.user_ns_hidden)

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

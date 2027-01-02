#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude, Anton (anki-code)
License: Apache 2.0
Description: Endpoints for Coconut's external integrations.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os
import sys
import copy
from contextlib import contextmanager
from types import MethodType

from coconut.constants import (
    PY34,
    reserved_prefix,
    match_to_args_var,
    match_to_kwargs_var,
    coconut_kernel_kwargs,
    enabled_xonsh_modes,
    xonsh_exec_env_var,
    interpreter_uses_incremental,
    code_exts,
)
from coconut.util import memoize_with_exceptions, split_lines

# -----------------------------------------------------------------------------------------------------------------------
# IPYTHON:
# -----------------------------------------------------------------------------------------------------------------------


def embed(kernel=False, depth=0, **kwargs):
    """If _kernel_=False (default), embeds a Coconut Jupyter console
    initialized from the current local namespace. If _kernel_=True,
    launches a Coconut Jupyter kernel initialized from the local
    namespace that can then be attached to. _kwargs_ are as in
    IPython.embed or IPython.embed_kernel based on _kernel_."""
    from coconut.icoconut.embed import embed, embed_kernel, extract_module_locals
    if kernel:
        mod, locs = extract_module_locals(1 + depth)
        embed_kernel(module=mod, local_ns=locs, **kwargs)
    else:
        embed(stack_depth=3 + depth, **kwargs)


def compiling_cells_of(shell, comp):
    """While in this, the given compiler compiles code as cells for the given IPython shell (or None if there isn't one)."""
    return comp.interactive(
        getattr(shell, "user_ns", None),
        # (by default, IPython only shows the value of the last statement)
        shows_all_values=getattr(shell, "ast_node_interactivity", None) in ("all", "last"),
    )


class ShownSourceLine(object):
    """A line of the Coconut source for IPython to show in a traceback (in place of a stack_data.Line)."""

    def __init__(self, lineno, is_current, text, colored_text):
        self.lineno = lineno
        self.is_current = is_current
        self.text = text
        self.colored_text = colored_text

    def render(self, pygmented=False, **kwargs):
        """Get the text to show for the line."""
        return self.colored_text if pygmented else self.text


def highlight_lines(source, formatter):
    """Get the lines of the given Coconut source highlighted with the given pygments formatter (or as they are if it's None)."""
    if formatter is not None:
        from pygments import highlight
        from coconut.highlighter import CoconutLexer
        source = highlight(source, CoconutLexer(stripnl=False), formatter)
    return source.split("\n")


class ShownSourceFrame(object):
    """What IPython shows of a frame of compiled Coconut code in a traceback (in place of the given stack_data.FrameInfo, or None if
    there isn't one), given what get_coconut_source_context returns."""

    def __init__(self, compiled_frame, frame, source_name, source_ln, source_lines, first_ln):
        self.compiled_frame = compiled_frame
        self.frame = frame
        self.code = frame.f_code
        self.filename = source_name
        self.lineno = source_ln
        self.executing = getattr(compiled_frame, "executing", None)

        indent = min(len(line) - len(line.lstrip()) for line in source_lines if line.strip())
        source_lines = [line[indent:] for line in source_lines]
        formatter = getattr(getattr(compiled_frame, "options", None), "pygments_formatter", None)
        colored_lines = highlight_lines("\n".join(source_lines), formatter)
        self.lines = [
            ShownSourceLine(first_ln + i, first_ln + i == source_ln, line, colored_line)
            for i, (line, colored_line) in enumerate(zip(source_lines, colored_lines))
        ]

    @property
    def variables_in_executing_piece(self):
        """The variables in the code that was running, other than those that only the compiled code has."""
        return [
            var for var in getattr(self.compiled_frame, "variables_in_executing_piece", ())
            if not var.name.startswith(reserved_prefix)
        ]


def highlight_cell_lines(cell_frame):
    """Get the lines to show for the given stack_data.FrameInfo of a cell of Coconut code, which stack_data takes for Python, with
    Coconut's highlighting."""
    colored_lines = highlight_lines(cell_frame.source.text, cell_frame.options.pygments_formatter)
    indent = min([len(line.text) - len(line.text.lstrip()) for line in cell_frame.lines if hasattr(line, "text") and line.text.strip()] or [0])
    shown_lines = []
    for line in cell_frame.lines:
        # (there are also things that say that there are lines in between that aren't shown)
        if hasattr(line, "text"):
            colored_line = colored_lines[line.lineno - 1].replace(line.text[:indent], "", 1)
            line = ShownSourceLine(line.lineno, line.is_current, line.text[indent:], colored_line)
        shown_lines.append(line)
    return shown_lines


def show_source_in_record(record, is_coconut_cell=lambda filename: False):
    """Make the given frame, from an IPython traceback formatter's get_records, show the Coconut source instead of the compiled code.
    is_coconut_cell should return whether the source that there is for the given filename is that of a cell of Coconut code."""
    from coconut.tracebacks import to_text, get_coconut_source_line, get_coconut_source_context
    # (IPython < 8, whose filenames come from __file__, which doesn't say that a file is in __coconut_cache__)
    if isinstance(record, tuple):
        frame, _, lineno, func, lines, index = record
        shown_linenos = () if index is None else range(lineno - index, lineno - index + len(lines))
        source_context = get_coconut_source_context(to_text(frame.f_code.co_filename), lineno, shown_linenos)
        if source_context is None:
            return record
        source_name, source_ln, source_lines, first_ln = source_context
        return frame, source_name, source_ln, func, [line + "\n" for line in source_lines], source_ln - first_ln
    # (early versions of IPython 8 use stack_data's own frames, and for very long files, others don't use stack_data)
    compiled_frame = getattr(record, "_sd", record)
    # (records for skipped frames only have a description of them, e.g. "f at line 2 (100 times)")
    if hasattr(compiled_frame, "frame_keys"):
        description = record.description
        for code, lineno in set(compiled_frame.frame_keys):
            source_info = get_coconut_source_line(code.co_filename, lineno)
            if source_info is not None:
                old, new = (code.co_name + " at line " + str(ln) + " (" for ln in (lineno, source_info[1]))
                description = description.replace(old, new)
        record = copy.copy(record)
        record.description = description
        return record
    lineno = record.lineno[0] if isinstance(record.lineno, tuple) else record.lineno
    if compiled_frame is None:
        shown_linenos = range(lineno - 2, lineno + 3)
    else:
        shown_linenos = [line.lineno for line in compiled_frame.lines if hasattr(line, "lineno")]
    source_context = get_coconut_source_context(record.filename, lineno, shown_linenos)
    if source_context is None:
        # (when IPython doesn't use stack_data for a cell, it shows all of it, but numbers its lines from the first one that Python
        #  gives the code that was running, which on PyPy is that of the statement that was running)
        code = getattr(record, "code", None)
        if compiled_frame is None and code is not None and code.co_name == "<module>" and code.co_firstlineno != 1:
            record = copy.copy(record)
            record.code = code.replace(co_firstlineno=1)
        elif compiled_frame is not None and compiled_frame.options.pygments_formatter is not None and is_coconut_cell(record.filename):
            # (which replaces the value of a cached property)
            vars(compiled_frame)["lines"] = highlight_cell_lines(compiled_frame)
        return record
    shown_frame = ShownSourceFrame(compiled_frame, record.frame, *source_context)
    if compiled_frame is record:
        return shown_frame
    record = copy.copy(record)
    record.filename, record.lineno, record._sd = shown_frame.filename, shown_frame.lineno, shown_frame
    return record


def is_coconut_header_frame(frame):
    """Determine whether the given frame is of a function in the header of a compiled Coconut file."""
    from coconut.debugger import header_module_name, get_module_name
    from coconut.tracebacks import to_text, is_in_coconut_header
    return (
        get_module_name(frame).rpartition(".")[-1] == header_module_name
        or frame.f_code.co_name != "<module>" and is_in_coconut_header(to_text(frame.f_code.co_filename), frame.f_code.co_firstlineno)
    )


def show_source_in_ipython_tracebacks(formatter, is_hidden_frame=is_coconut_header_frame, is_coconut_cell=lambda filename: False):
    """Make the given IPython traceback formatter show the Coconut source of compiled Coconut code (see show_source_in_record), and
    leave out hidden frames."""
    from coconut.tracebacks import to_text, get_coconut_source_line, is_match_error, explain_match_error

    if getattr(formatter, "shows_coconut_source", False):
        return
    formatter.shows_coconut_source = True

    get_records = formatter.get_records
    format_record = formatter.format_record
    extract_tb = getattr(formatter, "_extract_tb", None)

    def get_source_records(*args, **kwargs):
        """Version of get_records that shows the Coconut source."""
        records = get_records(*args, **kwargs)
        shown_records = []
        for record in records or ():
            # (a tuple starting with the frame on IPython < 8)
            frame = record[0] if isinstance(record, tuple) else getattr(record, "frame", None)
            if frame is None or not is_hidden_frame(frame):
                try:
                    record = show_source_in_record(record, is_coconut_cell)
                except Exception:
                    # (showing a traceback should never fail because of this)
                    pass
                shown_records.append(record)
        return shown_records or records
    formatter.get_records = get_source_records

    def format_source_record(record, *args, **kwargs):
        """Version of format_record that shows a pattern-matching function's parameters without their compiled names."""
        formatted = format_record(record, *args, **kwargs)
        frame = record if args else getattr(record, "frame", None)
        if frame is not None and match_to_args_var in frame.f_code.co_varnames:
            for var in (match_to_args_var, match_to_kwargs_var):
                formatted = formatted.replace("*" + var, "*" + var[len(reserved_prefix + "_match_"):], 1)
        return formatted
    formatter.format_record = format_source_record

    def extract_source_tb(tb):
        """Version of _extract_tb (which is only used for %xmode Plain) that shows the Coconut source."""
        extracted = extract_tb(tb)
        shown = []
        for filename, lineno, name, line in extracted or ():
            hidden = tb is not None and is_hidden_frame(tb.tb_frame)
            tb = None if tb is None else tb.tb_next
            if not hidden:
                source_info = get_coconut_source_line(to_text(filename), lineno)
                if source_info is not None and source_info[0] and source_info[2] is not None:
                    filename, lineno, line = source_info
                shown.append((filename, lineno, name, line))
        return shown or extracted
    if extract_tb is not None:
        formatter._extract_tb = extract_source_tb

    def explaining_match_errors(format_exception):
        """Make a method that formats just what an exception says also say why a pattern didn't match."""
        def format_and_explain(etype, evalue, *args, **kwargs):
            formatted = format_exception(etype, evalue, *args, **kwargs)
            # (%xmode Docs is for copying into doctests)
            if formatted and is_match_error(evalue) and getattr(formatter, "mode", None) != "Docs":
                explanation = explain_match_error(evalue)
                formatted = list(formatted)
                formatted[0] += explanation if formatted[0].endswith("\n") else ("\n" + explanation).rstrip()
            return formatted
        return format_and_explain
    # (the second is what %xmode Plain and %xmode Minimal use)
    for method in ("format_exception", "_format_exception_only"):
        if hasattr(formatter, method):
            setattr(formatter, method, explaining_match_errors(getattr(formatter, method)))


def get_class_codes(cls):
    """Get the code objects of the functions defined in the given class."""
    codes = []
    # (Python 2 doesn't have __qualname__)
    prefix = getattr(cls, "__qualname__", cls.__name__) + "."
    for value in vars(cls).values():
        func = getattr(value, "fget", None) or getattr(value, "__func__", value)
        code = getattr(func, "__code__", None)
        if code is not None and getattr(func, "__qualname__", prefix).startswith(prefix):
            codes.append(code)
    return codes


def find_statements_at(statements, line):
    """Get the statement that the given line is in, and the ones that that's in, starting with the outermost one, from the statements
    of a coconut.lsp.scopes.Reader. Each is given as the index of its first line and the index of its last one, including decorators,
    and its tokens."""
    from coconut.lsp.scopes import last_line
    first_line = None
    for statement in statements:
        if first_line is None:
            first_line = statement.items[0].line
        # (each decorator is a statement of its own)
        if statement.items[0].text == "@":
            continue
        if first_line <= line <= last_line(statement):
            return [(first_line, last_line(statement), statement.items)] + find_statements_at(statement.children, line)
        first_line = None
    return []


def get_coconut_object_source(obj, compiles_cells=False):
    """Get (path to the compiled file or name of the cell, Coconut source) for where the given function, class, or module is defined, or
    None if it isn't from Coconut code. If compiles_cells, code that isn't from a file is from a cell with Coconut code in it."""
    import inspect
    from coconut.debugger import get_function_codes
    from coconut.lsp.scopes import Reader
    from coconut.tracebacks import to_text, read_text, get_coconut_source_path, get_coconut_source_context, get_source_lines

    if inspect.ismodule(obj):
        filename = getattr(getattr(obj, "__spec__", None), "origin", None) or obj.__file__
        source_path = get_coconut_source_path(filename)
        return None if source_path is None else (filename, read_text(source_path))

    class_name = None
    codes = get_function_codes(obj)
    if not codes:
        cls = obj if isinstance(obj, type) else type(obj)
        class_name = to_text(cls.__name__)
        # (a union without any methods can be found by its variants)
        for some_class in [cls] + type.__subclasses__(cls):
            codes = get_class_codes(some_class)[:1]
            if codes:
                break

    blocks = []
    for code in codes:
        filename = to_text(code.co_filename)
        source_context = get_coconut_source_context(filename, code.co_firstlineno, ())
        if source_context is not None:
            source_name, source_ln, _, _ = source_context
        elif compiles_cells and (os.path.splitext(filename)[1] in code_exts or not os.path.exists(filename)):
            source_name, source_ln = filename, code.co_firstlineno
        else:
            return None
        source_lines = [line + "\n" for line in get_source_lines(filename, source_name)]
        found = find_statements_at(Reader("".join(source_lines)).statements(), source_ln - 1)
        if class_name is not None:
            found = [
                (first_line, last_line, items) for first_line, last_line, items in found
                if any(item.text in ("class", "data", "union") and name.text == class_name for item, name in zip(items, items[1:]))
            ]
        if not found:
            return None
        first_line, last_line, _ = found[-1]
        block = "".join(source_lines[first_line:last_line + 1])
        if block not in blocks:
            blocks.append(block)
    return (filename, "".join(blocks)) if blocks else None


def show_source_in_ipython_help(compiles_cells=False):
    """Make IPython's <object>?? show the Coconut source of compiled Coconut code (see get_coconut_object_source)."""
    from IPython.core import oinspect

    getsource, find_file = oinspect.getsource, oinspect.find_file
    if getattr(getsource, "shows_coconut_source", False):
        return

    def get_filename_and_source(obj):
        """Get the filename and the Coconut source for the given object, or (None, None) to show it the way it is without Coconut."""
        try:
            return get_coconut_object_source(obj, compiles_cells) or (None, None)
        except Exception:
            return None, None

    def get_shown_source(obj, *args, **kwargs):
        """Version of getsource that gets the Coconut source."""
        # (for a property, getsource calls this for each of its functions)
        source = None if isinstance(obj, property) else get_filename_and_source(obj)[1]
        return getsource(obj, *args, **kwargs) if source is None else source
    get_shown_source.shows_coconut_source = True
    oinspect.getsource = get_shown_source

    def find_shown_file(obj):
        """Version of find_file that also finds the cells that classes are defined in, since the source is only shown if there's a file."""
        filename = find_file(obj)
        if filename is None:
            filename = get_filename_and_source(obj)[0]
        return filename
    oinspect.find_file = find_shown_file


def reload_coconut_modules_in_ipython():
    """Make IPython's %autoreload reload automatically compiled Coconut modules when their source changes."""
    if not PY34:
        # (automatic compilation is in-place, so there's nothing to do)
        return
    from importlib import import_module
    from IPython.extensions import autoreload

    patch_autoreload(autoreload)
    # (before IPython 8, all of its extensions are imported as top-level modules)
    if os.path.dirname(autoreload.__file__) in sys.path:
        toplevel_autoreload = import_module("autoreload")
        if getattr(toplevel_autoreload, "__file__", None) == autoreload.__file__:
            patch_autoreload(toplevel_autoreload)


def patch_autoreload(autoreload):
    """Make the given copy of IPython's autoreload module handle automatically compiled Coconut modules."""
    from coconut.api import CoconutLoader
    from coconut.command.util import import_coconut_header
    from coconut.tracebacks import get_coconut_source_path

    if getattr(autoreload, "reloads_coconut_modules", False):
        return
    autoreload.reloads_coconut_modules = True

    def is_coconut_module(module):
        """Whether the given module is from automatic compilation."""
        return isinstance(getattr(getattr(module, "__spec__", None), "loader", None), CoconutLoader)

    filename_and_mtime = autoreload.ModuleReloader.filename_and_mtime

    def source_filename_and_mtime(self, module):
        """Version of filename_and_mtime that gets the Coconut source file, since the __file__ of a Coconut module is where it would be
        compiled to if that weren't in __coconut_cache__, where there usually isn't a file."""
        if is_coconut_module(module) and module.__name__ not in ("__main__", "__mp_main__"):
            source_path = get_coconut_source_path(module.__spec__.origin)
            if source_path is not None and os.path.exists(source_path):
                return source_path, os.stat(source_path).st_mtime
        return filename_and_mtime(self, module)
    autoreload.ModuleReloader.filename_and_mtime = source_filename_and_mtime

    # (what decides which of a module's objects to update in-place when it's reloaded, where that's a function of its own)
    append_obj = getattr(autoreload, "append_obj", None)

    def append_user_obj(module, objs, name, *args, **kwargs):
        """Version of append_obj that skips what's in Coconut's header, which can't all be updated in-place."""
        if is_coconut_module(module) and (name.startswith(reserved_prefix) or name in vars(import_coconut_header())):
            return False
        return append_obj(module, objs, name, *args, **kwargs)
    if append_obj is not None:
        autoreload.append_obj = append_user_obj

    # (what tries to only update what changed in the module's __file__ first, on newer versions of IPython)
    deduper = getattr(autoreload, "DeduperReloader", None)
    maybe_reload_module = getattr(deduper, "maybe_reload_module", None)
    if maybe_reload_module is not None:
        deduper.maybe_reload_module = lambda self, module: not is_coconut_module(module) and maybe_reload_module(self, module)


@contextmanager
def showing_source_of_cell(ipython, source, is_whole_cell):
    """While in this, the compiled code that the given IPython shell runs next is shown as the given Coconut source, which, if
    is_whole_cell, is all of the current cell."""
    from IPython.core.compilerop import CachingCompiler
    from coconut.tracebacks import register_coconut_source
    cache = CachingCompiler.cache
    # (what's run next isn't a cell of its own, but newer versions of IPython would give it the number of the next cell)
    cell_number = getattr(getattr(ipython.displayhook, "exec_result", None), "execution_count", None)

    def cache_with_source(self, *args, **kwargs):
        """Version of cache, which names the code of a cell, that registers its Coconut source under that name."""
        # (what the cell itself runs is something else)
        CachingCompiler.cache = cache
        name = cache(self, *args, **kwargs)
        register_coconut_source(name, source=source)
        # (which is where newer versions of IPython look up the number of the cell to show in place of the name)
        cell_numbers = getattr(self, "_filename_map", {})
        if is_whole_cell and name in cell_numbers and hasattr(ipython.compile, "_filename_map"):
            ipython.compile._filename_map[name] = cell_numbers[name] if cell_number is None else cell_number
        return name
    CachingCompiler.cache = cache_with_source
    try:
        yield
    finally:
        CachingCompiler.cache = cache


def load_ipython_extension(ipython):
    """Loads Coconut as an IPython extension."""
    # import here to avoid circular dependencies
    from IPython.core.error import UsageError
    from coconut import api
    from coconut.exceptions import CoconutException
    from coconut.terminal import format_error
    from coconut.command.util import import_coconut_header

    __coconut__ = import_coconut_header()

    def add_builtins():
        """Add Coconut's built-ins, except for any names that the user has already defined."""
        ipython.push({
            var: val
            for var, val in vars(__coconut__).items()
            if not var.startswith("__") and (var.startswith(reserved_prefix) or var not in ipython.user_ns)
        })
    add_builtins()

    show_source_in_ipython_tracebacks(ipython.InteractiveTB)
    show_source_in_ipython_help()
    reload_coconut_modules_in_ipython()

    magic_state = api.get_state()
    api.setup(state=magic_state, **coconut_kernel_kwargs)
    api.warm_up(enable_incremental_mode=True, state=magic_state)

    def raise_with_traceback(err, tb_lines):
        """Raise the given error, which IPython then shows as the given lines, such that the cell fails."""
        err._render_traceback_ = lambda *args: tb_lines
        raise err

    # add magic function
    def magic(line, cell=None):
        """Provides %coconut and %%coconut magics."""
        # any arguments are only for the cell that they're passed for
        api.setup(state=magic_state, **coconut_kernel_kwargs)
        if cell is None:
            code = line
        else:
            # first line in block is cmd, rest is code
            line = line.strip()
            if line:
                try:
                    api.cmd_sys(line, state=magic_state)
                except SystemExit:
                    raise UsageError("invalid arguments to %%coconut: " + line)
            # (so that line numbers count the line that the magic is on, as the ones that notebooks show next to the cell do; IPython
            #  would remove an empty line in the Coconut kernel)
            magic_line = "%%coconut" + (" " + line if line else "") + "\n"
            code = "# " + magic_line + cell
        compile_err = None
        try:
            with compiling_cells_of(ipython, magic_state.comp):
                compiled = api.parse_block(code, state=magic_state)
        except CoconutException as err:
            compile_err = err
        # (in the Coconut kernel, which compiles whatever it runs)
        if getattr(ipython.compile, "compiles_coconut", False):
            compiled = code
        if compile_err is not None:
            raise_with_traceback(compile_err, [format_error(compile_err)])

        # (in case they've been removed, as with %reset)
        add_builtins()
        # get the traceback of any error rather than showing it, since it'll be shown when raised
        tracebacks = []
        show_traceback = ipython._showtraceback
        ipython._showtraceback = lambda err_type, err, tb_lines: tracebacks.append(tb_lines)
        try:
            with showing_source_of_cell(ipython, code if cell is None else magic_line + cell, is_whole_cell=cell is not None):
                result = ipython.run_cell(compiled, shell_futures=False)
        finally:
            ipython._showtraceback = show_traceback
        run_err = result.error_before_exec or result.error_in_exec
        if run_err is not None:
            raise_with_traceback(run_err, tracebacks[-1] if tracebacks else [format_error(run_err)])
    ipython.register_magic_function(magic, "line_cell", "coconut")


# -----------------------------------------------------------------------------------------------------------------------
# XONSH:
# -----------------------------------------------------------------------------------------------------------------------

class CoconutXontribLoader(object):
    """Implements Coconut's _load_xontrib_."""
    loaded = False
    compiler = None
    runner = None
    xsh = None
    timing_info = []
    orig_get_cache_filename = None

    def exec_enabled(self):
        """Whether code that xonsh runs in exec mode (.xsh files, execx, ...) should be compiled
        too, which it is only if the user sets $COCONUT_XONSH_EXEC (based on anki-code's work in #907)."""
        env = self.xsh.env if self.xsh is not None else {}
        enabled = env.get(xonsh_exec_env_var, False)
        if isinstance(enabled, str):
            from xonsh.tools import to_bool
            enabled = to_bool(enabled)
        return bool(enabled)

    def compiles_mode(self, mode):
        """Whether Coconut should compile code that xonsh parses in the given mode."""
        return self.loaded and (mode in enabled_xonsh_modes or mode == "exec" and self.exec_enabled())

    @memoize_with_exceptions(128)
    def memoized_parse_xonsh(self, code, exec_mode=False):
        return self.compiler.parse_xonsh(code, exec_mode=exec_mode, keep_state=True)

    def compile_code(self, code, log_name="parse", exec_mode=False):
        """Memoized self.compiler.parse_xonsh."""
        # hide imports to avoid circular dependencies
        from coconut.exceptions import CoconutException
        from coconut.terminal import format_error
        from coconut.util import get_clock_time
        from coconut.terminal import logger

        parse_start_time = get_clock_time()
        quiet, logger.quiet = logger.quiet, True
        success = False
        try:
            if exec_mode:
                # (whole files aren't stripped, so that their line numbers stay the same)
                compiled = self.memoized_parse_xonsh(code, exec_mode=True)
            else:
                # .strip() outside the memoization
                compiled = self.memoized_parse_xonsh(code.strip())
        except CoconutException as err:
            err_str = format_error(err).splitlines()[0]
            compiled = code + "  #" + err_str
        else:
            success = True
        finally:
            logger.quiet = quiet
            self.timing_info.append((log_name, get_clock_time() - parse_start_time))

        return compiled, success

    def new_try_subproc_toks(self, ctxtransformer, node, *args, **kwargs):
        """Version of try_subproc_toks that handles the fact that Coconut
        code may have different columns than Python code."""
        mode = ctxtransformer.mode
        if self.loaded:
            ctxtransformer.mode = "eval"
        try:
            return ctxtransformer.__class__.try_subproc_toks(ctxtransformer, node, *args, **kwargs)
        finally:
            ctxtransformer.mode = mode

    def new_parse(self, parser, code, mode="exec", *args, **kwargs):
        """Coconut-aware version of xonsh's _parse."""
        if self.compiles_mode(mode):
            compiled, success = self.compile_code(code, exec_mode=mode == "exec")
            if mode == "exec" and success:
                try:
                    return parser.__class__.parse(parser, compiled, mode=mode, *args, **kwargs)
                except SyntaxError as err:
                    self.fix_error_line(err, compiled)
                    raise
            code = compiled
        return parser.__class__.parse(parser, code, mode=mode, *args, **kwargs)

    def fix_error_line(self, err, compiled):
        """Make a syntax error in the given compiled code point to the line in the original code that it's from.

        xonsh recovers from syntax errors (e.g. by running the line as a subprocess command) by looking up
        the line they're on in the code that it passed in, which, for whole files, can have fewer lines
        than the compiled code, since one line of Coconut can compile to several lines of Python."""
        # hide imports to avoid circular dependencies
        from coconut.compiler.util import extract_line_num_from_comment

        loc = getattr(err, "loc", None)
        if loc is None:
            return
        compiled_lines = split_lines(compiled)
        if not 1 <= loc.lineno <= len(compiled_lines):
            return
        ln = extract_line_num_from_comment(compiled_lines[loc.lineno - 1])
        if ln is not None and ln != loc.lineno:
            err.loc = loc.__class__(loc.fname, ln, loc.column)
            err.lineno = ln

    def new_compile(self, execer, input, *args, **kwargs):
        """Version of xonsh's Execer.compile that gives code compiled from Coconut the Coconut built-ins
        that it needs, even when it's run without them in its globals (as execx does by default)."""
        mode = kwargs.get("mode", args[0] if args else "exec")
        glbs = kwargs.get("glbs", args[1] if len(args) > 1 else None)
        if self.compiles_mode(mode) and isinstance(glbs, dict) and "_coconut" not in glbs:
            self.runner.update_vars(glbs)
        return execer.__class__.compile(execer, input, *args, **kwargs)

    def new_ctxvisit(self, ctxtransformer, node, inp, ctx, mode="exec", *args, **kwargs):
        """Version of ctxvisit that ensures looking up original lines in inp
        using Coconut line numbers will work properly."""
        if self.compiles_mode(mode):
            from xonsh.tools import get_logical_line

            # hide imports to avoid circular dependencies
            from coconut.terminal import logger
            from coconut.compiler.util import extract_line_num_from_comment

            compiled, success = self.compile_code(inp, log_name="ctxvisit", exec_mode=mode == "exec")

            if success:
                original_lines = tuple(split_lines(inp))
                remaining_ln_pieces = {}
                new_inp_lines = []
                last_ln = 1
                for compiled_line in split_lines(compiled):
                    if not compiled_line.strip():
                        # Coconut adds blank lines (e.g. after function definitions) that don't come from any line in
                        #  the original code, and these shouldn't use up the line that the next compiled line is from
                        new_inp_lines.append("")
                        continue
                    ln = extract_line_num_from_comment(compiled_line, default=last_ln + 1)
                    try:
                        line, _, _ = get_logical_line(original_lines, ln - 1)
                    except IndexError:
                        logger.log_exc()
                        line = original_lines[-1]
                    remaining_pieces = remaining_ln_pieces.get(ln)
                    if remaining_pieces is None:
                        # we handle our own inner_environment rather than have remove_strs do it so that we can reformat
                        with self.compiler.inner_environment():
                            line_no_strs = self.compiler.remove_strs(line, inner_environment=False)
                            if line_no_strs is not None and "@(" in line_no_strs:
                                # xonsh reparses subprocess-mode lines from these original lines,
                                #  so the Coconut code in their @(...) substitutions has to be compiled
                                line_no_strs = self.compiler.compile_xonsh_substitutions(line_no_strs, 0, line_no_strs)
                                # (xonsh finds commands by column, so the indentation has to stay the same)
                                indent = line[:len(line) - len(line.lstrip())]
                                line = indent + self.compiler.reformat(line_no_strs, ignore_errors=True).lstrip()
                            if line_no_strs is not None and ";" in line_no_strs:
                                remaining_pieces = [
                                    self.compiler.reformat(piece, ignore_errors=True)
                                    for piece in line_no_strs.split(";")
                                ]
                            else:
                                remaining_pieces = [line]
                    if remaining_pieces:
                        new_line = remaining_pieces.pop(0)
                    else:
                        new_line = ""
                    remaining_ln_pieces[ln] = remaining_pieces
                    new_inp_lines.append(new_line)
                    last_ln = ln
                inp = "\n".join(new_inp_lines)

            inp += "\n"

        return ctxtransformer.__class__.ctxvisit(ctxtransformer, node, inp, ctx, mode, *args, **kwargs)

    def cache_tag(self):
        """Tag for the names of xonsh's caches of code that Coconut compiles."""
        tag = "coconut-" + VERSION
        if self.exec_enabled():
            tag += "-exec"
        return tag

    def new_get_cache_filename(self, fname, code=True, *args, **kwargs):
        """Version of xonsh's get_cache_filename that gives the code Coconut compiles its own cache.

        xonsh caches compiled scripts (rc files, .xsh files, ...) until they change, so without this, a script
        that was run once without Coconut compiling it (e.g. before $COCONUT_XONSH_EXEC was set) would keep
        running without Coconut compiling it (and a script run with an older version of Coconut would keep
        running the code that version compiled)."""
        cachefname = self.orig_get_cache_filename(fname, code, *args, **kwargs)
        # scripts (code=False) are run in exec mode; code=True is used for single mode too, which is always compiled
        if self.loaded and (code or self.compiles_mode("exec")):
            cachefname += "." + self.cache_tag()
        return cachefname

    def patch_get_cache_filename(self):
        """Patch xonsh's get_cache_filename with new_get_cache_filename."""
        import sys
        try:
            from xonsh import codecache
        except ImportError:
            return
        orig_get_cache_filename = getattr(codecache, "get_cache_filename", None)
        if orig_get_cache_filename is None or getattr(orig_get_cache_filename, "__self__", None) is self:
            return
        self.orig_get_cache_filename = orig_get_cache_filename
        new_get_cache_filename = self.new_get_cache_filename
        codecache.get_cache_filename = new_get_cache_filename
        # modules that have already imported get_cache_filename have their own reference to it
        for mod_name in ("xonsh.imphooks", "xonsh.shells.base_shell", "xonsh.base_shell"):
            mod = sys.modules.get(mod_name)
            if getattr(mod, "get_cache_filename", None) is orig_get_cache_filename:
                mod.get_cache_filename = new_get_cache_filename

    def __call__(self, xsh, **kwargs):
        # hide imports to avoid circular dependencies
        from coconut.util import get_clock_time

        start_time = get_clock_time()

        if self.compiler is None:
            from coconut.compiler import Compiler
            self.compiler = Compiler(**coconut_kernel_kwargs)
            self.compiler.warm_up(enable_incremental_mode=interpreter_uses_incremental)

        if self.runner is None:
            from coconut.command.util import Runner
            self.runner = Runner(self.compiler)

        self.runner.update_vars(xsh.ctx)
        self.xsh = xsh

        execer = xsh.execer
        execer.compile = MethodType(self.new_compile, execer)

        main_parser = execer.parser
        main_parser.parse = MethodType(self.new_parse, main_parser)

        ctxtransformer = xsh.execer.ctxtransformer
        ctxtransformer.try_subproc_toks = MethodType(self.new_try_subproc_toks, ctxtransformer)
        ctxtransformer.ctxvisit = MethodType(self.new_ctxvisit, ctxtransformer)

        ctx_parser = ctxtransformer.parser
        ctx_parser.parse = MethodType(self.new_parse, ctx_parser)

        self.patch_get_cache_filename()

        self.timing_info.append(("load", get_clock_time() - start_time))
        self.loaded = True

        # (xonsh puts these in its context too, so they can't replace what's already there)
        return dict((var, xsh.ctx[var]) for var in self.runner.vars)

    def unload(self, xsh):
        if not self.loaded:
            # hide imports to avoid circular dependencies
            from coconut.terminal import logger
            logger.warn("attempting to unload Coconut xontrib but it was already unloaded")
        self.loaded = False


_load_xontrib_ = CoconutXontribLoader()

_unload_xontrib_ = _load_xontrib_.unload

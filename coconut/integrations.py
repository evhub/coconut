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

from types import MethodType

from coconut.constants import (
    reserved_prefix,
    coconut_kernel_kwargs,
    enabled_xonsh_modes,
    xonsh_exec_env_var,
    interpreter_uses_incremental,
)
from coconut.util import memoize_with_exceptions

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
            code = cell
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
        compiled_lines = compiled.splitlines()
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
                original_lines = tuple(inp.splitlines())
                remaining_ln_pieces = {}
                new_inp_lines = []
                last_ln = 1
                for compiled_line in compiled.splitlines():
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

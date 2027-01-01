#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Header utilities for the compiler.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

from coconut.root import *  # NOQA

import os.path

from coconut.root import (
    _coconut_partial as partial,
    _indent,
    _get_root_header,
)
from coconut.exceptions import CoconutInternalException
from coconut.terminal import internal_assert
from coconut.constants import (
    generated_file_comment,
    coconut_guide_comment,
    hash_prefix,
    tabideal,
    default_encoding,
    template_ext,
    justify_len,
    report_this_text,
    numpy_modules,
    external_packages,
    pandas_modules,
    jax_numpy_modules,
    xarray_modules,
    self_match_types,
    is_data_var,
    data_defaults_var,
    coconut_cache_dir,
    max_assert_msg_repr_len,
    update_op_funcs,
    code_exts,
    type_checked_builtins,
    op_func_protocols,
)
from coconut.util import (
    univ_open,
    get_target_info,
    assert_remove_prefix,
    memoize,
)
from coconut.compiler.util import (
    split_comment,
    get_vers_for_target,
    tuple_str_of,
)

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def minify_header(compiled):
    """Perform basic minification of the header.

    Fails on non-tabideal indentation, strings with #s, or multi-line strings.
    (So don't do those things in the header.)
    """
    compiled = compiled.strip()
    if compiled:
        out = []
        for line in compiled.splitlines():
            new_line, comment = split_comment(line)
            new_line = new_line.rstrip()
            if new_line:
                ind = 0
                while new_line.startswith(" "):
                    new_line = new_line[1:]
                    ind += 1
                internal_assert(ind % tabideal == 0, "invalid indentation in", line)
                new_line = " " * (ind // tabideal) + new_line
            comment = comment.strip()
            if comment:
                new_line += "#" + comment
            if new_line:
                out.append(new_line)
        compiled = "\n".join(out) + "\n"
    return compiled


template_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")


@memoize()
def get_template(template):
    """Read the given template file."""
    with univ_open(os.path.join(template_dir, template) + template_ext, "r") as template_file:
        return template_file.read()


def one_num_ver(target):
    """Return the first number of the target version, if it has one."""
    return target[:1]  # "2", "3", or ""


def section(name, newline_before=True):
    """Generate a section break."""
    line = "# " + name + ": "
    return (
        "\n" * int(newline_before)
        + line
        + "-" * (justify_len - len(line))
        + "\n\n"
    )


def prepare(code, indent=0, **kwargs):
    """Prepare a piece of code for the header."""
    return _indent(code, by=indent, strip=True, **kwargs)


def base_pycondition(
    target,
    ver,
    if_lt=None,
    if_ge=None,
    indent=None,
    newline=False,
    initial_newline=False,
    fallback="",
):
    """Produce code that depends on the Python version for the given target."""
    internal_assert(isinstance(ver, tuple), "invalid pycondition version")
    internal_assert(if_lt or if_ge, "either if_lt or if_ge must be specified")

    if if_lt:
        if_lt = if_lt.strip()
    if if_ge:
        if_ge = if_ge.strip()

    target_supported_vers = get_vers_for_target(target)

    if all(tar_ver < ver for tar_ver in target_supported_vers):
        if not if_lt:
            return fallback
        out = if_lt

    elif all(tar_ver >= ver for tar_ver in target_supported_vers):
        if not if_ge:
            return fallback
        out = if_ge

    else:
        if if_lt and if_ge:
            out = """if _coconut_sys.version_info < {ver}:
{lt_block}
else:
{ge_block}""".format(
                ver=repr(ver),
                lt_block=_indent(if_lt, by=1),
                ge_block=_indent(if_ge, by=1),
            )
        elif if_lt:
            out = """if _coconut_sys.version_info < {ver}:
{lt_block}""".format(
                ver=repr(ver),
                lt_block=_indent(if_lt, by=1),
            )
        else:
            out = """if _coconut_sys.version_info >= {ver}:
{ge_block}""".format(
                ver=repr(ver),
                ge_block=_indent(if_ge, by=1),
            )

    if indent is not None:
        out = _indent(out, by=indent)
    if initial_newline:
        out = "\n" + out
    if newline:
        out += "\n"
    return out


def def_in_exec(name, code, needs_vars={}, decorator=None):
    """Get code that runs code in an exec and extracts name."""
    return '''
_coconut_{name}_ns = {lbrace}"__name__": __name__, "_coconut": _coconut{needs_vars}{rbrace}
_coconut_exec({code}, _coconut_{name}_ns)
{name} = {open_decorator}_coconut_{name}_ns["{name}"]{close_decorator}
    '''.format(
        lbrace="{",
        rbrace="}",
        name=name,
        code=repr(code.strip()),
        needs_vars=(
            ", " + ", ".join(
                repr(var_in_def) + ": " + var_out_def
                for var_in_def, var_out_def in needs_vars.items()
            )
            if needs_vars else ""
        ),
        open_decorator=decorator + "(" if decorator is not None else "",
        close_decorator=")" if decorator is not None else "",
    )


def base_async_def(
    target,
    func_name,
    async_def,
    no_async_def,
    needs_vars={},
    decorator=None,
    **kwargs  # no comma; breaks on <=3.5
):
    """Build up a universal async function definition."""
    target_info = get_target_info(target)
    if target_info >= (3, 5):
        out = async_def
    else:
        out = base_pycondition(
            target,
            (3, 5),
            if_ge=def_in_exec(func_name, async_def, needs_vars=needs_vars, decorator=decorator),
            if_lt=no_async_def,
        )
    return prepare(out, **kwargs)


def make_py_str(str_contents, target, after_py_str_defined):
    """Get code that effectively wraps the given str in py_str."""
    return (
        repr(str_contents) if target.startswith("3")
        else "b" + repr(str_contents) if target.startswith("2")
        else "_coconut_py_str(" + repr(str_contents) + ")" if after_py_str_defined
        else "str(" + repr(str_contents) + ")"
    )


# -----------------------------------------------------------------------------------------------------------------------
# FORMAT DICTIONARY:
# -----------------------------------------------------------------------------------------------------------------------


class Comment(object):
    """When passed to str.format, allows {COMMENT.<>} to serve as a comment."""

    def __getattr__(self, attr):
        """Return an empty string for all comment attributes."""
        return ""


COMMENT = Comment()


# helpers for yield from and returning values in async generators below Python 3.16 (PEP 828)
async_gen_helpers = r'''class _coconut_async_yield_from:
    """Delegates from an async generator to an async iterable, for yield from in async generators (PEP 828)."""
    __slots__ = ("aiter", "result")
    def __init__(self, aiterable):
        self.aiter = _coconut_type(aiterable).__aiter__(aiterable)
        self.result = None
    def stopped(self, stop):
        self.result = _coconut.getattr(stop, "value", stop.args[0] if stop.args else None)
        return True, None
    async def send(self, value):
        try:
            if value is None:
                item = await _coconut_type(self.aiter).__anext__(self.aiter)
            else:
                item = await self.aiter.asend(value)
        except _coconut.StopAsyncIteration as stop:
            return self.stopped(stop)
        return False, item
    async def throw(self, err):
        if _coconut.isinstance(err, _coconut.GeneratorExit):
            aclose = _coconut.getattr(self.aiter, "aclose", None)
            if aclose is not None:
                await aclose()
            raise err
        athrow = _coconut.getattr(self.aiter, "athrow", None)
        if athrow is None:
            raise err
        try:
            item = await athrow(err)
        except _coconut.StopAsyncIteration as stop:
            return self.stopped(stop)
        return False, item
class _coconut_async_gen_return:
    """A value returned from an async generator, which async generators can't natively do below Python 3.16 (PEP 828)."""
    __slots__ = ("value",)
    def __init__(self, value):
        self.value = value
class _coconut_returning_async_gen_wrapper:
    """An async generator that can return a value (PEP 828)."""
    __slots__ = ("agen", "returned")
    def __init__(self, agen):
        self.agen = agen
        self.returned = None
    def __aiter__(self):
        return self
    async def resume(self, method, *args):
        try:
            item = await method(*args)
            while _coconut.isinstance(item, _coconut_async_gen_return):
                self.returned = item
                item = await self.agen.__anext__()
        except _coconut.StopAsyncIteration:
            returned, self.returned = self.returned, None
            if returned is None:
                raise
            stop = _coconut.StopAsyncIteration(returned.value)
            stop.value = returned.value
            raise stop from None
        return item
    def __anext__(self):
        return self.resume(self.agen.__anext__)
    def asend(self, value):
        return self.resume(self.agen.asend, value)
    def athrow(self, *args):
        return self.resume(self.agen.athrow, *args)
    def aclose(self):
        return self.agen.aclose()
    def __getattr__(self, name):
        return _coconut.getattr(self.agen, name)
def _coconut_returning_async_gen(async_gen_func):
    """Decorator that lets an async generator function return a value (PEP 828)."""
    @_coconut.functools.wraps(async_gen_func)
    def returning_async_gen_func(*args, **kwargs):
        return _coconut_returning_async_gen_wrapper(async_gen_func(*args, **kwargs))
    returning_async_gen_func._coconut_returns_async_gen_value = True
    return returning_async_gen_func'''


# how addpattern functions call patterns that are async or generator functions, which only match their arguments (and so only
#  raise their FunctionMatchError) once the coroutine, generator, or async generator that they return is first advanced;
#  these are split up by the Python version that their syntax needs: 3.3 for generators...
lazy_gen_pattern_helpers = r'''def _coconut_next_lazy_pattern(func, i, args, kwargs, kind):
    """Call the patterns after the ith until one matches, returning (i, lazy, result, args, kwargs), where lazy is whether result
    is the given kind of object that only matches its pattern when it's first advanced, and args and kwargs are what it was called with."""
    patterns = func.patterns
    last = _coconut.len(patterns) - 1
    while True:
        i += 1
        if i >= last:
            return i, False, patterns[last](*args, **kwargs), args, kwargs
        status, result = _coconut_try_pattern(func.FunctionMatchError, patterns[i], args, kwargs)
        if status:
            return i, status == 2 and _coconut_lazy_pattern_calls.get(_coconut_type(result)) is _coconut_lazy_pattern_calls[kind], result, args, kwargs
        args, kwargs = result.args_left(args, kwargs)
def _coconut_gen_pattern_call(func, i, gen, args, kwargs):
    """Call an addpattern function whose ith pattern returned the generator gen without having matched its arguments yet."""
    FunctionMatchError = func.FunctionMatchError
    while True:
        try:
            item = _coconut_pattern_first_step(FunctionMatchError, gen.send, None)
        except _coconut.StopIteration as stop:
            return stop.value
        except FunctionMatchError as err:
            args, kwargs = err.args_left(args, kwargs)
            i, lazy, gen, args, kwargs = _coconut_next_lazy_pattern(func, i, args, kwargs, "generator")
            if not lazy:
                return (yield from gen)
        else:
            break
    while True:
        try:
            sent = yield item
        except _coconut.GeneratorExit:
            gen.close()
            raise
        except _coconut.BaseException as err:
            try:
                item = gen.throw(err)
            except _coconut.StopIteration as stop:
                return stop.value
        else:
            if sent is None:
                return (yield from gen)
            try:
                item = gen.send(sent)
            except _coconut.StopIteration as stop:
                return stop.value
def _coconut_named_lazy_pattern_call(lazy_pattern_call):
    """Give what a lazy pattern call returns the name of the function that was called."""
    def named_lazy_pattern_call(func, *call_args):
        out = lazy_pattern_call(func, *call_args)
        try:
            if func.__name__ is not None:
                out.__name__ = func.__name__
            qualname = _coconut.getattr(func, "__qualname__", None)
            if qualname is not None:
                out.__qualname__ = qualname
        except (_coconut.AttributeError, _coconut.TypeError):
            pass
        return out
    return named_lazy_pattern_call
_coconut_lazy_pattern_calls[_coconut.types.GeneratorType] = _coconut_lazy_pattern_calls["generator"] = _coconut_named_lazy_pattern_call(_coconut_gen_pattern_call)'''

# ...and 3.6 for coroutines and async generators
lazy_async_pattern_helpers = r'''class _coconut_pattern_awaitable:
    """Awaits the coroutine (or the awaitable for an async generator's first item) that one of an addpattern function's patterns returned,
    giving (False, the FunctionMatchError) if the pattern's arguments don't match and (True, result) otherwise."""
    __slots__ = ("FunctionMatchError", "awaitable")
    def __init__(self, FunctionMatchError, awaitable):
        self.FunctionMatchError = FunctionMatchError
        self.awaitable = awaitable
    def __await__(self):
        awaitable = self.awaitable
        try:
            item = _coconut_pattern_first_step(self.FunctionMatchError, awaitable.send, None)
        except _coconut.StopIteration as stop:
            return True, stop.value
        except self.FunctionMatchError as err:
            return False, err
        while True:
            try:
                sent = yield item
            except _coconut.GeneratorExit:
                awaitable.close()
                raise
            except _coconut.BaseException as err:
                try:
                    item = awaitable.throw(err)
                except _coconut.StopIteration as stop:
                    return True, stop.value
            else:
                if sent is None:
                    return True, (yield from awaitable.__await__())
                try:
                    item = awaitable.send(sent)
                except _coconut.StopIteration as stop:
                    return True, stop.value
async def _coconut_coroutine_pattern_call(func, i, coro, args, kwargs):
    """Call an addpattern function whose ith pattern returned the coroutine coro without having matched its arguments yet."""
    while True:
        matched, result = await _coconut_pattern_awaitable(func.FunctionMatchError, coro)
        if matched:
            return result
        args, kwargs = result.args_left(args, kwargs)
        i, lazy, coro, args, kwargs = _coconut_next_lazy_pattern(func, i, args, kwargs, "coroutine")
        if not lazy:
            if _coconut.hasattr(coro, "__await__"):
                return await coro
            return coro
async def _coconut_async_gen_pattern_call(func, i, agen, args, kwargs, returning):
    """Call an addpattern function whose ith pattern returned the async generator agen without having matched its arguments yet,
    where returning is whether to yield a _coconut_async_gen_return of what the async generator returns (PEP 828)."""
    # (and item, which type checkers would otherwise see as possibly unbound below, though done is True when nothing sets it)
    delegator = result = item = None
    while True:
        try:
            matched, item = await _coconut_pattern_awaitable(func.FunctionMatchError, agen.asend(None))
        except _coconut.StopAsyncIteration as stop:
            done, result = True, _coconut.getattr(stop, "value", None)
            break
        if matched:
            delegator = _coconut_async_yield_from(agen)
            done = False
            break
        args, kwargs = item.args_left(args, kwargs)
        i, lazy, agen, args, kwargs = _coconut_next_lazy_pattern(func, i, args, kwargs, "async_generator")
        if not lazy:
            delegator = _coconut_async_yield_from(agen)
            done, item = await delegator.send(None)
            break
    while not done:
        try:
            sent = yield item
        except _coconut.BaseException as err:
            done, item = await delegator.throw(err)
        else:
            done, item = await delegator.send(sent)
    if delegator is not None:
        result = delegator.result
    if returning and result is not None:
        yield _coconut_async_gen_return(result)
_coconut_named_async_gen_pattern_call = _coconut_named_lazy_pattern_call(_coconut_async_gen_pattern_call)
def _coconut_returning_async_gen_pattern_call(func, i, agen, args, kwargs):
    """_coconut_async_gen_pattern_call, as an async generator that returns a value (PEP 828) if any of the patterns' async generators might."""
    returning = func.__dict__.get("_coconut_returns_async_gen_value")
    if returning is None:
        # (native async generators, which nothing marks, can return values as of Python 3.16)
        returning = func._coconut_returns_async_gen_value = _coconut_sys.version_info >= (3, 16) or _coconut.any(_coconut.getattr(pattern, "_coconut_returns_async_gen_value", False) for pattern in func.patterns)
    out = _coconut_named_async_gen_pattern_call(func, i, agen, args, kwargs, returning)
    return _coconut_returning_async_gen_wrapper(out) if returning else out
_coconut_lazy_pattern_calls[_coconut.types.CoroutineType] = _coconut_lazy_pattern_calls["coroutine"] = _coconut_named_lazy_pattern_call(_coconut_coroutine_pattern_call)
_coconut_lazy_pattern_calls[_coconut.types.AsyncGeneratorType] = _coconut_lazy_pattern_calls[_coconut_returning_async_gen_wrapper] = _coconut_lazy_pattern_calls["async_generator"] = _coconut_returning_async_gen_pattern_call'''

# (the same as lazy_gen_pattern_helpers, for Pythons below 3.3, where generators can't return values or yield from)
old_lazy_gen_pattern_helpers = r'''def _coconut_gen_pattern_call(func, i, gen, args, kwargs):
    """Call an addpattern function whose ith pattern returned the generator gen without having matched its arguments yet."""
    # (below 3.3, a StopIteration that a generator doesn't catch just ends the generator and is passed on as it is, which is also how
    #  generators return values there, by its arguments or, for trollius coroutines, by raising a subclass, so none are caught here)
    FunctionMatchError = func.FunctionMatchError
    patterns = func.patterns
    last = _coconut.len(patterns) - 1
    while True:
        try:
            item = _coconut_pattern_first_step(FunctionMatchError, gen.send, None)
        except FunctionMatchError as err:
            status, gen = 0, err
            while not status:
                args, kwargs = gen.args_left(args, kwargs)
                i += 1
                if i >= last:
                    status, gen = 1, patterns[last](*args, **kwargs)
                else:
                    status, gen = _coconut_try_pattern(FunctionMatchError, patterns[i], args, kwargs)
            if status == 2 and _coconut.isinstance(gen, _coconut.types.GeneratorType):
                continue
            started = False
        else:
            started = True
        break
    if not started:
        if not _coconut.isinstance(gen, _coconut.types.GeneratorType):
            for item in gen:
                yield item
            return
        item = _coconut.next(gen)
    while True:
        try:
            sent = yield item
        except _coconut.GeneratorExit:
            gen.close()
            raise
        except _coconut.BaseException:
            item = gen.throw(*_coconut_sys.exc_info())
        else:
            item = gen.send(sent)
_coconut_lazy_pattern_calls[_coconut.types.GeneratorType] = _coconut_gen_pattern_call'''

returning_gen_helper = r'''def _coconut_returning_gen(gen_func):
    """Decorator that lets a generator function compiled for a target below Python 3.3, which returns a value
    by raising _coconut_gen_return, return it on Python 3.7+, where raising StopIteration in a generator is an
    error (PEP 479)."""
    @_coconut.functools.wraps(gen_func)
    def returning_gen_func(*args, **kwargs):
        try:
            return (yield from gen_func(*args, **kwargs))
        except _coconut.RuntimeError as err:
            stop = err.__cause__
            if _coconut.isinstance(stop, _coconut_gen_return):
                return stop.value
            raise
    return returning_gen_func'''

# async functions compiled for targets below Python 3.5 are generator functions decorated with
#  _coconut.asyncio_coroutine, which await with yield from (targets 3.3 and 3.4) or yield _coconut.asyncio_From(...)
#  (earlier targets) and return values by raising _coconut.asyncio_Return (targets below 3.4); before Python 3.5,
#  those come from asyncio or trollius, while on Python 3.5+, these turn such functions into native coroutine functions
asyncio_coroutine_helpers = r'''class asyncio_From(object):
    """What a coroutine compiled for a target below Python 3.3 yields to await something."""
    __slots__ = ("awaitable",)
    def __init__(self, awaitable):
        self.awaitable = awaitable
class asyncio_Return(StopIteration):
    """Raised to return a value from a coroutine compiled for a target below Python 3.4."""
@types.coroutine
def _coconut_yield_to_loop(value):
    return (yield value)
def asyncio_coroutine(gen_func):
    """Decorator that turns an async function compiled for a target below Python 3.5 into a native coroutine function."""
    gen_func = types.coroutine(gen_func)
    @functools.wraps(gen_func)
    async def coroutine_func(*args, **kwargs):
        gen = gen_func(*args, **kwargs)
        resume, arg = gen.send, None
        while True:
            try:
                yielded = resume(arg)
            except StopIteration as stop:
                return stop.value
            except RuntimeError as err:
                if isinstance(err.__cause__, asyncio_Return):
                    return err.__cause__.value
                raise
            try:
                if isinstance(yielded, asyncio_From):
                    arg = await yielded.awaitable
                else:
                    arg = await _coconut_yield_to_loop(yielded)
            except BaseException as err:
                resume, arg = gen.throw, err
            else:
                resume = gen.send
    return coroutine_func'''


@memoize(64)
def process_header_args(which, target, no_tco, strict, no_wrap):
    """Create the dictionary passed to str.format in the header.

    Since this takes longer than everything else about compiling an empty file, it's only done once for the same arguments
    (so what it returns mustn't be modified)."""
    target_info = get_target_info(target)
    pycondition = partial(base_pycondition, target)
    async_def = partial(base_async_def, target)
    has_except_star = target_info < (3, 11) and not target.startswith("2")

    format_dict = dict(
        COMMENT=COMMENT,
        empty_dict="{}" if target_info >= (3, 7) else "_coconut.dict()",
        empty_py_dict="{}" if target_info >= (3, 7) else "_coconut_py_dict()",
        lbrace="{",
        rbrace="}",
        is_data_var=is_data_var,
        data_defaults_var=data_defaults_var,
        target_major=one_num_ver(target),
        default_encoding=default_encoding,
        typing_line="# type: ignore\n" if which == "__coconut__" else "",
        _coconut_="_coconut_" if which != "__coconut__" else "",  # only for aliases defined at the end of the header
        VERSION_STR=VERSION_STR,
        generated_comments=generated_file_comment + coconut_guide_comment if which != "__coconut__" else "",
        module_docstring='"""Built-in Coconut utilities."""\n\n' if which == "__coconut__" else "",
        __coconut__=make_py_str("__coconut__", target, after_py_str_defined=False),
        _coconut_cached__coconut__=make_py_str("_coconut_cached__coconut__", target, after_py_str_defined=False),
        coconut_cache_dir=make_py_str(coconut_cache_dir, target, after_py_str_defined=False),
        py_str_typing=make_py_str("typing", target, after_py_str_defined=True),
        py_str_numpy_array=make_py_str("_coconut_numpy_array", target, after_py_str_defined=True),
        py_str_MatchError=make_py_str("MatchError", target, after_py_str_defined=True),
        object="" if target.startswith("3") else "(object)",
        comma_object="" if target.startswith("3") else ", object",
        comma_slash=", /" if target_info >= (3, 8) else "",
        report_this_text=report_this_text,
        max_assert_msg_repr_len=max_assert_msg_repr_len,
        from_None=" from None" if target.startswith("3") else "",
        cpu_count="_coconut_os.process_cpu_count()" if target_info >= (3, 13) else "_coconut.multiprocessing.cpu_count()",
        numpy_modules=tuple_str_of(numpy_modules, add_quotes=True),
        xarray_modules=tuple_str_of(xarray_modules, add_quotes=True),
        pandas_modules=tuple_str_of(pandas_modules, add_quotes=True),
        jax_numpy_modules=tuple_str_of(jax_numpy_modules, add_quotes=True),
        external_packages="{" + ", ".join(
            repr(module) + ": (" + repr(package) + ", " + repr(needed_by) + ", " + repr(available_vers) + ", " + repr(unneeded_ver) + ")"
            for module, (package, needed_by, available_vers, unneeded_ver) in sorted(external_packages.items())
        ) + "}",
        coconut_source_exts=tuple_str_of(code_exts, add_quotes=True),
        self_match_types=tuple_str_of(self_match_types),
        update_op_funcs="{" + ", ".join(
            '"' + op + '": ' + func for op, func in sorted(update_op_funcs.items())
        ) + "}",
        lstatic="staticmethod(" if not target.startswith("3") else "",
        rstatic=")" if not target.startswith("3") else "",
        all_keys="func_kwargs.keys() | kwargs.keys()" if target_info >= (3,) else "_coconut.set(func_kwargs.keys()) | _coconut.set(kwargs.keys())",

        set_super="super = " + (
            "py_super" if target.startswith("3")
            else "_coconut_super" if target.startswith("2")
            else "py_super if _coconut_sys.version_info >= (3,) else _coconut_super"
        ),
        import_pickle=pycondition(
            (3,),
            if_lt=r'''
import cPickle as pickle
            ''',
            if_ge=r'''
import pickle
            ''',
            indent=2,
        ),
        lazy_module_import=pycondition(
            (2, 7),
            if_lt='''
__import__(mod_name)
return _coconut_sys.modules[mod_name]
            ''',
            if_ge='''
import importlib
return importlib.import_module(mod_name)
            ''',
            indent=2,
        ),
        import_OrderedDict=prepare(
            r'''
OrderedDict = collections.OrderedDict if _coconut_sys.version_info >= (2, 7) else dict
            ''' if not target
            else "OrderedDict = collections.OrderedDict" if target_info >= (2, 7)
            else "OrderedDict = dict",
            indent=1,
        ),
        import_collections_abc=pycondition(
            (3, 3),
            if_lt=r'''
abc = collections
            ''',
            if_ge=r'''
import collections.abc as abc
            ''',
            indent=1,
        ),
        import_user_types=pycondition(
            (3,),
            if_lt=r'''
from UserDict import IterableUserDict as UserDict
from UserList import UserList
            ''',
            if_ge=r'''
UserDict, UserList = collections.UserDict, collections.UserList
            ''',
            indent=1,
        ),
        set_mappings_from_dicts=pycondition(
            (3, 3),
            if_lt=r'''
mappings_from_dicts = collections.Counter,
            ''',
            if_ge=r'''
mappings_from_dicts = collections.Counter, collections.ChainMap, types.MappingProxyType
            ''',
            indent=1,
        ),
        set_zip_longest=prepare(
            r'''
zip_longest = itertools.zip_longest if _coconut_sys.version_info >= (3,) else itertools.izip_longest
            ''' if not target
            else "zip_longest = itertools.zip_longest" if target_info >= (3,)
            else "zip_longest = itertools.izip_longest",
            indent=1,
        ),
        zip_iter=prepare(
            r'''
if not self.strict:
    return _coconut.zip(*self.iters)
if _coconut_sys.version_info >= (3, 10):
    return _coconut.zip(*self.iters, strict=True)
return _coconut_strict_zip_iter(self.iters)
            '''
            if not target else
            r'''
return _coconut.zip(*self.iters, strict=self.strict) if self.strict else _coconut.zip(*self.iters)
            '''
            if target_info >= (3, 10) else
            r'''
if not self.strict:
    return _coconut.zip(*self.iters)
return _coconut_strict_zip_iter(self.iters)
            ''',
            indent=2,
        ),
        # disabled mocks must have different docstrings so the
        #  interpreter can tell them apart from the real thing
        def_aliases=prepare(
            r'''
def prepattern(base_func, **kwargs):
    """DEPRECATED: use addpattern instead."""
    def pattern_prepender(func):
        return _coconut_addpattern(func, base_func, **kwargs)
    return pattern_prepender
def datamaker(data_type):
    """DEPRECATED: use makedata instead."""
    return _coconut_partial(_coconut_makedata, data_type)
of, parallel_map, concurrent_map, recursive_iterator = call, process_map, thread_map, recursive_generator
            '''
            if not strict else
            r'''
def prepattern(*args, **kwargs):
    """Deprecated Coconut built-in 'prepattern' disabled by --strict compilation; use 'addpattern' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'prepattern' disabled by --strict compilation; use 'addpattern' instead")
def datamaker(*args, **kwargs):
    """Deprecated Coconut built-in 'datamaker' disabled by --strict compilation; use 'makedata' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'datamaker' disabled by --strict compilation; use 'makedata' instead")
def of(*args, **kwargs):
    """Deprecated Coconut built-in 'of' disabled by --strict compilation; use 'call' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'of' disabled by --strict compilation; use 'call' instead")
def parallel_map(*args, **kwargs):
    """Deprecated Coconut built-in 'parallel_map' disabled by --strict compilation; use 'process_map' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'parallel_map' disabled by --strict compilation; use 'process_map' instead")
def concurrent_map(*args, **kwargs):
    """Deprecated Coconut built-in 'concurrent_map' disabled by --strict compilation; use 'thread_map' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'concurrent_map' disabled by --strict compilation; use 'thread_map' instead")
def recursive_iterator(*args, **kwargs):
    """Deprecated Coconut built-in 'recursive_iterator' disabled by --strict compilation; use 'recursive_generator' instead."""
    raise _coconut.NameError("deprecated Coconut built-in 'recursive_iterator' disabled by --strict compilation; use 'recursive_generator' instead")
            '''
        ),
        return_method_of_self=pycondition(
            (3,),
            if_lt=r'''
return _coconut.types.MethodType(self, obj, objtype)
            ''',
            if_ge=r'''
return _coconut.types.MethodType(self, obj)
            ''',
            indent=2,
        ),
        return_method_of_self_func=pycondition(
            (3,),
            if_lt=r'''
return _coconut.types.MethodType(self.func, obj, objtype)
            ''',
            if_ge=r'''
return _coconut.types.MethodType(self.func, obj)
            ''',
            indent=2,
        ),
        def_call_set_names=(
            # (a class's decorators, which get called first, might have turned it into something that isn't a class)
            r'''def _coconut_call_set_names(cls):
    if _coconut.hasattr(cls, "__bases__"):
        for k, v in _coconut.vars(cls).items():
            set_name = _coconut.getattr(v, "__set_name__", None)
            if set_name is not None:
                set_name(cls, k)
        _coconut_add_py2_names(cls)'''
            if target.startswith("2") else
            r'''def _coconut_call_set_names(cls): pass'''
            if target_info >= (3, 6) else
            r'''def _coconut_call_set_names(cls):
    if _coconut_sys.version_info < (3, 6) and _coconut.hasattr(cls, "__bases__"):
        for k, v in _coconut.vars(cls).items():
            set_name = _coconut.getattr(v, "__set_name__", None)
            if set_name is not None:
                set_name(cls, k)''' + (
                r'''
        if _coconut_sys.version_info < (3,):
            _coconut_add_py2_names(cls)'''
                if not target else ""
            )
        ),
        def_add_py2_names=(
            r'''def _coconut_add_py2_names(cls):
    """Give a class that defines __next__ or __bool__ what Python 2 calls them too."""
    defined = _coconut.vars(cls)
    if "__next__" in defined and "next" not in defined:
        cls.next = defined["__next__"]
        # (which Python 2's Iterator has as an abstract method)
        abstract_methods = _coconut.getattr(cls, "__abstractmethods__", ())
        if "next" in abstract_methods and not _coconut.getattr(cls.next, "__isabstractmethod__", False):
            cls.__abstractmethods__ = _coconut.frozenset(name for name in abstract_methods if name != "next")
    if "__bool__" in defined and "__nonzero__" not in defined:
        cls.__nonzero__ = _coconut.vars(_coconut.object)["__nonzero__"]
'''
            if target.startswith("2") or not target else ""
        ),
        def_returning_gen=(
            r'''class _coconut_gen_return(_coconut.StopIteration):
    """Raised to return a value from a generator compiled for a target below Python 3.3, which doesn't support returning values from generators."""
''' + (
                returning_gen_helper + "\n"
                if target_info >= (3, 7) else
                # files compiled for different targets can share a __coconut__.py, so this always has to be
                #  defined (and it can't use any syntax that the target doesn't support)
                r'''if _coconut_sys.version_info >= (3, 7):
    _coconut_returning_gen_ns = {"_coconut": _coconut, "_coconut_gen_return": _coconut_gen_return}
    _coconut_exec(''' + repr(returning_gen_helper) + r''', _coconut_returning_gen_ns)
    _coconut_returning_gen = _coconut_returning_gen_ns["_coconut_returning_gen"]
else:
    def _coconut_returning_gen(gen_func):
        return gen_func
'''
            )
        ),
        def_async_gen_helpers=(
            async_gen_helpers + "\n"
            if target_info >= (3, 6) else
            # files compiled for different targets can share a __coconut__.py, so these always have to be defined
            #  on Pythons that support them (and they can't use any syntax that the target doesn't support)
            r'''if _coconut_sys.version_info >= (3, 6):
    _coconut_async_gen_ns = {"_coconut": _coconut, "_coconut_type": _coconut_type}
    _coconut_exec(''' + repr(async_gen_helpers) + r''', _coconut_async_gen_ns)
    _coconut_async_yield_from, _coconut_async_gen_return, _coconut_returning_async_gen = _coconut_async_gen_ns["_coconut_async_yield_from"], _coconut_async_gen_ns["_coconut_async_gen_return"], _coconut_async_gen_ns["_coconut_returning_async_gen"]
'''
        ),
        def_lazy_pattern_helpers=(
            lazy_gen_pattern_helpers + "\n" + lazy_async_pattern_helpers + "\n"
            if target_info >= (3, 6) else
            # (as above, these can't use any syntax that the target doesn't support)
            lazy_gen_pattern_helpers + r'''
if _coconut_sys.version_info >= (3, 6):
    _coconut_exec(''' + repr(lazy_async_pattern_helpers) + r''', {"_coconut": _coconut, "_coconut_type": _coconut_type, "_coconut_lazy_pattern_calls": _coconut_lazy_pattern_calls, "_coconut_pattern_first_step": _coconut_pattern_first_step, "_coconut_next_lazy_pattern": _coconut_next_lazy_pattern, "_coconut_named_lazy_pattern_call": _coconut_named_lazy_pattern_call, "_coconut_async_yield_from": _coconut_async_yield_from, "_coconut_returning_async_gen_wrapper": _coconut_async_gen_ns["_coconut_returning_async_gen_wrapper"], "_coconut_async_gen_return": _coconut_async_gen_return, "_coconut_sys": _coconut_sys})
'''
            if target_info >= (3, 3) else
            r'''if _coconut_sys.version_info >= (3, 3):
    _coconut_lazy_pattern_ns = {"_coconut": _coconut, "_coconut_type": _coconut_type, "_coconut_lazy_pattern_calls": _coconut_lazy_pattern_calls, "_coconut_pattern_first_step": _coconut_pattern_first_step, "_coconut_try_pattern": _coconut_try_pattern}
    _coconut_exec(''' + repr(lazy_gen_pattern_helpers) + r''', _coconut_lazy_pattern_ns)
    if _coconut_sys.version_info >= (3, 6):
        _coconut_lazy_pattern_ns["_coconut_async_yield_from"] = _coconut_async_yield_from
        _coconut_lazy_pattern_ns["_coconut_returning_async_gen_wrapper"] = _coconut_async_gen_ns["_coconut_returning_async_gen_wrapper"]
        _coconut_lazy_pattern_ns["_coconut_async_gen_return"] = _coconut_async_gen_return
        _coconut_lazy_pattern_ns["_coconut_sys"] = _coconut_sys
        _coconut_exec(''' + repr(lazy_async_pattern_helpers) + r''', _coconut_lazy_pattern_ns)
else:
''' + _indent(old_lazy_gen_pattern_helpers, by=1) + "\n"
        ),
        set_qualname_none=pycondition(
            (3, 7),
            if_ge=r'''
self.__qualname__ = None
            ''',
            indent=2,
        ),
        set_qualname_func=pycondition(
            (3, 7),
            if_ge=r'''
self.__qualname__ = _coconut.getattr(func, "__qualname__", self.__qualname__)
            ''',
            indent=2,
        ),
        namedtuple_of_implementation=pycondition(
            (3, 6),
            if_ge=r'''
return _coconut_mk_anon_namedtuple(kwargs.keys(), of_kwargs=kwargs)
            ''',
            if_lt=r'''
raise _coconut.RuntimeError("_namedtuple_of is not available on Python < 3.6 (use anonymous namedtuple literals instead)")
            ''',
            indent=1,
        ),
        set_NT_match_args=pycondition(
            (3, 10),
            if_lt=r'''
NT.__match_args__ = _coconut.property(lambda self: self._fields)
            ''',
            indent=1,
            newline=True,
        ),
        import_copyreg=pycondition(
            (3,),
            if_lt="import copy_reg as copyreg",
            if_ge="import copyreg",
            indent=1,
        ),
        py2_next=pycondition(
            (3,),
            if_lt="next = __next__",
            indent=1,
            newline=True,
        ),
        def_coconut_matmul=pycondition(
            (3, 5),
            if_ge=r'''_coconut_matmul = _coconut.operator.matmul''',
            if_lt=r'''
def _coconut_matmul(a, b, **kwargs):
    """Matrix multiplication operator (@). Implements operator.matmul on any Python version."""
    in_place = kwargs.pop("in_place", False)
    if kwargs:
        raise _coconut.TypeError("_coconut_matmul() got unexpected keyword arguments " + _coconut.repr(kwargs))
    if in_place and _coconut.hasattr(a, "__imatmul__"):
        try:
            result = a.__imatmul__(b)
        except _coconut.NotImplementedError:
            pass
        else:
            if result is not _coconut.NotImplemented:
                return result
    if _coconut.hasattr(a, "__matmul__"):
        try:
            result = a.__matmul__(b)
        except _coconut.NotImplementedError:
            pass
        else:
            if result is not _coconut.NotImplemented:
                return result
    if _coconut.hasattr(b, "__rmatmul__"):
        try:
            result = b.__rmatmul__(a)
        except _coconut.NotImplementedError:
            pass
        else:
            if result is not _coconut.NotImplemented:
                return result
    if "numpy" in (_coconut_get_base_module(a), _coconut_get_base_module(b)):
        from numpy import matmul
        return matmul(a, b)
    raise _coconut.TypeError("unsupported operand type(s) for @: " + _coconut.repr(_coconut_type(a)) + " and " + _coconut.repr(_coconut_type(b)))
            ''',
        ),
        raise_exc_from_exc="raise exc from from_exc" if target.startswith("3") else "raise _coconut.with_cause(exc, from_exc)",
        # (what raise exc from cause compiles to for targets that include Python 2; see Compiler.complex_raise_stmt_handle)
        def_with_cause="" if target.startswith("3") else prepare(
            '''
@staticmethod
def with_cause(exc, cause):
    """Get the exception that raise exc from cause raises."""
    if _coconut.isinstance(exc, _coconut_type):
        exc = exc()
    if _coconut.isinstance(cause, _coconut_type):
        cause = cause()
    if cause is not None and not _coconut.isinstance(cause, _coconut.BaseException):
        raise _coconut.TypeError("exception causes must derive from BaseException")
    if _coconut.isinstance(exc, _coconut.BaseException):
        exc.__cause__ = cause
    return exc
            ''',
            indent=1,
            newline=True,
        ),
        # (what a @= b compiles to below 3.5; see Compiler.augassign_stmt_handle)
        def_imatmul="" if target_info >= (3, 5) else pycondition(
            (3, 5),
            if_ge="imatmul = operator.imatmul",
            if_lt='''
@staticmethod
def imatmul(a, b):
    return _coconut_matmul(a, b, in_place=True)
            ''',
            indent=1,
            newline=True,
        ),
        # (a _coconut_type_union of one thing is what _coconut_unionable was given, rather than a union, so its own operator goes first)
        def_unionable=pycondition(
            (3, 10),
            if_lt=r'''
class _coconut_type_union(_coconut.tuple):
    """What '|' between types gives in the second argument of isinstance or issubclass, which can be a tuple of types but not a union below Python 3.10."""
    __slots__ = ()
    def __or__(self, other):
        if _coconut.len(self) == 1:
            for left, op, right in ((self[0], "__or__", other), (other, "__ror__", self[0])):
                method = _coconut.getattr(_coconut_type(left), op, None)
                result = _coconut.NotImplemented if method is None else method(left, right)
                if result is not _coconut.NotImplemented:
                    return _coconut_unionable(result)
        other = _coconut_unionable(other)
        if not _coconut.isinstance(other, _coconut_type_union):
            return _coconut.NotImplemented
        return _coconut_type_union([_coconut_type(None) if cls is None else cls for cls in self + other])
def _coconut_unionable(obj):
    """Give the first operand of a '|' in the second argument of isinstance or issubclass a '|' operator if it's one of the things that only have one from Python 3.10 on."""
    if _coconut.isinstance(obj, _coconut_type_union):
        return obj
    if _coconut.getattr(obj, "__origin__", None) is _coconut.getattr(_coconut.typing, "Union", _coconut_type_union):
        return _coconut_type_union(obj.__args__)
    if obj is None or _coconut.isinstance(obj, (_coconut_type, _coconut.getattr(_coconut.types, "ClassType", _coconut_type))) or _coconut_type(obj).__module__ in ("typing", "typing_extensions") or _coconut_is_type_alias(obj):
        return _coconut_type_union((obj,))
    return obj
            ''',
            if_ge='''
def _coconut_unionable(obj):
    """Everything with a '|' operator has it on Python 3.10+."""
    return obj
            ''',
            newline=True,
        ),
        def_py2_multiset_methods=pycondition(
            (3,),
            if_lt='''
def __bool__(self):
    return _coconut.bool(_coconut.len(self))
keys = _coconut.collections.Counter.viewkeys
values = _coconut.collections.Counter.viewvalues
items = _coconut.collections.Counter.viewitems
            ''',
            indent=1,
            newline=True,
        ),
        # (below Python 3.7, the views of Coconut's dict have different types than those of Python's, which on Python 2 only has them
        #  as viewkeys, viewvalues, and viewitems)
        def_dict_view_types=pycondition(
            (3, 7),
            if_lt=r'''
_coconut_dict_view_types = _coconut.tuple(_coconut.getattr(d, name)().__class__ for d in ({}, _coconut.dict()) for name in ("keys", "values", "items", "viewkeys", "viewvalues", "viewitems") if _coconut.hasattr(d, name))
            ''',
            if_ge=r'''
_coconut_dict_view_types = ({}.keys().__class__, {}.values().__class__, {}.items().__class__)
            ''',
        ),
        def_async_compose_call=async_def(
            "__call__",
            async_def=r'''
async def __call__(self, *args, **kwargs):
    arg = await self._coconut_func(*args, **kwargs)
    for f, await_f in self._coconut_func_infos:
        arg = f(arg)
        if await_f:
            arg = await arg
    return arg
            ''',
            no_async_def=pycondition(
                (3, 4),
                if_ge=def_in_exec(
                    "__call__",
                    r'''
def __call__(self, *args, **kwargs):
    arg = yield from self._coconut_func(*args, **kwargs)
    for f, await_f in self._coconut_func_infos:
        arg = f(arg)
        if await_f:
            arg = yield from arg
    raise _coconut.StopIteration(arg)
                    ''',
                    decorator="_coconut.asyncio.coroutine",
                ),
                # (this only applies the decorator once it's called, since it's trollius's, which not every program needs)
                if_lt='''
def __call__(self, *args, **kwargs):
    @_coconut.asyncio.coroutine
    def call_async():
        arg = yield _coconut.asyncio.From(self._coconut_func(*args, **kwargs))
        for f, await_f in self._coconut_func_infos:
            arg = f(arg)
            if await_f:
                arg = yield _coconut.asyncio.From(arg)
        raise _coconut.asyncio_Return(arg)
    return call_async()
                    ''',
            ),
            indent=1
        ),

        # used in the second round
        tco_comma="_coconut_tail_call_of, _coconut_tco, " if not no_tco else "",
        call_set_names_comma="_coconut_call_set_names, " if target_info < (3, 6) else "",
        async_gen_comma="_coconut_async_yield_from, _coconut_async_gen_return, _coconut_returning_async_gen, " if target_info >= (3, 6) else "",
        handle_cls_args_comma="_coconut_handle_cls_stargs, " if not target.startswith("3") else "",
        def_params_comma="_coconut_def_params, " if target_info < (3, 8) else "",
        except_star_comma="_coconut_except_star, " if has_except_star else "",
        unpack_comma="_coconut_unpack, " if not target.startswith("3") else "",
        unionable_comma="_coconut_unionable, " if target_info < (3, 10) else "",
        yield_from_comma="_coconut_yield_from, " if target_info < (3, 3) else "",
        async_def_anext=async_def(
            "__anext__",
            async_def=r'''
async def __anext__(self):
    return self.func(await self.aiter.__anext__())
            ''',
            no_async_def=def_in_exec(
                "__anext__",
                r'''
def __anext__(self):
    result = yield from self.aiter.__anext__()
    return self.func(result)
                ''',
                decorator="_coconut.asyncio.coroutine",
            ),
            indent=1,
        ),
        async_def_aclose=async_def(
            "aclose",
            async_def=r'''
async def aclose(self):
    if _coconut.hasattr(self.aiter, "aclose"):
        await self.aiter.aclose()
            ''',
            no_async_def=def_in_exec(
                "aclose",
                r'''
def aclose(self):
    if _coconut.hasattr(self.aiter, "aclose"):
        yield from self.aiter.aclose()
                ''',
                decorator="_coconut.asyncio.coroutine",
            ),
            indent=1,
        ),
    )

    # second round for format dict elements that use the format dict
    #  (extra_format_dict is to keep indentation levels matching)
    extra_format_dict = dict(
        # when anything is added to this list it must also be added to *both* __coconut__ stub files
        #  (other than op_protocols, which only the files that use them import)
        underscore_imports="{tco_comma}{call_set_names_comma}{async_gen_comma}{handle_cls_args_comma}{unpack_comma}{yield_from_comma}{def_params_comma}{unionable_comma}{except_star_comma}_namedtuple_of, _coconut, _coconut_Expected, _coconut_MatchError, _coconut_iter, _coconut_iter_getitem, _coconut_base_compose, _coconut_forward_compose, _coconut_back_compose, _coconut_forward_star_compose, _coconut_back_star_compose, _coconut_forward_dubstar_compose, _coconut_back_dubstar_compose, _coconut_pipe, _coconut_star_pipe, _coconut_dubstar_pipe, _coconut_back_pipe, _coconut_back_star_pipe, _coconut_back_dubstar_pipe, _coconut_none_pipe, _coconut_none_star_pipe, _coconut_none_dubstar_pipe, _coconut_bool_and, _coconut_bool_or, _coconut_none_coalesce, _coconut_minus, _coconut_map, _coconut_partial, _coconut_lambda_partial, _coconut_builtin_partial, _coconut_left_section, _coconut_complex_partial, _coconut_get_function_match_error, _coconut_pattern_calls, _coconut_base_pattern_func, _coconut_addpattern, _coconut_sentinel, _coconut_assert, _coconut_raise, _coconut_mark_as_match, _coconut_mark_new_as_match, _coconut_match_params, _coconut_new_match_params, _coconut_gen_return, _coconut_returning_gen, _coconut_lazy_list, _coconut_isinstance, _coconut_checkable, _coconut_matched_class, _coconut_self_match_types, _coconut_self_match, _coconut_iterable_types, _coconut_match_take, _coconut_match_rest, _coconut_match_iterators, _coconut_pattern_iterators, _coconut_caught, _coconut_except_if, _coconut_is_data_type, _coconut_match_fields, _coconut_match_data_fields, _coconut_matched_fields, _coconut_tuple_getitem, _coconut_tuple_len, _coconut_fields_eq, _coconut_fields_hash, _coconut_all_fields, _coconut_dict_merge, _coconut_exec, _coconut_comma_op, _coconut_chain_op, _coconut_data_reduce, _coconut_arr_concat_op, _coconut_mk_anon_namedtuple, _coconut_mk_dict, _coconut_matmul, _coconut_py_str, _coconut_flatten, _coconut_chain, _coconut_multiset, _coconut_frozendict, _coconut_back_none_pipe, _coconut_back_none_star_pipe, _coconut_back_none_dubstar_pipe, _coconut_forward_none_compose, _coconut_back_none_compose, _coconut_forward_none_star_compose, _coconut_back_none_star_compose, _coconut_forward_none_dubstar_compose, _coconut_back_none_dubstar_compose, _coconut_call_or_coefficient, _coconut_in, _coconut_not_in, _coconut_attritemgetter, _coconut_if_op, _coconut_CoconutWarning, _coconut_lazy_module, _coconut_lazy_get, _coconut_type, _coconut_assert_msg, _coconut_eager_thunk, _coconut_update, _coconut_updater, _coconut_update_target, _coconut_match_signature, _coconut_implicit_lambda, _coconut_lazy_annotate_def, _coconut_lazy_annotated, _coconut_lazy_annotated_method, _coconut_lazy_annotated_in, _coconut_lazy_annotate_namespace, _coconut_type_alias, _coconut_star_import, _coconut_header_vars".format(**format_dict),
        # (these go in the function in the header that makes _coconut.typing)
        import_typing=pycondition(
            (3, 5),
            if_ge='''
import typing as real_typing
for name in _coconut.dir(real_typing):
    if not _coconut.hasattr(typing, name):
        _coconut.setattr(typing, name, _coconut.getattr(real_typing, name))
            ''',
            if_lt='''
if not _coconut.hasattr(typing, "TYPE_CHECKING"):
    typing.TYPE_CHECKING = False
if not _coconut.hasattr(typing, "Any"):
    typing.Any = _coconut.Ellipsis
if not _coconut.hasattr(typing, "cast"):
    def cast(t, x):
        """typing.cast[T](t: Type[T], x: Any) -> T = x"""
        return x
    typing.cast = cast
if not _coconut.hasattr(typing, "TypeVar"):
    def TypeVar(name, *args, **kwargs):
        """Runtime mock of typing.TypeVar for Python 3.4 and earlier."""
        return name
    typing.TypeVar = TypeVar
if not _coconut.hasattr(typing, "Generic"):
    class Generic_meta(_coconut_type(_coconut.abc.Sequence)):
        """Metaclass of the runtime mock of typing.Generic for Python 3.4 and earlier, which makes it and generic classes subscriptable
        (and, as in Python 3.5 and 3.6, is an abc.ABCMeta, so that generic classes can also be abstract base classes)."""
        def __getitem__(cls, params):
            return cls
    typing.Generic = Generic_meta(_coconut_py_str("Generic"), (_coconut.object,), _coconut_py_dict(__slots__=(), __doc__="Runtime mock of typing.Generic for Python 3.4 and earlier."))
            ''',
            indent=2,
        ),
        # all typing_extensions imports must be added to the _coconut stub file
        import_typing_36=pycondition(
            (3, 6),
            if_lt='''
if not _coconut.hasattr(typing, "NamedTuple"):
    def NamedTuple(name, fields):
        return _coconut.collections.namedtuple(name, [x for x, t in fields])
    typing.NamedTuple = NamedTuple
            ''',
            indent=2,
            newline=True,
        ),
        import_typing_38=pycondition(
            (3, 8),
            if_lt='''
if not _coconut.hasattr(typing, "Protocol"):
    class Protocol(_coconut.object):
        """Runtime mock of typing.Protocol for Python 3.7 and earlier (which doesn't stop protocols from being instantiated)."""
        __slots__ = ()
        @_coconut.classmethod
        def __class_getitem__(cls, params):
            return typing.Generic[params] if cls is Protocol else _coconut.super(Protocol, cls).__class_getitem__(params)
    typing.Protocol = Protocol
            ''',
            indent=2,
            newline=True,
        ),
        import_typing_310=pycondition(
            (3, 10),
            if_lt='''
if not _coconut.hasattr(typing, "ParamSpec"):
    def ParamSpec(name, *args, **kwargs):
        """Runtime mock of typing.ParamSpec for Python 3.9 and earlier."""
        return typing.TypeVar(name)
    typing.ParamSpec = ParamSpec
for name in ("TypeAlias", "Concatenate"):
    if not _coconut.hasattr(typing, name):
        _coconut.setattr(typing, name, needs_typing_extensions(name, (3, 10)))
            ''',
            indent=2,
            newline=True,
        ),
        import_typing_311=pycondition(
            (3, 11),
            if_lt='''
if not _coconut.hasattr(typing, "TypeVarTuple"):
    def TypeVarTuple(name, *args, **kwargs):
        """Runtime mock of typing.TypeVarTuple for Python 3.10 and earlier."""
        return typing.TypeVar(name)
    typing.TypeVarTuple = TypeVarTuple
if not _coconut.hasattr(typing, "Unpack"):
    typing.Unpack = needs_typing_extensions("Unpack", (3, 11))
            ''',
            indent=2,
            newline=True,
        ),
        import_typing_312=pycondition(
            (3, 12),
            if_lt='''
try:
    typing.TypeVar("_coconut_T", infer_variance=True)
except _coconut.TypeError:
    def drop_infer_variance(func):
        """Make TypeVar(..., infer_variance=True) work when the installed typing_extensions doesn't support it."""
        def without_infer_variance(name, *args, **kwargs):
            kwargs.pop("infer_variance", None)
            return func(name, *args, **kwargs)
        return without_infer_variance
    typing.TypeVar = drop_infer_variance(typing.TypeVar)
            ''',
            indent=2,
            newline=True,
        ),
        import_typing_313=pycondition(
            (3, 13),
            if_lt='''
try:
    typing.TypeVar("_coconut_T", default=None)
except _coconut.TypeError:
    def drop_type_param_default(func):
        """Make type parameter defaults (PEP 696) work when the installed typing_extensions doesn't support them."""
        def without_default(name, *args, **kwargs):
            kwargs.pop("default", None)
            return func(name, *args, **kwargs)
        return without_default
    for name in ("TypeVar", "ParamSpec", "TypeVarTuple"):
        if _coconut.hasattr(typing, name):
            _coconut.setattr(typing, name, drop_type_param_default(_coconut.getattr(typing, name)))
            ''',
            indent=2,
            newline=True,
        ),
        # (modules can only have their own __getattr__ from Python 3.7 on)
        set_typing_getattr=pycondition(
            (3, 7),
            if_ge="typing.__getattr__ = typing_getattr",
            if_lt='''
class typing_module(_coconut.types.ModuleType):
    def __getattr__(self, name):
        return typing_getattr(name)
# (Python 2 sets a module's variables to None once nothing holds on to the module)
plain_typing, typing = typing, typing_module(typing.__name__)
_coconut.vars(typing).update(_coconut.vars(plain_typing))
            ''',
            indent=2,
        ),
        # (for the data types and anonymous namedtuples whose fields have types, so that they don't need typing_extensions)
        def_NamedTuple=pycondition(
            (3, 6),
            if_ge='''
@_coconut_lazy_import
def NamedTuple():
    from typing import NamedTuple
    return NamedTuple
            ''',
            if_lt='''
@staticmethod
def NamedTuple(name, fields):
    return _coconut.typing.NamedTuple(name, fields)
            ''',
            indent=1,
        ),
        # (for the operators' protocols, so that they don't need typing_extensions either)
        def_Protocol=pycondition(
            (3, 8),
            if_ge="from typing import Protocol as _coconut_Protocol, runtime_checkable as _coconut_runtime_checkable",
            if_lt='''
_coconut_Protocol = _coconut.typing.Protocol
if _coconut.hasattr(_coconut.typing, "runtime_checkable"):
    _coconut_runtime_checkable = _coconut.typing.runtime_checkable
else:
    Generic = _coconut.getattr(_coconut.typing, "Generic", None)
    class _coconut_ProtocolMeta(_coconut_type(_coconut.abc.Sequence) if Generic is None or _coconut_type(Generic) is _coconut_type else _coconut_type(Generic)):
        """The type of the protocols that operators in types are where there's no typing_extensions, which is what has runtime-checkable protocols below Python 3.8."""
        def __instancecheck__(cls, obj):
            return _coconut_ProtocolMeta.__subclasscheck__(cls, obj.__class__)
        def __subclasscheck__(cls, subcls):
            methods = cls.__dict__.get("_coconut_op_methods")
            if methods is not None:
                return _coconut.all(_coconut.getattr(subcls, method, None) is not None for method in methods)
            if _coconut_OpProtocol in cls.__bases__:
                raise _coconut.TypeError("Instance and class checks can only be used with @runtime_checkable protocols")
            if cls is _coconut_OpProtocol or _coconut.typing.Protocol not in cls.__bases__:
                return _coconut.super(_coconut_ProtocolMeta, cls).__subclasscheck__(subcls)
            # (what an &: makes)
            bases = [base for base in cls.__bases__ if base is not _coconut.typing.Protocol and base is not Generic]
            if _coconut.any(_coconut.issubclass(base, _coconut.typing.Protocol) and not _coconut.isinstance(base, _coconut_ProtocolMeta) for base in bases):
                raise _coconut.TypeError("Instance and class checks for protocols need the typing_extensions package below Python 3.8")
            return _coconut.all(_coconut.issubclass(subcls, base) for base in bases)
    _coconut_Protocol = _coconut_OpProtocol = _coconut_ProtocolMeta(_coconut_py_str("_coconut_OpProtocol"), (_coconut_Protocol,), _coconut_py_dict())
    def _coconut_runtime_checkable(cls):
        cls._coconut_op_methods = [name for name, value in cls.__dict__.items() if _coconut.isinstance(value, _coconut.types.FunctionType)]
        return cls
            ''',
            indent=1,
        ),
        op_protocols=", ".join(op_protocols),
        def_exc_groups=pycondition(
            (3, 11),
            if_ge="BaseExceptionGroup, ExceptionGroup = BaseExceptionGroup, ExceptionGroup",
            # (what the names of the built-in exception groups in compiled code get compiled to; see exc_group_proc)
            if_lt='''
@staticmethod
def import_exc_groups():
    """Get (BaseExceptionGroup, ExceptionGroup) from the exceptiongroup package, or, if it isn't installed, exception classes that take their place, which nothing is an instance of (so that except clauses and isinstance checks for them just don't match) and which say what's missing if they're instantiated."""
    err = None
    if _coconut_sys.version_info >= (3, 7):
        try:
            import exceptiongroup
        except _coconut.ImportError as import_err:
            err = _coconut.missing_package(import_err, "exceptiongroup")
            if err is import_err:
                raise
            err = import_err
        else:
            return exceptiongroup.BaseExceptionGroup, exceptiongroup.ExceptionGroup
    class BaseExceptionGroup(_coconut.BaseException):
        """Takes the place of BaseExceptionGroup when the exceptiongroup package isn't installed."""
        def __new__(cls, *args, **kwargs):
            raise _coconut.missing_package(err, "exceptiongroup")
        @_coconut.classmethod
        def __class_getitem__(cls, params):
            return cls
    class ExceptionGroup(BaseExceptionGroup, _coconut.Exception):
        """Takes the place of ExceptionGroup when the exceptiongroup package isn't installed."""
    return BaseExceptionGroup, ExceptionGroup
@_coconut_lazy_import
def BaseExceptionGroup():
    _coconut.BaseExceptionGroup, _coconut.ExceptionGroup = _coconut.import_exc_groups()
    return _coconut.BaseExceptionGroup
@_coconut_lazy_import
def ExceptionGroup():
    return _coconut.BaseExceptionGroup and _coconut.ExceptionGroup
            ''',
            indent=1,
        ),
        import_tstr=pycondition(
            (3, 14),
            if_lt='tstr = _coconut_lazy_module("tstr", external=())',
            if_ge='tstr = _coconut_lazy_module("string.templatelib")',
            indent=1,
        ),
        import_asyncio=pycondition(
            (3, 4),
            if_lt='''
asyncio = _coconut_lazy_module("trollius", external=())
def _coconut_trollius_coroutine(func):
    try:
        import trollius
    except _coconut.ImportError as import_err:
        err = import_err
        def raise_import_error(*args, **kwargs):
            raise _coconut.missing_package(err, "trollius")
        return raise_import_error
    return trollius.coroutine(func)
types.ModuleType.__setattr__(asyncio, "coroutine", _coconut_trollius_coroutine)
asyncio_Return = _coconut_lazy_module("trollius", attr="Return", external=())
# (staticmethods, so that Python 2 doesn't make them unbound methods of _coconut)
asyncio_From = staticmethod(_coconut_lazy_module("trollius", attr="From", external=()))
asyncio_coroutine = staticmethod(_coconut_trollius_coroutine)
            ''',
            if_ge='''
@_coconut_lazy_import
def asyncio():
    import asyncio
    return asyncio
            ''',
            indent=1,
        ) + pycondition(
            (3, 5),
            # (Python 3.4's asyncio.coroutine is the only use of asyncio that can't wait until it's needed)
            if_lt='''
if _coconut_sys.version_info >= (3, 4):
    import asyncio
    asyncio_Return = StopIteration
    asyncio_From = _coconut_lazy_module("trollius", attr="From", external=())
    asyncio_coroutine = asyncio.coroutine
            ''',
            # (even targets 3.5 and above, which compile async functions to native ones, need these, since code compiled
            #  for older targets can share their header, as with coconut.__coconut__, but only once they're used, since
            #  running this takes much longer than anything else here; and they're defined in their own namespace, since
            #  functions defined here can't see the other names defined here, and so that user code can't rebind the
            #  names they use)
            if_ge='''
@_coconut_lazy_import
def asyncio_helpers():
    helpers_ns = {"types": _coconut.types, "functools": _coconut.functools}
    _coconut_exec(''' + repr(asyncio_coroutine_helpers) + ''', helpers_ns)
    return helpers_ns
@_coconut_lazy_import
def asyncio_From():
    return _coconut.asyncio_helpers["asyncio_From"]
@_coconut_lazy_import
def asyncio_Return():
    return _coconut.asyncio_helpers["asyncio_Return"]
@_coconut_lazy_import
def asyncio_coroutine():
    return _coconut.asyncio_helpers["asyncio_coroutine"]
            ''',
            indent=1,
            initial_newline=True,
        ),
        class_amap=pycondition(
            (3, 3),
            if_lt='''
_coconut_amap = None
            ''',
            if_ge='''
class _coconut_amap(_coconut_baseclass):
    __slots__ = ("func", "aiter")
    def __init__(self, func, aiter):
        self.func = func
        self.aiter = aiter
    def __reduce__(self):
        return (self.__class__, (self.func, self.aiter))
    def __repr__(self):
        return "fmap(" + _coconut.repr(self.func) + ", " + _coconut.repr(self.aiter) + ")"
    def __aiter__(self):
        return self
{async_def_anext}
{async_def_aclose}
            '''.format(**format_dict),
        ),
        handle_bytes=pycondition(
            (3,),
            if_lt='''
if _coconut.isinstance(obj, _coconut.bytes):
    return _coconut_base_makedata(_coconut.bytes if _coconut_type(obj) is _coconut_py_bytes else obj.__class__, [func(_coconut.ord(x)) for x in obj], from_fmap=True, fallback_to_init=fallback_to_init)
            ''',
            indent=1,
            newline=True,
        ),
        maybe_bind_lru_cache=pycondition(
            (3, 2),
            if_lt='''
functools.lru_cache = _coconut_lazy_module("backports.functools_lru_cache", attr="lru_cache", external=())
            ''',
            if_ge=None,
            indent=1,
            newline=True,
        ),
        # (what Python itself does for the types in an except clause)
        return_if_caught=pycondition(
            (3,),
            # (before Python 3, what isn't an exception class just doesn't catch anything, though it can be an old-style class)
            if_lt='''
if _coconut.isinstance(types, _coconut.tuple):
    return (exc,) if _coconut.any(_coconut_caught(exc_cls) for exc_cls in types) else ()
is_exc_cls = _coconut.isinstance(types, _coconut_type) and _coconut.issubclass(types, _coconut.BaseException) or _coconut.isinstance(types, _coconut.types.ClassType)
return (exc,) if is_exc_cls and _coconut.issubclass(exc_type, types) else ()
            ''',
            # (Python 3 ignores any __subclasscheck__)
            if_ge='''
exc_clses = types if _coconut.isinstance(types, _coconut.tuple) else (types,)
if not _coconut.all(_coconut.isinstance(exc_cls, _coconut_type) and _coconut.issubclass(exc_cls, _coconut.BaseException) for exc_cls in exc_clses):
    raise _coconut.TypeError("catching classes that do not inherit from BaseException is not allowed")
return (exc,) if _coconut.any(_coconut_type.__subclasscheck__(exc_cls, exc_type) for exc_cls in exc_clses) else ()
            ''',
            indent=1,
        ),
        def_total_and_comparisons=pycondition(
            (3, 10),
            if_lt='''
def total(self):
    """Compute the sum of the counts in a multiset.
    Note that total_size is different from len(multiset), which only counts the unique elements."""
    return _coconut.sum(self.values())
def __eq__(self, other):
    if not _coconut.isinstance(other, _coconut.dict):
        return False
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        return _coconut.NotImplemented
    for k, v in self.items():
        if other[k] != v:
            return False
    for k, v in other.items():
        if self[k] != v:
            return False
    return True
__ne__ = _coconut.object.__ne__
def __le__(self, other):
    other = _coconut_multiset_operand(other)
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        return _coconut.NotImplemented
    for k, v in self.items():
        if not (v <= other[k]):
            return False
    for k, v in other.items():
        if not (self[k] <= v):
            return False
    return True
def __lt__(self, other):
    other = _coconut_multiset_operand(other)
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        return _coconut.NotImplemented
    found_diff = False
    for k, v in self.items():
        if not (v <= other[k]):
            return False
        found_diff = found_diff or v != other[k]
    for k, v in other.items():
        if not (self[k] <= v):
            return False
        found_diff = found_diff or self[k] != v
    return found_diff
def __ge__(self, other):
    if not _coconut.isinstance(other, (_coconut.collections.Counter, _coconut.abc.Set)):
        return _coconut.NotImplemented
    return (other if _coconut.isinstance(other, {_coconut_}multiset) else {_coconut_}multiset(other)).__le__(self)
def __gt__(self, other):
    if not _coconut.isinstance(other, (_coconut.collections.Counter, _coconut.abc.Set)):
        return _coconut.NotImplemented
    return (other if _coconut.isinstance(other, {_coconut_}multiset) else {_coconut_}multiset(other)).__lt__(self)
            '''.format(**format_dict),
            if_ge='''
def __le__(self, other):
    return _coconut.super({_coconut_}multiset, self).__le__(other if _coconut.isinstance(other, _coconut.collections.Counter) else _coconut_multiset_operand(other))
def __lt__(self, other):
    return _coconut.super({_coconut_}multiset, self).__lt__(other if _coconut.isinstance(other, _coconut.collections.Counter) else _coconut_multiset_operand(other))
def __ge__(self, other):
    return _coconut.super({_coconut_}multiset, self).__ge__(other if _coconut.isinstance(other, _coconut.collections.Counter) else _coconut_multiset_operand(other))
def __gt__(self, other):
    return _coconut.super({_coconut_}multiset, self).__gt__(other if _coconut.isinstance(other, _coconut.collections.Counter) else _coconut_multiset_operand(other))
            '''.format(**format_dict),
            indent=1,
            newline=True,
        ),
        def_multiset_ops=pycondition(
            (3,),
            if_ge='''
def __add__(self, other):
    out = self.copy()
    out += other
    return out
def __and__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    out = self.copy()
    out &= other
    return out
def __or__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    out = self.copy()
    out |= other
    return out
def __sub__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    out = self.copy()
    out -= other
    return out
def __iand__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    return _coconut.super({_coconut_}multiset, self).__iand__(other)
def __ior__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    return _coconut.super({_coconut_}multiset, self).__ior__(other)
def __isub__(self, other):
    if not _coconut.isinstance(other, _coconut.collections.Counter):
        other = _coconut_multiset_operand(other)
        if other is _coconut.NotImplemented:
            return other
    return _coconut.super({_coconut_}multiset, self).__isub__(other)
def __pos__(self):
    return self.__class__(_coconut.super({_coconut_}multiset, self).__pos__())
def __neg__(self):
    return self.__class__(_coconut.super({_coconut_}multiset, self).__neg__())
            '''.format(**format_dict),
            if_lt='''
def __add__(self, other):
    return self.__class__(_coconut.super({_coconut_}multiset, self).__add__(other))
def __and__(self, other):
    other = _coconut_multiset_operand(other)
    return other if other is _coconut.NotImplemented else self.__class__(_coconut.super({_coconut_}multiset, self).__and__(other))
def __or__(self, other):
    other = _coconut_multiset_operand(other)
    return other if other is _coconut.NotImplemented else self.__class__(_coconut.super({_coconut_}multiset, self).__or__(other))
def __sub__(self, other):
    other = _coconut_multiset_operand(other)
    return other if other is _coconut.NotImplemented else self.__class__(_coconut.super({_coconut_}multiset, self).__sub__(other))
def __pos__(self):
    return self + {_coconut_}multiset()
def __neg__(self):
    return {_coconut_}multiset() - self
            '''.format(**format_dict),
            indent=1,
        ),
        def_frozendict=pycondition(
            (3, 15),
            if_lt='''
class frozendict(_coconut_shared_builtin):
    """frozendict(mapping=(), /, **kwargs) is an immutable, hashable mapping (backported from Python 3.15).
    Like dict, it keeps insertion order, but equality and hashing don't depend on it."""
    __slots__ = ("_coconut_dict", "_coconut_hash")
    _coconut_shared_as = "frozendict:1"
    def __new__(cls, *args, **kwargs):
        if _coconut.len(args) > 1:
            raise _coconut.TypeError("frozendict expected at most 1 argument, got %s" % (_coconut.len(args),))
        if cls is {_coconut_}frozendict and args and not kwargs and args[0].__class__ is {_coconut_}frozendict:
            return args[0]
        self = _coconut.object.__new__(cls)
        self._coconut_dict = _coconut.dict(*args, **kwargs)
        self._coconut_hash = None
        return self
    @_coconut.classmethod
    def _coconut_from_dict(cls, new_dict):
        self = _coconut.object.__new__(cls)
        self._coconut_dict = new_dict
        self._coconut_hash = None
        return self
    def __getitem__(self, key):
        return self._coconut_dict[key]
    def get(self, key, default=None):
        return self._coconut_dict.get(key, default)
    def __contains__(self, key):
        return key in self._coconut_dict
    def __iter__(self):
        return _coconut.iter(self._coconut_dict)
    def __reversed__(self):
        return _coconut.reversed(self._coconut_dict if _coconut_sys.version_info >= (3, 8) else _coconut.tuple(self._coconut_dict))
    def __len__(self):
        return _coconut.len(self._coconut_dict)
    def keys(self):
        return self._coconut_dict.keys()
    def values(self):
        return self._coconut_dict.values()
    def items(self):
        return self._coconut_dict.items()
    def copy(self):
        if self.__class__ is {_coconut_}frozendict:
            return self
        return {_coconut_}frozendict._coconut_from_dict(_coconut.dict(self._coconut_dict))
    @_coconut.classmethod
    def fromkeys(cls, iterable, value=None):
        return cls(_coconut.dict.fromkeys(iterable, value))
    def __eq__(self, other):
        if _coconut.isinstance(other, {_coconut_}frozendict):
            return self._coconut_dict == other._coconut_dict
        if _coconut.isinstance(other, _coconut.dict):
            return self._coconut_dict == other
        return _coconut.NotImplemented
    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is _coconut.NotImplemented else not result
    def __hash__(self):
        # (if two threads compute the hash at once, they just both store the same value)
        result = self._coconut_hash
        if result is None:
            result = self._coconut_hash = _coconut.hash(_coconut.frozenset(self._coconut_dict.items()))
        return result
    def __or__(self, other):
        if not _coconut.isinstance(other, _coconut.abc.Mapping):
            return _coconut.NotImplemented
        new_dict = _coconut.dict(self._coconut_dict)
        new_dict.update(other)
        return {_coconut_}frozendict._coconut_from_dict(new_dict)
    def __ror__(self, other):
        if not _coconut.isinstance(other, _coconut.dict):
            return _coconut.NotImplemented
        new_dict = other.copy()
        new_dict.update(self._coconut_dict)
        return new_dict
    def __repr__(self):
        return self.__class__.__name__ + ("(" + _coconut.repr(self._coconut_dict) + ")" if self._coconut_dict else "()")
    def __reduce__(self):
        return (self.__class__, (_coconut.dict(self._coconut_dict),), _coconut.getattr(self, "__dict__", None))
    def __copy__(self):
        if self.__class__ is {_coconut_}frozendict:
            return self
        new_self = self.__class__(self._coconut_dict)
        state = _coconut.getattr(self, "__dict__", None)
        if state:
            new_self.__dict__.update(state)
        return new_self
    @_coconut.classmethod
    def __class_getitem__(cls, item):
        GenericAlias = _coconut.getattr(_coconut.types, "GenericAlias", None)
        return cls if GenericAlias is None else GenericAlias(cls, item)
_coconut.abc.Mapping.register(frozendict)
            '''.format(**format_dict),
            if_ge='''
frozendict = frozendict{COMMENT.so_that_importing_it_from_coconut_builtins_works}
            '''.format(**format_dict),
            newline=True,
        ),
        def_sentinel=pycondition(
            (3, 15),
            if_lt='''
class sentinel(_coconut_shared_builtin):
    """sentinel(name, /, *, repr=None) is a unique object that shows up as name (backported from Python 3.15).
    Copying it gives the same object, as does pickling it if it's assigned to name in the module that made it."""
    _coconut_shared_as = "sentinel:1"
    def __new__(*args, **kwargs):
        if _coconut.len(args) != 2:
            raise _coconut.TypeError("sentinel() takes exactly 1 positional argument (%s given)" % (_coconut.len(args) - 1,))
        name, name_repr = args[1], kwargs.pop("repr", None)
        if kwargs:
            raise _coconut.TypeError("sentinel() got unexpected keyword arguments " + _coconut.repr(kwargs))
        for arg, expected in ((name, "1 must be str"), (name if name_repr is None else name_repr, "'repr' must be str or None")):
            if not _coconut.isinstance(arg, (_coconut.str, _coconut_py_str)):
                raise _coconut.TypeError("sentinel() argument %s, not %s" % (expected, arg.__class__.__name__))
        self = _coconut.object.__new__(args[0])
        self.__dict__.update((("__name__", name), ("__module__", _coconut_sys._getframe(1).f_globals.get("__name__")), ("_coconut_repr", name if name_repr is None else name_repr)))
        return self
    def __init_subclass__(cls, **kwargs):
        raise _coconut.TypeError("type 'sentinel' is not an acceptable base type")
    def __setattr__(self, attr, value):
        if attr != "__module__":
            raise _coconut.AttributeError("can't set attribute '" + attr + "' of a sentinel")
        self.__dict__["__module__"] = value
    def __repr__(self):
        return _coconut_py_str(self._coconut_repr)
    def __reduce__(self):
        return _coconut_py_str(self.__name__){COMMENT.pickles_as_a_reference_to_its_name_in_its_module}
    def __copy__(self):
        return self
    def __deepcopy__(self, memo):
        return self
    def __or__(self, other):
        return _coconut.typing.Union[self, other] if _coconut.hasattr(_coconut.typing, "Union") else _coconut.NotImplemented{COMMENT.typing_is_only_mocked_on_old_pythons}
    def __ror__(self, other):
        return _coconut.typing.Union[other, self] if _coconut.hasattr(_coconut.typing, "Union") else _coconut.NotImplemented
    if _coconut_sys.version_info < (3, 11):{COMMENT.typing_only_accepts_what_can_be_called_as_a_type_here}
        def __call__(self, *args, **kwargs):
            raise _coconut.TypeError("'sentinel' object is not callable")
            '''.format(**format_dict),
            if_ge='''
sentinel = sentinel{COMMENT.so_that_importing_it_from_coconut_builtins_works}
            '''.format(**format_dict),
            newline=True,
        ),
        def_async_map=async_def(
            "async_map",
            async_def='''
async def async_map(async_func, *iters, strict=False):
    """Map async_func over iters asynchronously using anyio."""
    try:
        import anyio
    except _coconut.ImportError as err:
        raise _coconut.missing_package(err, "anyio")
    all_args = _coconut.list({_coconut_}zip(*iters, strict=strict))
    results = [None] * _coconut.len(all_args)
    async def store_func_in_of(i, args):
        results[i] = await async_func(*args)
    async with anyio.create_task_group() as nursery:
        for i, args in _coconut.enumerate(all_args):
            nursery.start_soon(store_func_in_of, i, args)
    return results
            '''.format(**format_dict),
            no_async_def='''
def async_map(*args, **kwargs):
    """async_map not available on Python < 3.5"""
    raise _coconut.NameError("async_map not available on Python < 3.5")
            ''',
            needs_vars={
                "{_coconut_}zip".format(**format_dict): "zip",
            },
        ),
        def_call=pycondition(
            (3, 11),
            if_ge=r'''
call = _coconut.operator.call
            ''',
            if_lt=r'''
def call(_coconut_f{comma_slash}, *args, **kwargs):
    """Function application operator function.

    Equivalent to:
        def call(f, /, *args, **kwargs) = f(*args, **kwargs).
    """
    return _coconut_f(*args, **kwargs)
            '''.format(**format_dict),
        ),
    )
    format_dict.update(extra_format_dict)

    return format_dict


# -----------------------------------------------------------------------------------------------------------------------
# HEADER GENERATION:
# -----------------------------------------------------------------------------------------------------------------------


@memoize()
def get_future_imports(target, no_wrap):
    """Get the __future__ imports that the header for the given target starts with."""
    target_info = get_target_info(target)
    if not target.startswith("3"):
        return "from __future__ import print_function, absolute_import, unicode_literals, division\n"
    # including generator_stop here is fine, even though to universalize generator returns
    #  we raise StopIteration errors, since we only do so when target_info < (3, 3)
    elif target_info >= (3, 14):
        # 3.14 supports lazy annotations, so we should just use that instead of from __future__ import annotations
        return "from __future__ import generator_stop\n"
    elif target_info >= (3, 7):
        if no_wrap:
            return "from __future__ import generator_stop\n"
        else:
            return "from __future__ import generator_stop, annotations\n"
    elif target_info >= (3, 5):
        return "from __future__ import generator_stop\n"
    else:
        return ""


# the names of the protocols that operators in types are, and of the one that others inherit from along with them
op_protocols = tuple(sorted(op_func_protocols.values())) + ("_coconut_StdlibProtocol",)


def get_lazy_names_header(target, lazy=False):
    """Get the code that binds the names that most compiled code doesn't need and that take importing something: those of the
    operators' protocols, which only files that use them import, and those of the built-in exception groups, which compiled code
    gets from _coconut wherever it uses them (see exc_group_proc in the compiler). If lazy, which is for __coconut__.py, that's
    where Python 3.7+ lets a module do so without importing them (from typing and the exceptiongroup package) until something
    uses them."""
    eager = "_coconut_def_op_protocols()\n" + base_pycondition(
        target,
        (3, 11),
        if_lt="BaseExceptionGroup, ExceptionGroup = _coconut.BaseExceptionGroup, _coconut.ExceptionGroup",
        newline=True,
    )
    if not lazy:
        return eager
    module_getattr = '''
def __getattr__(name):
    if name in {op_protocols}:
        _coconut_def_op_protocols()
        return _coconut.globals()[name]
'''.format(op_protocols=tuple_str_of(op_protocols, add_quotes=True))
    if get_target_info(target) < (3, 11):
        module_getattr += '''    if _coconut_sys.version_info < (3, 11):
        if name in ("BaseExceptionGroup", "ExceptionGroup"):
            return _coconut.getattr(_coconut, name)
        # (from __coconut__ import * looks this up before getting all the names that the module has, which, for Python code, have
        #  to include these, but which compiled code, whose header defines _coconut_header_info, doesn't need them in)
        if name == "__all__" and "_coconut_header_info" not in _coconut_sys._getframe(1).f_globals:
            _coconut.globals().update(BaseExceptionGroup=_coconut.BaseExceptionGroup, ExceptionGroup=_coconut.ExceptionGroup)
'''
    return base_pycondition(
        target,
        (3, 7),
        # (where no version of exceptiongroup is available, so nothing is imported for the exception groups)
        if_lt=eager,
        if_ge=module_getattr + '''    raise _coconut.AttributeError("module '" + __name__ + "' has no attribute '" + name + "'")''',
        newline=True,
    )


# (for _coconut_star_import)
header_vars_code = "_coconut_header_vars = _coconut_py_dict((name, value) for name, value in _coconut.list(_coconut.globals().items()) if not name.startswith(\"_\"))\n"


def get_cached_coconut_code(format_dict):
    """Get the part of the header that gets any other Coconut header that was loaded before it."""
    return prepare(
        '''
_coconut_cached__coconut__ = _coconut_sys.modules.get({_coconut_cached__coconut__}, _coconut_sys.modules.get({__coconut__}))
        ''',
        newline=True,
    ).format(**format_dict)


def get_builtins_header(target, format_dict):
    """Get the part of the header that defines Coconut's built-ins."""
    target_info = get_target_info(target)
    return _get_root_header(
        "311" if target_info >= (3, 11)
        else "39" if target_info >= (3, 9)
        else "37" if target_info >= (3, 7)
        else "3" if target.startswith("3")
        else "27" if target_info >= (2, 7)
        else "2" if target.startswith("2")
        else "universal"
    ) + get_template("header").format(**format_dict)


def import_star_from(module, redefined_builtins, redeclared_builtins, redefining_modules):
    """Get the header's import of everything public from the given module.

    Type checkers only allow defining a name that it imports, as in 'from itertools import count', if it has the type of the
    built-in, so they don't see it as importing the built-ins that the module redefines. We can't know which ones the module's own
    star imports redefine, but MyPy gives a name the type of its first import, so it sees those imports before it.

    If the module uses a built-in before it declares it, though, as in '_map = map' followed by 'def map(f, xs) = ...', then
    Pyright gives '_map' the type of what's declared unless the built-in comes from a star import, so then Pyright sees that,
    which MyPy doesn't (it sees MYPY as always true, and only Pyright sees what _coconut_after_mypy returns as NoReturn)."""
    import_star = "from " + module + " import *"
    ignore_errs = "  # pyright: ignore[reportAssignmentType, reportWildcardImportFromLibrary]\n"
    redefining_imports = ""
    if redefining_modules:
        ignore_errs = "  # type: ignore[assignment, misc, no-redef, unused-ignore]" + ignore_errs
        # (what's wrong with these imports, if anything, is reported where they are in the module)
        redefining_imports = "if TYPE_CHECKING:\n" + "".join(
            "    from " + redefining_module + " import *  # type: ignore[assignment, import-not-found, import-untyped, misc, no-redef, unused-ignore]\n"
            for redefining_module in redefining_modules
        )
    if not redefined_builtins:
        return redefining_imports + import_star + ignore_errs
    import_names = "from " + module + " import " + ", ".join(name for name in type_checked_builtins if name not in redefined_builtins) + ignore_errs
    if redeclared_builtins:
        import_names = "from " + module + " import MYPY, _coconut_after_mypy\nif MYPY:\n" + _indent(
            import_names + "_coconut_after_mypy()\n",
        ) + "else:\n" + _indent(import_star + ignore_errs)
    return redefining_imports + "if TYPE_CHECKING:\n" + _indent(import_names) + "else:\n    " + import_star + "\n"


@memoize(4)
def get_file_builtins_code(target, no_tco, strict, no_wrap, uses_op_protocols):
    """Get the part of a standalone file's header that defines Coconut's built-ins, indented to go in its 'if TYPE_CHECKING:' / 'else:'
    (which is long enough that indenting it again for each file would take a while)."""
    format_dict = process_header_args("file", target, no_tco, strict, no_wrap)
    return _indent(
        get_cached_coconut_code(format_dict)
        + get_builtins_header(target, format_dict)
        + ("_coconut_def_op_protocols()\n" if uses_op_protocols else "")
        + header_vars_code
    )


def getheader(which, use_hash, target, no_tco, strict, no_wrap, redefined_builtins=(), redeclared_builtins=(), redefining_modules=(), used_op_protocols=op_protocols):
    """Generate the specified header.

    IMPORTANT: Any new arguments to this function must be duplicated to header_info and (except for use_hash,
    redefined_builtins, redeclared_builtins, redefining_modules, and used_op_protocols, which are different for every file)
    process_header_args.
    """
    internal_assert(
        which.startswith("package") or which in (
            "none", "initial", "__coconut__", "sys", "code", "file",
        ),
        "invalid header type",
        which,
    )

    if which == "none":
        return ""

    # initial, __coconut__, package:n, sys, code, file

    # header_info only includes arguments that affect __coconut__.py compatibility
    if which.startswith("package") or which == "__coconut__":
        header_info = tuple_str_of((VERSION, target, strict), add_quotes=True)
    else:
        header_info = None
    format_dict = process_header_args(which, target, no_tco, strict, no_wrap)
    op_protocol_imports = "".join(", " + name for name in used_op_protocols)

    def import_handle_cls_kwargs_from(module):
        """Import _coconut_handle_cls_kwargs, which type checkers see as Annotated (so that, compiled for MyPy,
        _coconut_handle_cls_kwargs[first_base, keyword_args] as a base class is just first_base to MyPy)."""
        if target.startswith("3"):
            return ""
        return '''if TYPE_CHECKING:
    from typing_extensions import Annotated as _coconut_handle_cls_kwargs
else:
    from {module} import _coconut_handle_cls_kwargs
'''.format(module=module)

    if which == "initial" or which == "__coconut__":
        header = '''#!/usr/bin/env python{target_major}
# -*- coding: {default_encoding} -*-
{hash_line}{typing_line}
# Compiled with Coconut version {VERSION_STR}
{generated_comments}
{module_docstring}'''.format(
            hash_line=hash_prefix + use_hash + "\n" if use_hash is not None else "",
            **format_dict
        )
    elif use_hash is not None:
        raise CoconutInternalException("can only add a hash to an initial or __coconut__ header, not", which)
    else:
        header = ""

    if which == "initial":
        return header

    # __coconut__, package:n, sys, code, file

    header += section("Coconut Header", newline_before=False)

    header += get_future_imports(target, no_wrap)

    header += '''import sys as _coconut_sys
'''

    # type checkers check everything they can see again for every file, so they're only shown the header's imports (and since
    #  Pyright still infers types in code that it knows never runs, importing os there keeps it from knowing what's in os,
    #  whose overloaded functions would otherwise take most of the time that the rest of the header does)
    import_os = "import os as _coconut_os\n"
    if which in ("__coconut__", "code"):
        header += import_os
    elif which != "sys" or redefined_builtins or redefining_modules:
        header += "TYPE_CHECKING = False\n"

    if which == "__coconut__":
        header += "_coconut_header_info = " + header_info + "\n"
        # (package headers put the package's own directory first on the path to import this, which mustn't make what this imports
        #  from the standard library, such as types and typing, come from modules of the package's that have the same names)
        header += '''_coconut_own_path = _coconut_sys.path.pop(0) if _coconut_sys.path and _coconut_sys.path[0] == _coconut_os.path.dirname(_coconut_os.path.abspath(__file__)) else None
'''

    levels_up = None
    # (the star imports of Coconut's built-ins have pyright: ignores since redefining a built-in, which is fine,
    #  makes Pyright report an error on the import, which isn't anywhere in the Coconut source, and since, when Pyright is
    #  run without Coconut, the stubs for __coconut__ are the ones installed along with Coconut, which makes them a library)
    if which.startswith("package"):
        levels_up = int(assert_remove_prefix(which, "package:"))
        coconut_file_dir = "_coconut_os.path.dirname(_coconut_os.path.abspath(__file__))"
        for _ in range(levels_up):
            coconut_file_dir = "_coconut_os.path.dirname(" + coconut_file_dir + ")"
        header += prepare(
            '''
if not TYPE_CHECKING:
    {import_os}
    _coconut_header_info = {header_info}
    _coconut_cached__coconut__ = _coconut_sys.modules.get({__coconut__})
    _coconut_file_dir = {coconut_file_dir}
    _coconut_pop_path = False
    _coconut_other_header = None
    if _coconut_cached__coconut__ is None or getattr(_coconut_cached__coconut__, "_coconut_header_info", None) != _coconut_header_info and _coconut_os.path.dirname(_coconut_cached__coconut__.__file__ or "") != _coconut_file_dir:
        # (when the header in sys.modules is another package's, compiled by another version of Coconut or with other options,
        #  use the header that was already loaded for this package if there is one, since running it again would give
        #  this module different built-ins than the rest of its package, and put the other package's header back afterwards)
        _coconut_other_header = _coconut_cached__coconut__
        if _coconut_other_header is not None:
            _coconut_sys.modules[{_coconut_cached__coconut__}] = _coconut_other_header
        _coconut_headers = _coconut_sys.__dict__.setdefault("_coconut_headers", {{}})
        _coconut_loaded_header = _coconut_headers.get(_coconut_header_info, _coconut_headers.get(_coconut_file_dir))
        if _coconut_loaded_header is not None:
            _coconut_sys.modules[{__coconut__}] = _coconut_loaded_header
        else:
            _coconut_sys.modules.pop({__coconut__}, None)
            _coconut_sys.path.insert(0, _coconut_file_dir)
            _coconut_pop_path = True
            # (pickling what the header defines needs the name that other processes can import it by)
            _coconut_module_name = ".".join((__name__ if "__path__" in globals() else __name__.rpartition(".")[0]).split("."){coconut_package_slice})
            if not _coconut_module_name:
                _coconut_module_name = _coconut_os.path.splitext(_coconut_os.path.basename(_coconut_file_dir))[0]
                if not (_coconut_module_name[:1].isalpha() and _coconut_module_name.replace("_", "").isalnum() and _coconut_os.path.exists(_coconut_os.path.join(_coconut_file_dir, "__init__.py"))):
                    _coconut_module_name = None
            if _coconut_module_name:
                _coconut_full_module_name = str(_coconut_module_name + ".__coconut__")
                import __coconut__ as _coconut__coconut__
                _coconut__coconut__.__name__ = _coconut_full_module_name
                for _coconut_v in vars(_coconut__coconut__).values():
                    if getattr(_coconut_v, "__module__", None) == {__coconut__}:
                        try:
                            _coconut_v.__module__ = _coconut_full_module_name
                        except AttributeError:
                            _coconut_v_type = type(_coconut_v)
                            if getattr(_coconut_v_type, "__module__", None) == {__coconut__}:
                                _coconut_v_type.__module__ = _coconut_full_module_name
                _coconut_sys.modules[_coconut_full_module_name] = _coconut__coconut__
{import_star}from __coconut__ import {underscore_imports}{op_protocol_imports}
{import_handle_cls_kwargs_from_coconut}if not TYPE_CHECKING:
    if _coconut_pop_path:
        _coconut_sys.path.pop(0)
        _coconut_loaded_header = _coconut_sys.modules.get({__coconut__})
        if _coconut_loaded_header is not None:
            _coconut_headers = _coconut_sys.__dict__.setdefault("_coconut_headers", {{}})
            _coconut_headers.setdefault(getattr(_coconut_loaded_header, "_coconut_header_info", None), _coconut_loaded_header)
            _coconut_headers.setdefault(_coconut_os.path.dirname(getattr(_coconut_loaded_header, "__file__", None) or ""), _coconut_loaded_header)
    if _coconut_other_header is not None:
        _coconut_sys.modules[{__coconut__}] = _coconut_other_header
            ''',
            newline=True,
        ).format(
            import_os=import_os.rstrip(),
            op_protocol_imports=op_protocol_imports,
            header_info=header_info,
            coconut_file_dir=coconut_file_dir,
            coconut_package_slice="[:-" + str(levels_up) + "]" if levels_up else "",
            import_star=import_star_from("__coconut__", redefined_builtins, redeclared_builtins, redefining_modules),
            import_handle_cls_kwargs_from_coconut=import_handle_cls_kwargs_from("__coconut__"),
            **format_dict
        )

    if which == "sys":
        header += import_star_from("coconut.__coconut__", redefined_builtins, redeclared_builtins, redefining_modules) + '''from coconut.__coconut__ import {underscore_imports}{op_protocol_imports}
'''.format(op_protocol_imports=op_protocol_imports, **format_dict) + import_handle_cls_kwargs_from("coconut.__coconut__")

    # remove coconut_cache_dir from __file__ if it was put there by auto compilation
    fix_file_code = prepare(
        '''
try:
    __file__ = _coconut_os.path.abspath(__file__) if __file__ else __file__
except NameError:
    pass
else:
    if __file__ and {coconut_cache_dir} in __file__:
        _coconut_file_comps = []
        while __file__:
            __file__, _coconut_file_comp = _coconut_os.path.split(__file__)
            if not _coconut_file_comp:
                _coconut_file_comps.append(__file__)
                break
            if _coconut_file_comp != {coconut_cache_dir}:
                _coconut_file_comps.append(_coconut_file_comp)
        __file__ = _coconut_os.path.join(*reversed(_coconut_file_comps))
        ''',
        newline=True,
    ).format(**format_dict)
    # (in __coconut__ and code headers, TYPE_CHECKING isn't defined yet)
    if which in ("__coconut__", "code"):
        header += fix_file_code
    else:
        header += "if not TYPE_CHECKING:\n" + _indent((import_os if not which.startswith("package") else "") + fix_file_code)

    if which == "sys" or which.startswith("package"):
        return header + section("Compiled Coconut")

    # __coconut__, code, file
    internal_assert(which in ("__coconut__", "code", "file"), "wrong header type", which)

    if which != "file":
        header += get_cached_coconut_code(format_dict) + get_builtins_header(target, format_dict)
        header += get_lazy_names_header(target, lazy=which == "__coconut__") + header_vars_code
        if which == "__coconut__":
            # (the package header takes it off the path again)
            header += '''if _coconut_own_path is not None:
    _coconut_sys.path.insert(0, _coconut_own_path)
'''
        return header

    # type checkers can't understand most of what defines the built-ins, so they see a standalone file as importing them,
    #  as a file with a package header does, which gets them from the type stubs
    return header + '''
if TYPE_CHECKING:
{import_star}    from __coconut__ import {underscore_imports}{op_protocol_imports}
{import_handle_cls_kwargs_from_coconut}else:
'''.format(
        import_star=_indent(import_star_from("__coconut__", redefined_builtins, redeclared_builtins, redefining_modules)),
        op_protocol_imports=op_protocol_imports,
        import_handle_cls_kwargs_from_coconut=_indent(import_handle_cls_kwargs_from("__coconut__")),
        **format_dict
    ) + get_file_builtins_code(target, no_tco, strict, no_wrap, bool(used_op_protocols)) + section("Compiled Coconut")

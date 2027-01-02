#!/usr/bin/env python
# -*- coding: utf-8 -*-

# -----------------------------------------------------------------------------------------------------------------------
# INFO:
# -----------------------------------------------------------------------------------------------------------------------

"""
Authors: Evan Hubinger, Claude
License: Apache 2.0
Description: Basic Coconut constants and compatibility handling.
"""

# -----------------------------------------------------------------------------------------------------------------------
# IMPORTS:
# -----------------------------------------------------------------------------------------------------------------------

from __future__ import print_function, absolute_import, unicode_literals, division

import sys as _coconut_sys

# -----------------------------------------------------------------------------------------------------------------------
# VERSION:
# -----------------------------------------------------------------------------------------------------------------------

VERSION = "3.4.0"
VERSION_NAME = None
# False for release, int >= 1 for develop
DEVELOP = 146
ALPHA = False  # for pre releases rather than post releases

assert DEVELOP is False or DEVELOP >= 1, "DEVELOP must be False or an int >= 1"
assert DEVELOP or not ALPHA, "alpha releases are only for develop"

# -----------------------------------------------------------------------------------------------------------------------
# UTILITIES:
# -----------------------------------------------------------------------------------------------------------------------


def _indent(code, by=1, tabsize=4, strip=False, newline=False, initial_newline=False):
    """Indents every nonempty line of the given code."""
    return ("\n" if initial_newline else "") + "".join(
        (" " * (tabsize * by) if line.strip() else "") + line
        for line in (code.strip() if strip else code).splitlines(True)
    ) + ("\n" if newline else "")


def _get_target_info(target):
    """Return target information as a version tuple."""
    if not target or target == "universal":
        return ()
    elif len(target) == 1:
        return (int(target),)
    else:
        return (int(target[0]), int(target[1:]))


# -----------------------------------------------------------------------------------------------------------------------
# HEADER:
# -----------------------------------------------------------------------------------------------------------------------

_base_header = r'''
import functools as _coconut_functools
_coconut_getattr = getattr
def _coconut_wraps(base_func):
    def wrap(new_func):
        new_func_module = _coconut_getattr(new_func, "__module__")
        _coconut_functools.update_wrapper(new_func, base_func)
        if new_func_module is not None:
            new_func.__module__ = new_func_module
        return new_func
    return wrap
'''

# only the built-ins that the header reassigns (on some Python 3 version) are imported, so that reloading a module
#  starts from the original built-ins rather than wrapping Coconut's versions again (#400), while all the other
#  built-ins stay looked up in builtins, so that patching them there (e.g. mock.patch("builtins.open")) works (#402);
#  so if a new reassignment of a built-in is added to the header, it should be added here too
_base_py3_header = r'''from builtins import dict, map, super, zip, filter, reversed, enumerate, min, max, isinstance, issubclass
py_bytes, py_chr, py_dict, py_hex, py_input, py_int, py_map, py_object, py_oct, py_open, py_print, py_range, py_str, py_super, py_zip, py_filter, py_reversed, py_enumerate, py_repr, py_min, py_max, py_round, py_isinstance, py_issubclass = bytes, chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, repr, min, max, round, isinstance, issubclass
_coconut_py_str, _coconut_py_super, _coconut_py_dict, _coconut_py_min, _coconut_py_max, _coconut_py_isinstance, _coconut_py_issubclass, _coconut_type = str, super, dict, min, max, isinstance, issubclass, type
exec("_coconut_exec = exec")
class _coconut_partial(_coconut_functools.partial):
    if "__init__" in _coconut_functools.partial.__dict__:  # PyPy's has to be called
        def __new__(_coconut_cls, *args, **kwargs):
            self = _coconut_functools.partial.__new__(_coconut_cls, *args, **kwargs)
            self.__name__ = _coconut.getattr(args[0] if args else self.func, "__name__", None)
            return self
    else:  # much faster than overriding __new__
        def __init__(_coconut_self, *args, **kwargs):
            _coconut_self.__name__ = _coconut.getattr(args[0], "__name__", None)
    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return _coconut.types.MethodType(self, obj)
    @property
    def __signature__(self):
        return _coconut.inspect.signature(_coconut_functools.partial(self.func, *self.args, **self.keywords))
    def __repr__(self):
        return "functools.partial({0})".format(", ".join([_coconut.repr(self.func)] + [_coconut.repr(a) for a in self.args] + ["{0}={1}".format(k, _coconut.repr(v)) for k, v in self.keywords.items()]))
'''

# if a new assignment is added below, a new builtins import should be added alongside it
_base_py2_header = r'''from __builtin__ import chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, raw_input, xrange, repr, long, min, max, type, sum, pow, round, isinstance, issubclass
py_bytes, py_chr, py_dict, py_hex, py_input, py_int, py_map, py_object, py_oct, py_open, py_print, py_range, py_str, py_super, py_zip, py_filter, py_reversed, py_enumerate, py_raw_input, py_xrange, py_repr, py_min, py_max, py_sum, py_pow, py_round, py_isinstance, py_issubclass = bytes, chr, dict, hex, input, int, map, object, oct, open, print, range, str, super, zip, filter, reversed, enumerate, raw_input, xrange, repr, min, max, sum, pow, round, isinstance, issubclass
_coconut_py_raw_input, _coconut_py_xrange, _coconut_py_int, _coconut_py_long, _coconut_py_print, _coconut_py_str, _coconut_py_super, _coconut_py_unicode, _coconut_py_repr, _coconut_py_dict, _coconut_py_bytes, _coconut_py_min, _coconut_py_max, _coconut_py_sum, _coconut_py_pow, _coconut_py_isinstance, _coconut_py_issubclass, _coconut_type = raw_input, xrange, int, long, print, str, super, unicode, repr, dict, bytes, min, max, sum, pow, isinstance, issubclass, type
from collections import Sequence as _coconut_Sequence
from future_builtins import *
chr, str = unichr, unicode
from io import open
class _coconut_partial(_coconut_functools.partial):
    if "__init__" in _coconut_functools.partial.__dict__:  # PyPy's has to be called
        def __new__(_coconut_cls, *args, **kwargs):
            self = _coconut_functools.partial.__new__(_coconut_cls, *args, **kwargs)
            self.__name__ = _coconut.getattr(args[0] if args else self.func, "__name__", None)
            return self
    else:  # much faster than overriding __new__
        def __init__(_coconut_self, *args, **kwargs):
            _coconut_self.__name__ = _coconut.getattr(args[0], "__name__", None)
    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        return _coconut.types.MethodType(self, obj, objtype)
    def __repr__(self):
        return "functools.partial({0})".format(", ".join([_coconut.repr(self.func)] + [_coconut.repr(a) for a in self.args] + ["{0}={1}".format(k, _coconut.repr(v)) for k, v in self.keywords.items()]))
    def __ne__(self, other):
        eq = self == other
        return _coconut.NotImplemented if eq is _coconut.NotImplemented else not eq
class object(object):
    __slots__ = ()
    def __ne__(self, other):
        eq = self == other
        return _coconut.NotImplemented if eq is _coconut.NotImplemented else not eq
    def __nonzero__(self):
        if _coconut.hasattr(self, "__bool__"):
            got = self.__bool__()
            if not _coconut.isinstance(got, _coconut.bool):
                raise _coconut.TypeError("__bool__ should return bool, returned " + _coconut_type(got).__name__)
            return got
        if _coconut.hasattr(_coconut_type(self), "__len__"):
            return _coconut.len(self) != 0
        return True
class int(_coconut_py_int):
    __slots__ = ()
    _coconut_is_int = True
    __doc__ = getattr(_coconut_py_int, "__doc__", "<see help(py_int)>")
    class __metaclass__(type):
        # (subclasses have this metaclass too, but are normal classes)
        def __instancecheck__(cls, inst):
            return _coconut.isinstance(inst, (_coconut_py_int, _coconut_py_long)) if "_coconut_is_int" in cls.__dict__ else _coconut_type.__instancecheck__(cls, inst)
        def __subclasscheck__(cls, subcls):
            return _coconut.issubclass(subcls, (_coconut_py_int, _coconut_py_long)) if "_coconut_is_int" in cls.__dict__ else _coconut_type.__subclasscheck__(cls, subcls)
        def __eq__(cls, other):
            if "_coconut_is_int" in cls.__dict__ and (
                other is _coconut_py_int or other is _coconut_py_long
                # (the one that another file compiled with --standalone defines)
                or _coconut.isinstance(other, _coconut_type) and "_coconut_is_int" in other.__dict__
            ):
                return True
            return _coconut_type.__eq__(cls, other)
        def __ne__(cls, other):
            return not cls == other
        def __hash__(cls):
            return _coconut.hash(_coconut_py_int) if "_coconut_is_int" in cls.__dict__ else _coconut_type.__hash__(cls)
    def __new__(cls, *args, **kwargs):
        # (what doesn't fit in an int has to be able to be a long)
        return _coconut_py_int(*args, **kwargs) if "_coconut_is_int" in cls.__dict__ else _coconut_py_int.__new__(cls, *args, **kwargs)
class bytes(_coconut_py_bytes):
    __slots__ = ()
    _coconut_is_bytes = True
    __doc__ = getattr(_coconut_py_bytes, "__doc__", "<see help(py_bytes)>")
    class __metaclass__(type):
        # (subclasses have this metaclass too, but are normal classes)
        def __instancecheck__(cls, inst):
            return _coconut.isinstance(inst, _coconut_py_bytes) if "_coconut_is_bytes" in cls.__dict__ else _coconut_type.__instancecheck__(cls, inst)
        def __subclasscheck__(cls, subcls):
            return _coconut.issubclass(subcls, _coconut_py_bytes) if "_coconut_is_bytes" in cls.__dict__ else _coconut_type.__subclasscheck__(cls, subcls)
        def __eq__(cls, other):
            if "_coconut_is_bytes" in cls.__dict__ and (
                other is _coconut_py_bytes
                # (the one that another file compiled with --standalone defines)
                or _coconut.isinstance(other, _coconut_type) and "_coconut_is_bytes" in other.__dict__
            ):
                return True
            return _coconut_type.__eq__(cls, other)
        def __ne__(cls, other):
            return not cls == other
        def __hash__(cls):
            return _coconut.hash(_coconut_py_bytes) if "_coconut_is_bytes" in cls.__dict__ else _coconut_type.__hash__(cls)
    def __new__(cls, source=b"", encoding=None, errors=None):
        if encoding is not None or errors is not None:
            out = source.encode("utf-8" if encoding is None else encoding, "strict" if errors is None else errors)
        elif _coconut.isinstance(source, _coconut.int):
            out = b"\x00" * source
        elif _coconut.isinstance(source, _coconut.bytes):
            out = _coconut_py_bytes(source)
        elif _coconut.hasattr(_coconut_type(source), "__bytes__"):
            out = source.__bytes__()
        else:
            out = _coconut_py_bytes(_coconut.bytearray(source))
        return out if "_coconut_is_bytes" in cls.__dict__ else _coconut_py_bytes.__new__(cls, out)
class range(object):
    __slots__ = ("_xrange",)
    __doc__ = getattr(_coconut_py_xrange, "__doc__", "<see help(py_xrange)>")
    def __init__(self, *args):
        self._xrange = _coconut_py_xrange(*args)
    def __iter__(self):
        return _coconut.iter(self._xrange)
    def __reversed__(self):
        return _coconut.reversed(self._xrange)
    def __len__(self):
        return _coconut.len(self._xrange)
    def __bool__(self):
        return _coconut.bool(self._xrange)
    def __contains__(self, elem):
        return elem in self._xrange
    def __getitem__(self, index):
        if _coconut.isinstance(index, _coconut.slice):
            start, stop, step = self._args
            index_start, index_stop, index_step = index.indices(_coconut.len(self._xrange))
            return self.__class__(start + step * index_start, start + step * index_stop, step * index_step)
        else:
            return self._xrange[index]
    def count(self, elem):
        """Count the number of times elem appears in the range."""
        return _coconut_py_int(elem in self._xrange)
    def index(self, elem):
        """Find the index of elem in the range."""
        if elem not in self._xrange: raise _coconut.ValueError(_coconut.repr(elem) + " is not in range")
        start, _, step = self._xrange.__reduce_ex__(2)[1]
        return (elem - start) // step
    def __repr__(self):
        return _coconut.repr(self._xrange)[1:]
    @property
    def _args(self):
        return self._xrange.__reduce__()[1]
    @property
    def start(self):
        return self._args[0]
    @property
    def stop(self):
        return self._args[1]
    @property
    def step(self):
        return self._args[2]
    def __reduce_ex__(self, protocol):
        return (self.__class__, self._xrange.__reduce_ex__(protocol)[1])
    def __reduce__(self):
        return self.__reduce_ex__(_coconut.pickle.DEFAULT_PROTOCOL)
    def __hash__(self):
        return _coconut.hash(self._args)
    def __copy__(self):
        return self.__class__(*self._args)
    def __eq__(self, other):
        return self.__class__ is other.__class__ and self._args == other._args
_coconut_Sequence.register(range)
@_coconut_wraps(_coconut_py_print)
def print(*args, **kwargs):
    file = kwargs.get("file")
    if file is None:
        file = _coconut_sys.stdout
    if "flush" in kwargs:
        flush = kwargs["flush"]
        del kwargs["flush"]
    else:
        flush = False
    if _coconut.getattr(file, "encoding", None) is not None:
        _coconut_py_print(*(_coconut_py_unicode(x).encode(file.encoding) for x in args), **kwargs)
    else:
        _coconut_py_print(*args, **kwargs)
    if flush:
        file.flush()
@_coconut_wraps(_coconut_py_raw_input)
def input(*args, **kwargs):
    if _coconut.getattr(_coconut_sys.stdout, "encoding", None) is not None:
        return _coconut_py_raw_input(*args, **kwargs).decode(_coconut_sys.stdout.encoding)
    return _coconut_py_raw_input(*args, **kwargs).decode()
@_coconut_wraps(_coconut_py_repr)
def repr(obj):
    import __builtin__
    try:
        __builtin__.repr = _coconut_repr
        if _coconut.isinstance(obj, _coconut_py_unicode):
            return _coconut_py_unicode(_coconut_py_repr(obj)[1:])
        if _coconut.isinstance(obj, _coconut_py_str):
            return "b" + _coconut_py_unicode(_coconut_py_repr(obj))
        return _coconut_py_unicode(_coconut_py_repr(obj))
    finally:
        __builtin__.repr = _coconut_py_repr
ascii = _coconut_repr = repr
def _coconut_round_ratio(numerator, denominator):
    """Round a fraction to the closest integer, and halves to the closest even one."""
    rounded = numerator // denominator
    twice_remainder = 2 * (numerator - rounded * denominator)
    return rounded + 1 if twice_remainder > denominator or (twice_remainder == denominator and rounded % 2) else rounded
@_coconut_wraps(py_round)
def round(number, ndigits=None):
    round_method = _coconut.getattr(_coconut_type(number), "__round__", None)
    if round_method is not None:
        return round_method(number) if ndigits is None else round_method(number, ndigits)
    if _coconut.isinstance(number, (_coconut_py_int, _coconut_py_long)):
        return +number if ndigits is None or ndigits >= 0 else _coconut_round_ratio(number, 10 ** -ndigits) * 10 ** -ndigits
    number = _coconut.float(number)
    if ndigits is None:
        return _coconut_round_ratio(*number.as_integer_ratio())
    if number - number != 0 or ndigits > 323:
        return number
    if ndigits >= 0:
        return _coconut.float(("%." + _coconut.str(ndigits) + "f") % number)
    if ndigits < -308:
        return 0.0 * number
    numerator, denominator = number.as_integer_ratio()
    return _coconut.float(_coconut_round_ratio(numerator, denominator * 10 ** -ndigits) * 10 ** -ndigits) or 0.0 * number
def raw_input(*args):
    """Coconut uses Python 3 'input' instead of Python 2 'raw_input'."""
    raise _coconut.NameError("Coconut uses Python 3 'input' instead of Python 2 'raw_input'")
def xrange(*args):
    """Coconut uses Python 3 'range' instead of Python 2 'xrange'."""
    raise _coconut.NameError("Coconut uses Python 3 'range' instead of Python 2 'xrange'")
def _coconut_exec(obj, globals=None, locals=None):
    """Execute the given source in the context of globals and locals."""
    if locals is None:
        locals = _coconut_sys._getframe(1).f_locals if globals is None else globals
    if globals is None:
        globals = _coconut_sys._getframe(1).f_globals
    if _coconut.isinstance(obj, _coconut_py_unicode) and "coding" in obj:
        lines = obj.split("\n", 2)
        for i in (0, 1):
            if i < _coconut.len(lines) and "coding" in lines[i] and lines[i].lstrip().startswith("#"):
                lines[i] = "#"  # Python 2 doesn't allow encoding declarations in unicode source, which Python 3 ignores
        obj = "\n".join(lines)
    exec(obj, globals, locals)
import operator as _coconut_operator
# (every module uses the ones that the last header to run put in the operator module, and Python 2 sets all of a module's globals to None once
#  nothing uses it anymore, so these can't use any)
class _coconut_attrgetter(object):
    __slots__ = ("attrs",)
    _py_getattr, _py_tuple = getattr, tuple
    def __init__(self, *attrs):
        self.attrs = attrs
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, self.attrs)
    def _getattr(self, obj, attr):
        for name in attr.split("."):
            obj = self._py_getattr(obj, name)
        return obj
    def __call__(self, obj):
        if self.attrs[1:]:
            return self._py_tuple(self._getattr(obj, attr) for attr in self.attrs)
        return self._getattr(obj, self.attrs[0])
_coconut_operator.attrgetter = _coconut_attrgetter
class _coconut_itemgetter(object):
    __slots__ = ("items",)
    _py_tuple = tuple
    def __init__(self, *items):
        self.items = items
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, self.items)
    def __call__(self, obj):
        if self.items[1:]:
            return self._py_tuple(obj[item] for item in self.items)
        return obj[self.items[0]]
_coconut_operator.itemgetter = _coconut_itemgetter
class _coconut_methodcaller(object):
    __slots__ = ("name", "args", "kwargs")
    _py_getattr, _py_setattr = getattr, setattr
    def __init__(self, name, *args, **kwargs):
        self.name = name
        self.args = args
        self.kwargs = kwargs
    def __reduce_ex__(self, _):
        return self.__reduce__()
    def __reduce__(self):
        return (self.__class__, (self.name,) + self.args, {"kwargs": self.kwargs})
    def __setstate__(self, setvars):
        for k, v in setvars.items():
            self._py_setattr(self, k, v)
    def __call__(self, obj):
        return self._py_getattr(obj, self.name)(*self.args, **self.kwargs)
_coconut_operator.methodcaller = _coconut_methodcaller
'''

_below_py34_extras = '''def min(*args, **kwargs):
    if "key" in kwargs and kwargs["key"] is None:
        del kwargs["key"]
    if _coconut.len(args) == 1 and "default" in kwargs:
        obj = _coconut.tuple(args[0])
        default = kwargs.pop("default")
        if not _coconut.len(obj):
            return default
        args = (obj,)
    return _coconut_py_min(*args, **kwargs)
def max(*args, **kwargs):
    if "key" in kwargs and kwargs["key"] is None:
        del kwargs["key"]
    if _coconut.len(args) == 1 and "default" in kwargs:
        obj = _coconut.tuple(args[0])
        default = kwargs.pop("default")
        if not _coconut.len(obj):
            return default
        args = (obj,)
    return _coconut_py_max(*args, **kwargs)
'''

_py34_to_py37_extras = '''def min(*args, **kwargs):
    if "key" in kwargs and kwargs["key"] is None:
        del kwargs["key"]
    return _coconut_py_min(*args, **kwargs)
def max(*args, **kwargs):
    if "key" in kwargs and kwargs["key"] is None:
        del kwargs["key"]
    return _coconut_py_max(*args, **kwargs)
'''

_below_py38_extras = '''@_coconut_wraps(_coconut_py_sum)
def sum(*args, **kwargs):
    if "start" in kwargs and _coconut.len(args) == 1:
        args += (kwargs.pop("start"),)
    return _coconut_py_sum(*args, **kwargs)
@_coconut_wraps(_coconut_py_pow)
def pow(base, exp, mod=None):
    if mod is not None and _coconut.isinstance(exp, _coconut.int) and exp < 0 and _coconut.isinstance(base, _coconut.int) and _coconut.isinstance(mod, _coconut.int):
        if mod == 0:
            raise _coconut.ValueError("pow() 3rd argument cannot be 0")
        divisor = mod if mod > 0 else -mod
        remainder, inverse, next_inverse = base % divisor, 1, 0
        while divisor:
            quotient = remainder // divisor
            remainder, divisor = divisor, remainder - quotient * divisor
            inverse, next_inverse = next_inverse, inverse - quotient * next_inverse
        if remainder != 1:
            raise _coconut.ValueError("base is not invertible for the given modulus")
        base, exp = inverse, -exp
    return _coconut_py_pow(base, exp, mod)
'''

_below_py310_extras = '''class _coconut_anext_awaitable(object):
    # what anext returns when it's given a default
    __slots__ = ("awaitable", "default", "iterator")
    def __init__(self, awaitable, default):
        self.awaitable = awaitable
        self.default = default
        self.iterator = None
    def _coconut_call(self, name, *args):
        if self.iterator is None:
            await_method = _coconut.getattr(_coconut_type(self.awaitable), "__await__", None)
            # (what @types.coroutine gives, and, on Python 2, any generator, doesn't have __await__)
            self.iterator = _coconut.iter(self.awaitable) if await_method is None else await_method(self.awaitable)
        try:
            return _coconut.next(self.iterator) if name is None else _coconut.getattr(self.iterator, name)(*args)
        except _coconut.StopAsyncIteration:
            raise _coconut.StopIteration(self.default)
    def __await__(self):
        return self
    def __iter__(self):
        return self
    def __next__(self):
        return self._coconut_call(None)
    next = __next__
    def send(self, value):
        return self._coconut_call(None) if value is None else self._coconut_call("send", value)
    def throw(self, *args):
        return self._coconut_call("throw", *args)
    def close(self):
        return self._coconut_call("close")
def anext(async_iterator, *default):
    """Return the next item from the async iterator. If default is given and the async iterator is exhausted, it is returned instead of raising StopAsyncIteration."""
    if _coconut.len(default) > 1:
        raise _coconut.TypeError("anext expected at most 2 arguments, got " + _coconut.str(1 + _coconut.len(default)))
    anext_method = _coconut.getattr(_coconut_type(async_iterator), "__anext__", None)
    if anext_method is None:
        raise _coconut.TypeError("'" + _coconut_type(async_iterator).__name__ + "' object is not an async iterator")
    awaitable = anext_method(async_iterator)
    return _coconut_anext_awaitable(awaitable, default[0]) if default else awaitable
'''

# iter(callable, stop_value=..., stop_exception=...), which calls of iter that need it are compiled to calls of _coconut_iter for (see
#  Compiler.iter_calls_proc), and aiter with the same arguments (which is replaced completely, since Python 3.16's own is also in Python)
_below_py316_extras = '''def _coconut_get_stop_args(name, stop_exception, args, kwargs):
    # get (the callable, a tuple of the stop_value if there is one, the stop_exception) from what iter or aiter was given
    if not args:
        raise _coconut.TypeError(name + "() is missing its first argument, which can only be positional")
    if _coconut.len(args) > 2:
        raise _coconut.TypeError(name + "() takes at most 2 positional arguments (" + _coconut.str(_coconut.len(args)) + " given)")
    func, stop_values = args[0], args[1:]
    if "stop_value" in kwargs:
        if stop_values:
            raise _coconut.TypeError(name + "() got multiple values for argument 'stop_value'")
        stop_values = (kwargs.pop("stop_value"),)
    stop_exception = kwargs.pop("stop_exception", stop_exception)
    if kwargs:
        raise _coconut.TypeError(name + "() got an unexpected keyword argument '" + _coconut.min(kwargs) + "'")
    if not _coconut.callable(func):
        raise _coconut.TypeError(name + "() needs something callable to use stop_value or stop_exception, not '" + _coconut_type(func).__name__ + "'")
    for exc_type in stop_exception if _coconut.isinstance(stop_exception, _coconut.tuple) else (stop_exception,):
        if not (_coconut.isinstance(exc_type, _coconut_type) and _coconut.issubclass(exc_type, _coconut.BaseException)):
            raise _coconut.TypeError(name + "() stop_exception must be an exception class or a tuple of them")
    return func, stop_values, stop_exception
class _coconut_base_callable_iterator(object):
    __slots__ = ("func", "stop_values", "stop_exception")
    def __init__(self, func, stop_values, stop_exception):
        self.func = func
        self.stop_values = stop_values
        self.stop_exception = stop_exception
    def __reduce__(self):
        return (self.__class__, (self.func, self.stop_values, self.stop_exception))
    def _coconut_should_stop(self, item):
        for stop_value in self.stop_values:
            if stop_value is item or stop_value == item:
                return True
        return False
class _coconut_callable_iterator(_coconut_base_callable_iterator):
    __slots__ = ()
    def __iter__(self):
        return self
    def __next__(self):
        # (which is None once it has stopped, which can also happen during the call)
        func = self.func
        if func is not None:
            wrong_stop = None
            try:
                item = func()
            except self.stop_exception:
                pass
            except _coconut.StopIteration as err:
                wrong_stop = err
            else:
                if self.func is not None and not self._coconut_should_stop(item):
                    return item
            if wrong_stop is not None:
                runtime_err = _coconut.RuntimeError("callable raised StopIteration")
                runtime_err.__cause__ = wrong_stop
                raise runtime_err
            self.func = None
        raise _coconut.StopIteration()
    next = __next__
def _coconut_iter(*args, **kwargs):
    # iter, but with Python 3.16's arguments
    if not kwargs:
        return _coconut.iter(*args)
    has_stop_exception = "stop_exception" in kwargs
    func, stop_values, stop_exception = _coconut_get_stop_args("iter", _coconut.StopIteration, args, kwargs)
    if not has_stop_exception:
        return _coconut.iter(func, *stop_values)
    return _coconut_callable_iterator(func, stop_values, stop_exception)
class _coconut_callable_anext(object):
    # what the __anext__ of _coconut_callable_aiter returns, which acts like a coroutine
    __slots__ = ("items", "iterator")
    def __init__(self, items):
        self.items = items
        self.iterator = None
    def _coconut_resume(self, name, *args):
        items, self.items = self.items, None
        if items is None:
            raise _coconut.RuntimeError("cannot reuse already awaited __anext__()")
        if self.iterator is None and name == "throw":
            raise args[-1 if _coconut.len(args) > 1 and _coconut.isinstance(args[-1], _coconut.BaseException) else 0]
        if self.iterator is not None or items.func is not None:
            wrong_stop = None
            try:
                if self.iterator is None:
                    awaitable = items.func()
                    await_method = _coconut.getattr(_coconut_type(awaitable), "__await__", None)
                    if await_method is not None:
                        self.iterator = await_method(awaitable)
                    # (what @types.coroutine gives, and, below Python 3.5, any coroutine, doesn't have __await__)
                    elif _coconut_sys.version_info < (3, 5) or _coconut.inspect.isawaitable(awaitable):
                        self.iterator = _coconut.iter(awaitable)
                    else:
                        raise _coconut.TypeError("'" + _coconut_type(awaitable).__name__ + "' object can't be awaited")
                try:
                    if name is None:
                        waiting_for = _coconut.next(self.iterator)
                    else:
                        method = _coconut.getattr(self.iterator, name, None)
                        if method is None and name == "throw":
                            raise args[0]
                        waiting_for = method(*args)
                except _coconut.StopIteration as stop:
                    item = stop.args[0] if stop.args else None
                else:
                    self.items = items
                    return waiting_for
            except items.stop_exception:
                pass
            except (_coconut.StopIteration, _coconut.StopAsyncIteration) as err:
                wrong_stop = err
            else:
                if not items._coconut_should_stop(item):
                    raise _coconut.StopIteration(item)
            if wrong_stop is not None:
                runtime_err = _coconut.RuntimeError("callable raised " + _coconut_type(wrong_stop).__name__)
                runtime_err.__cause__ = wrong_stop
                raise runtime_err
            items.func = None
        raise _coconut.StopAsyncIteration()
    def __await__(self):
        return self
    def __iter__(self):
        return self
    def __next__(self):
        return self._coconut_resume(None)
    next = __next__
    def send(self, value):
        return self._coconut_resume(None) if value is None else self._coconut_resume("send", value)
    def throw(self, *args):
        return self._coconut_resume("throw", *args)
    def close(self):
        close = None if self.items is None else _coconut.getattr(self.iterator, "close", None)
        self.items = None
        if close is not None:
            close()
class _coconut_callable_aiter(_coconut_base_callable_iterator):
    __slots__ = ()
    def __aiter__(self):
        return self
    def __anext__(self):
        return _coconut_callable_anext(self)
def aiter(*args, **kwargs):
    """aiter(async_iterable) -> async iterator
    aiter(callable, stop_value, *, stop_exception=StopAsyncIteration) -> async iterator

    Return an AsyncIterator for an AsyncIterable object, or, if it's given a stop_value or stop_exception (which is an exception class or a
    tuple of them), one that calls callable and awaits the result for each item, until that's equal to stop_value or raises stop_exception."""
    if kwargs or _coconut.len(args) != 1:
        return _coconut_callable_aiter(*_coconut_get_stop_args("aiter", _coconut.StopAsyncIteration, args, kwargs))
    async_iterable, = args
    aiter_method = _coconut.getattr(_coconut_type(async_iterable), "__aiter__", None)
    if aiter_method is None:
        raise _coconut.TypeError("'" + _coconut_type(async_iterable).__name__ + "' object is not an async iterable")
    async_iterator = aiter_method(async_iterable)
    if _coconut.getattr(_coconut_type(async_iterator), "__anext__", None) is None:
        raise _coconut.TypeError("aiter() returned not an async iterator of type '" + _coconut_type(async_iterator).__name__ + "'")
    return async_iterator
'''

# (like the built-in dict's on Python 3.9+, copy and | give a dict, not a subclass, and | only takes dicts)
_finish_dict_def = '''
    _coconut_is_dict = True
    def copy(self):
        return _coconut_backport_dict(self)
    def __or__(self, other):
        if not _coconut.isinstance(other, _coconut_py_dict):
            return _coconut.NotImplemented
        out = _coconut_backport_dict(self)
        out.update(other)
        return out
    def __ror__(self, other):
        if not _coconut.isinstance(other, _coconut_py_dict):
            return _coconut.NotImplemented
        out = _coconut_backport_dict(other)
        out.update(self)
        return out
    def __ior__(self, other):
        self.update(other)
        return self
class _coconut_dict_meta(type):
    # (subclasses have this metaclass too, but are normal classes)
    def __instancecheck__(cls, inst):
        return _coconut.isinstance(inst, _coconut_py_dict) if "_coconut_is_dict" in cls.__dict__ else _coconut_type.__instancecheck__(cls, inst)
    def __subclasscheck__(cls, subcls):
        return _coconut.issubclass(subcls, _coconut_py_dict) if "_coconut_is_dict" in cls.__dict__ else _coconut_type.__subclasscheck__(cls, subcls)
dict = _coconut_backport_dict = _coconut_dict_meta(py_str("dict"), _coconut_dict_base.__bases__, _coconut_dict_base.__dict__.copy())
'''

_below_py37_extras = '''from collections import OrderedDict as _coconut_OrderedDict
def _coconut_default_breakpointhook(*args, **kwargs):
    hookname = _coconut.os.getenv("PYTHONBREAKPOINT")
    if hookname != "0":
        if not hookname:
            hookname = "pdb.set_trace"
        modname, dot, funcname = hookname.rpartition(".")
        if not dot:
            modname = "builtins" if _coconut_sys.version_info >= (3,) else "__builtin__"
        if _coconut_sys.version_info >= (2, 7):
            import importlib
            module = importlib.import_module(modname)
        else:
            import imp
            module = imp.load_module(modname, *imp.find_module(modname))
        hook = _coconut.getattr(module, funcname)
        return hook(*args, **kwargs)
if not hasattr(_coconut_sys, "__breakpointhook__"):
    _coconut_sys.__breakpointhook__ = _coconut_default_breakpointhook
def breakpoint(*args, **kwargs):
    return _coconut.getattr(_coconut_sys, "breakpointhook", _coconut_default_breakpointhook)(*args, **kwargs)
class _coconut_dict_base(_coconut_OrderedDict):
    __slots__ = ()
    __doc__ = getattr(_coconut_OrderedDict, "__doc__", "<see help(py_dict)>")
    __eq__ = _coconut_py_dict.__eq__
    def __repr__(self):
        return "{" + ", ".join("{k!r}: {v!r}".format(k=k, v=v) for k, v in self.items()) + "}"''' + _finish_dict_def

_py37_py38_extras = '''class _coconut_dict_base(_coconut_py_dict):
    __slots__ = ()
    __doc__ = getattr(_coconut_py_dict, "__doc__", "<see help(py_dict)>")''' + _finish_dict_def

_py26_extras = '''if _coconut_sys.version_info < (2, 7):
    import copy_reg as _coconut_copy_reg
    def _coconut_new_partial(func, args, keywords):
        return _coconut_functools.partial(func, *(args if args is not None else ()), **(keywords if keywords is not None else {}))
    _coconut_copy_reg.constructor(_coconut_new_partial)
    def _coconut_reduce_partial(self):
        return (_coconut_new_partial, (self.func, self.args, self.keywords))
    _coconut_copy_reg.pickle(_coconut_functools.partial, _coconut_reduce_partial)
'''

# CPython 3.13.0-3.14.7 register operator.methodcaller's tp_clear with the wrong C signature, which is a fatal
#  error on WebAssembly (e.g. in Pyodide) when the garbage collector clears one in a reference cycle, so there
#  (.method(args)) uses this instead (which only replaces the built-in one, not another pure-Python one)
_wasm_methodcaller_extras = '''if _coconut_sys.platform in ("emscripten", "wasi") and (3, 13) <= _coconut_sys.version_info < (3, 14, 8):
    import operator as _coconut_operator
    if _coconut_getattr(_coconut_operator.methodcaller.__call__, "__code__", None) is None:
        class _coconut_methodcaller(object):
            __slots__ = ("_name", "_args", "_kwargs")
            __doc__ = _coconut_operator.methodcaller.__doc__
            def __init__(*args, **kwargs):
                if _coconut.len(args) < 2:
                    raise _coconut.TypeError("methodcaller needs at least one argument, the method name")
                self = args[0]
                if not _coconut.isinstance(args[1], _coconut.str):
                    raise _coconut.TypeError("method name must be a string")
                self._name = args[1]
                self._args = args[2:]
                self._kwargs = kwargs
            def __call__(self, obj):
                return _coconut.getattr(obj, self._name)(*self._args, **self._kwargs)
            def __repr__(self):
                return "operator.methodcaller(" + ", ".join([_coconut.repr(self._name)] + [_coconut.repr(arg) for arg in self._args] + [k + "=" + _coconut.repr(v) for k, v in self._kwargs.items()]) + ")"
            def __reduce__(self):
                if not self._kwargs:
                    return (self.__class__, (self._name,) + self._args)
                return (_coconut_functools.partial(self.__class__, self._name, **self._kwargs), self._args)
        _coconut_methodcaller.__module__ = "operator"
        _coconut_methodcaller.__name__ = _coconut_methodcaller.__qualname__ = "methodcaller"
        _coconut_operator.methodcaller = _coconut_methodcaller
'''

# exception classes added since Python 2, as aliases of their base classes on Pythons that don't have them,
#  in order of the Python version that added them (the base classes of the OSError subclasses are
#  EnvironmentError because before Python 3.3, OSError and IOError were separate subclasses of it)
_new_exceptions = (
    ((3, 2), '''ResourceWarning = Warning
'''),
    ((3, 3), '''BlockingIOError = ChildProcessError = ConnectionError = FileExistsError = FileNotFoundError = InterruptedError = IsADirectoryError = NotADirectoryError = PermissionError = ProcessLookupError = TimeoutError = EnvironmentError
BrokenPipeError = ConnectionAbortedError = ConnectionRefusedError = ConnectionResetError = ConnectionError
'''),
    ((3, 5), '''RecursionError = RuntimeError
class StopAsyncIteration(Exception):
    pass
'''),
    ((3, 6), '''ModuleNotFoundError = ImportError
'''),
    ((3, 10), '''EncodingWarning = Warning
'''),
    ((3, 13), '''PythonFinalizationError = RuntimeError
'''),
    ((3, 15), '''ImportCycleError = ImportError
'''),
)


def _new_exceptions_header(version_info):
    """Define the exception classes that a Python of at least version_info might be missing."""
    header = ""
    for added, definitions in _new_exceptions:
        if version_info < (3,):
            header += definitions
        elif version_info < added:
            header += "if _coconut_sys.version_info < " + repr(added) + ":\n" + _indent(definitions)
    return header


# whenever new versions are added here, header.py must be updated to use them
ROOT_HEADER_VERSIONS = (
    "universal",
    "2",
    "27",
    "3",
    "37",
    "39",
    "311",
)


def _get_root_header(version="universal"):
    assert version in ROOT_HEADER_VERSIONS, version

    if version == "universal":
        return r'''if _coconut_sys.version_info < (3,):
''' + _indent(_get_root_header("2")) + '''else:
''' + _indent(_get_root_header("3"))

    version_info = _get_target_info(version)
    header = _base_header

    if version.startswith("3"):
        header += _base_py3_header
    else:
        assert version.startswith("2"), version
        # if a new assignment is added below, a new builtins import should be added alongside it
        header += _base_py2_header

    if version_info >= (3, 7):
        header += r'''py_breakpoint = breakpoint
'''
    elif version == "3":
        header += r'''if _coconut_sys.version_info >= (3, 7):
    py_breakpoint = breakpoint
'''
    elif version == "2":
        header += _py26_extras

    if version.startswith("2"):
        header += _below_py34_extras + _below_py38_extras + _below_py310_extras + _below_py316_extras
    else:
        if version_info < (3, 8):
            header += r'''if _coconut_sys.version_info < (3, 8):
    from builtins import sum, pow
'''
        header += r'''py_sum, py_pow = _coconut_py_sum, _coconut_py_pow = sum, pow
'''
        if version_info < (3, 4):
            header += r'''if _coconut_sys.version_info < (3, 4):
''' + _indent(_below_py34_extras)
        if version_info < (3, 8):
            header += (
                ("el" if version_info < (3, 4) else "")
                + r'''if _coconut_sys.version_info < (3, 8):
''' + _indent(_py34_to_py37_extras)
                + r'''if _coconut_sys.version_info < (3, 8):
''' + _indent(_below_py38_extras)
            )
        if version_info < (3, 10):
            header += r'''if _coconut_sys.version_info < (3, 10):
''' + _indent(_below_py310_extras)
        # (iter doesn't have to be in the builtins import above, since it isn't reassigned)
        header += r'''if _coconut_sys.version_info < (3, 16):
''' + _indent(_below_py316_extras) + r'''else:
    _coconut_iter = iter
'''

    if version == "3":
        header += r'''if _coconut_sys.version_info < (3, 7):
''' + _indent(_below_py37_extras) + r'''elif _coconut_sys.version_info < (3, 9):
''' + _indent(_py37_py38_extras)
    elif (3, 7) <= version_info < (3, 9):
        header += r'''if _coconut_sys.version_info < (3, 9):
''' + _indent(_py37_py38_extras)
    elif version.startswith("2"):
        header += _below_py37_extras + '''dict.keys = _coconut_OrderedDict.viewkeys
dict.values = _coconut_OrderedDict.viewvalues
dict.items = _coconut_OrderedDict.viewitems
'''
    else:
        assert version_info >= (3, 9), version

    if (3,) <= version_info < (3, 15):
        header += _wasm_methodcaller_extras

    header += _new_exceptions_header(version_info)

    return header


# -----------------------------------------------------------------------------------------------------------------------
# CONSTANTS:
# -----------------------------------------------------------------------------------------------------------------------

if DEVELOP:
    VERSION += "-" + ("a" if ALPHA else "post") + "_dev" + str(int(DEVELOP))
VERSION_STR = VERSION + (" [" + VERSION_NAME + "]" if VERSION_NAME else "")

PY2 = _coconut_sys.version_info < (3,)

# -----------------------------------------------------------------------------------------------------------------------
# SETUP:
# -----------------------------------------------------------------------------------------------------------------------

if PY2:
    import __builtin__ as _coconut  # NOQA
else:
    import builtins as _coconut  # NOQA

import pickle as _pickle
_coconut.pickle = _pickle

import os as _os
_coconut.os = _os

import types as _types
_coconut.types = _types

import inspect as _inspect
_coconut.inspect = _inspect

# only the parts of the root header for the running Python are needed here
#  (on Python 2 and 3.0-3.6, those are just the corresponding halves of the universal header)
exec(_get_root_header(
    "311" if _coconut_sys.version_info >= (3, 11)
    else "39" if _coconut_sys.version_info >= (3, 9)
    else "37" if _coconut_sys.version_info >= (3, 7)
    else "3" if not PY2
    else "2"
))

# (compiled code instead gets these from its header, which only imports them once they're used; see exc_group_proc in the compiler)
if (3,) <= _coconut_sys.version_info < (3, 11):
    try:
        from exceptiongroup import ExceptionGroup, BaseExceptionGroup
    except ImportError:
        class you_need_to_install_exceptiongroup(object):
            __slots__ = ()
        ExceptionGroup = BaseExceptionGroup = you_need_to_install_exceptiongroup()
